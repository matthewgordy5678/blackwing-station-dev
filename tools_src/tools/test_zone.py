import sys
sys.path.insert(0, r'C:\BO7 Kronos\blackwing_bo7_prototype\tools')
import bo7_map_inspect as bmi
import tempfile
import subprocess
import os
import shutil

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

print('Unpacked size:', len(data))
zone = bmi.Zone(data)
print('Total assets:', len(zone.assets))
for a in zone.assets[:20]:
    print('  %s: offset=%d size=%d' % (a['type'], a['offset'], a['size']))
print('...')
navs = zone.of('navmesh')
print('Navmesh assets:', len(navs))
for a in navs:
    print('  navmesh: offset=%d size=%d' % (a['offset'], a['size']))
