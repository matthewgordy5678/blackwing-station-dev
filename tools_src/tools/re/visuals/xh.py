import sys, json, os, glob, itertools

def xh(s):
    h = 0x47F5817A5EF961BA
    for c in s.lower().replace(chr(92), '/').encode():
        h ^= c
        h = (h * 0x100000001b3) & 0xFFFFFFFFFFFFFFFF
    return h & 0x7FFFFFFFFFFFFFFF

if __name__ == '__main__' and sys.argv[1] == 'hash':
    for s in sys.argv[2:]:
        print('%016x' % xh(s), s)
    sys.exit()

# guess mode: for every exported material with an unnamed albedo (0x47) / normal (0x48),
# try common IW naming patterns built from the material and model names.
roots = sys.argv[2:]
targets = {}
for r in roots:
    for f in glob.glob(os.path.join(r, '**', '*.materials.json'), recursive=True):
        try:
            m = json.load(open(f, encoding='utf-8'))
        except Exception:
            continue
        model = os.path.basename(os.path.dirname(f))
        for mat in m.get('materials', []):
            for s in mat.get('sources', []):
                n = os.path.splitext(os.path.basename(s['path']))[0]
                if n.startswith('ximage_') and s['semantic'] in ('0x00000047', '0x00000048'):
                    h = int(n[7:], 16)
                    targets.setdefault(h, set()).add((model, mat['name'], s['semantic']))
print('targets', len(targets))
suff = ['', '_c', '_col', '_color', '_albedo', '_d', '_diffuse', '_n', '_nml', '_nog', '_gnm', '_g', '_s', '_bc', '_base', '_alb', '_c_01', '_01_c', '_cm', '_nm']
pre = ['', '~', 'i_', 'm_', 'mtl_', 'c_', 't_', '$']
hits = []
for h, uses in targets.items():
    bases = set()
    for model, mat, sem in uses:
        mm = mat.split('/', 1)[-1]
        for b in (mm, model, mm.replace('mtl_', ''), mm.replace('mtl_', '', 1)):
            bases.add(b)
    found = None
    for b in bases:
        for p in pre:
            for s in suff:
                if xh(p + b + s) == h:
                    found = p + b + s
                    break
            if found: break
        if found: break
    if found:
        hits.append((found, sorted(uses)[0]))
print('hits', len(hits))
for f, u in hits[:60]:
    print(f, u)
