"""Gemini picks the most watchable moments and writes titles / hooks."""
from __future__ import annotations

import logging

from . import db, gemini
from .media import Word, transcript_lines

log = logging.getLogger("clipmind.highlights")

MOODS = ["funny", "intense", "emotional", "informative", "inspiring", "shocking", "wholesome", "controversial"]


def _heatmap_text(info: dict) -> str:
    hm = info.get("heatmap") or []
    if not hm:
        return "not available"
    top = sorted(hm, key=lambda h: h.get("value", 0), reverse=True)[:8]
    return ", ".join(f"{h['start_time']:.0f}-{h['end_time']:.0f}s" for h in sorted(top, key=lambda h: h["start_time"]))


def find_highlights(user_id: str, info: dict, words: list[Word]) -> list[dict]:
    s = db.get_settings(user_id)
    mem = db.latest_memory(user_id)
    duration = float(info.get("duration") or (words[-1]["e"] if words else 0))
    n = int(s["clips_per_video"])
    lo, hi = int(s["clip_min_seconds"]), int(s["clip_max_seconds"])
    transcript = transcript_lines(words)
    if len(transcript) > 120_000:
        transcript = transcript[:120_000]
    prompt = f"""You are an elite short-form video editor (YouTube Shorts / TikTok / Reels).
Source video: "{info.get('title')}" by {info.get('channel') or info.get('uploader')} ({duration:.0f}s long).
Channel niche: {s['niche']}. Audience language: {s['language']}, region: {s['region']}.
Most re-watched moments by real viewers (YouTube heatmap): {_heatmap_text(info)}
Hook formulas that work right now: {'; '.join(mem.get('hook_formulas', [])[:6]) or 'curiosity gap, bold claim, emotional peak'}
Title tips learned today: {'; '.join(mem.get('title_tips', [])[:6]) or 'short, punchy, curiosity'}
Trending topics today: {', '.join(mem.get('trending_topics', [])[:10]) or 'n/a'}

Transcript with start times in seconds:
{transcript}

Pick the {n} BEST self-contained moments that viewers would watch to the end and share.
Rules:
- each clip {lo}-{hi} seconds, must start at a strong hook (no slow intro) and end on a
  complete thought or payoff; clips must not overlap
- prefer the heatmap peaks, emotional/funny/surprising/insightful moments
- title: max 70 chars, scroll-stopping, no clickbait lies; hook_text: 2-6 word on-screen
  hook for the first 3 seconds; description: 1-2 sentences; 3-6 hashtags incl. #shorts
- mood: one of {', '.join(MOODS)}
Return JSON: {{"clips":[{{"start":12.3,"end":48.0,"title":"","hook_text":"","description":"",
"hashtags":["#shorts"],"mood":"","viral_score":0-100,"why":"max 20 words"}}]}}"""
    data, _ = gemini.generate_json(user_id, prompt, temperature=0.5)
    raw = data.get("clips", []) if isinstance(data, dict) else data
    return _clean(raw, words, duration, lo, hi, n)


def _clean(raw: list, words: list[Word], duration: float, lo: int, hi: int, n: int) -> list[dict]:
    out: list[dict] = []
    for c in raw or []:
        try:
            st, en = float(c["start"]), float(c["end"])
        except (KeyError, TypeError, ValueError):
            continue
        st = max(0.0, min(st, duration - lo))
        # snap to word boundaries for clean cuts
        before = [w for w in words if w["s"] <= st + 0.3]
        if before:
            st = max(0.0, before[-1]["s"] - 0.15)
        en = min(max(en, st + lo), st + hi, duration)
        after = [w for w in words if st + lo <= w["e"] <= en + 1.5]
        if after:
            en = min(after[-1]["e"] + 0.35, st + hi, duration)
        if en - st < min(lo, 8):
            continue
        if any(not (en <= o["start"] or st >= o["end"]) for o in out):
            continue
        tags = [t if str(t).startswith("#") else f"#{t}" for t in (c.get("hashtags") or [])][:6]
        if "#shorts" not in [t.lower() for t in tags]:
            tags.append("#shorts")
        out.append({
            "start": round(st, 2),
            "end": round(en, 2),
            "title": str(c.get("title") or "Must watch")[:95],
            "hook": str(c.get("hook_text") or "")[:40],
            "description": str(c.get("description") or ""),
            "hashtags": tags,
            "mood": str(c.get("mood") or "informative").lower(),
            "viral_score": float(c.get("viral_score") or 50),
            "why": str(c.get("why") or ""),
        })
    out.sort(key=lambda c: c["viral_score"], reverse=True)
    return out[:n]
