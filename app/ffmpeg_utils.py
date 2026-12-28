"""Semua urusan FFmpeg: membaca info video, menyusun perintah render, jeda suara, thumbnail."""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import threading
import time
from pathlib import Path

from . import config
from .state import (ProjectState, canvas_size, video_dims, video_fps_str, bg_regions,
                    fit_rect, has_video)


class ProbeError(Exception):
    """File tidak bisa dibaca sebagai video."""


class ToolMissingError(Exception):
    """FFmpeg / FFprobe tidak ditemukan."""


FRIENDLY_PROBE_ERROR = ("File video ini tidak bisa dibaca. Mungkin filenya rusak atau formatnya "
                        "tidak didukung. Coba pilih file video lain.")
FRIENDLY_MISSING_TOOL = "FFmpeg tidak ditemukan di folder aplikasi. Pasang ulang aplikasi."


def _no_window_kwargs() -> dict:
    if sys.platform.startswith("win"):
        return {"creationflags": 0x08000000}  # CREATE_NO_WINDOW
    return {}


def _run(cmd, timeout=None, text=True):
    return subprocess.run(cmd, capture_output=True, text=text, encoding="utf-8" if text else None,
                          errors="replace" if text else None, timeout=timeout, ** _no_window_kwargs())


# ------------------------------------------------------------------- probe
def _parse_rate(s: str) -> float:
    try:
        if "/" in s:
            a, b = s.split("/", 1)
            a, b = float(a), float(b)
            return a / b if b else 0.0
        return float(s)
    except Exception:
        return 0.0


def probe_video(path: str, ffprobe: str | None = None, timeout: int = 40) -> dict:
    """Baca info video (durasi, ukuran tampilan, fps, audio). Melempar ProbeError jika gagal."""
    path = str(path or "")
    if not path or not os.path.isfile(path):
        raise ProbeError("File videonya tidak ditemukan.")
    ffprobe = ffprobe or config.ffprobe_path()
    if not ffprobe:
        raise ProbeError(FRIENDLY_MISSING_TOOL)
    try:
        res = _run([ffprobe, "-v", "error", "-print_format", "json", "-show_format",
                    "-show_streams", path], timeout=timeout)
    except subprocess.TimeoutExpired:
        raise ProbeError("Video terlalu lama dibaca. Coba pilih file lain.")
    except OSError:
        raise ProbeError(FRIENDLY_MISSING_TOOL)
    if res.returncode != 0:
        raise ProbeError(FRIENDLY_PROBE_ERROR)
    try:
        info = json.loads(res.stdout or "{}")
    except json.JSONDecodeError:
        raise ProbeError(FRIENDLY_PROBE_ERROR)

    streams = info.get("streams") or []
    vstreams = [s for s in streams if s.get("codec_type") == "video"
                and not (s.get("disposition") or {}).get("attached_pic")]
    if not vstreams:
        raise ProbeError("File ini tidak berisi gambar video. Coba pilih file video lain.")
    v = vstreams[0]
    fmt = info.get("format") or {}

    def _f(x):
        try:
            val = float(x)
            return val if val == val and val > 0 else 0.0
        except (TypeError, ValueError):
            return 0.0

    duration = _f(fmt.get("duration")) or _f(v.get("duration"))
    if duration <= 0.05:
        raise ProbeError("Durasi video tidak terbaca. Coba pilih file video lain.")

    w = int(v.get("width") or 0)
    h = int(v.get("height") or 0)
    if w <= 0 or h <= 0:
        raise ProbeError(FRIENDLY_PROBE_ERROR)
    # rasio sampel piksel (video anamorphic)
    sar = str(v.get("sample_aspect_ratio") or "1:1")
    try:
        if ":" in sar and sar not in ("0:1", "1:1"):
            a, b = sar.split(":", 1)
            a, b = int(a), int(b)
            if a > 0 and b > 0 and a != b:
                w = int(round(w * a / b))
    except ValueError:
        pass

    rot = 0
    for sd in (v.get("side_data_list") or []):
        if isinstance(sd, dict) and "rotation" in sd:
            try:
                rot = int(round(float(sd["rotation"])))
            except (TypeError, ValueError):
                pass
    if rot == 0:
        try:
            rot = int(round(float((v.get("tags") or {}).get("rotate", 0))))
        except (TypeError, ValueError):
            rot = 0
    if abs(rot) % 180 == 90:
        w, h = h, w

    avg = str(v.get("avg_frame_rate") or "")
    rrate = str(v.get("r_frame_rate") or "")
    fps = _parse_rate(avg) or _parse_rate(rrate) or 30.0
    fps_str = avg if _parse_rate(avg) > 0 else (rrate if _parse_rate(rrate) > 0 else f"{fps:.6f}")
    if fps <= 0 or fps > 1000:
        fps, fps_str = 30.0, "30"

    return {
        "duration": round(duration, 3),
        "width": int(w),
        "height": int(h),
        "fps": round(fps, 6),
        "fps_str": fps_str,
        "rotation": rot,
        "has_audio": any(s.get("codec_type") == "audio" for s in streams),
        "codec": str(v.get("codec_name") or ""),
    }


# ---------------------------------------------------------------- encoder
AMF_ARGS = ["-c:v", "h264_amf", "-quality", "balanced", "-rc", "vbr_peak",
            "-b:v", "6M", "-maxrate", "8M", "-bufsize", "16M", "-pix_fmt", "yuv420p"]


def encoder_args(encoder: str, threads: int) -> list[str]:
    if encoder == "h264_amf":
        return list(AMF_ARGS)
    return ["-c:v", "libx264", "-preset", "medium", "-crf", "20", "-maxrate", "8M",
            "-bufsize", "16M", "-pix_fmt", "yuv420p", "-profile:v", "high",
            "-threads", str(max(1, int(threads)))]


def detect_encoder(ffmpeg: str | None = None) -> str:
    """Uji sekali apakah encoder AMD (h264_amf) bisa dipakai. Jika gagal -> libx264."""
    ffmpeg = ffmpeg or config.ffmpeg_path()
    if not ffmpeg:
        return "libx264"
    cmd = [ffmpeg, "-hide_banner", "-loglevel", "error", "-nostats",
           "-f", "lavfi", "-i", "color=c=black:s=640x360:r=25:d=0.4"] + AMF_ARGS + ["-f", "null", "-"]
    try:
        res = _run(cmd, timeout=20)
        if res.returncode == 0:
            return "h264_amf"
    except Exception:
        pass
    return "libx264"


# ------------------------------------------------------------- filtergraph
def build_render_args(ffmpeg: str, state: ProjectState, seg: tuple, idx0: int, n: int,
                      overlay_png: str, out_path: str, encoder: str, threads: int) -> list[str]:
    """Susun argumen FFmpeg lengkap untuk satu part (termasuk latar dan lapisan PNG)."""
    start, end = seg
    dur = max(0.05, float(end) - float(start))
    W, H = canvas_size(state)
    fps = video_fps_str(state)
    vw, vh = video_dims(state)
    hold = f"{dur + 1.0:.3f}"
    color_hex = "0x" + state.color.lstrip("#").lower()

    args = [ffmpeg, "-hide_banner", "-loglevel", "error", "-nostats", "-y",
            "-ss", f"{float(start):.3f}", "-t", f"{dur:.3f}", "-i", state.video_path,
            "-i", overlay_png]
    fit = (f"scale={W}:{H}:force_original_aspect_ratio=decrease:force_divisible_by=2,setsar=1")
    loop = ["-loop", "1", "-framerate", fps, "-t", hold]
    tail = "[comp][1:v]overlay=0:0,format=yuv420p[vout]"
    graph = ""

    if state.mode == "blur":
        bw, bh = 135, 240
        graph = (
            f"[0:v]split=2[bgsrc][fgsrc];"
            f"[bgsrc]scale={bw}:{bh}:force_original_aspect_ratio=increase,crop={bw}:{bh},"
            f"gblur=sigma=6,scale={W}:{H}:flags=bicubic,setsar=1[bg];"
            f"[fgsrc]{fit}[fg];"
            f"[bg][fg]overlay=(W-w)/2:(H-h)/2:shortest=1[comp];" + tail
        )
    elif state.mode == "color":
        graph = (
            f"[0:v]{fit}[fg];"
            f"color=c={color_hex}:s={W}x{H}:r={fps}:d={hold}[bg];"
            f"[bg][fg]overlay=(W-w)/2:(H-h)/2:shortest=1[comp];" + tail
        )
    elif state.mode == "image":
        if state.img_count == 2 and state.bg_image2:
            fx, fy, fw, fh = fit_rect(vw, vh, W, H)
            top_h, bot_y, bot_h = bg_regions(W, H, fy, fh)
            args += loop + ["-i", state.bg_image] + loop + ["-i", state.bg_image2]
            graph = (
                f"[2:v]scale={W}:{top_h}:force_original_aspect_ratio=increase,crop={W}:{top_h},setsar=1[top];"
                f"[3:v]scale={W}:{bot_h}:force_original_aspect_ratio=increase,crop={W}:{bot_h},setsar=1[bot];"
                f"color=c=black:s={W}x{H}:r={fps}:d={hold}[base];"
                f"[base][top]overlay=0:0[t1];[t1][bot]overlay=0:{bot_y}[b2];"
                f"[0:v]{fit}[fg];"
                f"[b2][fg]overlay=(W-w)/2:(H-h)/2:shortest=1[comp];" + tail
            )
        else:
            args += loop + ["-i", state.bg_image]
            graph = (
                f"[2:v]scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},setsar=1[bg];"
                f"[0:v]{fit}[fg];"
                f"[bg][fg]overlay=(W-w)/2:(H-h)/2:shortest=1[comp];" + tail
            )
    else:  # none: horizontal saja
        graph = (
            f"[0:v]{fit},pad={W}:{H}:(ow-iw)/2:(oh-ih)/2:black[base];"
            f"[base][1:v]overlay=0:0,format=yuv420p[vout]"
        )

    args += ["-filter_complex", graph, "-map", "[vout]", "-map", "0:a:0?"]
    args += encoder_args(encoder, threads)
    args += ["-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart",
             "-progress", "pipe:1", "-nostats", out_path]
    return args


def missing_render_inputs(state: ProjectState) -> list[str]:
    """Daftar file pendukung yang hilang untuk pengaturan saat ini (bahasa sehari-hari)."""
    missing = []
    if state.mode == "image":
        if state.bg_image and not os.path.isfile(state.bg_image):
            missing.append("gambar latar")
        elif not state.bg_image:
            missing.append("gambar latar")
        if state.img_count == 2:
            if state.bg_image2 and not os.path.isfile(state.bg_image2):
                missing.append("gambar latar bawah")
            elif not state.bg_image2:
                missing.append("gambar latar bawah")
    if state.ov_path and not os.path.isfile(state.ov_path):
        missing.append("gambar tambahan (logo)")
    return missing


# ----------------------------------------------------------- jeda suara
_SIL_START = re.compile(r"silence_start:\s*(-?[0-9.]+)")
_SIL_END = re.compile(r"silence_end:\s*(-?[0-9.]+)")


def detect_silences(ffmpeg: str, video_path: str, total: float,
                    cancel: threading.Event | None = None, noise: str = "-35dB",
                    min_d: float = 0.3) -> list[tuple[float, float]]:
    """Cari jeda suara memakai silencedetect FFmpeg. Mengembalikan [(mulai, selesai)]."""
    cmd = [ffmpeg, "-hide_banner", "-nostats", "-i", video_path, "-vn", "-af",
           f"silencedetect=noise={noise}:d={min_d}", "-f", "null", "-"]
    intervals: list[tuple[float, float]] = []
    cur = None
    try:
        proc = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
                                text=True, encoding="utf-8", errors="replace", **_no_window_kwargs())
    except OSError:
        return []
    try:
        assert proc.stderr is not None
        for line in proc.stderr:
            if cancel is not None and cancel.is_set():
                proc.terminate()
                break
            m = _SIL_START.search(line)
            if m:
                try:
                    cur = max(0.0, float(m.group(1)))
                except ValueError:
                    cur = None
                continue
            m = _SIL_END.search(line)
            if m:
                try:
                    e = min(total, float(m.group(1)))
                except ValueError:
                    e = total
                if cur is not None and e > cur:
                    intervals.append((round(cur, 3), round(e, 3)))
                cur = None
        else:
            if cur is not None and total > cur:
                intervals.append((round(cur, 3), round(float(total), 3)))
        try:
            proc.wait(timeout=5)
        except Exception:
            proc.kill()
    finally:
        try:
            if proc.poll() is None:
                proc.kill()
        except Exception:
            pass
    return intervals


# --------------------------------------------------------------- thumbnail
def make_thumbnail(ffmpeg: str, video_path: str, duration: float, out_jpg: str) -> bool:
    t = min(1.0, max(0.0, duration * 0.25))
    cmd = [ffmpeg, "-hide_banner", "-loglevel", "error", "-nostats", "-y", "-ss", f"{t:.3f}",
           "-i", video_path, "-frames:v", "1", "-vf", "scale=216:-2", "-q:v", "5", out_jpg]
    try:
        res = _run(cmd, timeout=30)
        return res.returncode == 0 and os.path.isfile(out_jpg) and os.path.getsize(out_jpg) > 0
    except Exception:
        return False


def grab_frame(ffmpeg: str, video_path: str, t: float, width: int = 480, timeout: float = 20) -> bytes:
    """Ambil satu frame pada waktu t sebagai PNG (bytes). Dipakai bila pemutar bawaan gagal."""
    cmd = [ffmpeg, "-hide_banner", "-loglevel", "error", "-nostats", "-ss", f"{max(0.0, t):.3f}",
           "-i", video_path, "-frames:v", "1", "-vf", f"scale={int(width)}:-2",
           "-f", "image2pipe", "-vcodec", "png", "-"]
    try:
        res = subprocess.run(cmd, capture_output=True, timeout=timeout, **_no_window_kwargs())
        return res.stdout if res.returncode == 0 else b""
    except Exception:
        return b""


def probe_duration(ffprobe: str, path: str) -> float:
    try:
        res = _run([ffprobe, "-v", "error", "-show_entries", "format=duration",
                    "-of", "default=nw=1:nk=1", path], timeout=20)
        return float((res.stdout or "").strip()) if res.returncode == 0 else 0.0
    except Exception:
        return 0.0


def probe_media_info(ffprobe: str, path: str) -> dict:
    """Info singkat hasil render: (codec video, codec audio, lebar, tinggi, durasi)."""
    out = {"vcodec": "", "acodec": "", "width": 0, "height": 0, "duration": 0.0}
    try:
        res = _run([ffprobe, "-v", "error", "-print_format", "json", "-show_format",
                    "-show_streams", path], timeout=30)
        if res.returncode != 0:
            return out
        info = json.loads(res.stdout or "{}")
        for s in info.get("streams") or []:
            if s.get("codec_type") == "video" and not out["vcodec"]:
                out["vcodec"] = s.get("codec_name", "")
                out["width"] = int(s.get("width") or 0)
                out["height"] = int(s.get("height") or 0)
            elif s.get("codec_type") == "audio" and not out["acodec"]:
                out["acodec"] = s.get("codec_name", "")
        try:
            out["duration"] = float((info.get("format") or {}).get("duration") or 0)
        except (TypeError, ValueError):
            pass
    except Exception:
        pass
    return out


def wait_for(predicate, timeout=0.0, interval=0.05) -> bool:
    end = time.monotonic() + timeout
    while True:
        if predicate():
            return True
        if time.monotonic() >= end:
            return False
        time.sleep(interval)
