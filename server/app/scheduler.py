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


def auto_pick_if_needed(user_id: str) -> None:
    s = db.get_settings(user_id)
    if s.get("mode") != "auto":
        return
    day_start = time.time() - 24 * 3600
    done = db.one("SELECT COUNT(*) n FROM jobs WHERE user_id=? AND trigger='auto' AND created_at>?",
                  (user_id, day_start))["n"]
    pending = db.one("SELECT COUNT(*) n FROM jobs WHERE user_id=? AND status NOT IN ('done','failed')",
                     (user_id,))["n"]
    if int(s.get("daily_videos", 2)) - done > 0 and pending == 0:
        for c in db.query(
            "SELECT * FROM candidates WHERE user_id=? AND status='new' AND score>=35 ORDER BY score DESC LIMIT 1",
            (user_id,),
        ):
            pipeline.enqueue(user_id, video_id=c["video_id"], title=c["title"], candidate_id=c["id"], trigger="auto")
            wake_worker()


def run_discovery(user_id: str) -> dict | None:
    res = _guard(f"disc:{user_id}", discovery.discover, user_id)
    if res and res.get("added", 0) > 0:
        auto_pick_if_needed(user_id)
    return res


def run_learning(user_id: str) -> dict | None:
    return _guard(f"learn:{user_id}", learning.run_learning, user_id)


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
    # 2) trending discovery
    if now - _last(uid, "discovery") > float(s.get("discovery_interval_hours", 6)) * 3600:
        try:
            run_discovery(uid)
        except Exception as e:
            db.log_activity(uid, "error", f"Discovery failed: {str(e)[:200]}")
            db.log_activity(uid, "discovery", "Discovery attempted")
    # 3) automation mode: AI decides which videos to clip
    if s.get("mode") == "auto":
        day_start = now - 24 * 3600
        done = db.one("SELECT COUNT(*) n FROM jobs WHERE user_id=? AND trigger='auto' AND created_at>?",
                      (uid, day_start))["n"]
        pending = db.one("SELECT COUNT(*) n FROM jobs WHERE user_id=? AND status NOT IN ('done','failed')",
                         (uid,))["n"]
        room = int(s.get("daily_videos", 2)) - done
        if room > 0 and pending == 0:
            for c in db.query(
                "SELECT * FROM candidates WHERE user_id=? AND status='new' AND score>=35 ORDER BY score DESC LIMIT ?",
                (uid, 1),
            ):
                pipeline.enqueue(uid, video_id=c["video_id"], title=c["title"], candidate_id=c["id"], trigger="auto")
                wake_worker()
    # 4) auto-post any ready clips at peak time
    if s.get("auto_upload") and channel_id:
        for c in db.query("SELECT id FROM clips WHERE user_id=? AND status='ready' AND youtube_id IS NULL "
                          "AND error IS NULL ORDER BY viral_score DESC LIMIT 3", (uid,)):
            try:
                pipeline.publish_clip(c["id"], "peak")
            except Exception as e:
                db.update("clips", c["id"], error=str(e)[:500])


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
    _sched.add_job(autopilot_tick, "interval", minutes=15, next_run_time=datetime.now(timezone.utc) + timedelta(seconds=40),
                   max_instances=1, coalesce=True)
    _sched.add_job(refresh_stats, "interval", hours=1, max_instances=1, coalesce=True)
    _sched.start()
    log.info("Autopilot started")
