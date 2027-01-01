"""bw_job_guard.py: a heavy job stands still while BO7 or its launcher is open.
Why (12-30): the owner's menu crash (+33ad13e, a matter of timing while the menu is built) came 3 times in 4 starts while a picture job used the fast cores, and not in the next start without it.

  py -3.12 -B tools/bw_job_guard.py <program> <args>     starts it, pauses it with everything it started, returns its exit code
  import bw_job_guard; bw_job_guard.start()              the same for the running Python job (a small watcher process does it)
"""
import os, subprocess, sys, time
import psutil
NAMES = ('cod25', 'kronoslauncher', 'bo7.exe'); LOOK = 1.0; QUIET = 15.0


def game_open():
    for p in psutil.process_iter(['name']):
        if any(n in (p.info['name'] or '').lower() for n in NAMES): return True
    return False


def family(root, leave=()):
    try: return [p for p in [root] + root.children(recursive=True) if p.pid not in leave]
    except psutil.NoSuchProcess: return []


def watch(pid, born=None, game=game_open, look=LOOK, quiet=QUIET, say=print):
    """until the job ends; only processes this watcher froze are let go again"""
    me = os.getpid(); held = {}; since = None
    try: root = psutil.Process(pid)
    except psutil.NoSuchProcess: return
    if born is not None and abs(root.create_time() - born) > 1: return
    inside = me in {p.pid for p in family(root)}      # started by the job itself: never freeze the watcher and its console
    leave = {me} | ({p.pid for p in psutil.Process(me).children(recursive=True)} if inside and me != pid else set())
    def go():
        for p in held.values():
            try: p.resume()
            except psutil.Error: pass
        held.clear()
    try:
        while root.is_running() and root.status() != psutil.STATUS_ZOMBIE:
            if game():
                since = None
                if not held: say('BO7 or its launcher is open: the job waits', flush=True)
                for p in family(root, leave):
                    if p.pid in held: continue
                    try: p.suspend(); held[p.pid] = p
                    except psutil.Error: pass
            elif held:
                since = since or time.time()
                if time.time() - since >= quiet: go(); since = None; say('the game is closed: the job goes on', flush=True)
            time.sleep(look)
    except psutil.NoSuchProcess: pass
    finally: go()


def start():
    """one watcher for this process and all it starts"""
    if os.environ.get('BW_JOB_GUARD'): return None
    me = psutil.Process(); os.environ['BW_JOB_GUARD'] = str(me.pid)
    return subprocess.Popen([sys.executable, '-B', os.path.abspath(__file__), '--watch', str(me.pid), repr(me.create_time())], stdin=subprocess.DEVNULL, creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))


if __name__ == '__main__':
    a = sys.argv[1:]
    if not a: sys.exit(__doc__)
    if a[0] == '--watch': watch(int(a[1]), float(a[2])); sys.exit(0)
    if game_open(): print('BO7 or its launcher is open: the job starts after it', flush=True)
    while game_open(): time.sleep(5)
    j = subprocess.Popen(a, env=dict(os.environ, BW_JOB_GUARD='1')); watch(j.pid); sys.exit(j.wait())
