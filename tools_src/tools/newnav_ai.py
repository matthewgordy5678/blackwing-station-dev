"""newnav_ai.py - Parse AI files from srv_*.ff (aipaths, tacgraph, aimarkup_generated).

Usage:
  py -3 tools/newnav_ai.py read <srv_ff> --json out.json
  py -3 tools/newnav_ai.py list <srv_ff>
  py -3 tools/newnav_ai.py extract <srv_ff> <out_dir>
  py -3 tools/newnav_ai.py compare <srv_ff1> <srv_ff2> ...
  py -3 tools/newnav_ai.py empty-template --out empty_ai.json
"""
import argparse
import json
import os
import struct
import sys
import tempfile
import subprocess
import shutil

ACTS = os.environ.get('BO7_ACTS', r'E:\zm_bo7_custom_ff\_mapres\acts\acts.exe')

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bo7_map_inspect as bmi


def unpack_ff(path, acts=None):
    """Unpack .ff to bytes using Atian tools."""
    if not path.lower().endswith('.ff'):
        with open(path, 'rb') as fh:
            return fh.read()
    acts = acts or ACTS
    if not os.path.isfile(acts):
        raise RuntimeError('Atian tools not found: ' + acts)
    tmp = tempfile.mkdtemp(prefix='bo7map_', dir=os.path.dirname(os.path.dirname(os.path.abspath(acts))))
    try:
        r = subprocess.run([acts, 'fastfile', '-r', 'assets', '-p', '-i', '--gameId', 'bo7', '-d', '-l', '-o', tmp, os.path.abspath(path)],
                           capture_output=True, text=True, errors='replace', timeout=900)
        out = os.path.join(tmp, os.path.basename(path) + '.dec')
        if not os.path.isfile(out):
            raise RuntimeError('could not unpack %s: %s' % (path, (r.stdout + r.stderr)[-300:]))
        with open(out, 'rb') as fh:
            return fh.read()
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def read_ai_asset(data, zone, asset):
    """Read a single AI asset blob."""
    offset, size = asset.get('offset'), asset.get('size')
    if not isinstance(offset, int) or not isinstance(size, int) or offset < 0 or size < 0:
        raise RuntimeError('AI asset %s in %s has an invalid offset/size' % (asset.get('type'), zone))
    blob = data[offset:offset + size]
    if len(blob) != size:
        raise RuntimeError('AI asset %s in %s is truncated (%d of %d bytes)'
                           % (asset.get('type'), zone, len(blob), size))
    if len(blob) < 8:
        return None
    # AI assets typically have a simple header
    magic = struct.unpack_from('<I', blob, 0)[0]
    version = struct.unpack_from('<I', blob, 4)[0] if len(blob) >= 8 else 0
    return {
        'type': asset['type'],
        'name': asset.get('name', 0),
        'offset': asset['offset'],
        'size': asset['size'],
        'magic': magic,
        'version': version,
        'blob': blob
    }


def read_ai_files(srv_ff):
    """Read all AI assets from srv_*.ff."""
    data = unpack_ff(srv_ff)
    zone = bmi.Zone(data)
    out = {}
    for atype in ('aipaths', 'tacgraph', 'aimarkup_generated'):
        assets = zone.of(atype)
        out[atype] = []
        for asset in assets:
            info = read_ai_asset(data, zone, asset)
            if info:
                out[atype].append(info)
    return out


def list_ai_files(srv_ff):
    """List AI assets in srv_*.ff."""
    ai = read_ai_files(srv_ff)
    for atype, assets in ai.items():
        print('%s: %d assets' % (atype, len(assets)))
        for a in assets:
            print('  offset=%d size=%d magic=0x%08X version=%d' % (a['offset'], a['size'], a['magic'], a['version']))


def extract_ai_files(srv_ff, out_dir):
    """Extract AI asset blobs to files."""
    os.makedirs(out_dir, exist_ok=True)
    data = unpack_ff(srv_ff)
    zone = bmi.Zone(data)
    count = 0
    for atype in ('aipaths', 'tacgraph', 'aimarkup_generated'):
        assets = zone.of(atype)
        for i, asset in enumerate(assets):
            blob = data[asset['offset']:asset['offset'] + asset['size']]
            out_path = os.path.join(out_dir, '%s_%d.bin' % (atype, i))
            with open(out_path, 'wb') as fh:
                fh.write(blob)
            print('Wrote %s (%d bytes) to %s' % (atype, len(blob), out_path))
            count += 1
    return count


def compare_ai_files(srv_ffs):
    """Compare AI assets across multiple srv_*.ff files."""
    results = {}
    for ff in srv_ffs:
        ai = read_ai_files(ff)
        results[ff] = {}
        for atype, assets in ai.items():
            results[ff][atype] = len(assets)
            for a in assets:
                print('%s: %s %d assets' % (os.path.basename(ff), atype, len(assets)))
    return results


def empty_template(out_path):
    """Write empty AI template JSON."""
    template = {
        'aipaths': {
            'version': 1,
            'nodes': [],
            'edges': [],
            'notes': 'Empty aipaths template - fill with node positions and connections'
        },
        'tacgraph': {
            'version': 1,
            'nodes': [],
            'edges': [],
            'notes': 'Empty tactical graph template - fill with tactical positions and links'
        },
        'aimarkup_generated': {
            'version': 1,
            'markup': [],
            'notes': 'Empty aimarkup template - fill with generated AI markup data'
        }
    }
    with open(out_path, 'w') as fh:
        json.dump(template, fh, indent=2)
    print('Wrote empty AI template to', out_path)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('cmd', choices=['read', 'list', 'extract', 'compare', 'empty-template'])
    ap.add_argument('input', nargs='*')
    ap.add_argument('output', nargs='?')
    ap.add_argument('--json', help='write JSON output')
    ap.add_argument('--out', help='output directory for extract')
    a = ap.parse_args()
    
    if a.cmd == 'read':
        if not a.input:
            print('Usage: newnav_ai.py read <srv_ff> [--json out.json]')
            return 1
        res = read_ai_files(a.input[0])
        # Don't include blob in JSON output
        for atype in res:
            for asset in res[atype]:
                asset.pop('blob', None)
        if a.json:
            with open(a.json, 'w') as fh:
                json.dump(res, fh, indent=2)
            print('Wrote JSON to', a.json)
        else:
            print(json.dumps(res, indent=2))
        return 0
    
    elif a.cmd == 'list':
        if not a.input:
            print('Usage: newnav_ai.py list <srv_ff>')
            return 1
        list_ai_files(a.input[0])
        return 0
    
    elif a.cmd == 'extract':
        if not a.input or not a.output:
            print('Usage: newnav_ai.py extract <srv_ff> <out_dir>')
            return 1
        count = extract_ai_files(a.input[0], a.output)
        print('Extracted %d AI assets' % count)
        return 0
    
    elif a.cmd == 'compare':
        if len(a.input) < 2:
            print('Usage: newnav_ai.py compare <srv_ff1> <srv_ff2> ...')
            return 1
        compare_ai_files(a.input)
        return 0
    
    elif a.cmd == 'empty-template':
        out = a.output or 'empty_ai.json'
        empty_template(out)
        return 0
    
    return 1


if __name__ == '__main__':
    sys.exit(main())