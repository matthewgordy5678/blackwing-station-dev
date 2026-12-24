"""Who wears the new characters: you, the zombies, both, or nobody yet. The part without a window.

    people(game)       everybody the page New characters shows: who waits, who cannot come in and why, who is made
    ask(game, rows)    who waits and has no wish yet gets the usual one: the zombies, and one of them is you
    choose(place, ...) another wish
    wishes(game)       the open wishes, each with the hero that was made of it (changes nothing)
    settle(game)       the same, written down
    done(rows, ...)    a wish is fulfilled        back(rows)  an undo makes it open again

The wishes lie in <room>/who_wears.json beside the inbox, so a closed window or a cut-off click loses none. A wish belongs to a place first
(file:<name in the inbox>, hero:<number of the Character Maker>); when the character is made it goes over to him (made:<his key>, which stays the
same when his number changes). It is gone when it is fulfilled, or when the character was refused. bw_one_button.py fulfils them."""
import json
import os

import bw_new_characters as N

M, K, Stop = N.M, N.K, N.Stop
FORMAT = 'blackwing_who_wears/1'


def _file():
    return os.path.join(N.room(), 'who_wears.json')


def _read():
    """a row that misses something (written by hand, or by another version) wishes nothing there"""
    j = M._json(_file())
    rows = j.get('rows') if j.get('format') == FORMAT else None
    rows = [r for r in rows if isinstance(r, dict) and ':' in str(r.get('place'))] if isinstance(rows, list) else []
    return [dict(r, place=str(r['place']), name=str(r.get('name') or str(r['place']).split(':', 1)[1]), you=bool(r.get('you')), zombies=bool(r.get('zombies')), when=str(r.get('when') or ''),
                 **{k: [str(x) for x in r[k]] if isinstance(r[k], list) else [] for k in ('before', 'keys') if k in r}) for r in rows]


def _write(rows):
    os.makedirs(N.room(), exist_ok=True)
    K.write_atomic(_file(), json.dumps({'format': FORMAT, 'rows': rows}, indent=1, ensure_ascii=False).encode('utf-8'))


def _made(led, source):
    return next((e for e in led['heroes'] if os.path.normcase(N.home(e)) == os.path.normcase(str(source))), None)


def place(i, led):
    """where the wish of a row of N.waiting() lies, '' when there is nothing to wish for"""
    if i['kind'] == 'file':
        return 'file:' + os.path.basename(i['source'])
    if i['kind'] == 'hero':
        return 'hero:%d' % i['idx']
    e = _made(led, i['source']) if i['kind'] == 'made' else None
    return 'made:' + e['key'] if e else ''


def words(r):
    return 'you + the zombies' if r['you'] and r['zombies'] else 'only you' if r['you'] else 'only the zombies' if r['zombies'] else 'nobody yet'


# ------------------------------------------------------------------------------------------------ asking
def _row(at, name, led, you, zombies):
    before = [e['key'] for e in led['heroes'] if at == 'file:%s' % e.get('item')]       # an older file had the same name: its hero is not meant
    return {'place': at, 'name': name, 'you': you, 'zombies': zombies, 'before': before, 'when': K.new_id(N.room())}


def ask(game, rows):
    """rows of N.waiting() -> was a new wish written? The first one is you when nobody else is"""
    led, have = N.read(), wishes(game)
    known, you, n = {r['place'] for r in have}, any(r['you'] for r in have), len(have)
    for i in rows:
        at = place(i, led)
        if at and at not in known and not i['why_not'] and (i['idx'] is None or i['kind'] == 'hero'):       # made once already and only his pack was lost: nothing to ask
            have.append(_row(at, i['name'], led, not you, True))
            you = True
    if have != _read():                                                            # also what a cut-off click did not write down any more
        _write(have)
    return len(have) > n


def choose(at, name, you=None, zombies=None):
    """changes a wish. Only one can be you"""
    have = _read()
    r = next((r for r in have if r['place'] == at), None)
    if not r:
        r = _row(at, name, N.read(), False, False)
        have.append(r)
    if you:
        for x in have:
            x['you'] = False
    r['you'], r['zombies'] = r['you'] if you is None else bool(you), r['zombies'] if zombies is None else bool(zombies)
    r['when'] = K.new_id(N.room())
    _write(have)


def take_out(at):
    """a file the player does not want any more leaves the inbox. It is kept in the folder taken_out"""
    n = at.split(':', 1)[1]
    p, to = os.path.join(N.inbox(), n), os.path.join(N.room(), 'taken_out')
    if not at.startswith('file:') or n != os.path.basename(n) or not os.path.exists(p):
        raise Stop('That file is not in the inbox any more.')
    os.makedirs(to, exist_ok=True)
    N._rename(p, os.path.join(to, '%s_%s' % (K.new_id(to), n)))
    _write([r for r in _read() if r['place'] != at])


# ------------------------------------------------------------------------------------------------ from the file to the hero
def _models(p):
    """the contents of the model files in it"""
    fs = [p] if os.path.isfile(p) else [os.path.join(d, n) for d, _s, names in os.walk(p) for n in sorted(names)]
    if any(f.lower().endswith('.zip') for f in fs):                                # opened the way the converter does it: below the folder that is emptied before the characters are made
        import bw_model_in as I
        O = N.own()
        was, O.OUT = O.OUT, N.room()
        try:
            fs = list(I.find(p))
        finally:
            O.OUT = was
    return [N.key_of(f) for f in fs if f.lower().endswith(N.MODELS)][:60]


def mark():
    """before the files leave the inbox: what is in them. So a character that was there already is found too"""
    rows, new, made = _read(), False, None
    for r in rows:
        p = os.path.join(N.inbox(), r['place'][5:])
        if r['place'].startswith('file:') and 'keys' not in r and os.path.exists(p):
            try:
                made = bool(N.read()['heroes']) if made is None else made
                r['keys'], new = _models(p) if made else [], True                  # nobody was ever made: nobody can be there already
            except (OSError, ValueError, ImportError, Stop):                       # a zip that cannot be opened: the converter says so
                pass
    if new:
        _write(rows)


def _heroes(r, led, box, raw):
    """(does it wait as it is?, the heroes that were made of it)"""
    kind, what = r['place'].split(':', 1)
    if kind == 'made':
        return False, [e for e in led['heroes'] if e['key'] == what]
    if kind == 'hero':
        got = [e for e in led['heroes'] if str(e.get('hero_idx')) == what]
        i = int(what) if what.isdigit() else len(raw)
        return not got and i < len(raw) and N._hero_id(i, raw[i].get('bo3_id')) not in led['refused'], got
    if what in box and not box[what] and N._file_id(os.path.join(N.inbox(), what)) not in led['refused']:
        return True, []
    return False, [e for e in led['heroes'] if e['key'] in (r.get('keys') or []) or e.get('item') == what and e['key'] not in (r.get('before') or [])]


def wishes(game):
    """[{'place', 'name', 'you', 'zombies', 'when', ... and when he is made and in a pack: 'idx', 'model', 'pack'}]"""
    rows, out = _read(), []
    if not rows:
        return out
    led, raw = N.read(), N._raw()
    box, jobs = {os.path.basename(p): why for p, why in N.in_the_box()}, None
    for r in rows:
        r = {k: v for k, v in r.items() if k not in ('idx', 'model', 'pack')}
        waits, es = _heroes(r, led, box, raw)
        if waits:
            out.append(r)
        for n, e in enumerate(es):
            x = {'place': 'made:' + e['key'], 'name': M.nice(e['name']), 'you': r['you'] and not n, 'zombies': r['zombies'], 'when': r['when']}
            if e['pack'] and e['idx'] is not None:
                x.update(idx=e['idx'], model=e['model'], pack=e['pack'])
                if x['you']:                                                       # cut off right after he became the operator: it is done, even when another one was picked in the game since
                    jobs = M.receipts(game) if jobs is None else jobs
                    x['you'] = not any(j['state'] == 'in' and j['id'][:15] >= x['when'][:15] and str((j.get('pick') or ['', ''])[1]).startswith('bwhero=%d.' % x['idx']) for j in jobs)
                if not x['you'] and not x['zombies']:
                    continue
            old = next((o for o in out if o['place'] == x['place']), None)
            if old:
                old.update(you=old['you'] or x['you'], zombies=old['zombies'] or x['zombies'])
            else:
                out.append(x)
    return out


def settle(game):
    try:
        rows = wishes(game)
    except Stop:                                                                   # the list of the new characters cannot be read: that is said elsewhere
        return
    if rows != _read():
        _write(rows)


def done(rows, you=False, zombies=False):
    """these wishes are fulfilled"""
    at, have = {r['place'] for r in rows}, _read()
    for r in have:
        if r['place'] in at:
            r['you'], r['zombies'] = r['you'] and not you, r['zombies'] and not zombies
    _write([r for r in have if r['you'] or r['zombies'] or 'idx' not in r])        # nobody yet: stays known until he is made


def back(rows):
    """an undo: open again. A newer choice of "you" stays"""
    have = _read()
    for r in rows:
        r = dict(r, when=K.new_id(N.room()), you=r['you'] and not any(x['you'] for x in have))
        old = next((x for x in have if x['place'] == r['place']), None)
        if old:
            old.update(you=old['you'] or r['you'], zombies=old['zombies'] or r['zombies'], when=r['when'])
        elif r['you'] or r['zombies']:
            have.append(r)
    if rows:
        _write(have)


# ------------------------------------------------------------------------------------------------ for the window
def people(game):
    """[{'place', 'name', 'source', 'why_not', 'you', 'zombies', 'face', 'picture', 'pack', 'idx', 'state': 'waits' | 'look' | 'out' | 'made'}]. made with a wish = not worn yet,
    look = made, and waits until somebody looked at his picture"""
    led, out = N.read(), []
    mine = {r['place']: r for r in wishes(game)}
    pic = lambda e, k: e[k] if e and e.get(k) and os.path.isfile(e[k]) else None

    def one(at, name, source, why, e, state):
        r = mine.get(at) or {'you': False, 'zombies': False}
        out.append({'place': at, 'name': name, 'source': source, 'why_not': why, 'you': r['you'], 'zombies': r['zombies'], 'asked': at in mine, 'face': pic(e, 'face'), 'picture': pic(e, 'picture'),
                    'pack': e and e['pack'], 'idx': e and e['idx'], 'state': state})
    for i in N.waiting(game, False):
        at = place(i, led)
        e = _made(led, i['source']) if i['kind'] == 'made' else next((e for e in led['heroes'] if at == 'file:%s' % e.get('item') and not e['pack']), None)
        src = {'file': os.path.basename(i['source']), 'hero': 'Character Maker', 'made': (e or {}).get('source') or ''}.get(i['kind'], '')
        one(at, i['name'], src, i['why_not'], e, 'look' if i['why_not'] and N.holds(at) else 'out' if i['why_not'] else 'waits')
    for e in reversed(led['heroes']):
        if e['pack']:
            one('made:' + e['key'], M.nice(e['name']), e['source'], '', e, 'made')
    return out


def line(game, rows):
    """rows of N.waiting() -> 'Darth Talon for you and the zombies, Rex for the zombies'"""
    led, mine, out = N.read(), {r['place']: r for r in wishes(game)}, []
    for i in rows:
        r = mine.get(place(i, led)) or {'you': False, 'zombies': False}
        out.append(i['name'] + {'you + the zombies': ' for you and the zombies', 'only you': ' for you', 'only the zombies': ' for the zombies', 'nobody yet': ' (nobody wears it yet)'}[words(r)])
    return N._and(out[:3] + (['%d more' % (len(out) - 3)] if len(out) > 3 else []))
