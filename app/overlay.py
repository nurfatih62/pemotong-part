"""Lapisan teks & gambar tambahan (logo). Dipakai bersama oleh preview dan export
supaya hasil export sama persis dengan preview."""
from __future__ import annotations

from dataclasses import dataclass

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QFont, QFontMetricsF, QImage, QPainter

from .state import ProjectState, overlay_spec

# PySide6 butuh flag dalam bentuk int untuk drawText
TEXT_FLAGS = int(Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop |
                 Qt.TextFlag.TextWordWrap | Qt.TextFlag.TextWrapAnywhere)

WEIGHT = QFont.Weight.ExtraBold

# bayangan: (geser ke bawah dalam em, alpha)
SHADOW_PASSES = ((0.030, 135), (0.055, 95), (0.090, 55))


def make_font(family: str, px: float) -> QFont:
    f = QFont(family)
    f.setPixelSize(max(1, int(round(px))))
    f.setWeight(WEIGHT)
    f.setStyleStrategy(QFont.StyleStrategy.PreferAntialias)
    return f


def load_logo(spec: dict) -> QImage | None:
    """Muat gambar tambahan (logo) dari path di spec. None jika tidak ada / gagal dibaca."""
    for it in spec.get("items", []):
        if it.get("kind") == "image":
            path = it.get("path") or ""
            if not path:
                return None
            img = QImage(path)
            return None if img.isNull() else img
    return None


@dataclass
class Geo:
    id: str
    kind: str
    draw: QRectF     # kotak gambar teks (lebar penuh 92%) / kotak logo
    hit: QRectF      # kotak untuk diseret / diklik
    text: str = ""
    font: QFont | None = None
    px: float = 0.0
    image: QImage | None = None


def item_geometry(spec: dict, logo_img: QImage | None = None) -> list[Geo]:
    """Posisi semua elemen overlay dalam piksel kanvas output (1080x1920 atau 1920x1080)."""
    W, H = float(spec["w"]), float(spec["h"])
    out: list[Geo] = []
    for it in spec.get("items", []):
        cx = float(it["x"]) / 100.0 * W
        cy = float(it["y"]) / 100.0 * H
        if it["kind"] == "text":
            lines = it.get("lines") or []
            if not lines:
                continue
            font = make_font(spec["font"], float(it["px"]))
            text = "\n".join(lines)
            fm = QFontMetricsF(font)
            maxw = W * 0.92
            br = fm.boundingRect(QRectF(0.0, 0.0, maxw, 100000.0), TEXT_FLAGS, text)
            h = max(float(br.height()), float(fm.height()))
            top = cy - h / 2.0
            draw = QRectF(cx - maxw / 2.0, top, maxw, h)
            content_w = max(fm.horizontalAdvance(l) for l in lines) + float(it["px"]) * 0.15
            content_w = min(maxw, content_w)
            hit = QRectF(cx - content_w / 2.0, top, content_w, h)
            out.append(Geo(it["id"], "text", draw, hit, text=text, font=font, px=float(it["px"])))
        else:
            if logo_img is None or logo_img.isNull():
                continue
            w = float(it["width"])
            h = w * logo_img.height() / max(1, logo_img.width())
            r = QRectF(cx - w / 2.0, cy - h / 2.0, w, h)
            out.append(Geo("ov", "image", r, r, image=logo_img))
    return out


def draw_overlay(p: QPainter, spec: dict, logo_img: QImage | None = None) -> None:
    """Gambar teks, bayangan, dan logo. `p` sudah berada dalam koordinat kanvas output."""
    color = QColor(spec["color"])
    shadow = bool(spec.get("shadow", True))
    for g in item_geometry(spec, logo_img):
        if g.kind == "text":
            # QPainter harus memasang font yang sama dengan yang dipakai menghitung ukuran
            p.setFont(g.font)
            if shadow:
                for em, alpha in SHADOW_PASSES:
                    p.setPen(QColor(0, 0, 0, alpha))
                    p.drawText(g.draw.translated(0.0, g.px * em), TEXT_FLAGS, g.text)
            p.setPen(color)
            p.drawText(g.draw, TEXT_FLAGS, g.text)
        else:
            p.drawImage(g.draw, g.image)


def render_overlay_image(state: ProjectState, idx0: int, n: int,
                         logo_img: QImage | None = None) -> QImage:
    """Render lapisan transparan PNG (QImage ARGB) untuk satu part."""
    spec = overlay_spec(state, idx0, n)
    W, H = int(spec["w"]), int(spec["h"])
    img = QImage(W, H, QImage.Format.Format_ARGB32_Premultiplied)
    img.fill(Qt.GlobalColor.transparent)
    if logo_img is None:
        logo_img = load_logo(spec)
    p = QPainter(img)
    p.setRenderHints(QPainter.RenderHint.Antialiasing |
                     QPainter.RenderHint.TextAntialiasing |
                     QPainter.RenderHint.SmoothPixmapTransform)
    draw_overlay(p, spec, logo_img)
    p.end()
    return img
