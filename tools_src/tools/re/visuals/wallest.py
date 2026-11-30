import json, sys, math, collections, statistics
p = json.load(open(sys.argv[1], encoding='utf-8'))
walls = [w for w in p['walls'] if w.get('purpose') in ('wall', 'block', 'platform', 'door', None)]
print('walls', len(p['walls']), 'used', len(walls), collections.Counter(w.get('purpose') for w in p['walls']))
G = 16
byroom = collections.defaultdict(list)
for w in walls:
    byroom[w['room']].append(w)
heights = []
res = {}
for room, ws in byroom.items():
    cells = set()
    for w in ws:
        cx, cy, cz = w['center']; hx, hy, hz = w['half']
        heights.append(2 * hz)
        a = math.radians(w.get('yaw', 0) or 0)
        # axis-aligned approx of the rotated footprint
        ex = abs(hx * math.cos(a)) + abs(hy * math.sin(a)); ey = abs(hx * math.sin(a)) + abs(hy * math.cos(a))
        for ix in range(int((cx - ex) // G), int((cx + ex) // G) + 1):
            for iy in range(int((cy - ey) // G), int((cy + ey) // G) + 1):
                cells.add((ix, iy))
    edge = 0
    for (x, y) in cells:
        for d in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            if (x + d[0], y + d[1]) not in cells:
                edge += 1
    perim = edge * G
    res[room] = (len(ws), perim)
tot_perim = sum(v[1] for v in res.values())
print('rooms with walls', len(res), 'total exposed perimeter', int(tot_perim), 'units')
print('wall height median', statistics.median(heights), 'max', max(heights))
for pw in (96, 128, 192, 256):
    per = [math.ceil(v[1] / pw) for v in res.values()]
    print(f'panel {pw:3d}: total {sum(per):5d}  per room median {statistics.median(per):5.0f}  p90 {sorted(per)[int(len(per)*0.9)]:4d}  max {max(per):4d}')
# one panel per side-facing wall box (simple rule): boxes count
per = [v[0] for v in res.values()]
print('boxes per room median', statistics.median(per), 'p90', sorted(per)[int(len(per)*0.9)], 'max', max(per))
