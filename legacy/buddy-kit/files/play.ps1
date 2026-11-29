<#
  Starts Rocket League WITHOUT anti-cheat so BakkesMod (and the Rocket Plugin) can load,
  then shows the host's join address. Used by the "Rocket League LAN" Desktop shortcut.
#>
Add-Type -AssemblyName PresentationFramework

function Show($msg, $icon = "Information", $buttons = "OK") {
    [Windows.MessageBox]::Show($msg, "Rocket League LAN", $buttons, $icon)
}

$hostFile = Join-Path $PSScriptRoot "host.txt"
$hostIp = if (Test-Path $hostFile) { (Get-Content $hostFile | Where-Object { $_ -match '^\s*\d' } | Select-Object -First 1).Trim() } else { "" }

# Find Rocket League (Steam first, then Epic).
function Find-RocketLeague {
    $steam = (Get-ItemProperty "HKCU:\Software\Valve\Steam" -ErrorAction SilentlyContinue).SteamPath
    if ($steam) {
        $libs = @($steam) + @(Get-Content (Join-Path $steam "steamapps\libraryfolders.vdf") -ErrorAction SilentlyContinue |
            Select-String '"path"\s+"([^"]+)"' | ForEach-Object { $_.Matches[0].Groups[1].Value -replace '\\\\', '\' })
        foreach ($lib in $libs) {
            $exe = Join-Path $lib "steamapps\common\rocketleague\Binaries\Win64\RocketLeague.exe"
            if (Test-Path $exe) { return @{ exe = $exe; store = "Steam" } }
        }
    }
    foreach ($f in Get-ChildItem "$env:ProgramData\Epic\EpicGamesLauncher\Data\Manifests" -Filter *.item -ErrorAction SilentlyContinue) {
        $m = Get-Content $f.FullName -Raw | ConvertFrom-Json
        if ($m.DisplayName -match "Rocket League") {
            $exe = Join-Path $m.InstallLocation "Binaries\Win64\RocketLeague.exe"
            if (Test-Path $exe) { return @{ exe = $exe; store = "Epic" } }
        }
    }
}

$rl = Find-RocketLeague
if (-not $rl) { Show "Couldn't find Rocket League (Steam or Epic)." "Error"; exit 1 }

# Already running? If it was started normally (with anti-cheat), BakkesMod can't load.
if (Get-Process RocketLeague -ErrorAction SilentlyContinue) {
    $a = Show "Rocket League is already open. If you started it normally (with anti-cheat), BakkesMod can't load.`n`nClose it and restart without anti-cheat?" "Question" "YesNo"
    if ($a -ne "Yes") { exit 0 }
    Get-Process RocketLeague -ErrorAction SilentlyContinue | Stop-Process -Force -ErrorAction SilentlyContinue
    Start-Sleep 3
    if (Get-Process RocketLeague -ErrorAction SilentlyContinue) { Show "Couldn't close Rocket League. Quit it from its menu and click the shortcut again." "Warning"; exit 1 }
}

$bakkes = Join-Path $env:ProgramFiles "BakkesMod\BakkesMod.exe"
# Stop BakkesMod for now; it's restarted right before the final launch. (If it tries to inject
# into a game that has anti-cheat on, it fails and gets stuck until restarted.)
Get-Process BakkesMod -ErrorAction SilentlyContinue | Stop-Process -Force -ErrorAction SilentlyContinue

# The game writes its full command line (including Epic's login arguments) to Launch.log.
$launchLog = Join-Path ([Environment]::GetFolderPath("MyDocuments")) "My Games\Rocket League\TAGame\Logs\Launch.log"
function Read-EpicLaunch {
    if (-not (Test-Path $launchLog)) { return $null }
    try {
        $fs = [IO.File]::Open($launchLog, "Open", "Read", "ReadWrite")
        $text = (New-Object IO.StreamReader $fs).ReadToEnd(); $fs.Close()
    } catch { return $null }
    $cmd  = [regex]::Match($text, 'Init: Command line: (.*)').Groups[1].Value.Trim()
    $base = [regex]::Match($text, 'Init: Base directory: (.*)').Groups[1].Value.Trim()
    if ($cmd -and $base) { @{ args = $cmd; exe = Join-Path $base "RocketLeague.exe" } }
}

$exe = $rl.exe; $launchArgs = "-nomovie"
if ($rl.store -eq "Steam") {
    if (-not (Get-Process steam -ErrorAction SilentlyContinue)) {
        Start-Process "steam://open/main"
        for ($i = 0; $i -lt 30 -and -not (Get-Process steam -ErrorAction SilentlyContinue); $i++) { Start-Sleep 1 }
        Start-Sleep 5
    }
    # Lets the game talk to Steam when started directly instead of through Steam.
    $env:SteamAppId = "252950"; $env:SteamGameId = "252950"
} else {
    # Epic (same method RLBot uses): start the game once through the Epic launcher so it logs
    # its login arguments, close that copy (it has anti-cheat on), then start RocketLeague.exe
    # directly with those arguments - which skips anti-cheat.
    Remove-Item $launchLog -Force -ErrorAction SilentlyContinue
    Start-Process "com.epicgames.launcher://apps/9773aa1aa54f4f7b80e44bef04986cea%3A530145df28a24424923f5828cc9031a1%3ASugar?action=launch&silent=true"
    $epic = $null
    for ($i = 0; $i -lt 240 -and -not $epic; $i++) { Start-Sleep -Milliseconds 500; $epic = Read-EpicLaunch }
    if (-not $epic) { Show "Rocket League didn't start through Epic within 2 minutes. Make sure you're signed in to the Epic Games Launcher, then try again." "Error"; exit 1 }
    for ($i = 0; $i -lt 40 -and -not (Get-Process RocketLeague -ErrorAction SilentlyContinue); $i++) { Start-Sleep -Milliseconds 250 }
    Get-Process RocketLeague -ErrorAction SilentlyContinue | Stop-Process -Force -ErrorAction SilentlyContinue
    for ($i = 0; $i -lt 60 -and (Get-Process RocketLeague -ErrorAction SilentlyContinue); $i++) { Start-Sleep -Milliseconds 500 }
    if (Get-Process RocketLeague -ErrorAction SilentlyContinue) { Show "Couldn't close the anti-cheat copy of Rocket League. Close it, then click the shortcut again." "Warning"; exit 1 }
    if (Test-Path $epic.exe) { $exe = $epic.exe }
    $launchArgs = "-nomovie " + $epic.args
}

# (Re)start BakkesMod so it injects into the game we're about to start.
if (Test-Path $bakkes) { Start-Process $bakkes }

# Launch the game executable directly: this skips Easy Anti-Cheat.
Start-Process -FilePath $exe -ArgumentList $launchArgs -WorkingDirectory (Split-Path $exe)

if ($hostIp) { try { Set-Clipboard -Value $hostIp } catch { } }
Show ("Rocket League is starting (no anti-cheat).`n`n" +
      "When you reach the main menu (click NO if it asks to reconnect to Epic Online Services):`n" +
      "  1. Press HOME to open Rocket Plugin`n" +
      "  2. In 'Join a local game' enter:`n" +
      "       IP:   $(if ($hostIp) { $hostIp } else { '(ask the host)' })`n" +
      "       Port: 7777`n" +
      "  3. Click Join, then pick the team the host isn't on`n`n" +
      $(if ($hostIp) { "(The IP is already copied - you can paste it with Ctrl+V.)" } else { "" })) | Out-Null
