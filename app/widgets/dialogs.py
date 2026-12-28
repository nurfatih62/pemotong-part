"""Aplikasi kecil: dialog konfirmasi, overlay progres, dan pemberitahuan singkat (toast)."""
from __future__ import annotations

from PySide6.QtCore import QEventLoop, QObject, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import (QDialog, QFrame, QHBoxLayout, QLabel, QProgressBar,
                               QPushButton, QVBoxLayout, QWidget)


class ConfirmDialog(QDialog):
    """Dialog tanya dengan tombol besar. confirmText adalah jawaban 'ya'."""

    def __init__(self, parent: QWidget, title: str, body: str, confirm_text: str = "Ya",
                 cancel_text: str = "Batal", danger: bool = False):
        super().__init__(parent)
        self.setObjectName("confirmDlg")
        self.setWindowTitle(title)
        self.setModal(True)
        self.setWindowFlag(Qt.WindowType.WindowContextHelpButtonHint, False)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(28, 24, 28, 20)
        lay.setSpacing(14)
        t = QLabel(title, self)
        t.setObjectName("dlgTitle")
        t.setWordWrap(True)
        b = QLabel(body, self)
        b.setObjectName("dlgBody")
        b.setWordWrap(True)
        b.setTextFormat(Qt.TextFormat.PlainText)
        lay.addWidget(t)
        lay.addWidget(b)
        row = QHBoxLayout()
        row.setSpacing(10)
        row.addStretch(1)
        self.cancel = QPushButton(cancel_text, self)
        self.cancel.setObjectName("secBtn")
        self.cancel.setMinimumHeight(52)
        self.cancel.clicked.connect(self.reject)
        self.ok = QPushButton(confirm_text, self)
        self.ok.setObjectName("yesBtn" if danger else "goBtn")
        self.ok.setMinimumHeight(52)
        self.ok.clicked.connect(self.accept)
        self.ok.setDefault(True)
        row.addWidget(self.cancel)
        row.addWidget(self.ok)
        lay.addLayout(row)
        self.setMinimumWidth(420)
        self.setMaximumWidth(560)
        self.cancel.setFocus()

    @staticmethod
    def ask(parent, title, body, confirm_text="Ya", cancel_text="Batal", danger=False) -> bool:
        d = ConfirmDialog(parent, title, body, confirm_text, cancel_text, danger)
        return d.exec() == QDialog.DialogCode.Accepted


class LoadingOverlay(QWidget):
    """Layar gelap berisi teks + bar progres + persentase (untuk export/membuka proyek)."""
    cancelRequested = Signal()

    def __init__(self, parent: QWidget):
        super().__init__(parent)
        self.setObjectName("loadOverlay")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self._title = ""
        self._detail = ""
        self._pct = 0.0
        self._cancellable = False

        outer = QVBoxLayout(self)
        outer.setAlignment(Qt.AlignmentFlag.AlignCenter)
        box = QWidget(self)
        box.setMaximumWidth(460)
        outer.addWidget(box, 0, Qt.AlignmentFlag.AlignCenter)
        lay = QVBoxLayout(box)
        lay.setContentsMargins(10, 10, 10, 10)
        lay.setSpacing(10)
        self.lblTitle = QLabel(box)
        self.lblTitle.setObjectName("ovTitle")
        self.lblTitle.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.lblTitle.setWordWrap(True)
        self.lblTitle.setMaximumWidth(460)
        self.bar = QProgressBar(box)
        self.bar.setRange(0, 1000)
        self.bar.setTextVisible(False)
        self.bar.setFixedHeight(18)
        self.bar.setFixedWidth(360)
        self.bar.setStyleSheet(
            "QProgressBar{background:rgba(255,255,255,0.2);border:0;border-radius:9px;}"
            "QProgressBar::chunk{background:#ffffff;border-radius:9px;}")
        self.lblPct = QLabel("0%", box)
        self.lblPct.setObjectName("ovPct")
        self.lblPct.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.lblDetail = QLabel("", box)
        self.lblDetail.setWordWrap(True)
        self.lblDetail.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.lblDetail.setMaximumWidth(460)
        self.lblDetail.setStyleSheet("color:#dddddd;font-size:16px;")
        self.btnCancel = QPushButton("Batalkan", box)
        self.btnCancel.setObjectName("ovCancel")
        self.btnCancel.setMinimumHeight(52)
        self.btnCancel.setStyleSheet(
            "QPushButton#ovCancel{background:transparent;color:#fff;border:2px solid #fff;border-radius:6px;padding:6px 20px;}"
            "QPushButton#ovCancel:hover{background:rgba(255,255,255,0.15);}"
            "QPushButton#ovCancel:focus{border-color:#fff;background:rgba(255,255,255,0.25);}")
        self.btnCancel.clicked.connect(self._ask_cancel)
        self.btnClose = QPushButton("Tutup", box)
        self.btnClose.setObjectName("ovClose")
        self.btnClose.setMinimumHeight(52)
        self.btnClose.setStyleSheet(self.btnCancel.styleSheet().replace("ovCancel", "ovClose"))
        self.btnClose.clicked.connect(self._close)
        lay.addWidget(self.lblTitle, 0, Qt.AlignmentFlag.AlignHCenter)
        lay.addWidget(self.bar, 0, Qt.AlignmentFlag.AlignHCenter)
        lay.addWidget(self.lblPct, 0, Qt.AlignmentFlag.AlignHCenter)
        lay.addWidget(self.lblDetail, 0, Qt.AlignmentFlag.AlignHCenter)
        lay.addWidget(self.btnCancel, 0, Qt.AlignmentFlag.AlignHCenter)
        lay.addWidget(self.btnClose, 0, Qt.AlignmentFlag.AlignHCenter)
        self.hide()

    def paintEvent(self, ev):
        p = QPainter(self)
        p.fillRect(self.rect(), QColor(0, 0, 0, 220))
        p.end()

    # ------------------------------------------------------------------ api
    def start(self, title: str, detail: str = "", cancellable: bool = False):
        self._title = title
        self._detail = detail
        self._pct = 0.0
        self._cancellable = cancellable
        self.lblTitle.setText(title)
        self.lblDetail.setText(detail)
        self.lblDetail.setVisible(bool(detail))
        self.lblPct.setText("0%")
        self.bar.setValue(0)
        self.btnCancel.setVisible(cancellable)
        self.btnClose.setVisible(False)
        self._refresh_geometry()
        self.show()
        self.raise_()

    def set_progress(self, pct: float, title: str | None = None, detail: str | None = None):
        self._pct = max(0.0, min(100.0, float(pct)))
        self.bar.setValue(int(self._pct * 10))
        self.lblPct.setText(f"{int(self._pct)}%")
        if title is not None:
            self._title = title
            self.lblTitle.setText(title)
        if detail is not None:
            self._detail = detail
            self.lblDetail.setText(detail)
            self.lblDetail.setVisible(bool(detail))

    def finish(self, title: str | None = None, detail: str | None = None, can_close: bool = True):
        """Tampilkan hasil akhir (boleh ditutup) atau langsung sembunyikan."""
        if not can_close:
            self.hide()
            return
        if title is not None:
            self.lblTitle.setText(title)
        if detail is not None:
            self.lblDetail.setText(detail)
            self.lblDetail.setVisible(bool(detail))
        self.btnCancel.setVisible(False)
        self.btnClose.setVisible(True)
        self.btnClose.setFocus()
        self.raise_()

    def _ask_cancel(self):
        if self._cancellable:
            self.btnCancel.setEnabled(False)
            self.btnCancel.setText("Membatalkan…")
            self.cancelRequested.emit()

    def _close(self):
        self.btnClose.setVisible(False)
        self.hide()

    def keyPressEvent(self, e):
        if e.key() == Qt.Key.Key_Escape:
            if self.btnCancel.isVisible() and self.btnCancel.isEnabled():
                self._ask_cancel()
            elif self.btnClose.isVisible():
                self._close()
            return
        super().keyPressEvent(e)

    def _refresh_geometry(self):
        p = self.parentWidget()
        if p is not None:
            self.setGeometry(p.rect())
            self.raise_()


class Toast(QFrame):
    """Pemberitahuan singkat di bawah tengah layar."""

    def __init__(self, parent: QWidget):
        super().__init__(parent)
        self.setObjectName("toast")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        self.lbl = QLabel("", self)
        self.lbl.setObjectName("toastText")
        self.lbl.setWordWrap(True)
        lay.addWidget(self.lbl)
        self.hide()
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self.hide)
        self.setMaximumWidth(640)

    def show_text(self, text: str, ms: int = 3500):
        self.lbl.setText(text)
        self.adjustSize()
        self.reposition()
        self.show()
        self.raise_()
        self._timer.start(ms)

    def reposition(self):
        p = self.parentWidget()
        if p is None:
            return
        w = min(self.sizeHint().width(), p.width() - 40)
        self.setFixedWidth(w)
        self.adjustSize()
        x = (p.width() - self.width()) // 2
        y = p.height() - self.height() - 28
        self.move(max(0, x), max(0, y))
