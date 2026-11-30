import json, sys, re
props = json.load(open(sys.argv[1], encoding='utf-8'))
rx = re.compile(sys.argv[2])
rows = []
for n, p in props.items():
    if not rx.search(n):
        continue
    s = sorted(p['size'])
    # wall-like: thin (min <= 16), two big sides
    if s[0] <= float(sys.argv[3]) and s[1] >= 64 and s[2] >= 90:
        rows.append((s[1] * s[2], n, 'x'.join(str(int(v)) for v in p['size']), p.get('zone'), p.get('tris'), p.get('kind')))
rows.sort(reverse=True)
for r in rows[:int(sys.argv[4])]:
    print(f"{r[1]:60s} {r[2]:14s} {str(r[3]):22s} tris={r[4]} {r[5]}")
print(len(rows))
