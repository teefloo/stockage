"""Resumable, read-only filesystem scanner with SQLite index.

Works on macOS and Windows:
- macOS scans the logical filesystem from `/` (firmlinks resolved by macOS).
- Windows scans the system drive (`C:/`), never follows junctions/reparse
  points and skips protected/system subtrees.
- Physical size = allocated blocks when available (macOS), logical size on
  Windows (allocated blocks are not exposed by the OS API).
- Hard links counted once; sparse files flagged; symlinks never followed.
- Work is split into "units" (directories) so a scan can be paused,
  interrupted and resumed without rescanning completed units.
"""
import json
import os
import stat as stat_mod
import threading
import time

import apps as apps_mod
import db
import platforms
import rules
from common import (
    FLAG_APP_BUNDLE, FLAG_EMPTY, FLAG_GIT, FLAG_HARDLINK_DUP,
    FLAG_HIDDEN, FLAG_ICLOUD, FLAG_INACCESSIBLE, FLAG_MOUNT, FLAG_SPARSE,
    FLAG_SYMLINK, HOME, IS_WIN, KIND_DIR, KIND_FILE, KIND_SYMLINK,
    KIND_VOLUME, MOUNT_SKIP, ROOT, base_name, join_path,
    normp, parent_path, path_depth, under,
)


def collect_mounts():
    return platforms.collect_mounts()


def collect_volumes(mounts=None):
    return platforms.collect_volumes()


def disk_free():
    return platforms.disk_usage(ROOT)


# Hot-path path helpers: native POSIX paths need no rewriting; Windows paths
# are joined and normalized to forward slashes for storage.
if IS_WIN:
    _join = join_path
    _norm = normp
else:
    import posixpath as _pp
    _join = _pp.join

    def _norm(p):
        return p


INSERT_COLS = ("id,parent_id,name,kind,size,psize,files,dirs,mtime,ctime,atime,nlink,"
               "flags,category,rank,protect,rule,extra,unit")
INSERT_SQL = "INSERT INTO nodes(%s) VALUES(%s)" % (INSERT_COLS, ",".join(["?", ] * 19))
BATCH_SIZE = 4000
# File names that flag a project marker (same list as rules.markers_for).
PKG_FILES = frozenset(("package.json", "pyproject.toml", "requirements.txt", "Cargo.toml",
                       "go.mod", "composer.json", "Gemfile"))


class Paused(Exception):
    pass


class Cancelled(Exception):
    pass


def _is_reparse(st):
    if not IS_WIN or st is None:
        return False
    return bool(getattr(st, "st_file_attributes", 0) & 0x400)  # FILE_ATTRIBUTE_REPARSE_POINT


def _psize_of(st, size):
    if IS_WIN:
        return size
    return getattr(st, "st_blocks", 0) * 512


def _split_exact_paths():
    root = normp(os.environ.get("STORAGE_AUDIT_SCAN_ROOT") or ROOT)
    if IS_WIN:
        s = {
            root, ROOT, ROOT + "Windows", ROOT + "Windows/Temp", ROOT + "Program Files",
            ROOT + "Program Files (x86)", ROOT + "ProgramData", ROOT + "ProgramData/Microsoft",
            ROOT + "Users", ROOT + "Users/Public", HOME, HOME + "/AppData",
            HOME + "/AppData/Local", HOME + "/AppData/LocalLow", HOME + "/AppData/Roaming",
            HOME + "/AppData/Local/Temp", HOME + "/AppData/Local/Programs",
            HOME + "/AppData/Local/Google", HOME + "/AppData/Local/Google/Chrome",
            HOME + "/AppData/Local/Google/Chrome/User Data", HOME + "/AppData/Local/Microsoft",
            HOME + "/AppData/Roaming/Microsoft",
            HOME + "/AppData/Roaming/Microsoft/Windows/Start Menu/Programs/Startup",
            HOME + "/Documents", HOME + "/Downloads", HOME + "/Desktop", HOME + "/Pictures",
            HOME + "/Videos", HOME + "/Music", HOME + "/OneDrive",
        }
    else:
        s = {
            "/", "/Applications", "/Library", "/Library/Application Support", "/Library/Developer",
            "/Library/Caches", "/Library/Logs", "/System", "/System/Library",
            "/System/Library/AssetsV2",
            "/System/Library/AssetsV2/com_apple_MobileAsset_iOSSimulatorRuntime",
            "/private", "/private/var", "/private/var/db", "/private/var/folders",
            "/private/var/log", "/private/var/run", "/private/tmp", "/private/var/tmp",
            "/opt", "/opt/homebrew", "/opt/homebrew/Cellar", "/opt/homebrew/Caskroom",
            "/opt/homebrew/share", "/opt/homebrew/lib", "/opt/homebrew/Library", "/opt/homebrew/var",
            "/usr", "/usr/lib", "/usr/libexec", "/usr/share", "/usr/local",
            HOME, HOME + "/Applications", HOME + "/Library", HOME + "/Documents", HOME + "/Downloads",
            HOME + "/Desktop", HOME + "/Pictures", HOME + "/Movies", HOME + "/Music", HOME + "/Public",
            HOME + "/dev",
            HOME + "/.cache", HOME + "/.config", HOME + "/.local", HOME + "/.local/share",
            HOME + "/.local/bin", HOME + "/.npm", HOME + "/.gradle", HOME + "/.m2", HOME + "/.android",
            HOME + "/.bun", HOME + "/.bun/install", HOME + "/.docker", HOME + "/.ollama",
            HOME + "/.expo", HOME + "/.platformio", HOME + "/.codex", HOME + "/.gemini",
            HOME + "/.claude", HOME + "/.local/share/containers", HOME + "/.rustup", HOME + "/.cargo",
            HOME + "/.vscode", HOME + "/.vscode/extensions",
        }
        for _sub in ("Application Support", "Caches", "Containers", "Group Containers", "Developer",
                     "Developer/Xcode", "Developer/CoreSimulator", "Developer/CoreSimulator/Devices",
                     "Logs", "Preferences", "LaunchAgents", "HTTPStorages", "WebKit",
                     "Saved Application State", "Mail", "Messages", "Mobile Documents", "Android",
                     "Keychains", "Application Scripts", "Cookies", "Safari", "CloudStorage"):
            s.add(HOME + "/Library/" + _sub)
        for _p in ("Library/Developer/Xcode/DerivedData", "Library/Developer/Xcode/iOS DeviceSupport",
                   "Library/Application Support/MobileSync", "Library/Application Support/Google"):
            s.add(HOME + "/" + _p)
    if root != ROOT:
        # Bench / test scan of a subtree: only keep split paths inside it.
        s = {p for p in s if under(p, root)}
        s.add(root)
    return s


SPLIT_EXACT = _split_exact_paths()


class Scanner:
    def __init__(self, progress=None):
        self.progress = progress or (lambda st: None)
        self.pause_event = threading.Event()
        self.stop_event = threading.Event()
        self.status = {"state": "idle", "phase": "idle", "entries": 0, "bytes": 0,
                       "units_done": 0, "units_total": 0, "current": "", "started": None,
                       "finished": None, "total_entries_est": 0, "errors": 0, "elapsed": 0,
                       "total_bytes_est": 0}
        self._last_emit = 0.0
        self.unit_entries = 0
        self.reset_run_state()

    def reset_run_state(self):
        self.errors = []
        self.next_id = 1
        self.batch = []
        self.updates = []
        self.hardlinks = set()
        self.unit_hardlinks = []
        self.total_entries = 0
        self.total_bytes = 0
        self.entries_in_unit = 0
        self.now = time.time()
        self.mount_points = set()
        self.volumes_info = {}
        self.split_ids = {}
        self.split_ctx = {}
        self.scan_root = normp(os.environ.get("STORAGE_AUDIT_SCAN_ROOT") or ROOT)

    # ------------------------------------------------------------------ status
    def emit(self, force=False):
        t = time.time()
        if not force and t - self._last_emit < 0.35:
            return
        self._last_emit = t
        if self.status.get("started"):
            self.status["elapsed"] = round(t - self.status["started"], 1)
        self.progress(dict(self.status))

    def set_state(self, state, phase=None):
        self.status["state"] = state
        if phase:
            self.status["phase"] = phase
        self.emit(True)

    def pause(self):
        self.pause_event.set()

    def resume(self):
        self.pause_event.clear()

    def cancel(self):
        self.pause_event.clear()
        self.stop_event.set()

    def _check_control(self):
        if self.stop_event.is_set():
            raise Cancelled()
        if self.pause_event.is_set():
            raise Paused()

    def _err(self, path, exc):
        msg = "%s: %s" % (type(exc).__name__, str(exc)[:160])
        self.errors.append((path, msg, time.time()))
        self.status["errors"] += 1

    def _flush(self, conn):
        if self.batch:
            conn.executemany(INSERT_SQL, self.batch)
            self.batch = []
        if self.updates:
            conn.executemany("UPDATE nodes SET psize=?, size=?, files=?, dirs=? WHERE id=?", self.updates)
            self.updates = []

    # --------------------------------------------------------------- discovery
    def _should_split(self, p):
        if p in SPLIT_EXACT:
            return True
        if not IS_WIN and p.startswith("/Users/") and p.count("/") == 2:
            return True
        if IS_WIN and p.lower().startswith((ROOT + "users/").lower()) and p.count("/") == 2 and p != ROOT + "Users":
            return True
        return False

    def _pruned(self, p):
        if p in self.mount_points:
            return False  # recorded as mounted volume node by the scanner
        for s in MOUNT_SKIP:
            if under(p, s):
                return True
        return False

    def discover(self):
        split_dirs = [self.scan_root]
        units = []
        queue = [self.scan_root]
        errors_local = []
        while queue:
            d = queue.pop(0)
            try:
                it = os.scandir(d)
            except OSError as exc:
                errors_local.append((d, "%s: %s" % (type(exc).__name__, str(exc)[:160]), time.time()))
                continue
            with it:
                for e in it:
                    p = join_path(d, e.name)
                    if self._pruned(p):
                        continue
                    try:
                        st = e.stat(follow_symlinks=False)
                    except OSError:
                        continue
                    if not stat_mod.S_ISDIR(st.st_mode):
                        continue
                    if _is_reparse(st) or stat_mod.S_ISLNK(st.st_mode):
                        continue
                    if self._should_split(p):
                        split_dirs.append(p)
                        queue.append(p)
                    else:
                        units.append(p)
        all_units = list(units)
        for d in split_dirs:
            all_units.append("@files:" + d)
        return split_dirs, all_units, errors_local

    # ------------------------------------------------------------------ skeleton
    def _make_skeleton(self, conn, split_dirs):
        depth_sorted = sorted(split_dirs, key=lambda p: (0 if p == self.scan_root else path_depth(p), p))
        rows = []
        for p in depth_sorted:
            if p == self.scan_root:
                ctx = rules.ctx_of("root") if self.scan_root == ROOT else ("autres", "C", 1, "structural_soft", False)
                pid = None
            else:
                parent = parent_path(p) or ROOT
                if parent not in self.split_ids:
                    continue
                try:
                    st = os.lstat(p)
                except OSError:
                    st = None
                ctx = rules.resolve_dir(p, base_name(p), self.split_ctx[parent], set(), st, self.now)
                if ctx is None:
                    ctx = self.split_ctx[parent]
                pid = self.split_ids[parent]
            nid = self.next_id
            self.next_id += 1
            self.split_ids[p] = nid
            self.split_ctx[p] = ctx
            mtime = None
            try:
                mtime = os.lstat(p).st_mtime
            except OSError:
                pass
            rows.append((nid, pid, "" if p == self.scan_root else base_name(p), KIND_DIR, 0, 0, 0, 0,
                         mtime, None, None, 1, 0, ctx[0], ctx[1], ctx[2], ctx[3], None, p))
        conn.executemany(INSERT_SQL, rows)

    def _new_node(self, parent_id, name, kind, st, size, psize, flags, ctx, extra=None, unit=None):
        nid = self.next_id
        self.next_id += 1
        mtime = st.st_mtime if st is not None else None
        ctime = getattr(st, "st_birthtime", st.st_ctime) if st is not None else None
        atime = st.st_atime if st is not None else None
        nlink = st.st_nlink if st is not None else 1
        self.batch.append((nid, parent_id, name, kind, size, psize, 0, 0, mtime, ctime, atime, nlink,
                           flags, ctx[0], ctx[1], ctx[2], ctx[3], extra, unit))
        return nid

    # -------------------------------------------------------------------- files
    def _handle_file(self, entry, parent_id, pctx, st=None, path=None):
        path = path or _norm(entry.path)
        name = entry.name
        if st is None:
            try:
                st = entry.stat(follow_symlinks=False)
            except OSError as exc:
                self._err(path, exc)
                return (0, 0, 0)
        flags = FLAG_HIDDEN if name.startswith(".") else 0
        if stat_mod.S_ISLNK(st.st_mode) or _is_reparse(st):
            try:
                target = os.readlink(path)
            except OSError:
                target = ""
            flags |= FLAG_SYMLINK
            psize = _psize_of(st, 0) if not _is_reparse(st) or not IS_WIN else 0
            extra = json.dumps({"target": target[:300]}) if target else None
            if pctx[4]:
                ctx = pctx
            else:
                ctx = rules.resolve_file(path, name, pctx, st, self.now)
            self._new_node(parent_id, name, KIND_SYMLINK, st, 0, psize, flags, ctx, extra)
            self.total_entries += 1
            return (0, psize, 1)
        size = st.st_size
        psize = _psize_of(st, size)
        if st.st_nlink > 1:
            key = (st.st_dev, st.st_ino)
            if key in self.hardlinks:
                psize = 0
                flags |= FLAG_HARDLINK_DUP
            else:
                self.hardlinks.add(key)
                self.unit_hardlinks.append(key)
        if not IS_WIN and size > 1024 * 1024 and psize < size * 0.5:
            flags |= FLAG_SPARSE
        if name.endswith(".icloud"):
            flags |= FLAG_ICLOUD
        ctx = pctx if pctx[4] else rules.resolve_file(path, name, pctx, st, self.now)
        self._new_node(parent_id, name, KIND_FILE, st, size, psize, flags, ctx)
        self.total_entries += 1
        return (size, psize, 1)

    def _tick(self):
        if self.entries_in_unit >= 1500:
            self.entries_in_unit = 0
            self._check_control()
            self.emit()

    # ------------------------------------------------------------------ unit scan
    def _scan_pseudo_files(self, conn, split_dir):
        parent_id = self.split_ids[split_dir]
        pctx = self.split_ctx[split_dir]
        size_sum = psize_sum = files = 0
        self.unit_entries = 0
        try:
            it = os.scandir(split_dir)
        except OSError as exc:
            self._err(split_dir, exc)
            return 0, 0
        with it:
            for e in it:
                p = join_path(split_dir, e.name)
                if self._pruned(p):
                    continue
                try:
                    st = e.stat(follow_symlinks=False)
                except OSError:
                    continue
                if stat_mod.S_ISDIR(st.st_mode) and not stat_mod.S_ISLNK(st.st_mode) and not _is_reparse(st):
                    continue
                p = normp(p)
                e = _EntryView(e, p)
                s, psize, f = self._handle_file(e, parent_id, pctx, st=st, path=p)
                size_sum += s
                psize_sum += psize
                files += f
                self.entries_in_unit += 1
                if len(self.batch) >= BATCH_SIZE:
                    self._flush(conn)
                self._tick()
        self._flush(conn)
        self.total_bytes += psize_sum
        return psize_sum, files

    def _scan_unit_dir(self, conn, unit_path):
        parent = parent_path(unit_path) or ROOT
        if parent not in self.split_ids:
            return 0, 0
        parent_id = self.split_ids[parent]
        pctx = self.split_ctx[parent]
        it = None
        root_st = None
        try:
            root_st = os.lstat(unit_path)
            it = os.scandir(unit_path)
            entries = list(it)
            it.close()
        except OSError as exc:
            self._err(unit_path, exc)
            if it is not None:
                try:
                    it.close()
                except Exception:
                    pass
            nid = self.next_id
            self.next_id += 1
            self.batch.append((nid, parent_id, base_name(unit_path), KIND_DIR, 0, 0, 0, 0,
                               None, None, None, 1, FLAG_INACCESSIBLE, pctx[0], pctx[1], pctx[2],
                               pctx[3], None, unit_path))
            self._flush(conn)
            return 0, 0
        names = {e.name for e in entries}
        markers = rules.markers_for(names)
        ctx = rules.resolve_dir(unit_path, base_name(unit_path), pctx, markers, root_st, self.now)
        if ctx is None:
            ctx = pctx
        flags = 0
        if "git" in markers:
            flags |= FLAG_GIT
        if not IS_WIN and unit_path.endswith(".app"):
            flags |= FLAG_APP_BUNDLE
        root_id = self._new_node(parent_id, base_name(unit_path), KIND_DIR, root_st, 0, 0, flags, ctx, None, unit_path)
        own_psize = _psize_of(root_st, 0)
        frames = [{"node_id": root_id, "path": unit_path, "entries": entries, "idx": 0, "ctx": ctx,
                   "size": 0, "psize": own_psize, "files": 0, "dirs": 0}]
        while frames:
            fr = frames[-1]
            if fr["idx"] >= len(fr["entries"]):
                self.updates.append((fr["psize"], fr["size"], fr["files"], fr["dirs"], fr["node_id"]))
                frames.pop()
                if frames:
                    pf = frames[-1]
                    pf["size"] += fr["size"]
                    pf["psize"] += fr["psize"]
                    pf["files"] += fr["files"]
                    pf["dirs"] += fr["dirs"] + 1
                if len(self.updates) >= BATCH_SIZE:
                    self._flush(conn)
                continue
            e = fr["entries"][fr["idx"]]
            fr["idx"] += 1
            name = e.name
            path = _join(fr["path"], name)
            if IS_WIN:
                path = _norm(path)
            if path in self.mount_points:
                mount_ctx = rules.ctx_of("volume_mount")
                self._new_node(fr["node_id"], name, KIND_VOLUME, None, 0, 0, FLAG_MOUNT, mount_ctx,
                               json.dumps({"mount_point": path}))
                fr["dirs"] += 1
                self.total_entries += 1
                self.entries_in_unit += 1
                self._tick()
                continue
            try:
                st = e.stat(follow_symlinks=False)
            except OSError:
                st = None
            if st is not None and stat_mod.S_ISDIR(st.st_mode) and not stat_mod.S_ISLNK(st.st_mode) and not _is_reparse(st):
                cst = st
                # Collect entries and project markers in a single pass.
                has_git = has_pkg = has_pyvenv = False
                try:
                    it2 = os.scandir(path)
                    centries = []
                    append = centries.append
                    for x in it2:
                        append(x)
                        xname = x.name
                        if xname == ".git":
                            has_git = True
                        elif xname in PKG_FILES:
                            has_pkg = True
                        elif xname == "pyvenv.cfg":
                            has_pyvenv = True
                    it2.close()
                    readable = True
                except OSError as exc:
                    self._err(path, exc)
                    centries = []
                    readable = False
                cmarkers = set()
                if has_git:
                    cmarkers.add("git")
                if has_pkg:
                    cmarkers.add("pkg")
                if has_pyvenv:
                    cmarkers.add("pyvenv")
                cctx = fr["ctx"] if fr["ctx"][4] else rules.resolve_dir(path, name, fr["ctx"], cmarkers, cst, self.now)
                if cctx is None:
                    cctx = fr["ctx"]
                cflags = FLAG_HIDDEN if name.startswith(".") else 0
                if not readable:
                    cflags |= FLAG_INACCESSIBLE
                if not IS_WIN and name.endswith(".app"):
                    cflags |= FLAG_APP_BUNDLE
                if "git" in cmarkers:
                    cflags |= FLAG_GIT
                if not centries and readable:
                    cflags |= FLAG_EMPTY
                child_id = self._new_node(fr["node_id"], name, KIND_DIR, cst, 0, 0, cflags, cctx)
                if not readable:
                    fr["dirs"] += 1
                    self.total_entries += 1
                    continue
                own = _psize_of(cst, 0)
                frames.append({"node_id": child_id, "path": path, "entries": centries, "idx": 0,
                               "ctx": cctx, "size": 0, "psize": own, "files": 0, "dirs": 0})
                continue
            if st is None:
                # unreadable entry: still record it as a file with 0 size if possible
                try:
                    st = e.stat(follow_symlinks=False)
                except OSError as exc:
                    self._err(path, exc)
                    self.entries_in_unit += 1
                    self._tick()
                    continue
            s, p, f = self._handle_file(_EntryView(e, path) if IS_WIN else e, fr["node_id"], fr["ctx"], st=st, path=path)
            fr["size"] += s
            fr["psize"] += p
            fr["files"] += f
            self.total_bytes += p
            self.entries_in_unit += 1
            if len(self.batch) >= BATCH_SIZE:
                self._flush(conn)
            self._tick()
        self._flush(conn)
        r = conn.execute("SELECT psize, files FROM nodes WHERE id=?", (root_id,)).fetchone()
        if r:
            return r["psize"], r["files"]
        return 0, 0

    # -------------------------------------------------------------- aggregation
    def _aggregate_splits(self, conn):
        depth_sorted = sorted(self.split_ids.keys(), key=lambda p: -path_depth(p))
        for p in depth_sorted:
            nid = self.split_ids[p]
            r = conn.execute(
                "SELECT COALESCE(SUM(psize),0) AS p, COALESCE(SUM(size),0) AS s, "
                "COALESCE(SUM(CASE WHEN kind IN (0,2) THEN 1 WHEN kind=1 THEN files ELSE 0 END),0) AS f, "
                "COALESCE(SUM(CASE WHEN kind=1 THEN dirs + 1 ELSE 0 END),0) AS d "
                "FROM nodes WHERE parent_id=?", (nid,)).fetchone()
            conn.execute("UPDATE nodes SET psize=?, size=?, files=?, dirs=? WHERE id=?",
                         (r["p"], r["s"], r["f"], r["d"], nid))

    def _scan_one(self, conn, unit_key):
        self.entries_in_unit = 0
        self.errors = []
        self.unit_hardlinks = []
        self.status["current"] = unit_key
        with db.write_tx(conn):
            if unit_key.startswith("@files:"):
                d = unit_key[len("@files:"):]
                p, f = self._scan_pseudo_files(conn, d) if d in self.split_ids else (0, 0)
            else:
                p, f = self._scan_unit_dir(conn, unit_key)
            for e in self.errors:
                conn.execute("INSERT INTO errors(path,err,ts) VALUES(?,?,?)", e)
            conn.execute(
                "INSERT INTO units(path,done,psize,files,ts) VALUES(?,1,?,?,?) "
                "ON CONFLICT(path) DO UPDATE SET done=1, psize=excluded.psize, files=excluded.files, ts=excluded.ts",
                (unit_key, p, f, time.time()))
            if self.unit_hardlinks:
                conn.executemany("INSERT OR IGNORE INTO hardlinks(dev,ino) VALUES(?,?)", list(self.unit_hardlinks))
        self.hardlinks.update(self.unit_hardlinks)
        self.status["units_done"] += 1
        self.status["entries"] = self.total_entries
        self.status["bytes"] = self.total_bytes
        self.emit()

    # ----------------------------------------------------------------- run main
    def run(self, mode="full"):
        self.status["state"] = "running"
        self.status["started"] = time.time()
        self.status["finished"] = None
        self.stop_event.clear()
        self.pause_event.clear()
        self.reset_run_state()
        self.now = time.time()
        db.ensure_data_dir()
        if mode == "full":
            for suffix in ("", "-wal", "-shm"):
                try:
                    os.remove(db.DB_PATH + suffix)
                except OSError:
                    pass
            db.reset_thread_connection()
        conn = db.connect()
        # The index is rebuildable: relax fsync during the bulk insert phase.
        try:
            conn.execute("PRAGMA synchronous=OFF")
        except Exception:
            pass
        try:
            db.init_schema(conn)
            if mode == "full" and os.path.exists(db.DB_PATH):
                # Windows cannot delete an open database file: wipe tables instead.
                with db.write_tx(conn):
                    for t in ("nodes", "units", "hardlinks", "errors", "projects", "apps",
                              "dup_groups", "dup_members", "dup_hash_cache", "actions", "meta"):
                        try:
                            conn.execute("DELETE FROM %s" % t)
                        except Exception:
                            pass
            mounts = collect_mounts()
            self.volumes_info = collect_volumes(mounts)
            self.mount_points = {m["point"] for m in mounts if m["point"] != "/"}
            self.set_state("running", "applications")
            app_list = apps_mod.discover_apps()
            apps_mod.enrich_apps_runtime(app_list)
            apps_mod.set_app_index(app_list)
            with db.write_tx(conn):
                db.meta_set("apps_json", json.dumps(app_list, default=str), conn)
                db.meta_set("volumes_json", json.dumps(self.volumes_info, default=str), conn)
                db.meta_set("mount_points_json", json.dumps(sorted(self.mount_points)), conn)
                db.meta_set("scan_root", self.scan_root, conn)
                db.meta_set("scan_state", "running", conn)
            self.set_state("running", "discovery")
            split_dirs, units, disc_errors = self.discover()
            unit_set = set(units)
            with db.write_tx(conn):
                fresh = mode == "full" or db.meta_get("split_map_json", None, conn) is None
                if fresh:
                    for t in ("projects", "dup_groups", "dup_members", "actions", "errors", "units", "hardlinks"):
                        conn.execute("DELETE FROM %s" % t)
                    self._make_skeleton(conn, split_dirs)
                    conn.executemany("INSERT INTO units(path,done,psize,files,ts) VALUES(?,0,0,0,NULL)",
                                     [(u,) for u in units])
                    for d, nm, ts in disc_errors:
                        conn.execute("INSERT INTO errors(path,err,ts) VALUES(?,?,?)", (d, nm, ts))
                    db.meta_set("split_map_json", json.dumps(self.split_ids), conn)
                else:
                    self.next_id = conn.execute("SELECT COALESCE(MAX(id),0)+1 AS n FROM nodes").fetchone()["n"]
                    self.split_ids = {k: int(v) for k, v in json.loads(db.meta_get("split_map_json", "{}", conn)).items()}
                    for p, nid in self.split_ids.items():
                        r = conn.execute("SELECT category, rank, protect, rule FROM nodes WHERE id=?", (nid,)).fetchone()
                        if r:
                            self.split_ctx[p] = (r["category"], r["rank"], r["protect"], r["rule"],
                                                 rules.RULES.get(r["rule"], {}).get("locked", False))
                    have = {r["path"]: r["done"] for r in conn.execute("SELECT path,done FROM units")}
                    for u in units:
                        if u not in have:
                            conn.execute("INSERT OR IGNORE INTO units(path,done,psize,files,ts) VALUES(?,0,0,0,NULL)", (u,))
                    for u, done in have.items():
                        if u not in unit_set and not done:
                            conn.execute("DELETE FROM units WHERE path=?", (u,))
                    self.hardlinks = {(r["dev"], r["ino"]) for r in conn.execute("SELECT dev, ino FROM hardlinks")}
                    agg = conn.execute("SELECT COALESCE(SUM(psize),0) AS p, COALESCE(SUM(files),0) AS f FROM units WHERE done=1").fetchone()
                    self.total_bytes = agg["p"]
                    self.total_entries = agg["f"]
            pending = [r["path"] for r in conn.execute("SELECT path FROM units WHERE done=0 ORDER BY rowid") if r["path"] in unit_set]
            done_count = conn.execute("SELECT COUNT(*) AS c FROM units WHERE done=1").fetchone()["c"]
            self.status["units_total"] = len(units)
            self.status["units_done"] = done_count
            self.status["entries"] = self.total_entries
            self.status["bytes"] = self.total_bytes
            self.status["total_entries_est"] = int(db.meta_get("last_total_entries", "0") or 0)
            self.status["total_bytes_est"] = int(db.meta_get("last_total_bytes", "0") or 0)
            self.set_state("running", "scan")

            i = 0
            while i < len(pending):
                try:
                    self._scan_one(conn, pending[i])
                    i += 1
                except Paused:
                    self.status["state"] = "paused"
                    self.emit(True)
                    with db.write_tx(conn):
                        db.meta_set("scan_state", "paused", conn)
                    while self.pause_event.is_set():
                        time.sleep(0.2)
                    if self.stop_event.is_set():
                        with db.write_tx(conn):
                            db.meta_set("scan_state", "paused", conn)
                        self.status["state"] = "paused"
                        self.emit(True)
                        return self.status
                    self.status["state"] = "running"
                    self.emit(True)
                except Cancelled:
                    with db.write_tx(conn):
                        db.meta_set("scan_state", "paused", conn)
                    self.status["state"] = "paused"
                    self.emit(True)
                    return self.status
            return self._finish(conn)
        except Exception as exc:
            import traceback
            tb = traceback.format_exc()
            try:
                with db.write_tx(conn):
                    db.meta_set("scan_state", "error", conn)
                    db.meta_set("scan_error", "%s: %s" % (type(exc).__name__, str(exc)[:300]), conn)
            except Exception:
                pass
            self.status["state"] = "error"
            self.status["error"] = "%s: %s" % (type(exc).__name__, str(exc)[:300])
            self.status["traceback"] = tb
            self.emit(True)
            raise
        finally:
            try:
                conn.execute("PRAGMA synchronous=NORMAL")
            except Exception:
                pass

    def _finish(self, conn):
        self.set_state("running", "index")
        db.create_indexes(conn)  # executescript commits implicitly: keep outside write_tx
        with db.write_tx(conn):
            self._aggregate_splits(conn)
            conn.execute("UPDATE nodes SET rank='?', protect=1, category='autres', rule='unknown_protected' WHERE rank IS NULL")
            conn.execute("DELETE FROM errors WHERE ts < ?", (self.status["started"] - 1,))
        self.set_state("running", "enrich")
        import enrich
        enrich.run(conn, self, lambda: self.stop_event.is_set() or self.pause_event.is_set())
        free = disk_free()
        try:
            vi = json.loads(db.meta_get("volumes_json", "{}", conn) or "{}")
        except Exception:
            vi = {}
        vi.update({"total": free["total"], "free": free["free"], "used": free["used"]})
        vi["snapshots"] = self.volumes_info.get("snapshots", [])
        vi["tm_destinations"] = self.volumes_info.get("tm_destinations")
        vi["mounted_images"] = self.volumes_info.get("mounted_images", [])
        vi["other_mounts"] = self.volumes_info.get("other_mounts", [])
        with db.write_tx(conn):
            db.meta_set("volumes_json", json.dumps(vi), conn)
            db.meta_set("last_total_entries", self.total_entries, conn)
            db.meta_set("last_total_bytes", self.total_bytes, conn)
            db.meta_set("scan_finished", time.time(), conn)
            db.meta_set("scan_state", "done", conn)
            db.meta_set("dashboard_dirty", "1", conn)
        self.status["finished"] = time.time()
        self.status["phase"] = "done"
        self.status["current"] = ""
        self.status["entries"] = self.total_entries
        self.status["bytes"] = self.total_bytes
        self.set_state("done", "done")
        return self.status


class _EntryView:
    """Lightweight wrapper so entry.path uses the normalized forward-slash path."""
    __slots__ = ("_e", "name", "path")

    def __init__(self, e, path):
        self._e = e
        self.name = e.name
        self.path = path

    def stat(self, follow_symlinks=False):
        return self._e.stat(follow_symlinks=follow_symlinks)

    def is_symlink(self):
        return self._e.is_symlink()
