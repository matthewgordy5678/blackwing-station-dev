<#
import_test_runner.ps1 - hands-free in-game self-test of BO7 import packs, one after another.

For every project:
  1. all import packs OFF (map_import.py switch ... off), then this one ON with --selftest
  2. restart BO7 through the Kronos launcher and start a solo Standard match on the host map
  3. wait for the self-test summary (poi_reg.log status line geo_<key>_st and kronos\geo_port_dbg\<key>.json,
     key <key>.selftest); detects a game crash / hang; timeout -TimeoutMin (default 15)
  4. copy the result json to D:\zm_bo7_logs\runner_<project>_<time>.json (+ the new poi_reg.log part as _poi.log)
     and append one row to D:\zm_bo7_logs\runner_summary.md
  5. close BO7, switch the pack OFF, next project. At the end every import pack is OFF again.

Project spec:  <project>            host from the project's bo7map
               <project>=<host>     host = astra | ashes | paradox | totenreich | kowakujo | rex | <row y>
  e.g.  -Projects imp_naboo_temple, imp_tantive_lf=paradox, imp_mustafar_lf

Totenreich has a sub-menu after the map row: pass -TotenreichSubClick "x,y" (1920x1080 screen) or it is skipped.

SAFETY: every click first checks that no Windows Security / firewall / UAC window is open and that the window under
the click spot belongs to the expected process (Kronos launcher or cod25-cod). Otherwise it does NOT click, waits,
and finally stops the run. The only other window it ever touches is Steam's "custom arguments" box (Continue).
#>
param(
    [Parameter(Mandatory = $true)][string[]]$Projects,
    [int]$TimeoutMin = 15,
    [string]$TotenreichSubClick = "",
    [switch]$GracefulLeave,
    [int]$PromptWaitMin = 10
)

$ErrorActionPreference = "Stop"
$Proto   = "C:\BO7 Kronos\blackwing_bo7_prototype"
$Kronos  = "C:\BO7 Kronos\cod25\kronos"
$PoiLog  = "C:\BO7 Kronos\cod25\poi_reg.log"
$OutDir  = "D:\zm_bo7_logs"
$Summary = Join-Path $OutDir "runner_summary.md"
$GameProc = "cod25-cod"
$RunStamp = Get-Date -Format "yyyyMMdd_HHmmss"
New-Item -ItemType Directory -Force -Path $OutDir | Out-Null
$RunLog = Join-Path $OutDir "runner_run_$RunStamp.log"

# map rows in Select Match (y at 1920x1080)
$HostRows = @{ astra = 229; ashes = 300; paradox = 373; totenreich = 444; kowakujo = 517; rex = 590 }
$Bo7MapHost = @{ zm_sat_ruby = "astra"; zm_sat_firefly = "ashes"; zm_sat_mantis = "paradox";
                 zm_sat_locust = "totenreich"; zm_sat_hornet = "kowakujo" }

if (-not ([System.Management.Automation.PSTypeName]'ItrU32').Type) {
Add-Type -TypeDefinition @'
using System;
using System.Text;
using System.Collections.Generic;
using System.Runtime.InteropServices;
public struct ItrRect { public int L, T, R, B; }
public struct ItrPt { public int X, Y; }
public class ItrU32 {
    [DllImport("user32.dll")] public static extern bool GetWindowRect(IntPtr h, out ItrRect r);
    [DllImport("user32.dll")] public static extern bool ShowWindow(IntPtr h, int c);
    [DllImport("user32.dll")] public static extern bool SetForegroundWindow(IntPtr h);
    [DllImport("user32.dll")] public static extern IntPtr GetForegroundWindow();
    [DllImport("user32.dll")] public static extern void keybd_event(byte vk, byte scan, uint flags, UIntPtr extra);
    [DllImport("user32.dll")] public static extern bool SetCursorPos(int x, int y);
    [DllImport("user32.dll")] public static extern void mouse_event(uint f, uint x, uint y, uint d, UIntPtr e);
    [DllImport("user32.dll")] public static extern IntPtr WindowFromPoint(ItrPt p);
    [DllImport("user32.dll")] public static extern IntPtr GetAncestor(IntPtr h, uint flags);
    [DllImport("user32.dll")] public static extern uint GetWindowThreadProcessId(IntPtr h, out uint pid);
    [DllImport("user32.dll")] public static extern bool IsWindowVisible(IntPtr h);
    [DllImport("user32.dll", CharSet = CharSet.Unicode)] public static extern int GetWindowText(IntPtr h, StringBuilder s, int n);
    public delegate bool EnumProc(IntPtr h, IntPtr l);
    [DllImport("user32.dll")] public static extern bool EnumWindows(EnumProc cb, IntPtr l);
    public static uint PidOf(IntPtr h) { uint p; GetWindowThreadProcessId(h, out p); return p; }
    public static uint PidAt(int x, int y) {
        ItrPt pt; pt.X = x; pt.Y = y;
        IntPtr w = WindowFromPoint(pt);
        if (w == IntPtr.Zero) return 0;
        IntPtr r = GetAncestor(w, 2);
        if (r == IntPtr.Zero) r = w;
        return PidOf(r);
    }
    // visible top-level windows with a title: "pid|title"
    public static string[] Windows() {
        List<string> o = new List<string>();
        EnumWindows(delegate (IntPtr h, IntPtr l) {
            if (!IsWindowVisible(h)) return true;
            StringBuilder sb = new StringBuilder(512);
            GetWindowText(h, sb, 512);
            if (sb.Length > 0) o.Add(PidOf(h) + "|" + sb.ToString());
            return true;
        }, IntPtr.Zero);
        return o.ToArray();
    }
}
'@
}
Add-Type -AssemblyName UIAutomationClient
Add-Type -AssemblyName UIAutomationTypes

function Write-Log([string]$m) {
    $line = "[{0}] {1}" -f (Get-Date -Format "HH:mm:ss"), $m
    Write-Host $line
    Add-Content -Path $RunLog -Value $line -Encoding UTF8
}

# ------------------------------------------------------------------------------------------------ prompt guard
$BlockProcs = @("consent", "CredentialUIBroker", "SecHealthUI", "SecurityHealthHost", "FirewallControlPanel")
$BlockTitle = 'Windows Security|Windows Defender|Firewall|User Account Control|Windows-Sicherheit'

function Get-BlockingPrompt {
    foreach ($w in [ItrU32]::Windows()) {
        $i = $w.IndexOf("|"); $wpid = [int]$w.Substring(0, $i); $title = $w.Substring($i + 1)
        $pn = ""
        try { $pn = (Get-Process -Id $wpid -ErrorAction Stop).ProcessName } catch {}
        if ($BlockProcs -contains $pn -or $title -match $BlockTitle) { return "$pn '$title'" }
    }
    foreach ($pn in @("consent", "CredentialUIBroker")) {
        if (Get-Process -Name $pn -ErrorAction SilentlyContinue) { return "$pn running" }
    }
    return $null
}

# waits (never touches it) until no security / firewall / UAC prompt is open; $false after -PromptWaitMin
function Wait-NoPrompt {
    $t0 = Get-Date; $said = $false
    while ($true) {
        $b = Get-BlockingPrompt
        if (-not $b) { return $true }
        if (-not $said) { Write-Log "PROMPT OPEN: $b - not touching it, waiting for the owner"; $said = $true }
        if (((Get-Date) - $t0).TotalMinutes -ge $PromptWaitMin) { return $false }
        Start-Sleep 5
    }
}

# ------------------------------------------------------------------------------------------------ Steam custom-arguments box
function Get-ElemText($root) {
    $all = $root.FindAll([System.Windows.Automation.TreeScope]::Descendants, [System.Windows.Automation.Condition]::TrueCondition)
    $s = New-Object System.Text.StringBuilder
    foreach ($e in $all) { [void]$s.Append($e.Current.Name + " ") }
    return $s.ToString()
}

# clicks Continue ONLY in a Steam window whose text mentions launch arguments
function Invoke-SteamContinue {
    $pids = @(Get-Process -Name steam, steamwebhelper -ErrorAction SilentlyContinue | ForEach-Object { $_.Id })
    if ($pids.Count -eq 0) { return $false }
    if (Get-BlockingPrompt) { return $false }
    $AE = [System.Windows.Automation.AutomationElement]
    foreach ($w in [ItrU32]::Windows()) {
        $i = $w.IndexOf("|"); $wpid = [int]$w.Substring(0, $i)
        if ($pids -notcontains $wpid) { continue }
        try {
            $cond = New-Object System.Windows.Automation.PropertyCondition($AE::ProcessIdProperty, $wpid)
            $tops = $AE::RootElement.FindAll([System.Windows.Automation.TreeScope]::Children, $cond)
            foreach ($top in $tops) {
                $txt = Get-ElemText $top
                if ($txt -notmatch 'argument') { continue }
                $bc = New-Object System.Windows.Automation.AndCondition(
                    (New-Object System.Windows.Automation.PropertyCondition($AE::ControlTypeProperty, [System.Windows.Automation.ControlType]::Button)),
                    (New-Object System.Windows.Automation.PropertyCondition($AE::NameProperty, "Continue")))
                $btn = $top.FindFirst([System.Windows.Automation.TreeScope]::Descendants, $bc)
                if (-not $btn) { continue }
                $ip = $null
                if ($btn.TryGetCurrentPattern([System.Windows.Automation.InvokePattern]::Pattern, [ref]$ip)) {
                    $ip.Invoke(); Write-Log "Steam custom-arguments box: Continue invoked"; return $true
                }
                $r = $btn.Current.BoundingRectangle
                $x = [int]($r.X + $r.Width / 2); $y = [int]($r.Y + $r.Height / 2)
                if ($pids -contains [int][ItrU32]::PidAt($x, $y)) {
                    Click-Raw $x $y; Write-Log "Steam custom-arguments box: Continue clicked at $x,$y"; return $true
                }
            }
        } catch { }
    }
    return $false
}

# ------------------------------------------------------------------------------------------------ clicking
function Click-Raw([int]$x, [int]$y) {
    [ItrU32]::SetCursorPos($x, $y) | Out-Null; Start-Sleep -Milliseconds 500
    [ItrU32]::mouse_event(2, 0, 0, 0, [UIntPtr]::Zero); Start-Sleep -Milliseconds 150
    [ItrU32]::mouse_event(4, 0, 0, 0, [UIntPtr]::Zero)
}

function Focus-Window([IntPtr]$h) {
    [ItrU32]::ShowWindow($h, 9) | Out-Null
    [ItrU32]::keybd_event(0x12, 0, 0, [UIntPtr]::Zero); [ItrU32]::keybd_event(0x12, 0, 2, [UIntPtr]::Zero)
    [ItrU32]::SetForegroundWindow($h) | Out-Null
}

# clicks only when no prompt is open and the window under (x,y) belongs to process $procId
function Click-Safe([int]$x, [int]$y, [int]$procId, [IntPtr]$hwnd, [string]$what) {
    for ($try = 0; $try -lt 6; $try++) {
        if (-not (Wait-NoPrompt)) { throw "BLOCKED: security/firewall/UAC prompt still open after $PromptWaitMin min" }
        if (-not (Get-Process -Id $procId -ErrorAction SilentlyContinue)) { throw "CRASH: process $procId gone before click '$what'" }
        Focus-Window $hwnd; Start-Sleep -Milliseconds 700
        $fg = [ItrU32]::PidOf([ItrU32]::GetForegroundWindow())
        $at = [ItrU32]::PidAt($x, $y)
        if ($fg -eq $procId -and $at -eq $procId -and -not (Get-BlockingPrompt)) { Click-Raw $x $y; return }
        Write-Log "click '$what' held: foreground pid $fg, pid under $x,$y = $at, want $procId (try $($try + 1))"
        Invoke-SteamContinue | Out-Null
        Start-Sleep 5
    }
    throw "MENU: could not click '$what' safely (another window in the way)"
}

function Send-Esc {
    # scan code 0x01, KEYEVENTF_SCANCODE (8), key up adds 2
    [ItrU32]::keybd_event(0x1B, 0x01, 8, [UIntPtr]::Zero); Start-Sleep -Milliseconds 120
    [ItrU32]::keybd_event(0x1B, 0x01, 10, [UIntPtr]::Zero)
}

# ------------------------------------------------------------------------------------------------ poi_reg.log tail
$script:LogPos = 0; $script:LogHead = ""; $script:LogNew = ""
function Read-Head {
    if (-not (Test-Path $PoiLog)) { return "" }
    try {
        $fs = [System.IO.File]::Open($PoiLog, 'Open', 'Read', 'ReadWrite,Delete')
        try { $b = New-Object byte[] 256; $n = $fs.Read($b, 0, 256); return [System.Text.Encoding]::UTF8.GetString($b, 0, $n) }
        finally { $fs.Close() }
    } catch { return $script:LogHead }
}
function Reset-LogTail {
    $script:LogNew = ""
    if (Test-Path $PoiLog) { $script:LogPos = (Get-Item $PoiLog).Length } else { $script:LogPos = 0 }
    $script:LogHead = Read-Head
}
# appends new log text since the last call to $script:LogNew (handles the file being rewritten on launch)
function Update-LogTail {
    if (-not (Test-Path $PoiLog)) { return }
    $head = Read-Head
    try {
        $fs = [System.IO.File]::Open($PoiLog, 'Open', 'Read', 'ReadWrite,Delete')
        try {
            $len = $fs.Length
            if ($len -lt $script:LogPos -or ($head.Length -gt 0 -and $script:LogHead.Length -gt 0 -and
                    $head.Substring(0, [Math]::Min(64, $head.Length)) -ne $script:LogHead.Substring(0, [Math]::Min(64, $script:LogHead.Length)))) {
                $script:LogPos = 0; $script:LogHead = $head
            }
            if ($script:LogHead.Length -eq 0) { $script:LogHead = $head }
            if ($len -gt $script:LogPos) {
                $fs.Seek($script:LogPos, 'Begin') | Out-Null
                $b = New-Object byte[] ($len - $script:LogPos)
                $n = $fs.Read($b, 0, $b.Length)
                $script:LogNew += [System.Text.Encoding]::UTF8.GetString($b, 0, $n)
                $script:LogPos += $n
            }
        } finally { $fs.Close() }
    } catch { }
}

# ------------------------------------------------------------------------------------------------ packs
function Invoke-MapImport([string[]]$a) {
    $ErrorActionPreference = "Continue"     # py writes to stderr; 5.1 would turn that into a terminating error
    Push-Location $Proto
    try {
        $out = & py -3 -I tools\map_import.py @a 2>&1 | Out-String
        $code = $LASTEXITCODE
    } finally { Pop-Location }
    return @{ out = $out.Trim(); code = $code }
}

function Get-ImportProjects {
    Get-ChildItem (Join-Path $Proto "data\maps\imp_*.json") | Where-Object { $_.BaseName -notmatch '_(plan|markers)$' }
}

function Switch-AllOff {
    foreach ($f in Get-ImportProjects) {
        $r = Invoke-MapImport @("switch", "data\maps\$($f.Name)", "off")
        if ($r.code -ne 0) { Write-Log "switch off $($f.BaseName) exit $($r.code): $($r.out)" }
    }
    $left = @(Get-ChildItem (Join-Path $Kronos "mods") -Directory -Filter "blackwing_import_*" -ErrorAction SilentlyContinue)
    if ($left.Count -gt 0) { throw "SWITCH: import packs still in mods: $(($left | ForEach-Object Name) -join ', ')" }
}

# ------------------------------------------------------------------------------------------------ game
function Stop-Game {
    $p = Get-Process -Name $GameProc -ErrorAction SilentlyContinue
    if ($p) { $p | Stop-Process -Force -ErrorAction SilentlyContinue; Start-Sleep 8 }
}

function Start-SoloMatch([int]$row, [string]$hostName) {
    Stop-Game
    Reset-LogTail
    $k = Get-Process | Where-Object { $_.MainWindowTitle -eq 'Kronos' } | Select-Object -First 1
    if (-not $k) { throw "LAUNCH: no Kronos launcher window (title 'Kronos') open" }
    $h = $k.MainWindowHandle
    if (-not (Wait-NoPrompt)) { throw "BLOCKED: prompt open before launch" }
    Focus-Window $h; Start-Sleep 2
    $r = New-Object ItrRect; [ItrU32]::GetWindowRect($h, [ref]$r) | Out-Null
    Click-Safe ($r.L + 357) ($r.T + 643) $k.Id $h "Kronos Play"
    Write-Log "Kronos Play clicked, waiting for the lobby"
    $t = 0; $lobby = $false
    while ($t -lt 300) {
        Start-Sleep 5; $t += 5
        Invoke-SteamContinue | Out-Null
        Update-LogTail
        $g = Get-Process -Name $GameProc -ErrorAction SilentlyContinue
        if ($g -and $script:LogNew.Contains("lobby:")) { $lobby = $true; break }
    }
    if (-not $lobby) { throw "LAUNCH: no 'lobby:' in poi_reg.log after $t s (game running: $([bool](Get-Process -Name $GameProc -ErrorAction SilentlyContinue)))" }
    Start-Sleep 25
    $g = Get-Process -Name $GameProc -ErrorAction SilentlyContinue | Select-Object -First 1
    if (-not $g) { throw "CRASH: game closed in the lobby" }
    Write-Log "home screen after $t s, pid $($g.Id); menus to $hostName (row $row)"
    $gid = $g.Id; $gh = $g.MainWindowHandle
    Click-Safe 511 728 $gid $gh "PLAY";          Start-Sleep 22
    Click-Safe 960 974 $gid $gh "ZOMBIES";       Start-Sleep 20
    Click-Safe 256 916 $gid $gh "Select Match";  Start-Sleep 8
    Click-Safe 141 226 $gid $gh "Standard";      Start-Sleep 6
    Click-Safe 168 301 $gid $gh "Play Solo";     Start-Sleep 7
    Click-Safe 300 $row $gid $gh "map row";      Start-Sleep 2
    Click-Safe 300 $row $gid $gh "map row (2)";  Start-Sleep 8
    if ($hostName -eq "totenreich") {
        $xy = $TotenreichSubClick.Split(",")
        Click-Safe ([int]$xy[0]) ([int]$xy[1]) $gid $gh "Totenreich sub-menu"; Start-Sleep 8
    }
    Click-Safe 242 430 $gid $gh "Ready Up"
    Write-Log "Ready Up clicked"
    return $gid
}

function Leave-Match([int]$gid) {
    $g = Get-Process -Id $gid -ErrorAction SilentlyContinue
    if (-not $g) { return }
    try {
        if (-not (Wait-NoPrompt)) { return }
        Focus-Window $g.MainWindowHandle; Start-Sleep 1
        if ([ItrU32]::PidOf([ItrU32]::GetForegroundWindow()) -ne $gid) { return }
        Send-Esc; Start-Sleep 3
        Click-Safe 1412 613 $gid $g.MainWindowHandle "Leave Match"; Start-Sleep 3
        Click-Safe 628 620 $gid $g.MainWindowHandle "Yes"; Start-Sleep 10
    } catch { Write-Log "graceful leave skipped: $($_.Exception.Message)" }
}

function Read-SelftestJson([string]$path, [string]$key) {
    if (-not (Test-Path $path)) { return $null }
    try {
        $o = Get-Content -Path $path -Raw -Encoding UTF8 | ConvertFrom-Json
        $p = $o.values.PSObject.Properties["$key.selftest"]
        if ($p) { return [string]$p.Value }
    } catch { }
    return $null
}

$FinalRx = '^(walls \d+/\d+ blocked|FAIL)'

# waits for the summary -> @{ status; summary }
function Wait-Selftest([int]$gid, [string]$key, [string]$jsonPath, [datetime]$start, [string]$preValue) {
    $logRx = 'geo_' + [regex]::Escape($key) + '_st\b[^\r\n]*?selftest: ((walls \d+/\d+ blocked|FAIL)[^\r\n]*)'
    $sawRunning = $false; $notResp = 0; $lastShown = ""
    $deadline = $start.AddMinutes($TimeoutMin)
    while ((Get-Date) -lt $deadline) {
        Start-Sleep 10
        Update-LogTail
        $m = [regex]::Matches($script:LogNew, $logRx)
        if ($m.Count -gt 0) {
            $s = $m[$m.Count - 1].Groups[1].Value.Trim()
            for ($i = 0; $i -lt 6; $i++) {      # give the store file a moment to catch up
                $v = Read-SelftestJson $jsonPath $key
                if ($v -and $v -match $FinalRx -and (Get-Item $jsonPath).LastWriteTime -gt $start) { break }
                Start-Sleep 5
            }
            return @{ status = "DONE"; summary = $s }
        }
        if ((Test-Path $jsonPath) -and (Get-Item $jsonPath).LastWriteTime -gt $start) {
            $v = Read-SelftestJson $jsonPath $key
            if ($v) {
                if ($v -match $FinalRx) {
                    if ($sawRunning -or $v -ne $preValue) { return @{ status = "DONE"; summary = $v } }
                } else {
                    $sawRunning = $true
                    if ($v -ne $lastShown) { Write-Log "selftest: $v"; $lastShown = $v }
                }
            }
        }
        $g = Get-Process -Id $gid -ErrorAction SilentlyContinue
        if (-not $g) { return @{ status = "CRASH"; summary = "game process ended during the match" } }
        $wer = Get-Process -Name WerFault -ErrorAction SilentlyContinue | Where-Object { $_.MainWindowTitle -match 'cod|Call of Duty' }
        if ($wer) { return @{ status = "CRASH"; summary = "Windows error report window: $($wer[0].MainWindowTitle)" } }
        if (-not $g.Responding) { $notResp += 10 } else { $notResp = 0 }
        if ($notResp -ge 180) { return @{ status = "HANG"; summary = "game not responding for $notResp s" } }
    }
    $v = Read-SelftestJson $jsonPath $key
    return @{ status = "TIMEOUT"; summary = "no summary after $TimeoutMin min (last store value: $v)" }
}

function Add-SummaryRow($proj, $hostName, $status, $summary, $secs, $jsonOut) {
    if (-not (Test-Path $Summary)) {
        Add-Content -Path $Summary -Encoding UTF8 -Value "| time | project | host | status | selftest summary | seconds | result json |"
        Add-Content -Path $Summary -Encoding UTF8 -Value "|---|---|---|---|---|---|---|"
    }
    $s = ($summary -replace '\|', '/' -replace '[\r\n]+', ' ')
    Add-Content -Path $Summary -Encoding UTF8 -Value ("| {0} | {1} | {2} | {3} | {4} | {5} | {6} |" -f (Get-Date -Format "yyyy-MM-dd HH:mm"), $proj, $hostName, $status, $s, $secs, $jsonOut)
}

# ------------------------------------------------------------------------------------------------ plan
$plan = @()
foreach ($spec in $Projects) {
    $name = $spec; $hostSpec = ""
    if ($spec.Contains("=")) { $name = $spec.Split("=")[0].Trim(); $hostSpec = $spec.Split("=")[1].Trim().ToLower() }
    $name = [System.IO.Path]::GetFileNameWithoutExtension($name)
    $pj = Join-Path $Proto "data\maps\$name.json"
    if (-not (Test-Path $pj)) { Write-Log "SKIP $name : no $pj"; continue }
    $pd = Get-Content $pj -Raw -Encoding UTF8 | ConvertFrom-Json
    $key = [string]$pd.map
    if (-not $key.StartsWith("imp_")) { Write-Log "SKIP $name : map key '$key' is not an import pack"; continue }
    if (-not $hostSpec) { $hostSpec = $Bo7MapHost[[string]$pd.bo7map] }
    if (-not $hostSpec) { Write-Log "SKIP $name : no host row known for $($pd.bo7map); give $name=<host>"; continue }
    $row = 0
    if ($hostSpec -match '^\d+$') { $row = [int]$hostSpec } elseif ($HostRows.ContainsKey($hostSpec)) { $row = $HostRows[$hostSpec] }
    if ($row -eq 0) { Write-Log "SKIP $name : unknown host '$hostSpec'"; continue }
    if ($row -eq 444) { $hostSpec = "totenreich" }
    if ($hostSpec -eq "totenreich" -and $TotenreichSubClick -notmatch '^\d+,\d+$') {
        Write-Log "SKIP $name : Totenreich needs -TotenreichSubClick 'x,y'"; Add-SummaryRow $name $hostSpec "SKIPPED" "Totenreich sub-menu click not given" 0 ""; continue
    }
    $plan += , @{ name = $name; key = $key; host = $hostSpec; row = $row }
}
if ($plan.Count -eq 0) { Write-Log "nothing to run"; exit 1 }
Write-Log ("run {0}: {1}" -f $RunStamp, (($plan | ForEach-Object { "$($_.name)@$($_.host)" }) -join ", "))

# ------------------------------------------------------------------------------------------------ run
$stopAll = $false
foreach ($p in $plan) {
    if ($stopAll) { break }
    $t0 = Get-Date; $stamp = Get-Date -Format "yyyyMMdd_HHmmss"
    $jsonPath = Join-Path $Kronos "geo_port_dbg\$($p.key).json"
    $jsonOut = Join-Path $OutDir "runner_$($p.name)_$stamp.json"
    $status = ""; $summary = ""; $gid = 0
    Write-Log "===== $($p.name) (key $($p.key)) on $($p.host)"
    try {
        Stop-Game
        Switch-AllOff
        $r = Invoke-MapImport @("switch", "data\maps\$($p.name).json", "on", "--selftest")
        Write-Log "switch on: $($r.out -replace '[\r\n]+', ' / ')"
        if ($r.code -ne 0 -or $r.out -notmatch 'test: ON') { throw "SWITCH: switch on failed (exit $($r.code))" }
        $pre = Read-SelftestJson $jsonPath $p.key
        $gid = Start-SoloMatch $p.row $p.host
        $res = Wait-Selftest $gid $p.key $jsonPath (Get-Date) $pre
        $status = $res.status; $summary = $res.summary
    } catch {
        $msg = $_.Exception.Message
        $i = $msg.IndexOf(":")
        if ($i -gt 0 -and $msg.Substring(0, $i) -match '^[A-Z]+$') { $status = $msg.Substring(0, $i); $summary = $msg.Substring($i + 1).Trim() }
        else { $status = "ERROR"; $summary = $msg }
        if ($status -eq "BLOCKED") { $stopAll = $true }
    }
    Write-Log "$($p.name): $status - $summary"
    # results
    $saved = ""
    if (Test-Path $jsonPath) {
        if ((Get-Item $jsonPath).LastWriteTime -gt $t0) { Copy-Item $jsonPath $jsonOut -Force; $saved = $jsonOut }
        else { Write-Log "store json not written this run (left the old one alone)" }
    }
    Update-LogTail
    if ($script:LogNew) { Set-Content -Path ($jsonOut -replace '\.json$', '_poi.log') -Value $script:LogNew -Encoding UTF8 }
    Add-SummaryRow $p.name $p.host $status $summary ([int]((Get-Date) - $t0).TotalSeconds) $saved
    # close the game and park the pack
    if ($GracefulLeave -and $gid) { Leave-Match $gid }
    Stop-Game
    $r = Invoke-MapImport @("switch", "data\maps\$($p.name).json", "off")
    Write-Log "switch off: $($r.out -replace '[\r\n]+', ' / ')"
}
try { Switch-AllOff } catch { Write-Log $_.Exception.Message }
if ($stopAll) { Write-Log "run STOPPED: a security/firewall/UAC prompt is open - owner must answer it" }
Write-Log "run $RunStamp finished; summary in $Summary"
