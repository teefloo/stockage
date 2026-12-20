"""Basket simulation, safe execution (move to Trash), journal, restore, purge.

Nothing in this module runs automatically: every destructive operation needs
a fresh simulation token, explicit user confirmation (hold-to-confirm in the
UI), and is re-validated immediately before it executes.
"""
import hashlib
import json
import os
import secrets
import stat as stat_mod
import subprocess
import time
import uuid

import apps as apps_mod
import db
import platforms
import rules
from common import (
    FLAG_APP_BUNDLE, FLAG_MOUNT, HOME, IS_WIN, KIND_DIR, KIND_FILE, KIND_SYMLINK,
    KIND_TRASHED, KIND_VOLUME, LEVEL_BY_KEY, PROTECT_HARD, PROTECT_NONE, PROTECT_UNLOCK,
    RANK_LABELS, ROOT, ROOT_DIR, TEMP_DIRS, age_days, base_name, is_denied, is_in_scope,
    level_of, parent_path, under,
)

TMP_DIRS = TEMP_DIRS
LOG_RULES = {"logs_dir", "log_file", "crash_reports"}
REGENERABLE_RULES = {
    "node_modules", "node_modules_active", "python_venv", "python_venv_active",
    "build_cache", "build_output", "build_output_active", "pycache", "dsstore",
    "cache_dir", "cache_generic", "cache_app", "cache_updater", "cache_browser",
    "cache_system_user", "cache_homebrew", "cache_npm", "cache_npx", "cache_gradle",
    "cache_gradle_wrapper", "cache_maven", "cache_pip", "cache_uv", "cache_bun",
    "cache_agent", "app_cache_dir", "browser_cache", "http_storage", "webkit_data",
    "residue_cache", "old_tool_version", "sim_device", "sim_device_unavailable",
    "xcode_derived_data",
}

ALLOWED_ACTIONS = {} if IS_WIN else {
    "brew_cleanup": (["/opt/homebrew/bin/brew", "cleanup", "-s"], 300,
                     {"HOMEBREW_NO_AUTO_UPDATE": "1", "HOMEBREW_NO_ANALYTICS": "1"}),
    "brew_autoremove": (["/opt/homebrew/bin/brew", "autoremove"], 600,
                        {"HOMEBREW_NO_AUTO_UPDATE": "1", "HOMEBREW_NO_ANALYTICS": "1"}),
    "simctl_delete_unavailable": (["/usr/bin/xcrun", "simctl", "delete", "unavailable"], 180, {}),
}


class StaleSelection(Exception):
    pass


class OpsError(Exception):
    pass


# ---------------------------------------------------------------------------
# Trash helpers (native macOS Trash; reversible app trash on Windows/others)
# ---------------------------------------------------------------------------
def trash_list():
    try:
        return platforms.trash_list()
    except OSError as exc:
        raise OpsError(str(exc))


def _trash_move(path):
    return platforms.trash_move(path)


def _trash_restore_name(trash_name, parent_dir):
    return platforms.trash_restore_name(trash_name, parent_dir)


def _trash_purge_name(trash_name):
    return platforms.trash_purge_name(trash_name)


# ---------------------------------------------------------------------------
# Context + per-item checks
# ---------------------------------------------------------------------------
class PathCache:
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
                return None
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


def _load_ctx(conn):
    ctx = {"resolver": PathCache(conn), "related": {}, "dirty": [], "mounted_images": [],
           "apps": {}, "procs": apps_mod.list_processes()}
    for a in conn.execute("SELECT bundle_id, name, path, running, related_json, executable FROM apps"):
        try:
            rel = json.loads(a["related_json"] or "[]")
        except Exception:
            rel = []
        ctx["apps"][a["bundle_id"]] = {"name": a["name"], "path": a["path"], "running": bool(a["running"]),
                                       "executable": a["executable"]}
        for it in rel:
            ctx["related"][it.get("node_id")] = (a["bundle_id"], a["name"], it.get("kind"))
    for p in conn.execute("SELECT path, name, dirty_files, dirty FROM projects WHERE dirty=1"):
        ctx["dirty"].append((p["path"], p["name"], p["dirty_files"]))
    try:
        vi = json.loads(db.meta_get("volumes_json", "{}", conn) or "{}")
        ctx["mounted_images"] = [x for x in (vi.get("mounted_images") or []) if isinstance(x, str)]
    except Exception:
        pass
    return ctx


def _app_running_fresh(ctx, app_path, exe=None):
    ap = (app_path or "").lower()
    ex = (exe or "").lower()
    ex_base = base_name(ex) if ex else ""
    for pid, comm in ctx["procs"]:
        c = comm.lower()
        if ap and (c == ap or c.startswith(ap + "/") or c.startswith(ap + "\\")):
            return pid
        if ex and c == ex:
            return pid
        if IS_WIN and ex_base and c == ex_base:
            return pid
    return None


def _first_protected_descendant(conn, node_id):
    row = conn.execute(
        "WITH RECURSIVE d(id) AS ("
        " SELECT id FROM nodes WHERE parent_id=?"
        " UNION ALL SELECT n.id FROM nodes n JOIN d ON n.parent_id=d.id"
        ") SELECT n.name AS name, n.rule AS rule FROM d JOIN nodes n ON n.id=d.id "
        "WHERE n.protect=? LIMIT 1", (node_id, PROTECT_HARD)).fetchone()
    return (row["name"], row["rule"]) if row else None


def _check_item(conn, n, unlock, ctx, live=True):
    """Re-validate a node right now. Returns (status, reasons, needs_unlock, psize)."""
    res = {"status": "ok", "reasons": [], "needs_unlock": False, "psize": 0, "live_size": None}
    if n is None or n["kind"] == KIND_TRASHED:
        res["status"] = "stale"
        res["reasons"].append("Élément introuvable dans l'index (déjà supprimé ou déplacé ?).")
        return res
    path = ctx["resolver"].path(n["id"])
    res["psize"] = n["psize"]
    if not path:
        res["status"] = "stale"
        res["reasons"].append("Chemin introuvable dans l'index.")
        return res
    if is_denied(path):
        res["status"] = "blocked"
        res["reasons"].append("Zone protégée en dur (système, identifiants ou dossier de l'outil) : suppression interdite.")
        return res
    if not is_in_scope(path):
        res["status"] = "blocked"
        res["reasons"].append("Hors du périmètre autorisé pour le nettoyage.")
        return res
    if n["protect"] == PROTECT_HARD or n["rank"] == "F":
        res["status"] = "blocked"
        res["reasons"].append("Élément protégé (rang %s) : suppression impossible." % n["rank"])
        return res
    if n["flags"] & FLAG_MOUNT or n["kind"] == KIND_VOLUME:
        res["status"] = "blocked"
        res["reasons"].append("Volume monté : non supprimable depuis cet outil.")
        return res
    if not live:
        if n["protect"] == PROTECT_UNLOCK and not unlock:
            res["status"] = "blocked"
            res["needs_unlock"] = True
            res["reasons"].append("Verrouillé (rang %s) : déverrouillage explicite requis." % n["rank"])
        return res
    try:
        st = os.lstat(path)
    except FileNotFoundError:
        res["status"] = "stale"
        res["reasons"].append("Le chemin n'existe plus sur le disque.")
        return res
    except PermissionError:
        res["status"] = "blocked"
        res["reasons"].append("Accès refusé par le système (permissions) : impossible de vérifier ou déplacer cet élément.")
        return res
    except OSError as exc:
        res["status"] = "blocked"
        res["reasons"].append("Erreur d'accès : %s" % str(exc)[:120])
        return res
    is_link = stat_mod.S_ISLNK(st.st_mode)
    if n["kind"] == KIND_SYMLINK:
        if not is_link:
            res["status"] = "blocked"
            res["reasons"].append("Le type de l'élément a changé depuis l'analyse.")
            return res
        res["psize"] = n["psize"]
    elif n["kind"] == KIND_DIR:
        if not stat_mod.S_ISDIR(st.st_mode):
            res["status"] = "blocked"
            res["reasons"].append("Le type de l'élément a changé depuis l'analyse (ce n'est plus un dossier).")
            return res
        res["live_size"] = None
    else:
        if not stat_mod.S_ISREG(st.st_mode):
            res["status"] = "blocked"
            res["reasons"].append("Le type de l'élément a changé depuis l'analyse.")
            return res
        p_now = getattr(st, "st_blocks", 0) * 512
        res["psize"] = p_now
        res["live_size"] = st.st_size
        if n["psize"] > 0 and abs(p_now - n["psize"]) > max(512 * 1024, 0.25 * n["psize"]):
            res["status"] = "warning"
            res["reasons"].append("Taille modifiée depuis l'analyse (%s → %s)." % (
                _human(n["psize"]), _human(p_now)))
    if n["protect"] == PROTECT_UNLOCK and not unlock:
        res["status"] = "blocked"
        res["needs_unlock"] = True
        res["reasons"].append("Verrouillé (rang %s) : déverrouillage explicite requis pour l'inclure." % n["rank"])
    # mounted disk image backing
    for img in ctx["mounted_images"]:
        if img == path or under(img, path):
            res["status"] = "blocked"
            res["reasons"].append("Image disque actuellement montée à partir de cet élément : démontez-la d'abord.")
            break
    # running application
    if n["kind"] == KIND_DIR and (n["flags"] & FLAG_APP_BUNDLE or path.endswith(".app")
                                   or (IS_WIN and n["rule"] in ("app", "app_active", "app_idle"))):
        pid = _app_running_fresh(ctx, path)
        if pid:
            res["status"] = "blocked"
            res["reasons"].append("Application en cours d'exécution (PID %s) : quittez-la avant de la supprimer." % pid)
    rel = ctx["related"].get(n["id"])
    if rel:
        bid, aname, kind = rel
        if kind != "service" and ctx["apps"].get(bid, {}).get("running") and n["rule"] not in LOG_RULES:
            pid = _app_running_fresh(ctx, ctx["apps"][bid]["path"], ctx["apps"][bid].get("executable"))
            if pid:
                res["status"] = "blocked"
                res["reasons"].append("« %s » est en cours d'exécution (PID %s) : quittez l'application pour nettoyer cet élément." % (aname, pid))
    # git dirty protection
    if n["rule"] not in REGENERABLE_RULES and not is_link:
        for proj_path, proj_name, dirty_files in ctx["dirty"]:
            if proj_path == path or under(path, proj_path) or under(proj_path, path):
                res["status"] = "blocked"
                res["reasons"].append(
                    "Modifications Git non enregistrées dans « %s » (%d fichier(s)) : commitez ou remisez-les d'abord." % (proj_name, dirty_files))
                break
    # temp files modified very recently
    if any(under(path, td) for td in TMP_DIRS) and (time.time() - st.st_mtime) < 3600:
        res["status"] = "blocked"
        res["reasons"].append("Fichier temporaire modifié il y a moins d'une heure : il peut être en cours d'utilisation.")
    # protected descendants
    if n["kind"] == KIND_DIR and n["rule"] not in REGENERABLE_RULES and res["status"] in ("ok", "warning"):
        pd = _first_protected_descendant(conn, n["id"])
        if pd:
            res["status"] = "blocked"
            res["reasons"].append("Contient un élément protégé (« %s ») : sélectionnez plutôt les sous-dossiers sans secrets." % pd[0])
    return res


def _human(n):
    # Unités décimales, cohérentes avec l'interface et le Finder.
    n = float(n or 0)
    for u in ("o", "Ko", "Mo", "Go", "To"):
        if n < 1000 or u == "To":
            return ("%.1f %s" % (n, u)).replace(".0 ", " ")
        n /= 1000.0


def _sig(items):
    payload = [[it["key"], it.get("path"), it.get("psize"), it.get("status"), it.get("unlock")] for it in items]
    return hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()


def simulate(conn, store_token=False):
    rows = conn.execute(
        "SELECT b.id AS bid, b.node_id AS node_id, b.action AS action, b.path AS snap_path, b.unlock AS unlock, b.added_at AS added_at "
        "FROM basket b ORDER BY b.id").fetchall()
    ctx = _load_ctx(conn)
    items = []
    for b in rows:
        if b["action"]:
            a = conn.execute("SELECT * FROM actions WHERE id=?", (b["action"],)).fetchone()
            if not a or not a["enabled"]:
                items.append({"key": "a" + b["action"], "type": "action", "action": b["action"],
                              "basket_id": b["bid"], "node_id": None, "path": a["path"] if a else "",
                              "name": a["title"] if a else b["action"], "psize": 0, "rank": "A",
                              "protect": 0, "category": "dev", "rule": "cache_generic", "unlock": 0,
                              "status": "stale", "reasons": ["Action indisponible (déjà exécutée ou outil retiré)."],
                              "warnings": [], "needs_unlock": False, "effective": False, "covered_by": None})
                continue
            it = {"key": "a" + a["id"], "type": "action", "action": a["id"], "basket_id": b["bid"],
                  "node_id": None, "path": a["path"], "name": a["title"], "psize": a["psize"],
                  "rank": a["rank"], "protect": a["protect"], "category": a["category"],
                  "rule": a["rule"], "unlock": 0, "description": a["description"],
                  "details": json.loads(a["details"] or "{}"),
                  "status": "ok", "reasons": [], "warnings": [], "needs_unlock": False,
                  "effective": True, "covered_by": None}
            items.append(it)
            continue
        n = conn.execute("SELECT * FROM nodes WHERE id=?", (b["node_id"],)).fetchone()
        path = ctx["resolver"].path(b["node_id"]) if n else None
        if n is None or path is None:
            items.append({"key": "n%s" % b["node_id"], "type": "node", "basket_id": b["bid"],
                          "node_id": b["node_id"], "path": b["snap_path"] or "?", "name": base_name(b["snap_path"] or "?"),
                          "psize": 0, "rank": "?", "protect": 1, "category": "autres", "rule": "unknown_protected",
                          "unlock": b["unlock"], "status": "stale",
                          "reasons": ["Élément absent de l'index (déjà supprimé ou déplacé ?)."],
                          "warnings": [], "needs_unlock": False, "effective": False, "covered_by": None})
            continue
        chk = _check_item(conn, n, bool(b["unlock"]), ctx, live=True)
        reasons = list(chk["reasons"])
        if b["snap_path"] and path != b["snap_path"]:
            chk["status"] = "blocked"
            reasons.append("Le chemin a changé depuis l'ajout au panier.")
        items.append({
            "key": "n%s" % n["id"], "type": "node", "basket_id": b["bid"], "node_id": n["id"],
            "path": path, "name": n["name"], "psize": chk["psize"], "size": chk.get("live_size") or n["size"],
            "rank": n["rank"], "protect": n["protect"], "category": n["category"], "rule": n["rule"],
            "unlock": b["unlock"], "status": chk["status"], "reasons": reasons,
            "warnings": reasons if chk["status"] == "warning" else [],
            "needs_unlock": chk["needs_unlock"], "effective": False, "covered_by": None,
            "kind": n["kind"], "files": n["files"], "mtime": n["mtime"],
            "level": level_of(n["rank"]),
        })
    # collapse nested selections (never double count)
    ok_items = [it for it in items if it["status"] in ("ok", "warning")]
    ok_items.sort(key=lambda it: (len(it["path"]), it["path"]))
    kept = []
    for it in ok_items:
        parent = None
        for k in kept:
            if it["path"] != k["path"] and under(it["path"], k["path"]):
                parent = k
                break
        if parent is not None:
            it["effective"] = False
            it["covered_by"] = parent["key"]
            it["covered_by_name"] = parent["name"]
        else:
            it["effective"] = True
            kept.append(it)
    # keep original basket order for display
    items.sort(key=lambda it: it["basket_id"])
    eff = [it for it in items if it["effective"]]
    by_rank = {}
    by_level = {}
    for it in eff:
        d = by_rank.setdefault(it["rank"], {"count": 0, "psize": 0})
        d["count"] += 1
        d["psize"] += it["psize"]
        lv = level_of(it["rank"])
        dl = by_level.setdefault(lv, {"count": 0, "psize": 0})
        dl["count"] += 1
        dl["psize"] += it["psize"]
    total = sum(it["psize"] for it in eff)
    blocked = [it for it in items if it["status"] in ("blocked", "stale")]
    covered = [it for it in items if it["covered_by"]]
    ranks = {it["rank"] for it in items if it["effective"]}
    if "D" in ranks:
        risk = "élevé"
    elif "C" in ranks:
        risk = "modéré"
    elif "B" in ranks:
        risk = "faible"
    elif ranks:
        risk = "très faible"
    else:
        risk = "aucun"
    consequences = []
    for it in eff:
        r = rules.RULES.get(it["rule"])
        if r and r["consequence"] not in consequences:
            consequences.append(r["consequence"])
    warnings = []
    for it in items:
        for w in it["warnings"]:
            if w not in warnings:
                warnings.append(w)
    signature = _sig(items)
    token = None
    if store_token:
        token = secrets.token_hex(16)
        with db.write_tx(conn):
            db.meta_set("sim_token", token, conn)
            db.meta_set("sim_sig", signature, conn)
            db.meta_set("sim_ts", time.time(), conn)
    return {
        "items": items, "signature": signature, "token": token,
        "summary": {"selected": len(items), "effective": len(eff), "blocked": len(blocked),
                    "covered": len(covered), "recoverable": total, "by_rank": by_rank,
                    "by_level": by_level,
                    "risk": risk, "consequences": consequences[:12], "warnings": warnings},
        "effective": eff,
    }


# ---------------------------------------------------------------------------
# Basket management
# ---------------------------------------------------------------------------
def add_to_basket(conn, node_ids=None, action_ids=None, unlock=False):
    added, skipped = [], []
    with db.write_tx(conn):
        for aid in action_ids or []:
            a = conn.execute("SELECT id FROM actions WHERE id=? AND enabled=1", (aid,)).fetchone()
            if not a:
                skipped.append({"action": aid, "reason": "Action indisponible."})
                continue
            conn.execute("INSERT INTO basket(node_id, action, path, added_at, unlock) VALUES(NULL,?,?,?,0)",
                         (aid, "", time.time()))
            added.append({"action": aid})
        for nid in node_ids or []:
            n = conn.execute("SELECT id, parent_id, name, kind, psize, rank, protect, rule FROM nodes WHERE id=?", (nid,)).fetchone()
            if not n or n["kind"] == KIND_TRASHED:
                skipped.append({"node_id": nid, "reason": "Élément introuvable."})
                continue
            if n["protect"] == PROTECT_HARD or n["rank"] == "F":
                skipped.append({"node_id": nid, "reason": "Élément protégé (rang %s) : ne peut pas être ajouté au panier." % n["rank"]})
                continue
            if n["protect"] == PROTECT_UNLOCK and not unlock:
                skipped.append({"node_id": nid, "reason": "Élément verrouillé (rang %s) : déverrouillage explicite requis." % n["rank"]})
                continue
            path = PathCache(conn).path(nid)
            if not path or is_denied(path) or not is_in_scope(path):
                skipped.append({"node_id": nid, "reason": "Zone protégée ou hors périmètre."})
                continue
            exists = conn.execute("SELECT id FROM basket WHERE node_id=? AND action IS NULL", (nid,)).fetchone()
            if exists:
                if unlock and n["protect"] == PROTECT_UNLOCK:
                    conn.execute("UPDATE basket SET unlock=1 WHERE id=?", (exists["id"],))
                skipped.append({"node_id": nid, "reason": "Déjà dans le panier."})
                continue
            conn.execute("INSERT INTO basket(node_id, action, path, added_at, unlock) VALUES(?,NULL,?,?,?)",
                         (nid, path, time.time(), 1 if unlock else 0))
            added.append({"node_id": nid, "path": path})
    return {"added": added, "skipped": skipped}


def remove_from_basket(conn, basket_ids=None, node_ids=None):
    with db.write_tx(conn):
        if basket_ids:
            conn.executemany("DELETE FROM basket WHERE id=?", [(int(i),) for i in basket_ids])
        if node_ids:
            conn.executemany("DELETE FROM basket WHERE node_id=?", [(int(i),) for i in node_ids])


def set_unlock(conn, basket_id, unlock):
    with db.write_tx(conn):
        conn.execute("UPDATE basket SET unlock=? WHERE id=?", (1 if unlock else 0, int(basket_id)))


def clear_basket(conn):
    with db.write_tx(conn):
        conn.execute("DELETE FROM basket")


# ---------------------------------------------------------------------------
# DB maintenance after trash / restore
# ---------------------------------------------------------------------------
def _propagate(conn, parent_id, d_p, d_s, d_f, d_d):
    cur = parent_id
    guard = 0
    while cur and guard < 200:
        guard += 1
        row = conn.execute("SELECT parent_id FROM nodes WHERE id=?", (cur,)).fetchone()
        if row is None:
            break
        conn.execute("UPDATE nodes SET psize=MAX(0, psize-?), size=MAX(0, size-?), files=MAX(0, files-?), dirs=MAX(0, dirs-?) WHERE id=?",
                     (d_p, d_s, d_f, d_d, cur))
        cur = row["parent_id"]


def _remove_subtree_db(conn, node_id):
    row = conn.execute("SELECT id, parent_id, kind, size, psize, files, dirs, name, flags FROM nodes WHERE id=?", (node_id,)).fetchone()
    if not row:
        return
    ids = [r[0] for r in conn.execute(
        "WITH RECURSIVE d(id) AS (SELECT id FROM nodes WHERE id=? UNION ALL SELECT n.id FROM nodes n JOIN d ON n.parent_id=d.id) SELECT id FROM d",
        (node_id,))]
    for i in range(0, len(ids), 400):
        chunk = ids[i:i + 400]
        conn.execute("DELETE FROM nodes WHERE id IN (%s)" % ",".join("?" * len(chunk)), chunk)
    d_f = 1 if row["kind"] != KIND_DIR else row["files"]
    d_d = 0 if row["kind"] != KIND_DIR else (row["dirs"] + 1)
    _propagate(conn, row["parent_id"], row["psize"], row["size"], d_f, d_d)
    conn.execute("DELETE FROM basket WHERE node_id=?", (node_id,))
    conn.execute("DELETE FROM dup_members WHERE node_id=?", (node_id,))
    if row["flags"] & FLAG_APP_BUNDLE or (row["name"] or "").endswith(".app"):
        conn.execute("DELETE FROM apps WHERE node_id=?", (node_id,))


def _node_by_path(conn, path):
    root_row = conn.execute("SELECT id, unit FROM nodes WHERE id=1").fetchone()
    scan_root = (root_row["unit"] if root_row else None) or ROOT
    if path == scan_root.rstrip("/") or path == scan_root:
        return conn.execute("SELECT * FROM nodes WHERE id=1").fetchone()
    cur = 1
    rel = path
    sr = scan_root.rstrip("/")
    if path.lower().startswith(sr.lower() + "/"):
        rel = path[len(sr) + 1:]
    for part in [p for p in rel.split("/") if p]:
        r = conn.execute("SELECT id FROM nodes WHERE parent_id=? AND name=?", (cur, part)).fetchone()
        if not r:
            return None
        cur = r["id"]
    return conn.execute("SELECT * FROM nodes WHERE id=?", (cur,)).fetchone()


def _rescan_restored(conn, path):
    """Re-index a restored path (file or directory) and fix ancestor totals."""
    import scanner as scanner_mod
    parent = parent_path(path) or ROOT
    pnode = _node_by_path(conn, parent)
    if pnode is None:
        return False
    pctx = (pnode["category"], pnode["rank"], pnode["protect"], pnode["rule"],
            rules.RULES.get(pnode["rule"], {}).get("locked", False))
    sc = scanner_mod.Scanner()
    try:
        sc.mount_points = set(json.loads(db.meta_get("mount_points_json", "[]", conn) or "[]"))
    except Exception:
        sc.mount_points = set()
    sc.now = time.time()
    sc.split_ids = {parent: pnode["id"]}
    sc.split_ctx = {parent: pctx}
    maxid = conn.execute("SELECT COALESCE(MAX(id),0) AS m FROM nodes").fetchone()["m"]
    sc.next_id = maxid + 1
    name = base_name(path)
    if os.path.isdir(path) and not os.path.islink(path):
        psize, files = sc._scan_unit_dir(conn, path)
        r = conn.execute("SELECT psize, size, files, dirs, kind FROM nodes WHERE parent_id=? AND name=?",
                         (pnode["id"], name)).fetchone()
        if not r:
            return False
        _propagate(conn, pnode["id"], r["psize"], r["size"], r["files"], r["dirs"] + 1)
        return True
    try:
        entry = None
        for e in os.scandir(parent):
            if e.name == name:
                entry = e
                break
        if entry is None:
            return False
        sc._handle_file(entry, pnode["id"], pctx)
        sc._flush(conn)
        if not sc.batch:
            pass
        r = conn.execute("SELECT id, psize, size FROM nodes WHERE parent_id=? AND name=?", (pnode["id"], name)).fetchone()
        if not r:
            return False
        nid = r["id"]
        # psize from batch was already written by _flush; read last inserted
        rr = conn.execute("SELECT psize, size, kind FROM nodes WHERE id=?", (nid,)).fetchone()
        _propagate(conn, pnode["id"], rr["psize"], rr["size"], 1, 0)
        return True
    except OSError:
        return False


def _safe_resolve_for_restore(parent, target):
    if not parent or not os.path.isdir(parent):
        return "Le dossier d'origine n'existe plus : restauration impossible automatiquement."
    if is_denied(target) or not is_in_scope(target):
        return "Emplacement d'origine hors du périmètre autorisé."
    if os.path.lexists(target):
        return "Un élément existe déjà à cet emplacement : restauration annulée pour éviter un écrasement."
    return None


# ---------------------------------------------------------------------------
# Execution
# ---------------------------------------------------------------------------
def execute(conn, token, progress_cb=None):
    progress_cb = progress_cb or (lambda ev: None)
    if not token or token != db.meta_get("sim_token", "", conn):
        raise StaleSelection("Jeton de simulation invalide. Lancez une simulation à jour.")
    try:
        ts = float(db.meta_get("sim_ts", "0", conn) or 0)
    except Exception:
        ts = 0
    if time.time() - ts > 900:
        raise StaleSelection("La simulation a expiré (plus de 15 minutes). Relancez-la.")
    sim = simulate(conn, store_token=False)
    if sim["signature"] != db.meta_get("sim_sig", "", conn):
        raise StaleSelection("La sélection ou l'état des fichiers a changé depuis la simulation. Relancez la simulation avant de confirmer.")
    with db.write_tx(conn):
        db.meta_set("sim_token", "", conn)  # single use
    batch_id = uuid.uuid4().hex[:12]
    results = []
    eff = sim["effective"]
    total = len(eff)
    for idx, it in enumerate(eff):
        progress_cb({"phase": "execute", "index": idx, "total": total, "name": it["name"],
                     "path": it["path"], "current": it["name"]})
        if it["type"] == "action":
            res = _exec_action(conn, it, batch_id)
            results.append(res)
            continue
        # re-validate right now
        ctx = _load_ctx(conn)
        n = conn.execute("SELECT * FROM nodes WHERE id=?", (it["node_id"],)).fetchone()
        chk = _check_item(conn, n, bool(it["unlock"]), ctx, live=True)
        if chk["status"] in ("blocked", "stale"):
            msg = " ; ".join(chk["reasons"]) or "Vérification de sécurité échouée."
            res = _journal_entry(conn, batch_id, "trash", it["node_id"], it["path"], it["name"],
                                 it["psize"], it.get("size"), it["rank"], it["category"], it["rule"],
                                 "blocked", msg, None)
            results.append(res)
            continue
        cur_psize = chk["psize"]
        path = ctx["resolver"].path(it["node_id"])
        try:
            before = trash_list()
        except OpsError as exc:
            res = _journal_entry(conn, batch_id, "trash", it["node_id"], path, it["name"], cur_psize,
                                 it.get("size"), it["rank"], it["category"], it["rule"], "error", str(exc), None)
            results.append(res)
            continue
        ok, err = _trash_move(path)
        if not ok or os.path.lexists(path):
            msg = err or "Le déplacement vers la corbeille a échoué."
            res = _journal_entry(conn, batch_id, "trash", it["node_id"], path, it["name"], cur_psize,
                                 it.get("size"), it["rank"], it["category"], it["rule"], "error", msg, None)
            results.append(res)
            continue
        trash_name = ""
        try:
            after = trash_list()
            new = [x for x in after if x not in before]
            base = base_name(path)
            if len(new) == 1:
                trash_name = new[0]
            elif new:
                cand = [x for x in new if x == base or x.startswith(base + " ") or ("__" in x and x.split("__", 1)[1].startswith(base))]
                trash_name = cand[0] if len(cand) == 1 else new[0]
            else:
                trash_name = base
        except OpsError:
            trash_name = base_name(path)
        with db.write_tx(conn):
            _remove_subtree_db(conn, it["node_id"])
        res = _journal_entry(conn, batch_id, "trash", it["node_id"], path, it["name"], cur_psize,
                             it.get("size"), it["rank"], it["category"], it["rule"], "trashed",
                             "Déplacé vers la corbeille (restaurable depuis le journal).", trash_name)
        results.append(res)
    with db.write_tx(conn):
        conn.execute("DELETE FROM basket WHERE node_id IS NOT NULL AND node_id NOT IN (SELECT id FROM nodes)")
        conn.execute("DELETE FROM basket WHERE action IS NOT NULL AND action NOT IN (SELECT id FROM actions)")
        try:
            import enrich
            enrich.refresh_volumes(conn)
            vi = json.loads(db.meta_get("volumes_json", "{}", conn) or "{}")
            import scanner as scanner_mod
            vols = scanner_mod.collect_volumes(scanner_mod.collect_mounts())
            vi["mounted_images"] = vols.get("mounted_images", vi.get("mounted_images", []))
            vi["snapshots"] = vols.get("snapshots", vi.get("snapshots", []))
            vi["other_mounts"] = vols.get("other_mounts", vi.get("other_mounts", []))
            db.meta_set("volumes_json", json.dumps(vi), conn)
        except Exception:
            pass
        db.meta_set("dashboard_dirty", "1", conn)
        db.meta_set("last_cleanup_at", time.time(), conn)
    progress_cb({"phase": "done", "total": total})
    return {"batch_id": batch_id, "results": results,
            "trashed": sum(1 for r in results if r["status"] == "trashed"),
            "blocked": sum(1 for r in results if r["status"] in ("blocked", "stale")),
            "errors": sum(1 for r in results if r["status"] == "error"),
            "commands_ok": sum(1 for r in results if r["status"] == "done")}


def _journal_entry(conn, batch_id, op, node_id, path, name, psize, lsize, rank, category, rule, status, message, trash_name):
    with db.write_tx(conn):
        cur = conn.execute(
            "INSERT INTO journal(batch_id,ts,op,node_id,original_path,trash_name,psize,lsize,rank,category,rule,name,status,message) "
            "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (batch_id, time.time(), op, node_id, path, trash_name or "", psize or 0, lsize, rank, category,
             rule, name, status, message or ""))
        jid = cur.lastrowid
    return {"journal_id": jid, "status": status, "name": name, "path": path, "psize": psize or 0,
            "trash_name": trash_name or "", "message": message or "", "op": op, "rank": rank}


def _exec_action(conn, it, batch_id):
    aid = it["action"]
    if aid not in ALLOWED_ACTIONS:
        return _journal_entry(conn, batch_id, "command", None, it["path"], it["name"], it.get("psize") or 0,
                              None, it["rank"], it["category"], it["rule"], "blocked",
                              "Action non autorisée.", None)
    argv, timeout, env_extra = ALLOWED_ACTIONS[aid]
    env = dict(os.environ)
    env.update({"HOMEBREW_NO_AUTO_UPDATE": "1", "HOMEBREW_NO_ANALYTICS": "1", "HOMEBREW_NO_ENV_HINTS": "1"})
    env.update(env_extra)
    try:
        p = subprocess.run(argv, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=timeout, env=env)
        out = (p.stdout or b"").decode("utf-8", "replace")
        tail = "\n".join(out.strip().splitlines()[-4:])[:500]
        status = "done" if p.returncode == 0 else "error"
        msg = ("Commande exécutée : " + " ".join(argv[1:]) + ((" — " + tail) if tail else "")) if status == "done" else \
              ("Échec (%d) : %s" % (p.returncode, tail))
    except subprocess.TimeoutExpired:
        status = "error"
        msg = "Délai dépassé pendant l'exécution de la commande."
    except Exception as exc:
        status = "error"
        msg = str(exc)[:200]
    return _journal_entry(conn, batch_id, "command", None, it["path"], it["name"], it.get("psize") or 0,
                          None, it["rank"], it["category"], it["rule"], status, msg, None)


# ---------------------------------------------------------------------------
# Journal: list / restore / purge
# ---------------------------------------------------------------------------
def journal_list(conn, limit=300):
    rows = conn.execute("SELECT * FROM journal ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
    return [dict(r) for r in rows]


def uninstall_windows_app(conn, bundle_id):
    """Run the native uninstaller registered for a Windows application."""
    if not IS_WIN:
        return {"ok": False, "message": "La désinstallation native Windows n'est disponible que sous Windows."}
    row = conn.execute("SELECT * FROM apps WHERE bundle_id=?", (bundle_id,)).fetchone()
    if not row:
        return {"ok": False, "message": "Application introuvable."}
    if row["is_system"]:
        return {"ok": False, "message": "Application système protégée : désinstallation refusée."}
    if row["running"]:
        return {"ok": False, "message": "Fermez l'application avant de la désinstaller."}
    argv = apps_mod.windows_uninstall_argv(row)
    if not argv:
        return {"ok": False, "message": "Aucun désinstalleur natif fiable n'est enregistré pour cette application."}
    batch_id = uuid.uuid4().hex[:12]
    try:
        p = subprocess.run(argv, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=600)
        tail = (p.stdout or b"").decode("utf-8", "replace").strip()
        tail = "\n".join(tail.splitlines()[-4:])[:500]
        ok = p.returncode == 0
        msg = ("Désinstalleur natif exécuté." + ((" " + tail) if tail else "")) if ok else \
              ("Le désinstalleur a renvoyé le code %d : %s" % (p.returncode, tail))
    except subprocess.TimeoutExpired:
        ok, msg = False, "Délai dépassé pendant l'exécution du désinstalleur."
    except Exception as exc:
        ok, msg = False, str(exc)[:200]
    _journal_entry(conn, batch_id, "uninstall", row["node_id"], row["path"], row["name"],
                   row["psize"], None, "B", "applications", row["rule"],
                   "done" if ok else "error", msg, None)
    with db.write_tx(conn):
        db.meta_set("dashboard_dirty", "1", conn)
    return {"ok": ok, "message": msg, "manual": "Relancez une analyse pour actualiser la liste."}


def restore_journal(conn, ids, progress_cb=None):
    progress_cb = progress_cb or (lambda ev: None)
    out = []
    rows = []
    for jid in ids:
        r = conn.execute("SELECT * FROM journal WHERE id=?", (int(jid),)).fetchone()
        if r:
            rows.append(r)
    for i, r in enumerate(rows):
        progress_cb({"phase": "restore", "index": i, "total": len(rows), "name": r["name"]})
        if r["status"] != "trashed" or r["restored_at"] or r["deleted_at"] or not r["trash_name"]:
            out.append({"id": r["id"], "ok": False, "message": "Cet élément n'est pas restaurable (déjà restauré, supprimé ou sans référence corbeille)."})
            continue
        original = r["original_path"]
        parent = parent_path(original) or ROOT
        err = _safe_resolve_for_restore(parent, original)
        if err:
            out.append({"id": r["id"], "ok": False, "message": err})
            continue
        try:
            items = trash_list()
        except OpsError as exc:
            out.append({"id": r["id"], "ok": False, "message": str(exc)})
            continue
        if r["trash_name"] not in items:
            out.append({"id": r["id"], "ok": False, "message": "L'élément n'est plus dans la corbeille (vidée ou renommé)."})
            continue
        ok, msg = _trash_restore_name(r["trash_name"], parent)
        if not ok or not os.path.lexists(original):
            out.append({"id": r["id"], "ok": False, "message": "Finder n'a pas pu restaurer l'élément : " + (msg or "erreur inconnue")})
            continue
        with db.write_tx(conn):
            conn.execute("UPDATE journal SET restored_at=?, status='restored' WHERE id=?", (time.time(), r["id"]))
            try:
                _rescan_restored(conn, original)
            except Exception:
                pass
            db.meta_set("dashboard_dirty", "1", conn)
        out.append({"id": r["id"], "ok": True, "message": "Restauré dans son emplacement d'origine.", "path": original})
    progress_cb({"phase": "done", "total": len(rows)})
    return {"results": out}


def purge_journal(conn, ids, progress_cb=None):
    """Permanently delete journal items that are still in the Trash. Irreversible."""
    progress_cb = progress_cb or (lambda ev: None)
    out = []
    rows = []
    for jid in ids:
        r = conn.execute("SELECT * FROM journal WHERE id=?", (int(jid),)).fetchone()
        if r:
            rows.append(r)
    try:
        current = trash_list()
    except OpsError as exc:
        return {"results": [{"id": None, "ok": False, "message": str(exc)}]}
    for i, r in enumerate(rows):
        progress_cb({"phase": "purge", "index": i, "total": len(rows), "name": r["name"]})
        if r["status"] != "trashed" or r["restored_at"] or r["deleted_at"] or not r["trash_name"]:
            out.append({"id": r["id"], "ok": False, "message": "Élément non concerné (déjà restauré ou supprimé)."})
            continue
        if r["trash_name"] not in current:
            with db.write_tx(conn):
                conn.execute("UPDATE journal SET status='missing', message=? WHERE id=?", ("Absent de la corbeille (vidée manuellement).", r["id"]))
            out.append({"id": r["id"], "ok": False, "message": "L'élément n'est plus dans la corbeille."})
            continue
        ok, msg = _trash_purge_name(r["trash_name"])
        if not ok:
            out.append({"id": r["id"], "ok": False, "message": "Suppression définitive impossible : " + (msg or "erreur inconnue")})
            continue
        current.remove(r["trash_name"])
        with db.write_tx(conn):
            conn.execute("UPDATE journal SET deleted_at=?, status='deleted' WHERE id=?", (time.time(), r["id"]))
            try:
                import enrich
                enrich.refresh_volumes(conn)
            except Exception:
                pass
            db.meta_set("dashboard_dirty", "1", conn)
        out.append({"id": r["id"], "ok": True, "message": "Supprimé définitivement (espace libéré)."})
    progress_cb({"phase": "done", "total": len(rows)})
    return {"results": out}
