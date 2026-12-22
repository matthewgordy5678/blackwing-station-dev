"""From a Black Ops III multiplayer map to the source folder that the One-Click Map tool reads.

    py -3.12 -B -m map_port.mp_source list
    py -3.12 -B -m map_port.mp_source make mp_combine

In:  the map's own Mod Tools source (map_source/mp/mp_x.map with its prefabs), or an exported mp_x.glb with mp_x.map_ents.
Out: <exports>/bo3_map_zm_x/bo3/maps/zm_x.glb + .materials.json + .map_ents (the format of the exported Zombies maps, so
     bo3_own_map.py and convert.py need no change), plus zm_x.mp_source.json (hints for the Zombies stage), zm_x.lights.json,
     zone_source/zm_x.zone and ../images/*.png.

What it does: reads brushes, terrain patches, props and lights; names mp_x -> zm_x; takes the multiplayer-only things out.
What it does not do: it places nothing for Zombies. mp_to_zm.py makes zones, doors, spawners and machines out of this folder.
Files only: nothing here reads or starts a game. BO3 folders are only read."""
import argparse
import collections
import glob
import json
import math
import os
import re
import struct
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
TOOLS = os.environ.get('BW_TOOLS') or os.path.dirname(HERE)
if TOOLS not in sys.path:
    sys.path.insert(0, TOOLS)
from map_port.env import Stop  # noqa: E402

SCHEMA = 'blackwing_mp_source/1'
PIC = 1024                                  # biggest picture side
UV = 1024.0                                 # Radiant patches keep texture places in 1/1024 of the picture
CURVE = 4                                   # pieces per Bezier span of a "curve" patch
WORLD = ('worldspawn', 'func_group')
INSIDE = ('_prefab', '_box', '_own')        # keys of this module, never written
PROPS = ('misc_model', 'script_model', 'dyn_model', 'misc_prop')


# ======================================================================================================= names
def zm_name(mp, taken=()):
    """mp_combine -> zm_combine; a Zombies map that has this name already keeps it (then zm_combine_mp)"""
    if not re.fullmatch(r'mp_[a-z0-9_]+', mp):
        raise Stop('%r is not the name of a multiplayer map (mp_ and small letters, digits, _).' % mp)
    n = 'zm_' + mp[3:]
    if n in taken:
        n += '_mp'
    if n in taken:
        raise Stop('zm_%s and %s exist already.' % (mp[3:], n))
    return n


def renamer(mp, zm):
    """-> f(text): the map's own name and folders become the Zombies ones; longer names of other things stay"""
    own = re.compile(r'(?<![A-Za-z0-9_])%s(?![A-Za-z0-9])' % re.escape(mp))

    def f(s):
        s = re.sub(r'(?i)(maps|scripts)([\\/])mp([\\/])(?=%s)' % re.escape(mp), r'\1\2zm\3', s)
        return own.sub(zm, s)
    return f


# keys whose value names a BO3 asset: the file behind it keeps its name, so the value must keep it too
ASSET_KEYS = ('model', 'material', 'vsky', 'vcolor', 'vbloom', 'skyboxmodel', 'ssi', 'wsi', 'fsi', 'lutmaterial', 'def', 'fxanim', 'fx', 'scriptbundlename', 'export')


def rename_entity(e, f, kept):
    out = {}
    for k, v in e.items():
        if k in INSIDE:
            out[k] = v
        elif k.lower() in ASSET_KEYS:
            if f(v) != v:
                kept['%s %s' % (k, v)] += 1
            out[k] = v
        else:
            out[k] = f(v)
    return out


ZONE_DROP = {'xcam': 'multiplayer end camera', 'streamerhint': 'made for the multiplayer build', 'stringtable': 'multiplayer settings', 'include': 'a list of the multiplayer build'}


def rename_zone(text, mp, zm):
    """a multiplayer zone file as a Zombies one -> (text, [what was left out and why], [assets that keep their name])"""
    f, out, gone, kept = renamer(mp, zm), [], [], []
    for line in text.splitlines():
        s = line.strip()
        kind, _, rest = s.partition(',')
        kind = kind.lstrip('>').lower()
        if not s or s.startswith('//'):
            out.append(line)
        elif kind == 'class':
            out.append(re.sub(r',\s*mp_', ',zm_', line))
        elif kind in ZONE_DROP:
            gone.append('%s: %s' % (s, ZONE_DROP[kind]))
        elif kind == 'material' and rest.startswith('compass_map_'):
            gone.append('%s: the multiplayer minimap, a new one is drawn' % s)
        elif kind == 'scriptparsetree':
            if re.match(r'scripts/mp/%s(_fx|_sound|_amb)?\.[gc]sc$' % re.escape(mp), rest):
                out.append(f(line))
            else:
                gone.append('%s: a multiplayer script' % s)
        elif kind in ('col_map', 'gfx_map', 'sound', 'title', 'group'):
            out.append(f(line))
        else:
            if mp in s:
                kept.append(s)
            out.append(line)
    return '\n'.join(out) + '\n', gone, kept


# ======================================================================================================= multiplayer only
MP_NAMES = [
    (r'^(flag_(primary|secondary|descriptor|model|a|b|c)\w*|dom_\w+|flag_[abc])$', 'Domination'),
    (r'^(bombzone\w*|bomb_?(zone|site|model)\w*|sd_bomb\w*|dem_\w+|bombtrigger\w*)$', 'Search and Destroy / Demolition'),
    (r'^(koth_\w+|hq_\w+|hardpoint\w*)$', 'Hardpoint'),
    (r'^(ctf_\w+|capture_?flag\w*)$', 'Capture the Flag'),
    (r'^(ball_\w+|uplink_\w+|escort\w*|robot_?(goal|path|start)\w*|fracture\w*)$', 'Uplink / Safeguard'),
    (r'^(pickup_\w+)$', 'multiplayer pick-ups'),
    (r'^(heli_\w+|remotemissile\w*|uav\w*|airstrike\w*|artillery\w*|killstreak\w*|scorestreak\w*|supply_?drop\w*|chopper\w*|straferun\w*|counteruav\w*)$', 'score streaks'),
    (r'^(minimap_corner)$', 'the multiplayer minimap'),
]
MP_NAMES = [(re.compile(p, re.I), w) for p, w in MP_NAMES]
MP_CLASSES = re.compile(r'^(mp_|trigger_out_of_bounds|info_vehicle_node\w*_mp|hud_\w*_mp)', re.I)
MP_PREFAB = re.compile(r'[\\/]mp[\\/](mp_)?(\w*(objective|bombzone|flag|koth|ctf|dom_|gametype|spawns?)\w*)\.map$', re.I)


def mp_only(e):
    """the reason why this entity belongs to multiplayer only, or None"""
    c = e.get('classname', '')
    if MP_CLASSES.match(c):
        return 'out of bounds' if 'out_of_bounds' in c else 'multiplayer start places' if 'spawn' in c else 'multiplayer class'
    if e.get('script_gameobjectname'):
        return 'game mode object (%s)' % e['script_gameobjectname'].split()[0].lower()
    for k in ('targetname', 'script_noteworthy', 'classname', 'script_label'):
        v = e.get(k, '')
        for rx, why in MP_NAMES:
            if v and rx.match(v):
                return why
    if MP_PREFAB.search(e.get('_prefab', '')):
        return 'multiplayer objective prefab'
    return None


def leftovers(ents):
    """what must never be left in a Zombies map; empty when clean"""
    return sorted({e.get('classname', '') + ' ' + e.get('targetname', '') for e in ents if mp_only(e)})


def vec(s, d=(0.0, 0.0, 0.0)):
    try:
        v = [float(x) for x in str(s).replace(',', ' ').split()]
    except ValueError:
        return list(d)
    return v if len(v) == 3 and all(map(math.isfinite, v)) else list(d)


SPAWN = re.compile(r'^mp_([a-z0-9]+)_spawn_?(\w*)$', re.I)


def hints(ents):
    """what the multiplayer things say about the floor: start places, forbidden ground, climbing places"""
    spawns, oob, trav, by = [], [], [], {}
    for e in ents:
        if e.get('targetname'):
            by.setdefault(e['targetname'], e)
    for e in ents:
        c = e.get('classname', '')
        m = SPAWN.match(c)
        if m and 'origin' in e:
            t = m[2].lower()
            team = 'allies' if re.search(r'allies|attacker', t) else 'axis' if re.search(r'axis|defender', t) else None
            spawns.append({'origin': vec(e['origin']), 'yaw': vec(e.get('angles'))[1], 'mode': m[1].lower(), 'team': team, 'start': 'start' in t})
        elif c.startswith('trigger_out_of_bounds') and e.get('_box'):
            oob.append([round(v, 1) for v in e['_box']])
        elif c == 'node_negotiation_begin' and 'origin' in e:
            t = by.get(e.get('target', ''))
            if t and 'origin' in t:
                trav.append({'begin': vec(e['origin']), 'end': vec(t['origin'])})
    return {'spawns': spawns, 'out_of_bounds': oob, 'traversals': trav}


# ======================================================================================================= reading a .map
LAYER = re.compile(r'^"([^"]*)" flags\s*(.*)$')
KV = re.compile(r'^"([^"]+)"\s+"(.*)"$')
FACE = re.compile(r'^\(([^()]*)\)\s*\(([^()]*)\)\s*\(([^()]*)\)\s*(\S+)\s*(.*)$')


def read_map(path):
    """one Radiant file -> [{'keys', 'brushes': [{'faces': [(p1, p2, p3, material, [6 numbers])], 'contents'}], 'patches': [...]}].
    bo3_room_to_bo7_geo.parse_map leaves patches, picture places and layers out, all three are needed here. Layers that are
    switched off ("ignore") are not in the game's map, so they are left out too."""
    ents, off, cur, item, patch, row, depth = [], set(), None, None, None, None, 0

    def hidden(name):
        return any(name == o or name.startswith(o + '/') for o in off)
    with open(path, encoding='utf-8', errors='replace') as f:
        for line in f:
            s = line.strip()
            if not s or s.startswith('//'):
                continue
            if depth == 0 and s != '{':
                m = LAYER.match(s)
                if m and 'ignore' in m[2].split():
                    off.add(m[1])
            elif s == '{':
                depth += 1
                if depth == 1:
                    cur = {'keys': {}, 'brushes': [], 'patches': [], 'hide': False}
                elif depth == 2:
                    item = {'faces': [], 'contents': '', 'hide': False}
            elif s == '}':
                if depth == 3 and patch:
                    item['patch'] = patch
                    patch = row = None
                elif depth == 2 and item is not None:
                    if not item['hide']:
                        if 'patch' in item:
                            p = item['patch']
                            p['contents'] = item['contents'] or p['contents']
                            if len(p['rows']) >= 2 and len({len(r) for r in p['rows']}) == 1 and len(p['rows'][0]) >= 2:
                                cur['patches'].append(p)
                        elif len(item['faces']) >= 4:
                            cur['brushes'].append(item)
                    item = None
                elif depth == 1:
                    if not cur['hide']:
                        ents.append(cur)
                    cur = None
                depth -= 1
            elif depth == 1:
                if s.startswith('layer '):
                    cur['hide'] = hidden(s[6:].strip().strip('"'))
                m = KV.match(s)
                if m:
                    cur['keys'][m[1]] = m[2]
            elif depth == 2:
                if s.startswith('layer '):
                    item['hide'] = hidden(s[6:].strip().strip('"'))
                elif s.startswith('contents'):
                    item['contents'] = s[8:].strip(' ;')
                elif s in ('mesh', 'curve'):
                    patch = {'kind': s, 'material': None, 'rows': [], 'contents': ''}
                else:
                    m = FACE.match(s)
                    if m:
                        nums = []
                        for t in m[5].split()[:6]:
                            try:
                                nums.append(float(t))
                            except ValueError:
                                break
                        item['faces'].append(tuple(tuple(float(v) for v in m[i].split()[:3]) for i in (1, 2, 3)) + (m[4].strip('"'), nums))
            elif depth == 3 and patch is not None:
                if s == '(':
                    row = []
                elif s == ')':
                    if row:
                        patch['rows'].append(row)
                    row = None
                elif row is not None and s.startswith('v '):
                    t = s.split()
                    k = t.index('t') if 't' in t else None
                    row.append([float(v) for v in t[1:4]] + ([float(t[k + 1]) / UV, float(t[k + 2]) / UV] if k else [0.0, 0.0]))
                elif s.startswith('contents'):
                    patch['contents'] = s[8:].strip(' ;')
                elif patch['material'] is None and not re.match(r'^(toolFlags|smoothing|physicsGeometry|layer|guid)', s):
                    patch['material'] = s.strip('"')
    return ents


class Project:
    """the BO3 Mod Tools folder: maps, prefabs, asset lists, models. Read only."""

    def __init__(self, root=None, cache=None, log=print):
        self.root, self.log = root or tools_root(), log
        if not self.root or not os.path.isdir(os.path.join(self.root, 'map_source')):
            raise Stop('The BO3 Mod Tools folder (with map_source) was not found. Set "Black Ops III Mod Tools" in Settings > Paths.')
        self.cache, self._lists, self._files, self._maps = cache, None, None, {}

    def maps(self):
        """{mp_x: .map file}"""
        out = {}
        for p in glob.glob(os.path.join(self.root, 'map_source', 'mp', 'mp_*.map')):
            n = os.path.splitext(os.path.basename(p))[0].lower()
            if re.fullmatch(r'mp_[a-z0-9_]+', n):
                out[n] = p
        return out

    def prefab(self, rel):
        p = os.path.normpath(os.path.join(self.root, 'map_source', rel.replace('\\', '/')))
        inside = os.path.normcase(p).startswith(os.path.normcase(os.path.join(self.root, 'map_source')) + os.sep)
        return p if inside and os.path.isfile(p) else None

    def parsed(self, path):
        if path not in self._maps:
            self._maps[path] = read_map(path)
        return self._maps[path]

    @property
    def lists(self):
        """the .gdt asset lists, read by own_character.read_gdt -> {'xmodel': {}, 'material': {}, 'image': {}}"""
        if self._lists is None:
            import own_character
            files = sorted(p for d in ('model_export', 'texture_assets', 'source_data', 'art_assets') for p in glob.glob(os.path.join(self.root, d, '**', '*.gdt'), recursive=True))
            key = [[p, os.path.getsize(p), int(os.path.getmtime(p))] for p in files]
            j = {}
            if self.cache and os.path.isfile(self.cache):
                try:
                    with open(self.cache, encoding='utf-8') as f:
                        j = json.load(f)
                except ValueError:
                    j = {}
            if j.get('key') != key:
                self.log('   reading %d BO3 asset lists' % len(files))
                j = {'key': key, 'xmodel': {}, 'material': {}, 'image': {}}
                for _again in (0, 1):                                        # a copied entry can stand in a list before the one it copies
                    for p in files:
                        with open(p, encoding='utf-8', errors='replace') as f:
                            own_character.read_gdt(f.read(), j)
                if self.cache:
                    os.makedirs(os.path.dirname(self.cache), exist_ok=True)
                    with open(self.cache, 'w', encoding='utf-8') as f:
                        json.dump(j, f)
            self._lists = j
        return self._lists

    def model(self, name):
        """-> (file, scale, {material: other material}) or None"""
        name = re.sub(r'^_props/|\.prop$', '', name.lower().replace(chr(92), '/'))      # misc_prop names a .prop file of the same model
        if self._files is None:
            self._files = {}
            for dp, _dn, fs in os.walk(os.path.join(self.root, 'model_export')):
                for f in fs:
                    s, x = os.path.splitext(f.lower())
                    if x in ('.xmodel_bin', '.xmodel_export'):
                        k = re.sub(r'_lod0$', '', s)
                        if x == '.xmodel_bin' or k not in self._files:
                            self._files[k] = os.path.join(dp, f)
        e = self.lists['xmodel'].get(name) or {}
        p = os.path.join(self.root, 'model_export', e['filename'].replace('\\', '/')) if e.get('filename') else None
        if p and not os.path.isfile(p):
            p = next((q for x in ('.xmodel_bin', '.xmodel_export') for q in [os.path.splitext(p)[0] + x] if os.path.isfile(q)), None)
        p = p or self._files.get(name)
        if not p:
            return None
        import bo3_character_glb as G
        swap = G.skin_overrides({name: {'gdf': 'xmodel.gdf', 'p': e}}, name)
        try:
            scale = float(e.get('scale') or 1) or 1.0
        except ValueError:
            scale = 1.0
        return p, scale, swap

    def kind(self, material):
        """vis / clip / caulk / none, like bo3_room_to_bo7_geo.mat_kind, but the asset lists know more tool materials (metal_clip, ...)"""
        from bo3_room_to_bo7_geo import mat_kind
        n = (material or '').lower()
        k = mat_kind(n)
        if k == 'vis' and (self.lists['material'].get(n) or {}).get('materialType', '').lower().startswith('tools'):
            return 'clip' if re.search(r'(^|_)clip(_|$)', n) else 'none'
        return 'none' if k == 'vis' and re.search(r'^(lightmap|script_color)|_volume$|_noclip$', n) else k

    def picture(self, material):
        """-> (colour picture file or None, 'opaque' | 'cutout' | 'blend')"""
        e = self.lists['material'].get(material.lower()) or {}
        t, n = (e.get('materialType') or '').lower(), material.lower()
        # "lit_micro_tile_blend" mixes two pictures on a solid wall; only a name that ends in _blend is a see-through layer on top of another surface
        kind = 'cutout' if re.search(r'alphatest|vegetation|hair', t) else 'blend' if re.search(r'transparent|^glass|water|decal|^tools', t) or re.search(r'decal|_blend$', n) else 'opaque'
        im = self.lists['image'].get((e.get('colorMap') or '').lower()) or {}
        p = os.path.join(self.root, im['baseImage'].replace('\\', '/')) if im.get('baseImage') else None
        return (p if p and os.path.isfile(p) else None), kind


def tools_root():
    """Paths first, then the Steam libraries of this PC"""
    try:
        import bw_paths
        p = bw_paths.get('bo3_tools_root')
        if p and os.path.isdir(os.path.join(p, 'map_source')):
            return p
    except Exception:  # noqa: BLE001 - no Paths file: look for it
        pass
    for d in 'CDEFGH':
        for p in glob.glob(d + ':/SteamLibrary/steamapps/common/Call of Duty Black Ops III*') + glob.glob(d + ':/Program Files (x86)/Steam/steamapps/common/Call of Duty Black Ops III*'):
            if os.path.isdir(os.path.join(p, 'map_source', 'mp')):
                return p
    return None


def expand(prj, path, notes, M=np.eye(4), depth=0, prefab=''):
    """the map with all its prefabs -> [(keys, brushes, patches, 4x4 place)]; keys carry their place in the world"""
    from handoff_standard import euler_from_matrix, euler_matrix
    out = []
    for e in prj.parsed(path):
        k = dict(e['keys'])
        W = M
        if 'origin' in k or 'angles' in k:
            L = np.eye(4)
            L[:3, :3], L[:3, 3] = euler_matrix(vec(k.get('angles'))), vec(k.get('origin'))
            W = M @ L
            if 'origin' in k:
                k['origin'] = ' '.join('%g' % round(v, 3) for v in W[:3, 3])
            if 'angles' in k or prefab:
                S = W[:3, :3] / np.linalg.norm(W[:3, :3], axis=0)
                k['angles'] = ' '.join('%g' % (round(v, 3) + 0.0) for v in euler_from_matrix(S)[0])
        if k.get('classname') == 'misc_prefab':
            q = prj.prefab(k.get('model', ''))
            if not q:
                notes['prefab not found: ' + k.get('model', '')] += 1
            elif depth > 8:
                notes['prefab inside itself: ' + k.get('model', '')] += 1
            else:
                try:
                    scale = float(e['keys'].get('modelscale') or 1) or 1.0
                except ValueError:
                    scale = 1.0
                D = np.diag([scale, scale, scale, 1.0])
                out += expand(prj, q, notes, W @ D, depth + 1, k['model'])
            continue
        if prefab:
            k['_prefab'] = prefab
            if k.get('classname') == 'worldspawn':
                if not e['brushes'] and not e['patches']:
                    continue
                k = {'classname': 'func_group', '_prefab': prefab}
            for t in ('targetname', 'target'):                               # "auto12" of two prefabs are two things
                if re.fullmatch(r'auto\d+', k.get(t, '')):
                    k[t] = 'pf%d_%s' % (abs(hash_of(prefab + np.array2string(M[:3, 3], precision=1))) % 10 ** 7, k[t])
        out.append((k, e["brushes"], e["patches"], M))
    return out


def hash_of(s):
    import zlib
    return zlib.crc32(s.encode())


# ======================================================================================================= shapes
def grid_triangles(rows, cols):
    i = np.arange((rows - 1) * (cols - 1))
    r, c = i // (cols - 1), i % (cols - 1)
    a = r * cols + c
    return np.concatenate([np.stack([a, a + 1, a + cols], 1), np.stack([a + 1, a + cols + 1, a + cols], 1)])


def bezier(P, n=CURVE):
    """a "curve" patch: 3 x 3 Bezier pieces -> a finer grid"""
    def along(Q):
        m = (len(Q) - 1) // 2
        t = np.linspace(0, 1, n + 1)[:, None, None]
        out = [Q[:1]]
        for i in range(m):
            a, b, c = Q[2 * i], Q[2 * i + 1], Q[2 * i + 2]
            out.append(((1 - t) ** 2 * a + 2 * t * (1 - t) * b + t ** 2 * c)[1:])
        return np.concatenate(out)
    if len(P) % 2 and len(P) >= 3:
        P = along(P)
    if P.shape[1] % 2 and P.shape[1] >= 3:
        P = along(P.transpose(1, 0, 2)).transpose(1, 0, 2)
    return P


def patch_mesh(p):
    """-> (positions, normals, uv, triangles); terrain looks up, everything else is seen from both sides (materials are double sided)"""
    G = np.array(p['rows'], float)
    if p['kind'] == 'curve':
        G = bezier(G)
    v, uv, f = G[..., :3].reshape(-1, 3), G[..., 3:5].reshape(-1, 2), grid_triangles(*G.shape[:2])
    n = np.cross(v[f[:, 1]] - v[f[:, 0]], v[f[:, 2]] - v[f[:, 0]])
    keep = np.linalg.norm(n, axis=1) > 1e-6
    f, n = f[keep], n[keep]
    if not len(f):
        return None
    if n[:, 2].sum() < 0:
        f, n = f[:, [0, 2, 1]], -n
    N = np.zeros_like(v)
    for i in range(3):
        np.add.at(N, f[:, i], n)
    return v, N / (np.linalg.norm(N, axis=1)[:, None] + 1e-12), uv, f


def brush_uv(n, pts, nums):
    """the picture on a flat brush side, along the main axis of the side like Radiant does; shifts of a turned side are near, not exact"""
    w, h, sx, sy, rot = (list(nums) + [128, 128, 0, 0, 0][len(nums):])[:5]
    a = np.abs(n)
    u, v = (pts[:, 0], -pts[:, 1]) if a[2] >= max(a[0], a[1]) else (pts[:, 1], -pts[:, 2]) if a[0] >= a[1] else (pts[:, 0], -pts[:, 2])
    c, s = math.cos(math.radians(rot)), math.sin(math.radians(rot))
    return np.stack([(u * c - v * s) / (w or 128) + sx / UV, (u * s + v * c) / (h or 128) + sy / UV], 1)


def brush_mesh(b):
    """-> ([(material, positions, normals, uv, triangles)], corner points) or None for a broken brush"""
    from bo3_room_to_bo7_geo import brush_solid, face_area
    faces = b['faces']
    s = brush_solid([(f[0], f[1], f[2], i) for i, f in enumerate(faces)])
    if s is None:
        return None
    sides, seen = [], set()
    for n, d, i in s['planes']:
        area, on = face_area(n, d, s['verts'])
        key = frozenset(on)
        if area <= 0.01 or key in seen:
            continue
        seen.add(key)
        P = np.array(on, float)
        sides.append((faces[i][3], P, np.tile(np.array(n, float), (len(P), 1)), brush_uv(np.array(n), P, faces[i][4]),
                      np.array([(0, k, k + 1) for k in range(1, len(P) - 1)])))
    return sides, np.array(s['verts'], float)


def model_mesh(args):
    """(file, scale, swap) -> [(material, positions, normals, uv, triangles)] in inches. Runs in a child process."""
    path, scale, swap = args
    out = []
    if path.lower().endswith('.xmodel_bin'):
        import xmodel_bin_reader as XB
        for m in XB.read(path, to_cm=False)['meshes']:
            f = np.array(m.get('indices') or [], int).reshape(-1, 3)
            if len(f):
                out.append([m.get('material') or '?', np.array(m['positions'], float), np.array(m.get('normals') or [], float), np.array(m.get('uvs') or [], float), f])
    else:
        import bo3_asset_port as A
        for m in A.read_xmodel_export(path):
            idx = np.array(m['tris'], int).reshape(-1)
            t = np.array(m['tuv'], int).reshape(-1)
            if len(idx):
                out.append([m['mat'], np.array(m['pos'], float)[idx], np.zeros((0, 3)), np.array(m['uv'], float)[t], np.arange(len(idx)).reshape(-1, 3)])
    done = []
    for mat, v, n, uv, f in out:
        mat = swap.get(mat, mat)
        if mat == 'invisible_mesh':
            continue
        fn = np.cross(v[f[:, 1]] - v[f[:, 0]], v[f[:, 2]] - v[f[:, 0]])
        if n.shape == v.shape:
            if (np.einsum('ij,ij->i', fn, n[f].sum(1)) > 0).sum() < len(f) / 2:
                f, fn = f[:, [0, 2, 1]], -fn
        else:
            f, fn = f[:, [0, 2, 1]], -fn                                     # Mod Tools props: all wound the other way
            n = np.zeros_like(v)
            for i in range(3):
                np.add.at(n, f[:, i], fn)
        n = n / (np.linalg.norm(n, axis=1)[:, None] + 1e-12)
        done.append((mat, v * scale, n, uv if len(uv) == len(v) else np.full((len(v), 2), .5), f))
    return path, done


# ======================================================================================================= writing the .glb
class Glb:
    """a small binary glTF writer in the shape of the exported BO3 maps: inches, Z up, flat nodes with a matrix"""

    def __init__(self):
        self.j = {'asset': {'version': '2.0', 'generator': 'Blackwing mp_source'}, 'scene': 0, 'scenes': [{'nodes': []}],
                  'nodes': [], 'meshes': [], 'materials': [], 'accessors': [], 'bufferViews': [], 'buffers': []}
        self.parts, self.size, self.mat, self.tris = [], 0, {}, 0

    def _acc(self, a, kind, target, box=False):
        raw = a.tobytes()
        self.j['bufferViews'].append({'buffer': 0, 'byteOffset': self.size, 'byteLength': len(raw), 'target': target})
        raw += b'\0' * (-len(raw) % 4)
        self.parts.append(raw)
        self.size += len(raw)
        r = {'bufferView': len(self.j['bufferViews']) - 1, 'componentType': 5126 if a.dtype == np.float32 else 5125,
             'count': a.size if kind == 'SCALAR' else len(a), 'type': kind}
        if box:
            r['min'], r['max'] = [float(v) for v in a.min(0)], [float(v) for v in a.max(0)]
        self.j['accessors'].append(r)
        return len(self.j['accessors']) - 1

    def material(self, name):
        if name not in self.mat:
            self.mat[name] = len(self.mat)
            self.j['materials'].append({'name': name, 'doubleSided': True, 'pbrMetallicRoughness': {'baseColorFactor': [1.0, 1.0, 1.0, 1.0], 'metallicFactor': 0.0, 'roughnessFactor': 1.0}})
        return self.mat[name]

    def mesh(self, name, prims):
        rows = []
        for mat, v, n, uv, f in prims:
            self.tris += len(f)
            rows.append({'attributes': {'POSITION': self._acc(v.astype(np.float32), 'VEC3', 34962, True), 'NORMAL': self._acc(n.astype(np.float32), 'VEC3', 34962),
                                        'TEXCOORD_0': self._acc(uv.astype(np.float32), 'VEC2', 34962)},
                         'indices': self._acc(f.astype(np.uint32).reshape(-1), 'SCALAR', 34963), 'material': self.material(mat), 'mode': 4})
        self.j['meshes'].append({'name': name, 'primitives': rows})
        return len(self.j['meshes']) - 1

    def node(self, name, mesh, M=None):
        self.j['nodes'].append(dict({'name': name, 'mesh': mesh}, **({'matrix': [float(v) for v in np.asarray(M).T.reshape(-1)]} if M is not None else {})))
        self.j['scenes'][0]['nodes'].append(len(self.j['nodes']) - 1)

    def write(self, path):
        self.j['buffers'] = [{'byteLength': self.size}]
        write_glb(path, self.j, self.parts, self.size)


def write_glb(path, j, parts, size):
    js = json.dumps(j, separators=(',', ':')).encode()
    js += b' ' * (-len(js) % 4)
    tmp = path + '.tmp'
    with open(tmp, 'wb') as f:
        f.write(struct.pack('<4sII', b'glTF', 2, 12 + 8 + len(js) + 8 + size) + struct.pack('<I4s', len(js), b'JSON') + js + struct.pack('<I4s', size, b'BIN\0'))
        for p in parts:
            f.write(p)
    os.replace(tmp, path)


def joined(rows):
    """[(v, n, uv, f)] -> one"""
    off, F = 0, []
    for v, _n, _u, f in rows:
        F.append(f + off)
        off += len(v)
    return tuple(np.concatenate([r[i] for r in rows]) for i in range(3)) + (np.concatenate(F),)


# ======================================================================================================= the map
def write_ents(path, ents):
    with open(path + '.tmp', 'w', encoding='utf-8', newline='\n') as f:
        for e in ents:
            f.write('{\n' + ''.join('"%s" "%s"\n' % (k, str(v).replace('"', "'")) for k, v in e.items() if k not in INSIDE) + '}\n')
    os.replace(path + '.tmp', path)


def picture_file(args):
    src, dst = args
    if not os.path.isfile(dst) or os.path.getmtime(dst) < os.path.getmtime(src):
        import bo3_character_glb as G
        im, _a = G.open_rgba(src)
        im = im.convert('RGBA' if im.mode in ('RGBA', 'LA', 'P') else 'RGB')
        im.thumbnail((PIC, PIC))
        im.save(dst + '.tmp.png')
        os.replace(dst + '.tmp.png', dst)
    return dst


def target(exports, zm):
    return os.path.join(exports, 'bo3_map_' + zm, 'bo3', 'maps')


def split(ents):
    """-> (entities a Zombies map can keep, {reason: count}, {class: count})"""
    keep, why, cls = [], collections.Counter(), collections.Counter()
    for e in ents:
        r = mp_only(e[0] if isinstance(e, tuple) else e)
        if r:
            why[r] += 1
            cls[(e[0] if isinstance(e, tuple) else e).get('classname', '?')] += 1
        else:
            keep.append(e)
    return keep, why, cls


def from_source(prj, mp, zm, out, jobs=4, log=print):
    """the Mod Tools source of a multiplayer map -> the source folder; returns the .glb"""
    path = prj.maps().get(mp)
    if not path:
        raise Stop('%s.map is not in map_source\\mp of the BO3 Mod Tools.' % mp)
    notes, broken = collections.Counter(), 0
    raw = expand(prj, path, notes)
    log('   %s: %d things with all prefabs' % (mp, len(raw)))
    for k, br, _p, M in raw:                                                  # brush boxes: forbidden ground, triggers, zone volumes
        if br and k.get('classname') not in WORLD:
            pts = [m[1] @ M[:3, :3].T + M[:3, 3] for m in map(brush_mesh, br) if m]
            if pts:
                P = np.concatenate(pts)
                k['_box'] = [float(v) for v in (*P.min(0), *P.max(0))]
    h = hints([r[0] for r in raw])
    keep, why, cls = split(raw)

    g, world, terrain, clip, bm = Glb(), collections.defaultdict(list), collections.defaultdict(list), collections.defaultdict(list), []
    props, ents, lights, n_brush, n_patch = collections.defaultdict(list), [], [], 0, 0
    for k, brushes, patches, M in keep:
        c = k.get('classname', '')
        R, T = M[:3, :3], M[:3, 3]
        turn = np.linalg.inv(R).T

        def put(into, mat, v, n, uv, f):
            n = n @ turn.T
            into[mat].append((v @ R.T + T, n / (np.linalg.norm(n, axis=1)[:, None] + 1e-12), uv, f))
        own = collections.defaultdict(list) if c not in WORLD else None
        for p in patches:
            mk = prj.kind(p['material'])
            if mk == 'none' or (p['material'] or '').lower().startswith(('sky', 'lightmap')):
                continue
            m = patch_mesh(p)
            if m is None:
                broken += 1
                continue
            n_patch += 1
            if mk == 'vis':
                put(terrain if own is None else own, p['material'], *m)
            elif 'noncolliding' not in p['contents'].lower():
                put(clip if own is None else own, 'bw_clip_' + ('player' if mk == 'clip' else 'caulk'), *m)
        if not c.startswith(('trigger', 'info_', 'reflection', 'umbra', 'volume', 'light')):
            for b in brushes:
                m = brush_mesh(b)
                if m is None:
                    broken += 1
                    continue
                n_brush += 1
                solid = 'noncolliding' not in b['contents'].lower()
                for mat, v, n, uv, f in m[0]:
                    mk = prj.kind(mat)
                    if mk == 'vis':
                        put(world if own is None else own, mat, v, n, uv, f)
                    elif mk in ('clip', 'caulk') and solid:
                        put(clip if own is None else own, 'bw_clip_' + ('player' if mk == 'clip' else 'caulk'), v, n, uv, f)
        if c in PROPS:
            try:
                s = float(k.get('modelscale') or 1) or 1.0
            except ValueError:
                s = 1.0
            from handoff_standard import euler_matrix
            W = np.eye(4)
            W[:3, :3], W[:3, 3] = euler_matrix(vec(k.get('angles'))) * s * float(np.linalg.norm(M[:3, 0])), vec(k.get('origin'))
            if k.get('model'):
                props[k['model'].lower()].append(W)
            if c in ('misc_model', 'misc_prop'):
                continue
        if c == 'light':
            lights.append({q: v for q, v in k.items() if q not in INSIDE})
            continue
        if c == 'func_group':
            continue
        if own:
            k = dict(k, model='*%d' % (len(bm) + 1), _own=own)
            bm.append(k)
        if k.get('_box'):
            b = k['_box']
            mid = [(b[i] + b[i + 3]) / 2 for i in range(3)]
            k.setdefault('origin', ' '.join('%g' % round(v, 1) for v in mid))
            k['mins'], k['maxs'] = (' '.join('%g' % round(b[i + q] - vec(k['origin'])[i], 1) for i in range(3)) for q in (0, 3))
        ents.append(k)

    for kind, group in (('world', world), ('terrain', terrain), ('world_clip', clip)):
        for mat in sorted(group):
            g.node('%s/%s' % (kind, mat), g.mesh('%s/%s' % (kind, mat), [(mat, *joined(group[mat]))]))
    for i, k in enumerate(bm, 1):
        o = np.array(vec(k.get('origin')))
        M = np.eye(4)
        M[:3, 3] = o
        for mat, rows in sorted(k.pop('_own').items()):
            v, n, uv, f = joined(rows)
            g.node('brushmodel_%d/%s' % (i, mat), g.mesh('brushmodel_%d/%s' % (i, mat), [(mat, v - o, n, uv, f)]), M)

    found, missing = {}, collections.Counter()
    for m in props:
        r = prj.model(m)
        if r:
            found[m] = r
        else:
            missing[m] += len(props[m])
    log('   props: %d of %d kinds have a file (%d of %d places)' % (len(found), len(props), sum(len(props[m]) for m in found), sum(map(len, props.values()))))
    todo = list(found.values())
    rows = spread(_safe_model, todo, jobs, log)
    nr = 0
    for m, (_p, prims, err) in zip(found, rows):
        if err or not prims:
            missing[m] += len(props[m])
            notes['prop could not be read: %s (%s)' % (m, err or 'empty')] += 1
            continue
        me = g.mesh(m, prims)
        for W in props[m]:
            g.node('smodel_%d' % nr, me, W)
            nr += 1

    f, kept = renamer(mp, zm), collections.Counter()
    ents = [rename_entity(e, f, kept) for e in ents]
    bad = leftovers(ents)
    if bad:
        raise Stop('Multiplayer things are left after the cleaning: %s' % ', '.join(bad[:5]))
    os.makedirs(out, exist_ok=True)
    base = os.path.join(out, zm)
    mats, nopic = materials(prj, list(g.mat), os.path.join(os.path.dirname(out), 'images'), jobs)
    g.write(base + '.glb')
    _json(base + '.materials.json', {'adapter': 'bo3', 'format': 'greyhound-materials', 'game': 'bo3', 'materials': mats})
    write_ents(base + '.map_ents', ents)
    _json(base + '.lights.json', {'schema': 'blackwing_lights/1', 'count': len(lights), 'lights': lights})
    zone = zone_file(prj, mp, zm, out)
    info = dict({'schema': SCHEMA, 'game': 'bo3', 'map_from': mp, 'map_to': zm, 'source': os.path.relpath(path, prj.root).replace(os.sep, '/')}, **h)
    info.update(stripped=dict(cls.most_common()), stripped_why=dict(why.most_common()), missing_models=dict(missing.most_common()),
                kept_names=dict(kept.most_common()), no_picture=nopic, notes=dict(notes.most_common()), zone=zone,
                counts={'entities': len(ents), 'brushes': n_brush, 'patches': n_patch, 'broken_shapes': broken, 'props': nr, 'props_missing': sum(missing.values()),
                        'brush_models': len(bm), 'lights': len(lights), 'triangles_in_file': g.tris, 'materials': len(mats)},
                evidence='offline files only; nothing was run in BO3 or BO7')
    _json(base + '.mp_source.json', info)
    log('   %s: %d brushes, %d patches, %d props (%d places have no file), %d lights; %d multiplayer things taken out' % (
        zm, n_brush, n_patch, nr, sum(missing.values()), len(lights), sum(cls.values())))
    return base + '.glb'


def spread(f, todo, jobs, log):
    """the same work on several processors; helpers that can not start end the try, they are not started again and again"""
    if jobs > 1 and len(todo) > 8:
        from concurrent.futures import ProcessPoolExecutor
        from concurrent.futures.process import BrokenProcessPool
        try:
            with ProcessPoolExecutor(jobs, initializer=_child, initargs=(TOOLS, HERE)) as pool:
                return list(pool.map(f, todo, chunksize=4))
        except BrokenProcessPool:
            log('   the helpers could not start; going on with one processor')
    return [f(t) for t in todo]


def _child(*paths):
    for p in paths:
        if p not in sys.path:
            sys.path.insert(0, p)


def _safe_model(a):
    try:
        return (*model_mesh(a), None)
    except Exception as e:  # noqa: BLE001 - one bad prop must not stop the map; it is counted and named
        return a[0], None, '%s: %s' % (type(e).__name__, str(e)[:80])


def _safe_picture(a):
    try:
        return picture_file(a)
    except Exception:  # noqa: BLE001 - counted as a material without a picture
        return None


def _json(path, obj):
    with open(path + '.tmp', 'w', encoding='utf-8', newline='\n') as f:
        json.dump(obj, f, indent=1, ensure_ascii=False)
    os.replace(path + '.tmp', path)


def materials(prj, names, folder, jobs):
    """the .materials.json rows, colour pictures as PNG in images/ -> (rows, [materials without a picture])"""
    os.makedirs(folder, exist_ok=True)
    rows, todo = [], {}
    for m in names:
        if m.startswith('bw_clip_'):                                          # solid but never drawn: the room builder leaves "blend" out, the walk grid does not
            rows.append({'name': m, 'alpha': 'blend', 'bw_collision': True})
            continue
        src, kind = prj.picture(m)
        r = {'name': m, 'alpha': kind, 'metalness_value': 0.0, 'roughness_value': 0.6}
        if src:
            n = '%s_%08x.png' % (os.path.splitext(os.path.basename(src))[0].lower(), hash_of(src.lower()))
            todo[src] = os.path.join(folder, n)
            r['albedo'] = {'path': '../images/' + n}
            r['_src'] = src
        rows.append(r)
    items = list(todo.items())
    done = spread(_safe_picture, items, jobs, print)
    ok = {s for (s, _d), q in zip(items, done) if q}
    for r in rows:
        if r.pop('_src', None) not in ok:
            r.pop('albedo', None)
            if r['alpha'] == 'cutout':
                r['alpha'] = 'opaque'
    return rows, sorted(r['name'] for r in rows if 'albedo' not in r and not r.get('bw_collision'))


def zone_file(prj, mp, zm, out):
    src = next((p for p in (os.path.join(prj.root, 'usermaps', mp, 'zone_source', mp + '.zone'), os.path.join(prj.root, 'share', 'zone_source', mp + '.zone')) if os.path.isfile(p)), None)
    if not src:
        return None
    with open(src, encoding='utf-8', errors='replace') as f:
        text, gone, kept = rename_zone(f.read(), mp, zm)
    d = os.path.join(os.path.dirname(out), 'zone_source')
    os.makedirs(d, exist_ok=True)
    with open(os.path.join(d, zm + '.zone'), 'w', encoding='utf-8', newline='\n') as f:
        f.write(text)
    return {'file': 'zone_source/%s.zone' % zm, 'left_out': gone, 'kept_names': kept,
            'scripts': 'the scripts/zm files named in it are not written: the multiplayer scripts call multiplayer modes and must not be reused'}


def from_export(glb, zm, out, log=print):
    """an exported mp_x.glb with mp_x.map_ents -> the source folder, without the shapes of the multiplayer things"""
    from bo3_whole_map_to_ff import entities
    mp = os.path.splitext(os.path.basename(glb))[0].lower()
    ents = entities(glb[:-4] + '.map_ents')
    if not ents:
        raise Stop('%s.map_ents has no entity.' % mp)
    h = hints(ents)
    keep, why, cls = split(ents)
    gone = {e['model'][1:] for e in ents if mp_only(e) and re.fullmatch(r'\*\d+', e.get('model', ''))} - {e['model'][1:] for e in keep if e.get('model', '').startswith('*')}
    f, kept = renamer(mp, zm), collections.Counter()
    keep = [rename_entity(e, f, kept) for e in keep]
    if leftovers(keep):
        raise Stop('Multiplayer things are left after the cleaning: %s' % ', '.join(leftovers(keep)[:5]))
    os.makedirs(out, exist_ok=True)
    base = os.path.join(out, zm)
    with open(glb, 'rb') as fh:
        if fh.read(4) != b'glTF':
            raise Stop('%s is no .glb file.' % glb)
        fh.read(8)
        n = struct.unpack('<II', fh.read(8))[0]
        j = json.loads(fh.read(n))
        size = struct.unpack('<II', fh.read(8))[0]
        dropped = 0
        for nd in j['nodes']:                                                 # numbers of nodes stay, only the shape goes
            m = re.match(r'brushmodel_(\d+)(/|$)', nd.get('name', ''))
            if m and m[1] in gone and 'mesh' in nd:
                del nd['mesh']
                dropped += 1
        write_glb(base + '.glb', j, iter(lambda: fh.read(1 << 22), b''), size)
    with open(glb[:-4] + '.materials.json', encoding='utf-8') as fh:
        mats = json.load(fh)

    def absolute(o):
        if isinstance(o, dict):
            return {k: os.path.normpath(os.path.join(os.path.dirname(glb), v)) if k == 'path' and isinstance(v, str) and not os.path.isabs(v) else absolute(v) for k, v in o.items()}
        return [absolute(v) for v in o] if isinstance(o, list) else o
    _json(base + '.materials.json', absolute(mats))
    write_ents(base + '.map_ents', keep)
    _json(base + '.mp_source.json', dict({'schema': SCHEMA, 'game': 'bo3', 'map_from': mp, 'map_to': zm, 'source': os.path.basename(glb)}, **h, stripped=dict(cls.most_common()),
                                         stripped_why=dict(why.most_common()), missing_models={}, kept_names=dict(kept.most_common()), counts={'entities': len(keep), 'shapes_taken_out': dropped},
                                         evidence='offline files only; nothing was run in BO3 or BO7'))
    log('   %s: %d entities kept, %d multiplayer things and %d of their shapes taken out' % (zm, len(keep), sum(cls.values()), dropped))
    return base + '.glb'


def exported(exports):
    """{mp_x: .glb} with a list of entities beside it"""
    out = {}
    for g in glob.glob(os.path.join(exports, 'bo3_*', 'bo3', 'maps', 'mp_*.glb')):
        n = os.path.splitext(os.path.basename(g))[0].lower()
        if re.fullmatch(r'mp_[a-z0-9_]+', n) and all(os.path.isfile(g[:-4] + x) for x in ('.map_ents', '.materials.json')):
            out[n] = g
    return out


def available(exports, root=None):
    """{mp_x: 'export' | 'mod tools'}"""
    out = {}
    try:
        out = {n: 'mod tools' for n in Project(root).maps()}
    except Stop:
        pass
    out.update({n: 'export' for n in exported(exports)})
    return out


def make(mp, exports, out_exports=None, root=None, zm=None, jobs=4, log=print):
    """one multiplayer map -> its Zombies source folder; an export is better than the Mod Tools source. -> the .glb"""
    to = out_exports or exports
    taken = {os.path.splitext(os.path.basename(p))[0] for p in glob.glob(os.path.join(exports, 'bo3_*', 'bo3', 'maps', 'zm_*.glb'))
             if mp not in [(_read(q) or {}).get('map_from') for q in (p[:-4] + '.mp_source.json', os.path.join(p, '..', '..', '..', 'from_multiplayer.json'))]}
    zm = zm or zm_name(mp, taken)
    if not re.fullmatch(r'zm_[a-z0-9_]+', zm) or zm in taken:
        raise Stop('%s can not be used as a name: it is no zm_ name or another map has it.' % zm)
    log('%s -> %s' % (mp, zm))
    got = exported(exports)
    if mp in got:
        return from_export(got[mp], zm, target(to, zm), log)
    prj = Project(root, os.path.join(to, '_bo3_lists.json'), log)
    return from_source(prj, mp, zm, target(to, zm), jobs, log)


def _read(p):
    try:
        with open(p, encoding='utf-8') as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def main(argv=None):
    a = argparse.ArgumentParser(description='A BO3 multiplayer map as the source of a Zombies map (files only).')
    a.add_argument('what', choices=('list', 'make'))
    a.add_argument('map', nargs='?')
    a.add_argument('--exports', default=r'E:\zm_bo7_propmatch\gw')
    a.add_argument('--out', help='another folder for the result (default: the exports folder)')
    a.add_argument('--tools-root', help='the BO3 Mod Tools folder')
    a.add_argument('--name', help='the zm_ name')
    a.add_argument('--jobs', type=int, default=4)
    o = a.parse_args(argv)
    try:
        if o.what == 'list':
            for n, w in sorted(available(o.exports, o.tools_root).items()):
                print('%-24s %s' % (n, w))
            return 0
        if not o.map:
            a.error('make needs the name of a map')
        print(make(o.map.lower(), o.exports, o.out, o.tools_root, o.name, o.jobs))
        return 0
    except Stop as e:
        print(e, file=sys.stderr)
        return 2


if __name__ == '__main__':
    sys.exit(main())
