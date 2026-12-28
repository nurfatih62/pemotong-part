# Pemotong Part

Aplikasi desktop untuk memotong satu video panjang menjadi banyak part siap upload
(TikTok/Reels/Shorts). Alur 5 langkah: Video -> Potong -> Latar -> Tulisan -> Simpan.

## Fitur

- Impor MP4/MOV/MKV, potong otomatis menurut jumlah part atau lama tiap part (sampai 500 part)
- Latar: buram dari video, warna polos, gambar (1 atau 2: atas & bawah), atau horizontal saja
- Teks: judul, Season/Episode, nomor part + "END" di part terakhir, tulisan tambahan, logo
- Posisi semua elemen dalam persen -> hasil export sama persis dengan pratinjau
- Export MP4 H.264 + AAC, 1080x1920 (vertikal) / 1920x1080 (horizontal), fps asli
- Simpan otomatis (SQLite), riwayat proyek, undo/redo, lanjut dari part yang gagal
- Proses FFmpeg terpisah, bisa dijeda/dibatalkan, prioritas di bawah normal

## Teknologi

Python, PySide6, FFmpeg, SQLite.

## Cara menjalankan

Kebutuhan: Python 3.12, `ffmpeg.exe` + `ffprobe.exe` di folder `bin/`.

```bat
pip install -r requirements.txt
jalankan.bat
```

atau langsung:

```bat
python main.py
```

## Status

Lihat `BUG_REPORT.md` untuk daftar bug & TODO perbaikan.
