r"""own_map_pack.py (12-04): one folder a friend can play-test an own map with: the map, INSTALL, REMOVE, how to start and a feedback page.

  py -3.12 tools\own_map_pack.py zm_prototype --out "G:\My Drive\Blackwing\PLAYTEST_NACHT" [--source tools.zip]
  py -3.12 tools\own_map_pack.py check "G:\My Drive\Blackwing\PLAYTEST_NACHT"          every file against its SHA-256

For a few friends in private: the map parts are made out of BO3, so everybody needs their own BO3 and BO7. Never put this folder on a public page.
The mod "Stock Mod Zones" is not ours and is not in the folder: the friend gets it from its maker, INSTALL checks for it.
OFFLINE: the friend plays solo. ONLINE with two PCs is not tested. Writes only into --out, never into the game."""
import argparse, hashlib, json, os, re, shutil, sys, time
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import own_map_play as P
MENU = 'bw_map_list'                                                            # our map list alone, for a PC without the Blackwing menu
LITE = '''  -- FRIEND PACK: only the map groups, none of our other modes and maps (their scripts are not on this PC)
  for _, t in ipairs({ MODES, CUSTOM, SR_CUSTOM }) do for i = #t, 1, -1 do t[i] = nil end end
  for k in pairs(MODE_INDEX) do MODE_INDEX[k] = nil end
'''


def lite(text):
    """the menu Lua with nothing but the map groups"""
    mark = '  -- OWN MAPS BEGIN'
    assert text.count(mark) == 1
    nl = '\r\n' if '\r\n' in text else '\n'
    return text.replace(mark, LITE.replace('\n', nl) + mark)


def sha(p):
    h = hashlib.sha256()
    with open(p, 'rb') as f:
        while b := f.read(1 << 22):
            h.update(b)
    return h.hexdigest()


INSTALL = r'''# puts the Blackwing play-test map into Kronos, or takes it out again (-Remove). Changes nothing else.
param([string]$Game = "", [switch]$Remove)
$ErrorActionPreference = "Stop"
$here = Split-Path -Parent $MyInvocation.MyCommand.Path
function Stop-Here($t) { Write-Host ""; Write-Host $t -ForegroundColor Yellow; exit 1 }
if (Get-Process -Name "cod25-cod" -ErrorAction SilentlyContinue) { Stop-Here "BO7 is running. Close it, then start this again." }
if (-not $Game) {
    foreach ($d in (Get-PSDrive -PSProvider FileSystem)) {
        foreach ($n in "BO7 Kronos", "Kronos", "Games\BO7 Kronos", "Games\Kronos") {
            $p = Join-Path $d.Root $n
            if (-not $Game -and (Test-Path (Join-Path $p "cod25\kronos\mods"))) { $Game = $p }
        }
    }
}
if (-not $Game) { $Game = (Read-Host "Where is BO7 with Kronos? Paste the folder that has KronosLauncher.exe in it").Trim('"') }
$k = Join-Path $Game "cod25\kronos"; $mods = Join-Path $k "mods"
if (-not (Test-Path $mods)) { Stop-Here "No Kronos in $Game (cod25\kronos\mods is missing). Start Kronos once, then try again." }
Write-Host "BO7: $Game"
$keep = Join-Path $k "blackwing_playtest"; $note = Join-Path $keep "installed.json"; $cfg = Join-Path $k "mods.json"
$luaName = "blackwing_native_modes_post.lua"; $menu = Join-Path $mods "blackwing_menu\lua\$luaName"
function Write-Text($p, $t) { [IO.File]::WriteAllText($p, $t, (New-Object Text.UTF8Encoding($false))) }
function Set-Mods($on, $off) {
    if (Test-Path $cfg) { $j = [IO.File]::ReadAllText($cfg) | ConvertFrom-Json } else { $j = New-Object PSObject }
    if (-not $j.PSObject.Properties["enabled"]) { $j | Add-Member NoteProperty enabled (New-Object PSObject) }
    foreach ($m in $off) { $j.enabled.PSObject.Properties.Remove($m) }
    foreach ($m in $on) { $j.enabled | Add-Member NoteProperty $m $true -Force }
    Write-Text $cfg ($j | ConvertTo-Json -Depth 20)
}
function Remove-Ours {
    if (-not (Test-Path $note)) { return $false }
    $r = [IO.File]::ReadAllText($note) | ConvertFrom-Json
    foreach ($m in $r.folders) {
        $p = Join-Path $mods $m
        if ($m -match '^(bw_own_[a-z0-9_]+|blackwing_own_maps|bw_map_list)$' -and (Test-Path $p)) { Remove-Item -Recurse -Force -LiteralPath $p -Confirm:$false }
    }
    $old = Join-Path $keep $luaName
    if ((Test-Path $old) -and (Test-Path $menu)) { Copy-Item -LiteralPath $old $menu -Force }
    Set-Mods @() $r.folders
    Remove-Item -Force -LiteralPath $note -Confirm:$false
    return $true
}
if ($Remove) {
    if (Remove-Ours) { Write-Host "The play-test map is out. Your own mods are as before." -ForegroundColor Green } else { Write-Host "Nothing of it is installed." }
    exit 0
}
if (-not (Test-Path (Join-Path $mods "stock_mod_zones\mod.json")) -or -not (Test-Path (Join-Path $Game "cod25\d3dcompiler_47.dll"))) {
    Stop-Here "The mod 'Stock Mod Zones' is missing. BO7 can not load our map without it. It is not ours, so it is not in this folder: ask the friend who sent you this where to get it, put it in, then start INSTALL again."
}
$list = [IO.File]::ReadAllText((Join-Path $here "files.json")) | ConvertFrom-Json
Write-Host "Checking the files..."
foreach ($f in $list.files) {
    $p = Join-Path $here $f.path
    if (-not (Test-Path -LiteralPath $p)) { Stop-Here "A file is missing: $($f.path). Download the whole folder again." }
    if ((Get-FileHash -LiteralPath $p -Algorithm SHA256).Hash -ne $f.sha256) { Stop-Here "A file is damaged: $($f.path). Download it again." }
}
$null = Remove-Ours
foreach ($m in $list.folders) { if (Test-Path (Join-Path $mods $m)) { Stop-Here "The mod folder $m is already there and is not from this play test. Nothing was changed." } }
$free = (Get-PSDrive ((Resolve-Path $mods).Drive.Name)).Free
if ($free -lt $list.bytes + 2GB) { Stop-Here ("The disk with BO7 is too full: {0:N1} GB are needed." -f (($list.bytes + 2GB) / 1GB)) }
New-Item -ItemType Directory -Force $keep | Out-Null
if (Test-Path $cfg) { Copy-Item -LiteralPath $cfg (Join-Path $keep ("mods_before_{0:yyyyMMdd_HHmmss}.json" -f (Get-Date))) }
$hasMenu = Test-Path $menu
$go = @($list.folders | Where-Object { -not ($hasMenu -and $_ -eq "bw_map_list") })
Write-Text $note (@{ folders = $go; version = $list.version } | ConvertTo-Json)
$i = 0
foreach ($m in $go) { $i++; Write-Host ("Copy {0} of {1}" -f $i, $go.Count); Copy-Item -Recurse -LiteralPath (Join-Path $here "mods\$m") (Join-Path $mods $m) }
if ($hasMenu) {
    Copy-Item -LiteralPath $menu (Join-Path $keep $luaName) -Force
    Copy-Item -LiteralPath (Join-Path $here "for_blackwing_menu\$luaName") $menu -Force
} elseif (Test-Path (Join-Path $keep $luaName)) { Remove-Item -Force -LiteralPath (Join-Path $keep $luaName) -Confirm:$false }
Set-Mods $go @()
Write-Host ""
Write-Host "$($list.title) is in. Start KronosLauncher.exe, then: $($list.way)" -ForegroundColor Green
'''
CMD = '@echo off\r\npowershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0files\\install.ps1"{0}\r\necho.\r\npause\r\n'
START = '''{title} in BO7: private play test
Version {version}

YOU NEED
1. BO7 with Kronos (made and tested with Kronos v1.42)
2. Your own Black Ops 3. The map is made out of its files. Please do not pass this folder on and do not put it on a public page.
3. The mod "Stock Mod Zones" in Kronos. It is not ours, so it is not in here. INSTALL tells you if it is missing.
4. {gb} GB free where BO7 is

HOW TO INSTALL
1. Download this whole folder to your PC (not only INSTALL)
2. Close BO7
3. Double-click INSTALL. Windows may warn because it is a small script of ours: you can read it first, files\\install.ps1
4. Start KronosLauncher.exe

HOW TO PLAY
{way}
Play it alone first. Two PCs together are not tested yet.

HOW TO TAKE IT OUT
Close BO7, double-click REMOVE. Your other mods stay as they were.

WHAT TO EXPECT
- The rooms, pictures and light are BO3's, made into BO7 files. It is not BO7's own map.
- The zombies, the perk machines and the guns are still BO7's.
- Glass, leaves and smoke are missing.
{more}
PLEASE TELL US
Fill in FEEDBACK.txt and send it back, with a screenshot or a clip if you can. The most important thing: every place where you fall, get stuck or see through a wall.
'''
FEEDBACK = '''FEEDBACK: {title}, version {version}
Write after the colon. Short answers are fine.

Your name or nickname:
Kronos version (bottom right in the game):
Graphics card and how many FPS:
Highest round you reached:

1. Did it install without a problem? If not, what did it say:
2. Did the map start? How long did it load:
3. Did you fall through the floor? Where (room, near what):
4. Did you get stuck, or walk through a wall? Where:
5. Did zombies reach you everywhere? A place where they stood still:
6. Could you open every door and buy perks, wall guns and the box:
7. Is it too dark or too bright anywhere:
8. Anything that looks wrong or is missing:
9. Crash or error text (a photo is best):
10. What did you like, what should we do next:
'''


def build(maps, out, zones=P.ZONES, staged=P.STAGED, source='', more='', log=print):
    import bo3_own_map_script as X, own_map_mini as M
    rs = {m: P.recipe(m, zones) for m in maps}
    title = ', '.join(r['title'] for r in rs.values())
    files = os.path.join(out, 'files')
    mods = os.path.join(files, 'mods')
    os.makedirs(mods, exist_ok=True)
    ver = time.strftime('%Y-%m-%d %H:%M')
    parts = sorted({f for m in maps for f in P.need(m, zones)})
    for n in os.listdir(mods):                                                  # an older pack: only our own folders in it
        if n not in parts and (P.ours(n) or n == MENU):
            shutil.rmtree(os.path.join(mods, n))
    for i, f in enumerate(parts):
        a, b = os.path.join(zones, f), os.path.join(mods, f)
        os.makedirs(b, exist_ok=True)
        log('part %d of %d' % (i + 1, len(parts)))
        for n in ('mod.ff', 'mod.json'):
            p, q = os.path.join(a, n), os.path.join(b, n)
            if not os.path.isfile(q) or sha(p) != sha(q):
                shutil.copyfile(p, q)
    src, dst = os.path.join(staged, P.SCRIPTS), os.path.join(mods, P.SCRIPTS)
    for d in ('scripts', 'lua', 'images'):
        os.makedirs(os.path.join(dst, d), exist_ok=True)

    def put(p, t):
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, 'w', encoding='utf-8', newline='') as f:
            f.write(t)

    def get(p):
        with open(p, encoding='utf-8', newline='') as f:
            return f.read()
    data = [(m, get(os.path.join(zones, '_own', m, 'data.gsc')).replace('bw_m0_', 'bw_m%d_' % i)) for i, m in enumerate(maps)]
    put(os.path.join(dst, 'scripts', 'zm_blackwing_own_maps.gsc'), X.engine(data))   # only these maps
    put(os.path.join(dst, 'lua', 'blackwing_own_maps_post.lua'), get(os.path.join(HERE, 'own_map_loading_template.lua')).replace('--MAPS', ', '.join('["%s"] = true' % m for m in maps)))
    put(os.path.join(dst, 'lua', 'blackwing_own_minimap_post.lua'), get(os.path.join(HERE, 'own_map_minimap_template.lua')).replace('--PACKS', '\n    '.join(M.lua_pack(m, r) for m, r in rs.items() if r.get('mini'))))
    put(os.path.join(dst, 'mod.json'), json.dumps({'name': 'Blackwing own maps', 'author': 'Blackwing', 'version': '1', 'type': 'ui', 'requires': ['stock_mod_zones'], 'description': 'Play test: ' + title + '. Private matches.'}, indent=4))
    for n in os.listdir(os.path.join(src, 'images')):
        if n.startswith('bw_mm_') or any(n.startswith('bw_own_%s_' % m) for m in maps):
            shutil.copyfile(os.path.join(src, 'images', n), os.path.join(dst, 'images', n))
    t = P.menu_text(maps, zones, staged)
    put(os.path.join(files, 'for_blackwing_menu', P.LUA), t)
    put(os.path.join(mods, MENU, 'lua', P.LUA), lite(t))
    put(os.path.join(mods, MENU, 'mod.json'), json.dumps({'name': 'Blackwing map list', 'author': 'Blackwing', 'version': '1', 'type': 'ui', 'description': 'Puts our own maps into the Zombies map list.'}, indent=4))
    import own_map_rows as R
    bad = R.lua_error(lite(t))
    if bad and bad != 'not checked':
        raise P.Stop('the map list for friends has a mistake: ' + str(bad))
    put(os.path.join(files, 'install.ps1'), INSTALL.replace('\n', '\r\n'))
    put(os.path.join(out, 'INSTALL.cmd'), CMD.format(''))
    put(os.path.join(out, 'REMOVE.cmd'), CMD.format(' -Remove'))
    way = 'Zombies > Select Match > the tab CUSTOM MAPS > ' + ' or '.join('%s > %s' % ({'WaW': 'World at War', 'BO1': 'Black Ops 1', 'BO2': 'Black Ops 2', 'BO3': 'Black Ops 3', 'Blackwing': 'Blackwing Maps'}.get(R.FIRST_GAME.get(m, r['game']), r['game']), r['title']) for m, r in rs.items())
    rows, total = [], 0
    for d, _ds, fs in os.walk(files):
        for n in sorted(fs):
            p = os.path.join(d, n)
            r = os.path.relpath(p, files)
            if r in ('files.json', 'install.ps1'):
                continue
            total += os.path.getsize(p)
            rows.append({'path': r, 'sha256': sha(p).upper()})
    put(os.path.join(files, 'files.json'), json.dumps({'title': title, 'version': ver, 'way': way, 'folders': parts + [P.SCRIPTS, MENU], 'bytes': total, 'two_players_tested': False, 'files': rows}, indent=1))
    f = {'title': title, 'version': ver, 'way': way, 'gb': '%.1f' % (total / 2 ** 30 + 2), 'more': more}
    put(os.path.join(out, 'START HERE.txt'), START.format(**f).replace('\n', '\r\n'))
    put(os.path.join(out, 'FEEDBACK.txt'), FEEDBACK.format(**f).replace('\n', '\r\n'))
    if source:
        shutil.copyfile(source, os.path.join(out, 'tools_source.zip'))
    log('%s: %d parts, %.2f GB in %s' % (title, len(parts), total / 2 ** 30, out))
    return out


def check(out):
    files = os.path.join(out, 'files')
    with open(os.path.join(files, 'files.json'), encoding='utf-8') as f:
        j = json.load(f)
    return [r['path'] for r in j['files'] if not os.path.isfile(os.path.join(files, r['path'])) or sha(os.path.join(files, r['path'])).upper() != r['sha256']]


def main(a=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('maps', nargs='+')
    ap.add_argument('--out')
    ap.add_argument('--source', default='', help='a ZIP with the tools source that goes along')
    ap.add_argument('--more', default='', help='one more line for WHAT TO EXPECT')
    o = ap.parse_args(a)
    try:
        if o.maps[0] == 'check':
            bad = check(o.maps[1])
            print('damaged or missing: ' + ', '.join(bad) if bad else 'every file is right')
            return 1 if bad else 0
        if not o.out:
            raise P.Stop('--out is missing')
        build(o.maps, o.out, source=o.source, more=o.more)
    except P.Stop as e:
        sys.exit(str(e))


if __name__ == '__main__':
    sys.exit(main())
