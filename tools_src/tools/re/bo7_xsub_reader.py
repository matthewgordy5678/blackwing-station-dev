"""Read-only BO7 .xsub (KAPI version 23) package reader: find an object by its 64-bit stream key and
decode it.

Usage:
  py -3.15 -I bo7_xsub_reader.py find <cod25 folder> <key hex> [<key hex> ...]
  py -3.15 -I bo7_xsub_reader.py extract <cod25 folder> <key hex> <out file> --oodle <oo2core_8_win64.dll>

Layout (version 23, used by MWIII / BO6 / BO7):
  header: u32 'KAPI', u16, u16 version, u64, u64 type, u64 size, 1896 bytes, then i64 file count,
          data offset, data size, hash count @0x7A0, hash offset @0x7A8, hash size
  hash entry (20 bytes): u64 key, u32 stored size << 1 | framed, u32 offset >> 7, u32 size
  framed object: frames aligned to 128, each u16 0xF01D, u64 key, 12 bytes, u8 block count @0x16,
          21-byte block records from 0x17 {u8 compression (0 stored, 3 LZ4, 6 Oodle), u32 stored,
          u32 size, u32 offset from the frame, u32 offset in the object, u32 check}
Reference: GrayWolf (GPL-3.0) XSUBCache.cpp, read only; this is our own code. Only the header and
hash table of each package are read for `find`; `extract` reads one object.
"""
import argparse
import os
import struct
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from bo7_ff_reader import Oodle  # noqa: E402  (our own, same folder)


def index_packages(folder, keys):
    found = {}
    for name in sorted(os.listdir(folder)):
        if not name.endswith(".xsub"):
            continue
        path = os.path.join(folder, name)
        with open(path, "rb") as fh:
            h = fh.read(0x7C0)
            if h[:4] != b"KAPI":
                continue
            version = struct.unpack_from("<H", h, 6)[0]
            count, off = struct.unpack_from("<qq", h, 0x7A0)
            if version < 23 or not (0 < count < (1 << 24)):
                continue
            fh.seek(off)
            table = fh.read(count * 20)
        for k in keys:
            if k in found:
                continue
            kb = struct.pack("<Q", k)
            at = table.find(kb)
            while at >= 0 and at % 20:
                at = table.find(kb, at + 1)
            if at >= 0:
                key, packed, o7, size = struct.unpack_from("<QIII", table, at)
                found[k] = dict(package=path, version=version, stored=packed >> 1, framed=packed & 1,
                                offset=o7 << 7, size=size)
        if len(found) == len(keys):
            break
    return found


def read_object(entry, oodle):
    with open(entry["package"], "rb") as fh:
        fh.seek(entry["offset"])
        stored = fh.read(entry["stored"])
    if not entry["framed"]:
        return stored[:entry["size"]]
    obj = bytearray(entry["size"])
    frame, filled = 0, 0
    while frame + 0x17 <= len(stored):
        if struct.unpack_from("<H", stored, frame)[0] != 0xF01D:
            break
        n = stored[frame + 0x16]
        end = frame + 0x17 + 21 * n
        for i in range(n):
            comp, cs, us, off, ooff, _chk = struct.unpack_from("<BIIIII", stored, frame + 0x17 + 21 * i)
            src = stored[frame + off:frame + off + cs]
            if comp == 0:
                data = src[:us]
            elif comp == 6:
                data = oodle(src, us)
            else:
                raise ValueError("block compression %d not handled" % comp)
            obj[ooff:ooff + us] = data
            filled += us
            end = max(end, frame + off + cs)
        frame = (end + 0x7F) & ~0x7F
    if filled != entry["size"]:
        raise ValueError("object filled %d of %d bytes" % (filled, entry["size"]))
    return bytes(obj)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["find", "extract"])
    ap.add_argument("folder")
    ap.add_argument("keys", nargs="+")
    ap.add_argument("--oodle")
    a = ap.parse_args()
    if a.cmd == "find":
        keys = [int(k, 16) for k in a.keys]
        for k, e in index_packages(a.folder, keys).items():
            print("%016x %s" % (k, e))
        return 0
    key, out = int(a.keys[0], 16), a.keys[1]
    e = index_packages(a.folder, [key]).get(key)
    if not e:
        sys.exit("key not found")
    data = read_object(e, Oodle(a.oodle))
    with open(out, "wb") as fh:
        fh.write(data)
    print("%016x: %d bytes from %s -> %s" % (key, len(data), os.path.basename(e["package"]), out))
    return 0


if __name__ == "__main__":
    sys.exit(main())
