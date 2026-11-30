"""Host a LAN match on any map, through the RL Practice Hub BakkesMod plugin.

Rocket Plugin only lists some maps. RLBot can load any map but only as an offline match nobody can join.
Our plugin (plugin/RLPracticeHubHost.cpp) loads the map as a LAN listen server, like Rocket Plugin does:
the app writes lan-run/host-request.txt, the plugin answers in host-result.txt. Friends then join with
Rocket Plugin -> Join (host IP, port 7777) as usual, and bots are added with ContinueAndSpawn.

BakkesMod's RCON (localhost websocket, password from its config) is used only for "plugin load", which is
on BakkesMod's default allow-list; nothing is added to that list.
"""
import base64
import hashlib
import os
import re
import shutil
import socket
import struct
import time
from pathlib import Path

APP = Path(__file__).resolve().parent
PLUGIN_SRC = APP.parent / "plugin" / "RLPracticeHubHost.dll"
PLUGIN_NAME = "rlpracticehubhost"
BM = Path(os.environ.get("APPDATA", "")) / "bakkesmod" / "bakkesmod"
PLUGIN_DST = BM / "plugins" / "RLPracticeHubHost.dll"
PLUGINS_CFG = BM / "cfg" / "plugins.cfg"
RUN = Path(os.environ["LOCALAPPDATA"]) / "RLBot5" / "lan-run"
REQUEST, RESULT = RUN / "host-request.txt", RUN / "host-result.txt"

GAME_CLASS = {"Soccar": "TAGame.GameInfo_Soccar_TA", "Hoops": "TAGame.GameInfo_Basketball_TA",
              "Snowday": "TAGame.GameInfo_Hockey_TA", "Dropshot": "TAGame.GameInfo_Breakout_TA",
              "Heatseeker": "TAGame.GameInfo_GodBall_TA", "Rumble": "TAGame.GameInfo_Items_TA",
              "Gridiron": "TAGame.GameInfo_Football_TA"}


# --------------------------------------------------------------------------- BakkesMod RCON (stdlib websocket)
def _cvar(name, default=""):
    try:
        text = (BM / "cfg" / "config.cfg").read_text(encoding="utf-8", errors="ignore")
    except OSError:
        return default
    m = re.search(rf'^{name}\s+"([^"]*)"', text, re.M)
    return m.group(1) if m else default


def _ws_send(sock, text):
    data = text.encode()
    n = len(data)
    hdr = bytes([0x81]) + (bytes([0x80 | n]) if n < 126 else bytes([0x80 | 126]) + struct.pack(">H", n))
    mask = os.urandom(4)
    sock.sendall(hdr + mask + bytes(b ^ mask[i % 4] for i, b in enumerate(data)))


def _ws_recv(sock, timeout=2.0):
    sock.settimeout(timeout)
    try:
        h = sock.recv(2)
        if len(h) < 2:
            return None
        n = h[1] & 0x7F
        if n == 126:
            n = struct.unpack(">H", sock.recv(2))[0]
        elif n == 127:
            n = struct.unpack(">Q", sock.recv(8))[0]
        buf = b""
        while len(buf) < n:
            buf += sock.recv(n - len(buf))
        return buf.decode(errors="replace")
    except OSError:
        return None


def rcon(*commands) -> bool:
    """Send allow-listed commands to BakkesMod. False if BakkesMod isn't reachable."""
    if _cvar("rcon_enabled", "1") != "1":
        return False
    port = int(_cvar("rcon_port", "9002") or 9002)
    try:
        s = socket.create_connection(("127.0.0.1", port), timeout=3)
    except OSError:
        return False
    try:
        key = base64.b64encode(os.urandom(16)).decode()
        s.sendall((f"GET / HTTP/1.1\r\nHost: 127.0.0.1:{port}\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n"
                   f"Sec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\n\r\n").encode())
        resp = b""
        while b"\r\n\r\n" not in resp:
            chunk = s.recv(1024)
            if not chunk:
                return False
            resp += chunk
        if b" 101 " not in resp.split(b"\r\n")[0]:
            return False
        _ws_send(s, "rcon_password " + _cvar("rcon_password"))
        if _ws_recv(s) != "authyes":
            return False
        for c in commands:
            _ws_send(s, c)
            _ws_recv(s, 1.0)
        return True
    finally:
        s.close()


# --------------------------------------------------------------------------- plugin install
def _sha(p: Path) -> str:
    try:
        return hashlib.sha256(p.read_bytes()).hexdigest()
    except OSError:
        return ""


def status() -> dict:
    bm = BM.exists()
    current = bm and _sha(PLUGIN_DST) == _sha(PLUGIN_SRC) and _sha(PLUGIN_SRC) != ""
    try:
        autoload = f"plugin load {PLUGIN_NAME}" in PLUGINS_CFG.read_text(encoding="utf-8", errors="ignore").lower()
    except OSError:
        autoload = False
    return {"bakkesmod": bm, "installed": bool(current and autoload), "file": PLUGIN_DST.exists()}


def install() -> dict:
    """Copy the plugin into BakkesMod, make it load with the game, and load it now if the game is open."""
    if not BM.exists():
        return {"ok": False, "error": "Install BakkesMod first."}
    if not PLUGIN_SRC.exists():
        return {"ok": False, "error": "The plugin file is missing from the app. Reinstall RL Practice Hub."}
    if _sha(PLUGIN_DST) != _sha(PLUGIN_SRC):
        try:
            shutil.copyfile(PLUGIN_SRC, PLUGIN_DST)
        except OSError:        # loaded in the running game: unload, replace, load
            rcon(f"plugin unload {PLUGIN_NAME}")
            time.sleep(1)
            try:
                shutil.copyfile(PLUGIN_SRC, PLUGIN_DST)
            except OSError as e:
                return {"ok": False, "error": f"Couldn't update the plugin while the game runs ({e}). Close Rocket League and try again."}
    try:
        cfg = PLUGINS_CFG.read_text(encoding="utf-8", errors="ignore") if PLUGINS_CFG.exists() else ""
        if f"plugin load {PLUGIN_NAME}" not in cfg.lower():
            PLUGINS_CFG.parent.mkdir(parents=True, exist_ok=True)
            PLUGINS_CFG.write_text(cfg.rstrip("\r\n") + ("\n" if cfg else "") + f"plugin load {PLUGIN_NAME}\n",
                                   encoding="utf-8")
    except OSError as e:
        return {"ok": False, "error": f"Couldn't update BakkesMod's plugin list: {e}"}
    rcon(f"plugin load {PLUGIN_NAME}")      # no-op if the game isn't running
    return {"ok": True}


# --------------------------------------------------------------------------- hosting
def _read_kv(p: Path) -> dict:
    try:
        return dict(line.split("=", 1) for line in p.read_text(encoding="utf-8").splitlines() if "=" in line)
    except OSError:
        return {}


def _ask(map_upk: str, game: str, wait: float) -> dict | None:
    rid = str(time.time_ns())
    RUN.mkdir(parents=True, exist_ok=True)
    tmp = REQUEST.with_suffix(".tmp")
    tmp.write_text(f"id={rid}\nmap={map_upk}\ngame={game}\n", encoding="ascii")
    tmp.replace(REQUEST)
    end = time.time() + wait
    while time.time() < end:
        r = _read_kv(RESULT)
        if r.get("id") == rid:
            return r
        time.sleep(0.25)
    return None


def _listening(port=7777) -> bool:
    import psutil
    for p in psutil.process_iter(["name"]):
        if (p.info["name"] or "").lower() == "rocketleague.exe":
            try:
                return any(c.laddr.port == port for c in p.net_connections(kind="udp"))
            except psutil.Error:
                return False
    return False


def host(mode: str, map_upk: str) -> dict:
    """Load map_upk as a LAN match (port 7777). Returns {"ok"} or {"ok": False, "error"}."""
    game = GAME_CLASS.get(mode)
    if not game:
        return {"ok": False, "error": f"Can't host {mode}."}
    if not status()["installed"]:
        r = install()
        if not r["ok"]:
            return r
    r = _ask(map_upk, game, 4)
    if r is None:               # plugin not loaded in this game session yet
        if not rcon(f"plugin load {PLUGIN_NAME}"):
            return {"ok": False, "error": "Couldn't reach BakkesMod. Make sure it's running and injected (the BakkesMod "
                                          "window says Injected), then try again."}
        time.sleep(1.5)
        r = _ask(map_upk, game, 5)
    if r is None:
        return {"ok": False, "error": "The RL Practice Hub BakkesMod plugin didn't answer. Restart Rocket League from the app and try again."}
    if r.get("ok") != "1":
        return {"ok": False, "error": f"Couldn't host: {r.get('msg', 'unknown error')}."}
    # the plugin answers again with ready=1 once the map is loaded and its match exists. Adding bots before
    # that makes RLBot load its own offline copy of the map, which friends can't join.
    rid, end = r["id"], time.time() + 120
    while time.time() < end:
        r = _read_kv(RESULT)
        if r.get("id") == rid and r.get("ok") != "1":
            return {"ok": False, "error": f"Couldn't host: {r.get('msg', 'unknown error')}."}
        if r.get("id") == rid and r.get("ready") == "1":
            time.sleep(1)
            if not _listening():
                return {"ok": False, "error": "The map loaded but isn't open for LAN players. Try again."}
            return {"ok": True}
        time.sleep(0.25)
    return {"ok": False, "error": "The map didn't finish loading. Try again."}