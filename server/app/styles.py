"""Unique visual styles for every clip + animated subtitle (ASS) generation."""
from __future__ import annotations

import hashlib
import json
import math
import random
from pathlib import Path

from . import db
from .media import Word

PALETTES = {
    "classic": ("#FFFFFF", "#FFE600", "#000000", "#101010", ["informative", "intense"]),
    "neon": ("#FFFFFF", "#39FF14", "#0A0A0A", "#05140A", ["intense", "shocking"]),
    "sunset": ("#FFF4E0", "#FF6B35", "#2B0F0F", "#2B1210", ["emotional", "inspiring"]),
    "candy": ("#FFFFFF", "#FF4FD8", "#2A0033", "#1B0322", ["funny", "wholesome"]),
    "ocean": ("#F0FBFF", "#00D1FF", "#001A26", "#04141C", ["informative", "inspiring"]),
    "fire": ("#FFFFFF", "#FF2D2D", "#1A0000", "#1A0505", ["shocking", "controversial", "intense"]),
    "gold": ("#FFFFFF", "#FFC300", "#1C1400", "#14100A", ["inspiring", "informative"]),
    "mint": ("#FFFFFF", "#3DFFB4", "#00261A", "#06160F", ["wholesome", "funny"]),
    "royal": ("#FFFFFF", "#9D7CFF", "#14003D", "#0D0626", ["emotional", "inspiring"]),
    "lemon": ("#111111", "#FF3B3B", "#FFF56B", "#FFF8C4", ["funny", "wholesome"]),
    "ice": ("#FFFFFF", "#7FDBFF", "#0B1E33", "#0B1622", ["emotional", "informative"]),
    "toxic": ("#F4FF5F", "#FFFFFF", "#1C2600", "#0F1400", ["controversial", "shocking", "funny"]),
}
ANIMATIONS = ["karaoke", "pop", "word", "block"]
POSITIONS = ["lower", "middle", "upper"]
LAYOUTS = ["blur_fill", "center_crop", "framed"]
GRADES = ["none", "vivid", "cinematic", "warm", "cool"]


def _ass_color(hex_color: str, alpha: int = 0) -> str:
    h = hex_color.lstrip("#")
    r, g, b = h[0:2], h[2:4], h[4:6]
    return f"&H{alpha:02X}{b}{g}{r}".upper()


def _learned_weights(user_id: str) -> dict[str, dict[str, float]]:
    """Which style choices performed best on the user's channel so far."""
    rows = db.query(
        "SELECT style, stats FROM clips WHERE user_id=? AND youtube_id IS NOT NULL AND stats IS NOT NULL", (user_id,)
    )
    acc: dict[str, dict[str, list[float]]] = {}
    for r in rows:
        st, stats = db.loads(r["style"], {}), db.loads(r["stats"], {})
        if not st or "views" not in stats:
            continue
        score = math.log10(stats["views"] + 10)
        for k in ("palette", "animation", "layout", "font", "grade", "position"):
            acc.setdefault(k, {}).setdefault(str(st.get(k)), []).append(score)
    out: dict[str, dict[str, float]] = {}
    for k, vals in acc.items():
        allv = [x for v in vals.values() for x in v]
        mean = sum(allv) / len(allv)
        out[k] = {opt: max(0.5, min(1.8, 1 + (sum(v) / len(v) - mean) / max(mean, 1e-6) * 3))
                  for opt, v in vals.items() if len(v) >= 2}
    mem_prefs = db.latest_memory(user_id).get("style_preferences") or {}
    for k, liked in mem_prefs.items():
        key = str(k).lower().rstrip("s")  # "animations" -> "animation"
        for opt in liked if isinstance(liked, list) else []:
            out.setdefault(key, {})[str(opt)] = out.get(key, {}).get(str(opt), 1.0) + 0.3
    return out


def _pick(options: list[str], weights: dict[str, float], rnd: random.Random, bonus: set[str] | None = None) -> str:
    w = [weights.get(o, 1.0) * (1.6 if bonus and o in bonus else 1.0) for o in options]
    return rnd.choices(options, weights=w, k=1)[0]


def choose_style(user_id: str, mood: str, fonts: list[str], fmt: str) -> tuple[dict, str]:
    recent = {r["style_sig"] for r in db.query(
        "SELECT style_sig FROM clips WHERE user_id=? ORDER BY id DESC LIMIT 80", (user_id,))}
    learned = _learned_weights(user_id)
    rnd = random.Random()
    mood_pal = {n for n, p in PALETTES.items() if mood in p[4]}
    for _ in range(200):
        palette = _pick(list(PALETTES), learned.get("palette", {}), rnd, mood_pal)
        style = {
            "palette": palette,
            "font": _pick(fonts, learned.get("font", {}), rnd),
            "animation": _pick(ANIMATIONS, learned.get("animation", {}), rnd),
            "position": _pick(POSITIONS, learned.get("position", {}), rnd),
            "layout": _pick(LAYOUTS, learned.get("layout", {}), rnd) if fmt == "short" else "landscape",
            "grade": _pick(GRADES, learned.get("grade", {}), rnd),
            "uppercase": rnd.random() < 0.65,
            "progress_bar": rnd.random() < 0.6,
            "size_jitter": round(rnd.uniform(0.92, 1.1), 2),
        }
        sig = hashlib.sha1(json.dumps({k: style[k] for k in style if k != "size_jitter"},
                                      sort_keys=True).encode()).hexdigest()[:16]
        if sig not in recent:
            break
    text, accent, outline, bg, _ = PALETTES[style["palette"]]
    style.update({"text": text, "accent": accent, "outline": outline, "bg": bg})
    return style, sig


# ------------------------------------------------------------------ ASS
def _ts(t: float) -> str:
    t = max(0.0, t)
    h, rem = divmod(t, 3600)
    m, s = divmod(rem, 60)
    return f"{int(h)}:{int(m):02d}:{s:05.2f}"


def _esc(s: str, upper: bool) -> str:
    s = s.replace("\\", "").replace("{", "(").replace("}", ")")
    return s.upper() if upper else s


def _chunks(words: list[Word], max_words: int) -> list[list[Word]]:
    out: list[list[Word]] = []
    cur: list[Word] = []
    for w in words:
        if cur and (len(cur) >= max_words or w["s"] - cur[-1]["e"] > 0.6
                    or cur[-1]["w"].endswith((".", "?", "!", ","))):
            out.append(cur)
            cur = []
        cur.append(w)
    if cur:
        out.append(cur)
    return out


def _pick_script_font(words: list[Word], chosen: str) -> tuple[str, bool]:
    """Ensure non-Latin scripts (Devanagari, Arabic, CJK, Cyrillic, etc.)
    render cleanly worldwide instead of showing missing-glyph boxes."""
    sample = " ".join(w["w"] for w in words[:80])
    if any("\u0900" <= ch <= "\u097f" for ch in sample):  # Hindi / Nepali / Marathi
        return "Noto Sans Devanagari", False
    if any(
        ("\u0600" <= ch <= "\u06ff")  # Arabic / Urdu
        or ("\u0980" <= ch <= "\u09ff")  # Bengali
        or ("\u0e00" <= ch <= "\u0e7f")  # Thai
        or ("\u3040" <= ch <= "\u9fff")  # CJK / Japanese
        or ("\uac00" <= ch <= "\ud7af")  # Korean
        for ch in sample
    ):
        return "Noto Sans", False
    if any("\u0400" <= ch <= "\u04ff" for ch in sample):  # Cyrillic
        return "Noto Sans", True
    return chosen, True


def build_ass(words: list[Word], style: dict, hook: str, title: str, duration: float,
              width: int, height: int, path: Path, *, fast_cloud: bool = False) -> None:
    short = height > width
    scale = (width / 1080.0) if short else (width / 1920.0)
    base = (88 if short else 70) * scale * style.get("size_jitter", 1.0)
    font, allow_upper = _pick_script_font(words, style["font"])
    if font in ("Bebas Neue", "Anton"):
        base *= 1.12
    anim = style["animation"]
    size = max(24, int(base * (1.35 if anim == "word" else 1.0)))
    outline_px = max(3, int((10 if anim == "block" else 7) * scale))
    shadow_px = 0 if anim == "block" else max(2, int(4 * scale))
    margin_x = max(36, int(70 * scale))
    align, margin_v = {
        "lower": (2, int(height * (0.27 if short else 0.1))),
        "middle": (5, 0),
        "upper": (8, int(height * (0.24 if short else 0.08))),
    }[style["position"]]
    if style.get("layout") == "framed" and style["position"] == "upper":
        align, margin_v = 2, int(height * 0.2)
    txt, acc, out, bg = (_ass_color(style[k]) for k in ("text", "accent", "outline", "bg"))
    shadow = _ass_color("#000000", 0x70)
    up = bool(style.get("uppercase")) and allow_upper
    box = anim == "block"
    hdr = f"""[Script Info]
ScriptType: v4.00+
PlayResX: {width}
PlayResY: {height}
WrapStyle: 0
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Cap,{font},{size},{out if box else txt},{acc},{acc if box else out},{shadow},-1,0,0,0,100,100,1,0,{3 if box else 1},{outline_px},{shadow_px},{align},{margin_x},{margin_x},{margin_v},1
Style: Hook,{font},{max(22, int(base * 0.95))},{out},{txt},{acc},{acc},-1,0,0,0,100,100,1,0,3,{max(6, int(14 * scale))},0,8,{margin_x},{margin_x},{int(height * (0.1 if short else 0.06))},1
Style: Title,{font},{max(20, int(base * 0.72))},{txt},{acc},{bg},{bg},-1,0,0,0,100,100,1,0,1,{max(2, int(4 * scale))},0,8,{margin_x},{margin_x},{int(height * 0.13)},1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    ev: list[str] = []

    def add(s: float, e: float, text: str, st: str = "Cap", layer: int = 0) -> None:
        if e - s >= 0.05:
            ev.append(f"Dialogue: {layer},{_ts(s)},{_ts(e)},{st},,0,0,0,,{text}")

    max_words = {"karaoke": 4, "pop": 3, "word": 1, "block": 3}[anim]
    chunks = _chunks(words, max_words)
    for ci, ch in enumerate(chunks):
        c_start = ch[0]["s"]
        nxt = chunks[ci + 1][0]["s"] if ci + 1 < len(chunks) else duration
        c_end = min(nxt, ch[-1]["e"] + 0.35)
        if anim == "karaoke":
            for i, w in enumerate(ch):
                s = c_start if i == 0 else w["s"]
                e = ch[i + 1]["s"] if i + 1 < len(ch) else c_end
                parts = [
                    f"{{\\c{acc}\\fscx112\\fscy112}}{_esc(x['w'], up)}{{\\r}}" if j == i else _esc(x["w"], up)
                    for j, x in enumerate(ch)
                ]
                add(s, e, " ".join(parts))
        elif anim == "pop":
            key = max(ch, key=lambda x: len(x["w"]))
            parts = [f"{{\\c{acc}}}{_esc(x['w'], up)}{{\\c{txt}}}" if x is key and len(x["w"]) > 3
                     else _esc(x["w"], up) for x in ch]
            fx = "" if fast_cloud else "{\\fscx70\\fscy70\\t(0,90,\\fscx108\\fscy108)\\t(90,150,\\fscx100\\fscy100)}"
            add(c_start, c_end, fx + " ".join(parts))
        elif anim == "word":
            color = f"\\c{acc}" if ci % 3 == 2 else ""
            if fast_cloud:
                add(c_start, c_end, (f"{{{color}}}" if color else "") + _esc(ch[0]["w"], up))
            else:
                add(c_start, c_end, f"{{\\fscx55\\fscy55{color}\\t(0,80,\\fscx100\\fscy100)}}" + _esc(ch[0]["w"], up))
        else:  # block
            add(c_start, c_end, ("" if fast_cloud else "{\\fad(60,40)}") + " ".join(_esc(x["w"], up) for x in ch))

    if hook:
        hfx = "" if fast_cloud else "{\\fad(120,220)\\fscx80\\fscy80\\t(0,140,\\fscx100\\fscy100)}"
        add(0, min(3.0, duration), hfx + _esc(hook, True), "Hook", 2)
    if style.get("layout") == "framed" and title:
        add(min(3.0, duration), duration, ("" if fast_cloud else "{\\fad(200,0)}") + _esc(title, False), "Title", 1)
    path.write_text(hdr + "\n".join(ev) + "\n", encoding="utf-8")
