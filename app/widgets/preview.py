"""Preview: kanvas berisi latar + video + teks/logo yang bisa diseret,
serta strip part bergaris gunting / daftar nomor part."""
from __future__ import annotations

import os
import threading
import time
from collections import OrderedDict

from PySide6.QtCore import (QPoint, QPointF, QRect, QRectF, QSize, Qt, QTimer, QUrl,
                            Signal)
from PySide6.QtGui import QColor, QFont, QImage, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import (QAbstractItemView, QFrame, QListWidget, QListWidgetItem,
                               QSizePolicy, QStyle, QStyledItemDelegate, QVBoxLayout, QWidget)

from .. import config, overlay, theme
from ..state import (ProjectState, Layout, bg_regions, fit_rect, overlay_spec)
from . import controls

LABELS = {"t1": "Judul", "t2": "Nomor part", "t3": "Tulisan tambahan", "ov": "Gambar tambahan"}
SIZES = (108, 192)


def _clock(s: float) -> str:
    s = max(0, int(round(s + 1e-6)))
    return f"{s // 60}:{s % 60:02d}"


def to_small(spec: dict, w: int, h: int) -> dict:
    """Perkecil spec (px kanvas output) ke ukuran kanvas kecil (mis. 324x576)."""
    k = w / float(spec["w"])
    out = dict(spec)
    out["w"], out["h"] = w, h
    out["items"] = []
    for it in spec["items"]:
        d = dict(it)
        if it["kind"] == "image":
            d["width"] = it["width"] * k
        else:
            d["px"] = it["px"] * k
        out["items"].append(d)
    return out


def box_blur(img: QImage, passes: int = 3) -> QImage:
    """Blur kotak 3x3 berulang (dipakai untuk latar buram di preview)."""
    w, h = img.width(), img.height()
    if w < 2 or h < 2:
        return img
    src = img.convertToFormat(QImage.Format.Format_ARGB32)
    try:
        import numpy as np
    except Exception:
        return img
    arr = np.frombuffer(src.constBits(), dtype=np.uint8).reshape(h, src.bytesPerLine() // 4, 4)[:, :w].astype(np.float32)
    for _ in range(passes):
        p = np.pad(arr, ((1, 1), (1, 1), (0, 0)), mode="edge")
        arr = (p[0:h, 0:w] + p[0:h, 1:w + 1] + p[0:h, 2:w + 2] +
               p[1:h + 1, 0:w] + p[1:h + 1, 1:w + 1] + p[1:h + 1, 2:w + 2] +
               p[2:h + 2, 0:w] + p[2:h + 2, 1:w + 1] + p[2:h + 2, 2:w + 2]) / 9.0
    out = np.ascontiguousarray(arr.astype(np.uint8))
    return QImage(out.tobytes(), w, h, w * 4, QImage.Format.Format_ARGB32).copy()


class _ImageStore:
    """Menyimpan gambar latar hasil olahan; otomatis segar bila file berubah."""

    def __init__(self, capacity: int = 48):
        self._d: OrderedDict = OrderedDict()
        self.capacity = capacity

    def _put(self, key, img):
        self._d[key] = img
        self._d.move_to_end(key)
        while len(self._d) > self.capacity:
            self._d.popitem(last=False)
        return img

    def get(self, key):
        img = self._d.get(key)
        if img is not None:
            self._d.move_to_end(key)
        return img

    @staticmethod
    def _sig(path: str):
        if not path or not os.path.isfile(path):
            return None
        try:
            st = os.stat(path)
            return st.st_size, int(st.st_mtime)
        except OSError:
            return None

    def base(self, path: str, w: int, h: int, blur: bool = False):
        sig = self._sig(path)
        if sig is None:
            return None
        key = (path, sig, w, h, bool(blur))
        img = self.get(key)
        if img is not None:
            return img
        src = QImage(path)
        if src.isNull():
            return None
        if blur:
            sw, sh = max(4, w // 8), max(4, h // 8)
            small = src.scaled(sw, sh, Qt.AspectRatioMode.KeepAspectRatioByExpanding,
                               Qt.TransformationMode.SmoothTransformation)
            small = small.copy((small.width() - sw) // 2, (small.height() - sh) // 2, sw, sh)
            b = box_blur(small, 3)
            img = b.scaled(w, h, Qt.AspectRatioMode.IgnoreAspectRatio,
                           Qt.TransformationMode.SmoothTransformation)
        else:
            img = src.scaled(w, h, Qt.AspectRatioMode.KeepAspectRatioByExpanding,
                             Qt.TransformationMode.SmoothTransformation)
            img = img.copy((img.width() - w) // 2, (img.height() - h) // 2, w, h)
        return self._put(key, img)

    def logo(self, path: str):
        sig = self._sig(path)
        if sig is None:
            return None
        key = ("logo", path, sig)
        img = self.get(key)
        if img is not None:
            return img
        img = QImage(path)
        return None if img.isNull() else self._put(key, img)


# ------------------------------------------------------------------- kanvas
class PreviewCanvas(QWidget):
    posMoved = Signal(str, float, float)   # id, x%, y%
    posCommitted = Signal()
    selected = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.spec: dict | None = None
        self.full = False
        self.frame_img: QImage | None = None
        self.bg1: QImage | None = None
        self.bg2: QImage | None = None
        self.bg2_region = (0, 0, 0)
        self.logo: QImage | None = None
        self.safe = False
        self.show_safe = False
        self.no_video = True
        self.video_dims = (1280, 720)
        self._store = _ImageStore()
        self._hits: list[tuple[str, QRectF]] = []
        self._drag = None
        self._sel = ""
        self._cache: dict = {}
        self._cache_key = None
        self._parts_key = None
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.setAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent, True)

    # ----------------------------------------------------------------- data
    def set_content(self, state: ProjectState, idx0: int, n: int, frame_img: QImage | None):
        spec = overlay_spec(state, idx0, n)
        self.full = state.mode == "none"
        # kanvas kecil harus punya rasio yang sama dengan kanvas output
        # (vertikal 9:16, horizontal 16:9) supaya teks tidak gepeng
        if self.full:
            w, h = SIZES[1], SIZES[0]
        else:
            w, h = SIZES
        self.spec = to_small(spec, w, h)
        self.safe = bool(state.safe) and not self.full
        self.no_video = not (state.video_path and state.video_meta.get("duration", 0) > 0)
        vw = int(state.video_meta.get("width") or 0)
        vh = int(state.video_meta.get("height") or 0)
        self.video_dims = (vw, vh) if vw > 0 and vh > 0 else (1280, 720)
        self.frame_img = frame_img
        self._sel = state.selected if state.selected in ("t1", "t2", "t3", "ov") else ""

        top_h, bot_y, bot_h = 0, 0, 0
        if state.mode == "image" and state.img_count == 2 and state.bg_image2:
            fx, fy, fw, fh = fit_rect(self.video_dims[0], self.video_dims[1], w, h)
            top_h, bot_y, bot_h = bg_regions(w, h, fy, fh)
            self.bg2_region = (top_h, bot_y, bot_h)
        parts_key = (state.mode, state.color, state.img_count, state.bg_image, state.bg_image2,
                     state.img_count == 2 and bool(state.bg_image2), (top_h, bot_y, bot_h))
        if parts_key != self._parts_key:
            self._parts_key = parts_key
            self.bg1 = self.bg2 = None
            if state.mode == "image":
                if state.img_count == 2 and state.bg_image2:
                    self.bg1 = self._store.base(state.bg_image, w, max(1, top_h))
                    self.bg2 = self._store.base(state.bg_image2, w, max(1, bot_h))
                else:
                    self.bg1 = self._store.base(state.bg_image, w, h)
            self.logo = self._store.logo(state.ov_path) if state.ov_path else None
        else:
            self.logo = self._store.logo(state.ov_path) if state.ov_path else None
        self._cache_key = (parts_key, state.ov_path, state.safe, self.full, self.video_dims,
                           state.font, state.shadow, state.tc)
        self.update()

    def set_frame(self, img: QImage | None):
        if img is self.frame_img:
            return
        self.frame_img = img
        self.update()

    def set_selected(self, sid: str):
        self._sel = sid
        self.update()

    def refresh_style(self):
        self.update()

    # --------------------------------------------------------------- ukuran
    def _aspect(self) -> float:
        return 16 / 9 if self.full else 9 / 16

    def sizeHint(self) -> QSize:
        return QSize(330, 587) if not self.full else QSize(560, 315)

    def _canvas_rect(self) -> QRect:
        a = self._aspect()
        aw, ah = max(1, self.width()), max(1, self.height())
        w = min(aw, ah * a)
        h = w / a
        x = (aw - w) / 2
        y = (ah - h) / 2
        return QRect(int(round(x)), int(round(y)), max(1, int(round(w))), max(1, int(round(h))))

    def resizeEvent(self, e):
        self._cache.clear()
        super().resizeEvent(e)

    # ---------------------------------------------------------------- lukis
    def paintEvent(self, ev):
        p = QPainter(self)
        p.fillRect(self.rect(), QColor(theme.current()["stage"]))
        spec = self.spec
        cr = self._canvas_rect()
        if spec is None or cr.width() <= 4:
            p.end()
            return
        cw, ch = cr.width(), cr.height()
        dpr = self.devicePixelRatioF()
        key = (cw, ch, id(self.frame_img), self._cache_key, id(spec))
        base = self._cache.get("base")
        if base is None or self._cache.get("key") != key:
            base = self._compose_base(spec, cw, ch, dpr)
            self._cache["base"] = base
            self._cache["key"] = key

        clip = QPainterPath()
        clip.addRoundedRect(QRectF(cr), 14, 14)
        p.save()
        p.setClipPath(clip)
        p.drawImage(cr, base)
        p.restore()

        k = cw / float(spec["w"])
        p.save()
        p.translate(cr.x(), cr.y())
        p.scale(k, k)
        gkey = self._geom_key(spec)
        if self._cache.get("geokey") == gkey and "geos" in self._cache:
            geos = self._cache["geos"]
        else:
            geos = overlay.item_geometry(spec, self.logo)
            self._cache["geos"] = geos
            self._cache["geokey"] = gkey
        for g in geos:
            if g.id == self._sel:
                pen = QPen(QColor(255, 255, 255, 235))
                pen.setStyle(Qt.PenStyle.DashLine)
                pen.setWidthF(max(1.0, 1.6 / k))
                p.setPen(pen)
                p.setBrush(QColor(255, 255, 255, 28))
                margin = 5.0 / k
                p.drawRect(g.hit.adjusted(-margin, -margin, margin, margin))
        if self.show_safe and self.safe:
            self._draw_safe(p, spec["w"], spec["h"], k)
        p.restore()

        self._hits = []
        for g in geos:
            hit = QRectF(cr.x() + g.hit.x() * k, cr.y() + g.hit.y() * k,
                         g.hit.width() * k, g.hit.height() * k)
            self._hits.append((g.id, hit))
        p.end()

    def _geom_key(self, spec: dict) -> tuple:
        """Kunci isi spec untuk cache geometri overlay (id() tidak aman: bisa dipakai ulang)."""
        items = tuple(
            (it.get("id"), it.get("kind"), it.get("x"), it.get("y"), it.get("px"),
             it.get("width"), tuple(it.get("lines") or ()))
            for it in spec.get("items", [])
        )
        return (spec.get("w"), spec.get("h"), spec.get("font"), items, id(self.logo))

    def _compose_base(self, spec: dict, cw: int, ch: int, dpr: float) -> QImage:
        img = QImage(int(cw * dpr), int(ch * dpr), QImage.Format.Format_ARGB32_Premultiplied)
        img.fill(QColor("#000000"))
        p = QPainter(img)
        p.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform |
                         QPainter.RenderHint.TextAntialiasing)
        W, H = float(spec["w"]), float(spec["h"])
        p.scale(cw / W, ch / H)
        state_mode = self._parts_key[0] if self._parts_key else "blur"
        color = self._parts_key[1] if self._parts_key else "#000000"

        vw, vh = self.video_dims
        fx, fy, fw, fh = fit_rect(vw, vh, W, H)
        has_frame = self.frame_img is not None and not self.frame_img.isNull()

        # ---------- latar
        if self.full:
            p.fillRect(QRectF(0, 0, W, H), QColor("#000000"))
        elif state_mode == "color":
            p.fillRect(QRectF(0, 0, W, H), QColor(color))
        elif state_mode == "image":
            if self.bg2 is not None and self.bg1 is not None:
                top_h, bot_y, bot_h = self.bg2_region
                if top_h > 0:
                    p.drawImage(QRectF(0, 0, W, top_h), self.bg1)
                p.drawImage(QRectF(0, bot_y, W, bot_h), self.bg2)
            elif self.bg1 is not None:
                p.drawImage(QRectF(0, 0, W, H), self.bg1)
            else:
                p.fillRect(QRectF(0, 0, W, H), QColor("#555555"))
        elif state_mode == "blur":
            if has_frame:
                fw2, fh2 = 27, 48
                small = self.frame_img.scaled(fw2, fh2, Qt.AspectRatioMode.KeepAspectRatioByExpanding,
                                              Qt.TransformationMode.SmoothTransformation)
                small = small.copy((small.width() - fw2) // 2, (small.height() - fh2) // 2, fw2, fh2)
                b = box_blur(small, 3)
                p.drawImage(QRectF(0, 0, W, H), b)
            else:
                p.fillRect(QRectF(0, 0, W, H), QColor("#555555"))

        # ---------- video
        if has_frame:
            src = self.frame_img
            sw, sh = max(1, src.width()), max(1, src.height())
            sc = max(fw / sw, fh / sh)           # object-fit: cover
            dw, dh = sw * sc, sh * sc
            dx = fx + (fw - dw) / 2
            dy = fy + (fh - dh) / 2
            p.save()
            p.setClipRect(QRectF(fx, fy, fw, fh))
            p.drawImage(QRectF(dx, dy, dw, dh), src)
            p.restore()
        else:
            p.save()
            p.setClipRect(QRectF(fx, fy, fw, fh))
            top = QRectF(fx, fy, fw, fh * 0.58)
            bot = QRectF(fx, fy + fh * 0.58, fw, fh * 0.42)
            p.fillRect(top, QColor("#999999"))
            p.fillRect(bot, QColor("#666666"))
            if self.no_video:
                f = QFont(theme.font_family())
                f.setPixelSize(int(fh * 0.07))
                p.setFont(f)
                p.setPen(QColor("#ffffff"))
                p.drawText(QRectF(fx, fy, fw, fh), int(Qt.AlignmentFlag.AlignCenter), "Video kamu")
            p.restore()

        # ---------- teks + logo
        overlay.draw_overlay(p, spec, self.logo)
        p.end()
        img.setDevicePixelRatio(dpr)
        return img

    def _draw_safe(self, p: QPainter, W: float, H: float, k: float):
        pen = QPen(QColor(255, 255, 255, 160))
        pen.setStyle(Qt.PenStyle.DashLine)
        pen.setWidthF(max(1.0, 1.4 / k))
        p.setPen(pen)
        p.setBrush(QColor(255, 255, 255, 45))
        f = QFont(theme.font_family())
        f.setPixelSize(int(W * 0.021))
        p.setFont(f)
        for top, hh, text in [(0.0, 0.10, "Kolom cari"), (1 - 0.18, 0.18, "Caption")]:
            r = QRectF(0, H * top, W, H * hh)
            p.drawRect(r)
            p.setPen(QColor("#ffffff"))
            p.drawText(r, int(Qt.AlignmentFlag.AlignCenter), text)
            p.setPen(pen)
        r = QRectF(W * 0.86, H * 0.45, W * 0.14, H * (1 - 0.45 - 0.18))
        p.drawRect(r)
        p.setPen(QColor("#ffffff"))
        p.drawText(r, int(Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextWordWrap), "Tombol")
        p.setPen(pen)

    # ---------------------------------------------------------------- input
    def _to_pct(self, pos: QPointF) -> tuple[float, float]:
        cr = self._canvas_rect()
        return ((pos.x() - cr.x()) / max(1, cr.width()) * 100.0,
                (pos.y() - cr.y()) / max(1, cr.height()) * 100.0)

    def _hit_at(self, pos: QPointF):
        for sid, hit in reversed(self._hits):
            if hit.adjusted(-6, -6, 6, 6).contains(pos):
                return sid
        return None

    def mousePressEvent(self, e):
        if e.button() != Qt.MouseButton.LeftButton or self.spec is None:
            return
        pos = e.position()
        sid = self._hit_at(pos)
        if sid is None:
            if self._sel:
                self._sel = ""
                self.selected.emit("")
                self.update()
            return
        if sid != self._sel:
            self._sel = sid
            self.selected.emit(sid)
        x, y = self._to_pct(pos)
        cur = next((it for it in self.spec["items"] if it["id"] == sid), None)
        if cur is None:
            return
        self._drag = {"id": sid, "dx": cur["x"] - x, "dy": cur["y"] - y}
        self.setCursor(Qt.CursorShape.ClosedHandCursor)
        self.update()

    def mouseMoveEvent(self, e):
        if self.spec is None:
            return
        pos = e.position()
        if self._drag is None:
            sid = self._hit_at(pos)
            self.setCursor(Qt.CursorShape.OpenHandCursor if sid else Qt.CursorShape.ArrowCursor)
            return
        x, y = self._to_pct(pos)
        nx = self._drag["dx"] + x
        ny = self._drag["dy"] + y
        if abs(nx - 50.0) < 2.5:
            nx = 50.0
        nx = max(3.0, min(97.0, nx))
        ny = max(3.0, min(97.0, ny))
        self.posMoved.emit(self._drag["id"], nx, ny)

    def mouseReleaseEvent(self, e):
        if self._drag is not None:
            self._drag = None
            self.setCursor(Qt.CursorShape.OpenHandCursor)
            self.posCommitted.emit()
            self.update()

    def leaveEvent(self, e):
        if self._drag is None:
            self.unsetCursor()


# --------------------------------------------------------------- strip part
class _PartDelegate(QStyledItemDelegate):
    """Menggambar kotak part ala strip film: garis gunting putus-putus + ikon ✂,
    nama part, waktu, tanda selesai. Part terpilih: latar putih, tulisan hitam."""

    def paint(self, p: QPainter, opt, index):
        row = index.row()
        n = index.data(Qt.ItemDataRole.UserRole + 2) or 1
        text = index.data(Qt.ItemDataRole.DisplayRole) or ""
        status = index.data(Qt.ItemDataRole.UserRole + 1) or ""
        r = QRectF(opt.rect)
        sel = bool(opt.state & QStyle.StateFlag.State_Selected)
        bg = QColor("#ffffff") if sel else QColor("#2a2a2a")
        fg = QColor("#000000") if sel else QColor("#ffffff")
        p.save()
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.fillRect(r, bg)
        # garis gunting (putus-putus) di antara part; ikon ✂ digambar PartStrip di atasnya
        if row > 0:
            x = r.left() + 1.5
            pen = QPen(QColor("#000000") if sel else QColor("#ffffff"))
            pen.setStyle(Qt.PenStyle.DashLine)
            pen.setWidthF(3.0)
            p.setPen(pen)
            p.drawLine(QPointF(x, r.top()), QPointF(x, r.bottom()))
        f = QFont(p.font())
        f.setPixelSize(15)
        f.setBold(False)
        p.setFont(f)
        p.setPen(fg)
        p.drawText(r.adjusted(8, 4, -8, -4),
                   int(Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextWordWrap), text)
        if status:
            p.setPen(QColor("#7dff8a") if status == "ok" else QColor("#ff8a7d"))
            p.drawText(r.adjusted(0, 4, -8, -4), int(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignTop),
                       "✓" if status == "ok" else "✕")
        p.restore()

    def sizeHint(self, opt, index):
        sz = index.data(Qt.ItemDataRole.SizeHintRole)
        if isinstance(sz, QSize) and sz.isValid():
            return sz
        return QSize(120, 64)


class PartStrip(QWidget):
    """Strip part: kotak-kotak bergaris gunting. Lebih dari 20 part jadi daftar ringkas."""
    partSelected = Signal(int)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.n = 0
        self.starts: list[float] = []
        self.ends: list[float] = []
        self._mode = "none"
        self._h = 0
        self._list: QListWidget | None = None
        self._grid: QListWidget | None = None
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setAccessibleName("Daftar part")

    def set_layout(self, layout: Layout, current: int):
        changed = (layout.n != self.n or
                   self.starts != [s for s, _ in layout.segments] or
                   self.ends != [e for _, e in layout.segments])
        self.n = layout.n
        self.starts = [s for s, _ in layout.segments]
        self.ends = [e for _, e in layout.segments]
        mode = "list" if self.n > 20 else ("strip" if self.n > 0 else "none")
        if changed or mode != self._mode:
            self._mode = mode
            self._rebuild(current)
        else:
            self.set_current(current)

    def _items_text(self, i: int) -> str:
        t = f"Part {i + 1}\n{_clock(self.starts[i])} - {_clock(self.ends[i])}"
        if i == self.n - 1 and self.n > 1:
            t += "  END"
        return t

    def _make_list(self, grid: bool) -> QListWidget:
        lst = QListWidget(self)
        lst.setObjectName("partList")
        lst.setFlow(QListWidget.Flow.LeftToRight)
        lst.setSpacing(0 if not grid else 4)
        lst.setWrapping(grid)
        lst.setResizeMode(QListWidget.ResizeMode.Adjust if grid else QListWidget.ResizeMode.Fixed)
        lst.setHorizontalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        lst.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        # strip film boleh digeser ke samping bila part tidak muat (seperti overflow-x:auto di mockup)
        lst.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded if not grid
                                          else Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        lst.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded if grid else Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        lst.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        lst.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        lst.setUniformItemSizes(True)
        lst.setFrameShape(QFrame.Shape.NoFrame)
        if grid:
            lst.setItemDelegate(QStyledItemDelegate(None))
            lst.setStyleSheet(
                "QListWidget#partList{background:#000000;border:1px solid #555555;border-radius:4px;padding:4px;}"
                "QListWidget#partList::item{background:#2a2a2a;color:#ffffff;border:0;border-radius:4px;}"
                "QListWidget#partList::item:selected{background:#ffffff;color:#000000;}"
                "QListWidget#partList::item:hover{border:0;}")
        else:
            d = _PartDelegate(lst)
            lst.setItemDelegate(d)
            lst.setStyleSheet(
                "QListWidget#partList{background:transparent;border:0;outline:0;}"
                "QListWidget#partList::item{border:0;padding:0;}"
                "QListWidget#partList QScrollBar:horizontal{height:8px;background:#000000;margin:0;}"
                "QListWidget#partList QScrollBar::handle:horizontal{background:#777777;min-width:24px;border-radius:4px;}"
                "QListWidget#partList QScrollBar::add-line:horizontal,"
                "QListWidget#partList QScrollBar::sub-line:horizontal{width:0;}"
                "QListWidget#partList QScrollBar::add-page:horizontal,"
                "QListWidget#partList QScrollBar::sub-page:horizontal{background:transparent;}")
        for i in range(self.n):
            if grid:
                it = QListWidgetItem(str(i + 1))
                it.setSizeHint(QSize(44, 32))
                it.setTextAlignment(int(Qt.AlignmentFlag.AlignCenter))
                it.setToolTip(f"Part {i + 1}: {_clock(self.starts[i])} - {_clock(self.ends[i])}")
            else:
                it = QListWidgetItem(self._items_text(i))
                it.setSizeHint(QSize(120, 64))
            it.setData(Qt.ItemDataRole.UserRole, i)
            it.setData(Qt.ItemDataRole.UserRole + 2, self.n)
            q = it.data(Qt.ItemDataRole.UserRole + 1)
            if grid:
                # tanda kecil ✓ / ✕ di daftar ringkas
                pass
            lst.addItem(it)
        lst.currentRowChanged.connect(self._on_row)
        return lst

    def _rebuild(self, current: int):
        for attr in ("_list", "_grid"):
            w = getattr(self, attr, None)
            if w is not None:
                w.blockSignals(True)
                w.hide()
                w.setParent(None)
                w.deleteLater()
                setattr(self, attr, None)
        if self._mode == "strip":
            self._list = self._make_list(False)
            self._list.setCurrentRow(current)
            self._list.show()
            self._h = 88
        elif self._mode == "list":
            self._grid = self._make_list(True)
            rows = min(5, max(1, (self.n + 11) // 12))
            self._h = 32 * rows + 4 * rows + 16
            self._grid.setCurrentRow(current)
            self._grid.show()
        else:
            self._h = 0
        self.setFixedHeight(self._h)
        self._layout_children()
        self.updateGeometry()

    def _on_row(self, row: int):
        if row >= 0:
            self.partSelected.emit(row)

    def set_current(self, idx0: int):
        lst = self._list or self._grid
        if lst is not None and lst.currentRow() != idx0:
            lst.blockSignals(True)
            lst.setCurrentRow(idx0)
            lst.blockSignals(False)

    def set_rendered(self, idx0: int, status: str):
        lst = self._list or self._grid
        if lst is None or not (0 <= idx0 < lst.count()):
            return
        it = lst.item(idx0)
        it.setData(Qt.ItemDataRole.UserRole + 1, status)
        if self._grid is not None:
            it.setText(f"{idx0 + 1} {'✓' if status == 'ok' else '✕'}")

    def clear_rendered(self):
        lst = self._list or self._grid
        if lst is None:
            return
        for i in range(lst.count()):
            it = lst.item(i)
            it.setData(Qt.ItemDataRole.UserRole + 1, "")
            if self._grid is not None:
                it.setText(str(i + 1))

    # jarak dalam strip film (meniru #tl di mockup: padding 17px 6px)
    _PAD_X = 6
    _PAD_Y = 17

    _SCROLLBAR_H = 8

    def _strip_item_h(self) -> int:
        """Tinggi kotak part di dalam strip (tanpa scrollbar)."""
        return max(24, self._h - 2 * self._PAD_Y)

    def _strip_scroll_h(self) -> int:
        """Tinggi scrollbar samping bila part tidak muat (seperti overflow-x:auto)."""
        w = self.width()
        inner_w = max(1, w - 2 * self._PAD_X)
        iw = max(104, inner_w // max(1, self.n))
        return self._SCROLLBAR_H if iw * max(1, self.n) > inner_w else 0

    def _layout_children(self):
        w = self.width()
        if self._list is not None:
            inner_w = max(1, w - 2 * self._PAD_X)
            iw = max(104, inner_w // max(1, self.n))
            scroll_h = self._strip_scroll_h()
            item_h = self._strip_item_h() - scroll_h
            self._list.setGeometry(self._PAD_X, self._PAD_Y, inner_w, item_h + scroll_h)
            for i in range(self._list.count()):
                self._list.item(i).setSizeHint(QSize(iw, item_h))
            self.update()
        elif self._grid is not None:
            self._grid.setGeometry(0, 0, w, self._h)

    # ------------------------------------------------------------ gambar film
    def paintEvent(self, ev):
        """Strip film: bingkai hitam bertepi perforasi (kotak-kotak) + ikon ✂ di titik potong."""
        if self._mode != "strip":
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, False)
        w, h = self.width(), self.height()
        p.fillRect(0, 0, w, h, QColor("#000000"))
        # tepi perforasi atas & bawah: 8px nyala, 10px mati (repeating-linear-gradient #fff7)
        perf = QColor(255, 255, 255, 119)  # #fff7
        x = self._PAD_X
        while x < w - self._PAD_X:
            bw = min(8, w - self._PAD_X - x)
            if bw > 0:
                p.fillRect(x, 5, bw, 5, perf)
                p.fillRect(x, h - 10, bw, 5, perf)
            x += 18
        # bingkai tipis #555
        p.setPen(QPen(QColor("#555555"), 1))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawRect(0, 0, w - 1, h - 1)
        # ikon ✂ di atas tiap garis potong
        if self._list is not None and self.n > 1:
            f = QFont(self.font())
            f.setPixelSize(16)
            p.setFont(f)
            p.setPen(QColor("#ffffff"))
            for i in range(1, self.n):
                it = self._list.item(i)
                if it is None:
                    continue
                rect = self._list.visualItemRect(it)
                cx = self._list.x() + rect.left()
                p.drawText(QRectF(cx - 10, self._PAD_Y - 19, 20, 18),
                           int(Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignBottom), "✂")
        p.end()

    def sizeHint(self) -> QSize:
        return QSize(520, self._h)

    def minimumSizeHint(self) -> QSize:
        return QSize(240, self._h)

    def resizeEvent(self, e):
        self._layout_children()
        super().resizeEvent(e)


# ------------------------------------------------------------------ pemutar
class _Decoder(threading.Thread):
    """Pengambil frame cadangan (FFmpeg) bila video tidak bisa diputar pemutar bawaan."""

    def __init__(self, on_frame, ffmpeg: str, path: str, width: int = 480):
        super().__init__(daemon=True)
        self.on_frame = on_frame
        self.ffmpeg = ffmpeg
        self.path = path
        self.width = width
        self._stop = threading.Event()
        self._wake = threading.Event()
        self._t = 0.0

    def seek(self, t: float):
        self._t = max(0.0, float(t))
        self._wake.set()

    def stop(self):
        self._stop.set()
        self._wake.set()

    def run(self):
        import subprocess
        from .. import ffmpeg_utils as fu
        while not self._stop.is_set():
            if not self._wake.wait(0.5):
                continue
            self._wake.clear()
            if self._stop.is_set():
                break
            t = self._t
            cmd = [self.ffmpeg, "-hide_banner", "-loglevel", "error", "-nostats",
                   "-ss", f"{t:.3f}", "-i", self.path, "-frames:v", "1",
                   "-vf", f"scale={self.width}:-2", "-f", "image2pipe", "-vcodec", "png", "-"]
            try:
                res = subprocess.run(cmd, capture_output=True, timeout=30, **fu._no_window_kwargs())
            except Exception:
                continue
            if self._stop.is_set():
                break
            if res.returncode == 0 and res.stdout:
                img = QImage.fromData(res.stdout, "PNG")
                if not img.isNull():
                    self.on_frame(img, t)


class PreviewPanel(QWidget):
    """Panel kanan: preview + strip part. Selalu terlihat."""
    partSelected = Signal(int)
    posMoved = Signal(str, float, float)
    posCommitted = Signal()
    selected = Signal(str)
    # dikirim dari thread latar (dekoder cadangan / ambil gambar) ke UI dengan aman
    frameDecoded = Signal(QImage)
    staticReady = Signal(QImage, str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("stageCol")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.frameDecoded.connect(self._apply_decoded)
        self.staticReady.connect(self._apply_static)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(16, 14, 16, 10)
        lay.setSpacing(8)

        self.hint_lbl = controls.label("Hasilnya akan seperti ini", "stageHint", parent=self)
        self.hint_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lay.addWidget(self.hint_lbl)

        self.canvas = PreviewCanvas(self)
        self.canvas.posMoved.connect(self.posMoved)
        self.canvas.posCommitted.connect(self.posCommitted)
        self.canvas.selected.connect(self.selected)
        lay.addWidget(self.canvas, 1)

        self.status_lbl = controls.label("", "stageHint", parent=self)
        self.status_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lay.addWidget(self.status_lbl)

        self.strip = PartStrip(self)
        self.strip.partSelected.connect(self._on_part)
        lay.addWidget(self.strip)

        self.player = None
        self.audio = None
        self.sink = None
        self._decoder: _Decoder | None = None
        self._video_path = ""
        self._dur = 0.0
        self._fps = 30.0
        self._part_start = 0.0
        self._part_end = 0.0
        self._want_play = False
        self._frames_ok = 0
        self._play_timer = QTimer(self)
        self._play_timer.setInterval(50)
        self._play_timer.timeout.connect(self._tick)
        self._fallback_origin = 0.0
        self._fallback_pos = 0.0
        self._fallback_pending = False
        self._fallback_busy = False
        self._live_frame: QImage | None = None
        self._static_frame: QImage | None = None
        self._static_key = None

    # ----------------------------------------------------------- pemutar
    def ensure_player(self):
        if self.player is not None:
            return
        from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer, QVideoSink
        self.player = QMediaPlayer(self)
        self.audio = QAudioOutput(self)
        self.player.setAudioOutput(self.audio)
        self.sink = QVideoSink(self)
        self.player.setVideoSink(self.sink)
        self.sink.videoFrameChanged.connect(self._on_frame)
        self.player.mediaStatusChanged.connect(self._on_status)
        self.player.errorOccurred.connect(self._on_error)

    def load_video(self, path: str, duration: float, fps: float):
        self.stop()
        self._video_path = path or ""
        self._dur = float(duration or 0)
        self._fps = float(fps or 30)
        self._frames_ok = 0
        self._live_frame = None
        self._static_frame = None
        self._static_key = None
        self._stop_decoder()
        self.ensure_player()
        if self.player.source().toLocalFile() == self._video_path and self._video_path:
            return
        self.player.setSource(QUrl())
        self.player.setPosition(0)
        if self._video_path and os.path.isfile(self._video_path):
            self.player.setSource(QUrl.fromLocalFile(self._video_path))

    def _stop_decoder(self):
        if self._decoder is not None:
            self._decoder.stop()
            self._decoder = None
        self._fallback_busy = False
        self._fallback_pending = False

    def stop(self):
        self._want_play = False
        self._play_timer.stop()
        if self.player is not None:
            self.player.pause()

    def toggle_play(self):
        if not self._video_path:
            return
        if self._want_play:
            self.stop()
        else:
            self.play_from(self._part_start)

    def play_from(self, t: float):
        if not self._video_path:
            return
        t = max(0.0, min(float(t), max(0.0, self._dur - 0.05)))
        self._want_play = True
        if self._frames_ok > 0 and self.player is not None:
            self.player.setPosition(int(t * 1000))
            self.player.play()
        else:
            # coba pemutar bawaan; bila tidak ada frame dalam 0,7 detik -> cadangan
            if self.player is not None and self.player.isAvailable():
                self.player.setPosition(int(t * 1000))
                self.player.play()
                QTimer.singleShot(700, lambda tt=t: self._maybe_fallback(tt))
            else:
                self._start_fallback(t)
        self._play_timer.start()

    def _maybe_fallback(self, t):
        if self._want_play and self._frames_ok == 0:
            self._start_fallback(t)

    def set_part(self, start: float, end: float):
        was_playing = self._want_play
        self.stop()
        self._part_start, self._part_end = float(start), float(end)
        if self._frames_ok > 0 and self.player is not None:
            self.player.setPosition(int(max(0.0, start) * 1000))
        elif self._decoder is not None:
            self._decoder.seek(start)
        else:
            # ambil gambar contoh untuk awal part
            self._static_key = None
            self._static_frame = None
            self.request_static_frame(max(0.0, start))
        if was_playing:
            self.play_from(start)

    def current_time(self) -> float:
        if self._frames_ok > 0 and self.player is not None:
            return self.player.position() / 1000.0
        return self._fallback_pos

    # ---------------------------------------------------------- callback
    def _on_frame(self, frame):
        img = frame.toImage()
        if img.isNull():
            return
        self._frames_ok += 1
        self.status_lbl.setText("")
        self._live_frame = img
        if self._decoder is not None:
            self._stop_decoder()
        self.canvas.set_frame(img)

    def _on_error(self, err, msg):
        pass

    def _on_status(self, st):
        from PySide6.QtMultimedia import QMediaPlayer
        if st == QMediaPlayer.MediaStatus.LoadedMedia and self._want_play and self.player is not None:
            self.player.setPosition(int(self._part_start * 1000))

    def _start_fallback(self, t: float):
        ff = config.ffmpeg_path()
        if not ff or not self._video_path:
            return
        self._stop_decoder()
        self._fallback_pos = t
        self._fallback_origin = time.monotonic()
        self._decoder = _Decoder(self._on_decoded, ff, self._video_path)
        self._decoder.start()
        self._request_decoded(t)
        self.status_lbl.setText("Video diputar dengan cara cadangan.")
        self._play_timer.start()

    def _request_decoded(self, t: float):
        if self._decoder is None:
            return
        self._fallback_busy = True
        self._decoder.seek(t)

    def _on_decoded(self, img: QImage, t: float):
        try:
            self.frameDecoded.emit(img)
        except RuntimeError:
            pass

    def _apply_decoded(self, img: QImage):
        self._fallback_busy = False
        self._live_frame = img
        self.canvas.set_frame(img)

    def _tick(self):
        if not self._want_play:
            self._play_timer.stop()
            return
        if self._frames_ok > 0 and self.player is not None:
            pos = self.player.position() / 1000.0
            if pos >= self._part_end - 0.02:
                self.player.setPosition(int(self._part_start * 1000))
        elif self._decoder is not None and self._decoder.is_alive():
            elapsed = time.monotonic() - self._fallback_origin
            pos = self._fallback_pos + elapsed
            if pos >= self._part_end:
                self._fallback_pos = self._part_start
                self._fallback_origin = time.monotonic()
                self._request_decoded(self._part_start)
            elif not self._fallback_busy and elapsed >= 1.0 / max(1.0, self._fps):
                self._fallback_pos = pos
                self._fallback_origin = time.monotonic()
                self._request_decoded(pos)

    # -------------------------------------------------------------- frame
    def _preview_frame(self, state: ProjectState, layout: Layout, idx0: int):
        """Gambar contoh (FFmpeg) untuk awal part bila pemutar belum punya frame."""
        if self._live_frame is not None:
            return self._live_frame
        path = state.video_path
        if not path or not os.path.isfile(path):
            return None
        start, end = layout.segments[idx0]
        key = (path, round(start, 2))
        if self._static_key == key and self._static_frame is not None:
            return self._static_frame
        self.request_static_frame(start, key)
        return None

    def request_static_frame(self, t: float, key=None):
        path = self._video_path
        ff = config.ffmpeg_path()
        if not path or not ff or not os.path.isfile(path):
            return
        if key is None:
            key = (path, round(t, 2))
        if self._static_key == key:
            return
        self._static_key = key

        def work():
            from .. import ffmpeg_utils as fu
            data = fu.grab_frame(ff, path, max(0.0, t), width=480)
            if not data:
                return
            img = QImage.fromData(data, "PNG")
            if img.isNull():
                return
            try:
                self.staticReady.emit(img, repr(key))
            except RuntimeError:
                pass
        threading.Thread(target=work, daemon=True).start()

    def _apply_static(self, img: QImage, key: str):
        if key != repr(self._static_key):
            return
        self._static_frame = img
        if self._live_frame is None:
            self.canvas.set_frame(img)

    # -------------------------------------------------------------- tampil
    def _on_part(self, idx0: int):
        self.partSelected.emit(idx0)

    def update_content(self, state: ProjectState, layout: Layout, idx0: int):
        img = self._live_frame
        if img is None:
            img = self._preview_frame(state, layout, idx0)
        if img is None:
            img = self._static_frame if self._static_key == (state.video_path, round(layout.segments[idx0][0], 2)) else None
        self.canvas.set_content(state, idx0, layout.n, img)
        self.strip.set_layout(layout, idx0)
        start, end = layout.segments[idx0]
        if (start, end) != (self._part_start, self._part_end):
            self.set_part(start, end)

    def set_safe_visible(self, on: bool):
        self.canvas.show_safe = bool(on)
        self.canvas.update()

    def refresh_style(self):
        self.canvas.refresh_style()
        self.status_lbl.setStyleSheet("")
        self.hint_lbl.setStyleSheet("")
        self.update()

    def show_status(self, text: str):
        self.status_lbl.setText(text)

    def shutdown(self):
        self.stop()
        self._stop_decoder()
        if self.player is not None:
            try:
                self.player.setSource(QUrl())
            except Exception:
                pass
