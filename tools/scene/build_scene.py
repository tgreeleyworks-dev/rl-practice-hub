"""Builds scene/scene.json: the real RLCS scene (events, rosters, results, team and player ratings) for career mode.

Source: Liquipedia (https://liquipedia.net/rocketleague), CC-BY-SA 3.0. Only the MediaWiki "query" API is used
(page wikitext, 50 pages a request, one request every 2.5 s, gzip, identifying User-Agent), as Liquipedia's
API terms ask. A GitHub Action runs this once a day and commits the result; every copy of the app downloads that
one file, so players never hit Liquipedia themselves.

    python tools/scene/build_scene.py [--season 2026] [--out scene/scene.json]
"""
from __future__ import annotations

import argparse
import datetime as dt
import gzip
import json
import math
import re
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path

API = "https://liquipedia.net/rocketleague/api.php"
UA = "RLPracticeHub-scene/1.0 (https://github.com/tgreeleyworks-dev/rl-practice-hub)"
SERIES = "Rocket League Championship Series"
REGIONS = {
    "Europe": "EU", "North America": "NA", "Oceania": "OCE", "South America": "SAM",
    "Middle East and North Africa": "MENA", "Asia-Pacific": "APAC", "Sub-Saharan Africa": "SSA",
}
_last = 0.0


def api(**params) -> dict:
    global _last
    wait = 2.5 - (time.time() - _last)
    if wait > 0:
        time.sleep(wait)
    params.update(format="json", formatversion="2")
    req = urllib.request.Request(API + "?" + urllib.parse.urlencode(params),
                                 headers={"User-Agent": UA, "Accept-Encoding": "gzip"})
    for attempt in range(4):
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                raw = r.read()
                if r.headers.get("Content-Encoding") == "gzip":
                    raw = gzip.decompress(raw)
            _last = time.time()
            return json.loads(raw)
        except Exception as e:      # noqa: BLE001
            _last = time.time()
            if attempt == 3:
                raise
            print(f"  retry after {e}", file=sys.stderr)
            time.sleep(10 * (attempt + 1))
    return {}


def list_pages(prefix: str) -> list[str]:
    out, cont = [], None
    while True:
        p = dict(action="query", list="allpages", apprefix=prefix, aplimit="500", apfilterredir="nonredirects")
        if cont:
            p["apcontinue"] = cont
        r = api(**p)
        out += [x["title"] for x in r.get("query", {}).get("allpages", [])]
        cont = r.get("continue", {}).get("apcontinue")
        if not cont:
            return out


def wikitext(titles: list[str]) -> dict[str, str]:
    out = {}
    for i in range(0, len(titles), 50):
        r = api(action="query", prop="revisions", rvprop="content", rvslots="main", titles="|".join(titles[i:i + 50]))
        for p in r.get("query", {}).get("pages", []):
            revs = p.get("revisions") or []
            if revs:
                out[p["title"]] = revs[0]["slots"]["main"]["content"]
    return out


# ---- wikitext templates -------------------------------------------------------------------------------------

def templates(text: str, name: str):
    """Yields the body of every {{name ...}} (balanced), name matched case-insensitively and exactly."""
    pat = re.compile(r"\{\{\s*" + re.escape(name) + r"\s*(?=[|}\n])", re.I)
    for m in pat.finditer(text):
        depth, i = 0, m.start()
        while i < len(text) - 1:
            two = text[i:i + 2]
            if two == "{{":
                depth += 1
                i += 2
            elif two == "}}":
                depth -= 1
                i += 2
                if depth == 0:
                    yield text[m.end():i - 2]
                    break
            else:
                i += 1


def params(body: str) -> tuple[list[str], dict[str, str]]:
    """Splits a template body at top-level pipes into positional and named parameters."""
    parts, depth, cur, i = [], 0, [], 0
    while i < len(body):
        two = body[i:i + 2]
        if two in ("{{", "[["):
            depth += 1
            cur.append(two)
            i += 2
        elif two in ("}}", "]]"):
            depth -= 1
            cur.append(two)
            i += 2
        elif body[i] == "|" and depth == 0:
            parts.append("".join(cur))
            cur = []
            i += 1
        else:
            cur.append(body[i])
            i += 1
    parts.append("".join(cur))
    pos, named = [], {}
    for p in parts[1:] if parts and not parts[0].strip() else parts:
        if "=" in p and not p.lstrip().startswith("{{"):
            k, v = p.split("=", 1)
            named[k.strip()] = v.strip()
        else:
            pos.append(p.strip())
    return pos, named


def clean(s: str) -> str:
    s = re.sub(r"<!--.*?-->", "", s or "", flags=re.S)
    s = re.sub(r"<ref[^>]*/>|<ref.*?</ref>", "", s, flags=re.S)
    s = re.sub(r"\[\[(?:[^|\]]*\|)?([^\]]*)\]\]", r"\1", s)
    s = re.sub(r"\{\{[^{}]*\}\}", "", s)
    return re.sub(r"\s+", " ", s).strip()


def date(s: str) -> str | None:
    s = clean(s)
    for fmt, n in (("%Y-%m-%d", 10), ("%B %d, %Y", None)):
        try:
            txt = s[:n] if n else re.split(r"\s+-\s+", s)[0]
            return dt.datetime.strptime(txt, fmt).date().isoformat()
        except ValueError:
            pass
    return None


# ---- event pages --------------------------------------------------------------------------------------------

def classify(title: str) -> dict | None:
    if title.count("/") == 1:          # the season's own page is its World Championship
        return {"kind": "worlds", "region": None, "event": title}
    rest = title.split("/", 2)[2]
    if re.search(r"(^|/)(1v1|2v2|Rankings|Additional Content|Showmatch)(/|$)", rest):
        return None
    region = next((code for name, code in REGIONS.items() if f"/{name}/" in f"/{rest}/"), None)
    if "Last Chance Qualifier" in rest:
        kind = "lcq"
    elif "/Open" in rest:
        kind = "open"
    elif "World Championship" in rest or rest.startswith("Worlds"):
        kind = "worlds"
    elif "Kick" in rest:
        kind = "kickoff"
    elif "Major" in rest:
        kind = "major"
    else:
        kind = "other"
    # the event a sub-stage page ("…/Open 2/Swiss Group A") belongs to
    parts = rest.split("/")
    depth = {"open": 3, "lcq": 2}.get(kind, 1)
    event = "/".join(title.split("/")[:2] + parts[:depth])
    return {"kind": kind, "region": region, "event": event}


def parse_page(title: str, text: str, info: dict, events: dict, matches: list):
    ev = events.setdefault(info["event"], {"id": info["event"], "kind": info["kind"], "region": info["region"],
                                           "name": None, "start": None, "end": None, "maps": [], "teams": {}})
    for body in templates(text, "Infobox league"):
        _, kv = params(body)
        if title == info["event"]:
            ev["name"] = clean(kv.get("name", "")) or ev["name"]
            ev["start"] = date(kv.get("sdate", "") or kv.get("date", ""))
            ev["end"] = date(kv.get("edate", "") or kv.get("date", "")) or ev["start"]
            ev["tier"] = kv.get("liquipediatier")
            ev["lan"] = kv.get("type", "").lower() == "offline"
            ev["location"] = ", ".join(x for x in (clean(kv.get("city", "")), clean(kv.get("country", ""))) if x)
            ev["prize_usd"] = int(re.sub(r"\D", "", kv.get("prizepoolusd", "")) or 0)
            ev["maps"] = [clean(kv[k]) for k in sorted(kv, key=lambda k: int(k[3:]) if k[3:].isdigit() else 99)
                          if re.fullmatch(r"map\d+", k) and clean(kv[k])]
    for body in templates(text, "TeamCard"):
        _, kv = params(body)
        team = clean(kv.get("team", ""))
        if not team or team.upper() == "TBD":
            continue
        players = []
        for k in ("p1", "p2", "p3"):
            if clean(kv.get(k, "")):
                players.append({"id": clean(kv.get(k + "link", "")) or clean(kv[k]), "name": clean(kv[k]),
                                "flag": clean(kv.get(k + "flag", ""))})
        sub = [{"id": clean(kv.get(k + "link", "")) or clean(kv[k]), "name": clean(kv[k])}
               for k in ("s4", "s5") if clean(kv.get(k, ""))]
        ev["teams"][team] = {"players": players, "subs": sub, "coach": clean(kv.get("c", ""))}
    # newer pages: {{TeamParticipants |{{Opponent|Team |players={{Persons |{{Person|id|link=..}} ...}} }} }}
    for body in templates(text, "Opponent"):
        pos, kv = params(body)
        team = clean(pos[0]) if pos else ""
        if not team or team.upper() == "TBD" or "players" not in kv:
            continue
        players, sub, coach = [], [], ""
        for pb in templates(kv["players"], "Person"):
            ppos, pkv = params(pb)
            if not ppos:
                continue
            p = {"id": clean(pkv.get("link", "")) or clean(ppos[0]), "name": clean(ppos[0]),
                 "flag": clean(pkv.get("flag", ""))}
            if pkv.get("type") == "staff" or "coach" in pkv.get("role", "").lower():
                coach = coach or p["name"]
            elif pkv.get("role", "").lower() in ("sub", "substitute") or len(players) >= 3:
                sub.append({"id": p["id"], "name": p["name"]})
            else:
                players.append(p)
        if players:
            ev["teams"][team] = {"players": players, "subs": sub, "coach": coach}
    for body in templates(text, "Match"):
        _, kv = params(body)
        opp = []
        for k in ("opponent1", "opponent2"):
            t = next(templates(kv.get(k, ""), "TeamOpponent"), None)
            if t is None:
                break
            pos, tkv = params(t)
            opp.append((clean(pos[0]) if pos else clean(tkv.get("1", "")), tkv.get("score", "")))
        if len(opp) < 2 or not opp[0][0] or not opp[1][0] or "TBD" in (opp[0][0], opp[1][0]):
            continue
        games = []
        for k in sorted((k for k in kv if re.fullmatch(r"map\d+", k)), key=lambda k: int(k[3:])):
            m = next(templates(kv[k], "Map"), None)
            if m is None:
                continue
            _, mk = params(m)
            if mk.get("score1", "").isdigit() and mk.get("score2", "").isdigit():
                games.append({"map": clean(mk.get("map", "")), "s1": int(mk["score1"]), "s2": int(mk["score2"]),
                              "ot": mk.get("ot", "").lower() == "true"})
        s1 = sum(g["s1"] > g["s2"] for g in games) if games else (int(opp[0][1]) if opp[0][1].isdigit() else None)
        s2 = sum(g["s2"] > g["s1"] for g in games) if games else (int(opp[1][1]) if opp[1][1].isdigit() else None)
        if s1 is None or s2 is None or s1 == s2 == 0:
            continue
        matches.append({"event": info["event"], "date": date(kv.get("date", "")) or ev["start"],
                        "t1": opp[0][0], "t2": opp[1][0], "s1": s1, "s2": s2, "games": games})


# ---- ratings ------------------------------------------------------------------------------------------------

def elo(matches: list[dict], events: dict) -> dict[str, float]:
    """Game-level Elo over every result in date order. Internationals carry more weight than opens, so
    cross-region strength comes from Majors/Worlds."""
    r: dict[str, float] = {}
    n: dict[str, int] = {}
    for m in sorted(matches, key=lambda m: m["date"] or ""):
        kind = events.get(m["event"], {}).get("kind")
        k = 40 if kind in ("major", "worlds", "kickoff") else 24
        games = m["games"] or [{"s1": 1, "s2": 0}] * m["s1"] + [{"s1": 0, "s2": 1}] * m["s2"]
        for g in games:
            a, b = r.setdefault(m["t1"], 1500.0), r.setdefault(m["t2"], 1500.0)
            exp = 1 / (1 + 10 ** ((b - a) / 400))
            won = 1.0 if g["s1"] > g["s2"] else 0.0
            # new teams move faster until they have a few games
            ka = k * (2 if n.get(m["t1"], 0) < 10 else 1)
            kb = k * (2 if n.get(m["t2"], 0) < 10 else 1)
            r[m["t1"]] = a + ka * (won - exp)
            r[m["t2"]] = b - kb * (won - exp)
            n[m["t1"]] = n.get(m["t1"], 0) + 1
            n[m["t2"]] = n.get(m["t2"], 0) + 1
    return {t: round(v, 1) for t, v in r.items() if n.get(t, 0) >= 3}


MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October",
          "November", "December"]


def transfers(since: str) -> list[dict]:
    """Every transfer on Liquipedia's monthly Player Transfers pages from `since` (YYYY-MM-DD) to now.
    {{Transfer Row|date=..|team1=<from>|team2=<to>|name=..|link=..|name2=..|...}}"""
    start = dt.date.fromisoformat(since[:10]).replace(day=1)
    today = dt.date.today()
    titles, d = [], start
    while d <= today:
        titles.append(f"Player Transfers/{d.year}/{MONTHS[d.month - 1]}")
        d = (d.replace(day=28) + dt.timedelta(days=4)).replace(day=1)
    out = []
    for title, text in wikitext(titles).items():
        for body in templates(text, "Transfer Row"):
            _, kv = params(body)
            day = date(kv.get("date", ""))
            if not day or day < since[:10]:
                continue
            role = (kv.get("role1", "") + kv.get("role2", "")).lower()
            if any(r in role for r in ("coach", "analyst", "manager", "caster", "streamer")):
                continue
            names = []
            for i in ("", "2", "3", "4", "5"):
                n = clean(kv.get("name" + i, ""))
                if n:
                    names.append({"id": clean(kv.get("link" + i, "")) or n, "name": n, "flag": clean(kv.get("flag" + i, ""))})
            frm, to = clean(kv.get("team1", "")), clean(kv.get("team2", ""))
            if names and (frm or to):
                # role2=Inactive / Substitute on the new team: not part of the active three
                inactive = any(r in kv.get("role2", "").lower() for r in ("inactive", "sub", "loan"))
                out.append({"date": day, "from": frm, "to": "" if inactive else to, "players": names})
    out.sort(key=lambda t: t["date"])
    return out


def key(s: str) -> str:
    """Name key for matching transfers to rosters: 'Atow.' == 'atow', 'Team Vitality' == 'team vitality'."""
    return re.sub(r"[\W_]", "", s.casefold())


def team_lookup(teams: dict):
    """Transfer rows name teams by full name or by Liquipedia's short template id ('spacestation', 'vp').
    Full name first, then a unique prefix ('spacestation' -> Spacestation Gaming) or initials ('vp' -> Virtus.pro)."""
    full = {key(n): n for n in teams if key(n)}
    played = [n for n, t in teams.items() if t["events"]]

    def find(name: str):
        k = key(name)
        if not k or k in ("tbd", "tba", "none", "retired", "freeagent", "unknown"):
            return None
        if k in full:
            return full[k]
        hits = [n for n in played if len(k) >= 4 and key(n).startswith(k)] or                [n for n in played if len(k) >= 2 and "".join(w[0] for w in re.findall(r"\w+", n.casefold())) == k]
        return hits[0] if len(hits) == 1 else None
    return full, find


def apply_transfers(teams: dict, moves: list[dict], ev_end: dict):
    """Bring every team from its last event roster up to today. Teams that only appear in transfers (new orgs)
    are added, taking the region most of their players came from. Each team gets a status:
    active (3+ players), rebuilding (1-2), inactive (none). Players released and not signed since are free agents."""
    by_key, find = team_lookup(teams)
    home = {}   # player key -> region of the team they last played an event for
    for t in teams.values():
        for p in t["players"]:
            home[key(p["id"])] = home[key(p["name"])] = t["region"]
    rosters = {n: [dict(p) for p in t["players"]] for n, t in teams.items()}
    since = {n: ev_end.get(t["last_event"], "") for n, t in teams.items()}
    touched, latest, resolved = set(), {}, []
    for mv in moves:
        ids = {key(p["id"]) for p in mv["players"]} | {key(p["name"]) for p in mv["players"]}
        frm, to = find(mv["from"]), find(mv["to"])
        if key(mv["to"]) not in ("", "tbd", "tba", "none", "retired", "freeagent", "unknown") and not to:   # a new org (or one with no event this season yet)
            regions = [home.get(key(p["id"])) or home.get(key(p["name"])) for p in mv["players"]]
            regions = [r for r in regions if r] or [None]
            to = mv["to"]
            teams[to] = {"name": to, "region": max(set(regions), key=regions.count), "events": 0, "players": [],
                         "subs": [], "coach": None, "last_event": None, "new_org": True}
            by_key[key(to)], rosters[to], since[to] = to, [], ""   # find() checks by_key first
        resolved.append((mv["date"], frm, to))
        for p in mv["players"]:
            latest[key(p["id"])] = (mv["date"], to or "", p, teams[frm]["region"] if frm else None)
        if frm and mv["date"] > since[frm]:
            before = len(rosters[frm])
            rosters[frm] = [p for p in rosters[frm] if key(p["id"]) not in ids and key(p["name"]) not in ids]
            if len(rosters[frm]) != before:
                touched.add(frm)
        if to and mv["date"] > since[to]:
            have = {key(q["id"]) for q in rosters[to]}
            for p in mv["players"]:
                if key(p["id"]) not in have:
                    rosters[to].append(dict(p))
                    touched.add(to)
    for name, t in teams.items():
        if name in touched:
            roster = rosters[name]
            t["players"] = roster[-3:] if len(roster) > 3 else roster   # newest signings make the active three
            t["roster_changed"] = True
        mine = [d for d, f, to in resolved if name in (f, to) and d > since[name]]
        t["roster_as_of"] = max([since[name]] + mine)
    # a player listed by two teams (an org renamed, or a move Liquipedia only shows on one side) plays for the
    # one with the newest roster
    owner = {}
    for name, t in teams.items():
        for p in t["players"]:
            k = key(p["id"])
            if k not in owner or t["roster_as_of"] > teams[owner[k]]["roster_as_of"]:
                owner[k] = name
    for name, t in teams.items():
        kept = [p for p in t["players"] if owner[key(p["id"])] == name]
        if len(kept) != len(t["players"]):
            t["players"], t["roster_changed"] = kept, True
        n = len(t["players"])
        t["status"] = "active" if n >= 3 else "rebuilding" if n else "inactive"
    signed = {key(p["id"]) for t in teams.values() for p in t["players"]}
    return [{"id": p["id"], "name": p["name"], "flag": p["flag"], "region": region, "since": day}
            for k, (day, to, p, region) in latest.items() if not to and k not in signed]


def build(season: int) -> dict:
    prefix = f"{SERIES}/{season}/"
    titles = [f"{SERIES}/{season}"] + [t for t in list_pages(prefix.replace(" ", "_")) if classify(t)]
    print(f"{len(titles)} pages for {season}", file=sys.stderr)
    texts = wikitext(titles)
    events, matches = {}, []
    for t in sorted(texts):
        parse_page(t, texts[t], classify(t), events, matches)
    events = {k: v for k, v in events.items() if v["name"] and (v["teams"] or v["start"])}
    ratings = elo(matches, events)

    # latest roster per team = the last event it played (by event start)
    teams: dict[str, dict] = {}
    for ev in sorted(events.values(), key=lambda e: e["start"] or ""):
        for name, card in ev["teams"].items():
            t = teams.setdefault(name, {"name": name, "region": None, "events": 0})
            t.update(players=card["players"], subs=card["subs"], coach=card["coach"], last_event=ev["id"])
            t["events"] += 1
            if ev["region"] and ev["kind"] in ("open", "lcq"):
                t["region"] = ev["region"]
    # rosters as of today: each team's last event roster, then every transfer announced after that event
    ev_end = {e["id"]: (e["end"] or e["start"] or "") for e in events.values()}
    first = min((d for d in ev_end.values() if d), default=f"{season}-01-01")
    moves = transfers(first)
    # a player's strength = his last team's rating; a reshuffled team is rated by the players it has now
    strength = {}
    for name, t in teams.items():
        for p in t["players"]:
            if ratings.get(name):
                strength[key(p["id"])] = ratings[name]
    free_agents = apply_transfers(teams, moves, ev_end)
    for name, t in teams.items():
        t["rating"] = ratings.get(name)
        if t.get("roster_changed") and t["players"]:
            known = [strength[key(p["id"])] for p in t["players"] if key(p["id"]) in strength]
            if known:   # unknown signings count a little below the known ones
                guess = (sum(known) + (len(t["players"]) - len(known)) * (min(known) - 60)) / len(t["players"])
                t["event_rating"], t["rating"] = t["rating"], round(guess, 1)
    players = {}
    for t in teams.values():
        for p in t["players"]:
            players[p["id"]] = {"name": p["name"], "team": t["name"], "region": t["region"], "flag": p["flag"],
                                "rating": t["rating"]}
    for ev in events.values():
        ev["teams"] = sorted(ev["teams"])
    return {
        "season": season,
        "generated": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
        "source": "Liquipedia (liquipedia.net/rocketleague), CC-BY-SA 3.0",
        "regions": REGIONS,
        "events": sorted(events.values(), key=lambda e: (e["start"] or "9999", e["id"])),
        "teams": dict(sorted(teams.items(), key=lambda kv: -(kv[1]["rating"] or 0))),
        "players": players,
        "matches": sorted(matches, key=lambda m: (m["date"] or "", m["event"])),
        "transfers": moves[-300:],
        "free_agents": free_agents,
    }


def current_season() -> int:
    """The newest RLCS season with pages (a new season's pages appear before it starts)."""
    year = dt.date.today().year
    for y in (year + 1, year, year - 1):
        if list_pages(f"{SERIES}/{y}/".replace(" ", "_")):
            return y
    return year


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--season", type=int)
    ap.add_argument("--out", default=str(Path(__file__).resolve().parents[2] / "scene" / "scene.json"))
    a = ap.parse_args()
    scene = build(a.season or current_season())
    out = Path(a.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(scene, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"season {scene['season']}: {len(scene['events'])} events, {len(scene['teams'])} teams, "
          f"{len(scene['players'])} players, {len(scene['matches'])} series -> {out}", file=sys.stderr)


if __name__ == "__main__":
    main()
