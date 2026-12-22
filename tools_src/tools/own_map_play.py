r"""own_map_play.py (12-04): the last step of the big map tool: a finished map (tools\bo3_own_map.py) goes into BO7 with one button, and out again.

  py -3.12 tools\own_map_play.py status
  py -3.12 tools\own_map_play.py in zm_prototype [--map zm_factory ...] [--dry]     BO7 must be closed. Backup first. Other maps of ours go out (memory).
  py -3.12 tools\own_map_play.py play zm_prototype                                  the same, then the Kronos launcher starts
  py -3.12 tools\own_map_play.py out                                                everything of ours out, the old menu and settings back
  py -3.12 tools\own_map_play.py all zm_prototype                                   copy the map out of BO3 (what is missing), put it in, start

In BO7: Zombies > Select Match > Standard > the map's name. Offline and private matches.
Writes only: kronos\mods\<our folders>, the menu Lua of blackwing_menu, our rows in kronos\mods.json. Every change is written down in receipt.json, `out` undoes exactly that."""
import argparse, datetime, filecmp, json, os, re, shutil, subprocess, sys
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
GAME = os.environ.get('BLACKWING_KRONOS') or r'C:\BO7 Kronos'
ZONES = r'E:\zm_bo7_custom_ff'
STAGED = r'D:\zm_bo7_staging\mods'
KEEP = r'E:\zm_bo7_custom_ff\_own\_installed'                                  # receipt + backups, outside the game folder
SCRIPTS = 'blackwing_own_maps'
LUA = 'blackwing_native_modes_post.lua'
FREE = 2 * 2 ** 30                                                              # stays free on the game's disk


class Stop(Exception):
    """one plain sentence for the window"""


def paths(game):
    k = os.path.join(game, 'cod25', 'kronos')
    if not os.path.isdir(os.path.join(k, 'mods')):
        raise Stop('BO7 with Kronos was not found in ' + game)
    return k, os.path.join(k, 'mods')


def running():
    o = subprocess.run(['tasklist', '/FI', 'IMAGENAME eq cod25-cod.exe'], capture_output=True, text=True, errors='replace').stdout
    return 'cod25-cod' in o


def recipe(m, zones=ZONES):
    p = os.path.join(zones, '_own', m, 'recipe.json')
    if not os.path.isfile(p):
        raise Stop(m + ' was not copied out of BO3 yet')
    with open(p, encoding='utf-8') as f:
        return json.load(f)


def need(m, zones=ZONES):
    """the zone folders of a map, all there"""
    r = recipe(m, zones)
    fs = [p['folder'] for p in r.get('pieces', []) if p.get('folder')]
    if r.get('sky', {}).get('folder'):
        fs.append(r['sky']['folder'])
    if r.get('things_folder'):
        fs.append(r['things_folder'])
    import bo3_own_map_script as X, bo3_zone_merge as Z
    fs = Z.instead(r, fs) + X.walk_zones(m, zones)
    if os.path.isfile(os.path.join(zones, Z.guns_folder(m), 'mod.ff')):          # BO3's own guns of this map
        fs.append(Z.guns_folder(m))
    miss = [f for f in fs if not os.path.isfile(os.path.join(zones, f, 'mod.ff'))]
    if not fs or miss:
        raise Stop('%s is not finished: %s' % (r.get('title', m), '%d of %d parts are missing' % (len(miss), len(fs)) if fs else 'it has no parts yet'))
    return fs


def size(d):
    return sum(os.path.getsize(os.path.join(a, f)) for a, _b, fs in os.walk(d) for f in fs)


def receipt(keep=KEEP):
    p = os.path.join(keep, 'receipt.json')
    if os.path.isfile(p):
        with open(p, encoding='utf-8') as f:
            return json.load(f)
    return None


def same(a, b):
    """is this zone already in (so PLAY is quick the second time)"""
    x, y = os.path.join(a, 'mod.ff'), os.path.join(b, 'mod.ff')
    return os.path.isfile(y) and os.path.getsize(x) == os.path.getsize(y) and int(os.path.getmtime(x)) == int(os.path.getmtime(y)) and filecmp.cmp(
        os.path.join(a, 'mod.json'), os.path.join(b, 'mod.json'), False)


def settings(k, on, off=()):
    p = os.path.join(k, 'mods.json')
    with open(p, encoding='utf-8-sig') as f:
        j = json.load(f)
    e = j.setdefault('enabled', {})
    for m in off:
        e.pop(m, None)
    for m in on:
        e[m] = True
    with open(p + '.tmp', 'w', encoding='utf-8') as f:
        json.dump(j, f, indent=4)
    os.replace(p + '.tmp', p)


def ours(n):
    return n == SCRIPTS or re.match(r'^bw_(own|walk)_[a-z0-9_]+$', n)


def menu_text(maps, zones, staged):
    """the menu Lua with the rows of exactly these maps"""
    import own_map_rows as R
    go, _bad = R.read_recipes([os.path.join(zones, '_own')])
    go = {m: go[m] for m in maps if m in go}
    if len(go) != len(maps):
        raise Stop('the map list does not take ' + ', '.join(m for m in maps if m not in go))
    t = R.read_text(R.LUA)
    b, e = R.block_span(t)
    block = R.make_block(go, R.give_slots(go, R.old_slots(t)))
    t = t[:b] + (block.replace('\n', '\r\n') if '\r\n' in t else block) + t[e:]
    bad = R.lua_error(t)
    if bad and bad != 'not checked':
        raise Stop('the menu file would have a mistake, nothing was changed: ' + str(bad))
    return t


def would_lose(mods, folders, zones, staged):
    """12-22: this older tool puts in ITS script and deletes the other maps' folders. The script in Kronos has had work of its own since, and
    character and gun packs have the same kind of name. -> why it may not go on, or None"""
    live, mine = (os.path.join(a, SCRIPTS, 'scripts', 'zm_blackwing_own_maps.gsc') for a in (mods, staged))
    if os.path.isfile(live) and not (os.path.isfile(mine) and filecmp.cmp(live, mine, False)):
        return 'The map script in Kronos has newer work in it than this tool knows, and this tool would throw it away. Use Blackwing One-Click Map.'
    lost = [n for n in folders if n != SCRIPTS and not os.path.isfile(os.path.join(zones, n, 'mod.ff'))]
    if lost:
        return 'This would delete zone packs that have no copy anywhere: %s. Use Blackwing One-Click Map.' % ', '.join(lost[:5])
    return None


def put_in(maps, game=GAME, zones=ZONES, staged=STAGED, keep=KEEP, dry=False, log=print, up=running):
    k, mods = paths(game)
    if up():
        raise Stop('BO7 is running. Close it first, then press the button again.')
    if not os.path.isdir(os.path.join(mods, 'stock_mod_zones')):
        raise Stop('The mod "Stock Mod Zones" is missing in BO7. Our maps need it.')
    fs = [f for m in maps for f in need(m, zones)]
    # 12-06 live: Kino + Nacht installed together = BO7 died at every match start. Stock Mod Zones loads EVERY zone
    # whose mod.json names the host map, so two own maps on one host load together (18 zones; most ever loaded: 13).
    # See data/research/two_own_maps_crash_investigation.md. One own map per host until zones are gated per map.
    by_host = {}
    for m in maps:
        for f in need(m, zones):
            try:
                with open(os.path.join(zones, f, 'mod.json'), encoding='utf-8') as fh:
                    hosts = json.load(fh).get('zone_maps') or []
            except (OSError, ValueError):
                hosts = []
            for h in hosts:
                by_host.setdefault(h, set()).add(m)
    two = {h: sorted(ms) for h, ms in by_host.items() if len(ms) > 1}
    if two:
        raise Stop('Two of our maps on the same BO7 map crash BO7 at the match start (all their zones load at once): %s. '
                   'Put in one of them.' % '; '.join('%s: %s' % (h, ', '.join(ms)) for h, ms in two.items()))
    src = os.path.join(staged, SCRIPTS)
    gsc = os.path.join(src, 'scripts', 'zm_blackwing_own_maps.gsc')
    if not os.path.isfile(gsc):
        raise Stop('the script of our maps is not made yet')
    with open(gsc, encoding='utf-8') as f:
        have = f.read()
    for m in maps:
        if '"%s"' % m not in have:
            raise Stop('%s is not in the script yet. Make the map again (step mod).' % m)
    lua = menu_text(maps, zones, staged)
    to = os.path.join(mods, 'blackwing_menu', 'lua', LUA)
    if not os.path.isfile(to):
        raise Stop('The mod "Blackwing menu" is missing in BO7. The map list needs it.')
    copy = [f for f in fs if not same(os.path.join(zones, f), os.path.join(mods, f))]
    old = [n for n in os.listdir(mods) if ours(n) and n != SCRIPTS and n not in fs]
    why = would_lose(mods, old, zones, staged)
    if why:
        raise Stop(why)
    more = sum(size(os.path.join(zones, f)) for f in copy) - sum(size(os.path.join(mods, n)) for n in old)
    if shutil.disk_usage(mods).free - more < FREE:
        raise Stop('The disk with BO7 is too full: the map needs %.1f GB.' % (more / 2 ** 30))
    if not os.path.isdir(os.path.join(mods, SCRIPTS)):
        import gsc_bundle as G
        n = G.slot_report(k)['count']
        if n + 1 > G.SLOT_CAP:
            raise Stop('BO7 has no room for one more script (%d of %d are used). Switch a mod off first.' % (n, G.SLOT_CAP))
    import bw_zone_gate as ZG                                                    # ZONE-NAME-GATE-301: every zone must pass as kmod_<folder>
    for f in copy:
        try:
            ZG.require_dir(os.path.join(zones, f), f)
        except ZG.ZoneGateRefused as e:
            raise Stop(str(e))
    log('parts to copy: %d of %d, out: %s' % (len(copy), len(fs), ', '.join(old) or 'nothing'))
    if dry:
        return {'copy': copy, 'out': old}
    rec = receipt(keep)
    if not rec:                                                                 # the first time: how it was before us
        b = os.path.join(keep, 'before_' + datetime.datetime.now().strftime('%Y%m%d_%H%M%S'))
        os.makedirs(b)
        shutil.copy2(to, b)
        shutil.copy2(os.path.join(k, 'mods.json'), b)
        rec = {'backup': b}
    rec.update(zones=zones, staged=staged, maps=list(maps), folders=sorted(set(fs) | {SCRIPTS}), time=datetime.datetime.now().isoformat(timespec='seconds'))
    with open(os.path.join(keep, 'receipt.json'), 'w', encoding='utf-8') as f:     # before the first change, so `out` also cleans up a broken copy
        json.dump(rec, f, indent=1)
    for n in old:
        shutil.rmtree(os.path.join(mods, n))
    for i, f in enumerate(copy):
        log('copy %d of %d' % (i + 1, len(copy)))
        d = os.path.join(mods, f)
        shutil.rmtree(d, ignore_errors=True)
        shutil.copytree(os.path.join(zones, f), d + '.tmp')
        os.rename(d + '.tmp', d)
    d = os.path.join(mods, SCRIPTS)
    shutil.rmtree(d, ignore_errors=True)
    shutil.copytree(src, d)
    with open(to + '.tmp', 'w', encoding='utf-8', newline='') as f:
        f.write(lua)
    os.replace(to + '.tmp', to)
    settings(k, rec['folders'], old)
    log('in: ' + ', '.join(recipe(m, zones).get('title', m) for m in maps))
    return rec


def take_out(game=GAME, keep=KEEP, log=print, up=running):
    k, mods = paths(game)
    if up():
        raise Stop('BO7 is running. Close it first.')
    rec = receipt(keep)
    n = [x for x in os.listdir(mods) if ours(x.removesuffix('.tmp'))]
    why = would_lose(mods, [x for x in n if not x.endswith('.tmp')], (rec or {}).get('zones') or ZONES, (rec or {}).get('staged') or STAGED)
    if why:
        raise Stop(why)
    for x in n:
        shutil.rmtree(os.path.join(mods, x))
    settings(k, (), [x for x in n] + (rec or {}).get('folders', []))
    if rec:
        a, to = os.path.join(rec['backup'], LUA), os.path.join(mods, 'blackwing_menu', 'lua', LUA)
        if os.path.isfile(a) and os.path.isfile(to):
            shutil.copy2(a, to)
        os.replace(os.path.join(keep, 'receipt.json'), os.path.join(keep, 'receipt.done.json'))
    log('out: %d folders' % len(n))
    return n


def start(game=GAME, log=print):
    p = os.path.join(game, 'KronosLauncher.exe')
    if not os.path.isfile(p):
        raise Stop('KronosLauncher.exe is not in ' + game)
    os.startfile(p, cwd=game)                                                   # Windows may ask: that answer is the player's
    log('Kronos starts. In BO7: Zombies > Select Match > Standard > the map.')


def status(game=GAME, zones=ZONES, keep=KEEP):
    _k, mods = paths(game)
    out, root = [], os.path.join(zones, '_own')
    rec = receipt(keep) or {}
    for m in sorted(os.listdir(root)) if os.path.isdir(root) else ():
        if os.path.isfile(os.path.join(root, m, 'recipe.json')):
            try:
                fs = need(m, zones)
                st = 'in BO7' if m in rec.get('maps', ()) and all(os.path.isdir(os.path.join(mods, f)) for f in fs) else 'ready'
            except Stop as e:
                st = str(e)
            out.append((m, recipe(m, zones).get('title', m), st))
    return out


def main(a=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('do', choices=('status', 'in', 'play', 'out', 'all'))
    ap.add_argument('maps', nargs='*')
    ap.add_argument('--game', default=GAME)
    ap.add_argument('--dry', action='store_true', help='only say what would happen')
    o = ap.parse_args(a)
    try:
        if o.do == 'status':
            for r in status(o.game):
                print('%-16s %-22s %s' % r)
            print('BO7 is running' if running() else 'BO7 is closed')
        elif o.do == 'out':
            take_out(o.game)
        else:
            if not o.maps:
                raise Stop('which map?')
            if o.do == 'all':
                for m in o.maps:
                    if subprocess.run([sys.executable, '-u', os.path.join(HERE, 'bo3_own_map.py'), m, '--allow-live-out']).returncode:
                        raise Stop(m + ' could not be made, see the lines above')
            put_in(o.maps, o.game, dry=o.dry)
            if o.do != 'in' and not o.dry:
                start(o.game)
    except Stop as e:
        sys.exit(str(e))


if __name__ == '__main__':
    main()
