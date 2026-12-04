"""The full-screen career hub window and switching between it and Rocket League.

The hub is an Edge app window (its own profile, so it is its own window) opened full screen on the monitor
Rocket League is on. Play closes it and brings the game to the front; when the game ends the hub opens again.
"""
from __future__ import annotations

import ctypes
import subprocess
import time
from ctypes import wintypes
from pathlib import Path

TITLE = "RL Practice Hub Career"      # the hub page's <title>; how we find its window
user32 = ctypes.WinDLL("user32", use_last_error=True)
WNDENUMPROC = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
WM_CLOSE = 0x0010
SW_RESTORE = 9
VK_MENU = 0x12
KEYEVENTF_KEYUP = 0x2
MONITOR_DEFAULTTONEAREST = 2


class MONITORINFO(ctypes.Structure):
    _fields_ = [("cbSize", wintypes.DWORD), ("rcMonitor", wintypes.RECT), ("rcWork", wintypes.RECT),
                ("dwFlags", wintypes.DWORD)]


def _windows():
    out = []

    def cb(hwnd, _):
        if user32.IsWindowVisible(hwnd):
            n = user32.GetWindowTextLengthW(hwnd)
            buf = ctypes.create_unicode_buffer(n + 1)
            user32.GetWindowTextW(hwnd, buf, n + 1)
            pid = wintypes.DWORD()
            user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
            out.append((hwnd, buf.value, pid.value))
        return True
    user32.EnumWindows(WNDENUMPROC(cb), 0)
    return out


def hub_windows() -> list[int]:
    return [h for h, t, _ in _windows() if t == TITLE or t.startswith(TITLE + " ")]


def rl_window() -> int | None:
    import psutil
    pids = {p.pid for p in psutil.process_iter(["name"]) if (p.info["name"] or "").lower() == "rocketleague.exe"}
    if not pids:
        return None
    wins = [(h, t) for h, t, pid in _windows() if pid in pids and t]
    return wins[0][0] if wins else None


def _monitor_of(hwnd: int | None):
    """(x, y, w, h) of the monitor the window is on (the primary monitor without a window)."""
    if hwnd:
        mon = user32.MonitorFromWindow(hwnd, MONITOR_DEFAULTTONEAREST)
    else:
        mon = user32.MonitorFromPoint(wintypes.POINT(0, 0), 1)
    mi = MONITORINFO()
    mi.cbSize = ctypes.sizeof(MONITORINFO)
    if not user32.GetMonitorInfoW(mon, ctypes.byref(mi)):
        return 0, 0, 1920, 1080
    r = mi.rcMonitor
    return r.left, r.top, r.right - r.left, r.bottom - r.top


def focus(hwnd: int) -> bool:
    """Brings a window to the front. Windows only lets the foreground app do that, so tap Alt first (the
    usual way around the foreground lock)."""
    if not hwnd:
        return False
    if user32.IsIconic(hwnd):
        user32.ShowWindow(hwnd, SW_RESTORE)
    user32.keybd_event(VK_MENU, 0, 0, 0)
    user32.keybd_event(VK_MENU, 0, KEYEVENTF_KEYUP, 0)
    return bool(user32.SetForegroundWindow(hwnd))


def edge_path() -> str | None:
    import os
    for base in (os.environ.get("ProgramFiles(x86)"), os.environ.get("ProgramFiles")):
        if base:
            p = Path(base) / "Microsoft" / "Edge" / "Application" / "msedge.exe"
            if p.exists():
                return str(p)
    return None


def show(url: str, profile: Path) -> bool:
    """Opens the hub full screen over the game (or brings it forward if it's already open)."""
    wins = hub_windows()
    if wins:
        return focus(wins[0])
    edge = edge_path()
    if not edge:
        import webbrowser
        webbrowser.open(url)
        return True
    x, y, w, h = _monitor_of(rl_window())
    subprocess.Popen([edge, f"--app={url}", f"--user-data-dir={profile}", f"--window-position={x},{y}",
                      f"--window-size={w},{h}", "--start-fullscreen",
                      # guest: no Windows-account sign-in / "now syncing" bubble over the hub
                      "--guest", "--disable-sync", "--no-first-run", "--no-default-browser-check",
                      "--disable-features=Translate", "--autoplay-policy=no-user-gesture-required"])
    for _ in range(40):           # bring it in front of the game once it exists
        time.sleep(0.15)
        wins = hub_windows()
        if wins:
            focus(wins[0])
            return True
    return False


def hide(to_game: bool = True):
    """Closes the hub window and (by default) puts the game back in front."""
    for h in hub_windows():
        user32.PostMessageW(h, WM_CLOSE, 0, 0)
    if to_game:
        time.sleep(0.2)
        focus(rl_window())


def is_open() -> bool:
    return bool(hub_windows())
