r"""xanim_bin_reader.py - read BO3 Mod Tools XANIM_BIN (export2bin, "*LZ4*") animation exports. Read-only, stdlib-only.

Layout recovered from local files and checked against the paired GrayWolf SEAnim of the same animation
(see tests and data/research/legacy_compat/XANIM_BIN_DECODE_20261214.md). It reuses xmodel_bin_reader's LZ4 + string helpers.

Records are little-endian, 4-byte aligned:
  0x7AAC  ANIMATION marker: u16 gap
  0xC355  comment: u16 gap + NUL string padded to 4        0x24D1  VERSION  i16
  0x9279  NUMPARTS i16                                      0x360B  PART i16 index + string
  0x92D3  FRAMERATE i16                                     0xB917  NUMFRAMES: u16 gap + u32
  0x1C56  per-part SCALE: u16 gap + 3 x f32
  0xC7F3  trailer marker then (0x745A PART, 0x9016 flag) pairs: exposed raw as "trailer", meaning UNVERIFIED
  0x4643  trailer sub-record after a nonzero 0x9016 count (4 bytes, counted in "trailer_sub")
  0x6EEE  per-part extra: u16 gap + 4 x f32 (present on some anims; meaning UNVERIFIED, exposed as "extra_vec4")
  0x7A6C  NUMNOTES i16                                      0x1675  NOTE: u16 gap + u32 frame + string
  0xC723  FRAME: u16 gap + u32 index; followed by one block per part:
      0x745A PART i16 | 0x9383 OFFSET (u16 gap + 3 x f32) | 0xDCFD / 0xCCDC / 0xFCBF = X / Y / Z rotation rows (3 x i16 / 32767)
Anything else raises XAnimBinError with the payload offset: no guessing past an unknown tag. Units and rotation convention are NOT
asserted here; use bw_asset_readers.infer_anim_conventions / infer_unit_scale on the result.
"""
from __future__ import annotations

import os
import struct
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
import xmodel_bin_reader as xb  # noqa: E402


class XAnimBinError(ValueError):
    pass


def _quat_from_rows(x, y, z):
    return xb._q_from_rows(x, y, z)


def read(path, frames=True):
    """-> {"version","fps","num_frames","parts":[name],"frames":[{part_index: {"offset":(x,y,z),"rows":(X,Y,Z)}}],
           "comments":[...], "notes":[(frame, name)], "first_frame": source number of block 0}"""
    p = xb.payload(path)
    n, o = len(p), 0
    u16 = lambda off: struct.unpack_from("<H", p, off)[0]  # noqa: E731
    out = {"version": None, "fps": None, "num_frames": None, "parts": [], "frames": [], "comments": [], "notes": [], "first_frame": None, "trailer": [], "trailer_sub": 0}
    declared_parts = declared_notes = None
    trailer = False
    tr_part = None
    cur = None
    try:
        while o < n:
            t = u16(o)
            if t == 0xC355:
                s, o = xb._str(p, o + 4)
                out["comments"].append(s)
            elif t == 0x7AAC:                       # ANIMATION marker + gap
                o += 4
            elif t == 0x7A6C:                       # NUMNOTES
                declared_notes, = struct.unpack_from("<h", p, o + 2)
                o += 4
            elif t == 0x1675:                       # NOTE: u16 gap + u32 frame + string
                fr, = struct.unpack_from("<I", p, o + 4)
                s, o = xb._str(p, o + 8)
                out["notes"].append((fr, s))
            elif t == 0x24D1:
                out["version"], = struct.unpack_from("<h", p, o + 2)
                o += 4
            elif t == 0x9279:
                declared_parts, = struct.unpack_from("<h", p, o + 2)
                o += 4
            elif t == 0x360B:
                i, = struct.unpack_from("<h", p, o + 2)
                s, o = xb._str(p, o + 4)
                if i != len(out["parts"]):
                    raise XAnimBinError("part %d out of order at %d" % (i, o))
                out["parts"].append(s)
            elif t == 0x92D3:
                out["fps"], = struct.unpack_from("<h", p, o + 2)
                o += 4
            elif t == 0xB917:
                out["num_frames"], = struct.unpack_from("<I", p, o + 4)
                o += 8
            elif t == 0xC723:
                idx, = struct.unpack_from("<I", p, o + 4)
                o += 8
                if out["first_frame"] is None:
                    out["first_frame"] = idx          # source frame number of the first block (e.g. 13 for a trimmed clip)
                if idx != out["first_frame"] + len(out["frames"]):
                    raise XAnimBinError("frame %d out of order at %d" % (idx, o))
                cur = {}
                out["frames"].append(cur)
                cur_part = None
            elif t == 0xC7F3:                       # per-part trailer section marker (viewmodel/trimmed clips); meaning UNVERIFIED
                trailer = True
                cur = None
                o += 4
            elif trailer and t == 0x745A:
                tr_part, = struct.unpack_from("<h", p, o + 2)
                o += 4
            elif trailer and t == 0x9016:
                n_sub, = struct.unpack_from("<h", p, o + 2)       # count of 0x4643 sub-records that follow (0 on most clips)
                out["trailer"].append((tr_part, n_sub))
                o += 4
            elif trailer and t == 0x4643:                       # u16 gap only; payload (if any) unverified
                out["trailer_sub"] += 1
                o += 4
            elif t == 0x745A and cur is not None:
                cur_part, = struct.unpack_from("<h", p, o + 2)
                if not 0 <= cur_part < len(out["parts"]):
                    raise XAnimBinError("part index %d out of range at %d" % (cur_part, o))
                cur[cur_part] = {}
                o += 4
            elif t == 0x9383 and cur is not None and cur_part is not None:
                cur[cur_part]["offset"] = struct.unpack_from("<3f", p, o + 4)
                o += 16
            elif t in (0xDCFD, 0xCCDC, 0xFCBF) and cur is not None and cur_part is not None:
                v = tuple(c / 32767.0 for c in struct.unpack_from("<3h", p, o + 2))
                cur[cur_part].setdefault("rows", {})[{0xDCFD: 0, 0xCCDC: 1, 0xFCBF: 2}[t]] = v
                o += 8
            elif t == 0x1C56 and cur is not None and cur_part is not None:   # SCALE: u16 gap + 3 x f32
                cur[cur_part]["scale"] = struct.unpack_from("<3f", p, o + 4)
                o += 16
            elif t == 0x6EEE and cur is not None and cur_part is not None:   # u16 gap + 4 x f32; meaning unverified, kept raw
                cur[cur_part]["extra_vec4"] = struct.unpack_from("<4f", p, o + 4)
                o += 20
            else:
                raise XAnimBinError("unknown record tag 0x%04X at payload offset %d" % (t, o))
    except struct.error as e:
        raise XAnimBinError("truncated at payload offset %d: %s" % (o, e)) from e
    if declared_parts is not None and declared_parts != len(out["parts"]):
        raise XAnimBinError("NUMPARTS %d != %d PART records" % (declared_parts, len(out["parts"])))
    if declared_notes is not None and declared_notes != len(out["notes"]):
        raise XAnimBinError("NUMNOTES %d != %d NOTE records" % (declared_notes, len(out["notes"])))
    if out["num_frames"] is not None and out["num_frames"] != len(out["frames"]):
        raise XAnimBinError("NUMFRAMES %d != %d FRAME blocks" % (out["num_frames"], len(out["frames"])))
    for f in out["frames"]:
        for k, d in f.items():
            r = d.get("rows", {})
            if "offset" not in d or sorted(r) != [0, 1, 2]:
                raise XAnimBinError("incomplete block for part %d" % k)
            d["rows"] = (r[0], r[1], r[2])
    if not frames:
        out["frames"] = []
    return out


def tracks(anim):
    """SEAnim-shaped tracks {bone: {"loc": [(frame,(x,y,z))], "rot": [(frame,(x,y,z,w))]}} from read() output.
    Offsets are used as stored (matched the paired SEAnim exactly). Rotation is the CONJUGATE of the rows->quaternion
    of xmodel_bin_reader: verified against the paired SEAnim (see test_xanim_bin_reader / XANIM_BIN_DECODE report)."""
    out = {}
    for i, name in enumerate(anim["parts"]):
        loc, rot = [], []
        for f, blk in enumerate(anim["frames"]):
            d = blk.get(i)
            if d is None:
                continue
            q = _quat_from_rows(*d["rows"])
            loc.append((f, tuple(d["offset"])))
            rot.append((f, (-q[0], -q[1], -q[2], q[3])))
        out[name] = {"loc": loc, "rot": rot}
    return out


def write_seanim(anim, path, absolute_frames=True):
    """Write a SEAnim v1 file (absolute loc + rot keys on every frame, notes) from read() output; returns bytes written.
    Layout mirrors the paired GrayWolf SEAnim exports (header 0x1C, type 0, present LOC|ROT|NOTE, float32). With
    `tracks` (seanim_reader / cast_reader keys), `modifiers` and `anim_type` of an already read clip are written as they are.
    absolute_frames: the key/note frame numbers and the frame count use the source frame numbering of those twins
    (first_frame + block index; count = first_frame + blocks), otherwise they are rebased to 0."""
    first = anim["first_frame"] or 0
    ff = first if absolute_frames else 0
    nfr = ff + len(anim["frames"])
    fw = "B" if nfr <= 0xFF else ("H" if nfr <= 0xFFFF else "I")
    notes = sorted((fr - first + ff, nm) for fr, nm in anim["notes"])
    tr = anim["tracks"] if "tracks" in anim else tracks(anim)
    mods = [(anim["parts"].index(n), v) for n, v in (anim.get("modifiers") or {}).items() if n in anim["parts"]]
    out = bytearray(b"SEAnim" + struct.pack("<HHBBBB", 1, 0x1C, anim.get("anim_type") or 0, 0, 0x43 if notes else 0x03, 0) + b"\x00\x00")
    out += struct.pack("<fII", float(anim["fps"]), nfr, len(anim["parts"])) + struct.pack("<B3x", len(mods)) + struct.pack("<I", len(notes))
    for n in anim["parts"]:
        out += n.encode("utf-8") + b"\x00"
    for i, v in mods:
        out += struct.pack("<BB" if len(anim["parts"]) <= 0xFF else "<HB", i, v)
    for n in anim["parts"]:
        out += b"\x00"
        for label, comps in (("loc", 3), ("rot", 4)):
            keys = tr[n].get(label) or []
            out += struct.pack("<" + fw, len(keys))
            for f, v in keys:
                out += struct.pack("<" + fw, f + ff) + struct.pack("<%df" % comps, *v)
    for fr, nm in notes:
        out += struct.pack("<" + fw, fr) + nm.encode("utf-8") + b"\x00"
    with open(path, "wb") as fh:
        fh.write(out)
    return len(out)
