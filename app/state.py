"""Model data proyek + logika potong, nama file, caption, dan tanda tangan render.

Modul ini murni Python (tanpa Qt) supaya mudah diuji.
"""
from __future__ import annotations

import copy
import hashlib
import json
import math
import os
import re
import unicodedata
from dataclasses import dataclass, field, fields
from pathlib import Path
from typing import Any, Optional

MAX_PARTS = 500
MIN_PART_SECONDS = 5          # batas bawah "lama tiap part"
MIN_GAP = 0.3                 # jarak minimum antar titik potong manual (detik)
FALLBACK_DURATION = 180.0     # durasi contoh saat belum ada video (detik)
MAX_MANUAL_PARTS = 120        # di atas ini garis waktu tidak bisa digeser manual

KINDS = ("Serial", "Film")
TITLE_POS = ("side", "above", "below")
BY_MODES = ("n", "d")
BG_MODES = ("blur", "color", "image", "none")
FORMATS = ("short", "long", "own")

_FONT_FAMILIES = {"Segoe UI", "Impact", "Arial Black", "Comic Sans MS", "Georgia"}

_HEX_RE = re.compile(r"^#[0-9a-fA-F]{6}$")


def _clamp(v, lo, hi):
    return max(lo, min(hi, v))


def _as_int(v, default, lo=None, hi=None):
    try:
        n = int(round(float(v)))
    except (TypeError, ValueError):
        n = default
    if lo is not None:
        n = max(lo, n)
    if hi is not None:
        n = min(hi, n)
    return n


def _as_float(v, default, lo=None, hi=None):
    try:
        x = float(v)
        if not math.isfinite(x):
            raise ValueError
    except (TypeError, ValueError):
        x = default
    if lo is not None:
        x = max(lo, x)
    if hi is not None:
        x = min(hi, x)
    return x


def _as_bool(v, default=False):
    if isinstance(v, bool):
        return v
    if isinstance(v, (int, float)):
        return bool(v)
    if isinstance(v, str):
        if v.strip().lower() in ("1", "true", "yes", "ya", "on"):
            return True
        if v.strip().lower() in ("0", "false", "no", "tidak", "off", ""):
            return False
    return default


def _as_hex(v, default):
    if isinstance(v, str) and _HEX_RE.match(v.strip()):
        return v.strip().lower()
    return default


def _as_choice(v, choices, default):
    return v if v in choices else default


def _as_pos(v, default):
    try:
        x, y = float(v[0]), float(v[1])
        if not (math.isfinite(x) and math.isfinite(y)):
            raise ValueError
        return [_clamp(x, 0.0, 100.0), _clamp(y, 0.0, 100.0)]
    except (TypeError, ValueError, IndexError, KeyError):
        return [float(default[0]), float(default[1])]


def _as_str(v, default="", limit=4000):
    if v is None:
        return default
    if not isinstance(v, str):
        v = str(v)
    v = v.replace("\x00", "")
    return v[:limit]


def _as_path(v, default=""):
    return _as_str(v, default, 1000).strip()


def default_meta() -> dict:
    return {
        "duration": 0.0,
        "width": 0,
        "height": 0,
        "fps": 0.0,
        "fps_str": "",
        "rotation": 0,
        "has_audio": False,
        "codec": "",
    }


@dataclass
class ProjectState:
    # --- langkah 1: video ---
    title: str = "Judul Video"
    kind: str = "Serial"
    season: int = 1
    episode: int = 1
    title_pos: str = "side"
    # --- langkah 2: potong ---
    count: int = 3
    by: str = "n"
    dur: int = 60
    overlap: int = 0
    silence: bool = False
    cuts: Optional[list] = None          # titik potong manual (detik), tanpa 0 dan durasi total
    cuts_sig: str = ""                   # pengaturan pembagi saat titik manual dibuat
    # --- langkah 3: latar ---
    mode: str = "blur"
    color: str = "#000000"
    img_count: int = 1
    bg_image: str = ""
    bg_image2: str = ""
    # --- langkah 4: tulisan ---
    extra: str = ""
    size: int = 9
    tc: str = "#ffffff"
    font: str = "Segoe UI"
    shadow: bool = True
    show_season: bool = True
    show_episode: bool = True
    fmt: str = "short"
    word_s: str = "Musim"
    word_e: str = "Eps"
    ov_path: str = ""
    ov_size: int = 30
    safe: bool = False
    p_t1: list = field(default_factory=lambda: [50.0, 18.0])
    p_t2: list = field(default_factory=lambda: [50.0, 72.0])
    p_t3: list = field(default_factory=lambda: [50.0, 83.0])
    p_ov: list = field(default_factory=lambda: [50.0, 10.0])
    # --- navigasi / berkas ---
    step: int = 1
    part: int = 1
    selected: str = ""          # elemen yang dipilih di preview (t1/t2/t3/ov)
    video_path: str = ""
    video_meta: dict = field(default_factory=default_meta)
    out_root: str = ""

    # ------------------------------------------------------------------ serde
    def to_dict(self) -> dict:
        d = {f.name: copy.deepcopy(getattr(self, f.name)) for f in fields(self)}
        return d

    @classmethod
    def from_dict(cls, data: Any) -> "ProjectState":
        """Bangun state dari dict dengan aman (data rusak/versi lama tidak membuat crash)."""
        s = cls()
        if not isinstance(data, dict):
            return s
        d = data
        s.title = _as_str(d.get("title", s.title), s.title, 300)
        s.kind = _as_choice(d.get("kind"), KINDS, s.kind)
        s.season = _as_int(d.get("season", s.season), s.season, 1, 9999)
        s.episode = _as_int(d.get("episode", s.episode), s.episode, 1, 9999)
        s.title_pos = _as_choice(d.get("title_pos"), TITLE_POS, s.title_pos)
        s.count = _as_int(d.get("count", s.count), s.count, 1, MAX_PARTS)
        s.by = _as_choice(d.get("by"), BY_MODES, s.by)
        s.dur = _as_int(d.get("dur", s.dur), s.dur, MIN_PART_SECONDS, 36000)
        try:
            ov = int(d.get("overlap", s.overlap))
        except (TypeError, ValueError):
            ov = s.overlap
        s.overlap = ov if ov in (0, 2, 3) else 0
        s.silence = _as_bool(d.get("silence"), s.silence)
        cuts = d.get("cuts", None)
        if isinstance(cuts, (list, tuple)) and 0 < len(cuts) < MAX_PARTS:
            try:
                vals = sorted(float(c) for c in cuts if math.isfinite(float(c)))
            except (TypeError, ValueError):
                vals = []
            s.cuts = vals if len(vals) == len(cuts) and len(vals) > 0 else None
        else:
            s.cuts = None
        s.cuts_sig = _as_str(d.get("cuts_sig", ""), "", 80)
        # Proyek versi lama (sebelum ada cuts_sig) tidak menyimpan pengaturan pembagi
        # saat titik manual dibuat — bisa jadi kotak jumlah part sudah diubah tapi
        # titik lama tetap menang. Buang titiknya supaya jumlah part yang tampil dipakai.
        if s.cuts and not s.cuts_sig:
            s.cuts = None
        s.mode = _as_choice(d.get("mode"), BG_MODES, s.mode)
        s.color = _as_hex(d.get("color"), s.color)
        s.img_count = 2 if _as_int(d.get("img_count", 1), 1) == 2 else 1
        s.bg_image = _as_path(d.get("bg_image"), "")
        s.bg_image2 = _as_path(d.get("bg_image2"), "")
        s.extra = _as_str(d.get("extra", s.extra), s.extra, 500)
        s.size = _as_int(d.get("size", s.size), s.size, 4, 14)
        s.tc = _as_hex(d.get("tc"), s.tc)
        f = d.get("font", s.font)
        s.font = f if f in _FONT_FAMILIES else s.font
        s.shadow = _as_bool(d.get("shadow"), s.shadow)
        s.show_season = _as_bool(d.get("show_season"), s.show_season)
        s.show_episode = _as_bool(d.get("show_episode"), s.show_episode)
        s.fmt = _as_choice(d.get("fmt"), FORMATS, s.fmt)
        s.word_s = _as_str(d.get("word_s", s.word_s), s.word_s, 30)
        s.word_e = _as_str(d.get("word_e", s.word_e), s.word_e, 30)
        s.ov_path = _as_path(d.get("ov_path"), "")
        s.ov_size = _as_int(d.get("ov_size", s.ov_size), s.ov_size, 10, 90)
        s.safe = _as_bool(d.get("safe"), s.safe)
        s.p_t1 = _as_pos(d.get("p_t1", s.p_t1), (50.0, 18.0))
        s.p_t2 = _as_pos(d.get("p_t2", s.p_t2), (50.0, 72.0))
        s.p_t3 = _as_pos(d.get("p_t3", s.p_t3), (50.0, 83.0))
        s.p_ov = _as_pos(d.get("p_ov", s.p_ov), (50.0, 10.0))
        s.step = _as_int(d.get("step", s.step), s.step, 1, 5)
        s.part = _as_int(d.get("part", s.part), s.part, 1, MAX_PARTS)
        sel = d.get("selected", "")
        s.selected = sel if sel in ("t1", "t2", "t3", "ov") else ""
        s.video_path = _as_path(d.get("video_path"), "")
        meta = d.get("video_meta", None)
        m = default_meta()
        if isinstance(meta, dict):
            m["duration"] = _as_float(meta.get("duration", 0), 0.0, 0.0, 1e7)
            m["width"] = _as_int(meta.get("width", 0), 0, 0, 100000)
            m["height"] = _as_int(meta.get("height", 0), 0, 0, 100000)
            m["fps"] = _as_float(meta.get("fps", 0), 0.0, 0.0, 1000.0)
            m["fps_str"] = _as_str(meta.get("fps_str", ""), "", 32)
            m["rotation"] = _as_int(meta.get("rotation", 0), 0, -360, 360)
            m["has_audio"] = _as_bool(meta.get("has_audio"), False)
            m["codec"] = _as_str(meta.get("codec", ""), "", 64)
        s.video_meta = m
        s.out_root = _as_path(d.get("out_root"), "")
        return s


# --------------------------------------------------------------------- video
def has_video(state: ProjectState) -> bool:
    return bool(state.video_path) and state.video_meta.get("duration", 0) > 0


def total_duration(state: ProjectState) -> float:
    if has_video(state):
        return float(state.video_meta["duration"])
    return FALLBACK_DURATION


def video_dims(state: ProjectState) -> tuple[int, int]:
    """Ukuran tampilan video (sudah memperhitungkan rotasi)."""
    w = int(state.video_meta.get("width") or 0)
    h = int(state.video_meta.get("height") or 0)
    if w <= 0 or h <= 0:
        return 1280, 720
    return w, h


def video_fps_str(state: ProjectState) -> str:
    fs = (state.video_meta.get("fps_str") or "").strip()
    if fs and fs not in ("0/0",):
        return fs
    fps = float(state.video_meta.get("fps") or 0)
    return f"{fps:.6f}" if fps > 0 else "30"


def video_fps(state: ProjectState) -> float:
    fps = float(state.video_meta.get("fps") or 0)
    return fps if fps > 0 else 30.0


def fit_rect(vw: int, vh: int, W: int, H: int) -> tuple[int, int, int, int]:
    """Bidang video (contain, di tengah kanvas): (x, y, w, h).

    Pembulatan genap meniru filter FFmpeg `force_original_aspect_ratio=decrease:force_divisible_by=2`
    supaya posisi di preview dan hasil export sama.
    """
    if vw <= 0 or vh <= 0:
        vw, vh = 1280, 720
    scale = min(W / float(vw), H / float(vh))
    w = min(W, max(2, int(vw * scale) // 2 * 2))
    h = min(H, max(2, int(vh * scale) // 2 * 2))
    x = (W - w) // 2
    y = (H - h) // 2
    return x, y, w, h


def bg_regions(W: int, H: int, fy: int, fh: int) -> tuple[int, int, int]:
    """Daerah latar atas dan bawah untuk latar dua gambar: (tinggi_atas, y_bawah, tinggi_bawah)."""
    top_h = int(fy)
    bot_y = int(fy + fh)
    bot_h = int(H - bot_y)
    if top_h < 12 or bot_h < 12:
        # video hampir memenuhi tinggi kanvas: bagi dua di belakang video
        top_h = H // 2
        bot_y = H // 2
        bot_h = H - bot_y
    return top_h, bot_y, bot_h


# ----------------------------------------------------------------------- cut
@dataclass
class Layout:
    n: int
    cuts: list            # titik potong internal (detik), panjang n-1
    segments: list        # [(mulai, selesai)] tiap part, detik
    total: float
    manual: bool = False
    clamped: bool = False


def split_sig(state: ProjectState) -> str:
    """Penanda pengaturan pembagi: jumlah part / cara / lama / sambungan."""
    return f"{state.by}|{int(state.count)}|{int(state.dur)}|{int(state.overlap)}"


def compute_layout(state: ProjectState, meta: Optional[dict] = None) -> Layout:
    """Hitung pembagian part. `meta` bisa menimpa info video (dipakai saat memuat proyek)."""
    total = FALLBACK_DURATION
    if meta is not None:
        d = float(meta.get("duration") or 0)
        total = d if d > 0 else FALLBACK_DURATION
    else:
        total = total_duration(state)

    manual = False
    clamped = False
    # titik manual hanya berlaku untuk pengaturan pembagi yang sama; kalau jumlah part /
    # cara membagi / lama tiap part / sambungan diubah, pembagian kembali otomatis
    if state.cuts and state.cuts_sig != split_sig(state):
        state.cuts = None
        state.cuts_sig = ""
    if state.cuts:
        eps = 1e-3
        cuts = sorted(_clamp(float(c), eps, total - eps) for c in state.cuts)
        # buang titik yang terlalu rapat
        clean: list = []
        for c in cuts:
            if not clean or c - clean[-1] >= MIN_GAP:
                if total - c >= MIN_GAP:
                    clean.append(round(c, 3))
        if clean:
            cuts = clean
            manual = True
        else:
            cuts = []
    if not manual:
        if state.by == "d":
            per = max(MIN_PART_SECONDS, int(state.dur or MIN_PART_SECONDS))
            n = max(1, math.ceil(total / per - 1e-9))
            if n > MAX_PARTS:
                n = MAX_PARTS
                clamped = True
                cuts = [round(total / n * i, 3) for i in range(1, n)]
            else:
                cuts = [round(per * i, 3) for i in range(1, n) if per * i < total - 0.05]
                n = len(cuts) + 1
        else:
            n = _clamp(int(state.count or 1), 1, MAX_PARTS)
            step = total / n
            cuts = [round(step * i, 3) for i in range(1, n)]

    n = len(cuts) + 1
    bounds = [0.0] + list(cuts) + [total]
    segs = []
    ov = int(state.overlap or 0)
    for k in range(n):
        start = bounds[k] - (ov if k > 0 else 0)
        start = max(0.0, start)
        end = bounds[k + 1]
        if end - start < 0.02:
            end = min(total, start + 0.02)
        segs.append((round(start, 3), round(end, 3)))
    return Layout(n=n, cuts=list(cuts), segments=segs, total=total, manual=manual, clamped=clamped)


def move_cut(state: ProjectState, layout: Layout, idx: int, t: float) -> list:
    """Kembalikan daftar titik potong baru setelah titik ke-idx digeser ke waktu t."""
    if idx < 0 or idx >= len(layout.cuts):
        return list(layout.cuts)
    lo_bound = layout.cuts[idx - 1] if idx > 0 else 0.0
    hi_bound = layout.cuts[idx + 1] if idx + 1 < len(layout.cuts) else layout.total
    lo = lo_bound + MIN_GAP
    hi = hi_bound - MIN_GAP
    if hi < lo:
        return list(layout.cuts)
    new = list(layout.cuts)
    new[idx] = round(_clamp(float(t), lo, hi), 3)
    return new


def snap_cuts_to_silence(cuts: list, intervals: list, total: float,
                         max_jump: float = 6.0, min_gap: float = MIN_GAP) -> tuple[list, int]:
    """Geser titik potong ke jeda suara terdekat.

    intervals: [(mulai, selesai)] jeda suara dalam detik.
    Kembalikan (cuts_baru, jumlah_titik_yang_bergeser).
    """
    if not cuts or not intervals:
        return list(cuts), 0
    out: list = []
    moved = 0
    for c in cuts:
        best = None
        best_d = None
        for (a, b) in intervals:
            mid = (a + b) / 2.0
            if a - 1e-6 <= c <= b + 1e-6:
                d = 0.0
                target = c  # sudah di dalam jeda, biarkan
            else:
                d = min(abs(c - a), abs(c - b))
                target = mid
                # kalau jeda sangat panjang, titik terdekat lebih pas daripada tengahnya
                if b - a > 2.0:
                    target = c - max_jump if c > b else c + max_jump
                    target = _clamp(target, a + 0.05, b - 0.05)
            if d <= max_jump and (best_d is None or d < best_d):
                best_d = d
                best = target
        if best is None:
            out.append(c)
        else:
            if abs(best - c) > 0.01:
                moved += 1
            out.append(best)
    # jaga urutan dan jarak minimum
    clean: list = []
    for c in sorted(out):
        c = _clamp(c, 0.05, total - 0.05)
        if not clean or c - clean[-1] >= min_gap:
            # jarak ke akhir video juga harus cukup supaya part terakhir tidak terlalu pendek
            if total - c >= max(min_gap, 0.02):
                clean.append(round(c, 3))
    return clean, moved


# --------------------------------------------------------------------- teks
def se_word(state: ProjectState) -> tuple[str, str]:
    if state.fmt == "short":
        return "S", "E"
    if state.fmt == "long":
        return "Season ", "Episode "
    return state.word_s + " ", state.word_e + " "


def season_episode_tag(state: ProjectState) -> str:
    if state.kind != "Serial":
        return ""
    ws, we = se_word(state)
    parts = []
    if state.show_season:
        parts.append(f"{ws}{state.season}")
    if state.show_episode:
        parts.append(f"{we}{state.episode}")
    return " ".join(parts)


def title_lines(state: ProjectState) -> list:
    """Baris teks judul (judul + season/episode) sesuai letak judul."""
    title = state.title.strip()
    tag = season_episode_tag(state).strip()
    where = state.title_pos
    if where == "below":
        lines = [tag, title]
    else:
        lines = [title, tag]
    lines = [ln for ln in lines if ln]
    if where == "side" and len(lines) == 2:
        return [" ".join(lines)]
    return lines


def title_plain(state: ProjectState) -> str:
    return " ".join(title_lines(state))


def part_label(idx0: int, n: int) -> str:
    """Teks nomor part; idx0 mulai dari 0. Part terakhir dapat tambahan END."""
    s = f"PART {idx0 + 1}"
    if n > 1 and idx0 == n - 1:
        s += " END"
    return s


def caption_text(state: ProjectState, part_idx: int, n: int) -> str:
    """Caption siap tempel: judul, season, episode, nomor part, hashtag."""
    head = title_plain(state)
    # title_plain sudah memuat "S1 E2" untuk Serial; tinggal tambah nomor part
    core = " ".join(x for x in (head, f"Part {part_idx}") if x)
    return f"{core} #fyp #part{part_idx}"


# -------------------------------------------------------------------- berkas
_ILLEGAL = re.compile(r'[<>:"/\\|?*\x00-\x1f]')
_RESERVED_NAMES = {"CON", "PRN", "AUX", "NUL"}


def safe_title(title: str) -> str:
    t = (title or "").replace("\n", " ").replace("\t", " ")
    # buang karakter format tak terlihat (mis. RTL override) yang bisa mengacaukan nama file
    t = "".join(ch for ch in t if unicodedata.category(ch) not in ("Cf", "Cc"))
    t = _ILLEGAL.sub("", t)
    t = re.sub(r"\s+", " ", t).strip(" .")
    if len(t) > 80:
        t = t[:80].rstrip(" .")
    if not t:
        return "Video"
    # nama perangkat yang dilarang Windows: CON, PRN, AUX, NUL, COM1-9, LPT1-9
    if t.upper() in _RESERVED_NAMES or re.fullmatch(r"(COM|LPT)[1-9]", t.upper()):
        t = t + "_"
    return t


def default_out_root() -> Path:
    try:
        from PySide6.QtCore import QStandardPaths
        loc = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.MoviesLocation)
        if loc:
            return Path(loc) / "Pemotong Part"
    except Exception:
        pass
    return Path.home() / "Videos" / "Pemotong Part"


def output_root(state: ProjectState) -> Path:
    if state.out_root.strip():
        return Path(state.out_root.strip())
    return default_out_root()


def output_dir(state: ProjectState) -> Path:
    return output_root(state) / safe_title(state.title)


def part_filename(state: ProjectState, idx: int, n: int) -> str:
    """Nama file hasil untuk part ke-idx (mulai 1)."""
    t = safe_title(state.title)
    width = max(2, len(str(max(1, n))))
    pp = f"{idx:0{width}d}"
    if state.kind == "Serial":
        return f"{t}_S{int(state.season):02d}E{int(state.episode):02d}_Part{pp}.mp4"
    return f"{t}_Part{pp}.mp4"


EST_VIDEO_BPS = 6_500_000     # perkiraan bitrate video hasil (6,5 Mbps)
EST_AUDIO_BPS = 192_000       # perkiraan bitrate audio AAC


def estimate_bytes(segments: list) -> int:
    secs = sum(max(0.0, e - s) for s, e in segments)
    return int(secs * (EST_VIDEO_BPS + EST_AUDIO_BPS) / 8.0 * 1.03)


def human_size(num: float) -> str:
    num = float(num)
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if abs(num) < 1024.0 or unit == "TB":
            return f"{num:.0f} {unit}" if unit in ("B", "KB") else f"{num:.1f} {unit}".replace(".0 ", " ")
        num /= 1024.0
    return f"{num:.1f} GB"


def clock(seconds: float, hours: bool = False) -> str:
    s = max(0, int(round(float(seconds) + 1e-6)))
    h, rem = divmod(s, 3600)
    m, sec = divmod(rem, 60)
    if h or hours:
        return f"{h}:{m:02d}:{sec:02d}"
    return f"{m}:{sec:02d}"


def human_duration(seconds: float) -> str:
    """0:20, 1:05:00, atau '2 jam 5 menit' untuk perkiraan."""
    s = max(0, int(round(seconds)))
    h, rem = divmod(s, 3600)
    m, sec = divmod(rem, 60)
    if h:
        if m:
            return f"{h} jam {m} menit"
        return f"{h} jam" if sec == 0 else f"{h} jam {sec} detik"
    if m:
        return f"{m} menit {sec} detik" if sec else f"{m} menit"
    return f"{sec} detik"


# ------------------------------------------------------------------ overlay
def canvas_size(state: ProjectState) -> tuple[int, int]:
    if state.mode == "none":
        return (1920, 1080)
    return (1080, 1920)


def base_font_px(state: ProjectState) -> float:
    """Ukuran dasar teks (px) pada kanvas output 1080/1920."""
    # pada mockup: 1 satuan = 0.8cqw di vertikal (1080) atau 0.45cqw di horizontal (1920)
    return float(state.size) * 8.64


def overlay_spec(state: ProjectState, idx0: int, n: int) -> dict:
    """Spesifikasi lapisan teks + logo untuk part ke-idx0. Dipakai preview dan export."""
    w, h = canvas_size(state)
    base = base_font_px(state)
    spec = {
        "w": w,
        "h": h,
        "font": state.font,
        "color": state.tc,
        "shadow": bool(state.shadow),
        "items": [
            {"id": "t1", "kind": "text", "role": "t1", "lines": title_lines(state),
             "x": state.p_t1[0], "y": state.p_t1[1], "px": base * 0.8},
            {"id": "t2", "kind": "text", "role": "t2", "lines": [part_label(idx0, n)],
             "x": state.p_t2[0], "y": state.p_t2[1], "px": base * 1.2},
            {"id": "t3", "kind": "text", "role": "t3", "lines": [state.extra.strip()] if state.extra.strip() else [],
             "x": state.p_t3[0], "y": state.p_t3[1], "px": base * 0.8},
        ],
    }
    if state.ov_path:
        spec["items"].append({"id": "ov", "kind": "image", "path": state.ov_path,
                              "x": state.p_ov[0], "y": state.p_ov[1],
                              "width": state.ov_size / 100.0 * w})
    return spec


def _stat_sig(path: str) -> list:
    if not path:
        return []
    try:
        st = os.stat(path)
        return [path, st.st_size, int(st.st_mtime)]
    except OSError:
        return [path, -1, -1]


def render_signature(state: ProjectState, layout: Layout, idx0: int) -> str:
    """Sidik pengaturan untuk satu part. Berubah jika hasil render akan berbeda."""
    seg = layout.segments[idx0]
    spec = overlay_spec(state, idx0, layout.n)
    payload = {
        "v": 3,
        "video": _stat_sig(state.video_path),
        "seg": [round(seg[0], 3), round(seg[1], 3)],
        "mode": state.mode,
        "color": state.color,
        "img1": _stat_sig(state.bg_image) if state.mode == "image" else [],
        "img2": _stat_sig(state.bg_image2) if state.mode == "image" and state.img_count == 2 else [],
        "img_count": state.img_count if state.mode == "image" else 1,
        "overlay": spec,
        "logo": _stat_sig(state.ov_path),
    }
    blob = json.dumps(payload, sort_keys=True, ensure_ascii=False, default=str).encode("utf-8")
    return hashlib.sha1(blob).hexdigest()[:20]


def is_pristine(state: ProjectState) -> bool:
    """Apakah state masih sama dengan proyek kosong baru (belum diapa-apakan)."""
    d = ProjectState().to_dict()
    c = state.to_dict()
    for k in ("step", "part", "selected", "video_path", "video_meta", "out_root"):
        d.pop(k, None)
        c.pop(k, None)
    return d == c
