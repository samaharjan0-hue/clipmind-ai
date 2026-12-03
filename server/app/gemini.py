"""Gemini wrapper: resilient multi-model fallback, JSON output, Google Search grounding."""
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
_model_lists: dict[str, list[str]] = {}
_preferred: dict[str, str] = {}
_lock = threading.Lock()

# Proven fast models ordered by reliability/availability (latest stable first)
FALLBACK_MODELS = [
    "gemini-2.5-flash",
    "gemini-2.5-flash-lite",
    "gemini-2.0-flash",
    "gemini-2.0-flash-lite",
    "gemini-3.5-flash-lite",
    "gemini-3.8-flash",
]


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


def models_for(user_id: str | None) -> list[str]:
    """Return an ordered list of candidate Gemini Flash models to try.
    If one model returns 503 (high demand) or 429 (quota), callers automatically
    fall back to the next healthy model instead of hanging for minutes."""
    if GEMINI_MODEL:
        return [GEMINI_MODEL, *[m for m in FALLBACK_MODELS if m != GEMINI_MODEL]]
    key = api_key_for(user_id)
    with _lock:
        cached = _model_lists.get(key)
        pref = _preferred.get(key)
    if cached:
        return ([pref] + [m for m in cached if m != pref]) if pref and pref in cached else list(cached)

    discovered: list[tuple[tuple[int, float, int], str]] = []
    try:
        for m in client_for(user_id).models.list():
            name = (m.name or "").replace("models/", "")
            actions = getattr(m, "supported_actions", None) or []
            if actions and "generateContent" not in actions:
                continue
            mt = re.fullmatch(r"gemini-(\d+(?:\.\d+)?)-flash(-lite)?(-preview)?(-[\w-]+)?", name)
            if not mt or any(x in name for x in ("image", "tts", "live", "audio", "thinking", "exp")):
                continue
            ver = float(mt.group(1))
            is_lite = 1 if mt.group(2) else 0
            is_preview = 1 if (mt.group(3) or mt.group(4)) else 0
            # Prefer stable non-preview models first (e.g. 2.5-flash), then newer/lite variants
            # Put 2.5-flash at the very top when available because frontier previews often spike 503.
            tier = 2 if (is_preview == 0 and is_lite == 0 and ver <= 3.0) else (1 if is_preview == 0 else 0)
            discovered.append(((tier, ver, -is_lite), name))
    except Exception as e:
        log.warning("Could not list Gemini models: %s", e)

    ordered = [name for _, name in sorted(discovered, key=lambda x: x[0], reverse=True)]
    for fb in FALLBACK_MODELS:
        if fb not in ordered:
            ordered.append(fb)
    ordered = ordered[:6]
    with _lock:
        _model_lists[key] = ordered
    log.info("Gemini model fallback order: %s", ordered)
    return ordered


def model_for(user_id: str | None) -> str:
    return models_for(user_id)[0]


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


def _is_retryable(msg: str) -> bool:
    return any(
        code in msg
        for code in ("429", "500", "503", "404", "UNAVAILABLE", "RESOURCE_EXHAUSTED", "NOT_FOUND", "OVERLOADED")
    )


def _call(user_id: str | None, contents: Any, config: types.GenerateContentConfig):
    c = client_for(user_id)
    key = api_key_for(user_id)
    candidates = models_for(user_id)
    last: Exception | None = None

    for round_idx in range(2):
        for model in candidates:
            try:
                resp = c.models.generate_content(model=model, contents=contents, config=config)
                with _lock:
                    _preferred[key] = model
                return resp
            except Exception as e:
                last = e
                msg = str(e)
                if _is_retryable(msg):
                    log.warning("Model %s unavailable (%s) - trying next fallback model", model, msg[:120])
                    continue
                raise GeminiError(msg) from e
        if round_idx == 0:
            time.sleep(2.5)
    raise GeminiError(f"All Gemini models are busy or quota-limited right now ({str(last)[:200]})")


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
