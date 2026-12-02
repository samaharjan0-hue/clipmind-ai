"""Gemini wrapper: model auto-selection, JSON output, Google Search grounding."""
from __future__ import annotations

import json
import logging
import re
import threading
import time
from typing import Any

from google import genai
from google.genai import types

from . import db
from .config import GEMINI_API_KEY, GEMINI_MODEL

log = logging.getLogger("clipmind.gemini")
_clients: dict[str, genai.Client] = {}
_models: dict[str, str] = {}
_lock = threading.Lock()


class GeminiError(Exception):
    pass


def api_key_for(user_id: str | None) -> str:
    if user_id:
        k = (db.get_settings(user_id).get("gemini_api_key") or "").strip()
        if k:
            return k
    if not GEMINI_API_KEY:
        raise GeminiError(
            "No Gemini API key. Add GEMINI_API_KEY to server/.env or paste one in Settings."
        )
    return GEMINI_API_KEY


def client_for(user_id: str | None) -> genai.Client:
    key = api_key_for(user_id)
    with _lock:
        if key not in _clients:
            _clients[key] = genai.Client(api_key=key)
        return _clients[key]


def model_for(user_id: str | None) -> str:
    if GEMINI_MODEL:
        return GEMINI_MODEL
    key = api_key_for(user_id)
    if key in _models:
        return _models[key]
    best, best_rank = "gemini-2.5-flash", (-1.0, 0)
    try:
        for m in client_for(user_id).models.list():
            name = (m.name or "").replace("models/", "")
            actions = getattr(m, "supported_actions", None) or []
            if actions and "generateContent" not in actions:
                continue
            mt = re.fullmatch(r"gemini-(\d+(?:\.\d+)?)-flash(-preview)?(-[\w-]+)?", name)
            if not mt or any(x in name for x in ("lite", "image", "tts", "live", "audio", "thinking", "exp")):
                continue
            stable = 0 if (mt.group(2) or mt.group(3)) else 1
            rank = (float(mt.group(1)), stable)
            if rank > best_rank:
                best, best_rank = name, rank
    except Exception as e:  # network or permission problem -> keep default
        log.warning("Could not list Gemini models: %s", e)
    _models[key] = best
    log.info("Using Gemini model %s", best)
    return best


def extract_json(text: str) -> Any:
    if not text:
        raise GeminiError("Empty response from Gemini")
    t = text.strip()
    t = re.sub(r"^```(?:json)?\s*|\s*```$", "", t, flags=re.MULTILINE).strip()
    try:
        return json.loads(t)
    except json.JSONDecodeError:
        pass
    starts = [i for i in (t.find("{"), t.find("[")) if i >= 0]
    if not starts:
        raise GeminiError(f"Gemini did not return JSON: {text[:300]}")
    s = min(starts)
    e = max(t.rfind("}"), t.rfind("]"))
    return json.loads(t[s : e + 1])


def _call(user_id: str | None, contents: Any, config: types.GenerateContentConfig):
    c = client_for(user_id)
    model = model_for(user_id)
    last: Exception | None = None
    for attempt in range(4):
        try:
            return c.models.generate_content(model=model, contents=contents, config=config)
        except Exception as e:  # retry on rate-limit / overload
            last = e
            msg = str(e)
            if any(code in msg for code in ("429", "500", "503", "UNAVAILABLE", "RESOURCE_EXHAUSTED")):
                time.sleep(4 * (attempt + 1) ** 2)
                continue
            raise GeminiError(msg) from e
    raise GeminiError(f"Gemini is busy, try again later ({last})")


def _sources(resp) -> list[dict]:
    out: list[dict] = []
    try:
        gm = resp.candidates[0].grounding_metadata
        for ch in (gm.grounding_chunks or []) if gm else []:
            if ch.web:
                out.append({"title": ch.web.title, "url": ch.web.uri})
    except Exception:
        pass
    return out


def generate_json(
    user_id: str | None,
    prompt: str,
    *,
    files: list | None = None,
    search: bool = False,
    temperature: float = 0.6,
    system: str | None = None,
) -> tuple[Any, list[dict]]:
    """Ask Gemini for JSON. With search=True the answer is grounded in live
    Google Search results (used for trend research and daily learning)."""
    contents: list = [*(files or []), prompt]
    if search:
        cfg = types.GenerateContentConfig(
            temperature=temperature,
            system_instruction=system,
            tools=[types.Tool(google_search=types.GoogleSearch())],
        )
        try:
            resp = _call(user_id, contents, cfg)
            return extract_json(resp.text), _sources(resp)
        except Exception as e:
            log.warning("Grounded call failed (%s) - retrying without search", e)
    cfg = types.GenerateContentConfig(
        temperature=temperature,
        system_instruction=system,
        response_mime_type="application/json",
    )
    resp = _call(user_id, contents, cfg)
    return extract_json(resp.text), []


def generate_text(user_id: str | None, prompt: str, system: str | None = None) -> str:
    cfg = types.GenerateContentConfig(temperature=0.7, system_instruction=system)
    return _call(user_id, [prompt], cfg).text or ""


def upload_file(user_id: str | None, path: str):
    c = client_for(user_id)
    f = c.files.upload(file=path)
    for _ in range(120):
        state = str(getattr(f, "state", "ACTIVE"))
        if "PROCESSING" not in state:
            break
        time.sleep(2)
        f = c.files.get(name=f.name)
    if "FAILED" in str(getattr(f, "state", "")):
        raise GeminiError("Gemini could not process the uploaded media")
    return f


def delete_file(user_id: str | None, f) -> None:
    try:
        client_for(user_id).files.delete(name=f.name)
    except Exception:
        pass
