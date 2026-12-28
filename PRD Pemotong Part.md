# PRD: Pemotong Part

Versi 0.6, draf, 28 Desember 2026

## Ringkasan

Aplikasi desktop untuk pemakaian pribadi yang memotong satu video panjang menjadi beberapa part, memberi latar dan teks sekali atur, lalu mengekspor semuanya sekaligus. Tampilannya dibuat sederhana untuk orang yang tidak terbiasa mengedit video.

## Masalah

Memotong video jadi beberapa part secara manual berarti mengulang pekerjaan yang sama: memotong, memasang latar, menulis nomor part, dan export satu per satu.

## Tujuan dan ukuran sukses

Target berikut adalah usulan awal dan perlu dicek setelah dipakai.

- Menyiapkan satu video (tanpa waktu render) selesai dalam 5 menit.
- Semua part diekspor dengan satu klik.
- Hasil export sama dengan preview.
- Ibu pemilik aplikasi bisa membuat satu video tanpa dibantu.

## Pengguna

Dua orang: pemilik aplikasi (kreator konten) dan ibunya, yang butuh tampilan mudah. Komputer: Windows, laptop Axioo Hype 5 AMD X6 (model ini umumnya Ryzen 5 6600H, Radeon 660M, RAM 16 GB; perlu dicek di laptopnya).

## Cerita pengguna

- Sebagai kreator, aku mau mengatur latar dan teks sekali saja, supaya semua part seragam.
- Sebagai kreator, aku mau melihat preview tiap part, supaya tidak perlu render ulang.
- Sebagai kreator, aku mau memilih tampil atau tidaknya season dan episode, supaya judul bisa ringkas.
- Sebagai pengguna baru, aku mau dipandu satu langkah demi satu langkah, supaya tidak bingung.
- Sebagai pengguna, aku mau pekerjaan tersimpan sendiri, supaya tidak hilang kalau aplikasi tertutup atau mati lampu.
- Sebagai kreator, aku mau membuka proyek lama, supaya episode berikutnya tinggal ganti video (versi berikutnya).

## Alur utama

1. Video: pilih video, isi judul, pilih Serial atau Film, lalu season, episode, dan letak judul.
2. Potong: tentukan jumlah part atau lama tiap part.
3. Latar: pilih buram, warna, gambar, atau horizontal saja.
4. Tulisan: isi teks tambahan dan atur posisinya di preview.
5. Simpan: export semua part.

## Tampilan layar

Acuan tampilan adalah [mockup Pemotong Part](https://claude.ai/artifact/TZhuARdUGSB7wX8CiVDXeZ).

| Area | Isi |
| --- | --- |
| Bar atas | Penanda simpan otomatis, Batalkan, Ulangi, Buat video, Riwayat |
| Kiri | Lima langkah dengan tombol Kembali dan Lanjut; hanya bagian ini yang bisa di-scroll |
| Kanan | Preview dan strip part bergaris gunting; selalu terlihat (di layar sempit pindah ke atas) |
| Riwayat | Pekerjaan sekarang dan video sebelumnya, tombol Buka dan Hapus |
| Progres | Bar horizontal dan persentase saat export atau membuka proyek |
| Gaya | Hitam putih, huruf besar, mode terang dan gelap |

## Kebutuhan fungsional

| Kode | Kebutuhan | Kriteria lulus |
| --- | --- | --- |
| F1 | Impor video | File MP4, MOV, dan MKV tampil di preview |
| F2 | Data video | Khusus Serial. Season dan episode bisa ditampilkan atau disembunyikan masing-masing |
| F3 | Potong otomatis | Menurut jumlah part atau lama tiap part, sampai 500 part |
| F4 | Titik potong manual | Titik bisa digeser di timeline |
| F5 | Latar buram | Diambil dari video itu sendiri |
| F6 | Latar warna | Warna bebas dipilih |
| F7 | Latar gambar | Satu gambar, atau dua gambar (atas dan bawah) |
| F8 | Horizontal saja | Output 16:9 tanpa latar |
| F9 | Teks | Judul, nomor part, dan teks tambahan bisa diseret |
| F10 | Gaya teks | Font, ukuran, dan warna bisa diubah. Bayangan bisa dinyalakan atau dimatikan |
| F11 | Nomor part | Berubah otomatis, part terakhir diberi END |
| F12 | Export | Satu file MP4 per part, ada bar progres dan persentase |
| F13 | Histori | Pekerjaan sekarang dan video sebelumnya bisa dibuka lagi dengan loading bar |
| F14 | Hapus histori | Ada konfirmasi, file video asli tidak ikut terhapus |
| F15 | Penulisan season dan episode | Singkat (S1 E1), lengkap (Season 1 Episode 1), atau kata sendiri |
| F16 | Gambar tambahan | Satu logo atau stiker, bisa diseret, diubah ukurannya, dan dihapus |
| F17 | Letak judul | Di samping, di atas, atau di bawah season dan episode |
| F18 | Simpan otomatis | Setiap perubahan tersimpan, jam simpan tampil di bar atas |
| F19 | Batalkan dan ulangi | Lewat tombol atau Ctrl+Z dan Ctrl+Y |
| F20 | Tombol pintas | Ctrl+S, Ctrl+O, Ctrl+E, Spasi, dan panah kiri atau kanan |
| F21 | Potong di jeda suara | Titik potong pindah ke jeda terdekat |
| F22 | Sambungan | Ulang 2 atau 3 detik terakhir di awal part berikutnya |
| F23 | Area aman | Tanda bagian yang tertutup tombol dan caption TikTok |
| F24 | Salin caption | Judul, season, episode, nomor part, dan hashtag |

## Penanganan kesalahan

- File rusak atau format tidak didukung: tampilkan pesan dan minta file lain.
- Video asli dipindah: minta pengguna memilih ulang filenya.
- Ruang disk kurang atau export gagal: tandai part yang gagal dan sediakan ulangi.
- Aplikasi tertutup atau listrik mati: pekerjaan terakhir dibuka lagi, dan part yang sudah jadi tidak dirender ulang.

## Spesifikasi export

Ini usulan awal.

| Item | Ketentuan |
| --- | --- |
| Format | MP4, video H.264, audio AAC |
| Frame rate | Mengikuti video asli |
| Nama file serial | Judul\_S01E01\_Part01.mp4 |
| Nama file film | Judul\_Part01.mp4 |
| Folder hasil | Satu folder per proyek |

## Kebutuhan nonfungsional

- Berjalan tanpa internet, video tidak diunggah ke mana pun.
- Aplikasi tetap bisa dipakai saat render, dan ada tombol batal.
- File video asli tidak pernah diubah.
- Jika nama file hasil sudah ada, tanya dulu sebelum menimpa.
- Mudah untuk pemula: huruf besar, satu pertanyaan per langkah, tanpa istilah teknis.
- Dropdown terbuka ke atas atau ke bawah sesuai ruang yang ada.

## Cakupan

Masuk versi 1: F1 sampai F3, F5 sampai F12, dan F15 sampai F20.

Versi berikutnya: titik potong manual (F4), histori (F13 dan F14), jeda suara, sambungan, area aman, salin caption (F21 sampai F24), dan template gaya.

Tidak dikerjakan: login, server, versi HP, dan upload otomatis ke media sosial.

## Teknis

- Python dan PySide6 untuk tampilan.
- FFmpeg untuk memotong dan merender.
- SQLite untuk simpan otomatis dan histori, hanya menyimpan pengaturan dan lokasi file.
- Output usulan: 1080x1920 untuk vertikal, 1920x1080 untuk horizontal.

## Cara render

1. Aplikasi menggambar teks dan gambar tambahan menjadi lapisan PNG transparan untuk tiap part.
2. FFmpeg menyusun latar, video, lalu lapisan tersebut.
3. Video di-encode ulang supaya titik potong tepat.
4. Part dirender satu per satu, dan part yang gagal bisa diulang.

Posisi teks dan gambar disimpan dalam persen, supaya hasil export sama dengan preview.

## Video panjang

- Video yang biasa dipotong: 30 menit, dan sebagian film 1 sampai 4 jam.
- Dengan 3 menit per part: 30 menit jadi 10 part, 4 jam jadi 80 part.
- Pakai encoder AMD (h264\_amf) jika tersedia, jika tidak libx264.
- Cek ruang disk sebelum mulai: hasil sekitar 2 sampai 4 GB per jam video (bitrate 5 sampai 8 Mbps).
- Cegah laptop masuk mode sleep saat render, dan pasang charger.
- Jika part lebih dari 20, strip part diganti daftar nomor part yang ringkas.
- Ukur lama render dengan cuplikan 5 menit di laptop ini sebelum memproses film penuh.

## Performa dan kenyamanan

| Masalah yang mungkin terjadi | Solusi logika |
| --- | --- |
| Video panjang menghabiskan RAM | Video tidak dimuat utuh. Aplikasi hanya membaca info file, lalu FFmpeg memproses secara mengalir |
| Tampilan macet saat render | FFmpeg jalan sebagai proses terpisah, tampilan hanya membaca progresnya |
| Laptop terasa berat | Render satu part bergantian, prioritas proses di bawah normal, dan sisakan 2 core |
| Part di akhir film lama mulai | Lompat langsung ke awal part (`-ss` sebelum `-i`), tanpa memproses dari awal video |
| Latar buram berat diproses | Kecilkan gambar latar, buramkan, lalu besarkan lagi |
| Preview patah-patah | Video asli diputar langsung, teks dan gambar hanya lapisan di atasnya, latar buram memakai gambar kecil |
| Daftar ratusan part lambat | Hanya baris yang terlihat yang digambar (QListView) |
| Encoder AMD gagal | Diuji sekali di awal, jika gagal otomatis pakai libx264 |
| Mati lampu di tengah render | Tulis ke file sementara dan ganti nama setelah selesai. Saat dibuka lagi, part yang lengkap dilewati |
| Data simpan otomatis rusak | Simpan 0,5 detik setelah perubahan terakhir memakai transaksi SQLite (mode WAL) |
| Batalkan dan ulangi boros memori | Simpan paling banyak 100 langkah |

### Kenyamanan

- Perkiraan sisa waktu dihitung dari kecepatan nyata setelah part pertama selesai.
- Bisa dijeda di antara part, dan dibatalkan kapan saja.
- Ada notifikasi dan suara saat semua part selesai.
- Pesan gagal memakai bahasa sehari-hari, dengan tombol Coba lagi.
- Mode senyap: memakai lebih sedikit core supaya kipas tidak berisik.

### Target performa

Usulan awal, diukur di laptop yang dipakai.

- Aplikasi terbuka dalam 5 detik.
- Tombol merespons dalam 0,1 detik, juga saat render.
- Preview video 4 jam muncul dalam 5 detik.
- Pemakaian RAM di bawah 2 GB selama render.

## Data histori

| Data | Isi |
| --- | --- |
| Proyek | Judul, jenis, season, episode, tanggal |
| Video | Lokasi file di komputer |
| Potongan | Jumlah part dan titik potong |
| Tampilan | Pengaturan latar, teks, dan gambar tambahan |
| Status | Draf, Sedang diproses, Selesai, atau Gagal |
| Draf aktif | Pekerjaan yang sedang dibuat, disimpan tiap ada perubahan |

## Risiko

- Hak cipta: potongan film atau kartun tanpa izin bisa dihapus platform. Pakai video sendiri atau yang berizin.
- Render film panjang bisa lama: tampilkan progres, sediakan tombol batal, dan bisa dilanjutkan.

## Tahapan

1. Mockup tampilan (sudah ada, export masih simulasi).
2. Impor, potong, dan export dasar.
3. Latar dan teks.
4. Titik potong manual, histori, dan template.

## Uji penerimaan versi 1

- [ ] Video 16:9 dengan latar buram menghasilkan file 1080x1920.
- [ ] Total durasi semua part sama dengan video asli (selisih maksimal 1 detik).
- [ ] Posisi teks dan gambar di hasil export sama dengan preview.
- [ ] Latar dua gambar tampil di atas dan bawah sesuai pilihan.
- [ ] Mematikan Season hanya menghilangkan season, episode tetap tampil.
- [ ] Horizontal saja menghasilkan 1920x1080 tanpa latar.
- [ ] Jika part lebih dari satu, part terakhir berlabel END.
- [ ] Letak judul “Di atas” menaruh judul di baris atas season dan episode.
- [ ] Menutup lalu membuka lagi aplikasi mengembalikan pengaturan terakhir.
- [ ] Ctrl+Z membatalkan perubahan terakhir, Ctrl+Y mengembalikannya.
- [ ] Film 4 jam selesai diproses, dan bisa dilanjutkan setelah aplikasi ditutup.

## Pertanyaan terbuka

- Berapa menit tiap part yang biasa dipakai?
- Video asli dan hasilnya disimpan di laptop atau di hard disk luar?
