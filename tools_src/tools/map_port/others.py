"""Maps of other games: from the launcher's converter into this build (12-26).

Take Everything, Take Whole Map and the any-game converter (tools/bw_port) leave a finished map: geometry/scene.glb with its material list and its
entity list, the pictures, the sky, the walk net. That is what the BO3 exporter leaves too, only in another place. bring() copies such a map to
<exports>/bo3_map_<zm>/bo3 with a mark (from_other_game.json); from there on it is a map like any other. Proved by hand with the castle maps (12-24).

What a BO3 map brings along and these often do not, is added here, and the mark says so: a sun, lamps in rooms that would be black, a sky.
Files only. The converted map itself is only read."""
import glob
import hashlib
import json
import math
import os
import re
import shutil
import struct
import sys
import unicodedata

from . import env as V
from .env import Stop

MARK = 'from_other_game.json'
RULES = 6                                     # goes up when the same map would come over in a better way: it is then brought over again
GROUP = {'waw': 'WaW', 'bo1': 'BO1', 'bo2': 'BO2', 'bo3': 'BO3', 'bo4': 'BO4', 'cw': 'CW', 'bo6': 'BO6', 'ghosts': 'Ghosts', 'iw6': 'Ghosts'}      # its place in BO7's menu; every other game stands under Blackwing Maps
NAMES = {'waw': 'World at War', 'bo1': 'Black Ops 1', 'bo2': 'Black Ops 2', 'bo3': 'Black Ops 3', 'bo4': 'Black Ops 4', 'ghosts': 'Ghosts', 'iw6': 'Ghosts', 'dark_forces': 'Dark Forces',
         'jedi_knight_jedi_academy': 'Jedi Academy', 'halo_the_master_chief_collection': 'Halo'}
SKY = 12.0                                    # how strong bo3_own_map.py takes the sky picture (its --sky)
SHADE = .3                                    # light of the sky on open ground against the sun
FILL = 600                                    # most lamps that are put into dark rooms


# ---- what is there ---------------------------------------------------------------------------------------------------
def roots(E):
    """the folders the launcher writes converted maps to"""
    p = os.path.join(E.project, 'exports')
    out = [os.path.join(p, 'full_maps', '*', 'playable', '*'), os.path.join(p, 'maps', '*'), os.path.join(p, 'asset_bundles', '*', '_converted', '*')]
    every = [os.path.join(p, 'everything')] + ([r'I:\Blackwing_Exports\everything'] if E._busy is None else [])      # tests give their own folders only
    more = os.environ.get('BW_CONVERTED')     # further folders with one map in each folder below
    return out + [os.path.join(q, '*', '_converted', '*', 'run_*', '*') for q in every] + [os.path.join(q, '*') for q in (more or '').split(os.pathsep) if q]


def _title(name):
    s = re.sub(r'^(zm|mp|bw|nazi_zombie|zombie|mp_alien)_', '', re.sub(r'^zm_bw_', '', name))
    return re.sub(r'(?<=[a-z])(?=\d+$)', ' ', s.replace('_', ' ')).strip().title() or name


def about(folder, man):
    """{game, game_name, title} of a finished map: its own light list says the game, the export around it more"""
    light = V.jread(os.path.join(folder, 'lighting.json'), {}) or {}
    up = os.path.dirname(folder)
    rep = V.jread(os.path.join(os.path.dirname(up), 'export_report.json'), {}) or {} if os.path.basename(up).startswith('playable') else {}
    game = str(rep.get('game') or light.get('game') or (man.get('source') or {}).get('game') or 'other').lower()
    first = str(rep.get('map') or light.get('map') or man.get('display') or man.get('name'))
    said = str(rep.get('title') or '')
    title = said if said and said != first else _title(first)
    return {'game': game, 'game_name': NAMES.get(game) or str(rep.get('game_name') or '') or game.replace('_', ' ').title(), 'title': re.sub(r'[^A-Za-z0-9 .\'&:!-]', '', unicodedata.normalize('NFKD', title)).strip()[:40] or first, 'first_name': first}


def _taken(E):
    """names that belong to a map that did not come over this way: {zm_x}"""
    from . import convert as C, gsc
    out = {n for n, g in C.exports(E).items() if not os.path.isfile(os.path.join(home(E, n), MARK))} | set(C.TITLES) - set(marks(E))
    if os.path.isfile(E.script):
        t = V.read(E.script)
        out |= set(gsc.maps_in(t)) - set(gsc.placed_by_us(t))
    return out


def found(E):
    """{zm_name: {folder, own, title, game, game_name, made, ok, why}}: the newest good copy of every converted map"""
    rows = {}
    for pat in roots(E):
        for f in glob.glob(os.path.join(pat, 'map_manifest.json')):
            d = os.path.dirname(f)
            if '_work' in d.split(os.sep) or not all(os.path.isfile(os.path.join(d, 'geometry', q)) for q in ('scene.glb', 'scene.materials.json', 'scene.map_ents')):
                continue
            man, val = V.jread(f, {}) or {}, V.jread(os.path.join(d, 'validation.json'), {}) or {}
            own = str(man.get('name') or os.path.basename(d))
            if not re.match(r'^zm_bw_[a-z0-9_]{1,30}$', own):
                continue
            tour = (man.get('tour') or {}).get('result')
            why = ('its files are not complete: %s' % '; '.join(map(str, val.get('errors')[:2]))) if val.get('errors') else 'its test walk failed' if tour == 'FAIL' else ''
            q = dict(folder=d, own=own, made=str(val.get('made') or ''), ok=not why, why=why, **about(d, man))
            k = (q['game'], own)
            if k not in rows or (q['ok'], q['made']) > (rows[k]['ok'], rows[k]['made']):
                rows[k] = q
    out, mine = {}, marks(E)
    taken = _taken(E) if rows else set()
    for (game, own), q in sorted(rows.items()):
        if game == 'bo3' and q['first_name'] in taken:
            continue                          # that map is here in the straight way, out of BO3 itself
        was = next((n for n, m in mine.items() if m.get('own') == own and m.get('game') == game), None)
        n = was or 'zm_' + own[6:]
        if not was and (n in taken or n in out or n in mine):
            n = next(c for c in (own, *('%s_%d' % (own, i) for i in range(2, 99))) if c not in taken and c not in out and c not in mine)
        out[n] = q
    return out


def home(E, name):
    return os.path.join(E.exports, 'bo3_map_' + name)


def marks(E):
    """{zm_name: its mark} of the maps that came over already"""
    out = {}
    for p in glob.glob(os.path.join(E.exports, 'bo3_map_zm_*', MARK)):
        q = V.jread(p)
        if isinstance(q, dict) and q.get('map_to'):
            out[q['map_to']] = q
    return out


def is_one(E, name):
    """does this map come from the launcher's converter?"""
    return name in marks(E) or name in found(E)


def name_of(E, folder):
    """the name a converted map (its folder, or a file in it) has in this build; None = it is no converted map"""
    p = os.path.normcase(os.path.realpath(folder))
    for n, q in found(E).items():
        d = os.path.normcase(os.path.realpath(q['folder']))
        if p == d or p.startswith(d + os.sep):
            return n
    return None


def title(E, name):
    """its title, also before it came over for the first time"""
    return (marks(E).get(name) or found(E).get(name) or {}).get('title')


def names(E):
    """the titles of these maps go where every later step looks for a title. Only of those that came over: found() takes every other name in that list for taken"""
    from . import convert as C
    for n, q in marks(E).items():
        C.TITLES[n] = q.get('title') or n


# ---- light -----------------------------------------------------------------------------------------------------------
def _glb(path):
    with open(path, 'rb') as f:
        b = f.read()
    n = struct.unpack_from('<I', b, 12)[0]
    return json.loads(b[20:20 + n]), b[20 + n:]


def _save(path, doc, rest):
    t = json.dumps(doc, separators=(',', ':')).encode()
    t += b' ' * (-len(t) % 4)
    with open(path, 'wb') as f:
        f.write(struct.pack('<4sII', b'glTF', 2, 20 + len(t) + len(rest)) + struct.pack('<I4s', len(t), b'JSON') + t + rest)


# ---- shapes ----------------------------------------------------------------------------------------------------------
KEEP = ('POSITION', 'NORMAL', 'TEXCOORD_0', 'COLOR_0')           # what the maps of BO3 bring, and all the room builder takes
SKY_TECH = re.compile(r'(^|[^a-z])sky(?!light|line)')            # the techset of a sky surface: wc_sky, mc_sky_cubemap_hdr


def is_sky(name, mat, cod):
    """a surface that only shows the sky: built like the rest it would stand there as a wall"""
    n, t = name.lower(), str((mat or {}).get('techset') or '').lower()
    if 'skybox' in n or SKY_TECH.search(t.replace('_', ' ').replace('/', ' ')):
        return True
    return bool(re.match(r'sky(_|$)' if cod and not t else r'sky[0-9_]*$', n))


def shapes(doc, rest, mats, cod, ents=()):
    """The shapes as the room builder wants them, in the copy only -> (rest, what was done).
    It takes four lists for each corner and stops at any other: the lists for ground painted in several layers (WaW, BO1, BO2, Ghosts) go, so such ground shows
    its lowest layer. A piece without corner colours gets white ones when others have some (white = none). Sky surfaces get the name the builder leaves out.
    The form of a Call of Duty export (doors, plants, water, names) is put right too, in maps that were converted before the converter did it itself; mats is changed."""
    from bw_port import cod_form
    did, size = {'layer_lists_left_out': 0, 'pieces_made_white': 0, 'sky_surfaces_left_out': 0}, 0
    if cod:
        rows = {m['name']: m for m in mats}
        did.update(cod_form.tidy(doc, rows, ents))
        mats[:] = rows.values()
    prims = [q for m in doc['meshes'] for q in m['primitives']]
    colour = any('COLOR_0' in q['attributes'] for q in prims)
    white = {}
    for q in prims:
        a = q['attributes']
        if set(a) - set(KEEP):
            q['attributes'] = a = {k: v for k, v in a.items() if k in KEEP}
            did['layer_lists_left_out'] += 1
        if colour and 'COLOR_0' not in a:
            n = doc['accessors'][a['POSITION']]['count']
            size = max(size, n)
            if n not in white:
                white[n] = len(doc['accessors'])
                doc['accessors'].append({'bufferView': len(doc['bufferViews']), 'componentType': 5121, 'normalized': True, 'count': n, 'type': 'VEC4'})
            a['COLOR_0'] = white[n]
            did['pieces_made_white'] += 1
    if white:                                 # one list of ones, as long as the longest piece needs it, at the end of the file
        n = struct.unpack_from('<I', rest, 0)[0]
        doc['bufferViews'].append({'buffer': 0, 'byteOffset': n, 'byteLength': 4 * size})
        doc['buffers'][0]['byteLength'] = n + 4 * size
        rest = struct.pack('<I', n + 4 * size) + rest[4:8 + n] + b'\xff' * (4 * size) + rest[8 + n:]
    name = [str(m.get('name') or '') for m in doc.get('materials', [])]
    by = {m.get('name'): m for m in mats}
    for nd in doc['nodes']:
        if 'mesh' not in nd or nd.get('name', '').startswith('sky_'):
            continue
        used = [name[q['material']] for q in doc['meshes'][nd['mesh']]['primitives'] if 'material' in q]
        if used and all(is_sky(n, by.get(n), cod) for n in used):
            nd['name'] = 'sky_' + nd.get('name', '')
            did['sky_surfaces_left_out'] += 1
    return rest, did


def _tools(E):
    if E.tools not in sys.path:
        sys.path.insert(0, E.tools)
    from bw_port import air
    return air


def sky_light(picture):
    """how much light of a round-the-world picture falls on open ground, 0..1"""
    import numpy as np
    from PIL import Image
    with Image.open(picture) as im:
        w, h = im.size
        a = (np.asarray(im.convert('RGB').crop((0, 0, w, h // 2)).resize((128, 32), Image.BOX), np.float32) / 255) ** 2.2
    e = np.pi / 2 - (np.arange(32) + .5) / 32 * np.pi / 2
    k = np.sin(e) * np.cos(e)                 # straight up counts most, and the rows near the top are small
    return float((a.max(2).mean(1) * k).sum() / k.sum())


def rays(glb):
    """the shapes that stop light, for asking what stands between two places; None without the ray library (the light step of the build needs it too)"""
    try:
        import numpy as np
        import bo3_map_light as L
        import bo3_map_room_to_ff as R
        P, _c = L.triangles(R.Map(glb), np.full(3, -1e9), np.full(3, 1e9), 0, lambda *a: None)
        return L.Scene(P)
    except (ImportError, SystemExit, ValueError):
        return None


def dark_rooms(sc, points, rooms=(), most=FILL, reach=460.0):
    """Lamps for the places neither sky nor lamp reaches, for a level whose game keeps no lamps: every walk point sees one. They hang under the ceiling, in the
    middle of the room first. rooms = [[x, y, z, 0..1]]: how bright the game itself has each room (Dark Forces).
    -> ([{at, height, share}], how much of the ground is under open sky)"""
    import numpy as np
    P = np.array(points, float).reshape(-1, 3)
    if not len(P):
        return [], 0.0
    up = lambda o, d: np.where(np.isfinite(t := sc.hit(o, d)[1]), t, 1e9)
    eye = P + (0, 0, 40)
    ways = np.array([(0, 0, 1), *((math.cos(a) * .6, math.sin(a) * .6, .8) for a in np.arange(8) * math.pi / 4)])
    H = np.stack([up(eye, np.repeat(w[None], len(P), 0)) for w in ways], 1)
    open_ = (H > 3000).mean(1)                # how much of the sky it sees
    inside = np.flatnonzero(open_ < .2)
    under = float((H[:, 0] > 3000).mean())
    if not len(inside):
        return [], under
    # a sloping or missing ceiling: under 14 below what is over it, never higher than 230 over the floor
    h = np.clip(H[:, 0] + 40 - 14, 56, 230)
    lamp = P + np.stack([np.zeros(len(P)), np.zeros(len(P)), h], 1)
    side = np.array([(math.cos(a), math.sin(a), 0) for a in np.arange(8) * math.pi / 4])
    room = np.stack([np.minimum(up(lamp, np.repeat(w[None], len(P), 0)), 600) for w in side], 1)
    mid = np.minimum(room[:, :4], room[:, 4:]).sum(1)      # wide on both sides = the middle of the room
    order = inside[np.argsort(-mid[inside], kind='stable')]
    while True:
        out, need = [], np.zeros(len(P), bool)
        need[inside] = True
        for i in order:
            if not need[i]:
                continue
            out.append(i)
            j = np.flatnonzero(need)
            d = eye[j] - lamp[i]
            r = np.linalg.norm(d, axis=1)
            near = r < reach
            j, d, r = j[near], d[near], np.maximum(r[near], 1e-3)
            if len(j):
                need[j[sc.free(np.repeat(lamp[i][None], len(j), 0), d / r[:, None], r - 2)]] = False
            need[i] = False
        if len(out) <= most:
            break
        reach *= 1.3
    R = np.array(rooms, float).reshape(-1, 4)
    rows = []
    for i in out:
        share = 1.0
        if len(R):                            # the nearest room on this floor
            q = np.hypot(R[:, 0] - P[i, 0], R[:, 1] - P[i, 1]) + 3 * np.abs(R[:, 2] - P[i, 2])
            share = float(max(.1, R[q.argmin(), 3]))
        rows.append({'at': [round(float(v), 1) for v in lamp[i]], 'height': float(h[i]), 'share': share})
    return rows, under


def light(E, glb, folder, picture, log=print):
    """The lamps of the map as the light step of the build wants them -> what was done, for the mark.
    A sun becomes one lamp far away; all lamps get the strength that fits the sky (the build takes the sky picture 12 times as strong as it is); a level without lamps
    gets some in its dark rooms, one with open sky and no sun gets a sun."""
    air = _tools(E)
    import numpy as np
    doc, rest = _glb(glb)
    nav = (V.jread(os.path.join(folder, 'nav.json'), {}) or {}).get('points') or []
    src = V.jread(os.path.join(folder, 'lighting.json'), {}) or {}
    rows = air.lights_of(doc)
    suns = [(n, q) for n, q in rows if q.get('type') == 'directional']
    lamps = [(n, q) for n, q in rows if q.get('type') != 'directional']
    did = {'lamps_of_the_map': len(lamps), 'suns_of_the_map': len(suns), 'lamps_added': 0, 'sun_added': False}
    lo, hi = _box(doc, nav)
    mid, size = (lo + hi) / 2, float(np.linalg.norm(hi - lo))
    glow = SKY * sky_light(picture)           # what the sky gives open ground in the build
    way = lambda n: np.array(n.get('matrix', [0] * 10 + [-1])[8:11], float)
    want = float(np.clip(glow / SHADE, 1.0, 60.0))
    sc, dark, under = None, [], None
    if not lamps and nav:
        sc = rays(glb)
        if sc is None:
            log('   no ray library here, so no lamps were put into dark rooms')
        else:
            dark, under = dark_rooms(sc, nav, src.get('rooms') or ())
            did['ground_under_open_sky'] = round(under, 3)
    power = [float(q.get('intensity', 1)) for _n, q in suns]
    if suns and max(power) > 0:
        scale = want / max(power)
    elif lamps:                               # no sun: what a lamp gives a wall in its own room against the sky
        near = [float(q.get('intensity', 1)) / max(60.0, float(q.get('range') or 300) / 4) ** 2 for _n, q in lamps]
        scale = float(np.clip(glow / .6, .7, 12.0)) / max(float(np.median(near)), 1e-6)
    else:
        scale = 1.0
    defs = doc.get('extensions', {}).get(air.EXT, {}).get('lights', [])
    for q in defs:
        if q.get('type') != 'directional':
            q['intensity'] = float(q.get('intensity', 1)) * scale
    far = max(9000.0, 3 * size)
    for n, q in suns:
        d = way(n)
        k = np.linalg.norm(d)
        if k < 1e-6:
            continue
        n['matrix'] = [1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, *(float(v) for v in mid - d / k * far), 1]
        q.update(type='point', intensity=float(q.get('intensity', 1)) * scale * far ** 2, range=4.5 * far)
    if not suns and not lamps and (under is None or under > .02):
        d = np.array((.45, -.55, .85)) / np.linalg.norm((.45, -.55, .85))
        air.put(doc, [{'type': 'point', 'name': 'a plain sun, the level has none', 'colour': [1.0, .95, .85], 'power': want * far ** 2, 'range': 4.5 * far, 'at': [float(v) for v in mid + d * far], 'way': None}])
        did['sun_added'] = True
    if dark:
        inside = max(1.0, want * .35) if under and under > .02 else 1.0       # beside a bright outside a room may be darker, but not black
        air.put(doc, [{'type': 'point', 'name': 'room light', 'colour': [1.0, .95, .87], 'power': inside * q['share'] * q['height'] ** 2, 'range': float(max(520.0, 4.5 * q['height'])), 'at': q['at'], 'way': None} for q in dark])
        did['lamps_added'] = len(dark)
    if defs or doc.get('extensions', {}).get(air.EXT):
        _save(glb, doc, rest)
    else:                                     # the light step reads this list without asking whether it is there
        doc.setdefault('extensions', {})[air.EXT] = {'lights': []}
        _save(glb, doc, rest)
    did['strength'] = round(scale, 4)
    log('   light: %d lamps of the map, %d of ours, %s' % (len(lamps), len(dark), 'its own sun' if suns else 'a plain sun of ours' if did['sun_added'] else 'no sun'))
    return did


def _box(doc, nav):
    """where the map is played: the walk points, else the shapes"""
    import numpy as np
    if len(nav) > 3:
        P = np.array(nav, float)
        return P.min(0) - 400, P.max(0) + 400
    a = [doc['accessors'][q['attributes']['POSITION']] for m in doc['meshes'] for q in m['primitives']]
    return np.array([q['min'] for q in a], float).min(0), np.array([q['max'] for q in a], float).max(0)


# ---- over it comes ---------------------------------------------------------------------------------------------------
def _pictures(folder, mats):
    """[(from, to)] of the picture files the material list names; a name that leads out of the folder stops the map"""
    out = {}
    for m in mats:
        for k in ('albedo', 'normal', 'roughness', 'occlusion', 'emissive'):
            p = (m.get(k) or {}).get('path') if isinstance(m.get(k), dict) else None
            if not p:
                continue
            a = os.path.normpath(os.path.join(folder, 'geometry', p))
            if not V.within(a, folder):
                raise Stop('The converted map names a picture outside its own folder (%s). It is not used.' % p)
            if os.path.isfile(a):
                out[a] = os.path.relpath(a, folder)
    return sorted(out.items())


def _key(folder, src, pics):
    """one word for everything bring() takes of a converted map: the scene, its material list and its entities, the pictures of the
    materials, the sky (its record and its picture) and the light and walk records. If any of them changes, the copy is made again"""
    rows = {'geometry/scene.glb': src, 'geometry/scene.materials.json': src[:-4] + '.materials.json', 'geometry/scene.map_ents': src[:-4] + '.map_ents'}
    rows.update((r.replace(os.sep, '/'), a) for a, r in pics)
    for n in ('environment.json', 'lighting.json', 'nav.json'):
        p = os.path.join(folder, n)
        if os.path.isfile(p):
            rows[n] = p
    sky = (V.jread(os.path.join(folder, 'environment.json'), {}) or {}).get('sky') or {}
    have = os.path.join(folder, *str(sky.get('picture') or '-').split('/'))
    if os.path.isfile(have) and V.within(have, folder):
        rows[os.path.relpath(have, folder).replace(os.sep, '/')] = have
    h = hashlib.sha256()
    for r, p in sorted(rows.items()):
        h.update(r.encode('utf-8', 'surrogateescape') + b'\0' + V.sha(p).encode() + b'\0')
    return h.hexdigest()


def bring(E, name, log=print, rules=RULES):
    """the converted map -> <exports>/bo3_map_<zm>/bo3, once; again when it was converted again, or came over with older rules. -> the .glb"""
    q = found(E).get(name)
    to, old = home(E, name), marks(E).get(name)
    glb = os.path.join(to, 'bo3', 'maps', name + '.glb')
    if q is None:
        if old and os.path.isfile(glb):       # the converted map was deleted later: what came over is still whole
            return glb
        raise Stop('%s is no converted map on this PC.' % name)
    if not q['ok']:
        raise Stop('%s was converted, but %s. Convert it again first.' % (q['title'], q['why']))
    src = os.path.join(q['folder'], 'geometry', 'scene.glb')
    mats = (V.jread(src[:-4] + '.materials.json', {}) or {}).get('materials') or []
    if not mats:
        raise Stop('The material list of %s can not be read.' % q['title'])
    pics = _pictures(q['folder'], mats)
    key = _key(q['folder'], src, pics)
    if old and old.get('inputs') == key and (old.get('rules') or 0) >= rules and os.path.isfile(glb):
        return glb
    if os.path.isdir(to) and not old:
        raise Stop('%s is there already and did not come from another game; it is not replaced.' % to)
    need = (sum(os.path.getsize(a) for a, _b in pics) + os.path.getsize(src)) / V.GB + 1
    if V.free_gb(E.exports) < need:
        raise Stop('Only %.1f GB are free on %s, %.1f are needed for this map.' % (V.free_gb(E.exports), E.exports[:2], need))
    new = os.path.join(E.exports, '_other_games', '%s_%s' % (name, V.stamp()))
    b = os.path.join(new, 'bo3')
    os.makedirs(os.path.join(b, 'maps'))
    try:
        for e in ('.glb', '.materials.json', '.map_ents'):
            shutil.copyfile(src[:-4] + e, os.path.join(b, 'maps', name + e))
        for a, r in pics:
            os.makedirs(os.path.dirname(os.path.join(b, r)), exist_ok=True)
            shutil.copyfile(a, os.path.join(b, r))
        air = _tools(E)                       # also puts the tools folder where Python looks
        pic = os.path.join(b, 'images', 'skybox_%s.png' % name)
        env_ = (V.jread(os.path.join(q['folder'], 'environment.json'), {}) or {}).get('sky') or {}
        have = os.path.join(q['folder'], *str(env_.get('picture') or '-').split('/'))
        if os.path.isfile(have) and V.within(have, q['folder']):
            os.makedirs(os.path.dirname(pic), exist_ok=True)
            shutil.copyfile(have, pic)
            sky, own = env_.get('picture_from'), bool(env_.get('picture_is_the_games_own'))
        else:                                 # converted before 12-26: the sky is made now
            L = air.of_export(src, q['folder'])
            half, sky, own = air.sky(q['folder'], L, L and os.path.join(L['_folder'], 'lighting', 'sky'))
            air.save_sky(pic, half)
        at = os.path.join(b, 'maps', name + '.glb')
        doc, rest = _glb(at)
        import bo3_whole_map_to_ff as W
        rest, form = shapes(doc, rest, mats, q['game'] in GROUP, W.entities(at[:-4] + '.map_ents'))
        _save(at, doc, rest)
        V.write(at[:-4] + '.materials.json', json.dumps(dict(V.jread(src[:-4] + '.materials.json'), materials=mats)))
        if q['game'] in GROUP:                # the names of the doors, and the walls nobody sees at the edge of the map
            from bw_port import cod_form, play_area
            with open(at[:-4] + '.map_ents', encoding='utf-8', errors='surrogateescape', newline='') as f:
                t, form['door_names_put_right'] = cod_form.door_names(f.read())
            with open(at[:-4] + '.map_ents', 'w', encoding='utf-8', errors='surrogateescape', newline='') as f:
                f.write(t)
            form['edge'] = play_area.limit(at, W.entities(at[:-4] + '.map_ents'), log)
        did = light(E, at, q['folder'], pic, log)
        V.jwrite(os.path.join(new, MARK), {'schema': 'blackwing_from_other_game/1', 'map_to': name, 'own': q['own'], 'title': q['title'], 'game': q['game'], 'game_name': q['game_name'],
                                           'menu': GROUP.get(q['game'], 'Blackwing'), 'from': q['folder'], 'converted': q['made'], 'sha256': V.sha(src), 'inputs': key, 'rules': RULES, 'at': V.now(),
                                           'sky': sky, 'sky_is_the_games_own': own, 'light': did, 'shapes': form, 'pictures': len(pics), 'played': 'no: offline files only'})
    except BaseException:
        shutil.rmtree(new, ignore_errors=True)
        raise
    if os.path.isdir(to):
        os.rename(to, os.path.join(E.exports, '_other_games', os.path.basename(to) + '.old_' + V.stamp()))
    os.rename(new, to)
    names(E)
    log('   %s (%s) came over from %s; sky: %s' % (q['title'], q['game_name'], q['folder'], sky))
    return glb


def _hours(work, name):
    """are there zone files of this map already? They take hours and an OK of the owner: better rules alone do not throw them away"""
    from . import convert as C
    return any(os.path.isfile(os.path.join(work, 'out', z, 'mod.ff')) for z in (V.jread(C.own(work, name, 'recipe.json'), {}) or {}).get('zones') or [])


def begin(E, name, work, log=print):
    """before the build: the newest converted copy comes over. What was built from an older copy is set aside, not deleted -> (its .glb, the work folder)"""
    from . import convert as C
    glb = bring(E, name, log, 0 if _hours(work, name) else RULES)
    m, p = V.jread(os.path.join(home(E, name), MARK)), os.path.join(work, MARK)
    was = V.jread(p) or {}
    if os.path.isfile(C.own(work, name, 'recipe.json')) and any(was.get(k) != m.get(k) for k in ('sha256', 'inputs', 'rules')):
        old = work + '.old_' + V.stamp()
        try:
            os.rename(work, old)
        except OSError as e:
            raise Stop('The map was converted again, but its older build (%s) could not be set aside: %s' % (work, e)) from None
        log('   the map was converted again since the last build: that build is kept as %s, a new one begins' % old)
        work = C.work_of(E, name)
        p = os.path.join(work, MARK)
    V.jwrite(p, m)
    return glb, work


def recipe(E, name, work, log=print):
    """bo3_own_map.py knows titles and games of BO3 maps only and writes the file name into the recipe; the script text, the loading picture and the menu take them
    from there, so they are put right between its first step and the next. -> True when something was changed"""
    from . import convert as C
    m = marks(E).get(name)
    p = C.own(work, name, 'recipe.json')
    r = V.jread(p) if m else None
    if not r:
        return False
    want = {'title': m.get('title') or name, 'game': m.get('menu') or 'Blackwing'}
    if all(r.get(k) == v for k, v in want.items()):
        return False
    V.write(p, json.dumps(dict(r, **want), indent=1))
    log('   the recipe says %s, %s' % (want['title'], want['game']))
    return True


def rows(E):
    """what the map list of One-Click shows for the converted maps that are not in the build yet"""
    here = set(marks(E))
    return [{'map': n, 'title': q['title'], 'way': 'new', 'state': 'converted from %s, not started' % q['game_name'] if q['ok'] else 'converted from %s, but %s' % (q['game_name'], q['why']), 'packs': [], 'other': q['game_name']}
            for n, q in found(E).items() if n not in here]
