r"""own_character.py (12-04): one button per character. Pick a name -> its ORIGINAL model (the one the owner's BO3 project plays with) gets BO7's human
bones and goes into a BO7 zone (mod.ff) for Stock Mod Zones. Never a lookalike: a character without its own model is refused with one sentence.

  py -3.12 tools\own_character.py coverage                       where every character's model is (data\characters\one_button_coverage.json + .md)
  py -3.12 tools\own_character.py list [--era "CLONE WARS"]      idx, name, source, made or not, its zone
  py -3.12 tools\own_character.py make <idx | name> [...]        convert + picture + put in the owner's own zone (bw_own_my_chars)
  py -3.12 tools\own_character.py make all-star-wars | all       convert + picture of all (Star Wars) characters, then pack them
  py -3.12 tools\own_character.py pack [--era X]                 only the zones (bw_own_chars_01 ...) out of everything that is made
  py -3.12 tools\own_character.py sheet                          the contact sheets
  py -3.12 tools\own_character.py script <idx | name> [...]      the GSC that puts a character on the player / shows them in a row
  py -3.12 tools\own_character.py hero <idx | name> --out DIR [--map zm_sat_mantis] [--tag T] [--folder F] [--compile]
        ONE hero for a live test (12-09, HERO-MODELS-405): zone + OWNER ONLY marks + anim-probe GSC + tester script + README +
        SUMS in DIR.

12-12: `coverage`, `list`, `make`, `pack`, `sheet` and `script` were promised by this header but had been dropped from the
file; they are restored here on the functions that never left (heroes/convert_many/made/groups/zone/sheets/make_gsc).

Big files go to E:\zm_bo7_custom_ff\_characters. Never starts the game, never installs. Offline proof only: a picture is not a live test."""
import argparse, collections, glob, json, math, os, re, shutil, struct, subprocess, sys, time
import numpy as np
from PIL import Image, ImageDraw
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import custom_ff_core as C
import bo3_character_to_ff as X
import hero_bodies
import bw_paths
CM = 2.54
DATA = os.path.join(os.path.dirname(HERE), 'data', 'characters')
OUT = os.environ.get('BW_OWN_CHARACTERS') or r'E:\zm_bo7_custom_ff\_characters'
ZONES = os.path.dirname(OUT)
PIC = 512                       # biggest picture side
ERAS = ['', 'CALL OF DUTY', 'THE OLD REPUBLIC', 'THE CLONE WARS', 'REIGN OF THE EMPIRE', 'AGE OF REBELLION', 'THE NEW REPUBLIC', 'RISE OF THE FIRST ORDER',
        'HOLIDAY', 'LEGO']


class Missing(C.BadInput):
    """this character can not be made; the text is one clear sentence"""


# ------------------------------------------------------------------------------------------------ who, and where is the model
def slug(name):
    return re.sub(r'[^a-z0-9]+', '_', name.lower()).strip('_')


def heroes():
    with open(os.path.join(DATA, 'characters.json'), encoding='utf-8') as f:
        rows = [h for h in json.load(f)['heroes'] if h['idx'] > 0]
    used, out = set(), []
    for h in rows:
        s = slug(h['row']['name'])[:40].strip('_')
        s = s if s not in used else '%s_%d' % (s, h['idx'])
        used.add(s)
        era = h['row'].get('era') or 0
        out.append({'idx': h['idx'], 'name': h['row']['name'], 'slug': s, 'era': ERAS[era - 0] if era < len(ERAS) else '?', 'bo3_id': h.get('bo3_id')})
    return out


def is_star_wars(h):
    return h['era'] not in ('', '?', 'CALL OF DUTY', 'HOLIDAY')


def pick(text, rows=None):
    rows = rows or heroes()
    t = str(text).strip()
    if t.isdigit():
        r = [h for h in rows if h['idx'] == int(t)]
        if not r:
            raise Missing('There is no character number %s.' % t)
        return r[0]
    s = slug(t)
    r = [h for h in rows if h['name'].lower() == t.lower() or h['slug'] == s] or [h for h in rows if s and s in h['slug']]
    if len(r) == 1:
        return r[0]
    if not r:
        raise Missing('No character is called "%s".' % t)
    raise Missing('"%s" fits %d characters (%s): say the number or the whole name.' % (t, len(r), ', '.join('%d %s' % (h['idx'], h['name']) for h in r[:6])))


def mod_tools():
    import bo3_map_checker as K
    r = K.find_tools_root()
    r = r[0] if isinstance(r, tuple) else r
    return str(r) if r else None


ENTRY = re.compile(r'\t"([^"]+)" \( "(xmodel|material|image)\.gdf" \)\s*\{(.*?)\n\t\}', re.S)
CHILD = re.compile(r'\t"([^"]+)" \[ "([^"]+)" \]\s*\{(.*?)\n\t\}', re.S)
PROP = re.compile(r'"([^"]+)" "([^"]*)"')
KEEP = {'xmodel': ('filename', 'scale', 'skinOverride'), 'image': ('baseImage',),
        'material': ('colorMap', 'normalMap', 'glossMap', 'occMap', 'specColorMap', 'materialType', 'colorTint')}
BOOK = 2                        # goes up when KEEP changes: an older saved list is read again


def read_gdt(text, into):
    """one .gdt: only what a model needs"""
    def put(kind, name, body, base):
        p = dict(PROP.findall(body))
        into[kind][name.lower()] = dict(base, **{k: p[k].replace('\\\\', '\\') for k in KEEP[kind] if p.get(k)})
    for name, kind, body in ENTRY.findall(text):
        put(kind, name, body, {})
    for name, parent, body in CHILD.findall(text):                             # a copy of another entry with a few changes
        for kind in KEEP:
            if parent.lower() in into[kind]:
                put(kind, name, body, into[kind][parent.lower()])


class Book:
    """the owner's BO3 asset lists (.gdt): model -> file, material -> pictures. The project's own lists win over the Mod Tools' stock ones"""

    def __init__(self, project=None, tools=None, cache=None):
        self.project, self.tools = project or bw_paths.bo3_project(), tools or mod_tools()
        if not self.project or not os.path.isfile(os.path.join(self.project, 'sheets', 'player_characters.json')):
            raise Missing('The BO3 project (its sheets\\player_characters.json) was not found: set bo3_project in Paths.')
        files = []
        if self.tools:
            files = sorted(glob.glob(os.path.join(self.tools, 'model_export', 't7_characters*.gdt'))) + [
                p for p in sorted(glob.glob(os.path.join(self.tools, 'source_data', '*.gdt'))) if re.search(r't7_char|zm_outbreak|battlefront|ultimis', os.path.basename(p), re.I)]
        files += sorted(glob.glob(os.path.join(self.project, 'source_data', '*.gdt')))
        key = [['list', BOOK, 0]] + [[p, os.path.getsize(p), int(os.path.getmtime(p))] for p in files]
        cache = cache or os.path.join(OUT, '_book.json')
        try:
            with open(cache, encoding='utf-8') as f:
                j = json.load(f)
        except (OSError, ValueError):
            j = {}
        if j.get('key') != key:
            j = {'key': key, 'xmodel': {}, 'material': {}, 'image': {}}
            for p in files:
                with open(p, encoding='utf-8', errors='replace') as f:
                    read_gdt(f.read(), j)
            os.makedirs(os.path.dirname(cache), exist_ok=True)
            with open(cache, 'w', encoding='utf-8') as f:
                json.dump(j, f)
        self.j = j
        with open(os.path.join(self.project, 'sheets', 'player_characters.json'), encoding='utf-8') as f:
            self.sheet = {r['id']: r for r in json.load(f) if 'id' in r}

    def file(self, rel, sub=''):
        for r in (self.tools, self.project):
            p = os.path.join(r, sub, rel) if r else ''
            if os.path.isfile(p):
                return p
        return None

    def model(self, name):
        e = self.j['xmodel'].get((name or '').lower())
        return self.file(e['filename'], 'model_export') if e and e.get('filename') else None

    def picture(self, image):
        e = self.j['image'].get((image or '').lower())
        return self.file(e['baseImage']) if e and e.get('baseImage') else None


# a name in characters.json without a row in the BO3 project: the BO3 game's own specialist
STOCK = {n: 'c_t7_mp_%s_mpc_fb1_skin1' % m for n, m in (('OUTRIDER', 'hunter'), ('SERAPH', 'gunslinger'), ('NOMAD', 'nomad'), ('REAPER', 'reaper'),
                                                        ('SPECTRE', 'assassin'), ('FIREBREAK', 'firebreak'))}
# the same original body again, where the first file is broken or not readable: name -> (name, parts that are left out, what was done)
AGAIN = {
    'zm_outbreak_clone_p2_2017': ('zm_outbreak_hero_bf17_clone17_officer', ('officer_',), 'arms of the first file are torn: same original meshes from the officer file, without his antennas'),
    'zm_outbreak_imp_stormtrooper_2017': ('zm_outbreak_hero_bf17_storm17_heavy', ('backpack',), 'arms of the first file are torn: same original meshes from the heavy file, without the backpack'),
    'zm_outbreak_imp_scout_2017': ('zm_outbreak_hero_bf17_scout17_specialist', (), 'arms of the first file are torn: same original meshes from the second file'),
    'c_zom_dlc3_dempsey_mpc_fb': ('c_zom_dlc3_dempsey_cin_fb', (), 'the body of the BO3 story scenes (same man, same clothes)'),
    'c_zom_dlc3_nikolai_mpc_fb': ('c_zom_dlc3_nikolai_cin_fb', (), 'the body of the BO3 story scenes (same man, same clothes)'),
    'c_zom_dlc3_takeo_mpc_fb': ('c_zom_dlc3_takeo_cin_fb', (), 'the body of the BO3 story scenes (same man, same clothes)')}


# the owner's BO3 map put Star Wars heroes under the names of the game's own people, or its file of them has no colour / a twisted neck: these come
# straight from the BO3 game (12-25, pictures looked at): number in characters.json -> the game's own model
GAME = {33: 'c_zom_der_dempsey_mpc_fb', 34: 'c_zom_der_nikolai_mpc_fb', 36: 'c_zom_der_takeo_mpc_fb', 38: 'c_t7_zm_dlchd_waw_dempsey_mpc_fb',
        39: 'c_t7_zm_dlchd_nikolai_waw_mpc_fb', 40: 'c_t7_zm_dlchd_richtofen_waw_mpc_fb', 41: 'c_t7_zm_dlchd_waw_takeo_mpc_fb',
        42: 'c_t7_mp_warrior_mpc_fb1_skin1', 43: 'c_t7_mp_battery_mpc_fb1_skin1', 44: 'c_t7_mp_technomancer_mpc_fb1_skin1'}
GAME_NOTE = "the BO3 game's own model"


def source(h, book):
    """where this character's model comes from; a name of the game that the BO3 map took over goes to the game's own model"""
    if h['idx'] in GAME:
        return {'kind': 'game', 'names': [GAME[h['idx']]], 'parts': [GAME[h['idx']]], 'why': '', 'drop': (), 'note': GAME_NOTE}
    s = _source(h, book)
    if s['kind'] == 'bo3' and any(str(n).startswith('c_') for n in s['names']) and any('zm_outbreak_' in os.path.basename(p).lower() for p in s['parts']):
        s = dict(s, kind='game', parts=s['names'], note=GAME_NOTE + ' (the BO3 map uses its name for somebody else)')
    return s


def _source(h, book):
    """-> {'kind': 'bo3' | 'game' | 'download' | 'none', 'names': [...], 'parts': [...], 'why': sentence}"""
    r = book.sheet.get(h['bo3_id']) or {}
    body = r.get('body') or (STOCK.get(h['name']) if not r else None)
    if body:
        body, drop, note = AGAIN.get(body, (body, (), ''))
        parts = [body] + ([r['head']] if r.get('head') else [])
        got = [book.model(p) for p in parts]
        return {'kind': 'bo3' if all(got) else 'game', 'names': parts, 'parts': got if all(got) else parts, 'why': '', 'drop': drop, 'note': note}
    folder = r.get('folder')
    if folder and os.path.isdir(folder):
        return {'kind': 'download', 'names': [os.path.basename(folder)], 'parts': [folder], 'why': ''}
    return {'kind': 'none', 'names': [], 'parts': [], 'why': 'no model of this character was found on this PC.'}


# ------------------------------------------------------------------------------------------------ the model file of BO3's Mod Tools
def lz4(src, size):
    out, i, end = bytearray(), 0, len(src)
    while i < end:
        token = src[i]
        i += 1
        n = token >> 4
        if n == 15:
            while True:
                b = src[i]
                i += 1
                n += b
                if b != 255:
                    break
        out += src[i:i + n]
        i += n
        if i >= end:
            break
        off = src[i] | src[i + 1] << 8
        i += 2
        n = token & 15
        if n == 15:
            while True:
                b = src[i]
                i += 1
                n += b
                if b != 255:
                    break
        n += 4
        at = len(out) - off
        if off <= 0 or at < 0:
            raise C.BadInput('broken model file')
        out += out[at:at + n] if off >= n else (bytes(out[at:]) * (n // off + 1))[:n]
    if len(out) != size:
        raise C.BadInput('broken model file (size)')
    return bytes(out)


def _text(b, p):
    e = b.index(b'\0', p)
    return b[p:e].decode('latin1'), p + (e - p + 4) // 4 * 4


TURN = np.array([[0, -1, 0], [1, 0, 0], [0, 0, 1.0]])                           # BO3 files look along -Y, BO7 along +X


def _corner(index):
    return np.dtype(index + [('nt', '<u2'), ('n', '<i2', 3), ('ct', '<u4'), ('c', '<u4'), ('ut', '<u2'), ('l', '<u2'), ('uv', '<f4', 2)])


CORNER = {0x8F03: _corner([('t', '<u2'), ('v', '<u2')]), 0xB097: _corner([('t', '<u4'), ('v', '<u4')])}


def read_bin(path):
    """.xmodel_bin -> bones and meshes exactly like bo3_character_to_ff.read (cm, looking along +X)"""
    with open(path, 'rb') as f:
        d = f.read()
    if d[:5] != b'*LZ4*':
        raise C.BadInput('not a compressed model file: ' + os.path.basename(path))
    b = lz4(d[9:], struct.unpack_from('<I', d, 5)[0])
    up, p, end = struct.unpack_from, 0, len(b)
    bones, pos, wts, mats, corners, tmat, cur = [], [], [], {}, None, None, None
    while p < end:
        tag, sh = up('<Hh', b, p)
        p += 4
        if tag in CORNER:                                                      # a point (before the faces)
            if tag == 0xB097:
                p += 4
            pos.append((0, 0, 0))
            wts.append([])
        elif tag == 0x9383:
            v = up('<3f', b, p)
            p += 12
            if pos:
                pos[-1] = v
            else:
                cur['o'] = v
        elif tag == 0xF1AB:
            wts[-1].append((sh, up('<f', b, p)[0]))
            p += 4
        elif tag in (0xEA46, 0x46C8, 0x24D1, 0x76BA, 0x950D, 0x62AF):        # counts
            pass
        elif tag == 0xC355:
            _t, p = _text(b, p)
        elif tag in (0x2AEC, 0x7836):                                          # many points, loose extra bones
            p += 4
        elif tag == 0xBE92:                                                    # the faces: all the same size
            n = up('<I', b, p)[0]
            p += 4
            head = 4 if up('<H', b, p)[0] == 0x562F else 8                     # TRI: object and material as bytes, TRI16: as shorts
            t = up('<H', b, p + head)[0]
            if t not in CORNER:
                raise C.BadInput('this model file has a face layout I do not know: ' + os.path.basename(path))
            rec = np.dtype([('h', 'u1', head), ('c', CORNER[t], 3)])
            a = np.frombuffer(b, rec, n, p)
            corners = a['c']
            if n and not ((corners['nt'] == 0x89EC).all() and (corners['ut'] == 0x1AD4).all() and (corners['l'] == 1).all()):
                raise C.BadInput('this model file has a face layout I do not know: ' + os.path.basename(path))
            tmat = a['h'][:, 3].astype(int) if head == 4 else None
            if head == 8:
                tmat = np.frombuffer(a['h'].tobytes(), '<u2').reshape(-1, 4)[:, 2].astype(int)
            p += rec.itemsize * n
        elif tag == 0xF099:                                                    # bone: index, parent, name
            _i, par = up('<ii', b, p)
            nm, p = _text(b, p + 8)
            bones.append({'n': nm.lower(), 'p': par})
        elif tag == 0xDD9A:
            cur = bones[sh]
        elif tag == 0x1C56:
            p += 12
        elif tag in (0xDCFD, 0xCCDC, 0xFCBF):
            cur[{0xDCFD: 'x', 0xCCDC: 'y', 0xFCBF: 'z'}[tag]] = up('<3h', b, p - 2)
            p += 4
        elif tag == 0x87D4:
            _t, p = _text(b, p)
        elif tag == 0xA1B2:
            break
        else:
            raise C.BadInput('unknown block %04x in %s' % (tag, os.path.basename(path)))
    for m in re.finditer(rb'\x00\xa7', b[p - 4:]):                             # materials: number, name, kind, picture (the colours after them are not used)
        q = p - 4 + m.start()
        if q % 4 == 0 and b[q + 4:q + 5].isalnum():
            nm = _text(b, q + 4)[0]
            mats.setdefault(up('<H', b, q + 2)[0], nm)
    if corners is None or not len(corners):
        raise C.BadInput('no faces in ' + os.path.basename(path))
    out = []
    for q in bones:
        M = np.eye(4)
        if 'x' in q:
            M[:3, :3] = TURN @ (np.array([q['x'], q['y'], q['z']], float).T / 32767)
        M[:3, 3] = TURN @ np.array(q.get('o', (0, 0, 0)), float) * CM
        out.append([q['n'], q['p'], M[:3, 3].copy(), None, None, M])
    P, k = np.array(pos, float) @ TURN.T * CM, max([1] + [len(w) for w in wts])
    wb, wv = np.zeros((len(P), k), int), np.zeros((len(P), k))
    for i, w in enumerate(wts):
        for j, (n, v) in enumerate(w):
            wb[i, j], wv[i, j] = n, v
    wv[wv.sum(1) <= 0, 0] = 1
    meshes = []
    for mi in np.unique(tmat):
        c = corners[tmat == mi].reshape(-1)
        raw = np.column_stack([c['v'].astype(np.int64), c['n'].astype(np.int64), np.round(c['uv'].astype(float) * 16384).astype(np.int64)])
        _u, first, inv = np.unique(raw, axis=0, return_index=True, return_inverse=True)
        v, N = c['v'][first].astype(int), c['n'][first].astype(float) / 32767 @ TURN.T
        N /= np.linalg.norm(N, axis=1)[:, None] + 1e-9
        meshes.append({'vp': P[v], 'vn': N, 'u0': c['uv'][first].astype('f4'), 'f': np.asarray(inv).reshape(-1, 3).astype(np.int64), 'mi': [k], 'wb': wb[v].reshape(-1),
                       'wv': wv[v].reshape(-1), 'm': mats.get(int(mi), 'material_%d' % mi)})
    return out, meshes


# ------------------------------------------------------------------------------------------------ bones with other names
SIDE = {'l': 'le', 'r': 'ri', 'left': 'le', 'right': 'ri'}
PART = {'thigh': 'j_hip', 'upleg': 'j_hip', 'hip': 'j_hip', 'calf': 'j_knee', 'leg': 'j_knee', 'shin': 'j_knee', 'knee': 'j_knee', 'foot': 'j_ankle', 'ankle': 'j_ankle',
        'toe0': 'j_ball', 'toe': 'j_ball', 'toebase': 'j_ball', 'ball': 'j_ball', 'clavicle': 'j_clavicle', 'shoulder': 'j_clavicle', 'upperarm': 'j_shoulder',
        'uparm': 'j_shoulder', 'arm': 'j_shoulder', 'forearm': 'j_elbow', 'lowerarm': 'j_elbow', 'elbow': 'j_elbow', 'hand': 'j_wrist', 'wrist': 'j_wrist'}
MIDDLE = {'pelvis': 'j_mainroot', 'hips': 'j_mainroot', 'spine': 'j_spinelower', 'spine1': 'j_spineupper', 'spine2': 'j_spine4', 'spine4': 'j_spine4', 'spine3': 'j_spine4',
          'chest': 'j_spine4', 'neck': 'j_neck', 'neck1': 'j_neck', 'head': 'j_head', 'head1': 'j_head'}
FINGER = {'0': 'thumb', '1': 'index', '2': 'mid', '3': 'ring', '4': 'pinky'}


def alias(name):
    """the CoD name of a bone of a Source, Biped or Mixamo skeleton (or None)"""
    n = re.sub(r'^(valvebiped[._]?|mixamorig\d*[:_]?|character1[:_]|def[-_])', '', name.lower())
    n = re.sub(r'[ .\-]+', '_', re.sub(r'^bip0?1[ _.]*', '', n))
    m = re.match(r'^(left|right)_?(?:hand)?_?(thumb|index|middle|ring|pinky)_?([123])$', n)
    if m:
        return 'j_%s_%s_%s' % (m[2].replace('middle', 'mid'), SIDE[m[1]], m[3])
    s = None
    for pat in (r'^(left|right|l|r)_(.+)$', r'^(left|right)(.+)$', r'^(.+)_(left|right|l|r)$'):
        m = re.match(pat, n)
        if m:
            s, n = (SIDE[m[1]], m[2]) if m[1] in SIDE else (SIDE[m[2]], m[1])
            break
    if not s:
        return MIDDLE.get(n)
    m = re.match(r'^finger_?([0-4])([12]?)$', n)
    if m:
        return 'j_%s_%s_%d' % (FINGER[m[1]], s, int(m[2] or 0) + 1)
    return PART[n] + '_' + s if n in PART else None


NEED = ['j_mainroot', 'j_spine4', 'j_neck', 'j_head'] + [p + s for p in ('j_hip', 'j_knee', 'j_ankle', 'j_shoulder', 'j_elbow', 'j_wrist') for s in ('_le', '_ri')]


def bo7_names(bones):
    """BO7's names on the bones, in place: the same name, another skeleton's name, then the mirror of the other side. -> [bones that are missing]"""
    have = {b[0] for b in bones}
    if sum(n in have for n in NEED) < 6:
        for b in bones:
            n = alias(b[0])
            if n and n not in have:
                have.add(n)
                b[0] = n
    at = {b[0]: b for b in bones}
    for n in [x for x in NEED if x not in at]:
        if n[-3:] in ('_le', '_ri'):                                           # BO3's player has "shoulder" where j_shoulder_ri should be
            o = at.get(n[:-2] + ('ri' if n.endswith('le') else 'le'))
            c = [b for b in bones if o is not None and not b[0].startswith(('j_', 'tag_')) and np.linalg.norm(b[2] - o[2] * (1, -1, 1)) < 2]
            if c:
                c[0][0] = n
        elif n[2:] in at:
            at[n[2:]][0] = n
    have = {b[0] for b in bones}
    return [n for n in NEED if n not in have]


def retarget(bones, skel):
    """hero_bodies.retarget (12-22) over this one: chest, neck and head stay together, soles on the floor"""
    return hero_bodies.retarget(bones, skel, _retarget, X.turn)


def _retarget(bones, skel):
    """bo3_character_to_ff.retarget + the palm turned with all five fingers, not only with the middle one"""
    rt = X.retarget(bones, skel)
    at7, at3 = {b['name']: i for i, b in enumerate(skel)}, {b[0]: i for i, b in enumerate(bones)}
    for s in ('le', 'ri'):
        w, f = 'j_wrist_' + s, [x for x in ('j_%s_%s_1' % (x, s) for x in ('index', 'mid', 'ring', 'pinky', 'thumb')) if x in at3 and x in at7]
        if w not in at3 or len(f) < 3:
            continue
        a = np.array([bones[at3[x]][2] - bones[at3[w]][2] for x in f])
        b = np.array([np.array(skel[at7[x]]['wp']) - skel[at7[w]]['wp'] for x in f])
        a, b = (q / (np.linalg.norm(q, axis=1)[:, None] + 1e-9) for q in (a, b))
        u, _s, vt = np.linalg.svd(b.T @ a)
        R = u @ np.diag([1, 1, np.sign(np.linalg.det(u @ vt))]) @ vt
        T = np.array(skel[at7[w]]['wp']) - R @ bones[at3[w]][2]
        rt = [(r[0], R, T) if r[0] == at7[w] else r for r in rt]
    return rt


def loose(bones, meshes, tol=30.0):
    """how much of the hands and feet lies far from the bone it hangs on: a body that never fitted its skeleton (0..1)

    `tol` is in cm and is scaled by the caller to the figure's own height: a fixed 30 cm is a fair line for a 185 cm
    human and half the body of a 66 cm Yoda, which failed every small character by construction, not by bad geometry.
    """
    at, far, all_ = {i: b for i, b in enumerate(bones) if re.match(r'j_(wrist|ankle|elbow|knee|head)(_|$)', b[0])}, 0, 0
    for m in meshes:
        wb, wv = m['wb'].reshape(len(m['vp']), -1), m['wv'].reshape(len(m['vp']), -1)
        main = wb[np.arange(len(wb)), wv.argmax(1)]
        for i, b in at.items():
            v = m['vp'][main == i]
            if len(v):
                c = [q[2] for q in bones if q[0] == X.NEXT.get(b[0])] or [b[2]]
                d = c[0] - b[2]
                t = np.clip((v - b[2]) @ d / (d @ d + 1e-9), 0, 1)[:, None]
                far += int((np.linalg.norm(v - b[2] - t * d, axis=1) > tol).sum())
                all_ += len(v)
    return far / all_ if all_ else 0.0


def brick(bones, meshes, skel, k=1.35, why=None):
    """LEGO figures are 109 cm high and every part sits on one bone of a 180 cm man, far from its joint. The parts are put on BO7's joints: legs and
    body longer, arms and hands moved and turned, the head only bigger. The legs can bend. -> meshes that are already on BO7's stand, or None"""
    at7, at = {b['name']: np.array(b['wp'], float) for b in skel}, {b[0]: i for i, b in enumerate(bones)}
    main = [m['wb'].reshape(len(m['vp']), -1)[np.arange(len(m['vp'])), m['wv'].reshape(len(m['vp']), -1).argmax(1)] for m in meshes]

    def part(*names):
        ids = [at[n] for n in names if n in at]
        v = [m['vp'][np.isin(w, ids)] for m, w in zip(meshes, main)]
        v = np.concatenate(v) if v else np.zeros((0, 3))
        return v if len(v) else None
    legs, head, torso = part('j_hip_le', 'j_hip_ri'), part('j_head'), part('j_spine4')
    if legs is None or head is None or torso is None:
        if why is not None:
            missing = [n for n, v in (('legs (j_hip_le/ri)', legs), ('head (j_head)', head),
                                      ('torso (j_spine4)', torso)) if v is None]
            why['declined'] = 'no vertices weighted to ' + ', '.join(missing)
        return None
    hip, neck = float(np.percentile(legs[:, 2], 97)), float(np.percentile(torso[:, 2], 97))
    if not 8 < hip < neck - 5:
        if why is not None:
            why['declined'] = 'hips at z=%.1f, neck at z=%.1f: the figure is not a standing body' % (hip, neck)
        return None
    xc = float(np.median(torso[:, 0]))
    hip7, neck7, new, i7 = 97.0, float(at7['j_neck'][2]) - 3, [], {b['name']: i for i, b in enumerate(skel)}
    arms = {}
    for s in ('le', 'ri'):
        a, h = part('j_shoulder_' + s), part('j_wrist_' + s)
        if a is None:
            continue
        top = a[a[:, 2] > a[:, 2].max() - 0.2 * np.ptp(a[:, 2])].mean(0)
        low = h.mean(0) if h is not None else a[a[:, 2] < a[:, 2].min() + 0.15 * np.ptp(a[:, 2])].mean(0)
        S, E_, W_ = (at7['j_%s_%s' % (n, s)] for n in ('shoulder', 'elbow', 'wrist'))
        arms[s] = (top, low, S, W_, X.turn(low - top, W_ - S), np.linalg.norm(W_ - S) / max(1, np.linalg.norm(low - top)))
    for m, w in zip(meshes, main):
        v, n = m['vp'].astype(float), m['vn'].astype(float).copy()
        p = np.column_stack([(v[:, 0] - xc) * k - 2.6, v[:, 1] * k, np.interp(v[:, 2], [0, hip, neck], [0, hip7, neck7])])
        over = v[:, 2] > neck
        p[over, 2] = neck7 + (v[over, 2] - neck) * k
        wb, wv = np.zeros((len(v), 4), int), np.zeros((len(v), 4))
        wb[:, 0], wv[:, 0] = i7['j_spine4'], 1
        for i in np.unique(w):
            q, name = w == i, bones[i][0]
            if name.startswith('j_hip_') or name.startswith(('j_knee_', 'j_ankle_', 'j_ball_')):
                s = name[-2:]
                z = p[q, 2]
                a, f = np.clip((62 - z) / 18, 0, 1), np.clip((20 - z) / 10, 0, 1)
                wb[q] = np.column_stack([np.full(q.sum(), i7['j_%s_%s' % (x, s)]) for x in ('hip', 'knee', 'ankle', 'ankle')])
                wv[q] = np.column_stack([1 - a, a * (1 - f), a * f, 0 * a])
            elif name in ('j_mainroot', 'pelvis', 'j_spinelower'):
                wb[q, 0] = i7['j_mainroot']
            elif name in ('j_head', 'j_neck', 'j_helmet'):
                wb[q, 0] = i7['j_head']
                p[q] = np.column_stack([p[q, 0], p[q, 1], neck7 + (v[q, 2] - neck) * k])
            elif name[-2:] in arms and name.startswith(('j_shoulder_', 'j_elbow_', 'j_wrist_')):
                s = name[-2:]
                top, low, S, W_, R, l = arms[s]
                S2 = S + (-0.0, 0, -4)
                if name.startswith('j_wrist_'):
                    p[q], n[q] = (v[q] - low) @ R.T * k + W_, n[q] @ R.T
                    wb[q, 0] = i7['j_wrist_' + s]
                else:
                    p[q], n[q] = (v[q] - top) @ R.T * np.clip(l, 1, 2) + S2, n[q] @ R.T
                    t = np.clip(((p[q] - S) @ (W_ - S) / ((W_ - S) @ (W_ - S)) - 0.42) / 0.2, 0, 1)
                    wb[q, :2] = i7['j_shoulder_' + s], i7['j_elbow_' + s]
                    wv[q, 0], wv[q, 1] = 1 - t, t
        new.append(dict(m, vp=p, vn=n, on_bo7=(wb, wv)))
    if why is not None:
        why['repaired'] = 'parts moved onto BO7 joints (k=%.2f, hip %.1f -> 97.0, neck %.1f -> %.1f)' % (k, hip, neck, neck7)
    return new


# ------------------------------------------------------------------------------------------------ pictures of the surface
FLAT = {'n': (128, 128, 255, 255), 'g': (72, 72, 72, 255), 'o': (255, 255, 255, 255)}


def flat(tex, k, size=(16, 16)):
    """one flat picture per kind and size. 12-09 (Claude 2, HERO-MODELS-403): the linker refuses a material whose normal map
    is not the size of its colour map ([BO7_TEXTURE_SIZE]), so a flat goes in at the colour map's size; 16x16 keeps its old name"""
    size = (int(size[0]), int(size[1]))
    p = os.path.join(tex, 'bw_flat_%s.png' % k if size == (16, 16) else 'bw_flat_%s_%dx%d.png' % (k, size[0], size[1]))
    if not os.path.isfile(p):
        Image.new('RGBA', size, FLAT[k]).save(p)
    return p


def tint_of(m):
    """the colour BO3 paints a grey picture with (12-25: Ruin, Battery and Prophet came out white) -> (linear r g b, only where the picture's alpha
    says so) or None. Checked against the game's own export: 0.333928 0.368627 0.368627 there reads 0.091 0.112 0.112, mask = alpha"""
    try:
        t = np.array([float(x) for x in (m or {}).get('colorTint', '').split()[:3]])
    except ValueError:
        return None
    if len(t) != 3 or t.min() > 0.98:
        return None
    return np.where(t <= 0.04045, t / 12.92, ((np.clip(t, 0, 1) + 0.055) / 1.055) ** 2.4), str(m.get('materialType') or '').endswith('_cc')


EYE = re.compile(r'(^|_)eyes?(ball)?s?(_|$)')
NOT_EYE = re.compile(r'lash|brow(?!n)|shadow|wet|tear|occlusion|_ao(_|$)')
HOLED = re.compile(r'alphatest|transparent|decal|hair|blend|add|2d|glass|transition')


HAIR = re.compile(r'hair|beard|moustache|brow|lash|feather|frill')
STRANDS = 14000                 # hair of one character gets at most this many triangles


def strands(m, picture, most=STRANDS):
    """BO7 gets solid materials only, so a hair card would be a solid plate or be left out (bald heads). The card is cut along its picture instead:
    split into small triangles, and only the ones that lie on hair stay"""
    a = np.asarray(Image.open(picture).convert('RGBA'), np.float32)[..., 3] / 255
    f, idx = m['f'], np.arange(len(m['f']))
    corner = np.eye(3, dtype=np.float64)[None].repeat(len(f), 0)                 # every small triangle as weights of its big one
    def on(c, idx):
        uv = np.einsum('nij,njk->nik', c, m['u0'][f[idx]].astype(float))
        k = np.array([[1, 1, 1], [4, 1, 1], [1, 4, 1], [1, 1, 4]], float); k /= k.sum(1, keepdims=True)
        q = np.einsum('kj,njc->nkc', k, uv)
        return a[(np.mod(q[..., 1], 1) * a.shape[0]).astype(int) % a.shape[0], (np.mod(q[..., 0], 1) * a.shape[1]).astype(int) % a.shape[1]]
    for _ in range(5):
        v = on(corner, idx)
        some = v.max(1) > 0.3
        corner, idx, v = corner[some], idx[some], v[some]
        mixed = v.min(1) < 0.5
        if not mixed.any() or len(idx) + 3 * mixed.sum() > most * 1.6:
            break
        c = corner[mixed]
        A, B, D = c[:, 0], c[:, 1], c[:, 2]
        ab, bd, da = (A + B) / 2, (B + D) / 2, (D + A) / 2
        corner = np.concatenate([corner[~mixed]] + [np.stack(t, 1) for t in ((A, ab, da), (ab, B, bd), (da, bd, D), (ab, bd, da))])
        idx = np.concatenate([idx[~mixed]] + [idx[mixed]] * 4)
    keep = on(corner, idx).mean(1) > 0.42
    corner, idx = corner[keep], idx[keep]
    if not len(idx):
        return None
    key = np.round(np.concatenate([np.repeat(f[idx], 3, 0).astype(float), corner.reshape(-1, 3) * 4096], 1)).astype(np.int64)
    u, first, inv = np.unique(key, axis=0, return_index=True, return_inverse=True)
    src, w = np.repeat(f[idx], 3, 0)[first], corner.reshape(-1, 3)[first]
    out = dict(m, f=np.asarray(inv).reshape(-1, 3).astype(f.dtype))
    top = src[np.arange(len(src)), w.argmax(1)]
    for k, x in m.items():
        if k in ('wb', 'wv'):                                                  # one long list: so many bones for every corner
            out[k] = x.reshape(len(m['vp']), -1)[top].reshape((-1,) + x.shape[1:])
        elif k != 'f' and isinstance(x, np.ndarray) and len(x) == len(m['vp']):
            out[k] = np.einsum('ij,ij...->i...', w, x[src].astype(np.float64)).astype(x.dtype) if k in ('vp', 'vn', 'u0') else x[top]
    n = np.linalg.norm(out['vn'], axis=1, keepdims=True)
    out['vn'] = (out['vn'] / np.maximum(n, 1e-6)).astype(m['vn'].dtype)
    return out


def know(mats, book):
    """what the game's export leaves out (tint, kind of material) comes from the BO3 lists. The eye picture's fourth channel is no hole: without this the eyeballs were left out"""
    for n, m in mats.items():
        g = book.j['material'].get(n.lower()) or {}
        kind, tech = g.get('materialType') or '', str(m.get('techset') or '').split('#')[0]
        if (kind == 'eye' or tech.endswith('/eye') or EYE.search(n.lower())) and not NOT_EYE.search(n.lower()):
            m['alpha'] = 'opaque'
            continue
        if m.get('alpha') == 'cutout' and HAIR.search(n.lower()) and (m.get('albedo') or {}).get('path'):
            m['alpha'], m['strands'] = 'opaque', (m.get('alpha_map') or m['albedo'])['path']
        t = tint_of(g)
        if t and not m.get('color_tint') and not m.get('layers') and (m.get('albedo') or {}).get('path'):
            m['color_tint'] = {'color': [float(x) for x in t[0]], **({'mask': {'channel': 'a', 'path': m['albedo']['path']}} if t[1] else {})}
        if m.get('alpha') == 'auto' and kind.startswith(('lit', 'skin', 'cloth')) and not HOLED.search(kind):
            m['alpha'] = 'opaque'
    return mats


def material(book, name, own, tex, cap=PIC):
    """-> (linker row, refs, note)"""
    m, note = book.j['material'].get(name.lower()), None
    c = book.picture((m or {}).get('colorMap'))
    if not m:
        note = name + ': not in the BO3 lists, grey'
    elif not c:
        note = name + ': its colour picture is not on this PC, grey'
    col = C._rgba(c) if c else Image.new('RGBA', (16, 16), (120, 120, 120, 255))
    k = min(1, cap / max(col.size))
    size = tuple(C._pow2_floor(max(4, round(x * k)), cap) for x in col.size)
    col = col if col.size == size else col.resize(size, Image.LANCZOS)   # RGBA: source alpha kept (batch5)
    q = {x: book.picture((m or {}).get(y)) for x, y in (('n', 'normalMap'), ('g', 'glossMap'), ('o', 'occMap'), ('s', 'specColorMap'))}
    t = tint_of(m)
    if t:
        a = np.asarray(col, float).copy()
        k = a[..., 3:] / 255 if t[1] else 1.0
        a[..., :3] *= ((1 - k) + k * t[0]) ** (1 / 2.2)                        # the tint is linear light, the picture is not
        col = Image.fromarray(np.clip(a, 0, 255).astype(np.uint8), 'RGBA')
    if q['s']:                                                                 # BO3 keeps the colour of metal in its own picture; RGB only, alpha untouched
        a = np.asarray(col, float).copy()
        a[..., :3] = np.clip(a[..., :3] + 0.6 * np.asarray(C._rgba(q['s'], size).convert('RGB'), float), 0, 255)
        col = Image.fromarray(np.clip(a, 0, 255).astype(np.uint8), 'RGBA')
    f = {'a': os.path.join(tex, own + '_col.png')}
    col.save(f['a'])
    for x in 'ngo':
        f[x] = os.path.join(tex, '%s_%s.png' % (own, x)) if q[x] else flat(tex, x, size)
        if q[x]:
            C._rgba(q[x], size).save(f[x])
    alpha_val, techset_val, src_meta = C.resolve_material_props(m if isinstance(m, dict) else None)   # batch5: the material m, not q (the normal/gloss/occ/spec picture dict, which never has alpha/emissive/techset)
    mat_row = {'name': own, 'alpha': alpha_val, 'techset': techset_val, 'albedo': {'path': f['a']}, 'normal': {'path': f['n'], 'encoding': 'xy'},
               'roughness': {'path': f['g'], 'channel': 'r', 'invert': True}, 'occlusion': {'path': f['o'], 'channel': 'r'}}
    if src_meta is not None:
        mat_row['source_material_meta'] = src_meta
    return (mat_row, {'albedo': f['a'], 'normal': f['n']}, note)


# ------------------------------------------------------------------------------------------------ one character
def skeleton():
    with open(X.SKEL, encoding='utf-8') as f:
        return json.load(f)


def model_name(h):
    return 'bw_ch_' + h['slug']


def home(h):
    return os.path.join(OUT, 'made', h['slug'])


def made(h):
    p = os.path.join(home(h), 'character.json')
    if not os.path.isfile(p):
        return None
    with open(p, encoding='utf-8') as f:
        return json.load(f)


def load(h, book, src=None):
    """-> [(bones, meshes, own material function or None)]"""
    src = src or source(h, book)
    if src['kind'] == 'none':
        raise Missing('%s can not be made: %s' % (h['name'], src['why']))
    if src['kind'] == 'download':
        raise Missing('%s can not be made: its only model on this PC is a loose download without a game skeleton (%s).' % (h['name'], src['names'][0]))
    if src['kind'] == 'bo3':
        return [read_bin(p) + (None,) for p in src['parts']]
    import bo3_fetch, bo3_gun_to_ff as G
    s, out = bo3_fetch.Source(), []
    try:
        for n in src['parts']:
            try:
                d = s.model(n)
            except (bo3_fetch.NotFound, RuntimeError) as e:
                raise Missing('%s can not be made: the BO3 game gave no model "%s" (%s).' % (h['name'], n, str(e).split('. ')[0][:120]))
            side = G.Side(d)
            know(side.mats, book)
            bones, meshes = X.read(G.read(d)[0])
            cut = {k: side.img(v['strands']) for k, v in side.mats.items() if v.get('strands')}
            meshes = [q for q in (strands(m, cut[m['m']]) if cut.get(m['m']) else m for m in meshes) if q]
            out.append((bones, meshes) + (lambda name, own, tex, side=side: G.best_material(side, name, own, tex, PIC),))
    finally:
        s.close()
    return out


def _apply_skin_repairs(wb, wv, faces, skel, repair_seams=False, repair_legs=False):
    """Apply opt-in C97 weight-diffusion repairs (SPINE_CHAIN / LEG_PANEL) on BO7 skeleton weights."""
    if not repair_seams and not repair_legs:
        return wb, wv, []
    import bw_character_skin_repairs as SR
    n_verts = len(wb)
    n_bones = len(skel)
    bidx = {b['name']: i for i, b in enumerate(skel)}
    W = np.zeros((n_verts, n_bones), dtype=float)
    for k in range(wb.shape[1]):
        np.add.at(W, (np.arange(n_verts), wb[:, k].astype(int)), wv[:, k].astype(float))
    applied = []
    if repair_seams:
        ids = [bidx[nm] for nm in SR.SPINE_CHAIN if nm in bidx]
        W, moved = SR.diffuse(W, faces, ids, iters=8)
        applied.append('seams:%d' % moved)
    if repair_legs:
        ids = [bidx[nm] for nm in SR.LEG_PANEL if nm in bidx]
        W, moved = SR.diffuse(W, faces, ids, iters=8)
        applied.append('legs:%d' % moved)
    wb2, wv2 = SR.top4(W)
    return wb2.astype(wb.dtype), wv2.astype(wv.dtype), applied


def convert(h, book=None, log=print, repair_seams=False, repair_legs=False):
    """the character with BO7's bones -> <out>\\made\\<slug>: cast, textures, character.json. Raises Missing / BadInput with one sentence"""
    book, skel = book or Book(), skeleton()
    src = source(h, book)
    parts = hero_bodies.repair(load(h, book, src), h, book)
    d, name = home(h), model_name(h)
    shutil.rmtree(d, ignore_errors=True)
    tex = os.path.join(d, 'textures')
    os.makedirs(tex)
    rows, refs, notes, surfs, body, gone, before, off = [], {}, [], [], None, set(), [], 0.0
    for bones, meshes, mat in parts:
        if len(bones) < 2:
            raise Missing('%s can not be made: its model has no skeleton.' % h['name'])
        gap = bo7_names(bones)
        if body is None:
            if gap:
                raise Missing('%s can not be made: its skeleton has no %s.' % (h['name'], ', '.join(gap[:4])))
            body = bones
        elif src['kind'] == 'game':
            X.put_on(body, bones, meshes)
        if '(LEGO' in h['name'] or h['era'] == 'LEGO':
            _why = {}
            _fixed = brick(bones, meshes, skel, why=_why)
            meshes = _fixed or meshes
            notes.append('LEGO repair: ' + (_why.get('repaired') or _why.get('declined') or 'no reason reported'))
        # measured on the mesh that is actually written: skip meshes already on BO7 skeleton (where source bones != BO7 bones)
        _top = max((float(b[2][2]) for b in bones if len(b) > 2 and hasattr(b[2], '__len__')), default=72.8)
        _tol = max(10.0, min(30.0, 30.0 * _top / 72.8))
        _src_meshes = [m for m in meshes if 'on_bo7' not in m]
        if _src_meshes:
            off = max(off, loose(bones, _src_meshes, tol=_tol))
        rt = retarget(bones, skel)
        repair_notes = []
        for m in meshes:
            if any(x in m['m'] for x in src.get('drop') or ()):
                continue
            own = C.material_name(name, m['m'])
            if own in gone:
                continue
            if own not in refs:
                r = mat(m['m'], own, tex) if mat else material(book, m['m'], own, tex)
                if r is None:
                    gone.add(own)
                    notes.append(m['m'] + ': see-through, left out')
                    continue
                rows.append(r[0])
                refs[own] = r[1]
                notes += [r[2]] if r[2] else []
            p, n, wb, wv = (m['vp'], m['vn']) + m['on_bo7'] if 'on_bo7' in m else X.bind(m, rt)
            p, n = (p / CM).astype('f4'), n.astype('f4')
            f, _t = C.orient_faces(p, n, m['f'])
            n, uv, f = hero_bodies.sound(p, n, m['u0'], f)
            if not len(f):
                continue
            if repair_seams or repair_legs:
                wb, wv, _rn = _apply_skin_repairs(wb, wv, f, skel, repair_seams=repair_seams, repair_legs=repair_legs)
                repair_notes.extend(_rn)
            before.append((np.asarray(m['vp'], float) / CM, p.astype(float), f))
            for old, ff in C.split_surface(len(p), f):
                surfs.append((p[old], n[old], uv[old], ff, own, wb[old], wv[old], C.cast_extras(m, old, tangent=False)))   # uv/colour layers kept; skinned tangents need the retarget rotation, not carried (see batch5 report)
    if repair_seams or repair_legs:
        notes.append('skinning repair (non-original; offline evidence only): ' + ', '.join(repair_notes[:6]))
    if src.get('note'):
        notes.insert(0, src['note'])
    if not surfs:
        raise Missing('%s can not be made: nothing solid is in its model.' % h['name'])
    hero_bodies.colours(rows)
    P = np.concatenate([s[0] for s in surfs])
    X.write_cast(os.path.join(d, name + '.cast'), name, surfs, refs, skel)
    info = {'idx': h['idx'], 'name': h['name'], 'slug': h['slug'], 'era': h['era'], 'model': name, 'source_kind': src['kind'], 'source': src['names'],
            'source_bones': len(body), 'surfaces': len(surfs), 'verts': len(P), 'tris': int(sum(len(s[3]) for s in surfs)), 'materials': len(rows),
            'pixels': sum(a * b for a, b in (Image.open(p).size for p in glob.glob(os.path.join(tex, '*.png')))),
            'height_inches': round(float(P[:, 2].max() - P[:, 2].min()), 1), 'radius': float(np.linalg.norm(P, axis=1).max()),
            'stretch_rest': stretch(before), 'loose_limbs': round(off, 3), 'notes': notes, 'rows': rows, 'made': time.strftime('%Y-%m-%d %H:%M')}
    info['stretch_pose'] = stretch([(s[0].astype(float), pose(s[0].astype(float), s[5], s[6], skel), s[3]) for s in surfs])
    with open(os.path.join(d, 'character.json'), 'w', encoding='utf-8') as f:
        json.dump(info, f, indent=1)
    log('%d %s: %d surfaces, %d corners, %d materials, %.0f inches high, torn edges %d / %d, loose limbs %.2f' % (
        h['idx'], h['name'], info['surfaces'], info['verts'], len(rows), info['height_inches'], info['stretch_rest'], info['stretch_pose'], off))
    return info


def stretch(meshes):
    """edges that became much longer (over 4 inches and over 4 times): a limb that explodes has hundreds"""
    n = 0
    for a, b, f in meshes:
        for i, j in ((0, 1), (1, 2), (2, 0)):
            x, y = np.linalg.norm(a[f[:, i]] - a[f[:, j]], axis=1), np.linalg.norm(b[f[:, i]] - b[f[:, j]], axis=1)
            n += int(((y > 4) & (y > 4 * x)).sum())
    return n


# ------------------------------------------------------------------------------------------------ the proof pictures
def axis_turn(ax, deg):
    a, c, s = np.array(ax, float), math.cos(math.radians(deg)), math.sin(math.radians(deg))
    K = np.array([[0, -a[2], a[1]], [a[2], 0, -a[0]], [-a[1], a[0], 0]])
    return np.eye(3) + s * K + (1 - c) * K @ K


# a step with both arms up: (bone, axis, degrees) in the world (x = forward, y = left, z = up)
POSE = [('j_hip_le', (0, 1, 0), -50), ('j_knee_le', (0, 1, 0), 65), ('j_hip_ri', (0, 1, 0), 25), ('j_knee_ri', (0, 1, 0), 25), ('j_shoulder_le', (0, 1, 0), -60),
        ('j_elbow_le', (0, 1, 0), -50), ('j_shoulder_ri', (1, 0, 0), -55), ('j_elbow_ri', (1, 0, 0), -35), ('j_spineupper', (0, 0, 1), 18), ('j_head', (0, 0, 1), 35),
        ('j_wrist_le', (0, 1, 0), -25)]


def pose(v, wb, wv, skel, moves=POSE):
    """the corners after BO7's bones moved"""
    mv, M = {n: axis_turn(a, d) for n, a, d in moves}, []
    for b in skel:
        L = np.eye(4)
        if b['name'] in mv:
            p = np.array(b['wp']) / CM
            L[:3, :3], L[:3, 3] = mv[b['name']], p - mv[b['name']] @ p
        M.append(M[b['parent']] @ L if b['parent'] >= 0 else L)
    M = np.array(M)[wb]
    return ((np.einsum('nkij,nj->nki', M[..., :3, :3], v) + M[..., :3, 3]) * wv[..., None]).sum(1)


def draw(cast, size=(300, 460), views=((0, False), (140, False), (25, True))):
    """a finished cast -> one picture: front, back, the pose"""
    skel, (W, H), cache, cells, rng = skeleton(), size, {}, [], np.random.default_rng(1)
    meshes, tex = X.read(cast)[1], os.path.join(os.path.dirname(cast), 'textures')
    k = (H - 20) / max(78.0, float(max(m['vp'][:, 2].max() for m in meshes)) + 6)
    for yaw, posed in views:
        im, zb, R = np.full((H, W, 3), 0.16, np.float32), np.full((H, W), -1e9, np.float32), axis_turn((0, 0, 1), -yaw)
        for m in meshes:
            v = m['vp'].astype(float)
            if posed:
                v = pose(v, m['wb'].reshape(len(v), -1).astype(int), m['wv'].reshape(len(v), -1).astype(float), skel)
            v, t, u = v @ R.T, m['f'], m['u0']
            f = os.path.join(tex, (m['m'] or '') + '_col.png')
            if f not in cache:
                cache[f] = np.asarray(Image.open(f).convert('RGB'), np.float32) / 255 if os.path.isfile(f) else np.full((4, 4, 3), 0.5, np.float32)
            T, n = cache[f], np.cross(v[t[:, 1]] - v[t[:, 0]], v[t[:, 2]] - v[t[:, 0]])
            ar = np.linalg.norm(n, axis=1)
            sh = 0.4 + 0.6 * np.abs(n @ np.array([0.8, 0.35, 0.49])) / (ar + 1e-9)
            i = np.repeat(np.arange(len(t)), np.minimum((ar * k * k * 1.1).astype(int) + 3, 30000))
            w = rng.random((len(i), 2))
            z = w.sum(1) > 1
            w[z] = 1 - w[z]
            w = np.column_stack([1 - w.sum(1), w])
            P, uv = (v[t[i]] * w[:, :, None]).sum(1), (u[t[i]] * w[:, :, None]).sum(1)
            x, y, dd = (W / 2 + P[:, 1] * k).astype(int), (H - 12 - P[:, 2] * k).astype(int), P[:, 0]
            g = (x >= 0) & (x < W) & (y >= 0) & (y < H)
            x, y, dd, uv, s = x[g], y[g], dd[g], uv[g], sh[i][g]
            o = np.argsort(dd)
            x, y, dd, uv, s = x[o], y[o], dd[o], uv[o], s[o]
            ok = dd >= zb[y, x]
            x, y, dd, uv, s = x[ok], y[ok], dd[ok], uv[ok], s[ok]
            zb[y, x] = dd
            im[y, x] = T[(np.mod(uv[:, 1], 1) * T.shape[0]).astype(int) % T.shape[0], (np.mod(uv[:, 0], 1) * T.shape[1]).astype(int) % T.shape[1]] * s[:, None]
        cells.append((np.clip(im, 0, 1) ** 0.75 * 255).astype(np.uint8))
    return Image.fromarray(np.concatenate(cells, 1))


def picture_path(h):
    return os.path.join(OUT, 'pictures', '%03d_%s.png' % (h['idx'], h['slug']))


def picture(h):
    im = draw(os.path.join(home(h), made(h)['model'] + '.cast'))
    ImageDraw.Draw(im).text((6, 4), '%d %s' % (h['idx'], h['name']), fill=(255, 255, 120))
    p = picture_path(h)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    im.save(p)
    return p


def sheets(rows=None, cols=3, per=12, scale=0.75):
    """contact sheets: 12 characters each (front, back, pose)"""
    got, out = [p for p in map(picture_path, rows or heroes()) if os.path.isfile(p)], []
    for k in range(0, len(got), per):
        ims = [Image.open(p) for p in got[k:k + per]]
        w, hh = int(ims[0].size[0] * scale), int(ims[0].size[1] * scale)
        S = Image.new('RGB', (w * cols, hh * ((len(ims) + cols - 1) // cols)))
        for j, im in enumerate(ims):
            S.paste(im.resize((w, hh), Image.LANCZOS), (j % cols * w, j // cols * hh))
        out.append(os.path.join(OUT, 'sheet_%02d.jpg' % (k // per + 1)))
        S.save(out[-1], quality=88)
    for p in glob.glob(os.path.join(OUT, 'sheet_*.jpg')):
        if p not in out:
            os.remove(p)
    return out


# ------------------------------------------------------------------------------------------------ many at once
def _one(h):
    try:
        i = convert(h, _BOOK[0], log=lambda *_a: None)
        picture(h)
        return h['idx'], i, ''
    except (C.BadInput, RuntimeError, OSError, ValueError, KeyError, IndexError) as e:
        why = str(e) if isinstance(e, Missing) else '%s can not be made: %s' % (h['name'], str(e) or type(e).__name__)
        return h['idx'], None, why.replace('\n', ' ')[:300]


_BOOK = []


def _start():
    quiet()
    _BOOK.append(Book())


def quiet():
    """below-normal priority: other jobs go first"""
    if os.name == 'nt':
        import ctypes
        k = ctypes.windll.kernel32
        k.GetCurrentProcess.restype = ctypes.c_void_p
        k.SetPriorityClass(ctypes.c_void_p(k.GetCurrentProcess()), 0x4000)


def problems(change=None):
    """{idx: the sentence why it could not be made}"""
    p = os.path.join(OUT, 'problems.json')
    try:
        with open(p, encoding='utf-8') as f:
            j = {int(k): v for k, v in json.load(f).items()}
    except (OSError, ValueError):
        j = {}
    if change:
        for k, v in change.items():
            j.pop(k, None)
            if v:
                j[k] = v
        os.makedirs(OUT, exist_ok=True)
        with open(p, 'w', encoding='utf-8') as f:
            json.dump(j, f, indent=1)
    return j


def convert_many(rows, again=False, workers=3, log=print):
    """-> (made, {idx: why not}). What is made already is kept"""
    Book()                                                                     # the lists are read once, before the helpers start
    todo, bad, n = [h for h in rows if again or not made(h) or not os.path.isfile(picture_path(h))], {}, 0
    if todo:
        import multiprocessing as mp
        with mp.Pool(min(workers, len(todo)), _start) as pool:
            for idx, i, why in pool.imap_unordered(_one, todo):
                n += 1
                h = next(q for q in todo if q['idx'] == idx)
                problems({idx: why})
                if why:
                    bad[idx] = why
                log('[%d/%d] %s' % (n, len(todo), why or '%d %s: %d corners, torn %d / %d, loose %.2f' % (
                    idx, h['name'], i['verts'], i['stretch_rest'], i['stretch_pose'], i['loose_limbs'])))
    return [h for h in rows if made(h)], bad


# ------------------------------------------------------------------------------------------------ zones
MY = 'bw_own_my_chars'
PACK = 'bw_own_chars_'
PIXELS = 110e6                  # picture points in one zone (the linker refuses a zone that is too big)
MAX_IN_ZONE = 40
MAPS = ['zm_sat_firefly']       # a zone costs about 389 MB on every map it is loaded on, so it names its maps (at most 4)


def groups(infos, pixels=PIXELS, most=MAX_IN_ZONE):
    out, n = [[]], 0
    for i in infos:
        if out[-1] and (n + i['pixels'] > pixels or len(out[-1]) >= most):
            out.append([])
            n = 0
        out[-1].append(i)
        n += i['pixels']
    return [g for g in out if g]


def zone(folder, infos, maps=None, shown=None, log=print, zones=None):
    """the characters -> <zones>/<folder> (mod.ff + bw_models.json + characters.json)"""
    C.check_folder_name(folder)
    zones = zones or ZONES
    work = os.path.join(zones, '_work_' + folder)
    shutil.rmtree(work, ignore_errors=True)
    tex = os.path.join(OUT, '_flat')
    os.makedirs(tex, exist_ok=True)
    os.makedirs(work)
    rows, models, notes = [], [], []
    for i in infos:
        for r in i['rows']:
            r = json.loads(json.dumps(r))
            with Image.open(r['albedo']['path']) as im:
                size = im.size
            for k, x in (('normal', 'n'), ('roughness', 'g'), ('occlusion', 'o')):
                if 'bw_flat_' in r[k]['path']:                                 # one flat picture per size (linker: same size as colour)
                    r[k]['path'] = flat(tex, x, size)
            rows.append(r)
        models.append({'name': i['model'], 'source': ' + '.join(i['source']), 'cast': os.path.join(OUT, 'made', i['slug'], i['model'] + '.cast'), 'radius': i['radius'],
                       'placement': None, 'surfaces': i['surfaces'], 'verts': i['verts'], 'tris': i['tris'], 'turned': 0})
        notes += ['%s: %s' % (i['name'], n) for n in i['notes'][:6]]
    side = os.path.join(work, 'materials.json')
    with open(side, 'w', encoding='utf-8') as f:
        json.dump({'materials': rows}, f, indent=1)
    lk, z = C.linker_exe(), 'kmod_' + folder
    ff, _p = C.linker_build(lk, C.linker_profile(lk), z, side, models, os.path.join(work, 'build'), log)
    mod, _g = C.write_mod(zones, folder, ff, z, models, {'gsc': 'none', 'name': shown or folder, 'author': 'Blackwing', 'zone_maps': maps or MAPS,
                                                         'source_label': "the owner's BO3 project and BO3 install"}, notes, log=log)
    with open(os.path.join(mod, 'characters.json'), 'w', encoding='utf-8') as f:
        json.dump({'format': 'blackwing_own_characters/1', 'zone': z, 'live_tested': False,
                   'characters': [{k: i[k] for k in ('idx', 'name', 'slug', 'era', 'model', 'verts', 'height_inches')} for i in infos]}, f, indent=1)
    shutil.copyfile(os.path.join(work, 'build', 'linker.log'), os.path.join(zones, folder + '.linker.log'))
    shutil.rmtree(work, ignore_errors=True)
    return mod


# ------------------------------------------------------------------------------------------------ one hero for a live test
# 12-09 HERO-MODELS-405 (Claude 2): the manual steps of HERO-MODELS-403 as one command. Builds a folder to REVIEW (staged), never
# installs, never starts the game. The live run and the install stay owner-gated.
HERO_PROBE_IN = os.path.join(HERE, 'own_character_hero_probe.gsc.in')
PROBE_MOD, PROBE_GSC, PROBE_NAME = 'zz_blackwing_anim_probe', 'zm_blackwing_anim_probe.gsc', 'custom_scripts/zm_blackwing_anim_probe.gsc'
PROBE_H1 = '// zm_blackwing_anim_probe.gsc - Blackwing ANIMATION PROBE (12-06, Claude).'
PROBE_H2 = '// zm_blackwing_anim_probe.gsc - Blackwing ANIMATION PROBE (12-06, Claude; 12-09 + HERO-MODELS-{TAG} part, Claude 2).'
TESTER = 'hybrid_anim_probe.json'
MAP_LABEL = {'zm_sat_mantis': 'Paradox Junction'}


def _sub(text, h, tag, zone_name, model):
    ip = 'Star Wars' if is_star_wars(h) else 'third-party'
    for a, b in (('{MODEL}', model), ('{ZONE}', zone_name), ('{TAG}', str(tag)), ('{IDX}', str(h['idx'])), ('{IP}', ip)):
        text = text.replace(a, b)
    return text


def hero_probe_gsc(base, h, tag, zone_name, model):
    """the installed anim probe + the hero block (a: 4 stock clips on the model, b: Route B on the host, restore of the old pick)"""
    if PROBE_H1 not in base:
        raise C.BadInput('the anim probe does not start with the 12-06 header line, so it is not the file this tool knows')
    i = base.rstrip().rfind('}')
    if i < 0 or 'bw_ap_main()' not in base:
        raise C.BadInput('the anim probe has no bw_ap_main() to extend')
    with open(HERO_PROBE_IN, encoding='utf-8', newline='') as f:
        block = f.read()
    head = base[:i].rstrip('\n') + '\n'
    return head.replace(PROBE_H1, _sub(PROBE_H2, h, tag, zone_name, model), 1) + _sub(block, h, tag, zone_name, model)


def hero_tester(base, tag, zone_name, model):
    """the 12-06 anim-probe tester script + the hero waits, checks and screenshots (only for the map that script starts)"""
    d = json.loads(base)
    s, t, mp = d['steps'], str(tag), d['vars']['map']
    if not s or s[-1].get('type') != 'close_game':
        raise C.BadInput('the anim-probe tester script does not end with close_game')
    d['name'] = 'hybrid_hero_probe_' + t
    d['description'] = (
        "HERO-MODELS-%s (Claude 2, staged): hybrid_anim_probe + the hero part. Same arm (autostart anim_probe, bwanim=1), same map (%s, %s). "
        "After the 4 stock-rig clips: (a) the same 4 clips on %s (zone %s, OWNER ONLY), (b) Route B on the host via the hero dvars, third person. "
        "Proof = bw_anim_st HERO%s lines + hero gsc line + screenshots. Needs zz_blackwing_anim_probe %s build + the zone installed (owner GO)."
        " The probe puts the owner's old hero pick back 90 s after (b) or at game_ended; the script waits for that line before closing."
        % (t, MAP_LABEL.get(mp, mp), mp, model, zone_name, t, t))
    add = [
        {"type": "wait_log", "regex": "bw_anim_st = HERO%s (a DONE|FAILED)" % t, "timeout": 60, "label": "hero part (a) finished"},
        {"type": "screenshot", "name": "hero_a_poses"},
        {"type": "check_log", "regex": "bw_anim_st = HERO%s a DONE %s: 4/4 clips started" % (t, model), "label": "(a) 4/4 stock clips started on the hero model"},
        {"type": "wait", "s": 4},
        {"type": "screenshot", "name": "hero_a_poses_later"},
        {"type": "wait_log", "regex": "bw_anim_st = HERO%s b DONE" % t, "timeout": 60, "label": "hero part (b) finished"},
        {"type": "screenshot", "name": "hero_b_third_person"},
        {"type": "check_log", "regex": "hero gsc: BODY %s" % model, "label": "(b) hero script reports Route B body = our model"},
        {"type": "check_log", "regex": "bw_anim_st = HERO%s b DONE host model now %s = OURS" % (t, model), "label": "(b) host model is ours"},
        {"type": "wait", "s": 6},
        {"type": "screenshot", "name": "hero_b_later"},
        {"type": "check_log", "regex": "Com_ERROR", "expect": "absent", "label": "no Com_ERROR after the hero part"},
        {"type": "wait_log", "regex": "bw_anim_st = HERO%s restored the old hero pick" % t, "timeout": 130,
         "label": "old hero pick put back (Claude 10 review: the menu Lua saves hero dvars)"},
        {"type": "wait", "s": 3},
        {"type": "screenshot", "name": "hero_restored"},
    ]
    d['steps'] = s[:-1] + add + [s[-1]]
    return d


def mark_owner_only(mod, h, info, tag, zone_name, map_name):
    """OWNER ONLY in mod.json (name, description, owner_only) and a README banner: these models are third-party IP"""
    ip = 'Star Wars third-party' if is_star_wars(h) else 'third-party'
    where = map_name + (' (%s)' % MAP_LABEL[map_name] if map_name in MAP_LABEL else '')
    p = os.path.join(mod, 'mod.json')
    with open(p, encoding='utf-8') as f:
        m = json.load(f)
    m['zone_maps'] = [map_name]
    m['description'] = ("OWNER ONLY - never in a friends' zip or any public release (%s model; owner decision pending). "
                        "HERO-MODELS-%s test zone: 1 model (%s, BO3 hero moved onto BO7's %d-bone human skeleton). "
                        "Served by Stock Mod Zones as %s, only on %s. Visual only. Switch off after the test."
                        % (ip, tag, info['model'], len(skeleton()), zone_name, where))
    m['owner_only'] = True
    with open(p, 'w', encoding='utf-8') as f:
        json.dump(m, f, indent=4)
    p = os.path.join(mod, 'README.md')
    with open(p, encoding='utf-8') as f:
        r = f.read()
    r = ("# OWNER ONLY - HERO-MODELS-%s test zone (%s)\n\n"
         "Never copy this folder into a friends' zip, a PLAYTEST folder, GitHub or the Workshop. %s; the owner decides later. "
         "Loads only on %s. Switch it off after the test.\n\n"
         % (tag, info['name'], 'Star Wars is third-party IP' if is_star_wars(h) else 'This model is third-party IP', where)) + r
    with open(p, 'w', encoding='utf-8', newline='\n') as f:
        f.write(r)


def _sums(out):
    import hashlib
    rows = []
    for dp, dn, fn in os.walk(out):
        dn[:] = sorted(d for d in dn if not d.endswith('_asm'))
        for n in sorted(fn):
            q = os.path.join(dp, n)
            rel = os.path.relpath(q, out).replace('\\', '/')
            if rel != 'SHA256SUMS.txt':
                with open(q, 'rb') as f:
                    rows.append('%s *./%s' % (hashlib.sha256(f.read()).hexdigest(), rel))
    with open(os.path.join(out, 'SHA256SUMS.txt'), 'w', encoding='utf-8', newline='\n') as f:
        f.write('\n'.join(sorted(rows, key=lambda x: x.split('*', 1)[1])) + '\n')


def hero_package(text, out, map_name='zm_sat_mantis', tag=None, folder=None, shown=None, mods=None, tester=None, log=print):
    """one hero -> <out>: zone/<folder> (+ linker log), the probe GSC (+ base copies + diff), the tester script, README, SUMS.
    Needs the character made (character.json). Never installs."""
    import difflib
    h = pick(text)
    info = made(h)
    if not info:
        raise Missing('%s is not made yet (no %s): convert it first.' % (h['name'], os.path.join(home(h), 'character.json')))
    tag = str(tag or h['idx'])
    folder = folder or 'bw_hero_%s_%s' % (h['slug'][:24].strip('_'), tag)
    zone_name = 'kmod_' + folder
    if os.path.exists(out) and os.listdir(out):
        raise C.BadInput('the output folder is not empty: ' + out)
    zones = os.path.join(out, 'zone')
    os.makedirs(zones)
    mod = zone(folder, [info], maps=[map_name], shown=shown or 'HERO PROBE %s %s (OWNER ONLY)' % (tag, info['name']), log=log, zones=zones)
    mark_owner_only(mod, h, info, tag, zone_name, map_name)
    mods = mods or bw_paths.kronos_mods()
    src = os.path.join(mods, PROBE_MOD, 'scripts')
    base = os.path.join(out, 'base')
    os.makedirs(base)
    for a, b in ((os.path.join(src, PROBE_GSC), PROBE_GSC), (os.path.join(src, 'compiled', PROBE_GSC + 'c'), PROBE_GSC + 'c'),
                 (os.path.join(mods, PROBE_MOD, 'mod.json'), 'mod.json')):
        shutil.copyfile(a, os.path.join(base, b))
    with open(os.path.join(base, PROBE_GSC), encoding='utf-8', newline='') as f:
        old = f.read()
    new = hero_probe_gsc(old, h, tag, zone_name, info['model'])
    with open(os.path.join(out, PROBE_GSC), 'w', encoding='utf-8', newline='') as f:
        f.write(new)
    with open(os.path.join(out, 'probe.diff'), 'w', encoding='utf-8', newline='') as f:
        f.writelines(difflib.unified_diff(old.splitlines(True), new.splitlines(True), 'base/' + PROBE_GSC, PROBE_GSC))
    tester = tester or os.path.join(os.path.dirname(HERE), 'data', 'autotest', TESTER)
    with open(tester, encoding='utf-8') as f:
        t = json.load(f)
    tp = None
    if t.get('vars', {}).get('map') == map_name:
        tp = os.path.join(out, 'hybrid_hero_probe_%s.json' % tag)
        with open(tester, encoding='utf-8') as f:
            d = hero_tester(f.read(), tag, zone_name, info['model'])
        with open(tp, 'w', encoding='utf-8', newline='\r\n') as f:
            json.dump(d, f, indent=1)
    else:
        log('no tester script: the anim-probe tester starts %s, not %s (write that one by hand)' % (t.get('vars', {}).get('map'), map_name))
    summary = {'format': 'blackwing_hero_package/1', 'idx': h['idx'], 'name': info['name'], 'model': info['model'], 'zone': zone_name,
               'map': map_name, 'tag': tag, 'owner_only': True, 'probe_compile_name': PROBE_NAME, 'live_tested': False,
               'tester': os.path.basename(tp) if tp else None}
    with open(os.path.join(out, 'hero_package.json'), 'w', encoding='utf-8') as f:
        json.dump(summary, f, indent=1)
    with open(os.path.join(out, 'README.md'), 'w', encoding='utf-8', newline='\n') as f:
        f.write('# OWNER ONLY - hero test package %s: %s (made by own_character.py hero)\n\n'
                'Never put this folder or its zone into a friends\' zip, the PLAYTEST folder, GitHub or the Workshop.\n\n'
                '- zone: `zone/%s/` (`%s`, model `%s`), loads only on %s.\n'
                '- probe: `%s` = the installed %s + the hero block (compile name `%s`); `base/` = the installed files; `probe.diff`.\n'
                '- tester: %s\n'
                '- Not compiled unless `c/` exists (`own_character.py hero ... --compile`, under bw_acts_lock).\n'
                '- Hybrid/SMZ only: native stays RED. Install and live run: owner GO only (see HERO-MODELS-403 README for the steps).\n'
                % (tag, info['name'], folder, zone_name, info['model'], map_name, PROBE_GSC, PROBE_MOD, PROBE_NAME,
                   '`%s`' % os.path.basename(tp) if tp else 'none for this map'))
    _sums(out)
    return summary


def compile_probe(out):
    """acts gscc (+ gscd GetZero check) of <out>/base and <out>/<probe>; run ONLY under tools/bw_acts_lock.py with BO7 closed"""
    import hashlib, subprocess
    nowin = getattr(subprocess, 'CREATE_NO_WINDOW', 0)
    if 'cod25-cod.exe' in subprocess.run(['tasklist', '/NH'], capture_output=True, text=True, creationflags=nowin).stdout.lower():
        raise C.BadInput('refused: BO7 is running')
    acts = bw_paths.acts()

    def run(args):
        r = subprocess.run([acts, '-t'] + args, cwd=os.path.dirname(acts), capture_output=True, text=True, timeout=900, creationflags=nowin)
        return r.returncode, (r.stdout + r.stderr)[-600:]

    def sha(p):
        with open(p, 'rb') as f:
            return hashlib.sha256(f.read()).hexdigest()
    res, ok = {}, True
    for tag, src in (('base', os.path.join(out, 'base', PROBE_GSC)), ('new', os.path.join(out, PROBE_GSC))):
        b = os.path.join(out, 'c', tag, PROBE_GSC[:-4])
        os.makedirs(os.path.dirname(b), exist_ok=True)
        rc, tail = run(['gscc', '-g', 'bo7', '-p', 'bo7', '--name', PROBE_NAME, '-o', b, src])
        r = {'src_sha256': sha(src), 'gscc_rc': rc, 'gscc_tail': tail}
        g = b + '.gscc'
        if os.path.isfile(g):
            r['gscc_sha256'], r['gscc_bytes'] = sha(g), os.path.getsize(g)
            rc2, _t = run(['gscd', '-a', '-o', b + '_asm', g])
            n = z = 0
            for dp, _d, fs in os.walk(b + '_asm'):
                for fn in fs:
                    n += 1
                    with open(os.path.join(dp, fn), 'rb') as f:
                        z += len(re.findall(rb'\bGetZero\b', f.read()))
            r.update(gscd_rc=rc2, asm_files=n, getzero=z)
        res[tag] = r
        ok = ok and rc == 0 and r.get('getzero') == 0 and 'gscc_sha256' in r
    res['installed_gscc_sha256'] = sha(os.path.join(out, 'base', PROBE_GSC + 'c'))
    res['base_reproduces_installed'] = res['base'].get('gscc_sha256') == res['installed_gscc_sha256']
    res['ok'] = ok and res['base_reproduces_installed']
    with open(os.path.join(out, 'compile.json'), 'w', encoding='utf-8') as f:
        json.dump(res, f, indent=1)
    _sums(out)
    return res


# ------------------------------------------------------------------------------------------------ commands (restored 12-12)
# These were promised by the header from 12-04 and the code behind them had been dropped from this file. They are written
# again on the functions that never left: heroes/pick/convert_many/made/groups/zone/sheets/make_gsc. Nothing here installs
# into the game, starts BO7 or writes into cod25: `make` and `pack` build mod folders under ZONES, the install stays a
# separate, owner-gated step.
COV_JSON = os.path.join(DATA, 'one_button_coverage.json')
COV_MD = os.path.join(DATA, 'one_button_coverage.md')


def coverage(book=None, log=print):
    """where every character's ORIGINAL model is, and whether it can be made -> data\\characters\\one_button_coverage.json + .md"""
    book = book or Book()
    rows, tally, made_n = [], collections.Counter(), 0
    for h in heroes():
        s = source(h, book)
        j = made(h)
        pic = picture_path(h)
        made_n += 1 if j else 0
        tally[s['kind']] += 1
        rows.append({'idx': h['idx'], 'name': h['name'], 'slug': h['slug'], 'era': h['era'], 'bo3_id': h['bo3_id'],
                     'star_wars': is_star_wars(h), 'source_kind': s['kind'],
                     'source': ' + '.join(os.path.basename(x) for x in s['names']),
                     'parts': [os.path.basename(x) for x in s['parts']], 'why': s['why'],
                     'made': bool(j), 'model': (j or {}).get('model'), 'verts': (j or {}).get('verts'),
                     'pixels': (j or {}).get('pixels'), 'height_inches': (j or {}).get('height_inches'),
                     'stretch_rest': (j or {}).get('stretch_rest'), 'stretch_pose': (j or {}).get('stretch_pose'),
                     'picture': os.path.basename(pic) if os.path.isfile(pic) else None})
    os.makedirs(DATA, exist_ok=True)
    with open(COV_JSON, 'w', encoding='utf-8') as f:
        json.dump({'format': 'blackwing_one_button_coverage/1', 'made': made_n, 'characters': rows}, f, indent=1)
    sw = [r for r in rows if r['star_wars']]
    L = ['# One button coverage: where every character\'s original model is', '',
         '%d characters, **%d made**, %d Star Wars.' % (len(rows), made_n, len(sw)), '',
         'Source kinds: ' + ', '.join('%s %d' % (k, v) for k, v in sorted(tally.items())) + '.', '',
         '| idx | name | source | model found | made | model | verts |', '|---|---|---|---|---|---|---|']
    for r in rows:
        L.append('| %d | %s | %s | %s | %s | %s | %s |' % (
            r['idx'], r['name'], r['source_kind'], r['source'] or '-', 'yes' if r['made'] else 'no',
            r['model'] or '-', r['verts'] or '-'))
    with open(COV_MD, 'w', encoding='utf-8') as f:
        f.write('\n'.join(L) + '\n')
    log('%d characters: %d made, %d Star Wars | sources: %s' % (
        len(rows), made_n, len(sw), ', '.join('%s %d' % (k, v) for k, v in sorted(tally.items()))))
    log('wrote %s and %s' % (COV_JSON, COV_MD))
    return rows


def cmd_list(era=None, log=print):
    """idx, name, source, made or not, its zone"""
    zones = {}
    for dp, _dn, fn in os.walk(ZONES):
        if 'characters.json' in fn and os.path.basename(dp) != '_characters':
            try:
                with open(os.path.join(dp, 'characters.json'), encoding='utf-8') as f:
                    for c in json.load(f).get('characters', []):
                        zones[c['idx']] = os.path.basename(dp)
            except (OSError, ValueError):
                continue
    rows = [h for h in heroes() if not era or era.upper() in h['era'].upper()]
    n = 0
    for h in rows:
        j = made(h)
        n += 1 if j else 0
        log('%-4d %-38s %-24s %-7s %s' % (h['idx'], h['name'], h['era'], 'made' if j else '-',
                                          zones.get(h['idx'], (j or {}).get('model') or '')))
    log('%d characters, %d made, %d in a built zone' % (len(rows), n, len(zones)))
    return rows


def cmd_make(what, workers=3, again=False, build_zone=True, log=print):
    """convert + picture one character, or all Star Wars / all characters, then (unless --no-zone) pack them"""
    if what in ('all', 'all-star-wars'):
        rows = [h for h in heroes() if what == 'all' or is_star_wars(h)]
    else:
        rows = [pick(what)]
    log('%d character(s) to make (workers %d)%s' % (len(rows), workers, ', again' if again else ''))
    got, bad = convert_many(rows, again=again, workers=workers, log=log)
    log('made %d of %d' % (len(got), len(rows)))
    for idx, why in sorted(bad.items()):
        log('  not made %d: %s' % (idx, why))
    if build_zone and got:
        if len(got) == 1:
            j = made(got[0])
            mod = zone(MY, [j], maps=MAPS, shown='MY CHARACTERS', log=log)
            log('zone: %s' % mod)
        else:
            cmd_pack(who=[h['idx'] for h in got], log=log)
    return got, bad


def cmd_pack(era=None, who=None, maps=None, most=MAX_IN_ZONE, pixels=PIXELS, dry=False, log=print, tag=None):
    """only the zones (bw_own_chars_01 ...) out of everything that is made"""
    infos = []
    for h in heroes():
        if era and era.upper() not in h['era'].upper():
            continue
        if who and h['idx'] not in who:
            continue
        j = made(h)
        if j:
            infos.append(j)
    infos.sort(key=lambda i: i['idx'])
    if not infos:
        raise Missing('nothing is made yet: run `make all-star-wars` first.')
    gs = groups(infos, pixels=pixels, most=most)
    total = sum(i['pixels'] for i in infos)
    log('%d made characters, %d pixels, %d zone(s) of at most %d models / %.0fM pixels'
        % (len(infos), total, len(gs), most, pixels / 1e6))
    if dry:
        for k, g in enumerate(gs, 1):
            log('  %s%02d: %d models, %.1fM pixels, %d verts' % (
                PACK, k, len(g), sum(i['pixels'] for i in g) / 1e6, sum(i['verts'] for i in g)))
        return []
    out = []
    family = ('%s_%s' % (PACK.rstrip('_'), tag)) if tag else PACK      # bw_own_chars_loose_01 ... for a tagged run
    for k, g in enumerate(gs, 1):
        folder = '%s%02d' % (family, k)
        log('== %s: %d model(s), %.1fM pixels' % (folder, len(g), sum(i['pixels'] for i in g) / 1e6))
        out.append(zone(folder, g, maps=maps or MAPS,
                        shown='BLACKWING %sCHARACTERS %02d (%d-%d)' % (
                            (tag.upper() + ' ') if tag else '', k, g[0]['idx'], g[-1]['idx']), log=log))
    return out


def cmd_sheet(log=print):
    out = sheets()
    log('%d contact sheet(s) in %s' % (len(out), OUT))
    return out


def cmd_script(who, mode='preview', out=None, map_name=None, compile_it=False, log=print):
    """the GSC that puts a character on the player / shows them in a row: built from the zone's own bw_models.json

    --compile matters: Kronos loads scripts\\compiled\\<name>.gscc and ignores a .gsc that has no .gscc beside it, so a
    script written but not compiled is inert in game (that trap has already cost this project one false conclusion)."""
    model = 'bw_ch_' + pick(who)['slug']
    for dp, _dn, fn in os.walk(ZONES):
        if 'bw_models.json' not in fn:
            continue
        with open(os.path.join(dp, 'bw_models.json'), encoding='utf-8') as f:
            bm = json.load(f)
        if any(m['name'] == model for m in bm.get('models', [])):
            folder = os.path.basename(dp)
            text = C.make_gsc(folder, bm['zone'], bm['models'], mode, map_name)
            dst = out or os.path.join(dp, 'scripts', 'zm_bwff_%s_%s.gsc' % (C._gsc_id(folder), mode))
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            with open(dst, 'w', encoding='utf-8', newline='\n') as f:
                f.write(text)
            log('%s is in the zone %s (%s): wrote %s' % (model, bm['zone'], folder, dst))
            if compile_it:
                cc = compile_mod_script(dst, log=log)
                log('compiled  : %s (%d bytes)' % (cc, os.path.getsize(cc)))
            return dst
    raise Missing('%s is not in any built zone yet: run `make` or `pack` first.' % model)


def compile_mod_script(gsc, acts=None, log=print):
    """compile one mod script to scripts\\compiled\\<name>.gscc with the exact line Kronos runs. BO7 must be CLOSED.

    Kronos only takes a *.gscc, or a *.gsc with no same-name .gscc. Compiling is therefore not optional for a script
    that has to be in effect.
    """
    acts = acts or os.path.join(bw_paths.kronos(), 'tools', 'acts.exe')
    if not os.path.isfile(acts):
        raise Missing('acts.exe was not found at %s, so the script cannot be compiled' % acts)
    script_dir = os.path.dirname(os.path.abspath(gsc))
    stem = os.path.splitext(os.path.basename(gsc))[0]
    compiled = os.path.join(script_dir, 'compiled')
    os.makedirs(compiled, exist_ok=True)
    base = os.path.join(compiled, stem)
    r = C._run_locked([acts, 'gscc', gsc, '-o', base, '-g', 'bo7', '-p', 'bo7', '--name',
                        'custom_scripts/%s.gsc' % stem], capture_output=True, text=True, errors='replace')
    out = ((r.stdout or '') + (r.stderr or '')).strip()
    if r.returncode != 0 or not os.path.isfile(base + '.gscc'):
        raise Missing('acts could not compile %s (exit %d): %s' % (os.path.basename(gsc), r.returncode, out[-600:]))
    return base + '.gscc'


def main(argv=None):
    ap = argparse.ArgumentParser(description='own_character.py: the owner\'s own characters -> BO7 zones (never installs, never starts the game)')
    sp = ap.add_subparsers(dest='cmd', required=True)
    a = sp.add_parser('hero', help='one hero -> a review folder (zone, OWNER ONLY marks, probe GSC, tester, README, SUMS)')
    a.add_argument('who')
    a.add_argument('--out', required=True)
    a.add_argument('--map', default='zm_sat_mantis')
    a.add_argument('--tag')
    a.add_argument('--folder')
    a.add_argument('--shown')
    a.add_argument('--mods', help='the Kronos mods folder to read the installed anim probe from (default: bw_paths)')
    a.add_argument('--compile', action='store_true', help='then compile the probe under tools/bw_acts_lock.py (BO7 must be closed)')
    c = sp.add_parser('compile-probe', help='(used by hero --compile, inside the acts lock)')
    c.add_argument('out')
    v = sp.add_parser('coverage', help="where every character's model is (data\\characters\\one_button_coverage.json + .md)")
    v.set_defaults(func=lambda _x: cmd_coverage_quiet())
    li = sp.add_parser('list', help='idx, name, source, made or not, its zone')
    li.add_argument('--era', help='only one era, e.g. "CLONE WARS"')
    mk = sp.add_parser('make', help='convert + picture a character, or all Star Wars / all, then pack them')
    mk.add_argument('who', nargs='?', default='all-star-wars', help='an idx, a name, all-star-wars or all (default all-star-wars)')
    mk.add_argument('--workers', type=int, default=3)
    mk.add_argument('--again', action='store_true', help='rebuild characters that are already made')
    mk.add_argument('--no-zone', action='store_true', help='only convert and draw pictures; build no zone')
    pk = sp.add_parser('pack', help='only the zones (bw_own_chars_01 ...) out of everything that is made')
    pk.add_argument('--era')
    pk.add_argument('--most', type=int, default=MAX_IN_ZONE, help='most models in one zone (default %d)' % MAX_IN_ZONE)
    pk.add_argument('--pixels', type=float, default=PIXELS, help='pixel budget of one zone (default %.0fM)' % (PIXELS / 1e6))
    pk.add_argument('--dry', action='store_true', help='say how it would split, build nothing')
    sh = sp.add_parser('sheet', help='the contact sheets')
    sh.set_defaults(func=lambda _x: cmd_sheet())
    sc = sp.add_parser('script', help='the GSC that shows a character (preview row) or places them (placement)')
    sc.add_argument('who')
    sc.add_argument('--mode', default='preview', choices=('preview', 'placement'))
    sc.add_argument('--out')
    sc.add_argument('--map', dest='map_name')
    sc.add_argument('--compile', action='store_true', help='then compile it to scripts\\compiled\\<name>.gscc (BO7 closed)')
    x = ap.parse_args(argv)
    try:
        if x.cmd == 'hero':
            print(json.dumps(hero_package(x.who, x.out, x.map, x.tag, x.folder, x.shown, x.mods), indent=1))
            if x.compile:
                import subprocess
                r = subprocess.run([sys.executable, os.path.join(HERE, 'bw_acts_lock.py'), 'run', '--task', 'own_character hero compile ' + x.out,
                                    '--', sys.executable, os.path.abspath(__file__), 'compile-probe', x.out])
                return r.returncode
            return 0
        if x.cmd == 'compile-probe':
            r = compile_probe(x.out)
            print(json.dumps({k: ({q: v.get(q) for q in ('gscc_rc', 'gscc_sha256', 'gscc_bytes', 'getzero')} if isinstance(v, dict) else v)
                              for k, v in r.items()}))
            return 0 if r['ok'] else 1
        if x.cmd == 'list':
            cmd_list(x.era)
        elif x.cmd == 'make':
            cmd_make(x.who, workers=x.workers, again=x.again, build_zone=not x.no_zone)
        elif x.cmd == 'pack':
            cmd_pack(era=x.era, most=x.most, pixels=x.pixels, dry=x.dry)
        elif x.cmd == 'script':
            cmd_script(x.who, mode=x.mode, out=x.out, map_name=x.map_name, compile_it=x.compile)
        else:
            getattr(x, 'func', lambda _x: 1)(x)
        return 0
    except (Missing, C.BadInput) as e:
        print('refused: %s' % e)
        return 2


def cmd_coverage_quiet():
    try:
        coverage()
    except Missing as e:
        print('refused: %s' % e)
        return 2
    return 0


if __name__ == '__main__':
    sys.exit(main())
