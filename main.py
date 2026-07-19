"""
Momentfix Media Organizer

Production-oriented desktop media organizer with:
- CustomTkinter GUI
- Recursive media scan
- Metadata-driven camera/creation date detection (Canon, Sony, DJI, Nikon, Apple, Samsung, …)
- ffprobe-based frame-rate categorization
- Multi-threaded copy with optional MD5 verification (Fast Copy / Verified Copy)
- Duplicate-safe output naming
- Crash-safe logging and robust error handling

Dependencies:
    pip install customtkinter tkcalendar Pillow

External tool:
    ffprobe — bundled at bin/ffprobe.exe (preferred), or system PATH as fallback

PyInstaller example:
    pyinstaller --noconfirm --onefile --windowed ^
      --add-data "assets/logo.png;." ^
      --add-data "assets/app_icon.ico;." ^
      --add-data "bin/ffprobe.exe;bin" ^
      --icon "assets/app_icon.ico" ^
      --name "Momentfix Media Organizer" main.py
"""

from __future__ import annotations

import concurrent.futures
import datetime as dt
import hashlib
import json
import logging
import os
import queue
import re
import shutil
import subprocess
import sys
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, Iterable, List, Literal, Optional, Tuple
from zoneinfo import ZoneInfo

import customtkinter as ctk
import tkinter as tk
from tkinter import filedialog, messagebox

from PIL import Image
from tkcalendar import Calendar


# -----------------------------
# Constants and configuration
# -----------------------------

APP_TITLE = "Momentfix Media Organizer"

ProjectMode = Literal["create_new", "import_existing"]
PROJECT_MODE_CREATE_NEW: ProjectMode = "create_new"
PROJECT_MODE_IMPORT_EXISTING: ProjectMode = "import_existing"
PROJECT_MODE_LABELS = {
    PROJECT_MODE_CREATE_NEW: "Create New Project",
    PROJECT_MODE_IMPORT_EXISTING: "Import Into Existing Project",
}

COPY_MODE_FAST = "fast"
COPY_MODE_VERIFIED = "verified"
COPY_MODE_LABELS = {
    COPY_MODE_FAST: "Fast Copy",
    COPY_MODE_VERIFIED: "Verified Copy",
}

VIDEO_EXTENSIONS = frozenset({".mp4", ".mov", ".mxf"})
PHOTO_EXTENSIONS = frozenset({".jpg", ".jpeg", ".cr3", ".arw"})

# Sidecar / cache extensions rejected before any scan or ffprobe work.
SCAN_SKIP_EXTENSIONS = frozenset({
    ".thm", ".xml", ".dat", ".bin", ".ltc", ".xmp", ".smi", ".bdm", ".bml", ".cpi",
})

# Standard camera media folders scanned first (case-insensitive directory names).
PRIORITY_MEDIA_DIR_NAMES = frozenset({
    "dcim", "private", "100mscd", "100msdcf", "clip", "m4root", "xdroot",
})

# Cache / thumbnail / index folders excluded from traversal.
EXCLUDED_SCAN_DIR_NAMES = frozenset({
    "sub", "property", "avchd", "thmbnl", "thumbnail", "cache", ".cache", "gl_root",
})

FFPROBE_PRESCAN_TIMEOUT_SEC = 1.0
FFPROBE_IMPORT_TIMEOUT_SEC = 15.0
FFPROBE_FAST_PROBE_SIZE = "32768"
FFPROBE_FAST_ANALYZE_DURATION = "500000"
PRESCAN_MAX_WORKERS = 8

# Primary brands used in Momentfix workflows (detection is dynamic via BRAND_FOLDER_HINTS).
CAMERA_BRANDS = ("Canon", "Sony", "DJI", "Nikon", "Apple", "Samsung")

# Brand hints for metadata/folder detection (extensible; dashboard uses dynamic brands).
BRAND_FOLDER_HINTS = {
    "Canon": (
        "canon", "eos", "rf", "ef ", "powershot", "ixus", "r5", "r6", "r7", "r8",
        "xf", "c100", "c200", "c300", "c500", "c70", "c90",
    ),
    "Sony": (
        "sony", "alpha", "ilce", "a7", "a7s", "a7r", "a7iv", "a7iii", "a9",
        "fx3", "fx6", "fx9", "fx30", "zv", "xavc", "xavcs",
    ),
    "DJI": (
        "dji", "osmo", "mavic", "air 2", "air2", "air 3", "mini 3", "mini 4",
        "mini3", "mini4", "inspire", "phantom", "avata", "pocket",
    ),
    "Nikon": (
        "nikon", "nikkor", "z6", "z7", "z8", "z9", "zfc", "d850", "d750", "d500",
        "coolpix",
    ),
    "Apple": (
        "apple", "iphone", "ipad", "quicktime", "ios", "com.apple",
    ),
    "Samsung": (
        "samsung", "galaxy", "sm-", "sm-f", "sm-s", "sm-g", "sm-n", "sm-a",
        "z flip", "z fold", "zflip", "zfold", "galaxy s", "galaxy z",
    ),
    "GoPro": ("gopro", "hero", "max"),
    "Panasonic": ("panasonic", "lumix", "gh5", "gh6", "gh7", "s5", "s1", "s9"),
    "Blackmagic": ("blackmagic", "bmd", "ursa", "pocket"),
    "RED": ("red digital", "red komodo", "red raptor", "red weapon", "red v-raptor"),
    "Fujifilm": ("fujifilm", "fuji", "x-t", "x-h", "xt4", "xt5", "gfx"),
}

# ffprobe / device metadata keys consulted for manufacturer detection.
DEVICE_BRAND_METADATA_KEYS = (
    "make",
    "camera_make",
    "model",
    "encoder",
    "com.apple.quicktime.make",
    "com.android.manufacturer",
    "com.android.model",
)

# Sidecar metadata fields that may include a brand marker.
BRAND_METADATA_KEYS = {
    brand: ("make", "com.apple.quicktime.make", "encoder", "camera_model_name", "model")
    for brand in BRAND_FOLDER_HINTS
}

# Top-level project folders. Footage/photo brand subfolders are created on import only.
PROJECT_STRUCTURE = {
    "01_Footage": [],
    "02_Photos": [],
    "03_Audio": ["BGM", "SFX"],
    "04_Assets": ["Images", "Overlays", "Presets", "LUTs"],
    "05_Project": ["Thumbnail"],
    "06_Export": [],
    "07_Temp": [],
    "08_Logs": [],
}

FRAME_RATE_CATEGORIES = [
    ("24p", 24.0),
    ("30p", 30.0),
    ("60p", 60.0),
    ("120p", 120.0),
]
RESOLUTION_CATEGORIES = ("4K", "FHD")

IMPORT_DASHBOARD_FILENAME = "ImportDashboard.txt"

RAW_PHOTO_EXTENSIONS = {".cr3", ".arw", ".nef", ".dng"}
JPEG_PHOTO_EXTENSIONS = {".jpg", ".jpeg"}

FRAME_RATE_TOLERANCE = 2.0

FFPROBE_BUNDLED_REL = os.path.join("bin", "ffprobe.exe")


def application_base_dir() -> Path:
    """Directory containing the app script or frozen executable."""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent


def get_resource_path(relative_path: str) -> str:
    """Resolve bundled resource paths for PyInstaller one-file and script runs."""
    normalized = os.path.normpath(relative_path)
    if hasattr(sys, "_MEIPASS"):
        return os.path.join(sys._MEIPASS, normalized)

    base = str(application_base_dir())
    primary = os.path.join(base, normalized)
    if os.path.exists(primary):
        return primary

    # Dev tree keeps branding assets under assets/ while PyInstaller bundles them at root.
    dev_asset_aliases = {
        "logo.png": os.path.join("assets", "logo.png"),
        "app_icon.ico": os.path.join("assets", "app_icon.ico"),
    }
    alias = dev_asset_aliases.get(os.path.basename(normalized))
    if alias:
        alias_path = os.path.join(base, alias)
        if os.path.exists(alias_path):
            return alias_path

    return primary


BRAND_LOGO_PATH = Path(get_resource_path("logo.png"))
APP_ICON_PATH = Path(get_resource_path("app_icon.ico"))
BRAND_LOGO_SIZE = 44


def resolve_ffprobe_path() -> Optional[str]:
    """Resolve ffprobe: bundled bin/ffprobe.exe first, then system PATH."""
    bundled = get_resource_path(FFPROBE_BUNDLED_REL)
    if os.path.isfile(bundled):
        return bundled
    path_hit = shutil.which("ffprobe")
    if path_hit:
        return path_hit
    return None


def describe_ffprobe_source(path: str) -> str:
    """Label whether ffprobe came from the app bundle or system PATH."""
    bundled = get_resource_path(FFPROBE_BUNDLED_REL)
    if os.path.normcase(path) == os.path.normcase(bundled):
        return "bundled"
    return "system PATH"


_resolved_ffprobe = resolve_ffprobe_path()
FFPROBE_BIN = _resolved_ffprobe if _resolved_ffprobe else "ffprobe"


def discover_momentfix_projects(root: Path) -> List[Path]:
    """List valid Momentfix project folders under a master directory."""
    if not root.is_dir():
        return []
    projects: List[Path] = []
    for child in sorted(root.iterdir(), key=lambda p: p.name.lower()):
        if not child.is_dir():
            continue
        try:
            validate_existing_project_structure(child)
            projects.append(child)
        except ValueError:
            continue
    return projects


def open_path_in_explorer(path: Path) -> None:
    """Open a file or folder in the system file manager."""
    if not path.exists():
        raise ValueError(f"Path does not exist:\n{path}")
    if os.name == "nt":
        os.startfile(path)  # type: ignore[attr-defined]
    elif sys.platform == "darwin":
        subprocess.run(["open", str(path)], check=False)
    else:
        subprocess.run(["xdg-open", str(path)], check=False)


def count_files_in_tree(directory: Path) -> int:
    """Count files recursively under a directory."""
    if not directory.is_dir():
        return 0
    return sum(1 for p in directory.rglob("*") if p.is_file())

# Local timezone for display, filenames, and date filtering (KST, UTC+9).
def _resolve_local_tz() -> dt.tzinfo:
    try:
        return ZoneInfo("Asia/Seoul")
    except Exception:
        return dt.timezone(dt.timedelta(hours=9))


LOCAL_TZ = _resolve_local_tz()
UTC_TZ = dt.timezone.utc

# Sony-specific detection markers (folder layout, filenames, metadata text).
SONY_FOLDER_MARKERS = ("m4root", "xdroot")
SONY_CLIP_FOLDER = "clip"
SONY_PRIVATE_FOLDER = "private"
SONY_FILENAME_PATTERN = re.compile(r"^C\d{4}$", re.IGNORECASE)
SONY_METADATA_HINTS = (
    "sony",
    "ilce",
    "zv-",
    "zv1",
    "zv-e",
    "fx3",
    "fx6",
    "fx9",
    "a7",
    "a7s",
    "a7r",
    "a7iv",
    "a7iii",
    "alpha",
    "xavc",
    "xavcs",
)


# -----------------------------
# Data models
# -----------------------------

@dataclass
class OrganizerConfig:
    project_mode: ProjectMode
    project_name: str
    source_dir: Path
    destination_root: Path
    start_date: dt.date
    end_date: dt.date
    max_workers: int = 4
    camera_roll: str = "A01"
    verify_copy: bool = False
    existing_project_path: Optional[Path] = None

    @property
    def project_root(self) -> Path:
        if self.project_mode == PROJECT_MODE_IMPORT_EXISTING:
            if self.existing_project_path is None:
                raise ValueError("Existing project path is required for import mode.")
            return self.existing_project_path
        return self.destination_root / self.project_name


@dataclass
class BrandDetectionResult:
    brand: str
    method: Optional[str] = None
    reason: Optional[str] = None


@dataclass
class MediaFileInfo:
    source_path: Path
    media_type: str  # "video" or "photo"
    extension: str
    creation_dt: dt.datetime
    brand: str
    brand_detection_method: Optional[str] = None
    brand_detection_reason: Optional[str] = None
    frame_rate_category: Optional[str] = None
    resolution_category: Optional[str] = None
    exact_fps: Optional[float] = None
    width: Optional[int] = None
    height: Optional[int] = None
    file_size_bytes: int = 0


@dataclass
class CopyTaskResult:
    source_path: Path
    destination_path: Optional[Path]
    success: bool
    message: str
    elapsed_sec: float


@dataclass
class ProjectDashboardSnapshot:
    """Single source of truth for ImportDashboard.txt and the GUI panel."""

    project_name: str
    updated_at: str
    brand_imported: Dict[str, bool]
    brand_breakdown: Dict[str, Dict[Tuple[str, str], int]]
    video_by_format: Dict[Tuple[str, str], int]
    photo_raw_count: int
    photo_jpeg_count: int
    total_videos: int
    total_photos: int


@dataclass
class BrandPrescanStats:
    """Aggregated metadata from a pre-import source scan."""

    file_count: int = 0
    video_count: int = 0
    photo_count: int = 0
    resolution_tags: Dict[str, int] = field(default_factory=dict)
    video_spec_tags: Dict[str, int] = field(default_factory=dict)


PROJECT_DATE_PREFIX_RE = re.compile(r"^(\d{6}|\d{8})(_)?")


# -----------------------------
# Utility functions
# -----------------------------

def parse_date(date_text: str) -> dt.date:
    """Parse YYYY-MM-DD date string."""
    return dt.datetime.strptime(date_text.strip(), "%Y-%m-%d").date()


def ensure_dir(path: Path) -> None:
    """Create directory if missing."""
    path.mkdir(parents=True, exist_ok=True)


def safe_file_size_bytes(file_path: Path) -> int:
    """Return file size in bytes, or 0 when unavailable."""
    try:
        return file_path.stat().st_size
    except OSError:
        return 0


def format_data_size(num_bytes: int) -> str:
    """Human-readable byte size for dashboard labels (e.g. 90.2 GB)."""
    if num_bytes <= 0:
        return "0 B"
    units = ("B", "KB", "MB", "GB", "TB")
    size = float(num_bytes)
    unit_idx = 0
    while size >= 1024.0 and unit_idx < len(units) - 1:
        size /= 1024.0
        unit_idx += 1
    if unit_idx == 0:
        return f"{int(size)} {units[unit_idx]}"
    return f"{size:.1f} {units[unit_idx]}"


def sum_media_pool_bytes(items: Iterable[MediaFileInfo]) -> int:
    """Total byte size for a media pool (prescan cache or import queue)."""
    return sum(item.file_size_bytes for item in items)


def compute_project_media_bytes(project_root: Path) -> int:
    """Total bytes under 01_Footage and 02_Photos in an existing project."""
    total = 0
    for folder_name in ("01_Footage", "02_Photos"):
        folder_path = project_root / folder_name
        if not folder_path.is_dir():
            continue
        for root, _, files in os.walk(folder_path):
            for filename in files:
                total += safe_file_size_bytes(Path(root) / filename)
    return total


def compute_md5(file_path: Path, chunk_size: int = 1024 * 1024) -> str:
    """Compute MD5 hash for integrity verification."""
    hash_md5 = hashlib.md5()
    with file_path.open("rb") as f:
        while True:
            chunk = f.read(chunk_size)
            if not chunk:
                break
            hash_md5.update(chunk)
    return hash_md5.hexdigest()


def subprocess_hide_console_kwargs() -> Dict[str, object]:
    """Keyword args for subprocess.run to avoid flashing console windows on Windows."""
    if os.name != "nt":
        return {}

    kwargs: Dict[str, object] = {}
    if hasattr(subprocess, "CREATE_NO_WINDOW"):
        kwargs["creationflags"] = subprocess.CREATE_NO_WINDOW
    else:
        startupinfo = subprocess.STARTUPINFO()
        startupinfo.dwFlags |= subprocess.STARTF_USESHOWWINDOW
        startupinfo.wShowWindow = subprocess.SW_HIDE
        kwargs["startupinfo"] = startupinfo
    return kwargs


def run_ffprobe_json(
    file_path: Path,
    *,
    timeout: float = FFPROBE_IMPORT_TIMEOUT_SEC,
    fast_probe: bool = False,
    format_tags_only: bool = False,
) -> Dict:
    """
    Run ffprobe and return parsed JSON.

    fast_probe limits probesize/analyzeduration for header-only parsing (prescan).
    Returns an empty dict when ffprobe fails; caller handles fallback.
    """
    cmd = [
        FFPROBE_BIN,
        "-v",
        "quiet",
        "-print_format",
        "json",
    ]
    if format_tags_only:
        cmd.extend(["-show_entries", "format=tags"])
    elif fast_probe:
        cmd.extend(
            [
                "-show_entries",
                "format=tags:stream=codec_type,width,height,avg_frame_rate,r_frame_rate,tags",
                "-select_streams",
                "v:0",
            ]
        )
    else:
        cmd.extend(["-show_format", "-show_streams"])

    if fast_probe:
        cmd.extend(
            [
                "-probesize",
                FFPROBE_FAST_PROBE_SIZE,
                "-analyzeduration",
                FFPROBE_FAST_ANALYZE_DURATION,
            ]
        )

    cmd.append(str(file_path))
    try:
        completed = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            check=False,
            timeout=timeout,
            **subprocess_hide_console_kwargs(),
        )
    except (subprocess.TimeoutExpired, Exception):
        return {}

    if completed.returncode != 0:
        return {}

    try:
        return json.loads(completed.stdout or "{}")
    except json.JSONDecodeError:
        return {}


def parse_ffprobe_datetime(value: str) -> Optional[dt.datetime]:
    """
    Parse ffprobe creation time (e.g. 2026-08-03T14:35:22.000000Z).

    Timestamps ending with 'Z' are treated as UTC and converted to Asia/Seoul.
    Other formats are parsed as naive local time.
    Returns naive local datetime for filenames and date filtering.
    """
    if not value:
        return None
    value = value.strip()

    if value.endswith(("Z", "z")):
        utc_text = value[:-1]
        for fmt in ("%Y-%m-%dT%H:%M:%S.%f", "%Y-%m-%dT%H:%M:%S"):
            try:
                parsed_utc = dt.datetime.strptime(utc_text, fmt)
                aware_utc = parsed_utc.replace(tzinfo=UTC_TZ)
                local_dt = aware_utc.astimezone(LOCAL_TZ)
                return local_dt.replace(tzinfo=None)
            except ValueError:
                continue
        return None

    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%dT%H:%M:%S"):
        try:
            return dt.datetime.strptime(value, fmt)
        except ValueError:
            continue
    return None


def parse_ffprobe_fps(fps_text: str) -> Optional[float]:
    """Convert ffprobe frame-rate string like '30000/1001' or '29.97'."""
    if not fps_text:
        return None
    fps_text = fps_text.strip()
    if "/" in fps_text:
        parts = fps_text.split("/")
        if len(parts) == 2:
            try:
                num = float(parts[0])
                den = float(parts[1])
                if den != 0:
                    return num / den
            except ValueError:
                return None
    try:
        return float(fps_text)
    except ValueError:
        return None


def categorize_frame_rate(fps: Optional[float]) -> Optional[str]:
    """Map exact FPS to closest category with tolerance."""
    if fps is None:
        return None

    closest_name = None
    closest_delta = float("inf")
    for name, target in FRAME_RATE_CATEGORIES:
        delta = abs(fps - target)
        if delta < closest_delta:
            closest_name = name
            closest_delta = delta

    if closest_name is not None and closest_delta <= FRAME_RATE_TOLERANCE:
        return closest_name
    return None


def categorize_resolution(width: Optional[int]) -> str:
    """Map width to resolution tag."""
    if width is not None and width >= 3840:
        return "4K"
    return "FHD"


def fallback_file_datetime(file_path: Path) -> dt.datetime:
    """Use filesystem modified time as fallback timestamp."""
    ts = file_path.stat().st_mtime
    return dt.datetime.fromtimestamp(ts)


def detect_brand_from_text(candidate_text: str) -> Optional[str]:
    """Find camera brand keyword in free text using extended hint table."""
    lowered = candidate_text.lower()
    for brand, hints in BRAND_FOLDER_HINTS.items():
        if brand.lower() in lowered:
            return brand
        if any(h in lowered for h in hints):
            return brand
    return None


def extract_brand_from_make_field(make_value: str) -> Optional[str]:
    """Parse a manufacturer/make metadata field into a display brand name."""
    brand = detect_brand_from_text(make_value)
    if brand:
        return brand
    text = make_value.strip()
    if not text:
        return None
    first_token = re.split(r"[\s,/]+", text)[0].strip()
    if len(first_token) >= 2 and first_token[0].isalpha():
        return normalize_brand_name(first_token.title())
    return None


def resolve_brand_from_device_tags(tag_dict: Dict) -> Optional[Tuple[str, str]]:
    """Resolve brand from a single ffprobe tag dictionary."""
    if not isinstance(tag_dict, dict):
        return None
    for key in DEVICE_BRAND_METADATA_KEYS:
        value = tag_dict.get(key)
        if not value:
            continue
        text = str(value)
        brand = detect_brand_from_text(text)
        if brand:
            return brand, "metadata_tag"
        generic = extract_brand_from_make_field(text)
        if generic and generic != "Unknown":
            return generic, "metadata_make"
    return None


def normalize_brand_name(brand: Optional[str]) -> str:
    """Normalize detected brand text into a safe folder-friendly label."""
    if brand is None or not str(brand).strip():
        return "Unknown"
    text = str(brand).strip()
    known = detect_brand_from_text(text)
    if known:
        return known
    safe = re.sub(r'[\\/:*?"<>|]+', "_", text).strip(". ")
    if not safe:
        return "Unknown"
    return safe[:64]


def is_whitelisted_media_extension(extension: str) -> bool:
    """Return True when extension is an allowed original photo/video type."""
    ext = extension.lower()
    return ext in VIDEO_EXTENSIONS or ext in PHOTO_EXTENSIONS


def is_excluded_scan_dir(dir_path: Path) -> bool:
    """Skip cache/thumbnail/index directories during source traversal."""
    name = dir_path.name.lower()
    if name.startswith("."):
        return True
    if name in EXCLUDED_SCAN_DIR_NAMES:
        return True

    parts_lower = [p.lower() for p in dir_path.parts]
    if "avchd" in parts_lower or "property" in parts_lower:
        return True
    if name == "sub" and any(marker in parts_lower for marker in ("m4root", "xdroot")):
        return True
    return False


def is_excluded_scan_file(file_path: Path) -> bool:
    """Skip hidden, cache sidecar, and non-whitelist files before counting or ffprobe."""
    if file_path.name.startswith("."):
        return True
    ext = file_path.suffix.lower()
    if ext in SCAN_SKIP_EXTENSIONS:
        return True
    if not is_whitelisted_media_extension(ext):
        return True
    if is_excluded_scan_dir(file_path.parent):
        return True
    return False


def discover_priority_media_roots(source_dir: Path) -> List[Path]:
    """
    Locate standard camera media folders (DCIM, CLIP, M4ROOT, …) under source_dir.
    Returns empty list when no known layout is found.
    """
    source_dir = source_dir.resolve()
    parts_lower = {p.lower() for p in source_dir.parts}
    if parts_lower & PRIORITY_MEDIA_DIR_NAMES:
        return [source_dir]

    roots: List[Path] = []
    seen: set[Path] = set()

    for current_root, dirnames, _ in os.walk(source_dir):
        current = Path(current_root)
        if is_excluded_scan_dir(current):
            dirnames[:] = []
            continue

        dirnames[:] = [d for d in dirnames if not is_excluded_scan_dir(current / d)]

        if current.name.lower() in PRIORITY_MEDIA_DIR_NAMES:
            resolved = current.resolve()
            if resolved not in seen:
                seen.add(resolved)
                roots.append(resolved)

        for dirname in dirnames:
            if dirname.lower() in PRIORITY_MEDIA_DIR_NAMES:
                candidate = (current / dirname).resolve()
                if candidate not in seen:
                    seen.add(candidate)
                    roots.append(candidate)

    return sorted(roots, key=lambda p: str(p).lower())


def _scan_media_tree(root: Path) -> List[Path]:
    """Walk a single subtree and collect whitelisted, non-excluded media files."""
    media_paths: List[Path] = []
    for current_root, dirnames, filenames in os.walk(root):
        current = Path(current_root)
        if is_excluded_scan_dir(current):
            dirnames[:] = []
            continue
        dirnames[:] = [d for d in dirnames if not is_excluded_scan_dir(current / d)]
        for name in filenames:
            file_path = current / name
            if not is_excluded_scan_file(file_path):
                media_paths.append(file_path)
    return media_paths


def list_source_media_files(source_dir: Path) -> List[Path]:
    """
    List whitelisted original media under priority camera folders when present.
    Falls back to full source tree with the same exclusion rules.
    """
    if not source_dir.is_dir():
        return []

    priority_roots = discover_priority_media_roots(source_dir)
    scan_roots = priority_roots if priority_roots else [source_dir.resolve()]

    media_paths: List[Path] = []
    seen_files: set[Path] = set()
    for root in scan_roots:
        for file_path in _scan_media_tree(root):
            resolved = file_path.resolve()
            if resolved not in seen_files:
                seen_files.add(resolved)
                media_paths.append(file_path)
    return media_paths


def extract_creation_from_ffprobe_data(ff_data: Dict, file_path: Path) -> dt.datetime:
    """Parse creation timestamp from ffprobe JSON with filesystem fallback."""
    streams = ff_data.get("streams", []) if isinstance(ff_data, dict) else []
    fmt = ff_data.get("format", {}) if isinstance(ff_data, dict) else {}
    format_tags = fmt.get("tags", {}) if isinstance(fmt, dict) else {}

    creation_candidates: List[str] = []
    if isinstance(format_tags, dict):
        for key in ("creation_time", "com.apple.quicktime.creationdate", "date"):
            if key in format_tags:
                creation_candidates.append(str(format_tags.get(key, "")))

    for stream in streams:
        tags = stream.get("tags", {})
        if isinstance(tags, dict):
            for key in ("creation_time", "com.apple.quicktime.creationdate", "date"):
                if key in tags:
                    creation_candidates.append(str(tags.get(key, "")))

    for text in creation_candidates:
        parsed = parse_ffprobe_datetime(text)
        if parsed:
            return parsed

    return fallback_file_datetime(file_path)


def filter_media_by_date(
    items: Iterable[MediaFileInfo],
    start_date: dt.date,
    end_date: dt.date,
) -> List[MediaFileInfo]:
    """Keep only media whose creation date falls within the inclusive UI range."""
    return [
        item
        for item in items
        if start_date <= item.creation_dt.date() <= end_date
    ]


def build_prescan_media_info(file_path: Path) -> Optional[MediaFileInfo]:
    """Fast prescan metadata extraction suitable for dashboard stats and copy cache."""
    ext = file_path.suffix.lower()
    try:
        if ext in VIDEO_EXTENSIONS:
            ff_data = run_ffprobe_json(
                file_path,
                timeout=FFPROBE_PRESCAN_TIMEOUT_SEC,
                fast_probe=True,
            )
            streams = ff_data.get("streams", []) if isinstance(ff_data, dict) else []
            width = None
            height = None
            exact_fps = None
            for stream in streams:
                if stream.get("codec_type") == "video":
                    try:
                        if stream.get("width") is not None:
                            width = int(stream.get("width"))
                        if stream.get("height") is not None:
                            height = int(stream.get("height"))
                    except (TypeError, ValueError):
                        width = None
                        height = None
                    exact_fps = parse_ffprobe_fps(
                        str(stream.get("avg_frame_rate") or stream.get("r_frame_rate") or "")
                    )
                    break

            brand_detection = detect_video_brand(file_path, ff_data)
            creation_dt = extract_creation_from_ffprobe_data(ff_data, file_path)
            return MediaFileInfo(
                source_path=file_path,
                media_type="video",
                extension=ext,
                creation_dt=creation_dt,
                brand=normalize_brand_name(brand_detection.brand),
                brand_detection_method=brand_detection.method,
                brand_detection_reason=brand_detection.reason,
                frame_rate_category=categorize_frame_rate(exact_fps) or "30p",
                resolution_category=categorize_resolution(width),
                exact_fps=exact_fps,
                width=width,
                height=height,
                file_size_bytes=safe_file_size_bytes(file_path),
            )

        if ext in PHOTO_EXTENSIONS:
            ff_data = run_ffprobe_json(
                file_path,
                timeout=FFPROBE_PRESCAN_TIMEOUT_SEC,
                fast_probe=True,
                format_tags_only=True,
            )
            fmt = ff_data.get("format", {}) if isinstance(ff_data, dict) else {}
            format_tags = fmt.get("tags", {}) if isinstance(fmt, dict) else {}
            brand_detection = detect_photo_brand(file_path, format_tags)
            creation_dt = extract_creation_from_ffprobe_data(ff_data, file_path)
            return MediaFileInfo(
                source_path=file_path,
                media_type="photo",
                extension=ext,
                creation_dt=creation_dt,
                brand=normalize_brand_name(brand_detection.brand),
                brand_detection_method=brand_detection.method,
                brand_detection_reason=brand_detection.reason,
                file_size_bytes=safe_file_size_bytes(file_path),
            )
    except Exception:
        return None
    return None


def format_shoot_date_mmdd(creation_dt: dt.datetime) -> str:
    """Compact shoot date for dashboard rows (MM-DD, year omitted)."""
    return creation_dt.strftime("%m-%d")


def aggregate_dated_video_specs(
    media_files: Iterable[MediaFileInfo],
) -> Dict[Tuple[str, str, str], int]:
    """Group video files by (shoot MM-DD, brand, resolution+FPS) for VIDEO SPECS rows."""
    dated_specs: Dict[Tuple[str, str, str], int] = {}
    for info in media_files:
        if info.media_type != "video":
            continue
        date_label = format_shoot_date_mmdd(info.creation_dt)
        spec_label = format_video_spec_label(info.resolution_category, info.frame_rate_category)
        spec_key = (date_label, info.brand, spec_label)
        dated_specs[spec_key] = dated_specs.get(spec_key, 0) + 1
    return dated_specs


def aggregate_prescan_stats(
    media_files: Iterable[MediaFileInfo],
) -> Tuple[List[str], Dict[str, BrandPrescanStats], Dict[Tuple[str, str, str], int]]:
    """Build brand dashboard stats and dated video spec rows from filtered media."""
    stats: Dict[str, BrandPrescanStats] = {}
    brand_video_specs: Dict[Tuple[str, str, str], int] = {}

    for info in media_files:
        brand = info.brand
        if brand not in stats:
            stats[brand] = BrandPrescanStats()
        entry = stats[brand]
        entry.file_count += 1
        if info.media_type == "video":
            entry.video_count += 1
            if info.resolution_category:
                entry.resolution_tags[info.resolution_category] = (
                    entry.resolution_tags.get(info.resolution_category, 0) + 1
                )
            spec_label = format_video_spec_label(info.resolution_category, info.frame_rate_category)
            entry.video_spec_tags[spec_label] = entry.video_spec_tags.get(spec_label, 0) + 1
            date_label = format_shoot_date_mmdd(info.creation_dt)
            spec_key = (date_label, brand, spec_label)
            brand_video_specs[spec_key] = brand_video_specs.get(spec_key, 0) + 1
        else:
            entry.photo_count += 1

    brands = sorted(stats.keys(), key=lambda name: (-stats[name].file_count, name.lower()))
    return brands, stats, brand_video_specs


def prescan_source_media(
    source_dir: Path,
    start_date: dt.date,
    end_date: dt.date,
) -> Tuple[List[MediaFileInfo], List[MediaFileInfo]]:
    """
    Pre-scan source media with parallel fast ffprobe.
    Returns (full_metadata_cache, date_filtered_pool).
    """
    media_paths = list_source_media_files(source_dir)
    full_cache: List[MediaFileInfo] = []

    if not media_paths:
        return [], []

    worker_count = min(PRESCAN_MAX_WORKERS, max(1, len(media_paths)))
    with concurrent.futures.ThreadPoolExecutor(max_workers=worker_count) as executor:
        futures = [executor.submit(build_prescan_media_info, path) for path in media_paths]
        for fut in concurrent.futures.as_completed(futures):
            try:
                info = fut.result()
            except Exception:
                info = None
            if info is not None:
                full_cache.append(info)

    filtered_pool = filter_media_by_date(full_cache, start_date, end_date)
    return full_cache, filtered_pool


def prescan_source_brands(source_dir: Path) -> Tuple[List[str], Dict[str, BrandPrescanStats]]:
    """Legacy prescan entry point without date filter (uses wide open range)."""
    wide_start = dt.date(1970, 1, 1)
    wide_end = dt.date(2099, 12, 31)
    _, filtered_pool = prescan_source_media(source_dir, wide_start, wide_end)
    brands, stats, _ = aggregate_prescan_stats(filtered_pool)
    return brands, stats


def format_video_spec_label(resolution: Optional[str], frame_rate: Optional[str]) -> str:
    """Human-readable video spec tag for dashboard badges (e.g. 4K 24p)."""
    res = resolution or "FHD"
    fps = frame_rate or "30p"
    return f"{res} {fps}"


def sort_video_spec_items(spec_counts: Dict[str, int]) -> List[Tuple[str, int]]:
    """Sort resolution/FPS combo labels for stable dashboard display."""

    def sort_key(item: Tuple[str, int]) -> Tuple[int, int, str]:
        label, _ = item
        parts = label.split()
        res = parts[0] if parts else ""
        fps = parts[1] if len(parts) > 1 else ""
        res_rank = {"4K": 0, "FHD": 1}.get(res, 2)
        fps_num = int(re.sub(r"\D", "", fps) or 0)
        return (res_rank, -fps_num, label)

    return sorted(spec_counts.items(), key=sort_key)


def sort_dated_video_spec_rows(
    dated_specs: Dict[Tuple[str, str, str], int],
) -> List[Tuple[str, str, str, int]]:
    """Sort (MM-DD, brand, spec, count) rows for VIDEO SPECS dashboard rendering."""

    def spec_sort_parts(spec: str) -> Tuple[int, int]:
        parts = spec.split()
        res = parts[0] if parts else ""
        fps = parts[1] if len(parts) > 1 else ""
        res_rank = {"4K": 0, "FHD": 1}.get(res, 2)
        fps_num = int(re.sub(r"\D", "", fps) or 0)
        return res_rank, -fps_num

    rows: List[Tuple[str, str, str, int]] = [
        (date_label, brand, spec, count)
        for (date_label, brand, spec), count in dated_specs.items()
    ]

    def row_key(item: Tuple[str, str, str, int]) -> Tuple[str, str, int, int, str]:
        date_label, brand, spec, _ = item
        res_rank, fps_rank = spec_sort_parts(spec)
        return (date_label, brand.lower(), res_rank, fps_rank, spec)

    return sorted(rows, key=row_key)


def detect_brand_from_folder(path: Path) -> Optional[str]:
    """Infer brand from parent folder naming hints."""
    parent_parts = [p.lower() for p in path.parts]
    joined = " ".join(parent_parts)
    for brand, hints in BRAND_FOLDER_HINTS.items():
        if any(h in joined for h in hints):
            return brand
    return None


def detect_sony_from_folder_structure(path: Path) -> bool:
    """Detect Sony card layout: M4ROOT, XDROOT, PRIVATE/M4ROOT, CLIP folders."""
    parts_lower = [p.lower() for p in path.parts]
    parts_set = set(parts_lower)

    if any(marker in parts_set for marker in SONY_FOLDER_MARKERS):
        return True

    if SONY_CLIP_FOLDER in parts_set and (
        SONY_PRIVATE_FOLDER in parts_set or "m4root" in parts_set or "xdroot" in parts_set
    ):
        return True

    return False


def detect_sony_from_filename(path: Path) -> bool:
    """Detect Sony clip naming: C0001.MP4, C0002.MP4, etc."""
    return bool(SONY_FILENAME_PATTERN.match(path.stem))


def detect_sony_from_metadata_text(text: str) -> bool:
    """Detect Sony camera markers in concatenated metadata values."""
    lowered = text.lower()
    return any(hint in lowered for hint in SONY_METADATA_HINTS)


def detect_brand_from_metadata_tags(
    format_tags: Dict,
    streams: List,
) -> Optional[Tuple[str, str]]:
    """
    Detect brand from ffprobe tags.
    Returns (brand, method) when found.
    """
    metadata_values: List[str] = []

    format_hit = resolve_brand_from_device_tags(format_tags if isinstance(format_tags, dict) else {})
    if format_hit:
        return format_hit

    if isinstance(format_tags, dict):
        metadata_values.extend([str(v) for v in format_tags.values()])
        for brand_name, keys in BRAND_METADATA_KEYS.items():
            for key in keys:
                value = format_tags.get(key)
                if value and brand_name.lower() in str(value).lower():
                    return brand_name, "metadata_tag"

    for stream in streams:
        tags = stream.get("tags", {})
        if not isinstance(tags, dict):
            continue
        stream_hit = resolve_brand_from_device_tags(tags)
        if stream_hit:
            return stream_hit
        metadata_values.extend([str(v) for v in tags.values()])
        for brand_name, keys in BRAND_METADATA_KEYS.items():
            for key in keys:
                value = tags.get(key)
                if value and brand_name.lower() in str(value).lower():
                    return brand_name, "metadata_tag"

    combined = " ".join(metadata_values)
    if detect_sony_from_metadata_text(combined):
        return "Sony", "metadata_text"

    brand = detect_brand_from_text(combined)
    if brand:
        return brand, "metadata_text"

    return None


def detect_video_brand(file_path: Path, ff_data: Dict) -> BrandDetectionResult:
    """
    Resolve camera brand for a video file with ordered fallbacks and failure reasons.
    """
    streams = ff_data.get("streams", []) if isinstance(ff_data, dict) else []
    fmt = ff_data.get("format", {}) if isinstance(ff_data, dict) else {}
    format_tags = fmt.get("tags", {}) if isinstance(fmt, dict) else {}
    failure_steps: List[str] = []

    metadata_hit = detect_brand_from_metadata_tags(format_tags, streams)
    if metadata_hit:
        brand, method = metadata_hit
        return BrandDetectionResult(brand=brand, method=method)
    failure_steps.append("metadata: no manufacturer/model tags matched")

    if detect_sony_from_folder_structure(file_path):
        return BrandDetectionResult(brand="Sony", method="folder_structure")
    failure_steps.append("folder_structure: no M4ROOT/XDROOT/PRIVATE+CLIP layout")

    if detect_sony_from_filename(file_path):
        return BrandDetectionResult(brand="Sony", method="filename_pattern")
    failure_steps.append(f"filename_pattern: '{file_path.name}' does not match C####")

    folder_brand = detect_brand_from_folder(file_path)
    if folder_brand:
        return BrandDetectionResult(brand=folder_brand, method="folder_hint")
    failure_steps.append("folder_hint: no supported brand keywords in path")

    return BrandDetectionResult(
        brand="Unknown",
        method=None,
        reason="No supported brand indicators found (" + "; ".join(failure_steps) + ")",
    )


def detect_photo_brand(file_path: Path, format_tags: Dict) -> BrandDetectionResult:
    """Resolve camera brand for a photo file."""
    metadata_hit = detect_brand_from_metadata_tags(
        format_tags if isinstance(format_tags, dict) else {},
        [],
    )
    if metadata_hit:
        brand, method = metadata_hit
        return BrandDetectionResult(brand=brand, method=method)

    if isinstance(format_tags, dict):
        values = " ".join(str(v) for v in format_tags.values())
        if detect_sony_from_metadata_text(values):
            return BrandDetectionResult(brand="Sony", method="metadata_text")
        brand = detect_brand_from_text(values)
        if brand:
            return BrandDetectionResult(brand=brand, method="metadata_text")

    if detect_sony_from_folder_structure(file_path):
        return BrandDetectionResult(brand="Sony", method="folder_structure")

    if detect_sony_from_filename(file_path):
        return BrandDetectionResult(brand="Sony", method="filename_pattern")

    folder_brand = detect_brand_from_folder(file_path)
    if folder_brand:
        return BrandDetectionResult(brand=folder_brand, method="folder_hint")

    failure_steps = ["metadata: no manufacturer/model tags matched"]
    if not detect_sony_from_folder_structure(file_path):
        failure_steps.append("folder_structure: no Sony card layout")
    if not detect_sony_from_filename(file_path):
        failure_steps.append(f"filename_pattern: '{file_path.name}' does not match C####")
    if not detect_brand_from_folder(file_path):
        failure_steps.append("folder_hint: no supported brand keywords in path")

    return BrandDetectionResult(
        brand="Unknown",
        method=None,
        reason="No supported brand indicators found (" + "; ".join(failure_steps) + ")",
    )


def extract_video_metadata(
    file_path: Path,
) -> Tuple[dt.datetime, BrandDetectionResult, str, str, Optional[float], Optional[int], Optional[int]]:
    """
    Extract creation datetime, brand, frame-rate tag, and resolution tag from ffprobe.
    Falls back to filesystem modified time and folder-based brand detection.
    """
    ff_data = run_ffprobe_json(file_path)

    creation_dt = None
    exact_fps = None
    width = None
    height = None

    streams = ff_data.get("streams", []) if isinstance(ff_data, dict) else []
    fmt = ff_data.get("format", {}) if isinstance(ff_data, dict) else {}
    format_tags = fmt.get("tags", {}) if isinstance(fmt, dict) else {}

    # 1) Creation datetime from metadata first.
    creation_candidates = []
    for source_dict in (format_tags,):
        if isinstance(source_dict, dict):
            for key in ("creation_time", "com.apple.quicktime.creationdate", "date"):
                if key in source_dict:
                    creation_candidates.append(str(source_dict.get(key, "")))

    for stream in streams:
        tags = stream.get("tags", {})
        if isinstance(tags, dict):
            for key in ("creation_time", "com.apple.quicktime.creationdate", "date"):
                if key in tags:
                    creation_candidates.append(str(tags.get(key, "")))

    for text in creation_candidates:
        parsed = parse_ffprobe_datetime(text)
        if parsed:
            creation_dt = parsed
            break

    # 2) FPS from video stream.
    for stream in streams:
        if stream.get("codec_type") == "video":
            exact_fps = parse_ffprobe_fps(str(stream.get("avg_frame_rate", "")))
            if exact_fps is None:
                exact_fps = parse_ffprobe_fps(str(stream.get("r_frame_rate", "")))
            break

    frame_rate_category = categorize_frame_rate(exact_fps) or "30p"

    # 2b) Resolution from video stream.
    for stream in streams:
        if stream.get("codec_type") == "video":
            try:
                if stream.get("width") is not None:
                    width = int(stream.get("width"))
                if stream.get("height") is not None:
                    height = int(stream.get("height"))
            except (TypeError, ValueError):
                width = None
                height = None
            break

    resolution_category = categorize_resolution(width)

    brand_detection = detect_video_brand(file_path, ff_data)

    if creation_dt is None:
        creation_dt = fallback_file_datetime(file_path)

    return creation_dt, brand_detection, frame_rate_category, resolution_category, exact_fps, width, height


def extract_photo_metadata(file_path: Path) -> Tuple[dt.datetime, BrandDetectionResult]:
    """
    Photo metadata extraction strategy:
    - Try ffprobe format tags for creation and make.
    - Then folder-based brand fallback.
    - Then filesystem modified timestamp fallback.
    """
    ff_data = run_ffprobe_json(file_path)
    fmt = ff_data.get("format", {}) if isinstance(ff_data, dict) else {}
    format_tags = fmt.get("tags", {}) if isinstance(fmt, dict) else {}

    creation_dt = None
    for key in ("creation_time", "date", "com.apple.quicktime.creationdate"):
        parsed = parse_ffprobe_datetime(str(format_tags.get(key, "")))
        if parsed:
            creation_dt = parsed
            break

    brand_detection = detect_photo_brand(file_path, format_tags)

    if creation_dt is None:
        creation_dt = fallback_file_datetime(file_path)

    return creation_dt, brand_detection


def build_project_structure(project_root: Path) -> None:
    """
    Create required top-level folder tree for a new project.
    Brand/resolution/FPS and photo subfolders are created only when files are copied.
    """
    ensure_dir(project_root)
    for root, children in PROJECT_STRUCTURE.items():
        root_path = project_root / root
        ensure_dir(root_path)
        for child in children:
            ensure_dir(root_path / child)


def count_files_with_extensions(directory: Path, extensions: Iterable[str]) -> int:
    """Count files under a directory whose extension is in extensions."""
    if not directory.exists():
        return 0
    ext_set = {e.lower() for e in extensions}
    total = 0
    for root, _, files in os.walk(directory):
        for name in files:
            if Path(name).suffix.lower() in ext_set:
                total += 1
    return total


def scan_footage_inventory(project_root: Path) -> Tuple[Dict[str, bool], Dict[str, Dict[Tuple[str, str], int]], int]:
    """
    Scan 01_Footage for imported videos (any brand subfolder).
    Returns (brand_imported, brand_breakdown, total_video_count).
    brand_breakdown[brand][(resolution, fps)] = file_count
    """
    brand_imported: Dict[str, bool] = {}
    brand_breakdown: Dict[str, Dict[Tuple[str, str], int]] = {}
    total_videos = 0

    for _, brand, resolution, fps in iter_project_footage_videos(project_root):
        key = (resolution, fps)
        breakdown = brand_breakdown.setdefault(brand, {})
        breakdown[key] = breakdown.get(key, 0) + 1
        brand_imported[brand] = True
        total_videos += 1

    return brand_imported, brand_breakdown, total_videos


def scan_photo_inventory(project_root: Path) -> Dict[str, int]:
    """Scan 02_Photos and count RAW vs JPEG files for dashboard reporting."""
    photos_root = project_root / "02_Photos"
    counts = {"RAW": 0, "JPEG": 0}

    if not photos_root.is_dir():
        return counts

    for root, _, files in os.walk(photos_root):
        for name in files:
            ext = Path(name).suffix.lower()
            if ext in RAW_PHOTO_EXTENSIONS:
                counts["RAW"] += 1
            elif ext in JPEG_PHOTO_EXTENSIONS:
                counts["JPEG"] += 1

    return counts


def parse_shoot_date_mmdd_from_file(file_path: Path) -> str:
    """Derive MM-DD from output filename prefix (YYMMDD_) or file timestamp."""
    match = re.match(r"^(\d{6})_", file_path.stem)
    if match:
        try:
            parsed = dt.datetime.strptime(match.group(1), "%y%m%d")
            return parsed.strftime("%m-%d")
        except ValueError:
            pass
    return format_shoot_date_mmdd(fallback_file_datetime(file_path))


def scan_brand_photo_counts(project_root: Path) -> Dict[str, int]:
    """Count photo files grouped by brand folder under 02_Photos."""
    photos_root = project_root / "02_Photos"
    brand_counts: Dict[str, int] = {}
    if not photos_root.is_dir():
        return brand_counts

    for subdir in photos_root.iterdir():
        if not subdir.is_dir():
            continue
        name = subdir.name
        if name.upper() == "JPEG":
            brand_key = "Unknown"
        elif name.endswith("_RAW"):
            brand_key = name[: -len("_RAW")]
        elif name.endswith("_JPEG"):
            brand_key = name[: -len("_JPEG")]
        else:
            brand_key = name

        count = 0
        for root, _, files in os.walk(subdir):
            for filename in files:
                if Path(filename).suffix.lower() in PHOTO_EXTENSIONS:
                    count += 1
        if count:
            brand_counts[brand_key] = brand_counts.get(brand_key, 0) + count

    return brand_counts


def build_project_dated_video_specs(project_root: Path) -> Dict[Tuple[str, str, str], int]:
    """Build VIDEO SPECS rows from on-disk project footage (MM-DD | brand | spec)."""
    dated_specs: Dict[Tuple[str, str, str], int] = {}

    for file_path, brand, resolution, fps in iter_project_footage_videos(project_root):
        spec_label = format_video_spec_label(resolution, fps)
        date_label = parse_shoot_date_mmdd_from_file(file_path)
        key = (date_label, brand, spec_label)
        dated_specs[key] = dated_specs.get(key, 0) + 1

    return dated_specs


def build_project_dashboard_snapshot(project_root: Path, project_name: str) -> ProjectDashboardSnapshot:
    """Build dashboard data by scanning the current project folder on disk."""
    brand_imported, brand_breakdown, total_videos = scan_footage_inventory(project_root)
    photo_counts = scan_photo_inventory(project_root)

    video_by_format: Dict[Tuple[str, str], int] = {}
    for breakdown in brand_breakdown.values():
        for key, count in breakdown.items():
            video_by_format[key] = video_by_format.get(key, 0) + count

    photo_raw = photo_counts["RAW"]
    photo_jpeg = photo_counts["JPEG"]

    return ProjectDashboardSnapshot(
        project_name=project_name,
        updated_at=format_dashboard_timestamp(),
        brand_imported=brand_imported,
        brand_breakdown=brand_breakdown,
        video_by_format=video_by_format,
        photo_raw_count=photo_raw,
        photo_jpeg_count=photo_jpeg,
        total_videos=total_videos,
        total_photos=photo_raw + photo_jpeg,
    )


def format_dashboard_timestamp(when: Optional[dt.datetime] = None) -> str:
    """Format local timestamp for the import dashboard."""
    moment = when or dt.datetime.now(LOCAL_TZ)
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=LOCAL_TZ)
    else:
        moment = moment.astimezone(LOCAL_TZ)
    return moment.strftime("%Y-%m-%d %H:%M:%S")


def write_import_dashboard(
    project_root: Path,
    project_name: str,
    snapshot: Optional[ProjectDashboardSnapshot] = None,
) -> Path:
    """
    Regenerate ImportDashboard.txt from the current project folder contents.
    Always reflects on-disk state, not session history.
    """
    if snapshot is None:
        snapshot = build_project_dashboard_snapshot(project_root, project_name)
    dashboard_path = project_root / IMPORT_DASHBOARD_FILENAME

    lines: List[str] = [
        "=========================================",
        "Momentfix Import Dashboard",
        "==========================",
        "",
        "Project:",
        snapshot.project_name,
        "",
        "Last Updated:",
        snapshot.updated_at,
        "",
        "=========================================",
        "IMPORTED SOURCES",
        "================",
        "",
    ]

    brand_names = sorted(
        set(snapshot.brand_imported.keys()) | set(snapshot.brand_breakdown.keys()),
        key=str.lower,
    )
    if not brand_names:
        lines.append("(no brands detected)")
    for brand in brand_names:
        status = "YES" if snapshot.brand_imported.get(brand) else "NO"
        lines.append(f"{brand:<12} : {status}")

    lines.extend(
        [
            "",
            "=========================================",
            "VIDEOS",
            "======",
            "",
        ]
    )

    for brand in brand_names:
        lines.append(brand)
        lines.append("")
        breakdown = snapshot.brand_breakdown.get(brand, {})
        if breakdown:
            for (resolution, fps), count in sorted(breakdown.items()):
                lines.append(f"{resolution} / {fps} : {count} files")
        else:
            lines.append("No footage imported")
        lines.append("")

    lines.extend(
        [
            "=========================================",
            "PHOTOS",
            "======",
            "",
            f"RAW  : {snapshot.photo_raw_count} files",
            f"JPEG : {snapshot.photo_jpeg_count} files",
            "",
            "=========================================",
            "TOTAL",
            "=====",
            "",
            f"Video Files : {snapshot.total_videos}",
            f"Photo Files : {snapshot.total_photos}",
            "",
            "=========================================",
            "",
        ]
    )

    dashboard_path.write_text("\n".join(lines), encoding="utf-8")
    return dashboard_path


def validate_existing_project_structure(project_root: Path) -> None:
    """
    Verify an existing Momentfix project folder has the expected top-level layout.
    Raises ValueError when required folders are missing.
    """
    if not project_root.exists() or not project_root.is_dir():
        raise ValueError(f"Project folder does not exist or is not a directory:\n{project_root}")

    missing = [
        folder_name
        for folder_name in PROJECT_STRUCTURE
        if not (project_root / folder_name).is_dir()
    ]
    if missing:
        expected = ", ".join(PROJECT_STRUCTURE.keys())
        raise ValueError(
            "Selected folder is not a valid Momentfix project.\n"
            f"Missing folders: {', '.join(missing)}\n"
            f"Expected top-level folders: {expected}"
        )


def is_momentfix_project_root(project_root: Path) -> bool:
    """Return True when the folder matches the Momentfix project layout."""
    try:
        validate_existing_project_structure(project_root)
        return True
    except ValueError:
        return False


def resolve_momentfix_project_root(candidate: Path) -> Optional[Path]:
    """
    Resolve a user-selected folder to the actual Momentfix project root.
    Accepts either the project folder itself or a destination master folder
    that contains exactly one valid project child.
    """
    if not candidate.exists() or not candidate.is_dir():
        return None
    if is_momentfix_project_root(candidate):
        return candidate

    child_projects = discover_momentfix_projects(candidate)
    if len(child_projects) == 1:
        return child_projects[0]
    return None


def iter_project_footage_videos(
    project_root: Path,
) -> Iterable[Tuple[Path, str, str, str]]:
    """
    Yield (file_path, brand, resolution, fps) for every video under 01_Footage.
    Supports Momentfix's nested layout and tolerates missing intermediate folders.
    """
    footage_root = project_root / "01_Footage"
    if not footage_root.is_dir():
        return

    for file_path in footage_root.rglob("*"):
        if not file_path.is_file():
            continue
        if file_path.suffix.lower() not in VIDEO_EXTENSIONS:
            continue

        rel_parts = file_path.relative_to(footage_root).parts
        folder_parts = rel_parts[:-1]
        brand = folder_parts[0] if folder_parts else "Unknown"
        resolution = folder_parts[1] if len(folder_parts) >= 2 else "FHD"
        fps = folder_parts[2] if len(folder_parts) >= 3 else "30p"
        yield file_path, brand, resolution, fps


def choose_destination_subfolder(project_root: Path, info: MediaFileInfo) -> Path:
    """Resolve destination subfolder by media type, detected brand, and extension."""
    if info.media_type == "video":
        brand = normalize_brand_name(info.brand)
        resolution = info.resolution_category or "FHD"
        frame_rate = info.frame_rate_category or "30p"
        return project_root / "01_Footage" / brand / resolution / frame_rate

    # photos — brand-aware buckets (Canon .cr3 keeps legacy Canon_CR3 folder)
    brand = normalize_brand_name(info.brand)
    if info.extension == ".cr3" and brand == "Canon":
        return project_root / "02_Photos" / "Canon_CR3"
    if info.extension in RAW_PHOTO_EXTENSIONS:
        return project_root / "02_Photos" / f"{brand}_RAW"
    if brand != "Unknown":
        return project_root / "02_Photos" / f"{brand}_JPEG"
    return project_root / "02_Photos" / "JPEG"


def sanitize_filename_token(text: str, fallback: str = "Project", max_len: int = 48) -> str:
    """Strip filesystem-unsafe characters from a filename segment."""
    safe = re.sub(r'[\\/:*?"<>|]+', "_", str(text).strip()).strip(". ")
    if not safe:
        return fallback
    return safe[:max_len]


def sanitize_camera_roll(text: str, fallback: str = "A01") -> str:
    """Normalize camera roll ID for filename tokens (e.g. A01, B02)."""
    safe = re.sub(r'[\\/:*?"<>|\s]+', "", str(text).strip())
    if not safe:
        return fallback
    return safe[:8]


def strip_embedded_date_from_project_name(project_name: str, file_date_part: str) -> str:
    """
    Remove leading date tokens from project names to prevent YYMMDD duplication in filenames.
    Handles '260701_테스트', '260701테스트', and YYYYMMDD prefixes.
    """
    name = sanitize_filename_token(project_name)
    if not name:
        return "Project"

    if file_date_part and len(file_date_part) == 6:
        if name.startswith(f"{file_date_part}_"):
            name = name[len(file_date_part) + 1 :]
        elif name.startswith(file_date_part) and len(name) > 6:
            tail = name[6:]
            if tail.startswith("_"):
                name = tail[1:]
            elif tail and not tail[0].isdigit():
                name = tail

    match = PROJECT_DATE_PREFIX_RE.match(name)
    if match:
        remainder = name[match.end() :]
        name = remainder if remainder else "Project"

    return sanitize_filename_token(name) or "Project"


def format_brand_for_filename(brand: Optional[str]) -> str:
    """Render brand for filenames: Sony, Canon, Dji (first letter capitalized only)."""
    normalized = normalize_brand_name(brand)
    if normalized == "Unknown":
        return "Unknown"
    canonical = detect_brand_from_text(normalized) or normalized
    if len(canonical) == 1:
        return canonical.upper()
    return canonical[0].upper() + canonical[1:].lower()


def compress_resolution_fps(
    resolution_category: Optional[str],
    frame_rate_category: Optional[str],
) -> str:
    """Combine resolution and frame-rate tags: FHD+30p -> 1080p30, 4K+24p -> 4K24."""
    resolution = resolution_category or "FHD"
    frame_rate = frame_rate_category or "30p"
    fps_digits = re.sub(r"[^0-9]", "", frame_rate) or "30"
    if resolution == "FHD":
        return f"1080p{fps_digits}"
    if resolution == "4K":
        return f"4K{fps_digits}"
    return f"{resolution}{fps_digits}"


def build_base_filename(
    info: MediaFileInfo,
    project_name: str = "",
    camera_roll: str = "A01",
) -> str:
    """Build rename format: YYMMDD_Project_Roll-Brand_HHMMSS_ResFps.ext (video)."""
    date_part = info.creation_dt.strftime("%y%m%d")
    time_part = info.creation_dt.strftime("%H%M%S")
    brand_part = format_brand_for_filename(info.brand)
    project_part = strip_embedded_date_from_project_name(project_name, date_part)
    roll_part = sanitize_camera_roll(camera_roll)

    if info.media_type == "video":
        res_fps_part = compress_resolution_fps(info.resolution_category, info.frame_rate_category)
        return f"{date_part}_{project_part}_{roll_part}-{brand_part}_{time_part}_{res_fps_part}{info.extension}"

    # Photos keep the existing compact pattern (footage uses the global production format).
    return f"{date_part}_{time_part}_{brand_part}_IMG{info.extension}"


def make_unique_destination(dest_dir: Path, preferred_name: str) -> Path:
    """
    Duplicate protection:
      original.ext
      original_001.ext
      original_002.ext
    """
    stem = Path(preferred_name).stem
    ext = Path(preferred_name).suffix
    candidate = dest_dir / preferred_name
    if not candidate.exists():
        return candidate

    index = 1
    while True:
        candidate = dest_dir / f"{stem}_{index:03d}{ext}"
        if not candidate.exists():
            return candidate
        index += 1


def copy_mode_label(verify_copy: bool) -> str:
    """Return user-facing copy mode label for status and progress UI."""
    mode = COPY_MODE_VERIFIED if verify_copy else COPY_MODE_FAST
    return COPY_MODE_LABELS[mode]


def copy_media_file(
    source_path: Path,
    destination_path: Path,
    *,
    verify_copy: bool,
) -> Tuple[bool, str]:
    """Copy with metadata preservation; optional MD5 verification."""
    try:
        shutil.copy2(source_path, destination_path)
        if not verify_copy:
            return True, "Copied (fast copy)"
        src_md5 = compute_md5(source_path)
        dst_md5 = compute_md5(destination_path)
        if src_md5 != dst_md5:
            try:
                destination_path.unlink(missing_ok=True)
            except Exception:
                pass
            return False, "MD5 mismatch after copy"
        return True, "Copied and verified"
    except Exception as exc:
        return False, f"Copy failed: {exc}"


def copy_with_verification(source_path: Path, destination_path: Path) -> Tuple[bool, str]:
    """Copy with metadata preservation and MD5 verification."""
    return copy_media_file(source_path, destination_path, verify_copy=True)


# -----------------------------
# Organizer core engine
# -----------------------------

class MediaOrganizer:
    """Core organizer service, isolated from GUI for maintainability."""

    def __init__(
        self,
        config: OrganizerConfig,
        progress_callback,
        status_callback,
        stop_event: threading.Event,
        dashboard_snapshot_callback=None,
        preloaded_files: Optional[List[MediaFileInfo]] = None,
    ) -> None:
        self.config = config
        self.progress_callback = progress_callback
        self.status_callback = status_callback
        self.stop_event = stop_event
        self.dashboard_snapshot_callback = dashboard_snapshot_callback
        self.preloaded_files = preloaded_files

        self.project_root = self.config.project_root
        self.log_path = self.project_root / "08_Logs" / "organizer_log.txt"
        self.logger = self._build_logger()

    def _build_logger(self) -> logging.Logger:
        ensure_dir(self.project_root / "08_Logs")
        logger = logging.getLogger(f"momentfix_organizer_{id(self)}")
        logger.setLevel(logging.INFO)
        logger.handlers.clear()

        file_handler = logging.FileHandler(self.log_path, mode="a", encoding="utf-8")
        formatter = logging.Formatter(
            fmt="%(asctime)s [%(levelname)s] %(message)s",
            datefmt="%Y-%m-%d %H:%M:%S",
        )
        file_handler.setFormatter(formatter)
        logger.addHandler(file_handler)
        return logger

    def run(self) -> None:
        start = time.time()
        self.logger.info("==== Organizer started ====")
        self.logger.info("Project Mode: %s", PROJECT_MODE_LABELS[self.config.project_mode])
        self.logger.info("Selected Project Path: %s", self.project_root)
        self.logger.info("Project: %s", self.config.project_name)
        self.logger.info("Source: %s", self.config.source_dir)
        if self.config.project_mode == PROJECT_MODE_CREATE_NEW:
            self.logger.info("Destination root: %s", self.config.destination_root)
        self.logger.info("Date range: %s to %s", self.config.start_date, self.config.end_date)
        self.logger.info("Max workers: %d", self.config.max_workers)
        self.logger.info("Copy mode: %s", copy_mode_label(self.config.verify_copy))

        imported_count = 0
        try:
            if self.config.project_mode == PROJECT_MODE_CREATE_NEW:
                build_project_structure(self.project_root)
            else:
                validate_existing_project_structure(self.project_root)

            if self.preloaded_files is not None:
                filtered = list(self.preloaded_files)
                self.logger.info("Using cached media pool: %d files", len(filtered))
                if not filtered:
                    self.status_callback("No cached files matched the selected date range.")
                    self.logger.info("Cached pool empty; exiting.")
                    self.logger.info("Imported Files Count: 0")
                    return

                mode_label = copy_mode_label(self.config.verify_copy)
                self.status_callback(
                    f"[{mode_label}] Copying {len(filtered)} files "
                    f"({format_data_size(sum_media_pool_bytes(filtered))}) from cache..."
                )
                self.progress_callback(0.0)
                imported_count = self.copy_files_multithreaded(
                    filtered,
                    progress_start=0.0,
                    progress_span=1.0,
                )
            else:
                media_files = self.scan_media_files()
                total = len(media_files)
                self.logger.info("Scanned media files count: %d", total)

                if total == 0:
                    self.status_callback("No media files found in source.")
                    self.logger.info("No media files found; exiting.")
                    self.logger.info("Imported Files Count: 0")
                    return

                self.status_callback(f"Found {total} files. Extracting metadata...")
                prepared = self.prepare_file_info(media_files)
                if self.stop_event.is_set():
                    self.logger.warning("Process interrupted by user during metadata preparation.")
                    return

                filtered = self.filter_by_date(prepared)
                self.logger.info("Files after date filtering: %d", len(filtered))
                if not filtered:
                    self.status_callback("No files matched selected date range.")
                    self.logger.info("No files in date range; exiting.")
                    self.logger.info("Imported Files Count: 0")
                    return

                imported_count = self.copy_files_multithreaded(filtered)

            elapsed = time.time() - start
            self.status_callback(f"Completed in {elapsed:.1f}s. Log: {self.log_path}")
            self.logger.info("Imported Files Count: %d", imported_count)
            self.logger.info("Completed in %.2f seconds", elapsed)
        except Exception as exc:
            self.logger.exception("Fatal error: %s", exc)
            self.status_callback(f"Fatal error: {exc}")
            raise
        finally:
            self.refresh_import_dashboard()
            self.logger.info("==== Organizer finished ====")

    def refresh_import_dashboard(self) -> Optional[ProjectDashboardSnapshot]:
        """Regenerate ImportDashboard.txt and return the dashboard snapshot."""
        if not self.project_root.is_dir():
            return None
        try:
            snapshot = build_project_dashboard_snapshot(self.project_root, self.config.project_name)
            write_import_dashboard(self.project_root, self.config.project_name, snapshot=snapshot)
            self.logger.info(
                "Import dashboard updated: %s",
                self.project_root / IMPORT_DASHBOARD_FILENAME,
            )
            if self.dashboard_snapshot_callback is not None:
                self.dashboard_snapshot_callback(snapshot)
            return snapshot
        except Exception as exc:
            self.logger.warning("Failed to update import dashboard: %s", exc)
            return None

    def scan_media_files(self) -> List[Path]:
        """Scan source using priority folders, whitelist, and cache exclusions."""
        if self.stop_event.is_set():
            return []
        return list_source_media_files(self.config.source_dir)

    def prepare_file_info(self, media_files: Iterable[Path]) -> List[MediaFileInfo]:
        """Build normalized metadata list for all media files."""
        result: List[MediaFileInfo] = []
        media_list = list(media_files)
        total = len(media_list)

        for idx, path in enumerate(media_list, start=1):
            if self.stop_event.is_set():
                break
            ext = path.suffix.lower()
            try:
                if ext in VIDEO_EXTENSIONS:
                    creation_dt, brand_detection, fps_cat, resolution_cat, exact_fps, width, height = (
                        extract_video_metadata(path)
                    )
                    info = MediaFileInfo(
                        source_path=path,
                        media_type="video",
                        extension=ext,
                        creation_dt=creation_dt,
                        brand=normalize_brand_name(brand_detection.brand),
                        brand_detection_method=brand_detection.method,
                        brand_detection_reason=brand_detection.reason,
                        frame_rate_category=fps_cat,
                        resolution_category=resolution_cat,
                        exact_fps=exact_fps,
                        width=width,
                        height=height,
                        file_size_bytes=safe_file_size_bytes(path),
                    )
                else:
                    creation_dt, brand_detection = extract_photo_metadata(path)
                    info = MediaFileInfo(
                        source_path=path,
                        media_type="photo",
                        extension=ext,
                        creation_dt=creation_dt,
                        brand=normalize_brand_name(brand_detection.brand),
                        brand_detection_method=brand_detection.method,
                        brand_detection_reason=brand_detection.reason,
                        file_size_bytes=safe_file_size_bytes(path),
                    )

                result.append(info)
                self._log_import_detection(info)
                self.logger.info(
                    "Prepared: %s | type=%s brand=%s created=%s fps=%s fps_cat=%s res=%s width=%s height=%s",
                    path,
                    info.media_type,
                    info.brand,
                    info.creation_dt.isoformat(sep=" "),
                    info.exact_fps,
                    info.frame_rate_category,
                    info.resolution_category,
                    info.width,
                    info.height,
                )
            except Exception as exc:
                self.logger.exception("Metadata parse failed: %s (%s)", path, exc)

            # Metadata stage progress is 0-25%.
            self.progress_callback(0.25 * (idx / total))

        return result

    def _log_import_detection(self, info: MediaFileInfo) -> None:
        """Log per-file import details for brand and path diagnostics."""
        self.logger.info("File: %s", info.source_path.name)
        self.logger.info("Path: %s", info.source_path)
        self.logger.info("Detected Brand: %s", info.brand)
        if info.brand_detection_method:
            self.logger.info("Detection Method: %s", info.brand_detection_method)
        else:
            self.logger.info("Detection Method: (none)")
        if info.brand == "Unknown" and info.brand_detection_reason:
            self.logger.info("Reason: %s", info.brand_detection_reason)

    def filter_by_date(self, items: Iterable[MediaFileInfo]) -> List[MediaFileInfo]:
        """Filter files by inclusive date range."""
        filtered = []
        for item in items:
            day = item.creation_dt.date()
            if self.config.start_date <= day <= self.config.end_date:
                filtered.append(item)
        return filtered

    def copy_files_multithreaded(
        self,
        items: List[MediaFileInfo],
        *,
        progress_start: float = 0.25,
        progress_span: float = 0.75,
    ) -> int:
        """Copy files concurrently with integrity checks and progress updates. Returns success count."""
        total = len(items)
        completed = 0
        success_count = 0
        failure_count = 0

        total_bytes = sum_media_pool_bytes(items)
        size_label = format_data_size(total_bytes)
        mode_label = copy_mode_label(self.config.verify_copy)
        self.status_callback(f"[{mode_label}] Copying {total} files ({size_label})...")

        def work_one(info: MediaFileInfo) -> CopyTaskResult:
            started = time.time()
            if self.stop_event.is_set():
                return CopyTaskResult(
                    source_path=info.source_path,
                    destination_path=None,
                    success=False,
                    message="Cancelled",
                    elapsed_sec=0.0,
                )

            dest_sub = choose_destination_subfolder(self.project_root, info)
            ensure_dir(dest_sub)
            preferred_name = build_base_filename(
                info,
                self.config.project_name,
                self.config.camera_roll,
            )
            destination = make_unique_destination(dest_sub, preferred_name)
            ok, msg = copy_media_file(
                info.source_path,
                destination,
                verify_copy=self.config.verify_copy,
            )
            return CopyTaskResult(
                source_path=info.source_path,
                destination_path=destination if ok else None,
                success=ok,
                message=msg,
                elapsed_sec=time.time() - started,
            )

        with concurrent.futures.ThreadPoolExecutor(max_workers=self.config.max_workers) as executor:
            futures = [executor.submit(work_one, item) for item in items]
            for fut in concurrent.futures.as_completed(futures):
                if self.stop_event.is_set():
                    self.logger.warning("Stop requested during copy stage.")
                    break

                completed += 1
                try:
                    res = fut.result()
                except Exception as exc:
                    failure_count += 1
                    self.logger.exception("Worker crashed: %s", exc)
                    res = None

                if res is not None:
                    if res.success:
                        success_count += 1
                        self.logger.info(
                            "Copied: %s -> %s (%.2fs)",
                            res.source_path,
                            res.destination_path,
                            res.elapsed_sec,
                        )
                    else:
                        failure_count += 1
                        self.logger.error(
                            "Failed: %s | reason=%s (%.2fs)",
                            res.source_path,
                            res.message,
                            res.elapsed_sec,
                        )

                # Copy stage progress maps from 25-100%.
                copy_ratio = completed / total
                self.progress_callback(progress_start + progress_span * copy_ratio)
                self.status_callback(
                    f"Copying... {completed}/{total} | Success: {success_count} | Failed: {failure_count}"
                )

        self.logger.info("Copy stage finished. success=%d failure=%d total=%d", success_count, failure_count, total)
        return success_count


# -----------------------------
# GUI
# -----------------------------

# Momentfix dashboard theme (UI-only constants)
UI_BG_ROOT = "#0a0a0a"
UI_BG_SURFACE = "#121212"
UI_BG_CARD = "#1a1a1a"
UI_BG_INPUT = "#1e1e1e"
UI_BG_TERMINAL = "#0d0d0d"
UI_BORDER = "#2e2e2e"
UI_TEXT_PRIMARY = "#f2f2f2"
UI_TEXT_MUTED = "#8a8a8a"
UI_ACCENT = "#fdf686"
UI_ACCENT_TEXT = "#0a0a0a"
UI_ACCENT_HOVER = "#e8e070"
UI_MODE_TOGGLE_ACTIVE_TEXT = "#111111"
UI_MODE_TOGGLE_INACTIVE_BG = "#1e1e1e"
UI_MODE_TOGGLE_INACTIVE_TEXT = "#777777"
UI_MODE_TOGGLE_INACTIVE_HOVER = "#2a2a2a"
UI_SUCCESS = "#5cdb95"
UI_DANGER = "#ef4444"
UI_CORNER_RADIUS = 12
UI_BG_ROLL = "#1E1E24"
CAMERA_ROLL_PRESETS = ("A01", "B01", "C01", "A02", "B02", "S01", "S02", "S03")

SIDEBAR_IMPORT = "import"
SIDEBAR_PROJECTS = "projects"
SIDEBAR_DASHBOARD = "dashboard"
SIDEBAR_SETTINGS = "settings"

DASH_VIEW_PROJECT = "project"
DASH_VIEW_SOURCE = "source"

TAB_ORGANIZE = "organize"
TAB_REVIEW = "review"
TAB_ARCHIVE = "archive"


class OrganizerApp(ctk.CTk):
    """CustomTkinter desktop app wrapper."""

    def __init__(self) -> None:
        super().__init__()
        self.title(APP_TITLE)
        self.geometry("1320x860")
        self.minsize(1180, 760)

        ctk.set_appearance_mode("Dark")
        ctk.set_default_color_theme("dark-blue")
        self.configure(fg_color=UI_BG_ROOT)

        self._worker_thread: Optional[threading.Thread] = None
        self._stop_event = threading.Event()
        self._ui_queue: "queue.Queue[Tuple[str, object]]" = queue.Queue()
        self._active_sidebar = SIDEBAR_IMPORT
        self._active_tab = TAB_ORGANIZE
        self._last_dashboard_snapshot: Optional[ProjectDashboardSnapshot] = None
        self.detected_brands: List[str] = []
        self.detected_brand_stats: Dict[str, BrandPrescanStats] = {}
        self.detected_video_specs: Dict[str, int] = {}
        self.detected_brand_video_specs: Dict[Tuple[str, str, str], int] = {}
        self.valid_files_pool: List[MediaFileInfo] = []
        self.prescan_media_cache: List[MediaFileInfo] = []
        self._prescan_source_path: Optional[Path] = None
        self.dashboard_view_mode: str = DASH_VIEW_PROJECT
        self._last_project_snapshot: Optional[ProjectDashboardSnapshot] = None
        self._prescan_thread: Optional[threading.Thread] = None
        self.dash_brand_labels: Dict[str, ctk.CTkLabel] = {}
        self._nav_sidebar_widgets: Dict[str, Dict[str, object]] = {}
        self._nav_tab_widgets: Dict[str, Dict[str, object]] = {}
        self._page_frames: List[ctk.CTkFrame] = []
        self._brand_logo_ctk_image: Optional[ctk.CTkImage] = None

        self._apply_window_icon()
        self._build_ui()
        self.after_idle(self._refresh_dashboard_panel)
        self.after(100, self._poll_ui_queue)

    def _apply_window_icon(self) -> None:
        if not APP_ICON_PATH.is_file():
            return
        try:
            self.iconbitmap(default=str(APP_ICON_PATH))
        except tk.TclError:
            pass

    def _load_brand_logo_image(self, size: int = BRAND_LOGO_SIZE) -> Optional[ctk.CTkImage]:
        if not BRAND_LOGO_PATH.is_file():
            return None
        try:
            pil_image = Image.open(BRAND_LOGO_PATH)
            if pil_image.mode not in ("RGB", "RGBA"):
                pil_image = pil_image.convert("RGBA")
            if pil_image.size != (size, size):
                pil_image = pil_image.resize((size, size), Image.Resampling.LANCZOS)
            return ctk.CTkImage(
                light_image=pil_image,
                dark_image=pil_image,
                size=(size, size),
            )
        except OSError:
            return None

    def _ui_font(self, size: int = 12, weight: str = "normal", family: Optional[str] = None) -> ctk.CTkFont:
        return ctk.CTkFont(family=family, size=size, weight=weight)

    def _card_frame(self, parent, **kwargs) -> ctk.CTkFrame:
        defaults = {
            "fg_color": UI_BG_CARD,
            "corner_radius": UI_CORNER_RADIUS,
            "border_width": 1,
            "border_color": UI_BORDER,
        }
        defaults.update(kwargs)
        return ctk.CTkFrame(parent, **defaults)

    def _field_label(self, parent, text: str, **grid_kwargs) -> ctk.CTkLabel:
        label = ctk.CTkLabel(
            parent,
            text=text,
            font=self._ui_font(11),
            text_color=UI_TEXT_MUTED,
            anchor="w",
        )
        sticky = grid_kwargs.pop("sticky", "w")
        label.grid(sticky=sticky, **grid_kwargs)
        return label

    def _styled_entry(self, parent, **kwargs) -> ctk.CTkEntry:
        defaults = {
            "corner_radius": UI_CORNER_RADIUS,
            "fg_color": UI_BG_INPUT,
            "border_color": UI_BORDER,
            "border_width": 1,
            "text_color": UI_TEXT_PRIMARY,
        }
        defaults.update(kwargs)
        return ctk.CTkEntry(parent, **defaults)

    def _styled_camera_roll_option(self, parent, **kwargs) -> ctk.CTkOptionMenu:
        """Camera roll preset dropdown aligned with dark Momentfix form styling."""
        defaults = {
            "values": list(CAMERA_ROLL_PRESETS),
            "corner_radius": UI_CORNER_RADIUS,
            "fg_color": UI_BG_ROLL,
            "button_color": "#252530",
            "button_hover_color": UI_ACCENT_HOVER,
            "dropdown_fg_color": UI_BG_CARD,
            "dropdown_hover_color": "#333328",
            "text_color": "#ffffff",
            "font": self._ui_font(12),
            "height": 36,
        }
        defaults.update(kwargs)
        menu = ctk.CTkOptionMenu(parent, **defaults)
        menu.set("A01")
        return menu

    def _styled_button(
        self,
        parent,
        text: str,
        command=None,
        primary: bool = False,
        danger: bool = False,
        **kwargs,
    ) -> ctk.CTkButton:
        if primary:
            fg = UI_ACCENT
            hover = UI_ACCENT_HOVER
            txt = UI_ACCENT_TEXT
        elif danger:
            fg = "#2a1515"
            hover = "#3a1a1a"
            txt = UI_DANGER
        else:
            fg = UI_BG_INPUT
            hover = "#2a2a2a"
            txt = UI_TEXT_PRIMARY
        defaults = {
            "text": text,
            "command": command,
            "corner_radius": UI_CORNER_RADIUS,
            "fg_color": fg,
            "hover_color": hover,
            "text_color": txt,
            "border_width": 1,
            "border_color": UI_BORDER,
        }
        defaults.update(kwargs)
        return ctk.CTkButton(parent, **defaults)

    def _section_title(self, parent, text: str, accent: bool = False) -> ctk.CTkLabel:
        return ctk.CTkLabel(
            parent,
            text=text,
            font=self._ui_font(11, "bold"),
            text_color=UI_ACCENT if accent else UI_TEXT_MUTED,
            anchor="w",
        )

    def _create_date_field(self, parent, default: dt.date) -> ctk.CTkEntry:
        """Styled date entry with adjacent calendar popup trigger in one horizontal row."""
        group = ctk.CTkFrame(
            parent,
            fg_color=UI_BG_INPUT,
            corner_radius=UI_CORNER_RADIUS,
            border_width=1,
            border_color=UI_BORDER,
        )
        group.grid(row=1, column=0, sticky="ew")
        group.grid_columnconfigure(0, weight=1)
        group.grid_columnconfigure(1, weight=0)

        entry = ctk.CTkEntry(
            group,
            corner_radius=8,
            fg_color="transparent",
            border_width=0,
            text_color=UI_TEXT_PRIMARY,
            height=36,
        )
        entry.insert(0, default.isoformat())
        entry.grid(row=0, column=0, sticky="ew", padx=(10, 4), pady=5)

        ctk.CTkButton(
            group,
            text="📅",
            width=38,
            height=32,
            command=lambda: self._open_date_popup(entry),
            fg_color=UI_BG_CARD,
            hover_color="#2a2a2a",
            text_color="#ffffff",
            corner_radius=8,
            border_width=1,
            border_color=UI_BORDER,
            font=self._ui_font(14),
        ).grid(row=0, column=1, padx=(0, 5), pady=5, sticky="e")

        return entry

    def _open_date_popup(self, target_entry: ctk.CTkEntry) -> None:
        """Show a compact dark-themed calendar popup for date selection."""
        try:
            current = parse_date(target_entry.get())
        except Exception:
            current = dt.date.today()

        popup = ctk.CTkToplevel(self)
        popup.title("Select Date")
        popup.configure(fg_color=UI_BG_SURFACE)
        popup.geometry("340x390")
        popup.resizable(False, False)
        popup.transient(self)
        popup.grab_set()

        popup.update_idletasks()
        px = self.winfo_rootx() + (self.winfo_width() // 2) - 170
        py = self.winfo_rooty() + (self.winfo_height() // 2) - 195
        popup.geometry(f"340x390+{px}+{py}")

        ctk.CTkLabel(
            popup,
            text="SELECT DATE",
            font=self._ui_font(11, "bold"),
            text_color=UI_ACCENT,
        ).pack(anchor="w", padx=16, pady=(14, 8))

        cal_border = ctk.CTkFrame(
            popup,
            fg_color=UI_BG_INPUT,
            corner_radius=UI_CORNER_RADIUS,
            border_width=1,
            border_color=UI_BORDER,
        )
        cal_border.pack(fill="both", expand=True, padx=14, pady=(0, 10))

        cal_host = tk.Frame(cal_border, bg=UI_BG_INPUT, highlightthickness=0, bd=0)
        cal_host.pack(fill="both", expand=True, padx=6, pady=6)

        calendar = Calendar(
            cal_host,
            selectmode="day",
            year=current.year,
            month=current.month,
            day=current.day,
            date_pattern="yyyy-mm-dd",
            background=UI_BG_CARD,
            foreground=UI_TEXT_PRIMARY,
            headersbackground=UI_BG_SURFACE,
            headersforeground=UI_ACCENT,
            selectbackground=UI_ACCENT,
            selectforeground=UI_ACCENT_TEXT,
            normalbackground=UI_BG_INPUT,
            normalforeground=UI_TEXT_PRIMARY,
            weekendbackground=UI_BG_INPUT,
            weekendforeground=UI_TEXT_MUTED,
            bordercolor=UI_BORDER,
            othermonthforeground=UI_TEXT_MUTED,
            othermonthbackground=UI_BG_SURFACE,
            othermonthweforeground=UI_TEXT_MUTED,
            othermonthwebackground=UI_BG_SURFACE,
            disableddaybackground=UI_BG_SURFACE,
            disableddayforeground=UI_TEXT_MUTED,
        )
        calendar.pack(fill="both", expand=True)

        actions = ctk.CTkFrame(popup, fg_color="transparent")
        actions.pack(fill="x", padx=14, pady=(0, 14))
        actions.grid_columnconfigure((0, 1), weight=1)

        def apply_selected_date() -> None:
            target_entry.delete(0, "end")
            target_entry.insert(0, calendar.get_date())
            popup.destroy()
            if self.prescan_media_cache:
                self.dashboard_view_mode = DASH_VIEW_SOURCE
                self._rebuild_prescan_dashboard_from_cache()

        self._styled_button(actions, text="Cancel", command=popup.destroy).grid(
            row=0, column=0, sticky="ew", padx=(0, 6)
        )
        self._styled_button(
            actions,
            text="Apply",
            command=apply_selected_date,
            primary=True,
        ).grid(row=0, column=1, sticky="ew", padx=(6, 0))

    def _format_resolution_badges(self, stats: Optional[BrandPrescanStats]) -> str:
        if stats is None or not stats.video_spec_tags:
            if stats is None or not stats.resolution_tags:
                return "—"
            parts = [f"{tag} {count}" for tag, count in sorted(stats.resolution_tags.items())]
            return " · ".join(parts)
        parts = [
            f"{label} {count}"
            for label, count in sort_video_spec_items(stats.video_spec_tags)
        ]
        return " · ".join(parts)

    def _aggregate_video_spec_counts(
        self,
        snapshot: Optional[ProjectDashboardSnapshot] = None,
    ) -> Dict[str, int]:
        if snapshot and snapshot.video_by_format:
            specs: Dict[str, int] = {}
            for (resolution, fps), count in snapshot.video_by_format.items():
                label = format_video_spec_label(resolution, fps)
                specs[label] = specs.get(label, 0) + count
            return specs

        aggregated: Dict[str, int] = {}
        for stats in self.detected_brand_stats.values():
            for label, count in stats.video_spec_tags.items():
                aggregated[label] = aggregated.get(label, 0) + count
        return aggregated

    def _format_photos_summary(
        self,
        snapshot: Optional[ProjectDashboardSnapshot] = None,
    ) -> str:
        if snapshot is not None:
            return f"RAW {snapshot.photo_raw_count} · JPEG {snapshot.photo_jpeg_count}"
        photo_total = sum(entry.photo_count for entry in self.detected_brand_stats.values())
        if photo_total:
            return f"{photo_total} files"
        return "RAW 0 · JPEG 0"

    def _render_video_spec_list(
        self,
        *,
        dated_specs: Optional[Dict[Tuple[str, str, str], int]] = None,
        snapshot: Optional[ProjectDashboardSnapshot] = None,
    ) -> None:
        if not hasattr(self, "dash_video_spec_container"):
            return

        for child in self.dash_video_spec_container.winfo_children():
            child.destroy()

        rows: List[Tuple[str, str, str, int]] = []
        if dated_specs is not None:
            rows = sort_dated_video_spec_rows(dated_specs)
        elif snapshot is not None:
            fallback_specs: Dict[Tuple[str, str, str], int] = {}
            for brand, breakdown in snapshot.brand_breakdown.items():
                for (resolution, fps), count in breakdown.items():
                    spec = format_video_spec_label(resolution, fps)
                    fallback_specs[("--", brand, spec)] = fallback_specs.get(("--", brand, spec), 0) + count
            rows = sort_dated_video_spec_rows(fallback_specs)
        elif self.dashboard_view_mode == DASH_VIEW_SOURCE and self.detected_brand_video_specs:
            rows = sort_dated_video_spec_rows(self.detected_brand_video_specs)
        elif self.dashboard_view_mode == DASH_VIEW_SOURCE and self.valid_files_pool:
            rows = sort_dated_video_spec_rows(aggregate_dated_video_specs(self.valid_files_pool))

        if not rows:
            ctk.CTkLabel(
                self.dash_video_spec_container,
                text="No video specs detected",
                font=self._ui_font(11),
                text_color=UI_TEXT_MUTED,
                anchor="w",
            ).pack(anchor="w", padx=4, pady=4)
            return

        scroll = ctk.CTkScrollableFrame(
            self.dash_video_spec_container,
            fg_color="transparent",
            height=180,
        )
        scroll.pack(fill="both", expand=True, padx=2, pady=2)
        scroll.grid_columnconfigure(0, weight=1)

        for idx, (date_label, brand, spec, count) in enumerate(rows):
            row_frame = ctk.CTkFrame(
                scroll,
                fg_color=UI_BG_CARD,
                corner_radius=8,
                border_width=1,
                border_color=UI_BORDER,
            )
            row_frame.grid(row=idx, column=0, sticky="ew", pady=2)
            row_frame.grid_columnconfigure(0, weight=1, minsize=42)
            row_frame.grid_columnconfigure(1, weight=2, minsize=52)
            row_frame.grid_columnconfigure(2, weight=3)
            row_frame.grid_columnconfigure(3, weight=2, minsize=58)

            ctk.CTkLabel(
                row_frame,
                text=date_label,
                font=self._ui_font(10, "bold"),
                text_color=UI_TEXT_MUTED,
                anchor="w",
            ).grid(row=0, column=0, sticky="w", padx=(8, 4), pady=6)

            ctk.CTkLabel(
                row_frame,
                text=format_brand_for_filename(brand),
                font=self._ui_font(10, "bold"),
                text_color=UI_ACCENT,
                anchor="w",
            ).grid(row=0, column=1, sticky="w", padx=(0, 4), pady=6)

            ctk.CTkLabel(
                row_frame,
                text=spec,
                font=self._ui_font(10),
                text_color=UI_TEXT_PRIMARY,
                anchor="w",
            ).grid(row=0, column=2, sticky="w", padx=(0, 4), pady=6)

            count_text = f"{count} file" if count == 1 else f"{count} files"
            ctk.CTkLabel(
                row_frame,
                text=count_text,
                font=self._ui_font(10, "bold"),
                text_color=UI_TEXT_PRIMARY,
                anchor="e",
            ).grid(row=0, column=3, sticky="e", padx=(0, 8), pady=6)

    def _update_dashboard_stat_cards(
        self,
        snapshot: Optional[ProjectDashboardSnapshot] = None,
    ) -> None:
        if snapshot is not None:
            self.dash_video_total.configure(text=str(snapshot.total_videos))
            self.dash_photos_summary.configure(text=self._format_photos_summary(snapshot))
            target = self._resolve_dashboard_target()
            if target is not None:
                project_bytes = compute_project_media_bytes(target[0])
                self.dash_total_size.configure(text=format_data_size(project_bytes))
            else:
                self.dash_total_size.configure(text="—")
            return

        if self.dashboard_view_mode == DASH_VIEW_SOURCE:
            video_total = sum(entry.video_count for entry in self.detected_brand_stats.values())
            file_total = len(self.valid_files_pool)
            total_bytes = sum_media_pool_bytes(self.valid_files_pool)
            self.dash_video_total.configure(text=str(video_total))
            self.dash_photos_summary.configure(text=self._format_photos_summary())
            if file_total:
                self.dash_total_size.configure(
                    text=f"{format_data_size(total_bytes)} · {file_total} files"
                )
            else:
                self.dash_total_size.configure(text="0 B")
            return

        self.dash_video_total.configure(text="0")
        self.dash_photos_summary.configure(text="RAW 0 · JPEG 0")
        self.dash_total_size.configure(text="0 B")

    def _update_dashboard_view_tab_styles(self) -> None:
        is_project = self.dashboard_view_mode == DASH_VIEW_PROJECT
        self.dash_view_project_btn.configure(
            fg_color="#1a1a1a" if is_project else "#2a2a2a",
            hover_color="#252525" if is_project else "#333333",
            text_color=UI_ACCENT if is_project else UI_TEXT_MUTED,
            border_color=UI_ACCENT if is_project else UI_BORDER,
        )
        self.dash_view_source_btn.configure(
            fg_color="#1a1a1a" if not is_project else "#2a2a2a",
            hover_color="#252525" if not is_project else "#333333",
            text_color=UI_ACCENT if not is_project else UI_TEXT_MUTED,
            border_color=UI_ACCENT if not is_project else UI_BORDER,
        )

    def _set_dashboard_view_mode(self, mode: str) -> None:
        if mode not in (DASH_VIEW_PROJECT, DASH_VIEW_SOURCE):
            return
        self.dashboard_view_mode = mode
        self._refresh_dashboard_panel()

    def _refresh_dashboard_panel(self) -> None:
        """Render the full right dashboard from the active data source."""
        self._update_dashboard_view_tab_styles()
        if self.dashboard_view_mode == DASH_VIEW_PROJECT:
            self._refresh_project_library_view()
        else:
            self._refresh_source_sd_view()

    def _refresh_project_library_view(self) -> None:
        target = self._resolve_dashboard_target()
        if target is None:
            if (
                self.project_mode_var.get() == PROJECT_MODE_IMPORT_EXISTING
                and self.existing_project_entry.get().strip()
            ):
                self.dash_project_value.configure(text="Project folder not recognized")
            self._set_dashboard_empty()
            return

        project_root, project_name = target
        if not project_root.is_dir():
            self._set_dashboard_empty()
            return

        snapshot = build_project_dashboard_snapshot(project_root, project_name)
        self._last_project_snapshot = snapshot
        self._last_dashboard_snapshot = snapshot
        self.dash_project_value.configure(text=snapshot.project_name)
        self._render_project_sources_dashboard(snapshot, project_root)
        self._update_dashboard_stat_cards(snapshot)
        self._render_video_spec_list(
            dated_specs=build_project_dated_video_specs(project_root)
        )
        self.dash_updated.configure(text=snapshot.updated_at)
        self._sync_dashboard_full_view()

    def _refresh_source_sd_view(self) -> None:
        source_text = self.source_entry.get().strip()
        self.dash_project_value.configure(text=source_text or "No source selected")
        self._last_dashboard_snapshot = None

        if not self.valid_files_pool and not self.detected_brands:
            self._render_import_sources_cards([])
            self._update_dashboard_stat_cards()
            self._render_video_spec_list()
            self.dash_updated.configure(text="—")
            self._sync_dashboard_full_view()
            return

        self._render_prescan_sources_dashboard()
        self._update_dashboard_stat_cards()
        self._render_video_spec_list(dated_specs=self.detected_brand_video_specs)
        self.dash_updated.configure(text=format_dashboard_timestamp())
        self._sync_dashboard_full_view()

    def _render_project_sources_dashboard(
        self,
        snapshot: ProjectDashboardSnapshot,
        project_root: Path,
    ) -> None:
        brand_names = sorted(
            set(snapshot.brand_imported.keys()) | set(snapshot.brand_breakdown.keys()),
            key=str.lower,
        )
        if not brand_names:
            self._render_import_sources_cards([])
            return

        photo_by_brand = scan_brand_photo_counts(project_root)
        items: List[Tuple[str, str, int, int]] = []
        for brand in brand_names:
            breakdown = snapshot.brand_breakdown.get(brand, {})
            video_count = sum(breakdown.values())
            photo_count = photo_by_brand.get(brand, 0)
            items.append(("📂", brand, video_count, photo_count))
        self._render_import_sources_cards(items)

    def _render_import_sources_cards(
        self,
        brand_items: List[Tuple[str, str, int, int]],
    ) -> None:
        """Rebuild IMPORTED SOURCES cards: brand + video/photo counts only."""
        if not hasattr(self, "dash_sources_container"):
            return

        for child in self.dash_sources_container.winfo_children():
            child.destroy()
        self.dash_brand_labels.clear()

        if not brand_items:
            ctk.CTkLabel(
                self.dash_sources_container,
                text="No sources detected",
                font=self._ui_font(11),
                text_color=UI_TEXT_MUTED,
                anchor="w",
            ).grid(row=0, column=0, sticky="w", padx=4, pady=8)
            return

        columns = min(3, max(1, len(brand_items)))
        for col in range(columns):
            self.dash_sources_container.grid_columnconfigure(col, weight=1)

        for idx, (status_icon, brand, video_count, photo_count) in enumerate(brand_items):
            row_i = idx // columns
            col_i = idx % columns
            brand_card = self._card_frame(self.dash_sources_container, fg_color=UI_BG_CARD)
            brand_card.grid(
                row=row_i,
                column=col_i,
                sticky="nsew",
                padx=(0 if col_i == 0 else 4, 0 if col_i == columns - 1 else 4),
                pady=4,
            )

            title = ctk.CTkLabel(
                brand_card,
                text=f"{status_icon} {brand}",
                font=self._ui_font(12, "bold"),
                text_color=UI_TEXT_PRIMARY,
                anchor="w",
            )
            title.pack(fill="x", padx=10, pady=(10, 4))
            self.dash_brand_labels[brand] = title

            ctk.CTkLabel(
                brand_card,
                text=f"Video {video_count}",
                font=self._ui_font(10),
                text_color=UI_TEXT_MUTED,
                anchor="w",
            ).pack(fill="x", padx=10, pady=(0, 2))

            ctk.CTkLabel(
                brand_card,
                text=f"Photo {photo_count}",
                font=self._ui_font(10),
                text_color=UI_TEXT_MUTED,
                anchor="w",
            ).pack(fill="x", padx=10, pady=(0, 10))

    def _render_prescan_sources_dashboard(self, loading: bool = False) -> None:
        if not hasattr(self, "dash_sources_container"):
            return
        if loading:
            for child in self.dash_sources_container.winfo_children():
                child.destroy()
            ctk.CTkLabel(
                self.dash_sources_container,
                text="Scanning metadata...",
                font=self._ui_font(11),
                text_color=UI_ACCENT,
                anchor="w",
            ).grid(row=0, column=0, sticky="w", padx=4, pady=8)
            return

        if not self.detected_brands:
            self._render_import_sources_cards([])
            return

        items: List[Tuple[str, str, int, int]] = []
        for brand in self.detected_brands:
            stats = self.detected_brand_stats.get(brand)
            video_count = stats.video_count if stats else 0
            photo_count = stats.photo_count if stats else 0
            items.append(("💿", brand, video_count, photo_count))
        self._render_import_sources_cards(items)

    def _get_prescan_date_range(self) -> Tuple[dt.date, dt.date]:
        try:
            start = parse_date(self.start_date_entry.get())
            end = parse_date(self.end_date_entry.get())
        except Exception:
            start = end = dt.date.today()
        if start > end:
            start, end = end, start
        return start, end

    def _rebuild_prescan_dashboard_from_cache(self) -> None:
        """Re-filter cached metadata when Start/End Date changes without re-running ffprobe."""
        if not self.prescan_media_cache:
            return

        start_date, end_date = self._get_prescan_date_range()
        self.valid_files_pool = filter_media_by_date(self.prescan_media_cache, start_date, end_date)
        brands, stats, brand_specs = aggregate_prescan_stats(self.valid_files_pool)
        self.detected_brands = brands
        self.detected_brand_stats = stats
        self.detected_brand_video_specs = brand_specs
        self.detected_video_specs = {}
        for entry in stats.values():
            for label, count in entry.video_spec_tags.items():
                self.detected_video_specs[label] = self.detected_video_specs.get(label, 0) + count
        self.dashboard_view_mode = DASH_VIEW_SOURCE
        self._refresh_dashboard_panel()

    def _start_source_prescan(self, source_path: str) -> None:
        path = Path(source_path)
        if not path.is_dir():
            return
        if self._prescan_thread and self._prescan_thread.is_alive():
            return

        self._prescan_source_path = path
        self.dashboard_view_mode = DASH_VIEW_SOURCE
        self._update_dashboard_view_tab_styles()
        source_text = self.source_entry.get().strip()
        self.dash_project_value.configure(text=source_text or str(path))
        self._render_prescan_sources_dashboard(loading=True)
        self._append_log(f"Pre-scanning source metadata: {path}")

        def worker() -> None:
            try:
                start_date, end_date = self._get_prescan_date_range()
                full_cache, filtered_pool = prescan_source_media(path, start_date, end_date)
                brands, stats, brand_specs = aggregate_prescan_stats(filtered_pool)
                self._ui_queue.put(
                    ("prescan_done", (brands, stats, full_cache, filtered_pool, brand_specs))
                )
            except Exception as exc:
                self._ui_queue.put(("prescan_error", str(exc)))

        self._prescan_thread = threading.Thread(target=worker, daemon=True)
        self._prescan_thread.start()

    def _apply_prescan_result(
        self,
        brands: List[str],
        stats: Dict[str, BrandPrescanStats],
        full_cache: List[MediaFileInfo],
        filtered_pool: List[MediaFileInfo],
        brand_specs: Dict[Tuple[str, str, str], int],
    ) -> None:
        self.detected_brands = brands
        self.detected_brand_stats = stats
        self.prescan_media_cache = full_cache
        self.valid_files_pool = filtered_pool
        self.detected_brand_video_specs = brand_specs
        self.detected_video_specs = {}
        for entry in stats.values():
            for label, count in entry.video_spec_tags.items():
                self.detected_video_specs[label] = self.detected_video_specs.get(label, 0) + count
        self.dashboard_view_mode = DASH_VIEW_SOURCE
        self._refresh_dashboard_panel()
        if brands:
            brand_text = ", ".join(brands)
            self._append_log(
                f"Detected brands in date range: {brand_text} "
                f"({len(filtered_pool)} files, {format_data_size(sum_media_pool_bytes(filtered_pool))} cached)"
            )
        else:
            self._append_log("Pre-scan complete: no media files in selected date range.")

    def _select_project_mode(self, mode: ProjectMode) -> None:
        if self.project_mode_var.get() == mode:
            self._update_segmented_mode_styles()
            return
        self.project_mode_var.set(mode)
        self._update_segmented_mode_styles()
        self._on_project_mode_changed()

    def _update_segmented_mode_styles(self) -> None:
        if not hasattr(self, "create_new_mode_btn") or not hasattr(self, "import_existing_mode_btn"):
            return

        is_create_new = self.project_mode_var.get() == PROJECT_MODE_CREATE_NEW
        mode_tab_font = self._ui_font(13, "bold")

        active_style = {
            "fg_color": UI_ACCENT,
            "hover_color": UI_ACCENT_HOVER,
            "text_color": UI_MODE_TOGGLE_ACTIVE_TEXT,
            "border_color": UI_ACCENT,
            "border_width": 1,
            "font": mode_tab_font,
        }
        inactive_style = {
            "fg_color": UI_MODE_TOGGLE_INACTIVE_BG,
            "hover_color": UI_MODE_TOGGLE_INACTIVE_HOVER,
            "text_color": UI_MODE_TOGGLE_INACTIVE_TEXT,
            "border_color": UI_BORDER,
            "border_width": 1,
            "font": mode_tab_font,
        }

        self.create_new_mode_btn.configure(
            **(active_style if is_create_new else inactive_style)
        )
        self.import_existing_mode_btn.configure(
            **(inactive_style if is_create_new else active_style)
        )

    def _build_ui(self) -> None:
        """Dashboard shell: sidebar, top bar, page stack."""
        self.grid_columnconfigure(0, weight=0, minsize=196)
        self.grid_columnconfigure(1, weight=1)
        self.grid_rowconfigure(0, weight=1)

        self._build_sidebar()
        self._build_main_shell()

        self._navigate_to_current_view()
        self._on_project_mode_changed()

    def _register_page(self, frame: ctk.CTkFrame) -> ctk.CTkFrame:
        frame.grid(row=0, column=0, sticky="nsew")
        self._page_frames.append(frame)
        return frame

    def _show_page(self, page: ctk.CTkFrame) -> None:
        for frame in self._page_frames:
            frame.grid_remove()
        page.grid()

    def _on_sidebar_nav(self, key: str) -> None:
        self._active_sidebar = key
        if key == SIDEBAR_IMPORT:
            self._show_import_tab_page()
        elif key == SIDEBAR_PROJECTS:
            self._show_page(self.projects_page)
            self._refresh_projects_list()
        elif key == SIDEBAR_DASHBOARD:
            self._show_page(self.dashboard_page)
            self._refresh_dashboard_panel()
            self._sync_dashboard_full_view()
        elif key == SIDEBAR_SETTINGS:
            self._show_page(self.settings_page)
            self._refresh_settings_panel()
        self._update_sidebar_styles()
        self._update_tab_bar_visibility()

    def _on_tab_nav(self, key: str) -> None:
        if self._active_sidebar != SIDEBAR_IMPORT:
            self._active_sidebar = SIDEBAR_IMPORT
        self._active_tab = key
        self._show_import_tab_page()
        self._update_sidebar_styles()
        self._update_tab_bar_visibility()
        if key == TAB_REVIEW:
            self._refresh_review_panel()
        elif key == TAB_ARCHIVE:
            self._refresh_archive_panel()

    def _show_import_tab_page(self) -> None:
        if self._active_tab == TAB_ORGANIZE:
            self._show_page(self.organize_page)
        elif self._active_tab == TAB_REVIEW:
            self._show_page(self.review_page)
            self._refresh_review_panel()
        elif self._active_tab == TAB_ARCHIVE:
            self._show_page(self.archive_page)
            self._refresh_archive_panel()

    def _navigate_to_current_view(self) -> None:
        if self._active_sidebar == SIDEBAR_IMPORT:
            self._show_import_tab_page()
        elif self._active_sidebar == SIDEBAR_PROJECTS:
            self._show_page(self.projects_page)
            self._refresh_projects_list()
        elif self._active_sidebar == SIDEBAR_DASHBOARD:
            self._show_page(self.dashboard_page)
            self._refresh_dashboard_panel()
            self._sync_dashboard_full_view()
        elif self._active_sidebar == SIDEBAR_SETTINGS:
            self._show_page(self.settings_page)
            self._refresh_settings_panel()
        self._update_sidebar_styles()
        self._update_tab_bar_visibility()

    def _update_sidebar_styles(self) -> None:
        for key, widgets in self._nav_sidebar_widgets.items():
            active = key == self._active_sidebar
            bar = widgets["bar"]
            btn = widgets["btn"]
            if active:
                bar.configure(fg_color=UI_ACCENT)
                btn.configure(
                    fg_color="#1f1f1f",
                    text_color=UI_ACCENT,
                    font=self._ui_font(13, "bold"),
                )
            else:
                bar.configure(fg_color="transparent")
                btn.configure(
                    fg_color="transparent",
                    text_color=UI_TEXT_MUTED,
                    font=self._ui_font(13, "normal"),
                )

    def _update_tab_bar_visibility(self) -> None:
        tabs_enabled = self._active_sidebar == SIDEBAR_IMPORT
        for key, widgets in self._nav_tab_widgets.items():
            underline = widgets["underline"]
            btn = widgets["btn"]
            active = tabs_enabled and key == self._active_tab
            btn.configure(
                text_color=UI_ACCENT if active else UI_TEXT_MUTED,
                state="normal" if tabs_enabled else "disabled",
            )
            if active:
                underline.configure(fg_color=UI_ACCENT)
            else:
                underline.configure(fg_color="transparent")

    def _focus_activity_log(self) -> None:
        self._active_sidebar = SIDEBAR_IMPORT
        self._active_tab = TAB_ORGANIZE
        self._navigate_to_current_view()
        self._append_log("Notifications: see Activity Log below for import status.")

    def _open_settings_from_header(self) -> None:
        self._on_sidebar_nav(SIDEBAR_SETTINGS)

    def _build_sidebar(self) -> None:
        sidebar = ctk.CTkFrame(
            self,
            fg_color=UI_BG_SURFACE,
            corner_radius=0,
            border_width=0,
        )
        sidebar.grid(row=0, column=0, rowspan=2, sticky="nsew")
        sidebar.grid_columnconfigure(0, weight=1)

        logo_wrap = ctk.CTkFrame(sidebar, fg_color="transparent")
        logo_wrap.grid(row=0, column=0, sticky="ew", padx=16, pady=(20, 22))

        brand_row = ctk.CTkFrame(logo_wrap, fg_color="transparent")
        brand_row.pack(anchor="w", fill="x")

        self._brand_logo_ctk_image = self._load_brand_logo_image()
        logo_label_kwargs = {
            "width": BRAND_LOGO_SIZE,
            "height": BRAND_LOGO_SIZE,
        }
        if self._brand_logo_ctk_image is not None:
            logo_label_kwargs["text"] = ""
            logo_label_kwargs["image"] = self._brand_logo_ctk_image
        else:
            logo_label_kwargs["text"] = "MF"
            logo_label_kwargs["font"] = self._ui_font(14, "bold")
            logo_label_kwargs["text_color"] = UI_ACCENT
        self.brand_logo_label = ctk.CTkLabel(brand_row, **logo_label_kwargs)
        self.brand_logo_label.pack(side="left")

        brand_text_col = ctk.CTkFrame(brand_row, fg_color="transparent")
        brand_text_col.pack(side="left", padx=(10, 0))
        ctk.CTkLabel(
            brand_text_col,
            text="PIPELINE V2.4",
            font=self._ui_font(10),
            text_color=UI_TEXT_MUTED,
            anchor="w",
        ).pack(anchor="w", pady=(14, 0))

        nav_items = [
            (SIDEBAR_IMPORT, "Import"),
            (SIDEBAR_PROJECTS, "Projects"),
            (SIDEBAR_DASHBOARD, "Dashboard"),
            (SIDEBAR_SETTINGS, "Settings"),
        ]
        for idx, (key, label) in enumerate(nav_items, start=1):
            nav_row = ctk.CTkFrame(sidebar, fg_color="transparent", corner_radius=0)
            nav_row.grid(row=idx, column=0, sticky="ew", padx=8, pady=2)
            accent_bar = ctk.CTkFrame(nav_row, width=3, fg_color="transparent", corner_radius=2)
            accent_bar.pack(side="left", fill="y", padx=(0, 8))
            nav_btn = ctk.CTkButton(
                nav_row,
                text=label,
                anchor="w",
                command=lambda k=key: self._on_sidebar_nav(k),
                fg_color="transparent",
                hover_color="#1a1a1a",
                text_color=UI_TEXT_MUTED,
                corner_radius=UI_CORNER_RADIUS,
                height=40,
                font=self._ui_font(13, "normal"),
            )
            nav_btn.pack(side="left", fill="x", expand=True, padx=0, pady=0)
            self._nav_sidebar_widgets[key] = {"row": nav_row, "bar": accent_bar, "btn": nav_btn}

    def _build_main_shell(self) -> None:
        self.main_shell = ctk.CTkFrame(self, fg_color=UI_BG_ROOT, corner_radius=0)
        self.main_shell.grid(row=0, column=1, sticky="nsew", padx=(0, 12), pady=(12, 6))
        self.main_shell.grid_columnconfigure(0, weight=1)
        self.main_shell.grid_rowconfigure(1, weight=1)

        self._build_top_bar(self.main_shell)

        self.page_stack = ctk.CTkFrame(self.main_shell, fg_color="transparent")
        self.page_stack.grid(row=1, column=0, sticky="nsew", pady=(10, 0))
        self.page_stack.grid_columnconfigure(0, weight=1)
        self.page_stack.grid_rowconfigure(0, weight=1)

        self.organize_page = self._register_page(ctk.CTkFrame(self.page_stack, fg_color="transparent"))
        self.review_page = self._register_page(ctk.CTkFrame(self.page_stack, fg_color="transparent"))
        self.archive_page = self._register_page(ctk.CTkFrame(self.page_stack, fg_color="transparent"))
        self.projects_page = self._register_page(ctk.CTkFrame(self.page_stack, fg_color="transparent"))
        self.dashboard_page = self._register_page(ctk.CTkFrame(self.page_stack, fg_color="transparent"))
        self.settings_page = self._register_page(ctk.CTkFrame(self.page_stack, fg_color="transparent"))

        self._build_organize_page()
        self._build_review_page()
        self._build_archive_page()
        self._build_projects_page()
        self._build_dashboard_full_page()
        self._build_settings_page()

    def _build_organize_page(self) -> None:
        self.organize_page.grid_columnconfigure(0, weight=3, uniform="cols")
        self.organize_page.grid_columnconfigure(1, weight=2, uniform="cols")
        self.organize_page.grid_rowconfigure(0, weight=1)

        self.left_frame = ctk.CTkFrame(self.organize_page, fg_color="transparent")
        self.left_frame.grid(row=0, column=0, sticky="nsew", padx=(0, 8))
        self.left_frame.grid_columnconfigure(0, weight=1)
        self.left_frame.grid_rowconfigure(0, weight=0)
        self.left_frame.grid_rowconfigure(1, weight=1)

        self.right_frame = ctk.CTkFrame(self.organize_page, fg_color="transparent")
        self.right_frame.grid(row=0, column=1, sticky="nsew", padx=(8, 0))
        self.right_frame.grid_rowconfigure(0, weight=1)
        self.right_frame.grid_columnconfigure(0, weight=1)

        self._build_configuration_panel()
        self._build_activity_log(self.left_frame)
        self._build_dashboard_panel()

    def _build_top_bar(self, parent) -> None:
        top = ctk.CTkFrame(parent, fg_color=UI_BG_SURFACE, corner_radius=UI_CORNER_RADIUS)
        top.grid(row=0, column=0, sticky="ew")
        top.grid_columnconfigure(1, weight=1)

        title_block = ctk.CTkFrame(top, fg_color="transparent")
        title_block.grid(row=0, column=0, sticky="w", padx=18, pady=14)
        ctk.CTkLabel(
            title_block,
            text="Momentfix Studio",
            font=self._ui_font(16, "bold"),
            text_color=UI_TEXT_PRIMARY,
        ).pack(anchor="w")
        ctk.CTkLabel(
            title_block,
            text="MEDIA ORGANIZER",
            font=self._ui_font(10, "bold"),
            text_color=UI_TEXT_MUTED,
        ).pack(anchor="w", pady=(2, 0))

        tabs = ctk.CTkFrame(top, fg_color="transparent")
        tabs.grid(row=0, column=1)
        tab_defs = [
            (TAB_ORGANIZE, "ORGANIZE"),
            (TAB_REVIEW, "REVIEW"),
            (TAB_ARCHIVE, "ARCHIVE"),
        ]
        for key, tab_name in tab_defs:
            tab = ctk.CTkFrame(tabs, fg_color="transparent", corner_radius=0)
            tab.pack(side="left", padx=14)
            tab_btn = ctk.CTkButton(
                tab,
                text=tab_name,
                command=lambda k=key: self._on_tab_nav(k),
                fg_color="transparent",
                hover_color="#1a1a1a",
                text_color=UI_TEXT_MUTED,
                font=self._ui_font(11, "bold"),
                corner_radius=8,
                height=28,
                width=90,
            )
            tab_btn.pack()
            underline = ctk.CTkFrame(tab, height=2, fg_color="transparent", corner_radius=1)
            underline.pack(fill="x", pady=(6, 0))
            self._nav_tab_widgets[key] = {"frame": tab, "btn": tab_btn, "underline": underline}

        util = ctk.CTkFrame(top, fg_color="transparent")
        util.grid(row=0, column=2, sticky="e", padx=16, pady=14)
        ctk.CTkButton(
            util,
            text="🔔",
            width=36,
            height=36,
            command=self._focus_activity_log,
            fg_color="transparent",
            hover_color="#1a1a1a",
            text_color=UI_TEXT_MUTED,
            corner_radius=UI_CORNER_RADIUS,
        ).pack(side="left", padx=4)
        ctk.CTkButton(
            util,
            text="⚙",
            width=36,
            height=36,
            command=self._open_settings_from_header,
            fg_color="transparent",
            hover_color="#1a1a1a",
            text_color=UI_TEXT_MUTED,
            corner_radius=UI_CORNER_RADIUS,
        ).pack(side="left", padx=4)
        ctk.CTkLabel(
            util,
            text="●",
            font=self._ui_font(14),
            text_color=UI_ACCENT,
        ).pack(side="left", padx=6)

    def _build_configuration_panel(self) -> None:
        """Left panel top: configuration card with progress and controls."""
        parent = self.left_frame

        config_card = self._card_frame(parent)
        config_card.grid(row=0, column=0, sticky="new")
        config_card.grid_columnconfigure(0, weight=1)
        config_card.grid_columnconfigure(1, weight=1)
        config_card.grid_columnconfigure(2, weight=0, minsize=88)

        pad_x = 18
        row = 0

        self._section_title(config_card, "CONFIGURATION").grid(
            row=row, column=0, columnspan=3, sticky="w", padx=pad_x, pady=(14, 10)
        )
        row += 1

        mode_frame = ctk.CTkFrame(
            config_card,
            fg_color="#2a2a2a",
            corner_radius=UI_CORNER_RADIUS,
            border_width=1,
            border_color=UI_BORDER,
        )
        mode_frame.grid(row=row, column=0, columnspan=3, sticky="ew", padx=pad_x, pady=(0, 12))
        mode_frame.grid_columnconfigure((0, 1), weight=1, uniform="project_mode_tab")

        mode_tab_font = self._ui_font(13, "bold")
        mode_tab_height = 46

        self.project_mode_var = ctk.StringVar(value=PROJECT_MODE_CREATE_NEW)
        self.create_new_mode_btn = ctk.CTkButton(
            mode_frame,
            text="Create New Project",
            command=lambda: self._select_project_mode(PROJECT_MODE_CREATE_NEW),
            corner_radius=10,
            height=mode_tab_height,
            font=mode_tab_font,
            anchor="center",
            border_width=1,
        )
        self.create_new_mode_btn.grid(row=0, column=0, sticky="ew", padx=(5, 3), pady=5)
        self.import_existing_mode_btn = ctk.CTkButton(
            mode_frame,
            text="Import into Existing Project",
            command=lambda: self._select_project_mode(PROJECT_MODE_IMPORT_EXISTING),
            corner_radius=10,
            height=mode_tab_height,
            font=mode_tab_font,
            anchor="center",
            border_width=1,
        )
        self.import_existing_mode_btn.grid(row=0, column=1, sticky="ew", padx=(3, 5), pady=5)
        self._update_segmented_mode_styles()
        row += 1

        project_roll_frame = ctk.CTkFrame(config_card, fg_color="transparent")
        project_roll_frame.grid(row=row, column=0, columnspan=3, sticky="ew", padx=pad_x, pady=(0, 0))
        project_roll_frame.grid_columnconfigure(0, weight=7)
        project_roll_frame.grid_columnconfigure(1, weight=1, minsize=72)

        self.project_name_label = self._field_label(
            project_roll_frame, "Project Name", row=0, column=0, sticky="w", pady=(0, 4)
        )
        self.camera_roll_label = self._field_label(
            project_roll_frame, "Camera Roll", row=0, column=1, sticky="w", pady=(0, 4)
        )
        self.project_name_entry = self._styled_entry(
            project_roll_frame, placeholder_text="Project Name"
        )
        self.project_name_entry.grid(row=1, column=0, sticky="ew", padx=(0, 8), pady=(0, 10))
        self.camera_roll_option = self._styled_camera_roll_option(project_roll_frame)
        self.camera_roll_option.grid(row=1, column=1, sticky="ew", pady=(0, 10))
        row += 1

        self.destination_label = self._field_label(
            config_card, "Destination Master Folder", row=row, column=0, columnspan=3, padx=pad_x, pady=(0, 4)
        )
        row += 1
        self.destination_entry = self._styled_entry(
            config_card, placeholder_text="Destination master folder"
        )
        self.destination_entry.grid(row=row, column=0, columnspan=2, sticky="ew", padx=(pad_x, 8), pady=(0, 10))
        self.destination_browse_btn = self._styled_button(
            config_card, text="Browse", width=80, command=self._choose_destination
        )
        self.destination_browse_btn.grid(row=row, column=2, padx=(0, pad_x), pady=(0, 10))
        row += 1

        self.existing_project_label = self._field_label(
            config_card, "Existing Project Folder", row=row, column=0, columnspan=3, padx=pad_x, pady=(0, 4)
        )
        row += 1
        self.existing_project_entry = self._styled_entry(
            config_card,
            placeholder_text="Select existing project directory...",
        )
        self.existing_project_browse_btn = self._styled_button(
            config_card, text="Browse", width=80, command=self._choose_existing_project
        )
        self.existing_project_entry.grid(row=row, column=0, columnspan=2, sticky="ew", padx=(pad_x, 8), pady=(0, 10))
        self.existing_project_browse_btn.grid(row=row, column=2, padx=(0, pad_x), pady=(0, 10))
        row += 1

        self._field_label(
            config_card, "Source SD Card / Media Folder", row=row, column=0, columnspan=3, padx=pad_x, pady=(0, 4)
        )
        row += 1
        self.source_entry = self._styled_entry(config_card, placeholder_text="Select source folder")
        self.source_entry.grid(row=row, column=0, columnspan=2, sticky="ew", padx=(pad_x, 8), pady=(0, 10))
        self.source_browse_btn = self._styled_button(
            config_card, text="Browse", width=80, command=self._choose_source
        )
        self.source_browse_btn.grid(row=row, column=2, padx=(0, pad_x), pady=(0, 10))
        row += 1

        today_default = dt.date.today()
        start_default = today_default
        end_default = today_default

        dates_frame = ctk.CTkFrame(config_card, fg_color="transparent")
        dates_frame.grid(row=row, column=0, columnspan=3, sticky="ew", padx=pad_x, pady=(0, 10))
        dates_frame.grid_columnconfigure(0, weight=2)
        dates_frame.grid_columnconfigure(1, weight=2)
        dates_frame.grid_columnconfigure(2, weight=1)

        start_col = ctk.CTkFrame(dates_frame, fg_color="transparent")
        start_col.grid(row=0, column=0, sticky="ew", padx=(0, 8))
        start_col.grid_columnconfigure(0, weight=1)
        self._field_label(start_col, "Start Date", row=0, column=0, pady=(0, 6))
        self.start_date_entry = self._create_date_field(start_col, start_default)

        end_col = ctk.CTkFrame(dates_frame, fg_color="transparent")
        end_col.grid(row=0, column=1, sticky="ew", padx=(0, 8))
        end_col.grid_columnconfigure(0, weight=1)
        self._field_label(end_col, "End Date", row=0, column=0, pady=(0, 6))
        self.end_date_entry = self._create_date_field(end_col, end_default)

        thread_col = ctk.CTkFrame(dates_frame, fg_color="transparent")
        thread_col.grid(row=0, column=2, sticky="ew", padx=(6, 0))
        self._field_label(thread_col, "Copy Threads", row=0, column=0, pady=(0, 4))
        self.thread_option = ctk.CTkOptionMenu(
            thread_col,
            values=["2", "4", "6", "8"],
            corner_radius=UI_CORNER_RADIUS,
            fg_color=UI_BG_INPUT,
            button_color=UI_BG_CARD,
            button_hover_color="#2a2a2a",
            dropdown_fg_color=UI_BG_CARD,
            dropdown_hover_color="#2a2a2a",
            text_color=UI_TEXT_PRIMARY,
        )
        self.thread_option.set("4")
        self.thread_option.grid(row=1, column=0, sticky="ew")
        row += 1

        copy_mode_row = ctk.CTkFrame(config_card, fg_color="transparent")
        copy_mode_row.grid(row=row, column=0, columnspan=3, sticky="ew", padx=pad_x, pady=(0, 8))
        copy_mode_row.grid_columnconfigure(0, weight=1)

        self.verify_copy_var = tk.BooleanVar(value=False)
        self.verify_copy_switch = ctk.CTkSwitch(
            copy_mode_row,
            text="Verified Copy (MD5 integrity check)",
            variable=self.verify_copy_var,
            command=self._update_copy_mode_indicator,
            font=self._ui_font(11),
            text_color=UI_TEXT_PRIMARY,
            fg_color="#444444",
            progress_color=UI_ACCENT,
            button_color=UI_TEXT_MUTED,
            button_hover_color=UI_ACCENT,
        )
        self.verify_copy_switch.pack(anchor="w")
        row += 1

        progress_card = self._card_frame(config_card, fg_color=UI_BG_INPUT)
        progress_card.grid(row=row, column=0, columnspan=3, sticky="ew", padx=pad_x, pady=(6, 10))
        progress_card.grid_columnconfigure(0, weight=1)
        progress_card.grid_columnconfigure(1, weight=0)
        row += 1

        self.status_label = ctk.CTkLabel(
            progress_card,
            text="Ready.",
            font=self._ui_font(12),
            text_color=UI_TEXT_PRIMARY,
            anchor="w",
            justify="left",
        )
        self.status_label.grid(row=0, column=0, sticky="w", padx=14, pady=(12, 4))

        self.copy_mode_indicator = ctk.CTkLabel(
            progress_card,
            text="Copy Mode: Fast Copy",
            font=self._ui_font(10, "bold"),
            text_color=UI_ACCENT,
            anchor="e",
        )
        self.copy_mode_indicator.grid(row=0, column=1, sticky="e", padx=14, pady=(12, 4))
        self._update_copy_mode_indicator()

        self.progress = ctk.CTkProgressBar(
            progress_card,
            height=14,
            corner_radius=8,
            fg_color="#333333",
            progress_color=UI_ACCENT,
            border_width=0,
        )
        self.progress.set(0)
        self.progress.grid(row=1, column=0, sticky="ew", padx=14, pady=(0, 12))

        controls = ctk.CTkFrame(config_card, fg_color="transparent")
        controls.grid(row=row, column=0, columnspan=3, sticky="ew", padx=pad_x, pady=(0, 14))
        controls.grid_columnconfigure(0, weight=8)
        controls.grid_columnconfigure(1, weight=2)

        self.start_btn = self._styled_button(
            controls,
            text="▶  Start Organizing",
            command=self._start,
            primary=True,
            height=44,
            font=self._ui_font(14, "bold"),
        )
        self.start_btn.grid(row=0, column=0, padx=(0, 6), pady=4, sticky="ew")

        self.stop_btn = self._styled_button(
            controls,
            text="■",
            command=self._stop,
            state="disabled",
            danger=True,
            height=44,
            font=self._ui_font(16, "bold"),
        )
        self.stop_btn.grid(row=0, column=1, padx=(0, 0), pady=4, sticky="ew")

    def _build_activity_log(self, parent) -> None:
        """Left column bottom: compact terminal-style activity log."""
        self.log_outer = self._card_frame(
            parent,
            fg_color=UI_BG_SURFACE,
            corner_radius=UI_CORNER_RADIUS,
        )
        self.log_outer.grid(row=1, column=0, sticky="nsew", pady=(8, 0))
        self.log_outer.grid_columnconfigure(0, weight=1)
        self.log_outer.grid_rowconfigure(1, weight=1)

        log_header = ctk.CTkFrame(self.log_outer, fg_color="transparent")
        log_header.grid(row=0, column=0, sticky="ew", padx=12, pady=(8, 4))
        self._section_title(log_header, "ACTIVITY LOG", accent=True).pack(side="left")

        dots = ctk.CTkFrame(log_header, fg_color="transparent")
        dots.pack(side="right")
        for dot_color in (UI_DANGER, UI_ACCENT, UI_SUCCESS):
            ctk.CTkFrame(dots, width=10, height=10, fg_color=dot_color, corner_radius=5).pack(
                side="left", padx=3
            )

        terminal_wrap = ctk.CTkFrame(
            self.log_outer,
            fg_color=UI_BG_TERMINAL,
            corner_radius=UI_CORNER_RADIUS,
            border_width=1,
            border_color=UI_BORDER,
        )
        terminal_wrap.grid(row=1, column=0, sticky="nsew", padx=10, pady=(0, 10))
        terminal_wrap.grid_columnconfigure(0, weight=1)
        terminal_wrap.grid_rowconfigure(0, weight=1)

        self.log_text = ctk.CTkTextbox(
            terminal_wrap,
            wrap="word",
            fg_color=UI_BG_TERMINAL,
            text_color=UI_TEXT_PRIMARY,
            corner_radius=UI_CORNER_RADIUS,
            border_width=0,
            font=self._ui_font(11, family="Consolas"),
        )
        self.log_text.grid(row=0, column=0, sticky="nsew", padx=8, pady=8)
        self.log_text.insert("end", "Logs will appear here.\n")
        self.log_text.configure(state="disabled")

    def _build_dashboard_panel(self) -> None:
        """Right panel: full-height dashboard without scroll."""
        panel = self._card_frame(self.right_frame)
        panel.grid(row=0, column=0, sticky="nsew")
        panel.grid_columnconfigure(0, weight=1)
        panel.grid_rowconfigure(3, weight=1)

        dash_row = 0

        overview_card = self._card_frame(panel, fg_color=UI_BG_INPUT)
        overview_card.grid(row=dash_row, column=0, sticky="ew", padx=10, pady=(10, 6))
        overview_card.grid_columnconfigure(0, weight=1)
        self._section_title(overview_card, "PROJECT OVERVIEW", accent=True).grid(
            row=0, column=0, sticky="w", padx=12, pady=(10, 4)
        )

        view_switch = ctk.CTkFrame(overview_card, fg_color="transparent")
        view_switch.grid(row=1, column=0, sticky="ew", padx=10, pady=(0, 8))
        view_switch.grid_columnconfigure((0, 1), weight=1, uniform="dash_view_tab")

        dash_tab_font = self._ui_font(12, "bold")
        dash_tab_height = 36

        self.dash_view_project_btn = ctk.CTkButton(
            view_switch,
            text="View Project Library",
            command=lambda: self._set_dashboard_view_mode(DASH_VIEW_PROJECT),
            corner_radius=10,
            height=dash_tab_height,
            font=dash_tab_font,
            border_width=1,
            anchor="center",
        )
        self.dash_view_project_btn.grid(row=0, column=0, sticky="ew", padx=(0, 3))

        self.dash_view_source_btn = ctk.CTkButton(
            view_switch,
            text="View Source SD Card",
            command=lambda: self._set_dashboard_view_mode(DASH_VIEW_SOURCE),
            corner_radius=10,
            height=dash_tab_height,
            font=dash_tab_font,
            border_width=1,
            anchor="center",
        )
        self.dash_view_source_btn.grid(row=0, column=1, sticky="ew", padx=(3, 0))

        self.dash_project_value = ctk.CTkLabel(
            overview_card,
            text="—",
            anchor="w",
            justify="left",
            font=self._ui_font(14, "bold"),
            text_color=UI_TEXT_PRIMARY,
        )
        self.dash_project_value.grid(row=2, column=0, sticky="ew", padx=12, pady=(0, 10))
        self._update_dashboard_view_tab_styles()
        dash_row += 1

        sources_card = self._card_frame(panel, fg_color=UI_BG_INPUT)
        sources_card.grid(row=dash_row, column=0, sticky="ew", padx=10, pady=6)
        sources_card.grid_columnconfigure(0, weight=1)
        self._section_title(sources_card, "IMPORTED SOURCES", accent=True).grid(
            row=0, column=0, sticky="w", padx=12, pady=(10, 6)
        )

        self.dash_sources_container = ctk.CTkFrame(sources_card, fg_color="transparent")
        self.dash_sources_container.grid(row=1, column=0, sticky="ew", padx=10, pady=(0, 10))
        self._render_import_sources_cards([])
        dash_row += 1

        stats_row = ctk.CTkFrame(panel, fg_color="transparent")
        stats_row.grid(row=dash_row, column=0, sticky="ew", padx=10, pady=6)
        stats_row.grid_columnconfigure((0, 1, 2), weight=1)
        dash_row += 1

        for col_idx, (title, color, attr) in enumerate(
            [
                ("VIDEO", UI_SUCCESS, "dash_video_total"),
                ("PHOTOS (RAW/JPEG)", UI_ACCENT, "dash_photos_summary"),
                ("TOTAL SIZE", UI_TEXT_PRIMARY, "dash_total_size"),
            ]
        ):
            stat_card = self._card_frame(stats_row, fg_color=UI_BG_INPUT)
            stat_card.grid(
                row=0,
                column=col_idx,
                sticky="nsew",
                padx=(0 if col_idx == 0 else 4, 0 if col_idx == 2 else 0),
            )
            ctk.CTkLabel(
                stat_card,
                text=title,
                font=self._ui_font(9, "bold"),
                text_color=color,
            ).grid(row=0, column=0, sticky="w", padx=10, pady=(8, 2))
            value_label = ctk.CTkLabel(
                stat_card,
                text="0",
                anchor="w",
                font=self._ui_font(14, "bold"),
                text_color=UI_TEXT_PRIMARY,
            )
            value_label.grid(row=1, column=0, sticky="w", padx=10, pady=(0, 8))
            setattr(self, attr, value_label)

        self.dash_video_total.configure(text="0")
        self.dash_photos_summary.configure(text="RAW 0 · JPEG 0")
        self.dash_total_size.configure(text="0 B")

        spec_card = self._card_frame(panel, fg_color=UI_BG_INPUT)
        spec_card.grid(row=dash_row, column=0, sticky="nsew", padx=10, pady=(6, 6))
        spec_card.grid_columnconfigure(0, weight=1)
        spec_card.grid_rowconfigure(1, weight=1)
        self._section_title(spec_card, "VIDEO SPECS", accent=True).grid(
            row=0, column=0, sticky="w", padx=12, pady=(10, 6)
        )
        self.dash_video_spec_container = ctk.CTkFrame(spec_card, fg_color="transparent")
        self.dash_video_spec_container.grid(row=1, column=0, sticky="nsew", padx=12, pady=(0, 10))
        self._render_video_spec_list()
        dash_row += 1

        footer = ctk.CTkFrame(panel, fg_color="transparent")
        footer.grid(row=dash_row, column=0, sticky="ew", padx=10, pady=(0, 10))
        footer.grid_columnconfigure(0, weight=1)
        self._section_title(footer, "LAST UPDATED", accent=True).grid(
            row=0, column=0, sticky="w", pady=(0, 4)
        )
        self.dash_updated = ctk.CTkLabel(
            footer,
            text="—",
            anchor="w",
            font=self._ui_font(11),
            text_color=UI_TEXT_MUTED,
        )
        self.dash_updated.grid(row=1, column=0, sticky="w")

    def _build_review_page(self) -> None:
        self.review_page.grid_columnconfigure(0, weight=3, uniform="review")
        self.review_page.grid_columnconfigure(1, weight=2, uniform="review")
        self.review_page.grid_rowconfigure(0, weight=1)

        left = self._card_frame(self.review_page)
        left.grid(row=0, column=0, sticky="nsew", padx=(0, 8))
        left.grid_columnconfigure(0, weight=1)
        left.grid_rowconfigure(1, weight=1)

        self._section_title(left, "IMPORT DASHBOARD REVIEW", accent=True).grid(
            row=0, column=0, sticky="w", padx=16, pady=(14, 8)
        )
        self.review_dashboard_text = ctk.CTkTextbox(
            left,
            wrap="word",
            fg_color=UI_BG_TERMINAL,
            text_color=UI_TEXT_PRIMARY,
            corner_radius=UI_CORNER_RADIUS,
            border_width=1,
            border_color=UI_BORDER,
            font=self._ui_font(11, family="Consolas"),
        )
        self.review_dashboard_text.grid(row=1, column=0, sticky="nsew", padx=16, pady=(0, 12))

        review_actions = ctk.CTkFrame(left, fg_color="transparent")
        review_actions.grid(row=2, column=0, sticky="ew", padx=16, pady=(0, 14))
        review_actions.grid_columnconfigure((0, 1, 2), weight=1)
        self._styled_button(
            review_actions,
            text="Refresh",
            command=self._refresh_review_panel,
        ).grid(row=0, column=0, padx=(0, 6), sticky="ew")
        self._styled_button(
            review_actions,
            text="Open Project Folder",
            command=self._open_current_project_folder,
        ).grid(row=0, column=1, padx=6, sticky="ew")
        self._styled_button(
            review_actions,
            text="Open Dashboard File",
            command=self._open_import_dashboard_file,
        ).grid(row=0, column=2, padx=(6, 0), sticky="ew")

        right = self._card_frame(self.review_page)
        right.grid(row=0, column=1, sticky="nsew", padx=(8, 0))
        right.grid_columnconfigure(0, weight=1)
        right.grid_rowconfigure(1, weight=1)
        self._section_title(right, "LIVE PROJECT SUMMARY", accent=True).grid(
            row=0, column=0, sticky="w", padx=16, pady=(14, 8)
        )
        self.review_summary_text = ctk.CTkTextbox(
            right,
            wrap="word",
            fg_color=UI_BG_INPUT,
            text_color=UI_TEXT_PRIMARY,
            corner_radius=UI_CORNER_RADIUS,
            border_width=1,
            border_color=UI_BORDER,
            font=self._ui_font(11, family="Consolas"),
        )
        self.review_summary_text.grid(row=1, column=0, sticky="nsew", padx=16, pady=(0, 14))

    def _build_archive_page(self) -> None:
        self.archive_page.grid_columnconfigure(0, weight=1)
        self.archive_page.grid_rowconfigure(0, weight=1)

        card = self._card_frame(self.archive_page)
        card.grid(row=0, column=0, sticky="nsew")
        card.grid_columnconfigure(0, weight=1)
        card.grid_rowconfigure(1, weight=1)

        header = ctk.CTkFrame(card, fg_color="transparent")
        header.grid(row=0, column=0, sticky="ew", padx=16, pady=(14, 8))
        self._section_title(header, "PROJECT ARCHIVE & FOLDERS", accent=True).pack(side="left")
        self._styled_button(
            header,
            text="Refresh",
            width=100,
            command=self._refresh_archive_panel,
        ).pack(side="right")

        self.archive_structure_text = ctk.CTkTextbox(
            card,
            wrap="word",
            fg_color=UI_BG_TERMINAL,
            text_color=UI_TEXT_PRIMARY,
            corner_radius=UI_CORNER_RADIUS,
            border_width=1,
            border_color=UI_BORDER,
            font=self._ui_font(11, family="Consolas"),
        )
        self.archive_structure_text.grid(row=1, column=0, sticky="nsew", padx=16, pady=(0, 12))

        archive_actions = ctk.CTkFrame(card, fg_color="transparent")
        archive_actions.grid(row=2, column=0, sticky="ew", padx=16, pady=(0, 14))
        archive_actions.grid_columnconfigure((0, 1, 2, 3), weight=1)
        self._styled_button(
            archive_actions,
            text="Open 06_Export",
            command=lambda: self._open_project_subfolder("06_Export"),
        ).grid(row=0, column=0, padx=(0, 6), sticky="ew")
        self._styled_button(
            archive_actions,
            text="Open 08_Logs",
            command=lambda: self._open_project_subfolder("08_Logs"),
        ).grid(row=0, column=1, padx=6, sticky="ew")
        self._styled_button(
            archive_actions,
            text="Open Organizer Log",
            command=self._open_organizer_log_file,
        ).grid(row=0, column=2, padx=6, sticky="ew")
        self._styled_button(
            archive_actions,
            text="Open Project Root",
            command=self._open_current_project_folder,
        ).grid(row=0, column=3, padx=(6, 0), sticky="ew")

    def _build_projects_page(self) -> None:
        self.projects_page.grid_columnconfigure(0, weight=1)
        self.projects_page.grid_rowconfigure(1, weight=1)

        header = self._card_frame(self.projects_page)
        header.grid(row=0, column=0, sticky="ew", pady=(0, 8))
        header.grid_columnconfigure(1, weight=1)

        self._section_title(header, "PROJECT LIBRARY", accent=True).grid(
            row=0, column=0, sticky="w", padx=16, pady=14
        )
        self.projects_root_entry = self._styled_entry(
            header, placeholder_text="Select master folder to scan for projects"
        )
        self.projects_root_entry.grid(row=0, column=1, sticky="ew", padx=(0, 8), pady=14)
        self._styled_button(
            header,
            text="Browse",
            width=80,
            command=self._choose_projects_root,
        ).grid(row=0, column=2, padx=(0, 8), pady=14)
        self._styled_button(
            header,
            text="Scan",
            width=80,
            command=self._refresh_projects_list,
        ).grid(row=0, column=3, padx=(0, 16), pady=14)

        list_card = self._card_frame(self.projects_page)
        list_card.grid(row=1, column=0, sticky="nsew")
        list_card.grid_columnconfigure(0, weight=1)
        list_card.grid_rowconfigure(0, weight=1)

        self.projects_list_frame = ctk.CTkScrollableFrame(
            list_card,
            fg_color=UI_BG_INPUT,
            corner_radius=UI_CORNER_RADIUS,
            border_width=1,
            border_color=UI_BORDER,
            label_text="",
        )
        self.projects_list_frame.grid(row=0, column=0, sticky="nsew", padx=16, pady=16)
        self.projects_list_frame.grid_columnconfigure(0, weight=1)

    def _build_dashboard_full_page(self) -> None:
        self.dashboard_page.grid_columnconfigure(0, weight=1)
        self.dashboard_page.grid_rowconfigure(0, weight=1)

        card = self._card_frame(self.dashboard_page)
        card.grid(row=0, column=0, sticky="nsew")
        card.grid_columnconfigure(0, weight=1)
        card.grid_rowconfigure(2, weight=1)

        header = ctk.CTkFrame(card, fg_color="transparent")
        header.grid(row=0, column=0, sticky="ew", padx=16, pady=(14, 8))
        self._section_title(header, "FULL PROJECT DASHBOARD", accent=True).pack(side="left")
        self._styled_button(
            header,
            text="Refresh",
            width=100,
            command=self._refresh_dashboard_full_page,
        ).pack(side="right")

        stats_row = ctk.CTkFrame(card, fg_color="transparent")
        stats_row.grid(row=1, column=0, sticky="ew", padx=16, pady=8)
        stats_row.grid_columnconfigure((0, 1, 2), weight=1)

        proj_card = self._card_frame(stats_row, fg_color=UI_BG_INPUT)
        proj_card.grid(row=0, column=0, sticky="nsew", padx=(0, 6))
        ctk.CTkLabel(
            proj_card,
            text="PROJECT",
            font=self._ui_font(10, "bold"),
            text_color=UI_ACCENT,
        ).grid(row=0, column=0, sticky="w", padx=12, pady=(12, 4))
        self.dash_full_project_value = ctk.CTkLabel(
            proj_card,
            text="—",
            anchor="w",
            font=self._ui_font(16, "bold"),
            text_color=UI_TEXT_PRIMARY,
        )
        self.dash_full_project_value.grid(row=1, column=0, sticky="w", padx=12, pady=(0, 12))

        video_card = self._card_frame(stats_row, fg_color=UI_BG_INPUT)
        video_card.grid(row=0, column=1, sticky="nsew", padx=6)
        ctk.CTkLabel(
            video_card,
            text="VIDEO FILES",
            font=self._ui_font(10, "bold"),
            text_color=UI_SUCCESS,
        ).grid(row=0, column=0, sticky="w", padx=12, pady=(12, 4))
        self.dash_full_video_total = ctk.CTkLabel(
            video_card,
            text="0",
            anchor="w",
            font=self._ui_font(24, "bold"),
            text_color=UI_TEXT_PRIMARY,
        )
        self.dash_full_video_total.grid(row=1, column=0, sticky="w", padx=12, pady=(0, 12))

        photo_card = self._card_frame(stats_row, fg_color=UI_BG_INPUT)
        photo_card.grid(row=0, column=2, sticky="nsew", padx=(6, 0))
        ctk.CTkLabel(
            photo_card,
            text="PHOTO FILES",
            font=self._ui_font(10, "bold"),
            text_color=UI_ACCENT,
        ).grid(row=0, column=0, sticky="w", padx=12, pady=(12, 4))
        self.dash_full_photo_total = ctk.CTkLabel(
            photo_card,
            text="0",
            anchor="w",
            font=self._ui_font(24, "bold"),
            text_color=UI_TEXT_PRIMARY,
        )
        self.dash_full_photo_total.grid(row=1, column=0, sticky="w", padx=12, pady=(0, 12))

        self.dash_full_detail_text = ctk.CTkTextbox(
            card,
            wrap="word",
            fg_color=UI_BG_TERMINAL,
            text_color=UI_TEXT_PRIMARY,
            corner_radius=UI_CORNER_RADIUS,
            border_width=1,
            border_color=UI_BORDER,
            font=self._ui_font(11, family="Consolas"),
        )
        self.dash_full_detail_text.grid(row=2, column=0, sticky="nsew", padx=16, pady=(0, 16))

    def _build_settings_page(self) -> None:
        self.settings_page.grid_columnconfigure(0, weight=1)
        self.settings_page.grid_rowconfigure(0, weight=1)

        card = self._card_frame(self.settings_page)
        card.grid(row=0, column=0, sticky="nsew")
        card.grid_columnconfigure(0, weight=1)

        self._section_title(card, "SETTINGS", accent=True).grid(
            row=0, column=0, sticky="w", padx=18, pady=(16, 12)
        )

        info = self._card_frame(card, fg_color=UI_BG_INPUT)
        info.grid(row=1, column=0, sticky="ew", padx=18, pady=8)
        info.grid_columnconfigure(0, weight=1)

        self.settings_ffprobe_label = ctk.CTkLabel(
            info,
            text="ffprobe: checking...",
            anchor="w",
            font=self._ui_font(12),
            text_color=UI_TEXT_PRIMARY,
        )
        self.settings_ffprobe_label.grid(row=0, column=0, sticky="w", padx=14, pady=8)

        self.settings_timezone_label = ctk.CTkLabel(
            info,
            text=f"Timezone: {LOCAL_TZ}",
            anchor="w",
            font=self._ui_font(12),
            text_color=UI_TEXT_MUTED,
        )
        self.settings_timezone_label.grid(row=1, column=0, sticky="w", padx=14, pady=8)

        self.settings_threads_label = ctk.CTkLabel(
            info,
            text="Default copy threads: 4",
            anchor="w",
            font=self._ui_font(12),
            text_color=UI_TEXT_MUTED,
        )
        self.settings_threads_label.grid(row=2, column=0, sticky="w", padx=14, pady=8)

        self.settings_app_label = ctk.CTkLabel(
            info,
            text=f"Application: {APP_TITLE}",
            anchor="w",
            font=self._ui_font(12),
            text_color=UI_TEXT_MUTED,
        )
        self.settings_app_label.grid(row=3, column=0, sticky="w", padx=14, pady=(8, 12))

        actions = ctk.CTkFrame(card, fg_color="transparent")
        actions.grid(row=2, column=0, sticky="ew", padx=18, pady=8)
        actions.grid_columnconfigure((0, 1), weight=1)
        self._styled_button(
            actions,
            text="Open App Folder",
            command=self._open_app_folder,
        ).grid(row=0, column=0, padx=(0, 8), sticky="ew")
        self._styled_button(
            actions,
            text="Go to Import",
            command=lambda: self._on_sidebar_nav(SIDEBAR_IMPORT),
        ).grid(row=0, column=1, padx=(8, 0), sticky="ew")

    def _read_import_dashboard_text(self) -> str:
        target = self._resolve_dashboard_target()
        if target is None:
            return "No project selected.\nSelect a project in Import > ORGANIZE first."
        project_root, _ = target
        dashboard_path = project_root / IMPORT_DASHBOARD_FILENAME
        if dashboard_path.is_file():
            return dashboard_path.read_text(encoding="utf-8")
        return (
            "ImportDashboard.txt not found.\n"
            "Run an import or click Refresh after selecting a valid project."
        )

    def _format_snapshot_summary(self, snapshot: ProjectDashboardSnapshot) -> str:
        lines = [
            f"Project: {snapshot.project_name}",
            f"Last Updated: {snapshot.updated_at}",
            "",
            "Imported Sources:",
        ]
        for brand in sorted(snapshot.brand_imported.keys(), key=str.lower):
            status = "YES" if snapshot.brand_imported[brand] else "NO"
            lines.append(f"  {brand}: {status}")
        lines.extend(
            [
                "",
                f"Video Files: {snapshot.total_videos}",
                f"Photo Files: {snapshot.total_photos}",
                f"RAW: {snapshot.photo_raw_count}",
                f"JPEG: {snapshot.photo_jpeg_count}",
                "",
                "Video Breakdown:",
            ]
        )
        if snapshot.video_by_format:
            for (resolution, fps), count in sorted(snapshot.video_by_format.items()):
                lines.append(f"  {resolution} / {fps}: {count} files")
        else:
            lines.append("  (no video files)")
        return "\n".join(lines)

    def _sync_dashboard_full_view(self) -> None:
        if not hasattr(self, "dash_full_project_value"):
            return
        snapshot = self._last_dashboard_snapshot
        if snapshot is None:
            self.dash_full_project_value.configure(text="—")
            self.dash_full_video_total.configure(text="0")
            self.dash_full_photo_total.configure(text="0")
            self.dash_full_detail_text.delete("1.0", "end")
            self.dash_full_detail_text.insert("1.0", "No project data available.")
            return
        self.dash_full_project_value.configure(text=snapshot.project_name)
        self.dash_full_video_total.configure(text=str(snapshot.total_videos))
        self.dash_full_photo_total.configure(text=str(snapshot.total_photos))
        self.dash_full_detail_text.delete("1.0", "end")
        self.dash_full_detail_text.insert("1.0", self._format_snapshot_summary(snapshot))

    def _refresh_dashboard_full_page(self) -> None:
        self._refresh_dashboard_panel()
        self._sync_dashboard_full_view()

    def _refresh_review_panel(self) -> None:
        dashboard_text = self._read_import_dashboard_text()
        self.review_dashboard_text.delete("1.0", "end")
        self.review_dashboard_text.insert("1.0", dashboard_text)
        self.refresh_project_dashboard_panel()
        if self._last_dashboard_snapshot is not None:
            summary = self._format_snapshot_summary(self._last_dashboard_snapshot)
        else:
            summary = "No live project summary available."
        self.review_summary_text.delete("1.0", "end")
        self.review_summary_text.insert("1.0", summary)
        self._append_log("Review panel refreshed.")

    def _refresh_archive_panel(self) -> None:
        target = self._resolve_dashboard_target()
        lines: List[str] = []
        if target is None:
            lines.append("No project selected.")
            lines.append("Select a project in Import > ORGANIZE first.")
        else:
            project_root, project_name = target
            lines.append(f"Project: {project_name}")
            lines.append(f"Path: {project_root}")
            lines.append("")
            lines.append("Folder Inventory:")
            for folder_name in PROJECT_STRUCTURE:
                folder_path = project_root / folder_name
                if folder_path.is_dir():
                    file_count = count_files_in_tree(folder_path)
                    lines.append(f"  {folder_name}: {file_count} files")
                else:
                    lines.append(f"  {folder_name}: (missing)")
            dashboard_path = project_root / IMPORT_DASHBOARD_FILENAME
            log_path = project_root / "08_Logs" / "organizer_log.txt"
            lines.extend(
                [
                    "",
                    f"ImportDashboard.txt: {'found' if dashboard_path.is_file() else 'missing'}",
                    f"organizer_log.txt: {'found' if log_path.is_file() else 'missing'}",
                ]
            )
        self.archive_structure_text.delete("1.0", "end")
        self.archive_structure_text.insert("1.0", "\n".join(lines))
        self._append_log("Archive panel refreshed.")

    def _refresh_projects_list(self) -> None:
        for child in self.projects_list_frame.winfo_children():
            child.destroy()

        root_text = self.projects_root_entry.get().strip()
        if not root_text:
            ctk.CTkLabel(
                self.projects_list_frame,
                text="Select a master folder and click Scan.",
                text_color=UI_TEXT_MUTED,
                anchor="w",
            ).grid(row=0, column=0, sticky="w", pady=8)
            return

        root_path = Path(root_text)
        if not root_path.is_dir():
            ctk.CTkLabel(
                self.projects_list_frame,
                text="Master folder does not exist.",
                text_color=UI_DANGER,
                anchor="w",
            ).grid(row=0, column=0, sticky="w", pady=8)
            return

        projects = discover_momentfix_projects(root_path)
        if not projects:
            ctk.CTkLabel(
                self.projects_list_frame,
                text="No valid Momentfix projects found.",
                text_color=UI_TEXT_MUTED,
                anchor="w",
            ).grid(row=0, column=0, sticky="w", pady=8)
            return

        for idx, project_path in enumerate(projects):
            snapshot = build_project_dashboard_snapshot(project_path, project_path.name)
            row_card = self._card_frame(self.projects_list_frame, fg_color=UI_BG_CARD)
            row_card.grid(row=idx, column=0, sticky="ew", pady=4)
            row_card.grid_columnconfigure(0, weight=1)

            ctk.CTkLabel(
                row_card,
                text=project_path.name,
                font=self._ui_font(13, "bold"),
                text_color=UI_TEXT_PRIMARY,
                anchor="w",
            ).grid(row=0, column=0, sticky="w", padx=12, pady=(10, 2))
            ctk.CTkLabel(
                row_card,
                text=f"Videos: {snapshot.total_videos}  |  Photos: {snapshot.total_photos}",
                font=self._ui_font(11),
                text_color=UI_TEXT_MUTED,
                anchor="w",
            ).grid(row=1, column=0, sticky="w", padx=12, pady=(0, 10))

            actions = ctk.CTkFrame(row_card, fg_color="transparent")
            actions.grid(row=0, column=1, rowspan=2, padx=12, pady=8)
            self._styled_button(
                actions,
                text="Open",
                width=72,
                command=lambda p=project_path: self._open_project_from_list(p),
            ).pack(side="left", padx=(0, 6))
            self._styled_button(
                actions,
                text="Folder",
                width=72,
                command=lambda p=project_path: self._open_path_safe(p),
            ).pack(side="left")

        self._append_log(f"Scanned {len(projects)} project(s) in {root_path}.")

    def _refresh_settings_panel(self) -> None:
        ffprobe_path = resolve_ffprobe_path()
        if ffprobe_path:
            source_label = describe_ffprobe_source(ffprobe_path)
            self.settings_ffprobe_label.configure(
                text=f"ffprobe: OK [{source_label}] ({ffprobe_path})",
                text_color=UI_SUCCESS,
            )
        else:
            self.settings_ffprobe_label.configure(
                text=(
                    "ffprobe: NOT FOUND — add bin/ffprobe.exe to the app folder "
                    "or install FFmpeg (ffprobe on PATH)"
                ),
                text_color=UI_DANGER,
            )
        self.settings_threads_label.configure(
            text=f"Default copy threads: {self.thread_option.get()}"
        )

    def _open_project_from_list(self, project_path: Path) -> None:
        self.project_mode_var.set(PROJECT_MODE_IMPORT_EXISTING)
        self._on_project_mode_changed()
        self.existing_project_entry.delete(0, "end")
        self.existing_project_entry.insert(0, str(project_path))
        self._set_dashboard_view_mode(DASH_VIEW_PROJECT)
        self._active_sidebar = SIDEBAR_IMPORT
        self._active_tab = TAB_ORGANIZE
        self._navigate_to_current_view()
        self._append_log(f"Opened project for import: {project_path}")

    def _open_path_safe(self, path: Path) -> None:
        try:
            open_path_in_explorer(path)
        except Exception as exc:
            messagebox.showerror(APP_TITLE, f"Could not open path:\n{exc}")

    def _open_current_project_folder(self) -> None:
        target = self._resolve_dashboard_target()
        if target is None:
            messagebox.showwarning(APP_TITLE, "No project selected.")
            return
        self._open_path_safe(target[0])

    def _open_import_dashboard_file(self) -> None:
        target = self._resolve_dashboard_target()
        if target is None:
            messagebox.showwarning(APP_TITLE, "No project selected.")
            return
        dashboard_path = target[0] / IMPORT_DASHBOARD_FILENAME
        if not dashboard_path.is_file():
            messagebox.showwarning(APP_TITLE, "ImportDashboard.txt not found for this project.")
            return
        self._open_path_safe(dashboard_path)

    def _open_organizer_log_file(self) -> None:
        target = self._resolve_dashboard_target()
        if target is None:
            messagebox.showwarning(APP_TITLE, "No project selected.")
            return
        log_path = target[0] / "08_Logs" / "organizer_log.txt"
        if not log_path.is_file():
            messagebox.showwarning(APP_TITLE, "organizer_log.txt not found for this project.")
            return
        self._open_path_safe(log_path)

    def _open_project_subfolder(self, folder_name: str) -> None:
        target = self._resolve_dashboard_target()
        if target is None:
            messagebox.showwarning(APP_TITLE, "No project selected.")
            return
        subfolder = target[0] / folder_name
        if not subfolder.is_dir():
            messagebox.showwarning(APP_TITLE, f"Folder not found:\n{subfolder}")
            return
        self._open_path_safe(subfolder)

    def _open_app_folder(self) -> None:
        self._open_path_safe(application_base_dir())

    def _choose_projects_root(self) -> None:
        selected = filedialog.askdirectory(title="Select master folder to scan for projects")
        if selected:
            self.projects_root_entry.delete(0, "end")
            self.projects_root_entry.insert(0, selected)
            self._refresh_projects_list()

    def _sync_projects_root_from_destination(self) -> None:
        if hasattr(self, "projects_root_entry"):
            destination = self.destination_entry.get().strip()
            if destination and not self.projects_root_entry.get().strip():
                self.projects_root_entry.delete(0, "end")
                self.projects_root_entry.insert(0, destination)

    def _resolve_dashboard_target(self) -> Optional[Tuple[Path, str]]:
        """Return (project_root, project_name) when a valid on-disk project can be shown."""
        if self.project_mode_var.get() == PROJECT_MODE_IMPORT_EXISTING:
            path_text = self.existing_project_entry.get().strip()
            if not path_text:
                return None
            project_root = resolve_momentfix_project_root(Path(path_text))
            if project_root is None:
                return None
            return project_root, project_root.name

        destination = self.destination_entry.get().strip()
        project_name = self.project_name_entry.get().strip()
        safe_name = re.sub(r'[\\/:*?"<>|]+', "_", project_name).strip()
        if not destination or not safe_name:
            return None
        project_root = resolve_momentfix_project_root(Path(destination) / safe_name)
        if project_root is None:
            return None
        return project_root, project_root.name

    def refresh_project_dashboard_panel(self, snapshot: Optional[ProjectDashboardSnapshot] = None) -> None:
        """Refresh project library snapshot; UI updates only in project view mode."""
        if snapshot is None:
            target = self._resolve_dashboard_target()
            if target is None:
                if self.dashboard_view_mode == DASH_VIEW_PROJECT:
                    self._set_dashboard_empty()
                return
            project_root, project_name = target
            if not project_root.is_dir():
                if self.dashboard_view_mode == DASH_VIEW_PROJECT:
                    self._set_dashboard_empty()
                return
            snapshot = build_project_dashboard_snapshot(project_root, project_name)

        self._last_project_snapshot = snapshot
        self._last_dashboard_snapshot = snapshot
        if self.dashboard_view_mode == DASH_VIEW_PROJECT:
            self._apply_dashboard_snapshot(snapshot)

    def _set_dashboard_empty(self) -> None:
        self._update_dashboard_view_tab_styles()
        if self.dashboard_view_mode == DASH_VIEW_PROJECT:
            self._last_dashboard_snapshot = None
            self.dash_project_value.configure(text="—")
            self._render_import_sources_cards([])
            self._update_dashboard_stat_cards()
            self._render_video_spec_list(dated_specs={})
            self.dash_updated.configure(text="—")
        else:
            source_text = self.source_entry.get().strip()
            self.dash_project_value.configure(text=source_text or "No source selected")
            self._render_import_sources_cards([])
            self._update_dashboard_stat_cards()
            self._render_video_spec_list(dated_specs={})
            self.dash_updated.configure(text="—")
        self._sync_dashboard_full_view()

    def _apply_dashboard_snapshot(self, snapshot: ProjectDashboardSnapshot) -> None:
        self._last_project_snapshot = snapshot
        self._last_dashboard_snapshot = snapshot
        self.dashboard_view_mode = DASH_VIEW_PROJECT
        self._update_dashboard_view_tab_styles()
        self.dash_project_value.configure(text=snapshot.project_name)
        target = self._resolve_dashboard_target()
        if target is not None:
            self._render_project_sources_dashboard(snapshot, target[0])
            dated_specs = build_project_dated_video_specs(target[0])
        else:
            self._render_import_sources_cards([])
            dated_specs = {}
        self._update_dashboard_stat_cards(snapshot)
        self._render_video_spec_list(dated_specs=dated_specs)
        self.dash_updated.configure(text=snapshot.updated_at)
        self._sync_dashboard_full_view()
        if self._active_sidebar == SIDEBAR_IMPORT and self._active_tab == TAB_REVIEW:
            summary = self._format_snapshot_summary(snapshot)
            if hasattr(self, "review_summary_text"):
                self.review_summary_text.delete("1.0", "end")
                self.review_summary_text.insert("1.0", summary)

    def _on_project_mode_changed(self) -> None:
        """Toggle project target fields based on selected mode (separate grid rows)."""
        is_create_new = self.project_mode_var.get() == PROJECT_MODE_CREATE_NEW

        destination_widgets = (
            self.destination_label,
            self.destination_entry,
            self.destination_browse_btn,
        )
        existing_widgets = (
            self.existing_project_label,
            self.existing_project_entry,
            self.existing_project_browse_btn,
        )

        if is_create_new:
            self.project_name_label.grid()
            self.project_name_entry.grid()
            self.camera_roll_label.grid(row=0, column=1, sticky="w", pady=(0, 4))
            self.camera_roll_option.grid(row=1, column=1, sticky="ew", pady=(0, 10))
            for widget in destination_widgets:
                widget.grid()
            for widget in existing_widgets:
                widget.grid_remove()
        else:
            self.project_name_label.grid_remove()
            self.project_name_entry.grid_remove()
            self.camera_roll_label.grid(row=0, column=0, sticky="w", pady=(0, 4))
            self.camera_roll_option.grid(row=1, column=0, sticky="ew", pady=(0, 10))
            for widget in destination_widgets:
                widget.grid_remove()
            for widget in existing_widgets:
                widget.grid()

        self._set_dashboard_view_mode(DASH_VIEW_PROJECT)
        self._update_segmented_mode_styles()

    def _choose_source(self) -> None:
        selected = filedialog.askdirectory(title="Select source media folder")
        if selected:
            self.source_entry.delete(0, "end")
            self.source_entry.insert(0, selected)
            self.dashboard_view_mode = DASH_VIEW_SOURCE
            self._start_source_prescan(selected)

    def _choose_destination(self) -> None:
        selected = filedialog.askdirectory(title="Select destination master folder")
        if selected:
            self.destination_entry.delete(0, "end")
            self.destination_entry.insert(0, selected)
            self._sync_projects_root_from_destination()
            self._set_dashboard_view_mode(DASH_VIEW_PROJECT)

    def _choose_existing_project(self) -> None:
        selected = filedialog.askdirectory(title="Select existing project folder")
        if not selected:
            return

        selected_path = Path(selected)
        project_root = resolve_momentfix_project_root(selected_path)
        if project_root is None:
            messagebox.showwarning(
                APP_TITLE,
                "Could not find a valid Momentfix project folder.\n\n"
                "Select the project folder that contains 01_Footage, 02_Photos, etc.\n"
                "Or select a destination master folder with exactly one project inside.",
            )
            return

        self.project_mode_var.set(PROJECT_MODE_IMPORT_EXISTING)
        self.existing_project_entry.delete(0, "end")
        self.existing_project_entry.insert(0, str(project_root))
        if project_root != selected_path:
            self._append_log(
                f"Resolved project root: {project_root} (from selected folder {selected_path})"
            )
        self._on_project_mode_changed()
        self._append_log(f"Loaded existing project for dashboard: {project_root}")

    def _append_log(self, text: str) -> None:
        self.log_text.configure(state="normal")
        self.log_text.insert("end", text + "\n")
        self.log_text.see("end")
        self.log_text.configure(state="disabled")

    def _update_copy_mode_indicator(self) -> None:
        if not hasattr(self, "copy_mode_indicator"):
            return
        verify_copy = bool(self.verify_copy_var.get())
        mode_label = copy_mode_label(verify_copy)
        self.copy_mode_indicator.configure(text=f"Copy Mode: {mode_label}")

    def _set_status(self, text: str) -> None:
        self.status_label.configure(text=text)
        self._append_log(text)

    def _set_progress(self, ratio: float) -> None:
        ratio = max(0.0, min(1.0, ratio))
        self.progress.set(ratio)

    def _collect_config(self) -> OrganizerConfig:
        project_mode: ProjectMode = self.project_mode_var.get()  # type: ignore[assignment]
        source = self.source_entry.get().strip()
        start_date_text = self.start_date_entry.get().strip()
        end_date_text = self.end_date_entry.get().strip()

        if not source:
            raise ValueError("Source folder is required.")

        source_path = Path(source)
        if not source_path.exists() or not source_path.is_dir():
            raise ValueError("Source folder does not exist or is not a directory.")

        start_date = parse_date(start_date_text)
        end_date = parse_date(end_date_text)
        if start_date > end_date:
            raise ValueError("Start Date must be earlier than or equal to End Date.")

        max_workers = int(self.thread_option.get())
        camera_roll = sanitize_camera_roll(self.camera_roll_option.get())
        verify_copy = bool(self.verify_copy_var.get())

        if project_mode == PROJECT_MODE_CREATE_NEW:
            project_name = self.project_name_entry.get().strip()
            destination = self.destination_entry.get().strip()

            if not project_name:
                raise ValueError("Project Name is required.")
            if not destination:
                raise ValueError("Destination folder is required.")

            destination_path = Path(destination)
            if not destination_path.exists() or not destination_path.is_dir():
                raise ValueError("Destination folder does not exist or is not a directory.")

            safe_project_name = re.sub(r'[\\/:*?"<>|]+', "_", project_name).strip()
            if not safe_project_name:
                raise ValueError("Project Name is invalid after sanitization.")

            return OrganizerConfig(
                project_mode=PROJECT_MODE_CREATE_NEW,
                project_name=safe_project_name,
                source_dir=source_path,
                destination_root=destination_path,
                start_date=start_date,
                end_date=end_date,
                max_workers=max_workers,
                camera_roll=camera_roll,
                verify_copy=verify_copy,
            )

        existing_project = self.existing_project_entry.get().strip()
        if not existing_project:
            raise ValueError("Existing project folder is required.")

        existing_project_path = resolve_momentfix_project_root(Path(existing_project))
        if existing_project_path is None:
            raise ValueError(
                "Existing project folder is not a valid Momentfix project.\n"
                "Select the folder containing 01_Footage, 02_Photos, etc."
            )

        return OrganizerConfig(
            project_mode=PROJECT_MODE_IMPORT_EXISTING,
            project_name=existing_project_path.name,
            source_dir=source_path,
            destination_root=existing_project_path.parent,
            start_date=start_date,
            end_date=end_date,
            max_workers=max_workers,
            camera_roll=camera_roll,
            verify_copy=verify_copy,
            existing_project_path=existing_project_path,
        )

    def _start(self) -> None:
        if self._worker_thread and self._worker_thread.is_alive():
            messagebox.showwarning(APP_TITLE, "Organizer is already running.")
            return

        try:
            config = self._collect_config()
        except Exception as exc:
            messagebox.showerror(APP_TITLE, f"Invalid configuration:\n{exc}")
            return

        self._rebuild_prescan_dashboard_from_cache()
        if not self.valid_files_pool:
            messagebox.showwarning(
                APP_TITLE,
                "No files ready to import.\n"
                "Select a source folder and ensure files fall within Start/End Date.",
            )
            return

        # Quick ffprobe availability check before starting.
        if resolve_ffprobe_path() is None:
            messagebox.showerror(
                APP_TITLE,
                "ffprobe was not found.\n\n"
                "• Bundle: place ffprobe at bin/ffprobe.exe (recommended for portable .exe)\n"
                "• Or install FFmpeg and ensure ffprobe is available on system PATH",
            )
            return

        self._stop_event.clear()
        self._set_progress(0.0)
        self.start_btn.configure(state="disabled")
        self.stop_btn.configure(state="normal")
        self._update_copy_mode_indicator()
        self._set_status(
            f"Starting organizer... [{copy_mode_label(config.verify_copy)}]"
        )

        def progress_callback(value: float) -> None:
            self._ui_queue.put(("progress", value))

        def status_callback(text: str) -> None:
            self._ui_queue.put(("status", text))

        def dashboard_snapshot_callback(snapshot: ProjectDashboardSnapshot) -> None:
            self._ui_queue.put(("dashboard", snapshot))

        organizer = MediaOrganizer(
            config=config,
            progress_callback=progress_callback,
            status_callback=status_callback,
            stop_event=self._stop_event,
            dashboard_snapshot_callback=dashboard_snapshot_callback,
            preloaded_files=list(self.valid_files_pool),
        )

        def run_background() -> None:
            try:
                organizer.run()
                self._ui_queue.put(("done", "Completed"))
            except Exception as exc:
                self._ui_queue.put(("error", str(exc)))

        self._worker_thread = threading.Thread(target=run_background, daemon=True)
        self._worker_thread.start()

    def _stop(self) -> None:
        if self._worker_thread and self._worker_thread.is_alive():
            self._stop_event.set()
            self._set_status("Stopping... current file operations will finish safely.")
            self.stop_btn.configure(state="disabled")

    def _poll_ui_queue(self) -> None:
        try:
            while True:
                kind, payload = self._ui_queue.get_nowait()
                if kind == "progress":
                    self._set_progress(float(payload))
                elif kind == "status":
                    self._set_status(str(payload))
                elif kind == "dashboard":
                    self._apply_dashboard_snapshot(payload)  # type: ignore[arg-type]
                elif kind == "prescan_done":
                    brands, stats, full_cache, filtered_pool, brand_specs = payload  # type: ignore[misc]
                    self._apply_prescan_result(
                        brands, stats, full_cache, filtered_pool, brand_specs
                    )
                elif kind == "prescan_error":
                    self._append_log(f"Pre-scan error: {payload}")
                    if self.dashboard_view_mode == DASH_VIEW_SOURCE:
                        self._refresh_source_sd_view()
                elif kind == "done":
                    self._set_progress(1.0)
                    self._set_status("All tasks completed.")
                    self.start_btn.configure(state="normal")
                    self.stop_btn.configure(state="disabled")
                    if self._active_sidebar == SIDEBAR_PROJECTS:
                        self._refresh_projects_list()
                    if self._active_sidebar == SIDEBAR_IMPORT and self._active_tab == TAB_REVIEW:
                        self._refresh_review_panel()
                    if self._active_sidebar == SIDEBAR_IMPORT and self._active_tab == TAB_ARCHIVE:
                        self._refresh_archive_panel()
                elif kind == "error":
                    self._set_status(f"Error: {payload}")
                    self.start_btn.configure(state="normal")
                    self.stop_btn.configure(state="disabled")
                    messagebox.showerror(APP_TITLE, f"Organizer failed:\n{payload}")
        except queue.Empty:
            pass
        finally:
            self.after(100, self._poll_ui_queue)


def main() -> None:
    app = OrganizerApp()
    app.mainloop()


if __name__ == "__main__":
    main()
