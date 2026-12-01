# install_maps_v2.ps1 - swap the imported-map bundle in kronos\mods to the v2 bundle (11-30)
#   1. backs up the live files (old bundle, the 3 menu Lua files, the import switch stores)
#   2. removes mods\blackwing_import_maps (the old bundle)
#   3. runs map_import.py bundle-switch on --name maps_v2 (copies D:\zm_bo7_staging\mods\blackwing_import_maps_v2)
#   4. copies the staged Lua (D:\zm_bo7_staging\lua_v2) over mods\blackwing_menu\lua
# Refuses while BO7 (cod25-cod.exe) is running unless -Force. Undo: uninstall_maps_v2.ps1
param([switch]$Force)
$ErrorActionPreference = "Stop"
$K = "C:\BO7 Kronos\cod25\kronos"
$Tools = Split-Path -Parent $MyInvocation.MyCommand.Path
$StageLua = "D:\zm_bo7_staging\lua_v2"
$StageBundle = "D:\zm_bo7_staging\mods\blackwing_import_maps_v2"
$LuaDir = Join-Path $K "mods\blackwing_menu\lua"
$LuaFiles = @("blackwing_menu_post.lua", "blackwing_native_modes_post.lua", "blackwing_statuslog_post.lua")

if ((Get-Process -Name "cod25-cod" -ErrorAction SilentlyContinue) -and -not $Force) {
    Write-Output "BO7 is running: close it first (or -Force). Nothing changed."
    exit 1
}
foreach ($f in $LuaFiles) { if (-not (Test-Path (Join-Path $StageLua $f))) { throw "missing staged $f in $StageLua" } }
if (-not (Test-Path (Join-Path $StageBundle "bundle.json"))) { throw "missing staged bundle $StageBundle" }
# 11-30: Kronos silently dropped a 3.75 MB bundle script; the bundle is split into parts under 2.4 MB each
$gscs = @(Get-ChildItem (Join-Path $StageBundle "scripts") -Filter "*.gsc")
foreach ($g in $gscs) {
    if ($g.Length -gt 2500000) { throw "$($g.Name) is $($g.Length) bytes (over 2.5 MB: Kronos drops it). Rebuild the bundle split." }
}
Write-Output "staged bundle: $($gscs.Count) script(s): $(($gscs | ForEach-Object { "$($_.Name) $($_.Length)" }) -join ', ')"

# 1. backup
$stamp = Get-Date -Format "MMdd_HHmm"
$B = "D:\zm_bo7_backups\${stamp}_install_maps_v2"
New-Item -ItemType Directory -Force (Join-Path $B "lua") | Out-Null
foreach ($f in $LuaFiles) { Copy-Item (Join-Path $LuaDir $f) (Join-Path $B "lua\$f") }
$old = Join-Path $K "mods\blackwing_import_maps"
if (Test-Path $old) { Copy-Item $old (Join-Path $B "blackwing_import_maps") -Recurse }
New-Item -ItemType Directory -Force (Join-Path $B "cfg") | Out-Null
Get-ChildItem $K -Directory | Where-Object { $_.Name -like "geo_imp_*cfg" } | ForEach-Object {
    Copy-Item $_.FullName (Join-Path $B "cfg\$($_.Name)") -Recurse
}
Set-Content -Path "D:\zm_bo7_backups\last_install_maps_v2.txt" -Value $B -Encoding utf8
Write-Output "backup: $B"

# 2. old bundle out
if (Test-Path $old) { Remove-Item $old -Recurse -Force; Write-Output "removed $old" }

# 3. v2 bundle in (also sets every v2 pack's switch stores to run 0: the F7 pick / lobby handoff switches one on)
& py -3.12 (Join-Path $Tools "map_import.py") bundle-switch on --name maps_v2
if ($LASTEXITCODE -ne 0) { throw "bundle-switch failed ($LASTEXITCODE); roll back with uninstall_maps_v2.ps1" }

# 4. staged Lua over the live Lua
foreach ($f in $LuaFiles) { Copy-Item (Join-Path $StageLua $f) (Join-Path $LuaDir $f) -Force }
Write-Output "Lua: $($LuaFiles -join ', ') copied from $StageLua"
Write-Output "DONE: v2 bundle installed. Restart BO7. Roll back: powershell -File `"$Tools\uninstall_maps_v2.ps1`""
