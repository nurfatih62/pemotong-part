"""Antrean render: proses FFmpeg dijalankan terpisah (QProcess) supaya tampilan tetap lancar,
prioritas proses di bawah normal, menyisakan 2 core, dan bisa dijeda/dibatalkan."""
from __future__ import annotations

import os
import re
import time
from dataclasses import dataclass, field

from PySide6.QtCore import QObject, QProcess, QTimer, Signal
from PySide6.QtGui import QImage

from . import config, overlay
from . import ffmpeg_utils as fu
from .state import (ProjectState, Layout, canvas_size, compute_layout, has_video,
                    output_dir, part_filename, render_signature)

RE_TIME = re.compile(r"out_time_us=(\d+)")


def friendly_ffmpeg_error(stderr_text: str, returncode: int = 0) -> str:
    t = (stderr_text or "").lower()
    if "no space left" in t or "disk full" in t or "not enough space" in t:
        return "Ruang penyimpanan penuh. Kosongkan ruang di disk lalu coba lagi."
    if "permission denied" in t or "access is denied" in t:
        return "Tidak bisa menulis file hasil. Tutup file yang sedang dipakai atau ganti folder hasil."
    if "no such file or directory" in t or "could not open input" in t or "error opening input" in t:
        return "File video tidak bisa dibuka. Pastikan file masih ada dan bisa dibaca."
    if "invalid data" in t or "moov atom not found" in t or "invalid nal unit" in t:
        return "File video rusak atau tidak bisa dibaca program ini."
    return "Render part ini gagal. Tekan “Coba lagi” untuk mengulang."


def set_below_normal(pid: int) -> bool:
    if not pid:
        return False
    try:
        import psutil
        p = psutil.Process(pid)
        p.nice(psutil.BELOW_NORMAL_PRIORITY_CLASS)
        return True
    except Exception:
        return False


@dataclass
class _Slot:
    """Satu proses FFmpeg yang sedang berjalan (bisa beberapa sekaligus)."""
    idx0: int
    out: str
    sig: str
    tmp: str
    dur: float
    proc: QProcess
    pos: float = 0.0
    t0: float = 0.0
    stderr: str = ""
    done: bool = False
    paused: bool = False

@dataclass
class RenderJob:
    """Daftar part yang perlu dirender."""
    project_id: int
    state: ProjectState
    layout: Layout
    out_dir: str
    paths: list[str] = field(default_factory=list)      # path hasil untuk tiap part
    signatures: list[str] = field(default_factory=list)  # sidik pengaturan tiap part
    order: list[int] = field(default_factory=list)       # urutan part yang dikerjakan
    existing: dict = field(default_factory=dict)         # part -> path file lama yang akan diganti
    ov_paths: list = field(default_factory=list)          # lapisan PNG sementara tiap part


class RenderManager(QObject):
    progress = Signal(int, int, float)        # part (1..n), n, pecahan 0..1 part ini
    partStarted = Signal(int, int)            # part (1..n), n
    partFinished = Signal(int, str, str)      # part (1..n), "ok"|"fail", pesan error
    overall = Signal(float, str, str)         # persen 0..100, judul overlay, detail
    finished = Signal(list)                   # daftar part yang gagal (nomor 1..n)
    stateChanged = Signal(str)                # idle|running|paused|canceled|done
    encoderReady = Signal(str)                # h264_amf / libx264
    _encoder_probe_done = Signal(str)          # hasil uji encoder dari thread latar

    def __init__(self, parent=None):
        super().__init__(parent)
        self.job: RenderJob | None = None
        self.ffmpeg = ""
        self.encoder = "libx264"
        self.threads = 4
        self.silent_mode = False
        self._proc: QProcess | None = None
        self._slots: dict[int, "_Slot"] = {}
        self._parallel = 1
        self._cur: int | None = None
        self._cur_dur = 0.0
        self._cur_tmp = ""
        self._cur_out = ""
        self._cur_sig = ""
        self._pos = 0.0
        self._mean_dur = 0.0
        self._done_units = 0.0
        self._total_units = 0.0
        self._parts_done = 0
        self._parts_failed: list[int] = []
        self._done_idx: set[int] = set()
        self._rate = 0.0           # detik video per detik (kecepatan nyata)
        self._cur_t0 = 0.0
        self._eta_deadline = 0.0
        self._canceling = False
        self._paused = False
        self._stderr = ""
        self._status = "idle"
        self._tick_timer = QTimer(self)
        self._tick_timer.setInterval(250)
        self._tick_timer.timeout.connect(self._emit_overall)
        self._decode_timer = QTimer(self)
        self._decode_timer.setInterval(180)
        self._decode_timer.timeout.connect(self._decode_tick)
        self._decoding = False
        self._encoder_probed = False
        self._encoder_done_cb = None
        self._encoder_thread = None
        self._async_encoder = ""
        self._encoder_probe_done.connect(self._async_encoder_done)

    # ---------------------------------------------------------------- setup
    def setup(self) -> bool:
        """Cari FFmpeg dan pilih encoder. True jika siap.

        Pengecekan encoder AMD (h264_amf) menjalankan FFmpeg sekali (~0,3 detik).
        Saat aplikasi dibuka, itu tidak perlu menahan tampilan: kalau `setup()` sudah
        pernah memilih encoder (atau ffmpeg sudah terdeteksi), pakai hasil itu.
        """
        self.ffmpeg = config.ffmpeg_path() or ""
        if not self.ffmpeg:
            return False
        if self._encoder_probed or self._encoder_thread is not None:
            self._update_threads()
            return True
        self.encoder = fu.detect_encoder(self.ffmpeg)
        self._encoder_probed = True
        self.encoderReady.emit(self.encoder)
        self._update_threads()
        return True

    def setup_async(self, on_done=None) -> None:
        """Cari FFmpeg lalu uji encoder di thread latar, supaya pembukaan aplikasi
        tidak menunggu 0,3 detik. Selama menunggu, encoder default (libx264) dipakai —
        part yang dirender sangat awal lalu terselesaikan lewat jalur fallback biasa."""
        self.ffmpeg = config.ffmpeg_path() or ""
        if not self.ffmpeg:
            return
        self._update_threads()
        if self._encoder_probed:
            if on_done is not None:
                on_done(self.encoder)
            return

        if on_done is not None:
            self._encoder_done_cb = on_done

        def work():
            enc = fu.detect_encoder(self.ffmpeg)
            self._async_encoder = enc
            try:
                self._encoder_probe_done.emit(enc)
            except Exception:
                pass

        import threading
        t = threading.Thread(target=work, daemon=True)
        self._encoder_thread = t
        t.start()

    def _async_encoder_done(self, enc: str = ""):
        enc = enc or getattr(self, "_async_encoder", "") or "libx264"
        self.encoder = enc
        self._encoder_probed = True
        self._update_threads()
        self.encoderReady.emit(enc)
        cb = getattr(self, "_encoder_done_cb", None)
        if cb is not None:
            self._encoder_done_cb = None
            try:
                cb(enc)
            except Exception:
                pass

    def _update_threads(self):
        try:
            import psutil
            logical = psutil.cpu_count(logical=True) or 4
        except Exception:
            logical = os.cpu_count() or 4
        budget = max(1, logical - 2)          # sisakan 2 core untuk sistem/tampilan
        if self.silent_mode:
            self._parallel = 1
            self.threads = max(1, min(2, logical - 2))
            return
        # Jalankan beberapa part sekaligus supaya startup FFmpeg tiap part yang
        # ~0,35 detik tidak menumpuk. Encoder AMD (GPU) paling untung 3 jalur;
        # libx264 (CPU) 2 jalur. Total thread tetap dibatasi sisa 2 core.
        if self.encoder == "h264_amf":
            par = 3 if budget >= 3 else 1
        else:
            par = 2 if budget >= 2 else 1
        self._parallel = par
        self.threads = max(1, budget // par)

    @property
    def ffmpeg_ready(self) -> bool:
        return bool(self.ffmpeg)

    @property
    def status(self) -> str:
        return self._status

    def _set_status(self, s: str):
        if s != self._status:
            self._status = s
            self.stateChanged.emit(s)

    def busy(self) -> bool:
        return self._status in ("running", "paused")

    # ---------------------------------------------------------------- mulai
    def start(self, job: RenderJob, skip: set[int] | None = None):
        """Mulai job. `skip` berisi nomor part (1..n) yang dilewati."""
        if self.busy():
            return
        self.stop(emit=False)
        self.job = job
        self._parts_failed = []
        self._done_idx = set(skip or ())
        self._parts_done = 0
        self._canceling = False
        self._paused = False
        self._pos = 0.0
        self._slots = {}
        self._decode_timer.stop()
        self._decoding = False
        n = job.layout.n
        dur_total = sum(max(0.0, e - s) for s, e in job.layout.segments)
        self._total_units = max(0.001, dur_total)
        self._done_units = sum(max(0.0, e - s) for i, (s, e) in enumerate(job.layout.segments)
                               if (i + 1) in (skip or set()))
        # perkiraan ukuran (sisa) untuk perkiraan sisa waktu
        self._mean_dur = dur_total / max(1, n)
        self._set_status("running")
        self._tick_timer.start()
        self._run_next()

    def _run_next(self):
        """Isi jalur kerja kosong dengan part berikutnya (bisa beberapa sekaligus)."""
        job = self.job
        if job is None or self._canceling:
            return
        if not self._slots:
            self._cur = None
            self._cur_tmp = ""
        while job.order and len(self._slots) < max(1, self._parallel):
            idx0 = job.order.pop(0)
            out = job.paths[idx0]
            sig = job.signatures[idx0]
            self._start_part(idx0, out, sig)
        if not self._slots and not job.order:
            self._finish_all()

    def _start_part(self, idx0: int, out: str, sig: str):
        job = self.job
        assert job is not None
        tmp = out + ".part.mp4"
        try:
            os.remove(tmp)
        except OSError:
            pass
        try:
            os.makedirs(os.path.dirname(out), exist_ok=True)
        except OSError:
            self._part_fail(idx0, "Folder hasil tidak bisa dibuat. Periksa izin folder.")
            return

        seg = job.layout.segments[idx0]
        dur = max(0.001, seg[1] - seg[0])

        # lapisan transparan (teks + logo) digambar oleh Qt — pakai ulang bila sudah ada.
        # WAJIB PNG: Qt menulis BMP 24-bit (tanpa alpha) → area transparan jadi hitam
        # dan menutupi gambar latar/video. Jangan ganti ke BMP demi kecepatan.
        ov_png = job.ov_paths[idx0] if idx0 < len(job.ov_paths) else os.path.join(
            str(config.tmp_dir()), f"ov_{os.getpid()}_{abs(hash((sig, idx0))) % 10 ** 9}.png")
        if not (os.path.isfile(ov_png) and os.path.getsize(ov_png) > 0):
            logo = overlay.load_logo({"items": [{"kind": "image", "path": job.state.ov_path}]}) if job.state.ov_path else None
            ov_img = overlay.render_overlay_image(job.state, idx0, job.layout.n, logo)
            if not ov_img.save(ov_png, "PNG"):
                self._part_fail(idx0, "Tidak bisa menyiapkan tulisan untuk part ini. Coba lagi.")
                return

        args = fu.build_render_args(self.ffmpeg, job.state, seg, idx0, job.layout.n, ov_png,
                                    tmp, self.encoder, self.threads)

        proc = QProcess(self)
        slot = _Slot(idx0=idx0, out=out, sig=sig, tmp=tmp, dur=dur, proc=proc,
                     t0=time.monotonic())
        self._slots[idx0] = slot
        # penanda "part utama" untuk tampilan (yang paling awal mulai)
        if self._cur is None:
            self._cur = idx0
            self._cur_dur = dur
            self._cur_tmp = tmp
            self._cur_out = out
            self._cur_sig = sig
            self._cur_t0 = slot.t0
            self._pos = 0.0
            self._proc = proc
            self._stderr = ""

        def on_out(_slot=slot):
            self._read_progress(_slot)

        def on_err(_slot=slot):
            self._read_stderr(_slot)

        def on_fin(code=-1, status=None, _slot=slot):
            self._proc_finished(_slot, code if code is not None else -1,
                                status if status is not None else QProcess.ExitStatus.CrashExit)

        def on_err2(err, _slot=slot):
            if err == QProcess.ProcessError.FailedToStart:
                self._proc_finished(_slot, -1, QProcess.ExitStatus.CrashExit)

        proc.readyReadStandardOutput.connect(on_out)
        proc.readyReadStandardError.connect(on_err)
        proc.finished.connect(on_fin)
        proc.errorOccurred.connect(on_err2)
        self.partStarted.emit(idx0 + 1, job.layout.n)
        proc.start(self.ffmpeg, args[1:])
        if not proc.waitForStarted(5000):
            self._slots.pop(idx0, None)
            try:
                proc.deleteLater()
            except Exception:
                pass
            self._part_fail(idx0, "FFmpeg tidak bisa dijalankan. Pasang ulang aplikasi.")
            return
        set_below_normal(int(proc.processId() or 0))
        if self._paused:
            self._suspend_proc(proc)

    # --------------------------------------------------------------- proses
    def _read_progress(self, slot: "_Slot | None" = None):
        slot = slot or self._slot_for_proc(self._proc)
        if slot is None:
            return
        data = bytes(slot.proc.readAllStandardOutput()).decode("utf-8", "replace")
        for line in data.splitlines():
            line = line.strip()
            m = RE_TIME.match(line)
            if m:
                try:
                    slot.pos = int(m.group(1)) / 1e6
                except ValueError:
                    pass
        if slot.idx0 == self._cur:
            self._pos = slot.pos
        self._emit_part_progress(slot)

    def _read_stderr(self, slot: "_Slot | None" = None):
        slot = slot or self._slot_for_proc(self._proc)
        if slot is None:
            return
        slot.stderr += bytes(slot.proc.readAllStandardError()).decode("utf-8", "replace")
        if len(slot.stderr) > 8000:
            slot.stderr = slot.stderr[-8000:]
        if slot.idx0 == self._cur:
            self._stderr = slot.stderr

    def _slot_for_proc(self, proc) -> "_Slot | None":
        if proc is None:
            return None
        for sl in self._slots.values():
            if sl.proc is proc:
                return sl
        return None

    def _proc_finished(self, slot, code, status, *_):
        job = self.job
        if job is None or not isinstance(slot, _Slot) or slot.done:
            return
        slot.done = True
        self._slots.pop(slot.idx0, None)
        try:
            slot.proc.deleteLater()
        except Exception:
            pass
        idx0 = slot.idx0
        tmp = slot.tmp
        out = slot.out
        # bersihkan lapisan PNG sementara part ini
        if idx0 < len(job.ov_paths):
            try:
                os.remove(job.ov_paths[idx0])
            except OSError:
                pass

        if self._canceling:
            try:
                os.remove(tmp)
            except OSError:
                pass
            if idx0 == self._cur:
                self._reset_primary()
            return

        ok = (code == 0 and status == QProcess.ExitStatus.NormalExit and os.path.isfile(tmp)
              and os.path.getsize(tmp) > 0)
        if ok:
            try:
                os.replace(tmp, out)
            except OSError as e:
                ok = False
                slot.stderr += f"\nreplace gagal: {e}"
        if ok:
            el = max(0.001, time.monotonic() - slot.t0)
            dur = slot.dur
            # kecepatan nyata yang relevan untuk sisa waktu adalah throughput
            # (durasi selesai / waktu), bukan kecepatan satu proses saat paralel
            conc = max(1, len(self._slots) + 1)
            inst = dur / el * conc
            if self._rate <= 0:
                self._rate = inst
            else:
                self._rate = self._rate * 0.6 + inst * 0.4
            self._parts_done += 1
            self._done_idx.add(idx0)
            self._done_units += dur
            if idx0 == self._cur:
                self._reset_primary()
            self.partFinished.emit(idx0 + 1, "ok", "")
            self._advance()
        else:
            try:
                if os.path.isfile(tmp):
                    os.remove(tmp)
            except OSError:
                pass
            msg = friendly_ffmpeg_error(slot.stderr, code if isinstance(code, int) else 0)
            if self.encoder == "h264_amf":
                # encoder AMD gagal: pindah ke libx264 lalu ulangi part ini
                self.encoder = "libx264"
                self._update_threads()
                self.encoderReady.emit(self.encoder)
                self._set_status("running")
                if idx0 == self._cur:
                    self._reset_primary()
                self._start_part(idx0, out, slot.sig)
                return
            if idx0 == self._cur:
                self._reset_primary()
            self._part_fail(idx0, msg)

    def _reset_primary(self):
        """Part utama selesai: tunjuk slot berikutnya (kalau ada) sebagai utama."""
        self._cur = None
        self._cur_dur = 0.0
        self._cur_tmp = ""
        self._cur_out = ""
        self._cur_sig = ""
        self._proc = None
        self._pos = 0.0
        self._stderr = ""
        for idx0, sl in sorted(self._slots.items()):
            self._cur = idx0
            self._cur_dur = sl.dur
            self._cur_tmp = sl.tmp
            self._cur_out = sl.out
            self._cur_sig = sl.sig
            self._cur_t0 = sl.t0
            self._pos = sl.pos
            self._proc = sl.proc
            self._stderr = sl.stderr
            break

    def _advance(self):
        if self.job is None:
            return
        QTimer.singleShot(10, self._after_advance)

    def _after_advance(self):
        if self._canceling:
            return
        if not self._slots:
            self._cur = None
        self._run_next()

    def _part_fail(self, idx0: int, msg: str):
        part_no = idx0 + 1
        self._parts_failed.append(part_no)
        self.partFinished.emit(part_no, "fail", msg)
        self._advance()

    def _finish_all(self):
        job = self.job
        self._tick_timer.stop()
        self._decode_timer.stop()
        failed = list(self._parts_failed)
        self._set_status("done")
        done_parts = job.layout.n - len(failed) if job else 0
        self.overall.emit(100.0, "Selesai" if not failed else "Selesai dengan catatan",
                          f"{done_parts} dari {job.layout.n} part berhasil." if job else "")
        self.finished.emit(failed)

    # --------------------------------------------------------------- kendali
    def toggle_pause(self):
        if not self.busy():
            return
        self._paused = not self._paused
        if self._paused:
            self._set_status("paused")
            for sl in list(self._slots.values()):
                self._suspend_proc(sl.proc)
        else:
            self._set_status("running")
            for sl in list(self._slots.values()):
                self._resume_proc(sl.proc)
        self._emit_overall()

    def _suspend_proc(self, proc):
        if proc is None or not proc.processId():
            return
        try:
            import psutil
            psutil.Process(int(proc.processId())).suspend()
        except Exception:
            pass

    def _resume_proc(self, proc):
        if proc is None or not proc.processId():
            return
        try:
            import psutil
            psutil.Process(int(proc.processId())).resume()
        except Exception:
            pass

    def stop(self, emit: bool = True):
        """Batalkan render sekarang juga (aman dipanggil walau status bukan running)."""
        # Tandai semua slot selesai dan `_canceling` SEBELUM mematikan proses:
        # sinyal finished dari proses yang di-kill bisa datang langsung di dalam
        # _kill_proc (waitForFinished) dan tidak boleh dianggap part gagal
        # (dulu itu memicu _advance -> _run_next yang memulai part baru).
        self._canceling = True
        slots = list(self._slots.values())
        self._slots = {}
        for sl in slots:
            sl.done = True
        for sl in slots:
            self._kill_proc(sl.proc)
            try:
                os.remove(sl.tmp)
            except OSError:
                pass
        stale = self._proc
        self._proc = None
        if stale is not None and all(sl.proc is not stale for sl in slots):
            self._kill_proc(stale)
        if self._status not in ("running", "paused"):
            self._canceling = False
            self._tick_timer.stop()
            self._remove_tmp()
            return
        self._paused = False
        self._remove_tmp()
        self._cleanup_stop()

    def _kill_proc(self, proc):
        try:
            pid = int(proc.processId() or 0)
            if pid:
                try:
                    import psutil
                    ps = psutil.Process(pid)
                    for ch in ps.children(recursive=True):
                        try:
                            ch.kill()
                        except Exception:
                            pass
                    ps.kill()
                except Exception:
                    pass
            proc.kill()
            proc.waitForFinished(2000)
        except Exception:
            pass
        try:
            proc.deleteLater()
        except Exception:
            pass

    def _remove_tmp(self):
        if not self._cur_tmp:
            return
        try:
            if os.path.isfile(self._cur_tmp):
                os.remove(self._cur_tmp)
        except OSError:
            pass
        self._cur_tmp = ""

    def _cleanup_stop(self):
        self._canceling = False
        self._tick_timer.stop()
        self._decode_timer.stop()
        self._decoding = False
        self._cur = None
        self._cur_tmp = ""
        self._done_idx = set()
        self._slots = {}
        if self.job is not None:
            self.job.order = []
        self._set_status("canceled")

    # ------------------------------------------------------------- progres
    def _emit_part_progress(self, slot: "_Slot | None" = None):
        if self.job is None:
            return
        if slot is None:
            if self._cur is None:
                return
            slot = self._slots.get(self._cur)
            if slot is None:
                return
        frac = max(0.0, min(1.0, slot.pos / slot.dur if slot.dur > 0 else 0.0))
        self.progress.emit(slot.idx0 + 1, self.job.layout.n, frac)

    def _eta_seconds(self) -> float:
        if self.job is None or self._rate <= 0:
            return 0.0
        # jumlah semua posisi part yang sedang berjalan (paralel)
        running = sum(min(sl.pos, sl.dur) for sl in self._slots.values())
        if not self._slots and self._cur is not None:
            running = min(self._pos, self._cur_dur)
        remaining_units = max(0.0, self._total_units - self._done_units - running)
        return remaining_units / self._rate

    def _emit_overall(self):
        if self.job is None:
            return
        if not self.busy():
            return
        n = self.job.layout.n
        # jangan pernah melaporkan 100% selama masih ada part yang belum selesai
        # (posisi ffmpeg bisa melewati durasi segmen sesaat sebelum proses ditutup)
        if self._slots:
            # semua part yang berjalan (paralel) ikut dihitung
            pos = sum(min(sl.pos, sl.dur) for sl in self._slots.values())
        else:
            pos = min(self._pos, self._cur_dur) if self._cur is not None else 0.0
        done = self._done_units + pos
        pct = 100.0 * done / self._total_units if self._total_units > 0 else 0.0
        pct = max(0.0, min(99.0, pct))
        # part yang sedang dikerjakan harus part yang benar-benar berjalan
        if self._cur is not None:
            part_no = self._cur + 1
        else:
            # tidak ada part berjalan: pakai part berikutnya yang belum selesai/gagal
            sisa = [i + 1 for i in range(n)
                    if (i + 1) not in self._parts_failed and i not in (self._done_idx or set())]
            part_no = sisa[0] if sisa else n
        # sisa nyata = part yang belum selesai dan belum gagal
        selesai = set(self._done_idx or ())
        belum = [i for i in range(n) if (i + 1) not in self._parts_failed and i not in selesai]
        if self._cur is not None and self._cur in belum:
            belum.remove(self._cur)
        remaining = len(belum)
        title = f"Membuat video part {part_no} dari {n}"
        if self._status == "paused":
            title = "Dijeda — " + title
        bits = []
        if remaining > 0 and self._cur is not None:
            bits.append(f"masih {remaining} part lagi")
        eta = self._eta_seconds()
        if eta > 0:
            from .state import human_duration
            txt = human_duration(eta)
            if txt != "0 detik":
                bits.append(f"perkiraan sisa {txt}")
        self.overall.emit(pct, title, ", ".join(bits) if bits else "")
        self._emit_part_progress()

    # ------------------------------------------- gambar contoh untuk overlay
    def request_preview_frame(self, video: str, t: float):
        """Ambil satu frame video untuk latar buram di layar export (dijalankan sekali)."""
        if not self.ffmpeg_ready or not video or not os.path.isfile(video):
            return
        self._decoding = True
        self._decode_video, self._decode_t = video, float(t)
        self._decode_timer.start()

    def _decode_tick(self):
        if not self._decoding:
            self._decode_timer.stop()
            return
        self._decoding = False
        self._decode_timer.stop()
        data = fu.grab_frame(self.ffmpeg, self._decode_video, self._decode_t, width=320)
        img = QImage.fromData(data, "PNG") if data else QImage()
        if not img.isNull():
            self.frameReady.emit(img)

    frameReady = Signal(QImage)
    pausedChanged = Signal(bool)


def prepare_job(project_id: int, state: ProjectState, layout: Layout, out_dir: str,
                existing_files: dict | None = None) -> RenderJob:
    """Siapkan RenderJob: nama file, sidik pengaturan, dan urutan kerja."""
    n = layout.n
    paths = [os.path.join(out_dir, part_filename(state, i + 1, n)) for i in range(n)]
    sigs = [render_signature(state, layout, i) for i in range(n)]
    tmp = str(config.tmp_dir())
    ov_paths = [os.path.join(tmp, f"ov_{os.getpid()}_{abs(hash((project_id, sigs[i], i))) % 10 ** 9}.png")
                for i in range(n)]
    job = RenderJob(project_id=project_id, state=state, layout=layout, out_dir=out_dir,
                    paths=paths, signatures=sigs, order=list(range(n)), ov_paths=ov_paths)
    job.existing = dict(existing_files or {})
    return job


def parts_to_render(job: RenderJob, renders: dict) -> tuple[list[int], list[int]]:
    """Tentukan part yang perlu dirender ulang dan yang bisa dilewati.

    render: dict part_no(1..n) -> {signature, status, file_path}
    Kembalikan (perlu_render, bisa_dilewati). Nomor part 1..n.
    """
    need: list[int] = []
    skip: list[int] = []
    for idx0 in range(job.layout.n):
        part_no = idx0 + 1
        r = renders.get(part_no)
        path = job.paths[idx0]
        if (r and r.get("status") == "ok" and r.get("signature") == job.signatures[idx0]
                and r.get("file_path") == path and os.path.isfile(path)
                and os.path.getsize(path) > 0):
            skip.append(part_no)
        else:
            need.append(part_no)
    return need, skip
