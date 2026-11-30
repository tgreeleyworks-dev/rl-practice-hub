# RL Practice Hub

Practice Rocket League against bots that play like humans at the rank you pick, with friends in the same match, and get a coaching report after every game.

- **Human-style bots at any rank.** Ripple, Nexto, Necto and the rest of the RLBot v5 pack are slowed down to human reaction times, stick precision and decision lapses for each rank, from Bronze I to SSL.
- **Play with friends.** You host a LAN match with Rocket Plugin, and friends join over Radmin VPN. The bots run on the host's PC only.
- **Coaching reports.** After each match you get your challenges, whiffs, rotations, kickoffs and boost use. Your numbers are compared with real players at your rank and playlist, using ballchasing.com data from the past year, split down to GC I, II, III and SSL.
- **Optional Claude summary.** A written breakdown of the match from your own Claude account.

## Install

1. Download `RL-Practice-Hub-Setup-<version>.exe` from [Releases](../../releases) and run it. It doesn't need admin rights.
2. The app opens on **Setup**, which lists what's missing on your PC:

   | Step | |
   |---|---|
   | RLBot + bots | One click. Downloads the RLBot server, the v5 botpack and PyTorch for the neural-net bots (about 1 GB). |
   | BakkesMod | Link to the installer. |
   | Rocket Plugin | In game with BakkesMod running: F2 → Plugins → Plugin Manager → enter 26 → Install. |
   | Radmin VPN *(optional)* | Only needed to play with friends over the internet. |
   | Claude summaries *(optional)* | Installs Claude Code and signs you in with your Claude account. |
   | Classic bots *(optional)* | The older RLBot v4 pack, through RLBotGUI. |

The app checks for updates on its own and installs them with one click.

## Playing

1. Click **Start Rocket League** in the app. It starts the game **without anti-cheat**, so BakkesMod can load and bots can join. It works with both Steam and Epic. Online ranked isn't available in that session, so restart the game normally for ranked.
2. Pick mode, map, bots and ranks, then click **Start match**. The app hosts the map as a LAN match through its own small BakkesMod plugin, so every map works, including the ones Rocket Plugin doesn't list.
3. Friends press **Home** in game (Rocket Plugin), then **Join**, and enter your Radmin IP with port 7777. When the match ends, your report is ready.

Already hosted a match in Rocket Plugin yourself? Pick the same mode and map and click **Add bots to my match** instead.

## Notes

- Rank labels are estimates. If a rank feels off, move a step up or down.
- Your data stays on your PC in `%LOCALAPPDATA%\RLBot5` (reports, settings, keys). Claude summaries send only match stats.
- Rank benchmarks ship with the app. Rebuilding them yourself (Settings → Rank benchmarks) needs a free ballchasing.com API key, but you don't need it to use the app.

## Building

Requires Inno Setup 6 and uv (`winget install JRSoftware.InnoSetup astral-sh.uv`).

```powershell
powershell -ExecutionPolicy Bypass -File installer\build.ps1
```

The script bundles a standalone Python 3.11 with `requirements.txt` into `dist\RL-Practice-Hub-Setup-<version>.exe`. The version comes from `app\VERSION`, and `app\release.json` names the GitHub repo the app checks for updates.

| Folder | |
|---|---|
| `app/` | Local server (`hub.py`), web UI, bot humanizer, recorder, analysis, setup and update logic |
| `tools/` | Bot catalog and spawn helpers |
| `plugin/` | BakkesMod plugin that hosts a map as a LAN match on the app's request (`build.cmd`, needs VS 2022 + BakkesModSDK) |
| `classic/` | Optional setup for the classic v4 bots |
| `installer/` | Inno Setup script, build script, icon generator |
| `legacy/` | The earlier PowerShell launcher and friend kit |

Built on [RLBot](https://rlbot.org) (MIT). The bots belong to their authors.
