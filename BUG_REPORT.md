# Daftar Bug — Pemotong Part v1.0.0

Hasil audit menyeluruh (baca kode + uji GUI nyata). Tidak ada file sumber yang diubah saat audit.
Tanda: **TERKONFIRMASI** = sudah direproduksi di runtime; **KODE** = dipastikan dari pembacaan kode.

Dipakai sebagai TODO perbaikan. Centang `[x]` bila sudah diperbaiki & diuji.

---

## 🔴 KRITIS

- [x] **BUG-01 — Tombol latar (Langkah 3) tidak bisa diganti dengan klik; selalu kembali ke "Buram"** — TERKONFIRMASI
  - Lokasi: `app/widgets/steps.py:455-466` (`_build_step3`), `app/widgets/steps.py:955-956` (`refresh`), `app/main_window.py:487` (`_sync_state_from_ui`)
  - Reproduksi: buka video → Langkah 3 → klik "Warna polos" / "Gambar sendiri" / "Horizontal saja".
  - Gejala: klik tidak berpengaruh; mode tetap "Buram".
  - Akar: `ModeButton` checkable tapi tanpa `QButtonGroup`/`setAutoExclusive(True)` → beberapa tombol bisa tercentang bersamaan; `_sync_state_from_ui` memilih dari dict order (`blur` duluan) sehingga selalu `blur`; `refresh` lalu `setChecked(m == s.mode)` meng-uncheck tombol yang diklik.
  - Perbaikan (teruji): `b.setAutoExclusive(True)` di `_build_step3` untuk keempat tombol (parent sama), atau `QButtonGroup(exclusive=True)`; alternatif `_set_mode(mode)` jadikan sumber kebenaran.
  - Uji setelah fix: klik color → `state.mode == "color"`; klik none → `state.mode == "none"`.

- [x] **BUG-02 — State proyek masih bisa diubah selama export → hasil part tidak konsisten** — KODE
  - Lokasi: `app/main_window.py:935-953`, `app/main_window.py:302-318` (`_show_page`), `app/main_window.py:234-235` (tab), `app/main_window.py:288-295` (`dropEvent`)
  - Reproduksi: mulai export → klik tab "Buat video" → ubah mode/latar/tulisan atau drag-drop video lain.
  - Akar: `RenderJob.state` adalah objek `ProjectState` yang sama dengan `self.state` (`main_window.py:910`, `render.py:62`); `job.layout/signatures/paths` snapshot, tetapi `_start_part` membaca `job.state` (`render.py:197-198, 212-213`, `build_render_args(job.state, ...)`).
  - Perbaikan: guard `_export_active` di `dropEvent` + nonaktifkan tab saat export; atau `prepare_job` menyimpan salinan `ProjectState.from_dict(state.to_dict())`.

- [x] **BUG-03 — Klik "Simpan semua video" lagi setelah semua part jadi → status DB tetap "rendering"** — TERKONFIRMASI
  - Lokasi: `app/main_window.py:930-933`, `app/main_window.py:1078-1087` (`_export_finished_no_work`)
  - Reproduksi: export 2 part sampai selesai (status `done`) → klik "Simpan semua video" lagi.
  - Gejala teruji: `first done: db status=done` → `second click: db status=rendering`; toast "Semua part sudah jadi sebelumnya…".
  - Akar: `_on_export_clicked` menulis `save_state(..., "rendering", ...)` di baris 909 sebelum cek `need_parts`; `_export_finished_no_work()` tidak pernah memanggil `db.set_status(..., "done")`.
  - Perbaikan: set `done` + `finished_parts`/`total_parts` di `_export_finished_no_work`; lebih baik tunda tulis `"rendering"` sampai benar ada part yang dirender.

- [x] **BUG-04 — Batal di dialog "File hasil sudah ada" → status "rendering" tertinggal untuk proyek baru** — KODE
  - Lokasi: `app/main_window.py:907-928`
  - Reproduksi: proyek belum pernah disimpan → nama file hasil sama sudah ada → export → "Jangan timpa".
  - Akar: baris 908 sudah `create_project(..., "rendering", ...)` lalu baris 927 hanya `set_status(..., "draft")`; proyek baru tetap `project_id` terpakai; status proyek lama yang tadinya `done` bisa turun jadi `draft` (lihat BUG-39).
  - Perbaikan: buat proyek setelah konfirmasi; kalau baru dibuat dan dibatalkan → kembalikan `self.project_id = None`; pulihkan status lama.

---

## 🟠 SEDANG

- [x] **BUG-05 — Mode senyap tidak bisa diaktifkan dari UI + beep tetap berbunyi saat export selesai** — TERKONFIRMASI
  - Lokasi: `app/main_window.py:48, 940, 1072-1074`; `app/render.py:120-122`; tidak ada widget di `app/widgets/` yang menyetel `silent`.
  - Gejala teruji: `win.silent == False`, `db.meta_get("silent") is None`.
  - Perbaikan: tambah toggle "Mode senyap" (header/langkah 5) simpan `db.meta_set("silent", ...)`; di `_on_render_finished` bungkus `QApplication.beep()` + `QGuiApplication.alert` dengan `if not self.silent:`.

- [x] **BUG-06 — Label "Menyimpan…" macet di proyek kosong (pristine)** — TERKONFIRMASI
  - Lokasi: `app/main_window.py:517-522` (`_queue_save`), `app/main_window.py:565-587` (`_autosave`), `app/main_window.py:323-331` (`_go_step`)
  - Gejala teruji: setelah `_go_step(2)` proyek pristine: `project_id=None`, `saved="Menyimpan…"` tetap setelah 900 ms.
  - Akar: `_autosave` return lebih awal (baris 573) tanpa mengubah label.
  - Perbaikan: di jalur return pristine set `self._set_saved("Simpan otomatis aktif")`.

- [x] **BUG-07 — Ctrl+S di proyek kosong menampilkan toast "Tersimpan." padahal tidak menyimpan** — TERKONFIRMASI
  - Lokasi: `app/main_window.py:1282-1285`
  - Gejala teruji: toast "Tersimpan." tampil, `project_id` tetap `None`.
  - Perbaikan: cek `project_id is not None` sebelum toast, atau pesan "Belum ada yang perlu disimpan".

- [x] **BUG-08 — Video dihapus sesaat lalu dikembalikan → durasi tidak pernah pulih** — TERKONFIRMASI (logika)
  - Lokasi: `app/main_window.py:644-656` (`_check_video_timer`)
  - Reproduksi: hapus/pindah file video (timer 1,2 dtk mendeteksi → `video_meta["duration"]=0.0`) → kembalikan file.
  - Gejala: `has_video(s)` tetap `False` (duration 0); preview kosong; export bilang "Belum ada video".
  - Perbaikan: saat `ok` kembali `True` (sebelumnya `False`), `fu.probe_video` ulang lalu pulihkan `video_meta`, `_refresh_all()`.

- [x] **BUG-09 — `_on_export_frame` bisa `IndexError` bila `_export_cur_idx` basi** — KODE
  - Lokasi: `app/main_window.py:967-970`; `render.py:478-495` (`request_preview_frame` timer 180 ms)
  - Perbaikan: cek `0 <= self._export_cur_idx < len(self.layout.segments)` + `_export_active`, kalau tidak abaikan frame.

- [x] **BUG-10 — `_on_render_part_finished` mengakses `self._export_job` tanpa cek `None`** — KODE
  - Lokasi: `app/main_window.py:1004-1016`
  - Perbaikan: `job = self._export_job; if job is None: return`, pakai `job.signatures/paths`.

- [x] **BUG-11 — `_on_render_finished` memakai `self.layout.n` bukan `job.layout.n`** — KODE
  - Lokasi: `app/main_window.py:1040-1041, 1063-1068`
  - Perbaikan: `n = job.layout.n` bila job ada.

- [x] **BUG-12 — `_last_pct` tidak di-reset antar export → progress mulai dari angka lama** — KODE
  - Lokasi: `app/main_window.py:980-996`, `939`
  - Perbaikan: `self._last_pct = 0.0` saat export mulai.

- [x] **BUG-13 — `snap_cuts_to_silence`: kondisi `total - c >= min_gap or total - c >= 0.02` selalu sama dengan `>= 0.02`** — TERKONFIRMASI (nilai)
  - Lokasi: `app/state.py:437-441`
  - Uji: `snap_cuts_to_silence([19.95], [(19.9, 20.0)], 20.0)` → `([19.95], 0)`; part terakhir 0.05 dtk.
  - Perbaikan: `total - c >= max(min_gap, 0.02)` atau sesuai maksud asli (`min_gap` saja).

- [x] **BUG-14 — Dialog hapus proyek menjanjikan opsi "kosongkan juga file hasilnya?" yang tidak ada** — KODE
  - Lokasi: `app/main_window.py:1222-1239`
  - Perbaikan: hapus kalimat, atau implementasikan opsi hapus file hasil.

- [x] **BUG-15 — Thumbnail yatim: `thumbs/proj_<id>.jpg` tidak ikut dihapus saat proyek dihapus** — KODE
  - Lokasi: `app/db.py:148-152`, `app/main_window.py:1239`
  - Perbaikan: hapus file thumbnail (best-effort) di `_delete_project`.

- [x] **BUG-16 — `_silence_timer` tidak di-stop saat "Potong saat suara jeda" di-uncheck** — KODE
  - Lokasi: `app/main_window.py:779-783` (aman karena `_apply_silence_now` cek `s.silence`); tetap rapikan.

- [x] **BUG-17 — Safezone "Tandai bagian tertutup TikTok" hilang setelah pindah langkah lalu kembali** — KODE
  - Lokasi: `app/main_window.py:785-787`; `show_safe` hanya diset di `_on_safe_toggled`; `_go_step`→`_refresh_all` tidak memanggil `set_safe_visible`.
  - Perbaikan: sinkronkan `set_safe_visible(state.safe and step == 4)` di `_refresh_all`.

- [x] **BUG-18 — `eventFilter` kedua menimpa yang pertama → handler Space di viewport scroll mati** — KODE
  - Lokasi: `app/main_window.py:1318-1328` dan `1383-1386`
  - Perbaikan: gabung jadi satu `eventFilter` (Space viewport + resize page_edit).

- [x] **BUG-19 — Klik mouse langsung ke angka `PartSpinBox` belum terverifikasi fokus** — KODE
  - Lokasi: `app/widgets/steps.py:140-208`
  - Perbaikan: uji manual; bila perlu tangani fokus dari klik.

---

## 🟡 RINGAN / KOSMETIK

- [x] **BUG-20 — Kode mati / tidak konsisten**
  - `app/main_window.py:1269` `ConfirmDialog.ask(...) if False else None`
  - `app/main_window.py:1299` `canvas.selected.emit("") if False else None`
  - `app/main_window.py:1103-1104` `overlay.btnCancel` tidak pernah ditampilkan (tak berguna)
  - `app/widgets/export_view.py:105-109` `_on_cancel_click` pakai `self._finished` yang tidak diinisialisasi di `__init__` (dead code — tombol cancel langsung emit `cancelClicked`)
  - `app/widgets/steps.py:216` signal `importDropped` tidak terpakai
  - `app/widgets/dropdown.py:80-81` `ensureVisible` no-op (popup tanpa scroll untuk layar pendek)

- [x] **BUG-21 — `human_duration(59.6)` → "1 menit", `human_duration(3601)` → "1 jam"** — TERKONFIRMASI
  - Lokasi: `app/state.py:564-573` (pembulatan `round`)

- [x] **BUG-22 — `safe_title` meloloskan nama perangkat terlarang Windows & karakter RTL** — TERKONFIRMASI
  - Lokasi: `app/state.py:494-503`; uji: `safe_title("CON")=="CON"`, `"NUL"`, `"aux"`.
  - Perbaikan: tambah akhiran untuk CON/PRN/AUX/NUL/COM1-9/LPT1-9; buang karakter format Unicode.

- [x] **BUG-23 — `caption_text` selalu "Part {n}" untuk Film** — KODE (`app/state.py:485-490`); interpretasi, PRD tak menyebut.

- [x] **BUG-24 — Judul dikosongkan → kembali "Judul Video" saat `_sync_state_from_ui`** — KODE (`app/main_window.py:474`)

- [x] **BUG-25 — `_apply_narrow` early-return saat status sama** — KODE (`app/main_window.py:1343-1347`); saat ini tidak ada bug nyata.

- [x] **BUG-26 — `_open_project_info` probe ulang video blocking (timeout 40 dtk), overlay tak bisa dibatalkan** — KODE (`app/main_window.py:1161-1206`)

- [x] **BUG-27 — Riwayat "Sedang diproses (x dari y part selesai)" nyangkut** — akibat BUG-03/04; cek setelah fix.

- [x] **BUG-28 — `_on_render_progress` menghitung part skip dua kali (dari `_skip_parts` dan `self.renders` ok)** — KODE (`app/main_window.py:980-996`); persen bisa 100 lebih cepat (di-clamp).

- [x] **BUG-29 — `_ensure_thumb` gagal → tidak retry sampai pemicu berikutnya** — KODE (`app/main_window.py:524-563`); minor.

- [x] **BUG-30 — `_show_export_part` pakai `self.layout` global → preview part salah bila layout berubah** — KODE; sama dengan BUG-02.

- [x] **BUG-31 — `closeEvent` saat export: `_export_active` tetap True → `_autosave` menulis status "rendering"** — KODE (`app/main_window.py:1393-1409`, `577`); ter-reset di `main.py` saat buka.

- [x] **BUG-32 — `_cancel_export` → `_go_step(5)`/`_show_page("edit")`; catatan dipasang setelah** — OK, hanya catatan.

- [x] **BUG-33 — AMF fallback `_start_part` interplay guard** — sudah diverifikasi jalan (export nyata berhasil); tidak perlu.

- [x] **BUG-34 — `render.stop()` saat status bukan running: `self._proc = None` tanpa kill** — KODE defensif (`render.py:385-392`).

- [x] **BUG-35 — `_emit_overall` `part_no` bisa menunjuk part yang sudah gagal** — KODE (`render.py:440-478`).

- [x] **BUG-36 — `tests.py` hanya 7 test; tidak ada test GUI/export** — QA.

- [x] **BUG-37 — `remaining` di `_emit_overall` setelah part gagal bisa lebih besar dari sisa nyata** — KODE.

- [x] **BUG-38 — `_set_video` reset `self.renders = {}` tapi baris DB lama tetap ada → semua part dirender ulang** — KODE (hanya pemborosan).

- [x] **BUG-39 — Batal dialog overwrite: `set_status(project_id, "draft")` menurunkan proyek "done" → "draft"** — KODE (`app/main_window.py:927`).

- [x] **BUG-40 — `_refresh_step_extras` disk check OSError → `set_space_text("")`** — OK, catatan.

- [x] **BUG-41 — `default_out_root` tidak membuat folder sampai dipakai** — OK.

- [x] **BUG-42 — QSS `QLabel#appTitle > span` tak pernah berlaku (QLabel tanpa HTML)** — KOSMETIK (`app/theme.py`).

- [x] **BUG-43 — `_apply_theme` memanggil `_fix_spin_alignment`** — OK (dipanggil setelah `_build_ui`).

- [x] **BUG-44 — `showEvent` memanggil `_refresh_all` tiap minimize/restore** — bisa menghilangkan seleksi teks di `title_edit`; minor UX.

- [x] **BUG-45 — `_ensure_manual_reset` insert hard-coded indeks 2 di step 2** — catatan maintenance (`app/widgets/steps.py:1022-1032`).

- [x] **BUG-46 — `PartStrip` mode list `rows = min(5, max(1, (n+11)//12))`** — OK (max 500 part → 5 baris, sisanya scroll).

- [x] **BUG-47 — `_nudge_selected`/drag tidak masuk undo sampai `posCommitted`** — desain, OK.

- [x] **BUG-48 — `_on_part_selected` tidak memanggil `_track`** — desain, OK.

---

---

## 🆕 Laporan pengguna (putaran 2)

Lima masalah dari tangkapan layar pengguna setelah perbaikan putaran 1.

- [x] **BUG-49 — Strip part di bawah preview kosong (part "hilang")** — TERKONFIRMASI
  - Lokasi: `app/widgets/preview.py` (`PartStrip._rebuild`)
  - Gejala: kotak daftar part (Part 1, Part 2, …) di bawah preview tidak tampil — area strip kosong.
  - Akar: `QListWidget` anak dibuat ulang (`setParent(None)` lalu `QListWidget(self)`) tetapi tidak pernah
    dipanggil `show()`, sehingga tetap tersembunyi (flag hidden eksplisit).
  - Perbaikan: `self._list.show()` / `self._grid.show()` di `_rebuild` setelah daftar dibuat.

- [x] **BUG-50 — Info "Video akan dibagi jadi N part…" hilang di langkah 2** — TERKONFIRMASI
  - Lokasi: `app/main_window.py` (`_refresh_all`), `app/widgets/steps.py` (`load` memanggil `refresh(s, None)`)
  - Gejala: setelah pindah langkah / refresh, teks info di langkah 2 (dan "Titik potong sudah di dekat jeda suara")
    tidak muncul sama sekali.
  - Akar: `load()` memanggil `refresh(s, None)` sehingga cabang `layout is not None` tidak pernah jalan saat
    `_refresh_all`.
  - Perbaikan: `_refresh_all` memanggil `self.left_col.refresh(self.state, self.layout)` setelah `load()`.

- [x] **BUG-51 — Mode "Horizontal saja": teks di preview gepeng (stretched)** — TERKONFIRMASI
  - Lokasi: `app/widgets/preview.py` (`PreviewCanvas.set_content`, `to_small`)
  - Gejala: pada mode horizontal (1920x1080), teks/logo di preview tampak tertarik horizontal/gepeng.
  - Akar: kanvas kecil preview selalu 108x192 (potret), padahal spec kanvas output 1920x1080 → rasio beda.
  - Perbaikan: untuk mode `none`, kanvas kecil memakai 192x108 (rasio sama 16:9). Uji regresi ditambahkan.

- [x] **BUG-52 — "Mulai video baru" terpotong (tombol tidak bisa dipakai)** — TERKONFIRMASI
  - Lokasi: `app/widgets/steps.py` (`_build_step5`), `app/theme.py` (`QPushButton#secBtn`)
  - Gejala: tombol "Mulai video baru" di langkah 5 terpotong ("Mulai video ban") sehingga sulit diklik.
  - Akar: dua tombol di satu baris dengan stretch 1:1 di kolom selebar 338 px; teks 151 px + padding 24 + border
    4 = 179 px > 165 px yang didapat.
  - Perbaikan: `cap_btn` stretch 0, `new_btn` stretch 1; padding `secBtn` dikurangi jadi `6px 10px`.

- [x] **BUG-53 — Membuka proyek dari Riwayat / "Lanjutkan" crash (`NameError: pid`)** — TERKONFIRMASI
  - Lokasi: `app/main_window.py` (`_open_project_info`)
  - Gejala: klik "Buka" atau "Lanjutkan" pada kartu di Riwayat → Traceback `NameError: name 'pid' is not defined`.
  - Akar: `_open_project_info(info)` tidak punya parameter `pid`, tetapi memakai `pid` di
    `if self.project_id is not None and self.project_id != pid`.
  - Perbaikan: `pid = int(info.get("id") or 0)` di awal fungsi.

- [x] **BUG-54 — Tombol "Senyap" tidak menunjukkan status aktif** — TERKONFIRMASI
  - Lokasi: `app/main_window.py` (`silent_btn` init, `_on_silent_toggled`)
  - Gejala: tombol header "Senyap" tidak terlihat beda saat aktif.
  - Perbaikan: set properti `on` (gaya `hdrBtn[on="true"]`) saat init dan saat toggle.


---

## 🆕 Laporan pengguna (putaran 3) — jendela sempit

Tangkapan layar jendela sempit (~400 px): judul, angka jumlah part, tombol "+" dan
"Hapus titik manual…" terpotong di kanan; tombol panah saling tumpuk; angka jumlah part
tidak mengubah hasil bila titik potong manual pernah dibuat.

- [x] **BUG-55 — Ganti jumlah part tidak berpengaruh bila titik potong manual ada** — TERKONFIRMASI
  - Lokasi: `app/state.py` (`split_sig`, `compute_layout`, field baru `cuts_sig`), `app/main_window.py` (`_snap_cuts`, `_reset_manual_cuts`, `_set_video`, `_on_silence_toggled`, `_on_user_change`)
  - Gejala: kotak "Mau dibagi jadi berapa part?" menunjukkan 5, tetapi info tetap
    "Ada 33 part dengan titik potong yang sudah digeser manual" — angka diubah, hasil tidak berubah.
  - Akar: titik potong manual (`state.cuts`) selalu menang atas pengaturan jumlah part.
  - Perbaikan: `cuts_sig` menyimpan pengaturan pembagi saat titik manual dibuat. Bila `by`/`count`/`dur`/`overlap`
    berubah, titik manual dibuang dan pembagian otomatis dipakai lagi. Bila "Potong saat suara jeda" aktif,
    titik potong baru langsung digeser lagi ke jeda suara terdekat. Proyek lama tanpa `cuts_sig` tetap memakai
    titik manualnya. +uji regresi.

- [x] **BUG-56 — Teks/angka terpotong di jendela sempit (400 px)** — TERKONFIRMASI
  - Lokasi: `app/widgets/steps.py` (`_ensure_manual_reset`), `app/widgets/controls.py` (`WrapButton` baru)
  - Gejala: judul "Mau dibagi jadi berapa…" dan tombol "+" terpotong; tombol
    "Hapus titik manual (kembali ke pembagian otomatis)" terpotong di kanan.
  - Akar: tombol teks panjang (min. lebar 448 px) memaksa isi kolom jadi 496 px > viewport 388 px,
    sementara scroll horizontal dimatikan → seluruh isi terpotong di kanan.
  - Perbaikan: `WrapButton` (teks boleh turun baris, `sizePolicy Ignored`) untuk tombol hapus titik manual.
    Lebar isi kembali 388 px, tanpa scroll horizontal.

- [x] **BUG-57 — Tombol panah (geser halus) saling tumpuk di jendela sempit** — TERKONFIRMASI
  - Lokasi: `app/widgets/steps.py` (baris `nudge_box`), `app/theme.py` (`QPushButton#nudgeBtn`)
  - Gejala: 4 tombol ↑ ↓ ← → di langkah 4 tampak bertumpuk (borders silang) pada lebar 400 px.
  - Akar: `secBtn` punya `min-width: 96px` → 4×120 px + spasi = 504 px di kolom 340 px.
  - Perbaikan: object name `nudgeBtn` (min-width 0) + stretch 1 → 4 tombol sama lebar (79 px) tanpa tumpuk.

- [x] **BUG-58 — Tombol header saling tumpuk di jendela sempit** — TERKONFIRMASI
  - Lokasi: `app/main_window.py` (`_apply_narrow`), `app/theme.py` (`hdrBtn[narrow="true"]`)
  - Gejala: pada lebar ~400 px tombol "Buat", "Riwayat", "Mode gelap", "Senyap" terpotong/tumpuk.
  - Akar: lebar minimum header 455 px > lebar jendela 400 px (padding + font tetap).
  - Perbaikan: properti `narrow` → padding 5 px & font 15 px, margin header 12 px, spacing 2 px
    (min. lebar header jadi 310 px). Langkah (left_col) diberi stretch 1, preview min-height 200 px.


---

## 🆕 Laporan pengguna (putaran 4) — tampilan strip part

Dari tangkapan layar: strip part di bawah preview masih kotak-kotak datar; yang diminta adalah
tampilan strip film seperti mockup `Pemotong Part.html` (`#tl`): tepi perforasi kotak-kotak di atas-bawah,
garis gunting putus-putus 3px + ikon ✂ di tiap titik potong, part terpilih putih (tulisan hitam),
bingkai tipis #555, dan bisa digeser ke samping bila part tidak muat.

- [x] **BUG-59 — Strip part belum bergaya strip film seperti mockup** — TERKONFIRMASI
  - Lokasi: `app/widgets/preview.py` (`_PartDelegate.paint`, `PartStrip.paintEvent`, `_layout_children`, `_make_list`)
  - Gejala: kotak part tampak datar (tanpa perforasi film, tanpa ikon ✂ di atas garis potong, part terpilih memakai warna aksen).
  - Akar: delegate hanya menggambar kotak + garis putus-putus; bingkai/perforasi mockup tidak pernah diimplementasikan.
  - Perbaikan: `PartStrip.paintEvent` menggambar bingkai hitam #555 + perforasi `#fff7` (8px nyala / 10px mati, y=5 & y=h-10)
    + ikon ✂ di atas tiap garis potong; item di-inset padding 17px/6px seperti `#tl`; part terpilih putih, tulisan hitam;
    garis potong hitam di atas part putih supaya tetap terlihat; scrollbar samping tipis gelap (8px) muncul bila part tidak muat
    (seperti `overflow-x:auto`), tinggi item menyesuaikan.


---

## 🆕 Laporan pengguna (putaran 5) — proyek lama & jumlah part

Tangkapan layar: kotak "Mau dibagi jadi berapa part?" = 4, tetapi info masih
"Ada 33 part dengan titik potong yang sudah digeser manual", strip tetap daftar 33 nomor.

- [x] **BUG-60 — Proyek lama (tanpa `cuts_sig`) tetap memakai 33 titik manual walau jumlah part diubah** — TERKONFIRMASI
  - Lokasi: `app/state.py` (`ProjectState.from_dict`), `app/main_window.py` (`_resume_silence_after_load`)
  - Gejala: proyek yang dibuat sebelum field `cuts_sig` ada menyimpan `count` (mis. 4) beserta 32 titik potong
    dengan `cuts_sig = ""`. Aturan "buang titik manual bila pengaturan berubah" dilewati untuk
    `cuts_sig` kosong → jumlah part yang diubah tidak pernah berefek.
  - Perbaikan: saat memuat proyek lama (ada `cuts` tapi `cuts_sig` kosong), titik manual itu dibuang sehingga
    pembagian otomatis mengikuti `count`/`by` yang tersimpan (4 → 4 part → strip film, bukan grid 33).
    (`cuts_sig` yang cocok tetap memakai titik manual.) Bila "Potong saat suara jeda" aktif dan titiknya hilang,
    `_resume_silence_after_load` langsung menghitung ulang titik ke jeda suara terdekat. +uji regresi.


---

## 🆕 Putaran 6 — performa & logika (permintaan pengguna: "tingkatkan peforma dan logika nya agar lebih cepat")

Hasil ukur sebelum → sesudah (mesin 12 logical CPU, AMD GPU + h264_amf, fixture 20 dtk 720p30):

| Bagian | Sebelum | Sesudah |
|---|---|---|
| Waktu buka aplikasi (sampai jendela tampil) | ~2,0 dtk | ~1,4 dtk |
| Ekspor 8 part (AMF) | 8,93 dtk | 4,28 dtk |
| Ekspor 8 part (libx264, tanpa AMD) | ~15 dtk (medium, serial) | 8,72 dtk (veryfast, 2 jalur) |
| Lanjutkan 2 part tersisa | seri | 2,19 dtk (paralel) |
| Pindah part (`_on_user_change`) | 10–15 ms | 5–9 ms |
| Simpan lapisan teks per part | PNG 100–153 ms | BMP ~33 ms |

- [x] **PERF-01 — Render beberapa part sekaligus (paralel)** — `app/render.py`
  - Tiap part memanggil FFmpeg sendiri (~0,35 dtk biaya mulai proses) sehingga seri terasa lambat.
  - Kini `_slots` menyimpan beberapa proses FFmpeg yang berjalan bersama: `_run_next()` mengisi sampai
    `_parallel` slot; saat satu selesai (`_proc_finished`) slot diisi part berikutnya (QTimer 10 ms).
  - Batas aman PRD tetap: sisakan 2 core → `budget = logical - 2`, `threads = budget // paralel`
    (h264_amf: 3 jalur × 3 thread = 9; libx264: 2 jalur × 5 thread = 10). Mode senyap: 1 jalur, `threads ≤ 2`
    (semua proses di-prioritaskan di bawah normal seperti sebelumnya).
  - Jeda (`toggle_pause`) dan batal (`stop`) kini berlaku untuk semua slot; part yang gagal AMF → pindah ke
    libx264 dan part itu diulang; `finished(failed)` tetap sama. Progres keseluruhan menjumlah posisi semua slot
    (`_emit_overall`, `_eta_seconds`) dan bilangan bulat throughput menghitung jumlah jalur paralel.
  - `stop()` menandai semua slot selesai + `_canceling` **sebelum** proses dimatikan: sinyal `finished` dari proses
    yang di-kill bisa datang langsung di dalam `_kill_proc` (`waitForFinished`) — dulu itu dianggap part gagal lalu
    memulai part baru di tengah pembatalan (status berakhir "done", bukan "canceled"). +uji regresi.
- [x] **PERF-02 — Uji encoder tidak lagi menahan jendela** — `app/render.py` (`setup_async`), `main.py`, `app/main_window.py`
  - `detect_encoder()` menjalankan FFmpeg (~0,3 dtk) di thread latar saat aplikasi mulai; `setup()` (dipanggil
    `MainWindow`) langsung kembali. Hasil dikirim lewat sinyal `_encoder_probe_done` → `encoderReady`.
  - Selama menunggu, encoder bawaan libx264 (jalur fallback biasa tetap jalan bila part mulai sebelum hasil tiba).
- [x] **PERF-03 — Encoder & filter lebih ringan** — `app/ffmpeg_utils.py`
  - libx264 `-preset medium` → `veryfast` (crf 20, maxrate/bufsize/profil sama); h264_amf `-quality balanced` → `speed`.
  - Gambar latar statis di-loop `-framerate 1` (bukan fps video) dan `hold = dur + 0,2` (bukan + 1,0) → filter graph
    jauh lebih ringan. Hasil ekspor tetap divalidasi (durasi, 1080×1920, audio, label part & "END").
- [ ] ~~**PERF-04 — Lapisan teks disimpan sebagai BMP, bukan PNG**~~ — **DIBATALKAN (BUG-61, salah)**
  - BMP dari Qt ditulis 24-bit (bgr24, **tanpa alpha**) → semua area transparan menjadi hitam sehingga
    gambar latar atas/bawah dan teks tertutup (hasil ekspor: video kecil di atas hitam, seperti laporan
    pengguna). Dikembalikan ke PNG. Jangan ganti lagi demi kecepatan.
- [x] **PERF-05 — Kurangi hitungan O(n) yang berulang tiap tick** — `app/main_window.py`, `app/widgets/preview.py`
  - `_on_render_progress`: total durasi & bagian selesai dihitung sekali (`_progress_base`/`_recalc_done_units`),
    dihitung ulang hanya saat ada part selesai — tidak lagi menjumlah semua segmen tiap tanda progres.
  - `_refresh_step_extras`: `shutil.disk_usage` di-cache 2 detik per folder tujuan.
  - `PreviewCanvas.paintEvent`: `overlay.item_geometry` (QFontMetricsF + boundingRect) di-cache dengan kunci isi spec.
  - `_show_export_part`: permintaan gambar contoh yang sama tidak dikirim dua kali (saat part mulai beruntun/paralel).
- [x] **PERF-06 — Font & tema: hindari pemindaian font pengganti berulang** — `app/theme.py`, `app/fonts.py`
  - QSS tidak lagi memasang `font-family` (cukup `QFont` aplikasi satu keluarga) dan `register_fonts` hanya menambah
    `seguisym.ttf`/`seguiemj.ttf` bila keluarga itu memang belum ada di sistem.
  - `QLineEdit` pertama turun dari ~600 ms menjadi <20 ms; biaya pemindaian glyph pengganti (✂ ↶ ▾ ✓) sekali jalan
    (~0,4 dtk) tetap ada karena Atkinson Hyperlegible tidak punya glyph itu.
- [x] **Uji**: 20 unittest OK (15 lama + 5 baru: setelan encoder cepat, loop latar 1 fps, batas thread paralel,
  batal tidak memulai part baru, lapisan overlay ber-alpha/.png);
  probe: ekspor 8 part AMF & libx264, senyap, jeda/lanjut, batal (tanpa `.part.mp4` tersisa), lanjutkan; hasil ekspor
  diverifikasi (durasi 2,5 dtk/part, H.264 1080×1920 + AAC, teks/label part tampil).


## 🆕 Laporan pengguna (putaran 7) — hasil ekspor gelap

Tangkapan layar: hasil `Vlog1_S05E08_Part01.mp4` hanya menampilkan video kecil di tengah, sisanya hitam;
pratinjau di aplikasi (langkah 5) normal (gambar latar + teks tampil).

- [x] **BUG-61 — Hasil ekspor gelap: gambar latar & teks hilang** — REGRESI dari PERF-04
  - Lokasi: `app/render.py` (`_start_part`, `prepare_job`) — lapisan teks disimpan `.bmp`.
  - Sebab: `QImage.save(..., "BMP")` dari Qt menulis **24-bit (bgr24) tanpa alpha** (dicek `biBitCount=0x18`);
    semua area transparan menjadi hitam sehingga menutupi gambar latar atas/bawah dan teks. Video tetap
    terlihat karena di posisinya sendiri. Ciri file hasil: `pix_fmt=yuvj420p`, ukuran sangat kecil
    (±146 KB untuk 5 dtk 1080×1920), latar hitam.
  - Perbaikan: kembali ke PNG (ber-alpha). Ditambah uji regresi `test_overlay_png_beralpha`
    (semua `job.ov_paths` harus `.png`). Render ulang proyek pengguna (mode image 2 latar, video 848×480)
    sudah benar: gambar latar, teks "PART 1", label END, durasi 5 dtk/part.
  - Catatan: `h264_amf`/`libx264`, `-framerate 1`, `-quality speed`, render paralel — semuanya diuji
    terpisah dan **bukan** penyebabnya (hasil benar dengan semua setelan itu + PNG).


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
| BUG-01 | selesai | 2026-12-28 | `b.setAutoExclusive(True)` di `_build_step3`; uji GUI: klik color/none/image → `state.mode` benar, hanya 1 tercentang. |
| BUG-02 | selesai | 2026-12-28 | guard `_export_active` di `dropEvent`; tab header dinonaktifkan via `_set_export_chrome`; handler render memakai `job.layout`/`job.state` (`_job_layout`/`_job_state`). |
| BUG-03 | selesai | 2026-12-28 | `_export_finished_no_work` kini `db.set_status('done', finished_parts, total_parts)` + `save_state`; uji: klik ke-2 tetap `done`. |
| BUG-04 | selesai | 2026-12-28 | proyek baru dibuat `draft`; batal → `delete_project` + `project_id=None`; proyek lama → status lama dipulihkan. Uji: decline → projects [] / status lama utuh. |
| BUG-05 | selesai | 2026-12-28 | tombol 'Mode senyap' di header (checkable, simpan `meta_set('silent')`, `_update_threads`); beep/alert dibungkus `if not self.silent`. |
| BUG-06 | selesai | 2026-12-28 | jalur pristine `_autosave` set `_set_saved('Simpan otomatis aktif')`; uji: label pulih setelah 900 ms. |
| BUG-07 | selesai | 2026-12-28 | `_on_ctrl_s` toast 'Tersimpan.' hanya jika `project_id is not None`, else 'Belum ada yang perlu disimpan.'. |
| BUG-08 | selesai | 2026-12-28 | saat file kembali: `fu.probe_video` ulang, pulihkan `video_meta`, reload preview, `_refresh_all`; uji: 20.0 → 0.0 → 20.0. |
| BUG-09 | selesai | 2026-12-28 | `_on_export_frame` cek `_export_active`, `_export_job`, dan batas `idx`. |
| BUG-10 | selesai | 2026-12-28 | `_on_render_part_finished` cek `job is None` + `IndexError`. |
| BUG-11 | selesai | 2026-12-28 | `_on_render_finished` pakai `job.layout.n` bila job ada. |
| BUG-12 | selesai | 2026-12-28 | `_last_pct = 0.0` diset saat export mulai; `_on_render_overall` juga dijaga monoton. |
| BUG-13 | selesai | 2026-12-28 | kondisi jadi `total - c >= max(min_gap, 0.02)`; uji regresi di tests.py. |
| BUG-14 | selesai | 2026-12-28 | teks dialog hapus diganti 'File hasil yang sudah jadi juga tidak dihapus.' |
| BUG-15 | selesai | 2026-12-28 | `_delete_project` hapus `thumbs/proj_<id>.jpg` (best-effort). |
| BUG-16 | selesai | 2026-12-28 | `_on_silence_toggled` memanggil `_silence_timer.stop()` saat uncheck. |
| BUG-17 | selesai | 2026-12-28 | `_refresh_all` sinkron `set_safe_visible(state.safe and step == 4)`; uji step4 → step1 → step4. |
| BUG-18 | selesai | 2026-12-28 | dua `eventFilter` digabung (resize page_edit + Space viewport). |
| BUG-19 | selesai | 2026-12-28 | `PartSpinBox.mousePressEvent` set fokus bila belum; uji QTest click → hasFocus True. |
| BUG-20 | selesai | 2026-12-28 | kode mati dibuang: 2 baris `if False else None`, `overlay.btnCancel` (2 baris), `_finished` diinisialisasi, `ensureVisible` dropdown diimplementasi. |
| BUG-21 | selesai | 2026-12-28 | `human_duration`: 3601 → '1 jam 1 detik', 3661 → '1 jam 1 menit'; uji regresi. |
| BUG-22 | selesai | 2026-12-28 | `safe_title`: buang kategori Cf/Cc + akhiran '_' untuk CON/PRN/AUX/NUL/COM1-9/LPT1-9; uji regresi. |
| BUG-23 | selesai | 2026-12-28 | caption Film tidak lagi memuat tag musim/episode (title_plain kosong untuk Film); uji regresi. |
| BUG-24 | selesai | 2026-12-28 | `_sync_state_from_ui` tidak lagi fallback 'Judul Video'; `output_dir` memakai `safe_title` → 'Video'. |
| BUG-25 | ok (tanpa perubahan) | 2026-12-28 | early-return saat status sama bukan bug nyata — dibiarkan. |
| BUG-26 | sebagian | 2026-12-28 | probe gangguan (ProbeError) kini pakai `video_meta` tersimpan (tidak reset durasi ke 0); probe tetap sinkron (timeout ffprobe 40 dtk). |
| BUG-27 | selesai | 2026-12-28 | teratasi oleh BUG-03/04: status 'rendering' tidak tertinggal → Riwayat tak nyangkut. |
| BUG-28 | selesai | 2026-12-28 | `_on_render_progress` tak lagi dobel hitung part skip (elif). |
| BUG-29 | selesai | 2026-12-28 | `_thumb_done` gagal → retry via QTimer (maks 3x), reset `_thumb_tries` saat sukses. |
| BUG-30 | selesai | 2026-12-28 | `_show_export_part`/`_on_export_frame`/`_on_render_progress` pakai layout job (`_job_layout`). |
| BUG-31 | selesai | 2026-12-28 | `closeEvent` set `_export_active = False` setelah `render.stop()` sebelum autosave. |
| BUG-32 | ok (tanpa perubahan) | 2026-12-28 | catatan saja — urutan sudah benar. |
| BUG-33 | ok (tanpa perubahan) | 2026-12-28 | AMF fallback sudah terverifikasi; tidak diubah. |
| BUG-34 | selesai | 2026-12-28 | `stop()` aman walau status bukan running: proses sisa tetap di-kill (`_kill_proc`), tmp dihapus (`_remove_tmp`). |
| BUG-35 | selesai | 2026-12-28 | `_emit_overall` pakai `_done_idx` + `_parts_failed` untuk `part_no`/`remaining` nyata. |
| BUG-36 | sebagian | 2026-12-28 | tests.py +5 uji regresi (BUG-13/21/22/23/24) → 12 test OK; uji GUI/export tetap manual (probe). |
| BUG-37 | selesai | 2026-12-28 | `remaining` dihitung dari part belum selesai & belum gagal; pos di-clamp ke durasi segmen; pct di-cap 99% selama berjalan. |
| BUG-38 | selesai | 2026-12-28 | `_set_video` juga `db.clear_renders(project_id)` saat ganti video (tak ada baris render yatim). |
| BUG-39 | selesai | 2026-12-28 | batal overwrite: proyek lama → `prev_status` dipulihkan (tidak turun ke draft). |
| BUG-40 | ok (tanpa perubahan) | 2026-12-28 | catatan saja. |
| BUG-41 | ok (tanpa perubahan) | 2026-12-28 | catatan saja. |
| BUG-42 | selesai | 2026-12-28 | baris QSS mati `QLabel#appTitle > span` dihapus. |
| BUG-43 | ok (tanpa perubahan) | 2026-12-28 | tidak ada bug. |
| BUG-44 | selesai | 2026-12-28 | `showEvent` hanya refresh saat pertama tampil (`_shown_once`), note sekali (`_shown_note_once`). |
| BUG-45 | selesai | 2026-12-28 | `_ensure_manual_reset` sisipkan setelah `parts_info` (bukan indeks 2 hard-code); uji idx: 2 setelah parts_info idx 1. |
| BUG-46 | ok (tanpa perubahan) | 2026-12-28 | catatan saja. |
| BUG-47 | ok (tanpa perubahan) | 2026-12-28 | desain, OK. |
| BUG-48 | ok (tanpa perubahan) | 2026-12-28 | desain, OK. |
| BUG-49 | selesai | 2026-12-28 | `PartStrip._rebuild`: `show()` untuk `_list`/`_grid` (sebelumnya tersembunyi → strip kosong). |
| BUG-50 | selesai | 2026-12-28 | `_refresh_all` panggil `left_col.refresh(state, layout)` setelah `load` → info langkah 2 tampil. |
| BUG-51 | selesai | 2026-12-28 | preview mode horizontal pakai kanvas kecil 192x108 (rasio 16:9) → teks tidak gepeng; +uji regresi. |
| BUG-52 | selesai | 2026-12-28 | step 5: `cap_btn` stretch 0, `new_btn` stretch 1; `secBtn` padding 6px 10px → "Mulai video baru" tidak terpotong. |
| BUG-53 | selesai | 2026-12-28 | `_open_project_info`: `pid = int(info.get("id") or 0)` → Buka/Lanjutkan dari Riwayat tidak crash. |
| BUG-54 | selesai | 2026-12-28 | `silent_btn` set properti `on` saat init & toggle → terlihat aktif. |
| BUG-55 | selesai | 2026-12-28 | `cuts_sig` + `split_sig`: titik manual dibuang bila jumlah/cara/lama/sambungan diubah; re-snap bila "suara jeda" aktif; +uji regresi. |
| BUG-56 | selesai | 2026-12-28 | `WrapButton` untuk "Hapus titik manual…" → isi kolom tidak lagi melebar 496 px (terpotong) di jendela sempit. |
| BUG-57 | selesai | 2026-12-28 | tombol panah pakai object name `nudgeBtn` (min-width 0) + stretch 1 → 4 tombol sama lebar, tidak tumpuk. |
| BUG-58 | selesai | 2026-12-28 | `hdrBtn[narrow="true"]` (padding 5, font 15) + margin header 12 + spacing 2 → header muat di 400 px. |
| BUG-59 | selesai | 2026-12-28 | strip film: perforasi #fff7 + bingkai #555 + ✂ di garis potong + part terpilih putih + scroll samping tipis (mockup `#tl`). |
| BUG-60 | selesai | 2026-12-28 | proyek lama tanpa `cuts_sig`: titik manual dibuang saat muat → jumlah part yang tampil dipakai; `_resume_silence_after_load` untuk "suara jeda". |
| PERF-01 | selesai | 2026-12-28 | render paralel: 3 jalur (AMF, 3 thread) / 2 jalur (libx264, 5 thread) = logical-2 core; jeda/batal/ulang semua slot. Ekspor 8 part 8,93 → 4,28 dtk. |
| PERF-02 | selesai | 2026-12-28 | `setup_async()`: uji encoder di thread latar → buka aplikasi 2,0 → 1,4 dtk. |
| PERF-03 | selesai | 2026-12-28 | libx264 veryfast, AMF quality=speed, latar statis `-framerate 1`, hold dur+0,2. |
| PERF-04 | dibatalkan (BUG-61) | 2026-12-28 | BMP 24-bit tanpa alpha → gambar latar & teks tertutup hitam; dikembalikan ke PNG. |
| PERF-05 | selesai | 2026-12-28 | cache progres/disk_usage/geometri overlay; tidak ada jumlah O(n) per tick. |
| PERF-06 | selesai | 2026-12-28 | font: QSS tanpa font-family, register seguisym/seguiemj hanya bila perlu; QLineEdit pertama 600 → <20 ms. |
| BUG-61 | selesai | 2026-12-28 | hasil ekspor gelap (regresi PERF-04): lapisan teks BMP tanpa alpha → kembali PNG; +uji `test_overlay_png_beralpha`. |
