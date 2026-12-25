"""bw_own_level_check.py: does an own-name level have the same make-up as a map that is released on its own name? Read only, offline.

   py -3.12 -B tools/bw_own_level_check.py <folder with mod.json + map/> [more folders] [--json report.json]

Seven rules, measured 2026-12-24 on a released own map that is made from the same empty studio as ours:
 1 files     the five map files are there and mod.json names just these five
 2 record    the map record comes from Ashes (zm_sat_firefly) with the map table and the game types named
 3 script    the server file has ONE script, the map's own (not the studio's five)
 4 names     the studio's helper parts (sounds, sky, hardware settings, pictures, small map) keep the studio's names
 5 loader    the files pass the entry checks of the loader and the game, and every hash inside is right
 6 parts     mod.json asks for no extra parts pack
 7 light     pbg_exposure.txt with numbers is there. Without it the loader takes a fixed dim-room setting and the studio's daylight is all white (Nacht, live 12-24)
Two things are only NOTES, never a fault: how much memory the main file asks for (BO7's own maps ask for less than the file
holds as well), and the server file's header words (loader 4.11 and newer take both kinds; the released map has the game's own).
PASS means "built like the released one". It does NOT mean the map was played or that it starts in BO7."""
import json, os, struct, sys
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__))).replace('\\', '/')
PRE = ('', 'srv_', 'techsets_', 'ww_', 'eng_')
RECORD = dict(mapinfo_template='zm_sat_firefly', map_table='060588eb4fc2b963', script_folder='scripts/mp/zm/maps')
TYPES = {'zm_rb', 'zm_guided', 'zm_rb_survival', 'zm_rb_r_mod', 'zm_rb_r_mod_survival'}
RULES = ('files', 'record', 'script', 'names', 'loader', 'parts', 'light')


def reader():
    """the project's file readers: those of the tool (own_level/ beside this file), else the staged ones (they need Python 3.15)"""
    own = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'own_level')
    if os.path.isfile(os.path.join(own, '_place.py')):
        if own not in sys.path: sys.path.insert(0, own)
        import _place  # noqa: F401
    else: sys.path[:0] = [ROOT + '/staged/own_map_empty_1222', ROOT + '/staged/empty_host_1224', ROOT + '/staged/own_levels_1224']
    import build_empty as E, fix_names as F
    return E, F


def helper_names(E, F, name):
    """{hash of the map's own name for a helper part: what it is}. A released map has none of these."""
    m = (1 << 63) - 1; x = lambda s: E.N.xhash(s) & m
    skip = ('sight data', 'helper script')
    t = {n & m: w for o, (n, w) in F.table(E.OLD, name).items() if w not in skip and not w.startswith(('zombie kind', 'bundle', 'text list'))}
    t[x('compass_map_' + name)] = 'small map'
    return t


def record_faults(own):
    out = ['%s is %r, should be %r' % (k, own.get(k), v) for k, v in RECORD.items() if own.get(k) != v]
    g = set((own.get('gametypes') or '').split())
    if not TYPES <= g: out.append('game types missing: ' + ' '.join(sorted(TYPES - g)))
    return out


def script_faults(names, wanted):
    if len(names) != 1: return ['%d scripts in the server file, should be 1' % len(names)] + ([] if wanted in names else ["the map's own script is not there"])
    return [] if names[0] == wanted else ["the one script is not the map's own"]


def loader_faults(zone, found):
    """(faults, notes): loader 4.11 and newer take the game's own server header words"""
    note = [x for x in found if 'server header words' in str(x)]
    return ['%s: %s' % (zone, x) for x in found if x not in note], [zone + ": has the game's own server header words (needs loader 4.11 or newer)"] * bool(note)


def light_faults(folder):
    p = folder + '/pbg_exposure.txt'
    if not os.path.isfile(p): return ['pbg_exposure.txt is missing: the picture will be white']
    v = {}
    for x in open(p, encoding='utf-8-sig'):
        k, eq, n = x.split('#')[0].partition('=')
        if eq:
            try: v[k.strip()] = float(n)
            except ValueError: v[k.strip()] = None
    out = ['pbg_exposure.txt: %s has no number' % k for k in ('evmin', 'evmax', 'evcmp') if v.get(k) is None]
    return out or (['pbg_exposure.txt: evmin is above evmax'] if v['evmin'] > v['evmax'] else [])


def check(folder, lib=None):
    E, F = lib or reader(); N, I, W = E.N, E.I, E.W; m = (1 << 63) - 1
    bad = {r: [] for r in RULES}; notes = []
    j = json.load(open(folder + '/mod.json', encoding='utf-8-sig')); own = j.get('own_map') or {}; name = own.get('name')
    if not name: raise ValueError('mod.json has no own_map name')
    want = [p + name for p in PRE]
    if own.get('zones') != want: bad['files'].append('mod.json names %s' % own.get('zones'))
    bad['record'] = record_faults(own); bad['light'] = light_faults(folder)
    for z in j.get('zone_files') or []:
        if 'parts' in os.path.basename(z.get('file', '')).lower(): bad['parts'].append(z['file'])
    helpers = helper_names(E, F, name)
    for zone in want:
        p = '%s/map/%s.ff' % (folder, zone)
        if not os.path.isfile(p): bad['files'].append(zone + '.ff is missing'); continue
        b = open(p, 'rb').read(); q = W.parse(b); raw = W.raw_of(b, q, E.OODLE)
        f, n = loader_faults(zone, N.smz_admission(b, zone) + N.game_admission(b) + [k for k, v in W.verify(b)[0].items() if not v]); bad['loader'] += f; notes += n
        if zone == name: notes.append('main file holds %d MB and asks for %d MB' % (struct.unpack_from('<Q', b, 0x38)[0] >> 20, struct.unpack_from('<Q', b, 0xC0)[0] >> 20))
        for h, what in helpers.items():
            n = sum(raw.count(struct.pack('<Q', h | f)) for f in (0, 1 << 63))
            if n: bad['names'].append('%s: %s has the map name, %d times' % (zone, what, n))
        if zone == 'srv_' + name:
            s = [a['name'] & m for a in I.Zone(raw).assets if a['type'] == 'gscobj']
            bad['script'] = script_faults(s, N.xhash('scripts/mp/zm/maps/%s/%s.gsc' % (name, name)) & m)
    if any('srv_' in x and 'missing' in x for x in bad['files']): bad['script'].append('no server file to look at')
    return dict(name=name, folder=folder, verdict='FAIL' if any(bad.values()) else 'PASS', faults=bad, notes=notes, level='offline only, not played')


def main(argv):
    out = None
    if '--json' in argv: i = argv.index('--json'); out = argv[i + 1]; argv = argv[:i] + argv[i + 2:]
    if not argv: print(__doc__); return 2
    lib = reader(); rows = []
    for f in argv:
        f = f.replace('\\', '/').rstrip('/')
        try: r = check(f, lib)
        except Exception as e: r = dict(name=os.path.basename(f), folder=f, verdict='NOT READ', faults={'files': [repr(e)[:300]]})
        rows.append(r); print('%-9s %-20s %s' % (r['verdict'], r['name'], f), flush=True)
        for k, v in r['faults'].items():
            for x in v[:12]: print('            %-7s %s' % (k, x))
            if len(v) > 12: print('            %-7s and %d more' % (k, len(v) - 12))
        for x in r.get('notes', []): print('            note    ' + x)
    if out: json.dump(rows, open(out, 'w', encoding='utf-8'), indent=1)
    return 0 if all(r['verdict'] == 'PASS' for r in rows) else 1


if __name__ == '__main__': raise SystemExit(main(sys.argv[1:]))
