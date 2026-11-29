<#
  Lists every bot in your RLBot v5 botpack (the one RLBot GUI downloads).
    .\list-bots.ps1
    .\list-bots.ps1 -Tag teamplay       # only bots tagged for 2v2/3v3
#>
param([string]$Tag, [string]$BotpackDir)
Import-Module (Join-Path $PSScriptRoot "common\Botpack.psm1") -Force

$bots = Get-Bots $BotpackDir
if ($Tag) { $bots = $bots | Where-Object { $_.Tags -match $Tag } }
$bots | Format-Table Name, AgentId, Tags, @{ n = "Hivemind"; e = { if ($_.Hivemind) { "yes" } } } -AutoSize
Write-Host "Botpack: $(Get-BotpackDir $BotpackDir)"
Write-Host "Use a Name (or its start, e.g. 'Seer') with host\set-lineup.ps1 or buddy\start-remote-bot.ps1."
