"""empty_host.py (Claude 2, 2026-12-24): the empty level a ported map starts on when Kronos needs a level to begin with. OFFLINE, new files only.

   py -3.15 -B empty_host.py <zm_bw_name> <new folder> [--package <bw_port map folder>] [--at X Y Z]

No Zombies map of BO7 is used. The base is BO7's empty studio (mp_sat_green_screen), copied under the map's own name:
  1. all six files get the own name, inside too (build_empty.py, fix_names.py of staged/own_map_empty_1222)
  2. the studio's floor file of square 528 is replaced by one plate where BO7 makes a zombie before the script sets it to its place, with a ground number that is
     solid in THIS map's table (bo7_shape_tags). Square 496 has another kind of record in front, which we can not write yet: it stays and is listed
  3. the trigger, flag, bomb, zone and helicopter names of the studio's Multiplayer modes get names nobody asks for (same length, same place in the file)
What can not be taken out by a checked way is LISTED in empty_host_manifest.json, never hidden. --package: does the map meet anything that is left?
The name must stand in the owner's list (host_map_registry.json) and the list must be free of conflicts, else it stops.
Exit 0 = nothing left touches the map, 1 = something does, else refused. Nothing is installed, BO7 is not started, the game files are only read."""
import collections, hashlib, json, os, re, struct, sys
import _place as L_
import build_empty as E, fix_names as F
import bw_host_registry as R
N, I, W = E.N, E.I, E.W
import bo7_collision_boxes as B, bo7_shape_tags as ST
STUDIO, TILE = E.OLD, 8192
PLATE = (2136, 1000, -32), (2048, 1990, 64)
KEEP = {'airstrikeheight', 'camera_intro_start', 'camera_intro_end'}          # heights and cameras BO7 may ask for by name; they stop, draw and spawn nothing
STOCK = re.compile(rb'(?<![a-z0-9_])(?:zm|mp|cp)_sat_[a-z0-9_]+')
VOLUME = {'trigger_multiple', 'trigger_use_touch', 'trigger_radius', 'trigger_hurt'}
START = re.compile(r'player_start|spawn|intermission')
CLEAR = 512                                                                    # a map has to stay this far from anything that is left


def open_zone(path):
    b = open(path, 'rb').read(); p = W.parse(b); raw = W.raw_of(b, p, E.OODLE)
    return b, p, raw, I.Zone(raw)


def ents_of(z):
    a = z.of('map_game_objects')[0]
    return a, I.decode_entities(z.b, next(q for q in z.parts(a) if q[0] == 'array' and q[2] == 0x60)[1])


def plate_tile(like, cell, at, size, ground):
    """a floor file with one box in place of the studio's: names, group and number in the list stay those of the studio's file"""
    h = struct.unpack_from('<Q8xQQQ', like, 0)
    if h[3] != N.BASE_KEY: raise SystemExit('the stock floor file names its group in another way: %016x' % h[3])
    col, row = cell % 32 - 16, cell // 32 - 16
    centre = [(col + .5) * TILE, (row + .5) * TILE]
    src = V.tiles_of(N_COLL)[0]; one = src['bodies'][0]
    b = {**one, 'surface': ground, 'rotation': [0.0, 0.0, 0.0, 1.0], 'scale': [1.0] * 3, 'place': [B.f32(x / B.UNIT) for x in at], 'half_size': [B.f32(x / 2 / B.UNIT) for x in size]}
    if any(abs(p - c) + s / 2 > TILE / 2 for p, c, s in zip(at, centre, size)): raise SystemExit('the plate is not in square %d' % cell)
    nodes, home = B.tree([B.room(b)]); b['tree_node'] = home[0]
    return {**src, 'name_hash': h[0], 'content_hash_a': h[1], 'content_hash_b': h[2], 'build_hash': h[3], 'tile': cell, 'centre': centre, 'order_in_map': struct.unpack_from('<I', like, 0x54)[0], 'bodies': [b], 'tree': nodes}


import giant_walk_verify as V                                                  # tiles_of: reads the boxes of a finished floor pack
N_COLL = None                                 # a finished floor pack made of boxes, set by own_level.main; only the layout of one box record is taken from it


def strip(ff, name):
    b, p, raw0, z = open_zone(ff); raw, muted = bytearray(raw0), {}
    a, X = ents_of(z)
    for t in sorted({e['targetname'] for e in X if e.get('targetname')} - KEEP):
        k = b'\0' + t.encode() + b'\0'; at, n = a['offset'], 0
        while (at := raw.find(k, at, a['offset'] + a['size'])) >= 0:
            raw[at + 1:at + 3] = b'bw' if not t.startswith('bw') else b'xx'; n += 1; at += 1
        if not n: raise SystemExit('entity name not found in the file: ' + t)
        muted[t] = n
    new = {}; c = z.of('col_map')[0]; ground = ST.ground(ST.read(bytes(z.b[c['offset']:c['offset'] + c['size']])))
    for t in z.of('collisiontile'):
        like = bytes(z.b[t['offset']:t['offset'] + t['size']]); cell = struct.unpack_from('<I', like, 0x38)[0]
        if cell not in (496, 528): raise SystemExit('unknown floor square %d' % cell)
        if cell == 528: new[t['name']] = B.encode(plate_tile(like, cell, *PLATE, ground))
    raw2 = N.splice(bytes(raw), z.assets, new); z2 = I.Zone(raw2)
    if [(x['type'], x['name']) for x in z2.assets] != [(x['type'], x['name']) for x in z.assets]: raise SystemExit('the list of parts changed')
    return raw2, muted


def finish(ff, name, raw2):
    import xxhash, bo7_manifest_fb as M
    b, p, _r, _z = open_zone(ff); z2 = I.Zone(raw2); blob = p['blob']
    if blob:
        recs, meta = M.decode(blob); recs = [x[:2] + (a['size'],) + tuple(x[3:]) for x, a in zip(recs, z2.assets)]; blob = M.encode(recs, meta)
    ents = [(i, xxhash.xxh3_64_digest(raw2)[::-1] if i == 0xb1eb41e6 else d) for i, d in p['tafa']]
    if blob: ents = W.with_manifest_entry(ents, blob)
    hdr = bytearray(N.grow_blocks(b[:0xE0], len(raw2) - len(_r))); struct.pack_into('<Q', hdr, 0x38, len(raw2)); N._block_guard(raw2, name)
    nb = W.write(raw2, name, bytes(hdr), ents, p['signature'], blob, bytes(b[p['fs_at']:p['fs_at'] + W.CHUNK]))
    bad = N.smz_admission(nb, name) + N.game_admission(nb) + [k for k, v in W.verify(nb)[0].items() if not v]
    if bad or W.raw_of(nb, W.parse(nb), E.OODLE) != raw2: raise SystemExit('REFUSED: %s' % bad)
    open(ff, 'wb').write(nb)


def left(folder, name):
    """what the finished files still carry, read again from the disk"""
    _b, _p, raw, z = open_zone('%s/map/%s.ff' % (folder, name)); _a, X = ents_of(z); c = collections.Counter(a['type'] for a in z.assets)
    rows = [dict(kind=e.get('classname'), name=e.get('targetname'), model=e.get('model'), origin=e.get('origin')) for e in X if e.get('classname') != 'worldspawn']
    floors = []
    for t in z.of('collisiontile'):
        d = bytes(z.b[t['offset']:t['offset'] + t['size']])
        try: q = B.decode(d)
        except B.NotBoxes as e:
            floors.append(dict(square=struct.unpack_from('<I', d, 0x38)[0], boxes=None, bytes=len(d), why="the studio's own small floor, size not readable: " + str(e))); continue
        rows_ = ST.read(bytes(z.b[(cm := z.of('col_map')[0])['offset']:cm['offset'] + cm['size']])); R = [B.room(x) for x in q['bodies']]
        floors.append(dict(square=q['tile'], boxes=len(R), holds_a_player=all(ST.solid(rows_, x['surface']) for x in q['bodies']), mins=[round(min(r[0][i] for r in R) * B.UNIT) for i in range(3)], maxs=[round(max(r[1][i] for r in R) * B.UNIT) for i in range(3)]))
    text = collections.Counter()
    for pre in N.PREFIXES:
        r = open_zone('%s/map/%s%s.ff' % (folder, pre, name))[2]
        for m in STOCK.finditer(r): text[pre + name + ': ' + m.group(0).decode()] += 1
    _b, _p, _r, s = open_zone('%s/map/srv_%s.ff' % (folder, name))
    return dict(worldspawns=sum(e.get('classname') == 'worldspawn' for e in X), entities=rows, floors=floors, stock_names_as_text=dict(text), drawn_parts={k: c[k] for k in ('gfx_map', 'xmodel', 'xmodelsurfs', 'scriptbrushmodel', 'material', 'image', 'decalvolumematerial', 'particlesystem')},
                light_parts={k: c[k] for k in ('lightstate', 'gfxumbratome', 'com_map', 'mapvoxelizedstateformat')}, walk_files={a['type']: a['size'] for a in s.assets if a['type'] in ('navmesh', 'aipaths', 'tacgraph')})


def meets(L, lo, hi):
    """things that are left inside the map or nearer than CLEAR"""
    near = lambda o: o and all(l - CLEAR <= x <= h + CLEAR for x, l, h in zip(o, lo, hi))
    out = ['entity %s %s at %s' % (e['kind'], e['name'], e['origin']) for e in L['entities'] if near(e['origin']) and e['name'] not in KEEP]
    out += ['floor of square %d' % f['square'] for f in L['floors'] if f['boxes'] and all(f['mins'][i] <= hi[i] + CLEAR and f['maxs'][i] >= lo[i] - CLEAR for i in range(3))]
    return out


def claim(name, path=None):
    """the line of this name in the owner's list; stops on any conflict. The list is only read here"""
    path = path or L_.REGISTRY; errors = R.validate_registry(path)
    if errors: raise SystemExit('the list of maps has a conflict, nothing built:\n' + '\n'.join(errors))
    line = [e for e in R.read(path)['entries'] if e['host_map_id'] == name]
    if not line: raise SystemExit('%s is not in the list of maps, nothing built' % name)
    return {k: line[0][k] for k in (*R.KEY, *R.UNIQUE_FIELDS, 'display_name')}


def main(name, out, package=None, at=None):
    if not re.fullmatch(r'zm_bw_[a-z0-9_]{1,40}', name): raise SystemExit('the name has to be zm_bw_<map>')
    entry = claim(name)
    if os.path.exists(E.COD + '/' + name + '.ff'): raise SystemExit('BO7 folder has a file of that name')
    if os.path.exists(out): raise SystemExit('the folder is there already')
    os.makedirs(out); E.build(out + '/_1', name)
    ff = '%s/_1/map/%s.ff' % (out, name); raw2, muted = strip(ff, name); finish(ff, name, raw2)          # before the names: fix_names wants the size list to be right
    F.main(out + '/_1', out + '/_2', STUDIO, name)
    import fix_ns                                      # the five scripts get the map's name inside too (DEV ERROR 0x962D5005, live 12-24 01:11)
    sf = '%s/_2/map/srv_%s.ff' % (out, name); raw3, inner = fix_ns.change(open_zone(sf)[2], name); finish(sf, 'srv_' + name, raw3)
    os.rename(out + '/_2/map', out + '/map'); os.replace(out + '/_2/mod.json', out + '/mod.json'); os.replace(out + '/_2/names_report.json', out + '/names_report.json')
    L = left(out, name); triggers = [e for e in L['entities'] if e['kind'] in VOLUME]
    man = dict(format='blackwing_empty_host/1', map=name, registry=dict(entry, note='zone_prefix and worldspawn_id belong to the package; this level holds only the name host_map_id'), zones=[p + name for p in N.PREFIXES], base='BO7 studio %s, copied under the own name; no Zombies map is used or changed' % STUDIO, replaces_stock_map=None, inherits=None,
               removed=dict(floor_files=1, silenced_names=muted), script_names_inside=inner, service_floor=dict(at=PLATE[0], size=PLATE[1], why='BO7 makes a zombie here, the script sets it to its place'),
               left=dict(L, volumes_with_size_unknown=len(triggers), start_places=[e for e in L['entities'] if START.search(str(e['kind']))]),
               open=['drawn parts and lights of the studio stay in the file: no checked way to take them out yet', 'volumes of the studio keep their size, only their names are silenced; trigger_hurt has no name', 'no walk file of the map itself: zombies are moved by script'],
               files={f: hashlib.sha256(open('%s/map/%s' % (out, f), 'rb').read()).hexdigest() for f in sorted(os.listdir(out + '/map'))}, offline_only=True, live_verified=False, needs_loader_change='the 4 bytes the owner approved 12-23 (srv_ file under an own name); nothing more')
    rc = 0
    if package:
        m = json.load(open(os.path.join(package, 'map_manifest.json'), encoding='utf-8')); g = m['geometry']['bounds']; lo, hi = g['mins'], g['maxs']; size = [h - l for l, h in zip(lo, hi)]
        if m['name'] != name: raise SystemExit('the package is %s, not %s' % (m['name'], name))
        if at is None: at = [round((TILE / 2 if size[0] <= TILE else size[0] / 2) - (lo[0] + hi[0]) / 2), round((TILE / 2 if size[1] <= TILE else 0) - (lo[1] + hi[1]) / 2), round(5096 - lo[2])]
        a, b = [x + y for x, y in zip(lo, at)], [x + y for x, y in zip(hi, at)]
        sq = sorted({(int(y // TILE) + 16) * 32 + int(x // TILE) + 16 for x in (a[0], b[0] - 1, (a[0] + b[0]) / 2) for y in (a[1], b[1] - 1, (a[1] + b[1]) / 2)}); hit = meets(L, a, b)
        man['bound_to'] = dict(map=m['name'], at=at, mins=a, maxs=b, floor_squares=sq, squares_the_studio_lacks=[s for s in sq if s not in (496, 528)], touches_left_overs=hit, result='FAIL' if hit else 'PASS'); rc = 1 if hit else 0
    json.dump(man, open(out + '/empty_host_manifest.json', 'w', encoding='utf-8'), indent=1)
    print(json.dumps({k: man[k] for k in ('map', 'zones', 'removed') } | {'floors': L['floors'], 'worldspawns': L['worldspawns'], 'entities left': len(L['entities']), 'stock text': L['stock_names_as_text'], 'drawn': L['drawn_parts'], 'starts': man['left']['start_places'], 'bound': man.get('bound_to')}, indent=1))
    return rc


if __name__ == '__main__':
    a = sys.argv[1:]; pk = at = None
    if '--at' in a: i = a.index('--at'); at = [float(x) for x in a[i + 1:i + 4]]; del a[i:i + 4]
    if '--package' in a: i = a.index('--package'); pk = a[i + 1]; del a[i:i + 2]
    if len(a) != 2: sys.exit(__doc__)
    sys.exit(main(a[0], a[1], pk, at))
