"""Where everything lives, what may run now, and safe file writing. Every other map_port module uses this one.

File-based only: nothing here (or in the package) touches the memory of BO7 or Kronos, and nothing starts the game."""
import hashlib
import json
import os
import shutil
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
GB = 2 ** 30
HOST = 'zm_sat_firefly'
NOWIN = 0x08000000 if os.name == 'nt' else 0


class Stop(Exception):
    """a plain-language reason why the tool does not go on"""


def _proclist():
    """process list without the slow tasklist child, and the switch that keeps Windows from starving windowless jobs"""
    if os.path.dirname(HERE) not in sys.path:
        sys.path.insert(0, os.path.dirname(HERE))
    import bw1_proclist
    return bw1_proclist


def full_speed():
    """Windows runs a job without a window on four slow processors only, a script check then takes a quarter of an hour. This
    gives this process and what it starts all processors, but only while BO7 is closed."""
    import threading
    P = _proclist()
    threading.Thread(target=P.keep_fast, args=(os.getpid(),), kwargs={'out': lambda *a: None}, name='bo7-cores', daemon=True).start()


def _tools():
    t = os.environ.get('BW_TOOLS')
    if not t and getattr(sys, 'frozen', False):       # never the folder an EXE unpacks into: it is deleted with everything in it
        from . import packed
        t = os.path.dirname(packed.script())
    return os.path.abspath(t or os.path.dirname(HERE))


class Env:
    """All folders of one run. Tests give their own (a fake game folder); the owner's PC uses the defaults."""

    def __init__(self, game=None, work=None, tools=None, exports=None, receipts=None, busy=None, approval=None, mod_tools=None, ghosts=None):
        self.tools = os.path.abspath(tools or _tools())
        self.project = os.path.dirname(self.tools)
        self.game = os.path.abspath(game or os.environ.get('BW_GAME') or r'C:\BO7 Kronos')
        self.kronos = os.path.join(self.game, 'cod25', 'kronos')
        self.mods = os.path.join(self.kronos, 'mods')
        self.mods_json = os.path.join(self.kronos, 'mods.json')
        self.work = os.path.abspath(work or os.environ.get('BW_UCE_ROOT') or r'D:\zm_bo7_work\uce_live')
        self.exports = os.path.abspath(exports or r'E:\zm_bo7_propmatch\gw')
        self.receipts = os.path.abspath(receipts or os.path.join(self.project, 'data', 'one_click_receipts'))
        self._busy, self._approval = busy, approval
        self.mod_tools = mod_tools or ('auto' if busy is None else None)       # BO3 Mod Tools (multiplayer map sources); tests give their own or none
        self.ghosts = ghosts or (r'F:\Ghosts_IW6_Exports' if busy is None else None)       # what Husky and Greyhound took out of Call of Duty Ghosts
        self.own_mod = os.path.join(self.mods, 'blackwing_own_maps')
        self.script = os.path.join(self.own_mod, 'scripts', 'zm_blackwing_own_maps.gsc')
        self.gscc = os.path.join(self.own_mod, 'scripts', 'compiled', 'zm_blackwing_own_maps.gscc')
        self.menu = os.path.join(self.mods, 'blackwing_menu', 'lua', 'blackwing_native_modes_post.lua')
        self.loading = os.path.join(self.own_mod, 'lua', 'blackwing_own_maps_post.lua')
        self.minimap = os.path.join(self.own_mod, 'lua', 'blackwing_own_minimap_post.lua')

    # ---- what runs now --------------------------------------------------------------------------------------------
    def busy(self):
        """programs that forbid a build or an install; a failed look counts as busy (fail closed)"""
        if self._busy is not None:
            return list(self._busy())
        got = _proclist().names()
        if not got:
            return ['the process list could not be read']
        out = ' '.join(got)
        names = (('cod25', 'Black Ops 7'), ('kronoslauncher', 'the Kronos launcher'), ('acts.exe', 'the BO7 linker/compiler (acts)'))
        return [shown for n, shown in names if n in out]

    def game_open(self):
        return [b for b in self.busy() if 'acts' not in b]

    def wait_linker(self, log=print, minutes=90, stop=lambda: False):
        """another job (or another agent) uses the BO7 linker: wait for it instead of giving up. BO7 itself is never waited for."""
        end, said = time.time() + 60 * minutes, False
        while True:
            b = self.busy()
            if self.game_open():
                raise Stop('Not now: %s is running. Close it first; nothing was changed.' % ' and '.join(self.game_open()))
            if not b:
                return
            if stop() or time.time() > end:
                raise Stop('Stopped while waiting for another job that uses the BO7 linker. Press the button again later.')
            if not said:
                log('   waiting: another job uses the BO7 linker right now')
                said = True
            time.sleep(3)

    # ---- the owner's approval for offline zone builds ---------------------------------------------------------------
    def approval(self, name):
        """-> (allowed, plain text). Only READS the owner's own file; this tool never writes or extends it."""
        if self._approval is not None:
            return self._approval(name)
        sys.path.insert(0, self.tools)
        try:
            import bw_owner_authorization as A
            ok, d = A.scope_permits(name)
        except Exception as e:  # noqa: BLE001 - any doubt is a no
            return False, 'the approval could not be read (%s)' % e
        if ok:
            return True, 'approved by the owner until %s' % d.get('expires_at')
        return False, str(d.get('why') or 'not approved')

    def child_env(self):
        """for the older tools started as child processes"""
        return dict(os.environ, BW_UCE_ROOT=self.work, PYTHONDONTWRITEBYTECODE='1', PYTHONIOENCODING='utf-8')


# ---- files -----------------------------------------------------------------------------------------------------------
def sha(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for c in iter(lambda: f.read(1 << 22), b''):
            h.update(c)
    return h.hexdigest()


def read(path):
    """text with its line ends kept"""
    with open(path, encoding='utf-8', newline='') as f:
        return f.read()


def write(path, text):
    """whole file or nothing"""
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    tmp = path + '.oneclick.tmp'
    with open(tmp, 'w', encoding='utf-8', newline='') as f:
        f.write(text)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)


def jread(path, default=None):
    try:
        with open(path, encoding='utf-8-sig') as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def jwrite(path, obj, indent=1):
    write(path, json.dumps(obj, indent=indent, ensure_ascii=False) + '\n')


def copy_checked(src, dst):
    """copy one file and prove that the copy is the same; -> SHA-256"""
    os.makedirs(os.path.dirname(os.path.abspath(dst)), exist_ok=True)
    tmp = dst + '.oneclick.tmp'
    shutil.copy2(src, tmp)
    a, b = sha(src), sha(tmp)
    if a != b:
        raise Stop('The copy of %s is not the same as the original. Nothing was put in its place.' % os.path.basename(src))
    os.replace(tmp, dst)
    return a


def free_gb(path):
    d = os.path.splitdrive(os.path.abspath(path))[0] + os.sep
    return shutil.disk_usage(d).free / GB


def stamp():
    return time.strftime('%Y%m%d_%H%M%S')


def now():
    return time.strftime('%Y-%m-%dT%H:%M:%S')


def within(path, root):
    p, r = (os.path.normcase(os.path.realpath(x)) for x in (path, root))
    return p == r or p.startswith(r.rstrip(os.sep) + os.sep)
