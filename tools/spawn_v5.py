"""Start/extend a match with RLBot v5 bots (the compiled botpack: Rain, Chronos, Seer, Nexto, ...).

Run with the v5 environment's Python (install.ps1 creates it at %LOCALAPPDATA%\\RLBot5\\lan-v5env):
    python spawn_v5.py lineup.json            # write match.toml next to lineup.json and run it
    python spawn_v5.py lineup.json --check    # only write + parse match.toml, don't touch the game

lineup.json:
    {"human_team": 0, "blue": ["C:/.../Rain/bot.toml"], "orange": [...],
     "launcher": "Steam", "existing_match_behavior": "ContinueAndSpawn"}
"""
import json
import os
import sys
from pathlib import Path

SERVER = Path(os.environ["LOCALAPPDATA"]) / "RLBot5" / "bin" / "RLBotServer.exe"


def toml_str(s: str) -> str:
    return "'" + s.replace("\\", "/") + "'"   # literal string, forward slashes


TIERS = ["Bronze", "Silver", "Gold", "Platinum", "Diamond", "Champion", "Grand Champion"]


def kilobyte_rank_name(skill: int) -> str:
    """Kilobyte's --skill scale: 0 = Auto, 1..21 = Bronze I..Grand Champion III, 22 = SSL."""
    if skill == 0:
        return "Auto"
    if skill >= 22:
        return "SSL"
    return f"{TIERS[(skill - 1) // 3]} {'I' * ((skill - 1) % 3 + 1)}"


def kilobyte_variant(path: str, skill: int) -> str:
    """Kilobyte normally asks for its rank in a pop-up whose Apply button needs a match link we
    don't have. It also accepts --skill=N at start-up, so write a copy of its bot.toml that passes
    the rank (and skips the pop-up) and spawn that instead. The copy is named lan-rank.toml so it
    doesn't show up as an extra bot in the list."""
    import re
    src = Path(path)
    text = src.read_text(encoding="utf-8")
    if "KilobyteReduced" not in text:
        return path
    skill = max(0, min(22, int(skill)))
    rank = kilobyte_rank_name(skill)
    text = re.sub(r"(?m)^(run_command\s*=\s*'[^']*GGLBot\.exe)", rf"\1 --skill={skill} --no-ui", text)
    text = re.sub(r'(?m)^name\s*=\s*"[^"]*"', 'name = "Kilobyte"' if skill == 22 else f'name = "Kilobyte[{rank}]"', text)
    out = src.with_name("lan-rank.toml")
    out.write_text(text, encoding="utf-8")
    return str(out)


def build_toml(lineup: dict) -> str:
    team = lambda t: "Blue" if t == 0 else "Orange"  # noqa: E731
    out = [
        "[rlbot]",
        f'launcher = "{lineup.get("launcher", "Steam")}"',
        "auto_start_agents = true",
        "wait_for_agents = true",
        "",
        "[match]",
        'game_mode = "Soccar"',
        f'game_map_upk = "{lineup.get("game_map_upk", "Stadium_P")}"',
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
        for path in lineup.get(key, []):
            if path:
                if "kilobyte_skill" in lineup and "KilobyteReduced" in path:
                    path = kilobyte_variant(path, lineup["kilobyte_skill"])
                out += ["", "[[cars]]", f'team = "{team(t)}"', 'type = "RLBot"', f"config_file = {toml_str(path)}"]
    return "\n".join(out) + "\n"


def start_server_if_needed(port: int = 23234):
    """Start RLBotServer ourselves (no shell).

    rlbot 2.0.0b57 launches it with shell=True, which breaks when the Windows user folder has a
    space in it ("C:/Users/First Last/...") and the server never starts. MatchManager reuses an
    already-running RLBotServer, so starting it here sidesteps that bug.
    """
    import socket
    import subprocess
    import time
    import psutil

    if any((p.info["name"] or "").lower() == "rlbotserver.exe" for p in psutil.process_iter(["name"])):
        return
    subprocess.Popen([str(SERVER), str(port)], cwd=str(SERVER.parent),
                     creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    for _ in range(60):  # wait up to ~15s for it to accept connections
        try:
            with socket.create_connection(("127.0.0.1", port), timeout=0.5):
                return
        except OSError:
            time.sleep(0.25)
    raise SystemExit(f"RLBotServer didn't start listening on port {port}.")


def main():
    lineup_path = Path(sys.argv[1]).resolve()
    lineup = json.loads(lineup_path.read_text(encoding="utf-8"))
    if not (lineup.get("blue") or lineup.get("orange")):
        raise SystemExit("Pick at least one bot.")
    toml_path = lineup_path.with_name("match.toml")
    toml_path.write_text(build_toml(lineup), encoding="utf-8")

    from rlbot.config import load_match_config
    cfg = load_match_config(toml_path)
    names = [getattr(p.variety, "name", None) or "You" for p in cfg.player_configurations]
    print("Lineup OK:", names)
    if "--check" in sys.argv:
        return

    start_server_if_needed()
    from rlbot.managers import MatchManager
    mm = MatchManager(SERVER)
    print("Starting... (Rocket League launches in RLBot mode if it isn't already running)")
    mm.start_match(toml_path, wait_for_start=False)
    print("\nBots are running. Keep this window open while you play.")
    try:
        input("Press Enter here to remove the bots and stop RLBot...\n")
    except EOFError:
        # No console to read from (started in the background): keep the bots running until killed.
        import time
        try:
            while True:
                time.sleep(3600)
        except KeyboardInterrupt:
            pass
    except KeyboardInterrupt:
        pass
    mm.shut_down()


if __name__ == "__main__":
    main()
