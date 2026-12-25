r"""own_map_mini.py (12-04): the minimap picture of an own map (tools\bo3_own_map.py), out of the map itself: rooms, walls, doors with price, perks, box, Pack-a-Punch, guns.

  py -3.12 tools\own_map_mini.py zm_harvest_feast          -> E:\zm_bo7_custom_ff\_own\<map>\images\bw_own_<map>_mini.png + recipe 'mini'

One picture for the whole map (upper floors are lighter). North (+y) is up. Pixel = ((x - x0) * s, (y1 - y) * s)."""
import json, os, sys
import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont
OUT = r'E:\zm_bo7_custom_ff\_own'
PX = 1024
BACK, LOW, HIGH, WALL = (3, 5, 9, 255), (18, 25, 38), (62, 74, 92), (200, 208, 220, 255)
KIND = {'pap': ((190, 90, 255), 'PaP'), 'perk': ((40, 210, 255), ''), 'box': ((255, 220, 40), 'BOX'), 'wallbuy': ((255, 140, 30), ''), 'gum': ((255, 110, 180), 'GUM')}


def font(n):
    for f in ('arialbd.ttf', 'arial.ttf'):
        try:
            return ImageFont.truetype(f, n)
        except OSError:
            pass
    return ImageFont.load_default()


def own(to):
    """a map can bring a picture of its own, with the same frame of places: <images>/../own_mini/<map>.mini.json + the picture (Toontown maps). -> row or None"""
    d = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(to))), 'own_mini')
    j = [f for f in (os.listdir(d) if os.path.isdir(d) else ()) if f.endswith('.mini.json')]
    if len(j) != 1:
        return None
    with open(os.path.join(d, j[0]), encoding='utf-8') as h:
        q = json.load(h)
    img = os.path.splitext(os.path.basename(to))[0]
    with Image.open(os.path.join(d, q['img'] + '.png')) as im:
        if im.size != (q['px'], q['px']) or not all(isinstance(q[k], (int, float)) for k in ('x0', 'y1', 's')) or len(q['b']) != 4:
            raise ValueError('own_mini: the picture and its row do not fit')
        im.convert('RGBA').save(to)
    return {**{k: q[k] for k in ('px', 'x0', 'y1', 's', 'b')}, 'img': img, **{k: q[k] for k in ('zoom', 'frame') if q.get(k)}}


def make(r, plan, to):
    """r = recipe, plan = solid.json -> data for the Lua; writes the picture"""
    q = own(to)
    if q:
        return q
    c = []
    for q in plan['points']:
        c.append(q[:3])
    c = np.array(c, float)
    boxes = []
    for kind, x, y, z, pitch, yaw, roll in plan['floors']:                        # a floor piece: its three sides from the list, turned the way BO7 turns it
        boxes.append((x, y, z, plan['tiles'][kind], pitch, yaw, roll))
    lo, hi = c[:, :2].min(0) - 160, c[:, :2].max(0) + 160
    side = float(max(hi - lo)) * 1.04
    mid = (lo + hi) / 2
    x0, y1, s = float(mid[0] - side / 2), float(mid[1] + side / 2), PX / side
    P = lambda x, y: ((x - x0) * s, (y1 - y) * s)
    img = Image.new('RGBA', (PX, PX), BACK)
    d = ImageDraw.Draw(img)
    z0, z1 = float(c[:, 2].min()), float(c[:, 2].max())
    rooms = Image.new('L', (PX, PX), 0)
    dr = ImageDraw.Draw(rooms)
    for x, y, z, size, pitch, yaw, roll in sorted(boxes, key=lambda b: b[2]):
        m = turn(pitch, yaw, roll) @ np.diag(np.array(size, float) / 2)
        pts = [P(x + a, y + b) for a, b in hull([(float((m @ np.array(k))[0]), float((m @ np.array(k))[1])) for k in CORNERS])]
        if len(pts) < 3:
            continue
        f = 0 if z1 - z0 < 60 else min(1, max(0, (z + 20 - z0) / (z1 - z0)))
        d.polygon(pts, fill=tuple(int(a + (b - a) * f) for a, b in zip(LOW, HIGH)) + (255,))
        dr.polygon(pts, fill=255)
    rooms = rooms.filter(ImageFilter.MaxFilter(13)).filter(ImageFilter.MinFilter(13))
    edge = np.asarray(rooms.filter(ImageFilter.MaxFilter(7))).astype(int) - np.asarray(rooms)
    a = np.asarray(img).copy()
    solid = np.asarray(img.filter(ImageFilter.MaxFilter(13)))                     # small gaps between the pieces take the colour beside them
    gap = (np.asarray(rooms) > 128) & (a[..., :3] == BACK[:3]).all(-1)
    a[gap] = solid[gap]
    a[edge > 128] = WALL                                                          # the outline of the rooms
    img = Image.fromarray(a)
    d = ImageDraw.Draw(img)
    big, small = font(26), font(20)

    def word(x, y, t, f, col):
        w = d.textlength(t, font=f)
        d.text((min(PX - w - 4, max(4, x - w / 2)), y), t, font=f, fill=col + (255,), stroke_width=3, stroke_fill=(0, 0, 0, 255))
    for q in r.get('doors') or ():
        o = (q.get('openings') or [None])[0]
        x, y = P(*(o['pos'][:2] if o else q['at'][0][:2]))
        w = (o['width'] if o else 160) * s / 2
        along = (o or {}).get('along', 'x')
        d.line([(x - w, y), (x + w, y)] if along == 'x' else [(x, y - w), (x, y + w)], fill=(255, 120, 30, 255), width=9)
        word(x, y + 6, str(q.get('cost') or ''), small, (255, 190, 120))
    for q in r.get('props') or ():
        k = KIND.get(q.get('kind'))
        if not k:
            continue
        x, y = P(*q['pos'][:2])
        n = 6 if q['kind'] == 'wallbuy' else 12
        d.ellipse((x - n, y - n, x + n, y + n), fill=k[0] + (255,), outline=(0, 0, 0, 255), width=2)
        t = k[1] or (str(q.get('name') or q.get('what') or '')[:12] if q['kind'] == 'perk' else '')
        if t:
            word(x, y + 12, t, big if q['kind'] != 'perk' else small, k[0])
    if r.get('power'):
        x, y = P(*r['power']['pos'][:2])
        d.polygon([(x - 4, y - 15), (x + 9, y - 15), (x + 2, y - 3), (x + 11, y - 3), (x - 7, y + 16), (x - 1, y + 2), (x - 10, y + 2)], fill=(90, 255, 120, 255), outline=(0, 0, 0, 255))
        word(x, y + 16, 'POWER', big, (90, 255, 120))
    img.save(to)
    return {'img': os.path.splitext(os.path.basename(to))[0], 'px': PX, 'x0': round(x0, 1), 'y1': round(y1, 1), 's': round(s, 6),
            'b': [float(v) for v in (*lo, *hi)]}


CORNERS = [(a, b, c) for a in (-1, 1) for b in (-1, 1) for c in (-1, 1)]


def turn(pitch, yaw, roll):
    """the engine's angles -> matrix (columns forward, left, up)"""
    p, y, r = np.radians((pitch, yaw, roll))
    z = np.array([[np.cos(y), -np.sin(y), 0], [np.sin(y), np.cos(y), 0], [0, 0, 1]])
    q = np.array([[np.cos(p), 0, np.sin(p)], [0, 1, 0], [-np.sin(p), 0, np.cos(p)]])
    x = np.array([[1, 0, 0], [0, np.cos(r), -np.sin(r)], [0, np.sin(r), np.cos(r)]])
    return z @ q @ x


def hull(p):
    p = sorted(set((round(a, 3), round(b, 3)) for a, b in p))

    def half(q):
        o = []
        for c in q:
            while len(o) > 1 and (o[-1][0] - o[-2][0]) * (c[1] - o[-2][1]) - (o[-1][1] - o[-2][1]) * (c[0] - o[-2][0]) <= 0:
                o.pop()
            o.append(c)
        return o
    return half(p)[:-1] + half(p[::-1])[:-1]


def lua_pack(m, r):
    q = r['mini']
    t = str(r.get('title', m)).upper().replace('"', '').replace(chr(92), '').encode('ascii', 'ignore').decode()
    more = ', zoom = %g' % q['zoom'] if q.get('zoom') else ''
    if q.get('frame'):
        more += ', frame = { %s }' % ', '.join('%s = 0x%06x' % (k, int(v)) for k, v in q['frame'].items() if k.isalpha())
    return '["%s"] = { title = "%s", sheets = { { img = "%s", px = %d, x0 = %s, y1 = %s, s = %s, b = { %s }, lv = "0"%s } } },' % (
        m, t, q['img'], q['px'], q['x0'], q['y1'], q['s'], ', '.join(map(str, q['b'])), more)


def main(m):
    f = os.path.join(OUT, m)
    with open(f + '/recipe.json', encoding='utf-8') as h:
        r = json.load(h)
    with open(f + '/solid.json') as h:
        plan = json.load(h)
    os.makedirs(f + '/images', exist_ok=True)
    r['mini'] = make(r, plan, f + '/images/bw_own_%s_mini.png' % m)
    with open(f + '/recipe.json', 'w', encoding='utf-8') as h:
        json.dump(r, h, indent=1)
    print(r['mini'])


if __name__ == '__main__':
    for x in sys.argv[1:]:
        main(x)
