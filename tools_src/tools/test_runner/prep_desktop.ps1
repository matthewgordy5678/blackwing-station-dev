param([string]$Launcher = "C:\BO7 Kronos\KronosLauncher.exe", [switch]$CheckOnly)
# bo7_test_runner helper (12-01): get the desktop ready for the click script (data\autotest\pack_match.json, run by
# auto_tester_core; this is the tester's only window-minimizing code).
#   1. a Windows Security / firewall / UAC prompt open -> exit 3 (never touched: the owner answers those)
#   2. primary screen (BO7's screen when it starts) must be landscape -> exit 2 if portrait
#   3. Kronos launcher window (title 'Kronos') open; started from $Launcher if not -> exit 4 if it never shows
#   4. every other visible top-level window minimized (not BO7, not the launcher, not prompts)
# -CheckOnly: report only (steps 1-3 checked, nothing started or minimized).
# Output: KEY=value lines (the Python runner reads them).
$ErrorActionPreference = "Continue"
Add-Type -AssemblyName System.Windows.Forms
if (-not ([System.Management.Automation.PSTypeName]'BwtrU32').Type) {
Add-Type -TypeDefinition @'
using System;
using System.Text;
using System.Collections.Generic;
using System.Runtime.InteropServices;
public class BwtrU32 {
    [DllImport("user32.dll")] public static extern bool ShowWindow(IntPtr h, int c);
    [DllImport("user32.dll")] public static extern bool IsWindowVisible(IntPtr h);
    [DllImport("user32.dll")] public static extern bool IsIconic(IntPtr h);
    [DllImport("user32.dll")] public static extern int GetWindowLong(IntPtr h, int i);
    [DllImport("user32.dll")] public static extern IntPtr GetWindow(IntPtr h, uint c);
    [DllImport("user32.dll")] public static extern uint GetWindowThreadProcessId(IntPtr h, out uint pid);
    [DllImport("user32.dll", CharSet = CharSet.Unicode)] public static extern int GetWindowText(IntPtr h, StringBuilder s, int n);
    [DllImport("user32.dll", CharSet = CharSet.Unicode)] public static extern int GetClassName(IntPtr h, StringBuilder s, int n);
    public delegate bool EnumProc(IntPtr h, IntPtr l);
    [DllImport("user32.dll")] public static extern bool EnumWindows(EnumProc cb, IntPtr l);
    // visible, un-owned top-level windows with a title: "hwnd|pid|class|title"
    public static string[] Windows() {
        List<string> o = new List<string>();
        EnumWindows(delegate (IntPtr h, IntPtr l) {
            if (!IsWindowVisible(h)) return true;
            if (GetWindow(h, 4) != IntPtr.Zero) return true;            // GW_OWNER: dialogs follow their owner
            StringBuilder sb = new StringBuilder(512); GetWindowText(h, sb, 512);
            if (sb.Length == 0) return true;
            StringBuilder cb = new StringBuilder(256); GetClassName(h, cb, 256);
            uint p; GetWindowThreadProcessId(h, out p);
            o.Add(h.ToInt64() + "|" + p + "|" + cb.ToString() + "|" + sb.ToString());
            return true;
        }, IntPtr.Zero);
        return o.ToArray();
    }
}
'@
}
# prompt list: data\autotest\safety.json (the same file auto_tester_core.Safety reads; one copy). Missing = stop.
$SafetyFile = Join-Path $PSScriptRoot "..\..\data\autotest\safety.json"
try { $sf = Get-Content -Raw -Encoding UTF8 $SafetyFile -ErrorAction Stop | ConvertFrom-Json } catch { "BLOCKED=safety list unreadable ($SafetyFile): not checking = not running"; exit 3 }
$BlockProcs = @($sf.block_processes)
$BlockRunning = @($sf.block_running)
$BlockTitle = [string]$sf.block_title_regex
if (-not $BlockProcs -or -not $BlockTitle) { "BLOCKED=safety list empty ($SafetyFile)"; exit 3 }
$KeepProcs = @("cod25-cod", "KronosLauncher", "codCrashHandler", "explorer_shell_dummy") + $BlockProcs
$KeepClass = @("Shell_TrayWnd", "Shell_SecondaryTrayWnd", "Progman", "WorkerW")

function Get-Wins {
    foreach ($w in [BwtrU32]::Windows()) {
        $a = $w.Split("|", 4)
        $pn = ""; try { $pn = (Get-Process -Id ([int]$a[1]) -ErrorAction Stop).ProcessName } catch {}
        [pscustomobject]@{ h = [IntPtr][int64]$a[0]; pid = [int]$a[1]; proc = $pn; cls = $a[2]; title = $a[3] }
    }
}

# 1. prompts
$wins = @(Get-Wins)
$block = $wins | Where-Object { $BlockProcs -contains $_.proc -or $_.title -match $BlockTitle } | Select-Object -First 1
if (-not $block) { foreach ($pn in $BlockRunning) { if (Get-Process -Name $pn -ErrorAction SilentlyContinue) { $block = [pscustomobject]@{ proc = $pn; title = "(running)" } } } }
if ($block) { "BLOCKED=$($block.proc) '$($block.title)'"; exit 3 }

# 2. landscape
$scr = [System.Windows.Forms.Screen]::PrimaryScreen.Bounds
"SCREEN=$($scr.Width)x$($scr.Height)"
"SCREENS=" + (([System.Windows.Forms.Screen]::AllScreens | ForEach-Object { "$($_.Bounds.Width)x$($_.Bounds.Height)@$($_.Bounds.X),$($_.Bounds.Y)" }) -join ";")
if ($scr.Height -gt $scr.Width) { "PORTRAIT=1"; exit 2 }

# 3. launcher
$k = Get-Process | Where-Object { $_.MainWindowTitle -eq 'Kronos' } | Select-Object -First 1
if (-not $k) {
    if ($CheckOnly) { "LAUNCHER=closed (would start $Launcher)" }
    else {
        Start-Process -FilePath $Launcher -WorkingDirectory (Split-Path $Launcher)
        for ($t = 0; $t -lt 60 -and -not $k; $t += 2) { Start-Sleep 2; $k = Get-Process | Where-Object { $_.MainWindowTitle -eq 'Kronos' } | Select-Object -First 1 }
        if (-not $k) { "LAUNCHER=did not open"; exit 4 }
        "LAUNCHER=started pid $($k.Id)"
    }
} else { "LAUNCHER=open pid $($k.Id)" }

# 4. minimize the rest
$n = 0
foreach ($w in $wins) {
    if ($KeepProcs -contains $w.proc -or $KeepClass -contains $w.cls -or $w.title -eq 'Kronos') { continue }
    if ([BwtrU32]::IsIconic($w.h)) { continue }
    if (([BwtrU32]::GetWindowLong($w.h, -16) -band 0x00020000) -eq 0) { continue }   # WS_MINIMIZEBOX
    if ($CheckOnly) { "WOULD_MINIMIZE=$($w.proc) '$($w.title)'"; $n++; continue }
    [BwtrU32]::ShowWindow($w.h, 6) | Out-Null; $n++                                  # SW_MINIMIZE
    "MINIMIZED=$($w.proc) '$($w.title)'"
}
"MINIMIZED_COUNT=$n"
"READY=1"
exit 0
