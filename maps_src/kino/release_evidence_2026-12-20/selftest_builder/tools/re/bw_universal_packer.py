# TEST STUB ONLY (staged test tree): writes a fake fastfile + registration report. Never install.
import argparse, json, os
ap = argparse.ArgumentParser(); ap.add_argument('cmd'); ap.add_argument('--map'); ap.add_argument('--stage'); ap.add_argument('--name'); ap.add_argument('--resume', action='store_true')
a = ap.parse_args()
reg = os.path.join(a.stage, 'build', 'register'); os.makedirs(os.path.join(reg, 'fastfiles'), exist_ok=True)
os.makedirs(os.path.join(a.stage, 'build', 'x00001'), exist_ok=True)
open(os.path.join(reg, 'fastfiles', a.name + '.ff'), 'wb').write(b'IWffa100test')
casts = sorted(f[:-5] for f in os.listdir(os.path.join(a.stage, 'casts')))
drop = int(os.environ.get('BW_STUB_DROP', '0'))
names = casts[:len(casts) - drop]
json.dump({'names': names, 'scriptStringsAdded': len(names)}, open(os.path.join(reg, 'model-registration-report.json'), 'w'))
