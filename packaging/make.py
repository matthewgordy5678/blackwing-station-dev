r"""make.py (antigravity, 2026-12-25, adapted from staged/nacht_share_1225/make.py):
Toontown Central (zm_bw_ttcc_ttc) on its OWN map as one zip for friends: the map, Toontown bosses/perks/quest/gags,
box/guns/walk, INSTALL, REMOVE, REPORT, read-me, feedback.

  py -3 -B make.py <build name, e.g. ttc1> [--out I:/Blackwing_Work/toontown_share]
  py -3 -B make.py --check <package folder>

Reads cod25/kronos, never writes there. Stops while BO7 or the launcher is open.
FRIENDS ONLY: uses BO7's empty studio level + Toontown Corporate Clash / BO3 assets. Never on a public page.
Stock Mod Zones (>= 4.51) is not ours: it is named and checked by INSTALL, not packed."""
import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import time
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
TOOLS = next((p for p in (os.path.normpath(os.path.join(HERE, *up)) for up in (('..', '..', 'tools'), ('..', 'tools_src', 'tools'))) if os.path.isdir(p)), os.path.join(HERE, '..', 'tools_src', 'tools'))
sys.path.insert(0, TOOLS)
os.environ.setdefault('BW_HOLDING', 'I:/Blackwing_Work/toontown_share/holding')
import own_map_pack as O  # noqa: E402
import own_map_rows as R  # noqa: E402

GAME = 'C:/BO7 Kronos'
KRONOS = GAME + '/cod25/kronos'
LEVEL = 'bw_own_level_ttcc_ttc'
MODS = [
    LEVEL,
    'bw_own_ttcc_ttc_00',
    'bw_own_ttcc_ttc_out',
    'bw_net_ttcc_ttc',
    'bw_toontown',
    'bw_toontown_bosses_1',
    'bw_toontown_perks',
    'bw_toontown_quest',
    'bw_toontown_sabers',
    'bw_box_bo3',
    'bw_box_light',
    'bw_own_theater_guns_h',
    'bw_own_theater_guns234',
    'blackwing_own_maps',
    'blackwing_bo3guns',
    'bw_guns_hud',
    'bw_zombie_walk',
]
SOUNDS = ['bw_toontown', 'bw_toontown_music', 'bw_box', 'bw_guns', 'bw_saber']
STORE = ['blackwing_gun_moves']
SKIP = {'bw_models.json', 'custom_ff_maker.json', 'README.md'}
SMZ = '4.51'
LUA = 'blackwing_native_modes_post.lua'

# Installer patches (same verified pattern as staged/nacht_share_1225/make.py + bw_toontown* names)
NAMES = '|bw_net_[a-z0-9_]+|bw_box_[a-z0-9]+|bw_zombie_walk|bw_toontown[a-z0-9_]*'
CHANGES = [
    ("|bw_friend_heroes|bw_hero_gsc|stock_mod_zones|blackwing_menu)$'",
     "|bw_friend_heroes|bw_hero_gsc" + NAMES + "|stock_mod_zones|blackwing_menu)$'", 1),
    ("|bw_friend_heroes|bw_hero_gsc)$' -and (Test-Path $p))",
     "|bw_friend_heroes|bw_hero_gsc" + NAMES + ")$' -and (Test-Path $p))", 1),
    ("kmod_(bw_(own|walk|guns)_[a-z0-9_]+|",
     "kmod_(bw_(own|walk|guns|net|box)_[a-z0-9_]+|bw_zombie_walk|bw_toontown[a-z0-9_]*|", 1),
    ('function Get-AudioBefore {', '''function Clear-Level {
    foreach ($z in @($list.level_files)) {
        $f = Join-Path $game25 "$z.ff"
        if ($z -match '^((srv|techsets|ww|eng|jp)_)?zm_bw_[a-z0-9_]+$' -and (Test-Path -LiteralPath $f)) { Remove-Item -Force -LiteralPath $f -Confirm:$false }
    }
}
# small data folders in kronos\\ that our gun script reads. One of the same name steps aside, REMOVE brings it back.
$storeBefore = Join-Path $keep "store_before"
function Set-Store {
    foreach ($s in @($list.store)) {
        if ($s -notmatch '^blackwing_[a-z0-9_]+$') { continue }
        $p = Join-Path $k $s; $b = Join-Path $storeBefore $s
        if (Test-Path $p) { New-Item -ItemType Directory -Force $storeBefore | Out-Null; if (Test-Path $b) { Remove-Item -Recurse -Force -LiteralPath $p -Confirm:$false } else { Move-Item -LiteralPath $p $b } }
        New-Item -ItemType Directory -Force $storeBefore | Out-Null; New-Item -ItemType File -Force (Join-Path $storeBefore "$s.ours") | Out-Null
        Copy-Item -Recurse -LiteralPath (Join-Path $here "store\\$s") $p
    }
}
function Reset-Store($r) {
    if (-not $r.PSObject.Properties["store"]) { return }
    foreach ($s in @($r.store)) {
        if ($s -notmatch '^blackwing_[a-z0-9_]+$') { continue }
        $p = Join-Path $k $s; $b = Join-Path $storeBefore $s
        $mark = Join-Path $storeBefore "$s.ours"
        if ($r.PSObject.Properties["store_marks"] -and -not (Test-Path $mark) -and -not (Test-Path $b)) { continue }   # the install stopped before it touched this one: it is yours
        if (Test-Path $p) { Remove-Item -Recurse -Force -LiteralPath $p -Confirm:$false }   # the install note names it, so it is ours: out even when an older pack left no marker
        if (Test-Path $b) { Move-Item -LiteralPath $b $p }
        if (Test-Path $mark) { Remove-Item -Force -LiteralPath $mark -Confirm:$false }
    }
}
function Get-AudioBefore {''', 1),
    ('    Clear-Placed $r.folders\n', '    Clear-Placed $r.folders\n    Clear-Level\n    Reset-Store $r\n', 1),
    ('else { Clear-Placed $list.folders; Write-Host "Nothing of it is installed." }',
     'else { Clear-Placed $list.folders; Clear-Level; Write-Host "Nothing of it is installed." }', 1),
    ('Clear-Placed $list.folders\n$i = 0', 'Clear-Placed $list.folders\nClear-Level\nSet-Store\n$i = 0', 1),
    ('audio = @($list.audio); menu =', 'audio = @($list.audio); store = @($list.store); store_marks = $true; menu =', 1),
    # every check that can stop runs BEFORE the earlier copy is taken out, so "Nothing was changed" is true (review of PR 17)
    ('$null = Remove-Ours\n$dll = Join-Path', '''foreach ($n in @($list.folders) + @($list.audio) + @($list.store)) { if ($n -and $n -notmatch '^(bw|blackwing)_[A-Za-z0-9_]+$') { Stop-Here "The package lists a name that is not allowed: $n. Nothing was changed." } }
foreach ($f in $list.files) { if ($f.path -match '(^|[\\\\/])\\.\\.($|[\\\\/])|^[\\\\/]|:') { Stop-Here "The package lists a path that is not allowed: $($f.path). Nothing was changed." } }
$mineNow = @(); if (Test-Path $note) { $mineNow = @(([IO.File]::ReadAllText($note) | ConvertFrom-Json).folders) }
foreach ($x in @(Get-ChildItem -LiteralPath $keep -Filter "installed*.json" -ErrorAction SilentlyContinue | Where-Object { $_.FullName -ne $note })) {
    $y = [IO.File]::ReadAllText($x.FullName) | ConvertFrom-Json
    if (@($y.folders | Where-Object { $list.folders -contains $_ }).Count) { Stop-Here "Our other play-test package (guns or a map) is still in and has the same parts. Start its REMOVE first, then this INSTALL again. Nothing was changed." }
}
foreach ($m in $list.folders) { if (($mineNow -notcontains $m) -and (Test-Path (Join-Path $mods $m))) { Stop-Here "The mod folder $m is already there and is not from this play test. Nothing was changed." } }
$freeNow = (Get-PSDrive ((Resolve-Path $mods).Drive.Name)).Free
foreach ($m in $mineNow) { $p = Join-Path $mods $m; if (Test-Path $p) { $freeNow += (Get-ChildItem -LiteralPath $p -Recurse -File -ErrorAction SilentlyContinue | Measure-Object Length -Sum).Sum } }   # the earlier copy is taken out next, so its room counts: the disk question is settled here, before anything is removed
if ($freeNow -lt $list.bytes + 2GB) { Stop-Here ("The disk with BO7 is too full: {0:N1} GB are needed. Nothing was changed." -f (($list.bytes + 2GB) / 1GB)) }
$null = Remove-Ours
$dll = Join-Path''', 1),
    ('Write-Host "Checking the files..."\n', '''$smz0 = Join-Path $mods "stock_mod_zones"; $bundled = Test-Path (Join-Path $here "stock_mod_zones_by_its_maker\\d3dcompiler_47.dll"); $want0 = [version]"@@SMZ@@"; $have0 = $null
if ((Test-Path (Join-Path $smz0 "mod.json")) -and (Test-Path (Join-Path $Game "cod25\\d3dcompiler_47.dll"))) {
    try { $have0 = [version](([IO.File]::ReadAllText((Join-Path $smz0 "mod.json")) | ConvertFrom-Json).version) } catch { $have0 = [version]"0.0" }
}
if (-not $bundled -and $null -eq $have0) {
    Big-Stop @("STOP. NOTHING WAS CHANGED.", "", "You are missing the mod  STOCK MOD ZONES  (version @@SMZ@@ or newer).", "Without it Black Ops 7 can not load this map.", "", "It is made by someone else, so it is not in this folder.", "HOW TO GET IT:", "@@SMZ_SOURCE@@", "", "When it is in, double-click INSTALL again.")
}
if (-not $bundled -and $have0 -lt $want0) {
    Big-Stop @("STOP. NOTHING WAS CHANGED.", "", "Your  STOCK MOD ZONES  is version $have0. This map needs @@SMZ@@ or newer.", "With an older one the map does not load.", "", "It is made by someone else, so it is not in this folder.", "HOW TO GET IT:", "@@SMZ_SOURCE@@", "", "When it is in, double-click INSTALL again.")
}
Write-Host "Checking the files..."
''', 1),
    ('    $bad = Check-Gate $Map\n', '    $bad = @(Check-Gate $Map)\n    if (-not (Test-Path (Join-Path $mods "stock_mod_zones\\mod.json")) -or -not (Test-Path (Join-Path $Game "cod25\\d3dcompiler_47.dll"))) { $bad += "Stock Mod Zones is missing: run INSTALL again" }\n', 1),
    ('  If you stay in Ashes and are not moved to the map: see the READ ME.',
     '  The map loads by itself. If you land in a BO7 map instead: see the READ ME.', 1),
    ('Without it Black Ops 7 can not load our map. You would pick the map", "and just stay in Ashes of the Damned."',
     'Without it Black Ops 7 can not load our map."', 1),
]
SMZ_SOURCE = (
    'Look for "Stock Mod Zones" in the Kronos community (Kronos Discord / mod list).',
    'Take version %s or newer and put it in the way its own README says.' % SMZ,
)

README = '''TOONTOWN CENTRAL in Black Ops 7 (Kronos) - private play test for friends
Version: {ver} (build {build})

Toontown Central running as its OWN map (zm_bw_ttcc_ttc) in BO7 Zombies, with no BO7 host map underneath.
Includes gag sodas, Gag-O-Fizz, Cogs, Toontown bosses, Toontown weapons/gags, Mystery Box, and custom audio.


1. WHAT YOU NEED
   [ ] Black Ops 7 with Kronos (tested with Kronos v1.43)
   [ ] The mod "Stock Mod Zones", version {smz} or newer. It is made by someone else, so it is NOT in this zip.
       Look for it in the Kronos community (Kronos Discord / mod list). INSTALL checks it and tells you if it is missing or too old.
   [ ] {gb} GB free on the disk where BO7 is
   [ ] Memory: count on about {mem} GB for BO7 with this map (estimate). With 16 GB RAM, set a big Windows page file (see part 7).

   With the Blackwing menu: played and works. Without it: the map brings its own small map list (untested without the full Blackwing menu).


2. INSTALL
   1. Copy the zip to your PC. Right-click it > Extract All. Open the folder that comes out. Do not run anything inside the zip.
   2. Close BO7 and KronosLauncher.
   3. Double-click INSTALL.
      Windows may warn you because it is a small script. You can read it first: files\\install.ps1
      It checks every file, copies the map, and asks if it may switch your other mods off for this test. Press Enter for yes.
   4. Wait for the green text READY.


3. PLAY
   1. Start KronosLauncher.exe, then Black Ops 7
   2. Zombies > Select Match > CUSTOM MAPS tab at the top
   3. Blackwing > Toontown Central
   4. Start it as a private match, solo the first time
   In the map: hold USE at doors, perk machines (gag sodas), wall guns, Mystery Box, and Cog buildings. F10 toggles the minimap.
   Only offline or in a private party with friends. Never in public matchmaking.


4. WHAT WORKS (seen in a solo match on {played})
   - Loads on its own level (zm_bw_ttcc_ttc), ran rounds 1 to 4 with no crash in the match
   - Cutout trees, windows, and letters look right
   - Zombies walk with BO7's own wayfinding, Toontown gags, bosses, perks, quest, and Mystery Box are included


5. KNOWN ISSUES (you do not have to report these)
   - Sky has two visible seams
   - Lobby card shows the raw key ZM_TTCC_TTC under the picture
   - Explosive kills can briefly leave a standing corpse (known engine quirk)


6. PLAY TOGETHER - NOT TESTED YET
   Nobody has played this version with two players yet. If you try it:
   1. EVERYBODY installs the SAME zip (same version: {ver})
   2. Everybody: in KronosLauncher switch "Carry-forward" OFF
   3. The host makes a private party, invites the others, and picks Toontown Central.


7. IF SOMETHING GOES WRONG
   You land in a BO7 map or back in the lobby:
      close the game, start it again, and pick Toontown Central once more. Still wrong: run INSTALL again and look for green READY.
   The game crashes while loading:
      1. Close browsers, Discord, and other games
      2. Give Windows more virtual memory (System Settings > Performance > Advanced > Virtual memory > Automatically manage or 32000 MB), restart PC
      3. Run INSTALL again and let it switch your other mods off
      4. Still fails: double-click REPORT (after a crash). It writes blackwing_report.txt on your Desktop (sends nothing). Send that file back.


8. TAKE IT OUT (UNDO)
   Close BO7 and KronosLauncher, double-click REMOVE. The map is removed and your other mods are switched back on.
   Keep this folder until you have done that.


9. PRIVATE / FRIENDS ONLY
   Do not post this zip publicly. It contains converted assets and BO7 level files intended only for private playtesting among friends.
'''

FEEDBACK = '''FEEDBACK: Toontown Central, version {ver} (build {build})
Write after the colon. Short answers are fine.

Your name or nickname:
Kronos version (bottom right in the game):
Stock Mod Zones version:
Do you have the Blackwing menu (yes / no):
Graphics card, RAM and FPS:
Highest round reached:
Solo or co-op:

1. Did INSTALL end with green READY? If not, what did it say:
2. Did you find Toontown Central under CUSTOM MAPS > Blackwing:
3. Did the map load? How long did it take:
4. Any floor holes, stuck spots, or invisible walls:
5. Any spots where zombies stood still or couldn't reach you:
6. Doors, gag sodas, Cog buildings, bosses, Mystery Box, weapons:
7. Sound / music issues:
8. Crash or error text (photo or blackwing_report.txt from REPORT):
'''


def read(p):
    with open(p, encoding='utf-8-sig', newline='') as f:
        return f.read()


def installer():
    t = O.INSTALL
    for a, b, n in CHANGES:
        if t.count(a) != n:
            raise SystemExit('installer mismatch (%d != %d): %s' % (t.count(a), n, a[:80]))
        t = t.replace(a, b)
    return t.replace('@@SMZ@@', SMZ).replace('@@SMZ_SOURCE@@', '", "'.join(x.replace('"', "'") for x in SMZ_SOURCE))


def menu_lua():
    """the live menu file, keeping ONLY the Toontown Central row in OWN"""
    t = read(KRONOS + '/mods/blackwing_menu/lua/' + LUA)
    a, b = t.index('  -- OWN MAPS BEGIN'), t.index('  -- OWN MAPS END')
    m = re.search(r'    \{ slot = \d+, key = "own_zm_ttcc_ttc".*?\},\r?\n', t[a:b], re.S)
    if not m:
        raise SystemExit('own_zm_ttcc_ttc row not found in ' + LUA)
    row = m.group(0)
    row = re.sub(r'slot = \d+', 'slot = 0', row, count=1)
    nl = '\r\n' if '\r\n' in t else '\n'
    t = O.lite(t[:a] + '  -- OWN MAPS BEGIN (only Toontown Central, for friends)' + nl + '  local OWN = {' + nl + row + '  }' + nl + t[b:])
    bad = R.lua_error(t)
    if bad == 'not checked':
        print('NOTE: lupa is missing, the menu file was not checked')
    elif bad:
        raise SystemExit('menu file lua error: ' + str(bad))
    return t


def running():
    t = subprocess.run(['tasklist', '/fo', 'csv', '/nh'], capture_output=True, text=True, errors='replace').stdout.lower()
    return [n for n in ('cod25-cod.exe', 'cod25.exe', 'kronoslauncher.exe') if n in t]


def build(name, out, played, log=print):
    if running():
        raise SystemExit('BO7 or KronosLauncher is open: stop and close them first.')
    ver = time.strftime('%Y-%m-%d %H:%M')
    pack = os.path.join(out, 'Toontown_Central_BO7_%s_%s' % (time.strftime('%Y-%m-%d'), name))
    if os.path.exists(pack):
        O.drop(pack, out)
    files = os.path.join(pack, 'files')
    mods = os.path.join(files, 'mods')
    enabled = json.loads(read(KRONOS + '/mods.json'))['enabled']
    for m in MODS:
        if enabled.get(m) is not True:
            raise SystemExit('mod not enabled in cod25/kronos/mods.json: ' + m)
        src, n = os.path.join(KRONOS, 'mods', m), 0
        for d, ds, fs in os.walk(src):
            for f in fs:
                if f in SKIP or f.endswith(('.log', '.bak', '.cast')):
                    continue
                if m == 'blackwing_own_maps' and f.endswith('.png') and not re.match(r'bw_mm_|bw_own_zm_ttcc_ttc_', f):
                    continue
                q = os.path.join(mods, m, os.path.relpath(os.path.join(d, f), src))
                os.makedirs(os.path.dirname(q), exist_ok=True)
                shutil.copyfile(os.path.join(d, f), q)
                n += 1
                if O.sha(os.path.join(d, f)) != O.sha(q):
                    raise SystemExit('copy hash mismatch: ' + q)
        if not n:
            raise SystemExit('no files for %s: the package would be incomplete' % m)
        log('%-28s %3d files' % (m, n))
    own = os.path.join(mods, 'blackwing_own_maps', 'mod.json')    # this pack's date, so REPORT does not call a fresh install old
    j = json.loads(read(own))
    j['pack_version'] = ver
    O.put(own, json.dumps(j, indent=4))
    for s in SOUNDS:
        shutil.copytree(KRONOS + '/Assets/Audio/' + s, os.path.join(files, 'audio', s))
    for s in STORE:
        shutil.copytree(os.path.join(KRONOS, s), os.path.join(files, 'store', s))
    lua = menu_lua()
    O.put(os.path.join(files, 'for_blackwing_menu', LUA), lua)
    O.put(os.path.join(mods, O.MENU, 'lua', LUA), lua)
    O.put(os.path.join(mods, O.MENU, 'mod.json'), json.dumps({
        'name': 'Blackwing map list',
        'author': 'Blackwing',
        'version': '1',
        'type': 'ui',
        'description': 'Puts Toontown Central into the Zombies map list.',
    }, indent=4))
    level = json.loads(read(os.path.join(mods, LEVEL, 'mod.json')))['own_map']['zones']
    O.put(os.path.join(files, 'install.ps1'), installer().replace('\r\n', '\n').replace('\n', '\r\n'))
    O.put(os.path.join(files, 'report.ps1'), O.REPORT.replace('foreach ($f in $pk.folders) {', 'foreach ($f in @($pk.folders | Where-Object { $_ -ne "bw_map_list" -or -not ((Test-Path -LiteralPath (Join-Path $k "mods\\blackwing_menu\\lua\\blackwing_native_modes_post.lua")) -and (Test-Path -LiteralPath (Join-Path $PSScriptRoot "for_blackwing_menu\\blackwing_native_modes_post.lua"))) })) {').replace('\n', '\r\n'))
    for n, a in (('INSTALL.cmd', ''), ('REMOVE.cmd', ' -Remove')):
        O.put(os.path.join(pack, n), O.CMD.format(a))
    O.put(os.path.join(pack, 'REPORT (after a crash).cmd'), O.CMD.format('').replace('install.ps1', 'report.ps1'))
    rows, total = [], 0
    for d, ds, fs in os.walk(files):
        for n in sorted(fs):
            p = os.path.join(d, n)
            r = os.path.relpath(p, files)
            total += os.path.getsize(p)
            rows.append({'path': r, 'size': os.path.getsize(p), 'sha256': O.sha(p).upper()})
    zones = sum(os.path.isfile(os.path.join(mods, m, 'mod.ff')) for m in MODS) + 1
    mem = round(15 + 0.39 * zones)
    O.put(os.path.join(files, 'files.json'), json.dumps({
        'title': 'Toontown Central',
        'version': ver,
        'build': name,
        'way': 'Zombies > Select Match > CUSTOM MAPS > Blackwing > Toontown Central',
        'folders': MODS + [O.MENU],
        'audio': SOUNDS,
        'store': STORE,
        'level_files': level,
        'note': 'installed.json',
        'bytes': total,
        'memory_gb': mem,
        'needs_stock_mod_zones': SMZ,
        'two_players_tested': False,
        'files': rows,
    }, indent=1))
    w = dict(ver=ver, build=name, smz=SMZ, gb='%.0f' % (total / 2 ** 30 + 2.5), mem=mem, played=played)
    O.put(os.path.join(pack, '0 READ ME FIRST.txt'), README.format(**w).replace('\n', '\r\n'))
    O.put(os.path.join(pack, 'FEEDBACK.txt'), FEEDBACK.format(**w).replace('\n', '\r\n'))
    log('%d files, %.2f GB in %s' % (len(rows), total / 2 ** 30, pack))
    return pack


def zipped(pack, log=print):
    z = pack + '.zip'
    if os.path.exists(z):
        O.drop(z, os.path.dirname(pack))
    with zipfile.ZipFile(z, 'w', zipfile.ZIP_DEFLATED, compresslevel=1) as f:
        for d, ds, fs in os.walk(pack):
            for n in sorted(fs):
                p = os.path.join(d, n)
                f.write(p, os.path.relpath(p, os.path.dirname(pack)))
    with zipfile.ZipFile(z) as f:
        if f.testzip():
            raise SystemExit('the zip is damaged')
    h = O.sha(z)
    O.put(z + '.sha256.txt', '%s  %s\r\n' % (h, os.path.basename(z)))
    log('%s  %.2f GB  sha256 %s' % (z, os.path.getsize(z) / 2 ** 30, h))
    return z


def main():
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    a.add_argument('build', nargs='?')
    a.add_argument('--out', default='I:/Blackwing_Work/toontown_share')
    a.add_argument('--played', default='2026-12-25')
    a.add_argument('--check')
    a.add_argument('--no-zip', action='store_true')
    a = a.parse_args()
    if a.check:
        bad = O.check(a.check)
        print('%d files wrong' % len(bad), bad[:5])
        return 1 if bad else 0
    if not re.fullmatch(r'[a-z0-9_]+', a.build or ''):
        raise SystemExit('give a build name, e.g. ttc1')
    p = build(a.build, a.out, a.played)
    bad = O.check(p)
    if bad:
        raise SystemExit('files wrong: ' + str(bad[:5]))
    if not a.no_zip:
        zipped(p)
    return 0


if __name__ == '__main__':
    sys.exit(main())
