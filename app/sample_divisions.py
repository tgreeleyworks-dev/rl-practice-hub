"""Build GC I / GC II / GC III / SSL benchmark bands from ballchasing.com replays.

    python sample_divisions.py [--target 250]

ballchasing's public population stats lump GC I-III and SSL into one "Grand Champion" bucket. Its replay API
can filter by exact rank, and every replay lists each player's rank and stats, so this samples recent ranked
replays per playlist and division, keeps only players at exactly that division (each player counted at most
3 times), and writes 25th/50th/75th percentiles into benchmarks.json next to the population data.

Needs your ballchasing API key (Settings in the app; free from ballchasing.com/upload). Respects the free
tier limits (2 calls/s, 500 list calls/h, 1000 replay calls/h) and resumes where it stopped.
"""
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

APP = Path(__file__).resolve().parent
RUN = Path(os.environ["LOCALAPPDATA"]) / "RLBot5" / "lan-run"
STATE = RUN / "division-sample.json"      # raw samples + progress (resumable)
BENCH = APP / "benchmarks.json"
API = "https://ballchasing.com/api"

PLAYLISTS = {"1v1": "ranked-duels", "2v2": "ranked-doubles", "3v3": "ranked-standard"}
# ballchasing's population stats are mostly from the 2020-21 seasons, so every rank is rebuilt from the past
# year of replays. Order = build order: your end of the ladder first, then down.
_TIERS = ["Bronze", "Silver", "Gold", "Platinum", "Diamond", "Champion"]
DIVS = {"grand-champion-1": ("19.1", "Grand Champion I"), "grand-champion-2": ("19.2", "Grand Champion II"),
        "grand-champion-3": ("19.3", "Grand Champion III"), "supersonic-legend": ("19.9", "Supersonic Legend")}
for _t in range(len(_TIERS) - 1, -1, -1):
    for _d in (3, 2, 1):
        DIVS[f"{_TIERS[_t].lower()}-{_d}"] = (str(_t * 3 + _d), f"{_TIERS[_t]} {'I' * _d}")
TOP = {"grand-champion-1", "grand-champion-2", "grand-champion-3", "supersonic-legend",
       "champion-3", "champion-2", "champion-1"}
MAX_PER_PLAYER = 3
LIMITS = {"list": (0.55, 480), "get": (0.55, 950)}     # seconds between calls, calls per hour (under the free tier)


def key() -> str:
    try:
        return json.loads((RUN / "hub-settings.json").read_text(encoding="utf-8")).get("ballchasing_key", "").strip()
    except (OSError, ValueError):
        return ""


class Client:
    def __init__(self, token):
        self.token = token
        self.last = {"list": 0.0, "get": 0.0}
        self.hour = {"list": [], "get": []}

    def call(self, kind, url):
        gap, per_hour = LIMITS[kind]
        while True:
            now = time.time()
            self.hour[kind] = [t for t in self.hour[kind] if now - t < 3600]
            if len(self.hour[kind]) >= per_hour:            # stay under the hourly cap
                wait = 3600 - (now - self.hour[kind][0]) + 1
                status(f"Waiting {int(wait // 60)} min for ballchasing's hourly limit")
                time.sleep(wait)
                continue
            if now - self.last[kind] < gap:
                time.sleep(gap - (now - self.last[kind]))
            self.last[kind] = time.time()
            self.hour[kind].append(self.last[kind])
            req = urllib.request.Request(url, headers={"Authorization": self.token, "User-Agent": "rl-practice-hub"})
            try:
                with urllib.request.urlopen(req, timeout=30) as r:
                    return json.loads(r.read())
            except urllib.error.HTTPError as e:
                if e.code == 429:
                    time.sleep(max(1, int(e.headers.get("Retry-After") or 2)))
                    continue
                if e.code in (401, 403):
                    raise SystemExit("ballchasing rejected the API key. Check it in Settings.")
                if e.code == 404:
                    return None
                time.sleep(5)
            except (urllib.error.URLError, TimeoutError):
                time.sleep(5)


def load_state():
    try:
        return json.loads(STATE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"seen_replays": [], "cells": {}, "status": "", "started": time.time()}


ST = load_state()


def save():
    STATE.parent.mkdir(parents=True, exist_ok=True)
    tmp = STATE.with_suffix(".tmp")
    tmp.write_text(json.dumps(ST), encoding="utf-8")
    tmp.replace(STATE)


def status(msg, done=False):
    ST["status"] = msg
    ST["updated"] = time.time()
    ST["done"] = done
    save()


def player_values(p):
    s = p.get("stats") or {}
    b, m, pos = s.get("boost", {}), s.get("movement", {}), s.get("positioning", {})
    v = {"avg_boost": b.get("avg_amount"), "zero_boost_pct": b.get("percent_zero_boost"),
         "supersonic_pct": m.get("percent_supersonic_speed"), "avg_speed": m.get("avg_speed"),
         "behind_ball_pct": pos.get("percent_behind_ball"),
         "air_pct": (100 - m["percent_ground"]) if m.get("percent_ground") is not None else None}
    return {k: round(x, 2) for k, x in v.items() if x is not None}


def pct(vals, q):
    vals = sorted(vals)
    if not vals:
        return None
    i = (len(vals) - 1) * q
    lo, hi = int(i), min(int(i) + 1, len(vals) - 1)
    return vals[lo] + (vals[hi] - vals[lo]) * (i - lo)


def write_bench():
    bench = json.loads(BENCH.read_text(encoding="utf-8"))
    bench.setdefault("samples", {})
    bench.setdefault("recent", {})
    for pl in PLAYLISTS:
        # GC (all) = the three GC divisions together, once they're sampled
        gc = [r for rid in ("grand-champion-1", "grand-champion-2", "grand-champion-3")
              for r in ST["cells"].get(f"{pl}|{rid}", {}).get("rows", [])]
        all_gc = all(len(ST["cells"].get(f"{pl}|{rid}", {}).get("rows", [])) >= 40
                     for rid in ("grand-champion-1", "grand-champion-2", "grand-champion-3"))
        if all_gc:
            ST["cells"].setdefault(f"{pl}|grand-champion", {})["rows"] = gc
    for pl in PLAYLISTS:
        for rid, (rk, label) in list(DIVS.items()) + [("grand-champion", ("19", "Grand Champion (all)"))]:
            cell = ST["cells"].get(f"{pl}|{rid}", {})
            rows = cell.get("rows", [])
            if len(rows) < 40:          # too few players to trust
                continue
            out = {}
            for k in ("avg_boost", "zero_boost_pct", "supersonic_pct", "avg_speed", "behind_ball_pct", "air_pct"):
                vals = [r[k] for r in rows if k in r]
                if len(vals) >= 40:
                    q = [pct(vals, x) for x in (0.25, 0.5, 0.75)]
                    out[k] = [round(x) if k == "avg_speed" else round(x, 1) for x in q]
            bench["data"].setdefault(pl, {})[rk] = out
            bench["ranks"][rk] = label
            bench["samples"].setdefault(pl, {})[rk] = len(rows)
            bench["recent"].setdefault(pl, {})[rk] = True
    bench["recent_source"] = (f"ranked replays from the past year on ballchasing.com, sampled through its API "
                              f"(players at exactly that rank, max {MAX_PER_PLAYER} games each), built "
                              f"{datetime.now().strftime('%Y-%m-%d')}")
    BENCH.write_text(json.dumps(bench), encoding="utf-8")


def main():
    target = int(sys.argv[sys.argv.index("--target") + 1]) if "--target" in sys.argv else 250
    token = key()
    if not token:
        status("No ballchasing API key in Settings", done=True)
        raise SystemExit("Add your ballchasing API key in Settings first.")
    c = Client(token)
    seen = set(ST["seen_replays"])
    since = (datetime.now(timezone.utc) - timedelta(days=365)).strftime("%Y-%m-%dT%H:%M:%SZ")
    cells = [(pl, rid) for rid in DIVS for pl in PLAYLISTS]
    for pl, rid in cells:
        ck = f"{pl}|{rid}"
        cell = ST["cells"].setdefault(ck, {"rows": [], "per_player": {}, "next": None, "exhausted": False})
        want = target if rid in TOP else max(100, int(target * 0.6))     # top ranks get the most players
        while len(cell["rows"]) < want and not cell["exhausted"]:
            status(f"{DIVS[rid][1]} {pl}: {len(cell['rows'])}/{want} players")
            if cell.get("queue"):
                rid_ = cell["queue"].pop(0)
            else:
                if cell.get("pages") and not cell["next"]:     # read every page already
                    cell["exhausted"] = True
                    continue
                if cell["next"]:
                    url = cell["next"]
                else:
                    q = {"playlist": PLAYLISTS[pl], "min-rank": rid, "max-rank": rid, "count": 200,
                         "replay-date-after": since, "sort-by": "replay-date", "sort-dir": "desc"}
                    url = API + "/replays?" + urllib.parse.urlencode(q)
                page = c.call("list", url) or {}
                ids = [r["id"] for r in page.get("list", []) if r.get("id") not in seen]
                cell["queue"] = ids
                cell["next"] = page.get("next")
                cell["pages"] = cell.get("pages", 0) + 1
                if not ids and not cell["next"]:
                    cell["exhausted"] = True
                save()
                continue
            seen.add(rid_)
            ST["seen_replays"].append(rid_)
            rep = c.call("get", f"{API}/replays/{rid_}")
            if not rep:
                continue
            for side in ("blue", "orange"):
                for p in rep.get(side, {}).get("players", []):
                    if (p.get("rank") or {}).get("id") != rid:
                        continue
                    pid = json.dumps(p.get("id", {}), sort_keys=True)
                    if cell["per_player"].get(pid, 0) >= MAX_PER_PLAYER:
                        continue
                    v = player_values(p)
                    if len(v) >= 5:
                        cell["rows"].append(v)
                        cell["per_player"][pid] = cell["per_player"].get(pid, 0) + 1
            if len(ST["seen_replays"]) % 10 == 0:
                save()
        write_bench()     # publish each finished division right away
    write_bench()
    n = {k: len(v["rows"]) for k, v in ST["cells"].items()}
    status("Done: " + ", ".join(f"{k.replace('|', ' ')} {v}" for k, v in n.items()), done=True)


if __name__ == "__main__":
    try:
        main()
    except SystemExit as e:
        if str(e):
            status(str(e), done=True)
        raise
    except Exception as e:      # noqa: BLE001
        status(f"Stopped: {e!r}", done=True)
        raise
