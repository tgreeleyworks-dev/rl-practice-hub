<#
  One-time setup for joining a Rocket League LAN match with bots (the guest's PC).
  Installs Radmin VPN and the Rocket Plugin for BakkesMod, and puts a "Rocket League LAN" shortcut on the Desktop.
#>
$ErrorActionPreference = "Stop"
function Step($m) { Write-Host "`n==> $m" -ForegroundColor Cyan }
function Ok($m)   { Write-Host "    $m" -ForegroundColor Green }
function Warn($m) { Write-Host "    $m" -ForegroundColor Yellow }

# --- Radmin VPN -------------------------------------------------------------
Step "Radmin VPN"
if (Test-Path "${env:ProgramFiles(x86)}\Radmin VPN\RvRvpnGui.exe") { Ok "Already installed." }
elseif (Get-Command winget -ErrorAction SilentlyContinue) {
    winget install --id Famatech.RadminVPN --exact --source winget --accept-package-agreements --accept-source-agreements
    if (Test-Path "${env:ProgramFiles(x86)}\Radmin VPN\RvRvpnGui.exe") { Ok "Installed." }
    else { Warn "Install didn't finish. Get it from https://www.radmin-vpn.com and run this again." }
} else {
    Warn "winget isn't available. Download Radmin VPN from https://www.radmin-vpn.com, install it, then run this again."
    Start-Process "https://www.radmin-vpn.com"
}

# --- Rocket Plugin ----------------------------------------------------------
Step "Rocket Plugin (BakkesMod plugin #26)"
$bm      = Join-Path $env:APPDATA "bakkesmod\bakkesmod"
$plugin  = Join-Path $bm "plugins\RocketPlugin.dll"
$installer = Join-Path $bm "plugininstaller.exe"
if (Test-Path $plugin) { Ok "Already installed." }
elseif (Test-Path $installer) {
    Start-Process $installer -ArgumentList "bakkesmod://install/26"
    for ($i = 0; $i -lt 60 -and -not (Test-Path $plugin); $i++) { Start-Sleep 1 }
    if (Test-Path $plugin) { Ok "Installed." }
    else { Warn "Not confirmed yet. If a BakkesMod window opened, let it finish; or in game: F2 > Plugins > Plugin Manager > Install by ID > 26." }
} else {
    Warn "BakkesMod wasn't found. Open BakkesMod once (it finishes setting itself up), then run this again."
}

# --- Desktop shortcut -------------------------------------------------------
Step "Desktop shortcut"
$play = Join-Path $PSScriptRoot "play.ps1"
$wsh = New-Object -ComObject WScript.Shell
$lnk = $wsh.CreateShortcut((Join-Path ([Environment]::GetFolderPath("Desktop")) "Rocket League LAN.lnk"))
$lnk.TargetPath = Join-Path $env:WINDIR "System32\WindowsPowerShell\v1.0\powershell.exe"
$lnk.Arguments  = "-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File `"$play`""
$lnk.WorkingDirectory = $PSScriptRoot
$lnk.Description = "Start Rocket League without anti-cheat (for LAN matches with bots)"
$lnk.Save()
Ok "Added 'Rocket League LAN' to your Desktop."
Warn "Keep this folder where it is - the shortcut runs play.ps1 from here."

Write-Host "`nDone. Next: open Radmin VPN and join the host's network (see SETUP GUIDE.txt)." -ForegroundColor Cyan
