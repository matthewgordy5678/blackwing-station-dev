"""build_empty.py (Claude 2, 2026-12-22): a Zombies map with its OWN name and nothing under it, made from the empty stock studio mp_sat_green_screen.

   py -3.15 -B build_empty.py <out folder> [map name]          the folder must be new or empty

What is changed against the stock files: the map's name (all 8-byte uses), the level script's name (scripts/mp/maps -> scripts/mp/zm/maps),
the two header lines that say which shared files the map belongs to (Multiplayer -> Zombies), and the srv_ header words (12-22 fix).
The level script itself, the world and the entities stay the stock ones. OFFLINE: it only reads cod25, installs nothing, starts nothing."""
import hashlib, json, os, struct, sys
import _place as L
import bo7_native_map as N, bo7_map_inspect as I
W = N.W
COD, OLD = L.COD, 'mp_sat_green_screen'
OODLE = COD + '/oo2core_8_win64.dll'
OWNER, MODE = 0x803010A3, 0x2DE89214                    # header lines: "belongs to" and "mode"
SWAP = {OWNER: ('ingame_mp', 'ingame_zm'), MODE: ('mp_sat', 'zm_sat')}


def table(new):
    a, b = 'scripts/mp/maps/%s/%s.gsc' % (OLD, OLD), 'scripts/mp/zm/maps/%s/%s.gsc' % (new, new)
    pairs = [(OLD, new), (a, b)] + [(p + OLD, p + new) for p in N.PREFIXES if p]
    return {N.xhash(x): (N.xhash(y), x, y) for x, y in pairs}


def owner(ents, model, count):
    """same lines as a Zombies map has; model = the same file of zm_sat_ruby (its lines are the pattern to check against)"""
    out = []
    for i, d in ents:
        if i in SWAP:
            old, new = (struct.pack('<Q', N.xhash(s)) for s in SWAP[i])
            n = d.count(old)
            d = d.replace(old, new)
            count['%08x' % i] = n
            ref = [x for j, x in model if j == i]
            if ref and d != ref[0]:
                count['%08x differs from ruby' % i] = '%s / %s' % (d.hex(), ref[0].hex())
        out.append((i, d))
    return out


def parent_in_header(hdr, ents, name):
    """the parent zone stands twice in a file: in the TAFA line AND at 0x28. BO7 reads 0x28 (live 12-23 01:31, DEV ERROR 0x28789032: only the line was changed)"""
    line = [d for i, d in ents if i == OWNER][0]
    if hdr[0x28:0x38] not in (line, bytes(16)) and struct.unpack_from('<Q', hdr, 0x28)[0] != N.xhash(SWAP[OWNER][0]):
        raise SystemExit('unknown parent zone in the header of ' + name)
    hdr = hdr[:0x28] + line + hdr[0x38:]
    foreign = [s for s in ('ingame_mp', 'mp_sat') if struct.pack('<Q', N.xhash(s)) in hdr + b''.join(d for _i, d in ents)]
    if foreign:
        raise SystemExit('still Multiplayer in the header of %s: %s' % (name, foreign))
    return hdr


def own_text(raw, new):
    """the map's name as plain text: entry 0 of the main file's name list (keyvaluepairs). World, collision and streaming info point at this one text
    (the 60-bit key is only the label of the text inside the file, 1<<60 = 'defined here'), and BO7 compares it with the map's id: live 12-23 01:48,
    DEV ERROR 0x3C45939A [mp_sat_green_screen] [id of zm_bw_nacht]. Only the text changes, the label stays."""
    t = I.Zone(raw).of('keyvaluepairs')[0]
    a, n = t['offset'], struct.unpack_from('<I', raw, t['offset'] + 16)[0]
    at, old, now = a + 24 + 16 * n, OLD.encode() + bytes(1), new.encode() + bytes(1)
    key = struct.unpack_from('<Q', raw, a + 24)[0]
    if raw[at:at + len(old)] != old or key >> 60 != 1:
        raise SystemExit('the name list of the main file looks different')
    users = raw.count(struct.pack('<Q', key & ((1 << 60) - 1)))
    if users != 3:
        raise SystemExit('expected 3 parts that point at the name, found %d' % users)
    return raw[:at] + now + raw[at + len(old):]


def build(out, new):
    assert new.startswith('zm_') and not (os.path.isdir(out) and os.listdir(out)), 'name must start with zm_, folder must be empty'
    os.makedirs(out + '/map', exist_ok=True)
    T, rows = table(new), []
    for pre in N.PREFIXES:
        raw, hdr, ents, blob, sig, fs, pat = N.zone_parts('%s/%s%s.ff' % (COD, pre, OLD), OODLE)
        ruby = W.parse(open('%s/%szm_sat_ruby.ff' % (COD, pre), 'rb').read())['tafa']
        name, info = pre + new, {}
        raw2, c = N.rename(raw, T)
        if not pre:
            raw2 = own_text(raw2, new)
            hdr = N.grow_blocks(bytes(hdr), len(raw2) - len(raw))
        blob2, cb = N.rename(blob, T)
        ents = N.set_words(owner(ents, ruby, info), name)
        hdr = parent_in_header(bytes(hdr), ents, name)
        N._block_guard(raw2, name)
        nb = W.write(raw2, name, hdr, ents, sig, blob2, fs)
        bad = N.smz_admission(nb, name) + N.game_admission(nb)
        ok, _ = W.verify(nb)
        z = I.Zone(raw2)                                  # the whole file must read to its last byte
        left = [s for h, (_n, s, _b) in T.items() for f in (0, N.BIT63) if struct.pack('<Q', h | f) in raw2 + blob2]
        if bad or not all(ok.values()) or left:
            raise SystemExit('REFUSED %s: %s %s %s' % (name, bad, [k for k, v in ok.items() if not v], left))
        with open('%s/map/%s.ff' % (out, name), 'xb') as f:
            f.write(nb)
        rows.append(dict(zone=name, patch=pat, bytes=len(nb), assets=len(z.assets), renamed={k: v for k, v in c.items() if v}, manifest=len(blob2),
                         manifest_renamed={k: v for k, v in cb.items() if v}, header=info, sha256=hashlib.sha256(nb).hexdigest()))
        print(json.dumps(rows[-1]))
    mod = {'name': 'Blackwing own empty map', 'author': 'Blackwing', 'version': '0.1', 'type': 'ui', 'requires': ['stock_mod_zones'],
           'description': 'A Zombies map with its own name and no other map under it. Offline and private only. Never tried in the game yet.',
           'own_map': {'name': new, 'zones': [r['zone'] for r in rows], 'mapinfo_template': 'zm_sat_ruby', 'gametypes': 'zm_rb zm_guided',
                       'script_folder': N.SCRIPT_FOLDER, 'display_name': 'Blackwing', 'blank_template_text': []}}
    json.dump(mod, open(out + '/mod.json', 'w'), indent=4)
    json.dump(dict(level='offline only, never loaded in BO7', zones=rows), open(out + '/build_report.json', 'w'), indent=1)


if __name__ == '__main__':
    build(sys.argv[1], sys.argv[2] if len(sys.argv) > 2 else 'zm_bw_empty')
