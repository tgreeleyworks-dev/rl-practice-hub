<#
  Builds dist\RL-Practice-Hub-Setup-<version>.exe (version from app\VERSION).
  Needs Inno Setup 6 and uv (winget install JRSoftware.InnoSetup astral-sh.uv).

  The app's Python ships inside Setup.exe: a standalone CPython 3.11 (relocatable, from uv) with
  requirements.txt installed into it. So installing needs no internet and builds nothing on the PC.
  (Building it during install doesn't work: Inno Setup's redirection guard blocks the folder links uv makes.)
#>
$ErrorActionPreference = "Stop"
$root = Split-Path $PSScriptRoot
$build = Join-Path $root "build"
$version = (Get-Content (Join-Path $root "app\VERSION") -Raw).Trim()
$pyVersion = "3.11.18"

$iscc = @("$env:LOCALAPPDATA\Programs\Inno Setup 6\ISCC.exe", "${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe",
          "$env:ProgramFiles\Inno Setup 6\ISCC.exe") | Where-Object { Test-Path $_ } | Select-Object -First 1
if (-not $iscc) { throw "Inno Setup 6 not found." }
$uv = (Get-Command uv -ErrorAction SilentlyContinue).Source
if (-not $uv) { $uv = Join-Path $env:USERPROFILE ".local\bin\uv.exe" }
if (-not (Test-Path $uv)) { throw "uv not found." }

function Run($exe, [string[]]$a) {
    $ErrorActionPreference = "Continue"      # uv logs to stderr
    & $exe @a 2>&1 | ForEach-Object { "    $_" }
    if ($LASTEXITCODE -ne 0) { throw "failed ($LASTEXITCODE): $exe $($a -join ' ')" }
}

# 1. standalone Python + the app's packages -> build\runtime
$env:UV_PYTHON_INSTALL_DIR = Join-Path $build "python"
$env:UV_CACHE_DIR = Join-Path $build "uv-cache"
Write-Host "Python $pyVersion"
Run $uv @("python", "install", $pyVersion, "--no-bin", "--no-registry")
$src = Get-ChildItem $env:UV_PYTHON_INSTALL_DIR -Directory -Filter "cpython-$pyVersion-windows-x86_64-*" | Select-Object -First 1
$runtime = Join-Path $build "runtime"
if (Test-Path $runtime) { Remove-Item $runtime -Recurse -Force }
Copy-Item $src.FullName $runtime -Recurse
Remove-Item (Join-Path $runtime "Lib\EXTERNALLY-MANAGED") -ErrorAction SilentlyContinue
Write-Host "Packages"
Run $uv @("pip", "install", "--python", (Join-Path $runtime "python.exe"), "--system", "--compile-bytecode",
          "-r", (Join-Path $root "requirements.txt"))
Run (Join-Path $runtime "python.exe") @("-c", "import rlbot, psutil, truststore, anthropic; print('runtime ok')")
# not needed at run time
foreach ($d in "Lib\test", "Lib\idlelib", "Lib\tkinter", "tcl", "Lib\turtledemo", "include") {
    Remove-Item (Join-Path $runtime $d) -Recurse -Force -ErrorAction SilentlyContinue
}

# 2. installer
Write-Host "Setup.exe"
Run $iscc @("/Q", "/DAppVersion=$version", (Join-Path $PSScriptRoot "RLPracticeHub.iss"))
Get-Item (Join-Path $root "dist\RL-Practice-Hub-Setup-$version.exe")
