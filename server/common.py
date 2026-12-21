"""Shared constants and helpers for the local storage audit tool.

Runs on macOS and Windows. Paths are stored internally with forward slashes
("C:/Users/me/...") even on Windows; OS calls accept them.
"""
import json
import os
import platform
import posixpath
import sys
import time

APP_DIR = os.path.dirname(os.path.abspath(__file__))
ROOT_DIR = os.path.dirname(APP_DIR)
FROZEN = bool(getattr(sys, "frozen", False))


def app_version():
    """Version from package.json (bundled next to the built frontend when frozen)."""
    candidates = []
    if FROZEN:
        candidates.append(os.path.join(getattr(sys, "_MEIPASS", ROOT_DIR), "package.json"))
    candidates.append(os.path.join(ROOT_DIR, "package.json"))
    for path in candidates:
        try:
            with open(path, "r", encoding="utf-8") as f:
                version = str(json.load(f).get("version") or "").strip()
            if version:
                return version
        except Exception:
            continue
    return "0.0.0"
IS_WIN = os.name == "nt"
IS_MAC = sys.platform == "darwin"
OS_NAME = "windows" if IS_WIN else ("macos" if IS_MAC else "linux")
OS_LABEL = "Windows" if IS_WIN else ("macOS" if IS_MAC else "Linux")

if IS_WIN:
    _drive = (os.environ.get("SystemDrive") or "C:").rstrip(":\\/")
    ROOT = _drive + ":/"
else:
    ROOT = "/"


def _default_data_dir():
    if FROZEN:
        if IS_WIN:
            base = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~\\AppData\\Local")
            return os.path.join(base, "Stockage")
        if IS_MAC:
            return os.path.join(os.path.expanduser("~"), "Library", "Application Support", "Stockage")
        return os.path.join(os.path.expanduser("~"), ".local", "share", "stockage")
    return os.path.join(ROOT_DIR, "data")


DATA_DIR = os.environ.get("STORAGE_AUDIT_DATA") or _default_data_dir()
DB_PATH = os.path.join(DATA_DIR, "audit.sqlite")

if FROZEN:
    _base = getattr(sys, "_MEIPASS", os.path.dirname(sys.executable))
    DIST_DIR = os.path.join(_base, "dist")
    if not os.path.isdir(DIST_DIR):
        DIST_DIR = os.path.join(os.path.dirname(sys.executable), "dist")
else:
    DIST_DIR = os.path.join(ROOT_DIR, "dist")

HOME = os.path.realpath(os.path.expanduser("~")).replace("\\", "/").rstrip("/")
if IS_WIN and HOME.endswith(":"):
    HOME += "/"
USER = os.path.basename(HOME) if not IS_WIN else os.path.basename(HOME.rstrip("/"))
if IS_WIN:
    APPDATA = HOME + "/AppData"
    LIB = APPDATA
    APPSUPPORT = APPDATA + "/Roaming"
    CACHES = APPDATA + "/Local"
    CONTAINERS = APPDATA + "/Local/Containers"
    GROUPCONTAINERS = APPDATA + "/Local/GroupContainers"
    LOCALDATA = APPDATA + "/Local"
    TEMP_DIRS = (LOCALDATA + "/Temp", ROOT + "Windows/Temp")
    PROGRAMS_DIRS = (ROOT + "Program Files", ROOT + "Program Files (x86)", LOCALDATA + "/Programs")
else:
    LIB = posixpath.join(HOME, "Library")
    APPDATA = LIB
    APPSUPPORT = posixpath.join(LIB, "Application Support")
    CACHES = posixpath.join(LIB, "Caches")
    CONTAINERS = posixpath.join(LIB, "Containers")
    GROUPCONTAINERS = posixpath.join(LIB, "Group Containers")
    LOCALDATA = HOME + "/.local/share"
    TEMP_DIRS = ("/private/tmp", "/private/var/tmp")
    PROGRAMS_DIRS = ("/Applications", HOME + "/Applications")

# ---------------------------------------------------------------------------
# Kind / flag constants (stored as integers in SQLite for compactness)
# ---------------------------------------------------------------------------
KIND_FILE = 0
KIND_DIR = 1
KIND_SYMLINK = 2
KIND_VOLUME = 3
KIND_TRASHED = 9

FLAG_HIDDEN = 1
FLAG_SYMLINK = 2
FLAG_HARDLINK_DUP = 4
FLAG_SPARSE = 8
FLAG_ICLOUD = 16
FLAG_INACCESSIBLE = 32
FLAG_MOUNT = 64
FLAG_GIT = 128
FLAG_APP_BUNDLE = 256
FLAG_EMPTY = 1024
FLAG_ACTION = 4096

PROTECT_NONE = 0      # selectable
PROTECT_UNLOCK = 1    # rank D or sensitive B/C: requires explicit unlock
PROTECT_HARD = 2      # never deletable (rank F / structural roots)

RANKS = ["S", "A", "B", "C", "D", "F", "?"]
RANK_LABELS = {
    "S": "Supprimable sans risque identifié",
    "A": "Suppression recommandée",
    "B": "Suppression facultative",
    "C": "À vérifier avant suppression",
    "D": "Risque élevé",
    "F": "Protégé",
    "?": "Indéterminé",
}
RANK_ORDER = {"S": 0, "A": 1, "B": 2, "C": 3, "?": 4, "D": 5, "F": 6}

# Five public levels shown to the user. Technical ranks remain available as
# optional detail (S/A/B/C/D/F/?).
RANK_TO_LEVEL = {"S": "green", "A": "green", "B": "blue", "C": "orange",
                 "D": "red", "F": "red", "?": "gray"}
LEVELS = [
    {"key": "green", "label": "Nettoyage recommandé", "short": "Recommandé",
     "description": "Éléments supprimables avec un risque faible.", "ranks": ["S", "A"],
     "color": "#1f9d55", "bg": "#e7f7ee"},
    {"key": "blue", "label": "Potentiellement inutile", "short": "Potentiellement inutile",
     "description": "Éléments probablement dispensables, régénérables ou réinstallables.", "ranks": ["B"],
     "color": "#0a6fd6", "bg": "#e6f1fe"},
    {"key": "orange", "label": "À vérifier", "short": "À vérifier",
     "description": "Éléments qui demandent votre décision.", "ranks": ["C"],
     "color": "#b36b00", "bg": "#fff2dc"},
    {"key": "red", "label": "À conserver", "short": "À conserver",
     "description": "Éléments importants ou risqués à supprimer.", "ranks": ["D", "F"],
     "color": "#c9342b", "bg": "#ffe9e7"},
    {"key": "gray", "label": "Indéterminé", "short": "Indéterminé",
     "description": "Informations insuffisantes pour recommander une action.", "ranks": ["?"],
     "color": "#6b6b70", "bg": "#f1f1f3"},
]
LEVEL_BY_KEY = {lv["key"]: lv for lv in LEVELS}


def level_of(rank):
    return RANK_TO_LEVEL.get(rank, "gray")


CATEGORIES = {
    "systeme": {"label": "Système", "color": "#8e8e93"},
    "applications": {"label": "Applications", "color": "#0a84ff"},
    "donnees_apps": {"label": "Données d'applications", "color": "#5e5ce6"},
    "caches": {"label": "Caches", "color": "#30b0c7"},
    "logs": {"label": "Journaux", "color": "#64d2ff"},
    "temporaires": {"label": "Fichiers temporaires", "color": "#40c8e0"},
    "documents": {"label": "Documents & Bureau", "color": "#ff9f0a"},
    "telechargements": {"label": "Téléchargements", "color": "#ffb340"},
    "medias": {"label": "Photos, vidéos, musique", "color": "#ff375f"},
    "dev": {"label": "Développement", "color": "#30d158"},
    "projets": {"label": "Projets & Git", "color": "#248a3d"},
    "ia": {"label": "Modèles IA locaux", "color": "#bf5af2"},
    "agents_ia": {"label": "Agents IA", "color": "#da8fff"},
    "navigateurs": {"label": "Navigateurs", "color": "#ffd60a"},
    "icloud": {"label": "Synchronisation cloud", "color": "#5ac8fa"},
    "sauvegardes": {"label": "Sauvegardes", "color": "#ff6482"},
    "corbeille": {"label": "Corbeille", "color": "#98989d"},
    "residus": {"label": "Résidus d'applications", "color": "#ac8e68"},
    "identifiants": {"label": "Clés & identifiants", "color": "#ff453a"},
    "autres": {"label": "Autres", "color": "#636366"},
}

if IS_WIN:
    DENY_PREFIXES = [
        ROOT + "Windows", ROOT + "Program Files", ROOT + "Program Files (x86)",
        ROOT + "ProgramData/Microsoft", ROOT + "ProgramData/Package Cache",
        ROOT + "Recovery", ROOT + "System Volume Information", ROOT + "$Recycle.Bin",
        ROOT + "PerfLogs", ROOT + "Boot", ROOT + "EFI",
        HOME + "/.ssh", HOME + "/.gnupg", HOME + "/.aws", HOME + "/.kube",
        HOME + "/.azure", HOME + "/.config/gcloud",
        HOME + "/AppData/Roaming/Microsoft/Credentials",
        HOME + "/AppData/Local/Microsoft/Credentials",
        HOME + "/AppData/Roaming/Microsoft/Protect",
        HOME + "/AppData/Local/Microsoft/Windows/INetCache",
        DATA_DIR.replace("\\", "/"),
        ROOT + "Users/Default", ROOT + "Users/Default User", ROOT + "Users/Public/Desktop",
    ]
    ALLOWED_ROOTS = [
        HOME + "/", ROOT + "ProgramData/", ROOT + "Windows/Temp/",
        ROOT + "Users/Public/", ROOT + "Temp/", ROOT + "$Recycle.Bin/",
    ]
    MOUNT_SKIP = [
        ROOT + "$Recycle.Bin", ROOT + "System Volume Information", ROOT + "Recovery",
        ROOT + "Config.Msi", ROOT + "Windows/WinSxS", ROOT + "Windows/assembly",
        ROOT + "Windows/Installer", ROOT + "Windows/servicing", ROOT + "Windows/SoftwareDistribution",
        ROOT + "ProgramData/Microsoft", ROOT + "ProgramData/Package Cache",
    ]
else:
    # Directories that must never be touched, whatever the database says.
    DENY_PREFIXES = [
        "/System", "/bin", "/sbin", "/usr", "/dev", "/etc", "/private/etc",
        "/private/var/db", "/private/var/vm", "/private/var/protected",
        "/private/var/run", "/private/var/folders", "/private/var/root",
        "/Library/Keychains", "/Library/Apple", "/Library/PrivilegedHelperTools",
        "/Library/Extensions", "/Library/Frameworks", "/Library/LaunchDaemons",
        "/Library/LaunchAgents", "/Library/Preferences", "/Library/User Template",
        "/opt/homebrew/Cellar", "/opt/homebrew/Caskroom", "/opt/homebrew/bin",
        "/opt/homebrew/sbin", "/opt/homebrew/lib", "/opt/homebrew/share",
        "/opt/homebrew/opt", "/opt/homebrew/Library", "/opt/homebrew/Frameworks",
        "/opt/homebrew/include", "/opt/homebrew/etc", "/opt/homebrew/var/lib",
        "/opt/homebrew/var/homebrew/linked",
        os.path.join(HOME, ".ssh"), os.path.join(HOME, ".gnupg"),
        os.path.join(HOME, ".aws"), os.path.join(HOME, ".kube"),
        os.path.join(HOME, ".config", "gcloud"),
        os.path.join(LIB, "Keychains"), os.path.join(LIB, "Mail"),
        os.path.join(LIB, "Messages"), os.path.join(LIB, "Safari"),
        os.path.join(LIB, "Accounts"), os.path.join(LIB, "Cookies"),
        os.path.join(HOME, ".Trash"),
        os.path.join(HOME, ".config", "freebuff-desktop"),
        ROOT_DIR,
    ]
    # Roots under which a deletion is allowed at all (first-level scope check).
    ALLOWED_ROOTS = [
        HOME + "/", "/Applications/", "/Library/Caches/", "/Library/Logs/",
        "/Library/Application Support/", "/Library/Developer/", "/Library/Printers/",
        "/private/tmp/", "/private/var/tmp/", "/private/var/log/",
        "/opt/homebrew/var/homebrew/tmp/", "/Users/Shared/",
    ]
    MOUNT_SKIP = [
        "/System/Volumes", "/Volumes", "/dev", "/net", "/home", "/cores",
        "/.Spotlight-V100", "/.fseventsd", "/.DocumentRevisions-V100",
        "/.Trashes", "/.TemporaryItems", "/.vol", "/mnt", "/sw", "/pkg",
        "/MobileSoftwareUpdate",
    ]

SESSION_HEADER = "X-Audit-Token"
HOST_PORT_DEFAULT = 8765


def now_ts():
    return time.time()


def normp(path):
    """Normalize a filesystem path to the internal forward-slash form."""
    if not path:
        return path
    p = str(path).replace("\\", "/")
    if IS_WIN and len(p) >= 2 and p[1] == ":" and not p.startswith("//"):
        p = p[0].upper() + p[1:]
    return p


def under(path, prefix):
    """True when path is prefix or inside prefix (case-insensitive on Windows)."""
    if path is None or prefix is None:
        return False
    if IS_WIN:
        path, prefix = path.lower(), prefix.lower()
    prefix = prefix.rstrip("/")
    if prefix == "":
        return path.startswith("/") or (len(path) >= 2 and path[1] == ":")
    if IS_WIN and prefix.endswith(":") and len(prefix) == 2:
        return path == prefix + "/" or path.startswith(prefix + "/")
    return path == prefix or path.startswith(prefix + "/")


def parent_path(path):
    """Parent directory, or None at the filesystem root."""
    if not path:
        return None
    p = path.rstrip("/")
    if p == "" or (IS_WIN and len(p) == 2 and p[1] == ":"):
        return None
    if IS_WIN and "/" not in p:
        return None
    parent = posixpath.dirname(p)
    if parent == "":
        return None
    if IS_WIN and len(parent) == 2 and parent[1] == ":":
        return parent + "/"
    return parent


def join_path(base, name):
    if not base:
        return name
    if base.endswith("/"):
        return base + name
    return base + "/" + name


def base_name(path):
    if not path:
        return ""
    p = path.rstrip("/")
    if IS_WIN and len(p) == 2 and p[1] == ":":
        return ""
    return p.rsplit("/", 1)[-1]


def path_depth(path):
    p = path.rstrip("/")
    if IS_WIN and len(p) == 2 and p[1] == ":":
        return 0
    return len([x for x in p.split("/") if x and not (IS_WIN and x.endswith(":"))])


def human_size(n, digits=1):
    # Unités décimales (1 Ko = 1 000 o, 1 Go = 1 000 Mo), comme le Finder.
    n = float(n or 0)
    neg = n < 0
    n = abs(n)
    for unit in ["o", "Ko", "Mo", "Go", "To"]:
        if n < 1000 or unit == "To":
            s = ("%." + str(digits) + "f") % n if unit != "o" else "%d" % round(n)
            s = s.rstrip("0").rstrip(".") if "." in s else s
            return ("-" if neg else "") + s + " " + unit
        n /= 1000.0


def age_days(ts, now=None):
    if not ts:
        return None
    now = now or time.time()
    return max(0.0, (now - ts) / 86400.0)


def is_denied(path):
    for p in DENY_PREFIXES:
        if under(path, p):
            return True
    return False


def is_in_scope(path):
    if not path:
        return False
    if not path.startswith("/") and not (IS_WIN and len(path) >= 3 and path[1] == ":" and path[2] == "/"):
        return False
    if ".." in path.split("/"):
        return False
    for r in ALLOWED_ROOTS:
        if IS_WIN:
            if under(path, r) or path == r.rstrip("/"):
                return True
        elif path.startswith(r):
            return True
    return False


def platform_info():
    return {
        "os": OS_NAME,
        "os_label": OS_LABEL,
        "machine": platform.machine(),
        "root": ROOT,
        "hostname": platform.node(),
        "home": HOME,
    }

