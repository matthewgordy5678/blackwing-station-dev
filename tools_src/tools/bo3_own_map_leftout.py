r"""bo3_own_map_leftout.py (Claude 2, 2026-12-06, task OM-ART-001 b): which original BO3 surfaces an own-map build leaves out.

Replays the own-map build's choices read-only, piece by piece (recipe.json "pieces": box, tris, detail, ring), on the GrayWolf
map export, with the same rules as tools/bo3_map_room_to_ff.py collect() + budget():
  sky        BO3's sky ball
  blend      see-through material (alpha 'blend')
  decal      material name contains 'decal'
  helper     BO3 itself never draws it: invisible material, caulk, shadow-only walls (undrawn())
  cutout     cut-out material less than 45 % solid (holes())
  moving     door brushes (bo3_own_map.moving)
  budget     dense surfaces dropped when the piece's triangle budget (recipe tris) is full
  materials  materials past the piece's material cap (260, ring pieces 150)
Static models carry no xmodel name in the export ("smodel_N", mesh "*N"), so rows are per material (BO3 material names mostly
name their model, e.g. mtl_p7_zm_kin_...): count, example positions, images with paths and whether the image file exists.

  py -3.12 tools\bo3_own_map_leftout.py zm_theater zm_factory --out data\research\claude2_own_map_leftout.json

Never writes into the export or the build; never starts a game.
"""
from __future__ import annotations

import argparse
import collections
import json
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import bo3_map_room_to_ff as R  # noqa: E402
import bo3_own_map as O  # noqa: E402

OWN = r"E:\zm_bo7_custom_ff\_own"


def images(mp, m):
    out = {}
    for k, v in (m or {}).items():
        if isinstance(v, dict) and v.get("path"):
            p = os.path.normpath(os.path.join(os.path.dirname(mp.path), v["path"]))
            out[k] = {"path": p, "exists": os.path.isfile(p)}
    return out


def piece(mp, box, tris, detail, ring, skip, solid, cache):
    """-> [(reason, node index, material, triangle count, centre)] for every primitive in the box the build leaves out"""
    lo, hi = np.array(box[:3], float), np.array(box[3:], float)
    left, kept = [], collections.defaultdict(list)
    for ni, nd in enumerate(mp.j["nodes"]):
        if "mesh" not in nd:
            continue
        me, M = mp.j["meshes"][nd["mesh"]], R.matrix(nd)
        for q in me["primitives"]:
            a = mp.j["accessors"][q["attributes"]["POSITION"]]
            c = np.array([[x, y, z] for x in (a["min"][0], a["max"][0]) for y in (a["min"][1], a["max"][1]) for z in (a["min"][2], a["max"][2])])
            c = c @ M[:3, :3].T + M[:3, 3]
            if (c.min(0) > hi).any() or (c.max(0) < lo).any():
                continue
            mid = c.mean(0).round(1).tolist()
            gm = mp.j["materials"][q["material"]]
            name, al = gm["name"], (mp.mats.get(gm["name"]) or {}).get("alpha")
            if nd.get("name", "").startswith("sky_") or me.get("name", "").startswith("skybox"):
                left.append(("sky", ni, name, 0, mid))
                continue
            if al in ("cutout", "auto") and name not in solid:
                solid[name] = R.holes(mp, mp.mats[name])[0]
            why = ("helper" if R.undrawn(mp.mats.get(name), name) else "blend" if al == "blend" else "decal" if "decal" in name else "cutout" if solid.get(name, 1) < 0.45
                   else "moving" if any(s in name or s in me["name"] for s in skip) else None)
            if why:
                left.append((why, ni, name, 0, mid))
                continue
            prop = not nd.get("name", "").startswith(("world", "terrain", "brushmodel"))
            _r = R.prim(mp, q, detail if prop else 0, M, cache, with_extras=True)   # UCE-1213: extras carried
            v, n, uv, t = _r[0], _r[1], _r[2], _r[3]
            v = v.astype(float) @ M[:3, :3].T + M[:3, 3]
            k = v[t].mean(1)
            t = t[((k > lo) & (k < hi)).all(1)]
            if not len(t):
                continue
            area = np.linalg.norm(np.cross(v[t[:, 1]] - v[t[:, 0]], v[t[:, 2]] - v[t[:, 0]]), axis=1).sum() / 2
            kept[name].append((area / len(t), len(t), ni, mid))
    # budget(): fewest triangles per area first until tris is full, then the material cap by total area
    order = sorted(((d, m, i) for m, l in kept.items() for i, (d, _n, _ni, _c) in enumerate(l)), reverse=True)
    used, keep = 0, collections.defaultdict(list)
    for d, m, i in order:
        n = kept[m][i][1]
        if used + n <= tris:
            used += n
            keep[m].append(i)
        else:
            left.append(("budget", kept[m][i][2], m, n, kept[m][i][3]))
    nmat = 150 if ring else 260
    big = sorted(keep, key=lambda m: -sum(kept[m][i][0] * kept[m][i][1] for i in keep[m]))  # total area, as budget()
    for m in big[nmat:]:
        left += [("materials", kept[m][i][2], m, kept[m][i][1], kept[m][i][3]) for i in keep[m]]
    return left, {m: len(keep[m]) for m in big[:nmat]}


def run(name, own=OWN, log=print):
    with open(os.path.join(own, name, "recipe.json"), encoding="utf-8") as f:
        r = json.load(f)
    glb = O.glb_of(name)
    mp = R.Map(glb)
    skip, solid, cache = O.moving(r), {}, {}
    rows, shown = {}, set()
    for k, p in enumerate(r.get("pieces") or []):
        left, kept = piece(mp, p["box"], p["tris"], p.get("detail", 0), p.get("ring", 0), skip, solid, cache)
        shown |= set(kept)
        log("%s piece %d/%d: %d left out, %d materials kept" % (name, k + 1, len(r["pieces"]), len(left), len(kept)))
        for why, ni, m, n, mid in left:
            row = rows.setdefault((why, m), {"reason": why, "material": m, "placements": set(), "tris": 0, "at": []})
            if ni not in row["placements"]:
                row["placements"].add(ni)
                row["tris"] += n
                if len(row["at"]) < 5:
                    row["at"].append(mid)
    out = []
    for (why, m), row in rows.items():
        # a budget/material drop in one piece can still be drawn by a neighbouring piece; flag it
        out.append({"reason": why, "material": m, "placements": len(row["placements"]), "tris": row["tris"], "at": row["at"],
                    "kept_in_another_piece": m in shown if why in ("budget", "materials") else False,
                    "images": images(mp, mp.mats.get(m))})
    out.sort(key=lambda x: (x["reason"], -x["placements"]))
    by = collections.Counter(x["reason"] for x in out)
    return {"map": name, "glb": glb, "recipe": os.path.join(own, name, "recipe.json"), "pieces": len(r.get("pieces") or []),
            "materials_left_out_by_reason": dict(by), "rows": out}


def main(argv=None):
    a = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    a.add_argument("maps", nargs="+")
    a.add_argument("--own", default=OWN)
    a.add_argument("--out", required=True)
    o = a.parse_args(argv)
    rep = {"tool": "bo3_own_map_leftout.py (Claude 2)", "level": "offline analysis of the own-map build inputs; not BO7",
           "note": "static models have no xmodel name in the GrayWolf export; the material names the model in most cases",
           "maps": [run(m, o.own) for m in o.maps]}
    with open(o.out, "w", encoding="utf-8") as f:
        json.dump(rep, f, indent=1)
    for m in rep["maps"]:
        print(m["map"], m["materials_left_out_by_reason"])


if __name__ == "__main__":
    main()
