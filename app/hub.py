"""RL Practice Hub - local back end for the app window.

Runs a small HTTP server on 127.0.0.1 and opens the UI (web/) in an Edge app window. It does what the
old launcher did (status, start Rocket League without anti-cheat, add bots) plus: rank-adjustable
human-style bots, match recording, and post-game coaching reports.

Run with the app's Python (installed next to it by Setup.exe):  pythonw hub.py
"""
import json
import os
import re
import socket
import subprocess
import sys
import threading
import time
import traceback
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse

APP = Path(__file__).resolve().parent
KIT = APP.parent
sys.path.insert(0, str(APP))
import analysis  # noqa: E402
import career  # noqa: E402
import ingame  # noqa: E402
import overlay  # noqa: E402
import host  # noqa: E402
import lineup as lineup_mod  # noqa: E402
import maps  # noqa: E402
import ranks  # noqa: E402
import setup_wizard  # noqa: E402  (also switches SSL to the Windows certificate store)
from recorder import Recorder  # noqa: E402

PORT = int(os.environ.get("RLPH_PORT", "47561"))   # override only for testing a second copy
LOCAL = Path(os.environ["LOCALAPPDATA"])
RLBOT5 = LOCAL / "RLBot5"
RUN = RLBOT5 / "lan-run"
MATCHES = RUN / "matches"
LOGS = RUN / "logs"
SETTINGS_FILE = RUN / "hub-settings.json"
SERVER_EXE = setup_wizard.SERVER_EXE
GUI_PY = setup_wizard.GUI_PY          # classic (v4) bots only, optional
TOOLS = KIT / "tools"
RADMIN = setup_wizard.RADMIN
BAKKES = setup_wizard.BAKKES
ROCKET_PLUGIN = setup_wizard.ROCKET_PLUGIN
RL_ARGS = ["-rlbot", "RLBot_ControllerURL=127.0.0.1:23233", "RLBot_PacketSendRate=240", "-nomovie"]
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)

for d in (RUN, MATCHES, LOGS):
    d.mkdir(parents=True, exist_ok=True)


def log(msg):
    with open(LOGS / "hub.log", "a", encoding="utf-8") as f:
        f.write(time.strftime("%Y-%m-%d %H:%M:%S ") + msg + "\n")


# --------------------------------------------------------------------------- settings
DEFAULT_SETTINGS = {"api_key": "", "my_name": "", "auto_ai": False, "lineup": None, "ai_engine": "claude_code", "ballchasing_key": ""}


def load_settings() -> dict:
    s = dict(DEFAULT_SETTINGS)
    try:
        s.update(json.loads(SETTINGS_FILE.read_text(encoding="utf-8")))
    except (OSError, ValueError):
        pass
    return s


def save_settings(s: dict):
    SETTINGS_FILE.write_text(json.dumps(s, indent=1), encoding="utf-8")


# --------------------------------------------------------------------------- bots
SKILL = {   # rough estimates for the bots as shipped (full strength)
    "Nexto": ("GC-SSL", 20), "Nexto (Toxic!)": ("GC-SSL", 20), "Ripple v1.1": ("SSL-trained", 19),
    "Ripple v1.0": ("SSL-trained", 19), "Kilobyte": ("Bronze-SSL (own ranks)", 19), "Necto": ("Champ-GC", 16),
    "SeerV6 32400": ("Champ", 15), "Seer v0": ("Diamond-Champ", 14), "Nexto-EZ": ("easier Nexto", 12),
}
RECOMMENDED = {"Ripple v1.1": "Most human-like: trained on SSL/RLCS replays with human reaction time."}
_bots = {"list": [], "loaded": False, "error": None}


def _details(path: str) -> dict:
    try:
        import tomllib
        with open(path, "rb") as f:
            d = tomllib.load(f).get("details", {})
        return {"description": str(d.get("description", "")).strip(), "developer": d.get("developer", ""),
                "fun_fact": d.get("fun_fact", "")}
    except Exception:
        return {}


def load_bots():
    try:
        # classic bots need RLBotGUI's Python; otherwise ours (python.exe, not pythonw, so stdout is captured)
        py = GUI_PY if GUI_PY.exists() else Path(sys.executable).with_name("python.exe")
        out = subprocess.run([str(py), "-I", str(TOOLS / "bot_catalog.py")], capture_output=True,
                             text=True, timeout=180, creationflags=NO_WINDOW)
        bots = json.loads(out.stdout)
        for b in bots:
            if isinstance(b.get("tags"), str):
                b["tags"] = [t.strip() for t in b["tags"].split(",") if t.strip()]
            b["tags"] = b.get("tags") or []
            name = b["name"]
            key = "Kilobyte" if name.startswith("Kilobyte") else name
            sk = SKILL.get(key)
            b["skill"], b["skill_score"] = (sk[0], sk[1]) if sk else ("", 0)
            b["kilobyte"] = key == "Kilobyte"
            memes = "memebot" in (b.get("tags") or [])
            b["rankable"] = b["set"] == "v5" and not memes
            b["recommended"] = RECOMMENDED.get(name, "")
            if b["set"] == "v5":
                b.update(_details(b["path"]))
        bots.sort(key=lambda b: (b["set"] != "v5", -b["skill_score"], b["name"].lower()))
        _bots["list"] = bots
        _bots["error"] = None
    except Exception as e:
        _bots["error"] = f"Couldn't read the bot list: {e}"
        log(traceback.format_exc())
    _bots["loaded"] = True


# --------------------------------------------------------------------------- system status
def radmin_ip():
    try:
        import psutil
        for name, addrs in psutil.net_if_addrs().items():
            if name.lower().startswith("radmin"):
                for a in addrs:
                    if a.family == socket.AF_INET and a.address.startswith("26."):
                        return a.address
    except Exception:
        pass
    return None


def rl_state() -> str:
    """off | rlbot (ready) | eac (anti-cheat on) | plain (started without RLBot args)"""
    import psutil
    rl, eac = None, False
    for p in psutil.process_iter(["name"]):
        n = (p.info["name"] or "").lower()
        if n == "rocketleague.exe":
            rl = p
        elif n.startswith("easyanticheat"):
            eac = True
    if not rl:
        return "off"
    try:
        cmd = " ".join(rl.cmdline())
    except Exception:
        cmd = ""
    if "RLBot_ControllerURL" in cmd:
        return "rlbot"
    return "eac" if (eac or not cmd) else "plain"


def find_rl():
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam") as k:
            steam = winreg.QueryValueEx(k, "SteamPath")[0]
        libs = [steam]
        vdf = Path(steam) / "steamapps" / "libraryfolders.vdf"
        if vdf.exists():
            libs += [m.replace("\\\\", "\\") for m in re.findall(r'"path"\s+"([^"]+)"', vdf.read_text(errors="ignore"))]
        for lib in libs:
            exe = Path(lib) / "steamapps" / "common" / "rocketleague" / "Binaries" / "Win64" / "RocketLeague.exe"
            if exe.exists():
                return {"exe": str(exe), "store": "Steam"}
    except OSError:
        pass
    man = Path(os.environ.get("ProgramData", r"C:\ProgramData")) / "Epic" / "EpicGamesLauncher" / "Data" / "Manifests"
    for f in man.glob("*.item") if man.exists() else []:
        try:
            m = json.loads(f.read_text(encoding="utf-8", errors="ignore"))
            if "Rocket League" in m.get("DisplayName", ""):
                exe = Path(m["InstallLocation"]) / "Binaries" / "Win64" / "RocketLeague.exe"
                if exe.exists():
                    return {"exe": str(exe), "store": "Epic"}
        except (OSError, ValueError, KeyError):
            pass
    return None


def kill(name: str):
    import psutil
    for p in psutil.process_iter(["name"]):
        if (p.info["name"] or "").lower() == name.lower():
            try:
                p.kill()
            except Exception:
                pass


def start_rocket_league(force_restart: bool) -> dict:
    rl = find_rl()
    if not rl:
        return {"ok": False, "error": "Couldn't find Rocket League (Steam or Epic)."}
    st = rl_state()
    if st == "rlbot":
        return {"ok": True, "message": "Rocket League is already running in RLBot mode."}
    if st in ("eac", "plain"):
        if not force_restart:
            return {"ok": False, "needs_restart": True,
                    "error": "Rocket League is open with anti-cheat on. Close and restart it without anti-cheat?"}
        kill("RocketLeague.exe")
        for _ in range(20):
            if rl_state() == "off":
                break
            time.sleep(0.5)
        if rl_state() != "off":
            return {"ok": False, "error": "Couldn't close Rocket League. Quit it from its menu, then try again."}
    if BAKKES.exists():   # restart so it injects into the new game (it gets stuck after a failed injection)
        kill("BakkesMod.exe")
        subprocess.Popen([str(BAKKES)], cwd=str(BAKKES.parent))
    env = dict(os.environ)
    exe, extra = rl["exe"], ""
    if rl["store"] == "Steam":
        import psutil
        if not any((p.info["name"] or "").lower() == "steam.exe" for p in psutil.process_iter(["name"])):
            os.startfile("steam://open/main")
            time.sleep(8)
        env.update(SteamAppId="252950", SteamGameId="252950")
    else:
        epic = epic_login_args()
        if "error" in epic:
            return {"ok": False, "error": epic["error"]}
        exe, extra = epic["exe"], epic["args"]
    # a command-line string so Epic's login arguments pass through exactly as the game logged them
    cmd = subprocess.list2cmdline([exe] + RL_ARGS) + (" " + extra if extra else "")
    subprocess.Popen(cmd, cwd=str(Path(exe).parent), env=env)
    return {"ok": True, "message": f"Rocket League is starting ({rl['store']}, no anti-cheat). When it's up: Home > Host."}


EPIC_URL = ("com.epicgames.launcher://apps/9773aa1aa54f4f7b80e44bef04986cea%3A530145df28a24424923f5828cc9031a1"
            "%3ASugar?action=launch&silent=true")


def _documents() -> Path:
    try:
        import ctypes
        from ctypes import wintypes
        buf = ctypes.create_unicode_buffer(wintypes.MAX_PATH)
        ctypes.windll.shell32.SHGetFolderPathW(None, 5, None, 0, buf)   # CSIDL_PERSONAL (handles OneDrive moves)
        if buf.value:
            return Path(buf.value)
    except Exception:  # noqa: BLE001
        pass
    return Path(os.environ.get("USERPROFILE", "")) / "Documents"


def epic_login_args() -> dict:
    """Epic needs its login arguments, which only a launch through the Epic launcher provides (and that
    launch has anti-cheat on). Same method RLBot uses: start it once through Epic, read the arguments
    the game writes to Launch.log, close that copy, then start RocketLeague.exe with them directly."""
    log_file = _documents() / "My Games" / "Rocket League" / "TAGame" / "Logs" / "Launch.log"
    try:
        log_file.unlink(missing_ok=True)
    except OSError:
        pass
    os.startfile(EPIC_URL)
    found = None
    for _ in range(240):
        time.sleep(0.5)
        try:
            text = log_file.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        cmd = re.search(r"Init: Command line: (.*)", text)
        base = re.search(r"Init: Base directory: (.*)", text)
        if cmd and base:
            found = {"args": cmd.group(1).strip(), "exe": str(Path(base.group(1).strip()) / "RocketLeague.exe")}
            break
    if not found:
        return {"error": "Rocket League didn't start through Epic within 2 minutes. Make sure you're signed in to "
                         "the Epic Games Launcher, then try again."}
    for _ in range(40):
        if rl_state() != "off":
            break
        time.sleep(0.25)
    kill("RocketLeague.exe")
    for _ in range(60):
        if rl_state() == "off":
            break
        time.sleep(0.5)
    if rl_state() != "off":
        return {"error": "Couldn't close the anti-cheat copy of Rocket League. Close it, then try again."}
    if BAKKES.exists():   # it tried (and failed) to inject into the anti-cheat copy: restart it
        kill("BakkesMod.exe")
        subprocess.Popen([str(BAKKES)], cwd=str(BAKKES.parent))
    if not Path(found["exe"]).exists():
        found["exe"] = find_rl()["exe"]
    return found


# --------------------------------------------------------------------------- RLBot match + recording
class Session:
    def __init__(self):
        self.mm = None
        self.recorder = None
        self.match_dir = None
        self.meta = {}
        self.lock = threading.Lock()
        self.ended_since = None
        self.last_report = None
        self.ai_jobs = {}
        self.classic_proc = None
        self.handler_added = False

    def _packet(self, packet):
        rec = self.recorder
        if rec is not None:
            rec.on_packet(packet)

    def _drop_mm(self):
        if self.mm is not None:
            try:
                self.mm.rlbot_interface.disconnect()
            except Exception:
                pass
        self.mm = None

    def start_server(self, port: int = 23234) -> bool:
        """Make sure RLBotServer is running; True if it had to be started."""
        import psutil
        if any((p.info["name"] or "").lower() == "rlbotserver.exe" for p in psutil.process_iter(["name"])):
            return False
        subprocess.Popen([str(SERVER_EXE), str(port)], cwd=str(SERVER_EXE.parent), creationflags=NO_WINDOW)
        for _ in range(60):
            try:
                with socket.create_connection(("127.0.0.1", port), timeout=0.5):
                    return True
            except OSError:
                time.sleep(0.25)
        raise RuntimeError("RLBotServer didn't start.")

    def spawn_v5(self, lu: dict) -> dict:
        from rlbot.managers import MatchManager
        with self.lock:
            if maps.resolve(lu.get("game_mode"), lu.get("game_map"))[0] != "Soccar":
                # the rank scale is built for Soccar; other modes play every bot at full strength
                for car in lu.get("blue", []) + lu.get("orange", []):
                    if car:
                        car["rank"] = ranks.MAX
            text = lineup_mod.build_match_toml(lu)
            toml = RUN / "match.toml"
            toml.write_text(text, encoding="utf-8")
            if self.start_server():      # a fresh server: any old connection is dead
                self._drop_mm()
            if self.mm is None or not self.mm.rlbot_interface.is_connected:
                self.mm = MatchManager(SERVER_EXE)
                if not self.handler_added:   # SocketRelay handler lists are shared class attributes
                    self.mm.rlbot_interface.packet_handlers.append(self._packet)
                    self.handler_added = True
            mode = maps.resolve(lu.get("game_mode"), lu.get("game_map"))[0]
            self.crash_since = time.time()
            if self.recorder is None and maps.reports_supported(mode):
                self.match_dir = MATCHES / datetime.now().strftime("%Y%m%d-%H%M%S")
                self.recorder = Recorder(self.match_dir)
                self.meta = {"started": datetime.now().isoformat(timespec="seconds"), "bots": []}
                self.ended_since = None
            if self.recorder is not None:
                for team, key in ((0, "blue"), (1, "orange")):
                    for car in lu.get(key, []):
                        if car and car.get("path"):
                            self.meta.setdefault("bots", []).append({
                                "team": team, "name": car.get("name", ""), "rank": car.get("rank"),
                                "style": car.get("style"), "rank_name": ranks.name(car.get("rank", 22))})
                self.meta["mode"] = mode
                (self.match_dir / "meta.json").write_text(json.dumps(self.meta, indent=1), encoding="utf-8")
            try:
                self.mm.start_match(toml, wait_for_start=False)
            except OSError:
                # the server was restarted or killed since we connected: drop the dead link and retry once
                log("stale RLBot connection, reconnecting")
                self._drop_mm()
                self.start_server()
                self.mm = MatchManager(SERVER_EXE)
                self.mm.start_match(toml, wait_for_start=False)
        if self.recorder is None:
            return {"ok": True, "message": f"Bots are joining. Coaching reports are for standard-field modes, so {mode} isn't recorded."}
        return {"ok": True, "message": "Bots are joining. Recording this match for your coaching report."}

    def spawn_classic(self, lu: dict) -> dict:
        lineup_file = RUN / "lineup-classic.json"
        gm, gmap = maps.classic(lu.get("game_mode", "Soccar"), lu.get("game_map"))
        if gm is None:
            return {"ok": False, "error": "Classic bots can't play this mode. Use the human-style set."}
        data = {"human_team": lu.get("human_team", 0), "launcher": "NoLaunch", "game_mode": gm, "game_map": gmap,
                "blue": [c["path"] for c in lu.get("blue", []) if c and c.get("path")],
                "orange": [c["path"] for c in lu.get("orange", []) if c and c.get("path")]}
        lineup_file.write_text(json.dumps(data), encoding="utf-8")
        self.classic_proc = subprocess.Popen([str(GUI_PY), str(TOOLS / "spawn_bots.py"), str(lineup_file)], cwd=str(RUN))
        return {"ok": True, "message": "Classic bots are starting in their own window (no rank control or report)."}

    def finish(self, reason: str) -> dict | None:
        """Stop recording and build the report (bots keep playing unless stop() is called)."""
        with self.lock:
            rec, mdir = self.recorder, self.match_dir
            self.recorder = None
            self.ended_since = None
        if rec is None:
            return None
        rec.close()
        try:
            rep = analysis.analyze(mdir)
        except Exception as e:
            log("analysis failed: " + traceback.format_exc())
            return {"error": f"Couldn't analyze the match: {e}"}
        if rep["duration_min"] < 0.5 or not rep["players"]:
            return {"error": "Not enough play recorded for a report (needs at least 30 seconds with a human player)."}
        rep["id"] = mdir.name
        rep["created"] = datetime.now().isoformat(timespec="seconds")
        rep["reason"] = reason
        rep["opponents"] = self.meta.get("bots", [])
        rep["ai"] = {}
        (mdir / "report.json").write_text(json.dumps(rep, indent=1), encoding="utf-8")
        self.last_report = mdir.name
        if load_settings().get("auto_ai"):
            for pid in rep["players"]:
                self.start_ai(mdir.name, pid)
        return {"ok": True, "id": mdir.name}

    def stop(self) -> dict:
        self.crash_since = None
        res = self.finish("bots removed")
        try:
            if self.mm is not None:
                self.mm.shut_down()
        except Exception:
            kill("RLBotServer.exe")
        self.mm = None
        if self.classic_proc and self.classic_proc.poll() is None:
            self.classic_proc.kill()
        return {"ok": True, "report": res}

    def watch(self):
        """Build the report automatically when the match ends."""
        while True:
            time.sleep(1)
            rec = self.recorder
            if rec is None:
                continue
            if rec.phase == "ended":
                self.ended_since = self.ended_since or time.time()
                if time.time() - self.ended_since > 4:
                    try:
                        career_game_over(rec)
                    except Exception:
                        log("career: " + traceback.format_exc())
                    self.finish("match ended")
            else:
                self.ended_since = None

    def start_ai(self, rid: str, pid: str):
        key = f"{rid}:{pid}"
        if self.ai_jobs.get(key) == "running":
            return
        self.ai_jobs[key] = "running"

        def run():
            import coach_ai
            path = MATCHES / rid / "report.json"
            try:
                rep = json.loads(path.read_text(encoding="utf-8"))
                st = load_settings()
                text = coach_ai.summarize(rep, pid, st.get("api_key") or None, st.get("ai_engine", "claude_code"))
                rep = json.loads(path.read_text(encoding="utf-8"))
                rep.setdefault("ai", {})[pid] = {"text": text, "at": datetime.now().isoformat(timespec="seconds")}
                path.write_text(json.dumps(rep, indent=1), encoding="utf-8")
                self.ai_jobs[key] = "done"
            except Exception as e:
                self.ai_jobs[key] = "error: " + str(e)
                log("ai: " + traceback.format_exc())

        threading.Thread(target=run, daemon=True).start()

    def status(self) -> dict:
        rec = self.recorder
        return {"recording": rec is not None, "rec": rec.status() if rec else None,
                "match_id": self.match_dir.name if (rec and self.match_dir) else None,
                "bots": self.meta.get("bots", []) if rec else [], "last_report": self.last_report,
                "crashes": recent_crashes(getattr(self, "crash_since", None))}


S = Session()


# --------------------------------------------------------------------------- career mode
_career_game = {"series": None, "state": None, "error": None}   # the career game being played now


def career_view() -> dict:
    with career._lock:
        c = career.load()
        if c is None:
            return {"exists": False, "regions": career.REGION_NAMES, "ranks": ranks.all_ranks(), "rl": rl_state(),
                    "source": "Liquipedia (liquipedia.net/rocketleague), CC-BY-SA 3.0", "careers": career.careers()}
        v = career.view(c)
        v["careers"] = career.careers()
        v["regions"] = career.REGION_NAMES
    v["game"] = dict(_career_game)
    rec = S.recorder
    if rec is not None and _career_game["series"]:
        v["game"]["live"] = {"score": rec.score, "clock": rec.clock, "phase": rec.phase}
    v["rl"] = rl_state()
    return v


def career_play() -> dict:
    """Hosts your next career game: the event's map, your teammates and the opponents as named pro bots."""
    if rl_state() != "rlbot":
        return {"ok": False, "error": "Start Rocket League from the app first (Play page), then try again."}
    if not _bots["loaded"]:
        return {"ok": False, "error": "Still loading the bots. Try again in a few seconds."}
    with career._lock:
        c = career.load()
        if c is None:
            return {"ok": False, "error": "Start a career first."}
        spec = career.next_game(c, _bots["list"])
    if not spec["ok"]:
        return spec
    if S.mm is not None or S.recorder is not None or (S.classic_proc and S.classic_proc.poll() is None):
        _career_game["series"] = None       # a stop here must not count as a finished game
        S.stop()
    mode, _, upk = maps.resolve("Soccar", spec["map"])
    _career_game.update(series=None, state="loading", error=None)
    h = host.host(mode, upk)
    if not h["ok"]:
        _career_game.update(state=None, error=h.get("error"))
        return h
    lu = {"human_team": 0, "game_mode": "Soccar", "game_map": spec["map"], "launcher": "NoLaunch",
          "blue": spec["blue"], "orange": spec["orange"]}
    res = S.spawn_v5(lu)
    S.meta["career"] = {"series": spec["series"], "game_no": spec["game_no"], "opponent": spec["opponent"]}
    _career_game.update(series=spec["series"], state="playing", game_no=spec["game_no"],
                        map=maps.label(spec["map"]), opponent=spec["opponent"], friends=spec.get("friends", []))
    msg = f"Game {spec['game_no']} vs {spec['opponent']} on {maps.label(spec['map'])}."
    if spec.get("friends"):
        msg += f" {' and '.join(spec['friends'])}: join in Rocket Plugin (your Radmin IP, port 7777) and pick Blue."
    return {"ok": True, "message": msg, "spawn": res}


def career_game_over(rec):
    """Called when a career game ends: score it, then the player picks Next game in the career menu."""
    sid = _career_game.get("series")
    if not sid or rec is None:
        return
    _career_game["series"] = None
    stats, team_score, friend_stats = None, 0, {}
    for pid, info in rec.players.items():
        if info.get("team") == 0:
            team_score += (rec.final.get(pid) or {}).get("score", 0)
    humans = [pid for pid, info in rec.players.items() if info.get("team") == 0 and not info.get("bot")]
    with career._lock:
        c = career.load()
        if c is None:
            return
        # the host and any friends who joined: matched by their Rocket League names
        who = career.match_humans(c, [rec.players[h].get("name", "") for h in humans])
        for h in humans:
            k = who.get(rec.players[h].get("name", ""))
            if k == "you" and stats is None:
                stats = dict(rec.final.get(h) or {})
                stats["team_score"] = team_score
            elif k and k != "you":
                friend_stats[k] = dict(rec.final.get(h) or {})
        res = career.game_finished(c, sid, list(rec.score), getattr(rec, "overtime", False), stats, friend_stats)
        if res.get("ok"):
            career.save(c)
    _career_game.update(state="finished", result=res, score=list(rec.score))
    threading.Thread(target=show_career, daemon=True).start()   # back to the hub with the result


def show_career():
    if ingame.show("/career.html"):     # the hub is drawn inside the game
        return
    overlay.show(f"http://127.0.0.1:{PORT}/career.html", RUN / "career-window")


def career_action(what: str, body: dict) -> dict:
    if what == "play":
        res = career_play()
        if res.get("ok") and not ingame.active():     # the game comes to the front for the match
            threading.Thread(target=overlay.hide, daemon=True).start()
        return res
    if what in ("open", "show"):     # F9 in the game, the front menu (our BakkesMod plugin)
        threading.Thread(target=show_career, daemon=True).start()
        return {"ok": True, "rl": rl_state()}
    if what == "hide":               # back to Rocket League
        threading.Thread(target=overlay.hide, kwargs={"to_game": bool(body.get("to_game", True))},
                         daemon=True).start()
        return {"ok": True}
    if what == "dismiss":            # the result screen was seen
        if _career_game.get("state") == "finished":
            _career_game.update(state=None, result=None)
        return {"ok": True}
    with career._lock:
        if what == "new":
            try:
                career.new(body.get("name"), body.get("region"), body.get("start") or "bubble", body.get("team"),
                           body.get("difficulty") or "realistic")
            except ValueError as e:
                return {"ok": False, "error": str(e)}
            return {"ok": True}
        if what == "delete":         # a career (id), or the one being played
            playing = not body.get("id") or body.get("id") == career.active_id()
            career.delete(body.get("id"))
            if playing:
                _career_game.update(series=None, state=None)
            return {"ok": True}
        if what in ("friend_add", "friend_remove", "friend_here"):
            c = career.load()
            if c is None:
                return {"ok": False, "error": "Start a career first."}
            if _career_game.get("series") and what != "friend_here":
                return {"ok": False, "error": "Change your roster between games, not during one."}
            if what == "friend_add":
                res = career.add_friend(c, str(body.get("name") or ""))
            elif what == "friend_remove":
                res = career.remove_friend(c, str(body.get("id") or ""))
            else:
                res = career.set_friend_here(c, str(body.get("id") or ""), bool(body.get("here")))
            if res.get("ok"):
                career.save(c)
            return res
        if what in ("switch", "restart"):
            if _career_game.get("series"):
                return {"ok": False, "error": "Finish or leave the match you're playing first."}
            res = career.switch(str(body.get("id") or "")) if what == "switch" else career.restart(body.get("id"))
            if res.get("ok"):
                _career_game.update(series=None, state=None, result=None)
            return res
        c = career.load()
        if c is None:
            return {"ok": False, "error": "Start a career first."}
        if what == "advance":
            res = career.advance(c)
        elif what == "sim":
            res = career.sim_my_series(c)
        elif what == "offer":
            oid = str(body.get("id", ""))
            res = career.take_offer(c, oid) if body.get("accept") else career.decline_offer(c, oid)
        elif what == "reach_out":
            res = career.reach_out(c, str(body.get("id", "")))
        elif what == "fill":
            res = career.quick_fill(c)
        elif what == "read":             # inbox: one message (id) or all
            res = career.mark_read(c, body.get("id"))
        elif what == "difficulty":
            res = career.set_difficulty(c, str(body.get("level") or ""))
        elif what == "stop_game":
            _career_game.update(series=None, state=None)
            S.stop()
            return {"ok": True}
        else:
            return {"ok": False, "error": f"Unknown career action: {what}"}
        if res.get("ok"):
            career.save(c)
        return res
# the open app window reloads itself when the page files change (e.g. after an update)
UI_VERSION = str(int(max(p.stat().st_mtime for p in (APP / "web").iterdir())))


_division_proc = None


def division_status() -> dict:
    """Progress of the GC-division / SSL benchmark sampler (sample_divisions.py)."""
    try:
        st = json.loads((RUN / "division-sample.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        st = {}
    # also "running" if a sampler started by an earlier hub is still writing progress
    running = (_division_proc is not None and _division_proc.poll() is None) or \
        (not st.get("done", True) and time.time() - st.get("updated", 0) < 3700)
    cells = {k: len(v.get("rows", [])) for k, v in st.get("cells", {}).items()}
    return {"running": running, "status": st.get("status", ""), "done": st.get("done", False),
            "cells": cells, "replays": len(st.get("seen_replays", [])), "has_key": bool(load_settings().get("ballchasing_key"))}


def start_division_build() -> dict:
    global _division_proc
    if division_status()["running"]:
        return {"ok": True, "message": "Already building."}
    if not load_settings().get("ballchasing_key"):
        return {"ok": False, "error": "Add your ballchasing API key first."}
    _division_proc = subprocess.Popen([sys.executable, str(APP / "sample_divisions.py")], cwd=str(APP),
                                      creationflags=NO_WINDOW,
                                      stdout=open(LOGS / "division-sample.log", "a", encoding="utf-8"),
                                      stderr=subprocess.STDOUT)
    return {"ok": True, "message": "Building up-to-date rank benchmarks in the background. Top ranks come first; the full ladder takes several hours."}


def recent_crashes(since: float | None) -> list[dict]:
    """Bots that crashed since the last spawn (written by humanizer.py)."""
    f = RUN / "crashes.jsonl"
    if not since or not f.exists():
        return []
    out = []
    for line in f.read_text(encoding="utf-8", errors="replace").splitlines()[-30:]:
        try:
            c = json.loads(line)
        except ValueError:
            continue
        if c.get("t", 0) >= since - 2:
            out.append(c)
    return out
_last_ping = time.time()


def reports_list():
    out = []
    for d in sorted(MATCHES.glob("*/report.json"), reverse=True):
        try:
            r = json.loads(d.read_text(encoding="utf-8"))
            out.append({"id": r["id"], "created": r.get("created"), "score": r.get("score"),
                        "duration_min": r.get("duration_min"), "teams": r.get("teams"),
                        "opponents": r.get("opponents", []),
                        "players": [{"name": p["name"], "team": p["team"]} for p in r["players"].values()]})
        except (OSError, ValueError, KeyError):
            pass
    return out


# --------------------------------------------------------------------------- HTTP
class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _json(self, obj, code=200):
        data = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _body(self):
        n = int(self.headers.get("Content-Length") or 0)
        return json.loads(self.rfile.read(n) or b"{}") if n else {}

    def _local_only(self) -> bool:
        # Only our own window may call the API (blocks other web pages from poking localhost).
        origin = self.headers.get("Origin")
        return origin in (None, f"http://127.0.0.1:{PORT}", f"http://localhost:{PORT}")

    def do_GET(self):
        global _last_ping
        path = urlparse(self.path).path
        try:
            if path.startswith("/api/"):
                _last_ping = time.time()
                return self._api_get(path)
            return self._static(path)
        except Exception as e:
            log(traceback.format_exc())
            self._json({"ok": False, "error": str(e)}, 500)

    def do_POST(self):
        global _last_ping
        if not self._local_only():
            return self._json({"ok": False, "error": "forbidden"}, 403)
        _last_ping = time.time()
        path = urlparse(self.path).path
        try:
            return self._api_post(path, self._body())
        except Exception as e:
            log(traceback.format_exc())
            self._json({"ok": False, "error": str(e)}, 500)

    def _static(self, path):
        web = APP / "web"
        f = (web / (path.lstrip("/") or "index.html")).resolve()
        if web not in f.parents or not f.is_file():
            f = web / "index.html"
        ctype = {".html": "text/html", ".js": "text/javascript", ".css": "text/css", ".svg": "image/svg+xml",
                 ".png": "image/png", ".ico": "image/x-icon"}.get(f.suffix, "application/octet-stream")
        data = f.read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", ctype + ("; charset=utf-8" if ctype.startswith("text") else ""))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _api_get(self, path):
        if path == "/api/career":
            return self._json(career_view())
        if path == "/api/status":
            ip = radmin_ip()
            return self._json({
                "radmin": {"ip": ip, "installed": RADMIN.exists()},
                "rocket_plugin": ROCKET_PLUGIN.exists(), "bakkesmod": BAKKES.exists(),
                "rl": rl_state(),
                "bots": {"loaded": _bots["loaded"], "error": _bots["error"],
                         "v5": sum(1 for b in _bots["list"] if b["set"] == "v5"),
                         "classic": sum(1 for b in _bots["list"] if b["set"] == "classic"),
                         "classic_problems": sum(1 for b in _bots["list"] if b["set"] == "classic" and not b["ready"])},
                "session": S.status(),
                "ai_jobs": S.ai_jobs,
                "ui_version": UI_VERSION,
                "version": setup_wizard.version(),
                "update": setup_wizard.UPDATE.get("available"),
            })
        if path == "/api/bots":
            return self._json({"loaded": _bots["loaded"], "error": _bots["error"], "bots": _bots["list"]})
        if path == "/api/benchmarks/build":
            return self._json(division_status())
        if path == "/api/benchmarks":
            b = analysis.benchmarks()
            return self._json({**b, "metrics": {k: {"label": v[0], "unit": v[1], "better": v[2]}
                                                for k, v in analysis.BENCH_META.items()}})
        if path == "/api/maps":
            return self._json({"modes": maps.modes()})
        if path == "/api/setup":
            return self._json(setup_wizard.checks(find_rl()))
        if path == "/api/ranks":
            return self._json({"ranks": ranks.all_ranks(), "params": {r: ranks.params(r) for r in range(1, 23)}})
        if path == "/api/settings":
            s = load_settings()
            import coach_ai
            s["has_api_key"] = bool(s.get("api_key")) or bool(os.environ.get("ANTHROPIC_API_KEY"))
            s["claude_code"] = coach_ai.cli_status()
            s["ai_ready"] = s["claude_code"]["logged_in"] if s.get("ai_engine", "claude_code") == "claude_code" else s["has_api_key"]
            s["api_key"] = ("•" * 8 + s["api_key"][-4:]) if s.get("api_key") else ""
            s["ballchasing_key"] = ("•" * 8 + s["ballchasing_key"][-4:]) if s.get("ballchasing_key") else ""
            return self._json(s)
        if path == "/api/reports":
            return self._json({"reports": reports_list()})
        m = re.fullmatch(r"/api/reports/([\w-]+)", path)
        if m:
            p = MATCHES / m.group(1) / "report.json"
            if not p.exists():
                return self._json({"ok": False, "error": "Report not found."}, 404)
            rep = json.loads(p.read_text(encoding="utf-8"))
            if rep.get("version", 1) < 3:      # older analysis (v1 stats-only, v2 rough GC ranges): redo it
                try:
                    new = analysis.analyze(p.parent)
                    for k in ("id", "created", "reason", "opponents"):
                        new[k] = rep.get(k)
                    new["ai"] = rep.get("ai", {}) if rep.get("version", 1) >= 2 else {}
                    p.write_text(json.dumps(new, indent=1), encoding="utf-8")
                    rep = new
                except Exception:
                    log("re-analyze failed: " + traceback.format_exc())
            return self._json(rep)
        return self._json({"ok": False, "error": "unknown endpoint"}, 404)

    def _api_post(self, path, body):
        if path == "/api/ping":
            return self._json({"ok": True})
        if path == "/api/rl/start":
            return self._json(start_rocket_league(bool(body.get("force"))))
        if path in ("/api/spawn", "/api/host"):
            if rl_state() != "rlbot":
                return self._json({"ok": False, "error": "Start Rocket League from here first."})
            s = load_settings()
            s["lineup"] = body
            save_settings(s)
            lu = {"human_team": body.get("human_team", 0), "blue": body.get("blue", []),
                  "game_mode": body.get("game_mode"), "game_map": body.get("game_map"),
                  "orange": body.get("orange", []), "launcher": "NoLaunch"}
            if not any(c and c.get("path") for c in lu["blue"] + lu["orange"]):
                return self._json({"ok": False, "error": "Pick at least one bot."})
            mode = maps.resolve(lu["game_mode"], lu["game_map"])[0]
            by_path = {b["path"]: b for b in _bots["list"]}
            bad = [c.get("name") or c["path"] for c in lu["blue"] + lu["orange"]
                   if c and c.get("path") and not maps.bot_allowed(mode, by_path.get(c["path"], {}).get("tags"))]
            if bad:
                return self._json({"ok": False, "error": f"{', '.join(bad)} can't play {mode}. Pick a bot made for {mode}."})
            if path == "/api/host":
                # host the map ourselves (any map, LAN-joinable), then add the bots to it
                if S.mm is not None or S.recorder is not None or (S.classic_proc and S.classic_proc.poll() is None):
                    S.stop()
                _, _, upk = maps.resolve(lu["game_mode"], lu["game_map"])
                h = host.host(mode, upk)
                if not h["ok"]:
                    return self._json(h)
            if body.get("set") == "classic":
                return self._json(S.spawn_classic(lu))
            return self._json(S.spawn_v5(lu))
        if path.startswith("/api/career/"):
            return self._json(career_action(path.rsplit("/", 1)[1], body))
        if path == "/api/ingame/start":     # the BakkesMod plugin draws the hub inside the game
            w = max(640, min(7680, int(body.get("w") or 1920)))
            h = max(360, min(4320, int(body.get("h") or 1080)))
            return self._json(ingame.start(f"http://127.0.0.1:{PORT}", RUN / "ingame-ui", w, h))
        if path == "/api/host_plugin":
            return self._json(host.install())
        if path == "/api/stop":
            return self._json(S.stop())
        if path == "/api/setup":
            if body.get("what") == "update_install":
                # bots and RLBot run from the app's files; stop them so the installer can replace everything
                S.stop()
                kill("RLBotServer.exe")
            r = setup_wizard.action(str(body.get("what", "")))
            if body.get("what") == "rlbot":   # reload the bot list once the download finishes
                def reload_after():
                    while setup_wizard.JOBS.get("rlbot", {}).get("state") == "running":
                        time.sleep(2)
                    load_bots()
                threading.Thread(target=reload_after, daemon=True).start()
            return self._json(r)
        if path == "/api/finish":
            r = S.finish("finished early")
            return self._json(r or {"ok": False, "error": "Nothing is being recorded."})
        m = re.fullmatch(r"/api/reports/([\w-]+)/ai", path)
        if m:
            st = load_settings()
            if st.get("ai_engine", "claude_code") == "claude_code":
                import coach_ai
                if not coach_ai.cli_status()["logged_in"]:
                    return self._json({"ok": False, "error": "Sign in to Claude Code first (see Settings)."})
            elif not (st.get("api_key") or os.environ.get("ANTHROPIC_API_KEY")):
                return self._json({"ok": False, "error": "Add your Anthropic API key in Settings first."})
            S.start_ai(m.group(1), str(body.get("pid")))
            return self._json({"ok": True})
        m = re.fullmatch(r"/api/reports/([\w-]+)/delete", path)
        if m:
            import shutil
            d = MATCHES / m.group(1)
            if d.exists() and MATCHES in d.resolve().parents:
                shutil.rmtree(d)
            return self._json({"ok": True})
        if path == "/api/benchmarks/build":
            return self._json(start_division_build())
        if path == "/api/settings":
            s = load_settings()
            for k in ("my_name", "auto_ai", "ai_engine"):
                if k in body:
                    s[k] = body[k]
            if body.get("ballchasing_key") is not None and "•" not in body["ballchasing_key"]:
                s["ballchasing_key"] = body["ballchasing_key"].strip()
            if body.get("api_key") is not None and "•" not in body["api_key"]:
                s["api_key"] = body["api_key"].strip()
            save_settings(s)
            return self._json({"ok": True})
        if path == "/api/open":
            what = body.get("what")
            if what == "radmin" and RADMIN.exists():
                subprocess.Popen([str(RADMIN)])
            elif what == "repair":
                subprocess.Popen(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-NoExit", "-File",
                                  str(KIT / "classic" / "install-classic.ps1")], creationflags=subprocess.CREATE_NEW_CONSOLE)
            elif what == "reports_folder":
                os.startfile(str(MATCHES))
            elif what == "bots_reload":
                threading.Thread(target=load_bots, daemon=True).start()
            return self._json({"ok": True})
        return self._json({"ok": False, "error": "unknown endpoint"}, 404)


# --------------------------------------------------------------------------- window
def edge_path():
    for base in (os.environ.get("ProgramFiles(x86)"), os.environ.get("ProgramFiles")):
        if base:
            p = Path(base) / "Microsoft" / "Edge" / "Application" / "msedge.exe"
            if p.exists():
                return str(p)
    return None


def open_window():
    url = f"http://127.0.0.1:{PORT}/"
    edge = edge_path()
    if edge:
        subprocess.Popen([edge, f"--app={url}", f"--user-data-dir={RUN / 'window'}", "--window-size=1400,900",
                          "--no-first-run", "--no-default-browser-check", "--disable-features=Translate"])
    else:
        import webbrowser
        webbrowser.open(url)


def idle_exit():
    """Quit when the window has been closed for a while and nothing is running."""
    while True:
        time.sleep(10)
        busy = any(j.get("state") == "running" for j in setup_wizard.JOBS.values())
        # stay up while the game is open with a career or the in-game hub, so F9 brings the hub up instantly
        rl_open = overlay.rl_window() is not None
        if not rl_open and ingame.attached_at and time.time() - ingame.attached_at > 30:
            ingame.stop()                  # the game closed: close the hidden page too
        in_career = rl_open and (career.has_any() or ingame.attached_at > 0)
        if time.time() - _last_ping > 45 and S.recorder is None and S.mm is None and not busy and not in_career:
            log("window closed - exiting")
            os._exit(0)


def main():
    try:
        srv = ThreadingHTTPServer(("127.0.0.1", PORT), Handler)
    except OSError:
        if "--career" in sys.argv:       # already running: ask it to show the hub
            try:
                import urllib.request
                req = urllib.request.Request(f"http://127.0.0.1:{PORT}/api/career/show", data=b"{}", method="POST",
                                             headers={"Content-Type": "application/json"})
                urllib.request.urlopen(req, timeout=5).read()
            except Exception:
                pass
        else:
            open_window()   # already running: just show another window
        return
    log("hub started")
    threading.Thread(target=load_bots, daemon=True).start()
    threading.Thread(target=S.watch, daemon=True).start()
    threading.Thread(target=idle_exit, daemon=True).start()
    setup_wizard.start_update_checker()
    threading.Thread(target=career.refresh_scene, daemon=True).start()   # latest pro rosters for career mode
    try:   # lets the in-game career menu start the app when it isn't running
        (RUN / "hub-command.txt").write_text(f'"{Path(sys.executable).with_name("pythonw.exe")}" "{APP / "hub.py"}" --career',
                                             encoding="utf-8")
    except OSError:
        pass
    # keep the hosting plugin in BakkesMod up to date (copies only when it changed)
    threading.Thread(target=lambda: host.status()["bakkesmod"] and not host.status()["installed"] and host.install(),
                     daemon=True).start()
    if "--career" in sys.argv:          # F9 in the game started the app: straight to the career hub
        threading.Thread(target=show_career, daemon=True).start()
    elif "--no-window" not in sys.argv:
        open_window()
    srv.serve_forever()


if __name__ == "__main__":
    main()
