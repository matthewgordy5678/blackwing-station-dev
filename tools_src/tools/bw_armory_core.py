r"""The Armory of the Blackwing Weapon Tool, without a window: which BO3 guns are really in your game, and put one in / take it out / undo.

    py -3.12 tools\bw_armory_core.py list                     every gun and its real state
    py -3.12 tools\bw_armory_core.py plan ak74u               what Install would do (writes nothing)
    py -3.12 tools\bw_armory_core.py install ak74u [mp400]    do it (BO7 closed)
    py -3.12 tools\bw_armory_core.py remove ak74u
    py -3.12 tools\bw_armory_core.py sounds                   every silent gun on the gun list gets the sound of the nearest gun
    py -3.12 tools\bw_armory_core.py tidy                     BO7's class page shows only guns that are loaded
    py -3.12 tools\bw_armory_core.py undo

A gun is in the game when three things are true: its pack (a mod folder whose mod.ff holds the model bw_g_<key>) is installed and switched on, its
row in the live gun script is on, and Stock Mod Zones is there. Everything here is read from the game folder itself, nothing is assumed.

The live gun script and class page carry fixes made by hand after they were generated. They are NEVER generated again here: one row is switched
off by a mark in front of it (//BWOFF, --BWOFF) and on by taking the mark away.
Packs go in through kronos_merge_core (checks, backup, limits, undo). This module never runs the linker: a gun without a finished pack says so.
"In your game" means the files are in place and on. Only a match shows how it plays.

What a pack holds counts by its model names: bw_g_<key> = the gun, bw_v_<key> = the gun in hands, bw_fx_* = the effects all guns share (muzzle
flash, lightning, the Thunder Gun's wind). Two packs with one name never go on for the same map: nobody knows which of the two BO7 shows.
"""
import argparse
import datetime
import importlib
import json
import os
import re
import shutil
import subprocess
import sys
import time
import uuid
import zlib

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
import kronos_merge_core as K  # noqa: E402
import bw_gun_sound_share as SHARE  # noqa: E402
import bw_sabers as SB  # noqa: E402

Stop = K.Stop
SCRIPT = ('blackwing_bo3guns', 'scripts/zm_blackwing_bo3guns.gsc')
PAGE = ('bw_class_guns', 'lua/bw_class_guns_post.lua')
MOST_MAPS = 4                                                               # Stock Mod Zones 4.10 takes at most 4 map names from one pack
GUN_MAPS = ['zm_sat_firefly', 'zm_sat_ruby', 'zm_sat_mantis', 'zm_sat_scarab']      # for a pack that names no maps, when no map's own gun pack says better
MAP_NAMES = {'zm_sat_firefly': 'Ashes of the Damned', 'zm_sat_ruby': 'Astra Malorum', 'zm_sat_mantis': 'Paradox Junction', 'zm_sat_scarab': 'Rex Infernus',
             'zm_sat_hornet': 'Kowakujo', 'zm_sat_locust': 'Totenreich'}
OURS = re.compile(r'^bw_(own_)?guns_')                                      # packs that may be switched off when their last gun is out
PACKS = re.compile(r'^bw_(own_)?([a-z0-9_]+_)?guns\d*(_|$)')                # every gun pack of ours, also the ones made for one map (bw_own_theater_guns2)
TABS = [('own', 'My guns'), ('wonder', 'Wonder weapons'), ('smg', 'SMGs'), ('ar', 'Assault rifles'), ('shotgun', 'Shotguns'), ('lmg', 'LMGs'),
        ('dmr', 'Marksman rifles'), ('sniper', 'Snipers'), ('pistol', 'Pistols'), ('launcher', 'Launchers'), ('melee', 'Melee')]
ADD = re.compile(r'^([ \t]*)(//BWOFF )?(bw_rg_add\("([a-z0-9_]+)", "([^"\n]*)", "([a-z])", "([^"\n]*)", "([^"\n]*)", "([^"\n]*)"\);)[ \t]*$', re.M)
ROW = re.compile(r'^([ \t]*)(--BWOFF )?(\{ "([a-z0-9_]+)", "([a-z]+)", "((?:[^"\\\n]|\\.)*)", "((?:[^"\\\n]|\\.)*)" \},)[ \t]*$', re.M)
KEY = re.compile(r'^[a-z0-9_]{1,40}$')
VIEW = re.compile(r'^[a-] [f-] [r-]( -?\d+){3} [a-z]( -?\d+){2}$')            # what bw_rg_view takes after the key
CODES = re.compile(r'local CODES = \{(.*?)(?=\n  \})', re.S)                 # one number per gun, so a friend's pick reaches the host (bw_class_pick_codes.py)
PCODES = re.compile(r'// BW_PICK_CODES begin(.*?)(?=\n\}\n// BW_PICK_CODES end)', re.S)
NO_HANDS, NO_SOUND, NO_FX, NO_MOVES = 'no hands yet', 'no sound yet', 'no fx yet', 'no moves yet'
AKA = re.compile(r'level\.bw_rg_aka\["([a-z0-9_]+)_f"\]')                    # the game sound a gun's shot borrows
MOVES = re.compile(r'^bw_mv_gun\(key\)\n\{(.*?)^\}', re.S | re.M)          # BO3's own moves, one line per gun


# ------------------------------------------------------------------------------------------------ rows
def script_rows(text):
    """{key: {name, kind, nums, on}} from the gun script"""
    out = {}
    for m in ADD.finditer(text):
        n = [int(x) for x in m.group(7).split() if x.lstrip('-').isdigit()]
        if m.group(4) not in out or not m.group(2):
            out[m.group(4)] = {'name': m.group(5), 'kind': m.group(6), 'nums': n, 'on': not m.group(2), 'snd': m.group(8)}
    return out


def script_has(text):
    """what the gun script really does for the guns -> ({keys whose shot has a sound}, {keys that move like in BO3})"""
    m = MOVES.search(text.replace('\r\n', '\n'))
    return set(AKA.findall(text)), set(re.findall(r'key == "([a-z0-9_]+)"', m.group(1))) if m else set()


MOVES_FILE = ('blackwing_gun_moves', 'moves.json')                         # since 12-24 the moves stand in this file next to the mods folder, row "g_<gun>"


def moves_file_has(text, path):
    """guns that move like in BO3 by the moves file. Counts only when the gun script reads that file (bw_mv_get) and the gun's row names a move"""
    if 'bw_mv_get(' not in text:
        return set()
    try:
        with open(path, encoding='utf-8') as f:
            v = json.load(f).get('values')
    except (OSError, ValueError, AttributeError):
        return set()
    if not isinstance(v, dict):
        return set()
    return {k[2:] for k, x in v.items() if k.startswith('g_') and isinstance(x, str) and len(x.split()) >= 3}


def page_rows(text):
    return {m.group(4): {'tab': m.group(5), 'name': m.group(6), 'about': m.group(7), 'on': not m.group(2)} for m in ROW.finditer(text)}


def set_row(text, key, on, lua=False):
    """the same text with this gun's row on or off; everything else stays byte for byte. Row not there = unchanged"""
    mark = '--BWOFF ' if lua else '//BWOFF '

    def one(m):
        return m.group(0) if m.group(4) != key else m.group(1) + ('' if on else mark) + m.group(3)
    return (ROW if lua else ADD).sub(one, text)


def add_rows(text, rows, lua=False):
    """new rows behind the last one that is there"""
    last = None
    for last in (ROW if lua else re.compile(r'^[ \t]*(?://BWOFF )?(?:bw_rg_(?:add|view|upg)\("[^\n]*\)|level\.bw_rg_aka\["[a-z0-9_]+"\] = level\.bw_rg_aka\[[^\n]*\]);[ \t]*$', re.M)).finditer(text):
        pass
    if not last:
        raise Stop('The gun list in your game looks different than expected. Nothing was changed.')
    return text[:last.end()] + ''.join('\n' + r for r in rows) + text[last.end():]


def row_block(text, k):
    """(start, end, on) of a gun's lines in the gun script: its bw_rg_add and the bw_rg_view / bw_rg_upg right behind it (they only count there), or None"""
    ms = [m for m in ADD.finditer(text) if m.group(4) == k]
    if not ms:
        return None
    m = next((m for m in ms if not m.group(2)), ms[0])
    b = re.compile(r'(?:\n[ \t]*(?:bw_rg_(?:view|upg)\("%s", |level\.bw_rg_aka\["%s_[fir]"\] = level\.)[^\n]*)*' % (re.escape(k), re.escape(k))).match(text, m.end())
    return m.start(), b.end(), not m.group(2)


def pick_code(k):
    """the number of a gun of your own in the class page's message to the host: made from its short name, so it is the same on every PC (1-499: the fixed
    list of bw_class_pick_codes.py, 999 is the most the script takes). Never swapped for another number: when two names make the same one, the second
    gun cannot go in at all (code_rows), so no two guns ever share a number"""
    return 500 + zlib.crc32(('bw_' + k).encode()) % 500


def code_rows(k, script, page):
    """((script line, class page line) | None, the gun that has this gun's number already | None). None, None = there is no list of numbers, or this gun is on it.
    The number is the one pick_code makes from the gun's name, the same on every PC — a friend sends only the number, and the host looks it up in its
    own list — so when another gun has it, no rows come back and that gun is named: this gun is never given a number only this PC would give it."""
    s, p = PCODES.search(script), CODES.search(page)
    if not s or not p:
        return None, None
    who = {int(n): g for g, n in re.findall(r'^\s*([a-z0-9_]+) = (\d+),', p.group(1), re.M)}
    who.update((int(n), g) for n, g in re.findall(r'level\.bw_rg_pc\[(\d+)\] = "([a-z0-9_]+)";', s.group(1)))
    if k in who.values():
        return None, None
    n = pick_code(k)
    if who.get(n):
        return None, who[n]
    return ('    level.bw_rg_pc[%d] = "%s";' % (n, k), '    %s = %d,' % (k, n)), None


def add_code(text, row, lua=False):
    """the same text with this line at the end of the list of numbers"""
    i = (CODES if lua else PCODES).search(text).end()
    return text[:i] + '\n' + row + text[i:]


def lua_ok(text):
    """'' = fine (or nobody here can check), else what is wrong"""
    try:
        from lupa.luajit21 import LuaRuntime
    except ImportError:
        return ''
    r = LuaRuntime().eval("function(s) local f, e = loadstring(s) return f and 'ok' or e end")(text)
    return '' if r == 'ok' else str(r)


def words(names):
    n = list(names)
    return ', '.join(n[:-1]) + ' and ' + n[-1] if len(n) > 1 else ''.join(n)


# ------------------------------------------------------------------------------------------------ packs
def pack_models(folder):
    """{model name: points} of a pack folder (bw_models.json), {} = nobody wrote them down"""
    try:
        return {str(m['name']): int(m.get('verts') or 0) for m in K.read_json(os.path.join(folder, 'bw_models.json'))['models']}
    except (OSError, ValueError, KeyError, TypeError):
        return {}


def has_light(folder, path):
    """do the guns of this pack bring a little light of their own? Without it they are darker than the others in our maps. New packs say it themselves
    ("light" in custom_ff_maker.json); of the older ones only those made for a map have it (bo3_zone_merge)"""
    try:
        x = K.read_json(os.path.join(path, 'custom_ff_maker.json')).get('light')
    except (OSError, ValueError, AttributeError):
        x = None
    return bool(x) if x is not None else not OURS.match(folder)


def pack_guns(folder, v=None):
    """{gun key: points} of a pack folder (bw_models.json), {} = no gun pack"""
    v = pack_models(folder) if v is None else v
    keys = sorted((n[5:] for n in v if n.startswith('bw_g_')), key=len, reverse=True)
    out = dict.fromkeys(keys, 0)
    for n, p in v.items():
        if n[:5] in ('bw_g_', 'bw_v_'):
            k = next((k for k in keys if n[5:] == k or n[5:].startswith(k + '_')), None)
            if k:
                out[k] += p
    return out


class Armory:
    def __init__(self, game=None, built=None, own=None):
        self.game = game or K.Game()
        self.built = built if built is not None else r'E:\zm_bo7_custom_ff'
        self.own = own if own is not None else os.path.join(self.built, '_own_guns', 'guns')
        self.keep = os.path.join(os.path.dirname(self.game.keep), 'armory')
        self.guns, self.packs, self.effects, self.problem = {}, {}, {}, ''
        self._now, self._newer, self._short = None, {}, None

    def path(self, which):
        return os.path.join(self.game.mods, which[0], *which[1].split('/'))

    def text(self, which):
        with open(self.path(which), encoding='utf-8', newline='') as f:
            return f.read()

    # -------------------------------------------------------------------------------------------- sounds
    def own_lines(self, k):
        """own_rows, with the sound the gun has in this game: its own recording, or the one of the nearest gun"""
        s, page, icon = own_rows(k, self.own)
        return SHARE.lines(s, self.tab_of(page), self.text(SCRIPT)), page, icon

    @staticmethod
    def tab_of(page):
        return next((m.group(5) for m in ROW.finditer(page)), 'own')

    def silent(self):
        """{gun: [its lines now, its lines with a sound]} for every gun on the gun list that has none and can get one"""
        try:
            t, l = self.text(SCRIPT), self.text(PAGE)
        except OSError:
            return {}
        tabs, out = {k: g['tab'] for k, g in page_rows(l).items()}, {}
        for k, g in script_rows(t).items():
            if g['snd'] == '-':
                b = row_block(t, k)
                old = t[b[0]:b[1]]
                new = '\n'.join(SHARE.lines(old.split('\n'), tabs.get(k, 'own'), t))
                if new != old:
                    out[k] = [old, new]
        return out

    def give_sounds(self, log=print):
        """every silent gun on the gun list gets a sound"""
        self.refresh()
        if self.problem:
            raise Stop(self.problem)
        want = self.silent()
        if not want:
            raise Stop('Every gun on the gun list has a sound already.')
        box, rec = self._start('sounds', sorted(want))
        rec['name'] = '%d guns' % len(want)

        def work():
            log('%d silent guns get the sound of the nearest gun' % len(want))
            rec['did'] += [['lines', k, [old, ''], [new, '']] for k, (old, new) in want.items()]
            self._save(box, rec)
            t = self.text(SCRIPT)
            for old, new in want.values():
                if t.count(old) != 1:
                    raise Stop('The gun list changed just now. Close other tools and try again.')
                t = t.replace(old, new)
            self._write(SCRIPT, t, box)
        return self._guard(box, rec, work, log)

    # -------------------------------------------------------------------------------------------- the real state
    def refresh(self):
        """reads everything again. -> list of guns, in the class page's order"""
        g, problem = self.game, ''
        guns, packs, effects = {}, {}, {}                                   # effects: packs that hold bw_fx_* and no gun. Taken over at the end, the window reads them any time
        g.ready()
        sw = g.switches()
        try:
            sr = script_rows(self.text(SCRIPT))
            heard, moved = script_has(self.text(SCRIPT))
            moved = moved | moves_file_has(self.text(SCRIPT), os.path.join(self.game.kronos, *MOVES_FILE))
        except OSError:
            heard, moved = set(), set()
            sr, problem = {}, 'The gun script is not in your game (mod %s).' % SCRIPT[0]
        try:
            pr = page_rows(self.text(PAGE))
        except OSError:
            pr = {}
            problem = problem or 'The class page is not in your game (mod %s).' % PAGE[0]
        for d in (SCRIPT[0], PAGE[0], 'stock_mod_zones'):
            if not problem and not (os.path.isdir(os.path.join(g.mods, d)) and g.on(d, sw)):
                problem = 'The mod %s is missing or switched off. Without it no BO3 gun shows up.' % d
        for root, where in ((g.mods, 'in'), (self.built, 'built')):
            for d in sorted(os.listdir(root)) if os.path.isdir(root) else ():
                p = os.path.join(root, d)
                if where == 'built' and not PACKS.match(d) or not os.path.isfile(os.path.join(p, 'mod.ff')):
                    continue
                v = pack_models(p)
                ks = pack_guns(p, v)
                fx = any(n.startswith('bw_fx_') for n in v)
                if ks or fx:
                    try:
                        maps = [str(x) for x in K.read_json(os.path.join(p, 'mod.json')).get('zone_maps') or []]
                    except (OSError, ValueError, AttributeError):
                        maps = []
                    (packs if ks else effects)[(where, d)] = {
                        'folder': d, 'path': p, 'guns': ks, 'maps': maps, 'on': where == 'in' and g.on(d, sw), 'points': K.points(p) or 0,
                        'bytes': os.path.getsize(os.path.join(p, 'mod.ff')), 'fx': fx, 'light': has_light(d, p), 'names': {n for n in v if n.startswith(('bw_g_', 'bw_v_', 'bw_fx_'))}}
        mine = {}
        if os.path.isdir(self.own):
            for k in sorted(os.listdir(self.own)):
                try:
                    f = K.read_json(os.path.join(self.own, k, 'gun.json'))['facts']
                    if KEY.match(k):
                        mine[k] = {'name': str(f.get('name') or k), 'tab': str(f.get('tab') or 'own'), 'facts': f}
                except (OSError, ValueError, KeyError, TypeError, AttributeError):
                    continue
        fx = any(x['fx'] and x['on'] for x in list(packs.values()) + list(effects.values()))
        for k in list(pr) + [k for k in sr if k not in pr] + [k for k in mine if k not in pr and k not in sr]:
            s, p, o = sr.get(k), pr.get(k), mine.get(k)
            on = [x for (w, _d), x in packs.items() if w == 'in' and k in x['guns'] and x['on']]
            off = [x for (w, _d), x in packs.items() if w == 'in' and k in x['guns'] and not x['on']]
            made = [x for (w, _d), x in packs.items() if w == 'built' and k in x['guns']]
            row = bool(s and s['on'])
            state = 'in' if on and row else 'out' if on else 'packoff' if off else 'ready' if made else 'converted' if o else 'none'
            best = sorted(on or off or made, key=lambda q: not q['light'])[:1]      # the pack its looks are judged by
            guns[k] = {'key': k, 'name': (p or s or o)['name'], 'tab': (p or o or {'tab': 'own'})['tab'], 'nums': s['nums'] if s else [],
                       'kind': s['kind'] if s else str(o['facts'].get('kind') or '') if o else '',
                       'about': p['about'] if p else '', 'state': state, 'row': row, 'rows': bool(s), 'page': p['on'] if p else None, 'on': on, 'off': off, 'made': made,
                       'mine': bool(o), 'image': self.picture(k), 'light': best[0]['light'] if best else True,
                       'hands': 'bw_v_' + k in best[0]['names'] if best else bool(o and o['facts'].get('view')),
                       'sound': bool(s and k in heard and 'f' in s['snd']), 'moves': k in moved, 'fx': fx}
        self.guns, self.packs, self.effects, self.problem = guns, packs, effects, problem
        self._now, self._newer, self._short = None, {}, None
        return list(guns.values())

    def picture(self, k):
        for p in (os.path.join(self.game.mods, PAGE[0], 'images', 'bw_gi_%s.png' % k), os.path.join(self.built, '_gun_icons2', 'bw_gi_%s.png' % k), os.path.join(self.own, k, 'icon.png')):
            if os.path.isfile(p):
                return p

    def every(self):
        """all packs that hold a gun or the effects: [(where, pack)]"""
        return [(w, x) for (w, _d), x in list(self.packs.items()) + list(self.effects.items())]

    def now(self):
        """{map: (points, packs)} of what is on; looked up once after each refresh"""
        if self._now is None:
            sw = self.game.switches()
            live = {d.lower(): self.game.facts(d) for d in self.game.folders()}
            self._now = K.load_after([], self.game, sw, live)['maps']
            f = [f for f in live.values() if f['zone'] and not f['maps'] and self.game.on(f['folder'], sw)]     # these load on every map, also on one that nobody names
            self._now.setdefault('every map', (sum(x['points'] or 0 for x in f), len(f)))
        return self._now

    def used(self, m):
        a = self.now()
        return a.get(m, a['every map'])

    def home(self):
        """the maps for a pack that names none: where the map's own gun pack loads (somebody chose that), filled up to the most one pack may name"""
        own = sorted((x for w, x in self.every() if w == 'in' and x['on'] and x['maps'] and x['guns'] and not OURS.match(x['folder'])), key=lambda x: -len(x['guns']))
        return list(dict.fromkeys((own[0]['maps'] if own else []) + GUN_MAPS))[:MOST_MAPS]

    def maps_for(self, q):
        """the maps this pack is meant for. A shorter list counts as chosen, except when the Armory itself cut it because there was no room"""
        if self._short is None:
            self._short = {}
            for r in self.history():
                for f, v in (r.get('short') or {}).items() if r['state'] == 'in' else ():
                    self._short.setdefault(f, v)
        wrote, want = self._short.get(q['folder'], (None, None))
        return list(want) if want and wrote == q['maps'] else (q['maps'] or self.home())[:MOST_MAPS]

    def where(self, k):
        """the maps this gun loads on now"""
        s = set()
        for x in self.guns[k]['on']:
            s |= set(x['maps'] or MAP_NAMES)
        return [m for m in MAP_NAMES if m in s] + sorted(s - set(MAP_NAMES))

    def notes(self, k):
        """short words for the card: where it loads when that is not every map, and what it does not have yet"""
        g, out = self.guns[k], []
        if g['on']:
            m, few = self.where(k), [x for x in GUN_MAPS if x not in self.where(k)]
            if len(m) <= 2:
                out.append('only on ' + words(MAP_NAMES.get(x, x).split()[0] for x in m))
            elif len(m) < len(MAP_NAMES):
                out.append('not on ' + words(MAP_NAMES[x].split()[0] for x in few) if few and len(m) < MOST_MAPS else '%d of %d maps' % (len(m), len(MAP_NAMES)))
        return out + self.has(k)

    def has(self, k):
        """hands, sound and effects as they really are: hands from the pack's models, sound from the gun script, effects from the packs that are on"""
        g = self.guns[k]
        if g['state'] == 'none':
            return []
        if g['on'] and SB.is_saber(k):                                       # a lightsaber has its own script, sounds, effects and crystal
            sw = self.game.switches()
            w = SB.words(k, self.game.kronos, {n for x in g['on'] for n in x['names']}, lambda m: self.game.on(m, sw))
            if w:
                return w
        out = ['hands OK' if g['hands'] else NO_HANDS, 'sound OK' if g['sound'] else NO_SOUND]
        if g['on'] and g['kind'] != 'm':                                    # a knife has no light and no shells
            out.append('fx OK' if g['fx'] else NO_FX)
        return out + (['moves OK'] if g['moves'] else [])

    def room(self):
        """{map: (points used, packs on)} of the maps that carry guns"""
        s = set(self.home())
        for w, x in self.every():
            if w == 'in' and x['on']:
                s |= set(x['maps'])
        return {m: self.used(m) for m in MAP_NAMES if m in s}

    def newer(self, k):
        """the finished pack that is newer than the one in the game (same folder, other bytes), or None"""
        for x in self.guns[k]['on']:
            b = self.packs.get(('built', x['folder']))
            if b and k in b['guns'] and self.differs(b, x):
                return b
        return None

    def differs(self, b, x):
        """is the finished pack b newer than x, the one of the same name in the game?"""
        f = x['folder']
        if f not in self._newer:                                            # once per pack: they are big, and one holds many guns
            p, q = os.path.join(b['path'], 'mod.ff'), os.path.join(x['path'], 'mod.ff')
            self._newer[f] = os.path.getmtime(p) > os.path.getmtime(q) + 2 and (os.path.getsize(p) != os.path.getsize(q) or K.sha(p) != K.sha(q))
        return self._newer[f]

    def compared(self, k):
        """is there a finished pack of the same name to compare with?"""
        return any(k in self.packs.get(('built', x['folder']), {'guns': ()})['guns'] for x in self.guns[k]['on'])

    def loaded(self, more=()):
        """[(pack, maps)] that are on once the ones in more went in too. more = [(pack, maps)]; a pack with "instead" takes the place of that older one"""
        gone = {x['folder'] for x, _m in more if x.get('instead')}
        return [(x, x['maps']) for w, x in self.every() if w == 'in' and x['on'] and x['folder'] not in gone] + list(more)

    def fx_on(self, but=(), more=()):
        """the maps where the effects are loaded (without the packs in but, with the ones in more)"""
        s = set()
        for x, maps in [(x, m) for x, m in self.loaded(more) if x['folder'] not in but]:
            if x['fx']:
                s |= set(maps or MAP_NAMES)
        return s

    def no_effects(self, k):
        """the maps where this gun loads, but not its muzzle flash, lightning and wind"""
        return [] if self.guns[k]['kind'] == 'm' else [m for m in self.where(k) if m not in self.fx_on()]

    def last_effects(self, q):
        """does a gun of another pack lose its effects when this pack goes off?"""
        left = self.fx_on((q['folder'],))
        return q['fx'] and any(g['state'] == 'in' and g['kind'] != 'm' and any(m not in left and m in (q['maps'] or MAP_NAMES) for x in g['on'] if x['folder'] != q['folder'] for m in x['maps'] or MAP_NAMES)
                               for g in self.guns.values())

    def doubles(self, q, maps, more=()):
        """[(pack, names)] of the packs that are on for one of these maps and hold a model of the same name"""
        out = []
        for x, ms in self.loaded(more):
            n = x['names'] & q['names']
            if n and x['folder'] != q['folder'] and set(ms or MAP_NAMES) & set(maps or MAP_NAMES):
                out.append((x, n))
        return out

    # -------------------------------------------------------------------------------------------- what Install would do
    def plan(self, k):
        """{'steps': [...], 'say': [...], 'no': why not | None, 'why': room | twice | build | none ...}. Writes nothing."""
        x = self.guns.get(k)
        if not x:
            raise Stop('There is no gun "%s".' % k)
        p = {'key': k, 'name': x['name'], 'steps': [], 'say': [], 'no': None, 'why': '', 'maps': self.where(k)}
        if self.problem:
            p['no'], p['why'] = self.problem, 'problem'
            return p
        if x['state'] == 'in':
            n, got = self.newer(k), []
            if n:
                self.update(p, n, k)
                if p['no']:                                                 # the newer pack stays out: say why, and go on with what can be done
                    p['blocked'] = p['no']
                    p['say'].append(p['no'])
                    p['no'], p['why'] = None, ''
                else:
                    got = [self.instead(n)]
            if not p['steps']:
                got = self.wider(p, x)
            p['maps'] = [m for m in dict.fromkeys([*MAP_NAMES, *p['maps']]) if m in p['maps'] or any(m in ms for q, ms in got if k in q['guns'])]
            self.lights(p, x, p['maps'], got)
            if x['page'] is False and not (n and 'blocked' not in p):       # an update puts the rows of its guns right by itself
                p['steps'].append(('row', k, True))
                p['say'].append("It also goes back into BO7's class page.")
            if not p['steps']:
                p['no'], p['why'] = '\n'.join(['%s is in your game already.' % x['name']] + p['say']), 'in'
            return p
        got, maps = [], self.where(k)
        if not x['on']:
            why = []
            for q, how in sorted([(q, 'on') for q in x['off']] + [(q, 'add') for q in x['made']], key=lambda c: (not c[0]['light'], c[1] != 'on', c[0]['points'])):
                if how == 'add' and ('in', q['folder']) in self.packs:       # the pack got this gun after it went in: the newer pack replaces it
                    t = dict(p, steps=[], say=[])
                    self.update(t, q, k)
                    if t['no']:
                        why.append((t['why'], t['no']))
                        continue
                    p, got = t, [self.instead(q)]
                    maps = got[0][1]
                    break
                want = self.maps_for(q)
                two = self.doubles(q, want)
                if two:
                    why.append(('twice', self.twice(x['name'], q, two)))
                    continue
                fit, over = self.fits(q, want)
                if fit:
                    p['steps'].append((how, q['folder'], fit if over or how == 'add' or q['maps'] and fit != q['maps'] else None))
                    self.also(p, q, k)
                    if not q['light']:
                        p['say'].append('This pack has no light of its own: in Station and the other maps of ours its guns are darker than the rest.')
                    if over:
                        p['say'].append(self.only(fit, over))
                    elif len(fit) < MOST_MAPS:
                        p['say'].append('Works on %s only, its pack is made for that.' % self.names(fit))
                    got, maps = [(q, fit)], fit
                    self.lines(p, q)
                    break
                why.append(('room', over))
            else:
                p['why'], p['no'] = sorted(why, key=lambda w: w[0] != 'room')[0] if why else (
                    ('build', '%s is converted, but its pack is not built yet. Press Build on its card in the Armory.' % x['name']) if x['mine']
                    else ('none', 'There is no finished pack with %s.' % x['name']))
                return p
        p['maps'] = maps
        self.lights(p, x, maps, got)
        miss = ([] if ('bw_v_' + k in got[0][0]['names'] if got else x['hands']) else [NO_HANDS]) + ([] if x['sound'] else [NO_SOUND])
        if miss:
            p['say'].append('%s has %s.' % (x['name'], ' and '.join(miss)))
        if x['rows'] and (not x['row'] or x['page'] is False):
            p['steps'].append(('row', k, True))
        elif not x['rows']:
            p['steps'].append(('new row', k))
            try:
                _r, who = code_rows(k, self.text(SCRIPT), self.text(PAGE))
            except OSError:
                who = None
            if who:
                p['say'].append('It cannot go in: its number belongs to %s already, and a gun\'s number is made from its name, the same on every PC, so it cannot be given another one.' % self.guns.get(who, {'name': who})['name'])
        return p

    def names(self, maps):
        return words(MAP_NAMES.get(m, m) for m in maps)

    def only(self, fit, over):
        return 'Works on %s only. %s' % (self.names(fit), over)

    def list_of(self, keys, most=6):
        n = [self.guns[a]['name'] if a in self.guns else a for a in keys]
        return words(n) if len(n) <= most else ', '.join(n[:most]) + ' and %d more' % (len(n) - most)

    def also(self, p, q, k):
        more = [a for a in q['guns'] if a != k and a in self.guns and self.guns[a]['row'] and not self.guns[a]['on']]
        if more:
            p['say'].append('The pack %s also brings %s.' % (q['folder'], self.list_of(more)))

    def twice(self, name, q, two):
        """why a pack stays out that holds a gun which is in already"""
        n = set().union(*(n for _x, n in two))
        both = [a for a in q['guns'] if 'bw_g_' + a in n or 'bw_v_' + a in n]
        return '%s is only in the pack %s. That one also holds %s, which you have in your game already. Two copies under one name can show the wrong one, so it stays out. ' \
               'It needs a small pack with only the missing guns.' % (name, q['folder'], self.list_of(both) if both else 'the effects')

    def instead(self, q):
        """(pack, maps) of a newer pack that takes the place of the one in the game: only the difference counts"""
        old = self.packs[('in', q['folder'])]
        return dict(q, instead=old) if old['on'] else q, old['maps'] or list(MAP_NAMES)

    def update(self, p, q, k):
        """the step that puts the newer pack q over the one in the game"""
        old = self.packs[('in', q['folder'])]
        maps = old['maps'] or list(MAP_NAMES)
        lost = [a for a in old['guns'] if a not in q['guns'] and self.guns.get(a, {}).get('state') == 'in' and len(self.guns[a]['on']) == 1]
        two = self.doubles(q, maps)
        if two:
            p['no'], p['why'] = self.twice(self.guns[k]['name'], q, two), 'twice'
        elif any(self.used(m)[0] + q['points'] - (old['points'] if old['on'] else 0) > K.POINTS for m in maps):
            p['no'], p['why'] = 'The newer pack %s is too big for the maps it is on now.' % q['folder'], 'room'
        elif not old['on'] and any(self.used(m)[1] >= K.ZONES for m in maps):
            p['no'], p['why'] = 'No room for the newer pack %s: %d model packs are on, that is the most a map takes.' % (q['folder'], K.ZONES), 'room'
        elif old['on'] and not q['fx'] and self.last_effects(old):
            p['no'], p['why'] = 'The newer pack %s has no effects in it, and the one in your game holds the only ones. The old pack stays.' % q['folder'], 'fx'
        if p['no']:
            return
        p['steps'].append(('update', q['folder']))
        n = sum(self.guns.get(a, {}).get('state') == 'in' for a in q['guns'])
        p['say'].append('A newer pack goes in. The old one is kept.' + (' All %d guns in it change together.' % n if n > 1 else ''))
        if lost:
            p['say'].append('The newer pack does not have %s any more.' % self.list_of(lost))
        self.lines(p, q)

    def lines(self, p, q):
        """guns of your own that were converted again have their muzzle, sight and hands in another place: their lines on the gun list go with the pack q"""
        ks = [a for a in q['guns'] if self.guns.get(a, {}).get('mine') and self.guns[a]['rows'] and self.new_lines(a, q)]
        if ks:
            p['steps'] += [('lines', a, q['path']) for a in ks]
            p['say'].append('The numbers of %s on the gun list change with it.' % self.list_of(ks))

    def new_lines(self, k, q):
        """([old, new] of the gun script, [old, new] of the class page) for a gun of your own that is on the gun list, out of its gun.json. None = they are right already,
        or its files are not the ones the pack q was made from (converted again and not built since, or a newer pack is waiting)"""
        cast, twin = os.path.join(self.own, k, 'gun.cast'), self.packs.get(('built', q['folder']))
        try:
            s, page, _icon = self.own_lines(k)
            if any('bw_rg_view(' in r for r in s) != ('bw_v_' + k in q['names']) or os.path.isfile(cast) and os.path.getmtime(cast) > os.path.getmtime(os.path.join(q['path'], 'mod.ff')) + 2 or \
                    twin and twin['path'] != q['path'] and self.differs(twin, q):
                return None
            t, l = self.text(SCRIPT), self.text(PAGE)
        except (Stop, OSError):
            return None
        b, m = row_block(t, k), next((m for m in ROW.finditer(l) if m.group(4) == k), None)
        if not b:
            return None
        a = [t[b[0]:b[1]], set_row('\n'.join(s), k, b[2])]
        c = [m.group(0), set_row(page, k, not m.group(2), True)] if m else ['', '']
        return (a, c) if a[0] != a[1] or c[0] != c[1] else None

    def swap_lines(self, k, old, new, box):
        """the lines of one gun, [gun script, class page]: old -> new. Not there as they were = nothing changes"""
        t, l = self.text(SCRIPT), self.text(PAGE)
        b = row_block(t, k)
        if b and t[b[0]:b[1]] == old[0]:
            self._write(SCRIPT, t[:b[0]] + new[0] + t[b[1]:], box)
        m = next((m for m in ROW.finditer(l) if m.group(4) == k), None)
        if m and m.group(0) == old[1]:
            self._write(PAGE, l[:m.start()] + new[1] + l[m.end():], box)

    def wider(self, p, x):
        """a pack that went in on fewer maps because there was no room: put it on the rest when there is room now. -> [(pack, the maps it gets)]"""
        got = []
        for q in x['on']:
            want = self.maps_for(q)
            miss = [m for m in want if q['maps'] and m not in q['maps']]
            if miss:
                fit, over = ([], '') if self.doubles(q, miss, got) else self.fits(q, miss, got)
                if fit:
                    got.append((q, fit))
                    p['steps'].append(('maps', q['folder'], [m for m in want if m in q['maps'] or m in fit]))
                    p['say'].append('There is room now: its pack also goes on %s.' % self.names(fit))
                if over:
                    p['say'].append(over)
        return got

    def lights(self, p, x, maps, got):
        """the effects of a gun: when no pack that is on (or in got) holds them for these maps, one that does goes on too. A pack in the game comes first;
        the small one with only the effects goes in only when there is no other, or its names would be there twice one day"""
        miss = [m for m in maps if m not in self.fx_on(more=got)]
        if x['kind'] == 'm' or not miss:
            return
        off = [e for w, e in self.every() if w == 'in' and not e['on'] and e['fx']]
        made = [] if off else [e for w, e in self.every() if w == 'built' and e['fx'] and not e['guns'] and ('in', e['folder']) not in self.effects]
        for e, how in [(e, 'on') for e in sorted(off, key=lambda e: e['points'])] + [(e, 'add') for e in sorted(made, key=lambda e: e['points'])]:
            want = self.maps_for(e) if how == 'on' else miss
            if not set(want) & set(miss) or self.doubles(e, want, got):
                continue
            fit, over = self.fits(e, want, got)
            if set(fit) & set(miss):
                p['steps'].append((how, e['folder'], fit if over or how == 'add' or e['maps'] and fit != e['maps'] else None))
                p['say'].append('The effects (muzzle flash, lightning, wind) are not loaded yet, so the pack %s goes %s too.' % (e['folder'], 'on' if how == 'on' else 'in'))
                self.also(p, e, x['key'])
                return
        p['say'].append('Its effects (muzzle flash, lightning, wind) are missing on %s: no pack with them fits.' % self.names(miss))

    def fits(self, q, maps, more=()):
        """([maps where the pack still fits], a sentence about the first one where it does not). more = [(pack, maps)] that go in with it"""
        ok, over = [], ''
        for m in maps:
            pts, n = self.used(m)
            for o, ms in more:
                if m in ms:
                    pts, n = pts + self.adds(o)[0], n + self.adds(o)[1]
            if pts + q['points'] > K.POINTS:
                over = over or 'No room on %s: %s points are free, this pack needs %s. Take other models out first.' % (MAP_NAMES.get(m, m), format(max(0, K.POINTS - pts), ','), format(q['points'], ','))
            elif n + 1 > K.ZONES:
                over = over or 'No room on %s: %d model packs are on, that is the most it takes.' % (MAP_NAMES.get(m, m), n)
            else:
                ok.append(m)
        return ok, over

    @staticmethod
    def adds(o):
        """(points, packs) that this pack brings on its maps"""
        return (o['points'] - o['instead']['points'], 0) if o.get('instead') else (o['points'], 1)

    def too_much(self, steps):
        """all steps of a plan added up once more, right before the first of them is done: '' or a sentence about the map that would get too much"""
        more = []
        for s in steps:
            if s[0] in ('on', 'maps', 'add', 'update'):
                w = 'in' if s[0] in ('on', 'maps') else 'built'
                q = self.packs.get((w, s[1])) or self.effects[(w, s[1])]
                more.append(self.instead(q) if s[0] == 'update' else (q, [m for m in s[2] if m not in q['maps']] if s[0] == 'maps' else s[2] or q['maps'] or list(MAP_NAMES)))
        for m in dict.fromkeys(m for _q, ms in more for m in ms):
            (pts, n), add = self.used(m), [self.adds(q) for q, ms in more if m in ms]
            a, b = sum(x[0] for x in add), sum(x[1] for x in add)
            if a > 0 and pts + a > K.POINTS or b > 0 and n + b > K.ZONES:
                return 'Together that is too much for %s: %s of %s points and %d of %d model packs. Nothing was changed.' % (
                    MAP_NAMES.get(m, m), format(pts + a, ','), format(K.POINTS, ','), n + b, K.ZONES)
        return ''

    # -------------------------------------------------------------------------------------------- doing it
    def _write(self, which, text, box):
        """the changed file, with its old one kept. A script gets a fresh time and its old compiled copy goes to the backups, so Kronos compiles it again"""
        p = self.path(which)
        if text == self.text(which):
            return
        if which is PAGE:
            bad = lua_ok(text)
            if bad:
                raise Stop('The class page would not be right (%s). Nothing was changed.' % bad[:120])
        b = os.path.join(box, os.path.basename(p))
        if not os.path.exists(b):
            os.makedirs(box, exist_ok=True)
            shutil.copy2(p, b)
        K.write_atomic(p, text.encode('utf-8'))
        c = os.path.join(os.path.dirname(p), 'compiled', os.path.splitext(os.path.basename(p))[0] + '.gscc')
        if which is SCRIPT and os.path.isfile(c):
            os.makedirs(box, exist_ok=True)
            shutil.move(c, os.path.join(box, '%s_%s' % (uuid.uuid4().hex[:4], os.path.basename(c))))

    def _rows(self, k, on, box):
        """on = True, False or [gun script, class page]"""
        a, b = on if isinstance(on, (list, tuple)) else (on, on)
        self._write(SCRIPT, set_row(self.text(SCRIPT), k, a), box)
        self._write(PAGE, set_row(self.text(PAGE), k, b, True), box)

    def _page(self, want, box):
        """rows of the class page only: {gun: on}"""
        t = self.text(PAGE)
        for k, on in want.items():
            t = set_row(t, k, on, True)
        self._write(PAGE, t, box)

    def untidy(self, keys=None):
        """{gun: should its row be on} where BO7's class page says something else than what is loaded"""
        return {k: g['state'] == 'in' for k, g in self.guns.items() if (keys is None or k in keys) and g['page'] is not None and g['page'] != (g['state'] == 'in')}

    def _maps(self, folder, maps, box):
        """the maps a pack loads on (zone_maps in its mod.json); only that list changes"""
        p = os.path.join(self.game.mods, folder, 'mod.json')
        raw = K.read_bytes(p)
        j = json.loads(raw.decode('utf-8-sig'))
        if maps:
            j['zone_maps'] = maps
        else:
            j.pop('zone_maps', None)
        b = os.path.join(box, folder + '.mod.json')
        if not os.path.exists(b):
            os.makedirs(box, exist_ok=True)
            shutil.copy2(p, b)
        t = json.dumps(j, indent=4, ensure_ascii=False)
        K.write_atomic(p, (t.replace('\n', '\r\n') if b'\r\n' in raw else t).encode('utf-8'))

    def _staged(self, src, folder, maps, box):
        """a copy of a finished pack with the maps it may load on, looked at by the merge engine"""
        d = os.path.join(box, 'pack', folder)
        os.makedirs(d)
        for n in K.files_of(src):
            if n != 'mod.json':
                a, b = os.path.join(src, n), os.path.join(d, n)
                os.makedirs(os.path.dirname(b), exist_ok=True)
                try:
                    os.link(a, b)                                           # same disk: no second copy of a big pack
                except OSError:
                    shutil.copyfile(a, b)
        j = K.read_json(os.path.join(src, 'mod.json'))
        j['zone_maps'] = maps
        with open(os.path.join(d, 'mod.json'), 'w', encoding='utf-8') as f:
            json.dump(j, f, indent=4, ensure_ascii=False)
        r = K.look(os.path.dirname(d), self.game)
        m = next((m for m in r['mods'] if m['folder'].lower() == folder.lower()), None)
        if not m or m['verdict'] not in ('ok', 'ask'):
            raise Stop((m['no'] + m['tell'] + ['The pack %s cannot go in.' % folder])[0] if m else 'The pack %s cannot be read.' % folder)
        return m

    def _start(self, what, names):
        self.game.ready()
        self.game.closed()
        os.makedirs(self.keep, exist_ok=True)
        i = K.new_id(self.keep)
        box = os.path.join(self.keep, i)
        os.makedirs(box)
        return box, {'format': 'blackwing_armory/1', 'id': i, 'when': time.strftime('%Y-%m-%d %H:%M:%S'), 'what': what, 'guns': names, 'state': 'started', 'did': []}

    def _save(self, box, rec):
        K.write_atomic(os.path.join(box, 'receipt.json'), json.dumps(rec, indent=1, ensure_ascii=False).encode('utf-8'))

    def _guard(self, box, rec, work, log):
        """runs work(); when it fails, everything it did goes back"""
        self._save(box, rec)
        try:
            work()
            rec['state'] = 'in'
        except BaseException as e:
            rec['error'] = str(e)[:300]
            try:
                self._reverse(rec, box, log)
                rec['state'] = 'put back'
            except Exception as e2:  # noqa: BLE001
                rec['state'] = 'broken'
                self._save(box, rec)
                raise Stop('It failed (%s) and putting it back failed too (%s). The old files are in %s' % (e, e2, box))
            self._save(box, rec)
            self.refresh()
            if isinstance(e, (Stop, KeyboardInterrupt)):
                raise
            raise Stop('It failed: %s. Everything is back as it was.' % e)
        self._save(box, rec)
        self.refresh()
        return rec

    def install(self, k, log=print):
        self.refresh()
        p = self.plan(k)
        if p['no']:
            raise Stop(p['no'])
        bad = self.too_much(p['steps'])
        if bad:
            raise Stop(bad)
        box, rec = self._start('update' if p['steps'][0][0] == 'update' else 'install', [k])
        rec['name'], rec['short'] = p['name'], {}
        packs = {d: x for w in ('built', 'in') for (w2, d), x in [*self.packs.items(), *self.effects.items()] if w2 == w}
        built = {d: x for (w, d), x in [*self.packs.items(), *self.effects.items()] if w == 'built'}

        def did(*a):
            rec['did'].append(list(a))
            self._save(box, rec)

        def short(folder, maps):
            """remembers the maps there was no room on, so they can be added later"""
            want = self.maps_for(packs[folder])
            if set(want) - set(maps):
                rec['short'][folder] = [maps, want]

        def work():
            for s in p['steps']:
                if s[0] in ('on', 'maps'):
                    log(('Switching on ' if s[0] == 'on' else 'More maps for ') + s[1])
                    if s[2]:
                        short(s[1], s[2])
                        did('maps', s[1], packs[s[1]]['maps'])
                        self._maps(s[1], s[2], box)
                    if s[0] == 'on':
                        did('switch', {s[1]: self.game.switches().get(s[1])})
                        self.game.switch({s[1]: True})
                elif s[0] in ('add', 'update'):
                    b = built[s[1]]
                    if s[0] == 'add' and b['guns']:
                        short(s[1], s[2])
                    log('Checking the pack ' + s[1])
                    m = self._staged(b['path'], s[1], s[2] if s[0] == 'add' else self.packs[('in', s[1])]['maps'], box)
                    r = K.add([m], self.game, s[1], log, by='weapon tool')
                    did('merge', r['id'])
                    shutil.rmtree(os.path.join(box, 'pack'), ignore_errors=True)    # our own checked copy; the game and the finished pack both have it
                elif s[0] == 'row':
                    log('Putting %s on the gun list' % p['name'])
                    did('row', s[1], [self.guns[s[1]]['row'], bool(self.guns[s[1]]['page'])])
                    self._rows(s[1], True, box)
                elif s[0] == 'new row':
                    log('Writing %s on the gun list' % p['name'])
                    self.new_row(s[1], box, did)
                elif s[0] == 'lines':
                    l = self.new_lines(s[1], next(x for _w, x in self.every() if x['path'] == s[2]))
                    if l:
                        old, new = [l[0][0], l[1][0]], [l[0][1], l[1][1]]
                        did('lines', s[1], old, new)
                        self.swap_lines(s[1], old, new, box)
            f = {s[1] for s in p['steps'] if s[0] in ('on', 'add', 'update')}
            self.refresh()                                                  # guns that came with these packs: back into BO7's class page, gone ones out of it
            want = self.untidy({a for d in f for x in (packs.get(d), self.packs.get(('in', d))) if x for a in x['guns']})
            if want:
                did('page', {a: not on for a, on in want.items()})
                self._page(want, box)
        return self._guard(box, rec, work, log)

    def tidy(self, log=print):
        """BO7's class page shows exactly the guns that are loaded. The gun list of the script stays: it looks itself"""
        self.refresh()
        if self.problem:
            raise Stop(self.problem)
        want = self.untidy()
        if not want:
            raise Stop("BO7's class page is right already. It shows only guns that are loaded.")
        box, rec = self._start('tidy', sorted(want))
        rec['name'] = "BO7's class page"

        def work():
            log('%d guns that are not loaded go off the class page' % sum(not on for on in want.values()))
            rec['did'].append(['page', {a: not on for a, on in want.items()}])
            self._save(box, rec)
            self._page(want, box)
        return self._guard(box, rec, work, log)

    def idle(self, k):
        """{folder: points} of the packs with this gun that are on although none of their guns is on the gun list. Packs made for a map: only a question,
        never by itself, because the map's walls and box use the same models. Not the one with the last effects"""
        return {x['folder']: x['points'] for x in self.guns[k]['on'] if PACKS.match(x['folder']) and not any(self.guns.get(a, {}).get('row') for a in x['guns']) and not self.last_effects(x)}

    def pack_off(self, k, folder, log=print):
        self.refresh()
        if folder not in self.idle(k):
            raise Stop('The pack %s is in use. It stays on.' % folder)
        box, rec = self._start('pack off', [k])
        rec['name'] = 'The pack ' + folder

        def work():
            log('Switching off ' + folder)
            rec['did'].append(['switch', {folder: self.game.switches().get(folder)}])
            self._save(box, rec)
            self.game.switch({folder: False})
        return self._guard(box, rec, work, log)

    def remove(self, k, log=print):
        self.refresh()
        x = self.guns.get(k)
        if not x or x['state'] != 'in':
            raise Stop('%s is not in your game.' % (x['name'] if x else k))
        box, rec = self._start('remove', [k])
        rec['name'] = x['name']

        def work():
            log('Taking %s off the gun list' % x['name'])
            rec['did'].append(['row', k, [x['row'], bool(x['page'])]])
            self._save(box, rec)
            self._rows(k, False, box)
            rows = script_rows(self.text(SCRIPT))
            for q in x['on']:                                               # the last gun of one of our packs: the pack goes off, its memory is free
                if OURS.match(q['folder']) and not any(rows.get(a, {}).get('on') for a in q['guns']) and not self.last_effects(q):
                    log('Switching off %s, no gun of it is used' % q['folder'])
                    rec['did'].append(['switch', {q['folder']: self.game.switches().get(q['folder'])}])
                    self._save(box, rec)
                    self.game.switch({q['folder']: False})
        return self._guard(box, rec, work, log)

    def new_row(self, k, box, did):
        """a gun of your own that the gun list does not know yet"""
        s, page, icon = self.own_lines(k)
        img = os.path.join(self.game.mods, PAGE[0], 'images', 'bw_gi_%s.png' % k)
        codes, who = code_rows(k, self.text(SCRIPT), self.text(PAGE))
        if who:
            raise Stop('%s cannot go in: its number belongs to %s already. That number is made from its name, the same on every PC, so it cannot be '
                       'given another one here. Take %s off the list first. Nothing was changed.' % (k, who, who))
        did('new row', k, bool(icon and not os.path.exists(img)), {'script': s, 'page': [page], 'codes': codes})
        if icon and not os.path.exists(img):
            os.makedirs(os.path.dirname(img), exist_ok=True)
            shutil.copyfile(icon, img)
        t, l = add_rows(self.text(SCRIPT), s), add_rows(self.text(PAGE), [page], True)
        if codes:
            t, l = add_code(t, codes[0]), add_code(l, codes[1], True)
        self._write(SCRIPT, t, box)
        self._write(PAGE, l, box)

    # -------------------------------------------------------------------------------------------- taking it back
    def _reverse(self, rec, box, log):
        for d in reversed(rec['did']):
            if d[0] == 'switch':
                self.game.switch(d[1])
            elif d[0] == 'maps':
                self._maps(d[1], d[2], box)
            elif d[0] == 'row':
                self._rows(d[1], d[2], box)
            elif d[0] == 'page':
                self._page(d[1], box)
            elif d[0] == 'lines':
                self.swap_lines(d[1], d[3], d[2], box)
            elif d[0] == 'new row':                                         # exactly the lines that were written go; changed since = only switched off
                w = d[3] if len(d) > 3 else dict(zip(('script', 'page'), own_rows(d[1], self.own)))       # receipts from before 12-23 do not have the lines
                w['page'] = w['page'] if isinstance(w['page'], list) else [w['page']]
                for i, which, rows in ((0, SCRIPT, w['script']), (1, PAGE, w['page'])):
                    t = self.text(which)
                    b = ''.join('\n' + r for r in rows)
                    if b in t:
                        t = t.replace(b, '', 1)
                        if w.get('codes'):
                            t = t.replace('\n' + w['codes'][i], '', 1)
                    else:
                        t = set_row(t, d[1], False, which is PAGE)
                    self._write(which, t, box)
                img = os.path.join(self.game.mods, PAGE[0], 'images', 'bw_gi_%s.png' % d[1])
                if len(d) > 2 and d[2] and os.path.isfile(img):
                    shutil.move(img, os.path.join(box, os.path.basename(img)))
            elif d[0] == 'merge':
                if any(x['id'] == d[1] and x['state'] == 'undone' for x in K.receipts(self.game)):
                    log('That pack was taken out before.')
                else:
                    K.undo(self.game, d[1], log)

    def history(self):
        out = []
        for d in os.listdir(self.keep) if os.path.isdir(self.keep) else ():
            try:
                r = K.read_json(os.path.join(self.keep, d, 'receipt.json'))
                if r.get('format') == 'blackwing_armory/1':
                    out.append(r)
            except (OSError, ValueError, AttributeError):
                continue
        return sorted(out, key=lambda r: r['id'], reverse=True)

    def _may_undo(self, r):
        """looks only: did another program change one of the packs of this entry later? Then nothing is touched"""
        rows = [x for x in K.receipts(self.game) if x['state'] == 'in']
        for d in r['did']:
            m = next((x for x in rows if d[0] == 'merge' and x['id'] == d[1]), None)
            mine = {f['folder'].lower() for f in m['mods']} if m else ()
            later = [x for x in rows if m and x['id'] > m['id'] and any(f['folder'].lower() in mine for f in x['mods'])]
            if later:
                raise Stop('Kronos Merge changed the same pack later (%s). Open Kronos Merge and undo that one there first. Nothing was changed.' % (later[0]['sent'] or later[0]['when']))

    def _stand(self, r, but):
        """the packs that this entry put in, as they lie in the game now: {folder: {file: (size, time)}}. Without the files in but"""
        ids, out = [d[1] for d in r['did'] if d[0] == 'merge'], {}
        for f in [m['folder'] for x in K.receipts(self.game) if x['id'] in ids for m in x['mods']]:
            p = os.path.join(self.game.mods, f)
            out[f] = {n: (s.st_size, s.st_mtime_ns) for n in K.files_of(p) if os.path.join(p, n) not in but for s in [os.stat(os.path.join(p, n))]} if os.path.isdir(p) else None
        return out

    def undo(self, log=print):
        """the last thing done here goes back"""
        self.game.ready()
        self.game.closed()
        r = next((r for r in self.history() if r['state'] == 'in'), None)
        if not r:
            raise Stop('There is nothing to undo.')
        box = os.path.join(self.keep, r['id'])
        self._may_undo(r)
        p = [self.path(SCRIPT), self.path(PAGE), self.game.json] + [os.path.join(self.game.mods, d[1], 'mod.json') for d in r['did'] if d[0] == 'maps']
        was = {f: K.read_bytes(f) for f in p if os.path.isfile(f)}
        packs = self._stand(r, was)
        try:
            self._reverse(r, box, log)
        except BaseException as e:
            why = str(e).replace('Nothing was changed.', '').strip().rstrip('.')
            half = 'Undo stopped halfway (%s). %s Press Undo again to finish it; the old files are in %s'
            try:                                                            # the merge engine moves a pack out first and signs its receipt last: look at the pack itself
                moved = self._stand(r, was) != packs
            except (OSError, Stop):
                moved = True
            if moved:
                r['error'] = str(e)[:300]
                self._save(box, r)
                raise Stop(half % (why, 'A pack is out or changed already.', box))
            try:
                for f, b in was.items():
                    if not os.path.isfile(f) or K.read_bytes(f) != b:
                        K.write_atomic(f, b)
                for n in ['bw_gi_%s.png' % d[1] for d in r['did'] if d[0] == 'new row']:                   # the picture of a gun of your own
                    if os.path.isfile(os.path.join(box, n)):
                        shutil.move(os.path.join(box, n), os.path.join(self.game.mods, PAGE[0], 'images', n))
            except OSError as e2:
                raise Stop(half % (why, 'Putting it back did not work either (%s).' % e2, box))
            self.refresh()
            raise Stop('Undo did not work: %s. Your game is as it was before.' % why)
        r['state'], r['undone'] = 'undone', time.strftime('%Y-%m-%d %H:%M:%S')
        self._save(box, r)
        self.refresh()
        return r


def python():
    """a Python 3.12 with numpy and Pillow: the gun converter needs them and reads its helpers from the tools folder, so it never runs inside an EXE"""
    import bw_paths
    c = [[sys.executable.replace('pythonw.exe', 'python.exe')]] if not bw_paths.frozen() else []
    for a in c + bw_paths.python312_candidates():
        try:
            if _popen(a + ['-c', 'import sys, numpy, PIL; assert sys.version_info[:2] == (3, 12)'], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).wait(60) == 0:
                return a
        except (OSError, subprocess.SubprocessError):
            continue
    raise Stop('Converting and building need Python 3.12 with numpy and Pillow on this PC. Install and Remove work without it.')


def _popen(cmd, **kw):
    """a real other program, also from an EXE: without the EXE's own Python stand-in (bw_paths) and without its DLL folder and Tk settings"""
    p = subprocess.Popen
    while getattr(p, '_bw_shim', False):
        p = p.__mro__[1]
    env = {k: v for k, v in os.environ.items() if k not in ('TCL_LIBRARY', 'TK_LIBRARY', 'PYTHONHOME', 'PYTHONPATH') and not k.startswith('_PYI')}
    env.update(PYTHONIOENCODING='utf-8', PYTHONUNBUFFERED='1', PYTHONDONTWRITEBYTECODE='1')
    mei = getattr(sys, '_MEIPASS', None)
    dll = None
    if mei and os.name == 'nt':
        import ctypes
        dll = ctypes.windll.kernel32.SetDllDirectoryW
        dll(None)
    try:
        return p(cmd, env=env, stdin=subprocess.DEVNULL, creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0), **kw)
    finally:
        if dll:
            dll(ctypes.c_wchar_p(mei))


def guns_job(args, built, log=print):
    """run the gun converter part of this file (gunlist / convert / build) as its own program -> its answer. Its lines go to log"""
    import bw_paths
    me = os.path.join(bw_paths.workbench(), 'tools', 'bw_armory_core.py')
    if not os.path.isfile(me):
        raise Stop('Converting needs the Blackwing tools folder (%s is not there). Set the workbench in Settings.' % me)
    p = _popen(python() + ['-B', '-X', 'utf8', me] + list(args) + ['--built', built], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding='utf-8', errors='replace', cwd=os.path.dirname(me))
    out, last = None, ''
    with p.stdout:
        for line in p.stdout:
            line = line.rstrip()
            if line.startswith('BW_RESULT '):
                out = json.loads(line[10:])
            elif line:
                last = line
                log(line)
    if p.wait() or out is None:
        raise Stop(out['no'] if out and 'no' in out else last[-400:] or 'It stopped without saying why.')
    return out['r']


def _job(cmd, what, built):
    """the other side of guns_job, in the converter's own process"""
    def say(*t):
        print(' '.join(str(x) for x in t), flush=True)
    try:
        O = importlib.import_module('own_weapon')          # by name: PyInstaller must not pack it (it only works from the tools folder)
        pl = O.Place(built)
        if cmd == 'build':
            r = build_mine(what, say, pl)
        elif cmd == 'gunlist':
            r = [{k: g[k] for k in ('key', 'shown', 'weapon', 'title', 'pack', 'class')} for g in O.Library(pl, say).guns]
        else:
            def made():
                return {k: os.path.getmtime(pl.gun(k) + '/gun.json') if os.path.isfile(pl.gun(k) + '/gun.json') else 0 for k in O.picks(pl)['guns']}
            before = made()
            row = O.add(what, pl, None, say)
            r = sorted((k for k, t in made().items() if before.get(k) != t), key=lambda k: k in before)        # new ones, then converted again
            if not r and not row.get('pack'):                             # it was converted before and nothing changed: still say which gun it is
                g = O.picks(pl)['guns']
                r = [what] if what in g else [k for k in g if g[k] == row][:1]
        out, code = {'r': r}, 0
    except (ValueError, RuntimeError, OSError) as e:                      # own_weapon.Bad and Stop are among them; their text is for the owner
        out, code = {'no': str(e)}, 1
    print('BW_RESULT ' + json.dumps(out), flush=True)
    return code


def permission():
    """(may own guns be built now, a sentence with the date). Reads the owner's approval file and changes nothing; the check that counts is in custom_ff_core"""
    import bw_paths
    try:
        j = K.read_json(os.path.join(bw_paths.workbench(), 'data', 'authorization', 'owner_approval.json'))
        end = datetime.datetime.fromisoformat(j['expires_at'])
    except (OSError, ValueError, KeyError, TypeError):
        return False, 'There is no permission to build here. Only you can give it.'
    when = '%d %s' % (end.day, end.strftime('%B %Y, %H:%M'))
    if j.get('authorized') is not True:
        return False, 'Your permission to build is switched off. Only you can give it again.'
    if datetime.datetime.now(end.tzinfo) > end:
        return False, 'Your permission to build ended on %s. Only you can renew it. Install and Remove still work.' % when
    return True, 'You allowed building until %s. After that only you can renew it.' % when


def build_mine(key=None, log=print, pl=None):
    """your converted guns -> finished packs (bw_own_guns_<n>). key = only the pack of that gun. Needs BO7's linker: the owner's build approval, the build lock
    and Gaming Mode are checked where the linker starts (custom_ff_core). Nothing goes into the game here. -> own_weapon.build_packs: {'pack', 'built', 'left_out',
    'waiting', 'no_hands'}; an asked gun that is in no finished pack afterwards is always an error with its reason, never an empty answer"""
    O = importlib.import_module('own_weapon')          # by name: PyInstaller must not pack it (it only works from the tools folder)
    pl = pl or O.Place()
    try:
        r = O.build_packs(key, pl, log)
    except ValueError as e:                            # own_weapon.Bad: its text is for the owner
        raise Stop(str(e))
    except RuntimeError as e:
        ok, say = permission()
        if not ok and 'refus' in str(e).lower():
            raise Stop('Nothing was built. ' + say)
        raise Stop('The pack could not be built: ' + str(e)[-400:])
    if key and not (r['pack'] and os.path.isfile(os.path.join(pl.ff, r['pack'], 'mod.ff')) and key in pack_guns(os.path.join(pl.ff, r['pack']))):
        raise Stop('The pack was not built: there is no finished pack with this gun.')
    return r


def own_rows(k, own):
    """(script lines, class page line, icon) of a converted gun of your own, from its gun.json. The same fields as bo3_weapon_pack.script writes"""
    d = os.path.join(own, k)
    try:
        j = K.read_json(os.path.join(d, 'gun.json'))
        f, x = j['facts'], j['model']
        def clean(t):
            return re.sub(r'[^A-Za-z0-9 .,\'&+\-/()]', '', str(t)).strip()[:40]
        name = clean(f['name']) or k
        n = [f['rpm'], f['clip'], f['reserve'], round(f.get('reload_ms', 2500) / 100) if 'reload_ms' in f else f['reload'], f['pellets'], f['spread'], f['damage'],
             round(x['muzzle'][0]), round(x['sight'] * 10), round(-x['back']), round(f.get('head', 2) * 10)]
        n = ' '.join('%d' % v for v in n)
        kind, tab = str(f['kind']), str(f.get('tab') or 'own')
        if not re.match(r'^[a-z]$', kind) or not KEY.match(k):
            raise ValueError('kind')
        s = ['    bw_rg_add("%s", "%s", "%s", "%s", "-", "p");' % (k, name, kind, n)]
        if f.get('view'):                                                   # own_weapon.build_zone writes it when the pack has the gun in hands; it must stand right behind its bw_rg_add
            if not VIEW.match(str(f['view'])):
                raise ValueError('view')
            s.append('    bw_rg_view("%s", "%s");' % (k, f['view']))
        if f.get('pap_name'):
            s.append('    bw_rg_upg("%s", "%s", "%d %d %d %s");' % (k, clean(f['pap_name']), f['pap_clip'], f['pap_reserve'], f['pap_damage_x10'], 'p' if f.get('can_pap') else '-'))
    except (OSError, ValueError, KeyError, TypeError, IndexError) as e:
        raise Stop('The gun file of %s is not complete (%s). Convert it again.' % (k, e))
    if tab not in dict(TABS):
        tab = 'own'
    about = 'Magazine %d, spare shots %d, %d shots a minute. Converted by you.' % (f['clip'], f['reserve'], f['rpm'])
    icon = os.path.join(d, 'icon.png')
    return s, '    { "%s", "%s", "%s", "%s" },' % (k, tab, name, about), icon if os.path.isfile(icon) else None


SAY = {'in': 'in your game', 'out': 'taken out', 'packoff': 'pack is off', 'ready': 'ready to install', 'converted': 'converted, not built', 'none': 'no pack'}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('cmd', choices=['list', 'plan', 'install', 'remove', 'tidy', 'sounds', 'undo', 'gunlist', 'convert', 'build'], help='gunlist, convert and build are what the window runs for your own guns')
    ap.add_argument('guns', nargs='*')
    ap.add_argument('--root', help='the folder that holds cod25')
    ap.add_argument('--built', help='the folder with the finished packs')
    a = ap.parse_args(argv)
    if a.cmd in ('gunlist', 'convert', 'build'):
        if a.cmd == 'convert' and len(a.guns) != 1:
            ap.error('convert needs one gun name or folder')
        return _job(a.cmd, a.guns[0] if a.guns else None, a.built)
    try:
        r = Armory(K.Game(a.root), a.built)
        r.refresh()
        if a.cmd == 'list':
            n = {}
            for g in r.guns.values():
                n[g['state']] = n.get(g['state'], 0) + 1
                print('%-14s %-22s %s' % (g['key'], g['name'], ', '.join([SAY[g['state']]] + r.notes(g['key']))))
            print(', '.join('%d %s' % (v, SAY[s]) for s, v in n.items()))
            for m, (p, z) in r.room().items():
                print('%-16s %s of %s points, %d packs' % (m, format(p, ','), format(K.POINTS, ','), z))
            if r.problem:
                print(r.problem)
            n = len(r.untidy())
            if n:
                print("%d rows of BO7's class page do not fit what is loaded (tidy)" % n)
            n = len(r.silent())
            if n:
                print('%d guns on the gun list are silent and can get a sound (sounds)' % n)
        elif a.cmd == 'tidy':
            r.tidy()
        elif a.cmd == 'sounds':
            r.give_sounds()
        elif a.cmd == 'undo':
            x = r.undo()
            print('Undone: %s %s' % (x['what'], ', '.join(x['guns'])))
        for k in a.guns if a.cmd not in ('list', 'undo', 'tidy', 'sounds') else ():
            if a.cmd == 'plan':
                p = r.plan(k)
                print('%s: %s' % (p['name'], p['no'] or ' + '.join(' '.join(str(y) for y in s) for s in p['steps'])))
                for s in p['say']:
                    print('   ' + s)
            else:
                getattr(r, a.cmd)(k)
        return 0
    except Stop as e:
        print(e)
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
