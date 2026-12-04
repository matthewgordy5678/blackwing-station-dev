"""BO7 col_map codec (decode -> dict, encode -> bytes) for tools/newmap_gate.py.
Decodes col_map root (0x2208 bytes, including world_box_mins/maxs at +0x78), name strings,
and all zonekit-walked sub-blocks into named fields.
Works offline only."""
import os
import struct
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
from newmap_codec_com_map import _walk_parts, _decode_named_block, _encode_named_block


def decode(data: bytes) -> dict:
    parts = _walk_parts("col_map", data)
    world_box_mins = list(struct.unpack_from("<3I", data, 0x78)) if len(data) >= 0x90 else []
    world_box_maxs = list(struct.unpack_from("<3I", data, 0x84)) if len(data) >= 0x90 else []
    segs = []
    pos = 0
    for kind, off, size, tbl, cnt in sorted(parts, key=lambda x: (x[1], -x[2])):
        if off < pos or size <= 0:
            continue
        if off > pos:
            segs.append({"kind": "header_gap", "table": "col_map", "blk": _decode_named_block(data[pos:off])})
        chunk = data[off:off + size]
        if kind == "text":
            segs.append({"kind": "text", "table": tbl, "value": chunk.rstrip(b"\x00").decode("latin1")})
        else:
            segs.append({"kind": kind, "table": tbl, "count": cnt, "blk": _decode_named_block(chunk)})
        pos = off + size
    if pos < len(data):
        segs.append({"kind": "end_gap", "table": "col_map", "blk": _decode_named_block(data[pos:])})
    return {
        "asset_type": "col_map",
        "world_box_mins_bits": world_box_mins,
        "world_box_maxs_bits": world_box_maxs,
        "segments": segs,
    }


def encode(d: dict) -> bytes:
    out = bytearray()
    for seg in d["segments"]:
        if seg["kind"] == "text":
            out.extend(seg["value"].encode("latin1") + b"\x00")
        else:
            out.extend(_encode_named_block(seg["blk"]))
    return bytes(out)
