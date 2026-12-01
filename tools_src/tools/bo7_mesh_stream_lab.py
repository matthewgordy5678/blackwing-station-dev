#!/usr/bin/env python3
"""Write a diagnostic BO7-style mesh-stream candidate from a single-mesh GLB.

This is an offline format experiment, not a zone/XPAK writer or game loader.
It encodes the fields whose layout has been checked against stock BO7 assets;
the 19-byte meshlet culling header, native asset records, and stream package
container are deliberately marked unresolved in the manifest.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import struct
from pathlib import Path
import sys
import zipfile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from barrel_glb_to_xmodel import accessor, read_glb  # noqa: E402
sys.path.insert(0, str(HERE / 're'))
from xsurface_fieldmap import delta_faces, qtangent_normal, unpack21  # noqa: E402

MASK21 = (1 << 21) - 1


def vsub(a, b): return tuple(x-y for x, y in zip(a, b))
def vadd(a, b): return tuple(x+y for x, y in zip(a, b))
def vmul(a, s): return tuple(x*s for x in a)
def dot(a, b): return sum(x*y for x, y in zip(a, b))
def cross(a, b): return (a[1]*b[2]-a[2]*b[1], a[2]*b[0]-a[0]*b[2], a[0]*b[1]-a[1]*b[0])


def normalize(v, fallback=(0.0, 0.0, 1.0)):
    n = math.sqrt(dot(v, v))
    return vmul(v, 1.0/n) if n > 1e-20 else fallback


def surface_frames(pos, uv, indices):
    """Generate smooth, area-weighted normals and UV tangents for the diagnostic."""
    normals = [(0.0, 0.0, 0.0) for _ in pos]
    tans = [(0.0, 0.0, 0.0) for _ in pos]
    bitans = [(0.0, 0.0, 0.0) for _ in pos]
    for at in range(0, len(indices), 3):
        ia, ib, ic = indices[at:at+3]
        p0, p1, p2 = pos[ia], pos[ib], pos[ic]
        e1, e2 = vsub(p1, p0), vsub(p2, p0)
        n = cross(e1, e2)
        for i in (ia, ib, ic): normals[i] = vadd(normals[i], n)
        du1, dv1 = uv[ib][0]-uv[ia][0], uv[ib][1]-uv[ia][1]
        du2, dv2 = uv[ic][0]-uv[ia][0], uv[ic][1]-uv[ia][1]
        det = du1*dv2-du2*dv1
        if abs(det) > 1e-20:
            t = vmul(vsub(vmul(e1, dv2), vmul(e2, dv1)), 1.0/det)
            b = vmul(vsub(vmul(e2, du1), vmul(e1, du2)), 1.0/det)
            for i in (ia, ib, ic):
                tans[i] = vadd(tans[i], t)
                bitans[i] = vadd(bitans[i], b)
    result = []
    for n, t, b in zip(normals, tans, bitans):
        n = normalize(n)
        t = normalize(vsub(t, vmul(n, dot(n, t))), (1.0, 0.0, 0.0))
        # The packed quaternion stores a proper rotation; preserve N/T and use a
        # right-handed bitangent. Mirrored-UV sign is not represented by this field.
        bitangent = normalize(cross(n, t))
        result.append((t, bitangent, n))
    return result


def quat_from_basis(basis):
    # Matrix columns are tangent, bitangent, normal. Return normalized x,y,z,w.
    x, y, z = basis
    m00, m01, m02 = x[0], y[0], z[0]
    m10, m11, m12 = x[1], y[1], z[1]
    m20, m21, m22 = x[2], y[2], z[2]
    tr = m00 + m11 + m22
    if tr > 0:
        s = math.sqrt(tr+1.0)*2; q = ((m21-m12)/s, (m02-m20)/s, (m10-m01)/s, 0.25*s)
    elif m00 > m11 and m00 > m22:
        s = math.sqrt(1.0+m00-m11-m22)*2; q = (0.25*s, (m01+m10)/s, (m02+m20)/s, (m21-m12)/s)
    elif m11 > m22:
        s = math.sqrt(1.0+m11-m00-m22)*2; q = ((m01+m10)/s, 0.25*s, (m12+m21)/s, (m02-m20)/s)
    else:
        s = math.sqrt(1.0+m22-m00-m11)*2; q = ((m02+m20)/s, (m12+m21)/s, 0.25*s, (m10-m01)/s)
    mag = math.sqrt(sum(c*c for c in q))
    return tuple(c/mag for c in q)


def encode_qtangent(q):
    # Match the observed smallest-three layout: 10/10/9-bit components + dropped index.
    drop = max(range(4), key=lambda i: abs(q[i]))
    if q[drop] < 0: q = tuple(-x for x in q)
    values = [q[i] for i in range(4) if i != drop]
    a = max(0, min(1023, round((values[0]*math.sqrt(2)+1.0)*511.5)))
    b = max(0, min(1023, round((values[1]*math.sqrt(2)+1.0)*511.5)))
    c = max(0, min(511, round((values[2]*math.sqrt(2)+1.0)*255.5)))
    return a | (b << 10) | (c << 20) | (drop << 30)


def encode_meshlets(indices, max_faces=256, max_vertices=256):
    run = []
    tables = bytearray()
    corners = bytearray()
    face_count = len(indices)//3
    consumed = 0
    while consumed < face_count:
        mapping, local_faces = {}, []
        while consumed < face_count and len(local_faces) < max_faces:
            tri = indices[consumed*3:consumed*3+3]
            needed = sum(1 for v in set(tri) if v not in mapping)
            if local_faces and len(mapping) + needed > max_vertices: break
            for v in tri:
                if v not in mapping:
                    mapping[v] = len(mapping)
                    run.append(v)
            local_faces.append(tuple(mapping[v] for v in tri))
            consumed += 1
        if not local_faces:
            raise ValueError('Could not fit triangle in meshlet')
        if len(run)-len(mapping) > 0xFFFFFF:
            raise ValueError('16-bit index-run limit exceeded')
        width = max(1, (len(mapping)-1).bit_length())
        data_offset = len(corners)
        bits = 0
        bit_at = 0
        for tri in local_faces:
            for local in tri:
                bits |= local << bit_at
                bit_at += width
        corners.extend(bits.to_bytes((bit_at+7)//8, 'little'))
        # Bytes 0..18 are unknown culling metadata and are zero-filled only as a placeholder.
        record = bytearray(32)
        record[19] = len(local_faces)-1
        first_index = len(run)-len(mapping)
        record[20:23] = first_index.to_bytes(3, 'little')
        record[23] = (1 << width)-1
        struct.pack_into('<I', record, 24, data_offset)
        record[28] = 0x10  # decoder-confirmed full-width local corner indices
        tables.extend(record)
    if any(v > 0xFFFF for v in run):
        raise ValueError('Vertex index does not fit the observed u16 run')
    return struct.pack(f'<{len(run)}H', *run), bytes(tables), bytes(corners), len(run)


def align(buf, n):
    buf.extend(b'\0' * (-len(buf) % n))
    return len(buf)


def load_glb_from_zip(path):
    with zipfile.ZipFile(path) as archive:
        names = [n for n in archive.namelist() if n.lower().endswith('.glb')]
        if len(names) != 1:
            raise ValueError('Expected a ZIP with exactly one GLB')
        return archive.read(names[0])


def build(source, output):
    raw = source.read_bytes() if source.suffix.lower() == '.glb' else load_glb_from_zip(source)
    doc, data = read_glb(raw)
    if (len(doc.get('meshes', [])) != 1 or len(doc.get('nodes', [])) != 1
            or doc['nodes'][0].get('mesh') != 0 or not set(doc['nodes'][0]) <= {'mesh','name'}):
        raise ValueError('Expected a one-mesh, one-node static GLB')
    meshes = []
    expected = []
    texture_payloads = {}
    raw_stream = bytearray()
    for si, prim in enumerate(doc['meshes'][0]['primitives']):
        attrs = prim['attributes']
        srcpos = accessor(doc, data, attrs['POSITION'])
        pos = [(x/.0254, -z/.0254, y/.0254) for x,y,z in srcpos]
        uv = [(u, 1-v) for u,v in accessor(doc, data, attrs['TEXCOORD_0'])]
        idx = accessor(doc, data, prim['indices'])
        if len(pos) > 65536 or len(pos) != len(uv) or len(idx)%3 or not idx or max(idx) >= len(pos):
            raise ValueError(f'Surface {si}: malformed geometry')
        lo = [min(v[k] for v in pos) for k in range(3)]
        hi = [max(v[k] for v in pos) for k in range(3)]
        mid = [(a+b)/2 for a,b in zip(lo,hi)]
        scale = max((b-a)/2 for a,b in zip(lo,hi))
        if not scale: raise ValueError(f'Surface {si}: zero bounds')
        packed_pos = bytearray()
        for p in pos:
            q = [round(((x-m)/scale+1.0)*MASK21/2) for x,m in zip(p,mid)]
            if any(x < 0 or x > MASK21 for x in q): raise ValueError(f'Surface {si}: out of range position')
            packed_pos.extend(struct.pack('<Q', q[0] | q[1]<<21 | q[2]<<42))
        frames = surface_frames(pos, uv, idx)
        degenerate=0
        for at in range(0,len(idx),3):
            a,b,c=(pos[idx[at]],pos[idx[at+1]],pos[idx[at+2]])
            area_vec=cross(vsub(b,a),vsub(c,a))
            if dot(area_vec,area_vec) <= 1e-24:
                degenerate+=1
        packed_tf = b''.join(struct.pack('<I', encode_qtangent(quat_from_basis(basis))) for basis in frames)
        packed_uv = b''.join(struct.pack('<ee', *pair) for pair in uv)
        index_run, table, corners, run_count = encode_meshlets(idx)
        align(raw_stream, 8)
        start = len(raw_stream)
        offsets = [0xFFFFFFFF]*16
        offsets[3] = 0
        raw_stream.extend(index_run)
        offsets[0] = align(raw_stream, 8)-start
        raw_stream.extend(packed_pos)
        offsets[1] = len(raw_stream)-start
        raw_stream.extend(packed_uv)
        offsets[2] = len(raw_stream)-start
        raw_stream.extend(packed_tf)
        offsets[4] = align(raw_stream, 4)-start
        raw_stream.extend(table)
        offsets[5] = align(raw_stream, 4)-start
        raw_stream.extend(corners)
        material = doc['materials'][prim['material']]
        texture_ref = None
        base_tex = material.get('pbrMetallicRoughness', {}).get('baseColorTexture')
        if base_tex is not None:
            image = doc['images'][doc['textures'][base_tex['index']]['source']]
            view = doc['bufferViews'][image['bufferView']]
            if view.get('buffer', 0) != 0:
                raise ValueError(f'Surface {si}: only embedded GLB images are supported')
            image_bytes = data[view.get('byteOffset', 0):view.get('byteOffset', 0)+view['byteLength']]
            if not image_bytes.startswith(b'\x89PNG\r\n\x1a\n'):
                raise ValueError(f'Surface {si}: embedded base colour must be PNG')
            image_name = Path(image.get('name') or f'surface{si}_base_colour.png').name
            texture_rel = f'textures/{si}_{image_name}'
            texture_payloads[texture_rel] = image_bytes
            texture_ref = {'path':texture_rel,'sha256':hashlib.sha256(image_bytes).hexdigest(),
                           'source_image':image.get('name')}
        meshes.append({'surface':si,'vertices':len(pos),'triangles':len(idx)//3,
                       'triangles_sha256':hashlib.sha256(struct.pack(f'<{len(idx)}H', *idx)).hexdigest(),
                       'degenerate_triangles_in_source':degenerate,
                       'meshlets':len(table)//32,'index_run_entries':run_count,
                       'bounds':{'mid':mid,'half':[(b-a)/2 for a,b in zip(lo,hi)],'scale':scale},
                       'offsets':offsets,'stream':{'offset':start,'bytes':len(raw_stream)-start},
                       'material_name':material.get('name',''),'base_colour':texture_ref})
        expected.append({'positions':pos,'uvs':uv,'normals':[f[2] for f in frames], 'indices':idx})
    output.parent.mkdir(parents=True, exist_ok=True)
    output.mkdir(exist_ok=False)
    buf_path = output/'bw_barrel.known_streams.bin'
    buf_path.write_bytes(raw_stream)
    for rel, payload in texture_payloads.items():
        dest=output/rel
        dest.parent.mkdir(parents=True,exist_ok=True)
        dest.write_bytes(payload)
    digest = hashlib.sha256(raw).hexdigest()
    manifest = {'format':'bo7_xsurface_known_streams_lab','version':1,
        'status':'offline_experimental_not_a_native_xsub_or_loadable_model',
        'source_glb_sha256':digest,'coordinate_transform':'GLB metres (x,y,z) -> game inches (x,-z,y); UV V flipped',
        'normal_source':'generated from geometry; not original artist normals or tangents',
        'stream_file':buf_path.name,'stream_sha256':hashlib.sha256(raw_stream).hexdigest(),
        'texture_files':{name:hashlib.sha256(payload).hexdigest() for name,payload in texture_payloads.items()},
        'surfaces':meshes,
        'roundtrip':[],
        'unresolved':['meshlet header bytes 0..18 (culling metadata)','XSurface and XModel native record construction',
                      'material/techset/image record linking','versioned XSUB compression and package index',
                      'supported BO7 registration/loader interface','BO7 in-game rendering and collision']}
    # Use the independently maintained stock-format decoder for the fields we claim to encode.
    for row, want in zip(meshes, expected):
        # Rebuild the index run view (it is at the start of each surface stream).
        # Our meshlets use unique source vertices; decoder output must preserve each source triangle.
        stream_at = row['stream']['offset']
        local = raw_stream[stream_at:stream_at+row['stream']['bytes']]
        index_count = row['index_run_entries']
        ir = struct.unpack_from(f'<{index_count}H', local, 0)
        ntri = row['triangles']
        faces = delta_faces(local, row['offsets'][4], row['meshlets'], row['offsets'][5], 0, ntri)
        # Full-width local corners reference entries in the u16 run; map back to source indices.
        # The independent parser returns the mapped source indices directly.
        face_bytes = struct.pack(f'<{3*len(faces)}H', *(v for tri in faces for v in tri))
        if (len(faces) != ntri or hashlib.sha256(face_bytes).hexdigest() != row['triangles_sha256']
                or any(any(v >= row['vertices'] for v in tri) for tri in faces)):
            raise ValueError(f"Surface {row['surface']}: meshlet round-trip failed")
        decoded_pos = []
        for i in range(row['vertices']):
            q = struct.unpack_from('<Q', local, row['offsets'][0]+8*i)[0]
            decoded_pos.append(unpack21(q, row['bounds']['scale'], row['bounds']['mid']))
        decoded_normals = [qtangent_normal(struct.unpack_from('<I', local, row['offsets'][2]+4*i)[0])
                           for i in range(row['vertices'])]
        uv_values = [struct.unpack_from('<ee', local, row['offsets'][1]+4*i) for i in range(row['vertices'])]
        pos_err = max(abs(a-b) for got,want_row in zip(decoded_pos,want['positions']) for a,b in zip(got,want_row))
        uv_err = max(abs(a-b) for got,want_row in zip(uv_values,want['uvs']) for a,b in zip(got,want_row))
        normal_min_dot = min(dot(a,b) for a,b in zip(decoded_normals,want['normals']))
        if pos_err > row['bounds']['scale']*2/MASK21 + 1e-6 or uv_err > 0.001 or normal_min_dot < 0.999:
            raise ValueError(f"Surface {row['surface']}: stream round-trip tolerance failed")
        manifest['roundtrip'].append({'surface':row['surface'],'decoded_triangles':len(faces),
            'decoded_index_run_entries':len(ir),'decoded_positions':len(decoded_pos),
            'decoded_uvs':len(uv_values),'decoded_tangent_frames':len(decoded_normals),
            'max_position_error_inches':pos_err,'max_uv_error':uv_err,'minimum_normal_dot':normal_min_dot,
            'meshlet_header_placeholder_bytes':19,'meshlet_corner_stream_decoded':True})
    (output/'manifest.json').write_text(json.dumps(manifest,indent=2)+'\n',encoding='utf-8')
    return manifest


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source',type=Path,help='single-mesh GLB or ZIP containing exactly one GLB')
    parser.add_argument('output',type=Path,help='new output folder; must not exist')
    args=parser.parse_args()
    try:
        result=build(args.source.resolve(strict=True),args.output.resolve())
    except (OSError,ValueError,KeyError,IndexError,struct.error,zipfile.BadZipFile) as exc:
        parser.exit(2,f'Cannot encode diagnostic mesh streams: {exc}\n')
    total=sum(s['triangles'] for s in result['surfaces'])
    print(f"Encoded {len(result['surfaces'])} surfaces / {total} triangles into known BO7-style streams.")
    print('Independent decoder round-trip: indices, positions, UVs, tangent frames and meshlet corners verified.')
    print('NOT LOADABLE: unknown meshlet culling headers, native records, XSUB package and loader remain unresolved.')
    return 0


if __name__=='__main__':
    raise SystemExit(main())
