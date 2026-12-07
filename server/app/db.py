"""Tiny SQLite data layer (thread-safe, one connection per thread)."""
from __future__ import annotations

import json
import sqlite3
import threading
import time
from typing import Any

from .config import DB_PATH, DEFAULT_SETTINGS

_local = threading.local()

SECRET_SETTING_KEYS = ("gemini_api_key", "youtube_cookies", "download_proxy", "upload_proxy")

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    id TEXT PRIMARY KEY,
    email TEXT NOT NULL,
    name TEXT,
    picture TEXT,
    access_token TEXT,
    refresh_token TEXT,
    token_expiry REAL DEFAULT 0,
    scopes TEXT,
    channel_id TEXT,
    channel_title TEXT,
    channel_thumb TEXT,
    drive_folder_id TEXT,
    drive_access_token TEXT,
    drive_refresh_token TEXT,
    drive_token_expiry REAL DEFAULT 0,
    created_at REAL
);
CREATE TABLE IF NOT EXISTS settings (
    user_id TEXT PRIMARY KEY,
    data TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS candidates (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id TEXT NOT NULL,
    video_id TEXT NOT NULL,
    title TEXT,
    channel_title TEXT,
    thumbnail TEXT,
    duration_s INTEGER,
    views INTEGER,
    likes INTEGER,
    comments INTEGER,
    published_at TEXT,
    license TEXT,
    score REAL DEFAULT 0,
    ai_reason TEXT,
    source TEXT,
    status TEXT DEFAULT 'new',
    created_at REAL,
    UNIQUE(user_id, video_id)
);
CREATE TABLE IF NOT EXISTS jobs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id TEXT NOT NULL,
    candidate_id INTEGER,
    video_id TEXT,
    source_url TEXT,
    title TEXT,
    trigger TEXT DEFAULT 'manual',
    status TEXT DEFAULT 'queued',
    progress INTEGER DEFAULT 0,
    message TEXT,
    error TEXT,
    created_at REAL,
    updated_at REAL
);
CREATE TABLE IF NOT EXISTS clips (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id TEXT NOT NULL,
    job_id INTEGER,
    video_id TEXT,
    source_title TEXT,
    source_channel TEXT,
    start REAL,
    end REAL,
    title TEXT,
    description TEXT,
    hashtags TEXT,
    hook TEXT,
    mood TEXT,
    viral_score REAL,
    why TEXT,
    style TEXT,
    style_sig TEXT,
    file_path TEXT,
    thumb_path TEXT,
    drive_file_id TEXT,
    youtube_id TEXT,
    status TEXT DEFAULT 'ready',
    publish_at TEXT,
    stats TEXT,
    slot_recorded INTEGER DEFAULT 0,
    error TEXT,
    created_at REAL
);
CREATE TABLE IF NOT EXISTS memory (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id TEXT NOT NULL,
    data TEXT NOT NULL,
    sources TEXT,
    created_at REAL
);
CREATE TABLE IF NOT EXISTS slot_stats (
    user_id TEXT NOT NULL,
    slot INTEGER NOT NULL,
    posts INTEGER DEFAULT 0,
    score_sum REAL DEFAULT 0,
    PRIMARY KEY (user_id, slot)
);
CREATE TABLE IF NOT EXISTS chat (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id TEXT NOT NULL,
    role TEXT NOT NULL,
    content TEXT NOT NULL,
    created_at REAL
);
CREATE TABLE IF NOT EXISTS activity (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id TEXT NOT NULL,
    kind TEXT,
    message TEXT,
    created_at REAL
);
CREATE TABLE IF NOT EXISTS login_codes (
    code TEXT PRIMARY KEY,
    user_id TEXT NOT NULL,
    expires REAL
);
CREATE TABLE IF NOT EXISTS clipped_history (
    user_id TEXT NOT NULL,
    video_id TEXT NOT NULL,
    title TEXT,
    channel_title TEXT,
    thumbnail TEXT,
    clip_count INTEGER DEFAULT 0,
    uploaded_count INTEGER DEFAULT 0,
    youtube_ids TEXT,
    created_at REAL,
    updated_at REAL,
    PRIMARY KEY (user_id, video_id)
);
"""


def conn() -> sqlite3.Connection:
    c = getattr(_local, "conn", None)
    if c is None:
        c = sqlite3.connect(DB_PATH, timeout=30, check_same_thread=False)
        c.row_factory = sqlite3.Row
        c.execute("PRAGMA journal_mode=WAL")
        c.execute("PRAGMA foreign_keys=ON")
        _local.conn = c
    return c


def init_db() -> None:
    c = conn()
    c.executescript(SCHEMA)
    # Safe migrations for existing databases
    cols = {r["name"] for r in c.execute("PRAGMA table_info(users)").fetchall()}
    for col, spec in (
        ("drive_access_token", "TEXT"),
        ("drive_refresh_token", "TEXT"),
        ("drive_token_expiry", "REAL DEFAULT 0"),
    ):
        if col not in cols:
            c.execute(f"ALTER TABLE users ADD COLUMN {col} {spec}")

    hist_cols = {r["name"] for r in c.execute("PRAGMA table_info(clipped_history)").fetchall()}
    for col, spec in (
        ("channel_title", "TEXT"),
        ("thumbnail", "TEXT"),
        ("clip_count", "INTEGER DEFAULT 0"),
        ("uploaded_count", "INTEGER DEFAULT 0"),
        ("youtube_ids", "TEXT"),
        ("updated_at", "REAL"),
    ):
        if col not in hist_cols:
            c.execute(f"ALTER TABLE clipped_history ADD COLUMN {col} {spec}")

    # Backfill permanent per-Gmail clipped video history from existing clips & completed jobs
    c.execute(
        "INSERT OR IGNORE INTO clipped_history(user_id, video_id, title, channel_title, created_at, updated_at) "
        "SELECT user_id, video_id, source_title, source_channel, created_at, created_at FROM clips "
        "WHERE video_id IS NOT NULL AND video_id != ''"
    )
    c.execute(
        "INSERT OR IGNORE INTO clipped_history(user_id, video_id, title, created_at, updated_at) "
        "SELECT user_id, video_id, title, created_at, COALESCE(updated_at, created_at) FROM jobs "
        "WHERE status='done' AND video_id IS NOT NULL AND video_id != ''"
    )
    c.execute("UPDATE clipped_history SET updated_at=created_at WHERE updated_at IS NULL")
    c.commit()


def _default_thumbnail(video_id: str) -> str:
    if len(video_id) == 11 and not video_id.startswith("upload_"):
        return f"https://i.ytimg.com/vi/{video_id}/hqdefault.jpg"
    return ""


def is_video_already_clipped(user_id: str, video_id: str | None) -> bool:
    if not video_id:
        return False
    return bool(one("SELECT 1 FROM clipped_history WHERE user_id=? AND video_id=?", (user_id, video_id)))


def mark_video_clipped(
    user_id: str,
    video_id: str | None,
    title: str | None = None,
    channel_title: str | None = None,
    thumbnail: str | None = None,
    clip_count: int | None = None,
    youtube_id: str | None = None,
) -> None:
    if not video_id:
        return
    now = time.time()
    existing = one("SELECT * FROM clipped_history WHERE user_id=? AND video_id=?", (user_id, video_id))
    yt_ids_raw = loads(existing["youtube_ids"], []) if existing else []
    yt_ids = [str(x).strip() for x in (yt_ids_raw if isinstance(yt_ids_raw, list) else []) if str(x).strip()]
    if youtube_id:
        yid = str(youtube_id).strip()
        if yid and yid not in yt_ids:
            yt_ids.append(yid)

    final_title = ((title or "").strip()[:200] or (existing["title"] if existing else "") or "")
    final_channel = ((channel_title or "").strip()[:160] or (existing["channel_title"] if existing else "") or "")
    final_thumb = (
        (thumbnail or "").strip()[:400]
        or (existing["thumbnail"] if existing else "")
        or _default_thumbnail(video_id)
    )
    prev_clips = int((existing or {}).get("clip_count") or 0)
    final_clips = max(int(clip_count), prev_clips) if clip_count is not None else prev_clips
    prev_uploaded = int((existing or {}).get("uploaded_count") or 0)
    final_uploaded = max(prev_uploaded, len(yt_ids))
    created_at = float((existing or {}).get("created_at") or now)

    execute(
        "INSERT INTO clipped_history("
        "user_id, video_id, title, channel_title, thumbnail, clip_count, uploaded_count, youtube_ids, created_at, updated_at"
        ") VALUES(?,?,?,?,?,?,?,?,?,?) "
        "ON CONFLICT(user_id, video_id) DO UPDATE SET "
        "title=excluded.title, "
        "channel_title=excluded.channel_title, "
        "thumbnail=excluded.thumbnail, "
        "clip_count=excluded.clip_count, "
        "uploaded_count=excluded.uploaded_count, "
        "youtube_ids=excluded.youtube_ids, "
        "updated_at=excluded.updated_at",
        (
            user_id,
            video_id,
            final_title,
            final_channel,
            final_thumb,
            final_clips,
            final_uploaded,
            json.dumps(yt_ids),
            created_at,
            now,
        ),
    )


def list_clipped_history(user_id: str) -> list[dict]:
    rows = query(
        "SELECT * FROM clipped_history WHERE user_id=? "
        "ORDER BY COALESCE(updated_at, created_at, 0) DESC, video_id ASC",
        (user_id,),
    )
    clip_rows = query(
        "SELECT video_id, source_title, source_channel, youtube_id FROM clips "
        "WHERE user_id=? AND video_id IS NOT NULL AND video_id != ''",
        (user_id,),
    )
    live_by_vid: dict[str, dict[str, Any]] = {}
    for cr in clip_rows:
        vid = cr["video_id"]
        st = live_by_vid.setdefault(vid, {"count": 0, "yt_ids": [], "title": "", "channel": ""})
        st["count"] += 1
        if cr.get("youtube_id") and cr["youtube_id"] not in st["yt_ids"]:
            st["yt_ids"].append(cr["youtube_id"])
        if not st["title"] and cr.get("source_title"):
            st["title"] = cr["source_title"]
        if not st["channel"] and cr.get("source_channel"):
            st["channel"] = cr["source_channel"]

    cand_thumbs = {
        r["video_id"]: r["thumbnail"]
        for r in query(
            "SELECT video_id, thumbnail FROM candidates WHERE user_id=? AND thumbnail IS NOT NULL AND thumbnail != ''",
            (user_id,),
        )
    }

    out: list[dict] = []
    for r in rows:
        vid = r["video_id"]
        live = live_by_vid.get(vid) or {"count": 0, "yt_ids": [], "title": "", "channel": ""}
        stored_yt = loads(r.get("youtube_ids"), [])
        if not isinstance(stored_yt, list):
            stored_yt = []
        yt_ids = list(dict.fromkeys([str(x).strip() for x in [*stored_yt, *live["yt_ids"]] if str(x).strip()]))
        clip_count = max(int(r.get("clip_count") or 0), int(live["count"]))
        uploaded_count = max(int(r.get("uploaded_count") or 0), len(yt_ids))
        created_at = float(r.get("created_at") or 0)
        updated_at = float(r.get("updated_at") or created_at)
        out.append(
            {
                "video_id": vid,
                "title": r.get("title") or live["title"] or "",
                "channel_title": r.get("channel_title") or live["channel"] or "",
                "thumbnail": r.get("thumbnail") or cand_thumbs.get(vid) or _default_thumbnail(vid),
                "clip_count": clip_count,
                "uploaded_count": uploaded_count,
                "youtube_ids": yt_ids,
                "created_at": created_at,
                "updated_at": updated_at,
            }
        )
    return out


def delete_clipped_history(user_id: str, video_id: str) -> None:
    execute("DELETE FROM clipped_history WHERE user_id=? AND video_id=?", (user_id, video_id))
    execute(
        "UPDATE candidates SET status='new' WHERE user_id=? AND video_id=? AND status='clipped'",
        (user_id, video_id),
    )


def export_user_state(user_id: str) -> dict:
    """Export user settings, permanent clipped history, latest AI Brain memory,
    and peak-time slot stats as a JSON-serializable dict for cloud persistence."""
    raw_settings = get_settings(user_id)
    settings_out: dict[str, Any] = {}
    for k, v in raw_settings.items():
        if k in SECRET_SETTING_KEYS and not v:
            continue
        settings_out[k] = v

    mem_row = one(
        "SELECT data, sources, created_at FROM memory WHERE user_id=? ORDER BY id DESC LIMIT 1",
        (user_id,),
    )
    mem_out = None
    if mem_row:
        mem_out = {
            "data": loads(mem_row.get("data"), {}),
            "sources": loads(mem_row.get("sources"), []),
            "created_at": float(mem_row.get("created_at") or 0),
        }

    slot_rows = query(
        "SELECT slot, posts, score_sum FROM slot_stats WHERE user_id=? ORDER BY slot",
        (user_id,),
    )

    return {
        "version": 1,
        "exported_at": time.time(),
        "settings": settings_out,
        "clipped_history": list_clipped_history(user_id),
        "memory": mem_out,
        "slot_stats": slot_rows,
    }


def import_user_state(user_id: str, state: dict, *, merge_only: bool = False) -> dict:
    """Restore or merge user state from a JSON backup (e.g. Google Drive after a restart)."""
    summary = {
        "restored_settings": False,
        "restored_history": 0,
        "restored_memory": False,
        "restored_slots": 0,
    }
    if not isinstance(state, dict):
        return summary

    # 1) Settings
    in_settings = state.get("settings")
    if isinstance(in_settings, dict):
        current = get_settings(user_id)
        to_save: dict[str, Any] = {}
        for k, v in in_settings.items():
            if k not in DEFAULT_SETTINGS:
                continue
            if k in SECRET_SETTING_KEYS:
                if v and (not merge_only or not current.get(k)):
                    to_save[k] = v
            elif not merge_only:
                to_save[k] = v
        if to_save:
            save_settings(user_id, to_save)
            summary["restored_settings"] = True

    # 2) Clipped history (always merge so we never lose locally clipped videos)
    in_history = state.get("clipped_history")
    if isinstance(in_history, list):
        now = time.time()
        for item in in_history:
            if not isinstance(item, dict):
                continue
            vid = str(item.get("video_id") or "").strip()
            if not vid:
                continue
            existing = one("SELECT * FROM clipped_history WHERE user_id=? AND video_id=?", (user_id, vid))
            ex_yt = loads(existing["youtube_ids"], []) if existing else []
            if not isinstance(ex_yt, list):
                ex_yt = []
            in_yt = item.get("youtube_ids") or []
            if isinstance(in_yt, str):
                in_yt = loads(in_yt, [])
            if not isinstance(in_yt, list):
                in_yt = []
            merged_yt = list(dict.fromkeys([str(x).strip() for x in [*ex_yt, *in_yt] if str(x).strip()]))

            title = ((existing or {}).get("title") or str(item.get("title") or "").strip())[:200]
            channel = ((existing or {}).get("channel_title") or str(item.get("channel_title") or "").strip())[:160]
            thumb = (
                (existing or {}).get("thumbnail")
                or str(item.get("thumbnail") or "").strip()
                or _default_thumbnail(vid)
            )[:400]
            clip_count = max(int((existing or {}).get("clip_count") or 0), int(item.get("clip_count") or 0))
            uploaded_count = max(
                int((existing or {}).get("uploaded_count") or 0),
                int(item.get("uploaded_count") or 0),
                len(merged_yt),
            )
            in_created = float(item.get("created_at") or now)
            in_updated = float(item.get("updated_at") or in_created)
            if existing:
                ex_created = float(existing.get("created_at") or in_created)
                ex_updated = float(existing.get("updated_at") or ex_created)
                created_at = min(ex_created, in_created)
                updated_at = max(ex_updated, in_updated)
            else:
                created_at = in_created
                updated_at = in_updated

            execute(
                "INSERT INTO clipped_history("
                "user_id, video_id, title, channel_title, thumbnail, clip_count, uploaded_count, youtube_ids, created_at, updated_at"
                ") VALUES(?,?,?,?,?,?,?,?,?,?) "
                "ON CONFLICT(user_id, video_id) DO UPDATE SET "
                "title=excluded.title, "
                "channel_title=excluded.channel_title, "
                "thumbnail=excluded.thumbnail, "
                "clip_count=excluded.clip_count, "
                "uploaded_count=excluded.uploaded_count, "
                "youtube_ids=excluded.youtube_ids, "
                "created_at=excluded.created_at, "
                "updated_at=excluded.updated_at",
                (
                    user_id,
                    vid,
                    title,
                    channel,
                    thumb,
                    clip_count,
                    uploaded_count,
                    json.dumps(merged_yt),
                    created_at,
                    updated_at,
                ),
            )
            summary["restored_history"] += 1

    # 3) Latest AI Brain memory
    in_mem = state.get("memory")
    if isinstance(in_mem, dict) and in_mem.get("data"):
        local_mem = one("SELECT created_at FROM memory WHERE user_id=? ORDER BY id DESC LIMIT 1", (user_id,))
        in_ts = float(in_mem.get("created_at") or time.time())
        local_ts = float((local_mem or {}).get("created_at") or 0)
        if not local_mem or in_ts > local_ts:
            mem_data = in_mem["data"]
            mem_sources = in_mem.get("sources") or []
            execute(
                "INSERT INTO memory(user_id, data, sources, created_at) VALUES(?,?,?,?)",
                (
                    user_id,
                    json.dumps(mem_data) if isinstance(mem_data, (dict, list)) else str(mem_data),
                    json.dumps(mem_sources) if isinstance(mem_sources, (dict, list)) else str(mem_sources),
                    in_ts,
                ),
            )
            summary["restored_memory"] = True

    # 4) Peak-time slot stats
    in_slots = state.get("slot_stats")
    if isinstance(in_slots, list):
        for sr in in_slots:
            if not isinstance(sr, dict) or "slot" not in sr:
                continue
            try:
                slot = int(sr["slot"])
                posts = int(sr.get("posts") or 0)
                score_sum = float(sr.get("score_sum") or 0.0)
            except (TypeError, ValueError):
                continue
            execute(
                "INSERT INTO slot_stats(user_id, slot, posts, score_sum) VALUES(?,?,?,?) "
                "ON CONFLICT(user_id, slot) DO UPDATE SET "
                "score_sum=CASE WHEN excluded.posts >= slot_stats.posts THEN excluded.score_sum ELSE slot_stats.score_sum END, "
                "posts=MAX(slot_stats.posts, excluded.posts)",
                (user_id, slot, posts, score_sum),
            )
            summary["restored_slots"] += 1

    return summary


def query(sql: str, params: tuple | list = ()) -> list[dict]:
    cur = conn().execute(sql, params)
    return [dict(r) for r in cur.fetchall()]


def one(sql: str, params: tuple | list = ()) -> dict | None:
    cur = conn().execute(sql, params)
    r = cur.fetchone()
    return dict(r) if r else None


def execute(sql: str, params: tuple | list = ()) -> int:
    c = conn()
    cur = c.execute(sql, params)
    c.commit()
    return cur.lastrowid or 0


def update(table: str, row_id: Any, key: str = "id", **fields: Any) -> None:
    if not fields:
        return
    cols = ", ".join(f"{k}=?" for k in fields)
    vals = [json.dumps(v) if isinstance(v, (dict, list)) else v for v in fields.values()]
    execute(f"UPDATE {table} SET {cols} WHERE {key}=?", [*vals, row_id])


# ---------------------------------------------------------------- settings
def get_settings(user_id: str) -> dict:
    row = one("SELECT data FROM settings WHERE user_id=?", (user_id,))
    data = dict(DEFAULT_SETTINGS)
    if row:
        try:
            data.update(json.loads(row["data"]))
        except json.JSONDecodeError:
            pass
    return data


def save_settings(user_id: str, data: dict) -> dict:
    merged = get_settings(user_id)
    for k, v in data.items():
        if k in DEFAULT_SETTINGS:
            merged[k] = v
    execute(
        "INSERT INTO settings(user_id, data) VALUES(?, ?) "
        "ON CONFLICT(user_id) DO UPDATE SET data=excluded.data",
        (user_id, json.dumps(merged)),
    )
    return merged


def latest_memory(user_id: str) -> dict:
    row = one(
        "SELECT data FROM memory WHERE user_id=? ORDER BY id DESC LIMIT 1", (user_id,)
    )
    if not row:
        return {}
    try:
        return json.loads(row["data"])
    except json.JSONDecodeError:
        return {}


def log_activity(user_id: str, kind: str, message: str) -> None:
    execute(
        "INSERT INTO activity(user_id, kind, message, created_at) VALUES(?,?,?,?)",
        (user_id, kind, message[:1000], time.time()),
    )


def loads(v: str | None, default: Any = None) -> Any:
    if not v:
        return default
    try:
        return json.loads(v)
    except (json.JSONDecodeError, TypeError):
        return default
