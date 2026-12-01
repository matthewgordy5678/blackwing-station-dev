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

DOOR_TOL = 128.0   # door trigger centre may sit just outside a room's bounds on the far side
WALL_TOL = 48.0    # wall must reach within this many units of the shared boundary to block it
GAP_TOL = 16.0     # rooms within this many units are considered touching (open archway)


def load_map(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def room_center(r):
    b = r["bounds"]
    return ((b["x0"] + b["x1"]) / 2.0, (b["y0"] + b["y1"]) / 2.0, float(b.get("floor_z", 0)))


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
        if seg_b - seg_a > 0:
            return ("east", ba["x1"], seg_a, seg_b)
    if abs(ba["x0"] - bb["x1"]) <= gap_tol:
        seg_a = max(ba["y0"], bb["y0"]); seg_b = min(ba["y1"], bb["y1"])
        if seg_b - seg_a > 0:
            return ("west", ba["x0"], seg_a, seg_b)
    if abs(ba["y1"] - bb["y0"]) <= gap_tol:
        seg_a = max(ba["x0"], bb["x0"]); seg_b = min(ba["x1"], bb["x1"])
        if seg_b - seg_a > 0:
            return ("north", ba["y1"], seg_a, seg_b)
    if abs(ba["y0"] - bb["y1"]) <= gap_tol:
        seg_a = max(ba["x0"], bb["x0"]); seg_b = min(ba["x1"], bb["x1"])
        if seg_b - seg_a > 0:
            return ("south", ba["y0"], seg_a, seg_b)
    return None


def wall_on_boundary(wall, shared, tol=WALL_TOL):
    """Return True if wall sits on the shared boundary line within the segment extent."""
    cx, cy = wall["center"][0], wall["center"][1]
    hx, hy = wall["half"][0], wall["half"][1]
    edge_type, line_val, seg_a, seg_b = shared

    wx0, wx1 = cx - hx, cx + hx
    wy0, wy1 = cy - hy, cy + hy

    if edge_type in ("east", "west"):
        # shared boundary is a vertical line at x=line_val; wall must straddle it
        x_overlap = max(0.0, min(wx1, line_val + tol) - max(wx0, line_val - tol))
        y_overlap = max(0.0, min(wy1, seg_b) - max(wy0, seg_a))
        return x_overlap > 0.0 and y_overlap > tol
    # shared boundary is a horizontal line at y=line_val; wall must straddle it
    y_overlap = max(0.0, min(wy1, line_val + tol) - max(wy0, line_val - tol))
    x_overlap = max(0.0, min(wx1, seg_b) - max(wx0, seg_a))
    return y_overlap > 0.0 and x_overlap > tol
    reaches = (wy1 >= line_val - tol) if edge_type == "north" else (wy0 <= line_val + tol)
    overlap = max(0.0, min(wx1, seg_b) - max(wx0, seg_a))
    return reaches and overlap > tol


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

    # --- adjacency edges: rooms whose bounds touch, with no wall on the shared boundary ---
    room_ids = list(nodes.keys())
    for i in range(len(room_ids)):
        for j in range(i + 1, len(room_ids)):
            a, b = room_ids[i], room_ids[j]
            ra, rb = by_id[a], by_id[b]
            shared = rooms_touching(ra, rb)
            if not shared:
                continue
            blocked = False
            for w in walls:
                if w.get("room") not in (a, b):
                    continue
                if wall_on_boundary(w, shared):
                    blocked = True
                    break
            if blocked:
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
            }
            edges.append(edge)
            rev = dict(edge)
            rev["src"] = b; rev["dst"] = a
            rev["adjacent"] = True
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
    ap.add_argument("cmd", choices=["build", "path", "check"])
    ap.add_argument("path", help="map JSON (build/check) or waypoint graph JSON (path)")
    ap.add_argument("from_room", nargs="?", default=None)
    ap.add_argument("to_room", nargs="?", default=None)
    ap.add_argument("--out", default=None, help="output graph JSON (build)")
    ap.add_argument("--start", default=None, help="start room id (build/check)")
    ap.add_argument("--tol", type=float, default=DOOR_TOL, help="door position match tolerance")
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


if __name__ == "__main__":
    sys.exit(main())
