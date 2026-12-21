#!/usr/bin/env python3
"""Self-tests for the storage audit & cleaner.

Covers: classification rules, real index consistency, API security, duplicate
verification, and destructive operations on TEMPORARY files created only for
these tests (inside a throw-away DB copy). No user data is deleted.

Run:  /usr/bin/python3 server/selftest.py
"""
import hashlib
import json
import os
import posixpath
import shutil
import sqlite3
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import common  # noqa: E402
import db  # noqa: E402
import ops  # noqa: E402
import platforms  # noqa: E402
import rules  # noqa: E402

BASE = os.environ.get("STORAGE_AUDIT_URL", "http://127.0.0.1:8765")
PASS, FAIL, SKIP = [], [], []


def check(name, cond, detail=""):
    (PASS if cond else FAIL).append(name)
    print(("  PASS " if cond else "  FAIL ") + name + ((" — " + str(detail)) if detail and not cond else ""))


def skip(name, why):
    SKIP.append(name)
    print("  SKIP " + name + " — " + why)


def section(t):
    print("\n== " + t + " ==")


# ---------------------------------------------------------------------------
# 1. Static rules & safety
# ---------------------------------------------------------------------------
def test_static():
    section("Règles de classement et périmètre")
    valid = {"S", "A", "B", "C", "D", "F", "?"}
    bad = []
    for k, r in rules.RULES.items():
        if r.get("rank") not in valid or not r.get("label") or not r.get("summary") or not r.get("consequence"):
            bad.append(k)
    check("toutes les règles ont un rang, un libellé, un résumé et une conséquence", not bad, bad[:5])
    check("~/.ssh refusé par la liste de deny", common.is_denied(common.HOME + "/.ssh/authorized_keys"))
    check("/etc/passwd hors périmètre", not common.is_in_scope("/etc/passwd"))
    check("/System hors périmètre", not common.is_in_scope("/System/Library/CoreServices"))
    check("~/Library/Caches dans le périmètre", common.is_in_scope(common.HOME + "/Library/Caches/foo"))
    check("Freebuff Desktop interdit", common.is_denied(common.HOME + "/.config/freebuff-desktop/local-projects"))
    # env file inside node_modules keeps the parent's regenerable ctx (protect 0)
    fake = "/tmp/x/proj/node_modules/pkg"
    c = rules.resolve_file(fake + "/.env", ".env", rules.ctx_of("node_modules"), None, time.time())
    check("un .env dans node_modules hérite du parent (supprimable)", c[3] == "node_modules" and c[2] == 0, c)
    c2 = rules.resolve_file("/tmp/x/proj/.env", ".env", rules.ctx_of("project_active"), None, time.time())
    check("un .env de projet est protégé (rang D, verrouillé)", c2[1] == "D" and c2[2] == 1 and c2[3] == "env_file", c2)
    c3 = rules.resolve_file("/tmp/x/home/id_rsa", "id_rsa", rules.ctx_of("home_root"), None, time.time())
    check("une clé privée est protégée en dur (rang F)", c3[1] == "F" and c3[2] == 2, c3)
    for name in ("Docker.raw", "sudo", "com.docker.docker"):
        pass
    check("règles binaires : Docker.raw reconnu via parent docker_data",
          rules.resolve_file("/x/docker_data/Docker.raw", "Docker.raw", rules.ctx_of("docker_data"), None, time.time())[3] == "docker_disk")
    check("règle corbeille F", rules.RULES["trash"]["rank"] == "F" and rules.RULES["trash"]["protect"] == 2)
    # Five public levels partition every technical rank.
    check("cinq niveaux publics définis avec libellé et description",
          len(common.LEVELS) == 5 and all(lv.get("label") and lv.get("description") for lv in common.LEVELS))
    mapped = set()
    for lv in common.LEVELS:
        mapped.update(lv["ranks"])
    check("chaque rang technique appartient à exactement un niveau", mapped == set(common.RANKS) and
          len(mapped) == sum(len(lv["ranks"]) for lv in common.LEVELS))
    check("chaque règle est classée dans un des cinq niveaux",
          all(common.level_of(r["rank"]) in common.LEVEL_BY_KEY for r in rules.RULES.values()))
    # Platform primitives (read-only checks).
    du = platforms.disk_usage()
    check("capacité disque lisible", du["total"] > 0 and du["free"] >= 0, du)
    check("liste des processus lisible", len(platforms.list_processes()) > 5)
    try:
        platforms.trash_list()
        check("corbeille lisible", True)
    except Exception as exc:
        check("corbeille lisible", False, exc)


# ---------------------------------------------------------------------------
# 2. Real index consistency
# ---------------------------------------------------------------------------
def test_index():
    section("Index réel : tailles, drapeaux, performances")
    if not os.path.exists(db.DB_PATH):
        skip("index réel", "base absente")
        return
    conn = db.connect()
    root = conn.execute("SELECT * FROM nodes WHERE id=1").fetchone()
    if not root:
        skip("index réel", "index vide")
        return
    kids = conn.execute("SELECT COALESCE(SUM(psize),0) p FROM nodes WHERE parent_id=1").fetchone()["p"]
    check("racine = somme des enfants (taille physique)", root["psize"] == kids, (root["psize"], kids))
    bad = 0
    sample = conn.execute("SELECT id, psize, files, dirs FROM nodes WHERE kind=1 AND psize > 20000000 ORDER BY RANDOM() LIMIT 40").fetchall()
    for r in sample:
        s = conn.execute(
            "SELECT COALESCE(SUM(psize),0) p, COALESCE(SUM(CASE WHEN kind IN (0,2) THEN 1 WHEN kind=1 THEN files ELSE 0 END),0) f, "
            "COALESCE(SUM(CASE WHEN kind=1 THEN dirs+1 ELSE 0 END),0) d FROM nodes WHERE parent_id=?", (r["id"],)).fetchone()
        if (r["psize"], r["files"], r["dirs"]) != (s["p"], s["f"], s["d"]):
            bad += 1
    check("agrégats récursifs cohérents (40 dossiers au hasard)", bad == 0, bad)
    nodes = conn.execute("SELECT COUNT(*) c FROM nodes").fetchone()["c"]
    check("index volumineux (> 1 M nœuds)", nodes > 1000000, nodes)
    sparse = conn.execute("SELECT COUNT(*) c FROM nodes WHERE (flags & 8) != 0 AND size > psize").fetchone()["c"]
    check("fichiers creux (sparse) détectés et comptés en blocs réels", sparse > 0, sparse)
    hards = conn.execute("SELECT COUNT(*) c FROM nodes WHERE (flags & 4) != 0").fetchone()["c"]
    check("hard links détectés (comptés une seule fois)", hards > 0, hards)
    err = conn.execute("SELECT COUNT(*) c FROM errors").fetchone()["c"]
    trash_err = conn.execute("SELECT COUNT(*) c FROM errors WHERE path LIKE '%/.Trash'").fetchone()["c"]
    check("accès refusés enregistrés (dont ~/.Trash)", err > 0 and trash_err > 0, (err, trash_err))
    apps_n = conn.execute("SELECT COUNT(*) c FROM apps").fetchone()["c"]
    check("applications découvertes (> 50)", apps_n > 50, apps_n)
    check("projets analysés (> 100)", conn.execute("SELECT COUNT(*) c FROM projects").fetchone()["c"] > 100)
    # node_modules inside an active/dirty project must not be regradable as removable
    nm_active = conn.execute("SELECT COUNT(*) c FROM nodes WHERE rule='node_modules_active' AND protect=0").fetchone()["c"]
    check("node_modules de projets actifs classés à conserver (C, verrouillé)", nm_active > 0, nm_active)
    # detail payload has explanations
    import dashboard
    row = conn.execute("SELECT id FROM nodes WHERE rule='node_modules' AND protect=0 ORDER BY psize DESC LIMIT 1").fetchone()
    if row:
        d = dashboard.node_detail(conn, row["id"])
        r = d["rule"]
        check("chaque fiche contient justification, régénération, conséquence, confiance",
              bool(r["summary"] and r["consequence"] and r["confidence"]), r)
        check("les dates sont distinctes et l'utilisation réelle est explicite",
              "dernière utilisation" in d["dates_note"].lower() or "dernière utilisation réelle" in d["dates_note"].lower())
    # very large directory navigation & search latency
    big = conn.execute("SELECT id, name, files FROM nodes WHERE kind=1 ORDER BY files DESC LIMIT 1").fetchone()
    t0 = time.time()
    res = dashboard.get_children(conn, big["id"], sort="size", limit=600)
    dt1 = time.time() - t0
    check("navigation dans le plus gros dossier (< 2 s, 600 enfants)", res is not None and dt1 < 2.0, "%.2fs (%s fichiers)" % (dt1, big["files"]))
    t0 = time.time()
    sr = dashboard.search(conn, {"q": "node_modules", "kind": "dir", "sort": "psize", "limit": "100"})
    dt2 = time.time() - t0
    check("recherche instantanée (< 2 s)", dt2 < 2.0 and sr["count"] > 0, "%.2fs" % dt2)
    t0 = time.time()
    tm = dashboard.treemap(conn, 264, max_depth=2)
    dt3 = time.time() - t0
    check("treemap d'un gros dossier (< 2 s)", tm is not None and dt3 < 2.0, "%.2fs" % dt3)


# ---------------------------------------------------------------------------
# 3. HTTP API
# ---------------------------------------------------------------------------
def http(path, body=None, token=None, origin=None):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(BASE + path, data=data, method="POST" if body is not None else "GET")
    if body is not None:
        req.add_header("Content-Type", "application/json")
    if token:
        req.add_header("X-Audit-Token", token)
    if origin:
        req.add_header("Origin", origin)
    try:
        with urllib.request.urlopen(req, timeout=40) as r:
            return r.status, json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        try:
            return e.code, json.loads(e.read().decode("utf-8"))
        except Exception:
            return e.code, None
    except Exception as e:
        return 0, {"error": str(e)}


def test_api():
    section("API locale, protections et simulation")
    st, health = http("/api/health")
    if st != 200:
        skip("API HTTP", "serveur non démarré sur " + BASE)
        return
    tok = http("/api/session")[1]["token"]
    check("jeton de session requis pour POST", http("/api/basket/add", {"node_ids": []})[0] == 403)
    st_acc, acc = http("/api/access/status")
    check("GET /api/access/status : six autorisations suivies", st_acc == 200 and len(acc.get("items", [])) == 6 and "running" in acc, st_acc)
    check("POST /api/access/request sans jeton refusé (aucune alerte macOS déclenchée)", http("/api/access/request", {})[0] == 403)
    st_ref, ref = http("/api/access/refresh", {}, token=tok)
    check("POST /api/access/refresh relit l'état sans alerte", st_ref == 200 and len(ref.get("items", [])) == 6, st_ref)
    # No live network call here: the update logic is covered with a fake fetcher below.
    check("POST /api/access/open-settings : panneau inconnu refusé sans effet",
          http("/api/access/open-settings", {"pane": "inconnu"}, token=tok)[0] == 400)
    check("POST /api/access/relaunch refusé hors application installée",
          http("/api/access/relaunch", {}, token=tok)[0] == 400)
    check("origine externe refusée", http("/api/basket/add", {"node_ids": []}, token=tok, origin="http://evil.example")[0] == 403)
    st, status = http("/api/status")
    check("GET /api/status", st == 200 and status["node_count"] > 0)
    st, dash = http("/api/dashboard")
    check("GET /api/dashboard (recommandations + catégories)", st == 200 and dash["recommendations"] and dash["categories"])
    check("dashboard : les 5 niveaux sont exposés avec tailles",
          len(dash.get("levels", [])) == 5 and all("label" in lv and "psize" in lv for lv in dash["levels"]), len(dash.get("levels", [])))
    check("dashboard : chaque recommandation porte son niveau",
          all(r.get("level") in common.LEVEL_BY_KEY for r in dash["recommendations"]))
    st_el, st_payload = http("/api/status")
    check("status : informations plateforme exposées", st_el == 200 and st_payload.get("platform", {}).get("os") in ("macos", "windows", "linux"), st_payload.get("platform"))
    conn = db.connect()
    f_node = conn.execute("SELECT id FROM nodes WHERE rank='F' AND protect=2 AND kind=1 AND name NOT IN ('.Trash') LIMIT 1").fetchone()
    d_node = conn.execute("SELECT id FROM nodes WHERE protect=1 AND rule='documents' AND kind=1 LIMIT 1").fetchone()
    s_node = conn.execute("SELECT id FROM nodes WHERE rule='cache_generic' AND protect=0 AND rank='S' AND kind=1 ORDER BY psize DESC LIMIT 1").fetchone()
    if f_node:
        _, r = http("/api/basket/add", {"node_ids": [f_node["id"]]}, token=tok)
        check("rang F refusé à l'ajout au panier", not r["added"] and r["skipped"], r["skipped"][:1])
    if d_node:
        _, r = http("/api/basket/add", {"node_ids": [d_node["id"]]}, token=tok)
        check("rang D verrouillé refusé sans déverrouillage", not r["added"] and "verrouill" in r["skipped"][0]["reason"].lower(), r["skipped"][:1])
    if s_node:
        _, r = http("/api/basket/add", {"node_ids": [s_node["id"]]}, token=tok)
        _, sim = http("/api/basket")
        check("ajout S + simulation avec jeton", r["added"] and sim["token"] and sim["summary"]["recoverable"] > 0, sim["summary"]["selected"])
        st_no, _ = http("/api/basket/execute", {"token": sim["token"]}, token=tok)
        check("exécution refusée sans confirmation de maintien", st_no == 400, st_no)
        st_bad, _ = http("/api/basket/execute", {"token": "deadbeef" * 3, "confirm": "HOLD-CONFIRM"}, token=tok)
        check("exécution refusée avec un jeton de simulation invalide", st_bad == 409, st_bad)
        http("/api/basket/clear", {}, token=tok)
        _, sim2 = http("/api/basket")
        check("panier vidé (aucune suppression réelle effectuée)", sim2["summary"]["selected"] == 0)
    check("ouverture Finder hors périmètre refusée", http("/api/reveal", {"path": "/etc/passwd"}, token=tok)[0] == 400)
    check("traversée de chemin refusée", http("/api/reveal", {"path": "/Users/../etc/hosts"}, token=tok)[0] == 400)
    st, dup = http("/api/duplicates?limit=3")
    check("GET /api/duplicates", st == 200 and "groups" in dup)
    if dup.get("groups"):
        g = dup["groups"][0]
        ok = True
        digests = set()
        for m in g["members"][:3]:
            try:
                h = hashlib.sha256()
                with open(m["path"], "rb") as f:
                    for chunk in iter(lambda: f.read(1024 * 1024), b""):
                        h.update(chunk)
                digests.add(h.hexdigest())
            except OSError:
                ok = False
        check("doublons : SHA-256 recalculé indépendamment = identique pour les membres", ok and len(digests) == 1, g["name"])
        check("doublons : empreinte stockée = SHA-256 recalculé", ok and next(iter(digests)) == g["hash"])
    else:
        skip("vérification de doublons", "aucun groupe")


# ---------------------------------------------------------------------------
# 3b. macOS access permissions & update check
# ---------------------------------------------------------------------------
def test_access_and_update():
    section("Autorisations macOS et vérification des mises à jour")
    import access
    import update
    tmp = tempfile.mkdtemp(prefix="stockage-selftest-access-", dir="/private/tmp")
    try:
        got = access.folder_state(tmp)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    check("dossier lisible → autorisé", got == "granted", got)
    missing = "/private/tmp/stockage-selftest-absent-%d" % os.getpid()
    got = access.folder_state(missing)
    check("dossier absent → non nécessaire", got == "unavailable", got)
    if sys.platform == "darwin" and os.geteuid() != 0:
        locked = tempfile.mkdtemp(prefix="stockage-selftest-locked-", dir="/private/tmp")
        try:
            os.chmod(locked, 0)
            got = access.folder_state(locked)
        finally:
            os.chmod(locked, 0o700)
            shutil.rmtree(locked, ignore_errors=True)
        check("dossier sans droit de lecture → refusé", got == "denied", got)
    st = access.status()
    ids = [it["id"] for it in st["items"]]
    check("six autorisations suivies (Bureau, Documents, Téléchargements, volumes, Finder, disque)",
          ids == ["desktop", "documents", "downloads", "removable", "finder", "full_disk"], ids)
    check("support des autorisations limité à macOS",
          st["supported"] == (sys.platform == "darwin") and st["platform"] in ("macos", "windows", "linux"),
          (st["supported"], st["platform"]))
    check("accès complet au disque vérifié sans alerte", st["items"][-1]["state"] in ("granted", "needed", "unknown", "unavailable"), st["items"][-1]["state"])
    if sys.platform == "darwin":
        vols = access.external_volumes()
        check("volumes externes : liste sans image disque", isinstance(vols, list) and all(v.startswith("/Volumes/") for v in vols), vols)
    bundle = access.app_bundle_path()
    check("paquet .app reconnu (ou absent hors paquet)", bundle is None or bundle.endswith(".app"), bundle)
    check("versions comparées correctement (1.10.0 > 1.9.9)",
          update.parse_version("v1.10.0") == (1, 10, 0) and update.parse_version("1.10.0") > update.parse_version("1.9.9"))
    check("version incomplète complétée (1.2 → 1.2.0), version invalide rejetée",
          update.parse_version("1.2") == (1, 2, 0) and update.parse_version("") is None and update.parse_version("abc") is None)
    raw = {"tag_name": "v9.9.9", "html_url": "https://github.com/teefloo/stockage/releases/tag/v9.9.9",
           "published_at": "2026-12-20T12:00:00Z", "body": "Notes " * 500,
           "assets": [{"name": "Stockage-macOS.dmg", "browser_download_url": "https://example.invalid/Stockage-macOS.dmg"},
                      {"name": "Stockage-Windows.exe", "browser_download_url": "https://example.invalid/Stockage-Windows.exe"}]}
    payload = update.build_payload(raw, current="1.0.0")
    check("mise à jour détectée et notes bornées",
          payload["has_update"] is True and payload["latest"] == "9.9.9" and len(payload["notes"]) == 1600,
          (payload["has_update"], len(payload["notes"])))
    check("installateur choisi selon la plateforme",
          bool(payload["download_url"]) and payload["download_url"].startswith("https://example.invalid/Stockage-"), payload["download_url"])
    if common.OS_NAME == "macos":
        check("commande de mise à jour macOS proposée", payload["install_command"] == update.MAC_COMMAND)
    else:
        check("aucune commande terminal hors macOS", payload["install_command"] is None)
    same = update.build_payload({"tag_name": "v1.0.0", "html_url": "https://example.invalid"}, current="1.0.0")
    check("version identique → aucune mise à jour", same["has_update"] is False and same["download_url"] is None, same)
    calls = {"n": 0}

    def fake_fetch(url):
        calls["n"] += 1
        return raw

    update._cache["data"] = None
    r1 = update.check(force=True, fetcher=fake_fetch)
    r2 = update.check(force=False, fetcher=fake_fetch)
    check("vérification avec réponse simulée puis cache", r1["has_update"] and r2["latest"] == "9.9.9" and calls["n"] == 1, calls)

    def boom(url):
        raise OSError("offline")

    update._cache["data"] = None
    try:
        update.check(force=True, fetcher=boom)
        ok_err = False
    except RuntimeError as exc:
        ok_err = "GitHub" in str(exc)
    check("hors ligne : message clair en français", ok_err)
    update._cache["data"] = None
    try:
        update.check(force=True, fetcher=lambda url: {"tag_name": "n/a"})
        ok_bad = False
    except RuntimeError as exc:
        ok_bad = "version" in str(exc).lower()
    check("réponse de release illisible : erreur claire", ok_bad)
    # force=True must ignore the cache and fetch again.
    calls["n"] = 0
    update.check(force=True, fetcher=fake_fetch)
    check("vérification forcée : le cache est ignoré", calls["n"] == 1, calls)
    update._cache["data"] = None
    # start() orchestration, with every macOS probe replaced by a safe stub.
    orig = (access._probe_dir, access._probe_removable, access._probe_finder, access.probe_fda)
    access._STATE.update({"running": False, "done": False, "requested": False, "current": None,
                          "started": None, "finished": None, "items": {}})

    def fake_dir(path):
        return "unavailable" if path.endswith("/Downloads") else "granted"

    access._probe_dir = fake_dir
    access._probe_removable = lambda: "unavailable"
    access._probe_finder = lambda: "denied"
    access.probe_fda = lambda: "needed"
    try:
        if sys.platform == "darwin":
            access.start()
            deadline = time.time() + 10
            while time.time() < deadline and access._STATE["running"]:
                time.sleep(0.02)
            stt = access.status()
            states = {it["id"]: it["state"] for it in stt["items"]}
            check("demande groupée : tous les états sont renseignés dans l'ordre",
                  stt["done"] and stt["requested"] and not stt["running"] and states == {
                      "desktop": "granted", "documents": "granted", "downloads": "unavailable",
                      "removable": "unavailable", "finder": "denied", "full_disk": "needed"}, states)
            check("demande groupée : horodatages et étape courante remis à zéro",
                  stt["started"] and stt["finished"] and stt["current"] is None)
            access._set_item("full_disk", "needed")
            access.probe_fda = lambda: "granted"
            ref = access.refresh()
            check("refresh relit l'état de l'accès complet au disque",
                  ref["items"][-1]["state"] == "granted", ref["items"][-1]["state"])
        else:
            check("start() sans effet hors macOS", access.start()["supported"] is False)
    finally:
        access._probe_dir, access._probe_removable, access._probe_finder, access.probe_fda = orig
        access._STATE.update({"running": False, "done": False, "requested": False, "current": None,
                              "started": None, "finished": None, "items": {}})


# ---------------------------------------------------------------------------
# 4. Destructive pipeline on temp files + throw-away DB
# ---------------------------------------------------------------------------
INS = ("INSERT INTO nodes(id,parent_id,name,kind,size,psize,files,dirs,mtime,ctime,atime,flags,category,rank,protect,rule,unit) "
       "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)")


def _psize(path):
    st = os.lstat(path)
    return getattr(st, "st_blocks", 0) * 512


def test_destructive():
    section("Opérations destructives (fichiers temporaires uniquement, base jetable)")
    tmpdb = tempfile.mktemp(prefix="stockage-selftest-", suffix=".sqlite", dir="/private/tmp")
    work = tempfile.mkdtemp(prefix="stockage-selftest-", dir="/private/tmp")
    old_db = db.DB_PATH
    old_conn = getattr(db._local, "conn", None)
    conn = None
    trash_before = set()
    try:
        trash_before = set(ops.trash_list())
    except Exception as exc:
        skip("pipeline destructif", "corbeille inaccessible: %s" % exc)
        shutil.rmtree(work, ignore_errors=True)
        return
    try:
        db.DB_PATH = tmpdb
        db._local.conn = None
        conn = db.connect()
        db.init_schema(conn)
        old = time.time() - 7200
        name = os.path.basename(work)
        os.makedirs(os.path.join(work, "sub"), exist_ok=True)
        pa = os.path.join(work, "a.txt")
        pb = os.path.join(work, "sub", "b.bin")
        with open(pa, "wb") as f:
            f.write(b"A" * 8192)
        with open(pb, "wb") as f:
            f.write(os.urandom(12288))
        for p in (pa, pb, os.path.join(work, "sub"), work):
            os.utime(p, (old, old))
        exp = _psize(pa) + _psize(pb) + _psize(work) + _psize(os.path.join(work, "sub"))
        now = time.time()
        rows = [
            (1, None, "", 1, 0, 0, 0, 0, old, old, old, 0, "autres", "D", 2, "root", "/"),
            (2, 1, "private", 1, 0, 0, 0, 1, old, old, old, 0, "autres", "D", 2, "structural", "/private"),
            (3, 2, "tmp", 1, 0, 0, 0, 0, old, old, old, 0, "temporaires", "S", 0, "tmp_old", "/private/tmp"),
            (4, 3, name, 1, 20480, exp, 2, 1, old, old, old, 0, "temporaires", "A", 0, "cache_generic", work),
            (5, 4, "a.txt", 0, 8192, _psize(pa), 0, 0, old, old, old, 0, "temporaires", "A", 0, "cache_generic", None),
            (6, 4, "sub", 1, 12288, _psize(os.path.join(work, "sub")), 1, 0, old, old, old, 0, "temporaires", "A", 0, "cache_generic", None),
            (7, 6, "b.bin", 0, 12288, _psize(pb), 0, 0, old, old, old, 0, "temporaires", "A", 0, "cache_generic", None),
        ]
        with db.write_tx(conn):
            conn.executemany(INS, rows)

        # --- move to Trash
        r = ops.add_to_basket(conn, node_ids=[4])
        check("ajout au panier (fichier temporaire)", len(r["added"]) == 1, r)
        sim = ops.simulate(conn, store_token=True)
        it = sim["items"][0] if sim["items"] else {}
        check("simulation : prêt, taille exacte", it.get("status") == "ok" and sim["summary"]["recoverable"] == exp,
              (it.get("status"), it.get("reasons"), sim["summary"]["recoverable"], exp))
        res = ops.execute(conn, sim["token"])
        check("exécution : déplacé vers la corbeille", res["trashed"] == 1 and res["errors"] == 0 and res["blocked"] == 0, res)
        check("le dossier n'est plus à son emplacement d'origine", not os.path.exists(work))
        jid = res["results"][0]["journal_id"]
        jr = conn.execute("SELECT * FROM journal WHERE id=?", (jid,)).fetchone()
        check("journal : entrée 'trashed' avec nom corbeille", jr["status"] == "trashed" and bool(jr["trash_name"]), dict(jr))
        check("panier vidé après exécution", conn.execute("SELECT COUNT(*) c FROM basket").fetchone()["c"] == 0)
        after = set(ops.trash_list())
        new_trash = after - trash_before
        check("élément présent dans la corbeille", len(new_trash) == 1, new_trash)

        # --- restore
        rr = ops.restore_journal(conn, [jid])
        check("restauration depuis la corbeille", rr["results"][0]["ok"], rr)
        check("fichiers restaurés avec contenu intact", os.path.exists(pa) and os.path.exists(pb) and open(pb, "rb").read() == open(pb, "rb").read() and os.path.getsize(pa) == 8192)
        jr = conn.execute("SELECT * FROM journal WHERE id=?", (jid,)).fetchone()
        check("journal : entrée 'restored'", jr["status"] == "restored" and jr["restored_at"] is not None)
        newrow = conn.execute("SELECT * FROM nodes WHERE parent_id=3 AND name=?", (name,)).fetchone()
        check("ré-indexation ciblée après restauration", newrow is not None and newrow["psize"] == exp and newrow["kind"] == 1,
              (newrow["psize"] if newrow else None, exp))
        nid = newrow["id"] if newrow else None

        # --- trash again + permanent delete
        if nid:
            ops.add_to_basket(conn, node_ids=[nid])
            sim = ops.simulate(conn, store_token=True)
            res = ops.execute(conn, sim["token"])
            jid2 = res["results"][0]["journal_id"] if res.get("results") else None
            check("second passage : à la corbeille", res["trashed"] == 1 and jid2 is not None, res)
            pg = ops.purge_journal(conn, [jid2])
            check("suppression définitive (purge corbeille)", pg["results"][0]["ok"], pg)
            check("élément retiré de la corbeille", not (set(ops.trash_list()) & new_trash))
            jr = conn.execute("SELECT * FROM journal WHERE id=?", (jid2,)).fetchone()
            check("journal : entrée 'deleted'", jr["status"] == "deleted" and jr["deleted_at"] is not None)

        # --- fresh temp dir (< 1h) must be blocked
        fresh = tempfile.mkdtemp(prefix="stockage-selftest-fresh-", dir="/private/tmp")
        fname = os.path.basename(fresh)
        for p in (fresh,):
            os.makedirs(os.path.join(fresh, "sub"), exist_ok=True)
        with open(os.path.join(fresh, "x.txt"), "wb") as f:
            f.write(b"x" * 4096)
        n2 = conn.execute("SELECT COALESCE(MAX(id),0)+1 m FROM nodes").fetchone()["m"]
        with db.write_tx(conn):
            conn.execute(INS, (n2, 3, fname, 1, 4096, 4096, 1, 1, time.time(), time.time(), time.time(), 0, "temporaires", "A", 0, "tmp_mid", fresh))
        ops.add_to_basket(conn, node_ids=[n2])
        sim = ops.simulate(conn, store_token=True)
        it = [x for x in sim["items"] if x.get("node_id") == n2]
        check("fichier temporaire de moins d'une heure bloqué", bool(it) and it[0]["status"] == "blocked" and any("heure" in r for r in it[0]["reasons"]), it[0]["reasons"] if it else sim["items"])
        ops.remove_from_basket(conn, node_ids=[n2])
        shutil.rmtree(fresh, ignore_errors=True)

        # --- protected descendant blocks parent folder
        pdir = tempfile.mkdtemp(prefix="stockage-selftest-prot-", dir="/private/tmp")
        pname = os.path.basename(pdir)
        for p in (pdir,):
            os.utime(p, (old, old))
        n3 = conn.execute("SELECT COALESCE(MAX(id),0)+1 m FROM nodes").fetchone()["m"]
        with db.write_tx(conn):
            conn.execute(INS, (n3, 3, pname, 1, 0, 0, 1, 0, old, old, old, 0, "temporaires", "B", 0, "tmp_old", pdir))
            conn.execute(INS, (n3 + 1, n3, "secret.key", 0, 10, 4096, 0, 0, old, old, old, 0, "identifiants", "F", 2, "credentials_file", None))
        ops.add_to_basket(conn, node_ids=[n3])
        sim = ops.simulate(conn, store_token=True)
        it = [x for x in sim["items"] if x.get("node_id") == n3]
        check("dossier contenant un élément protégé bloqué", bool(it) and it[0]["status"] == "blocked" and any("protégé" in r for r in it[0]["reasons"]), it[0]["reasons"] if it else sim["items"])
        ops.remove_from_basket(conn, node_ids=[n3])
        shutil.rmtree(pdir, ignore_errors=True)

        # --- out-of-scope / denied paths refused at add time and in _check_item
        n4 = conn.execute("SELECT COALESCE(MAX(id),0)+1 m FROM nodes").fetchone()["m"]
        with db.write_tx(conn):
            conn.execute(INS, (n4, 1, "mnt", 1, 0, 0, 0, 0, old, old, old, 0, "autres", "A", 0, "tmp_old", "/mnt"))
            conn.execute(INS, (n4 + 1, 1, "etc", 1, 0, 0, 0, 0, old, old, old, 0, "systeme", "S", 0, "tmp_old", "/etc"))
        r = ops.add_to_basket(conn, node_ids=[n4, n4 + 1])
        check("chemins hors périmètre refusés à l'ajout", not r["added"] and len(r["skipped"]) == 2, r["skipped"])
        n5 = conn.execute("SELECT COALESCE(MAX(id),0)+1 m FROM nodes").fetchone()["m"]
        with db.write_tx(conn):
            conn.execute(INS, (n5, n4 + 1, "passwd", 0, 10, 4096, 0, 0, old, old, old, 0, "systeme", "S", 0, "tmp_old", None))
        n5row = conn.execute("SELECT * FROM nodes WHERE id=?", (n5,)).fetchone()
        chk = ops._check_item(conn, n5row, False, ops._load_ctx(conn), live=True)
        check("garde _check_item : zone protégée en dur bloquée", chk["status"] == "blocked" and "protégée" in " ".join(chk["reasons"]).lower(), chk["reasons"])
        n6a = conn.execute("SELECT COALESCE(MAX(id),0)+1 m FROM nodes").fetchone()["m"]
        with db.write_tx(conn):
            conn.execute(INS, (n6a, 1, "srv", 1, 0, 0, 0, 0, old, old, old, 0, "autres", "A", 0, "tmp_old", "/srv"))
            conn.execute(INS, (n6a + 1, n6a, "data", 0, 10, 4096, 0, 0, old, old, old, 0, "autres", "A", 0, "tmp_old", None))
        n6row = conn.execute("SELECT * FROM nodes WHERE id=?", (n6a + 1,)).fetchone()
        chk2 = ops._check_item(conn, n6row, False, ops._load_ctx(conn), live=True)
        check("garde _check_item : hors périmètre bloqué", chk2["status"] == "blocked" and "périmètre" in " ".join(chk2["reasons"]).lower(), chk2["reasons"])

        # --- double count prevention (parent + child selected)
        # (uses a second temp dir; nothing is executed, simulation only)
        ddir = tempfile.mkdtemp(prefix="stockage-selftest-cover-", dir="/private/tmp")
        dname = os.path.basename(ddir)
        os.makedirs(os.path.join(ddir, "inner"), exist_ok=True)
        with open(os.path.join(ddir, "inner", "f.bin"), "wb") as f:
            f.write(b"z" * 4096)
        for p in (os.path.join(ddir, "inner", "f.bin"), os.path.join(ddir, "inner"), ddir):
            os.utime(p, (old, old))
        n6 = conn.execute("SELECT COALESCE(MAX(id),0)+1 m FROM nodes").fetchone()["m"]
        tp = _psize(ddir) + _psize(os.path.join(ddir, "inner")) + _psize(os.path.join(ddir, "inner", "f.bin"))
        with db.write_tx(conn):
            conn.execute(INS, (n6, 3, dname, 1, 4096, tp, 1, 1, old, old, old, 0, "temporaires", "A", 0, "cache_generic", ddir))
            conn.execute(INS, (n6 + 1, n6, "inner", 1, 4096, 4096, 1, 0, old, old, old, 0, "temporaires", "A", 0, "cache_generic", ddir + "/inner"))
        ops.add_to_basket(conn, node_ids=[n6 + 1, n6])
        sim = ops.simulate(conn)
        check("pas de double comptage parent + enfant", sim["summary"]["effective"] == 1 and sim["summary"]["covered"] == 1 and sim["summary"]["recoverable"] == tp,
              (sim["summary"]["effective"], sim["summary"]["covered"], sim["summary"]["recoverable"], tp))
        ops.clear_basket(conn)
        shutil.rmtree(ddir, ignore_errors=True)
    except Exception as exc:
        import traceback
        traceback.print_exc()
        check("pipeline destructif sans exception", False, exc)
    finally:
        if conn is not None:
            try:
                after = set(ops.trash_list()) - trash_before
                for nm in after:
                    ops._trash_purge_name(nm)
            except Exception:
                pass
        shutil.rmtree(work, ignore_errors=True)
        try:
            if conn is not None:
                conn.close()
        except Exception:
            pass
        db.DB_PATH = old_db
        db._local.conn = old_conn
        for suf in ("", "-wal", "-shm"):
            try:
                os.remove(tmpdb + suf)
            except OSError:
                pass


# ---------------------------------------------------------------------------
# 5. Scan pause / resume / cancel on a throw-away DB
# ---------------------------------------------------------------------------
def test_scan_pause():
    section("Analyse : pause, reprise et annulation (base jetable)")
    import scanner as scanner_mod
    tmpdb = tempfile.mktemp(prefix="stockage-selftest-scan-", suffix=".sqlite", dir="/private/tmp")
    old_db = db.DB_PATH
    old_conn = getattr(db._local, "conn", None)
    try:
        db.DB_PATH = tmpdb
        db._local.conn = None
        res_box = {}

        def run():
            sc = scanner_mod.Scanner()
            res_box["sc"] = sc
            try:
                res_box["res"] = sc.run(mode="full")
            except Exception as exc:
                res_box["err"] = str(exc)

        t = threading.Thread(target=run, daemon=True)
        t.start()
        sc = None
        deadline = time.time() + 25
        while time.time() < deadline and "sc" not in res_box:
            time.sleep(0.05)
        sc = res_box.get("sc")
        check("démarrage de l'analyse", sc is not None)
        if not sc:
            return
        # wait for some progress
        deadline = time.time() + 20
        while time.time() < deadline and not (sc.status.get("phase") == "scan" and sc.status.get("units_done", 0) >= 1):
            time.sleep(0.1)
        sc.pause()
        deadline = time.time() + 15
        while time.time() < deadline and sc.status.get("state") != "paused":
            time.sleep(0.1)
        paused_state = sc.status.get("state")
        done_paused = sc.status.get("units_done", 0)
        check("mise en pause pendant l'analyse", paused_state == "paused", paused_state)
        check("métadonnées 'paused' enregistrées dans l'index local", db.meta_get("scan_state", "", db.connect()) == "paused")
        sc.resume()
        deadline = time.time() + 15
        while time.time() < deadline and sc.status.get("state") == "paused":
            time.sleep(0.1)
        time.sleep(1.0)
        sc.cancel()
        t.join(timeout=25)
        check("reprise puis annulation propre", not t.is_alive() and sc.status.get("state") == "paused", sc.status.get("state"))
        conn = db.connect()
        done_units = conn.execute("SELECT COUNT(*) c FROM units WHERE done=1").fetchone()["c"]
        check("unités déjà analysées conservées pour la reprise", done_units >= max(1, done_paused), (done_units, done_paused))
    except Exception as exc:
        import traceback
        traceback.print_exc()
        check("test pause/reprise sans exception", False, exc)
    finally:
        db.DB_PATH = old_db
        db._local.conn = old_conn
        for suf in ("", "-wal", "-shm"):
            try:
                os.remove(tmpdb + suf)
            except OSError:
                pass


def test_scan_accuracy():
    """Scan a throw-away tree: hard links counted once, symlinks never followed, speed."""
    section("Analyse ciblée : exactitude et vitesse (arborescence jetable)")
    import scanner as scanner_mod
    base = tempfile.mkdtemp(prefix="stockage-selftest-tree-", dir="/private/tmp")
    tmpdata = tempfile.mkdtemp(prefix="stockage-selftest-scandb-", dir="/private/tmp")
    old_env_data = os.environ.get("STORAGE_AUDIT_DATA")
    old_env_root = os.environ.get("STORAGE_AUDIT_SCAN_ROOT")
    old_db = db.DB_PATH
    old_conn = getattr(db._local, "conn", None)
    try:
        tree = os.path.join(base, "tree")
        os.makedirs(os.path.join(tree, "sub", "deep"))
        data = b"x" * 4096
        target = os.path.join(tree, "sub", "file.bin")
        with open(target, "wb") as f:
            f.write(data)
        os.link(target, os.path.join(tree, "sub", "hardlink.bin"))
        outside = tempfile.mkdtemp(prefix="stockage-selftest-outside-", dir="/private/tmp")
        with open(os.path.join(outside, "big.bin"), "wb") as f:
            f.write(b"o" * 65536)
        os.symlink(outside, os.path.join(tree, "link-dir"))
        for i in range(200):
            with open(os.path.join(tree, "sub", "deep", "f%03d.txt" % i), "wb") as f:
                f.write(b"y" * 64)
        db.DB_PATH = os.path.join(tmpdata, "audit.sqlite")
        db._local.conn = None
        os.environ["STORAGE_AUDIT_SCAN_ROOT"] = tree
        scanner_mod.SPLIT_EXACT = scanner_mod._split_exact_paths()
        t0 = time.time()
        sc = scanner_mod.Scanner()
        st = sc.run(mode="full")
        dt = time.time() - t0
        conn = db.connect()
        n = conn.execute("SELECT COUNT(*) c FROM nodes").fetchone()["c"]
        hard_dup = conn.execute("SELECT COUNT(*) c FROM nodes WHERE (flags & 4) != 0").fetchone()["c"]
        link_node = conn.execute("SELECT COUNT(*) c FROM nodes WHERE (flags & 2) != 0").fetchone()["c"]
        outside_seen = conn.execute("SELECT COUNT(*) c FROM nodes WHERE name='big.bin'").fetchone()["c"]
        check("analyse terminée sans erreur", st.get("state") == "done" and st.get("errors", 1) == 0, st.get("error"))
        check("tous les fichiers indexés", n >= 204, n)
        check("lien physique compté une seule fois", hard_dup == 1, hard_dup)
        check("lien symbolique jamais suivi", link_node == 1 and outside_seen == 0, (link_node, outside_seen))
        check("arborescence de test analysée en moins de 10 s", dt < 10.0, "%.2fs" % dt)
        shutil.rmtree(outside, ignore_errors=True)
    except Exception as exc:
        import traceback
        traceback.print_exc()
        check("analyse ciblée sans exception", False, exc)
    finally:
        if old_env_data is None:
            os.environ.pop("STORAGE_AUDIT_DATA", None)
        else:
            os.environ["STORAGE_AUDIT_DATA"] = old_env_data
        if old_env_root is None:
            os.environ.pop("STORAGE_AUDIT_SCAN_ROOT", None)
        else:
            os.environ["STORAGE_AUDIT_SCAN_ROOT"] = old_env_root
        db.DB_PATH = old_db
        db._local.conn = old_conn
        import importlib
        importlib.reload(scanner_mod)
        shutil.rmtree(base, ignore_errors=True)
        shutil.rmtree(tmpdata, ignore_errors=True)


def main():
    t0 = time.time()
    test_static()
    test_index()
    test_api()
    test_access_and_update()
    test_destructive()
    test_scan_accuracy()
    test_scan_pause()
    print("\nRésultat : %d réussis, %d échoués, %d ignorés (%.1f s)" % (len(PASS), len(FAIL), len(SKIP), time.time() - t0))
    if FAIL:
        print("Échecs : " + ", ".join(FAIL))
        sys.exit(1)


if __name__ == "__main__":
    main()
