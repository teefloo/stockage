"""OS-specific primitives: trash, reveal, disk information, processes.

macOS uses the native Trash (via /usr/bin/trash when present, Finder otherwise).
Windows uses a reversible application trash folder inside the local data
directory (items can be restored from the journal and purged permanently).
Linux/other uses the same application trash folder.
"""
import json
import os
import shutil
import subprocess
import time
import uuid

from common import (
    DATA_DIR, HOME, IS_MAC, IS_WIN, ROOT, base_name, join_path, normp, under,
)


def _run(argv, timeout=15):
    try:
        p = subprocess.run(argv, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=timeout)
        return p.returncode, p.stdout
    except Exception:
        return 1, b""


# ---------------------------------------------------------------------------
# Trash
# ---------------------------------------------------------------------------
def app_trash_dir():
    d = os.path.join(DATA_DIR, "trash")
    os.makedirs(d, exist_ok=True)
    return d


if IS_MAC:
    def _osascript(script, timeout=30):
        try:
            p = subprocess.run(["/usr/bin/osascript", "-"], input=script.encode("utf-8"),
                               stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=timeout)
            return p.returncode, p.stdout.decode("utf-8", "replace").strip(), p.stderr.decode("utf-8", "replace").strip()
        except subprocess.TimeoutExpired:
            return 124, "", "Délai dépassé (une boîte de dialogue Finder est peut-être ouverte)."
        except Exception as exc:
            return 1, "", str(exc)

    def _as_str(s):
        return s.replace("\\", "\\\\").replace('"', '\\"')

    def trash_list():
        script = ('tell application "Finder"\n'
                  '  set AppleScript\'s text item delimiters to linefeed\n'
                  '  if (count of items of trash) = 0 then return ""\n'
                  '  return (name of every item of trash) as text\n'
                  'end tell\n')
        rc, out, err = _osascript(script, timeout=25)
        if rc != 0:
            raise OSError("Impossible de lire la corbeille via Finder : " + (err or "erreur inconnue"))
        if not out:
            return []
        return [l for l in out.split("\n") if l != ""]

    def trash_move(path):
        if os.path.exists("/usr/bin/trash"):
            try:
                p = subprocess.run(["/usr/bin/trash", path], stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=180)
                if p.returncode == 0 and not os.path.lexists(path):
                    return True, ""
                err = (p.stderr or p.stdout).decode("utf-8", "replace").strip()
                if p.returncode != 0:
                    return False, err or "trash a échoué (code %d)" % p.returncode
            except subprocess.TimeoutExpired:
                return False, "Délai dépassé pendant le déplacement vers la corbeille."
        script = 'tell application "Finder" to delete (POSIX file "%s" as alias)\n' % _as_str(path)
        rc, out, err = _osascript(script, timeout=180)
        if rc == 0 and not os.path.lexists(path):
            return True, ""
        return False, err or "Finder n'a pas pu déplacer l'élément."

    def trash_restore_name(trash_name, parent_dir):
        script = ('tell application "Finder"\n'
                  '  move item "%s" of trash to (POSIX file "%s" as alias)\n'
                  'end tell\n') % (_as_str(trash_name), _as_str(parent_dir))
        rc, out, err = _osascript(script, timeout=120)
        return rc == 0, err or out

    def trash_purge_name(trash_name):
        script = ('with timeout of 25 seconds\n'
                  '  tell application "Finder" to delete item "%s" of trash\n'
                  'end timeout\n') % _as_str(trash_name)
        rc, out, err = _osascript(script, timeout=35)
        return rc == 0, err or out

else:
    def trash_list():
        d = app_trash_dir()
        return sorted(os.listdir(d))

    def trash_move(path):
        d = app_trash_dir()
        name = uuid.uuid4().hex[:12] + "__" + base_name(path)
        target = os.path.join(d, name)
        try:
            try:
                os.rename(path, target)
            except OSError:
                shutil.move(path, target)
            if os.path.lexists(path):
                return False, "L'élément est toujours présent après déplacement."
            return True, ""
        except PermissionError:
            return False, "Accès refusé : l'élément est peut-être ouvert dans une application ou protégé."
        except OSError as exc:
            return False, str(exc)[:200]

    def trash_restore_name(trash_name, parent_dir):
        d = app_trash_dir()
        src = os.path.join(d, trash_name)
        if not os.path.lexists(src):
            return False, "L'élément n'est plus dans la corbeille de l'application."
        if "__" in trash_name:
            orig = trash_name.split("__", 1)[1]
        else:
            orig = trash_name
        dst = os.path.join(parent_dir, orig)
        if os.path.lexists(dst):
            return False, "Un élément existe déjà à cet emplacement."
        try:
            try:
                os.rename(src, dst)
            except OSError:
                shutil.move(src, dst)
            return True, ""
        except OSError as exc:
            return False, str(exc)[:200]

    def trash_purge_name(trash_name):
        src = os.path.join(app_trash_dir(), trash_name)
        try:
            if os.path.isdir(src) and not os.path.islink(src):
                shutil.rmtree(src)
            elif os.path.lexists(src):
                os.unlink(src)
            return not os.path.lexists(src), ""
        except OSError as exc:
            return False, str(exc)[:200]


# ---------------------------------------------------------------------------
# Reveal in file manager
# ---------------------------------------------------------------------------
def reveal(path):
    if IS_MAC:
        p = subprocess.run(["/usr/bin/open", "-R", path], stdout=subprocess.DEVNULL,
                           stderr=subprocess.DEVNULL, timeout=10)
        return p.returncode == 0
    if IS_WIN:
        p = subprocess.run(["explorer", "/select,", os.path.normpath(path)],
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=10)
        return p.returncode in (0, 1)
    # Linux fallback
    parent = os.path.dirname(path)
    p = subprocess.run(["xdg-open", parent if os.path.isdir(parent) else path],
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=10)
    return p.returncode == 0


# ---------------------------------------------------------------------------
# Disks / volumes
# ---------------------------------------------------------------------------
def disk_usage(path=None):
    p = path or ROOT
    try:
        if IS_WIN:
            u = shutil.disk_usage(p)
            return {"total": u.total, "free": u.free, "used": u.used}
        st = os.statvfs(p)
        total = st.f_blocks * st.f_frsize
        free = st.f_bavail * st.f_frsize
        return {"total": total, "free": free, "used": total - free}
    except OSError:
        return {"total": 0, "free": 0, "used": 0}


def collect_mounts():
    if IS_WIN:
        return []
    rc, out = _run(["/sbin/mount"])
    mounts = []
    for line in out.decode("utf-8", "replace").splitlines():
        import re
        m = re.search(r" on (.+?) \(([^)]*)\)\s*$", line)
        if m:
            mounts.append({"point": m.group(1), "options": m.group(2), "raw": line})
    return mounts


def collect_volumes():
    info = {"total": 0, "free": 0, "used": 0, "volumes": [], "snapshots": [],
            "tm_destinations": None, "mounted_images": [], "mounts": [], "other_mounts": []}
    info.update(disk_usage())
    if not IS_MAC:
        if IS_WIN:
            info["volumes"] = [{"ref": ROOT, "size": info["total"], "free": info["free"],
                                "volumes": [{"name": base_name(ROOT.rstrip("/")), "role": ["System"],
                                             "mount": ROOT, "consumed": info["used"]}]}]
        return info
    import plistlib
    mounts = collect_mounts()
    info["mounts"] = mounts
    rc, out = _run(["/usr/sbin/diskutil", "apfs", "list", "-plist"])
    if rc == 0:
        try:
            pl = plistlib.loads(out)
            for cont in pl.get("Containers", []) or []:
                c = {"ref": cont.get("ContainerReference"), "size": cont.get("Size"),
                     "free": cont.get("CapacityNotAllocated"), "volumes": []}
                for v in cont.get("Volumes", []) or []:
                    c["volumes"].append({
                        "name": v.get("Name"), "role": v.get("Roles") or v.get("Role"),
                        "mount": v.get("MountPoint"), "consumed": v.get("CapacityConsumed"),
                        "sealed": bool(v.get("Sealed")),
                        "encrypted": bool(v.get("FileVault") or v.get("Encrypted")),
                        "device": v.get("DeviceIdentifier"),
                    })
                info["volumes"].append(c)
        except Exception:
            pass
    rc, out = _run(["/usr/bin/tmutil", "listlocalsnapshots", "/"])
    if rc == 0:
        for line in out.decode("utf-8", "replace").splitlines():
            line = line.strip()
            if line and not line.startswith("Snapshots"):
                info["snapshots"].append(line)
    rc, out = _run(["/usr/bin/tmutil", "destinationinfo"])
    if rc == 0:
        info["tm_destinations"] = out.decode("utf-8", "replace").strip() or "Aucune destination configurée"
    rc, out = _run(["/usr/bin/hdiutil", "info", "-plist"])
    if rc == 0:
        try:
            pl = plistlib.loads(out)
            for img in pl.get("images", []) or []:
                path = img.get("image-path")
                if path:
                    info["mounted_images"].append(path)
        except Exception:
            pass
    other = []
    for m in mounts:
        point = m["point"]
        if point == "/" or point == "/dev" or under(point, "/System/Volumes"):
            continue
        entry = {"point": point, "options": m["options"]}
        entry.update(disk_usage(point))
        other.append(entry)
    info["other_mounts"] = other
    return info


# ---------------------------------------------------------------------------
# Processes
# ---------------------------------------------------------------------------
def list_processes():
    """Return [(pid, executable_path_or_name)]."""
    procs = []
    if IS_WIN:
        rc, out = _run(["tasklist", "/FO", "CSV", "/NH"], timeout=10)
        if rc != 0:
            return procs
        import csv
        import io
        for row in csv.reader(io.StringIO(out.decode("utf-8", "replace"))):
            if len(row) >= 2:
                try:
                    procs.append((int(row[1]), row[0]))
                except ValueError:
                    pass
        return procs
    rc, out = _run(["/bin/ps", "-axo", "pid=,comm="])
    if rc != 0:
        return procs
    for line in out.decode("utf-8", "replace").splitlines():
        line = line.strip()
        if not line:
            continue
        parts = line.split(None, 1)
        if len(parts) != 2:
            continue
        try:
            procs.append((int(parts[0]), parts[1].strip()))
        except ValueError:
            continue
    return procs


def which(name):
    return shutil.which(name)
