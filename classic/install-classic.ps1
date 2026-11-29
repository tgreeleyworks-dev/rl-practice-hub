<#
  Optional: get the classic (RLBot v4) botpack working in RL Practice Hub.
  Needs RLBotGUI installed and its botpack downloaded once (the app's setup page links it).

    .\install-classic.ps1             # fix every classic bot's Python packages in RLBotGUI
    .\install-classic.ps1 -CheckOnly  # just report which bots still have package problems

  Re-run it after RLBotGUI updates its botpack (an update can undo the Omus/Vector fix).
  Safe to run repeatedly: it only installs what's missing.
#>
param([switch]$CheckOnly)

$ErrorActionPreference = "Stop"
$Root     = Split-Path $PSScriptRoot   # the app folder (has tools\)
$GuiDir   = Join-Path $env:LOCALAPPDATA "RLBotGUIX"
$Py       = Join-Path $GuiDir "Python311\python.exe"
$Pack     = Join-Path $GuiDir "RLBotPackDeletable\RLBotPack-master\RLBotPack"
$Constr   = Join-Path $Root "tools\constraints.txt"
$Checker  = Join-Path $Root "tools\check_bot_requirements.py"

function Step($msg) { Write-Host "`n==> $msg" -ForegroundColor Cyan }
function Ok($msg)   { Write-Host "    $msg" -ForegroundColor Green }
function Warn($msg) { Write-Host "    $msg" -ForegroundColor Yellow }

function Invoke-Py {
    param([string]$Exe, [string[]]$PyArgs)
    # pip writes warnings to stderr; don't let Windows PowerShell treat those as fatal errors.
    $ErrorActionPreference = "Continue"
    & $Exe @PyArgs
    if ($LASTEXITCODE -ne 0) { throw "Command failed ($LASTEXITCODE): $Exe $($PyArgs -join ' ')" }
}

if (-not (Test-Path $Py))   { throw "RLBotGUI's Python not found at $Py. Install RLBotGUI and open it once first." }
if (-not (Test-Path $Pack)) { throw "Botpack not found at $Pack. Open RLBotGUI and download the botpack first." }

if ($CheckOnly) { & $Py -I $Checker; exit }

# ---------------------------------------------------------------------------
Step "Shared packages for RLBotGUI's Python"
# Packages the botpack asks for that are missing from the shared environment.
# 'pathlib' (Omus) is deliberately skipped: it's built into Python 3 and the PyPI backport breaks things.
$shared = @(
    "torch==2.0.1+cpu",         # Nexto & friends
    "rlgym-compat==1.0.2",      # Nexto & friends
    "numba==0.60.*",            # Kamael family
    "VirxERLU-CLib==2.*",       # ABot, ElkBot, Snowbot, VirxEB
    "stable-baselines3==2.1.0", # Engine, Monkey
    "gym",                      # Engine
    "tmcp",                     # Molten
    "scikit-learn",             # Seer v0
    "onnx2pytorch",             # TensorBot
    "keyboard", "pygame"        # Omus extras (harmless for everyone else)
)
Invoke-Py $Py (@("-m", "pip", "install", "--disable-pip-version-check",
                 "--extra-index-url", "https://download.pytorch.org/whl/cpu",
                 "-c", $Constr) + $shared)
Ok "Shared packages installed."

# ---------------------------------------------------------------------------
Step "Isolated environments for Omus and Vector"
# These two need stable-baselines3 1.7 + the old gym 0.21 (from a git commit), which conflicts with
# Engine/Monkey's stable-baselines3 2.1. RLBotGUI supports a per-bot venv for exactly this.
# gym 0.21 only builds with old setuptools/wheel, so the venv is prepared here instead of by the GUI.
$GymUrl = "gym @ git+https://github.com/openai/gym.git@9180d12e1b66e7e2a1a622614f787a6ec147ac40"

foreach ($botName in @("Omus", "Vector")) {
    $botDir = Join-Path $Pack $botName
    $cfg    = Join-Path $botDir "bot.cfg"
    if (-not (Test-Path $cfg)) { Warn "$botName not in botpack, skipping."; continue }

    # 1. Tell RLBotGUI to run this bot in its own venv (and skip the shared requirements check).
    $text = [IO.File]::ReadAllText($cfg)
    if ($text -notmatch '(?m)^\s*use_virtual_environment\s*=\s*True') {
        $text = $text -replace '(?m)^(\s*requirements_file\s*=.*)$', "`$1`r`nuse_virtual_environment = True"
        [IO.File]::WriteAllText($cfg, $text)
        Ok "$botName : enabled its own environment in bot.cfg"
    }

    # 2. Build the venv the same way RLBotGUI does (inherits torch etc. from the shared Python).
    $venv  = Join-Path $botDir "venv"
    $vpy   = Join-Path $venv "Scripts\python.exe"
    if (-not (Test-Path $vpy)) {
        Invoke-Py $Py @("-m", "venv", "--system-site-packages", $venv)
    }

    # 3. Old build tools, then gym 0.21 without build isolation, then SB3 1.7.
    $ErrorActionPreference = "Continue"
    $have = & $vpy -c "import importlib.metadata as m; print(m.version('gym'), m.version('stable-baselines3'))" 2>$null
    $ErrorActionPreference = "Stop"
    if ($have -ne "0.21.0 1.7.0") {
        Invoke-Py $vpy @("-m", "pip", "install", "--disable-pip-version-check", "setuptools==65.5.0", "wheel==0.38.4")
        Invoke-Py $vpy @("-m", "pip", "install", "--disable-pip-version-check", "--no-build-isolation", $GymUrl)
        Invoke-Py $vpy @("-m", "pip", "install", "--disable-pip-version-check", "-c", $Constr, "stable-baselines3==1.7.0")
    }
    Ok "$botName : environment ready"
}

# ---------------------------------------------------------------------------
Step "Pre-building other bots that use their own environment"
# Some bots (Kamael family, ElkBot, ...) ship with use_virtual_environment = True. RLBotGUI would
# build these the first time they're picked, stalling that match; doing it now avoids the wait.
$ownEnvCfgs = Get-ChildItem -LiteralPath $Pack -Recurse -Filter "*.cfg" |
    Where-Object { Select-String -LiteralPath $_.FullName -Pattern '^\s*use_virtual_environment\s*=\s*True' -Quiet }
$done = @{}
foreach ($c in $ownEnvCfgs) {
    $botDir = $c.DirectoryName
    if ($done[$botDir]) { continue }; $done[$botDir] = $true
    $vpy = Join-Path $botDir "venv\Scripts\python.exe"
    if (Test-Path $vpy) { continue }   # already built (incl. Omus/Vector above)
    $reqLine = Select-String -LiteralPath $c.FullName -Pattern '^\s*requirements_file\s*=\s*(.+)$' | Select-Object -First 1
    if (-not $reqLine) { continue }
    $req = Join-Path $botDir ($reqLine.Matches[0].Groups[1].Value.Trim())
    Write-Host "    $(Split-Path $botDir -Leaf): building..."
    Invoke-Py $Py @("-m", "venv", "--system-site-packages", (Join-Path $botDir "venv"))
    Push-Location $botDir
    try { Invoke-Py $vpy @("-m", "pip", "install", "--disable-pip-version-check", "-r", $req) } finally { Pop-Location }
    Ok "$(Split-Path $botDir -Leaf) : environment ready"
}

# ---------------------------------------------------------------------------
Step "Checking every bot"
& $Py -I $Checker
Write-Host "`nDone. In RL Practice Hub, click Reload bots to see the classic set." -ForegroundColor Cyan
