"""Print every available bot as JSON for the launcher: the new v5 botpack plus the classic (v4) botpack.

Run with RLBotGUI's Python when the classic set is installed (it has `packaging`), else any Python 3.11+:
    python -I bot_catalog.py
Output: [{"name", "set": "v5"|"classic", "path", "tags", "team": bool, "ready": bool, "problem": str}]
"""
import json
import os
import sys
import tomllib
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
try:    # the classic set is optional: needs RLBotGUI's Python (has packaging) and its botpack
    import check_bot_requirements as classic  # noqa: E402
except Exception:   # noqa: BLE001
    classic = None

V5_PACK = Path(os.environ["LOCALAPPDATA"]) / "RLBot5" / "bots"


def v5_bots():
    for f in sorted(V5_PACK.rglob("*.toml")):
        if not (f.name == "bot.toml" or f.name.endswith(".bot.toml")):
            continue
        try:
            data = tomllib.loads(f.read_text(encoding="utf-8"))
        except Exception:
            continue
        s, d = data.get("settings", {}), data.get("details", {})
        if not s.get("agent_id"):
            continue
        tags = [str(t) for t in d.get("tags", [])]
        yield {"name": s.get("name", f.parent.name), "set": "v5", "path": str(f),
               "tags": ", ".join(tags), "team": any(t in tags for t in ("teamplay", "2v2", "3v3")),
               "ready": True, "problem": ""}


def classic_bots():
    if classic is None or not classic.PACK.exists():
        return
    have = classic.installed_versions()
    for name, cfg, req_path, own_env in classic.bot_cfgs():
        problem = ""
        if own_env:
            if not (cfg.parent / "venv" / "Scripts" / "python.exe").exists():
                problem = "needs install.ps1 (own environment)"
        elif req_path and req_path.exists():
            for r in classic.parse_requirements(req_path):
                if isinstance(r, str) or (r.marker and not r.marker.evaluate()):
                    continue
                v = have.get(classic.canonicalize_name(r.name))
                if v is None or (r.specifier and not r.specifier.contains(v, prereleases=True)):
                    problem = f"needs {r}"
                    break
        tags = ""
        try:
            import configparser
            p = configparser.RawConfigParser(strict=False)
            p.read(cfg, encoding="utf-8")
            tags = p.get("Details", "tags", fallback="")
        except Exception:
            pass
        yield {"name": name, "set": "classic", "path": str(cfg), "tags": tags,
               "team": "teamplay" in tags, "ready": not problem, "problem": problem}


if __name__ == "__main__":
    bots = list(v5_bots()) + sorted(classic_bots(), key=lambda b: b["name"].lower())
    print(json.dumps(bots))
