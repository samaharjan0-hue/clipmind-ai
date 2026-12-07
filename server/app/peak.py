"""Chooses the peak posting time for any audience worldwide. Starts from
proven audience-activity curves and keeps adjusting from how your own uploads
perform (self-learning)."""
from __future__ import annotations

import math
import random
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from . import db

# Typical short-form audience activity by local hour (0-23).
WEEKDAY = [0.15, 0.08, 0.05, 0.04, 0.04, 0.08, 0.3, 0.5, 0.45, 0.4, 0.45, 0.6,
           0.75, 0.7, 0.55, 0.6, 0.75, 0.9, 1.0, 1.0, 0.95, 0.85, 0.6, 0.3]
WEEKEND = [0.25, 0.15, 0.08, 0.05, 0.04, 0.06, 0.15, 0.3, 0.5, 0.7, 0.85, 0.9,
           0.9, 0.85, 0.85, 0.85, 0.9, 0.95, 1.0, 1.0, 0.95, 0.85, 0.65, 0.4]

# Nepal / South-Asia short-form viewer activity by local hour (0-23):
# morning tea/commute (07-09), midday/lunch (11-14), after-work/school (16-18),
# prime evening peak (18-22), and pre-sleep Shorts binge (22-23).
NEPAL_WEEKDAY = [
    0.26, 0.14, 0.08, 0.06, 0.08, 0.24,
    0.48, 0.68, 0.72, 0.62, 0.64, 0.76,
    0.86, 0.84, 0.74, 0.76, 0.86, 0.94,
    0.98, 1.00, 1.00, 0.96, 0.88, 0.64,
]
NEPAL_WEEKEND = [
    0.32, 0.18, 0.10, 0.07, 0.08, 0.20,
    0.38, 0.58, 0.76, 0.86, 0.90, 0.92,
    0.92, 0.88, 0.86, 0.88, 0.92, 0.96,
    1.00, 1.00, 0.98, 0.94, 0.86, 0.66,
]

# Worldwide YouTube regions -> representative primary audience timezone
REGION_TZ: dict[str, str] = {
    "GLOBAL": "UTC",
    # Americas
    "US": "America/New_York", "CA": "America/Toronto", "MX": "America/Mexico_City",
    "BR": "America/Sao_Paulo", "AR": "America/Argentina/Buenos_Aires", "CO": "America/Bogota",
    "CL": "America/Santiago", "PE": "America/Lima",
    # Europe
    "GB": "Europe/London", "IE": "Europe/Dublin", "DE": "Europe/Berlin", "FR": "Europe/Paris",
    "ES": "Europe/Madrid", "IT": "Europe/Rome", "NL": "Europe/Amsterdam", "BE": "Europe/Brussels",
    "SE": "Europe/Stockholm", "NO": "Europe/Oslo", "DK": "Europe/Copenhagen", "FI": "Europe/Helsinki",
    "PL": "Europe/Warsaw", "PT": "Europe/Lisbon", "CH": "Europe/Zurich", "AT": "Europe/Vienna",
    "CZ": "Europe/Prague", "RO": "Europe/Bucharest", "GR": "Europe/Athens", "UA": "Europe/Kyiv",
    "TR": "Europe/Istanbul",
    # South & Central Asia
    "IN": "Asia/Kolkata", "NP": "Asia/Kathmandu", "PK": "Asia/Karachi",
    "BD": "Asia/Dhaka", "LK": "Asia/Colombo",
    # East & Southeast Asia
    "JP": "Asia/Tokyo", "KR": "Asia/Seoul", "TW": "Asia/Taipei", "HK": "Asia/Hong_Kong",
    "SG": "Asia/Singapore", "MY": "Asia/Kuala_Lumpur", "ID": "Asia/Jakarta",
    "PH": "Asia/Manila", "TH": "Asia/Bangkok", "VN": "Asia/Ho_Chi_Minh",
    # Oceania
    "AU": "Australia/Sydney", "NZ": "Pacific/Auckland",
    # Middle East & Africa
    "AE": "Asia/Dubai", "SA": "Asia/Riyadh", "QA": "Asia/Qatar", "EG": "Africa/Cairo",
    "MA": "Africa/Casablanca", "NG": "Africa/Lagos", "KE": "Africa/Nairobi",
    "GH": "Africa/Accra", "ZA": "Africa/Johannesburg",
}

WORLD_REGIONS: list[tuple[str, str]] = [
    ("GLOBAL", "Worldwide (Global Mix)"),
    ("US", "United States"), ("GB", "United Kingdom"), ("CA", "Canada"), ("AU", "Australia"),
    ("NZ", "New Zealand"), ("IE", "Ireland"),
    ("IN", "India"), ("NP", "Nepal"), ("PK", "Pakistan"), ("BD", "Bangladesh"), ("LK", "Sri Lanka"),
    ("PH", "Philippines"), ("ID", "Indonesia"), ("MY", "Malaysia"), ("SG", "Singapore"),
    ("TH", "Thailand"), ("VN", "Vietnam"), ("JP", "Japan"), ("KR", "South Korea"),
    ("TW", "Taiwan"), ("HK", "Hong Kong"),
    ("DE", "Germany"), ("FR", "France"), ("ES", "Spain"), ("IT", "Italy"), ("NL", "Netherlands"),
    ("PT", "Portugal"), ("PL", "Poland"), ("SE", "Sweden"), ("NO", "Norway"), ("DK", "Denmark"),
    ("FI", "Finland"), ("CH", "Switzerland"), ("AT", "Austria"), ("BE", "Belgium"),
    ("CZ", "Czechia"), ("RO", "Romania"), ("GR", "Greece"), ("UA", "Ukraine"), ("TR", "Turkey"),
    ("BR", "Brazil"), ("MX", "Mexico"), ("AR", "Argentina"), ("CO", "Colombia"),
    ("CL", "Chile"), ("PE", "Peru"),
    ("AE", "United Arab Emirates"), ("SA", "Saudi Arabia"), ("QA", "Qatar"), ("EG", "Egypt"),
    ("MA", "Morocco"), ("NG", "Nigeria"), ("KE", "Kenya"), ("GH", "Ghana"), ("ZA", "South Africa"),
]

WORLD_LANGUAGES: list[tuple[str, str]] = [
    ("auto", "Auto / Any Language"),
    ("en", "English"), ("es", "Spanish (Español)"), ("hi", "Hindi (हिन्दी)"), ("ne", "Nepali (नेपाली)"),
    ("pt", "Portuguese (Português)"), ("ar", "Arabic (العربية)"), ("fr", "French (Français)"),
    ("de", "German (Deutsch)"), ("id", "Indonesian (Bahasa)"), ("ja", "Japanese (日本語)"),
    ("ko", "Korean (한국어)"), ("zh", "Chinese (中文)"), ("ru", "Russian (Русский)"),
    ("tr", "Turkish (Türkçe)"), ("vi", "Vietnamese (Tiếng Việt)"), ("tl", "Tagalog / Filipino"),
    ("th", "Thai (ไทย)"), ("bn", "Bengali (বাংলা)"), ("ur", "Urdu (اردو)"),
    ("it", "Italian (Italiano)"), ("nl", "Dutch (Nederlands)"), ("pl", "Polish (Polski)"),
    ("uk", "Ukrainian (Українська)"), ("sw", "Swahili (Kiswahili)"),
]


def audience_tz(settings: dict) -> ZoneInfo:
    region = str(settings.get("region") or "").upper()
    name = (
        settings.get("audience_timezone")
        or (REGION_TZ.get(region) if region and region != "GLOBAL" else "")
        or settings.get("timezone")
        or "UTC"
    )
    try:
        return ZoneInfo(name)
    except Exception:
        return ZoneInfo("UTC")


def slot_of(dt_local: datetime) -> int:
    return dt_local.weekday() * 24 + dt_local.hour


def slot_weights(user_id: str) -> dict[int, float]:
    s = db.get_settings(user_id)
    region = str(s.get("region") or "").upper()
    tz_name = str(audience_tz(s))
    is_nepal = region == "NP" or tz_name == "Asia/Kathmandu"
    is_south_asia = is_nepal or region in {"IN", "PK", "BD", "LK"} or tz_name in {
        "Asia/Kolkata", "Asia/Karachi", "Asia/Dhaka", "Asia/Colombo",
    }
    mem = db.latest_memory(user_id)
    boost = {int(h) for h in (mem.get("best_posting_hours_local") or []) if str(h).isdigit()}
    stats = {r["slot"]: r for r in db.query("SELECT * FROM slot_stats WHERE user_id=?", (user_id,))}
    avg = [r["score_sum"] / r["posts"] for r in stats.values() if r["posts"]]
    mean = sum(avg) / len(avg) if avg else 0
    weights: dict[int, float] = {}
    for dow in range(7):
        if is_south_asia:
            # In Nepal Saturday (dow==5) is the main public weekend; elsewhere Sat/Sun.
            is_wknd = (dow == 5) if is_nepal else (dow >= 5)
            curve = NEPAL_WEEKEND if is_wknd else NEPAL_WEEKDAY
        else:
            curve = WEEKEND if dow >= 5 else WEEKDAY
        for h in range(24):
            w = curve[h] + (0.25 if h in boost else 0)
            r = stats.get(dow * 24 + h)
            if r and r["posts"] >= 2 and mean > 0:
                w *= max(0.5, min(1.8, 1 + 0.6 * ((r["score_sum"] / r["posts"]) / mean - 1)))
            weights[dow * 24 + h] = round(w, 3)
    return weights


def next_slot(user_id: str) -> datetime:
    """Return the next best UTC publish time respecting daily limit + gap.

    Cleanly fits 5-10+ uploads per 24 hours across prime local viewing windows
    (morning, lunch, evening, night) without pushing slots days out or
    violating minimum spacing.
    """
    s = db.get_settings(user_id)
    tz = audience_tz(s)
    weights = slot_weights(user_id)
    taken: list[datetime] = []
    for r in db.query(
        "SELECT publish_at FROM clips WHERE user_id=? AND publish_at IS NOT NULL AND status IN ('scheduled','published')",
        (user_id,),
    ):
        try:
            dt = datetime.fromisoformat(str(r["publish_at"]).replace("Z", "+00:00"))
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            taken.append(dt.astimezone(timezone.utc))
        except ValueError:
            continue
    raw_limit = int(s.get("daily_upload_limit", 0) or 0)
    unlimited = raw_limit <= 0
    limit = 0 if unlimited else max(1, min(100, raw_limit))
    gap = timedelta(hours=max(1.0, float(s.get("min_gap_hours", 2))))
    eff_gap = min(gap, timedelta(hours=max(1.0, 20.0 / limit))) if (not unlimited and limit >= 6) else gap
    high_freq = unlimited or limit >= 6

    now = datetime.now(timezone.utc)
    now_local = now.astimezone(tz)
    base_local = now_local + timedelta(minutes=30)
    rem = base_local.minute % 15
    if rem:
        base_local = base_local + timedelta(minutes=15 - rem)
    start = base_local.replace(second=0, microsecond=0).astimezone(timezone.utc)

    # Search 10 days ahead in 15-minute increments so fractional gaps (e.g. 2.5h, 1.67h) pack cleanly
    options: list[tuple[float, datetime]] = []
    pack_window = eff_gap + timedelta(minutes=15)
    for step in range(4 * 24 * 10):
        t = start + timedelta(minutes=15 * step)
        local = t.astimezone(tz)
        if not unlimited:
            same_day = sum(1 for x in taken if x.astimezone(tz).date() == local.date())
            if same_day >= limit:
                continue
        if any(abs(x - t) < eff_gap for x in taken):
            continue
        hours_from_now = (t - now).total_seconds() / 3600.0
        day_bucket = int(hours_from_now // 24)
        # Prefer prime slots inside the current 24h window before spilling into future days,
        # while avoiding deep-night hours (01:00-04:59) unless needed.
        tidy_bonus = 0.025 if local.minute == 0 else (0.012 if local.minute == 30 else 0.0)
        # For high-frequency or unlimited schedules, gently reward slots that pack cleanly at
        # eff_gap spacing from an existing slot so dead zones don't push uploads into day +2.
        pack_bonus = (
            0.08
            if high_freq and taken and min(abs(x - t) for x in taken) <= pack_window
            else 0.0
        )
        score = weights[slot_of(local)] + tidy_bonus + pack_bonus - 0.004 * hours_from_now - 0.75 * day_bucket
        options.append((score, t))
    if not options:
        return start + timedelta(days=10)
    options.sort(key=lambda o: o[0], reverse=True)
    best_score = options[0][0]
    top = [o for o in options[:4] if best_score - o[0] <= 0.025]
    pick = random.choice(top) if len(top) > 1 and random.random() < 0.12 else options[0]
    chosen = pick[1]
    if high_freq:
        return chosen
    jittered = chosen + timedelta(minutes=random.randint(0, 10))
    if (
        jittered.astimezone(tz).date() == chosen.astimezone(tz).date()
        and all(abs(x - jittered) >= eff_gap for x in taken)
    ):
        return jittered
    return chosen


def record_performance(user_id: str, publish_at_iso: str, views: int) -> None:
    s = db.get_settings(user_id)
    t = datetime.fromisoformat(publish_at_iso.replace("Z", "+00:00")).astimezone(audience_tz(s))
    slot = slot_of(t)
    db.execute(
        "INSERT INTO slot_stats(user_id,slot,posts,score_sum) VALUES(?,?,1,?) "
        "ON CONFLICT(user_id,slot) DO UPDATE SET posts=posts+1, score_sum=score_sum+excluded.score_sum",
        (user_id, slot, math.log10(views + 10)),
    )


def heatmap(user_id: str) -> list[list[float]]:
    w = slot_weights(user_id)
    return [[w[d * 24 + h] for h in range(24)] for d in range(7)]
