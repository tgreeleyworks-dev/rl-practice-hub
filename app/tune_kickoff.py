"""Speedflip kickoff tuner.

    python tune_kickoff.py            -> starts a bot-only match (takes over Rocket League!) and tunes
    (RLBotServer runs this file again as the "tuner" bot, with --bot)

The tuner bot resets its car to each kickoff spawn with state setting, runs kickoff.Kickoff in forced
mode, and measures time to reach the ball, speed at contact and whether the car is wheels-down. A simple
coordinate search then adjusts the timings; the best values go to kickoff_params.json (used by every bot).
"""
import json
import math
import os
import random
import sys
import time
from pathlib import Path

APP = Path(__file__).resolve().parent
sys.path.insert(0, str(APP))
import kickoff  # noqa: E402

RUN = Path(os.environ["LOCALAPPDATA"]) / "RLBot5" / "lan-run"
LOG = RUN / "logs" / "kickoff-tune.log"
RESULT = RUN / "kickoff-tune-result.json"
AGENT = "lan/kickoff-tuner"
DIAG = (RUN / "kickoff-diag.flag").exists()

SPAWNS = {   # blue spawns, yaw facing the kickoff direction
    "diag_r": ((-2048, -2560), 0.25 * math.pi, "diag"),
    "diag_l": ((2048, -2560), 0.75 * math.pi, "diag"),
    "off_r": ((-256, -3840), 0.5 * math.pi, "off"),
    "off_l": ((256, -3840), 0.5 * math.pi, "off"),
    "back": ((0, -4608), 0.5 * math.pi, "back"),
}


def log(msg):
    LOG.parent.mkdir(parents=True, exist_ok=True)
    with open(LOG, "a", encoding="utf-8") as f:
        f.write(time.strftime("%H:%M:%S ") + msg + "\n")


# ----------------------------------------------------------------------------- the tuner bot
def run_bot():
    from rlbot import flat
    from rlbot.managers import Bot

    class Tuner(Bot):
        def initialize(self):
            self.params = kickoff.load_params()
            self.best = {}                 # kind -> (score, params)
            self.queue = []
            self.state = "idle"
            self.trial = None
            self.results = []
            self.plan()
            log(f"tuner ready, start params {self.params}")

        # search plan: baseline for each spawn, then coordinate search per parameter
        def plan(self):
            self.queue = [(name, dict(self.params)) for name in SPAWNS]
            self.search = [("aim_off", [-0.12, -0.06, 0.06, 0.12]),
                           ("t_jump", [-0.03, -0.015, 0.015]),
                           ("cancel_roll", [0.3, 0.6]),
                           ("t_cancel", [-0.2, -0.1, 0.1]),
                           ("v_jump_diag", [-150, -75, 75, 150]),
                           ("v_jump_off", [-150, -75, 75, 150]),
                           ("v_jump_back", [-150, -75, 75, 150]),
                           ("aim_off", [-0.03, 0.03]),
                           ("v_jump_diag", [-40, 40]), ("v_jump_off", [-40, 40]), ("v_jump_back", [-40, 40])]
            self.base_scores = None

        def spawns_for(self, key):
            if key.startswith("v_jump_"):
                kind = key[len("v_jump_"):]
                return [n for n, s in SPAWNS.items() if s[2] == kind]
            return list(SPAWNS)

        def score(self, res):
            # time to the ball; a miss scores by how close it got
            s = res["t_touch"] if res["t_touch"] else 3.6 + res.get("min_dist", 3000) / 1000
            if not res["upright"]:
                s += 0.35
            return s

        def next_trial(self):
            if not self.queue:
                self.advance_search()
            if not self.queue:
                return None
            return self.queue.pop(0)

        def advance_search(self):
            # evaluate the batch we just ran
            if self.results and self.pending:
                key, variants = self.pending
                by_var = {}
                for r in self.results:
                    by_var.setdefault(r["var"], []).append(self.score(r))
                avg = {v: sum(x) / len(x) for v, x in by_var.items()}
                best_v = min(avg, key=avg.get)
                log(f"search {key}: " + ", ".join(f"{v}={avg[v]:.3f}" for v in sorted(avg)) + f" -> {best_v}")
                if best_v != "base":
                    self.params[key] = variants[best_v]
                    self.save()
            self.results = []
            self.pending = None
            if not self.search:
                self.finish()
                return
            key, deltas = self.search.pop(0)
            variants = {"base": self.params[key]}
            for d in deltas:
                variants[f"{d:+g}"] = round(self.params[key] + d, 4)
            self.pending = (key, variants)
            for vname, val in variants.items():
                for sp in self.spawns_for(key):
                    p = dict(self.params)
                    p[key] = val
                    self.queue.append((sp, p, vname))

        def save(self):
            (APP / "kickoff_params.json").write_text(json.dumps(self.params, indent=1), encoding="utf-8")

        def finish(self):
            if not DIAG:
                self.save()
            RESULT.write_text(json.dumps({"params": self.params, "done": time.time()}, indent=1), encoding="utf-8")
            log(f"DONE params {self.params}")
            self.state = "done"

        def reset_to(self, spawn):
            (x, y), yaw, _ = SPAWNS[spawn]
            self.set_game_state_parts(
                balls={0: flat.DesiredBallState(physics=flat.DesiredPhysics(
                    location=flat.Vector3Partial(x=0, y=0, z=92.75), velocity=flat.Vector3Partial(x=0, y=0, z=0),
                    angular_velocity=flat.Vector3Partial(x=0, y=0, z=0)))},
                cars={self.index: flat.DesiredCarState(physics=flat.DesiredPhysics(
                    location=flat.Vector3Partial(x=x, y=y, z=17.0), rotation=flat.RotatorPartial(pitch=0, yaw=yaw, roll=0),
                    velocity=flat.Vector3Partial(x=0, y=0, z=0), angular_velocity=flat.Vector3Partial(x=0, y=0, z=0)),
                    boost_amount=33.3)})

        def get_output(self, packet) -> flat.ControllerState:
            idle = flat.ControllerState()
            phase = str(packet.match_info.match_phase).split(".")[-1]
            t = float(packet.match_info.seconds_elapsed)
            me = packet.players[self.index]
            if phase in ("Kickoff",):           # real kickoff: just hit the ball so play goes live
                loc, bl = me.physics.location, packet.balls[0].physics.location
                ang = math.atan2(bl.y - loc.y, bl.x - loc.x)
                return flat.ControllerState(throttle=1, boost=True, steer=kickoff.clamp(3 * kickoff.norm(ang - me.physics.rotation.yaw)))
            if phase != "Active" or self.state == "done":
                return idle
            if self.state == "idle":
                if not hasattr(self, "pending"):
                    self.pending = None
                    self.queue = [(n, dict(self.params), "base") for n in (["diag_r", "back"] if DIAG else SPAWNS)]
                    self.pending = ("_baseline", {"base": None})
                    if DIAG:
                        self.search = []
                nt = self.next_trial()
                if nt is None:
                    return idle
                self.trial = {"spawn": nt[0], "params": nt[1], "var": nt[2] if len(nt) > 2 else "base"}
                self.reset_to(nt[0])
                self.state = "settle"
                self.ts = t
                return idle
            if self.state == "settle":
                if t - self.ts < 0.6:
                    return idle
                # drive the whole way to the ball when measuring (no hand-off to a bot here)
                k = kickoff.Kickoff(self.index, 22, 0.0, params={**self.trial["params"], "handoff_dist": 0}, rng=random.Random())
                k.force = True
                k.fixed_style = "speedflip"
                self.k = k
                self.t0 = t
                self.min_d = 9e9
                self.state = "run"
            if self.state == "run":
                bl = packet.balls[0].physics
                loc = me.physics.location
                d = math.sqrt((bl.location.x - loc.x) ** 2 + (bl.location.y - loc.y) ** 2 + (bl.location.z - loc.z) ** 2)
                bv = math.sqrt(bl.velocity.x ** 2 + bl.velocity.y ** 2 + bl.velocity.z ** 2)
                el = t - self.t0
                self.min_d = min(self.min_d, d)
                if bv > 150 or d < 160 or el > 3.6:
                    v = me.physics.velocity
                    rot = me.physics.rotation
                    on_ground = str(me.air_state).split(".")[-1] == "OnGround"
                    res = {"spawn": self.trial["spawn"], "var": self.trial["var"],
                           "t_touch": round(el, 3) if el <= 3.6 else None,
                           "speed": round(math.sqrt(v.x ** 2 + v.y ** 2 + v.z ** 2)), "min_dist": round(self.min_d),
                           "upright": on_ground and abs(rot.roll) < 0.35 and abs(rot.pitch) < 0.35}
                    self.results.append(res)
                    log(f"trial {res}")
                    self.state = "idle"
                    return idle
                c = self.k.feed(packet, t)
                if DIAG and int(el * 120) % 6 == 0:
                    r_ = me.physics.rotation
                    v_ = me.physics.velocity
                    ang_ = math.atan2(bl.location.y - loc.y, bl.location.x - loc.x)
                    log(f"  t={el:.2f} st={self.k.state} pos=({loc.x:.0f},{loc.y:.0f},{loc.z:.0f}) spd={math.hypot(v_.x, v_.y):.0f} "
                        f"yaw={r_.yaw:.2f} toBall={ang_:.2f} pitch={r_.pitch:.2f} roll={r_.roll:.2f} air={str(me.air_state).split('.')[-1]} "
                        f"in={None if c is None else {k: round(v, 2) if isinstance(v, float) else v for k, v in c.items() if v}}")
                if c is None:   # handed off: keep driving at the ball
                    ang = math.atan2(bl.location.y - loc.y, bl.location.x - loc.x)
                    return flat.ControllerState(throttle=1, boost=True, steer=kickoff.clamp(3 * kickoff.norm(ang - me.physics.rotation.yaw)))
                return flat.ControllerState(throttle=c["throttle"], steer=c["steer"], pitch=c["pitch"], yaw=c["yaw"],
                                            roll=c["roll"], jump=c["jump"], boost=c["boost"], handbrake=c["handbrake"])
            return idle

    Tuner(AGENT).run()


# ----------------------------------------------------------------------------- start the tuning match
def start_match():
    sys.path.insert(0, str(APP))
    from lineup import pythonw, short_path
    from rlbot.managers import MatchManager
    import hub

    toml_bot = RUN / "kickoff-tuner.bot.toml"
    toml_bot.write_text(
        "[settings]\n"
        f"agent_id = '{AGENT}'\n"
        "name = 'Kickoff Tuner'\n"
        f"root_dir = '{str(APP).replace(chr(92), '/')}'\n"
        f"run_command = '{pythonw()} {short_path(APP / 'tune_kickoff.py')} --bot'\n", encoding="utf-8")
    match = RUN / "kickoff-tune-match.toml"
    match.write_text(
        "[rlbot]\nlauncher = \"NoLaunch\"\nauto_start_agents = true\nwait_for_agents = true\n\n"
        "[match]\ngame_mode = \"Soccar\"\ngame_map_upk = \"Stadium_P\"\nexisting_match_behavior = \"Restart\"\n"
        "enable_rendering = false\nenable_state_setting = true\nskip_replays = true\n\n"
        "[mutators]\nmatch_length = \"Unlimited\"\n\n"
        f"[[cars]]\nteam = \"Blue\"\ntype = \"RLBot\"\nconfig_file = '{str(toml_bot).replace(chr(92), '/')}'\n",
        encoding="utf-8")
    RESULT.unlink(missing_ok=True)
    LOG.unlink(missing_ok=True)
    hub.S.start_server()
    mm = MatchManager(hub.SERVER_EXE)
    mm.start_match(match, wait_for_start=False)
    print("Tuning match started. Progress:", LOG)


if __name__ == "__main__":
    if "--bot" in sys.argv:
        run_bot()
    else:
        start_match()
