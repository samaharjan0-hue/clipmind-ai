"""Smoke and integration tests for ClipMind AI backend."""
from __future__ import annotations

import json
import os
import tempfile
import time
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock

from fastapi.testclient import TestClient

from app import assistant, auth, config, db, google_api, media, peak, pipeline, render, scheduler, styles
from app.main import app, current_user


class ClipMindCoreTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        db.init_db()

    def test_settings_auto_and_manual_modes(self) -> None:
        uid = "test_user_modes"
        s = db.save_settings(uid, {"mode": "manual", "clips_per_video": 4, "drive_backup": True})
        self.assertEqual(s["mode"], "manual")
        self.assertEqual(s["clips_per_video"], 4)
        self.assertTrue(s["drive_backup"])

        s2 = db.save_settings(uid, {"mode": "auto"})
        self.assertEqual(s2["mode"], "auto")

    def test_unique_styles_and_ass_subtitles(self) -> None:
        uid = "test_user_styles"
        seen = set()
        for _ in range(10):
            st, sig = styles.choose_style(uid, "intense", ["Arial"], "short")
            self.assertIn("palette", st)
            self.assertIn("animation", st)
            seen.add(sig)
        self.assertGreaterEqual(len(seen), 5)

        words = [
            {"w": "Watch", "s": 0.1, "e": 0.4},
            {"w": "this", "s": 0.45, "e": 0.7},
            {"w": "amazing", "s": 0.75, "e": 1.2},
            {"w": "clip!", "s": 1.25, "e": 1.7},
        ]
        st, _ = styles.choose_style(uid, "funny", ["Arial"], "short")
        with tempfile.TemporaryDirectory() as tmp:
            ass_path = Path(tmp) / "test.ass"
            styles.build_ass(words, st, "WAIT FOR IT", "Test Title", 2.0, 1080, 1920, ass_path)
            txt = ass_path.read_text(encoding="utf-8")
            self.assertIn("[Events]", txt)
            self.assertIn("Dialogue:", txt)

    def test_peak_scheduler_and_heatmap(self) -> None:
        uid = "test_user_peak"
        db.save_settings(uid, {"region": "US", "daily_upload_limit": 3, "min_gap_hours": 3})
        hm = peak.heatmap(uid)
        self.assertEqual(len(hm), 7)
        self.assertEqual(len(hm[0]), 24)
        slot = peak.next_slot(uid)
        self.assertIsNotNone(slot.tzinfo)

    def test_ffmpeg_render_pipeline(self) -> None:
        """Render a tiny 2-second test clip with animated subtitles & clean audio."""
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            src = tmp_dir / "src.mp4"
            out = tmp_dir / "out.mp4"
            # Generate 2s synthetic video + sine wave audio
            media.run_ffmpeg([
                "-f", "lavfi", "-i", "testsrc=duration=2:size=640x360:rate=30",
                "-f", "lavfi", "-i", "sine=frequency=440:duration=2",
                "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac",
                str(src),
            ])
            words = [
                {"w": "Hello", "s": 0.1, "e": 0.6},
                {"w": "ClipMind", "s": 0.7, "e": 1.4},
                {"w": "AI!", "s": 1.45, "e": 1.9},
            ]
            st, _ = styles.choose_style("test_render", "inspiring", ["Arial"], "short")
            clip = {"start": 0.0, "end": 2.0, "title": "Test Render", "hook": "TEST HOOK"}
            render.render_clip(src, clip, words, st, "short", tmp_dir, out, 1)
            self.assertTrue(out.exists())
            self.assertGreater(os.path.getsize(out), 10_000)

    def test_fastapi_routes_and_spa(self) -> None:
        client = TestClient(app)
        r = client.get("/api/health")
        self.assertEqual(r.status_code, 200)
        self.assertTrue(r.json()["ok"])

        cfg = client.get("/api/config")
        self.assertEqual(cfg.status_code, 200)
        self.assertIn("redirect_uri", cfg.json())

        me = client.get("/api/me")
        self.assertEqual(me.status_code, 401)

        root = client.get("/")
        self.assertEqual(root.status_code, 200)
        self.assertIn("ClipMind AI", root.text)

        hist_spa = client.get("/history")
        self.assertEqual(hist_spa.status_code, 200)
        self.assertIn("ClipMind AI", hist_spa.text)

    def test_worldwide_features(self) -> None:
        client = TestClient(app)
        # 1) Global regions & languages metadata
        meta = client.get("/api/meta/world")
        self.assertEqual(meta.status_code, 200)
        body = meta.json()
        self.assertGreaterEqual(len(body["regions"]), 50)
        self.assertTrue(any(r["code"] == "GLOBAL" for r in body["regions"]))
        self.assertGreaterEqual(len(body["languages"]), 20)

        # 2) Reverse-proxy HTTPS redirect URI auto-detection (Render / Railway / Fly / Cloudflare)
        cfg = client.get(
            "/api/config",
            headers={"x-forwarded-proto": "https", "x-forwarded-host": "clipmind.example.com"},
        )
        self.assertEqual(cfg.status_code, 200)
        self.assertEqual(cfg.json()["redirect_uri"], "https://clipmind.example.com/api/auth/callback")

        # 3) Non-Latin Unicode subtitle script auto-selection (Nepali/Hindi, Japanese, Arabic)
        f_dev, up_dev = styles._pick_script_font([{"w": "नमस्ते", "s": 0, "e": 1}], "Bebas Neue")
        self.assertEqual(f_dev, "Noto Sans Devanagari")
        self.assertFalse(up_dev)

        f_jp, up_jp = styles._pick_script_font([{"w": "こんにちは", "s": 0, "e": 1}], "Anton")
        self.assertEqual(f_jp, "Noto Sans")
        self.assertFalse(up_jp)

        # 4) GLOBAL region peak timezone fallback
        tz = peak.audience_tz({"region": "GLOBAL", "timezone": "Asia/Tokyo"})
        self.assertEqual(str(tz), "Asia/Tokyo")

        # 5) OAuth scopes must NEVER mix YouTube and Drive in the same auth request
        login_url = auth.build_auth_url("st1", "https://clipmind.example.com/api/auth/callback")
        self.assertIn("youtube.upload", login_url)
        self.assertNotIn("drive.file", login_url)
        self.assertNotIn("include_granted_scopes", login_url)

        drive_url = auth.build_drive_auth_url("st2", "https://clipmind.example.com/api/auth/callback", "a@b.com")
        self.assertIn("drive.file", drive_url)
        self.assertNotIn("youtube.", drive_url)
        self.assertNotIn("include_granted_scopes", drive_url)

    def test_nepal_default_audience_timezone_and_no_duplicate_clipping(self) -> None:
        # Default Peak-Time audience timezone is Nepal (Asia/Kathmandu)
        self.assertEqual(config.DEFAULT_SETTINGS["audience_timezone"], "Asia/Kathmandu")
        self.assertEqual(str(peak.audience_tz(config.DEFAULT_SETTINGS)), "Asia/Kathmandu")

        # Never clip the same video again under the same Gmail account
        uid = "test_user_dedup"
        vid = "dQw4w9WgXcQ"
        db.mark_video_clipped(uid, vid, "Already Clipped Video")
        self.assertTrue(db.is_video_already_clipped(uid, vid))
        with self.assertRaises(pipeline.DuplicateVideoError):
            pipeline.enqueue(uid, video_id=vid, title="Already Clipped Video", trigger="manual")

    def _ensure_user(self, uid: str, email: str = "test@example.com") -> None:
        now = time.time()
        db.execute(
            "INSERT OR REPLACE INTO users(id, email, name, created_at) VALUES(?,?,?,?)",
            (uid, email, "Test User", now),
        )

    def test_clipped_history_api_upsert_and_allow_reclip(self) -> None:
        uid = "test_user_history_api"
        self._ensure_user(uid, "history@example.com")
        vid1 = "abc123XYZ01"
        vid2 = "def456UVW02"

        # First mark with full metadata
        db.mark_video_clipped(
            uid,
            vid1,
            title="Nepal Podcast Ep 1",
            channel_title="Kathmandu Talks",
            thumbnail="https://i.ytimg.com/vi/abc123XYZ01/hqdefault.jpg",
            clip_count=3,
        )
        # Second upsert adds first YouTube Short ID without losing metadata
        db.mark_video_clipped(uid, vid1, youtube_id="short_yt_001")
        # Duplicate youtube_id is deduplicated; second unique ID increments uploaded_count
        db.mark_video_clipped(uid, vid1, youtube_id="short_yt_001")
        db.mark_video_clipped(uid, vid1, youtube_id="short_yt_002")

        time.sleep(0.02)
        db.mark_video_clipped(uid, vid2, title="Second Video", channel_title="Nepal Tech", clip_count=2)

        self.assertTrue(db.is_video_already_clipped(uid, vid1))
        with self.assertRaises(pipeline.DuplicateVideoError):
            pipeline.enqueue(uid, video_id=vid1, title="Nepal Podcast Ep 1", trigger="manual")

        client = TestClient(app)
        app.dependency_overrides[current_user] = lambda: uid
        try:
            res = client.get("/api/history")
            self.assertEqual(res.status_code, 200)
            items = res.json()
            self.assertEqual(len(items), 2)
            # Newest-first ordering
            self.assertEqual(items[0]["video_id"], vid2)
            self.assertEqual(items[1]["video_id"], vid1)

            row1 = items[1]
            self.assertEqual(row1["title"], "Nepal Podcast Ep 1")
            self.assertEqual(row1["channel_title"], "Kathmandu Talks")
            self.assertEqual(row1["thumbnail"], "https://i.ytimg.com/vi/abc123XYZ01/hqdefault.jpg")
            self.assertEqual(row1["clip_count"], 3)
            self.assertEqual(row1["uploaded_count"], 2)
            self.assertEqual(row1["youtube_ids"], ["short_yt_001", "short_yt_002"])
            self.assertGreater(row1["created_at"], 0)
            self.assertGreaterEqual(row1["updated_at"], row1["created_at"])

            # Delete from history -> Allow Re-clip
            del_res = client.delete(f"/api/history/{vid1}")
            self.assertEqual(del_res.status_code, 200)
            self.assertEqual(del_res.json(), {"ok": True})
            self.assertFalse(db.is_video_already_clipped(uid, vid1))

            after = client.get("/api/history").json()
            self.assertEqual([x["video_id"] for x in after], [vid2])

            # Enqueue now succeeds after Allow Re-clip
            jid = pipeline.enqueue(uid, video_id=vid1, title="Nepal Podcast Ep 1", trigger="manual")
            self.assertIsInstance(jid, int)
        finally:
            app.dependency_overrides.pop(current_user, None)

    def test_export_import_user_state_survives_db_wipe(self) -> None:
        uid = "test_user_state_roundtrip"
        self._ensure_user(uid, "roundtrip@example.com")

        # 1) Populate settings (mix of non-secrets, populated secrets, and empty secrets)
        db.save_settings(
            uid,
            {
                "mode": "auto",
                "daily_videos": 4,
                "daily_upload_limit": 9,
                "min_gap_hours": 2,
                "audience_timezone": "Asia/Kathmandu",
                "download_proxy": "http://dluser:dlpass@10.0.0.1:8080",
                "upload_proxy": "socks5://10.0.0.2:1080",
                "gemini_api_key": "",
                "youtube_cookies": "",
            },
        )
        # 2) Populate clipped_history
        db.mark_video_clipped(
            uid,
            "vidPersist1",
            title="Persisted Video",
            channel_title="Creator NP",
            clip_count=3,
            youtube_id="ytShort999",
        )
        # 3) Populate AI Brain memory
        mem_payload = {"day": 7, "summary": "Nepal comedy hooks perform best at 8 PM NPT", "trending_topics": ["nepal", "tech"]}
        db.execute(
            "INSERT INTO memory(user_id, data, sources, created_at) VALUES(?,?,?,?)",
            (uid, json.dumps(mem_payload), json.dumps(["https://example.com"]), 1700000500.0),
        )
        # 4) Populate peak-time slot_stats
        db.execute(
            "INSERT INTO slot_stats(user_id, slot, posts, score_sum) VALUES(?,?,?,?)",
            (uid, 5 * 24 + 20, 4, 3800.0),
        )

        exported = db.export_user_state(uid)
        # Empty secrets are excluded; populated secrets & state are exported
        self.assertNotIn("gemini_api_key", exported["settings"])
        self.assertNotIn("youtube_cookies", exported["settings"])
        self.assertEqual(exported["settings"]["download_proxy"], "http://dluser:dlpass@10.0.0.1:8080")
        self.assertEqual(exported["settings"]["upload_proxy"], "socks5://10.0.0.2:1080")
        serialized = json.dumps(exported)

        # Simulate Render ephemeral disk wipe / fresh DB restart
        for table in ("settings", "clipped_history", "memory", "slot_stats"):
            db.execute(f"DELETE FROM {table} WHERE user_id=?", (uid,))
        self.assertFalse(db.is_video_already_clipped(uid, "vidPersist1"))
        self.assertEqual(db.list_clipped_history(uid), [])
        self.assertEqual(db.latest_memory(uid), {})
        self.assertEqual(db.query("SELECT * FROM slot_stats WHERE user_id=?", (uid,)), [])

        # Restore from exported JSON
        summary = db.import_user_state(uid, json.loads(serialized))
        self.assertTrue(summary["restored_settings"])
        self.assertEqual(summary["restored_history"], 1)
        self.assertTrue(summary["restored_memory"])
        self.assertEqual(summary["restored_slots"], 1)

        # Verify every component survived the wipe
        restored_s = db.get_settings(uid)
        self.assertEqual(restored_s["daily_upload_limit"], 9)
        self.assertEqual(restored_s["daily_videos"], 4)
        self.assertEqual(restored_s["audience_timezone"], "Asia/Kathmandu")
        self.assertEqual(restored_s["download_proxy"], "http://dluser:dlpass@10.0.0.1:8080")
        self.assertEqual(restored_s["upload_proxy"], "socks5://10.0.0.2:1080")

        self.assertTrue(db.is_video_already_clipped(uid, "vidPersist1"))
        hist = db.list_clipped_history(uid)
        self.assertEqual(len(hist), 1)
        self.assertEqual(hist[0]["title"], "Persisted Video")
        self.assertEqual(hist[0]["channel_title"], "Creator NP")
        self.assertEqual(hist[0]["clip_count"], 3)
        self.assertEqual(hist[0]["uploaded_count"], 1)
        self.assertEqual(hist[0]["youtube_ids"], ["ytShort999"])

        restored_mem = db.latest_memory(uid)
        self.assertEqual(restored_mem["day"], 7)
        self.assertIn("Nepal comedy hooks", restored_mem["summary"])

        restored_slots = db.query("SELECT slot, posts, score_sum FROM slot_stats WHERE user_id=?", (uid,))
        self.assertEqual(len(restored_slots), 1)
        self.assertEqual(restored_slots[0]["slot"], 5 * 24 + 20)
        self.assertEqual(restored_slots[0]["posts"], 4)
        self.assertAlmostEqual(restored_slots[0]["score_sum"], 3800.0)

    def test_proxy_wiring_and_secret_masking(self) -> None:
        uid = "test_user_proxies"
        self._ensure_user(uid, "proxy@example.com")

        # 1) media._yt_base_opts proxy resolution (explicit arg vs DOWNLOAD_PROXY env vs none)
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            with mock.patch.dict(os.environ, {"DOWNLOAD_PROXY": ""}, clear=False):
                opts_none = media._yt_base_opts(None, tmp_dir, proxy=None)
                self.assertNotIn("proxy", opts_none)

                opts_explicit = media._yt_base_opts(None, tmp_dir, proxy="socks5://127.0.0.1:1080")
                self.assertEqual(opts_explicit["proxy"], "socks5://127.0.0.1:1080")

            with mock.patch.dict(os.environ, {"DOWNLOAD_PROXY": "http://envproxy:3128"}, clear=False):
                opts_env = media._yt_base_opts(None, tmp_dir, proxy=None)
                self.assertEqual(opts_env["proxy"], "http://envproxy:3128")
                opts_override = media._yt_base_opts(None, tmp_dir, proxy="https://user-proxy:8443")
                self.assertEqual(opts_override["proxy"], "https://user-proxy:8443")

        # 2) Secret masking in PUT/GET /api/settings and GET /api/dashboard
        secret_dl = "http://dl_user:superSecretDL@proxy-dl.internal:8080"
        secret_ul = "socks5://ul_user:superSecretUL@proxy-ul.internal:1080"
        secret_gem = "AIzaSySecretKeyTestValue12345"
        secret_ck = "# Netscape HTTP Cookie File\n.youtube.com\tTRUE\t/\tTRUE\t0\tSID\tsecretCookieVal"

        client = TestClient(app)
        app.dependency_overrides[current_user] = lambda: uid
        try:
            put_res = client.put(
                "/api/settings",
                json={
                    "download_proxy": secret_dl,
                    "upload_proxy": secret_ul,
                    "gemini_api_key": secret_gem,
                    "youtube_cookies": secret_ck,
                },
            )
            self.assertEqual(put_res.status_code, 200)
            for resp in (put_res, client.get("/api/settings")):
                self.assertEqual(resp.status_code, 200)
                body = resp.json()
                raw_text = resp.text
                for key, secret_val in (
                    ("download_proxy", secret_dl),
                    ("upload_proxy", secret_ul),
                    ("gemini_api_key", secret_gem),
                    ("youtube_cookies", secret_ck),
                ):
                    self.assertEqual(body[key], "")
                    self.assertTrue(body[f"{key}_set"])
                    self.assertNotIn(secret_val, raw_text)
                    self.assertNotIn("superSecret", raw_text)

            dash = client.get("/api/dashboard")
            self.assertEqual(dash.status_code, 200)
            dash_settings = dash.json()["settings"]
            for key in ("download_proxy", "upload_proxy", "gemini_api_key", "youtube_cookies"):
                self.assertNotIn(key, dash_settings)
            self.assertNotIn("superSecret", dash.text)
            self.assertNotIn(secret_gem, dash.text)
            self.assertNotIn("secretCookieVal", dash.text)

            # Gemini Assistant context must also never leak secrets
            ctx = assistant._context(uid)
            for secret_val in (secret_dl, secret_ul, secret_gem, "secretCookieVal", "superSecret"):
                self.assertNotIn(secret_val, ctx)

            # Omitting secrets in PUT preserves saved values
            keep_res = client.put("/api/settings", json={"daily_upload_limit": 8})
            self.assertEqual(keep_res.status_code, 200)
            self.assertTrue(keep_res.json()["download_proxy_set"])
            self.assertTrue(keep_res.json()["upload_proxy_set"])

            # Mocked POST /api/settings/test-proxy uses saved proxy when proxy=""
            with mock.patch("app.google_api.test_proxy", return_value={"ok": True, "ip": "203.0.113.42"}) as m_tp:
                tp_res = client.post("/api/settings/test-proxy", json={"kind": "download", "proxy": ""})
                self.assertEqual(tp_res.status_code, 200)
                self.assertEqual(tp_res.json(), {"ok": True, "ip": "203.0.113.42"})
                m_tp.assert_called_once_with(secret_dl)

                tp_ul = client.post("/api/settings/test-proxy", json={"kind": "upload", "proxy": ""})
                self.assertEqual(tp_ul.status_code, 200)
                self.assertEqual(m_tp.call_args_list[-1].args[0], secret_ul)

            # Invalid proxy scheme returns HTTP 400
            bad_tp = client.post("/api/settings/test-proxy", json={"kind": "download", "proxy": "ftp://invalid:21"})
            self.assertEqual(bad_tp.status_code, 400)

            # Credential redaction helper never exposes user:pass@
            sanitized = google_api._sanitize_proxy_err("ConnectError to http://alice:topsecret@1.2.3.4:8080 failed")
            self.assertNotIn("topsecret", sanitized)
            self.assertIn("://***@", sanitized)

            # Upload proxy wiring in google_api.upload_video (mocked httpx.Client, no external network)
            captured_kwargs: dict = {}

            class _FakeResp:
                def __init__(self, status_code: int, headers: dict | None = None, payload: dict | None = None):
                    self.status_code = status_code
                    self.headers = headers or {}
                    self._payload = payload or {}
                    self.text = json.dumps(self._payload)
                    self.content = self.text.encode("utf-8")

                def json(self) -> dict:
                    return self._payload

            class _FakeClient:
                def __init__(self, **kwargs):
                    captured_kwargs.update(kwargs)

                def __enter__(self):
                    return self

                def __exit__(self, *exc):
                    return False

                def post(self, *args, **kwargs):
                    return _FakeResp(200, headers={"Location": "https://upload.example/session1"})

                def put(self, *args, **kwargs):
                    return _FakeResp(200, payload={"id": "ytUploadedId42"})

            with tempfile.NamedTemporaryFile(suffix=".mp4", delete=False) as tf:
                tf.write(b"fake-mp4-bytes")
                tmp_mp4 = tf.name
            try:
                with mock.patch("app.google_api._headers", return_value={"Authorization": "Bearer test"}), \
                     mock.patch("app.google_api.httpx.Client", _FakeClient):
                    yt_id = google_api.upload_video(uid, tmp_mp4, "Test Short", "Desc", ["nepal"], None)
                self.assertEqual(yt_id, "ytUploadedId42")
                self.assertEqual(captured_kwargs.get("proxy"), secret_ul)
            finally:
                os.unlink(tmp_mp4)

            # Clearing a proxy with "__clear__" unsets it
            clr = client.put("/api/settings", json={"download_proxy": "__clear__", "upload_proxy": "__clear__"})
            self.assertEqual(clr.status_code, 200)
            self.assertFalse(clr.json()["download_proxy_set"])
            self.assertFalse(clr.json()["upload_proxy_set"])

            # POST /api/drive/sync returns 400 cleanly when Drive is not connected
            no_drive = client.post("/api/drive/sync")
            self.assertEqual(no_drive.status_code, 400)
        finally:
            app.dependency_overrides.pop(current_user, None)

    def test_nepal_peak_scheduler_sustains_8_uploads_in_24_hours(self) -> None:
        uid = "test_user_nepal_8_day"
        self._ensure_user(uid, "nepal8@example.com")
        db.save_settings(
            uid,
            {
                "region": "NP",
                "timezone": "Asia/Kathmandu",
                "audience_timezone": "Asia/Kathmandu",
                "daily_upload_limit": 8,
                "min_gap_hours": 2,
            },
        )
        self.assertEqual(str(peak.audience_tz(db.get_settings(uid))), "Asia/Kathmandu")
        start_now = datetime.now(timezone.utc)
        scheduled: list[datetime] = []
        for i in range(8):
            slot = peak.next_slot(uid)
            self.assertEqual(slot.tzinfo, timezone.utc)
            scheduled.append(slot)
            db.execute(
                "INSERT INTO clips(user_id, title, status, publish_at, created_at) VALUES(?,?,?,?,?)",
                (uid, f"Nepal Short #{i + 1}", "scheduled", slot.strftime("%Y-%m-%dT%H:%M:%S.000Z"), time.time()),
            )

        scheduled_utc = sorted(s.astimezone(timezone.utc) for s in scheduled)
        # All 8 uploads land within ~24h (never pushed days out)
        total_span_hours = (scheduled_utc[-1] - scheduled_utc[0]).total_seconds() / 3600.0
        hours_from_now = (scheduled_utc[-1] - start_now).total_seconds() / 3600.0
        self.assertLessEqual(total_span_hours, 24.0, f"8 slots spanned {total_span_hours:.2f}h (> 24h)")
        self.assertLessEqual(hours_from_now, 24.5, f"8th slot pushed to +{hours_from_now:.2f}h from now")

        # Every consecutive pair respects >= 2.0h gap (no overlapping slots)
        for a, b in zip(scheduled_utc, scheduled_utc[1:]):
            gap_hours = (b - a).total_seconds() / 3600.0
            self.assertGreaterEqual(gap_hours, 2.0, f"Overlap/short gap detected: {gap_hours:.2f}h between {a} and {b}")

        # Verify YouTube quota error detector catches quotaExceeded cleanly
        self.assertTrue(scheduler._is_quota_error("Google API 403: quotaExceeded - The request cannot be completed"))
        self.assertTrue(scheduler._is_quota_error("uploadLimitExceeded: user has exceeded the number of videos"))
        self.assertFalse(scheduler._is_quota_error("Temporary network timeout"))

    def test_auto_publish_ready_and_publish_all_endpoint(self) -> None:
        # 1) Hands-free auto_upload defaults to True
        self.assertTrue(config.DEFAULT_SETTINGS["auto_upload"])

        uid = "test_user_autopub"
        self._ensure_user(uid, "autopub@example.com")
        db.update("users", uid, channel_id="UC_TEST_NEPAL_123")
        db.save_settings(
            uid,
            {
                "region": "NP",
                "timezone": "Asia/Kathmandu",
                "audience_timezone": "Asia/Kathmandu",
                "auto_upload": True,
                "daily_upload_limit": 2,
                "min_gap_hours": 2,
            },
        )

        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            clip_ids: list[int] = []
            for idx, score in enumerate((95, 88, 72), start=1):
                mp4 = tmp_dir / f"clip_{idx}.mp4"
                mp4.write_bytes(b"fake-mp4-content")
                cid = db.execute(
                    "INSERT INTO clips(user_id, video_id, source_title, title, description, hashtags, "
                    "viral_score, file_path, status, created_at) VALUES(?,?,?,?,?,?,?,?,?,?)",
                    (
                        uid,
                        f"srcVid0000{idx}",
                        f"Source Video {idx}",
                        f"Viral Short #{idx}",
                        "Auto description",
                        json.dumps(["nepal", "shorts"]),
                        score,
                        str(mp4),
                        "ready",
                        time.time(),
                    ),
                )
                clip_ids.append(cid)

            # Mark the lowest-score clip with a transient error to test force=False vs force=True
            db.update("clips", clip_ids[2], error="transient network glitch")

            uploaded_calls: list[dict] = []

            def _fake_upload(u_id, path, title, desc, tags, publish_at, made_for_kids=False, category_id="22"):
                uploaded_calls.append({"uid": u_id, "title": title, "publish_at": publish_at})
                return f"yt_sched_{len(uploaded_calls)}"

            now_utc = datetime.now(timezone.utc)
            with mock.patch("app.google_api.upload_video", side_effect=_fake_upload), \
                 mock.patch("app.google_api.sync_state_to_drive", return_value={"synced": False}):
                res = scheduler.auto_publish_ready(uid, force=False)

            self.assertEqual(res["published"], 2)
            self.assertEqual(res["failed"], 0)
            self.assertEqual(len(uploaded_calls), 2)
            # Highest viral_score clips uploaded first, respecting daily_upload_limit=2
            self.assertEqual([c["title"] for c in uploaded_calls], ["Viral Short #1", "Viral Short #2"])

            for cid, call in zip(clip_ids[:2], uploaded_calls):
                row = db.one("SELECT status, youtube_id, publish_at FROM clips WHERE id=?", (cid,))
                self.assertEqual(row["status"], "scheduled")
                self.assertIsNotNone(row["youtube_id"])
                self.assertTrue(call["publish_at"].endswith(".000Z"))
                dt = datetime.fromisoformat(call["publish_at"].replace("Z", "+00:00"))
                # Must be at least 25+ minutes in the future so YouTube never rejects publishAt
                self.assertGreaterEqual((dt - now_utc).total_seconds(), 25 * 60)

            # Third clip was left ready because daily_upload_limit=2 was reached
            third = db.one("SELECT status, youtube_id, error FROM clips WHERE id=?", (clip_ids[2],))
            self.assertEqual(third["status"], "ready")
            self.assertIsNone(third["youtube_id"])
            self.assertEqual(third["error"], "transient network glitch")

            # 2) POST /api/clips/publish-all clears transient error, queues ready clips, and calls auto_publish_ready
            client = TestClient(app)
            app.dependency_overrides[current_user] = lambda: uid
            try:
                with mock.patch("app.main._bg") as mock_bg:
                    resp = client.post("/api/clips/publish-all")
                self.assertEqual(resp.status_code, 200)
                self.assertEqual(resp.json(), {"started": True, "queued": 1})
                # Error cleared on remaining ready clip
                third_after = db.one("SELECT error FROM clips WHERE id=?", (clip_ids[2],))
                self.assertIsNone(third_after["error"])
                mock_bg.assert_called_once()
                self.assertIs(mock_bg.call_args.args[0], scheduler.auto_publish_ready)
                self.assertEqual(mock_bg.call_args.args[1], uid)
                self.assertTrue(mock_bg.call_args.args[2])
            finally:
                app.dependency_overrides.pop(current_user, None)

    def test_unlimited_upload_limit_and_youtube_channel_cap_recovery(self) -> None:
        # 1) Default daily_upload_limit is 0 (Unlimited)
        self.assertEqual(config.DEFAULT_SETTINGS["daily_upload_limit"], 0)
        self.assertTrue(
            scheduler._is_quota_error("Google API 400: The user has exceeded the number of videos they may upload.")
        )

        # 2) Unlimited (daily_upload_limit=0) works cleanly in PUT /api/settings, peak.next_slot, and auto_publish_ready
        uid = "test_user_unlimited_cap"
        self._ensure_user(uid, "unlimited@example.com")
        db.update("users", uid, channel_id="UC_UNLIMITED_NP")

        client = TestClient(app)
        app.dependency_overrides[current_user] = lambda: uid
        try:
            with mock.patch("app.main._bg"):
                put_res = client.put(
                    "/api/settings",
                    json={
                        "region": "NP",
                        "timezone": "Asia/Kathmandu",
                        "audience_timezone": "Asia/Kathmandu",
                        "auto_upload": True,
                        "daily_upload_limit": 0,
                        "min_gap_hours": 1.5,
                    },
                )
            self.assertEqual(put_res.status_code, 200)
            self.assertEqual(put_res.json()["daily_upload_limit"], 0)
        finally:
            app.dependency_overrides.pop(current_user, None)

        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            # Schedule 10 ready clips with daily_upload_limit=0 (no artificial cap, paced by min_gap_hours=1.5)
            cids: list[int] = []
            for idx in range(1, 6):
                mp4 = tmp_dir / f"unlim_{idx}.mp4"
                mp4.write_bytes(b"fake-mp4-bytes")
                cids.append(
                    db.execute(
                        "INSERT INTO clips(user_id, video_id, source_title, title, description, hashtags, "
                        "viral_score, file_path, status, created_at) VALUES(?,?,?,?,?,?,?,?,?,?)",
                        (
                            uid,
                            f"unlimVid00{idx}",
                            f"Unlimited Source {idx}",
                            f"Unlimited Short #{idx}",
                            "Desc",
                            json.dumps(["nepal"]),
                            100 - idx,
                            str(mp4),
                            "ready",
                            time.time(),
                        ),
                    )
                )

            slots_seen: list[datetime] = []

            def _fake_upload(u_id, path, title, desc, tags, publish_at, made_for_kids=False, category_id="22"):
                slots_seen.append(datetime.fromisoformat(publish_at.replace("Z", "+00:00")))
                return f"yt_unlim_{len(slots_seen)}"

            with mock.patch("app.google_api.upload_video", side_effect=_fake_upload), \
                 mock.patch("app.google_api.sync_state_to_drive", return_value={"synced": False}):
                res = scheduler.auto_publish_ready(uid, force=False)

            self.assertEqual(res["published"], 5)
            self.assertEqual(res["failed"], 0)
            self.assertFalse(res["quota_exceeded"])
            slots_sorted = sorted(slots_seen)
            for a, b in zip(slots_sorted, slots_sorted[1:]):
                self.assertGreaterEqual((b - a).total_seconds(), 1.5 * 3600)

            # 3) YouTube channel 24h cap ("exceeded the number of videos") triggers recoverable cooldown
            #    WITHOUT stamping permanent clips.error — clip remains status='ready' for auto-retry
            cap_mp4 = tmp_dir / "cap_clip.mp4"
            cap_mp4.write_bytes(b"fake-mp4-bytes")
            cap_cid = db.execute(
                "INSERT INTO clips(user_id, video_id, source_title, title, description, hashtags, "
                "viral_score, file_path, status, created_at) VALUES(?,?,?,?,?,?,?,?,?,?)",
                (
                    uid,
                    "capVid00001",
                    "Cap Source",
                    "Cap Short",
                    "Desc",
                    json.dumps(["nepal"]),
                    99,
                    str(cap_mp4),
                    "ready",
                    time.time(),
                ),
            )
            yt_cap_err = google_api.GoogleApiError(
                "Google API 400: The user has exceeded the number of videos they may upload."
            )
            with mock.patch("app.google_api.upload_video", side_effect=yt_cap_err):
                cap_res = scheduler.auto_publish_ready(uid, force=False)

            self.assertEqual(cap_res["published"], 0)
            self.assertEqual(cap_res["failed"], 0)
            self.assertTrue(cap_res["quota_exceeded"])

            # Clip remains cleanly in status='ready' with error=None (never permanently poisoned)
            cap_row = db.one("SELECT status, youtube_id, error FROM clips WHERE id=?", (cap_cid,))
            self.assertEqual(cap_row["status"], "ready")
            self.assertIsNone(cap_row["youtube_id"])
            self.assertIsNone(cap_row["error"])

            # Activity log explains YouTube Studio Advanced Features tip
            act = db.one(
                "SELECT message FROM activity WHERE user_id=? AND kind='quota_exceeded' ORDER BY id DESC LIMIT 1",
                (uid,),
            )
            self.assertIsNotNone(act)
            self.assertIn("Advanced Features", act["message"])

            # Subsequent non-forced tick enters 2h cooldown cleanly without spamming YouTube API
            cooldown_res = scheduler.auto_publish_ready(uid, force=False)
            self.assertEqual(cooldown_res.get("skipped"), "quota_cooldown")


if __name__ == "__main__":
    unittest.main()
