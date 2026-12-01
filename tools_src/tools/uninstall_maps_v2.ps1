# uninstall_maps_v2.ps1 - roll back install_maps_v2.ps1 from its backup (D:\zm_bo7_backups\last_install_maps_v2.txt
# names it, or pass -Backup <dir>): removes mods\blackwing_import_maps_v2, puts back the old bundle, the 3 menu Lua
# files and the import switch stores. Refuses while BO7 (cod25-cod.exe) is running unless -Force.
param([string]$Backup = "", [switch]$Force)
$ErrorActionPreference = "Stop"
$K = "C:\BO7 Kronos\cod25\kronos"
$LuaDir = Join-Path $K "mods\blackwing_menu\lua"

if ((Get-Process -Name "cod25-cod" -ErrorAction SilentlyContinue) -and -not $Force) {
    Write-Output "BO7 is running: close it first (or -Force). Nothing changed."
    exit 1
}
if ($Backup -eq "") { $Backup = (Get-Content "D:\zm_bo7_backups\last_install_maps_v2.txt" -Raw).Trim() }
if (-not (Test-Path (Join-Path $Backup "lua"))) { throw "no install backup at $Backup" }

$v2 = Join-Path $K "mods\blackwing_import_maps_v2"
if (Test-Path $v2) { Remove-Item $v2 -Recurse -Force; Write-Output "removed $v2" }
$oldB = Join-Path $Backup "blackwing_import_maps"
if (Test-Path $oldB) {
    $dst = Join-Path $K "mods\blackwing_import_maps"
    if (Test-Path $dst) { Remove-Item $dst -Recurse -Force }
    Copy-Item $oldB $dst -Recurse
    Write-Output "restored $dst"
}
Get-ChildItem (Join-Path $Backup "lua") -File | ForEach-Object {
    Copy-Item $_.FullName (Join-Path $LuaDir $_.Name) -Force
    Write-Output "restored lua\$($_.Name)"
}
$cfg = Join-Path $Backup "cfg"
if (Test-Path $cfg) {
    Get-ChildItem $cfg -Directory | ForEach-Object {
        $dst = Join-Path $K $_.Name
        if (Test-Path $dst) { Remove-Item $dst -Recurse -Force }
        Copy-Item $_.FullName $dst -Recurse
    }
    Write-Output "restored the geo_imp_*cfg switch stores"
}
Write-Output "DONE: rolled back to the state before the v2 install ($Backup). Restart BO7."
