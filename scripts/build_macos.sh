#!/usr/bin/env bash
# Build the macOS application (universal2: Intel + Apple Silicon) and a DMG.
# Usage: bash scripts/build_macos.sh
# Signing: a "Developer ID Application" certificate is detected automatically
# (or set STOCKAGE_SIGN_IDENTITY). Without one, the app is signed ad hoc.
# Notarization: set STOCKAGE_NOTARY_PROFILE to a notarytool keychain profile
# (xcrun notarytool store-credentials <profile>).
set -euo pipefail
cd "$(dirname "$0")/.."

echo "==> 1/4 Building the web interface"
npm run build

echo "==> 2/4 Preparing PyInstaller (build venv)"
if [ ! -x .build-venv/bin/pyinstaller ]; then
  python3 -m venv .build-venv
  .build-venv/bin/pip install -q --upgrade pip pyinstaller
fi

echo "==> 3/4 Building Stockage.app (universal2)"
rm -rf build release/Stockage.app
STOCKAGE_ARCH="${STOCKAGE_ARCH:-universal2}" .build-venv/bin/pyinstaller --noconfirm --clean \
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

rm -rf release/dmg && mkdir -p release/dmg
cp -R release/Stockage.app release/dmg/
ln -s /Applications release/dmg/Applications
cat > "release/dmg/LISEZ-MOI - Ouvrir Stockage.txt" <<'EOF'
STOCKAGE — PREMIER LANCEMENT SUR macOS
======================================

Stockage n'est pas notarié par Apple (pas de certificat Apple Developer
payant). Au premier lancement, macOS peut afficher :
  « Stockage.app ne s'ouvre pas »
  (en anglais : « Stockage.app Not Opened »)
avec les boutons « Terminé » et « Placer dans la corbeille ».

Ne cliquez pas sur « Placer dans la corbeille ». Faites ceci :

1. Cliquez sur « Terminé » (Done).
2. Ouvrez Réglages Système > Confidentialité et sécurité.
3. Descendez jusqu'à la section Sécurité.
4. Cliquez sur « Ouvrir quand même » (Open Anyway) à côté de Stockage.
5. Confirmez avec Touch ID ou le mot de passe du Mac.
6. Dans la boîte de dialogue qui s'affiche, cliquez sur « Ouvrir ».

Le bouton « Ouvrir quand même » reste disponible environ une heure après
la tentative d'ouverture. S'il n'apparaît pas, double-cliquez à nouveau
sur Stockage, puis retournez dans Réglages Système.

Autre solution, dans le Terminal :
  xattr -dr com.apple.quarantine /Applications/Stockage.app

Ensuite, Stockage s'ouvre normalement par double-clic.
Plus d'informations : https://github.com/teefloo/stockage#installation
EOF

rm -f release/Stockage-1.0.0-macOS.dmg
hdiutil create -volname "Stockage" -srcfolder release/dmg -ov -format UDZO \
  release/Stockage-1.0.0-macOS.dmg >/dev/null
if [ -n "$SIGN_IDENTITY" ]; then
  codesign --force --timestamp --sign "$SIGN_IDENTITY" release/Stockage-1.0.0-macOS.dmg
fi
rm -rf release/dmg
echo "Done: release/Stockage.app and release/Stockage-1.0.0-macOS.dmg"
ls -lh release/Stockage-1.0.0-macOS.dmg
