# build_model_viewer_exe.ps1 - Windows .exe build for the Blackwing Model Viewer (adapted 12-01).
#   powershell -File tools\build_model_viewer_exe.ps1
# Makes "Blackwing Model Viewer.exe" (PyInstaller one-file, windowed) in tools\dist\.
# Needs Python 3.12 with numpy, Pillow and PyInstaller. It does NOT install anything: if PyInstaller is missing it
# stops and tells you the pip command. See MODEL_VIEWER_EXE_BUILD.md.

$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot
Write-Host "Blackwing Model Viewer - Windows .exe build"
try {
    & py -3.12 --version
    if ($LASTEXITCODE -ne 0) { throw "Python 3.12 (py -3.12) was not found." }
    & py -3.12 -B build_all_exes.py --check --only model_viewer --out (Join-Path $PSScriptRoot "dist")
    if ($LASTEXITCODE -eq 75) { exit 75 }
    if ($LASTEXITCODE -ne 0) { throw "See the build checks above." }
    foreach ($f in @("model_viewer.pyw", "model_viewer_core.py", "model_bundle_check.py", "model_convert.py", "model_viewer.spec")) {
        if (-not (Test-Path $f)) { throw "$f is missing from $PSScriptRoot - the exe needs it." }
    }
    & py -3.12 -B -c "import numpy, PIL, PyInstaller"
    if ($LASTEXITCODE -ne 0) {
        throw "numpy / Pillow / PyInstaller not installed for Python 3.12. Install them yourself: py -3.12 -m pip install numpy pillow pyinstaller"
    }
    Write-Host "Self-test before building (checked-in test bundle must PASS):"
    & py -3.12 -B model_viewer_core.py check tests\test_bundle\bw_models --quiet
    if ($LASTEXITCODE -ne 0) { throw "model_viewer_core.py check failed on tests\test_bundle - fix that first." }
    & py -3.12 -B build_all_exes.py --only model_viewer --out (Join-Path $PSScriptRoot "dist")
    if ($LASTEXITCODE -eq 75) { exit 75 }
    if ($LASTEXITCODE -ne 0) { throw "See the build checks above." }
    $exe = Join-Path $PSScriptRoot "dist\Blackwing Model Viewer.exe"
    if (-not (Test-Path $exe)) { throw "The .exe was not produced." }
    Write-Host "Build OK: $exe"
    Write-Host "Copy it into the folder that holds Blackwing Studio.exe (Studio finds it by exe_name 'Blackwing Model Viewer')."
    Write-Host "The .exe is not signed: SmartScreen may warn on first run - see MODEL_VIEWER_EXE_BUILD.md."
} catch {
    Write-Host "BUILD FAILED: $($_.Exception.Message)"
    exit 1
}
