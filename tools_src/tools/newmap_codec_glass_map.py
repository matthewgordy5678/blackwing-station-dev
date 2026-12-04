"""BO7 glass_map codec (decode -> dict, encode -> bytes) for tools/newmap_gate.py.
- Root SELF: 0x10 bytes (name_hash@0x00, glass_data_ptr@0x08)
- glass_data (f3850950, 0x28 bytes): verts_ptr@0x00, vert_count@0x08 (12B each),
  pad@0x0C, piece_count@0x10, pad@0x14, pieces_ptr@0x18 (24B each), init_ptr@0x20.
Empty glass_map (hornet/scarab) = 56 bytes (0x10 + 0x28, all sub-ptrs 0).
Works offline only."""
import struct


def decode(data: bytes) -> dict:
    name_hash, data_ptr = struct.unpack_from("<2Q", data, 0)
    pos = 0x10
    data_prefix = None
    glass_data = None
    if data_ptr != 0:
        if (data_ptr >> 63) != 0:
            data_prefix = struct.unpack_from("<Q", data, pos)[0]
            pos += 8
        verts_ptr, vert_cnt, pad_c, piece_cnt, pad_14, pieces_ptr, init_ptr = struct.unpack_from("<QIIIIQQ", data, pos)
        pos += 0x28
        verts_pref, verts = None, None
        if verts_ptr != 0:
            if (verts_ptr >> 63) != 0:
                verts_pref = struct.unpack_from("<Q", data, pos)[0]
                pos += 8
            verts = [list(struct.unpack_from("<3I", data, pos + 12 * i)) for i in range(vert_cnt)]
            pos += 12 * vert_cnt
        pieces_pref, pieces = None, None
        if pieces_ptr != 0:
            if (pieces_ptr >> 63) != 0:
                pieces_pref = struct.unpack_from("<Q", data, pos)[0]
                pos += 8
            raw_pieces = [struct.unpack_from("<QIHhQ", data, pos + 24 * i) for i in range(piece_cnt)]
            pos += 24 * piece_cnt
            pieces = []
            for p_name_ptr, p_u32_8, p_idx_cnt, p_i16_e, p_idx_ptr in raw_pieces:
                nm_pref, nm_str = None, None
                if p_name_ptr != 0:
                    if (p_name_ptr >> 63) != 0:
                        nm_pref = struct.unpack_from("<Q", data, pos)[0]
                        pos += 8
                    if (p_name_ptr & 0x9000000000000000) != 0:
                        end_s = data.index(b"\x00", pos)
                        nm_str = data[pos:end_s].decode("latin1")
                        pos = end_s + 1
                p_extra_u32 = struct.unpack_from("<I", data, pos)[0]
                pos += 4
                idx_pref, idx_vals = None, None
                if p_idx_ptr != 0:
                    if (p_idx_ptr >> 63) != 0:
                        idx_pref = struct.unpack_from("<Q", data, pos)[0]
                        pos += 8
                    idx_vals = list(struct.unpack_from(f"<{p_idx_cnt}H", data, pos))
                    pos += p_idx_cnt * 2
                pieces.append({
                    "name_ptr": p_name_ptr, "u32_8": p_u32_8, "idx_cnt": p_idx_cnt, "i16_e": p_i16_e, "idx_ptr": p_idx_ptr,
                    "name_shared_prefix": nm_pref, "name": nm_str, "extra_u32": p_extra_u32,
                    "idx_shared_prefix": idx_pref, "indices": idx_vals,
                })
        init_pref, init_block = None, None
        if init_ptr != 0:
            if (init_ptr >> 63) != 0:
                init_pref = struct.unpack_from("<Q", data, pos)[0]
                pos += 8
            b_ptr, o_ptr, b_len, o_cnt, pad_16 = struct.unpack_from("<QQIHH", data, pos)
            pos += 0x18
            b_pref, b_u32, b_rem = None, None, ""
            if b_ptr != 0:
                if (b_ptr >> 63) != 0:
                    b_pref = struct.unpack_from("<Q", data, pos)[0]
                    pos += 8
                if (b_ptr & 0x9000000000000000) != 0:
                    n_u32 = b_len // 4
                    b_u32 = list(struct.unpack_from(f"<{n_u32}I", data, pos))
                    b_rem = data[pos + n_u32 * 4:pos + b_len].hex()
                    pos += b_len
            o_pref, o_vals = None, None
            if o_ptr != 0:
                if (o_ptr >> 63) != 0:
                    o_pref = struct.unpack_from("<Q", data, pos)[0]
                    pos += 8
                if (o_ptr & 0x9000000000000000) != 0:
                    o_vals = list(struct.unpack_from(f"<{o_cnt}I", data, pos))
                    pos += o_cnt * 4
            init_block = {
                "state_ptr": b_ptr, "offsets_ptr": o_ptr, "state_len": b_len, "offset_count": o_cnt, "pad_16": pad_16,
                "state_shared_prefix": b_pref, "state_words_u32": b_u32, "raw_state_rem_hex": b_rem,
                "offsets_shared_prefix": o_pref, "offsets_u32": o_vals,
            }
        glass_data = {
            "verts_ptr": verts_ptr,
            "pad_c": pad_c,
            "pad_14": pad_14,
            "pieces_ptr": pieces_ptr,
            "init_ptr": init_ptr,
            "verts_shared_prefix": verts_pref,
            "verts_bits": verts,
            "pieces_shared_prefix": pieces_pref,
            "pieces_u64": pieces,
            "init_shared_prefix": init_pref,
            "init_block": init_block,
        }
    tail = data[pos:]
    return {
        "name_hash": name_hash,
        "data_ptr": data_ptr,
        "data_shared_prefix": data_prefix,
        "glass_data": glass_data,
        "raw_init_tail_hex": tail.hex() if tail else "",
    }


def encode(d: dict) -> bytes:
    out = bytearray(struct.pack("<2Q", d["name_hash"], d["data_ptr"]))
    gd = d.get("glass_data")
    if gd is not None:
        if d.get("data_shared_prefix") is not None:
            out.extend(struct.pack("<Q", d["data_shared_prefix"]))
        verts = gd.get("verts_bits")
        pieces = gd.get("pieces_u64")
        out.extend(struct.pack(
            "<QIIIIQQ",
            gd["verts_ptr"],
            len(verts) if verts is not None else 0,
            gd["pad_c"],
            len(pieces) if pieces is not None else 0,
            gd["pad_14"],
            gd["pieces_ptr"],
            gd["init_ptr"],
        ))
        if gd["verts_ptr"] != 0:
            if gd.get("verts_shared_prefix") is not None:
                out.extend(struct.pack("<Q", gd["verts_shared_prefix"]))
            for v in verts:
                out.extend(struct.pack("<3I", *v))
        if gd["pieces_ptr"] != 0:
            if gd.get("pieces_shared_prefix") is not None:
                out.extend(struct.pack("<Q", gd["pieces_shared_prefix"]))
            for p in pieces:
                out.extend(struct.pack("<QIHhQ", p["name_ptr"], p["u32_8"], p["idx_cnt"], p["i16_e"], p["idx_ptr"]))
            for p in pieces:
                if p["name_ptr"] != 0:
                    if p.get("name_shared_prefix") is not None:
                        out.extend(struct.pack("<Q", p["name_shared_prefix"]))
                    if p.get("name") is not None:
                        out.extend(p["name"].encode("latin1") + b"\x00")
                out.extend(struct.pack("<I", p["extra_u32"]))
                if p["idx_ptr"] != 0:
                    if p.get("idx_shared_prefix") is not None:
                        out.extend(struct.pack("<Q", p["idx_shared_prefix"]))
                    if p.get("indices") is not None:
                        out.extend(struct.pack(f"<{len(p['indices'])}H", *p["indices"]))
        ib = gd.get("init_block")
        if gd["init_ptr"] != 0 and ib is not None:
            if gd.get("init_shared_prefix") is not None:
                out.extend(struct.pack("<Q", gd["init_shared_prefix"]))
            out.extend(struct.pack("<QQIHH", ib["state_ptr"], ib["offsets_ptr"], ib["state_len"], ib["offset_count"], ib["pad_16"]))
            if ib["state_ptr"] != 0:
                if ib.get("state_shared_prefix") is not None:
                    out.extend(struct.pack("<Q", ib["state_shared_prefix"]))
                if ib.get("state_words_u32") is not None:
                    out.extend(struct.pack(f"<{len(ib['state_words_u32'])}I", *ib["state_words_u32"]))
                    if ib.get("raw_state_rem_hex"):
                        out.extend(bytes.fromhex(ib["raw_state_rem_hex"]))
            if ib["offsets_ptr"] != 0:
                if ib.get("offsets_shared_prefix") is not None:
                    out.extend(struct.pack("<Q", ib["offsets_shared_prefix"]))
                if ib.get("offsets_u32") is not None:
                    out.extend(struct.pack(f"<{len(ib['offsets_u32'])}I", *ib["offsets_u32"]))
    if d.get("raw_init_tail_hex"):
        out.extend(bytes.fromhex(d["raw_init_tail_hex"]))
    return bytes(out)
