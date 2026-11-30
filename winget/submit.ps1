<#
  Submits the RL Practice Hub manifest in this folder to Microsoft's winget package list
  (opens a pull request on microsoft/winget-pkgs from your GitHub account).

    powershell -ExecutionPolicy Bypass -File winget\submit.ps1 [-Version 0.10.0]

  After it runs, open the PR link it prints. Microsoft's bot asks you to sign their Contributor License
  Agreement once (a comment on the PR); automated checks then run and a reviewer merges it.
#>
param([string]$Version = "0.10.0")
$ErrorActionPreference = "Stop"
$gh = "C:\Program Files\GitHub CLI\gh.exe"
$repo = "tgreeleyworks-dev/winget-pkgs"          # your fork of microsoft/winget-pkgs
$id = "TGreeleyWorks.RLPracticeHub"
$branch = "$id-$Version"
$dir = Join-Path $PSScriptRoot "manifests\t\TGreeleyWorks\RLPracticeHub\$Version"
if (-not (Test-Path $dir)) { throw "No manifest for $Version at $dir" }

& winget validate --manifest $dir
if ($LASTEXITCODE -ne 0) { throw "Manifest validation failed." }

& $gh api "repos/$repo/merge-upstream" -X POST -f branch=master | Out-Null
$sha = & $gh api "repos/$repo/git/ref/heads/master" --jq .object.sha
& $gh api "repos/$repo/git/refs" -X POST -f ref="refs/heads/$branch" -f sha=$sha | Out-Null
foreach ($f in Get-ChildItem $dir) {
    $path = "manifests/t/TGreeleyWorks/RLPracticeHub/$Version/$($f.Name)"
    $b64 = [Convert]::ToBase64String([IO.File]::ReadAllBytes($f.FullName))
    & $gh api "repos/$repo/contents/$path" -X PUT -f message="New package: $id version $Version" `
        -f content=$b64 -f branch=$branch --jq .content.path
}
$body = @"
- [ ] Have you signed the [Contributor License Agreement](https://cla.opensource.microsoft.com/microsoft/winget-pkgs)?
- [x] This PR only modifies one (1) manifest
- [x] Have you validated your manifest locally with ``winget validate --manifest <path>``?
- [x] Does your manifest conform to the 1.10 schema?

New package: RL Practice Hub, a free practice app for Rocket League (per-user Inno Setup installer, x64).
"@
& $gh pr create --repo microsoft/winget-pkgs --head "tgreeleyworks-dev:$branch" --base master `
    --title "New package: $id version $Version" --body $body
