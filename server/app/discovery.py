"""Finds trending YouTube videos and ranks them by what viewers want to watch."""
from __future__ import annotations

import logging
import math
import random
import re
import time
from datetime import datetime, timedelta, timezone

from . import db, gemini
from .google_api import yt_get

log = logging.getLogger("clipmind.discovery")


def parse_duration(iso: str) -> int:
    m = re.fullmatch(r"P(?:(\d+)D)?T?(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?", iso or "")
    if not m:
        return 0
    d, h, mi, s = (int(x or 0) for x in m.groups())
    return d * 86400 + h * 3600 + mi * 60 + s


def _details(user_id: str, ids: list[str]) -> list[dict]:
    items: list[dict] = []
    for i in range(0, len(ids), 50):
        data = yt_get(
            user_id,
            "videos",
            {"part": "snippet,contentDetails,statistics,status", "id": ",".join(ids[i : i + 50])},
        )
        items.extend(data.get("items", []))
    return items


def _to_candidate(it: dict, source: str) -> dict:
    sn, st = it.get("snippet", {}), it.get("statistics", {})
    thumbs = sn.get("thumbnails", {})
    thumb = (thumbs.get("high") or thumbs.get("medium") or thumbs.get("default") or {}).get("url")
    return {
        "video_id": it["id"],
        "title": sn.get("title", ""),
        "channel_title": sn.get("channelTitle", ""),
        "thumbnail": thumb,
        "duration_s": parse_duration(it.get("contentDetails", {}).get("duration", "")),
        "views": int(st.get("viewCount", 0) or 0),
        "likes": int(st.get("likeCount", 0) or 0),
        "comments": int(st.get("commentCount", 0) or 0),
        "published_at": sn.get("publishedAt", ""),
        "license": it.get("status", {}).get("license", "youtube"),
        "live": sn.get("liveBroadcastContent", "none") != "none",
        "tags": sn.get("tags", [])[:10],
        "source": source,
    }


def _hours_old(published: str) -> float:
    try:
        dt = datetime.fromisoformat(published.replace("Z", "+00:00"))
        return max((datetime.now(timezone.utc) - dt).total_seconds() / 3600, 1.0)
    except ValueError:
        return 24.0 * 30


def heuristic_score(c: dict, keywords: list[str]) -> float:
    velocity = c["views"] / _hours_old(c["published_at"])
    eng = (c["likes"] + 2 * c["comments"]) / max(c["views"], 1)
    text = (c["title"] + " " + " ".join(c.get("tags", []))).lower()
    kw = sum(1 for k in keywords if k and k.lower() in text)
    v = min(math.log10(velocity + 1) / 5, 1)  # 100k views/hour ~= 1.0
    e = min(eng / 0.08, 1)
    return round(100 * (0.6 * v + 0.25 * e + 0.15 * min(kw / 2, 1)), 1)


def discover(user_id: str) -> dict:
    s = db.get_settings(user_id)
    mem = db.latest_memory(user_id)
    found: dict[str, dict] = {}

    # 1) YouTube trending chart for the audience region (or top global hubs if GLOBAL)
    region = str(s.get("region") or "US").upper()
    chart_regions = ["US", "GB", "IN", "BR", "JP"] if region == "GLOBAL" else [region]
    cats = [str(c) for c in (s.get("categories") or [])][:3] or [None]
    for reg in chart_regions:
        for cat in cats:
            params = {
                "part": "snippet,contentDetails,statistics,status",
                "chart": "mostPopular",
                "regionCode": reg,
                "maxResults": 25 if region == "GLOBAL" else 50,
            }
            if cat:
                params["videoCategoryId"] = cat
            try:
                for it in yt_get(user_id, "videos", params).get("items", []):
                    found[it["id"]] = _to_candidate(it, f"trending-{reg}")
            except Exception as e:
                log.warning("chart %s failed: %s", reg, e)

    # 2) keyword searches: your keywords + what the AI learned is trending today
    niche_kw = [k.strip() for k in str(s.get("niche", "")).split(",") if k.strip()]
    pool = list(dict.fromkeys([*(s.get("keywords") or []), *(mem.get("search_keywords") or []), *niche_kw]))
    random.shuffle(pool)
    after = (datetime.now(timezone.utc) - timedelta(days=7)).strftime("%Y-%m-%dT%H:%M:%SZ")
    search_ids: list[str] = []
    lang = str(s.get("language") or "en").strip().lower()
    for q in pool[:3]:
        params = {
            "part": "snippet",
            "q": q,
            "type": "video",
            "order": "viewCount",
            "publishedAfter": after,
            "maxResults": 25,
        }
        if region != "GLOBAL":
            params["regionCode"] = region
        if lang and lang != "auto":
            params["relevanceLanguage"] = lang
        if s.get("cc_only"):
            params["videoLicense"] = "creativeCommon"
        try:
            data = yt_get(user_id, "search", params)
            search_ids += [i["id"]["videoId"] for i in data.get("items", []) if i.get("id", {}).get("videoId")]
        except Exception as e:
            log.warning("search %r failed: %s", q, e)
    new_ids = [i for i in dict.fromkeys(search_ids) if i not in found]
    if new_ids:
        for it in _details(user_id, new_ids):
            found[it["id"]] = _to_candidate(it, "trend-search")

    # 3) filter (never re-suggest a video already seen, clipped, or uploaded by this Gmail account)
    existing = {r["video_id"] for r in db.query("SELECT video_id FROM candidates WHERE user_id=?", (user_id,))}
    existing |= {r["video_id"] for r in db.query("SELECT video_id FROM clipped_history WHERE user_id=?", (user_id,))}
    existing |= {
        r["video_id"]
        for r in db.query("SELECT video_id FROM clips WHERE user_id=? AND video_id IS NOT NULL", (user_id,))
    }
    lo, hi = s["min_source_minutes"] * 60, s["max_source_minutes"] * 60
    cands = [
        c
        for c in found.values()
        if c["video_id"] not in existing
        and not c["live"]
        and lo <= c["duration_s"] <= hi
        and c["views"] >= s["min_views"]
        and (not s.get("cc_only") or c["license"] == "creativeCommon")
    ]
    keywords = [*pool, *(mem.get("trending_topics") or [])]
    for c in cands:
        c["score"] = heuristic_score(c, keywords)
    cands.sort(key=lambda c: c["score"], reverse=True)
    cands = cands[:25]

    # 4) Gemini re-ranks by predicted viewer appeal
    if cands:
        try:
            _ai_rank(user_id, s, mem, cands)
        except Exception as e:
            log.warning("AI ranking failed: %s", e)
            for c in cands:
                c.setdefault("ai_reason", "Ranked by view velocity and engagement.")

    now = time.time()
    for c in cands:
        db.execute(
            "INSERT OR IGNORE INTO candidates(user_id,video_id,title,channel_title,thumbnail,duration_s,views,likes,"
            "comments,published_at,license,score,ai_reason,source,status,created_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (
                user_id, c["video_id"], c["title"], c["channel_title"], c["thumbnail"], c["duration_s"],
                c["views"], c["likes"], c["comments"], c["published_at"], c["license"], c["score"],
                c.get("ai_reason", ""), c["source"], "new", now,
            ),
        )
    msg = f"Scanned {len(found)} trending videos, added {len(cands)} new candidates."
    db.log_activity(user_id, "discovery", msg)
    return {"scanned": len(found), "added": len(cands)}


def _ai_rank(user_id: str, s: dict, mem: dict, cands: list[dict]) -> None:
    lines = [
        f'- id={c["video_id"]} | "{c["title"]}" by {c["channel_title"]} | {c["views"]:,} views | '
        f'{_hours_old(c["published_at"]):.0f}h old | {c["duration_s"] // 60} min | likes {c["likes"]:,}'
        for c in cands
    ]
    prompt = f"""You are the content strategist of an automated short-form clipping channel.
Channel niche: {s['niche']}
Audience region: {s['region']}, language: {s['language']}
Trending topics learned today: {', '.join(mem.get('trending_topics', [])[:15]) or 'unknown'}
Viewer insights: {'; '.join(mem.get('viewer_insights', [])[:8]) or 'none yet'}
Things to avoid: {'; '.join(mem.get('avoid', [])[:8]) or 'none'}

Candidate source videos:
{chr(10).join(lines)}

Rate every candidate 0-100 for how likely short clips cut from it will go viral with
this audience (strong moments, emotion, curiosity, relevance, rewatchability, safe for
monetisation). Return JSON: {{"ranked":[{{"video_id":"...","appeal":0-100,"reason":"max 20 words"}}]}}"""
    data, _ = gemini.generate_json(user_id, prompt, temperature=0.3)
    ranked = data.get("ranked", []) if isinstance(data, dict) else (data if isinstance(data, list) else [])
    by_id = {r.get("video_id"): r for r in ranked if isinstance(r, dict)}
    for c in cands:
        r = by_id.get(c["video_id"])
        if r:
            appeal = float(r.get("appeal", 50))
            c["score"] = round(0.45 * c["score"] + 0.55 * appeal, 1)
            c["ai_reason"] = str(r.get("reason", ""))[:300]
    cands.sort(key=lambda c: c["score"], reverse=True)
