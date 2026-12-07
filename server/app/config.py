"""Central configuration loaded from environment / .env file."""
from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv

SERVER_DIR = Path(__file__).resolve().parent.parent
load_dotenv(SERVER_DIR / ".env")


def _bool(name: str, default: bool) -> bool:
    v = os.getenv(name)
    if v is None or v == "":
        return default
    return v.strip().lower() in {"1", "true", "yes", "on"}


def _detect_public_url() -> str:
    explicit = os.getenv("PUBLIC_URL", "").strip().rstrip("/")
    if explicit:
        return explicit
    # Auto-detect common worldwide cloud platforms
    for env_key in ("RENDER_EXTERNAL_URL", "COOLIFY_URL"):
        v = os.getenv(env_key, "").strip().rstrip("/")
        if v:
            return v
    railway = os.getenv("RAILWAY_PUBLIC_DOMAIN", "").strip().rstrip("/")
    if railway:
        return f"https://{railway}"
    fly = os.getenv("FLY_APP_NAME", "").strip()
    if fly:
        return f"https://{fly}.fly.dev"
    return ""


GOOGLE_CLIENT_ID = os.getenv("GOOGLE_CLIENT_ID", "").strip()
GOOGLE_CLIENT_SECRET = os.getenv("GOOGLE_CLIENT_SECRET", "").strip()
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "").strip()
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "").strip()
PUBLIC_URL = _detect_public_url()
SESSION_SECRET = os.getenv("SESSION_SECRET", "dev-secret-change-me")
ALLOWED_EMAILS = {
    e.strip().lower() for e in os.getenv("ALLOWED_EMAILS", "").split(",") if e.strip()
}
CORS_ORIGINS = [
    o.strip().rstrip("/")
    for o in os.getenv(
        "CORS_ORIGINS",
        "https://localhost,http://localhost,capacitor://localhost,http://localhost:5173,http://localhost:8000",
    ).split(",")
    if o.strip()
]
DELETE_SOURCES = _bool("DELETE_SOURCES", True)
DOWNLOAD_PROXY = os.getenv("DOWNLOAD_PROXY", "").strip()
UPLOAD_PROXY = os.getenv("UPLOAD_PROXY", "").strip()

_data = Path(os.getenv("DATA_DIR", "./data"))
DATA_DIR = (_data if _data.is_absolute() else SERVER_DIR / _data).resolve()
WORK_DIR = DATA_DIR / "work"
CLIPS_DIR = DATA_DIR / "clips"
FONTS_DIR = DATA_DIR / "fonts"
DB_PATH = DATA_DIR / "clipmind.db"
for _d in (DATA_DIR, WORK_DIR, CLIPS_DIR, FONTS_DIR):
    _d.mkdir(parents=True, exist_ok=True)

WEB_DIST = (SERVER_DIR.parent / "web" / "dist").resolve()

# Google forbids requesting YouTube (Brand Account picker) and Drive scopes in
# the same OAuth request, so they are authorized separately.
GOOGLE_SCOPES = [
    "openid",
    "email",
    "profile",
    "https://www.googleapis.com/auth/youtube.upload",
    "https://www.googleapis.com/auth/youtube.readonly",
]

DRIVE_SCOPES = [
    "https://www.googleapis.com/auth/drive.file",
]

DEFAULT_SETTINGS: dict = {
    # "auto" = AI picks and clips videos by itself, "manual" = you pick.
    "mode": "auto",
    "niche": "entertainment, podcasts, motivation, tech",
    "keywords": [],
    "region": "NP",
    "language": "en",
    "timezone": "Asia/Kathmandu",
    "audience_timezone": "Asia/Kathmandu",
    "categories": [],
    "cc_only": False,
    "min_views": 10000,
    "min_source_minutes": 2,
    "max_source_minutes": 90,
    "daily_videos": 3,
    "clips_per_video": 3,
    "daily_upload_limit": 8,
    "min_gap_hours": 2,
    "clip_min_seconds": 20,
    "clip_max_seconds": 58,
    "format": "short",
    "auto_upload": False,
    "drive_backup": False,
    "discovery_interval_hours": 6,
    "learning_hour": 5,
    "made_for_kids": False,
    "credit_original": True,
    "gemini_api_key": "",
    "youtube_cookies": "",
    "download_proxy": "",
    "upload_proxy": "",
}
