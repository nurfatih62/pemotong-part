"""Jendela utama Pemotong Part: bar atas, kolom langkah, preview, riwayat, export."""
from __future__ import annotations

import json
import os
import shutil
import threading
import time
from pathlib import Path

from PySide6.QtCore import QEvent, QPoint, QRect, QSize, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QAction, QDesktopServices, QGuiApplication, QIcon, QImage, QKeySequence, QShortcut
from PySide6.QtWidgets import (QApplication, QBoxLayout, QFileDialog, QFrame, QHBoxLayout, QLabel,
                               QMainWindow, QPushButton, QSizePolicy, QStackedWidget, QVBoxLayout,
                               QWidget)

from . import config, ffmpeg_utils as fu, fonts, theme
from .db import Database
from .render import RenderManager, RenderJob, prepare_job, parts_to_render, friendly_ffmpeg_error
from .state import (BY_MODES, MAX_PARTS, ProjectState, Layout, caption_text, clock, compute_layout,
                    estimate_bytes, has_video, human_duration, human_size, is_pristine,
                    move_cut, output_dir, output_root, part_filename, safe_title, snap_cuts_to_silence,
                    split_sig, title_lines, total_duration)
from .widgets import controls, dialogs
from .widgets.export_view import ExportView
from .widgets.history import HistoryPage
from .widgets.preview import PreviewPanel
from .widgets.steps import StepsPanel


def _human_time_now() -> str:
    return time.strftime("%H:%M:%S")


class MainWindow(QMainWindow):
    # sinyal dari proses latar (thread) ke UI
    thumbReady = Signal(str, int)
    silenceReady = Signal(str)

    def __init__(self, db: Database, render: RenderManager):
        super().__init__()
        self.db = db
        self.render = render
        self.state = ProjectState()
        self.project_id: int | None = None
        self.layout: Layout = compute_layout(self.state)
        self.theme_pref = self.db.meta_get("theme", "light") or "light"
        self.silent = self.db.meta_get("silent", "0") == "1"
        self.renders: dict = {}
        self._undo: list[str] = []
        self._redo: list[str] = []
        self._now_snap: str = self._snap()
        self._track_mark = ""
        self._track_stamp = 0.0
        self._restoring = False
        self._loading = False
        self._saved_pending = False
        self._autosave_timer = QTimer(self)
        self._autosave_timer.setSingleShot(True)
        self._autosave_timer.setInterval(config.AUTOSAVE_DELAY_MS)
        self._autosave_timer.timeout.connect(self._autosave)
        self._silence_cache: tuple | None = None
        self._silence_running = False
        self._thumb_busy = False
        self._export_active = False
        self._export_failed: list[int] = []
        self._export_job: RenderJob | None = None
        self._silence_timer = QTimer(self)
        self._silence_timer.setSingleShot(True)
        self._silence_timer.setInterval(800)
        self._silence_timer.timeout.connect(self._apply_silence_now)
        self.thumbReady.connect(self._thumb_done)
        self.silenceReady.connect(self._silence_done)
        self._window_title = config.APP_NAME

        self.setWindowTitle(config.APP_NAME)
        self.resize(1180, 800)
        self.setMinimumSize(360, 480)

        self._build_ui()
        self._build_shortcuts()
        self._wire()
        # QSS (yang memasang font) baru aktif setelah jendela ada -> pasang ulang
        # perataan spinbox supaya angka tetap di tengah
        self._fix_spin_alignment()
        self.render.setup()          # cepat bila setup_async() sudah berjalan
        self.render.encoderReady.connect(self._on_encoder)
        self.render.progress.connect(self._on_render_progress)
        self.render.partStarted.connect(self._on_render_part_started)
        self.render.partFinished.connect(self._on_render_part_finished)
        self.render.overall.connect(self._on_render_overall)
        self.render.finished.connect(self._on_render_finished)
        self.render.frameReady.connect(self._on_export_frame)
        self._on_encoder(self.render.encoder)
        self._apply_theme(self.theme_pref)
        self._load_last()
        self._refresh_all()
        self._update_window_title()
        self._video_timer.start()

    # ==================================================================== UI
    def _build_ui(self):
        root = QWidget(self)
        root.setObjectName("root")
        self.setCentralWidget(root)
        rl = QVBoxLayout(root)
        rl.setContentsMargins(0, 0, 0, 0)
        rl.setSpacing(0)

        # ---------------- bar atas
        self.header = QWidget(root)
        self.header.setObjectName("header")
        hl = QHBoxLayout(self.header)
        hl.setContentsMargins(20, 0, 20, 0)
        hl.setSpacing(6)
        self.app_title = QLabel("✂ Pemotong Part", self.header)
        self.app_title.setObjectName("appTitle")
        hl.addWidget(self.app_title)
        hl.addStretch(1)
        self.saved_lbl = QLabel("Simpan otomatis aktif", self.header)
        self.saved_lbl.setObjectName("savedPill")
        hl.addWidget(self.saved_lbl, 0, Qt.AlignmentFlag.AlignVCenter)
        self.undo_btn = QPushButton("↶ Batalkan", self.header)
        self.undo_btn.setObjectName("hdrBtn")
        self.undo_btn.setToolTip("Batalkan perubahan terakhir (Ctrl+Z)")
        self.undo_btn.setAccessibleName("Batalkan perubahan terakhir")
        self.redo_btn = QPushButton("↷ Ulangi", self.header)
        self.redo_btn.setObjectName("hdrBtn")
        self.redo_btn.setToolTip("Ulangi perubahan yang dibatalkan (Ctrl+Y)")
        self.redo_btn.setAccessibleName("Ulangi perubahan")
        self.tab_edit = QPushButton("Buat video", self.header)
        self.tab_edit.setObjectName("hdrBtn")
        self.tab_hist = QPushButton("Riwayat", self.header)
        self.tab_hist.setObjectName("hdrBtn")
        self.theme_btn = QPushButton("Mode terang", self.header)
        self.theme_btn.setObjectName("hdrBtn")
        self.theme_btn.setToolTip("Ganti mode terang atau gelap")
        self.theme_btn.setAccessibleName("Ganti mode terang atau gelap")
        self.silent_btn = QPushButton("Senyap", self.header)
        self.silent_btn.setObjectName("hdrBtn")
        self.silent_btn.setCheckable(True)
        self.silent_btn.setChecked(self.silent)
        self.silent_btn.setProperty("on", "true" if self.silent else "false")
        self.silent_btn.setToolTip("Mode senyap: pakai lebih sedikit core supaya kipas tidak berisik")
        self.silent_btn.setAccessibleName("Mode senyap")
        for b in (self.undo_btn, self.redo_btn, self.tab_edit, self.tab_hist, self.theme_btn, self.silent_btn):
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            hl.addWidget(b)
        rl.addWidget(self.header)

        # ---------------- isi utama
        self.stack = QStackedWidget(root)
        rl.addWidget(self.stack, 1)

        # halaman edit
        self.page_edit = QWidget(self.stack)
        self.page_edit.setObjectName("editPage")
        pe = QHBoxLayout(self.page_edit)
        pe.setContentsMargins(0, 0, 0, 0)
        pe.setSpacing(0)
        self.left_col = StepsPanel(self.page_edit)
        self.left_col.finalize()
        self.left_col.setMinimumWidth(380)
        self.left_col.setMaximumWidth(440)
        self.preview_panel = PreviewPanel(self.page_edit)
        pe.addWidget(self.left_col, 0)
        pe.addWidget(self.preview_panel, 1)
        self.stack.addWidget(self.page_edit)

        # halaman riwayat
        self.history = HistoryPage(self.stack)
        self.stack.addWidget(self.history)

        # halaman export
        self.export_view = ExportView(self.stack)
        self.stack.addWidget(self.export_view)

        # overlay & pemberitahuan
        self.overlay = dialogs.LoadingOverlay(root)
        self.toast = dialogs.Toast(root)

    def _build_shortcuts(self):
        def sc(key, fn, ctx=None):
            s = QShortcut(QKeySequence(key), self)
            if ctx is not None:
                s.setContext(ctx)
            s.activated.connect(fn)
            return s
        self.sc_save = sc("Ctrl+S", self._on_ctrl_s)
        self.sc_open = sc("Ctrl+O", self._on_ctrl_o)
        self.sc_export = sc("Ctrl+E", self._on_ctrl_e)
        self.sc_undo = sc("Ctrl+Z", self._on_undo)
        self.sc_redo = sc("Ctrl+Y", self._on_redo)
        self.sc_redo2 = sc("Ctrl+Shift+Z", self._on_redo)
        self.sc_space = sc("Space", self._on_space)
        self.sc_left = sc("Left", lambda: self._on_arrow(-1))
        self.sc_right = sc("Right", lambda: self._on_arrow(1))

    def _wire(self):
        L = self.left_col
        L.stepChanged.connect(self._go_step)
        L.backClicked.connect(lambda: self._go_step(self.state.step - 1))
        L.nextClicked.connect(lambda: self._go_step(self.state.step + 1))
        L.changed.connect(self._on_user_change)
        L.title_edit.textEdited.connect(self._on_title_typed)
        L.count_spin.valueChanged.connect(self._on_count_changed)
        L.importClicked.connect(self._pick_video)
        L.exportClicked.connect(self._on_export_clicked)
        L.cancelExportClicked.connect(self._cancel_export)
        L.pauseExportClicked.connect(self._toggle_pause)
        L.copyCaptionClicked.connect(self._copy_caption)
        L.newClicked.connect(self._new_project)
        L.bgModeClicked.connect(self._set_mode)
        L.colorChanged.connect(self._on_color_changed)
        L.pickImageClicked.connect(self._pick_bg_image)
        L.clearImageClicked.connect(self._clear_bg_image)
        L.pickLogoClicked.connect(self._pick_logo)
        L.removeLogoClicked.connect(self._remove_logo)
        L.changeOutputClicked.connect(self._pick_output_dir)
        L.silenceToggled.connect(self._on_silence_toggled)
        L.safeToggled.connect(self._on_safe_toggled)
        L.manualResetClicked.connect(self._reset_manual_cuts)
        L.set_nudge_callback(self._nudge_selected)
        L.scroll.viewport().installEventFilter(self)
        L.body.installEventFilter(self)
        self._narrow = False
        self.page_edit.installEventFilter(self)
        self._video_timer = QTimer(self)
        self._video_timer.setInterval(1200)
        self._video_timer.timeout.connect(self._check_video_timer)
        self._last_video_ok = True

        P = self.preview_panel
        P.partSelected.connect(self._on_part_selected)
        P.posMoved.connect(self._on_pos_moved)
        P.posCommitted.connect(self._on_pos_committed)
        P.selected.connect(self._on_preview_selected)

        self.undo_btn.clicked.connect(self._on_undo)
        self.redo_btn.clicked.connect(self._on_redo)
        self.tab_edit.clicked.connect(lambda: self._show_page("edit"))
        self.tab_hist.clicked.connect(lambda: self._show_page("history"))
        self.theme_btn.clicked.connect(self._toggle_theme)
        self.silent_btn.toggled.connect(self._on_silent_toggled)
        self.history.openProject.connect(self._open_project)
        self.history.resumeProject.connect(self._show_page_edit)
        self.history.deleteProject.connect(self._delete_project)
        self.export_view.cancelClicked.connect(self._cancel_export)
        self.export_view.pauseClicked.connect(self._toggle_pause)
        self.export_view.backClicked.connect(self._export_back)
        self.overlay.cancelRequested.connect(self._cancel_export)
        self.render.stateChanged.connect(self._on_render_state)
        self.render.pausedChanged.connect(self._on_render_paused)
        self.setAcceptDrops(True)

    def _fix_spin_alignment(self):
        from PySide6.QtWidgets import QSpinBox
        for sp in self.findChildren(QSpinBox):
            if sp.objectName() == "countSpin":
                sp.setAlignment(Qt.AlignmentFlag.AlignCenter)

    # ============================================================== tema
    def _apply_theme(self, pref: str):
        self.theme_pref = pref if pref in ("light", "dark") else "light"
        name = theme.apply_theme(QApplication.instance(), self.theme_pref, fonts.ui_family)
        narrow = getattr(self, "_narrow", False)
        self.theme_btn.setText(("Terang" if narrow else "Mode terang") if name == "dark"
                               else ("Gelap" if narrow else "Mode gelap"))
        if hasattr(self, "silent_btn"):
            self.silent_btn.setText("🔇" if narrow else "Senyap")
        self.saved_lbl.setVisible(not narrow)
        self.app_title.setText("✂" if narrow else "✂ Pemotong Part")
        # terapkan ulang gaya kustom yang memakai warna
        self.preview_panel.refresh_style()
        self.export_view.refresh_style()
        self.history.refresh_style()
        self.overlay.update()
        self.update()
        self._fix_spin_alignment()

    def _toggle_theme(self):
        pref = "dark" if self.theme_pref == "light" else "light"
        self._apply_theme(pref)
        self.db.meta_set("theme", pref)

    def _on_silent_toggled(self, on: bool):
        self.silent = bool(on)
        self.silent_btn.setProperty("on", "true" if self.silent else "false")
        self.silent_btn.style().unpolish(self.silent_btn)
        self.silent_btn.style().polish(self.silent_btn)
        try:
            self.db.meta_set("silent", "1" if self.silent else "0")
        except Exception:
            pass
        self.render.silent_mode = self.silent
        self.render._update_threads()
        self.toast.show_text(
            "Mode senyap aktif: render memakai lebih sedikit core." if self.silent
            else "Mode senyap dimatikan.", 3000)

    def _on_encoder(self, enc: str):
        self._encoder_name = enc

    # ============================================================== drag&drop
    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls():
            for u in e.mimeData().urls():
                if u.isLocalFile() and self._is_video_ext(u.toLocalFile()):
                    e.acceptProposedAction()
                    return
        e.ignore()

    def dropEvent(self, e):
        if self._export_active:
            # video tidak boleh diganti saat render sedang berjalan
            e.ignore()
            return
        for u in e.mimeData().urls():
            if u.isLocalFile() and self._is_video_ext(u.toLocalFile()):
                self._show_page("edit")
                self._go_step(1)
                self._load_video(u.toLocalFile())
                e.acceptProposedAction()
                return

    @staticmethod
    def _is_video_ext(path: str) -> bool:
        return os.path.splitext(path)[1].lower() in (".mp4", ".mov", ".mkv", ".m4v", ".avi", ".webm")

    # ============================================================== halaman
    def _show_page(self, name: str):
        if name == "edit":
            self.stack.setCurrentWidget(self.page_edit)
        elif name == "history":
            self.stack.setCurrentWidget(self.history)
            self._refresh_history()
        elif name == "export":
            self.stack.setCurrentWidget(self.export_view)
        on = name != "history"
        self.undo_btn.setVisible(on)
        self.redo_btn.setVisible(on)
        self.tab_edit.setProperty("on", "true" if name != "history" else "false")
        self.tab_hist.setProperty("on", "true" if name == "history" else "false")
        for b in (self.tab_edit, self.tab_hist):
            b.style().unpolish(b)
            b.style().polish(b)
        self._update_undo_buttons()

    def _show_page_edit(self):
        self._show_page("edit")

    def _go_step(self, k: int):
        k = max(1, min(5, int(k)))
        self.state.step = k
        self.left_col.show_step(k)
        self._refresh_all()
        self._queue_save()
        self.left_col.scroll.verticalScrollBar().setValue(0)
        self._focus_first_in_step()

    def _focus_first_in_step(self):
        L = self.left_col
        w = None
        if self.state.step == 1:
            w = L.import_btn
        elif self.state.step == 2:
            w = L.count_spin if L.count_row.isVisible() else L.dur_spin
        elif self.state.step == 3:
            w = L.mode_btns.get(self.state.mode)
        elif self.state.step == 4:
            w = L.extra_edit
        elif self.state.step == 5:
            w = L.export_btn
        if w is not None and w.isVisible() and w.isEnabled():
            w.setFocus(Qt.FocusReason.TabFocusReason)

    # ============================================================== refresh
    def _set_export_chrome(self, active: bool):
        """Kunci/buka tab header dan tombol undo selama export berlangsung."""
        self.tab_edit.setEnabled(not active)
        self.tab_hist.setEnabled(not active)
        self._update_undo_buttons()

    def _refresh_all(self):
        self.layout = compute_layout(self.state)
        n = self.layout.n
        if self.state.part > n:
            self.state.part = n
        if self.state.part < 1:
            self.state.part = 1
        self.left_col.load(self.state)
        # info langkah 2 ("Video akan dibagi jadi N part...") butuh layout terbaru
        self.left_col.refresh(self.state, self.layout)
        self.left_col.show_step(self.state.step)
        self.preview_panel.set_safe_visible(bool(self.state.safe) and self.state.step == 4)
        self._refresh_step_extras()
        self.preview_panel.update_content(self.state, self.layout, self.state.part - 1)
        self._update_undo_buttons()
        self._update_window_title()

    def _refresh_step_extras(self):
        """Teks yang bergantung pada data lain (mis. info ruang disk, catatan part)."""
        L = self.left_col
        s = self.state
        # ruang disk di langkah 5 (cache 2 detik: disk_usage tiap perubahan itu murah
        # tapi tetap memanggil OS; cukup diperbarui sesekali)
        try:
            target = output_root(s)
            now = time.monotonic()
            key = str(target)
            cached = getattr(self, "_disk_cache", None)
            if cached is not None and cached[0] == key and now - cached[1] < 2.0:
                free = cached[2]
            else:
                probe = target
                while not probe.exists() and probe.parent != probe:
                    probe = probe.parent
                free = shutil.disk_usage(str(probe)).free
                self._disk_cache = (key, now, free)
            need = estimate_bytes(self.layout.segments)
            if free < need:
                L.set_space_text(f"Ruang penyimpanan hampir habis: tersisa {human_size(free)}, "
                                 f"perlu sekitar {human_size(need)}. Kosongkan ruang dulu.")
            else:
                L.set_space_text(f"Ruang penyimpanan cukup. Tersisa {human_size(free)}.")
        except OSError:
            L.set_space_text("")
        # catatan part yang sudah dirender
        if self.renders:
            ok = sum(1 for r in self.renders.values() if r.get("status") == "ok")
            if 0 < ok < self.layout.n:
                self.left_col.set_retry_visible(True, f"Lanjutkan — {self.layout.n - ok} part belum jadi")
            elif ok == self.layout.n:
                self.left_col.set_retry_visible(False)

    def _update_window_title(self):
        t = self.state.title.strip() or "Tanpa judul"
        self.setWindowTitle(f"{t} — {config.APP_NAME}")

    def _update_undo_buttons(self):
        busy = self._export_active
        self.undo_btn.setEnabled(bool(self._undo) and not busy)
        self.redo_btn.setEnabled(bool(self._redo) and not busy)

    # ============================================================== simpan
    def _snap(self) -> str:
        return json.dumps(self.state.to_dict(), sort_keys=True, ensure_ascii=False)

    def _track(self):
        """Catat perubahan untuk tombol Batalkan/Ulangi (maks 100 langkah)."""
        if self._restoring:
            return
        cur = self._snap()
        if cur == self._now_snap:
            return
        # gabungkan perubahan beruntun (mis. menggeser slider)
        mark = cur[:120] + str(len(cur))
        now = time.monotonic()
        if not self._undo or mark != self._track_mark or now - self._track_stamp > 0.6:
            self._undo.append(self._now_snap)
            if len(self._undo) > config.MAX_UNDO:
                self._undo.pop(0)
        self._track_mark = mark
        self._track_stamp = now
        self._now_snap = cur
        self._redo.clear()
        self._update_undo_buttons()

    def _restore_snap(self, snap: str):
        self._restoring = True
        try:
            self.state = ProjectState.from_dict(json.loads(snap))
            if self.state.video_path and not has_video(self.state):
                # video mungkin hilang; cek ulang diam-diam
                self._check_video_file(quiet=True)
            self._now_snap = self._snap()
            self._refresh_all()
        finally:
            self._restoring = False
        self._queue_save()

    def _on_undo(self):
        if self._export_active or not self._undo:
            return
        self._redo.append(self._snap())
        self._restore_snap(self._undo.pop())
        self._track_mark = ""
        self._set_saved("Dibatalkan")

    def _on_redo(self):
        if self._export_active or not self._redo:
            return
        self._undo.append(self._snap())
        self._restore_snap(self._redo.pop())
        self._track_mark = ""
        self._set_saved("Diulangi")

    def _on_title_typed(self, *_):
        self._title_touched = True

    def _on_count_changed(self, v: int):
        """Angka jumlah part dihitung rapi di tengah (tanpa garis kursor di depan angka)."""
        if not self.left_col._updating:
            le = self.left_col.count_spin.lineEdit()
            le.setSelection(0, 0)
            le.deselect()
            le.setCursorPosition(len(str(int(v))))

    def _on_user_change(self, *_):
        """Dipanggil setelah kontrol langkah diubah pengguna: baca ulang ke state lalu simpan."""
        if self._restoring or self._loading:
            return
        self._sync_state_from_ui()
        self._track()
        self._refresh_after_change()
        # kalau jumlah/cara membagi berubah saat "Potong saat suara jeda" aktif,
        # titik potong baru dihitung lalu digeser lagi ke jeda suara terdekat
        if self.state.silence and hasattr(self, "_silence_timer"):
            try:
                key = split_sig(self.state)
                if key != getattr(self, "_silence_sig", key):
                    self._silence_sig = key
                    self._silence_timer.start()
            except Exception:
                pass

    def _sync_state_from_ui(self):
        L = self.left_col
        s = self.state
        s.title = L.title_edit.text().strip()
        s.kind = L.kind_dd.value()
        s.season = int(L.season_spin.value())
        s.episode = int(L.episode_spin.value())
        s.title_pos = L.pos_dd.value()
        s.count = int(L.count_spin.value())
        s.by = L.by_dd.value()
        s.dur = int(L.dur_spin.value())
        try:
            s.overlap = int(L.overlap_dd.value())
        except ValueError:
            s.overlap = 0
        s.silence = bool(L.silence_chk.isChecked())
        s.mode = next((m for m, b in L.mode_btns.items() if b.isChecked()), s.mode)
        s.color = L.color_btn.value()
        s.img_count = 2 if L.img_count_dd.value() == "2" else 1
        s.extra = L.extra_edit.text()
        s.size = int(L.size_slider.value())
        s.tc = L.tc_btn.value()
        s.font = L.font_dd.value()
        s.shadow = bool(L.shadow_chk.isChecked())
        s.show_season = bool(L.show_s_chk.isChecked())
        s.show_episode = bool(L.show_e_chk.isChecked())
        s.fmt = L.fmt_dd.value()
        s.word_s = L.ws_edit.text()
        s.word_e = L.we_edit.text()
        s.ov_size = int(L.logo_slider.value())
        s.safe = bool(L.safe_chk.isChecked())

    def _refresh_after_change(self):
        """Perubahan cepat: perbarui preview tanpa memuat ulang semua kontrol."""
        self.layout = compute_layout(self.state)
        n = self.layout.n
        self.state.part = max(1, min(self.state.part, n))
        self.preview_panel.update_content(self.state, self.layout, self.state.part - 1)
        self.left_col.refresh(self.state, self.layout)
        self._refresh_step_extras()
        self._update_window_title()
        self._queue_save()

    def _set_saved(self, text: str):
        self.saved_lbl.setText(text)

    def _queue_save(self):
        if self._restoring or self._loading:
            return
        self._saved_pending = True
        self.saved_lbl.setText("Menyimpan…")
        self._autosave_timer.start()

    def _ensure_thumb(self, pid: int, s: ProjectState):
        """Buat gambar sampul untuk Riwayat (sekali per proyek, di latar belakang)."""
        if self._thumb_busy or not s.video_path or not self.render.ffmpeg_ready:
            return
        existing = ""
        try:
            info = self.db.get_project(pid)
            existing = (info or {}).get("thumb") or ""
        except Exception:
            return
        if existing and os.path.isfile(existing):
            return
        out = str(config.thumbs_dir() / f"proj_{pid}.jpg")
        self._thumb_busy = True
        video, dur = s.video_path, float(s.video_meta.get("duration") or 0.0)
        ff = self.render.ffmpeg

        def work():
            ok = False
            try:
                ok = fu.make_thumbnail(ff, video, dur, out)
            except Exception:
                ok = False
            try:
                self.thumbReady.emit(out if ok else "", int(pid))
            except RuntimeError:
                # jendela sudah ditutup saat proses latar masih berjalan
                pass

        threading.Thread(target=work, daemon=True).start()

    def _thumb_done(self, path: str, pid: int):
        self._thumb_busy = False
        if path:
            self._thumb_tries = 0
            try:
                self.db.set_thumb(pid, path)
            except Exception:
                pass
            if self.stack.currentWidget() is self.history:
                self._refresh_history()
        else:
            # gagal membuat sampul: coba lagi saat autosave berikutnya (maks 3x)
            tries = getattr(self, "_thumb_tries", 0) + 1
            self._thumb_tries = tries
            if tries <= 3:
                QTimer.singleShot(2500 * tries, lambda: self._ensure_thumb(pid, self.state)
                                  if self.project_id == pid and not self._thumb_busy else None)

    def _autosave(self):
        """Simpan otomatis 0,5 detik setelah perubahan terakhir."""
        try:
            s = self.state
            out_dir = str(output_dir(s))
            n = self.layout.n
            if self.project_id is None:
                if is_pristine(s) and not s.video_path:
                    self._set_saved("Simpan otomatis aktif")
                    self._saved_pending = False
                    return
                self.project_id = self.db.create_project(s, "draft", out_dir, n)
            else:
                done = sum(1 for r in self.renders.values() if r.get("status") == "ok")
                st = "rendering" if self._export_active else (
                    "done" if done >= n and n > 0 and self.renders else
                    ("failed" if self._export_failed else "draft"))
                self.db.save_state(self.project_id, s, st, out_dir, n,
                                   finished_parts=done)
            self.db.meta_set("current_project", str(self.project_id))
            self._ensure_thumb(self.project_id, s)
            self._set_saved(f"✓ Tersimpan otomatis {_human_time_now()}")
            self._saved_pending = False
        except Exception as e:  # penyimpanan tidak boleh mematikan aplikasi
            self._set_saved("Tidak bisa menyimpan")

    # ============================================================== video
    def _pick_video(self):
        start = os.path.dirname(self.state.video_path) if self.state.video_path else ""
        path, _ = QFileDialog.getOpenFileName(self, "Pilih video", start, config.VIDEO_FILTER)
        if path:
            self._load_video(path)

    def _load_video(self, path: str):
        if not self.render.ffmpeg_ready:
            self._error_dialog("FFmpeg tidak ditemukan",
                               "Aplikasi tidak bisa memotong video tanpa FFmpeg. "
                               "Pasang ulang aplikasi atau salin ffmpeg.exe ke folder bin.")
            return
        self.overlay.start("Membaca video…", os.path.basename(path), cancellable=False)
        QApplication.processEvents()
        try:
            meta = fu.probe_video(path)
        except fu.ProbeError as e:
            self.overlay.hide()
            self._error_dialog("Video tidak bisa dibuka", str(e))
            return
        except Exception:
            self.overlay.hide()
            self._error_dialog("Video tidak bisa dibuka", fu.FRIENDLY_PROBE_ERROR)
            return
        self.overlay.hide()
        self._set_video(path, meta)
        self.left_col.set_note(f"Video dimuat: {os.path.basename(path)} · lama {clock(meta['duration'], True)}")

    def _set_video(self, path: str, meta: dict):
        s = self.state
        s.video_path = path
        s.video_meta = dict(meta)
        if not self._title_touched or not s.title.strip() or s.title == "Judul Video":
            s.title = os.path.splitext(os.path.basename(path))[0]
            self._title_touched = True
        # batas jumlah part & titik manual lama tidak berlaku lagi
        s.cuts = None
        s.cuts_sig = ""
        s.part = 1
        self._silence_cache = None
        # hasil render proyek ini hanya berlaku untuk video yang sama; kalau ganti
        # video, baris render lama di DB juga dibuang supaya tidak dirender ulang
        # dengan signature yang sudah tidak cocok.
        self.renders = {}
        if self.project_id is not None:
            try:
                self.db.clear_renders(self.project_id)
            except Exception:
                pass
        self._export_failed = []
        self._undo.clear()
        self._redo.clear()
        self._now_snap = self._snap()
        self.preview_panel.load_video(path, meta["duration"], meta.get("fps") or 30)
        self.preview_panel.strip.clear_rendered()
        self.left_col.set_retry_visible(False)
        self.left_col.set_failed_text("")
        self._last_video_ok = True
        self._refresh_all()
        self._queue_save()
        if s.silence:
            self._silence_timer.start()

    def _check_video_timer(self):
        """Sesekali cek: apakah file video masih ada? (video bisa dipindah/dihapus)."""
        s = self.state
        if not s.video_path or self._export_active or self._loading:
            return
        ok = os.path.isfile(s.video_path)
        if ok != getattr(self, "_last_video_ok", True):
            self._last_video_ok = ok
            if not ok:
                s.video_meta = dict(s.video_meta or {})
                s.video_meta["duration"] = 0.0
                self.left_col.set_note("File videonya sudah tidak ada. Pilih ulang filenya di langkah 1.")
            else:
                # file kembali: baca ulang metadata supaya durasi pulih
                try:
                    meta = fu.probe_video(s.video_path)
                    s.video_meta = dict(meta)
                    self.preview_panel.load_video(s.video_path, meta["duration"],
                                                  meta.get("fps") or 30)
                    self.left_col.set_note("File video ditemukan lagi. Video siap dipotong.")
                except Exception:
                    self.left_col.set_note("File videonya ada, tapi tidak bisa dibaca. Pilih ulang filenya.")
            self._refresh_all()

    def _check_video_file(self, quiet: bool = False) -> bool:
        """Pastikan file video masih ada. Jika hilang, minta pilih ulang."""
        s = self.state
        if not s.video_path:
            return False
        if os.path.isfile(s.video_path):
            return True
        s.video_meta = dict(s.video_meta or {})
        s.video_meta["duration"] = 0.0
        if quiet:
            return False
        ok = dialogs.ConfirmDialog.ask(
            self, "File video tidak ditemukan",
            f"Video aslinya sudah dipindah atau dihapus:\n{s.video_path}\n\n"
            "Pilih ulang filenya supaya bisa lanjut.",
            "Pilih ulang video", "Nanti saja")
        if ok:
            self._pick_video()
        return False

    # ============================================================== latar
    def _set_mode(self, mode: str):
        if self._export_active:
            return
        if mode not in ("blur", "color", "image", "none"):
            return
        self.state.mode = mode
        self._on_user_change()

    def _on_color_changed(self, v: str):
        self.state.color = v
        self._on_user_change()

    def _pick_bg_image(self, which: int):
        start = os.path.dirname(self.state.bg_image or self.state.bg_image2 or self.state.video_path or "")
        path, _ = QFileDialog.getOpenFileName(self, "Pilih gambar latar", start, config.IMAGE_FILTER)
        if not path:
            return
        img = QImage(path)
        if img.isNull():
            self._error_dialog("Gambar tidak bisa dibuka",
                               "File gambar ini tidak bisa dibaca. Coba pilih gambar lain (PNG atau JPG).")
            return
        if which == 1:
            self.state.bg_image = path
        else:
            self.state.bg_image2 = path
        self._on_user_change()

    def _clear_bg_image(self, which: int):
        if which == 1:
            self.state.bg_image = ""
        else:
            self.state.bg_image2 = ""
        self._on_user_change()

    def _pick_logo(self):
        start = os.path.dirname(self.state.ov_path or self.state.video_path or "")
        path, _ = QFileDialog.getOpenFileName(self, "Pilih gambar tambahan (logo)", start, config.IMAGE_FILTER)
        if not path:
            return
        img = QImage(path)
        if img.isNull():
            self._error_dialog("Gambar tidak bisa dibuka",
                               "File gambar ini tidak bisa dibaca. Coba pilih gambar lain (PNG atau JPG).")
            return
        self.state.ov_path = path
        self.state.selected = "ov"
        self._on_user_change()

    def _remove_logo(self):
        self.state.ov_path = ""
        if self.state.selected == "ov":
            self.state.selected = ""
        self._on_user_change()

    def _pick_output_dir(self):
        start = str(output_root(self.state))
        os.makedirs(start, exist_ok=True) if not os.path.isdir(start) else None
        d = QFileDialog.getExistingDirectory(self, "Pilih folder hasil", start)
        if d:
            self.state.out_root = d
            self._on_user_change()

    # ============================================================== preview
    def _on_part_selected(self, idx0: int):
        if self._export_active:
            return
        self.state.part = max(1, min(self.layout.n, idx0 + 1))
        self.preview_panel.update_content(self.state, self.layout, self.state.part - 1)
        self._queue_save()

    def _on_preview_selected(self, sid: str):
        self.state.selected = sid if sid in ("t1", "t2", "t3", "ov") else ""
        self.left_col.refresh(self.state, self.layout)
        self.preview_panel.canvas.set_selected(self.state.selected)

    def _on_pos_moved(self, sid: str, x: float, y: float):
        if sid not in ("t1", "t2", "t3", "ov"):
            return
        setattr(self.state, "p_" + sid, [round(x, 1), round(y, 1)])
        self.state.selected = sid
        self.preview_panel.update_content(self.state, self.layout, self.state.part - 1)

    def _on_pos_committed(self):
        self._track()
        self._queue_save()

    def _nudge_selected(self, dx: int, dy: int):
        sid = self.state.selected
        if sid not in ("t1", "t2", "t3", "ov"):
            self.left_col.set_note("Pilih dulu tulisan atau logo di gambar contoh, lalu pakai tombol geser.")
            return
        p = getattr(self.state, "p_" + sid)
        p[0] = max(3.0, min(97.0, p[0] + dx * 0.5))
        p[1] = max(3.0, min(97.0, p[1] + dy * 0.5))
        self.preview_panel.update_content(self.state, self.layout, self.state.part - 1)
        self._track()
        self._queue_save()

    # ============================================================== silence
    def _resume_silence_after_load(self):
        """Proyek dengan "Potong saat suara jeda" aktif tapi titiknya hilang (proyek lama):
        hitung ulang titik potong ke jeda suara terdekat."""
        s = self.state
        if not s.silence or s.cuts or not has_video(s):
            return
        self._silence_sig = split_sig(s)
        if hasattr(self, "_silence_timer"):
            self._silence_timer.start()

    def _on_silence_toggled(self, on: bool):
        self.state.silence = bool(on)
        if on:
            self._silence_sig = split_sig(self.state)
            self._silence_timer.start()
        else:
            self._silence_timer.stop()
        self._on_user_change()

    def _on_safe_toggled(self, on: bool):
        self.preview_panel.set_safe_visible(bool(on) and self.state.step == 4)
        self._on_user_change()

    def _apply_silence_now(self):
        """Geser titik potong ke jeda suara terdekat (F21)."""
        s = self.state
        if not s.silence or not has_video(s) or self._silence_running:
            return
        if not self.render.ffmpeg_ready:
            return
        path = s.video_path
        key = (path, s.video_meta.get("duration"))
        if self._silence_cache is not None and self._silence_cache[0] == key:
            intervals = self._silence_cache[1]
            self._snap_cuts(intervals)
            return
        self._silence_running = True
        self.left_col.set_note("Mencari jeda suara di video…")
        def work():
            try:
                iv = fu.detect_silences(self.render.ffmpeg, path, float(s.video_meta.get("duration") or 0))
            except Exception:
                iv = []
            try:
                self.silenceReady.emit(json.dumps(iv))
            except RuntimeError:
                pass
        threading.Thread(target=work, daemon=True).start()

    def _silence_done(self, iv_json: str):
        self._silence_running = False
        try:
            iv = [tuple(x) for x in json.loads(iv_json)]
        except Exception:
            iv = []
        s = self.state
        self._silence_cache = ((s.video_path, s.video_meta.get("duration")), iv)
        self._snap_cuts(iv)

    def _snap_cuts(self, intervals: list):
        s = self.state
        lay = self.layout
        if not intervals:
            self.left_col.set_note("Tidak ditemukan jeda suara. Titik potong tetap seperti sebelumnya.")
            return
        new, moved = snap_cuts_to_silence(lay.cuts, intervals, lay.total)
        if moved == 0:
            self.left_col.set_note("Titik potong sudah di dekat jeda suara.")
            return
        s.cuts = new
        s.cuts_sig = split_sig(s)
        self._on_user_change()
        self.left_col.set_note(f"{moved} titik potong digeser ke jeda suara terdekat.")

    def _reset_manual_cuts(self):
        self.state.cuts = None
        self.state.cuts_sig = ""
        self._on_user_change()
        self.left_col.set_note("Titik potong kembali otomatis.")

    # ============================================================== caption
    def _copy_caption(self):
        text = caption_text(self.state, self.state.part, self.layout.n)
        cb = QGuiApplication.clipboard()
        if cb is not None:
            cb.setText(text)
        self.left_col.set_note(f"Caption disalin: {text}")
        self.toast.show_text("Caption disalin ke papan klip.")

    # ============================================================== export
    def _on_ctrl_e(self):
        self._show_page("edit")
        self._go_step(5)
        self._on_export_clicked()

    def _on_export_clicked(self):
        if self._export_active:
            return
        s = self.state
        if not self.render.ffmpeg_ready:
            self._error_dialog("FFmpeg tidak ditemukan",
                               "Aplikasi tidak bisa memotong video tanpa FFmpeg. "
                               "Pasang ulang aplikasi atau salin ffmpeg.exe ke folder bin.")
            return
        if not s.video_path or not has_video(s):
            self._error_dialog("Belum ada video",
                               "Pilih video dulu di langkah 1 supaya bisa disimpan.")
            self._go_step(1)
            return
        if not os.path.isfile(s.video_path):
            self._check_video_file()
            return
        missing = fu.missing_render_inputs(s)
        if missing:
            self._error_dialog("Ada gambar yang belum dipilih",
                               "Lengkapi dulu: " + ", ".join(missing) + ".")
            return
        self._sync_state_from_ui()
        self.layout = compute_layout(s)
        n = self.layout.n
        out_dir = str(output_dir(s))
        try:
            os.makedirs(out_dir, exist_ok=True)
        except OSError as e:
            self._error_dialog("Folder hasil tidak bisa dibuat",
                               f"Folder ini tidak bisa dibuat atau ditulis:\n{out_dir}\n\n"
                               "Ganti folder hasil lalu coba lagi.")
            return
        # ruang disk
        try:
            free = shutil.disk_usage(out_dir).free
            need = estimate_bytes(self.layout.segments)
            if free < need * 0.95:
                if not dialogs.ConfirmDialog.ask(
                        self, "Ruang penyimpanan hampir habis",
                        f"Sisa ruang {human_size(free)}, perkiraan hasil sekitar {human_size(need)}. "
                        "Kalau ruang tidak cukup, sebagian part bisa gagal. Lanjutkan?",
                        "Lanjutkan", "Batal"):
                    return
        except OSError:
            pass

        # proyek + render lama
        prev_status = None
        new_project = self.project_id is None
        if new_project:
            self.project_id = self.db.create_project(s, "draft", out_dir, n)
        else:
            info = self.db.get_project(self.project_id)
            prev_status = (info or {}).get("status")
        self.db.save_state(self.project_id, s, "rendering", out_dir, n)
        job = prepare_job(self.project_id, s, self.layout, out_dir)
        need_parts, skip_parts = parts_to_render(job, self.renders)

        # file hasil sudah ada -> tanya dulu
        overwrite_existing = False
        existing_paths = []
        for i, p in enumerate(job.paths):
            if (i + 1) not in skip_parts and os.path.isfile(p):
                existing_paths.append(p)
        if existing_paths:
            names = "\n".join("• " + os.path.basename(p) for p in existing_paths[:8])
            more = f"\n… dan {len(existing_paths) - 8} file lain" if len(existing_paths) > 8 else ""
            if not dialogs.ConfirmDialog.ask(
                    self, "File hasil sudah ada",
                    f"{len(existing_paths)} file hasil dengan nama yang sama sudah ada di folder:\n{out_dir}\n\n"
                    f"{names}{more}\n\nTimpa file itu dengan hasil yang baru?",
                    "Timpa file", "Jangan timpa", danger=False):
                if new_project:
                    # proyek baru yang batal: jangan tinggalkan sisa di Riwayat
                    self.db.delete_project(self.project_id)
                    self.project_id = None
                else:
                    self.db.set_status(self.project_id, prev_status or "draft")
                return
            overwrite_existing = True

        if not need_parts:
            self._export_finished_no_work()
            return

        # part yang belum selesai tapi sudah punya file -> timpa
        if overwrite_existing:
            pass

        job.order = [p - 1 for p in need_parts]
        self._export_job = job
        self._export_failed = []
        self._export_active = True
        self._skip_parts = skip_parts
        self._last_pct = 0.0
        # cache hitungan persen (segmen & bagian selesai) — dihitung ulang saat ada part selesai
        self._prog_job = None
        self._prog_segs = None
        self._prog_done = None
        self.render.silent_mode = self.silent
        self.render._update_threads()
        self.export_view.reset()
        self.export_view.set_progress(0.0, f"Membuat video part {need_parts[0]} dari {n}", "")
        # tampilkan preview part pertama yang dikerjakan
        self._export_cur_idx = need_parts[0] - 1
        self._show_export_part(self._export_cur_idx)
        self._show_page("export")
        self._set_export_chrome(True)
        self.left_col.set_export_state(True, False)
        self.left_col.set_failed_text("")
        self.left_col.set_retry_visible(False)
        self._update_undo_buttons()
        self.preview_panel.stop()
        self.render.start(job, skip=set(skip_parts))

    def _job_layout(self):
        """Layout milik job export yang sedang berjalan (fallback ke layout utama)."""
        job = self._export_job
        return job.layout if job is not None else self.layout

    def _job_state(self) -> ProjectState:
        job = self._export_job
        return job.state if job is not None else self.state

    def _show_export_part(self, idx0: int):
        lay = self._job_layout()
        js = self._job_state()
        st = ProjectState.from_dict(js.to_dict())
        st.selected = ""
        if not (0 <= idx0 < len(lay.segments)):
            return
        # gambar contoh untuk latar buram (jangan ulangi permintaan yang sama —
        # saat beberapa part berjalan paralel, partStarted bisa datang beruntun)
        seg = lay.segments[idx0]
        if self.render.ffmpeg_ready and js.video_path:
            key = (js.video_path, round(seg[0] + min(0.5, max(0.0, (seg[1] - seg[0]) / 3)), 2))
            if getattr(self, "_last_preview_req", None) != key:
                self._last_preview_req = key
                self.render.request_preview_frame(js.video_path,
                                                  seg[0] + min(0.5, max(0.0, (seg[1] - seg[0]) / 3)))
        self.export_view.preview.update_content(st, lay, idx0)
        self.export_view.preview.set_part(seg[0], seg[1])
        self.export_view.preview.strip.clear_rendered()

    def _on_export_frame(self, img: QImage):
        if not self._export_active or self._export_job is None:
            return
        idx = getattr(self, "_export_cur_idx", -1)
        lay = self._job_layout()
        if not (0 <= idx < len(lay.segments)):
            return
        self.export_view.preview._static_frame = img
        self.export_view.preview._static_key = (self._job_state().video_path,
                                                 round(lay.segments[idx][0], 2))
        self.export_view.preview.canvas.set_frame(img)

    def _on_render_part_started(self, part_no: int, n: int):
        idx0 = part_no - 1
        self._export_cur_idx = idx0
        self.export_view.set_part_status(part_no, n, "running")
        self.export_view.preview.strip.set_current(idx0)
        self._show_export_part(idx0)

    def _progress_base(self):
        """Bagian total durasi yang sudah selesai/dilewati (cache, dihitung ulang saat
        ada part selesai/skip — bukan tiap tick progres)."""
        job = self._export_job
        if job is None:
            return 0.0, 1.0, []
        lay = job.layout
        segs = getattr(self, "_prog_segs", None)
        if segs is None or self._prog_job is not job:
            segs = [max(0.0, e - s) for s, e in lay.segments]
            self._prog_segs = segs
            self._prog_job = job
            self._prog_total = sum(segs) or 1.0
        return 0.0, getattr(self, "_prog_total", 1.0) or 1.0, segs

    def _recalc_done_units(self):
        """Hitung ulang durasi part yang sudah jadi/dilewati (dipanggil sesekali saja)."""
        job = self._export_job
        if job is None:
            return 0.0
        _, _, segs = self._progress_base()
        skip = set(getattr(self, "_skip_parts", []) or [])
        done = 0.0
        for i, d in enumerate(segs):
            if (i + 1) in skip:
                done += d
            elif i + 1 in self.renders and self.renders[i + 1].get("status") == "ok":
                done += d
        self._prog_done = done
        return done

    def _on_render_progress(self, part_no: int, n: int, frac: float):
        if not self._export_active or self._export_job is None:
            return
        _, total, segs = self._progress_base()
        idx0 = part_no - 1
        if not (0 <= idx0 < len(segs)):
            return
        done = getattr(self, "_prog_done", None)
        if done is None:
            done = self._recalc_done_units()
        pct = 100.0 * (done + frac * segs[idx0]) / total
        pct = max(getattr(self, "_last_pct", 0.0), min(100.0, pct))
        self._last_pct = pct
        self.export_view.set_progress(pct)

    def _on_render_overall(self, pct: float, title: str, detail: str):
        pct = max(getattr(self, "_last_pct", 0.0), min(100.0, float(pct)))
        self._last_pct = pct
        if not self._export_active:
            return
        self.export_view.set_progress(pct, title, detail)

    def _on_render_part_finished(self, part_no: int, status: str, msg: str):
        job = self._export_job
        if job is None:
            return
        n = job.layout.n
        self.export_view.set_part_status(part_no, n, status, msg)
        self.export_view.preview.strip.set_rendered(part_no - 1, status)
        try:
            sig = job.signatures[part_no - 1]
            path = job.paths[part_no - 1]
        except IndexError:
            return
        self.renders[part_no] = {"status": status, "signature": sig, "file_path": path, "error": msg}
        try:
            self.db.set_render(self.project_id, part_no, sig, path, status, msg)
        except Exception:
            pass
        if status == "fail":
            self._export_failed.append(part_no)
        self._recalc_done_units()
        # hitung selesai
        done = sum(1 for r in self.renders.values() if r.get("status") == "ok")
        try:
            self.db.set_status(self.project_id, "rendering", finished_parts=done, total_parts=n)
        except Exception:
            pass
        if status == "fail":
            self.toast.show_text(f"Part {part_no} gagal: {msg}", 5000)

    def _on_render_state(self, st: str):
        if st == "paused":
            self.export_view.set_paused(True)
        elif st == "running":
            self.export_view.set_paused(False)

    def _on_render_paused(self, p: bool):
        self.export_view.set_paused(bool(p))

    def _on_render_finished(self, failed: list):
        self._export_active = False
        self._export_failed = list(failed)
        job = self._export_job
        n = job.layout.n if job is not None else self.layout.n
        ok = n - len(failed)
        if failed:
            title = "Selesai dengan catatan"
            detail = (f"{ok} dari {n} part berhasil. Part yang gagal: "
                      + ", ".join(str(x) for x in failed[:20]) + (", …" if len(failed) > 20 else "") +
                      ". Tekan “Coba lagi part yang gagal”.")
        else:
            title = "Semua video sudah jadi"
            detail = f"{n} part tersimpan di {output_dir(self.state)}"
        self.export_view.set_finished(not failed, title, detail)
        self.export_view.set_progress(100.0, title, detail)
        self.left_col.set_export_state(False)
        self.left_col.set_retry_visible(bool(failed))
        if failed:
            self.left_col.set_failed_text(
                f"{len(failed)} part gagal dibuat: {', '.join(str(x) for x in failed[:20])}"
                + (" …" if len(failed) > 20 else "") + ". Periksa pesan lalu tekan Coba lagi.")
        else:
            self.left_col.set_failed_text("")
        self._set_export_chrome(False)
        # simpan status akhir
        if self.project_id is not None:
            done = sum(1 for r in self.renders.values() if r.get("status") == "ok")
            self.db.set_status(self.project_id, "failed" if failed else "done",
                               finished_parts=done, total_parts=n)
            self.db.save_state(self.project_id, self.state,
                               "failed" if failed else "done", str(output_dir(self.state)), n,
                               finished_parts=done)
        self._refresh_step_extras()
        if not failed:
            self.toast.show_text("Semua video sudah jadi.", 5000)
            if not self.silent:
                QApplication.beep()
                try:
                    QGuiApplication.alert(self, 0)
                except Exception:
                    pass

    def _export_finished_no_work(self):
        self._export_active = False
        n = self.layout.n
        self.export_view.set_finished(True, "Semua video sudah jadi",
                                      f"{n} part tersimpan di {output_dir(self.state)}")
        self.export_view.set_progress(100.0, "Semua video sudah jadi",
                                      f"{n} part tersimpan di {output_dir(self.state)}")
        self.left_col.set_export_state(False)
        self.left_col.set_retry_visible(False)
        self.left_col.set_failed_text("")
        self._set_export_chrome(False)
        self._show_page("export")
        # semua part sudah jadi: pastikan status proyek Ikut "done"
        if self.project_id is not None:
            done = sum(1 for r in self.renders.values() if r.get("status") == "ok")
            try:
                self.db.set_status(self.project_id, "done", finished_parts=done, total_parts=n)
                self.db.save_state(self.project_id, self.state, "done",
                                   str(output_dir(self.state)), n, finished_parts=done)
            except Exception:
                pass
        self._refresh_step_extras()
        self.toast.show_text("Semua part sudah jadi sebelumnya. Tidak perlu render ulang.", 4500)
        if not self.silent:
            QApplication.beep()
            try:
                QGuiApplication.alert(self, 0)
            except Exception:
                pass

    def _toggle_pause(self):
        if self._export_active:
            self.render.toggle_pause()

    def _cancel_export(self):
        if not self._export_active:
            if self.stack.currentWidget() is self.export_view:
                self._export_back()
            return
        if not dialogs.ConfirmDialog.ask(
                self, "Batalkan membuat video?",
                "Part yang sudah jadi tetap tersimpan. Part yang sedang dibuat akan dibuang.",
                "Ya, batalkan", "Lanjutkan"):
            return
        self.render.stop()
        self._export_active = False
        self.export_view.set_finished(False, "Dibatalkan", "Part yang sudah jadi tetap tersimpan.")
        self.left_col.set_export_state(False)
        self._set_export_chrome(False)
        self._update_undo_buttons()
        if self.project_id is not None:
            done = sum(1 for r in self.renders.values() if r.get("status") == "ok")
            self.db.set_status(self.project_id, "draft", finished_parts=done, total_parts=self.layout.n)
        self._refresh_step_extras()
        self._go_step(5)
        self._show_page("edit")
        self.left_col.set_note("Dibatalkan. Tekan “Lanjutkan” untuk membuat part yang belum jadi.")

    def _export_back(self):
        self._show_page("edit")
        self._go_step(5)
        self.preview_panel.update_content(self.state, self.layout, self.state.part - 1)

    # ============================================================== proyek
    def _new_project(self):
        if self._export_active:
            return
        if not dialogs.ConfirmDialog.ask(
                self, "Mulai video baru?",
                "Pekerjaan sekarang tetap tersimpan di Riwayat, jadi masih bisa dibuka lagi nanti.",
                "Ya, mulai baru", "Batal"):
            return
        if self.project_id is not None:
            self._autosave()
        self.project_id = None
        self.renders = {}
        self._export_failed = []
        self._undo.clear()
        self._redo.clear()
        self.state = ProjectState()
        self._now_snap = self._snap()
        self._title_touched = False
        self.preview_panel.load_video("", 0, 30)
        self.preview_panel.strip.clear_rendered()
        self.preview_panel._static_frame = None
        self.left_col.set_note("")
        self.left_col.set_retry_visible(False)
        self.left_col.set_failed_text("")
        self._refresh_all()
        self._show_page("edit")
        self._go_step(1)
        self._set_saved("Simpan otomatis aktif")

    def _open_project(self, pid: int):
        if self._export_active:
            return
        info = self.db.get_project(pid)
        if info is None:
            return
        self._open_project_info(info)

    def _open_project_info(self, info: dict):
        self.overlay.start("Membuka proyek…", info.get("title") or "", cancellable=False)
        self.overlay.set_progress(30.0)
        QApplication.processEvents()
        pid = int(info.get("id") or 0)
        try:
            data = json.loads(info.get("state_json") or "{}")
        except json.JSONDecodeError:
            data = {}
        st = ProjectState.from_dict(data)
        meta_ok = False
        cached_meta = dict(st.video_meta or {})
        if st.video_path and os.path.isfile(st.video_path):
            try:
                st.video_meta = fu.probe_video(st.video_path)
                meta_ok = True
            except fu.ProbeError:
                # probe gagal (mis. file sedang dipakai): pakai info tersimpan
                st.video_meta = cached_meta
                meta_ok = float(cached_meta.get("duration") or 0) > 0
        elif st.video_path:
            st.video_meta = cached_meta
            st.video_meta["duration"] = 0.0
        self.overlay.set_progress(70.0)
        QApplication.processEvents()
        if self.project_id is not None and self.project_id != pid:
            self._autosave()
        self.project_id = pid
        self.state = st
        self._now_snap = self._snap()
        self._undo.clear()
        self._redo.clear()
        self._export_failed = []
        self.renders = self.db.renders_for(pid)
        self._title_touched = True
        self.layout = compute_layout(st)
        self._silence_cache = None
        if meta_ok:
            self.preview_panel.load_video(st.video_path, st.video_meta["duration"], st.video_meta.get("fps") or 30)
        else:
            self.preview_panel.load_video("", 0, 30)
        self.preview_panel.strip.clear_rendered()
        for pno, r in self.renders.items():
            if r.get("status") in ("ok", "fail"):
                self.preview_panel.strip.set_rendered(pno - 1, r["status"])
        self.overlay.set_progress(100.0)
        self.overlay.hide()
        self._refresh_all()
        self._show_page("edit")
        self._go_step(st.step)
        self._show_page("edit")
        self._resume_silence_after_load()
        if not meta_ok and st.video_path:
            self.left_col.set_note("Proyek dibuka. Video aslinya tidak ditemukan — pilih ulang filenya.")
            self._check_video_file()
        elif not st.video_path:
            self.left_col.set_note(f"Proyek “{st.title}” dibuka. Pilih videonya untuk lanjut.")
        else:
            done = sum(1 for r in self.renders.values() if r.get("status") == "ok")
            if done and done < self.layout.n:
                self.left_col.set_note(f"Proyek dibuka. {done} dari {self.layout.n} part sudah jadi — "
                                       "tekan “Lanjutkan” di langkah 5 untuk sisanya.")
            else:
                self.left_col.set_note(f"Proyek “{st.title}” dibuka.")
        self._queue_save()

    def _delete_project(self, pid: int):
        info = self.db.get_project(pid)
        title = (info or {}).get("title") or "video ini"
        if not dialogs.ConfirmDialog.ask(
                self, "Hapus dari riwayat?",
                f"“{title}” akan dihapus dari riwayat. File video aslinya tidak ikut terhapus.\n\n"
                "File hasil yang sudah jadi juga tidak dihapus.",
                "Hapus dari riwayat", "Batal", danger=False):
            return
        self.db.delete_project(pid)
        try:
            thumb = config.thumbs_dir() / f"proj_{pid}.jpg"
            if thumb.exists():
                thumb.unlink()
        except OSError:
            pass
        if pid == self.project_id:
            self.project_id = None
            self.renders = {}
        self._refresh_history()
        self.toast.show_text("Dihapus dari riwayat. File video aslinya tetap aman.")

    def _refresh_history(self):
        items = self.db.list_projects()
        now_info = None
        others = []
        for it in items:
            if it["id"] == self.project_id:
                now_info = it
            else:
                others.append(it)
        thumbs = {}
        for it in items:
            t = it.get("thumb") or ""
            if not (t and os.path.isfile(t)):
                # sudah dibuat tapi belum tercatat di database?
                cand = str(config.thumbs_dir() / f"proj_{it['id']}.jpg")
                if os.path.isfile(cand):
                    t = cand
            if t and os.path.isfile(t):
                img = QImage(t)
                if not img.isNull():
                    thumbs[it["id"]] = img
        now_thumb = thumbs.get(self.project_id) if self.project_id else None
        self.history.set_data(now_info, now_thumb, others, thumbs)
        # proyek yang belum punya sampul -> buat di latar belakang
        if now_info is not None and self.project_id not in thumbs:
            self._ensure_thumb(self.project_id, self.state)
        elif now_info is None and self.project_id is not None and self.state.video_path:
            self._ensure_thumb(self.project_id, self.state)

    # ============================================================== dialog
    def _error_dialog(self, title: str, body: str):
        from PySide6.QtWidgets import QMessageBox
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Icon.Warning)
        box.setWindowTitle(title)
        box.setText(title)
        box.setInformativeText(body)
        box.setTextFormat(Qt.TextFormat.PlainText)
        box.setStandardButtons(QMessageBox.StandardButton.Ok)
        box.button(QMessageBox.StandardButton.Ok).setText("Mengerti")
        box.exec()

    # ============================================================== pintasan
    def _on_ctrl_s(self):
        self._autosave_timer.stop()
        self._autosave()
        if self.project_id is not None:
            self.toast.show_text("Tersimpan.")
        else:
            self.toast.show_text("Belum ada yang perlu disimpan.", 2500)

    def _on_ctrl_o(self):
        if self._export_active:
            return
        self._show_page("edit")
        self._go_step(1)
        self._pick_video()

    def _on_space(self):
        if self.stack.currentWidget() is not self.page_edit:
            return
        if self._typing():
            return
        if self.state.video_path:
            self.preview_panel.toggle_play()

    def _on_arrow(self, d: int):
        if self.stack.currentWidget() is not self.page_edit:
            return
        if self._typing():
            return
        self.state.part = max(1, min(self.layout.n, self.state.part + d))
        self.preview_panel.update_content(self.state, self.layout, self.state.part - 1)
        self._queue_save()

    def _typing(self) -> bool:
        w = QApplication.focusWidget()
        from PySide6.QtWidgets import QLineEdit, QSpinBox, QAbstractSpinBox
        return isinstance(w, (QLineEdit, QAbstractSpinBox))

    # ============================================================== event
    def eventFilter(self, obj, ev):
        if obj is self.page_edit and ev.type() == QEvent.Type.Resize:
            self._apply_narrow()
            return super().eventFilter(obj, ev)
        if ev.type() == QEvent.Type.KeyPress:
            w = QApplication.focusWidget()
            from PySide6.QtWidgets import QLineEdit, QAbstractSpinBox
            if not isinstance(w, (QLineEdit, QAbstractSpinBox)):
                k = ev.key()
                if k == Qt.Key.Key_Space and obj is self.left_col.scroll.viewport():
                    ev.accept()
                    self._on_space()
                    return True
        return super().eventFilter(obj, ev)

    def keyPressEvent(self, e):
        k = e.key()
        ctrl = bool(e.modifiers() & (Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.MetaModifier))
        if not ctrl and not self._typing():
            if k == Qt.Key.Key_Space:
                self._on_space()
                return
            if k in (Qt.Key.Key_Left, Qt.Key.Key_Right):
                self._on_arrow(1 if k == Qt.Key.Key_Right else -1)
                return
        super().keyPressEvent(e)

    # ============================================================== layar sempit
    def _apply_narrow(self):
        """Di layar sempit: langkah di atas, lalu preview, lalu panel (urutan PRD)."""
        narrow = self.width() < config.BREAKPOINT_NARROW
        if narrow == getattr(self, "_narrow", None):
            return
        self._narrow = narrow
        # teks tombol header disingkat supaya muat di jendela sempit
        self.undo_btn.setText("↶" if narrow else "↶ Batalkan")
        self.redo_btn.setText("↷" if narrow else "↷ Ulangi")
        self.tab_edit.setText("Buat" if narrow else "Buat video")
        self.tab_hist.setText("Riwayat")
        self.theme_btn.setText(("Terang" if narrow else "Mode terang") if self.theme_pref == "dark"
                               else ("Gelap" if narrow else "Mode gelap"))
        self.silent_btn.setText("🔇" if narrow else "Senyap")
        self.saved_lbl.setVisible(not narrow)
        self.app_title.setText("✂" if narrow else "✂ Pemotong Part")
        # tombol header lebih rapat di jendela sempit supaya tidak saling tumpang tindih
        for b in (self.undo_btn, self.redo_btn, self.tab_edit, self.tab_hist,
                  self.theme_btn, self.silent_btn):
            b.setProperty("narrow", "true" if narrow else "false")
            b.style().unpolish(b)
            b.style().polish(b)
        self.header.layout().setContentsMargins(12 if narrow else 20, 0,
                                                12 if narrow else 20, 0)
        self.header.layout().setSpacing(2 if narrow else 6)
        lay = self.page_edit.layout()
        if lay is None:
            return
        while lay.count():
            lay.takeAt(0)
        if narrow:
            # kolom: langkah (scroll) di atas, preview di tengah, lalu panel
            self.preview_panel.setParent(self.page_edit)
            lay.setDirection(QBoxLayout.Direction.TopToBottom)
            lay.addWidget(self.left_col, 1)
            lay.addWidget(self.preview_panel, 0)
            self.left_col.setMinimumWidth(0)
            self.left_col.setMaximumWidth(16777215)
            self.preview_panel.setMinimumHeight(200)
            self.preview_panel.setMaximumHeight(16777215)
        else:
            self.preview_panel.setParent(self.page_edit)
            lay.setDirection(QBoxLayout.Direction.LeftToRight)
            lay.addWidget(self.left_col)
            lay.addWidget(self.preview_panel, 1)
            self.left_col.setMinimumWidth(380)
            self.left_col.setMaximumWidth(440)
            self.preview_panel.setMinimumHeight(0)
            self.preview_panel.setMaximumHeight(16777215)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self.overlay._refresh_geometry()
        self.toast.reposition()

    def closeEvent(self, e):
        if self._export_active:
            if not dialogs.ConfirmDialog.ask(
                    self, "Batalkan membuat video?",
                    "Part yang sudah jadi tetap tersimpan. Kamu bisa melanjutkannya nanti dari Riwayat.",
                    "Ya, tutup aplikasi", "Kembali"):
                e.ignore()
                return
            self.render.stop()
            # render sudah dibatalkan: jangan biarkan autosave menulis status "rendering"
            self._export_active = False
        try:
            self._autosave_timer.stop()
            self._autosave()
        except Exception:
            pass
        self.preview_panel.shutdown()
        e.accept()

    # ============================================================== mulai
    def _load_last(self):
        self._loading = True
        try:
            self._title_touched = False
            pid_raw = self.db.meta_get("current_project")
            info = None
            if pid_raw:
                try:
                    info = self.db.get_project(int(pid_raw))
                except ValueError:
                    info = None
            if info is None:
                rows = self.db.list_projects()
                info = rows[0] if rows else None
            if info is not None:
                self.project_id = int(info["id"])
                try:
                    data = json.loads(info.get("state_json") or "{}")
                except json.JSONDecodeError:
                    data = {}
                st = ProjectState.from_dict(data)
                st.selected = ""
                if st.video_path:
                    if os.path.isfile(st.video_path):
                        try:
                            st.video_meta = fu.probe_video(st.video_path)
                        except fu.ProbeError:
                            st.video_meta = dict(st.video_meta or {})
                            st.video_meta["duration"] = 0.0
                    else:
                        st.video_meta = dict(st.video_meta or {})
                        st.video_meta["duration"] = 0.0
                self.state = st
                self.renders = self.db.renders_for(self.project_id)
                self._title_touched = True
                if st.video_path and st.video_meta.get("duration", 0) > 0:
                    self.preview_panel.load_video(st.video_path, st.video_meta["duration"],
                                                  st.video_meta.get("fps") or 30)
                for pno, r in self.renders.items():
                    if r.get("status") in ("ok", "fail"):
                        self.preview_panel.strip.set_rendered(pno - 1, r["status"])
                self._now_snap = self._snap()
        finally:
            self._loading = False

    def showEvent(self, e):
        super().showEvent(e)
        self._apply_narrow()
        first = not getattr(self, "_shown_once", False)
        self._shown_once = True
        if first:
            # hanya saat pertama kali tampil: refresh penuh + catatan pembuka.
            # minimize/restore tidak boleh me-reset teks/daftar yang sedang dipilih.
            self._refresh_all()
            self._show_page("edit")
            self._resume_silence_after_load()
        if self.project_id is not None and not getattr(self, "_shown_note_once", False):
            self._shown_note_once = True
            st = self.state
            if st.video_path and not os.path.isfile(st.video_path):
                QTimer.singleShot(300, lambda: self.left_col.set_note(
                    "Video aslinya tidak ditemukan. Pilih ulang filenya di langkah 1."))
            elif not is_pristine(st):
                QTimer.singleShot(300, lambda: self.left_col.set_note("Pekerjaan terakhir sudah dikembalikan."))
