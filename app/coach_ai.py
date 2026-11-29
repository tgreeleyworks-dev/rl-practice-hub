"""Optional: Claude writes a short, natural coaching summary from the computed match stats.

Uses the API key saved in the app's Settings (or ANTHROPIC_API_KEY / an `ant auth login` profile).
Only numbers and event descriptions from analysis.py are sent: no replays, no files.
"""
import json

MODEL = "claude-opus-5-5"

SYSTEM = """You are a Rocket League 2v2 coach reviewing a practice match between human players and bots.
The players are around Grand Champion 1-2 and want to improve. You get a play-by-play of this player's
plays (match clock, what happened, good/bad), what caused each goal against and where each defender was,
recurring patterns found by the analyzer, a comparison with their teammate, and stats vs the middle 50%
of real Grand Champion players in the same playlist (ballchasing.com ranked replays; "lo"/"hi" = 25th/75th percentile). The play detection is automatic and can misjudge single plays, so weigh patterns over one-offs.

Write for the named player, in second person, like a coach who watched this specific game:
1. "What decided this game" - 2-3 sentences on the story of the match from the goal breakdowns and plays.
   Mention specific match times.
2. "Fix next game" - the 2 habits that cost the most, each tied to moments from this game (times) and a
   concrete in-game cue.
3. "Keep doing" - 1-2 real strengths from this game's plays.
4. "With your teammate" - one line on coordination, using the teammate comparison and double commits.
Only use what's in the data; you can't see mechanics or inputs, so don't comment on them. Under 250 words.
Short markdown headings and bullets."""


def claude_cli() -> str | None:
    """Path to the Claude Code CLI, if installed."""
    import os
    import shutil
    from pathlib import Path
    p = Path(os.environ.get("USERPROFILE", "")) / ".local" / "bin" / "claude.exe"
    return str(p) if p.exists() else shutil.which("claude")


def cli_status() -> dict:
    """{'installed': bool, 'logged_in': bool} for the Claude Code CLI."""
    import subprocess
    exe = claude_cli()
    if not exe:
        return {"installed": False, "logged_in": False}
    try:
        out = subprocess.run([exe, "auth", "status"], capture_output=True, text=True, timeout=20,
                             creationflags=0x08000000)
        return {"installed": True, "logged_in": bool(json.loads(out.stdout).get("loggedIn"))}
    except Exception:
        return {"installed": True, "logged_in": False}


def _payload(report: dict, pid: str) -> dict:
    p = report["players"][pid]
    payload = {
        "player": p["name"],
        "team": "Blue" if p["team"] == 0 else "Orange",
        "final_score": {"blue": report["score"][0], "orange": report["score"][1]},
        "minutes_played": report["duration_min"],
        "teams": report.get("teams"),
        "scoreboard": p.get("score"),
        "result": p.get("result"),
        "goals_against": [g for g in report.get("goals", []) if g.get("team") != p["team"]],
        "goals_for": [g for g in report.get("goals", []) if g.get("team") == p["team"]],
        "play_by_play": p.get("plays", []),
        "patterns_found": p["tips"]["improve"],
        "strengths_found": p["tips"]["strengths"],
        "teammate_comparison": p.get("teammate"),
        "stats": p["stats"],
        "stats_vs_gc_ranges": p["compare"],
        "benchmark": report.get("bench"),
        "opponents": report.get("opponents"),
    }
    return payload


def summarize(report: dict, pid: str, api_key: str | None = None, engine: str = "claude_code") -> str:
    if engine == "claude_code":
        return summarize_cli(report, pid)
    return summarize_api(report, pid, api_key)


def summarize_cli(report: dict, pid: str) -> str:
    """Runs Claude Code headless (uses your Claude subscription login, no API key)."""
    import os
    import subprocess
    import tempfile
    exe = claude_cli()
    if not exe:
        raise RuntimeError("Claude Code isn't installed on this PC.")
    prompt = "Match data:\n" + json.dumps(_payload(report, pid), indent=1)
    cmd = [exe, "-p", "--model", "opus", "--effort", "medium", "--tools", "", "--strict-mcp-config",
           "--no-session-persistence", "--output-format", "json", "--system-prompt", SYSTEM]
    try:
        out = subprocess.run(cmd, input=prompt, capture_output=True, text=True, encoding="utf-8", timeout=300,
                             cwd=tempfile.gettempdir(), creationflags=0x08000000, env=dict(os.environ))
    except subprocess.TimeoutExpired:
        raise RuntimeError("Claude Code took too long (5 min). Try again.")
    try:
        res = json.loads(out.stdout)
    except ValueError:
        msg = (out.stderr or out.stdout or "").strip().splitlines()
        raise RuntimeError("Claude Code failed: " + (msg[-1] if msg else f"exit code {out.returncode}"))
    text = (res.get("result") or "").strip()
    if res.get("is_error") or not text:
        low = text.lower()
        if "login" in low or "log in" in low or "auth" in low:
            raise RuntimeError("Claude Code isn't signed in. Open Settings in the app for how to sign in.")
        raise RuntimeError("Claude Code error: " + (text or "no reply")[:300])
    return text


def summarize_api(report: dict, pid: str, api_key: str | None = None) -> str:
    import anthropic

    payload = _payload(report, pid)
    client =anthropic.Anthropic(api_key=api_key) if api_key else anthropic.Anthropic()
    try:
        resp = client.beta.messages.create(
            model=MODEL,
            max_tokens=16000,
            system=SYSTEM,
            output_config={"effort": "medium"},
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",
            messages=[{"role": "user", "content": "Match data:\n" + json.dumps(payload, indent=1)}],
        )
    except anthropic.AuthenticationError:
        raise RuntimeError("Claude API key was rejected. Check it in Settings.")
    except anthropic.PermissionDeniedError:
        raise RuntimeError("This API key doesn't have access to the Claude API.")
    except anthropic.RateLimitError:
        raise RuntimeError("Claude is rate-limited right now. Try again in a minute.")
    except anthropic.APIStatusError as e:
        raise RuntimeError(f"Claude API error ({e.status_code}): {e.message}")
    except anthropic.APIConnectionError:
        raise RuntimeError("Couldn't reach the Claude API. Check your internet connection.")
    if resp.stop_reason == "refusal":
        raise RuntimeError("Claude declined to write this summary.")
    return "".join(b.text for b in resp.content if b.type == "text").strip()
