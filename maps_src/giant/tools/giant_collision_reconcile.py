"""Reconcile a hosted Giant collision package against the solid plans it may have been built from (UCIE3, 2026-12-14).

Read-only. A box in a package is matched to a plan row when its world centre (bo7_collision_boxes stores
place = world / UNIT) minus the build offset `at` lies within `tol` units of the row's centre
(own_map_collision_tiles.boxes_of: middle = (x, y, z) + at). Boxes that match no plan row are the
non-plan remainder (apron, ground patches); remainders of two packages are compared by exact
centre + size, rounded to 0.1 unit.

    py -3.15 -B giant_collision_reconcile.py            JSON report to stdout
"""
from __future__ import annotations

import json
import math
import struct
import sys
from collections import Counter
from pathlib import Path
from typing import Dict, List, Tuple

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
for p in (ROOT / "tools" / "re", ROOT / "tools"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))
import bo7_collision_boxes as B  # noqa: E402
import bo7_map_inspect as I  # noqa: E402
import bo7_native_map as N  # noqa: E402

AT_GIANT = (46747.0, -182.0, 110.0)          # bw_own_factory_coll build_report "at"; both packages share tile centres
PACKAGES = {
    "bw_own_factory_floor": Path(r"F:\Blackwing_Staging\giant_floor_1214\bw_own_factory_floor\mod.ff"),
    "bw_own_factory_coll": Path(r"F:\Blackwing_Builds\bw_own_factory_coll\mod.ff"),
}
PLANS = {
    "giant_plan_v1_E": Path(r"E:\zm_bo7_custom_ff\_own\zm_factory\solid.json"),
    "giant_plan_v2_uce": ROOT / "staged" / "uce_v1_1213" / "zm_factory" / "out" / "_own" / "zm_factory" / "solid.json",
    "kino_plan_E": Path(r"E:\zm_bo7_custom_ff\_own\zm_theater\solid.json"),
}


def _defines_base(tb: bytes) -> bool:
    return struct.unpack_from("<Q", tb, 0x20)[0] == N.BASE_KEY | 1 << 60 and tb[0x80:0x85] == b"base\0"


def package_boxes(ff: Path) -> List[Dict]:
    raw = N.zone_parts(str(ff), None)[0]
    z = I.Zone(raw, None)
    out = []
    for t in z.of("collisiontile"):
        tb = bytes(z.b[t["offset"]:t["offset"] + t["size"]])
        if _defines_base(tb):
            tb = tb[:0x20] + struct.pack("<Q", N.BASE_KEY) + tb[0x28:0x80] + tb[0x85:]
        v = B.decode(tb)
        for b in v["bodies"]:
            out.append({"tile": v["tile"], "world": [x * B.UNIT for x in b["place"]],
                        "size": [x * B.UNIT * 2 for x in b["half_size"]]})
    return out


def plan_rows(path: Path) -> List[Tuple[str, float, float, float]]:
    d = json.loads(Path(path).read_text(encoding="utf-8"))
    return [(part, r[1], r[2], r[3]) for part in ("floors", "walls") for r in d.get(part, [])]


def match(boxes: List[Dict], rows, at=AT_GIANT, tol: float = 2.0) -> Dict:
    grid: Dict[Tuple[int, int], List[int]] = {}
    for i, (_, x, y, _z) in enumerate(rows):
        grid.setdefault((round(x / 8), round(y / 8)), []).append(i)
    hit, used, parts, rest = 0, set(), Counter(), []
    got = Counter()
    for b in boxes:
        x, y, z = (b["world"][i] - at[i] for i in range(3))
        best = None
        for gx in (-1, 0, 1):
            for gy in (-1, 0, 1):
                for i in grid.get((round(x / 8) + gx, round(y / 8) + gy), []):
                    d = math.dist((x, y, z), rows[i][1:])
                    if d < tol and (best is None or d < best[0]):
                        best = (d, i)
        if best:
            hit += 1
            used.add(best[1])
            parts[rows[best[1]][0]] += 1
            got[tuple(round(v, 1) for v in rows[best[1]][1:])] += 1
        else:
            rest.append(b)
    distinct = {}
    for i, r in enumerate(rows):
        distinct.setdefault(tuple(round(v, 1) for v in r[1:]), i)
    used_pos = {tuple(round(v, 1) for v in rows[i][1:]) for i in used}
    need = Counter(tuple(round(v, 1) for v in r[1:]) for r in rows)
    return {"plan_rows": len(rows), "plan_distinct_positions": len(distinct), "package_boxes_matched": hit,
            "distinct_positions_matched": len(used_pos),
            # duplicated plan rows become duplicated boxes, so a full build matches one box per ROW:
            # every position must be matched at least as many times as the plan has rows there
            "all_plan_rows_covered": all(got[pos] >= n for pos, n in need.items()),
            "by_part": dict(parts), "rest": rest}


def _key(b):
    return tuple(round(v, 1) for v in b["world"] + b["size"])


def reconcile(packages=None, plans=None) -> Dict:
    packages = packages or PACKAGES
    plans = plans or PLANS
    rep = {"schema": "blackwing.giant_collision_reconcile/1", "at": list(AT_GIANT), "packages": {}, "plans": {}}
    rows = {k: plan_rows(p) for k, p in plans.items() if Path(p).is_file()}
    for k, p in plans.items():
        rep["plans"][k] = {"path": str(p), "present": k in rows, "rows": len(rows.get(k, []))}
    rests = {}
    for name, ff in packages.items():
        boxes = package_boxes(ff)
        pr = {"path": str(ff), "boxes": len(boxes), "vs": {}}
        best = None
        for pk, rr in rows.items():
            m = match(boxes, rr)
            rest = m.pop("rest")
            pr["vs"][pk] = m
            if m["all_plan_rows_covered"] and (best is None or m["plan_rows"] > best[1]):
                best = (pk, m["plan_rows"], rest)
        pr["source_plan"] = best[0] if best else None
        if best:
            sizes = Counter(tuple(round(v, 1) for v in b["size"]) for b in best[2])
            pr["non_plan_boxes"] = {"count": len(best[2]),
                                    "by_size": {"x".join("%g" % v for v in s): n for s, n in sizes.most_common()}}
            rests[name] = Counter(_key(b) for b in best[2])
        rep["packages"][name] = pr
    names = list(rests)
    if len(names) == 2:
        a, b = rests[names[0]], rests[names[1]]
        rep["non_plan_comparison"] = {"shared": sum((a & b).values()),
                                      "only_" + names[0]: sum((a - b).values()),
                                      "only_" + names[1]: sum((b - a).values()),
                                      "only_%s_sizes" % names[0]: dict(Counter("x".join("%g" % v for v in k[3:]) for k in (a - b).elements())),
                                      "only_%s_sizes" % names[1]: dict(Counter("x".join("%g" % v for v in k[3:]) for k in (b - a).elements()))}
    if "giant_plan_v1_E" in rows and "giant_plan_v2_uce" in rows:
        v1 = Counter((round(x), round(y), round(z)) for _, x, y, z in rows["giant_plan_v1_E"])
        v2 = Counter((round(x), round(y), round(z)) for _, x, y, z in rows["giant_plan_v2_uce"])
        rep["plan_v1_vs_v2_centres"] = {"shared": sum((v1 & v2).values()), "only_v1": sum((v1 - v2).values()),
                                        "only_v2": sum((v2 - v1).values())}
    return rep


if __name__ == "__main__":
    print(json.dumps(reconcile(), indent=1))
