r"""The Armory of the Blackwing Weapon Tool, without a window: which BO3 guns are really in your game, and put one in / take it out / undo.

    py -3.12 tools\bw_armory_core.py list                     every gun and its real state
    py -3.12 tools\bw_armory_core.py plan ak74u               what Install would do (writes nothing)
    py -3.12 tools\bw_armory_core.py install ak74u [mp400]    do it (BO7 closed)
    py -3.12 tools\bw_armory_core.py remove ak74u
    py -3.12 tools\bw_armory_core.py undo

A gun is in the game when three things are true: its pack (a mod folder whose mod.ff holds the model bw_g_<key>) is installed and switched on, its
row in the live gun script is on, and Stock Mod Zones is there. Everything here is read from the game folder itself, nothing is assumed.

The live gun script and class page carry fixes made by hand after they were generated. They are NEVER generated again here: one row is switched
off by a mark in front of it (//BWOFF, --BWOFF) and on by taking the mark away.
Packs go in through kronos_merge_core (checks, backup, limits, undo). This module never runs the linker: a gun without a finished pack says so.
"In your game" means the files are in place and on. Only a match shows how it plays.
"""
import argparse
import importlib
import json
import os
import re
import shutil
import subprocess
import sys
import time
import uuid

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
import kronos_merge_core as K  # noqa: E402

Stop = K.Stop
SCRIPT = ('blackwing_bo3guns', 'scripts/zm_blackwing_bo3guns.gsc')
PAGE = ('bw_class_guns', 'lua/bw_class_guns_post.lua')
GUN_MAPS = ['zm_sat_firefly', 'zm_sat_ruby', 'zm_sat_mantis', 'zm_sat_scarab']
MAP_NAMES = {'zm_sat_firefly': 'Ashes of the Damned', 'zm_sat_ruby': 'Astra Malorum', 'zm_sat_mantis': 'Paradox Junction', 'zm_sat_scarab': 'Rex Infernus'}
OURS = re.compile(r'^bw_(own_)?guns_')                                      # packs that may be switched off when their last gun is out
TABS = [('own', 'My guns'), ('wonder', 'Wonder weapons'), ('smg', 'SMGs'), ('ar', 'Assault rifles'), ('shotgun', 'Shotguns'), ('lmg', 'LMGs'),
        ('dmr', 'Marksman rifles'), ('sniper', 'Snipers'), ('pistol', 'Pistols'), ('launcher', 'Launchers'), ('melee', 'Melee')]
ADD = re.compile(r'^([ \t]*)(//BWOFF )?(bw_rg_add\("([a-z0-9_]+)", "([^"\n]*)", "([a-z])", "([^"\n]*)", "([^"\n]*)", "([^"\n]*)"\);)[ \t]*$', re.M)
ROW = re.compile(r'^([ \t]*)(--BWOFF )?(\{ "([a-z0-9_]+)", "([a-z]+)", "((?:[^"\\\n]|\\.)*)", "((?:[^"\\\n]|\\.)*)" \},)[ \t]*$', re.M)
KEY = re.compile(r'^[a-z0-9_]{1,40}$')


# ------------------------------------------------------------------------------------------------ rows
def script_rows(text):
    """{key: {name, kind, nums, on}} from the gun script"""
    out = {}
    for m in ADD.finditer(text):
        n = [int(x) for x in m.group(7).split() if x.lstrip('-').isdigit()]
        if m.group(4) not in out or not m.group(2):
            out[m.group(4)] = {'name': m.group(5), 'kind': m.group(6), 'nums': n, 'on': not m.group(2)}
    return out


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
    for last in (ROW if lua else re.compile(r'^[ \t]*(?://BWOFF )?bw_rg_(?:add|view|upg)\("[^\n]*\);[ \t]*$', re.M)).finditer(text):
        pass
    if not last:
        raise Stop('The gun list in your game looks different than expected. Nothing was changed.')
    return text[:last.end()] + ''.join('\n' + r for r in rows) + text[last.end():]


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
def pack_guns(folder):
    """{gun key: points} of a pack folder (bw_models.json), {} = no gun pack"""
    try:
        ms = K.read_json(os.path.join(folder, 'bw_models.json'))['models']
        v = {str(m['name']): int(m.get('verts') or 0) for m in ms}
    except (OSError, ValueError, KeyError, TypeError):
        return {}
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
        self.guns, self.packs, self.problem, self._now = {}, {}, '', None

    def path(self, which):
        return os.path.join(self.game.mods, which[0], *which[1].split('/'))

    def text(self, which):
        with open(self.path(which), encoding='utf-8', newline='') as f:
            return f.read()

    # -------------------------------------------------------------------------------------------- the real state
    def refresh(self):
        """reads everything again. -> list of guns, in the class page's order"""
        g, self.problem, self._now = self.game, '', None
        self.guns, self.packs = {}, {}
        g.ready()
        sw = g.switches()
        try:
            sr = script_rows(self.text(SCRIPT))
        except OSError:
            sr, self.problem = {}, 'The gun script is not in your game (mod %s).' % SCRIPT[0]
        try:
            pr = page_rows(self.text(PAGE))
        except OSError:
            pr = {}
            self.problem = self.problem or 'The class page is not in your game (mod %s).' % PAGE[0]
        for d in (SCRIPT[0], PAGE[0], 'stock_mod_zones'):
            if not self.problem and not (os.path.isdir(os.path.join(g.mods, d)) and g.on(d, sw)):
                self.problem = 'The mod %s is missing or switched off. Without it no BO3 gun shows up.' % d
        for root, where in ((g.mods, 'in'), (self.built, 'built')):
            for d in sorted(os.listdir(root)) if os.path.isdir(root) else ():
                p = os.path.join(root, d)
                if where == 'built' and not OURS.match(d) or not os.path.isfile(os.path.join(p, 'mod.ff')):
                    continue
                ks = pack_guns(p)
                if ks:
                    try:
                        maps = [str(x) for x in K.read_json(os.path.join(p, 'mod.json')).get('zone_maps') or []]
                    except (OSError, ValueError, AttributeError):
                        maps = []
                    self.packs[(where, d)] = {'folder': d, 'path': p, 'guns': ks, 'maps': maps, 'on': where == 'in' and g.on(d, sw), 'points': K.points(p) or 0,
                                              'bytes': os.path.getsize(os.path.join(p, 'mod.ff'))}
        mine = {}
        if os.path.isdir(self.own):
            for k in sorted(os.listdir(self.own)):
                try:
                    f = K.read_json(os.path.join(self.own, k, 'gun.json'))['facts']
                    if KEY.match(k):
                        mine[k] = {'name': str(f.get('name') or k), 'tab': str(f.get('tab') or 'own'), 'facts': f}
                except (OSError, ValueError, KeyError, TypeError, AttributeError):
                    continue
        for k in list(pr) + [k for k in sr if k not in pr] + [k for k in mine if k not in pr and k not in sr]:
            s, p, o = sr.get(k), pr.get(k), mine.get(k)
            on = [x for (w, _d), x in self.packs.items() if w == 'in' and k in x['guns'] and x['on']]
            off = [x for (w, _d), x in self.packs.items() if w == 'in' and k in x['guns'] and not x['on']]
            made = [x for (w, _d), x in self.packs.items() if w == 'built' and k in x['guns']]
            row = bool(s and s['on'])
            state = 'in' if on and row else 'out' if on else 'packoff' if off else 'ready' if made else 'converted' if o else 'none'
            self.guns[k] = {'key': k, 'name': (p or s or o)['name'], 'tab': (p or o or {'tab': 'own'})['tab'], 'nums': s['nums'] if s else [], 'kind': s['kind'] if s else '',
                            'about': p['about'] if p else '', 'state': state, 'row': row, 'rows': bool(s), 'on': on, 'off': off, 'made': made, 'mine': bool(o), 'image': self.picture(k)}
        return list(self.guns.values())

    def picture(self, k):
        for p in (os.path.join(self.game.mods, PAGE[0], 'images', 'bw_gi_%s.png' % k), os.path.join(self.built, '_gun_icons2', 'bw_gi_%s.png' % k), os.path.join(self.own, k, 'icon.png')):
            if os.path.isfile(p):
                return p

    def now(self):
        """{map: (points, packs)} of what is on; looked up once after each refresh"""
        if self._now is None:
            self._now = K.load_after([], self.game)['maps']
        return self._now

    def room(self):
        """{map: (points used, packs on)} of the maps that carry guns"""
        a = self.now()
        return {m: a.get(m, a.get('every map', (0, 0))) for m in GUN_MAPS}

    def newer(self, k):
        """the finished pack that is newer than the one in the game (same folder, other bytes), or None"""
        for x in self.guns[k]['on']:
            b = self.packs.get(('built', x['folder']))
            if b and OURS.match(x['folder']) and k in b['guns']:
                p, q = os.path.join(b['path'], 'mod.ff'), os.path.join(x['path'], 'mod.ff')
                if os.path.getmtime(p) > os.path.getmtime(q) + 2 and (os.path.getsize(p) != os.path.getsize(q) or K.sha(p) != K.sha(q)):
                    return b
        return None

    # -------------------------------------------------------------------------------------------- what Install would do
    def plan(self, k):
        """{'steps': [...], 'say': [...], 'no': why not | None}. Writes nothing."""
        x = self.guns.get(k)
        if not x:
            raise Stop('There is no gun "%s".' % k)
        p = {'key': k, 'name': x['name'], 'steps': [], 'say': [], 'no': None}
        if self.problem:
            p['no'] = self.problem
            return p
        if x['state'] == 'in':
            n = self.newer(k)
            if n:
                p['steps'].append(('update', n['folder']))
                p['say'].append('A newer pack of it goes in. The old one is kept.')
            else:
                p['no'] = '%s is in your game already.' % x['name']
            return p
        if not x['on']:
            why = []
            for q in sorted(x['off'], key=lambda q: q['points']):
                fit, over = self.fits(q, q['maps'] or GUN_MAPS)
                if fit:
                    p['steps'].append(('on', q['folder'], fit if over else None))
                    self.also(p, q, k)
                    if over:
                        p['say'].append(self.only(fit, q['maps'] or GUN_MAPS, over))
                    break
                why.append(over)
            else:
                for q in sorted(x['made'], key=lambda q: q['points']):
                    old = self.packs.get(('in', q['folder']))
                    if old:                                                 # the pack got this gun after it went in: the newer pack replaces it
                        if any(self.now().get(m, (0, 0))[0] + q['points'] - (old['points'] if old['on'] else 0) > K.POINTS for m in old['maps'] or GUN_MAPS):
                            why.append('The newer pack %s is too big for the maps it is on now.' % q['folder'])
                            continue
                        p['steps'].append(('update', q['folder']))
                        p['say'].append('A newer pack of your guns goes in. The old one is kept.')
                        break
                    fit, over = self.fits(q, GUN_MAPS)
                    if fit:
                        p['steps'].append(('add', q['folder'], fit))
                        self.also(p, q, k)
                        if over:
                            p['say'].append(self.only(fit, GUN_MAPS, over))
                        break
                    why.append(over)
                else:
                    p['no'] = why[0] if why else ('%s is converted, but its pack is not built yet. Press Build in Convert first.' % x['name'] if x['mine']
                                                  else 'There is no finished pack with %s.' % x['name'])
                    return p
        if x['rows'] and not x['row']:
            p['steps'].append(('row', k, True))
        elif not x['rows']:
            p['steps'].append(('new row', k))
        return p

    def only(self, fit, maps, over):
        return 'Works on %s only. %s' % (words(MAP_NAMES.get(m, m) for m in fit), over)

    def also(self, p, q, k):
        more = [self.guns[a]['name'] for a in q['guns'] if a != k and a in self.guns and self.guns[a]['row'] and not self.guns[a]['on']]
        if more:
            p['say'].append('Its pack also brings %s.' % (', '.join(more) if len(more) < 7 else ', '.join(more[:6]) + ' and %d more' % (len(more) - 6)))

    def fits(self, q, maps):
        """([maps where the pack still fits], a sentence about the first one where it does not)"""
        now, ok, over = self.now(), [], ''
        for m in maps:
            pts, n = now.get(m, now.get('every map', (0, 0)))
            if pts + q['points'] > K.POINTS:
                over = over or 'No room on %s: %s points are free, this pack needs %s. Take other models out first.' % (MAP_NAMES.get(m, m), format(max(0, K.POINTS - pts), ','), format(q['points'], ','))
            elif n + 1 > K.ZONES:
                over = over or 'No room on %s: %d model packs are on, that is the most it takes.' % (MAP_NAMES.get(m, m), n)
            else:
                ok.append(m)
        return ok, over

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
        self._write(SCRIPT, set_row(self.text(SCRIPT), k, on), box)
        self._write(PAGE, set_row(self.text(PAGE), k, on, True), box)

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
        box, rec = self._start('update' if p['steps'][0][0] == 'update' else 'install', [k])
        rec['name'] = p['name']

        def did(*a):
            rec['did'].append(list(a))
            self._save(box, rec)

        def work():
            for s in p['steps']:
                if s[0] == 'on':
                    log('Switching on ' + s[1])
                    if s[2]:
                        did('maps', s[1], self.packs[('in', s[1])]['maps'])
                        self._maps(s[1], s[2], box)
                    did('switch', {f: self.game.switches().get(f) for f in (s[1],)})
                    self.game.switch({s[1]: True})
                elif s[0] in ('add', 'update'):
                    b = self.packs[('built', s[1])]
                    log('Checking the pack ' + s[1])
                    m = self._staged(b['path'], s[1], s[2] if s[0] == 'add' else self.packs[('in', s[1])]['maps'], box)
                    r = K.add([m], self.game, s[1], log, by='weapon tool')
                    did('merge', r['id'])
                    shutil.rmtree(os.path.join(box, 'pack'), ignore_errors=True)    # our own checked copy; the game and the finished pack both have it
                elif s[0] == 'row':
                    log('Putting %s on the gun list' % p['name'])
                    did('row', s[1], False)
                    self._rows(s[1], True, box)
                elif s[0] == 'new row':
                    log('Writing %s on the gun list' % p['name'])
                    self.new_row(s[1], box, did)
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
            rec['did'].append(['row', k, True])
            self._save(box, rec)
            self._rows(k, False, box)
            rows = script_rows(self.text(SCRIPT))
            for q in x['on']:                                               # the last gun of one of our packs: the pack goes off, its memory is free
                if OURS.match(q['folder']) and not any(rows.get(a, {}).get('on') for a in q['guns']):
                    log('Switching off %s, no gun of it is used' % q['folder'])
                    rec['did'].append(['switch', {q['folder']: self.game.switches().get(q['folder'])}])
                    self._save(box, rec)
                    self.game.switch({q['folder']: False})
        return self._guard(box, rec, work, log)

    def new_row(self, k, box, did):
        """a gun of your own that the gun list does not know yet"""
        s, page, icon = own_rows(k, self.own)
        img = os.path.join(self.game.mods, PAGE[0], 'images', 'bw_gi_%s.png' % k)
        did('new row', k, bool(icon and not os.path.exists(img)))
        if icon and not os.path.exists(img):
            os.makedirs(os.path.dirname(img), exist_ok=True)
            shutil.copyfile(icon, img)
        self._write(SCRIPT, add_rows(self.text(SCRIPT), s), box)
        self._write(PAGE, add_rows(self.text(PAGE), [page], True), box)

    # -------------------------------------------------------------------------------------------- taking it back
    def _reverse(self, rec, box, log):
        for d in reversed(rec['did']):
            if d[0] == 'switch':
                self.game.switch(d[1])
            elif d[0] == 'maps':
                self._maps(d[1], d[2], box)
            elif d[0] == 'row':
                self._rows(d[1], d[2], box)
            elif d[0] == 'new row':                                         # exactly the lines that were written go; changed since = only switched off
                s, page, _icon = own_rows(d[1], self.own)
                for which, rows in ((SCRIPT, s), (PAGE, [page])):
                    t = self.text(which)
                    b = ''.join('\n' + r for r in rows)
                    self._write(which, t.replace(b, '', 1) if b in t else set_row(t, d[1], False, which is PAGE), box)
                img = os.path.join(self.game.mods, PAGE[0], 'images', 'bw_gi_%s.png' % d[1])
                if len(d) > 2 and d[2] and os.path.isfile(img):
                    shutil.move(img, os.path.join(box, os.path.basename(img)))
            elif d[0] == 'merge':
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

    def undo(self, log=print):
        """the last thing done here goes back"""
        self.game.ready()
        self.game.closed()
        r = next((r for r in self.history() if r['state'] == 'in'), None)
        if not r:
            raise Stop('There is nothing to undo.')
        box = os.path.join(self.keep, r['id'])
        self._reverse(r, box, log)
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
            before = set(O.picks(pl)['guns'])
            O.add(what, pl, None, say)
            r = sorted(set(O.picks(pl)['guns']) - before)
        out, code = {'r': r}, 0
    except (ValueError, RuntimeError, OSError) as e:                      # own_weapon.Bad and Stop are among them; their text is for the owner
        out, code = {'no': str(e)}, 1
    print('BW_RESULT ' + json.dumps(out), flush=True)
    return code


def build_mine(key=None, log=print, pl=None):
    """your converted guns -> finished packs (bw_own_guns_<n>). Needs BO7's linker: the owner's build approval, the build lock and Gaming Mode are
    checked where the linker starts (custom_ff_core) and stop it with their own words. Nothing goes into the game here. -> the packs that were built"""
    O = importlib.import_module('own_weapon')          # by name: PyInstaller must not pack it (it only works from the tools folder)
    pl = pl or O.Place()
    p = O.picks(pl)
    if key and key not in p['guns']:
        j = O.load(pl.gun(key) + '/gun.json')
        if not j:
            raise Stop('The files of %s are gone. Convert it again.' % key)
        p['guns'][key] = {'weapon': j['weapon'], 'from': j['from'], 'name': j['facts']['name'], 'notes': j['notes']}
    own = [k for k, g in p['guns'].items() if not g.get('pack') and os.path.isfile(pl.gun(k) + '/gun.json')]
    if not own:
        raise Stop('You have no converted gun yet. Pick one in Convert first.')
    mpx, done = {k: O.gun_mpx(pl.gun(k)) for k in own}, []
    limit = {z: x['limit'] for z, x in p['zones'].items() if x.get('limit')}
    for _try in range(12):
        plan, again = O.share({z: x['guns'] for z, x in p['zones'].items()}, own, mpx, limit), False
        for z, keys in plan.items():
            st = O.stamp_of(keys, pl)
            if (p['zones'].get(z) or {}).get('stamp') == st and os.path.isfile('%s/bw_own_guns_%s/mod.ff' % (pl.ff, z)):
                continue
            log('Building pack %s: %s' % (z, ', '.join(p['guns'][k]['name'] for k in keys)))
            try:
                O.build_zone(z, keys, pl, log)
            except (RuntimeError, O.C.BadInput) as e:
                if not O.too_big(e) or len(keys) < 2:
                    raise Stop('The pack could not be built: ' + str(e)[-400:])
                keep = keys[:max(1, len(keys) * 3 // 4)]
                limit[z] = sum({a: b for k in keep for a, b in mpx[k].items()}.values()) + .01
                p['zones'][z] = {'guns': keep, 'limit': limit[z]}
                log('Pack %s is full, the other guns go into the next one' % z)
                again = True
                break
            p['zones'][z] = {'guns': keys, 'stamp': st, **({'limit': limit[z]} if z in limit else {})}
            O.save(pl.picked, p)
            done.append('bw_own_guns_' + z)
        if not again:
            break
    O.save(pl.picked, p)
    return done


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
    ap.add_argument('cmd', choices=['list', 'plan', 'install', 'remove', 'undo', 'gunlist', 'convert', 'build'], help='gunlist, convert and build are what the window runs for your own guns')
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
                print('%-14s %-22s %s' % (g['key'], g['name'], SAY[g['state']]))
            print(', '.join('%d %s' % (v, SAY[s]) for s, v in n.items()))
            for m, (p, z) in r.room().items():
                print('%-16s %s of %s points, %d packs' % (m, format(p, ','), format(K.POINTS, ','), z))
            if r.problem:
                print(r.problem)
        elif a.cmd == 'undo':
            x = r.undo()
            print('Undone: %s %s' % (x['what'], ', '.join(x['guns'])))
        for k in a.guns if a.cmd not in ('list', 'undo') else ():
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
