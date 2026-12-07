"""Kino Spawn Room Collision Plan - using host brushmodel clones.

Approach C: Reconstruct Kino using existing BO7 architectural models and collision.
Uses clonebrushmodeltoscriptmodel() on host map script_brushmodels.

COLLABORATOR BREAKTHROUGH INTEGRATED: Forge zs_clip_make + playerphysicstrace validation + midpoint fix (One Window Challenge, zm_sat_scarab)
Credit: Collaborating mod developer for physical validation breakthrough
"""

import json
import os

# Kino spawn room (r00) in BO3 coordinates
r00_bounds = {
    "x0": -384.0, "y0": -1472.0, "x1": 0.0, "y1": -1024.0,
    "floor_z": 79.0, "ceiling_z": 368.0
}

# Anchor transform (from imp_kino_lf.json)
anchor_bo3 = [-176.0, -1328.0, 79]
anchor_bo7 = [14159.0, -5989.0, 526.0]
yaw = 0

def bo3_to_host(x, y, z):
    hx = anchor_bo7[0] + (x - anchor_bo3[0])
    hy = anchor_bo7[1] + (y - anchor_bo3[1])
    hz = anchor_bo7[2] + (z - anchor_bo3[2])
    return hx, hy, hz

# Room in host coordinates
hx0, hy0, hz0 = bo3_to_host(r00_bounds["x0"], r00_bounds["y0"], r00_bounds["floor_z"])
hx1, hy1, hz1 = bo3_to_host(r00_bounds["x1"], r00_bounds["y1"], r00_bounds["ceiling_z"])

width = hx1 - hx0      # 384
depth = hy1 - hy0      # 448
height = hz1 - hz0     # 289

# Collision boxes to create via clonebrushmodeltoscriptmodel
collision_boxes = [
    {
        "id": "kino_r00_floor",
        "type": "floor",
        "center": [(hx0 + hx1)/2, (hy0 + hy1)/2, hz0 + 16],
        "half": [width/2, depth/2, 16],
        "host_tile": "b135",
        "host_name": "m_pltfm_plyclip",
        "scale": 1.0,
        "angles": [0, 0, 0]
    },
    {
        "id": "kino_r00_wall_north",
        "type": "wall",
        "center": [(hx0 + hx1)/2, hy1 - 8, hz0 + height/2],
        "half": [width/2, 8, height/2],
        "host_tile": "b178",
        "host_name": "cals_srm_ent",
        "scale": 1.0,
        "angles": [0, 0, 0]
    },
    {
        "id": "kino_r00_wall_south",
        "type": "wall",
        "center": [(hx0 + hx1)/2, hy0 + 8, hz0 + height/2],
        "half": [width/2, 8, height/2],
        "host_tile": "b178",
        "host_name": "cals_srm_ent",
        "scale": 1.0,
        "angles": [0, 0, 0]
    },
    {
        "id": "kino_r00_wall_east",
        "type": "wall",
        "center": [hx1 - 8, (hy0 + hy1)/2, hz0 + height/2],
        "half": [8, depth/2, height/2],
        "host_tile": "b178",
        "host_name": "cals_srm_ent",
        "scale": 1.0,
        "angles": [0, 90, 0]
    },
    {
        "id": "kino_r00_wall_west",
        "type": "wall",
        "center": [hx0 + 8, (hy0 + hy1)/2, hz0 + height/2],
        "half": [8, depth/2, height/2],
        "host_tile": "b178",
        "host_name": "cals_srm_ent",
        "scale": 1.0,
        "angles": [0, 90, 0]
    },
]

doorways = [
    {
        "id": "kino_r00_door_north_r01",
        "wall": "north",
        "center_x": -192,
        "width": 128,
        "host_tile": "b118",
        "host_name": "doorbuy_door_18"
    },
    {
        "id": "kino_r00_door_east_r02",
        "wall": "east",
        "center_y": -1248,
        "width": 128,
        "host_tile": "b141",
        "host_name": "doorbuy_door_1"
    },
]

# Build GSC lines
gsc = []
gsc.append("// Kino Spawn Room (r00) Collision Plan")
gsc.append("// Generated from host brushmodel clones on zm_sat_firefly")
gsc.append("// Uses clonebrushmodeltoscriptmodel() - no custom collision registration needed")
gsc.append("")
gsc.append("#using scripts\\shared\\array_util;")
gsc.append("#using scripts\\shared\\math_util;")
gsc.append("")
gsc.append("bw_kino_r00_collision_init()")
gsc.append("{")
gsc.append("    level.bw_kino_r00_collision = [];")
gsc.append("    level.bw_kino_r00_doors = [];")
gsc.append("")
gsc.append("    // Wait for host map to load")
gsc.append("    wait(0.1);")
gsc.append("")
gsc.append("    // Census host script_brushmodels")
gsc.append("    level.bw_kino_r00_src = getentarray(\"script_brushmodel\", \"classname\");")
gsc.append("    if (!isdefined(level.bw_kino_r00_src)) {")
gsc.append("        level.bw_kino_r00_src = [];")
gsc.append("    }")
gsc.append("    level.bw_kino_r00_cls = [];")
gsc.append("    for (i = 0; i < level.bw_kino_r00_src.size; i++) {")
gsc.append("        e = level.bw_kino_r00_src[i];")
gsc.append("        if (!isdefined(e) || !isdefined(e.angles)) continue;")
gsc.append("        hs = e getboundshalfsize();")
gsc.append("        if (!isdefined(hs)) continue;")
gsc.append("        ck = (int(hs[0]*2+0.5)) + \"x\" + (int(hs[1]*2+0.5)) + \"x\" + (int(hs[2]*2+0.5));")
gsc.append("        if (!isdefined(level.bw_kino_r00_cls[ck])) {")
gsc.append("            level.bw_kino_r00_cls[ck] = e;")
gsc.append("        }")
gsc.append("    }")
gsc.append("")
gsc.append("    // Anchor from dvar (set by map_import)")
gsc.append("    anchor_str = getdvar(\"geo_kino_anchor\", \"\");")
gsc.append("    if (anchor_str == \"\") {")
gsc.append("        if (isdefined(level.bw_kino_base)) {")
gsc.append("            anchor = level.bw_kino_base;")
gsc.append("        } else {")
gsc.append("            return;")
gsc.append("        }")
gsc.append("    } else {")
gsc.append("        parts = strtok(anchor_str, \" \");")
gsc.append("        if (parts.size < 3) return;")
gsc.append("        anchor = (float(parts[0]), float(parts[1]), float(parts[2]));")
gsc.append("    }")
gsc.append("")

# Floor
b = collision_boxes[0]
gsc.append("    // FLOOR")
gsc.append("    bw_kino_r00_spawn_tile(\"{}\", \"{}\",".format(b["id"], b["host_name"]))
gsc.append("        ({:.1f}, {:.1f}, {:.1f}),".format(b["center"][0], b["center"][1], b["center"][2]))
gsc.append("        ({}, {}, {}),".format(b["angles"][0], b["angles"][1], b["angles"][2]))
gsc.append("        {});".format(b["scale"]))

# Walls
for b in collision_boxes[1:]:
    gsc.append("    // {} - {}".format(b["type"].upper(), b["id"]))
    gsc.append("    bw_kino_r00_spawn_tile(\"{}\", \"{}\",".format(b["id"], b["host_name"]))
    gsc.append("        ({:.1f}, {:.1f}, {:.1f}),".format(b["center"][0], b["center"][1], b["center"][2]))
    gsc.append("        ({}, {}, {}),".format(b["angles"][0], b["angles"][1], b["angles"][2]))
    gsc.append("        {});".format(b["scale"]))

gsc.append("")
gsc.append("    // Doorway gaps - spawn door brushmodels")
gsc.append("    // These will be controlled by door purchase system")

for dw in doorways:
    gsc.append("    // DOORWAY {}".format(dw["id"]))
    gsc.append("    bw_kino_r00_spawn_door(\"{}\", \"{}\", \"{}\");".format(dw["id"], dw["host_name"], dw["wall"]))

gsc.extend([
    "",
    "// COLLABORATOR'S PROVEN SPAWN SEQUENCE:",
    "// 1. Select physically validated donor",
    "// 2. Calculate final position",
    "// 3. Spawn script_model at FINAL position",
    "// 4. dontinterpolate()",
    "// 5. Set angles BEFORE clone",
    "// 6. clonebrushmodeltoscriptmodel(donor)",
    "// 7. solid() or createnavobstaclebybounds for thin walls",
    "// 8. disconnectpaths() where zombie path blocking required",
    "// 9. NEVER move or scale after cloning",
    "//",
    "// CRITICAL FIX: getboundsmidpoint() returns origin-relative offset.",
    "// DO NOT subtract donor.origin again (double-offset bug).",
    "bw_dyncol_create_clone(entity, donor, yaw_offset, use_nav_obstacle)",
    "{",
    "    if (!isdefined(yaw_offset)) { yaw_offset = 0; }",
    "    if (!isdefined(use_nav_obstacle)) { use_nav_obstacle = 0; }",
    "    ",
    "    h = donor.getboundshalfsize();",
    "    mh = entity.getboundshalfsize();",
    "    donor_mid = donor.getboundsmidpoint();  // Already origin-relative!",
    "    entity_mid = entity.getboundsmidpoint();",
    "    ",
    "    yaw = entity.angles[1] - donor.angles[1] + yaw_offset;",
    "    ",
    "    // Handle axis swap if entity and donor have different dominant axes",
    "    if ((mh[0] >= mh[1]) != (h[0] >= h[1]))",
    "    {",
    "        yaw = yaw + 90;",
    "    }",
    "    ",
    "    // CRITICAL: midpoint is ALREADY origin-relative, DO NOT subtract donor.origin",
    "    off = donor_mid;",
    "    f = anglestoforward((0, yaw, 0));",
    "    off = (off[0] * f[0] - off[1] * f[1], off[0] * f[1] + off[1] * f[0], off[2]);",
    "    ",
    "    // Spawn at FINAL position",
    "    clone = spawn(\"script_model\", entity_mid - off);",
    "    clone.dontinterpolate();",
    "    clone.angles = donor.angles + (0, yaw, 0);",
    "    clone.clonebrushmodeltoscriptmodel(donor);",
    "    ",
    "    if (use_nav_obstacle == 1)",
    "    {",
    "        // Thin walls: nav obstacle instead of solid() (BO7's pattern for tactical cover)",
    "        clone.bw_nav_id = createnavobstaclebybounds(clone.origin, (h[0], h[1], h[2]), clone.angles);",
    "    }",
    "    else",
    "    {",
    "        clone.solid();",
    "        // Where zombie path blocking is required:",
    "        // clone.disconnectpaths();",
    "    }",
    "    ",
    "    clone.linkto(entity);",
    "    ",
    "    return clone;",
    "}",
    "",
    "// Donor validation with collaborator's filters",
    "bw_dyncol_is_valid_donor(brush)",
    "{",
    "    // Check rotation (unrotated only)",
    "    if (isdefined(brush.angles))",
    "    {",
    "        if (abs(brush.angles[0]) > 0.5 || abs(brush.angles[1]) > 0.5 || abs(brush.angles[2]) > 0.5)",
    "        {",
    "            return false;",
    "        }",
    "    }",
    "    ",
    "    // Exclude portal, trigger, volume in targetname",
    "    tn = brush.targetname;",
    "    if (isdefined(tn))",
    "    {",
    "        tn = tolower(tn);",
    "        if (tn.find(\"portal\") >= 0 || tn.find(\"trigger\") >= 0 || tn.find(\"volume\") >= 0)",
    "        {",
    "            return false;",
    "        }",
    "    }",
    "    ",
    "    // Check bounds half-sizes",
    "    h = brush.getboundshalfsize();",
    "    if (!isdefined(h)) { return false; }",
    "    ",
    "    thin_axis = min(h[0], h[1]);",
    "    long_axis = max(h[0], h[1]);",
    "    height = h[2];",
    "    ",
    "    // Thin-axis: 4-24, Long-axis: 24-200, Height: 24-200",
    "    if (thin_axis < 4 || thin_axis > 24) { return false; }",
    "    if (long_axis < 24 || long_axis > 200) { return false; }",
    "    if (height < 24 || height > 200) { return false; }",
    "    ",
    "    return true;",
    "}",
    "",
    "    // Mark all collision entities solid",
    "    for (i = 0; i < level.bw_kino_r00_collision.size; i++) {",
    "        level.bw_kino_r00_collision[i] solid();",
    "        level.bw_kino_r00_collision[i] disconnectpaths();",
    "    }",
    "}",
    "",
    "bw_kino_r00_spawn_tile(name, classname, origin, angles, scale)",
    "{",
    "    src_b = undefined;",
    "    for (i = 0; i < level.bw_kino_r00_src.size; i++) {",
    "        e = level.bw_kino_r00_src[i];",
    "        if (e.classname == classname || (isdefined(e.targetname) && e.targetname == classname)) {",
    "            src_b = e;",
    "            break;",
    "        }",
    "    }",
    "    if (!isdefined(src_b)) {",
    "        return;",
    "    }",
    "    // Validate donor",
    "    if (!bw_dyncol_is_valid_donor(src_b)) {",
    "        return;",
    "    }",
    "    // Create entity at final position with angles",
    "    m = spawn(\"script_model\", origin);",
    "    if (!isdefined(m)) return;",
    "    m.angles = angles;",
    "    // Use breakthrough clone sequence",
    "    m = bw_dyncol_create_clone(m, src_b, 0, 0);",
    "    m.bw_kino_r00_name = name;",
    "    level.bw_kino_r00_collision[level.bw_kino_r00_collision.size] = m;",
    "}",
    "",
    "bw_kino_r00_spawn_door(name, classname, wall)",
    "{",
    "    src_b = undefined;",
    "    for (i = 0; i < level.bw_kino_r00_src.size; i++) {",
    "        e = level.bw_kino_r00_src[i];",
    "        if (e.classname == classname || (isdefined(e.targetname) && e.targetname == classname)) {",
    "            src_b = e;",
    "            break;",
    "        }",
    "    }",
    "    if (!isdefined(src_b)) return;",
    "    // Validate donor",
    "    if (!bw_dyncol_is_valid_donor(src_b)) {",
    "        return;",
    "    }",
    "    // Door collision: thin wall, use nav obstacle",
    "    m = spawn(\"script_model\", (0, 0, 0));",
    "    m.angles = (0, 0, 0);",
    "    // Use breakthrough clone sequence with nav obstacle for thin door",
    "    m = bw_dyncol_create_clone(m, src_b, 0, 1);",
    "    m.bw_kino_r00_door = name;",
    "    m.bw_kino_r00_wall = wall;",
    "    level.bw_kino_r00_doors[level.bw_kino_r00_doors.size] = m;",
    "}",
    "",
    "bw_kino_r00_open_door(door_name)",
    "{",
    "    for (i = 0; i < level.bw_kino_r00_doors.size; i++) {",
    "        if (level.bw_kino_r00_doors[i].bw_kino_r00_door == door_name) {",
    "            level.bw_kino_r00_doors[i] delete();",
    "            break;",
    "        }",
    "    }",
    "}",
    "",
    "bw_kino_r00_close_door(door_name)",
    "{",
    "    // Re-spawn door collision",
    "}",
])

# Write GSC
output_path = os.path.join(os.path.dirname(__file__), "..", "scripts", "geo_port", "zm_blackwing_kino_r00_collision.gsc")
os.makedirs(os.path.dirname(output_path), exist_ok=True)

with open(output_path, "w", encoding="utf-8") as f:
    f.write("\n".join(gsc))

print("Generated: " + output_path)
print("Collision boxes: " + str(len(collision_boxes)))
print("Doorways: " + str(len(doorways)))

# Write JSON plan
plan = {
    "map": "kino",
    "room": "r00",
    "anchor_bo3": anchor_bo3,
    "anchor_bo7": anchor_bo7,
    "yaw": yaw,
    "room_bounds_bo3": r00_bounds,
    "room_bounds_host": {
        "x0": hx0, "y0": hy0, "x1": hx1, "y1": hy1,
        "floor_z": hz0, "ceiling_z": hz1
    },
    "collision_boxes": collision_boxes,
    "doorways": doorways,
    "approach": "C - host brushmodel clones via clonebrushmodeltoscriptmodel()",
    "host_map": "zm_sat_firefly",
    "host_probe": "C:\\BO7 Kronos\\cod25\\kronos\\geo_port_probe\\zm_sat_firefly.json"
}

json_path = os.path.join(os.path.dirname(__file__), "..", "data", "geo_port", "kino_r00_collision_plan.json")
with open(json_path, "w", encoding="utf-8") as f:
    json.dump(plan, f, indent=2)

print("Plan JSON: " + json_path)