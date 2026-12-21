"""Application discovery: bundles (macOS) / registry programs (Windows),
running processes, startup services and last-use information."""
import json
import os
import plistlib
import re
import subprocess
import time

from common import HOME, IS_MAC, IS_WIN, ROOT, normp, under
import platforms
import rules

GENERIC_WORDS = {"app", "apps", "mac", "macos", "desktop", "client", "helper", "agent", "pro", "free", "local", "beta", "ide", "studio", "setup", "builder", "launcher", "handler", "url", "utility", "extension"}
VENDOR_WORDS = {"google", "apple", "microsoft", "openai", "anthropic", "synology", "github", "cloud", "cloudstation"}


def _run(argv, timeout=8):
    try:
        p = subprocess.run(argv, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                           timeout=timeout)
        return p.returncode, p.stdout.decode("utf-8", "replace")
    except Exception:
        return 1, ""


# ---------------------------------------------------------------------------
# macOS discovery
# ---------------------------------------------------------------------------
def read_info_plist(app_path):
    info_path = os.path.join(app_path, "Contents", "Info.plist")
    try:
        with open(info_path, "rb") as f:
            data = plistlib.load(f)
    except Exception:
        return {}
    return data if isinstance(data, dict) else {}


def _app_dirs():
    dirs = []
    for base, system in (("/Applications", False), (HOME + "/Applications", False),
                         ("/System/Applications", True)):
        dirs.append((base, system))
        dirs.append((base + "/Utilities", system))
    return dirs


def _discover_mac():
    apps = []
    seen = set()
    for base, is_system in _app_dirs():
        try:
            names = sorted(os.listdir(base), key=str.lower)
        except OSError:
            continue
        for n in names:
            if not n.endswith(".app"):
                continue
            path = base + "/" + n
            try:
                if not os.path.isdir(path) or os.path.islink(path):
                    continue
            except OSError:
                continue
            if path in seen:
                continue
            seen.add(path)
            info = read_info_plist(path)
            bid = str(info.get("CFBundleIdentifier") or "").strip() or ("unknown." + re.sub(r"[^a-zA-Z0-9]+", ".", n[:-4].lower()))
            name = str(info.get("CFBundleDisplayName") or info.get("CFBundleName") or n[:-4]).strip()
            version = str(info.get("CFBundleShortVersionString") or info.get("CFBundleVersion") or "—")
            exe = str(info.get("CFBundleExecutable") or "")
            try:
                st = os.lstat(path)
                mtime, ctime = st.st_mtime, getattr(st, "st_birthtime", st.st_ctime)
            except OSError:
                mtime = ctime = None
            apps.append({
                "bundle_id": bid, "name": name, "path": path, "version": version,
                "executable": os.path.join(path, "Contents", "MacOS", exe) if exe else "",
                "is_system": 1 if (is_system or path.startswith("/System/")) else 0,
                "mtime": mtime, "ctime": ctime, "vendor": "", "uninstall": "",
                "min_os": str(info.get("LSMinimumSystemVersion") or ""),
            })
    by_id = {}
    for a in apps:
        k = a["bundle_id"]
        if k not in by_id or (by_id[k]["is_system"] and not a["is_system"]):
            by_id[k] = a
    out = list(by_id.values())
    out.sort(key=lambda a: a["name"].lower())
    return out


# ---------------------------------------------------------------------------
# Windows discovery (registry uninstall keys + Program Files folders)
# ---------------------------------------------------------------------------
def _win_registry_programs():
    import winreg
    entries = []
    keys = [
        (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall", True),
        (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall", False),
        (winreg.HKEY_CURRENT_USER, r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall", False),
    ]
    for hive, base, is_system in keys:
        try:
            root = winreg.OpenKey(hive, base)
        except OSError:
            continue
        with root:
            i = 0
            while True:
                try:
                    sub = winreg.EnumKey(root, i)
                    i += 1
                except OSError:
                    break
                try:
                    with winreg.OpenKey(root, sub) as k:
                        vals = {}
                        for vn in ("DisplayName", "DisplayVersion", "Publisher", "InstallLocation",
                                   "UninstallString", "QuietUninstallString", "DisplayIcon", "EstimatedSize"):
                            try:
                                v, _ = winreg.QueryValueEx(k, vn)
                                vals[vn] = v
                            except OSError:
                                pass
                except OSError:
                    continue
                name = str(vals.get("DisplayName") or "").strip()
                loc = str(vals.get("InstallLocation") or "").strip()
                if not name:
                    continue
                if not loc:
                    icon = str(vals.get("DisplayIcon") or "").split(",")[0].strip('" ')
                    if icon and os.path.isdir(os.path.dirname(icon)):
                        loc = os.path.dirname(icon)
                loc = normp(loc).rstrip("/") if loc else ""
                exe = ""
                icon = str(vals.get("DisplayIcon") or "").split(",")[0].strip('" ')
                if icon:
                    exe = normp(icon)
                system = 1 if (is_system or str(vals.get("Publisher") or "").lower() == "microsoft corporation"
                               or (loc and under(loc, ROOT + "Windows"))) else 0
                bid = "win." + re.sub(r"[^a-z0-9]+", ".", (name or sub).lower()).strip(".")
                if len(bid) < 5:
                    bid = "win." + sub.lower()
                entries.append({
                    "bundle_id": bid, "name": name, "path": loc,
                    "version": str(vals.get("DisplayVersion") or "—"), "executable": exe,
                    "is_system": system, "mtime": None, "ctime": None,
                    "vendor": str(vals.get("Publisher") or ""),
                    "uninstall": str(vals.get("QuietUninstallString") or vals.get("UninstallString") or ""),
                    "min_os": "",
                })
    return entries


def _win_program_folders(known_paths):
    out = []
    roots = [ROOT + "Program Files", ROOT + "Program Files (x86)", HOME + "/AppData/Local/Programs"]
    lower_known = {p.lower() for p in known_paths if p}
    for base in roots:
        try:
            names = sorted(os.listdir(base), key=str.lower)
        except OSError:
            continue
        is_user = base.startswith(HOME)
        for n in names:
            path = base + "/" + n
            try:
                if not os.path.isdir(path) or os.path.islink(path):
                    continue
            except OSError:
                continue
            if path.lower() in lower_known:
                continue
            # skip folders that are clearly shared runtimes
            if n.lower() in ("common files", "windowsapps", "modifiablewindowsapps", "dotnet", "microsoft",
                             "internet explorer", "windows defender", "windows nt", "reference assemblies",
                             "msbuild", "microsoft sdks", "microsoft office"):
                continue
            try:
                st = os.lstat(path)
                mtime, ctime = st.st_mtime, st.st_ctime
            except OSError:
                mtime = ctime = None
            out.append({
                "bundle_id": "folder." + re.sub(r"[^a-z0-9]+", ".", n.lower()).strip("."),
                "name": n, "path": path, "version": "—", "executable": "",
                "is_system": 0 if is_user else 1, "mtime": mtime, "ctime": ctime,
                "vendor": "", "uninstall": "", "min_os": "",
            })
    return out


def _discover_windows():
    entries = _win_registry_programs()
    by_id = {}
    for a in entries:
        k = a["bundle_id"]
        if k in by_id:
            if not by_id[k]["path"] and a["path"]:
                by_id[k] = a
            continue
        by_id[k] = a
    known = [a["path"] for a in by_id.values()]
    for a in _win_program_folders(known):
        by_id.setdefault(a["bundle_id"], a)
    out = []
    seen_paths = set()
    for a in sorted(by_id.values(), key=lambda x: x["name"].lower()):
        if a["path"] and a["path"].lower() in seen_paths:
            continue
        if a["path"]:
            seen_paths.add(a["path"].lower())
        out.append(a)
    return out


def discover_apps():
    if IS_WIN:
        return _discover_windows()
    return _discover_mac()


def _norm(s):
    return "".join(ch for ch in s.lower() if ch.isalnum())


def build_app_keys(apps):
    keys = {}
    for a in sorted(apps, key=lambda x: (x["name"].count(" "), -len(x["name"]))):
        bid = a["bundle_id"]
        if bid.lower().startswith("com.apple.") or a.get("is_system"):
            continue  # system apps are matched by exact bundle id only
        cands = set()
        cands.add(_norm(a["name"]))
        parts = [p for p in re.split(r"[\s\-_.]+", a["name"]) if p]
        while len(parts) > 1 and parts[-1].lower() in GENERIC_WORDS:
            parts = parts[:-1]
            cands.add(_norm(" ".join(parts)))
        last = bid.split(".")[-1]
        if len(last) >= 5 and last.lower() not in GENERIC_WORDS and last.lower() not in VENDOR_WORDS and not last.isdigit():
            cands.add(_norm(last))
        for c in cands:
            if c and len(c) >= 4 and c not in GENERIC_WORDS and c not in VENDOR_WORDS:
                keys.setdefault(c, bid)
    return keys


def set_app_index(apps):
    ids = set()
    names = {}
    keys = build_app_keys(apps)
    for a in apps:
        ids.add(a["bundle_id"].lower())
        names[a["bundle_id"].lower()] = a["name"]
    rules.APP_INDEX.clear()
    rules.APP_INDEX.update({"ids": ids, "keys": keys, "names": names, "installed": True})


def list_processes():
    return platforms.list_processes()


def _loaded_services():
    if not IS_MAC:
        return {}
    loaded = {}
    rc, out = _run(["/bin/launchctl", "list"])
    if rc == 0:
        for line in out.splitlines()[1:]:
            parts = line.split("\t")
            if len(parts) >= 3:
                loaded[parts[2].strip()] = parts[:2]
    return loaded


def startup_entries():
    """Startup programs (LaunchAgents on macOS, Run keys + Startup folders on Windows)."""
    out = []
    if IS_WIN:
        import winreg
        for hive, sub in ((winreg.HKEY_CURRENT_USER, r"SOFTWARE\Microsoft\Windows\CurrentVersion\Run"),
                          (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Windows\CurrentVersion\Run")):
            try:
                with winreg.OpenKey(hive, sub) as k:
                    i = 0
                    while True:
                        try:
                            name, val, _ = winreg.EnumValue(k, i)
                            i += 1
                        except OSError:
                            break
                        out.append({"label": name, "path": sub, "program": str(val), "args": [],
                                    "run_at_load": True, "loaded": True})
            except OSError:
                continue
        for base in (HOME + "/AppData/Roaming/Microsoft/Windows/Start Menu/Programs/Startup",
                     ROOT + "ProgramData/Microsoft/Windows/Start Menu/Programs/StartUp"):
            try:
                names = os.listdir(base)
            except OSError:
                continue
            for n in sorted(names):
                if n.lower() == "desktop.ini":
                    continue
                out.append({"label": n, "path": base + "/" + n, "program": base + "/" + n,
                            "args": [], "run_at_load": True, "loaded": True})
        return out
    dirs = [HOME + "/Library/LaunchAgents", "/Library/LaunchAgents", "/Library/LaunchDaemons"]
    for d in dirs:
        try:
            names = os.listdir(d)
        except OSError:
            continue
        for n in sorted(names):
            if not n.endswith(".plist"):
                continue
            p = os.path.join(d, n)
            try:
                with open(p, "rb") as f:
                    pl = plistlib.load(f)
            except Exception:
                continue
            if not isinstance(pl, dict):
                continue
            label = str(pl.get("Label") or n[:-6])
            args = pl.get("ProgramArguments") or []
            if not isinstance(args, list):
                args = []
            prog = str(pl.get("Program") or (args[0] if args else "") or "")
            out.append({"label": label, "path": p, "program": prog,
                        "args": [str(x) for x in args], "run_at_load": bool(pl.get("RunAtLoad"))})
    return out


def match_services(app, agents, loaded):
    bid = app["bundle_id"].lower()
    path = (app.get("path") or "").lower()
    name_norm = _norm(app["name"])
    res = []
    for ag in agents:
        hay = " ".join([ag["label"], ag["program"], " ".join(ag["args"]), ag["path"]]).lower()
        if bid in hay or (path and path in hay) or (len(name_norm) >= 5 and name_norm in _norm(hay)):
            res.append({"label": ag["label"], "path": ag["path"],
                        "program": ag["program"] or (ag["args"][0] if ag["args"] else ""),
                        "run_at_load": ag["run_at_load"],
                        "loaded": ag["label"] in loaded,
                        "pid": loaded.get(ag["label"], ["", ""])[0]})
    return res


def spotify_last_used(path):
    if not IS_MAC:
        return None
    rc, out = _run(["/usr/bin/mdls", "-name", "kMDItemLastUsedDate", "-raw", path], timeout=6)
    if rc != 0:
        return None
    s = out.strip()
    if not s or s == "(null)":
        return None
    m = re.match(r"(\d{4})-(\d{2})-(\d{2}) (\d{2}):(\d{2}):(\d{2})", s)
    if not m:
        return None
    try:
        import calendar
        return float(calendar.timegm(tuple(int(x) for x in m.groups()) + (0, 0, 0)))
    except Exception:
        return None


def use_count(path):
    if not IS_MAC:
        return None
    rc, out = _run(["/usr/bin/mdls", "-name", "kMDItemUseCount", "-raw", path], timeout=6)
    if rc != 0:
        return None
    s = out.strip()
    return int(s) if s.isdigit() else None


def _merge_metadata(out, chunk, plist, calendar):
    for path, meta in zip(chunk, plist):
        if not isinstance(meta, dict):
            continue
        last_used = meta.get("kMDItemLastUsedDate")
        if hasattr(last_used, "timetuple"):
            try:
                out[path]["last_used"] = float(calendar.timegm(last_used.timetuple()))
            except Exception:
                pass
        count = meta.get("kMDItemUseCount")
        if isinstance(count, int):
            out[path]["use_count"] = count


def runtime_metadata(paths):
    """Last-used date and use count for many apps with ONE mdls call per batch.

    Calling mdls once per app took ~0.15 s each (about 25 s on a typical Mac).
    `mdls -plist -` accepts many paths at once and returns one dict per path in
    the same order.
    """
    import calendar
    out = {p: {"last_used": None, "use_count": None} for p in paths if p}
    todo = [p for p in dict.fromkeys(paths) if p]
    if not IS_MAC or not todo:
        return out

    def run(chunk, depth=0):
        if not chunk:
            return
        try:
            p = subprocess.run(["/usr/bin/mdls", "-plist", "-", "-name", "kMDItemLastUsedDate",
                                "-name", "kMDItemUseCount"] + chunk,
                               stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=30)
        except Exception:
            return
        plist = None
        if p.returncode == 0:
            try:
                plist = plistlib.loads(p.stdout)
            except Exception:
                plist = None
        if isinstance(plist, list) and len(plist) == len(chunk):
            _merge_metadata(out, chunk, plist, calendar)
            return
        # One vanished path makes mdls fail as a whole: split to isolate it.
        if len(chunk) > 1 and depth < 8:
            mid = len(chunk) // 2
            run(chunk[:mid], depth + 1)
            run(chunk[mid:], depth + 1)

    for i in range(0, len(todo), 250):
        run(todo[i:i + 250])
    return out


def enrich_apps_runtime(apps):
    """Add running processes, services and last-used info."""
    procs = list_processes()
    agents = startup_entries()
    loaded = _loaded_services()
    meta = {}
    if IS_MAC:
        wanted = [a.get("path") for a in apps if a.get("path") and not a.get("is_system")]
        meta = runtime_metadata(wanted)
    for a in apps:
        pids = []
        apath = (a.get("path") or "").lower()
        exe = (a.get("executable") or "").lower()
        for pid, comm in procs:
            c = comm.lower()
            if not apath:
                continue
            if c == apath or c.startswith(apath + "/") or c.startswith(apath + "\\") or (exe and c == exe):
                pids.append(pid)
        if not pids and not IS_WIN and a["name"]:
            # macOS: process may be the binary inside the bundle
            pass
        a["running"] = 1 if pids else 0
        a["running_pids"] = ",".join(str(p) for p in pids[:12])
        a["services"] = match_services(a, agents, loaded)
        if a.get("is_system") or IS_WIN:
            # Windows does not expose a reliable per-app last-used date without
            # reading event logs; leave it unknown instead of guessing.
            a["last_used"] = a.get("last_used") if not a.get("is_system") else None
            a["use_count"] = None
        else:
            info = meta.get(a.get("path")) or {}
            a["last_used"] = info.get("last_used")
            a["use_count"] = info.get("use_count")
    return apps


def windows_uninstall_argv(app_row):
    """Return argv list for the native uninstaller of a Windows app, or None."""
    if not IS_WIN:
        return None
    raw = ""
    try:
        info = json.loads(app_row["info"] or "{}") if app_row["info"] else {}
        raw = info.get("uninstall") or ""
    except Exception:
        raw = ""
    if not raw and app_row["bundle_id"]:
        for a in _win_registry_programs():
            if a["bundle_id"] == app_row["bundle_id"]:
                raw = a.get("uninstall") or ""
                break
    if not raw:
        return None
    import shlex
    try:
        argv = shlex.split(raw, posix=False)
    except ValueError:
        return None
    argv = [x.strip('"') for x in argv if x]
    if not argv:
        return None
    exe = os.path.basename(argv[0]).lower()
    if exe not in ("msiexec.exe", "msiexec"):
        # Only allow uninstallers located under a real program directory.
        p = normp(argv[0])
        if not any(under(p, r) or p.lower().startswith(r.lower()) for r in (
                ROOT + "Windows", ROOT + "Program Files", ROOT + "Program Files (x86)", HOME)):
            return None
    return argv


def path_for_pid(pid):
    if IS_WIN:
        return ""
    rc, out = _run(["/bin/ps", "-p", str(pid), "-o", "comm="], timeout=4)
    return out.strip() if rc == 0 else ""
