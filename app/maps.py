"""Game modes and maps for the match the bots join.

The RLBot server hands bots the field layout (boost pads, goals) from the match config we send, so the
mode and map here must match what was hosted in Rocket Plugin. A wrong mode can crash a bot (Swishy) and,
since RLBot holds the kickoff until every bot is ready, freeze the game before the ball drops.
"""
import re

try:
    from rlbot.utils.maps import GAME_MAP_TO_UPK as UPK, STANDARD_MAPS
except Exception:     # classic env: only the names are needed there
    UPK, STANDARD_MAPS = {"DFHStadium": "Stadium_P"}, ["DFHStadium"]

# id, label, v4 (classic RLBot) name, coaching report supported (standard soccar field)
MODES = [
    ("Soccar", "Soccar", "Soccer", True),
    ("Hoops", "Hoops", "Hoops", False),
    ("Snowday", "Snow Day", "Hockey", True),
    ("Dropshot", "Dropshot", "Dropshot", False),
    ("Heatseeker", "Heatseeker", "Heatseeker", True),
    ("Rumble", "Rumble", "Rumble", True),
    ("Gridiron", "Gridiron", "Gridiron", False),
]
# bot tags that mean "made for this mode"
TAGS = {"Hoops": ["hoops"], "Dropshot": ["dropshot"], "Snowday": ["snowday", "hockey", "snow day"],
        "Heatseeker": ["heatseeker"], "Rumble": ["rumble"], "Gridiron": ["gridiron"]}
# different field: Soccar bots can't play these, so only bots made for the mode are offered
STRICT = {"Hoops", "Dropshot"}


def bot_allowed(mode: str, tags) -> bool:
    if mode not in STRICT:
        return True
    tags = {str(t).strip().lower() for t in (tags or [])}
    return bool(tags & set(TAGS.get(mode, [])))


SPECIAL = {
    "Hoops": ["Hoops_DunkHouse", "Hoops_TheBlock"],
    "Dropshot": ["DropShot_Core707"],
    "Knockout": ["Quadron", "Calavera", "Carbon"],
}
DEFAULT_MAP = {"Soccar": "DFHStadium", "Snowday": "DFHStadium_Snowy", "Heatseeker": "DFHStadium",
               "Rumble": "DFHStadium", "Gridiron": "ChampionsField_NFL", "Hoops": "Hoops_DunkHouse",
               "Dropshot": "DropShot_Core707", "Knockout": "Quadron"}
# maps classic (v4) RLBot knows
V4_MAPS = set("""DFHStadium Mannfield ChampionsField UrbanCentral BeckwithPark UtopiaColiseum Wasteland NeoTokyo
AquaDome StarbaseArc Farmstead SaltyShores DFHStadium_Stormy DFHStadium_Day Mannfield_Stormy Mannfield_Night
ChampionsField_Day BeckwithPark_Stormy BeckwithPark_Midnight UrbanCentral_Night UrbanCentral_Dawn
UtopiaColiseum_Dusk DFHStadium_Snowy Mannfield_Snowy UtopiaColiseum_Snowy Badlands Badlands_Night TokyoUnderpass
Arctagon Pillars Cosmic DoubleGoal Octagon Underpass UtopiaRetro Hoops_DunkHouse DropShot_Core707
ThrowbackStadium ForbiddenTemple RivalsArena Farmstead_Night SaltyShores_Night NeonFields DFHStadium_Circuit
DeadeyeCanyon StarbaseArc_Aftermath Wasteland_Night ForbiddenTemple_Day UrbanCentral_Haunted ChampionsField_NFL
ThrowbackStadium_Snowy Basin Corridor Loophole Galleon GalleonRetro Hourglass Barricade Colossus
BeckwithPark_Snowy NeoTokyo_Comic UtopiaColiseum_Gilded SovereignHeights Hoops_TheBlock Farmstead_Spooky
ChampionsField_NikeFC ForbiddenTemple_FireAndIce DeadeyeCanyon_Oasis EstadioVida_Dusk Mannfield_Dusk
Farmstead_Pitched Farmstead_Upsidedown Wasteland_Pitched Neotokyo_Hacked""".split())

def label(key: str) -> str:
    """'DFHStadium_Snowy' -> 'DFH Stadium (Snowy)'."""
    def words(s):
        s = s.replace("Neotokyo", "NeoTokyo")
        return re.sub(r"(?<=[a-z])(?=[A-Z])|(?<=[A-Z])(?=[A-Z][a-z])", " ", s)
    base, _, var = key.partition("_")
    if base in ("Hoops", "DropShot"):
        return words(var)
    return words(base) + (f" ({words(var)})" if var else "")


def modes() -> list[dict]:
    special_all = {m for v in SPECIAL.values() for m in v}
    field = [k for k in UPK if k not in special_all]
    std = [k for k in STANDARD_MAPS if k in UPK]
    other = [k for k in field if k not in std]
    out = []
    for mid, lab, v4, reports in MODES:
        if mid in SPECIAL:
            groups = [{"label": lab, "maps": SPECIAL[mid]}]
        else:
            groups = [{"label": "Standard arenas", "maps": std}, {"label": "Rocket Labs & other", "maps": other}]
        out.append({"id": mid, "label": lab, "default": DEFAULT_MAP[mid], "reports": reports, "classic": v4 is not None,
                    "tags": TAGS.get(mid, []), "strict": mid in STRICT,
                    "groups": [{"label": g["label"], "maps": [{"key": k, "label": label(k)} for k in g["maps"]]}
                               for g in groups]})
    return out


def resolve(mode: str | None, map_key: str | None) -> tuple[str, str, str]:
    """-> (mode, map key, map upk), falling back to the mode's default map."""
    ids = [m[0] for m in MODES]
    mode = mode if mode in ids else "Soccar"
    allowed = SPECIAL.get(mode) or [k for k in UPK if k not in {m for v in SPECIAL.values() for m in v}]
    key = map_key if map_key in allowed and map_key in UPK else DEFAULT_MAP[mode]
    return mode, key, UPK.get(key, "Stadium_P")


def reports_supported(mode: str) -> bool:
    return next((m[3] for m in MODES if m[0] == mode), False)


def classic(mode: str, map_key: str) -> tuple[str | None, str]:
    """(v4 game_mode, v4 game_map) for classic bots; game_mode None = unsupported."""
    v4 = next((m[2] for m in MODES if m[0] == mode), "Soccer")
    key = map_key if map_key in V4_MAPS else DEFAULT_MAP.get(mode, "DFHStadium")
    if key not in V4_MAPS:
        key = "DFHStadium"
    return v4, key
