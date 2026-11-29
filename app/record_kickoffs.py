"""Record pro-level kickoffs to copy.

    python record_kickoffs.py [--kickoffs 40]

Starts a 1v1 of full-strength (SSL) Kilobyte vs itself (takes over Rocket League!), records every car's exact
controller inputs frame by frame from "GO" until the ball is hit, then scores a goal with state setting to
get the next kickoff. Each kickoff gives two samples (one per team). Samples are stored in the team's own
frame under the spawn they started from, in kickoff_library.json; kickoff.py replays them for any bot.
"""
import json
import math
import os
import sys
import time
from pathlib import Path

APP = Path(__file__).resolve().parent
sys.path.insert(0, str(APP))
RUN = Path(os.environ["LOCALAPPDATA"]) / "RLBot5" / "lan-run"
LOG = RUN / "logs" / "kickoff-record.log"
LIB = APP / "kickoff_library.json"
KB = Path(os.environ["LOCALAPPDATA"]) / "RLBot5" / "bots" / "bob_build_x86_64-windows" / "KilobyteReduced"

SPAWNS = {"diag_r": (-2048, -2560), "diag_l": (2048, -2560), "off_r": (-256, -3840), "off_l": (256, -3840), "back": (0, -4608)}


def log(msg):
    LOG.parent.mkdir(parents=True, exist_ok=True)
    with open(LOG, "a", encoding="utf-8") as f:
        f.write(time.strftime("%H:%M:%S ") + msg + "\n")


def spawn_key(x, y, team):
    s = 1 if team == 0 else -1
    nx, ny = s * x, s * y
    k = min(SPAWNS, key=lambda n: (SPAWNS[n][0] - nx) ** 2 + (SPAWNS[n][1] - ny) ** 2)
    return k if math.hypot(SPAWNS[k][0] - nx, SPAWNS[k][1] - ny) < 200 else None


def main():
    from rlbot import flat
    from rlbot.managers import MatchManager
    import hub

    want = int(sys.argv[sys.argv.index("--kickoffs") + 1]) if "--kickoffs" in sys.argv else 40
    # full-strength Kilobyte, no wrapper (its own kickoffs, unmodified)
    text = (KB / "bot.toml").read_text(encoding="utf-8")
    import re
    text = re.sub(r"(?m)^run_command\s*=.*$", "run_command = 'x86_64-pc-windows-msvc\\\\GGLBot.exe --skill=22 --no-ui'", text)
    text = re.sub(r'(?m)^name\s*=.*$', 'name = "Kilobyte"', text)
    raw = KB / "lan-ssl-raw.toml"
    raw.write_text(text, encoding="utf-8")
    match = RUN / "kickoff-record-match.toml"
    car = f"config_file = '{str(raw).replace(chr(92), '/')}'\n"
    test = "--test" in sys.argv      # --test <blue bot.toml> <orange bot.toml> <rank>: time real kickoffs, save nothing
    if test:
        import lineup
        i = sys.argv.index("--test")
        rank = int(sys.argv[i + 3])
        blue = lineup.variant(sys.argv[i + 1], rank, "human")
        orange = lineup.variant(sys.argv[i + 2], rank, "human")
        car_b = f"config_file = '{blue.replace(chr(92), '/')}'\n"
        car_o = f"config_file = '{orange.replace(chr(92), '/')}'\n"
    else:
        car_b = car_o = car
    match.write_text(
        "[rlbot]\nlauncher = \"NoLaunch\"\nauto_start_agents = true\nwait_for_agents = true\n\n"
        "[match]\ngame_mode = \"Soccar\"\ngame_map_upk = \"Stadium_P\"\nexisting_match_behavior = \"Restart\"\n"
        "enable_rendering = false\nenable_state_setting = true\nskip_replays = true\n\n"
        "[mutators]\nmatch_length = \"Unlimited\"\n\n"
        f"[[cars]]\nteam = \"Blue\"\ntype = \"RLBot\"\n{car_b}\n[[cars]]\nteam = \"Orange\"\ntype = \"RLBot\"\n{car_o}",
        encoding="utf-8")
    if not test:
        LOG.unlink(missing_ok=True)

    lib = json.loads(LIB.read_text(encoding="utf-8")) if LIB.exists() else {}
    st = {"cap": None, "frame0": 0, "touch_frame": None, "after": None, "kickoffs": 0, "scored_at": None}

    def on_packet(p):
        phase = str(p.match_info.match_phase).split(".")[-1]
        frame = int(p.match_info.frame_num)
        if phase == "Kickoff":
            if st["cap"] is None:
                st["cap"] = {}
                st["frame0"] = frame
                st["touch_frame"] = None
                for i, pl in enumerate(p.players):
                    loc = pl.physics.location
                    st["cap"][i] = {"team": int(pl.team), "key": spawn_key(loc.x, loc.y, int(pl.team)), "inputs": [],
                                    "last": -1}
            off = frame - st["frame0"]
            for i, pl in enumerate(p.players):
                c = st["cap"].get(i)
                if c is None or c["last"] == off:
                    continue
                c["last"] = off
                li = pl.last_input
                c["inputs"].append([off, round(li.throttle, 3), round(li.steer, 3), round(li.pitch, 3), round(li.yaw, 3),
                                    round(li.roll, 3), int(li.jump), int(li.boost), int(li.handbrake)])
        elif st["cap"] is not None and st["after"] is None:
            # kickoff over (ball hit): keep the cars that reached the ball
            bl = p.balls[0].physics.location
            tf = frame - st["frame0"]
            st["kickoffs"] += 1
            for i, c in st["cap"].items():
                pl = p.players[i]
                loc = pl.physics.location
                d = math.sqrt((loc.x - bl.x) ** 2 + (loc.y - bl.y) ** 2 + (loc.z - bl.z) ** 2)
                v = pl.physics.velocity
                if test:
                    log(f"TEST kickoff {st['kickoffs']}: {pl.name} {c['key']} touch {round(tf / 120, 3)}s dist {round(d)}")
                    continue
                if c["key"] and d < 400 and c["inputs"]:
                    sample = {"t_touch": round(tf / 120, 3), "speed": round(math.sqrt(v.x ** 2 + v.y ** 2)), "inputs": c["inputs"]}
                    lib.setdefault(c["key"], []).append(sample)
                    log(f"kickoff {st['kickoffs']}: {c['key']} team {c['team']} touch {sample['t_touch']}s speed {sample['speed']} ({len(c['inputs'])} frames)")
            if not test:
                LIB.write_text(json.dumps(lib), encoding="utf-8")
            st["cap"] = None
            st["after"] = time.time()
        if st["after"] and time.time() - st["after"] > 0.8 and phase == "Active":
            # score to get the next kickoff
            mm.set_game_state_parts(balls={0: flat.DesiredBallState(physics=flat.DesiredPhysics(
                location=flat.Vector3Partial(x=0, y=5300, z=320), velocity=flat.Vector3Partial(x=0, y=1500, z=0)))})
            st["after"] = None

    hub.S.start_server()
    mm = MatchManager(hub.SERVER_EXE)
    mm.rlbot_interface.packet_handlers.append(on_packet)
    mm.start_match(match, wait_for_start=False)
    log(f"recording {want} kickoffs")
    while st["kickoffs"] < want:
        time.sleep(1)
    counts = {k: len(v) for k, v in lib.items()}
    log(f"DONE {counts}")
    mm.disconnect()


if __name__ == "__main__":
    main()
