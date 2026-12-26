"""nacht_map.py: Nacht der Untoten on its own map (zm_bw_nacht), in and out. For the owner, through the two .cmd files.

   py -3.12 -B -X utf8 nacht_map.py in  [--test <stand-in game folder>]
   py -3.12 -B -X utf8 nacht_map.py out [--test ...]

in : the new mod folders bw_own_nacht_map and bw_zm_map_parts (the small parts every BO7 Zombies map brings itself); the own-maps script that also knows this map (source and compiled); the Nacht packs are switched on and
     belong to this map only, so the Station keeps Ashes for itself and both can be on; kronos/Assets/Audio gets another name (the December own-map runs crashed with it).
out: all of that back; the logs of the run are kept in results. Nothing is deleted. No DLL, no BO7 file, no account. Nothing here starts BO7."""
import glob, hashlib, json, os, shutil, sys, time
sys.dont_write_bytecode = True
H = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(H))), 'tools'))
MOD, MAP, HOST = 'bw_own_nacht_map', 'zm_bw_nacht', 'zm_sat_firefly'
SCRIPT = 'mods/blackwing_own_maps/scripts/zm_blackwing_own_maps.gsc'
COMP = 'mods/blackwing_own_maps/scripts/compiled/zm_blackwing_own_maps.gscc'
PARTS = 'bw_zm_map_parts'
FOLDERS = {MOD: 'pack', PARTS: 'parts'}                       # mod folder: folder of this package
NEED = ('stock_mod_zones', 'blackwing_own_maps', 'blackwing_menu')


def sha(p):
    if not os.path.isfile(p):
        return None
    h = hashlib.sha256()
    with open(p, 'rb') as f:
        for b in iter(lambda: f.read(1 << 22), b''):
            h.update(b)
    return h.hexdigest()


def read(p):
    with open(p, 'rb') as f:
        return f.read()


def write(p, b):
    with open(p + '.bw_new', 'wb') as f:
        f.write(b)
        f.flush()
        os.fsync(f.fileno())
    os.replace(p + '.bw_new', p)


class Place:
    def __init__(self, game, home):
        self.k = os.path.join(game, 'cod25', 'kronos')
        self.cod, self.home = os.path.join(game, 'cod25'), home
        self.mods = {m: os.path.join(self.k, 'mods', m) for m in FOLDERS}
        self.json = os.path.join(self.k, 'mods.json')
        self.audio, self.audio_off = os.path.join(self.k, 'Assets', 'Audio'), os.path.join(self.k, 'Assets', 'Audio_off_nacht_map')
        self.state, self.keep = os.path.join(home, 'state.json'), os.path.join(home, 'kept')
        self.logs = os.path.join(self.k, 'Logs')


def same_ends(raw, d):
    t = json.dumps(d, indent=4, ensure_ascii=False) + ('\n' if raw.endswith(b'\n') else '')
    return (t.replace('\n', '\r\n') if b'\r\n' in raw else t).encode('utf-8')


def plan(P, info):
    """{path under kronos: new bytes} and what is wrong (text or None)"""
    pair = [v for v in info['scripts'] if sha(os.path.join(P.k, SCRIPT)) == v['gsc'] and sha(os.path.join(P.k, COMP)) == v['gscc']]
    if not pair:
        return None, 'the own-maps script was changed since this package was made. Tell Claude.'
    raw = read(P.json)
    d = json.loads(raw.decode('utf-8-sig'))
    on = d['enabled']
    off = [m for m in NEED if not on.get(m)]
    if off:
        return None, 'these must be switched on first: ' + ', '.join(off)
    new = {n: read(os.path.join(H, pair[0]['folder'], os.path.basename(n))) for n in (SCRIPT, COMP)}
    for m in info['packs']:
        r = 'mods/%s/mod.json' % m
        if not os.path.isfile(os.path.join(P.k, r)) or not os.path.isfile(os.path.join(P.k, 'mods', m, 'mod.ff')):
            return None, 'the pack %s is missing.' % m
        b = read(os.path.join(P.k, r))
        j = json.loads(b.decode('utf-8-sig'))
        z = j.get('zone_maps')
        if z != [HOST]:
            return None, '%s does not look like a Nacht pack. Tell Claude.' % m
        j['zone_maps'] = [MAP]
        new[r] = same_ends(b, j)
        on[m] = True
    for m in FOLDERS:
        on[m] = True
    new['mods.json'] = same_ends(raw, d)
    return new, None


def back(P, st):
    bad = []
    for n in list(st['done']):
        try:
            if n == 'audio':
                if os.path.isdir(P.audio_off):
                    os.rename(P.audio_off, P.audio)
            elif n == 'mod':
                for m, d in P.mods.items():
                    if os.path.isdir(d):
                        os.makedirs(os.path.join(P.home, 'taken_out'), exist_ok=True)
                        shutil.move(d, os.path.join(P.home, 'taken_out', time.strftime('%Y%m%d_%H%M%S_') + m))
            else:
                if sha(os.path.join(P.keep, n.replace('/', '__'))) != st['before'][n]:
                    raise OSError('the kept copy is damaged')
                write(os.path.join(P.k, n), read(os.path.join(P.keep, n.replace('/', '__'))))
                os.utime(os.path.join(P.k, n), ns=(st['times'][n],) * 2)      # Kronos compares the ages of a script and its compiled file
            st['done'].remove(n)
            write(P.state, json.dumps(st, indent=1).encode())
        except OSError as e:
            bad.append('%s (%s)' % (n, e))
    if not bad:
        bad = [n for n, h in st['before'].items() if sha(os.path.join(P.k, n)) != h]
        if any(map(os.path.isdir, P.mods.values())) or os.path.isdir(P.audio) != st['audio']:
            bad.append('the check at the end')
    if not bad:
        os.replace(P.state, os.path.join(P.home, 'state_%s.json' % time.strftime('%Y%m%d_%H%M%S')))
    return bad


def put_in(P, info, stop=None):
    if os.path.isfile(P.state):
        return 'it is in already. Run the TAKE OUT file first.'
    if any(map(os.path.exists, P.mods.values())) or os.path.exists(P.audio_off):
        return 'something of an earlier try is still there. Tell Claude.'
    wrong = [n for n, h in info['files'].items() if sha(os.path.join(H, n)) != h]
    if wrong:
        return 'damaged files: ' + ', '.join(wrong)
    if any(os.path.exists(os.path.join(P.cod, os.path.basename(n))) and sha(os.path.join(P.cod, os.path.basename(n))) != h for n, h in info['files'].items() if n.startswith('pack/map/')):
        return 'an older file of this map lies beside the game. Tell Claude.'
    if shutil.disk_usage(P.cod).free < 2 << 30:
        return 'less than 2 GB free on the drive of the game.'
    new, why = plan(P, info)
    if why:
        return why
    os.makedirs(P.keep, exist_ok=True)
    st = {'done': [], 'before': {n: sha(os.path.join(P.k, n)) for n in new}, 'times': {n: os.stat(os.path.join(P.k, n)).st_mtime_ns for n in new}, 'audio': os.path.isdir(P.audio), 'time': time.time()}
    for n in new:
        write(os.path.join(P.keep, n.replace('/', '__')), read(os.path.join(P.k, n)))

    def mark(n):                                          # noted BEFORE the step, so a stop half way is undone too
        st['done'].insert(0, n)
        write(P.state, json.dumps(st, indent=1).encode())
        if stop == n:
            raise OSError('planted fault at ' + n)
    try:
        mark('mod')
        for m, d in P.mods.items():
            shutil.copytree(os.path.join(H, FOLDERS[m]), d)
        for n in sorted(new, key=lambda n: (n == 'mods.json', n == COMP, n)):   # switched on last
            mark(n)
            write(os.path.join(P.k, n), new[n])
        if st['audio']:
            mark('audio')
            os.rename(P.audio, P.audio_off)
        if [n for n, h in info['files'].items() for m, f in FOLDERS.items() if n.startswith(f + '/') and sha(os.path.join(P.mods[m], n[len(f) + 1:])) != h] or [n for n in new if read(os.path.join(P.k, n)) != new[n]]:
            raise OSError('the check of the copied files')
    except OSError as e:
        bad = back(P, st)
        return '%s. %s' % (e, 'Everything is back as it was.' if not bad else 'PUTTING BACK FAILED for %s: do not start BO7, tell Claude.' % ', '.join(bad))
    return None


def collect(P, st):
    d, n = os.path.join(P.home, 'results', time.strftime('%Y%m%d_%H%M%S')), 0
    os.makedirs(d, exist_ok=True)
    for p in glob.glob(P.logs + '/*.log') + glob.glob(P.k + '/*.log') + glob.glob(P.k + '/crash*.txt') + glob.glob(P.cod + '/crash*.txt'):
        if os.path.getmtime(p) >= st['time'] and os.path.getsize(p) < 200 << 20:
            try:
                shutil.copy2(p, d)
                n += 1
            except OSError:
                pass
    return n


def main(what, test):
    import map_port.env as V
    E = V.Env(game=test) if test else V.Env()
    P = Place(test or E.game, os.path.join(test, 'home') if test else H)
    with open(os.path.join(H, 'files.json'), encoding='utf-8') as f:
        info = json.load(f)
    if not test and E.busy():
        print('STOP: close this first: %s. Nothing was changed.' % ', '.join(E.busy()))
        return 2
    if what == 'out':
        if not os.path.isfile(P.state):
            print('Nothing to do: it is not in.')
            return 0
        with open(P.state, encoding='utf-8') as f:
            st = json.load(f)
        n, bad = collect(P, st), back(P, st)
        print('STOP: this did not come back: %s. Do not start BO7, tell Claude.' % ', '.join(bad) if bad else 'DONE. Everything is as it was before. %d log files are kept for Claude.' % n)
        return 1 if bad else 0
    if not test:
        print('This puts Nacht der Untoten on a map of its own, with no other map under it. It was never played before.')
        print('Stock Mod Zones adds the new map to the list of maps while BO7 runs. Your own sounds are off until you run the TAKE OUT file.')
        if input('Type yes to go on: ').strip().lower() != 'yes':
            print('Nothing was changed.')
            return 0
        if E.busy():
            print('STOP: %s was started. Nothing was changed.' % ', '.join(E.busy()))
            return 2
    why = put_in(P, info)
    if why:
        print('STOP: ' + why)
        return 1
    print('DONE. Start BO7 and pick NACHT DER UNTOTEN like always. Afterwards close BO7 and run the TAKE OUT file.')
    return 0


if __name__ == '__main__':
    a = sys.argv[1:]
    if not a or a[0] not in ('in', 'out') or len(a) not in (1, 3) or (len(a) == 3 and a[1] != '--test'):
        sys.exit(__doc__)
    sys.exit(main(a[0], os.path.abspath(a[2]) if len(a) == 3 else None))
