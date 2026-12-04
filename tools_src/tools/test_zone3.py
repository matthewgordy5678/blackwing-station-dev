import sys
sys.path.insert(0, r'C:\BO7 Kronos\blackwing_bo7_prototype\tools')
import bo7_map_inspect as bmi
import tempfile
import subprocess
import os
import shutil
import struct

ACTS = r'E:\zm_bo7_custom_ff\_mapres\acts\acts.exe'
path = r'C:\BO7 Kronos\cod25\srv_zm_sat_ruby.ff'

tmp = tempfile.mkdtemp(prefix='bo7map_', dir=os.path.dirname(os.path.dirname(os.path.abspath(ACTS))))
try:
    r = subprocess.run([ACTS, 'fastfile', '-r', 'assets', '-p', '-i', '--gameId', 'bo7', '-d', '-l', '-o', tmp, os.path.abspath(path)],
                       capture_output=True, text=True, errors='replace', timeout=900)
    out = os.path.join(tmp, os.path.basename(path) + '.dec')
    with open(out, 'rb') as fh:
        data = fh.read()
finally:
    shutil.rmtree(tmp, ignore_errors=True)

zone = bmi.Zone(data)
navs = zone.of('navmesh')
print('Navmesh assets:', len(navs))
for a in navs:
    print('Asset:', a)
    parts = list(zone.parts(a))
    print('Total parts:', len(parts))
    # Find the first large read part
    for kind, o, n, t, cnt, _ in parts:
        if kind == 'read' and n >= 0x90:
            b = data[o:o+n]
            v = struct.unpack_from('<II', b, 4)
            print('  Large part: offset=%d size=%d version=%d size_field=%d expected=%d match=%s' % (o, n, v[0], v[1], n-24, v in ((2, n-24), (3, n-24))))
            if v in ((2, n-24), (3, n-24)):
                print('    FOUND VALID NAVMESH BLOB')
                break
