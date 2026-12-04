"""Fictional high school and college leagues for career mode.

Every school, conference and player here is made up. Real school names, mascots and colours are trademarks the
schools license, so none are used. (The bubble and pro tiers use real teams and players from the scene feed.)
"""
from __future__ import annotations

import random

TOWNS = ["Ridgeview", "Lakeshore", "Northfield", "Pine Hollow", "Silver Creek", "Westbrook", "Stonegate", "Maple Bay",
         "Highcrest", "Redwater", "Fairhaven", "Ironwood", "Eastvale", "Brightmoor", "Cobalt Springs", "Harbor Point",
         "Falcon Ridge", "Sunmeadow", "Granite Hills", "Bluewater", "Ashford", "Crestline", "Oakmont", "Riverbend",
         "Summit Valley", "Kingsport", "Willow Glen", "Elmstead", "Copperfield", "Thornbury", "Glenhaven", "Starling"]
MASCOTS = ["Hawks", "Wolves", "Comets", "Titans", "Foxes", "Rockets", "Storm", "Vipers", "Owls", "Lynx", "Ravens",
           "Mustangs", "Bolts", "Phantoms", "Sharks", "Pioneers", "Spartans", "Coyotes", "Jets", "Hornets"]
COLLEGE_KINDS = ["{town} State", "{town} Tech", "University of {town}", "{town} College", "{town} Polytechnic",
                 "{town} A&M"]
HS_LEAGUES = ["Metro Varsity League", "Tri-County Esports League", "Valley Scholastic League",
              "Lakes Conference", "Capital Varsity Series"]
COLLEGE_LEAGUES = ["Collegiate Rocket Conference", "Great Plains Esports Conference", "Coastal Collegiate League",
                   "Summit Esports Conference", "Heartland Collegiate Series"]

TAG_A = ["Vex", "Nova", "Kai", "Drift", "Zeph", "Rook", "Blitz", "Juno", "Pixel", "Echo", "Frost", "Sly", "Mako",
         "Onyx", "Rift", "Taz", "Vale", "Wren", "Ziggy", "Koda", "Lumen", "Arc", "Dash", "Fable", "Glint", "Hex",
         "Ion", "Jolt", "Kite", "Loop", "Moxie", "Nim", "Orbit", "Pulse", "Quill", "Rally", "Spark", "Tempo", "Volt",
         "Whiz", "Yeti", "Zest", "Bounce", "Cinder", "Dynamo", "Ember", "Flux", "Grit", "Halo", "Indy"]
TAG_B = ["", "", "", "rl", "x", "_", "07", "TV", "z", "99", "ii", "o", "21", "GG", "y"]

# bot rank ranges (ranks.py index) for each tier's teams
TIER_RANKS = {"hs": (8, 12), "college": (12, 16)}


def school_name(rng: random.Random, tier: str, used: set) -> str:
    while True:
        town = rng.choice(TOWNS)
        if tier == "hs":
            n = f"{town} High {rng.choice(MASCOTS)}"
        else:
            n = rng.choice(COLLEGE_KINDS).format(town=town)
        if n not in used:
            used.add(n)
            return n


def gamertag(rng: random.Random, used: set) -> str:
    while True:
        t = rng.choice(TAG_A) + rng.choice(TAG_B)
        if t.lower() not in used:
            used.add(t.lower())
            return t


def league_name(rng: random.Random, tier: str) -> str:
    return rng.choice(HS_LEAGUES if tier == "hs" else COLLEGE_LEAGUES)
