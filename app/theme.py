"""Tema hitam-putih: mode terang dan gelap, huruf besar, kontras tinggi."""
from __future__ import annotations

from string import Template

from PySide6.QtGui import QColor, QFont, QPalette

from . import config

PALETTES = {
    "light": {
        "paper": "#ffffff", "ink": "#000000", "mute": "#555555", "line": "#cccccc",
        "accent": "#000000", "on": "#ffffff", "stage": "#000000",
        "accent_hover": "#222222", "accent_pressed": "#444444",
        "soft": "#eeeeee", "field": "#ffffff", "shadow": "rgba(0,0,0,0.18)",
        "disabled": "#9a9a9a",
    },
    "dark": {
        "paper": "#000000", "ink": "#ffffff", "mute": "#bbbbbb", "line": "#444444",
        "accent": "#ffffff", "on": "#000000", "stage": "#161616",
        "accent_hover": "#e0e0e0", "accent_pressed": "#bdbdbd",
        "soft": "#1c1c1c", "field": "#000000", "shadow": "rgba(0,0,0,0.6)",
        "disabled": "#6a6a6a",
    },
}

_current_name = "light"
_ui_family = config.UI_FONT_FAMILY

_QSS = Template("""
/* Font keluarga dipasang lewat app.setFont() (lihat apply_theme), TIDAK lewat QSS:
   deklarasi font-family di QSS (apalagi dengan pemilih "*" atau daftar beberapa
   keluarga) memaksa Qt memuat semua font cadangan saat widget teks pertama kali
   dibuat, sehingga aplikasi ~0,5 detik lebih lambat dibuka. Glyph simbol (✂ ✓ ↶)
   tetap muncul lewat font fallback Qt / Segoe UI Symbol. */
QWidget { font-size: 19px; color: $ink; }
QMainWindow, QDialog, QWidget#root, QWidget#panelBody, QWidget#scrollBody, QWidget#leftCol, QWidget#stageCol {
    background: $paper;
}
QWidget#root { border: 0; }
QLabel { background: transparent; }
QLabel#h2 { font-size: 32px; font-weight: 700; }
QLabel#hint { color: $mute; font-size: 18px; }
QLabel#small { color: $mute; font-size: 15px; }
QLabel#fieldLabel { font-weight: 700; font-size: 19px; }
QLabel#pickedLabel { color: $mute; }
QLabel#note { color: $ink; border-left: 5px solid $accent; padding-left: 12px; font-size: 18px; }
QLabel#stageHint { color: $mute; font-size: 18px; }
QLabel#sumText { color: $ink; font-size: 21px; }
QLabel#infoBox { color: $mute; font-size: 17px; }
QLabel#ovTitle { color: #ffffff; font-size: 22px; font-weight: 700; }
QLabel#ovPct { color: #ffffff; font-size: 21px; font-weight: 700; }

QScrollArea { border: 0; background: transparent; }
QScrollArea > QWidget > QWidget { background: transparent; }

QPushButton {
    background: $paper; color: $ink; border: 2px solid $line; border-radius: 6px;
    min-height: 36px; padding: 6px 12px; font-weight: 700; font-size: 19px;
}
QPushButton:hover { border-color: $ink; }
QPushButton:pressed { background: $soft; }
QPushButton:focus { border-color: $accent; background: $soft; }
QPushButton:disabled { color: $disabled; border-color: $line; background: $paper; }

QPushButton#bigBtn {
    background: $accent; border: 2px solid $accent; color: $on;
    min-height: 50px; padding: 8px 14px; font-size: 23px;
}
QPushButton#bigBtn:hover { background: $accent_hover; border-color: $accent_hover; }
QPushButton#bigBtn:pressed { background: $accent_pressed; border-color: $accent_pressed; }
QPushButton#bigBtn:focus { background: $accent_hover; border-color: $ink; }
QPushButton#bigBtn:disabled { background: $line; border-color: $line; color: $mute; }

QPushButton#nextBtn {
    background: $accent; border: 2px solid $accent; color: $on; padding: 6px 14px;
}
QPushButton#nextBtn:hover { background: $accent_hover; border-color: $accent_hover; }
QPushButton#nextBtn:pressed { background: $accent_pressed; }
QPushButton#nextBtn:disabled { background: $line; border-color: $line; color: $mute; }

QPushButton#modeBtn { min-height: 118px; padding: 8px; font-size: 19px; font-weight: 700; }
QPushButton#modeBtn:checked { border: 4px solid $accent; background: $soft; }
QPushButton#modeBtn:checked:hover { border-color: $accent; }
QPushButton#modeBtn:checked:focus { border-color: $accent; background: $paper; }

QPushButton#stepBig { min-width: 76px; max-width: 76px; min-height: 72px; padding: 0; font-size: 38px; font-weight: 400; }
QPushButton#stepBig:focus { background: $soft; }

QPushButton#hdrBtn {
    border: 0; border-radius: 0; background: transparent; color: $mute;
    padding: 10px 10px 8px 10px; min-height: 36px;
}
QPushButton#hdrBtn:hover { color: $ink; }
QPushButton#hdrBtn:focus { color: $ink; background: $soft; border: 0; }
QPushButton#hdrBtn[on="true"] { color: $ink; border-bottom: 4px solid $accent; padding-bottom: 4px; }
QPushButton#hdrBtn:disabled { color: $disabled; }
QPushButton#hdrBtn[narrow="true"] {
    padding: 10px 5px 8px 5px; min-height: 34px; font-size: 15px;
}
QPushButton#hdrBtn[narrow="true"][on="true"] { padding-bottom: 4px; }
QLabel#appTitle { font-size: 21px; font-weight: 700; padding: 14px 0; }
QLabel#savedPill { font-size: 14px; border: 1px solid $line; border-radius: 12px; padding: 4px 12px; color: $ink; }

QPushButton#stepBtn {
    border: 0; border-top: 7px solid $line; border-radius: 0; background: transparent;
    padding: 8px 0 0 0; font-size: 15px; color: $mute; min-height: 30px; font-weight: 700;
    min-width: 0;
}
QPushButton#stepBtn[st="done"] { border-top-color: $mute; }
QPushButton#stepBtn[st="on"] { border-top-color: $accent; color: $ink; }
QPushButton#stepBtn:focus { background: $soft; }

QLineEdit, QSpinBox {
    background: $field; color: $ink; border: 2px solid $line; border-radius: 6px;
    padding: 6px 10px; min-height: 36px; font-size: 19px;
    selection-background-color: $accent; selection-color: $on;
}
QLineEdit:focus, QSpinBox:focus { border-color: $ink; }
QLineEdit:disabled, QSpinBox:disabled { color: $mute; }
QSpinBox::up-button, QSpinBox::down-button { width: 0px; height: 0px; border: 0px; }
QSpinBox#countSpin { font-size: 38px; font-weight: 700; min-height: 66px; padding: 0px 4px; }
/* garis teks (kursor) di tengah angka jangan sampai mengganggu */
QSpinBox#countSpin QLineEdit { background: transparent; border: 0; padding: 0; }

QPushButton#dd { text-align: left; padding: 6px 40px 6px 12px; font-weight: 400; min-height: 36px; }
QFrame#ddPopup { background: $paper; border: 2px solid $ink; border-radius: 10px; }
QFrame#ddPopup QPushButton#ddOpt {
    border: 0; border-radius: 6px; background: transparent; color: $ink;
    text-align: left; padding: 8px 10px; min-height: 34px; font-weight: 400; font-size: 19px;
}
QFrame#ddPopup QPushButton#ddOpt:hover, QFrame#ddPopup QPushButton#ddOpt:focus { background: $ink; color: $paper; }
QFrame#ddPopup QPushButton#ddOpt[selected="true"] { font-weight: 700; }

QPushButton#colorBtn { text-align: left; padding-left: 60px; font-weight: 700; }

QPushButton#foldBtn {
    border: 0; border-top: 1px solid $line; border-radius: 0; background: transparent;
    color: $accent; text-align: left; padding: 14px 0; min-height: 26px; font-weight: 700; font-size: 19px;
    min-width: 0;
}
QPushButton#foldBtn:hover { color: $ink; }
QPushButton#foldBtn:focus { background: $soft; }

QPushButton#linkBtn, QPushButton#delBtn {
    border: 0; border-radius: 4px; background: transparent; color: $mute;
    text-decoration: underline; font-weight: 400; padding: 6px 4px; min-height: 24px; text-align: left;
}
QPushButton#linkBtn:hover, QPushButton#delBtn:hover { color: $ink; }
QPushButton#linkBtn:focus, QPushButton#delBtn:focus { color: $ink; background: $soft; }

QPushButton#goBtn { background: $accent; border: 2px solid $accent; color: $on; min-width: 110px; }
QPushButton#goBtn:hover { background: $accent_hover; border-color: $accent_hover; }
QPushButton#goBtn:focus { background: $accent_hover; border-color: $ink; }
QPushButton#secBtn { background: $paper; color: $ink; border: 2px solid $ink; min-width: 96px; padding: 6px 10px; }
QPushButton#nudgeBtn { background: $paper; color: $ink; border: 2px solid $ink; min-width: 0; padding: 6px 4px; }
QPushButton#yesBtn { background: $ink; border: 2px solid $ink; color: $paper; }

QSlider { min-height: 34px; }
QSlider::groove:horizontal { height: 8px; background: $line; border-radius: 4px; }
QSlider::sub-page:horizontal { background: $accent; border-radius: 4px; }
QSlider::add-page:horizontal { background: $line; border-radius: 4px; }
QSlider::handle:horizontal {
    width: 22px; height: 22px; margin: -9px 0; border-radius: 13px;
    background: $accent; border: 2px solid $accent;
}
QSlider::handle:horizontal:hover { border: 2px solid $mute; }
QSlider:focus { background: transparent; }

QScrollBar:vertical { background: transparent; width: 12px; margin: 0; }
QScrollBar::handle:vertical { background: $line; min-height: 32px; border-radius: 5px; margin: 2px; }
QScrollBar::handle:vertical:hover { background: $mute; }
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0px; }
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical { background: transparent; }
QScrollBar:horizontal { background: transparent; height: 12px; margin: 0; }
QScrollBar::handle:horizontal { background: $line; min-width: 32px; border-radius: 5px; margin: 2px; }
QScrollBar::handle:horizontal:hover { background: $mute; }
QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal { width: 0px; }
QScrollBar::add-page:horizontal, QScrollBar::sub-page:horizontal { background: transparent; }

QListWidget#partList { background: transparent; border: 0; outline: 0; }
QListWidget#partList::item { border: 2px solid $line; border-radius: 6px; background: $paper; color: $ink; padding: 4px; }
QListWidget#partList::item:hover { border-color: $ink; }
QListWidget#partList::item:selected { background: $accent; color: $on; border-color: $accent; }

QFrame#exportPanel { background: $paper; border: 2px solid $ink; border-radius: 10px; }
QLabel#expTitle { font-weight: 700; font-size: 19px; }
QLabel#expDetail { color: $mute; font-size: 16px; }
QFrame#histCard, QFrame#nowCard { background: $paper; border: 2px solid $line; border-radius: 12px; }
QFrame#nowCard { border-color: $ink; }
QFrame#histCard:hover { border-color: $ink; }
QLabel#histTitle { font-size: 22px; font-weight: 700; }
QLabel#histMeta { color: $mute; font-size: 17px; }
QLabel#histH3 { font-size: 16px; color: $mute; margin-top: 16px; }
QLabel#askLabel { font-weight: 700; }

QWidget#loadOverlay { background: rgba(0, 0, 0, 0.86); }
QWidget#toast { background: $ink; border-radius: 8px; }
QLabel#toastText { color: $paper; font-size: 17px; padding: 8px 14px; }

QDialog#confirmDlg { background: $paper; }
QLabel#dlgTitle { font-size: 26px; font-weight: 700; }
QLabel#dlgBody { font-size: 19px; color: $ink; }
""")


def build_qss(p: dict, font: str) -> str:
    # `font`/`sym` tetap diterima agar tanda tangan fungsi tidak berubah.
    return _QSS.substitute(p, font=font, sym=font)

def apply_theme(app, name: str | None = None, ui_family: str | None = None) -> str:
    """Terapkan tema ke QApplication. name: 'light' / 'dark' / None (ikut sistem)."""
    global _current_name, _ui_family
    if ui_family:
        _ui_family = ui_family
    if name not in ("light", "dark"):
        try:
            hints = app.styleHints()
            name = "dark" if hints.colorScheme() == hints.colorScheme().Dark else "light"
        except Exception:
            name = "light"
    _current_name = name
    p = PALETTES[name]

    pal = QPalette()
    pal.setColor(QPalette.ColorRole.Window, QColor(p["paper"]))
    pal.setColor(QPalette.ColorRole.WindowText, QColor(p["ink"]))
    pal.setColor(QPalette.ColorRole.Base, QColor(p["field"]))
    pal.setColor(QPalette.ColorRole.AlternateBase, QColor(p["soft"]))
    pal.setColor(QPalette.ColorRole.Text, QColor(p["ink"]))
    pal.setColor(QPalette.ColorRole.Button, QColor(p["paper"]))
    pal.setColor(QPalette.ColorRole.ButtonText, QColor(p["ink"]))
    pal.setColor(QPalette.ColorRole.Highlight, QColor(p["accent"]))
    pal.setColor(QPalette.ColorRole.HighlightedText, QColor(p["on"]))
    pal.setColor(QPalette.ColorRole.ToolTipBase, QColor(p["ink"]))
    pal.setColor(QPalette.ColorRole.ToolTipText, QColor(p["paper"]))
    pal.setColor(QPalette.ColorRole.PlaceholderText, QColor(p["mute"]))
    pal.setColor(QPalette.ColorRole.Mid, QColor(p["line"]))
    pal.setColor(QPalette.ColorRole.Midlight, QColor(p["line"]))
    pal.setColor(QPalette.ColorRole.Dark, QColor(p["mute"]))
    pal.setColor(QPalette.ColorRole.Light, QColor(p["paper"]))
    pal.setColor(QPalette.ColorGroup.Disabled, QPalette.ColorRole.Text, QColor(p["disabled"]))
    pal.setColor(QPalette.ColorGroup.Disabled, QPalette.ColorRole.ButtonText, QColor(p["disabled"]))
    pal.setColor(QPalette.ColorGroup.Disabled, QPalette.ColorRole.WindowText, QColor(p["disabled"]))
    app.setPalette(pal)
    app.setStyleSheet(build_qss(p, _ui_family))
    try:
        # satu keluarga saja: daftar keluarga (setFamilies) di font aplikasi juga
        # memicu lambatnya pembuatan widget teks pertama (lihat komentar di QSS).
        fb = QFont(_ui_family)
        fb.setPixelSize(app.font().pixelSize() or 15)
        app.setFont(fb)
    except Exception:
        pass
    return name


def current() -> dict:
    return PALETTES[_current_name]


def current_name() -> str:
    return _current_name


def font_family() -> str:
    return _ui_family
