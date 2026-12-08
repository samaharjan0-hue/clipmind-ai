"""Downloading, captions/transcripts, ffmpeg helpers and caption fonts."""
from __future__ import annotations

import base64
import glob
import json
import logging
import os
import re
import shutil
import subprocess
import time
from pathlib import Path
from typing import Callable

import httpx

from . import gemini
from .config import FONTS_DIR

log = logging.getLogger("clipmind.media")


# ------------------------------------------------------------------ ffmpeg
def ffmpeg_exe() -> str:
    env = os.getenv("FFMPEG_PATH")
    if env and Path(env).exists():
        return env
    sys_ff = shutil.which("ffmpeg")
    if sys_ff:
        return sys_ff
    import imageio_ffmpeg

    return imageio_ffmpeg.get_ffmpeg_exe()


def run_ffmpeg(
    args: list[str],
    cwd: str | None = None,
    timeout: int = 600,
    duration_s: float | None = None,
    on_progress: Callable[[float], None] | None = None,
) -> None:
    if not (on_progress and duration_s and duration_s > 0):
        cmd = [ffmpeg_exe(), "-hide_banner", "-loglevel", "error", "-y", *args]
        try:
            p = subprocess.run(
                cmd, cwd=cwd, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout
            )
        except subprocess.TimeoutExpired as e:
            raise RuntimeError(f"Video rendering timed out after {timeout}s") from e
        if p.returncode != 0:
            raise RuntimeError(f"ffmpeg failed: {p.stderr[-1500:]}")
        return

    cmd = [ffmpeg_exe(), "-hide_banner", "-loglevel", "error", "-progress", "pipe:1", "-nostats", "-y", *args]
    p = subprocess.Popen(
        cmd,
        cwd=cwd,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
        errors="replace",
        bufsize=1,
    )
    deadline = time.time() + timeout
    last_emit = 0.0
    try:
        assert p.stdout is not None
        for line in p.stdout:
            if time.time() > deadline:
                p.kill()
                raise RuntimeError(f"Video rendering timed out after {timeout}s")
            sec: float | None = None
            if line.startswith(("out_time_us=", "out_time_ms=")):
                try:
                    us = int(line.split("=", 1)[1].strip())
                    if us > 0:
                        sec = us / 1_000_000.0
                except ValueError:
                    pass
            elif line.startswith("out_time="):
                tstr = line.split("=", 1)[1].strip()
                parts = tstr.split(":")
                if len(parts) == 3:
                    try:
                        sec = int(parts[0]) * 3600 + int(parts[1]) * 60 + float(parts[2])
                    except ValueError:
                        pass
            if sec is not None and sec > 0 and time.time() - last_emit >= 1.0:
                last_emit = time.time()
                on_progress(min(sec / duration_s, 0.99))
        rem = max(1.0, deadline - time.time())
        _, err = p.communicate(timeout=rem)
    except subprocess.TimeoutExpired as e:
        p.kill()
        raise RuntimeError(f"Video rendering timed out after {timeout}s") from e
    if p.returncode != 0:
        raise RuntimeError(f"ffmpeg failed: {(err or '')[-1500:]}")


def has_filter(name: str) -> bool:
    p = subprocess.run([ffmpeg_exe(), "-hide_banner", "-filters"], capture_output=True, text=True)
    return re.search(rf"^\s*\S+\s+{name}\s", p.stdout, re.MULTILINE) is not None


# ------------------------------------------------------------------ fonts
# Free (OFL) display & multilingual Unicode fonts used for captions. Downloaded once.
FONTS = {
    "Anton": "https://github.com/google/fonts/raw/main/ofl/anton/Anton-Regular.ttf",
    "Bebas Neue": "https://github.com/google/fonts/raw/main/ofl/bebasneue/BebasNeue-Regular.ttf",
    "Luckiest Guy": "https://github.com/google/fonts/raw/main/apache/luckiestguy/LuckiestGuy-Regular.ttf",
    "Bangers": "https://github.com/google/fonts/raw/main/ofl/bangers/Bangers-Regular.ttf",
    "Archivo Black": "https://github.com/google/fonts/raw/main/ofl/archivoblack/ArchivoBlack-Regular.ttf",
    "Poppins": "https://github.com/google/fonts/raw/main/ofl/poppins/Poppins-ExtraBold.ttf",
    "Noto Sans": "https://github.com/google/fonts/raw/main/ofl/notosans/NotoSans%5Bwdth%2Cwght%5D.ttf",
    "Noto Sans Devanagari": "https://github.com/google/fonts/raw/main/ofl/notosansdevanagari/NotoSansDevanagari%5Bwdth%2Cwght%5D.ttf",
}


def ensure_fonts() -> list[str]:
    ok: list[str] = []
    for name, url in FONTS.items():
        dest = FONTS_DIR / url.rsplit("/", 1)[-1]
        if not dest.exists():
            try:
                r = httpx.get(url, follow_redirects=True, timeout=60)
                r.raise_for_status()
                dest.write_bytes(r.content)
            except Exception as e:
                log.warning("Font %s unavailable: %s", name, e)
                continue
        ok.append(name)
    return ok or ["Arial"]


def available_fonts() -> list[str]:
    have = [n for n, u in FONTS.items() if (FONTS_DIR / u.rsplit("/", 1)[-1]).exists()]
    return have or ["Arial"]


# ------------------------------------------------------------------ download
def video_url(video_id_or_url: str) -> str:
    if video_id_or_url.startswith("http"):
        return video_id_or_url
    return f"https://www.youtube.com/watch?v={video_id_or_url}"


def extract_video_id(url: str) -> str | None:
    m = re.search(r"(?:v=|youtu\.be/|shorts/|embed/|live/)([\w-]{11})", url)
    if m:
        return m.group(1)
    return url if re.fullmatch(r"[\w-]{11}", url) else None


def _yt_base_opts(cookies_text: str | None, workdir: Path, proxy: str | None = None) -> dict:
    opts: dict = {
        "noplaylist": True,
        "quiet": True,
        "noprogress": True,
        "no_warnings": True,
        "js_runtimes": {"node": {"path": None}, "deno": {"path": None}},
        "remote_components": ["ejs:github"],
    }
    resolved_proxy = (proxy or os.getenv("DOWNLOAD_PROXY", "")).strip()
    if resolved_proxy:
        opts["proxy"] = resolved_proxy
    raw_cookies = (cookies_text or "").strip()
    if not raw_cookies:
        b64 = os.getenv("YOUTUBE_COOKIES_B64", "").strip()
        if b64:
            try:
                raw_cookies = base64.b64decode(b64).decode("utf-8", errors="ignore").strip()
            except Exception:
                raw_cookies = ""
    if not raw_cookies:
        raw_cookies = os.getenv("YOUTUBE_COOKIES", "").strip()
    if raw_cookies:
        cf = workdir / "cookies.txt"
        cf.write_text(raw_cookies + "\n", encoding="utf-8")
        opts["cookiefile"] = str(cf)
    else:
        for secret_path in (Path("/etc/secrets/youtube_cookies.txt"), Path("/etc/secrets/cookies.txt")):
            if secret_path.exists():
                cf = workdir / "cookies.txt"
                cf.write_bytes(secret_path.read_bytes())
                opts["cookiefile"] = str(cf)
                break
    return opts


def download(
    url: str,
    workdir: Path,
    on_progress: Callable[[float], None] | None = None,
    cookies_text: str | None = None,
    proxy: str | None = None,
) -> tuple[Path, dict]:
    from yt_dlp import YoutubeDL

    def hook(d: dict) -> None:
        if on_progress and d.get("status") == "downloading":
            total = d.get("total_bytes") or d.get("total_bytes_estimate") or 0
            if total:
                on_progress(min(d.get("downloaded_bytes", 0) / total, 1.0))

    base = _yt_base_opts(cookies_text, workdir, proxy=proxy)
    # Try resilient YouTube clients when running from cloud datacenter IPs
    client_attempts: list[list[str] | None] = (
        [None, ["web_safari"], ["tv_embedded"], ["mweb"], ["web"]]
        if base.get("cookiefile")
        else [["android_vr"], ["tv_embedded"], ["ios"], ["mweb"], ["web_creator"], None]
    )
    info = None
    last_err: Exception | None = None
    # Always prefer crisp 720p/1080p H.264 (avc1) + M4A for sharp HD clips
    cloud = bool(os.getenv("RENDER") or os.getenv("FAST_RENDER", "").lower() in ("1", "true", "yes"))
    fmt_selector = (
        "bv*[height<=720][vcodec^=avc1]+ba[ext=m4a]/"
        "bv*[height<=1080][vcodec^=avc1]+ba[ext=m4a]/"
        "bv*[height<=1080][ext=mp4]+ba[ext=m4a]/"
        "bv*[height<=1080]+ba/bv*+ba/b/best"
        if cloud
        else (
            "bv*[height<=1080][vcodec^=avc1]+ba[ext=m4a]/"
            "bv*[height<=1080][ext=mp4]+ba[ext=m4a]/"
            "bv*[height<=1080]+ba/bv*+ba/b[height<=1080]/b/best"
        )
    )
    for clients in client_attempts:
        opts = {
            **base,
            "format": fmt_selector,
            "outtmpl": str(workdir / "source.%(ext)s"),
            "merge_output_format": "mp4",
            "ffmpeg_location": ffmpeg_exe(),
            "progress_hooks": [hook],
        }
        if clients:
            opts["extractor_args"] = {"youtube": {"player_client": clients}}
        try:
            with YoutubeDL(opts) as ydl:
                info = ydl.extract_info(url, download=True)
            break
        except Exception as e:
            last_err = e
            log.warning("yt-dlp client %s failed: %s", clients or "default", str(e)[:180])
            continue

    if info is None:
        msg = str(last_err or "Download failed")
        if "Sign in to confirm" in msg or "429" in msg:
            raise RuntimeError(
                "YouTube blocked this cloud server IP (bot check). Add YouTube cookies or a Download Proxy IP in Settings, "
                "or run ClipMind locally with start-local.bat."
            )
        raise RuntimeError(msg)

    files = sorted(glob.glob(str(workdir / "source.*")), key=os.path.getsize, reverse=True)
    files = [f for f in files if not f.endswith((".part", ".json3", ".vtt"))]
    if not files:
        raise RuntimeError("Download failed - no video file produced")
    keep = {k: info.get(k) for k in ("id", "title", "channel", "uploader", "duration", "language",
                                       "description", "tags", "heatmap", "webpage_url", "license")}
    return Path(files[0]), keep


# ------------------------------------------------------------------ transcripts
Word = dict  # {"w": str, "s": float, "e": float}


def youtube_captions(
    url: str,
    workdir: Path,
    lang: str,
    cookies_text: str | None = None,
    proxy: str | None = None,
) -> list[Word] | None:
    """Word-level timings from YouTube captions (fast, free)."""
    from yt_dlp import YoutubeDL

    base = (lang or "en").split("-")[0].lower()
    langs = ["orig", "en", ".*"] if base == "auto" else [f"{base}-orig", base, f"{base}.*"]
    opts = {
        **_yt_base_opts(cookies_text, workdir, proxy=proxy),
        "skip_download": True,
        "writesubtitles": True,
        "writeautomaticsub": True,
        "subtitleslangs": langs,
        "subtitlesformat": "json3",
        "outtmpl": str(workdir / "subs.%(ext)s"),
    }
    try:
        with YoutubeDL(opts) as ydl:
            ydl.extract_info(url, download=True)
    except Exception as e:
        log.info("captions unavailable: %s", e)
    files = sorted(glob.glob(str(workdir / "subs*.json3")), key=lambda f: ("orig" not in f, len(f)))
    for f in files:
        words = _parse_json3(Path(f))
        if len(words) > 20:
            return words
    return None


def _parse_json3(path: Path) -> list[Word]:
    data = json.loads(path.read_text(encoding="utf-8"))
    words: list[Word] = []
    for ev in data.get("events", []):
        segs = ev.get("segs")
        if not segs or "tStartMs" not in ev:
            continue
        t0 = ev["tStartMs"] / 1000
        dur = ev.get("dDurationMs", 0) / 1000
        parts = [(t0 + s.get("tOffsetMs", 0) / 1000, s.get("utf8", "")) for s in segs]
        for i, (st, txt) in enumerate(parts):
            for tok in txt.replace("\n", " ").split():
                words.append({"w": tok, "s": round(st, 2), "e": round(st + 0.4, 2), "_end": t0 + dur})
    words.sort(key=lambda w: w["s"])
    # de-duplicate rolling captions & fix end times
    clean: list[Word] = []
    for w in words:
        if clean and abs(clean[-1]["s"] - w["s"]) < 0.01 and clean[-1]["w"] == w["w"]:
            continue
        clean.append(w)
    for i, w in enumerate(clean):
        nxt = clean[i + 1]["s"] if i + 1 < len(clean) else w.pop("_end", w["s"] + 0.5)
        w.pop("_end", None)
        w["e"] = round(max(w["s"] + 0.08, min(nxt, w["s"] + 1.2)), 2)
    return [w for w in clean if w["w"] not in ("[Music]", "[Applause]")]


def gemini_transcript(user_id: str, video: Path, workdir: Path, start: float = 0, length: float | None = None) -> list[Word]:
    """Transcribe audio with Gemini (fallback when no captions exist)."""
    audio = workdir / f"audio_{int(start)}.mp3"
    args = ["-ss", str(start)] if start else []
    args += ["-i", str(video)]
    if length:
        args += ["-t", str(length)]
    run_ffmpeg([*args, "-vn", "-ac", "1", "-ar", "16000", "-b:a", "48k", str(audio)])
    f = gemini.upload_file(user_id, str(audio))
    try:
        prompt = (
            "Transcribe this audio verbatim in its original language. Split into short segments "
            "of 2-6 seconds. Times are seconds from the start of the audio. Return JSON: "
            '{"segments":[{"start":0.0,"end":3.2,"text":"..."}]}'
        )
        data, _ = gemini.generate_json(user_id, prompt, files=[f], temperature=0.1)
    finally:
        gemini.delete_file(user_id, f)
    words: list[Word] = []
    segs = data.get("segments", []) if isinstance(data, dict) else (data if isinstance(data, list) else [])
    for seg in segs:
        if not isinstance(seg, dict):
            continue
        try:
            s, e, text = float(seg["start"]) + start, float(seg["end"]) + start, str(seg["text"])
        except (KeyError, ValueError, TypeError):
            continue
        toks = text.split()
        if not toks or e <= s:
            continue
        total = sum(len(t) + 1 for t in toks)
        t = s
        for tok in toks:
            d = (e - s) * (len(tok) + 1) / total
            words.append({"w": tok, "s": round(t, 2), "e": round(t + d, 2)})
            t += d
    return words


def transcript_lines(words: list[Word], every: float = 8.0) -> str:
    """Compact '[mm:ss.s] text' lines for prompts."""
    lines, cur, t0 = [], [], None
    for w in words:
        if t0 is None:
            t0 = w["s"]
        cur.append(w["w"])
        if w["e"] - t0 >= every or w["w"].endswith((".", "?", "!")) and w["e"] - t0 > 3:
            lines.append(f"[{t0:.1f}] {' '.join(cur)}")
            cur, t0 = [], None
    if cur:
        lines.append(f"[{t0:.1f}] {' '.join(cur)}")
    return "\n".join(lines)


def thumbnail(video: Path, out: Path, at: float = 1.0) -> None:
    run_ffmpeg(["-ss", str(at), "-i", str(video), "-frames:v", "1", "-vf", "scale=540:-2", "-q:v", "4", str(out)])
