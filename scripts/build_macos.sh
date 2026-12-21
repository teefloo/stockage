#!/usr/bin/env bash
# Build the macOS application (universal2: Intel + Apple Silicon) and a DMG.
# Usage: bash scripts/build_macos.sh
# Signing: a "Developer ID Application" certificate is detected automatically
# (or set STOCKAGE_SIGN_IDENTITY). Without one, the app is signed ad hoc.
# Notarization: set STOCKAGE_NOTARY_PROFILE to a notarytool keychain profile
# (xcrun notarytool store-credentials <profile>).
set -euo pipefail
cd "$(dirname "$0")/.."

VERSION="$(sed -n 's/^[[:space:]]*"version": *"\([^"]*\)".*/\1/p' package.json | head -n 1)"
if [ -z "$VERSION" ]; then
  echo "Version introuvable dans package.json" >&2
  exit 1
fi

echo "==> 1/4 Building the web interface"
npm run build

echo "==> 2/4 Preparing PyInstaller (build venv)"
if [ ! -x .build-venv/bin/pyinstaller ]; then
  python3 -m venv .build-venv
  .build-venv/bin/pip install -q --upgrade pip pyinstaller
fi

echo "==> 3/4 Building Stockage.app (universal2)"
rm -rf build release/Stockage.app
STOCKAGE_ARCH="${STOCKAGE_ARCH:-universal2}" STOCKAGE_VERSION="$VERSION" .build-venv/bin/pyinstaller --noconfirm --clean \
  --distpath release --workpath build packaging/Stockage.spec

echo "==> 4/4 Signing, notarizing (if configured) and creating the DMG"
SIGN_IDENTITY="${STOCKAGE_SIGN_IDENTITY:-}"
if [ -z "$SIGN_IDENTITY" ]; then
  SIGN_IDENTITY="$(security find-identity -v -p codesigning 2>/dev/null \
    | sed -n 's/.*"\(Developer ID Application: .*\)"/\1/p' | head -n 1 || true)"
fi

if [ -n "$SIGN_IDENTITY" ]; then
  echo "    Signing with: $SIGN_IDENTITY"
  codesign --force --deep --options runtime --timestamp --sign "$SIGN_IDENTITY" release/Stockage.app
else
  echo "    No Developer ID certificate found: using ad hoc signature."
  echo "    Gatekeeper will show \"Not Opened\" on first launch (see the text file in the DMG)."
  codesign --force --deep --sign - release/Stockage.app
fi
lipo -archs release/Stockage.app/Contents/MacOS/Stockage
codesign --verify --deep --strict release/Stockage.app

if [ -n "$SIGN_IDENTITY" ] && [ -n "${STOCKAGE_NOTARY_PROFILE:-}" ]; then
  echo "    Notarizing with keychain profile: $STOCKAGE_NOTARY_PROFILE"
  rm -f release/Stockage-notarize.zip
  ditto -c -k --keepParent release/Stockage.app release/Stockage-notarize.zip
  xcrun notarytool submit release/Stockage-notarize.zip \
    --keychain-profile "$STOCKAGE_NOTARY_PROFILE" --wait
  rm -f release/Stockage-notarize.zip
  xcrun stapler staple release/Stockage.app
elif [ -n "$SIGN_IDENTITY" ]; then
  echo "    Notarization skipped (set STOCKAGE_NOTARY_PROFILE to enable it)."
else
  echo "    Notarization skipped (requires a Developer ID certificate)."
fi

if [ ! -x .build-venv/bin/dmgbuild ]; then
  echo "    Installing dmgbuild (DMG window layout)"
  .build-venv/bin/pip install -q dmgbuild
fi

# Le nom du fichier dans l'image disque est le nom de base du fichier source.
rm -rf release/dmg && mkdir -p release/dmg
cp packaging/LISEZ-MOI-macOS.txt "release/dmg/LISEZ-MOI - Ouvrir Stockage.txt"
DMG_PATH="release/Stockage-${VERSION}-macOS.dmg"
rm -f "$DMG_PATH"
.build-venv/bin/dmgbuild -s packaging/dmg_settings.py \
  -D "root=$(pwd)" \
  -D "app=$(pwd)/release/Stockage.app" \
  -D "readme=$(pwd)/release/dmg/LISEZ-MOI - Ouvrir Stockage.txt" \
  "Stockage" "$DMG_PATH"
rm -rf release/dmg
if [ -n "$SIGN_IDENTITY" ]; then
  codesign --force --timestamp --sign "$SIGN_IDENTITY" "$DMG_PATH"
fi
cp -f "$DMG_PATH" release/Stockage-macOS.dmg
echo "Done: release/Stockage.app, ${DMG_PATH} and release/Stockage-macOS.dmg"
ls -lh "$DMG_PATH" release/Stockage-macOS.dmg
