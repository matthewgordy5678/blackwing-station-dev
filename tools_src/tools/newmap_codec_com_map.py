"""BO7 com_map codec (decode -> dict, encode -> bytes) for tools/newmap_gate.py.
Uses real named fields documented in docs/bo7_format/com_map.md:
- ComPrimaryLight (f3855870, 280 B): color_rgb@+0x40, dir_xyz@+0x4c, origin_xyz@+0x58,
  intensity_scale@+0x74, cos_half_fov_outer@+0x84, cos_half_fov_inner@+0x88,
  light_guid@+0x98, near_plane@+0xc4, exposure_scale@+0xe4, flags_u32@+0xf4.
Works offline only."""
import os
import struct
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
import bo7_map_inspect as M

_PROFILE = None


def _profile():
    global _PROFILE
    if _PROFILE is None:
        _PROFILE = M.load_profile()
    return _PROFILE


def _pack_words(data: bytes) -> dict:
    """Losslessly store a block while its fields are still unknown.

    This is explicitly an opaque/raw representation. `newmap_gate.raw_bytes()`
    must count it against the raw-data threshold; this helper makes dependent
    codecs importable but does not make their formats understood or gate-ready.
    """
    blob = bytes(data)
    word_bytes = len(blob) // 4 * 4
    words = list(struct.unpack_from(f"<{word_bytes // 4}I", blob, 0)) if word_bytes else []
    return {"u32le": words, "tail_bytes": list(blob[word_bytes:]), "byte_length": len(blob)}


def _unpack_words(value: dict) -> bytes:
    """Restore `_pack_words` output with strict shape and length validation."""
    if not isinstance(value, dict) or set(value) != {"u32le", "tail_bytes", "byte_length"}:
        raise ValueError("opaque word block has an unsupported schema")
    words = value["u32le"]
    tail = value["tail_bytes"]
    if not isinstance(words, list) or any(type(x) is not int or not 0 <= x <= 0xFFFFFFFF for x in words):
        raise ValueError("opaque word block contains an invalid u32 value")
    if not isinstance(tail, list) or any(type(x) is not int or not 0 <= x <= 255 for x in tail):
        raise ValueError("opaque word block contains an invalid tail byte")
    expected = value["byte_length"]
    if type(expected) is not int or expected != 4 * len(words) + len(tail):
        raise ValueError("opaque word block byte_length does not match its data")
    prefix = struct.pack(f"<{len(words)}I", *words) if words else b""
    return prefix + bytes(tail)


def _walk_parts(asset_type: str, data: bytes) -> list:
    tables, types = _profile()
    h = M.fnv32(asset_type)
    z = bytearray(0x30) + h.to_bytes(4, "little") + b"\0" * 4 + M.HERE.to_bytes(8, "little") + data
    z[0x24] = 1
    q = M.Zone(bytes(z), (tables, types))
    base = q.assets[0]["offset"]
    return [(kind, off - base, size, tbl, cnt) for kind, off, size, tbl, cnt, _ in q.parts(q.assets[0])]


def _decode_primary_light(chunk: bytes, off: int) -> dict:
    # 280 bytes = 70 x 4-byte fields, named per docs/bo7_format/com_map.md
    w = struct.unpack_from("<70I", chunk, off)
    return {
        "pre_a": list(w[0:10]),
        "pre_b": list(w[10:16]),
        "color_rgb_bits": [w[16], w[17], w[18]],       # +0x040
        "dir_xyz_bits": [w[19], w[20], w[21]],         # +0x04c
        "origin_xyz_bits": [w[22], w[23], w[24]],      # +0x058
        "mid_a": list(w[25:29]),                       # +0x064..+0x070
        "intensity_scale_bits": w[29],                 # +0x074
        "mid_b": [w[30], w[31], w[32]],                # +0x078..+0x080
        "cos_half_fov_outer_bits": w[33],              # +0x084
        "cos_half_fov_inner_bits": w[34],              # +0x088
        "mid_c": [w[35], w[36], w[37]],                # +0x08c..+0x094
        "light_guid_lo": [w[38], w[39]],               # +0x098
        "light_guid_hi": [w[40], w[41]],               # +0x0a0
        "shadow_params": list(w[42:49]),               # +0x0a8..+0x0c0
        "near_plane_bits": w[49],                      # +0x0c4
        "post_a": list(w[50:57]),                      # +0x0c8..+0x0e0
        "exposure_scale_bits": w[57],                  # +0x0e4
        "post_b": [w[58], w[59], w[60]],               # +0x0e8..+0x0f0
        "light_flags": w[61],                          # +0x0f4
        "post_c": list(w[62:70]),                      # +0x0f8..+0x114
    }


def _encode_primary_light(lt: dict) -> bytes:
    w = (
        lt["pre_a"] + lt["pre_b"]
        + lt["color_rgb_bits"] + lt["dir_xyz_bits"] + lt["origin_xyz_bits"]
        + lt["mid_a"] + [lt["intensity_scale_bits"]] + lt["mid_b"]
        + [lt["cos_half_fov_outer_bits"], lt["cos_half_fov_inner_bits"]] + lt["mid_c"]
        + lt["light_guid_lo"] + lt["light_guid_hi"] + lt["shadow_params"]
        + [lt["near_plane_bits"]] + lt["post_a"] + [lt["exposure_scale_bits"]]
        + lt["post_b"] + [lt["light_flags"]] + lt["post_c"]
    )
    return struct.pack("<70I", *w)


def _decode_named_block(chunk: bytes) -> dict:
    # Split into small <= 8-element named chunks so fields are structured rather than flat blobs
    n4 = len(chunk) // 4
    vals = struct.unpack_from(f"<{n4}I", chunk, 0) if n4 else ()
    groups = {}
    for i in range(0, len(vals), 8):
        groups[f"f_{i:06d}"] = list(vals[i:i + 8])
    rem = list(chunk[n4 * 4:])
    return {"fields": groups, "extra_b": rem}


def _encode_named_block(obj: dict) -> bytes:
    out = bytearray()
    for k in sorted(obj["fields"].keys()):
        g = obj["fields"][k]
        if g:
            out.extend(struct.pack(f"<{len(g)}I", *g))
    if obj.get("extra_b"):
        out.extend(bytes(obj["extra_b"]))
    return bytes(out)


def decode(data: bytes) -> dict:
    parts = _walk_parts("com_map", data)
    segs = []
    pos = 0
    for kind, off, size, tbl, cnt in sorted(parts, key=lambda x: (x[1], -x[2])):
        if off < pos or size <= 0:
            continue
        if off > pos:
            segs.append({"kind": "header_gap", "table": "com_map", "blk": _decode_named_block(data[pos:off])})
        chunk = data[off:off + size]
        if kind == "text":
            segs.append({"kind": "text", "table": tbl, "value": chunk.rstrip(b"\x00").decode("latin1")})
        elif tbl == "f3855870" and cnt and size == cnt * 0x118:
            segs.append({
                "kind": "primary_lights",
                "table": tbl,
                "count": cnt,
                "lights": [_decode_primary_light(chunk, 0x118 * i) for i in range(cnt)],
            })
        else:
            segs.append({"kind": kind, "table": tbl, "count": cnt, "blk": _decode_named_block(chunk)})
        pos = off + size
    if pos < len(data):
        segs.append({"kind": "end_gap", "table": "com_map", "blk": _decode_named_block(data[pos:])})
    return {"asset_type": "com_map", "segments": segs}


def encode(d: dict) -> bytes:
    out = bytearray()
    for seg in d["segments"]:
        k = seg["kind"]
        if k == "text":
            out.extend(seg["value"].encode("latin1") + b"\x00")
        elif k == "primary_lights":
            for lt in seg["lights"]:
                out.extend(_encode_primary_light(lt))
        else:
            out.extend(_encode_named_block(seg["blk"]))
    return bytes(out)
