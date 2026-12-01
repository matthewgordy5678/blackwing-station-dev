"""Harvest static-prop stream prototype. NOT a BO7 zone, package, or loader."""
import argparse
import hashlib
import json
import math
from pathlib import Path
import struct
import zipfile

from barrel_glb_to_xmodel import accessor, read_glb
from barrel_geometry_preflight import audit_surface

MASK = (1 << 21) - 1


def encode_positions(positions, mid, scale):
    words = []
    for p in positions:
        q = [round(((x - m) / scale + 1.0) * MASK / 2) for x, m in zip(p, mid)]
        if not all(0 <= x <= MASK for x in q):
            raise ValueError('Position outside declared bounds')
        words.append(struct.pack('<Q', q[0] | (q[1] << 21) | (q[2] << 42)))
    return b''.join(words)


def build(src, dst):
    with zipfile.ZipFile(src) as archive:
        names = [n for n in archive.namelist() if n.lower().endswith('.glb')]
        if len(names) != 1:
            raise ValueError('Expected exactly one GLB')
        glb = archive.read(names[0])
    doc, data = read_glb(glb)
    if (len(doc['meshes']) != 1 or len(doc['nodes']) != 1 or doc['nodes'][0].get('mesh') != 0
            or not set(doc['nodes'][0]) <= {'mesh', 'name'}):
        raise ValueError('Expected one untransformed static mesh')
    payloads = {}
    surfaces = []
    for i, prim in enumerate(doc['meshes'][0]['primitives']):
        attrs = prim['attributes']
        if prim.get('mode', 4) != 4 or 'targets' in prim:
            raise ValueError('Expected a triangle list with no morph targets')
        source_positions = accessor(doc, data, attrs['POSITION'])
        pos = [(x / .0254, -z / .0254, y / .0254) for x, y, z in source_positions]
        uv = [(u, 1-v) for u, v in accessor(doc, data, attrs['TEXCOORD_0'])]
        idx = accessor(doc, data, prim['indices'])
        if not 0 < len(pos) <= 65536 or len(pos) != len(uv) or not idx or len(idx) % 3:
            raise ValueError('Unsupported surface counts')
        if not all(isinstance(j, int) and 0 <= j < len(pos) for j in idx):
            raise ValueError('Invalid indices')
        if not all(math.isfinite(v) for row in pos + uv for v in row):
            raise ValueError('Non-finite geometry')
        geometry_preflight = audit_surface(source_positions, idx, 'NORMAL' in attrs)
        lo = [min(axis) for axis in zip(*pos)]
        hi = [max(axis) for axis in zip(*pos)]
        mid = [(a+b)/2 for a,b in zip(lo, hi)]
        scale = max(b-a for a,b in zip(lo, hi))/2
        if not scale:
            raise ValueError('Zero-sized surface')
        prefix = f'surface{i}'
        files = {kind: f'{prefix}.{suffix}' for kind, suffix in (
            ('positions', 'p21'), ('uv0', 'uv16'), ('triangle_list', 'tri16'), ('base_colour', 'png'))}
        payloads[files['positions']] = encode_positions(pos, mid, scale)
        payloads[files['uv0']] = b''.join(struct.pack('<ee', *pair) for pair in uv)
        payloads[files['triangle_list']] = struct.pack(f'<{len(idx)}H', *idx)
        mat = doc['materials'][prim['material']]
        tex = doc['textures'][mat['pbrMetallicRoughness']['baseColorTexture']['index']]
        image = doc['images'][tex['source']]
        view = doc['bufferViews'][image['bufferView']]
        off = view.get('byteOffset', 0)
        png = data[off:off+view['byteLength']]
        if view.get('buffer', 0) != 0 or image.get('mimeType') != 'image/png' or not png.startswith(b'\x89PNG\r\n\x1a\n'):
            raise ValueError('Expected embedded PNG base colour')
        payloads[files['base_colour']] = png
        surfaces.append(dict(material=mat['name'], source_image=image.get('name'), vertices=len(pos),
                             triangles=len(idx)//3, bounds=dict(lo=lo, hi=hi, mid=mid, scale=scale),
                             files=files, geometry_preflight=geometry_preflight))
    if len(surfaces) != 2:
        raise ValueError('This prototype expects the two-surface Harvest barrel')
    manifest = dict(format='blackwing_experimental_prop_streams', version=1, runtime='not_loadable_by_bo7',
                    source_glb_sha256=hashlib.sha256(glb).hexdigest(), units='inches; Z up; V=0 bottom',
                    missing_native_sections=['tangent frames', 'meshlet metadata and packed corners',
                                             'model/material/image objects', 'zone/stream package and supported loader'],
                    surfaces=surfaces, sha256={n:hashlib.sha256(b).hexdigest() for n,b in payloads.items()})
    dst.mkdir(parents=True, exist_ok=False)
    for name, blob in payloads.items():
        (dst / name).write_bytes(blob)
    (dst / 'manifest.json').write_text(json.dumps(manifest, indent=2)+'\n', encoding='utf-8')
    return manifest


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('handoff', type=Path)
    parser.add_argument('output', type=Path)
    args = parser.parse_args()
    print(json.dumps(build(args.handoff, args.output), indent=2))
