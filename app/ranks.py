"""Rank scale shared by the app, the humanizer and the spawner.

Index matches Kilobyte's own --skill scale: 0 = Auto (Kilobyte only), 1..21 = Bronze I..Grand Champion III,
22 = SSL. For "human-style" bots (any v5 bot run through humanizer.py) the index picks how much human
limitation is layered on top of the bot: reaction delay, aim/steer imprecision, hesitations and mistimed
jumps. 22 = the bot's own full strength.

The numbers are starting estimates. calibration.json (written by the calibration tool, if it has been
run) overrides them per rank.
"""
import json
from pathlib import Path

TIERS = ["Bronze", "Silver", "Gold", "Platinum", "Diamond", "Champion", "Grand Champion"]
MAX = 22


def name(i: int) -> str:
    i = int(i)
    if i <= 0:
        return "Auto"
    if i >= MAX:
        return "SSL"
    return f"{TIERS[(i - 1) // 3]} {'I' * ((i - 1) % 3 + 1)}"


def short(i: int) -> str:
    i = int(i)
    if i <= 0:
        return "Auto"
    if i >= MAX:
        return "SSL"
    abbr = ["B", "S", "G", "P", "D", "C", "GC"][(i - 1) // 3]
    return f"{abbr}{(i - 1) % 3 + 1}"


def all_ranks(include_auto: bool = False):
    start = 0 if include_auto else 1
    return [{"index": i, "name": name(i), "short": short(i)} for i in range(start, MAX + 1)]


def _base_params(i: int) -> dict:
    """Linear ramp from SSL (no added limits) down to Bronze I."""
    gap = MAX - max(1, min(MAX, int(i)))      # 0 at SSL, 21 at Bronze I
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
            p.update(json.loads(cal.read_text(encoding="utf-8")).get(str(int(i)), {}))
        except (OSError, ValueError):
            pass
    return p
