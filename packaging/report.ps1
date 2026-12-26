# writes one text file on the Desktop that shows why BO7 crashed. Only reads. Sends nothing: you decide who gets the file.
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
    foreach ($f in @($pk.folders | Where-Object { $_ -ne "bw_map_list" -or -not ((Test-Path -LiteralPath (Join-Path $k "mods\blackwing_menu\lua\blackwing_native_modes_post.lua")) -and (Test-Path -LiteralPath (Join-Path $PSScriptRoot "for_blackwing_menu\blackwing_native_modes_post.lua"))) })) { if (-not (Test-Path -LiteralPath (Join-Path $k ("mods\" + $f)))) { $w.Add(("Missing part of the map: mods\{0} is not installed. Run INSTALL again." -f $f)) } }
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
