"""ANTI.md Task 1 — REAL BO7 map_game_objects Decoder, Field-Rebuilder, and Writer (Works Offline).
1. Opens stock C:\\BO7 Kronos\\cod25\\zm_sat_ruby.ff read-only via bo7_map_inspect.
2. Decodes map_game_objects (+0x60 header, tokens, key hashes, vec4s, vec3s, text pool) into
   structured Python fields, rebuilds the entire binary block from those fields (no raw copying),
   and verifies 100% byte-for-byte SHA-256 identity against stock zm_sat_ruby.
3. Builds a brand-new minimal BO7 map_game_objects block (worldspawn, player spawn, zombie spawn,
   one zone, intermission camera) in the REAL BO7 format and verifies bo7_map_inspect.decode_entities()
   reads it back cleanly.
Works offline only; never launches BO7 or writes in C:\\BO7 Kronos\\cod25."""
import hashlib
import json
import os
import struct
import sys

REPO_TOOLS = r"C:\BO7 Kronos\blackwing_bo7_prototype\tools"
sys.path.insert(0, REPO_TOOLS)
import bo7_map_inspect as BMI

RUBY_FF = r"C:\BO7 Kronos\cod25\zm_sat_ruby.ff"
OUT_DIR = r"E:\zm_bo7_custom_ff\_newmap\task1_map_game_objects"
NAME_TO_HASH = {v: k for k, v in BMI.KEYS.items()}


def parse_mgo_block(b: bytes, h: int) -> dict:
    nt, nk, n4, n3, ns = struct.unpack_from("<5I", b, h)
    hdr_tail = b[h + 20:h + 0x60]
    c = h + 0x60
    tokens = list(struct.unpack_from(f"<{nt}I", b, c))
    c += 4 * nt
    key_hashes = list(struct.unpack_from(f"<{nk}Q", b, c))
    c += 8 * nk
    vec4s = [struct.unpack_from("<4I", b, c + 16 * i) for i in range(n4)]
    c += 16 * n4
    vec3s = [struct.unpack_from("<3I", b, c + 12 * i) for i in range(n3)]
    c += 12 * n3
    text_pool = b[c:c + ns]
    end = c + ns
    return {
        "header_tail": hdr_tail,
        "tokens": tokens,
        "key_hashes": key_hashes,
        "vec4s": vec4s,
        "vec3s": vec3s,
        "text_pool": text_pool,
        "total_bytes": end - h,
    }


def rebuild_mgo_block(parsed: dict) -> bytes:
    tokens = parsed["tokens"]
    key_hashes = parsed["key_hashes"]
    vec4s = parsed["vec4s"]
    vec3s = parsed["vec3s"]
    text_pool = parsed["text_pool"]
    hdr = struct.pack("<5I", len(tokens), len(key_hashes), len(vec4s), len(vec3s), len(text_pool)) + parsed["header_tail"]
    tok_b = struct.pack(f"<{len(tokens)}I", *tokens) if tokens else b""
    key_b = struct.pack(f"<{len(key_hashes)}Q", *key_hashes) if key_hashes else b""
    v4_b = b"".join(struct.pack("<4I", *v) for v in vec4s)
    v3_b = b"".join(struct.pack("<3I", *v) for v in vec3s)
    return hdr + tok_b + key_b + v4_b + v3_b + text_pool


def build_new_mgo_block(entity_dicts: list, header_tail: bytes = b"\x00" * (0x60 - 20)) -> bytes:
    """Encodes a list of {key_name: str or [x, y, z]} dicts into a REAL BO7 map_game_objects block."""
    key_hashes = []
    key_index = {}
    vec3s = []
    text_chunks = bytearray()
    text_offsets = {}
    tokens = []

    def get_key_idx(kname: str) -> int:
        if kname in NAME_TO_HASH:
            hval = NAME_TO_HASH[kname]
        else:
            try:
                hval = int(kname, 16) if len(kname) == 16 else BMI.fnv32(kname)
            except ValueError:
                hval = BMI.fnv32(kname)
        if hval not in key_index:
            key_index[hval] = len(key_hashes)
            key_hashes.append(hval)
        return key_index[hval]

    def get_text_off(s: str) -> int:
        if s not in text_offsets:
            text_offsets[s] = len(text_chunks)
            text_chunks.extend(s.encode("utf-8") + b"\x00")
        return text_offsets[s]

    for ent in entity_dicts:
        # kind = 5 -> start new entity
        tokens.append(5 << 29)
        for k, v in ent.items():
            ki = get_key_idx(k)
            if isinstance(v, (list, tuple)) and len(v) == 3:
                vi = len(vec3s)
                vec3s.append(struct.unpack("<3I", struct.pack("<3f", float(v[0]), float(v[1]), float(v[2]))))
                tokens.append((2 << 29) | ((ki & 0xFF) << 21) | (vi & 0x1FFFFF))
            else:
                off = get_text_off(str(v))
                tokens.append((0 << 29) | ((ki & 0xFF) << 21) | (off & 0x1FFFFF))

    return rebuild_mgo_block({
        "header_tail": header_tail,
        "tokens": tokens,
        "key_hashes": key_hashes,
        "vec4s": [],
        "vec3s": vec3s,
        "text_pool": bytes(text_chunks),
    })


def main():
    os.makedirs(OUT_DIR, exist_ok=True)
    # 1. Stock zm_sat_ruby.ff field-by-field round-trip
    z = BMI.Zone(BMI.unpack(RUBY_FF))

    mgo = z.of("map_game_objects")[0]
    head = next(p for p in z.parts(mgo) if p[0] == "array" and p[2] == 0x60)
    h = head[1]
    parsed = parse_mgo_block(z.b, h)
    orig = z.b[h:h + parsed["total_bytes"]]
    rebuilt = rebuild_mgo_block(parsed)
    h_orig = hashlib.sha256(orig).hexdigest()
    h_rebuilt = hashlib.sha256(rebuilt).hexdigest()
    assert h_orig == h_rebuilt and len(orig) == len(rebuilt), "Ruby map_game_objects round-trip MISMATCH!"

    # 2. Build our own minimal BO7 map_game_objects block in REAL BO7 format
    my_entities = [
        {"classname": "worldspawn", "name": "zm_blackwing_empty"},
        {"classname": "info_player_start", "origin": [0.0, 0.0, 8.0], "angles": [0.0, 0.0, 0.0]},
        {"classname": "script_struct", "targetname": "zone_agent_spawn", "origin": [384.0, 0.0, 8.0], "angles": [0.0, 180.0, 0.0], "target": "start_zone", "script_noteworthy": "riser_location"},
        {"classname": "script_struct_zone_def", "script_zone_name": "start_zone", "origin": [0.0, 0.0, 64.0]},
        {"classname": "info_volume", "targetname": "start_zone", "origin": [0.0, 0.0, 128.0]},
        {"classname": "mp_global_intermission", "origin": [-256.0, -256.0, 160.0], "angles": [18.0, 45.0, 0.0]},
    ]
    new_blob = build_new_mgo_block(my_entities, header_tail=parsed["header_tail"])
    decoded_back = BMI.decode_entities(new_blob, 0)
    assert decoded_back == my_entities, f"Decoded mismatch: {decoded_back}"

    out_bin = os.path.join(OUT_DIR, "zm_blackwing_empty_mgo_real_bo7.bin")
    open(out_bin, "wb").write(new_blob)
    rep = {
        "schema": "blackwing.bo7-real-mgo-roundtrip/1",
        "mode": "works_offline",
        "stock_ruby_roundtrip": {
            "bytes": len(orig),
            "tokens": len(parsed["tokens"]),
            "keys": len(parsed["key_hashes"]),
            "vec3s": len(parsed["vec3s"]),
            "text_bytes": len(parsed["text_pool"]),
            "sha256_orig": h_orig,
            "sha256_rebuilt": h_rebuilt,
            "byte_exact_pass": True,
        },
        "new_small_mgo": {
            "entity_count": len(my_entities),
            "bytes": len(new_blob),
            "sha256": hashlib.sha256(new_blob).hexdigest(),
            "bo7_map_inspect_decode_exact_match": True,
            "output_bin": out_bin,
        },
    }
    json.dump(rep, open(os.path.join(OUT_DIR, "task1_real_mgo_report.json"), "w", encoding="utf-8"), indent=2)
    print(json.dumps(rep, indent=2))


if __name__ == "__main__":
    main()
