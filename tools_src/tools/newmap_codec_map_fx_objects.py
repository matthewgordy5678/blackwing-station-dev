"""BO7 map_fx_objects codec (decode -> dict, encode -> bytes) for tools/newmap_gate.py.
Uses bo7_map_inspect's zonekit Walker to segment map_fx_objects. Non-text blocks
remain explicitly opaque/raw u32 storage until their fields are understood; this
codec is not expected to pass the strict raw-data gate yet. Works offline only."""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
from newmap_codec_com_map import _walk_parts, _pack_words, _unpack_words


def decode(data: bytes) -> dict:
    parts = _walk_parts("map_fx_objects", data)
    segs = []
    pos = 0
    for kind, off, size, tbl, cnt in sorted(parts, key=lambda x: (x[1], -x[2])):
        if off < pos or size <= 0:
            continue
        if off > pos:
            segs.append({"kind": "header_gap", "table": "map_fx_objects", "words": _pack_words(data[pos:off])})
        chunk = data[off:off + size]
        if kind == "text":
            segs.append({"kind": "text", "table": tbl, "value": chunk.rstrip(b"\x00").decode("latin1")})
        else:
            segs.append({"kind": kind, "table": tbl, "count": cnt, "words": _pack_words(chunk)})
        pos = off + size
    if pos < len(data):
        segs.append({"kind": "tail", "table": "map_fx_objects", "words": _pack_words(data[pos:])})
    return {"asset_type": "map_fx_objects", "segments": segs}


def encode(d: dict) -> bytes:
    out = bytearray()
    for seg in d["segments"]:
        if seg["kind"] == "text":
            out.extend(seg["value"].encode("latin1") + b"\x00")
        else:
            out.extend(_unpack_words(seg["words"]))
    return bytes(out)
