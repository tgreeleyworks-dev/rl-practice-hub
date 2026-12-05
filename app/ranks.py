"""Rank scale shared by the app, the humanizer and the spawner.

Index matches Kilobyte's own --skill scale: 0 = Auto (Kilobyte only), 1..21 = Bronze I..Grand Champion III,
22 = SSL. Between 21 and 22 the index can be fractional: low / mid / high SSL (career mode uses it for the
bubble and weaker pros); the limits scale smoothly down to none at 22. For "human-style" bots (any v5 bot run through humanizer.py) the index picks how much human
limitation is layered on top of the bot: reaction delay, aim/steer imprecision, hesitations and mistimed
jumps. 22 = the bot's own full strength.

The numbers are starting estimates. calibration.json (written by the calibration tool, if it has been
run) overrides them per rank.
"""
import json
from pathlib import Path

TIERS = ["Bronze", "Silver", "Gold", "Platinum", "Diamond", "Champion", "Grand Champion"]
MAX = 22


def _ssl_band(i: float) -> str | None:
    """Fractional ranks above GC3: 'Low', 'Mid' or 'High' (SSL)."""
    if MAX - 1 < i < MAX:
        return "Low" if i < MAX - 0.6 else "Mid" if i < MAX - 0.3 else "High"
    return None


def norm(i) -> float:
    """A rank as given (int or fractional), clamped, to one decimal: 21.43 -> 21.4, 18.0 -> 18."""
    r = round(max(1.0, min(float(MAX), float(i))), 1)
    return int(r) if r == int(r) else r


def name(i) -> str:
    if float(i) <= 0:
        return "Auto"
    band = _ssl_band(float(i))
    if band:
        return f"{band} SSL"
    i = int(round(float(i)))
    if i >= MAX:
        return "SSL"
    return f"{TIERS[(i - 1) // 3]} {'I' * ((i - 1) % 3 + 1)}"


def short(i) -> str:
    if float(i) <= 0:
        return "Auto"
    band = _ssl_band(float(i))
    if band:
        return f"SSL-{band[0]}"
    i = int(round(float(i)))
    if i >= MAX:
        return "SSL"
    abbr = ["B", "S", "G", "P", "D", "C", "GC"][(i - 1) // 3]
    return f"{abbr}{(i - 1) % 3 + 1}"


def all_ranks(include_auto: bool = False):
    start = 0 if include_auto else 1
    return [{"index": i, "name": name(i), "short": short(i)} for i in range(start, MAX + 1)]


def _base_params(i) -> dict:
    """Linear ramp from SSL (no added limits) down to Bronze I."""
    gap = MAX - max(1.0, min(float(MAX), float(i)))      # 0 at SSL, 21 at Bronze I
    return {
        "delay_ms": round(gap * 17),              # extra reaction time on top of the bot's own
        "noise": round(gap * 0.011, 3),           # stick imprecision (std-dev, -1..1 scale)
        "lapse_rate": round(gap * 0.028, 3),      # hesitations per second
        "lapse_ms": 180 + gap * 6,                # how long a hesitation lasts
        "jump_error": round(min(0.55, gap * 0.026), 3),  # chance a jump press comes late
        "jump_late_ms": 25 + gap * 3,             # how late
    }


def params(i: int) -> dict:
    p = _base_params(i)
    cal = Path(__file__).with_name("calibration.json")
    if cal.exists():
        try:
            if float(i) == int(float(i)):      # calibration is per whole rank
                p.update(json.loads(cal.read_text(encoding="utf-8")).get(str(int(float(i))), {}))
        except (OSError, ValueError):
            pass
    return p
