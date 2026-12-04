"""Records a match from RLBotServer's game packets (every car, the ball, boost, touches, score) at ~30 Hz.

One JSON object per line in <match dir>/telemetry.jsonl:
  {"t": seconds_elapsed, "clock": game_time_remaining, "ot": bool, "ph": phase, "b": [x,y,z,vx,vy,vz],
   "sc": [blue, orange],
   "c": {player_id: [x,y,z,vx,vy,vz,yaw,boost,supersonic,on_ground,demolished]},
   "tch": {player_id: [touch_time, x, y, z]}   (only when a car's latest touch changed)}
Player info goes to players.json as cars appear (the buddy can join mid-match).
"""
import json
import threading
import time
from pathlib import Path

PHASES = {0: "inactive", 1: "countdown", 2: "kickoff", 3: "active", 4: "goal", 5: "replay", 6: "paused", 7: "ended"}


def _phase(p) -> str:
    try:
        return PHASES.get(int(p), str(p)).lower()
    except (TypeError, ValueError):
        return str(p).split(".")[-1].lower()


def r1(v):
    return round(float(v), 1)


class Recorder:
    def __init__(self, match_dir: Path, sample_hz: int = 30):
        self.dir = match_dir
        self.dir.mkdir(parents=True, exist_ok=True)
        self.f = open(self.dir / "telemetry.jsonl", "a", encoding="utf-8")
        self.min_dt = 1.0 / sample_hz
        self.last_t = -1.0
        self.players = {}
        self.touches = {}
        self.final = {}
        self.lock = threading.Lock()
        self.rows = 0
        self.started = time.time()
        self.last_packet_wall = 0.0
        self.phase = "inactive"
        self.score = [0, 0]
        self.clock = 0.0
        self.closed = False

    def on_packet(self, packet):
        if self.closed:
            return
        try:
            self._on_packet(packet)
        except Exception:
            pass  # never let a malformed packet stop the recording

    def _on_packet(self, packet):
        mi = packet.match_info
        t = float(mi.seconds_elapsed)
        self.last_packet_wall = time.time()
        self.phase = _phase(mi.match_phase)
        self.score = [int(packet.teams[0].score) if len(packet.teams) > 0 else 0,
                      int(packet.teams[1].score) if len(packet.teams) > 1 else 0]
        self.clock = float(mi.game_time_remaining)
        self.overtime = getattr(self, "overtime", False) or bool(mi.is_overtime)
        new_players = False
        for p in packet.players:
            pid = str(p.player_id)
            info = {"name": p.name, "team": int(p.team), "bot": bool(p.is_bot)}
            if self.players.get(pid) != info:
                self.players[pid] = info
                new_players = True
            si = p.score_info
            self.final[pid] = {"goals": si.goals, "shots": si.shots, "saves": si.saves, "assists": si.assists,
                               "demos": si.demolitions, "score": si.score, "own_goals": si.own_goals}
        if new_players:
            (self.dir / "players.json").write_text(json.dumps(self.players, indent=1), encoding="utf-8")

        if t - self.last_t < self.min_dt and t >= self.last_t:
            return
        self.last_t = t
        ball = packet.balls[0].physics if packet.balls else None
        row = {"t": round(t, 3), "clock": round(self.clock, 1), "ot": bool(mi.is_overtime), "ph": self.phase,
               "sc": self.score}
        if ball:
            row["b"] = [r1(ball.location.x), r1(ball.location.y), r1(ball.location.z),
                        r1(ball.velocity.x), r1(ball.velocity.y), r1(ball.velocity.z)]
        cars, tch = {}, {}
        for p in packet.players:
            pid = str(p.player_id)
            ph = p.physics
            on_ground = str(p.air_state).split(".")[-1] in ("OnGround", "0")
            cars[pid] = [r1(ph.location.x), r1(ph.location.y), r1(ph.location.z),
                         r1(ph.velocity.x), r1(ph.velocity.y), r1(ph.velocity.z),
                         round(float(ph.rotation.yaw), 2), round(float(p.boost), 1),
                         int(bool(p.is_supersonic)), int(on_ground), int(p.demolished_timeout > 0)]
            lt = p.latest_touch
            if lt is not None:
                key = round(float(lt.game_seconds), 3)
                if self.touches.get(pid) != key:
                    self.touches[pid] = key
                    tch[pid] = [key, r1(lt.location.x), r1(lt.location.y), r1(lt.location.z)]
        row["c"] = cars
        if tch:
            row["tch"] = tch
        with self.lock:
            self.f.write(json.dumps(row, separators=(",", ":")) + "\n")
            self.rows += 1
            if self.rows % 150 == 0:
                self.f.flush()

    def close(self):
        if self.closed:
            return
        self.closed = True
        with self.lock:
            self.f.close()
        (self.dir / "players.json").write_text(json.dumps(self.players, indent=1), encoding="utf-8")
        (self.dir / "final_stats.json").write_text(json.dumps(self.final, indent=1), encoding="utf-8")

    def status(self) -> dict:
        return {"rows": self.rows, "phase": self.phase, "score": self.score, "clock": self.clock,
                "players": self.players, "live": time.time() - self.last_packet_wall < 3}
