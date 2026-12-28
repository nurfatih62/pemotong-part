"""Kontrol kecil: label, centang besar, slider, tombol warna, dan lipatan (details)."""
from __future__ import annotations

from PySide6.QtCore import QPoint, QSize, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import (QColorDialog, QFrame, QHBoxLayout, QLabel, QPushButton,
                               QSizePolicy, QSlider, QVBoxLayout, QWidget)


def label(text: str = "", obj: str = "", wrap: bool = True, parent=None) -> QLabel:
    lb = QLabel(text, parent)
    if obj:
        lb.setObjectName(obj)
    lb.setWordWrap(wrap)
    return lb


def field_label(text: str, parent=None) -> QLabel:
    lb = QLabel(text, parent)
    lb.setObjectName("fieldLabel")
    lb.setWordWrap(True)
    return lb


def hint(text: str, obj: str = "hint", parent=None) -> QLabel:
    lb = QLabel(text, parent)
    lb.setObjectName(obj)
    lb.setWordWrap(True)
    return lb


class Check(QPushButton):
    """Kotak centang besar dengan label di kanan."""
    toggled_ = Signal(bool)

    def __init__(self, text: str, checked: bool = False, parent=None):
        super().__init__(parent)
        self.setObjectName("chk")
        self.setCheckable(True)
        self.setChecked(bool(checked))
        self._text = text
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setAttribute(Qt.WidgetAttribute.WA_Hover, True)
        self.setStyleSheet("QPushButton#chk{border:0;background:transparent;padding:6px 0;text-align:left;font-weight:400;min-height:44px;}"
                           "QPushButton#chk:focus{background:transparent;border:0;}"
                           "QPushButton#chk:hover{color:inherit;}")
        self.toggled.connect(self._on_toggled)
        self.setAccessibleName(text)

    def text(self) -> str:
        return self._text

    def setText(self, t: str):
        self._text = t
        self.update()

    def _on_toggled(self, v: bool):
        self.update()
        self.toggled_.emit(v)

    def sizeHint(self) -> QSize:
        fm = self.fontMetrics()
        return QSize(40 + fm.horizontalAdvance(self._text) + 8, max(44, fm.height() + 14))

    def minimumSizeHint(self) -> QSize:
        return QSize(min(self.sizeHint().width(), 200), 44)

    def paintEvent(self, ev):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        pal = self.palette()
        enabled = self.isEnabled()
        box = 28
        y = (self.height() - box) / 2
        rect = (QPoint(int(2), int(y)), QSize(box, box))
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        col = pal.buttonText().color()
        if not enabled:
            col = pal.color(pal.ColorGroup.Disabled, pal.ColorRole.ButtonText)
        if self.isChecked():
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(col)
            p.drawRoundedRect(2, int(y), box, box, 4, 4)
            pen = QPen(pal.base().color() if enabled else pal.window().color())
            pen.setWidthF(4.0)
            pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
            p.setPen(pen)
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawPolyline([QPoint(8, int(y + 14)), QPoint(13, int(y + 19)), QPoint(23, int(y + 8))])
        else:
            pen = QPen(pal.mid().color())
            pen.setWidthF(2.2)
            p.setPen(pen)
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRoundedRect(3, int(y) + 1, box - 2, box - 2, 4, 4)
        p.setPen(col)
        f = self.font()
        f.setWeight(f.Weight.Normal)
        p.setFont(f)
        p.drawText(44, 0, self.width() - 46, self.height(),
                   int(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft |
                       Qt.TextFlag.TextWordWrap | Qt.TextFlag.TextWrapAnywhere), self._text)
        p.end()


class WrapButton(QPushButton):
    """Tombol kecil yang teksnya boleh turun baris (untuk layar sempit)."""

    def __init__(self, text: str, parent=None):
        super().__init__(parent)
        self._text = text
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setAttribute(Qt.WidgetAttribute.WA_Hover, True)
        self.setAccessibleName(text)
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.setMinimumHeight(44)

    def text(self) -> str:
        return self._text

    def setText(self, t: str):
        self._text = t
        self.updateGeometry()
        self.update()

    def sizeHint(self) -> QSize:
        fm = self.fontMetrics()
        return QSize(fm.horizontalAdvance(self._text) + 16, max(44, fm.height() + 22))

    def minimumSizeHint(self) -> QSize:
        return QSize(120, 44)

    def paintEvent(self, ev):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        pal = self.palette()
        enabled = self.isEnabled()
        col = pal.buttonText().color()
        if not enabled:
            col = pal.color(pal.ColorGroup.Disabled, pal.ColorRole.ButtonText)
        r = self.rect().adjusted(4, 2, -4, -2)
        flags = (int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter |
                     Qt.TextFlag.TextWordWrap | Qt.TextFlag.TextWrapAnywhere))
        p.setPen(col)
        p.setFont(self.font())
        p.drawText(r, flags, self._text)
        p.end()


class ColorButton(QPushButton):
    """Tombol pilih warna: kotak warna + kode hex. Membuka pemilih warna."""
    changed = Signal(str)

    def __init__(self, value: str = "#000000", parent=None):
        super().__init__(parent)
        self.setObjectName("colorBtn")
        self._value = value if self._valid(value) else "#000000"
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.clicked.connect(self._pick)
        self.setAccessibleName("Pilih warna")
        self._refresh()

    @staticmethod
    def _valid(v: str) -> bool:
        return isinstance(v, str) and len(v) == 7 and v.startswith("#")

    def value(self) -> str:
        return self._value

    def setValue(self, v: str, emit: bool = False):
        if self._valid(v) and v.lower() != self._value:
            self._value = v.lower()
            self._refresh()
            if emit:
                self.changed.emit(self._value)

    def _refresh(self):
        self.setText(self._value.upper())

    def _pick(self):
        c = QColorDialog.getColor(QColor(self._value), self.window(), "Pilih warna",
                                  QColorDialog.ColorDialogOption.DontUseNativeDialog)
        if c.isValid():
            v = c.name().lower()
            if v != self._value:
                self._value = v
                self._refresh()
                self.changed.emit(v)

    def paintEvent(self, ev):
        super().paintEvent(ev)
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        x, y, s = 14, (self.height() - 30) // 2, 30
        pen = QPen(self.palette().mid().color())
        pen.setWidthF(2)
        p.setPen(pen)
        p.setBrush(QColor(self._value))
        p.drawRoundedRect(x, y, s, s, 5, 5)
        p.end()


class Slider(QSlider):
    """Slider angka dengan nilai tampil di kanan label."""

    def __init__(self, minimum: int, maximum: int, value: int, parent=None):
        super().__init__(Qt.Orientation.Horizontal, parent)
        self.setRange(minimum, maximum)
        self.setValue(value)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setSingleStep(1)
        self.setPageStep(max(1, (maximum - minimum) // 10))
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def sizeHint(self) -> QSize:
        return QSize(260, 40)

    def minimumSizeHint(self) -> QSize:
        return QSize(120, 40)

    def keyPressEvent(self, e):
        k = e.key()
        if k in (Qt.Key.Key_Left, Qt.Key.Key_Right, Qt.Key.Key_Up, Qt.Key.Key_Down,
                 Qt.Key.Key_Home, Qt.Key.Key_End, Qt.Key.Key_PageUp, Qt.Key.Key_PageDown):
            super().keyPressEvent(e)
            return
        e.ignore()


class Fold(QWidget):
    """Bagian lipat (seperti <details>): judul bisa diklik untuk buka/tutup."""
    toggled_ = Signal(bool)

    def __init__(self, title: str, content: QWidget, opened: bool = False, parent=None):
        super().__init__(parent)
        self._open = opened
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        self.btn = QPushButton(self)
        self.btn.setObjectName("foldBtn")
        self.btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.btn.clicked.connect(self.toggle)
        self.btn.setAccessibleName(title)
        lay.addWidget(self.btn)
        self._title = title
        self.body = content
        self.body.setParent(self)
        lay.addWidget(self.body)
        self._update()
        self.toggled_.connect(lambda _v: None)

    def isOpen(self) -> bool:
        return self._open

    def setOpen(self, v: bool):
        if v != self._open:
            self._open = v
            self._update()
            self.toggled_.emit(v)

    def toggle(self):
        self.setOpen(not self._open)

    def _update(self):
        self.btn.setText(("▾  " if self._open else "▸  ") + self._title)
        self.body.setVisible(self._open)


def hbox(*widgets, spacing: int = 12, margins=(0, 0, 0, 0)) -> QWidget:
    w = QWidget()
    lay = QHBoxLayout(w)
    lay.setContentsMargins(*margins)
    lay.setSpacing(spacing)
    for x in widgets:
        if x is None:
            lay.addStretch(1)
        elif isinstance(x, QWidget):
            lay.addWidget(x)
        else:
            lay.addLayout(x)
    return w


def vbox(*widgets, spacing: int = 12, margins=(0, 0, 0, 0)) -> QWidget:
    w = QWidget()
    lay = QVBoxLayout(w)
    lay.setContentsMargins(*margins)
    lay.setSpacing(spacing)
    for x in widgets:
        if x is None:
            lay.addStretch(1)
        elif isinstance(x, QWidget):
            lay.addWidget(x)
        else:
            lay.addLayout(x)
    return w


def separator() -> QFrame:
    f = QFrame()
    f.setFrameShape(QFrame.Shape.HLine)
    f.setFrameShadow(QFrame.Shadow.Plain)
    f.setStyleSheet("color: #888;")
    f.setFixedHeight(1)
    return f
