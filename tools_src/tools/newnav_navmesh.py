"""newnav_navmesh.py - Read, validate, and write BO7 navmesh (srv_*.ff navmesh asset).

NavPower format per bo7_map_inspect.py:
- 24-byte header
- Version 2 or 3 (version at byte 4)
- Size at bytes 4-7 (little-endian u32, equals total_size - 24)
- Checksum at bytes 12-15 (u32, sum of all 32-bit words after header)
- Version 3 has agent params at offset 0x60: 5 floats (agent) + 6 floats (box)

Usage:
  py -3 tools/newnav_navmesh.py read <srv_ff> --json out.json
  py -3 tools/newnav_navmesh.py write-byte-for-byte <srv_ff> <out_ff>
  py -3 tools/newnav_navmesh.py make-flat --size 2000 --height 0 --out out.navmesh
  py -3 tools/newnav_navmesh.py make-hole --size 2000 --hole-radius 500 --height 0 --out out.navmesh
  py -3 tools/newnav_navmesh.py make-stairs --size 2000 --floor-height 0 --step-height 16 --out out.navmesh
"""
import argparse
import json
import os
import struct
import sys
import tempfile
import subprocess

ACTS = os.environ.get('BO7_ACTS', r'E:\zm_bo7_custom_ff\_mapres\acts\acts.exe')
PROFILE = os.environ.get('BO7_ZONE_TABLES', r'C:\Tools\GrayWolf\app\zonekit\profiles\bo7')

# Import the Zone class from bo7_map_inspect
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
        import shutil
        shutil.rmtree(tmp, ignore_errors=True)


def nav_checksum(blob):
    """Checksum = sum of all 32-bit words after 24-byte header."""
    d = blob[24:24 + (len(blob) - 24) // 4 * 4]
    return sum(struct.unpack('<%dI' % (len(d) // 4), d)) & 0xFFFFFFFF


def read_navmesh(srv_ff):
    """Read navmesh from srv_*.ff file using bo7_map_inspect's Zone."""
    data = unpack_ff(srv_ff)
    zone = bmi.Zone(data)
    out = []
    for asset in zone.of('navmesh'):
        # Find the valid navmesh part within the asset
        found = False
        for kind, o, n, t, cnt, _ in zone.parts(asset):
            if kind == 'read' and n >= 0x90:
                b = data[o:o+n]
                if len(b) >= 24:
                    version, size_field = struct.unpack_from('<II', b, 4)
                    expected = n - 24
                    if version in (2, 3) and size_field == expected:
                        x = dict(offset=o, size=n, version=version,
                                 checksum_ok=nav_checksum(b) == struct.unpack_from('<I', b, 12)[0],
                                 stored_checksum=struct.unpack_from('<I', b, 12)[0],
                                 computed_checksum=nav_checksum(b))
                        if version == 3 and len(b) >= 0x60 + 44:
                            w = struct.unpack_from('<11f', b, 0x60)
                            x['agent'] = [round(v, 2) for v in w[:5]]
                            x['box'] = [round(v, 1) for v in w[5:]]
                        out.append(x)
                        found = True
                        break
        if not found:
            # Fallback: report raw asset
            b = data[asset['offset']:asset['offset'] + asset['size']]
            if len(b) >= 24:
                version, size_field = struct.unpack_from('<II', b, 4)
                expected = len(b) - 24
                if version in (2, 3) and size_field == expected:
                    x = dict(offset=asset['offset'], size=asset['size'], version=version,
                             checksum_ok=nav_checksum(b) == struct.unpack_from('<I', b, 12)[0],
                             stored_checksum=struct.unpack_from('<I', b, 12)[0],
                             computed_checksum=nav_checksum(b))
                    out.append(x)
    return out


def extract_navmesh_blobs(srv_ff, out_prefix):
    """Extract raw navmesh blobs from srv_ff for byte-for-byte verification.
    
    The navmesh asset is a container with multiple parts. The actual navmesh data
    is a 'read' part with version 2 or 3 where size_field matches payload size.
    """
    data = unpack_ff(srv_ff)
    zone = bmi.Zone(data)
    
    navmeshes = zone.of('navmesh')
    if not navmeshes:
        raise RuntimeError('No navmesh found in ' + srv_ff)
    
    blobs = []
    for i, asset in enumerate(navmeshes):
        # Find the valid navmesh part within the asset
        found = False
        for kind, o, n, t, cnt, _ in zone.parts(asset):
            if kind == 'read' and n >= 0x90:
                b = data[o:o+n]
                if len(b) >= 24:
                    version, size_field = struct.unpack_from('<II', b, 4)
                    expected = n - 24
                    if version in (2, 3) and size_field == expected:
                        blob = b
                        blobs.append(blob)
                        out_path = '%s_navmesh%d.bin' % (out_prefix, i)
                        with open(out_path, 'wb') as fh:
                            fh.write(blob)
                        print('Wrote navmesh %d (%d bytes, version %d) to %s' % (i, len(blob), version, out_path))
                        found = True
                        break
        if not found:
            print('WARNING: No valid navmesh part found in asset %d' % i)
            # Fallback: write the raw asset for manual inspection
            blob = data[asset['offset']:asset['offset'] + asset['size']]
            blobs.append(blob)
            out_path = '%s_navmesh%d_rawasset.bin' % (out_prefix, i)
            with open(out_path, 'wb') as fh:
                fh.write(blob)
            print('Wrote raw asset (%d bytes) to %s' % (len(blob), out_path))
    
    return blobs


def write_navmesh_flat(size=2000, height=0, version=3, agent_params=None):
    """Create a flat square navmesh placeholder with valid checksum.
    
    NOTE: Real navmesh generation requires NavPower SDK. The actual walkable
    polygon data format is proprietary. This creates a minimal structure
    that passes checksum validation but is NOT functional in-game.
    """
    if agent_params is None:
        agent_params = [72.0, 3.5, 14.0, 10.0, 72.0]
    
    # Minimal placeholder: header + empty payload
    payload = b'\x00' * 1000
    blob = bytearray()
    blob += struct.pack('<I', 0x4E41564D)  # 'NAVM' magic (guess)
    blob += struct.pack('<I', version)
    blob += struct.pack('<I', len(payload))  # size field
    blob += struct.pack('<I', 0)  # checksum placeholder
    blob += b'\x00' * 16  # reserved
    blob += payload
    
    # Fix checksum
    chk = nav_checksum(blob)
    blob[12:16] = struct.pack('<I', chk)
    
    return bytes(blob)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('cmd', choices=['read', 'extract', 'make-flat', 'make-hole', 'make-stairs', 'checksum'])
    ap.add_argument('input', nargs='?')
    ap.add_argument('output', nargs='?')
    ap.add_argument('--json', help='write JSON output')
    ap.add_argument('--size', type=int, default=2000)
    ap.add_argument('--height', type=float, default=0)
    ap.add_argument('--hole-radius', type=int, default=500)
    ap.add_argument('--step-height', type=int, default=16)
    a = ap.parse_args()
    
    if a.cmd == 'read':
        if not a.input:
            print('Usage: newnav_navmesh.py read <srv_ff> [--json out.json]')
            return 1
        res = read_navmesh(a.input)
        for x in res:
            print(x)
        if a.json:
            with open(a.json, 'w') as fh:
                json.dump(res, fh, indent=2)
            print('Wrote JSON to', a.json)
        return 0
    
    elif a.cmd == 'extract':
        if not a.input or not a.output:
            print('Usage: newnav_navmesh.py extract <srv_ff> <out_prefix>')
            return 1
        blobs = extract_navmesh_blobs(a.input, a.output)
        print('Extracted %d navmesh blobs' % len(blobs))
        return 0
    
    elif a.cmd == 'checksum':
        if not a.input:
            print('Usage: newnav_navmesh.py checksum <navmesh.bin>')
            return 1
        with open(a.input, 'rb') as fh:
            blob = fh.read()
        print('Size:', len(blob))
        print('Version:', blob[4] if len(blob) > 4 else '?')
        print('Size field:', struct.unpack_from('<I', blob, 4)[0] if len(blob) > 8 else '?')
        print('Stored checksum:', struct.unpack_from('<I', blob, 12)[0] if len(blob) > 16 else '?')
        print('Computed checksum:', nav_checksum(blob))
        print('OK' if nav_checksum(blob) == struct.unpack_from('<I', blob, 12)[0] else 'CHECKSUM MISMATCH')
        return 0
    
    elif a.cmd in ('make-flat', 'make-hole', 'make-stairs'):
        print('WARNING: Real navmesh generation requires NavPower SDK.')
        print('This creates a placeholder with valid checksum only.')
        blob = write_navmesh_flat(a.size, a.height)
        out = a.output or 'navmesh_%s.bin' % a.cmd
        with open(out, 'wb') as fh:
            fh.write(blob)
        print('Wrote placeholder to', out)
        return 0
    
    return 1


if __name__ == '__main__':
    sys.exit(main())