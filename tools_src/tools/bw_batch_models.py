r"""bw_batch_models.py: bw_fast_models.py asks for the shared lock once for every model; with ten jobs in the queue that is minutes for a model of two seconds. Here one turn makes models for up to TURN seconds, one linker after the other
(never two at once), then the lock goes back and the next job has its turn. Same commands, same results: the models land in bw_fast_models' <build>/done and its linker_build puts the pack together.
use: import bw_fast_models, bw_batch_models; bw_fast_models.on(); bw_batch_models.on()       bw_batch_models.py --run <list.json> is the part that runs inside the turn; it ends when BO7 or the launcher opens, and the build goes on when they are closed"""
import json, os, shutil, subprocess, sys, time
TOGETHER = 1                                                                  # linkers of this one turn at the same time (bo3_own_map.linkers())
TURN = 90; NO_WINDOW = 0x08000000; PAUSE = 6 * 3600


def game_open():
    """is BO7 or the Kronos launcher open? Cannot tell = yes"""
    try:
        import bw1_proclist
        names = ' '.join(n for _pid, n in bw1_proclist.snapshot() or ())
    except Exception:
        names = ''
    names = names or subprocess.run(['tasklist'], capture_output=True, text=True, errors='replace', creationflags=NO_WINDOW).stdout
    return not names.strip() or 'cod25' in names.lower() or 'kronoslauncher' in names.lower()


def wait_closed(look=game_open, every=10, most=PAUSE, tell=print):
    """the finished models are kept; the rest goes on when the game is closed"""
    end = time.time() + most; tell('BO7 or its launcher is open. This build waits and goes on by itself when both are closed.', flush=True)
    while look():
        if time.time() > end: raise RuntimeError('the models stopped: BO7 or the launcher stayed open for %d hours' % (most // 3600))
        time.sleep(every)
    tell('BO7 is closed, the build goes on.', flush=True)


def run(lst):
    q = json.load(open(lst, encoding='utf-8')); t = time.time(); did = []; sys.path[:0] = [q['tools']]; sys.dont_write_bytecode = True
    from bw_build_guard import assert_build_allowed
    import threading; from concurrent.futures import ThreadPoolExecutor
    one, bad = threading.Lock(), []

    def job(c):
        if bad or did and time.time() - t > TURN: return
        if game_open(): bad.append((3, 'BO7 or the launcher is open')); return
        try: assert_build_allowed('model batch')
        except BaseException as e: bad.append((1, 'not allowed: %s' % e)); return
        r = subprocess.run(c['cmd'], capture_output=True, text=True, errors='replace', creationflags=NO_WINDOW)
        with one, open(q['log'], 'a', encoding='utf-8') as f: f.write('== %s\n%s\nexit %d\n' % (' '.join(c['cmd']), ((r.stdout or '') + (r.stderr or ''))[:4000], r.returncode))
        if r.returncode: bad.append((1, '%s failed: %s' % (c['name'], ((r.stdout or '') + (r.stderr or ''))[-1200:]))); return
        with one:
            did.append(c['i'])
            with open(lst + '.did', 'w') as f: json.dump(did, f)
    with ThreadPoolExecutor(max(1, min(2, q.get('together', 1)))) as ex:
        for _ in ex.map(job, q['jobs']): pass                                # a fault of Python itself comes out here
    if bad: r, words = min(bad); print(words); return r                      # a real fault goes before an open game
    return 0


def on():
    import custom_ff_core as C, bw_fast_models as F
    def numbered(small, i, new):
        """bw_fast_models.number, but a project file for every model: many are waiting at the same time"""
        q = F.number(small, i, new)
        if q == small: return q
        p = small[:-5] + '_n%d.json' % i; shutil.copyfile(q, p); return p

    def prefill(linker, profile, zone, sidecar, models, build, log):
        key = F.base_key(sidecar, zone); mark = build + '/base.txt'; done = build + '/done'
        place = lambda m: '%s/%s' % (done, F.sha(open(m['cast'], 'rb').read() + (m['name'] + str(C.cast_bones(m['cast']) > 1) + key).encode())[:24])
        F1 = models[:1]
        if not (os.path.isfile(mark) and open(mark).read() == key and os.path.isfile(place(models[0]) + '/ok.json')):
            real = C.run_linker                       # materials and the first model the ordinary way; its last steps are not wanted yet
            class Enough(Exception): pass
            def only(lk, step, *a, **k):
                if step == 'p03_register': raise Enough
                return real(lk, step, *a, **k)
            C.run_linker = only
            try: F.linker_build(linker, profile, zone, sidecar, F1, build, log)
            except Enough: pass
            finally: C.run_linker = real
        base = C._project_in(build + '/p01_materials'); small = os.path.join(build, 'lite', os.path.basename(base)); have = {(a['type'], a['id']) for a in F.J(small)['assets']}; first = [(place(models[0]), F.J(place(models[0]) + '/ok.json'))]
        todo = [(i, m) for i, m in enumerate(models, 1) if not os.path.isfile(place(m) + '/ok.json')]; log('  %d of %d models to do, many in one turn' % (len(todo), len(models)))
        while todo:
            jobs = []; t = time.time()
            for i, m in todo[:40]:
                out = '%s/one_%d' % (build, i); shutil.rmtree(out, ignore_errors=True); os.makedirs(out); skin = C.cast_bones(m['cast']) > 1
                jobs.append(dict(i=i, name=m['name'], out=out, cmd=[linker, 'compile-bo7-model', '--input', m['cast'], '--project', numbered(small, i, first), '--name', m['name'], '--scale', '1'] + (['--skinned-radius', 'auto'] if skin else []) + ['--out', out]))
            lst = build + '/batch.json'; F.put(lst, dict(together=TOGETHER, jobs=jobs, tools=os.path.dirname(os.path.abspath(C.__file__)), log=build + '/linker.log'))
            if os.path.exists(lst + '.did'): os.remove(lst + '.did')
            C._require_linker_authorization(linker, profile); r = C._run_locked([sys.executable, '-B', '-X', 'utf8', os.path.abspath(__file__), '--run', lst], capture_output=True, text=True, errors='replace', creationflags=NO_WINDOW)
            did = set(json.load(open(lst + '.did'))) if os.path.exists(lst + '.did') else set()
            for q in jobs:
                i, m = q['i'], models[q['i'] - 1]
                if i in did:                           # the same checks and the same files as bw_fast_models.linker_build
                    p = C._project_in(q['out']); j = F.J(p); add = [a for a in j['assets'] if (a['type'], a['id']) not in (have | F.helper(first, i))]; assert F.key_of(add[0]) == F.KEY + i and [a['type'] for a in add] == ['xmodelsurfs', 'xmodel'], (m['name'], i, [a['type'] for a in add])
                    d = place(m); shutil.rmtree(d, ignore_errors=True); os.makedirs(d)
                    for a in add: shutil.copyfile(os.path.join(os.path.dirname(p), a['data']['file']), d + '/' + a['type'] + '.bin')
                    F.put(d + '/ok.json', dict(assets=add, strings=j['scriptStringBytes'], rest={k: v for k, v in j.items() if k not in ('assets', 'assetCount', 'importedZoneSha256')}))
                shutil.rmtree(q['out'], ignore_errors=True)
                if os.path.exists(small[:-5] + '_n%d.json' % i): os.remove(small[:-5] + '_n%d.json' % i)
            if r.returncode == 3: wait_closed()
            elif r.returncode or not did: raise RuntimeError('the models stopped: ' + (r.stdout + r.stderr)[-1500:])
            todo = [x for x in todo if x[0] not in did]; log('  %d models in one turn, %d left, %.0f s with waiting' % (len(did), len(todo), time.time() - t))

    def linker_build(linker, profile, zone, sidecar, models, build, log=print):
        if len(models) > 3: prefill(linker, profile, zone, sidecar, models, build, log)
        return F.linker_build(linker, profile, zone, sidecar, models, build, log)
    C.linker_build = linker_build


if __name__ == '__main__' and sys.argv[1:2] == ['--run']: sys.exit(run(sys.argv[2]))
