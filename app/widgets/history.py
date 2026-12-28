"""Halaman Riwayat: pekerjaan sekarang + video sebelumnya, tombol Buka dan Hapus dengan konfirmasi."""
from __future__ import annotations

import os
from datetime import datetime

from PySide6.QtCore import QPointF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QFont, QImage, QPainter, QPainterPath, QPen, QPolygonF
from PySide6.QtWidgets import (QFrame, QHBoxLayout, QLabel, QPushButton, QScrollArea,
                               QSizePolicy, QVBoxLayout, QWidget)

from .. import theme
from ..widgets import controls

STATUS_TEXT = {
    "draft": "Belum selesai",
    "rendering": "Sedang diproses",
    "done": "Selesai",
    "failed": "Gagal",
}


def _when(iso: str) -> str:
    try:
        dt = datetime.fromisoformat(iso)
    except (TypeError, ValueError):
        return ""
    today = datetime.now().date()
    if dt.date() == today:
        return f"Hari ini {dt.strftime('%H:%M')}"
    return dt.strftime("%d %b %Y, %H:%M")


class Thumb(QWidget):
    """Gambar kecil sampul proyek (atau gambar pengganti)."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedSize(54, 96)
        self._img: QImage | None = None

    def set_image(self, img: QImage | None):
        self._img = img
        self.update()

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        path = QPainterPath()
        path.addRoundedRect(0, 0, self.width(), self.height(), 6, 6)
        p.setClipPath(path)
        if self._img is not None and not self._img.isNull():
            img = self._img
            sc = max(self.width() / img.width(), self.height() / img.height())
            w, h = img.width() * sc, img.height() * sc
            p.drawImage(int((self.width() - w) / 2), int((self.height() - h) / 2), img.scaled(
                int(w), int(h), Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation))
            p.fillRect(self.rect(), QColor(0, 0, 0, 70))
        else:
            p.fillRect(self.rect(), QColor("#222222"))
            p.fillRect(0, int(self.height() * 0.33), self.width(), int(self.height() * 0.34), QColor("#777777"))
        # segitiga "putar" digambar manual supaya tidak bergantung pada font ikon
        cx, cy = self.width() / 2.0, self.height() / 2.0
        tri = QPolygonF([QPointF(cx - 8, cy - 11), QPointF(cx - 8, cy + 11), QPointF(cx + 11, cy)])
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(255, 255, 255, 235))
        p.drawPolygon(tri)
        p.end()


class HistCard(QFrame):
    openRequested = Signal(int)
    deleteRequested = Signal(int)

    def __init__(self, info: dict, thumb: QImage | None, now: bool = False, parent=None):
        super().__init__(parent)
        self.info = info
        self.setObjectName("nowCard" if now else "histCard")
        outer = QVBoxLayout(self)
        outer.setContentsMargins(14, 14, 14, 14)
        outer.setSpacing(10)
        row = QHBoxLayout()
        row.setSpacing(16)
        self.thumb = Thumb(self)
        self.thumb.set_image(thumb)
        row.addWidget(self.thumb, 0, Qt.AlignmentFlag.AlignVCenter)

        col = QVBoxLayout()
        col.setSpacing(2)
        self.title = QLabel(info.get("title") or "Tanpa judul", self)
        self.title.setObjectName("histTitle")
        self.title.setWordWrap(True)
        self.meta = QLabel(self._meta_text(info, now), self)
        self.meta.setObjectName("histMeta")
        self.meta.setWordWrap(True)
        col.addWidget(self.title)
        col.addWidget(self.meta)
        row.addLayout(col, 1)

        self.act = QWidget(self)
        act_l = QHBoxLayout(self.act)
        act_l.setContentsMargins(0, 0, 0, 0)
        act_l.setSpacing(8)
        self.open_btn = QPushButton("Lanjutkan" if now else "Buka", self.act)
        self.open_btn.setObjectName("goBtn" if now else "secBtn")
        self.open_btn.setMinimumHeight(52)
        self.open_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.open_btn.clicked.connect(lambda: self.openRequested.emit(int(info["id"])))
        act_l.addWidget(self.open_btn)
        self.del_btn = None
        if not now:
            self.del_btn = QPushButton("Hapus", self.act)
            self.del_btn.setObjectName("delBtn")
            self.del_btn.setMinimumHeight(52)
            self.del_btn.setCursor(Qt.CursorShape.PointingHandCursor)
            self.del_btn.clicked.connect(self._ask_delete)
            act_l.addWidget(self.del_btn)
        row.addWidget(self.act, 0, Qt.AlignmentFlag.AlignVCenter)
        outer.addLayout(row)

        # baris konfirmasi hapus
        self.ask = QWidget(self)
        ask_l = QHBoxLayout(self.ask)
        ask_l.setContentsMargins(0, 0, 0, 0)
        ask_l.setSpacing(8)
        q = QLabel("Hapus video ini dari riwayat? File video aslinya tidak ikut terhapus.", self.ask)
        q.setObjectName("askLabel")
        q.setWordWrap(True)
        ask_l.addWidget(q, 1)
        self.yes_btn = QPushButton("Ya, hapus", self.ask)
        self.yes_btn.setObjectName("yesBtn")
        self.yes_btn.setMinimumHeight(52)
        self.yes_btn.clicked.connect(self._confirmed)
        self.no_btn = QPushButton("Tidak", self.ask)
        self.no_btn.setObjectName("secBtn")
        self.no_btn.setMinimumHeight(52)
        self.no_btn.clicked.connect(self._cancel_delete)
        ask_l.addWidget(self.yes_btn)
        ask_l.addWidget(self.no_btn)
        self.ask.setVisible(False)
        outer.addWidget(self.ask)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)

    @staticmethod
    def _meta_text(info: dict, now: bool) -> str:
        kind = info.get("kind") or "Serial"
        total = int(info.get("total_parts") or 0)
        done = int(info.get("finished_parts") or 0)
        st = info.get("status") or "draft"
        parts = f"{total} part" if total else "belum dipotong"
        if st == "done" and total:
            status = "Selesai"
        elif st == "rendering":
            status = f"Sedang diproses ({done} dari {total} part selesai)"
        elif st == "failed":
            status = "Gagal"
        else:
            status = f"Belum selesai (langkah {int(info.get('step') or 1)} dari 5)"
        when = _when(info.get("updated_at") or "")
        bits = [kind, parts, status]
        if now:
            bits.insert(2, f"berhenti di langkah {int(info.get('step') or 1)} dari 5")
            bits = bits[:3]
        if when and not now:
            bits.append(when)
        return ". ".join(bits)

    def _ask_delete(self):
        self.act.setVisible(False)
        self.ask.setVisible(True)
        self.no_btn.setFocus()

    def _cancel_delete(self):
        self.ask.setVisible(False)
        self.act.setVisible(True)
        if self.del_btn is not None:
            self.del_btn.setFocus()

    def _confirmed(self):
        self.deleteRequested.emit(int(self.info["id"]))

    def refresh_style(self):
        self.thumb.update()


class HistoryPage(QWidget):
    openProject = Signal(int)
    resumeProject = Signal()
    deleteProject = Signal(int)
    newProject = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("panelBody")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        self.scroll = QScrollArea(self)
        self.scroll.setWidgetResizable(True)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        outer.addWidget(self.scroll)
        self.body = QWidget()
        self.scroll.setWidget(self.body)
        lay = QVBoxLayout(self.body)
        lay.setContentsMargins(24, 20, 24, 24)
        lay.setSpacing(10)
        self.wrap = QWidget(self.body)
        self.wrap.setMaximumWidth(820)
        lay.addWidget(self.wrap, 0, Qt.AlignmentFlag.AlignHCenter)
        wl = QVBoxLayout(self.wrap)
        wl.setContentsMargins(0, 0, 0, 0)
        wl.setSpacing(12)
        h2 = QLabel("Riwayat video", self.wrap)
        h2.setObjectName("h2")
        h2.setWordWrap(True)
        wl.addWidget(h2)
        self.h3_now = QLabel("Sedang dikerjakan", self.wrap)
        self.h3_now.setObjectName("histH3")
        wl.addWidget(self.h3_now)
        self.now_holder = QVBoxLayout()
        self.now_holder.setSpacing(12)
        wl.addLayout(self.now_holder)
        self.now_empty = QLabel("Belum ada yang sedang dikerjakan.", self.wrap)
        self.now_empty.setObjectName("hint")
        wl.addWidget(self.now_empty)
        self.h3_prev = QLabel("Sebelumnya", self.wrap)
        self.h3_prev.setObjectName("histH3")
        wl.addWidget(self.h3_prev)
        self.prev_holder = QVBoxLayout()
        self.prev_holder.setSpacing(12)
        wl.addLayout(self.prev_holder)
        self.empty = QLabel("Belum ada video sebelumnya.", self.wrap)
        self.empty.setObjectName("hint")
        wl.addWidget(self.empty)
        wl.addStretch(1)
        self._cards: list[HistCard] = []

    def set_data(self, now_info: dict | None, now_thumb: QImage | None,
                 items: list[dict], thumbs: dict):
        """items: daftar proyek (tanpa yang sedang dikerjakan). thumbs: id -> QImage."""
        for c in self._cards:
            c.setParent(None)
            c.deleteLater()
        self._cards.clear()
        while self.now_holder.count():
            it = self.now_holder.takeAt(0)
            if it.widget() is not None:
                it.widget().deleteLater()
        while self.prev_holder.count():
            it = self.prev_holder.takeAt(0)
            if it.widget() is not None:
                it.widget().deleteLater()

        if now_info is not None:
            card = HistCard(now_info, now_thumb, now=True, parent=self.wrap)
            card.openRequested.connect(lambda _pid: self.resumeProject.emit())
            self.now_holder.addWidget(card)
            self._cards.append(card)
            self.now_empty.setVisible(False)
        else:
            self.now_empty.setVisible(True)

        for info in items:
            card = HistCard(info, thumbs.get(int(info["id"])), now=False, parent=self.wrap)
            card.openRequested.connect(self.openProject.emit)
            card.deleteRequested.connect(self.deleteProject.emit)
            self.prev_holder.addWidget(card)
            self._cards.append(card)
        self.empty.setVisible(not items)

    def refresh_style(self):
        for c in self._cards:
            c.refresh_style()
