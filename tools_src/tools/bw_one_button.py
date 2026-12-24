"""The one button of the Character Studio: your operator and the zombies' characters, all of it in one go. The part without a window.

    look(game)      what one click would do now (changes nothing)
    run(game, ...)  does it: repair a cut-off change, all operators ready, your operator in, the zombies' script and switch
    undo(game)      takes the whole last click back, the newest part first

New characters bring a wish along (bw_new_wish.py): you, the zombies, both or nobody. The click that makes them fulfils it too, a later one when it was cut off.

Every part is only done when it is needed, so a second click never does the work again, and a click after a fault goes on where it stopped.
The writing itself is done by the parts that were there before (bw_my_operator.py, enemy_build.py): their checks, their backups.
BO7 and the Kronos launcher must be closed. When one is open, run() waits for that before every part; it never closes or starts them.
Opened in the middle of a part: nothing more is written, and when it is closed again that part is put right and done again.
An undo that was stopped half way is finished first, whichever of the two buttons is pressed: nothing is put in on top of it."""
import contextlib
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
import bw_acts_lock as L  # noqa: E402
import bw_characters as C  # noqa: E402
import bw_hero_voices as V  # noqa: E402
import bw_my_operator as M  # noqa: E402
import bw_new_characters as N  # noqa: E402
import bw_new_wish as W  # noqa: E402

K, Stop = M.K, M.Stop
FORMAT = 'blackwing_one_button/1'
BUILD = 'another build on this PC'
QUIET = 6                                                                          # seconds both programs must be gone: the launcher closes a moment before BO7 opens
WORDS = {'repair': 'Repair the last change', 'new': 'New characters', 'ready': 'All operators ready', 'hero': 'Your operator', 'zombies': "The zombies' characters"}
NOWIN = getattr(subprocess, 'CREATE_NO_WINDOW', 0)


class Cancelled(Stop):
    """the player stopped the waiting"""


# ------------------------------------------------------------------------------------------------ what one click would do
def store_ready():
    """are the finished character packs on this PC?"""
    try:
        return bool(M.new_packs())
    except Stop:
        return False


def zombies_todo():
    """'' = the zombies wear your characters in the next match already, else what is missing"""
    on, _pct = C.B.sw_state()
    if not C.written():
        return 'the script is not the one your settings make'
    if not on or str(C.B.sw_values().get('own', '1')) == '0':
        return 'they are switched off'
    return ''


REPAIRS = os.path.join(os.path.expanduser('~'), 'Desktop', '9 PUT STATION REPAIRS IN.cmd')


def first_do():
    """'' or what has to go in before this. The Station repairs of 2026-12-23 change the same script bundle and only go in over the files they were made for;
    our zombie script (enemy_gsc_template.gsc) belongs to them. A PC without that button has nothing to wait for"""
    try:
        with open(C.B.TEMPLATE, encoding='utf-8') as f:
            if not os.path.isfile(REPAIRS) or 'level.bw_cursed' not in f.read():
                return ''
        for n in os.listdir(C.B.MOD_SRC_DIR):
            if n.endswith('.gsc'):
                with open(os.path.join(C.B.MOD_SRC_DIR, n), encoding='utf-8', errors='replace') as f:
                    if 'level.bw_cursed =' in f.read():
                        return ''
    except OSError:
        return ''
    return 'Press "9 PUT STATION REPAIRS IN" on your Desktop first. It changes the same files, so it has to go in before this button.'


def look(game, hero=None):
    """{'todo': [...], 'stop': '' or why nothing can be done, 'hero', 'name', 'notes': [...], 'plan': the plan or None, 'missing': the folder without
    the finished packs or ''}. todo: repair, new, ready, hero, zombies"""
    # also: 'then' = parts that come up once the new characters are made; 'you' = a new character that becomes your operator, 'wear' = those the zombies get;
    # 'by_wish' = the plan is for him, not for the operator picked in the game; 'voices' = the own voices go in 'too' with "ready", or are the 'only' part of it;
    # 'undo' = an undo was stopped half way, and the click finishes that and nothing else; 'worn' = places of the wishes for the zombies this click can fulfil;
    # 'blocked' = {place of a wish: why no click can fulfil it now}
    game.ready()
    out = {'todo': [], 'stop': '', 'hero': hero or 0, 'name': '', 'notes': [], 'plan': None, 'missing': '', 'then': [], 'you': '', 'wear': [], 'by_wish': False, 'voices': '', 'undo': False, 'worn': [], 'blocked': {}}
    if half_undone(game):
        out.update(todo=['repair'], undo=True)
        return out
    bad = C.nameless_scripts()
    if bad:
        out['stop'] = '%s (mod %s) has no name inside. The game stops there and none of the scripts after it run. Take that mod out first.' % (bad[0][1], bad[0][0])
        return out
    need = M.needs(game)
    if need:
        out['stop'] = '%s is switched off or missing. Nothing here works without it. Switch it on in the Kronos Library.' % ' and '.join(need)
        return out
    out['stop'] = first_do()
    if out['stop']:
        return out
    if M.cut_off(game):
        out['todo'].append('repair')
    ps = M.packs(game)
    want = _wishes(game)
    you = next((r for r in want if r['you']), None) if hero is None else None
    out['you'] = you['name'] if you else ''
    who = you['idx'] if you and 'idx' in you else hero
    if who is None:
        out['hero'], _body, pack, row = M.want_of(game, ps)
    else:
        out['hero'], out['by_wish'] = who, hero is None
        pack = M.pack_of(ps, who)
        row = next((r for r in ps[pack]['rows'] if r[0] == who), None) if pack else None
    out['name'] = M.nice(row[2]) if row else out['you'] if out['by_wish'] else ''
    missing = M.set_up(game)
    if missing and not store_ready():
        out['missing'] = M.store()
        out['notes'].append('The new character packs are not on this PC (folder %s), so the operators stay as they are.' % out['missing'])
    else:
        if missing and out['todo'] != ['repair'] or len(missing) > 1:
            try:
                M.scripts(game)
                out['todo'].append('ready')
            except Stop as e:
                out['notes'].append('The operators stay as they are: %s' % e)
                missing = None
        if missing is None:
            pass
        elif not out['hero']:
            out['notes'].append('No operator is picked yet. Click one on the page My operator.')
        elif not row and not missing:
            out['notes'].append('Your operator has no own body yet and wears a BO7 look.')
        elif missing:
            out['todo'].append('hero')                                             # worked out when the packs are in
        else:
            also = sorted(set(N.zombie_packs(game)) | {r['pack'] for r in want if r['zombies'] and r.get('pack') in ps})
            for w in [who, None] if out['by_wish'] else [who]:                     # a new one that does not fit never keeps the operator from before out
                try:
                    p = out['plan'] = M.plan(game, w, also=also)
                    if p['change'] or w is not None and M.picked(game) != (p['hero'], p['model']):
                        out['todo'].append('hero')
                    out['notes'] += p['notes']
                    out['hero'], out['name'], out['by_wish'] = p['hero'], p['name'], w is not None and hero is None
                    break
                except Stop as e:
                    out['notes'].append(str(e))
                    if out['by_wish'] and w is not None:
                        out['blocked'][you['place']] = str(e)
    z = zombies_todo()
    _held(out, ps, [r for r in want if r['zombies'] and 'model' in r], missing is not None)
    new, notes = N.todo(game)
    later = {m.group(1) for m in map(re.compile(r'(.+?) is made and not in yet: ', re.S).match, notes) if m}                     # waits for "Looks right"
    if you and (you['place'] in out['blocked'] or you['name'] in later):           # not promised in the question before the click
        out['you'] = ''
    out['wear'] = [r['name'] for r in want if r['zombies'] and r['place'] not in out['blocked'] and r['name'] not in later]
    if z or out['worn']:
        out['todo'].append('zombies')
    if new:
        out['todo'].insert(out['todo'].count('repair'), 'new')
        if missing is not None and not out['missing']:
            out['then'] = [k for k, yes in (('ready', True), ('hero', out['you'] or out['wear'] and out['hero']), ('zombies', out['wear'])) if yes and k not in out['todo']]
    out['notes'] += notes
    if missing is not None and not out['missing']:
        v = V.state(game)
        out['voices'] = ('only' if len(missing) == 1 and 'files of the heroes' in missing[0] else 'too') if v['files'] else ''
        out['notes'] += [v['note']] if v['note'] else []
    return out


def _held(out, ps, rows, able):
    """which of the made characters the zombies are meant to wear can they get with this click? Only one whose pack will be on: else his wish stays open and it is said why"""
    p, off = out['plan'], {}
    for r in rows:
        if able and ('ready' in out['todo'] or r['pack'] in ps and (r['pack'] in p['on'] if p else ps[r['pack']]['on'])):
            out['worn'].append(r['place'])
        elif able and p and r['pack'] in ps:
            off.setdefault(r['pack'], []).append(r)
        elif able and not out['missing'] and not out['name']:
            off.setdefault('', []).append(r)
        else:                                                                      # the operators cannot go in at all: that is said already
            out['blocked'].setdefault(r['place'], out['notes'][0] if out['notes'] else 'The operators cannot go in now.')
    for pack, rs in off.items():
        names = N._and([r['name'] for r in rs])
        why = 'The zombies cannot wear %s yet: %s. Switch a map or gun pack off, then press the button again.' % (names, p['left_out'].get(pack, 'there is no room for the pack')) if pack else \
            'The pack with %s goes in together with an operator of yours: click one on the page My operator.' % names
        out['notes'] = [n for n in out['notes'] if not (pack and n.startswith('Pack %s stays off (' % pack[-2:]))] + [why]
        for r in rs:
            out['blocked'][r['place']] = '%s %s' % (out['blocked'][r['place']], why) if r['place'] in out['blocked'] else why


REFUSED = re.compile(r'.+? (did not come in|is made and not in yet): ', re.S)


def brief(notes, most=2, long=240):
    """the sentences for a question box. With many files that cannot come in the box would grow out of the screen: the first ones, and how many more"""
    cut = lambda t: t if len(t) <= long else t[:long].rsplit(' ', 1)[0] + ' ...'
    bad = [n for n in notes if REFUSED.match(n)]
    return [cut(n) for n in [n for n in notes if n not in bad][:6] + bad[:most]] + (['%d more characters are not in. The page New characters says why for each.' % (len(bad) - most)] if bad[most:] else [])


def open_points(notes):
    """what is not in the game, in a few words for the button: 'KIRA does not fit', 'The voices stay out'. That the zombies' pack makes way is no fault"""
    heads = list(dict.fromkeys(n.split(': ')[0].rstrip('.') for n in notes if not n.startswith('The zombies wear BO7 bodies')))
    return heads[:1] + ['%d more' % (len(heads) - 1)] if heads[2:] else heads


# ------------------------------------------------------------------------------------------------ waiting for BO7
def wait_closed(game, log=print, stop=None, waiting=None, every=5):
    """comes back when BO7 and the launcher are both closed for QUIET seconds. waiting(name) is told when it has to wait, waiting('') when it goes on. stop: an Event"""
    stop, said, since = stop or threading.Event(), None, None
    while True:
        if stop.is_set():
            raise Cancelled('Stopped waiting. Nothing more was changed.')
        name = game.running()
        if not name:
            if said is None:
                return
            since = since or time.monotonic()
            if time.monotonic() - since >= QUIET:
                if waiting:                                                        # first this, then a last look at stop: the window does it the other way round
                    waiting('')
                    if stop.is_set():
                        continue
                log('%s is closed. Going on.' % said)
                return
        else:
            since = None
            if said is None:
                log('%s is open. Waiting until it is closed.' % name)
                if waiting:
                    waiting(name)
            said = name
        stop.wait(every if name else min(1, every))


# ------------------------------------------------------------------------------------------------ the zombies' part
def python():
    import bw_studio_host as H
    return H.python()


def _build(args, line):
    """enemy_build.py as its own program. line(text, job) hears every line. -> (ok, the last reason)"""
    why = ''
    p = subprocess.Popen(python() + ['-u', '-B', os.path.join(os.path.dirname(os.path.abspath(C.B.__file__)), 'enemy_build.py')] + args, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                         stdin=subprocess.DEVNULL, text=True, encoding='utf-8', errors='replace', creationflags=NOWIN)
    for s in p.stdout:
        s = s.rstrip()
        line(s, args[0])
        if s.startswith('FAIL ') or args[0] == 'restore' and s and not s.startswith(('PASS', 'RESULT ')):
            why = s[5:] if s.startswith('FAIL ') else s
    return p.wait() == 0, why


def _state():
    """the switch file as it is, line ends too. None = there is none"""
    try:
        with open(C.B.SW_STORE, encoding='utf-8', errors='replace', newline='') as f:
            return f.read()
    except OSError:
        return None


def _values():
    """the choices without the time they were made"""
    return {k: v for k, v in C.B.sw_values().items() if k != 'asked'}


def _write_of():
    """the folder name of the write that made the zombie script which is in the mod now, or None"""
    import bw_put_script as P
    d, _why = P.last_write(C.B.MOD_GSC, C.B.GSC_NAME, C.B.BACKUP_ROOT)
    return os.path.basename(d) if d else None


def _bundled():
    """does the game load the zombie script that is in the source folder now (none = none)?"""
    try:
        with open(os.path.join(os.path.dirname(C.B.MOD_SRC_DIR), 'scripts', 'zm_bwb_makers2.gsc'), encoding='utf-8-sig') as f:
            bundle = f.read().replace('\r\n', '\n')
    except (OSError, ValueError):
        bundle = ''
    if not os.path.isfile(C.B.MOD_GSC):
        return '// ======== source: %s ========' % C.B.GSC_NAME not in bundle
    try:
        with open(C.B.MOD_GSC, encoding='utf-8-sig') as f:
            return C.packed(f.read().replace('\r\n', '\n'), bundle)
    except (OSError, ValueError):
        return False


def _pack(line):
    """gsc_bundle.py install: the scripts as they stand become what the game loads. -> (ok, reason)"""
    p = subprocess.run(python() + ['-I', '-B', C.B.BUNDLER, 'install'], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, text=True, encoding='utf-8', errors='replace', creationflags=NOWIN)
    for s in p.stdout.splitlines():
        line(s, 'pack')
    return p.returncode == 0, (p.stdout.strip().splitlines() or ['see the report'])[-1]


def zombies_in(click, save, line):
    """the script and the switch. The receipt knows first what was there and what will be there: the script by its content, so a stop at any
    moment, a write of another tool and an undo elsewhere can all be told apart later"""
    was = M.sha(C.B.MOD_GSC)
    new = was if C.written() else hashlib.sha256(C.B.gen_gsc(C.B.load()).encode('utf-8')).hexdigest()
    z = click['zombies'] = {'sha': [was, new], 'state': _state(), 'want': None}
    save()
    if not C.written():
        ok, why = _build(['build', '--apply'], line)
        if not ok:
            if M.sha(C.B.MOD_GSC) == was:                                          # it put its old script back itself: this click has nothing of the zombies to undo
                click['zombies'] = None
                save()
            raise Stop("The zombies' script did not go in: %s" % (why or 'see the report'))
        z['sha'][1] = M.sha(C.B.MOD_GSC)
    # all round zombies get a character the first time they are switched on (nothing chosen yet, or switched off until the packs were in);
    # a share the player chose while they were on stays
    first = [] if str(C.B.sw_values().get('own', '0')) != '0' else ['--pct', '100']
    z['want'] = dict(_values(), on='1', own='1', **({'pct': '100'} if first else {}))
    save()
    ok, why = _build(['swz', 'on', '--own', '1'] + first, line)
    if not ok:
        raise Stop('The zombie looks could not be switched on: %s' % (why or 'see the report'))


def zombies_check(click):
    """can the zombies' part go out? Reads only"""
    z = click.get('zombies')
    if z and not z.get('out') and M.sha(C.B.MOD_GSC) not in z['sha']:
        raise Stop("The zombies' script was changed since by something else (the Enemy Maker or the Round Maker?), so nothing was undone.")


def zombies_out(game, click, save, line):
    z = click.get('zombies')
    if not z or z.get('out'):
        return
    zombies_check(click)
    box = os.path.dirname(_file(game, click['id']))
    M.half_files(game, [os.path.relpath(C.B.SW_STORE, game.kronos).replace(os.sep, '/')], box)
    was, new = z['sha']
    if was != new and M.sha(C.B.MOD_GSC) == new:
        ok, why = _build(['restore'], line)
        if not ok:
            raise Stop("The zombies' script could not be put back: %s" % (why or 'see the report'))
    elif was != new and not _bundled():                                            # the old source is back already (a cut-off undo): the game must load it too
        ok, why = _pack(line)
        if not ok:
            raise Stop("The zombies' script from before could not be packed: %s" % why)
    if z['want'] is not None and _values() == z['want']:                           # another choice made since stays
        if z['state'] is not None:
            K.write_atomic(C.B.SW_STORE, z['state'].encode('utf-8'))
        else:                                                                      # there was no such file: kept with the receipt
            shutil.move(C.B.SW_STORE, os.path.join(box, 'zombies_switch_%s.json' % K.new_id(box)))
    z['out'] = True
    save()


# ------------------------------------------------------------------------------------------------ the wishes of the new characters
def _wishes(game):
    try:
        return W.wishes(game)
    except Stop:                                                                   # their list cannot be read: N.todo() says so, everything else goes on
        return []


def _new(game, log, step, stop, waiting):
    """they are made; what is made of a file takes its wish over, also when this was stopped half way"""
    W.mark()
    mine = next((r['name'] for r in _wishes(game) if r['you'] and 'idx' not in r), '')
    try:
        said = N.click(game, log, step, stop, waiting)
    finally:
        W.settle(game)
    if mine and not N.failed() and not any(r['you'] for r in _wishes(game)):       # refused: his wish is gone, and the question before the click had promised him
        said.append('%s was meant to be your operator, so your operator did not change.' % mine)
    return said


def wear(game, hero, click, save, log):
    """the zombies get the new characters whose pack is in the mods folder and will be switched on: before that is done (their packs go on with it) and before the script,
    which is so written once. The receipt knows first what is changed. -> [sentences]"""
    C.S._PACKS.clear()
    there = {m for p in M.packs(game).values() for _i, m, _n in p['rows']}
    rows = [r for r in _wishes(game) if r['zombies'] and r.get('model') in there]
    worn = look(game, hero)['worn'] if rows else []                                # one without room for his pack keeps his wish
    said, rows = [], [r for r in rows if r['place'] in worn]
    if not rows:
        return said
    try:
        have, old = C.S.own_listed(C.B.sw_section(C.B.load())), K.read_bytes(C.B.DATA_JSON)
        K.write_atomic(os.path.join(os.path.dirname(_file(game, click['id'])), 'enemies_before.json'), old)
        click['wear'] = {'models': [r['model'] for r in rows if r['model'] not in have], 'sha': [hashlib.sha256(old).hexdigest(), None]}
        _open_again(click, rows, 'zombies')
        save()
        for r in rows:
            _ok, text = C.set_zombie(r['model'], True)
            log('The zombies wear %s.' % r['name'] if text == 'saved' else text)
            if text != 'saved':
                said.append('%s: %s' % (r['name'], text))
        click['wear']['sha'][1] = M.sha(C.B.DATA_JSON)
        save()
    except (OSError, ValueError, KeyError) as e:                                   # the operator goes in all the same, and the next click tries it again
        return ['The new characters are not on the zombies yet: their settings could not be saved (%s).' % e]
    W.done(rows, zombies=True)
    return said


def wear_out(game, click, save, log):
    """the settings of the zombies from before; when they were changed since, only what this click put on goes off"""
    w = click.get('wear')
    if not w or w.get('out'):
        return
    keep = os.path.join(os.path.dirname(_file(game, click['id'])), 'enemies_before.json')
    if w['sha'][1] and M.sha(C.B.DATA_JSON) == w['sha'][1] and M.sha(keep) == w['sha'][0]:
        K.write_atomic(C.B.DATA_JSON, K.read_bytes(keep))
    elif w['models']:
        C.S._PACKS.clear()
        have = C.S.own_listed(C.B.sw_section(C.B.load()))
        for m in w['models']:
            ok, text = C.set_zombie(m, False) if m in have else (True, '')
            if not ok:
                log('%s stays on the zombies: %s' % (m, text))
    w['out'] = True
    save()


def _open_again(click, rows, what):
    """what an undo of this click has to wish again"""
    for r in rows:
        x = next((x for x in click['wish'] if x['place'] == r['place']), None)
        if not x:
            x = dict(r, you=False, zombies=False)
            click['wish'].append(x)
        x[what] = True


# ------------------------------------------------------------------------------------------------ one click
def _file(game, i):
    return os.path.join(M.keep_of(game), i, 'click.json')


def _save(game, c):
    K.write_atomic(_file(game, c['id']), json.dumps(c, indent=1, ensure_ascii=False).encode('utf-8'))


def clicks(game):
    """the receipts of the clicks, the newest first"""
    d, out = M.keep_of(game), []
    for n in os.listdir(d) if os.path.isdir(d) else []:
        r = M._json(os.path.join(d, n, 'click.json'))
        if r.get('format') == FORMAT:
            out.append(r)
    return sorted(out, key=lambda r: r['id'], reverse=True)


@contextlib.contextmanager
def alone_on_pc(game, log, stop, waiting):
    """packing scripts is heavy, and other builds may run on this PC: wait in the same queue as they do. Without the queue's folder there is no queue"""
    stop, said, held, ticket = stop or threading.Event(), False, False, None
    old = os.environ.get(L.HELD_ENV)
    if L._held(L.LOCK):                                                            # the program that started this one has the turn already: waiting would never end
        wait_closed(game, log, stop, waiting)
        yield
        return
    try:
        ticket = L.take_ticket('one button', L.LOCK, prio='install')
    except OSError:
        pass
    try:
        while ticket:
            wait_closed(game, log, stop, waiting)
            first, live = L.my_turn(ticket, L.LOCK, alive=L.pid_alive)
            if first and L.try_acquire('one button', L.LOCK):
                held = True
                if not L.blocker():
                    L.note_jump(ticket, {'pid': os.getpid(), 'task': 'one button', 'prio': 'install'}, live, L.LOCK, log=lambda _s: None)
                    break
                held = not L.release(L.LOCK)
            if not said:
                log('Waiting for %s. It goes on by itself.' % BUILD)
                said = True
            if waiting:                                                            # every time: BO7 may have been opened and closed in between
                waiting(BUILD)
            if stop.wait(2):
                raise Cancelled('Stopped waiting. Nothing more was changed.')
        if said:
            if waiting:
                waiting('')
            if stop.is_set():
                raise Cancelled('Stopped waiting. Nothing more was changed.')
        if ticket:
            L.drop_ticket(ticket)
            ticket = None
        os.environ[L.HELD_ENV] = L.LOCK                                            # the programs started from here pass straight through
        yield
    finally:
        if old is None:
            os.environ.pop(L.HELD_ENV, None)
        else:
            os.environ[L.HELD_ENV] = old
        if held:
            L.release(L.LOCK)
        if ticket:
            L.drop_ticket(ticket)


BUSY = 'Another window is putting your characters in, or waits for BO7. Finish or stop it there.'


def run(game, hero=None, grp=None, log=print, step=None, line=None, stop=None, waiting=None):
    """all of it. step(key, 'run' | 'ok' | 'bad', note) for the lights, line(text, job) for the zombies' report.
    -> {'done': [keys], 'name', 'notes': [...]}. A Stop says what is wrong; what was done before it stays in and can be undone"""
    step, line = step or (lambda *_a: None), line or (lambda s, _j: log(s))
    wait = lambda: wait_closed(game, log, stop, waiting)
    wait()
    with M.only(game, 'click.lock', BUSY):
        return _run(game, hero, grp, log, step, line, stop, waiting, wait)


def _run(game, hero, grp, log, step, line, stop, waiting, wait):
    def seen():
        n = look(game, hero)
        if n['stop']:
            raise Stop(n['stop'])
        return n

    if half_undone(game):
        step('repair', 'run', '')
        with alone_on_pc(game, log, stop, waiting):
            _undo(game, log, line)
        return {'done': ['repair'], 'name': '', 'notes': ['The undo is finished now. Press the button again to put your characters in.']}
    W.settle(game)                                                                 # the last click may have been cut off before a wish went over to the hero that was made
    first = now = seen()
    if not first['todo']:
        if first['by_wish']:
            W.done([r for r in _wishes(game) if r['you']], you=True)
        return {'done': [], 'name': first['name'], 'notes': first['notes']}
    c = {'format': FORMAT, 'id': K.new_id(M.keep_of(game)), 'when': time.strftime('%Y-%m-%d %H:%M:%S'), 'title': '', 'state': 'started', 'jobs': [], 'zombies': None, 'wear': None, 'wish': []}
    os.makedirs(os.path.dirname(_file(game, c['id'])))                              # the folder takes the number: every later change sorts behind it
    save = lambda: _save(game, c)
    meant, at, name, now_hero = [], None, '', {}
    done, said = [], []
    jobs = {'repair': lambda n: _repair(game, log), 'new': lambda n: said.extend(_new(game, log, step, stop, waiting)), 'ready': lambda n: None if N.heal(game, log, said) and not M.set_up(game) else M.setup(game, log),
            'hero': lambda n: bring(n),
            'zombies': lambda n: zombies_in(c, save, line)}

    def bring(n):
        meant[:] = [r for r in _wishes(game) if r['you']] if hero is not None or n['by_wish'] else []
        if meant:                                                                  # the receipt knows first what an undo has to wish again
            _open_again(c, meant, 'you')
            save()
        return M.bring(game, n['plan'], log, grp if hero is not None else _grp(n['hero']) if n['by_wish'] else None)

    def part(key):
        """-> was it done? After every wait the folder is looked at again: hours of play may lie in between"""
        for turn in range(5):
            wait()
            with alone_on_pc(game, log, stop, waiting) if key not in ('hero', 'new') else contextlib.nullcontext():
                try:
                    if turn and key != 'repair' and M.cut_off(game):
                        _repair(game, log)
                    n = seen()
                    now_hero.update(n if key == 'hero' else {})
                    if key not in n['todo'] or key == 'hero' and not n['plan']:
                        return False
                    log(WORDS[key])
                    step(key, 'run', '')
                    r = jobs[key](n)
                    break
                except Exception as e:
                    if turn == 4 or not isinstance(e, Stop) or not (isinstance(e, M.Opened) or game.running()):    # Opened: it may be closed again by now
                        raise
                    log(str(e))                                                    # opened in the middle: wait, then this part again
        if isinstance(r, dict) and r.get('id') and r.get('state') == 'in':
            c['jobs'].append(r['id'])
        if key == 'new' and N.failed():
            return False
        done.append(key)
        c['title'] = ', '.join(WORDS[d] for d in done if d not in ('repair', 'new'))          # what undo takes back: a new character stays made
        c['state'] = 'in' if c['title'] else 'started'
        if c['title']:
            save()
        step(key, 'ok', '')
        return True

    for key in WORDS:
        if key in ('repair', 'new') and key not in first['todo']:
            continue
        try:
            if key == 'hero':
                said += wear(game, hero, c, save, log)
            if not part(key) and key == 'hero' and first['todo'] and seen()['plan']:
                step('hero', 'ok', '')
        except BaseException as e:
            step(key, 'bad', 'stopped here')
            if isinstance(e, Stop) and done:
                raise e.__class__('%s\nIn already: %s. Press the button again to go on from there.' % (e, ', '.join(WORDS[d].lower() for d in done))) from None
            raise
        if key == 'hero':
            n = now_hero
            if (hero is not None or n['by_wish']) and ('hero' in done or n['plan'] and 'hero' not in n['todo']):       # he is your operator now: nobody else is meant to be any more
                at, name, rows = n['hero'], n['name'], meant if 'hero' in done else [r for r in _wishes(game) if r['you']]
                if rows:
                    _open_again(c, rows, 'you')
                    save()
                    W.done(rows, you=True)
            now = seen()
    notes = list(dict.fromkeys(said + now['notes']))
    if 'hero' in done and at is not None and M.picked(game)[0] != at:
        notes.append('The game has no saved pick yet: open the OPERATORS page in the game once and pick %s there.' % name)
    return {'done': done, 'name': now['name'] or name, 'notes': notes}


def _grp(hero):
    """the group on the OPERATORS page, as a click there would save it"""
    return int(((C._heroes().get(hero) or {}).get('row') or {}).get('grp') or 0)


def _repair(game, log):
    with M.alone(game):
        M.recover(game, log)


# ------------------------------------------------------------------------------------------------ the way back
def last(game):
    """what Undo would take back: ('click', receipt), ('job', receipt) or None. A single change made after the last click goes first"""
    click = next((c for c in clicks(game) if c['state'] in ('in', 'started', 'undoing') and (c['jobs'] or c['zombies'] or c.get('wear'))), None)
    job = M.last(game)
    if click and click['state'] == 'undoing' and not (job and job['state'] == 'in' and job['id'] not in click['jobs'] and job['id'] > click['id']):       # begun already: it goes on there
        return 'click', click
    if job and (not click or job['id'] not in click['jobs'] and job['id'] > click['id'] or job['state'] != 'in'):
        return 'job', job
    return ('click', click) if click else None


def half_undone(game):
    """was an undo stopped half way (BO7 was opened, the PC went off)?"""
    what = last(game)
    return bool(what and what[1]['state'] == 'undoing')


def undo(game, log=print, line=None, stop=None, waiting=None):
    """the whole last click goes out again. -> its title"""
    game.ready()
    game.closed()
    with M.only(game, 'click.lock', BUSY), alone_on_pc(game, log, stop, waiting):
        return _undo(game, log, line or (lambda s, _j: log(s)))


def _undo(game, log, line):
    what = last(game)
    if not what:
        raise Stop('There is nothing to undo.')
    if what[0] == 'job':
        M.undo(game, log)
        return what[1]['title']
    c = what[1]
    save = lambda: _save(game, c)
    again = c['state'] == 'undoing'                                                # it was stopped half way: the change it stopped in first
    try:
        if again and M.cut_off(game):
            _repair(game, log)
        ids = {r['id']: r for r in M.receipts(game)}
        mine = [i for i in sorted(c['jobs'], reverse=True) if ids.get(i, {}).get('state') == 'in']
        zombies_check(c)                                                           # everything is looked at before anything is changed
        M.can_undo(game, mine)
        c['state'] = 'undoing'
        save()
        if c['zombies'] and not c['zombies'].get('out'):
            log("The zombies' script and switch from before come back")
            zombies_out(game, c, save, line)
        if c.get('wish') and not c.get('wished'):                                  # before the rest: whatever stops this, nobody forgets who was meant for whom
            W.back(c['wish'])
            c['wished'] = True
            save()
        if c.get('wear') and not c['wear'].get('out'):
            log('The choice of who the zombies wear comes back')
            wear_out(game, c, save, log)
        for i in mine:
            M.still_closed(game)
            if (M.last(game) or {}).get('id') != i:
                raise Stop('Another change came after this one. Undo that one first.')
            log('Taking back: %s' % ids[i]['title'])
            M.undo(game, log)
    except Exception as e:                                                         # the PC goes off: the receipt still says that this undo was begun
        name = game.running() or ('BO7' if isinstance(e, M.Opened) or isinstance(e, Stop) and re.match('Close .+ first', str(e)) else '')
        if name and c['state'] == 'undoing':
            raise M.Opened('%s was opened in the middle, so the undo is only half done. Close it, then press Undo or the big button: both finish the undo first.' % (name[:1].upper() + name[1:])) from None
        if c['state'] == 'undoing':
            c['state'] = 'in'
            save()
        raise
    c['state'], c['undone'] = 'undone', time.strftime('%Y-%m-%d %H:%M:%S')
    save()
    return c['title']
