"""Smoke and integration tests for ClipMind AI backend."""
from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path

from fastapi.testclient import TestClient

from app import auth, config, db, media, peak, pipeline, render, styles
from app.main import app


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


if __name__ == "__main__":
    unittest.main()
