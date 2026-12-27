"""The staged package and its way into Kronos and out again. Files only.

The package is the hand-over: whole new files, the zone folders, checksums, and for every changed file the checksum the installed
file must have (so work somebody did in between is never overwritten). Install backs up first, puts mods.json in last, checks
every file, and goes back by itself when anything fails. Undo switches off and takes our parts out; it deletes nothing."""
import json
import os
import re
import shutil

from . import env as V
from . import gsc, menu, zones as Z
from .env import Stop

FORMAT = 'blackwing_kronos_handoff/1'
OWN_MOD = 'blackwing_own_maps'
SCRIPT = 'blackwing_own_maps/scripts/zm_blackwing_own_maps.gsc'
GSCC = 'blackwing_own_maps/scripts/compiled/zm_blackwing_own_maps.gscc'
LOADING = 'blackwing_own_maps/lua/blackwing_own_maps_post.lua'
MINIMAP = 'blackwing_own_maps/lua/blackwing_own_minimap_post.lua'
MODTXT = 'blackwing_own_maps/mod.json'
MENU = 'blackwing_menu/lua/blackwing_native_modes_post.lua'
STORE = re.compile(r'^geo_(?:imp_(?:[a-z0-9_]+_)?|look_)cfg/settings[.]json$')
ZONE_FILES = ('mod.ff', 'mod.json', 'bw_models.json', 'custom_ff_maker.json', 'build_report.json', 'README.md')


OWN = 'LOCAL ONLY: the rooms and pictures come from your own BO3. Do not publish.'
PROPS = 'Rebuilt from BO7\'s own props: no BO3 files inside.'


def _at(root, rel):
    parts = rel.split('/')
    p = os.path.join(root, *parts)
    if ':' in rel or '\\' in rel or {'', '.', '..'} & set(parts) or not V.within(p, root):
        raise Stop('The package names a place outside its folder: %s' % rel)
    return p


def _link(src, dst):
    """zone files are big: the same file under a second name when the drive allows it, else a copy"""
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    try:
        os.link(src, dst)
    except OSError:
        shutil.copy2(src, dst)


# ---- the package -----------------------------------------------------------------------------------------------------
def parity_review(checks):
    """Current and legacy handoffs. Offline geometry never proves native parity."""
    gaps, covered = [], set()
    for row in checks or []:
        if not isinstance(row, dict):
            gaps.append("Malformed check")
            continue
        group, text = row.get("group"), str(row.get("text", ""))
        match = re.match(r"(\d+) of (\d+) walk points can be reached", text)
        if match and group in ("tour", "walk"):
            reached, total = map(int, match.groups())
            covered.add(group)
            if not total or reached != total:
                gaps.append(f"{group}: {reached}/{total} walk points")
                continue
        if row.get("ok") is not True:
            gaps.append(f"{group}: {text[:160]}")
        elif group == "invisible walls" and re.search(r"one of the [1-9]\d* walkways", text):
            covered.add(group)
    for key in ("tour", "walk", "invisible walls"):
        if key not in covered and not any(g.startswith(key + ":") for g in gaps):
            gaps.append("Missing check: " + key)
    priority = {"zombie walk": 0, "invisible walls": 1, "conversion": 2, "tour": 3, "walk": 4}
    gaps.sort(key=lambda item: priority.get(item.split(":", 1)[0], 5))
    return {"status": "needs_review" if gaps else "offline_checks_only",
            "release_verified": False, "issues": gaps}


def parity_notice(checks):
    issues = parity_review(checks)["issues"]
    summary = "TEST BUILD ONLY. Source fidelity and BO7 gameplay unverified."
    if issues:
        summary += " %d unresolved checks. " % len(issues) + " | ".join(issues[:3])
    return summary


def make(E, name, title, folder, texts, zone_dirs, images, switches, checks, gscc=None, host=V.HOST, stores=None, packs=None, sizes=None, own=None, kept=None):
    """texts = {rel: new text}, zone_dirs = {folder in mods: source folder}, images = {rel: source},
    stores = {switch file in kronos: {name: value}} (look-alike maps), packs = every zone folder of the map, also the ones that are in Kronos already,
    own = the name of the map's own level (ownhost.py), kept = {map: menu row} of maps that go off with this package,
    sizes = {(mod, script file): bytes compiled} of scripts that go in as source only (Kronos compiles them); limits() counts with them"""
    if os.path.exists(folder):
        raise Stop('The package folder is there already: %s' % folder)
    mods, files = os.path.join(folder, 'mods'), []

    def add(rel, base):
        p = _at(mods, rel)
        files.append({'path': rel, 'sha256': V.sha(p), 'bytes': os.path.getsize(p), 'base_sha256': base})
    base = lambda rel: V.sha(_at(E.mods, rel)) if os.path.isfile(_at(E.mods, rel)) else None
    for rel, text in texts.items():
        V.write(_at(mods, rel), text)
        add(rel, base(rel))
    if gscc:
        V.copy_checked(gscc, _at(mods, GSCC))
        add(GSCC, base(GSCC))
    for rel, src in images.items():
        V.copy_checked(src, _at(mods, rel))
        add(rel, base(rel))
    for f, src in zone_dirs.items():
        for n in ZONE_FILES:
            rel = '%s/%s' % (f, n)
            if os.path.isfile(os.path.join(src, n)) and rel not in texts:
                _link(os.path.join(src, n), _at(mods, rel))
                add(rel, base(rel))
    hand = {'format': FORMAT, 'map': name, 'title': title, 'own': own, 'kept': kept or {}, 'made': V.now(), 'host': host, 'files': files, 'switches': switches, 'stores': stores or {}, 'packs': packs or [], 'script_bytes': {'%s/scripts/%s' % k: n for k, n in (sizes or {}).items()},
            'checks': checks, 'fidelity_review': parity_review(checks), 'played': 'not by this tool: only a match in BO7 shows that the map works',
            'how': 'Install with the one-click map tool. By hand: BO7 and the launcher closed, copy the folders in mods to '
                   'cod25/kronos/mods, set the switches in cod25/kronos/mods.json and the values of stores in the files named there '
                   '(below cod25/kronos). Files with a base_sha256 replace exactly that file.'}
    V.jwrite(os.path.join(folder, 'KRONOS_HANDOFF.json'), hand)
    V.write(os.path.join(folder, 'SHA256SUMS.txt'), ''.join('%s *mods/%s\n' % (f['sha256'], f['path']) for f in files))
    V.write(os.path.join(folder, 'README.txt'), '%s for BO7 (Kronos), made %s\n\n%s\n'
            'State: staged. %s\n\n%s\n' % (title, V.now(), OWN if zone_dirs or images else PROPS, parity_notice(checks), '\n'.join(
                '%s  %-10s %s' % ('ok  ' if c['ok'] else 'FAIL' if c['must'] else 'note', c['group'], c['text']) for c in checks)))
    return hand


def verify(folder):
    """the package is complete and unchanged; -> its hand-over file"""
    h = V.jread(os.path.join(folder, 'KRONOS_HANDOFF.json'))
    if not h or h.get('format') != FORMAT:
        raise Stop('This folder is no package of the one-click map tool: %s' % folder)
    for f in h['files']:
        p = _at(os.path.join(folder, 'mods'), f['path'])
        if not os.path.isfile(p) or V.sha(p) != f['sha256']:
            raise Stop('The package is damaged (%s). Make it again.' % f['path'])
    if not all(c['ok'] or not c['must'] for c in h['checks']) or not h['checks']:
        raise Stop('This package did not pass its checks and is not installed.')
    return h


# ---- install ---------------------------------------------------------------------------------------------------------
def _put(src, dst):
    """Into the file that is there (the loader keeps a second name of each mod.ff, so it must stay the same file), or as a new file.
    12-22: every other file is written beside its place and swapped in at the end, so a power cut never leaves half a script or menu."""
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    if os.path.isfile(dst) and not dst.lower().endswith('.ff') and os.stat(dst).st_nlink == 1:
        new = dst + '.bw_new'
        try:
            V.copy_checked(src, new)
            os.replace(new, dst)
        finally:
            if os.path.isfile(new):
                os.remove(new)                                                 # our own unfinished copy
    elif os.path.isfile(dst):
        with open(src, 'rb') as a, open(dst, 'r+b') as b:
            shutil.copyfileobj(a, b, 1 << 22)
            b.truncate()
            b.flush()
            os.fsync(b.fileno())
    else:
        V.copy_checked(src, dst)


def closed(E):
    b = E.game_open()
    if b:
        raise Stop('Not now: %s is running. Close it first; nothing was changed.' % ' and '.join(b))


def script_fault(E):
    """'' or why none of our real maps can start now: at a compiled script without its name inside BO7 stops linking, and that script and all
    after it do nothing (12-22, Station v1). So every script that loads before ours counts, of any mod that is on.
    A script newer than its compiled file is compiled again by Kronos, so then the old file does not count."""
    import sys
    if E.tools not in sys.path:
        sys.path.insert(0, E.tools)
    import gsc_pool_check as Q
    ours = os.path.normcase(_at(E.mods, SCRIPT))
    for mod, f, p in Q.load_order(E.kronos):
        g = p if p.lower().endswith('.gscc') else os.path.join(os.path.dirname(p), 'compiled', os.path.splitext(f)[0] + '.gscc')
        try:
            with open(g, 'rb') as h:
                b = h.read(16)
            bad = b[:4] == b'\x1aGSC' and not any(b[8:16]) and (g == p or os.path.getmtime(p) <= os.path.getmtime(g))
        except OSError:
            bad = False
        if bad and os.path.normcase(p) != ours:
            return ('No real BO3 map can start in BO7 right now: the compiled script %s of the mod %s was built without its name inside, and BO7 starts '
                    'no script that comes after it. Switch that mod off, or put in its repaired version. Then this tool works again.' % (os.path.basename(g), mod))
        if bad:
            return ('No real BO3 map can start in BO7 right now: the compiled own-maps script in Kronos was built without its name inside. '
                    'Take the package that put it there out again, or put in its repaired version. Then this tool works again.')
        if os.path.normcase(p) == ours:
            break
    return ''


def ready(E):
    b = script_fault(E)
    if b:
        raise Stop(b + ' Nothing was changed.')


def _switches(h, E, on):
    """the package's switches against what is on NOW: when another map came in after this package was made, it goes off as well"""
    want = dict(h['switches'])
    if h.get('packs'):
        want = dict(Z.switch_plan(E.mods, on, h['map'], h['packs'], h.get('host')), **want)
    return {k: v for k, v in want.items() if on.get(k) is not v}


def plan(E, folder):
    """what an install would do; raises when it may not. Changes nothing."""
    h = verify(folder)
    todo, same = [], []
    for f in h['files']:
        p = _at(E.mods, f['path'])
        have = V.sha(p) if os.path.isfile(p) else None
        if have == f['sha256']:
            same.append(f['path'])
        elif have != f['base_sha256']:
            raise Stop('%s was changed after this package was made. Run the map again, so that nobody\'s work is lost.' % f['path'])
        else:
            todo.append(dict(f, new=have is None))
    need = sum(f['bytes'] for f in todo) * 2 / V.GB
    if V.free_gb(E.mods) - need < 5:
        raise Stop('The game drive has %.1f GB free; this map needs %.1f GB and 5 GB should stay free.' % (V.free_gb(E.mods), need))
    en = menu.switches(V.read(E.mods_json))['enabled']
    return h, todo, same, _switches(h, E, en)


def _values(E, rel):
    if not STORE.match(rel):
        raise Stop('The package names a switch file that is none of ours: %s' % rel)
    p = _at(E.kronos, rel)
    t = V.read(p) if os.path.isfile(p) else None
    try:
        return p, t, (json.loads(t).get('values') or {}) if t else {}
    except (ValueError, AttributeError):
        raise Stop('The switch file %s in Kronos is damaged; nothing was changed.' % rel) from None


def _set_values(E, rel, values):
    """values into one switch file, the way Kronos and the Map Maker write it; None takes a name out"""
    p, t, _v = _values(E, rel)
    d = json.loads(t) if t else {'dvars': {}, 'values': {}, 'version': 1}
    v = d.setdefault('values', {})
    for k, x in values.items():
        if x is None:
            v.pop(k, None)
        else:
            v[k] = x
    V.write(p, json.dumps(d, indent=4))


def limits(E, folder, h, sw):
    """the package was checked when it was made; since then other mods can have been switched on. Counts again with what is on NOW: packs, model points, floors and script memory"""
    from . import gate
    after, rows = dict(menu.switches(V.read(E.mods_json))['enabled'], **sw), []
    packs = {p['folder']: p for p in Z.on_host(E.mods, after, h.get('host') or V.HOST)}
    ours = {}
    for f in h['files']:
        mod, _s, rest = f['path'].partition('/')
        if rest == 'mod.ff' and after.get(mod, True):
            packs[mod] = Z.pack(_at(os.path.join(folder, 'mods'), mod)) or packs.get(mod)
        if rest.startswith('scripts/compiled/') and rest.endswith('.gscc') and after.get(mod, True):
            ours[(mod, os.path.splitext(os.path.basename(rest))[0] + '.gsc')] = f['bytes']
    for rel, n in (h.get('script_bytes') or {}).items():
        mod, _s, file = rel.partition('/scripts/')
        if after.get(mod, True):
            ours.setdefault((mod, file), n)
    rows += gate.room([p for p in packs.values() if p])[0]      # always both: the switches of this package can turn other packs on, even when it brings none of its own
    rows += gate.memory(E, sw, ours)[0]
    if h.get('own'):
        from . import ownhost
        rows += ownhost.room(E, h['own'], sw, {f['path'].split('/')[0] for f in h['files'] if f['path'].endswith('/mod.ff')})
    bad = [r['text'] for r in rows if r['must'] and not r['ok']]
    if bad:
        raise Stop('With the mods that are on now this package does not fit any more: %s It was not put in.' % ' | '.join(bad))


def install(E, folder, confirm, log=print):
    """confirm(text) must come back True: the caller asks the person at the PC"""
    closed(E)
    ready(E)
    take_back(E, confirm, log)
    h, todo, same, sw = plan(E, folder)
    st = {}
    for rel, want in (h.get('stores') or {}).items():
        have = _values(E, rel)[2]
        diff = {k: v for k, v in want.items() if have.get(k) != v}
        if diff:
            st[rel] = {'set': diff, 'before': {k: have.get(k) for k in diff}}
    if not todo and not sw and not st:
        log('%s is in Kronos already, nothing to do.' % h['title'])
        return None
    limits(E, folder, h, sw)
    ask = '%s goes into Kronos: %d new files, %d changed files (saved first), %d mods switched%s. Go on?' % (
        h['title'], sum(f['new'] for f in todo), sum(not f['new'] for f in todo), len(sw) + sum(len(s['set']) for s in st.values()),
        ' (off: %s)' % ', '.join(sorted(k for k, v in sw.items() if v is False)) if False in sw.values() else '')
    ask = parity_notice(h.get("checks")) + "\n" + ask
    if confirm(ask) is not True:
        raise Stop('Nothing was changed.')
    closed(E)
    rid = one = '%s_%s' % (V.stamp(), h['map'])
    n = 1
    while os.path.exists(os.path.join(E.receipts, rid)):                       # two in the same second
        n += 1
        rid = '%s_%d' % (one, n)
    keep = os.path.join(E.receipts, rid)
    os.makedirs(keep)
    before = V.read(E.mods_json)
    if _switches(h, E, menu.switches(before)['enabled']) != sw:
        raise Stop('mods.json was changed while you were asked. Nothing was changed; press the button again.')
    V.write(os.path.join(keep, 'mods.json'), before)
    for f in todo:
        if not f['new']:
            V.copy_checked(_at(E.mods, f['path']), _at(os.path.join(keep, 'before'), f['path']))
    rec = {'format': 'blackwing_one_click_receipt/1', 'id': rid, 'map': h['map'], 'title': h['title'], 'at': V.now(), 'package': os.path.abspath(folder),
           'files': todo, 'switches_before': {k: menu.switches(before)['enabled'].get(k) for k in sw}, 'switches': sw, 'packs': h.get('packs') or [], 'stores': st, 'own': h.get('own'), 'kept': h.get('kept') or {}, 'state': 'started'}
    V.jwrite(os.path.join(keep, 'receipt.json'), rec)
    done, set_ = [], []
    try:
        order = sorted(todo, key=lambda f: (f['path'] in (SCRIPT, GSCC, MENU, LOADING, MINIMAP, MODTXT), f['path'] == GSCC, f['path']))
        for f in order:
            log('  ' + f['path'])
            done.append(f)
            _put(_at(os.path.join(folder, 'mods'), f['path']), _at(E.mods, f['path']))
        s, g = _at(E.mods, SCRIPT), _at(E.mods, GSCC)
        ours = {SCRIPT, GSCC} <= {f['path'] for f in todo}        # only when this install wrote the script and its compiled file together does the compiled file belong to the script that stands there
        if ours and os.path.isfile(g) and os.path.isfile(s):      # Kronos compiles again when the script is newer than its compiled file
            t = max(os.path.getmtime(s), os.path.getmtime(g)) + 2
            os.utime(g, (t, t))
        elif GSCC in {f['path'] for f in todo} and os.path.isfile(g) and os.path.isfile(s):
            os.utime(g, (os.path.getmtime(s) - 1,) * 2)           # a compiled file alone keeps the time of the file it was copied from, which can be younger than a change of the script that stands there: put it just behind that script, so Kronos compiles the script again instead of trusting a pair nobody proved belongs together
        for f in todo:
            if V.sha(_at(E.mods, f['path'])) != f['sha256']:
                raise Stop('%s did not arrive right.' % f['path'])
        if V.read(E.mods_json) != before:
            raise Stop('mods.json was changed by another program in the meantime.')
        for rel, s in st.items():
            set_.append(rel)
            _set_values(E, rel, s['set'])
        V.write(E.mods_json, menu.switch(before, sw))
    except BaseException as e:
        bad = _back(E, keep, done, before)
        for rel in set_:
            try:
                _set_values(E, rel, st[rel]['before'])
            except (OSError, Stop):
                bad.append(rel)
        rec.update(state='went back' if not bad else 'BROKEN: %s' % bad, why=str(e))
        V.jwrite(os.path.join(keep, 'receipt.json'), rec)
        if bad:
            raise Stop('The install failed (%s) and these files could not be put back: %s. The saved files are in %s' % (e, bad, keep))
        if isinstance(e, Exception):
            raise Stop('The install failed and everything is as it was before: %s' % e)
        raise
    rec['state'] = 'installed'
    V.jwrite(os.path.join(keep, 'receipt.json'), rec)
    if rec['kept']:                           # the menu rows of maps that went off, for "Load this map"
        p = os.path.join(E.receipts, 'rows_off.json')
        V.jwrite(p, dict(V.jread(p, {}) or {}, **rec['kept']))
    log('%s is in Kronos. Receipt: %s' % (h['title'], keep))
    return rec


def _back(E, keep, done, before):
    bad = []
    for f in done:
        p = _at(E.mods, f['path'])
        try:
            if f['new']:
                if os.path.isfile(p):
                    _aside(E, keep, f['path'])
            else:
                _put(_at(os.path.join(keep, 'before'), f['path']), p)
                if V.sha(p) != f['base_sha256']:
                    raise OSError('not the same')
        except OSError:
            bad.append(f['path'])
    try:
        if V.read(E.mods_json) != before and menu.switches(V.read(E.mods_json)):
            V.write(E.mods_json, before)
    except OSError:
        bad.append('mods.json')
    return bad


def _aside(E, keep, rel):
    """take a file we placed out of the game folder into the receipt folder (moved, never deleted)"""
    dst = _at(os.path.join(keep, 'taken_out'), rel)
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    shutil.move(_at(E.mods, rel), dst)


# ---- out again -------------------------------------------------------------------------------------------------------
def receipts(E):
    out = []
    for d in sorted(os.listdir(E.receipts), reverse=True) if os.path.isdir(E.receipts) else []:
        r = V.jread(os.path.join(E.receipts, d, 'receipt.json'))
        if r:
            out.append(r)
    return out


def cut_off(E):
    """the newest install when the program was ended in the middle of it (its receipt still says "started"), or None"""
    r = next(iter(receipts(E)), None)
    return r if r and r['state'] == 'started' else None


def take_back(E, confirm, log=print):
    """An install that was cut off goes back before anything else happens. Else the next receipt knows only the missing files, and taking the
    map out would leave the others in Kronos (Station review 12-22). -> True when there was one"""
    rec = cut_off(E)
    if not rec:
        return False
    keep, back, odd = os.path.join(E.receipts, rec['id']), [], []
    for f in rec['files']:
        p = _at(E.mods, f['path'])
        now = V.sha(p) if os.path.isfile(p) else None
        if now == f['sha256']:
            back.append(f)
        elif now != (None if f['new'] else f['base_sha256']):
            odd.append(f['path'])
    if odd:
        raise Stop('The last install of %s was cut off, and these files were changed since: %s. Nothing was changed. The saved files are in %s'
                   % (rec['title'], ', '.join(odd[:4]), keep))
    if confirm('The last install of %s was cut off in the middle. It is taken back first: %d files. Go on?' % (rec['title'], len(back))) is not True:
        raise Stop('Nothing was changed.')
    closed(E)
    before = V.read(E.mods_json)
    now_on = menu.switches(before)['enabled']
    want = {k: v is True for k, v in rec['switches_before'].items() if now_on.get(k) is rec['switches'].get(k)}
    if want:
        V.write(E.mods_json, menu.switch(before, want))
    for rel, s in (rec.get('stores') or {}).items():
        have = _values(E, rel)[2]
        old = {k: 0 if s['before'].get(k) is None else s['before'][k] for k, v in s['set'].items() if have.get(k) == v}
        if old:
            _set_values(E, rel, old)
    bad = _back(E, keep, back, V.read(E.mods_json))
    s, g = _at(E.mods, SCRIPT), _at(E.mods, GSCC)
    if not bad and {SCRIPT, GSCC} <= {f['path'] for f in back if not f['new']}:   # the saved pair belongs together: Kronos must not compile it again
        t = max(os.path.getmtime(s), os.path.getmtime(g)) + 2
        os.utime(g, (t, t))
    rec.update(state='went back' if not bad else 'BROKEN: %s' % bad, why='the program was ended in the middle of the install', out_at=V.now())
    V.jwrite(os.path.join(keep, 'receipt.json'), rec)
    if bad:
        raise Stop('These files could not be put back: %s. The saved files are in %s' % (bad, keep))
    log('The install of %s that was cut off is taken back.' % rec['title'])
    return True


def last(E, name):
    return next((r for r in receipts(E) if r['map'] == name and r['state'] == 'installed'), None)


def _take_out(E, rel, text, rec, tools):
    if rec.get('own'):                                                         # a level of its own: only what this map brought comes out
        from . import ownhost
        placed = rec['map'] in gsc.placed_by_us(V.read(_at(E.mods, SCRIPT)))
        first = any(f['path'] == '%s/mod.ff' % p and f['new'] for f in rec['files'] for p in rec['switches'])
        if rel == SCRIPT:
            t = ownhost.script_out(text, rec['map'])
            return gsc.remove(t, rec['map']) if placed and first else t
        if rel.endswith('/mod.json') and rel != MODTXT:
            j = json.loads(text)
            z = j.get('zone_maps')
            return json.dumps(dict(j, zone_maps=[m for m in z if m != rec['own']]), indent=4) if z and rec['own'] in z and len(z) > 1 else None
        if rel == MENU:
            text = menu.drop_row(text, rec['map'], tools) if placed and first else text
            for row in (rec.get('kept') or {}).values():
                text = ownhost.row_in(E, text, row)
            return text
        if not (placed and first):
            return None
    if rel == SCRIPT:
        if rec['map'] not in gsc.placed_by_us(text):                           # a map that was in Kronos before: only shared lines were repaired, they stay
            return None
        return gsc.remove(text, rec['map'])
    if rel == MENU:
        return menu.drop_row(text, rec['map'], tools)
    if rel == LOADING:
        return menu.drop_loading(text, rec['map'])
    if rel == MINIMAP:
        return menu.drop_minimap(text, rec['map'])
    if rel == MODTXT:
        return menu.drop_desc(text, rec['title'])
    return None


def undo(E, name, confirm, log=print):
    """The last install of this map goes back. A file nobody touched since gets its saved bytes; in a file somebody changed only
    our part comes out. New zone folders stay on the drive, switched off."""
    closed(E)
    cut = cut_off(E)
    took = take_back(E, confirm, log) and cut['map'] == name
    rec = last(E, name)
    if took and not rec:
        return
    if not rec:
        raise Stop('This tool has not installed %s.' % name)
    keep = os.path.join(E.receipts, rec['id'])
    if confirm('%s goes out of Kronos: our parts are taken out, its own folders stay on the drive but are switched off. Go on?' % rec['title']) is not True:
        raise Stop('Nothing was changed.')
    closed(E)
    now = {f['path']: V.sha(_at(E.mods, f['path'])) if os.path.isfile(_at(E.mods, f['path'])) else None for f in rec['files']}
    script_changed = now.get(SCRIPT, None) != next((f['sha256'] for f in rec['files'] if f['path'] == SCRIPT), None)
    writes, aside = {}, []
    for f in rec['files']:
        rel = f['path']
        if now[rel] is None or f['new']:
            continue
        if now[rel] == f['sha256'] and not (rel == GSCC and script_changed):
            writes[rel] = None
        elif rel == GSCC and rec['map'] not in gsc.placed_by_us(V.read(_at(E.mods, SCRIPT))):
            log('  left alone (it belongs to the script, and that stays): ' + rel)
        elif rel == GSCC:
            aside.append(rel)                 # it belongs to a script that no longer exists: Kronos makes a new one from the .gsc
        else:
            t = _take_out(E, rel, V.read(_at(E.mods, rel)), rec, E.tools)
            if t is None:
                log('  left alone (somebody changed it): ' + rel)
            else:
                writes[rel] = t
    safe = os.path.join(keep, 'undo_' + V.stamp())
    for rel in list(writes) + aside:
        V.copy_checked(_at(E.mods, rel), _at(os.path.join(safe, 'before'), rel))
    before = V.read(E.mods_json)
    V.write(os.path.join(safe, 'mods.json'), before)
    want = {k: v for k, v in rec['switches_before'].items() if v is not None}
    want.update({k: False for k, v in rec['switches_before'].items() if v is None})
    now_on = menu.switches(before)['enabled']
    want = {k: v for k, v in want.items() if now_on.get(k) is rec['switches'].get(k)}      # a switch somebody moved since stays
    ours = set(rec.get('packs') or ()) | {k for k, v in rec['switches'].items() if v is True}
    hosts = lambda f: set((V.jread(os.path.join(E.mods, f, 'mod.json')) or {}).get('zone_maps') or ['any'])
    comes = {m for k, v in want.items() if v is True for m in hosts(k)}
    others = [f for f in Z.all_map_packs(E.mods) if f not in ours and now_on.get(f, True) is not False and (hosts(f) | {'any'}) & comes]
    if rec.get('own'):                        # the map that went off for this one comes back, when there is still a place for it
        from . import ownhost
        others = []
        back = [v for v in ownhost.levels(E, dict(now_on, **want)) if v['on']]
        if len(back) > ownhost.HOLDS:
            stay = {f for v in back if want.get(v['folder']) is True for f in [v['folder'], *ownhost.only_for(E, v['level'])]}
            want = {k: v for k, v in want.items() if k not in stay}
            log('  two other maps of our own are on now, so the one from before stays off')
    if others:                                # another map is on by now: the one from before must not come on beside it (two maps at once crashed)
        rooms = set(Z.all_map_packs(E.mods)) | set(Z.WALKERS.values()) | {f for fs in Z.EXTRA.values() for f in fs}
        stay = sorted(k for k, v in want.items() if v is True and k in rooms)
        want = {k: v for k, v in want.items() if k not in stay}
        if stay:
            log('  another map is on now, so these stay off: %s' % ', '.join(stay))
    st = {}
    for rel, s in (rec.get('stores') or {}).items():
        have = _values(E, rel)[2]
        back = {k: 0 if s['before'].get(k) is None else s['before'][k] for k, v in s['set'].items() if have.get(k) == v}
        if back:
            st[rel] = (back, {k: have[k] for k in back})
    try:
        V.write(E.mods_json, menu.switch(before, want))
        for rel, (back, _now) in st.items():
            _set_values(E, rel, back)
        for rel, t in writes.items():
            if t is None:
                _put(_at(os.path.join(keep, 'before'), rel), _at(E.mods, rel))
            else:
                V.write(_at(E.mods, rel), t)
        for rel in aside:
            _aside(E, safe, rel)
        s, g = _at(E.mods, SCRIPT), _at(E.mods, GSCC)
        if SCRIPT in writes and GSCC in writes and writes[SCRIPT] is None and writes[GSCC] is None:
            t = max(os.path.getmtime(s), os.path.getmtime(g)) + 2
            os.utime(g, (t, t))
    except BaseException as e:
        V.write(E.mods_json, before)
        for rel, (_back_, now_) in st.items():
            _set_values(E, rel, now_)
        for rel in list(writes) + aside:
            _put(_at(os.path.join(safe, 'before'), rel), _at(E.mods, rel))
        raise Stop('Taking it out failed, everything is as it was: %s' % e) if isinstance(e, Exception) else e
    rec.update(state='taken out', out_at=V.now())
    V.jwrite(os.path.join(keep, 'receipt.json'), rec)
    log('%s is out of Kronos. The saved files are in %s' % (rec['title'], keep))
    return rec


def choose(E, name, folders, confirm, log=print):
    """switch the shared host map to this map's packs (mods.json only)"""
    closed(E)
    ready(E)
    t = V.read(E.mods_json)
    en = menu.switches(t)['enabled']
    want = Z.switch_plan(E.mods, en, name, folders)
    if en.get(OWN_MOD) is False:                      # a big look-alike map switched the real maps off: only back on when there is room
        from . import gate
        want[OWN_MOD] = True
        rows, _m = gate.memory(E, want, {})
        if not gate.passed(rows):
            raise Stop('The script of the real BO3 maps is switched off and does not fit beside what is on now. Take the other new map out first '
                       '(Undo), then choose this one. Nothing was changed.')
    if not want:
        log('mods.json is set for this map already.')
        return {}
    if confirm('%d mods are switched so that this map is loaded. Go on?' % len(want)) is not True:
        raise Stop('Nothing was changed.')
    closed(E)
    V.write(os.path.join(E.receipts, '%s_switch_%s' % (V.stamp(), name), 'mods.json'), t)
    V.write(E.mods_json, menu.switch(t, want))
    log('mods.json is set for this map.')
    return want
