"""Autopilot: background worker + scheduled jobs (discovery, auto clipping,
daily learning, stats refresh, auto posting)."""
from __future__ import annotations

import logging
import threading
import time
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from apscheduler.schedulers.background import BackgroundScheduler

from . import db, discovery, google_api, learning, peak, pipeline

log = logging.getLogger("clipmind.scheduler")
_wake = threading.Event()
_busy: set[str] = set()
_sched: BackgroundScheduler | None = None


def wake_worker() -> None:
    _wake.set()


def _worker() -> None:
    while True:
        job = db.one("SELECT id FROM jobs WHERE status='queued' ORDER BY id LIMIT 1")
        if job:
            pipeline.process_job(job["id"])
            continue
        _wake.wait(5)
        _wake.clear()


def _guard(key: str, fn, *args):
    """Run fn once at a time per key (avoids overlapping heavy tasks)."""
    if key in _busy:
        return None
    _busy.add(key)
    try:
        return fn(*args)
    finally:
        _busy.discard(key)


def _is_quota_error(msg: str) -> bool:
    low = msg.lower()
    return (
        "quotaexceeded" in low
        or "uploadlimitexceeded" in low
        or "exceeded the number of videos" in low
        or ("quota" in low and ("exceeded" in low or "limit" in low))
    )


def auto_pick_if_needed(user_id: str) -> None:
    s = db.get_settings(user_id)
    if s.get("mode") != "auto":
        return
    now = time.time()
    day_start = now - 24 * 3600
    done_today = db.one(
        "SELECT COUNT(*) n FROM jobs WHERE user_id=? AND trigger='auto' AND status='done' AND created_at>?",
        (user_id, day_start),
    )["n"]
    recent_fails = db.one(
        "SELECT COUNT(*) n FROM jobs WHERE user_id=? AND trigger='auto' AND status='failed' AND created_at>?",
        (user_id, now - 3600),
    )["n"]
    pending = db.one(
        "SELECT COUNT(*) n FROM jobs WHERE user_id=? AND status NOT IN ('done','failed')",
        (user_id,),
    )["n"]
    daily_videos = max(1, min(12, int(s.get("daily_videos", 3))))
    if done_today < daily_videos and pending == 0 and recent_fails < 3:
        for c in db.query(
            "SELECT * FROM candidates WHERE user_id=? AND status='new' AND score>=35 ORDER BY score DESC LIMIT 10",
            (user_id,),
        ):
            if db.is_video_already_clipped(user_id, c["video_id"]):
                db.update("candidates", c["id"], status="clipped")
                continue
            try:
                pipeline.enqueue(user_id, video_id=c["video_id"], title=c["title"], candidate_id=c["id"], trigger="auto")
                wake_worker()
                break
            except pipeline.DuplicateVideoError:
                continue


def run_discovery(user_id: str) -> dict | None:
    res = _guard(f"disc:{user_id}", discovery.discover, user_id)
    if res and res.get("added", 0) > 0:
        auto_pick_if_needed(user_id)
    return res


def run_learning(user_id: str) -> dict | None:
    return _guard(f"learn:{user_id}", learning.run_learning, user_id)


def _auto_publish_ready_impl(user_id: str, force: bool) -> dict:
    s = db.get_settings(user_id)
    if not force and not s.get("auto_upload"):
        return {"published": 0, "failed": 0, "skipped": "auto_upload_off"}

    now = time.time()
    user = db.one("SELECT channel_id FROM users WHERE id=?", (user_id,))
    channel_id = (user or {}).get("channel_id")
    if not channel_id:
        try:
            ch = google_api.refresh_channel(user_id)
            channel_id = (ch or {}).get("id")
        except Exception as e:
            log.warning("refresh_channel before auto-publish failed for %s: %s", user_id, e)
        if not channel_id:
            if force or now - _last(user_id, "no_channel") > 6 * 3600:
                db.log_activity(
                    user_id,
                    "no_channel",
                    "Cannot auto-post clips: no YouTube channel is linked to this Google account yet.",
                )
            return {"published": 0, "failed": 0, "skipped": "no_channel"}

    if not force and now - _last(user_id, "quota_exceeded") < 2 * 3600:
        return {"published": 0, "failed": 0, "skipped": "quota_cooldown"}

    raw_limit = int(s.get("daily_upload_limit", 0) or 0)
    if raw_limit <= 0:
        # 0 = Unlimited: no artificial ClipMind cap; process up to 10 clips per pass and
        # let YouTube's own rolling 24h channel limit / API quota govern cleanly.
        remaining = 10
    else:
        daily_limit = max(1, min(100, raw_limit))
        day_start = now - 24 * 3600
        act_uploads = db.one(
            "SELECT COUNT(*) n FROM activity WHERE user_id=? AND kind='upload' AND created_at>?",
            (user_id, day_start),
        )["n"]
        clip_uploads = db.one(
            "SELECT COUNT(*) n FROM clips WHERE user_id=? AND youtube_id IS NOT NULL AND created_at>?",
            (user_id, day_start),
        )["n"]
        remaining = max(0, daily_limit - max(act_uploads, clip_uploads))
        if remaining <= 0:
            return {"published": 0, "failed": 0, "skipped": "daily_limit_reached"}

    if force:
        clips = db.query(
            "SELECT id FROM clips WHERE user_id=? AND status='ready' AND youtube_id IS NULL "
            "ORDER BY viral_score DESC LIMIT ?",
            (user_id, remaining),
        )
    else:
        clips = db.query(
            "SELECT id FROM clips WHERE user_id=? AND status='ready' AND youtube_id IS NULL "
            "AND error IS NULL ORDER BY viral_score DESC LIMIT ?",
            (user_id, remaining),
        )

    published = 0
    failed = 0
    quota_hit = False
    for c in clips:
        if force:
            db.update("clips", c["id"], error=None)
        try:
            pipeline.publish_clip(c["id"], "peak")
            published += 1
        except Exception as e:
            err_str = str(e)
            if _is_quota_error(err_str):
                low_err = err_str.lower()
                if "exceeded the number of videos" in low_err or "uploadlimitexceeded" in low_err:
                    q_msg = (
                        "YouTube channel daily upload cap reached (uploadLimitExceeded). "
                        "Clips stay ready and will auto-retry after a 2h cooldown once YouTube's rolling 24h window resets. "
                        "Tip: enable Advanced Features in YouTube Studio -> Settings -> Channel -> Feature eligibility "
                        "to raise YouTube's daily upload limit."
                    )
                else:
                    q_msg = (
                        "YouTube API daily upload quota reached (quotaExceeded). "
                        "Clips stay ready and will auto-retry after a 2h cooldown once quota resets. "
                        "Tip: enable Advanced Features in YouTube Studio -> Settings -> Channel -> Feature eligibility "
                        "for higher channel upload limits."
                    )
                db.log_activity(user_id, "quota_exceeded", q_msg)
                quota_hit = True
                break
            failed += 1
            db.update("clips", c["id"], error=err_str[:500])
            log.warning("Auto-publish clip %s failed: %s", c["id"], err_str[:200])
    return {"published": published, "failed": failed, "quota_exceeded": quota_hit}


def auto_publish_ready(user_id: str, force: bool = False) -> dict:
    """Publish/schedule ready clips at peak time while respecting daily quota."""
    res = _guard(f"pub:{user_id}", _auto_publish_ready_impl, user_id, force)
    if res is None:
        return {"published": 0, "failed": 0, "skipped": "busy"}
    return res


def _last(user_id: str, kind: str) -> float:
    r = db.one("SELECT MAX(created_at) t FROM activity WHERE user_id=? AND kind=?", (user_id, kind))
    return (r or {}).get("t") or 0


def autopilot_tick() -> None:
    for u in db.query("SELECT id, channel_id FROM users WHERE refresh_token IS NOT NULL"):
        uid = u["id"]
        try:
            _tick_user(uid, u["channel_id"])
        except Exception as e:
            log.warning("autopilot for %s failed: %s", uid, e)


def _tick_user(uid: str, channel_id: str | None) -> None:
    s = db.get_settings(uid)
    now = time.time()
    # 1) daily self-learning at the chosen local hour
    try:
        local = datetime.now(ZoneInfo(s.get("timezone") or "UTC"))
    except Exception:
        local = datetime.now(timezone.utc)
    last_mem = db.one("SELECT MAX(created_at) t FROM memory WHERE user_id=?", (uid,))
    last_t = (last_mem or {}).get("t") or 0
    due = (now - last_t > 20 * 3600 and local.hour >= int(s.get("learning_hour", 5))) or not last_t
    if due and now - _last(uid, "learning_failed") > 3 * 3600:
        try:
            run_learning(uid)
        except Exception as e:
            db.log_activity(uid, "learning_failed", f"Daily learning failed: {str(e)[:200]}")
    # 2) trending discovery (on interval OR whenever fresh candidates drop below 5)
    new_candidates = db.one(
        "SELECT COUNT(*) n FROM candidates WHERE user_id=? AND status='new' AND score>=35",
        (uid,),
    )["n"]
    last_disc = _last(uid, "discovery")
    disc_interval = max(1.0, float(s.get("discovery_interval_hours", 6))) * 3600
    needs_refill = new_candidates < 5 and (now - last_disc > 30 * 60)
    if (now - last_disc > disc_interval) or needs_refill:
        try:
            run_discovery(uid)
        except Exception as e:
            db.log_activity(uid, "error", f"Discovery failed: {str(e)[:200]}")
            db.log_activity(uid, "discovery", "Discovery attempted")
    # 3) automation mode: AI decides which videos to clip (skipping already-clipped videos)
    auto_pick_if_needed(uid)
    # 4) auto-post ready clips at peak time while respecting daily_upload_limit & YouTube quota
    auto_publish_ready(uid, force=False)


def refresh_stats() -> None:
    for u in db.query("SELECT id FROM users WHERE refresh_token IS NOT NULL"):
        uid = u["id"]
        clips = db.query("SELECT * FROM clips WHERE user_id=? AND youtube_id IS NOT NULL", (uid,))
        if not clips:
            continue
        try:
            stats = google_api.video_stats(uid, [c["youtube_id"] for c in clips])
        except Exception as e:
            log.warning("stats refresh failed: %s", e)
            continue
        now = datetime.now(timezone.utc)
        for c in clips:
            st = stats.get(c["youtube_id"])
            if not st:
                continue
            fields: dict = {"stats": st}
            pub = datetime.fromisoformat(c["publish_at"].replace("Z", "+00:00")) if c["publish_at"] else None
            if pub and pub <= now and c["status"] == "scheduled":
                fields["status"] = "published"
            if pub and not c["slot_recorded"] and now - pub > timedelta(hours=24):
                peak.record_performance(uid, c["publish_at"], st["views"])
                fields["slot_recorded"] = 1
            db.update("clips", c["id"], **fields)


def start() -> None:
    global _sched
    # Mark interrupted in-progress jobs as failed (prevents infinite OOM restart loops)
    db.execute(
        "UPDATE jobs SET status='failed', error='Interrupted by server restart — click Retry', "
        "message='Interrupted' WHERE status NOT IN ('done','failed','queued')"
    )
    threading.Thread(target=_worker, name="clip-worker", daemon=True).start()
    _sched = BackgroundScheduler(timezone="UTC")
    _sched.add_job(autopilot_tick, "interval", minutes=10, next_run_time=datetime.now(timezone.utc) + timedelta(seconds=40),
                   max_instances=1, coalesce=True)
    _sched.add_job(refresh_stats, "interval", hours=1, max_instances=1, coalesce=True)
    _sched.start()
    log.info("Autopilot started")
