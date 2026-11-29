"""Oculus shared configuration: paths, constants, palette, logging."""

from __future__ import annotations

import logging
import os
from pathlib import Path

APP_NAME = "Oculus"
APP_ID = "oculus"
APP_USER_MODEL_ID = "Oculus.Desktop.App.1"
__version__ = "9.0.0"

# ---------- paths ----------
PROJECT_DIR = Path(__file__).resolve().parent
DEFAULT_DATA_DIR = (
    Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local")) / APP_NAME
    if os.name == "nt"
    else PROJECT_DIR / "data"
)
DATA_DIR = Path(os.environ.get("OCULUS_DATA_DIR", os.environ.get("AGENT_DATA_DIR", DEFAULT_DATA_DIR))).expanduser()
DB_FILENAME = "agent_memory.db"
FRAMES_DIRNAME = "frames"
TASKS_DIR = PROJECT_DIR / "tasks"
ASSETS_DIR = PROJECT_DIR / "assets"
BRAND_DIR = ASSETS_DIR / "brand"

# ---------- capture ----------
DEFAULT_FPS = 15         # fixed capture target; no user-facing FPS control
MIN_FPS = 1
MAX_FPS = 30
PREVIEW_MAX_WIDTH = 960  # preview size for Live view (full frame kept for recording)

# ---------- keyframes ----------
KEYFRAME_INTERVAL_SEC = 3.0
KEYFRAME_MOUSE_PX = 100
RECORDER_POLL_SEC = 0.25
WINDOW_POLL_SEC = 1.5
JPEG_QUALITY = 50
KEYFRAME_MAX_SIZE = (1280, 720)

# ---------- analysis ----------
ANALYZE_MINUTES = 15
SEGMENT_SEC = 30
FRAMES_PER_SEGMENT_MIN = 1
FRAMES_PER_SEGMENT_MAX = 2

# ---------- chat ----------
CHAT_TIME_WINDOW_MIN = 5
CHAT_CONTEXT_LIMIT = 10

EMERGENCY_HOTKEY = "<ctrl>+<shift>+q"
EMERGENCY_HOTKEY_QT = "Ctrl+Shift+Q"
CONTEXT_HOTKEY = "<ctrl>+<shift>+space"
CONTEXT_HOTKEY_QT = "Ctrl+Shift+Space"

# ---------- design (iOS minimal liquid glass, neutral white/gray default) ----------
BG = "#07080B"
CHAT_BG = "#0E1015"
SURFACE = "#16181F"
BORDER = "#2A2D36"
ACCENT = "#E5E7EB"
DANGER = "#FF453A"
TEXT = "#F5F7FA"
TEXT_MUTED = "#8E93A2"
FONT_CANDIDATES = (
    "SF Pro Display",
    "SF Pro Text",
    "-apple-system",
    "Segoe UI Variable Display",
    "Segoe UI Variable",
    "Inter",
    "Segoe UI",
)
FONT_SIZE_PX = 14
SPLASH_COUNT = 4

logging.basicConfig(level=logging.INFO, format="[%(asctime)s] %(message)s", datefmt="%H:%M:%S")
log = logging.getLogger(APP_ID)


def is_wayland() -> bool:
    return os.environ.get("XDG_SESSION_TYPE") == "wayland" or bool(os.environ.get("WAYLAND_DISPLAY"))


def plural(n: int, one: str, few: str = "", many: str = "") -> str:
    """Singular/plural helper (compatible with legacy 3-form callers)."""
    if not many:
        many = few or (one + "s")
    return one if n == 1 else many


def human_size(n: int) -> str:
    if n < 1024 * 1024:
        return f"{n / 1024:.0f} KB"
    if n < 1024 ** 3:
        return f"{n / 1024 / 1024:.1f} MB"
    return f"{n / 1024 ** 3:.2f} GB"
