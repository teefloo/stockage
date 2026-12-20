"""Content-based duplicate detection (size -> partial hash -> full SHA-256).

Only candidate files that pass the scope filters are hashed. Hashes are cached
by (path, size, mtime) so a second run only reads files that changed.
"""
import hashlib
import json
import os
import stat as stat_mod
import threading
import time

import db

FLAG_HARDLINK_DUP = 4

CANDIDATE_CATEGORIES = ("documents", "telechargements", "medias", "projets", "autres",
                        "sauvegardes", "icloud", "ia", "agents_ia", "temporaires", "residus")
EXCLUDED_RULES = (
    "git_history", "node_modules", "node_modules_active", "python_venv", "python_venv_active",
    "build_cache", "docker_disk", "docker_data", "cache_playwright", "cache_homebrew",
    "app_cache_dir", "browser_cache", "cache_app", "cache_generic", "cache_updater",
    "residue_cache", "cache_agent", "old_installer",
)
PARTIAL_CHUNK = 65536


class PathResolver:
    def __init__(self, conn):
        self.conn = conn
        self.cache = {}

    def path(self, nid):
        if nid in self.cache:
            return self.cache[nid]
        chain = []
        cur = nid
        while cur not in self.cache:
            r = self.conn.execute("SELECT parent_id, name FROM nodes WHERE id=?", (cur,)).fetchone()
            if r is None:
                break
            if r["parent_id"] is None:
                self.cache[cur] = "/"
                break
            chain.append((cur, r["name"]))
            cur = r["parent_id"]
        base = self.cache.get(cur)
        if base is None:
            return None
        for cid, nm in reversed(chain):
            base = ("/" + nm) if base == "/" else (base + "/" + nm)
            self.cache[cid] = base
        return base


def _partial_hash(path, size):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        data = f.read(min(PARTIAL_CHUNK, size))
        h.update(data)
        if size > PARTIAL_CHUNK:
            try:
                f.seek(max(0, size - PARTIAL_CHUNK))
                h.update(f.read(PARTIAL_CHUNK))
            except OSError:
                pass
    return h.hexdigest()[:32]


def _full_hash(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while True:
            buf = f.read(1024 * 1024)
            if not buf:
                break
            h.update(buf)
    return h.hexdigest()


class DuplicateFinder:
    def __init__(self, progress=None):
        self.progress = progress or (lambda st: None)
        self.pause_event = threading.Event()
        self.stop_event = threading.Event()
        self.status = {"state": "idle", "phase": "idle", "candidates": 0, "checked": 0,
                       "bytes_total": 0, "bytes_done": 0, "groups": 0, "wasted": 0,
                       "current": "", "min_size": 1048576, "started": None, "elapsed": 0,
                       "errors": 0, "hash_cache_hits": 0}
        self._last_emit = 0.0

    def emit(self, force=False):
        t = time.time()
        if not force and t - self._last_emit < 0.3:
            return
        self._last_emit = t
        if self.status.get("started"):
            self.status["elapsed"] = round(t - self.status["started"], 1)
        self.progress(dict(self.status))

    def pause(self):
        self.pause_event.set()
        self.status["state"] = "paused"
        self.emit(True)

    def resume(self):
        self.pause_event.clear()
        self.status["state"] = "running"
        self.emit(True)

    def cancel(self):
        self.stop_event.set()

    def _control(self):
        if self.stop_event.is_set():
            self.status["state"] = "paused"
            self.emit(True)
            return False
        while self.pause_event.is_set():
            if self.stop_event.is_set():
                self.status["state"] = "paused"
                self.emit(True)
                return False
            time.sleep(0.2)
        return True

    def run(self, min_size=1048576):
        self.status.update({"state": "running", "phase": "collect", "started": time.time(),
                            "finished": None, "min_size": min_size, "candidates": 0, "checked": 0,
                            "bytes_total": 0, "bytes_done": 0, "groups": 0, "wasted": 0,
                            "errors": 0, "hash_cache_hits": 0, "current": ""})
        self.stop_event.clear()
        self.pause_event.clear()
        conn = db.connect()
        sid = None
        try:
            self.emit(True)
            cats = ",".join("?" * len(CANDIDATE_CATEGORIES))
            rules_ex = ",".join("?" * len(EXCLUDED_RULES))
            sql = ("SELECT id, size, psize, mtime, flags, name FROM nodes "
                   "WHERE kind=0 AND size>=? AND (flags & ?)=0 AND category IN (%s) AND rule NOT IN (%s) "
                   "AND (flags & 16)=0" % (cats, rules_ex))
            params = [min_size, FLAG_HARDLINK_DUP] + list(CANDIDATE_CATEGORIES) + list(EXCLUDED_RULES)
            rows = conn.execute(sql, params).fetchall()
            by_size = {}
            for r in rows:
                by_size.setdefault(r["size"], []).append(r)
            groups = {s: rs for s, rs in by_size.items() if len(rs) >= 2}
            cands = [r for rs in groups.values() for r in rs]
            self.status["candidates"] = len(cands)
            self.status["bytes_total"] = sum(r["size"] for r in cands) * 2
            self.emit(True)
            if not cands:
                self._save(conn, [])
                return self._done(conn, 0, 0)

            # load hash cache
            cache = {}
            try:
                for r in conn.execute("SELECT path, size, mtime, phash, hash FROM dup_hash_cache"):
                    cache[r["path"]] = (r["size"], r["mtime"], r["phash"], r["hash"])
            except Exception:
                cache = {}
            resolver = PathResolver(conn)

            # Stage 1: partial hash
            self.status["phase"] = "partial"
            self.status["bytes_total"] = sum(r["size"] for r in cands)
            self.emit(True)
            partial_groups = {}
            pending_cache = []
            checked = 0
            for r in cands:
                if not self._control():
                    return self.status
                path = resolver.path(r["id"])
                if not path:
                    continue
                checked += 1
                self.status["checked"] = checked
                self.status["current"] = path
                ph = None
                ent = cache.get(path)
                if ent and ent[0] == r["size"] and ent[1] is not None and r["mtime"] is not None and abs(ent[1] - r["mtime"]) < 1e-6 and ent[2]:
                    ph = ent[2]
                    self.status["hash_cache_hits"] += 1
                else:
                    try:
                        st = os.lstat(path)
                        if not stat_mod.S_ISREG(st.st_mode):
                            continue
                        ph = _partial_hash(path, st.st_size)
                    except OSError:
                        self.status["errors"] += 1
                        continue
                key = (r["size"], ph)
                partial_groups.setdefault(key, []).append(r)
                self.status["bytes_done"] += r["size"] // 10
                self.emit()
            # Stage 2: full hash for partial matches
            self.status["phase"] = "full"
            self.status["bytes_total"] = sum(rs[0]["size"] * len(rs) for rs in partial_groups.values() if len(rs) >= 2)
            self.status["bytes_done"] = 0
            self.status["checked"] = 0
            self.emit(True)
            full_groups = {}
            checked = 0
            for (size, ph), rs in partial_groups.items():
                if len(rs) < 2:
                    continue
                for r in rs:
                    if not self._control():
                        return self.status
                    path = resolver.path(r["id"])
                    if not path:
                        continue
                    checked += 1
                    self.status["checked"] = checked
                    self.status["current"] = path
                    ent = cache.get(path)
                    fh = None
                    if ent and ent[0] == r["size"] and ent[1] is not None and r["mtime"] is not None and abs(ent[1] - r["mtime"]) < 1e-6 and ent[3] and ent[2] == ph:
                        fh = ent[3]
                        self.status["hash_cache_hits"] += 1
                    else:
                        try:
                            st = os.lstat(path)
                            if not stat_mod.S_ISREG(st.st_mode):
                                continue
                            fh = _full_hash(path)
                            pending_cache.append((path, r["size"], r["mtime"], ph, fh))
                            cache[path] = (r["size"], r["mtime"], ph, fh)
                            if len(pending_cache) >= 150:
                                self._save_cache(conn, pending_cache)
                                pending_cache = []
                        except OSError:
                            self.status["errors"] += 1
                            continue
                    full_groups.setdefault(fh, []).append(r)
                    self.status["bytes_done"] += r["size"]
                    self.emit()
            if pending_cache:
                self._save_cache(conn, pending_cache)
            dup_groups = []
            for fh, rs in full_groups.items():
                if len(rs) < 2:
                    continue
                sorted_rs = sorted(rs, key=lambda x: (x["mtime"] or 0))
                dup_groups.append((fh, sorted_rs[0]["size"], sorted_rs))
            dup_groups.sort(key=lambda g: -(g[1] * (len(g[2]) - 1)))
            self._save(conn, dup_groups)
            wasted = sum(g[1] * (len(g[2]) - 1) for g in dup_groups)
            return self._done(conn, len(dup_groups), wasted)
        except Exception as exc:
            self.status["state"] = "error"
            self.status["error"] = "%s: %s" % (type(exc).__name__, str(exc)[:300])
            self.emit(True)
            raise

    def _save_cache(self, conn, rows):
        try:
            with db.write_tx(conn):
                conn.executemany(
                    "INSERT INTO dup_hash_cache(path,size,mtime,phash,hash) VALUES(?,?,?,?,?) "
                    "ON CONFLICT(path) DO UPDATE SET size=excluded.size, mtime=excluded.mtime, phash=excluded.phash, hash=excluded.hash",
                    rows)
        except Exception:
            pass

    def _save(self, conn, dup_groups):
        with db.write_tx(conn):
            conn.execute("DELETE FROM dup_members")
            conn.execute("DELETE FROM dup_groups")
            for i, (fh, size, rs) in enumerate(dup_groups, start=1):
                wasted = size * (len(rs) - 1)
                conn.execute("INSERT INTO dup_groups(id,hash,size,count,wasted,name,category) VALUES(?,?,?,?,?,?,?)",
                             (i, fh, size, len(rs), wasted, rs[0]["name"], "documents"))
                conn.executemany("INSERT INTO dup_members(group_id,node_id) VALUES(?,?)",
                                 [(i, r["id"]) for r in rs])
            db.meta_set("dup_computed_at", time.time(), conn)
            db.meta_set("dup_min_size", self.status["min_size"], conn)
            db.meta_set("dup_wasted", self.status["wasted"], conn)
            db.meta_set("dup_groups", len(dup_groups), conn)

    def _done(self, conn, groups, wasted):
        self.status.update({"state": "done", "phase": "done", "groups": groups, "wasted": wasted,
                            "current": "", "finished": time.time()})
        try:
            with db.write_tx(conn):
                db.meta_set("dup_computed_at", time.time(), conn)
                db.meta_set("dup_min_size", self.status["min_size"], conn)
                db.meta_set("dup_wasted", wasted, conn)
                db.meta_set("dup_groups", groups, conn)
        except Exception:
            pass
        self.emit(True)
        return self.status


def results(conn, limit=100, offset=0, min_wasted=0):
    """Return duplicate groups with member details."""
    resolver = PathResolver(conn)
    groups = conn.execute(
        "SELECT id, hash, size, count, wasted, name FROM dup_groups WHERE wasted>=? ORDER BY wasted DESC LIMIT ? OFFSET ?",
        (min_wasted, limit, offset)).fetchall()
    out = []
    for g in groups:
        members = []
        for m in conn.execute(
                "SELECT n.id, n.name, n.size, n.psize, n.mtime, n.ctime, n.atime, n.rank, n.protect, n.category, n.rule, n.flags, n.extra "
                "FROM dup_members dm JOIN nodes n ON n.id=dm.node_id WHERE dm.group_id=? ORDER BY n.mtime ASC", (g["id"],)):
            p = resolver.path(m["id"])
            if not p:
                continue
            members.append({
                "id": m["id"], "path": p, "name": m["name"], "size": m["size"], "psize": m["psize"],
                "mtime": m["mtime"], "ctime": m["ctime"], "atime": m["atime"], "rank": m["rank"],
                "protect": m["protect"], "category": m["category"], "rule": m["rule"],
                "flags": m["flags"],
            })
        if len(members) >= 2:
            out.append({"id": g["id"], "hash": g["hash"], "size": g["size"], "count": len(members),
                        "wasted": g["size"] * (len(members) - 1), "name": g["name"], "members": members})
    total = conn.execute("SELECT COUNT(*) AS c, COALESCE(SUM(wasted),0) AS w FROM dup_groups").fetchone()
    return {"groups": out, "total_groups": total["c"], "total_wasted": total["w"],
            "min_size": int(db.meta_get("dup_min_size", "1048576", conn) or 1048576),
            "computed_at": db.meta_get("dup_computed_at", None, conn)}
