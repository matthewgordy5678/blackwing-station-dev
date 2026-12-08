r"""own_map_pack.py (12-04): one folder a friend can play-test an own map with: the map, INSTALL, REMOVE, how to start and a feedback page.

  py -3.12 tools\own_map_pack.py zm_prototype --out "G:\My Drive\Blackwing\PLAYTEST_NACHT" [--source tools.zip]
  py -3.12 tools\own_map_pack.py guns --packs rifles,smgs,heavy,fx --out F:\x\PLAYTEST_GUNS     the original BO3 guns instead of a map, only these packs
  py -3.12 tools\own_map_pack.py check "G:\My Drive\Blackwing\PLAYTEST_NACHT"          every file against its SHA-256
  py -3.12 tools\own_map_pack.py hybrid --out E:\Blackwing_Temp\hybrid_pkg\PLAYTEST_KINO_HYBRID --zip-to D:\zm_bo7_staging\playtest_packages
        Kino der Toten (Hybrid): plain Kronos script mods, stock BO7 parts on zm_sat_firefly; passes tools/playtest_policy.py.
        HYBRID, not native; gameplay unverified until an owner-approved live test.

For a few friends in private: the map parts are made out of BO3, so everybody needs their own BO3 and BO7. Never put this folder on a public page.
The mod "Stock Mod Zones" is not ours. Only with --loader it goes along, unchanged and with its maker's README; without it the friend gets it from its maker.
OFFLINE: the friend plays solo. ONLINE with two PCs is not tested. Writes only into --out, never into the game."""
import argparse, hashlib, json, os, re, shutil, sys, time
from pathlib import Path
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import own_map_play as P
MENU = 'bw_map_list'                                                            # our map list alone, for a PC without the Blackwing menu
LITE = '''  -- FRIEND PACK: only the map groups, none of our other modes and maps (their scripts are not on this PC)
  for _, t in ipairs({ MODES, CUSTOM, SR_CUSTOM }) do for i = #t, 1, -1 do t[i] = nil end end
  for k in pairs(MODE_INDEX) do MODE_INDEX[k] = nil end
'''


def lite(text):
    """the menu Lua with nothing but the map groups"""
    mark = '  -- OWN MAPS BEGIN'
    assert text.count(mark) == 1
    nl = '\r\n' if '\r\n' in text else '\n'
    return text.replace(mark, LITE.replace('\n', nl) + mark)


def sha(p):
    h = hashlib.sha256()
    with open(p, 'rb') as f:
        while b := f.read(1 << 22):
            h.update(b)
    return h.hexdigest()


INSTALL = r'''# puts the Blackwing play-test map into Kronos, or takes it out again (-Remove). Changes nothing else.
param([string]$Game = "", [switch]$Remove, [switch]$KeepOthers, [switch]$OthersOff)
$ErrorActionPreference = "Stop"
$asked = -not $Game
$here = Split-Path -Parent $MyInvocation.MyCommand.Path
function Stop-Here($t) { Write-Host ""; Write-Host $t -ForegroundColor Yellow; exit 1 }
if (Get-Process -Name "cod25-cod" -ErrorAction SilentlyContinue) { Stop-Here "BO7 is running. Close it, then start this again." }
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
function Set-Mods($on, $off) {
    if (Test-Path $cfg) { $j = [IO.File]::ReadAllText($cfg) | ConvertFrom-Json } else { $j = New-Object PSObject }
    if (-not $j.PSObject.Properties["enabled"]) { $j | Add-Member NoteProperty enabled (New-Object PSObject) }
    foreach ($m in $off) { $j.enabled.PSObject.Properties.Remove($m) }
    foreach ($m in $on) { $j.enabled | Add-Member NoteProperty $m $true -Force }
    Write-Text $cfg ($j | ConvertTo-Json -Depth 20)
}
# Other mods can crash BO7 while our map loads (12-04, a friend: the old Ztron loader pdh.dll / ztron_share.dll). They are only switched off, and REMOVE switches them on again.
$side = Join-Path $keep "others_off"; $sideNote = Join-Path $side "others.json"; $game25 = Join-Path $Game "cod25"
$loaders = "pdh.dll", "hid.dll", "tbs.dll", "ztron_share.dll"
function Get-Others {
    @(Get-ChildItem -LiteralPath $mods -Directory | Where-Object { $_.Name -notmatch '^(bw_own_[a-z0-9_]+|bw_walk_[a-z0-9_]+|blackwing_own_maps|bw_map_list|bw_guns_[a-z]+|bw_class_guns|bw_class_guns_start|stock_mod_zones|blackwing_menu)$' } | ForEach-Object { $_.Name })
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
        if ($f.Name -match '^([a-z]{2,4}_)?kmod_(bw_(own|walk|guns)_[a-z0-9_]+|bw_class_guns|bw_class_guns_start|bw_map_list)\.ff$' -and @($names) -contains $Matches[2]) { Remove-Item -Force -LiteralPath $f.FullName -Confirm:$false }
    }
}
function Get-AudioBefore { Join-Path $keep ("audio_before_" + [IO.Path]::GetFileNameWithoutExtension($note)) }
function Remove-Ours {
    if (-not (Test-Path $note)) { return $false }
    $r = [IO.File]::ReadAllText($note) | ConvertFrom-Json
    foreach ($m in $r.folders) {
        $p = Join-Path $mods $m
        if ($m -match '^(bw_own_[a-z0-9_]+|bw_walk_[a-z0-9_]+|blackwing_own_maps|bw_map_list|bw_guns_[a-z]+|bw_class_guns|bw_class_guns_start)$' -and (Test-Path $p)) { Remove-Item -Recurse -Force -LiteralPath $p -Confirm:$false }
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
    Set-Mods @() $off
    Remove-Item -Force -LiteralPath $note -Confirm:$false
    return $true
}
if ($Remove) {
    $did = Remove-Ours
    if (-not @(Get-ChildItem -LiteralPath $keep -Filter "installed*.json" -ErrorAction SilentlyContinue).Count) { Set-OthersBack }
    if ($did) { Write-Host "$($list.title): out of BO7. Your own mods are as before." -ForegroundColor Green } else { Clear-Placed $list.folders; Write-Host "Nothing of it is installed." }
    exit 0
}
Write-Host "Checking the files..."
foreach ($f in $list.files) {
    $p = Join-Path $here $f.path
    if (-not (Test-Path -LiteralPath $p)) { Stop-Here "A file is missing: $($f.path). Download the whole folder again." }
    if ((Get-FileHash -LiteralPath $p -Algorithm SHA256).Hash -ne $f.sha256) { Stop-Here "A file is damaged: $($f.path). Download it again." }
}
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
    Stop-Here "The mod 'Stock Mod Zones' is missing. BO7 can not load our files without it. It is not ours and not in this folder: ask the friend who sent you this where to get it, put it in, then start INSTALL again."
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
Write-Text $note (@{ folders = $go; audio = @($list.audio); menu = [bool]$hasMenu; version = $list.version; loader = [bool]$need } | ConvertTo-Json)
if ($need) {
    Write-Host "Stock Mod Zones was missing, it goes in too"
    if (Test-Path $dll) { Copy-Item -LiteralPath $dll (Join-Path $keep "d3dcompiler_47.before.dll") -Force }
    Copy-Item -LiteralPath (Join-Path $by "d3dcompiler_47.dll") $dll -Force
    if ($old) { $was = Join-Path $keep "stock_mod_zones.before"; if (Test-Path $was) { Remove-Item -Recurse -Force -LiteralPath $was -Confirm:$false }; Move-Item -LiteralPath $smz $was }
    if (-not (Test-Path $smz)) { Copy-Item -Recurse -LiteralPath (Join-Path $by "stock_mod_zones") $smz }
    if ($old -and (Test-Path (Join-Path $was "placed_files.txt"))) { Copy-Item -LiteralPath (Join-Path $was "placed_files.txt") $smz -Force }      # the other mods' files stay known
}
Clear-Placed $list.folders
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
Set-Mods ($go + "stock_mod_zones") @()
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
Write-Host ""
Write-Host "$($list.title) is in. Start KronosLauncher.exe, then: $($list.way)" -ForegroundColor Green
'''
REPORT = r'''# writes one text file on the Desktop that shows why BO7 crashed. Only reads. Sends nothing: you decide who gets the file.
param([string]$Game = "", [string]$To = "")
$ErrorActionPreference = "Continue"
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
$k = Join-Path $Game "cod25\kronos"
$o = New-Object Collections.Generic.List[string]
function Add($t) { $o.Add([string]$t) }
Add ("Blackwing report " + (Get-Date -Format "yyyy-MM-dd HH:mm"))
$os = Get-CimInstance Win32_OperatingSystem
Add ("Windows " + $os.Version + ", RAM {0:N0} GB, free {1:N0} GB, with page file {2:N0} GB, free {3:N0} GB" -f ($os.TotalVisibleMemorySize/1MB), ($os.FreePhysicalMemory/1MB), ($os.TotalVirtualMemorySize/1MB), ($os.FreeVirtualMemory/1MB))
Get-CimInstance Win32_VideoController | ForEach-Object { Add ("Graphics " + $_.Name + ", driver " + $_.DriverVersion) }
$dr = (Get-Item (Join-Path $Game "cod25") -ErrorAction SilentlyContinue).PSDrive
if ($dr) { Add ("Disk of the game: {0:N0} GB free" -f ($dr.Free/1GB)) }
Get-ChildItem $Game, (Join-Path $Game "cod25"), $k -File -ErrorAction SilentlyContinue | Where-Object { $_.Extension -in ".exe", ".dll" } | ForEach-Object { Add ("file {0}  {1} bytes  {2:yyyy-MM-dd}  version {3}" -f $_.Name, $_.Length, $_.LastWriteTime, $_.VersionInfo.FileVersion) }
Add ""; Add "== mods"
Get-ChildItem (Join-Path $k "mods") -Directory -ErrorAction SilentlyContinue | ForEach-Object {
    $v = ""; try { $v = ([IO.File]::ReadAllText((Join-Path $_.FullName "mod.json")) | ConvertFrom-Json).version } catch {}
    $f = Join-Path $_.FullName "mod.ff"; $s = ""; if (Test-Path $f) { $s = "mod.ff {0:N0} MB" -f ((Get-Item $f).Length/1MB) }
    Add ("{0}  {1}  {2}" -f $_.Name, $v, $s) }
Add ""; Add "== switched on"; if (Test-Path (Join-Path $k "mods.json")) { Add ([IO.File]::ReadAllText((Join-Path $k "mods.json"))) }
foreach ($f in @("blackwing_own_maps_out\results.json", "crash\crash.txt", "Logs\stock_mod_zones.log", "..\poi_reg.log")) {
    $p = Join-Path $k $f
    Add ""; Add "== $f (the end of it)"
    if (Test-Path $p) { Get-Content -LiteralPath $p -Tail 150 -ErrorAction SilentlyContinue | ForEach-Object { Add $_ } } else { Add "is not there" }
}
# == WHAT LOOKS WRONG (FRIEND-PACK-109, Claude 7, 12-07): plain-word checks, shown at the TOP. Only reads, changes nothing.
$w = New-Object Collections.Generic.List[string]
$pk = $null; $pj = Join-Path $PSScriptRoot "files.json"
if (Test-Path -LiteralPath $pj) { try { $pk = [IO.File]::ReadAllText($pj) | ConvertFrom-Json } catch {} }
$loaders = @("d3dcompiler_47.dll", "pdh.dll", "hid.dll", "tbs.dll", "ztron_share.dll", "mscms.dll", "wer.dll", "winmm.dll", "ncrypt.dll", "mfplat.dll", "iphlpapi.dll")  # = playtest_policy.LOADER_NAMES
foreach ($dir in @($Game, (Join-Path $Game "cod25"))) {
    foreach ($n in $loaders) {
        $p = Join-Path $dir $n
        if (-not (Test-Path -LiteralPath $p)) { continue }
        $i = Get-Item -LiteralPath $p
        $where = $(if ($dir -eq $Game) { "the BO7 folder" } else { "cod25" })
        $ver = $i.VersionInfo.FileVersion; if (-not $ver) { $ver = "none" }
        if ($n -eq "d3dcompiler_47.dll" -and $where -eq "cod25") {
            $want = $null
            if ($pk) { $want = ($pk.files | Where-Object { $_.path -like "*stock_mod_zones_by_its_maker*d3dcompiler_47.dll" } | Select-Object -First 1).sha256 }
            if ($want) {
                $h = (Get-FileHash -LiteralPath $p -Algorithm SHA256).Hash
                if ($h -ne $want) { $w.Add(("d3dcompiler_47.dll in cod25 is NOT the Stock Mod Zones one from this pack: {0} bytes, dated {1:yyyy-MM-dd}, sha256 {2}. Run INSTALL again." -f $i.Length, $i.LastWriteTime, $h)) }
            }
            continue
        }
        $w.Add(("Unexpected loader file {0} in {1}: {2} bytes, dated {3:yyyy-MM-dd}, version {4}. Blackwing only expects Stock Mod Zones' d3dcompiler_47.dll in cod25. Something else put this file there; it can make BO7 crash. Do not delete it yourself, tell your friend first." -f $n, $where, $i.Length, $i.LastWriteTime, $ver))
    }
}
if ($pk) {
    $iv = $null; $mj = Join-Path $k "mods\blackwing_own_maps\mod.json"
    if (Test-Path -LiteralPath $mj) { try { $iv = ([IO.File]::ReadAllText($mj) | ConvertFrom-Json).pack_version } catch {} }
    if (-not $iv) { $w.Add(("The installed map script has no pack date, so it is from a pack OLDER than 2026-12-07. This pack is from {0}: run INSTALL from this pack." -f $pk.version)) }
    elseif ([string]$iv -lt [string]$pk.version) { $w.Add(("The installed map script is from an OLDER pack ({0}) than this one ({1}): run INSTALL from this pack." -f $iv, $pk.version)) }
    elseif ([string]$iv -gt [string]$pk.version) { $w.Add(("This pack ({0}) is OLDER than what is installed ({1}): ask your friend for the newest pack." -f $pk.version, $iv)) }
    foreach ($f in $pk.folders) { if (-not (Test-Path -LiteralPath (Join-Path $k ("mods\" + $f)))) { $w.Add(("Missing part of the map: mods\{0} is not installed. Run INSTALL again." -f $f)) } }
    $need = 0.0; try { $need = [double]$pk.memory_gb } catch {}
    $have = $os.TotalVirtualMemorySize / 1MB
    if ($need -gt 0 -and $have -lt $need) { $w.Add(("Memory: RAM + page file is {0:N1} GB, but this pack needs about {1:N0} GB. Make the Windows page file bigger (System > About > Advanced system settings > Performance > Virtual memory)." -f $have, $need)) }
}
foreach ($f in @("crash\crash.txt", "Logs\stock_mod_zones.log")) {
    $p = Join-Path $k $f
    if (Test-Path -LiteralPath $p) {
        $e = Get-Content -LiteralPath $p -ErrorAction SilentlyContinue | Where-Object { $_ -match '(?i)\b(error|exception|fatal|failed|access violation)\b' } | Select-Object -First 1
        if ($e) { $w.Add(("First error line in {0}: {1}" -f $f, $e.Trim())) }
    }
}
$top = New-Object Collections.Generic.List[string]
$top.Add($o[0]); $top.Add(""); $top.Add("== WHAT LOOKS WRONG")
if ($w.Count) { foreach ($x in $w) { $top.Add("- " + $x) } } else { $top.Add("Nothing obvious. Send the whole file anyway.") }
$top.Add("")
for ($j = 1; $j -lt $o.Count; $j++) { $top.Add($o[$j]) }
$o = $top
$t = $o -join "`r`n"
if ($env:USERNAME) { $t = $t -replace [regex]::Escape($env:USERNAME), "USER" }
if ($env:COMPUTERNAME) { $t = $t -replace [regex]::Escape($env:COMPUTERNAME), "PC" }
if (-not $To) { $To = Join-Path ([Environment]::GetFolderPath("Desktop")) "blackwing_report.txt" }
[IO.File]::WriteAllText($To, $t)
Write-Host "Done: $To" -ForegroundColor Green
Write-Host "Send this file to the friend you got the mod from. You can read it first, it is plain text."
'''
CMD = '@echo off\r\npowershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0files\\install.ps1"{0}\r\necho.\r\npause\r\n'
START = '''{title} in BO7: private play test
Version {version}

YOU NEED
1. BO7 with Kronos (made and tested with Kronos v1.42)
2. Black Ops 3 does not have to be installed. But the map is made out of its files, so it is only for friends who own it. Please do not pass this folder on and do not put it on a public page.
3. The mod "Stock Mod Zones". {loader}
4. {gb} GB free where BO7 is
5. A lot of memory: BO7 takes about {mem} GB with this map. A PC with 16 GB needs a big page file (see IF IT CRASHES)

HOW TO INSTALL
1. Download the ZIP to your PC, right-click it, Extract All. Open the folder that comes out of it
2. Close BO7
3. Double-click INSTALL. Windows may warn because it is a small script of ours: you can read it first, files\\install.ps1
   Only one of our maps is in at a time. To change the map, just run the INSTALL of the other one: it takes the first one out.
4. Start KronosLauncher.exe

WHERE TO GO TO PLAY
1. In BO7 pick Zombies
2. Choose Select Match
3. At the top, go to the tab CUSTOM MAPS
4. {way4}
5. Start it as a private match. The screen that comes first is BO7's Ashes of the Damned: our map stands high above it, you are moved there by itself. Wait until you stand in the first room.
In the map: hold USE at doors, perk machines, wall guns and the box. F10 changes the small map (small, big, off).
Play it alone first.

PLAY TOGETHER ONLINE (NOT TESTED YET - please tell us how it went)
Only with friends, in a private party. Never in public matchmaking.
1. EVERYBODY installs the SAME ZIP (same version: {version}). A friend without it, or with an older one, sees holes or crashes.
2. Everybody: in KronosLauncher turn "Carry-forward" OFF (the launcher says it must be off to play in a party).
3. One player is the host: makes the party in BO7 and invites the others.
4. Only the host picks the map (steps above). The others just wait in the party.
5. Everybody is moved up into the map by itself. Late joiners too: wait a few seconds in Ashes.
Check on both PCs: initial spawn, zombie behavior, doors, perks, revive and round progression.
Have the guest leave and rejoin during a round and check where they spawn.
Write in FEEDBACK: package version, who hosted, what each player saw and any crash or disconnect.

HOW TO TAKE IT OUT
Close BO7, double-click REMOVE. Your other mods are then switched on again, as before.

SENT BACK TO THE LOBBY?
Just start the same map again. The first try can fail, the second try worked for our first tester.

IF IT CRASHES
1. Close everything else (browser, other games) and try once more
2. Give Windows more memory: Start > type "advanced system settings" > Performance, Settings > Advanced > Virtual memory, Change > tick "Automatically manage", or set 32000 MB on a disk with space. Then restart the PC
3. Switch your other Kronos mods off and try again
4. Still no? Double-click REPORT (after a crash) and send the file blackwing_report.txt from your Desktop to your friend

WHAT TO EXPECT
- The rooms, pictures and light are BO3's, made into BO7 files. It is not BO7's own map.
- {alive}
- Glass, leaves and smoke are missing.
{more}
PLEASE TELL US
Fill in FEEDBACK.txt and send it back, with a screenshot or a clip if you can. The most important thing: every place where you fall, get stuck or see through a wall.
'''
FEEDBACK = '''FEEDBACK: {title}, version {version}
Write after the colon. Short answers are fine.

Your name or nickname:
Kronos version (bottom right in the game):
Graphics card and how many FPS:
Highest round you reached:

1. Did it install without a problem? If not, what did it say:
2. Did the map start? How long did it load:
3. Did you fall through the floor? Where (room, near what):
4. Did you get stuck, or walk through a wall? Where:
5. Did zombies reach you everywhere? A place where they stood still:
6. Could you open every door and buy perks, wall guns and the box:
7. Is it too dark or too bright anywhere:
8. Anything that looks wrong or is missing:
9. Crash or error text (a photo is best):
10. What did you like, what should we do next:
'''


def put(p, t):
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, 'w', encoding='utf-8', newline='') as f:
        f.write(t)


def memory(folders):
    """GB that BO7 takes with these zones. Measured live 12-04: 20.5 GB with Kino's 14 zones; one zone takes 0.39 GB (Stock Mod Zones README)"""
    return round(15 + .39 * sum(bool(re.match('bw_(own|walk|guns)_(?!hud)', f)) for f in folders), 1)


def finish(out, title, ver, way, folders, start, feedback, words, loader, game, source, log, audio=(), note='installed.json',
           readme='0 READ ME FIRST - how to install and play.txt', feedname='FEEDBACK.txt'):
    """INSTALL, REMOVE, the loader, the list of files and the texts: the same for maps and guns"""
    files, audio = os.path.join(out, 'files'), list(audio)
    put(os.path.join(files, 'install.ps1'), INSTALL.replace('\n', '\r\n'))
    put(os.path.join(out, 'INSTALL.cmd'), CMD.format(''))
    put(os.path.join(out, 'REMOVE.cmd'), CMD.format(' -Remove'))
    put(os.path.join(files, 'report.ps1'), REPORT.replace('\n', '\r\n'))
    put(os.path.join(out, 'REPORT (after a crash).cmd'), CMD.format('').replace('install.ps1', 'report.ps1'))
    by = os.path.join(files, 'stock_mod_zones_by_its_maker')
    shutil.rmtree(by, ignore_errors=True)
    if loader:
        shutil.copytree(os.path.join(game, 'cod25', 'kronos', 'mods', 'stock_mod_zones'), os.path.join(by, 'stock_mod_zones'), ignore=shutil.ignore_patterns('placed_files.txt'))
        dll = os.path.join(game, 'cod25', 'd3dcompiler_47.dll')
        if not os.path.isfile(dll) and os.environ.get('BW_SMZ_DLL'):                 # 12-06: SMZ is switched off in the game; the maker's DLL kept in a backup
            dll = os.environ['BW_SMZ_DLL']
        shutil.copyfile(dll, os.path.join(by, 'd3dcompiler_47.dll'))
    rows, total = [], 0
    for d, _ds, fs in os.walk(files):
        for n in sorted(fs):
            p = os.path.join(d, n)
            r = os.path.relpath(p, files)
            if r in ('files.json', 'install.ps1'):
                continue
            total += os.path.getsize(p)
            rows.append({'path': r, 'size': os.path.getsize(p), 'sha256': sha(p).upper()})
    put(os.path.join(files, 'files.json'), json.dumps({'title': title, 'version': ver, 'way': way, 'folders': folders, 'audio': audio, 'note': note, 'bytes': total, 'memory_gb': memory(folders), 'two_players_tested': False, 'files': rows}, indent=1))
    f = dict(words, title=title, version=ver, gb='%.1f' % (total / 2 ** 30 + 2), mem='%.0f' % memory(folders), loader='It is in this folder, unchanged, with the README of its maker (it is not our work). INSTALL only puts it in when you do not have it.' if loader else 'It is not ours, so it is not in here. INSTALL tells you if it is missing.')
    put(os.path.join(out, readme), start.format(**f).replace('\n', '\r\n'))
    put(os.path.join(out, feedname), feedback.format(**f).replace('\n', '\r\n'))
    if source:
        shutil.copyfile(source, os.path.join(out, 'tools_source.zip'))
    log('%s: %d parts, %.2f GB in %s' % (title, len(folders), total / 2 ** 30, out))
    return out



GUNS_START = '''{title} in BO7: private play test
Version {version}

YOU NEED
1. BO7 with Kronos (made and tested with Kronos v1.42)
2. Black Ops 3 does not have to be installed. But the guns are made out of its files, so they are only for friends who own it. Please do not pass this folder on and do not put it on a public page.
3. The mod "Stock Mod Zones". {loader}
4. {gb} GB free where BO7 is

HOW TO INSTALL
1. Download the ZIP to your PC, right-click it, Extract All. Open the folder that comes out of it
2. Close BO7
3. Double-click INSTALL. Windows may warn because it is a small script of ours: you can read it first, files\\install.ps1
4. Start KronosLauncher.exe
It goes together with our play-test maps, in any order. If you take a map out later and the guns are gone, start INSTALL of the guns again.

WHERE TO FIND THE GUNS
1. In BO7 pick Zombies, then your loadout (CUSTOM LOADOUT)
2. Pick a weapon slot and go through the weapon tabs: our guns are there with the words BLACK OPS 3 above them
3. Pick one, then start a private match. You get the gun a few seconds after you can move

THE GUNS ({count})
{guns}

HOW TO TAKE IT OUT
Close BO7, double-click REMOVE. Your other mods stay as they were.

WHAT TO EXPECT
- The guns, hands, names, ammo numbers and sounds are from BO3.
- These are the real 3D guns out of BO3, not pictures. You aim down the sights with your normal aim button, and the gun moves when you shoot and reload. It moves in steps, not as smooth as a BO7 gun.
- The hands are the hands of BO3. They belong to the gun model, so they do not look like your operator.
- Damage, magazine, reload time and headshots are from BO3. Guns from BO3 are weaker in high rounds: use Pack-a-Punch.
SOLO AND PRIVATE-PARTY PLAY
Play a solo match first to check the installed guns.
For a private-party test, everyone uses the same ZIP (version {version}).
Turn Carry-forward off in KronosLauncher, then have the host invite the other player and start a private match.
On both PCs, check loadout selection, shooting, reload, ammo and Pack-a-Punch.
Have each player watch the other shoot and reload. Record any differences in FEEDBACK_GUNS.txt.
Private-party compatibility for this package still needs a two-PC test.
{more}
PLEASE TELL US
Fill in FEEDBACK_GUNS.txt and send it back, with a screenshot or a clip if you can.
'''
GUNS_FEEDBACK = '''FEEDBACK: {title}, version {version}
Write after the colon. Short answers are fine.

Your name or nickname:
Kronos version (bottom right in the game):
Graphics card and how many FPS:

1. Did it install without a problem? If not, what did it say:
2. Did you find the guns in your loadout:
3. Which guns did you try:
4. A gun that did not come, or was invisible. If Kronos refused something, the exact words (a photo is best):
5. A gun that sits wrong in the hands, on the screen or when you aim:
6. A gun that is too weak or too strong:
7. Sound missing or wrong:
8. Crash or error text (a photo is best):
9. What did you like, what should we do next:
'''


def build_guns(packs, out, more='', loader=False, ff=None, staged=P.STAGED, game=P.GAME, log=print):
    """the original BO3 guns of these packs, in BO7's own class page. Only guns that are in the packs show up there"""
    import class_page_core as K, bo3_weapon_pack as W
    ff = ff or K.FF
    files = os.path.join(out, 'files')
    mods, work = os.path.join(files, 'mods'), os.path.join(os.path.dirname(os.path.abspath(out)), '_guns_ff')
    shutil.rmtree(mods, ignore_errors=True)
    shutil.rmtree(work, ignore_errors=True)
    os.makedirs(mods)
    names = ['bw_guns_' + p for p in packs]
    import bw_zone_gate as ZG                                                   # ZONE-NAME-GATE-301
    for n in names:
        if os.path.isfile(os.path.join(ff, n, 'mod.ff')):
            try:
                ZG.require(os.path.join(ff, n, 'mod.ff'), n)
            except ZG.ZoneGateRefused as e:
                raise P.Stop(str(e))
    for n in names:                                                             # the script and the page are made for exactly these packs
        if not os.path.isfile(os.path.join(ff, n, 'mod.ff')):
            raise P.Stop('no such gun pack: ' + n)
        os.makedirs(os.path.join(work, n))
        os.makedirs(os.path.join(mods, n))
        for x in ('mod.ff', 'mod.json'):
            shutil.copyfile(os.path.join(ff, n, x), os.path.join(mods, n, x))
        if os.path.isfile(os.path.join(ff, n, 'guns.json')):
            shutil.copyfile(os.path.join(ff, n, 'guns.json'), os.path.join(work, n, 'guns.json'))
    if os.path.isfile(os.path.join(ff, '_gun_sounds', 'sounds.json')):
        os.makedirs(os.path.join(work, '_gun_sounds'))
        shutil.copyfile(os.path.join(ff, '_gun_sounds', 'sounds.json'), os.path.join(work, '_gun_sounds', 'sounds.json'))
    _d, rs = K.make(mods, ff=work)
    K.make_script(mods, work)
    hud = os.path.join(staged, 'bw_guns_hud')
    shutil.copytree(hud, os.path.join(mods, 'bw_guns_hud'))
    audio, snd = [], os.path.join(ff, '_class_page', 'sounds', 'bw_guns')       # already under the names BO7 plays
    shutil.rmtree(os.path.join(files, 'audio'), ignore_errors=True)
    if os.path.isdir(snd):
        shutil.copytree(snd, os.path.join(files, 'audio', 'bw_guns'))
        audio = ['bw_guns']
    shutil.rmtree(work)
    by = {}
    for r in rs:
        by.setdefault(r[1], []).append(r[2])
    guns = '\n'.join('- %s: %s' % (n.capitalize(), ', '.join(by[c])) for c, n in K.CATS if c in by)
    return finish(out, 'BO3 guns', time.strftime('%Y-%m-%d %H:%M'), 'Zombies > your loadout > a weapon slot > the tabs BLACK OPS 3', names + [K.MOD, K.GUNMOD, 'bw_guns_hud'], GUNS_START, GUNS_FEEDBACK,
                  {'more': more, 'count': len(rs), 'guns': guns}, loader, game, '', log, audio, 'installed_guns.json', '0 READ ME FIRST - the guns.txt', 'FEEDBACK_GUNS.txt')


def guns_in(mods, maps, zones, staged):
    """BO3's own guns inside a map package: the script for exactly these guns, the sounds, the flashes, the HUD line -> (mod folders, sound folders)"""
    import bo3_own_map_script as X, bo3_weapon_pack as W, class_page_core as K
    work = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(mods))), '_guns_ff')
    shutil.rmtree(work, ignore_errors=True)
    want = {k for m in maps for k in X.guns_of(m, P.recipe(m, zones))}
    put(os.path.join(work, 'bw_guns_map', 'guns.json'), json.dumps({k: v for k, v in W.facts_of(zones).items() if k in want}))
    os.makedirs(os.path.join(work, '_gun_sounds'))
    shutil.copyfile(os.path.join(zones, '_gun_sounds', 'sounds.json'), os.path.join(work, '_gun_sounds', 'sounds.json'))
    K.make_script(mods, work)
    shutil.rmtree(work)
    for n, a in (('bw_guns_hud', staged), ('bw_guns_fx', zones)):
        shutil.rmtree(os.path.join(mods, n), ignore_errors=True)
        shutil.copytree(os.path.join(a, n), os.path.join(mods, n), ignore=shutil.ignore_patterns('*.log', '*.cast'))
    to = os.path.join(os.path.dirname(mods), 'audio', 'bw_guns')
    shutil.rmtree(to, ignore_errors=True)
    shutil.copytree(os.path.join(zones, '_class_page', 'sounds', 'bw_guns'), to)
    return [K.GUNMOD, 'bw_guns_hud', 'bw_guns_fx'], ['bw_guns']


def build(maps, out, zones=P.ZONES, staged=P.STAGED, source='', more='', loader=False, game=P.GAME, log=print, walk=False, guns=False):
    import bo3_own_map_script as X, own_map_mini as M
    if len(maps) > 1:
        log('CAREFUL: all maps of one package are loaded at once. A friend of ours crashed with two (12-04): better one package for each map')
    if not walk:
        X.WALK = {}                                                               # BO3 zombies only when they were tested in this map
    rs = {m: P.recipe(m, zones) for m in maps}
    title = ', '.join(r['title'] for r in rs.values())
    files = os.path.join(out, 'files')
    mods = os.path.join(files, 'mods')
    os.makedirs(mods, exist_ok=True)
    ver = time.strftime('%Y-%m-%d %H:%M')
    import bo3_zone_merge as Z
    mine = {Z.guns_folder(m) for m in maps}
    parts = sorted({f for m in maps for f in P.need(m, zones) if guns or f not in mine})
    import bw_zone_gate as ZG                                                   # ZONE-NAME-GATE-301: no pack with a misnamed zone
    for f in parts:
        try:
            ZG.require_dir(os.path.join(zones, f), f)
        except ZG.ZoneGateRefused as e:
            raise P.Stop(str(e))
    for n in os.listdir(mods):                                                  # an older pack: only our own folders in it
        if n not in parts and (P.ours(n) or n == MENU):
            shutil.rmtree(os.path.join(mods, n))
    for i, f in enumerate(parts):
        a, b = os.path.join(zones, f), os.path.join(mods, f)
        os.makedirs(b, exist_ok=True)
        log('part %d of %d' % (i + 1, len(parts)))
        for n in ('mod.ff', 'mod.json'):
            p, q = os.path.join(a, n), os.path.join(b, n)
            if not os.path.isfile(q) or sha(p) != sha(q):
                shutil.copyfile(p, q)
    src, dst = os.path.join(staged, P.SCRIPTS), os.path.join(mods, P.SCRIPTS)
    for d in ('scripts', 'lua', 'images'):
        os.makedirs(os.path.join(dst, d), exist_ok=True)

    def get(p):
        with open(p, encoding='utf-8', newline='') as f:
            return f.read()
    data = [(m, get(os.path.join(zones, '_own', m, 'data.gsc')).replace('bw_m0_', 'bw_m%d_' % i)) for i, m in enumerate(maps)]
    put(os.path.join(dst, 'scripts', 'zm_blackwing_own_maps.gsc'), X.engine(data, zones=zones))   # only these maps
    put(os.path.join(dst, 'lua', 'blackwing_own_maps_post.lua'), get(os.path.join(HERE, 'own_map_loading_template.lua')).replace('--MAPS', ', '.join('["%s"] = true' % m for m in maps)))
    put(os.path.join(dst, 'lua', 'blackwing_own_minimap_post.lua'), get(os.path.join(HERE, 'own_map_minimap_template.lua')).replace('--PACKS', '\n    '.join(M.lua_pack(m, r) for m, r in rs.items() if r.get('mini'))))
    put(os.path.join(dst, 'mod.json'), json.dumps({'name': 'Blackwing own maps', 'author': 'Blackwing', 'version': '1', 'pack_version': ver, 'type': 'ui', 'requires': ['stock_mod_zones'], 'description': 'Play test: ' + title + '. Private matches.'}, indent=4))
    for n in os.listdir(os.path.join(src, 'images')):
        if n.startswith('bw_mm_') or any(n.startswith('bw_own_%s_' % m) for m in maps):
            shutil.copyfile(os.path.join(src, 'images', n), os.path.join(dst, 'images', n))
    t = P.menu_text(maps, zones, staged)
    put(os.path.join(files, 'for_blackwing_menu', P.LUA), t)
    put(os.path.join(mods, MENU, 'lua', P.LUA), lite(t))
    put(os.path.join(mods, MENU, 'mod.json'), json.dumps({'name': 'Blackwing map list', 'author': 'Blackwing', 'version': '1', 'type': 'ui', 'description': 'Puts our own maps into the Zombies map list.'}, indent=4))
    import own_map_rows as R
    bad = R.lua_error(lite(t))
    if bad and bad != 'not checked':
        raise P.Stop('the map list for friends has a mistake: ' + str(bad))
    way4 = ' or '.join('%s > %s' % ({'WaW': 'World at War', 'BO1': 'Black Ops 1', 'BO2': 'Black Ops 2', 'BO3': 'Black Ops 3', 'Blackwing': 'Blackwing Maps'}.get(R.FIRST_GAME.get(m, r['game']), r['game']), r['title']) for m, r in rs.items())
    way = 'Zombies > Select Match > the tab CUSTOM MAPS > ' + way4
    xs, audio = guns_in(mods, maps, zones, staged) if guns else ([], [])
    return finish(out, title, ver, way, parts + [P.SCRIPTS, MENU] + xs, START, FEEDBACK, {'way4': 'Pick ' + way4.replace(' > ', ', then '), 'more': more, 'alive': '%s%s are still from BO7.' % (
        '' if walk else 'The zombies, ', 'The perk machines' if guns and walk else 'the perk machines' if guns else 'the perk machines and the guns')}, loader, game, source, log, audio)


def zipped(out, to, source='', log=print):
    """one ZIP for the friend, and beside it the instructions, so they are the first thing to see"""
    import zipfile
    out = os.path.normpath(out)
    name = os.path.basename(out)
    os.makedirs(to, exist_ok=True)
    tmp = out + '.zip'
    with zipfile.ZipFile(tmp, 'w', zipfile.ZIP_DEFLATED, compresslevel=1) as z:
        for d, _ds, fs in os.walk(out):
            for n in sorted(fs):
                z.write(os.path.join(d, n), os.path.relpath(os.path.join(d, n), os.path.dirname(out)))
    for p in [tmp] + [os.path.join(out, n) for n in os.listdir(out) if n.endswith('.txt')] + ([source] if source else []):
        q = os.path.join(to, os.path.basename(p))
        shutil.copyfile(p, q)
        if sha(p) != sha(q):
            raise P.Stop('the copy is damaged: ' + q)
    log('%s.zip %.2f GB, sha256 %s' % (name, os.path.getsize(tmp) / 2 ** 30, sha(tmp)))


# ---------------------------------------------------------------------------------------------------------------
# HYBRID play test (12-05): the route that passes the Playtest Center install policy (tools/playtest_policy.py).
# Only plain Kronos script/ui mods (Kronos compiles mods/<m>/scripts/*.gsc itself, evidence: poi_reg.log
# "gsc: custom scripts from ...\mods\blackwing_kino\scripts ... placed ... link -> 0"). No .ff zone, no DLL/EXE, no
# Stock Mod Zones, no zone_* / own_map / zombies_host_maps keys, every file (install.ps1 too) SHA-256 listed.
# Stock BO7 assets on a stock host map: HYBRID, not native; gameplay unverified until an owner-approved live test.
HYBRID_LABEL = 'hybrid, host-map, stock assets; not native; gameplay unverified until an owner-approved live test'
KINO_HYBRID = r'D:\zm_bo7_work\runtime_poc\kino_mod\blackwing_kino'   # = the installed, Kronos-compiled blackwing_kino
HYBRID_MOD = 'blackwing_kino'
HYBRID_ALLOWED_SUFFIXES = {'.gsc', '.lua', '.json', '.png', '.txt', '.md'}
HYBRID_KEEP = '''  -- HYBRID PACK: only Kino der Toten (Hybrid); none of our other modes and maps (their scripts are not on this PC)
  for _, t in ipairs({ MODES, SR_CUSTOM }) do for i = #t, 1, -1 do t[i] = nil end end
  do
    local keep = {}
    for _, c in ipairs(CUSTOM) do if c.key == "kino" then keep[#keep + 1] = c end end
    for i = #CUSTOM, 1, -1 do CUSTOM[i] = nil end
    for i, c in ipairs(keep) do CUSTOM[i] = c end
  end
  for k in pairs(MODE_INDEX) do MODE_INDEX[k] = nil end
'''
HYBRID_INSTALL = r'''# Puts the Blackwing HYBRID play test into Kronos, or takes it out again (-Remove).
# HYBRID: stock BO7 parts on a stock BO7 host map. Not the original BO3 map files, not native.
# Only plain Kronos script/ui mod folders. No zone files, no loader, no other mod is switched off.
# Changes nothing outside its own mod folders, kronos\mods.json and its receipt in kronos\blackwing_playtest.
param([string]$Game = "", [switch]$Remove, [switch]$KeepOthers)
$ErrorActionPreference = "Stop"
$here = Split-Path -Parent $MyInvocation.MyCommand.Path
function Stop-Here($t) { Write-Host ""; Write-Host $t -ForegroundColor Yellow; exit 1 }
if (Get-Process -Name "cod25-cod" -ErrorAction SilentlyContinue) { Stop-Here "BO7 is running. Close it, then start this again. Nothing was changed." }
if (-not $Game) {
    foreach ($d in (Get-PSDrive -PSProvider FileSystem)) {
        foreach ($n in "BO7 Kronos", "Kronos", "Games\BO7 Kronos", "Games\Kronos") {
            $p = Join-Path $d.Root $n
            if (-not $Game -and (Test-Path (Join-Path $p "cod25\kronos\mods"))) { $Game = $p }
        }
    }
}
if (-not $Game) { Stop-Here "BO7 with Kronos was not found. Start files\install.ps1 -Game <the folder with KronosLauncher.exe>. Nothing was changed." }
foreach ($up in "", "..", "..\..", "..\..\..") { $p = Join-Path $Game $up; if (Test-Path (Join-Path $p "cod25\kronos")) { $Game = (Resolve-Path $p).ProviderPath; break } }
$k = Join-Path $Game "cod25\kronos"; $mods = Join-Path $k "mods"
if (-not (Test-Path $mods)) { Stop-Here "No Kronos in $Game (cod25\kronos\mods is missing). Start Kronos once, then try again." }
Write-Host "BO7: $Game"
$list = [IO.File]::ReadAllText((Join-Path $here "files.json")) | ConvertFrom-Json
$keep = Join-Path $k "blackwing_playtest"; $note = Join-Path $keep $list.note; $cfg = Join-Path $k "mods.json"
$ours = '^(blackwing_kino|blackwing_giant|blackwing_origins|bw_map_list)$'
$menuLua = Join-Path $mods "blackwing_menu\lua\blackwing_native_modes_post.lua"
foreach ($m in $list.folders) { if ($m -notmatch $ours) { Stop-Here "The package lists a folder that is not part of this play test: $m. Nothing was changed." } }
function Write-Text($p, $t) { [IO.File]::WriteAllText($p, $t, (New-Object Text.UTF8Encoding($false))) }
function Read-Cfg { if (Test-Path $cfg) { $j = [IO.File]::ReadAllText($cfg) | ConvertFrom-Json } else { $j = New-Object PSObject }; if (-not $j.PSObject.Properties["enabled"]) { $j | Add-Member NoteProperty enabled (New-Object PSObject) }; return $j }
function Remove-Ours {
    if (-not (Test-Path $note)) { return $false }
    $r = [IO.File]::ReadAllText($note) | ConvertFrom-Json
    foreach ($m in @($r.copied)) {
        $p = Join-Path $mods $m
        if ($m -match $ours -and (Test-Path $p)) { Remove-Item -Recurse -Force -LiteralPath $p -Confirm:$false }
    }
    $j = Read-Cfg
    foreach ($x in $r.enabled_before.PSObject.Properties) {
        if ($x.Value -is [string]) { $j.enabled.PSObject.Properties.Remove($x.Name) } else { $j.enabled | Add-Member NoteProperty $x.Name ([bool]$x.Value) -Force }
    }
    Write-Text $cfg ($j | ConvertTo-Json -Depth 20)
    Remove-Item -Force -LiteralPath $note -Confirm:$false
    return $true
}
if ($Remove) {
    if (Remove-Ours) { Write-Host "$($list.title): out of BO7. Your own mods are as before." -ForegroundColor Green } else { Write-Host "Nothing of it is installed." }
    exit 0
}
Write-Host "Checking the files..."
foreach ($f in $list.files) {
    $p = Join-Path $here $f.path
    if (-not (Test-Path -LiteralPath $p)) { Stop-Here "A file is missing: $($f.path). Download the whole package again. Nothing was changed." }
    if ((Get-FileHash -LiteralPath $p -Algorithm SHA256).Hash -ne $f.sha256) { Stop-Here "A file is damaged: $($f.path). Download it again. Nothing was changed." }
}
$null = Remove-Ours
function Test-Same($m) {
    foreach ($f in $list.files) {
        $rel = ([string]$f.path) -replace '/', '\'
        $pre = "mods\$m\"
        if (-not $rel.StartsWith($pre)) { continue }
        $p = Join-Path $mods ($m + "\" + $rel.Substring($pre.Length))
        if (-not (Test-Path -LiteralPath $p)) { return $false }
        if ((Get-FileHash -LiteralPath $p -Algorithm SHA256).Hash -ne $f.sha256) { return $false }
    }
    return $true
}
$copy = @(); $present = @()
foreach ($m in $list.folders) {
    if ($m -eq "bw_map_list" -and (Test-Path $menuLua)) {
        if ([IO.File]::ReadAllText($menuLua).Contains("Kino der Toten (Hybrid)")) { Write-Host "Your Blackwing Menu already has the row Kino der Toten (Hybrid): the small map list is not needed."; continue }
        Stop-Here "Your Blackwing Menu is older and has no row Kino der Toten (Hybrid). Update the Blackwing Menu first. Nothing was changed."
    }
    $p = Join-Path $mods $m
    if (Test-Path $p) {
        if (Test-Same $m) { Write-Host "$m is already there with exactly these files: it stays as it is."; $present += $m; continue }
        Stop-Here "The mod folder $m is already there with other files and is not from this play test. Nothing was changed."
    }
    $copy += $m
}
New-Item -ItemType Directory -Force $keep | Out-Null
if (Test-Path $cfg) { Copy-Item -LiteralPath $cfg (Join-Path $keep ("mods_before_{0:yyyyMMdd_HHmmss}.json" -f (Get-Date))) }
$j = Read-Cfg; $before = @{}
foreach ($m in ($copy + $present)) { if ($j.enabled.PSObject.Properties[$m]) { $before[$m] = [bool]$j.enabled.$m } else { $before[$m] = "none" } }
Write-Text $note (@{ copied = $copy; present = $present; enabled_before = $before; version = $list.version; route = "hybrid" } | ConvertTo-Json -Depth 5)
$i = 0
foreach ($m in $copy) { $i++; Write-Host ("Copy {0} of {1}: {2}" -f $i, $copy.Count, $m); Copy-Item -Recurse -LiteralPath (Join-Path $here "mods\$m") (Join-Path $mods $m) }
foreach ($m in ($copy + $present)) { $j.enabled | Add-Member NoteProperty $m $true -Force }
Write-Text $cfg ($j | ConvertTo-Json -Depth 20)
Write-Host ""
Write-Host "$($list.title) is in (HYBRID, stock BO7 parts, not native). Start KronosLauncher.exe, then: $($list.way)" -ForegroundColor Green
'''
HYBRID_START = '''{title}: private HYBRID play test
Version {version}

WHAT THIS IS
{label}.
The Kino rooms, boarded doors, power, perks, box, teleporter, Pack-a-Punch and rounds are rebuilt with BO7's OWN parts
in the lake house of Ashes of the Damned (host map zm_sat_firefly). It is NOT the original BO3 Kino map and needs no
Black Ops 3 files, no zone files and no extra loader. Only two plain Kronos mod folders: {folders}.

YOU NEED
1. BO7 with Kronos
2. Nothing else. No Stock Mod Zones, no DLL.

HOW TO INSTALL
1. Easiest: Blackwing Playtest Center, pick this package, INSTALL. Or extract the ZIP and double-click INSTALL
   (you can read the script first: files\\install.ps1)
2. BO7 must be closed. Your other mods are NOT switched off.
3. Start KronosLauncher.exe, then: {way}

WHAT THE LIVE TEST MUST CHECK (owner-approved test only)
- The row Kino der Toten (Hybrid) appears in Standard and starts Ashes of the Damned
- The Kino rooms appear in the lake house (loading picture first), you spawn inside
- Doors open and cost points, power switch, perks, box, wall guns, teleporter, Pack-a-Punch
- Zombies reach you in every room, rounds go up, no falling through floors
- Two players: both see the same rooms, doors and machines (not tested yet)

HOW TO TAKE IT OUT
Close BO7. Playtest Center: REMOVE. Or double-click REMOVE. Folders that were already on your PC before stay.

PLEASE TELL US
Fill in FEEDBACK.txt and send it back, with a screenshot or a clip if you can.
'''


def hybrid_menu_text(lua_path=None):
    """the menu Lua with Kino der Toten (Hybrid) as the only row: no OWN maps (they need zone files), no modes"""
    import own_map_rows as R
    t = R.read_text(lua_path or R.LUA)
    b, e = R.block_span(t)
    nl = '\r\n' if '\r\n' in t else '\n'
    t = t[:b] + R.make_block({}, {}).replace('\n', nl) + t[e:]
    mark = '  -- OWN MAPS BEGIN'
    if t.count(mark) != 1 or 'key = "kino", title = "Kino der Toten (Hybrid)"' not in t:
        raise P.Stop('the menu Lua has no Kino der Toten (Hybrid) row to keep')
    t = t.replace(mark, HYBRID_KEEP.replace('\n', nl) + mark)
    bad = R.lua_error(t)
    if bad and bad != 'not checked':
        raise P.Stop('the hybrid map list has a mistake: ' + str(bad))
    return t


def hybrid_mod_problems(folder):
    """why a mod folder may NOT go into a hybrid package (the same rules as tools/playtest_policy.py), [] = clean"""
    import playtest_policy as POL
    bad, name = [], os.path.basename(os.path.normpath(folder))
    if not POL.FOLDER_RE.match(name) or name in POL.PROTECTED_FOLDERS:
        bad.append('%s is not a project-owned bw_*/blackwing_* folder' % name)
    mj = os.path.join(folder, 'mod.json')
    try:
        with open(mj, encoding='utf-8-sig') as f:
            j = json.load(f)
    except (OSError, ValueError) as exc:
        return bad + ['%s/mod.json unreadable: %s' % (name, exc)]
    if not isinstance(j, dict):
        return bad + ['%s/mod.json is not an object' % name]
    for k in sorted(POL.UNSIGNED_ROUTE_KEYS & set(j)):
        bad.append('%s/mod.json uses the unsigned-zone key %s' % (name, k))
    for r in sorted({str(x) for x in (j.get('requires') or [])} & POL.BLOCKED_REQUIREMENTS):
        bad.append('%s requires %s' % (name, r))
    for d, _ds, fs in os.walk(folder):
        for n in fs:
            rel = os.path.relpath(os.path.join(d, n), folder).replace(os.sep, '/')
            sfx = os.path.splitext(n)[1].lower()
            if sfx == '.ff' or sfx in POL.EXECUTABLE_SUFFIXES or sfx in POL.SCRIPT_SUFFIXES:
                bad.append('%s/%s is a zone/binary/script file' % (name, rel))
            elif sfx not in HYBRID_ALLOWED_SUFFIXES and not rel.startswith('scripts/compiled/'):
                bad.append('%s/%s has an unexpected type' % (name, rel))
    return bad


def build_hybrid(out, source=KINO_HYBRID, lua_path=None, log=print, version=None,
                 title='Kino der Toten (Hybrid)', host_map='zm_sat_firefly',
                 way='Zombies > Select Match > Standard > BLACKWING STATION > Kino der Toten (Hybrid)',
                 dry_run=False, mod_folder='blackwing_kino', include_menu=True):
    """Hybrid play-test package. include_menu=False drops bw_map_list (for v2 Giant/Origins
    where menu rows live in blackwing_menu instead)."""
    """Hybrid play-test package. mod_folder overrides the destination mod folder name
    (default blackwing_kino) so Giant/Origins don't overwrite Kino."""
    # Blocker Doctor gate runs AFTER build; patch files.json ready/status accordingly.
    ready_flag = True
    try:
        import blocker_doctor as BD
        findings = BD.check_hybrid_package(Path(out))
        if any(getattr(f, "status", "") == "RED" for f in findings):
            ready_flag = False
    except Exception:
        ready_flag = False
    files = os.path.join(out, 'files')
    shutil.rmtree(files, ignore_errors=True)
    mods = os.path.join(files, 'mods')
    dst = os.path.join(mods, mod_folder)
    shutil.copytree(source, dst, ignore=shutil.ignore_patterns('compiled', '__pycache__', '*.log', '*.bak'))
    # ship compiled .gscc scripts (Kronos cache excluded above, but real compiled scripts must ship)
    src_compiled = os.path.join(source, 'scripts', 'compiled')
    dst_compiled = os.path.join(dst, 'scripts', 'compiled')
    if os.path.isdir(src_compiled):
        os.makedirs(dst_compiled, exist_ok=True)
        for name in os.listdir(src_compiled):
            if name.endswith('.gscc'):
                with open(os.path.join(src_compiled, name), 'rb') as fh:
                    head = fh.read(16)
                # 12-06 live: a .gscc without a script-name hash (bytes 8..15 zero) makes Kronos log
                # "link ... failed (-2)" and stop linking every later mod. Never ship one.
                if len(head) < 16 or head[1:4] != b'GSC' or head[8:16] == bytes(8):
                    raise ValueError('%s has no script name; rebuild with acts.exe -t gscc -g bo7 -p pc '
                                     '--name custom_scripts/<file>.gsc' % name)
                shutil.copy2(os.path.join(src_compiled, name), os.path.join(dst_compiled, name))
    put(os.path.join(mods, MENU, 'lua', P.LUA), hybrid_menu_text(lua_path))
    put(os.path.join(mods, MENU, 'mod.json'), json.dumps({'name': 'Blackwing map list (hybrid Kino)', 'author': 'Blackwing', 'version': '1', 'type': 'ui',
                                                          'description': 'Puts Kino der Toten (Hybrid) into the Zombies map list (Standard). ' + HYBRID_LABEL + '.'}, indent=4))
    for m in ((dst, os.path.join(mods, MENU)) if include_menu else (dst,)):
        bad = hybrid_mod_problems(m)
        if bad:
            raise P.Stop('the hybrid package would not pass the install policy: ' + '; '.join(bad[:5]))
    folders = [mod_folder, MENU]
    put(os.path.join(files, 'install.ps1'), HYBRID_INSTALL.replace('\n', '\r\n'))
    put(os.path.join(files, 'report.ps1'), REPORT.replace('\n', '\r\n'))
    put(os.path.join(out, 'INSTALL.cmd'), CMD.format(''))
    put(os.path.join(out, 'REMOVE.cmd'), CMD.format(' -Remove'))
    put(os.path.join(out, 'REPORT (after a crash).cmd'), CMD.format('').replace('install.ps1', 'report.ps1'))
    rows, total = [], 0
    for d, _ds, fs in os.walk(files):
        for n in sorted(fs):
            p = os.path.join(d, n)
            r = os.path.relpath(p, files)
            if r == 'files.json':
                continue                                           # install.ps1 IS listed: the policy verifies it too
            total += os.path.getsize(p)
            rows.append({'path': r.replace(os.sep, '/'), 'sha256': sha(p).upper()})
    title, ver = title, version or time.strftime('%Y-%m-%d %H:%M')
    way = way
    put(os.path.join(files, 'files.json'), json.dumps({
        'title': title, 'version': ver, 'way': way, 'folders': folders, 'audio': [], 'note': 'installed_kino_hybrid.json',
'bytes': total, 'memory_gb': memory(folders), 'two_players_tested': False, 'route': 'hybrid', 'label': HYBRID_LABEL,
            'host_map': host_map, 'assets': 'stock BO7', 'native_bo7_certified': False, 'live_verified': False,
            'ready': (not dry_run) and ready_flag, 'dry_run': dry_run, 'status': ('PLACEHOLDER_PENDING_REAL_SCRIPT_SOURCE' if dry_run else ('READY_FOR_REVIEW' if ready_flag else 'BLOCKED_BY_BLOCKER_DOCTOR')),
          'files': rows}, indent=1))
    # Post-build Blocker Doctor gate: recompute ready against the actual package.
    try:
        import blocker_doctor as BD, json as _j
        _fj = Path(files) / "files.json"
        _data = _j.loads(_fj.read_text(encoding="utf-8"))
        _findings = BD.check_hybrid_package(Path(out))
        _red = any(getattr(f, "status", "") == "RED" for f in _findings)
        _data["ready"] = (not dry_run) and (not _red)
        _data["status"] = ("PLACEHOLDER_PENDING_REAL_SCRIPT_SOURCE" if dry_run
                           else ("READY_FOR_REVIEW" if not _red else "BLOCKED_BY_BLOCKER_DOCTOR"))
        _fj.write_text(_j.dumps(_data, indent=1), encoding="utf-8")
    except Exception:
        pass
    f = {'title': title, 'version': ver, 'way': way, 'label': HYBRID_LABEL[0].upper() + HYBRID_LABEL[1:], 'folders': ', '.join(folders)}
    put(os.path.join(out, '0 READ ME FIRST - how to install and play.txt'), HYBRID_START.format(**f).replace('\n', '\r\n'))
    put(os.path.join(out, 'FEEDBACK.txt'), FEEDBACK.format(**f).replace('\n', '\r\n'))
    log('%s: %d folders, %d files, %d bytes in %s (%s)' % (title, len(folders), len(rows), total, out, HYBRID_LABEL))
    return out



# ---------------------------------------------------------------- WHAT LOOKS WRONG, read from a report a friend sent (FRIEND-PACK-109)
LOADER_NAMES = ('d3dcompiler_47.dll', 'pdh.dll', 'hid.dll', 'tbs.dll', 'ztron_share.dll', 'mscms.dll', 'wer.dll',
                'winmm.dll', 'ncrypt.dll', 'mfplat.dll', 'iphlpapi.dll')   # = playtest_policy.LOADER_NAMES (kept equal by a test)
ERROR_LINE = re.compile(r'(?i)\b(error|exception|fatal|failed|access violation)\b')


def whats_wrong(report, pack=None):
    """report = the text of blackwing_report.txt; pack = files.json of the pack the friend has (dict) or None.
    -> list of plain-word problems. Only reads the text. Works on old reports too (the file list is in every report)."""
    out, sec = [], ''
    mods, sections = {}, {}
    for line in report.splitlines():
        m = re.match(r'== (.+?)( \(the end of it\))?$', line.strip())
        if m:
            sec = m.group(1); sections.setdefault(sec, []); continue
        if sec:
            sections[sec].append(line)
        m = re.match(r'file (\S+)\s+(\d+) bytes\s+(\d{4}-\d{2}-\d{2})\s+version\s*(.*)$', line.strip())
        if m and m.group(1).lower() in LOADER_NAMES and not sec:
            n, size, day, ver = m.group(1).lower(), int(m.group(2)), m.group(3), m.group(4).strip() or 'none'
            if n == 'd3dcompiler_47.dll':
                want = _pack_dll_size(pack)
                if want is not None and size != want:
                    out.append('d3dcompiler_47.dll is %d bytes, the Stock Mod Zones one in the pack is %d bytes: run INSTALL again.' % (size, want))
                continue
            out.append('Unexpected loader file %s: %d bytes, dated %s, version %s. Only Stock Mod Zones\' d3dcompiler_47.dll is expected.' % (n, size, day, ver))
    for line in sections.get('mods', []):
        parts = line.split()
        if parts:
            mods[parts[0]] = parts[1:]
    if pack:
        for f in pack.get('folders', []):
            if mods and f not in mods:
                out.append('Missing part of the map: mods\\%s is not installed.' % f)
        m = re.search(r'with page file ([\d.,]+) GB', report)
        need = pack.get('memory_gb')
        if m and need:
            have = float(m.group(1).replace(',', ''))
            if have < need:
                out.append('Memory: RAM + page file is %.0f GB, the pack needs about %.0f GB.' % (have, need))
    for key in ('crash\\crash.txt', 'Logs\\stock_mod_zones.log'):
        for line in sections.get(key, []):
            if ERROR_LINE.search(line):
                out.append('First error line in %s: %s' % (key, line.strip()))
                break
    return out


def _pack_dll_size(pack):
    """size of the pack's own d3dcompiler_47.dll when files.json lists it (new packs add 'size'); else None"""
    for r in (pack or {}).get('files', []):
        if r.get('path', '').replace('/', '\\').lower().endswith('stock_mod_zones_by_its_maker\\d3dcompiler_47.dll') and 'size' in r:
            return int(r['size'])
    return None


def check(out):
    files = os.path.join(out, 'files')
    with open(os.path.join(files, 'files.json'), encoding='utf-8') as f:
        j = json.load(f)
    return [r['path'] for r in j['files'] if not os.path.isfile(os.path.join(files, r['path'])) or sha(os.path.join(files, r['path'])).upper() != r['sha256']]


def main(a=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('maps', nargs='+')
    ap.add_argument('--out')
    ap.add_argument('--source', default='', help='a ZIP with the tools source that goes along')
    ap.add_argument('--zip-to', default='', help='then one ZIP and the instructions into this folder')
    ap.add_argument('--loader', action='store_true', help='Stock Mod Zones goes along, unchanged')
    ap.add_argument('--packs', default='rifles,smgs,heavy,fx', help='guns: which packs')
    ap.add_argument('--walk', action='store_true', help='the walking BO3 zombies go along')
    ap.add_argument('--guns', action='store_true', help="the map's own BO3 guns go along (walls, box, start pistol)")
    ap.add_argument('--more', default='', help='one more line for WHAT TO EXPECT')
    ap.add_argument('--source-mod', default='', help='hybrid: the plain script mod folder (default: the hybrid Kino)')
    ap.add_argument('--mod-folder', default='', help='hybrid: destination mod folder name (default blackwing_kino)')
    ap.add_argument('--title', default='', help='hybrid: package title (default Kino der Toten (Hybrid))')
    ap.add_argument('--host-map', default='', help='hybrid: host map id (default zm_sat_firefly)')
    ap.add_argument('--dry-run', action='store_true', help='hybrid: generate a PLACEHOLDER package marked NOT READY')
    o = ap.parse_args(a)
    try:
        if o.maps[0] == 'check':
            bad = check(o.maps[1])
            print('damaged or missing: ' + ', '.join(bad) if bad else 'every file is right')
            return 1 if bad else 0
        if not o.out:
            raise P.Stop('--out is missing')
        try:
            import storage_manager as _sm
            _sm.require_space(o.out, _sm._SPACE_MINIMUMS["conversion_gb"], "own map pack output")
            if o.zip_to:
                _sm.require_space(o.zip_to, _sm._SPACE_MINIMUMS["conversion_gb"], "own map zip output")
        except ImportError:
            pass
        if o.maps[0] == 'hybrid':                                  # policy-clean: plain script mods, stock assets
            build_hybrid(o.out, source=o.source_mod or KINO_HYBRID,
                         title=o.title or 'Kino der Toten (Hybrid)',
                         host_map=o.host_map or 'zm_sat_firefly',
                         dry_run=o.dry_run,
                         mod_folder=o.mod_folder or None)
        elif o.maps[0] == 'guns':
            build_guns(o.packs.split(','), o.out, o.more and o.more + chr(10), o.loader)
        else:
            build(o.maps, o.out, more=o.more and o.more + chr(10), loader=o.loader, source='' if o.zip_to else o.source, walk=o.walk, guns=o.guns)
        if o.zip_to:
            zipped(o.out, o.zip_to, o.source)
    except P.Stop as e:
        sys.exit(str(e))


if __name__ == '__main__':
    sys.exit(main())
