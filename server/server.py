#!/usr/bin/env python3
"""Local-only web server for the storage audit & cleaner (macOS and Windows).

Binds on 127.0.0.1 only. Serves the built frontend (dist/) and a JSON API.
No arbitrary command execution is exposed: the only commands the backend can
run are the fixed, whitelisted cleanup actions in ops.ALLOWED_ACTIONS and the
native uninstaller registered by Windows for a discovered application.
"""
import json
import mimetypes
import os
import posixpath
import secrets
import sys
import threading
import time
import traceback
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import access as access_mod      # noqa: E402
import apps as apps_mod          # noqa: E402
import dashboard                 # noqa: E402
import db                        # noqa: E402
import duplicates                # noqa: E402
import ops                       # noqa: E402
import platforms                 # noqa: E402
import scanner as scanner_mod    # noqa: E402
import update as update_mod      # noqa: E402
from common import (  # noqa: E402
    DATA_DIR, DIST_DIR, FROZEN, HOST_PORT_DEFAULT, ROOT, SESSION_HEADER, is_denied, is_in_scope,
    normp,
)

SESSION_TOKEN = secrets.token_hex(24)
TASKS = {"scan": None, "dup": None, "exec": None}
TASKS_LOCK = threading.RLock()
PORT = int(os.environ.get("STORAGE_AUDIT_PORT", str(HOST_PORT_DEFAULT)))
LOG_PATH = os.path.join(DATA_DIR, "server.log")


def log(msg):
    try:
        os.makedirs(DATA_DIR, exist_ok=True)
        with open(LOG_PATH, "a") as f:
            f.write("%s %s\n" % (time.strftime("%Y-%m-%d %H:%M:%S"), msg))
    except Exception:
        pass


# ---------------------------------------------------------------------------
# Background tasks
# ---------------------------------------------------------------------------
def _scan_thread(mode):
    sc = scanner_mod.Scanner(progress=lambda st: _set_scan_status(st))
    with TASKS_LOCK:
        TASKS["scan"] = {"active": True, "scanner": sc, "status": dict(sc.status), "mode": mode}
    try:
        res = sc.run(mode=mode)
        _set_scan_status(res)
    except Exception as exc:
        st = dict(sc.status)
        st["state"] = "error"
        st["error"] = "%s: %s" % (type(exc).__name__, str(exc)[:300])
        _set_scan_status(st)
        log("scan error: " + traceback.format_exc())
    finally:
        with TASKS_LOCK:
            if TASKS.get("scan"):
                TASKS["scan"]["active"] = False
                TASKS["scan"]["status"] = dict(sc.status)


def _set_scan_status(st):
    with TASKS_LOCK:
        if TASKS.get("scan") is not None:
            TASKS["scan"]["status"] = dict(st)


def _dup_thread(min_size):
    finder = duplicates.DuplicateFinder(progress=lambda st: _set_dup_status(st))
    with TASKS_LOCK:
        TASKS["dup"] = {"active": True, "finder": finder, "status": dict(finder.status)}
    try:
        res = finder.run(min_size=min_size)
        _set_dup_status(res)
        with db.write_tx():
            db.meta_set("dup_state", res.get("state", "done"))
    except Exception as exc:
        st = dict(finder.status)
        st["state"] = "error"
        st["error"] = "%s: %s" % (type(exc).__name__, str(exc)[:300])
        _set_dup_status(st)
        log("dup error: " + traceback.format_exc())
    finally:
        with TASKS_LOCK:
            if TASKS.get("dup"):
                TASKS["dup"]["active"] = False
                TASKS["dup"]["status"] = dict(finder.status)


def _set_dup_status(st):
    with TASKS_LOCK:
        if TASKS.get("dup") is not None:
            TASKS["dup"]["status"] = dict(st)


def _exec_thread(token):
    with TASKS_LOCK:
        TASKS["exec"] = {"state": "running", "phase": "execute", "progress": {}, "result": None, "error": None, "started": time.time()}

    def cb(ev):
        with TASKS_LOCK:
            TASKS["exec"]["progress"] = ev
            if ev.get("phase") == "done":
                TASKS["exec"]["phase"] = "finalizing"
    try:
        conn = db.connect()
        res = ops.execute(conn, token, progress_cb=cb)
        with TASKS_LOCK:
            TASKS["exec"].update({"state": "done", "phase": "done", "result": res, "finished": time.time()})
        log("execution done batch=%s trashed=%s blocked=%s errors=%s" % (res.get("batch_id"), res.get("trashed"), res.get("blocked"), res.get("errors")))
    except ops.StaleSelection as exc:
        with TASKS_LOCK:
            TASKS["exec"].update({"state": "error", "error": str(exc), "finished": time.time()})
    except Exception as exc:
        with TASKS_LOCK:
            TASKS["exec"].update({"state": "error", "error": "%s: %s" % (type(exc).__name__, str(exc)[:300]), "finished": time.time()})
        log("exec error: " + traceback.format_exc())


def _task_alive(name):
    with TASKS_LOCK:
        t = TASKS.get(name)
        return bool(t and t.get("active"))


def _get_tasks_view():
    with TASKS_LOCK:
        return {k: (dict(v) if v else None) for k, v in TASKS.items()}


# ---------------------------------------------------------------------------
# HTTP handler
# ---------------------------------------------------------------------------
class Handler(BaseHTTPRequestHandler):
    server_version = "StorageAudit/1.0"
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt, *args):
        pass

    # ----------------------------------------------------------- helpers
    def _host_ok(self):
        host = (self.headers.get("Host") or "").split(":")[0].lower()
        return host in ("127.0.0.1", "localhost", "[::1]")

    def _send_bytes(self, data, code=200, ctype="application/json; charset=utf-8", extra=None):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        if extra:
            for k, v in extra.items():
                self.send_header(k, v)
        self.end_headers()
        try:
            self.wfile.write(data)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def _json(self, obj, code=200):
        data = json.dumps(obj, ensure_ascii=False, default=str).encode("utf-8")
        self._send_bytes(data, code)

    def _error(self, msg, code=400, extra=None):
        payload = {"error": msg}
        if extra:
            payload.update(extra)
        self._json(payload, code)

    def _read_json(self):
        try:
            n = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            return None
        if n < 0 or n > 2 * 1024 * 1024:
            return None
        if n == 0:
            return {}
        raw = self.rfile.read(n)
        try:
            obj = json.loads(raw.decode("utf-8"))
            return obj if isinstance(obj, dict) else None
        except Exception:
            return None

    def _post_ok(self):
        if not self._host_ok():
            return "Hôte non autorisé."
        tok = self.headers.get(SESSION_HEADER) or ""
        if not secrets.compare_digest(tok, SESSION_TOKEN):
            return "Jeton de session invalide. Rechargez la page."
        origin = self.headers.get("Origin")
        if origin:
            try:
                o = urllib.parse.urlparse(origin)
                if o.scheme not in ("http", "https") or (o.hostname or "").lower() not in ("127.0.0.1", "localhost", "::1"):
                    return "Origine non autorisée."
            except Exception:
                return "Origine invalide."
        return None

    def _query(self):
        try:
            q = urllib.parse.urlparse(self.path).query
            return {k: v[-1] for k, v in urllib.parse.parse_qs(q, keep_blank_values=True).items()}
        except Exception:
            return {}

    def _path(self):
        return urllib.parse.urlparse(self.path).path

    # -------------------------------------------------------------- GET
    def do_GET(self):
        try:
            if not self._host_ok():
                return self._error("Hôte non autorisé.", 403)
            path = self._path()
            if path.startswith("/api/"):
                return self._api_get(path)
            return self._serve_static(path)
        except BrokenPipeError:
            pass
        except Exception as exc:
            log("GET error: " + traceback.format_exc())
            try:
                self._error("Erreur interne : %s" % str(exc)[:200], 500)
            except Exception:
                pass

    def _api_get(self, path):
        conn = db.connect()
        q = self._query()
        if path == "/api/session":
            return self._json({"token": SESSION_TOKEN})
        if path == "/api/health":
            return self._json({"ok": True})
        if path == "/api/status":
            return self._json(dashboard.status_payload(conn, _get_tasks_view()))
        if path == "/api/dashboard":
            return self._json(dashboard.build_dashboard(conn, force=q.get("refresh") == "1"))
        if path == "/api/tree":
            try:
                pid = int(q.get("parent") or 1)
            except ValueError:
                return self._error("Paramètre parent invalide.")
            try:
                limit = min(800, max(1, int(q.get("limit") or 400)))
            except ValueError:
                limit = 400
            data = dashboard.get_children(conn, pid, sort=q.get("sort") or "size", limit=limit)
            if data is None:
                return self._error("Nœud introuvable.", 404)
            return self._json(data)
        if path == "/api/ancestors":
            try:
                nid = int(q.get("id") or 0)
            except ValueError:
                return self._error("Identifiant invalide.")
            rows = conn.execute(
                "WITH RECURSIVE anc(id, parent_id, name, kind, depth) AS ("
                " SELECT id, parent_id, name, kind, 0 FROM nodes WHERE id=?"
                " UNION ALL SELECT n.id, n.parent_id, n.name, n.kind, anc.depth+1 FROM nodes n JOIN anc ON n.id = anc.parent_id"
                ") SELECT id, parent_id, name, kind, depth FROM anc ORDER BY depth DESC", (nid,)).fetchall()
            return self._json({"chain": [dict(r) for r in rows]})
        if path.startswith("/api/node/"):
            try:
                nid = int(path.rsplit("/", 1)[-1])
            except ValueError:
                return self._error("Identifiant invalide.")
            data = dashboard.node_detail(conn, nid)
            if data is None:
                return self._error("Nœud introuvable.", 404)
            return self._json(data)
        if path == "/api/search":
            return self._json(dashboard.search(conn, q))
        if path == "/api/treemap":
            try:
                pid = int(q.get("parent") or 1)
            except ValueError:
                return self._error("Paramètre parent invalide.")
            data = dashboard.treemap(conn, pid, max_depth=int(q.get("depth") or 3))
            if data is None:
                return self._error("Nœud introuvable.", 404)
            return self._json(data)
        if path == "/api/apps":
            return self._json(dashboard.apps_payload(conn))
        if path == "/api/duplicates":
            try:
                limit = min(200, max(1, int(q.get("limit") or 50)))
                offset = max(0, int(q.get("offset") or 0))
            except ValueError:
                limit, offset = 50, 0
            return self._json(duplicates.results(conn, limit=limit, offset=offset))
        if path == "/api/basket":
            return self._json(ops.simulate(conn, store_token=True))
        if path == "/api/journal":
            entries = ops.journal_list(conn, limit=400)
            stats = {"trashed": 0, "restorable": 0, "restored": 0, "deleted": 0, "blocked": 0, "error": 0, "done": 0}
            for e in entries:
                st = e.get("status")
                if st in stats:
                    stats[st] += 1
                if st == "trashed" and not e.get("restored_at") and not e.get("deleted_at"):
                    stats["restorable"] += 1
            return self._json({"entries": entries, "stats": stats})
        if path == "/api/errors":
            rows = conn.execute("SELECT path, err, ts FROM errors ORDER BY id LIMIT 300").fetchall()
            total = conn.execute("SELECT COUNT(*) AS c FROM errors").fetchone()["c"]
            return self._json({"total": total, "errors": [dict(r) for r in rows]})
        if path == "/api/execute/status":
            with TASKS_LOCK:
                ex = dict(TASKS.get("exec") or {"state": "idle"})
            return self._json(ex)
        if path == "/api/access/status":
            return self._json(access_mod.status())
        if path == "/api/update":
            try:
                return self._json(update_mod.check(force=q.get("force") == "1"))
            except RuntimeError as exc:
                return self._error(str(exc), 502)
        return self._error("Route inconnue.", 404)

    # ------------------------------------------------------------- POST
    def do_POST(self):
        try:
            if not self._host_ok():
                return self._error("Hôte non autorisé.", 403)
            err = self._post_ok()
            if err:
                return self._error(err, 403)
            body = self._read_json()
            if body is None:
                return self._error("Corps JSON invalide.")
            return self._api_post(self._path(), body)
        except BrokenPipeError:
            pass
        except Exception as exc:
            log("POST error: " + traceback.format_exc())
            try:
                self._error("Erreur interne : %s" % str(exc)[:200], 500)
            except Exception:
                pass

    def _api_post(self, path, body):
        conn = db.connect()
        if path == "/api/scan/start":
            mode = body.get("mode") or "resume"
            if mode not in ("full", "resume"):
                return self._error("Mode invalide.")
            if _task_alive("scan"):
                return self._error("Une analyse est déjà en cours.", 409)
            if _task_alive("dup"):
                return self._error("Attendez la fin de la recherche de doublons avant de relancer une analyse.", 409)
            if _task_alive("exec"):
                return self._error("Un nettoyage est en cours.", 409)
            if mode == "full" and body.get("confirm") != "FULL":
                return self._error("Confirmation requise pour une nouvelle analyse complète.", 400)
            t = threading.Thread(target=_scan_thread, args=(mode,), daemon=True, name="scan")
            t.start()
            return self._json({"started": True, "mode": mode})
        if path in ("/api/scan/pause", "/api/scan/resume", "/api/scan/cancel"):
            with TASKS_LOCK:
                t = TASKS.get("scan")
            if not t or not t.get("active"):
                return self._error("Aucune analyse active.", 409)
            sc = t["scanner"]
            if path.endswith("pause"):
                sc.pause()
            elif path.endswith("resume"):
                sc.resume()
            else:
                sc.cancel()
            return self._json({"ok": True})
        if path == "/api/apps/uninstall":
            bid = body.get("bundle_id")
            if not isinstance(bid, str) or not bid:
                return self._error("Identifiant d'application invalide.")
            if _task_alive("exec") or _task_alive("scan"):
                return self._error("Une tâche est en cours.", 409)
            res = ops.uninstall_windows_app(conn, bid)
            return self._json(res, 200 if res.get("ok") else 400)
        if path == "/api/access/request":
            return self._json(access_mod.start())
        if path == "/api/access/refresh":
            return self._json(access_mod.refresh())
        if path == "/api/access/open-settings":
            pane = body.get("pane") or "full_disk"
            if not isinstance(pane, str) or pane not in access_mod.PANES:
                return self._error("Panneau de réglages inconnu.")
            ok, err = access_mod.open_settings(pane)
            if not ok:
                return self._error(err or "Ouverture impossible.", 500)
            return self._json({"ok": True})
        if path == "/api/access/relaunch":
            ok, err = access_mod.relaunch()
            if not ok:
                return self._error(err or "Redémarrage impossible.", 400)
            return self._json({"ok": True})
        if path == "/api/shutdown":
            if not FROZEN:
                return self._error("Arrêt manuel disponible uniquement dans l'application installée.", 400)
            self._json({"ok": True})
            threading.Thread(target=lambda: (time.sleep(0.3), os._exit(0)), daemon=True).start()
            return
        if path == "/api/duplicates/start":
            if _task_alive("scan"):
                return self._error("Analyse en cours : attendez la fin.", 409)
            if db.meta_get("scan_state", "", conn) != "done":
                return self._error("Lancez d'abord une analyse complète du stockage.", 409)
            if _task_alive("dup"):
                return self._error("Recherche de doublons déjà en cours.", 409)
            if _task_alive("exec"):
                return self._error("Nettoyage en cours.", 409)
            try:
                mb = float(body.get("min_size_mb") or 1)
            except (TypeError, ValueError):
                mb = 1.0
            mb = min(500.0, max(0.1, mb))
            with db.write_tx(conn):
                db.meta_set("dup_state", "running", conn)
            t = threading.Thread(target=_dup_thread, args=(int(mb * 1024 * 1024),), daemon=True, name="dup")
            t.start()
            return self._json({"started": True, "min_size_mb": mb})
        if path in ("/api/duplicates/pause", "/api/duplicates/resume", "/api/duplicates/cancel"):
            with TASKS_LOCK:
                t = TASKS.get("dup")
            if not t or not t.get("active"):
                return self._error("Aucune recherche de doublons active.", 409)
            f = t["finder"]
            if path.endswith("pause"):
                f.pause()
            elif path.endswith("resume"):
                f.resume()
            else:
                f.cancel()
            return self._json({"ok": True})
        if path == "/api/basket/add":
            node_ids = body.get("node_ids") or []
            action_ids = body.get("action_ids") or []
            if not isinstance(node_ids, list) or not isinstance(action_ids, list):
                return self._error("Paramètres invalides.")
            if len(node_ids) > 5000 or len(action_ids) > 50:
                return self._error("Trop d'éléments à la fois.")
            if _task_alive("scan"):
                return self._error("Analyse en cours : le panier sera disponible à la fin.", 409)
            res = ops.add_to_basket(conn, node_ids=node_ids, action_ids=action_ids, unlock=bool(body.get("unlock")))
            return self._json(res)
        if path == "/api/basket/remove":
            ops.remove_from_basket(conn, basket_ids=body.get("basket_ids"), node_ids=body.get("node_ids"))
            return self._json({"ok": True})
        if path == "/api/basket/unlock":
            try:
                ops.set_unlock(conn, int(body.get("basket_id")), bool(body.get("unlock")))
            except (TypeError, ValueError):
                return self._error("Paramètres invalides.")
            return self._json({"ok": True})
        if path == "/api/basket/clear":
            ops.clear_basket(conn)
            return self._json({"ok": True})
        if path == "/api/basket/execute":
            if body.get("confirm") != "HOLD-CONFIRM":
                return self._error("Confirmation finale manquante (maintien du bouton requis).", 400)
            if _task_alive("scan"):
                return self._error("Analyse en cours.", 409)
            if _task_alive("exec"):
                return self._error("Un nettoyage est déjà en cours.", 409)
            token = body.get("token") or ""
            if not token:
                return self._error("Jeton de simulation manquant.", 400)
            # quick synchronous validation of the token before starting the thread
            if token != db.meta_get("sim_token", "", conn):
                return self._error("Simulation expirée ou invalidée. Relancez la simulation.", 409)
            t = threading.Thread(target=_exec_thread, args=(token,), daemon=True, name="exec")
            t.start()
            return self._json({"started": True})
        if path == "/api/reveal":
            return self._reveal(conn, body)
        if path == "/api/journal/restore":
            ids = body.get("ids") or []
            if not isinstance(ids, list) or len(ids) > 500:
                return self._error("Paramètres invalides.")
            if _task_alive("exec") or _task_alive("scan"):
                return self._error("Une tâche est en cours.", 409)
            res = ops.restore_journal(conn, ids)
            return self._json(res)
        if path == "/api/journal/purge":
            if body.get("confirm") != "PURGE-IRREVERSIBLE":
                return self._error("Confirmation irréversible manquante.", 400)
            ids = body.get("ids") or []
            if not isinstance(ids, list) or len(ids) > 500:
                return self._error("Paramètres invalides.")
            if _task_alive("exec") or _task_alive("scan"):
                return self._error("Une tâche est en cours.", 409)
            res = ops.purge_journal(conn, ids)
            return self._json(res)
        return self._error("Route inconnue.", 404)

    def _reveal(self, conn, body):
        path = None
        if body.get("node_id") is not None:
            try:
                nid = int(body.get("node_id"))
            except (TypeError, ValueError):
                return self._error("Identifiant invalide.")
            path = ops.PathCache(conn).path(nid)
        elif isinstance(body.get("path"), str):
            path = body["path"]
        if not path or any(ord(c) < 32 for c in path) or ".." in path.split("/") or ".." in path.split("\\"):
            return self._error("Chemin invalide.")
        path = normp(path)
        real = normp(os.path.realpath(path))
        if not (path == ROOT or path.startswith(ROOT)) or real == ROOT or not is_in_scope(real) or is_denied(real):
            return self._error("Chemin hors périmètre.")
        path = real
        if not os.path.lexists(path):
            return self._error("L'élément n'existe plus sur le disque.", 404)
        try:
            if not platforms.reveal(path):
                return self._error("Impossible d'ouvrir l'emplacement de l'élément.", 500)
            return self._json({"ok": True, "path": path})
        except Exception as exc:
            return self._error("Le gestionnaire de fichiers n'a pas pu être ouvert : %s" % str(exc)[:120], 500)

    # ---------------------------------------------------------- static
    def _serve_static(self, path):
        base = os.path.realpath(DIST_DIR)
        if not os.path.isdir(base):
            return self._send_bytes(
                "<!doctype html><meta charset='utf-8'><title>Interface non compilée</title>"
                "<body style='font-family:-apple-system,sans-serif;padding:40px'>"
                "<h1>Interface non compilée</h1><p>Lancez <code>npm run build</code> à la racine du projet, puis rechargez cette page.</p>"
                "</body>".encode("utf-8"), 503, "text/html; charset=utf-8")
        rel = urllib.parse.unquote(path)
        if rel in ("/", ""):
            rel = "/index.html"
        target = os.path.realpath(os.path.join(base, rel.lstrip("/")))
        if not (target == base or target.startswith(base + os.sep)):
            return self._error("Introuvable.", 404)
        if os.path.isdir(target):
            target = os.path.join(target, "index.html")
        if not os.path.isfile(target):
            # SPA fallback to index.html for non-asset routes
            if "." not in posixpath.basename(rel):
                target = os.path.join(base, "index.html")
            else:
                return self._error("Introuvable.", 404)
        if not os.path.isfile(target):
            return self._error("Introuvable.", 404)
        try:
            with open(target, "rb") as f:
                data = f.read()
        except OSError:
            return self._error("Lecture impossible.", 500)
        ctype = mimetypes.guess_type(target)[0] or "application/octet-stream"
        if target.endswith(".js"):
            ctype = "text/javascript; charset=utf-8"
        elif target.endswith(".css"):
            ctype = "text/css; charset=utf-8"
        elif target.endswith(".html"):
            ctype = "text/html; charset=utf-8"
        elif target.endswith(".svg"):
            ctype = "image/svg+xml"
        elif target.endswith(".json"):
            ctype = "application/json; charset=utf-8"
        csp = ("default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
               "img-src 'self' data:; connect-src 'self'; font-src 'self' data:; "
               "object-src 'none'; base-uri 'none'; frame-ancestors 'none'")
        cache = "no-cache" if target.endswith("index.html") else "public, max-age=3600"
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", cache)
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Content-Security-Policy", csp)
        self.end_headers()
        try:
            self.wfile.write(data)
        except (BrokenPipeError, ConnectionResetError):
            pass


class Server(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True


def main():
    os.makedirs(DATA_DIR, exist_ok=True)
    db.init_schema()
    conn = db.connect()
    st = db.meta_get("scan_state", "", conn)
    if st == "running":
        with db.write_tx(conn):
            db.meta_set("scan_state", "paused", conn)
    port = PORT
    httpd = None
    last_err = None
    for p in range(port, port + 12):
        try:
            httpd = Server(("127.0.0.1", p), Handler)
            port = p
            break
        except OSError as exc:
            last_err = exc
    if httpd is None:
        print("Impossible d'écouter sur 127.0.0.1:%d : %s" % (PORT, last_err), flush=True)
        sys.exit(1)
    log("server started on http://127.0.0.1:%d" % port)
    url = "http://127.0.0.1:%d" % port
    print("Stockage — audit local : " + url, flush=True)
    if (FROZEN or os.environ.get("STORAGE_AUDIT_OPEN") == "1" or "--open" in sys.argv) and os.environ.get("STORAGE_AUDIT_NO_BROWSER") != "1":
        import webbrowser

        def _open():
            time.sleep(0.25)
            try:
                webbrowser.open(url)
            except Exception:
                pass
        threading.Thread(target=_open, daemon=True).start()
    try:
        httpd.serve_forever(poll_interval=0.3)
    except KeyboardInterrupt:
        print("\nArrêt du serveur.", flush=True)
    finally:
        httpd.server_close()


if __name__ == "__main__":
    main()
