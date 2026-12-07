"""YouTube Data API + Google Drive helpers (uses the logged-in user's token)."""
from __future__ import annotations

import json
import os
import re
from pathlib import Path

import httpx

from . import db
from .auth import get_access_token, get_drive_access_token

YT = "https://www.googleapis.com/youtube/v3"
YT_UPLOAD = "https://www.googleapis.com/upload/youtube/v3/videos"
DRIVE = "https://www.googleapis.com/drive/v3"
DRIVE_UPLOAD = "https://www.googleapis.com/upload/drive/v3/files"
STATE_FILENAME = "clipmind_state.json"
_PROXY_SCHEMES = ("http://", "https://", "socks5://", "socks5h://", "socks4://")


def _sanitize_proxy_err(msg: str) -> str:
    return re.sub(r"://[^/@\s]+@", "://***@", str(msg))


def _validate_proxy_url(proxy_url: str) -> str:
    url = (proxy_url or "").strip()
    if not url:
        raise ValueError("Proxy URL is required.")
    if not url.lower().startswith(_PROXY_SCHEMES):
        raise ValueError("Proxy URL must start with http://, https://, or socks5://")
    return url


def _resolve_upload_proxy(user_id: str) -> str | None:
    s = db.get_settings(user_id)
    raw = (s.get("upload_proxy") or os.getenv("UPLOAD_PROXY") or "").strip()
    return raw or None


def test_proxy(proxy_url: str) -> dict:
    """Verify an optional user-configured HTTP/HTTPS/SOCKS5 proxy by querying ipify."""
    url = _validate_proxy_url(proxy_url)
    try:
        with httpx.Client(proxy=url, timeout=12) as client:
            r = client.get("https://api.ipify.org?format=json")
            r.raise_for_status()
            data = r.json()
            ip = data.get("ip")
            if not ip:
                raise RuntimeError("Proxy connected, but IP lookup returned no IP address.")
            return {"ok": True, "ip": str(ip)}
    except ImportError as e:
        raise RuntimeError("SOCKS5 proxy support requires 'socksio' (install httpx[socks]).") from e
    except httpx.HTTPError as e:
        raise RuntimeError(f"Proxy connection failed: {_sanitize_proxy_err(str(e))}") from e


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
    clean_title = (title or "Clip").replace("<", "").replace(">", "").strip()[:100] or "Clip"
    clean_desc = (description or "").replace("<", "").replace(">", "")[:4900]
    clean_tags: list[str] = []
    total_tag_chars = 0
    for raw_t in (tags if isinstance(tags, list) else []):
        t = str(raw_t or "").lstrip("#").replace("<", "").replace(">", "").strip()[:30]
        if not t or t in clean_tags:
            continue
        if len(clean_tags) >= 15 or total_tag_chars + len(t) > 450:
            break
        clean_tags.append(t)
        total_tag_chars += len(t)
    body = {
        "snippet": {
            "title": clean_title,
            "description": clean_desc,
            "tags": clean_tags,
            "categoryId": category_id,
        },
        "status": status,
    }
    size = os.path.getsize(file_path)
    h = _headers(user_id)
    proxy_url = _resolve_upload_proxy(user_id)
    client_kwargs: dict = {}
    if proxy_url:
        client_kwargs["proxy"] = _validate_proxy_url(proxy_url)
    try:
        with httpx.Client(**client_kwargs) as client:
            init = client.post(
                YT_UPLOAD,
                params={"uploadType": "resumable", "part": "snippet,status"},
                headers={
                    **h,
                    "Content-Type": "application/json; charset=UTF-8",
                    "X-Upload-Content-Type": "video/mp4",
                    "X-Upload-Content-Length": str(size),
                },
                content=json.dumps(body, ensure_ascii=False).encode("utf-8"),
                timeout=60,
            )
            if init.status_code >= 400:
                _check(init)
            location = init.headers.get("Location") or init.headers.get("location")
            if not location:
                raise GoogleApiError("YouTube resumable upload did not return a Location URL.")
            with open(file_path, "rb") as f:
                r = client.put(
                    location,
                    headers={**h, "Content-Type": "video/mp4", "Content-Length": str(size)},
                    content=f.read(),
                    timeout=900,
                )
            data = _check(r)
            yt_id = data.get("id")
            if not yt_id:
                raise GoogleApiError("YouTube upload finished without returning a video ID.")
            return yt_id
    except ImportError as e:
        raise GoogleApiError("Upload SOCKS5 proxy requires 'socksio' (install httpx[socks]).") from e
    except httpx.HTTPError as e:
        raise GoogleApiError(f"YouTube upload request failed: {_sanitize_proxy_err(str(e))}") from e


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
def _is_drive_connected(user_id: str) -> bool:
    user = db.one("SELECT drive_refresh_token, drive_access_token FROM users WHERE id=?", (user_id,))
    return bool(user and (user.get("drive_refresh_token") or user.get("drive_access_token")))


def _drive_folder(user_id: str) -> str:
    user = db.one("SELECT drive_folder_id FROM users WHERE id=?", (user_id,))
    if user and user["drive_folder_id"]:
        return user["drive_folder_id"]
    h = _drive_headers(user_id)
    # Reuse existing folder after cloud/ephemeral restarts so state backups are found
    search = httpx.get(
        f"{DRIVE}/files",
        params={
            "q": "name = 'ClipMind AI Clips' and mimeType = 'application/vnd.google-apps.folder' and trashed = false",
            "fields": "files(id,name)",
            "orderBy": "createdTime asc",
            "pageSize": 5,
        },
        headers=h,
        timeout=30,
    )
    existing_folders = _check(search).get("files") or []
    if existing_folders:
        fid = existing_folders[0]["id"]
        db.update("users", user_id, drive_folder_id=fid)
        return fid
    r = httpx.post(
        f"{DRIVE}/files",
        headers=h,
        json={"name": "ClipMind AI Clips", "mimeType": "application/vnd.google-apps.folder"},
        timeout=30,
    )
    fid = _check(r)["id"]
    db.update("users", user_id, drive_folder_id=fid)
    return fid


def _find_state_file_id(user_id: str, folder_id: str) -> str | None:
    r = httpx.get(
        f"{DRIVE}/files",
        params={
            "q": f"name = '{STATE_FILENAME}' and '{folder_id}' in parents and trashed = false",
            "fields": "files(id,name,modifiedTime)",
            "orderBy": "modifiedTime desc",
            "pageSize": 5,
        },
        headers=_drive_headers(user_id),
        timeout=30,
    )
    files = _check(r).get("files") or []
    return files[0]["id"] if files else None


def sync_state_to_drive(user_id: str) -> dict:
    """Persist settings, clipped_history, AI memory & slot_stats to clipmind_state.json
    in the user's Google Drive folder (updates in place; silently no-op if Drive not connected)."""
    if not _is_drive_connected(user_id):
        return {"synced": False, "reason": "drive_not_connected"}
    state = db.export_user_state(user_id)
    payload = json.dumps(state, ensure_ascii=False, indent=2).encode("utf-8")
    h = _drive_headers(user_id)
    for attempt in range(2):
        folder_id = _drive_folder(user_id)
        file_id = _find_state_file_id(user_id, folder_id)
        if file_id:
            r = httpx.patch(
                f"{DRIVE_UPLOAD}/{file_id}",
                params={"uploadType": "media"},
                headers={**h, "Content-Type": "application/json; charset=UTF-8"},
                content=payload,
                timeout=60,
            )
            if r.status_code == 404 and attempt == 0:
                continue
            return {
                "synced": True,
                "file_id": _check(r).get("id", file_id),
                "history_count": len(state.get("clipped_history") or []),
            }
        init = httpx.post(
            DRIVE_UPLOAD,
            params={"uploadType": "resumable"},
            headers={
                **h,
                "Content-Type": "application/json; charset=UTF-8",
                "X-Upload-Content-Type": "application/json",
                "X-Upload-Content-Length": str(len(payload)),
            },
            json={"name": STATE_FILENAME, "parents": [folder_id], "mimeType": "application/json"},
            timeout=30,
        )
        if init.status_code == 404 and attempt == 0:
            db.update("users", user_id, drive_folder_id=None)
            continue
        if init.status_code >= 400:
            _check(init)
        loc = init.headers.get("Location") or init.headers.get("location")
        if not loc:
            raise GoogleApiError("Google Drive state upload did not return a Location URL.")
        r = httpx.put(
            loc,
            headers={**h, "Content-Type": "application/json; charset=UTF-8"},
            content=payload,
            timeout=60,
        )
        return {
            "synced": True,
            "file_id": _check(r)["id"],
            "history_count": len(state.get("clipped_history") or []),
        }
    raise GoogleApiError("Google Drive state sync failed")


def restore_state_from_drive(user_id: str, *, merge_only: bool = False) -> dict:
    """Restore clipmind_state.json from the user's Google Drive folder
    (silently no-op if Drive is not connected or no backup exists yet)."""
    if not _is_drive_connected(user_id):
        return {"restored": False, "reason": "drive_not_connected"}
    folder_id = _drive_folder(user_id)
    file_id = _find_state_file_id(user_id, folder_id)
    if not file_id:
        return {"restored": False, "reason": "no_backup_found"}
    r = httpx.get(
        f"{DRIVE}/files/{file_id}",
        params={"alt": "media"},
        headers=_drive_headers(user_id),
        timeout=60,
    )
    if r.status_code >= 400:
        _check(r)
    try:
        state = r.json()
    except Exception as e:
        raise GoogleApiError(f"Invalid clipmind_state.json in Google Drive: {e}") from e
    summary = db.import_user_state(user_id, state, merge_only=merge_only)
    if summary.get("restored_history") or summary.get("restored_settings") or summary.get("restored_memory"):
        db.log_activity(
            user_id,
            "account",
            f"Restored cloud state from Google Drive ({summary.get('restored_history', 0)} clipped videos).",
        )
    return {"restored": True, "file_id": file_id, **summary}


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
        loc = init.headers.get("Location") or init.headers.get("location")
        if not loc:
            raise GoogleApiError("Google Drive upload did not return a Location URL.")
        with open(file_path, "rb") as f:
            r = httpx.put(
                loc,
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
