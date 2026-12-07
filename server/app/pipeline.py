"""The end-to-end clipping pipeline: download -> transcript -> AI highlight
picking -> unique styled render -> Drive backup -> YouTube peak-time posting."""
from __future__ import annotations

import gc
import json
import logging
import shutil
import time
import traceback
from datetime import datetime, timedelta, timezone
from pathlib import Path

from . import db, google_api, peak
from .config import CLIPS_DIR, DELETE_SOURCES, WORK_DIR
from .highlights import find_highlights
from .media import available_fonts, download, gemini_transcript, thumbnail, video_url, youtube_captions
from .render import render_clip
from .styles import choose_style

log = logging.getLogger("clipmind.pipeline")


def _set(job_id: int, status: str, progress: int, message: str) -> None:
    db.update("jobs", job_id, status=status, progress=progress, message=message, updated_at=time.time())


class DuplicateVideoError(ValueError):
    pass


def enqueue(user_id: str, *, video_id: str | None = None, url: str | None = None,
            title: str | None = None, candidate_id: int | None = None, trigger: str = "manual") -> int:
    # Never clip the same video again for upload under this Gmail account
    if video_id and db.is_video_already_clipped(user_id, video_id):
        if candidate_id:
            db.update("candidates", candidate_id, status="clipped")
        raise DuplicateVideoError(
            "This video was already clipped under your Gmail account — skipped to prevent duplicate uploads."
        )
    # Prevent duplicate active/queued jobs for the same video
    if video_id:
        existing = db.one(
            "SELECT id FROM jobs WHERE user_id=? AND video_id=? AND status NOT IN ('done','failed') LIMIT 1",
            (user_id, video_id),
        )
        if existing:
            return existing["id"]
    if candidate_id:
        db.update("candidates", candidate_id, status="queued")
    jid = db.execute(
        "INSERT INTO jobs(user_id,candidate_id,video_id,source_url,title,trigger,status,progress,message,created_at,updated_at)"
        " VALUES(?,?,?,?,?,?,?,?,?,?,?)",
        (user_id, candidate_id, video_id, url, title, trigger, "queued", 0, "Waiting in queue", time.time(), time.time()),
    )
    db.log_activity(user_id, "job", f"Queued for clipping: {title or url or video_id}")
    return jid


def process_job(job_id: int) -> None:
    job = db.one("SELECT * FROM jobs WHERE id=?", (job_id,))
    if not job:
        return
    uid = job["user_id"]
    s = db.get_settings(uid)
    workdir = WORK_DIR / f"job_{job_id}"
    workdir.mkdir(parents=True, exist_ok=True)
    out_dir = CLIPS_DIR / uid
    out_dir.mkdir(parents=True, exist_ok=True)
    raw_src = job["source_url"] or job["video_id"] or ""
    try:
        local_upload = Path(raw_src) if raw_src.startswith("file://") else None
        if raw_src.startswith("local:"):
            local_upload = Path(raw_src[6:])
        if local_upload and local_upload.exists():
            _set(job_id, "downloading", 25, "Loaded uploaded video")
            source = local_upload
            info = {
                "id": f"upload_{job_id}",
                "title": job["title"] or local_upload.stem,
                "channel": "Uploaded Video",
                "uploader": "Uploaded Video",
                "duration": 0,
                "language": s["language"],
            }
            words = None
        else:
            url = video_url(raw_src)
            _set(job_id, "downloading", 3, "Downloading source video")
            last = [0.0]

            def prog(f: float) -> None:
                if f - last[0] > 0.05:
                    last[0] = f
                    _set(job_id, "downloading", 3 + int(f * 27), f"Downloading source video {int(f * 100)}%")

            cookies = (s.get("youtube_cookies") or "").strip() or None
            dl_proxy = (s.get("download_proxy") or "").strip() or None
            source, info = download(url, workdir, prog, cookies_text=cookies, proxy=dl_proxy)
            db.update("jobs", job_id, title=info.get("title"), video_id=info.get("id"))

            _set(job_id, "transcribing", 32, "Reading captions")
            words = youtube_captions(
                url, workdir, info.get("language") or s["language"], cookies_text=cookies, proxy=dl_proxy
            )

        if not words:
            _set(job_id, "transcribing", 36, "Transcribing audio with Gemini AI")
            words = gemini_transcript(uid, source, workdir)
        if not words:
            raise RuntimeError("Could not get a transcript for this video")

        _set(job_id, "analyzing", 48, "Gemini is finding the most viral moments")
        clips = find_highlights(uid, info, words)
        if not clips:
            raise RuntimeError("Gemini found no clip-worthy moments")

        fonts = available_fonts()
        made: list[int] = []
        for i, c in enumerate(clips, 1):
            base_pct = 50 + int(40 * (i - 1) / len(clips))
            span_pct = max(1, int(40 / len(clips)))
            _set(job_id, "rendering", base_pct, f"Rendering clip {i}/{len(clips)} (0%)")
            style, sig = choose_style(uid, c["mood"], fonts, s["format"])
            name = f"clip_{job_id}_{i}_{int(time.time())}"
            out = out_dir / f"{name}.mp4"
            gc.collect()

            def on_render_pct(f: float, _i=i, _b=base_pct, _s=span_pct) -> None:
                _set(
                    job_id,
                    "rendering",
                    min(90, _b + int(f * _s)),
                    f"Rendering clip {_i}/{len(clips)} ({int(f * 100)}%)",
                )

            render_clip(source, c, words, style, s["format"], workdir, out, i, on_progress=on_render_pct)
            thumb = out_dir / f"{name}.jpg"
            try:
                thumbnail(out, thumb, at=min(1.5, (c["end"] - c["start"]) / 2))
            except Exception:
                thumb = None
            cid = db.execute(
                "INSERT INTO clips(user_id,job_id,video_id,source_title,source_channel,start,end,title,description,"
                "hashtags,hook,mood,viral_score,why,style,style_sig,file_path,thumb_path,status,created_at)"
                " VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (uid, job_id, info.get("id"), info.get("title"), info.get("channel") or info.get("uploader"),
                 c["start"], c["end"], c["title"], c["description"], json.dumps(c["hashtags"]), c["hook"],
                 c["mood"], c["viral_score"], c["why"], json.dumps(style), sig, str(out),
                 str(thumb) if thumb else None, "ready", time.time()),
            )
            made.append(cid)

        _set(job_id, "publishing", 92, "Saving & scheduling clips")
        user = db.one("SELECT channel_id FROM users WHERE id=?", (uid,))
        channel_id = (user or {}).get("channel_id")
        if s.get("auto_upload") and not channel_id:
            try:
                ch = google_api.refresh_channel(uid)
                channel_id = (ch or {}).get("id")
            except Exception as e:
                log.warning("Channel refresh before auto-upload failed: %s", e)
            if not channel_id:
                db.log_activity(
                    uid,
                    "error",
                    "Auto-upload skipped: no YouTube channel linked to your Google account. Click 'Refresh Channel' in Settings.",
                )
        quota_hit = False
        for cid in made:
            if s.get("drive_backup"):
                try:
                    backup_to_drive(cid)
                except Exception as e:
                    log.warning("Drive backup failed: %s", e)
            if s.get("auto_upload") and channel_id and not quota_hit:
                try:
                    publish_clip(cid, "peak")
                except Exception as e:
                    err_str = str(e)
                    low = err_str.lower()
                    if (
                        "quotaexceeded" in low
                        or "uploadlimitexceeded" in low
                        or "exceeded the number of videos" in low
                        or ("quota" in low and ("exceeded" in low or "limit" in low))
                    ):
                        quota_hit = True
                        db.log_activity(
                            uid,
                            "quota_exceeded",
                            "YouTube 24h upload limit reached — clips stay Ready and will auto-retry automatically when YouTube's rolling 24h window resets (enable Advanced Features in YouTube Studio to raise YouTube's daily cap).",
                        )
                    else:
                        db.update("clips", cid, error=err_str[:500])
                        db.log_activity(uid, "error", f"Auto-upload failed for clip #{cid}: {err_str[:220]}")
        if job["candidate_id"]:
            db.update("candidates", job["candidate_id"], status="clipped")
        vid = info.get("id") or job.get("video_id")
        cand_thumb = None
        cand_channel = None
        if job.get("candidate_id"):
            cand = db.one("SELECT thumbnail, channel_title FROM candidates WHERE id=?", (job["candidate_id"],))
            if cand:
                cand_thumb = cand.get("thumbnail")
                cand_channel = cand.get("channel_title")
        db.mark_video_clipped(
            uid,
            vid,
            title=info.get("title") or job.get("title"),
            channel_title=info.get("channel") or info.get("uploader") or cand_channel,
            thumbnail=info.get("thumbnail") or cand_thumb,
            clip_count=len(made),
        )
        try:
            google_api.sync_state_to_drive(uid)
        except Exception as e:
            log.warning("Drive state sync failed: %s", e)
        _set(job_id, "done", 100, f"Created {len(made)} clips")
        db.log_activity(uid, "clips", f"Created {len(made)} clips from \"{info.get('title')}\"")
    except Exception as e:
        log.error("job %s failed: %s\n%s", job_id, e, traceback.format_exc())
        db.update("jobs", job_id, status="failed", error=str(e)[:1500], message="Failed", updated_at=time.time())
        if job["candidate_id"]:
            db.update("candidates", job["candidate_id"], status="failed")
        db.log_activity(uid, "error", f"Clipping failed: {str(e)[:200]}")
    finally:
        if DELETE_SOURCES:
            shutil.rmtree(workdir, ignore_errors=True)
            if raw_src.startswith("local:"):
                Path(raw_src[6:]).unlink(missing_ok=True)


def build_description(clip: dict, settings: dict) -> str:
    tags = db.loads(clip["hashtags"], [])
    parts = [clip.get("description") or "", "", " ".join(tags)]
    if settings.get("credit_original") and clip.get("video_id"):
        parts += ["", f"Credit: \"{clip.get('source_title')}\" by {clip.get('source_channel')}",
                  f"https://www.youtube.com/watch?v={clip['video_id']}"]
    return "\n".join(parts).strip()


def ensure_local_clip(clip: dict) -> Path:
    """Return local MP4 path, restoring from user's Google Drive if needed."""
    p = Path(clip["file_path"]) if clip.get("file_path") else None
    if p and p.exists():
        return p
    if clip.get("drive_file_id"):
        target = p or (CLIPS_DIR / clip["user_id"] / f"clip_{clip['id']}.mp4")
        google_api.drive_download(clip["user_id"], clip["drive_file_id"], target)
        db.update("clips", clip["id"], file_path=str(target))
        return target
    raise FileNotFoundError("Clip video file is no longer on local disk and not backed up to Drive.")


def publish_clip(clip_id: int, when: str = "peak") -> dict:
    """when = 'peak' (AI picks peak time), 'now', or an ISO datetime."""
    clip = db.one("SELECT * FROM clips WHERE id=?", (clip_id,))
    if not clip:
        raise ValueError("Clip not found")
    if clip["youtube_id"]:
        raise ValueError("Clip already uploaded")
    uid = clip["user_id"]
    s = db.get_settings(uid)
    local_mp4 = ensure_local_clip(clip)
    publish_at: str | None
    now_utc = datetime.now(timezone.utc)
    if when == "now":
        publish_at = None
    elif when == "peak":
        slot_utc = peak.next_slot(uid).astimezone(timezone.utc)
        min_future = now_utc + timedelta(minutes=5)
        if slot_utc < min_future:
            slot_utc = min_future
        publish_at = slot_utc.strftime("%Y-%m-%dT%H:%M:%S.000Z")
    else:
        dt = datetime.fromisoformat(when.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        dt_utc = dt.astimezone(timezone.utc)
        if dt_utc <= now_utc + timedelta(minutes=2):
            raise ValueError("Scheduled publish time must be at least a few minutes in the future.")
        publish_at = dt_utc.strftime("%Y-%m-%dT%H:%M:%S.000Z")
    tags = db.loads(clip["hashtags"], [])
    if not isinstance(tags, list):
        tags = []
    yt_id = google_api.upload_video(
        uid, str(local_mp4), clip["title"], build_description(clip, s), tags,
        publish_at, made_for_kids=bool(s.get("made_for_kids")),
    )
    now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z")
    db.update("clips", clip_id, youtube_id=yt_id, status="scheduled" if publish_at else "published",
              publish_at=publish_at or now_iso, error=None)
    if clip.get("video_id"):
        db.mark_video_clipped(
            uid,
            clip["video_id"],
            title=clip.get("source_title") or clip.get("title"),
            channel_title=clip.get("source_channel"),
            youtube_id=yt_id,
        )
    try:
        google_api.sync_state_to_drive(uid)
    except Exception as e:
        log.warning("Drive state sync after upload failed: %s", e)
    db.log_activity(uid, "upload", f"Uploaded \"{clip['title']}\" - "
                    + (f"goes live {publish_at}" if publish_at else "live now"))
    return {"youtube_id": yt_id, "publish_at": publish_at}


def backup_to_drive(clip_id: int) -> str:
    clip = db.one("SELECT * FROM clips WHERE id=?", (clip_id,))
    safe = "".join(ch for ch in clip["title"] if ch.isalnum() or ch in " -_")[:60]
    fid = google_api.drive_upload(clip["user_id"], clip["file_path"], f"{safe}.mp4")
    db.update("clips", clip_id, drive_file_id=fid)
    return fid
