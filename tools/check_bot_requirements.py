"""Check every bot in the old RLBot GUI's botpack for missing/mismatched Python packages.

Run with the GUI's own Python:
    "%LOCALAPPDATA%\\RLBotGUIX\\Python311\\python.exe" -I check_bot_requirements.py [--json]

Mirrors what RLBotGUI does: each bot .cfg's [Locations] requirements_file is read and every
line is checked against what's installed. Lines are only parsed as text; nothing is executed.
"""
import configparser
import json
import os
import sys
from pathlib import Path
from importlib import metadata

from packaging.requirements import Requirement, InvalidRequirement
from packaging.utils import canonicalize_name

PACK = Path(os.environ["LOCALAPPDATA"]) / "RLBotGUIX" / "RLBotPackDeletable"


def installed_versions():
    out = {}
    for d in metadata.distributions():
        name = d.metadata["Name"]
        if name:
            out[canonicalize_name(name)] = d.version
    return out


def bot_cfgs():
    for cfg in PACK.rglob("*.cfg"):
        parser = configparser.RawConfigParser(strict=False)
        try:
            parser.read(cfg, encoding="utf-8")
        except Exception:
            continue
        if not parser.has_option("Locations", "python_file"):
            continue
        name = parser.get("Locations", "name", fallback=cfg.stem)
        req = parser.get("Locations", "requirements_file", fallback="").strip()
        own_env = parser.get("Locations", "use_virtual_environment", fallback="").strip().lower() == "true"
        yield name, cfg, (cfg.parent / req).resolve() if req else None, own_env


def parse_requirements(path):
    reqs = []
    for raw in path.read_text(encoding="utf-8", errors="replace").splitlines():
        line = raw.split("#", 1)[0].strip()
        if not line or line.startswith("-"):
            continue
        try:
            reqs.append(Requirement(line))
        except InvalidRequirement:
            reqs.append(line)  # unparsable, report as-is
    return reqs


def main():
    have = installed_versions()
    report = []
    for name, cfg, req_path, own_env in sorted(bot_cfgs(), key=lambda x: x[0].lower()):
        problems = []
        if own_env:
            # RLBotGUI skips the shared check for these and uses <bot folder>/venv instead.
            if not (cfg.parent / "venv" / "Scripts" / "python.exe").exists():
                problems.append({"req": "own venv", "installed": None, "issue": "missing"})
        elif req_path and req_path.exists():
            for r in parse_requirements(req_path):
                if isinstance(r, str):
                    problems.append({"req": r, "installed": None, "issue": "unparsable"})
                    continue
                if r.marker and not r.marker.evaluate():
                    continue
                v = have.get(canonicalize_name(r.name))
                if v is None:
                    problems.append({"req": str(r), "installed": None, "issue": "missing"})
                elif r.specifier and not r.specifier.contains(v, prereleases=True):
                    problems.append({"req": str(r), "installed": v, "issue": "version"})
        report.append({"bot": name, "cfg": str(cfg.relative_to(PACK)),
                       "requirements": str(req_path.relative_to(PACK)) if req_path and req_path.exists() else None,
                       "problems": problems})

    if "--json" in sys.argv:
        print(json.dumps(report, indent=1))
        return
    bad = [b for b in report if b["problems"]]
    print(f"{len(report)} bots checked, {len(bad)} with package problems\n")
    for b in bad:
        print(f"- {b['bot']}  ({b['requirements']})")
        for p in b["problems"]:
            print(f"    {p['issue']:8} {p['req']}" + (f"   (have {p['installed']})" if p["installed"] else ""))


if __name__ == "__main__":
    main()
