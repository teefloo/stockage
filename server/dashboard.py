"""Read-side queries for the API: dashboard, explorer, search, apps, treemap."""
import json
import os
import time

import apps as apps_mod
import db
import duplicates as dup_mod
import ops
import platforms
import rules
from common import (
    CATEGORIES, FLAG_APP_BUNDLE, FLAG_EMPTY, FLAG_GIT, FLAG_HARDLINK_DUP,
    FLAG_HIDDEN, FLAG_ICLOUD, FLAG_INACCESSIBLE, FLAG_MOUNT, FLAG_SPARSE,
    FLAG_SYMLINK, FROZEN, IS_WIN, KIND_DIR, KIND_FILE, KIND_SYMLINK, KIND_TRASHED, KIND_VOLUME,
    LEVELS, RANK_LABELS, RANK_ORDER, RANK_TO_LEVEL, RANKS, app_version, human_size, level_of,
    parent_path, platform_info,
)

PathCache = ops.PathCache


def _split_ids(conn):
    try:
        return {k: int(v) for k, v in json.loads(db.meta_get("split_map_json", "{}", conn) or "{}").items()}
    except Exception:
        return {}


# ---------------------------------------------------------------------------
# Status
# ---------------------------------------------------------------------------
def status_payload(conn, tasks):
    scan_meta = db.meta_get("scan_state", "none", conn)
    try:
        units = conn.execute("SELECT COUNT(*) AS c, COALESCE(SUM(done),0) AS d FROM units").fetchone()
        node_count = conn.execute("SELECT COUNT(*) AS c FROM nodes").fetchone()["c"]
    except Exception:
        units = {"c": 0, "d": 0}
        node_count = 0
    sc_task = tasks.get("scan")
    if sc_task and sc_task.get("status"):
        scan = sc_task["status"]
    else:
        mapped = {"done": "done", "running": "interrupted", "paused": "paused", "error": "error"}.get(scan_meta, scan_meta)
        scan = {"state": mapped, "phase": db.meta_get("scan_phase", "idle", conn),
                "units_done": units["d"], "units_total": units["c"], "entries": node_count,
                "bytes": 0, "errors": 0, "current": "", "elapsed": 0}
        try:
            if scan_meta in ("done", "error"):
                scan["entries"] = int(db.meta_get("last_total_entries", node_count, conn) or node_count)
                scan["bytes"] = int(db.meta_get("last_total_bytes", "0", conn) or 0)
                scan["units_done"] = units["c"]
                fin = db.meta_get("scan_finished", None, conn)
                scan["finished"] = float(fin) if fin else None
        except Exception:
            pass
        if scan_meta == "error":
            scan["error"] = db.meta_get("scan_error", "", conn)
    dup_task = tasks.get("dup")
    if dup_task and dup_task.get("status"):
        dupst = dict(dup_task["status"])
    else:
        dupst = {"state": db.meta_get("dup_state", "idle", conn) or "idle", "phase": db.meta_get("dup_phase", "idle", conn),
                 "groups": int(db.meta_get("dup_groups", "0", conn) or 0),
                 "wasted": int(db.meta_get("dup_wasted", "0", conn) or 0),
                 "computed_at": db.meta_get("dup_computed_at", None, conn)}
    ex_task = tasks.get("exec")
    ex = dict(ex_task) if ex_task else {"state": "idle"}
    ex.pop("thread", None)
    basket_count = conn.execute("SELECT COUNT(*) AS c FROM basket").fetchone()["c"]
    return {
        "scan": scan,
        "duplicates": dupst,
        "execute": ex,
        "basket_count": basket_count,
        "scanned_at": float(db.meta_get("scan_finished", "0", conn) or 0) or None,
        "enriched_at": float(db.meta_get("enriched_at", "0", conn) or 0) or None,
        "last_cleanup_at": float(db.meta_get("last_cleanup_at", "0", conn) or 0) or None,
        "node_count": node_count,
        "db_size": _file_size(db.DB_PATH),
        "home": os.path.expanduser("~"),
        "platform": platform_info(),
        "packaged": FROZEN,
        "app_version": app_version(),
        "server_time": time.time(),
    }


def _file_size(p):
    try:
        return os.path.getsize(p)
    except OSError:
        return 0


# ---------------------------------------------------------------------------
# Dashboard
# ---------------------------------------------------------------------------
DASHBOARD_SCHEMA = 2


def build_dashboard(conn, force=False):
    dirty = db.meta_get("dashboard_dirty", "1", conn) == "1"
    cached = db.meta_get("dashboard_cache", None, conn)
    if cached and not dirty and not force:
        try:
            data = json.loads(cached)
            if data.get("schema") == DASHBOARD_SCHEMA:
                data["volumes"] = _live_volumes(conn)
                return data
        except Exception:
            pass
    data = _compute_dashboard(conn)
    try:
        with db.write_tx(conn):
            db.meta_set("dashboard_cache", json.dumps(data), conn)
            db.meta_set("dashboard_dirty", "0", conn)
    except Exception:
        pass
    data["volumes"] = _live_volumes(conn)
    return data


def _live_volumes(conn):
    try:
        vi = json.loads(db.meta_get("volumes_json", "{}", conn) or "{}")
    except Exception:
        vi = {}
    u = platforms.disk_usage()
    if u["total"]:
        vi.update({"total": u["total"], "free": u["free"], "used": u["used"]})
    return vi


def _compute_dashboard(conn):
    now = time.time()
    resolver = PathCache(conn)
    root = conn.execute("SELECT size, psize, files, dirs FROM nodes WHERE id=1").fetchone()
    # leaf partition by category and rank
    cats = {}
    ranks = {}
    for r in conn.execute(
            "SELECT category, rank, protect, SUM(psize) AS psize, SUM(size) AS size, COUNT(*) AS n "
            "FROM nodes WHERE kind IN (0,2) GROUP BY category, rank, protect"):
        cat = r["category"] or "autres"
        c = cats.setdefault(cat, {"key": cat, "psize": 0, "size": 0, "files": 0, "recoverable": 0})
        c["psize"] += r["psize"]
        c["size"] += r["size"]
        c["files"] += r["n"]
        c["recoverable"] += r["psize"] if (r["protect"] == 0 and r["rank"] in ("S", "A")) else 0
        rk = ranks.setdefault(r["rank"] or "?", {"rank": r["rank"] or "?", "psize": 0, "size": 0, "files": 0,
                                                  "selectable": 0, "locked": 0})
        rk["psize"] += r["psize"]
        rk["size"] += r["size"]
        rk["files"] += r["n"]
        if r["protect"] == 0:
            rk["selectable"] += r["psize"]
        elif r["protect"] == 1:
            rk["locked"] += r["psize"]
    categories = []
    for k, v in cats.items():
        meta = CATEGORIES.get(k, {"label": k, "color": "#8e8e93"})
        v["label"] = meta["label"]
        v["color"] = meta["color"]
        categories.append(v)
    categories.sort(key=lambda x: -x["psize"])
    rank_list = []
    for rk in RANKS:
        v = ranks.get(rk, {"rank": rk, "psize": 0, "size": 0, "files": 0, "selectable": 0, "locked": 0})
        v["label"] = RANK_LABELS[rk]
        v["level"] = level_of(rk)
        rank_list.append(v)
    rank_map = {r["rank"]: r for r in rank_list}
    level_list = []
    for lv in LEVELS:
        agg = {"key": lv["key"], "label": lv["label"], "short": lv["short"],
               "description": lv["description"], "color": lv["color"], "bg": lv["bg"],
               "ranks": lv["ranks"], "psize": 0, "files": 0, "selectable": 0, "locked": 0}
        for rk in lv["ranks"]:
            rmap = rank_map.get(rk)
            if rmap:
                agg["psize"] += rmap["psize"]
                agg["files"] += rmap["files"]
                agg["selectable"] += rmap["selectable"]
                agg["locked"] += rmap["locked"]
        level_list.append(agg)
    level_map = {lv["key"]: lv for lv in level_list}

    # large nodes that start a new rule (dirs / volumes / files like Docker.raw)
    big = []
    rows = conn.execute(
        "SELECT n.id, n.parent_id, n.name, n.kind, n.psize, n.size, n.files, n.flags, n.mtime, n.rank, n.protect, n.category, n.rule, "
        "p.rule AS prule, p.category AS pcat FROM nodes n JOIN nodes p ON p.id = n.parent_id "
        "WHERE n.psize >= 104857600 AND n.kind IN (1,3,0) ORDER BY n.psize DESC LIMIT 1500").fetchall()
    for r in rows:
        if r["prule"] == r["rule"] and r["pcat"] == r["category"]:
            continue
        big.append(r)
    # recommendations: selectable rule roots with rank S/A/B, and any rule root with protect 0
    app_rules = {"app", "app_active", "app_idle", "app_system"}
    top_skip_rules = {"root", "structural", "structural_soft", "structural_locked", "home_root",
                      "library_root", "projects_root", "github_root", "system_sealed", "system_var"}
    recs = []
    seen_rules = {}
    for r in big:
        if r["protect"] != 0 or r["rank"] not in ("S", "A", "B"):
            continue
        if r["rule"] in app_rules or r["rule"].startswith("app_") or r["name"] == "Contents":
            continue
        if r["psize"] < 50 * 1024 * 1024:
            continue
        meta = rules.RULES.get(r["rule"], {})
        recs.append({
            "id": r["id"], "name": r["name"], "path": resolver.path(r["id"]),
            "psize": r["psize"], "rank": r["rank"], "level": level_of(r["rank"]), "category": r["category"],
            "rule": r["rule"], "label": meta.get("label", r["rule"]),
            "summary": meta.get("summary", ""), "regenerate": meta.get("regenerate", ""),
            "consequence": meta.get("consequence", ""), "confidence": meta.get("confidence", ""),
            "files": r["files"], "mtime": r["mtime"], "kind": r["kind"],
        })
    recs.sort(key=lambda x: (-(x["psize"] * (0.6 if x["rank"] == "B" else 1.0)), RANK_ORDER.get(x["rank"], 9)))
    # top folders by raw size (rule roots + top-level)
    tops = []
    for r in big[:400]:
        meta = rules.RULES.get(r["rule"], {})
        if r["rule"] in top_skip_rules or r["rule"] in app_rules or r["rule"].startswith("app_") or (r["flags"] & FLAG_APP_BUNDLE):
            continue
        tops.append({
            "id": r["id"], "name": r["name"], "path": resolver.path(r["id"]), "psize": r["psize"],
            "rank": r["rank"], "category": r["category"], "rule": r["rule"],
            "label": meta.get("label", r["rule"]), "protect": r["protect"], "kind": r["kind"],
            "is_app": bool(r["flags"] & FLAG_APP_BUNDLE),
        })
    tops.sort(key=lambda x: -x["psize"])
    # apps
    app_rows = conn.execute("SELECT bundle_id, name, path, psize, files, running, last_used, related_json, is_system, rule FROM apps").fetchall()
    app_tops = []
    for a in app_rows:
        try:
            rel = json.loads(a["related_json"] or "[]")
        except Exception:
            rel = []
        rel_total = sum(x.get("psize") or 0 for x in rel)
        app_tops.append({"bundle_id": a["bundle_id"], "name": a["name"], "path": a["path"],
                         "psize": a["psize"], "related": rel_total, "total": (a["psize"] or 0) + rel_total,
                         "running": bool(a["running"]), "last_used": a["last_used"], "is_system": bool(a["is_system"])})
    app_tops.sort(key=lambda x: -x["total"])
    # actions
    actions = []
    for a in conn.execute("SELECT * FROM actions WHERE enabled=1 ORDER BY psize DESC"):
        actions.append({"id": a["id"], "title": a["title"], "description": a["description"],
                        "path": a["path"], "psize": a["psize"], "rank": a["rank"],
                        "category": a["category"], "rule": a["rule"],
                        "details": json.loads(a["details"] or "{}")})
    # errors
    err_count = conn.execute("SELECT COUNT(*) AS c FROM errors").fetchone()["c"]
    err_rows = conn.execute("SELECT path, err FROM errors ORDER BY id LIMIT 400").fetchall()
    # keep the most informative ones (shallow paths first)
    err_rows = sorted(err_rows, key=lambda e: (e["path"].count("/"), e["path"]))[:24]
    try:
        vi = json.loads(db.meta_get("volumes_json", "{}", conn) or "{}")
    except Exception:
        vi = {}
    scanned = {"psize": root["psize"] if root else 0, "size": root["size"] if root else 0,
               "files": root["files"] if root else 0, "dirs": root["dirs"] if root else 0}
    dup_wasted = int(db.meta_get("dup_wasted", "0", conn) or 0)
    return {
        "generated_at": now,
        "schema": DASHBOARD_SCHEMA,
        "scanned": scanned,
        "categories": categories,
        "ranks": rank_list,
        "levels": level_list,
        "recoverable": {
            "S": rank_map["S"]["selectable"], "A": rank_map["A"]["selectable"],
            "B": rank_map["B"]["psize"],
            "green": level_map["green"]["selectable"],
            "blue": level_map["blue"]["selectable"],
            "orange": level_map["orange"]["psize"],
            "red": level_map["red"]["psize"],
            "gray": level_map["gray"]["psize"],
            "recommended": rank_map["S"]["selectable"] + rank_map["A"]["selectable"],
            # même base que la répartition par risque (psize total du rang B),
            # avec le détail verrouillé / déverrouillable pour rester cohérent.
            "optional": rank_map["B"]["psize"],
            "optional_selectable": rank_map["B"]["selectable"],
            "optional_locked": rank_map["B"]["locked"],
            "locked_D": rank_map["D"]["psize"] if rank_map["D"]["psize"] else rank_map["D"]["locked"],
        },
        "recommendations": recs[:14],
        "top_folders": tops[:12],
        "top_apps": app_tops[:8],
        "app_count": len(app_rows),
        "actions": actions,
        "duplicates": {"wasted": dup_wasted, "groups": int(db.meta_get("dup_groups", "0", conn) or 0),
                       "computed_at": db.meta_get("dup_computed_at", None, conn)},
        "inaccessible": {"count": err_count, "samples": [{"path": e["path"], "error": e["err"]} for e in err_rows]},
        "volumes_raw": vi,
        "basket_count": conn.execute("SELECT COUNT(*) AS c FROM basket").fetchone()["c"],
        "journal_count": conn.execute("SELECT COUNT(*) AS c FROM journal").fetchone()["c"],
    }


# ---------------------------------------------------------------------------
# Explorer: children, node detail, treemap
# ---------------------------------------------------------------------------
def _fmt_node(conn, r, resolver):
    meta = rules.RULES.get(r["rule"], {})
    return {
        "id": r["id"], "parent_id": r["parent_id"], "name": r["name"], "kind": r["kind"],
        "size": r["size"], "psize": r["psize"], "files": r["files"], "dirs": r["dirs"],
        "mtime": r["mtime"], "ctime": r["ctime"], "atime": r["atime"],
        "flags": r["flags"], "hidden": bool(r["flags"] & FLAG_HIDDEN),
        "rank": r["rank"], "level": level_of(r["rank"]), "protect": r["protect"],
        "category": r["category"], "rule": r["rule"],
        "label": meta.get("label", r["rule"]), "summary": meta.get("summary", ""),
        "consequence": meta.get("consequence", ""),
        "confidence": meta.get("confidence", ""), "path": resolver.path(r["id"]) if resolver else None,
        "expandable": r["kind"] == KIND_DIR and (r["files"] + r["dirs"]) > 0,
    }


def get_children(conn, parent_id, sort="size", limit=400):
    resolver = PathCache(conn)
    p = conn.execute("SELECT * FROM nodes WHERE id=?", (parent_id,)).fetchone()
    if not p:
        return None
    order = "psize DESC, name COLLATE NOCASE ASC"
    if sort == "name":
        order = "name COLLATE NOCASE ASC"
    elif sort == "mtime":
        order = "mtime DESC"
    elif sort == "rank":
        order = ("CASE rank WHEN 'S' THEN 0 WHEN 'A' THEN 1 WHEN 'B' THEN 2 WHEN 'C' THEN 3 "
                 "WHEN '?' THEN 4 WHEN 'D' THEN 5 ELSE 6 END ASC, psize DESC")
    total = conn.execute("SELECT COUNT(*) AS c FROM nodes WHERE parent_id=?", (parent_id,)).fetchone()["c"]
    rows = conn.execute(
        "SELECT * FROM nodes WHERE parent_id=? ORDER BY " + order + " LIMIT ?", (parent_id, limit)).fetchall()
    out = [_fmt_node(conn, r, resolver) for r in rows]
    in_basket = set()
    try:
        in_basket = {r["node_id"] for r in conn.execute("SELECT node_id FROM basket WHERE node_id IS NOT NULL")}
    except Exception:
        pass
    for o in out:
        o["in_basket"] = o["id"] in in_basket
    pmeta = rules.RULES.get(p["rule"], {})
    return {
        "parent": {
            "id": p["id"], "name": p["name"], "path": resolver.path(p["id"]), "kind": p["kind"],
            "psize": p["psize"], "size": p["size"], "files": p["files"], "dirs": p["dirs"],
            "rank": p["rank"], "level": level_of(p["rank"]), "protect": p["protect"],
            "category": p["category"], "rule": p["rule"],
            "label": pmeta.get("label", p["rule"]), "mtime": p["mtime"], "flags": p["flags"],
            "parent_id": p["parent_id"],
        },
        "children": out, "total_children": total, "truncated": total > len(out),
    }


def node_detail(conn, nid):
    resolver = PathCache(conn)
    r = conn.execute("SELECT * FROM nodes WHERE id=?", (nid,)).fetchone()
    if not r:
        return None
    path = resolver.path(nid)
    meta = rules.RULES.get(r["rule"], rules.RULES["unknown_protected"])
    flags = r["flags"]
    extra = {}
    try:
        extra = json.loads(r["extra"]) if r["extra"] else {}
    except Exception:
        extra = {}
    flag_list = []
    if flags & FLAG_SYMLINK:
        flag_list.append("Lien symbolique" + ((" → " + extra.get("target", "")) if extra.get("target") else "") + " (le lien n'est jamais suivi)")
    if flags & FLAG_HARDLINK_DUP:
        flag_list.append("Lien physique (hard link) : taille physique déjà comptée sur un autre chemin")
    if flags & FLAG_SPARSE:
        flag_list.append("Fichier creux (sparse) : taille logique très supérieure à l'espace réellement occupé")
    if flags & FLAG_ICLOUD:
        flag_list.append("Fichier iCloud non téléchargé (placeholder .icloud) : aucune donnée locale")
    if flags & FLAG_INACCESSIBLE:
        flag_list.append("Accès refusé par le système lors de l'analyse")
    if flags & FLAG_MOUNT:
        flag_list.append("Point de montage d'un volume")
    if flags & FLAG_GIT:
        flag_list.append("Dépôt Git détecté (.git présent)")
    if flags & FLAG_APP_BUNDLE:
        flag_list.append("Paquet d'application (.app)")
    if flags & FLAG_HIDDEN:
        flag_list.append("Fichier ou dossier caché")
    if flags & FLAG_EMPTY:
        flag_list.append("Dossier vide")
    # app context
    app_info = None
    a = conn.execute("SELECT * FROM apps WHERE node_id=?", (nid,)).fetchone()
    if not a and path:
        for cand in conn.execute("SELECT * FROM apps"):
            try:
                rel = json.loads(cand["related_json"] or "[]")
            except Exception:
                rel = []
            for it in rel:
                if it.get("node_id") == nid:
                    a = cand
                    app_info = {"related_kind": it.get("kind"), "relation": "Donnée associée"}
                    break
            if a:
                break
    if a:
        services = []
        try:
            services = json.loads(a["services"] or "[]")
        except Exception:
            services = []
        procs = []
        try:
            for pid, comm in apps_mod.list_processes():
                if comm == a["path"] or comm.startswith(a["path"] + "/"):
                    procs.append({"pid": pid, "comm": comm})
                    if len(procs) >= 6:
                        break
        except Exception:
            pass
        app_info = dict(app_info or {})
        app_info.update({
            "bundle_id": a["bundle_id"], "name": a["name"], "app_path": a["path"], "version": a["version"],
            "running": bool(a["running"]) or bool(procs), "pids": procs, "services": services,
            "last_used": a["last_used"], "use_count": a["use_count"], "is_system": bool(a["is_system"]),
        })
    # project context (nearest project ancestor or self)
    proj = None
    if path:
        cur = path
        while cur and cur != "/":
            prow = conn.execute("SELECT * FROM projects WHERE path=?", (cur,)).fetchone()
            if prow:
                proj = {"path": prow["path"], "is_git": bool(prow["is_git"]), "dirty": bool(prow["dirty"]),
                        "dirty_files": prow["dirty_files"], "last_commit": prow["last_commit"],
                        "branch": prow["branch"], "last_active": prow["last_active"],
                        "active": bool(prow["active"]) if "active" in prow.keys() else None}
                break
            cur = parent_path(cur)
    in_basket = conn.execute("SELECT id, unlock FROM basket WHERE node_id=?", (nid,)).fetchone()
    children = []
    if r["kind"] == KIND_DIR and (r["files"] + r["dirs"]) > 0:
        for c in conn.execute("SELECT * FROM nodes WHERE parent_id=? ORDER BY psize DESC LIMIT 6", (nid,)):
            children.append({"id": c["id"], "name": c["name"], "psize": c["psize"], "rank": c["rank"],
                             "category": c["category"], "kind": c["kind"], "flags": c["flags"]})
    protect_label = {0: "Sélectionnable", 1: "Verrouillé (déverrouillage explicite requis)", 2: "Protégé — suppression impossible"}[r["protect"]]
    return {
        "id": r["id"], "parent_id": r["parent_id"], "name": r["name"], "path": path, "kind": r["kind"],
        "size": r["size"], "psize": r["psize"], "files": r["files"], "dirs": r["dirs"],
        "mtime": r["mtime"], "ctime": r["ctime"], "atime": r["atime"], "flags": flags,
        "flag_list": flag_list, "extra": extra,
        "rank": r["rank"], "rank_label": RANK_LABELS.get(r["rank"], ""), "protect": r["protect"],
        "level": level_of(r["rank"]), "level_label": next((lv["label"] for lv in LEVELS if lv["key"] == level_of(r["rank"])), ""),
        "protect_label": protect_label, "category": r["category"],
        "category_label": CATEGORIES.get(r["category"], {}).get("label", r["category"]),
        "rule": {
            "key": r["rule"], "label": meta.get("label", r["rule"]), "summary": meta.get("summary", ""),
            "regenerate": meta.get("regenerate", ""), "consequence": meta.get("consequence", ""),
            "confidence": meta.get("confidence", "moyenne"),
        },
        "app": app_info, "project": proj, "in_basket": dict(in_basket) if in_basket else None,
        "children_preview": children,
        "dates_note": "Création = date de naissance du fichier. Modification = mtime. Dernier accès = atime (peu fiable). Dernière utilisation réelle : non disponible pour les fichiers ; pour les applications, date fournie par le système si disponible.",
    }


def search(conn, params):
    now = time.time()
    q = (params.get("q") or "").strip()
    limit = min(300, max(1, int(params.get("limit") or 150)))
    where = ["n.kind IN (0,2) OR (n.kind = 1)"]
    args = []
    if q:
        esc = q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        where.append("n.name LIKE ? ESCAPE '\\'")
        args.append("%" + esc + "%")
    min_size = params.get("min_size_mb")
    max_size = params.get("max_size_mb")
    if min_size not in (None, ""):
        where.append("n.psize >= ?")
        args.append(int(float(min_size) * 1024 * 1024))
    if max_size not in (None, ""):
        where.append("n.psize <= ?")
        args.append(int(float(max_size) * 1024 * 1024))
    categories = [c for c in (params.get("category") or "").split(",") if c]
    if categories:
        where.append("n.category IN (%s)" % ",".join("?" * len(categories)))
        args += categories
    ranks = [r for r in (params.get("rank") or "").split(",") if r]
    level = params.get("level")
    if level:
        ranks_in = [rk for rk, lv in RANK_TO_LEVEL.items() if lv == level]
        if not ranks:
            ranks = ranks_in
    if ranks:
        where.append("n.rank IN (%s)" % ",".join("?" * len(ranks)))
        args += ranks
    rules_f = [r for r in (params.get("rule") or "").split(",") if r]
    if rules_f:
        where.append("n.rule IN (%s)" % ",".join("?" * len(rules_f)))
        args += rules_f
    kind = params.get("kind")
    if kind == "dir":
        where.append("n.kind = 1")
    elif kind == "file":
        where.append("n.kind IN (0,2)")
    elif kind == "app":
        where.append("(n.flags & %d) != 0" % FLAG_APP_BUNDLE)
    selectable = params.get("selectable")
    if selectable == "1":
        where.append("n.protect = 0")
    elif selectable == "0":
        where.append("n.protect > 0")
    hidden = params.get("hidden")
    if hidden == "0":
        where.append("(n.flags & %d) = 0" % FLAG_HIDDEN)
    if params.get("hide_inaccessible") == "1":
        where.append("(n.flags & %d) = 0" % FLAG_INACCESSIBLE)
    mod_max = params.get("modified_within_days")
    if mod_max not in (None, ""):
        where.append("n.mtime >= ?")
        args.append(now - float(mod_max) * 86400)
    mod_min = params.get("modified_older_days")
    if mod_min not in (None, ""):
        where.append("n.mtime <= ?")
        args.append(now - float(mod_min) * 86400)
    sort = params.get("sort") or "psize"
    order = {
        "psize": "n.psize DESC, n.name COLLATE NOCASE",
        "size": "n.size DESC, n.name COLLATE NOCASE",
        "mtime_asc": "n.mtime ASC",
        "mtime_desc": "n.mtime DESC",
        "name": "n.name COLLATE NOCASE ASC",
        "rank": ("CASE n.rank WHEN 'S' THEN 0 WHEN 'A' THEN 1 WHEN 'B' THEN 2 WHEN 'C' THEN 3 "
                 "WHEN '?' THEN 4 WHEN 'D' THEN 5 ELSE 6 END ASC, n.psize DESC"),
    }.get(sort, "n.psize DESC, n.name COLLATE NOCASE")
    sql = ("SELECT n.id, n.parent_id, n.name, n.kind, n.size, n.psize, n.files, n.dirs, n.mtime, n.ctime, n.atime, n.flags, "
           "n.rank, n.protect, n.category, n.rule FROM nodes n WHERE (" + ") AND (".join(where) + ") ORDER BY " + order + " LIMIT ?")
    args.append(limit + 1)
    rows = conn.execute(sql, args).fetchall()
    more = len(rows) > limit
    rows = rows[:limit]
    resolver = PathCache(conn)
    out = [_fmt_node(conn, r, resolver) for r in rows]
    for o in out:
        o.pop("expandable", None)
    return {"results": out, "more": more, "count": len(out), "query": q}


def treemap(conn, parent_id, max_depth=3, max_children=60):
    resolver = PathCache(conn)

    def build(nid, depth):
        n = conn.execute("SELECT id, name, kind, psize, size, files, rank, category, protect, rule, flags FROM nodes WHERE id=?", (nid,)).fetchone()
        if not n:
            return None
        meta = rules.RULES.get(n["rule"], {})
        node = {"id": n["id"], "name": n["name"], "kind": n["kind"], "psize": n["psize"],
                "rank": n["rank"], "level": level_of(n["rank"]), "category": n["category"],
                "protect": n["protect"], "label": meta.get("label", n["rule"]), "value": n["psize"]}
        if n["kind"] == KIND_DIR and depth < max_depth:
            kids = conn.execute("SELECT id, psize, kind FROM nodes WHERE parent_id=? AND psize > 0 ORDER BY psize DESC LIMIT ?",
                                (n["id"], max_children + 1)).fetchall()
            if len(kids) > max_children:
                kids = kids[:max_children]
            children = []
            for k in kids:
                if k["psize"] <= 0:
                    continue
                # do not recurse into single-file sparse/leaf-heavy dirs at last level
                children.append(build(k["id"], depth + 1))
            children = [c for c in children if c]
            if children:
                node["children"] = children
        return node

    root = build(parent_id, 0)
    if not root:
        return None
    root["path"] = resolver.path(parent_id)
    return root


# ---------------------------------------------------------------------------
# Applications
# ---------------------------------------------------------------------------
def apps_payload(conn):
    sid = _split_ids(conn)
    procs = apps_mod.list_processes()
    running_paths = [c for _, c in procs]
    resolver = PathCache(conn)
    out = []
    for a in conn.execute("SELECT * FROM apps ORDER BY name COLLATE NOCASE"):
        try:
            rel = json.loads(a["related_json"] or "[]")
        except Exception:
            rel = []
        existing = []
        seen = set()
        for it in rel:
            if it.get("node_id") in seen:
                continue
            seen.add(it.get("node_id"))
            n = conn.execute("SELECT id, psize, files, rank, protect, rule, category, kind, flags FROM nodes WHERE id=?", (it.get("node_id"),)).fetchone()
            if not n or n["kind"] == KIND_TRASHED:
                continue
            meta = rules.RULES.get(n["rule"], {})
            item = {"node_id": n["id"], "path": it["path"], "name": it["name"], "psize": n["psize"],
                    "files": n["files"], "rank": n["rank"], "protect": n["protect"],
                    "rule": n["rule"], "category": n["category"], "label": meta.get("label", n["rule"]),
                    "kind": it.get("kind", "data"), "summary": meta.get("summary", ""),
                    "root": it.get("root"), "consequence": meta.get("consequence", "")}
            existing.append(item)
        existing.sort(key=lambda x: -x["psize"])
        caches = [x for x in existing if x["kind"] == "cache"]
        data = [x for x in existing if x["kind"] != "cache"]
        running_now = bool(a["running"]) or any(p == a["path"] or p.startswith(a["path"] + "/") for p in running_paths)
        try:
            services = json.loads(a["services"] or "[]")
        except Exception:
            services = []
        try:
            ainfo = json.loads(a["info"] or "{}") if a["info"] else {}
        except Exception:
            ainfo = {}
        can_native_uninstall = bool(IS_WIN and ainfo.get("uninstall") and not a["is_system"])
        out.append({
            "bundle_id": a["bundle_id"], "name": a["name"], "path": a["path"], "version": a["version"],
            "can_native_uninstall": can_native_uninstall,
            "psize": a["psize"], "files": a["files"], "mtime": a["mtime"], "ctime": a["ctime"],
            "last_used": a["last_used"], "use_count": a["use_count"], "running": running_now,
            "running_pids": a["running_pids"], "services": services, "related": existing,
            "caches_total": sum(x["psize"] for x in caches), "data_total": sum(x["psize"] for x in data),
            "related_total": sum(x["psize"] for x in existing),
            "total": (a["psize"] or 0) + sum(x["psize"] for x in existing),
            "is_system": bool(a["is_system"]), "node_id": a["node_id"], "rule": a["rule"],
            "rank": rules.RULES.get(a["rule"], {}).get("rank", "B"),
            "level": level_of(rules.RULES.get(a["rule"], {}).get("rank", "B")),
            "caches": caches, "data": data,
        })
    out.sort(key=lambda x: -x["total"])
    return {"apps": out}


def shared_path(conn, path):
    """Return id, path, psize for a path if it exists in the index."""
    try:
        root_row = conn.execute("SELECT unit FROM nodes WHERE id=1").fetchone()
        scan_root = ((root_row["unit"] if root_row else None) or "/").rstrip("/")
        if scan_root and path.lower().startswith(scan_root.lower() + "/"):
            path = path[len(scan_root) + 1:]
    except Exception:
        pass
    parts = [p for p in path.split("/") if p]
    cur = 1
    for part in parts:
        r = conn.execute("SELECT id FROM nodes WHERE parent_id=? AND name=?", (cur, part)).fetchone()
        if not r:
            return None
        cur = r["id"]
    n = conn.execute("SELECT id, psize, name, kind FROM nodes WHERE id=?", (cur,)).fetchone()
    return dict(n) if n else None
