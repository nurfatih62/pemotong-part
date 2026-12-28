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


if __name__ == "__main__":
    import json
    unittest.main()
