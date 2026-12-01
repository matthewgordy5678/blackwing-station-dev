<#
.SYNOPSIS
  Leave the current BO7 Zombies match and go back to the Zombies lobby (test automation helper).

.DESCRIPTION
  Steps (all input is absolute-position mouse + scan-code keys, which BO7 accepts):
    1. Bring the BO7 window to the front (process cod25-cod / cod).
    2. If -F7Open is given, press Esc once to close the Blackwing F7 menu.
    3. Press Esc to open the PAUSE menu (buttons on the right).
    4. Click LEAVE MATCH.
    5. Click the confirm button ("Yes"/"Leave") in the dialog, optionally also press Enter.
    6. Optional: save a screenshot so the caller can verify the result.

  Click points are given in "screenshot coordinates": a screenshot of a 1920x1080 screen scaled down
  to 1400 pixels wide (1400 x 787.5). The script scales them to the primary screen's real size, so it
  also works on other 16:9 resolutions.

  Measured at 1920x1080 (1400-wide coordinates), in-match pause menu:
    LEAVE MATCH      ~ (1030, 447)
    QUIT TO DESKTOP  ~ (1045, 402)   <- never clicked by this script
    RETURN TO GAME   ~ (1045, 135)
  The confirm dialog's position is NOT measured yet. Default (700, 455) = a little below screen centre,
  where BO7/BO6 put the first button of a centred popup. Use -StepShots on the first run to find it,
  then pass -ConfirmX/-ConfirmY.

.PARAMETER F7Open
  The Blackwing F7 menu is open: press Esc once first to close it.
.PARAMETER LeaveX / LeaveY
  LEAVE MATCH button, 1400-wide screenshot coordinates. Default 1030, 447.
.PARAMETER ConfirmX / ConfirmY
  Confirm ("Yes") button in the leave dialog, 1400-wide screenshot coordinates. Default 700, 455.
.PARAMETER ConfirmEnter
  After clicking the confirm button, also press Enter (in case the click only highlighted it).
.PARAMETER ScreenshotPath
  Save a PNG of the primary screen here after the last step (waits -ShotDelayMs first).
.PARAMETER StepShots
  Also save a PNG after each step, next to ScreenshotPath (or in %TEMP%) as <name>_1_pause.png,
  <name>_2_leave.png, <name>_3_confirm.png. Useful to calibrate the confirm position.
.PARAMETER DryRun
  Print what would be done (scaled points), send no input.

.EXAMPLE
  powershell -ExecutionPolicy Bypass -File tools\bo7_leave_match.ps1 -ScreenshotPath D:\zm_bo7_logs\leave.png -StepShots
.EXAMPLE
  powershell -ExecutionPolicy Bypass -File tools\bo7_leave_match.ps1 -F7Open -ConfirmX 640 -ConfirmY 470 -ConfirmEnter
#>
[CmdletBinding()]
param(
    [switch]$F7Open,
    [double]$LeaveX = 1030,
    [double]$LeaveY = 447,
    [double]$ConfirmX = 700,
    [double]$ConfirmY = 455,
    [switch]$ConfirmEnter,
    [string]$ScreenshotPath = '',
    [switch]$StepShots,
    [int]$ShotDelayMs = 4000,
    [int]$StepDelayMs = 1200,
    [double]$ShotWidth = 1400,
    [string[]]$ProcessNames = @('cod25-cod', 'cod'),
    [switch]$DryRun
)

$ErrorActionPreference = 'Stop'

Add-Type -AssemblyName System.Windows.Forms
Add-Type -AssemblyName System.Drawing
if (-not ('BwLeaveInput' -as [type])) {
    Add-Type @'
using System;
using System.Runtime.InteropServices;
public static class BwLeaveInput {
    [DllImport("user32.dll")] public static extern bool SetProcessDPIAware();
    [DllImport("user32.dll")] public static extern void mouse_event(uint flags, int dx, int dy, uint data, UIntPtr extra);
    [DllImport("user32.dll")] public static extern void keybd_event(byte vk, byte scan, uint flags, UIntPtr extra);
    [DllImport("user32.dll")] public static extern bool SetForegroundWindow(IntPtr h);
    [DllImport("user32.dll")] public static extern bool ShowWindow(IntPtr h, int cmd);
    [DllImport("user32.dll")] public static extern bool IsIconic(IntPtr h);
    [DllImport("user32.dll")] public static extern int GetSystemMetrics(int i);
}
'@
}
[void][BwLeaveInput]::SetProcessDPIAware()   # real pixels, not DPI-scaled ones

# primary screen size in physical pixels
$ScreenW = [BwLeaveInput]::GetSystemMetrics(0)
$ScreenH = [BwLeaveInput]::GetSystemMetrics(1)
$Scale = $ScreenW / $ShotWidth            # 1400-wide screenshot -> real pixels (same factor for y at 16:9)

function Write-Step([string]$msg) { Write-Host ("[leave_match {0}] {1}" -f (Get-Date -Format 'HH:mm:ss'), $msg) }

function Convert-Point([double]$x, [double]$y) {
    $px = [Math]::Round($x * $Scale)
    $py = [Math]::Round($y * $Scale)
    # absolute mouse_event range is 0..65535 across the primary screen
    $ax = [int][Math]::Round($px * 65535.0 / [Math]::Max(1, $ScreenW - 1))
    $ay = [int][Math]::Round($py * 65535.0 / [Math]::Max(1, $ScreenH - 1))
    return [pscustomobject]@{ Px = $px; Py = $py; Ax = $ax; Ay = $ay }
}

function Send-Click([double]$x, [double]$y, [string]$what) {
    $p = Convert-Point $x $y
    Write-Step ("click {0}: shot ({1},{2}) -> screen ({3},{4})" -f $what, $x, $y, $p.Px, $p.Py)
    if ($DryRun) { return }
    # 0x8001 = ABSOLUTE|MOVE; 0x8002 = ABSOLUTE|LEFTDOWN; 0x8004 = ABSOLUTE|LEFTUP
    [BwLeaveInput]::mouse_event(0x8001, $p.Ax, $p.Ay, 0, [UIntPtr]::Zero)
    Start-Sleep -Milliseconds 150
    [BwLeaveInput]::mouse_event(0x8001, $p.Ax, $p.Ay, 0, [UIntPtr]::Zero)   # second move: menus highlight on hover
    Start-Sleep -Milliseconds 120
    [BwLeaveInput]::mouse_event(0x8002, $p.Ax, $p.Ay, 0, [UIntPtr]::Zero)
    Start-Sleep -Milliseconds 70
    [BwLeaveInput]::mouse_event(0x8004, $p.Ax, $p.Ay, 0, [UIntPtr]::Zero)
}

function Send-ScanKey([byte]$scan, [string]$what) {
    Write-Step "key $what (scan 0x$('{0:X2}' -f $scan))"
    if ($DryRun) { return }
    # 0x0008 = KEYEVENTF_SCANCODE; 0x000A = SCANCODE|KEYUP
    [BwLeaveInput]::keybd_event(0, $scan, 0x0008, [UIntPtr]::Zero)
    Start-Sleep -Milliseconds 80
    [BwLeaveInput]::keybd_event(0, $scan, 0x000A, [UIntPtr]::Zero)
}

function Save-Shot([string]$path) {
    if (-not $path) { return }
    if ($DryRun) { Write-Step "screenshot (dry run, not saved): $path"; return }
    $dir = Split-Path -Parent $path
    if ($dir -and -not (Test-Path $dir)) { New-Item -ItemType Directory -Force $dir | Out-Null }
    $bmp = New-Object System.Drawing.Bitmap $ScreenW, $ScreenH
    $g = [System.Drawing.Graphics]::FromImage($bmp)
    try {
        $g.CopyFromScreen(0, 0, 0, 0, $bmp.Size)
        $bmp.Save($path, [System.Drawing.Imaging.ImageFormat]::Png)
        Write-Step "screenshot saved: $path"
    } finally { $g.Dispose(); $bmp.Dispose() }
}

function Get-StepShotPath([string]$suffix) {
    if (-not $StepShots) { return '' }
    if ($ScreenshotPath) {
        $dir = Split-Path -Parent $ScreenshotPath
        if (-not $dir) { $dir = '.' }
        $base = [IO.Path]::GetFileNameWithoutExtension($ScreenshotPath)
    } else {
        $dir = $env:TEMP
        $base = 'bo7_leave_match'
    }
    return (Join-Path $dir ("{0}_{1}.png" -f $base, $suffix))
}

# ---- 1. focus BO7 ----
$proc = $null
foreach ($n in $ProcessNames) {
    $proc = Get-Process -Name $n -ErrorAction SilentlyContinue | Where-Object { $_.MainWindowHandle -ne [IntPtr]::Zero } | Select-Object -First 1
    if ($proc) { break }
}
if (-not $proc) {
    Write-Step ("BO7 window not found (looked for: {0}). Nothing sent." -f ($ProcessNames -join ', '))
    exit 2
}
Write-Step ("BO7 = {0} (pid {1}); screen {2}x{3}, scale {4:N4}" -f $proc.ProcessName, $proc.Id, $ScreenW, $ScreenH, $Scale)
if (-not $DryRun) {
    $h = $proc.MainWindowHandle
    if ([BwLeaveInput]::IsIconic($h)) { [void][BwLeaveInput]::ShowWindow($h, 9) }   # SW_RESTORE
    [void][BwLeaveInput]::SetForegroundWindow($h)
    Start-Sleep -Milliseconds 700
}

# ---- 2. close the Blackwing F7 menu if open ----
if ($F7Open) {
    Send-ScanKey 0x01 'Esc (close F7 menu)'
    Start-Sleep -Milliseconds $StepDelayMs
}

# ---- 3. open PAUSE ----
Send-ScanKey 0x01 'Esc (open pause menu)'
Start-Sleep -Milliseconds $StepDelayMs
Save-Shot (Get-StepShotPath '1_pause')

# ---- 4. LEAVE MATCH ----
Send-Click $LeaveX $LeaveY 'LEAVE MATCH'
Start-Sleep -Milliseconds $StepDelayMs
Save-Shot (Get-StepShotPath '2_leave')

# ---- 5. confirm ----
Send-Click $ConfirmX $ConfirmY 'confirm (Yes)'
if ($ConfirmEnter) {
    Start-Sleep -Milliseconds 400
    Send-ScanKey 0x1C 'Enter (confirm)'
}
Start-Sleep -Milliseconds $StepDelayMs
Save-Shot (Get-StepShotPath '3_confirm')

# ---- 6. final screenshot ----
if ($ScreenshotPath) {
    Write-Step "waiting $ShotDelayMs ms before the final screenshot"
    if (-not $DryRun) { Start-Sleep -Milliseconds $ShotDelayMs }
    Save-Shot $ScreenshotPath
}
Write-Step 'done (check the screenshot: the Zombies lobby should be showing)'
exit 0
