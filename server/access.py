"""macOS file-access permissions, requested together in a single pass.

macOS asks for each protected place separately (Desktop, Documents, Downloads,
external volumes, Finder automation, Full Disk Access). Instead of letting
those dialogs appear at random moments during a scan, Stockage can trigger
them one after another in one explicit step, then report what was granted.

Nothing here changes files: the module only lists one entry of a folder (which
makes macOS show its permission dialog when needed) and asks Finder for its
trash count (which shows the Automation dialog once).

Full Disk Access cannot be requested by an application: macOS only allows the
user to enable it in System Settings. We detect its state and offer a button
that opens the right pane.
"""
import errno
import os
import plistlib
import subprocess
import sys
import threading
import time

from common import FROZEN, HOME, IS_MAC

# Order in which the dialogs are shown. Simple folders first (the three
# dialogs macOS shows to every app), then drives, Finder and Full Disk Access.
FOLDER_SPECS = (
    ("desktop", "Bureau", HOME + "/Desktop", "Lire les fichiers posés sur le Bureau."),
    ("documents", "Documents", HOME + "/Documents", "Lire vos documents personnels et vos projets."),
    ("downloads", "Téléchargements", HOME + "/Downloads", "Lire les fichiers téléchargés."),
)

FDA_PROBES = (
    HOME + "/Library/Safari",
    HOME + "/Library/Mail",
    HOME + "/Library/Messages",
)

PANES = {
    "full_disk": "x-apple.systempreferences:com.apple.preference.security?Privacy_AllFiles",
    "files": "x-apple.systempreferences:com.apple.preference.security?Privacy_FilesAndFolders",
    "automation": "x-apple.systempreferences:com.apple.preference.security?Privacy_Automation",
}

STATE_LOCK = threading.RLock()
_STATE = {
    "running": False,
    "done": False,
    "requested": False,
    "current": None,
    "started": None,
    "finished": None,
    "items": {},
}


# ---------------------------------------------------------------------------
# Item definitions
# ---------------------------------------------------------------------------
def _base_items():
    items = []
    for key, label, _path, detail in FOLDER_SPECS:
        items.append({"id": key, "label": label, "detail": detail, "kind": "folder",
                      "pane": "files", "state": "unknown"})
    items.append({"id": "removable", "label": "Volumes externes",
                  "detail": "Clés USB et disques externes branchés.",
                  "kind": "folder", "pane": "files", "state": "unknown"})
    items.append({"id": "finder", "label": "Corbeille (Finder)",
                  "detail": "Déplacer, restaurer et supprimer des éléments avec le Finder.",
                  "kind": "automation", "pane": "automation", "state": "unknown"})
    items.append({"id": "full_disk", "label": "Accès complet au disque",
                  "detail": "Lire les zones protégées (Mail, Messages, Safari, sauvegardes) et limiter les refus.",
                  "kind": "settings", "pane": "full_disk", "state": "unknown"})
    return items


def _ensure_items_locked():
    if not _STATE["items"]:
        for it in _base_items():
            _STATE["items"][it["id"]] = it


def _set_item(key, state):
    with STATE_LOCK:
        _ensure_items_locked()
        it = _STATE["items"].get(key)
        if it is not None:
            it["state"] = state


def _set_current(key):
    with STATE_LOCK:
        _STATE["current"] = key


# ---------------------------------------------------------------------------
# Probes (never start a dialog)
# ---------------------------------------------------------------------------
def probe_fda():
    """Return 'granted', 'needed' or 'unknown' without showing any dialog."""
    if not IS_MAC:
        return "unavailable"
    seen = False
    for path in FDA_PROBES:
        try:
            exists = os.path.exists(path)
        except OSError:
            exists = False
        if not exists:
            continue
        seen = True
        try:
            if os.path.isdir(path):
                os.listdir(path)
            else:
                with open(path, "rb") as f:
                    f.read(16)
            return "granted"
        except OSError as exc:
            if exc.errno in (errno.EPERM, errno.EACCES) or isinstance(exc, PermissionError):
                return "needed"
    return "needed" if seen else "unknown"


def _diskutil_info(path):
    try:
        p = subprocess.run(["/usr/sbin/diskutil", "info", "-plist", path],
                           stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=6)
        if p.returncode != 0:
            return {}
        data = plistlib.loads(p.stdout)
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def external_volumes():
    """List mounted external volumes (USB drives, SD cards), never disk images."""
    out = []
    if not IS_MAC:
        return out
    try:
        names = sorted(os.listdir("/Volumes"))
    except OSError:
        return out
    for name in names:
        if name.startswith("."):
            continue
        path = "/Volumes/" + name
        if os.path.islink(path):
            continue
        info = _diskutil_info(path)
        if not info or info.get("Internal") is True:
            continue
        proto = str(info.get("BusProtocol") or "")
        if proto in ("Disk Image", "Network", "Apple Fabric"):
            continue
        if info.get("Ejectable") or info.get("RemovableMedia") or info.get("RemovableMediaOrExternal"):
            out.append(path)
    return out


# ---------------------------------------------------------------------------
# Requests (these DO show macOS dialogs, one after the other)
# ---------------------------------------------------------------------------
def _probe_dir(path):
    """List one entry of a folder. Returns granted / denied / unavailable."""
    if not os.path.isdir(path):
        return "unavailable"
    try:
        with os.scandir(path) as it:
            for _ in it:
                break
        return "granted"
    except FileNotFoundError:
        return "unavailable"
    except OSError as exc:
        if isinstance(exc, PermissionError) or exc.errno in (errno.EPERM, errno.EACCES):
            return "denied"
        return "denied"


def _probe_removable():
    vols = external_volumes()
    if not vols:
        return "unavailable"
    result = "unavailable"
    for path in vols:
        st = _probe_dir(path)
        if st == "granted":
            return "granted"
        result = st
    return result


def _probe_finder():
    """Ask Finder for one harmless value: shows the Automation dialog once."""
    try:
        p = subprocess.run(["/usr/bin/osascript", "-e", 'tell application "Finder" to count items of trash'],
                           stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=90)
        if p.returncode == 0:
            return "granted"
        return "denied"
    except subprocess.TimeoutExpired:
        return "denied"
    except Exception:
        return "unavailable"


def folder_state(path):
    """Expose the folder probe for tests (path can be any directory)."""
    return _probe_dir(path)


def _run_request():
    try:
        for key, _label, path, _detail in FOLDER_SPECS:
            _set_current(key)
            _set_item(key, "asking")
            _set_item(key, _probe_dir(path))
        _set_current("removable")
        _set_item("removable", "asking")
        _set_item("removable", _probe_removable())
        _set_current("finder")
        _set_item("finder", "asking")
        _set_item("finder", _probe_finder())
        _set_current("full_disk")
        _set_item("full_disk", probe_fda())
        _set_current(None)
    finally:
        with STATE_LOCK:
            _STATE["running"] = False
            _STATE["done"] = True
            _STATE["current"] = None
            _STATE["finished"] = time.time()


def start():
    """Start asking for every permission in the background (macOS only)."""
    if not IS_MAC:
        return status()
    with STATE_LOCK:
        _ensure_items_locked()
        if _STATE["running"]:
            return _status_locked()
        _STATE["running"] = True
        _STATE["done"] = False
        _STATE["requested"] = True
        _STATE["started"] = time.time()
        _STATE["finished"] = None
        _STATE["current"] = None
        for it in _STATE["items"].values():
            it["state"] = "pending"
    t = threading.Thread(target=_run_request, daemon=True, name="access")
    t.start()
    return status()


def refresh():
    """Re-read the Full Disk Access state (after the user changed it)."""
    if IS_MAC:
        _set_item("full_disk", probe_fda())
    return status()


# ---------------------------------------------------------------------------
# Status
# ---------------------------------------------------------------------------
def _status_locked():
    order = [k for k, *_ in FOLDER_SPECS] + ["removable", "finder", "full_disk"]
    items = []
    for key in order:
        it = _STATE["items"].get(key)
        if it:
            items.append(dict(it))
    return {
        "supported": IS_MAC,
        "platform": "macos" if IS_MAC else ("windows" if os.name == "nt" else "linux"),
        "home": HOME,
        "running": _STATE["running"],
        "done": _STATE["done"],
        "requested": _STATE["requested"],
        "current": _STATE["current"],
        "started": _STATE["started"],
        "finished": _STATE["finished"],
        "items": items,
        "relaunchable": bool(IS_MAC and FROZEN),
        "panes": dict(PANES),
    }


def status():
    with STATE_LOCK:
        _ensure_items_locked()
        if not _STATE["requested"]:
            # Full Disk Access can be checked without showing any dialog.
            _STATE["items"]["full_disk"]["state"] = probe_fda()
        return _status_locked()


# ---------------------------------------------------------------------------
# System Settings / relaunch
# ---------------------------------------------------------------------------
def open_settings(pane="full_disk"):
    if not IS_MAC:
        return False, "Les Réglages Système ne concernent que macOS."
    url = PANES.get(pane) or PANES["full_disk"]
    try:
        p = subprocess.run(["/usr/bin/open", url], stdout=subprocess.DEVNULL,
                           stderr=subprocess.DEVNULL, timeout=10)
        if p.returncode != 0:
            return False, "Impossible d'ouvrir les Réglages Système."
        return True, ""
    except Exception as exc:
        return False, "Impossible d'ouvrir les Réglages Système : %s" % str(exc)[:120]


def app_bundle_path():
    """Path of Stockage.app when running as a packaged macOS application."""
    exe = os.path.realpath(sys.executable)
    parts = exe.split(os.sep)
    for i in range(len(parts) - 1, -1, -1):
        if parts[i].endswith(".app"):
            return os.sep.join(parts[:i + 1])
    return None


def relaunch():
    """Quit and reopen the packaged app (needed after a Full Disk Access change)."""
    bundle = app_bundle_path()
    if not (IS_MAC and FROZEN and bundle):
        return False, "Le redémarrage automatique n'est disponible que dans l'application installée."
    # Never interrupt a running scan or cleanup: the user restarts later.
    try:
        import db
        conn = db.connect()
        meta = db.meta_get("scan_state", "", conn)
        if meta == "running":
            return False, "Une analyse est en cours : attendez la fin ou la pause avant de redémarrer Stockage."
    except Exception:
        pass

    def _later():
        time.sleep(0.6)
        try:
            subprocess.Popen(["/bin/sh", "-c", 'sleep 1.2; /usr/bin/open -n "$1"', "sh", bundle],
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                             start_new_session=True)
        finally:
            os._exit(0)

    threading.Thread(target=_later, daemon=True, name="relaunch").start()
    return True, ""
