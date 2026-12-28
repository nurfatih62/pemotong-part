"""Layar export: preview part yang sedang dibuat + bar progres + persentase."""
from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QHBoxLayout, QLabel, QProgressBar, QPushButton, QVBoxLayout, QWidget

from .. import theme
from ..state import Layout, ProjectState
from .preview import PreviewPanel
from . import controls


class ExportView(QWidget):
    cancelClicked = Signal()
    pauseClicked = Signal()
    backClicked = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("root")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)

        top = QWidget(self)
        top.setObjectName("exportTop")
        tl = QHBoxLayout(top)
        tl.setContentsMargins(24, 16, 24, 8)
        tl.setSpacing(12)
        self.title_lbl = QLabel("Membuat video", top)
        self.title_lbl.setObjectName("h2")
        self.title_lbl.setWordWrap(True)
        tl.addWidget(self.title_lbl, 1)
        self.pause_btn = QPushButton("Jeda", top)
        self.pause_btn.setObjectName("secBtn")
        self.pause_btn.setMinimumHeight(52)
        self.pause_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.pause_btn.clicked.connect(self.pauseClicked.emit)
        tl.addWidget(self.pause_btn)
        self.cancel_btn = QPushButton("Batalkan", top)
        self.cancel_btn.setObjectName("secBtn")
        self.cancel_btn.setMinimumHeight(52)
        self.cancel_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.cancel_btn.clicked.connect(self.cancelClicked.emit)
        tl.addWidget(self.cancel_btn)
        lay.addWidget(top)

        body = QHBoxLayout()
        body.setContentsMargins(24, 4, 24, 12)
        body.setSpacing(18)
        left = QVBoxLayout()
        left.setSpacing(10)
        self.part_lbl = QLabel("", self)
        self.part_lbl.setObjectName("fieldLabel")
        self.part_lbl.setWordWrap(True)
        left.addWidget(self.part_lbl)
        self.bar = QProgressBar(self)
        self.bar.setRange(0, 1000)
        self.bar.setTextVisible(False)
        self.bar.setFixedHeight(18)
        self.bar.setStyleSheet(
            "QProgressBar{background:%s;border:0;border-radius:9px;}"
            "QProgressBar::chunk{background:%s;border-radius:9px;}" % (
                theme.current()["line"], theme.current()["accent"]))
        left.addWidget(self.bar)
        self.pct_lbl = QLabel("0%", self)
        self.pct_lbl.setObjectName("h2")
        left.addWidget(self.pct_lbl)
        self.detail_lbl = controls.label("", "hint", parent=self)
        left.addWidget(self.detail_lbl)
        left.addStretch(1)
        self.list_lbl = QLabel("", self)
        self.list_lbl.setObjectName("hint")
        self.list_lbl.setWordWrap(True)
        left.addWidget(self.list_lbl)
        body.addLayout(left, 1)

        self.preview = PreviewPanel(self)
        body.addWidget(self.preview, 1)
        lay.addLayout(body, 1)
        self._pct = 0
        self._finished = False

    def set_progress(self, pct: float, title: str = "", detail: str = ""):
        self._pct = max(0.0, min(100.0, pct))
        self.bar.setValue(int(self._pct * 10))
        self.pct_lbl.setText(f"{int(self._pct)}%")
        if title:
            self.part_lbl.setText(title)
        self.detail_lbl.setText(detail or "")

    def set_part_status(self, part_no: int, n: int, status: str, message: str = ""):
        base = f"Part {part_no} dari {n}"
        if status == "ok":
            self.list_lbl.setText(f"✓ {base} selesai.")
        elif status == "fail":
            self.list_lbl.setText(f"✕ {base} gagal. {message}")
        else:
            self.list_lbl.setText(f"Sedang membuat {base}…")

    def set_paused(self, paused: bool):
        self.pause_btn.setText("Lanjutkan" if paused else "Jeda")
        self.title_lbl.setText("Render dijeda" if paused else "Membuat video")

    def _on_cancel_click(self):
        if self._finished:
            self.backClicked.emit()
        else:
            self.cancelClicked.emit()

    def set_finished(self, ok: bool, title: str, detail: str):
        self.title_lbl.setText(title)
        self.detail_lbl.setText(detail)
        self.pause_btn.setVisible(False)
        self.cancel_btn.setText("Kembali")
        self._finished = True

    def reset(self):
        self._finished = False
        self.title_lbl.setText("Membuat video")
        self.pause_btn.setVisible(True)
        self.pause_btn.setText("Jeda")
        self.pause_btn.setEnabled(True)
        self.cancel_btn.setText("Batalkan")
        self.pct_lbl.setText("0%")
        self.bar.setValue(0)
        self.detail_lbl.setText("")
        self.part_lbl.setText("")
        self.list_lbl.setText("")

    def refresh_style(self):
        self.bar.setStyleSheet(
            "QProgressBar{background:%s;border:0;border-radius:9px;}"
            "QProgressBar::chunk{background:%s;border-radius:9px;}" % (
                theme.current()["line"], theme.current()["accent"]))
