"""ownhost.py: a map goes into BO7 on a level of its own (no BO7 map under it), and out again. Files only; install.py does the writing, the backup and the undo.

What a level of its own needs besides the rooms (done by hand for Nacht and Toontown Central, both loaded in BO7 12-24 and 12-25):
  bw_own_level_<short>   the level (map/ five files, mod.json, pbg_exposure.txt) and two menu files that start it and give it its name and pictures
  the rooms and the walk net   loaded with the name of the level (zone_maps in their mod.json)
  the shared packs       the Mystery Box and the BO3 guns have to name the level too, else the box does not open there
  the script             start places and the plate where BO7 makes a zombie
The mod loader holds TWO levels of our own. A third one goes in only when one of the two goes off: that one keeps all its files, and swap_in() brings it back."""
import json
import os
import re

from . import env as V
from . import gate, install as I, menu, zones as Z
from .env import Stop

HOLDS, PACKS, MAPS_A_PACK = 2, 64, 4              # levels of our own at a time | zone packs that are on | map names in one pack: limits of the mod loader
SHARED = ('bw_box_bo3', 'bw_own_theater_guns_h', 'bw_own_theater_guns234')      # when no level of our own is there to copy from
LOADER = (4, 11)
CAP_AT = 0xC25C - 0x1000 + 0x400                    # Stock Mod Zones 4.51: "cmp edx, 64" where it counts the packs; the changed copy of 12-25 says 127
ROW = r'    \{ slot = \d+, key = "own_%s".*?\},\r?\n'


# ---- what is there -----------------------------------------------------------------------------------------------------
def _json(E, folder, new=None):
    rel = folder + '/mod.json'
    if new and rel in new:
        return json.loads(new[rel])
    return V.jread(os.path.join(E.mods, folder, 'mod.json'), {}) or {}


def levels(E, on=None):
    """[{folder, level, title, own, on}] of every level of our own in Kronos; own = the map's name in the script"""
    on = menu.switches(V.read(E.mods_json))['enabled'] if on is None else on
    out = []
    for f in sorted(os.listdir(E.mods)) if os.path.isdir(E.mods) else []:
        o = _json(E, f).get('own_map')
        if not isinstance(o, dict) or not o.get('name'):
            continue
        own, lua = None, os.path.join(E.mods, f, 'lua')
        for n in sorted(os.listdir(lua)) if os.path.isdir(lua) else []:
            m = re.search(r';bwown=(\w+);', V.read(os.path.join(lua, n)))
            own = own or m and m.group(1)
        out.append({'folder': f, 'level': o['name'], 'title': o.get('display_name') or o['name'], 'own': own, 'on': on.get(f, True) is not False,
                    'at': os.path.getmtime(os.path.join(E.mods, f, 'mod.json'))})
    return out


def of_map(E, name):
    return next((v for v in levels(E) if v['own'] == name), None)


def by_hand(E, name):
    """the level of this map that was not put in by this tool (Nacht, Toontown): it is never built over"""
    v = of_map(E, name)
    made = v and any(r.get('own') == v['level'] and any(f['path'].startswith(v['folder'] + '/') for f in r['files']) for r in I.receipts(E))
    return v if v and not made else None


def places(E):
    """how many zone packs the mod loader in this game takes; its file is only read"""
    try:
        with open(os.path.join(os.path.dirname(E.kronos), 'd3dcompiler_47.dll'), 'rb') as f:
            f.seek(CAP_AT)
            b = f.read(3)
    except OSError:
        return PACKS
    return b[2] if b[:2] == b'\x83\xfa' and PACKS <= b[2] <= 127 else PACKS


def loader(E):
    v = re.findall(r'\d+', str(_json(E, 'stock_mod_zones').get('version') or ''))[:2]
    return tuple(int(q) for q in v) >= LOADER


def host_of(text, name):
    """the BO7 map this map stood on before it had a level of its own"""
    a = text.find('\nbw_m_host()\n')
    m = a >= 0 and re.search(r'level[.]bw_own == "%s"\)\s*\{(.*?)\n    \}' % re.escape(name), text[a:text.find('\n}\n', a)], re.S)
    h = re.findall(r'return "(\w+)";', m.group(1)) if m else []
    return h[-1] if h else V.HOST


# ---- the script --------------------------------------------------------------------------------------------------------
def _tool(E, name):
    import importlib
    import sys
    for p in (os.path.join(E.tools, 'own_level'), E.tools):
        if p not in sys.path:
            sys.path.insert(0, p)
    return importlib.import_module(name)


KNOWN = (('bw_lvl_name', '    return "-";'), ('bw_lvl_set', '    bw_x_say("b_level"'), ('bw_lvl_start', '    if (level.bw_lvl_p.size == level.bw_kia_z)'))


def _span(t, fn):
    a = [m.start() for m in re.finditer(r'(?m)^%s\([^)\n]*\)\n\{' % fn, t)]
    if len(a) != 1:
        raise Stop('The own-maps script has %d functions %s; it is not the version this tool knows.' % (len(a), fn))
    return a[0], t.index('\n}\n', a[0])


def _block(t, fn, key):
    """span of the part of one map in one of the three functions, or None"""
    a, b = _span(t, fn)
    m = re.compile(r'    if \((?:own|level[.]bw_own|level[.]bw_lvl_mn) == "%s"\)\n    \{\n.*?\n    \}\n' % re.escape(key), re.S).search(t, a, b + 1)
    return m and m.span()


def script_out(t, name):
    """the script without the level of this map (it then plays on its BO7 map)"""
    if 'bw_lvl_on()' not in t:
        return t
    s = _block(t, 'bw_lvl_name', name)
    if not s:
        return t
    level = re.search(r'return "(\w+)"', t[s[0]:s[1]]).group(1)
    for fn, key in (('bw_lvl_start', level), ('bw_lvl_set', name), ('bw_lvl_name', name)):
        s = _block(t, fn, key)
        if not s:
            raise Stop('The level of %s in the script was changed by hand (%s). Nothing was changed.' % (name, fn))
        t = t[:s[0]] + t[s[1]:]
    return t


def script_in(E, t, name, row):
    """the script knows the level of this map. A map started on its BO7 map plays as before"""
    L = _tool(E, 'level_script')
    try:
        if 'bw_lvl_on()' not in t:
            return L.change(t, [name], {name: row})
        t = script_out(t, name)
        # the maker writes for a script that knows no level yet: let it do that on the text without the level part, then take this map's three pieces
        bare = t
        a, b = bare.index('\n// OWN LEVELS 1224'), bare.index('\nbw_m_host()\n')
        bare = bare[:a] + bare[b:]
        for q in ('    if (bw_lvl_on())\n    {\n        return level.bw_x_mn;\n    }\n', '\n    bw_lvl_set();', '    level thread bw_lvl_start();\n'):
            if bare.count(q) != 1:
                raise Stop('The own-maps script knows levels in a way this tool does not know (%s).' % q.strip()[:40])
            bare = bare.replace(q, '')
        new = L.change(bare, [name], {name: row})
        for fn, before in KNOWN:
            s = _block(new, fn, row['level'] if fn == 'bw_lvl_start' else name)
            a, b = _span(t, fn)
            k = t.index(before, a, b)
            t = t[:k] + new[s[0]:s[1]] + t[k:]
        return t
    except (SystemExit, ValueError, AttributeError, TypeError) as e:
        raise Stop('The level could not be written into the own-maps script: %s' % e) from None


# ---- packs, menu rows ----------------------------------------------------------------------------------------------------
def only_for(E, level):
    """packs that are loaded with this level and nothing else: rooms and walk net"""
    return [f for f in sorted(os.listdir(E.mods)) if os.path.isfile(os.path.join(E.mods, f, 'mod.ff')) and _json(E, f).get('zone_maps') == [level]]


def share(E, level, off, on, mine=()):
    """{rel: new mod.json} of the packs all levels share (box, guns): they name this level too; the names of levels that are off go out"""
    names = {v['level'] for v in levels(E)} - {level}
    out = {}
    for f in sorted(os.listdir(E.mods)):
        if f in mine or not os.path.isfile(os.path.join(E.mods, f, 'mod.ff')):
            continue
        j = _json(E, f)
        z = j.get('zone_maps')
        if not isinstance(z, list) or len(z) < 2 and f not in SHARED or on.get(f, True) is False:
            continue
        if f not in SHARED and not (set(z) & names):
            continue
        if f.startswith('bw_own_') and f not in SHARED and 'guns' not in f:      # rooms of a map that also stands on a BO7 map
            continue
        want = [m for m in z if m not in off and m != level] + [level]
        if len(want) > MAPS_A_PACK:
            raise Stop('The pack %s is loaded with %d maps already (%s) and the mod loader takes %d. Take one of those maps out first.' % (f, len(z), ', '.join(z), MAPS_A_PACK))
        if set(want) != set(z):
            out[f + '/mod.json'] = json.dumps(dict(j, zone_maps=want), indent=4)
    return out


def row_out(text, name):
    m = re.compile(ROW % re.escape(name), re.S).search(text)
    return (text[:m.start()] + text[m.end():], m.group()) if m else (text, None)


def row_in(E, text, row):
    """a menu row that was taken out comes back, with its old number when that is still free"""
    R = menu._rows_tool(E.tools)
    name = re.search(r'key = "own_(\w+)"', row).group(1)
    have = menu.rows(text, E.tools)
    if name in have:
        return text
    slot = int(re.search(r'slot = (\d+)', row).group(1))
    if slot in have.values():
        row = row.replace('slot = %d,' % slot, 'slot = %d,' % next(s for s in range(menu.ROOM) if s not in have.values()), 1)
    b, e = R.block_span(text)
    k = text.rindex('\n  }', b, e) + 1
    return text[:k] + row + text[k:]


def own_words(text, name):
    """the menu row says that the map stands on its own"""
    m = re.compile(ROW % re.escape(name), re.S).search(text)
    return text[:m.start()] + m.group().replace(' on its own stage, high above a BO7 map.', ' on a map of its own.') + text[m.end():] if m else text


def _rows_kept(E):
    return os.path.join(E.receipts, 'rows_off.json')


# ---- which one goes off ------------------------------------------------------------------------------------------------------
def make_room(E, level, on, pick):
    """-> the levels that have to go off so that this one fits. pick(text, [(key, name)]) -> key or None; without it the one put in last goes"""
    full = [v for v in levels(E, on) if v['on'] and v['level'] != level]
    off = []
    while len(full) >= HOLDS:
        if pick:
            k = pick('BO7 can hold two of your own maps at a time. Which one goes out for now? It keeps all its files, "Load this map" brings it back.',
                     [(v['level'], v['title']) for v in full])
            v = next((q for q in full if q['level'] == k), None)
            if not v:
                raise Stop('Nothing was changed.')
        else:
            v = max(full, key=lambda q: q['at'])
        full.remove(v)
        off.append(v)
    return off


def _off(E, off, text, script):
    """switches, menu text and kept rows for the levels that go off"""
    sw, kept = {}, {}
    for v in off:
        sw[v['folder']] = False
        sw.update({f: False for f in only_for(E, v['level'])})
        h = host_of(script, v['own']) if v['own'] else None
        on_bo7 = h and any({h, v['level']} <= set(_json(E, f).get('zone_maps') or ()) for f in Z.all_map_packs(E.mods))
        if v['own'] and not on_bo7:               # its rooms are for the level only: a start from the menu would give an empty BO7 map
            text, row = row_out(text, v['own'])
            if row:
                kept[v['own']] = row
    return sw, text, kept


def room(E, level, sw, new=()):
    """packs of all maps together; new = folders that come with the package"""
    on = dict(menu.switches(V.read(E.mods_json))['enabled'], **sw)
    n = {f for f in os.listdir(E.mods) if os.path.isfile(os.path.join(E.mods, f, 'mod.ff')) and on.get(f, True) is not False} | {f for f in new if on.get(f, True)}
    rows = []
    most = places(E)
    gate.row(rows, 'room', len(n) <= most, '%d of %d zone packs are switched on%s' % (len(n), most, '' if len(n) <= most else ': the mod loader leaves out what is over, so switch %d off first (gun packs you do not use, for example)' % (len(n) - most)))
    two = [v for v in levels(E, on) if v['on'] and v['level'] != level]
    gate.row(rows, 'room', len(two) < HOLDS, '%d of %d places for maps of our own are used' % (len(two) + 1, HOLDS))
    return rows


# ---- the plan of a new level -----------------------------------------------------------------------------------------------
def plan(E, name, title, r, walk, dirs, floor, texts, images, script, pick=None):
    """Everything the package needs so that the map stands on its own level. r = report of ownlevel.add, walk = of walkway.add.
    dirs = {folder: source} of the rooms, floor = its old floor pack (that one stays with the BO7 map), texts/images = what is in the package already.
    -> dict(level, texts, images, dirs, switches, script, off, kept)"""
    level, row = r['own_name'], dict(r['row'][name])
    hand = by_hand(E, name)
    if hand:
        raise Stop('%s has a level that was put in by hand (%s). It is not built over.' % (title, hand['folder']))
    if not loader(E):
        raise Stop('The mod loader (stock_mod_zones) in Kronos is too old for a map of its own; it needs %d.%d or newer.' % LOADER)
    text = lambda rel: texts[rel] if rel in texts else V.read(I._at(E.mods, rel))
    on = menu.switches(V.read(E.mods_json))['enabled']
    out = {'level': level, 'texts': {}, 'images': {}, 'dirs': {}, 'switches': {}}
    script = script_in(E, script, name, row)
    inner = re.sub('[^A-Z0-9]', '', name.upper())              # One-Click writes the file name as the title that comes up at the start
    script = script.replace('level.bw_m_title = "%s";' % inner, 'level.bw_m_title = "%s";' % re.sub(r'[^\w .\'-]', '', title).upper())
    out['script'] = script
    host = host_of(script, name)
    # the level and its two menu files
    mod = 'bw_own_level_' + re.sub('[^a-z0-9_]+', '_', row['short'].lower())
    src = os.path.join(r['folder'], 'level')
    for d, _s, fs in os.walk(src):
        for f in fs:
            p = os.path.join(d, f)
            out['images']['%s/%s' % (mod, os.path.relpath(p, src).replace(os.sep, '/'))] = p
    if not {mod + '/mod.json', mod + '/pbg_exposure.txt', '%s/map/%s.ff' % (mod, level)} <= set(out['images']):
        raise Stop('The level of %s is not complete: %s' % (title, src))
    pics = ('bw_own_%s_card' % name, 'bw_own_%s_loading' % name)
    try:
        for f, t in _tool(E, 'level_lua').make(name, row, host, pics).items():
            out['texts']['%s/lua/%s' % (mod, f)] = menu.lua_check(t, E.tools, f)
    except (SystemExit, KeyError) as e:
        raise Stop('The menu files of the level could not be made: %s' % e) from None
    pic = lambda q: 'blackwing_own_maps/images/%s.png' % q
    out['no_pictures'] = [q for q in pics if pic(q) not in images and not os.path.isfile(I._at(E.mods, pic(q)))]
    # rooms: a pack that is in the game keeps the BO7 map it was on, a new one is only for the level
    for f, p in dirs.items():
        if f == floor:
            continue
        j = V.jread(os.path.join(p, 'mod.json')) or {}
        z = [m for m in j.get('zone_maps') or [] if m != level] if V.within(p, E.mods) else []
        if len(z) >= MAPS_A_PACK:
            raise Stop('The pack %s is loaded with %d maps already.' % (f, len(z)))
        if j.get('zone_maps') != z + [level]:
            out['texts'][f + '/mod.json'] = json.dumps(dict(j, zone_maps=z + [level]), indent=4)
        if not V.within(p, E.mods):
            out['dirs'][f] = p
        out['switches'][f] = True
    if walk and walk.get('ok'):
        out['dirs'][walk['switch']] = walk['folder']
        out['switches'][walk['switch']] = True
    out['switches'][mod] = True
    # the two places, the menu, box and guns
    off = make_room(E, level, on, pick)
    sw, t, out['kept'] = _off(E, off, text(I.MENU), script)
    t = own_words(t, name)
    if t != V.read(I._at(E.mods, I.MENU)):
        out['texts'][I.MENU] = menu.lua_check(t, E.tools, I.MENU)
    out['switches'].update(sw)
    out['texts'].update(share(E, level, {v['level'] for v in levels(E, on) if not v['on']} | {v['level'] for v in off}, on, set(dirs)))
    for f in I.OWN_MOD, 'blackwing_menu', 'stock_mod_zones':
        out['switches'][f] = True
    out['switches'] = {k: v for k, v in out['switches'].items() if on.get(k) is not v}
    out['off'] = [v['title'] for v in off]
    out['mod'] = mod
    return out


def packs(E, p, dirs):
    """the packs that are loaded on the new level when this plan is in Kronos (for the count of rooms and model points)"""
    on = dict(menu.switches(V.read(E.mods_json))['enabled'], **p['switches'])
    have = {}
    for f in set(os.listdir(E.mods)) | set(p['dirs']):
        src = p['dirs'].get(f) or dirs.get(f) or os.path.join(E.mods, f)
        q = Z.pack(src) if on.get(f, True) else None
        if q:
            z = _json(E, f, p['texts']).get('zone_maps') if f + '/mod.json' in p['texts'] else q['maps']
            if not z or p['level'] in z:
                have[f] = dict(q, folder=f, maps=z)
    return list(have.values())


# ---- change which map is in ----------------------------------------------------------------------------------------------------
def swap_in(E, name, confirm, pick=None, log=print, work=None):
    """a map that is in Kronos with its level switched off comes back; when both places are taken, one other goes off. Same backup and undo as an install"""
    from . import convert as C
    I.closed(E)
    v = of_map(E, name)
    if not v:
        raise Stop('%s has no level of its own in Kronos.' % C.TITLES.get(name, name))
    if v['on']:
        log('%s is loaded already.' % v['title'])
        return {}
    on = menu.switches(V.read(E.mods_json))['enabled']
    off = make_room(E, v['level'], on, pick)
    script = V.read(E.script)
    sw, t, kept = _off(E, off, V.read(E.menu), script)
    row = (V.jread(_rows_kept(E), {}) or {}).get(name)
    if name not in menu.rows(t, E.tools):
        if not row:
            raise Stop('The menu row of %s is not there and was not kept by this tool. Put the map in again with its package.' % v['title'])
        t = row_in(E, t, row)
    texts = {I.MENU: menu.lua_check(t, E.tools, I.MENU)} if t != V.read(E.menu) else {}
    texts.update(share(E, v['level'], {q['level'] for q in levels(E, on) if not q['on'] and q is not v and q['level'] != v['level']} | {q['level'] for q in off}, on))
    sw.update({f: True for f in [v['folder'], *only_for(E, v['level'])]})
    sw = {k: x for k, x in sw.items() if on.get(k) is not x}
    rows = room(E, v['level'], sw)
    rows += gate.memory(E, sw, {})[0]
    bad = [q['text'] for q in rows if q['must'] and not q['ok']]
    if bad:
        raise Stop('It does not fit: ' + ' | '.join(bad))
    dst = os.path.join(work or os.path.join(E.receipts, 'swaps'), 'swap_%s_%s' % (V.stamp(), name))
    I.make(E, name, v['title'], dst, texts, {}, {}, sw, rows, host=v['level'], own=v['level'], kept=kept)
    return I.install(E, dst, confirm, log)
