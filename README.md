# Momentfix Media Organizer

> **Version:** Pipeline v2.4  
> **Product:** Desktop media asset organizer for multi-cam SD card workflows  
> **Stack:** Python 3.11+ · CustomTkinter · ffprobe · PyInstaller
<img width="196" height="117" alt="momentfixmediaorganizer0" src="https://github.com/user-attachments/assets/e056ebd8-265f-465a-9e6f-2e7805494dd9" />

---

## Overview

**Momentfix Media Organizer** is a production-oriented GUI utility that ingests footage and photos from SD cards / source folders, parses metadata with ffprobe, renames files to a Momentfix naming convention, and copies them into a standardized project folder tree—with live dashboard feedback before and after import.

Designed for solo creators and small multi-cam teams who need **fast, repeatable ingest** without manual folder sorting or timeline prep friction in Premiere Pro / DaVinci Resolve.
<img width="1312" height="886" alt="momentfixmediaorganizer1" src="https://github.com/user-attachments/assets/e234d673-9b20-4fb3-958c-a6c0f29148f5" />

---

## Key Features

### 1. Project modes (toggle UI)
<img width="652" height="449" alt="설명1" src="https://github.com/user-attachments/assets/61463b7e-495e-4ad3-beaf-4bb1166533f0" />

| Mode | Purpose |
|------|---------|
| **Create New Project** | New project name + destination master folder |
| **Import into Existing Project** | Append media to an existing Momentfix project tree |

Only the active mode is highlighted (Momentfix yellow `#FDF686`); the inactive mode uses deep gray typography.

---


### 2. Dual-mode dashboard
<img width="438" height="503" alt="설명2" src="https://github.com/user-attachments/assets/0d4867cd-2b1a-4af2-81b4-da083612f443" />

Right-panel dashboard switches data source via tab buttons:

| Tab | Data source | Shows |
|-----|-------------|--------|
| **View Project Library** | Existing project folder on disk | Cumulative brand video/photo counts + VIDEO SPECS grid |
| **View Source SD Card** | Prescan cache (`valid_files_pool`) | Files to import this session (date-filtered) |

**Auto-switch triggers**

- Source browse / date filter change → **View Source SD Card**
- Destination browse / existing project link / copy completion → **View Project Library**

**Dashboard panels**

- IMPORTED SOURCES (brand cards: Video / Photo counts)
- VIDEO · PHOTOS (RAW/JPEG) stat cards
- VIDEO SPECS grid: `MM-DD | Brand | Resolution+FPS | Count`
- LAST UPDATED timestamp

---

### 3. Prescan + in-memory caching

- Targeted folder scan (priority camera dirs, extension whitelist, cache-folder exclusion)
- Parallel fast ffprobe (limited probesize / analyzeduration for prescan)
- Date range filter (Start / End Date + calendar popup)
- Filtered results cached in `valid_files_pool`
- **Start Organizing** reuses cache → no full re-scan / re-probe before copy

---

### 4. Dynamic file naming

**Video output format**

```text
YYMMDD_ProjectName_Roll-Brand_HHMMSS_ResFps.ext
```

Example: `260701_Test1_A01-Sony_135009_4K24.mp4`

| Token | Source |
|-------|--------|
| `YYMMDD` | Creation date from metadata (ffprobe) |
| `ProjectName` | User project name (leading date stripped to avoid duplication) |
| `Roll` | Camera Roll preset (A01, B01, C01, …) |
| `Brand` | Detected camera brand (Sony, Canon, DJI, …) |
| `HHMMSS` | Creation time |
| `ResFps` | e.g. `4K24`, `1080p30` |

**Photo output:** compact pattern `YYMMDD_HHMMSS_Brand_IMG.ext`

**Camera Roll presets:** `A01, B01, C01, A02, B02, S01, S02, S03` (dropdown, default `A01`)

---

### 5. Brand detection

Multi-step fallback chain:

1. ffprobe metadata tags (make, model, encoder, …)
2. Sony folder structure / filename patterns
3. Folder name hints (Canon, DJI, Nikon, Apple, Samsung, GoPro, …)
4. Fallback: `Unknown` (logged with reason)

---

### 6. Copy pipeline

- Multi-threaded copy with configurable worker count
- MD5 verification after copy
- Duplicate-safe naming (`_001`, `_002`, …)
- Stop button (graceful stop after current operations)
- Progress bar + activity log
- Writes `ImportDashboard.txt` and `08_Logs/organizer_log.txt`

---

### 7. Project folder structure (auto-created)

```text
ProjectName/
├── 01_Footage/          # Brand / Resolution / FPS
├── 02_Photos/           # Brand_RAW / Brand_JPEG
├── 03_Audio/            # BGM, SFX
├── 04_Assets/           # Images, Overlays, Presets, LUTs
├── 05_Project/          # Thumbnail
├── 06_Export/
├── 07_Temp/
├── 08_Logs/
└── ImportDashboard.txt
```
<img width="1108" height="776" alt="momentfixmediaorganizer3" src="https://github.com/user-attachments/assets/80937e53-051c-4766-ad0c-bba27dcf6e61" />

---

### 8. UI / UX

- Dark theme with Momentfix accent `#FDF686`
- Sidebar: Import · Projects · Dashboard · Settings
- Import tabs: Organize · Review · Archive
- Sidebar brand logo from `assets/logo.png` (PIL + CTkImage, 44×44)
- Window icon from `assets/app_icon.ico`
- 8:2 Start / Stop button ratio
- Date fields: 7:3 entry / calendar layout

---

## Tech Stack

| Layer | Technology |
|-------|------------|
| Language | Python 3.11+ |
| GUI | CustomTkinter, tkcalendar |
| Images | Pillow (PIL) |
| Media metadata | ffprobe (FFmpeg) |
| Concurrency | `threading`, `concurrent.futures` |
| Packaging | PyInstaller (one-file `.exe`) |

---

## Directory Structure (development)

```text
02_sdcard_organizer_Design/
├── main.py                 # Application entry point (~4,400 lines)
├── requirements.txt
├── Readme_momentfix.md     # This file
├── readme.md               # Legacy short overview
├── assets/
│   ├── logo.png            # Sidebar logo
│   └── app_icon.ico        # Window / taskbar icon
└── bin/
    └── ffprobe.exe         # Bundled metadata binary (~84 MB)
```

> **Note:** `logo.png` / `app_icon.ico` may also exist at project root during development; `get_resource_path()` resolves `assets/` as a dev fallback and PyInstaller root paths when frozen.

---

## Resource path resolution

`get_resource_path(relative_path)` supports both environments:

| Environment | Base path |
|-------------|-----------|
| PyInstaller one-file | `sys._MEIPASS` |
| Script / dev run | Directory containing `main.py` |

**ffprobe resolution order**

1. Bundled `bin/ffprobe.exe` (preferred — portable `.exe` demo)
2. System `ffprobe` on PATH (dev / FFmpeg-installed machines)

Settings panel shows: `OK [bundled]` or `OK [system PATH]`.

---

## Installation (development)

```powershell
cd 02_sdcard_organizer_Design
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
python main.py
```

### Requirements

```text
customtkinter
tkcalendar
Pillow
```

Optional for packaging: `pip install pyinstaller`

---

## Usage workflow

1. Choose **Create New Project** or **Import into Existing Project**
2. Set project name / destination / camera roll (create mode) or existing project path
3. Select **Source** folder (SD card mount or copy folder)
4. Set **Start Date** and **End Date** (prescan filters by creation date)
5. Review **View Source SD Card** dashboard (counts + VIDEO SPECS)
6. Click **▶ Start Organizing**
7. Switch to **View Project Library** to see cumulative project assets

---

## PyInstaller build (Windows release)

Run from `02_sdcard_organizer_Design`:

```powershell
pyinstaller --noconfirm --onefile --windowed `
  --add-data "assets/logo.png;." `
  --add-data "assets/app_icon.ico;." `
  --add-data "bin/ffprobe.exe;bin" `
  --icon "assets/app_icon.ico" `
  --name "Momentfix Media Organizer" `
  main.py
```

Output: `dist/Momentfix Media Organizer.exe`

**Expected bundle size:** 60 MB (ffprobe dominates).

**Post-build smoke test (recommended)**

- [ ] Launch `.exe` on a PC **without** FFmpeg in PATH
- [ ] Settings → ffprobe shows `OK [bundled]`
- [ ] Sidebar logo and window icon render correctly
- [ ] Prescan + copy on a small test SD folder succeeds
<img width="709" height="414" alt="momentfixmediaorganizer2" src="https://github.com/user-attachments/assets/560c4682-2510-4d36-87e9-1c77bf2da4d2" />

---

## Supported media

| Type | Extensions |
|------|------------|
| Video | `.mp4`, `.mov`, `.mxf` |
| Photo | `.jpg`, `.jpeg`, `.cr3`, `.arw` |

Sidecar / cache extensions (`.thm`, `.xml`, `.xmp`, …) are skipped automatically.

---

## Navigation map

| Sidebar | Content |
|---------|---------|
| **Import → Organize** | Configuration, prescan, start/stop, activity log, live dashboard |
| **Import → Review** | Import summary text |
| **Import → Archive** | Project folder inventory |
| **Projects** | Browse valid Momentfix projects under destination root |
| **Dashboard** | Full project overview page |
| **Settings** | ffprobe status, default thread count |

---

## Challenges and Solution

1. **Problem:** SD ingest is slow, inconsistent, and breaks multi-cam timeline alignment.
2. **Solution:** Metadata-driven prescan cache + standardized naming + dual dashboard visibility.
3. **Engineering:** Single-file deployment with bundled ffprobe + dev PATH fallback.
4. **UX:** Dual-mode dashboard, toggle project modes, dark professional GUI.
5. **Reliability:** MD5 verify, duplicate naming, structured logging, stop-safe threading.

---

## Pre-deployment checklist (last audit)

| Check | Status |
|-------|--------|
| `main.py` syntax compile | ✅ Pass |
| `requirements.txt` present | ✅ |
| `assets/logo.png` | ✅ |
| `assets/app_icon.ico` | ✅ |
| `bin/ffprobe.exe` | ✅ (~87 MB) |
| Python deps (customtkinter, tkcalendar, Pillow) | ✅ |
| PyInstaller installed | ✅ v6.20+ |
| ffprobe bundled + PATH fallback in code | ✅ |
| `get_resource_path()` for assets + binary | ✅ |
| Dual dashboard + auto mode switch | ✅ |
| Windows-only binary (ffprobe.exe) | ⚠️ By design |


## License & credits

- **Momentfix** 
- **FFmpeg/ffprobe** — LGPL/GPL components; bundle per FFmpeg license terms when distributing  
- Built with CustomTkinter and Python open-source ecosystem

---



---

## SnapSelect (Android)

Native Kotlin/Compose select app spikes live in [`SnapSelectAndroid/`](./SnapSelectAndroid/). Open that folder in Android Studio on Windows. Does not change this Python desktop organizer.
