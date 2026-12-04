"""BO7 streaminginfo codec (decode -> dict, encode -> bytes) for tools/newmap_gate.py.
Decodes the 0x50-byte tile group table (name_hash@+0x08, center/half_size/box_mins/box_maxs@+0x10..0x3f,
parent@+0x40, variants@+0x42..0x46, variant_count@+0x4c, corner_count@+0x4d) plus all remaining
zonekit-walked blocks into named fields.
Works offline only."""
import os
import struct
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
from newmap_codec_com_map import _walk_parts, _decode_named_block, _encode_named_block


def decode(data: bytes) -> dict:
    parts = _walk_parts("streaminginfo", data)
    segs = []
    pos = 0
    for kind, off, size, tbl, cnt in sorted(parts, key=lambda x: (x[1], -x[2])):
        if off < pos or size <= 0:
            continue
        if off > pos:
            segs.append({"kind": "header_gap", "table": "streaminginfo", "blk": _decode_named_block(data[pos:off])})
        chunk = data[off:off + size]
        if kind == "text":
            segs.append({"kind": "text", "table": tbl, "value": chunk.rstrip(b"\x00").decode("latin1")})
        elif kind == "array" and cnt and size == cnt * 0x50:
            groups = []
            for i in range(cnt):
                r = 0x50 * i
                pre_u64, name_hash = struct.unpack_from("<QQ", chunk, r)
                c_xyz = list(struct.unpack_from("<3I", chunk, r + 0x10))
                h_xyz = list(struct.unpack_from("<3I", chunk, r + 0x1c))
                b_min = list(struct.unpack_from("<3I", chunk, r + 0x28))
                b_max = list(struct.unpack_from("<3I", chunk, r + 0x34))
                parent, v0, v1, v2, u16_48, u16_4a, n_var, n_cor, u16_4e = struct.unpack_from("<hHHHHHBBH", chunk, r + 0x40)
                groups.append({
                    "pre_u64": pre_u64, "name_hash": name_hash,
                    "center_bits": c_xyz, "half_size_bits": h_xyz,
                    "box_mins_bits": b_min, "box_maxs_bits": b_max,
                    "parent": parent, "variants": [v0, v1, v2],
                    "u16_48": u16_48, "u16_4a": u16_4a,
                    "variant_count": n_var, "corner_count": n_cor, "u16_4e": u16_4e,
                })
            segs.append({"kind": "tile_groups_80b", "table": tbl, "count": cnt, "groups": groups})
        else:
            segs.append({"kind": kind, "table": tbl, "count": cnt, "blk": _decode_named_block(chunk)})
        pos = off + size
    if pos < len(data):
        segs.append({"kind": "end_gap", "table": "streaminginfo", "blk": _decode_named_block(data[pos:])})
    return {"asset_type": "streaminginfo", "segments": segs}


def encode(d: dict) -> bytes:
    out = bytearray()
    for seg in d["segments"]:
        k = seg["kind"]
        if k == "text":
            out.extend(seg["value"].encode("latin1") + b"\x00")
        elif k == "tile_groups_80b":
            for g in seg["groups"]:
                out.extend(struct.pack("<QQ", g["pre_u64"], g["name_hash"]))
                out.extend(struct.pack("<3I", *g["center_bits"]))
                out.extend(struct.pack("<3I", *g["half_size_bits"]))
                out.extend(struct.pack("<3I", *g["box_mins_bits"]))
                out.extend(struct.pack("<3I", *g["box_maxs_bits"]))
                out.extend(struct.pack(
                    "<hHHHHHBBH",
                    g["parent"], g["variants"][0], g["variants"][1], g["variants"][2],
                    g["u16_48"], g["u16_4a"], g["variant_count"], g["corner_count"], g["u16_4e"],
                ))
        else:
            out.extend(_encode_named_block(seg["blk"]))
    return bytes(out)
