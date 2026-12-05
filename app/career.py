"""Career mode: a season in the real RLCS scene.

The world (teams, rosters, player strength, event names, map pools) comes from scene.json, which a GitHub
Action rebuilds daily from Liquipedia (tools/scene/build_scene.py). The app downloads it; a copy ships with the
installer for the first run.

A season for your region: Open 1-3 -> Major 1 -> Open 4-6 -> Major 2 -> World Championship.
  Open:  16 teams. Swiss (Bo5; 3 wins advance, 3 losses out) -> 8-team single-elimination playoffs (Bo7).
         Teams outside the region's top 14 (you, at first) go through an 8-team qualifier (Bo5); the two
         finalists take the last two spots.
  Major/Worlds: 16 teams from every region by season points (EU 5, NA 4, SAM 2, MENA 2, OCE/APAC/SSA 1),
         same format. Not qualified: the event is simulated and you read the results.
Your series are played in your game: each game hosts the event's next map and adds your two teammates and the
three opponents as bots named after the real players, playing at their strength and in their style. Every
other series is simulated from player ratings. Results move ratings; good results bring offers from real teams.

Saves: %LOCALAPPDATA%\\RLBot5\\lan-run\\career\\saves\\<id>.json, one per career (active.txt names the one being played).
"""
from __future__ import annotations

import hashlib
import json
import math
import os
import random
import re
import threading
import time
import urllib.request
from datetime import datetime
from pathlib import Path

import career_school as school
import maps
import ranks

APP = Path(__file__).resolve().parent
RUN = Path(os.environ["LOCALAPPDATA"]) / "RLBot5" / "lan-run"
DIR = RUN / "career"
SAVE = DIR / "save.json"          # before 0.12: the one career (moved into SAVES on first load)
SAVES = DIR / "saves"              # one file per career: <id>.json
ACTIVE = DIR / "active.txt"        # the id of the career being played
INDEX = DIR / "careers.json"       # a summary of each career (the Careers screen reads only this)
SCENE_CACHE = DIR / "scene.json"
SCENE_BUNDLED = APP.parent / "scene" / "scene.json"

REGION_NAMES = {"EU": "Europe", "NA": "North America", "OCE": "Oceania", "SAM": "South America",
                "MENA": "Middle East & North Africa", "APAC": "Asia-Pacific", "SSA": "Sub-Saharan Africa"}
SLOTS = {"EU": 5, "NA": 4, "SAM": 2, "MENA": 2, "OCE": 1, "APAC": 1, "SSA": 1}   # Major / Worlds spots
TEAMS_PER_REGION = 24
# where a career starts: your rating (as a bot rank) and the tier's name
STARTS = {"hs": {"rank": 9, "name": "High School"}, "college": {"rank": 13, "name": "College"},
          "bubble": {"rank": 17, "name": "The Bubble"}}
TIER_NAMES = {"hs": "High School", "college": "College", "bubble": "The Bubble", "pro": "Pro"}
OFFER_DAYS = 14           # offers last two events
OPEN_POINTS = {1: 15, 2: 12, 3: 10, 5: 7, 9: 4, 12: 2, 15: 0}
MAJOR_POINTS = {1: 30, 2: 24, 3: 20, 5: 14, 9: 8, 12: 4, 15: 2}
# competitive pool when the scene has no map list for an event
DEFAULT_POOL = ["DFHStadium", "Mannfield", "ChampionsField", "UrbanCentral", "BeckwithPark", "UtopiaColiseum",
                "Wasteland", "NeoTokyo", "AquaDome", "ForbiddenTemple", "SaltyShores", "Farmstead"]
# bots that can stand in for pros, and the style each fits best (only installed ones are used)
PRO_BOTS = {
    "Ripple v1.1": "balanced",     # trained on SSL/RLCS replays: the most human
    "Nexto": "aggressive",
    "Kilobyte": "positional",
}
# Not Necto or Seer: at full strength they play around Champ to GC, so as a GC or better player they were
# far slower than the Nexto and Ripple bots at the same rank (a GC2 Necto drove at ~1100 uu/s vs ~1520).
_lock = threading.RLock()


# ---------------------------------------------------------------------------------------------- scene data

def _repo() -> str:
    try:
        return json.loads((APP / "release.json").read_text(encoding="utf-8"))["repo"]
    except Exception:
        return "tgreeleyworks-dev/rl-practice-hub"


def scene() -> dict:
    for p in (SCENE_CACHE, SCENE_BUNDLED):
        try:
            return json.loads(p.read_text(encoding="utf-8"))
        except Exception:
            continue
    raise RuntimeError("The pro scene data is missing. Check your internet connection and try again.")


def refresh_scene(max_age_h: float = 12) -> bool:
    """Downloads the latest scene.json from the app's GitHub repo (the daily Action keeps it current)."""
    try:
        if SCENE_CACHE.exists() and time.time() - SCENE_CACHE.stat().st_mtime < max_age_h * 3600:
            return False
        url = f"https://raw.githubusercontent.com/{_repo()}/main/scene/scene.json"
        req = urllib.request.Request(url, headers={"User-Agent": "RLPracticeHub"})
        with urllib.request.urlopen(req, timeout=30) as r:
            data = json.loads(r.read())
        if not data.get("teams"):
            return False
        DIR.mkdir(parents=True, exist_ok=True)
        tmp = SCENE_CACHE.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, SCENE_CACHE)
        return True
    except Exception:
        return False


_map_keys = None


def map_key(liquipedia_name: str) -> str | None:
    """'Mannfield (Night)' -> 'Mannfield_Night' (a map the app can host), or None."""
    global _map_keys
    if _map_keys is None:
        _map_keys = {}
        for k in maps.UPK:
            _map_keys[re.sub(r"[^a-z0-9]", "", maps.label(k).lower())] = k
    n = re.sub(r"[^a-z0-9]", "", (liquipedia_name or "").lower().replace("stadium", "stadium"))
    return _map_keys.get(n) or _map_keys.get(n.replace("dfh", "dfhstadium")) if n else None


# ---------------------------------------------------------------------------------------------- ratings

def _h(s: str) -> float:
    """Stable 0..1 hash of a string (so a player's quirks don't change between runs)."""
    return int(hashlib.md5(s.encode("utf-8")).hexdigest()[:8], 16) / 0xFFFFFFFF


def rank_for(rating: float) -> int:
    """Player rating (Elo, pros ~1600-2150) -> bot rank index. Top pros play at full strength."""
    return int(max(1, min(ranks.MAX, round(ranks.MAX - (1950 - rating) / 120))))


def rating_for_rank(rank: int) -> float:
    return 1950 - (ranks.MAX - int(rank)) * 120


# How hard the bots play. Realistic puts each tier where it really is: high school C3-GC2, college GC2-GC3,
# the bubble low to mid SSL, pros at full strength. The easier modes keep the same ladder (each tier a step
# above the one before), one rank group lower each time.
DIFFICULTIES = {"realistic": ("Realistic", 0), "hard": ("Hard", 3), "normal": ("Normal", 6), "easy": ("Easy", 9)}
DIFFICULTY_TEXT = {
    "realistic": "High school C3-GC2, college GC2-GC3, bubble low-mid SSL, pros at full strength.",
    "hard": "High school D3-C2, college C2-C3, bubble GC1-GC2, pros GC3.",
    "normal": "High school P3-D2, college D2-D3, bubble C1-C2, pros C3.",
    "easy": "High school G3-P2, college P2-P3, bubble D1-D2, pros D3.",
}
# career rating (the world's Elo-style number) -> bot rank; straight lines between the points.
# School ratings run ~270-840, college ~750-1300, the bubble ~1260-1550, pros ~1600-2150.
CURVE_X = [270, 750, 1230, 1300, 1550, 1750]


def _curve_y(level: str) -> list[float]:
    if level == "realistic":
        return [18.0, 20.0, 21.0, 21.3, 21.6, 22.0]       # SSL band: fractional ranks between GC3 and full strength
    a = 18 - DIFFICULTIES[level][1]
    return [a, a + 2, a + 3, a + 4, a + 5, a + 6]


def difficulty(c: dict) -> str:
    d = c.get("difficulty")
    return d if d in DIFFICULTIES else "realistic"


def bot_rank(c: dict, rating: float) -> float:
    """The rank a bot plays at for a player of this rating, on the career's difficulty (fractional above GC3)."""
    pts = list(zip(CURVE_X, _curve_y(difficulty(c))))
    if rating <= pts[0][0]:     # below the curve: keep the first segment's slope
        (x0, y0), (x1, y1) = pts[0], pts[1]
        r = y0 + (rating - x0) * (y1 - y0) / (x1 - x0)
    elif rating >= pts[-1][0]:
        r = pts[-1][1]
    else:
        for (x0, y0), (x1, y1) in zip(pts, pts[1:]):
            if x0 <= rating <= x1:
                r = y0 + (rating - x0) * (y1 - y0) / (x1 - x0)
                break
    if difficulty(c) != "realistic" and r > 21:
        r = round(r)            # fractional (SSL band) ranks only on Realistic
    return ranks.norm(r)


def set_difficulty(c: dict, key: str) -> dict:
    if key not in DIFFICULTIES:
        return {"ok": False, "error": "Unknown difficulty."}
    c["difficulty"] = key
    news(c, f"Difficulty set to {DIFFICULTIES[key][0]}.")
    return {"ok": True}


def win_prob(a: float, b: float) -> float:
    return 1 / (1 + 10 ** ((b - a) / 400))


# ---------------------------------------------------------------------------------------------- the save

def _write(path: Path, text: str):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(text, encoding="utf-8")
    for i in range(20):      # a reader (or antivirus) holding the file blocks the swap for a moment on Windows
        try:
            os.replace(tmp, path)
            return
        except PermissionError:
            if i == 19:
                raise
            time.sleep(0.05)


def _new_id() -> str:
    return datetime.now().strftime("%Y%m%d-%H%M%S") + "-" + hashlib.md5(os.urandom(8)).hexdigest()[:4]


def _migrate():
    """The single save.json of older versions becomes the first career slot."""
    if SAVE.exists() and not (SAVES.exists() and any(SAVES.glob("*.json"))):
        cid = _new_id()
        SAVES.mkdir(parents=True, exist_ok=True)
        os.replace(SAVE, SAVES / f"{cid}.json")
        _write(ACTIVE, cid)
        c = _read(cid)
        if c:
            _index_put(cid, c)


def active_id() -> str | None:
    _migrate()
    try:
        cid = ACTIVE.read_text(encoding="utf-8").strip()
    except OSError:
        return None
    return cid if cid and (SAVES / f"{cid}.json").exists() else None


def has_any() -> bool:
    _migrate()
    return SAVES.exists() and any(SAVES.glob("*.json"))


def _read(cid: str) -> dict | None:
    try:
        return json.loads((SAVES / f"{cid}.json").read_text(encoding="utf-8"))
    except Exception:
        return None


def _index() -> dict:
    try:
        return json.loads(INDEX.read_text(encoding="utf-8"))
    except Exception:
        return {}


def _summary(c: dict) -> dict:
    p = c["world"]["players"]["you"]
    you = c["you"]
    return {"name": p["name"], "team": you.get("team") or "", "tier": c.get("tier"),
            "tier_name": TIER_NAMES.get(c.get("tier"), ""), "difficulty": DIFFICULTIES[difficulty(c)][0],
            "season": (c.get("season") or {}).get("label", ""), "region": you.get("region", ""),
            "record": f"{you.get('series_won', 0)}-{you.get('series_lost', 0)}",
            "titles": len(you.get("titles") or []), "created": c.get("created", ""),
            "updated": datetime.now().isoformat(timespec="seconds")}


def _index_put(cid: str, c: dict):
    idx = _index()
    idx[cid] = _summary(c)
    _write(INDEX, json.dumps(idx, ensure_ascii=False, indent=1))


def careers() -> list[dict]:
    """Every career, most recently played first (for the Careers screen)."""
    _migrate()
    idx, act = _index(), active_id()
    out = []
    for f in (SAVES.glob("*.json") if SAVES.exists() else []):
        cid = f.stem
        s = idx.get(cid)
        if s is None:            # not in the index (an old or copied file): read it once
            c = _read(cid)
            if not c:
                continue
            _index_put(cid, c)
            s = _index()[cid]
        out.append({"id": cid, "active": cid == act, **s})
    out.sort(key=lambda x: (x.get("updated", ""), x["active"]), reverse=True)
    return out


def switch(cid: str) -> dict:
    with _lock:
        if not (SAVES / f"{cid}.json").exists():
            return {"ok": False, "error": "That career isn't there any more."}
        _write(ACTIVE, cid)
        return {"ok": True}


def restart(cid: str | None = None) -> dict:
    """Start a career over: same player, region, starting tier, team name and difficulty; a fresh world."""
    with _lock:
        cid = cid or active_id()
        c = _read(cid) if cid else None
        if not c:
            return {"ok": False, "error": "That career isn't there any more."}
        you = c["you"]
        start = (you.get("path") or [c.get("tier")])[0]
        names = [c["world"]["players"][f]["name"] for f in friends(c)]
        fresh = new(c["world"]["players"]["you"]["name"], you.get("region"), start if start in STARTS else "bubble",
                    you.get("team_name", ""), difficulty(c), slot=cid)
        if names:
            for n in names:
                add_friend(fresh, n)
            save(fresh, cid)
        return {"ok": True}


def delete(cid: str | None = None):
    with _lock:
        cid = cid or active_id()
        if not cid:
            return
        try:
            (SAVES / f"{cid}.json").unlink()
        except OSError:
            pass
        idx = _index()
        if idx.pop(cid, None) is not None:
            _write(INDEX, json.dumps(idx, ensure_ascii=False, indent=1))
        if active_id() is None:       # it was the active one: carry on with the most recent other career
            rest = careers()
            if rest:
                _write(ACTIVE, rest[0]["id"])
            else:
                try:
                    ACTIVE.unlink()
                except OSError:
                    pass


def _fix_rosters(c: dict):
    """A team never has more than three players (a fourth turned a career match into a 4v4)."""
    p = c["world"]["players"]
    for tname, t in c["world"]["teams"].items():
        if len(t["players"]) > 3:
            keep = [x for x in t["players"] if _ours(c, x)] + [x for x in t["players"] if not _ours(c, x)]
            for pid in keep[3:]:
                if p.get(pid, {}).get("team") == tname:
                    p[pid]["team"] = None
            t["players"] = keep[:3]


def load() -> dict | None:
    cid = active_id()
    c = _read(cid) if cid else None
    if c is None:
        return None
    if c.get("v", 1) < 2:     # first test saves: a bubble/pro career without the newer fields
        team = c["world"]["teams"].get(c["you"]["team"], {})
        c.update(v=2, tier="pro" if team.get("real") else "bubble", school=None, outreach=[], used_names=[], offers=[])
        c["you"].setdefault("path", [c["tier"]])
        c["you"].setdefault("team_name", c["you"]["team"])
    _fix_rosters(c)
    _seat_friends(c)
    return c


def save(c: dict, cid: str | None = None):
    cid = cid or active_id()
    if not cid:                   # no career slot yet (shouldn't happen: new() makes one)
        cid = _new_id()
        _write(ACTIVE, cid)
    _seat_friends(c)
    _write(SAVES / f"{cid}.json", json.dumps(c, ensure_ascii=False, indent=1))
    _index_put(cid, c)


def news(c: dict, text: str):
    c["news"].insert(0, {"at": c["day"], "text": text})
    del c["news"][80:]


# ---------------------------------------------------------------------------------------------- inbox
COACH_FIRST = ["Maria", "Dan", "Keisha", "Tom", "Alex", "Priya", "Marcus", "Jen", "Luis", "Grace", "Ray", "Nina"]
COACH_LAST = ["Delgado", "Brooks", "Okafor", "Whitman", "Reyes", "Novak", "Hale", "Park", "Mercer", "Lindqvist"]


def _coach(c: dict) -> str:
    """Your coach (school), captain (bubble) or team manager (pro): the voice of most of your mail."""
    if c["tier"] in ("hs", "college"):
        sch = c.get("school") or {}
        if not sch.get("coach"):
            rng = random.Random(sch.get("name", ""))
            sch["coach"] = f"Coach {rng.choice(COACH_LAST)}"
        return sch["coach"]
    if c["tier"] == "pro":
        return "Team manager"
    mates = [x for x in c["world"]["teams"].get(c["you"]["team"], {}).get("players", []) if x != "you"]
    return c["world"]["players"][mates[0]]["name"] if mates else "Bubble scene"


def mail(c: dict, frm: str, text: str, role: str = "", offer: str | None = None):
    c["mail_seq"] = c.get("mail_seq", 0) + 1
    c.setdefault("inbox", []).insert(0, {"id": str(c["mail_seq"]), "day": c["day"], "from": frm, "role": role,
                                         "text": text, "read": False, "offer": offer})
    del c["inbox"][60:]


def mark_read(c: dict, mid: str | None = None) -> dict:
    for m in c.get("inbox", []):
        if mid in (None, "", m["id"]):
            m["read"] = True
    return {"ok": True}


def _mates(c: dict) -> list[str]:
    p = c["world"]["players"]
    return [p[x]["name"] for x in c["world"]["teams"].get(c["you"]["team"], {}).get("players", []) if x != "you"]


def _preview_mail(c: dict, ev: dict, m: dict):
    """Before each of your series: a word from the coach about the opponent."""
    yours = c["you"]["team"]
    opp = m["t2"] if m["t1"] == yours else m["t1"]
    c["week"] = c.get("week", 0) + 1
    gap = team_rating(c, opp) - team_rating(c, yours)
    rng = random.Random(f"{c['week']}{opp}")
    if gap > 60:
        note = rng.choice(["They're better on paper. Play it safe, win the 50s and wait for their mistakes.",
                           "Big test. Nobody expects us to win this one, so let's take it to them."])
    elif gap < -60:
        note = rng.choice(["We should win this, but nobody hands you a series. Stay focused.",
                           "Trap game. Respect them and close it out early."])
    else:
        note = rng.choice(["Even matchup. Whoever wins kickoffs and stays patient takes it.",
                           "Coin flip on paper. Talk more, rotate cleaner."])
    mail(c, _coach(c), f"{m['label']}: {opp}, best of {m['bo']}. {note}", "Preview")


def _result_mail(c: dict, won: bool, opp: str, w: int, l: int):
    mates = _mates(c)
    if not mates:
        return
    rng = random.Random(f"{c['day']}{opp}{w}{l}")
    who = rng.choice(mates)
    if won:
        text = rng.choice([f"GG! {w}-{l} over {opp}. That rotation in game {w + l} was clean.",
                           f"Let's go. {opp} had no answer. Same energy next week.",
                           f"Big win. Scouts had to notice that one."])
    else:
        text = rng.choice([f"Rough one vs {opp}. Let's run back the replays tonight.",
                           f"{l}-{w}. We'll get them next time. Kickoffs need work.",
                           f"Shake it off. One series doesn't decide the season."])
    mail(c, who, text, "Teammate")


def _interest_mail(c: dict):
    """When scouts start paying attention (25%, 50%, 75% interest)."""
    seen = c["you"].setdefault("interest_seen", 0)
    now = _interest(c)
    for t in (25, 50, 75):
        if seen < t <= now:
            who = {"hs": "college scouts", "college": "bubble teams"}.get(c["tier"], "pro orgs")
            mail(c, _coach(c), f"Heads up: {who} are watching you now ({t}% interest). Keep it up.", "Scouting")
            c["you"]["interest_seen"] = t


def team_rating(c: dict, team: str) -> float:
    t = c["world"]["teams"].get(team)
    if not t or not t["players"]:
        return 1000.0         # a team that broke up mid-event
    ps = t["players"]
    return sum(c["world"]["players"][p]["rating"] for p in ps) / max(1, len(ps))


# ---------------------------------------------------------------------------------------------- new career

def new(name: str, region: str, start: str, team_name: str = "", level: str = "realistic",
        slot: str | None = None) -> dict:
    """A new career in its own slot (or in `slot`, to start that career over); it becomes the active one."""
    name = (name or "").strip()[:24] or "Rookie"
    team_name = (team_name or "").strip()[:28] or f"Team {name}"
    if region not in SLOTS:
        raise ValueError("Pick a region.")
    if start not in STARTS:
        raise ValueError("Pick where your career starts.")
    sc = scene()
    rng = random.Random()
    world_players, world_teams, free = {}, {}, []
    by_region: dict[str, list] = {r: [] for r in SLOTS}
    for tname, t in sc["teams"].items():
        if t.get("region") in by_region and t.get("rating") and len(t.get("players") or []) >= 3:
            by_region[t["region"]].append((t["rating"], tname, t))
    for r, lst in by_region.items():
        lst.sort(reverse=True)
        kept = 0
        for rating, tname, t in lst:
            ids = []
            for p in t["players"][:3]:
                pid = p["id"]
                if pid in world_players:
                    continue
                # a player's own rating varies a little around his team's
                world_players[pid] = {"name": p["name"], "rating": round(rating + (_h(pid) - 0.5) * 60, 1),
                                      "region": r, "flag": p.get("flag", ""), "team": None}
                ids.append(pid)
            if kept < TEAMS_PER_REGION and len(ids) == 3:
                kept += 1
                world_teams[tname] = {"region": r, "players": ids, "real": True}
                for pid in ids:
                    world_players[pid]["team"] = tname
            else:
                free += [pid for pid in ids if world_players[pid]["team"] is None]
    if team_name in world_teams:
        team_name += " (You)"
    # released players from the scene feed join the free-agent pool
    for fa in sc.get("free_agents") or []:
        if fa.get("region") in SLOTS and fa["id"] not in world_players:
            world_players[fa["id"]] = {"name": fa["name"], "rating": round(1350 + (_h(fa["id"]) - 0.3) * 300, 1),
                                       "region": fa["region"], "flag": fa.get("flag", ""), "team": None}
    you = {"name": name, "rating": rating_for_rank(STARTS[start]["rank"]), "region": region, "flag": "",
           "team": None, "you": True}
    world_players["you"] = you
    c = {
        "v": 2, "created": datetime.now().isoformat(timespec="seconds"), "day": 1, "tier": start,
        "difficulty": level if level in DIFFICULTIES else "realistic",
        "scene_generated": sc.get("generated"), "source": sc.get("source"),
        "you": {"team": None, "team_name": team_name, "region": region, "games": 0, "wins": 0, "series_won": 0,
                "series_lost": 0,
                "stats": {"goals": 0, "assists": 0, "saves": 0, "shots": 0, "score": 0, "demos": 0, "mvp": 0},
                "start_rating": you["rating"], "titles": [], "path": [start]},
        "world": {"players": world_players, "teams": world_teams},
        "season": None, "event": None, "news": [], "offers": [], "history": [], "real_rosters": _real_rosters(sc),
        "school": None, "outreach": [], "used_names": [],
    }
    new_season(c, sc)
    if start == "bubble":
        _go_bubble(c, [], first=True)
    else:
        _start_school(c, start)
    cid = slot or _new_id()
    _write(ACTIVE, cid)
    save(c, cid)
    return c


# ---------------------------------------------------------------------------------------------- the season

def _event_meta(sc: dict, region: str) -> dict:
    """Real names and map pools for this season's events, from the scene."""
    evs = sc.get("events", [])
    opens = [e for e in evs if e["kind"] == "open" and e["region"] == region]
    majors = [e for e in evs if e["kind"] == "major"]
    worlds = next((e for e in evs if e["kind"] == "worlds"), None)
    used: dict[str, dict] = {}
    for m in sc.get("matches", []):
        for g in m.get("games") or []:
            k = map_key(g.get("map"))
            if k:
                used.setdefault(m["event"], {})
                used[m["event"]][k] = used[m["event"]].get(k, 0) + 1

    def pool(e):
        if not e:
            return list(DEFAULT_POOL)
        keys = [map_key(n) for n in e.get("maps") or []]
        keys = [k for k in keys if k]
        if len(keys) < 5:
            keys += [k for k, _ in sorted(used.get(e["id"], {}).items(), key=lambda kv: -kv[1]) if k not in keys]
        return keys[:7] if len(keys) >= 5 else list(DEFAULT_POOL)

    def nm(e, fallback):
        return re.sub(r"^RLCS \d{4} - ", "", e["name"]) if e and e.get("name") else fallback

    out = []
    for i in range(6):
        e = opens[i] if i < len(opens) else None
        out.append({"kind": "open", "name": nm(e, f"{region} Open {i + 1}"), "maps": pool(e)})
        if i == 2:
            e = majors[0] if majors else None
            out.append({"kind": "major", "name": nm(e, "Major 1"), "maps": pool(e), "location": (e or {}).get("location")})
        if i == 5:
            e = majors[1] if len(majors) > 1 else None
            out.append({"kind": "major", "name": nm(e, "Major 2"), "maps": pool(e), "location": (e or {}).get("location")})
    out.append({"kind": "worlds", "name": nm(worlds, "World Championship"), "maps": pool(worlds),
                "location": (worlds or {}).get("location")})
    return {"events": out}


def new_season(c: dict, sc: dict | None = None):
    sc = sc or scene()
    prev = c["season"]
    year = (prev["year"] + 1) if prev else int(sc.get("season") or datetime.now().year)
    meta = _event_meta(sc, c["you"]["region"])
    c["season"] = {"year": year, "label": f"RLCS {year}", "schedule": meta["events"], "idx": -1,
                   "points": {r: {} for r in SLOTS}}
    c["week"] = 0
    if prev:
        news(c, f"The RLCS {year} season begins.")


def start_next_event(c: dict):
    s = c["season"]
    s["idx"] += 1
    if s["idx"] >= len(s["schedule"]):
        _season_over(c)
        return
    spec = s["schedule"][s["idx"]]
    region = c["you"]["region"]
    if spec["kind"] == "open":
        # every region plays its Open (only yours in detail; the others are simulated in one go)
        for r in SLOTS:
            if r != region:
                ev = _make_open(c, r, spec, with_qualifier=False)
                _sim_event(c, ev)
                _award(c, ev)
        c["event"] = _make_open(c, region, spec, with_qualifier=True)
    else:
        c["event"] = _make_international(c, spec)
    ev = c["event"]
    if c["you"]["team"] not in ev["teams"] and not ev.get("qualifier"):
        news(c, f"{c['you']['team']} didn't qualify for {ev['name']}. You're watching this one.")
    else:
        news(c, f"{ev['name']} begins ({len(ev['teams']) + (2 if ev.get('qualifier') else 0)} teams).")
    _pair_round(c, ev)


def _seed(c: dict, region: str) -> list[str]:
    """Region's teams by season points, then rating."""
    pts = c["season"]["points"][region]
    teams = [t for t, v in c["world"]["teams"].items() if v["region"] == region and not v.get("school")
             and len(v["players"]) == 3]
    return sorted(teams, key=lambda t: (-pts.get(t, 0), -team_rating(c, t)))


def _make_open(c: dict, region: str, spec: dict, with_qualifier: bool) -> dict:
    order = _seed(c, region)
    yours = c["you"]["team"]
    ev = {"name": spec["name"] if region == c["you"]["region"] else f"{region} {spec['name'].split(':')[-1].strip()}",
          "kind": "open", "region": region, "maps": spec["maps"], "teams": order[:16], "stage": "swiss", "round": 0,
          "records": {}, "matches": [], "placements": {}, "qualifier": None}
    if with_qualifier and yours not in order[:14]:
        # the last two spots go to the finalists of an 8-team qualifier
        q = [t for t in order[14:] if t != yours][:7] + [yours]
        ev["teams"] = order[:14]
        ev["stage"] = "qualifier"
        ev["qualifier"] = {"teams": q, "alive": list(q)}
    return ev


def _make_international(c: dict, spec: dict) -> dict:
    teams = []
    for r, n in SLOTS.items():
        teams += _seed(c, r)[:n]
    return {"name": spec["name"], "kind": spec["kind"], "region": None, "maps": spec["maps"],
            "location": spec.get("location"), "teams": teams, "stage": "swiss", "round": 0, "records": {},
            "matches": [], "placements": {}, "qualifier": None}


# ---------------------------------------------------------------------------------------------- brackets

def _match(c: dict, ev: dict, t1: str, t2: str, bo: int, stage: str, label: str) -> dict:
    m = {"id": f"{len(ev['matches']) + 1}", "stage": stage, "label": label, "t1": t1, "t2": t2, "bo": bo,
         "games": [], "winner": None, "you": c["you"]["team"] in (t1, t2)}
    ev["matches"].append(m)
    if m["you"]:
        _preview_mail(c, ev, m)
    return m


def _open_matches(ev: dict) -> list[dict]:
    return [m for m in ev["matches"] if m["winner"] is None]


def _pair_round(c: dict, ev: dict):
    """Creates the next round's matches for the event's current stage."""
    ev["round"] += 1
    if ev["stage"] == "league":
        if ev["round"] > len(ev["rounds"]):
            ev["stage"], ev["round"] = "finals", 0
            return _pair_round(c, ev)
        for a, b in ev["rounds"][ev["round"] - 1]:
            _match(c, ev, a, b, 5, "league", f"Week {ev['round']}")
        return
    if ev["stage"] == "finals":
        fin = [m for m in ev["matches"] if m["stage"] == "finals"]
        if not fin:
            order = _league_table(ev)
            for i, t in enumerate(order[4:]):
                ev["placements"][t] = 5 + i
            _match(c, ev, order[0], order[3], 5, "finals", "Semifinal")
            _match(c, ev, order[1], order[2], 5, "finals", "Semifinal")
        elif len(fin) == 2:
            _match(c, ev, fin[0]["winner"], fin[1]["winner"], 7, "finals", "Final")
        else:
            ev["stage"] = "done"
        return
    if ev["stage"] == "qualifier":
        alive = ev["qualifier"]["alive"]
        if len(alive) <= 2:
            ev["teams"] += alive
            news(c, f"{' and '.join(alive)} qualify for {ev['name']}.")
            ev["stage"], ev["round"] = "swiss", 0
            return _pair_round(c, ev)
        label = {8: "Qualifier quarterfinal", 4: "Qualifier semifinal"}.get(len(alive), "Qualifier")
        for i in range(0, len(alive), 2):
            _match(c, ev, alive[i], alive[i + 1], 5, "qualifier", label)
        return
    if ev["stage"] == "swiss":
        rec = ev["records"]
        for t in ev["teams"]:
            rec.setdefault(t, [0, 0])
        live = [t for t in ev["teams"] if rec[t][0] < 3 and rec[t][1] < 3]
        if not live:
            ev["stage"], ev["round"] = "playoffs", 0
            return _pair_round(c, ev)
        played = {frozenset((m["t1"], m["t2"])) for m in ev["matches"] if m["stage"] == "swiss"}
        groups: dict[tuple, list] = {}
        for t in sorted(live, key=lambda t: ev["teams"].index(t)):
            groups.setdefault(tuple(rec[t]), []).append(t)
        carry: list[str] = []
        for rec_key in sorted(groups, key=lambda k: (-k[0], k[1])):
            g = carry + groups[rec_key]      # an odd team out plays down into the next record group
            carry = []
            while len(g) >= 2:
                a = g.pop(0)
                # highest seed vs lowest seed it hasn't played
                b = next((x for x in reversed(g) if frozenset((a, x)) not in played), g[-1])
                g.remove(b)
                _match(c, ev, a, b, 5, "swiss", f"Swiss round {ev['round']} ({rec[a][0]}-{rec[a][1]})")
            carry = g
        for t in carry:                      # nobody left to play: a bye counts as a win
            rec[t][0] += 1
        return
    if ev["stage"] == "playoffs":
        rnd = [m for m in ev["matches"] if m["stage"] == "playoffs"]
        if not rnd:
            rec = ev["records"]
            adv = [t for t in ev["teams"] if rec.get(t, [0, 0])[0] >= 3]
            adv.sort(key=lambda t: (rec[t][1], ev["teams"].index(t)))   # 3-0 first
            for t in adv[8:]:                # only with odd fields (byes): best 8 go on
                ev["placements"][t] = 9
            adv = adv[:8]
            seeds = [adv[i] for i in (0, 7, 3, 4, 1, 6, 2, 5) if i < len(adv)]
            if len(seeds) % 2:
                seeds = seeds[:-1]
            for i in range(0, len(seeds), 2):
                _match(c, ev, seeds[i], seeds[i + 1], 7, "playoffs", "Quarterfinal")
            return
        last = [m for m in rnd if m["label"] == rnd[-1]["label"]]
        winners = [m["winner"] for m in last]
        if len(winners) == 1:
            ev["stage"] = "done"
            return
        label = {4: "Semifinal", 2: "Grand final"}[len(winners)]
        for i in range(0, len(winners), 2):
            _match(c, ev, winners[i], winners[i + 1], 7, "playoffs", label)


def _after_match(c: dict, ev: dict, m: dict):
    loser = m["t2"] if m["winner"] == m["t1"] else m["t1"]
    if m["stage"] == "league":
        for t, won in ((m["winner"], 1), (loser, 0)):
            r = ev["records"][t]
            r[0 if won else 1] += 1
        w1 = sum(g[0] > g[1] for g in m["games"])
        diff = w1 - (len(m["games"]) - w1)
        ev["records"][m["t1"]][2] += diff
        ev["records"][m["t2"]][2] -= diff
    elif m["stage"] == "finals":
        ev["placements"][loser] = 3 if m["label"] == "Semifinal" else 2
        if m["label"] == "Final":
            ev["placements"][m["winner"]] = 1
    elif m["stage"] == "qualifier":
        ev["qualifier"]["alive"].remove(loser)
    elif m["stage"] == "swiss":
        ev["records"][m["winner"]][0] += 1
        ev["records"][loser][1] += 1
        w, l = ev["records"][loser]
        if l == 3:
            ev["placements"][loser] = {0: 15, 1: 12, 2: 9}[w]
    elif m["stage"] == "playoffs":
        ev["placements"][loser] = {"Quarterfinal": 5, "Semifinal": 3, "Grand final": 2}[m["label"]]
        if m["label"] == "Grand final":
            ev["placements"][m["winner"]] = 1
    _rate(c, m)


def _rate(c: dict, m: dict):
    """Elo per game for every player of both teams (smaller steps than the scene's team Elo)."""
    p = c["world"]["players"]
    t1, t2 = c["world"]["teams"].get(m["t1"]), c["world"]["teams"].get(m["t2"])
    if not t1 or not t2:
        return
    for g in m["games"]:
        e = win_prob(team_rating(c, m["t1"]), team_rating(c, m["t2"]))
        s = 1.0 if g[0] > g[1] else 0.0
        for pid in t1["players"]:
            if pid != "you":          # your rating moves from your own play (game_finished)
                p[pid]["rating"] = round(p[pid]["rating"] + 6 * (s - e), 1)
        for pid in t2["players"]:
            if pid != "you":
                p[pid]["rating"] = round(p[pid]["rating"] - 6 * (s - e), 1)


def sim_game(ra: float, rb: float, rng: random.Random) -> list:
    """One game: [goals a, goals b, overtime]."""
    a_wins = rng.random() < win_prob(ra, rb)
    w = 1 + min(5, int(rng.expovariate(0.75)))
    lose = rng.randint(0, w - 1) if w > 1 else 0
    ot = w - lose == 1 and rng.random() < 0.35
    if ot:
        lose = max(0, w - 1)
    return [w, lose, ot] if a_wins else [lose, w, ot]


def _sim_series(c: dict, m: dict, rng: random.Random):
    need = m["bo"] // 2 + 1
    ra, rb = team_rating(c, m["t1"]), team_rating(c, m["t2"])
    while True:
        w1 = sum(g[0] > g[1] for g in m["games"])
        w2 = sum(g[1] > g[0] for g in m["games"])
        if w1 == need or w2 == need:
            m["winner"] = m["t1"] if w1 == need else m["t2"]
            return
        m["games"].append(sim_game(ra, rb, rng))


def _sim_event(c: dict, ev: dict):
    rng = random.Random()
    _pair_round(c, ev)
    while ev["stage"] != "done":
        for m in _open_matches(ev):
            _sim_series(c, m, rng)
            _after_match(c, ev, m)
        _pair_round(c, ev)


def _award(c: dict, ev: dict):
    if ev["kind"] == "league":
        return
    table = OPEN_POINTS if ev["kind"] == "open" else MAJOR_POINTS
    for team, place in ev["placements"].items():
        r = c["world"]["teams"].get(team, {}).get("region")
        if r:
            pts = c["season"]["points"][r]
            pts[team] = pts.get(team, 0) + table.get(place, 0)


def place_text(p: int) -> str:
    return {1: "1st", 2: "2nd", 3: "3rd-4th", 5: "5th-8th", 9: "9th-11th", 12: "12th-14th", 15: "15th-16th"}.get(p, f"{p}th")


# ---------------------------------------------------------------------------------------------- moving on

def advance(c: dict) -> dict:
    """Simulates everything up to your next series (or to the end of the event / season)."""
    ev = c["event"]
    if not ev:
        return {"ok": False, "error": "Pick one of your offers to continue your career."}
    rng = random.Random()
    while True:
        pending = [m for m in _open_matches(ev) if m["you"]]
        if pending:
            return {"ok": True, "next": pending[0]["id"]}
        for m in _open_matches(ev):
            _sim_series(c, m, rng)
            _after_match(c, ev, m)
        if ev["stage"] == "done":
            _event_done(c, ev)
            return {"ok": True, "event_done": True}
        _pair_round(c, ev)


def _event_done(c: dict, ev: dict):
    _award(c, ev)
    you = c["you"]["team"]
    champ = next((t for t, p in ev["placements"].items() if p == 1), None)
    news(c, f"{champ} win {ev['name']}!")
    place = ev["placements"].get(you)
    if place:
        c["history"].append({"season": c["season"]["year"], "event": ev["name"], "kind": ev["kind"],
                             "place": place_text(place), "team": you, "tier": c["tier"]})
        news(c, f"{you} finish {place_text(place)} at {ev['name']}.")
        if place == 1:
            c["you"]["titles"].append(f"{ev['name']} ({c['season']['year']})")
        mail(c, _coach(c), (f"Champions! {ev['name']} is ours. Enjoy it, then we go again." if place == 1 else
                            f"We finished {place_text(place)} at {ev['name']}. "
                            + ("Good run. Let's build on it." if place <= 4 else "Not where we want to be. Back to work.")),
             "Event over")
        _interest_mail(c)
    elif ev.get("qualifier") and you in ev["qualifier"]["teams"]:
        c["history"].append({"season": c["season"]["year"], "event": ev["name"], "kind": ev["kind"],
                             "place": "Qualifier", "team": you, "tier": c["tier"]})
    c["day"] += 7
    try:
        _apply_real_rosters(c, scene())   # the daily data may have real transfers since the last event
    except Exception:
        pass
    _drift(c)
    _ai_transfers(c)
    c["offers"] = [o for o in c["offers"] if o.get("expires", 0) >= c["day"]]
    _resolve_outreach(c, place)
    c["last_event"] = {"name": ev["name"], "kind": ev["kind"], "placements": ev["placements"],
                       "matches": ev["matches"][-7:], "place": place_text(place) if place else None}
    if ev["kind"] == "league":
        _bg_step(c)                      # the pro scene keeps going while you're in school
        _bg_step(c)
        _school_offers(c, place)
        _next_school_event(c)
    else:
        _make_offers(c)
        start_next_event(c)


def _drift(c: dict):
    """Small random form swings so the world isn't static."""
    rng = random.Random()
    for pid, p in c["world"]["players"].items():
        if pid != "you" and not p.get("friend"):
            p["rating"] = round(p["rating"] + rng.gauss(0, 4), 1)


def _free_agents(c: dict, region: str) -> list[str]:
    return [pid for pid, p in c["world"]["players"].items()
            if p["team"] is None and p["region"] == region and pid != "you" and not p.get("school")
            and not p.get("friend")]


def _ai_transfers(c: dict):
    """Now and then a team swaps its weakest player for a better free agent."""
    rng = random.Random()
    you = c["you"]["team"]
    for tname, t in c["world"]["teams"].items():
        if tname == you or t.get("school") or "you" in t["players"] or rng.random() > 0.06 or not t["players"]:
            continue
        p = c["world"]["players"]
        weakest = min(t["players"], key=lambda x: p[x]["rating"])
        fa = [f for f in _free_agents(c, t["region"]) if p[f]["rating"] > p[weakest]["rating"] + 15]
        if fa:
            new = max(fa, key=lambda f: p[f]["rating"] + rng.random() * 40)
            t["players"][t["players"].index(weakest)] = new
            p[new]["team"], p[weakest]["team"] = tname, None
            news(c, f"Transfer: {p[new]['name']} joins {tname}, replacing {p[weakest]['name']}.")


def _offer(c: dict, kind: str, **kw) -> dict:
    c["offer_seq"] = c.get("offer_seq", 0) + 1
    o = {"id": str(c["offer_seq"]), "kind": kind, "day": c["day"], "expires": c["day"] + OFFER_DAYS, **kw}
    c["offers"].append(o)
    sender = {"college": "College recruiting", "pro": "Pro scouting", "bubble": kw.get("team") or "Bubble team",
              "teammate": c["world"]["players"].get(kw.get("pid", ""), {}).get("name", "Player"),
              "go_bubble": _coach(c), "form": "Bubble scene"}.get(kind, "Offer")
    mail(c, sender, f"{kw.get('title', 'New offer')}. {kw.get('text', '')}".strip(), "Offer", offer=o["id"])
    return o


def _pro_cut(c: dict, region: str) -> float:
    """Rating of the weakest starter on the region's 8th best team: roughly what a call-up takes."""
    p = c["world"]["players"]
    top = _seed(c, region)[:8]
    return min((min(p[x]["rating"] for x in c["world"]["teams"][t]["players"]) for t in top), default=1700)


def _make_offers(c: dict):
    """Real teams in your region whose weakest player is worse than you want you. Teams in the region's top 14
    (straight into the Opens) are pro offers; the rest are bubble teams."""
    you_p = c["world"]["players"]["you"]
    yours = c["you"]["team"]
    mine = team_rating(c, yours) if yours in c["world"]["teams"] else you_p["rating"]
    p = c["world"]["players"]
    seeded = _seed(c, c["you"]["region"])
    taken = {o.get("team") for o in c["offers"]}
    found = []
    for i, tname in enumerate(seeded):
        t = c["world"]["teams"][tname]
        if tname == yours or tname in taken or not t.get("real"):
            continue
        weakest = min(t["players"], key=lambda x: p[x]["rating"])
        tr = team_rating(c, tname)
        if tr >= mine - 40 and p[weakest]["rating"] < you_p["rating"] - 5:
            found.append((tr, i, tname, weakest))
    found.sort(reverse=True)
    for tr, i, tname, weakest in found[:2]:
        t = c["world"]["teams"][tname]
        kind = "pro" if i < 14 else "bubble"
        _offer(c, kind, team=tname, replaces=weakest, replaces_name=p[weakest]["name"], rating=round(tr),
               mates=[p[x]["name"] for x in t["players"] if x != weakest],
               title=f"{'Trial with' if kind == 'pro' else 'Join'} {tname}",
               text=f"Replace {p[weakest]['name']} alongside {' and '.join(p[x]['name'] for x in t['players'] if x != weakest)}.")
        news(c, f"{tname} want to sign {you_p['name']}. Check your offers.")


def _busy(c: dict) -> bool:
    """You're in the middle of a series (at least one game played)."""
    return any(m["you"] and m["winner"] is None and m["games"] for m in (c.get("event") or {}).get("matches", []))


def take_offer(c: dict, offer_id: str) -> dict:
    o = next((o for o in c["offers"] if o["id"] == str(offer_id)), None)
    if not o:
        return {"ok": False, "error": "That offer is gone."}
    if _busy(c):
        return {"ok": False, "error": "Finish your current series first."}
    c["offers"] = [x for x in c["offers"] if x["id"] != o["id"]]
    p, teams = c["world"]["players"], c["world"]["teams"]
    kind = o["kind"]
    if kind == "college":
        c["offers"] = [x for x in c["offers"] if x["kind"] not in ("college", "go_bubble")]
        _start_school(c, "college", o["school"])
        return {"ok": True}
    if kind == "go_bubble":
        _go_bubble(c, [])
        return {"ok": True}
    if kind in ("form", "teammate"):
        pid = o["pid"]
        if p[pid]["team"] is not None:
            return {"ok": False, "error": f"{p[pid]['name']} has joined another team."}
        if c["tier"] in ("hs", "college"):
            _go_bubble(c, [pid])
        else:
            t = teams[c["you"]["team"]]
            if len(t["players"]) >= 3 and all(_ours(c, x) for x in t["players"]):
                c["offers"].append(o)
                return {"ok": False, "error": "Your trio is you and your friends. Remove a friend on the Squad screen first."}
            if len(t["players"]) >= 3:
                out = min((x for x in t["players"] if not _ours(c, x)), key=lambda x: p[x]["rating"])
                t["players"].remove(out)
                p[out]["team"] = None
                news(c, f"{p[out]['name']} leaves {c['you']['team']}.")
            t["players"].append(pid)
            p[pid]["team"] = c["you"]["team"]
            news(c, f"{p[pid]['name']} joins {c['you']['team']}.")
        return {"ok": True}
    # a real team (bubble or pro)
    team = o["team"]
    t = teams.get(team)
    if not t or o["replaces"] not in t["players"]:
        return {"ok": False, "error": "That roster has changed; the offer is gone."}
    _leave_team(c)
    t["players"][t["players"].index(o["replaces"])] = "you"
    p[o["replaces"]]["team"] = None
    p["you"]["team"] = team
    c["you"]["team"] = team
    c["tier"] = kind
    c["you"]["path"].append(kind)
    c["offers"] = [x for x in c["offers"] if x["kind"] not in ("pro", "bubble")]
    for m in (c["event"] or {}).get("matches", []):
        m["you"] = team in (m["t1"], m["t2"])
    news(c, f"BREAKING: {team} sign {p['you']['name']}! {o['replaces_name']} leaves the team.")
    if not c["event"] or c["event"]["kind"] == "league":
        c["event"] = None
        start_next_event(c)
    return {"ok": True}


def decline_offer(c: dict, offer_id: str) -> dict:
    c["offers"] = [o for o in c["offers"] if o["id"] != str(offer_id)]
    return {"ok": True}


def _leave_team(c: dict):
    """You leave your current team: a school team goes with its whole league, your own team breaks up."""
    p, teams = c["world"]["players"], c["world"]["teams"]
    old = c["you"]["team"]
    if c.get("school"):
        _drop_school(c)
    elif old in teams:
        t = teams[old]
        if t.get("real"):
            t["players"].remove("you")       # a real team signs a free agent to fill your spot
            fa = sorted(_free_agents(c, t["region"]), key=lambda f: -p[f]["rating"])
            if fa:
                t["players"].append(fa[0])
                p[fa[0]]["team"] = old
        else:
            for pid in t["players"]:
                if pid != "you":
                    p[pid]["team"] = None
            del teams[old]
        for f in friends(c):
            if f in teams.get(old, {}).get("players", []):
                teams[old]["players"].remove(f)
                _refill(c, old)
            p[f]["team"] = None
    p["you"]["team"] = None
    c["you"]["team"] = None


# ---------------------------------------------------------------------------------------------- friends
# Friends are real people on your team. They join your hosted career matches over LAN (or Radmin) and take a
# teammate's seat; a friend who isn't playing tonight is played by a bot at their rating. Friends follow you:
# whatever team you're on (school, your own trio, a pro org), they're on it too.

MAX_FRIENDS = 2


def _ours(c: dict, pid: str) -> bool:
    return pid == "you" or bool(c["world"]["players"].get(pid, {}).get("friend"))


def friends(c: dict) -> list[str]:
    p = c["world"]["players"]
    return [f for f in c.get("friends", []) if f in p][:MAX_FRIENDS]


def present_friends(c: dict) -> list[str]:
    p = c["world"]["players"]
    return [f for f in friends(c) if p[f].get("here")]


def _refill(c: dict, tname: str):
    """A spot opened on a team (a friend left it): fill it the way that team fills spots."""
    p, teams = c["world"]["players"], c["world"]["teams"]
    t = teams.get(tname)
    if not t or len(t["players"]) >= 3:
        return
    if t.get("school"):
        rng = random.Random()
        tags = {x["name"].lower() for x in p.values()}
        c["pid_seq"] = c.get("pid_seq", 0) + 1
        pid = f"s{c['pid_seq']}"
        others = [p[x]["rating"] for x in t["players"] if x != "you" and not p[x].get("friend")]
        base = sum(others) / len(others) if others else p["you"]["rating"]
        p[pid] = {"name": school.gamertag(rng, tags), "rating": round(base + rng.gauss(0, 30), 1),
                  "region": t["region"], "flag": "", "team": tname, "school": True}
        t["players"].append(pid)
    elif t.get("real"):
        fa = sorted(_free_agents(c, t["region"]), key=lambda f: -p[f]["rating"])
        if fa:
            t["players"].append(fa[0])
            p[fa[0]]["team"] = tname
    # your own bubble team: the spot stays open (reach out or post LFT)


def _seat_friends(c: dict):
    """Puts your friends on your current team (replacing its weakest other players) and off any other team."""
    p, teams = c["world"]["players"], c["world"]["teams"]
    mine = c["you"].get("team")
    fr = friends(c)
    c["friends"] = fr
    for f in fr:
        old = p[f].get("team")
        if old and old != mine and old in teams:
            if f in teams[old]["players"]:
                teams[old]["players"].remove(f)
            p[f]["team"] = None
            _refill(c, old)
        elif old and old not in teams:
            p[f]["team"] = None
    t = teams.get(mine)
    if not t:
        return
    for f in fr:
        if f in t["players"]:
            p[f]["team"] = mine
            continue
        if len(t["players"]) >= 3:
            others = [x for x in t["players"] if not _ours(c, x)]
            if not others:
                continue
            out = min(others, key=lambda x: p[x]["rating"])
            t["players"].remove(out)
            p[out]["team"] = None
            news(c, f"{p[out]['name']} leaves {mine} to make room for {p[f]['name']}.")
        t["players"].append(f)
        p[f]["team"] = mine


def add_friend(c: dict, name: str) -> dict:
    name = (name or "").strip()[:24]
    if not name:
        return {"ok": False, "error": "Enter your friend's Rocket League name."}
    p = c["world"]["players"]
    if len(friends(c)) >= MAX_FRIENDS:
        return {"ok": False, "error": "Your trio is full: you and two friends."}
    if name.lower() == p["you"]["name"].lower() or any(p[f]["name"].lower() == name.lower() for f in friends(c)):
        return {"ok": False, "error": f"{name} is already on your team."}
    c["pid_seq"] = c.get("pid_seq", 0) + 1
    fid = f"f{c['pid_seq']}"
    p[fid] = {"name": name, "rating": p["you"]["rating"], "region": c["you"]["region"], "flag": "", "team": None,
              "friend": True, "here": True, "games": 0, "wins": 0,
              "stats": {"goals": 0, "assists": 0, "saves": 0, "shots": 0, "score": 0}}
    c.setdefault("friends", []).append(fid)
    _seat_friends(c)
    team = c["you"].get("team")
    news(c, f"{name} joins {team or 'your team'} alongside {p['you']['name']}.")
    return {"ok": True, "id": fid}


def remove_friend(c: dict, fid: str) -> dict:
    p, teams = c["world"]["players"], c["world"]["teams"]
    if fid not in friends(c):
        return {"ok": False, "error": "That friend isn't on your team."}
    name, team = p[fid]["name"], p[fid].get("team")
    if team in teams and fid in teams[team]["players"]:
        teams[team]["players"].remove(fid)
    del p[fid]
    c["friends"] = [f for f in c.get("friends", []) if f != fid]
    if team:
        _refill(c, team)
    news(c, f"{name} leaves {team or 'the team'}.")
    return {"ok": True}


def set_friend_here(c: dict, fid: str, here: bool) -> dict:
    if fid not in friends(c):
        return {"ok": False, "error": "That friend isn't on your team."}
    c["world"]["players"][fid]["here"] = bool(here)
    return {"ok": True}


def match_humans(c: dict, humans: list[str]) -> dict:
    """Which blue human in the recorded game is who: friends by their Rocket League name, you are the
    first one left, and anyone else left is a friend who was marked as playing (in order)."""
    p = c["world"]["players"]
    by_name = {p[f]["name"].strip().lower(): f for f in friends(c)}
    out, left = {}, []
    for h in humans:
        f = by_name.get((h or "").strip().lower())
        if f and f not in out.values():
            out[h] = f
        else:
            left.append(h)
    if left:
        out[left.pop(0)] = "you"
    waiting = [f for f in present_friends(c) if f not in out.values()]
    for h in left:
        if waiting:
            out[h] = waiting.pop(0)
    return out


# ---------------------------------------------------------------------------------------------- school tiers

def _drop_school(c: dict):
    sch = c.get("school")
    if not sch:
        return
    p, teams = c["world"]["players"], c["world"]["teams"]
    for tname in sch["teams"]:
        for pid in teams.get(tname, {}).get("players", []):
            if pid == "you" or p.get(pid, {}).get("friend"):
                p[pid]["team"] = None
            else:
                p.pop(pid, None)
        teams.pop(tname, None)
    c["school"] = None
    if c.get("event") and c["event"]["kind"] == "league":
        c["event"] = None


def _start_school(c: dict, tier: str, your_school: str | None = None):
    """A fictional league of 8 schools; you play for one of them with two generated teammates."""
    _leave_team(c)
    rng = random.Random()
    used_names = set(c.get("used_names") or [])
    tags = {p["name"].lower() for p in c["world"]["players"].values()}
    lo, hi = school.TIER_RANKS[tier]
    region = c["you"]["region"]
    names = [your_school or school.school_name(rng, tier, used_names)]
    used_names.add(names[0])
    while len(names) < 8:
        names.append(school.school_name(rng, tier, used_names))
    p, teams = c["world"]["players"], c["world"]["teams"]
    c["pid_seq"] = c.get("pid_seq", 0)
    for i, n in enumerate(names):
        strength = rating_for_rank(lo) + rng.random() * (rating_for_rank(hi) - rating_for_rank(lo))
        ids = ["you"] if i == 0 else []
        while len(ids) < 3:
            c["pid_seq"] += 1
            pid = f"s{c['pid_seq']}"
            p[pid] = {"name": school.gamertag(rng, tags), "rating": round(strength + rng.gauss(0, 45), 1),
                      "region": region, "flag": "", "team": n, "school": True}
            ids.append(pid)
        teams[n] = {"region": region, "players": ids, "real": False, "school": True}
    p["you"]["team"] = names[0]
    c["you"]["team"] = names[0]
    c["used_names"] = sorted(used_names)
    if c["tier"] != tier:
        c["you"]["path"].append(tier)
    c["tier"] = tier
    c["school"] = {"tier": tier, "name": names[0], "league": school.league_name(rng, tier), "teams": names,
                   "year": 1, "split": 0, "years": 2 if tier == "hs" else 4}
    mates = [p[x]["name"] for x in teams[names[0]]["players"] if x != "you"]
    news(c, f"{p['you']['name']} joins {names[0]} ({c['school']['league']}) with {mates[0]} and {mates[1]}.")
    mail(c, _coach(c), f"Welcome to {names[0]}. You're starting on varsity with {mates[0]} and {mates[1]}. "
                       f"Win the {c['school']['league']} and the {'colleges' if tier == 'hs' else 'bubble teams'} will come to you.",
         "Welcome")
    _next_school_event(c)


def _next_school_event(c: dict):
    sch = c["school"]
    if not sch:
        return
    sch["split"] += 1
    if sch["split"] > 2:
        sch["split"] = 1
        sch["year"] += 1
        if sch["year"] > sch["years"]:
            # graduation: you have to choose your next step
            sch["graduated"] = True
            c["event"] = None
            news(c, f"{c['world']['players']['you']['name']} graduates from {sch['name']}! Pick your next step.")
            _school_offers(c, None, graduating=True)
            return
        news(c, f"Year {sch['year']} at {sch['name']} begins.")
    split = "Fall" if sch["split"] == 1 else "Spring"
    c["week"] = 0 if sch["split"] == 1 else 18          # match days: fall from September, spring from January
    year_word = ["", "Freshman", "Sophomore", "Junior", "Senior"]
    yr = year_word[sch["year"] + (2 if sch["tier"] == "hs" else 0)] if sch["year"] + (2 if sch["tier"] == "hs" else 0) < 5 else ""
    teams = list(sch["teams"])
    rng = random.Random()
    rng.shuffle(teams)
    rounds = []          # round robin (circle method)
    n = len(teams)
    for r in range(n - 1):
        rounds.append([(teams[i], teams[n - 1 - i]) for i in range(n // 2)])
        teams = [teams[0]] + [teams[-1]] + teams[1:-1]
    c["event"] = {"name": f"{sch['league']} · {split} Split", "kind": "league", "region": c["you"]["region"],
                  "maps": list(DEFAULT_POOL), "teams": list(sch["teams"]), "stage": "league", "round": 0,
                  "records": {t: [0, 0, 0] for t in sch["teams"]}, "matches": [], "placements": {},
                  "qualifier": None, "rounds": rounds, "school_year": yr}
    news(c, f"The {c['event']['name']} begins.")
    _pair_round(c, c["event"])


def _league_table(ev: dict) -> list[str]:
    rec = ev["records"]
    return sorted(ev["teams"], key=lambda t: (-rec[t][0], -rec[t][2], ev["teams"].index(t)))


def _school_offers(c: dict, place: int | None, graduating: bool = False):
    sch = c.get("school")
    if not sch:
        return
    you = c["world"]["players"]["you"]
    rng = random.Random()
    if sch["tier"] == "hs":
        good = (place is not None and place <= 2) or you["rating"] >= rating_for_rank(12)
        if not (good or graduating) or any(o["kind"] == "college" for o in c["offers"]):
            if graduating:
                _offer(c, "go_bubble", title="Skip college: go to the bubble",
                       text="Find a trio and enter the RLCS Opens.", expires=c["day"] + 10_000)
            return
        n = 3 if (place == 1 or you["rating"] >= rating_for_rank(13)) else 2 if good else 1
        used = set(c.get("used_names") or [])
        for _ in range(n):
            name = school.school_name(rng, "college", used)
            _offer(c, "college", school=name, title=f"Scholarship: {name}",
                   text="Full esports scholarship. Play in a collegiate conference from next split.",
                   expires=c["day"] + (10_000 if graduating else OFFER_DAYS))
        c["used_names"] = sorted(used)
        news(c, f"{n} college{'s' if n > 1 else ''} offer you a scholarship. Check your offers.")
        if graduating:
            _offer(c, "go_bubble", title="Skip college: go to the bubble",
                   text="Find a trio and enter the RLCS Opens.", expires=c["day"] + 10_000)
    else:
        good = (place is not None and place == 1) or you["rating"] >= rating_for_rank(16)
        if graduating:
            _offer(c, "go_bubble", title="Go to the bubble", text="Find a trio and enter the RLCS Opens.",
                   expires=c["day"] + 10_000)
        if not (good or graduating):
            return
        fa = sorted(_free_agents(c, c["you"]["region"]),
                    key=lambda f: abs(c["world"]["players"][f]["rating"] - you["rating"] - 150) + rng.random() * 60)
        taken = {o.get("pid") for o in c["offers"]}
        for pid in [f for f in fa if f not in taken][:2]:
            nm = c["world"]["players"][pid]["name"]
            _offer(c, "form", pid=pid, title=f"{nm} wants to team up",
                   text=f"{nm} saw your college run and wants to play the RLCS Opens with you.",
                   expires=c["day"] + (10_000 if graduating else OFFER_DAYS))
            news(c, f"Bubble player {nm} messaged you about teaming up.")


# ---------------------------------------------------------------------------------------------- the bubble

def _go_bubble(c: dict, mates: list[str], first: bool = False):
    """You leave school (if any) and enter the Opens with your own team."""
    _leave_team(c)
    p, teams = c["world"]["players"], c["world"]["teams"]
    name = c["you"].get("team_name") or f"Team {p['you']['name']}"
    while name in teams:
        name += " (You)"
    teams[name] = {"region": c["you"]["region"], "players": ["you"], "real": False}
    for pid in mates:
        if p[pid]["team"] is None:
            teams[name]["players"].append(pid)
            p[pid]["team"] = name
    p["you"]["team"] = name
    c["you"]["team"] = name
    if c["tier"] != "bubble":
        c["you"]["path"].append("bubble")
    c["tier"] = "bubble"
    c["offers"] = [o for o in c["offers"] if o["kind"] not in ("college", "go_bubble", "form")]
    if first:
        news(c, f"{p['you']['name']} enters the bubble with {name}. Reach out to players to fill your trio.")
    else:
        news(c, f"{p['you']['name']} heads to the bubble with {name}.")
    c["event"] = None
    start_next_event(c)


def outreach_candidates(c: dict, n: int = 12) -> list[dict]:
    p = c["world"]["players"]
    you = p["you"]
    asked = {o["pid"] for o in c.get("outreach", [])}
    fa = sorted(_free_agents(c, c["you"]["region"]), key=lambda f: abs(p[f]["rating"] - you["rating"]))
    return [{"id": f, "name": p[f]["name"], "rating": round(p[f]["rating"]), "rank": ranks.name(bot_rank(c, p[f]["rating"])),
             "flag": p[f].get("flag", ""), "asked": f in asked} for f in fa[:n]]


def reach_out(c: dict, pid: str) -> dict:
    if c["tier"] == "hs":
        return {"ok": False, "error": "Bubble players won't team with a high schooler. Get to college or graduate first."}
    p = c["world"]["players"]
    if pid not in p or p[pid]["team"] is not None or p[pid].get("school") or pid == "you":
        return {"ok": False, "error": "That player isn't available."}
    out = c.setdefault("outreach", [])
    if any(o["pid"] == pid and o["state"] == "pending" for o in out):
        return {"ok": False, "error": f"You already messaged {p[pid]['name']}."}
    if sum(o["state"] == "pending" for o in out) >= 3:
        return {"ok": False, "error": "Wait for replies first (3 messages at a time)."}
    out.append({"pid": pid, "name": p[pid]["name"], "day": c["day"], "state": "pending"})
    return {"ok": True, "message": f"Message sent to {p[pid]['name']}. Replies come after your next event."}


def _resolve_outreach(c: dict, place: int | None):
    p = c["world"]["players"]
    you = p["you"]["rating"]
    rng = random.Random()
    bonus = 0.15 if place is not None and place <= 2 else 0.05 if place is not None and place <= 4 else 0
    for o in c.get("outreach", []):
        if o["state"] != "pending":
            continue
        q = p.get(o["pid"])
        if not q or q["team"] is not None:
            o["state"] = "no"
            continue
        chance = max(0.1, min(0.9, 0.5 + (you - q["rating"]) / 300 + bonus))
        if rng.random() < chance:
            o["state"] = "yes"
            _offer(c, "teammate", pid=o["pid"], title=f"{q['name']} is in",
                   text=f"\"Down to play. Let's run the Opens.\" Add {q['name']} to your team.")
            news(c, f"{q['name']} replied to your message: they're in.")
        else:
            o["state"] = "no"
            news(c, f"{q['name']} passed on your message.")
            mail(c, q["name"], "Appreciate the message, but I'm going to pass for now. Good luck out there.", "Reply")
    c["outreach"] = c.get("outreach", [])[-20:]


def quick_fill(c: dict) -> dict:
    """Post 'looking for teammates': free agents at or below your level fill the empty spots."""
    if c["tier"] in ("hs", "college"):
        return {"ok": False, "error": "Your school team is already full."}
    t = c["world"]["teams"].get(c["you"]["team"])
    if not t or t.get("real"):
        return {"ok": False, "error": "Your team is already set."}
    p = c["world"]["players"]
    rng = random.Random()
    fa = [f for f in _free_agents(c, c["you"]["region"]) if p[f]["rating"] <= p["you"]["rating"] + 40]
    fa.sort(key=lambda f: abs(p[f]["rating"] - p["you"]["rating"] + 60) + rng.random() * 80)
    added = []
    for f in fa:
        if len(t["players"]) >= 3:
            break
        t["players"].append(f)
        p[f]["team"] = c["you"]["team"]
        added.append(p[f]["name"])
    if added:
        news(c, f"{' and '.join(added)} join {c['you']['team']} from your LFT post.")
    return {"ok": True, "added": added}


def _bg_step(c: dict):
    """One RLCS event simulated in the background (while you're in school)."""
    s = c["season"]
    s["idx"] += 1
    if s["idx"] >= len(s["schedule"]):
        _rollover(c)
        s = c["season"]
        s["idx"] = 0
    spec = s["schedule"][s["idx"]]
    if spec["kind"] == "open":
        for r in SLOTS:
            ev = _make_open(c, r, spec, with_qualifier=False)
            _sim_event(c, ev)
            _award(c, ev)
            if r == c["you"]["region"]:
                champ = next((t for t, pl in ev["placements"].items() if pl == 1), None)
                news(c, f"Pro scene: {champ} win {spec['name']}.")
    else:
        ev = _make_international(c, spec)
        _sim_event(c, ev)
        _award(c, ev)
        champ = next((t for t, pl in ev["placements"].items() if pl == 1), None)
        news(c, f"Pro scene: {champ} win {spec['name']}!")


def _rollover(c: dict):
    news(c, f"The RLCS {c['season']['year']} season is over.")
    sc = scene()
    _apply_real_rosters(c, sc)
    new_season(c, sc)


def _season_over(c: dict):
    _rollover(c)
    start_next_event(c)


def _real_rosters(sc: dict) -> dict:
    return {n: [x["id"] for x in t["players"][:3]] for n, t in sc["teams"].items() if len(t.get("players") or []) >= 3}


def _apply_real_rosters(c: dict, sc: dict):
    """Real transfers (rosters that changed in the scene data since we last looked) reach every team
    except yours."""
    if sc.get("generated") == c.get("scene_generated"):
        return
    before = c.get("real_rosters") or {}
    now = _real_rosters(sc)
    c["real_rosters"], c["scene_generated"] = now, sc.get("generated")
    p, teams = c["world"]["players"], c["world"]["teams"]
    for tname, t in teams.items():
        real = sc["teams"].get(tname)
        if not t.get("real") or not real or "you" in t["players"] or tname not in now:
            continue
        ids = now[tname]
        if ids == before.get(tname) or ids == t["players"]:
            continue
        for pid in t["players"]:
            p[pid]["team"] = None
        for x in real["players"][:3]:
            if x["id"] not in p:
                p[x["id"]] = {"name": x["name"], "rating": real.get("rating") or 1600, "region": t["region"],
                              "flag": x.get("flag", ""), "team": None}
            if p[x["id"]]["team"] and p[x["id"]]["team"] != tname and p[x["id"]]["team"] in teams:
                continue     # still on another team in this save
            p[x["id"]]["team"] = tname
        t["players"] = [x for x in ids if p[x]["team"] == tname][:3]
        while len(t["players"]) < 3:
            fa = _free_agents(c, t["region"])
            if not fa:
                break
            best = max(fa, key=lambda f: p[f]["rating"])
            p[best]["team"] = tname
            t["players"].append(best)
        news(c, f"Roster update: {tname} are now {', '.join(p[x]['name'] for x in t['players'])}.")


# ---------------------------------------------------------------------------------------------- your series

def current_series(c: dict) -> dict | None:
    ev = c.get("event") or {}
    return next((m for m in ev.get("matches", []) if m["you"] and m["winner"] is None), None)


def series_score(m: dict, team: str) -> tuple[int, int]:
    mine = 0 if m["t1"] == team else 1
    w = sum(1 for g in m["games"] if (g[0] > g[1]) == (mine == 0))
    return w, len(m["games"]) - w


def pro_bot(c: dict, pid: str, bots: list[dict]) -> dict | None:
    """The bot that plays a real player: strength from his rating, style from his profile (or a stable pick)."""
    p = c["world"]["players"][pid]
    installed = {("Kilobyte" if b["name"].startswith("Kilobyte") else b["name"]): b for b in bots
                 if b.get("set") == "v5"}
    names = [n for n in PRO_BOTS if n in installed]
    if not names:
        return None
    style = p.get("style")
    fits = [n for n in names if PRO_BOTS[n] == style] or names
    pick = fits[int(_h("bot:" + pid) * len(fits)) % len(fits)]
    b = installed[pick]
    rank = bot_rank(c, p["rating"])
    return {"path": b["path"], "rank": rank, "style": "native" if pick == "Kilobyte" else "human",
            "display": p["name"], "name": p["name"], "bot": pick}


def next_game(c: dict, bots: list[dict]) -> dict:
    """What to host for your next game: map, your teammates (blue) and the opponents (orange)."""
    m = current_series(c)
    if not m:
        return {"ok": False, "error": "You have no series to play right now."}
    ev = c["event"]
    yours = c["you"]["team"]
    if len(c["world"]["teams"][yours]["players"]) < 3:
        return {"ok": False, "error": "You need two teammates first. Reach out to players or post LFT on the Offers screen."}
    opp = m["t2"] if m["t1"] == yours else m["t1"]
    pool = ev["maps"] or DEFAULT_POOL
    # a different map each game, starting from a stable point in the pool
    start = int(_h(ev["name"] + m["id"]) * len(pool))
    key = pool[(start + len(m["games"])) % len(pool)]
    here = set(present_friends(c))
    mates = [pid for pid in c["world"]["teams"][yours]["players"] if pid != "you"][:2]
    blue = [pro_bot(c, pid, bots) for pid in mates if pid not in here]
    orange = [pro_bot(c, pid, bots) for pid in c["world"]["teams"][opp]["players"]][:3]
    if None in blue + orange:
        return {"ok": False, "error": "Career mode needs RLBot's bots (Ripple, Nexto or Kilobyte). Install them on the Setup page."}
    return {"ok": True, "map": key, "game_mode": "Soccar", "human_team": 0, "blue": blue, "orange": orange,
            "series": m["id"], "game_no": len(m["games"]) + 1, "opponent": opp,
            "friends": [c["world"]["players"][f]["name"] for f in mates if f in here]}


def game_finished(c: dict, series_id: str, score: list[int], ot: bool, stats: dict | None,
                  friend_stats: dict | None = None) -> dict:
    """A game you played ended: score is [your team, opponents] (you are always blue)."""
    m = current_series(c)
    if not m or m["id"] != series_id:
        return {"ok": False, "error": "That series is already over."}
    yours = c["you"]["team"]
    mine = [int(score[0]), int(score[1])]
    if mine[0] == mine[1]:
        return {"ok": False, "error": "The game didn't finish (tied score)."}
    m["games"].append([mine[0], mine[1], bool(ot)] if m["t1"] == yours else [mine[1], mine[0], bool(ot)])
    y = c["you"]
    y["games"] += 1
    won = mine[0] > mine[1]
    y["wins"] += won
    for k in y["stats"]:
        if stats and k in stats:
            y["stats"][k] += int(stats[k])
    # your rating: Elo against the opponents, nudged by your share of your team's points
    p = c["world"]["players"]["you"]
    opp = m["t2"] if m["t1"] == yours else m["t1"]
    e = win_prob(team_rating(c, yours), team_rating(c, opp))
    perf = 0.0
    if stats and stats.get("team_score"):
        perf = (stats.get("score", 0) / max(1, stats["team_score"]) - 1 / 3) * 30
    p["rating"] = round(p["rating"] + 16 * ((1.0 if won else 0.0) - e) + perf, 1)
    for fid, fs in (friend_stats or {}).items():
        f = c["world"]["players"].get(fid)
        if not f or not f.get("friend"):
            continue
        f["games"] = f.get("games", 0) + 1
        f["wins"] = f.get("wins", 0) + won
        for k in f.setdefault("stats", {}):
            f["stats"][k] += int((fs or {}).get(k, 0))
        fperf = 0.0
        if stats and stats.get("team_score"):
            fperf = ((fs or {}).get("score", 0) / max(1, stats["team_score"]) - 1 / 3) * 30
        f["rating"] = round(f["rating"] + 16 * ((1.0 if won else 0.0) - e) + fperf, 1)
    need = m["bo"] // 2 + 1
    w, l = series_score(m, yours)
    if w == need or l == need:
        m["winner"] = yours if w == need else opp
        y["series_won" if w == need else "series_lost"] += 1
        _result_mail(c, w == need, opp, w, l)
        _after_match(c, c["event"], m)
        news(c, f"{yours} {'beat' if w == need else 'lose to'} {opp} {w}-{l} ({m['label']}).")
    _interest_mail(c)
    return {"ok": True, "series_over": m["winner"] is not None, "won": won}


def sim_my_series(c: dict) -> dict:
    m = current_series(c)
    if not m:
        return {"ok": False, "error": "No series to simulate."}
    _sim_series(c, m, random.Random())
    yours = c["you"]["team"]
    w, l = series_score(m, yours)
    _result_mail(c, m["winner"] == yours, m["t2"] if m["t1"] == yours else m["t1"], w, l)
    _after_match(c, c["event"], m)
    y = c["you"]
    y["series_won" if m["winner"] == yours else "series_lost"] += 1
    _interest_mail(c)
    news(c, f"(Simulated) {yours} {'beat' if m['winner'] == yours else 'lose to'} "
            f"{m['t2'] if m['t1'] == yours else m['t1']} {w}-{l}.")
    return {"ok": True}


# ---------------------------------------------------------------------------------------------- views

def _team_view(c: dict, name: str) -> dict:
    t = c["world"]["teams"].get(name)
    if not t:
        return {"name": name}
    p = c["world"]["players"]
    return {"name": name, "region": t["region"], "rating": round(team_rating(c, name)),
            "players": [{"id": x, "name": p[x]["name"], "rating": round(p[x]["rating"]), "you": x == "you",
                         "friend": bool(p[x].get("friend")), "here": bool(p[x].get("here")),
                         "rank": ranks.short(bot_rank(c, p[x]["rating"]))} for x in t["players"]]}


def _path(c: dict) -> list[dict]:
    order = ["hs", "college", "bubble", "pro"]
    been = set(c["you"].get("path") or [c["tier"]])
    now = order.index(c["tier"])
    out = []
    for i, k in enumerate(order):
        state = "now" if i == now else "done" if k in been and i < now else "skipped" if i < now else "next" if i == now + 1 else "later"
        out.append({"key": k, "name": TIER_NAMES[k], "state": state})
    return out


def _interest(c: dict) -> int:
    """How close you are to the next tier, 0-100."""
    r = c["world"]["players"]["you"]["rating"]
    target = {"hs": rating_for_rank(12), "college": rating_for_rank(16)}.get(c["tier"])
    if target is None:
        target = _pro_cut(c, c["you"]["region"])
    return int(max(0, min(100, 50 + (r - target) / 4)))


def _form(ev: dict, team: str, n: int = 5) -> list[str]:
    """Last n series results ("W"/"L"), oldest first."""
    out = [("W" if m["winner"] == team else "L") for m in ev.get("matches", [])
           if m.get("winner") and team in (m["t1"], m["t2"])]
    return out[-n:]


def _standing(c: dict, ev: dict, team: str) -> dict:
    rec = ev.get("records", {}).get(team)
    pos = None
    if ev.get("kind") == "league" and team in ev.get("teams", []):
        pos = _league_table(ev).index(team) + 1
    return {"w": rec[0] if rec else 0, "l": rec[1] if rec else 0, "pos": pos, "form": _form(ev, team)}


def _calendar(c: dict) -> dict:
    """Match days are Thursdays from early September; every one of your series is a week."""
    import datetime as dt
    year = int(c["season"]["year"]) - 1
    d = dt.date(year, 9, 1)
    d += dt.timedelta(days=(3 - d.weekday()) % 7)          # first Thursday
    d += dt.timedelta(weeks=max(0, c.get("week", 1) - 1))
    return {"date": d.strftime("%a · %b ") + str(d.day), "week": c.get("week", 0)}


def _objectives(c: dict, ev: dict) -> list[dict]:
    """The coach's (or org's) goals for this stage of your career, with progress."""
    you = c["you"]["team"]
    out = []
    interest = _interest(c)
    who = {"hs": "College scout interest", "college": "Bubble team interest", "bubble": "Pro org interest"}.get(c["tier"])
    if ev and ev.get("kind") == "league":
        table = _league_table(ev)
        pos = table.index(you) + 1 if you in table else len(table)
        w = ev["records"].get(you, [0, 0, 0])[0]
        target = max(3, round(len(ev.get("rounds", [])) * 0.6))
        out.append({"text": "Make the finals (top 4)", "value": place_text(pos),
                    "pct": 100 if pos <= 4 else max(8, 100 - (pos - 4) * 22), "state": "good" if pos <= 4 else "risk"})
        out.append({"text": f"Win {target} league series", "value": f"{min(w, target)} / {target}",
                    "pct": min(100, round(100 * w / target)), "state": "done" if w >= target else "go"})
    elif ev:
        region = c["you"]["region"]
        pts = c["season"]["points"].get(region, {})
        order = sorted(pts, key=lambda t: -pts[t])
        slots = SLOTS.get(region, 1)
        mine = pts.get(you, 0)
        cut = pts[order[slots - 1]] if len(order) >= slots else 0
        pos = order.index(you) + 1 if you in order else None
        out.append({"text": f"Qualify for the Major (top {slots} in {region})",
                    "value": place_text(pos) if pos else "No points yet",
                    "pct": 100 if pos and pos <= slots else (min(95, round(100 * mine / cut)) if cut else 0),
                    "state": "good" if pos and pos <= slots else "go"})
        out.append({"text": "Earn RLCS points", "value": f"{mine} pts", "pct": min(100, round(100 * mine / max(1, cut or 30))),
                    "state": "go"})
    if who:
        out.append({"text": who, "value": f"{interest}%", "pct": interest, "state": "go"})
    season_titles = [t for t in c["you"].get("titles", []) if t.endswith(f"({c['season']['year']})")]
    out.append({"text": "Win a title this season", "value": "Done" if season_titles else "Not yet",
                "pct": 100 if season_titles else 0, "state": "done" if season_titles else "go"})
    return out[:4]


def view(c: dict) -> dict:
    """Everything the career screens show."""
    ev = c.get("event") or {}
    you = c["you"]
    p = c["world"]["players"]
    region = you["region"]
    pts = c["season"]["points"][region]
    standings = [{"team": t, "points": pts.get(t, 0), "rating": round(team_rating(c, t)), "you": t == you["team"]}
                 for t in _seed(c, region)]
    m = current_series(c)
    series = None
    if m:
        opp = m["t2"] if m["t1"] == you["team"] else m["t1"]
        w, l = series_score(m, you["team"])
        mine_first = m["t1"] == you["team"]
        series = {"id": m["id"], "label": m["label"], "bo": m["bo"], "opponent": _team_view(c, opp),
                  "you_st": _standing(c, ev, you["team"]), "opp_st": _standing(c, ev, opp),
                  "wins": w, "losses": l, "game_no": len(m["games"]) + 1,
                  "games": [g if mine_first else [g[1], g[0], g[2]] for g in m["games"]]}   # your score first
    rec = ev.get("records", {})
    sch = c.get("school")
    return {
        "exists": True,
        "tier": c["tier"], "tier_name": TIER_NAMES[c["tier"]], "path": _path(c), "interest": _interest(c),
        "difficulty": difficulty(c),
        "difficulties": [{"key": k, "name": v[0], "text": DIFFICULTY_TEXT[k]} for k, v in DIFFICULTIES.items()],
        "school": {k: sch[k] for k in ("name", "league", "year", "split", "years", "tier")} if sch else None,
        "player": {"name": p["you"]["name"], "rating": round(p["you"]["rating"]), "rank": ranks.name(bot_rank(c, p["you"]["rating"])),
                   "region": region, "region_name": REGION_NAMES[region], **{k: you[k] for k in
                   ("games", "wins", "series_won", "series_lost", "stats", "titles")}},
        "team": _team_view(c, you["team"]),
        "friends": [{"id": f, "name": p[f]["name"], "rating": round(p[f]["rating"]), "here": bool(p[f].get("here")),
                     "rank": ranks.name(bot_rank(c, p[f]["rating"])), "games": p[f].get("games", 0),
                     "wins": p[f].get("wins", 0), "stats": p[f].get("stats", {})} for f in friends(c)],
        "max_friends": MAX_FRIENDS,
        "season": {"label": c["season"]["label"], "year": c["season"]["year"], "idx": c["season"]["idx"],
                   "schedule": [{"name": e["name"], "kind": e["kind"], "state": "done" if i < c["season"]["idx"] else
                                 ("live" if i == c["season"]["idx"] else "next")}
                                for i, e in enumerate(c["season"]["schedule"])]},
        "event": {"name": ev.get("name"), "kind": ev.get("kind"), "stage": ev.get("stage"), "round": ev.get("round"),
                  "location": ev.get("location"), "maps": [maps.label(k) for k in ev.get("maps", [])],
                  "in_event": you["team"] in ev.get("teams", []) or bool(ev.get("qualifier") and you["team"] in ev["qualifier"]["alive"]),
                  "records": [{"team": t, "w": r[0], "l": r[1], "you": t == you["team"]} for t, r in
                              (sorted(rec.items(), key=lambda kv: (-kv[1][0], kv[1][1])) if ev.get("kind") != "league"
                               else [(t, rec[t]) for t in _league_table(ev)])],
                  "matches": [{k: mm[k] for k in ("id", "label", "t1", "t2", "bo", "games", "winner", "you")}
                              for mm in ev.get("matches", [])][-40:]} if ev else None,
        "series": series, "offers": c["offers"], "news": c["news"][:30], "history": c["history"][-20:],
        "inbox": c.get("inbox", [])[:40], "unread": sum(1 for x in c.get("inbox", []) if not x["read"]),
        "coach": _coach(c), "objectives": _objectives(c, ev), "calendar": _calendar(c),
        "round": {"n": ev.get("round"), "of": len(ev.get("rounds", []))} if ev and ev.get("kind") == "league" else None,
        "standings": standings[:16], "source": c.get("source"), "last_event": c.get("last_event"),
        "outreach": {"sent": c.get("outreach", [])[-8:], "candidates": outreach_candidates(c)
                     if c["tier"] != "hs" else [], "can_fill": c["tier"] == "bubble" and
                     not c["world"]["teams"].get(you["team"], {}).get("real") and
                     len(c["world"]["teams"].get(you["team"], {}).get("players", [])) < 3},
    }
