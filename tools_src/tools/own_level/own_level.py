"""own_level.py (Claude 2, thread e0bd3fb1, 2026-12-24): one of our maps on a level of its OWN, no BO7 map under it. OFFLINE, new files only.

Called by bw_own_level.make().

The map keeps its place in the world, so its rooms, things, doors and walk points stay exactly as they are in the game now.
1. the empty level under the map's own name (empty_host.py)
2. the map's own floor, the boxes that are in the game now (bw_host_<short>_floor), goes INTO the level's main file, where every BO7 map has its floors:
   a map of ONE square takes the place of the studio's floor file 528 (same number of files, nothing grows), its square also gets the plate where BO7 makes a zombie;
   a map of more squares gets one more file for each, and the plate stays on 528
3. THE LIST OF FLOORS in col_map (floor_list.py, chat thread dd843cc6): square, number and size for every floor, and the picture of 32 x 32 bits at 0xdc. In every BO7 map
   both name exactly the squares that have a floor file, sorted; a floor that is not in the list was never seen to hold a player
Then everything is read again from the disk: list = bits = floor files, boxes unchanged, every start place stands on a floor. Exit 0 = PASS. Never loaded in BO7."""
import hashlib, json, os, re, shutil, struct, sys
import _place
import empty_host as X
E, N, I, W, B, ST, V = X.E, X.N, X.I, X.W, X.B, X.ST, X.V
MASK = 0xdc
sha = lambda p: hashlib.sha256(open(p, 'rb').read()).hexdigest()


def squares(c):
    return {r * 32 + k for r in range(32) for k in range(32) if struct.unpack_from('<I', c, MASK + 4 * r)[0] >> (31 - k) & 1}


def col(z):
    a = z.of('col_map')[0]; return a, bytes(z.b[a['offset']:a['offset'] + a['size']])


def floor_files(z):
    return {struct.unpack_from('<I', z.b, t['offset'] + 0x38)[0]: struct.unpack_from('<I', z.b, t['offset'] + 0x54)[0] for t in z.of('collisiontile')}


def tile_of(like, cell, bodies, src, names, order):
    """a floor file of our boxes for one square; names = (name, content a, content b)"""
    bodies = [dict(b) for b in bodies]; nodes, home = B.tree([B.room(b) for b in bodies]); half = X.TILE / 2
    for b, h in zip(bodies, home): b['tree_node'] = h
    c = [(cell % 32 - 16) * X.TILE + half, (cell // 32 - 16) * X.TILE + half]
    for b in bodies:
        r = B.room(b)
        if any(r[1][k] * B.UNIT <= c[k] - half or r[0][k] * B.UNIT >= c[k] + half for k in (0, 1)): raise SystemExit('a box is outside of square %d' % cell)
    return {**src, 'name_hash': names[0], 'content_hash_a': names[1], 'content_hash_b': names[2], 'build_hash': N.BASE_KEY, 'tile': cell, 'centre': c, 'order_in_map': order, 'bodies': bodies, 'tree': nodes}


def compass(raw, name):
    """the small map picture and its material: every BO7 map has them as compass_map_<map name>, the studio's still had the studio's name (found by chat thread dd843cc6)"""
    old, new = (N.xhash('compass_map_' + s) & (N.BIT63 - 1) for s in (X.STUDIO, name)); n = 0
    for f in (0, N.BIT63):
        k = struct.pack('<Q', old | f); n += raw.count(k); raw = raw.replace(k, struct.pack('<Q', new | f))
    if n != 4: raise SystemExit('the small map picture is named %d times, 4 expected' % n)
    return raw, new


def plain(d):
    """a floor file without the text "base" of its own"""
    return d[:0x20] + struct.pack('<Q', N.BASE_KEY) + d[0x28:0x80] + d[0x85:] if struct.unpack_from('<Q', d, 0x20)[0] == N.BASE_KEY | 1 << 60 else d


def put(raw, z, changed, added):
    """the zone with new bytes for some parts {index: bytes} and more floor files [bytes]; all floor files stand one after another, sorted by square as in every BO7 map.
    The first one brings the text "base" along, the others only point at it"""
    A = z.assets; at = A[0]['offset'] - 16 * len(A); n = len(A); head = bytearray(raw[:at]); k = max(i for i, a in enumerate(A) if a['type'] == 'collisiontile')
    if struct.unpack_from('<I', head, 0x10)[0] != n or struct.unpack_from('<II', head, 0x20) != ((n + 31) // 32, n): raise SystemExit('the head of the file looks different')
    m = n + len(added); struct.pack_into('<I', head, 0x10, m); struct.pack_into('<II', head, 0x20, (m + 31) // 32, m)
    row = [raw[at + 16 * i:at + 16 * i + 16] for i in range(n)]; data = [changed.get(i, raw[a['offset']:a['offset'] + a['size']]) for i, a in enumerate(A)]
    where = [i for i, a in enumerate(A) if a['type'] == 'collisiontile']
    if where != list(range(where[0], k + 1)): raise SystemExit('the floor files do not stand together')
    tiles = sorted([data[i] for i in where] + added, key=lambda d: struct.unpack_from('<I', d, 0x38)[0]); define = N.BASE_KEY | 1 << 60
    for i, d in enumerate(tiles):
        has = struct.unpack_from('<Q', d, 0x20)[0]
        if has not in (define, N.BASE_KEY) or (has == define and d[0x80:0x85] != b'base' + bytes(1)): raise SystemExit('a floor file names its group in another way')
        d = plain(d); tiles[i] = d if i else N.define_base(bytes(d))
    row[where[0]:k + 1] = [row[k]] * len(tiles); data[where[0]:k + 1] = tiles
    return bytes(head) + b''.join(row) + b''.join(data)


def finish(ff, name, raw2):
    """like X.finish, for a file that has more parts than before: the list of parts in the manifest is written new"""
    import bo7_manifest_fb as M, xxhash
    b, p, r, z = X.open_zone(ff); z2 = I.Zone(raw2); recs, meta = M.decode(p['blob']); old = {(q[0], q[1]): q for q in recs}
    if [(q[0], q[1]) for q in recs] != [(a['name'], recs[i][1]) for i, a in enumerate(z.assets)] or len(recs) != len(z.assets): raise SystemExit('the list of parts in the manifest looks different')
    kind = {a['type']: recs[i][1] for i, a in enumerate(z.assets)}; blob = M.encode([(a['name'], kind[a['type']], a['size'], *(old.get((a['name'], kind[a['type']]), (0, 0, 0, None, None))[3:])) for a in z2.assets], meta)
    ents = W.with_manifest_entry([(i, xxhash.xxh3_64_digest(raw2)[::-1] if i == 0xb1eb41e6 else d) for i, d in p['tafa']], blob)
    less = sum(t['size'] + 64 for t in z.of('gfxumbratome')) if not z2.of('gfxumbratome') else 0      # what was taken out may have stood in another block of memory than the new floors
    hdr = bytearray(N.grow_blocks(b[:0xE0], len(raw2) - len(r) + less)); struct.pack_into('<Q', hdr, 0x38, len(raw2)); N._block_guard(raw2, name)
    nb = W.write(raw2, name, bytes(hdr), ents, p['signature'], blob, bytes(b[p['fs_at']:p['fs_at'] + W.CHUNK]))
    bad = N.smz_admission(nb, name) + N.game_admission(nb) + [k for k, v in W.verify(nb)[0].items() if not v]
    if bad or W.raw_of(nb, W.parse(nb), E.OODLE) != raw2: raise SystemExit('REFUSED: %s' % bad)
    open(ff, 'wb').write(nb)


def main(own, name, title, src, start_places, out, empty=None):
    """src = the finished floor pack (boxes, world places); start_places = [(x, y, z)] in the world"""
    import floor_list as FL, no_tome
    X.N_COLL = src
    if os.path.exists(out): raise SystemExit('the folder is there already')
    if not empty:
        empty = out + '_empty'; X.main(name, empty)
    os.makedirs(out + '/level'); shutil.copytree(empty + '/map', out + '/level/map'); j = json.load(open(empty + '/mod.json', encoding='utf-8'))
    if j['own_map']['name'] != name: raise SystemExit('the empty level is %s, not %s' % (j['own_map']['name'], name))
    j['name'], j['description'] = '%s on its own map' % title, '%s as the map %s, with no BO7 map under it. Offline and private only. Never played yet.' % (title, name); j['own_map']['display_name'] = title
    json.dump(j, open(out + '/level/mod.json', 'w', encoding='utf-8'), indent=1)
    T = {t['tile']: t for t in V.tiles_of(src)}; cells = sorted(T); ff = '%s/level/map/%s.ff' % (out, name)
    _b, _p, raw, z = X.open_zone(ff); raw, small = compass(raw, name); raw, gone = no_tome.without_tome(raw, I.Zone(raw)); z = I.Zone(raw); a, c = col(z); rows = ST.table(ff, E.OODLE); g = ST.ground(rows); A = z.assets
    studio = {struct.unpack_from('<I', z.b, t['offset'] + 0x38)[0]: (i, bytes(z.b[t['offset']:t['offset'] + t['size']])) for i, t in enumerate(A) if t['type'] == 'collisiontile'}
    if sorted(studio) != [496, 528] or set(cells) & set(studio): raise SystemExit('squares: studio %s, map %s' % (sorted(studio), cells))
    solid = {k: ST.for_host(t['bodies'], rows)[0] for k, t in T.items()}; kept = B.decode(studio[528][1]); one = len(cells) == 1; at, size = X.PLATE
    if one:                                                # the zombies' plate comes along, same height, same place inside the square
        k = cells[0]; at = tuple(q + d for q, d in zip(at, ((k % 32 - 16) * X.TILE, (k // 32 - 16) * X.TILE, 0)))
        solid[k] = solid[k] + [{**kept['bodies'][0], 'surface': g, 'place': [B.f32(q / B.UNIT) for q in at]}]
        if V.top([{**T[k]}], at[0], at[1], 200) is not None: raise SystemExit('something of the map stands at the place of the plate')
    files = {k: B.encode(tile_of(studio[528][1], k, solid[k], next(iter(T.values())), struct.unpack_from('<Q8xQQ', studio[528][1], 0) if one else N.tile_names(name, k), 1)) for k in cells}
    if not one: files[528] = studio[528][1]
    # 496 is the studio's own floor made of triangles: its line in the list stays as it is, only its number can change
    was = FL.read(c); e = was['shapeIndices'].index(496); six = [k for k in was if isinstance(was[k], list) and k in (*FL.INTS.values(), 'minMaxes')]
    new, order = FL.set_floors(c, {**files, 496: dict(boxes=1, lo=(0, 0, 0), hi=(1, 1, 1), contents=FL.PLAYER)})
    now = FL.read(new)
    for k in six: now[k][order[496]] = was[k][e]
    new = FL.write(new, now); d = bytearray(new); world = list(struct.unpack_from('<6f', d, 0x78))      # the edge of the world: not nearer than the map
    for n in cells:
        x, y = (n % 32 - 16) * 8192., (n // 32 - 16) * 8192.; world[0] = min(world[0], x); world[1] = min(world[1], y); world[3] = max(world[3], x + 8192); world[4] = max(world[4], y + 8192)
    struct.pack_into('<6f', d, 0x78, *world)
    files = {k: FL.number(f, order[k]) for k, f in {**files, 496: studio[496][1]}.items()}
    changed = {A.index(a): bytes(d), studio[496][0]: files[496], studio[528][0]: files[cells[0] if one else 528]}; added = [] if one else [files[k] for k in cells]
    raw2 = put(raw, z, changed, added); finish(ff, name, raw2)
    # everything again from the disk
    _b, _p, _raw, z = X.open_zone(ff); a, c = col(z); back = []; bad = []; numbers = {}
    for t in z.of('collisiontile'):
        d = bytes(z.b[t['offset']:t['offset'] + t['size']]); k, n = struct.unpack_from('<I', d, 0x38)[0], struct.unpack_from('<I', d, 0x54)[0]; numbers[k] = n
        if k != 496: back.append(B.decode(plain(d)))
    want = sorted([496, *([] if one else [528]), *cells])
    if list(numbers) != want: bad.append('the floor files are not sorted: %s' % list(numbers))
    if sorted(numbers) != want or squares(c) != set(want): bad.append('square map: files %s, bits %s' % (sorted(numbers), sorted(squares(c))))
    if [numbers[k] for k in want] != list(range(1, len(want) + 1)) or FL.check(c, numbers): bad.append('list of floors: %s %s' % (numbers, FL.check(c, numbers)))
    if not all(ST.solid(ST.table(ff, E.OODLE), b['surface']) for t in back for b in t['bodies']): bad.append('surface')
    clean = lambda L: [{k: v for k, v in b.items() if k not in ('surface', 'tree_node')} for b in L]
    for t in back:
        if t['tile'] in T and clean(t['bodies'][:len(T[t['tile']]['bodies'])]) != clean(T[t['tile']]['bodies']): bad.append('boxes of square %d' % t['tile'])
    st = dict(world=[tuple(q) for q in start_places]); stand = [V.top(back, *q) for q in st['world']]; off = [(q, h) for q, h in zip(st['world'], stand) if h is None or not -8 <= q[2] - h <= 64]
    if off or not st['world']: bad.append('start places without a floor: %s' % off)
    if V.top(back, at[0], at[1], 40) != 0: bad.append('the plate for the zombies: %s' % V.top(back, at[0], at[1], 40))
    same = [(x['type'], x['name']) for x in z.assets if x['type'] != 'collisiontile'] == [(x['type'], x['name']) for x in A if x['type'] != 'collisiontile']
    if sorted(x['type'] for x in z.assets if x['name'] == small) != ['image', 'material']: bad.append('small map picture')
    if z.of('gfxumbratome') or no_tome.without_tome(bytes(z.b), z)[1]: bad.append('visibility data of the studio')
    if not same or len(z.assets) != len(A) + len(added): bad.append('the list of parts')
    r = dict(level='offline only, never loaded in BO7', own=own, map=name, squares=cells, list_of_floors=want, boxes=sum(len(T[k]['bodies']) for k in cells), surface=g, plate=at, floor_file_used=sha(src), empty_level=empty, world=list(struct.unpack_from('<6f', c, 0x78)),
             parts=[len(A), len(z.assets)], studio_visibility_taken_out=len(gone), start_places=st['world'], floors_under_them=stand,
             files={k: sha(out + '/' + k) for k in ['level/mod.json', *('level/map/' + f for f in sorted(os.listdir(out + '/level/map')))]}, bad=bad, result='FAIL' if bad else 'PASS')
    json.dump(r, open(out + '/report.json', 'w', encoding='utf-8'), indent=1); return r
