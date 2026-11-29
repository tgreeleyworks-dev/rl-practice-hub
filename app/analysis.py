"""Play-by-play match analysis -> coaching report for each human player.

The recording (recorder.py) has every car, the ball, boost and touches ~30x a second. This module:
  1. breaks the match into plays: touches, challenges (50/50s), missed touches, shots, saves, goals,
     double commits, rotations after touches, kickoffs, boost steals;
  2. judges each play (good / bad / neutral) and, for every goal against, works out what went wrong
     and who was involved;
  3. turns each player's own plays into a timeline, recurring patterns (with match times to check in
     the replay), strengths, and things to think about - plus season-style stats vs GC ranges.

Field: x +-4096, y +-5120 (blue defends y=-5120), z up; units are uu; supersonic ~2200 uu/s.
Detection uses geometry/heuristics, so individual calls can be wrong; patterns over a game are reliable.
"""
import json
import math
from pathlib import Path

HZ = 30
GOAL_Y = 5120
GOAL_HALF_W = 893
GOAL_H = 642
BIG_PADS = [(3072, 4096), (-3072, 4096), (3072, -4096), (-3072, -4096), (3584, 0), (-3584, 0)]
PLAY = {"active", "kickoff"}
PSYONIX_BOTS = set("""Armstrong Bandit Beast Boomer Buzz Casper Caveman C-Block Centice Chipper Cougar Dude Foamer Fury
Gerwin Goose Heater Hollywood Hound Iceman Imp Jester Junker Khan Marley Maverick Merlin Middy Mountain Myrtle Outlaw
Poncho Rainmaker Raja Rex Roundhouse Sabretooth Saltie Samara Scout Shepard Slider Squall Sticks Stinger Storm Sultan
Sundown Swabbie Tex Tusk Viper Wolfman Yuri""".split())

# Compared against real players: middle 50% (25th-75th percentile) per playlist and rank, from
# ballchasing.com population stats (benchmarks.json). metric: (label, unit, higher_is_better or None)
BENCH_META = {
    "avg_speed":       ("Average speed", " uu/s", True),
    "supersonic_pct":  ("Time supersonic", "%", True),
    "zero_boost_pct":  ("Time with no boost", "%", False),
    "avg_boost":       ("Average boost", "", None),
    "behind_ball_pct": ("Time goal-side of the ball", "%", True),
    "air_pct":         ("Time in the air", "%", None),
}
BENCH_FILE = Path(__file__).resolve().parent / "benchmarks.json"
_bench_cache = None
DEFAULT_RANK = "19"      # Grand Champion


def benchmarks() -> dict:
    """benchmarks.json, reloaded when the division sampler updates it."""
    global _bench_cache
    try:
        mt = BENCH_FILE.stat().st_mtime
    except OSError:
        mt = 0
    if _bench_cache is None or _bench_cache[0] != mt:
        try:
            _bench_cache = (mt, json.loads(BENCH_FILE.read_text(encoding="utf-8")))
        except (OSError, ValueError):
            _bench_cache = (mt, {"data": {}, "ranks": {}, "playlists": {}})
    return _bench_cache[1]


def bench_for(playlist: str, rank: str) -> dict:
    """metric -> [p25, median, p75] for this playlist/rank; a metric missing at that rank (thin data)
    falls back to the nearest rank that has it."""
    data = benchmarks()["data"].get(playlist) or benchmarks()["data"].get("2v2", {})
    # rank keys: "1".."19" (19 = all GC), "19.1"-"19.3" GC divisions, "19.9" SSL, "999" pros
    order = sorted(data, key=float)
    if not order:
        return {}
    want = float(rank) if str(rank) in data else float(min(order, key=lambda r: abs(float(r) - float(rank))))
    out = {}
    for k in BENCH_META:
        have = [r for r in order if k in data[r]]
        if have:
            r = min(have, key=lambda r: (abs(float(r) - want), -float(r)))
            out[k] = data[r][k]
    return out


def playlist_for(mode: str | None, team_size: int) -> str:
    if mode in ("Snowday", "Rumble", "Hoops", "Dropshot"):
        return mode
    return f"{min(3, max(1, team_size))}v{min(3, max(1, team_size))}"


# ----------------------------------------------------------------------------- helpers
def fmt_clock(sec, ot=False):
    sec = max(0, int(round(sec or 0)))
    return ("+" if ot else "") + f"{sec // 60}:{sec % 60:02d}"


def s_of(team):          # attacking direction: blue attacks +y
    return 1 if team == 0 else -1


def d3(a, b):
    return math.sqrt((a[0] - b[0]) ** 2 + (a[1] - b[1]) ** 2 + (a[2] - b[2]) ** 2)


def speed(c):
    return math.sqrt(c[3] ** 2 + c[4] ** 2 + c[5] ** 2)


def closing(c, ball):
    dx, dy, dz = ball[0] - c[0], ball[1] - c[1], ball[2] - c[2]
    d = math.sqrt(dx * dx + dy * dy + dz * dz) or 1.0
    return (c[3] * dx + c[4] * dy + c[5] * dz) / d


def goal_side(c, ball, team):
    return s_of(team) * (c[1] - ball[1]) < 0


def third(y, team):
    v = s_of(team) * y
    return "defensive third" if v < -1707 else ("offensive third" if v > 1707 else "midfield")


def load(match_dir: Path):
    rows = []
    last_ball = [0, 0, 93, 0, 0, 0]
    with open(match_dir / "telemetry.jsonl", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                try:
                    r = json.loads(line)
                except ValueError:
                    continue
                if "c" not in r:
                    continue
                if "b" in r:
                    last_ball = r["b"]
                else:            # the ball is gone during the goal explosion: keep the row, freeze the ball
                    r["b"] = last_ball
                rows.append(r)
    players = json.loads((match_dir / "players.json").read_text(encoding="utf-8"))
    for p in players.values():   # Psyonix bots aren't flagged as bots by RLBot
        if p["name"] in PSYONIX_BOTS:
            p["bot"] = True
    fp = match_dir / "final_stats.json"
    final = json.loads(fp.read_text(encoding="utf-8")) if fp.exists() else {}
    return rows, players, final


# ----------------------------------------------------------------------------- the analyzer
class Match:
    def __init__(self, rows, players, final):
        self.R = rows
        self.P = players
        self.final = final
        self.team = {pid: p["team"] for pid, p in players.items()}
        self.name = {pid: p["name"] for pid, p in players.items()}
        self.mates = {pid: [q for q in players if q != pid and self.team[q] == self.team[pid]] for pid in players}
        self.opps = {pid: [q for q in players if self.team[q] != self.team[pid]] for pid in players}
        n = len(rows)
        self.play = [rows[i]["ph"] in PLAY for i in range(n)]
        # kickoff window: kickoff phase + first 2 s of play after it
        self.kick = [False] * n
        last_kick = -999
        for i, r in enumerate(rows):
            if r["ph"] == "kickoff":
                last_kick = i
            if r["ph"] == "kickoff" or (r["ph"] == "active" and i - last_kick < 2 * HZ):
                self.kick[i] = True
        self.events = []           # every judged play
        self.touches = []          # (i, pid)
        self.goals = []

    # -- small accessors
    def car(self, i, pid):
        return self.R[i]["c"].get(pid)

    def clock(self, i):
        r = self.R[i]
        return fmt_clock(r.get("clock"), r.get("ot"))

    def ev(self, i, pid, kind, verdict, text, **extra):
        e = {"i": i, "t": self.R[i]["t"], "clock": self.clock(i), "pid": pid, "kind": kind,
             "verdict": verdict, "text": text}
        e.update(extra)
        self.events.append(e)
        return e

    def idx_at(self, i, dt):
        """Row index dt seconds after (or before, if negative) row i."""
        return max(0, min(len(self.R) - 1, i + int(round(dt * HZ))))

    def next_touch(self, i, within, exclude_pid=None, after_t=None):
        t0 = self.R[i]["t"] if after_t is None else after_t
        for (j, pid) in self.touches:
            tj = self.R[j]["t"]
            if tj <= t0 + 0.05 or pid == exclude_pid and tj - t0 < 0.3:
                continue
            if tj - t0 > within:
                return None
            return (j, pid)
        return None

    def last_man(self, i, team):
        cars = self.R[i]["c"]
        ms = [p for p in cars if self.team.get(p) == team and not cars[p][10]]
        if not ms:
            return None
        return min(ms, key=lambda p: s_of(team) * cars[p][1])

    # -- 1. goals (moment the ball goes in = first row of the "goal" phase)
    def find_goals(self):
        R = self.R
        for i in range(1, len(R)):
            if R[i]["ph"] == "goal" and R[i - 1]["ph"] in PLAY:
                gi = i - 1
                sc0, sc1 = R[i - 1].get("sc", [0, 0]), R[i].get("sc", [0, 0])
                if sc1[0] > sc0[0]:
                    team = 0
                elif sc1[1] > sc0[1]:
                    team = 1
                else:
                    team = 0 if R[gi]["b"][1] > 0 else 1
                self.goals.append({"i": gi, "team": team})

    # -- 2. touches
    def find_touches(self):
        for i, r in enumerate(self.R):
            if not self.play[i]:
                continue
            for pid in r.get("tch", {}):
                if pid in self.team:
                    self.touches.append((i, pid))

    # -- 3. challenges (contested touches)
    def find_challenges(self):
        last = {}
        for (i, pid) in self.touches:
            if self.kick[i] or i - last.get(pid, -999) < HZ:
                continue
            ball = self.R[i]["b"]
            team = self.team[pid]
            opp_near = [o for o in self.opps[pid] if self.car(i, o) and d3(self.car(i, o), ball) < 450]
            if not opp_near:
                continue
            last[pid] = i
            nt = self.next_touch(i, 2.5)
            j = self.idx_at(i, 1.2)
            push = s_of(team) * (self.R[j]["b"][1] - ball[1])
            if nt and self.team[nt[1]] == team:
                outcome = "won"
            elif nt and self.team[nt[1]] != team and push < 300:
                outcome = "lost"
            else:
                outcome = "won" if push > 600 else ("lost" if push < -600 else "even")
            covered = any(self.car(i, m) and goal_side(self.car(i, m), ball, team) and
                          s_of(team) * self.car(i, m)[1] < s_of(team) * ball[1] - 700 for m in self.mates[pid])
            zone = third(ball[1], team)
            c = self.car(i, pid)
            low_boost = c[7] < 15
            if outcome == "lost" and not covered and self.mates[pid]:
                self.ev(i, pid, "challenge", "bad", f"Lost a 50/50 in the {zone} with no teammate covering behind you"
                        + (" (and low on boost)" if low_boost else "") + ".", outcome=outcome, covered=False, zone=zone)
            elif outcome == "lost":
                self.ev(i, pid, "challenge", "neutral", f"Lost a 50/50 in the {zone}" + (", but your teammate was covering." if covered else "."),
                        outcome=outcome, covered=covered, zone=zone)
            elif outcome == "won":
                self.ev(i, pid, "challenge", "good", f"Won a 50/50 in the {zone}.", outcome=outcome, covered=covered, zone=zone)
            else:
                self.ev(i, pid, "challenge", "neutral", f"Even 50/50 in the {zone}.", outcome=outcome, covered=covered, zone=zone)

    # -- 4. whiffs: got right to the ball moving at it, didn't touch it
    def find_whiffs(self):
        touch_rows = {}
        for (i, pid) in self.touches:
            touch_rows.setdefault(pid, []).append(i)
        last = {}
        R = self.R
        for pid in self.P:
            tr = touch_rows.get(pid, [])
            for i in range(1, len(R) - 1):
                if not self.play[i] or self.kick[i]:
                    continue
                c = self.car(i, pid)
                if not c or c[10]:
                    continue
                ball = R[i]["b"]
                d = d3(c, ball)
                if d > 230:
                    continue
                cp, cn = self.car(i - 1, pid), self.car(i + 1, pid)
                if not cp or not cn or d > d3(cp, R[i - 1]["b"]) or d > d3(cn, R[i + 1]["b"]):
                    continue                      # not the closest point of the approach
                if speed(c) < 500 or closing(cp, R[i - 1]["b"]) < 300:
                    continue
                if c[9] == 1 and ball[2] > 260:
                    continue                      # ball passing over a grounded car: not an attempt
                if any(abs(j - i) <= 9 for j in tr):
                    continue
                if i - last.get(pid, -999) < 2 * HZ:
                    continue
                last[pid] = i
                team = self.team[pid]
                air = ball[2] > 300
                danger = s_of(team) * ball[1] < 0      # ball in your own half
                self.ev(i, pid, "whiff", "bad",
                        f"Missed the ball{' in the air' if air else ''} in the {third(ball[1], team)}"
                        + (" while defending." if danger else "."), aerial=air, defending=danger)

    # -- 5. double commits (not on kickoffs); blame the player who went in second
    def find_double_commits(self):
        R = self.R
        last = {0: -999, 1: -999}
        for i in range(len(R)):
            if not self.play[i] or self.kick[i]:
                continue
            ball = R[i]["b"]
            for team in (0, 1):
                if i - last[team] < 3 * HZ:
                    continue
                ms = [p for p in self.P if self.team[p] == team and self.car(i, p) and not self.car(i, p)[10]]
                if len(ms) < 2:
                    continue
                going = [p for p in ms if d3(self.car(i, p), ball) < 900 and closing(self.car(i, p), ball) > 350]
                if len(going) < 2:
                    continue
                # both still going 0.2 s later and both get close within 1 s?
                j = self.idx_at(i, 0.2)
                if not all(self.car(j, p) and closing(self.car(j, p), R[j]["b"]) > 200 for p in going[:2]):
                    continue
                close = set()
                for k in range(i, self.idx_at(i, 1.0) + 1):
                    for p in going[:2]:
                        if self.car(k, p) and d3(self.car(k, p), R[k]["b"]) < 420:
                            close.add(p)
                if len(close) < 2:
                    continue
                last[team] = i
                a, b = going[0], going[1]
                # who committed first: who was already closer when the approach started
                i0 = self.idx_at(i, -0.6)
                da = d3(self.car(i0, a), R[i0]["b"]) if self.car(i0, a) else 9e9
                db = d3(self.car(i0, b), R[i0]["b"]) if self.car(i0, b) else 9e9
                first, second = (a, b) if da <= db else (b, a)
                nt = self.next_touch(i, 2.5)
                costly = bool(nt and self.team[nt[1]] != team)
                zone = third(ball[1], team)
                self.ev(i, second, "double_commit", "bad",
                        f"Double commit in the {zone}: you went for the ball while {self.name[first]} was already going"
                        + (", and the opponents got it." if costly else "."), first=first, costly=costly, zone=zone)
                self.ev(i, first, "double_commit_mate", "neutral",
                        f"Double commit in the {zone}: {self.name[second]} came in behind you"
                        + (", and the opponents got it." if costly else "."), second=second, costly=costly, zone=zone)

    # -- 6. shots, saves (ball projected into the goal after a touch)
    def projects_on_goal(self, i, team):
        """Does the ball at row i head into the goal that `team` attacks within 3.5 s?"""
        b = self.R[i]["b"]
        s = s_of(team)
        vy = s * b[4]
        if vy < 300:
            return None
        tt = (GOAL_Y - s * b[1]) / vy
        if tt <= 0 or tt > 3.5:
            return None
        x = b[0] + b[3] * tt
        z = b[2] + b[5] * tt - 0.5 * 650 * tt * tt
        z = abs(z) if z < 0 else z            # rough bounce
        if abs(x) < GOAL_HALF_W + 60 and z < GOAL_H + 60:
            return tt
        return None

    def find_shots(self):
        for (i, pid) in self.touches:
            team = self.team[pid]
            j = self.idx_at(i, 0.1)
            tt = self.projects_on_goal(j, team)
            if tt is None:
                continue
            end = self.idx_at(j, tt + 0.6)
            scored = any(i <= g["i"] <= end and g["team"] == team for g in self.goals)
            saver = None
            if not scored:
                nt = self.next_touch(i, tt + 0.5)
                if nt and self.team[nt[1]] != team:
                    saver = nt
            # defenders at the shot
            dinfo = {}
            for o in self.opps[pid]:
                c = self.car(i, o)
                if not c:
                    continue
                gy = -s_of(team) * GOAL_Y
                dinfo[o] = {"goal_side": goal_side(c, self.R[i]["b"], 1 - team), "in_net": abs(c[1] - gy) < 1000 and abs(c[0]) < 1300,
                            "boost": round(c[7])}
            shot = self.ev(i, pid, "shot", "good" if scored else "neutral",
                           "Scored." if scored else (f"Shot saved by {self.name[saver[1]]}." if saver else "Shot on target, didn't go in."),
                           scored=scored, defenders=dinfo)
            if saver:
                self.ev(saver[0], saver[1], "save", "good", f"Stopped a shot on target from {self.name[pid]}.")

    # -- 7. rotation after your own touch
    def find_rotations(self):
        last = {}
        for (i, pid) in self.touches:
            if self.kick[i] or not self.mates[pid]:
                continue
            team = self.team[pid]
            if i - last.get(pid, -999) < 4 * HZ:
                continue
            nt = self.next_touch(i, 1.5)
            if nt and nt[1] == pid:
                continue                                   # still dribbling / in possession
            j = self.idx_at(i, 3.0)
            c, ball = self.car(j, pid), self.R[j]["b"]
            if not c or not self.play[j]:
                continue
            mate_back = any(self.car(j, m) and goal_side(self.car(j, m), ball, team) for m in self.mates[pid])
            me_back = goal_side(c, ball, team)
            last[pid] = i
            if not me_back and not mate_back and s_of(team) * ball[1] < 1500:
                self.ev(i, pid, "rotation", "bad",
                        "After your touch you stayed ahead of the ball, and so did your teammate: nobody was back.")
            elif me_back:
                # how did they go back: far side (good) or straight up the middle / ball side (risky)?
                # Ball-side = driving back fast, on the same side as a wide ball, close to its line, while the
                # ball is in midfield/attack (in your own third, shadowing ball-side can be right), for >= 0.5 s.
                bad_samples = 0
                for k in range(i, j, 3):
                    ck, bk = self.car(k, pid), self.R[k]["b"]
                    if (ck and s_of(team) * ck[4] < -900 and abs(bk[0]) > 1200 and s_of(team) * bk[1] > -1700
                            and (ck[0] > 0) == (bk[0] > 0) and abs(ck[0] - bk[0]) < 800):
                        bad_samples += 1
                path_ok = bad_samples < 5
                self.ev(i, pid, "rotation", "good" if path_ok else "neutral",
                        "Rotated back after your touch" + ("." if path_ok else ", but on the ball side instead of the far post."),
                        far_post=path_ok)

    # -- 8. kickoffs
    def find_kickoffs(self):
        R = self.R
        for i in range(1, len(R)):
            if R[i]["ph"] == "kickoff" and R[i - 1]["ph"] != "kickoff":
                j = self.idx_at(i, 1.2)
                for team in (0, 1):
                    ms = [p for p in self.P if self.team[p] == team and self.car(j, p)]
                    if not ms:
                        continue
                    taker = min(ms, key=lambda p: d3(self.car(j, p), R[j]["b"]))
                    k = self.idx_at(i, 4.5)
                    push = s_of(team) * R[k]["b"][1]
                    conceded = any(g["team"] != team and i < g["i"] < self.idx_at(i, 12) for g in self.goals)
                    if conceded:
                        self.ev(i, taker, "kickoff", "bad", "Lost the kickoff and conceded within 10 seconds.", result="lost")
                    elif push > 1500:
                        self.ev(i, taker, "kickoff", "good", "Won the kickoff.", result="won")
                    elif push < -1500:
                        self.ev(i, taker, "kickoff", "neutral", "Lost the kickoff.", result="lost")
                    else:
                        self.ev(i, taker, "kickoff", "neutral", "Neutral kickoff.", result="even")

    # -- 8b. demos (you getting demolished)
    def find_demos(self):
        for pid in self.P:
            was = False
            for i, r in enumerate(self.R):
                c = r["c"].get(pid)
                now = bool(c and c[10])
                if now and not was and self.play[i]:
                    team = self.team[pid]
                    pc = self.car(max(0, i - 3), pid) or c
                    zone = third(pc[1], team)
                    self.ev(i, pid, "demo", "bad" if s_of(team) * pc[1] < 0 else "neutral",
                            f"Got demoed in the {zone}" + (" (your side of the field, which leaves your net open)." if s_of(team) * pc[1] < 0 else "."))
                was = now

    # -- 9. goal breakdowns
    def explain_goals(self):
        out = []
        R = self.R
        for g in self.goals:
            gi, team = g["i"], g["team"]
            dteam = 1 - team
            w0 = self.idx_at(gi, -6)
            last_toucher = None
            for (i, pid) in reversed(self.touches):
                if i <= gi and R[gi]["t"] - R[i]["t"] < 8:
                    last_toucher = pid
                    break
            own_goal = last_toucher is not None and self.team[last_toucher] == dteam
            # credited scorer: the last attacker to touch it
            scorer = next((pid for (i, pid) in reversed(self.touches)
                           if i <= gi and self.team[pid] == team and R[gi]["t"] - R[i]["t"] < 8), None)
            if own_goal:
                scorer, deflector = scorer, last_toucher
            else:
                deflector = None
            # the shot moment: the last touch by the scoring team (or 1 s before the goal)
            si = next((i for (i, pid) in reversed(self.touches) if i <= gi and self.team[pid] == team and R[gi]["t"] - R[i]["t"] < 6), self.idx_at(gi, -1.0))
            ball = R[si]["b"]
            defenders = [p for p in self.P if self.team[p] == dteam]
            ctx = {}
            for d in defenders:
                c = self.car(si, d)
                if not c:
                    continue
                gy = -s_of(team) * GOAL_Y
                ctx[d] = {"goal_side": goal_side(c, ball, dteam), "boost": round(c[7]), "demoed": bool(c[10]),
                          "in_net": abs(c[1] - gy) < 1000 and abs(c[0]) < 1300, "airborne": c[9] == 0,
                          "last_man": self.last_man(si, dteam) == d, "dist_goal": round(abs(c[1] - gy))}
            recent = [e for e in self.events if w0 <= e["i"] <= gi and self.team.get(e["pid"]) == dteam]
            cause, blame = None, []
            wh = [e for e in recent if e["kind"] == "whiff"]
            dc = [e for e in recent if e["kind"] == "double_commit"]
            ch = [e for e in recent if e["kind"] == "challenge" and e.get("outcome") == "lost" and not e.get("covered")]
            rot = [e for e in recent if e["kind"] == "rotation" and e["verdict"] == "bad"]
            upfield = [d for d in ctx if not ctx[d]["goal_side"] and not ctx[d]["demoed"]]
            demo = [d for d in ctx if ctx[d]["demoed"]]
            if dc:
                cause, blame = f"Double commit: {self.name[dc[-1]['pid']]} went in while {self.name[dc[-1]['first']]} was already challenging.", [dc[-1]["pid"]]
            elif wh:
                cause, blame = f"{self.name[wh[-1]['pid']]} missed the ball, which opened up the shot.", [wh[-1]["pid"]]
            elif ch:
                cause, blame = f"{self.name[ch[-1]['pid']]} lost a 50/50 with nobody covering.", [ch[-1]["pid"]]
            elif demo:
                cause, blame = f"{self.name[demo[0]]} was demoed just before the shot.", []
            elif defenders and len(upfield) == len([d for d in ctx]) and ctx:
                cause, blame = "Both defenders were ahead of the ball: caught upfield with nobody back.", upfield
                if rot:
                    blame = [rot[-1]["pid"]]
            elif any(ctx[d]["last_man"] and ctx[d]["boost"] < 15 for d in ctx):
                d = next(d for d in ctx if ctx[d]["last_man"])
                cause, blame = f"{self.name[d]} was last back with only {ctx[d]['boost']} boost.", [d]
            elif own_goal:
                cause, blame = f"{self.name[deflector]}'s clearance or save attempt went in (last touch was a defender's).", []
            elif any(ctx[d]["in_net"] and ctx[d]["goal_side"] for d in ctx):
                cause, blame = "Good finish: a defender was set in net and still got beaten.", []
            else:
                cause, blame = "Beaten in the defensive play (no single clear mistake found).", []
            info = {"i": gi, "clock": self.clock(gi), "team": team, "scorer": self.name.get(scorer, "?") if scorer else "?",
                    "own_goal": own_goal, "cause": cause, "blame": [self.name[b] for b in blame], "defenders": {}}
            for d, c in ctx.items():
                where = ("demoed" if c["demoed"] else "set in net" if (c["in_net"] and c["goal_side"]) else
                         "goal-side" if c["goal_side"] else "ahead of the ball (out of the play)")
                info["defenders"][self.name[d]] = {**c, "where": where}
                verdict = "bad" if d in blame else "neutral"
                extra = f" You were {where}" + (f" with {c['boost']} boost" if c["boost"] < 20 else "") + "."
                self.ev(gi, d, "goal_against", verdict, "Goal against. " + cause + extra, cause=cause, blamed=d in blame)
            for p in self.P:
                if self.team[p] == team:
                    self.ev(gi, p, "goal_for", "good" if p == scorer else "neutral",
                            "You scored." if p == scorer else f"{self.name.get(scorer, 'Your team')} scored.")
            out.append(info)
        return out

    # -- 10. continuous stats
    def stats(self, pid):
        team = self.team[pid]
        n = 0
        acc = dict(boost=0.0, speed=0.0, zero=0, ss=0, behind=0, first=0, air=0)
        small = big = steals = 0
        prev = None
        for i, r in enumerate(self.R):
            c = r["c"].get(pid)
            if not c or not self.play[i]:
                prev = None
                continue
            n += 1
            ball = r["b"]
            acc["boost"] += c[7]
            acc["speed"] += speed(c)
            acc["zero"] += c[7] < 1
            acc["ss"] += c[8] == 1
            acc["behind"] += goal_side(c, ball, team)
            acc["air"] += c[9] == 0
            ms = [p for p in r["c"] if self.team.get(p) == team]
            if len(ms) > 1:
                acc["first"] += min(ms, key=lambda p: d3(r["c"][p], ball)) == pid
            if prev is not None:
                gain = c[7] - prev[7]
                if gain >= 30 or (c[7] >= 99 and gain >= 13):
                    big += 1
                    pad = min(BIG_PADS, key=lambda p: (p[0] - c[0]) ** 2 + (p[1] - c[1]) ** 2)
                    if s_of(team) * pad[1] > 1000:
                        steals += 1
                elif gain >= 9:
                    small += 1
            prev = c
        n = max(n, 1)
        tot = small + big
        return {
            "avg_boost": round(acc["boost"] / n, 1), "zero_boost_pct": round(100 * acc["zero"] / n, 1),
            "supersonic_pct": round(100 * acc["ss"] / n, 1), "avg_speed": round(acc["speed"] / n),
            "behind_ball_pct": round(100 * acc["behind"] / n, 1), "first_man_pct": round(100 * acc["first"] / n, 1),
            "air_pct": round(100 * acc["air"] / n, 1), "small_pad_share": round(100 * small / tot, 1) if tot else 0,
            "big_pads": big, "small_pads": small, "boost_steals": steals,
        }


# ----------------------------------------------------------------------------- coaching
PATTERNS = {
    # kind: (title, severity, advice, cue)
    "double_commit": ("Going in when your teammate is already going", 9,
                      "Before you challenge, check where your teammate is. If they're already going, your job is to rotate "
                      "back post and cover the miss, not to follow them in.",
                      "Is my teammate going? Then I'm the cover."),
    "challenge_uncovered": ("Challenging with nobody behind you", 9,
                            "You lost 50/50s while your teammate was also upfield. When you're the last one back, "
                            "shadow and delay instead of diving in, or wait until your teammate is behind you.",
                            "No cover, no challenge: shadow first."),
    "whiff": ("Missed touches", 8,
              "You got to the ball and didn't hit it. Slow your approach slightly, take a straighter line, and commit "
              "only when you're sure to make contact; a delayed controlled touch beats a fast miss.",
              "Square up and arrive under control."),
    "whiff_aerial": ("Missed aerials", 8,
                     "Several misses were in the air. Go up only when you have boost and a clear line, and jump earlier "
                     "rather than chasing a ball that's already above you.",
                     "Aerial with boost and a plan, or stay grounded."),
    "rotation_none": ("Not rotating back after your touch", 8,
                      "After touching the ball you stayed upfield while your teammate was also ahead of the ball. "
                      "Once you've had your touch, rotate back toward your own far post right away.",
                      "Touch, then rotate. Every time."),
    "rotation_ballside": ("Rotating back on the ball side", 5,
                          "When you went back, you came down the same side as the ball, through the play. Rotate back "
                          "toward the far post so you can see the play and don't cut off your teammate.",
                          "Back post, not ball side."),
    "kickoff_lost": ("Kickoffs leading to goals", 6,
                     "You lost kickoffs that turned into goals against. Pick a reliable kickoff and make sure your "
                     "teammate hangs back to cover a lost kickoff.",
                     "On kickoff: one goes, one covers."),
    "goal_blame": ("Involved in goals against", 10,
                   "These goals traced back to a decision of yours. Check the replay at these times to see what you could have done differently.",
                   "Before committing: what happens if I miss?"),
}


def _patterns(pid, evs):
    mine = [e for e in evs if e["pid"] == pid]
    buckets = {}

    def add(key, e):
        buckets.setdefault(key, []).append(e)

    for e in mine:
        k = e["kind"]
        if k == "double_commit":
            add("double_commit", e)
        elif k == "challenge" and e["verdict"] == "bad":
            add("challenge_uncovered", e)
        elif k == "whiff":
            add("whiff_aerial" if e.get("aerial") else "whiff", e)
        elif k == "rotation" and e["verdict"] == "bad":
            add("rotation_none", e)
        elif k == "rotation" and e["verdict"] == "neutral":
            add("rotation_ballside", e)
        elif k == "kickoff" and e["verdict"] == "bad":
            add("kickoff_lost", e)
        elif k == "goal_against" and e.get("blamed"):
            add("goal_blame", e)
    out = []
    for key, es in buckets.items():
        title, sev, advice, cue = PATTERNS[key]
        if len(es) < (1 if key == "goal_blame" else 2):
            continue
        times = ", ".join(e["clock"] for e in es[:4]) + (" …" if len(es) > 4 else "")
        costly = sum(1 for e in es if e.get("costly"))
        detail = f"{len(es)}× this game (at {times}). {advice}"
        if key == "double_commit" and costly:
            detail = f"{len(es)}× this game, {costly} handed the ball to the opponents (at {times}). {advice}"
        out.append({"key": key, "title": title, "detail": detail, "count": len(es), "weight": sev * len(es), "cue": cue,
                    "times": [e["clock"] for e in es]})
    out.sort(key=lambda x: -x["weight"])
    return out


def _strengths(pid, evs, st, mate_st):
    mine = [e for e in evs if e["pid"] == pid]
    out = []
    ch = [e for e in mine if e["kind"] == "challenge"]
    won = sum(1 for e in ch if e.get("outcome") == "won")
    lost = sum(1 for e in ch if e.get("outcome") == "lost")
    if won + lost >= 5 and won >= 1.5 * max(lost, 1):
        out.append({"title": "Winning your challenges", "detail": f"Won {won} of {won + lost} decided 50/50s.", "weight": won})
    saves = [e for e in mine if e["kind"] == "save"]
    if saves:
        out.append({"title": "Stopping shots", "detail": f"{len(saves)} save{'s' if len(saves) > 1 else ''} (at {', '.join(e['clock'] for e in saves[:4])}).", "weight": 3 * len(saves)})
    rot = [e for e in mine if e["kind"] == "rotation"]
    good_rot = sum(1 for e in rot if e["verdict"] == "good")
    if len(rot) >= 5 and good_rot / len(rot) >= 0.75:
        out.append({"title": "Clean rotations", "detail": f"Rotated back post after {good_rot} of {len(rot)} touches.", "weight": good_rot})
    goals = [e for e in mine if e["kind"] == "shot" and e.get("scored")]
    shots = [e for e in mine if e["kind"] == "shot"]
    if goals:
        out.append({"title": "Finishing", "detail": f"{len(goals)} goal{'s' if len(goals) > 1 else ''} from {len(shots)} shots on target.", "weight": 3 * len(goals)})
    if st["boost_steals"] >= 4:
        out.append({"title": "Boost control", "detail": f"Took {st['boost_steals']} big boosts from the opponents' half.", "weight": st["boost_steals"]})
    if st["zero_boost_pct"] < 5 and st["supersonic_pct"] > 18:
        out.append({"title": "Speed and boost management", "detail": f"Supersonic {st['supersonic_pct']}% of the time and rarely out of boost.", "weight": 3})
    kicks = [e for e in mine if e["kind"] == "kickoff"]
    kw = sum(1 for e in kicks if e.get("result") == "won")
    if len(kicks) >= 3 and kw / len(kicks) >= 0.6:
        out.append({"title": "Kickoffs", "detail": f"Won {kw} of {len(kicks)} kickoffs you took.", "weight": kw})
    out.sort(key=lambda x: -x["weight"])
    return out[:4]


def _stat_tips(st, playlist="2v2"):
    tips = []
    gc = bench_for(playlist, DEFAULT_RANK)
    rng = lambda k, u="": f"GC {playlist}: {gc[k][0]}-{gc[k][2]}{u}" if k in gc else "GC"  # noqa: E731
    zb, bb, sp = gc.get("zero_boost_pct", [8, 11, 15]), gc.get("behind_ball_pct", [70, 74, 77]), gc.get("avg_speed", [1480, 1520, 1580])
    if st["zero_boost_pct"] > zb[2] + 3:
        tips.append({"key": "boost", "title": "Running out of boost", "weight": 5, "cue": "Path through small pads on every rotation.",
                     "detail": f"No boost {st['zero_boost_pct']}% of the time ({rng('zero_boost_pct', '%')}). Pick up small pads on the way back instead of driving empty."})
    if st["behind_ball_pct"] < bb[0] - 10:
        tips.append({"key": "position", "title": "Too often ahead of the ball", "weight": 5, "cue": "If you're not about to touch it, get goal-side.",
                     "detail": f"Goal-side only {st['behind_ball_pct']}% of the time ({rng('behind_ball_pct', '%')})."})
    if st["avg_speed"] < sp[0] - 100:
        tips.append({"key": "speed", "title": "Playing slow", "weight": 4, "cue": "Land, powerslide, go: never sit still.",
                     "detail": f"Average speed {st['avg_speed']} uu/s ({rng('avg_speed', ' uu/s')}). Keep momentum with powerslides, wavedashes and half-flips."})
    return tips


def _compare(stats, playlist="2v2", rank=DEFAULT_RANK):
    out = []
    b = bench_for(playlist, rank)
    for k, (label, unit, better) in BENCH_META.items():
        v = stats.get(k)
        if v is None or k not in b:
            continue
        lo, _, hi = b[k]
        status = "low" if v < lo else "high" if v > hi else "ok"
        good = status == "ok" or (better is True and status == "high") or (better is False and status == "low")
        out.append({"key": k, "label": label, "value": v, "unit": unit, "lo": lo, "hi": hi, "status": status, "good": good})
    return out


def _headline(p, pats, strengths, plays, res):
    bad = [x for x in plays if x["verdict"] == "bad"]
    good = [x for x in plays if x["verdict"] == "good"]
    lead = {"win": "Win", "loss": "Loss", "draw": "Draw"}.get(res, "Match")
    s = f"{lead}. {len(good)} good plays, {len(bad)} costly ones."
    if pats:
        s += f" Biggest issue: {pats[0]['title'].lower()}" + (f" ({pats[0]['count']}×)." if pats[0].get("count") else ".")
    if strengths:
        s += f" Best part: {strengths[0]['title'].lower()}."
    return s


def analyze(match_dir: Path) -> dict:
    rows, players, final = load(match_dir)
    m = Match(rows, players, final)
    m.find_goals()
    m.find_touches()
    m.find_challenges()
    m.find_whiffs()
    m.find_double_commits()
    m.find_shots()
    m.find_rotations()
    m.find_kickoffs()
    m.find_demos()
    goals = m.explain_goals()
    m.events.sort(key=lambda e: e["t"])

    play_rows = sum(m.play)
    minutes = max(play_rows / HZ / 60, 0.1)
    score = rows[-1]["sc"] if rows else [0, 0]
    try:
        mode = json.loads((match_dir / "meta.json").read_text(encoding="utf-8")).get("mode")
    except (OSError, ValueError):
        mode = None
    team_size = max([sum(1 for q in players.values() if q["team"] == t) for t in (0, 1)] + [1])
    playlist = playlist_for(mode, team_size)
    report = {"version": 3, "bench": {"playlist": playlist, "rank": DEFAULT_RANK}, "duration_min": round(minutes, 1), "score": score, "players": {},
              "goals": [{k: v for k, v in g.items() if k != "i"} for g in goals],
              "teams": {str(t): [players[p]["name"] for p in players if players[p]["team"] == t] for t in (0, 1)}}

    all_stats = {pid: m.stats(pid) for pid in players}
    for pid, p in players.items():
        if p["bot"]:
            continue
        st = all_stats[pid]
        mine = [e for e in m.events if e["pid"] == pid]
        ch = [e for e in mine if e["kind"] == "challenge"]
        st.update({
            "touches": sum(1 for (_, q) in m.touches if q == pid),
            "challenges": len(ch), "challenges_won": sum(1 for e in ch if e.get("outcome") == "won"),
            "challenges_lost": sum(1 for e in ch if e.get("outcome") == "lost"),
            "whiffs": sum(1 for e in mine if e["kind"] == "whiff"),
            "double_commits": sum(1 for e in mine if e["kind"] == "double_commit"),
            "shots_on_target": sum(1 for e in mine if e["kind"] == "shot"),
            "saves_detected": sum(1 for e in mine if e["kind"] == "save"),
            "goals_involved_against": sum(1 for e in mine if e["kind"] == "goal_against" and e.get("blamed")),
        })
        team_touches = sum(1 for (_, q) in m.touches if players[q]["team"] == p["team"])
        st["touch_share"] = round(100 * st["touches"] / team_touches, 1) if team_touches else 0
        mates = [q for q in players if q != pid and players[q]["team"] == p["team"]]
        mate_st = all_stats[mates[0]] if mates else None

        pats = _patterns(pid, m.events) + _stat_tips(st, playlist)
        pats.sort(key=lambda x: -x["weight"])
        strengths = _strengths(pid, m.events, st, mate_st)
        me, them = score[p["team"]], score[1 - p["team"]]
        res = "win" if me > them else "loss" if me < them else "draw"
        plays = [{k: e[k] for k in ("clock", "kind", "verdict", "text")} for e in mine
                 if not (e["kind"] == "challenge" and e["verdict"] == "neutral")
                 and not (e["kind"] == "rotation" and e["verdict"] == "good")
                 and not (e["kind"] == "kickoff" and e["verdict"] == "neutral")]
        think = []
        for x in pats[:3]:
            if x.get("cue") and x["cue"] not in think:
                think.append(x["cue"])
        if not think:
            think.append("No recurring mistakes this game: keep the same habits and focus on shot quality.")
        teammate = None
        if mates:
            q = mates[0]
            qs = all_stats[q]
            qt = sum(1 for (_, r) in m.touches if r == q)
            teammate = {"name": players[q]["name"],
                        "rows": [["Touches", st["touches"], qt],
                                 ["Time as first man", f"{st['first_man_pct']}%", f"{qs['first_man_pct']}%"],
                                 ["Average boost", st["avg_boost"], qs["avg_boost"]],
                                 ["Goal-side of ball", f"{st['behind_ball_pct']}%", f"{qs['behind_ball_pct']}%"],
                                 ["Supersonic", f"{st['supersonic_pct']}%", f"{qs['supersonic_pct']}%"],
                                 ["Boost steals", st["boost_steals"], qs["boost_steals"]]]}
            role = st["first_man_pct"] - qs["first_man_pct"]
            if abs(role) > 15:
                teammate["note"] = (f"You were first to the ball much more than {players[q]['name']} ({st['first_man_pct']}% vs {qs['first_man_pct']}%). "
                                    if role > 0 else
                                    f"{players[q]['name']} was first to the ball much more than you ({qs['first_man_pct']}% vs {st['first_man_pct']}%). ") + \
                                   "Balanced 2s teams swap first and second man more evenly."
        report["players"][pid] = {
            "name": p["name"], "team": p["team"], "result": res, "stats": st, "score": final.get(pid, {}),
            "compare": _compare(st, playlist), "plays": plays, "teammate": teammate,
            "headline": _headline(p, pats, strengths, plays, res),
            "tips": {"improve": [{k: x[k] for k in ("title", "detail", "weight")} | {"times": x.get("times", [])} for x in pats[:5]],
                     "strengths": strengths, "think_about": think},
        }
    report["event_counts"] = {}
    for e in m.events:
        report["event_counts"][e["kind"]] = report["event_counts"].get(e["kind"], 0) + 1
    return report


if __name__ == "__main__":
    import sys
    print(json.dumps(analyze(Path(sys.argv[1])), indent=1))
