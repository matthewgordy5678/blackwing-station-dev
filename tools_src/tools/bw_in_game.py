"""Is every tool's work really in the game, and one button that puts in what is missing and fits. No window here.

    py -3.12 bw_in_game.py            the list: every tool's part, in the game / switched off / missing
    py -3.12 bw_in_game.py plan       what the button would do (changes nothing)

The Kronos Merge Tool shows this as "My tools". It looks at the game folder each time, never at a saved list. The button
does two things: the script maker's changes that are not in the game yet go in (gsc_bundle, with its own checks and
backup), and a switched-off part of a tool goes on when it fits. A part that does not fit is left alone and says why.
"In the game" means the files are there and switched on. It does not say that anybody played it.
"""
import glob
import json
import os
import re
import sys
import time
import uuid

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import kronos_merge_core as K  # noqa: E402

MAIN = 'blackwing_menu'
MAPS = {'zm_sat_firefly': 'Ashes', 'zm_sat_ruby': 'Astra Malorum', 'zm_sat_mantis': 'zm_sat_mantis', 'zm_sat_scarab': 'zm_sat_scarab'}
# a part made of many packs: one of them on = the part is in the game
SETS = {'bw_own_theater_out': r'bw_own_(?!harvest|chars|nacht)[a-z0-9_]+_(out|floor|things|[0-9][0-9])$', 'bw_own_chars_loose01': r'bw_own_chars_(loose)?\d\d$', 'bw_own_chars_01': r'bw_own_chars_(loose)?\d\d$'}
# one pack of a map that is made of many: never switched on alone, half a map is no map
PIECE = r'bw_own_(?!chars)[a-z0-9_]+_(out|floor|sky|things|coll[a-z0-9_]*|tex[a-z0-9_]*|guns[a-z0-9_]*|[0-9][0-9])$'
WORD = {'on': 'In your game', 'off': 'Switched off', 'missing': 'Not there', 'helper': 'Helper'}


def _read(p):
    try:
        with open(p, encoding='utf-8', errors='replace') as f:
            return f.read()
    except OSError:
        return ''


def _names():
    """tool id -> its name, from the tools' own registry (an EXE without the project shows the ids as words)"""
    dirs = [os.path.join(HERE, 'registry')]
    try:
        import bw_paths
        dirs.append(os.path.join(bw_paths.workbench(), 'tools', 'registry'))
    except Exception:  # noqa: BLE001 - only names
        pass
    for d in dirs:
        out = {}
        for f in glob.glob(os.path.join(d, '*.json')):
            try:
                j = K.read_json(f)
                out[j['id']] = j.get('name') or j['id']
            except (OSError, ValueError, KeyError, TypeError):
                continue
        if out:
            return out
    return {}


class Look:
    """one look at the game folder"""

    def __init__(self, game):
        self.g, self.sw = game, game.switches()
        self.folders = game.folders()
        self._live = self._now = self._text = None

    def on(self, d):
        return self.g.on(d, self.sw)

    @property
    def live(self):
        if self._live is None:
            self._live = {d.lower(): self.g.facts(d) for d in self.folders}
            self._own = K.custom_scripts(self.g)
            self._now = K.load_after([], self.g, self.sw, self._live, self._own)
        return self._live

    def scripts(self):
        """the text of every script Kronos would run from the mods that are on"""
        if self._text is None:
            self._text = {}
            for d in self.folders:
                for p in glob.glob(os.path.join(glob.escape(os.path.join(self.g.mods, d)), 'scripts', '*.gsc')):
                    self._text[(d, os.path.basename(p).lower())] = _read(p)
        return self._text

    # -- one part: (state, folders it is about, words)
    def part(self, kind, arg):
        if kind == 'none':
            return 'helper', [], ''
        if kind == 'gsc':
            return self.gsc(arg)
        if kind == 'mod':
            pat = SETS.get(arg)
            have = [d for d in self.folders if (re.match(pat, d) if pat else d.lower() == arg.lower())]
            on = [d for d in have if self.on(d)]
            return ('on', on, ', '.join(on[:3])) if on else ('off', have, arg) if have else ('missing', [], 'There is no %s in your mods folder' % arg)
        if kind == 'text':
            hit = [d for (d, _n), t in self.scripts().items() if arg in t]
            for d in self.folders:
                for p in glob.glob(os.path.join(glob.escape(os.path.join(self.g.mods, d)), 'lua', '*.lua')):
                    if d not in hit and arg in _read(p):
                        hit.append(d)
            return self.where(hit, 'No mod has it')
        p = arg.replace('/', os.sep)
        if os.path.isabs(p):
            return ('helper', [], '') if glob.glob(p) else ('missing', [], '%s is not on this PC' % arg)
        hits = glob.glob(os.path.join(glob.escape(self.g.kronos), p))
        return self.where([os.path.relpath(h, self.g.mods).split(os.sep)[0] for h in hits], 'There is no %s' % os.path.basename(arg))

    def where(self, dirs, none):
        dirs = sorted(set(dirs))
        on = [d for d in dirs if self.on(d)]
        return ('on', on, ', '.join(on[:3])) if on else ('off', dirs, ', '.join(dirs[:3])) if dirs else ('missing', [], none)

    def gsc(self, name):
        n = name.lower()
        own = [d for (d, f) in self.scripts() if f == n]
        src = _read(os.path.join(self.g.mods, MAIN, 'gsc_src', name))
        if src:
            import bw_gsc_live_map as GM
            for m in GM.markers(src):
                q = re.compile(r'^\s*(?:autoexec\s+)?%s\s*\([^)]*\)\s*\{?\s*$' % re.escape(m), re.M)
                own += [d for (d, f), t in self.scripts().items() if d == MAIN and f != n and q.search(t)]
        return self.where(own, '%s is not in a script of the game' % name if not src else 'It is made, but not in a script of the game yet')

    # -- would it fit
    def fits(self, folder):
        """'' when the mod can go on next to what is on now, else why not"""
        f = dict(self.live[folder.lower()], turn_on=[])
        if f['problem']:
            return 'It cannot be used: ' + f['problem'] + '.'
        if re.match(PIECE, folder.lower()):
            return 'It is one part of a whole map. Pick the map you want to play in One-Click Map.'
        if f.get('own_map'):
            return 'It is a whole map. Pick the map you want to play yourself.'
        for q in f['requires']:
            r = self.live.get(q.lower())
            if not r:
                return 'It needs the mod "%s", which you do not have.' % q
            if not self.on(r['folder']):
                return 'It needs "%s", which is off.' % r['name']
        for k, o in self.live.items():
            if k != folder.lower() and self.on(o['folder']):
                same = sorted(f['scripts'] & o['scripts'] | f['lua'] & o['lua'])
                if same:
                    return '"%s" has a file with the same name (%s).' % (o['name'], os.path.basename(same[0]))
        after = K.load_after([f], self.g, self.sw, self.live, self._own)
        if after['scripts'] > K.SCRIPTS:
            return 'Kronos takes %d scripts and you have %d on.' % (K.SCRIPTS, self._now['scripts'])
        for m, (p, z) in sorted(after['maps'].items()):
            p0, z0 = self._now['maps'].get(m, (0, 0))
            if z > K.ZONES and z > z0:
                return '%s is full: %d of %d model packs are on. Switch some off first.' % (MAPS.get(m, m), z0, K.ZONES)
            if p > K.POINTS and p > p0:
                return '%s would get too many models: %s points, %s is the most.' % (MAPS.get(m, m), format(p, ','), format(K.POINTS, ','))
        return ''


def scripts_waiting(game):
    """reasons why the made scripts are not the ones in the game ([] = they are). None = scripts are not made on this PC"""
    import gsc_bundle as B
    if os.path.normcase(os.path.abspath(B.KRONOS)) != os.path.normcase(game.kronos) or not os.path.isfile(B.STATE) or not os.path.isdir(B.SCRIPTS):
        return None
    return B.stale()


def look(game):
    """-> {'rows': [...], 'scripts': reasons or None, 'todo': [folders the button switches on]}"""
    import bw_tool_landing as T
    game.ready()
    s, names, rows, memo = Look(game), _names(), [], {}
    for tid, (what, kind, arg) in T.TABLE.items():
        if names and tid not in names:
            continue
        if (kind, arg) not in memo:
            memo[kind, arg] = s.part(kind, arg)
        st, dirs, words = memo[kind, arg]
        r = {'id': tid, 'name': names.get(tid) or tid.replace('_', ' ').title(), 'what': what, 'state': st, 'folders': dirs, 'words': words, 'why': ''}
        if st == 'off':
            r['folders'] = [arg] if arg in dirs else dirs[:1]
            r['why'] = s.fits(r['folders'][0])
        rows.append(r)
    todo = []
    for r in rows:
        if r['state'] == 'off' and not r['why'] and r['folders'][0] not in todo:
            todo.append(r['folders'][0])
    ok = []                                                                 # each fits alone; do they fit together
    for d in todo:
        f = dict(s.live[d.lower()], turn_on=[])
        a = K.load_after(ok + [f], game, s.sw, s.live, s._own)
        if a['scripts'] <= K.SCRIPTS and all((z <= K.ZONES or z <= s._now['maps'].get(m, (0, 0))[1]) and (p <= K.POINTS or p <= s._now['maps'].get(m, (0, 0))[0])
                                             for m, (p, z) in a['maps'].items()):
            ok.append(f)
        else:
            for r in rows:
                if r['state'] == 'off' and r['folders'][0] == d:
                    r['why'] = 'It does not fit together with the others that go on.'
    return {'rows': sorted(rows, key=lambda r: r['name'].lower()), 'scripts': scripts_waiting(game), 'todo': [f['folder'] for f in ok]}


def put_in(game, folders, scripts=False, log=print):
    """the button. scripts=True: the made scripts go in first. Then the folders go on. -> the receipt (History can undo the switches)"""
    game.ready()
    game.closed()
    now = look(game)
    bad = [d for d in folders if d not in now['todo']]
    if bad:
        raise K.Stop('%s does not fit any more. Look again first.' % bad[0])
    if not folders and not (scripts and now['scripts']):
        raise K.Stop('Everything that fits is in the game already.')
    kept = ''
    if scripts and now['scripts']:
        import gsc_bundle as B
        log('Checking and writing the scripts (this takes a few minutes)')
        r = B.install()
        if not r.get('ok'):
            raise K.Stop('A script did not pass its check, so nothing was changed. Open the GSC Bundler to see which one.')
        kept = str(r.get('backup') or '')
    if not folders:
        return {'scripts': kept, 'mods': [], 'state': 'in'}
    game.closed()
    os.makedirs(game.keep, exist_ok=True)
    rid = K.new_id(game.keep)
    rec = {'format': 'blackwing_kronos_merge/1', 'id': rid, 'when': time.strftime('%Y-%m-%d %H:%M:%S'), 'sent': 'My tools', 'state': 'started', 'mods': [], 'switched': {}, 'by': '',
           'title': 'Switched on: ' + ', '.join(folders), 'scripts': kept}
    p = os.path.join(game.keep, rid, 'receipt.json')
    os.makedirs(os.path.dirname(p))
    sw = game.switches()
    rec['switched'] = {d: sw.get(d) for d in folders}
    K.write_atomic(p, json.dumps(rec, indent=1).encode('utf-8'))
    log('Switching on ' + ', '.join(folders))
    game.switch({d: True for d in folders})
    rec['state'] = 'in'
    K.write_atomic(p, json.dumps(rec, indent=1).encode('utf-8'))
    return rec


def main(argv=None):
    a = sys.argv[1:] if argv is None else argv
    r = look(K.Game())
    if a[:1] == ['plan']:
        print('scripts:', 'not made on this PC' if r['scripts'] is None else r['scripts'] or 'the newest ones are in the game')
        print('switch on:', ', '.join(r['todo']) or 'nothing')
        return 0
    for st in ('off', 'missing', 'on', 'helper'):
        rows = [x for x in r['rows'] if x['state'] == st]
        print('\n%s: %d' % (WORD[st], len(rows)))
        for x in rows:
            print('  %-40s %s' % (x['name'][:40], (x['why'] or x['words'] or x['what'])[:110]))
    return 0


if __name__ == '__main__':
    sys.exit(main())
