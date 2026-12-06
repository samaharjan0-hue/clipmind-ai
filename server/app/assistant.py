"""The website's dedicated Gemini assistant. It knows your channel and can
take actions (find trends, clip a link, switch mode, run learning)."""
from __future__ import annotations

import json
import threading
import time

from google.genai import types

from . import db, gemini, pipeline, scheduler


def _context(user_id: str) -> str:
    s = db.get_settings(user_id)
    user = db.one("SELECT email, channel_title FROM users WHERE id=?", (user_id,))
    mem = db.latest_memory(user_id)
    counts = {r["status"]: r["n"] for r in db.query(
        "SELECT status, COUNT(*) n FROM clips WHERE user_id=? GROUP BY status", (user_id,))}
    jobs = db.query("SELECT title,status,progress FROM jobs WHERE user_id=? ORDER BY id DESC LIMIT 5", (user_id,))
    clipped_cnt = db.one("SELECT COUNT(*) n FROM clipped_history WHERE user_id=?", (user_id,))["n"]
    s_public = {k: v for k, v in s.items() if k not in ("gemini_api_key", "youtube_cookies")}
    return (f"User: {user['email']} | YouTube channel: {user['channel_title'] or 'not linked'}\n"
            f"Settings: {json.dumps(s_public)}\nClip counts: {counts} | Unique videos already clipped: {clipped_cnt}\n"
            f"Recent jobs: {jobs}\n"
            f"Today's learned summary: {mem.get('summary', 'not learned yet')}\n"
            f"Trending topics: {mem.get('trending_topics', [])[:10]}")


def chat(user_id: str, message: str) -> str:
    def find_trending_videos() -> str:
        """Search YouTube and the internet for fresh trending videos to clip now."""
        r = scheduler.run_discovery(user_id)
        return json.dumps(r or {"status": "discovery already running"})

    def clip_youtube_video(url: str) -> str:
        """Queue a YouTube video URL to be clipped into shorts with subtitles.

        Args:
            url: Full YouTube video link.
        """
        from . import media

        vid = media.extract_video_id(url.strip())
        try:
            jid = pipeline.enqueue(user_id, video_id=vid, url=url, trigger="assistant")
        except pipeline.DuplicateVideoError as e:
            return str(e)
        scheduler.wake_worker()
        return f"queued job {jid}"

    def set_selection_mode(mode: str) -> str:
        """Switch who chooses videos to clip.

        Args:
            mode: 'auto' (AI chooses) or 'manual' (user chooses).
        """
        if mode not in ("auto", "manual"):
            return "mode must be auto or manual"
        db.save_settings(user_id, {"mode": mode})
        return f"mode set to {mode}"

    def run_daily_learning_now() -> str:
        """Make the AI research the internet right now and update its knowledge."""
        threading.Thread(target=scheduler.run_learning, args=(user_id,), daemon=True).start()
        return "learning started in background"

    history = db.query("SELECT role, content FROM chat WHERE user_id=? ORDER BY id DESC LIMIT 16", (user_id,))[::-1]
    contents = [types.Content(role=h["role"], parts=[types.Part(text=h["content"])]) for h in history]
    contents.append(types.Content(role="user", parts=[types.Part(text=message)]))
    system = ("You are ClipMind, the AI that runs this automated YouTube clipping website. Be concise, "
              "friendly and practical. Use the tools to take actions when the user asks. "
              "Explain copyright best practice when relevant (Creative Commons, transformation, credit).\n\n"
              + _context(user_id))
    cfg = types.GenerateContentConfig(
        system_instruction=system,
        temperature=0.7,
        tools=[find_trending_videos, clip_youtube_video, set_selection_mode, run_daily_learning_now],
    )
    resp = gemini._call(user_id, contents, cfg)
    answer = resp.text or "Done."
    now = time.time()
    db.execute("INSERT INTO chat(user_id,role,content,created_at) VALUES(?,?,?,?)", (user_id, "user", message, now))
    db.execute("INSERT INTO chat(user_id,role,content,created_at) VALUES(?,?,?,?)", (user_id, "model", answer, now))
    return answer
