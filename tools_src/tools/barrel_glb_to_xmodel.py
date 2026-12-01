#!/usr/bin/env python3
"""Barrel GLB (harvest_barrel_handoff.zip) -> Black Ops III .xmodel_export, for the BO7 model-loading investigation.

Reads the handoff bundle straight from the zip (no extraction, the game's folders are not touched) and writes one
.xmodel_export in BO3/BO7 inches, Z up, Y forward, plus one <texture>_c.png per material into an output folder.

Usage: python barrel_glb_to_xmodel.py <handoff.zip> <out_dir> [--name wb_harvest_barrel]
"""
import json
import os
import struct
import sys
import zipfile

M_TO_IN = 39.37          # glTF is metres; the source OBJ/manifest is inches
GLB_MAGIC = 0x46546C67
CHUNK_JSON = 0x4E4F534A
CHUNK_BIN = 0x004E4942
COMP = {5120: ('b', 1), 5121: ('B', 1), 5122: ('h', 2), 5123: ('H', 2), 5125: ('I', 4), 5126: ('f', 4)}
NCOMP = {'SCALAR': 1, 'VEC2': 2, 'VEC3': 3, 'VEC4': 4}


def read_glb(blob):
    magic, ver, length = struct.unpack_from('<III', blob, 0)
    if magic != GLB_MAGIC or ver != 2:
        raise SystemExit('not a glTF 2.0 binary: magic %#x ver %d' % (magic, ver))
    off, js, binc = 12, None, None
    while off < length:
        clen, ctype = struct.unpack_from('<II', blob, off)
        body = blob[off + 8:off + 8 + clen]
        if ctype == CHUNK_JSON:
            js = json.loads(body.decode('utf-8'))
        elif ctype == CHUNK_BIN:
            binc = body
        off += 8 + clen
    if js is None:
        raise SystemExit('no JSON chunk')
    return js, binc


def accessor(js, binc, idx):
    a = js['accessors'][idx]
    n = NCOMP[a['type']]
    fmt, size = COMP[a['componentType']]
    bv = js['bufferViews'][a['bufferView']]
    base = bv.get('byteOffset', 0) + a.get('byteOffset', 0)
    stride = bv.get('byteStride') or n * size
    out = []
    for i in range(a['count']):
        vals = struct.unpack_from('<%d%s' % (n, fmt), binc, base + i * stride)
        out.append(vals[0] if n == 1 else vals)
    return out


def main():
    args = [a for a in sys.argv[1:] if not a.startswith('--')]
    name = 'wb_harvest_barrel'
    for a in sys.argv[1:]:
        if a.startswith('--name'):
            name = a.split('=', 1)[1]
    src, out_dir = args[0], args[1]
    z = zipfile.ZipFile(src)
    glb_name = [n for n in z.namelist() if n.lower().endswith('.glb')][0]
    js, binc = read_glb(z.read(glb_name))

    # material index -> (BO3 material name, texture png written)
    mat_names, images = [], []
    for i, mat in enumerate(js.get('materials', [])):
        mname = mat.get('name') or ('material_%d' % i)
        tex = mat.get('pbrMetallicRoughness', {}).get('baseColorTexture', {}).get('index')
        png = None
        if tex is not None:
            img = js['images'][js['textures'][tex]['source']]
            view = js['bufferViews'][img['bufferView']]
            png = img.get('name') or ('%s_c.png' % mname)
            data = binc[view.get('byteOffset', 0):view.get('byteOffset', 0) + view['byteLength']]
            os.makedirs(out_dir, exist_ok=True)
            with open(os.path.join(out_dir, png), 'wb') as fh:
                fh.write(data)
            images.append(png)
        mat_names.append((mname, png))

    # merge every primitive into one vertex list; glTF is Y up, BO3 wants Z up
    verts, faces = [], []
    for mesh in js['meshes']:
        for prim in mesh['primitives']:
            attrs = prim['attributes']
            pos = accessor(js, binc, attrs['POSITION'])
            nrm = accessor(js, binc, attrs['NORMAL']) if 'NORMAL' in attrs else [(0.0, 1.0, 0.0)] * len(pos)
            uv = accessor(js, binc, attrs['TEXCOORD_0']) if 'TEXCOORD_0' in attrs else [(0.0, 0.0)] * len(pos)
            ind = accessor(js, binc, prim['indices']) if 'indices' in prim else list(range(len(pos)))
            mi = prim.get('material', 0)
            base = len(verts)
            for p, n, t in zip(pos, nrm, uv):
                # metres, Y up -> inches, Z up. The handoff GLB is the source OBJ with (x, y, z) -> (x, -z, y) and the
                # V coordinate flipped (checked triangle by triangle against source/*.obj), so this is its exact inverse.
                verts.append(((p[0] * M_TO_IN, -p[2] * M_TO_IN, p[1] * M_TO_IN),
                              (n[0], -n[2], n[1]), (t[0], 1.0 - t[1])))
            for k in range(0, len(ind) - 2, 3):
                a, b, c = base + ind[k], base + ind[k + 1], base + ind[k + 2]
                if a == b or b == c or a == c:
                    continue
                pa, pb, pc = verts[a][0], verts[b][0], verts[c][0]
                u = [pb[j] - pa[j] for j in range(3)]
                w = [pc[j] - pa[j] for j in range(3)]
                cr = (u[1] * w[2] - u[2] * w[1], u[2] * w[0] - u[0] * w[2], u[0] * w[1] - u[1] * w[0])
                nn = [verts[a][1][j] + verts[b][1][j] + verts[c][1][j] for j in range(3)]
                faces.append((mi, (a, b, c) if sum(cr[j] * nn[j] for j in range(3)) >= 0 else (a, c, b)))

    lines = ['// %s: Black Ops 3 xmodel_export from the Harvest barrel GLB (harvest_barrel_handoff.zip)' % name,
             'MODEL', 'VERSION 6', '', 'NUMBONES 1', 'BONE 0 -1 "tag_origin"', '',
             'BONE 0', 'OFFSET 0.000000, 0.000000, 0.000000', 'SCALE 1.000000, 1.000000, 1.000000',
             'X 1.000000, 0.000000, 0.000000', 'Y 0.000000, 1.000000, 0.000000', 'Z 0.000000, 0.000000, 1.000000',
             '', 'NUMVERTS %d' % len(verts)]
    for i, (p, n, t) in enumerate(verts):
        lines += ['VERT %d' % i, 'OFFSET %.6f, %.6f, %.6f' % p, 'BONES 1', 'BONE 0 1.000000', '']
    lines.append('NUMFACES %d' % len(faces))
    for mi, tri in faces:
        lines.append('TRI 0 %d 0 0' % mi)
        for vid in tri:
            p, n, t = verts[vid]
            lines += ['VERT %d' % vid, 'NORMAL %.6f %.6f %.6f' % n, 'COLOR 1.000000 1.000000 1.000000 1.000000',
                      'UV 1 %.6f %.6f' % t]
    lines += ['', 'NUMOBJECTS 1', 'OBJECT 0 "%s"' % name, '', 'NUMMATERIALS %d' % len(mat_names)]
    for i, (mname, png) in enumerate(mat_names):
        lines += ['MATERIAL %d "%s" "Lambert" "%s"' % (i, mname, png or (mname + '_c.png')),
                  'COLOR 0.000000 0.000000 0.000000 1.000000', 'TRANSPARENCY 0.000000 0.000000 0.000000 1.000000',
                  'AMBIENTCOLOR 0.000000 0.000000 0.000000 1.000000', 'INCANDESCENCE 0.000000 0.000000 0.000000 1.000000',
                  'COEFFS 0.800000 0.000000', 'GLOW 0.000000 0', 'REFRACTIVE 6 1.000000',
                  'SPECULARCOLOR -1.000000 -1.000000 -1.000000 1.000000',
                  'REFLECTIVECOLOR -1.000000 -1.000000 -1.000000 1.000000', 'REFLECTIVE -1 -1.000000',
                  'BLINN -1.000000 -1.000000', 'PHONG -1.000000', '']
    os.makedirs(out_dir, exist_ok=True)
    path = os.path.join(out_dir, name + '.xmodel_export')
    with open(path, 'w', encoding='ascii', newline='\n') as fh:
        fh.write('\n'.join(lines))

    xs = [v[0][0] for v in verts]
    ys = [v[0][1] for v in verts]
    zs = [v[0][2] for v in verts]
    print('wrote %s' % path)
    print('  vertices %d, triangles %d, materials %d, textures %s' % (len(verts), len(faces), len(mat_names), ', '.join(images)))
    print('  bounds inches  X %.1f..%.1f  Y %.1f..%.1f  Z %.1f..%.1f' % (min(xs), max(xs), min(ys), max(ys), min(zs), max(zs)))


if __name__ == '__main__':
    main()
