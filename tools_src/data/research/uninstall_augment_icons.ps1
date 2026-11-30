# Removes the Blackwing Augments-page icon pictures that tools\make_augment_icons.py added (11-29).
# Deletes ONLY the files named in icons_added_files.txt, and only when they sit in
# C:\BO7 Kronos\cod25\kronos\Assets\Images\blackwing_augments\ and are named bw_aug_*.png. The folder is removed when
# it is left empty. Nothing else in Assets\Images is touched.
# Usage (PowerShell):  & "C:\BO7 Kronos\blackwing_bo7_prototype\data\research\uninstall_augment_icons.ps1"
#   -WhatIf        show what would be removed, remove nothing
#   -AlsoManifest  also remove icons.json and icons_added_files.txt (the Lua then has no icon names to read)
param([switch]$WhatIf, [switch]$AlsoManifest)
$here = Split-Path -Parent $MyInvocation.MyCommand.Path
$list = Join-Path $here 'icons_added_files.txt'
$dir = 'C:\BO7 Kronos\cod25\kronos\Assets\Images\blackwing_augments'
if (-not (Test-Path -LiteralPath $list)) { "no list at $list - nothing to do"; return }
$removed = 0; $gone = 0; $refused = 0
foreach ($line in (Get-Content -LiteralPath $list -Encoding UTF8)) {
    $p = $line.Trim()
    if ($p -eq '') { continue }
    $leaf = Split-Path -Leaf $p
    $parent = Split-Path -Parent $p
    if ($parent -ine $dir -or $leaf -notlike 'bw_aug_*.png') { "refused (not one of ours): $p"; $refused++; continue }
    if (-not (Test-Path -LiteralPath $p)) { $gone++; continue }
    if ($WhatIf) { "would remove $p" } else { Remove-Item -LiteralPath $p -Force -Confirm:$false }
    $removed++
}
if (-not $WhatIf -and (Test-Path -LiteralPath $dir) -and -not (Get-ChildItem -LiteralPath $dir -Force)) {
    Remove-Item -LiteralPath $dir -Force -Confirm:$false
    "removed the empty folder $dir"
}
if ($AlsoManifest -and -not $WhatIf) {
    foreach ($f in 'icons.json', 'icons_added_files.txt') {
        $p = Join-Path $here $f
        if (Test-Path -LiteralPath $p) { Remove-Item -LiteralPath $p -Force -Confirm:$false }
    }
    "removed icons.json and icons_added_files.txt"
}
$verb = if ($WhatIf) { 'would remove' } else { 'removed' }
"$verb $removed pictures; $gone were already gone; $refused refused"
