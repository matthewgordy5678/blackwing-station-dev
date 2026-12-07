"""Prepare verified Harvest input for a BO7 loader maintainer; never invoke a loader."""
import argparse
import hashlib
import json
from pathlib import Path
import struct
from zipfile import ZipFile

EXPECTED = {
    'mdl_zm_outbreak_autumn_iron': ('zm_outbreak_autumn_iron_c.png', 128),
    'mdl_zm_outbreak_autumn_wood': ('zm_outbreak_autumn_wood_c.png', 384),
}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def inspect_glb(data, archive=None):
    require(struct.unpack_from('<4sII', data) == (b'glTF', 2, len(data)), 'Invalid GLB header')
    size, kind = struct.unpack_from('<II', data, 12)
    require(kind == 0x4e4f534a, 'No GLB JSON chunk')
    g = json.loads(data[20:20+size])
    n, kind = struct.unpack_from('<II', data, 20+size)
    binary = data[28+size:]
    require(kind == 0x004e4942 and n == len(binary), 'Invalid GLB bin chunk')
    results = {}
    mesh, = g['meshes']
    for primitive in mesh['primitives']:
        m = g['materials'][primitive['material']]
        name = m['name']
        require(name in EXPECTED and name not in results, f'Unexpected material slot: {name}')
        filename, tris = EXPECTED[name]
        attrs = primitive['attributes']
        require('POSITION' in attrs and 'TEXCOORD_0' in attrs, f'Missing position or UV: {name}')
        ia = g['accessors'][primitive['indices']]
        require(primitive.get('mode', 4) == 4 and ia['count'] == tris*3, f'Wrong triangle mode or count: {name}')
        texture = g['textures'][m['pbrMetallicRoughness']['baseColorTexture']['index']]
        image = g['images'][texture['source']]
        view = g['bufferViews'][image['bufferView']]
        offset = view.get('byteOffset', 0)
        embedded = binary[offset:offset+view['byteLength']]
        require(image.get('name') == filename and image.get('mimeType') == 'image/png' and view['buffer'] == 0,
                f'Wrong texture metadata: {name}')
        require(offset >= 0 and len(embedded) == view['byteLength'] and embedded.startswith(b'\x89PNG\r\n\x1a\n'),
                f'Invalid embedded PNG: {name}')
        if archive is not None:
            require(embedded == archive.read('source/textures/' + filename),
                    f'Embedded texture does not match original: {name}')
        results[name] = {'triangles': tris, 'base_colour': filename, 'png_sha256': sha(embedded),
                         'source_normals_present': 'NORMAL' in attrs}
    require(results.keys() == EXPECTED.keys(), 'Missing barrel material slot')
    return results


def prepare(source, out):
    with ZipFile(source) as z:
        require(z.testzip() is None, 'Handoff ZIP failed its integrity check')
        m = json.loads(z.read('manifest.json'))
        require(m['model'] == 'zm_outbreak_autumn_barrel', 'Not the Harvest barrel fixture')
        data = z.read(m['mesh']['file'])
        slots = inspect_glb(data, z)
    receipt = {
        'status': 'blocked_no_verified_bo7_loader',
        'output_kind': 'maintainer_input_not_a_bo7_package',
        'requested_model_name': 'bw_barrel',
        'input': {'file': 'bw_barrel.source.glb', 'sha256': sha(data), 'units': m['mesh']['units'],
                  'up': m['mesh']['up'], 'triangles': sum(s['triangles'] for s in slots.values()), 'materials': slots},
        'bo3_source_placement_reference_only': m['source_placement'],
        'loader_requirements': ['Exact supported BO7 build and loader version',
                                'Official documentation or a maintainer-supplied working sample',
                                'Accepted input and how missing normals are handled',
                                'Package and register a new static world model and its two materials; no stock replacement',
                                'Documented offline load and spawn by name'],
        'offline_match_test': 'At a verified BO7 host location, show bw_barrel with its original geometry and both textures. Not run.',
    }
    try:
        import storage_manager as _sm
        _sm.require_space(out, 0.5, "loader handoff output")
    except ImportError:
        pass
    out.mkdir(parents=True, exist_ok=False)
    (out / 'bw_barrel.source.glb').write_bytes(data)
    (out / 'loader-handoff.json').write_text(json.dumps(receipt, indent=2) + '\n', encoding='utf-8')
    return receipt


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('handoff_zip', type=Path)
    p.add_argument('new_output_directory', type=Path)
    a = p.parse_args()
    try:
        result = prepare(a.handoff_zip, a.new_output_directory)
    except (OSError, ValueError, KeyError, struct.error) as e:
        p.exit(1, f'Cannot prepare Harvest barrel: {e}\n')
    print(f"Verified {result['input']['triangles']} triangles and two original PNGs. BO7 runtime blocked.")
