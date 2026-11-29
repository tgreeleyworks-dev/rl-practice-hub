"""Write an rlbot.cfg for the chosen lineup and (optionally) start the match, using RLBotGUI's rlbot package.

Run with RLBotGUI's Python:
    python spawn_bots.py lineup.json            # write rlbot.cfg next to lineup.json and run it
    python spawn_bots.py lineup.json --check    # only write + parse the config, don't touch the game

lineup.json:
    {"human_team": 0, "blue": ["C:/.../Nexto/bot.cfg"], "orange": ["C:/.../Necto/bot.cfg"],
     "existing_match_behavior": "Continue And Spawn"}

"Continue And Spawn" adds the bots to the match that's already running (your Rocket Plugin LAN match)
instead of restarting it, so your buddy stays connected.
"""
import json
import os
import sys
from pathlib import Path


def build_cfg(lineup: dict) -> str:
    bots = [("rlbot", 0, p) for p in lineup.get("blue", []) if p]
    bots += [("rlbot", 1, p) for p in lineup.get("orange", []) if p]
    if not bots:
        raise SystemExit("Pick at least one bot.")
    # RLBot still reads a config file for the human slot (only its car looks are used),
    # so point it at the first bot's config, like RLBotGUI does with a default.
    parts = [("human", lineup.get("human_team", 0), bots[0][2])] + bots

    lines = [
        "[RLBot Configuration]",
        "extension_path = None",
        "networking_role = none",
        "network_address = 127.0.0.1",
        "",
        "[Match Configuration]",
        f"num_participants = {len(parts)}",
        f"game_mode = {lineup.get('game_mode', 'Soccer')}",
        f"game_map = {lineup.get('game_map', 'DFHStadium')}",
        "skip_replays = False",
        "start_without_countdown = False",
        f"existing_match_behavior = {lineup.get('existing_match_behavior', 'Continue And Spawn')}",
        "enable_lockstep = False",
        "enable_rendering = False",
        "enable_state_setting = True",
        "auto_save_replay = False",
        "",
        "[Mutator Configuration]",
        "",
        "[Participant Configuration]",
    ]
    for i, (ptype, team, cfg) in enumerate(parts):
        lines += [
            f"participant_config_{i} = {Path(cfg).as_posix() if cfg else 'None'}",
            f"participant_team_{i} = {team}",
            f"participant_type_{i} = {ptype}",
            f"participant_bot_skill_{i} = 1.0",
            f"participant_loadout_config_{i} = None",
        ]
    return "\n".join(lines) + "\n"


def main():
    lineup_path = Path(sys.argv[1]).resolve()
    lineup = json.loads(lineup_path.read_text(encoding="utf-8"))
    cfg_path = lineup_path.with_name("rlbot.cfg")
    cfg_path.write_text(build_cfg(lineup), encoding="utf-8")

    from rlbot.setup_manager import SetupManager
    manager = SetupManager()
    manager.load_config(config_location=str(cfg_path))
    names = [b.name for b in manager.bot_bundles if b is not None] if getattr(manager, "bot_bundles", None) else []
    print(f"Lineup OK: {len(manager.match_config.player_configs)} players {names}")

    if "--check" in sys.argv:
        return

    print("Connecting to Rocket League (it starts in RLBot mode if it isn't running)...")
    os.chdir(cfg_path.parent)
    manager.connect_to_game()
    manager.launch_early_start_bot_processes()
    manager.start_match()
    manager.launch_bot_processes()
    print("\nBots are running. Keep this window open while you play; close it to remove the bots.")
    manager.infinite_loop()


if __name__ == "__main__":
    main()
