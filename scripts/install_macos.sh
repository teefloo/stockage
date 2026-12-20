#!/usr/bin/env bash
# Install or update Stockage on macOS from the latest GitHub release.
# Usage:
#   curl -fsSL https://raw.githubusercontent.com/teefloo/stockage/main/scripts/install_macos.sh | bash
# Optional environment variables (for testing or custom installs):
#   STOCKAGE_APP_DIR   target folder (default: /Applications, or ~/Applications if not writable)
#   STOCKAGE_NO_OPEN=1 do not launch the app at the end
set -euo pipefail

REPO="teefloo/stockage"
DMG_URL="https://github.com/${REPO}/releases/latest/download/Stockage-macOS.dmg"

if [ "$(uname -s)" != "Darwin" ]; then
  echo "Ce script ne fonctionne que sur macOS." >&2
  exit 1
fi

if [ -n "${STOCKAGE_APP_DIR:-}" ]; then
  APP_DIR="$STOCKAGE_APP_DIR"
elif [ -d /Applications ] && [ -w /Applications ]; then
  APP_DIR="/Applications"
else
  APP_DIR="${HOME}/Applications"
  mkdir -p "$APP_DIR"
  echo "==> Le dossier /Applications n'est pas modifiable : installation dans ${APP_DIR} (sans mot de passe)."
fi
if [ ! -d "$APP_DIR" ] || [ ! -w "$APP_DIR" ]; then
  echo "Impossible d'écrire dans ${APP_DIR}. Vérifiez les droits de ce dossier, puis relancez la commande." >&2
  exit 1
fi
TARGET="${APP_DIR}/Stockage.app"

TMP_DIR="$(mktemp -d)"
MOUNT_POINT="${TMP_DIR}/dmg"
DMG_PATH="${TMP_DIR}/Stockage.dmg"
MOUNTED=0

detach_dmg() {
  if [ "$MOUNTED" = "1" ]; then
    hdiutil detach "$MOUNT_POINT" -quiet >/dev/null 2>&1 || true
    MOUNTED=0
  fi
}

cleanup() {
  detach_dmg
  rm -rf "$TMP_DIR"
}
trap cleanup EXIT

echo "==> Téléchargement de Stockage..."
if ! curl -fsSL "$DMG_URL" -o "$DMG_PATH" 2>/dev/null; then
  # Repli : chercher l'image macOS de la dernière release via l'API GitHub.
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

if pgrep -f "${TARGET}/Contents/MacOS/Stockage" >/dev/null 2>&1; then
  echo "==> Fermeture de Stockage..."
  pkill -f "${TARGET}/Contents/MacOS/Stockage" >/dev/null 2>&1 || true
  sleep 1
fi

echo "==> Installation dans ${APP_DIR}..."
if [ -e "$TARGET" ] && ! rm -rf "$TARGET" 2>/dev/null; then
  cat >&2 <<EOF
macOS a refusé de remplacer ${TARGET}.
Cause la plus fréquente : l'autorisation « Gestion des applications ».
Cliquez sur « Autoriser » dans la notification, ou ouvrez :
  Réglages Système > Confidentialité et sécurité > Gestion des applications
Activez votre application de terminal (Terminal, iTerm, etc.), quittez-la puis rouvrez-la, et relancez cette commande.
Autre solution : supprimez Stockage.app dans le Finder, puis relancez cette commande.
EOF
  exit 1
fi
if ! ditto "$MOUNT_POINT/Stockage.app" "$TARGET" 2>/dev/null; then
  echo "La copie de Stockage.app vers ${APP_DIR} a échoué. Vérifiez l'espace disque et les droits, puis relancez la commande." >&2
  exit 1
fi
# curl ne pose pas d'attribut de quarantaine ; on le retire s'il existe.
xattr -dr com.apple.quarantine "$TARGET" >/dev/null 2>&1 || true

echo "==> Nettoyage..."
detach_dmg

echo "Stockage est installé dans ${TARGET}."
if [ "${STOCKAGE_NO_OPEN:-0}" != "1" ]; then
  open "$TARGET"
  echo "Stockage démarre. Le navigateur par défaut va s'ouvrir."
fi
