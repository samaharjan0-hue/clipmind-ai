"""Google login (Gmail) + OAuth token storage/refresh."""
from __future__ import annotations

import secrets
import time
from urllib.parse import urlencode

import httpx

from . import db
from .config import DRIVE_SCOPES, GOOGLE_CLIENT_ID, GOOGLE_CLIENT_SECRET, GOOGLE_SCOPES, PUBLIC_URL

AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"
USERINFO_URL = "https://openidconnect.googleapis.com/v1/userinfo"


class AuthError(Exception):
    pass


def is_configured() -> bool:
    return bool(GOOGLE_CLIENT_ID and GOOGLE_CLIENT_SECRET)


def public_base(request=None) -> str:
    """Resolve the public HTTPS/HTTP origin for OAuth redirects.
    Uses PUBLIC_URL if explicitly set; otherwise derives it from reverse-proxy
    headers (Render, Railway, Fly.io, Cloud Run, Cloudflare Tunnel, Nginx)."""
    if PUBLIC_URL:
        return PUBLIC_URL
    if request is not None:
        proto = (request.headers.get("x-forwarded-proto") or request.url.scheme or "http").split(",")[0].strip()
        host = (request.headers.get("x-forwarded-host") or request.headers.get("host") or "").split(",")[0].strip()
        if host:
            return f"{proto}://{host}".rstrip("/")
    return "http://localhost:8000"


def redirect_uri_for(request=None) -> str:
    return f"{public_base(request)}/api/auth/callback"


def build_auth_url(
    state: str,
    redirect_uri: str,
    *,
    scopes: list[str] | None = None,
    login_hint: str | None = None,
) -> str:
    params = {
        "client_id": GOOGLE_CLIENT_ID,
        "redirect_uri": redirect_uri,
        "response_type": "code",
        "scope": " ".join(scopes or GOOGLE_SCOPES),
        "access_type": "offline",
        "prompt": "consent",
        "state": state,
    }
    if login_hint:
        params["login_hint"] = login_hint
    return f"{AUTH_URL}?{urlencode(params)}"


def build_drive_auth_url(state: str, redirect_uri: str, email: str | None = None) -> str:
    return build_auth_url(state, redirect_uri, scopes=DRIVE_SCOPES, login_hint=email)


def save_drive_tokens(user_id: str, tokens: dict) -> None:
    existing = db.one("SELECT drive_refresh_token FROM users WHERE id=?", (user_id,))
    refresh = tokens.get("refresh_token") or (existing or {}).get("drive_refresh_token")
    expiry = time.time() + int(tokens.get("expires_in", 3600))
    db.update(
        "users",
        user_id,
        drive_access_token=tokens["access_token"],
        drive_refresh_token=refresh,
        drive_token_expiry=expiry,
    )
    db.log_activity(user_id, "account", "Connected Gmail Google Drive storage for clip backups.")


def get_drive_access_token(user_id: str) -> str:
    user = db.one("SELECT * FROM users WHERE id=?", (user_id,))
    if not user:
        raise AuthError("Unknown user")
    if user.get("drive_access_token") and (user.get("drive_token_expiry") or 0) > time.time() + 90:
        return user["drive_access_token"]
    if not user.get("drive_refresh_token"):
        raise AuthError("Google Drive is not connected yet. Open Settings and click 'Connect Google Drive'.")
    r = httpx.post(
        TOKEN_URL,
        data={
            "client_id": GOOGLE_CLIENT_ID,
            "client_secret": GOOGLE_CLIENT_SECRET,
            "refresh_token": user["drive_refresh_token"],
            "grant_type": "refresh_token",
        },
        timeout=30,
    )
    if r.status_code != 200:
        raise AuthError(f"Could not refresh Google Drive token: {r.text}")
    data = r.json()
    db.update(
        "users",
        user_id,
        drive_access_token=data["access_token"],
        drive_token_expiry=time.time() + int(data.get("expires_in", 3600)),
    )
    return data["access_token"]


def exchange_code(code: str, redirect_uri: str) -> dict:
    r = httpx.post(
        TOKEN_URL,
        data={
            "code": code,
            "client_id": GOOGLE_CLIENT_ID,
            "client_secret": GOOGLE_CLIENT_SECRET,
            "redirect_uri": redirect_uri,
            "grant_type": "authorization_code",
        },
        timeout=30,
    )
    if r.status_code != 200:
        raise AuthError(f"Token exchange failed: {r.text}")
    return r.json()


def fetch_userinfo(access_token: str) -> dict:
    r = httpx.get(
        USERINFO_URL, headers={"Authorization": f"Bearer {access_token}"}, timeout=30
    )
    r.raise_for_status()
    return r.json()


def save_login(tokens: dict, info: dict) -> str:
    uid = info["sub"]
    existing = db.one("SELECT * FROM users WHERE id=?", (uid,))
    refresh = tokens.get("refresh_token") or (existing or {}).get("refresh_token")
    expiry = time.time() + int(tokens.get("expires_in", 3600))
    if existing:
        db.update(
            "users",
            uid,
            email=info.get("email"),
            name=info.get("name"),
            picture=info.get("picture"),
            access_token=tokens["access_token"],
            refresh_token=refresh,
            token_expiry=expiry,
            scopes=tokens.get("scope", ""),
        )
    else:
        db.execute(
            "INSERT INTO users(id,email,name,picture,access_token,refresh_token,token_expiry,scopes,created_at)"
            " VALUES(?,?,?,?,?,?,?,?,?)",
            (
                uid,
                info.get("email"),
                info.get("name"),
                info.get("picture"),
                tokens["access_token"],
                refresh,
                expiry,
                tokens.get("scope", ""),
                time.time(),
            ),
        )
        db.save_settings(uid, {})
        db.log_activity(uid, "account", "Account created - welcome to ClipMind AI!")
    return uid


def get_access_token(user_id: str) -> str:
    user = db.one("SELECT * FROM users WHERE id=?", (user_id,))
    if not user:
        raise AuthError("Unknown user")
    if user["access_token"] and (user["token_expiry"] or 0) > time.time() + 90:
        return user["access_token"]
    if not user["refresh_token"]:
        raise AuthError("Google session expired - please log in again.")
    r = httpx.post(
        TOKEN_URL,
        data={
            "client_id": GOOGLE_CLIENT_ID,
            "client_secret": GOOGLE_CLIENT_SECRET,
            "refresh_token": user["refresh_token"],
            "grant_type": "refresh_token",
        },
        timeout=30,
    )
    if r.status_code != 200:
        raise AuthError(f"Could not refresh Google token: {r.text}")
    data = r.json()
    db.update(
        "users",
        user_id,
        access_token=data["access_token"],
        token_expiry=time.time() + int(data.get("expires_in", 3600)),
    )
    return data["access_token"]


# ---- one-time codes used by the Android app to hand a login from the system
# ---- browser back into the app's web view.
def create_login_code(user_id: str) -> str:
    code = secrets.token_urlsafe(32)
    db.execute(
        "INSERT INTO login_codes(code,user_id,expires) VALUES(?,?,?)",
        (code, user_id, time.time() + 300),
    )
    return code


def consume_login_code(code: str) -> str | None:
    row = db.one("SELECT * FROM login_codes WHERE code=?", (code,))
    db.execute("DELETE FROM login_codes WHERE code=? OR expires<?", (code, time.time()))
    if not row or row["expires"] < time.time():
        return None
    return row["user_id"]
