"""Memuat font aplikasi dan font pilihan teks supaya hasil render selalu sama,
termasuk saat dijalankan tanpa tampilan (mode pengujian/offscreen)."""
from __future__ import annotations

import os
from pathlib import Path

from PySide6.QtGui import QFontDatabase

from . import config

_loaded = False
ui_family = config.UI_FONT_FAMILY

# nama keluarga -> daftar file font Windows
_WIN_FONTS = {
    "Segoe UI": ["segoeui.ttf", "segoeuib.ttf"],
    "Impact": ["impact.ttf"],
    "Arial Black": ["ariblk.ttf"],
    "Comic Sans MS": ["comic.ttf", "comicbd.ttf"],
    "Georgia": ["georgia.ttf", "georgiab.ttf"],
}


def register_fonts() -> str:
    """Daftarkan font Atkinson Hyperlegible (UI) dan font teks. Mengembalikan nama keluarga UI."""
    global _loaded, ui_family
    if _loaded:
        return ui_family
    _loaded = True

    fdir = config.FONTS_DIR
    for name in ("AtkinsonHyperlegible-Regular.ttf", "AtkinsonHyperlegible-Bold.ttf"):
        p = fdir / name
        if p.exists():
            fid = QFontDatabase.addApplicationFont(str(p))
            if fid >= 0:
                fams = QFontDatabase.applicationFontFamilies(fid)
                if fams:
                    ui_family = fams[0]

    windir = Path(os.environ.get("WINDIR", r"C:\Windows")) / "Fonts"
    for fam, files in _WIN_FONTS.items():
        for fn in files:
            p = windir / fn
            if p.exists():
                QFontDatabase.addApplicationFont(str(p))
    # font tanda baca/simbol (✂ ✓ ↶ ▸) supaya tidak muncul kotak kosong.
    # Di Windows font ini sudah terpasang di sistem dan otomatis dipakai sebagai
    # font fallback Qt; mendaftarkannya lagi lewat addApplicationFont membuat Qt
    # memindai font cadangan saat widget teks pertama dibuat (~0,2 detik lebih
    # lambat saat aplikasi dibuka). Jadi hanya didaftarkan bila memang belum ada.
    try:
        have = set(QFontDatabase.families())
    except Exception:
        have = set()
    for fam, fn in (("Segoe UI Symbol", "seguisym.ttf"), ("Segoe UI Emoji", "seguiemj.ttf")):
        if fam in have:
            continue
        p = windir / fn
        if p.exists():
            QFontDatabase.addApplicationFont(str(p))
    return ui_family


def font_available(family: str) -> bool:
    return family in QFontDatabase.families()


def make_app_font(family: str | None = None, px: int = 15):
    """Font bawaan tampilan (ukuran dalam piksel supaya sama di semua layar)."""
    from PySide6.QtGui import QFont
    f = QFont(family or ui_family)
    f.setPixelSize(px)
    return f
