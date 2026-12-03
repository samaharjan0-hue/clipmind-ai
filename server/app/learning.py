"""Daily self-learning: Gemini researches what is new on the internet today
(trends, hooks, editing styles, posting times) with live Google Search and
combines it with your channel's real performance into an updated "AI brain".

Note: this does not change Gemini's weights - it builds a growing, dated
knowledge memory that every other step (discovery, clip picking, titles,
styles, posting time) reads before it acts."""
from __future__ import annotations

import json
import logging
import time
from datetime import datetime, timezone

from . import db, gemini

log = logging.getLogger("clipmind.learning")


def _performance(user_id: str) -> str:
    rows = db.query(
        "SELECT title, mood, style, stats, publish_at FROM clips WHERE user_id=? AND stats IS NOT NULL "
        "ORDER BY id DESC LIMIT 40",
        (user_id,),
    )
    items = []
    for r in rows:
        st, sty = db.loads(r["stats"], {}), db.loads(r["style"], {})
        items.append({
            "title": r["title"], "mood": r["mood"], "views": st.get("views", 0), "likes": st.get("likes", 0),
            "style": {k: sty.get(k) for k in ("palette", "animation", "layout", "font")},
            "posted": r["publish_at"],
        })
    items.sort(key=lambda x: x["views"], reverse=True)
    return json.dumps(items[:12] + items[-6:] if len(items) > 18 else items, ensure_ascii=False)


def run_learning(user_id: str) -> dict:
    s = db.get_settings(user_id)
    prev = db.latest_memory(user_id)
    today = datetime.now(timezone.utc).strftime("%A %d %B %Y")
    prompt = f"""Today is {today}. You are the self-improving brain of an autonomous YouTube Shorts
clipping channel. Use Google Search to learn what is NEW today.
Channel niche: {s['niche']} | audience region: {s['region']} | language: {s['language']}

Research:
1. What topics, people, shows, podcasts, games, events are trending right now in this niche/region.
2. Good YouTube search keywords to find fresh long videos to clip today.
3. Hook and title formulas that are going viral on Shorts/TikTok/Reels this week.
4. Caption / editing style trends (fonts, colours, animations, pacing).
5. Best posting hours (local audience time) for this region and niche.
6. Any recent YouTube Shorts algorithm or policy changes (reused-content, copyright).

Our own channel results (views by clip & style): {_performance(user_id)}
Yesterday's memory summary: {prev.get('summary', 'none - first day')}

Return ONLY JSON (no prose) with this shape:
{{"summary":"3-5 sentence plain-English summary of what you learned today",
"trending_topics":["..."], "search_keywords":["8-12 short queries"],
"hook_formulas":["..."], "title_tips":["..."], "editing_trends":["..."],
"style_preferences":{{"palette":["choose from classic,neon,sunset,candy,ocean,fire,gold,mint,royal,lemon,ice,toxic"],
"animation":["choose from karaoke,pop,word,block"],"layout":["choose from blur_fill,center_crop,framed"]}},
"best_posting_hours_local":[18,19], "viewer_insights":["what this audience wants to watch"],
"avoid":["things to avoid"], "policy_notes":["..."]}}"""
    data, sources = gemini.generate_json(user_id, prompt, search=True, temperature=0.4)
    if isinstance(data, list) and data and isinstance(data[0], dict):
        data = data[0]
    if not isinstance(data, dict):
        raise gemini.GeminiError("Learning returned unexpected data")
    # keep long-term knowledge: merge a few lasting insights from previous days
    for key in ("viewer_insights", "avoid", "hook_formulas"):
        old = [x for x in prev.get(key, []) if x not in data.get(key, [])]
        data[key] = (data.get(key) or [])[:10] + old[:5]
    data["learned_at"] = datetime.now(timezone.utc).isoformat()
    data["day"] = (prev.get("day") or 0) + 1
    db.execute(
        "INSERT INTO memory(user_id,data,sources,created_at) VALUES(?,?,?,?)",
        (user_id, json.dumps(data, ensure_ascii=False), json.dumps(sources[:20]), time.time()),
    )
    db.log_activity(user_id, "learning", f"Day {data['day']} learning complete: {str(data.get('summary', ''))[:180]}")
    return data
