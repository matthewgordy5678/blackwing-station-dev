r"""zombie_waypoints.py - Build a zombie waypoint graph from a Blackwing map JSON (rooms + doors).

Reads a map file (data/maps/<map>.json or a saved project plan) with "rooms" (id, bounds, zone,
floor_z), "doors" (id, opens, price, zone_a, zone_b, trigger) and "walls" (id, room, center, half,
yaw, band) and writes a waypoint graph:
  nodes   - one per room, at the room's floor centre (x, y, floor_z)
  edges   - one per door, between the two rooms whose bounds contain the door trigger (matched
            by position, tolerance ±DOOR_TOL), weighted by distance + price
  adj     - open edges between rooms whose bounds touch with no wall on the shared boundary
  start   - the first room (or the room named start_zone / containing the player start)

Output is offline data: a JSON graph for A* pathfinding between rooms, plus a reachability
report (which rooms are reachable from start with all doors open, and which doors are needed).
Nothing touches the game, Kronos or any fastfile.

  zombie_waypoints.py build <map.json> [--out <out.json>] [--start <room_id>] [--tol <tolerance>]
  zombie_waypoints.py path  <graph.json> <from_room> <to_room>
  zombie_waypoints.py check <graph.json>                       (reachability report)
"""
import argparse
import heapq
import json
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

try:
    import bo3_room_to_bo7_geo as geo  # yaw-aware wall distance, matches map_import / spawn_placer
except Exception:  # pragma: no cover - geo may be unavailable for some inputs
    geo = None

DOOR_TOL = 128.0   # door trigger centre may sit just outside a room's bounds on the far side
WALL_TOL = 48.0    # wall must reach within this many units of the shared boundary to block it
GAP_TOL = 96.0     # rooms within this many units are considered touching (open archway) -- matches map_import._touch
GAP_MIN_SEG = 32.0 # shared segment must be at least this wide -- matches map_import._touch
DOOR_WALL_PURPOSE = "door"   # walls whose purpose is "door" do not block until bought -- matches map_import._room_doors
WALL_CLEAR = 24.0  # wall blocks a sample point only within this many units -- matches map_import._room_doors
SAMPLE_STEP = 32.0 # sample spacing along shared segment -- matches map_import._room_doors


def load_map(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def room_center(r):
    b = r["bounds"]
    return ((b["x0"] + b["x1"]) / 2.0, (b["y0"] + b["y1"]) / 2.0, float(b.get("floor_z", 0)))


def room_at_point(by_id, px, py):
    """Return the room id whose bounds contain (px, py), or None."""
    for rid, r in by_id.items():
        b = r.get("bounds")
        if not b:
            continue
        if b["x0"] <= px <= b["x1"] and b["y0"] <= py <= b["y1"]:
            return rid
    return None


def point_dist_to_bounds(px, py, b):
    """Distance from point (px,py) to rect b; 0 if inside, else distance to nearest edge/corner."""
    dx = max(b["x0"] - px, 0.0, px - b["x1"])
    dy = max(b["y0"] - py, 0.0, py - b["y1"])
    return math.sqrt(dx * dx + dy * dy)


def rooms_touching(ra, rb, gap_tol=GAP_TOL):
    """Return (edge_type, line_value, seg_a, seg_b) if ra and rb share a boundary, else None.

    edge_type: 'east' (ra east edge ~= rb west edge), 'west', 'north', 'south'
    line_value: coordinate of the shared boundary line
    seg_a, seg_b: extent of the shared segment along the perpendicular axis
    """
    ba, bb = ra["bounds"], rb["bounds"]
    if abs(ba["x1"] - bb["x0"]) <= gap_tol:
        seg_a = max(ba["y0"], bb["y0"]); seg_b = min(ba["y1"], bb["y1"])
        if seg_b - seg_a >= GAP_MIN_SEG:
            return ("east", ba["x1"], seg_a, seg_b)
    if abs(ba["x0"] - bb["x1"]) <= gap_tol:
        seg_a = max(ba["y0"], bb["y0"]); seg_b = min(ba["y1"], bb["y1"])
        if seg_b - seg_a >= GAP_MIN_SEG:
            return ("west", ba["x0"], seg_a, seg_b)
    if abs(ba["y1"] - bb["y0"]) <= gap_tol:
        seg_a = max(ba["x0"], bb["x0"]); seg_b = min(ba["x1"], bb["x1"])
        if seg_b - seg_a >= GAP_MIN_SEG:
            return ("north", ba["y1"], seg_a, seg_b)
    if abs(ba["y0"] - bb["y1"]) <= gap_tol:
        seg_a = max(ba["x0"], bb["x0"]); seg_b = min(ba["x1"], bb["x1"])
        if seg_b - seg_a >= GAP_MIN_SEG:
            return ("south", ba["y0"], seg_a, seg_b)
    return None


def authoritative_reachability(mdata, requested_start=None):
    """Read Map Import's own room/door/pad reachability result when given a project.

    The graph builder below remains useful for path sketches, but its geometric edge
    inference is only an approximation. Map Import is the source of truth for which
    rooms its generated zombie spawns can reach. Return None when the input is not a
    Map Maker project or when a caller explicitly asks for a different start room.
    """
    if requested_start:
        return None
    if not mdata.get("anchor_bo3") or not mdata.get("rooms"):
        return None
    try:
        import map_import
        needs = map_import._room_doors(mdata)
        anchor = mdata["anchor_bo3"]
        offset = mdata.get("import", {}).get("start_offset") or [0.0, 0.0]
        start = map_import.M.room_at(mdata["rooms"], anchor[0] + offset[0], anchor[1] + offset[1])
        if not start:
            start = map_import.M.nearest_room(mdata["rooms"], anchor[0], anchor[1])
        return {
            "provider": "map_import._room_doors",
            "start_room": start,
            "reachable_rooms": sorted(needs),
            "door_requirements": {rid: list(doors) for rid, doors in sorted(needs.items())},
        }
    except Exception as exc:  # noqa: BLE001 - unavailable reference must not break legacy inputs
        return {"provider": "map_import._room_doors", "error": "%s: %s" % (type(exc).__name__, exc)}


def build_graph(mdata, source_path, start_room=None, door_tol=DOOR_TOL):
    rooms = mdata.get("rooms") or []
    doors = mdata.get("doors") or []
    walls = mdata.get("walls") or []
    by_id = {r["id"]: r for r in rooms}

    nodes = {}
    for r in rooms:
        rid = r["id"]
        cx, cy, cz = room_center(r)
        nodes[rid] = {
            "id": rid,
            "name": r.get("name", rid),
            "zone": r.get("zone", ""),
            "pos": [round(cx, 1), round(cy, 1), round(cz, 1)],
            "bounds": r.get("bounds"),
        }

    edges = []
    adj = {rid: [] for rid in nodes}

    # --- door edges: match doors to rooms by position (trigger centre within room bounds ± tol) ---
    # opens is used only as a fallback when position matching cannot resolve a room pair.
    for d in doors:
        trig = d.get("trigger") or {}
        tcen = trig.get("center")
        opens = d.get("opens") or []
        a = b = None

        if tcen and len(tcen) >= 2:
            tx, ty = tcen[0], tcen[1]
            touched = [rid for rid, r in nodes.items() if point_dist_to_bounds(tx, ty, r["bounds"]) <= door_tol]
            if len(touched) == 2:
                a, b = touched[0], touched[1]
            elif len(touched) > 2:
                # trigger at a corner shared by >2 rooms; use opens to disambiguate among touched
                candidates = [rid for rid in touched if rid in opens]
                if len(candidates) >= 2:
                    a, b = candidates[0], candidates[1]

        if a is None or b is None:
            # position matching failed (no trigger, or trigger not in any room); fall back to opens
            if len(opens) >= 2 and opens[0] in nodes and opens[1] in nodes:
                a, b = opens[0], opens[1]
            else:
                continue

        pa = nodes[a]["pos"]; pb = nodes[b]["pos"]
        dist = math.sqrt((pa[0] - pb[0]) ** 2 + (pa[1] - pb[1]) ** 2 + (pa[2] - pb[2]) ** 2)
        price = int(d.get("price") or 0)
        edge = {
            "id": d.get("id", ""),
            "src": a, "dst": b,
            "zone_a": d.get("zone_a", ""), "zone_b": d.get("zone_b", ""),
            "price": price,
            "dist": round(dist, 1),
            "weight": round(dist + price, 1),
            "flag": d.get("flag", ""),
            "trigger": d.get("trigger"),
        }
        edges.append(edge)
        rev = dict(edge)
        rev["src"] = b; rev["dst"] = a
        adj[a].append(edge)
        adj[b].append(rev)

    # --- pad connections: free room-to-room links across levels (map_import._room_doors) ---
    pads = mdata.get("pads") or []
    for pd in pads:
        pa_ = pd.get("a") or []
        pb_ = pd.get("b") or []
        if len(pa_) < 2 or len(pb_) < 2:
            continue
        ra = room_at_point(by_id, pa_[0], pa_[1])
        rb = room_at_point(by_id, pb_[0], pb_[1])
        if not ra or not rb or ra == rb:
            continue
        dr = pd.get("door") or None
        pa = nodes[ra]["pos"]; pb = nodes[rb]["pos"]
        dist = math.sqrt((pa[0] - pb[0]) ** 2 + (pa[1] - pb[1]) ** 2 + (pa[2] - pb[2]) ** 2)
        edge = {
            "id": "pad_%s_%s" % (ra, rb),
            "src": ra, "dst": rb,
            "zone_a": nodes[ra]["zone"], "zone_b": nodes[rb]["zone"],
            "price": 0,
            "dist": round(dist, 1),
            "weight": round(dist, 1),
            "flag": "pad",
            "door": dr,
            "trigger": None,
            "pad": True,
        }
        edges.append(edge)
        rev = dict(edge)
        rev["src"] = rb; rev["dst"] = ra
        rev["pad"] = True
        adj[ra].append(edge)
        adj[rb].append(rev)

    # --- adjacency edges: rooms whose bounds touch, with no wall on the shared boundary ---
    # Matches map_import._room_doors: sample points along the shared segment; if any point
    # is clear of solid walls (and not held by a door slab), the boundary is open.
    def segment_open(ra, rb, shared):
        edge_type, line_val, seg_a, seg_b = shared
        fz = float(ra["bounds"].get("floor_z", 0.0))
        nearby = []
        for w in walls:
            if w.get("room") not in (a, b):
                continue
            c, h = w["center"], w["half"]
            rr = math.hypot(h[0], h[1])
            # wall bbox reaches the segment zone
            if c[0] + rr < min(ra["bounds"]["x0"], rb["bounds"]["x0"]) - WALL_TOL or c[0] - rr > max(ra["bounds"]["x1"], rb["bounds"]["x1"]) + WALL_TOL:
                continue
            if c[1] + rr < min(ra["bounds"]["y0"], rb["bounds"]["y0"]) - WALL_TOL or c[1] - rr > max(ra["bounds"]["y1"], rb["bounds"]["y1"]) + WALL_TOL:
                continue
            if len(c) > 2 and len(h) > 2 and (c[2] + h[2] < fz + 8 or c[2] - h[2] > fz + 72):
                continue
            nearby.append(w)
        door_ids = {d.get("id") for d in doors}
        n = max(1, int((seg_b - seg_a) / SAMPLE_STEP))
        pts = [seg_a + (seg_b - seg_a) * k / n for k in range(n + 1)]
        for s in pts:
            if edge_type in ("east", "west"):
                x, y = line_val, s
            else:
                x, y = s, line_val
            solid_hit = False
            door_hit = None
            for w in nearby:
                c, h = w["center"], w["half"]
                yaw = float(w.get("yaw", 0) or 0)
                if geo:
                    lx, ly, _ = geo.rot_z((x - c[0], y - c[1], 0.0), -yaw)
                else:
                    lx, ly = x - c[0], y - c[1]
                dist = math.hypot(max(abs(lx) - h[0], 0.0), max(abs(ly) - h[1], 0.0))
                if dist > WALL_CLEAR:
                    continue
                if w.get("purpose") == DOOR_WALL_PURPOSE and w.get("targetname") in door_ids:
                    door_hit = w.get("targetname")
                else:
                    solid_hit = True
                    break
            if not solid_hit:
                # clear point found; boundary open (door slab held but doesn't close fully unless
                # every point is behind the same door slab -- map_import tracks 'via')
                return True, None
        return False, None

    room_ids = list(nodes.keys())
    for i in range(len(room_ids)):
        for j in range(i + 1, len(room_ids)):
            a, b = room_ids[i], room_ids[j]
            ra, rb = by_id[a], by_id[b]
            shared = rooms_touching(ra, rb)
            if not shared:
                continue
            open_, via = segment_open(ra, rb, shared)
            if not open_:
                continue
            pa = nodes[a]["pos"]; pb = nodes[b]["pos"]
            dist = math.sqrt((pa[0] - pb[0]) ** 2 + (pa[1] - pb[1]) ** 2 + (pa[2] - pb[2]) ** 2)
            edge = {
                "id": "adj_%s_%s" % (a, b),
                "src": a, "dst": b,
                "zone_a": nodes[a]["zone"], "zone_b": nodes[b]["zone"],
                "price": 0,
                "dist": round(dist, 1),
                "weight": round(dist, 1),
                "flag": "",
                "trigger": None,
                "adjacent": True,
                "door": via,
            }
            edges.append(edge)
            rev = dict(edge)
            rev["src"] = b; rev["dst"] = a
            rev["adjacent"] = True
            rev["door"] = via
            adj[a].append(edge)
            adj[b].append(rev)

    reference = authoritative_reachability(mdata, start_room)
    start = start_room or (reference.get("start_room") if reference and not reference.get("error") else None) or (rooms[0]["id"] if rooms else None)
    graph = {
        "format": "zombie_waypoints",
        "version": 2,
        "map": mdata.get("map", "") or "",
        "source": os.path.abspath(source_path),
        "start_room": start,
        "map_import_reachability": reference,
        "nodes": nodes,
        "edges": edges,
        "adjacency": {k: [{"id": e["id"], "to": e["dst"], "weight": e["weight"], "price": e["price"], "adjacent": bool(e.get("adjacent"))} for e in v] for k, v in adj.items()},
    }
    if reference and not reference.get("error"):
        inferred, _ = reachable({**graph, "start_room": start}, start)
        reference_ids = set(reference["reachable_rooms"])
        inferred_ids = set(inferred)
        graph["reachability_audit"] = {
            "reference": reference["provider"],
            "reference_count": len(reference_ids),
            "inferred_count": len(inferred_ids),
            "false_positive_rooms": sorted(inferred_ids - reference_ids),
            "false_negative_rooms": sorted(reference_ids - inferred_ids),
        }
    return graph, by_id


def astar(graph, start, goal):
    nodes = graph["nodes"]; adj = graph["adjacency"]
    if start not in nodes or goal not in nodes:
        return None
    if start == goal:
        return [start]
    open_set = [(0, start)]
    came = {}
    g = {start: 0}
    while open_set:
        f, cur = heapq.heappop(open_set)
        if cur == goal:
            path = []
            while cur in came:
                path.append(cur)
                cur = came[cur][0]
            path.append(start)
            path.reverse()
            return path
        for e in adj.get(cur, []):
            nb = e["to"]
            ng = g[cur] + e["weight"]
            if nb not in g or ng < g[nb]:
                g[nb] = ng
                came[nb] = (cur, e["id"])
                np_ = nodes[nb]["pos"]; gp_ = nodes[goal]["pos"]
                h = math.sqrt((np_[0] - gp_[0]) ** 2 + (np_[1] - gp_[1]) ** 2)
                heapq.heappush(open_set, (ng + h, nb))
    return None


def door_astar(graph, start, goal, open_door_ids=None):
    """Door-aware A*: traverses all edges; door edges not in open_door_ids count as "need opening".

    If two rooms are connected by BOTH an adjacency edge and a door edge, the door edge
    governs: closing the door blocks the pair unless an alternative adjacency route exists.

    Returns (path, doors_needed): path is a list of room ids or None if unreachable;
    doors_needed is the set of door ids on the path that are not already open.
    """
    nodes = graph["nodes"]; adj = graph["adjacency"]
    if start not in nodes or goal not in nodes:
        return None, set()
    if start == goal:
        return [start], set()
    open_door_ids = set(open_door_ids or [])
    # Any closed door between a (src,dst) pair blocks that geometric pair unless an
    # alternative adjacency edge exists.
    door_ids_by_pair = {}
    for src, edges in adj.items():
        for e in edges:
            eid = e.get("id", "")
            is_door = bool(e.get("trigger")) or e.get("flag") == "door" or (eid.startswith("door_"))
            if is_door:
                door_ids_by_pair.setdefault((src, e["to"]), set()).add(eid)
                door_ids_by_pair.setdefault((e["to"], src), set()).add(eid)

    def edge_cost(cur, nb):
        ds = door_ids_by_pair.get((cur, nb), set())
        open_ds = ds & open_door_ids
        closed_ds = ds - open_door_ids
        if ds and not open_ds:
            return (1, sorted(closed_ds)[0])  # need to open one door
        return (0, None)

    open_set = [(0, 0, start)]  # (f, doors_opened_count, room)
    came = {}
    g = {start: (0, set())}  # room -> (weight_cost, doors_needed_set)
    while open_set:
        f, _, cur = heapq.heappop(open_set)
        if cur == goal:
            path = []
            doors_needed = set()
            c = cur
            while c in came:
                path.append(c)
                doors_needed |= g[c][1]
                c = came[c][0]
            path.append(start)
            path.reverse()
            return path, doors_needed
        cur_w, cur_d = g[cur]
        for e in adj.get(cur, []):
            nb = e["to"]
            add_w, door_to_open = edge_cost(cur, nb)
            nw = cur_w + e["weight"] + add_w * 1e6  # heavily prefer fewer doors
            nd = set(cur_d)
            if door_to_open:
                nd.add(door_to_open)
            old = g.get(nb)
            if old is None or (len(nd), nw) < (len(old[1]), old[0]):
                g[nb] = (nw, nd)
                came[nb] = (cur, e["id"])
                np_ = nodes[nb]["pos"]; gp_ = nodes[goal]["pos"]
                h = math.sqrt((np_[0] - gp_[0]) ** 2 + (np_[1] - gp_[1]) ** 2)
                heapq.heappush(open_set, (nw + h, len(nd), nb))
    return None, set()


def reachable_with_doors(graph, start, open_door_ids=None):
    """BFS reachability respecting door state; returns (seen, doors_used, doors_blocked).

    A closed door between a room pair blocks traversal of that pair entirely unless an
    alternative adjacency edge connects the same pair.
    """
    nodes = graph["nodes"]; adj = graph["adjacency"]
    open_door_ids = set(open_door_ids or [])
    blocked_pairs = set()
    door_ids_by_pair = {}
    for src, edges in adj.items():
        for e in edges:
            eid = e.get("id", "")
            is_door = bool(e.get("trigger")) or e.get("flag") == "door" or (eid.startswith("door_"))
            if is_door:
                door_ids_by_pair.setdefault((src, e["to"]), set()).add(eid)
                door_ids_by_pair.setdefault((e["to"], src), set()).add(eid)
                if eid not in open_door_ids:
                    blocked_pairs.add((src, e["to"]))
                    blocked_pairs.add((e["to"], src))
    seen = {start}
    stack = [start]
    doors_used = []
    doors_blocked = []
    while stack:
        cur = stack.pop()
        for e in adj.get(cur, []):
            nb = e["to"]
            if (cur, nb) in blocked_pairs:
                doors_blocked.append(e.get("id","?"))
                continue
            if nb not in seen:
                seen.add(nb)
                ds = door_ids_by_pair.get((cur, nb), set())
                if ds:
                    doors_used.append(sorted(ds)[0])
                else:
                    doors_used.append(e["id"])
                stack.append(nb)
    return seen, doors_used, doors_blocked


def doors_needed_for_route(graph, start, goal):
    """Minimum set of closed doors that must open to connect start -> goal."""
    path, doors_needed = door_astar(graph, start, goal)
    if path is None:
        return None, set()
    return path, doors_needed


def reachable(graph, start):
    nodes = graph["nodes"]; adj = graph["adjacency"]
    seen = {start}
    stack = [start]
    doors_used = []
    while stack:
        cur = stack.pop()
        for e in adj.get(cur, []):
            nb = e["to"]
            if nb not in seen:
                seen.add(nb)
                doors_used.append(e["id"])
                stack.append(nb)
    return seen, doors_used


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cmd", choices=["build", "path", "doorpath", "doors", "check", "repair", "export", "export-gsc"])
    ap.add_argument("path", help="map JSON (build/check) or waypoint graph JSON (path)")
    ap.add_argument("from_room", nargs="?", default=None)
    ap.add_argument("to_room", nargs="?", default=None)
    ap.add_argument("--out", default=None, help="output graph JSON (build/export)")
    ap.add_argument("--start", default=None, help="start room id (build/check)")
    ap.add_argument("--tol", type=float, default=DOOR_TOL, help="door position match tolerance")
    ap.add_argument("--open", default=None, help="comma-separated list of open door ids (doorpath/doors)")
    ap.add_argument("--map", default=None, help="map name for export (default: from graph metadata)")
    ap.add_argument("--gsc-out", default=None, help="output GSC init file (export-gsc)")
    a = ap.parse_args()

    if a.cmd == "build":
        mdata = load_map(a.path)
        graph, _ = build_graph(mdata, a.path, a.start, a.tol)
        out = a.out or os.path.splitext(a.path)[0] + "_zombiewp.json"
        with open(out, "w", encoding="utf-8", newline="\n") as f:
            json.dump(graph, f, indent=1)
            f.write("\n")
        n_nodes = len(graph["nodes"]); n_edges = len(graph["edges"])
        seen, doors = reachable(graph, graph["start_room"])
        print("zombie_waypoints: %d nodes, %d edges, start=%s, inferred reachable=%d/%d rooms (%d edges in spanning tree)" % (
            n_nodes, n_edges, graph["start_room"], len(seen), n_nodes, len(doors)))
        audit = graph.get("reachability_audit")
        if audit:
            print("  Map Import reference: %d/%d rooms; graph mismatches: %d false-positive, %d false-negative" % (
                audit["reference_count"], n_nodes, len(audit["false_positive_rooms"]), len(audit["false_negative_rooms"])))
            if audit["false_positive_rooms"]:
                print("  inferred-only rooms: %s" % ", ".join(audit["false_positive_rooms"]))
            if audit["false_negative_rooms"]:
                print("  reference-only rooms: %s" % ", ".join(audit["false_negative_rooms"]))
        elif graph.get("map_import_reachability", {}).get("error"):
            print("  Map Import reference unavailable: %s" % graph["map_import_reachability"]["error"])
        unreached = sorted(set(graph["nodes"]) - seen)
        if unreached:
            print("  unreached from start: %s" % ", ".join(unreached))
        print("wrote %s" % out)
        return 0

    if a.cmd == "path":
        graph = load_map(a.path)
        if graph.get("format") != "zombie_waypoints":
            print("not a zombie_waypoints graph: %s" % a.path)
            return 1
        path = astar(graph, a.from_room, a.to_room)
        if path is None:
            print("no path from %s to %s" % (a.from_room, a.to_room))
            return 1
        audit = graph.get("reachability_audit") or {}
        if a.to_room in (audit.get("false_positive_rooms") or []):
            print("warning: this route reaches a room the Map Import reference marks unreachable")
        if a.from_room in (audit.get("false_positive_rooms") or []) or a.to_room in (audit.get("false_negative_rooms") or []):
            print("warning: route is only an inferred graph path; review Map Import door requirements")
        total = 0
        for i in range(len(path) - 1):
            a_, b_ = path[i], path[i + 1]
            edge = None
            for e in graph["adjacency"][a_]:
                if e["to"] == b_:
                    edge = e; break
            total += edge["weight"] if edge else 0
            print("  %s -> %s (%s, weight=%s)" % (a_, b_, edge["id"] if edge else "?", edge["weight"] if edge else "?"))
        print("path: %s  total weight=%s" % (" -> ".join(path), round(total, 1)))
        return 0

    if a.cmd == "doorpath":
        graph = load_map(a.path)
        if graph.get("format") != "zombie_waypoints":
            print("not a zombie_waypoints graph: %s" % a.path)
            return 1
        if not a.to_room:
            print("doorpath requires a target room")
            return 1
        open_ids = [x.strip() for x in (a.open or "").split(",") if x.strip()]
        path, doors_needed = door_astar(graph, graph["start_room"], a.to_room, open_ids)
        if path is None:
            print("no door-aware path from %s to %s (open doors: %s)" % (
                graph["start_room"], a.to_room, sorted(open_ids)))
            return 1
        print("door-aware path: %s  doors_needed_to_open: %s" % (" -> ".join(path), sorted(doors_needed)))
        total = 0
        for i in range(len(path) - 1):
            a_, b_ = path[i], path[i + 1]
            edge = None
            for e in graph["adjacency"][a_]:
                if e["to"] == b_:
                    edge = e; break
            total += edge["weight"] if edge else 0
            print("  %s -> %s (%s, weight=%s)" % (a_, b_, edge["id"] if edge else "?", edge["weight"] if edge else "?"))
        print("total weight=%s" % round(total, 1))
        return 0

    if a.cmd == "doors":
        graph = load_map(a.path)
        if graph.get("format") != "zombie_waypoints":
            print("not a zombie_waypoints graph: %s" % a.path)
            return 1
        start = a.start or graph["start_room"]
        open_ids = [x.strip() for x in (a.open or "").split(",") if x.strip()]
        seen, doors_used, doors_blocked = reachable_with_doors(graph, start, open_ids)
        n_nodes = len(graph["nodes"])
        print("doors: start=%s, open_doors=%s" % (start, sorted(open_ids) if open_ids else []))
        print("  reachable=%d/%d rooms" % (len(seen), n_nodes))
        if doors_used:
            print("  doors used in spanning tree: %s" % ", ".join(doors_used))
        if doors_blocked:
            print("  closed doors blocking traversal: %s" % ", ".join(doors_blocked))
        unreached = sorted(set(graph["nodes"]) - seen)
        if unreached:
            print("  unreached: %s" % ", ".join(unreached))
            return 1
        print("  all rooms reachable; %d doors in the spanning tree" % len(doors_used))
        return 0

    if a.cmd == "check":
        graph = load_map(a.path)
        if graph.get("format") != "zombie_waypoints":
            print("not a zombie_waypoints graph: %s" % a.path)
            return 1
        start = a.start or graph["start_room"]
        seen, doors = reachable(graph, start)
        n_nodes = len(graph["nodes"])
        audit = graph.get("reachability_audit")
        if audit and start == graph.get("start_room"):
            print("check: start=%s, inferred=%d/%d, Map Import reference=%d/%d rooms" % (
                start, len(seen), n_nodes, audit["reference_count"], n_nodes))
            if audit["false_positive_rooms"] or audit["false_negative_rooms"]:
                print("  graph/reference mismatch: %d false-positive, %d false-negative rooms" % (
                    len(audit["false_positive_rooms"]), len(audit["false_negative_rooms"])))
                if audit["false_positive_rooms"]:
                    print("  inferred-only: %s" % ", ".join(audit["false_positive_rooms"]))
                if audit["false_negative_rooms"]:
                    print("  reference-only: %s" % ", ".join(audit["false_negative_rooms"]))
                return 2
        else:
            print("check: start=%s, inferred reachable=%d/%d rooms" % (start, len(seen), n_nodes))
        unreached = sorted(set(graph["nodes"]) - seen)
        if unreached:
            print("  unreached: %s" % ", ".join(unreached))
            return 1
        print("  all rooms reachable; %d doors in the spanning tree" % len(doors))
        return 0

    if a.cmd == "repair":
        graph = load_map(a.path)
        if graph.get("format") != "zombie_waypoints":
            print("not a zombie_waypoints graph: %s" % a.path)
            return 1
        start = a.start or graph["start_room"]
        seen, doors = reachable(graph, start)
        unreached = sorted(set(graph["nodes"]) - seen)
        if not unreached:
            print("repair: all rooms reachable; nothing to fix")
            return 0
        nodes = graph["nodes"]; adj = graph["adjacency"]
        suggestions = []
        for rid in unreached:
            b = nodes[rid]["bounds"]
            best = None; best_d = float("inf")
            for s in seen:
                sb = nodes[s]["bounds"]
                dx = max(b["x0"] - sb["x1"], sb["x0"] - b["x1"], 0.0)
                dy = max(b["y0"] - sb["y1"], sb["y0"] - b["y1"], 0.0)
                d = math.hypot(dx, dy)
                if d < best_d:
                    best_d = d; best = s
            if best is None:
                suggestions.append({"room": rid, "issue": "no reachable neighbour found"})
                continue
            b = nodes[rid]["bounds"]; sb = nodes[best]["bounds"]
            dx = max(b["x0"] - sb["x1"], sb["x0"] - b["x1"], 0.0)
            dy = max(b["y0"] - sb["y1"], sb["y0"] - b["y1"], 0.0)
            d = math.hypot(dx, dy)
            if d <= GAP_TOL:
                kind = "doorway"
                note = "bounds within %.0f units; add an opening/adjoining edge %s<->%s" % (d, best, rid)
            else:
                kind = "pad"
                note = "%.0f units apart; add a pad/freight link %s<->%s (cross-level teleport)" % (d, best, rid)
            suggestions.append({"room": rid, "kind": kind, "connect_to": best, "dist": round(d, 1), "note": note})
        out = {"format": "zombie_waypoints_repair", "version": 1, "map": graph.get("map", ""), "start_room": start,
               "unreached": unreached, "suggestions": suggestions}
        out_path = os.path.splitext(a.path)[0] + "_repair.json"
        with open(out_path, "w", encoding="utf-8", newline="\n") as f:
            json.dump(out, f, indent=1)
            f.write("\n")
        print("repair: %d unreached rooms, %d suggestions" % (len(unreached), len(suggestions)))
        for s in suggestions:
            print("  %s -> %s (%s, %.0f units): %s" % (s["room"], s.get("connect_to", "-"), s.get("kind", "-"), s.get("dist", 0), s["note"]))
        print("wrote %s" % out_path)
        return 0

    if a.cmd == "export":
        graph = load_map(a.path)
        if graph.get("format") != "zombie_waypoints":
            print("not a zombie_waypoints graph: %s" % a.path)
            return 1
        map_name = a.map or graph.get("map", "") or os.path.splitext(os.path.basename(a.path))[0]
        start = a.start or graph.get("start_room", "")
        nodes = graph["nodes"]; adj = graph["adjacency"]; edges = graph.get("edges", [])
        # Door edges: trigger field, flag == "door", or id starting with door_
        door_edges = []
        for e in edges:
            eid = e.get("id", "")
            is_door = bool(e.get("trigger")) or e.get("flag") == "door" or (eid.startswith("door_"))
            if is_door:
                door_edges.append({
                    "id": eid,
                    "src": e["src"],
                    "dst": e["dst"],
                    "trigger": e.get("trigger"),
                    "price": e.get("price", 0),
                    "dist": e.get("dist", 0),
                    "weight": e.get("weight", 0),
                })
        export = {
            "format": "zombie_waypoints_export",
            "version": 1,
            "map": map_name,
            "start_room": start,
            "source": os.path.abspath(a.path),
            "nodes": {
                rid: {
                    "pos": list(nodes[rid].get("pos", [0, 0, 0])),
                    "bounds": nodes[rid].get("bounds", {"x0": 0, "y0": 0, "x1": 0, "y1": 0}),
                    "room": nodes[rid].get("room", rid),
                }
                for rid in nodes
            },
            "edges": {
                rid: [
                    {"id": e["id"], "to": e["to"], "weight": e["weight"], "price": e.get("price", 0),
                     "door": bool(e.get("trigger")) or e.get("flag") == "door" or (e["id"].startswith("door_"))}
                    for e in adj.get(rid, [])
                ]
                for rid in adj
            },
            "door_edges": door_edges,
            "door_opened": {},   # filled at runtime by GSC: door_id -> true when opened
        }
        out_path = a.out or (os.path.join(os.path.dirname(os.path.abspath(a.path)), map_name + "_waypoint_store.json"))
        with open(out_path, "w", encoding="utf-8", newline="\n") as f:
            json.dump(export, f, indent=1)
            f.write("\n")
        print("export: map=%s, rooms=%d, door_edges=%d, start=%s" % (map_name, len(nodes), len(door_edges), start))
        print("wrote %s" % out_path)
        print("  copy to kronos\\blackwing_waypoint_cfg\\<map>.json; GSC loads via nengine_store_load(<store>, settings)")
        return 0

    if a.cmd == "export-gsc":
        graph = load_map(a.path)
        if graph.get("format") != "zombie_waypoints":
            print("not a zombie_waypoints graph: %s" % a.path)
            return 1
        map_name = a.map or graph.get("map", "") or os.path.splitext(os.path.basename(a.path))[0]
        start = a.start or graph.get("start_room", "")
        nodes = graph["nodes"]; adj = graph["adjacency"]; edges = graph.get("edges", [])
        # Door edges: trigger field, flag == "door", or id starting with door_
        door_edges = []
        for e in edges:
            eid = e.get("id", "")
            is_door = bool(e.get("trigger")) or e.get("flag") == "door" or (eid.startswith("door_"))
            if is_door:
                door_edges.append({
                    "id": eid,
                    "src": e["src"],
                    "dst": e["dst"],
                    "trigger": e.get("trigger"),
                    "price": e.get("price", 0),
                    "dist": e.get("dist", 0),
                    "weight": e.get("weight", 0),
                })
        
        # Generate GSC initialization code
        gsc_lines = generate_gsc_init(map_name, start, nodes, adj, door_edges)
        out_path = a.gsc_out or (os.path.join(os.path.dirname(os.path.abspath(a.path)), map_name + "_waypoint_init.gsc"))
        with open(out_path, "w", encoding="utf-8", newline="\n") as f:
            f.write(gsc_lines)
        print("export-gsc: map=%s, rooms=%d, door_edges=%d, start=%s" % (map_name, len(nodes), len(door_edges), start))
        print("wrote %s" % out_path)
        return 0


def generate_gsc_init(map_name, start_room, nodes, adj, door_edges):
    """Generate GSC code to initialize waypoint graph arrays."""
    lines = []
    safe_name = map_name.replace("-", "_")
    lines.append("// Waypoint graph for %s - generated by zombie_waypoints.py export-gsc" % map_name)
    lines.append("// DO NOT EDIT - regenerate with: py -3 tools/zombie_waypoints.py export-gsc <graph.json> --gsc-out <file.gsc>")
    lines.append("")
    lines.append("#using scripts\\shared\\array_util;")
    lines.append("")
    lines.append("bw_wp_%s_init()" % safe_name)
    lines.append("{")
    lines.append("    level.bw_wp_%s_nodes = [];" % safe_name)
    lines.append("    level.bw_wp_%s_edges = [];" % safe_name)
    lines.append("    level.bw_wp_%s_doors = [];" % safe_name)
    lines.append("    level.bw_wp_%s_door_open = [];" % safe_name)
    lines.append("    level.bw_wp_%s_start_room = \"%s\";" % (safe_name, start_room))
    lines.append("")
    
    # Node positions array - use separate x/y/z arrays since GSC doesn't like tuple keys
    lines.append("    // Node positions: room_id -> x, y, z (stored as parallel arrays)")
    room_ids = sorted(nodes.keys())
    for rid in room_ids:
        node = nodes[rid]
        pos = node.get("pos", [0, 0, 0])
        lines.append("    level.bw_wp_%s_node_x[\"%s\"] = %.1f;" % (safe_name, rid, pos[0]))
        lines.append("    level.bw_wp_%s_node_y[\"%s\"] = %.1f;" % (safe_name, rid, pos[1]))
        lines.append("    level.bw_wp_%s_node_z[\"%s\"] = %.1f;" % (safe_name, rid, pos[2]))
    lines.append("")
    
    # Node bounds array
    lines.append("    // Node bounds: room_id -> x0, y0, x1, y1, floor_z, ceiling_z")
    for rid in room_ids:
        node = nodes[rid]
        bounds = node.get("bounds", {"x0": 0, "y0": 0, "x1": 0, "y1": 0, "floor_z": 0, "ceiling_z": 0})
        lines.append("    level.bw_wp_%s_bounds_x0[\"%s\"] = %.1f;" % (safe_name, rid, bounds.get("x0", 0)))
        lines.append("    level.bw_wp_%s_bounds_y0[\"%s\"] = %.1f;" % (safe_name, rid, bounds.get("y0", 0)))
        lines.append("    level.bw_wp_%s_bounds_x1[\"%s\"] = %.1f;" % (safe_name, rid, bounds.get("x1", 0)))
        lines.append("    level.bw_wp_%s_bounds_y1[\"%s\"] = %.1f;" % (safe_name, rid, bounds.get("y1", 0)))
        lines.append("    level.bw_wp_%s_bounds_fz[\"%s\"] = %.1f;" % (safe_name, rid, bounds.get("floor_z", 0)))
        lines.append("    level.bw_wp_%s_bounds_cz[\"%s\"] = %.1f;" % (safe_name, rid, bounds.get("ceiling_z", 0)))
    lines.append("")
    
    # Edges adjacency - store as array of structs per room
    lines.append("    // Edges: room_id -> array of struct(to, weight, price, door, id)")
    for rid in room_ids:
        edges_list = adj.get(rid, [])
        if not edges_list:
            continue
        lines.append("    level.bw_wp_%s_edges[\"%s\"] = [];" % (safe_name, rid))
        for e in edges_list:
            door_flag = 1 if (bool(e.get("trigger")) or e.get("flag") == "door" or (e["id"].startswith("door_"))) else 0
            lines.append("    level.bw_wp_%s_edges[\"%s\"] = array_append(level.bw_wp_%s_edges[\"%s\"], struct(\"to\", \"%s\", \"weight\", %.1f, \"price\", %d, \"door\", %d, \"id\", \"%s\"));" % (
                safe_name, rid, safe_name, rid,
                e["to"], e.get("weight", 0), e.get("price", 0), door_flag, e["id"]
            ))
    lines.append("")
    
    # Door edges
    lines.append("    // Door edges: array of struct(id, src, dst, cx, cy, cz, hx, hy, hz, price)")
    for de in door_edges:
        trigger = de.get("trigger", {})
        center = trigger.get("center", [0, 0, 0]) if trigger else [0, 0, 0]
        half = trigger.get("half", [0, 0, 0]) if trigger else [0, 0, 0]
        lines.append("    level.bw_wp_%s_doors = array_append(level.bw_wp_%s_doors, struct(" % (safe_name, safe_name))
        lines.append("        \"id\", \"%s\"," % de["id"])
        lines.append("        \"src\", \"%s\"," % de["src"])
        lines.append("        \"dst\", \"%s\"," % de["dst"])
        lines.append("        \"cx\", %.1f," % center[0])
        lines.append("        \"cy\", %.1f," % center[1])
        lines.append("        \"cz\", %.1f," % center[2])
        lines.append("        \"hx\", %.1f," % half[0])
        lines.append("        \"hy\", %.1f," % half[1])
        lines.append("        \"hz\", %.1f," % half[2])
        lines.append("        \"price\", %d" % de.get("price", 0))
        lines.append("    ));")
    lines.append("")
    
    lines.append("    // Runtime door open state (filled by bwbm_refresh_doors)")
    lines.append("    level.bw_wp_%s_door_open = [];" % safe_name)
    lines.append("")
    lines.append("    return 1;")
    lines.append("}")
    lines.append("")
    lines.append("// Door-aware BFS pathfinding")
    lines.append("bw_wp_%s_find_path(start_room, goal_room)" % safe_name)
    lines.append("{")
    lines.append("    if (!isdefined(level.bw_wp_%s_edges) || !isdefined(level.bw_wp_%s_door_open))" % (safe_name, safe_name))
    lines.append("    {")
    lines.append("        return undefined;")
    lines.append("    }")
    lines.append("    // BFS through room graph respecting open doors")
    lines.append("    queue = [];")
    lines.append("    visited = [];")
    lines.append("    parent = [];")
    lines.append("    edge_used = [];")
    lines.append("    queue[0] = start_room;")
    lines.append("    visited[start_room] = 1;")
    lines.append("    while (queue.size > 0)")
    lines.append("    {")
    lines.append("        current = queue[0];")
    lines.append("        queue = array_remove(queue, 0);")
    lines.append("        if (current == goal_room)")
    lines.append("        {")
    lines.append("            break;")
    lines.append("        }")
    lines.append("        edges = level.bw_wp_%s_edges[current];" % safe_name)
    lines.append("        if (!isdefined(edges)) continue;")
    lines.append("        for (i = 0; i < edges.size; i++)")
    lines.append("        {")
    lines.append("            e = edges[i];")
    lines.append("            if (e.door && !level.bw_wp_%s_door_open[e.id])" % safe_name)
    lines.append("            {")
    lines.append("                continue; // Door is closed")
    lines.append("            }")
    lines.append("            if (!visited[e.to])")
    lines.append("            {")
    lines.append("                visited[e.to] = 1;")
    lines.append("                parent[e.to] = current;")
    lines.append("                edge_used[e.to] = e.id;")
    lines.append("                queue[queue.size] = e.to;")
    lines.append("            }")
    lines.append("        }")
    lines.append("    }")
    lines.append("    // Reconstruct path")
    lines.append("    if (!visited[goal_room]) return undefined;")
    lines.append("    path = [];")
    lines.append("    cur = goal_room;")
    lines.append("    while (cur != start_room)")
    lines.append("    {")
    lines.append("        path = array_insert(path, 0, cur);")
    lines.append("        cur = parent[cur];")
    lines.append("    }")
    lines.append("    path = array_insert(path, 0, start_room);")
    lines.append("    return path;")
    lines.append("}")
    lines.append("")
    lines.append("// Get next waypoint position on path to goal")
    lines.append("bw_wp_%s_get_next_waypoint(bot_pos, goal_room)" % safe_name)
    lines.append("{")
    lines.append("    // Find which room bot is in")
    lines.append("    bot_room = bw_wp_%s_room_at_point(bot_pos);" % safe_name)
    lines.append("    if (!isdefined(bot_room)) return undefined;")
    lines.append("    path = bw_wp_%s_find_path(bot_room, goal_room);" % safe_name)
    lines.append("    if (!isdefined(path) || path.size < 2) return undefined;")
    lines.append("    // Next room on path")
    lines.append("    next_room = path[1];")
    lines.append("    // Return vector (x, y, z)")
    lines.append("    return (level.bw_wp_%s_node_x[next_room], level.bw_wp_%s_node_y[next_room], level.bw_wp_%s_node_z[next_room]);" % (safe_name, safe_name, safe_name))
    lines.append("}")
    lines.append("")
    lines.append("// Find room containing point")
    lines.append("bw_wp_%s_room_at_point(pos)" % safe_name)
    lines.append("{")
    lines.append("    room_ids = getarraykeys(level.bw_wp_%s_bounds_x0);" % safe_name)
    lines.append("    for (i = 0; i < room_ids.size; i++)")
    lines.append("    {")
    lines.append("        rid = room_ids[i];")
    lines.append("        if (pos[0] >= level.bw_wp_%s_bounds_x0[rid] && pos[0] <= level.bw_wp_%s_bounds_x1[rid] &&" % (safe_name, safe_name))
    lines.append("            pos[1] >= level.bw_wp_%s_bounds_y0[rid] && pos[1] <= level.bw_wp_%s_bounds_y1[rid])" % (safe_name, safe_name))
    lines.append("        {")
    lines.append("            return rid;")
    lines.append("        }")
    lines.append("    }")
    lines.append("    return undefined;")
    lines.append("}")
    lines.append("")
    return "\n".join(lines)
