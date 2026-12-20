"""Post-scan enrichment: Git activity, node_modules/venv context, apps and
their related data, residues, agent tool versions, simulator devices, and
managed cleanup actions."""
import json
import os
import plistlib
import re
import subprocess
import time
from collections import defaultdict

import db
import platforms
import rules
from common import (
    CACHES, CONTAINERS, GROUPCONTAINERS, HOME, IS_MAC, IS_WIN, KIND_DIR, LIB, ROOT,
    age_days, base_name, parent_path, under,
)

if IS_WIN:
    APP_DATA_ROOTS = [
        ("caches", HOME + "/AppData/Local"),
        ("appsupport", HOME + "/AppData/Roaming"),
        ("programdata", ROOT + "ProgramData"),
    ]
else:
    APP_DATA_ROOTS = [
        ("appsupport", HOME + "/Library/Application Support"),
        ("caches", HOME + "/Library/Caches"),
        ("containers", HOME + "/Library/Containers"),
        ("group", HOME + "/Library/Group Containers"),
        ("prefs", HOME + "/Library/Preferences"),
        ("httpstorages", HOME + "/Library/HTTPStorages"),
        ("webkit", HOME + "/Library/WebKit"),
        ("saved", HOME + "/Library/Saved Application State"),
        ("scripts", HOME + "/Library/Application Scripts"),
        ("logs", HOME + "/Library/Logs"),
    ]

GIT_BIN = platforms.which("git") or "/usr/bin/git"

CACHE_RULES = {
    "cache_app", "cache_browser", "browser_cache", "cache_updater", "cache_generic",
    "cache_system_user", "residue_cache", "app_cache_dir", "cache_playwright",
    "cache_homebrew", "cache_agent",
}


def _run_env(argv, timeout=10, env_extra=None):
    env = dict(os.environ)
    env.update({"GIT_OPTIONAL_LOCKS": "0", "GIT_TERMINAL_PROMPT": "0", "LC_ALL": "C"})
    if env_extra:
        env.update(env_extra)
    try:
        p = subprocess.run(argv, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                           timeout=timeout, env=env)
        return p.returncode, p.stdout.decode("utf-8", "replace")
    except Exception:
        return 1, ""


def _split_ids(conn):
    try:
        return {k: int(v) for k, v in json.loads(db.meta_get("split_map_json", "{}", conn) or "{}").items()}
    except Exception:
        return {}


def _children(conn, pid):
    return conn.execute(
        "SELECT id, name, kind, size, psize, files, flags, mtime, category, rank, protect, rule, extra "
        "FROM nodes WHERE parent_id=? ORDER BY psize DESC", (pid,)).fetchall()


def _update_ctx(conn, nid, key):
    r = rules.RULES[key]
    conn.execute("UPDATE nodes SET category=?, rank=?, protect=?, rule=? WHERE id=?",
                 (r["category"], r["rank"], r["protect"], key, nid))


# ---------------------------------------------------------------------------
# Projects & Git
# ---------------------------------------------------------------------------
def enrich_projects(conn, check_stop):
    from ops import PathCache
    resolver = PathCache(conn)
    rows = conn.execute(
        "SELECT id, name, psize, files, mtime FROM nodes WHERE rule IN ('project','project_active','project_idle') AND kind=?",
        (KIND_DIR,)).fetchall()
    projects = {}
    for r in rows:
        if check_stop():
            return projects
        path = resolver.path(r["id"])
        if not path:
            continue
        git_dir = os.path.join(path, ".git")
        is_git = os.path.exists(git_dir)
        dirty = 0
        dirty_files = 0
        last_commit = None
        branch = ""
        last_active = r["mtime"] or 0
        kind = "git" if is_git else "folder"
        if is_git:
            rc, out = _run_env([GIT_BIN, "-C", path, "status", "--porcelain"], timeout=8)
            if rc == 0:
                lines = [l for l in out.splitlines() if l.strip()]
                dirty_files = len(lines)
                dirty = 1 if dirty_files else 0
            rc, out = _run_env([GIT_BIN, "-C", path, "log", "-1", "--format=%ct"], timeout=6)
            if rc == 0 and out.strip().isdigit():
                last_commit = float(out.strip())
            rc, out = _run_env([GIT_BIN, "-C", path, "rev-parse", "--abbrev-ref", "HEAD"], timeout=5)
            if rc == 0:
                branch = out.strip()[:80]
            if last_commit:
                last_active = max(last_active, last_commit)
        now = time.time()
        active = bool(dirty) or (now - last_active) < 45 * 86400
        key = "project_active" if active else "project_idle"
        _update_ctx(conn, r["id"], key)
        rec = {"path": path, "name": r["name"], "psize": r["psize"], "files": r["files"],
               "is_git": 1 if is_git else 0, "dirty": dirty, "dirty_files": dirty_files,
               "last_commit": last_commit, "branch": branch, "last_active": last_active,
               "kind": kind, "active": 1 if active else 0, "node_id": r["id"],
               "sys_path": path}
        projects[path] = rec
        conn.execute(
            "INSERT INTO projects(path,name,psize,files,is_git,dirty,last_commit,branch,dirty_files,last_active,kind,sys_path) "
            "VALUES(?,?,?,?,?,?,?,?,?,?,?,?) ON CONFLICT(path) DO UPDATE SET psize=excluded.psize, files=excluded.files, "
            "is_git=excluded.is_git, dirty=excluded.dirty, last_commit=excluded.last_commit, branch=excluded.branch, "
            "dirty_files=excluded.dirty_files, last_active=excluded.last_active, kind=excluded.kind",
            (path, r["name"], r["psize"], r["files"], rec["is_git"], dirty, last_commit, branch,
             dirty_files, last_active, kind, path))
    return projects


def _nearest_project(path, projects):
    p = parent_path(path)
    while p:
        if p in projects:
            return projects[p]
        np = parent_path(p)
        if np == p:
            break
        p = np
    return None


def enrich_project_deps(conn, projects):
    if not projects:
        return
    from ops import PathCache
    resolver = PathCache(conn)
    dep_rules = {"node_modules": "node_modules", "python_venv": "python_venv",
                 "build_output": "build_output"}
    rows = conn.execute(
        "SELECT id, rule FROM nodes WHERE kind=? AND rule IN ('node_modules','python_venv','build_output',"
        "'node_modules_active','python_venv_active','build_output_active')",
        (KIND_DIR,)).fetchall()
    for r in rows:
        path = resolver.path(r["id"])
        if not path:
            continue
        proj = _nearest_project(path, projects)
        if not proj:
            continue
        base = r["rule"].replace("_active", "")
        if base not in dep_rules:
            continue
        if proj["active"]:
            _update_ctx(conn, r["id"], base + "_active")
        else:
            _update_ctx(conn, r["id"], base)
        conn.execute("UPDATE projects SET has_node_modules=1 WHERE path=? AND ?='node_modules'",
                     (proj["path"], base))


# ---------------------------------------------------------------------------
# Applications & related data
# ---------------------------------------------------------------------------
def _alias_bid(apps, predicate):
    for a in apps:
        if predicate(a):
            return a["bundle_id"]
    return None


def enrich_apps(conn, check_stop):
    try:
        app_list = json.loads(db.meta_get("apps_json", "[]", conn) or "[]")
    except Exception:
        app_list = []
    by_id = {a["bundle_id"]: a for a in app_list}
    by_id_low = {a["bundle_id"].lower(): a for a in app_list}
    chrome_bid = _alias_bid(app_list, lambda a: a["bundle_id"] == "com.google.Chrome") or \
        _alias_bid(app_list, lambda a: "chrome" in a["name"].lower())
    antigravity_bid = _alias_bid(app_list, lambda a: a["bundle_id"] == "com.google.antigravity") or \
        _alias_bid(app_list, lambda a: "antigravity" in a["name"].lower() and "ide" not in a["name"].lower())
    freebuff_bid = _alias_bid(app_list, lambda a: "freebuff" in a["name"].lower())
    now = time.time()
    sid = _split_ids(conn)

    def match_bid(name, kind, rule_key):
        low = name.lower()
        stripped = low
        if kind == "prefs" and stripped.endswith(".plist"):
            stripped = stripped[:-6]
        elif kind == "saved" and stripped.endswith(".savedstate"):
            stripped = stripped[:-11]
        elif kind == "httpstorages":
            for suf in (".binarycookies", ".plist"):
                if stripped.endswith(suf):
                    stripped = stripped[:-len(suf)]
        if stripped in by_id_low:
            return by_id_low[stripped]["bundle_id"]
        if kind == "caches":
            if low == "google" and chrome_bid:
                return chrome_bid
            if low.startswith("com.google.antigravity") and antigravity_bid:
                return antigravity_bid
            if "freebuff" in low and freebuff_bid:
                return freebuff_bid
            if low.startswith("com.apple.") or low in ("homebrew", "ms-playwright", "ms-playwright-mcp", "codex"):
                return None
        if kind == "appsupport":
            if low == "google" and chrome_bid:
                return chrome_bid
            if low in ("codex", "codex web gpt", "browserdatasyncbackups", "comet", "vivaldi", "lunidexrecovery"):
                return None
        if kind in ("containers", "group") and low.startswith("com.apple."):
            return None
        if kind == "containers" and low == "com.docker.docker":
            return by_id_low.get("com.docker.docker", {}).get("bundle_id")
        if kind == "group":
            if low.startswith("group.com.apple."):
                return None
            for bid_l, app in by_id_low.items():
                if bid_l and bid_l in low:
                    return app["bundle_id"]
        if kind == "logs" and low.startswith("com.apple."):
            return None
        if kind in ("caches", "appsupport", "programdata") and IS_WIN:
            if low in ("temp", "microsoft", "packages", "programs", "google", "mozilla", "crashdumps",
                       "d3dscache", "connecteddevicesplatform", "docker", "nvidia corporation",
                       "apple computer", "intel", "comms", "placeholdertilelogofolder", "windows"):
                return None
        m = rules.match_app_by_name(stripped if kind in ("prefs", "saved", "httpstorages", "scripts") else name)
        if m:
            return m[0]
        if IS_WIN and kind in ("caches", "appsupport", "programdata"):
            norm_name = _norm(name)
            if len(norm_name) >= 5:
                for bid_l, app in by_id_low.items():
                    if _norm(app["name"]) == norm_name:
                        return app["bundle_id"]
        return None

    def _root_id(root_path):
        pid = sid.get(root_path)
        if pid:
            return pid
        try:
            from dashboard import shared_path
            sp = shared_path(conn, root_path)
            return sp["id"] if sp else None
        except Exception:
            return None

    related = defaultdict(list)
    for kind, root in APP_DATA_ROOTS:
        pid = _root_id(root)
        if not pid:
            continue
        for c in _children(conn, pid):
            if check_stop():
                return
            bid = match_bid(c["name"], kind, c["rule"])
            if not bid:
                continue
            item = {"node_id": c["id"], "path": root + "/" + c["name"], "name": c["name"],
                    "psize": c["psize"], "files": c["files"], "rule": c["rule"],
                    "rank": c["rank"], "protect": c["protect"], "category": c["category"],
                    "kind": "cache" if (c["rule"] in CACHE_RULES or kind == "caches") else "data",
                    "root": kind}
            if kind == "caches":
                item["kind"] = "cache"
            related[bid].append(item)

    # Xcode developer data (device support, simulator devices, Xcode data)
    xcode_bid = None if IS_WIN else _alias_bid(app_list, lambda a: a["bundle_id"] == "com.apple.dt.Xcode")
    dev_root = _root_id(HOME + "/Library/Developer")
    if xcode_bid and dev_root:
        try:
            from ops import PathCache
            resolver = PathCache(conn)
            dev_rows = conn.execute(
                "WITH RECURSIVE d(id) AS (SELECT id FROM nodes WHERE parent_id=? "
                " UNION ALL SELECT n.id FROM nodes n JOIN d ON n.parent_id=d.id) "
                "SELECT n.id, n.name, n.psize, n.files, n.rule, n.rank, n.protect, n.category, p.rule AS prule "
                "FROM d JOIN nodes n ON n.id=d.id JOIN nodes p ON p.id=n.parent_id "
                "WHERE n.kind=? AND n.rule IN ('xcode_device_support','sim_device','sim_device_unavailable','xcode_data') "
                "AND p.rule != n.rule ORDER BY n.psize DESC", (dev_root, KIND_DIR)).fetchall()
            for c in dev_rows:
                if c["protect"] == 2:
                    continue
                p = resolver.path(c["id"])
                if not p or any(x["node_id"] == c["id"] for x in related[xcode_bid]):
                    continue
                related[xcode_bid].append({
                    "node_id": c["id"], "path": p, "name": c["name"], "psize": c["psize"],
                    "files": c["files"], "rule": c["rule"], "rank": c["rank"], "protect": c["protect"],
                    "category": c["category"], "kind": "data", "root": "developer",
                })
        except Exception:
            pass

    # services / launch agents from app runtime info
    la_root = None if IS_WIN else _root_id(HOME + "/Library/LaunchAgents")
    if la_root:
        la_nodes = {c["name"]: c for c in _children(conn, la_root)}
        for a in app_list:
            for svc in a.get("services") or []:
                nm = os.path.basename(svc.get("path") or "")
                c = la_nodes.get(nm)
                if not c:
                    continue
                p = HOME + "/Library/LaunchAgents/" + nm
                item = {"node_id": c["id"], "path": p, "name": nm, "psize": c["psize"],
                        "files": c["files"], "rule": c["rule"], "rank": c["rank"],
                        "protect": c["protect"], "category": c["category"], "kind": "service",
                        "root": "launchagents", "label": svc.get("label"), "loaded": svc.get("loaded")}
                if not any(x["path"] == p for x in related[a["bundle_id"]]):
                    related[a["bundle_id"]].append(item)

    # update app nodes & table
    for a in app_list:
        if check_stop():
            return
        bid = a["bundle_id"]
        node = None
        nid = None
        try:
            from dashboard import shared_path
            sp = shared_path(conn, a["path"])
            if sp and sp.get("kind") == KIND_DIR:
                node = conn.execute("SELECT id, psize, files FROM nodes WHERE id=?", (sp["id"],)).fetchone()
        except Exception:
            node = None
        if node is None:
            node = conn.execute("SELECT id, psize, files FROM nodes WHERE unit=? AND kind=?",
                                (a["path"], KIND_DIR)).fetchone()
        nid = node["id"] if node else None
        psize = node["psize"] if node else 0
        files = node["files"] if node else 0
        running = bool(a.get("running"))
        lu = a.get("last_used")
        recent_use = lu is not None and (now - lu) < 30 * 86400
        fresh_install = lu is None and a.get("mtime") and (now - a["mtime"]) < 14 * 86400
        if a.get("is_system"):
            rule_key = "app_system"
        elif running or recent_use or fresh_install:
            rule_key = "app_active"
        else:
            rule_key = "app_idle"
        rule = rules.RULES[rule_key]
        if nid:
            conn.execute("UPDATE nodes SET rule=?, category=?, rank=?, protect=? WHERE id=?",
                         (rule_key, rule["category"], rule["rank"], rule["protect"], nid))
        conn.execute(
            "INSERT INTO apps(bundle_id,name,path,version,psize,files,mtime,ctime,last_used,use_count,running,"
            "running_pids,services,related_json,executable,is_system,vendor,node_id,rule,info) "
            "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?) ON CONFLICT(bundle_id) DO UPDATE SET "
            "name=excluded.name,path=excluded.path,version=excluded.version,psize=excluded.psize,files=excluded.files,"
            "mtime=excluded.mtime,ctime=excluded.ctime,last_used=excluded.last_used,use_count=excluded.use_count,"
            "running=excluded.running,running_pids=excluded.running_pids,services=excluded.services,"
            "related_json=excluded.related_json,executable=excluded.executable,is_system=excluded.is_system,"
            "node_id=excluded.node_id,rule=excluded.rule,info=excluded.info",
            (bid, a["name"], a["path"], a.get("version", ""), psize, files, a.get("mtime"), a.get("ctime"),
             lu, a.get("use_count"), 1 if running else 0, a.get("running_pids", ""),
             json.dumps(a.get("services") or []), json.dumps(related.get(bid, [])),
             a.get("executable", ""), a.get("is_system", 0), a.get("vendor", ""), nid, rule_key,
             json.dumps({"uninstall": a.get("uninstall", ""), "vendor": a.get("vendor", "")})))
    # clean apps that no longer exist
    existing = {a["bundle_id"] for a in app_list}
    for r in conn.execute("SELECT bundle_id FROM apps").fetchall():
        if r["bundle_id"] not in existing:
            conn.execute("DELETE FROM apps WHERE bundle_id=?", (r["bundle_id"],))


# ---------------------------------------------------------------------------
# Agent tool versions / simulators / residues
# ---------------------------------------------------------------------------
def _ver_tuple(s):
    return tuple(int(x) for x in re.findall(r"\d+", s))


def enrich_tool_versions(conn, sid):
    for base in (HOME + "/.hermes/tools", HOME + "/.codex-chatgpt-web/versions"):
        pid = sid.get(base)
        if not pid:
            continue
        groups = defaultdict(list)
        for c in _children(conn, pid):
            if c["kind"] != KIND_DIR:
                continue
            m = re.match(r"^(.*?)-(\d[\d.]*(?:[-.][0-9A-Za-z.]+)*)$", c["name"])
            if m:
                prefix, ver = m.group(1), m.group(2)
            else:
                prefix, ver = "", c["name"]
            groups[prefix].append((c, ver))
        for prefix, items in groups.items():
            if len(items) < 2:
                continue
            items_sorted = sorted(items, key=lambda it: _ver_tuple(it[1]), reverse=True)
            newest = items_sorted[0][0]["id"]
            for c, ver in items_sorted[1:]:
                key = "old_tool_version" if base.endswith("tools") or c["rule"] != "agent_runtime" else "agent_tool"
                _update_ctx(conn, c["id"], key)
            # make sure newest keeps a sane rule
            if base.endswith("versions"):
                _update_ctx(conn, newest, "agent_runtime")


def enrich_simulators(conn, sid):
    if not IS_MAC:
        return
    pid = sid.get(HOME + "/Library/Developer/CoreSimulator/Devices")
    if not pid:
        return
    rc, out = _run_env(["/usr/bin/xcrun", "simctl", "list", "devices"], timeout=15)
    states = {}
    for line in out.splitlines():
        m = re.match(r"\s*(.+?)\s+\(([0-9A-Fa-f-]{36})\)\s+\(([^)]+)\)", line)
        if m:
            states[m.group(2).upper()] = (m.group(1).strip(), m.group(3).strip())
    for c in _children(conn, pid):
        if c["kind"] != KIND_DIR:
            continue
        name = c["name"]
        info = {}
        p = HOME + "/Library/Developer/CoreSimulator/Devices/" + name + "/device.plist"
        try:
            with open(p, "rb") as f:
                pl = plistlib.load(f)
            info = {"sim_name": pl.get("name"), "runtime": pl.get("runtime")}
        except Exception:
            pass
        st = states.get(name.upper())
        if st:
            info["sim_name"] = st[0]
            info["state"] = st[1]
        elif states:
            info["state"] = "indisponible"
        unavailable = bool(states) and (name.upper() not in states or st[1].lower() in ("unavailable", "indisponible"))
        key = "sim_device_unavailable" if unavailable else "sim_device"
        _update_ctx(conn, c["id"], key)
        if info:
            conn.execute("UPDATE nodes SET extra=? WHERE id=?", (json.dumps(info), c["id"]))


# ---------------------------------------------------------------------------
# Managed cleanup actions
# ---------------------------------------------------------------------------
def _parse_size(text):
    m = re.search(r"free approximately ([\d.]+)\s*([KMGT]?B)", text, re.I)
    if not m:
        return 0
    mult = {"B": 1, "KB": 1000, "MB": 1000 ** 2, "GB": 1000 ** 3, "TB": 1000 ** 4}
    return int(float(m.group(1)) * mult.get(m.group(2).upper(), 1))


def build_actions(conn, check_stop):
    if check_stop():
        return
    env = {"HOMEBREW_NO_AUTO_UPDATE": "1", "HOMEBREW_NO_ANALYTICS": "1", "HOMEBREW_NO_ENV_HINTS": "1",
           "HOMEBREW_NO_INSTALL_CLEANUP": "1"}
    brew = "/opt/homebrew/bin/brew"
    actions = []
    if not IS_MAC:
        with db.write_tx(conn):
            conn.execute("DELETE FROM actions")
        return
    if os.path.exists(brew):
        rc, out = _run_env([brew, "cleanup", "-n"], timeout=40, env_extra=env)
        text = out.strip()
        psize = _parse_size(text)
        removes = [l for l in text.splitlines() if l.strip().startswith("Would remove")]
        if rc == 0 and ("Would remove" in text or "free approximately" in text):
            actions.append({
                "id": "brew_cleanup",
                "title": "Nettoyage Homebrew (`brew cleanup -s`)",
                "description": "Supprime les anciennes versions de formules et les téléchargements obsolètes conservés par Homebrew. "
                               "Les formules installées ne sont pas touchées. Estimation issue de `brew cleanup -n`.",
                "path": "/opt/homebrew/var/homebrew/tmp",
                "psize": psize or 1,
                "rank": "A", "protect": 0, "category": "dev", "rule": "cache_homebrew",
                "details": json.dumps({"items": len(removes), "sample": removes[-4:], "free_estimate": psize}),
                "enabled": 1,
            })
        if check_stop():
            return
        rc, out = _run_env([brew, "autoremove", "--dry-run"], timeout=40, env_extra=env)
        formulas = []
        for line in out.splitlines():
            line = line.strip()
            if not line or line.startswith("==>") or line.startswith("✔") or "Downloading" in line or "free approximately" in line.lower():
                continue
            if re.match(r"^[a-z0-9@+_.-]+$", line, re.I):
                formulas.append(line)
        if formulas:
            actions.append({
                "id": "brew_autoremove",
                "title": "Dépendances Homebrew inutilisées (`brew autoremove`)",
                "description": "Retire les formules installées uniquement comme dépendances et qui ne sont plus requises par aucune formule installée. "
                               "Liste calculée par `brew autoremove --dry-run`.",
                "path": "/opt/homebrew/Cellar",
                "psize": 0,
                "rank": "B", "protect": 0, "category": "dev", "rule": "homebrew_cellar",
                "details": json.dumps({"formulas": formulas}),
                "enabled": 1,
            })
    # simulator unavailable devices
    rc, out = _run_env(["/usr/bin/xcrun", "simctl", "list", "devices"], timeout=15)
    unavail = 0
    for line in out.splitlines():
        if "(unavailable" in line.lower() or "(indisponible" in line.lower():
            unavail += 1
    if unavail:
        actions.append({
            "id": "simctl_delete_unavailable",
            "title": "Simulateurs iOS obsolètes (`xcrun simctl delete unavailable`)",
            "description": "Retire les simulateurs dont le runtime n'est plus installé.",
            "path": HOME + "/Library/Developer/CoreSimulator/Devices",
            "psize": 0, "rank": "A", "protect": 0, "category": "dev", "rule": "sim_device_unavailable",
            "details": json.dumps({"count": unavail}), "enabled": 1,
        })
    with db.write_tx(conn):
        conn.execute("DELETE FROM actions")
        for a in actions:
            conn.execute(
                "INSERT INTO actions(id,title,description,path,psize,rank,protect,category,rule,details,enabled) "
                "VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                (a["id"], a["title"], a["description"], a["path"], a["psize"], a["rank"], a["protect"],
                 a["category"], a["rule"], a["details"], a["enabled"]))


def refresh_volumes(conn):
    free = platforms.disk_usage()
    try:
        vi = json.loads(db.meta_get("volumes_json", "{}", conn) or "{}")
    except Exception:
        vi = {}
    vi.update(free)
    db.meta_set("volumes_json", json.dumps(vi), conn)


def run(conn, scanner=None, check_stop=None):
    check_stop = check_stop or (lambda: False)
    sid = _split_ids(conn)
    # 1. Projects & deps
    with db.write_tx(conn):
        projects = enrich_projects(conn, check_stop)
        enrich_project_deps(conn, projects)
    if check_stop():
        return
    # 2. Apps & related data
    with db.write_tx(conn):
        enrich_apps(conn, check_stop)
    if check_stop():
        return
    with db.write_tx(conn):
        enrich_tool_versions(conn, sid)
        enrich_simulators(conn, sid)
    # 3. Managed actions (slow: brew dry-runs)
    build_actions(conn, check_stop)
    with db.write_tx(conn):
        refresh_volumes(conn)
        db.meta_set("enriched_at", time.time(), conn)
        db.meta_set("dashboard_dirty", "1", conn)
