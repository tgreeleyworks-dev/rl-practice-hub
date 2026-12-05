"""Turns the app's lineup (bots + ranks per slot) into an RLBot v5 match.toml.

A car is {"path": <bot.toml>, "rank": 1..22, "style": "human" | "native" | "full"}:
  human  - run through humanizer.py at that rank (works with any v5 bot)
  native - the bot's own rank setting (Kilobyte: --skill=N)
  full   - the bot exactly as shipped
Each (bot, rank) gets its own bot.toml variant next to the original, with its own agent_id so cars at
different ranks run as separate processes. Variants are named lan-*.toml so the bot list ignores them.
"""
import os
import re
import shlex
import sys
from pathlib import Path

import ranks

APP = Path(__file__).resolve().parent


def short_path(p) -> str:
    """8.3 path (no spaces) so RLBotServer can split the command line safely."""
    p = str(p)
    if os.name != "nt" or " " not in p:
        return p
    import ctypes
    buf = ctypes.create_unicode_buffer(1024)
    n = ctypes.windll.kernel32.GetShortPathNameW(p, buf, 1024)
    short = buf.value if 0 < n < 1024 else p
    return short if " " not in short else f'"{p}"'    # 8.3 names can be turned off on a drive


def pythonw() -> str:
    exe = Path(sys.executable)
    w = exe.with_name("pythonw.exe")
    return short_path(w if w.exists() else exe)


def is_kilobyte(text: str) -> bool:
    return "KilobyteReduced" in text


def _get(text: str, key: str) -> str | None:
    m = re.search(rf'(?m)^{key}\s*=\s*(?:"([^"]*)"|\'([^\']*)\')', text)
    return (m.group(1) if m.group(1) is not None else m.group(2)) if m else None


def _set(text: str, key: str, value: str) -> str:
    # TOML literal string ('...'): no escaping needed as long as value has no single quote.
    line = f"{key} = '{value}'"
    if re.search(rf"(?m)^{key}\s*=", text):
        return re.sub(rf"(?m)^{key}\s*=.*$", lambda _: line, text, count=1)
    return text.replace("[settings]", "[settings]\n" + line, 1)


def variant(path: str, rank: int, style: str, display: str | None = None) -> str:
    """display: the name the car gets in game (career mode names bots after the pros they play)."""
    src = Path(path)
    text = src.read_text(encoding="utf-8")
    rank = ranks.norm(rank)              # whole ranks, or fractional between GC3 and SSL
    base_name = _get(text, "name") or src.stem
    base_name = re.sub(r"\[.*?\]$", "", base_name).strip()

    if style == "full" and not display:     # joke bots etc.: exactly as shipped
        return str(src)
    if display:
        out = _named(src, text, rank, style, display)
        if out:
            return out

    cmd = _get(text, "run_command") or ""
    bot_args = " ".join(shlex.split(cmd, posix=False)).replace("\\\\", "\\")
    agent = _get(text, "agent_id") or base_name
    hz = f"{pythonw()} {short_path(APP / 'humanizer.py')} --rank {rank}"
    if is_kilobyte(text):   # Kilobyte has its own rank model: the wrapper only adds speedflip kickoffs
        bot_args = re.sub(r"\s--skill=\d+|\s--no-ui", "", bot_args) + f" --skill={round(rank)} --no-ui"
        text = _set(text, "run_command", f"{hz} --kickoff-only -- {bot_args}")
        text = _set(text, "name", "Kilobyte" if rank >= ranks.MAX else f"Kilobyte [{ranks.short(rank)}]")
        out = src.with_name(f"lan-r{rank}.toml")
    else:                   # human limits for the rank (none at SSL) + speedflip kickoffs
        text = _set(text, "run_command", f"{hz} -- {bot_args}")
        text = _set(text, "name", base_name if rank >= ranks.MAX else f"{base_name} [{ranks.short(rank)}]")
        out = src.with_name(f"lan-{src.name.replace('.toml', '')}-h{rank}.toml")
    text = _set(text, "agent_id", f"{agent}/human-r{rank}")
    out.write_text(text, encoding="utf-8")
    return str(out)


def _named(src: Path, text: str, rank: int, style: str, display: str) -> str:
    """A variant that plays as a named player (its own process: agent_id and file are per name)."""
    import hashlib
    name = re.sub(r"[\r\n'\"\\]", "", display).strip()[:32] or "Player"
    slug = re.sub(r"[^A-Za-z0-9]", "", name)[:16] + hashlib.md5(name.encode("utf-8")).hexdigest()[:6]
    cmd = _get(text, "run_command") or ""
    bot_args = " ".join(shlex.split(cmd, posix=False)).replace("\\\\", "\\")
    agent = _get(text, "agent_id") or src.stem
    hz = f"{pythonw()} {short_path(APP / 'humanizer.py')} --rank {rank}"
    if is_kilobyte(text):
        bot_args = re.sub(r"\s--skill=\d+|\s--no-ui", "", bot_args) + f" --skill={round(rank)} --no-ui"
        text = _set(text, "run_command", f"{hz} --kickoff-only -- {bot_args}")
    elif style == "full":
        text = _set(text, "run_command", f"{hz} --kickoff-only -- {bot_args}")
    else:
        text = _set(text, "run_command", f"{hz} -- {bot_args}")
    text = _set(text, "name", name)
    text = _set(text, "agent_id", f"{agent}/pro-{slug}-r{rank}")
    out = src.with_name(f"lan-pro-{slug}-r{rank}.toml")
    out.write_text(text, encoding="utf-8")
    return str(out)


def toml_str(s: str) -> str:
    return "'" + s.replace("\\", "/") + "'"


def build_match_toml(lineup: dict) -> str:
    """lineup: {"human_team": 0|1, "blue": [car...], "orange": [car...], "launcher": "NoLaunch"}"""
    team = lambda t: "Blue" if t == 0 else "Orange"  # noqa: E731
    # must match the hosted match: bots get the field layout (boost pads, goals) from this
    import maps
    mode, _, upk = maps.resolve(lineup.get("game_mode"), lineup.get("game_map"))
    out = [
        "[rlbot]",
        f'launcher = "{lineup.get("launcher", "NoLaunch")}"',
        "auto_start_agents = true",
        "wait_for_agents = true",
        "",
        "[match]",
        f'game_mode = "{mode}"',
        f'game_map_upk = "{upk}"',
        f'existing_match_behavior = "{lineup.get("existing_match_behavior", "ContinueAndSpawn")}"',
        "enable_rendering = false",
        "enable_state_setting = false",
        "",
        "[mutators]",
        "",
        "[[cars]]",
        f'team = "{team(lineup.get("human_team", 0))}"',
        'type = "Human"',
    ]
    for t, key in ((0, "blue"), (1, "orange")):
        for car in lineup.get(key, []):
            if not car or not car.get("path"):
                continue
            path = variant(car["path"], car.get("rank", ranks.MAX), car.get("style", "human"), car.get("display"))
            out += ["", "[[cars]]", f'team = "{team(t)}"', 'type = "RLBot"', f"config_file = {toml_str(path)}"]
    return "\n".join(out) + "\n"
