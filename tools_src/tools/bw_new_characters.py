"""New characters: a model file out of the inbox, or a hero of the Character Maker with a BO3 model, gets a number, a place on the OPERATORS page and
a place in a pack (bw_own_chars_13 and up). The part without a window.

    waiting(game)      who waits, and who cannot come in and why (changes nothing)
    put_in(files)      copies what the player chose into the inbox
    add(game, items)   makes them: model, face, number, pack, store
    rows(game)         what the game folder still misses of them (rows of the page, faces): bw_my_operator writes it with its own Job (backup, undo)
    zombie_packs(game) the new packs with somebody the zombies wear: bw_one_button asks bw_my_operator.plan() for them too
    fine(key)          a made character with a warning ("look at him") comes in, forget(key): he does not. Until then he waits, seen on his picture
    failed(), heal()   for bw_one_button: did the last click() end before its time?, and packs of ours the drive has damaged go out of the store

Nothing here writes into the game folder. A click that is cut off anywhere leaves a good state, because of the order:
  1. a model is made in <room>/made/<slug> and counts only when it stands in the list (new_characters.json)
  2. a pack is built and checked beside the store. Until it is right, nobody has a number and the store is as it was
  3. the finished folder, all numbers and all check sums are written down in one stroke ("half"), then two folders change names, then packs.json and
     characters.json. Cut off in there: the next click finds "half" and goes on with it
  4. only a hero whose pack is in the store gets a row on the page
Packs 01 to 12 are never touched. The last new pack is built again with the new character in it while it stays small enough, else the next one is started.
BO7 or the launcher open: it waits; opened in the middle: the work is ended at once and done again after the game (made characters stay made)."""
import contextlib
import copy
import errno
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
import unicodedata

HERE = os.path.dirname(os.path.abspath(__file__))
if os.path.basename(HERE) == 'new_characters':                                     # not installed yet: the newest parts lie beside it
    _S = os.path.dirname(HERE)
    _A = os.path.dirname(os.path.dirname(_S))
    for _p in (os.path.join(_A, 'tools'), _S, os.path.join(_S, 'new'), HERE):
        if _p in sys.path:
            sys.path.remove(_p)
        sys.path.insert(0, _p)
    os.environ.setdefault('BW_WORKBENCH', _A)
    for _n in ('bw_paths', 'custom_ff_core', 'hero_bodies', 'own_character', 'sw_zombie_map', 'bw_characters'):          # now: enemy_build.py puts tools, with the old ones, in front
        sys.path.insert(0, os.path.join(_S, 'new'))
        __import__(_n)
elif HERE not in sys.path:
    sys.path.insert(0, HERE)
import bw_my_operator as M  # noqa: E402

K, Stop = M.K, M.Stop
FORMAT = 'blackwing_new_characters/1'
MOST = 575_000                                                                     # model points in a pack: any one of them must fit beside pack 01 (pack_plan.py)
FIRST_PACK = 13
FIRST_NEW = 745                                                                    # the heroes up to 744 were there on 2026-12-23: the button leaves them alone, only a click on one makes him
LAST = 899                                                                         # 100 + number has to stay under 1000 in a co-op message (bw_operator_scripts.rows_ok)
MODELS = ('.glb', '.gltf', '.fbx', '.blend', '.cast', '.xmodel_bin')
BESIDE = ('.png', '.jpg', '.jpeg', '.tga', '.dds', '.tif', '.tiff', '.bmp', '.webp', '.bin', '.mtl', '.txt', '.md', '.pdf', '.url', '.json', '.ini')     # lies beside a model, is none
TEXTURES = ('textures', 'texture', 'tex', 'maps')
NOT_YET = ('.part', '.crdownload', '.tmp', '.opdownload', '.download')
DULL = set('''scene model models source src untitled export exports mesh object character characters final file files body head helmet low high rig rigged lowpoly highpoly textured tpose
t-pose glb gltf fbx blend cast unzipped unpacked extracted unity2skfb sketchfab uploads poly lower upper new copy folder pack character'''.split()) | {'low poly', 'high poly', 't pose', 'character sketchfab', 'lp final', 'hp final'}     # says nothing about who it is
# words at the end of a file name that say: this is not a character of its own, but a movement of him, or something he holds
MOVES = set('walk walking run running idle jump attack reload crouch sprint anim anims animation animations loop death dying dance emote'.split())
THINGS = set('''sword swords saber sabre sabers lightsaber lightsabre lightsabers blaster blasters rifle pistol pistols gun guns shotgun knife dagger axe staff spear bow shield weapon weapons
prop props cape hat hood backpack jetpack stand base ground floor platform pedestal display'''.split())
TRIES = 3                                                                          # so often a fault that may be the PC's is tried again by itself
PLACES = {'downloads', 'desktop', 'documents', 'users', 'temp', 'onedrive'}
BUSY = 'Another window is adding characters right now. Wait until it is done.'
HALF = 'The last new characters'
LOOKS = 'Press "Looks right" on the page New characters when the picture is good.'
GONE = 'The made files are gone. Add the model file again.'
# BO7's right hand holds the gun here (Codex, bw_operator_rig: the skeleton of 2026-12-22 every pack has). Behind the 81 bones of own_character.skeleton()
GUN_BONE = {'name': 'tag_weapon_right', 'parent': 32, 'wp': [35.010723992284916, -46.28742288764784, 106.65782774921014],
            'lp': [9.276945339073766, -2.0829923713866942, 3.257455424087053], 'lr': [0.7549178835147037, 0.0013340180779249165, -0.03911240589391839, 0.6546506161691421]}
NOWIN, LOW = getattr(subprocess, 'CREATE_NO_WINDOW', 0), getattr(subprocess, 'BELOW_NORMAL_PRIORITY_CLASS', 0)


def __getattr__(name):
    if name == 'INBOX':                                                            # asked every time: the folders can be changed in the settings
        return inbox()
    raise AttributeError(name)


def room():
    """the folder of the new characters: inbox, made models, faces, list. Never in the game folder"""
    import bw_paths
    return bw_paths.get('new_characters') or os.path.join(bw_paths.work_dir(), 'new_characters')


def inbox():
    return os.path.join(room(), 'inbox')


def _and(names):
    return M._and(list(names))


# ------------------------------------------------------------------------------------------------ the list
def _list():
    return os.path.join(room(), 'new_characters.json')


def read():
    """the list. One that is there and cannot be read stops everything: starting again at zero would use numbers twice"""
    p = _list()
    for f in (p, p + '.before'):
        if os.path.isfile(f):
            j = M._json(f)
            if j.get('format') == FORMAT:
                return dict(EMPTY(), **j)
    if os.path.isfile(p):
        raise Stop('The list of your new characters cannot be read (%s). Nothing was changed.' % p)
    return EMPTY()


def EMPTY():
    """tries: how often a file met a fault of the PC. lost: packs that went out of the store and may still be in the game. shut: packs nobody new goes into"""
    return {'format': FORMAT, 'heroes': [], 'refused': {}, 'packs': {}, 'half': None, 'tries': {}, 'lost': [], 'shut': []}


def write(led):
    p = _list()
    os.makedirs(os.path.dirname(p), exist_ok=True)
    if M._json(p).get('format') == FORMAT:
        K.write_atomic(p + '.before', K.read_bytes(p))
    K.write_atomic(p, json.dumps(led, indent=1, ensure_ascii=False).encode('utf-8'))


def home(e):
    return os.path.join(room(), 'made', e['slug'])


def whole(e):
    """is everything there to put him into a pack (again)?"""
    d = home(e)
    c = M._json(os.path.join(d, 'character.json'))
    return c.get('model') == e['model'] and os.path.isfile(os.path.join(d, e['model'] + '.cast')) and \
        all(os.path.isfile(str((r.get(k) or {}).get('path'))) for r in c.get('rows') or [] for k in ('albedo', 'normal', 'roughness', 'occlusion'))


def single(stem):
    """bo (2) -> bo: the number a second copy gets from Windows, a browser or put_in()"""
    return re.sub(r'\s*\(\d\d?\)$', '', stem) or stem


def name_of(text):
    """darth_talon -> DARTH TALON, mace-windu -> MACE WINDU, but Obi-Wan stays OBI-WAN"""
    t = unicodedata.normalize('NFKD', single(str(text))).encode('ascii', 'ignore').decode()
    t = t.replace('-', ' ') if t == t.lower() else t
    t = re.sub(r"[^A-Za-z0-9 '()&,\-]+", ' ', re.sub(r'[_.+]+', ' ', t))
    return re.sub(r'\s+', ' ', t).strip(" -,'")[:48].strip().upper()


def dull(name):
    n = name.lower()
    return n in DULL or not re.search('[a-z]', n) or bool(re.fullmatch(r'[0-9a-f]{16,}', n)) or all(w in DULL or w.rstrip('0123456789') in DULL | {''} for w in n.split())


def stem_of(p):
    return os.path.splitext(os.path.basename(p))[0] if os.path.isfile(p) else os.path.basename(p)


def shown(p):
    """the name the player reads for a file or folder of the inbox"""
    return M.nice(name_of(stem_of(p)) or stem_of(p))


def called(p):
    """what a file or folder is about: its own name, else that of the folder it lies in (darth-maul/source/model.fbx -> DARTH-MAUL)"""
    own_ = name_of(stem_of(p))
    n, d = own_, p
    for _k in range(4):
        if n and not dull(n):
            return n
        d = os.path.dirname(d)
        n = name_of(os.path.basename(d))
        if n.lower() in PLACES or not os.path.basename(d):
            break
    return own_


# ------------------------------------------------------------------------------------------------ the inbox
def _sig(p):
    """has it changed? Size and time, not the content: this is asked every time a window looks"""
    try:
        if os.path.isfile(p):
            st = os.stat(p)
            return '%d:%d' % (st.st_size, st.st_mtime_ns)
        h = hashlib.sha1()
        for d, sub, names in os.walk(p):
            sub.sort()
            for n in sorted(names):
                st = os.stat(os.path.join(d, n))
                h.update(('%s|%d|%d\n' % (os.path.relpath(os.path.join(d, n), p), st.st_size, st.st_mtime_ns)).encode('utf-8'))
        return h.hexdigest()
    except OSError:
        return ''


def in_the_box():
    """[(path, why not)] of what lies in the inbox"""
    out, d = [], inbox()
    for n in sorted(os.listdir(d), key=str.lower) if os.path.isdir(d) else []:
        p, x = os.path.join(d, n), os.path.splitext(n)[1].lower()
        if n.startswith(('.', '~', '_')) or n.lower() in ('desktop.ini', 'thumbs.db') or x in NOT_YET or os.path.isfile(p) and x in BESIDE:
            continue
        if K.is_link(p):
            why = 'This is a link to another place. Put the file itself here.'
        elif os.path.isfile(p) and x in ('.rar', '.7z'):
            why = 'Unpack this one first, then add the folder.'
        elif os.path.isfile(p) and x not in MODELS + ('.zip',):
            why = 'This is not a character model (glb, gltf, fbx, blend, cast, xmodel_bin, or a folder or zip with one).'
        elif not os.path.isfile(p) and not os.listdir(p):
            why = 'This folder is empty.'
        else:
            why = ''
        out.append((p, why))
    return out


def _pictures(d, stem):
    """what may hold the pictures of a model in folder d: [(file or folder, name beside the model)]. In a place like Downloads only what has his name"""
    here = os.path.basename(d).lower() not in PLACES and os.path.normcase(os.path.abspath(d)) != os.path.normcase(os.path.abspath(inbox()))
    out = [(os.path.join(d, n), n) for n in TEXTURES[:1 if not here else None] + (stem + '_textures', stem + '.fbm') if os.path.isdir(os.path.join(d, n))]
    pics = [n for n in os.listdir(d) if n.lower().endswith(BESIDE[:9]) and os.path.isfile(os.path.join(d, n)) and (here or n.lower().startswith(stem.lower()))]
    out += [(os.path.join(d, n), n) for n in sorted(pics)[:400]]
    for k in range(3 if here else 0):                                              # Sketchfab: <who>/source/model.fbx and <who>/textures/*.png, or one folder deeper
        if any(n in TEXTURES for _a, n in out) or os.path.basename(d).lower() in PLACES or k and not (dull(name_of(os.path.basename(d))) or 'unpacked' in d.lower().split(os.sep)[-1]):
            break
        d = os.path.dirname(d)
        out += [(os.path.join(d, n), n) for n in TEXTURES if os.path.isdir(os.path.join(d, n))][:1]
    return out


def _with(f):
    """a model file and what it needs from beside it: [(file or folder, name beside it)]"""
    if os.path.isdir(f):                                                           # somebody chose the folder "source": its pictures lie next door
        up = os.path.join(os.path.dirname(f), 'textures')
        return [(f, os.path.basename(f)), (up, 'textures')] if dull(name_of(os.path.basename(f))) and os.path.basename(f).lower() != 'textures' and os.path.isdir(up) else [(f, '')]
    d, x, out = os.path.dirname(f), os.path.splitext(f)[1].lower(), [(f, os.path.basename(f))]
    if x == '.gltf':
        from urllib.parse import unquote
        j = M._json(f)
        for r in (j.get('buffers') or []) + (j.get('images') or []):
            u = unquote(str(r.get('uri') or '')) if isinstance(r, dict) else ''
            if u and not u.startswith('data:') and not K.bad_member(u) and os.path.isfile(os.path.join(d, u)):
                out.append((os.path.join(d, u), u))
    if x in MODELS:
        out += [(a, n) for a, n in _pictures(d, os.path.splitext(os.path.basename(f))[0]) if n not in [m for _a, m in out]]
    return out


def _instead(p):
    """something in the inbox that cannot come in makes way for a new file with its name: kept in the folder taken_out"""
    to = os.path.join(room(), 'taken_out')
    with contextlib.suppress(Stop, OSError):                                       # it stays: then the new one gets a number behind its name
        led = read()
        for q, why in in_the_box():
            if shown(q).upper() == shown(p).upper() and (why or led['refused'].get(_file_id(q))) and not any(e.get('item') == os.path.basename(q) and not e['pack'] for e in led['heroes']):
                os.makedirs(to, exist_ok=True)
                _rename(q, os.path.join(to, '%s_%s' % (K.new_id(to), os.path.basename(q))))


def _size(p):
    return os.path.getsize(p) if os.path.isfile(p) else sum(K.files_of(p).values())


def put_in(files, log=print):
    """copies the player's files or folders into the inbox: a cut-off copy never lies there as if it were whole. -> [places]"""
    todo, out = [], []
    for f in files:
        f = os.path.abspath(f)
        if not os.path.exists(f) or K.is_link(f):
            raise Stop('That file is not there any more: %s' % f)
        if (os.path.normcase(f) + os.sep).startswith(os.path.normcase(os.path.abspath(inbox())) + os.sep):
            raise Stop('%s is in the inbox already.' % os.path.basename(f))
        todo.append((f, _with(f)))
    box = inbox()
    os.makedirs(box, exist_ok=True)
    need = sum(_size(a) for _f, parts in todo for a, _n in parts)
    full = 'Not enough room to copy that: drive %s needs %s free.' % (_drive(box), K.mb(need + (1 << 30)))
    for n in os.listdir(box):                                                      # what a copy that was cut off left behind, days ago
        if re.fullmatch(r'_\d{8}_\d{6}_[0-9a-f]{4}', n) and time.time() - os.path.getmtime(os.path.join(box, n)) > 86400:
            shutil.rmtree(os.path.join(box, n), ignore_errors=True)
    if shutil.disk_usage(box).free < need + (1 << 30):
        raise Stop(full)
    for f, parts in todo:
        log('Copying %s' % os.path.basename(f))
        half = os.path.join(box, '_' + K.new_id(box))
        try:
            for a, n in parts:
                to = os.path.join(half, n) if n else os.path.join(half, os.path.basename(f))
                os.makedirs(os.path.dirname(to), exist_ok=True)
                shutil.copytree(a, to, dirs_exist_ok=True, copy_function=shutil.copyfile) if os.path.isdir(a) else shutil.copyfile(a, to)
        except OSError as e:
            shutil.rmtree(half, ignore_errors=True)
            raise Stop(full if _full(e) else '%s could not be copied (%s).' % (os.path.basename(f), e.strerror or 'a fault')) from None
        alone = len(parts) == 1
        stem, x = os.path.splitext(os.path.basename(f)) if os.path.isfile(f) else (os.path.basename(f), '')
        stem = single(stem)
        if dull(name_of(stem)) and called(f) and (name_of(stem) or not any(c.isalpha() for c in stem)):          # a name in other letters says something: it is refused with a sentence, not replaced
            stem = called(f)
        x = x if alone else ''
        name = stem + x
        _instead(os.path.join(box, stem))
        to, k = os.path.join(box, name), 2
        while os.path.exists(to):
            to, k = os.path.join(box, '%s (%d)%s' % (stem, k, x)), k + 1
        _rename(os.path.join(half, os.path.basename(f)) if alone else half, to)
        if alone:
            shutil.rmtree(half, ignore_errors=True)
        out.append(to)
    return out


# ------------------------------------------------------------------------------------------------ who waits
def _file_id(p):
    return 'file:%s|%s' % (os.path.basename(p), _sig(p))


def _hero_id(i, bo3):
    return 'hero:%d|%s' % (i, bo3)


def own():
    """own_character.py, reading the hero list this PC uses"""
    import bw_characters as C
    import own_character as O
    O.DATA = os.path.dirname(C.HEROES)
    return O


def _raw():
    """the hero list as it stands on the disk"""
    import bw_characters as C
    h = M._json(C.HEROES).get('heroes')
    if not isinstance(h, list) or any(not isinstance(x, dict) or x.get('idx') != i for i, x in enumerate(h)) or not h:
        raise Stop('The hero list of the Character Maker cannot be read (%s).' % C.HEROES)
    return h


_IDX = {}


def packed(store=None):
    """{hero number: pack} of the finished packs"""
    store = store or M.store()
    ps, p = M.new_packs(store), os.path.join(store, 'packs.json')
    key = store, os.path.getmtime(p), os.path.getsize(p)
    if _IDX.get('key') != key:
        _IDX.update(key=key, rows={c[0]: d for d in ps for c in M.rows_of(os.path.join(store, d))})
    return _IDX['rows']


def mine(h, e):
    """is this row of the hero list the hero of our list? He may have a new name since"""
    return h.get('own_model') == e['model'] if h.get('own_model') else str((h.get('row') or {}).get('name')).upper() == e['name']


def there(p, files):
    """does the pack lie in the store? Its size, not its content: this is asked every time a window looks"""
    d = os.path.join(M.store(), p)
    ff = os.path.join(d, 'mod.ff')
    return all(os.path.isfile(os.path.join(d, n)) for n in files) and os.path.getsize(ff) == M._json(os.path.join(d, M.STAMP)).get('bytes')


def behind(led, raw, ps):
    """is something of an earlier click not finished?"""
    return bool(led['half']) or any(ps.get(p) != f or not there(p, f) for p, f in led['packs'].items()) or \
        any(e['idx'] is not None and not (e['idx'] < len(raw) and mine(raw[e['idx']], e)) for e in led['heroes'])


def _source(h, book):
    """(model file or folder for bw_model_in, why not) of a hero of the Character Maker"""
    s = own().source(h, book)
    if s['kind'] == 'none':
        return '', 'No model of this hero is on this PC. Add a model file with his name.'
    return (s['parts'][0], '') if s['kind'] == 'download' else ('', '')


def waiting(game, everything=True):
    """[{'name', 'idx' or None, 'source', 'why_not' or '', 'kind': 'file' | 'hero' | 'made' | 'finish', 'old'}]. why_not: he does not come in by himself, and why.
    everything=False: without the heroes up to 744 that never had a pack ('old'; the first time that list needs about 10 seconds). Changes nothing"""
    led, out, none = read(), [], ''
    try:
        ps, have = M.new_packs(), packed()
    except Stop:
        ps, have, none = {}, {}, 'The finished character packs are not on this PC yet (%s). New ones go in behind them.' % M.store()
    raw = _raw()
    if not none and behind(led, raw, ps):
        out.append({'name': HALF, 'idx': None, 'source': _list(), 'why_not': '', 'kind': 'finish', 'old': False})
    box, seen = in_the_box(), set()
    for p, why in box:
        if not led['refused'].get(_file_id(p)):                                    # a refused folder does not hide the good ones that came out of it
            seen.add(os.path.basename(p))
        out.append({'name': shown(p), 'idx': None, 'source': p,
                    'why_not': why or none or led['refused'].get(_file_id(p), ''), 'kind': 'file', 'old': False})
    for e in led['heroes']:                                                        # made in a click that was cut off, and his file is gone from the inbox
        if not e['pack'] and (e.get('item') not in seen or e.get('hold')):
            out.append({'name': M.nice(e['name']), 'idx': e['idx'], 'source': home(e), 'why_not': none or (e.get('hold', '') if whole(e) else GONE), 'kind': 'made', 'old': False})
    mine_ = {e['idx'] for e in led['heroes'] if e['idx'] is not None} | {e.get('hero_idx') for e in led['heroes']}
    if none:
        return out
    left = [h for h in raw[1:] if h['idx'] not in have and h['idx'] not in mine_ and (everything or h['idx'] >= FIRST_NEW)]
    if left:
        O, book, bad = own(), None, ''
        who = {h['idx']: h for h in O.heroes()}
        try:
            book = O.Book(cache=os.path.join(room(), '_book.json'))
        except (ValueError, OSError, RuntimeError) as e:
            bad = str(e)
        for r in left:
            h = who[r['idx']]
            at, why = ('', bad) if bad else _source(h, book)
            out.append({'name': M.nice(h['name']), 'idx': h['idx'], 'source': at or str(h['bo3_id'] or h['name']), 'why_not': why or led['refused'].get(_hero_id(h['idx'], h['bo3_id']), ''),
                        'kind': 'hero', 'old': h['idx'] < FIRST_NEW})
    return out


def _entry_of(led, key):
    return next((e for e in led['heroes'] if e['key'] == str(key).split('made:')[-1]), None)


def holds(key):
    """is this one made and waits for a look at his picture? key: of the list, or 'made:' and that"""
    e = _entry_of(read(), key)
    return bool(e and not e['pack'] and e.get('hold') and whole(e))


def fine(key):
    """a man has looked at him: he comes in with the next click"""
    led = read()
    e = _entry_of(led, key)
    if not e or not e.get('hold'):
        raise Stop('That character does not wait for a look any more.')
    e['hold'] = ''
    write(led)


def forget(key):
    """he does not come in. What was made of him is kept in the folder taken_out"""
    led = read()
    e = _entry_of(led, key)
    if not e or e['pack'] or e['idx'] is not None:
        raise Stop('That character is in a pack already, so he cannot be taken out here.')
    to = os.path.join(room(), 'taken_out')
    os.makedirs(to, exist_ok=True)
    if os.path.isdir(home(e)):
        _rename(home(e), os.path.join(to, '%s_%s' % (K.new_id(to), e['slug'])))
    led['heroes'].remove(e)
    write(led)


def todo(game):
    """for the one button: (would a click add somebody?, [sentences about those who cannot come in])"""
    try:
        w = waiting(game, False)
        said = ['%s %s: %s' % (i['name'], 'is made and not in yet' if LOOKS in i['why_not'] else 'did not come in', i['why_not']) for i in w if i['why_not']]
        new = any(not i['why_not'] for i in w)
        if not new:
            _rows(game)
    except Exception as e:  # noqa: BLE001 - whatever is wrong here, the button works for the operator and the zombies
        return False, ['Your new characters: %s' % (str(e) if isinstance(e, Stop) else 'something is wrong with their list (%s: %s)' % (type(e).__name__, e))]
    return new, said


# ------------------------------------------------------------------------------------------------ the hero list and the page (character_maker_core)
def _core():
    import character_maker_core as Core
    return Core


def hero_list(game, full=False):
    """the Character Maker's own model, reading this game folder. Heroes that stand in the list and are not in the game yet stay behind the others:
    its load() alone would drop them. full: also what it needs to make a new hero"""
    import bw_characters as C
    Core = _core()

    class List(Core.Model):
        def _load_side_data(self):
            if full:
                return super()._load_side_data()
            self.bo3_sig, self.bodies_known, self.voice_packs = None, [], {}
    menu = os.path.join(game.mods, 'blackwing_menu')
    p = Core.Paths(proto=os.path.dirname(os.path.dirname(os.path.dirname(C.HEROES))), data_dir=os.path.dirname(C.HEROES), kronos=game.kronos, lua=os.path.join(menu, 'lua'),
                   images=os.path.join(menu, 'images'), models_lua=os.path.join(game.mods, 'forge_tool', 'lua', 'zm_builder_models_post.lua'))
    if not all(os.path.isfile(f) for f in (p.heroes_lua, p.extras_lua, p.bodies_lua, p.sections_lua)):
        raise Stop('The hero lists of the mod blackwing_menu are not in this Kronos folder.')
    raw = _raw()
    try:
        m = List(p)
    except (ValueError, KeyError, OSError) as e:
        raise Stop('The hero list in the game cannot be read (%s).' % e)
    m.heroes += raw[len(m.heroes):]
    if any(h['idx'] != i for i, h in enumerate(m.heroes)):
        raise Stop('The hero list in the game and the one of the Character Maker do not fit together. Open the Character Maker and look at its check.')
    return m


def _again(e, i):
    h = copy.deepcopy(e['hero'])
    h['idx'] = h['row']['idx'] = i
    return h


def _bare(h, e):
    """a hero without a picture on the page, and we have made him one"""
    return bool(e.get('img') and not h['row'].get('img'))


def seat(m, led):
    """every hero of our list on his place in the hero list. -> (was one missing there?, [(entry, new number)]). A place somebody else has by now (the
    Character Maker was open meanwhile) stays his, and ours gets a number nobody had"""
    new, late, moved = False, [], []
    for e in sorted((e for e in led['heroes'] if e['idx'] is not None), key=lambda e: e['idx']):
        h = m.hero(e['idx'])
        if h and mine(h, e):
            new, h['own_model'] = new or h.get('own_model') != e['model'] or _bare(h, e), e['model']
            if _bare(h, e):
                h['row']['img'] = e['img']
        elif e['idx'] == len(m.heroes):
            m.heroes.append(_again(e, e['idx']))
            new = True
        else:
            late.append(e)
    for e in late:
        moved.append((e, len(m.heroes)))
        m.heroes.append(_again(e, len(m.heroes)))
    return new or bool(moved), moved


def save_list(m, led):
    """our heroes into characters.json. Every other hero and the check sums stay as they are there: whose words count, the list's or the game's, is the Character
    Maker's business. When it reads the game's shorter list back in before ours are in the game, the next click puts them in again"""
    p = m.p.json
    j, own_ = M._json(p), {e['idx']: e for e in led['heroes'] if e['idx'] is not None}
    h = j['heroes']
    for i, x in enumerate(m.heroes):
        if i >= len(h):
            h.append({k: v for k, v in x.items() if k != 'new'})
        elif i in own_ and mine(h[i], own_[i]):
            h[i]['own_model'] = own_[i]['model']
            if _bare(h[i], own_[i]):
                h[i]['row']['img'] = own_[i]['img']
        elif i in own_:
            h[i] = x
    new = json.dumps(j, indent=1, ensure_ascii=False) + '\n'
    if K.read_bytes(p) == new.encode('utf-8'):
        return
    keep = os.path.join(room(), 'kept')
    os.makedirs(keep, exist_ok=True)
    K._copy(p, os.path.join(keep, 'characters.json.' + K.new_id(keep)))
    K.write_atomic(p, new.encode('utf-8'))


def rows(game):
    """[(relative path, now, should be)] for bw_my_operator.scripts(): the hero lists of the menu and the faces, for the heroes whose pack is in the store.
    Text, a face as bytes. Never takes a row of another hero out. What is wrong with them never stops the operator and the zombies: then nothing of them
    is written, and todo() says why"""
    try:
        return _rows(game)
    except Exception:  # noqa: BLE001
        return []


def _rows(game):
    led = read()
    done = [e for e in led['heroes'] if e['pack'] and e['idx'] is not None]
    if not done:
        return []
    lua, images = os.path.join(game.kronos, M.LUA_DIR), os.path.join(game.mods, 'blackwing_menu', 'images')
    faces = [(e['img'], os.path.join(room(), 'faces', e['img'] + '.png')) for e in done if e.get('img')]
    faces = [(n, f) for n, f in faces if os.path.isfile(f) and not os.path.isfile(os.path.join(images, n + '.png'))]
    have = M._text(lua + 'blackwing_heroes_data_post.lua')
    if not faces and all('{ idx=%d, name=' % e['idx'] in have for e in done):
        return []
    m = hero_list(game)
    if seat(m, led)[1]:                                                            # a number changes hands: add() does that first, with the pack
        return []
    Core, out = _core(), []
    code = lambda text, t: {x.split(' --')[0].strip() for x in Core.block_lines(text, t) or []}     # the names behind the rows are only notes
    texts = {p: t for p, t in m.outputs(include_bo3=False).items() if p != m.p.json}
    bad = _lua_checks(m, texts)
    if bad:
        raise Stop('The new rows for the OPERATORS page do not load: %s' % bad)
    for p, new in texts.items():
        old = Core.read(p)
        if old == new:
            continue
        for t, (attr, *_r) in Core.BLOCKS.items():
            if getattr(m.p, attr) == p and [x for x in code(old, t) - code(new, t) if t != 'heroes' or not re.match(r'\{ idx=(%s), ' % '|'.join(str(e['idx']) for e in done), x)]:
                raise Stop('The hero list in the game is not the one of the Character Maker. Open the Character Maker, press Save once, then click again')
        out.append((os.path.relpath(p, game.kronos).replace('\\', '/'), old, new))
    return out + [('mods/blackwing_menu/images/%s.png' % n, '', K.read_bytes(f)) for n, f in faces]


def _lua_checks(m, texts=None):
    try:
        bad = m.lua_checks(texts)
    except ImportError as e:
        raise Stop('A part of Python is missing for the hero lists (%s).' % e.name)
    return bad[0][2] if bad else ''


def zombie_packs(game):
    """the new packs that hold somebody the zombies wear: bw_my_operator.plan(also=...) switches them on where there is room (points, 14 packs a map)"""
    new = {p: r for p, r in M.packs(game).items() if int(p[-2:]) >= FIRST_PACK}
    if not new:
        return []
    import bw_characters as C
    worn = C.S.own_listed(C.B.sw_section(C.B.load()))
    return [p for p, r in sorted(new.items()) if any(m in worn for _i, m, _n in r['rows'])]


# ------------------------------------------------------------------------------------------------ the store
def _files(d):
    return {n: K.sha(os.path.join(d, n)) for n in sorted(K.files_of(d))}


def dress(d, pack, heroes):
    """the small files of a pack folder that already holds mod.ff, bw_models.json and custom_ff_maker.json, as finish_packs.py makes them"""
    ff, n = os.path.join(d, 'mod.ff'), len(heroes)
    rows_ = [dict({k: e[k] for k in ('idx', 'name', 'slug', 'era', 'model', 'verts', 'height_inches')}) for e in heroes]
    M.S.rows_ok([(r['idx'], r['model']) for r in rows_])
    held = {m.get('name') for m in M._json(os.path.join(d, 'bw_models.json')).get('models') or []}
    if held != {r['model'] for r in rows_}:
        raise Stop('Pack %s does not hold the characters it should. Nothing was changed.' % pack[-2:])
    put = lambda name, j: K.write_atomic(os.path.join(d, name), json.dumps(j, indent=1, ensure_ascii=False).encode('utf-8'))
    put('characters.json', {'format': 'blackwing_own_characters/1', 'zone': 'kmod_' + pack, 'live_tested': False, 'characters': rows_, 'gun_bone': GUN_BONE['name']})
    K.write_atomic(os.path.join(d, 'README.md'), ('''# Blackwing characters, pack %s

%d of your own new heroes, for the OPERATORS page and for the zombies. Each has the gun bone (tag_weapon_right) and the three values BO7 needs to bend and
draw a body (bw_skin_check.py). Made by the Blackwing Character Studio (tools/bw_new_characters.py), which builds this pack again when a new hero comes in.

- `mod.ff`: the models and pictures. Stock Mod Zones gives it to the game; that mod has to be on.
- `mod.json` and `lua/%s_list_post.lua` are written into the game folder by the Character Studio: where it loads, and who is in it.
- `blackwing_pack.json`: which build this is.

Looks only: no collision, no first-person hands. Checked offline; read what a real match said in the Character Studio.
''' % (pack[-2:], n, pack)).encode('utf-8'))
    put(M.STAMP, {'format': 'blackwing_character_pack/2', 'pack': pack, 'made': time.strftime('%Y-%m-%d', time.localtime(os.path.getmtime(ff))), 'heroes': n,
                  'bytes': os.path.getsize(ff), 'mod_ff': K.sha(ff), 'gun_bone': GUN_BONE['name'], 'skin': 1, 'numbers': [r['idx'] for r in rows_]})
    return _files(d)


def _rename(a, b):
    """a folder somebody looks into (a virus scanner) cannot be renamed for a moment"""
    os.makedirs(os.path.dirname(b), exist_ok=True)
    for k in range(20):
        try:
            return os.rename(a, b)
        except PermissionError:
            if k == 19:
                raise Stop('%s is in use by another program. Close it, then try again.' % a) from None
            time.sleep(.25)


def swap(led, pack, new, heroes, log=print):
    """the finished folder `new` (inside the store) becomes the pack. The plan is written down first: finish() can end it from every point"""
    files = _files(new)
    led['half'] = {'pack': pack, 'from': os.path.relpath(new, M.store()).replace('\\', '/'), 'files': files, 'heroes': heroes}
    write(led)
    finish(led, log)


def _entry(pack, files):
    """one pack in packs.json (files None = out); the others stay as they are"""
    store = M.store()
    M.new_packs(store)
    j = M._json(os.path.join(store, 'packs.json'))
    j['packs'].pop(pack, None)
    if files:
        j['packs'][pack] = files
    j['heroes'] = sum(len(M.rows_of(os.path.join(store, p))) for p in j['packs'])
    K.write_atomic(os.path.join(store, 'packs.json'), json.dumps(j, indent=1).encode('utf-8'))


def _lost(led, p, log):
    """this pack is not whole any more: it goes out of packs.json, and who was in it waits for the next build (with his number)"""
    log('Pack %s is not whole. It is built again.' % p[-2:])
    _entry(p, None)
    for e in led['heroes']:
        if e['pack'] == p:
            e.update(pack=None, was=p)
    led['packs'].pop(p, None)
    led['lost'], led['shut'] = sorted(set(led['lost']) | {p}), [x for x in led['shut'] if x != p]
    write(led)


def finish(led, log=print):
    """ends a change of names that was begun. Each step looks first whether it was done already"""
    h = led['half']
    if not h:
        return
    store = M.store()
    new, to = os.path.join(store, h['from']), os.path.join(store, h['pack'])
    if os.path.isdir(new):
        if os.path.isdir(to):
            old = os.path.join(store, '_old')
            _rename(to, os.path.join(old, '%s_%s' % (h['pack'], K.new_id(old))))
        _rename(new, to)
    if not os.path.isdir(to) or _files(to) != h['files']:                          # the drive lost it: they are built again, the new ones have no number yet
        led['half'] = None
        return _lost(led, h['pack'], log)
    _entry(h['pack'], h['files'])
    by = {e['key']: e for e in h['heroes']}
    led['heroes'] = [by.pop(e['key'], e) for e in led['heroes']] + list(by.values())
    led['packs'][h['pack']], led['half'] = h['files'], None
    led['lost'] = [p for p in led['lost'] if p != h['pack']]
    write(led)
    old = os.path.join(store, '_old')                                              # one older build of a pack is kept, the ones before it only fill the drive
    for d in sorted(d for d in os.listdir(old) if d.startswith(h['pack'] + '_'))[:-1] if os.path.isdir(old) else []:
        shutil.rmtree(os.path.join(old, d), ignore_errors=True)


def heal(game, log=print, said=None):
    """before the packs go into the game: a pack of ours whose content the drive has damaged goes out of the store, so the operator and the zombies go in without
    it, and the next click builds it again. Only the packs that would be copied now are read. -> was there one?"""
    bad = []
    try:
        with M.only(game, 'new.lock', BUSY):
            led = read()
            if led['half'] or not led['packs']:
                return False
            ps, store = M.new_packs(), M.store()
            for p in M.old_packs(game, M.packs(game), ps):
                if p in led['packs'] and _files(os.path.join(store, p)) != led['packs'][p]:
                    _lost(led, p, log)
                    bad.append(p)
    except (Stop, OSError, ValueError, KeyError) as e:                             # bw_my_operator looks at every file itself and says what is wrong
        log(str(e))
    if bad and said is not None:
        said.append('Pack %s with new characters was damaged on the drive and is not in now. Press the button once more: it is built again.' % _and([p[-2:] for p in bad]))
    return bool(bad)


def settle(game, led, log=print, full=False, deep=False):
    """everything an earlier click left open, and what another tool changed since: names, packs.json, hero list, numbers. -> the hero list. deep: reads the packs too"""
    finish(led, log)
    store = M.store()
    ps = M.new_packs(store)
    for p, f in list(led['packs'].items()):
        if deep:
            log('Checking pack %s' % p[-2:])
        ok = there(p, f) and (not deep or _files(os.path.join(store, p)) == f)
        if ok and ps.get(p) == f:
            continue
        if ok and _files(os.path.join(store, p)) == f:                             # packs.json was made new without our packs
            _entry(p, f)
            continue
        _lost(led, p, log)
    m = hero_list(game, full)
    new, moved = seat(m, led)
    for p in sorted({e['pack'] for e, _i in moved if e['pack']}):
        now = {e['key']: i for e, i in moved}
        here = [dict(e, idx=now.get(e['key'], e['idx'])) for e in led['heroes'] if e['pack'] == p]
        for e in here:
            e['hero'] = _again(e, e['idx'])
        for e, i in moved:
            if e['pack'] == p:
                log('%s has number %d now, somebody else has %d.' % (M.nice(e['name']), i, e['idx']))
        fresh = os.path.join(store, '_new', '%s_%s' % (p, K.new_id(os.path.join(store, '_new'))))
        os.makedirs(fresh)
        for n in ('mod.ff', 'bw_models.json', 'custom_ff_maker.json'):
            K._copy(os.path.join(store, p, n), os.path.join(fresh, n))
        dress(fresh, p, sorted(here, key=lambda e: e['idx']))
        swap(led, p, fresh, here, log)
    for e, i in moved:
        if not e['pack']:
            e['idx'], e['hero'] = i, _again(e, i)
            write(led)
    if new:
        save_list(m, led)
    return m


# ------------------------------------------------------------------------------------------------ may something heavy run now?
def _drive(p):
    return os.path.splitdrive(os.path.abspath(p))[0].upper() or os.path.abspath(p)[:3]


def _free(p):
    while not os.path.exists(p):
        up = os.path.dirname(p)
        if up == p:
            raise Stop('The drive %s is not there. Connect it, or choose another folder for the new characters in the settings.' % p.rstrip('/' + chr(92)))
        p = up
    return shutil.disk_usage(p).free / 2 ** 30


def may_build(pixels=0):
    """'' or the reason to wait a little (the PC is busy, BO7 runs). A drive that is too full is a Stop: one sentence that says which one and how much"""
    import bw_test_scheduler as sch
    snap = sch.snapshot()
    ok, why = sch.verdict(snap, True)
    need = {d + ':': [v, sch.MIN_FREE_DISK_GB] for d, v in snap['disk_free_gb'].items()}
    for p, gb in ((room(), 4 + pixels * 10 / 2 ** 30), (M.store(), 2)):             # the linker keeps about six copies of the pictures beside each other
        d = need.setdefault(_drive(p), [_free(p), 0])
        d[1] = max(d[1], gb)
    low = [(d, *x) for d, x in sorted(need.items()) if x[0] < x[1]]
    if low:
        raise Stop('Not enough free space for new characters: %s. Make room there, then press the button again.' % _and(
            ['drive %s has %.1f GB free and needs %.0f GB (%.1f GB more)' % (d, a, b, b - a + .05) for d, a, b in low]))
    try:
        import bw_build_guard
        bw_build_guard.assert_build_allowed('new characters')
    except RuntimeError as e:
        raise Stop('Gaming Mode is on, so nothing heavy runs now. Switch it off, then press the button again. (%s)' % str(e).split('. ')[0])
    return '' if ok else why


def _button():
    import bw_one_button
    return bw_one_button


def _halted(stop):
    if stop.is_set():
        raise _button().Cancelled('Stopped. What is finished stays, the next click goes on from there.')


def _until_free(game, pixels, log, stop, waiting):
    """comes back when the PC is free for a build"""
    B, said = _button(), None
    while True:
        B.wait_closed(game, log, stop, waiting)
        why = may_build(pixels)
        if not why:
            if said and waiting:
                waiting('')
            return _halted(stop)
        if re.sub(r'\d+', '', why) != said:
            said = re.sub(r'\d+', '', why)
            log('This PC is busy (%s). It goes on by itself.' % why)
        if waiting:
            waiting(B.BUILD)
        stop.wait(15)
        _halted(stop)


# ------------------------------------------------------------------------------------------------ the heavy work, as its own program: it can be ended at any moment
def _fast(p):
    """Windows puts a below-normal program without a window on the few slow cores, where loading alone took minutes (seen 12-23). Its priority stays low"""
    if os.name == 'nt':
        import ctypes
        k, q = ctypes.WinDLL('kernel32'), (ctypes.c_ulong * 3)(1, 1, 0)
        k.SetProcessInformation(ctypes.c_void_p(int(p._handle)), 4, ctypes.byref(q), 12)


def child(kind, j, game, log, stop):
    """runs `take` or `pack` below normal priority. BO7 or the launcher opened: ended at once (Opened). -> what it wrote down"""
    box = os.path.join(room(), 'work')
    tmp = os.path.join(box, 'tmp')
    os.makedirs(tmp, exist_ok=True)
    j = dict(j, result=os.path.join(box, kind + '_result.json'), boss=os.getpid())
    K.write_atomic(j['result'], b'{}')
    job = os.path.join(box, kind + '.json')
    K.write_atomic(job, json.dumps(j, ensure_ascii=False).encode('utf-8'))
    p = subprocess.Popen(_button().python() + ['-u', '-B', os.path.abspath(__file__), '_' + kind, job], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                         encoding='utf-8', errors='replace', creationflags=NOWIN | LOW, env=dict(os.environ, PYTHONUTF8='1', PYTHONDONTWRITEBYTECODE='1', BW_OWN_CHARACTERS=room(), TEMP=tmp, TMP=tmp))
    _fast(p)
    said = []

    def hear():
        for s in p.stdout:
            said.append(s.rstrip())
            log(s.rstrip())
    t = threading.Thread(target=hear, daemon=True)
    t.start()
    try:
        while p.poll() is None:
            M.still_closed(game)
            _halted(stop)
            stop.wait(1)
    except BaseException:
        end(p)
        raise
    finally:
        t.join(20)
        if not t.is_alive():
            p.stdout.close()
    r = M._json(j['result'])
    if not r.get('end'):
        with open(os.path.join(box, kind + '_failed.log'), 'w', encoding='utf-8') as f:
            f.write('\n'.join(said))
        raise Stop('The part that makes the characters ended too early (%s). Nothing was changed. Press the button again to go on.' % ((said or ['no word'])[-1][:200]))
    return r


def end(p):
    """the program and everything it started (Blender, the linker)"""
    if os.name == 'nt':
        subprocess.run(['taskkill', '/PID', str(p.pid), '/T', '/F'], capture_output=True, creationflags=NOWIN | 0x20)              # normal priority: this one may not wait on a busy PC
    else:
        p.kill()
    p.wait(60)


def _worker(kind, file):
    global room
    j = M._json(file)
    room = lambda: j['room']                                                       # the one of the program that started this

    def orphan():                                                                  # the window is gone: nobody waits for this any more
        import ctypes
        k = ctypes.WinDLL('kernel32')
        k.OpenProcess.restype, k.WaitForSingleObject.argtypes = ctypes.c_void_p, [ctypes.c_void_p, ctypes.c_uint32]
        h = k.OpenProcess(0x100000, False, j['boss'])                              # not a pipe to read from: a waiting read blocks the libraries that load meanwhile
        if h:
            k.WaitForSingleObject(h, 0xFFFFFFFF)
        subprocess.run(['taskkill', '/PID', str(os.getpid()), '/T', '/F'], capture_output=True, creationflags=NOWIN)
    threading.Thread(target=orphan, daemon=True).start()
    {'take': take, 'pack': build}[kind](j)
    sys.stdout.flush()
    os._exit(0)


def _full(e):
    """the PC's fault, not the file's"""
    import bw_test_scheduler as sch
    return isinstance(e, MemoryError) or isinstance(e, OSError) and (e.errno == errno.ENOSPC or getattr(e, 'winerror', 0) in (39, 112)) or bool(sch.RESOURCE_SIGNS.search(str(e)))


def _in_use(e):
    return isinstance(e, PermissionError) or getattr(e, 'winerror', 0) in (32, 33)


def _later(e):
    """the PC's fault too, but only for this one file: Blender got no time, is missing, the drive has no room to unpack it, or another program has it open"""
    return _in_use(e) or bool(re.search('PC is very busy|too little free space|Blender is needed', str(e)))


def _plain(e, name):
    if _in_use(e):
        return '%s can not be read now: another program has %s open.' % (M.nice(name), os.path.basename(str(e.filename or '')) or 'a file of it')
    t = ' '.join((str(e) or type(e).__name__).split())[:300]
    return t if isinstance(e, ValueError) and type(e) is not ValueError and ' ' in t else '%s can not be made: %s' % (M.nice(name), t)


def key_of(f):
    """the content of a model file and of the pictures beside it: two clone troopers have the same body. The points of a .gltf stand in the .bin files beside it"""
    beside = [a for a, _n in _with(f)[1:] if os.path.isfile(a)] + [os.path.join(d, n) for a, _n in _with(f)[1:] if os.path.isdir(a) for d, _s, names in os.walk(a) for n in names if n.lower().endswith(BESIDE[:9])]
    return hashlib.sha256(' '.join([_sum(f)] + sorted({_sum(a) for a in beside})).encode()).hexdigest()


_SUMS = {}


def _sum(p):
    """the check sum of a file, worked out once: many models of a folder share their pictures"""
    st = os.stat(p)
    at = os.path.normcase(os.path.abspath(p)), st.st_size, st.st_mtime_ns
    if at not in _SUMS:
        _SUMS[at] = K.sha(p)
    return _SUMS[at]


def _letters(name):
    """(letters, number or letter behind them) for a comparison: OBI-WAN and OBIWAN, ASHOKANEW1 -> ashoka 1, TROOPER B -> trooper b"""
    w = [x for x in re.findall('[a-z0-9]+', name.lower()) if x not in DULL] or re.findall('[a-z0-9]+', name.lower())
    tag = w.pop() if len(w) > 1 and re.fullmatch(r'\d+|[a-z]', w[-1]) else ''
    t = re.fullmatch(r'(.*?)(\d*)', ''.join(w))
    c = re.sub('(?<=[a-z]{4})(new|final|fixed|copy|export|low|high)$', '', t.group(1))
    return c, tag or t.group(2)


def _twin(a, b):
    """the same name, also with two letters changed over (ahsoka, ashoka)"""
    return a == b or len(a) == len(b) >= 5 and sorted(a) == sorted(b)


def _same_man(a, b):
    (a, x), (b, y) = _letters(a), _letters(b)
    return bool(a and b) and not (x and y and x != y) and (_twin(a, b) or min(len(a), len(b)) >= 3 and (a in b or b in a))


def _of_folder(name, folder):
    """is this file about whom the folder is named after? darth-maul: MAUL, DARTHMAUL"""
    w, c = re.findall('[a-z0-9]+', folder.lower()), _letters(name)[0]
    return len(c) >= 3 and any(_twin(c, ''.join(w[i:k])) for i in range(len(w)) for k in range(i + 1, len(w) + 1))


def _part_of(name, real):
    """a file that is no character of its own: '' or whose movement or weapon it is ('-' = nobody's)"""
    w = name.lower().split()
    n = next((i for i in range(len(w), 0, -1) if w[i - 1].rstrip('0123456789') not in MOVES | THINGS), 0)
    if n == len(w):
        return ''
    if not n:
        return '-'
    base = name_of(' '.join(w[:n]))
    return next((r for r in real if r != name and (r == base or len(_letters(base)[0]) >= 3 and _letters(base)[0] == _letters(r)[0])), '')


def _title(f):
    """(the name in a file's name, is it only a movement?, its level): ezio@walk is Unity's name for a movement, ewok_lod1 the coarser ewok"""
    stem = os.path.splitext(os.path.basename(f))[0]
    lod = re.search(r'[ _.\-]*lod[ _.\-]?(\d+)$', stem, re.I)
    stem = stem[:lod.start()] if lod else stem
    return name_of(stem.split('@')[0] or stem), '@' in stem, int(lod.group(1)) if lod else 0


def who_is_in(item, files):
    """([(name, [model files, the best one first])], [files that are only a movement or a weapon]). The same character in several files is one: in several kinds, in
    several levels, or under two names that both mean the one the folder is named after"""
    by, folder = {}, name_of(stem_of(item))
    for k, f in enumerate(files):                                                  # bw_model_in.find() has the best one first
        (n, moves, lod), x = _title(f), os.path.splitext(f)[1].lower()
        by.setdefault(n, []).append((moves, lod, MODELS.index(x) if x in MODELS else 99, k, f))
    best = lambda v: [x[-1] for x in sorted(v)]
    if len(by) == 1 and os.path.isfile(item) and not item.lower().endswith('.zip'):
        return [(n, best(v)) for n, v in by.items()], []
    real, left = {n: v for n, v in by.items() if not dull(n)}, []
    parts = {n: _part_of(n, real) for n in real}
    if not all(parts.values()):
        left = [x[-1] for n in real if parts[n] for x in real[n]]
        real = {n: v for n, v in real.items() if not parts[n]}
    men = []                                                                       # [[name, ...]] of one character each
    for n in sorted(real, key=lambda n: (-len(_letters(n)[0]), n)):
        mine_ = _of_folder(n, folder) and not dull(folder)
        g = next((g for g in men if (all(_same_man(n, m) for m in g) if mine_ and all(_of_folder(m, folder) for m in g) else all(_twin(_letters(n)[0], _letters(m)[0]) and _letters(n)[1] == _letters(m)[1] for m in g))), None)
        g.append(n) if g else men.append([n])
    if len(men) < 2:                                                               # one character: the name the player gave the folder or zip
        n, v = folder, sum(real.values(), [])
        return [(n if not dull(n) else men[0][0] if men else n, best(v) + best(x for m, y in by.items() if dull(m) for x in y))], left
    return sorted((g[0], best(sum((real[n] for n in g), []))) for g in men), left


def _too_much(info, name):
    O = own()
    if info['verts'] > MOST:
        return '%s has %s points, the most is %s. Make the model simpler first.' % (M.nice(name), format(info['verts'], ','), format(MOST, ','))
    if info['pixels'] > O.PIXELS:
        return 'The pictures of %s are too big (%d million points, the most is %d). Make them smaller first.' % (M.nice(name), info['pixels'] / 1e6, O.PIXELS / 1e6)
    return ''


def _make(j, c, name, fs, keys, slugs, seat):
    """one character out of the first of his files that is good enough"""
    import bw_model_in as I
    O, first = own(), None
    for f in fs:
        try:
            c['key'], k = keys[f], 2
            slug = base = j['again'].get(c['key']) or O.slug(name)[:40].strip('_')
            while slug in slugs:
                slug, k = '%s_%d' % (base[:37], k), k + 1
            h = dict(j['h'] or {'idx': seat['idx'] if seat else j['idx'], 'name': name, 'era': seat['era'] if seat else 'LEGO' if 'LEGO' in name else '', 'bo3_id': None}, slug=slug)
            print('Making %s' % M.nice(name), flush=True)
            shutil.rmtree(os.path.join(j['room'], 'made', slug), ignore_errors=True)                     # a try that was cut off
            info = I.convert(f, h, j['room'], print) if f else O.convert(h, O.Book(cache=os.path.join(j['room'], '_book.json')), print)
            why = _too_much(info, name) or ' '.join(I.faults(info))
            c.update(slug=slug, model=info['model'], verts=info['verts'], pixels=info['pixels'], height_inches=info['height_inches'], source=os.path.basename(f) if f else ' + '.join(info['source']))
            if why:
                raise O.Missing(why)
            if not whole(c):
                raise O.Missing('%s can not be made: not all of its files were written.' % M.nice(name))
            c['look'] = [str(x) for x in (info.get('model_in') or {}).get('look') or []]
            c['picture'], c['face'] = str(I.picture(info, j['room'])), str(I.face(info, j['room']))
        except Exception as e:  # noqa: BLE001 - the next file of him may be better. A fault of the PC says nothing about this one
            if _full(e) or _later(e):
                raise
            first = first or (f, e)
            if f == fs[-1]:
                raise first[1] from None
            print('%s: %s' % (os.path.basename(f), _plain(e, name)), flush=True)
            continue
        slugs.add(slug)
        j['known'][c['key']] = M.nice(name)                                        # a copy of him in the same folder is nobody new
        if first:
            c['note'] = '%s was made of %s and not of %s: %s' % (M.nice(name), os.path.basename(f), os.path.basename(first[0]), ' '.join(str(first[1]).split())[:300].split(' can not be made: ')[-1])
        elif f and {_title(x)[0] for x in fs if not dull(_title(x)[0])} - {_title(f)[0]}:
            c['note'] = '%s was made of %s. The other files of the folder mean the same character. When one of them is somebody else, add it alone.' % (M.nice(name), os.path.basename(f))
        return


def take(j):
    """one thing out of the inbox, or one hero of the Character Maker -> made characters, written down one by one"""
    import bw_characters as C
    C.HEROES = os.path.join(j['data'], 'characters.json')
    O = own()
    O.OUT = j['room']
    import bw_model_in as I
    got = {'chars': []}
    save = lambda: K.write_atomic(j['result'], json.dumps(got, ensure_ascii=False).encode('utf-8'))
    try:
        files = list(I.find(j['path'])) if j['path'] else [None]
        if not files:
            raise O.Missing('No character model is in it (glb, gltf, fbx, blend, cast or xmodel_bin).')
        people, left = who_is_in(j['path'], files) if not j['h'] else ([(j['h']['name'], files[:1])], [])
    except Exception as e:  # noqa: BLE001 - the sentence goes to the player
        got['again' if _full(e) else 'why'], got['later'] = _plain(e, j['name']), _later(e)
        people = []
    names, slugs = {n.upper() for n in j['names']}, set(j['slugs'])
    if people and left:
        got['notes'] = ['Out of %s only %s was taken. Left out as movements or weapons: %s.' % (j['name'], _and([M.nice(n) for n, _f in people]), _and(sorted({os.path.basename(f) for f in left})[:6]))]
    for name, fs in people:
        c = {'name': name}
        try:
            keys = {f: key_of(f) if f else j['id'] for f in fs}
            fs = sorted(fs, key=lambda f: keys[f] not in j['again'])                # the one he was made of before
            seat = j['seats'].get(name) if not j['h'] else None
            c['key'] = next((keys[f] for f in fs if keys[f] in j['known']), keys[fs[0]])
            if c['key'] in j['known']:
                c['same'] = j['known'][c['key']]
            elif not re.search('[A-Z]', name):
                c['name'] = stem_of(j['path'])
                raise O.Missing('Its name "%s" has no letters from A to Z, and the game can show no others. Give the file a name with them, then add it again.' % c['name'])
            elif not j['h'] and not seat and name in names and c['key'] not in j['again']:
                raise O.Missing('There is a character called %s already. Give the file another name, then it comes in as its own character.' % M.nice(name))
            else:
                names.add(name)
                if seat:
                    c.update(hero_idx=seat['idx'], era=seat['era'])
                _make(j, c, name, fs[:4], keys, slugs, seat)
        except Exception as e:  # noqa: BLE001 - one bad file never stops the others
            if _full(e):
                got['again'] = '%s could not be finished: %s' % (M.nice(name), ' '.join(str(e).split())[:200] or 'not enough memory')
                break
            c['why'], c['later'] = _plain(e, name), _later(e)
        got['chars'].append(c)
        save()
    got['end'] = True
    save()


def build(j):
    """the pack: gun bone, linker, every check of build_packs.py. Writes only below <room>/work"""
    O = own()
    C = O.C
    import bw_operator_rig as R
    import bw_skin_check as SK
    from pathlib import Path
    got = {'bad': {}}
    folder, infos, skel = j['pack'], [], O.skeleton() + [GUN_BONE]
    O.OUT = os.path.join(j['work'], 'input')
    try:
        if SK.C is not C or not hasattr(C, 'patch_skinned') or R.C is not C:
            raise RuntimeError('two versions of the pack builder are mixed up')
        for e in j['heroes']:
            src, dst = os.path.join(j['room'], 'made', e['slug'], e['model'] + '.cast'), os.path.join(O.OUT, 'made', e['slug'], e['model'] + '.cast')
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            c = K.read_json(os.path.join(os.path.dirname(src), 'character.json'))
            try:
                if R.append_socket(Path(src), Path(dst), skel) != c['verts']:
                    raise ValueError('its points do not add up')
            except (ValueError, KeyError, IndexError) as x:
                got['bad'][e['model']] = '%s can not hold a gun: %s.' % (M.nice(e['name']), str(x).rstrip('.'))
            infos.append(dict(c, idx=e['idx'] or 0, name=e['name']))
        if not got['bad']:
            shutil.rmtree(j['out'], ignore_errors=True)
            mod = O.zone(folder, infos, shown='BLACKWING CHARACTERS %s (%d HEROES)' % (folder[-2:], len(infos)), zones=j['out'], log=lambda *a: print(*a, flush=True))
            ff = os.path.join(mod, 'mod.ff')
            ok = C.check_zone_file(ff, 'kmod_' + folder)
            seen = SK.check(ff)
            got['bad'] = {m: '%s could not be seen in BO7: %s.' % (m, ', '.join(w)) for m, w in seen['bad'].items()}
            if not ok[0]:
                got.update(alone=True, stop='The pack does not pass the check of the game (%s).' % ', '.join(k for k, v in ok[1].items() if not v))
            elif not got['bad'] and seen['models'] != len(infos):
                got['stop'] = 'The pack holds %d characters and should hold %d.' % (seen['models'], len(infos))
            got['mod'] = mod
    except Exception as e:  # noqa: BLE001 - the sentence goes to the player
        t = str(e) or type(e).__name__
        who = None if _full(e) else to_blame(t, infos)
        if who and len(infos) > 0:
            got['bad'][who['model']] = '%s was refused by the pack builder: %s' % (M.nice(who['name']), ' '.join(t.split())[-220:])
        else:
            got['stop'] = 'The pack could not be built: %s' % ' '.join(t.split())[-300:].rstrip(': ')
            got['alone'] = not _full(e) and bool(re.match(r'p(?!00)\d\d_\w+ failed', t))                     # the linker did not like something in it, and does not say whom
            if t.startswith('p00_'):                                               # its first step has no character in it
                got['stop'] = 'The program that builds the packs does not work on this PC now: %s' % ' '.join(t.split())[-300:].rstrip(': ')
    got['end'] = True
    K.write_atomic(j['result'], json.dumps(got, ensure_ascii=False).encode('utf-8'))


def to_blame(text, infos):
    """the character a fault of the linker is about, or None: the number of the model step, else the longest name in the text"""
    m = re.search(r'p02_model_(\d+)', text)
    if m and 0 < int(m.group(1)) <= len(infos):
        return infos[int(m.group(1)) - 1]
    got = [i for i in infos if re.search(re.escape(i['model']) + r'(?![a-z0-9])', text)]
    return max(got, key=lambda i: len(i['model'])) if got else None


# ------------------------------------------------------------------------------------------------ one click
def add(game, items=None, log=print, step=None, stop=None, waiting=None):
    """makes them and puts them into the store. items = rows of waiting(); None = everybody who can come in by himself (not the 'old' ones).
    step('new', 'run' | 'ok' | 'bad', note) and waiting(name) as in bw_one_button.run(); stop: an Event.
    -> {'made': [{'name', 'idx', 'pack', 'model', 'picture', 'look': '' or what a man should check}], 'refused': {name: sentence}, 'known': {name: sentence}, 'hold': {name: sentence}, 'notes': [sentence]}.
    hold: made, but a man should look at the picture first: fine(key), or his row given here as an item, takes him in. A Stop says what is wrong; what was made
    before it stays, and the next click goes on"""
    step, stop = step or (lambda *_a: None), stop or threading.Event()
    game.ready()
    for d in (room(), M.store()):
        if (os.path.abspath(d) + os.sep).lower().startswith(os.path.join(os.path.abspath(game.root), 'cod25', '').lower()):
            raise Stop('The folder of the new characters may not be in the game folder (%s).' % d)
    with M.only(game, 'new.lock', BUSY):
        try:
            r = _add(game, items, log, step, stop, waiting)
        except BaseException as e:
            step('new', 'bad', 'stopped here')
            if isinstance(e, OSError) and _full(e):
                _sweep()
                raise Stop('A drive was full in the middle (%s). What is finished stays. Make room, then press the button again.' % _and(sorted(
                    {'%s has %.1f GB free' % (_drive(p), _free(p)) for p in (room(), M.store())}))) from None
            raise
        step('new', 'ok', '%d new' % len(r['made']) if r['made'] else '')
        return r


def _sweep():
    """half packs and unpacked zips of a click that was cut off. The finished ones never lie here"""
    for d in (os.path.join(M.store(), '_new'), os.path.join(room(), '_model_in'), os.path.join(room(), 'work', 'packs'), os.path.join(room(), 'work', 'input'), os.path.join(room(), 'work', 'tmp')):
        shutil.rmtree(d, ignore_errors=True)


def _add(game, items, log, step, stop, hold):
    M.new_packs()                                                                  # without packs 01 to 12 there is nothing to go behind
    led, out = read(), {'made': [], 'refused': {}, 'known': {}, 'hold': {}, 'notes': []}
    settle(game, led, log, deep=True)
    _sweep()                                                                       # after settle: a pack that only had to change its name lies there too
    used = []
    for i in items or []:                                                          # chosen by hand: he was looked at
        for e in led['heroes']:
            if i['kind'] == 'made' and os.path.normcase(home(e)) == os.path.normcase(i['source']):
                e['hold'] = ''
    items = [i for i in waiting(game, False) if not i['why_not']] if items is None else list(items)
    jobs = [i for i in items if i['kind'] in ('file', 'hero')]
    if jobs or any(not e['pack'] and whole(e) for e in led['heroes']):
        may_build(max([e['pixels'] for e in led['heroes']], default=0))            # a full drive is said before the work, not after it
    for n, i in enumerate(jobs, 1):
        step('new', 'run', '%s (%d of %d)' % (i['name'], n, len(jobs)))
        _take(game, led, i, log, stop, hold, out, used)
    out['refused'].update({M.nice(e['name']): GONE for e in led['heroes'] if not e['pack'] and not whole(e)})
    doubt = {}                                                                     # {key: what the linker said}: him alone, and it named nobody
    while True:
        got = _group(game, led, doubt)
        if not got:
            break
        _build(game, led, *got, log, step, stop, hold, out, doubt)
    why = _judge(led, doubt, out)
    out['hold'] = {M.nice(e['name']): e['hold'] for e in led['heroes'] if not e['pack'] and e.get('hold') and whole(e)}
    _tidy(led, log, used)
    if why:
        raise Stop(why)
    return out


def _judge(led, doubt, out):
    """the linker said no to one character alone and named nobody. Is it his file, or does the linker not work at all? Only when it built a pack in this very click it
    is his file. Else he keeps his place and is tried again, at most TRIES clicks. -> '' or the sentence for a Stop"""
    left = []
    if not doubt:
        return ''
    for e in [e for e in led['heroes'] if e['key'] in doubt]:
        why = doubt[e['key']].rstrip('.') + '.'
        e['tries'] = e.get('tries', 0) + 1
        if out['made']:
            _refuse(led, e, why + ' Without him the pack is fine. Add his file again to try once more.', out)
        elif e['tries'] >= TRIES:
            _refuse(led, e, '%s That was tried %d times. Add his file again to try once more.' % (why, TRIES), out)
        else:
            left.append((M.nice(e['name']), why))
    write(led)
    return '%s Nothing was changed, and %s stay%s made. Press the button again to go on.' % (left[0][1], _and([n for n, _w in left]), '' if left[1:] else 's') if left else ''


def _take(game, led, item, log, stop, hold, out, used):
    """one thing to made characters in our list"""
    raw, h = _raw(), None
    fid = _file_id(item['source']) if item['kind'] == 'file' else ''
    if item['kind'] == 'hero':
        h = next(x for x in own().heroes() if x['idx'] == item['idx'])
        fid = _hero_id(h['idx'], h['bo3_id'])
    elif not os.path.exists(item['source']):
        out['refused'][item['name']] = 'The file is not there any more.'
        return
    path = item['source'] if not h or os.path.isdir(item['source']) else ''
    have, busy = packed(), {e['idx'] for e in led['heroes']} | {e.get('hero_idx') for e in led['heroes']}
    named = [str(r['row'].get('name')).upper() for r in raw]
    seats = {x['name'].upper(): {'idx': x['idx'], 'era': x['era']} for x in own().heroes() if x['idx'] not in have and x['idx'] not in busy and named.count(x['name'].upper()) == 1} if not h else {}
    all_ = {m[len('bw_ch_'):] for p in M.new_packs() for _i, m, _n in M.rows_of(os.path.join(M.store(), p))}
    while True:
        _button().wait_closed(game, log, stop, hold)
        _halted(stop)
        j = {'path': path, 'name': item['name'], 'h': h, 'id': fid, 'seats': seats, 'room': room(), 'data': own().DATA, 'idx': max(len(raw), 1 + max([e['idx'] or 0 for e in led['heroes']], default=0)),
             'known': {e['key']: M.nice(e['name']) for e in led['heroes'] if e['pack'] or whole(e)}, 'again': {e['key']: e['slug'] for e in led['heroes'] if not e['pack'] and not whole(e)}, 'names': [str(r['row'].get('name')) for r in raw] + [e['name'] for e in led['heroes']],
             'slugs': sorted(all_ | {e['slug'] for e in led['heroes'] if e['pack'] or whole(e)})}
        try:
            try:
                r = child('take', j, game, log, stop)
            finally:
                _keep(led, item, h, M._json(os.path.join(room(), 'work', 'take_result.json')))
        except M.Opened as e:                                                      # what was made before BO7 opened is in the list already
            log(str(e))
            continue
        break
    if r.get('again'):
        raise Stop('%s Press the button again to go on.' % (r['again'].rstrip('.') + '.'))
    whys = {M.nice(c['name']): c['why'] for c in r['chars'] if c.get('why')}
    if r.get('why'):
        whys[item['name']] = r['why']
    n = led['tries'].get(fid, 0) + 1 if r.get('later') or any(c.get('later') for c in r['chars']) else 0             # the PC had no time for it: that is no fault of the file
    again = {M.nice(c['name']) for c in r['chars'] if c.get('later')} | ({item['name']} if r.get('later') else set())
    for k in again:
        whys[k] += ' The next click tries it again.' if n < TRIES else ' That was tried %d times. Add the file again to try once more.' % TRIES
    out['refused'].update(whys)
    out['notes'] += r.get('notes') or []
    for c in r['chars']:
        if c.get('note') and c.get('face'):
            out['notes'].append(c['note'])
        if c.get('hero_idx') is not None and c.get('face'):
            out['notes'].append('%s stood on the page already, without a body: this model is his now.' % M.nice(c['name']))
    same = [c for c in r['chars'] if c.get('same') and not _himself(led, c['key'], item, h, fid in led['tries'])]
    out['known'].update({M.nice(c['name']): '%s: this one is there already: %s.' % (M.nice(c['name']), c['same']) for c in same})
    for d in (led['refused'], led['tries']):
        for k in [k for k in d if k.split('|')[0] == fid.split('|')[0]]:
            del d[k]
    if 0 < n < TRIES:
        led['tries'][fid] = n
    elif whys or h and same:
        led['refused'][fid] = ' '.join(whys.values()) or 'This one is there already: %s.' % same[0]['same']
    write(led)
    if item['kind'] == 'file' and not whys:
        used.append(path)


def _himself(led, key, item, h, tried):
    """what is there already came out of this very file: in the same click, in one that was cut off, or before the PC had no time for the rest of the folder"""
    e = _entry_of(led, key)
    return bool(e and (not e['pack'] or tried) and (e.get('hero_idx') == h['idx'] if h else e.get('item') == os.path.basename(item['source'])))


def _keep(led, item, h, r):
    """the made characters of a result into our list"""
    old = {e['key']: e for e in led['heroes']}
    new = [c for c in r.get('chars') or [] if c.get('face') and whole(c) and not (c['key'] in old and (old[c['key']]['pack'] or whole(old[c['key']])))]
    for c in new:
        if c['key'] in old:                                                        # made again: he keeps his number and his place on the page
            old[c['key']].update({k: c[k] for k in ('verts', 'pixels', 'height_inches', 'picture', 'face', 'look')}, item=os.path.basename(item['source']) if item['kind'] == 'file' else '')
            continue
        led['heroes'].append(dict({k: c[k] for k in ('key', 'name', 'slug', 'model', 'verts', 'pixels', 'height_inches', 'source', 'picture', 'face', 'look')}, era=(h or c).get('era', ''), idx=None,
                                  hero_idx=h['idx'] if h else c.get('hero_idx'), hold='%s %s' % (' '.join(c['look']), LOOKS) if c['look'] else '', pack=None, img='', hero=None, item=os.path.basename(item['source']) if item['kind'] == 'file' else '', when=time.strftime('%Y-%m-%d %H:%M')))
    if new:
        write(led)


def _group(game, led, doubt=()):
    """(pack, who is in it already, who comes in) for the next build, or None"""
    fresh = [e for e in led['heroes'] if not e['pack'] and not e.get('hold') and e['key'] not in doubt and whole(e)]
    if not fresh:
        return None
    most, last = own().PIXELS, max(led['packs'], default=None)
    old = [e for e in led['heroes'] if last and e['pack'] == last]
    fits = lambda v: sum(e['verts'] for e in v) <= MOST and sum(e['pixels'] for e in v) <= most
    if led['lost']:                                                                # its old build may still be in the game, with the same characters: it takes this place again
        last, old = led['lost'][0], []
        fresh.sort(key=lambda e: e.get('was') != last)
    elif not old or last in led['shut'] or not all(whole(e) for e in old) or not fits(old + fresh[:1]):
        old = []
        used = [int(p[-2:]) for p in list(M.new_packs()) + list(led['packs']) + [d for d in game.folders() if M.PACK.match(d)]]
        n = max(used + [FIRST_PACK - 1]) + 1
        if n > 99:
            raise Stop('There is no number left for another character pack (99 is the last).')
        last = 'bw_own_chars_%02d' % n
    new = []
    for e in fresh:
        if fits(old + new + [e]) and not (new and (e.get('alone') or new[0].get('alone'))):
            new.append(e)
    return last, old, new


def _clear(work, pack):
    """after a fault or a stop: the gigabytes of the linker go, its report stays"""
    d = os.path.join(work, 'packs', '_work_' + pack)
    log_ = os.path.join(d, 'build', 'linker.log')
    if os.path.isfile(log_):
        with contextlib.suppress(OSError):
            shutil.copyfile(log_, os.path.join(work, 'linker_failed.log'))
    shutil.rmtree(d, ignore_errors=True)


def _build(game, led, pack, old, new, log, step, stop, hold, out, doubt):
    """one pack: built, checked, numbers given, into the store. Who breaks it stays out, the others go in without him"""
    B, work = _button(), os.path.join(room(), 'work')
    pix = sum(e['pixels'] for e in old + new)
    note = '%s into pack %s (%d characters)' % (_and([M.nice(e['name']) for e in new][:3]) + (' and %d more' % (len(new) - 3) if len(new) > 3 else ''), pack[-2:], len(old + new))
    step('new', 'run', note)
    log('Building ' + note)
    while True:
        _until_free(game, pix, log, stop, hold)
        try:
            with B.alone_on_pc(game, log, stop, hold):
                if may_build(pix):                                                 # hours may lie between the question and the turn
                    continue
                r = child('pack', {'pack': pack, 'heroes': [{k: e[k] for k in ('slug', 'model', 'name', 'idx')} for e in old + new], 'room': room(), 'work': work, 'out': os.path.join(work, 'packs')},
                          game, log, stop)
            break
        except M.Opened as e:
            log(str(e))
        finally:
            _clear(work, pack)
    if r.get('alone'):                                                             # who it is shows when they come in one by one
        if len(new) == 1:
            doubt[new[0]['key']] = r['stop']
            return None
        log('%s They are tried one by one.' % (r['stop'].rstrip('.') + '.'))
        for e in new:
            e['alone'] = True
        return write(led)
    if r.get('stop'):
        raise Stop('%s Nothing was changed, the made characters stay. Press the button again to go on.' % (r['stop'].rstrip('.') + '.'))
    if r['bad']:
        names = {e['model']: e for e in new}
        for m in set(r['bad']) & set(names):
            _refuse(led, names[m], r['bad'][m], out)
        if set(r['bad']) - set(names):                                             # somebody of before cannot be packed any more: the pack stays as it is, the new ones go into the next one
            log('Pack %s stays as it is: %s The next pack is started.' % (pack[-2:], ' '.join(w for m, w in r['bad'].items() if m not in names)))
            led['shut'] = sorted(set(led['shut']) | {pack})
            write(led)
        return None
    if not _commit(game, led, pack, old, new, r['mod'], log):
        return None                                                                # somebody of the old ones got another number meanwhile: grouped again
    shutil.rmtree(os.path.join(work, 'packs'), ignore_errors=True)
    shutil.rmtree(os.path.join(work, 'input'), ignore_errors=True)
    got = {e['key']: e for e in led['heroes']}
    out['made'] += [{'name': M.nice(got[e['key']]['name']), 'idx': got[e['key']]['idx'], 'pack': pack, 'model': e['model'], 'picture': e['picture'], 'look': ' '.join(e.get('look') or [])} for e in new]


def _refuse(led, e, why, out):
    out['refused'][M.nice(e['name'])] = why
    if e['item']:
        if os.path.exists(os.path.join(inbox(), e['item'])):
            led['refused'][_file_id(os.path.join(inbox(), e['item']))] = why
    elif e['hero_idx']:
        led['refused'][_hero_id(e['hero_idx'], _raw()[e['hero_idx']].get('bo3_id'))] = why
    led['heroes'].remove(e)
    write(led)


def _portrait(m, h, e):
    """his face gets a name nobody has, and waits in our folder until the button takes it into the game"""
    m.portrait_pending = {h['idx']: e['face']}
    for _i, to, src in m._portrait_jobs():
        e['img'] = h['row']['img']
        _core().make_portrait(src, os.path.join(room(), 'faces', os.path.basename(to)))
    m.portrait_pending = {}


def _commit(game, led, pack, old, new, mod, log):
    """numbers, rows, faces, then the pack into the store. Nothing counts before swap() wrote the whole plan down"""
    m = settle(game, led, log, full=True)                                          # the Character Maker may have been used while the pack was built
    now = {e['key']: e for e in led['heroes']}
    if any(now[e['key']]['pack'] != pack for e in old):
        return False
    here = [copy.deepcopy(now[e['key']]) for e in old + new]
    for e in here[len(old):]:
        if e['idx'] is None and e['hero_idx'] is not None:
            h = m.hero(e['hero_idx'])
            if not h or str(h['row'].get('name')).upper() != e['name'].upper():
                raise Stop('%s has changed in the Character Maker meanwhile. Press the button again.' % M.nice(e['name']))
            if not h['row'].get('img'):
                _portrait(m, h, e)
        elif e['idx'] is None:
            try:
                h = m.new_hero(e['name'])
            except ImportError as x:
                raise Stop('A part of Python is missing for the hero lists (%s).' % x.name)
            h['row']['source'] = 'your own file ' + e['source']
            _portrait(m, h, e)
            h.pop('new', None)
        else:                                                                      # he had a number before his pack was lost
            h = m.hero(e['idx'])
        if h['idx'] > LAST:
            raise Stop('There is no number left for another hero (%d is the last).' % LAST)
        h['own_model'] = e['model']
        e.update(idx=h['idx'], name=str(h['row']['name']).upper(), era=own().ERAS[h['row'].get('era') or 0], pack=pack)
        for k in ('tries', 'was', 'alone', 'hold'):
            e.pop(k, None)
    for e in here:
        h = m.hero(e['idx'])
        e.update(name=str(h['row']['name']).upper(), hero=copy.deepcopy(h))
    bad = _lua_checks(m)
    if bad:
        raise Stop('The new rows for the OPERATORS page do not load: %s' % bad)
    fresh = os.path.join(M.store(), '_new')
    fresh = os.path.join(fresh, '%s_%s' % (pack, K.new_id(fresh)))
    for n in ('mod.ff', 'bw_models.json', 'custom_ff_maker.json'):
        K._copy(os.path.join(mod, n), os.path.join(fresh, n))
    dress(fresh, pack, sorted(here, key=lambda e: e['idx']))
    swap(led, pack, fresh, here, log)
    if pack not in led['packs']:
        raise Stop('Pack %s did not arrive whole in %s. Press the button again to go on.' % (pack[-2:], M.store()))
    settle(game, led, log)
    return True


def _tidy(led, log, used):
    """what is in leaves the inbox (into the folder "added"). Folders of a cut-off build and unpacked zips go"""
    done = os.path.join(room(), 'added')
    for p in used:
        n = os.path.basename(p)
        if not os.path.exists(p) or _file_id(p) in led['refused'] or any(e.get('item') == n and not e['pack'] and not e.get('hold') for e in led['heroes']):
            continue
        os.makedirs(done, exist_ok=True)
        try:
            os.replace(p, os.path.join(done, '%s_%s' % (K.new_id(done), n)))
        except OSError as e:
            log('%s stays in the inbox: %s' % (n, e))
    _sweep()


_FAILED = ['']


def failed():
    """did the last click() of this program end before its time? '' or why: then its light stays red and it is not among the finished parts"""
    return _FAILED[0]


def click(game, log=print, step=None, stop=None, waiting=None):
    """the part of the one button: what stops the new characters never stops the operator and the zombies. -> [sentences]"""
    _FAILED[0] = ''
    try:
        r = add(game, None, log, step, stop, waiting)
    except _button().Cancelled:
        raise
    except Exception as e:  # noqa: BLE001 - said to the player, and the other parts go on
        why = str(e) if isinstance(e, Stop) else 'something went wrong (%s: %s)' % (type(e).__name__, e)
        log(why)
        _FAILED[0] = why
        return ['The new characters are not in yet: %s' % why]
    return ['%s did not come in: %s' % x for x in r['refused'].items()] + ['%s is made and not in yet: %s' % x for x in r['hold'].items()] + list(r['known'].values()) + r['notes']


def main(argv):
    if argv[:1] in (['_take'], ['_pack']) and len(argv) == 2:
        return _worker(argv[0][1:], argv[1])
    if argv not in ([], ['add']):
        print(__doc__)
        return 2
    game = K.Game(running=M.open_now)
    try:
        w = waiting(game, not argv)
        print('Inbox: %s' % inbox())
        for i in w:
            print('  %-40s %-6s %s' % (i['name'], i['idx'] or '', i['why_not'] or 'can come in%s' % (' (not by himself)' if i['old'] else '')))
        if argv and sys.stdin.isatty() and input('Make these and put them into the store? Type yes: ').strip().lower() == 'yes':
            print(json.dumps(add(game), indent=1))
        return 0
    except Stop as e:
        print('STOP: %s' % e)
        return 2


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
