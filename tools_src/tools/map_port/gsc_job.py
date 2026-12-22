"""gsc_job.py <script> <work> <result.json> <tools> - child of map_port.gsc.compile_script; runs INSIDE the acts lock."""
import hashlib
import json
import os
import shutil
import sys
import time

src, work, out, tools = sys.argv[1:5]
sys.path.insert(0, tools)
import gsc_bundle as G  # noqa: E402
import gsc_port_core as P  # noqa: E402

t0 = time.time()
stem = os.path.splitext(os.path.basename(src))[0]
copy = os.path.join(work, stem + '.gsc')
if os.path.abspath(copy) != os.path.abspath(src):
    shutil.copy2(src, copy)
digest = hashlib.sha256(open(copy, 'rb').read()).hexdigest()
os.environ['BW_SKIP_LINK_CHECK'] = '1'        # done below, where "could not be checked" is not a pass
r = G.check_gsc(copy, work, stem)
r['source_sha256'] = digest
r['link'] = 'not checked'
names = os.path.join(os.path.dirname(G.ACTS), 'package_index', 'hashes-scr-bo7.cdb')
if r['ok'] and not os.path.isfile(names):      # without its name lists the compiler reads every BO7 function back as unknown
    r.update(ok=False, link='could not be checked', detail='the name lists of the compiler are missing: %s' % names)
elif r['ok']:
    try:
        c = P.check(r['gscc'], work=work)
        miss = ['%s (%s)' % (m['call'], m['why']) for m in c['missing']]
        r['link'] = 'ok, %d calls' % c['calls'] if not miss and c['calls'] else 'missing: ' + '; '.join(miss[:8]) if miss else 'nothing was read'
        if miss or not c['calls']:
            r.update(ok=False, detail='BO7 would refuse this script: ' + r['link'])
    except Exception as e:  # noqa: BLE001
        r.update(ok=False, link='could not be checked: %s' % e, detail='the link check did not run: %s' % e)
if r['ok'] or r.get('gscc'):
    b = open(r['gscc'], 'rb').read() if r.get('gscc') else b''
    r['gscc_sha256'], r['name_hash'] = hashlib.sha256(b).hexdigest(), b[8:16][::-1].hex()
    if b and not any(b[8:16]):
        r.update(ok=False, detail='the compiled script has no name inside, Kronos would not find it')
r['seconds'] = round(time.time() - t0, 1)
with open(out + '.tmp', 'w', encoding='utf-8') as f:
    json.dump(r, f, indent=1)
os.replace(out + '.tmp', out)
print(json.dumps(r))
sys.exit(0 if r['ok'] else 1)
