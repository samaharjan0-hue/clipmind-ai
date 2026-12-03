"""FFmpeg rendering: vertical reframing, colour grade, burned-in animated
subtitles, progress bar and clean/loud audio."""
from __future__ import annotations

import os
from pathlib import Path

from .config import FONTS_DIR
from .media import Word, run_ffmpeg
from .styles import build_ass

GRADES = {
    "none": "",
    "vivid": "eq=contrast=1.07:saturation=1.28",
    "cinematic": "eq=contrast=1.12:saturation=0.88:gamma=0.96,vignette=PI/5",
    "warm": "colorbalance=rs=0.06:gs=0.01:bs=-0.06,eq=saturation=1.1",
    "cool": "colorbalance=rs=-0.05:bs=0.07,eq=contrast=1.05",
}

# Voice clean-up: remove rumble/hiss, reduce noise, even out levels and
# normalise to the -14 LUFS loudness that YouTube / TikTok use.
AUDIO_CHAIN = (
    "highpass=f=80,lowpass=f=15000,afftdn=nf=-25,"
    "acompressor=threshold=-20dB:ratio=3:attack=5:release=80:makeup=2,"
    "loudnorm=I=-14:TP=-1.5:LRA=11"
)


def _filter_path(p: Path, cwd: Path) -> str:
    try:
        rel = os.path.relpath(p, cwd)
    except ValueError:  # different drive on Windows
        rel = str(p)
    rel = rel.replace("\\", "/")
    # FFmpeg filtergraph parses escapes twice (graph level + filter option level)
    return rel.replace(":", "\\\\:").replace("'", "\\\\'")


def render_clip(source: Path, clip: dict, words: list[Word], style: dict, fmt: str,
                workdir: Path, out_path: Path, index: int) -> None:
    short = fmt == "short"
    W, H = (1080, 1920) if short else (1920, 1080)
    start, dur = clip["start"], round(clip["end"] - clip["start"], 2)
    rel_words = [
        {"w": w["w"], "s": round(w["s"] - start, 2), "e": round(min(w["e"], clip["end"]) - start, 2)}
        for w in words if w["s"] >= start - 0.05 and w["s"] < clip["end"]
    ]
    ass = workdir / f"clip_{index}.ass"
    build_ass(rel_words, style, clip.get("hook", ""), clip.get("title", ""), dur, W, H, ass)

    layout = style.get("layout", "blur_fill") if short else "landscape"
    div = "force_divisible_by=2"
    if layout == "blur_fill":
        base = (f"[0:v]split=2[a][b];[a]scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},"
                f"boxblur=24:2,eq=brightness=-0.12[bg];[b]scale={W}:{H}:force_original_aspect_ratio=decrease:{div}[fg];"
                f"[bg][fg]overlay=(W-w)/2:(H-h)/2[base]")
    elif layout == "center_crop":
        base = f"[0:v]scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H}[base]"
    elif layout == "framed":
        bg = style.get("bg", "#111111").lstrip("#")
        base = (f"color=c=0x{bg}:s={W}x{H}:d={dur}[bg];[0:v]scale={W - 60}:{int(H * 0.6)}:"
                f"force_original_aspect_ratio=decrease:{div}[fg];[bg][fg]overlay=(W-w)/2:(H-h)/2+30:shortest=1[base]")
    else:
        base = (f"[0:v]scale={W}:{H}:force_original_aspect_ratio=decrease:{div},"
                f"pad={W}:{H}:(ow-iw)/2:(oh-ih)/2:color=black[base]")

    grade = GRADES.get(style.get("grade", "none"), "")
    subs = f"ass={_filter_path(ass, workdir)}:fontsdir={_filter_path(FONTS_DIR, workdir)}"
    chain = ",".join(x for x in (grade, "setsar=1", "fps=30", subs) if x)
    graph = f"{base};[base]{chain}"
    if style.get("progress_bar"):
        acc = style.get("accent", "#FFFFFF").lstrip("#")
        graph += (f"[v0];color=c=0x{acc}:s={W}x12:d={dur}[bar];"
                  f"[v0][bar]overlay=x='-w+w*t/{dur}':y=H-12:shortest=1[v]")
    else:
        graph += "[v]"

    run_ffmpeg(
        [
            "-ss", f"{start:.2f}", "-t", f"{dur:.2f}", "-i", str(source),
            "-filter_complex", graph,
            "-map", "[v]", "-map", "0:a?",
            "-af", AUDIO_CHAIN,
            "-c:v", "libx264", "-preset", "veryfast", "-crf", "21", "-pix_fmt", "yuv420p",
            "-threads", "2", "-max_muxing_queue_size", "1024",
            "-c:a", "aac", "-b:a", "160k", "-ar", "48000",
            "-movflags", "+faststart", "-shortest",
            str(out_path),
        ],
        cwd=str(workdir),
    )
