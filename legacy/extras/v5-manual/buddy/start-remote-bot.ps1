<#
  BUDDY's PC: runs a bot locally and connects it to the host's RLBotServer over the VPN.
  The buddy needs RLBot GUI installed with the botpack downloaded (same as the host).

    .\start-remote-bot.ps1 -HostIp 100.101.102.103 -Bot Necto
    .\start-remote-bot.ps1 -HostIp 100.101.102.103 -BotToml "C:\mybots\cool\bot.toml"   # any v5 bot

  - HostIp: the host's VPN address (Tailscale / Radmin / ZeroTier), NOT their public IP.
  - The host must list the same bot with -Remote, e.g.  .\set-lineup.ps1 -Orange Necto -Remote Necto
  - The agent_id is read from bot.toml, so it matches the host automatically if you both have
    the same botpack version (update both in RLBot GUI).
#>
param(
    [Parameter(Mandatory = $true)][string]$HostIp,
    [string]$Bot,
    [string]$BotToml,
    [int]$Port = 23234,
    [string]$BotpackDir
)

$ErrorActionPreference = "Stop"
Import-Module (Join-Path $PSScriptRoot "..\common\Botpack.psm1") -Force

if ($BotToml)  { $info = Read-BotToml (Resolve-Path $BotToml).Path }
elseif ($Bot)  { $info = Find-Bot $Bot $BotpackDir }
else           { throw "Pass -Bot <name from list-bots.ps1> or -BotToml <path>." }

if (-not $info.RunCommand) { throw "$($info.Path) has no run_command." }

Write-Host "Checking that $HostIp`:$Port is reachable..."
$probe = Test-NetConnection -ComputerName $HostIp -Port $Port -WarningAction SilentlyContinue
if (-not $probe.TcpTestSucceeded) {
    Write-Warning "Can't reach RLBotServer at $HostIp`:$Port. Has the host started match.toml, are you both on the VPN, and did the host run allow-rlbot-vpn.ps1?"
    exit 1
}

$env:RLBOT_SERVER_IP   = $HostIp
$env:RLBOT_SERVER_PORT = "$Port"
$env:RLBOT_AGENT_ID    = $info.AgentId

# run_command is relative to the bot.toml folder (or root_dir under it, if set).
$workDir = Split-Path $info.Path -Parent
if ($info.RootDir) { $workDir = Join-Path $workDir $info.RootDir }

Write-Host "Starting $($info.Name) [$($info.AgentId)] -> $HostIp`:$Port"
Write-Host "  in $workDir : $($info.RunCommand)"
Push-Location $workDir
try {
    # Run via cmd so commands like ".\venv\Scripts\python bot.py" or "x86\bot.exe" work as written.
    cmd /c $info.RunCommand
} finally {
    Pop-Location
}
