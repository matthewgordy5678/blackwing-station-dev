"""Correlate opaque BO7 meshlet header bytes with decoded stock geometry.

Read-only offline research tool. It does not write model/zone/XSub data or load
anything in game. The first 19 bytes in each 32-byte meshlet table remain
opaque; this report exposes candidate relationships without naming fields.

Example:
  py -3 tools/re/meshlet_header_probe.py data/re/donor_fieldmap_firefly.json \
      --mesh sat_zm_gate_frame_metal_02_relic=D:/scratch/gate.bin \
      --mesh sat_zm_mechanic_garage_pap=D:/scratch/garage.bin --out D:/scratch/probe.json
"""
from __future__ import annotations

import argparse
import json
import math
import struct
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from xsurface_fieldmap import delta_faces, qtangent_normal, unpack21


def _normalize(v):
    n = math.sqrt(sum(x * x for x in v))
    return tuple(x / n for x in v) if n > 1e-20 else (0.0, 0.0, 0.0)


def _cross(a, b):
    return (a[1] * b[2] - a[2] * b[1],
            a[2] * b[0] - a[0] * b[2],
            a[0] * b[1] - a[1] * b[0])


def _sub(a, b):
    return tuple(x - y for x, y in zip(a, b))


def _dot(a, b):
    return sum(x * y for x, y in zip(a, b))


def _meshlet_rows(raw, surface):
    v_count = surface['verts']
    f_count = surface['faces']
    table_count = surface['tables']
    offsets = surface['offsets']
    if table_count <= 0 or table_count > f_count:
        raise ValueError('Invalid meshlet table count')
    scale = surface['scale'] if surface['scale'] != -1.0 else max(surface['half'])
    mid = surface['mid'] if surface['scale'] == -1.0 else (0.0, 0.0, 0.0)
    positions = []
    normals = []
    for i in range(v_count):
        packed = struct.unpack_from('<Q', raw, offsets[0] + i * 8)[0]
        positions.append(tuple(unpack21(packed, scale, mid)))
        tf = struct.unpack_from('<I', raw, offsets[2] + i * 4)[0]
        normals.append(tuple(qtangent_normal(tf)))

    rows = []
    faces_seen = 0
    for mi in range(table_count):
        at = offsets[4] + mi * 32
        table = raw[at:at + 32]
        if len(table) != 32:
            raise ValueError(f'Truncated meshlet table {mi}')
        nfaces = table[19] + 1
        if faces_seen + nfaces > f_count:
            raise ValueError(f'Meshlet {mi} face count exceeds XSurface total')
        faces = delta_faces(raw, at, 1, offsets[5], offsets[3], nfaces)
        vertices = sorted({v for tri in faces for v in tri})
        if any(v >= v_count for v in vertices):
            raise ValueError(f'Meshlet {mi} references a vertex outside the surface')
        points = [positions[v] for v in vertices]
        lo = tuple(min(p[k] for p in points) for k in range(3))
        hi = tuple(max(p[k] for p in points) for k in range(3))
        center = tuple((lo[k] + hi[k]) * 0.5 for k in range(3))
        half = tuple((hi[k] - lo[k]) * 0.5 for k in range(3))
        radius = max((math.sqrt(sum((p[k] - center[k]) ** 2 for k in range(3))) for p in points), default=0.0)

        face_normals = []
        for a, b, c in faces:
            n = _normalize(_cross(_sub(positions[b], positions[a]), _sub(positions[c], positions[a])))
            if _dot(n, n) > 0:
                face_normals.append(n)
        cone_axis = _normalize(tuple(sum(n[k] for n in face_normals) for k in range(3)))
        cone_min_dot = min((_dot(cone_axis, n) for n in face_normals), default=0.0)
        source_normals = [normals[v] for v in vertices]
        source_avg_normal = _normalize(tuple(sum(n[k] for n in source_normals) for k in range(3)))

        rows.append({
            'meshlet': mi,
            'header_bytes_hex': table[:19].hex(),
            'header_u8': list(table[:19]),
            'header_u16_le': list(struct.unpack_from('<9H', table, 0)) + [table[18]],
            'header_u32_le': list(struct.unpack_from('<4I', table, 0)) + [int.from_bytes(table[16:19], 'little')],
            'face_count': nfaces,
            'first_index_run_entry': int.from_bytes(table[20:23], 'little'),
            'corner_width_bits': table[23].bit_length(),
            'corner_data_offset': struct.unpack_from('<I', table, 24)[0],
            'corner_encoding_flag': table[28],
            'vertex_count': len(vertices),
            'bounds': {'min': lo, 'max': hi, 'center': center, 'half': half, 'sphere_radius_about_aabb_center': radius},
            'geometric_face_cone': {'axis': cone_axis, 'minimum_axis_dot': cone_min_dot},
            'average_packed_vertex_normal': source_avg_normal,
        })
        faces_seen += nfaces
    if faces_seen != f_count:
        raise ValueError(f'Meshlet tables describe {faces_seen} faces, XSurface says {f_count}')
    return rows


def build(donor_json: Path, mesh_inputs: list[str]):
    donors = json.loads(donor_json.read_text(encoding='utf-8'))
    if not isinstance(donors, list):
        raise ValueError('Expected donor_fieldmap JSON list')
    inputs = {}
    for spec in mesh_inputs:
        if '=' not in spec:
            raise ValueError('--mesh must be MODEL_NAME=PATH')
        name, path = spec.split('=', 1)
        if name in inputs:
            raise ValueError(f'Duplicate model input: {name}')
        inputs[name] = Path(path).resolve(strict=True)
    index = {row.get('model'): row for row in donors}
    missing = sorted(set(inputs) - set(index))
    if missing:
        raise ValueError('Models absent from donor JSON: ' + ', '.join(missing))

    models = []
    for name, path in inputs.items():
        donor = index[name]
        if len(donor.get('first', [])) != 1:
            raise ValueError(f'{name}: expected exactly one field-map surface record')
        surface = donor['first'][0]['surface']
        raw = path.read_bytes()
        if len(raw) != donor['stream']['size']:
            raise ValueError(f'{name}: extracted stream size disagrees with donor record')
        rows = _meshlet_rows(raw, surface)
        models.append({
            'model': name,
            'stream_file': str(path),
            'stream_bytes': len(raw),
            'surface': {'vertices': surface['verts'], 'faces': surface['faces'], 'meshlets': surface['tables'],
                        'bounds_mid': surface['mid'], 'bounds_half': surface['half'], 'scale': surface['scale'],
                        'offsets': surface['offsets']},
            'meshlets': rows,
        })
    return {
        'schema': 'blackwing_bo7_meshlet_header_probe/1',
        'status': 'offline_correlations_only_header_fields_undecoded',
        'source': str(donor_json.resolve()),
        'models': models,
        'interpretation': 'Raw header bytes are preserved beside decoded meshlet geometry. Numeric views are candidate encodings only; this report does not assign native field meanings.',
        'limitations': ['Uses saved donor field-map metadata and locally extracted stock XSUB buffers.',
                       'Does not read game memory, write a BO7 package, or load models in game.'],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('donor_json', type=Path, help='saved donor_fieldmap JSON')
    parser.add_argument('--mesh', action='append', default=[], metavar='MODEL=PATH', required=True,
                        help='extracted raw mesh stream; repeat for each donor model')
    parser.add_argument('--out', type=Path, required=True, help='new JSON report; will not overwrite')
    args = parser.parse_args()
    try:
        result = build(args.donor_json.resolve(strict=True), args.mesh)
        if args.out.exists():
            raise FileExistsError(f'Refusing to overwrite {args.out}')
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps(result, indent=2) + '\n', encoding='utf-8')
    except (OSError, ValueError, KeyError, IndexError, struct.error) as exc:
        parser.exit(2, f'Cannot analyze meshlet headers: {exc}\n')
    print(f"Wrote offline header/geometry correlations for {len(result['models'])} model(s): {args.out.resolve()}")
    print('Header bytes remain unnamed; this report is not a BO7 model or package.')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
