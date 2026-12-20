# Build the Windows installer (Stockage-Setup-1.0.0.exe).
# Requirements on the build machine: Node.js, Python 3.9+ (64-bit), PyInstaller, Inno Setup 6 (iscc).
# Usage: powershell -ExecutionPolicy Bypass -File scripts\build_windows.ps1
$ErrorActionPreference = "Stop"
Set-Location (Split-Path $PSScriptRoot -Parent)

Write-Host "==> 1/3 Building the web interface"
npm run build

Write-Host "==> 2/3 Building the executable with PyInstaller"
python -m pip install --quiet --upgrade pyinstaller
if (Test-Path build) { Remove-Item -Recurse -Force build }
if (Test-Path release\Stockage) { Remove-Item -Recurse -Force release\Stockage }
python -m PyInstaller --noconfirm --clean --distpath release --workpath build packaging\Stockage.spec

Write-Host "==> 3/3 Building the installer with Inno Setup"
$iscc = "${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe"
if (-not (Test-Path $iscc)) { $iscc = "${env:ProgramFiles}\Inno Setup 6\ISCC.exe" }
if (-not (Test-Path $iscc)) { throw "Inno Setup 6 (ISCC.exe) is not installed." }
& $iscc packaging\Stockage.iss
Write-Host "Done: release\Stockage-Setup-1.0.0.exe"
