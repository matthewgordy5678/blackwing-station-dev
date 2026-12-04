"""BO7 map_game_objects codec (decode -> dict, encode -> bytes) for tools/newmap_gate.py.
Format documented in docs/BO7_NEW_MAP_RESEARCH.md section 3:
- Root SELF struct: 0x90 bytes (name_hash@0x00, entity_block_ptr@0x10, sub-block ptrs@0x18..0x38)
- Entity block header (0x60 bytes): u32 token_count, key_count, vec4_count, vec3_count, text_len
- Followed by: tokens (u32[]), key_hashes (u64[]), vec4s (4x f32/u32[]), vec3s (3x f32/u32[]),
  and null-terminated UTF-8 text pool.
Works offline only."""
import struct


def decode(data: bytes) -> dict:
    assert len(data) >= 0x90, "map_game_objects shorter than 0x90 root struct"
    # Root 0x90 header: 18 u64 fields
    root_u64 = list(struct.unpack_from("<18Q", data, 0))
    ent_ptr = root_u64[2]  # offset 0x10
    pos = 0x90
    ent_shared_prefix = None
    ent_block = None

    if ent_ptr != 0:
        if (ent_ptr >> 63) != 0:
            ent_shared_prefix = struct.unpack_from("<Q", data, pos)[0]
            pos += 8
        nt, nk, n4, n3, ns = struct.unpack_from("<5I", data, pos)
        hdr_tail_u32 = list(struct.unpack_from("<19I", data, pos + 20))
        c = pos + 0x60
        raw_tokens = struct.unpack_from(f"<{nt}I", data, c)
        tokens = [[t >> 29, (t >> 21) & 0xFF, t & 0x1FFFFF] for t in raw_tokens]
        c += 4 * nt
        key_hashes = list(struct.unpack_from(f"<{nk}Q", data, c))
        c += 8 * nk
        vec4s = [list(struct.unpack_from("<4I", data, c + 16 * i)) for i in range(n4)]
        c += 16 * n4
        vec3s = [list(struct.unpack_from("<3I", data, c + 12 * i)) for i in range(n3)]
        c += 12 * n3
        text_bytes = data[c:c + ns]
        c += ns
        # Split null-terminated strings while preserving exact trailing null structure
        texts = text_bytes.decode("latin1").split("\x00")
        ent_block = {
            "header_tail_u32": hdr_tail_u32,
            "tokens": tokens,
            "key_hashes": key_hashes,
            "vec4s_bits": vec4s,
            "vec3s_bits": vec3s,
            "texts": texts,
        }
        pos = c

    # Embedded f386d900 spatial/index sub-block at root +0x40 (6 typed arrays)
    sp_ptrs = list(struct.unpack_from("<6Q", data, 0x40))
    sp_counts = list(struct.unpack_from("<5I", data, 0x70))  # @0x70, 0x74, 0x78, 0x7c, 0x80
    sp_defs = [
        ("entries_24b", sp_ptrs[0], sp_counts[0], "<3Q", 24),
        ("nodes_32b",   sp_ptrs[1], sp_counts[1], "<4Q", 32),
        ("bounds_a_20b", sp_ptrs[2], sp_counts[2], "<5I", 20),
        ("bounds_b_20b", sp_ptrs[3], sp_counts[3], "<5I", 20),
        ("triples_12b", sp_ptrs[4], sp_counts[4], "<3I", 12),
        ("indices_2b",  sp_ptrs[5], sp_counts[0], "<H",   2),
    ]
    spatial_block = {}
    for sname, ptr, cnt, fmt, stride in sp_defs:
        if ptr != 0:
            pref = None
            if (ptr >> 63) != 0:
                pref = struct.unpack_from("<Q", data, pos)[0]
                pos += 8
            items = None
            if (ptr & 0x9000000000000000) != 0:
                items = [list(struct.unpack_from(fmt, data, pos + stride * i)) if len(fmt) > 2 else struct.unpack_from(fmt, data, pos + stride * i)[0] for i in range(cnt)]
                pos += cnt * stride
            spatial_block[sname] = {"shared_prefix": pref, "items": items}

    tail = data[pos:]
    return {
        "name_hash": root_u64[0],
        "root_fields_u64": root_u64[1:],
        "ent_shared_prefix": ent_shared_prefix,
        "entity_block": ent_block,
        "spatial_block": spatial_block,
        "raw_subblocks_hex": tail.hex() if tail else "",
    }


def encode(d: dict) -> bytes:
    root_u64 = [d["name_hash"]] + d["root_fields_u64"]
    out = bytearray(struct.pack("<18Q", *root_u64))
    ent = d.get("entity_block")
    if ent is not None:
        if d.get("ent_shared_prefix") is not None:
            out.extend(struct.pack("<Q", d["ent_shared_prefix"]))
        tokens = [(t[0] << 29) | ((t[1] & 0xFF) << 21) | (t[2] & 0x1FFFFF) for t in ent["tokens"]]
        key_hashes = ent["key_hashes"]
        vec4s = ent["vec4s_bits"]
        vec3s = ent["vec3s_bits"]
        text_bytes = "\x00".join(ent["texts"]).encode("latin1")
        out.extend(struct.pack("<5I", len(tokens), len(key_hashes), len(vec4s), len(vec3s), len(text_bytes)))
        out.extend(struct.pack("<19I", *ent["header_tail_u32"]))
        if tokens:
            out.extend(struct.pack(f"<{len(tokens)}I", *tokens))
        if key_hashes:
            out.extend(struct.pack(f"<{len(key_hashes)}Q", *key_hashes))
        for v in vec4s:
            out.extend(struct.pack("<4I", *v))
        for v in vec3s:
            out.extend(struct.pack("<3I", *v))
        out.extend(text_bytes)
    sp = d.get("spatial_block") or {}
    for sname, fmt in (
        ("entries_24b", "<3Q"), ("nodes_32b", "<4Q"), ("bounds_a_20b", "<5I"),
        ("bounds_b_20b", "<5I"), ("triples_12b", "<3I"), ("indices_2b", "<H"),
    ):
        if sname in sp:
            blk = sp[sname]
            if blk.get("shared_prefix") is not None:
                out.extend(struct.pack("<Q", blk["shared_prefix"]))
            items = blk.get("items")
            if items is not None:
                if len(fmt) > 2:
                    for it in items:
                        out.extend(struct.pack(fmt, *it))
                else:
                    for it in items:
                        out.extend(struct.pack(fmt, it))
    if d.get("raw_subblocks_hex"):
        out.extend(bytes.fromhex(d["raw_subblocks_hex"]))
    return bytes(out)
