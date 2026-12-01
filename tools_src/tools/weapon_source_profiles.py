"""weapon_source_profiles.py - known input-format adapters + per-stage readiness for BO3 weapon bundles.

Source-game-neutral contract: lists CAST, binary FBX, glTF/GLB and OBJ readers
and prints stage-by-stage support / unsupported prerequisites for converting a
source asset into a BO3 weapon bundle (then BO7 look-alike / name mapping).

Read-only: prints profiles, warns on gaps, does NOT edit existing tools/manifests/assets,
does NOT run builds or game launches.

Usage (py -3.12):
    py -3.12 weapon_source_profiles.py          # list all profiles + stage matrix
    py -3.12 weapon_source_profiles.py cast     # one profile in detail
"""
import argparse, json, os, sys

HERE = os.path.dirname(os.path.abspath(__file__))

# Stages of a source -> BO3 weapon-bundle conversion, in order.
STAGES = [
    "geometry",
    "materials",
    "rig_sockets",
    "animations",
    "attachments",
    "stats",
]

# Known input formats. support[s] = True (works), False (planned/not yet), None (not applicable).
PROFILES = {
    "cast": {
        "label": "GrayWolf CAST (.cast)",
        "reader": "prop_match.read_cast",
        "notes": "GrayWolf exports BO3 game-file models as .cast; read-only MCP server over stdio.",
        "support": {
            "geometry": True,
            "materials": True,
            "rig_sockets": False,
            "animations": False,
            "attachments": False,
            "stats": None,
        },
        "unsupported": [
            "no rig/skeleton data in .cast (no sockets for attachments)",
            "no animation tracks (static mesh only)",
            "no attachment slots/transforms",
            "no weapon stats (damage, rof, spread...)",
        ],
        "bo3_adapter_limitations": [
            "single mesh per file; multi-part weapons need per-part files",
            "colour map must sit next to the .cast (see bo3_asset_port.path_c)",
        ],
    },
    "binary_fbx": {
        "label": "binary FBX (.fbx)",
        "reader": "weapon_extract2.read_fbx (upgrade #2: binary + ASCII)",
        "notes": "Real FBX reader since upgrade #2: binary node records (32-bit and 64-bit/FBX 7.5+) and ASCII Geometry blocks; Vertices / PolygonVertexIndex / LayerElementNormal / LayerElementUV, Material names, LimbNode joints inventoried only.",
        "support": {
            "geometry": True,
            "materials": True,
            "rig_sockets": False,
            "animations": False,
            "attachments": False,
            "stats": None,
        },
        "unsupported": [
            "no rig/skeleton retarget (LimbNode joints are inventoried, not retargeted)",
            "no animation curves decoded (AnimationStack presence only)",
            "no attachment slots/transforms",
            "no weapon stats (damage, rof, spread...)",
        ],
        "bo3_adapter_limitations": [
            "sparse / compressed-geometry FBX variants the reader refuses are reported, never faked",
        ],
    },
    "gltf_glb": {
        "label": "glTF / GLB (.gltf / .glb)",
        "reader": "weapon_extract2.read_gltf (upgrade #2: full binary decode)",
        "notes": "Full binary decode since upgrade #2: GLB JSON+BIN chunks, .gltf with external .bin or data: URIs, all accessor component types, indexed/non-indexed primitives, skins + animations inventoried only.",
        "support": {
            "geometry": True,
            "materials": True,
            "rig_sockets": False,
            "animations": False,
            "attachments": False,
            "stats": None,
        },
        "unsupported": [
            "sparse accessors are refused, not silently filled",
            "skins are inventoried only (no rig retarget)",
            "animations are inventoried only (no curve conversion)",
            "no attachment slots/transforms",
            "no weapon stats",
        ],
        "bo3_adapter_limitations": [
            "a decoded glTF mesh still needs a rig/anim/attachment source before it is a complete weapon bundle",
        ],
    },
    "obj": {
        "label": "Wavefront OBJ (.obj + .mtl)",
        "reader": "prop_match.read_obj",
        "notes": "prop_match.read_obj returns meshes with pos/uv/tris/tuv; describe() builds the BO3 descriptor.",
        "support": {
            "geometry": True,
            "materials": True,
            "rig_sockets": False,
            "animations": False,
            "attachments": False,
            "stats": None,
        },
        "unsupported": [
            "no rig/skeleton in OBJ (no sockets)",
            "no animations in OBJ",
            "no attachment slots/transforms",
            "no weapon stats",
        ],
        "bo3_adapter_limitations": [
            "OBJ is static geometry only; rig/sockets/animations come from a separate source or hand-authored target profile",
        ],
    },
}

# What a complete BO3 weapon bundle needs at each stage (from the weapon_bundle contract).
STAGE_NEEDS = {
    "geometry": ["model mesh", "bounds", "pivot", "origin"],
    "materials": ["albedo texture", "material name", "kind"],
    "rig_sockets": ["rig name", "socket names + transforms (tag_weapon_*, tag_attach_*)"],
    "animations": ["idle / fire / reload anim clips", "anim curve data"],
    "attachments": ["attachment slots", "socket transforms", "kind (fx / attachment / other)"],
    "stats": ["damage, rof, mag, reload, ads, move, pellets, spread, recoil, alt_fire"],
}

# What the BO7 target side supplies (name mapping + proven stems).
TARGET_SUPPLIES = ["bo7_stem", "proven_give", "rarity", "group", "effect", "wall_cost", "box_sw", "box_hv"]


def stage_status(profile):
    s = profile["support"]
    return {st: ("OK" if s.get(st) is True else ("PLANNED" if s.get(st) is False else "N/A")) for st in STAGES}


def profile_table():
    rows = []
    for pid, p in PROFILES.items():
        st = stage_status(p)
        rows.append((pid, p["label"], st))
    return rows


def print_all():
    print("weapon source format profiles (BO3 weapon bundle contract)\n")
    for pid, label, st in profile_table():
        print("  %s - %s" % (pid, label))
        for s in STAGES:
            print("      %-14s %s" % (s, st[s]))
        uns = PROFILES[pid]["unsupported"]
        if uns:
            print("      unsupported:")
            for u in uns:
                print("        - %s" % u)
        lim = PROFILES[pid]["bo3_adapter_limitations"]
        if lim:
            print("      BO3 adapter limitations:")
            for l in lim:
                print("        - %s" % l)
        print()
    print("stage needs (what a complete bundle requires):")
    for s in STAGES:
        print("  %-14s %s" % (s, ", ".join(STAGE_NEEDS[s])))
    print("\ntarget side supplies (BO7 -> BO3 name mapping):")
    print("  " + ", ".join(TARGET_SUPPLIES))
    print("\nreadable geometry != complete weapon port: geometry+materials may be OK while "
          "rig/animations/attachments/stats are NOT.")


def print_one(pid):
    if pid not in PROFILES:
        print("unknown profile: %s (known: %s)" % (pid, ", ".join(sorted(PROFILES))))
        return 1
    p = PROFILES[pid]
    st = stage_status(p)
    print("profile: %s (%s)" % (pid, p["label"]))
    print("reader: %s" % p["reader"])
    print("notes: %s" % p["notes"])
    print("\nstage-by-stage readiness:")
    for s in STAGES:
        print("  %-14s %s" % (s, st[s]))
    print("\nunsupported prerequisites:")
    for u in p["unsupported"]:
        print("  - %s" % u)
    print("\nBO3 adapter limitations:")
    for l in p["bo3_adapter_limitations"]:
        print("  - %s" % l)
    print("\ncomplete bundle needs:")
    for s in STAGES:
        print("  %-14s %s" % (s, ", ".join(STAGE_NEEDS[s])))
    print("\nreadable geometry != complete weapon port.")


def main():
    ap = argparse.ArgumentParser(description="weapon source format profile contract")
    ap.add_argument("profile", nargs="?", default=None,
                    help="one of: " + ", ".join(sorted(PROFILES)))
    a = ap.parse_args()
    if a.profile:
        return 0 if print_one(a.profile) == 0 else 1
    print_all()
    return 0


if __name__ == "__main__":
    sys.exit(main())
