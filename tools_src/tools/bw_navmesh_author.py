#!/usr/bin/env python3
"""bw_navmesh_author.py (Muse, 2026-12-15): native navigation graph construction.

Builds NavPower graph dicts (areas/edges/KD-tree) in the canonical navmesh codec's model shape
from authored polygons, using ONLY rules proven on stock assets:
  * KD partition: count-balanced rank split by area-centre coordinate (2541/2541 stock nodes)
  * KD axis: largest vertex-bbox extent axis (2539/2541; ties -> lowest axis, unproven detail)
  * KD planes: split_a = max vertex coord (left subtree) + 0.0072, split_b = min vertex coord
    (right subtree) - 0.0072 (2541/2541 nodes within f32 rounding)
  * leaf/adjacency offsets are graph-relative (+336 NavSet55 header; +340 NavSet53)
  * area radius = max centre->vertex distance (codec PROVEN bound, rechecked on decode)
  * reciprocal edges share endpoints reversed and one pair_key (codec PROVEN reciprocity)

UNRESOLVED (explicit placeholders, marked in output metadata):
  * pair_key generation: UNKNOWN after exhaustive refutation (index/offset/KD/endpoint-hash/
    quantized/vertex-id families all 0 hits). Authored graphs assign sequential per-adjacency
    keys (shared by the reciprocal pair) — codec-strict-valid, engine meaning UNPROVEN.
  * area.flags / area.usage bit meanings UNKNOWN: authored areas use flags=0 and a stock-shaped
    usage word (top byte 2, 0x11, low16 0) — placeholder, not semantics.
  * edge.flags classes (0x20000 interior / 0x80000000+0x40000000 border observed): authored
    edges default 0; caller may mark portal/border classes via input flags.
Validation: authored graphs are grafted into a stock asset model, encoded with the canonical
codec, and strictly re-decoded (reciprocity, KD coverage, radius bounds). Engine load of any
authored navmesh is UNPROVEN (owner-gated live test). Offline, $0, no stock files modified.
"""
from __future__ import annotations

import struct
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

EPS = 0.0072
AREA_SIZE = 72
EDGE_SIZE = 32


def _f32(x):
    return struct.unpack("<f", struct.pack("<f", float(x)))[0]


def build_kd(areas, navset=55):
    """areas: list of dicts with center (x,y,z), radius, vertices, edge_count.
    Returns kd column dict in codec model shape (walk order)."""
    header = 336 if navset == 55 else 340
    offs, pos = [], 0
    for a in areas:
        offs.append(pos + header)
        pos += AREA_SIZE + EDGE_SIZE * len(a["edges"])
    is_leaf, axis_l, sa_l, sb_l, leaf_l = [], [], [], [], []

    def rec(idxs):
        if len(idxs) <= 1:
            is_leaf.append(1)
            leaf_l.append(offs[idxs[0]])
            return
        # axis: largest vertex-bbox extent over subtree
        ext = []
        for j in range(3):
            lo = min(min(v[j] for v in areas[i]["vertices"]) for i in idxs)
            hi = max(max(v[j] for v in areas[i]["vertices"]) for i in idxs)
            ext.append(hi - lo)
        ax = ext.index(max(ext))
        ordered = sorted(idxs, key=lambda i: areas[i]["center"][ax])
        mid = len(ordered) // 2
        if mid == 0:
            mid = 1
        left, right = ordered[:mid], ordered[mid:]
        is_leaf.append(0)
        axis_l.append(ax)
        sa_l.append(_f32(max(v[ax] for i in left for v in areas[i]["vertices"]) + EPS))
        sb_l.append(_f32(min(v[ax] for i in right for v in areas[i]["vertices"]) - EPS))
        rec(left)
        rec(right)

    if areas:
        rec(list(range(len(areas))))
    return {"bbox": _graph_bbox(areas), "is_leaf": is_leaf, "axis": axis_l,
            "split_a": sa_l, "split_b": sb_l, "leaf_area": leaf_l}


def _graph_bbox(areas):
    if not areas:
        return [0.0] * 6
    lo = [min(min(v[j] for v in a["vertices"]) for a in areas) for j in range(3)]
    hi = [max(max(v[j] for v in a["vertices"]) for a in areas) for j in range(3)]
    return [_f32(lo[0]), _f32(lo[1]), _f32(lo[2]), _f32(hi[0]), _f32(hi[1]), _f32(hi[2])]


def build_graph(polygons, navset=55, portal_edges=()):
    """polygons: list of rings [(x,y,z), ...] (CCW or CW, first != last).
    Adjacency is derived from exactly shared reversed segments.
    portal_edges: iterable of frozenset({area_i, area_j}) marked flags=0x20000.
    Returns codec-model graph dict (areas/edges/kd columns)."""
    portals = {frozenset(p) for p in portal_edges}
    # Directed segment -> owner area
    seg_owner = {}
    for ai, ring in enumerate(polygons):
        n = len(ring)
        for k in range(n):
            seg_owner[(tuple(ring[k]), tuple(ring[(k + 1) % n]))] = ai
    areas = []
    pair_keys = {}
    edge_cols = {"adjacent_area": [], "x": [], "y": [], "z": [], "flags": [], "pair_key": []}
    # first pass: centers/radii/edge skeletons
    skeletons = []
    for ai, ring in enumerate(polygons):
        cx = sum(p[0] for p in ring) / len(ring)
        cy = sum(p[1] for p in ring) / len(ring)
        cz = sum(p[2] for p in ring) / len(ring)
        radius = max(((p[0] - cx) ** 2 + (p[1] - cy) ** 2 + (p[2] - cz) ** 2) ** 0.5 for p in ring)
        edges = []
        n = len(ring)
        for k in range(n):
            a_pt, b_pt = tuple(ring[k]), tuple(ring[(k + 1) % n])
            rev_owner = seg_owner.get((b_pt, a_pt))
            # A descending edge can be visited first. Use its actual reverse owner
            # to establish adjacency, and normalize only the shared segment ID.
            key = 0
            if rev_owner is not None:
                segment = tuple(sorted((a_pt, b_pt)))
                key = pair_keys.setdefault(segment, len(pair_keys) + 1)
            edges.append({"start": a_pt, "adj": rev_owner, "pair_key": key,
                          "portal": rev_owner is not None and frozenset((ai, rev_owner)) in portals})
        skeletons.append({"center": (cx, cy, cz), "radius": radius, "vertices": [tuple(p) for p in ring], "edges": edges})
    header = 336 if navset == 55 else 340
    # offsets need edge counts (ring lengths)
    offs, pos = [], header
    for sk in skeletons:
        offs.append(pos)
        pos += AREA_SIZE + EDGE_SIZE * len(sk["edges"])
    for ai, sk in enumerate(skeletons):
        for e in sk["edges"]:
            edge_cols["x"].append(_f32(e["start"][0]))
            edge_cols["y"].append(_f32(e["start"][1]))
            edge_cols["z"].append(_f32(e["start"][2]))
            if e["adj"] is None:
                edge_cols["adjacent_area"].append(0)
                edge_cols["flags"].append(0)
            else:
                edge_cols["adjacent_area"].append(offs[e["adj"]])
                edge_cols["flags"].append(0x20000 if e["portal"] else 0)
            edge_cols["pair_key"].append(e["pair_key"])
        areas.append({
            "center": sk["center"], "radius": sk["radius"], "vertices": sk["vertices"],
            "edges": sk["edges"], "edge_count": len(sk["edges"])})
    kd = build_kd(areas, navset)
    return {
        "areas": {
            "center_x": [a["center"][0] for a in areas],
            "center_y": [a["center"][1] for a in areas],
            "center_z": [a["center"][2] for a in areas],
            "radius": [a["radius"] for a in areas],
            "flags": [0] * len(areas),
            "usage": [(2 << 24) | (0x11 << 16)] * len(areas),
            "edge_count": [a["edge_count"] for a in areas],
        },
        "edges": edge_cols,
        "kd": kd,
        "_authoring": {"pair_key_policy": "sequential per-adjacency placeholder, generation UNKNOWN",
                       "flags_usage": "placeholder defaults, semantics UNKNOWN"},
    }


def two_room_fixture():
    """Two rooms joined by a corridor; facing walls are segmented so the corridor's
    left/right edges coincide EXACTLY with one room segment each (shared-edge adjacency)."""
    room_a = [(-9.0, -3.0, 0.0), (-3.0, -3.0, 0.0), (-3.0, -1.0, 0.0),
              (-3.0, 1.0, 0.0), (-3.0, 3.0, 0.0), (-9.0, 3.0, 0.0)]
    room_b = [(3.0, -3.0, 0.0), (9.0, -3.0, 0.0), (9.0, 3.0, 0.0),
              (3.0, 3.0, 0.0), (3.0, 1.0, 0.0), (3.0, -1.0, 0.0)]
    corridor = [(-3.0, -1.0, 0.0), (3.0, -1.0, 0.0), (3.0, 1.0, 0.0), (-3.0, 1.0, 0.0)]
    return [room_a, corridor, room_b]
