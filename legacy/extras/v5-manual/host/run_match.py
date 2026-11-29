"""Start the LAN match from match.toml without the GUI (optional - RLBot GUI can load the same file).

Run from the host folder with the rlbot v5 Python package installed:
    python run_match.py

NOTE: MatchManager is from the RLBot v5 python-interface, but I couldn't confirm its exact
method names against the docs. If this errors, load match.toml in RLBot GUI instead.
"""
from pathlib import Path

from rlbot.managers import MatchManager

HERE = Path(__file__).parent

if __name__ == "__main__":
    manager = MatchManager()
    manager.ensure_server_started()
    manager.start_match(HERE / "match.toml")
    print("Match config sent. The match waits until the buddy's bot connects.")
    input("Press Enter to quit this launcher...")
