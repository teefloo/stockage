#!/usr/bin/env bash
# Install or update Stockage on macOS from the latest GitHub release.
# Usage:
#   curl -fsSL https://raw.githubusercontent.com/teefloo/stockage/main/scripts/install_macos.sh | bash
# Optional environment variables (for testing or custom installs):
#   STOCKAGE_APP_DIR   target folder (default: /Applications)
#   STOCKAGE_NO_OPEN=1 do not launch the app at the end
set -euo pipefail

REPO="teefloo/stockage"
APP_DIR="${STOCKAGE_APP_DIR:-/Applications}"
DMG_URL="https://github.com/${REPO}/releases/latest/download/Stockage-macOS.dmg"

if [ "$(uname -s)" != "Darwin" ]; then
  echo "Ce script ne fonctionne que sur macOS." >&2
  exit 1
fi

TMP_DIR="$(mktemp -d)"
MOUNT_POINT="${TMP_DIR}/dmg"
DMG_PATH="${TMP_DIR}/Stockage.dmg"
MOUNTED=0

cleanup() {
  if [ "$MOUNTED" = "1" ]; then
    hdiutil detach "$MOUNT_POINT" -quiet >/dev/null 2>&1 || true
  fi
  rm -rf "$TMP_DIR"
}
trap cleanup EXIT

echo "==> Téléchargement de Stockage..."
if ! curl -fsSL "$DMG_URL" -o "$DMG_PATH"; then
  # Fallback: find the macOS DMG asset of the latest release through the GitHub API.
  API_URL="$(curl -fsSL "https://api.github.com/repos/${REPO}/releases/latest" \
    | grep -o '"browser_download_url": *"[^"]*-macOS\.dmg"' \
    | head -n 1 | sed 's/.*"\(https[^"]*\)"/\1/' || true)"
  if [ -z "$API_URL" ]; then
    echo "Téléchargement impossible. Vérifiez la connexion ou téléchargez l'image manuellement : https://github.com/${REPO}/releases/latest" >&2
    exit 1
  fi
  curl -fsSL "$API_URL" -o "$DMG_PATH"
fi

echo "==> Ouverture de l'image disque..."
mkdir -p "$MOUNT_POINT"
hdiutil attach "$DMG_PATH" -nobrowse -readonly -quiet -mountpoint "$MOUNT_POINT"
MOUNTED=1

if [ ! -d "$MOUNT_POINT/Stockage.app" ]; then
  echo "Stockage.app est introuvable dans l'image disque." >&2
  exit 1
fi

if [ ! -d "$APP_DIR" ] || [ ! -w "$APP_DIR" ]; then
  echo "Impossible d'écrire dans ${APP_DIR}. Copiez Stockage.app dans Applications à la main." >&2
  exit 1
fi

if pgrep -f "Stockage.app/Contents/MacOS/Stockage" >/dev/null 2>&1; then
  echo "==> Fermeture de Stockage..."
  pkill -f "Stockage.app/Contents/MacOS/Stockage" >/dev/null 2>&1 || true
  sleep 1
fi

TARGET="${APP_DIR}/Stockage.app"
echo "==> Installation dans ${APP_DIR}..."
rm -rf "$TARGET"
ditto "$MOUNT_POINT/Stockage.app" "$TARGET"
xattr -dr com.apple.quarantine "$TARGET" >/dev/null 2>&1 || true

echo "==> Nettoyage..."
hdiutil detach "$MOUNT_POINT" -quiet >/dev/null 2>&1 || true
MOUNTED=0

echo "Stockage est installé dans ${TARGET}."
if [ "${STOCKAGE_NO_OPEN:-0}" != "1" ]; then
  open "$TARGET"
  echo "Stockage démarre. Le navigateur par défaut va s'ouvrir."
fi
