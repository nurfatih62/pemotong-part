"""Lokasi file, konstanta, dan pengaturan dasar aplikasi."""
from __future__ import annotations

import os
import shutil
import sys
from pathlib import Path

APP_NAME = "Pemotong Part"

ROOT = Path(__file__).resolve().parent.parent
BIN_DIR = ROOT / "bin"
ASSETS_DIR = ROOT / "assets"
FONTS_DIR = ASSETS_DIR / "fonts"


def _ffmpeg_name(base: str) -> str:
    return base + (".exe" if sys.platform.startswith("win") else "")


def find_tool(base: str) -> str | None:
    """Cari ffmpeg/ffprobe: di folder bin aplikasi dulu, lalu di PATH."""
    name = _ffmpeg_name(base)
    exe = BIN_DIR / name
    if exe.exists():
        return str(exe)
    found = shutil.which(base)
    return found


def ffmpeg_path() -> str | None:
    return find_tool("ffmpeg")


def ffprobe_path() -> str | None:
    return find_tool("ffprobe")


def data_dir() -> Path:
    """Folder data aplikasi (database, thumbnail). Bisa ditimpa lewat env untuk pengujian."""
    override = os.environ.get("PEMOTONG_DATA_DIR")
    if override:
        base = Path(override)
    else:
        local = os.environ.get("LOCALAPPDATA")
        base = (Path(local) if local else Path.home() / ".local" / "share") / APP_NAME
    base.mkdir(parents=True, exist_ok=True)
    return base


def db_path() -> Path:
    return data_dir() / "pemotong_part.db"


def thumbs_dir() -> Path:
    d = data_dir() / "thumbs"
    d.mkdir(parents=True, exist_ok=True)
    return d


def tmp_dir() -> Path:
    d = data_dir() / "tmp"
    d.mkdir(parents=True, exist_ok=True)
    return d


# Ukuran output
V_SIZE = (1080, 1920)
H_SIZE = (1920, 1080)

# Perkiraan ukuran hasil (bitrate video 6,5 Mbps + audio 192 kbps)
EST_VIDEO_BPS = 6_500_000
EST_AUDIO_BPS = 192_000

# Font pilihan untuk teks (nama keluarga font, label)
TEXT_FONTS = [
    ("Segoe UI", "Segoe UI"),
    ("Impact", "Impact"),
    ("Arial Black", "Arial Black"),
    ("Comic Sans MS", "Comic Sans"),
    ("Georgia", "Georgia"),
]

UI_FONT_FAMILY = "Atkinson Hyperlegible"

# Batas
MAX_UNDO = 100
AUTOSAVE_DELAY_MS = 500
BREAKPOINT_NARROW = 820

VIDEO_FILTER = "Video (*.mp4 *.mov *.mkv);;Semua file (*.*)"
IMAGE_FILTER = "Gambar (*.png *.jpg *.jpeg *.webp *.bmp);;Semua file (*.*)"
