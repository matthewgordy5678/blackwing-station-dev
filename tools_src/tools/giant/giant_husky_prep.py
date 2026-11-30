"""giant_husky_prep.py - clean a Husky BSP export of BO3 The Giant (zm_factory) for tools\\map_import.py.

Husky writes raw GfxWorld vertices: game units, Z UP, one OBJ group per material, no z-up header (the importer
would read it as Y-up). This script:
  - adds the "# up_axis: z" header (import with --up z --units in anyway),
  - drops groups whose material is not walkable / blocking structure (sky, decals, clip, glass, fx, water, caulk...),
  - renames material groups containing "door" (frames / trims) so the importer's named-door detection does not
    treat them as doors (the real Giant doors are script models, not BSP; doors come from the markers file),
  - drops the script-brushmodel geometry Husky leaves at the world origin when --drop-origin is given
    (Husky FAQ: brush models are exported untransformed at 0,0,0; at The Giant the origin is inside the start
    room, so check the top-down PNG first),
  - appends the prop boxes (perk machines, boxes, gum machines, Pack-a-Punch) from the fallback layout OBJ.

usage: py -3.12 -I tools\\giant\\giant_husky_prep.py <husky zm_factory.obj> [out.obj] [--fallback giant_layout.obj]
                                                      [--drop-origin R]
then:  py -3.12 -I tools\\map_import.py import <out.obj> --name imp_giant --title "The Giant" --units in --up z
           --markers D:\\zm_bo7_map_export\\giant\\fallback\\giant_markers.json --ground-plane off
       py -3.12 -I tools\\map_import.py build data\\maps\\imp_giant.json --level-fit
"""
import argparse
import os
import re

DROP = re.compile(r"sky|decal|clip|caulk|glass|window_glass|water|fog|fx_|_fx|light_?beam|volum|shadow|portal|"
                  r"cobweb|web_|blood|snow_?fall|dust|smoke|grime|overlay|trans", re.I)


def read_obj(path):
    vs, groups, cur = [], {}, "default"
    with open(path, encoding="utf-8", errors="replace") as f:
        for ln in f:
            if ln.startswith("v "):
                vs.append(tuple(float(t) for t in ln.split()[1:4]))
            elif ln.startswith("g "):
                cur = ln[2:].strip() or "default"
            elif ln.startswith("f "):
                idx = [int(t.split("/")[0]) for t in ln.split()[1:]]
                idx = [i if i > 0 else len(vs) + 1 + i for i in idx]
                for k in range(1, len(idx) - 1):
                    groups.setdefault(cur, []).append((idx[0], idx[k], idx[k + 1]))
    return vs, groups


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("husky_obj")
    ap.add_argument("out", nargs="?", default=r"D:\zm_bo7_map_export\giant\husky\giant_bsp.obj")
    ap.add_argument("--fallback", default=r"D:\zm_bo7_map_export\giant\fallback\giant_layout.obj")
    ap.add_argument("--drop-origin", type=float, default=0.0,
                    help="drop triangles whose every vertex is within R units (xy) of 0,0 and below z 0..R")
    a = ap.parse_args()
    vs, groups = read_obj(a.husky_obj)
    out_v, out_g, remap = [], [], {}
    dropped, renamed, origin_drop = [], 0, 0

    def vid(i):
        if i not in remap:
            out_v.append(vs[i - 1])
            remap[i] = len(out_v)
        return remap[i]

    for name, tris in groups.items():
        if DROP.search(name):
            dropped.append((name, len(tris)))
            continue
        nn = re.sub("door", "dr", name, flags=re.I)
        renamed += nn != name
        faces = []
        for t in tris:
            if a.drop_origin > 0 and all(abs(vs[i - 1][0]) < a.drop_origin and abs(vs[i - 1][1]) < a.drop_origin
                                         for i in t):
                origin_drop += 1
                continue
            faces.append(tuple(vid(i) for i in t))
        if faces:
            out_g.append((re.sub(r"\s+", "_", nn), faces))
    if os.path.exists(a.fallback):
        fv, fg = read_obj(a.fallback)
        base = len(out_v)
        fmap = {}
        for name, tris in fg.items():
            if not re.match(r"^p7_.*__\d+$", name):
                continue
            faces = []
            for t in tris:
                for i in t:
                    if i not in fmap:
                        out_v.append(fv[i - 1])
                        fmap[i] = len(out_v)
                faces.append(tuple(fmap[i] for i in t))
            out_g.append((name, faces))
        print("props appended from", a.fallback, ":", len([g for g in fg if re.match(r"^p7_.*__\d+$", g)]))
    os.makedirs(os.path.dirname(os.path.abspath(a.out)), exist_ok=True)
    with open(a.out, "w", encoding="utf-8") as f:
        f.write("# BO3 zm_factory (The Giant) BSP from Husky, cleaned by giant_husky_prep.py\n# up_axis: z\n")
        for v in out_v:
            f.write("v %.2f %.2f %.2f\n" % v)
        for name, faces in out_g:
            f.write("g %s\n" % name)
            for t in faces:
                f.write("f %d %d %d\n" % t)
    print("groups in %d, kept %d, dropped %d (%d tris), renamed door-named %d, origin junk tris %d"
          % (len(groups), len(out_g), len(dropped), sum(n for _, n in dropped), renamed, origin_drop))
    for n, c in sorted(dropped, key=lambda x: -x[1])[:25]:
        print("  dropped %-50s %d" % (n, c))
    print("wrote", a.out)


if __name__ == "__main__":
    main()
