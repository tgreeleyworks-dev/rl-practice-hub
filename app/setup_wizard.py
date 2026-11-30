"""First-run setup + self-update for RL Practice Hub.

Everything the app needs besides itself:
  required  Rocket League (Steam or Epic), RLBot (server + human-style botpack, downloaded here),
            BakkesMod, Rocket Plugin
  optional  Radmin VPN (play with friends online), Claude Code (AI summaries), classic v4 bots

Downloads come straight from the projects' GitHub releases (RLBot is MIT licensed).
"""
import json
import os
import shutil
import subprocess
import sys
import tarfile
import tempfile
import threading
import time
import urllib.request
from pathlib import Path

APP = Path(__file__).resolve().parent
ROOT = APP.parent                      # install folder (has tools\, classic\)
LOCAL = Path(os.environ["LOCALAPPDATA"])
RLBOT5 = LOCAL / "RLBot5"
BIN = RLBOT5 / "bin"
BOTS = RLBOT5 / "bots"
SERVER_EXE = BIN / "RLBotServer.exe"
DOWNLOADS = RLBOT5 / "downloads"
GUIX = LOCAL / "RLBotGUIX"
GUI_PY = GUIX / "Python311" / "python.exe"
CLASSIC_PACK = GUIX / "RLBotPackDeletable"
RADMIN = Path(os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")) / "Radmin VPN" / "RvRvpnGui.exe"
BAKKES = Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "BakkesMod" / "BakkesMod.exe"
ROCKET_PLUGIN = Path(os.environ["APPDATA"]) / "bakkesmod" / "bakkesmod" / "plugins" / "RocketPlugin.dll"
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
NEW_CONSOLE = getattr(subprocess, "CREATE_NEW_CONSOLE", 0)

CORE_API = "https://api.github.com/repos/RLBot/core/releases/latest"
BOTPACK_API = "https://api.github.com/repos/RLBot/botpack/releases/latest"
TORCH_API = "https://api.github.com/repos/VirxEC/pytorch-archive/releases/latest"
BOTPACK_ASSET = "botpack_x86_64-windows.tar.xz"     # both releases name their Windows asset this way

LINKS = {
    "bakkesmod": "https://bakkesmod.com/download.php",
    "radmin": "https://www.radmin-vpn.com/",
    "rlbotgui": "https://rlbot.org/",
    "claude": "https://claude.com/claude-code",
}


def _ssl():
    # Python's bundled certificates fail on some PCs; use Windows' certificate store instead.
    try:
        import truststore
        truststore.inject_into_ssl()
    except Exception:  # noqa: BLE001
        pass


_ssl()


def version() -> str:
    try:
        return (APP / "VERSION").read_text(encoding="utf-8").strip()
    except OSError:
        return "dev"


def release_repo() -> str:
    try:
        return json.loads((APP / "release.json").read_text(encoding="utf-8")).get("repo", "")
    except (OSError, ValueError):
        return ""


def _get_json(url):
    req = urllib.request.Request(url, headers={"User-Agent": "rl-practice-hub", "Accept": "application/vnd.github+json"})
    with urllib.request.urlopen(req, timeout=20) as r:
        return json.loads(r.read())


def _marker(name) -> Path:
    return RLBOT5 / f".{name}-version"


def _read_marker(name) -> str:
    try:
        return _marker(name).read_text(encoding="utf-8").strip()
    except OSError:
        return ""


# --------------------------------------------------------------------------- background jobs
JOBS: dict[str, dict] = {}       # name -> {"state": running|done|error, "msg", "pct"}


def _job(name, fn):
    if JOBS.get(name, {}).get("state") == "running":
        return {"ok": True, "message": "Already running."}
    JOBS[name] = {"state": "running", "msg": "Starting…", "pct": None}

    def run():
        try:
            msg = fn(lambda m, p=None: JOBS[name].update(msg=m, pct=p))
            JOBS[name] = {"state": "done", "msg": msg or "Done.", "pct": 100}
        except Exception as e:  # noqa: BLE001
            JOBS[name] = {"state": "error", "msg": f"{e}", "pct": None}

    threading.Thread(target=run, daemon=True).start()
    return {"ok": True}


def _download(url, dest: Path, progress, label):
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix(dest.suffix + ".part")
    req = urllib.request.Request(url, headers={"User-Agent": "rl-practice-hub"})
    with urllib.request.urlopen(req, timeout=60) as r, open(tmp, "wb") as f:
        total = int(r.headers.get("Content-Length") or 0)
        got, last = 0, 0
        while True:
            chunk = r.read(1 << 20)
            if not chunk:
                break
            f.write(chunk)
            got += len(chunk)
            if time.time() - last > 0.5:
                last = time.time()
                pct = round(got * 100 / total) if total else None
                progress(f"{label}: {got >> 20} / {total >> 20} MB" if total else f"{label}: {got >> 20} MB", pct)
    if total and got != total:
        raise RuntimeError(f"{label} download was cut off. Try again.")
    tmp.replace(dest)


def install_rlbot(progress):
    """RLBotServer.exe + the human-style (v5) botpack."""
    import psutil
    rel = _get_json(CORE_API)
    exe = next(a for a in rel["assets"] if a["name"] == "RLBotServer.exe")
    running = any((p.info["name"] or "").lower() == "rlbotserver.exe" for p in psutil.process_iter(["name"]))
    if not SERVER_EXE.exists() or (_read_marker("server") != rel["tag_name"] and not running):
        if running:
            raise RuntimeError("RLBot is running. Click Remove bots on the Play page, then try again.")
        _download(exe["browser_download_url"], SERVER_EXE, progress, "RLBot server")
        _marker("server").write_text(rel["tag_name"], encoding="utf-8")

    # PyTorch for the Python-based bots (Nexto, Necto, ChadGPT…): the same archive RLBot's own GUI installs
    torch = _get_json(TORCH_API)
    if _read_marker("torch") != torch["tag_name"] or not (BOTS / "torch-archive" / "torch").exists():
        t_asset = next(a for a in torch["assets"] if a["name"] == BOTPACK_ASSET)
        _unpack_release(t_asset, "PyTorch for bots", progress)
        _marker("torch").write_text(torch["tag_name"], encoding="utf-8")

    pack = _get_json(BOTPACK_API)
    asset = next(a for a in pack["assets"] if a["name"] == BOTPACK_ASSET)
    if _read_marker("botpack") == pack["tag_name"] and any(BOTS.rglob("*bot.toml")):
        return f"RLBot is up to date (bots {pack['tag_name']})."
    _unpack_release(asset, "Bots", progress)
    _marker("botpack").write_text(pack["tag_name"], encoding="utf-8")
    return f"RLBot installed (bots {pack['tag_name']})."


def _unpack_release(asset, label, progress):
    """Download a .tar.xz release asset and swap its top-level folders into bots\\."""
    archive = DOWNLOADS / f"{label.split()[0].lower()}-{asset['name']}"
    if not archive.exists() or archive.stat().st_size != asset["size"]:
        _download(asset["browser_download_url"], archive, progress, label)
    progress(f"Unpacking {label.lower()} (a few minutes)…", None)
    staging = BOTS.parent / "bots-new"
    shutil.rmtree(staging, ignore_errors=True)
    staging.mkdir(parents=True)
    with tarfile.open(archive, "r:xz") as t:
        t.extractall(staging, filter="data")
    # swap in the new build folder; keep anything else the user put in bots\
    BOTS.mkdir(parents=True, exist_ok=True)
    for item in staging.iterdir():
        target = BOTS / item.name
        if target.exists():
            shutil.rmtree(target, ignore_errors=True) if target.is_dir() else target.unlink()
        shutil.move(str(item), str(target))
    shutil.rmtree(staging, ignore_errors=True)
    archive.unlink(missing_ok=True)


def install_radmin(progress):
    progress("Installing Radmin VPN (Windows may ask for permission)…", None)
    if shutil.which("winget"):
        r = subprocess.run(["winget", "install", "--id", "Famatech.RadminVPN", "--exact", "--source", "winget",
                            "--accept-package-agreements", "--accept-source-agreements", "--silent"],
                           capture_output=True, text=True, creationflags=NO_WINDOW)
        if RADMIN.exists():
            return "Radmin VPN installed."
    os.startfile(LINKS["radmin"])
    return "Opened the Radmin VPN website: download and install it, then come back."


# --------------------------------------------------------------------------- checks
_cc_cache = {"t": 0.0, "v": None}


def _claude():
    if _cc_cache["v"] is not None and time.time() - _cc_cache["t"] < 20:   # the setup page polls; the CLI is slow
        return _cc_cache["v"]
    try:
        import coach_ai
        v = coach_ai.cli_status()
    except Exception:  # noqa: BLE001
        v = {"installed": False, "logged_in": False}
    _cc_cache.update(t=time.time(), v=v)
    return v


def checks(rl_found) -> dict:
    v5_bots = sum(1 for _ in BOTS.rglob("*bot.toml")) if BOTS.exists() else 0
    has_torch = (BOTS / "torch-archive" / "torch").exists()
    import host
    hp = host.status()
    cc = _claude()
    items = [
        {"id": "rl", "required": True, "ok": bool(rl_found), "title": "Rocket League",
         "detail": f"Found ({rl_found['store']})" if rl_found else "Not found. Install it from Steam or Epic Games."},
        {"id": "rlbot", "required": True, "ok": SERVER_EXE.exists() and v5_bots > 0 and has_torch, "title": "RLBot + bots",
         "detail": (f"{v5_bots} bots installed · {_read_marker('botpack') or 'unknown version'}"
                    + ("" if has_torch else " · PyTorch missing (Nexto, Necto… won't start): click Check for bot updates")
                    if v5_bots
                    else "Not installed yet. Downloads about 920 MB.")},
        {"id": "bakkesmod", "required": True, "ok": BAKKES.exists(), "title": "BakkesMod",
         "detail": "Installed" if BAKKES.exists() else "Needed for Rocket Plugin (hosting and joining LAN matches)."},
        {"id": "rocket_plugin", "required": True, "ok": ROCKET_PLUGIN.exists(), "title": "Rocket Plugin",
         "detail": "Installed" if ROCKET_PLUGIN.exists() else
         "In Rocket League with BakkesMod running: press F2 → Plugins → Plugin Manager → enter 26 → Install."},
        {"id": "host_plugin", "required": True, "ok": hp["installed"], "title": "Practice Hub BakkesMod plugin",
         "detail": "Installed: Start match can host any map" if hp["installed"] else
         ("Lets the app host matches on any map (Rocket Plugin's list is missing many). Installs into BakkesMod."
          if hp["bakkesmod"] else "Install BakkesMod first.")},
        {"id": "radmin", "required": False, "ok": RADMIN.exists(), "title": "Radmin VPN",
         "detail": "Installed" if RADMIN.exists() else "Only needed to play with friends over the internet."},
        {"id": "claude", "required": False, "ok": cc.get("logged_in", False), "title": "Claude summaries",
         "detail": ("Signed in" if cc.get("logged_in") else "Installed, not signed in" if cc.get("installed")
                    else "Optional: written match summaries with your Claude account.")},
        {"id": "classic", "required": False, "ok": GUI_PY.exists() and CLASSIC_PACK.exists(), "title": "Classic bots",
         "detail": ("Installed" if GUI_PY.exists() and CLASSIC_PACK.exists() else
                    "Optional: the older RLBot v4 pack (70+ bots, fixed skill, no coaching reports).")},
    ]
    return {"items": items, "ready": all(i["ok"] for i in items if i["required"]),
            "jobs": JOBS, "version": version(), "update": UPDATE, "repo": release_repo()}


def action(what: str) -> dict:
    if what == "rlbot":
        return _job("rlbot", install_rlbot)
    if what == "host_plugin":
        import host
        r = host.install()
        return {"ok": True, "message": "Plugin installed."} if r["ok"] else r
    if what == "radmin":
        return _job("radmin", install_radmin)
    if what == "bakkesmod":
        os.startfile(LINKS["bakkesmod"])
        return {"ok": True, "message": "Download and install BakkesMod, then come back and click Check again."}
    if what == "rocket_plugin":
        if BAKKES.exists():
            subprocess.Popen([str(BAKKES)], cwd=str(BAKKES.parent))
        return {"ok": True, "message": "Start Rocket League from the Play page, press F2 → Plugins → Plugin Manager, enter 26 and click Install."}
    if what == "claude":
        cc = _claude()
        script = ("$ErrorActionPreference='Continue'; "
                  + ("" if cc.get("installed") else
                     "Write-Host 'Installing Claude Code...' -ForegroundColor Cyan; irm https://claude.ai/install.ps1 | iex; ")
                  + "$c = Join-Path $env:USERPROFILE '.local\\bin\\claude.exe'; "
                    "Write-Host 'Sign in with your Claude account in the browser window that opens.' -ForegroundColor Cyan; "
                    "& $c auth login; Write-Host 'Done. You can close this window and go back to RL Practice Hub.' -ForegroundColor Green")
        subprocess.Popen(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-NoExit", "-Command", script],
                         creationflags=NEW_CONSOLE)
        return {"ok": True, "message": "Follow the steps in the window that opened."}
    if what == "classic":
        if not GUI_PY.exists() or not CLASSIC_PACK.exists():
            os.startfile(LINKS["rlbotgui"])
            return {"ok": True, "message": "Install RLBotGUI (the classic RLBot app), open it once and download its botpack. Then click Set up again."}
        subprocess.Popen(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-NoExit", "-File",
                          str(ROOT / "classic" / "install-classic.ps1")], creationflags=NEW_CONSOLE)
        return {"ok": True, "message": "Setting up the classic bots in the window that opened. Reload bots when it's done."}
    if what == "update_check":
        check_update()
        return {"ok": True, "update": UPDATE}
    if what == "update_install":
        return install_update()
    return {"ok": False, "error": "unknown setup step"}


# --------------------------------------------------------------------------- self-update (GitHub releases)
UPDATE: dict = {"checked": None, "available": None, "error": None}


def _vt(v: str):
    out = []
    for part in v.lstrip("vV").split("."):
        num = "".join(ch for ch in part if ch.isdigit())
        out.append(int(num) if num else 0)
    return tuple(out)


def check_update():
    repo = release_repo()
    UPDATE.update(checked=time.time(), error=None)
    if not repo:
        return
    try:
        rel = _get_json(f"https://api.github.com/repos/{repo}/releases/latest")
        asset = next((a for a in rel.get("assets", []) if a["name"].lower().endswith(".exe")), None)
        if asset and _vt(rel["tag_name"]) > _vt(version()):
            UPDATE["available"] = {"version": rel["tag_name"].lstrip("v"), "url": asset["browser_download_url"],
                                   "size": asset["size"], "notes": (rel.get("body") or "")[:2000]}
        else:
            UPDATE["available"] = None
    except Exception as e:  # noqa: BLE001
        UPDATE["error"] = str(e)


def install_update() -> dict:
    up = UPDATE.get("available")
    if not up:
        return {"ok": False, "error": "No update available."}

    def run(progress):
        dest = Path(tempfile.gettempdir()) / f"RL-Practice-Hub-Setup-{up['version']}.exe"
        _download(up["url"], dest, progress, "Update")
        progress("Installing the update. The app will reopen…", 100)
        log = RLBOT5 / "lan-run" / "logs" / "update-install.log"
        # FORCECLOSEAPPLICATIONS: anything of ours still holding files (a bot helper) is closed instead of
        # making the installer wait; the log shows what happened if an update ever doesn't finish
        subprocess.Popen([str(dest), "/SILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/FORCECLOSEAPPLICATIONS",
                          f"/LOG={log}"])
        time.sleep(1)
        os._exit(0)      # free the app files for the installer; it starts the app again when done

    return _job("update", run)


def start_update_checker():
    def loop():
        time.sleep(5)
        while True:
            check_update()
            time.sleep(6 * 3600)
    threading.Thread(target=loop, daemon=True).start()
