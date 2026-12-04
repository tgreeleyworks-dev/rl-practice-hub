"""The hub inside Rocket League.

A hidden (headless) Edge renders the hub pages (game.html front menu, career.html, the app's own page). The
RL Practice Hub BakkesMod plugin connects to that Edge over the DevTools protocol on 127.0.0.1, draws its frames
full screen inside the game and sends mouse, keyboard and controller input back. Pages talk to the plugin with
window.rlph("show" / "hide" / "freeplay"), a binding the plugin adds.

The DevTools port only listens on 127.0.0.1 and this Edge has its own empty profile (nothing signed in).
"""
from __future__ import annotations

import base64
import json
import os
import socket
import struct
import subprocess
import threading
import time
import urllib.request
from pathlib import Path

import overlay

CDP_PORT = int(os.environ.get("RLPH_CDP_PORT", "47562"))
_proc: subprocess.Popen | None = None
_lock = threading.Lock()
attached_at = 0.0          # last time the plugin asked for the page (it does on every connect)


def _targets() -> list | None:
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{CDP_PORT}/json", timeout=1) as r:
            return json.load(r)
    except (OSError, ValueError):
        return None


def running() -> bool:
    return _targets() is not None


def active() -> bool:
    """The plugin is drawing the hub inside the game (so the separate overlay window isn't needed)."""
    return attached_at > 0 and overlay.rl_window() is not None and running()


def start(app_url: str, profile: Path, width: int, height: int) -> dict:
    """Start the hidden Edge (once) and return the page's DevTools websocket for the plugin."""
    global _proc, attached_at
    with _lock:
        if _targets() is None:
            edge = overlay.edge_path()
            if not edge:
                return {"ok": False, "error": "Microsoft Edge is needed for the in-game hub."}
            profile.mkdir(parents=True, exist_ok=True)
            _proc = subprocess.Popen(
                [edge, "--headless=new", f"--remote-debugging-port={CDP_PORT}", "--remote-debugging-address=127.0.0.1",
                 f"--user-data-dir={profile}", f"--window-size={width},{height}", "--hide-scrollbars", "--mute-audio",
                 "--no-first-run", "--no-default-browser-check", "--disable-sync", "--disable-features=Translate",
                 "--autoplay-policy=no-user-gesture-required", f"{app_url}/game.html"],
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            for _ in range(60):
                if _targets():
                    break
                time.sleep(0.1)
        pages = [t for t in (_targets() or []) if t.get("type") == "page"]
        if not pages:
            return {"ok": False, "error": "The in-game hub didn't start."}
        attached_at = time.time()
        return {"ok": True, "ws": pages[0]["webSocketDebuggerUrl"], "url": pages[0].get("url", "")}


def stop():
    global _proc, attached_at
    attached_at = 0.0
    if _proc is not None and _proc.poll() is None:
        _proc.kill()
    _proc = None
    try:      # also one left by an earlier run of the app
        import psutil
        for p in psutil.process_iter(["name", "cmdline"]):
            if (p.info["name"] or "").lower() == "msedge.exe" and \
                    f"--remote-debugging-port={CDP_PORT}" in " ".join(p.info["cmdline"] or []):
                p.kill()
    except Exception:
        pass


def evaluate(expr: str) -> bool:
    """Run a line of script in the in-game page (e.g. "rlph('show')"). False if there's no in-game page."""
    pages = [t for t in (_targets() or []) if t.get("type") == "page"]
    if not pages:
        return False
    url = pages[0]["webSocketDebuggerUrl"]          # ws://127.0.0.1:port/devtools/page/<id>
    hostport, path = url[len("ws://"):].split("/", 1)
    try:
        s = socket.create_connection(("127.0.0.1", int(hostport.rsplit(":", 1)[1])), timeout=3)
    except OSError:
        return False
    try:
        key = base64.b64encode(os.urandom(16)).decode()
        s.sendall((f"GET /{path} HTTP/1.1\r\nHost: {hostport}\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n"
                   f"Sec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\n\r\n").encode())
        head = b""
        while b"\r\n\r\n" not in head:
            c = s.recv(1)
            if not c:
                return False
            head += c
        if b" 101 " not in head.split(b"\r\n", 1)[0]:
            return False
        data = json.dumps({"id": 1, "method": "Runtime.evaluate", "params": {"expression": expr}}).encode()
        n = len(data)
        hdr = bytes([0x81, 0x80 | n]) if n < 126 else bytes([0x81, 0x80 | 126]) + struct.pack(">H", n)
        mask = os.urandom(4)
        s.sendall(hdr + mask + bytes(b ^ mask[i % 4] for i, b in enumerate(data)))
        s.recv(4096)                                   # wait for the answer (content doesn't matter)
        return True
    except OSError:
        return False
    finally:
        s.close()


def show(page: str | None = None) -> bool:
    """Bring the in-game hub up (optionally on a page, e.g. "/career.html")."""
    if not active():
        return False
    nav = f"if(location.pathname!=={json.dumps(page)})location.href={json.dumps(page)};" if page else ""
    return evaluate(f"{nav}window.rlph&&rlph('show')")
