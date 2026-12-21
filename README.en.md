<p align="center">
  <img src="docs/assets/banner.svg" alt="Stockage — understand what fills your disk, clean up safely" width="100%">
</p>

<p align="center">
  <a href="https://github.com/teefloo/stockage/releases/latest"><img src="https://img.shields.io/github/v/release/teefloo/stockage?color=2347d9&label=release" alt="Latest release"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-18794e" alt="MIT license"></a>
  <img src="https://img.shields.io/badge/platforms-macOS%20%7C%20Windows-2347d9" alt="Platforms: macOS and Windows">
  <a href="https://github.com/teefloo/stockage/actions/workflows/build-windows.yml"><img src="https://github.com/teefloo/stockage/actions/workflows/build-windows.yml/badge.svg" alt="Windows build"></a>
  <img src="https://img.shields.io/badge/data-100%25%20local%20%26%20offline-a65f00" alt="100% local and offline">
  <img src="https://img.shields.io/badge/Python-3.9%2B-3776AB?logo=python&logoColor=white" alt="Python 3.9+">
  <img src="https://img.shields.io/badge/Vite-8-646CFF?logo=vite&logoColor=white" alt="Vite 8">
</p>

<p align="center">
  <a href="README.md">Lire en français</a> · <a href="https://teefloo.github.io/stockage/">Project page</a>
</p>

**Stockage** is a **100% local, offline** desktop app that shows what really fills your disk and helps you clean up safely. It sorts every item into 5 colour levels, explains each recommendation in one sentence, and never deletes anything without your explicit confirmation.

No account. No external server. No command line required. The backend uses Python (standard library only) and the interface uses Vite (plain JavaScript, no framework), packaged as a native app for macOS and Windows.

## Download

| System | Direct download | File name |
|---|---|---|
| macOS (Apple Silicon + Intel) | **[Download Stockage for macOS](https://github.com/teefloo/stockage/releases/latest/download/Stockage-macOS.dmg)** | `Stockage-macOS.dmg` |
| Windows 64-bit | **[Download Stockage for Windows](https://github.com/teefloo/stockage/releases/latest/download/Stockage-Windows.exe)** | `Stockage-Windows.exe` |

These links always point to the latest version. Versioned files and release notes are on the [Releases](../../releases/latest) page.

## Highlights

- **One-click full audit**: apps, caches, temporary files, large files, duplicates, downloads, leftovers, backups, development projects, startup items, large folders, volumes and snapshots.
- **Permissions asked once (macOS)**: the welcome screen triggers every macOS permission dialog in a row (Desktop, Documents, Downloads, external volumes, Finder/Trash), shows the Full Disk Access state, then starts the scan.
- **5 colour levels**: Recommended, Potentially useless, Needs review, Keep, Unknown. Every item shows why it is classified that way, what happens if you delete it, and how it can be regenerated.
- **Explorer**: folder tree, instant search, filters (level, category, size, age), sorting, treemap and consequence preview.
- **Duplicates**: content-based detection (size → partial hash → full SHA-256).
- **Basket and journal**: signed simulation of recoverable space, 2-second hold-to-confirm, move to Trash, restore and purge from the journal.
- **Applications**: size, related data and caches, last used date, native Windows uninstaller and full macOS uninstall.
- **Manual update check**: one button in the sidebar; it is the only outbound request and runs only when you click it.
- **Safe by default**: read-only audit, no automatic deletion, double barrier (fixed deny list + allowed roots), re-check right before every operation.
- **Light and fast**: 8.2 MB macOS installer, 19 MB app, starts in under a second.

## Preview

<p align="center">
  <img src="docs/screenshots/dashboard.png" alt="Dashboard: used space, 5 cleanup levels and category breakdown" width="100%">
</p>

<p align="center"><em>Dashboard — what fills the disk and what you can reclaim.</em></p>

<p align="center">
  <img src="docs/screenshots/explorer.png" alt="Explorer: folder tree, level filters and details panel" width="100%">
</p>

<p align="center"><em>Explorer — search, level filters and classification details.</em></p>

## Installation

### macOS (Apple Silicon + Intel)

**Option 1 — Terminal, one command (no Settings step for a first install)**

Open **Terminal** (Applications → Utilities → Terminal), paste this line and press Enter:

```sh
curl -fsSL https://raw.githubusercontent.com/teefloo/stockage/main/scripts/install_macos.sh | bash
```

The script downloads the latest version, installs Stockage in Applications (or `~/Applications` if Applications is not writable), removes the macOS quarantine flag and opens the app. Its content is readable in [scripts/install_macos.sh](scripts/install_macos.sh). On macOS 26.4 and later, Terminal may ask for confirmation when pasting: click **Paste Anyway**. When updating, macOS may ask you to allow your terminal app in **Privacy & Security → App Management**, then quit and reopen it; the script explains what to do if the replacement is refused.

**Option 2 — with the mouse (the Settings step is required)**

The app is not notarized by Apple (no Developer ID certificate). On macOS 15 and later, right-click → Open is no longer enough: on first launch macOS shows "Stockage.app is not opened" with "Done" and "Move to Trash". Then:

1. Download `Stockage-macOS.dmg`, open the image and drag **Stockage.app** to **Applications**.
2. Open **Stockage** from Applications: the "not opened" dialog appears.
3. Click **Done**. Do not move the app to the Trash.
4. Open **System Settings → Privacy & Security** and scroll to **Security**.
5. Click **Open Anyway** next to Stockage.
6. In the next dialog, click **Open Anyway** again (the button may be called **Open** depending on the macOS version).
7. Confirm with Touch ID or your Mac password, then click **OK**.

Removing this step for browser downloads requires an app signed with a paid Apple Developer account (99 $/year) and notarized by Apple. Without that account, the Terminal command in option 1 is the simplest way to install Stockage without opening Settings. The file `LISEZ-MOI - Ouvrir Stockage.txt` inside the disk image reminds you of these steps.

On first launch, Stockage shows a two-step welcome screen: it asks for every macOS permission in a row (Desktop, Documents, Downloads, external volumes, Trash via Finder), displays the Full Disk Access state, and starts the scan once you have answered. You can skip this step and come back later with **Gérer les accès** (Manage access).

### Windows (64-bit)

1. Download `Stockage-Windows.exe` (per-user installer, no administrator rights).
2. Run the installer.
3. If Windows shows "Windows protected your PC": click **More info**, then **Run anyway**. The installer is not digitally signed.
4. At the end, **Stockage** starts and opens your default browser.

> The interface is served by a small local server bound to `127.0.0.1` only. No data leaves the machine.

## Usage

- **Dashboard**: what fills the disk, the recovery gauge, the 5 cleanup levels, explained recommendations, controlled actions.
- **Explorer**: folder tree, instant search, filters (level, category, size, age), sorting, treemap, consequence preview.
- **Applications**: size, related data and caches, last used date, native uninstaller (Windows) or full macOS uninstall.
- **Duplicates**: content-based detection (size → partial hash → full SHA-256).
- **Basket**: simulation (estimated recoverable space, risks, blockers, no double counting), 2-second hold-to-confirm, move to Trash.
- **Journal**: history, restore from Trash, permanent deletion (double confirmation).
- **File access (macOS)**: the "Gérer les accès" button on the dashboard reopens the permission checklist at any time: request everything again, open the right System Settings pane for denied items or Full Disk Access, check again, or restart Stockage after changing Full Disk Access.
- **Updates**: the "Vérifier les mises à jour" link at the bottom of the sidebar checks the latest public GitHub release. If a newer version exists, it offers the Terminal command (macOS) or the installer download, plus the release notes.
- **Quit the app** button in the sidebar (packaged version): stops the local server and frees the port.

## Mac permissions and Full Disk Access

macOS protects some folders: each app must be allowed separately, and the system shows one dialog per folder. To avoid dialogs appearing at random during the scan, Stockage asks for everything at the start, in this order:

1. **Desktop**, **Documents**, **Downloads**: reading one entry triggers the macOS dialog.
2. **External volumes**: only if a USB drive or external disk is plugged in.
3. **Trash (Finder)**: the Automation dialog asks permission to control Finder.
4. **Full Disk Access**: cannot be requested by an app. Stockage only checks its state without showing any dialog. If needed, a button opens the right System Settings pane; enable Stockage there, click "Vérifier" (Check), then "Redémarrer Stockage" (Restart Stockage) in the packaged app.

You can skip this step. Stockage never bypasses a refusal: refused locations are counted and shown on the dashboard.

## The 5 classification levels

| Level | Meaning | Rule |
|---|---|---|
| **Green — Recommended cleanup** | Low-risk to delete | technical ranks S/A |
| **Blue — Potentially useless** | Likely dispensable, regenerable or reinstallable | rank B |
| **Orange — Needs review** | Requires your decision | rank C |
| **Red — Keep** | Important or risky to delete (locked or protected) | ranks D/F |
| **Grey — Unknown** | Not enough information to recommend | rank ? |

Every item shows a one-sentence explanation ("why this level"), what happens if it is deleted, how it can be regenerated and a confidence level. Technical ranks stay visible as optional detail. Sizes shown as "recoverable" are **estimates**, never certainties.

## Security and privacy

- **Read-only audit**: the scan modifies and deletes nothing. No automatic deletion.
- **No data sent**: server bound to `127.0.0.1` only, no telemetry, external origins refused, POST requests protected by a session token. The only outbound request is the manual update check you start yourself: a plain GET to the public latest GitHub release; nothing about you or your Mac is sent.
- **System protections**: double barrier — fixed deny list (`DENY_PREFIXES`, not editable from the UI) + allowed roots (`ALLOWED_ROOTS`) — checked when adding to the basket **and** right before every operation. Revealing a location is also checked against the resolved real path.
- **Permissions**: locations refused by the system (TCC on macOS, or denied folder access) are recorded and displayed, never bypassed; unreadable files are reported.
- **Symlinks never followed**; hard links counted once; Windows junctions ignored; sparse files counted in real blocks.
- **Re-check before deletion**: path, type, real size (drift reported), running processes, dirty Git project, mounted disk image, protected descendant, recent temporary file.
- **Signed simulation**: token tied to the exact basket state, valid for 15 minutes, single use.
- **Trash**:
  - macOS: native Trash (`/usr/bin/trash`).
  - Windows: reversible app Trash in `%LOCALAPPDATA%\Stockage\trash`, restorable and purgeable from the Journal (not the Explorer Recycle Bin).
- **Uninstall**: official native uninstaller on Windows (`UninstallString` / `QuietUninstallString` from the registry, validated), full uninstall on macOS.
- **No double counting**: a selected folder covers its descendants.

## Measured performance (MacBook Air Apple Silicon, macOS)

| Measurement | Before | After |
|---|---|---|
| Full disk scan (2.2 M entries, ~155 GB) | 97.1 s | **95.1 s** (v1.0.0) |
| `/Applications` scan (272,604 entries) | 59.5 s | **29.4 s** (this version) |
| Max resident memory during the scan | 306 MB | 311 MB |
| Packaged app startup (server ready) | — | **< 0.5 s** |
| Opening the dashboard (warm cache) | — | **0.02 s** |
| macOS installer size | — | **8.2 MB** (app 19 MB) |

The `/Applications` figure compares the same folder tree before and after this round's optimisations: batched app metadata (`mdls` in batches of 250 — 95 apps in 0.7 s instead of ~35 s) and project markers detected during collection. The full disk scan was not re-measured cleanly after these changes (macOS permission dialogs disturbed the measurement).

## Known limits

- **Windows**: the installer is built and tested automatically by GitHub Actions (packaged app starts and stops), but the complete flow (scan, native uninstall, app Trash, logical sizes, Inno Setup installer) still has to be validated on a real Windows machine. On Windows, `st_size` may differ from real disk usage for compressed or sparse files.
- **macOS Intel**: the app is universal (`x86_64` + `arm64`) and the `x86_64` slice starts under Rosetta 2; it has not been tested on a real Intel Mac.
- **Signing**: macOS app signed ad hoc (not notarized), Windows installer unsigned → Gatekeeper / SmartScreen warning on first launch. On macOS 15 and later, a browser download must go through **Privacy & Security → Open Anyway**; the Terminal install command avoids this step. Removing the Settings step for all users requires a paid Apple Developer account (99 $/year) and notarization.
- **macOS permissions**: real system dialogs and the automatic restart after enabling Full Disk Access could not be tested automatically from the development environment. The logic is covered by tests on temporary folders; the production flow must be checked in the installed app.
- **Update check**: needs Internet; offline, the app shows a clear message and keeps working.
- APFS clones and NTFS deduplication are not detected.
- `~/.Trash` contents, Mail/Messages and TCC-protected areas are not indexed unless Full Disk Access is granted.
- On Windows, the app Trash keeps files (restorable) until an explicit purge from the Journal.
- Items moved to the Trash still use disk space until permanently deleted.
- Sizes change between the scan and the cleanup: drift is reported and the item can be blocked.

## Tests and development

```sh
# Interface
npm install
npm run build

# Local server (data in data/)
python3 server/server.py            # http://127.0.0.1:8765

# Automated tests (104 tests; the server must be running for the API part)
STORAGE_AUDIT_DATA="$PWD/data" STORAGE_AUDIT_PORT=8765 STORAGE_AUDIT_NO_BROWSER=1 python3 server/server.py &
python3 server/selftest.py
```

The self-test covers: rules, scope and 5 levels; real index consistency; flags (sparse, hard links, refused access); navigation performance; API and protections; macOS access states (granted / missing / denied folder, external volumes, Full Disk Access probe); update check with simulated GitHub responses; **destructive pipeline on temporary files** (Trash → restore → purge); double-counting prevention; targeted scan (hard links counted once, symlinks not followed); pause/resume/cancel.

### Building the installers

```sh
# macOS: universal .app + .dmg  → release/Stockage.app, release/Stockage-<version>-macOS.dmg,
#        release/Stockage-macOS.dmg (stable name used by direct download links)
bash scripts/build_macos.sh

# macOS: build the DMG and publish the GitHub release (gh auth login required)
bash scripts/publish_macos.sh

# Windows (on a Windows machine with Node, Python and Inno Setup 6)
# → release\Stockage-Setup-1.0.0.exe
powershell -ExecutionPolicy Bypass -File scripts\build_windows.ps1
```

`packaging/Stockage.spec` (PyInstaller) bundles `dist/` (compiled interface); when packaged, data is stored in `~/Library/Application Support/Stockage` (macOS) or `%LOCALAPPDATA%\Stockage` (Windows). The Windows workflow attaches `Stockage-Windows.exe` to the release. Stable file names serve the direct download links in the README and the `install_macos.sh` script. The release checklist is in [CONTRIBUTING.md](CONTRIBUTING.md#publier-une-version).

### Frontend development

`npm run dev` (Vite on `127.0.0.1:5173`, `/api` proxy to `127.0.0.1:8765`). Useful variables: `STORAGE_AUDIT_PORT`, `STORAGE_AUDIT_DATA`, `STORAGE_AUDIT_SCAN_ROOT` (test root), `STORAGE_AUDIT_OPEN=1` (open the browser), `STORAGE_AUDIT_NO_BROWSER=1` (do not open it when packaged).

## Structure

```
launcher.py              entry point of the packaged app
packaging/               Stockage.spec (PyInstaller), Stockage.iss (Inno Setup), icons
scripts/                 build_macos.sh, publish_macos.sh, install_macos.sh, build_windows.ps1
server/
  server.py              local HTTP server (127.0.0.1), JSON API, static frontend
  scanner.py             file system scan, resumable units, pause/resume
  rules.py               classification rules (macOS + Windows) and context resolution
  platforms.py           OS primitives: trash, reveal, disks, processes
  apps.py                app and startup item discovery (macOS + Windows)
  access.py              macOS permissions checklist and grouped request
  update.py              manual update check against the public GitHub release
  enrich.py              Git projects, dependencies, apps, actions
  duplicates.py          content-based duplicate detection
  ops.py                 basket, signed simulation, execution, Trash, journal, uninstall
  dashboard.py           read queries (5 levels, tree, search, treemap, apps)
  common.py              cross-platform constants, levels, scope, deny list
  db.py                  SQLite schema and access
  selftest.py            automated tests
src/                     interface (main.js, views, styles, utilities, embedded fonts)
docs/                    banner, social image, screenshots, GitHub Pages site, Windows test guide
.github/                 Windows workflow, issue templates, Dependabot
data/                    local index (ignored by Git)
```

## License

Released under the [MIT](LICENSE) license © 2026 Esteban Deloge.
