# Daftar Bug — Pemotong Part v1.0.0

Hasil audit menyeluruh (baca kode + uji GUI nyata). Tidak ada file sumber yang diubah saat audit.
Tanda: **TERKONFIRMASI** = sudah direproduksi di runtime; **KODE** = dipastikan dari pembacaan kode.

Dipakai sebagai TODO perbaikan. Centang `[x]` bila sudah diperbaiki & diuji.

---

## 🔴 KRITIS

- [ ] **BUG-01 — Tombol latar (Langkah 3) tidak bisa diganti dengan klik; selalu kembali ke "Buram"** — TERKONFIRMASI
  - Lokasi: `app/widgets/steps.py:455-466` (`_build_step3`), `app/widgets/steps.py:955-956` (`refresh`), `app/main_window.py:487` (`_sync_state_from_ui`)
  - Reproduksi: buka video → Langkah 3 → klik "Warna polos" / "Gambar sendiri" / "Horizontal saja".
  - Gejala: klik tidak berpengaruh; mode tetap "Buram".
  - Akar: `ModeButton` checkable tapi tanpa `QButtonGroup`/`setAutoExclusive(True)` → beberapa tombol bisa tercentang bersamaan; `_sync_state_from_ui` memilih dari dict order (`blur` duluan) sehingga selalu `blur`; `refresh` lalu `setChecked(m == s.mode)` meng-uncheck tombol yang diklik.
  - Perbaikan (teruji): `b.setAutoExclusive(True)` di `_build_step3` untuk keempat tombol (parent sama), atau `QButtonGroup(exclusive=True)`; alternatif `_set_mode(mode)` jadikan sumber kebenaran.
  - Uji setelah fix: klik color → `state.mode == "color"`; klik none → `state.mode == "none"`.

- [ ] **BUG-02 — State proyek masih bisa diubah selama export → hasil part tidak konsisten** — KODE
  - Lokasi: `app/main_window.py:935-953`, `app/main_window.py:302-318` (`_show_page`), `app/main_window.py:234-235` (tab), `app/main_window.py:288-295` (`dropEvent`)
  - Reproduksi: mulai export → klik tab "Buat video" → ubah mode/latar/tulisan atau drag-drop video lain.
  - Akar: `RenderJob.state` adalah objek `ProjectState` yang sama dengan `self.state` (`main_window.py:910`, `render.py:62`); `job.layout/signatures/paths` snapshot, tetapi `_start_part` membaca `job.state` (`render.py:197-198, 212-213`, `build_render_args(job.state, ...)`).
  - Perbaikan: guard `_export_active` di `dropEvent` + nonaktifkan tab saat export; atau `prepare_job` menyimpan salinan `ProjectState.from_dict(state.to_dict())`.

- [ ] **BUG-03 — Klik "Simpan semua video" lagi setelah semua part jadi → status DB tetap "rendering"** — TERKONFIRMASI
  - Lokasi: `app/main_window.py:930-933`, `app/main_window.py:1078-1087` (`_export_finished_no_work`)
  - Reproduksi: export 2 part sampai selesai (status `done`) → klik "Simpan semua video" lagi.
  - Gejala teruji: `first done: db status=done` → `second click: db status=rendering`; toast "Semua part sudah jadi sebelumnya…".
  - Akar: `_on_export_clicked` menulis `save_state(..., "rendering", ...)` di baris 909 sebelum cek `need_parts`; `_export_finished_no_work()` tidak pernah memanggil `db.set_status(..., "done")`.
  - Perbaikan: set `done` + `finished_parts`/`total_parts` di `_export_finished_no_work`; lebih baik tunda tulis `"rendering"` sampai benar ada part yang dirender.

- [ ] **BUG-04 — Batal di dialog "File hasil sudah ada" → status "rendering" tertinggal untuk proyek baru** — KODE
  - Lokasi: `app/main_window.py:907-928`
  - Reproduksi: proyek belum pernah disimpan → nama file hasil sama sudah ada → export → "Jangan timpa".
  - Akar: baris 908 sudah `create_project(..., "rendering", ...)` lalu baris 927 hanya `set_status(..., "draft")`; proyek baru tetap `project_id` terpakai; status proyek lama yang tadinya `done` bisa turun jadi `draft` (lihat BUG-39).
  - Perbaikan: buat proyek setelah konfirmasi; kalau baru dibuat dan dibatalkan → kembalikan `self.project_id = None`; pulihkan status lama.

---

## 🟠 SEDANG

- [ ] **BUG-05 — Mode senyap tidak bisa diaktifkan dari UI + beep tetap berbunyi saat export selesai** — TERKONFIRMASI
  - Lokasi: `app/main_window.py:48, 940, 1072-1074`; `app/render.py:120-122`; tidak ada widget di `app/widgets/` yang menyetel `silent`.
  - Gejala teruji: `win.silent == False`, `db.meta_get("silent") is None`.
  - Perbaikan: tambah toggle "Mode senyap" (header/langkah 5) simpan `db.meta_set("silent", ...)`; di `_on_render_finished` bungkus `QApplication.beep()` + `QGuiApplication.alert` dengan `if not self.silent:`.

- [ ] **BUG-06 — Label "Menyimpan…" macet di proyek kosong (pristine)** — TERKONFIRMASI
  - Lokasi: `app/main_window.py:517-522` (`_queue_save`), `app/main_window.py:565-587` (`_autosave`), `app/main_window.py:323-331` (`_go_step`)
  - Gejala teruji: setelah `_go_step(2)` proyek pristine: `project_id=None`, `saved="Menyimpan…"` tetap setelah 900 ms.
  - Akar: `_autosave` return lebih awal (baris 573) tanpa mengubah label.
  - Perbaikan: di jalur return pristine set `self._set_saved("Simpan otomatis aktif")`.

- [ ] **BUG-07 — Ctrl+S di proyek kosong menampilkan toast "Tersimpan." padahal tidak menyimpan** — TERKONFIRMASI
  - Lokasi: `app/main_window.py:1282-1285`
  - Gejala teruji: toast "Tersimpan." tampil, `project_id` tetap `None`.
  - Perbaikan: cek `project_id is not None` sebelum toast, atau pesan "Belum ada yang perlu disimpan".

- [ ] **BUG-08 — Video dihapus sesaat lalu dikembalikan → durasi tidak pernah pulih** — TERKONFIRMASI (logika)
  - Lokasi: `app/main_window.py:644-656` (`_check_video_timer`)
  - Reproduksi: hapus/pindah file video (timer 1,2 dtk mendeteksi → `video_meta["duration"]=0.0`) → kembalikan file.
  - Gejala: `has_video(s)` tetap `False` (duration 0); preview kosong; export bilang "Belum ada video".
  - Perbaikan: saat `ok` kembali `True` (sebelumnya `False`), `fu.probe_video` ulang lalu pulihkan `video_meta`, `_refresh_all()`.

- [ ] **BUG-09 — `_on_export_frame` bisa `IndexError` bila `_export_cur_idx` basi** — KODE
  - Lokasi: `app/main_window.py:967-970`; `render.py:478-495` (`request_preview_frame` timer 180 ms)
  - Perbaikan: cek `0 <= self._export_cur_idx < len(self.layout.segments)` + `_export_active`, kalau tidak abaikan frame.

- [ ] **BUG-10 — `_on_render_part_finished` mengakses `self._export_job` tanpa cek `None`** — KODE
  - Lokasi: `app/main_window.py:1004-1016`
  - Perbaikan: `job = self._export_job; if job is None: return`, pakai `job.signatures/paths`.

- [ ] **BUG-11 — `_on_render_finished` memakai `self.layout.n` bukan `job.layout.n`** — KODE
  - Lokasi: `app/main_window.py:1040-1041, 1063-1068`
  - Perbaikan: `n = job.layout.n` bila job ada.

- [ ] **BUG-12 — `_last_pct` tidak di-reset antar export → progress mulai dari angka lama** — KODE
  - Lokasi: `app/main_window.py:980-996`, `939`
  - Perbaikan: `self._last_pct = 0.0` saat export mulai.

- [ ] **BUG-13 — `snap_cuts_to_silence`: kondisi `total - c >= min_gap or total - c >= 0.02` selalu sama dengan `>= 0.02`** — TERKONFIRMASI (nilai)
  - Lokasi: `app/state.py:437-441`
  - Uji: `snap_cuts_to_silence([19.95], [(19.9, 20.0)], 20.0)` → `([19.95], 0)`; part terakhir 0.05 dtk.
  - Perbaikan: `total - c >= max(min_gap, 0.02)` atau sesuai maksud asli (`min_gap` saja).

- [ ] **BUG-14 — Dialog hapus proyek menjanjikan opsi "kosongkan juga file hasilnya?" yang tidak ada** — KODE
  - Lokasi: `app/main_window.py:1222-1239`
  - Perbaikan: hapus kalimat, atau implementasikan opsi hapus file hasil.

- [ ] **BUG-15 — Thumbnail yatim: `thumbs/proj_<id>.jpg` tidak ikut dihapus saat proyek dihapus** — KODE
  - Lokasi: `app/db.py:148-152`, `app/main_window.py:1239`
  - Perbaikan: hapus file thumbnail (best-effort) di `_delete_project`.

- [ ] **BUG-16 — `_silence_timer` tidak di-stop saat "Potong saat suara jeda" di-uncheck** — KODE
  - Lokasi: `app/main_window.py:779-783` (aman karena `_apply_silence_now` cek `s.silence`); tetap rapikan.

- [ ] **BUG-17 — Safezone "Tandai bagian tertutup TikTok" hilang setelah pindah langkah lalu kembali** — KODE
  - Lokasi: `app/main_window.py:785-787`; `show_safe` hanya diset di `_on_safe_toggled`; `_go_step`→`_refresh_all` tidak memanggil `set_safe_visible`.
  - Perbaikan: sinkronkan `set_safe_visible(state.safe and step == 4)` di `_refresh_all`.

- [ ] **BUG-18 — `eventFilter` kedua menimpa yang pertama → handler Space di viewport scroll mati** — KODE
  - Lokasi: `app/main_window.py:1318-1328` dan `1383-1386`
  - Perbaikan: gabung jadi satu `eventFilter` (Space viewport + resize page_edit).

- [ ] **BUG-19 — Klik mouse langsung ke angka `PartSpinBox` belum terverifikasi fokus** — KODE
  - Lokasi: `app/widgets/steps.py:140-208`
  - Perbaikan: uji manual; bila perlu tangani fokus dari klik.

---

## 🟡 RINGAN / KOSMETIK

- [ ] **BUG-20 — Kode mati / tidak konsisten**
  - `app/main_window.py:1269` `ConfirmDialog.ask(...) if False else None`
  - `app/main_window.py:1299` `canvas.selected.emit("") if False else None`
  - `app/main_window.py:1103-1104` `overlay.btnCancel` tidak pernah ditampilkan (tak berguna)
  - `app/widgets/export_view.py:105-109` `_on_cancel_click` pakai `self._finished` yang tidak diinisialisasi di `__init__` (dead code — tombol cancel langsung emit `cancelClicked`)
  - `app/widgets/steps.py:216` signal `importDropped` tidak terpakai
  - `app/widgets/dropdown.py:80-81` `ensureVisible` no-op (popup tanpa scroll untuk layar pendek)

- [ ] **BUG-21 — `human_duration(59.6)` → "1 menit", `human_duration(3601)` → "1 jam"** — TERKONFIRMASI
  - Lokasi: `app/state.py:564-573` (pembulatan `round`)

- [ ] **BUG-22 — `safe_title` meloloskan nama perangkat terlarang Windows & karakter RTL** — TERKONFIRMASI
  - Lokasi: `app/state.py:494-503`; uji: `safe_title("CON")=="CON"`, `"NUL"`, `"aux"`.
  - Perbaikan: tambah akhiran untuk CON/PRN/AUX/NUL/COM1-9/LPT1-9; buang karakter format Unicode.

- [ ] **BUG-23 — `caption_text` selalu "Part {n}" untuk Film** — KODE (`app/state.py:485-490`); interpretasi, PRD tak menyebut.

- [ ] **BUG-24 — Judul dikosongkan → kembali "Judul Video" saat `_sync_state_from_ui`** — KODE (`app/main_window.py:474`)

- [ ] **BUG-25 — `_apply_narrow` early-return saat status sama** — KODE (`app/main_window.py:1343-1347`); saat ini tidak ada bug nyata.

- [ ] **BUG-26 — `_open_project_info` probe ulang video blocking (timeout 40 dtk), overlay tak bisa dibatalkan** — KODE (`app/main_window.py:1161-1206`)

- [ ] **BUG-27 — Riwayat "Sedang diproses (x dari y part selesai)" nyangkut** — akibat BUG-03/04; cek setelah fix.

- [ ] **BUG-28 — `_on_render_progress` menghitung part skip dua kali (dari `_skip_parts` dan `self.renders` ok)** — KODE (`app/main_window.py:980-996`); persen bisa 100 lebih cepat (di-clamp).

- [ ] **BUG-29 — `_ensure_thumb` gagal → tidak retry sampai pemicu berikutnya** — KODE (`app/main_window.py:524-563`); minor.

- [ ] **BUG-30 — `_show_export_part` pakai `self.layout` global → preview part salah bila layout berubah** — KODE; sama dengan BUG-02.

- [ ] **BUG-31 — `closeEvent` saat export: `_export_active` tetap True → `_autosave` menulis status "rendering"** — KODE (`app/main_window.py:1393-1409`, `577`); ter-reset di `main.py` saat buka.

- [ ] **BUG-32 — `_cancel_export` → `_go_step(5)`/`_show_page("edit")`; catatan dipasang setelah** — OK, hanya catatan.

- [ ] **BUG-33 — AMF fallback `_start_part` interplay guard** — sudah diverifikasi jalan (export nyata berhasil); tidak perlu.

- [ ] **BUG-34 — `render.stop()` saat status bukan running: `self._proc = None` tanpa kill** — KODE defensif (`render.py:385-392`).

- [ ] **BUG-35 — `_emit_overall` `part_no` bisa menunjuk part yang sudah gagal** — KODE (`render.py:440-478`).

- [ ] **BUG-36 — `tests.py` hanya 7 test; tidak ada test GUI/export** — QA.

- [ ] **BUG-37 — `remaining` di `_emit_overall` setelah part gagal bisa lebih besar dari sisa nyata** — KODE.

- [ ] **BUG-38 — `_set_video` reset `self.renders = {}` tapi baris DB lama tetap ada → semua part dirender ulang** — KODE (hanya pemborosan).

- [ ] **BUG-39 — Batal dialog overwrite: `set_status(project_id, "draft")` menurunkan proyek "done" → "draft"** — KODE (`app/main_window.py:927`).

- [ ] **BUG-40 — `_refresh_step_extras` disk check OSError → `set_space_text("")`** — OK, catatan.

- [ ] **BUG-41 — `default_out_root` tidak membuat folder sampai dipakai** — OK.

- [ ] **BUG-42 — QSS `QLabel#appTitle > span` tak pernah berlaku (QLabel tanpa HTML)** — KOSMETIK (`app/theme.py`).

- [ ] **BUG-43 — `_apply_theme` memanggil `_fix_spin_alignment`** — OK (dipanggil setelah `_build_ui`).

- [ ] **BUG-44 — `showEvent` memanggil `_refresh_all` tiap minimize/restore** — bisa menghilangkan seleksi teks di `title_edit`; minor UX.

- [ ] **BUG-45 — `_ensure_manual_reset` insert hard-coded indeks 2 di step 2** — catatan maintenance (`app/widgets/steps.py:1022-1032`).

- [ ] **BUG-46 — `PartStrip` mode list `rows = min(5, max(1, (n+11)//12))`** — OK (max 500 part → 5 baris, sisanya scroll).

- [ ] **BUG-47 — `_nudge_selected`/drag tidak masuk undo sampai `posCommitted`** — desain, OK.

- [ ] **BUG-48 — `_on_part_selected` tidak memanggil `_track`** — desain, OK.

---

## Urutan perbaikan yang disarankan

1. BUG-01 (mode latar) — 1 baris, sudah teruji.
2. BUG-02 (state berubah saat export).
3. BUG-03 / BUG-04 / BUG-39 (status DB nyangkut "rendering"/"draft").
4. BUG-05 (mode senyap + beep).
5. BUG-06 / BUG-07 (label "Menyimpan…" & Ctrl+S palsu).
6. BUG-08 (video kembali tak pulih).
7. Lain-lain ringan/kosmetik.

## Catatan lingkungan

- Uji dilakukan dengan `PEMOTONG_DATA_DIR` sementara; DB asli `%LOCALAPPDATA%\Pemotong Part\pemotong_part.db` tidak disentuh.
- Fixture uji: siapkan 3 video contoh (MP4, MOV, MKV) di folder uji lalu set `PEMOTONG_TEST_DIR`
  (default: `<temp>/pemotong_part_test`).
- Tidak ada file sumber yang diubah saat audit (hanya laporan ini).

## Status pengerjaan

| ID | Status | Tanggal | Catatan |
|----|--------|---------|---------|
| BUG-01 | belum | | |
| BUG-02 | belum | | |
| BUG-03 | belum | | |
| BUG-04 | belum | | |
| BUG-05 | belum | | |
| BUG-06 | belum | | |
| BUG-07 | belum | | |
| BUG-08 | belum | | |
| BUG-09 | belum | | |
| BUG-10 | belum | | |
| BUG-11 | belum | | |
| BUG-12 | belum | | |
| BUG-13 | belum | | |
| BUG-14 | belum | | |
| BUG-15 | belum | | |
| BUG-16 | belum | | |
| BUG-17 | belum | | |
| BUG-18 | belum | | |
| BUG-19 | belum | | |
| BUG-20 | belum | | |
| BUG-21 | belum | | |
| BUG-22 | belum | | |
| BUG-23 | belum | | |
| BUG-24 | belum | | |
| BUG-25 | belum | | |
| BUG-26 | belum | | |
| BUG-27 | belum | | |
| BUG-28 | belum | | |
| BUG-29 | belum | | |
| BUG-30 | belum | | |
| BUG-31 | belum | | |
| BUG-32 | belum | | |
| BUG-33 | belum | | |
| BUG-34 | belum | | |
| BUG-35 | belum | | |
| BUG-36 | belum | | |
| BUG-37 | belum | | |
| BUG-38 | belum | | |
| BUG-39 | belum | | |
| BUG-40 | belum | | |
| BUG-41 | belum | | |
| BUG-42 | belum | | |
| BUG-43 | belum | | |
| BUG-44 | belum | | |
| BUG-45 | belum | | |
| BUG-46 | belum | | |
| BUG-47 | belum | | |
| BUG-48 | belum | | |

