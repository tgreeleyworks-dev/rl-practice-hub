# Career mode: design

A free, realistic Rocket League career that follows the real RLCS scene and keeps updating.

## What you do

1. **Create your player:** a name, a region (EU, NA, OCE, SAM, MENA, APAC or SSA) and a playstyle.
2. **Start as a nobody** in the real season's calendar. You enter the regional Open qualifiers with two bot teammates, or with friends who join your LAN match.
3. **Play your series in your own game.** The app hosts the right map on the event's real map pool and spawns the opponents as bots tuned to that real team's strength. Results come from the app's match recorder, so you don't have to type in scores.
4. **The rest of the world keeps playing.** Every other series in the bracket is simulated from team ratings, and the standings, the Open points and qualification for the Majors and Worlds move just like the real thing.
5. **Get noticed.** Strong results bring offers. You start with amateur and lower-tier teams, then real organizations. A signing replaces one of that team's real players in your save, and they drop to free agency.
6. **Climb:** Opens, then a Major, then the LCQ or Worlds. Then the next season starts with the new real rosters.

## Live data (done: `tools/scene/build_scene.py`)

- **Source:** Liquipedia, read through the MediaWiki query API (page text only, 50 pages a request, at least 2.5 s apart, with an identifying User-Agent). The content is CC-BY-SA, so the app credits Liquipedia wherever the data appears.
- **Update cycle:** a GitHub Action (`.github/workflows/scene.yml`) rebuilds `scene/scene.json` daily and commits it only if something changed. The app downloads that one file, so players never call Liquipedia.
- **Contents:**
  - Every event of the season: Opens per region, Majors, LCQs, Worlds, with dates, map pool and location.
  - Each event's teams and rosters.
  - Every series with its game scores, maps and overtimes.
  - Team Elo computed per game, where internationals count more.
  - Each team's latest roster, and each player's team and rating.
- **Season switch:** the builder moves to a new season as soon as Liquipedia has pages for it.

## Ratings and difficulty

- Team Elo maps to bot difficulty: the existing bots across the app's rank range (`ranks.py`). The top pros use the strongest bot available.
- Your own rating moves with your recorded results and the stats from the recorder: goals, saves, shots and boost.
- **To tune next:** weaker regions are inflated because they rarely play internationally. The fix is to calibrate each region's offset from its results at Majors and Worlds.

## Milestones

1. **Pro scene feed:** done. The builder and daily action exist; the action is not pushed yet.
2. **First playable season:**
   - career save files under `lan-run/career/`
   - creating a player
   - the season calendar
   - Open brackets in the real format, with Swiss into double elimination
   - "play your series", which hosts the event's maps and adds bots at each opponent's strength
   - simulating every other series
   - standings and points
   - a Career page in the app
3. **Moving world:** transfer offers, signing with real teams, other players moving, a news feed and the end-of-season rollover.
4. **Friends in your career:** friends join your hosted match as your teammates, and their stats count for the team.

## Rules

- Only Liquipedia's text and results are used: no logos and no scraping of rendered pages.
- Real player names are shown as they appear on Liquipedia. Nothing in the app claims to be official RLCS, Epic Games or BLAST.
