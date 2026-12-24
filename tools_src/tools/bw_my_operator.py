"""My operator: every hero of the OPERATORS page wears an own body, in the match and on the home screen. The part without a window.

    py -3.12 bw_my_operator.py                  who is picked, which pack holds him, is he in the game
    py -3.12 bw_my_operator.py plan [hero]      what bringing him in would change (changes nothing)
    py -3.12 bw_my_operator.py setup            once: the new character packs and the scripts   (a person types yes)
    py -3.12 bw_my_operator.py bring [hero]     his pack in                                     (a person types yes)
    py -3.12 bw_my_operator.py undo             the last change of this tool taken back         (a person types yes)

The heroes live in twelve packs (pack 01 with 82, the others with about 58). The game takes at most 14 model packs on one map (kronos_merge_core), so not all of them go in at
once: the pack of the hero you play goes in, for the menus and for every map; pack 01 (the zombies wear it) stays in when there is room.
Every write needs BO7 and the Kronos launcher closed, keeps a checked copy of what it changes, and puts it back when a step fails. When the
PC stops in the middle, the receipt says so, and the next setup or undo first puts the old files back (recover).
"In the game" means the files are there and switched on. Whether he really stands there is only known after a match (last_seen)."""
import contextlib
import copy
import hashlib
import json
import os
import re
import shutil
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
import bw_operator_scripts as S  # noqa: E402
import kronos_merge_core as K  # noqa: E402

PACK = re.compile(r'bw_own_chars_\d\d$')
FORMAT = 'blackwing_my_operator/1'
MAPS = ['zm_sat_firefly', 'zm_sat_ruby', 'zm_sat_mantis', 'zm_sat_scarab']         # Stock Mod Zones takes at most four names
MAP_NAMES = {'zm_sat_firefly': 'Ashes', 'zm_sat_ruby': 'Astra Malorum', 'zm_sat_mantis': 'Paradox Junction', 'zm_sat_scarab': 'Rex Infernus', 'zm_sat_locust': 'Totenreich', 'zm_sat_hornet': 'Kowakujo', 'every map': 'every map'}
ALL_MAPS = MAPS + ['zm_sat_locust', 'zm_sat_hornet']                               # our own maps may stand on any of these six: a pack for the zombies takes the four that matter
ZOMBIES = 'bw_own_chars_01'                                                        # the characters the zombies wear are in this one
MENU, GSC = 'mods/blackwing_menu/lua/blackwing_operators_post.lua', 'zm_blackwing_heroes.gsc'
LUA_DIR = 'mods/blackwing_menu/lua/'
FACE = 'mods/bw_hero_face/lua/bw_hero_face_post.lua'
GRID = 'mods/blackwing_menu/lua/blackwing_operators_grid_post.lua'
STAMP = 'blackwing_pack.json'                                                      # in a pack: which build it is
Stop = K.Stop


class Opened(Stop):
    """BO7 or the launcher was opened while files were written: nothing more is touched until it is closed"""


def open_now():
    """kronos_merge_core.game_open() without a second program: asked before every file, and every few seconds while a match runs"""
    if os.name != 'nt':
        return ''
    try:
        import ctypes
        from ctypes import wintypes as w

        class PE(ctypes.Structure):
            _fields_ = [('dwSize', w.DWORD), ('cntUsage', w.DWORD), ('pid', w.DWORD), ('heap', ctypes.c_size_t), ('module', w.DWORD), ('threads', w.DWORD), ('parent', w.DWORD),
                        ('prio', w.LONG), ('flags', w.DWORD), ('exe', w.WCHAR * 260)]
        k = ctypes.WinDLL('kernel32', use_last_error=True)                         # its own copy: other parts of the program set other argtypes on windll
        k.CreateToolhelp32Snapshot.restype, k.CreateToolhelp32Snapshot.argtypes = w.HANDLE, [w.DWORD, w.DWORD]
        k.Process32FirstW.argtypes = k.Process32NextW.argtypes = [w.HANDLE, ctypes.POINTER(PE)]
        k.CloseHandle.argtypes = [w.HANDLE]
        s = k.CreateToolhelp32Snapshot(2, 0)
        if s in (None, 0, ctypes.c_void_p(-1).value):
            return K.game_open()
        try:
            e, names = PE(), []
            e.dwSize = ctypes.sizeof(PE)
            ok = k.Process32FirstW(s, ctypes.byref(e))
            while ok:
                names.append(e.exe.lower())
                ok = k.Process32NextW(s, ctypes.byref(e))
        finally:
            k.CloseHandle(s)
        if len(names) < 5:                                                         # no Windows runs so little: the list is not real
            return K.game_open()
        if any(n.startswith('cod25') or n == 'cod.exe' for n in names):
            return 'BO7'
        return 'the Kronos launcher' if any(n.startswith('kronoslauncher') for n in names) else ''
    except Exception:  # noqa: BLE001 - then the slow way
        return K.game_open()


def still_closed(game):
    name = game.running()
    if name:
        raise Opened('%s was opened in the middle. Close it and press the button again: then the change is put right first' % (name[:1].upper() + name[1:]))


def store():
    """the folder with the finished packs (their folders and packs.json)"""
    import bw_paths
    return bw_paths.get('character_packs') or 'F:/Blackwing_Projects/CharacterPacks'


def sha(p):
    return K.sha(p) if os.path.isfile(p) else None


def _sha(b):
    return hashlib.sha256(b).hexdigest()


def _json(p):
    try:
        d = K.read_json(p)
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError, RecursionError):
        return {}


def _text(p):
    try:
        with open(p, encoding='utf-8', newline='') as f:
            return f.read()
    except (OSError, ValueError):                                                  # ValueError: cut off in the middle of a letter
        return ''


def _and(names):
    return ' and '.join([', '.join(names[:-1])] * (len(names) > 1) + names[-1:])


# ------------------------------------------------------------------------------------------------ the packs
def mod_json(pack, n, menus):
    """the settings of a pack. menus True: for the menus and every map, a list: only for these maps (four at most), False: for the usual four"""
    where = list(menus or MAPS) if menus is not True else []
    j = {'name': 'BLACKWING CHARACTERS %s (%d heroes)' % (pack[-2:], n), 'author': 'Blackwing', 'version': '2', 'type': 'script', 'requires': ['stock_mod_zones'], 'zone_load': 'per_map'}
    if where:
        j['zone_maps'] = where
    j['description'] = ('%d Blackwing heroes with their own bodies, for the OPERATORS page and for the zombies. Stock Mod Zones loads its mod.ff %s. Looks only: no '
                        'collision. The Blackwing Character Studio (My operator) switches it.' % (n, 'on ' + _and([MAP_NAMES.get(m, m) for m in where]) if where else 'in the menus and on every map'))
    return (json.dumps(j, indent=4, ensure_ascii=False) + '\n').encode('utf-8')


def rows_of(folder):
    """[(hero, model, name)] a pack folder holds"""
    out = []
    for c in _json(os.path.join(folder, 'characters.json')).get('characters') or []:
        if isinstance(c, dict) and isinstance(c.get('idx'), int) and S.MODEL.match(str(c.get('model'))):
            out.append((c['idx'], c['model'], str(c.get('name') or c['model'])))
    return out


def packs(game):
    """{pack: {'on', 'new', 'menus', 'rows', 'points'}} of the numbered packs; 'new' = the build this tool works with"""
    sw, out = game.switches(), {}
    for d in game.folders():
        p = os.path.join(game.mods, d)
        if not PACK.match(d) or not os.path.isfile(os.path.join(p, 'mod.ff')):
            continue
        st = _json(os.path.join(p, STAMP))
        rows = rows_of(p)
        new = bool(rows) and st.get('format') == 'blackwing_character_pack/2' and st.get('bytes') == os.path.getsize(os.path.join(p, 'mod.ff')) and \
            os.path.isfile(os.path.join(p, 'lua', S.list_name(d)))
        j = _json(os.path.join(p, 'mod.json'))
        out[d] = {'on': game.on(d, sw), 'new': new, 'menus': 'zone_maps' not in j, 'maps': [str(m) for m in j.get('zone_maps') or []], 'rows': rows, 'points': K.points(p) or 0}
    return out


def others(game):
    """character packs that repeat models of the numbered packs (single downloads, first tries): never on together with them"""
    return [d for d in game.folders() if not PACK.match(d) and str(_json(os.path.join(game.mods, d, 'characters.json')).get('format', '')).startswith('blackwing_own_characters')]


def entry(game):
    """the saved pick as it stands in Kronos' own file on this PC (bo6/picks.json), '' without one"""
    v = _json(os.path.join(game.kronos, 'bo6', 'picks.json')).get('values')
    m = re.search(r'(?:^|(?<=;))bwhero=[^;]*', str(v.get('picks') or '')) if isinstance(v, dict) else None
    return m.group(0) if m else ''


def picked(game):
    """(hero number, body) of the saved pick, (0, '') when nothing is picked"""
    f = entry(game)[7:].split('.')
    if len(f) < 4 or not f[0].isdigit():
        return 0, ''
    return int(f[0]), '' if f[3] == '-' else f[3]


def look_of(game):
    """the hero whose look the saved pick wears. An outfit can be the look of another hero: found by its name, like O.lookFor in the menu"""
    f = entry(game)[7:].split('.')
    hero = picked(game)[0]
    n = int(f[4]) if len(f) > 4 and f[4].isdigit() else 0
    if not hero or not n:
        return hero
    t = _text(os.path.join(game.kronos, LUA_DIR + 'blackwing_hero_extras_data_post.lua')).split('local OUTFITS = {', 1)[-1]
    m = re.search(r'^\s*\[%d\] = \{((?:\s*"[^"]*"\s*,?)+)\}' % hero, t, re.M)
    names = re.findall(r'"([^"]*)"', m.group(1)) if m else []
    if n >= len(names):
        return hero
    import bw_characters as C
    who = {}
    for i, h in C._heroes().items():
        who.setdefault(str((h.get('row') or {}).get('name') or '').upper(), i)
    return next((who[names[n].upper() + x] for x in ('', ' (2005)', ' (2017)') if who.get(names[n].upper() + x)), hero)


def new_entry(game, hero, body, grp=0):
    """the pick the way the OPERATORS page saves it; the computer teammates' picks behind it stay"""
    return 'bwhero=' + '.'.join([str(int(hero)), str(int(grp)), '-', body, '0', '-'] + (entry(game).split('.')[6:] or ['-'] * 5))


def set_entry(game, new):
    """only Kronos' own file on this PC, no account; every other entry stays. -> True when it was written. No file yet (no match played yet) = nothing"""
    p = os.path.join(game.kronos, 'bo6', 'picks.json')
    j, old = _json(p), entry(game)
    v = j.get('values')
    if not isinstance(v, dict) or not isinstance(v.get('picks'), str) or new == old or not re.match(r'(bwhero=[A-Za-z0-9_.\-]+)?$', new):
        return False
    s = v['picks']
    i = s.index(old) if old else 0
    v['picks'] = s[:i] + new + s[i + len(old) + (0 if new else 1):] if old else s.rstrip(';') + ';' + new + ';'
    game.closed()
    keep = os.path.join(os.path.dirname(game.keep), 'my_operator')
    os.makedirs(keep, exist_ok=True)
    shutil.copy2(p, os.path.join(keep, 'picks.json.' + K.new_id(keep)))
    K.write_atomic(p, json.dumps(j, indent=4, ensure_ascii=False).encode('utf-8'))
    return True


def nice(name):
    """DARTH MAUL (BATTLEFRONT II 2017) -> Darth Maul (Battlefront II 2017)"""
    small = {'Ii': 'II', 'Iii': 'III', 'Iv': 'IV', 'Vi': 'VI', 'Swtor': 'SWTOR', 'Lego': 'LEGO', 'Kotor': 'KOTOR', 'Bf2': 'BF2', 'Of': 'of', 'The': 'the', 'And': 'and', 'At': 'AT', 'Tie': 'TIE'}
    t = re.sub(r"[A-Za-z]+(?:'[A-Za-z]+)?", lambda m: small.get(m.group(0).capitalize(), m.group(0).capitalize()), str(name))
    return t[:1].upper() + t[1:]


def people(game):
    """[{'idx', 'name', 'era', 'grp', 'pack' or None, 'model', 'on', 'picture'}]: everybody on the OPERATORS page"""
    import bw_characters as C
    ps, sw, has = packs(game), game.switches(), {}
    for p in ps:
        for c in _json(os.path.join(game.mods, p, 'characters.json')).get('characters') or []:
            has.setdefault(c.get('idx'), (p, c.get('model'), str(c.get('era') or '')))
    out, pics = [], os.path.join(game.mods, 'blackwing_menu', 'images')
    for i, h in C._heroes().items():
        r = h.get('row') or {}
        if not i:
            continue
        p, model, era = has.get(i, (None, '', ''))
        img = os.path.join(pics, str(r.get('img') or '-') + '.png')
        out.append({'idx': i, 'name': nice(r.get('name') or i), 'era': nice(era) if p else 'Wear a BO7 look', 'grp': int(r.get('grp') or 0), 'pack': p, 'model': model,
                    'on': bool(p and game.on(p, sw)), 'picture': img if os.path.isfile(img) else None})
    return out


def _in_it(rows):
    """'Kira, Rex and 3 more' of a pack"""
    n = [nice(name) for _i, _m, name in rows]
    return _and(n[:3] + (['%d more' % (len(n) - 3)] if n[3:] else [])) or 'nobody'


def pack_of(ps, hero, body=''):
    """the pack that holds this body, else the one of this hero. An outfit wears the body of another hero, so the body counts first"""
    for p, i in ps.items():
        if body and any(m == body for _i, m, _n in i['rows']):
            return p
    return next((p for p, i in ps.items() if any(h == hero for h, _m, _n in i['rows'])), None)


def want_of(game, ps):
    """(hero, body, pack, row) of the saved pick: row = (hero, model, name) of the look he wears; pack and row None without an own body"""
    hero, body = picked(game)
    for who, b in ([(hero, body)] if body else []) + [(look_of(game), ''), (hero, '')]:
        pack = pack_of(ps, who, b) if hero else None
        row = next((r for r in ps[pack]['rows'] if (r[1] == b if b else r[0] == who)), None) if pack else None
        if row:
            return hero, body, pack, row
    return hero, body, None, None


# ------------------------------------------------------------------------------------------------ the scripts
def in_bundle(game, source):
    """is the whole hero script in the file the game loads? The bundler only turns the #using lines into notes"""
    head, d = '// ======== source: %s ========' % GSC, os.path.join(game.mods, 'blackwing_menu', 'scripts')
    code = lambda t: [x.strip() for x in t.replace('\r\n', '\n').split('\n') if x.strip() and not x.strip().startswith(('#using', '// (#using', '#namespace'))]
    for n in sorted(os.listdir(d)) if os.path.isdir(d) else []:
        t = _text(os.path.join(d, n)).replace('\r\n', '\n') if n.endswith('.gsc') else ''
        if head in t:
            return code(t.split(head, 1)[1].split('\n// ======== source: ')[0]) == code(source)
        if n == GSC:
            return code(t) == code(source)
    return False


def scripts(game):
    """[(relative path, now, should be)] of the script files that are not the newest. Stop when one was altered by hand"""
    out = []
    old = _text(os.path.join(game.kronos, MENU))
    if not old:
        raise Stop('The mod blackwing_menu is not in this Kronos folder.')
    gsc = _text(os.path.join(game.mods, 'blackwing_menu', 'gsc_src', GSC))
    try:
        new, gnew = S.menu(old), S.heroes(gsc)
        index = S.index_lua({p: [(i, m) for i, m, _n in r['rows']] for p, r in packs(game).items() if r['rows']})
    except ValueError as e:
        raise Stop('The scripts in the game are not the ones this tool knows (%s). Nothing was changed.' % e)
    face, grid = (_text(os.path.join(game.kronos, p)) for p in (FACE, GRID))
    for rel, now, want in ((MENU, old, new), (FACE, face, S.face(face) or face), (GRID, grid, S.grid(grid) or grid), (LUA_DIR + S.INDEX, _text(os.path.join(game.kronos, LUA_DIR + S.INDEX)), index),
                           (LUA_DIR + S.HOME, _text(os.path.join(game.kronos, LUA_DIR + S.HOME)), S.home()), ('gsc', gsc, gnew)):
        if now != want or rel == 'gsc' and not in_bundle(game, want):
            out.append((rel, now, want))
    import bw_new_characters as N
    return out + N.rows(game)


def set_up(game):
    """is the one-time part done? -> [] or what is missing"""
    ps, out, voices = packs(game), [], 0
    c = cut_off(game)
    if c:
        out.append('a change is not finished: ' + c['title'])
    try:
        want = new_packs()
        old, gone = [p for p in old_packs(game, ps, want) if p in ps], [p for p in want if p not in ps]
        n = len(want)
        import bw_hero_voices as V
        voices = len(V.state(game)['files'])                                       # only with the packs: without them the button leaves the operators alone
    except Stop:                                                                   # no finished packs on this PC: only what the packs say themselves
        old, n = [p for p, i in ps.items() if not i['new']], 9                     # nine = the least there ever was
        gone = range(9 - len(ps))
    if gone:
        out.append('%d of %d character packs are in the mods folder' % (n - len(gone), n))
    if old:
        out.append('%d packs are the ones from before' % len(old))
    try:
        n = len(scripts(game))
        if n:
            out.append('%d script files are the ones from before' % n)
    except Stop as e:
        out.append(str(e))
    if voices:
        out.append("%d files of the heroes' own voices are not in" % voices)
    return out


def old_packs(game, have, want):
    """the packs that are missing, damaged, or another build than the finished one"""
    return [p for p in want if p not in have or not have[p]['new'] or _json(os.path.join(game.mods, p, STAMP)).get('mod_ff') != want[p].get('mod.ff') or
            STAMP in want[p] and sha(os.path.join(game.mods, p, STAMP)) != want[p][STAMP]]


# ------------------------------------------------------------------------------------------------ what would fit
def _after(game, live, own, on, off):
    """the limits with these packs on ({pack: True = menus and every map, or its maps}) and those off"""
    sw, use = dict(game.switches()), copy.copy(live)
    sw.update({p: False for p in off})
    for p, menus in on.items():
        sw[p] = True
        use[p.lower()] = dict(live[p.lower()], maps=[] if menus is True else list(menus))
    return K.load_after([], game, sw, use, own)


def _full(a, was, only=None):
    """'' or why it is too much (only = look at this map). What is over the limit already may stay, but not grow"""
    for m, (p, z) in sorted(a['maps'].items()):
        if only and m not in (only, 'every map'):
            continue
        p0, z0 = was['maps'].get(m, (0, 0))
        if z > K.ZONES and z > z0:
            return '%s would get %d model packs, the most is %d' % (MAP_NAMES.get(m, m), z, K.ZONES)
        if p > K.POINTS and p > p0:
            return '%s would get %s model points, the most is %s' % (MAP_NAMES.get(m, m), format(p, ','), format(K.POINTS, ','))
    return ''


def _where(game, live, ps, dup):
    """the Zombies maps, those with most of the player's own packs first, and how many each has"""
    sw, n = game.switches(), dict.fromkeys(ALL_MAPS, 0)
    for f in live.values():
        if f['zone'] and f['folder'] not in ps and f['folder'] not in dup and game.on(f['folder'], sw):
            for m in f['maps']:
                n[m] = n.get(m, 0) + 1
    return sorted(ALL_MAPS, key=lambda m: -n[m]), n


def plan(game, hero=None, also=(), zombies=True):
    """what bringing a hero in means. hero None = the saved pick.
    -> {'hero', 'name', 'pack', 'on': {pack: True or its maps}, 'off': [...], 'zombies': bool, 'gaps': [maps where the zombies keep BO7 bodies], 'left_out': {pack of also that fits nowhere: why},
    'notes': [...], 'change': bool, 'maps': {...}}"""
    game.ready()
    ps, asked = packs(game), [hero, list(also), zombies]
    if hero is None:
        hero, _body, pack, row = want_of(game, ps)
        if not hero:
            raise Stop('No hero is picked yet. Pick one on the OPERATORS page in the game, or choose one here.')
    else:
        pack = pack_of(ps, hero)
        row = next((r for r in ps[pack]['rows'] if r[0] == hero), None) if pack else None
    if not row:
        raise Stop('This hero has no own body yet and wears a BO7 look.')
    _i, model, name = row
    if set_up(game):
        raise Stop('First "Get all operators ready" (once).')
    if needs(game):
        raise Stop('%s is switched off. Switch it on in the Kronos Library first.' % ' and '.join(needs(game)))
    live = {d.lower(): game.facts(d) for d in game.folders()}
    own, was, dup = K.custom_scripts(game), None, others(game)
    was = K.load_after([], game, game.switches(), live, own)
    nine = list(ps)
    on, notes = {pack: True}, []
    off = lambda: [p for p in nine + dup if p not in on]
    why = _full(_after(game, live, own, on, off()), was)
    if why:
        raise Stop('%s does not fit: %s. Switch another map or gun pack off first.' % (name, why))
    order, used = _where(game, live, ps, dup)
    gaps, left_out = [], {}
    for p in ([ZOMBIES] if zombies else []) + [q for q in also if q in ps]:
        if p in on:
            continue
        good, no = [], []
        for m in order:                                                            # a full map is left out, the others keep the pack
            on[p] = good + [m]
            why = _full(_after(game, live, own, on, off()), was, m)
            if why:
                no.append((m, why))
            elif len(good) < 4:
                good = on[p]
        no = [(m, why) for m, why in no if used[m] or not good]
        if good:
            on[p] = sorted(good, key=ALL_MAPS.index)
        else:
            del on[p]
        if p == ZOMBIES:
            gaps = [m for m, _w in no] if good else list(ALL_MAPS)
        elif not good:
            left_out[p] = no[0][1]
        if no:
            names = _and([MAP_NAMES[m] for m, _w in no])
            notes.append(('The zombies wear BO7 bodies %s as long as this hero is in: ' % ('on ' + names if good else 'everywhere') if p == ZOMBIES else 'Pack %s stays off%s (%s in it): ' % (p[-2:], ' on ' + names if good else '', _in_it(ps[p]['rows']))) + no[0][1] + '.')
    sw = game.switches()
    now = lambda p: True if ps[p]['menus'] else sorted(ps[p]['maps'])
    change = any(not game.on(p, sw) or now(p) != (m if m is True else sorted(m)) for p, m in on.items()) or any(game.on(p, sw) for p in off())
    return {'asked': asked, 'hero': hero, 'name': nice(name), 'model': model, 'pack': pack, 'on': on, 'off': [p for p in off() if game.on(p, sw)], 'zombies': ZOMBIES in on, 'gaps': gaps, 'left_out': left_out, 'notes': notes, 'change': change,
            'maps': _after(game, live, own, on, off())['maps']}


# ------------------------------------------------------------------------------------------------ writing, with a way back
def keep_of(game):
    return os.path.join(os.path.dirname(game.keep), 'my_operator')


@contextlib.contextmanager
def alone(game):
    """one window or command line at a time"""
    game.ready()
    game.closed()
    with only(game, 'busy.lock', 'Another window is changing the game folder right now. Wait until it is done.'):
        yield


@contextlib.contextmanager
def only(game, name, else_say):
    """Windows lets go of the lock by itself when a program ends"""
    import msvcrt
    os.makedirs(keep_of(game), exist_ok=True)
    with open(os.path.join(keep_of(game), name), 'a+b') as f:
        f.seek(0)
        try:
            msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError:
            raise Stop(else_say) from None
        try:
            yield
        finally:
            f.seek(0)
            msvcrt.locking(f.fileno(), msvcrt.LK_UNLCK, 1)


class Job:
    """a set of files (relative to kronos) and switches: all of it or nothing, with a receipt"""

    def __init__(self, game, title, log=print):
        self.g, self.log = game, log
        game.ready()
        game.closed()
        self.keep = keep_of(game)
        os.makedirs(self.keep, exist_ok=True)
        self.id = K.new_id(self.keep)
        self.box = os.path.join(self.keep, self.id)
        os.makedirs(self.box)
        self.rec = {'format': FORMAT, 'id': self.id, 'when': time.strftime('%Y-%m-%d %H:%M:%S'), 'title': title, 'state': 'started', 'files': {}, 'switched': {}, 'gsc': None, 'dirs': []}
        self.save()

    def save(self):
        K.write_atomic(os.path.join(self.box, 'receipt.json'), json.dumps(self.rec, indent=1, ensure_ascii=False).encode('utf-8'))

    def file(self, rel, src=None, data=None):
        """one file: a checked copy of the old one first, then the new one"""
        still_closed(self.g)
        to = os.path.join(self.g.kronos, rel)
        was = sha(to)
        want = _sha(data) if src is None else sha(src)
        if was == want:
            return
        if was:
            K._copy(to, os.path.join(self.box, 'before', rel))
        self.rec['files'][rel] = {'before': was, 'after': want}
        self.folders(rel)
        self.save()
        write(to, src, data)
        if sha(to) != want:
            raise Stop('%s did not arrive whole' % rel)

    def folders(self, rel):
        """the receipt knows which folders this change makes: only those go away again"""
        d = os.path.dirname(rel)
        while d and d not in self.rec['dirs'] and not os.path.isdir(os.path.join(self.g.kronos, d)):
            self.rec['dirs'].append(d)
            d = os.path.dirname(d)

    def many(self, rows, seen=None):
        """many small files [(place, source, sha)]: the receipt knows all of them before the first one is written. seen {place: sha or None} = what stood there when
        this was worked out: a file that somebody else put there since stays"""
        still_closed(self.g)
        todo = []

        def other(rel, was):
            try:
                now = sha(os.path.join(self.g.kronos, rel))
            except OSError:
                now = '?'
            if seen is None or now == was:
                return False
            self.log('%s was put there by something else just now, so it stays.' % rel)
            return True
        for rel, src, want in rows:
            if seen is not None and other(rel, seen.get(rel)):
                continue
            was = sha(os.path.join(self.g.kronos, rel))
            if was == want:
                continue
            if sha(src) != want:
                raise Stop('%s is damaged' % src)
            if was:
                K._copy(os.path.join(self.g.kronos, rel), os.path.join(self.box, 'before', rel))
            self.rec['files'][rel] = {'before': was, 'after': want}
            self.folders(rel)
            todo.append((rel, src, want))
        self.save()
        for rel, src, want in todo:
            still_closed(self.g)
            to = os.path.join(self.g.kronos, rel)
            if seen is not None and other(rel, self.rec['files'][rel]['before']):
                del self.rec['files'][rel]
                self.save()
                continue
            drop_cache(to, self.box)
            write(to, src)
            if sha(to) != want:
                raise Stop('%s did not arrive whole' % rel)

    def out(self, rel):
        """a file that no longer belongs there: into the backup, checked, then away"""
        still_closed(self.g)
        to = os.path.join(self.g.kronos, rel)
        was = sha(to)
        K._copy(to, os.path.join(self.box, 'before', rel))
        self.rec['files'][rel] = {'before': was, 'after': None}
        self.save()
        os.remove(to)

    def switch(self, want):
        still_closed(self.g)
        sw = self.g.switches()
        for k, v in want.items():                                                  # the receipt first: it must know what a cut-off step did
            self.rec['switched'][k] = [self.rec['switched'].get(k, [sw.get(k)])[0], v]
        self.save()
        self.g.switch(want)

    def pick(self, new):
        """the saved pick; a file the game writes too, so it never stops a job"""
        old = entry(self.g)
        self.rec['pick'] = [old, new]
        self.save()
        try:
            ok = set_entry(self.g, new)
        except OSError:
            ok = False
            half_files(self.g, [PICKS], self.box)
        if not ok:
            self.rec['pick'] = None
            self.save()
        return ok

    def done(self):
        self.rec['state'] = 'in'
        self.save()
        return self.rec

    def failed(self, e):
        kind = Opened if isinstance(e, Opened) else Stop                           # BO7 may be closed again by now: the one button then goes on by itself
        name, e = self.g.running(), str(e) or type(e).__name__
        self.rec['error'] = e[:400]
        if name:                                                                   # the receipt stays "started": the next press puts the old files back first
            self.save()
            self.log('%s is open: nothing more is written.' % name)
            still_closed(self.g)
        self.log('Something went wrong. Putting everything back.')
        left = put_back(self.g, self.rec, self.box, self.log, mine=True)
        self.rec['state'] = 'broken' if left else 'put back'
        self.save()
        if left:
            raise Stop('It failed (%s), and these could not be put back: %s. Do not start BO7. Press the button again to repair it. The old files are in %s' % (e, ', '.join(left), self.box))
        raise kind('%s. Everything is back as it was.' % e.rstrip('.'))


def write(to, src=None, data=None):
    """a file with a second name (cod25/kmod_*.ff) is written in place, so both names keep the same content; every other one is replaced whole"""
    os.makedirs(os.path.dirname(to), exist_ok=True)
    if src is not None and os.path.isfile(to) and os.stat(to).st_nlink > 1:
        return K._over(src, to)
    if src is None:
        return K.write_atomic(to, data)
    t = to + '.bw_new'
    K._copy(src, t)
    os.replace(t, to)


def drop_cache(p, box):
    """the game compiles a script itself and keeps the result beside it. That copy goes away with the script it was made of; the game makes a new one"""
    d, n = os.path.split(p)
    f = os.path.join(d, 'compiled', os.path.splitext(n)[0] + '.gscc')
    if not n.endswith('.gsc') or os.path.basename(d) != 'scripts' or not os.path.isfile(f):
        return
    to = os.path.join(box, 'compiled', K.new_id(box) + '.gscc')
    os.makedirs(os.path.dirname(to), exist_ok=True)
    shutil.move(f, to)
    with contextlib.suppress(OSError):
        os.rmdir(os.path.dirname(f))


def torn(p, new=b''):
    """is this our own write that was cut off? A file with two names is written in place; an empty one or one of zeros is what a power cut leaves"""
    if os.stat(p).st_nlink > 1:
        return True
    with open(p, 'rb') as f:
        b = f.read()
    return not b.strip(b'\0') or new.startswith(b)


def found(box, rel, p):
    """a copy of what stands there now, before anything goes over it"""
    K._copy(p, os.path.join(box, 'found', time.strftime('%H%M%S'), rel))


HALF = re.compile(r'(.+)\.(?:bw_[0-9a-f]{8}\.tmp|bw_new)\Z')                       # the names write() and K.write_atomic() give a file until it is whole
PICKS = 'bo6/picks.json'


def half_files(game, places, box):
    """a write that was cut off, or whose file was in use, leaves a half file beside its place: it goes into the backup. -> those that would not move"""
    by, left = {}, []
    for rel in places:
        d, n = os.path.split(rel)
        by.setdefault(d, set()).add(n.lower())
    for d, names in by.items():
        at = os.path.join(game.kronos, d)
        for n in os.listdir(at) if os.path.isdir(at) else []:
            m = HALF.match(n)
            if m and m.group(1).lower() in names:
                to = os.path.join(box, 'taken_out', time.strftime('%H%M%S'), d, n)
                try:
                    os.makedirs(os.path.dirname(to), exist_ok=True)
                    shutil.move(os.path.join(at, n), to)
                except OSError:
                    left.append(os.path.join(d, n).replace(os.sep, '/'))
    return left


def put_back(game, rec, box, log=print, mine=False):
    """-> the files that are not back. mine = the job failed just now, so whatever stands there is its own. After a cut-off a file that somebody
    else wrote since stays, and that is said"""
    still_closed(game)
    left = half_files(game, list(rec['files']) + ['mods.json', PICKS] + (['mods/blackwing_menu/gsc_src/' + GSC] if rec.get('gsc') else []), box)
    if rec.get('gsc') and not put_gsc_back(game, rec, box, log):
        left.append(GSC)
    for rel, f in reversed(list(rec['files'].items())):
        to = os.path.join(game.kronos, rel)
        still_closed(game)
        try:
            now = sha(to)
            if not mine and now and now not in (f['before'], f['after']) and not PACK.match(rel.split('/')[1]):      # the numbered pack folders are this tool's own
                found(box, rel, to)
                if not torn(to):
                    log('%s was changed by something else since, so it stays as it is.' % rel)
                    continue
            if now != f['before']:
                drop_cache(to, box)
            if f['before'] and now != f['before']:
                write(to, os.path.join(box, 'before', rel))
            elif not f['before'] and os.path.isfile(to):
                out = os.path.join(box, 'taken_out', time.strftime('%H%M%S'), rel)
                os.makedirs(os.path.dirname(out), exist_ok=True)
                shutil.move(to, out)
                d, top = os.path.normpath(os.path.dirname(to)), os.path.join(game.kronos, 'mods')
                with contextlib.suppress(OSError):                                 # a receipt of an older version does not know which folders were new
                    while 'dirs' not in rec and d.startswith(top + os.sep):
                        os.rmdir(d)
                        d = os.path.dirname(d)
            if sha(to) != f['before']:
                left.append(rel)
        except OSError as e:
            log('%s: %s' % (rel, e))
            left.append(rel)
    for d in sorted(rec.get('dirs') or [], key=len, reverse=True):                 # a folder this change made goes too, only when it is empty
        with contextlib.suppress(OSError):
            os.rmdir(os.path.join(game.kronos, d))
    try:
        still_closed(game)
        if rec['switched']:
            sw = game.switches()
            game.switch({k: v[0] for k, v in rec['switched'].items() if sw.get(k) == v[1] != v[0]})      # one that was switched by hand since stays
    except Opened:
        raise
    except (OSError, Stop) as e:
        still_closed(game)                                                         # opened between two looks: the receipt stays open, and the next press goes on here
        log(str(e))
        left.append('mods.json')
    if rec.get('pick') and entry(game) == rec['pick'][1]:                          # the game writes this one too: only when it is still ours
        still_closed(game)
        try:
            set_entry(game, rec['pick'][0])
        except (OSError, Stop) as e:
            still_closed(game)
            log(str(e))
            left.append(PICKS)
    return left


def put_gsc_back(game, rec, box, log):
    """the hero script from before, in the source folder and in the file the game loads. -> is it there?"""
    live = os.path.join(game.mods, 'blackwing_menu', 'gsc_src', GSC)
    old = _text(os.path.join(box, 'gsc_before.gsc'))
    if _sha(old.encode('utf-8')) != rec['gsc']['before']:
        log('The kept copy of the hero script is damaged.')
        return False
    try:
        if os.path.isfile(live) and sha(live) not in (rec['gsc']['before'], rec['gsc']['after']):
            found(box, GSC, live)
            new = K.read_bytes(os.path.join(box, GSC)) if os.path.isfile(os.path.join(box, GSC)) else b''
            if not torn(live, new):
                log('The hero script was changed by something else since, so it stays as it is.')
                old = _text(live)
        if _text(live) != old:
            K.write_atomic(live, old.encode('utf-8'))
        if in_bundle(game, old):
            return True
        log('The hero script from before is packed again')
        os.makedirs(os.path.join(box, 'undo'), exist_ok=True)
        _gsc(game, old, os.path.join(box, 'undo'), log)
        return in_bundle(game, old)
    except Opened:
        raise
    except (OSError, Stop) as e:
        log(str(e))
        return False


def cut_off(game):
    """the receipt of a change that never came to its end (the PC stopped, or its old files could not be put back), or None"""
    return next((x for x in receipts(game) if x['state'] in ('started', 'undoing', 'broken')), None)


def recover(game, log=print):
    """every cut-off change goes back to how it was before it. -> were there any?"""
    n = 0
    while True:
        r = cut_off(game)
        if not r:
            return bool(n)
        log('The last change was cut off (%s). Putting the old files back first.' % r['title'])
        box = os.path.join(keep_of(game), r['id'])
        for rel, f in r['files'].items():
            if f['before'] and sha(os.path.join(game.kronos, rel)) != f['before'] and sha(os.path.join(box, 'before', rel)) != f['before']:
                raise Stop('The kept copy of %s is damaged, so the cut-off change cannot be taken back. The old files are in %s' % (rel, box))
        left = put_back(game, r, box, log)
        if left:
            _state(box, r, 'broken')
            raise Stop('These could not be put back: %s. Do not start BO7. The old files are in %s' % (', '.join(left), box))
        _state(box, r, 'put back' if r['state'] != 'undoing' else 'undone')
        n += 1


def _state(box, r, state):
    r['state'], r['undone'] = state, time.strftime('%Y-%m-%d %H:%M:%S')
    K.write_atomic(os.path.join(box, 'receipt.json'), json.dumps(r, indent=1, ensure_ascii=False).encode('utf-8'))


def _gsc(game, text, box, log):
    """the hero script goes through the shared writer: BO7 closed, backup, compile and link check, bundles, old one back on failure"""
    import bw_put_script as P
    f = os.path.join(box, GSC)
    with open(f, 'w', encoding='utf-8', newline='') as o:
        o.write(text)
    ok, said = P.put(f, GSC, 'my_operator', log=log, kronos=game.kronos, backups=os.path.dirname(game.keep))
    if not ok:
        still_closed(game)
        raise Stop(said)
    return said


# ------------------------------------------------------------------------------------------------ the one-time part
def new_packs(folder=None):
    """{pack: {file: sha}} of the finished packs, every file checked"""
    folder = folder or store()
    j = _json(os.path.join(folder, 'packs.json'))
    if j.get('format') != 'blackwing_character_packs/2' or not j.get('packs'):
        raise Stop('The new character packs are not on this PC (%s).' % folder)
    return j['packs']


def check_store(ps, folder, log=print):
    for p, files in ps.items():
        log('Checking pack %s' % p[-2:])
        for n, h in files.items():
            if sha(os.path.join(folder, p, n)) != h:
                raise Stop('Pack %s is damaged (%s). Nothing was changed.' % (p[-2:], n))


def setup(game, log=print, folder=None):
    """all packs in their newest build (their switches stay), and the scripts. A cut-off change is taken back first"""
    with alone(game):
        back = recover(game, log)
        if back and not set_up(game):
            log('Done. The game folder is as it was before the cut-off change.')
            return {}
        return _setup(game, log, folder)


def _setup(game, log, folder):
    folder = folder or store()
    ps, have = new_packs(folder), packs(game)
    todo = old_packs(game, have, ps)
    import bw_hero_voices as V
    voices = V.state(game)
    probe = scripts(game)                                                          # a script changed by hand stops here, before anything is written
    if not todo and not probe and not voices['files']:
        raise Stop('All operators are ready already.')
    check_store({p: ps[p] for p in todo}, folder, log)
    size = sum(os.path.getsize(os.path.join(folder, p, n)) for p in todo for n in ps[p])
    old = sum(os.path.getsize(os.path.join(game.mods, p, n)) for p in todo for n in (K.files_of(os.path.join(game.mods, p)) if p in have else {}))
    if shutil.disk_usage(game.mods).free < max(0, size - old) + (1 << 30):
        raise Stop("Not enough room on the game's drive: %s needed." % K.mb(max(0, size - old) + (1 << 30)))
    os.makedirs(os.path.dirname(game.keep), exist_ok=True)
    if shutil.disk_usage(os.path.dirname(game.keep)).free < old + (1 << 30):
        raise Stop('Not enough room to keep the old packs: %s needed.' % K.mb(old + (1 << 30)))
    job = Job(game, 'All operators ready: %d packs and the scripts%s' % (len(todo), ', and the own voices' if voices['files'] else ''), log)
    try:
        sw = game.switches()
        for p in todo:
            log('Pack %s: %d heroes' % (p[-2:], len(rows_of(os.path.join(folder, p)))))
            if p not in have:
                job.switch({p: False})
            on = p in have and game.on(p, sw)
            for n in sorted(ps[p], key=lambda n: n == STAMP):                      # the stamp last: it says "this pack is whole"
                if n not in ('mod.json', 'lua/' + S.list_name(p)):
                    job.file('mods/%s/%s' % (p, n), os.path.join(folder, p, n))
            for n in K.files_of(os.path.join(game.mods, p)):                       # an older try's extra file (the home screen script inside pack 01)
                if n not in ps[p] and n not in ('mod.json', 'lua/' + S.list_name(p)):
                    job.out('mods/%s/%s' % (p, n))
            flavour(job, p, on and (have[p]['menus'] or have[p]['maps'][:4]))
        for rel, _now, want in scripts(game):
            if rel != 'gsc':
                job.file(rel, data=want if isinstance(want, bytes) else want.encode('utf-8'))
        if voices['files']:
            V.put(job, voices, log)
        gsc = [x for x in scripts(game) if x[0] == 'gsc']
        if gsc:                                                                    # last: it puts its own old one back when it fails
            log('The hero script')
            job.rec['gsc'] = {'before': _sha(gsc[0][1].encode('utf-8')), 'after': _sha(gsc[0][2].encode('utf-8'))}
            with open(os.path.join(job.box, 'gsc_before.gsc'), 'w', encoding='utf-8', newline='') as o:
                o.write(gsc[0][1])
            job.save()
            _gsc(game, gsc[0][2], job.box, log)
            if not in_bundle(game, gsc[0][2]):
                raise Stop('The hero script did not arrive in the file the game loads')
    except BaseException as e:
        job.failed(e)
    log('Done.')
    return job.done()


def flavour(job, pack, menus):
    """the two small files of a pack that say where it loads"""
    rows = rows_of(os.path.join(job.g.mods, pack))
    job.file('mods/%s/mod.json' % pack, data=mod_json(pack, len(rows), menus))
    job.file('mods/%s/lua/%s' % (pack, S.list_name(pack)), data=S.pack_lua(pack, [(i, m) for i, m, _n in rows], menus is True).encode('utf-8'))


def bring(game, p, log=print, grp=None):
    """a plan becomes the state of the game folder. grp (the hero's group) given = he is also the saved pick from now on"""
    with alone(game):
        if plan(game, *p['asked']) != p:
            raise Stop('The game folder changed since this was worked out. Nothing was changed: please look again.')
        new = new_entry(game, p['hero'], p['model'], grp) if grp is not None and picked(game) != (p['hero'], p['model']) else None
        if not p['change'] and not new:
            raise Stop('%s is in the game already.' % p['name'])
        job = Job(game, ('%s in (pack %s)' % (p['name'], p['pack'][-2:])) if p['change'] else '%s picked' % p['name'], log)
        try:
            if p['change']:
                for pack, menus in p['on'].items():
                    flavour(job, pack, menus)
                want = {q: False for q in p['off']}
                want.update({q: True for q in p['on']})
                job.switch(want)
            if new:
                log('%s is your operator now.' % p['name'] if job.pick(new) else 'Pick %s on the OPERATORS page in the game.' % p['name'])
        except BaseException as e:
            job.failed(e)
        log('Done.')
        return job.done()


# ------------------------------------------------------------------------------------------------ undo
def receipts(game):
    keep, out = keep_of(game), []
    for d in os.listdir(keep) if os.path.isdir(keep) else []:
        r = _json(os.path.join(keep, d, 'receipt.json'))
        if r.get('format') == FORMAT:
            out.append(r)
    return sorted(out, key=lambda r: r['id'], reverse=True)


def last(game):
    """the receipt "Undo the last change" would take back, or None"""
    return next((x for x in receipts(game) if x['state'] in ('in', 'started', 'undoing', 'broken')), None)


def undo(game, log=print):
    """the newest change that is still in goes out again. Refused as a whole when somebody changed one of its files since"""
    with alone(game):
        if recover(game, log):
            return {}
        return _undo(game, log)


def can_undo(game, ids):
    """can these changes go out one after the other? Reads only; a Stop says what is in the way. The newest first: what it puts back is what the next one must find"""
    files, sw, live = {}, dict(game.switches()), os.path.join(game.mods, 'blackwing_menu', 'gsc_src', GSC)
    gsc = sha(live)
    for r in [r for r in receipts(game) if r['id'] in ids]:
        box = os.path.join(keep_of(game), r['id'])
        for n, f in r['files'].items():
            if (files[n] if n in files else sha(os.path.join(game.kronos, n))) != f['after']:
                raise Stop('%s was changed since by something else, so nothing was undone.' % n)
            if f['before'] and sha(os.path.join(box, 'before', n)) != f['before']:
                raise Stop('The kept copy of %s is damaged, so nothing was undone.' % n)
            files[n] = f['before']
        for k, v in r['switched'].items():
            if sw.get(k) != v[1]:
                raise Stop('%s was switched %s since. Switch it %s again in the Kronos Library, then press Undo. Nothing was undone.' % (k, *(('on', 'off') if sw.get(k, True) else ('off', 'on'))))
            sw[k] = v[0]
        if r['gsc']:
            if gsc != r['gsc']['after']:
                raise Stop('The hero script was changed since by something else, so nothing was undone.')
            gsc = r['gsc']['before']


def _undo(game, log):
    r = last(game)
    if not r:
        raise Stop('There is nothing to undo.')
    box = os.path.join(keep_of(game), r['id'])
    can_undo(game, [r['id']])
    _state(box, r, 'undoing')                                                      # cut off from here on = recover() finishes it
    left = put_back(game, r, box, log)
    _state(box, r, 'broken' if left else 'undone')
    if left:
        raise Stop('These could not be put back: %s. Do not start BO7. Press Undo again to repair it. The old files are in %s' % (', '.join(left), box))
    log('Done.')
    return r


# ------------------------------------------------------------------------------------------------ what is true now
def needs(game):
    """the two mods nothing works without, when one is missing or switched off"""
    return [q for q in ('stock_mod_zones', 'blackwing_menu') if q not in game.folders() or not game.on(q)]


def status(game):
    """for the window: {'setup': [...], 'cut': title or '', 'hero', 'body', 'name', 'pack', 'in': bool, 'packs', 'ready': heroes in the game now, 'all': heroes with a body}"""
    game.ready()
    ps = packs(game)
    hero, body, pack, row = want_of(game, ps)
    need = needs(game)
    return {'setup': set_up(game), 'cut': (cut_off(game) or {}).get('title', ''), 'hero': hero, 'body': body, 'name': nice(row[2]) if row else '', 'pack': pack, 'packs': ps, 'needs': need,
            'in': bool(pack and ps[pack]['on'] and ps[pack]['new'] and ps[pack]['menus'] and not need),
            'ready': {i for p in ps.values() if p['on'] for i, _m, _n in p['rows']}, 'all': {i for p in ps.values() for i, _m, _n in p['rows']}}


def last_seen(log):
    """what the game's own log says about the home screen: (kind, text) or None. Only the newest start of the menus counts"""
    try:
        with open(log, encoding='utf-8', errors='replace') as f:
            rows = [r for r in f if 'blackwing home operator:' in r]
    except OSError:
        return None
    if not rows:
        return None
    last = max((i for i, r in enumerate(rows) if r.rstrip().endswith('loaded')), default=0)
    rows = [r.split('blackwing home operator:', 1)[1].strip() for r in rows[last:]]
    seen, on = None, {}
    for r in rows:
        a = re.match(r'figure (\d+): the game has (\S+) = (\S+)', r)              # up to version 3
        b = re.match(r'figure (\d+) is now (\S+)', r)                             # from version 4 on: who, then what the game says about him
        c = re.match(r"figure (\d+) after \d+ ms the game says: (.*)", r)
        d = re.match(r"figure (\d+): (\S+) .*BO7's own operator stays", r)
        if a:
            seen = a.group(2), a.group(3) == 'true'
        elif b:
            on[b.group(1)] = b.group(2)
        elif c and c.group(1) in on and not c.group(2).startswith('loaded ') and '=true' in re.sub(r"(BO7's own|loaded|streamed)=\S+", '', c.group(2)):
            seen = on[c.group(1)], True
        elif d:
            seen = d.group(2), False
    if seen:
        return ('good', 'The game took %s for the home screen.' % seen[0]) if seen[1] else \
            ('bad', 'The game did not take %s for the home screen, so BO7\'s own operator stood there.' % seen[0])
    if on:
        return 'info', 'The home screen script put %s on the figure. The game did not say whether it shows.' % list(on.values())[-1]
    off = [r for r in rows if r.startswith('OFF')]
    if off:
        return 'bad', 'Home screen: ' + off[-1]
    return 'info', 'The home screen script ran, but no hero with a loaded body was picked.'


def main(argv):
    what, arg = (argv + ['status'])[0], argv[1:]
    if what not in ('status', 'plan', 'setup', 'bring', 'undo') or len(arg) > 1 or arg and not arg[0].isdigit():
        print(__doc__)
        return 2
    g = K.Game(running=open_now)
    hero = int(arg[0]) if arg else None
    try:
        if what == 'status':
            s = status(g)
            print('Heroes with their own body: %d, in the game now: %d' % (len(s['all']), len(s['ready'])))
            print('Once:', '; '.join(s['setup']) or 'done')
            print('Picked: %s %s, pack %s, %s' % (s['hero'] or 'nobody', s['body'], s['pack'] or '-', 'in' if s['in'] else 'not in'))
            for p, i in s['packs'].items():
                print('  %s %-4s %-6s %3d heroes %9s points  %s' % (p, 'ON' if i['on'] else 'off', 'new' if i['new'] else 'before', len(i['rows']), format(i['points'], ','), 'menus + every map' if i['menus'] else ', '.join(MAP_NAMES.get(m, m) for m in i['maps'])))
            return 0
        if what == 'plan':
            p = plan(g, hero)
            print(json.dumps(p, indent=1))
            return 0
        if not sys.stdin.isatty():
            print('This changes the game folder, so a person has to do it: run it in a window, or use the Character Studio.')
            return 2
        text = {'setup': 'New character packs and scripts', 'bring': 'Bring the hero in', 'undo': 'Take the last change back'}[what]
        if what == 'bring':
            p = plan(g, hero)
            print('%s: on %s, off %s\n%s' % (p['name'], ', '.join(p['on']), ', '.join(p['off']) or '-', '\n'.join(p['notes'])))
        if input('%s. Type yes to go on: ' % text).strip().lower() != 'yes':
            print('Nothing was changed.')
            return 0
        {'setup': lambda: setup(g), 'bring': lambda: bring(g, p), 'undo': lambda: undo(g)}[what]()
        return 0
    except Stop as e:
        print('STOP: %s' % e)
        return 2


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
