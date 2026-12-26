"""bw_model_in.py (12-23): a model file with a human skeleton, from any source, becomes a character on BO7's bones.

    find(path) -> [file, ...]            model files in a file, folder or zip (glb gltf fbx blend cast xmodel_bin), the best one first
    convert(path, h, out) -> info        <out>/made/<slug>/{bw_ch_<slug>.cast, textures, character.json}, in the form of own_character.convert()
    faults(info) -> [sentence, ...]      empty = good enough to go into the game; info['model_in']['look'] = what a man should look at first
    picture(info, out) -> file           front, back, side and walking, for the owner to look at
    face(info, out) -> file              256 pixel portrait of the head

The way is the one proven on 715 heroes: the body is put limb by limb on BO3's player stand with the weights of its own file, gets BO3's joint names, and
own_character.convert does the rest. Which bone is which is read from the bone names (Mixamo, Unreal, CoD, Blender, Unity, 3ds Max Biped, Daz, Character
Creator, MMD), else worked out from the bone tree; a file whose skeleton was left out is measured: from its weight groups, else from its shape.
Blender reads the files (never with scripts). Never starts the game, never installs. A picture is not a live test."""
import filecmp
import contextlib, errno, hashlib, json, lzma, os, re, shutil, struct, subprocess, sys, tempfile, time, traceback, zipfile, zlib
from urllib.parse import unquote
import numpy as np
HERE = os.path.dirname(os.path.abspath(__file__))
_NEW = next((d for d in (HERE, os.path.join(os.path.dirname(HERE), 'new')) if os.path.isfile(os.path.join(d, 'own_character.py'))), HERE)   # staged: the newest converter lies in ../new
for _d in (os.path.abspath(os.path.join(HERE, '..', '..', '..', 'tools')), _NEW):
    if os.path.isfile(os.path.join(_d, 'own_character.py')) and _d not in sys.path:
        sys.path.insert(0, _d)
import own_character as O
import hero_bodies
from PIL import Image, ImageDraw
from scipy import ndimage, sparse
from scipy.sparse import csgraph
from scipy.spatial import cKDTree
Missing, X, C = O.Missing, O.X, O.C
READS, PACKED = ('.glb', '.gltf', '.fbx', '.blend', '.cast', '.xmodel_bin'), ('.zip',)
MOST_TRIS, MOST_POINTS, TOO_MANY = 60_000, 78_000, 2_000_000        # what a character gets at most (the biggest of the 768 has 78,006 points)
UNZIP_ONE, UNZIP_ALL, UNZIP_FILES = 600 * 2**20, 1500 * 2**20, 3000
LONGEST = 235                                                                  # letters of a path that every program on Windows can still open
_BLENDER_SCRIPT = os.path.join(HERE, 'bw_model_in_blender.py')
A3 = np.array
SIDES, FINGERS = ('le', 'ri'), ('thumb', 'index', 'mid', 'ring', 'pinky')
ARM, LEG, TORSO = ('j_shoulder_', 'j_elbow_', 'j_wrist_'), ('j_hip_', 'j_knee_', 'j_ankle_', 'j_ball_'), ('j_mainroot', 'j_spinelower', 'j_spineupper', 'j_spine4')
# BO3's player as all 715 heroes stand: joint -> place in cm (x forward, y left, z up); the right side is the mirror of the left
T3 = {'j_mainroot': (-3.2, 0, 94.6), 'j_spinelower': (-1.8, 0, 102.7), 'j_spineupper': (-2.1, 0, 113.8), 'j_spine4': (-1.9, 0, 124.9), 'j_neck': (-.4, 0, 154.9), 'j_head': (.7, 0, 163.9), 'j_clavicle_le': (-2.6, 5.7, 145.3),
      'j_shoulder_le': (-2.6, 20.3, 141.5), 'j_elbow_le': (5, 38.5, 122.8), 'j_wrist_le': (26.9, 46.3, 113.8), 'j_hip_le': (-3.2, 12.7, 94.6), 'j_knee_le': (-4, 12.7, 53), 'j_ankle_le': (-11.1, 12.7, 12.1), 'j_ball_le': (3.1, 12.7, 3.3),
      'j_thumb_le_1': (28.6, 44.7, 115.3), 'j_thumb_le_2': (32.6, 41.7, 112.3), 'j_thumb_le_3': (34.6, 40.6, 110.5), 'j_index_le_1': (35.9, 47.5, 112.5), 'j_index_le_2': (38.8, 48, 110.3), 'j_index_le_3': (40.1, 47.3, 108.3),
      'j_mid_le_1': (34.5, 49.4, 110.8), 'j_mid_le_2': (37.8, 48.9, 107.7), 'j_mid_le_3': (38.3, 47.1, 105.8), 'j_ring_le_1': (32.5, 50.2, 109.1), 'j_ring_le_2': (35.3, 49.9, 106), 'j_ring_le_3': (35.9, 48.5, 104.5),
      'j_pinky_le_1': (30.7, 50.3, 107.6), 'j_pinky_le_2': (32.7, 50.2, 105.5), 'j_pinky_le_3': (33.2, 49, 104.2)}
other = lambda n: n.replace('_le', '_ri') if '_le' in n else n.replace('_ri', '_le')
T3 = {k: A3(v, float) for k, v in T3.items()}
T3.update({other(k): v * (1, -1, 1) for k, v in list(T3.items()) if '_le' in k})
BONES = list(T3); AT = {n: i for i, n in enumerate(BONES)}
PARENT = {'j_mainroot': 'tag_origin', 'j_spinelower': 'j_mainroot', 'j_spineupper': 'j_spinelower', 'j_spine4': 'j_spineupper', 'j_neck': 'j_spine4', 'j_head': 'j_neck'}
for _s in SIDES:
    PARENT.update({'j_clavicle_' + _s: 'j_spine4', 'j_shoulder_' + _s: 'j_clavicle_' + _s, 'j_elbow_' + _s: 'j_shoulder_' + _s, 'j_wrist_' + _s: 'j_elbow_' + _s, 'j_hip_' + _s: 'j_mainroot', 'j_knee_' + _s: 'j_hip_' + _s,
                   'j_ankle_' + _s: 'j_knee_' + _s, 'j_ball_' + _s: 'j_ankle_' + _s})
    for _f in FINGERS:
        PARENT.update({'j_%s_%s_%d' % (_f, _s, i): 'j_%s_%s_%d' % (_f, _s, i - 1) if i > 1 else 'j_wrist_' + _s for i in (1, 2, 3)})
NEED = ['j_mainroot', 'j_neck', 'j_head'] + [n + s for n in ARM + LEG[:3] for s in SIDES]


def no(h, why):
    return Missing('%s can not be made: %s' % (h['name'], why))


def slug_of(h):
    """the folder name of a character: letters, digits and _, never empty (own_character.convert empties <out>/made/<slug> first, and without a name that is everybody)"""
    s = h.get('slug') or O.slug(h['name']) or 'ch_' + hashlib.sha1(str(h['name']).encode('utf-8', 'replace')).hexdigest()[:10]
    if not re.fullmatch('[A-Za-z0-9_]+', s):
        raise no(h, '"%s" can not be the name of its folder: only letters, digits and _ are possible.' % s)
    return 'ch_' + s if re.fullmatch('(?i)con|prn|aux|nul|com[0-9]|lpt[0-9]', s) else s           # names Windows keeps for itself


# ------------------------------------------------------------------------------------------------ files
def work_dir():
    d = os.environ.get('BW_MODEL_IN') or os.path.join(O.OUT, '_model_in'); os.makedirs(d, exist_ok=True)
    return d


def unzip(path, into=None, room=None):
    """a zip in a folder of its own: only model files and pictures, nothing outside the folder, never more than 1.5 GB (room = [bytes left, folders made], shared by all zips of one search) -> the folder"""
    st = os.stat(path); short = os.path.basename(path); d = into or os.path.join(work_dir(), 'unzip', re.sub(r'[^A-Za-z0-9]+', '_', short)[:40] + '_' + hashlib.sha1(('%s|%d|%d' % (os.path.abspath(path), st.st_size, st.st_mtime)).encode()).hexdigest()[:10])
    if os.path.isfile(os.path.join(d, 'done.txt')):
        return d
    room = [UNZIP_ALL, []] if room is None else room; good = READS + PACKED + ('.bin', '.png', '.jpg', '.jpeg', '.tga', '.dds', '.tif', '.tiff', '.bmp', '.webp', '.psd', '.exr', '.json'); wrote = []
    try:
        with zipfile.ZipFile(path) as z:
            rows = [i for i in z.infolist() if not i.is_dir() and i.filename.lower().endswith(good) and '__MACOSX' not in i.filename]; to = []
            if len(rows) > UNZIP_FILES or sum(i.file_size for i in rows) > room[0]:
                raise Missing('%s was not opened: it is far too big for one character.' % short)
            os.makedirs(os.path.dirname(os.path.abspath(d)), exist_ok=True)
            if shutil.disk_usage(os.path.dirname(os.path.abspath(d))).free < sum(i.file_size for i in rows) + 2**30:
                raise Missing('%s was not opened: the drive %s has too little free space.' % (short, os.path.splitdrive(os.path.abspath(d))[0]))
            for i in rows:
                parts = [re.sub(r'[<>:"|?*\x00-\x1f]', '_', p).rstrip(' .') for p in i.filename.replace('\\', '/').split('/')]
                if i.filename.startswith(('/', '\\')) or re.match('[A-Za-z]:', i.filename) or '..' in i.filename.replace('\\', '/').split('/') or not all(parts):
                    raise Missing('%s was not opened: a file in it wants to be written outside its folder.' % short)
                if i.flag_bits & 1:
                    raise Missing('%s has a password: unpack it yourself and choose the folder.' % short)
                to.append(parts)
            long = lambda: max((len(os.path.join(os.path.abspath(d), *p)) for p in to), default=0) > LONGEST
            while to and long() and all(len(p) > 1 and p[0] == to[0][0] for p in to):      # folders that hold everything say nothing
                to = [p[1:] for p in to]
            if long():
                raise Missing('%s was not opened: the names of the folders in it are too long for Windows. Unpack it yourself into a folder with a short name and choose that folder.' % short)
            for i, parts in zip(rows, to):
                q = os.path.abspath(os.path.join(d, *parts)); n = 0
                if os.path.commonpath([q, os.path.abspath(d)]) != os.path.abspath(d):
                    raise Missing('%s was not opened: a file in it wants to be written outside its folder.' % short)
                os.makedirs(os.path.dirname(q), exist_ok=True); wrote.append(q)
                with z.open(i) as a, open(q, 'wb') as b:
                    while True:
                        x = a.read(1 << 20)
                        if not x:
                            break
                        n += len(x); room[0] -= len(x)
                        if n > UNZIP_ONE or room[0] < 0:                       # the sizes written in a zip can lie
                            raise Missing('%s was not opened: it is far too big for one character.' % short)
                        b.write(x)
        os.makedirs(d, exist_ok=True); room[1].append(d)
        with open(os.path.join(d, 'done.txt'), 'w', encoding='utf-8') as f:
            f.write(os.path.abspath(path))
    except (zipfile.BadZipFile, NotImplementedError, EOFError, RuntimeError, ValueError, LookupError, OSError, zlib.error, lzma.LZMAError, struct.error) as e:
        for q in wrote:                                                        # what lies there of a zip that was refused
            with contextlib.suppress(OSError):
                os.remove(q)
        _empty(d)
        if isinstance(e, Missing):
            raise
        if getattr(e, 'errno', None) == errno.ENOSPC:
            raise Missing('%s was not opened: the drive %s has too little free space.' % (short, os.path.splitdrive(os.path.abspath(d))[0]))
        raise Missing('%s could not be opened: %s' % (short, 'Windows says "%s".' % e.strerror if getattr(e, 'strerror', None) else 'the zip is damaged or of a kind Windows does not know either.'))
    return d


def _empty(d):
    """takes away empty folders, never a file"""
    for r, _dirs, _files in os.walk(d, topdown=False):
        with contextlib.suppress(OSError):
            os.rmdir(r)


def find(path, _deep=0, _room=None):
    """the model files in a file, folder or zip, the one most likely to have a skeleton first"""
    room = [UNZIP_ALL, []] if _room is None else _room
    try:
        return _find(os.path.abspath(str(path)), _deep, room)
    except Missing:
        if _room is None:                                                      # refused: nothing of it stays on the drive
            for d in room[1]:
                shutil.rmtree(d, ignore_errors=True)
        raise


def _find(path, _deep, room):
    low = path.lower()
    if os.path.isfile(path):
        if low.endswith(PACKED):
            return find(unzip(path, room=room), _deep + 1, room) if _deep < 3 else []
        return [path] if low.endswith(READS) else []
    got, packs, n = [], [], 0
    for r, dirs, files in os.walk(path):
        dirs[:] = [d for d in dirs if not d.startswith('.') and d != '__MACOSX'] if r[len(path):].count(os.sep) < 6 else []; n += len(files)
        for f in files:
            q = os.path.join(r, f)
            if f.lower().endswith(READS) and os.path.getsize(q) > 200:
                got.append(q)
            elif f.lower().endswith(PACKED):
                packs.append(q)
        if n > 20000:
            break
    if not got and _deep < 3:                                                  # Sketchfab puts a zip into the folder "source"
        for p in packs[:20]:
            got += find(p, _deep + 1, room)
    lod = lambda p: re.search(r'lod_?[1-9]', os.path.basename(p), re.I) is not None
    return sorted(dict.fromkeys(got), key=lambda p: (lod(p), 'textures' in p.lower().split(os.sep)[-2:-1], READS.index(os.path.splitext(p)[1].lower()) if not p.lower().endswith('.blend') else 1.5, -os.path.getsize(p)))


def blender():
    """blender.exe on this PC: BW_BLENDER, the newest in Program Files, or the one in PATH"""
    import glob
    rows = [os.environ.get('BW_BLENDER') or ''] + sorted(glob.glob(os.path.join(os.environ.get('ProgramFiles', 'C:/Program Files'), 'Blender Foundation', 'Blender *', 'blender.exe')), key=lambda p: [int(x) for x in re.findall(r'\d+', p.split('Blender ')[-1])], reverse=True)
    return next((p for p in rows + [shutil.which('blender') or ''] if p and os.path.isfile(p)), None)


def fast_cores(handle=None):
    """Windows puts a below-normal program without a window on the few slow cores, where it can get nothing at all while the fast ones are idle (seen 12-23). The priority stays as it is"""
    if os.name == 'nt':
        import ctypes
        k, q = ctypes.windll.kernel32, (ctypes.c_ulong * 3)(1, 1, 0); k.GetCurrentProcess.restype = ctypes.c_void_p; k.SetProcessInformation.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_void_p, ctypes.c_ulong]
        k.SetProcessInformation(handle or k.GetCurrentProcess(), 4, ctypes.byref(q), 12)


def beside(path):
    top = os.path.dirname(os.path.abspath(path)); got = {}
    for r, dirs, files in os.walk(top):
        if r[len(top):].count(os.sep) >= 3:
            dirs[:] = []
        for f in files:
            if f.lower().endswith(('.png', '.tga', '.dds', '.jpg', '.jpeg', '.tif', '.tiff')):
                got.setdefault(os.path.splitext(f)[0].lower(), os.path.join(r, f))
        if len(got) > 6000:
            break
    return got


_FILL = {'new', 'old', 'material', 'mat', 'mtl', 'lp', 'hp', 'low', 'high', 'tga', 'tex', 'texture', 'sg', 'shader'}
_KIND = (('a', {'basecolor', 'albedo', 'diffuse', 'color', 'colour', 'col'}), ('n', {'normal', 'nrm', 'nor'}), ('g', {'roughness', 'rough'}), ('G', {'gloss', 'glossiness'}), ('o', {'ao', 'occlusion'}))


def _words(name):
    return [w for w in re.findall(r'[a-z]+|[0-9]+', re.sub(r'(?<=[a-z])(?=[A-Z])', ' ', re.sub(r'(?i)base[ _]?color', 'Basecolor', name)).lower())]


def by_word(S, near):
    """a surface without any picture whose name says the same as one set of loose pictures ('NewBody', 'Body_Material_baseColor.jpg') gets that set; two sets that fit = none -> notes"""
    sets, notes = {}, []
    for path in near.values():
        ws = _words(os.path.splitext(os.path.basename(path))[0]); k = next((k for k, v in _KIND if ws and ws[-1] in v), None); key = tuple(w for w in ws[:-1] if w not in _FILL)
        if k and key:
            sets.setdefault(key, {}).setdefault(k, set()).add(path)
    for r in S.values():
        got = sets.get(tuple(w for w in _words(r['name']) if w not in _FILL))
        if got and not r['pic'] and len(got.get('a', ())) == 1:
            r['pic'] = {k: next(iter(v)) for k, v in got.items() if len(v) == 1}
            r['guess'] = True                   # given by name: checked for standing on its head, like every guessed picture
            notes.append('%s: pictures found by name (%s)' % (r['name'], os.path.basename(r['pic']['a'])))
    return notes


def loose(path):
    """the pictures beside a model file, and those of a download laid out as source/ + textures/"""
    top = os.path.dirname(os.path.abspath(path)); got = beside(path); t = os.path.join(os.path.dirname(top), 'textures')
    if os.path.basename(top).lower() == 'source' and os.path.isdir(t):
        for k, v in beside(os.path.join(t, 'x')).items():
            if k not in got:
                got[k] = v
            elif not filecmp.cmp(got[k], v, shallow=False):   # two different pictures of one name: both stay, so by_word sees two and guesses neither
                got[k + '|textures'] = v
    return got


def cast_names(path):
    """the bone names of a cast file as they are written there"""
    out = []
    def walk(n):
        if n['id'] == C.CAST['bone']:
            out.append(str(n['props']['n']))
        for k in n['kids']:
            walk(k)
    walk(X.read_cast_tree(path, C.BadInput))
    return out


def far_away(path):
    """a stranger's glTF file must not send this PC to another computer (or out of its folder) for its pictures"""
    with open(path, 'rb') as f:
        d = f.read(20)
        d = f.read(min(struct.unpack_from('<I', d, 12)[0], 200 << 20)) if d[:4] == b'glTF' and len(d) == 20 else d + f.read(200 << 20)
    j = json.loads(d.decode('utf-8-sig')); u = [unquote(str(x.get('uri') or '')).replace('\\', '/') for k in ('images', 'buffers') for x in j.get(k) or []]
    return [x for x in u if not x.lower().startswith('data:') and (x.startswith('/') or re.match('[A-Za-z]+:', x) or '..' in x.split('/')[2:])]


def sane(ms, B, h, short):
    """a file can hold numbers that are none (or 1e30): the few triangles they touch go, a file full of them is refused"""
    all_, bad, out = 0, 0, []
    for m in ms:
        ok = np.isfinite(m['vp']).all(1) & (np.abs(np.nan_to_num(m['vp'])) < 1e9).all(1); f = ok[m['f']].all(1); all_ += len(f); bad += int((~f).sum())
        m['vn'], m['u0'] = np.nan_to_num(m['vn'], posinf=0, neginf=0), np.nan_to_num(m['u0'], posinf=0, neginf=0); w = m['w'].data; w[~np.isfinite(w) | (w < 0) | (w > 1e3)] = 0
        if not f.all():
            take(m, f)
        if len(m['f']):
            out.append(m)
    B['head'][~np.isfinite(B['head']).all(1) | (np.abs(np.nan_to_num(B['head'])) > 1e9).any(1)] = np.nan
    if bad > .02 * all_ or not out:
        raise no(h, 'the file %s is damaged (broken numbers in its surface).' % short)
    return out, ['%d triangles with broken numbers left out' % bad] if bad else []


def read_raw(path, work, h, most=MOST_TRIS, posed=False):
    """any model file, checked -> as _read_raw"""
    ms, B, S, notes = _read_raw(path, work, h, most, posed); ms, more = sane(ms, B, h, os.path.basename(path))
    return ms, B, S, notes + more


def _read_raw(path, work, h, most, posed):
    """any model file (posed: as it is shown, not in its rest pose) -> (meshes, bones, surfaces, notes). A mesh: m, mesh, vp, vn, u0, f, w (corners x bones, sparse). Bones: name, parent, head, tail (world)"""
    e = os.path.splitext(path)[1].lower(); short = os.path.basename(path)
    if e in ('.cast', '.xmodel_bin'):
        try:
            bones, meshes = (X.read if e == '.cast' else O.read_bin)(path)
            for m in meshes:                                                   # what is written in it must fit together
                n, k = len(m['vp']), m['f']
                if not n or m['vp'].ndim != 2 or len(m['vn']) != n or len(m['u0']) != n or len(k) and (k.min() < 0 or k.max() >= n) or 'wb' in m and (m['wb'].size % n or np.asarray(m['wv']).size != m['wb'].size or m['wb'].min() < 0 or m['wb'].max() >= len(bones)):
                    raise ValueError('mesh')
            if not meshes or not all(-1 <= b[1] < i for i, b in enumerate(bones)):
                raise ValueError('bones')
        except (C.BadInput, ValueError, LookupError, TypeError, AttributeError, ArithmeticError, MemoryError, RecursionError, struct.error, OSError):
            raise no(h, 'the file %s is damaged and could not be read.' % short)
        if e == '.cast':                                                       # X.read makes the names small: LeftForeArm says more than leftforearm
            for b, n in zip(bones, cast_names(path)):
                b[0] = n if n.lower() == b[0] else b[0]
        B = {'name': [b[0] for b in bones], 'parent': [b[1] for b in bones], 'head': A3([b[2] for b in bones], float).reshape(-1, 3)}; B['tail'] = B['head'].copy(); ms, near, S = [], beside(path), {}
        for m in meshes:
            n = len(m['vp']); k = max(1, int(m['mi'][0]) if 'mi' in m else 1); wb = m['wb'].astype(int).reshape(n, -1)[:, :k] if 'wb' in m else np.zeros((n, 1), int); wv = np.asarray(m['wv'], float).reshape(n, -1)[:, :k] if 'wv' in m else np.ones((n, 1))
            nm = m.get('m') or 'body'; W = sparse.csr_matrix((wv.ravel(), (np.arange(n).repeat(wb.shape[1]), wb.ravel())), (n, len(bones)))
            ms.append({'m': nm, 'mesh': nm, 'vp': np.asarray(m['vp'], float), 'vn': np.asarray(m['vn'], float), 'u0': np.asarray(m['u0'], 'f4'), 'f': np.asarray(m['f'], np.int64).reshape(-1, 3), 'w': W, 'hang': None})
            if nm not in S:
                q = re.sub(r'^(mtl_|m_|mc_)', '', nm.lower()); hit = lambda *ends: next((near[x + z] for z in ends for x in (nm.lower(), q, 'i_' + q) if x + z in near), None)
                S[nm] = {'name': nm, 'pic': {k: v for k, v in (('a', hit('', '_c', '_col', '_d', '_color', '_albedo', '_diffuse')), ('n', hit('_n', '_nrm', '_normal')), ('G', hit('_g', '_gloss')), ('g', hit('_r', '_roughness')), ('o', hit('_o', '_ao'))) if v}, 'channel': {}, 'color': None, 'rough': None, 'alpha': 1., 'cut': False}
        return ms, B, S, []
    if e in ('.glb', '.gltf'):
        try:
            far = far_away(path)
        except (ValueError, KeyError, AttributeError, struct.error, OSError):
            raise no(h, 'the file %s is damaged.' % short)
        if far:
            raise no(h, 'its pictures lie on another computer or outside its folder, so the file was not opened.')
    exe = blender()
    if not exe:
        raise no(h, 'Blender is needed to read %s files and was not found on this PC (free, blender.org).' % e[1:])
    os.makedirs(work, exist_ok=True)
    for f in ('raw.json', 'raw.npz', 'error.txt'):
        if os.path.isfile(os.path.join(work, f)):
            os.remove(os.path.join(work, f))
    env = dict(os.environ, TEMP=work, TMP=work); env.pop('PYTHONPATH', None)
    try:
        p = subprocess.Popen([exe, '-b', '--factory-startup', '--disable-autoexec', '--python', _BLENDER_SCRIPT, '--', os.path.abspath(path), os.path.abspath(work), str(most)] + ['pose'] * posed, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors='replace',
                             env=env, stdin=subprocess.DEVNULL, creationflags=0x08000000 if os.name == 'nt' else 0)
        fast_cores(int(getattr(p, '_handle', 0))); said = p.communicate(timeout=420)[0]
    except subprocess.TimeoutExpired:
        p.kill(); p.communicate()
        raise no(h, 'Blender did not finish reading %s in 7 minutes. Either the file is very heavy or this PC is very busy: try again when it is quiet.' % short)
    try:
        with open(os.path.join(work, 'raw.json'), encoding='utf-8') as f:
            J = json.load(f)
    except (OSError, ValueError):
        with open(os.path.join(work, 'blender.log'), 'w', encoding='utf-8') as f:
            f.write(said)
        raise no(h, 'the file %s could not be read by Blender (damaged, or an old format).' % short)
    if J.get('error') == 'points':
        raise no(h, 'its model has far too many points (%d triangles).' % J['total'])
    if not J['mesh']:
        raise no(h, 'there is no body in the file %s.' % short)
    d = np.load(os.path.join(work, 'raw.npz')); B, off = {'name': [], 'parent': [], 'rig': []}, []
    for i, a in enumerate(J['arm']):
        off.append(len(B['name'])); B['name'] += a['bones']; B['parent'] += [p + off[-1] if p >= 0 else -1 for p in a['parent']]; B['rig'] += [i] * len(a['bones'])
    B['head'], B['tail'] = (np.concatenate([d['%s%d' % (k, i)] for i in range(len(J['arm']))] + [np.zeros((0, 3))]) for k in ('head', 'tail'))
    ghost, ms = {}, []
    for k, q in enumerate(J['mesh']):
        at = {n: off[q['arm']] + i for i, n in enumerate(J['arm'][q['arm']]['bones'])} if q['arm'] >= 0 else {}
        if q['groups'] and not at:                                             # weights whose skeleton is not named: the one that knows most of the groups
            best = max(range(len(off)), key=lambda i: len(set(J['arm'][i]['bones']) & set(q['groups'])), default=None)
            if best is not None and len(set(J['arm'][best]['bones']) & set(q['groups'])) > len(q['groups']) / 2:
                at = {n: off[best] + i for i, n in enumerate(J['arm'][best]['bones'])}
        w = d['w%d' % k]; gi = np.full(max(1, len(q['groups'])), -1); used = np.unique(w[:, 1].astype(int))
        for i in used:
            n = q['groups'][i]
            if n in at:
                gi[i] = at[n]
            elif q['arm'] < 0 or not at:
                gi[i] = -2 - ghost.setdefault(n, len(ghost))
        for j, mat in enumerate(q['mats']):
            t = d['t%d' % k][d['mi%d' % k] == j]
            if not len(t):
                continue
            l, lv = t.reshape(-1), d['lv%d' % k]; key = np.column_stack([lv[l], np.round(d['n%d' % k][l] * 60), np.round(d['uv%d' % k][l] * 16384)]).astype(np.int64)
            _u, first, inv = np.unique(key, axis=0, return_index=True, return_inverse=True); l = l[first]
            ms.append({'m': mat or q['name'], 'mesh': q['name'], 'vp': d['v%d' % k][lv[l]].astype(float), 'vn': d['n%d' % k][l].astype(float), 'u0': d['uv%d' % k][l].astype('f4'), 'f': inv.reshape(-1, 3).astype(np.int64), '_w': (w, gi, len(d['v%d' % k]), lv[l]),
                       'hang': at.get(q['hang']) if q['hang'] else None})
    nb = len(B['name']); names = sorted(ghost, key=ghost.get); B['ghost'] = nb; B['name'] += names; B['parent'] += [-1] * len(names); B['rig'] += [-1] * len(names)
    B['head'], B['tail'] = (np.concatenate([B[k], np.full((len(names), 3), np.nan)]) for k in ('head', 'tail'))
    for m in ms:
        w, gi, n, lv = m.pop('_w'); g = gi[w[:, 1].astype(int)] if len(w) else np.zeros(0, int); g = np.where(g <= -2, nb - 2 - g, g); ok = g >= 0
        m['w'] = sparse.csr_matrix((w[ok, 2], (w[ok, 0].astype(int), g[ok])), (n, len(B['name'])))[lv]
        if m['hang'] is not None and m['w'].sum() < 1e-6:
            m['w'] = sparse.csr_matrix((np.ones(len(lv)), (np.arange(len(lv)), np.full(len(lv), m['hang']))), m['w'].shape)
    S = {r['name']: r for r in J['mats']}
    for r in S.values():
        r['pic'] = {k: os.path.join(work, v) for k, v in r['pic'].items() if v}
    return ms, B, S, J['notes'] + (by_word(S, loose(path)) if any(not r['pic'] for r in S.values()) else [])


# ------------------------------------------------------------------------------------------------ which bone is which: by name
SIDE = {'l': 'le', 'left': 'le', 'le': 'le', 'lft': 'le', 'lf': 'le', 'lt': 'le', 'r': 'ri', 'right': 'ri', 'ri': 'ri', 'rt': 'ri', 'rgt': 'ri'}
FILL = {'valve', 'biped', 'bip', 'mixamorig', 'cc', 'base', 'def', 'org', 'j', 'b', 'bn', 'bone', 'bones', 'jnt', 'joint', 'jt', 'rig', 'sk', 'skel', 'skeleton', 'char', 'character', 'ct', 'model', 'armature', 'bind', 'c', 'm', 'x', 'f', 'a', 'ctr', 'center', 'game', 'skin', 'human', 'g'}
NOT = {'ik', 'fk', 'pole', 'target', 'ctrl', 'control', 'mch', 'wgt', 'nub', 'end', 'tip', 'helper', 'effector', 'vis', 'tweak', 'site', 'master', 'attach', 'socket', 'gizmo', 'marker', 'null', 'offset'}
SOFT = {'twist', 'roll', 'share', 'segment', 'bulge', 'bend', 'muscle', 'volume', 'corrective', 'stretch', 'up', 'half', 'aux', 'extra', 'adj', 'adjust', 'fix', 'push'}
LIMB = {'thigh': 'hip', 'upleg': 'hip', 'upperleg': 'hip', 'legupper': 'hip', 'femur': 'hip', 'uleg': 'hip', 'calf': 'knee', 'shin': 'knee', 'knee': 'knee', 'lowerleg': 'knee', 'leglower': 'knee', 'lowleg': 'knee', 'tibia': 'knee', 'lleg': 'knee',
        'foot': 'ankle', 'ankle': 'ankle', 'toe': 'ball', 'toes': 'ball', 'ball': 'ball', 'toebase': 'ball', 'clavicle': 'clavicle', 'collar': 'clavicle', 'collarbone': 'clavicle', 'clav': 'clavicle', 'scapula': 'clavicle',
        'upperarm': 'shoulder', 'uparm': 'shoulder', 'armupper': 'shoulder', 'shldr': 'shoulder', 'bicep': 'shoulder', 'humerus': 'shoulder', 'uarm': 'shoulder', 'forearm': 'elbow', 'lowerarm': 'elbow', 'armlower': 'elbow', 'lowarm': 'elbow', 'elbow': 'elbow',
        'hand': 'wrist', 'wrist': 'wrist', 'palm': '', 'shoulder': 'shoulder?', 'arm': 'arm?', 'leg': 'leg?', 'hip': 'hip?'}
MID = {'pelvis': 'pelvis', 'hips': 'pelvis', 'hip': 'pelvis', 'lowerbody': 'pelvis', 'neck': 'neck', 'head': 'head', 'skull': 'head', 'spine': 'spine', 'chest': 'spine', 'upperchest': 'spine', 'abdomen': 'spine', 'torso': 'spine', 'waist': 'spine', 'upperbody': 'spine', 'ribcage': 'spine', 'back': 'spine', 'necklower': 'neck', 'neckupper': 'neck', 'abdomenlower': 'spine', 'abdomenupper': 'spine', 'chestlower': 'spine', 'chestupper': 'spine'}
FINGER = {'thumb': 'thumb', 'index': 'index', 'pointer': 'index', 'mid': 'mid', 'middle': 'mid', 'ring': 'ring', 'pinky': 'pinky', 'pinkie': 'pinky', 'little': 'pinky'}
JAPAN = (('つま先', 'ball'), ('足首', 'ankle'), ('ひざ', 'knee'), ('足', 'hip'), ('手首', 'wrist'), ('ひじ', 'elbow'), ('肩', 'clavicle'), ('腕', 'shoulder'), ('上半身', 'spine'), ('下半身', 'pelvis'), ('首', 'neck'), ('頭', 'head'))
CAPE = re.compile(r'cape(?!d)|capa(?![a-z])|cloak|mantle|poncho|umhang', re.I)
CLOTH = re.compile(r'cape|cloak|skirt|robe|dress|coat|kama|cloth|tabard|loin|shawl|tail|braid|scarf', re.I)
ARMS = re.compile(r'saber|sabre|blaster|rifle|pistol|weapon|sword|shotgun|(^|[^a-z])(gun|wpn|lightsab|staff|knife)([^a-z]|$)', re.I)


def word(name):
    """one bone name -> (what, side, number, soft): what = hip knee ankle ball clavicle shoulder elbow wrist (a "?" where names mean two things), pelvis spine neck head, a finger, or ''"""
    n = re.split(r'[:|]', name)[-1]
    if re.search('[左右]', n) or any(x in n for x, _k in JAPAN[8:]):
        s = 'le' if '左' in n else 'ri' if '右' in n else ''; k = next((k for x, k in JAPAN if x in n), '')
        return ('' if re.search('ＩＫ|IK|捩|親|D$', n) or not k or (k in ('spine', 'pelvis', 'neck', 'head')) == bool(s) else k), s, 0, False
    t = [x.lower() for x in re.findall(r'[A-Z]+(?![a-z])|[A-Z][a-z]+|[a-z]+|\d+', n)]
    t = [x for i, x in enumerate(t) if not (x.isdigit() and i and t[i - 1] in ('bip', 'mixamorig'))]       # the number of the skeleton, not of the bone
    if n == n.lower() and not any(x in SIDE for x in t):                       # "leftforearm", "righthandthumb"
        t = [y for x in t for y in (list(re.fullmatch('(left|right)(hand)?(.+)', x).group(1, 3)) if re.fullmatch('(left|right)(hand)?(.+)', x) else [x])]
    if len(t) == 1 or not any(x in SIDE for x in t):                           # "lthigh", "rfoot"
        t = [y for x in t for y in ([x[0], x[1:]] if x[:1] in 'lr' and (x[1:] in LIMB or x[1:] in FINGER) else [x])]
    s = next((SIDE[x] for x in t if x in SIDE), ''); num = [int(x) for x in t if x.isdigit()]; w = [x for x in t if not x.isdigit() and x not in SIDE and x not in FILL]
    if any(x in NOT for x in w):
        return '', s, 0, False
    if 'meta' in w or any('metacarpal' in x or 'carpal' in x for x in w):
        return '', s, 0, False
    f = next((FINGER[x] for x in w if x in FINGER), None)
    if f and s:
        return ('' if any('toe' in x or 'foot' in x for x in w) else f), s, num[-1] if num else 0, False
    if 'finger' in w and s:                                                    # Biped: Finger0, Finger01, Finger1, Finger11 ...
        d = next((x for x in t if x.isdigit()), '')
        return (FINGERS[int(d[0])], s, int(d[1:] or 0) + 1, False) if d and int(d[0]) < 5 else ('', s, 0, False)
    q = ''.join(w); hard = ''.join(x for x in w if x not in SOFT); soft = False
    if q not in LIMB and q not in MID and hard != q and (hard in LIMB or hard in MID):
        q, soft = hard, not set(w) - {hard} <= {'bend'}
    if s and q in LIMB:
        return LIMB[q], s, num[-1] if num else 0, soft
    return (MID[q], '', num[-1] if num else 0, soft and MID[q] != 'neck') if not s and q in MID else ('', s, 0, False)


def tree(B):
    kids = [[] for _ in B['name']]
    for i, p in enumerate(B['parent']):
        if p >= 0:
            kids[p].append(i)
    depth = np.zeros(len(kids), int); order = [i for i, p in enumerate(B['parent']) if p < 0]
    for i in order:
        for k in kids[i]:
            depth[k] = depth[i] + 1; order.append(k)
    return kids, depth, order


def load_of(ms, n):
    """how much of the skin hangs on every bone, and the middle of what hangs there"""
    w, c = np.zeros(n), np.zeros((n, 3))
    for m in ms:
        w += np.asarray(m['w'].sum(0)).ravel(); c += m['w'].T @ m['vp']
    return w, c / np.maximum(w, 1e-9)[:, None]


def by_name(B, load):
    """{joint: bone number} from the names; the bone that carries skin wins, then the one nearest the root (thigh before thigh.001)"""
    kids, depth, order = tree(B); under = load.copy()
    for i in reversed(order):
        if B['parent'][i] >= 0:
            under[B['parent'][i]] += under[i]
    W = [word(n) for n in B['name']]; have, got = {}, {}
    for i, (k, s, num, soft) in enumerate(W):
        if k and not soft:
            have.setdefault((k, s), []).append((i, num))
    def best(rows):
        a = [r for r in rows if load[r[0]] > 0] or [r for r in rows if under[r[0]] > 0] or rows
        return min(a, key=lambda r: (depth[r[0]], r[1], -load[r[0]]))[0]
    for s in SIDES:                                                            # words with two meanings
        for q, first, second in (('shoulder?', 'shoulder', 'clavicle'), ('leg?', 'hip', 'knee')):
            r = have.pop((q, s), [])
            if r:
                k = second if (first, s) in have or (q == 'shoulder?' and ('arm?', s) in have) or (q == 'leg?' and ('hip?', s) in have and ('knee', s) not in have) else first
                have.setdefault((k, s), []).extend(r)
        for q, k in (('arm?', 'shoulder'), ('hip?', 'hip')):
            r = have.pop((q, s), [])
            if r and (k, s) not in have:
                have[k, s] = r
        for k in ('hip', 'knee', 'ankle', 'ball', 'clavicle', 'shoulder', 'elbow', 'wrist'):
            if (k, s) in have:
                got['j_%s_%s' % (k, s)] = best(have[k, s])
        foot = {got[k + s] for k in ('j_hip_', 'j_knee_', 'j_ankle_') if k + s in got}
        for f in FINGERS:                                                      # a ring on the foot is no ring finger
            r = sorted((num, depth[i], i) for i, num in have.get((f, s), []) if (load[i] > 0 or under[i] > 0) and not foot & set(up_chain(B, i)))
            for j, (_n, _d, i) in enumerate(r[:3]):
                got['j_%s_%s_%d' % (f, s, j + 1)] = i
    for s in SIDES:
        if 'j_hip_' + s not in got and 'j_knee_' + s in got and ('pelvis', '') in have:   # a skirt down to the floor: some files leave the thighs out
            got['no_thighs'] = True
    for k in ('pelvis', 'neck', 'head'):
        if (k, '') in have:
            got[k] = best(have[k, ''])
    if (('spine', '') in have):
        got['spine'] = [i for i, _n in have['spine', '']]
    return got


def crown(chain, j, load, kids):
    """chain = bones one above the other, j = the one taken for the head. A brow or a tuft of hair on the head has its place too, but the skin hangs on the bone under it: down to that one"""
    while j > 0 and load[chain[j - 1]] > 3 * load[sub(kids, chain[j])].sum():
        j -= 1
    return j


def above_neck(B, load, neck):
    """no bone is called head, but one is called neck (neck_01, neck_02 or neck[0] neck[1] neck[2]): the head is the bone above it that carries the skin there. -> its number or None"""
    kids = tree(B)[0]; under = lambda i: load[sub(kids, i)].sum(); all_ = under(neck) - load[neck]; i, chain = neck, []
    while kids[i]:
        i = max(kids[i], key=under)
        if under(i) < .6 * all_ or under(i) <= 0:
            break
        chain.append(i)
    return next((i for i in chain if load[i] > .3 * all_), chain[-1] if chain else None)


def up_chain(B, i):
    out = []
    while i >= 0 and len(out) < 400:
        out.append(i); i = B['parent'][i]
    return out


# ------------------------------------------------------------------------------------------------ which bone is which: by the tree and the places
def by_tree(B, load, P):
    """{joint: bone number} for bones whose names say nothing (Bone.011): two legs go down to the floor, two arms go out to the sides, one chain goes up. z is up here"""
    head, n = B['head'].copy(), len(B['name'])
    if n < 14 or np.isnan(head).any():
        return {}
    lo, hi = P[:, 2].min(), P[:, 2].max(); H = hi - lo; parent = list(B['parent']); real = np.flatnonzero(load > 0); near = cKDTree(head)
    roots = [i for i in range(n) if parent[i] < 0]
    if len(roots) > 1:                                                         # loose limbs: each hangs on the nearest bone of the biggest part
        def top(i):
            while parent[i] >= 0:
                i = parent[i]
            return i
        t = [top(i) for i in range(n)]; w = {r: sum(load[i] for i in range(n) if t[i] == r) for r in roots}; main = max(w, key=w.get); inside = [i for i in range(n) if t[i] == main]
        for r in roots:
            if r != main and w[r] > 0:
                q = cKDTree(np.concatenate([head[inside], B['tail'][inside]])).query(head[r])[1]; parent[r] = inside[q % len(inside)]
    kids, depth, order = tree({'name': B['name'], 'parent': parent}); down, top_z = head[:, 2].copy(), head[:, 2].copy(); has = load > 0; tail = B['tail']
    ok_tail = np.linalg.norm(tail - head, axis=1) < .3 * H; ends = np.where(ok_tail[:, None], tail, head); down, top_z = np.minimum(down, ends[:, 2]), np.maximum(top_z, ends[:, 2])
    for i in reversed(order):
        p = parent[i]
        if p >= 0:
            down[p], top_z[p], has[p] = min(down[p], down[i]), max(top_z[p], top_z[i]), has[p] or has[i]
    best = None
    for i in order:                                                            # the hips: two children (or their children) go down to the floor, side by side
        legs = []
        for k in kids[i]:
            while has[k] and np.linalg.norm(head[k] - head[i]) < .015 * H and sum(has[c] and down[c] < lo + .16 * H for c in kids[k]) == 1:      # half a pelvis lies between
                k = next(c for c in kids[k] if has[c] and down[c] < lo + .16 * H)
            if has[k] and down[k] < lo + .16 * H and lo + .2 * H < head[k][2] < lo + .72 * H:
                legs.append(k)
        for a in range(len(legs)):
            for b in range(a + 1, len(legs)):
                d = head[legs[a]] - head[legs[b]]; flat = np.linalg.norm(d[:2]); s = flat - 2 * abs(d[2])
                if flat > .03 * H and s > 0 and (best is None or depth[i] > best[0]):
                    best = (depth[i], i, legs[a], legs[b])
    if best is None:
        return {}
    _d, hips, la, lb = best; got = {'pelvis': hips}
    def path(i, goal):
        """from i down the tree to the bone that reaches furthest towards the goal"""
        out = [i]
        while True:
            k = [c for c in kids[out[-1]] if has[c]]
            if not k:
                return out
            out.append(max(k, key=lambda c: max(goal(ends[x]) for x in below(c))))
    def below(i):
        o = [i]
        for x in o:
            o += kids[x]
        return o
    side = {}
    for name, i in (('a', la), ('b', lb)):
        p = path(i, lambda v: -v[2]); z = [head[x][2] for x in p]; ank = [j for j in range(1, len(p)) if z[j] < lo + .16 * H and np.linalg.norm((ends[p[j]] - head[p[j]])[:2]) + (np.linalg.norm((head[p[j + 1]] - head[p[j]])[:2]) if j + 1 < len(p) else 0) > .01 * H]
        an = ank[0] if ank else next((j for j in range(1, len(p)) if z[j] < lo + .16 * H), None)
        if an is None or an < 2:
            if len(p) >= 3 and an is None:
                an = len(p) - 1
            else:
                return {}
        arc = [np.linalg.norm(head[p[j]] - head[p[0]]) for j in range(an + 1)]; kn = min(range(1, an), key=lambda j: abs(arc[j] / arc[an] - .5)); side[name] = {'hip': p[0], 'knee': p[kn], 'ankle': p[an]}
        toe = below(p[an])[1:]; toe = [c for c in toe if word(B['name'][c])[0] == 'ball' and has[c]] or [c for c in toe if load[c] > 0] or p[an + 1:an + 2]
        if toe:                                                                # a heel bone lies on the other side of the ankle than the toes, and nearer
            flat_ = {c: (head[c] - head[p[an]])[:2] for c in toe}; far = max(toe, key=lambda c: np.linalg.norm(flat_[c])); side[name]['ball'] = next(c for c in toe if flat_[c] @ flat_[far] >= 0)
    legs = set(up_chain({'parent': parent}, la)) | set(up_chain({'parent': parent}, lb)); up = [k for k in kids[hips] if has[k] and k not in legs and top_z[k] > lo + .7 * H]; spine = [hips]
    if not up and parent[hips] >= 0:                                           # legs hang on a side branch of the spine
        q = parent[hips]; legs, spine = {hips}, [q]; up = [k for k in kids[q] if has[k] and k != hips and top_z[k] > lo + .7 * H]
    if not up:
        return {}
    mid = (head[la] + head[lb]) / 2; lat = head[la] - head[lb]; lat = lat * (1, 1, 0) / np.linalg.norm(lat[:2])
    def way(i):
        return max((way(c) + np.linalg.norm(head[c] - head[i]) for c in kids[i] if has[c]), default=0.) + (0 if any(has[c] for c in kids[i]) else np.linalg.norm(ends[i] - head[i]))
    def first(i):                                                              # to which side it leaves the body
        o = [i]
        while any(has[c] for c in kids[o[-1]]):
            o.append(max((c for c in kids[o[-1]] if has[c]), key=way))
        return next((float(v) for v in [(head[x] - mid) @ lat for x in o] if abs(v) > .04 * H), 0.)
    arms = None
    while True:                                                                # up the spine to the bone where both arms leave
        k = [c for c in kids[spine[-1]] if has[c] and c not in legs and way(c) > .15 * H]; high = [c for c in k if down[c] > lo + .22 * H]; k = high or k      # a cape reaches down, an arm does not
        q = {c: first(c) for c in k}; A, Bb = max(k, key=q.get, default=None), min(k, key=q.get, default=None)
        if k and A != Bb and q[A] > .04 * H and q[Bb] < -.04 * H and arms is None:
            arms = (A, Bb)
        rest = [c for c in kids[spine[-1]] if has[c] and c not in legs and (not arms or c not in arms)]
        if not rest or (arms and len(spine) > 40):
            break
        spine.append(max(rest, key=lambda c: (top_z[c], load[c])))
        if len(spine) > 60:
            break
    if arms is None:
        return {}
    chest = max((j for j, c in enumerate(spine) if arms[0] in kids[c]), default=0); above = spine[chest + 1:]
    if not above:
        return {}
    got['spine'] = spine[1:chest + 1]; hd = min(above, key=lambda c: abs(head[c][2] - (lo + .885 * H)) + (0 if load[c] > 0 else .1 * H)); j = crown(above, above.index(hd), load, kids); got['head'] = above[j]
    if j:
        got['neck'] = above[0]
    for name, i, sgn in (('a', arms[0], 1), ('b', arms[1], -1)):
        p = [i]
        while any(has[c] for c in kids[p[-1]]):                                # the longest way through the arm
            p.append(max((c for c in kids[p[-1]] if has[c]), key=lambda c: way(c) + np.linalg.norm(head[c] - head[p[-1]])))
        arc = np.r_[0, np.cumsum([np.linalg.norm(head[p[j]] - head[p[j - 1]]) for j in range(1, len(p))])]; y = [abs((head[x] - mid) @ lat) for x in p]
        s0 = min(range(max(1, len(p) - 2)), key=lambda j: abs(y[j] - .11 * H)); fan = [len([c for c in kids[x] if has[c]]) for x in p]; hand = max((j for j in range(2, len(p)) if fan[j] >= 3 and arc[j] - arc[s0] > .13 * H), key=lambda j: fan[j], default=None)
        if hand in (2, 3):                                                     # (collar bone,) upper arm, forearm, hand
            s0 = hand - 2
        if hand is None:                                                       # no fingers: shoulder, elbow, hand by the lengths of an arm
            hand = min(range(s0 + 1, len(p)), key=lambda j: abs(arc[j] - arc[s0] - .285 * H)) if len(p) > s0 + 1 else None
        if hand is None or hand - s0 < 2:
            return {}
        el = min(range(s0 + 1, hand), key=lambda j: abs((arc[j] - arc[s0]) / (arc[hand] - arc[s0]) - .52)); side[name].update(shoulder=p[s0], elbow=p[el], wrist=p[hand])
        if s0:
            side[name]['clavicle'] = p[s0 - 1]
        fs = [c for c in kids[p[hand]] if has[c]]
        if len(fs) == 5:                                                       # the thumb starts nearest the wrist, the others lie in a row beside it
            q = {c: path(c, lambda v: np.linalg.norm(v - head[p[hand]])) for c in fs}; th = min(fs, key=lambda c: np.linalg.norm(head[c] - head[p[hand]]) + np.linalg.norm(ends[q[c][-1]] - head[p[hand]])); row = [c for c in fs if c != th]; K = head[row]; ax = np.linalg.svd(K - K.mean(0))[2][0]; ax = ax * np.sign(ax @ (head[th] + ends[q[th][-1]] - 2 * K.mean(0))); row = sorted(row, key=lambda c: -(head[c] @ ax))
            for f, c in zip(FINGERS, [th] + row):                              # bones inside the palm carry no skin
                side[name].update({'%s%d' % (f, j + 1): x for j, x in enumerate(([x for x in q[c] if load[x] > 0] or q[c])[:3])})
    # left and right: the one on the left of the way the feet point (settled later by the feet, here only a guess)
    for s, name in (('le', 'a'), ('ri', 'b')):
        for k, i in side[name].items():
            got['j_%s_%s_%s' % (k[:-1], s, k[-1]) if k[-1].isdigit() else 'j_%s_%s' % (k, s)] = i
    got['guessed'] = True
    return got


# ------------------------------------------------------------------------------------------------ joints
unit = lambda v: v / (np.linalg.norm(v) + 1e-12)


def places(B, got, ms):
    """{joint: place} in the file's own room. A bone without a place (its skeleton is not in the file) lies where the skin changes from one bone to the next"""
    J = {k: B['head'][i].copy() for k, i in got.items() if isinstance(i, (int, np.integer)) and not isinstance(i, bool) and not np.isnan(B['head'][i]).any()}
    if any(np.isnan(B['head'][i]).any() for k, i in got.items() if k in ('j_knee_le', 'j_shoulder_le', 'head')):
        P, w = np.concatenate([m['vp'] for m in ms]), sparse.vstack([m['w'] for m in ms]).tocsc(); rows = carry_groups(B, got, w)
        def between(a, b):
            q = rows[a] * rows[b]; s = q.sum()
            return (P * q[:, None]).sum(0) / s if s > 1e-3 else None
        H = np.ptp(P[:, 2]); mean = lambda k: (P * rows[k][:, None]).sum(0) / max(rows[k].sum(), 1e-9)
        for s in SIDES:
            for a, b, k in (('torso', 'hip_' + s, 'j_hip_'), ('hip_' + s, 'knee_' + s, 'j_knee_'), ('knee_' + s, 'ankle_' + s, 'j_ankle_'), ('ankle_' + s, 'ball_' + s, 'j_ball_'), ('torso', 'shoulder_' + s, 'j_shoulder_'), ('shoulder_' + s, 'elbow_' + s, 'j_elbow_'), ('elbow_' + s, 'wrist_' + s, 'j_wrist_')):
                v = between(a, b) if a in rows and b in rows else None
                if v is not None:
                    J[k + s] = v
        v = between('torso', 'neck') if 'neck' in rows else None; q = between('neck', 'head') if 'neck' in rows else between('torso', 'head') if 'head' in rows else None
        if q is not None:
            J['head'] = q
        if v is not None:
            J['neck'] = v
        J.pop('pelvis', None)
    return J


def carry_groups(B, got, w):
    rows, W = {}, [word(n) for n in B['name']]; one = {i: k for k, i in got.items() if isinstance(i, (int, np.integer)) and not isinstance(i, bool)}; short = lambda k: k[2:] if k.startswith('j_') else k
    for i, (k, s, _n, _soft) in enumerate(W):
        c = np.asarray(w[:, i].todense()).ravel()
        if not c.any():
            continue
        if i in one and one[i] not in ('pelvis', 'neck', 'head'):
            key = short(one[i]); key = 'wrist_' + s if key.split('_')[0] in FINGERS else key
        elif k in ('neck', 'head'):
            key = k
        elif k in FINGERS and s:
            key = 'wrist_' + s
        elif s and k.strip('?') in ('hip', 'knee', 'ankle', 'ball', 'shoulder', 'elbow', 'wrist'):
            key = k.strip('?') + '_' + s
        else:
            key = 'torso' if k in ('spine', 'pelvis', 'clavicle') else None
        if key and key.startswith('clavicle'):
            key = 'torso'
        if key:
            rows[key] = rows.get(key, 0) + c
    return rows


def stand_up(ms, J):
    """turn and size: x forward, y left, feet on 0, 183 cm high. The way forward comes from the feet, never from the file. Changes ms and J -> (J, sides were swapped)"""
    mid = lambda k: (J[k + 'le'] + J[k + 'ri']) / 2; up = unit((J.get('neck', J.get('head')) if ('neck' in J or 'head' in J) else mid('j_shoulder_')) - mid('j_hip_')); i = int(np.abs(up).argmax())
    if abs(up[i]) > .8:                                                        # a leaning man still stands on a floor
        up = np.eye(3)[i] * np.sign(up[i])
    lat = unit(J['j_hip_le'] - J['j_hip_ri']) + unit(J['j_shoulder_le'] - J['j_shoulder_ri']); lat = unit(lat - (lat @ up) * up); fwd = np.cross(lat, up)
    P, w = np.concatenate([m['vp'] for m in ms]), np.zeros(3)
    for s in SIDES:                                                            # the foot sticks out to the front
        K, A = J['j_knee_' + s], J['j_ankle_' + s]; L = np.linalg.norm(K - A); d = P - A; z = d @ up; r = d - z[:, None] * up; q = (z < .12 * L) & (z > -.6 * L) & (np.linalg.norm(r, axis=1) < .75 * L)
        if q.sum() > 8:
            c = r[q]; a = c[c @ fwd > 0], c[c @ fwd <= 0]; w += fwd * ((np.percentile(c @ fwd, 97) + np.percentile(c @ fwd, 3)) / L)
        if 'j_ball_' + s in J:
            w += .5 * (J['j_ball_' + s] - A) / L
    swap = w @ fwd < 0
    if swap:                                                                   # the file calls the sides as the viewer sees them, or they were only guessed
        J = {(other(k) if re.search('_(le|ri)', k) else k): v for k, v in J.items()}; lat = -lat; fwd = -fwd
    R = np.stack([fwd, lat, up])
    J = {k: R @ v for k, v in J.items()}
    for m in ms:
        m['vp'], m['vn'] = m['vp'] @ R.T, m['vn'] @ R.T
    return J, bool(swap)


def size_up(ms, J, high=183., skull=None):
    P = np.concatenate([m['vp'] for m in ms]); f = min(J['j_ankle_le'][2], J['j_ankle_ri'][2]); lo = np.percentile(P[P[:, 2] < f + 1e-9][:, 2], .5) if (P[:, 2] < f).sum() > 50 else P[:, 2].min(); head = J['j_head']; H0 = head[2] - lo
    q = P[(np.linalg.norm(P[:, :2] - head[:2], axis=1) < .16 * H0) & (P[:, 2] > head[2])]; q = skull if skull is not None and len(skull) > 20 else q; top = np.percentile(q[:, 2], 99.5) if len(q) > 20 else P[:, 2].max(); top = min(top, lo + 1.75 * H0)
    c = A3([(J['j_hip_le'][0] + J['j_hip_ri'][0]) / 2, (J['j_hip_le'][1] + J['j_hip_ri'][1]) / 2, lo]); k = high / (top - lo)
    for m in ms:
        m['vp'] = (m['vp'] - c) * k
    return {n: (v - c) * k for n, v in J.items()}, k


def complete(ms, J):
    """the joints every file must have, in cm on the stand: hips' middle, neck, toes and the first finger row, where the file has none"""
    J['j_mainroot'] = (J['j_hip_le'] + J['j_hip_ri']) / 2; sh = (J['j_shoulder_le'] + J['j_shoulder_ri']) / 2; P = np.concatenate([m['vp'] for m in ms])
    if 'j_neck' not in J or not sh[2] - 4 < J['j_neck'][2] < J['j_head'][2] - 2 or np.linalg.norm(J['j_neck'] - J['j_head']) > 34:
        J['j_neck'] = sh * .45 + J['j_head'] * .55; J['j_neck'][2] = np.clip(J['j_head'][2] - 9, sh[2] + 2, J['j_head'][2] - 3)
    v = J['j_neck'] - J['j_head']
    if np.linalg.norm(v) > 14:                                                 # a long neck: BO7's is short, so the trunk gives way too, evenly
        J['j_neck'] = J['j_head'] + v * 14 / np.linalg.norm(v)
    for s in SIDES:
        A, k = J['j_ankle_' + s], J['j_knee_' + s]; q = P[(P[:, 2] < A[2]) & (np.linalg.norm(P[:, :2] - A[:2], axis=1) < 30)]
        b = J.get('j_ball_' + s)
        if b is None or b[2] > A[2] or np.linalg.norm((b - A)[:2]) < 4:
            d = unit((q.mean(0) - A) * (1, 1, 0)) if len(q) > 8 and np.linalg.norm((q.mean(0) - A)[:2]) > 1 else A3([1., 0, 0]); d = unit(d + (.5, 0, 0)); J['j_ball_' + s] = A3([*(A + d * 13)[:2], min(3.3, A[2] * .4)])
        W, E = J['j_wrist_' + s], J['j_elbow_' + s]; row = [J.get('j_%s_%s_1' % (f, s)) for f in FINGERS[1:]]
        if row[1] is not None:
            J['mid_' + s] = row[1]
        elif any(x is not None for x in row):
            J['mid_' + s] = np.mean([x for x in row if x is not None], 0)
        else:                                                                  # no fingers in the file: the middle of the skin beyond the wrist
            a = unit(W - E); d = P - W; t = d @ a; q = d[(t > 2) & (t < 24) & (np.linalg.norm(d - t[:, None] * a, axis=1) < 11)]
            J['mid_' + s] = W + (unit(unit(q.mean(0)) + a * .5) if len(q) > 12 else a) * 8.6
        if row[0] is not None and (row[3] is not None or row[2] is not None):
            J['index_' + s], J['pinky_' + s] = row[0], row[3] if row[3] is not None else row[2]
    return J


def human(J, H=183.):
    """'' or what is not like a human body, on the stand of 183 cm"""
    gone = [n for n in NEED if n not in J]
    if gone:
        return 'no ' + ', '.join(n.replace('j_', '').replace('_le', ' left').replace('_ri', ' right') for n in gone[:3])
    hip, z = J['j_mainroot'][2], lambda n: J[n][2]; L = lambda a, b: np.linalg.norm(J[a] - J[b])
    if not .22 * H < hip < .68 * H or not hip + .1 * H < z('j_neck') < z('j_head') < H:
        return 'hips, neck and head are not over each other'
    for s in SIDES:
        a, b = L('j_hip_' + s, 'j_knee_' + s), L('j_knee_' + s, 'j_ankle_' + s); c, d = L('j_shoulder_' + s, 'j_elbow_' + s), L('j_elbow_' + s, 'j_wrist_' + s)
        if not (z('j_ankle_' + s) < z('j_knee_' + s) < z('j_hip_' + s) and z('j_ankle_' + s) < .2 * H and .4 < a / b < 2.5):
            return 'the legs do not stand'
        if not (.3 < c / max(d, 1e-6) < 3.3 and .13 * H < c + d < .75 * H):
            return 'the arms have no human lengths'
        if abs(J['j_shoulder_' + s][1] - J['j_neck'][1]) < .02 * H:
            return 'the shoulders are not beside the neck'
    if J['j_shoulder_le'][1] < J['j_shoulder_ri'][1] or J['j_hip_le'][1] < J['j_hip_ri'][1]:
        return 'left and right cross'
    return ''


# ------------------------------------------------------------------------------------------------ joints of a body without any skeleton: from its shape
def strew(P3, h):
    """points all over the triangles, a few on every square of h"""
    n = np.minimum(np.linalg.norm(np.cross(P3[:, 1] - P3[:, 0], P3[:, 2] - P3[:, 0]), axis=1) / h ** 2 * 3 + 3, 5000).astype(int); i = np.repeat(np.arange(len(P3)), n)
    return np.einsum('nk,nkj->nj', np.random.default_rng(3).dirichlet([1, 1, 1], len(i)), P3[i])


def solid(P3, h=1.3):
    """the body as filled little cubes -> (corner, cubes); P3 = triangles"""
    P = strew(P3, h); lo = P.min(0) - 3 * h; q = ((P - lo) / h).astype(int); G = np.zeros(q.max(0) + 4, bool); G[tuple(q.T)] = True
    vote = sum(np.stack([ndimage.binary_fill_holes(np.take(G, i, ax)) for i in range(G.shape[ax])], ax).astype(int) for ax in range(3))
    return lo, G | (vote >= 2)


def graph(G, h):
    idx = np.full(G.shape, -1); idx[G] = np.arange(G.sum()); at, E = np.argwhere(G), []
    for d in [(a, b, c) for a in (-1, 0, 1) for b in (-1, 0, 1) for c in (-1, 0, 1) if (a, b, c) > (0, 0, 0)]:
        q = at + d; ok = (q >= 0).all(1) & (q < G.shape).all(1); j = np.full(len(at), -1); j[ok] = idx[tuple(q[ok].T)]; ok = j >= 0
        E.append((np.flatnonzero(ok), j[ok], np.full(ok.sum(), np.linalg.norm(d) * h)))
    a, b, w = (np.concatenate(x) for x in zip(*E))
    return at, sparse.csr_matrix((w, (a, b)), (len(at),) * 2)


def _why(n):
    by_shape.why = n                                                           # which test said no (for the tests)


def by_shape(ms, h=1.8):
    """joints of a standing body with free arms, measured on its shape. Turns ms (x forward) and sizes them. -> J or None"""
    P = np.concatenate([m['vp'] for m in ms]); s = np.ptp(P, 0)
    for ax in ([2, 1, 0] if s[2] > .6 * s.max() else [int(s.argmax())]):       # the way up: tall, and the same on both sides
        break
    up = 2 if s[2] > .75 * max(s[0], s[1]) else int(s.argmax()); R = {2: np.eye(3), 1: A3([[1, 0, 0], [0, 0, -1], [0, 1, 0]]), 0: A3([[0, 0, -1], [0, 1, 0], [1, 0, 0]])}[up].astype(float); P = P @ R.T; lo, hi = P.min(0), P.max(0); k = 183 / (hi[2] - lo[2]); c = (lo + hi) / 2; c[2] = lo[2]
    P = (P - c) * k; F, n0 = [], 0
    for m in ms:
        F.append(m['f'] + n0); n0 += len(m['vp'])
    D = strew(P[np.concatenate(F)], 3.); top = D[(D[:, 2] > 120) & (D[:, 2] < 170)]
    if len(top) < 30:
        return _why(1)
    if np.ptp(np.percentile(top[:, 0], [1, 99])) > np.ptp(np.percentile(top[:, 1], [1, 99])):                                                        # broad from front to back: it looks along y
        Q = A3([[0, 1., 0], [-1, 0, 0], [0, 0, 1]]); R, P, D = Q @ R, P @ Q.T, D @ Q.T
    foot = D[D[:, 2] < 7]; shin = D[(D[:, 2] > 14) & (D[:, 2] < 24)]; f = np.median(foot[:, 0]) - np.median(shin[:, 0]) + ((np.percentile(foot[:, 0], 98) - np.median(shin[:, 0])) + (np.percentile(foot[:, 0], 2) - np.median(shin[:, 0]))) if len(foot) > 9 and len(shin) > 9 else 0
    if abs(f) < .8:
        return _why(2)                                                            # no feet to see
    if f < 0:
        Q = np.diag([-1., -1, 1]); R, P, D = Q @ R, P @ Q.T, D @ Q.T
    n0 = 0
    for m in ms:
        n = len(m['vp']); m['vp'] = P[n0:n0 + n]; m['vn'] = m['vn'] @ R.T; n0 += n
    lo, G = solid(np.concatenate([m['vp'][m['f']] for m in ms]), h); lab, _n = ndimage.label(G, np.ones((3, 3, 3))); G = lab == np.bincount(lab.ravel())[1:].argmax() + 1; y = lambda j: lo[1] + (j + .5) * h; xx = lambda i: lo[0] + (i + .5) * h; zi = lambda z: int((z - lo[2]) / h)
    mid_y = float(np.median(D[D[:, 2] > 90][:, 1])); J = {}
    def cut(z, ymin, ymax):
        i, j = np.nonzero(G[:, :, zi(z)]); q = (y(j) > ymin) & (y(j) < ymax)
        return A3([xx(i[q]).mean(), y(j[q]).mean(), z]) if q.sum() > 3 else None
    crotch = None
    for z in np.arange(16, 112, h):                                            # up between the legs until they are one
        col = G[:, :, zi(z)].any(0); jm = int((mid_y - lo[1]) / h)
        if col[max(0, jm - 1):jm + 2].all():
            crotch = z; break
    if crotch is None or crotch < 18:
        return _why(3)
    hem = crotch if crotch < 62 else 0; crotch = 80. if hem else crotch; hz = float(np.clip(crotch + 7, 94, 100))      # a skirt to the knees hides where the legs part
    for s, sg in zip(SIDES, (1, -1)):
        k_, an = cut((hz + 11) / 2, *((mid_y, mid_y + 40) if sg > 0 else (mid_y - 40, mid_y))), cut(11.5, *((mid_y, mid_y + 50) if sg > 0 else (mid_y - 50, mid_y)))
        c = cut(hz + 6, mid_y - 16, mid_y + 16)
        if c is None or k_ is None or an is None:
            return _why(4)
        if hem:
            k_ = A3([(c[0] + an[0]) / 2 + 1, mid_y + sg * (10 + abs(an[1] - mid_y)) / 2, k_[2]])
        J['j_hip_' + s] = A3([c[0], mid_y + sg * float(np.clip(abs(k_[1] - mid_y) * .7 + 1, 8, 11)), hz]); J['j_knee_' + s], J['j_ankle_' + s] = k_, an
    at, A = graph(G, h); V = lo + (at + .5) * h; depth = ndimage.distance_transform_edt(G)[G]; pe = int(np.linalg.norm(V - ((J['j_hip_le'] + J['j_hip_ri']) / 2 + (0, 0, 12)), axis=1).argmin())
    dist = csgraph.dijkstra(A, directed=False, indices=pe); dist[~np.isfinite(dist)] = 0; A = A.tocoo(); A = sparse.csr_matrix((A.data * (1 + 6 / np.minimum(depth[A.row], depth[A.col]) ** 2), (A.row, A.col)), A.shape)
    slim = {z: np.ptp(np.nonzero(G[:, max(0, zi_y0):zi_y1, zi(z)].any(0))[0]) if G[:, max(0, zi_y0):zi_y1, zi(z)].any() else 99 for zi_y0, zi_y1 in [(int((mid_y - 22 - lo[1]) / h), int((mid_y + 22 - lo[1]) / h))] for z in np.arange(143, 163, h)}
    nz = min(slim, key=lambda z: (slim[z], abs(z - 153))); q = cut(nz, mid_y - 9, mid_y + 9)
    if q is None:
        return _why(5)
    J['j_neck'] = A3([q[0] - 1, mid_y, float(np.clip(nz - 1, 147, 153))]); J['j_head'] = J['j_neck'] + (1.5, 0, 8.)
    for s, sg in zip(SIDES, (1, -1)):
        side = (V[:, 1] - mid_y) * sg; hand = (side > 14) & (V[:, 2] > 55) & (V[:, 2] < 175)
        if not hand.any():
            return _why(6)
        tip = int(np.flatnonzero(hand)[(dist[hand] + .6 * side[hand]).argmax()]); chest = int(np.linalg.norm(V - (J['j_neck'][0], mid_y, J['j_neck'][2] - 12), axis=1).argmin())
        _d, pr = csgraph.dijkstra(A, directed=False, indices=tip, return_predecessors=True); p = [chest]
        while pr[p[-1]] >= 0 and len(p) < 4000:
            p.append(pr[p[-1]])
        L = V[p[::-1]]; L = ndimage.uniform_filter1d(L, 7, axis=0, mode='nearest'); arc = np.r_[0, np.cumsum(np.linalg.norm(np.diff(L, axis=0), axis=1))]; o = (L[:, 1] - mid_y) * sg; q = np.flatnonzero(o < 20)
        if not len(q) or arc[q[0]] < 38:                                       # hand and body are one piece: the arms lie on the body
            return _why(7)
        S = L[q[0]]; T = arc[q[0]]; S[2] = min(max(S[2], J['j_neck'][2] - 16), J['j_neck'][2] - 6); back = lambda t: A3([np.interp(T * (1 - t), arc, L[:, k]) for k in range(3)])
        J['j_shoulder_' + s], J['j_elbow_' + s], J['j_wrist_' + s] = S, back(.40), back(.765)
    for a, b in zip(ARM + LEG[:3], ARM + LEG[:3]):                             # both sides alike, as a body stands that was made to be moved
        d = J[a + 'le'] - (0, mid_y, 0) - (J[a + 'ri'] - (0, mid_y, 0)) * (1, -1, 1)
        if np.linalg.norm(d) > 16:
            return _why(8)
    if hem:
        J['hem'] = A3([0, 0, hem])
    return J


def near(ms, J, h=1.3, power=6):
    """how near every corner lies to each limb, measured INSIDE the body: a hand beside the hip stays a hand. -> per corner torso, head, arms, legs"""
    lo, G = solid(np.concatenate([m['vp'][m['f']] for m in ms]), h); at, A = graph(G, h); t = cKDTree(lo + (at + .5) * h); N, S1, S2, R = J['j_neck'], J['j_shoulder_le'], J['j_shoulder_ri'], J['j_mainroot']; top = (S1 + S2) / 2
    line = lambda *p: np.concatenate([np.linspace(a, b, max(2, int(np.linalg.norm(A3(b) - a) / .6))) for a, b in zip(p[:-1], p[1:])])
    col = lambda S, hip, f: line(R + f * (hip - R) * (0, 1, 0), top + f * .62 * (S - top) + (0, 0, -6), N + (0, 0, -3) if f == 0 else top + f * .62 * (S - top) + (0, 0, -1))
    seeds = [np.concatenate([col(S1, J['j_hip_le'], f) for f in (0, .5, 1)] + [col(S2, J['j_hip_ri'], f) for f in (.5, 1)]), line(N, J['j_head'], J['j_head'] + (0, 0, 12))]
    seeds += [line(J['j_shoulder_' + s], J['j_elbow_' + s], J['j_wrist_' + s], J['mid_' + s], 2 * J['mid_' + s] - J['j_wrist_' + s]) for s in SIDES] + [line(J['j_hip_' + s] - (0, 0, 3), J['j_knee_' + s], J['j_ankle_' + s], J['j_ball_' + s]) for s in SIDES]
    P = np.concatenate([m['vp'] for m in ms]); cube, D = t.query(P)[1], []
    for sd in seeds:
        g = csgraph.dijkstra(A, directed=False, indices=np.unique(t.query(sd)[1]), min_only=True)[cube]; away = cKDTree(sd).query(P)[0]; D.append(np.maximum(np.where(np.isfinite(g), g, away * 1.5), away))
    w = 1 / (A3(D).T + .8) ** power
    return w / w.sum(1)[:, None]


# ------------------------------------------------------------------------------------------------ weights
def weld(ms, tol=.05):
    """corners at one place count as one -> (number of every corner's place, faces over places)"""
    P = np.concatenate([m['vp'] for m in ms]); _u, q = np.unique(np.round(P / tol).astype(np.int64), axis=0, return_inverse=True); q = q.reshape(-1); F, k = [], 0
    for m in ms:
        F.append(q[m['f'] + k]); k += len(m['vp'])
    return P, q, np.concatenate(F)


def links(F, n):
    e = np.concatenate([F[:, [0, 1]], F[:, [1, 2]], F[:, [2, 0]]]); e = np.concatenate([e, e[:, ::-1]]); e = e[e[:, 0] != e[:, 1]]; A = sparse.csr_matrix((np.ones(len(e)), e.T), (n, n)); A.data[:] = 1
    return A


def smooth(ms, W, rounds=4):
    _P, q, F = weld(ms); n = q.max() + 1; A = links(F, n) + sparse.eye(n); A = sparse.diags(1 / np.asarray(A.sum(1)).ravel()) @ A; Y = np.zeros((n, W.shape[1])); Y[q] = W
    for _ in range(rounds):
        Y = A @ Y
    return Y[q]


def ramp(t):
    t = np.clip(t, 0, 1)
    return t * t * (3 - 2 * t)


_F3 = [((T3[n] - T3['j_mainroot']) @ (T3['j_neck'] - T3['j_mainroot'])) / ((T3['j_neck'] - T3['j_mainroot']) @ (T3['j_neck'] - T3['j_mainroot'])) for n in TORSO]


def split(P, L, J):
    """limb shares -> bones: past the plane through a joint the next bone takes over, softly"""
    W = np.zeros((len(P), len(BONES))); R, N, H = J['j_mainroot'], J['j_neck'], J['j_head']; t = (P - R) @ (N - R) / ((N - R) @ (N - R)); f = _F3
    tt = np.interp(t, [0.] + [(f[i] + (f[i + 1] if i < 3 else .75)) / 2 for i in (1, 2, 3)], [0, 1, 2, 3])
    for i, n in enumerate(TORSO):
        W[:, AT[n]] = L[:, 0] * np.clip(1 - np.abs(tt - i), 0, 1)
    for s in SIDES:                                                             # the top of the shoulder follows the clavicle
        S = J['j_shoulder_' + s]; y = (P - N) @ (S - N) / ((S - N) @ (S - N)); k = ramp((y - .25) / .7) * ramp((P[:, 2] - S[2] + 14) / 12) * .8
        for n in TORSO:
            mv = W[:, AT[n]] * k; W[:, AT[n]] -= mv; W[:, AT['j_clavicle_' + s]] += mv
    k = ramp(((P - H) @ A3([.5, 0, 1.]) + 3) / 5); W[:, AT['j_head']] += L[:, 1] * k; W[:, AT['j_neck']] += L[:, 1] * (1 - k)
    for q, names, r in ((2, ARM, (9, 5)), (4, LEG, (10, 6, 5))):
        for j, s in enumerate(SIDES):
            p = [J[n + s] for n in names]; left = L[:, q + j].copy()
            for i in range(1, len(p)):
                a = unit(p[i] - p[i - 1]); b = (p[i + 1] if i + 1 < len(p) else J['mid_' + s] if q == 2 else p[i] + (1, 0, 0)) - p[i]; d = unit(a + unit(b)); k = ramp(((P - p[i]) @ d) / r[i - 1] + .5); W[:, AT[names[i - 1] + s]] += left * (1 - k); left = left * k
            W[:, AT[names[-1] + s]] += left
    return W


def cloth(P, J, span=40, wide=24, skirt=False):
    """weights of a cape or a skirt, from the place alone: it hangs on chest and hips; what lies before and beside the legs goes with them, the cape behind only a little"""
    L = np.zeros((len(P), 6)); L[:, 0] = 1; W = split(P, L, J); z, R = P[:, 2], J['j_mainroot']; legs = 1. if skirt else .3 + .6 * ramp((P[:, 0] - R[0] + 14) / 12); k = ramp((R[2] - 5 - z) / span) * legs; side = ramp((P[:, 1] - R[1]) / wide + .5); W *= (1 - k)[:, None]
    low = ramp((J['j_knee_le'][2] + 8 - z) / 24) * legs                          # the hem goes with the lower legs, or the boots come through
    for s, q in zip(SIDES, (side, 1 - side)):
        W[:, AT['j_hip_' + s]] += k * q * (1 - low); W[:, AT['j_knee_' + s]] += k * q * low
        S = J['j_shoulder_' + s]; q = ramp(1 - np.linalg.norm((P - S) * (1, 1, .7), axis=1) / 22) * .35; W *= (1 - q)[:, None]; W[:, AT['j_shoulder_' + s]] += q
    return W


def carry(B, got, J, H=183.):
    """every bone of the file -> its shares on BO3's bones (n x bones) and how much of it is hanging cloth (n)"""
    n = len(B['name']); M, cl, done = np.zeros((n, len(BONES))), np.zeros(n), np.zeros(n, bool); kids, _d, order = tree(B); head = B['at']; W = [word(x) for x in B['name']]
    for k, i in got.items():
        if k.startswith('j_') and k in AT:
            M[i, AT[k]] = 1; done[i] = True
        elif k in ('neck', 'head'):
            M[i, AT['j_' + k]] = 1; done[i] = True
    r, top = J['j_mainroot'], J['j_neck']; up = top - r
    def trunk(i):
        c = [q for q in kids[i] if not np.isnan(head[q]).any()]; e = max((head[q] for q in c if (head[q] - head[i]) @ up > 0), key=lambda v: (v - head[i]) @ up, default=head[i]); t = float(((head[i] + e) / 2 - r) @ up / (up @ up))
        x = np.interp(t, [0.] + [(_F3[j] + (_F3[j + 1] if j < 3 else .75)) / 2 for j in (1, 2, 3)], [0, 1, 2, 3])
        for j, b in enumerate(TORSO):
            M[i, AT[b]] = max(0, 1 - abs(x - j))
    pel = got.get('pelvis', -1); line = set()
    for k in ('neck', 'head', 'j_clavicle_le', 'j_shoulder_le', 'j_shoulder_ri'):
        if k in got:
            u = up_chain(B, got[k])[1:]; line |= set(u[:u.index(pel)]) if pel in u else {i for i in u if W[i][0] == 'spine'}
    line |= set(i for i in got.get('spine', [])); floor = set()
    if 'neck' in got and 'head' in got:                                        # neck_02 between neck_01 and head
        u = up_chain(B, got['head'])[1:]
        for i in u[:u.index(got['neck'])] if got['neck'] in u else ():
            if not done[i]:
                M[i, AT['j_neck']] = 1; done[i] = True
    for i in {i for k in ('pelvis', 'neck', 'head', 'j_hip_le', 'j_hip_ri', 'j_shoulder_le', 'j_shoulder_ri') if k in got for i in up_chain(B, got[k])[1:]} - line:      # what carries hips or chest is never a limb: a bone in the trunk is trunk, one on the floor (root) only holds the others
        if not done[i] and not np.isnan(head[i]).any():
            t = float((head[i] - r) @ up / (up @ up))
            if -.2 < t < 1.05 and np.linalg.norm(head[i] - r - t * up) < 30:
                line.add(i)
            else:
                M[i, AT['j_mainroot']] = 1; done[i] = True; floor.add(i)
    seg = [(k, J[k], J[X.NEXT[k]] if X.NEXT.get(k) in J else J[k]) for k in ('j_mainroot', 'j_spine4', 'j_neck', 'j_head') + tuple(x + s for x in LEG for s in SIDES) if k in J] + [('j_spine4', r + up * .5, top)]
    def nearest(p):
        best = min(seg, key=lambda q: np.linalg.norm(p - (q[1] + np.clip((p - q[1]) @ (q[2] - q[1]) / max((q[2] - q[1]) @ (q[2] - q[1]), 1e-9), 0, 1) * (q[2] - q[1]))))
        return AT[best[0]]
    if pel >= 0 and not done[pel]:
        M[pel, AT['j_mainroot']] = 1; done[pel] = True
    for i in line:
        if not done[i] and not np.isnan(head[i]).any():
            trunk(i); done[i] = True
    heads = {i for i in range(n) if done[i] and M[i, AT['j_head']] > .5}
    for i in order:
        if done[i]:
            continue
        p = B['parent'][i]; k, s, num, soft = W[i]; key = 'j_%s_%s' % (k.strip('?').replace('arm', 'shoulder'), s)
        if np.isnan(head[i]).any():                                            # only a weight group: by its word
            key = {'spine': 'j_spine4', 'pelvis': 'j_mainroot', 'neck': 'j_neck', 'head': 'j_head'}.get(k, 'j_wrist_' + s if k in FINGERS else key)
            if k == 'spine':
                key = TORSO[min(3, 1 + num)]
            if key in AT:
                M[i, AT[key]] = 1
            elif CLOTH.search(B['name'][i]):
                cl[i] = 1
            else:
                M[i] = -1                                                      # nothing known: the skin beside it decides
        elif soft and key in AT and s:                                         # thigh twist bones that hang on the hips
            M[i, AT[key]] = 1
        elif p >= 0 and done[p] and (M[p].any() or cl[p]):
            M[i], cl[i] = M[p], cl[p]
            if p in floor:                                                     # it hangs on nothing: its own place says where it belongs
                M[i] = 0; M[i, nearest(head[i])] = 1
            if cl[p] == 0 and (p not in floor or CLOTH.search(B['name'][i])) and M[p, [AT[x] for x in TORSO]].sum() > .9 and i not in heads:   # leaves the trunk: a cape, a skirt, or a pouch
                o = [i]
                for x in o:
                    o += kids[x]
                low = min(head[x][2] for x in o)
                if CLOTH.search(B['name'][i]) and (low < r[2] + 12 or len(o) > 2) or (len(o) >= 3 and low < r[2] - 12):
                    cl[i] = 1
        else:
            M[i, nearest(head[i])] = 1
        if (p < 0 or p in floor) and kids[i] and head[i][2] < J['j_ankle_le'][2]:                 # one more root on the floor
            floor.add(i)
        done[i] = True
    return M, cl


def own_weights(ms, M, cl, J, notes):
    """the file's own shares on BO3's bones. Corners without any take those of the skin beside them; a loose piece without any hangs as one on one bone"""
    P, q, F = weld(ms); W, c = [], []
    for m in ms:
        w = m['w']; Y = w @ np.maximum(M, 0); W.append(np.asarray(Y)); c.append(np.asarray(w @ cl).ravel())
    W, c = np.concatenate(W), np.concatenate(c); ok = W.sum(1) + c > .2; n = q.max() + 1; Y, h = np.zeros((n, W.shape[1] + 1)), np.zeros(n, bool); i = np.flatnonzero(ok); Y[q[i]] = np.column_stack([W[i], c[i]]) / (W[i].sum(1) + c[i])[:, None]; h[q[i]] = True; A = links(F, n)
    for _ in range(80):
        g = A @ h.astype(float); new = ~h & (g > 0)
        if not new.any():
            break
        Y[new] = (A @ (Y * h[:, None]))[new] / g[new, None]; h |= new
    X_ = np.zeros((n, 3)); X_[q] = P
    if not h.all():                                                            # helmet, pouch, holster: one bone, that of the nearest skin
        part = csgraph.connected_components(A, directed=False)[1]; good, away = np.flatnonzero(h), []; t = cKDTree(X_[good]); arm = [AT[x + s] for x in ARM for s in SIDES]
        for k in np.unique(part[~h]):
            i = np.flatnonzero(part == k); d, j = t.query(X_[i], 6)
            if d.min() > 7:
                away.append(k); continue
            v = np.zeros(Y.shape[1]); np.add.at(v, np.arange(Y.shape[1]), (Y[good[j]] / (d[..., None] + .5)).sum((0, 1))); b = X_[i]; hc = J['j_head'] + (0, 0, 9)
            if np.linalg.norm(b.mean(0) - hc) < 17 and b[:, 2].min() > J['j_neck'][2] - 9:
                v[:] = 0; v[AT['j_head']] = 1
            for s in SIDES:                                                    # a pouch beside a hand that hangs down belongs to the hip: on an arm goes only what lies around it
                if np.linalg.norm(off_arm(b.mean(0)[None], J, s)) > (13 if b[:, 2].mean() > J['j_shoulder_' + s][2] - 14 else 5.5):
                    v[[j for j, x in enumerate(BONES) if x.endswith(s) and x.startswith(ARM) or re.search('_%s_[123]' % s, x)]] = 0
            if not v.any():
                v[AT['j_mainroot' if b[:, 2].mean() < J['j_mainroot'][2] + 14 else 'j_spine4']] = 1
            one = int(v[:-1].argmax()); Y[i] = 0
            if v[-1] > v[one] or (CLOTH.search(' '.join({m['mesh'] for m in ms}))) and np.ptp(b[:, 2]) > 60:
                Y[i, -1] = 1
            else:
                Y[i, one] = 1
        notes.append('%d loose points without a bone hang on the nearest one' % (~h).sum()); out = np.isin(part, away)[q]; i = 0
        if out.any():
            notes.append('%d points left out: they float beside the body' % out.sum())
            for m in ms:
                k = len(m['vp']); m['out'] = out[i:i + k]; i += k
    part, c, r = csgraph.connected_components(A, directed=False)[1], Y[:, -1] > .3, J['j_mainroot']; low = c & (X_[:, 2] < r[2] - 12); skirt = np.zeros(n, bool)
    for k in np.unique(part[low]):                                             # a skirt goes all around the legs, a cape hangs behind them
        i = low & (part == k); skirt[part == k] = (X_[i, 0] > r[0] + 5).mean() > .2
    Y, skirt = Y[q], skirt[q]; i = 0
    for m in ms:
        k = len(m['vp']); w = Y[i:i + k]; s = skirt[i:i + k, None]; i += k; m['flat'] = w[:, -1].copy(); m['W'] = w[:, :-1] + (np.where(s, cloth(m['vp'], J, skirt=True), cloth(m['vp'], J)) * w[:, -1:] if w[:, -1].any() else 0)
        if 'out' in m:
            o = m.pop('out')
            if o.any():
                take(m, ~o[m['f']].any(1))


# ------------------------------------------------------------------------------------------------ the pose: the body limb by limb on BO3's joints
def axes(a, pole):
    a = unit(a); p = pole - (pole @ a) * a
    if np.linalg.norm(p) < 1e-3 * (np.linalg.norm(pole) + 1e-9):
        p = np.cross(a, (0, 0, 1.)) if abs(a[2]) < .9 else np.cross(a, (0, 1., 0))
    p = unit(p)
    return np.stack([a, p, np.cross(a, p)], 1)


def turn(a, b):
    a, b = unit(a), unit(b); v, c = np.cross(a, b), a @ b
    if c < -.9999:
        p = unit(np.cross(a, (1, 0, 0) if abs(a[0]) < .8 else (0, 1, 0)))
        return 2 * np.outer(p, p) - np.eye(3)
    K = A3([[0, -v[2], v[1]], [v[2], 0, -v[0]], [-v[1], v[0], 0]])
    return np.eye(3) + K + K @ K / (1 + c)


def spin(R0, R1, ax):
    """angle about ax that brings R0 to R1"""
    D = R1 @ R0.T; p = unit(np.cross(ax, (1, 0, 0) if abs(ax[0]) < .8 else (0, 1, 0))); q = D @ p; q = q - (q @ ax) * ax
    return np.arctan2(np.cross(p, q) @ ax, p @ q)


def about(ax, w):
    K = A3([[0, -ax[2], ax[1]], [ax[2], 0, -ax[0]], [-ax[1], ax[0], 0]])
    return np.eye(3)[None] + np.sin(w)[:, None, None] * K + (1 - np.cos(w))[:, None, None] * (K @ K)


def pose(ms, J):
    """every bone is turned, stretched along itself, and mixed by the weights (body_make_sketchfab.py, which made 14 of the heroes, plus fingers). Changes ms"""
    P, N0, flat = (np.concatenate([x(m) for m in ms]) for x in (lambda m: m['vp'], lambda m: m['vn'], lambda m: m.get('flat', np.zeros(len(m['vp'])))))
    W = np.concatenate([m['W'] for m in ms]); W = W / np.maximum(W.sum(1), 1e-9)[:, None]; k = float(np.clip((T3['j_head'][2] - 10) / (J['j_head'][2] - 10), .92, 1.12)); T = {n: v.copy() for n, v in T3.items()}; Xn, Nn = np.zeros_like(P), np.zeros_like(P)
    def put(n, M, a, b, R=None):
        w = W[:, AT[n]]; i = np.flatnonzero(w > 0); M = np.asarray(M); R = M if R is None else R; d, v = P[i] - a, N0[i]
        Xn[i] += w[i, None] * ((np.einsum('nij,nj->ni', M, d) if M.ndim == 3 else d @ M.T) + b); Nn[i] += w[i, None] * (np.einsum('nij,nj->ni', R, v) if R.ndim == 3 else v @ R.T)
    long = lambda a, b, kk: np.eye(3) * kk + (np.linalg.norm(b) / np.linalg.norm(a) - kk) * np.outer(a, a) / (a @ a)
    r, n_, r3, n3 = J['j_mainroot'], J['j_neck'], T['j_mainroot'], T['j_neck']; y = float(np.clip(abs(T['j_shoulder_le'][1] * 2) / max(abs(J['j_shoulder_le'][1] - J['j_shoulder_ri'][1]), 1) / k, 1 / 1.12, 1.12)); R = turn(n_ - r, n3 - r3)
    body = R @ long(n_ - r, n3 - r3, k) @ np.diag([1, y, 1])
    for n in TORSO:
        put(n, body, r, r3, R)
    put('j_head', np.eye(3) * k, J['j_head'], T['j_head'], np.eye(3)); w, v = T['j_head'] - n3, J['j_head'] - n_; put('j_neck', turn(v, w) @ long(v, w, k), n_, n3, turn(v, w))
    for s in SIDES:
        S, E, Q, M_ = (J[x + s] for x in ('j_shoulder_', 'j_elbow_', 'j_wrist_', 'mid_')); S3, E3, Q3, M3 = (T[x + s] for x in ARM + ('j_mid_',) if x != 'j_mid_') if False else (T['j_shoulder_' + s], T['j_elbow_' + s], T['j_wrist_' + s], T['j_mid_%s_1' % s])
        put('j_clavicle_' + s, body, S, .8 * S3 + .2 * (body @ (S - r) + r3), R)
        def out(a, b, c):
            q = b - (a + (c - a) * ((b - a) @ (c - a)) / ((c - a) @ (c - a))); return q if np.linalg.norm(q) > 2.5 else None
        o = out(S, E, Q); o = A3([-1., 0, 0]) if o is None else o; o3 = out(S3, E3, Q3); ix = J['index_' + s] - J['pinky_' + s] if 'index_' + s in J else A3([1., 0, 0]); ix3 = T['j_index_%s_1' % s] - T['j_pinky_%s_1' % s]
        Rq = axes(M3 - Q3, ix3) @ axes(M_ - Q, ix).T; kh = float(np.clip(np.linalg.norm(M3 - Q3) / max(np.linalg.norm(M_ - Q), 1e-6), .8 * k, 1.25 * k)) if 'j_mid_%s_1' % s in J else k; put('j_wrist_' + s, Rq * kh, Q, Q3, Rq)
        for f in FINGERS:
            q = [J['j_%s_%s_%d' % (f, s, i)] for i in (1, 2, 3) if 'j_%s_%s_%d' % (f, s, i) in J]; q3 = [T['j_%s_%s_%d' % (f, s, i)] for i in (1, 2, 3)]; Rf, hold = Rq, False
            for i in range(3):
                n = 'j_%s_%s_%d' % (f, s, i + 1)
                if i >= len(q) or hold:
                    put(n, Rq * kh, Q, Q3, Rq); continue
                a = q[i + 1] - q[i] if i + 1 < len(q) else None
                if a is not None:
                    b = q3[i + 1] - q3[i]; g = np.linalg.norm(b) / max(np.linalg.norm(a), 1e-6)
                    if i == 0 and not .4 < g < 2.5:                            # not a finger like ours: it stays stiff with the hand
                        hold = True; put(n, Rq * kh, Q, Q3, Rq); continue
                    Rf = turn(Rq @ a, b) @ Rq; put(n, Rf @ long(a, b, kh) if .4 < g < 2.5 else Rf * kh, q[i], q3[i], Rf)
                else:
                    put(n, Rf * kh, q[i], q3[i], Rf)
        a, b = E - S, E3 - S3; R0, R1 = turn(a, b), axes(b, o3) @ axes(a, o).T; ax = unit(b); i = W[:, AT['j_shoulder_' + s]] > 0; t = np.clip((P[i] - S) @ a / (a @ a), 0, 1); q = about(ax, t * spin(R0, R1, ax)) @ R0; put('j_shoulder_' + s, q @ long(a, b, k), S, S3, q)
        a, b = Q - E, Q3 - E3; R0, R1 = axes(b, o3) @ axes(a, o).T, axes(b, ix3) @ axes(a, ix).T; ax = unit(b); i = W[:, AT['j_elbow_' + s]] > 0; t = np.clip((P[i] - E) @ a / (a @ a), 0, 1); q = about(ax, t * spin(R0, R1, ax)) @ R0; put('j_elbow_' + s, q @ long(a, b, k), E, E3, q)
        H, K, A, Bl = (J[x + s] for x in LEG); H3, K3, A3_, B3 = (T[x + s] for x in LEG); f, f3 = unit((Bl - A) * (1, 1, 0)), unit((B3 - A3_) * (1, 1, 0)); z = A3([0, 0, 1.]); Rf = axes(f3, z) @ axes(f, z).T
        i = np.flatnonzero(W[:, [AT['j_ankle_' + s], AT['j_ball_' + s]]].sum(1) > .9)
        if len(i) > 12:                                                        # a foot in the air or on its toes (walking pose) is laid down flat
            d = P[i] - A; g = d @ f; lo, hi = np.percentile(g, [1, 99]); w_ = hi - lo; a_, b_ = d[g < lo + .4 * w_, 2].min(), d[g > hi - .4 * w_, 2].min(); tilt = np.arctan2(b_ - a_, max(w_ * .75, 4))
            if abs(tilt) > .35:
                Rf = Rf @ about(unit(np.cross(z, f)), A3([tilt]))[0]
        q = i if len(i) else np.arange(1); low = (P[q] - A) @ Rf.T * k; A3_ = A3([A3_[0], A3_[1], float(np.clip(-np.percentile(low[:, 2], .5), 3, 22))]); put('j_ankle_' + s, Rf * k, A, A3_, Rf); put('j_ball_' + s, Rf * k, A, A3_, Rf)
        for n, a0, b0, a3, b3, c0, c1 in (('j_hip_', H, K, H3, K3, 0, 1), ('j_knee_', K, A, K3, A3_, 1, 1)):
            a, b = b0 - a0, b3 - a3; R0, R1 = turn(a, b), axes(b, f3) @ axes(a, f).T; ax = unit(b); i = W[:, AT[n + s]] > 0; t = (c0 + (c1 - c0) * np.clip((P[i] - a0) @ a / (a @ a), 0, 1)) * (1 - flat[i]); q = about(ax, t * spin(R0, R1, ax)) @ R0; put(n + s, q @ long(a, b, k), a0, a3, q)
    Nn /= np.linalg.norm(Nn, axis=1)[:, None] + 1e-9; i = 0
    for m in ms:
        n = len(m['vp']); m['vp'], m['vn'], m['W'] = Xn[i:i + n], Nn[i:i + n], W[i:i + n]; i += n


# ------------------------------------------------------------------------------------------------ pictures of the surface
def srgb(c):
    c = np.clip(np.asarray(c[:3], float), 0, 1)
    return tuple(int(round(x)) for x in np.where(c < .0031308, c * 12.92, 1.055 * c ** (1 / 2.4) - .055) * 255)


def plain(r):
    """a surface nobody gave a colour: no picture and the grey or white every program starts with"""
    c = r.get('color')
    return not r['pic'].get('a') and (not c or (max(c[:3]) - min(c[:3]) < .01 and any(abs(c[0] - x) < .012 for x in (.8, 1., .5, .6))))


def alpha_of(r):
    """see-through layer 0..255 of a surface that uses one, or None"""
    p = r['pic'].get('al')
    if not r.get('cut') or not p:
        return None
    im = Image.open(p); im = im.convert('RGBA'); a = np.asarray(im)
    return a[..., 3] if r['channel'].get('al') == 'Alpha' else a[..., :3].mean(2).astype('u1')


def from_unity(path):
    """a glTF written by the Unity exporter: the loose pictures beside it stand on their heads"""
    if not path.lower().endswith(('.gltf', '.glb')):
        return False
    with open(path, 'rb') as f:
        return b'UnityGLTF' in f.read(20 << 20)


def upside_down(ms, pic):
    """where two pieces of a picture meet on the body they show nearly the same colour. If they do so only with the picture on its head, it stands on its head"""
    P, q, _F = weld(ms); u = np.concatenate([m['u0'] for m in ms]).astype(float); o = np.argsort(q, kind='stable'); a, b = o[:-1], o[1:]; two = (q[a] == q[b]) & (np.abs(u[a] - u[b]).max(1) > .01); a, b = a[two], b[two]
    if len(a) < 40:
        return False
    im = np.asarray(Image.open(pic).convert('RGB').resize((256, 256), Image.BOX), float); at = lambda v: im[(v[:, 1] % 1 * 256).astype(int) % 256, (v[:, 0] % 1 * 256).astype(int) % 256]; over = lambda v: v * (1, -1) + (0, 1)
    as_is, turned = np.abs(at(u[a]) - at(u[b])).mean(), np.abs(at(over(u[a])) - at(over(u[b]))).mean()
    return turned < .72 * as_is and as_is > 6


def painter(S):
    """the material function for own_character.convert: (material name, own name, folder) -> (linker row, pictures, note)"""
    def f(name, own, tex):
        r = S.get(name) or {'pic': {}, 'channel': {}, 'color': None}; pic, note = r['pic'], None
        if pic.get('a'):
            col = C._rgba(pic['a']); k = min(1, O.PIC / max(col.size)); size = tuple(C._pow2_floor(max(4, round(x * k)), O.PIC) for x in col.size); col = col if col.size == size else col.resize(size, Image.LANCZOS)
        else:
            c = (120, 120, 120) if plain(r) else srgb(r['color']); size = next((tuple(C._pow2_floor(max(4, round(x * min(1, O.PIC / max(q)))), O.PIC) for x in q) for q in [Image.open(pic[k]).size for k in 'ngo' if pic.get(k)]), (16, 16)); col = Image.new('RGBA', size, c + (255,))
            note = name + (': no picture and no colour in the file, grey' if plain(r) else ': one plain colour')
        p = {'a': os.path.join(tex, own + '_col.png')}; col.save(p['a'])
        for x in 'ngo':
            src = pic.get(x) or (pic.get('G') if x == 'g' else None)
            if src:
                im = C._rgba(src, size)
                if x != 'n':                                                   # one channel of a picture that holds three
                    ch = {'Red': 0, 'Green': 1, 'Blue': 2, 'R': 0, 'G': 1, 'B': 2, 'Alpha': 3}.get(r['channel'].get(x)); a = np.asarray(im, float); a = a[..., ch] if ch is not None else a[..., :3].mean(2); a = 255 - a if x == 'g' and pic.get('g') else a   # rough -> gloss, as BO3 has it
                    im = Image.fromarray(np.clip(a, 0, 255).astype('u1')).convert('RGBA')
                p[x] = os.path.join(tex, '%s_%s.png' % (own, x)); im.save(p[x])
            elif x == 'g' and r.get('rough') is not None and abs(r['rough'] - .5) > .02:
                v = int(np.clip((1 - r['rough']) * 170, 8, 200)); p[x] = os.path.join(tex, '%s_g.png' % own); Image.new('RGBA', size, (v, v, v, 255)).save(p[x])
            else:
                p[x] = O.flat(tex, x, size)
        al, ts, _meta = C.resolve_material_props(None)
        return ({'name': own, 'alpha': al, 'techset': ts, 'albedo': {'path': p['a']}, 'normal': {'path': p['n'], 'encoding': 'xy'}, 'roughness': {'path': p['g'], 'channel': 'r', 'invert': True}, 'occlusion': {'path': p['o'], 'channel': 'r'}}, {'albedo': p['a'], 'normal': p['n']}, note)
    return f


# ------------------------------------------------------------------------------------------------ one file -> one character
def held(ms, B, known, J, notes):
    """a weapon that has a bone of its own behind the hand"""
    kids, P = tree(B)[0], np.concatenate([m['vp'] for m in ms]); w = sparse.vstack([m['w'] for m in ms]).tocsc()
    for s in SIDES:
        h = next((i for i, n in known.items() if n == 'j_wrist_' + s), None)
        for i in ([x for x in sub(kids, h)[1:] if x not in known] if h is not None else []):
            on = np.asarray(w[:, i].todense()).ravel() > .5
            if on.sum() > 12 and np.linalg.norm(P[on] - J['j_wrist_' + s], axis=1).max() > 30 and not any(x in known for x in sub(kids, i)):
                notes.append('something long in the hand left out (BO7 puts its own gun there)'); j = 0
                for m in ms:
                    n = len(m['vp']); q = on[j:j + n]; j += n
                    if q.any():
                        take(m, ~q[m['f']].any(1))


def in_hand(ms, J, notes):
    """a gun or a sword that is part of the body's own mesh: a stiff piece longer than a forearm that hangs on a hand"""
    hand = [i for i, n in enumerate(BONES) if re.search('wrist|thumb|index|mid|ring|pinky', n)]
    for m in ms:
        if not len(m['f']):
            continue
        h = m['W'][:, hand].sum(1) / np.maximum(m['W'].sum(1), 1e-9) > .8
        if h.sum() > 20:
            p, bad = pieces(m), []
            for q in np.unique(p[h[m['f']].all(1)]):
                i = np.unique(m['f'][p == q])
                if h[i].mean() > .95 and min(np.linalg.norm(m['vp'][i] - J['j_wrist_' + s], axis=1).max() for s in SIDES) > 32:
                    bad.append(q)
            if bad and not np.isin(p, bad).all():
                notes.append('%s: something long in the hand left out (BO7 puts its own gun there)' % m['mesh']); take(m, ~np.isin(p, bad))


def pieces(m):
    _P, q, F = weld([m]); return csgraph.connected_components(links(F, q.max() + 1), directed=False)[1][F[:, 0]]


def take(m, faces):
    f = m['f'][faces]; used, inv = np.unique(f, return_inverse=True); n = len(m['vp'])
    for k, v in list(m.items()):
        if k != 'f' and (isinstance(v, np.ndarray) and len(v) == n or k == 'w'):
            m[k] = v[used]
    m['f'] = inv.reshape(-1, 3); return m


def tidy(ms, B, S, notes, h):
    """what does not belong to the body goes: weapons (BO7 puts its own gun into the hand), floors and backdrops, glass over the eyes"""
    out, gone = [], {}
    if ms and sum((S.get(m['m']) or {}).get('alpha', 1) < .1 for m in ms) > len(ms) / 2:         # old fbx files write the see-through number the wrong way round
        for r in S.values():
            r['alpha'] = 1.
    any_w = sum(m['w'].sum() for m in ms) > 0; of = {}; size = lambda v: np.linalg.norm(np.ptp(v, 0)); full = size(np.concatenate([m['vp'] for m in ms])) if ms else 1
    for m in ms:
        of.setdefault(m['mesh'], []).append(m)
    of = {k: ' ' + ' '.join(m['m'] for m in v) if size(np.concatenate([m['vp'] for m in v])) < .4 * full else '' for k, v in of.items()}      # a saber of several materials, not a body with a gun on it
    arms_ = lambda m: ARMS.search(m['mesh'] + ' ' + m['m'] + of[m['mesh']]) and not re.search('hand|glove|holster', m['mesh'] + m['m'], re.I); body = [m['vp'] for m in ms if m['w'].sum() > 0 or not arms_(m)]
    stem = lambda m: next((x[:q.end()].lower() for x in (m['mesh'], m['m']) for q in [re.search('(%s)[a-z]*' % ARMS.pattern, x, re.I)] if q), ''); big = max([m for m in ms if m['w'].sum() == 0 and arms_(m)], key=lambda m: size(m['vp']), default=None) if not body or size(np.concatenate(body)) < .6 * full else None
    whole = lambda m: big is not None and stem(m) == stem(big)                 # "Stormtrooper_Rifleman", "Rifleman_head": without these there is no man
    hand = {i for i, n in enumerate(B['name']) if word(n)[0] in ('wrist',) + FINGERS}; wpn = {i for i, n in enumerate(B['name']) if ARMS.search(n)}
    for m in ms:
        w = np.asarray(m['w'].sum(0)).ravel(); r = S.get(m['m']) or {'pic': {}, 'color': None, 'alpha': 1.}; main = int(w.argmax()) if w.any() else -1; why = ''
        if ARMS.search(m['mesh'] + ' ' + m['m'] + (of[m['mesh']] if main < 0 else '')) and (not whole(m) if main < 0 else w[list(hand | wpn)].sum() > .8 * w.sum()) and not re.search('hand|glove|holster', m['mesh'] + m['m'], re.I) or main in wpn and w[list(wpn)].sum() > .9 * w.sum():
            why = 'weapon, BO7 puts its own gun into the hand'
        elif r.get('clear') or (r.get('alpha', 1) < .1 and not r['pic'].get('al')) or re.search(r'tear_?line|eye_?occlusion|cornea|eye_?glint|eye gleam', m['m'] + ' ' + m['mesh'], re.I) or (re.search('lash', m['m'], re.I) and not r['pic'].get('a')):
            why = 'see-through'
        if why:
            gone[m['mesh'] if why[0] == 'w' else m['m']] = why
        else:
            out.append(m)
    notes += ['%s: left out (%s)' % x for x in sorted(gone.items())]
    if any(v[0] == 'w' for v in gone.values()):                                # the other parts of that weapon: meshes of the same name (Cylinder.001, Cylinder.002) without weights
        kin = lambda n: re.sub(r'[._ ]?\d+$', '', n); bad = {kin(k) for k, v in gone.items() if v[0] == 'w'} - {kin(m['mesh']) for m in out if m['w'].sum() > 0 or m['mesh'] in gone}; out = [m for m in out if m['w'].sum() > 0 or kin(m['mesh']) not in bad]
    if not out:
        raise no(h, 'nothing solid is in its model.')
    if any_w and sum((np.asarray(m['w'].sum(1)).ravel() > .2).sum() for m in out) > .5 * sum(len(m['vp']) for m in out):                                                                  # pieces without weights far from the man or much bigger than he: floor, wall, stand
        P = np.concatenate([m['vp'][np.asarray(m['w'].sum(1)).ravel() > .2] for m in out]); lo, hi = np.percentile(P, .2, 0), np.percentile(P, 99.8, 0); H = np.ptp([lo, hi], 0).max(); keep = []
        for m in out:
            free = np.asarray(m['w'].sum(1)).ravel() < .2
            if free.any():
                p = pieces(m); bad = []
                for q in np.unique(p):
                    i = np.unique(m['f'][p == q])
                    if free[i].all():
                        a, b = m['vp'][i].min(0), m['vp'][i].max(0)
                        if (b - a).max() > 1.05 * H or (a > hi + .06 * H).any() or (b < lo - .06 * H).any() or np.sort(b - a)[1] > .8 * H:
                            bad.append(q)
                if bad:
                    notes.append('%s: %d pieces left out (floor or scenery)' % (m['mesh'], len(bad))); take(m, ~np.isin(p, bad))
            if len(m['f']):
                keep.append(m)
        out = keep
    return out


def fit(ms, B, S, h, notes):
    """the skeleton of the file -> weights on BO3's bones and the joints, everything on the stand of 183 cm. -> (J, how it was found)"""
    load, _c = load_of(ms, len(B['name'])); why = ''
    B0 = B
    for how in ('the names of its bones', 'the names of its bones and what hangs on them', 'its bone tree'):
        B = dict(B0, head=np.full_like(B0['head'], np.nan)) if 'hangs' in how else B0                     # a skeleton that does not lie in its body: the skin shows where the joints are
        got = by_name(B, load) if how.startswith('the names') else by_tree(B, load, np.concatenate([m['vp'] for m in ms])) if load.any() else {}
        if not got or not all(x + s in got for x in (() if got.get('no_thighs') else ('j_hip_',)) + ( 'j_knee_', 'j_ankle_', 'j_shoulder_', 'j_elbow_', 'j_wrist_') for s in SIDES):
            continue
        if 'neck' in got and 'head' not in got and above_neck(B, load, got['neck']) is not None:
            got['head'] = above_neck(B, load, got['neck'])
        J = places(B, got, ms)
        if got.pop('no_thighs', None) and 'pelvis' in J and 'j_knee_le' in J:
            q = (J['j_knee_le'] + J['j_knee_ri']) / 2
            for s in SIDES:
                J['j_hip_' + s] = J['pelvis'] + .75 * (J['j_knee_' + s] - q) + .07 * (q - J['pelvis'])
        if not all(x + s in J for x in ('j_hip_', 'j_knee_', 'j_ankle_', 'j_shoulder_', 'j_elbow_', 'j_wrist_') for s in SIDES):
            continue
        if 'neck' not in J and 'head' not in J:                                # no word for the head: the topmost bone of the spine
            t = [i for i in up_all(B, got) if load[i] > 0]
            if not t:
                continue
            t = t[:crown(t, len(t) - 1, load, tree(B)[0]) + 1]
            got['head'] = t[-1]; J['head'] = B['head'][t[-1]].copy()
            if len(t) > 1:
                got['neck'] = t[-2]; J['neck'] = B['head'][t[-2]].copy()
        if 'head' not in J:
            J['head'] = J['neck'] + (J['neck'] - (J['j_hip_le'] + J['j_hip_ri']) / 2) * .13
        vs = [(m['vp'], m['vn']) for m in ms]; J, swap = stand_up(ms, J)
        J = {{'neck': 'j_neck', 'head': 'j_head', 'pelvis': 'j_mainroot'}.get(k, k): v for k, v in J.items() if k != 'spine'}
        if swap:
            got = {(other(k) if re.search('_(le|ri)', k) else k): v for k, v in got.items()}
            if not got.get('guessed'):
                notes.append('left and right were changed over: the feet of the file point the other way')
        kids = tree(B)[0]; w = sparse.vstack([m['w'] for m in ms]).tocsc(); q = np.asarray(w[:, sub(kids, got['head'])].sum(1)).ravel() > .6 if 'head' in got else None
        J, k = size_up(ms, J, skull=np.concatenate([m['vp'] for m in ms])[q] if q is not None else None); J = complete(ms, J); why = human(J) or ('' if 'tree' in how else beside_skin(ms, got, J))
        if not why:
            a = {i: n for n, i in got.items() if isinstance(i, (int, np.integer)) and not isinstance(i, bool)}; B['at'] = np.full((len(B['name']), 3), np.nan); src = np.concatenate([v for v, _n in vs]); dst = np.concatenate([m['vp'] for m in ms]); i = np.random.default_rng(1).choice(len(src), min(4000, len(src)), False)
            Z = np.linalg.lstsq(np.column_stack([src[i], np.ones(len(i))]), dst[i], rcond=None)[0]; B['at'] = np.column_stack([B['head'], np.ones(len(B['name']))]) @ Z
            for x in ('guessed',):
                got.pop(x, None)
            M, cl = carry(B, got, J); held(ms, B, a, J, notes); own_weights(ms, M, cl, J, notes)
            return J, how if B.get('ghost', len(B['name'])) and not np.isnan(B['head'][got['j_knee_le']]).any() else 'its weight groups (the skeleton itself is not in the file)'
        for m, (v, n) in zip(ms, vs):
            m['vp'], m['vn'] = v, n
    B = B0
    if load.any() and len(B['name']) > 3 and why:
        raise no(h, 'its skeleton is not that of a human (%s).' % why)
    hang = [m for m in ms if not CLOTH.search(m['mesh']) and not CAPE.search(m['m'])] or ms; keep = [(m['vp'], m['vn']) for m in ms]; J = by_shape(ms) if hang is ms else shape_with(ms, hang)
    if J is None or human(complete(ms, J)):
        for m, (v, n) in zip(ms, keep):
            m['vp'], m['vn'] = v, n
        raise no(h, 'no skeleton was found in the file, and its pose does not show where the joints are. A file with a skeleton is needed (on Sketchfab: "rigged").')
    P, hem = np.concatenate([m['vp'] for m in hang]), J.pop('hem', None); W = split(P, near(hang, J), J); i = 0
    if hem is not None:                                                        # the skirt and the legs under it swing together
        q = (ramp((P[:, 2] - hem[2] + 8) / 8) * ramp((J['j_mainroot'][2] + 4 - P[:, 2]) / 8) * (np.abs(P[:, 1] - J['j_mainroot'][1]) < 34) * (W[:, [AT[x + s] for x in ARM for s in SIDES]].sum(1) < .3))[:, None]; W = W * (1 - q) + cloth(P, J, skirt=True) * q
    W = smooth(hang, W)
    for m in hang:
        m['W'] = W[i:i + len(m['vp'])]; i += len(m['vp'])
    for m in ms:
        if 'W' not in m:
            m['W'] = cloth(m['vp'], J); m['flat'] = np.ones(len(m['vp']))
    stiff(ms, J)
    return J, 'the shape of its body (%s)' % ('the skeleton in the file is not tied to it' if B['name'] else 'no skeleton in the file')


def backwards(ms, J):
    """a head lies before the bone it turns on (2 to 20 cm in 26 real files). Behind it: the man may have been turned around by his feet"""
    q = np.concatenate([m['vp'][m['W'][:, AT['j_head']] > .7 * m['W'].sum(1)] for m in ms])
    return len(q) > 20 and bool(np.median(q[:, 0]) < J['j_head'][0] - 1.5 and np.percentile(q[:, 0], [2, 98]).mean() < J['j_head'][0])


def beside_skin(ms, got, J):
    """'' or the limb whose skin does not lie at its bone"""
    P, w = np.concatenate([m['vp'] for m in ms]), sparse.vstack([m['w'] for m in ms]).tocsc()
    for k, to in [(a + s, b + s) for a, b in (('j_knee_', 'j_ankle_'), ('j_shoulder_', 'j_elbow_'), ('j_elbow_', 'j_wrist_')) for s in SIDES]:
        c = np.asarray(w[:, got[k]].todense()).ravel() if k in got else np.zeros(1)
        if c.sum() > 5:
            v = (P * c[:, None]).sum(0) / c.sum(); d = J[to] - J[k]; t = np.clip((v - J[k]) @ d / (d @ d), 0, 1)
            if np.linalg.norm(v - J[k] - t * d) > 22:
                return 'the skin of the %s does not lie at its bone' % k[2:-3]
    return ''


def shape_with(ms, hang):
    v0 = np.concatenate([m['vp'] for m in hang]).copy(); J = by_shape(hang)
    if J is None:
        return None
    i = np.random.default_rng(1).choice(len(v0), min(4000, len(v0)), False); Z = np.linalg.lstsq(np.column_stack([v0[i], np.ones(len(i))]), np.concatenate([m['vp'] for m in hang])[i], rcond=None)[0]; R = Z[:3].T; R = R / np.cbrt(abs(np.linalg.det(R)))
    for m in ms:
        if not any(m is x for x in hang):
            m['vp'] = np.column_stack([m['vp'], np.ones(len(m['vp']))]) @ Z; m['vn'] = m['vn'] @ R.T
    return J


def off_arm(P, J, s):
    """from the middle line of an arm to these places, in cm"""
    p = [J[x + s] for x in ARM] + [2 * J['mid_' + s] - J['j_wrist_' + s]]; best = np.full((len(P), 3), 1e3)
    for a, b in zip(p[:-1], p[1:]):
        d = b - a; v = P - a; v = v - np.clip(v @ d / max(d @ d, 1e-9), 0, 1)[:, None] * d; k = np.linalg.norm(v, axis=1) < np.linalg.norm(best, axis=1); best[k] = v[k]
    return best


def stiff(ms, J):
    """small loose pieces (buckles, eyes, guards) keep their form: each hangs with the mean of its own shares. A piece of the body that only comes near an arm on one side (a jet pack) does not go with it"""
    P, q, F = weld(ms); part = csgraph.connected_components(links(F, q.max() + 1), directed=False)[1][q]; W = np.concatenate([m['W'] for m in ms]); o = np.argsort(part, kind='stable'); edge = np.flatnonzero(np.diff(part[o])) + 1
    for i in np.split(o, edge):
        if len(i) < 3:
            continue
        for s in SIDES:
            arm = [j for j, x in enumerate(BONES) if x.endswith('_' + s) and x.startswith(ARM) or re.search('_%s_[123]' % s, x)]; low = [j for j in arm if 'shoulder' not in BONES[j]]; on = W[i][:, low].sum(1) > .3
            if on.sum() > 5 and W[i][:, arm].sum() < .5 * W[i].sum():
                off = off_arm(P[i[on]], J, s); one = np.linalg.norm(off.mean(0)) / np.linalg.norm(off, axis=1).mean()
                if one > .7 and np.linalg.norm(off, axis=1).mean() > 6:
                    t = i[W[i][:, arm].sum(1) > 0]; rest = i[W[i][:, arm].sum(1) < .05]; W[np.ix_(t, arm)] = 0; bare = t[W[t].sum(1) < .3]
                    if len(bare):
                        W[bare] = W[rest[cKDTree(P[rest]).query(P[bare])[1]]] if len(rest) else np.eye(len(BONES))[AT['j_spine4']]
                    W[t] /= W[t].sum(1)[:, None]
        if np.ptp(P[i], 0).max() < 15:
            W[i] = W[i].mean(0)
    i = 0
    for m in ms:
        m['W'] = W[i:i + len(m['vp'])]; i += len(m['vp'])


def up_all(B, got):
    """the bones from the chest up to the top of the head, where no name says neck or head"""
    kids, _d, _o = tree(B); a, b = up_chain(B, got['j_shoulder_le']), set(up_chain(B, got['j_shoulder_ri'])); top = next((i for i in a if i in b), None); out = []
    arm = {got[x + s] for x in ('j_shoulder_', 'j_clavicle_') for s in SIDES if x + s in got}; up = np.nanmean(B['head'][[got['j_shoulder_le'], got['j_shoulder_ri']]], 0) - np.nanmean(B['head'][[got['j_hip_le'], got['j_hip_ri']]], 0)
    while top is not None:
        k = [c for c in kids[top] if c not in arm and not arm & set(sub(kids, c))]; top = max(k, key=lambda c: max(B['head'][x] @ up for x in sub(kids, c)), default=None)
        if top is not None:
            out.append(top)
    return out


def sub(kids, i):
    o = [i]
    for x in o:
        o += kids[x]
    return o


class _Book:
    """stands in for the owner's BO3 lists: own_character.convert asks it where the model is"""
    parts = None

    def __init__(self, h, source):
        self.sheet, self.name, self.j = {h.get('bo3_id'): {'body': source}}, source, {'material': {}, 'xmodel': {}, 'image': {}}

    def model(self, _name):
        return self.name

    def picture(self, _image):
        return None


@contextlib.contextmanager
def _through(book, out):
    """own_character.convert with our body in place of a BO3 file, written below out"""
    load, folder = O.load, O.OUT
    O.load = lambda h, b, src=None: b.parts if b is book else load(h, b, src); O.OUT = out
    try:
        yield
    finally:
        O.load, O.OUT = load, folder


def convert(path, h, out, log=print, keep=None):
    """the model file -> <out>/made/<slug>, in the form of own_character.convert(). Raises own_character.Missing with one sentence. keep = a folder for what was read (for tests)"""
    try:
        return _convert(path, h, out, log, keep)
    except Missing:
        raise
    except C.BadInput as e:
        raise no(h, str(e))
    except (ValueError, LookupError, TypeError, ArithmeticError, AttributeError, AssertionError, OSError) as e:      # a damaged file that still could be read, or a body nobody thought of
        if isinstance(e, OSError) and e.errno:                                 # a full drive, a locked file: the PC's fault, the caller tries again
            raise
        log(traceback.format_exc())
        raise no(h, 'the file %s is damaged or built in a way this tool does not know.' % os.path.basename(str(path))) from e


def _convert(path, h, out, log, keep, _most=MOST_TRIS):
    path, out = os.path.abspath(str(path)), os.path.abspath(str(out)); short = os.path.basename(path); h = dict({'idx': 0, 'era': '', 'bo3_id': None}, **h); h['slug'] = slug_of(h); h['era'] = h['era'] or ''
    if not os.path.isfile(path) or not path.lower().endswith(READS):
        raise no(h, '%s is not a model file this tool can read (glb, gltf, fbx, blend, cast).' % short)
    fast_cores(); work = keep or tempfile.mkdtemp(prefix='bw_in_', dir=work_dir()); most, notes = _most, []
    try:
        for go in range(3):
            ms, B, S, notes = read_raw(path, work, h, most); n = sum(len(m['vp']) for m in ms)
            if n <= MOST_POINTS or path.lower().endswith(('.cast', '.xmodel_bin')) or most * MOST_POINTS / n < 8000:
                break
            most = int(most * MOST_POINTS / n * .92)
        if n > MOST_POINTS * 1.15:
            raise no(h, 'its model has too many points (%d, at most %d go into the game).' % (n, MOST_POINTS))
        log('%s: %d meshes, %d points, %d bones' % (short, len(ms), n, len(B['name'])))
        ms = tidy(ms, B, S, notes, h); worn = [S.get(m['m']) or {'pic': {}, 'color': None} for m in ms]; area = A3([np.linalg.norm(np.cross(m['vp'][m['f'][:, 1]] - m['vp'][m['f'][:, 0]], m['vp'][m['f'][:, 2]] - m['vp'][m['f'][:, 0]]), axis=1).sum() for m in ms])
        if not area.sum() > 0:
            raise no(h, 'nothing solid is in its model.')
        bare, bald = (sum(a for a, r in zip(area, worn) if f(r)) / area.sum() for f in (plain, lambda r: not r['pic'].get('a')))
        if bare > .6 and not path.lower().endswith('.xmodel_bin'):
            raise no(h, 'it would be grey: no picture of its surface is in the file, and none beside it has a name that says where it belongs.')
        paint = {}
        for a, x in zip(area, worn):
            if not x['pic'].get('a'):
                c = srgb(x['color']) if x.get('color') else (120, 120, 120); paint[c] = paint.get(c, 0) + a
        one = max(paint.values(), default=0) / area.sum()
        try:
            J, how = fit(ms, B, S, h, notes)
        except Missing:
            if not len(B['name']) or path.lower().endswith(('.cast', '.xmodel_bin')):
                raise
            ms, B, S, notes = read_raw(path, work, h, most, posed=True); ms = tidy(ms, B, S, notes, h); J, how = fit(ms, B, S, h, notes); how += ', in the pose the file shows'
        back = '' if how.startswith('the shape') else backwards(ms, J); in_hand(ms, J, notes); ms = [m for m in ms if len(m['f'])]; unity = from_unity(path)
        loose = [n for n in sorted({m['m'] for m in ms}) if (S.get(n) or {}).get('guess')]; votes = [unity or upside_down([m for m in ms if m['m'] == n], S[n]['pic']['a']) for n in loose]
        if sum(votes) > len(votes) / 2:                                        # one file was written by one program: all of them or none
            notes.append('%d pictures stand on their heads in the file, turned over' % len(loose))
            for m in ms:
                if m['m'] in loose:
                    m['u0'] = (m['u0'] * (1, -1) + (0, 1)).astype('f4')
        v0 = [m['vp'].copy() for m in ms]; pose(ms, J); torn = [0, 0]
        for a, m in zip(v0, ms):
            torn[0] += O.stretch([(a / 2.54, m['vp'] / 2.54, m['f'])]); torn[1] += len(m['f'])
        T = _tools(); meshes = []
        for m in ms:
            r = S.get(m['m']) or {'pic': {}, 'channel': {}}; q = T.mesh(m['m'], m['vp'], m['vn'], m['u0'], m['f'], np.tile(np.arange(len(BONES)), (len(m['vp']), 1)), m['W']); a = alpha_of(r)
            if a is not None and (a < 128).mean() > .02:
                full = q['f']; share = T.seen(a, np.asarray(q['u0'], float), full).mean()
                if share < .03:
                    notes.append(m['m'] + ': see-through, left out'); continue
                if share < .985:
                    T.cut(q, a)
            if len(q['vp']) > 6000:                                            # the converter cuts big meshes every 6000 corners: in order of height far fewer corners are doubled
                q['f'] = q['f'][np.argsort(q['vp'][q['f']][..., 2].mean(1), kind='stable')]
            if len(q['f']):
                meshes.append(q)
        if not meshes:
            raise no(h, 'nothing solid is in its model.')
        at = {n: i for i, n in enumerate(BONES)}; bones = [[n, at.get(PARENT[n], -1), T3[n].copy(), T3[n].copy(), A3([0, 0, 0, 1.]), np.eye(4)] for n in BONES]; book = _Book(h, short); book.parts = [(bones, meshes, painter(S))]
        with _through(book, out):                                              # idx 0: no repair that belongs to one of the 715
            info = O.convert(dict(h, idx=0, era='' if h['era'] == 'LEGO' else h['era'], name=h['name'].replace('(LEGO', '( LEGO')), book, log=lambda *_a: None)
        if info['verts'] > MOST_POINTS and _most > 20_000 and not path.lower().endswith(('.cast', '.xmodel_bin')):       # see-through hair cut out along its picture grows: once more, thinner
            return _convert(path, h, out, log, keep, int(_most * .62))
        small = J['j_head'][2] < 152; info.update(idx=h['idx'], era=h['era'], name=h['name'], source_kind='model_in', source=[short], source_bones=len(B['name']), notes=(['joints from ' + how] + (['he is small: BO7 has one size of body, so he stands as tall as a man'] if small else []) + notes + info['notes'])[:40])
        info['model_in'] = {'file': path, 'joints_from': how, 'small': bool(small), 'bare': round(float(bare), 3), 'bald': round(float(bald), 3), 'torn_by_pose': torn[0], 'triangles': torn[1], 'joints': {k: [round(float(x), 1) for x in v] for k, v in J.items()}, 'fingers': [s for s in SIDES if 'j_index_%s_2' % s in J]}
        info['model_in']['look'] = ['%d%% of %s has no picture in the file, only a plain colour that may be wrong: look at him before you add him.' % (round(bald * 100), h['name'])] if .03 < bald <= .35 else ['%s has no picture in the file, %s: look at him before you add him.' % (h['name'], 'almost all of him is in one plain colour, so his pictures may be missing' if one > .85 else 'only plain colours')] if bald >= .97 else []
        info['model_in']['look'] += ['His feet and his face do not point the same way in the file, so %s may stand back to front: look at him before you add him.' % h['name']] if back else []
        info['model_in'].update(measure(info, out))
        with open(os.path.join(out, 'made', h['slug'], 'character.json'), 'w', encoding='utf-8') as f:
            json.dump(info, f, indent=1)
        log('%d %s: %d surfaces, %d points, %d materials, %.0f inches high, torn %d / %d, joints from %s' % (h['idx'] or 0, h['name'], info['surfaces'], info['verts'], info['materials'], info['height_inches'], info['stretch_rest'], info['stretch_pose'], how))
        return info
    finally:
        if not keep:
            shutil.rmtree(work, ignore_errors=True)


def _tools():
    p = os.path.join(hero_bodies.REPAIRS)
    if p not in sys.path:
        sys.path.append(p)
    import body_tools
    return body_tools


def cast_of(info, out):
    return os.path.join(os.path.abspath(str(out)), 'made', info['slug'], info['model'] + '.cast')


# ------------------------------------------------------------------------------------------------ good enough?
# a longer walk than own_character's proof pose: both arms forward as with a gun, one knee high
WALK = [('j_hip_le', (0, 1, 0), -45), ('j_knee_le', (0, 1, 0), 60), ('j_hip_ri', (0, 1, 0), 25), ('j_knee_ri', (0, 1, 0), 30), ('j_shoulder_le', (0, 1, 0), -30), ('j_elbow_le', (0, 1, 0), -35), ('j_shoulder_ri', (0, 1, 0), 20), ('j_elbow_ri', (0, 1, 0), -40), ('j_spineupper', (0, 0, 1), 8)]


def measure(info, out):
    """numbers for faults(), taken from the finished cast: edges that tear when it walks, parts that hang far from their bone, limbs without skin"""
    skel = O.skeleton(); at = {b['name']: i for i, b in enumerate(skel)}; wp = A3([b['wp'] for b in skel]) / 2.54; meshes = X.read(cast_of(info, out))[1]; tear, edges, load, bad, astray, points = 0, 0, np.zeros(len(skel)), 0, 0, 0; V = []
    ends = [([i for b, i in at.items() if b.endswith('_' + s) and b.startswith(k) or k == 'j_wrist_' and re.search('j_(thumb|index|mid|ring|pinky)_%s_' % s, b)], wp[at[k + s]]) for k in ('j_ankle_', 'j_wrist_') for s in SIDES]; ends = [(b + [at['j_ball_' + s]] if 'j_ball_' + s in at and n < 2 else b, c) for n, ((b, c), s) in enumerate(zip(ends, SIDES * 2))]
    for m in meshes:
        v = m['vp'].astype(float); n = len(v); wb, wv = m['wb'].reshape(n, -1).astype(int), m['wv'].reshape(n, -1).astype(float); np.add.at(load, wb, wv); V.append(v); bad += int((~np.isfinite(v)).sum()); points += n
        for b, c in ends:                                                      # skin that goes with a foot or a hand but lies two feet away from it (a belly on an ankle)
            astray += int(((wv * np.isin(wb, b)).sum(1)[np.linalg.norm(v - c, axis=1) > 20] > .3).sum())
        for moves in (O.POSE, WALK):
            p = O.pose(v, wb, wv, skel, moves)
            for i, j in ((0, 1), (1, 2), (2, 0)):
                a, b = np.linalg.norm(v[m['f'][:, i]] - v[m['f'][:, j]], axis=1), np.linalg.norm(p[m['f'][:, i]] - p[m['f'][:, j]], axis=1); tear += int(((b > 3) & (b > 3 * a)).sum()); edges += len(a)
    V = np.concatenate(V); limb = lambda *n: float(sum(load[at[x]] for x in n if x in at)); hand = sum(load[i] for b, i in at.items() if re.search('wrist|thumb|index|mid|ring|pinky|meta', b))
    return {'tears': tear, 'edges': edges, 'astray': astray, 'points': points, 'not_numbers': bad, 'low': round(float(np.percentile(V[:, 2], .2)), 2), 'wide': round(float(np.ptp(V[:, 1])), 1), 'deep': round(float(np.ptp(V[:, 0])), 1), 'high': round(float(V[:, 2].max()), 1),
            'skin': {'left arm': limb('j_shoulder_le', 'j_elbow_le', 'j_shouldertwist_le'), 'right arm': limb('j_shoulder_ri', 'j_elbow_ri', 'j_shouldertwist_ri'), 'hands': float(hand), 'left leg': limb('j_hip_le', 'j_knee_le'), 'right leg': limb('j_hip_ri', 'j_knee_ri'), 'feet': limb('j_ankle_le', 'j_ankle_ri', 'j_ball_le', 'j_ball_ri'),
                     'head': limb('j_head', 'j_helmet', 'tag_eye'), 'body': limb('j_mainroot', 'j_spinelower', 'j_spineupper', 'j_spine4')}}


def faults(info):
    """[] or one sentence per fault that keeps this character out of the game"""
    q, name, out = info.get('model_in') or {}, info['name'], []
    tris = max(info['tris'], 1)
    if info['stretch_rest'] > max(12, tris * .002):
        out.append('%s is torn while standing: %d edges of the surface are far too long.' % (name, info['stretch_rest']))
    if info['stretch_pose'] > max(60, tris * .008) or q.get('tears', 0) > max(200, q.get('edges', 0) * .006):
        out.append('%s tears when he walks (%d edges): the file ties its surface to the wrong bones.' % (name, max(info['stretch_pose'], q.get('tears', 0))))
    if q.get('torn_by_pose', 0) > max(60, tris * .01):
        out.append('%s was pulled apart on the way from his own pose to that of BO7 (%d edges).' % (name, q['torn_by_pose']))
    if info['loose_limbs'] > (.75 if q.get('small') else .25):
        out.append('%s has hands, feet or a head that lie far from their bones.' % name)
    if q.get('astray', 0) > max(5, q.get('points', 0) * .004):
        out.append('%s has %d points of skin that hang on a hand or a foot far away from them: he would be pulled apart.' % (name, q['astray']))
    for limb, n in (q.get('skin') or {}).items():
        if n < 8:
            out.append('%s has no %s that would move.' % (name, limb))
    if q and not q.get('small') and not 60 < info['height_inches'] < 112:
        out.append('%s is %.0f inches high, a man is 72: something sticks out of the body.' % (name, info['height_inches']))
    if q and max(q.get('wide', 0), q.get('deep', 0)) > 110:
        out.append('%s is %.0f inches wide: something in the file does not belong to the body.' % (name, max(q['wide'], q['deep'])))
    if q.get('bare', 0) > .35:
        out.append('%s would be grey on %d%% of the body: the pictures are missing.' % (name, round(q['bare'] * 100)))
    elif .35 < q.get('bald', 0) < .97:                                          # others of his surfaces have pictures, so these are missing (a figure in plain colours has none at all)
        out.append('%s would be in one wrong colour on %d%% of the body: those pictures are missing in the file.' % (name, round(q['bald'] * 100)))
    if q.get('not_numbers') or not np.isfinite([info['radius'], q.get('bare', 0), q.get('bald', 0), info['height_inches']]).all():
        out.append('%s has broken numbers in the model file.' % name)
    if info['verts'] > MOST_POINTS * 1.25:
        out.append('%s has %d points, too many for one character.' % (name, info['verts']))
    return out


# ------------------------------------------------------------------------------------------------ pictures to look at
def picture(info, out):
    """front, back and side as he stands, then walking and with the arms up -> <out>/pictures/<nr>_<slug>.png"""
    out = os.path.abspath(str(out)); im = O.draw(cast_of(info, out), views=((0, False), (180, False), (90, False), (25, True))); old = O.POSE
    try:
        O.pose.__defaults__ = (WALK,); w = O.draw(cast_of(info, out), views=((60, True),))
    finally:
        O.pose.__defaults__ = (old,)
    S = Image.new('RGB', (im.width + w.width, im.height)); S.paste(im, (0, 0)); S.paste(w, (im.width, 0)); ImageDraw.Draw(S).text((6, 4), '%s   (%s)' % (info['name'], ', '.join(info['source'])), fill=(255, 255, 120)); p = os.path.join(out, 'pictures', '%03d_%s.png' % (info['idx'] or 0, info['slug'])); os.makedirs(os.path.dirname(p), exist_ok=True); S.save(p)
    return p


def face(info, out, size=256, yaw=22, ground=(41, 41, 41)):
    """the head and shoulders, twice as fine and made smaller -> <out>/pictures/face_<slug>.png; one plain colour behind it"""
    out = os.path.abspath(str(out)); cast = cast_of(info, out); tex = os.path.join(os.path.dirname(cast), 'textures'); skel = O.skeleton(); at = {b['name']: i for i, b in enumerate(skel)}; ms = X.read(cast)[1]; head = [at[x] for x in ('j_head', 'j_helmet', 'tag_eye')]; H = []
    for m in ms:
        n = len(m['vp']); H.append(m['vp'][(m['wv'].reshape(n, -1) * np.isin(m['wb'].reshape(n, -1), head)).sum(1) > .5])
    H = np.concatenate(H).astype(float); R = O.axis_turn((0, 0, 1), -yaw); q = H @ R.T; c = R @ (A3(skel[at['j_head']]['wp']) / 2.54 + (1.5, 0, 0)); near_ = q[(np.linalg.norm(q[:, :2] - c[:2], axis=1) < 5.5) & (q[:, 0] > c[0] - 2)]      # aerials and a rocket beside the helmet do not push the face aside
    a, b = (np.percentile(near_, .5, 0), np.percentile(near_, 99.5, 0)) if len(near_) > 20 else (A3([-6, -6, 62.]), A3([6, 6, 74.])); N = size * 2; mid = (a[1] + b[1]) / 2; s = float(np.clip(max((b[2] - a[2]) * 1.32, 2.24 * np.percentile(np.abs(q[:, 1] - mid), 92) if len(q) > 20 else 0), 11, 34)); top = b[2] + .08 * s; k = N / s
    im, zb, rng = np.full((N, N, 3), np.nan, np.float32), np.full((N, N), -1e9, np.float32), np.random.default_rng(1); L = unit(A3([.8, .35, .55]))
    for m in ms:
        t = np.concatenate([m['vp'].astype(float) @ R.T, m['u0'], m['vn'].astype(float) @ R.T], 1)[m['f']]          # triangles x 3 corners x (place, picture place, normal)
        for _ in range(5):                                                     # what is out of the picture goes, big triangles in four, and again
            t = t[(t[..., 2].max(1) > top - s) & (t[..., 1].max(1) > mid - s / 2) & (t[..., 1].min(1) < mid + s / 2)]; e = np.roll(t, -1, 1); big = np.linalg.norm(t[..., :3] - e[..., :3], axis=2).max(1) > s / 4
            if not big.any():
                break
            a, b = t[big], (t[big] + e[big]) / 2; t = np.concatenate([t[~big], b] + [np.stack([a[:, k], b[:, k], b[:, k - 1]], 1) for k in range(3)])
        if not len(t):
            continue
        f = os.path.join(tex, (m['m'] or '') + '_col.png'); T = np.asarray(Image.open(f).convert('RGB'), np.float32) / 255 if os.path.isfile(f) else np.full((4, 4, 3), .5, np.float32)
        ar = np.linalg.norm(np.cross(t[:, 1, :3] - t[:, 0, :3], t[:, 2, :3] - t[:, 0, :3]), axis=1); i = np.repeat(np.arange(len(t)), np.minimum((ar * k * k * 1.6).astype(int) + 4, 60000)); w = rng.random((len(i), 2)); z = w.sum(1) > 1; w[z] = 1 - w[z]; w = np.column_stack([1 - w.sum(1), w])
        q = np.einsum('nk,nkj->nj', w, t[i]); P, uv, nn = q[:, :3], q[:, 3:5], q[:, 5:]; nn /= np.linalg.norm(nn, axis=1)[:, None] + 1e-9; x, y, d = (N / 2 + (P[:, 1] - mid) * k).astype(int), ((top - P[:, 2]) * k).astype(int), P[:, 0]; g = (x >= 0) & (x < N) & (y >= 0) & (y < N); x, y, d, uv, nn = x[g], y[g], d[g], uv[g], nn[g]; o = np.argsort(d); x, y, d, uv, nn = x[o], y[o], d[o], uv[o], nn[o]; ok = d >= zb[y, x]; x, y, d, uv, nn = x[ok], y[ok], d[ok], uv[ok], nn[ok]
        zb[y, x] = d; im[y, x] = T[(np.mod(uv[:, 1], 1) * T.shape[0]).astype(int) % T.shape[0], (np.mod(uv[:, 0], 1) * T.shape[1]).astype(int) % T.shape[1]] * (.42 + .62 * np.abs(nn @ L))[:, None]
    behind = np.zeros(zb.shape, int)                                           # between the dots of the front something behind it looks through: it is a hole there
    for dy, dx in ((-1, -1), (-1, 0), (-1, 1), (0, -1), (0, 1), (1, -1), (1, 0), (1, 1)):
        behind += np.roll(zb, (dy, dx), (0, 1)) > zb + .7
    im[(behind >= 5) & (zb > -1e8)] = np.nan
    hole = np.isnan(im[..., 0]); near_ = ndimage.distance_transform_edt(hole, return_distances=False, return_indices=True); shut = ndimage.binary_closing(~hole, iterations=2, border_value=0) & hole; full = im[tuple(near_)]; im[shut] = full[shut]; im = np.where(np.isnan(im), 0, im); g = ~hole | shut
    a = (np.clip(im, 0, 1) ** .8 * 255); a[~g] = ground; p = os.path.join(out, 'pictures', 'face_%s.png' % info['slug']); os.makedirs(os.path.dirname(p), exist_ok=True); Image.fromarray(a.astype('u1')).resize((size, size), Image.BOX).save(p)
    return p


def main(argv=None):
    import argparse
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter); a.add_argument('model'); a.add_argument('--name', required=True); a.add_argument('--era', default=''); a.add_argument('--idx', type=int, default=0); a.add_argument('--out', required=True); o = a.parse_args(argv); O.quiet()
    if hasattr(sys.stdout, 'reconfigure'):
        sys.stdout.reconfigure(errors='replace')                               # names in Chinese in an English window
    try:
        files = find(o.model)
        if not files:
            raise Missing('No model file was found in %s (glb, gltf, fbx, blend, cast).' % o.model)
        i = convert(files[0], {'idx': o.idx, 'name': o.name, 'slug': O.slug(o.name), 'era': o.era, 'bo3_id': None}, o.out); print(picture(i, o.out)); print(face(i, o.out)); bad = faults(i); print('\n'.join(bad) or 'GOOD: no fault was found.')
        return 1 if bad else 0
    except (C.BadInput, OSError, MemoryError) as e:
        print(e if isinstance(e, C.BadInput) else 'Windows could not do it (%s). Is a drive full? Try again.' % (getattr(e, 'strerror', None) or 'too little memory'))
        return 2


if __name__ == '__main__':
    sys.exit(main())
