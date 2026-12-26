# puts the Blackwing play-test map into Kronos, or takes it out again (-Remove). Changes nothing else.
param([string]$Game = "", [switch]$Remove, [switch]$KeepOthers, [switch]$OthersOff, [string]$Map = "", [string]$NachtVersion = "", [switch]$Switch, [switch]$Copy)
$ErrorActionPreference = "Stop"
$asked = -not $Game
$here = Split-Path -Parent $MyInvocation.MyCommand.Path
function Stop-Here($t) { Write-Host ""; Write-Host $t -ForegroundColor Yellow; exit 1 }
function Big-Stop($lines) {
    Write-Host ""
    Write-Host "  ============================================================" -ForegroundColor Red
    foreach ($l in $lines) { Write-Host ("  " + $l) -ForegroundColor Yellow }
    Write-Host "  ============================================================" -ForegroundColor Red
    Write-Host ""
    exit 1
}
if (Get-Process -Name "cod25-cod" -ErrorAction SilentlyContinue) { Stop-Here "BO7 is running. Close it, then start this again." }
if (Get-Process -Name "KronosLauncher" -ErrorAction SilentlyContinue) { Stop-Here "KronosLauncher is running. Close it too, then start this again. Nothing was changed." }
if (-not $Game) {
    foreach ($d in (Get-PSDrive -PSProvider FileSystem)) {
        foreach ($n in "BO7 Kronos", "Kronos", "Games\BO7 Kronos", "Games\Kronos") {
            $p = Join-Path $d.Root $n
            if (-not $Game -and (Test-Path (Join-Path $p "cod25\kronos\mods"))) { $Game = $p }
        }
    }
}
if (-not $Game) { $Game = (Read-Host "Where is BO7 with Kronos? Paste the folder that has KronosLauncher.exe in it").Trim('"') }
foreach ($up in "", "..", "..\..", "..\..\..") { $p = Join-Path $Game $up; if (Test-Path (Join-Path $p "cod25\kronos")) { $Game = (Resolve-Path $p).ProviderPath; break } }  # cod25, kronos or mods pasted: fine too
$k = Join-Path $Game "cod25\kronos"; $mods = Join-Path $k "mods"
if ((Test-Path $k) -and -not (Test-Path $mods)) { New-Item -ItemType Directory $mods | Out-Null }
if (-not (Test-Path $mods)) { Stop-Here "No Kronos in $Game (cod25\kronos\mods is missing). Start Kronos once, then try again." }
Write-Host "BO7: $Game"
$list = [IO.File]::ReadAllText((Join-Path $here "files.json")) | ConvertFrom-Json
$keep = Join-Path $k "blackwing_playtest"; $note = Join-Path $keep $list.note; $audio = Join-Path $k "Assets\Audio"; $cfg = Join-Path $k "mods.json"
$luaName = "blackwing_native_modes_post.lua"; $menu = Join-Path $mods "blackwing_menu\lua\$luaName"
function Write-Text($p, $t) { [IO.File]::WriteAllText($p, $t, (New-Object Text.UTF8Encoding($false))) }
function Set-Mods($on, $off, $disabled = @()) {
    if (Test-Path $cfg) { $j = [IO.File]::ReadAllText($cfg) | ConvertFrom-Json } else { $j = New-Object PSObject }
    if (-not $j.PSObject.Properties["enabled"]) { $j | Add-Member NoteProperty enabled (New-Object PSObject) }
    foreach ($m in $off) { $j.enabled.PSObject.Properties.Remove($m) }
    foreach ($m in $on) { $j.enabled | Add-Member NoteProperty $m $true -Force }
    foreach ($m in $disabled) { $j.enabled | Add-Member NoteProperty $m $false -Force }
    Write-Text $cfg ($j | ConvertTo-Json -Depth 20)
}

# rev 7: the Nacht version (classic|enhanced) is ONE key in kronos\blackwing_own_maps_cfg\settings.json. We keep every other key, save the old file, and REMOVE puts the key back.
$setFile = Join-Path $k "blackwing_own_maps_cfg\settings.json"; $setKey = "bw_nacht_ver"
function Read-Setting { if (-not (Test-Path $setFile)) { return $null }; try { return [IO.File]::ReadAllText($setFile) | ConvertFrom-Json } catch { Stop-Here "Your file $setFile can not be read. Nothing was changed." } }
function Set-Setting($val) {
    $created = -not (Test-Path $setFile); $prev = $null
    $j = Read-Setting
    if ($created) { New-Item -ItemType Directory -Force (Split-Path $setFile) | Out-Null; $j = New-Object PSObject }
    else { New-Item -ItemType Directory -Force $keep | Out-Null; $bk = Join-Path $keep "settings_before.json"; if (-not (Test-Path $bk)) { Copy-Item -LiteralPath $setFile $bk } }
    if ($j.PSObject.Properties[$setKey]) { $prev = [string]$j.$setKey }
    $j | Add-Member NoteProperty $setKey $val -Force
    Write-Text $setFile ($j | ConvertTo-Json -Depth 20)
    return @{ setting_key = $setKey; setting_prev = $prev; setting_created = $created }
}
function Restore-Setting($r) {
    if (-not $r.PSObject.Properties["setting_key"] -or -not $r.setting_key) { return }
    $j = Read-Setting; if (-not $j) { return }
    if ($null -ne $r.setting_prev) { $j | Add-Member NoteProperty $r.setting_key ([string]$r.setting_prev) -Force } else { $j.PSObject.Properties.Remove($r.setting_key) }
    if ($r.setting_created -and @($j.PSObject.Properties).Count -eq 0) { Remove-Item -Force -LiteralPath $setFile -Confirm:$false } else { Write-Text $setFile ($j | ConvertTo-Json -Depth 20) }
}
# Other mods can crash BO7 while our map loads (12-04, a friend: the old Ztron loader pdh.dll / ztron_share.dll). They are only switched off, and REMOVE switches them on again.
$side = Join-Path $keep "others_off"; $sideNote = Join-Path $side "others.json"; $game25 = Join-Path $Game "cod25"
$loaders = "pdh.dll", "hid.dll", "tbs.dll", "ztron_share.dll"
function Get-Others {
    @(Get-ChildItem -LiteralPath $mods -Directory | Where-Object { $_.Name -notmatch '^(bw_own_[a-z0-9_]+|bw_walk_[a-z0-9_]+|blackwing_own_maps|blackwing_bo3guns|bw_map_list|bw_guns_[a-z]+|bw_class_guns|bw_class_guns_start|bw_friend_heroes|bw_hero_gsc|bw_net_[a-z0-9_]+|bw_box_[a-z0-9]+|bw_zombie_walk|bw_toontown[a-z0-9_]*|stock_mod_zones|blackwing_menu)$' } | ForEach-Object { $_.Name })
}
function Set-OthersOff {
    if (Test-Path $sideNote) { return }
    New-Item -ItemType Directory -Force $side | Out-Null
    if (Test-Path $cfg) { $j = [IO.File]::ReadAllText($cfg) | ConvertFrom-Json } else { $j = New-Object PSObject }
    if (-not $j.PSObject.Properties["enabled"]) { $j | Add-Member NoteProperty enabled (New-Object PSObject) }
    $was = @{}; $dlls = @()
    foreach ($m in Get-Others) {
        if ($j.enabled.PSObject.Properties[$m]) { $was[$m] = [bool]$j.enabled.$m } else { $was[$m] = "none" }
    }
    foreach ($d in $loaders) { if (Test-Path (Join-Path $game25 $d)) { $dlls += $d } }
    Write-Text $sideNote (@{ mods = $was; dlls = $dlls } | ConvertTo-Json)
    foreach ($d in $dlls) { Move-Item -LiteralPath (Join-Path $game25 $d) (Join-Path $side $d) -Force }
    foreach ($m in $was.Keys) { $j.enabled | Add-Member NoteProperty $m $false -Force }
    Write-Text $cfg ($j | ConvertTo-Json -Depth 20)
    Write-Host ("Switched off until REMOVE: {0} mods, {1} loader files" -f $was.Count, $dlls.Count)
}
function Set-OthersBack {
    if (-not (Test-Path $sideNote)) { return }
    $r = [IO.File]::ReadAllText($sideNote) | ConvertFrom-Json
    foreach ($d in $r.dlls) {
        $a = Join-Path $side $d; $b = Join-Path $game25 $d
        if ((Test-Path $a) -and -not (Test-Path $b)) { Move-Item -LiteralPath $a $b }
    }
    if (Test-Path $cfg) {
        $j = [IO.File]::ReadAllText($cfg) | ConvertFrom-Json
        foreach ($x in $r.mods.PSObject.Properties) {
            if ($x.Value -is [string]) { $j.enabled.PSObject.Properties.Remove($x.Name) } else { $j.enabled | Add-Member NoteProperty $x.Name ([bool]$x.Value) -Force }
        }
        Write-Text $cfg ($j | ConvertTo-Json -Depth 20)
    }
    Remove-Item -Force -LiteralPath $sideNote -Confirm:$false
    Write-Host "Your other mods are switched on again."
}
# Stock Mod Zones puts each mod.ff beside the exe (kmod_<mod>.ff, ww_kmod_..., eng_kmod_...) and keeps a list of them in its own folder. Without the list it calls a left file
# "somebody else's" and loads nothing of that mod: the player stays in the BO7 map below (12-04, seen live). So ours go away with our mods, it puts them there again by itself.
function Clear-Placed($names) {
    foreach ($f in @(Get-ChildItem -LiteralPath $game25 -Filter "*kmod_bw_*.ff" -File -ErrorAction SilentlyContinue)) {
        if ($f.Name -match '^([a-z]{2,4}_)?kmod_(bw_(own|walk|guns|net|box)_[a-z0-9_]+|bw_zombie_walk|bw_toontown[a-z0-9_]*|bw_class_guns|bw_class_guns_start|bw_map_list)\.ff$' -and @($names) -contains $Matches[2]) { Remove-Item -Force -LiteralPath $f.FullName -Confirm:$false }
    }
}
function Clear-Level {
    foreach ($z in @($list.level_files)) {
        $f = Join-Path $game25 "$z.ff"
        if ($z -match '^((srv|techsets|ww|eng|jp)_)?zm_bw_[a-z0-9_]+$' -and (Test-Path -LiteralPath $f)) { Remove-Item -Force -LiteralPath $f -Confirm:$false }
    }
}
# small data folders in kronos\ that our gun script reads. One of the same name steps aside, REMOVE brings it back.
$storeBefore = Join-Path $keep "store_before"
function Set-Store {
    foreach ($s in @($list.store)) {
        if ($s -notmatch '^blackwing_[a-z0-9_]+$') { continue }
        $p = Join-Path $k $s; $b = Join-Path $storeBefore $s
        if (Test-Path $p) { New-Item -ItemType Directory -Force $storeBefore | Out-Null; if (Test-Path $b) { Remove-Item -Recurse -Force -LiteralPath $p -Confirm:$false } else { Move-Item -LiteralPath $p $b } }
        New-Item -ItemType Directory -Force $storeBefore | Out-Null; New-Item -ItemType File -Force (Join-Path $storeBefore "$s.ours") | Out-Null
        Copy-Item -Recurse -LiteralPath (Join-Path $here "store\$s") $p
    }
}
function Reset-Store($r) {
    if (-not $r.PSObject.Properties["store"]) { return }
    foreach ($s in @($r.store)) {
        if ($s -notmatch '^blackwing_[a-z0-9_]+$') { continue }
        $p = Join-Path $k $s; $b = Join-Path $storeBefore $s
        $mark = Join-Path $storeBefore "$s.ours"
        if ($r.PSObject.Properties["store_marks"] -and -not (Test-Path $mark) -and -not (Test-Path $b)) { continue }   # the install stopped before it touched this one: it is yours
        if (Test-Path $p) { Remove-Item -Recurse -Force -LiteralPath $p -Confirm:$false }   # the install note names it, so it is ours: out even when an older pack left no marker
        if (Test-Path $b) { Move-Item -LiteralPath $b $p }
        if (Test-Path $mark) { Remove-Item -Force -LiteralPath $mark -Confirm:$false }
    }
}
function Get-AudioBefore { Join-Path $keep ("audio_before_" + [IO.Path]::GetFileNameWithoutExtension($note)) }
function Remove-Ours {
    if (-not (Test-Path $note)) { return $false }
    $r = [IO.File]::ReadAllText($note) | ConvertFrom-Json
    foreach ($m in $r.folders) {
        $p = Join-Path $mods $m
        if ($m -match '^(bw_own_[a-z0-9_]+|bw_walk_[a-z0-9_]+|blackwing_own_maps|blackwing_bo3guns|bw_map_list|bw_guns_[a-z]+|bw_class_guns|bw_class_guns_start|bw_friend_heroes|bw_hero_gsc|bw_net_[a-z0-9_]+|bw_box_[a-z0-9]+|bw_zombie_walk|bw_toontown[a-z0-9_]*)$' -and (Test-Path $p)) { Remove-Item -Recurse -Force -LiteralPath $p -Confirm:$false }
    }
    foreach ($m in $r.audio) {
        $p = Join-Path $audio $m
        if ($m -match '^bw_[a-z0-9_]+$' -and (Test-Path $p)) { Remove-Item -Recurse -Force -LiteralPath $p -Confirm:$false }
        $b = Join-Path (Get-AudioBefore) $m                  # the sound folder that was there before comes back
        if ((Test-Path $b) -and -not (Test-Path $p)) { Move-Item -LiteralPath $b $p }
    }
    $old = Join-Path $keep $luaName
    if ($r.menu -ne $false -and (Test-Path $old) -and (Test-Path $menu)) { Copy-Item -LiteralPath $old $menu -Force }
    $off = @($r.folders)
    $other = @(Get-ChildItem -LiteralPath $keep -Filter "installed*.json" | Where-Object { $_.FullName -ne $note })
    if ($r.loader -and $other.Count) {                       # another play-test package still needs the loader: it takes it over
        $x = [IO.File]::ReadAllText($other[0].FullName) | ConvertFrom-Json
        $x | Add-Member NoteProperty loader $true -Force; Write-Text $other[0].FullName ($x | ConvertTo-Json); $r.loader = $false
    }
    if ($r.PSObject.Properties["loader"] -and $r.loader) {
        $off += "stock_mod_zones"; $p = Join-Path $mods "stock_mod_zones"; $d = Join-Path $Game "cod25\d3dcompiler_47.dll"; $o = Join-Path $keep "d3dcompiler_47.before.dll"
        $was = Join-Path $keep "stock_mod_zones.before"; $lst = Join-Path $p "placed_files.txt"
        if ((Test-Path $was) -and (Test-Path $lst)) { Copy-Item -LiteralPath $lst (Join-Path $was "placed_files.txt") -Force }
        if (Test-Path $p) { Remove-Item -Recurse -Force -LiteralPath $p -Confirm:$false }
        if (Test-Path $was) { Move-Item -LiteralPath $was $p; $off = @($off | Where-Object { $_ -ne "stock_mod_zones" }) }
        if (Test-Path $o) { Move-Item -LiteralPath $o $d -Force } elseif (Test-Path $d) { Remove-Item -Force -LiteralPath $d -Confirm:$false }
    }
    Clear-Placed $r.folders
    Clear-Level
    Reset-Store $r
    Set-Mods @() $off
    Restore-Setting $r
    Remove-Item -Force -LiteralPath $note -Confirm:$false
    return $true
}
if ($Remove) {
    $did = Remove-Ours
    if (-not @(Get-ChildItem -LiteralPath $keep -Filter "installed*.json" -ErrorAction SilentlyContinue).Count) { Set-OthersBack }
    if ($did) { Write-Host "$($list.title): out of BO7. Your own mods are as before." -ForegroundColor Green } else { Clear-Placed $list.folders; Clear-Level; Write-Host "Nothing of it is installed." }
    exit 0
}
$groups = $null; if ($list.PSObject.Properties["groups"]) { $groups = $list.groups }
$gnames = @(); if ($groups) { $gnames = @($groups.PSObject.Properties | ForEach-Object { $_.Name }) }
function Folders-Of($g) { @($groups.$g) }
function Other-Folders($g) { @($gnames | Where-Object { $_ -ne $g } | ForEach-Object { Folders-Of $_ }) }
$prevNote = $null; if ($groups -and (Test-Path $note)) { $prevNote = [IO.File]::ReadAllText($note) | ConvertFrom-Json }
if ($Switch -and $prevNote -and $prevNote.PSObject.Properties["mode"] -and $prevNote.mode -eq "copy") { $Copy = $true }          # a switch keeps the way it was installed
if ($groups) {
    if (-not $Map -and $Switch -and $prevNote -and $prevNote.PSObject.Properties["map"]) { $Map = @($gnames | Where-Object { $_ -ne $prevNote.map })[0] }   # SWITCH with no name: the other map
    if (-not $Map -and $asked) {
        Write-Host ""; Write-Host "Which map do you want to play now?"; $i = 0
        foreach ($g in $gnames) { $i++; Write-Host ("  {0} = {1}" -f $i, $g) }
        $a = (Read-Host "Type the number").Trim(); if ($a -match '^\d+$' -and [int]$a -ge 1 -and [int]$a -le $gnames.Count) { $Map = $gnames[[int]$a - 1] }
    }
    if (-not $Map) { $Map = $gnames[0] }
    if ($gnames -notcontains $Map) { Stop-Here ("Unknown map '$Map'. Use one of: " + ($gnames -join ", ") + ". Nothing was changed.") }
    if ($Map -eq "nacht") {
        if (-not $NachtVersion -and $asked) { $a = (Read-Host "Nacht der Untoten: 1 = Classic (like Black Ops 3), 2 = Enhanced. Type 1 or 2 (Enter = Enhanced)").Trim(); if ($a -eq "1") { $NachtVersion = "classic" } }
        if (-not $NachtVersion) { $NachtVersion = "enhanced" }
        if ($NachtVersion -ne "classic" -and $NachtVersion -ne "enhanced") { Stop-Here "NachtVersion must be classic or enhanced. Nothing was changed." }
    }
}
function Show-Result($bad, $extra) {
    Write-Host ""
    if ($bad.Count) {
        Write-Host "  ============================================================" -ForegroundColor Red
        Write-Host "  NOT READY. Do not start the game yet." -ForegroundColor Red
        foreach ($b in $bad) { Write-Host ("  - " + $b) -ForegroundColor Yellow }
        Write-Host "  Send us a photo of this window. Then try INSTALL once more." -ForegroundColor Yellow
        Write-Host "  ============================================================" -ForegroundColor Red
        exit 1
    }
    Write-Host "  ============================================================" -ForegroundColor Green
    Write-Host "  READY. $($list.title) is in, and Stock Mod Zones is on." -ForegroundColor Green
    foreach ($x in $extra) { Write-Host ("  " + $x) -ForegroundColor Green }
    Write-Host "  Now: 1. Start KronosLauncher.exe" -ForegroundColor Green
    Write-Host "       2. $($list.way)" -ForegroundColor Green
    Write-Host "  The map loads by itself. If you land in a BO7 map instead: see the READ ME." -ForegroundColor Green
    Write-Host "  ============================================================" -ForegroundColor Green
    exit 0
}
function Check-Gate($map) {                               # never two maps on at once; the chosen map fully on
    $bad = @()
    try { $en = ([IO.File]::ReadAllText($cfg) | ConvertFrom-Json).enabled } catch { $en = $null }
    foreach ($g in $gnames) {
        $on = @(Folders-Of $g | Where-Object { $en -and $en.PSObject.Properties[$_] -and $en.$_ -eq $true })
        if ($g -eq $map) { if ($on.Count -ne @(Folders-Of $g | Where-Object { Test-Path (Join-Path $mods $_) }).Count) { $bad += "map $g is not fully switched on" } }
        elseif ($on.Count) { $bad += "zones of the other map ($g) are still switched on: " + ($on -join ", ") }
    }
    return $bad
}
if ($Switch -and $groups -and $prevNote -and $prevNote.PSObject.Properties["mode"] -and $prevNote.mode -eq "gate") {
    $mine = @($prevNote.folders | Where-Object { Test-Path (Join-Path $mods $_) })
    $off = @(Other-Folders $Map | Where-Object { $mine -contains $_ })
    $on = @($mine | Where-Object { $off -notcontains $_ }) + "stock_mod_zones"
    Set-Mods $on @() $off
    $rec = @{}; foreach ($p in $prevNote.PSObject.Properties) { $rec[$p.Name] = $p.Value }
    if ($Map -eq "nacht") { $s = Set-Setting $NachtVersion; foreach ($kk in $s.Keys) { $rec[$kk] = $s[$kk] } }
    else { Restore-Setting $prevNote; foreach ($kk in "setting_key", "setting_prev", "setting_created") { $rec.Remove($kk) } }
    $rec["map"] = $Map
    Write-Text $note ($rec | ConvertTo-Json -Depth 6)
    $bad = @(Check-Gate $Map)
    if (-not (Test-Path (Join-Path $mods "stock_mod_zones\mod.json")) -or -not (Test-Path (Join-Path $Game "cod25\d3dcompiler_47.dll"))) { $bad += "Stock Mod Zones is missing: run INSTALL again" }
    Show-Result $bad @(("Map switched on: $Map" + $(if ($Map -eq "nacht") { " ($NachtVersion)" } else { "" })), ("Switched off: " + ($off -join ", ")), "Everyone in the lobby must have the SAME map switched on.")
}
$smz0 = Join-Path $mods "stock_mod_zones"; $bundled = Test-Path (Join-Path $here "stock_mod_zones_by_its_maker\d3dcompiler_47.dll"); $want0 = [version]"4.51"; $have0 = $null
if ((Test-Path (Join-Path $smz0 "mod.json")) -and (Test-Path (Join-Path $Game "cod25\d3dcompiler_47.dll"))) {
    try { $have0 = [version](([IO.File]::ReadAllText((Join-Path $smz0 "mod.json")) | ConvertFrom-Json).version) } catch { $have0 = [version]"0.0" }
}
if (-not $bundled -and $null -eq $have0) {
    Big-Stop @("STOP. NOTHING WAS CHANGED.", "", "You are missing the mod  STOCK MOD ZONES  (version 4.51 or newer).", "Without it Black Ops 7 can not load this map.", "", "It is made by someone else, so it is not in this folder.", "HOW TO GET IT:", "Look for 'Stock Mod Zones' in the Kronos community (Kronos Discord / mod list).", "Take version 4.51 or newer and put it in the way its own README says.", "", "When it is in, double-click INSTALL again.")
}
if (-not $bundled -and $have0 -lt $want0) {
    Big-Stop @("STOP. NOTHING WAS CHANGED.", "", "Your  STOCK MOD ZONES  is version $have0. This map needs 4.51 or newer.", "With an older one the map does not load.", "", "It is made by someone else, so it is not in this folder.", "HOW TO GET IT:", "Look for 'Stock Mod Zones' in the Kronos community (Kronos Discord / mod list).", "Take version 4.51 or newer and put it in the way its own README says.", "", "When it is in, double-click INSTALL again.")
}
Write-Host "Checking the files..."
foreach ($f in $list.files) {
    $p = Join-Path $here $f.path
    if (-not (Test-Path -LiteralPath $p)) { Stop-Here "A file is missing: $($f.path). Download the whole folder again." }
    if ((Get-FileHash -LiteralPath $p -Algorithm SHA256).Hash -ne $f.sha256) { Stop-Here "A file is damaged: $($f.path). Download it again." }
}
foreach ($n in @($list.folders) + @($list.audio) + @($list.store)) { if ($n -and $n -notmatch '^(bw|blackwing)_[A-Za-z0-9_]+$') { Stop-Here "The package lists a name that is not allowed: $n. Nothing was changed." } }
foreach ($f in $list.files) { if ($f.path -match '(^|[\\/])\.\.($|[\\/])|^[\\/]|:') { Stop-Here "The package lists a path that is not allowed: $($f.path). Nothing was changed." } }
$mineNow = @(); if (Test-Path $note) { $mineNow = @(([IO.File]::ReadAllText($note) | ConvertFrom-Json).folders) }
foreach ($x in @(Get-ChildItem -LiteralPath $keep -Filter "installed*.json" -ErrorAction SilentlyContinue | Where-Object { $_.FullName -ne $note })) {
    $y = [IO.File]::ReadAllText($x.FullName) | ConvertFrom-Json
    if (@($y.folders | Where-Object { $list.folders -contains $_ }).Count) { Stop-Here "Our other play-test package (guns or a map) is still in and has the same parts. Start its REMOVE first, then this INSTALL again. Nothing was changed." }
}
foreach ($m in $list.folders) { if (($mineNow -notcontains $m) -and (Test-Path (Join-Path $mods $m))) { Stop-Here "The mod folder $m is already there and is not from this play test. Nothing was changed." } }
$freeNow = (Get-PSDrive ((Resolve-Path $mods).Drive.Name)).Free
foreach ($m in $mineNow) { $p = Join-Path $mods $m; if (Test-Path $p) { $freeNow += (Get-ChildItem -LiteralPath $p -Recurse -File -ErrorAction SilentlyContinue | Measure-Object Length -Sum).Sum } }   # the earlier copy is taken out next, so its room counts: the disk question is settled here, before anything is removed
if ($freeNow -lt $list.bytes + 2GB) { Stop-Here ("The disk with BO7 is too full: {0:N1} GB are needed. Nothing was changed." -f (($list.bytes + 2GB) / 1GB)) }
$null = Remove-Ours
$dll = Join-Path $Game "cod25\d3dcompiler_47.dll"; $smz = Join-Path $mods "stock_mod_zones"; $by = Join-Path $here "stock_mod_zones_by_its_maker"
$need = -not (Test-Path (Join-Path $smz "mod.json")) -or -not (Test-Path $dll)
function Get-Ver($p) { try { [version](([IO.File]::ReadAllText((Join-Path $p "mod.json")) | ConvertFrom-Json).version) } catch { [version]"0.0" } }
$old = $false
if (-not $need -and (Test-Path (Join-Path $by "d3dcompiler_47.dll"))) {
    $v1 = Get-Ver $smz; $v2 = Get-Ver (Join-Path $by "stock_mod_zones")
    if ($v1 -lt $v2) { Write-Host "Your Stock Mod Zones is version $v1. Ours is $v2 and the files need it: it goes in, REMOVE puts yours back." -ForegroundColor Yellow; $need = $true; $old = $true }
}
if ($need -and -not (Test-Path (Join-Path $by "d3dcompiler_47.dll"))) {
    Big-Stop @("STOP. NOTHING WAS INSTALLED.", "", "You are missing the mod  STOCK MOD ZONES.", "Without it Black Ops 7 can not load our map.", "", "It is not ours, so it is not in this folder.", "HOW TO GET IT:", "Look for 'Stock Mod Zones' in the Kronos community (Kronos Discord / mod list).", "Take version 4.51 or newer and put it in the way its own README says.", "", "When it is in, double-click INSTALL again.")
}
foreach ($x in @(Get-ChildItem -LiteralPath $keep -Filter "installed*.json" -ErrorAction SilentlyContinue)) {
    $y = [IO.File]::ReadAllText($x.FullName) | ConvertFrom-Json
    if (@($y.folders | Where-Object { $list.folders -contains $_ }).Count) { Stop-Here "Our other play-test package (guns or a map) is still in and has the same parts. Start its REMOVE first, then this INSTALL again. Nothing was changed." }
}
foreach ($m in $list.folders) { if (Test-Path (Join-Path $mods $m)) { Stop-Here "The mod folder $m is already there and is not from this play test. Nothing was changed." } }
$free = (Get-PSDrive ((Resolve-Path $mods).Drive.Name)).Free
if ($free -lt $list.bytes + 2GB) { Stop-Here ("The disk with BO7 is too full: {0:N1} GB are needed." -f (($list.bytes + 2GB) / 1GB)) }
try {                                                                        # too little memory is the first thing that crashes BO7 with a big map
    $os = Get-CimInstance Win32_OperatingSystem; $have = $os.FreeVirtualMemory / 1MB
    if ($list.memory_gb -and $have -lt $list.memory_gb) {
        Write-Host ("WARNING: BO7 needs about {0:N0} GB of memory with this, Windows has {1:N0} GB free now. It may crash while it loads." -f $list.memory_gb, $have) -ForegroundColor Yellow
        Write-Host "What helps: close Chrome, Discord and other games, and give Windows a bigger page file (READ ME, part IF IT CRASHES)." -ForegroundColor Yellow
    }
} catch {}
New-Item -ItemType Directory -Force $keep | Out-Null
if (Test-Path $cfg) { Copy-Item -LiteralPath $cfg (Join-Path $keep ("mods_before_{0:yyyyMMdd_HHmmss}.json" -f (Get-Date))) }
$hasMenu = (Test-Path $menu) -and (Test-Path (Join-Path $here "for_blackwing_menu\$luaName"))
$go = @($list.folders | Where-Object { -not ($hasMenu -and $_ -eq "bw_map_list") })
if ($groups -and $Copy) { $oth = @(Other-Folders $Map); $go = @($go | Where-Object { $oth -notcontains $_ }) }          # -Copy: only the chosen map goes in
$rec = @{ folders = $go; audio = @($list.audio); store = @($list.store); store_marks = $true; menu = [bool]$hasMenu; version = $list.version; loader = [bool]$need }
if ($groups) { $rec["map"] = $Map; $rec["mode"] = $(if ($Copy) { "copy" } else { "gate" }); if ($Map -eq "nacht") { $s = Set-Setting $NachtVersion; foreach ($kk in $s.Keys) { $rec[$kk] = $s[$kk] } } }
Write-Text $note ($rec | ConvertTo-Json -Depth 6)
if ($need) {
    Write-Host "Stock Mod Zones was missing, it goes in too"
    if (Test-Path $dll) { Copy-Item -LiteralPath $dll (Join-Path $keep "d3dcompiler_47.before.dll") -Force }
    Copy-Item -LiteralPath (Join-Path $by "d3dcompiler_47.dll") $dll -Force
    if ($old) { $was = Join-Path $keep "stock_mod_zones.before"; if (Test-Path $was) { Remove-Item -Recurse -Force -LiteralPath $was -Confirm:$false }; Move-Item -LiteralPath $smz $was }
    if (-not (Test-Path $smz)) { Copy-Item -Recurse -LiteralPath (Join-Path $by "stock_mod_zones") $smz }
    if ($old -and (Test-Path (Join-Path $was "placed_files.txt"))) { Copy-Item -LiteralPath (Join-Path $was "placed_files.txt") $smz -Force }      # the other mods' files stay known
}
Clear-Placed $list.folders
Clear-Level
Set-Store
$i = 0
foreach ($m in $go) { $i++; Write-Host ("Copy {0} of {1}" -f $i, $go.Count); Copy-Item -Recurse -LiteralPath (Join-Path $here "mods\$m") (Join-Path $mods $m) }
foreach ($m in $list.audio) {                               # a sound folder of the same name (our guns pack, the class page) steps aside, REMOVE brings it back
    $p = Join-Path $audio $m
    if (Test-Path $p) { $b = Get-AudioBefore; New-Item -ItemType Directory -Force $b | Out-Null; if (Test-Path (Join-Path $b $m)) { Remove-Item -Recurse -Force -LiteralPath $p -Confirm:$false } else { Move-Item -LiteralPath $p (Join-Path $b $m) } }
}
foreach ($m in $list.audio) { New-Item -ItemType Directory -Force $audio | Out-Null; Copy-Item -Recurse -LiteralPath (Join-Path $here "audio\$m") (Join-Path $audio $m) }
if ($hasMenu) {
    Copy-Item -LiteralPath $menu (Join-Path $keep $luaName) -Force
    Copy-Item -LiteralPath (Join-Path $here "for_blackwing_menu\$luaName") $menu -Force
} elseif ($list.note -eq "installed.json" -and (Test-Path (Join-Path $keep $luaName))) { Remove-Item -Force -LiteralPath (Join-Path $keep $luaName) -Confirm:$false }
$offg = @(); if ($groups) { $oth2 = @(Other-Folders $Map); $offg = @($go | Where-Object { $oth2 -contains $_ }) }
Set-Mods (@($go | Where-Object { $offg -notcontains $_ }) + "stock_mod_zones") @() $offg
$n = @(Get-Others).Count + @($loaders | Where-Object { Test-Path (Join-Path $game25 $_) }).Count
if ($n -and -not $KeepOthers -and -not (Test-Path $sideNote)) {
    $yes = $OthersOff
    if (-not $yes -and $asked) {
        Write-Host ""
        Write-Host "You have $n other mods. They can crash BO7 together with this, or stop our map from starting." -ForegroundColor Yellow
        $yes = (Read-Host "Switch them off for this test? REMOVE switches them on again. Press Enter for yes, or type n") -notmatch '^\s*n'
    }
    if ($yes) { Set-OthersOff }
}
# last check: is everything really switched on?
$bad = @()
try { $en = ([IO.File]::ReadAllText($cfg) | ConvertFrom-Json).enabled } catch { $en = $null }
foreach ($m in (@($go | Where-Object { $offg -notcontains $_ }) + "stock_mod_zones")) {
    if (-not (Test-Path (Join-Path $mods $m))) { $bad += "folder missing: $m" }
    elseif (-not $en -or -not $en.PSObject.Properties[$m] -or $en.$m -ne $true) { $bad += "not switched on: $m" }
}
if (-not (Test-Path $dll)) { $bad += "d3dcompiler_47.dll is missing beside the game (Stock Mod Zones needs it)" }
if ($groups) { $bad += Check-Gate $Map }
$ex = @(); if ($groups) { $ex = @(("Map on: $Map" + $(if ($Map -eq "nacht") { " ($NachtVersion)" } else { "" })), "Everyone in the lobby must have the SAME map switched on.") }
Show-Result $bad $ex
