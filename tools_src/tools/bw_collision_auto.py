"""bw_collision_auto -- the Giant's verified collision repairs, generated from any map's own plan.

The Giant's collision work produced three things worth keeping, and this module turns them into automatic steps:

  1. STAIR TREADS. The plan's walk graph contains links that rise further than a player can step (BO7 ~18 units). The
     Giant's fix measures those edges and lays one thin tread per intermediate height. The two mistakes it pays for
     are kept as rules here: never patch a long link (a filled 400-unit link is a ramp through whatever lies between
     the two points), and never build a column to the floor (it walls off whatever is under the staircase).
  2. THE FLOOR GUARD. A plan with floors but no guard ships a map with scripted floor collision off -- silently.
     `guard_problems()` is the audit that catches it.
  3. THE WALK TEST. The collision builder's own ray test is the only thing that says whether a waypoint stands on
     collision; `standing()` reproduces it per point so a repair can be measured, not assumed.

Nothing here is map-specific and no coordinate comes from another map: every box is derived from the plan of the
map being converted, in that map's own frame (`at`), which is why the builder rejects a patch that lands in a cell
the map does not occupy.

    py -3.12 tools\\bw_collision_auto.py <map> [--work <dir>] [--write] [--max-rise 16] [--width 96]
"""
from __future__ import annotations

import argparse
import json
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
PROJECT = os.path.dirname(HERE)
if HERE not in sys.path:
    sys.path.insert(0, HERE)

SCHEMA = 'blackwing.collision_auto/1'
STEP_HEIGHT = 16.0      # a tread is placed so no single rise exceeds this (the Giant's proven value)
PROBE = 18.0            # what the plan calls an unclimbable rise
MAX_RUN = 144.0         # longer links are reported, never filled (adjacent cells are 96 apart)
THICKNESS = 24.0        # tread thickness: a slab at the step height, not a column
WIDTH = 96.0


def _work(map_name, work=None):
    return work or os.path.join(PROJECT, 'staged', 'uce_v1_1213', map_name)


def edges(plan):
    """(i, j, rise, horizontal run) for every unique undirected edge of the plan's walk graph."""
    pts, links = plan.get('points') or [], plan.get('links') or []
    seen, out = set(), []
    for i, nb in enumerate(links):
        for j in nb:
            if not (0 <= i < len(pts) and 0 <= j < len(pts)) or i == j:
                continue
            key = (min(i, j), max(i, j))
            if key in seen:
                continue
            seen.add(key)
            rise = abs(pts[i][2] - pts[j][2])
            run = math.dist(pts[i][:2], pts[j][:2])
            out.append((i, j, rise, run))
    return out


def stair_treads(plan, at, max_rise=STEP_HEIGHT, width=WIDTH, max_run=MAX_RUN, thickness=THICKNESS):
    """World-space treads for every unclimbable, short walk edge, plus the long edges that were refused."""
    pts = plan.get('points') or []
    boxes, refused = [], []
    for i, j, rise, run in edges(plan):
        if rise <= PROBE:
            continue
        if run > max_run:
            refused.append({'from': i, 'to': j, 'rise': round(rise, 1), 'run': round(run, 1)})
            continue
        a, b = pts[i], pts[j]
        lo, hi = (a, b) if a[2] <= b[2] else (b, a)
        n = int(math.ceil(rise / max_rise))
        for k in range(1, n):
            t = k / float(n)
            x = lo[0] + (hi[0] - lo[0]) * t
            y = lo[1] + (hi[1] - lo[1]) * t
            top = lo[2] + rise * t
            boxes.append({'middle': (round(x + at[0], 1), round(y + at[1], 1), round(top + at[2] - thickness / 2, 1)),
                          'size': (float(width), float(width), float(thickness)),
                          'turn': (0.0, 0.0, 0.0), 'part': 'stairstep'})
    kept, seen, shadowed = [], set(), 0
    half = width / 2.0 + 16
    for b in boxes:
        key = (round(b['middle'][0] / 32), round(b['middle'][1] / 32), round((b['middle'][2] + b['size'][2] / 2) / 16))
        if key in seen:
            continue
        seen.add(key)
        # A tread must never sit under an existing walk point: the builder's ray test would hit the tread first and
        # the point would read as "not standing" (measured on Kino: 753 -> 715 of 755 before this filter).
        top = b['middle'][2] + b['size'][2] / 2 - at[2]
        cx, cy = b['middle'][0] - at[0], b['middle'][1] - at[1]
        # The builder's ray runs from z+64 down to z-96 and wants a box top within 18 of z. A tread that puts a top
        # anywhere in (z-96, z-18) or (z+18, z+64) under a walk point would catch that ray first and make the point
        # read as "not standing". Only those cases are skipped -- a tread at the point's own height is harmless.
        if any(abs(p[0] - cx) <= half and abs(p[1] - cy) <= half and
               ((p[2] - 96 < top < p[2] - 18) or (p[2] + 18 < top < p[2] + 64)) for p in pts):
            shadowed += 1
            continue
        kept.append(b)
    stair_treads.shadowed = shadowed
    return kept, refused


def guard_problems(plan):
    """The audit that would have caught the Giant shipping with no scripted floor collision."""
    problems = []
    if (plan.get('format') or '') != 'blackwing_solid_map':
        problems.append('plan format is %r, not blackwing_solid_map' % plan.get('format'))
    if plan.get('floors'):
        if not plan.get('guard'):
            problems.append('plan has %d floor rows but NO guard: the map would ship with floor collision OFF'
                            % len(plan['floors']))
        if not (isinstance(plan.get('guard_box'), list) and len(plan['guard_box']) == 3):
            problems.append('guard_box missing or not 3 numbers')
    if not plan.get('schema'):
        problems.append('no schema stamp (legacy plan; rebuild the solid step)')
    return problems


def _xy_index(boxes, cell=128.0):
    """Boxes bucketed by their XY footprint, so a vertical ray only looks at what it can actually hit.

    The builder's ray test is correct but O(points x boxes): Origins is 15k points against 20k boxes, which is why a
    suite over every map was minutes of CPU. A vertical ray can only hit a box whose footprint contains its (x, y),
    so bucketing by footprint makes the same test linear without changing the answer.
    """
    idx = {}
    for b in boxes:
        mx, my = b['middle'][0], b['middle'][1]
        sx, sy = b['size'][0], b['size'][1]
        x0, x1 = int((mx - sx / 2) // cell), int((mx + sx / 2) // cell)
        y0, y1 = int((my - sy / 2) // cell), int((my + sy / 2) // cell)
        for cx in range(x0, x1 + 1):
            for cy in range(y0, y1 + 1):
                idx.setdefault((cx, cy), []).append(b)
    return idx, cell


def standing(plan, at, limit=None):
    """Per-point result of the collision builder's own ray test, if its geometry is importable here."""
    try:
        import own_map_collision_tiles as T
        import bw_coll_build as B
    except Exception as exc:
        return {'ok': False, 'why': 'builder geometry unavailable: %s' % exc}
    boxes = T.boxes_of(plan, tuple(at))
    idx, cell = _xy_index(boxes)
    pts = plan.get('points') or []
    bad = []
    for i, p in enumerate(pts[:limit] if limit else pts):
        cx, cy = int((p[0] + at[0]) // cell), int((p[1] + at[1]) // cell)
        near = idx.get((cx, cy))
        if near and B.stands_on(near, p[0] + at[0], p[1] + at[1], p[2] + at[2]):
            continue                               # a box under it in its own bucket is enough to stand
        # a bucketed miss is only a candidate: rotated boxes make the footprint an approximation, so confirm against
        # the full set before calling a waypoint floorless (Kino: bucketing alone reported 65, the builder says 2).
        if not B.stands_on(boxes, p[0] + at[0], p[1] + at[1], p[2] + at[2]):
            bad.append(i)
    return {'ok': True, 'points': len(pts), 'not_standing': len(bad), 'indices': bad[:40],
            'box_buckets': len(idx), 'boxes': len(boxes)}


def plan_for(map_name, work=None):
    """The collision frame and the plan this map will be built from, or a stated reason there is none."""
    w = _work(map_name, work)
    plan = _read(os.path.join(w, 'out', '_own', map_name, 'solid.json'))
    rec = _read(os.path.join(w, 'recipes', map_name + '.json')) or _read(
        os.path.join(PROJECT, 'data', 'recipes', map_name + '.json'))
    if not plan:
        return None, None, 'no solid plan at %s' % w
    if not rec or not rec.get('at'):
        return plan, None, 'no collision recipe (frame) yet: run the place stage first'
    return plan, rec['at'], None


def _read(p):
    try:
        with open(p, encoding='utf-8-sig') as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def build(map_name, work=None, max_rise=STEP_HEIGHT, width=WIDTH, write=True):
    plan, at, why = plan_for(map_name, work)
    out = {'schema': SCHEMA, 'map': map_name, 'at': at, 'max_rise': max_rise, 'width': width}
    if why:
        out.update({'ok': False, 'why': why})
        return out
    problems = guard_problems(plan)
    treads, refused = stair_treads(plan, at, max_rise=max_rise, width=width)
    before = standing(plan, at)
    out.update({'ok': not problems, 'guard_problems': problems,
                'edges': len(edges(plan)),
                'unclimbable': sum(1 for e in edges(plan) if e[2] > PROBE),
                'treads': len(treads), 'refused_long_links': len(refused),
                'standing_before': before.get('not_standing') if before.get('ok') else None,
                'patches_file': None})
    if write:
        w = _work(map_name, work)
        os.makedirs(w, exist_ok=True)
        p = os.path.join(w, 'collision_patches.json')
        with open(p, 'w', encoding='utf-8') as f:
            json.dump({'schema': SCHEMA, 'map': map_name, 'at': at, 'max_rise': max_rise, 'width': width,
                       'treads': len(treads), 'refused_long_links': refused[:40], 'patches': treads}, f, indent=1)
        out['patches_file'] = p
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('map')
    ap.add_argument('--work', default=None)
    ap.add_argument('--max-rise', type=float, default=STEP_HEIGHT)
    ap.add_argument('--width', type=float, default=WIDTH)
    ap.add_argument('--write', action='store_true')
    a = ap.parse_args(argv)
    r = build(a.map, a.work, a.max_rise, a.width, a.write)
    print(json.dumps({k: v for k, v in r.items() if k != 'guard_problems'} | {'guard_problems': r.get('guard_problems')},
                     indent=1))
    return 0 if r.get('ok') else 1


if __name__ == '__main__':
    raise SystemExit(main())
