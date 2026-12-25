r"""Kronos Merge Tool, the engine (no window). Somebody sends you a zip, a .7z or a folder: this checks it, then adds
the Kronos mods in it to your game, switches them on, and can take them out again.

    py -3.12 tools\kronos_merge_core.py check  <zip | 7z | folder>        look only, writes nothing into the game
    py -3.12 tools\kronos_merge_core.py add    <zip | 7z | folder> [--yes] add what is clean (--yes = also the "ask" ones)
    py -3.12 tools\kronos_merge_core.py undo   [receipt id]               take the last one (or that one) back out
    py -3.12 tools\kronos_merge_core.py list                              what was added, newest first

Rules it never breaks
  * BO7 or the Kronos launcher running = nothing is written.
  * Nothing that was sent is ever run. Programs (exe, dll ...) are never copied; a mod with one inside is refused.
  * The loader itself (stock_mod_zones, base_fixes, d3dcompiler_47.dll) is never replaced from a file somebody sent.
  * Everything that gets replaced is copied to the backups and checked there first. Nothing is deleted.
  * A mod.ff must pass the same name check the game does (bw_zone_gate), or the mod is refused.
"passes the checks" means the files are in order. It does not mean the mod was played: only a match shows that.
"""
import argparse
import hashlib
import json
import os
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import time
import uuid
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

SCRIPTS = 64                                                                # Kronos places at most 64 scripts
POINTS = 8_100_000                                                          # model points per map that are known to play
ZONES = 14                                                                  # extra zones per map
BIGGEST = 12 << 30                                                          # one archive may unpack to at most 12 GB
FILES = 60_000
PROGRAMS = {'.exe', '.dll', '.sys', '.scr', '.msi', '.com', '.ocx', '.cpl', '.asi', '.drv'}
LEFT_OUT = {'.bat', '.cmd', '.ps1', '.psm1', '.vbs', '.vbe', '.js', '.jse', '.wsf', '.hta', '.lnk', '.url', '.reg', '.py', '.pyw', '.jar',
            '.inf', '.zip', '.7z', '.rar'}
LOADER = {'stock_mod_zones', 'base_fixes'}
DOCS = {'.md', '.txt', '.pdf', '.png', '.jpg', '.jpeg', '.ini', '.json'}
NAME = re.compile(r'^[A-Za-z0-9_][A-Za-z0-9_\-]{0,57}$')
DEVICES = {'con', 'prn', 'aux', 'nul'} | {'%s%d' % (a, i) for a in ('com', 'lpt') for i in range(1, 10)}
ELSEWHERE = [
    ('model', {'.fbx', '.obj', '.cast', '.semodel', '.xmodel_bin', '.xmodel_export', '.gltf', '.glb', '.smd', '.ma', '.blend'},
     'It holds a 3D model. Guns: use Convert in the Blackwing Weapon Tool. Characters: use the Character Maker.'),
    ('sound', {'.wav', '.ogg', '.flac', '.mp3'},
     'It holds loose sounds, not a mod. Added sounds are switched off in your game since the 10 December crash.'),
    ('map', {'.d3dbsp', '.map', '.bsp', '.recipe'}, 'It holds map files. Use the Map Maker.'),
]
NO_WINDOW = getattr(subprocess, 'CREATE_NO_WINDOW', 0)


class Stop(RuntimeError):
    """a plain sentence for the owner"""


# ------------------------------------------------------------------------------------------------ small things
def sha(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for b in iter(lambda: f.read(1 << 22), b''):
            h.update(b)
    return h.hexdigest()


def is_link(p):
    """a symlink, a junction or another reparse point: never followed"""
    try:
        st = os.lstat(p)
    except OSError:
        return False
    return stat.S_ISLNK(st.st_mode) or bool(getattr(st, 'st_file_attributes', 0) & 0x400 and getattr(st, 'st_reparse_tag', 0) in (0xA0000003, 0xA000000C))


def files_of(root):
    """{relative name with /: size} of every normal file; a link inside = Stop"""
    out = {}
    for dp, dn, fn in os.walk(root):
        for d in list(dn):
            if is_link(os.path.join(dp, d)):
                raise Stop('There is a link to another folder inside (%s). That is not allowed in a mod.' % d)
        for f in fn:
            p = os.path.join(dp, f)
            if is_link(p):
                raise Stop('There is a link to another file inside (%s). That is not allowed in a mod.' % f)
            out[os.path.relpath(p, root).replace('\\', '/')] = os.path.getsize(p)
    return out


def bad_member(name):
    """why this name may not come out of an archive, or None"""
    n = name.replace('\\', '/')
    if n.startswith('/') or re.match(r'^[A-Za-z]:', n):
        return 'a full path'
    parts = [p for p in n.split('/') if p not in ('', '.')]
    if '..' in parts:
        return 'a path that leaves its folder'
    for p in parts:
        if ':' in p or any(ord(c) < 32 for c in p) or p != p.rstrip(' .') or p.split('.')[0].lower() in DEVICES:
            return 'a name Windows does not allow'
    return None


def folder_name(text):
    s = re.sub(r'[^A-Za-z0-9_\-]+', '_', text).strip('_-')
    return s[:58] or 'sent_mod'


def read_json(path):
    with open(path, encoding='utf-8-sig') as f:
        return json.load(f)


def read_bytes(path):
    with open(path, 'rb') as f:
        return f.read()


def write_atomic(path, data):
    t = path + '.bw_%s.tmp' % uuid.uuid4().hex[:8]
    with open(t, 'wb') as f:
        f.write(data)
        f.flush()
        os.fsync(f.fileno())
    os.replace(t, path)


_ID = re.compile(r'\d{8}_\d{6}_[0-9a-f]{4}$')


def new_id(keep):
    """a receipt number that sorts after every one already in <keep>, also when two are made in the same second (undo goes by this order)"""
    now = time.strftime('%Y%m%d_%H%M%S')
    while True:
        try:
            last = max((d for d in os.listdir(keep) if _ID.match(d)), default='')
        except OSError:
            last = ''
        if last[:15] < now:
            return '%s_%04x' % (now, uuid.uuid4().int & 0x0fff)
        if last[16:] != 'ffff':                                             # same second, or the clock was set back: one more than the newest
            return '%s_%04x' % (last[:15], int(last[16:], 16) + 1)
        time.sleep(0.2)
        now = max(now, time.strftime('%Y%m%d_%H%M%S'))


def mb(n):
    return '%.1f GB' % (n / 2 ** 30) if n >= 2 ** 30 else '%d MB' % round(n / 2 ** 20) if n >= 2 ** 20 else '%d KB' % max(1, round(n / 1024))


def many(n, one, more=None):
    return '%s %s' % (format(n, ','), one if n == 1 else more or one + 's')


def game_open():
    """'' when nothing of the game runs, else its name. Cannot tell = counts as running."""
    if os.name != 'nt':
        return ''
    try:
        out = subprocess.run(['tasklist', '/FO', 'CSV', '/NH'], capture_output=True, text=True, timeout=30, creationflags=NO_WINDOW).stdout.lower()
    except (OSError, subprocess.SubprocessError):
        return 'BO7 (could not check)'
    if '"' not in out:
        return 'BO7 (could not check)'
    if '"cod25' in out or '"cod.exe' in out:
        return 'BO7'
    return 'the Kronos launcher' if '"kronoslauncher' in out else ''


# ------------------------------------------------------------------------------------------------ the game folder
class Game:
    """one Kronos install. root = the folder that holds cod25. running() can be replaced (tests)."""

    def __init__(self, root=None, backups=None, running=None):
        if root is None:
            import bw_paths
            root = bw_paths.kronos_root()
        self.root = os.path.abspath(root)
        self.c25 = os.path.join(self.root, 'cod25')
        self.kronos = os.path.join(self.c25, 'kronos')
        self.mods = os.path.join(self.kronos, 'mods')
        self.json = os.path.join(self.kronos, 'mods.json')
        if backups is None:
            import bw_paths
            backups = bw_paths.backups()
        self.keep = os.path.join(backups, 'kronos_merge')
        self.running = running or game_open

    def ready(self):
        if not os.path.isdir(self.mods):
            raise Stop('No Kronos mods folder at %s. Set your game folder first.' % self.mods)

    def closed(self):
        r = self.running()
        if r:
            raise Stop('Close %s first. Nothing was changed.' % r)

    # -- mods.json: {"enabled": {folder: true/false}}; a folder that is not in it counts as ON (Kronos's rule)
    def switches(self):
        try:
            with open(self.json, 'rb') as f:
                j = json.loads(f.read().decode('utf-8-sig'))
        except FileNotFoundError:
            return {}
        except (OSError, ValueError) as e:
            raise Stop('mods.json cannot be read (%s). Nothing was changed.' % e)
        e = j.get('enabled') if isinstance(j, dict) else None
        if e is None:
            return {}
        if not isinstance(e, dict):
            raise Stop('mods.json does not look like a Kronos list. Nothing was changed.')
        return e

    def on(self, folder, sw=None):
        sw = self.switches() if sw is None else sw
        return bool(sw.get(folder, True))

    def switch(self, want):
        """want = {folder: True | False | None (= take the line out)}. Keeps the file's own style. -> {folder: what it was}"""
        self.closed()
        raw = read_bytes(self.json) if os.path.isfile(self.json) else b'{\r\n    "enabled": {}\r\n}\r\n'
        bom = raw.startswith(b'\xef\xbb\xbf')
        try:
            j = json.loads(raw.decode('utf-8-sig'))
        except ValueError as e:
            raise Stop('mods.json cannot be read (%s). Nothing was changed.' % e)
        if not isinstance(j, dict) or not isinstance(j.setdefault('enabled', {}), dict):
            raise Stop('mods.json does not look like a Kronos list. Nothing was changed.')
        e, was = j['enabled'], {}
        for k, v in want.items():
            was[k] = e.get(k)
            if v is None:
                e.pop(k, None)
            else:
                e[k] = bool(v)
        if all(was[k] == want[k] for k in want):
            return was
        t = json.dumps(j, indent=4, ensure_ascii=False)
        if b'\r\n' in raw:
            t = t.replace('\n', '\r\n')
        t = t.encode('utf-8') + re.search(rb'[\r\n]*$', raw).group(0)
        if os.path.isfile(self.json):
            os.makedirs(self.keep, exist_ok=True)
            shutil.copy2(self.json, os.path.join(self.keep, 'mods.json.%s_%s' % (time.strftime('%Y%m%d_%H%M%S'), uuid.uuid4().hex[:4])))
        write_atomic(self.json, (b'\xef\xbb\xbf' if bom else b'') + t)
        return was

    def folders(self):
        return sorted(d for d in os.listdir(self.mods) if os.path.isdir(os.path.join(self.mods, d))) if os.path.isdir(self.mods) else []

    def facts(self, folder):
        return mod_facts(os.path.join(self.mods, folder), folder)

    def zone_link(self, folder):
        """cod25\\kmod_<folder>.ff when it is the same file as the mod's mod.ff (Stock Mod Zones hard-links them)"""
        a, b = os.path.join(self.mods, folder, 'mod.ff'), os.path.join(self.c25, 'kmod_%s.ff' % folder)
        try:
            return b if os.path.samefile(a, b) else None
        except OSError:
            return None


# ------------------------------------------------------------------------------------------------ what a mod is
def script_names(names):
    """the scripts Kronos places from a list of file names: scripts\\x.gsc, or scripts\\compiled\\x.gscc without a source"""
    out = set()
    for n in names:
        p = n.lower().split('/')
        if len(p) >= 2 and p[0] == 'scripts' and p[-1].endswith(('.gsc', '.gscc', '.csc', '.cscc')):
            mid = [x for x in p[1:-1] if x != 'compiled']
            out.add('/'.join(mid + [os.path.splitext(p[-1])[0]]))
    return out


def points(folder):
    """model points of a mod's zone (bw_models.json), 0 = has no zone, None = has a zone but nobody wrote them down"""
    if not os.path.isfile(os.path.join(folder, 'mod.ff')):
        return 0
    try:
        v = [m.get('verts') for m in read_json(os.path.join(folder, 'bw_models.json')).get('models', [])]
        return sum(v) if v and all(isinstance(x, (int, float)) for x in v) else None
    except (OSError, ValueError, AttributeError, TypeError):
        return None


def mod_facts(folder, name):
    f = {'folder': name, 'path': folder, 'name': name, 'author': '', 'version': '', 'about': '', 'requires': [], 'maps': [], 'problem': None}
    try:
        j = read_json(os.path.join(folder, 'mod.json'))
        if not isinstance(j, dict):
            raise ValueError('not a list of settings')
        f.update(name=str(j.get('name') or name)[:80], author=str(j.get('author') or '')[:80], version=str(j.get('version') or '')[:24],
                 about=str(j.get('description') or '')[:600], type=str(j.get('type') or ''))
        f['requires'] = [str(x) for x in j.get('requires') or [] if isinstance(x, str)] if isinstance(j.get('requires') or [], list) else []
        f['maps'] = [str(x) for x in j.get('zone_maps') or [] if isinstance(x, str)] if isinstance(j.get('zone_maps') or [], list) else []
        f['own_map'] = bool(j.get('own_map') or j.get('type') == 'map')
    except (OSError, ValueError) as e:
        f['problem'] = 'its mod.json cannot be read (%s)' % (e if isinstance(e, ValueError) else type(e).__name__)
    names = files_of(folder)
    f['files'], f['bytes'] = names, sum(names.values())
    f['scripts'] = script_names(names)
    f['lua'] = {n.lower() for n in names if n.lower().startswith('lua/') and n.lower().endswith('.lua')}
    f['images'] = {n.lower() for n in names if n.lower().startswith('images/')}
    f['zone'] = names.get('mod.ff', 0)
    f['points'] = points(folder)
    return f


def says(f):
    """what is in it, in words"""
    p = []
    if f['scripts']:
        p.append(many(len(f['scripts']), 'game script'))
    if f['lua']:
        p.append(many(len(f['lua']), 'menu script'))
    if f['zone']:
        p.append('models (%s%s)' % (mb(f['zone']), ', %s points' % format(f['points'], ',') if f['points'] else ''))
    if f['images']:
        p.append(many(len(f['images']), 'picture'))
    return ', '.join(p) or 'only text files'


# ------------------------------------------------------------------------------------------------ opening what was sent
def work_root(need=0):
    """a folder for unpacking, on the disk with the most room of: the temp disk, the backups disk"""
    c = [tempfile.gettempdir()]
    try:
        import bw_paths
        c.append(bw_paths.backups())
    except Exception:  # noqa: BLE001 - the temp folder is enough
        pass
    best, room = None, -1
    for d in c:
        try:
            os.makedirs(d, exist_ok=True)
            r = shutil.disk_usage(d).free
        except OSError:
            continue
        if r > room:
            best, room = d, r
    if best is None or room < need + (500 << 20):
        raise Stop('Not enough room to unpack it: %s needed, %s free.' % (mb(need + (500 << 20)), mb(max(room, 0))))
    return os.path.join(best, 'bw_merge_inbox')


def tar_exe():
    p = os.path.join(os.environ.get('SystemRoot', r'C:\Windows'), 'System32', 'tar.exe')
    if not os.path.isfile(p):
        raise Stop('Windows cannot open this kind of archive here. Ask for a .zip.')
    return p


def _zip_out(src, to, log):
    with zipfile.ZipFile(src) as z:
        rows = z.infolist()
        size = sum(i.file_size for i in rows)
        if len(rows) > FILES or size > BIGGEST:
            raise Stop('This zip is too big to be a mod (%s, %s).' % (many(len(rows), 'file'), mb(size)))
        seen = set()
        for i in rows:
            why = bad_member(i.filename)
            if why:
                raise Stop('Refused: the zip holds %s (%s).' % (why, i.filename[:80]))
            if stat.S_ISLNK(i.external_attr >> 16):
                raise Stop('Refused: the zip holds a link (%s).' % i.filename[:80])
            if i.flag_bits & 1:
                raise Stop('This zip has a password. Unpack it yourself and drop the folder here.')
            k = i.filename.replace('\\', '/').lower().rstrip('/')
            if k in seen and not i.is_dir():
                raise Stop('Refused: the zip holds the same file twice (%s).' % i.filename[:80])
            seen.add(k)
        if shutil.disk_usage(to).free < size + (300 << 20):
            raise Stop('Not enough room to unpack it (%s needed).' % mb(size))
        done = 0
        for i in rows:
            p = os.path.join(to, *[x for x in i.filename.replace('\\', '/').split('/') if x not in ('', '.')])
            if i.is_dir() or i.filename.endswith(('/', '\\')):
                os.makedirs(p, exist_ok=True)
                continue
            os.makedirs(os.path.dirname(p), exist_ok=True)
            left = i.file_size
            with z.open(i) as a, open(p, 'xb') as b:                        # a wrong checksum raises BadZipFile here
                for blk in iter(lambda: a.read(1 << 20), b''):
                    left -= len(blk)
                    if left < 0:
                        raise Stop('Refused: a file is bigger than the zip says (%s).' % i.filename[:80])
                    b.write(blk)
            done += i.file_size
            log(done / size if size else 1)


def _tar_out(src, to, log):
    t = tar_exe()

    def run(*a, wait=900):
        r = subprocess.run([t, *a], capture_output=True, timeout=wait, creationflags=NO_WINDOW, stdin=subprocess.DEVNULL)
        if r.returncode:
            raise Stop('The archive cannot be opened: %s' % (r.stderr.decode('utf-8', 'replace').strip()[-200:] or 'it is damaged'))
        return r.stdout.decode('utf-8', 'replace')
    names = [x for x in run('-tf', src).splitlines() if x.strip()]
    lines = [x for x in run('-tvf', src).splitlines() if x.strip()]
    size = 0
    for x in lines:
        if x[0] not in '-d':
            raise Stop('Refused: the archive holds a link or a special file.')
        m = re.match(r'^\S+\s+\d+\s+\S+\s+\S+\s+(\d+)\s', x)
        size += int(m.group(1)) if m else 0
    if len(names) > FILES or size > BIGGEST:
        raise Stop('This archive is too big to be a mod (%s, %s).' % (many(len(names), 'file'), mb(size)))
    for n in names:
        why = bad_member(n.rstrip('/'))
        if why:
            raise Stop('Refused: the archive holds %s (%s).' % (why, n[:80]))
    if shutil.disk_usage(to).free < size + (300 << 20):
        raise Stop('Not enough room to unpack it (%s needed).' % mb(size))
    log(-1)
    run('-xf', os.path.abspath(src), '-C', to)


def open_sent(src, where=None, progress=None):
    """zip, 7z, rar, tar or a folder -> a fresh private folder with a copy of it. What was sent is never changed."""
    log = progress or (lambda x: None)
    src = os.path.abspath(src)
    if not os.path.exists(src):
        raise Stop('That file is not there any more: ' + src)
    low = src.lower()
    if os.path.isdir(src):
        names = files_of(src)
        size = sum(names.values())
        if len(names) > FILES or size > BIGGEST:
            raise Stop('This folder is too big to be a mod (%s, %s).' % (many(len(names), 'file'), mb(size)))
    else:
        size = os.path.getsize(src)
    base = where or work_root(size * 2)
    to = os.path.join(base, time.strftime('%Y%m%d_%H%M%S_') + uuid.uuid4().hex[:6])
    os.makedirs(to)
    if os.path.isdir(src):
        shutil.copytree(src, os.path.join(to, os.path.basename(src)))
    elif zipfile.is_zipfile(src) and not low.endswith(('.7z', '.rar')):
        try:
            _zip_out(src, to, log)
        except (zipfile.BadZipFile, NotImplementedError, EOFError, RuntimeError) as e:
            if isinstance(e, Stop):
                raise
            raise Stop('The zip is damaged: %s. Ask for it again.' % str(e)[:120])
    elif low.endswith(('.7z', '.rar', '.tar', '.tgz', '.tar.gz', '.zip')):
        _tar_out(src, to, log)
    else:
        raise Stop('This is not a zip, a .7z or a folder. Drop what they sent you, or the folder it is in.')
    files_of(to)                                                            # any link = Stop
    log(1)
    return to


# ------------------------------------------------------------------------------------------------ looking at it
def find_mods(root, label=''):
    """[(path, target folder name)]: every folder with a mod.json, not one inside another"""
    out = []

    def walk(d, depth):
        try:
            names = sorted(os.listdir(d))
        except OSError:
            return
        if any(n.lower() == 'mod.json' for n in names):
            top = os.path.normcase(d) == os.path.normcase(root)
            out.append((d, folder_name(label if top else os.path.basename(d))))
            return
        if depth < 8:
            for n in names:
                p = os.path.join(d, n)
                if os.path.isdir(p):
                    walk(p, depth + 1)
    walk(root, 0)
    return out


def ext(n):
    return os.path.splitext(n)[1].lower()


def version(t):
    return tuple(int(x) for x in re.findall(r'\d+', t or '')[:4])


def look(folder, game, label=''):
    """what was sent -> {'mods': [...], 'notes': [...], 'elsewhere': [...]}. Reads only."""
    game.ready()
    found = find_mods(folder, label)
    r = {'mods': [], 'notes': [], 'elsewhere': [], 'folder': folder}
    inside = tuple(os.path.normcase(p) + os.sep for p, _n in found)
    loose = [n for n in files_of(folder) if not os.path.normcase(os.path.join(folder, n.replace('/', os.sep))).startswith(inside)] if inside else list(files_of(folder))
    prog = [n for n in loose if ext(n) in PROGRAMS]
    if prog:
        r['notes'].append('Left out, never copied or run: ' + ', '.join(sorted({os.path.basename(n) for n in prog}))[:200])
    late = [n for n in loose if ext(n) in LEFT_OUT and ext(n) not in ('.zip', '.7z', '.rar')]
    if late:
        r['notes'].append('Install scripts left out, never run: ' + ', '.join(sorted({os.path.basename(n) for n in late}))[:200])
    packed = [n for n in loose if ext(n) in ('.zip', '.7z', '.rar')]
    if packed:
        r['notes'].append('There is an archive inside (%s). Unpack it and drop that one.' % ', '.join(os.path.basename(n) for n in packed[:4]))
    code = [n for n in loose if ext(n) in ('.gsc', '.gscc', '.lua', '.ff')]
    if code:
        r['notes'].append('Not part of a mod (no mod.json next to it), so not added: ' + ', '.join(os.path.basename(n) for n in code[:6]) + (' and more' if len(code) > 6 else ''))
    for kind, exts, text in ELSEWHERE:
        n = sum(1 for x in loose if ext(x) in exts)
        if n:
            r['elsewhere'].append((kind, n, text))
    # what is in the game now
    sw = game.switches()
    live = {}
    for d in game.folders():
        try:
            live[d.lower()] = game.facts(d)
        except (Stop, OSError):
            r['notes'].append('Your installed mod %s could not be read, so it was not compared.' % d)
    own = custom_scripts(game)
    seen = {}
    for p, name in found:
        m = judge(p, name, game, sw, live, own, seen)
        r['mods'].append(m)
        if m['verdict'] != 'no':
            seen[m['folder'].lower()] = m
    together(r['mods'], game, sw, live, own)
    order = {'ok': 0, 'ask': 1, 'have': 2, 'no': 3}
    r['mods'].sort(key=lambda m: (order[m['verdict']], m['name'].lower()))
    return r


def custom_scripts(game):
    d = os.path.join(game.kronos, 'custom_scripts')
    try:
        return script_names('scripts/' + n for n in files_of(d)) if os.path.isdir(d) else set()
    except Stop:
        return set()


def judge(path, name, game, sw, live, own, seen):
    """one mod. verdict: ok (clean) / ask (works, but something changes) / have (the same is in already) / no"""
    m = mod_facts(path, name)
    m.update(verdict='ok', no=[], ask=[], tell=[], skip=[], old=None, turn_on=[])
    if m['problem']:
        m['no'].append('It cannot be used: ' + m['problem'] + '.')
    if not NAME.match(name) or name.lower() in DEVICES:
        m['no'].append('Its folder name (%s) is not one Kronos can use.' % name)
    if name.lower() in LOADER or name.lower().startswith('stock_mod_zones') or name.lower().startswith('kmod_'):
        m['no'].append('This is the loader that all your mods need. It is never replaced from a file somebody sent. Get it from its maker.')
    prog = [n for n in m['files'] if ext(n) in PROGRAMS]
    if prog:
        m['no'].append('There is a program inside (%s). Ask for a version without it.' % ', '.join(os.path.basename(n) for n in prog[:3]))
    m['skip'] = sorted(n for n in m['files'] if ext(n) in LEFT_OUT or re.search(r'\.(bak|tmp|orig)(_|$)', n.lower()))
    if m['skip']:
        m['tell'].append('Left out: %s that a mod does not need.' % many(len(m['skip']), 'file'))
    # a compiled script next to its source: Kronos makes it again from the source, so the sent one is not used
    src = {os.path.splitext(n)[0].lower() for n in m['files'] if ext(n) == '.gsc'}
    comp = [n for n in m['files'] if ext(n) == '.gscc' and '/compiled/' in '/' + n.lower()]
    with_src = [n for n in comp if re.sub(r'(^|/)compiled/', r'\1', os.path.splitext(n)[0].lower()) in src]
    m['skip'] += with_src
    blind = [n for n in m['files'] if ext(n) == '.gscc' and n not in with_src]
    if blind:
        m['ask'].append('%s in it cannot be read (compiled, no source). Only add it if you trust who sent it.' % many(len(blind), 'script').capitalize())
    useful = [n for n in m['files'] if n not in m['skip'] and ext(n) not in DOCS] or m['images'] or m['zone']
    if not useful and not m['no']:
        m['no'].append('There is nothing in it to add, only text files.')
    if m['zone'] and not m['no']:
        import bw_zone_gate as ZG
        z = ZG.check(os.path.join(path, 'mod.ff'), name)
        if not z['ok']:
            inner = z.get('internal') or ''
            m['no'].append('Its model file is made for another folder name (%s). Ask for one made as "%s".' % (inner[5:] if inner.startswith('kmod_') else inner, name)
                           if inner and inner != z['zone'] else 'Its model file is damaged or not a BO7 file.')
        else:
            try:                                                            # read it to its end the way BO7 does
                import bw_pack_check
                w = bw_pack_check.words(os.path.join(path, 'mod.ff'))
            except ImportError:
                w = ''
            if w:
                m['ask'].append(w)
    for q in m['requires']:
        f = live.get(q.lower())
        if q.lower() == name.lower():
            continue
        if not f and q.lower() not in seen:
            m['no' if q.lower() in LOADER else 'ask'].append('It needs the mod "%s", which you do not have.' % q)
        elif f and not game.on(f['folder'], sw):
            m['turn_on'].append(f['folder'])
            m['tell'].append('It needs "%s", so that gets switched on too.' % f['name'])
    # the same folder is in already
    old = live.get(name.lower())
    if old:
        m['old'], m['folder'] = old, old['folder']
        new = {n for n in m['files'] if n not in m['skip']}
        base = {n for n in old['files'] if not n.lower().startswith('scripts/compiled/')}
        mine = {n for n in new if not n.lower().startswith('scripts/compiled/')}
        diff = [n for n in mine & base if m['files'][n] != old['files'][n] or sha(os.path.join(path, n)) != sha(os.path.join(old['path'], n))]
        lost, more = base - mine, mine - base
        m['change'] = {'changed': sorted(diff), 'gone': sorted(lost), 'new': sorted(more)}
        if not diff and not more:
            m['verdict'] = 'have'
            m['tell'] = ['You have exactly this one already%s.' % ('' if game.on(old['folder'], sw) else ', but it is switched off')]
            return m if not m['no'] else dict(m, verdict='no')
        a, b = version(m['version']), version(old['version'])
        newest = lambda f, ns: max([os.path.getmtime(os.path.join(f['path'], n)) for n in ns] or [0])  # noqa: E731
        if a and b and a < b:
            m['ask'].append('Yours is NEWER (%s, this one is %s). Adding it puts the older one in.' % (old['version'], m['version']))
        elif a == b and newest(old, base) > newest(m, mine) + 120:
            m['ask'].append('Yours was changed later than this one (%s). Your own changes would be replaced.' % time.strftime('%d %B', time.localtime(newest(old, base))))
        if len(lost) > 5:
            m['ask'].append('%d files of yours are NOT in this one and would go away with it.' % len(lost))
        m['ask'].append('It replaces the one you have (%s new or changed). The old one is kept, so you can go back.' % many(len(diff) + len(more), 'file'))
        if not game.on(old['folder'], sw):
            m['tell'].append('Yours is switched off now. It gets switched on.')
    # the same script or menu file in another mod that is on
    rest = [(k, f, 'Your mod') for k, f in live.items() if k not in seen and game.on(f['folder'], sw)] + [(k, f, 'The other mod in here,') for k, f in seen.items()]
    for key, f, whose in rest:
        if key == name.lower():
            if whose != 'Your mod':
                m['no'].append('This package holds the same mod twice.')
            continue
        s = sorted(m['scripts'] & f['scripts'])
        if s:
            m['ask'].append(whose + ' "%s" has a script with the same name (%s). Only one of them can work.' % (f['name'], ', '.join(s[:3])))
        l_ = sorted(m['lua'] & f['lua'])
        if l_:
            m['ask'].append(whose + ' "%s" has a menu file with the same name (%s).' % (f['name'], ', '.join(os.path.basename(x) for x in l_[:3])))
    s = sorted(m['scripts'] & own)
    if s:
        m['ask'].append('You have a script with the same name in custom_scripts (%s). Only one of them can work.' % ', '.join(s[:3]))
    if m.get('own_map'):
        m['ask'].append('This is a whole map. Two of these on the same BO7 map crash at the match start, so keep only one on.')
    if m['zone'] and m['points'] is None:
        m['tell'].append('How heavy its models are is not written in it, so the model limit could not be checked.')
    m['verdict'] = 'no' if m['no'] else 'ask' if m['ask'] else 'ok'
    return m


def load_after(add, game, sw=None, live=None, own=None):
    """the limits when these mods are on: {'scripts': n, 'maps': {map: (points, zones)}}"""
    sw = game.switches() if sw is None else sw
    own = custom_scripts(game) if own is None else own
    if live is None:
        live = {d.lower(): game.facts(d) for d in game.folders()}
    use = {k: f for k, f in live.items() if game.on(f['folder'], sw)}
    for m in add:
        for t in m.get('turn_on', ()):
            if t.lower() in live:
                use[t.lower()] = live[t.lower()]
        use[m['folder'].lower()] = m
    scripts = set(own)
    maps = {}
    for f in use.values():
        scripts |= {f['folder'].lower() + ':' + s for s in f['scripts']}
        for k in (f['maps'] or ['every map']) if f['zone'] else []:
            a, b = maps.get(k, (0, 0))
            maps[k] = (a + (f['points'] or 0), b + 1)
    every = maps.pop('every map', None)
    if every:
        maps = {k: (a + every[0], b + every[1]) for k, (a, b) in maps.items()} or {'every map': every}
    return {'scripts': len(scripts), 'maps': maps}


def together(mods, game, sw, live, own):
    """the limits, judged with the mods in the order they would be added"""
    now = load_after([], game, sw, live, own)
    got = []
    for m in mods:
        if m['verdict'] not in ('ok', 'ask'):
            continue
        a = load_after(got + [m], game, sw, live, own)
        bad = []
        if a['scripts'] > SCRIPTS and a['scripts'] > now['scripts']:
            bad.append('With it you have %d scripts on. Kronos takes %d, so some would not run. Switch another mod off first.' % (a['scripts'], SCRIPTS))
        for k, (p, z) in sorted(a['maps'].items()):
            p0, z0 = now['maps'].get(k, (0, 0))
            if p > POINTS and p > p0:
                bad.append('Too many models on %s: %s points, %s is the most that is known to work.' % (k, format(p, ','), format(POINTS, ',')))
            if z > ZONES and z > z0:
                bad.append('Too many model packs on %s: %d, the most is %d.' % (k, z, ZONES))
        if bad:
            m['no'] += bad[:3]
            m['verdict'] = 'no'
        else:
            got.append(m)
    return got


# ------------------------------------------------------------------------------------------------ adding
def _copy(a, b):
    os.makedirs(os.path.dirname(b), exist_ok=True)
    shutil.copyfile(a, b)
    if sha(a) != sha(b):
        raise Stop('A copy went wrong (%s). Nothing is switched on.' % os.path.basename(b))


def _over(a, b):
    """write a's bytes into the file b without making a new file: a hard link (kmod_*.ff) keeps pointing at it"""
    with open(a, 'rb') as f, open(b, 'r+b') as g:
        for blk in iter(lambda: f.read(1 << 22), b''):
            g.write(blk)
        g.truncate()
        g.flush()
        os.fsync(g.fileno())
    if sha(a) != sha(b):
        raise Stop('A copy went wrong (%s).' % os.path.basename(b))


def put_folder(src, names, to, linked):
    """make the folder `to` hold exactly `names` from src. Files that go away are moved to `to`'s backup by the caller first."""
    fresh = time.time()
    for n in names:
        a, b = os.path.join(src, n), os.path.join(to, n)
        if n == 'mod.ff' and linked and os.path.isfile(b):
            _over(a, b)
            continue
        t = b + '.bw_new'
        _copy(a, t)
        os.replace(t, b)
        if ext(n) in ('.gsc', '.csc'):
            os.utime(b, (fresh, fresh))                                     # newer than any old compiled copy, so Kronos compiles it again


def add(mods, game, sent='', log=print, on=True, by=''):
    """put these judged mods in (each verdict ok or ask). All or nothing. -> the receipt"""
    game.ready()
    game.closed()
    mods = [m for m in mods if m['verdict'] in ('ok', 'ask')]
    if not mods:
        raise Stop('There is nothing to add.')
    limits = [dict(m, no=[], verdict='ok') for m in mods]
    together(limits, game, game.switches(), {d.lower(): game.facts(d) for d in game.folders()}, custom_scripts(game))
    for m in limits:
        if m['no']:
            raise Stop('%s: %s' % (m['name'], m['no'][0]))
    size = sum(m['bytes'] for m in mods)
    if shutil.disk_usage(game.mods).free < size + (300 << 20):
        raise Stop("Not enough room on the game's drive: %s needed." % mb(size + (300 << 20)))
    old = sum(m['old']['bytes'] for m in mods if m['old'])
    os.makedirs(game.keep, exist_ok=True)
    if shutil.disk_usage(game.keep).free < old + (100 << 20):
        raise Stop('Not enough room to keep a copy of the old one: %s needed.' % mb(old))
    rid = new_id(game.keep)
    box = os.path.join(game.keep, rid)
    os.makedirs(box)
    rec = {'format': 'blackwing_kronos_merge/1', 'id': rid, 'when': time.strftime('%Y-%m-%d %H:%M:%S'), 'sent': os.path.basename(sent.rstrip('\\/')), 'state': 'started',
           'mods': [], 'switched': {}, 'by': by}
    path = os.path.join(box, 'receipt.json')

    def save():
        write_atomic(path, json.dumps(rec, indent=1, ensure_ascii=False).encode('utf-8'))
    save()
    try:
        for m in mods:                                                      # 1. keep the old ones, checked
            row = {'folder': m['folder'], 'name': m['name'], 'version': m['version'], 'author': m['author'], 'update': bool(m['old']), 'done': False}
            if m['old']:
                log('Keeping a copy of the old ' + m['folder'])
                for n in m['old']['files']:
                    _copy(os.path.join(m['old']['path'], n), os.path.join(box, 'before', m['folder'], n))
            rec['mods'].append(row)
        save()
        game.closed()
        for m, row in zip(mods, rec['mods']):                               # 2. the new ones
            to = os.path.join(game.mods, m['folder'])
            names = [n for n in m['files'] if n not in m['skip']]
            row['started'] = True
            save()
            if m['old']:
                log('Updating ' + m['name'])
                for n in m['old']['files']:
                    if n not in names:                                      # the copy in the backup is checked already
                        os.remove(os.path.join(to, n))
                put_folder(m['path'], names, to, bool(game.zone_link(m['folder'])))
            else:
                if os.path.lexists(to):
                    raise Stop('There is a folder %s now that was not there before. Check again.' % m['folder'])
                log('Adding ' + m['name'])
                game.switch({m['folder']: False})                           # off until every file is in
                rec['switched'].setdefault(m['folder'], None)
                put_folder(m['path'], names, to, False)
            row['files'] = {n: sha(os.path.join(to, n)) for n in names}
            row['done'] = True
            save()
        want = {m['folder']: bool(on) for m in mods}
        if on:
            want.update({t: True for m in mods for t in m['turn_on']})
        for k, v in game.switch(want).items():                              # 3. on, all at once
            rec['switched'].setdefault(k, v)
        rec['state'] = 'in'
        save()
    except BaseException as e:
        log('Something went wrong. Putting everything back.')
        rec['error'] = str(e)[:300]
        try:
            _back(rec, box, game, log, check=False)
            rec['state'] = 'put back'
            save()
        except Exception as e2:  # noqa: BLE001
            rec['state'] = 'broken'
            save()
            raise Stop('Adding failed (%s) and putting it back failed too (%s). Your old files are safe in %s' % (e, e2, box))
        if isinstance(e, (Stop, KeyboardInterrupt)):
            raise
        raise Stop('Adding failed: %s. Everything is back as it was.' % e)
    log('Done.')
    return rec


# ------------------------------------------------------------------------------------------------ taking it back
def receipts(game, all_=True):
    """newest first. all_=False leaves out what another tool added through this module (it has its own undo)"""
    out = []
    if os.path.isdir(game.keep):
        for d in os.listdir(game.keep):
            try:
                r = read_json(os.path.join(game.keep, d, 'receipt.json'))
                if r.get('format') == 'blackwing_kronos_merge/1':
                    out.append(r)
            except (OSError, ValueError, AttributeError):
                continue
    return sorted((r for r in out if all_ or not r.get('by')), key=lambda r: r['id'], reverse=True)


def _back(rec, box, game, log, check=True):
    stamp = uuid.uuid4().hex[:4]
    for row in reversed(rec['mods']):
        if not row.get('started'):
            continue
        to = os.path.join(game.mods, row['folder'])
        kept = os.path.join(box, 'before', row['folder'])
        if os.path.isdir(to) and check:                                     # what is there now goes to the backups too
            now = files_of(to)
            for n in now:
                _copy(os.path.join(to, n), os.path.join(box, 'after_' + stamp, row['folder'], n))
        if row['update']:
            log('Putting the old %s back' % row['folder'])
            names = list(files_of(kept))
            for n in files_of(to) if os.path.isdir(to) else ():
                if n not in names:
                    if not check:
                        _copy(os.path.join(to, n), os.path.join(box, 'failed_' + stamp, row['folder'], n))
                    os.remove(os.path.join(to, n))
            # the old compiled scripts are left out: Kronos makes them again from the source that is put back
            src = {os.path.splitext(os.path.basename(n))[0].lower() for n in names if ext(n) == '.gsc'}
            use = [n for n in names if not (ext(n) == '.gscc' and os.path.splitext(os.path.basename(n))[0].lower() in src)]
            for n in names:
                if n not in use and os.path.isfile(os.path.join(to, n)):
                    os.remove(os.path.join(to, n))
            put_folder(kept, use, to, bool(game.zone_link(row['folder'])))
        elif os.path.isdir(to):
            log('Taking %s out' % row['folder'])
            shutil.move(to, os.path.join(box, 'removed_' + stamp, row['folder']))
    if rec['switched']:
        game.switch(dict(rec['switched']))


def undo(game, rid=None, log=print):
    """take one merge back out: what it replaced comes back, what it switched goes back"""
    game.ready()
    game.closed()
    rows = [r for r in receipts(game) if r['state'] == 'in']
    r = next((x for x in rows if (rid is None and not x.get('by')) or rid == x['id']), None)
    if not r:
        raise Stop('There is nothing to undo.')
    mine = {m['folder'].lower() for m in r['mods']}
    later = [x for x in rows if x['id'] > r['id'] and mine & {m['folder'].lower() for m in x['mods']}]
    if later:
        raise Stop('A later one changed the same mod. Undo that one first (%s).' % later[-1]['sent'])
    box = os.path.join(game.keep, r['id'])
    _back(r, box, game, log)
    r['state'], r['undone'] = 'undone', time.strftime('%Y-%m-%d %H:%M:%S')
    write_atomic(os.path.join(box, 'receipt.json'), json.dumps(r, indent=1, ensure_ascii=False).encode('utf-8'))
    log('Done.')
    return r


def tidy(folder):
    """throw away one unpacked copy that open_sent made (nothing else)"""
    p = os.path.abspath(folder)
    if os.path.basename(os.path.dirname(p)) == 'bw_merge_inbox' and re.match(r'^\d{8}_\d{6}_[0-9a-f]{6}$', os.path.basename(p)):
        shutil.rmtree(p, ignore_errors=True)


def label_of(src):
    b = os.path.basename(os.path.abspath(src))
    return re.sub(r'\.(zip|7z|rar|tar|tgz|tar\.gz)$', '', b, flags=re.I) if os.path.isfile(src) else b


def check(src, game, where=None, progress=None):
    """open + look. -> the report of look()"""
    game.ready()
    r = look(open_sent(src, where, progress), game, label_of(src))
    r['sent'] = os.path.abspath(src)
    return r


# ------------------------------------------------------------------------------------------------ command line
WORD = {'ok': 'CLEAN', 'ask': 'ASK', 'have': 'HAVE IT', 'no': 'NO'}


def show(r, out=print):
    if not r['mods']:
        out('No Kronos mod in it (no folder with a mod.json).')
    for m in r['mods']:
        out('[%s] %s%s%s -> mods\\%s: %s' % (WORD[m['verdict']], m['name'], ' ' + m['version'] if m['version'] else '', ' by ' + m['author'] if m['author'] else '', m['folder'], says(m)))
        for x in m['no'] + (m['ask'] if m['verdict'] != 'have' else []) + m['tell']:
            out('     - ' + x)
    for x in r['notes']:
        out('note: ' + x)
    for _k, n, t in r['elsewhere']:
        out('note: %s: %s' % (many(n, 'file'), t))


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('cmd', choices=['check', 'add', 'undo', 'list'])
    ap.add_argument('what', nargs='?')
    ap.add_argument('--yes', action='store_true', help='also add the ones that would ask')
    ap.add_argument('--root', help='the folder that holds cod25')
    a = ap.parse_args(argv)
    try:
        g = Game(a.root)
        if a.cmd == 'list':
            for r in receipts(g):
                print('%s  %-9s %s: %s' % (r['id'], r['state'], r['sent'], ', '.join(m['folder'] for m in r['mods'])))
            return 0
        if a.cmd == 'undo':
            undo(g, a.what)
            return 0
        if not a.what:
            raise Stop('Say what to %s: a zip, a .7z or a folder.' % a.cmd)
        r = check(a.what, g)
        show(r)
        if a.cmd == 'check':
            tidy(r['folder'])
        if a.cmd == 'add':
            go = [m for m in r['mods'] if m['verdict'] == 'ok' or a.yes and m['verdict'] == 'ask']
            left = [m for m in r['mods'] if m['verdict'] == 'ask' and m not in go]
            if left:
                print('Not added, needs your yes (--yes): ' + ', '.join(m['folder'] for m in left))
            if go:
                add(go, g, a.what)
            tidy(r['folder'])
        return 0
    except Stop as e:
        print(e)
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
