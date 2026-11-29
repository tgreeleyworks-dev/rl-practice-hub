<#
  RLBot LAN launcher: one window to check setup, pick bots, and add them to your hosted LAN match.
  Start it with "RLBot LAN.cmd" (no console window).
#>
Add-Type -AssemblyName PresentationFramework, PresentationCore, WindowsBase

# The launcher runs with no console, so any crash must be shown in a message box (and logged).
trap {
    $log = Join-Path $env:LOCALAPPDATA "RLBot5\lan-run\launcher-error.log"
    try { "$(Get-Date)  $_`r`n$($_.ScriptStackTrace)" | Out-File $log -Append -Encoding utf8 } catch { }
    [Windows.MessageBox]::Show("RLBot LAN hit an error:`n`n$_`n`nDetails were saved to:`n$log", "RLBot LAN", "OK", "Error") | Out-Null
    exit 1
}

$Root     = Split-Path $PSScriptRoot -Parent
$Tools    = Join-Path $Root "tools"
$GuiPy    = Join-Path $env:LOCALAPPDATA "RLBotGUIX\Python311\python.exe"
$GuiExe   = Join-Path $env:LOCALAPPDATA "RLBotGUIX\rlbotguilauncher.exe"
$V5Py     = Join-Path $env:LOCALAPPDATA "RLBot5\lan-v5env\Scripts\python.exe"
$RunDir   = Join-Path $env:LOCALAPPDATA "RLBot5\lan-run"      # short path, outside this folder
$Settings = Join-Path $RunDir "launcher-settings.json"
$Radmin   = Join-Path ${env:ProgramFiles(x86)} "Radmin VPN\RvRvpnGui.exe"
New-Item -ItemType Directory -Force $RunDir | Out-Null

# --------------------------------------------------------------------------- UI
[xml]$xaml = @'
<Window xmlns="http://schemas.microsoft.com/winfx/2006/xaml/presentation"
        xmlns:x="http://schemas.microsoft.com/winfx/2006/xaml"
        Title="RLBot LAN" Width="560" SizeToContent="Height" ResizeMode="CanMinimize"
        WindowStartupLocation="CenterScreen" Background="#16181D" FontFamily="Segoe UI" FontSize="13">
  <Window.Resources>
    <Style TargetType="TextBlock"><Setter Property="Foreground" Value="#E6E8EC"/></Style>
    <Style x:Key="Muted" TargetType="TextBlock"><Setter Property="Foreground" Value="#8B93A1"/><Setter Property="FontSize" Value="12"/></Style>
    <Style x:Key="Section" TargetType="TextBlock"><Setter Property="Foreground" Value="#8B93A1"/><Setter Property="FontSize" Value="11"/><Setter Property="FontWeight" Value="SemiBold"/><Setter Property="Margin" Value="0,0,0,8"/></Style>
    <Style x:Key="Card" TargetType="Border"><Setter Property="Background" Value="#1F232A"/><Setter Property="CornerRadius" Value="10"/><Setter Property="Padding" Value="16"/><Setter Property="Margin" Value="0,0,0,12"/></Style>
    <Style TargetType="Button">
      <Setter Property="Foreground" Value="#E6E8EC"/><Setter Property="Background" Value="#2B313A"/><Setter Property="BorderThickness" Value="0"/>
      <Setter Property="Padding" Value="12,6"/><Setter Property="Cursor" Value="Hand"/>
      <Setter Property="Template"><Setter.Value><ControlTemplate TargetType="Button">
        <Border x:Name="b" Background="{TemplateBinding Background}" CornerRadius="6" Padding="{TemplateBinding Padding}">
          <ContentPresenter HorizontalAlignment="Center" VerticalAlignment="Center"/></Border>
        <ControlTemplate.Triggers>
          <Trigger Property="IsMouseOver" Value="True"><Setter TargetName="b" Property="Opacity" Value="0.85"/></Trigger>
          <Trigger Property="IsEnabled" Value="False"><Setter TargetName="b" Property="Opacity" Value="0.4"/></Trigger>
        </ControlTemplate.Triggers></ControlTemplate></Setter.Value></Setter>
    </Style>
    <Style x:Key="Primary" TargetType="Button" BasedOn="{StaticResource {x:Type Button}}">
      <Setter Property="Background" Value="#2F7CF6"/><Setter Property="FontWeight" Value="SemiBold"/><Setter Property="Padding" Value="16,10"/></Style>
    <Style TargetType="RadioButton"><Setter Property="Foreground" Value="#E6E8EC"/><Setter Property="Margin" Value="0,0,16,0"/></Style>
    <Style TargetType="CheckBox"><Setter Property="Foreground" Value="#8B93A1"/></Style>
    <Style TargetType="ComboBox"><Setter Property="Margin" Value="0,0,0,6"/><Setter Property="Height" Value="28"/></Style>
  </Window.Resources>

  <StackPanel Margin="20">
    <TextBlock Text="RLBot LAN" FontSize="22" FontWeight="SemiBold"/>
    <TextBlock Style="{StaticResource Muted}" Margin="0,2,0,16"
               Text="Host a LAN match with Rocket Plugin, have your buddy join, then add bots here."/>

    <!-- Status -->
    <Border Style="{StaticResource Card}">
      <StackPanel>
        <TextBlock Style="{StaticResource Section}" Text="SETUP"/>
        <Grid>
          <Grid.ColumnDefinitions><ColumnDefinition Width="22"/><ColumnDefinition/><ColumnDefinition Width="Auto"/></Grid.ColumnDefinitions>
          <Grid.RowDefinitions><RowDefinition Height="32"/><RowDefinition Height="32"/><RowDefinition Height="32"/><RowDefinition Height="32"/></Grid.RowDefinitions>
          <TextBlock x:Name="VpnDot" Grid.Row="0" VerticalAlignment="Center" FontSize="14"/>
          <TextBlock x:Name="VpnText" Grid.Row="0" Grid.Column="1" VerticalAlignment="Center"/>
          <StackPanel Grid.Row="0" Grid.Column="2" Orientation="Horizontal">
            <Button x:Name="CopyJoin" Content="Copy join info" Margin="0,0,6,0"/>
            <Button x:Name="OpenRadmin" Content="Radmin"/>
          </StackPanel>
          <TextBlock x:Name="RpDot" Grid.Row="1" VerticalAlignment="Center" FontSize="14"/>
          <TextBlock x:Name="RpText" Grid.Row="1" Grid.Column="1" Grid.ColumnSpan="2" VerticalAlignment="Center"/>
          <TextBlock x:Name="BotDot" Grid.Row="2" VerticalAlignment="Center" FontSize="14"/>
          <TextBlock x:Name="BotText" Grid.Row="2" Grid.Column="1" VerticalAlignment="Center"/>
          <Button x:Name="Repair" Grid.Row="2" Grid.Column="2" Content="Install / Repair"/>
          <TextBlock x:Name="RlDot" Grid.Row="3" VerticalAlignment="Center" FontSize="14"/>
          <TextBlock x:Name="RlText" Grid.Row="3" Grid.Column="1" Grid.ColumnSpan="2" VerticalAlignment="Center"/>
        </Grid>
      </StackPanel>
    </Border>

    <!-- Lineup -->
    <Border Style="{StaticResource Card}">
      <StackPanel>
        <TextBlock Style="{StaticResource Section}" Text="BOTS"/>
        <StackPanel Orientation="Horizontal" Margin="0,0,0,10">
          <RadioButton x:Name="SetV5" Content="New bots (Rain, Chronos, Seer...)" GroupName="set" IsChecked="True"/>
          <RadioButton x:Name="SetClassic" Content="Classic bots" GroupName="set"/>
        </StackPanel>
        <StackPanel Orientation="Horizontal" Margin="0,0,0,12">
          <TextBlock Text="You play" VerticalAlignment="Center" Margin="0,0,10,0"/>
          <RadioButton x:Name="YouBlue" Content="Blue" GroupName="you" IsChecked="True"/>
          <RadioButton x:Name="YouOrange" Content="Orange" GroupName="you"/>
          <CheckBox x:Name="TeamOnly" Content="Team-play bots only" IsChecked="True" VerticalAlignment="Center" Margin="12,0,0,0"/>
        </StackPanel>
        <Grid>
          <Grid.ColumnDefinitions><ColumnDefinition/><ColumnDefinition Width="16"/><ColumnDefinition/></Grid.ColumnDefinitions>
          <StackPanel Grid.Column="0">
            <TextBlock Text="BLUE" Foreground="#5AA2FF" FontWeight="SemiBold" Margin="0,0,0,6"/>
            <ComboBox x:Name="B1"/><ComboBox x:Name="B2"/><ComboBox x:Name="B3"/>
          </StackPanel>
          <StackPanel Grid.Column="2">
            <TextBlock Text="ORANGE" Foreground="#FF9F43" FontWeight="SemiBold" Margin="0,0,0,6"/>
            <ComboBox x:Name="O1"/><ComboBox x:Name="O2"/><ComboBox x:Name="O3"/>
          </StackPanel>
        </Grid>
        <StackPanel x:Name="KiloRow" Orientation="Horizontal" Margin="0,4,0,0">
          <TextBlock Text="Kilobyte plays at" VerticalAlignment="Center" Margin="0,0,10,6"/>
          <ComboBox x:Name="KiloRank" Width="190"/>
        </StackPanel>
        <TextBlock Style="{StaticResource Muted}" Margin="0,6,0,0" TextWrapping="Wrap"
                   Text="Strongest bots are listed first. Skill levels are rough estimates. Your buddy isn't listed: they join in-game and take the other team's open spot."/>
      </StackPanel>
    </Border>

    <Grid>
      <Grid.ColumnDefinitions><ColumnDefinition/><ColumnDefinition Width="10"/><ColumnDefinition/></Grid.ColumnDefinitions>
      <Button x:Name="StartRL" Grid.Column="0" Style="{StaticResource Primary}" Background="#2B313A" Content="1.  Start Rocket League"/>
      <Button x:Name="Spawn" Grid.Column="2" Style="{StaticResource Primary}" Content="3.  Add bots to my match"/>
    </Grid>
    <TextBlock Style="{StaticResource Muted}" Margin="0,8,0,0" TextWrapping="Wrap"
               Text="2.  In Rocket League press Home (Rocket Plugin) and Host a match. Your buddy joins it, then add the bots."/>
    <TextBlock x:Name="Footer" Style="{StaticResource Muted}" Margin="0,10,0,0" TextWrapping="Wrap"/>
  </StackPanel>
</Window>
'@

$win = [Windows.Markup.XamlReader]::Load((New-Object System.Xml.XmlNodeReader $xaml))
$ui = @{}
$xaml.SelectNodes("//*[@*[local-name()='Name']]") | ForEach-Object {
    $n = $_.Attributes | Where-Object LocalName -eq "Name" | Select-Object -First 1 -ExpandProperty Value
    $ui[$n] = $win.FindName($n)
}
$Slots = @($ui.B1, $ui.B2, $ui.B3, $ui.O1, $ui.O2, $ui.O3)
$Green = "#3DDC84"; $Red = "#FF5C5C"; $Amber = "#F5B942"
function Set-Dot($dot, $color) { $dot.Text = [char]0x25CF; $dot.Foreground = $color }

# --------------------------------------------------------------------------- status
function Get-RadminIp {
    (Get-NetIPAddress -AddressFamily IPv4 -ErrorAction SilentlyContinue |
        Where-Object { $_.InterfaceAlias -like "Radmin*" -and $_.IPAddress -like "26.*" } |
        Select-Object -First 1).IPAddress
}

function Update-Status {
    $script:RadminIp = Get-RadminIp
    if ($script:RadminIp) { Set-Dot $ui.VpnDot $Green; $ui.VpnText.Text = "Radmin VPN  -  your IP $($script:RadminIp)" }
    elseif (Test-Path $Radmin) { Set-Dot $ui.VpnDot $Amber; $ui.VpnText.Text = "Radmin VPN installed, not connected" }
    else { Set-Dot $ui.VpnDot $Red; $ui.VpnText.Text = "Radmin VPN not installed (Install / Repair)" }
    $ui.CopyJoin.IsEnabled = [bool]$script:RadminIp

    $rp = Test-Path (Join-Path $env:APPDATA "bakkesmod\bakkesmod\plugins\RocketPlugin.dll")
    if ($rp) { Set-Dot $ui.RpDot $Green; $ui.RpText.Text = "Rocket Plugin installed" }
    else { Set-Dot $ui.RpDot $Red; $ui.RpText.Text = "Rocket Plugin missing  -  in BakkesMod: F2 > Plugins > Install by ID 26" }
}

function Load-Bots {
    $script:Bots = @()
    if (Test-Path $GuiPy) {
        try {
            $json = (& $GuiPy -I (Join-Path $Tools "bot_catalog.py") 2>$null) -join ""
            # Windows PowerShell returns a JSON array as ONE object; pipe it to unroll into items.
            $parsed = $json | ConvertFrom-Json
            $script:Bots = @($parsed | ForEach-Object { $_ })
        } catch { }
    }
    $v5 = @($script:Bots | Where-Object set -eq "v5")
    $cl = @($script:Bots | Where-Object set -eq "classic")
    $clBad = @($cl | Where-Object { -not $_.ready }).Count
    $v5Env = Test-Path $V5Py
    if ($script:Bots.Count -eq 0) { Set-Dot $ui.BotDot $Red; $ui.BotText.Text = "No bots found  -  open RLBotGUI once, then Install / Repair" }
    elseif ($clBad -or -not $v5Env) {
        Set-Dot $ui.BotDot $Amber
        $ui.BotText.Text = "$($v5.Count) new + $($cl.Count) classic bots  -  " + $(if (-not $v5Env) { "run Install / Repair" } else { "$clBad need Install / Repair" })
    } else { Set-Dot $ui.BotDot $Green; $ui.BotText.Text = "$($v5.Count) new + $($cl.Count) classic bots ready" }
}

# --------------------------------------------------------------------------- Rocket League
# RLBot needs the game started with its controller arguments. Running RocketLeague.exe directly
# (the way RLBot v5 does it) also skips Easy Anti-Cheat, which is what lets BakkesMod inject.
$RlArgs   = "-rlbot RLBot_ControllerURL=127.0.0.1:23233 RLBot_PacketSendRate=240 -nomovie"
$Bakkes   = Join-Path $env:ProgramFiles "BakkesMod\BakkesMod.exe"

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

# "off" | "rlbot" (ready) | "eac" (started with anti-cheat: BakkesMod & bots can't attach) | "plain"
function Get-RlState {
    $p = Get-CimInstance Win32_Process -Filter "Name='RocketLeague.exe'" -ErrorAction SilentlyContinue | Select-Object -First 1
    if (-not $p) { return "off" }
    if ($p.CommandLine -match "RLBot_ControllerURL") { return "rlbot" }
    if (-not $p.CommandLine -or (Get-Process EasyAntiCheat_EOS -ErrorAction SilentlyContinue)) { return "eac" }
    "plain"
}

function Update-RlStatus {
    $script:RlState = Get-RlState
    switch ($script:RlState) {
        "off"   { Set-Dot $ui.RlDot $Amber; $ui.RlText.Text = "Rocket League not running  -  click Start Rocket League" }
        "rlbot" { Set-Dot $ui.RlDot $Green; $ui.RlText.Text = "Rocket League running in RLBot mode (no anti-cheat)" }
        "eac"   { Set-Dot $ui.RlDot $Red;   $ui.RlText.Text = "Rocket League is running WITH anti-cheat  -  restart it here" }
        "plain" { Set-Dot $ui.RlDot $Red;   $ui.RlText.Text = "Rocket League wasn't started in RLBot mode  -  restart it here" }
    }
    $ui.StartRL.Content = if ($script:RlState -eq "rlbot") { "Rocket League is running" } elseif ($script:RlState -eq "off") { "1.  Start Rocket League" } else { "1.  Restart Rocket League" }
    $ui.StartRL.IsEnabled = $script:RlState -ne "rlbot"
}

function Start-RocketLeague {
    $rl = Find-RocketLeague
    if (-not $rl) { $ui.Footer.Text = "Couldn't find RocketLeague.exe (Steam or Epic)."; return }

    if ($script:RlState -in "eac", "plain") {
        $ok = [Windows.MessageBox]::Show("Rocket League is open but wasn't started for RLBot (anti-cheat blocks BakkesMod and the bots).`n`nClose it and restart it the right way?", "RLBot LAN", "YesNo", "Question")
        if ($ok -ne "Yes") { return }
        Get-Process RocketLeague -ErrorAction SilentlyContinue | Stop-Process -Force -ErrorAction SilentlyContinue
        Start-Sleep 3
        if (Get-Process RocketLeague -ErrorAction SilentlyContinue) {
            $ui.Footer.Text = "Couldn't close Rocket League (anti-cheat protects it). Quit it from its menu, then click Start again."; return
        }
    }

    # BakkesMod injects automatically once the game is up. Restart it if it's already open: after a
    # failed injection (e.g. the game had anti-cheat on) it stays stuck and won't retry by itself.
    if (Test-Path $Bakkes) {
        Get-Process BakkesMod -ErrorAction SilentlyContinue | Stop-Process -Force -ErrorAction SilentlyContinue
        Start-Process $Bakkes
    }

    if ($rl.store -eq "Steam") {
        if (-not (Get-Process steam -ErrorAction SilentlyContinue)) {
            Start-Process "steam://open/main"; $ui.Footer.Text = "Starting Steam first..."
            for ($i = 0; $i -lt 30 -and -not (Get-Process steam -ErrorAction SilentlyContinue); $i++) { Start-Sleep 1 }
            Start-Sleep 5
        }
        # Lets the game talk to Steam (login, cars) when launched directly instead of through Steam.
        $env:SteamAppId = "252950"; $env:SteamGameId = "252950"
    }
    Start-Process -FilePath $rl.exe -ArgumentList $RlArgs -WorkingDirectory (Split-Path $rl.exe)
    $ui.Footer.Text = "Rocket League is starting ($($rl.store), no anti-cheat). When it's up: Home > Host."
}

# --------------------------------------------------------------------------- lineup
function Get-Saved {
    if (-not (Test-Path $Settings)) { return $null }   # first run: nothing saved yet
    try { Get-Content $Settings -Raw -ErrorAction Stop | ConvertFrom-Json } catch { $null }
}

# Rough skill estimates (community consensus / the bot's own notes - not verified human ranks).
# score orders the list strongest-first; bots not listed here show no rating and sort last.
$Skill = [ordered]@{
    "Nexto"          = @{ s = 20; t = "GC-SSL" }
    "Nexto (Toxic!)" = @{ s = 20; t = "GC-SSL, trash talks" }
    "Kilobyte"       = @{ s = 19; t = "any rank: set below" }
    "Ripple v1.1"    = @{ s = 18; t = "SSL-trained, human reaction time" }
    "Ripple v1.0"    = @{ s = 18; t = "SSL-trained, human reaction time" }
    "Necto"          = @{ s = 16; t = "Champ-GC" }
    "SeerV6 32400"   = @{ s = 15; t = "Champ" }
    "Seer v0"        = @{ s = 14; t = "Diamond-Champ" }
    "Nexto-EZ"       = @{ s = 12; t = "easier Nexto" }
}
function Get-Skill($name) {
    if ($Skill.Contains($name)) { return $Skill[$name] }
    if ($name -like "Kilobyte*") { return $Skill["Kilobyte"] }   # name carries its current rank, e.g. Kilobyte[Champ I]
    $null
}

# Kilobyte's rank scale (its --skill option): 0 = Auto, 1..21 = Bronze I..Grand Champion III, 22 = SSL.
$KiloRanks = New-Object System.Collections.Generic.List[string]
$KiloRanks.Add("Auto (keeps it close)")
foreach ($t in "Bronze", "Silver", "Gold", "Platinum", "Diamond", "Champion", "Grand Champion") { foreach ($d in "I", "II", "III") { $KiloRanks.Add("$t $d") } }
$KiloRanks.Add("SSL (full strength)")
$ui.KiloRank.ItemsSource = $KiloRanks
$ui.KiloRank.SelectedIndex = 21   # Grand Champion III

function Fill-Slots {
    $set = if ($ui.SetV5.IsChecked) { "v5" } else { "classic" }
    $ui.KiloRow.Visibility = if ($set -eq "v5") { "Visible" } else { "Collapsed" }
    $list = @($script:Bots | Where-Object { $_.set -eq $set -and $_.ready })
    if ($ui.TeamOnly.IsChecked) { $list = @($list | Where-Object team) }
    $script:ByName = @{}     # display text -> bot path
    $script:BaseOf = @{}     # display text -> plain bot name (what the lineup file stores)
    $script:DisplayOf = @{}  # plain name -> display text
    $names = New-Object System.Collections.Generic.List[string]
    $names.Add("(empty)")
    $sorted = $list | Sort-Object @{ e = { $k = Get-Skill $_.name; if ($k) { -$k.s } else { 0 } } }, name
    foreach ($b in $sorted) {
        $base = $b.name; $i = 2
        while ($script:DisplayOf.ContainsKey($base)) { $base = "$($b.name) ($i)"; $i++ }
        $k = Get-Skill $b.name
        $n = if ($k) { "$base   ($($k.t))" } else { $base }
        $script:ByName[$n] = $b.path; $script:BaseOf[$n] = $base; $script:DisplayOf[$base] = $n
        $names.Add($n)
    }
    $saved = Get-Saved
    $pick = if ($saved -and $saved.set -eq $set) { @($saved.slots) } else { @("Nexto", "", "", "Necto", "", "") }
    for ($i = 0; $i -lt 6; $i++) {
        $Slots[$i].ItemsSource = $names
        $want = if ($i -lt $pick.Count) { $pick[$i] } else { "" }
        $Slots[$i].SelectedItem = if ($want -and $script:DisplayOf.ContainsKey($want)) { $script:DisplayOf[$want] } else { "(empty)" }
    }
    $ui.Footer.Text = if ($set -eq "v5") { "New bots run on RLBot v5. Close the bot window (or press Enter in it) to remove them." }
                      else { "Classic bots run on RLBot v4, like RLBotGUI. Close the bot window to remove them." }
}

function Save-Lineup($set) {
    @{ set = $set; kilobyte = $ui.KiloRank.SelectedIndex; slots =@($Slots | ForEach-Object { if ($_.SelectedItem -and $script:BaseOf.ContainsKey($_.SelectedItem)) { $script:BaseOf[$_.SelectedItem] } else { "" } }) } |
        ConvertTo-Json | Set-Content $Settings -Encoding UTF8
}

# --------------------------------------------------------------------------- actions
$ui.CopyJoin.Add_Click({
    $text = "Join my Rocket League LAN match:`r`n1. Connect to my Radmin VPN network`r`n2. Start Rocket League WITHOUT anti-cheat (Steam: right-click > Launch without Anti-Cheat)`r`n3. Press Home (Rocket Plugin) > Join > IP $($script:RadminIp)  port 7777"
    [Windows.Clipboard]::SetText($text)
    $ui.Footer.Text = "Join info copied - paste it to your buddy."
})
$ui.OpenRadmin.Add_Click({ if (Test-Path $Radmin) { Start-Process $Radmin } else { $ui.Footer.Text = "Radmin VPN isn't installed - use Install / Repair." } })
$ui.StartRL.Add_Click({ Start-RocketLeague })
$ui.Repair.Add_Click({
    Start-Process powershell -ArgumentList "-NoProfile -ExecutionPolicy Bypass -NoExit -File `"$(Join-Path $Root 'install.ps1')`" -WithVpn"
    $ui.Footer.Text = "Installer opened in a new window. Reopen this launcher when it finishes."
})
$ui.SetV5.Add_Checked({ Fill-Slots }); $ui.SetClassic.Add_Checked({ Fill-Slots })
$ui.TeamOnly.Add_Checked({ Fill-Slots }); $ui.TeamOnly.Add_Unchecked({ Fill-Slots })

$ui.Spawn.Add_Click({
    $set = if ($ui.SetV5.IsChecked) { "v5" } else { "classic" }
    $pick = { param($c) if ($c.SelectedItem -and $c.SelectedItem -ne "(empty)") { $script:ByName[$c.SelectedItem] } }
    $blue = @($ui.B1, $ui.B2, $ui.B3 | ForEach-Object { & $pick $_ } | Where-Object { $_ })
    $orange = @($ui.O1, $ui.O2, $ui.O3 | ForEach-Object { & $pick $_ } | Where-Object { $_ })
    if (-not ($blue + $orange)) { $ui.Footer.Text = "Pick at least one bot."; return }
    Update-RlStatus
    if ($script:RlState -ne "rlbot") { $ui.Footer.Text = "Start Rocket League from here first (step 1), then host your match."; return }
    Save-Lineup $set

    # NoLaunch: the game is already running in RLBot mode; never let RLBot relaunch it (that would add anti-cheat).
    $lineup = @{ human_team = $(if ($ui.YouBlue.IsChecked) { 0 } else { 1 }); blue = $blue; orange = $orange; launcher = "NoLaunch"
                 kilobyte_skill = [int]$ui.KiloRank.SelectedIndex }
    $lineupFile = Join-Path $RunDir "lineup-$set.json"
    [IO.File]::WriteAllText($lineupFile, ($lineup | ConvertTo-Json), (New-Object Text.UTF8Encoding $false))

    if ($set -eq "v5") {
        if (-not (Test-Path $V5Py)) { $ui.Footer.Text = "RLBot v5 environment missing - run Install / Repair first."; return }
        $py = $V5Py; $script = Join-Path $Tools "spawn_v5.py"
    } else { $py = $GuiPy; $script = Join-Path $Tools "spawn_bots.py" }
    Start-Process -FilePath $py -ArgumentList "`"$script`" `"$lineupFile`"" -WorkingDirectory $RunDir
    $ui.Footer.Text = "Bot window opened. Keep it open while you play."
})

# --------------------------------------------------------------------------- go
Update-Status
Update-RlStatus
# Keep the Rocket League line live (it changes as the game starts/stops).
$timer = New-Object Windows.Threading.DispatcherTimer
$timer.Interval = [TimeSpan]::FromSeconds(3)
$timer.Add_Tick({ Update-RlStatus; Update-Status })
$timer.Start()
Set-Dot $ui.BotDot $Amber; $ui.BotText.Text = "Loading bots..."
$ui.Spawn.IsEnabled = $false
$script:Bots = @(); Fill-Slots

$win.Add_ContentRendered({
    # Always open centered on the MAIN monitor (with several screens it could land on a side one).
    $wa = [System.Windows.SystemParameters]::WorkArea
    $win.Left = $wa.Left + ($wa.Width - $win.ActualWidth) / 2
    $win.Top  = $wa.Top + [Math]::Max(0, ($wa.Height - $win.ActualHeight) / 2)
    # Started from a hidden console, so Windows won't focus it by default: pop it to the front once.
    $win.Topmost = $true; $win.Activate(); $win.Topmost = $false
    # Show the window first, then do the slow part (reading ~100 bot configs) so it never looks dead.
    $win.Dispatcher.BeginInvoke([Action]{
        Load-Bots
        $saved = Get-Saved
        if ($saved -and $saved.set -eq "classic") { $ui.SetClassic.IsChecked = $true }
        if ($saved -and $null -ne $saved.kilobyte -and [int]$saved.kilobyte -ge 0 -and [int]$saved.kilobyte -le 22) { $ui.KiloRank.SelectedIndex = [int]$saved.kilobyte }
        Fill-Slots
        $ui.Spawn.IsEnabled = $true
    }, [Windows.Threading.DispatcherPriority]::Background) | Out-Null
})
[void]$win.ShowDialog()
