r"""newmap_codec_collisiontile_mesh.py (CLAUDE, 2026-12-05) - strict READ-ONLY decoder for the compressed-mesh
part (Havok root 0x207) of BO7 `collisiontile` assets. Offline only; nothing here has been loaded by BO7.

WHAT IT DOES
  decode_mesh(havok_bytes)  -> dict      one Havok 2024.2 tag file (TAG0/SDKV/DATA, no TYPE part) whose root is 0x207
  rebuild_mesh(dict)        -> bytes     re-serialises ONLY a dict that came from decode_mesh (round-trip proof)
  decode_tile(tile_bytes)   -> dict      the whole tile: 0x80 header, wrapper block, mesh file, compound file
  rebuild_tile(dict)        -> bytes     same, round-trip only
  triangles(mesh)           -> iterator  world triangles in BO7 units (havok * 32) with shape key and run value
  writer_status()           -> dict      authoring is REFUSED; the named blockers say why

  The box path (tools/bo7_collision_boxes.py, root 0x209) is not touched and not duplicated here.

EVIDENCE BASE (genuine stock zones, never modified; unpacked .dec cache used by tools/newmap_gate.py)
  E:\zm_bo7_custom_ff\_newmap\dec\zm_sat_ruby.ff.dec    13 collisiontiles: 10 with a 0x207 mesh
  E:\zm_bo7_custom_ff\_newmap\dec\zm_sat_hornet.ff.dec  19 collisiontiles: 16 with a 0x207 mesh
  E:\zm_bo7_custom_ff\_newmap\dec\zm_sat_scarab.ff.dec  has no collisiontile assets at all
  26 mesh files, 9,380 sections, 566,798 quads + 193,484 triangles (1,327,080 triangles once quads are split).

PROVENANCE LABELS
  PROVEN   - layout and arithmetic hold on every one of the 26 stock mesh files (the reader enforces them)
  INFERRED - the bytes and their checks are PROVEN, the meaning or name is a consistent reading
  UNKNOWN  - the bytes are read and given back exactly, but what they mean is not known; a writer must not invent them

MESH FILE LAYOUT (offsets are relative to the DATA payload start "D"; arrays use self-relative offsets)
  root (0xA0 bytes)
    +0x00..+0x17  zero                                                             PROVEN
    +0x18 u16     shape type 0x0207                                                PROVEN
    +0x1A u16     shape flags 0x4000                                               PROVEN (value), meaning UNKNOWN
    +0x1C u32     shape_key_bits = bit_length(sections - 1) + 9                    PROVEN 26/26
    +0x20..+0x2F  zero                                                             PROVEN
    +0x30 u32     tile_key = 2 * (tile index + 1)   (tile from the 0x80 header)    PROVEN 26/26 (meaning INFERRED)
    +0x34 u32     0x80000000, +0x38 u32 0xFFFFFFFF, +0x3C u32 0                    PROVEN constants, meaning UNKNOWN
    +0x40 4f      512, 512, 512, 0   vertex quantisation (units per havok metre)   PROVEN
    +0x50 4f      1/512 x3, 0        its inverse                                   PROVEN
    +0x60 i32,u32 runs: rel offset (always 0x40 -> +0xA0), count                   PROVEN
    +0x68 i64,u32 top tree: rel offset, node count; +0x74 0; +0x78 1; +0x7C 0;
                  +0x80 0; +0x84 1                                                 PROVEN (constants' meaning UNKNOWN)
    +0x88 i32,u32 sections: rel offset, count                                      PROVEN
    +0x90..+0x9F  zero                                                             PROVEN
  runs        count x (u32 key, u32 value), keys ascending and even, key = section<<9 | prim<<1 | triangle,
              each run covers keys up to the next run; the last run is the terminator
              ((sections<<9) + 0x1FE, 0xFFFF)                                       PROVEN layout; value = material/surface id INFERRED
  top tree    count x 0x80-byte 4-wide float nodes, same format as the box compound tree; node 0 is the empty
              sentinel, node 1 the root; leaves name sections, every section exactly once   PROVEN
  sections    count x 0x40:
    +0x00 4 x (i32 rel offset, u32 count): nodes (28 B each), primitives (4 B), vertex bytes, triangle-flag bytes   PROVEN
    +0x20 3i      origin in 1/512 units (or 0x7FFFFFFF x3 = float-vertex section)     PROVEN
    +0x2C 3f      node_scale: u8 node quantum per axis (fits the boxes to < 1 %)    INFERRED
    +0x38 3h + u16 node_frame_code: offsets of the u8 node frame; formula UNKNOWN; last u16 always 0   UNKNOWN
  data arrays, in pages of 1024 sections: all node arrays, all primitive arrays, all vertex arrays, all
  flag arrays of the page; every array starts 16-aligned (relative to D); gaps and the tail are zero  PROVEN
    nodes      4 lanes x (min x, max x, min y, max y, min z, max z) u8 + 4 child bytes; an unused lane is
               min 0xFF / max 0x00; a node is all-internal or all-leaf; internal lanes name the next nodes
               in pre-order and equal the exact u8 union of the child's lanes; leaf lanes name primitives.
               No stored leaf flag was found: the reader solves the tree and REQUIRES exactly one solution
               that visits every node once and every primitive once (unique on 9,380 / 9,380 sections)  INFERRED rule
    primitives 4 u8 vertex indices; c == d is a triangle; a quad splits as (a,b,c) + (a,c,d)   INFERRED split
    vertices   u16 x,y,z: metres = (origin + q) / 512; float-vertex section: 3 f32 (1 section in 9,380)  PROVEN
               the very last section of a file carries 2 extra zero bytes after its u16 vertices (none after f32)   PROVEN
    flags      2 bits per primitive (bit 0 = triangle 0, bit 1 = triangle 1), unused high bits zero;
               bit 1 is never set for a triangle primitive                          PROVEN layout, meaning UNKNOWN

GEOMETRY CHECKS (decode_mesh(strict=True) enforces them; numbers are worst cases over all 26 files)
  every vertex lies inside its tile (8192 units square, from the 0x80 header): 0 units outside
  every section's vertex bounds match its top-tree leaf box within 5 / 512 m (0.0098 m)
  every primitive index is < the section's vertex count; no degenerate triangle (3 distinct indices)

TILE WRAPPER (0x80 header; layout shared with bo7_collision_boxes.py)
  0x00 name_hash, 0x10/0x18 content hashes, 0x20 build hash                        INFERRED names (from the box codec)
  0x08 u64 wrapper block pointer, 0x28 u64 mesh pointer, 0x30 u64 compound pointer:
       0x7000000000000000 = "follows here", 0 = absent                             PROVEN
  0x38/0x3C tile index, 0x40 2f tile centre, 0x4C mesh size, 0x50 compound size,
  0x54 order in map, 0x78 row<<8|col; everything else zero                         PROVEN
  wrapper block (between 0x80 and the mesh file; present when 0x08 is set)        UNKNOWN - carried opaque
  compound file after the mesh (root 0x209); may hold shapes other than boxes      carried opaque (see bo7_collision_boxes.py)

  py -3.12 tools\newmap_codec_collisiontile_mesh.py verify            all stock tiles: decode, checks, round trip
  py -3.12 tools\newmap_codec_collisiontile_mesh.py summary <tile.bin>
  py -3.12 tools\newmap_codec_collisiontile_mesh.py obj <tile.bin> <out.obj>    triangles for a look in a viewer
  py -3.12 tools\newmap_codec_collisiontile_mesh.py writer-status
"""
from __future__ import annotations

import json
import os
import struct
import sys

STATUS = 'mesh_read_only'
PROVEN, INFERRED, UNKNOWN = 'PROVEN', 'INFERRED', 'UNKNOWN'
HERE = 0x7000000000000000
UNIT = 32.0                          # BO7 units per Havok metre (same as bo7_collision_boxes.UNIT)
TILE, WIDE = 8192, 32
ROOT, SECTION, NODE, TREE_NODE = 0xA0, 0x40, 28, 0x80
PAGE = 1024
FLOAT_ORIGIN = 0x7FFFFFFF
BIG = struct.unpack('<f', struct.pack('<I', 0x7F7FFFEE))[0]
HEADER = 0x80
_DONOR = None


def _donor():
    """The stock Havok 20240200 reflection donor (same file the table codec uses). Cached."""
    global _DONOR
    if _DONOR is None:
        import json
        import os
        path = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'bo7_havok_reflection_20240200.json')
        with open(path, encoding='utf-8') as f:
            _DONOR = json.load(f)
    return _DONOR

FIELDS = (
    ('root.shape_type', PROVEN, 'u16 0x0207 at +0x18'),
    ('root.shape_flags', PROVEN, 'u16 0x4000; meaning UNKNOWN'),
    ('root.shape_key_bits', PROVEN, 'bit_length(sections-1) + 9'),
    ('root.tile_key', PROVEN, '2 * (tile + 1); name INFERRED'),
    ('root.constants', PROVEN, '+0x34 0x80000000, +0x38 -1, +0x78 1, +0x84 1; meaning UNKNOWN'),
    ('root.vertex_scale', PROVEN, '512 per metre and 1/512'),
    ('runs', PROVEN, '(key, value) ascending even keys, terminator; value meaning INFERRED (material/surface)'),
    ('top_tree', PROVEN, '4-wide float tree over the sections'),
    ('section.origin', PROVEN, 'i32 x3 in 1/512 m, or 0x7FFFFFFF x3 for a float-vertex section'),
    ('section.node_scale', INFERRED, 'u8 node quantum per axis'),
    ('section.node_frame_code', UNKNOWN, '3 x i16 + u16 0; sets the u8 node frame, formula not found'),
    ('section.nodes', PROVEN, '28-byte 4-lane u8 nodes; leaf/internal rule INFERRED (unique solve)'),
    ('section.primitives', PROVEN, '4 u8 indices; quad split INFERRED'),
    ('section.vertices', PROVEN, 'u16 x3 (or f32 x3), metres = (origin + q) / 512'),
    ('section.triangle_flags', UNKNOWN, '1 bit per triangle; layout PROVEN, meaning UNKNOWN'),
    ('tile.header', PROVEN, '0x80 bytes; hash names INFERRED'),
    ('tile.wrapper_block', UNKNOWN, 'carried opaque'),
    ('tile.compound', UNKNOWN, 'root 0x209 file after the mesh, carried opaque here'),
)

WRITER_BLOCKERS = (
    'section.node_frame_code: the 3 x i16 that place the u8 node frame are not understood; a new mesh cannot get correct node boxes',
    'section.triangle_flags: meaning of the per-triangle bit is unknown',
    'runs.value: the material/surface ids are not tied to a named table yet (the wrapper block is opaque)',
    'tile.wrapper_block: the block between the 0x80 header and the mesh file is not decoded',
    'tile.compound: non-box shapes in the compound file after the mesh are not decoded',
    'runtime: no tile written by Blackwing has been loaded by BO7 (offline evidence only)',
)


class MeshError(ValueError):
    """bytes this reader does not understand or that break a PROVEN rule"""


def need(cond, msg):
    if not cond:
        raise MeshError(msg)


def u32(b, o):
    return struct.unpack_from('<I', b, o)[0]


def i32(b, o):
    return struct.unpack_from('<i', b, o)[0]


def a16(x):
    return (x + 15) & ~15


# ---- Havok tag file -------------------------------------------------------------------------------------------------
def havok_parts(h):
    """(data offset, data size) of a TAG0 file made of SDKV + DATA only"""
    need(len(h) >= 0x20 and h[4:8] == b'TAG0', 'not a Havok tag file')
    size = struct.unpack('>I', h[:4])[0]
    need(size >> 30 == 0 and size == len(h), 'TAG0 size %d does not match %d bytes' % (size & 0x3FFFFFFF, len(h)))
    need(h[8:16] == struct.pack('>I4s', 0x40000010, b'SDKV') and h[16:24] == b'20240200', 'not Havok 2024.2 (SDKV)')
    need(h[24:32] == struct.pack('>I4s', 0x40000000 | (size - 0x18), b'DATA'), 'DATA section is not the rest of the file')
    return 0x20, size - 0x20


def havok_wrap(data):
    size = len(data) + 0x20
    return struct.pack('>I4sI4s8sI4s', size, b'TAG0', 0x40000010, b'SDKV', b'20240200', 0x40000000 | (size - 0x18), b'DATA') + data


# ---- the 4-wide u8 node tree of one section -------------------------------------------------------------------------
def lanes(node):
    """28 bytes -> [(lo3, hi3, child)] for the used lanes, plus the list of unused lane children"""
    used, unused = [], []
    for i in range(4):
        lo, hi = (node[i], node[8 + i], node[16 + i]), (node[4 + i], node[12 + i], node[20 + i])
        if all(lo[j] <= hi[j] for j in range(3)):
            need(not unused, 'a used lane after an unused one')
            used.append((lo, hi, node[24 + i]))
        else:
            need(lo == (255,) * 3 and hi == (0,) * 3, 'a half-used lane')
            unused.append(node[24 + i])
    need(used, 'a node without any lane')
    return used, unused


def union(used):
    return tuple(min(l[0][j] for l in used) for j in range(3)), tuple(max(l[1][j] for l in used) for j in range(3))


def solve_tree(nodes, n_prims):
    """[(used lanes)] -> list of 'leaf'/'internal' per node; requires exactly one consistent reading"""
    n = len(nodes)
    sols = []

    def visit(k, nxt):
        """yield (next free node, prims, kinds) for the subtree at k; nxt = first node index after k"""
        used = nodes[k]
        yield nxt, [l[2] for l in used], {k: 'leaf'}
        if all(l[2] < n and union(nodes[l[2]]) == (l[0], l[1]) for l in used):
            parts = [(nxt, [], {k: 'internal'})]
            for l in used:
                parts = [(n2, p + p2, {**kd, **kd2}) for at, p, kd in parts if l[2] == at for n2, p2, kd2 in visit(at, at + 1)
                         if not set(p) & set(p2)]                     # a primitive hangs in the tree once
                need(len(parts) <= 4096, 'node tree: too many partial readings to check')
            yield from parts
    for nxt, prims, kinds in visit(0, 1):
        if nxt == n and sorted(prims) == list(range(n_prims)):
            sols.append(kinds)
            if len(sols) > 1:
                break
    need(len(sols) == 1, 'node tree has %d consistent readings (need exactly 1)' % len(sols))
    return [sols[0][k] for k in range(n)]


# ---- decode -------------------------------------------------------------------------------------------------------
def decode_mesh(h, strict=True, tile=None):
    """one Havok tag file with root 0x207 -> dict with every field named. tile = tile index, for the tile_key and bounds checks"""
    h = bytes(h)
    D, size = havok_parts(h)
    b = h[D:]
    need(size >= ROOT, 'too small for the root')
    need(b[:0x18] == bytes(0x18) and b[0x20:0x30] == bytes(0x10) and b[0x90:0xA0] == bytes(0x10), 'non-zero reserved root bytes')
    stype, sflags, keybits = struct.unpack_from('<HHI', b, 0x18)
    need(stype == 0x207, 'the root is 0x%x, not a compressed mesh (0x207)' % stype)
    need(sflags == 0x4000, 'shape flags 0x%x never seen' % sflags)
    tile_key, c34, c38, c3c = struct.unpack_from('<4I', b, 0x30)
    need((c34, c38, c3c) == (0x80000000, 0xFFFFFFFF, 0), 'root constants +0x34..+0x3C differ')
    need(struct.unpack_from('<8f', b, 0x40) == (512.0, 512.0, 512.0, 0.0, 1 / 512, 1 / 512, 1 / 512, 0.0), 'vertex scale is not 512')
    r_off, n_runs = i32(b, 0x60), u32(b, 0x64)
    t_off, n_tree, t74, t78, t7c, t80, t84 = struct.unpack_from('<qIIIIII', b, 0x68)
    need((t74, t78, t7c, t80, t84) == (0, 1, 0, 0, 1), 'root constants +0x74..+0x84 differ')
    s_off, n_secs = i32(b, 0x88), u32(b, 0x8C)
    need(n_secs > 0 and keybits == (n_secs - 1).bit_length() + 9, 'shape_key_bits %d does not fit %d sections' % (keybits, n_secs))
    if tile is not None:
        need(tile_key == 2 * (tile + 1), 'tile_key %d is not 2 * (tile %d + 1)' % (tile_key, tile))
    need(r_off == 0x40 and n_runs >= 2, 'runs are not at +0xA0')
    runs = [list(struct.unpack_from('<2I', b, ROOT + 8 * i)) for i in range(n_runs)]
    tree_at = a16(ROOT + 8 * n_runs)
    need(0x68 + t_off == tree_at, 'top tree is not right after the runs')
    tree = []
    for k in range(n_tree):
        o = tree_at + TREE_NODE * k
        x = [list(struct.unpack_from('<4f', b, o + 16 * i)) for i in range(6)]
        w = struct.unpack_from('<4I4xBBHII', b, o + 0x60)
        need(b[o + 0x70:o + 0x74] == bytes(4) and w[6] == 0, 'top tree node %d: reserved bytes' % k)
        tree.append({'min_x': x[0], 'max_x': x[1], 'min_y': x[2], 'max_y': x[3], 'min_z': x[4], 'max_z': x[5],
                     'children': list(w[:4]), 'is_leaf': w[4], 'height': w[5], 'parent': w[7], 'below': w[8]})
    secs_at = tree_at + TREE_NODE * n_tree
    need(0x88 + s_off == secs_at, 'sections are not right after the top tree')
    sections, arrays = [], []
    for s in range(n_secs):
        o = secs_at + SECTION * s
        arr = [(o + 8 * i + i32(b, o + 8 * i), u32(b, o + 8 * i + 4)) for i in range(4)]
        org = list(struct.unpack_from('<3i', b, o + 0x20))
        code = list(struct.unpack_from('<3hH', b, o + 0x38))
        need(code[3] == 0, 'section %d: reserved u16 at +0x3E is %d' % (s, code[3]))
        arrays.append(arr)
        sections.append({'origin': org, 'node_scale': list(struct.unpack_from('<3f', b, o + 0x2C)), 'node_frame_code': code[:3]})
    # every array where the layout rule says, gaps zero
    cur = secs_at + SECTION * n_secs
    unit = (NODE, 4, 1, 1)
    last = n_secs - 1
    for p0 in range(0, n_secs, PAGE):
        for m in range(4):
            for s in range(p0, min(p0 + PAGE, n_secs)):
                at, n = arrays[s][m]
                need(n > 0 and at == a16(cur), 'section %d array %d is not where the layout says' % (s, m))
                need(b[cur:at] == bytes(at - cur), 'non-zero padding before section %d array %d' % (s, m))
                cur = at + n * unit[m]
    need(a16(cur) == size and b[cur:] == bytes(size - cur), 'the data does not end where the layout ends')
    # contents
    for s, sec in enumerate(sections):
        (a0, n0), (a1, n1), (a2, n2), (a3, n3) = arrays[s]
        floats = sec['origin'] == [FLOAT_ORIGIN] * 3
        stride = 12 if floats else 6
        tail = 2 if s == last and not floats else 0          # float vertices are 4-aligned already (small tiles of the BO7 MP maps)
        need(n2 % stride == tail % stride and (n2 - tail) % stride == 0 and n2 > tail, 'section %d: vertex bytes %d' % (s, n2))
        if tail:
            need(b[a2 + n2 - tail:a2 + n2] == bytes(tail), 'last section: the 2 tail bytes are not zero')
        nv = (n2 - tail) // stride
        sec['vertex_format'] = 'f32' if floats else 'u16'
        sec['vertices'] = [list(struct.unpack_from('<3f' if floats else '<3H', b, a2 + stride * i)) for i in range(nv)]
        prims = [list(b[a1 + 4 * i:a1 + 4 * i + 4]) for i in range(n1)]
        need(n1 <= 256, 'section %d: more than 256 primitives' % s)
        for p in prims:
            need(max(p) < nv, 'section %d: a primitive names a missing vertex' % s)
            need(len(set(p[:3])) == 3, 'section %d: a degenerate triangle' % s)
        sec['primitives'] = prims
        need(n3 == (2 * n1 + 7) // 8, 'section %d: flag bytes %d for %d primitives' % (s, n3, n1))
        bits = int.from_bytes(b[a3:a3 + n3], 'little')
        need(bits >> (2 * n1) == 0, 'section %d: flag bits past the last primitive' % s)
        flags = [(bits >> (2 * i)) & 3 for i in range(n1)]
        need(all(f < 2 for f, p in zip(flags, prims) if p[2] == p[3]), 'section %d: triangle 1 flag on a triangle' % s)
        sec['triangle_flags'] = flags
        raw = [b[a0 + NODE * k:a0 + NODE * k + NODE] for k in range(n0)]
        used = [lanes(x) for x in raw]
        kinds = solve_tree([u for u, _ in used], n1)
        sec['nodes'] = [{'leaf': kinds[k] == 'leaf', 'lanes': [{'min': list(l[0]), 'max': list(l[1]), 'child': l[2]} for l in u],
                         'spare_children': un} for k, (u, un) in enumerate(used)]
    out = {'format': 'bo7_collisiontile_mesh', 'shape_flags': sflags, 'shape_key_bits': keybits, 'tile_key': tile_key,
           'runs': runs, 'top_tree': tree, 'sections': sections}
    if strict:
        check_mesh(out, tile)
    return out


def section_vertices(sec):
    """metres"""
    if sec['vertex_format'] == 'f32':
        return [list(v) for v in sec['vertices']]
    o = sec['origin']
    return [[(o[j] + v[j]) / 512 for j in range(3)] for v in sec['vertices']]


def tree_leaves(tree):
    """{section: (lo, hi)} from the top tree, checking every section is named once"""
    out = {}

    def go(k, parent, depth):
        need(depth < 64 and k < len(tree), 'top tree loops')
        n = tree[k]
        need(n['parent'] == parent, 'top tree node %d: wrong parent' % k)
        for i in range(4):
            if n['min_x'][i] > n['max_x'][i]:
                continue
            box = ([n['min_x'][i], n['min_y'][i], n['min_z'][i]], [n['max_x'][i], n['max_y'][i], n['max_z'][i]])
            if n['is_leaf']:
                need(n['children'][i] not in out, 'section %d named twice' % n['children'][i])
                out[n['children'][i]] = box
            else:
                go(n['children'][i], k, depth + 1)
    need(len(tree) >= 2 and tree[0]['children'] == [0] * 4 and tree[0]['min_x'] == [BIG] * 4, 'top tree node 0 is not the empty sentinel')
    go(1, 0, 0)
    return out


def check_mesh(m, tile=None):
    """the PROVEN rules that tie the parts together, plus geometry sanity"""
    secs, runs = m['sections'], m['runs']
    n = len(secs)
    keys = [k for k, _ in runs]
    need(keys[0] == 0 and all(x < y for x, y in zip(keys, keys[1:])) and all(k % 2 == 0 for k in keys), 'runs keys are not 0.., ascending, even')
    need(runs[-1] == [(n << 9) + 0x1FE, 0xFFFF], 'runs terminator is not ((sections<<9)+0x1FE, 0xFFFF)')
    for k, _ in runs[:-1]:
        need(k >> 9 < n and (k >> 1) & 0xFF < len(secs[k >> 9]['primitives']), 'run key 0x%x names no primitive' % k)
    boxes = tree_leaves(m['top_tree'])
    need(sorted(boxes) == list(range(n)), 'top tree does not name every section once')
    for s, sec in enumerate(secs):
        V = section_vertices(sec)
        lo, hi = boxes[s]
        for j in range(3):
            vs = [v[j] for v in V]
            need(abs(min(vs) - lo[j]) <= 0.01 and abs(max(vs) - hi[j]) <= 0.01, 'section %d: vertices do not fill its top-tree box' % s)
        if tile is not None:
            x0, y0 = (tile % WIDE - WIDE // 2) * TILE, (tile // WIDE - WIDE // 2) * TILE
            for v in V:
                need(x0 <= v[0] * UNIT <= x0 + TILE and y0 <= v[1] * UNIT <= y0 + TILE, 'section %d: a vertex outside tile %d' % (s, tile))


# ---- rebuild (round trip of a decoded dict only) --------------------------------------------------------------------
def rebuild_mesh(m):
    """bytes from a decode_mesh() dict. Only re-serialises what was read; it is not an authoring path (see writer_status)."""
    need(m.get('format') == 'bo7_collisiontile_mesh', 'not a decode_mesh() dict')
    secs, runs, tree = m['sections'], m['runs'], m['top_tree']
    n = len(secs)
    tree_at = a16(ROOT + 8 * len(runs))
    secs_at = tree_at + TREE_NODE * len(tree)
    blobs = []
    for s, sec in enumerate(secs):
        nodes = b''
        for nd in sec['nodes']:
            L = nd['lanes'] + [{'min': [255] * 3, 'max': [0] * 3, 'child': c} for c in nd['spare_children']]
            need(len(L) == 4, 'a node needs 4 lanes')
            nodes += bytes([l['min'][0] for l in L] + [l['max'][0] for l in L] + [l['min'][1] for l in L] + [l['max'][1] for l in L] +
                           [l['min'][2] for l in L] + [l['max'][2] for l in L] + [l['child'] for l in L])
        prims = bytes(x for p in sec['primitives'] for x in p)
        fmt = '<3f' if sec['vertex_format'] == 'f32' else '<3H'
        verts = b''.join(struct.pack(fmt, *v) for v in sec['vertices']) + (bytes(2) if s == n - 1 and sec['vertex_format'] != 'f32' else b'')
        bits = sum(f << (2 * i) for i, f in enumerate(sec['triangle_flags']))
        flags = bits.to_bytes((2 * len(sec['primitives']) + 7) // 8, 'little')
        blobs.append((nodes, prims, verts, flags))
    place = [[0] * 4 for _ in range(n)]
    cur = secs_at + SECTION * n
    for p0 in range(0, n, PAGE):
        for k in range(4):
            for s in range(p0, min(p0 + PAGE, n)):
                cur = a16(cur)
                place[s][k] = cur
                cur += len(blobs[s][k])
    o = bytearray(a16(cur))
    struct.pack_into('<HHI', o, 0x18, 0x207, m['shape_flags'], m['shape_key_bits'])
    struct.pack_into('<4I8f', o, 0x30, m['tile_key'], 0x80000000, 0xFFFFFFFF, 0, 512.0, 512.0, 512.0, 0.0, 1 / 512, 1 / 512, 1 / 512, 0.0)
    struct.pack_into('<iIqIIIIIIiI', o, 0x60, 0x40, len(runs), tree_at - 0x68, len(tree), 0, 1, 0, 0, 1, secs_at - 0x88, n)
    for i, r in enumerate(runs):
        struct.pack_into('<2I', o, ROOT + 8 * i, *r)
    for k, t in enumerate(tree):
        a = tree_at + TREE_NODE * k
        struct.pack_into('<24f', o, a, *[x for c in 'xyz' for p in ('min_', 'max_') for x in t[p + c]])
        struct.pack_into('<4I4xBBHII', o, a + 0x60, *t['children'], t['is_leaf'], t['height'], 0, t['parent'], t['below'])
    for s, sec in enumerate(secs):
        a = secs_at + SECTION * s
        for k in range(4):
            struct.pack_into('<iI', o, a + 8 * k, place[s][k] - (a + 8 * k), len(blobs[s][k]) // (NODE, 4, 1, 1)[k])
            o[place[s][k]:place[s][k] + len(blobs[s][k])] = blobs[s][k]
        struct.pack_into('<3i3f3hH', o, a + 0x20, *sec['origin'], *sec['node_scale'], *sec['node_frame_code'], 0)
    return havok_wrap(bytes(o))


# ---- whole tile ---------------------------------------------------------------------------------------------------
def decode_tile(t, strict=True):
    """0x80 header + wrapper block + mesh file + compound file -> dict; every byte is accounted for"""
    t = bytes(t)
    need(len(t) >= HEADER, 'shorter than the tile header')
    name, p08, ha, hb, build, p28, p30, tile, tile2 = struct.unpack_from('<QQQQQQQII', t, 0)
    cx, cy, h48, mesh_size, comp_size, order = struct.unpack_from('<2fIIII', t, 0x40)
    rowcol, h7c = struct.unpack_from('<II', t, 0x78)
    need(t[0x58:0x78] == bytes(0x20) and h48 == 0 and h7c == 0, 'non-zero reserved header bytes')
    need(p08 in (0, HERE) and p28 in (0, HERE) and p30 in (0, HERE), 'header pointers are not 0 / follows-here')
    need(tile == tile2 and tile < WIDE * WIDE and rowcol == (tile // WIDE) << 8 | tile % WIDE, 'tile index fields disagree')
    need((cx, cy) == (((tile % WIDE) - WIDE // 2) * TILE + TILE / 2, ((tile // WIDE) - WIDE // 2) * TILE + TILE / 2), 'tile centre disagrees with the tile index')
    need((mesh_size > 0) == (p28 == HERE), 'mesh pointer and size disagree')
    need((comp_size > 0) == (p30 == HERE), 'compound pointer and size disagree')
    mesh_at = len(t) - comp_size - mesh_size
    need(mesh_at >= HEADER and (mesh_at > HEADER) == (p08 == HERE), 'wrapper block pointer and mesh position disagree')
    mesh = decode_mesh(t[mesh_at:mesh_at + mesh_size], strict, tile) if mesh_size else None
    comp = t[mesh_at + mesh_size:]
    compound = None
    if comp:
        need(comp[4:8] == b'TAG0' and struct.unpack('>I', comp[:4])[0] == len(comp), 'the compound part is not one Havok file')
        need(struct.unpack_from('<H', comp, 0x38)[0] == 0x209, 'the part after the mesh is not a compound (0x209)')
        # 2026-12-18 subq_savant: the compound is an SDKV+DATA tagfile like the root; decode it with
        # the project's donor reflection (bo7_havok_reflection_20240200.json, same route as the
        # collisiontile root test). A compound that cannot be parsed stays as raw hex (fail-closed).
        try:
            import bo7_havok_tag0 as HK
            compound = HK.parse_external(comp, _donor())
        except Exception:  # noqa: BLE001 - unreadable compound is kept raw, never guessed
            compound = None
    return {'format': 'bo7_collisiontile_mesh_tile', 'name_hash': name, 'content_hash_a': ha, 'content_hash_b': hb, 'build_hash': build,
            'tile': tile, 'order_in_map': order, 'mesh': mesh,
            'wrapper_block_unknown_hex': t[HEADER:mesh_at].hex(),
            **({'compound': compound} if compound is not None else {'compound_unknown_hex': comp.hex()})}


def rebuild_tile(d):
    need(d.get('format') == 'bo7_collisiontile_mesh_tile', 'not a decode_tile() dict')
    mesh = rebuild_mesh(d['mesh']) if d.get('mesh') else b''
    pre = bytes.fromhex(d['wrapper_block_unknown_hex'])
    if d.get('compound') is not None:
        import bo7_havok_tag0 as HK
        comp = HK.build_external(d['compound'], _donor())
    else:
        comp = bytes.fromhex(d['compound_unknown_hex'])
    tile = d['tile']
    head = struct.pack('<QQQQQQQII2fIIII', d['name_hash'], HERE if pre else 0, d['content_hash_a'], d['content_hash_b'], d['build_hash'],
                       HERE if mesh else 0, HERE if comp else 0, tile, tile, ((tile % WIDE) - WIDE // 2) * TILE + TILE / 2, ((tile // WIDE) - WIDE // 2) * TILE + TILE / 2,
                       0, len(mesh), len(comp), d['order_in_map'])
    head += bytes(0x78 - len(head)) + struct.pack('<II', (tile // WIDE) << 8 | tile % WIDE, 0)
    return head + pre + mesh + comp


# ---- geometry -----------------------------------------------------------------------------------------------------
def triangles(m):
    """yield (shape_key, run_value, flag, ((x,y,z) x3)) in BO7 units; quads split as (a,b,c) + (a,c,d) (INFERRED)"""
    runs, r = m['runs'], 0
    for s, sec in enumerate(m['sections']):
        V = [[x * UNIT for x in v] for v in section_vertices(sec)]
        for p, (a, b, c, d) in enumerate(sec['primitives']):
            for k, tri in enumerate(((a, b, c), (a, c, d))):
                if k and c == d:
                    continue
                key = s << 9 | p << 1 | k
                while r + 1 < len(runs) and runs[r + 1][0] <= key:
                    r += 1
                yield key, runs[r][1], (sec['triangle_flags'][p] >> k) & 1, tuple(tuple(V[i]) for i in tri)


def summary(m):
    secs = m['sections']
    prims = [p for s in secs for p in s['primitives']]
    quads = sum(p[2] != p[3] for p in prims)
    return {'sections': len(secs), 'nodes': sum(len(s['nodes']) for s in secs), 'primitives': len(prims), 'quads': quads,
            'triangles': len(prims) + quads, 'vertices': sum(len(s['vertices']) for s in secs), 'runs': len(m['runs']) - 1,
            'run_values': len({v for _, v in m['runs'][:-1]}), 'float_vertex_sections': sum(s['vertex_format'] == 'f32' for s in secs)}


def writer_status():
    return {'status': STATUS, 'level': 'read_only_roundtrip', 'can_author': False, 'fields': [dict(zip(('field', 'label', 'note'), f)) for f in FIELDS],
            'blockers': list(WRITER_BLOCKERS)}


def write_new_mesh(*_a, **_k):
    raise NotImplementedError('collisiontile mesh authoring is refused: ' + '; '.join(WRITER_BLOCKERS))


# ---- stock samples ------------------------------------------------------------------------------------------------
DEC = r'E:\zm_bo7_custom_ff\_newmap\dec'
MAPS = ('zm_sat_ruby', 'zm_sat_hornet', 'zm_sat_scarab')


def stock_tiles(maps=MAPS):
    """yield (name, bytes) for every stock collisiontile that holds a 0x207 mesh, read from the unpacked zones"""
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import bo7_map_inspect as M
    for m in maps:
        p = os.path.join(DEC, m + '.ff.dec')
        if not os.path.isfile(p):
            continue
        z = M.Zone(M.unpack(p))
        for a in z.of('collisiontile'):
            b = z.b[a['offset']:a['offset'] + a['size']]
            if len(b) > HEADER and struct.unpack_from('<Q', b, 0x28)[0] == HERE and struct.unpack_from('<I', b, 0x4C)[0]:
                yield '%s_%d' % (m, a['i']), b


def main(argv=None):
    a = list(sys.argv[1:] if argv is None else argv)
    if not a:
        print(__doc__)
        return 2
    if a[0] == 'writer-status':
        print(json.dumps(writer_status(), indent=1))
        return 0
    if a[0] == 'summary' and len(a) == 2:
        d = decode_tile(open(a[1], 'rb').read())
        print(json.dumps(summary(d['mesh']), indent=1))
        return 0
    if a[0] == 'obj' and len(a) == 3:
        d = decode_tile(open(a[1], 'rb').read())
        with open(a[2], 'w') as f:
            n = 0
            for _, _, _, tri in triangles(d['mesh']):
                for v in tri:
                    f.write('v %.4f %.4f %.4f\n' % v)
                f.write('f %d %d %d\n' % (n + 1, n + 2, n + 3))
                n += 3
        print('wrote %d triangles' % (n // 3))
        return 0
    if a[0] == 'verify':
        n = bad = 0
        for name, b in stock_tiles():
            n += 1
            try:
                d = decode_tile(b)
                same = rebuild_tile(json.loads(json.dumps(d))) == b
                s = summary(d['mesh'])
                print('%s %-22s %s sections %5d triangles %7d' % ('PASS' if same else 'FAIL', name, 'same bytes' if same else 'DIFFERENT', s['sections'], s['triangles']))
                bad += not same
            except (MeshError, NotImplementedError) as e:
                bad += 1
                print('FAIL %-22s %s' % (name, e))
        print('%d of %d mesh tiles decode, pass every check and come back byte for byte' % (n - bad, n))
        return 0 if n and not bad else 1
    print(__doc__)
    return 2


if __name__ == '__main__':
    sys.exit(main())
