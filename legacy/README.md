# RLBot LAN

This setup lets you and your buddy play Rocket League in one match with RLBot bots, hosted on your own PC.

**Start here:** double-click **RLBot LAN** on your Desktop. `install.ps1` creates that shortcut and installs the kit to
`%LOCALAPPDATA%\RLBot5\lan-kit`. The window opens on your main monitor within about 2 seconds, then loads the bot list. If it
ever fails to start, an error box shows what went wrong (also logged to `%LOCALAPPDATA%\RLBot5\lan-run\launcher-error.log`).

## The launcher

| Section | What it does |
|---|---|
| **Setup** | Shows your Radmin VPN IP, whether Rocket Plugin is installed and how many bots are ready. **Copy join info** puts step-by-step join instructions for your buddy on the clipboard. **Install / Repair** fixes anything that's missing. |
| **Bots** | **New bots**: the v5 pack (Rain, Chronos V2.1, Seer V6, Ducky, Fury, LeBot+, Nexto, Necto…; 29 bots, no Python needed). **Classic bots**: the RLBotGUI pack (77 bots). Pick up to 3 bots per team. "Team-play bots only" hides 1v1-only bots. |
| **Add bots to my match** | Adds the chosen bots to the match that's already running, without restarting it, so your buddy stays in. A bot window opens; close it to remove the bots. |

You can't mix new and classic bots in one match because they run on different RLBot versions.

## Each session

Everything happens in this one launcher. You don't need RLBotGUI.

1. **You:** click **Start Rocket League**. The launcher starts BakkesMod, then runs Rocket League directly in RLBot mode with **no anti-cheat**, so BakkesMod can inject and the bots can connect.
   - If Rocket League was already opened another way, through Steam, the old RLBotGUI or the v5 GUI, it's running *with* anti-cheat. The status line turns red and the button changes to **Restart Rocket League**.
2. **You:** in Rocket League, press **Home** (Rocket Plugin), then **Host** a match.
3. **Buddy:** connects to your Radmin network, presses **Home**, then **Join**, and enters your IP with port `7777`. Send them the text from **Copy join info**.
4. **You:** pick bots and click **Add bots to my match**.

> BakkesMod saying "Injection failed, please download vc_redist.x86.exe" usually means the game was started
> **with** anti-cheat, not that the runtime is missing. Restart the game from the launcher.

Your buddy only needs Rocket League, BakkesMod with Rocket Plugin, and Radmin VPN. The bots all run on your PC.

## One-time setup (host)

- Run **Install / Repair**, or run `install.ps1` directly. It:
  - installs the missing Python packages for every classic bot into RLBotGUI's own Python
  - gives Omus and Vector their own environments, because they need old library versions that conflict with Engine and Monkey
  - pre-builds the environments for bots that ship needing one (Kamael family, ElkBot)
  - creates the RLBot v5 environment for the new bots at `%LOCALAPPDATA%\RLBot5\lan-v5env`
  - installs Radmin VPN, when started from the launcher
  - checks every bot when it's done
- **Re-run it after RLBotGUI updates its botpack.** An update can undo the Omus/Vector fix.
- Rocket Plugin: open BakkesMod, press **F2**, go to **Plugins → Plugin Manager**, choose **Install by ID**, and enter **26**.

## Files

| Path | What |
|---|---|
| `RLBot LAN.cmd` | Opens the launcher. |
| `install.ps1` | Install / Repair. Use `-CheckOnly` to only report problems. |
| `launcher/RLBotLan.ps1` | The launcher window. |
| `tools/` | Helpers: bot catalog, package checker, and the spawn scripts for classic (`spawn_bots.py`) and new (`spawn_v5.py`) bots. |
| `extras/v5-manual/` | The earlier hand-run v5 scripts. Includes running a bot on your buddy's PC, which isn't needed for normal play. |

Lineups you pick and the generated `rlbot.cfg` / `match.toml` are saved in `%LOCALAPPDATA%\RLBot5\lan-run`.
