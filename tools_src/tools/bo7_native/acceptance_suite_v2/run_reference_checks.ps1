param(
    [Parameter(Mandatory = $true)]
    [string] $GodotExe
)

$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $MyInvocation.MyCommand.Path
$checker = Join-Path $root 'native_loader_acceptance_suite\verify_acceptance_suite.py'
$project = Join-Path $root 'godot_qa_harness'

if (-not (Test-Path -LiteralPath $GodotExe -PathType Leaf)) {
    throw "Godot executable not found: $GodotExe"
}

Write-Host '[1/2] Checking Acceptance Suite v2 manifest and asset hashes...'
& py -3.12 $checker --self-check
if ($LASTEXITCODE -ne 0) { throw "Acceptance Suite self-check failed with exit code $LASTEXITCODE" }

Write-Host '[2/2] Running Godot 4 reference-host QA (not BO7)...'
$oldErrorActionPreference = $ErrorActionPreference
$ErrorActionPreference = 'Continue'
$output = & $GodotExe --headless --path $project 2>&1
$exitCode = $LASTEXITCODE
$ErrorActionPreference = $oldErrorActionPreference
$output | ForEach-Object { Write-Host $_ }
if ($exitCode -ne 0) { throw "Godot reference QA failed with exit code $exitCode" }
if (($output -join "`n") -notmatch 'QA_GODOT4_PASS: meshes=3/3 textures=3/3 trimesh_collisions=3/3 nav_polygons=\d+') {
    throw 'Godot exited successfully but did not emit the expected QA_GODOT4_PASS marker.'
}

Write-Host 'REFERENCE_HOST_CHECKS_PASS: integrity suite + Godot QA passed. BO7 runtime status is unchanged/unverified.'
