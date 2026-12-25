"""The heroes' own voices: a small script (mods/bw_hero_voices) and their recordings (Assets/Audio/bw_vo_*). The part without a window.

    py -3.12 bw_hero_voices.py                  who has a voice, and is all of it in the game (changes nothing)

They go in as part of "All operators ready" (bw_my_operator.py): same change, same copies of the old files, same undo.
They come from a folder on this PC (Settings, Paths: Hero voices) that make_voice_store.py fills. No folder, or a script that has not passed its
compile check = nothing goes in. A file with the same name that is there already and was not put there by this tool is never replaced.
The recordings are the owner's: they stay on this PC."""
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
import bw_my_operator as M  # noqa: E402

K, Stop = M.K, M.Stop
FORMAT, LIST, TABLE = 'blackwing_hero_voices/1', 'voice_store.json', 'voices.json'
MOD, AUDIO = 'bw_hero_voices', 'Assets/Audio/'
SCRIPT = 'mods/%s/scripts/zm_bw_hero_voices.gsc' % MOD
MAY = re.compile(r'(mods/bw_hero_voices/(mod\.json|scripts/zm_bw_hero_voices\.gsc)|blackwing_hero_voices/table\.json|Assets/Audio/bw_vo_[a-z0-9_]+/hash_[0-9a-f]{16}\.ogg)\Z')
LINES = 'blackwing_hero_voices/table.json'                                          # who says what: the script reads it, so it takes no script memory
SPARE = 1 << 16                                                                    # bytes of script memory that stay free: the other scripts of the same click may grow a little
MOMENTS = {'hello': 'at the start', 'round': 'when a round begins', 'kill': 'after kills', 'down': 'when down', 'up': 'back on the feet', 'buy': 'at the mystery box', 'power': 'with a power-up'}
LONGEST = 283200                                                                   # samples at 48,000 a second. 5.9 s loads; a line of 9.6 s broke the loader's memory at every start (live 2026-12-24, 4 of 4)
_SUM = {}


def store():
    """the folder with the voices"""
    import bw_paths
    return bw_paths.get('hero_voices') or 'F:/Blackwing_Projects/HeroVoices'


def _sum(p):
    """sha256, None = not there, '?' = there and cannot be read now. A file with the same size and time is not read twice"""
    try:
        s = os.stat(p)
        k = os.path.normcase(os.path.abspath(p)), s.st_size, s.st_mtime_ns
        if k not in _SUM:
            _SUM[k] = M.sha(p)
        return _SUM[k] or '?'
    except (FileNotFoundError, NotADirectoryError):
        return None
    except OSError:
        return '?'


def samples(p):
    """how long an Opus recording is, in samples at 48,000 a second; 0 = not an Ogg file"""
    with open(p, 'rb') as f:
        b = f.read()
    at, last = 0, 0
    while b[at:at + 4] == b'OggS' and len(b) >= at + 27:
        last = max(last, int.from_bytes(b[at + 6:at + 14], 'little', signed=True))
        n = b[at + 26]
        at += 27 + n + sum(b[at + 27:at + 27 + n])
    return last


def manifest(folder):
    """the list of the store, None without a store. Stop = it is there and cannot be used"""
    f = os.path.join(folder, LIST)
    if not os.path.isfile(f):
        return None
    m = M._json(f)
    files = m.get('files')
    if m.get('format') != FORMAT or not isinstance(files, dict) or not all(MAY.match(str(r)) and re.match(r'[0-9a-f]{64}\Z', str(h)) for r, h in files.items()) or SCRIPT not in files:
        raise Stop('The list of the voices is damaged (%s).' % f)
    return m


def _ours(game):
    """{file: sha} as this tool left them"""
    out = {}
    for r in reversed(M.receipts(game)):
        if r['state'] == 'in':
            out.update({n: f['after'] for n, f in r['files'].items() if n == LINES or n.startswith((AUDIO, 'mods/%s/' % MOD))})
    return out


def room(game, folder, size=None):
    """'' or why the script does not fit. All scripts of a match share 4,194,304 bytes; what does not fit is left out by the game without a word (gsc_pool_check.py)"""
    try:
        import gsc_pool_check as G
        rows = G.load_order(game.kronos, [os.path.join(folder, 'mods', MOD)])
        sizes = [(size, 'known') if size and r[0] == MOD else G.compiled_size(r[2]) for r in rows]
        res, used = G.simulate(rows, sizes)
    except Exception as e:  # noqa: BLE001 - not measured = not put in
        return 'The voices stay out: it could not be measured whether their script still fits (%s).' % e
    mine = sum(b for (b, _h), r in zip(sizes, rows) if r[0] == MOD)
    if len(rows) > G.SLOT_CAP:
        return 'The voices stay out: the game takes %d scripts and the mods that are on have %d already.' % (G.SLOT_CAP, len(rows) - 1)
    if used + SPARE > G.POOL or any(r['result'] != 'placed' for r in res):
        return 'The voices stay out: their script needs about %s bytes, and the game has %s left for it (%s of its %s stay free).' % tuple(
            format(n, ',') for n in (mine, max(0, G.POOL - SPARE - sum(b for b, _h in sizes) + mine), SPARE, G.POOL))
    return ''


def state(game, folder=None):
    """{'folder', 'files': [(place in kronos, source, sha)] that go in with the next click, 'seen': {place: what stands there now}, 'in': our script is in the game, the newest
    or an older one, 'on': and switched on, 'say': how it stands, for the page Voices, 'note': what the big button has to say too, or '', 'kept': [files of somebody else]}. Reads only"""
    folder = folder or store()
    out = {'folder': folder, 'files': [], 'seen': {}, 'in': False, 'on': False, 'say': '', 'note': '', 'kept': []}
    _state(game, folder, out)
    newest = out.pop('newest', False)
    if out['in'] and not out['files'] and not newest:
        out['say'] += ' The voice script from before is still in the game%s.' % ('' if out['on'] else ', switched off')
    return out


def standing(game):
    """state() for the page: the voices only go in together with the operators, so when those cannot, neither can they"""
    out = state(game)
    if out['files']:
        try:
            M.new_packs()
            M.scripts(game)
        except Stop as e:
            out.update(files=[], say='The voices go in together with the operators, and those cannot go in now: %s' % e)
    return out


def _state(game, folder, out):
    now = lambda rel: _sum(os.path.join(game.kronos, rel))
    try:
        there = now(SCRIPT)
        ours = _ours(game) if there else {}
        out['on'], out['in'] = bool(there) and game.on(MOD), bool(there) and there == ours.get(SCRIPT)
        m = manifest(folder)
        if m is None:
            out['say'] = 'The voices are not on this PC (expected in %s).' % folder
            return out
        out['newest'] = there == m['files'][SCRIPT]
        out['in'] = out['in'] or out['newest']
        if m.get('compiled') is not True:
            out['say'] = 'The voice script has not passed its compile check yet, so nothing of it goes into the game.'
            return out
        todo, ours = [], ours or _ours(game)
        for rel, want in sorted(m['files'].items(), key=lambda x: (x[0].startswith('mods/'), x[0])):          # the recordings first, the script last
            have = now(rel)
            if have == want:
                continue
            if have == '?' and rel == SCRIPT:
                out['say'] = out['note'] = 'The voices wait: their script in the game cannot be read now. Close the program that uses it, then try again.'
                return out
            if have and have != ours.get(rel):
                if rel == LINES:                                                   # the script and its table belong together
                    out['say'] = out['note'] = 'The voices stay out: %s in the game was changed by something else.' % LINES
                    return out
                if rel == SCRIPT or rel.startswith('mods/') and not out['in']:
                    out['say'] = 'There is a mod %s in the game that this tool did not put in. It stays as it is, and nothing is added to it.' % MOD
                    return out
                if rel.startswith(AUDIO):                                          # else the small mod.json of our own mod: another tool wrote into it, so it stays that way
                    out['kept'].append(rel)
                continue
            out['seen'][rel] = have
            todo.append((rel, os.path.join(folder, rel), want))
        bad = next((rel for rel, src, want in todo if _sum(src) != want), None)
        if bad:
            out['say'] = out['note'] = 'The voices stay out: %s is damaged or missing in %s.' % (os.path.basename(bad), folder)
            return out
        long = next((rel for rel, src, _w in todo if rel.startswith(AUDIO) and samples(src) > LONGEST), None)
        if long:
            out['say'] = out['note'] = 'The voices stay out: %s is longer than 5.9 seconds, and BO7 crashes at the start with a line that long.' % long
            return out
        if any(rel == SCRIPT for rel, _s, _h in todo) and (out['on'] or not there):                # one that is switched off takes no room
            size = m.get('script_bytes')
            why = room(game, folder, size if isinstance(size, int) and size > 0 else None)
            if why:
                out['say'] = out['note'] = why
                return out
        out['files'] = todo
        out['say'] = 'The voices go in with the next click on the big button.' if not out['in'] else '%d files of the voices go in with the next click on the big button.' % len(todo) if todo else \
            'The voices are in the game.' if out['on'] else 'The voices are in the game and switched off. Switch %s on in the Kronos Library.' % MOD
        if out['kept']:
            out['say'] += ' Recordings with the same name that were there already stay: %d.' % len(out['kept'])
    except (OSError, Stop) as e:
        out.update(files=[], say=str(e))
    return out


def put(job, st, log=print):
    """the files of state() through the change that is running. Copying the packs took minutes: what stands there is looked at again"""
    st = state(job.g, st['folder'])
    if not st['files']:
        return log(st['say'])
    log("The heroes' own voices: %d files" % len(st['files']))
    if not os.path.isfile(os.path.join(job.g.kronos, SCRIPT)):                     # switched off by hand later = stays off
        job.switch({MOD: True})
    job.many(st['files'], st['seen'])


# ------------------------------------------------------------------------------------------------ for the page
def table(folder=None):
    """voices.json of the store, checked. None without one"""
    f = os.path.join(folder or store(), TABLE)
    if not os.path.isfile(f):
        return None
    t = M._json(f)
    try:
        for o in t['operators']:
            if not isinstance(o['id'], int) or not isinstance(o['name'], str) or o['match'] not in ('own', 'kind', 'silent') or o['match'] != 'silent' and not t['speakers'][o['speaker']]['lines'] or \
                    o['speaker'] and o['speaker'] not in t['speakers']:
                raise ValueError
        for s in t['speakers'].values():
            if not isinstance(s['name'], str):
                raise ValueError
            for x in (x for v in s['lines'].values() for x in v):
                if not MAY.match(_file(s, x)) or not isinstance(x['text'], str):
                    raise ValueError
    except (KeyError, TypeError, ValueError, AttributeError):
        raise Stop('The table of the voices is damaged (%s).' % f) from None
    return t


def _file(speaker, line):
    return '%s%s/hash_%s.ogg' % (AUDIO, speaker['folder'], line['alias'])


def lines(t, speaker):
    """[{'text', 'when', 'rel'}] of one speaker, every recording once with all its moments"""
    s, out = t['speakers'][speaker], {}
    for kind in list(MOMENTS) + [k for k in s['lines'] if k not in MOMENTS]:
        for x in s['lines'].get(kind) or []:
            out.setdefault(x['alias'], {'text': x['text'].split(': ', 1)[-1], 'when': [], 'rel': _file(s, x)})['when'].append(MOMENTS.get(kind, kind))
    return list(out.values())


OLD_RULE = ('d150811b116cd2c1f720fa638adc5d4edea77b4d1bd8f264b02922edab1c5aae',)          # scripts that left BO7's voice on for a hero they do not know


def people(t):
    """[{'idx', 'name', 'how': own | kind | silent | bo7, 'speaker', 'by': the speaker's name, 'lines': how many}]. A hero without
    recordings is silent; bo7 = a script of the old rule does not know him, so BO7's voice of the operator under him is heard"""
    old = t.get('script_sha256') in OLD_RULE
    n = {k: len(lines(t, k)) for k in t['speakers']}
    return [{'idx': o['id'], 'name': M.nice(o['name']), 'how': o['match'] if o['match'] != 'silent' or o.get('active') or not old else 'bo7', 'speaker': o['speaker'],
             'by': t['speakers'][o['speaker']]['name'] if o['speaker'] else '', 'lines': n.get(o['speaker'], 0)} for o in t['operators']]


def count(rows):
    """the counted headline: (big line, small line)"""
    n = {h: sum(r['how'] == h for r in rows) for h in ('own', 'kind', 'silent', 'bo7')}
    return ('%d of %d heroes have their own voice' % (n['own'], len(rows)),
            "%d more have a voice of the same kind. No recordings: %d stay silent" % (n['kind'], n['silent']) + (', %d keep the BO7 voice' % n['bo7'] if n['bo7'] else ''))


def where(game, folder, rel):
    """the recording of a line on this PC: in the game, else in the store, else ''"""
    return next((p for p in (os.path.join(game.kronos, rel), os.path.join(folder, rel)) if os.path.isfile(p)), '')


def play(path):
    """the way the Voice Maker plays a line: ffmpeg makes a wav of it in the temporary folder, Windows plays that"""
    import tempfile
    import voice_maker_core as C
    if not C.ffmpeg_exe():
        raise Stop('To play a line here the program ffmpeg must be on this PC.')
    C.Player(os.path.join(tempfile.gettempdir(), 'blackwing_hero_voices')).play(path)


def main():
    g = K.Game(running=M.open_now)
    s = standing(g)
    print(s['say'])
    try:
        t = table(s['folder'])
    except Stop as e:
        print('STOP: %s' % e)
        return 2
    if t:
        print('%s. %s.' % count(people(t)))
    return 0


if __name__ == '__main__':
    sys.exit(main())
