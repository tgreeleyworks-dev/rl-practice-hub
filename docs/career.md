# Career mode: design

A free, realistic Rocket League career that follows the real RLCS scene and keeps updating.

## What you do

1. **Create your player:** a gamertag and a region (EU, NA, OCE, SAM, MENA, APAC or SSA), then **pick where you start**:
   - **High School:** make your school's trio and play a state league. Bots start around Gold to Platinum. Good seasons bring scholarship offers from colleges.
   - **College:** choose between scholarship offers and play a collegiate conference season. Bots start around Diamond to Champ. Once ranked, you can also enter the Opens, and bubble players start messaging you.
   - **The Bubble:** no school, no team. Bots start around Champ to Grand Champ. You build a trio and grind the real RLCS Opens.
2. **Moving up is by offers or by your own outreach.** Colleges offer scholarships, bubble players invite you onto their trio, and pro orgs offer trials and call-ups. You can also message unsigned non-pro players (real amateurs and free agents from the scene feed) to form your own team. How likely they are to say yes depends on your results and rating.
3. **Play your series in your own game.** The app hosts the right map on the event's real map pool and spawns the opponents as bots named after their players and tuned to that team's strength. Results come from the app's match recorder, so you don't have to type in scores.
4. **The rest of the world keeps playing.** Every other series is simulated from team ratings. Standings, Open points and qualification for the Majors and Worlds move like the real thing.
5. **Get called up.** A pro signing replaces one of that team's real players in your save, and they drop to free agency.
6. **Climb:** Opens, then a Major, then the LCQ or Worlds. The next season starts with the new real rosters.

### High school and college are fictional

Schools, conferences and their players are made up. Real school names, mascots and colours are trademarks that schools license, so the app doesn't use them. The bubble and pro tiers use real teams and players from Liquipedia.

## Career hub (inside the game)

The hub is drawn inside Rocket League. Start the game from the app and a front menu covers the main menu: **Career**, **Free Play**, **Play with Friends** (the app's LAN page) and **Rocket League** (hides the menu; F9 brings it back). **Play** in the career hides the hub for the match, and the hub comes back with the result. It works with a mouse, keyboard or controller. It's laid out like a sports-game career hub: a club header with your team's badge, a match-day date and one **Advance** button (Match day / Advance / Decide), and these tabs:
- **Central**: next match, with both teams' form and place; inbox; objectives; squad cards; standings.
- **Inbox**: mail from your coach (high school and college), team manager (pro) or teammates (bubble). Match previews, results, scout interest and offers.
- **Offers**, plus Reach out.
- **Squad**: player cards, stats, your path, history.
- **Calendar**.
- **Standings**.
- **Pro Scene**.
- **Careers**: every career on this PC. Load one, start one over (same player, region, start, team name and difficulty, fresh world) or delete one, and start new careers alongside the others. Each career is its own file in `lan-run/career/saves/`; a save from before this moves there on first start.

A news ticker runs along the bottom. Team badges are generated from the team name (`app/web/crest.js`); no real logos.

How: the app runs a hidden (headless) Edge on its pages (`app/ingame.py`, DevTools on 127.0.0.1:47562, its own empty profile). The BakkesMod plugin (`plugin/ingame_ui.h`) connects to it, streams the page's frames into a texture in BakkesMod's ImGui overlay, and sends mouse, keyboard and controller (XInput) input back. Pages talk to the plugin with `window.rlph("show" | "hide" | "freeplay")`; the plugin sends controller buttons to `window.rlphPad`. If it can't be drawn in the game (no Edge, app not reachable), F9 opens the hub as a separate full-screen window over the game instead (`app/overlay.py`).

## Playing with friends

- Add up to two friends on the **Squad** screen, by their exact Rocket League name. They become permanent members of your trio and follow you: your school team, your own bubble team, or the pro org that signs you. Whoever they replace leaves the team.
- Each friend has their own rating and stats, which move with their recorded games like yours.
- Before a match, mark each friend **Playing** or **Bot fills in**. The app hosts the match over LAN as usual and adds bots only for teammates who aren't playing. Friends join in game from Home > Rocket Plugin > Join (your Radmin IP, port 7777) and pick **Blue**.
- When the game ends, the recorder's players are matched to your friends by name. You are the first other human. Anyone left over counts as a friend marked Playing.
- Only the host sees the career hub.

## Live data (done: `tools/scene/build_scene.py`)

- **Source:** Liquipedia, read through the MediaWiki query API (page text only, 50 pages a request, at least 2.5 s apart, with an identifying User-Agent). The content is CC-BY-SA, so the app credits Liquipedia wherever the data appears.
- **Update cycle:** a GitHub Action (`.github/workflows/scene.yml`) rebuilds `scene/scene.json` daily and commits it only if something changed. The app downloads that one file, so players never call Liquipedia.
- **Contents:**
  - Every event of the season: Opens per region, Majors, LCQs, Worlds, with dates, map pool and location.
  - Each event's teams and rosters.
  - Every series with its game scores, maps and overtimes.
  - Team Elo computed per game, where internationals count more.
  - Each team's current roster: its last event roster plus every transfer Liquipedia lists since. Transfers match teams by full name, short id or initials. New orgs are added. A player listed by two teams stays with the newer roster.
  - Team status (active, rebuilding or inactive), and free agents (released and not signed since).
  - A reshuffled team is rated from its players' previous teams.
- **Season switch:** the builder moves to a new season as soon as Liquipedia has pages for it.

## Ratings and difficulty

- A player's rating maps to the rank their bot plays at (`career.bot_rank`), and the career's difficulty picks the ladder:

| Difficulty | High school | College | Bubble | Pros |
|---|---|---|---|---|
| Realistic | C3 to GC2 | GC2 to GC3 | low to mid SSL | full strength |
| Hard | D3 to C2 | C2 to C3 | GC1 to GC2 | GC3 |
| Normal | P3 to D2 | D2 to D3 | C1 to C2 | C3 |
| Easy | G3 to P2 | P2 to P3 | D1 to D2 | D3 |

  You pick the difficulty when you create a career and can change it any time on the Squad screen. On Realistic, ranks between GC3 and full strength are fractional (low, mid or high SSL, `ranks.py`): the humanizer's limits scale smoothly down to none.
- Your own rating moves with your recorded results and the stats from the recorder: goals, saves, shots and boost.
- **To tune next:** weaker regions are inflated because they rarely play internationally. The fix is to calibrate each region's offset from its results at Majors and Worlds.

## Milestones

1. **Pro scene feed:** done. The builder and daily action exist; the action is not pushed yet.
2. **First playable season:**
   - career save files under `lan-run/career/saves/`, one per career
   - creating a player
   - the season calendar
   - Open brackets in the real format, with Swiss into double elimination
   - "play your series", which hosts the event's maps and adds bots at each opponent's strength
   - simulating every other series
   - standings and points
   - the career hub inside the game (the app's Career page was removed: career lives in the game)
3. **Moving world:** transfer offers, signing with real teams, other players moving, a news feed and the end-of-season rollover.
4. **Friends in your career:** done. See *Playing with friends*.

## Rules

- Only Liquipedia's text and results are used: no logos and no scraping of rendered pages.
- Real player names are shown as they appear on Liquipedia. Nothing in the app claims to be official RLCS, Epic Games or BLAST.
