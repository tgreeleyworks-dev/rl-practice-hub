"""Scripted speedflip kickoff, used by humanizer.py for any bot.

At kickoff the car closest to the ball on each team goes (left goes on a tie). If that car is one of ours,
this controller drives it instead of the bot:
  drive  - full throttle + boost, aimed slightly off the ball to the side opposite the flip
  jump   - first jump
  gap    - release jump, stick already diagonal
  dodge  - second jump with the stick diagonal forward -> diagonal flip
  cancel - stick pulled back to cancel the flip's forward rotation
  land   - turn the car wheels-down and keep boosting
  go     - back on the ground: drive at the ball
then hands the car back to the bot shortly before the 50/50.

Tunable numbers live in kickoff_params.json next to this file (written by the tuning tool).
RLBot coordinates: yaw increases counter-clockwise = to the car's left; steer/yaw input +1 = right.
"""
import json
import math
import random
from pathlib import Path

DEFAULTS = {
    "aim_off": 0.24,          # rad aimed off the ball, away from the flip side
    "v_jump_diag": 1000, "v_jump_off": 1120, "v_jump_back": 1200,
    "t_jump": 0.065,          # first jump hold
    "t_gap": 0.025,
    "t_dodge": 0.03,
    "t_cancel": 0.55,         # hold the cancel
    "cancel_roll": 0.0,       # air-roll input during the cancel (x flip side) to stop the barrel roll
    "slide_height": 45,       # start holding powerslide below this height on the way down
    "t_slide": 0.05,          # minimum powerslide after touchdown (then until lined up, max 0.5 s)
    "handoff_dist": 900,
    "max_time": 3.2,
    "steer_k": 3.0,
}


def load_params():
    p = dict(DEFAULTS)
    f = Path(__file__).with_name("kickoff_params.json")
    if f.exists():
        try:
            p.update(json.loads(f.read_text(encoding="utf-8")))
        except (OSError, ValueError):
            pass
    return p


def norm(a):
    while a > math.pi:
        a -= 2 * math.pi
    while a < -math.pi:
        a += 2 * math.pi
    return a


def clamp(v, lo=-1.0, hi=1.0):
    return max(lo, min(hi, v))


def speedflip_chance(rank: int) -> float:
    """Kickoffs are pro-level for every bot, whatever its rank (the rank only affects normal play)."""
    return 1.0


# Pro-style variety. "replay" plays back a recorded full-strength kickoff (record_kickoffs.py) picked at random
# from the fastest ones for this spawn, sometimes mirrored; "delay" is the same but starting a moment late.
STYLES = (("replay", 0.9), ("delay", 0.10))
SPAWNS = {"diag_r": (-2048, -2560), "diag_l": (2048, -2560), "off_r": (-256, -3840), "off_l": (256, -3840), "back": (0, -4608)}
MIRROR = {"diag_r": "diag_l", "diag_l": "diag_r", "off_r": "off_l", "off_l": "off_r", "back": "back"}
_LIB = None


def library():
    global _LIB
    if _LIB is None:
        f = Path(__file__).with_name("kickoff_library.json")
        try:
            _LIB = json.loads(f.read_text(encoding="utf-8")) if f.exists() else {}
        except (OSError, ValueError):
            _LIB = {}
    return _LIB


def spawn_key(x, y, team):
    s = 1 if team == 0 else -1
    nx, ny = s * x, s * y
    k = min(SPAWNS, key=lambda n: (SPAWNS[n][0] - nx) ** 2 + (SPAWNS[n][1] - ny) ** 2)
    return k if math.hypot(SPAWNS[k][0] - nx, SPAWNS[k][1] - ny) < 250 else None


def pick_recording(key, rng):
    """A recorded kickoff for this spawn: random among the fastest (within 0.06 s of the best), mirrored ones included."""
    lib = library()
    cands = [(s, False) for s in lib.get(key, [])] + [(s, True) for s in lib.get(MIRROR.get(key, ""), [])]
    cands = [c for c in cands if c[0].get("inputs")]
    if not cands:
        return None
    best = min(c[0]["t_touch"] for c in cands)
    pool = [c for c in cands if c[0]["t_touch"] <= best + 0.06]
    return rng.choice(pool)


def pick_style(rng):
    r, acc = rng.random(), 0.0
    for name, w in STYLES:
        acc += w
        if r < acc:
            return name
    return "replay"


class Kickoff:
    """One per car we control. feed(packet, t) -> controls dict or None (None = let the bot drive)."""

    def __init__(self, index: int, rank: int, reaction_s: float, params=None, rng=None):
        self.index = index
        self.rank = rank
        self.reaction = reaction_s
        self.p = params or load_params()
        self.rng = rng or random.Random()
        self.state = None
        self.t0 = 0.0
        self.ts = 0.0
        self.flip_dir = 1
        self.kind = "diag"
        self.prev_rot = None
        self.prev_t = None
        self.last_phase = None
        self.force = False        # tuning tool: run without a real kickoff phase
        self.fixed_style = None   # tuning tool: always "speedflip"
        self.style = "speedflip"

    # ---------------------------------------------------------------- decision at kickoff start
    def _is_taker(self, pkt) -> bool:
        me = pkt.players[self.index]
        team = me.team
        s = 1 if team == 0 else -1
        ball = pkt.balls[0].physics.location
        mates = [(i, p) for i, p in enumerate(pkt.players) if p.team == team]

        def key(ip):
            loc = ip[1].physics.location
            d = math.hypot(loc.x - ball.x, loc.y - ball.y)
            return (round(d / 50), -s * loc.x)   # closest; tie -> left (blue's left is +x)
        return min(mates, key=key)[0] == self.index

    def start(self, pkt, t):
        me = pkt.players[self.index].physics.location
        ball = pkt.balls[0].physics.location
        d = math.hypot(me.x - ball.x, me.y - ball.y)
        self.kind = "diag" if d < 3500 else ("off" if d < 4200 else "back")
        team = pkt.players[self.index].team
        s = 1 if team == 0 else -1
        self.flip_dir = 1 if s * me.x >= 0 else -1
        self.style = self.fixed_style or pick_style(self.rng)
        self.frame0 = int(pkt.match_info.frame_num)
        self.rec = None
        if self.style in ("replay", "delay"):
            self.rec = pick_recording(spawn_key(me.x, me.y, team), self.rng)
            if self.rec is None:
                self.style = "speedflip"                     # no recording yet: scripted fallback
        if self.kind == "back" or (self.style == "speedflip" and self.rng.random() < 0.3):
            self.flip_dir = self.rng.choice((-1, 1))      # mix up the flip side
        self.state = "replay" if self.rec else "wait"
        self.t0 = t
        self.ts = t
        self.ptr = 0
        # pro reaction to "GO" (not slowed by the bot's rank); a delayed kickoff waits on purpose
        self.delay = self.rng.uniform(0.0, 0.03) + (self.rng.uniform(0.25, 0.45) if self.style == "delay" else 0.0)
        self.delay_frames = int(round(self.delay * 120)) if self.style == "delay" else 0

    # ---------------------------------------------------------------- per packet
    def feed(self, pkt, t):
        phase = str(pkt.match_info.match_phase).split(".")[-1]
        if self.index >= len(pkt.players):
            return None
        kick_now = phase == "Kickoff" or self.force
        if kick_now and self.last_phase not in ("Kickoff",) and self.state is None:
            me = pkt.players[self.index]
            soccar_spawn = self.force or spawn_key(me.physics.location.x, me.physics.location.y, me.team) is not None
            if soccar_spawn and (self.force or self._is_taker(pkt)) and self.rng.random() < speedflip_chance(self.rank):
                self.start(pkt, t)
            else:
                self.state = "skip"
        self.last_phase = "Kickoff" if kick_now else phase
        if not kick_now and self.state not in (None, "replay", "go", "slide", "land", "cancel", "dodge", "gap", "jump", "drive", "wait"):
            self.state = None
        if self.state in (None, "skip", "done"):
            if not kick_now:
                self.state = None
            return None
        return self._control(pkt, t)

    def _enter(self, state, t):
        self.state = state
        self.ts = t

    def _control(self, pkt, t):
        P = self.p
        me = pkt.players[self.index]
        ph = me.physics
        loc, vel, rot = ph.location, ph.velocity, ph.rotation
        ball = pkt.balls[0].physics
        bl = ball.location
        speed = math.sqrt(vel.x ** 2 + vel.y ** 2 + vel.z ** 2)
        dist = math.sqrt((bl.x - loc.x) ** 2 + (bl.y - loc.y) ** 2)
        ang_ball = math.atan2(bl.y - loc.y, bl.x - loc.x)
        on_ground = str(me.air_state).split(".")[-1] == "OnGround"
        el = t - self.t0
        ball_moved = math.sqrt(ball.velocity.x ** 2 + ball.velocity.y ** 2) > 150
        c = {"throttle": 1.0, "steer": 0.0, "pitch": 0.0, "yaw": 0.0, "roll": 0.0, "jump": False, "boost": True, "handbrake": False}

        if el > P["max_time"] or ball_moved or (self.state == "go" and dist < P["handoff_dist"]):
            self.state = "done"
            return None

        if self.state == "replay":
            if ball_moved:
                self.state = "done"
                return None
            sample, mirror = self.rec
            rows = sample["inputs"]
            off = int(pkt.match_info.frame_num) - self.frame0 - self.delay_frames
            if off < 0:
                return {**c, "throttle": 0.0, "boost": False}
            while self.ptr + 1 < len(rows) and rows[self.ptr + 1][0] <= off:
                self.ptr += 1
            if off > rows[-1][0] + 3:
                self.state = "done"          # recording over: the bot takes it from here
                return None
            _, thr, st, pi, ya, ro, j, b, hb = rows[self.ptr]
            m = -1.0 if mirror else 1.0
            return {"throttle": thr, "steer": m * st, "pitch": pi, "yaw": m * ya, "roll": m * ro,
                    "jump": bool(j), "boost": bool(b), "handbrake": bool(hb)}

        def steer_to(angle):   # measured in game: steer +1 increases yaw
            return clamp(P["steer_k"] * norm(angle - rot.yaw))

        if self.state == "wait":
            if el < self.delay:
                return {**c, "throttle": 0.0, "boost": False}
            self._enter("drive", t)
        if self.state == "drive":
            vj = P["v_jump_" + self.kind]
            if self.style == "front":      # straight front flip: no aim offset, flip a bit later
                self.flip_dir = 0
                vj += 250
            # the flip pushes the car toward +yaw for flip_dir=+1, so aim the other way first
            target = ang_ball - self.flip_dir * P["aim_off"]
            c["steer"] = steer_to(target)
            if speed >= vj:
                self._enter("jump", t)
            else:
                return c
        if self.state == "jump":
            c["jump"] = True
            if t - self.ts >= P["t_jump"]:
                self._enter("gap", t)
            else:
                return c
        if self.state == "gap":
            c.update(pitch=-1.0, yaw=float(self.flip_dir), steer=float(self.flip_dir))
            if t - self.ts >= P["t_gap"]:
                self._enter("dodge", t)
            else:
                return c
        if self.state == "dodge":
            c.update(jump=True, pitch=-1.0, yaw=float(self.flip_dir), steer=float(self.flip_dir))
            if t - self.ts >= P["t_dodge"]:
                self._enter("cancel", t)
            else:
                return c
        if self.state == "cancel":
            if self.style == "front":      # a front flip isn't cancelled
                c.update(pitch=0.0, yaw=0.0, roll=0.0)
            else:
                c.update(pitch=1.0, yaw=0.0, roll=P["cancel_roll"] * self.flip_dir)
            if t - self.ts >= P["t_cancel"] or on_ground:
                self._enter("land", t)
            else:
                return c
        if self.state == "land":
            if on_ground:
                self._enter("slide", t)
            else:
                # PD to wheels-down, nose level, facing the ball
                dt = max(1e-3, (t - self.prev_t)) if self.prev_t else 1 / 120
                pr = self.prev_rot or (rot.pitch, rot.yaw, rot.roll)
                roll_rate = norm(rot.roll - pr[2]) / dt
                pitch_rate = norm(rot.pitch - pr[0]) / dt
                c["roll"] = clamp(-2.5 * rot.roll - 0.35 * roll_rate)
                # pitching while rolled on its side swings the car sideways: level the roll first
                c["pitch"] = clamp(-2.5 * rot.pitch - 0.35 * pitch_rate) if abs(rot.roll) < 0.6 else 0.0
                # yaw only once roughly level (on its side, yaw input turns the car the wrong way)
                c["yaw"] = clamp(2.0 * norm(ang_ball - rot.yaw)) if abs(rot.roll) < 0.5 else 0.0
                c["boost"] = abs(rot.roll) < 0.6 and abs(rot.pitch) < 0.5
                if loc.z < P["slide_height"]:      # about to touch down: hold powerslide for the landing
                    c["handbrake"] = True
                    c["yaw"] = 0.0
                self.prev_rot, self.prev_t = (rot.pitch, rot.yaw, rot.roll), t
                return c
        err = norm(ang_ball - rot.yaw)
        if self.state == "slide":                  # powerslide after landing until the nose points at the ball
            c["handbrake"] = True
            c["steer"] = 1.0 if err > 0 else -1.0
            c["boost"] = abs(err) < 0.6
            if (t - self.ts >= P["t_slide"] and abs(err) < 0.15) or t - self.ts > 0.5:
                self._enter("go", t)
            else:
                return c
        if self.state == "go":
            c["steer"] = steer_to(ang_ball)
            c["handbrake"] = abs(err) > 0.5 and dist > 400     # quick slide-turn if still well off line
            return c
        return None
