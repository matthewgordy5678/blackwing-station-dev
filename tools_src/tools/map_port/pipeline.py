"""The button: one call that takes a map (BO3, or converted from another game) all the way, picks up where it stopped, and says in plain words what is missing.

Two ways, chosen by itself:
  known   the map is in the installed script already (The Giant, Harvest Feast, Nacht, Kino): its hand-made script part is never made
          again; the tool finds its zone packs, checks them, puts in what is missing and switches them on
  new     every other map, exported from BO3 or brought over by others.py: convert, make the zones, add the map to the installed script and menu, check, install"""
import glob
import os
import re

from . import convert as C
from . import env as V
from . import blockers, gate, gsc, install as I, menu, others, ownhost, ownlevel, walkway, zones as Z
from .env import Stop

STAGES = (('pc', 'Check the PC'), ('source', 'Map files'), ('convert', 'Rooms, collision, walk points'), ('tour', 'Walk test'),
          ('zones', 'Zone files'), ('script', 'Script and menu'), ('level', 'A level of its own'),
          ('walk', 'Zombies walk by themselves'), ('place', 'Its place in BO7'), ('compile', 'Compile'), ('checks', 'All checks'), ('package', 'Kronos package'),
          ('install', 'Into Kronos'))


class Run:
    def __init__(self, E, name, log=print, step=None):
        self.E, self.name, self.log = E, name, log
        self.step_cb = step or (lambda key, state, text='': None)
        self.rows, self.facts, self.stages = [], {}, {}
        self.stop_after = False
        self.own_level = True                 # a level of its own, when that can be made; False = on a BO7 map as before
        self.pick = None                      # pick(text, [(key, name)]) -> key: which of two maps goes off for this one
        self.self_tour = True                 # look-alike maps: test walls, doors and rooms by themselves in the next match
        self.work = C.work_of(E, name)

    def stage(self, key, fn):
        if self.stop_after:
            raise Stop('Stopped by you. Press the button again to go on from here.')
        self.log('== ' + dict(STAGES)[key])
        self.step_cb(key, 'run', '')
        try:
            text = fn() or ''
        except Stop as e:
            self.stages[key] = {'state': 'stopped', 'text': str(e)}
            self.step_cb(key, 'bad', str(e))
            raise
        except Exception as e:
            self.stages[key] = {'state': 'failed', 'text': '%s: %s' % (type(e).__name__, e)}
            self.step_cb(key, 'bad', self.stages[key]['text'])
            raise
        self.stages[key] = {'state': 'done', 'text': text}
        self.step_cb(key, 'ok', text)
        if text:
            self.log('   ' + text)

    def add(self, rows):
        self.rows += rows
        for r in rows:
            if not r['ok']:
                self.log('   %s %s: %s' % ('STOP' if r['must'] else 'note', r['group'], r['text']))
        return gate.passed(rows)

    def report(self, state, why=''):
        d = {'format': 'blackwing_one_click_report/1', 'map': self.name, 'title': self.facts.get('title'), 'way': self.facts.get('way'), 'state': state,
             'why': why, 'at': V.now(), 'stages': self.stages, 'checks': self.rows, 'facts': self.facts,
             'played': 'unknown to this tool: only a match in BO7 shows that the map works'}
        V.jwrite(os.path.join(self.work, 'one_click', 'report.json'), d)
        return d


def installed(E):
    """{map: number} in the installed script ({} = the own-maps mod is not there)"""
    return gsc.maps_in(V.read(E.script)) if os.path.isfile(E.script) else {}


def catalog(E):
    """every map the tool can say something about, without changing anything"""
    ex, have = C.exports(E), installed(E)
    ours = set(gsc.placed_by_us(V.read(E.script))) if have else set()
    others.names(E)
    came = others.marks(E)                    # maps of other games that are in the build already
    out = []
    for n in sorted(set(ex) | set(have), key=lambda q: C.TITLES.get(q, q).lower()):
        w = C.work_of(E, n)
        if n in have and n not in ours:
            state = 'in Kronos'
        elif n in ours:
            state = 'in Kronos (put in by this tool)'
        elif os.path.isfile(C.own(w, n, 'recipe.json')) and not C.offline_missing(E, n, w):
            r = V.jread(C.own(w, n, 'recipe.json'), {}) or {}
            zs = [os.path.join(w, 'out', z, 'mod.ff') for z in r.get('zones') or []]
            state = 'zone files made' if zs and all(os.path.isfile(z) for z in zs) else 'converted, zone files missing'
            if C.room_faults(n, w):
                state = 'made with the old room fault, is made again'
        elif n in came:
            state = 'from %s, not started' % came[n].get('game_name')
        elif n in ex:
            state = 'out of BO3, not converted'
        else:
            state = 'not out of BO3'
        out.append({'map': n, 'title': C.TITLES.get(n, n), 'way': 'known' if n in have and n not in ours else 'new', 'state': state,
                    'packs': Z.installed_for(E.mods, n), **({'other': came[n].get('game_name')} if n in came else {})})
    out += [r for r in others.rows(E) if r['map'] not in have]
    for n in sorted(C.multiplayer(E)):
        out.append({'map': n, 'title': n[3:].replace('_', ' ').title() + ' (multiplayer)', 'way': 'new', 'state': 'multiplayer map, becomes a Zombies map', 'packs': []})
    return out


def _part(text, i):
    """the script text of one map that is in the script"""
    fs = gsc.functions(text)
    return '\n'.join(text[f['start']:f['end']] for n, f in fs.items() if n.startswith('bw_m%d_' % i))


def _known(E, name, text):
    """a map that is in the script: its text, the packs that hold every model it asks for, models nobody has, its floor package"""
    part = _part(text, gsc.maps_in(text)[name])
    dirs, miss = C.find_packs(E, gsc.models(part))
    m = re.search('level[.]bw_m_tiles = "([^"]+)"', part)
    floor = m.group(1) if m else Z.coll_folder(name)
    if os.path.isfile(os.path.join(E.mods, floor, 'mod.ff')):
        dirs[floor] = os.path.join(E.mods, floor)
    # a pack that was built again with fewer, bigger models: the engine skips the old names (bw_a_look asks modelexists first)
    old = [q for q in miss if q.rsplit('_', 1)[0] in dirs]
    return part, dirs, [q for q in miss if q not in old], floor, old


def _new_part(E, name, M, old):
    """the script text of a new map with the next free number, fitted to the installed engine"""
    i = max(gsc.maps_in(old).values(), default=-1) + 1
    arity = len(gsc.functions(old)['bw_kib_wallfrag']['params'])
    part = gate.open_starts(E, gsc.map_text(name, i, V.read(M['data']), M['recipe'], M['coll_folder'], M['cells'], arity, E.tools))[0]
    return gate.firm_starts(E, part, os.path.join(M['collision'], 'mod.ff'))[0]


def _fits(E, text):
    """a guess before the compiler ran: is there room for this script? (compiled it is about 0.95 of its text)"""
    try:
        return gate.passed(gate.memory(E, {}, {('blackwing_own_maps', os.path.basename(E.script)): int(len(text.encode('utf-8')) * .96)})[0])
    except Exception:  # noqa: BLE001 - the real count comes after the compiler
        return True


def packs_in_kronos(E, name):
    if name not in installed(E):
        raise Stop('%s is not in Kronos yet. Run it first.' % C.TITLES.get(name, name))
    _part_, dirs, miss, _floor, _old = _known(E, name, V.read(E.script))
    out = [f for f, p in dirs.items() if V.within(p, E.mods)]
    if miss or len(out) < len(dirs):
        raise Stop('Not every zone pack of %s is in Kronos. Run the map first, it puts in what is missing.' % C.TITLES.get(name, name))
    return out


def _need_kronos(E):
    for p, what in ((E.mods_json, 'mods.json'), (E.script, 'the mod blackwing_own_maps'), (E.menu, 'the mod blackwing_menu')):
        if not os.path.isfile(p):
            raise Stop('%s is not in %s. This tool adds maps to it.' % (what, E.kronos))
    if not os.path.isfile(os.path.join(E.mods, 'stock_mod_zones', 'mod.json')):
        raise Stop('The mod stock_mod_zones is not in Kronos; without it BO7 loads no zone of ours.')


def run(E, name, log=print, confirm=None, step=None, runner=None, rebuild=False, mode='preserve'):
    """All the way to the package; with confirm (a question to the person at the PC) also into Kronos. -> report"""
    R = runner or Run(E, name, log, step)
    V.full_speed()
    if not gsc.NAME.match(name) and not re.match(r'^mp_[a-z0-9_]+$', name):
        raise Stop('%r is no map name (like zm_asylum).' % name)
    try:
        if name.startswith('mp_'):
            R.log('== Multiplayer map to Zombies map')
            R.name = name = C.from_multiplayer(E, name, R.log, rebuild, mode)
            R.work = C.work_of(E, name)
        others.names(E)
        _run(R, confirm, rebuild)
    except Stop as e:
        R.report('stopped', str(e))
        raise
    except Exception as e:
        R.report('failed', '%s: %s' % (type(e).__name__, e))
        raise
    return R.report('installed' if R.facts.get('installed') else 'package ready')


def _run(R, confirm, rebuild):
    E, name, log, F = R.E, R.name, R.log, R.facts
    S = {}                                    # what one stage hands to the next

    def pc():
        _need_kronos(E)
        S['live'] = V.read(E.script)
        have = gsc.maps_in(S['live'])
        S['ours'] = name in gsc.placed_by_us(S['live'])
        F['way'] = 'known' if name in have and not S['ours'] else 'new'
        F['title'] = C.TITLES.get(name) or others.title(E, name) or name
        b = E.game_open()
        if b:
            raise Stop('Not now: %s is running. Close it first; nothing was changed.' % ' and '.join(b))
        I.ready(E)
        hand = R.own_level and ownhost.by_hand(E, name)      # on a BO7 map nothing of that level is touched
        if hand:
            raise Stop('%s has a level of its own that was put in by hand, so this tool does not build over it. "Load this map" switches it on.' % F['title'])
        return '%s: %s' % (F['title'], 'its script is in Kronos already' if F['way'] == 'known' else 'a new map for the installed script')
    R.stage('pc', pc)
    known = F['way'] == 'known'

    def source():
        if known:
            return 'not needed'
        if others.is_one(E, name):            # looked at each time: it may have been converted again since the last run
            glb, R.work = others.begin(E, name, R.work, log)
            F['title'], F['from_game'] = C.TITLES.get(name, name), others.marks(E)[name].get('game_name')
            return '%s, from %s' % (os.path.basename(glb), F['from_game'])
        return os.path.basename(C.source(E, name)) if C.offline_missing(E, name, R.work) or rebuild else 'converted already'
    R.stage('source', source)

    def conv():
        if known:
            return 'not needed'
        bad = C.room_faults(name, R.work)
        if bad:
            F['set_aside'] = bad
            R.work = C.set_aside(E, name, R.work, bad, log)
        if C.offline_missing(E, name, R.work) or rebuild:
            C.offline(E, name, R.work, log, lambda: R.stop_after)
            text = 'made in ' + R.work
        else:
            text = 'there already in ' + R.work
        did = C.finish_floor(E, name, R.work, log)
        return text + (' (%s)' % did if did else '')
    R.stage('convert', conv)

    def tour():
        w = R.work
        rec, sol = C.own(w, name, 'recipe.json'), C.own(w, name, 'solid.json')
        if known and not os.path.isfile(sol):
            w = os.path.join(C.BUILT_BEFORE)
            rec, sol = (os.path.join(w, '_own', name, q) for q in ('recipe.json', 'solid.json'))
        r, s = V.jread(rec), V.jread(sol)
        if not (r and s):
            if known:
                return 'no walk plan on this PC for this map; it is judged by playing it'
            raise Stop('The walk plan of %s is missing.' % F['title'])
        rows, F['tour'] = gate.tour(r, s)
        if known:
            for q in rows:
                q['must'] = False
        if not R.add(rows):
            raise Stop('This map can not be walked: ' + ' | '.join(q['text'] for q in rows if q['must'] and not q['ok']))
        if not known:                         # what only needs the converted files is checked before hours go into the zone files
            M = C.result(E, name, R.work)
            old = gsc.remove(S['live'], name) if S['ours'] else S['live']
            part = _new_part(E, name, M, old)
            early = gate.frame(part, M['at']) + gate.stands(E, part, os.path.join(M['collision'], 'mod.ff'), .98)[0] + gate.starts(E, part, os.path.join(M['collision'], 'mod.ff')) + gate.walk(E, part, gsc.has_wide(gsc.wide_doors(old)))[0] + gate.lines(old, part)
            bad = [q['text'] for q in early if q['must'] and not q['ok']]
            if bad:
                R.add([q for q in early if not q['ok']])
                raise Stop('This map would not play: ' + ' | '.join(bad[:4]))
        return '%s of %s walk points reached' % (F['tour'].get('reached'), F['tour'].get('points'))
    R.stage('tour', tour)

    def zone():
        if known:
            S['part'], S['dirs'], miss, S['floor'], old = _known(E, name, S['live'])
            if miss:
                raise Stop('These models of %s are in no zone file on this PC: %s' % (F['title'], ', '.join(miss[:8])))
            if old:
                R.add([{'group': 'zones', 'ok': False, 'must': False, 'text': '%d model names in the script are from an older build of its zone packs; the game skips them' % len(old)}])
            return '%d zone packs: %s' % (len(S['dirs']), ', '.join(S['dirs']))
        C.records(E, name, R.work, log)
        fixed = C.places(name, R.work, repair=True)
        for f, what in fixed:
            log('   %s: the place of these rooms did not fit their piece of the map: %s' % (f, what))
            if what == 'build again':
                old = os.path.join(R.work, 'out', f)
                os.replace(old, old + '.old_' + V.stamp())
        todo = C.rooms_missing(E, name, R.work)
        if fixed and 'script' not in todo:
            todo.append('script')
        if todo:
            log('   to make: ' + ', '.join(todo))
            C.rooms(E, name, R.work, log, todo)
        S['made'] = M = C.result(E, name, R.work)
        F['title'] = M['title']
        S['dirs'] = {os.path.basename(z): z for z in M['zones']}
        S['dirs'][M['coll_folder']] = M['collision']
        return '%d zone packs: %s' % (len(S['dirs']), ', '.join(S['dirs']))
    R.stage('zones', zone)

    def script():
        T, live = E.tools, S['live']
        S['texts'], S['images'] = {}, {}
        if known:
            new = live
        else:
            M = S['made']
            old = walkway.script(E, gsc.wide_doors(ownhost.script_out(gsc.remove(live, name), name) if S['ours'] else live), log)
            S['part'] = _new_part(E, name, M, old)
            new = gsc.insert(old, name, S['part'])
            if not _fits(E, new):                 # the maps that are in already bring lists the game does not read any more
                less = gsc.slim_all(old)
                if len(less) < len(old):
                    log('   to make room, %d KB nobody reads any more go out of the script of the other maps; they play as before' % ((len(old) - len(less)) // 1024))
                    F['slim'], old = len(old) - len(less), less
                    new = gsc.insert(old, name, S['part'])
                if not _fits(E, new):             # still too big: the floors of all maps go into the short row form, every cell compared
                    less = gsc.floor_runs(new)
                    if len(less) < len(new):
                        log('   to make room, the floors of all maps are written shorter (%d KB less); every floor spot is the same' % ((len(new) - len(less)) // 1024))
                        F['floor_runs'], new = len(new) - len(less), less
            S['base'] = old
            for p in sorted(glob.glob(os.path.join(M['images'], 'bw_own_%s_*.png' % name))):
                S['images']['blackwing_own_maps/images/' + os.path.basename(p)] = p
            want = ['bw_own_%s_%s.png' % (name, q) for q in ('card', 'loading', 'mini')]
            miss = [w for w in want if 'blackwing_own_maps/images/' + w not in S['images']]
            R.add([{'group': 'menu', 'ok': not miss, 'must': False, 'text': 'menu, loading and minimap pictures' + (' missing: ' + ', '.join(miss) if miss else '')}])
            g = M['recipe'].get('game') or 'BO3'
            txt = {I.MENU: menu.add_row(V.read(E.menu), name, M['title'], g, T, None if want[0] in miss else 'bw_own_%s_card' % name),
                   I.LOADING: menu.add_loading(V.read(E.loading), name),
                   I.MINIMAP: menu.add_minimap(V.read(E.minimap), name, M['title'], M['recipe']['mini']),
                   I.MODTXT: menu.add_desc(V.read(os.path.join(E.own_mod, 'mod.json')), M['title'])}
            for rel, t in txt.items():
                if rel.endswith('.lua'):
                    menu.lua_check(t, T, rel)
                if t != V.read(I._at(E.mods, rel)):
                    S['texts'][rel] = t
        new, zeros = gsc.no_zero(new)
        F['zeros_repaired'] = [{'line': a, 'was': b[:200], 'is': c[:200]} for a, b, c in zeros]
        if new != live:
            S['texts'][I.SCRIPT] = new
        S['new'] = new
        return '%s%s' % ('the script is ready' if new != live else 'the script stays as it is',
                         ', %d lines with a written 0 repaired (Kronos reads those as "undefined")' % len(zeros) if zeros else '')
    R.stage('script', script)

    def level():
        """never stops the map: without a level of its own it plays on its BO7 map"""
        if not R.own_level or not ownhost.loader(E):
            F['own_level'] = {'ok': False, 'map': name, 'reason': 'you switched it off' if not R.own_level else 'the mod loader in Kronos is too old for it', 'warnings': []}
            return 'not wanted; it plays on a BO7 map' if not R.own_level else 'the mod loader is too old; it plays on a BO7 map'
        ff = os.path.join(S['dirs'].get(S['floor'], '') if known else S['made']['collision'], 'mod.ff')
        g = 'bo3' if known else str(S['made']['recipe'].get('game') or 'bo3').lower()
        F['own_level'] = r = ownlevel.add(E, name, F['title'], S['part'], ff, R.work, g)
        R.add(ownlevel.rows(r))
        return 'made: ' + r['own_name'] if r['ok'] else 'not for this map; it plays on its BO7 map'
    R.stage('level', level)

    def walk():
        """never stops the map: without a net the script moves the zombies as before"""
        ff = os.path.join(S['dirs'].get(S['floor'], '') if known else S['made']['collision'], 'mod.ff')
        F['walk_net'] = r = walkway.add(E, name, S['new'], ff, F['own_level'].get('own_name') if F['own_level']['ok'] else None, R.work, log)
        R.add(walkway.rows(r))
        return 'made: ' + r['switch'] if r['ok'] else 'not for this map; the script moves the zombies as before'
    R.stage('walk', walk)

    def place():
        """the map stands on its level: what else has to change in Kronos for that"""
        r = F['own_level']
        if not r['ok']:
            return 'it stands on a BO7 map'
        S['plain'] = S['new']
        S['own'] = p = ownhost.plan(E, name, F['title'], r, F['walk_net'], S['dirs'], S['floor'] if known else S['made']['coll_folder'], S['texts'], S['images'], S['new'], R.pick if confirm else None)
        S['new'] = p['script']
        S['texts'].update(p['texts'])
        S['images'].update(p['images'])
        if p['script'] != S['live']:
            S['texts'][I.SCRIPT] = p['script']
        else:
            S['texts'].pop(I.SCRIPT, None)
        F['own_place'] = {k: p[k] for k in ('level', 'mod', 'off', 'switches', 'no_pictures')}
        if p['no_pictures']:
            R.add([{'group': 'menu', 'ok': False, 'must': False, 'text': 'pictures of the level that are missing: ' + ', '.join(p['no_pictures'])}])
        if p.get('no_guns'):
            R.add([{'group': 'menu', 'ok': False, 'must': False, 'text': 'guns that are not in this map, because their pack is on as many maps as the mod loader takes: ' + ', '.join(p['no_guns'])}])
        return '%s, box and guns know it%s' % (p['level'], '; %s goes off for it' % ' and '.join(p['off']) if p['off'] else '')
    R.stage('place', place)

    def comp():
        if I.SCRIPT not in S['texts']:
            return 'the compiled script in Kronos stays'
        w = os.path.join(R.work, 'one_click', 'compile')
        p = os.path.join(w, 'in', 'zm_blackwing_own_maps.gsc')
        V.write(p, S['new'])
        res = gsc.compile_script(p, w, E.tools)
        F['compile'] = {k: v for k, v in res.items() if k != 'gscc'}
        if not R.add(gate.compiled(res)):
            raise Stop('The script did not pass: %s' % res.get('detail'))
        S['gscc'] = res['gscc']
        return res['detail']
    R.stage('compile', comp)

    def checks():
        en = menu.switches(V.read(E.mods_json))['enabled']
        ok, host = True, ownhost.host_of(S['live'], name) if known else V.HOST
        if known:
            packs = [Z.pack(p) for p in S['dirs'].values()]
            rows = []
            for f, p in S['dirs'].items():
                rec = V.jread(os.path.join(p, 'custom_ff_maker.json'), {}) or V.jread(os.path.join(p, 'build_report.json'), {}) or {}
                want = rec.get('mod_ff_sha256') or rec.get('sha256')
                same = want and V.sha(os.path.join(p, 'mod.ff')) == want
                gate.row(rows, 'zones', same, '%s: %s' % (f, 'the file the maker wrote' if same else 'no record to compare with' if not want else 'CHANGED since it was made'), must=bool(want))
                gate.row(rows, 'zones', host in Z.pack(p)['maps'], '%s is loaded with %s' % (f, host))
            rows += gate.names(E, S['dirs'])
            has_floor = S['floor'] in S['dirs']
            gate.row(rows, 'collision', has_floor, 'its floor %s is there' % S['floor'] if has_floor else 'its floor %s is not in Kronos' % S['floor'])
            if 'level.bw_m_tiles' not in S['part']:
                gate.row(rows, 'collision', False, 'the script does not use the floor package %s (no bw_m_tiles line): walls and floors come from the older scripted hold' % S['floor'], must=False)
            if has_floor:                     # the best floor measured so far: The Giant 574 of 611, the others 97 % and more
                more, F['floor'] = gate.stands(E, S['part'], os.path.join(S['dirs'][S['floor']], 'mod.ff'), .93)
                rows += more
                w = os.path.join(C.BUILT_BEFORE, '_own', name)
                o, c = gate.vec(S['part'], 'bw_kib_o'), gate.vec(S['part'], 'bw_m_c')
                sol = V.jread(os.path.join(w, 'solid.json'))
                if sol and o and c:
                    more, F['gaps'] = gate.falls(E, os.path.join(S['dirs'][S['floor']], 'mod.ff'), sol, [a - b for a, b in zip(o, c)], V.jread(os.path.join(w, 'recipe.json')), must=False)
                    rows += more
            more, F['walk'] = gate.walk(E, S['part'], gsc.has_wide(S['live']))
            for q in more:
                q['must'] = False
            ok &= R.add(rows + more)
        else:
            M = S['made']
            rows, packs = gate.zone_files(M['zones'], M['collision'], M['coll_folder'])
            ok &= R.add(rows + gate.names(E, S['dirs']))
            ok &= R.add(gate.frame(S['part'], M['at']))
            rows, F['floor'] = gate.stands(E, S['part'], os.path.join(M['collision'], 'mod.ff'), .98)
            ok &= R.add(rows + gate.starts(E, S['part'], os.path.join(M['collision'], 'mod.ff')))
            rows, F['gaps'] = gate.falls(E, os.path.join(M['collision'], 'mod.ff'), V.jread(C.own(R.work, name, 'solid.json')), M['at'], M['recipe'])
            ok &= R.add(rows)
            rows, F['walk'] = gate.walk(E, S['part'], gsc.has_wide(S['new']))
            ok &= R.add(rows)
            ok &= R.add(gate.places(name, R.work))
            ok &= R.add(gate.converted(E, name, R.work))
            ok &= R.add(gate.script(S.get('plain') or S['new'], S['base'], S['part'], packs))
        more, F['blockers'] = blockers.rows(E, S['part'], os.path.join(S['dirs'][S['floor']] if known and S['floor'] in S['dirs'] else S['made']['collision'], 'mod.ff')) if not known or S['floor'] in S['dirs'] else ([], {})
        R.add(more)
        own = S.get('own')
        S['switches'] = dict(own['switches']) if own else dict(Z.switch_plan(E.mods, en, name, list(S['dirs']), host), **{f: True for f in S['dirs'] if en.get(f) is not True})
        for f in ('blackwing_own_maps', 'blackwing_menu', 'stock_mod_zones'):
            if en.get(f) is not True:
                S['switches'][f] = True
        after = dict(en, **S['switches'])
        if own:
            rows, F['room'] = gate.room(ownhost.packs(E, own, S['dirs']))
            rows += ownhost.room(E, own['level'], own['switches'], own['dirs'])
        else:
            on = {p['folder']: p for p in Z.on_host(E.mods, after, host)}
            on.update({p['folder']: p for p in packs if p})
            rows, F['room'] = gate.room(list(on.values()))
        more, F['memory'], rest = gate.make_room(E, S['switches'], {tuple(I.SCRIPT.split('/scripts/')): os.path.getsize(S['gscc'])} if S.get('gscc') else {})
        S['switches'].update(rest)
        ok &= R.add(rows + more)
        bad = [r['text'] for r in R.rows if r['must'] and not r['ok']]
        if bad or not ok:
            raise Stop('%d checks say no, so nothing goes into Kronos: %s' % (len(bad), ' | '.join(bad[:6])))
        return '%d checks passed, %d notes' % (sum(r['ok'] for r in R.rows), sum(not r['ok'] for r in R.rows))
    R.stage('checks', checks)

    def package():
        dst = os.path.join(R.work, 'one_click', 'package_' + V.stamp())
        own = S.get('own')
        dirs = own['dirs'] if own else {f: p for f, p in S['dirs'].items() if not V.within(p, E.mods)}
        more = dict(host=own['level'], own=own['level'], kept=own['kept']) if own else dict(packs=sorted(S['dirs']), host=ownhost.host_of(S['live'], name) if known else V.HOST)
        h = I.make(E, name, F['title'], dst, S['texts'], dirs, S['images'], S['switches'], R.rows, S.get('gscc'), **more)
        I.verify(dst)
        F['package'] = dst
        return '%d files, checksums right: %s' % (len(h['files']), dst)
    R.stage('package', package)

    if confirm is None:
        return

    def inst():
        rec = I.install(E, F['package'], confirm, log)
        F['installed'], F['receipt'] = True, rec and rec['id']
        return 'in Kronos' if rec else 'was in Kronos already'
    R.stage('install', inst)
