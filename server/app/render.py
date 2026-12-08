"""FFmpeg rendering: fast cloud-friendly vertical reframing, colour grade,
burned-in animated subtitles, progress bar and clean/loud voice audio."""
from __future__ import annotations

import os
from pathlib import Path
from typing import Callable

from .config import FONTS_DIR
from .media import Word, run_ffmpeg
from .styles import build_ass

GRADES = {
    "none": "",
    "vivid": "eq=contrast=1.07:saturation=1.28",
    "cinematic": "eq=contrast=1.12:saturation=0.88:gamma=0.96",
    "warm": "colorbalance=rs=0.06:gs=0.01:bs=-0.06,eq=saturation=1.1",
    "cool": "colorbalance=rs=-0.05:bs=0.07,eq=contrast=1.05",
}

AUDIO_CHAIN_LOCAL = (
    "highpass=f=80,lowpass=f=14000,"
    "dynaudnorm=f=150:g=15:p=0.9:m=10,"
    "acompressor=threshold=-20dB:ratio=3:attack=5:release=80:makeup=2"
)
# Ultra-fast studio clarity chain for Render Free Tier (0.15 CPU)
AUDIO_CHAIN_CLOUD = "highpass=f=80,acompressor=threshold=-18dB:ratio=3:attack=5:release=80:makeup=3"


def _filter_path(p: Path, cwd: Path) -> str:
    try:
        rel = os.path.relpath(p, cwd)
    except ValueError:  # different drive on Windows
        rel = str(p)
    rel = rel.replace("\\", "/")
    # FFmpeg filtergraph parses escapes twice (graph level + filter option level)
    return rel.replace(":", "\\\\:").replace("'", "\\\\'")


def _cloud_mode() -> bool:
    """Render Free Tier / small cloud containers have ~0.15 vCPU & 512MB RAM."""
    return bool(os.getenv("RENDER") or os.getenv("FAST_RENDER", "").lower() in ("1", "true", "yes"))


def render_clip(
    source: Path,
    clip: dict,
    words: list[Word],
    style: dict,
    fmt: str,
    workdir: Path,
    out_path: Path,
    index: int,
    on_progress: Callable[[float], None] | None = None,
) -> None:
    short = fmt == "short"
    cloud = _cloud_mode()
    if short:
        # Sharp HD 720x1280 on Render 512MB (stays ~220MB RAM with zero-lookahead x264),
        # Full HD 1080x1920 locally on PC.
        W, H = (720, 1280) if cloud else (1080, 1920)
    else:
        W, H = (1280, 720) if cloud else (1920, 1080)
    fps = 25 if cloud else 30
    preset = "superfast" if cloud else "veryfast"
    crf = "21" if cloud else "19"
    threads = "1" if cloud else "2"
    audio_br = "160k" if cloud else "192k"

    start, dur = clip["start"], round(clip["end"] - clip["start"], 2)
    rel_words = [
        {"w": w["w"], "s": round(w["s"] - start, 2), "e": round(min(w["e"], clip["end"]) - start, 2)}
        for w in words if w["s"] >= start - 0.05 and w["s"] < clip["end"]
    ]
    ass = workdir / f"clip_{index}.ass"
    build_ass(rel_words, style, clip.get("hook", ""), clip.get("title", ""), dur, W, H, ass, fast_cloud=cloud)

    layout = style.get("layout", "blur_fill") if short else "landscape"
    div = "force_divisible_by=2"
    subs = f"ass={_filter_path(ass, workdir)}:fontsdir={_filter_path(FONTS_DIR, workdir)}"

    if cloud:
        # Single-pass HD 720p pipeline (bicubic scaling + crf 21 + zero-lookahead x264 = sharp & OOM-safe)
        bg_hex = style.get("bg", "#101018").lstrip("#")
        if layout == "center_crop":
            geom = f"scale={W}:{H}:force_original_aspect_ratio=increase:flags=bicubic,crop={W}:{H}"
        else:
            geom = (
                f"scale={W}:{H}:force_original_aspect_ratio=decrease:{div}:flags=bicubic,"
                f"pad={W}:{H}:(ow-iw)/2:(oh-ih)/2:color=0x{bg_hex}"
            )
        vf = f"{geom},setsar=1,fps={fps},{subs}"
        run_ffmpeg(
            [
                "-ss", f"{start:.2f}", "-t", f"{dur:.2f}", "-i", str(source),
                "-vf", vf,
                "-map", "0:v:0", "-map", "0:a?",
                "-af", AUDIO_CHAIN_CLOUD,
                "-c:v", "libx264", "-preset", preset, "-crf", crf, "-pix_fmt", "yuv420p",
                "-x264-params", "rc-lookahead=0:ref=1:bframes=0:threads=1",
                "-threads", threads, "-max_muxing_queue_size", "256",
                "-c:a", "aac", "-b:a", audio_br, "-ar", "48000",
                "-movflags", "+faststart", "-shortest",
                str(out_path),
            ],
            cwd=str(workdir),
            timeout=600,
            duration_s=dur,
            on_progress=on_progress,
        )
        return

    # Full-quality local desktop rendering (1080x1920@30fps + blur fill + color grade + progress bar)
    if layout == "blur_fill":
        bw, bh = max(54, W // 10), max(96, H // 10)
        base = (
            f"[0:v]split=2[a][b];"
            f"[a]scale={bw}:{bh}:force_original_aspect_ratio=increase,crop={bw}:{bh},"
            f"boxblur=2:1,scale={W}:{H}:flags=fast_bilinear,eq=brightness=-0.12[bg];"
            f"[b]scale={W}:{H}:force_original_aspect_ratio=decrease:{div}[fg];"
            f"[bg][fg]overlay=(W-w)/2:(H-h)/2[base]"
        )
    elif layout == "center_crop":
        base = f"[0:v]scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H}[base]"
    elif layout == "framed":
        bg = style.get("bg", "#111111").lstrip("#")
        pad_x = max(24, int(W * 0.055))
        base = (
            f"color=c=0x{bg}:s={W}x{H}:d={dur}[bg];"
            f"[0:v]scale={W - pad_x}:{int(H * 0.6)}:force_original_aspect_ratio=decrease:{div}[fg];"
            f"[bg][fg]overlay=(W-w)/2:(H-h)/2+16:shortest=1[base]"
        )
    else:
        base = (
            f"[0:v]scale={W}:{H}:force_original_aspect_ratio=decrease:{div},"
            f"pad={W}:{H}:(ow-iw)/2:(oh-ih)/2:color=black[base]"
        )

    grade = GRADES.get(style.get("grade", "none"), "")
    chain = ",".join(x for x in (grade, "setsar=1", f"fps={fps}", subs) if x)
    graph = f"{base};[base]{chain}"
    if style.get("progress_bar"):
        acc = style.get("accent", "#FFFFFF").lstrip("#")
        bar_h = max(6, int(H * 0.006))
        graph += (
            f"[v0];color=c=0x{acc}:s={W}x{bar_h}:d={dur}[bar];"
            f"[v0][bar]overlay=x='-w+w*t/{dur}':y=H-{bar_h}:shortest=1[v]"
        )
    else:
        graph += "[v]"

    run_ffmpeg(
        [
            "-ss", f"{start:.2f}", "-t", f"{dur:.2f}", "-i", str(source),
            "-filter_complex", graph,
            "-map", "[v]", "-map", "0:a?",
            "-af", AUDIO_CHAIN_LOCAL,
            "-c:v", "libx264", "-preset", preset, "-crf", crf, "-pix_fmt", "yuv420p",
            "-threads", threads, "-max_muxing_queue_size", "256",
            "-c:a", "aac", "-b:a", audio_br, "-ar", "48000",
            "-movflags", "+faststart", "-shortest",
            str(out_path),
        ],
        cwd=str(workdir),
        timeout=600,
        duration_s=dur,
        on_progress=on_progress,
    )
