"""Read-only validation of Harvest's experimental streams, not native BO7 fastfiles."""
import argparse
import hashlib
import json
import math
from pathlib import Path
import struct

from loader_contract import OfflineRegistry, load_handoff
from prepare_handoff import EXPECTED


STREAMS = {'positions': ('p21', 8), 'uv0': ('uv16', 4),
           'triangle_list': ('tri16', 2), 'base_colour': ('png', None)}
VERTICES = {'mdl_zm_outbreak_autumn_iron': 384, 'mdl_zm_outbreak_autumn_wood': 1152}


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def validate(folder, handoff):
    prop = load_handoff(handoff, OfflineRegistry())
    images = {slot: (name, digest) for slot, name, digest in prop.materials}
    folder = folder.resolve()
    m = json.loads((folder / 'manifest.json').read_text(encoding='utf-8'))
    require((m['format'], m['version'], m['runtime']) ==
            ('blackwing_experimental_prop_streams', 1, 'not_loadable_by_bo7'),
            'Unsupported format or runtime claim; only experimental offline streams are accepted')
    require(m['units'] == 'inches; Z up; V=0 bottom', 'Unexpected stream coordinate convention')
    require(m['source_glb_sha256'] == hashlib.sha256(prop.glb).hexdigest(), 'Source GLB hash does not match handoff')
    require(len(m['surfaces']) == 2, 'Expected two surfaces')
    used, slots = set(), set()
    for ordinal, surface in enumerate(m['surfaces']):
        slot = surface['material']
        require(slot in EXPECTED and slot not in slots, f'Unexpected or duplicate material: {slot}')
        slots.add(slot)
        vertices, triangles = surface['vertices'], surface['triangles']
        require(vertices == VERTICES[slot] and triangles == EXPECTED[slot][1], f'Invalid counts: {slot}')
        img, digest = images[slot]
        require(surface['source_image'] == img, f'Wrong material-to-image reference: {slot}')
        b = surface['bounds']
        require(all(len(b[k]) == 3 and all(map(math.isfinite, b[k])) for k in ('lo', 'hi', 'mid'))
                and math.isfinite(b['scale']) and b['scale'] > 0, f'Invalid bounds: {slot}')
        require(all(lo <= mid <= hi and max(mid-lo, hi-mid) <= b['scale'] + 1e-9
                    for lo, mid, hi in zip(b['lo'], b['mid'], b['hi'])), f'Inconsistent bounds: {slot}')
        require(surface['files'].keys() == STREAMS.keys(), f'Missing or unexpected stream: {slot}')
        for key, (extension, stride) in STREAMS.items():
            name = surface['files'][key]
            require(name == f'surface{ordinal}.{extension}', f'Unexpected stream filename: {name}')
            path = folder / name
            require(path.resolve() == path, f'Stream redirects outside its declared path: {name}')
            data = path.read_bytes()
            actual_sha = hashlib.sha256(data).hexdigest()
            require(actual_sha == m['sha256'].get(name), f'Checksum mismatch: {name}')
            used.add(name)
            if stride:
                count = triangles * 3 if key == 'triangle_list' else vertices
                require(len(data) == stride * count, f'Wrong stream length: {name}')
            if key == 'positions':
                require(all(word < 1 << 63 for (word,) in struct.iter_unpack('<Q', data)), f'Reserved position bit set: {name}')
            elif key == 'triangle_list':
                require(all(i < vertices for (i,) in struct.iter_unpack('<H', data)), f'Index out of range: {name}')
            elif key == 'uv0':
                require(all(math.isfinite(u) and math.isfinite(v) for u, v in struct.iter_unpack('<ee', data)), f'Non-finite UV: {name}')
            else:
                require(actual_sha == digest, f'Texture bytes disagree with source material: {slot}')
    require(used == m['sha256'].keys(), 'Checksum table contains undeclared files')
    return {
        'status': 'verified_offline_only', 'asset': prop.name,
        'surfaces': len(slots), 'vertices': sum(VERTICES.values()), 'triangles': 512,
        'source_textures_verified': sorted(name for name, _ in images.values()),
        'native_bo7_validation': 'blocked',
        'blockers': ['No verified native package schema or reference package',
                     'No verified supported BO7 loader interface',
                     'In-game registration and render not tested'],
    }


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('streams', type=Path)
    p.add_argument('handoff', type=Path)
    p.add_argument('--require-bo7', action='store_true', help='Fail even on valid offline input if native readiness is unverified')
    a = p.parse_args()
    try:
        result = validate(a.streams, a.handoff)
    except (OSError, ValueError, KeyError, TypeError, AttributeError, IndexError, struct.error) as e:
        p.exit(1, f'Package validation failed: {e}\n')
    print(json.dumps(result, indent=2))
    return 2 if a.require_bo7 else 0


if __name__ == '__main__':
    raise SystemExit(main())
