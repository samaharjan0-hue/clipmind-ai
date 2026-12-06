"""Tiny SQLite data layer (thread-safe, one connection per thread)."""
from __future__ import annotations

import json
import sqlite3
import threading
import time
from typing import Any

from .config import DB_PATH, DEFAULT_SETTINGS

_local = threading.local()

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
    created_at REAL,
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
    # Backfill permanent per-Gmail clipped video history from existing clips & completed jobs
    c.execute(
        "INSERT OR IGNORE INTO clipped_history(user_id, video_id, title, created_at) "
        "SELECT user_id, video_id, source_title, created_at FROM clips "
        "WHERE video_id IS NOT NULL AND video_id != ''"
    )
    c.execute(
        "INSERT OR IGNORE INTO clipped_history(user_id, video_id, title, created_at) "
        "SELECT user_id, video_id, title, created_at FROM jobs "
        "WHERE status='done' AND video_id IS NOT NULL AND video_id != ''"
    )
    c.commit()


def is_video_already_clipped(user_id: str, video_id: str | None) -> bool:
    if not video_id:
        return False
    if one("SELECT 1 FROM clipped_history WHERE user_id=? AND video_id=?", (user_id, video_id)):
        return True
    if one("SELECT 1 FROM clips WHERE user_id=? AND video_id=? LIMIT 1", (user_id, video_id)):
        return True
    if one("SELECT 1 FROM jobs WHERE user_id=? AND video_id=? AND status='done' LIMIT 1", (user_id, video_id)):
        return True
    return False


def mark_video_clipped(user_id: str, video_id: str | None, title: str | None = None) -> None:
    if not video_id:
        return
    execute(
        "INSERT OR IGNORE INTO clipped_history(user_id, video_id, title, created_at) VALUES(?,?,?,?)",
        (user_id, video_id, (title or "")[:200], time.time()),
    )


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
