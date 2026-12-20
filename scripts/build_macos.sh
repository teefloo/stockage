#!/usr/bin/env bash
# Build the macOS application (universal2: Intel + Apple Silicon) and a DMG.
# Usage: bash scripts/build_macos.sh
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

echo "==> 4/4 Signing (ad hoc) and creating the DMG"
codesign --force --deep --sign - release/Stockage.app
lipo -archs release/Stockage.app/Contents/MacOS/Stockage
rm -rf release/dmg && mkdir -p release/dmg
cp -R release/Stockage.app release/dmg/
ln -s /Applications release/dmg/Applications
rm -f release/Stockage-1.0.0-macOS.dmg
hdiutil create -volname "Stockage" -srcfolder release/dmg -ov -format UDZO \
  release/Stockage-1.0.0-macOS.dmg >/dev/null
rm -rf release/dmg
echo "Done: release/Stockage.app and release/Stockage-1.0.0-macOS.dmg"
ls -lh release/Stockage-1.0.0-macOS.dmg
