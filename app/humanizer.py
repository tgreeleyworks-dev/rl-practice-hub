"""Human-style wrapper for any RLBot v5 bot.

RLBotServer starts this instead of the bot (the spawner writes a bot.toml variant whose run_command is
    pythonw humanizer.py --rank 18 -- <the bot's own run command>
). It then:
  1. opens a local port and starts the real bot pointed at it (RLBOT_SERVER_PORT),
  2. relays traffic between the bot and RLBotServer, and on the way
     - delays everything the server sends the bot  -> the bot "sees" the game late, like human reaction time
     - adds imprecision to the bot's stick inputs    -> less precise steering/aiming/aerials
     - inserts occasional hesitations                -> momentary indecision
     - makes some jump presses late                  -> mistimed challenges, flips and aerials
The amount of each comes from ranks.params(rank).
"""
import argparse
import collections
import math
import os
import random
import re
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import kickoff  # noqa: E402
import ranks  # noqa: E402

import rlbot_flatbuffers as flat  # noqa: E402

REAL_AGENT_ID = ""
RANK = 22
KICKOFFS = True
LOG_DIR = Path(os.environ.get("LOCALAPPDATA", ".")) / "RLBot5" / "lan-run" / "logs"


def log(msg: str):
    try:
        LOG_DIR.mkdir(parents=True, exist_ok=True)
        agent = os.environ.get("RLBOT_AGENT_ID", "bot").replace("/", "_")
        with open(LOG_DIR / f"humanizer-{agent}.log", "a", encoding="utf-8") as f:
            f.write(time.strftime("%H:%M:%S ") + msg + "\n")
    except OSError:
        pass


def read_exact(s: socket.socket, n: int) -> bytes:
    buf = bytearray()
    while len(buf) < n:
        chunk = s.recv(n - len(buf))
        if not chunk:
            raise EOFError
        buf += chunk
    return bytes(buf)


def read_frame(s: socket.socket) -> bytes:
    """One RLBot v5 message: 2-byte big-endian length + flatbuffer."""
    size = int.from_bytes(read_exact(s, 2), "big")
    return read_exact(s, size)


def frame(data: bytes) -> bytes:
    return len(data).to_bytes(2, "big") + data


class PlayerHumanizer:
    """Per-car input degradation."""

    def __init__(self, p: dict, rng: random.Random):
        self.p, self.rng = p, rng
        self.noise = [0.0, 0.0, 0.0, 0.0]   # steer, yaw, pitch, roll (Ornstein-Uhlenbeck: smooth wander)
        self.last_t = time.perf_counter()
        self.frozen_until = 0.0
        self.frozen_state = None
        self.prev_jump_in = False
        self.jump_hold_until = 0.0       # late jump: suppress until this time
        self.jump_pending = False
        self.jump_force_until = 0.0      # then press for at least this long
        self.last_out = None

    def apply(self, cs):
        now = time.perf_counter()
        dt = min(0.05, max(0.0, now - self.last_t))
        self.last_t = now
        p, rng = self.p, self.rng

        # Hesitation: keep doing whatever we were doing for a moment.
        if now < self.frozen_until and self.frozen_state is not None:
            return self.frozen_state
        if p["lapse_rate"] > 0 and self.last_out is not None and rng.random() < p["lapse_rate"] * dt:
            self.frozen_until = now + p["lapse_ms"] / 1000 * rng.uniform(0.6, 1.4)
            self.frozen_state = self.last_out
            return self.frozen_state

        # Stick imprecision.
        tau, sigma = 0.25, p["noise"]
        vals = [cs.steer, cs.yaw, cs.pitch, cs.roll]
        out_axes = []
        for k in range(4):
            if sigma > 0:
                self.noise[k] += -self.noise[k] * dt / tau + sigma * math.sqrt(2 * dt / tau) * rng.gauss(0, 1)
            out_axes.append(max(-1.0, min(1.0, vals[k] + self.noise[k])))

        # Late jumps.
        jump = bool(cs.jump)
        rising = jump and not self.prev_jump_in
        self.prev_jump_in = jump
        if rising and p["jump_error"] > 0 and rng.random() < p["jump_error"]:
            self.jump_hold_until = now + p["jump_late_ms"] / 1000 * rng.uniform(0.5, 1.5)
            self.jump_pending = True
        if now < self.jump_hold_until:
            jump_out = False
        elif self.jump_pending:
            self.jump_pending = False
            self.jump_force_until = now + 0.03
            jump_out = True
        else:
            jump_out = jump or now < self.jump_force_until

        out = flat.ControllerState(
            throttle=cs.throttle, steer=out_axes[0], pitch=out_axes[2], yaw=out_axes[1], roll=out_axes[3],
            jump=jump_out, boost=cs.boost, handbrake=cs.handbrake, use_item=cs.use_item)
        self.last_out = out
        return out


class Relay:
    def __init__(self, bot_sock: socket.socket, upstream_port: int, p: dict):
        self.bot = bot_sock
        self.server = socket.create_connection(("127.0.0.1", upstream_port))
        for s in (self.bot, self.server):
            s.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        self.p = p
        self.delay = p["delay_ms"] / 1000
        self.queue = collections.deque()
        self.cv = threading.Condition()
        self.alive = True
        self.players = {}
        self.rng = random.Random()
        self.send_lock = threading.Lock()
        self.ours = set()          # car indices this bot controls
        self.kick = {}             # index -> Kickoff controller
        self.scripted = set()      # indices currently driven by the kickoff script

    def send_server(self, data: bytes):
        with self.send_lock:
            self.server.sendall(frame(data))

    def on_core(self, data: bytes):
        """Look at what the server sent (undelayed) for kickoffs."""
        if not KICKOFFS:
            return
        try:
            msg = flat.CorePacket.unpack(data).message
        except Exception:
            return
        if isinstance(msg, flat.ControllableTeamInfo):
            self.ours.update(c.index for c in msg.controllables)
            return
        if isinstance(msg, flat.MatchConfiguration):
            mode = str(msg.game_mode).split(".")[-1]
            self.soccar = mode == "Soccar"
            if not self.soccar:
                log(f"game mode {mode}: scripted kickoffs off, the bot takes its own")
            return
        if not getattr(self, "soccar", True):
            return
        if not isinstance(msg, flat.GamePacket) or not self.ours:
            return
        t = float(msg.match_info.seconds_elapsed)
        for idx in list(self.ours):
            k = self.kick.get(idx)
            if k is None:
                k = self.kick[idx] = kickoff.Kickoff(idx, RANK, self.p["delay_ms"] / 1000, rng=self.rng)
            try:
                c = k.feed(msg, t)
            except Exception as e:
                log(f"kickoff error: {e!r}")
                c = None
            if c is None:
                if idx in self.scripted:
                    self.scripted.discard(idx)
                    log(f"kickoff: car {idx} handed back to the bot")
                continue
            if idx not in self.scripted:
                self.scripted.add(idx)
                log(f"kickoff: car {idx} speedflip ({k.kind}, flip {'right' if k.flip_dir > 0 else 'left'})")
            cs = flat.ControllerState(throttle=c["throttle"], steer=c["steer"], pitch=c["pitch"], yaw=c["yaw"],
                                      roll=c["roll"], jump=c["jump"], boost=c["boost"], handbrake=c["handbrake"],
                                      use_item=False)
            self.send_server(flat.InterfacePacket(flat.PlayerInput(player_index=idx, controller_state=cs)).pack())

    def close(self):
        self.alive = False
        with self.cv:
            self.cv.notify_all()
        for s in (self.bot, self.server):
            try:
                s.close()
            except OSError:
                pass

    # server -> bot, delayed
    def down_reader(self):
        try:
            while self.alive:
                data = read_frame(self.server)
                self.on_core(data)
                if self.delay <= 0:
                    self.bot.sendall(frame(data))
                    continue
                with self.cv:
                    self.queue.append((time.perf_counter() + self.delay, data))
                    self.cv.notify()
        except (EOFError, OSError):
            pass
        self.close()

    def down_writer(self):
        try:
            while self.alive:
                with self.cv:
                    while self.alive and not self.queue:
                        self.cv.wait(0.5)
                    if not self.alive:
                        break
                    due, data = self.queue[0]
                wait = due - time.perf_counter()
                if wait > 0:
                    time.sleep(wait)
                with self.cv:
                    self.queue.popleft()
                self.bot.sendall(frame(data))
        except OSError:
            pass
        self.close()

    # bot -> server, inputs degraded
    def up(self):
        try:
            while self.alive:
                data = read_frame(self.bot)
                try:
                    pkt = flat.InterfacePacket.unpack(data)
                    msg = pkt.message
                    if isinstance(msg, flat.ConnectionSettings) and REAL_AGENT_ID:
                        # The bot connects with its original id (some bots, like Ripple, pick their model
                        # from it); RLBotServer must see the ranked variant's id to hand it the right cars.
                        data = flat.InterfacePacket(flat.ConnectionSettings(
                            agent_id=REAL_AGENT_ID, wants_ball_predictions=msg.wants_ball_predictions,
                            wants_comms=msg.wants_comms, close_between_matches=msg.close_between_matches)).pack()
                    elif isinstance(msg, flat.PlayerInput):
                        self.ours.add(msg.player_index)
                        if msg.player_index in self.scripted:
                            continue           # the kickoff script is driving this car right now
                        h = self.players.get(msg.player_index)
                        if h is None:
                            h = self.players[msg.player_index] = PlayerHumanizer(self.p, self.rng)
                        cs = h.apply(msg.controller_state)
                        data = flat.InterfacePacket(
                            flat.PlayerInput(player_index=msg.player_index, controller_state=cs)).pack()
                except Exception as e:  # never break the bot over a parse problem
                    log(f"input passthrough: {e!r}")
                self.send_server(data)
        except (EOFError, OSError):
            pass
        self.close()

    def start(self):
        for fn in (self.down_reader, self.down_writer, self.up):
            threading.Thread(target=fn, daemon=True).start()


_job = None


def kill_with_me(child: subprocess.Popen):
    """Put the bot in a Windows job object so it dies when this wrapper dies (RLBotServer stops bots by
    killing the process it started, which is us)."""
    global _job
    if os.name != "nt":
        return
    try:
        import ctypes
        from ctypes import wintypes
        k32 = ctypes.WinDLL("kernel32", use_last_error=True)

        class BASIC(ctypes.Structure):
            _fields_ = [("PerProcessUserTimeLimit", ctypes.c_int64), ("PerJobUserTimeLimit", ctypes.c_int64),
                        ("LimitFlags", wintypes.DWORD), ("MinimumWorkingSetSize", ctypes.c_size_t),
                        ("MaximumWorkingSetSize", ctypes.c_size_t), ("ActiveProcessLimit", wintypes.DWORD),
                        ("Affinity", ctypes.c_size_t), ("PriorityClass", wintypes.DWORD),
                        ("SchedulingClass", wintypes.DWORD)]

        class IO(ctypes.Structure):
            _fields_ = [(n, ctypes.c_uint64) for n in ("r", "w", "o", "rb", "wb", "ob")]

        class EXT(ctypes.Structure):
            _fields_ = [("Basic", BASIC), ("Io", IO), ("ProcessMemoryLimit", ctypes.c_size_t),
                        ("JobMemoryLimit", ctypes.c_size_t), ("PeakProcessMemoryUsed", ctypes.c_size_t),
                        ("PeakJobMemoryUsed", ctypes.c_size_t)]

        k32.CreateJobObjectW.restype = wintypes.HANDLE
        k32.OpenProcess.restype = wintypes.HANDLE
        job = k32.CreateJobObjectW(None, None)
        info = EXT()
        info.Basic.LimitFlags = 0x2000  # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
        k32.SetInformationJobObject(wintypes.HANDLE(job), 9, ctypes.byref(info), ctypes.sizeof(info))
        h = k32.OpenProcess(0x0001 | 0x0100, False, child.pid)  # PROCESS_TERMINATE | PROCESS_SET_QUOTA
        k32.AssignProcessToJobObject(wintypes.HANDLE(job), wintypes.HANDLE(h))
        _job = job  # keep the handle open for our lifetime
    except Exception as e:
        log(f"job object failed: {e!r}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--rank", type=float, default=ranks.MAX)
    ap.add_argument("--kickoff-only", action="store_true", help="no human limits, only the speedflip kickoffs")
    ap.add_argument("--no-kickoff", action="store_true")
    ap.add_argument("cmd", nargs=argparse.REMAINDER)
    a = ap.parse_args()
    cmd = a.cmd[1:] if a.cmd and a.cmd[0] == "--" else a.cmd
    if not cmd:
        raise SystemExit("usage: humanizer.py --rank N -- <bot command>")

    global RANK, KICKOFFS
    RANK, KICKOFFS = ranks.norm(a.rank), not a.no_kickoff
    p = ranks.params(ranks.MAX if a.kickoff_only else a.rank)
    upstream = int(os.environ.get("RLBOT_SERVER_PORT", "23234"))
    lst = socket.socket()
    lst.bind(("127.0.0.1", 0))
    lst.listen(4)
    port = lst.getsockname()[1]
    log(f"rank {a.rank} ({ranks.name(a.rank)}) params {p}; proxy {port} -> {upstream}; cmd {cmd}")

    global REAL_AGENT_ID
    REAL_AGENT_ID = os.environ.get("RLBOT_AGENT_ID", "")
    # our variants add /human-rN or /pro-<name>-rN; the bot sees its own id (Ripple picks its model from it)
    bot_agent_id = re.sub(r"/(human|pro-[A-Za-z0-9]+)-r\d+(?:\.\d+)?$", "", REAL_AGENT_ID)
    env = dict(os.environ, RLBOT_SERVER_PORT=str(port), RLBOT_AGENT_ID=bot_agent_id)
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    out = open(LOG_DIR / f"bot-{REAL_AGENT_ID.replace('/', '_')}.log", "w", encoding="utf-8", errors="replace")
    child = subprocess.Popen(cmd, env=env, cwd=os.getcwd(), creationflags=flags, stdout=out, stderr=subprocess.STDOUT)
    kill_with_me(child)

    def accept_loop():
        while True:
            try:
                s, _ = lst.accept()
            except OSError:
                return
            try:
                Relay(s, upstream, p).start()
                log("bot connected")
            except OSError as e:
                log(f"upstream connect failed: {e!r}")
                s.close()

    threading.Thread(target=accept_loop, daemon=True).start()
    try:
        child.wait()
    except KeyboardInterrupt:
        pass
    finally:
        if child.poll() is None:
            child.kill()
        log(f"bot exited ({child.returncode})")
        if child.returncode not in (0, None):
            report_crash(child.returncode, out.name)


def report_crash(code, bot_log):
    """Tell the app a bot crashed (RLBot then holds the kickoff waiting for it)."""
    import json
    try:
        out_lines = open(bot_log, encoding="utf-8", errors="replace").read().splitlines()
        tail = [ln for ln in out_lines if ln.strip()][-3:]
    except OSError:
        tail = []
    parts = re.sub(r"/(human|pro-[A-Za-z0-9]+)-r\d+(?:\.\d+)?$", "", REAL_AGENT_ID).split("/")
    name = (parts[1] if len(parts) > 1 else parts[0]).replace("_", " ").title()
    entry = {"t": time.time(), "agent": REAL_AGENT_ID, "name": name, "code": code, "tail": tail}
    try:
        with open(LOG_DIR.parent / "crashes.jsonl", "a", encoding="utf-8") as f:
            f.write(json.dumps(entry) + "\n")
    except OSError:
        pass


if __name__ == "__main__":
    main()
