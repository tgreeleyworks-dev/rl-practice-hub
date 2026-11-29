# Shared helpers: find the RLBot v5 botpack (installed by RLBot GUI) and read bot.toml files.

function Get-BotpackDir {
    param([string]$Override)
    if ($Override) { return (Resolve-Path $Override).Path }
    $candidates = @(
        (Join-Path $env:LOCALAPPDATA "RLBot5\bots\bob_build_x86_64-windows"),
        (Join-Path $env:LOCALAPPDATA "RLBot5\bots")
    )
    foreach ($c in $candidates) { if (Test-Path $c) { return $c } }
    throw "Botpack not found. Open RLBot GUI and download the botpack, or pass -BotpackDir."
}

# Minimal TOML reader for the [settings]/[details] keys we need (flat key = value lines).
function Read-BotToml {
    param([Parameter(Mandatory)][string]$Path)
    $section = ""
    $data = @{ path = $Path; dir = Split-Path $Path -Parent }
    foreach ($line in Get-Content -LiteralPath $Path) {
        $t = $line.Trim()
        if ($t -match '^\[(.+)\]$') { $section = $Matches[1]; continue }
        if ($t -match '^([A-Za-z_]+)\s*=\s*(.+)$') {
            $key = $Matches[1]; $raw = $Matches[2].Trim()
            if ($raw -match '^"(.*)"$') {
                $val = $Matches[1] -replace '\\\\', '\'          # basic string: unescape \\
            } elseif ($raw -match "^'(.*)'$") {
                $val = $Matches[1]                               # literal string: as-is
            } else { $val = $raw }
            $data["$section.$key"] = $val
        }
    }
    [pscustomobject]@{
        Name       = $data["settings.name"]
        AgentId    = $data["settings.agent_id"]
        Tags       = $data["details.tags"]
        Hivemind   = $data["settings.hivemind"] -eq "true"
        RunCommand = $data["settings.run_command"]
        RootDir    = $data["settings.root_dir"]
        Folder     = Split-Path $data.dir -Leaf
        Path       = $Path
    }
}

function Get-Bots {
    param([string]$BotpackDir)
    $dir = Get-BotpackDir $BotpackDir
    Get-ChildItem -LiteralPath $dir -Recurse -Filter "*.toml" |
        Where-Object { $_.Name -eq "bot.toml" -or $_.Name -like "*.bot.toml" } |
        ForEach-Object { Read-BotToml $_.FullName } |
        Where-Object { $_.AgentId } |
        Sort-Object Name
}

# Find one bot by name, folder or agent_id (case-insensitive; exact first, then prefix).
function Find-Bot {
    param([Parameter(Mandatory)][string]$Query, [string]$BotpackDir)
    $bots = @(Get-Bots $BotpackDir)
    $hit = $bots | Where-Object { $_.Name -eq $Query -or $_.Folder -eq $Query -or $_.AgentId -eq $Query } | Select-Object -First 1
    if (-not $hit) { $hit = $bots | Where-Object { $_.Name -like "$Query*" -or $_.Folder -like "$Query*" } | Select-Object -First 1 }
    if (-not $hit) { throw "No bot matching '$Query'. Run .\list-bots.ps1 to see names." }
    $hit
}

Export-ModuleMember -Function Get-BotpackDir, Read-BotToml, Get-Bots, Find-Bot
