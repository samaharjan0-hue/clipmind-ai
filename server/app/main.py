"""ClipMind AI - FastAPI server (REST API + serves the website)."""
from __future__ import annotations

import logging
import secrets
import threading
import time
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import Depends, FastAPI, File, HTTPException, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from starlette.middleware.sessions import SessionMiddleware

from . import assistant, auth, db, google_api, media, peak, pipeline, scheduler
from .config import (
    ALLOWED_EMAILS,
    CORS_ORIGINS,
    DEFAULT_SETTINGS,
    GEMINI_API_KEY,
    PUBLIC_URL,
    SESSION_SECRET,
    WEB_DIST,
    WORK_DIR,
)

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(levelname)s %(message)s")
log = logging.getLogger("clipmind")


@asynccontextmanager
async def lifespan(_: FastAPI):
    db.init_db()
    threading.Thread(target=media.ensure_fonts, daemon=True).start()
    scheduler.start()
    yield


app = FastAPI(title="ClipMind AI", lifespan=lifespan)

# Allow mobile apps (Capacitor) & configured domains worldwide to talk to this API
_is_https = PUBLIC_URL.startswith("https://")
app.add_middleware(
    CORSMiddleware,
    allow_origins=CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
app.add_middleware(
    SessionMiddleware,
    secret_key=SESSION_SECRET,
    same_site="none" if _is_https else "lax",
    https_only=_is_https,
    max_age=60 * 60 * 24 * 30,
)


@app.middleware("http")
async def security_headers(request: Request, call_next):
    resp = await call_next(request)
    resp.headers.setdefault("X-Content-Type-Options", "nosniff")
    resp.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    if request.url.path in ("/", "/index.html", "/sw.js", "/manifest.webmanifest"):
        resp.headers["Cache-Control"] = "no-cache"
    return resp


def current_user(request: Request) -> str:
    uid = request.session.get("uid")
    if not uid or not db.one("SELECT id FROM users WHERE id=?", (uid,)):
        raise HTTPException(401, "Please log in with Google")
    return uid


def _bg(fn, *args, user_id: str | None = None, err_kind: str = "error") -> None:
    def _run():
        try:
            fn(*args)
        except Exception as e:
            log.error("Background task %s failed: %s", getattr(fn, "__name__", fn), e)
            if user_id:
                db.log_activity(user_id, err_kind, f"{getattr(fn, '__name__', 'Task')} failed: {str(e)[:260]}")

    threading.Thread(target=_run, daemon=True).start()


# ====================================================================== auth
@app.get("/api/health")
def health():
    return {"ok": True, "time": time.time()}


@app.get("/api/config")
def config(request: Request):
    base = auth.public_base(request)
    return {
        "google_configured": auth.is_configured(),
        "server_gemini_key": bool(GEMINI_API_KEY),
        "public_url": base,
        "redirect_uri": auth.redirect_uri_for(request),
        "open_worldwide": not bool(ALLOWED_EMAILS),
    }


@app.get("/api/meta/world")
def world_meta():
    return {
        "regions": [{"code": c, "name": n} for c, n in peak.WORLD_REGIONS],
        "languages": [{"code": c, "name": n} for c, n in peak.WORLD_LANGUAGES],
    }


@app.get("/api/auth/login")
def login(request: Request, app_login: int = 0):
    if not auth.is_configured():
        raise HTTPException(500, "Google login is not configured on the server (see README).")
    state = secrets.token_urlsafe(24)
    redir = auth.redirect_uri_for(request)
    request.session["oauth_state"] = state
    request.session["oauth_redirect_uri"] = redir
    request.session["oauth_purpose"] = "login"
    request.session["app_login"] = bool(app_login)
    return RedirectResponse(auth.build_auth_url(state, redir))


@app.get("/api/auth/connect-drive")
def connect_drive(request: Request, uid: str = Depends(current_user)):
    if not auth.is_configured():
        raise HTTPException(500, "Google OAuth is not configured on the server.")
    user = db.one("SELECT email FROM users WHERE id=?", (uid,))
    state = secrets.token_urlsafe(24)
    redir = auth.redirect_uri_for(request)
    request.session["oauth_state"] = state
    request.session["oauth_redirect_uri"] = redir
    request.session["oauth_purpose"] = "drive"
    return RedirectResponse(auth.build_drive_auth_url(state, redir, (user or {}).get("email")))


@app.get("/api/auth/callback")
def callback(request: Request, code: str = "", state: str = "", error: str = ""):
    purpose = request.session.pop("oauth_purpose", "login")
    if error:
        if purpose == "drive":
            return RedirectResponse(f"/settings?drive_error={error}")
        return RedirectResponse(f"/login?error={error}")
    if not state or state != request.session.pop("oauth_state", None):
        return RedirectResponse("/settings?drive_error=invalid_state" if purpose == "drive" else "/login?error=invalid_state")
    redir = request.session.pop("oauth_redirect_uri", None) or auth.redirect_uri_for(request)

    if purpose == "drive":
        uid = request.session.get("uid")
        if not uid:
            return RedirectResponse("/login?error=expired")
        try:
            tokens = auth.exchange_code(code, redir)
            auth.save_drive_tokens(uid, tokens)
            db.save_settings(uid, {"drive_backup": True})
            try:
                res = google_api.restore_state_from_drive(uid)
                if not res.get("restored"):
                    google_api.sync_state_to_drive(uid)
            except Exception as sync_err:
                log.warning("drive state restore/sync on connect failed: %s", sync_err)
        except Exception as e:
            log.error("drive connect failed: %s", e)
            return RedirectResponse("/settings?drive_error=drive_failed")
        return RedirectResponse("/settings?drive=connected")

    try:
        tokens = auth.exchange_code(code, redir)
        info = auth.fetch_userinfo(tokens["access_token"])
    except Exception as e:
        log.error("login failed: %s", e)
        return RedirectResponse("/login?error=login_failed")
    email = (info.get("email") or "").lower()
    if ALLOWED_EMAILS and email not in ALLOWED_EMAILS:
        return RedirectResponse("/login?error=not_allowed")
    uid = auth.save_login(tokens, info)
    try:
        google_api.refresh_channel(uid)
    except Exception as e:
        log.warning("channel lookup failed: %s", e)
    # Kick off initial trending scan & AI Brain learning automatically on first login
    if not db.one("SELECT id FROM candidates WHERE user_id=? LIMIT 1", (uid,)):
        _bg(scheduler.run_discovery, uid, user_id=uid, err_kind="error")
    if not db.one("SELECT id FROM memory WHERE user_id=? LIMIT 1", (uid,)):
        _bg(scheduler.run_learning, uid, user_id=uid, err_kind="learning_failed")
    if request.session.pop("app_login", False):
        return RedirectResponse(f"clipmind://auth?code={auth.create_login_code(uid)}")
    request.session["uid"] = uid
    return RedirectResponse("/")


@app.get("/api/auth/exchange")
def exchange(request: Request, code: str):
    uid = auth.consume_login_code(code)
    if not uid:
        return RedirectResponse("/login?error=expired")
    request.session["uid"] = uid
    return RedirectResponse("/")


@app.post("/api/auth/logout")
def logout(request: Request):
    request.session.clear()
    return {"ok": True}


@app.get("/api/me")
def me(uid: str = Depends(current_user)):
    u = db.one(
        "SELECT id,email,name,picture,channel_id,channel_title,channel_thumb,scopes,drive_refresh_token "
        "FROM users WHERE id=?",
        (uid,),
    )
    u["can_upload"] = "youtube.upload" in (u.pop("scopes") or "")
    u["drive_connected"] = bool(u.pop("drive_refresh_token", None))
    return u


@app.post("/api/channel/refresh")
def channel_refresh(uid: str = Depends(current_user)):
    try:
        ch = google_api.refresh_channel(uid)
    except Exception as e:
        raise HTTPException(400, str(e))
    return {"channel": ch}


TZ_ALIASES = {
    "Asia/Katmandu": "Asia/Kathmandu",
    "Asia/Calcutta": "Asia/Kolkata",
    "Asia/Saigon": "Asia/Ho_Chi_Minh",
}


# ================================================================== settings
@app.get("/api/settings")
def get_settings(uid: str = Depends(current_user)):
    s = db.get_settings(uid)
    for secret_key in db.SECRET_SETTING_KEYS:
        s[f"{secret_key}_set"] = bool(s.get(secret_key))
        s[secret_key] = ""
    return s


@app.put("/api/settings")
def put_settings(body: dict, uid: str = Depends(current_user)):
    data = {k: v for k, v in body.items() if k in DEFAULT_SETTINGS}
    for secret_key in db.SECRET_SETTING_KEYS:
        val = data.pop(secret_key, "")
        if val == "__clear__":
            data[secret_key] = ""
        elif val:
            data[secret_key] = str(val).strip()
    for tz_key in ("timezone", "audience_timezone"):
        if tz_key in data and data[tz_key] in TZ_ALIASES:
            data[tz_key] = TZ_ALIASES[data[tz_key]]
    for k in ("daily_videos", "clips_per_video", "daily_upload_limit", "clip_min_seconds", "clip_max_seconds",
              "min_views", "min_source_minutes", "max_source_minutes", "learning_hour"):
        if k in data:
            data[k] = int(data[k])
    if "daily_upload_limit" in data:
        data["daily_upload_limit"] = max(0, min(100, int(data["daily_upload_limit"])))
    if "min_gap_hours" in data:
        gap_val = max(1.0, min(24.0, float(data["min_gap_hours"])))
        data["min_gap_hours"] = int(gap_val) if gap_val.is_integer() else round(gap_val, 1)
    s = db.save_settings(uid, data)
    if s["clip_min_seconds"] >= s["clip_max_seconds"]:
        db.save_settings(uid, {"clip_min_seconds": max(5, s["clip_max_seconds"] - 10)})
    _bg(google_api.sync_state_to_drive, uid)
    if s.get("auto_upload"):
        _bg(scheduler.auto_publish_ready, uid, user_id=uid, err_kind="error")
    return get_settings(uid)


class TestProxyIn(BaseModel):
    kind: str = "download"
    proxy: str = ""


@app.post("/api/settings/test-proxy")
def test_proxy(body: TestProxyIn, uid: str = Depends(current_user)):
    kind = (body.kind or "download").strip().lower()
    if kind not in ("download", "upload"):
        raise HTTPException(400, "Proxy kind must be 'download' or 'upload'.")
    proxy_url = (body.proxy or "").strip()
    if not proxy_url:
        s = db.get_settings(uid)
        proxy_url = (s.get(f"{kind}_proxy") or "").strip()
    if not proxy_url:
        raise HTTPException(400, f"No {kind} proxy URL provided or saved yet.")
    try:
        return google_api.test_proxy(proxy_url)
    except Exception as e:
        raise HTTPException(400, str(e))


@app.post("/api/drive/sync")
def drive_sync(uid: str = Depends(current_user)):
    u = db.one("SELECT drive_refresh_token, drive_access_token FROM users WHERE id=?", (uid,))
    if not u or not (u.get("drive_refresh_token") or u.get("drive_access_token")):
        raise HTTPException(400, "Google Drive is not connected yet. Open Settings and connect Google Drive first.")
    try:
        restored = google_api.restore_state_from_drive(uid, merge_only=True)
        synced = google_api.sync_state_to_drive(uid)
    except Exception as e:
        raise HTTPException(400, f"Google Drive sync failed: {e}")
    hist_count = synced.get("history_count", 0)
    if restored.get("restored") and restored.get("restored_history", 0) > 0:
        msg = f"Merged cloud backup & synced {hist_count} clipped videos and settings to Google Drive."
    else:
        msg = f"Synced {hist_count} clipped videos and settings to Google Drive."
    db.log_activity(uid, "account", msg)
    return {"ok": True, "message": msg, "restored": restored, "synced": synced}


# ================================================================== history
@app.get("/api/history")
def clipped_history(uid: str = Depends(current_user)):
    return db.list_clipped_history(uid)


@app.delete("/api/history/{video_id}")
def delete_clipped_history(video_id: str, uid: str = Depends(current_user)):
    db.delete_clipped_history(uid, video_id)
    _bg(google_api.sync_state_to_drive, uid)
    return {"ok": True}


# ================================================================= dashboard
@app.get("/api/dashboard")
def dashboard(uid: str = Depends(current_user)):
    counts = {r["status"]: r["n"] for r in db.query(
        "SELECT status, COUNT(*) n FROM clips WHERE user_id=? GROUP BY status", (uid,))}
    views = 0
    likes = 0
    for r in db.query("SELECT stats FROM clips WHERE user_id=? AND stats IS NOT NULL", (uid,)):
        st = db.loads(r["stats"], {})
        views += st.get("views", 0)
        likes += st.get("likes", 0)
    mem = db.latest_memory(uid)
    return {
        "counts": counts,
        "total_views": views,
        "total_likes": likes,
        "candidates_new": db.one("SELECT COUNT(*) n FROM candidates WHERE user_id=? AND status='new'", (uid,))["n"],
        "active_jobs": db.query("SELECT * FROM jobs WHERE user_id=? AND status NOT IN ('done','failed') ORDER BY id", (uid,)),
        "upcoming": [_clip_out(c) for c in db.query(
            "SELECT * FROM clips WHERE user_id=? AND status='scheduled' ORDER BY publish_at LIMIT 5", (uid,))],
        "activity": db.query("SELECT * FROM activity WHERE user_id=? ORDER BY id DESC LIMIT 15", (uid,)),
        "brain": {"summary": mem.get("summary"), "day": mem.get("day", 0), "learned_at": mem.get("learned_at"),
                  "trending_topics": (mem.get("trending_topics") or [])[:8]},
        "settings": {k: v for k, v in db.get_settings(uid).items() if k not in db.SECRET_SETTING_KEYS},
    }


@app.get("/api/activity")
def activity(uid: str = Depends(current_user)):
    return db.query("SELECT * FROM activity WHERE user_id=? ORDER BY id DESC LIMIT 100", (uid,))


# ================================================================= discovery
@app.get("/api/discover/status")
def discover_status(uid: str = Depends(current_user)):
    return {"running": f"disc:{uid}" in scheduler._busy}


@app.post("/api/discover")
def discover(uid: str = Depends(current_user)):
    _bg(scheduler.run_discovery, uid, user_id=uid, err_kind="error")
    return {"started": True}


@app.get("/api/candidates")
def candidates(status: str = "new", uid: str = Depends(current_user)):
    return db.query("SELECT * FROM candidates WHERE user_id=? AND status=? ORDER BY score DESC LIMIT 100",
                    (uid, status))


@app.post("/api/candidates/{cid}/clip")
def clip_candidate(cid: int, uid: str = Depends(current_user)):
    c = db.one("SELECT * FROM candidates WHERE id=? AND user_id=?", (cid, uid))
    if not c:
        raise HTTPException(404)
    try:
        jid = pipeline.enqueue(uid, video_id=c["video_id"], title=c["title"], candidate_id=cid, trigger="manual")
    except pipeline.DuplicateVideoError as e:
        raise HTTPException(409, str(e))
    scheduler.wake_worker()
    return {"job_id": jid}


@app.post("/api/candidates/{cid}/dismiss")
def dismiss_candidate(cid: int, uid: str = Depends(current_user)):
    db.execute("UPDATE candidates SET status='dismissed' WHERE id=? AND user_id=?", (cid, uid))
    return {"ok": True}


class UrlIn(BaseModel):
    url: str


@app.post("/api/clip-url")
def clip_url(body: UrlIn, uid: str = Depends(current_user)):
    vid = media.extract_video_id(body.url.strip())
    if not vid:
        raise HTTPException(400, "That does not look like a YouTube link")
    try:
        jid = pipeline.enqueue(uid, video_id=vid, url=media.video_url(vid), trigger="manual")
    except pipeline.DuplicateVideoError as e:
        raise HTTPException(409, str(e))
    scheduler.wake_worker()
    return {"job_id": jid}


@app.post("/api/clip-upload")
async def clip_upload(file: UploadFile = File(...), uid: str = Depends(current_user)):
    """Upload any video file (MP4/MOV/MKV/WEBM) directly for AI clipping."""
    suffix = Path(file.filename or "video.mp4").suffix.lower()
    if suffix not in {".mp4", ".mov", ".mkv", ".webm", ".m4v"}:
        raise HTTPException(400, "Please upload an MP4, MOV, MKV, or WEBM video file.")
    up_dir = WORK_DIR / "uploads"
    up_dir.mkdir(parents=True, exist_ok=True)
    dest = up_dir / f"{uid}_{int(time.time())}_{secrets.token_hex(4)}{suffix}"
    size = 0
    with dest.open("wb") as out:
        while chunk := await file.read(1024 * 1024):
            size += len(chunk)
            if size > 250 * 1024 * 1024:
                out.close()
                dest.unlink(missing_ok=True)
                raise HTTPException(413, "Video too large (max 250 MB).")
            out.write(chunk)
    title = Path(file.filename or "Uploaded Video").stem[:100]
    jid = pipeline.enqueue(uid, url=f"local:{dest}", title=title, trigger="upload")
    scheduler.wake_worker()
    return {"job_id": jid}


# ====================================================================== jobs
@app.get("/api/jobs")
def jobs(uid: str = Depends(current_user)):
    return db.query("SELECT * FROM jobs WHERE user_id=? ORDER BY id DESC LIMIT 50", (uid,))


@app.post("/api/jobs/{jid}/retry")
def retry_job(jid: int, uid: str = Depends(current_user)):
    db.execute("UPDATE jobs SET status='queued', progress=0, error=NULL, message='Retrying' "
               "WHERE id=? AND user_id=? AND status='failed'", (jid, uid))
    scheduler.wake_worker()
    return {"ok": True}


@app.delete("/api/jobs/{jid}")
def delete_job(jid: int, uid: str = Depends(current_user)):
    db.execute("DELETE FROM jobs WHERE id=? AND user_id=? AND status IN ('queued','failed','done')", (jid, uid))
    return {"ok": True}


# ===================================================================== clips
def _clip_out(c: dict) -> dict:
    c = dict(c)
    c["hashtags"] = db.loads(c.get("hashtags"), [])
    c["style"] = db.loads(c.get("style"), {})
    c["stats"] = db.loads(c.get("stats"), None)
    c["video_url"] = f"/api/clips/{c['id']}/video"
    c["thumb_url"] = f"/api/clips/{c['id']}/thumb" if c.get("thumb_path") else None
    c.pop("file_path", None)
    c.pop("thumb_path", None)
    return c


def _own_clip(cid: int, uid: str) -> dict:
    c = db.one("SELECT * FROM clips WHERE id=? AND user_id=?", (cid, uid))
    if not c:
        raise HTTPException(404, "Clip not found")
    return c


@app.get("/api/clips")
def clips(status: str = "", uid: str = Depends(current_user)):
    if status:
        rows = db.query("SELECT * FROM clips WHERE user_id=? AND status=? ORDER BY id DESC LIMIT 200", (uid, status))
    else:
        rows = db.query("SELECT * FROM clips WHERE user_id=? ORDER BY id DESC LIMIT 200", (uid,))
    return [_clip_out(r) for r in rows]


@app.get("/api/clips/{cid}/video")
def clip_video(cid: int, uid: str = Depends(current_user)):
    c = _own_clip(cid, uid)
    try:
        p = pipeline.ensure_local_clip(c)
    except Exception:
        raise HTTPException(404, "Video file missing")
    return FileResponse(str(p), media_type="video/mp4")


@app.get("/api/clips/{cid}/thumb")
def clip_thumb(cid: int, uid: str = Depends(current_user)):
    c = _own_clip(cid, uid)
    if not c["thumb_path"] or not Path(c["thumb_path"]).exists():
        raise HTTPException(404)
    return FileResponse(c["thumb_path"], media_type="image/jpeg")


@app.patch("/api/clips/{cid}")
def edit_clip(cid: int, body: dict, uid: str = Depends(current_user)):
    _own_clip(cid, uid)
    fields = {k: body[k] for k in ("title", "description", "hashtags") if k in body}
    if "status" in body and body["status"] in ("ready", "rejected"):
        fields["status"] = body["status"]
    db.update("clips", cid, **fields)
    return _clip_out(_own_clip(cid, uid))


class PublishIn(BaseModel):
    when: str = "peak"


@app.post("/api/clips/publish-all")
def publish_all_ready(uid: str = Depends(current_user)):
    ready_cnt = db.one(
        "SELECT COUNT(*) n FROM clips WHERE user_id=? AND status='ready' AND youtube_id IS NULL",
        (uid,),
    )["n"]
    if ready_cnt > 0:
        db.execute(
            "UPDATE clips SET error=NULL WHERE user_id=? AND status='ready' AND youtube_id IS NULL",
            (uid,),
        )
        _bg(scheduler.auto_publish_ready, uid, True, user_id=uid, err_kind="error")
    return {"started": True, "queued": ready_cnt}


@app.post("/api/clips/{cid}/publish")
def publish(cid: int, body: PublishIn, uid: str = Depends(current_user)):
    _own_clip(cid, uid)
    try:
        return pipeline.publish_clip(cid, body.when)
    except Exception as e:
        err_str = str(e)
        low = err_str.lower()
        is_yt_limit = (
            "quotaexceeded" in low
            or "uploadlimitexceeded" in low
            or "exceeded the number of videos" in low
            or ("quota" in low and ("exceeded" in low or "limit" in low))
        )
        if not is_yt_limit:
            db.update("clips", cid, error=err_str[:500])
        raise HTTPException(400, err_str)


@app.post("/api/clips/{cid}/drive")
def to_drive(cid: int, uid: str = Depends(current_user)):
    _own_clip(cid, uid)
    try:
        return {"drive_file_id": pipeline.backup_to_drive(cid)}
    except Exception as e:
        raise HTTPException(400, str(e))


@app.delete("/api/clips/{cid}")
def delete_clip(cid: int, uid: str = Depends(current_user)):
    c = _own_clip(cid, uid)
    for p in (c["file_path"], c["thumb_path"]):
        if p:
            Path(p).unlink(missing_ok=True)
    db.execute("DELETE FROM clips WHERE id=?", (cid,))
    return {"ok": True}


# ================================================================== schedule
@app.get("/api/schedule")
def schedule(uid: str = Depends(current_user)):
    s = db.get_settings(uid)
    try:
        nxt = peak.next_slot(uid).isoformat()
    except Exception:
        nxt = None
    return {
        "region": s.get("region") or "US",
        "user_timezone": s.get("timezone") or "UTC",
        "audience_timezone": str(peak.audience_tz(s)),
        "next_peak": nxt,
        "heatmap": peak.heatmap(uid),
        "scheduled": [_clip_out(c) for c in db.query(
            "SELECT * FROM clips WHERE user_id=? AND status='scheduled' ORDER BY publish_at", (uid,))],
        "published": [_clip_out(c) for c in db.query(
            "SELECT * FROM clips WHERE user_id=? AND status='published' ORDER BY publish_at DESC LIMIT 30", (uid,))],
    }


# ================================================================== learning
@app.get("/api/learning")
def learning(uid: str = Depends(current_user)):
    rows = db.query("SELECT * FROM memory WHERE user_id=? ORDER BY id DESC LIMIT 30", (uid,))
    out = []
    for r in rows:
        out.append({"id": r["id"], "created_at": r["created_at"], "data": db.loads(r["data"], {}),
                    "sources": db.loads(r["sources"], [])})
    last_err = db.one(
        "SELECT message, created_at FROM activity WHERE user_id=? AND kind='learning_failed' ORDER BY id DESC LIMIT 1",
        (uid,),
    )
    latest_ok = out[0]["created_at"] if out else 0
    err_msg = last_err["message"] if (last_err and last_err["created_at"] > latest_ok) else None
    return {"history": out, "running": f"learn:{uid}" in scheduler._busy, "last_error": err_msg}


@app.post("/api/learning/run")
def learning_run(uid: str = Depends(current_user)):
    _bg(scheduler.run_learning, uid, user_id=uid, err_kind="learning_failed")
    return {"started": True}


# ====================================================================== chat
class ChatIn(BaseModel):
    message: str


@app.get("/api/chat")
def chat_history(uid: str = Depends(current_user)):
    return db.query("SELECT * FROM chat WHERE user_id=? ORDER BY id DESC LIMIT 60", (uid,))[::-1]


@app.post("/api/chat")
def chat(body: ChatIn, uid: str = Depends(current_user)):
    try:
        return {"reply": assistant.chat(uid, body.message[:4000])}
    except Exception as e:
        raise HTTPException(400, f"AI error: {e}")


@app.delete("/api/chat")
def chat_clear(uid: str = Depends(current_user)):
    db.execute("DELETE FROM chat WHERE user_id=?", (uid,))
    return {"ok": True}


# ============================================================ website (SPA)
@app.exception_handler(404)
async def spa_fallback(request: Request, exc):
    if request.url.path.startswith("/api/") or not (WEB_DIST / "index.html").exists():
        detail = getattr(exc, "detail", "Not found")
        return JSONResponse({"detail": detail}, status_code=404)
    return FileResponse(WEB_DIST / "index.html")


if WEB_DIST.exists():
    app.mount("/", StaticFiles(directory=WEB_DIST, html=True), name="web")
