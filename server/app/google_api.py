"""YouTube Data API + Google Drive helpers (uses the logged-in user's token)."""
from __future__ import annotations

import json
import os
from pathlib import Path

import httpx

from . import db
from .auth import get_access_token, get_drive_access_token

YT = "https://www.googleapis.com/youtube/v3"
YT_UPLOAD = "https://www.googleapis.com/upload/youtube/v3/videos"
DRIVE = "https://www.googleapis.com/drive/v3"
DRIVE_UPLOAD = "https://www.googleapis.com/upload/drive/v3/files"


class GoogleApiError(Exception):
    pass


def _headers(user_id: str) -> dict:
    return {"Authorization": f"Bearer {get_access_token(user_id)}"}


def _drive_headers(user_id: str) -> dict:
    return {"Authorization": f"Bearer {get_drive_access_token(user_id)}"}


def _check(r: httpx.Response) -> dict:
    if r.status_code >= 400:
        try:
            msg = r.json().get("error", {}).get("message", r.text)
        except Exception:
            msg = r.text
        raise GoogleApiError(f"Google API {r.status_code}: {msg}")
    return r.json() if r.content else {}


def yt_get(user_id: str, path: str, params: dict) -> dict:
    r = httpx.get(f"{YT}/{path}", params=params, headers=_headers(user_id), timeout=40)
    return _check(r)


# ------------------------------------------------------------------ channel
def refresh_channel(user_id: str) -> dict | None:
    data = yt_get(user_id, "channels", {"part": "snippet,statistics", "mine": "true"})
    items = data.get("items") or []
    if not items:
        db.update("users", user_id, channel_id=None, channel_title=None, channel_thumb=None)
        return None
    ch = items[0]
    db.update(
        "users",
        user_id,
        channel_id=ch["id"],
        channel_title=ch["snippet"]["title"],
        channel_thumb=ch["snippet"]["thumbnails"].get("default", {}).get("url"),
    )
    return {
        "id": ch["id"],
        "title": ch["snippet"]["title"],
        "thumbnail": ch["snippet"]["thumbnails"].get("default", {}).get("url"),
        "subscribers": int(ch.get("statistics", {}).get("subscriberCount", 0) or 0),
        "views": int(ch.get("statistics", {}).get("viewCount", 0) or 0),
        "videos": int(ch.get("statistics", {}).get("videoCount", 0) or 0),
    }


# ------------------------------------------------------------------ upload
def upload_video(
    user_id: str,
    file_path: str,
    title: str,
    description: str,
    tags: list[str],
    publish_at_iso: str | None,
    made_for_kids: bool = False,
    category_id: str = "24",
) -> str:
    """Upload a video. When publish_at_iso is set the video is uploaded as
    private and YouTube itself publishes it at that exact time."""
    status: dict = {"selfDeclaredMadeForKids": made_for_kids}
    if publish_at_iso:
        status.update({"privacyStatus": "private", "publishAt": publish_at_iso})
    else:
        status["privacyStatus"] = "public"
    body = {
        "snippet": {
            "title": title[:100],
            "description": description[:4900],
            "tags": [t.lstrip("#")[:30] for t in tags][:15],
            "categoryId": category_id,
        },
        "status": status,
    }
    size = os.path.getsize(file_path)
    h = _headers(user_id)
    init = httpx.post(
        YT_UPLOAD,
        params={"uploadType": "resumable", "part": "snippet,status"},
        headers={
            **h,
            "Content-Type": "application/json; charset=UTF-8",
            "X-Upload-Content-Type": "video/mp4",
            "X-Upload-Content-Length": str(size),
        },
        content=json.dumps(body),
        timeout=60,
    )
    if init.status_code >= 400:
        _check(init)
    location = init.headers["Location"]
    with open(file_path, "rb") as f:
        r = httpx.put(
            location,
            headers={**h, "Content-Type": "video/mp4", "Content-Length": str(size)},
            content=f.read(),
            timeout=900,
        )
    return _check(r)["id"]


def video_stats(user_id: str, ids: list[str]) -> dict[str, dict]:
    out: dict[str, dict] = {}
    for i in range(0, len(ids), 50):
        chunk = ids[i : i + 50]
        data = yt_get(user_id, "videos", {"part": "statistics,status", "id": ",".join(chunk)})
        for it in data.get("items", []):
            s = it.get("statistics", {})
            out[it["id"]] = {
                "views": int(s.get("viewCount", 0) or 0),
                "likes": int(s.get("likeCount", 0) or 0),
                "comments": int(s.get("commentCount", 0) or 0),
                "privacy": it.get("status", {}).get("privacyStatus"),
            }
    return out


# ------------------------------------------------------------------ drive
def _drive_folder(user_id: str) -> str:
    user = db.one("SELECT drive_folder_id FROM users WHERE id=?", (user_id,))
    if user and user["drive_folder_id"]:
        return user["drive_folder_id"]
    r = httpx.post(
        f"{DRIVE}/files",
        headers=_drive_headers(user_id),
        json={"name": "ClipMind AI Clips", "mimeType": "application/vnd.google-apps.folder"},
        timeout=30,
    )
    fid = _check(r)["id"]
    db.update("users", user_id, drive_folder_id=fid)
    return fid


def drive_upload(user_id: str, file_path: str, name: str) -> str:
    """Back up a clip into the user's own Google Drive (uses their storage)."""
    size = Path(file_path).stat().st_size
    h = _drive_headers(user_id)
    for attempt in range(2):
        folder = _drive_folder(user_id)
        init = httpx.post(
            DRIVE_UPLOAD,
            params={"uploadType": "resumable"},
            headers={
                **h,
                "Content-Type": "application/json; charset=UTF-8",
                "X-Upload-Content-Type": "video/mp4",
                "X-Upload-Content-Length": str(size),
            },
            json={"name": name, "parents": [folder]},
            timeout=60,
        )
        if init.status_code >= 400:
            if attempt == 0 and init.status_code == 404:
                db.update("users", user_id, drive_folder_id=None)
                continue
            _check(init)
        with open(file_path, "rb") as f:
            r = httpx.put(
                init.headers["Location"],
                headers={**h, "Content-Type": "video/mp4"},
                content=f.read(),
                timeout=900,
            )
        return _check(r)["id"]
    raise GoogleApiError("Google Drive upload failed")


def drive_download(user_id: str, file_id: str, dest: Path) -> Path:
    """Restore a clip from the user's Google Drive when local ephemeral disk is cleared."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    with httpx.stream(
        "GET",
        f"{DRIVE}/files/{file_id}",
        params={"alt": "media"},
        headers=_drive_headers(user_id),
        timeout=300,
    ) as r:
        if r.status_code >= 400:
            raise GoogleApiError(f"Google Drive download failed ({r.status_code})")
        with dest.open("wb") as f:
            for chunk in r.iter_bytes(1024 * 256):
                f.write(chunk)
    return dest
