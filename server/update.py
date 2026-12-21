"""Manual update check against the public GitHub release page.

This is the only outbound request in Stockage and it runs only when the user
clicks "Vérifier les mises à jour". Nothing about the user or the machine is
sent: a plain GET asks GitHub for the latest published release.
"""
import json
import re
import time
import urllib.request

from common import OS_NAME, app_version

REPO = "teefloo/stockage"
API_URL = "https://api.github.com/repos/%s/releases/latest" % REPO
RELEASES_URL = "https://github.com/%s/releases/latest" % REPO
MAC_COMMAND = "curl -fsSL https://raw.githubusercontent.com/teefloo/stockage/main/scripts/install_macos.sh | bash"
CACHE_SECONDS = 600

_cache = {"ts": 0.0, "data": None}


def parse_version(text):
    """'v1.2.3' -> (1, 2, 3). Missing parts count as 0. Returns None if invalid."""
    m = re.match(r"^\s*v?(\d+(?:\.\d+)*)", str(text or ""))
    if not m:
        return None
    parts = [int(x) for x in m.group(1).split(".")]
    while len(parts) < 3:
        parts.append(0)
    return tuple(parts[:4])


def build_payload(raw, current=None):
    """Turn the GitHub release JSON into the small object used by the interface."""
    current = current or app_version()
    latest = str(raw.get("tag_name") or raw.get("name") or "").strip().lstrip("vV")
    if parse_version(latest) is None:
        raise ValueError("Version de release illisible.")
    assets = {}
    for a in raw.get("assets") or []:
        name = str(a.get("name") or "")
        url = str(a.get("browser_download_url") or "")
        if name and url:
            assets[name] = url
    if OS_NAME == "macos":
        stable = assets.get("Stockage-macOS.dmg")
        versioned = assets.get("Stockage-%s-macOS.dmg" % latest)
        download = stable or versioned or next((u for n, u in assets.items() if n.endswith("-macOS.dmg")), None)
    elif OS_NAME == "windows":
        stable = assets.get("Stockage-Windows.exe")
        versioned = assets.get("Stockage-Setup-%s.exe" % latest)
        download = stable or versioned or next((u for n, u in sorted(assets.items()) if n.lower().endswith(".exe")), None)
    else:
        download = None
    notes = str(raw.get("body") or "").strip()
    return {
        "current": current,
        "latest": latest,
        "has_update": parse_version(latest) > parse_version(current),
        "url": str(raw.get("html_url") or RELEASES_URL),
        "download_url": download,
        "published_at": raw.get("published_at"),
        "notes": notes[:1600],
        "platform": OS_NAME,
        "install_command": MAC_COMMAND if OS_NAME == "macos" else None,
        "checked_at": time.time(),
    }


def _fetch(url, timeout=7):
    req = urllib.request.Request(url, headers={
        "Accept": "application/vnd.github+json",
        "User-Agent": "Stockage/%s" % app_version(),
    })
    with urllib.request.urlopen(req, timeout=timeout) as res:
        data = res.read(512 * 1024)
    return json.loads(data.decode("utf-8"))


def check(force=False, fetcher=None):
    """Return the update information. Raises RuntimeError when GitHub is unreachable."""
    now = time.time()
    if not force and _cache["data"] and now - _cache["ts"] < CACHE_SECONDS:
        return _cache["data"]
    fetch = fetcher or _fetch
    try:
        raw = fetch(API_URL)
    except Exception:
        raise RuntimeError("Impossible de joindre GitHub. Vérifiez votre connexion Internet, puis réessayez.")
    if not isinstance(raw, dict):
        raise RuntimeError("Réponse de GitHub inattendue.")
    try:
        payload = build_payload(raw)
    except ValueError:
        raise RuntimeError("La dernière version publiée n'a pas pu être lue.")
    _cache["ts"] = now
    _cache["data"] = payload
    return payload
