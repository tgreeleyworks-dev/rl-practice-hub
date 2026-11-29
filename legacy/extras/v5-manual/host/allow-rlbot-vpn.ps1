<#
  HOST only. Lets your buddy's bot reach RLBotServer (TCP 23234) over the VPN, and nothing else.
  RLBotServer listens on 0.0.0.0, so the firewall is what keeps it off your home LAN / internet.

  Run in an ADMIN PowerShell:
    .\allow-rlbot-vpn.ps1 -Vpn Tailscale
    .\allow-rlbot-vpn.ps1 -RemoteAddress 100.64.12.34      # tighter: just your buddy's VPN IP
    .\allow-rlbot-vpn.ps1 -Remove                           # undo

  Never port-forward 23234 on your router.
#>
param(
    [ValidateSet("Tailscale", "Radmin", "ZeroTier", "Hamachi")][string]$Vpn = "Tailscale",
    [string]$RemoteAddress,
    [int]$Port = 23234,
    [switch]$Remove
)

$ErrorActionPreference = "Stop"
$RuleName = "RLBot v5 - RLBotServer from VPN only"

if ($Remove) {
    Get-NetFirewallRule -DisplayName $RuleName -ErrorAction SilentlyContinue | Remove-NetFirewallRule
    Write-Host "Removed '$RuleName'."
    exit 0
}

if (-not $RemoteAddress) {
    $RemoteAddress = switch ($Vpn) {
        "Tailscale" { "100.64.0.0/10" }
        "Radmin"    { "26.0.0.0/8" }
        "Hamachi"   { "25.0.0.0/8" }
        "ZeroTier"  { throw "ZeroTier subnets are per-network. Pass -RemoteAddress <your network's CIDR, e.g. 10.147.17.0/24>." }
    }
}

Get-NetFirewallRule -DisplayName $RuleName -ErrorAction SilentlyContinue | Remove-NetFirewallRule
New-NetFirewallRule -DisplayName $RuleName -Direction Inbound -Action Allow `
    -Protocol TCP -LocalPort $Port -RemoteAddress $RemoteAddress -Profile Any | Out-Null
Write-Host "Allowed inbound TCP $Port from $RemoteAddress."

# Windows may have auto-created a broad allow rule the first time RLBotServer.exe ran
# (the "allow access" popup). Allow rules add up, so a broad one would undo this restriction.
Write-Host "`nOther inbound allow rules that mention RLBot (review / disable any that aren't scoped):"
$others = Get-NetFirewallRule -Direction Inbound -Action Allow -Enabled True |
    Where-Object { $_.DisplayName -ne $RuleName -and $_.DisplayName -match "RLBot" }
if ($others) {
    $others | Format-Table DisplayName, Profile, Enabled -AutoSize
    Write-Host "To disable one:  Disable-NetFirewallRule -DisplayName '<name>'"
} else {
    Write-Host "  (none found)"
}
