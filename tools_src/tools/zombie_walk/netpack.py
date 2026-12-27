"""netpack.py: puts a finished walk net (walk.asset of walknet.py) into a copy of a map's floor pack, or into a small pack of its own. BO7 takes a net that stands in any loaded pack;
nothing has to call it. Files only, never loaded in BO7 (12-24).

  py -3.15 -B netpack.py <floor pack folder, only read> <walk.asset> <new folder>                             the floor pack with the net in it
  py -3.15 -B netpack.py <floor pack folder, only read> <walk.asset> <new folder> <name> <map,map>            a small pack with only the net"""
import hashlib
import json
import os
import re
import struct
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
TOOLS = next(p for p in (os.path.join(HERE, "..", "..", "tools"), os.path.join(HERE, ".."), HERE, *sys.path) if os.path.isfile(os.path.join(p, "own_level", "_place.py")))
for _p in (TOOLS, os.path.join(TOOLS, "own_level")):
    if _p not in sys.path:
        sys.path.insert(0, _p)
import _place  # noqa: E402,F401   first: it knows where the shared tools are
import bo7_block_keys as BK  # noqa: E402
import build_empty as E  # noqa: E402
import fix_names as F  # noqa: E402

N, W = F.N, F.W
ROW = bytes.fromhex("3bbae5e500000000ffffffffffffffff")        # the line itself, the same in every BO7 file and in Nuketown Zombies' pack


class NetPackError(Exception):
    pass


def with_net(raw, net):
    """the data of a pack -> the same data with the net as its last part"""
    A = BK.block_walk(raw)["zone"].assets
    if not A or [a for a in A if a["type"] == "navmesh"]:
        raise NetPackError("the pack is empty or has a walk net already")
    n, at = len(A), A[0]["offset"] - 16 * len(A)
    hd = bytearray(raw[:at])
    words, many = struct.unpack_from("<II", hd, 0x20)
    if struct.unpack_from("<I", hd, 0x10)[0] != n or many != n or words not in (0, (n + 31) // 32):
        raise NetPackError("the head of the pack looks different")
    if A[-1]["offset"] + A[-1]["size"] != len(raw):
        raise NetPackError("something stands behind the last part of the pack")
    struct.pack_into("<I", hd, 0x10, n + 1)
    struct.pack_into("<II", hd, 0x20, (n + 32) // 32 if words else 0, n + 1)     # most packs have 0 here, Nuketown Zombies' too
    return bytes(hd) + raw[at:at + 16 * n] + ROW + raw[at + 16 * n:] + net


def alone(raw, net):
    """the head of a floor pack -> a pack that holds the net and nothing else. 12-26: also of a pack with several squares. Until then every map wider
    than one square lost its good net here; its head differs from a small map's only in how many parts it names"""
    A = BK.block_walk(raw)["zone"].assets
    n = len(A)
    if not n or A[0]["offset"] != 48 + 16 * n or A[-1]["offset"] + A[-1]["size"] != len(raw) or any(a["type"] != A[0]["type"] for a in A):
        raise NetPackError("only a pack with nothing but floor squares can be the pattern of a pack for the net alone")
    hd = bytearray(raw[:48])
    words, many = struct.unpack_from("<II", hd, 0x20)
    if struct.unpack_from("<I", hd, 0x10)[0] != n or many != n or words not in (0, (n + 31) // 32):
        raise NetPackError("the head of the pack looks different")
    struct.pack_into("<I", hd, 0x10, 1)
    struct.pack_into("<I", hd, 0x24, 1)
    return bytes(hd) + ROW + net


def make(pack, net, out, name=None, maps=None, title=None):
    """pack: folder with mod.ff and mod.json (only read); net: the bytes of a walk net; out: new folder -> report
    Without a name: the pack with the net added. With a name: a small pack of its own, loaded with `maps`"""
    if os.path.exists(out):
        raise NetPackError("the folder is there already: " + out)
    with open(os.path.join(pack, "mod.ff"), "rb") as f:
        b = f.read()
    with open(os.path.join(pack, "mod.json"), encoding="utf-8") as f:
        info = json.load(f)
    p = W.parse(b)
    zone, raw = W.name_of(b, p), W.raw_of(b, p, E.OODLE)
    cut = lambda r, a: r[a["offset"]:a["offset"] + a["size"]]  # noqa: E731
    if name:
        if not re.fullmatch("[a-z0-9_]{3,48}", name) or not maps:
            raise NetPackError("the small pack needs a name and the maps it is loaded with")
        zone, new = "kmod_" + name, alone(raw, net)
        info = {"name": title or name, "author": "Blackwing", "version": "1", "type": "script", "requires": ["stock_mod_zones"], "zone_load": "per_map",
                "zone_maps": list(maps), "description": "The walk net of this map: BO7's own zombie brain finds its ways on it. Not played in BO7 yet."}
        want = []
    else:
        new, want = with_net(raw, net), [(a["type"], a["name"], cut(raw, a)) for a in BK.block_walk(raw)["zone"].assets]
    Z = BK.block_walk(new)["zone"].assets
    if [(z["type"], z["name"], cut(new, z)) for z in Z[:-1]] != want or Z[-1]["type"] != "navmesh" or cut(new, Z[-1]) != net:
        raise NetPackError("the pack does not read back as it was made")
    if BK.undefined(new):
        raise NetPackError("undefined texts")
    N._block_guard(new, zone)
    h = bytearray(N.grow_blocks(bytes(b[:0xE0]), len(new) - len(raw)))
    struct.pack_into("<Q", h, 0x38, len(new))
    nb = W.write(new, zone, bytes(h), p["tafa"], p["signature"], p["blob"], bytes(b[p["fs_at"]:p["fs_at"] + W.CHUNK]))
    bad = N.smz_admission(nb, zone) + [k for k, ok in W.verify(nb)[0].items() if not ok]
    if bad or W.raw_of(nb, W.parse(nb), E.OODLE) != new:
        raise NetPackError("the written pack was refused: %s" % bad)
    os.makedirs(out)
    with open(os.path.join(out, "mod.ff"), "xb") as f:
        f.write(nb)
    with open(os.path.join(out, "mod.json"), "x", encoding="utf-8") as f:
        json.dump(info, f, indent=1)
    return {"zone": zone, "parts": len(Z), "net": "%016x" % Z[-1]["name"], "net_bytes": len(net), "made_from": hashlib.sha256(b).hexdigest(),
            "sha256": hashlib.sha256(nb).hexdigest(), "level": "offline only, never loaded in BO7"}


if __name__ == "__main__":
    if len(sys.argv) not in (4, 6):
        sys.exit(__doc__)
    with open(sys.argv[2], "rb") as _f:
        print(json.dumps(make(sys.argv[1], _f.read(), sys.argv[3], *([sys.argv[4], sys.argv[5].split(",")] if len(sys.argv) == 6 else []))))
