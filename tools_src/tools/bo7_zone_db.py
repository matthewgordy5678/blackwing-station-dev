"""bo7_zone_db.py - which BO7 file holds which model / anim / image / material (all 9,900+ game files, read only).

It reads the index GrayWolf makes of the installed game (a .gwi file). BO7 is not needed and nothing is changed.

    py -3.12 bo7_zone_db.py stats
    py -3.12 bo7_zone_db.py find <words> [--type model|anim|image|material] [--map zm_sat_firefly] [--limit 40]
    py -3.12 bo7_zone_db.py where <exact name>            which files hold it, and on which Zombies maps it is loaded
    py -3.12 bo7_zone_db.py zone <file or part of it> [--type model]
    py -3.12 bo7_zone_db.py only <zone>                   models that are in this file and in NO always-loaded file

HONEST: "in a file" is not "loaded in the match". `loaded_on()` says which Zombies maps load the file by themselves.
Files ending in _tr.ff are extra files the game loads only for a moment or an area (streamed).
"""
import argparse
import glob
import os
import re
import struct
import sys

import numpy as np

TYPES = {0: "model", 1: "anim", 2: "image", 22: "material"}
TYPE_ID = {v: k for k, v in TYPES.items()}
GLOBS = (r"D:\zm_bo7_work\gw_cache\index\bo7_*.gwi", r"E:\zm_bo7\cache\index\bo7_*.gwi")
MAPS = ("zm_sat_firefly", "zm_sat_ruby", "zm_sat_hornet", "zm_sat_locust", "zm_sat_mantis", "zm_sat_scarab", "zm_sat_ztron4")
ALWAYS = re.compile(r"^(boot|code_post_gfx|code_pre_gfx|global|global_shared_mp|global_stream_mp|ingame|ingame_base_mp|ingame_shared_mp|"
                    r"ingame_zm|common|common_mp|common_zm)\.ff$")
ROW = np.dtype([("name", "<u8"), ("len", "<u4"), ("type", "<u4"), ("size", "<u4"), ("x", "<u4"), ("w", "<u4"), ("h", "<u4"),
                ("flags", "<u4"), ("y", "<u4")])
FILE = np.dtype([("size", "<u8"), ("name", "<u8"), ("len", "<u4"), ("first", "<u4"), ("n", "<u4"), ("pad", "<u4")])


def index_path():
    c = [p for g in GLOBS for p in glob.glob(g)]
    if not c:
        raise RuntimeError("no GrayWolf index found (%s). Open GrayWolf once on the BO7 folder." % ", ".join(GLOBS))
    return max(c, key=os.path.getmtime)


class ZoneDB:
    def __init__(self, path=None):
        self.path = path or index_path()
        with open(self.path, "rb") as fh:
            b = fh.read()
        magic, ver = b[:4], struct.unpack_from("<I", b, 4)[0]
        if magic != b"GWZI" or ver != 2:
            raise RuntimeError("%s is not a GrayWolf index of the kind this tool knows (GWZI 2)" % self.path)
        o_files, n_files, o_rows, n_rows, o_end = struct.unpack_from("<5Q", b, 0x18)
        o_pool, n_pool = struct.unpack_from("<2Q", b, 0x68)
        if o_files + n_files * 32 != o_rows or o_rows + n_rows * 40 != o_end or o_pool + n_pool != len(b):
            raise RuntimeError("%s: the parts do not fit together, the index format changed" % self.path)
        self.files = np.frombuffer(b, FILE, n_files, o_files)
        self.rows = np.frombuffer(b, ROW, n_rows, o_rows)
        self.pool = b[o_pool:o_pool + n_pool]
        self.file_names = [self._s(f["name"], f["len"]) for f in self.files]
        self.file_of = np.repeat(np.arange(n_files), self.files["n"])
        self._names = None

    def _s(self, o, n):
        return self.pool[int(o):int(o) + int(n)].decode("latin1")

    def name(self, i):
        return self._s(self.rows["name"][i], self.rows["len"][i])

    @property
    def names(self):
        """{(type, name): [row numbers]}, made on first use (about 2 s)"""
        if self._names is None:
            d, pool = {}, self.pool
            for i, (o, n, t) in enumerate(zip(self.rows["name"].tolist(), self.rows["len"].tolist(), self.rows["type"].tolist())):
                d.setdefault((t, pool[o:o + n].decode("latin1")), []).append(i)
            self._names = d
        return self._names

    def where(self, name, kind=None):
        """[(type, zone file)]"""
        out = []
        for t in ([TYPE_ID[kind]] if kind else TYPES):
            out += [(TYPES[t], self.file_names[self.file_of[i]]) for i in self.names.get((t, name), [])]
        return out

    def zone(self, part, kind=None):
        """{file: [(type, name)]} for every file whose name is, or starts with, or holds the text"""
        exact = [i for i, f in enumerate(self.file_names) if f in (part, part + ".ff")]
        hit = exact or [i for i, f in enumerate(self.file_names) if part in f]
        out = {}
        for i in hit:
            a, n = int(self.files["first"][i]), int(self.files["n"][i])
            out[self.file_names[i]] = [(TYPES.get(int(self.rows["type"][k]), "?"), self.name(k)) for k in range(a, a + n)
                                       if kind is None or int(self.rows["type"][k]) == TYPE_ID[kind]]
        return out

    def find(self, words, kind=None, on_map=None, limit=None):
        ws = [w.lower() for w in (words if isinstance(words, (list, tuple)) else words.split())]
        want = TYPE_ID[kind] if kind else None
        out = []
        for (t, n), rows in self.names.items():
            if (want is None or t == want) and all(w in n for w in ws):
                zones = sorted({self.file_names[self.file_of[i]] for i in rows})
                if on_map and not any(loaded_on(z, on_map) for z in zones):
                    continue
                out.append((TYPES.get(t, "?"), n, zones))
                if limit and len(out) >= limit:
                    break
        return out

    def only_in(self, zone, kind="model"):
        """names that this file has and no always-loaded / map file has: a test object for "did the extra file really load?" """
        z = zone if zone.endswith(".ff") else zone + ".ff"
        return sorted(n for _t, n in self.zone(z, kind).get(z, [])
                      if not any(ALWAYS.match(f) or any(loaded_on(f, m) for m in MAPS) for _k, f in self.where(n, kind)))


def loaded_on(zone_file, zm_map):
    """does this Zombies map load this file by itself? (the always-loaded files + the map's own file + its own area files)"""
    z = zone_file[:-3] if zone_file.endswith(".ff") else zone_file
    return bool(ALWAYS.match(zone_file)) or z == zm_map or (z.startswith(zm_map + "_") and z.endswith("_tr"))


def stats(db):
    u = {}
    for (t, _n) in db.names:
        u[TYPES.get(t, "?")] = u.get(TYPES.get(t, "?"), 0) + 1
    hidden = sum(1 for (t, n) in db.names if t == 2 and re.search(r"(^|_)[0-9a-f]{14,16}$", n))
    maps = {m: len({n for (t, n), rows in db.names.items() if t == 0 and any(loaded_on(db.file_names[db.file_of[i]], m) for i in rows)})
            for m in MAPS}
    return {"index": db.path, "files": len(db.file_names), "entries": len(db.rows), "different": u, "images_without_a_name": hidden,
            "models_loaded_per_map": maps}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cmd", choices=("stats", "find", "where", "zone", "only"))
    ap.add_argument("text", nargs="*")
    ap.add_argument("--type", choices=sorted(TYPE_ID))
    ap.add_argument("--map", choices=MAPS)
    ap.add_argument("--limit", type=int, default=40)
    a = ap.parse_args(argv)
    db = ZoneDB()
    t = " ".join(a.text)
    if a.cmd == "stats":
        for k, v in stats(db).items():
            print("%-24s %s" % (k, v))
    elif a.cmd == "find":
        for k, n, z in db.find(t, a.type, a.map, a.limit):
            print("%-9s %-60s %s" % (k, n, ", ".join(z[:3]) + (" +%d" % (len(z) - 3) if len(z) > 3 else "")))
    elif a.cmd == "where":
        w = db.where(t, a.type)
        for k, z in w:
            on = [m for m in MAPS if loaded_on(z, m)]
            print("%-9s %-60s loaded by itself on: %s" % (k, z, "every map" if len(on) == len(MAPS) else ", ".join(on) or "no Zombies map"))
        if not w:
            print("BO7 has nothing called %s" % t)
            return 1
    elif a.cmd == "zone":
        for z, rows in list(db.zone(t, a.type).items())[:a.limit]:
            print("%s: %d" % (z, len(rows)))
            for k, n in rows[:a.limit]:
                print("    %-9s %s" % (k, n))
    else:
        for n in db.only_in(t, a.type or "model")[:a.limit]:
            print(n)
    return 0


if __name__ == "__main__":
    sys.exit(main())
