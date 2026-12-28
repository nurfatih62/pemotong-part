"""Kumpulan uji otomatis (test suite) untuk memvalidasi kriteria penerimaan PRD versi 1."""
from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

# Jalankan dalam mode headless Qt
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

# Buat instansiasi aplikasi untuk kebutuhan Qt GUI / Font / Image
_app = QApplication.instance() or QApplication([])

from app import config, ffmpeg_utils as fu, fonts, overlay
from app.db import Database
from app.state import (
    FALLBACK_DURATION,
    Layout,
    ProjectState,
    caption_text,
    compute_layout,
    output_dir,
    part_filename,
    part_label,
    season_episode_tag,
    title_lines,
)


class TestPemotongPartPRD(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.fonts = fonts.register_fonts()
        cls.ffmpeg = config.ffmpeg_path()
        cls.ffprobe = config.ffprobe_path()
        cls.test_dir = Path(os.environ.get("PEMOTONG_TEST_DIR") or (Path(tempfile.gettempdir()) / "pemotong_part_test"))
        cls.test_dir.mkdir(parents=True, exist_ok=True)

        cls.sample_16x9 = cls.test_dir / "sample_16x9.mp4"
        cls.sample_vertical = cls.test_dir / "sample_vertical.mov"
        cls.sample_4x3 = cls.test_dir / "sample_4x3.mkv"

    def test_f1_video_probe(self):
        """Kriteria F1: File MP4, MOV, MKV dapat dibaca dan info videonya terbaca."""
        for path in (self.sample_16x9, self.sample_vertical, self.sample_4x3):
            self.assertTrue(path.exists(), f"File {path.name} harus ada.")
            meta = fu.probe_video(str(path))
            self.assertGreater(meta["duration"], 0)
            self.assertGreater(meta["width"], 0)
            self.assertGreater(meta["height"], 0)
            self.assertTrue(meta["has_audio"])

    def test_f2_serial_season_episode(self):
        """Kriteria F2: Season dan Episode bisa ditampilkan/disembunyikan masing-masing."""
        s = ProjectState()
        s.kind = "Serial"
        s.season = 1
        s.episode = 5

        # Keduanya tampil
        s.show_season = True
        s.show_episode = True
        self.assertEqual(season_episode_tag(s), "S1 E5")

        # Matikan season -> episode tetap tampil
        s.show_season = False
        self.assertEqual(season_episode_tag(s), "E5")

        # Matikan episode -> season tampil
        s.show_season = True
        s.show_episode = False
        self.assertEqual(season_episode_tag(s), "S1")

        # Mode Film -> kosong
        s.kind = "Film"
        self.assertEqual(season_episode_tag(s), "")

    def test_f3_auto_cut(self):
        """Kriteria F3: Potong otomatis menurut jumlah part atau durasi."""
        s = ProjectState()
        s.video_meta["duration"] = 180.0  # 3 menit

        # Menurut jumlah part: 3 part = 60 detik per part
        s.by = "n"
        s.count = 3
        lay = compute_layout(s)
        self.assertEqual(lay.n, 3)
        self.assertEqual(lay.cuts, [60.0, 120.0])
        self.assertEqual(lay.segments, [(0.0, 60.0), (60.0, 120.0), (120.0, 180.0)])

        # Menurut durasi: tiap part 50 detik -> 4 part (50, 50, 50, 30)
        s.by = "d"
        s.dur = 50
        lay = compute_layout(s)
        self.assertEqual(lay.n, 4)
        self.assertEqual(lay.cuts, [50.0, 100.0, 150.0])

    def test_f11_part_label_end(self):
        """Kriteria F11: Nomor part bertambah otomatis dan part terakhir diberi END jika part > 1."""
        self.assertEqual(part_label(0, 3), "PART 1")
        self.assertEqual(part_label(1, 3), "PART 2")
        self.assertEqual(part_label(2, 3), "PART 3 END")
        # Jika hanya 1 part, tidak perlu END
        self.assertEqual(part_label(0, 1), "PART 1")

    def test_f17_title_position(self):
        """Kriteria F17: Letak judul samping, atas, atau bawah season/episode."""
        s = ProjectState()
        s.title = "Drakor Seru"
        s.kind = "Serial"
        s.season = 1
        s.episode = 1
        s.show_season = True
        s.show_episode = True

        s.title_pos = "side"
        self.assertEqual(title_lines(s), ["Drakor Seru S1 E1"])

        s.title_pos = "above"
        self.assertEqual(title_lines(s), ["Drakor Seru", "S1 E1"])

        s.title_pos = "below"
        self.assertEqual(title_lines(s), ["S1 E1", "Drakor Seru"])

    def test_f24_copy_caption(self):
        """Kriteria F24: Salin caption berisi judul, season/eps, nomor part, dan hashtag."""
        s = ProjectState()
        s.title = "Anime Hebat"
        s.kind = "Serial"
        s.season = 2
        s.episode = 3
        cap = caption_text(s, 1, 3)
        self.assertIn("Anime Hebat", cap)
        self.assertIn("S2 E3", cap)
        self.assertIn("Part 1", cap)
        self.assertIn("#fyp", cap)
        self.assertIn("#part1", cap)

    def test_sqlite_persistence(self):
        """Kriteria F18: Simpan otomatis dan pemulihan data proyek dari SQLite."""
        db_file = self.test_dir / "test_db.sqlite"
        if db_file.exists():
            db_file.unlink()

        db = Database(db_file)
        s = ProjectState()
        s.title = "Proyek Percobaan"
        s.count = 5
        s.extra = "Follow akun ini"

        pid = db.create_project(s, "draft", "C:/Videos/Proyek Percobaan", 5)
        self.assertGreater(pid, 0)

        # Ubah data dan simpan
        s.count = 7
        db.save_state(pid, s, total_parts=7)

        # Muat kembali
        loaded = db.get_project(pid)
        self.assertIsNotNone(loaded)
        s_restored = ProjectState.from_dict(json.loads(loaded["state_json"]))
        self.assertEqual(s_restored.title, "Proyek Percobaan")
        self.assertEqual(s_restored.count, 7)
        self.assertEqual(s_restored.extra, "Follow akun ini")

        db.close()


class TestPerbaikanBug(unittest.TestCase):
    """Uji regresi untuk perbaikan dari BUG_REPORT.md (logika murni tanpa GUI)."""

    def test_bug13_snap_cuts_min_gap(self):
        """BUG-13: jarak ke akhir video harus >= max(min_gap, 0.02)."""
        from app.state import snap_cuts_to_silence
        cuts, moved = snap_cuts_to_silence([19.95], [(19.9, 20.0)], 20.0)
        self.assertTrue(all(20.0 - c >= 0.02 for c in cuts))
        self.assertTrue(all(20.0 - c >= 0.5 for c in cuts), cuts)

    def test_bug21_human_duration(self):
        """BUG-21: pembulatan durasi ramah (bukan '1 menit' untuk 59,6 dtk)."""
        from app.state import human_duration
        self.assertEqual(human_duration(59.6), "1 menit")
        self.assertEqual(human_duration(3601), "1 jam 1 detik")
        self.assertEqual(human_duration(3661), "1 jam 1 menit")
        self.assertEqual(human_duration(59), "59 detik")

    def test_bug22_safe_title(self):
        """BUG-22: nama perangkat Windows & karakter format dibuang."""
        from app.state import safe_title
        for bad in ("CON", "prn", "Aux", "NUL", "COM1", "lpt9"):
            self.assertNotEqual(safe_title(bad).upper(), bad.upper(), bad)
        self.assertEqual(safe_title("a‮b"), "ab")
        self.assertEqual(safe_title(""), "Video")

    def test_bug23_caption_film(self):
        """BUG-23: caption Film tidak memuat musim/episode."""
        s = ProjectState()
        s.title = "Film Seru"
        s.kind = "Film"
        cap = caption_text(s, 2, 3)
        self.assertIn("Film Seru", cap)
        self.assertIn("Part 2", cap)
        self.assertNotIn("S1", cap)
        self.assertNotIn("E1", cap)

    def test_bug24_empty_title(self):
        """BUG-24: judul kosong tidak dipaksa jadi 'Judul Video' saat sync."""
        s = ProjectState()
        s.title = ""
        self.assertEqual(s.title, "")
        self.assertEqual(output_dir(s).name, "Video")


    def test_preview_small_aspect(self):
        """Preview kecil harus mengikuti rasio kanvas output (vertikal 9:16, horizontal 16:9)."""
        from app.widgets.preview import to_small
        from app.state import ProjectState, overlay_spec
        s = ProjectState()
        s.title = "Uji"
        s.mode = "none"
        spec = overlay_spec(s, 0, 3)
        self.assertEqual((spec["w"], spec["h"]), (1920, 1080))
        small = to_small(spec, 192, 108)
        self.assertEqual((small["w"], small["h"]), (192, 108))
        # rasio teks harus sama dengan rasio kanvas
        k = 192 / 1920
        for it in small["items"]:
            if it["kind"] == "text":
                self.assertAlmostEqual(it["px"], spec["items"][0]["px"] * k, places=6)
                break
        s.mode = "blur"
        spec2 = overlay_spec(s, 0, 3)
        self.assertEqual((spec2["w"], spec2["h"]), (1080, 1920))


    def test_legacy_cuts_without_sig_dropped(self):
        """Proyek lama (titik manual tanpa cuts_sig) → pakai jumlah part yang tersimpan."""
        from app.state import ProjectState, compute_layout
        d = ProjectState().to_dict()
        d["count"] = 4
        d["cuts"] = [60.0, 120.0, 180.0]   # 4 part manual tanpa penanda pengaturan
        d["cuts_sig"] = ""
        s = ProjectState.from_dict(d)
        self.assertIsNone(s.cuts)
        lay = compute_layout(s)
        self.assertFalse(lay.manual)
        self.assertEqual(lay.n, 4)
        # titik manual yang punya penanda pengaturan cocok tetap dipakai
        d["cuts_sig"] = "n|4|60|0"
        s2 = ProjectState.from_dict(d)
        self.assertEqual(len(s2.cuts or []), 3)
        self.assertTrue(compute_layout(s2).manual)

    def test_cuts_dropped_when_split_changes(self):
        """Titik potong manual tidak berlaku lagi bila jumlah part / cara membagi diubah."""
        from app.state import ProjectState, compute_layout, split_sig
        s = ProjectState()
        s.video_meta = {"duration": 20.0}
        s.count = 3
        lay = compute_layout(s)
        self.assertEqual(lay.n, 3)
        s.cuts = list(lay.cuts)
        s.cuts_sig = split_sig(s)
        lay2 = compute_layout(s)
        self.assertTrue(lay2.manual)
        self.assertEqual(lay2.n, 3)
        # pengguna mengubah jumlah part -> titik manual dibuang, pembagian otomatis
        s.count = 5
        lay3 = compute_layout(s)
        self.assertFalse(lay3.manual)
        self.assertEqual(lay3.n, 5)
        self.assertIsNone(s.cuts)
        # pengaturan sama tetap memakai titik manual
        s.cuts = [4.0, 11.0]
        s.cuts_sig = split_sig(s)
        s2 = ProjectState.from_dict(s.to_dict())
        lay4 = compute_layout(s2)
        self.assertTrue(lay4.manual)
        self.assertEqual(lay4.n, 3)

    def test_perf_encoder_args_cepat(self):
        """Encoder memakai setelan cepat: libx264 veryfast, AMD quality=speed."""
        x = fu.encoder_args("libx264", 4)
        self.assertIn("veryfast", x)
        a = fu.encoder_args("h264_amf", 4)
        self.assertIn("speed", a)
        # batas bitrate & profil tetap sama seperti sebelumnya
        self.assertIn("8M", x)
        self.assertIn("high", x)

    def test_perf_latar_gambar_statisl(self):
        """Gambar latar statis di-loop 1 fps (bukan fps video) dan hold dekat durasi."""
        from app.state import ProjectState, compute_layout
        s = ProjectState()
        s.video_meta = {"duration": 20.0, "width": 1280, "height": 720, "fps_str": "30"}
        s.count = 4
        s.mode = "image"
        td = Path(os.environ.get("PEMOTONG_TEST_DIR") or (Path(tempfile.gettempdir()) / "pemotong_part_test"))
        s.bg_image = str(td / "bg_top.png")
        s.bg_image2 = str(td / "bg_bottom.png")
        s.img_count = 2
        lay = compute_layout(s)
        args = fu.build_render_args("ffmpeg", s, lay.segments[0], 0, lay.n,
                                    "ov.png", "out.mp4", "libx264", 4)
        # semua loop gambar latar memakai 1 fps
        n_loop = args.count("-loop")
        self.assertGreaterEqual(n_loop, 1)
        framerates = [args[i + 1] for i, a in enumerate(args) if a == "-framerate"]
        self.assertTrue(framerates and all(f == "1" for f in framerates))
        # hold tidak lagi durasi + 1 detik
        dur = lay.segments[0][1] - lay.segments[0][0]
        holds = [float(args[i + 1]) for i, a in enumerate(args) if a == "-t"]
        self.assertTrue(any(abs(h - dur) < 0.5 for h in holds))

    def test_perf_parallel_threads(self):
        """Mode paralel: total thread tetap <= jumlah core - 2; mode senyap 1 jalur."""
        from app.render import RenderManager
        import psutil
        r = RenderManager()
        logical = psutil.cpu_count(logical=True) or os.cpu_count() or 4
        r.silent_mode = False
        r.encoder = "h264_amf"
        r._update_threads()
        self.assertGreaterEqual(r._parallel, 1)
        self.assertLessEqual(r.threads * r._parallel, max(1, logical - 2))
        r.encoder = "libx264"
        r._update_threads()
        self.assertGreaterEqual(r._parallel, 1)
        self.assertLessEqual(r.threads * r._parallel, max(1, logical - 2))
        r.silent_mode = True
        r._update_threads()
        self.assertEqual(r._parallel, 1)
        self.assertLessEqual(r.threads, 2)

    def test_overlay_png_beralpha(self):
        """Lapisan teks per part WAJIB PNG (BMP dari Qt 24-bit tanpa alpha -> gambar latar tertutup hitam)."""
        from app.render import prepare_job
        from app.state import ProjectState, compute_layout
        s = ProjectState()
        s.video_meta = {"duration": 20.0, "width": 1280, "height": 720, "fps_str": "30"}
        s.count = 2
        lay = compute_layout(s)
        job = prepare_job(1, s, lay, str(Path(tempfile.gettempdir())))
        self.assertTrue(job.ov_paths)
        for p in job.ov_paths:
            self.assertTrue(p.lower().endswith(".png"), p)

    def test_perf_batal_tidak_anggap_gagal(self):
        """stop() menandai semua slot selesai & `_canceling` SEBELUM proses dimatikan.

        Sinyal `finished` dari proses yang di-kill bisa datang langsung di dalam
        `_kill_proc` (waitForFinished). Dulu itu dianggap part gagal lalu memulai
        part baru di tengah pembatalan.
        """
        from app.render import RenderManager, RenderJob, _Slot
        from app.state import ProjectState, Layout
        r = RenderManager()
        lay = Layout(n=2, cuts=[1.0], segments=[(0.0, 1.0), (1.0, 2.0)], total=2.0)
        job = RenderJob(project_id=1, state=ProjectState(), layout=lay, out_dir="",
                        paths=["a.mp4", "b.mp4"], signatures=["s1", "s2"],
                        order=[0, 1], ov_paths=["", ""])
        r.job = job
        r._set_status("running")
        events = []
        r.partFinished.connect(lambda *a: events.append(("fin",) + a))
        r.partStarted.connect(lambda *a: events.append(("start",) + a))

        class FakeProc:
            def processId(self): return 0
            def kill(self): pass
            def waitForFinished(self, ms=0): return True
            def deleteLater(self): pass

        sl = _Slot(idx0=0, out="a.mp4", sig="s1", tmp="a.mp4.part.mp4", dur=1.0,
                   proc=FakeProc(), t0=0.0)
        r._slots = {0: sl}
        r._cur = 0
        r._cur_dur = 1.0
        r._cur_tmp = sl.tmp
        r._proc = sl.proc
        r.stop()
        # 1) slot ditandai selesai, daftar slot kosong, status dibatalkan
        self.assertTrue(sl.done)
        self.assertEqual(r._slots, {})
        self.assertEqual(r.status, "canceled")
        # 2) tidak ada part yang dianggap gagal / tidak ada part baru dimulai
        self.assertEqual(events, [])
        self.assertEqual(job.order, [])
        # 3) sinyal finished yang datang terlambat diabaikan
        r._proc_finished(sl, -1, None)
        self.assertEqual(events, [])
        self.assertEqual(r.status, "canceled")

if __name__ == "__main__":
    import json
    unittest.main()
