"""bo7_native_map.py (Claude 2, 2026-12-06): a native BO7 own map from a stock map's zones, renamed to our map name.

Native milestone 0 (MS0): the stock map's complete (.fp-patched) zones are rewritten under a new map name, so the map loads by
ITS OWN name through Stock Mod Zones' "own_map" route (v4.10: own mapinfo from a template, the game asks for <map>.ff and
srv_<map>.ff itself). Later milestones replace the stock world parts inside these zones with ours, one asset at a time.

What the game looks up by the map name (measured on zm_sat_ruby / hornet / scarab):
  - every world asset (gfx_map, col_map, com_map, map_ents, map_game_objects, glass_map, fx_map, map_fx_objects, streaminginfo,
    sndtable, world_event_data, vtmdata, virtualcutoutmap ...; navmesh, aipaths, tacgraph, aimarkup_generated in srv_) is NAMED
    XHash(map) = FNV-1a 64 from 0x47F5817A5EF961BA, bit 63 cleared; references carry bit 63 set
  - the level script <script_folder>/<map>/<map>.gsc (a gscobj in srv_<map>) is named XHash(path)
Both are renamed: every 8-byte value equal to XHash(old) or XHash(old)|bit63 becomes the new hash (same flag bit).
Left as they are: the streamed _tr zones (they name no map; stock files beside the exe), plain-text names (debug source paths,
transient zone names), the plain FNV-1a 64 of the map name (3 sound/trzone references, purpose unknown).

  py -3.15 -I bo7_native_map.py build --template zm_sat_ruby --name zm_blackwing_test --cod25 "C:\\BO7 Kronos\\cod25"
          --out E:\\zm_bo7_custom_ff\\_native\\ms0 [--display "Blackwing Test"] [--gametypes "zm_rb zm_guided"]

Writes only into --out (a mod folder to be installed by the lead, BO7 closed, owner-approved window). Never starts a game.
"""
import argparse
import hashlib
import json
import os
import re
import struct
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import bo7_ff_writer as W  # noqa: E402

PREFIXES = ("", "srv_", "techsets_", "ww_", "eng_", "ens_")
SCRIPT_FOLDER = "scripts/mp/zm/maps"
BIT63 = 1 << 63


def xhash(s, h=0x47F5817A5EF961BA):
    for c in s.lower().replace("\\", "/").encode("ascii"):
        h = ((h ^ c) * 0x100000001B3) & 0xFFFFFFFFFFFFFFFF
    return h & (BIT63 - 1)


def renames(old, new, folder=SCRIPT_FOLDER):
    """{old hash: new hash} for the map name, its level script, and every side zone's own name.
    12-06 21:40 (Claude 2): each stock map zone carries assets named after the ZONE itself (keyvaluepairs + streaminginfo
    'ww_zm_sat_ruby', 'srv_zm_sat_ruby', ...). Only the main zone's equal the map name, so before this fix the five side zones
    kept the template's names (9 refs). BO7 accepted ww_<map> and crashed in the same second at exe+382cb41 (null + 0x50) in
    every live start (19:10, 19:22, 21:07, 21:36): very likely its lookup of the zone-named asset under the new name."""
    pairs = [(old, new), ("%s/%s/%s.gsc" % (folder, old, old), "%s/%s/%s.gsc" % (folder, new, new))]
    pairs += [(p + old, p + new) for p in PREFIXES if p]
    return {xhash(a): (xhash(b), a, b) for a, b in pairs}


def rename(raw, table):
    """-> (new raw, {old string: count}); 8-byte exact matches of the hash or the hash with bit 63"""
    out, counts = bytearray(raw), {}
    for old, (new, a, _b) in table.items():
        n = 0
        for flag in (0, BIT63):
            pat = struct.pack("<Q", old | flag)
            rep = struct.pack("<Q", new | flag)
            for m in re.finditer(re.escape(pat), raw):
                out[m.start():m.start() + 8] = rep
                n += 1
        counts[a] = n
    return bytes(out), counts


def zone_parts(path, oodle):
    b = open(path, "rb").read()
    p = W.parse(b)
    fp = path[:-3] + ".fp"
    if os.path.isfile(fp):
        raw, hdr, ents, blob = W.patched(b, p, open(fp, "rb").read(), oodle)
        patched = os.path.basename(fp)
    else:
        raw, hdr, ents, blob, patched = W.raw_of(b, p, oodle), bytes(b[:0xE0]), p["tafa"], p["blob"], None
    return raw, hdr, ents, blob, p["signature"], bytes(b[p["fs_at"]:p["fs_at"] + W.CHUNK]), patched


# Stock Mod Zones admits an own map's zone only when its stream header (IWffs100) lies in the first 64 KB it reads. Stock map zones
# keep a FlatBuffers asset manifest (TAFA entry 0x7337dacf, main zone 1.2 MB, eng/ens 105 KB) before it, so they are refused
# ("no IWffs100 stream header in the first 64 KB", live 2026-12-06 18:22). BO7 Linker zones carry no manifest and load live, so ours
# go without it (strip_blob). Whether a MAP zone needs it is answered by the next live test.
# 422 (Claude 2, 12-09): a kept manifest now gets its real checksum, XXH3_64(blob) (needs the xxhash package: py -3.15).
SMZ_WINDOW = 0x10000
# Stock Mod Zones' "header words" check (d3dcompiler_47.dll 4.10, function at file 0x88b0, read 2026-12-06): byte 0xF0 (first data
# byte of TAFA entry 0xfd3d473d) == 1 and the 16 bytes at 0xF4 == the BO7 Linker's words; a zone whose name starts with "srv_"
# (memcmp at file 0x1069b) is compared with the server words. The game itself loads both kinds (Linker companions carry the server
# words, patched stock srv_ zones the main words), so only the loader cares.
TAFA_WORDS = 0xFD3D473D
LINKER_WORDS = bytes.fromhex("1bfe7935d74f9e623faf9951fcc87797")
LINKER_SERVER_WORDS = bytes.fromhex("14db37acdeb18fc3b67cd1eeeedf4bb7")


def words_for(zone_name):
    return LINKER_SERVER_WORDS if zone_name.startswith("srv_") else LINKER_WORDS


def set_words(ents, zone_name):
    """12-22 fix for DEV ERROR 0xD8E46539 on srv_<map>.ff. The game (exe+3a4e668, build 0x6abc9e42) compares the 16 bytes of TAFA
    entry fd3d473d with its own table at exe+e5c5390, row = header byte 0x13 (0 for map zones). Row 0 is LINKER_WORDS for EVERY zone,
    srv_ included; LINKER_SERVER_WORDS is in no row, so a srv_ zone that carries only those is always refused. Stock srv_ zones hold
    the server words in the .ff, but their .fp patch replaces them with LINKER_WORDS before this check.
    Stock Mod Zones 4.10 insists on the server words at the fixed place 0xF0. The game reads all TAFA entries in order and a later
    entry with the same id overwrites the earlier one (exe+3a4ba70), so a srv_ zone gets both: server words first, LINKER_WORDS last."""
    out, last = [], None
    for i, d in ents:
        if i == TAFA_WORDS:
            if last is not None:
                continue                                   # already fixed once: keep one pair
            if len(d) < 20 or d[0] != 1:
                raise ValueError("TAFA entry fd3d473d is not the expected 24-byte record")
            last = (i, d[:4] + LINKER_WORDS + d[20:])
            d = d[:4] + words_for(zone_name) + d[20:]
        out.append((i, d))
    if last is not None and zone_name.startswith("srv_"):
        out.append(last)
    return out


def game_admission(nb):
    """offline copy of the game's own header-word check (exe+3a4ba70 + exe+3a4e668) -> list of failures (empty = passes)"""
    n, o, rec = struct.unpack_from("<I", nb, 0xE4)[0], 0xE8, None
    for _ in range(n):
        i, size = struct.unpack_from("<II", nb, o)
        if i == TAFA_WORDS:
            rec = nb[o + 8:o + 8 + size]                   # the last one counts
        o += 8 + size
    if nb[0x13] != 0:
        return ["header byte 0x13 is %d: this check only knows row 0 (map zones)" % nb[0x13]]
    if rec is not None and rec[0] and rec[4:20] != LINKER_WORDS:
        return ["the game would stop with DEV ERROR 0xD8E46539 (header words)"]
    return []


def smz_admission(nb, zone_name):
    """offline copy of Stock Mod Zones 4.10's zone check (all but the publisher signature): -> list of failures (empty = admitted)"""
    bad = []
    head = nb[:SMZ_WINDOW]
    if head[:8] != b"IWffa100":
        return ["not an IWffa100 fast file"]
    if head[0xE0:0xE4] != b"TAFA":
        return ["no TAFA block at 0xe0"]
    n = struct.unpack_from("<I", head, 0xE4)[0]
    o = 0xE8
    for _ in range(n):
        if o + 8 > len(head):
            return ["TAFA entry runs past the file's head"]
        o += 8 + struct.unpack_from("<I", head, o + 4)[0]
    if head[o:o + 4] != b"TAFA":
        return ["no trailing TAFA"]
    if hashlib.sha256(zone_name.encode() + head[0xE0:o]).digest() != head[o + 4:o + 36]:
        bad.append("TAFA checksum")
    fs = head.find(b"IWffs100")
    if fs < 0 or fs + W.CHUNK > len(head):
        return bad + ["no IWffs100 stream header in the first 64 KB"]
    if head[fs + 0x16B] != 0:
        bad.append("stream header byte +0x16b is not zero")
    if hashlib.sha256(head[fs + 0x12C:fs + 0x12C + 0x1844]).digest() != head[fs + 0xC:fs + 0x2C]:
        bad.append("stream header checksum")
    if head[fs + 0x12C:fs + 0x16C].split(b"\0")[0] != zone_name.encode():
        bad.append("stream header name is not the zone's name")
    if head[0xF0] != 1 or head[0xF4:0x104] != words_for(zone_name):
        bad.append("not the linker's %sheader words" % ("server " if zone_name.startswith("srv_") else ""))
    return bad


def _block_guard(raw, label, log=print, allow_undef=False):
    """Refuse to emit a zone with in-zone block references that have no local definition."""
    if allow_undef:
        log(label, "block-key guard SKIPPED (allow_undef)")
        return
    import bo7_block_keys as BK
    err = BK.guard(raw, label)
    if err:
        log(label, "block-key guard: walk stopped early; only assets before it were judged:", err[:160])


def build(template, name, cod25, out, oodle=None, display=None, gametypes="zm_rb zm_guided", log=print, strip_blob=True, blank=(), mode=None, map_table=None, allow_undef=False):
    if not re.fullmatch(r"zm_[a-z0-9_]{1,40}", name) or name.endswith("_tr"):
        raise ValueError("map name must be zm_ + letters/digits/_ (not a _tr name)")
    oodle = oodle or os.path.join(cod25, "oo2core_8_win64.dll")
    mapdir = os.path.join(out, "map")
    if os.path.exists(mapdir) and os.listdir(mapdir):
        raise ValueError("%s is not empty: refusing to overwrite" % mapdir)
    os.makedirs(mapdir, exist_ok=True)
    table = renames(template, name)
    rows, zones = [], []
    for pre in PREFIXES:
        src = os.path.join(cod25, pre + template + ".ff")
        if not os.path.isfile(src):
            continue
        t = time.time()
        raw, hdr, ents, blob, sig, fs, patched = zone_parts(src, oodle)
        raw2, counts = rename(raw, table)
        zname = pre + name
        kept = "dropped"
        blob_template = len(blob)                        # NATIVE-BUILDREPORT-350: the template's manifest size (0 = it has none)
        if strip_blob == "small" and blob:               # 12-06 ~22:0x (Claude 2): keep the manifest where it still fits SMZ's window
            blob2, _bc = rename(blob, table)             # it lists the zone's asset name hashes (ww_<map> x2 etc.): rename those too
            trial = W.write(raw2, zname, hdr, set_words(ents, zname), sig, blob2, fs)
            if not smz_admission(trial, zname):
                blob, kept = blob2, "kept (renamed %s; size + XXH3_64 checksum rewritten by bo7_ff_writer.write, 422)" % {k: v for k, v in _bc.items() if v}
        if kept == "dropped" and strip_blob:             # see SMZ_WINDOW
            ents, blob = [e for e in ents if e[0] != W.TAFA_BLOB], b""
        if not strip_blob:
            kept = "kept"
        ents = set_words(ents, zname)
        _block_guard(raw2, zname, log, allow_undef)
        nb = W.write(raw2, zname, hdr, ents, sig, blob, fs)
        fs_at = nb.find(b"IWffs100")
        adm = smz_admission(nb, zname)
        adm += game_admission(nb)
        if adm:
            raise ValueError("%s would be refused: %s" % (zname, "; ".join(adm)))
        dst = os.path.join(mapdir, zname + ".ff")
        with open(dst, "wb") as f:
            f.write(nb)
        checks, facts = W.verify(nb)
        rows.append({"zone": zname, "from": os.path.basename(src), "patched_with": patched, "bytes": len(nb), "stream_header_at": fs_at,
                     "manifest_blob": kept, "manifest_bytes": len(blob), "manifest_bytes_template": blob_template,
                     "smz_admission": "ok (offline copy of its checks)",
                     "sha256": hashlib.sha256(nb).hexdigest(), "raw_bytes": len(raw2), "renamed": counts,
                     "checks_ok": all(checks.values()), "checks": checks, "seconds": round(time.time() - t, 1)})
        zones.append(zname)
        log(zname, counts, "ok" if all(checks.values()) else "CHECKS FAILED")
    if not ({name, "srv_" + name} <= set(zones)):
        raise ValueError("the template has no %s.ff / srv_%s.ff" % (template, template))
    mod = {"name": "Blackwing native test map %s" % name, "author": "Blackwing (Claude 2)", "version": "0.1", "type": "ui",
           "requires": ["stock_mod_zones"],
           "description": "NATIVE MILESTONE 0: the stock map %s's own patched zones, renamed so the map loads by its own name %s "
                          "through Stock Mod Zones' own_map route. Offline and private only. Remove the folder to undo." % (template, name),
           "own_map": {"name": name, "zones": zones, "mapinfo_template": template, "gametypes": gametypes,
                       "script_folder": SCRIPT_FOLDER, "display_name": display or name.replace("zm_", "").replace("_", " ").title(),
                       # 12-06 19:12: was [template suffix]. Live 19:10 Stock Mod Zones then UNSET the template's loading
                       # background (+0x30) and omnvars table (+0x40) in our mapinfo, and BO7 crashed on a null + 0x50 when
                       # the map was set. Default now keeps every template value (the stock record has them all set).
                       "blank_template_text": list(blank),
                       # 12-06 19:50: SMZ 4.10 own_map also takes "mode" ("zm" or a game mode hash) and "map_table" (its built-in
                       # example names 060588eb4fc2b963). Only written when given; which one the live game needs is being tested.
                       **({"mode": mode} if mode else {}), **({"map_table": map_table} if map_table else {})}}
    with open(os.path.join(out, "mod.json"), "w", encoding="utf-8") as f:
        json.dump(mod, f, indent=4)
    # how the map is started: BO7's menus list playlist rows only, so a Lua file of this mod turns a Standard start of the
    # template map into a start of ours (see native_map_lua/bw_native_test_post.lua). Only for the map it was written for.
    lua_src = os.path.join(HERE, "native_map_lua", "bw_native_test_post.lua")
    if os.path.isfile(lua_src) and (name, template) == ("zm_blackwing_test", "zm_sat_ruby"):
        os.makedirs(os.path.join(out, "lua"), exist_ok=True)
        with open(lua_src, "rb") as f, open(os.path.join(out, "lua", "bw_native_test_post.lua"), "wb") as g:
            g.write(f.read())
    rep = {"tool": "bo7_native_map.py build (Claude 2)", "level": "offline package; NOT loaded in BO7 yet (native stays RED until seen live)",
           "template": template, "name": name, "renames": {a: {"old": "%016x" % o, "new": "%016x" % n, "to": b} for o, (n, a, b) in table.items()},
           "zones": rows, "mod_json": mod,
           "install": "copy this folder to cod25\\kronos\\mods\\<folder> with BO7 closed, inside an owner-approved SMZ window; "
                      "Stock Mod Zones logs 'own map %s served' / 'mapinfo built' in kronos\\Logs\\stock_mod_zones.log" % name,
           "not_renamed": ["_tr streamed zones (stock, no map-name references)", "plain-text names", "plain FNV-1a 64 of the map name (3 refs)"]}
    with open(os.path.join(out, "build_report.json"), "w", encoding="utf-8") as f:
        json.dump(rep, f, indent=1)
    return rep


MEM_BLOCKS = range(0x40, 0xE0, 8)          # DB_FFHeader: the zone's memory block sizes (u64 each)


def grow_blocks(hdr, delta):
    """a bigger zone needs more memory: every used block size grows by delta (rounded up to 16). Over-allocation is what the
    BO7 Linker does anyway (its zones carry the same large fixed sizes whatever their content, and the game loads them)."""
    h = bytearray(hdr)
    if delta <= 0:
        return bytes(h)
    d = (delta + 15) & ~15
    for o in MEM_BLOCKS:
        v = struct.unpack_from("<Q", h, o)[0]
        if v:
            struct.pack_into("<Q", h, o, v + d)
    return bytes(h)


def splice(raw, assets, swaps):
    """swaps {name hash: new asset bytes}; assets = Zone.assets. Each asset's bytes are replaced in the zone stream; nothing else moves
    (zone pointers are 'follows here' markers and keyed references, not file offsets)."""
    by = {a["name"]: a for a in assets if a["type"] == "collisiontile"}
    missing = [h for h in swaps if h not in by]
    if missing:
        raise ValueError("no collision tile named %s in this zone" % ", ".join("%016x" % h for h in missing))
    out, last = [], 0
    for h in sorted(swaps, key=lambda h: by[h]["offset"]):
        a = by[h]
        out += [raw[last:a["offset"]], swaps[h]]
        last = a["offset"] + a["size"]
    out.append(raw[last:])
    return b"".join(out)


def swap_tiles(zone_path, swaps, out_path, oodle, profile=None, allow_undef=False):
    """Replace collision tiles in a built map zone (our own package only) and check it again.
    swaps {tile name hash: tile bytes from bo7_collision_boxes.encode()}; the new tile must keep the old name hash.
    -> report dict. Writes out_path only (refuses to overwrite)."""
    sys.path.insert(0, os.path.dirname(HERE))
    import bo7_map_inspect as I
    import bo7_collision_boxes as B
    if os.path.exists(out_path):
        raise ValueError("%s exists: refusing to overwrite" % out_path)
    b = open(zone_path, "rb").read()
    p = W.parse(b)
    name = W.name_of(b, p)
    raw = W.raw_of(b, p, oodle)
    z = I.Zone(raw, profile)
    old = {a["name"]: a for a in z.of("collisiontile")}
    rows = []
    for h, nb in swaps.items():
        v = B.decode(nb)                                   # refuses anything that is not a box tile
        if v["name_hash"] != h:
            raise ValueError("the new tile is named %016x, it must keep the old name %016x" % (v["name_hash"], h))
        if h in old:
            rows.append({"tile": "%016x" % h, "old_bytes": old[h]["size"], "new_bytes": len(nb), "cell": v["tile"],
                         "boxes": len(v["bodies"])})
    raw2 = splice(raw, z.assets, swaps)
    z2 = I.Zone(raw2, profile)                             # strict: the walk over the whole zone must end on its last byte
    if [a["type"] for a in z2.assets] != [a["type"] for a in z.assets]:
        raise ValueError("the asset list changed: not written")
    got = {a["name"]: a for a in z2.of("collisiontile")}
    for h, nb in swaps.items():
        a = got[h]
        if raw2[a["offset"]:a["offset"] + a["size"]] != nb:
            raise ValueError("tile %016x does not read back as written" % h)
    hdr = grow_blocks(b[:0xE0], len(raw2) - len(raw))
    _block_guard(raw2, name, print, allow_undef)
    nb = W.write(raw2, name, hdr, p["tafa"], p["signature"], p["blob"], bytes(b[p["fs_at"]:p["fs_at"] + W.CHUNK]))
    checks, facts = W.verify(nb)
    if not all(checks.values()):
        raise ValueError("container checks failed: %s" % checks)
    adm = smz_admission(nb, name)
    if adm:
        raise ValueError("Stock Mod Zones would refuse it: %s" % "; ".join(adm))
    with open(out_path, "wb") as f:
        f.write(nb)
    return {"zone": name, "out": out_path, "bytes": len(nb), "sha256": hashlib.sha256(nb).hexdigest(), "raw_delta": len(raw2) - len(raw),
            "swapped": rows, "assets": len(z2.assets), "walk": "whole zone, ends on its last byte", "checks": checks}


COLLISIONTILE_TYPE = 0xD1F7433B          # asset-list type hash of collisiontile (read from zm_sat_ruby.ff's list, 2026-12-06)
HERE_MARK = 0xFFFFFFFFFFFFFFFF            # list pointer "the asset follows here"
PTR_MARK = 0x7000000000000000             # raw-header pointer marker (as in every stock and Linker zone)


def tile_names(label, cell):
    """own, unique hashes for a tile we make: name + the two content hashes (all XHash of our label, bit 63 clear)"""
    base = "bw_coll_%s_%d" % (label, cell)
    return xhash(base), xhash(base + "#a"), xhash(base + "#b")


def host_tiles(host_ff, oodle, profile=None):
    """a stock map zone's collision tiles: {slot (tile header +0x54): (cell, name hash)}. 12-06 ~22:1x (Claude 2): in every stock map the
    slots are unique and contiguous, one per cell (firefly 1..25, mantis 1..41, ruby 0..12)"""
    sys.path.insert(0, os.path.dirname(HERE))
    import bo7_map_inspect as I
    z = I.Zone(zone_parts(host_ff, oodle)[0], profile)
    out = {}
    for t in z.of("collisiontile"):
        tb = z.b[t["offset"]:t["offset"] + t["size"]]
        out[struct.unpack_from("<I", tb, 0x54)[0]] = (struct.unpack_from("<I", tb, 0x38)[0], t["name"])
    return out


BASE_KEY = 0x095A677E3FFE7093              # tile +0x20: shared string "base" (every stock tile of firefly/ruby/mantis points here)


def define_base(tb):
    """12-06 23:5x (Claude 2, COLL-PROPPARTS-004): stock map zones DEFINE the tile string "base" once (firefly: its first tile, +0x20 = key | 1<<60
    and "base\0" right after the 0x80 header) and every later tile only REFERENCES it (+0x20 = key). A tiles-only zone of ours had only the
    reference, so the key points at nothing in that zone. This writes the first tile in the stock defining form."""
    if struct.unpack_from("<Q", tb, 0x20)[0] != BASE_KEY:
        raise ValueError("tile +0x20 is not the 'base' reference")
    return tb[:0x20] + struct.pack("<Q", BASE_KEY | 1 << 60) + tb[0x28:0x80] + b"base\0" + tb[0x80:]


def host_tile_hashes(host_ff, oodle, profile=None):
    """{slot: (name hash, content hash a, content hash b, +0x20 value)} of a stock map zone's tiles: what an in-place replacement copies.
    +0x20 is the same in every tile of every stock map read so far (firefly, ruby); the zone walk treats it as a pointer key."""
    sys.path.insert(0, os.path.dirname(HERE))
    import bo7_map_inspect as I
    z = I.Zone(zone_parts(host_ff, oodle)[0], profile)
    out = {}
    for t in z.of("collisiontile"):
        o = t["offset"]
        out[struct.unpack_from("<I", z.b, o + 0x54)[0]] = struct.unpack_from("<QQQQ", z.b, o)[0:1] + struct.unpack_from("<QQQ", z.b, o + 0x10)
    return out


def pack_tiles(tiles, zone_name, label, template_ff, out_path, oodle, profile=None, orders=None, host_ff=None, allow_unslotted=False,
               in_place=False, define_base_string=False, allow_undef=False):
    """A NEW zone that holds only collision tiles (for Stock Mod Zones per_map + zone_maps, v4.8/4.9).
    tiles = [tile bytes from bo7_collision_boxes.encode()], box tiles only, one per cell. Each tile gets its own name/content hashes
    (tile_names(label, cell)). The container frame (memory block sizes, TAFA entries, signature slot, FS header) is a BO7 Linker zone's
    (template_ff, e.g. our admitted kmod_bw_mv_zombie); its contents are not used. Raw stream: header, empty string list, one list
    entry per tile ('follows here'), the tiles. Checks: strict walk to the last byte, every tile reads back byte for byte and decodes,
    container verify, Stock Mod Zones admission. Writes out_path only (refuses to overwrite). Offline only: never loaded by BO7 yet.
    12-06 ~22:1x (Claude 2): the tile header's slot (+0x54) must be the slot of the host map's own tile for the SAME cell, and that host
    tile must be switched off (SMZ collision_tiles_off), as The Giant does. Every tile of ours that crashed (DEV ERROR 0x44F14881) had slot
    0 or 1 (data/research/claude2_collision_tile_slot_finding.md). orders = {cell: slot}; host_ff = the host map's zone, used to check them.
    Without them the old slot is kept only when allow_unslotted=True (offline tests); a slot 0 is always refused.
    12-06 23:3x (Claude 2, OM-KINO-FLOOR-003): in_place=True gives every tile the host tile's OWN name, content hashes and +0x20 value
    (needs orders + host_ff), and the report's collision_tiles_off stays EMPTY (SMZ matches by name, so it would switch ours off too).
    The idea: a later zone's asset of the same name replaces the host's (SMZ README 4.9). UNPROVEN live (probe6 tests it).
    12-24 (Claude 2): with host_ff every box gets a surface number a player stands on in THAT map's own table (bo7_shape_tags); a number that is
    solid there already stays. Before, floors made for Ashes went to other maps with Ashes' number and players fell through.
    12-06 23:5x (COLL-PROPPARTS-004): define_base_string=True makes the first tile define the "base" string the others reference (define_base)."""
    sys.path.insert(0, os.path.dirname(HERE))
    import bo7_map_inspect as I
    import bo7_collision_boxes as B
    if os.path.exists(out_path):
        raise ValueError("%s exists: refusing to overwrite" % out_path)
    if not tiles:
        raise ValueError("no tiles")
    made, cells = [], set()
    host = host_tiles(host_ff, oodle, profile) if host_ff else None
    if orders and host is None:
        raise ValueError("orders need host_ff: a slot is checked against the host map's own tile for that cell")
    if in_place and not orders:
        raise ValueError("in_place needs orders={cell: slot} and host_ff")
    hashes = host_tile_hashes(host_ff, oodle, profile) if in_place else None
    import bo7_shape_tags as S
    ground, renumbered = S.table(host_ff, oodle) if host_ff else None, 0
    for tb in tiles:
        v = B.decode(tb)                                   # refuses anything that is not a box tile
        if ground is not None:
            v["bodies"], k = S.for_host(v["bodies"], ground)
            renumbered += k
        if v["tile"] in cells:
            raise ValueError("two tiles for cell %d" % v["tile"])
        cells.add(v["tile"])
        old = v["name_hash"]
        replaces = None
        if orders and v["tile"] in orders:
            slot = orders[v["tile"]]
            if slot == 0:
                raise ValueError("slot 0 refused (every crashed tile of ours had slot 0 or 1)")
            if slot not in host or host[slot][0] != v["tile"]:
                raise ValueError("slot %d is not the host map's tile for cell %d (host slot %d = %s)" % (
                    slot, v["tile"], slot, "cell %d" % host[slot][0] if slot in host else "none"))
            v["order_in_map"], replaces = slot, "%016x" % host[slot][1]
        elif not allow_unslotted:
            raise ValueError("cell %d has no slot: give orders={cell: the host tile's slot} and host_ff" % v["tile"])
        if in_place:
            if replaces is None:
                raise ValueError("in_place: cell %d has no slot in orders" % v["tile"])
            v["name_hash"], v["content_hash_a"], v["content_hash_b"], v["build_hash"] = hashes[v["order_in_map"]]
        else:
            v["name_hash"], v["content_hash_a"], v["content_hash_b"] = tile_names(label, v["tile"])
        nb = B.encode(v)
        back = B.decode(nb)
        if back["name_hash"] != v["name_hash"] or len(back["bodies"]) != len(v["bodies"]) or back["tile"] != v["tile"]:
            raise ValueError("tile for cell %d does not decode back after renaming" % v["tile"])
        made.append({"cell": v["tile"], "col": v["tile"] % 32, "row": v["tile"] // 32, "boxes": len(v["bodies"]), "slot": v["order_in_map"],
                     "replaces_host_tile": replaces,
                     "name": "%016x" % v["name_hash"], "was_named": "%016x" % old, "bytes": len(nb), "data": nb})
    n = len(made)
    if define_base_string:
        made[0]["data"] = define_base(made[0]["data"])
        made[0]["bytes"] = len(made[0]["data"])
    head = bytearray(0x30)
    struct.pack_into("<Q", head, 0x08, PTR_MARK)
    struct.pack_into("<I", head, 0x10, n)
    struct.pack_into("<Q", head, 0x18, PTR_MARK)
    struct.pack_into("<I", head, 0x24, n)
    struct.pack_into("<Q", head, 0x28, PTR_MARK)
    lst = b"".join(struct.pack("<I4xQ", COLLISIONTILE_TYPE, HERE_MARK) for _ in made)
    raw = bytes(head) + lst + b"".join(m["data"] for m in made)
    z = I.Zone(raw, profile)                               # strict: the walk must end on the zone's last byte
    if [a["type"] for a in z.assets] != ["collisiontile"] * n:
        raise ValueError("the walk does not see %d collision tiles: %s" % (n, [a["type"] for a in z.assets]))
    for a, m in zip(z.assets, made):
        if raw[a["offset"]:a["offset"] + a["size"]] != m["data"] or "%016x" % a["name"] != m["name"]:
            raise ValueError("tile %s does not read back as written" % m["name"])
    _raw0, hdr, ents, _blob, sig, fs, _p = zone_parts(template_ff, oodle)
    ents = set_words([e for e in ents if e[0] != W.TAFA_BLOB], zone_name)
    nb = W.write(raw, zone_name, hdr, ents, sig, b"", fs)
    checks, facts = W.verify(nb)
    if not all(checks.values()):
        raise ValueError("container checks failed: %s" % checks)
    if W.raw_of(nb, W.parse(nb), oodle) != raw:
        raise ValueError("the written zone does not unpack to the same stream")
    adm = smz_admission(nb, zone_name)
    if adm:
        raise ValueError("Stock Mod Zones would refuse it: %s" % "; ".join(adm))
    _block_guard(raw, zone_name, print, allow_undef)
    os.makedirs(os.path.dirname(os.path.abspath(out_path)), exist_ok=True)
    with open(out_path, "wb") as f:
        f.write(nb)
    return {"zone": zone_name, "out": out_path, "bytes": len(nb), "sha256": hashlib.sha256(nb).hexdigest(), "raw_bytes": len(raw),
            "tiles": [{k: v for k, v in m.items() if k != "data"} for m in made],
            "ground": "not checked (no host map given)" if ground is None else {"number": S.ground(ground), "boxes_changed": renumbered},
            "collision_tiles_off": [] if in_place else [m["replaces_host_tile"] for m in made if m["replaces_host_tile"]],
            "mode": "in place (host tile's own name/slot/hashes)" if in_place else "own names",
            "base_string": "defined by the first tile (stock form)" if define_base_string else "referenced only (NOT defined in this zone)", "frame_from": os.path.basename(template_ff),
            "walk": "whole zone, ends on its last byte", "checks": checks, "smz_admission": "ok (offline copy of its checks)",
            "status": "OFFLINE ONLY: not loaded by BO7"}


def main(argv=None):
    a = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    a.add_argument("cmd", choices=["build", "tiles", "swap-tile", "pack-tiles"])
    a.add_argument("--template")
    a.add_argument("--name")
    a.add_argument("--cod25", default=r"C:\BO7 Kronos\cod25")
    a.add_argument("--out")
    a.add_argument("--oodle")
    a.add_argument("--display")
    a.add_argument("--gametypes", default="zm_rb zm_guided")
    a.add_argument("--keep-small-manifests", action="store_true", help="build: keep the asset manifest (TAFA 0x7337dacf) in zones where it fits SMZ's 64 KB window")
    a.add_argument("--zone", help="tiles / swap-tile: a built map zone (.ff) of our package")
    a.add_argument("--swap", action="append", default=[], help="swap-tile: <tile name hash hex>=<tile file from bo7_collision_boxes>")
    a.add_argument("--tile", action="append", default=[], help="pack-tiles: a box tile file (bo7_collision_boxes); repeat")
    a.add_argument("--zone-name", help="pack-tiles: the zone's name (Stock Mod Zones serves mod.ff as kmod_<folder>)")
    a.add_argument("--label", help="pack-tiles: our name part of the tiles' own hashes")
    a.add_argument("--order", action="append", default=[], help="pack-tiles: <cell>=<slot of the host map's tile for that cell>; repeat")
    a.add_argument("--host", help="pack-tiles: the host map's zone (.ff), to check each slot, e.g. C:/BO7 Kronos/cod25/zm_sat_firefly.ff")
    a.add_argument("--define-base", action="store_true", help="pack-tiles: the first tile defines the 'base' string (stock form)")
    a.add_argument("--in-place", action="store_true", help="pack-tiles: each tile takes the host tile's OWN name/slot/hashes; no collision_tiles_off")
    a.add_argument("--frame", default="E:/zm_bo7_custom_ff/bw_mv_zombie/mod.ff", help="pack-tiles: a BO7 Linker zone whose container frame is used")
    o = a.parse_args(argv)
    oodle = o.oodle or os.path.join(o.cod25, "oo2core_8_win64.dll")
    if o.cmd == "build":
        rep = build(o.template, o.name, o.cod25, o.out, o.oodle, o.display, o.gametypes, strip_blob="small" if o.keep_small_manifests else True)
        print(json.dumps({"ok": all(r["checks_ok"] for r in rep["zones"]), "zones": [(r["zone"], r["bytes"], r["renamed"], r["manifest_blob"]) for r in rep["zones"]]}, indent=1))
    elif o.cmd == "tiles":
        sys.path.insert(0, os.path.dirname(HERE))
        import bo7_map_inspect as I
        import bo7_collision_boxes as B
        b = open(o.zone, "rb").read()
        z = I.Zone(W.raw_of(b, W.parse(b), oodle))
        for t in z.of("collisiontile"):
            tb = z.b[t["offset"]:t["offset"] + t["size"]]
            try:
                kind = "boxes x%d" % len(B.decode(tb)["bodies"])
            except B.NotBoxes as e:
                kind = "mesh/other (%s)" % str(e)[:40]
            n = struct.unpack_from("<I", tb, 0x38)[0]
            print("%016x  cell %3d (col %2d row %2d)  %8d B  %s" % (t["name"], n, n % 32, n // 32, t["size"], kind))
    elif o.cmd == "pack-tiles":
        tiles = [open(f, "rb").read() for f in o.tile]
        orders = {int(c): int(s) for c, _, s in (x.partition("=") for x in o.order)}
        print(json.dumps(pack_tiles(tiles, o.zone_name, o.label, o.frame, o.out, oodle, orders=orders, host_ff=o.host,
                                    in_place=o.in_place, define_base_string=o.define_base), indent=1))
    else:
        swaps = {}
        for s in o.swap:
            h, _, f = s.partition("=")
            swaps[int(h, 16)] = open(f, "rb").read()
        print(json.dumps(swap_tiles(o.zone, swaps, o.out, oodle), indent=1))


if __name__ == "__main__":
    sys.exit(main())
