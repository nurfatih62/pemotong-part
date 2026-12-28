"""Lima langkah pengaturan di kolom kiri: Video, Potong, Latar, Tulisan, Simpan."""
from __future__ import annotations

from PySide6.QtCore import QEvent, Qt, QTimer, Signal
from PySide6.QtWidgets import (QGridLayout, QHBoxLayout, QLabel, QLineEdit, QPushButton,
                               QScrollArea, QSizePolicy, QSpinBox, QVBoxLayout, QWidget)

from .. import config
from ..state import (BG_MODES, KINDS, MAX_PARTS, MIN_PART_SECONDS, TITLE_POS, BY_MODES,
                     ProjectState, Layout, clock, estimate_bytes, human_duration, human_size,
                     output_dir, total_duration)
from . import controls
from .controls import Check, ColorButton, Fold, Slider
from .dropdown import DropDown

KIND_ITEMS = [("Serial", "Serial (ada episode)"), ("Film", "Film")]
POS_ITEMS = [("side", "Di samping season dan episode"),
             ("above", "Di atas season dan episode"),
             ("below", "Di bawah season dan episode")]
BY_ITEMS = [("n", "Menurut jumlah part"), ("d", "Menurut lama tiap part")]
OVERLAP_ITEMS = [("0", "Tanpa ulangan"), ("2", "Ulang 2 detik"), ("3", "Ulang 3 detik")]
IMG_COUNT_ITEMS = [("1", "Satu gambar"), ("2", "Dua gambar (atas dan bawah)")]
FONT_ITEMS = [(name, label) for name, label in config.TEXT_FONTS]
FMT_ITEMS = [("short", "Singkat (S1 E1)"), ("long", "Lengkap (Season 1 Episode 1)"),
             ("own", "Tulis sendiri")]

STEP_TITLES = [
    "Video mana yang mau dipotong?",
    "Mau dibagi jadi berapa part?",
    "Mau latar yang mana?",
    "Mau ada tulisan tambahan?",
    "Sudah siap disimpan?",
]
NEXT_TEXT = ["Lanjut: Potong", "Lanjut: Latar", "Lanjut: Tulisan", "Lanjut: Simpan", ""]

MODE_CAPTIONS = {
    "blur": "Buram",
    "color": "Warna polos",
    "image": "Gambar sendiri",
    "none": "Horizontal saja",
}
MODE_HINTS = {
    "blur": "Latar diambil dari video itu sendiri lalu diburamkan. Paling aman dan rapi.",
    "color": "Latar berwarna polos pilihanmu.",
    "image": "Latar dari gambar pilihanmu. Bisa satu gambar, atau dua gambar untuk atas dan bawah.",
    "none": "Video dibiarkan mendatar 16:9 tanpa latar, tanpa bagian vertikal.",
}


class ModeButton(QPushButton):
    """Tombol latar dengan gambar contoh kecil di atas tulisan."""

    def __init__(self, mode: str, parent=None):
        super().__init__(MODE_CAPTIONS[mode], parent)
        self.mode = mode
        self.setCheckable(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setMinimumHeight(118)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setAccessibleName(MODE_CAPTIONS[mode])
        # lebar mengikuti sel grid; jangan pernah minta lebar lebih dari itu
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)

    def paintEvent(self, ev):
        # gambar sendiri: kotak contoh di atas, tulisan di bawah (boleh 2 baris)
        from PySide6.QtGui import QPainter, QPen, QColor
        from PySide6.QtCore import QRectF
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = self.rect()
        checked = self.isChecked()
        pal = self.palette()
        bg = pal.color(pal.ColorRole.Button)
        border = pal.color(pal.ColorRole.Mid)
        text_col = pal.color(pal.ColorRole.ButtonText)
        if checked:
            bg = pal.color(pal.ColorRole.Window)
            border = pal.color(pal.ColorRole.Highlight)
        p.setPen(QPen(border, 4 if checked else 2))
        p.setBrush(bg)
        p.drawRoundedRect(QRectF(r).adjusted(1, 1, -1, -1), 8, 8)

        # kotak contoh kecil (meniru latar buram / warna)
        cw = min(84, max(0, r.width() - 40))
        cx = (r.width() - cw) / 2
        cy = 14
        ch = 40
        if self.mode == "blur":
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(pal.color(pal.ColorRole.Mid))
            p.drawRoundedRect(QRectF(cx, cy, cw, ch), 6, 6)
            p.setBrush(pal.color(pal.ColorRole.Dark))
            p.drawRect(QRectF(cx + cw * 0.28, cy + 4, cw * 0.44, ch - 8))
        elif self.mode == "color":
            p.setPen(QPen(border, 2))
            p.setBrush(pal.color(pal.ColorRole.Dark))
            p.drawRoundedRect(QRectF(cx, cy, cw, ch), 6, 6)
        elif self.mode == "image":
            p.setPen(QPen(border, 2))
            p.setBrush(pal.color(pal.ColorRole.Base))
            p.drawRoundedRect(QRectF(cx, cy, cw, ch), 6, 6)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(pal.color(pal.ColorRole.Mid))
            p.drawRect(QRectF(cx + 18, cy + 6, cw - 36, ch - 12))
        else:  # none (horizontal)
            p.setPen(QPen(border, 2))
            p.setBrush(pal.color(pal.ColorRole.Base))
            p.drawRoundedRect(QRectF(cx, cy + 6, cw, ch - 12), 6, 6)

        # tulisan
        f = self.font()
        f.setWeight(f.Weight.Bold)
        p.setFont(f)
        p.setPen(text_col)
        tr = QRectF(8, cy + ch + 6, r.width() - 16, r.height() - (cy + ch + 6) - 8)
        p.drawText(tr, int(Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop |
                           Qt.TextFlag.TextWordWrap | Qt.TextFlag.TextWrapAnywhere), self.text())
        p.end()

    def minimumSizeHint(self):
        # tombol boleh lebih sempit dari teksnya; teks akan turun baris (lihat paintEvent)
        s = super().minimumSizeHint()
        s.setWidth(120)
        s.setHeight(max(118, s.height()))
        return s

    def sizeHint(self):
        s = super().sizeHint()
        s.setHeight(max(118, s.height()))
        return s


class PartSpinBox(QSpinBox):
    """Kotak angka jumlah part: angka di tengah, tanpa garis kursor yang mengganggu.

    QSpinBox biasa menggambar garis kursor di samping angka. Di sini kotak teksnya dibuat
    hanya-baca (kursor hilang) dan ketikan angka ditangani sendiri lewat keyPressEvent.
    """

    def __init__(self, parent=None):
        super().__init__(parent)
        le = self.lineEdit()
        if le is not None:
            le.setReadOnly(True)
            le.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self._typing = ""
        self._typing_timer = QTimer(self)
        self._typing_timer.setSingleShot(True)
        self._typing_timer.setInterval(1200)
        self._typing_timer.timeout.connect(self._reset_typing)

    def _reset_typing(self):
        self._typing = ""

    def _clear_selection(self):
        le = self.lineEdit()
        if le is not None:
            le.deselect()
            le.setCursorPosition(0)

    def showEvent(self, e):
        super().showEvent(e)
        self._clear_selection()

    def event(self, e):
        r = super().event(e)
        if e.type() in (QEvent.Type.FocusIn, QEvent.Type.FocusOut, QEvent.Type.MouseButtonRelease,
                        QEvent.Type.ShortcutOverride, QEvent.Type.Paint):
            self._clear_selection()
        return r

    def paintEvent(self, e):
        # sebelum menggambar, pastikan tidak ada teks terpilih (yang tampak seperti kotak hitam)
        self._clear_selection()
        super().paintEvent(e)

    def keyPressEvent(self, e):
        k = e.key()
        if Qt.Key.Key_0 <= k <= Qt.Key.Key_9:
            d = chr(k)
            cand = int((self._typing + d) or "0")
            if self._typing and cand > self.maximum():
                cand = int(d)
            if cand >= self.minimum():
                self.setValue(min(self.maximum(), cand))
            self._typing = str(self.value()) if str(self.value()) != d else d
            if self._typing == "0" and self.minimum() > 0:
                self._typing = ""
            self._typing_timer.start()
            return
        if k in (Qt.Key.Key_Up, Qt.Key.Key_Down, Qt.Key.Key_Left, Qt.Key.Key_Right,
                 Qt.Key.Key_Backspace, Qt.Key.Key_Delete):
            self._typing = ""
        super().keyPressEvent(e)

    def focusOutEvent(self, e):
        self._typing = ""
        super().focusOutEvent(e)

    def mousePressEvent(self, e):
        self._typing = ""
        # klik mouse langsung di angka harus memindahkan fokus ke kotak ini,
        # supaya ketikan angka berikutnya masuk ke sini (bukan ke kontrol lain)
        if not self.hasFocus():
            self.setFocus(Qt.FocusReason.MouseFocusReason)
        super().mousePressEvent(e)


class StepsPanel(QWidget):
    """Kolom kiri: lima langkah + tombol Kembali/Lanjut + baris catatan."""

    stepChanged = Signal(int)
    prevClicked = Signal()
    nextClicked = Signal()
    backClicked = Signal()
    nextPageClicked = Signal()
    changed = Signal()                 # ada perubahan nilai (untuk undo/autosave)
    importClicked = Signal()
    importDropped = Signal(str)
    exportClicked = Signal()
    cancelExportClicked = Signal()
    pauseExportClicked = Signal()
    copyCaptionClicked = Signal()
    newClicked = Signal()
    bgModeClicked = Signal(str)
    colorChanged = Signal(str)
    pickImageClicked = Signal(int)     # 1 = gambar utama/atas, 2 = bawah
    clearImageClicked = Signal(int)
    pickLogoClicked = Signal()
    removeLogoClicked = Signal()
    changeOutputClicked = Signal()
    silenceToggled = Signal(bool)
    previewPlayClicked = Signal()
    previewStepClicked = Signal(int)   # -1 / +1
    safeToggled = Signal(bool)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("leftCol")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        # ---- bar langkah
        self.step_bar = QWidget(self)
        self.step_bar.setObjectName("stepsBar")
        sb = QHBoxLayout(self.step_bar)
        sb.setContentsMargins(24, 20, 24, 0)
        sb.setSpacing(4)
        self.step_btns: list[QPushButton] = []
        for i, t in enumerate(["1. Video", "2. Potong", "3. Latar", "4. Tulisan", "5. Simpan"]):
            b = QPushButton(t, self.step_bar)
            b.setObjectName("stepBtn")
            b.setProperty("st", "")
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
            b.clicked.connect(lambda _=False, k=i + 1: self._on_step_click(k))
            sb.addWidget(b, 1)
            self.step_btns.append(b)
        outer.addWidget(self.step_bar)

        # ---- area scroll
        self.scroll = QScrollArea(self)
        self.scroll.setWidgetResizable(True)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.scroll.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        outer.addWidget(self.scroll, 1)
        self.body = QWidget()
        self.body.setObjectName("scrollBody")
        self.scroll.setWidget(self.body)
        self.bl = QVBoxLayout(self.body)
        self.bl.setContentsMargins(24, 16, 24, 8)
        self.bl.setSpacing(14)
        self.title_lbl = QLabel(STEP_TITLES[0], self.body)
        self.title_lbl.setObjectName("h2")
        self.title_lbl.setWordWrap(True)
        self.bl.addWidget(self.title_lbl)

        self.pages: list[QWidget] = []
        for i in range(5):
            w = QWidget(self.body)
            w.setObjectName("page")
            pl = QVBoxLayout(w)
            pl.setContentsMargins(0, 0, 0, 0)
            pl.setSpacing(12)
            self.pages.append(w)
            self.bl.addWidget(w)
            getattr(self, f"_build_step{i + 1}")(pl)
        self.bl.addStretch(1)

        # ---- baris catatan (di luar area scroll)
        self.note_wrap = QWidget(self)
        self.note_wrap.setObjectName("noteWrap")
        nl = QVBoxLayout(self.note_wrap)
        nl.setContentsMargins(24, 4, 24, 0)
        self.note_lbl = QLabel("", self.note_wrap)
        self.note_lbl.setObjectName("note")
        self.note_lbl.setWordWrap(True)
        self.note_lbl.setTextFormat(Qt.TextFormat.PlainText)
        self.note_lbl.setVisible(False)
        nl.addWidget(self.note_lbl)
        outer.addWidget(self.note_wrap)

        # ---- tombol navigasi (selalu di bawah)
        self.nav = QWidget(self)
        self.nav.setObjectName("navBar")
        nav_l = QHBoxLayout(self.nav)
        nav_l.setContentsMargins(24, 10, 24, 14)
        nav_l.setSpacing(10)
        self.back_btn = QPushButton("Kembali", self.nav)
        self.back_btn.setObjectName("secBtn")
        self.back_btn.setMinimumHeight(56)
        self.back_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.back_btn.clicked.connect(self.backClicked.emit)
        self.next_btn = QPushButton(NEXT_TEXT[0], self.nav)
        self.next_btn.setObjectName("nextBtn")
        self.next_btn.setMinimumHeight(56)
        self.next_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.next_btn.clicked.connect(self.nextClicked.emit)
        nav_l.addWidget(self.back_btn, 1)
        nav_l.addWidget(self.next_btn, 2)
        outer.addWidget(self.nav)

        self._step = 1
        self._updating = False
        self._nudge_cb = None
        self._connect()

    # =============================================================== bangun
    def _build_step1(self, pl: QVBoxLayout):
        self.import_btn = QPushButton("Pilih video", self.body)
        self.import_btn.setObjectName("bigBtn")
        self.import_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.import_btn.clicked.connect(self.importClicked.emit)
        pl.addWidget(self.import_btn)
        self.picked_lbl = QLabel("Belum ada video yang dipilih.", self.body)
        self.picked_lbl.setObjectName("pickedLabel")
        self.picked_lbl.setWordWrap(True)
        pl.addWidget(self.picked_lbl)
        self.info_lbl = QLabel("", self.body)
        self.info_lbl.setObjectName("infoBox")
        self.info_lbl.setWordWrap(True)
        self.info_lbl.setTextFormat(Qt.TextFormat.PlainText)
        pl.addWidget(self.info_lbl)
        self.repick_btn = QPushButton("Pilih ulang file video", self.body)
        self.repick_btn.setObjectName("secBtn")
        self.repick_btn.setMinimumHeight(52)
        self.repick_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.repick_btn.clicked.connect(self.importClicked.emit)
        self.repick_btn.setVisible(False)
        pl.addWidget(self.repick_btn)

        pl.addWidget(controls.field_label("Judul", self.body))
        self.title_edit = QLineEdit(self.body)
        self.title_edit.setPlaceholderText("Contoh: Petualangan di Gunung")
        self.title_edit.setAccessibleName("Judul video")
        self.title_edit.setMaxLength(200)
        pl.addWidget(self.title_edit)

        pl.addWidget(controls.field_label("Ini serial atau film?", self.body))
        self.kind_dd = DropDown(KIND_ITEMS, "Serial", self.body)
        self.kind_dd.setAccessibleName("Jenis video")
        pl.addWidget(self.kind_dd)

        self.se_box = QWidget(self.body)
        g = QGridLayout(self.se_box)
        g.setContentsMargins(0, 0, 0, 0)
        g.setHorizontalSpacing(12)
        g.setVerticalSpacing(6)
        g.addWidget(controls.field_label("Season", self.se_box), 0, 0)
        g.addWidget(controls.field_label("Episode", self.se_box), 0, 1)
        self.season_spin = QSpinBox(self.se_box)
        self.season_spin.setRange(1, 9999)
        self.season_spin.setAccessibleName("Season")
        self.episode_spin = QSpinBox(self.se_box)
        self.episode_spin.setRange(1, 9999)
        self.episode_spin.setAccessibleName("Episode")
        g.addWidget(self.season_spin, 1, 0)
        g.addWidget(self.episode_spin, 1, 1)
        g.addWidget(controls.field_label("Letak judul", self.se_box), 2, 0, 1, 2)
        self.pos_dd = DropDown(POS_ITEMS, "side", self.se_box)
        self.pos_dd.setAccessibleName("Letak judul")
        g.addWidget(self.pos_dd, 3, 0, 1, 2)
        pl.addWidget(self.se_box)

    def _build_step2(self, pl: QVBoxLayout):
        self.count_row = QWidget(self.body)
        r = QHBoxLayout(self.count_row)
        r.setContentsMargins(0, 0, 0, 0)
        r.setSpacing(12)
        self.minus_btn = QPushButton("−", self.count_row)
        self.minus_btn.setObjectName("stepBig")
        self.minus_btn.setAccessibleName("Kurangi jumlah part")
        self.minus_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.minus_btn.clicked.connect(lambda: self._bump(-1))
        self.count_spin = PartSpinBox(self.count_row)
        self.count_spin.setObjectName("countSpin")
        self.count_spin.setRange(1, MAX_PARTS)
        self.count_spin.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.count_spin.setAccessibleName("Jumlah part")
        self.count_spin.setMinimumHeight(72)
        self.count_spin.setKeyboardTracking(False)
        self.plus_btn = QPushButton("+", self.count_row)
        self.plus_btn.setObjectName("stepBig")
        self.plus_btn.setAccessibleName("Tambah jumlah part")
        self.plus_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.plus_btn.clicked.connect(lambda: self._bump(1))
        r.addWidget(self.minus_btn)
        r.addWidget(self.count_spin, 1)
        r.addWidget(self.plus_btn)
        pl.addWidget(self.count_row)

        self.parts_info = QLabel("", self.body)
        self.parts_info.setObjectName("hint")
        self.parts_info.setWordWrap(True)
        pl.addWidget(self.parts_info)

        # pengaturan lain (boleh dilewati)
        box = QWidget(self.body)
        bl = QVBoxLayout(box)
        bl.setContentsMargins(0, 0, 0, 6)
        bl.setSpacing(10)
        bl.addWidget(controls.field_label("Cara membagi", box))
        self.by_dd = DropDown(BY_ITEMS, "n", box)
        self.by_dd.setAccessibleName("Cara membagi")
        bl.addWidget(self.by_dd)
        self.dur_box = QWidget(box)
        dl = QVBoxLayout(self.dur_box)
        dl.setContentsMargins(0, 0, 0, 0)
        dl.setSpacing(6)
        dl.addWidget(controls.field_label("Lama tiap part (detik)", self.dur_box))
        self.dur_spin = QSpinBox(self.dur_box)
        self.dur_spin.setRange(MIN_PART_SECONDS, 36000)
        self.dur_spin.setSuffix(" detik")
        self.dur_spin.setAccessibleName("Lama tiap part dalam detik")
        self.dur_spin.setKeyboardTracking(False)
        dl.addWidget(self.dur_spin)
        bl.addWidget(self.dur_box)
        bl.addWidget(controls.field_label("Sambungan antar part", box))
        self.overlap_dd = DropDown(OVERLAP_ITEMS, "0", box)
        self.overlap_dd.setAccessibleName("Sambungan antar part")
        bl.addWidget(self.overlap_dd)
        self.silence_chk = Check("Potong saat suara jeda", False, box)
        self.silence_chk.setAccessibleName("Potong saat suara jeda")
        bl.addWidget(self.silence_chk)
        self.silence_hint = QLabel(
            "Titik potong digeser ke jeda suara terdekat supaya potongan tidak memutus kalimat.",
            box)
        self.silence_hint.setObjectName("hint")
        self.silence_hint.setWordWrap(True)
        self.silence_hint.setVisible(False)
        bl.addWidget(self.silence_hint)
        self.fold2 = Fold("Pengaturan lain (opsional)", box, False, self.body)
        pl.addWidget(self.fold2)

    def _build_step3(self, pl: QVBoxLayout):
        self.mode_btns: dict[str, ModeButton] = {}
        grid = QGridLayout()
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setHorizontalSpacing(10)
        grid.setVerticalSpacing(10)
        order = ["blur", "color", "image", "none"]
        for i, m in enumerate(order):
            b = ModeButton(m, self.body)
            # satu pilihan aktif: klik tombol lain otomatis melepas yang lama
            b.setAutoExclusive(True)
            b.clicked.connect(lambda _=False, mm=m: self.bgModeClicked.emit(mm))
            grid.addWidget(b, i // 2, i % 2)
            self.mode_btns[m] = b
        pl.addLayout(grid)
        self.mode_hint = QLabel(MODE_HINTS["blur"], self.body)
        self.mode_hint.setObjectName("hint")
        self.mode_hint.setWordWrap(True)
        pl.addWidget(self.mode_hint)

        self.color_box = QWidget(self.body)
        cl = QVBoxLayout(self.color_box)
        cl.setContentsMargins(0, 0, 0, 0)
        cl.setSpacing(6)
        cl.addWidget(controls.field_label("Pilih warna", self.color_box))
        self.color_btn = ColorButton("#000000", self.color_box)
        self.color_btn.setMinimumHeight(56)
        cl.addWidget(self.color_btn)
        pl.addWidget(self.color_box)

        self.image_box = QWidget(self.body)
        il = QVBoxLayout(self.image_box)
        il.setContentsMargins(0, 0, 0, 0)
        il.setSpacing(10)
        il.addWidget(controls.field_label("Berapa gambar?", self.image_box))
        self.img_count_dd = DropDown(IMG_COUNT_ITEMS, "1", self.image_box)
        self.img_count_dd.setAccessibleName("Jumlah gambar latar")
        il.addWidget(self.img_count_dd)
        self.img1_lbl = QLabel("Gambar", self.image_box)
        self.img1_lbl.setObjectName("fieldLabel")
        il.addWidget(self.img1_lbl)
        self.img1_btn = QPushButton("Pilih gambar…", self.image_box)
        self.img1_btn.setObjectName("secBtn")
        self.img1_btn.setMinimumHeight(52)
        self.img1_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.img1_btn.clicked.connect(lambda: self.pickImageClicked.emit(1))
        il.addWidget(self.img1_btn)
        self.img1_name = QLabel("Belum ada gambar.", self.image_box)
        self.img1_name.setObjectName("pickedLabel")
        self.img1_name.setWordWrap(True)
        il.addWidget(self.img1_name)
        self.img1_clear = QPushButton("Hapus gambar", self.image_box)
        self.img1_clear.setObjectName("delBtn")
        self.img1_clear.setMinimumHeight(40)
        self.img1_clear.setCursor(Qt.CursorShape.PointingHandCursor)
        self.img1_clear.clicked.connect(lambda: self.clearImageClicked.emit(1))
        il.addWidget(self.img1_clear, 0, Qt.AlignmentFlag.AlignLeft)

        self.img2_box = QWidget(self.image_box)
        i2 = QVBoxLayout(self.img2_box)
        i2.setContentsMargins(0, 0, 0, 0)
        i2.setSpacing(6)
        i2.addWidget(controls.field_label("Gambar bawah", self.img2_box))
        self.img2_btn = QPushButton("Pilih gambar bawah…", self.img2_box)
        self.img2_btn.setObjectName("secBtn")
        self.img2_btn.setMinimumHeight(52)
        self.img2_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.img2_btn.clicked.connect(lambda: self.pickImageClicked.emit(2))
        i2.addWidget(self.img2_btn)
        self.img2_name = QLabel("Belum ada gambar.", self.img2_box)
        self.img2_name.setObjectName("pickedLabel")
        self.img2_name.setWordWrap(True)
        i2.addWidget(self.img2_name)
        self.img2_clear = QPushButton("Hapus gambar bawah", self.img2_box)
        self.img2_clear.setObjectName("delBtn")
        self.img2_clear.setMinimumHeight(40)
        self.img2_clear.setCursor(Qt.CursorShape.PointingHandCursor)
        self.img2_clear.clicked.connect(lambda: self.clearImageClicked.emit(2))
        i2.addWidget(self.img2_clear, 0, Qt.AlignmentFlag.AlignLeft)
        il.addWidget(self.img2_box)
        pl.addWidget(self.image_box)

    def _build_step4(self, pl: QVBoxLayout):
        pl.addWidget(controls.field_label("Tulisan tambahan (boleh kosong)", self.body))
        self.extra_edit = QLineEdit(self.body)
        self.extra_edit.setPlaceholderText("Contoh: Tonton sampai habis")
        self.extra_edit.setAccessibleName("Tulisan tambahan")
        self.extra_edit.setMaxLength(300)
        pl.addWidget(self.extra_edit)

        # --- teks + posisi (selalu terlihat)
        head = QHBoxLayout()
        head.addWidget(controls.field_label("Besar tulisan", self.body), 1)
        self.size_val = QLabel("9", self.body)
        self.size_val.setObjectName("fieldLabel")
        self.size_val.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        head.addWidget(self.size_val)
        pl.addLayout(head)
        self.size_slider = Slider(4, 14, 9, self.body)
        self.size_slider.setAccessibleName("Besar tulisan")
        pl.addWidget(self.size_slider)

        colrow = QHBoxLayout()
        colrow.addWidget(controls.field_label("Warna tulisan", self.body), 1)
        self.tc_btn = ColorButton("#ffffff", self.body)
        self.tc_btn.setMinimumHeight(52)
        self.tc_btn.setMinimumWidth(160)
        colrow.addWidget(self.tc_btn, 0, Qt.AlignmentFlag.AlignVCenter)
        pl.addLayout(colrow)

        hint = QLabel("Untuk memindahkan tulisan, logo, atau nomor part: tahan lalu geser "
                      "di gambar contoh. Klik dulu elemennya, lalu pakai geseran halus bila perlu.",
                      self.body)
        hint.setObjectName("hint")
        hint.setWordWrap(True)
        pl.addWidget(hint)

        # --- geseran halus (untuk keyboard)
        self.nudge_box = QWidget(self.body)
        nl = QVBoxLayout(self.nudge_box)
        nl.setContentsMargins(0, 0, 0, 0)
        nl.setSpacing(6)
        self.sel_lbl = QLabel("Yang digeser: (belum ada)", self.nudge_box)
        self.sel_lbl.setObjectName("hint")
        self.sel_lbl.setWordWrap(True)
        nl.addWidget(self.sel_lbl)
        row = QHBoxLayout()
        row.setSpacing(8)
        def mk(text, dx, dy, name):
            b = QPushButton(text, self.nudge_box)
            b.setObjectName("nudgeBtn")
            b.setMinimumHeight(44)
            b.setMinimumWidth(56)
            b.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
            b.setAccessibleName(name)
            b.clicked.connect(lambda _=False, ddx=dx, ddy=dy: self._nudge(ddx, ddy))
            row.addWidget(b, 1)
            return b
        mk("↑", 0, -1, "Geser ke atas")
        mk("↓", 0, 1, "Geser ke bawah")
        mk("←", -1, 0, "Geser ke kiri")
        mk("→", 1, 0, "Geser ke kanan")
        self.nudge_box.setMinimumWidth(0)
        self.nudge_box.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        nl.addLayout(row)
        pl.addWidget(self.nudge_box)

        # --- pengaturan lain (boleh dilewati)
        box = QWidget(self.body)
        bl = QVBoxLayout(box)
        bl.setContentsMargins(0, 0, 0, 6)
        bl.setSpacing(10)
        bl.addWidget(controls.field_label("Jenis huruf", box))
        self.font_dd = DropDown(FONT_ITEMS, "Segoe UI", box)
        self.font_dd.setAccessibleName("Jenis huruf")
        bl.addWidget(self.font_dd)
        self.shadow_chk = Check("Bayangan tulisan", True, box)
        self.shadow_chk.setAccessibleName("Bayangan tulisan")
        bl.addWidget(self.shadow_chk)

        self.se3_box = QWidget(box)
        s3 = QVBoxLayout(self.se3_box)
        s3.setContentsMargins(0, 4, 0, 0)
        s3.setSpacing(8)
        self.show_s_chk = Check("Tampilkan season", True, self.se3_box)
        self.show_e_chk = Check("Tampilkan episode", True, self.se3_box)
        s3.addWidget(self.show_s_chk)
        s3.addWidget(self.show_e_chk)
        s3.addWidget(controls.field_label("Cara menulis", self.se3_box))
        self.fmt_dd = DropDown(FMT_ITEMS, "short", self.se3_box)
        self.fmt_dd.setAccessibleName("Cara menulis season dan episode")
        s3.addWidget(self.fmt_dd)
        self.own_box = QWidget(self.se3_box)
        ol = QVBoxLayout(self.own_box)
        ol.setContentsMargins(0, 0, 0, 0)
        ol.setSpacing(6)
        ol.addWidget(controls.field_label("Kata untuk season", self.own_box))
        self.ws_edit = QLineEdit("Musim", self.own_box)
        self.ws_edit.setAccessibleName("Kata untuk season")
        self.ws_edit.setMaxLength(30)
        ol.addWidget(self.ws_edit)
        ol.addWidget(controls.field_label("Kata untuk episode", self.own_box))
        self.we_edit = QLineEdit("Eps", self.own_box)
        self.we_edit.setAccessibleName("Kata untuk episode")
        self.we_edit.setMaxLength(30)
        ol.addWidget(self.we_edit)
        s3.addWidget(self.own_box)
        bl.addWidget(self.se3_box)

        bl.addWidget(controls.field_label("Gambar tambahan (logo atau stiker)", box))
        self.logo_btn = QPushButton("Pilih gambar tambahan…", box)
        self.logo_btn.setObjectName("secBtn")
        self.logo_btn.setMinimumHeight(52)
        self.logo_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.logo_btn.clicked.connect(self.pickLogoClicked.emit)
        bl.addWidget(self.logo_btn)
        self.logo_name = QLabel("Belum ada gambar tambahan.", box)
        self.logo_name.setObjectName("pickedLabel")
        self.logo_name.setWordWrap(True)
        bl.addWidget(self.logo_name)
        self.logo_remove = QPushButton("Hapus gambar tambahan", box)
        self.logo_remove.setObjectName("delBtn")
        self.logo_remove.setMinimumHeight(40)
        self.logo_remove.setCursor(Qt.CursorShape.PointingHandCursor)
        self.logo_remove.clicked.connect(self.removeLogoClicked.emit)
        bl.addWidget(self.logo_remove, 0, Qt.AlignmentFlag.AlignLeft)
        lrow = QHBoxLayout()
        lrow.addWidget(controls.field_label("Besar gambar", box), 1)
        self.logo_val = QLabel("30%", box)
        self.logo_val.setObjectName("fieldLabel")
        lrow.addWidget(self.logo_val)
        bl.addLayout(lrow)
        self.logo_slider = Slider(10, 90, 30, box)
        self.logo_slider.setAccessibleName("Besar gambar tambahan")
        bl.addWidget(self.logo_slider)
        self.safe_chk = Check("Tandai bagian yang tertutup TikTok", False, box)
        self.safe_chk.setAccessibleName("Tandai bagian yang tertutup TikTok")
        bl.addWidget(self.safe_chk)
        self.fold4 = Fold("Pengaturan lain (opsional)", box, False, self.body)
        pl.addWidget(self.fold4)

    def _build_step5(self, pl: QVBoxLayout):
        self.sum_lbl = QLabel("", self.body)
        self.sum_lbl.setObjectName("sumText")
        self.sum_lbl.setWordWrap(True)
        self.sum_lbl.setTextFormat(Qt.TextFormat.PlainText)
        pl.addWidget(self.sum_lbl)

        self.out_box = QWidget(self.body)
        ol = QVBoxLayout(self.out_box)
        ol.setContentsMargins(0, 0, 0, 0)
        ol.setSpacing(6)
        ol.addWidget(controls.field_label("Disimpan di", self.out_box))
        self.out_lbl = QLabel("", self.out_box)
        self.out_lbl.setObjectName("infoBox")
        self.out_lbl.setWordWrap(True)
        self.out_lbl.setTextFormat(Qt.TextFormat.PlainText)
        ol.addWidget(self.out_lbl)
        self.out_btn = QPushButton("Ganti folder…", self.out_box)
        self.out_btn.setObjectName("secBtn")
        self.out_btn.setMinimumHeight(48)
        self.out_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.out_btn.clicked.connect(self.changeOutputClicked.emit)
        ol.addWidget(self.out_btn, 0, Qt.AlignmentFlag.AlignLeft)
        pl.addWidget(self.out_box)

        self.space_lbl = QLabel("", self.body)
        self.space_lbl.setObjectName("hint")
        self.space_lbl.setWordWrap(True)
        pl.addWidget(self.space_lbl)

        self.export_btn = QPushButton("Simpan semua video", self.body)
        self.export_btn.setObjectName("bigBtn")
        self.export_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.export_btn.clicked.connect(self._on_export_click)
        pl.addWidget(self.export_btn)

        self.export_row = QWidget(self.body)
        er = QHBoxLayout(self.export_row)
        er.setContentsMargins(0, 0, 0, 0)
        er.setSpacing(8)
        self.pause_btn = QPushButton("Jeda", self.export_row)
        self.pause_btn.setObjectName("secBtn")
        self.pause_btn.setMinimumHeight(52)
        self.pause_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.pause_btn.clicked.connect(self.pauseExportClicked.emit)
        self.cancel_btn = QPushButton("Batalkan", self.export_row)
        self.cancel_btn.setObjectName("secBtn")
        self.cancel_btn.setMinimumHeight(52)
        self.cancel_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.cancel_btn.clicked.connect(self.cancelExportClicked.emit)
        er.addWidget(self.pause_btn, 1)
        er.addWidget(self.cancel_btn, 1)
        self.export_row.setVisible(False)
        pl.addWidget(self.export_row)

        self.retry_btn = QPushButton("Coba lagi part yang gagal", self.body)
        self.retry_btn.setObjectName("secBtn")
        self.retry_btn.setMinimumHeight(52)
        self.retry_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.retry_btn.clicked.connect(self.exportClicked.emit)
        self.retry_btn.setVisible(False)
        pl.addWidget(self.retry_btn)

        row = QHBoxLayout()
        row.setSpacing(8)
        self.cap_btn = QPushButton("Salin caption", self.body)
        self.cap_btn.setObjectName("secBtn")
        self.cap_btn.setMinimumHeight(52)
        self.cap_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.cap_btn.clicked.connect(self.copyCaptionClicked.emit)
        self.new_btn = QPushButton("Mulai video baru", self.body)
        self.new_btn.setObjectName("secBtn")
        self.new_btn.setMinimumHeight(52)
        self.new_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.new_btn.clicked.connect(self.newClicked.emit)
        row.addWidget(self.cap_btn, 0)
        row.addWidget(self.new_btn, 1)
        pl.addLayout(row)

        self.failed_box = QWidget(self.body)
        fl = QVBoxLayout(self.failed_box)
        fl.setContentsMargins(0, 0, 0, 0)
        fl.setSpacing(4)
        self.failed_lbl = QLabel("", self.failed_box)
        self.failed_lbl.setObjectName("note")
        self.failed_lbl.setWordWrap(True)
        self.failed_lbl.setTextFormat(Qt.TextFormat.PlainText)
        fl.addWidget(self.failed_lbl)
        self.failed_box.setVisible(False)
        pl.addWidget(self.failed_box)

    # ============================================================== sambung
    def _connect(self):
        def on(fn):
            return fn
        self.title_edit.textEdited.connect(self._emit_changed)
        self.title_edit.editingFinished.connect(self.changed.emit)
        self.kind_dd.changed.connect(self._emit_changed)
        self.season_spin.valueChanged.connect(self._emit_changed)
        self.episode_spin.valueChanged.connect(self._emit_changed)
        self.pos_dd.changed.connect(self._emit_changed)
        self.count_spin.valueChanged.connect(self._emit_changed)
        self.by_dd.changed.connect(self._emit_changed)
        self.dur_spin.valueChanged.connect(self._emit_changed)
        self.overlap_dd.changed.connect(self._emit_changed)
        self.silence_chk.toggled_.connect(self._on_silence)
        self.color_btn.changed.connect(self._on_color)
        self.img_count_dd.changed.connect(self._emit_changed)
        self.extra_edit.textEdited.connect(self._emit_changed)
        self.extra_edit.editingFinished.connect(self.changed.emit)
        self.size_slider.valueChanged.connect(self._on_size)
        self.tc_btn.changed.connect(self._on_tc)
        self.font_dd.changed.connect(self._emit_changed)
        self.shadow_chk.toggled_.connect(self._emit_changed)
        self.show_s_chk.toggled_.connect(self._emit_changed)
        self.show_e_chk.toggled_.connect(self._emit_changed)
        self.fmt_dd.changed.connect(self._emit_changed)
        self.ws_edit.textEdited.connect(self._emit_changed)
        self.ws_edit.editingFinished.connect(self.changed.emit)
        self.we_edit.textEdited.connect(self._emit_changed)
        self.we_edit.editingFinished.connect(self.changed.emit)
        self.logo_slider.valueChanged.connect(self._on_logo_size)
        self.safe_chk.toggled_.connect(self._on_safe)

    def _emit_changed(self, *_):
        if not self._updating:
            self.changed.emit()

    def _on_silence(self, v: bool):
        self.silence_hint.setVisible(v)
        if not self._updating:
            self.silenceToggled.emit(v)
            self.changed.emit()

    def _on_color(self, v: str):
        if not self._updating:
            self.colorChanged.emit(v)

    def _on_size(self, v: int):
        self.size_val.setText(str(v))
        self._emit_changed()

    def _on_tc(self, v: str):
        self._emit_changed()

    def _on_logo_size(self, v: int):
        self.logo_val.setText(f"{v}%")
        self._emit_changed()

    def _on_safe(self, v: bool):
        if not self._updating:
            self.safeToggled.emit(v)
            self.changed.emit()

    def _on_export_click(self):
        self.exportClicked.emit()

    def _bump(self, d: int):
        self.count_spin.setValue(max(1, min(MAX_PARTS, self.count_spin.value() + d)))
        self.count_spin.setFocus()

    def _on_step_click(self, k: int):
        if k != self._step:
            self.stepChanged.emit(k)

    # ============================================================== isi data
    def load(self, s: ProjectState):
        """Isi semua kontrol dari state (tanpa memicu sinyal perubahan)."""
        self._updating = True
        try:
            self.title_edit.setText(s.title)
            self.kind_dd.setValue(s.kind)
            self.season_spin.setValue(int(s.season))
            self.episode_spin.setValue(int(s.episode))
            self.pos_dd.setValue(s.title_pos)
            self.count_spin.setValue(int(s.count))
            self.by_dd.setValue(s.by)
            self.dur_spin.setValue(int(s.dur))
            self.overlap_dd.setValue(str(s.overlap))
            self.silence_chk.setChecked(bool(s.silence))
            self.silence_hint.setVisible(bool(s.silence))
            self.color_btn.setValue(s.color)
            self.img_count_dd.setValue(str(s.img_count))
            self.extra_edit.setText(s.extra)
            self.size_slider.setValue(int(s.size))
            self.size_val.setText(str(int(s.size)))
            self.tc_btn.setValue(s.tc)
            self.font_dd.setValue(s.font)
            self.shadow_chk.setChecked(bool(s.shadow))
            self.show_s_chk.setChecked(bool(s.show_season))
            self.show_e_chk.setChecked(bool(s.show_episode))
            self.fmt_dd.setValue(s.fmt)
            self.ws_edit.setText(s.word_s)
            self.we_edit.setText(s.word_e)
            self.logo_slider.setValue(int(s.ov_size))
            self.logo_val.setText(f"{int(s.ov_size)}%")
            self.safe_chk.setChecked(bool(s.safe))
            for m, b in self.mode_btns.items():
                b.setChecked(m == s.mode)
        finally:
            self._updating = False
        self.refresh(s, None)

    def show_step(self, step: int):
        self._step = max(1, min(5, int(step)))
        for i, w in enumerate(self.pages):
            w.setVisible(i + 1 == self._step)
        self.title_lbl.setText(STEP_TITLES[self._step - 1])
        for i, b in enumerate(self.step_btns):
            b.setProperty("st", "on" if i + 1 == self._step else ("done" if i + 1 < self._step else ""))
            b.style().unpolish(b)
            b.style().polish(b)
        self.back_btn.setVisible(self._step > 1)
        self.next_btn.setVisible(self._step < 5)
        self.next_btn.setText(NEXT_TEXT[self._step - 1])
        self.scroll.verticalScrollBar().setValue(0)

    def set_note(self, text: str, kind: str = "info"):
        self.note_lbl.setText(text or "")
        self.note_lbl.setVisible(bool(text))

    def set_dark(self, dark: bool):
        pass

    # ============================================================== refresh
    def refresh(self, s: ProjectState, layout: Layout | None):
        """Perbarui teks bantuan, info, dan kontrol yang tampil/sembunyi."""
        up = self._updating
        self._updating = True
        try:
            serial = s.kind == "Serial"
            self.se_box.setVisible(serial)
            self.se3_box.setVisible(serial)
            self.own_box.setVisible(s.fmt == "own")

            # ---- langkah 1
            if s.video_path:
                name = s.video_path.replace("\\", "/").rsplit("/", 1)[-1]
                self.picked_lbl.setText(f"Video sudah dipilih: {name}")
                missing = not (s.video_meta.get("duration", 0) > 0)
                if missing:
                    self.picked_lbl.setText(f"File video tidak ditemukan: {name}")
                self.repick_btn.setVisible(missing)
                m = s.video_meta
                if m.get("duration", 0) > 0:
                    self.info_lbl.setText(
                        f"Lama {clock(m['duration'], hours=True)} · {m.get('width', 0)}×{m.get('height', 0)} · "
                        f"{float(m.get('fps') or 0):.0f} gambar per detik"
                        + ("" if m.get("has_audio") else " · tanpa suara"))
                    self.info_lbl.setVisible(True)
                else:
                    self.info_lbl.setVisible(False)
            else:
                self.picked_lbl.setText("Belum ada video yang dipilih.")
                self.info_lbl.setVisible(False)
                self.repick_btn.setVisible(False)

            # ---- langkah 2
            by_d = s.by == "d"
            self.count_row.setVisible(not by_d)
            self.dur_box.setVisible(by_d)
            if layout is not None:
                if layout.manual:
                    self.parts_info.setText(
                        f"Ada {layout.n} part dengan titik potong yang sudah digeser manual. "
                        "Tekan “Hapus titik manual” untuk kembali otomatis.")
                elif by_d:
                    self.parts_info.setText(
                        f"Video akan dibagi jadi {layout.n} part, masing-masing sekitar {s.dur} detik.")
                else:
                    per = layout.total / max(1, layout.n)
                    self.parts_info.setText(
                        f"Video akan dibagi jadi {layout.n} part, masing-masing sekitar {clock(per)}.")
                if layout.clamped:
                    self.parts_info.setText(self.parts_info.text() +
                                            f" Maksimal {MAX_PARTS} part, jadi tiap part jadi lebih panjang.")
                self.parts_info.setVisible(True)
            else:
                self.parts_info.setVisible(False)
            self.manual_reset_btn.setVisible(bool(layout is not None and layout.manual))

            # ---- langkah 3
            for m, b in self.mode_btns.items():
                b.setChecked(m == s.mode)
            self.mode_hint.setText(MODE_HINTS[s.mode])
            self.color_box.setVisible(s.mode == "color")
            self.color_btn.setValue(s.color)
            self.image_box.setVisible(s.mode == "image")
            two = s.img_count == 2
            self.img2_box.setVisible(two)
            self.img1_lbl.setText("Gambar atas" if two else "Gambar")
            self.img1_btn.setText("Pilih gambar atas…" if two else "Pilih gambar…")
            self._set_file_label(self.img1_name, self.img1_clear, s.bg_image,
                                 "Belum ada gambar.", "Gambar tidak ditemukan:")
            self._set_file_label(self.img2_name, self.img2_clear, s.bg_image2,
                                 "Belum ada gambar bawah.", "Gambar tidak ditemukan:")

            # ---- langkah 4
            self.size_val.setText(str(int(s.size)))
            self.size_slider.setValue(int(s.size))
            self.tc_btn.setValue(s.tc)
            self.font_dd.setValue(s.font)
            self.shadow_chk.setChecked(bool(s.shadow))
            self.show_s_chk.setChecked(bool(s.show_season))
            self.show_e_chk.setChecked(bool(s.show_episode))
            self.fmt_dd.setValue(s.fmt)
            self.logo_slider.setValue(int(s.ov_size))
            self.logo_val.setText(f"{int(s.ov_size)}%")
            self.safe_chk.setChecked(bool(s.safe))
            self._set_file_label(self.logo_name, self.logo_remove, s.ov_path,
                                 "Belum ada gambar tambahan.", "Gambar tambahan tidak ditemukan:")
            names = {"t1": "Judul", "t2": "Nomor part", "t3": "Tulisan tambahan", "ov": "Gambar tambahan"}
            if s.selected in names:
                self.sel_lbl.setText(f"Yang digeser: {names[s.selected]} (klik di gambar contoh untuk memilih)")
            else:
                self.sel_lbl.setText("Yang digeser: belum ada. Klik salah satu tulisan atau logo di gambar contoh.")
            self.nudge_box.setVisible(True)

            # ---- langkah 5
            if layout is not None:
                what = "Film" if s.kind == "Film" else "Serial"
                self.sum_lbl.setText(
                    f"Video “{s.title.strip() or 'Tanpa judul'}” akan dibagi jadi {layout.n} part "
                    f"({what}). Perkiraan ukuran hasil sekitar {human_size(estimate_bytes(layout.segments))}.")
                self.out_lbl.setText(str(output_dir(s)))
        finally:
            self._updating = up

    def _set_file_label(self, lbl: QLabel, clear_btn: QPushButton, path: str, empty: str, missing: str):
        if not path:
            lbl.setText(empty)
            clear_btn.setVisible(False)
            return
        import os
        name = path.replace("\\", "/").rsplit("/", 1)[-1]
        if os.path.isfile(path):
            lbl.setText(f"Terpilih: {name}")
        else:
            lbl.setText(f"{missing} {name}")
        clear_btn.setVisible(True)

    def _nudge(self, dx: int, dy: int):
        if self._nudge_cb is not None:
            self._nudge_cb(dx, dy)

    def set_nudge_callback(self, cb):
        self._nudge_cb = cb

    # ---- kontrol tambahan (tombol hapus titik manual) dibuat setelah _build_step2
    def _ensure_manual_reset(self):
        if hasattr(self, "manual_reset_btn"):
            return
        page = self.pages[1]
        b = controls.WrapButton("Hapus titik manual (kembali ke pembagian otomatis)", page)
        b.setObjectName("delBtn")
        b.setMinimumHeight(44)
        b.setCursor(Qt.CursorShape.PointingHandCursor)
        b.clicked.connect(self.manualResetClicked.emit)
        b.setVisible(False)
        # sisipkan tepat di bawah info jumlah part (tidak bergantung angka indeks tetap)
        lay = page.layout()
        idx = -1
        for i in range(lay.count()):
            w = lay.itemAt(i).widget()
            if w is self.parts_info:
                idx = i + 1
                break
        if idx < 0:
            lay.addWidget(b)
        else:
            lay.insertWidget(idx, b)
        self.manual_reset_btn = b

    def finalize(self):
        self._ensure_manual_reset()

    manualResetClicked = Signal()

    # ================================================================ status
    def set_export_state(self, running: bool, paused: bool = False):
        self.export_btn.setVisible(not running)
        self.export_row.setVisible(running)
        self.pause_btn.setText("Lanjutkan" if paused else "Jeda")
        self.export_btn.setEnabled(not running)

    def set_retry_visible(self, on: bool, text: str = "Coba lagi part yang gagal"):
        self.retry_btn.setText(text)
        self.retry_btn.setVisible(bool(on))

    def set_failed_text(self, text: str):
        self.failed_lbl.setText(text or "")
        self.failed_box.setVisible(bool(text))

    def set_space_text(self, text: str):
        self.space_lbl.setText(text or "")
        self.space_lbl.setVisible(bool(text))

    def set_nav_enabled(self, enabled: bool):
        self.next_btn.setEnabled(enabled)
        self.back_btn.setEnabled(enabled)
