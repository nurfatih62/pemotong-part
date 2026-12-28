"""Kotak pilih (dropdown) buatan sendiri: terbuka ke atas atau ke bawah sesuai ruang,
mendukung keyboard (panah, Enter, Esc). Pengganti QComboBox."""
from __future__ import annotations

from PySide6.QtCore import QEvent, QPoint, QRect, QSize, Qt, Signal
from PySide6.QtGui import QColor, QKeyEvent, QPainter, QPolygon
from PySide6.QtWidgets import (QFrame, QPushButton, QVBoxLayout, QWidget)
from PySide6.QtGui import QFontMetrics, QGuiApplication

from .. import theme


class _Popup(QFrame):
    chosen = Signal(int)
    closed = Signal()

    def __init__(self, parent: QWidget):
        super().__init__(parent, Qt.WindowType.Popup | Qt.WindowType.FramelessWindowHint |
                         Qt.WindowType.NoDropShadowWindowHint)
        self.setObjectName("ddPopup")
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(6, 6, 6, 6)
        lay.setSpacing(2)
        self.buttons: list[QPushButton] = []
        self._lay = lay

    def set_options(self, labels: list[str], selected: int, width: int):
        for b in self.buttons:
            b.deleteLater()
        self.buttons.clear()
        for i, text in enumerate(labels):
            b = QPushButton(text, self)
            b.setObjectName("ddOpt")
            b.setProperty("selected", "true" if i == selected else "false")
            b.setAttribute(Qt.WidgetAttribute.WA_Hover, True)
            b.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.setFixedWidth(max(60, width - 12))
            b.clicked.connect(lambda _=False, k=i: self.chosen.emit(k))
            b.installEventFilter(self)
            self._lay.addWidget(b)
            self.buttons.append(b)
        self.setFixedWidth(width)

    def eventFilter(self, obj, ev):
        if ev.type() == QEvent.Type.KeyPress and isinstance(obj, QKeyEvent):
            self.keyPressEvent(ev)
            return True
        return super().eventFilter(obj, ev)

    def keyPressEvent(self, e: QKeyEvent):
        btns = self.buttons
        if not btns:
            self.close()
            return
        cur = btns.index(QGuiApplication.focusObject()) if QGuiApplication.focusObject() in btns else -1
        k = e.key()
        if k in (Qt.Key.Key_Down, Qt.Key.Key_Up):
            step = 1 if k == Qt.Key.Key_Down else -1
            if cur < 0:
                cur = 0 if step > 0 else len(btns) - 1
            else:
                cur = (cur + step) % len(btns)
            btns[cur].setFocus(Qt.FocusReason.TabFocusReason)
            self.ensureVisible(btns[cur])
        elif k in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            if cur >= 0:
                self.chosen.emit(cur)
        elif k in (Qt.Key.Key_Escape, Qt.Key.Key_Tab):
            e.accept()
            self.close()
        elif k == Qt.Key.Key_Home:
            btns[0].setFocus(Qt.FocusReason.TabFocusReason)
        elif k == Qt.Key.Key_End:
            btns[-1].setFocus(Qt.FocusReason.TabFocusReason)
        else:
            super().keyPressEvent(e)

    def ensureVisible(self, w: QWidget):
        # popup tumbuh sesuai isi; cukup pastikan item yang difokus kelihatan di layar
        if w is None:
            return
        scr = QGuiApplication.screenAt(w.mapToGlobal(w.rect().center())) or QGuiApplication.primaryScreen()
        if scr is None:
            return
        avail = scr.availableGeometry()
        g = w.mapToGlobal(QPoint(0, 0))
        if g.y() < avail.top():
            self.move(self.x(), self.y() + (avail.top() - g.y()))
        elif g.y() + w.height() > avail.bottom():
            self.move(self.x(), self.y() - (g.y() + w.height() - avail.bottom()))


class DropDown(QPushButton):
    """Pengganti QComboBox. items: list of (value, label)."""
    changed = Signal(str)

    def __init__(self, items: list[tuple[str, str]], value: str | None = None, parent=None):
        super().__init__(parent)
        self.setObjectName("dd")
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setAttribute(Qt.WidgetAttribute.WA_Hover, True)
        self.setAccessibleName("")
        self._items = list(items)
        self._value = value if value is not None else (items[0][0] if items else "")
        self._popup: _Popup | None = None
        self.clicked.connect(self.toggle)
        self._update_text()

    # ------------------------------------------------------------------ api
    def value(self) -> str:
        return self._value

    def setValue(self, v: str, emit: bool = False):
        if any(val == v for val, _ in self._items):
            changed = v != self._value
            self._value = v
            self._update_text()
            if emit and changed:
                self.changed.emit(self._value)
        return self._value

    def setItems(self, items: list[tuple[str, str]], value: str | None = None):
        self._items = list(items)
        if value is None:
            value = self._value
        self._value = value if any(v == value for v, _ in self._items) else (
            self._items[0][0] if self._items else "")
        self._update_text()

    def text(self) -> str:
        for v, lbl in self._items:
            if v == self._value:
                return lbl
        return ""

    def _update_text(self):
        self.setText(self.text())

    # --------------------------------------------------------------- visual
    def paintEvent(self, ev):
        super().paintEvent(ev)
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        pen = p.pen()
        pen.setColor(QColor(theme.current()["ink"]))
        pen.setWidthF(2.6)
        p.setPen(pen)
        cx = self.width() - 24
        cy = self.height() / 2
        s = 6.0
        if self._popup is not None:
            # panah ke atas
            p.drawPolyline(QPolygon([QPoint(int(cx - s), int(cy + s * 0.8)),
                                     QPoint(int(cx), int(cy - s * 0.8)),
                                     QPoint(int(cx + s), int(cy + s * 0.8))]))
        else:
            p.drawPolyline(QPolygon([QPoint(int(cx - s), int(cy - s * 0.8)),
                                     QPoint(int(cx), int(cy + s * 0.8)),
                                     QPoint(int(cx + s), int(cy - s * 0.8))]))
        p.end()

    def sizeHint(self) -> QSize:
        fm = QFontMetrics(self.font())
        w = fm.horizontalAdvance(self.text()) + 70
        return QSize(max(w, 160), 50)

    def minimumSizeHint(self) -> QSize:
        return QSize(120, 48)

    # ---------------------------------------------------------------- popup
    def toggle(self):
        if self._popup is not None:
            self.close_popup()
        else:
            self.open_popup()

    def open_popup(self):
        if self._popup is not None:
            try:
                if self._popup.isVisible():
                    return
            except RuntimeError:
                self._popup = None
        win = self.window()
        pop = _Popup(win)
        labels = [lbl for _, lbl in self._items]
        sel = next((i for i, (v, _) in enumerate(self._items) if v == self._value), 0)
        width = max(self.width(), 220)
        pop.set_options(labels, sel, width)
        pop.adjustSize()
        w = width
        h = pop.sizeHint().height()

        # posisi global lalu relatif terhadap jendela (popup adalah anak jendela)
        top_left = self.mapToGlobal(QPoint(0, 0))
        screen = QGuiApplication.screenAt(top_left) or QGuiApplication.primaryScreen()
        avail = screen.availableGeometry() if screen else QRect(0, 0, 1920, 1080)
        below = avail.bottom() - (top_left.y() + self.height())
        above = top_left.y() - avail.top()
        up = h > below - 8 and above > below
        x = min(max(top_left.x(), avail.left()), avail.right() - w)
        if up:
            y = top_left.y() - h - 6
        else:
            y = top_left.y() + self.height() + 6
        y = max(avail.top(), min(y, avail.bottom() - h))
        local = win.mapFromGlobal(QPoint(x, y))
        pop.move(local)
        self._popup = pop
        pop.chosen.connect(self._choose)
        pop.closed.connect(self._popup_closed)
        pop.show()
        pop.raise_()
        if pop.buttons:
            pop.buttons[max(0, sel)].setFocus(Qt.FocusReason.PopupFocusReason)
        self.update()

    def _choose(self, idx: int):
        if 0 <= idx < len(self._items):
            val = self._items[idx][0]
            self.close_popup()
            if val != self._value:
                self._value = val
                self._update_text()
                self.changed.emit(val)
        else:
            self.close_popup()

    def _popup_closed(self):
        self._popup = None
        self.update()

    def close_popup(self):
        pop = self._popup
        self._popup = None
        if pop is not None:
            try:
                pop.close()
            except RuntimeError:
                # popup sudah ditutup/dihapus Qt (mis. jendela disembunyikan)
                pass
        self.update()

    def hideEvent(self, e):
        self.close_popup()
        super().hideEvent(e)

    def keyPressEvent(self, e: QKeyEvent):
        k = e.key()
        if k in (Qt.Key.Key_Down, Qt.Key.Key_Up) and self._popup is None:
            self.open_popup()
            return
        if k in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space) and self._popup is None:
            self.open_popup()
            return
        super().keyPressEvent(e)
