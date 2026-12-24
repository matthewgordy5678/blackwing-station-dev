r"""handoff_standard.py - the STANDARD loader handoff folder for one map (offline, file level only).

One command per map writes D:\zm_bo7_handoff\<map>\ with the same layout for every map, so a future BO7 model / map
loader (a Kronos model loader, Hina's BO7 ZoneTool, or any other supported linker) gets everything in one place:

  manifest.json      schema "blackwing_handoff_standard", units inches, Z up, map + BO3 names, every file + SHA-256
  README.md          what each file is (written per map from this tool)
  entities.json      clean entity table (Radiant .map / GrayWolf map_ents + GLB) with a normalized "role" per entity,
                     interactables with visual_origin + interact_origin/radius + footprint, doors with cost + clip box
  models.json        every model used (count, local bounds, triangles, source path, materials) + textures
                     (size, alpha, semantic, normal-map channel layout, suggested DDS / BCn target)
  geometry\          world geometry per room: rooms\<room>\<room>.gltf + .bin AND <room>.obj + .mtl, textures\,
                     geometry\manifest.json (blackwing_visual_bundle v1 made by tools\visual_bundle.py)
  rigs\              LEGO character rigs as glTF with skeleton + skin (hard links into D:\zm_bo7_handoff\_shared\rigs),
                     rigs\index.json with bone counts against BO3's 384-bone limit (BO7 bone limit: UNKNOWN)
  validation.json    result of the last "validate"

Commands:
  py -3.12 -I tools\handoff_standard.py build <map|all> [--skip-geometry] [--skip-rigs]
                                            [--bw-models] [--out D:\zm_bo7_handoff]
                                            [--maps-config maps.json] [--export D:\zm_bo7_map_export]
                                            [--bo3-tools DIR ...] [--lego-work DIR ...]
  py -3.12 -I tools\handoff_standard.py rigs [--limit N]     (export / refresh the shared LEGO rig cache)
  py -3.12 -I tools\handoff_standard.py validate <map|all> [--no-hash]
  py -3.12 -I tools\handoff_standard.py list

Maps: the built-in maps are giant, harvest, mustafar, blackwing. Add more (e.g. kino, origins) with a JSON
config file (--maps-config, or env BW_HANDOFF_MAPS_CONFIG) instead of editing this file; see load_maps().
Paths: --export / BW_HANDOFF_EXPORT, --bo3-tools / BW_BO3_TOOLS, --lego-work / BW_HANDOFF_LEGO_WORK,
--bo3-project / BW_BO3_PROJECT. A missing EXPORT (or an explicitly set path that does not exist) is a
named HandoffPathError, not a raw crash.

Frame of EVERYTHING in the folder: the BO3 source world (Radiant / GrayWolf world coordinates), 1 unit = 1 inch,
Z up, right handed, angles = pitch yaw roll in degrees (Radiant order). The host-map placement our Map Maker uses
for BO7 (anchor + yaw + level offsets) is recorded in manifest.json "bo7_placement" but NOT baked in.

Reuses, never edits: tools\visual_bundle.py (room split, OBJ + MTL + textures; called as a program),
tools\model_convert.py (optional --bw-models; called as a program), tools\handoff_rig_export.py (inside Blender).
Read only: the BO3 .map sources, GrayWolf exports, map export rooms, LEGO .blend files. Writes only under --out.
It never launches BO3 or BO7, never injects anything, never downloads.
"""
import argparse
import collections
import hashlib
import json
import math
import os
import re
import shutil
import struct
import subprocess
import sys
import time

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
PROTO = os.path.dirname(HERE)
if HERE not in sys.path:
    sys.path.insert(0, HERE)

SCHEMA = "blackwing_handoff_standard"
SCHEMA_VERSION = "1.0"
class HandoffError(Exception):
    """Named handoff_standard error: raised instead of a raw crash so the message names the problem."""


class HandoffPathError(HandoffError):
    """A configured path does not exist. The message names the env var / CLI flag that set it."""


# Built-in defaults (the D: paths the tool shipped with). CLI flags win over env vars win over these.
DEFAULT_OUT_ROOT = r"D:\zm_bo7_handoff"
DEFAULT_EXPORT = r"D:\zm_bo7_map_export"
DEFAULT_BO3_PROJECT = os.path.join(os.path.expanduser("~"), "Desktop", "zm_battlefront_outbreak",
                                   "zm_battlefront_outbreak")
DEFAULT_BO3_TOOLS = [r"D:\SteamLibrary\steamapps\common\Call of Duty Black Ops III 455130",
                     r"D:\SteamLibrary\steamapps\common\Call of Duty Black Ops III 455130_old_move"]
DEFAULT_LEGO_WORK = [r"D:\zm_wt\lego2_work", r"D:\zm_wt\lego3_work", r"D:\zm_wt\lego4_work"]


def _split_paths(value):
    if not value:
        return []
    if isinstance(value, (list, tuple)):
        out = []
        for v in value:
            out.extend(_split_paths(v))
        return out
    return [p for p in str(value).split(os.pathsep) if p]


def resolve_paths(export=None, bo3_tools=None, lego_work=None, bo3_project=None, check_exists=False):
    """Resolve EXPORT / BO3_PROJECT / BO3_TOOLS / LEGO_WORK. Precedence: explicit argument (CLI) > env var >
    built-in default. Env vars: BW_HANDOFF_EXPORT, BW_BO3_PROJECT, BW_BO3_TOOLS, BW_HANDOFF_LEGO_WORK
    (the two lists are os.pathsep-separated). Returns (export, bo3_project, bo3_tools, lego_work).
    With check_exists=True a missing EXPORT raises HandoffPathError naming BW_HANDOFF_EXPORT / --export, and
    an explicitly set (env or CLI) BO3_TOOLS / LEGO_WORK entry that does not exist raises too. Built-in
    defaults that do not exist are dropped with a warning, so a machine without a BO3 install can still
    work from BO3_PROJECT alone. With check_exists=False (import time) nothing is validated."""
    env_export = os.environ.get("BW_HANDOFF_EXPORT")
    exp, exp_explicit = (export, True) if export else ((env_export, True) if env_export else (DEFAULT_EXPORT, False))
    env_proj = os.environ.get("BW_BO3_PROJECT")
    proj = bo3_project or env_proj or DEFAULT_BO3_PROJECT
    env_tools = os.environ.get("BW_BO3_TOOLS")
    tools, tools_explicit = (list(_split_paths(bo3_tools)), True) if bo3_tools else \
        ((list(_split_paths(env_tools)), True) if env_tools else (list(DEFAULT_BO3_TOOLS), False))
    env_lego = os.environ.get("BW_HANDOFF_LEGO_WORK")
    lego, lego_explicit = (list(_split_paths(lego_work)), True) if lego_work else \
        ((list(_split_paths(env_lego)), True) if env_lego else (list(DEFAULT_LEGO_WORK), False))
    if check_exists:
        if not os.path.isdir(exp):
            raise HandoffPathError(
                "EXPORT path does not exist: %s (set BW_HANDOFF_EXPORT or --export to the map-export folder)"
                % exp)
        for label, entries, explicit, env_name, flag in (
                ("BO3_TOOLS", tools, tools_explicit, "BW_BO3_TOOLS", "--bo3-tools"),
                ("LEGO_WORK", lego, lego_explicit, "BW_HANDOFF_LEGO_WORK", "--lego-work")):
            if explicit:
                for p in entries:
                    if not os.path.isdir(p):
                        raise HandoffPathError(
                            "%s path does not exist: %s (set %s or %s to an existing folder)"
                            % (label, p, env_name, flag))
            else:
                missing = [p for p in entries if not os.path.isdir(p)]
                if missing:
                    log("warning: %s default path(s) do not exist, skipped: %s" % (label, ", ".join(missing)))
        tools = [p for p in tools if os.path.isdir(p)]
        lego = [p for p in lego if os.path.isdir(p)]
    return exp, proj, tools, lego


def _sub_placeholders(value, subs):
    if isinstance(value, str):
        for k, v in subs.items():
            value = value.replace("{%s}" % k, v)
        return value
    if isinstance(value, list):
        return [_sub_placeholders(v, subs) for v in value]
    if isinstance(value, dict):
        return {k: _sub_placeholders(v, subs) for k, v in value.items()}
    return value


def _default_maps():
    """The four built-in maps (giant, harvest, mustafar, blackwing), as shipped. Read from the resolved
    EXPORT / BO3_PROJECT / PROTO / GW globals at call time so a re-resolved path set is honoured."""
    return collections.OrderedDict([
        ("giant", {"title": "The Giant", "bo3_name": "zm_factory", "kind": "graywolf",
                   "map_ents": os.path.join(GW, r"maps\zm_factory.map_ents"),
                   "glb": os.path.join(GW, r"maps\zm_factory.glb"),
                   "materials": os.path.join(GW, r"maps\zm_factory.materials.json"),
                   "markers": os.path.join(EXPORT, r"giant\graywolf\crop\giant_crop_markers.json"),
                   "project": os.path.join(PROTO, r"data\maps\imp_giant_lf.json"),
                   "weapons_csv": ["zm_levelcommon_weapons.csv"]}),
        ("harvest", {"title": "Harvest Feast (Thanksgiving)", "bo3_name": "zm_harvest_feast", "kind": "radiant",
                     "map": os.path.join(BO3_PROJECT, r"map_source\zm\zm_harvest_feast.map"),
                     "export": os.path.join(EXPORT, "harvest"),
                     "project": os.path.join(PROTO, r"data\maps\imp_harvest_lf.json"),
                     "weapons_csv": ["zm_harvest_feast_weapons.csv", "zm_levelcommon_weapons.csv"]}),
        ("mustafar", {"title": "Mustafar", "bo3_name": "zm_battlefront_mustafar", "kind": "radiant",
                      "map": os.path.join(BO3_PROJECT, r"map_source\zm\zm_battlefront_mustafar.map"),
                      "export": os.path.join(EXPORT, "mustafar"),
                      "project": os.path.join(PROTO, r"data\maps\imp_mustafar_m_lf.json"),
                      "weapons_csv": ["zm_battlefront_mustafar_weapons.csv", "zm_battlefront_outbreak_weapons.csv",
                                      "zm_levelcommon_weapons.csv"]}),
        ("blackwing", {"title": "Blackwing Station", "bo3_name": "zm_battlefront_outbreak", "kind": "radiant",
                       "map": os.path.join(BO3_PROJECT, r"map_source\zm\zm_battlefront_outbreak.map"),
                       "export": os.path.join(EXPORT, "blackwing"),
                       "project": os.path.join(PROTO, r"data\maps\imp_blackwing_lf.json"),
                       "weapons_csv": ["zm_battlefront_outbreak_weapons.csv", "zm_levelcommon_weapons.csv"]}),
    ])


def load_maps(config_path=None):
    """Map list: the built-in defaults plus/overriding entries from a JSON config file (--maps-config or env
    BW_HANDOFF_MAPS_CONFIG). Config shape:
        {"maps": {"kino": {"title": "Kino der Toten", "bo3_name": "zm_theater", "kind": "radiant",
                           "map": "{BO3_PROJECT}/map_source/zm/zm_theater.map",
                           "export": "{EXPORT}/kino", "project": "{PROTO}/data/maps/imp_kino_lf.json",
                           "weapons_csv": ["zm_theater_weapons.csv", "zm_levelcommon_weapons.csv"]}}}
    Placeholders {EXPORT}, {BO3_PROJECT}, {PROTO}, {GW} are substituted. A config entry with the same key
    as a built-in replaces it; new keys are added. Returns an OrderedDict (defaults first)."""
    maps = _default_maps()
    path = config_path or os.environ.get("BW_HANDOFF_MAPS_CONFIG")
    if not path:
        return maps
    if not os.path.isfile(path):
        raise HandoffError("maps config not found: %s (set BW_HANDOFF_MAPS_CONFIG or --maps-config)" % path)
    with open(path, encoding="utf-8") as f:
        cfg = json.load(f)
    entries = cfg.get("maps", cfg) if isinstance(cfg, dict) else None
    if not isinstance(entries, dict):
        raise HandoffError('maps config %s: expected an object with a "maps" object' % path)
    subs = {"EXPORT": EXPORT, "BO3_PROJECT": BO3_PROJECT, "PROTO": PROTO, "GW": GW}
    for key, entry in entries.items():
        if not isinstance(entry, dict):
            raise HandoffError("maps config %s: map %r is not an object" % (path, key))
        maps[key] = _sub_placeholders(entry, subs)
    return maps


def collect_texture_paths(gwm, maps_dir, room_mats):
    """GrayWolf material table + the materials actually used per room -> (tex_path, missing).
    tex_path[(material, slot)] = existing file on disk; missing = [{"material", "slot", "path",
    "resolved"}] for every declared texture that is not on disk. (glb_rooms_bundle() used to report
    textures_missing: 0 / [] unconditionally.)"""
    tex_path, missing, seen = {}, [], set()
    for mname in sorted({m for ms in room_mats.values() for m in ms}):
        d = gwm.get(mname, {})
        for slot, k in (("colour", "albedo"), ("normal", "normal")):
            rel = (d.get(k) or {}).get("path")
            if not rel or os.path.basename(rel).startswith("$"):
                continue
            pth = os.path.normpath(os.path.join(maps_dir, rel))
            if os.path.isfile(pth):
                tex_path[(mname, slot)] = pth
            elif (mname, slot) not in seen:
                seen.add((mname, slot))
                missing.append({"material": mname, "slot": slot, "path": rel, "resolved": pth})
    return tex_path, missing


OUT_ROOT = DEFAULT_OUT_ROOT
EXPORT, BO3_PROJECT, BO3_TOOLS, LEGO_WORK = resolve_paths()
GW = os.path.join(EXPORT, r"giant\graywolf\bo3")
PY = sys.executable
BO3_BONE_LIMIT = 384
BO7_BONE_LIMIT = None            # UNKNOWN: BO7's bone limit has never been confirmed. Never guess a number.
BO7_BONE_LIMIT_LABEL = "UNKNOWN"
INTERACT_SLACK = 24.0          # validator: interact_origin may be at most this far outside the footprint
# glTF wrapper: data stays inches / Z up; this node shows it as metres / Y up in any glTF viewer
COD_TO_GLTF = [0.0254, 0, 0, 0, 0, 0, -0.0254, 0, 0, 0.0254, 0, 0, 0, 0, 0, 1]

MAPS = load_maps()

PERKS = {"specialty_armorvest": "Juggernog", "specialty_quickrevive": "Quick Revive",
         "specialty_fastreload": "Speed Cola", "specialty_doubletap2": "Double Tap Root Beer",
         "specialty_staminup": "Stamin-Up", "specialty_deadshot": "Deadshot Daiquiri",
         "specialty_additionalprimaryweapon": "Mule Kick", "specialty_widowswine": "Widow's Wine",
         "specialty_electriccherry": "Electric Cherry", "specialty_phdflopper": "PhD Flopper"}
# default use radius / footprint (local box, model faces +X) per role when the map has no trigger / model bounds
DEFAULT_RADIUS = {"perk_machine": 64, "mystery_box": 64, "pap": 64, "power": 64, "wallbuy": 64, "teleporter": 72,
                  "trap": 64, "gum_machine": 64, "door": 96, "window": 64}
DEFAULT_FOOT = {"perk_machine": ([-20, -24, 0], [20, 24, 96]), "mystery_box": ([-16, -48, 0], [16, 48, 40]),
                "pap": ([-24, -32, 0], [24, 32, 88]), "power": ([-8, -16, 0], [8, 16, 64]),
                "wallbuy": ([-4, -32, -16], [4, 32, 16]), "teleporter": ([-48, -48, 0], [48, 48, 16]),
                "trap": ([-8, -16, 0], [8, 16, 48]), "gum_machine": ([-20, -24, 0], [20, 24, 88]),
                "window": ([-8, -32, 0], [8, 32, 96])}
INTERACTABLE = ("perk_machine", "mystery_box", "pap", "power", "wallbuy", "teleporter", "trap", "gum_machine")
ROLES = ("spawn_player", "zombie_spawn", "window", "door", "perk_machine", "mystery_box", "pap", "power", "wallbuy",
         "teleporter", "trap", "ee_part", "light", "prop", "gum_machine", "zone", "other")
EE_RE = re.compile(r"(^|_)ee(_|$|\d)|easter|teddy|song|meteor|fly_trap|_egg|egg_|buildable|craft|_part(s)?($|_)|"
                   r"piece|relic|floaty", re.I)
TRAP_RE = re.compile(r"trap", re.I)
POWER_RE = re.compile(r"elec_switch|power_switch|use_power|power_lever|master_switch", re.I)
TELE_RE = re.compile(r"telepad|teleport|homepad|transport", re.I)


def log(*a):
    print(*a, flush=True)


def finite(v):
    return all(isinstance(x, (int, float)) and math.isfinite(x) for x in v)


def r3(v, nd=3):
    return [round(float(x), nd) for x in v]


def vec(s, n=3):
    if s is None:
        return None
    try:
        p = [float(t) for t in str(s).split()[:n]]
    except ValueError:
        return None
    return p if len(p) == n else None


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def rot_z(p, yaw):
    c, s = math.cos(math.radians(yaw)), math.sin(math.radians(yaw))
    return [p[0] * c - p[1] * s, p[0] * s + p[1] * c, p[2]]


def euler_matrix(angles):
    """Radiant angles (pitch yaw roll, degrees) -> 3x3 rotation (IW-engine convention: yaw about Z, pitch about Y,
    roll about X)"""
    p, y, r = [math.radians(a) for a in (angles or [0, 0, 0])]
    cy, sy, cp, sp, cr, sr = math.cos(y), math.sin(y), math.cos(p), math.sin(p), math.cos(r), math.sin(r)
    rz = np.array([[cy, -sy, 0], [sy, cy, 0], [0, 0, 1]])
    ry = np.array([[cp, 0, sp], [0, 1, 0], [-sp, 0, cp]])
    rx = np.array([[1, 0, 0], [0, cr, -sr], [0, sr, cr]])
    return rz @ ry @ rx


def euler_from_matrix(R):
    """3x3 rotation -> Radiant angles [pitch, yaw, roll] degrees, the inverse of euler_matrix()
    (R = Rz(yaw) @ Ry(pitch) @ Rx(roll)). Returns (angles, gimbal_locked): gimbal_locked is True when
    |pitch| is within 0.5 degrees of +/-90, where yaw/roll are not separately representable - the caller
    should warn and keep yaw with roll 0 rather than silently dropping the rotation."""
    R = np.asarray(R, dtype=float)
    sp = max(-1.0, min(1.0, -R[2, 0]))
    pitch = math.degrees(math.asin(sp))
    locked = abs(abs(pitch) - 90.0) < 0.5
    yaw = math.degrees(math.atan2(R[1, 0], R[0, 0]))
    roll = 0.0 if locked else math.degrees(math.atan2(R[2, 1], R[2, 2]))
    return [pitch, yaw, roll], locked


def world_aabb(lmins, lmaxs, origin, angles, scale=1.0):
    corners = np.array([[x, y, z] for x in (lmins[0], lmaxs[0]) for y in (lmins[1], lmaxs[1])
                        for z in (lmins[2], lmaxs[2])], dtype=float) * scale
    w = corners @ euler_matrix(angles).T + np.array(origin, dtype=float)
    return r3(w.min(axis=0), 2), r3(w.max(axis=0), 2)


def point_box_distance(p, mins, maxs):
    d = [max(mins[i] - p[i], 0.0, p[i] - maxs[i]) for i in range(3)]
    return math.sqrt(sum(x * x for x in d))


# ================================================================================================ Radiant .map
KV_RE = re.compile(r'^\s*"?([^"\s]+)"?\s+"(.*)"\s*$')
NUM_RE = re.compile(r"-?\d+(?:\.\d+)?(?:e[-+]?\d+)?", re.I)


def brush_bounds(planes):
    """planes = list of 3 points each -> (mins, maxs) of the convex brush, or None"""
    if len(planes) < 4:
        return None
    P = np.array(planes, dtype=float)                 # n x 3 x 3
    n = np.cross(P[:, 1] - P[:, 0], P[:, 2] - P[:, 0])
    ln = np.linalg.norm(n, axis=1)
    ok = ln > 1e-9
    P, n = P[ok], n[ok] / ln[ok][:, None]
    d = np.einsum("ij,ij->i", n, P[:, 0])
    centre = P.reshape(-1, 3).mean(axis=0)
    flip = (n @ centre - d) > 0                        # orient every normal away from the brush centre
    n[flip] *= -1
    d[flip] *= -1
    verts = []
    m = len(n)
    for i in range(m):
        for j in range(i + 1, m):
            for k in range(j + 1, m):
                A = np.array([n[i], n[j], n[k]])
                if abs(np.linalg.det(A)) < 1e-9:
                    continue
                v = np.linalg.solve(A, np.array([d[i], d[j], d[k]]))
                if np.all(n @ v - d <= 0.05):
                    verts.append(v)
    if not verts:
        pts = P.reshape(-1, 3)
        return r3(pts.min(axis=0), 2), r3(pts.max(axis=0), 2)
    V = np.array(verts)
    return r3(V.min(axis=0), 2), r3(V.max(axis=0), 2)


def parse_radiant(path):
    """-> list of entities: {"kv": {...}, "brushes": [(mins, maxs)], "index": n}"""
    ents, cur, depth, brush, patch_pts = [], None, 0, None, None
    with open(path, encoding="utf-8", errors="replace") as f:
        for line in f:
            s = line.strip()
            if not s or s.startswith("//"):
                continue
            if s == "{":
                depth += 1
                if depth == 1:
                    cur = {"kv": {}, "brushes": [], "index": len(ents)}
                elif depth == 2:
                    brush, patch_pts = [], []
                continue
            if s == "}":
                if depth == 2 and cur is not None:
                    b = brush_bounds(brush) if brush else None
                    if b is None and patch_pts:
                        a = np.array(patch_pts)
                        b = (r3(a.min(axis=0), 2), r3(a.max(axis=0), 2))
                    if b:
                        cur["brushes"].append(b)
                    brush = patch_pts = None
                elif depth == 1 and cur is not None:
                    ents.append(cur)
                    cur = None
                depth -= 1
                continue
            if depth == 1 and cur is not None:
                m = KV_RE.match(s)
                if m:
                    cur["kv"][m.group(1)] = m.group(2)
            elif depth == 2 and brush is not None and s.startswith("("):
                nums = re.findall(r"\(([^)]*)\)", s)
                if len(nums) >= 3:
                    try:
                        brush.append([[float(x) for x in g.split()[:3]] for g in nums[:3]])
                    except ValueError:
                        pass
            elif depth >= 3 and patch_pts is not None and s.startswith("v"):
                nums = NUM_RE.findall(s)
                if len(nums) >= 3:
                    patch_pts.append([float(x) for x in nums[:3]])
            elif depth >= 3 and patch_pts is not None and s.startswith("("):
                nums = NUM_RE.findall(s)
                if len(nums) >= 3:
                    patch_pts.append([float(x) for x in nums[:3]])
    return ents


def find_prefab(rel):
    rel = rel.replace("/", os.sep)
    for root in [os.path.join(BO3_PROJECT, "map_source")] + [os.path.join(b, "map_source") for b in BO3_TOOLS]:
        p = os.path.join(root, rel)
        if os.path.isfile(p):
            return p
    return None


def expand_prefabs(ents, depth=0, notes=None):
    """misc_prefab -> its own entities, moved by the prefab origin and rotated by its angles (one record per child,
    child["prefab"] = path). The misc_prefab itself stays in the table (role from its model path)."""
    out = []
    for e in ents:
        out.append(e)
        kv = e["kv"]
        if kv.get("classname") != "misc_prefab" or depth > 3:
            continue
        path = find_prefab(kv.get("model", ""))
        if not path:
            if notes is not None:
                notes.append("prefab not found: %s" % kv.get("model"))
            continue
        o = vec(kv.get("origin")) or [0, 0, 0]
        ang = vec(kv.get("angles")) or [0, 0, 0]
        R = euler_matrix(ang)
        kids = expand_prefabs(parse_radiant(path), depth + 1, notes)
        for k in kids:
            if k["kv"].get("classname") == "worldspawn":
                continue
            c = {"kv": dict(k["kv"]), "brushes": [], "index": e["index"], "prefab": kv.get("model"),
                 "prefab_parent": e["index"]}
            ko = vec(k["kv"].get("origin"))
            if ko is not None:
                c["kv"]["origin"] = " ".join("%g" % v for v in (R @ np.array(ko) + np.array(o)))
            ka = vec(k["kv"].get("angles")) or [0, 0, 0]
            # full euler composition: the parent's pitch/roll rotate the child too. (The old code only
            # added yaw when every pitch/roll was zero, so a pitched/rolled prefab silently left its
            # children with their unrotated angles even though their brushes WERE rotated.) The handoff
            # format carries [pitch, yaw, roll], so nothing is lost here; only a gimbal-locked
            # (|pitch| ~ 90 deg) child is ambiguous, and that is warned about, not dropped silently.
            composed, locked = euler_from_matrix(R @ euler_matrix(ka))
            # merge (claude-muse-b1): yaw in [0, 360) and rounded, so a pure-yaw prefab writes exactly what the
            # old "0 <yaw> 0" path wrote (no -90 for 270, no 1e-15 float noise)
            composed = [round(composed[0], 4) + 0.0, round(composed[1] % 360.0, 4) % 360.0 + 0.0,
                        round(composed[2], 4) + 0.0]
            c["kv"]["angles"] = " ".join("%g" % v for v in composed)
            if locked and notes is not None:
                notes.append("prefab %s: child %s angles near gimbal lock (pitch %.1f); roll not "
                             "representable, yaw kept, roll set to 0"
                             % (kv.get("model"), k["kv"].get("classname"), composed[0]))
            for mn, mx in k["brushes"]:
                c["brushes"].append(world_aabb(mn, mx, o, ang))
            out.append(c)
    return out


def parse_map_ents(path):
    with open(path, encoding="utf-8", errors="replace") as f:
        t = f.read()
    ents = []
    for i, b in enumerate(re.findall(r"\{([^{}]*)\}", t)):
        ents.append({"kv": dict(re.findall(r'"([^"]+)" "([^"]*)"', b)), "brushes": [], "index": i})
    return ents


# ================================================================================================ GLB (GrayWolf)
class Glb:
    def __init__(self, path):
        with open(path, "rb") as f:
            magic, ver, size = struct.unpack("<4sII", f.read(12))
            if magic != b"glTF" or ver != 2:
                raise ValueError("not a glTF 2 GLB: %s" % path)
            jl, jt = struct.unpack("<I4s", f.read(8))
            self.doc = json.loads(f.read(jl))
            bl, bt = struct.unpack("<I4s", f.read(8))
            self.bin = f.read(bl)
        self.path = path

    def accessor(self, i):
        a = self.doc["accessors"][i]
        bv = self.doc["bufferViews"][a["bufferView"]]
        comps = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4, "MAT4": 16}[a["type"]]
        dt = {5126: np.float32, 5125: np.uint32, 5123: np.uint16, 5121: np.uint8, 5122: np.int16,
              5120: np.int8}[a["componentType"]]
        off = bv.get("byteOffset", 0) + a.get("byteOffset", 0)
        stride = bv.get("byteStride", 0)
        isz = np.dtype(dt).itemsize
        if stride and stride != comps * isz:
            raw = np.frombuffer(self.bin, dtype=np.uint8, count=stride * a["count"], offset=off)
            arr = np.lib.stride_tricks.as_strided(raw, (a["count"], comps * isz), (stride, 1)).copy()
            arr = arr.view(dt).reshape(a["count"], comps)
        else:
            arr = np.frombuffer(self.bin, dtype=dt, count=a["count"] * comps, offset=off).reshape(a["count"], comps)
        if a.get("normalized") and dt != np.float32:
            arr = arr.astype(np.float32) / np.iinfo(dt).max
        return arr

    def mesh_bounds(self, mi):
        lo, hi = [1e30] * 3, [-1e30] * 3
        for p in self.doc["meshes"][mi]["primitives"]:
            a = self.doc["accessors"][p["attributes"]["POSITION"]]
            lo = [min(x, y) for x, y in zip(lo, a["min"])]
            hi = [max(x, y) for x, y in zip(hi, a["max"])]
        return lo, hi

    def mesh_tris(self, mi):
        n = 0
        for p in self.doc["meshes"][mi]["primitives"]:
            if "indices" in p:
                n += self.doc["accessors"][p["indices"]]["count"] // 3
            else:
                n += self.doc["accessors"][p["attributes"]["POSITION"]]["count"] // 3
        return n

    def world_nodes(self):
        """(node index, node, 4x4 world matrix in the GAME frame) - the root cod_to_gltf node is skipped"""
        nodes = self.doc["nodes"]
        roots = self.doc["scenes"][self.doc.get("scene", 0)]["nodes"]

        def local(n):
            if "matrix" in n:
                return np.array(n["matrix"], dtype=float).reshape(4, 4).T
            M = np.eye(4)
            t, r, s = n.get("translation", [0, 0, 0]), n.get("rotation", [0, 0, 0, 1]), n.get("scale", [1, 1, 1])
            x, y, z, w = r
            R = np.array([[1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
                          [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
                          [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)]])
            M[:3, :3] = R * np.array(s)
            M[:3, 3] = t
            return M
        stack = []
        for r in roots:
            n = nodes[r]
            if n.get("name") == "cod_to_gltf":
                stack += [(c, np.eye(4)) for c in n.get("children", [])]
            else:
                stack.append((r, np.eye(4)))
        while stack:
            i, parent = stack.pop()
            n = nodes[i]
            M = parent @ local(n)
            yield i, n, M
            for c in n.get("children", []):
                stack.append((c, M))


# ================================================================================================ geometry
def project_rooms_source_frame(project_path):
    """the Map Maker project's streaming rooms, moved back to the BO3 source frame (undo level offsets + level fit)"""
    import visual_bundle as VB
    with open(project_path, encoding="utf-8") as f:
        proj = json.load(f)
    boxes, _ = VB.room_boxes(proj, VB.level_offsets(proj))
    meta = {r["id"]: r for r in proj["rooms"]}
    rooms = []
    for b in boxes:
        r = meta[b["id"]]
        rooms.append({"id": b["id"], "name": r.get("name", b["id"]), "zone": r.get("zone", ""), "level": 0,
                      "bounds": {"x0": b["x0"], "y0": b["y0"], "x1": b["x1"], "y1": b["y1"],
                                 "floor_z": b["floor"], "ceiling_z": b["ceil"]}})
    return proj, rooms


def export_rooms(cfg):
    """BO3 zone rooms from the map export (room.json per room, Radiant frame)"""
    rooms = []
    rd = os.path.join(cfg["export"], "rooms")
    for rid in sorted(os.listdir(rd)):
        p = os.path.join(rd, rid, "room.json")
        if not os.path.isfile(p):
            continue
        with open(p, encoding="utf-8") as f:
            d = json.load(f)
        b = d.get("bounds")
        if not b:
            continue
        rooms.append({"id": rid, "name": d.get("display_name") or rid, "zone": d.get("zone", ""), "level": 0,
                      "bounds": {"x0": b["x0"], "y0": b["y0"], "x1": b["x1"], "y1": b["y1"],
                                 "floor_z": b.get("floor_z", 0), "ceiling_z": b.get("ceiling_z", b.get("floor_z", 0) + 256)}})
    return rooms


def write_std_project(work, key, cfg, rooms, area=None):
    proj = {"format": "blackwing_map_project", "version": 1, "map": "std_" + key, "title": cfg["title"],
            "bo7map": "", "anchor_bo3": [0.0, 0.0, 0.0], "anchor_bo7": [0.0, 0.0, 0.0], "yaw": 0,
            "anchor_note": "handoff_standard: identity frame (BO3 source world)", "rooms": rooms,
            "import": ({"area": area} if area else {})}
    p = os.path.join(work, "std_project_%s.json" % key)
    with open(p, "w", encoding="utf-8") as f:
        json.dump(proj, f, indent=1)
    return p


def write_gltf_arrays(prims, gltf_path, room_id):
    """prims = [(material name, pos Nx3, nrm Nx3 or None, uv Nx2 (glTF v-down) or None, idx Mx3,
    {"colour": tex file name or None, "normal": ..., "hidden": True = solid but never drawn})] -> .gltf + .bin. Vertex data = game frame (inches, Z up); the
    scene's single root node "cod_to_gltf" maps it to metres / Y up for viewers. Textures: ../../textures/<name>."""
    buf = bytearray()
    views, accessors, gprims, materials, images, textures = [], [], [], [], [], []
    img_index = {}

    def add_acc(arr, ctype, typ, target, minmax=False):
        while len(buf) % 4:
            buf.append(0)
        b = np.ascontiguousarray(arr).tobytes()
        views.append({"buffer": 0, "byteOffset": len(buf), "byteLength": len(b), "target": target})
        buf.extend(b)
        a = {"bufferView": len(views) - 1, "componentType": ctype, "count": int(arr.shape[0]), "type": typ}
        if minmax:
            a["min"] = [float(x) for x in arr.min(axis=0)]
            a["max"] = [float(x) for x in arr.max(axis=0)]
        accessors.append(a)
        return len(accessors) - 1

    def tex(name):
        if not name:
            return None
        rel = "../../textures/" + name
        if rel not in img_index:
            images.append({"uri": rel.replace(" ", "%20"), "name": name})
            textures.append({"source": len(images) - 1, "sampler": 0})
            img_index[rel] = len(textures) - 1
        return img_index[rel]

    tri_total = 0
    lo, hi = np.full(3, 1e30), np.full(3, -1e30)
    for mname, pos, nrm, uv, idx, tx in prims:
        if not len(idx):
            continue
        lo, hi = np.minimum(lo, pos.min(axis=0)), np.maximum(hi, pos.max(axis=0))
        attrs = {"POSITION": add_acc(pos.astype(np.float32), 5126, "VEC3", 34962, True)}
        if nrm is not None:
            attrs["NORMAL"] = add_acc(nrm.astype(np.float32), 5126, "VEC3", 34962)
        if uv is not None:
            attrs["TEXCOORD_0"] = add_acc(uv.astype(np.float32), 5126, "VEC2", 34962)
        idt, ct = (np.uint16, 5123) if len(pos) < 65535 else (np.uint32, 5125)
        iacc = add_acc(idx.astype(idt).reshape(-1, 1), ct, "SCALAR", 34963)
        mat = {"name": mname, "doubleSided": True,
               "pbrMetallicRoughness": {"baseColorFactor": [1, 1, 1, 1], "metallicFactor": 0.0, "roughnessFactor": 0.9}}
        if tx.get("hidden"):
            mat["pbrMetallicRoughness"]["baseColorFactor"] = [1, 1, 1, 0]
            mat.update(alphaMode="BLEND", extras={"bw_collision": True})
        ci, ni = tex(tx.get("colour")), tex(tx.get("normal"))
        if ci is not None:
            mat["pbrMetallicRoughness"]["baseColorTexture"] = {"index": ci}
        if ni is not None:
            mat["normalTexture"] = {"index": ni}
        materials.append(mat)
        gprims.append({"attributes": attrs, "indices": iacc, "material": len(materials) - 1, "mode": 4})
        tri_total += len(idx)
    binname = os.path.splitext(os.path.basename(gltf_path))[0] + ".bin"
    doc = {"asset": {"version": "2.0", "generator": "blackwing handoff_standard.py " + SCHEMA_VERSION},
           "extras": {"units": "inches", "up": "z", "frame": "BO3 source world",
                      "note": "mesh data is game units; node cod_to_gltf converts to glTF metres / Y up"},
           "scene": 0, "scenes": [{"nodes": [0]}],
           "nodes": [{"name": "cod_to_gltf", "matrix": COD_TO_GLTF, "children": [1]}, {"name": room_id, "mesh": 0}],
           "meshes": [{"name": room_id, "primitives": gprims}],
           "materials": materials, "buffers": [{"uri": binname, "byteLength": len(buf)}],
           "bufferViews": views, "accessors": accessors}
    if not gprims:
        doc["nodes"] = [{"name": "cod_to_gltf", "matrix": COD_TO_GLTF}]
        doc["meshes"] = []
    if images:
        doc["images"], doc["textures"] = images, textures
        doc["samplers"] = [{"wrapS": 10497, "wrapT": 10497}]
    with open(os.path.join(os.path.dirname(gltf_path), binname), "wb") as f:
        f.write(bytes(buf))
    with open(gltf_path, "w", encoding="utf-8") as f:
        json.dump(doc, f)
    return {"triangles": tri_total, "materials": len(materials),
            "bounds": {"mins": r3(lo, 2), "maxs": r3(hi, 2)} if tri_total else None}


def obj_to_gltf(obj_path, mtl_db, gltf_path, room_id):
    """one visual_bundle room OBJ (+ its MTL) -> glTF via write_gltf_arrays"""
    import visual_bundle as VB
    V, T, N, F, _libs = VB.read_obj(obj_path, "in", "z", log=lambda *a: None)
    V = np.array(V, dtype=np.float64) if V else np.zeros((0, 3))
    T = np.array(T, dtype=np.float64) if T else np.zeros((0, 2))
    N = np.array(N, dtype=np.float64) if N else np.zeros((0, 3))
    by_mat = collections.OrderedDict()
    for _o, m, tri in F:
        by_mat.setdefault(m or "default", []).append(tri)
    prims = []
    for mname, tris in by_mat.items():
        key = np.array(tris, dtype=np.int64).reshape(-1, 3)
        uniq, inv = np.unique(key, axis=0, return_inverse=True)
        pos = V[uniq[:, 0]]
        nrm = uv = None
        if len(N) and (uniq[:, 2] >= 0).all():
            nrm = N[uniq[:, 2]]
            ln = np.linalg.norm(nrm, axis=1)
            ln[ln == 0] = 1
            nrm = nrm / ln[:, None]
        if len(T) and (uniq[:, 1] >= 0).all():
            uv = T[uniq[:, 1]].copy()
            uv[:, 1] = 1.0 - uv[:, 1]                      # OBJ v up -> glTF v down
        maps = (mtl_db.get(mname) or {}).get("maps", {})
        nm = maps.get("map_bump") or maps.get("bump") or maps.get("norm")
        tx = {"colour": os.path.basename(maps["map_kd"]) if maps.get("map_kd") else None,
              "normal": os.path.basename(nm) if nm else None}
        prims.append((mname, pos, nrm, uv, inv.reshape(-1, 3), tx))
    return write_gltf_arrays(prims, gltf_path, room_id)


def assign_rooms(cen, boxes):
    """vectorized visual_bundle.assign: the box (xy +-16) holding the centre whose floor is the highest one at or
    below z + 48, else the box with the nearest floor; -1 = no box"""
    n = len(cen)
    best = np.full(n, -1, dtype=np.int64)
    best_floor = np.full(n, -1e30)
    near = np.full(n, -1, dtype=np.int64)
    near_d = np.full(n, 1e30)
    for i, b in enumerate(boxes):
        inb = (cen[:, 0] >= b["x0"] - 16) & (cen[:, 0] <= b["x1"] + 16) & (cen[:, 1] >= b["y0"] - 16) & \
              (cen[:, 1] <= b["y1"] + 16)
        if not inb.any():
            continue
        below = inb & (b["floor"] <= cen[:, 2] + 48) & (b["floor"] > best_floor)
        best[below] = i
        best_floor[below] = b["floor"]
        d = np.abs(b["floor"] - cen[:, 2])
        nb = inb & (d < near_d)
        near[nb] = i
        near_d[nb] = d[nb]
    return np.where(best >= 0, best, near)


def glb_rooms_bundle(cfg, rooms, area, geo):
    """GrayWolf map GLB -> geometry folder in the blackwing_visual_bundle v1 layout (rooms/<room>/<room>.obj/.mtl/
    .gltf/.bin, textures/, manifest.json), split with the same room rule as tools/visual_bundle.py. Written directly
    with numpy: the flattened Giant has ~18M triangles, too many for visual_bundle's pure-Python OBJ reader."""
    import visual_bundle as VB
    g = Glb(cfg["glb"])
    doc = g.doc
    boxes = [{"x0": r["bounds"]["x0"], "y0": r["bounds"]["y0"], "x1": r["bounds"]["x1"], "y1": r["bounds"]["y1"],
              "floor": r["bounds"]["floor_z"]} for r in rooms]
    ids = [r["id"] for r in rooms] + ["_outside"]
    with open(cfg["materials"], encoding="utf-8") as f:
        gwm = {m["name"]: m for m in json.load(f).get("materials", [])}
    maps_dir = os.path.dirname(cfg["glb"])
    mats = doc.get("materials", [])
    # pass 1 streams every kept triangle to one raw file per room (bounded memory: the flattened Giant is ~18M
    # triangles); pass 2 reads one room at a time. Record = int32 material, int32 count, then f32 P(n,3,3) N(n,3,3)
    # UV(n,3,2).
    split = os.path.join(os.path.dirname(geo), "_split_tmp")
    if os.path.isdir(split):
        shutil.rmtree(split)
    os.makedirs(split)
    handles = {}
    mat_ids = {}
    room_mats = collections.defaultdict(set)
    objects = collections.defaultdict(collections.Counter)
    dropped = 0
    t0 = time.time()
    for ni, n, M in g.world_nodes():
        if "mesh" not in n:
            continue
        name = n.get("name", "node%d" % ni)
        if name.startswith("sky") or "shadowcaster" in name:
            continue
        R3 = M[:3, :3]
        det = np.linalg.det(R3)
        NM = np.linalg.inv(R3).T if abs(det) > 1e-12 else R3
        mesh = doc["meshes"][n["mesh"]]
        oname = mesh.get("name", name)
        for p in mesh["primitives"]:
            if p.get("mode", 4) != 4:
                continue
            pos = g.accessor(p["attributes"]["POSITION"]).astype(np.float64) @ R3.T + M[:3, 3]
            idx = (g.accessor(p["indices"]).reshape(-1, 3).astype(np.int64) if "indices" in p
                   else np.arange(len(pos)).reshape(-1, 3))
            if det < 0:
                idx = idx[:, [0, 2, 1]]
            cen = pos[idx].mean(axis=1)
            if area:
                ins = (cen[:, 0] >= area[0]) & (cen[:, 0] <= area[2]) & (cen[:, 1] >= area[1]) & (cen[:, 1] <= area[3])
                dropped += int((~ins).sum())
                if not ins.any():
                    continue
                idx, cen = idx[ins], cen[ins]
            tri = pos[idx]
            rid = assign_rooms(cen, boxes)
            rid[rid < 0] = len(rooms)
            if "NORMAL" in p["attributes"]:
                nr = g.accessor(p["attributes"]["NORMAL"]).astype(np.float64) @ NM.T
                ln = np.linalg.norm(nr, axis=1)
                ln[ln == 0] = 1
                nt = (nr / ln[:, None])[idx]
            else:
                fn = np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0])
                ln = np.linalg.norm(fn, axis=1)
                ln[ln == 0] = 1
                nt = np.repeat((fn / ln[:, None])[:, None, :], 3, axis=1)
            ut = g.accessor(p["attributes"]["TEXCOORD_0"])[idx] if "TEXCOORD_0" in p["attributes"] else \
                np.zeros((len(idx), 3, 2), dtype=np.float32)
            mi = p.get("material")
            mname = mats[mi]["name"] if mi is not None and mi < len(mats) else "default"
            mid = mat_ids.setdefault(mname, len(mat_ids))
            for r in np.unique(rid):
                sel = rid == r
                rn = ids[r]
                fh = handles.get(rn)
                if fh is None:
                    fh = handles[rn] = open(os.path.join(split, rn + ".raw"), "wb")
                fh.write(struct.pack("<ii", mid, int(sel.sum())))
                fh.write(tri[sel].astype(np.float32).tobytes())
                fh.write(nt[sel].astype(np.float32).tobytes())
                fh.write(ut[sel].astype(np.float32).tobytes())
                room_mats[rn].add(mname)
                objects[rn][oname] += int(sel.sum())
    for fh in handles.values():
        fh.close()
    mat_names = {v: k for k, v in mat_ids.items()}
    log("  GLB read + room split: %.0f s, %d rooms with geometry, %d triangles dropped outside the area"
        % (time.time() - t0, len(handles), dropped))
    del g, doc
    tex_path, textures_missing = collect_texture_paths(gwm, maps_dir, room_mats)
    if textures_missing:
        log("  WARNING: %d declared room textures missing on disk (first: %s)"
            % (len(textures_missing), ", ".join("%s/%s" % (m["material"], m["slot"])
                                                for m in textures_missing[:5])))
    aliases = VB.texture_aliases(set(tex_path.values()))
    if os.path.isdir(geo):
        shutil.rmtree(geo)
    os.makedirs(os.path.join(geo, "textures"))
    for pth, al in aliases.items():
        shutil.copy2(pth, os.path.join(geo, "textures", al))
    meta = {r["id"]: r for r in rooms}
    man_rooms = []
    for rid in sorted(handles, key=lambda k: (k == "_outside", k)):
        bym = collections.defaultdict(list)
        with open(os.path.join(split, rid + ".raw"), "rb") as fr:
            while True:
                h = fr.read(8)
                if len(h) < 8:
                    break
                mid, cnt = struct.unpack("<ii", h)
                P = np.frombuffer(fr.read(cnt * 36), dtype=np.float32)
                N = np.frombuffer(fr.read(cnt * 36), dtype=np.float32)
                U = np.frombuffer(fr.read(cnt * 24), dtype=np.float32)
                bym[mat_names[mid]].append((P, N, U))
        os.remove(os.path.join(split, rid + ".raw"))
        rd = os.path.join(geo, "rooms", rid)
        os.makedirs(rd)
        prims, mlist = [], []
        nv = ntri = 0
        lo, hi = np.full(3, 1e30), np.full(3, -1e30)
        with open(os.path.join(rd, rid + ".obj"), "w", encoding="utf-8", newline="\n") as fo, \
                open(os.path.join(rd, rid + ".mtl"), "w", encoding="utf-8", newline="\n") as fm:
            fo.write("# handoff_standard room %s - GrayWolf %s, BO3 source world, inches, Z up\nmtllib %s.mtl\n"
                     % (rid, os.path.basename(cfg["glb"]), rid))
            for mname in sorted(bym):
                parts = bym.pop(mname)
                P = np.concatenate([x[0] for x in parts]).reshape(-1, 3)
                N = np.concatenate([x[1] for x in parts]).reshape(-1, 3)
                U = np.concatenate([x[2] for x in parts]).reshape(-1, 2)
                del parts
                rows = np.ascontiguousarray(np.hstack([np.round(P, 3), np.round(N, 4), np.round(U, 5)]).astype(np.float32))
                uniq, inv = np.unique(rows.view(np.dtype((np.void, rows.dtype.itemsize * 8))).ravel(),
                                      return_inverse=True)
                U8 = np.frombuffer(uniq.tobytes(), dtype=np.float32).reshape(-1, 8)
                pos, nrm, uv = U8[:, :3], U8[:, 3:6], U8[:, 6:8]
                idx = inv.reshape(-1, 3)
                lo, hi = np.minimum(lo, pos.min(axis=0)), np.maximum(hi, pos.max(axis=0))
                col, nor = tex_path.get((mname, "colour")), tex_path.get((mname, "normal"))
                tx = {"colour": aliases.get(col), "normal": aliases.get(nor)}
                prims.append((mname, pos, nrm, uv, idx, tx))
                fo.write("o %s\nusemtl %s\n" % (mname, mname))
                np.savetxt(fo, pos, fmt="v %.3f %.3f %.3f")
                np.savetxt(fo, np.column_stack([uv[:, 0], 1.0 - uv[:, 1]]), fmt="vt %.5f %.5f")
                np.savetxt(fo, nrm, fmt="vn %.4f %.4f %.4f")
                fi = idx + 1 + nv
                np.savetxt(fo, np.repeat(fi, 3, axis=1), fmt="f %d/%d/%d %d/%d/%d %d/%d/%d")
                nv += len(pos)
                ntri += len(idx)
                fm.write("newmtl %s\nKd 1.0 1.0 1.0\nKs 0.1 0.1 0.1\nd 1.0\nillum 2\n" % mname)
                if tx["colour"]:
                    fm.write("map_Kd ../../textures/%s\n" % tx["colour"])
                if tx["normal"]:
                    fm.write("map_Bump ../../textures/%s\n" % tx["normal"])
                d = gwm.get(mname, {})
                fm.write("# graywolf techset %s alpha %s normal_encoding %s\n\n"
                         % (d.get("techset"), d.get("alpha"), (d.get("normal") or {}).get("encoding")))
                mlist.append({"name": mname, "textures": {k: v for k, v in (("map_kd", tx["colour"]),
                                                                              ("map_bump", tx["normal"])) if v},
                              "colour_map": tx["colour"], "normal_map": tx["normal"], "notes": []})
        write_gltf_arrays(prims, os.path.join(rd, rid + ".gltf"), rid)
        del prims
        r = meta.get(rid, {})
        man_rooms.append({
            "room": rid, "name": r.get("name", "outside the rooms"), "level": 0, "zone": r.get("zone", ""),
            "transform": {"from": "source frame", "level_offset": [0, 0, 0], "anchor_bo3": [0, 0, 0],
                          "anchor_bo7": [0, 0, 0], "yaw": 0.0, "bo7_translate": [0, 0, 0], "baked": True,
                          "snap_note": "identity: handoff_standard keeps the BO3 source frame"},
            "room_bounds_project": r.get("bounds"),
            "mesh": {"format": "obj", "file": "rooms/%s/%s.obj" % (rid, rid), "mtl": "rooms/%s/%s.mtl" % (rid, rid),
                     "gltf": "rooms/%s/%s.gltf" % (rid, rid), "bin": "rooms/%s/%s.bin" % (rid, rid)},
            "lods": [], "materials": mlist, "verts": nv, "uvs": nv, "normals": nv, "triangles": ntri,
            "bounds_bo7": {"lo": r3(lo, 1), "hi": r3(hi, 1)}, "objects": len(objects[rid]),
            "top_objects": objects[rid].most_common(12)})
        log("  %-10s %8d tris %3d materials" % (rid, ntri, len(mlist)))
    man = {"format": "blackwing_visual_bundle", "version": 1, "made": time.strftime("%Y-%m-%d %H:%M"),
           "made_by": "tools/handoff_standard.py (visual_bundle v1 layout, written directly from the GrayWolf GLB)",
           "project": "std_giant", "title": cfg["title"], "host": "", "source_mesh": cfg["glb"],
           "source_units": "in", "source_up": "z", "source_scale": 1.0, "source_mirror_y": False,
           "frame": {"space": "BO3 source world", "units": "inches", "up": "z", "handedness": "right",
                     "uv": "OBJ convention (v = 0 at the bottom); glTF files use v down"},
           "anchor_bo3": [0, 0, 0], "anchor_bo7": [0, 0, 0], "yaw": 0, "level_offsets": {"0": [0, 0, 0]},
           "runtime": "reference_only_not_loaded_by_bo7",
           "totals": {"rooms": len(man_rooms), "triangles": sum(r["triangles"] for r in man_rooms),
                      "verts": sum(r["verts"] for r in man_rooms), "dropped_outside_area": dropped,
                      "textures": len(aliases), "textures_missing": len(textures_missing)},
           "textures": sorted(aliases.values()), "textures_missing": textures_missing, "rooms": man_rooms}
    shutil.rmtree(split, ignore_errors=True)
    with open(os.path.join(geo, "manifest.json"), "w", encoding="utf-8", newline="\n") as f:
        json.dump(man, f, indent=1)
    return man


def build_geometry(key, cfg, out, work, bw_models=False):
    import visual_bundle as VB
    geo = os.path.join(out, "geometry")
    t0 = time.time()
    if cfg["kind"] == "graywolf":
        _proj, rooms = project_rooms_source_frame(cfg["project"])
        area = None
        if os.path.isfile(cfg.get("markers", "")):
            with open(cfg["markers"], encoding="utf-8") as f:
                area = json.load(f).get("area")
        log("geometry: GrayWolf GLB -> %d rooms (numpy, visual_bundle v1 layout), area %s" % (len(rooms), area))
        man = glb_rooms_bundle(cfg, rooms, area, geo)
    else:
        rooms = export_rooms(cfg)
        name = os.path.basename(cfg["export"])
        src = os.path.join(cfg["export"], "whole_map", name + ".obj")
        sp = write_std_project(work, key, cfg, rooms, None)
        log("geometry: visual_bundle.py export (%d rooms) from %s" % (len(rooms), src))
        r = subprocess.run([PY, "-I", os.path.join(HERE, "visual_bundle.py"), "export", sp, "--source", src, "--out", geo],
                           capture_output=True, text=True, encoding="utf-8", errors="replace")
        if r.returncode:
            raise SystemExit("visual_bundle.py failed: " + (r.stderr or r.stdout)[-3000:])
        log("  " + (r.stdout.strip().splitlines() or ["?"])[-1])
        with open(os.path.join(geo, "manifest.json"), encoding="utf-8") as f:
            man = json.load(f)
        for room in man["rooms"]:
            rid = room["room"]
            objp = os.path.join(geo, room["mesh"]["file"])
            mtl_db = VB.read_mtl(os.path.join(geo, room["mesh"]["mtl"]))
            obj_to_gltf(objp, mtl_db, os.path.join(os.path.dirname(objp), rid + ".gltf"), rid)
            room["mesh"]["gltf"] = "rooms/%s/%s.gltf" % (rid, rid)
            room["mesh"]["bin"] = "rooms/%s/%s.bin" % (rid, rid)
    room_meta = {x["id"]: x for x in rooms}
    rows = []
    for room in man["rooms"]:
        rid = room["room"]
        rows.append({"room": rid, "name": room.get("name"), "zone": room.get("zone") or room_meta.get(rid, {}).get("zone", ""),
                     "triangles": room["triangles"], "verts": room["verts"], "materials": len(room["materials"]),
                     "bounds": {"mins": room["bounds_bo7"]["lo"], "maxs": room["bounds_bo7"]["hi"]} if room.get("bounds_bo7") else None,
                     "room_box": room_meta.get(rid, {}).get("bounds"),
                     "obj": "geometry/" + room["mesh"]["file"], "mtl": "geometry/" + room["mesh"]["mtl"],
                     "gltf": "geometry/" + room["mesh"]["gltf"], "bin": "geometry/" + room["mesh"]["bin"]})
    man["handoff_standard"] = {"frame": "BO3 source world (identity anchors: bounds_bo7 = source frame here)",
                               "gltf": "rooms/<room>/<room>.gltf + .bin, root node cod_to_gltf"}
    with open(os.path.join(geo, "manifest.json"), "w", encoding="utf-8") as f:
        json.dump(man, f, indent=1)
    if bw_models:
        log("geometry: model_convert.py convert (bw_models, no .cast) ...")
        r = subprocess.run([PY, "-I", os.path.join(HERE, "model_convert.py"), "convert", geo, "--no-cast"],
                           capture_output=True, text=True, encoding="utf-8", errors="replace")
        log("  " + ((r.stdout or r.stderr).strip().splitlines() or ["?"])[-1])
    log("geometry: %d rooms, %d triangles, %d textures (%.0f s)" % (len(rows), man["totals"]["triangles"],
                                                                   man["totals"]["textures"], time.time() - t0))
    return {"rooms": rows, "totals": man["totals"], "textures": man["textures"],
            "textures_missing": man.get("textures_missing", [])}


# ================================================================================================ models
def obj_stats(path):
    """quick OBJ scan: bounds, triangles, materials, mtllib"""
    lo, hi = [1e30] * 3, [-1e30] * 3
    tris, mats, libs = 0, set(), []
    with open(path, encoding="utf-8", errors="replace") as f:
        for line in f:
            if line.startswith("v "):
                p = line.split()
                for k in range(3):
                    v = float(p[k + 1])
                    lo[k] = min(lo[k], v)
                    hi[k] = max(hi[k], v)
            elif line.startswith("f "):
                tris += max(0, len(line.split()) - 3)
            elif line.startswith("usemtl"):
                mats.add(line[6:].strip())
            elif line.startswith("mtllib"):
                libs.append(line[6:].strip())
    if tris == 0:
        return None
    return {"mins": r3(lo, 2), "maxs": r3(hi, 2), "triangles": tris, "materials": sorted(mats), "mtllibs": libs}


def model_sources(cfg):
    """model name -> source file candidates (exported OBJ in the map export first)"""
    out = {}
    if cfg["kind"] == "radiant":
        md = os.path.join(cfg["export"], "models")
        if os.path.isdir(md):
            for fn in os.listdir(md):
                if fn.lower().endswith(".obj"):
                    out[fn[:-4]] = os.path.join(md, fn)
    return out


def xmodel_export_stats(path):
    """quick scan of a CoD text model export: bounds (OFFSET lines), triangles (TRI lines), materials"""
    lo, hi = [1e30] * 3, [-1e30] * 3
    tris, mats, in_faces = 0, [], False
    with open(path, encoding="utf-8", errors="replace") as f:
        for line in f:
            s = line.strip()
            if not s:
                continue
            k = s.split(None, 1)[0].upper()
            if k == "NUMFACES":
                in_faces = True
            elif k == "OFFSET" and not in_faces:
                xyz = [float(c) for c in re.split(r"[,\s]+", s.split(None, 1)[1].strip()) if c][:3]
                for i in range(3):
                    lo[i] = min(lo[i], xyz[i])
                    hi[i] = max(hi[i], xyz[i])
            elif k in ("TRI", "TRI16"):
                tris += 1
            elif k == "MATERIAL":
                m = re.match(r'MATERIAL\s+\d+\s+"([^"]*)"', s, re.I)
                if m:
                    mats.append(m.group(1))
    if lo[0] > hi[0]:
        return None
    return {"mins": r3(lo, 2), "maxs": r3(hi, 2), "triangles": tris, "materials": sorted(set(mats))}


_XME = {}


def xmodel_export_index():
    if not _XME:
        for root in (os.path.join(BO3_PROJECT, "model_export"),):
            for dp, _d, fs in os.walk(root):
                for fn in fs:
                    if fn.lower().endswith(".xmodel_export"):
                        _XME.setdefault(fn[:-len(".xmodel_export")].lower(), os.path.join(dp, fn))
        _XME.setdefault("", "")
    return _XME


class ModelDb:
    def __init__(self, cfg, glb=None):
        self.cfg = cfg
        self.glb = glb
        self.src = model_sources(cfg)
        self.cache = {}
        self.glb_mesh = {}
        if glb is not None:
            for i, m in enumerate(glb.doc["meshes"]):
                self.glb_mesh.setdefault(m.get("name", ""), i)

    def info(self, name):
        if not name:
            return None
        if name in self.cache:
            return self.cache[name]
        rec = None
        if name in self.src:
            st = obj_stats(self.src[name])
            if st:
                rec = {"source": self.src[name], "source_kind": "map_export_obj", **st}
        if rec is None and self.glb is not None and name in self.glb_mesh:
            mi = self.glb_mesh[name]
            lo, hi = self.glb.mesh_bounds(mi)
            mats = sorted({self.glb.doc["materials"][p["material"]]["name"] for p in self.glb.doc["meshes"][mi]["primitives"]
                           if p.get("material") is not None})
            rec = {"source": "%s#mesh%d" % (self.glb.path, mi), "source_kind": "graywolf_glb_mesh",
                   "mins": r3(lo, 2), "maxs": r3(hi, 2), "triangles": self.glb.mesh_tris(mi), "materials": mats}
            gwd = os.path.join(GW, "models", name)
            if os.path.isdir(gwd):
                rec["graywolf_model_dir"] = gwd
        if rec is None:
            xp = xmodel_export_index().get(name.lower())
            if xp:
                st = xmodel_export_stats(xp)
                if st:
                    rec = {"source": xp, "source_kind": "bo3_xmodel_export", **st}
        self.cache[name] = rec
        return rec


# ================================================================================================ entities
def weapon_costs(cfg):
    costs = {}
    roots = [os.path.join(BO3_PROJECT, r"gamedata\weapons\zm")] + \
            [os.path.join(b, r"share\raw\gamedata\weapons\zm") for b in BO3_TOOLS]
    for fn in reversed(cfg.get("weapons_csv", [])):          # later (more specific) tables win
        for root in roots:
            p = os.path.join(root, fn)
            if os.path.isfile(p):
                import csv
                with open(p, encoding="utf-8", errors="replace") as f:
                    for row in csv.DictReader(f):
                        try:
                            costs[row["weapon_name"]] = int(float(row.get("cost") or 0))
                        except (ValueError, KeyError):
                            pass
                break
    return costs


def classify(kv, prefab=None):
    """-> (role, subtype, extra dict)"""
    cn = kv.get("classname", "")
    tn = kv.get("targetname", "")
    sn = kv.get("script_noteworthy", "")
    model = kv.get("model", "")
    blob = " ".join((tn, sn, kv.get("script_string", ""), model, kv.get("target", "")))
    if cn == "info_player_start":
        return "spawn_player", "player_start", {}
    if tn == "initial_spawn_points" or sn == "initial_spawn":
        return "spawn_player", "initial", {}
    if tn == "player_respawn_point":
        return "spawn_player", "respawn", {"zone": sn}
    if cn.startswith("actor_spawner"):
        return "zombie_spawn", "spawner_template", {"ai": cn[len("actor_spawner_"):]}
    if sn in ("riser_location", "spawn_location", "dog_location", "faller_location", "wait_location") or \
            (cn == "script_struct" and tn.endswith("_spawners")) or tn.endswith("_spawners_rise"):
        return "zombie_spawn", sn or "spawn_location", {"zone": tn[:-len("_spawners")] + "_zone" if tn.endswith("_spawners") else ""}
    if cn == "info_volume" and sn == "player_volume":
        return "zone", "player_volume", {"zone": tn}
    zrest = cn[len("zbarrier"):].lower() if cn.startswith("zbarrier") else ""
    if zrest and ("barrier" in zrest or "window" in zrest or "board" in zrest) and "debris" not in zrest:
        return "window", "zbarrier", {}
    if tn == "exterior_goal":
        return "window", "goal", {}
    if cn in ("trigger_use", "trigger_multiple", "trigger_use_touch") and tn in ("zombie_door", "zombie_debris",
                                                                               "zombie_airlock_buy"):
        return "door", tn[len("zombie_"):], {"cost": int(float(kv.get("zombie_cost", 0) or 0)),
                                             "flag": kv.get("script_flag", "")}
    if cn.startswith("zbarrier") and "debris" in cn.lower():
        return "door", "debris_zbarrier", {}
    if cn == "zbarrier_zmcore_MagicBox":
        return "mystery_box", "zbarrier", {"start": sn == "start_chest_zbarrier"}
    if tn == "treasure_chest_use":
        return "mystery_box", "use_point", {"start": sn == "start_chest"}
    if cn == "zbarrier_zmcore_packapunch" or tn in ("zm_pack_a_punch", "pack_a_punch", "packapunch_see") or \
            (prefab and "weapon_upgrade" in prefab) or (cn == "misc_prefab" and "weapon_upgrade" in model):
        return "pap", "machine" if cn != "misc_prefab" else "prefab", {}
    if cn == "zbarrier_zmcore_bgb_machine" or "bgb_machine" in tn or (cn == "misc_prefab" and "bgb" in model):
        return "gum_machine", "machine" if cn != "misc_prefab" else "prefab", {}
    if tn == "zm_perk_machine" or sn in PERKS or tn == "perk_random_machine_location":
        return "perk_machine", "random_location" if tn == "perk_random_machine_location" else "machine", \
            {"perk": sn, "perk_name": PERKS.get(sn, sn)}
    if tn == "weapon_upgrade" or kv.get("zombie_weapon_upgrade"):
        return "wallbuy", "chalk", {"weapon": kv.get("zombie_weapon_upgrade", "")}
    if POWER_RE.search(blob) or (cn == "misc_prefab" and "power_switch" in model) or (prefab and "power_switch" in prefab
                                                                                       and cn.startswith("trigger")):
        return "power", "switch" if cn != "misc_prefab" else "prefab", {}
    if TELE_RE.search(tn) and not tn.startswith("snd") and "looper" not in tn:
        return "teleporter", "pad" if cn == "script_struct" else ("trigger" if cn.startswith("trigger") else "part"), {}
    if TRAP_RE.search(tn) or TRAP_RE.search(sn):
        return "trap", "trigger" if cn.startswith("trigger") else ("model" if cn.endswith("model") else "point"), {}
    if EE_RE.search(tn) or EE_RE.search(sn):
        return "ee_part", cn, {}
    if cn == "light" or cn.startswith("light_") or cn == "glb_light":
        return "light", cn, {}
    if cn in ("misc_model", "script_model", "glb_smodel", "glb_dynent", "glb_brushmodel", "dyn_model") or \
            (cn == "script_brushmodel" and not tn):
        return "prop", cn, {}
    if cn == "misc_prefab":
        return "other", "prefab", {}
    return "other", cn, {}


def base_entity(e, source):
    kv = e["kv"]
    origin = vec(kv.get("origin"))
    if origin is None and e.get("brushes"):
        mn = np.min([b[0] for b in e["brushes"]], axis=0)
        mx = np.max([b[1] for b in e["brushes"]], axis=0)
        origin = r3((mn + mx) / 2.0, 2)
    rec = {"id": "", "source": "radiant_prefab" if e.get("prefab") else source, "source_index": e["index"],
           "classname": kv.get("classname", ""), "targetname": kv.get("targetname", ""),
           "target": kv.get("target", ""), "script_noteworthy": kv.get("script_noteworthy", ""),
           "origin": origin, "angles": vec(kv.get("angles")) or [0.0, 0.0, 0.0], "model": kv.get("model", ""),
           "kv": {k: v for k, v in kv.items() if k not in ("guid",)}}
    if e.get("prefab"):
        rec["prefab"] = e["prefab"]
    if e.get("brushes"):
        mn = np.min([b[0] for b in e["brushes"]], axis=0)
        mx = np.max([b[1] for b in e["brushes"]], axis=0)
        rec["brush_bounds"] = {"mins": r3(mn, 2), "maxs": r3(mx, 2), "brushes": len(e["brushes"])}
    return rec


def build_entities(key, cfg, mdb, glb=None):
    notes = []
    if cfg["kind"] == "radiant":
        raw = expand_prefabs(parse_radiant(cfg["map"]), notes=notes)
        source = "radiant_map"
    else:
        raw = parse_map_ents(cfg["map_ents"])
        source = "graywolf_map_ents"
    ents = [base_entity(e, source) for e in raw]
    # GrayWolf: compiled static models / brushmodels / lights live in the GLB, not in map_ents
    brush_glb = {}
    if glb is not None:
        for ni, n, M in glb.world_nodes():
            nm = n.get("name", "")
            o = r3(M[:3, 3], 3)
            R = M[:3, :3]
            sc = float(np.cbrt(abs(np.linalg.det(R)))) or 1.0
            Rn = R / sc
            yaw = math.degrees(math.atan2(Rn[1, 0], Rn[0, 0]))
            pitch = math.degrees(math.asin(max(-1.0, min(1.0, -Rn[2, 0]))))
            roll = math.degrees(math.atan2(Rn[2, 1], Rn[2, 2]))
            if nm.startswith("brushmodel_") and "mesh" in n:
                bid = nm.split("/")[0][len("brushmodel_"):]
                lo, hi = glb.mesh_bounds(n["mesh"])
                b = brush_glb.setdefault(bid, [list(lo), list(hi)])
                b[0] = [min(x, y) for x, y in zip(b[0], lo)]
                b[1] = [max(x, y) for x, y in zip(b[1], hi)]
                continue
            cls = None
            if nm.startswith("smodel_") and "mesh" in n:
                cls = "glb_smodel"
            elif nm.startswith("dynent_") and "mesh" in n:
                cls = "glb_dynent"
            elif nm.startswith("light_"):
                cls = "glb_light"
            if not cls:
                continue
            model = glb.doc["meshes"][n["mesh"]]["name"] if "mesh" in n else ""
            ents.append({"id": "", "source": "graywolf_glb", "source_index": ni, "classname": cls, "targetname": "",
                         "target": "", "script_noteworthy": "", "origin": o, "angles": r3([pitch, yaw, roll], 3),
                         "model": model, "kv": {"node": nm, "scale": round(sc, 4)}})
        for e in ents:
            m = re.match(r"^\*(\d+)$", e.get("model") or "")
            if m and m.group(1) in brush_glb:
                lo, hi = brush_glb[m.group(1)]
                e["brush_bounds"] = {"mins": r3(lo, 2), "maxs": r3(hi, 2), "brushes": 1, "from": "glb brushmodel_%s"
                                     % m.group(1)}
    # our own maps: perk machines are placed by script (perks.json), the export rooms carry them
    if cfg["kind"] == "radiant":
        rd = os.path.join(cfg["export"], "rooms")
        for rid in sorted(os.listdir(rd)):
            p = os.path.join(rd, rid, "room.json")
            if not os.path.isfile(p):
                continue
            with open(p, encoding="utf-8") as f:
                d = json.load(f)
            for pm in d.get("perk_machines", []):
                ents.append({"id": "", "source": "room_json_perks", "source_index": -1, "classname": "script_perk_machine",
                             "targetname": "zm_perk_machine", "target": "", "script_noteworthy": pm.get("perk", ""),
                             "origin": r3(pm["origin"], 3), "angles": vec(pm.get("angles")) or [0.0, float(pm.get("yaw", 0) or 0), 0.0],
                             "model": pm.get("machine_model", ""),
                             "kv": {k: v for k, v in pm.items() if k != "origin"}, "room": rid,
                             "_perk_name": pm.get("name")})
    costs = weapon_costs(cfg)
    by_tn = collections.defaultdict(list)
    for i, e in enumerate(ents):
        e["id"] = "e%05d" % i
        role, sub, extra = classify({"classname": e["classname"], "targetname": e["targetname"],
                                     "script_noteworthy": e["script_noteworthy"], "model": e["model"],
                                     "target": e["target"], **{k: v for k, v in e["kv"].items() if isinstance(v, str)}},
                                    e.get("prefab"))
        if e["classname"] == "script_perk_machine":
            role, sub, extra = "perk_machine", "scripted", {"perk": e["script_noteworthy"],
                                                            "perk_name": e.pop("_perk_name", None) or e["script_noteworthy"]}
        e["role"], e["subtype"] = role, sub
        if extra:
            e["gameplay"] = extra
        if e["targetname"]:
            by_tn[e["targetname"]].append(e)
    # wall-buy cost
    for e in ents:
        if e["role"] == "wallbuy":
            w = e["gameplay"].get("weapon", "")
            e["gameplay"]["cost"] = costs.get(w)
            e["gameplay"]["cost_source"] = "weapons csv" if w in costs else "unknown"
    # door clip = the blockers it targets (first mark every blocker, then size the door triggers)
    door_trigs = [e for e in ents if e["role"] == "door" and e["subtype"] in ("door", "debris", "airlock_buy")]
    for e in door_trigs:
        blockers = [b for b in by_tn.get(e["target"], []) if b is not e] if e["target"] else []
        e["blockers"] = [b["id"] for b in blockers]
        for b in blockers:
            b["role"], b["subtype"] = "door", "blocker"
            b.setdefault("gameplay", {})["door"] = e["id"]
    for e in ents:
        if e["role"] != "door" or e["subtype"] == "blocker":
            continue
        blockers = [x for x in ents if x["id"] in set(e.get("blockers", []))]
        boxes = [b["brush_bounds"] for b in blockers if b.get("brush_bounds")]
        src = "blocker brushes"
        if not boxes:
            for b in blockers:
                inf = mdb.info(b["model"]) if b.get("model") and not b["model"].startswith(("*", "?")) else None
                if inf and b["origin"]:
                    mn, mx = world_aabb(inf["mins"], inf["maxs"], b["origin"], b["angles"])
                    boxes.append({"mins": mn, "maxs": mx})
                    src = "blocker model bounds"
        if not boxes and e.get("brush_bounds") and e["subtype"] != "zbarrier":
            boxes = [e["brush_bounds"]]
            src = "trigger brush (no blocker geometry found)"
        if boxes:
            e["clip_mins"] = r3(np.min([b["mins"] for b in boxes], axis=0), 2)
            e["clip_maxs"] = r3(np.max([b["maxs"] for b in boxes], axis=0), 2)
            e["clip_angles"] = blockers[0]["angles"] if blockers else [0.0, 0.0, 0.0]
            e["clip_source"] = src
        e["cost"] = e.get("gameplay", {}).get("cost")
    # GrayWolf doors whose blockers are clip-only: fall back to the verified marker doors (pos, along, width)
    if cfg["kind"] == "graywolf" and os.path.isfile(cfg.get("markers", "")):
        with open(cfg["markers"], encoding="utf-8") as f:
            mk = json.load(f)
        for e in ents:
            if e["role"] != "door" or e.get("subtype") == "blocker" or e.get("clip_mins") or not e["origin"]:
                continue
            best = None
            for d in mk.get("doors", []):
                dist = math.dist(d["pos"][:2], e["origin"][:2])
                if dist < 192 and (best is None or dist < best[0]):
                    best = (dist, d)
            if best:
                d = best[1]
                w = float(d.get("width", 128)) / 2.0
                hx, hy = (w, 8.0) if d.get("along", "x") == "x" else (8.0, w)
                p = d["pos"]
                e["clip_mins"] = r3([p[0] - hx, p[1] - hy, p[2] - 56], 2)
                e["clip_maxs"] = r3([p[0] + hx, p[1] + hy, p[2] + 96], 2)
                e["clip_angles"] = [0.0, 0.0, 0.0]
                e["clip_source"] = "estimated from verified marker door (%s, width %s)" % (d.get("name"), d.get("width"))
    # windows: barrier footprint box as clip
    for e in ents:
        if e["role"] == "window" and e["subtype"] == "zbarrier" and e["origin"]:
            mn, mx = world_aabb(*DEFAULT_FOOT["window"], e["origin"], e["angles"])
            e["clip_mins"], e["clip_maxs"], e["clip_angles"] = mn, mx, e["angles"]
            e["clip_source"] = "default window barrier box (64 wide, 96 high)"
    # interactables: ONE primary entity per machine / buy (visual + interact + footprint); the other entities of the
    # same role (fx structs, damage zones, "see" triggers, model parts) are parts: interactable false + part_of
    USE_TRIG = ("trigger_use", "trigger_radius", "trigger_use_touch", "trigger_box")
    triggers = [t for t in ents if t["classname"] in USE_TRIG and t["origin"]]

    def is_primary(e):
        r, cn = e["role"], e["classname"]
        if r == "perk_machine":
            return e["subtype"] != "random_location"     # random-perk spots repeat a machine's spot
        if r in ("gum_machine", "wallbuy"):
            return True
        if r == "mystery_box":
            return e["subtype"] == "zbarrier"
        if r == "pap":
            return cn.startswith("zbarrier") or cn == "misc_prefab" or (e.get("prefab") is None and cn == "script_model")
        if r == "power":
            if cn == "misc_prefab":
                return True
            return cn == "trigger_use" and not any(x["role"] == "power" and x["classname"] == "misc_prefab" for x in ents)
        if r in ("trap", "teleporter"):
            return cn == "trigger_use"
        return False

    def trig_interact(t, role):
        if t.get("brush_bounds"):
            bb = t["brush_bounds"]
            c = [(bb["mins"][i] + bb["maxs"][i]) / 2 for i in range(3)]
            rad = math.hypot(bb["maxs"][0] - bb["mins"][0], bb["maxs"][1] - bb["mins"][1]) / 2
        else:
            c = t["origin"]
            rad = float(t["kv"].get("radius") or DEFAULT_RADIUS.get(role, 64))
        return r3(c, 2), round(max(rad, 8.0), 1)

    def footprint_of(v, role):
        names = [v["model"]] if v["model"] and not v["model"].startswith(("*", "?", "_prefabs")) else []
        names += [v["kv"][k] for k in sorted(v["kv"]) if k.lower().startswith("zbarrierboardmodel")
                  and isinstance(v["kv"][k], str) and not v["kv"][k].startswith("tag_origin")]
        for nm in names:
            inf = mdb.info(nm)
            if inf:
                mn, mx = world_aabb(inf["mins"], inf["maxs"], v["origin"], v["angles"])
                return {"mins": mn, "maxs": mx, "source": "model bounds (%s)" % nm}
        if v.get("brush_bounds") and not v["classname"].startswith("trigger"):
            return {"mins": v["brush_bounds"]["mins"], "maxs": v["brush_bounds"]["maxs"], "source": "brush bounds"}
        mn, mx = world_aabb(*DEFAULT_FOOT.get(role, ([-16, -16, 0], [16, 16, 64])), v["origin"], v["angles"])
        return {"mins": mn, "maxs": mx, "source": "default for role (no model bounds)"}

    primaries = []
    for e in ents:
        if e["role"] not in INTERACTABLE or not e["origin"]:
            continue
        e["interactable"] = is_primary(e)
        if e["interactable"]:
            primaries.append(e)
    def rank(e):
        cn = e["classname"]
        if cn.startswith("zbarrier"):
            return 0
        if e["model"] and not e["model"].startswith(("*", "?", "_prefabs")):
            return 1
        if cn.startswith("trigger"):
            return 2
        if cn == "misc_prefab":
            return 4
        return 3
    keep = []
    for e in sorted(primaries, key=rank):
        dup = next((k for k in keep if k["role"] == e["role"] and math.dist(k["origin"], e["origin"]) < 64
                    and not (e["role"] == "perk_machine" and k.get("gameplay", {}).get("perk") != e.get("gameplay", {}).get("perk"))), None)
        if dup is None:
            keep.append(e)
        else:
            e["interactable"] = False
    primaries = [e for e in primaries if e["interactable"]]
    for e in primaries:
        role = e["role"]
        if e["classname"].startswith("trigger"):
            # the trigger IS the use point; the visual is a linked / near model part of the same role
            vis = None
            for v in ents:
                if v is e or v["role"] != role or not v["origin"] or v["classname"].startswith("trigger"):
                    continue
                if not (v["model"] and not v["model"].startswith(("*", "?"))):
                    continue
                if (e["target"] and v["targetname"] == e["target"]) or math.dist(v["origin"], e["origin"]) < 192:
                    if vis is None or math.dist(v["origin"], e["origin"]) < math.dist(vis["origin"], e["origin"]):
                        vis = v
            vis = vis or e
            e["visual_origin"], e["visual_angles"] = vis["origin"], vis["angles"]
            e["visual_entity"] = vis["id"]
            e["footprint"] = footprint_of(vis, role)
            e["interact_origin"], e["interact_radius"] = trig_interact(e, role)
            e["interact_source"] = "own trigger (%s)" % e["classname"]
            continue
        e["visual_origin"] = e["origin"]
        e["footprint"] = footprint_of(e, role)
        trig = None
        for t in triggers:
            if t is e:
                continue
            if (e["targetname"] and t["target"] == e["targetname"]) or (e["target"] and t["targetname"] == e["target"]):
                trig = t
                break
        if trig is None:
            near = [(math.dist(t["origin"], e["origin"]), t) for t in triggers
                    if t["role"] == role and t is not e and (t.get("prefab_parent") is None
                                                             or t.get("prefab_parent") == e["source_index"])]
            near = [x for x in near if x[0] < 160]
            if near:
                trig = min(near, key=lambda x: x[0])[1]
        if trig is not None:
            e["interact_origin"], e["interact_radius"] = trig_interact(trig, role)
            e["interact_source"] = "trigger %s (%s)" % (trig["id"], trig["classname"])
            e["interact_entity"] = trig["id"]
        else:
            fp = e["footprint"]
            c = [(fp["mins"][0] + fp["maxs"][0]) / 2, (fp["mins"][1] + fp["maxs"][1]) / 2,
                 min(fp["maxs"][2], fp["mins"][2] + 48)]
            e["interact_origin"], e["interact_radius"] = r3(c, 2), float(DEFAULT_RADIUS.get(role, 64))
            e["interact_source"] = "default for role (trigger spawned by script)"
    for e in ents:
        if e.get("interactable") is False:
            near = [(math.dist(p["origin"], e["origin"]), p) for p in primaries if p["role"] == e["role"]]
            near = [x for x in near if x[0] < 384]
            if near:
                e["part_of"] = min(near, key=lambda x: x[0])[1]["id"]
    # doors: interact data from their own trigger brush
    for e in ents:
        if e["role"] == "door" and e.get("subtype") != "blocker" and e["origin"]:
            if e.get("brush_bounds"):
                bb = e["brush_bounds"]
                e["interact_origin"] = r3([(bb["mins"][i] + bb["maxs"][i]) / 2 for i in range(3)], 2)
                e["interact_radius"] = round(math.hypot(bb["maxs"][0] - bb["mins"][0], bb["maxs"][1] - bb["mins"][1]) / 2, 1)
                e["interact_source"] = "trigger brush"
            else:
                e["interact_origin"], e["interact_radius"] = e["origin"], float(DEFAULT_RADIUS["door"])
                e["interact_source"] = "default (trigger brush not in the source)"
    roles = collections.Counter(e["role"] for e in ents)
    return ents, roles, notes


# ================================================================================================ textures
def png_info(path):
    try:
        from PIL import Image
        with Image.open(path) as im:
            info = {"width": im.width, "height": im.height, "mode": im.mode, "format": im.format}
            alpha_used = False
            if im.mode in ("RGBA", "LA", "PA") or "transparency" in im.info:
                a = im.convert("RGBA").getchannel("A")
                alpha_used = a.getextrema()[0] < 250
            info["alpha_used"] = alpha_used
            return info, im.copy() if max(im.size) <= 4096 else None
    except Exception as exc:
        return {"error": str(exc)}, None


def normal_layout(im):
    """inspect a normal map's channels -> layout dict (which channel holds X / Y / Z, packed extras)"""
    sm = im.convert("RGBA").resize((64, 64))
    a = np.asarray(sm, dtype=np.float64) / 255.0
    ch = {c: a[:, :, i] for i, c in enumerate("RGBA")}
    mean = {c: round(float(ch[c].mean()), 3) for c in "RGBA"}
    std = {c: round(float(ch[c].std()), 3) for c in "RGBA"}
    x, y = ch["R"] * 2 - 1, ch["G"] * 2 - 1
    zr = np.sqrt(np.clip(1 - x * x - y * y, 0, 1))
    b_err = float(np.abs((ch["B"] * 2 - 1) - zr).mean())
    # DXT5nm / AGBR-style: X in A, Y in G
    xa = ch["A"] * 2 - 1
    za = np.sqrt(np.clip(1 - xa * xa - y * y, 0, 1))
    agbr = mean["R"] > 0.9 and abs(mean["A"] - 0.5) < 0.15 and abs(mean["G"] - 0.5) < 0.15
    if b_err < 0.08 and mean["B"] > 0.6:
        lay = {"layout": "tangent_rgb", "x": "R", "y": "G", "z": "B", "extras": {}}
        if std["A"] > 0.02 or mean["A"] < 0.98:
            lay["extras"]["A"] = "unknown packed data (gloss/height?)"
    elif agbr:
        lay = {"layout": "swizzled_xy_in_AG (DXT5nm style)", "x": "A", "y": "G", "z": None, "extras": {}}
    elif std["B"] < 0.02:
        lay = {"layout": "xy_in_RG_z_reconstructed", "x": "R", "y": "G", "z": None,
               "extras": {"B": "constant %.2f (unused)" % mean["B"]}}
    else:
        lay = {"layout": "xy_in_RG_plus_packed", "x": "R", "y": "G", "z": None,
               "extras": {"B": "packed extra (BO3 style: occlusion/gloss, verify)"}}
        if std["A"] > 0.02:
            lay["extras"]["A"] = "packed extra (gloss?)"
    lay["channel_mean"], lay["channel_std"] = mean, std
    lay["z_from_rg_mean_error"] = round(b_err, 3)
    return lay


def semantic_of(name, slot=None):
    n = os.path.splitext(name.lower())[0]
    if slot == "normal" or re.search(r"(_n|_nml|_normal|_nrm)(_\d+)?$", n) or n.endswith("_nog"):
        return "normal"
    if re.search(r"(_g|_gloss|_r|_rough)(_\d+)?$", n):
        return "gloss"
    if re.search(r"(_s|_spec)(_\d+)?$", n):
        return "specular"
    if re.search(r"(_o|_ao|_occ)(_\d+)?$", n):
        return "occlusion"
    if re.search(r"(_e|_emis|_glow)(_\d+)?$", n):
        return "emissive"
    if n.startswith("$"):
        return "engine_placeholder"
    return "albedo" if slot in (None, "colour") else slot


def texture_rows(paths_slots):
    """[(path, slot, users)] -> texture records with format/size/DDS target"""
    rows = []
    for path, slot, users in paths_slots:
        rec = {"file": path, "name": os.path.basename(path), "used_by_materials": sorted(users)[:20],
               "material_users": len(users)}
        if not os.path.isfile(path):
            rec["missing"] = True
            rows.append(rec)
            continue
        rec["bytes"] = os.path.getsize(path)
        info, im = png_info(path)
        rec.update(info)
        sem = semantic_of(rec["name"], slot)
        rec["semantic"] = sem
        w, h = rec.get("width"), rec.get("height")
        if w and h:
            rec["power_of_two"] = (w & (w - 1) == 0) and (h & (h - 1) == 0)
        if sem == "normal":
            if im is not None:
                rec["normal_layout"] = normal_layout(im)
            rec["dds_target"] = "BC5 (RG tangent normal, Z reconstructed)"
            rec["dds_alternatives"] = ["BC7 (if the loader keeps a packed NOG map)"]
            rec["target_status"] = "expected, unverified (BO7 normal format not confirmed)"
        elif sem == "albedo":
            alpha = rec.get("alpha_used")
            rec["dds_target"] = "BC3 (albedo with alpha)" if alpha else "BC1 (albedo, no alpha)"
            rec["dds_alternatives"] = ["BC7 (higher quality, %s)" % ("alpha" if alpha else "opaque")]
            rec["target_status"] = "expected, unverified"
        elif sem in ("gloss", "occlusion", "specular"):
            rec["dds_target"] = "BC4 (single channel)"
            rec["dds_alternatives"] = ["pack into the NOG map (R gloss, B occlusion) then BC7"]
            rec["target_status"] = "expected, unverified"
        else:
            rec["dds_target"] = "BC7"
            rec["target_status"] = "expected, unverified"
        if w and h:
            bpp = {"BC1": 0.5, "BC4": 0.5}.get(rec["dds_target"][:3], 1.0)
            rec["dds_bytes_with_mips_estimate"] = int(w * h * bpp * 4 / 3)
        rows.append(rec)
    return rows


def build_models(key, cfg, ents, mdb, geo, out_root=None):
    """out_root is the handoff root build() was given; it is threaded through here (never the module-global
    OUT_ROOT) so build() with a non-default --out reads that root's geometry manifest."""
    out_root = out_root or OUT_ROOT
    counts = collections.Counter(e["model"] for e in ents if e["model"] and not e["model"].startswith(("*", "?")))
    machine_models = set()
    for e in ents:
        for k in ("zbarrierboardModel1", "zbarrierboardmodel1", "machine_model"):
            v = e["kv"].get(k) if isinstance(e["kv"].get(k), str) else None
            if v and v not in ("tag_origin", "tag_origin_animate"):
                machine_models.add(v)
    for m in machine_models:
        counts.setdefault(m, 0)
    models, tex_users, mat_tex = [], collections.defaultdict(set), {}
    import visual_bundle as VB
    gwm = {}
    if cfg["kind"] == "graywolf":
        with open(cfg["materials"], encoding="utf-8") as f:
            gwm = {m["name"]: m for m in json.load(f).get("materials", [])}
    for name, n in sorted(counts.items(), key=lambda x: (-x[1], x[0])):
        if name.endswith(".map"):
            models.append({"name": name, "count": n, "kind": "prefab", "source": find_prefab(name)})
            continue
        inf = mdb.info(name)
        roles = collections.Counter(e["role"] for e in ents if e["model"] == name)
        rec = {"name": name, "count": n, "roles": dict(roles), "kind": "xmodel"}
        if inf:
            rec.update({"bounds": {"mins": inf["mins"], "maxs": inf["maxs"]}, "triangles": inf["triangles"],
                        "source": inf["source"], "source_kind": inf["source_kind"], "materials": inf["materials"]})
            if inf.get("graywolf_model_dir"):
                rec["graywolf_model_dir"] = inf["graywolf_model_dir"]
            rec["triangles_placed"] = inf["triangles"] * n
            if inf["source_kind"] == "map_export_obj":
                for lib in inf.get("mtllibs", []):
                    mp = os.path.join(os.path.dirname(inf["source"]), lib)
                    for mn, md in VB.read_mtl(mp).items():
                        for k, p in md["maps"].items():
                            slot = "normal" if k in ("map_bump", "bump", "norm") else "colour"
                            tex_users[(p, slot)].add(mn)
            elif gwm:
                for mn in inf["materials"]:
                    d = gwm.get(mn, {})
                    for slot, k in (("colour", "albedo"), ("normal", "normal")):
                        rel = (d.get(k) or {}).get("path")
                        if rel and not os.path.basename(rel).startswith("$"):
                            tex_users[(os.path.normpath(os.path.join(os.path.dirname(cfg["glb"]), rel)), slot)].add(mn)
        else:
            rec.update({"bounds": None, "triangles": None, "source": None,
                        "source_kind": "not exported (stock BO3 asset or script model)"})
        models.append(rec)
    # world geometry materials -> textures
    if geo:
        gman_p = os.path.join(out_root, key, "geometry", "manifest.json")
        if os.path.isfile(gman_p):
            with open(gman_p, encoding="utf-8") as f:
                gman = json.load(f)
            for room in gman["rooms"]:
                for m in room["materials"]:
                    for slot, k in (("colour", "colour_map"), ("normal", "normal_map")):
                        if m.get(k):
                            tex_users[(os.path.join(out_root, key, "geometry", "textures", m[k]), slot)].add(m["name"])
    tex = texture_rows([(p, s, u) for (p, s), u in sorted(tex_users.items())])
    dds = collections.Counter(t.get("dds_target", "missing") for t in tex)
    layouts = collections.Counter((t.get("normal_layout") or {}).get("layout") for t in tex if t.get("semantic") == "normal")
    return {"schema": SCHEMA, "version": SCHEMA_VERSION, "map": key,
            "units": "inches", "up": "z", "bounds_space": "model local (before origin/angles)",
            "totals": {"models": len(models), "placements": sum(counts.values()),
                       "with_source": sum(1 for m in models if m.get("source")),
                       "triangles_placed": sum(m.get("triangles_placed") or 0 for m in models),
                       "textures": len(tex), "textures_missing": sum(1 for t in tex if t.get("missing")),
                       "dds_targets": dict(dds), "normal_layouts": {str(k): v for k, v in layouts.items()}},
            "dds_note": "BCn targets are what we EXPECT a BO7 builder wants (IW-family: BC1/BC3/BC7 colour, BC5 "
                        "tangent normal); expected, unverified",
            "models": models, "textures": tex}


# ================================================================================================ rigs
def rig_jobs(lego_work=None):
    """lego_work defaults to the resolved LEGO_WORK global; callers pass the resolved list explicitly."""
    found = {}
    for root in (lego_work if lego_work is not None else LEGO_WORK):
        if not os.path.isdir(root):
            continue
        for d in sorted(os.listdir(root)):
            p = os.path.join(root, d, d + "_true.blend")
            if os.path.isfile(p):
                if d not in found or os.path.getmtime(p) > os.path.getmtime(found[d]):
                    found[d] = p
    return found


def build_rig_cache(limit=None, force=False, out_root=None):
    """out_root is threaded through from build()/main(); the shared rig cache lives under it."""
    out_root = out_root or OUT_ROOT
    from import_sources import find_blender
    blender = find_blender()
    if not blender:
        raise SystemExit("Blender not found (set BLENDER)")
    shared = os.path.join(out_root, "_shared", "rigs")
    os.makedirs(shared, exist_ok=True)
    jobs = []
    for k, p in sorted(rig_jobs().items()):
        od = os.path.join(shared, k)
        rj = os.path.join(od, k + ".rig.json")
        if not force and os.path.isfile(rj) and os.path.getmtime(rj) >= os.path.getmtime(p):
            continue
        jobs.append({"key": k, "blend": p, "out_dir": od})
    if limit:
        jobs = jobs[:limit]
    log("rigs: %d to export with %s" % (len(jobs), blender))
    if jobs:
        work = os.path.join(out_root, "_work")
        os.makedirs(work, exist_ok=True)
        jp = os.path.join(work, "rig_jobs.json")
        with open(jp, "w", encoding="utf-8") as f:
            json.dump(jobs, f, indent=1)
        r = subprocess.run([blender, "-b", "--factory-startup", "--python", os.path.join(HERE, "handoff_rig_export.py"),
                            "--", jp], capture_output=True, text=True, encoding="utf-8", errors="replace",
                           creationflags=getattr(subprocess, "BELOW_NORMAL_PRIORITY_CLASS", 0))
        ok = sum(1 for ln in r.stdout.splitlines() if ln.startswith("RIG OK"))
        bad = [ln for ln in r.stdout.splitlines() if ln.startswith("RIG FAIL")]
        log("rigs: %d exported, %d failed%s" % (ok, len(bad), ("\n  " + "\n  ".join(bad[:10])) if bad else ""))
    # wrap each exported glTF in the cod_to_gltf node (once)
    for k in sorted(os.listdir(shared)):
        g = os.path.join(shared, k, k + ".gltf")
        if not os.path.isfile(g):
            continue
        with open(g, encoding="utf-8") as f:
            doc = json.load(f)
        if any(n.get("name") == "cod_to_gltf" for n in doc.get("nodes", [])):
            continue
        sc = doc["scenes"][doc.get("scene", 0)]
        doc["nodes"].append({"name": "cod_to_gltf", "matrix": COD_TO_GLTF, "children": list(sc["nodes"])})
        sc["nodes"] = [len(doc["nodes"]) - 1]
        doc.setdefault("extras", {}).update({"units": "inches", "up": "z", "faces": "+X",
                                             "note": "skin/mesh data in game units; cod_to_gltf -> metres, Y up"})
        with open(g, "w", encoding="utf-8") as f:
            json.dump(doc, f, indent=1)
    return shared


def link_rigs(out, out_root=None):
    """rigs/ in the map folder = hard links to the shared cache (same drive, no extra space) + index.json.
    out_root is threaded through from build(); when omitted it defaults to the parent of `out`
    (out is <out_root>/<map>), never the module-global OUT_ROOT."""
    shared = os.path.join(out_root or os.path.dirname(os.path.abspath(out)), "_shared", "rigs")
    rd = os.path.join(out, "rigs")
    if os.path.isdir(rd):
        shutil.rmtree(rd)
    os.makedirs(rd)
    rows = []
    if not os.path.isdir(shared):
        return rows
    for k in sorted(os.listdir(shared)):
        sd = os.path.join(shared, k)
        rj = os.path.join(sd, k + ".rig.json")
        if not os.path.isfile(rj):
            continue
        with open(rj, encoding="utf-8") as f:
            rec = json.load(f)
        os.makedirs(os.path.join(rd, k))
        files = []
        for fn in sorted(os.listdir(sd)):
            src, dst = os.path.join(sd, fn), os.path.join(rd, k, fn)
            try:
                os.link(src, dst)
            except OSError:
                shutil.copy2(src, dst)
            files.append("rigs/%s/%s" % (k, fn))
        rows.append({"key": k, "character": "lego_sw_" + k if not k.startswith("lego_") else k,
                     "gltf": "rigs/%s/%s.gltf" % (k, k), "bones": rec.get("bones"),
                     "bo3_bone_limit": BO3_BONE_LIMIT, "within_bo3_bone_limit": rec.get("within_bo3_bone_limit"),
                     "bo7_bone_limit": BO7_BONE_LIMIT_LABEL, "within_bo7_bone_limit": None,
                     "meshes": len(rec.get("meshes", [])), "verts": sum(m["verts"] for m in rec.get("meshes", [])),
                     "tris": sum(m["tris"] for m in rec.get("meshes", [])),
                     "max_influences": max([m["max_influences"] for m in rec.get("meshes", [])] or [0]),
                     "height": rec.get("height"), "skinned": any(m.get("skinned") for m in rec.get("meshes", [])),
                     "images": len(rec.get("images", [])), "warnings": rec.get("warnings", []),
                     "source_blend": rec.get("blend"), "files": files})
    idx = {"schema": SCHEMA, "version": SCHEMA_VERSION, "kind": "rig_index",
           "skeleton": "zm_player_rig (BO3 player skeleton, 117 bones; LEGO parts rigid per bone, tools/lego_fit.py)",
           "bo3_bone_limit": BO3_BONE_LIMIT,
           "bo7_bone_limit": BO7_BONE_LIMIT_LABEL,
           "bone_limit_note": "BO3 crashes loading a body over 384 bones (docs: 384 bone limit, 11-19). BO7's bone "
                              "limit is UNKNOWN - it has never been confirmed, so no BO7 number is assumed or "
                              "checked here; every rig is checked against BO3's 384 only.",
           "units": "inches", "up": "z", "faces": "+X", "count": len(rows),
           "over_limit": [r["key"] for r in rows if not r["within_bo3_bone_limit"]], "rigs": rows}
    with open(os.path.join(rd, "index.json"), "w", encoding="utf-8") as f:
        json.dump(idx, f, indent=1)
    return rows


# ================================================================================================ manifest/README
README = """# {title} - Blackwing handoff bundle ({key})

Standard: `{schema}` version {version}. Made {made} by `tools/handoff_standard.py`. Offline data only: nothing here is
loaded by BO7 today. It is the complete input a future supported loader (a Kronos model loader, Hina's BO7 ZoneTool or
another linker) would need for this map.

## Frame and units (every file)
- BO3 source world (Radiant / GrayWolf world coordinates of `{bo3}`), **1 unit = 1 inch, Z up, right handed**.
- Angles: `[pitch, yaw, roll]` in degrees (Radiant order). Yaw turns about +Z; a model faces +X at yaw 0.
- glTF files keep the mesh data in inches / Z up; their single root node `cod_to_gltf` (scale 0.0254, Z-up to Y-up)
  makes any glTF viewer show them in metres / Y up. A loader that wants game units reads the meshes and skips that node.
- UVs: glTF convention (v down) in `.gltf`; OBJ convention (v up) in `.obj`.
- The Map Maker's BO7 host placement is NOT baked in; see `manifest.json` -> `bo7_placement`.

## Files
| path | what |
|---|---|
| `manifest.json` | schema, units, axis, map + BO3 name, counts, every file with bytes + SHA-256 |
| `entities.json` | every entity, one row each (see below) |
| `models.json` | every model used: count, local bounds, triangles, source path, materials; texture list |
| `geometry/rooms/<room>/<room>.gltf/.bin` | world geometry of one room (one primitive per material) |
| `geometry/rooms/<room>/<room>.obj/.mtl` | the same room as OBJ (written by `tools/visual_bundle.py`) |
| `geometry/textures/` | every texture the rooms use (PNG) |
| `geometry/manifest.json` | room list, triangle counts, materials (blackwing_visual_bundle v1) |
| `rigs/<key>/<key>.gltf` | LEGO character with skeleton + skin; `<key>.rig.json` bone list; `rigs/index.json` |
| `validation.json` | last `handoff_standard.py validate` result |

## entities.json rows
`id, source, classname, targetname, target, script_noteworthy, origin, angles, model, kv` (all key/values) plus
`role` and `subtype`. Roles: {roles}.
- Interactables (perk_machine, mystery_box, pap, power, wallbuy, teleporter, trap, gum_machine): `visual_origin` +
  `angles` (the model), `interact_origin` + `interact_radius` + `interact_source` (the trigger: the .map trigger brush /
  trigger_radius when one exists, else a default per role), and `footprint {{mins, maxs, source}}` = the visual
  model's world box, so a wider BO7 stand-in can be pulled back from walls.
- Doors / debris (`role door`): `cost`, `gameplay.flag`, `blockers` (ids of the moving parts, role door / subtype
  blocker), `clip_mins` / `clip_maxs` (world box of the blocker brushes or models) + `clip_angles` + `clip_source`.
- Windows (`role window`, subtype zbarrier): default barrier box as `clip_mins/maxs`.
- Wall-buys: `gameplay.weapon` + `gameplay.cost` (from the weapons CSV).
- Perks: `gameplay.perk` (specialty or our perk id) + `gameplay.perk_name`.

## Texture targets (ASSUMPTION)
`models.json` -> `textures[].dds_target`: BC1 (albedo, no alpha), BC3 (albedo with alpha), BC5 (RG tangent normal,
Z reconstructed), BC4 (single channel), BC7 (other / high quality). These are what we **expect** an IW-engine
builder wants. **Expected, unverified: BO7's exact normal map format is not confirmed.** Each normal map carries
`normal_layout` (which channels hold X / Y / Z and any packed extras) so a converter can split it without re-reading
materials.

## Rigs
Skeleton `zm_player_rig` (117 bones). BO3 refuses bodies over **384 bones**; `rigs/index.json` lists each rig's bone
count and `within_bo3_bone_limit`. BO7 bone limit: **UNKNOWN** - never confirmed, do not assume 384 (that is BO3's
limit only); `within_bo7_bone_limit` is null (unknown) for every rig.

## Counts
{counts}
"""


def file_rows(out):
    rows = []
    for dp, _d, fs in os.walk(out):
        for fn in fs:
            p = os.path.join(dp, fn)
            rel = os.path.relpath(p, out).replace(os.sep, "/")
            if rel in ("manifest.json", "validation.json"):
                continue
            rows.append({"path": rel, "bytes": os.path.getsize(p), "sha256": sha256(p)})
    rows.sort(key=lambda r: r["path"])
    return rows


def bo7_placement(cfg):
    p = cfg.get("project")
    if not p or not os.path.isfile(p):
        return None
    with open(p, encoding="utf-8") as f:
        proj = json.load(f)
    return {"project": p, "host": proj.get("bo7map"), "anchor_bo3": proj.get("anchor_bo3"),
            "anchor_bo7": proj.get("anchor_bo7"), "yaw": proj.get("yaw", 0),
            "formula": "bo7 = anchor_bo7 + Rz(yaw) * (source + level_offset - anchor_bo3) (see tools/visual_bundle.py)",
            "note": "Map Maker host-map overlay placement; not applied to any file in this folder"}


def build(key, out_root, skip_geometry=False, skip_rigs=False, bw_models=False):
    cfg = MAPS[key]
    out = os.path.join(out_root, key)
    work = os.path.join(out_root, "_work", key)
    os.makedirs(out, exist_ok=True)
    os.makedirs(work, exist_ok=True)
    t0 = time.time()
    log("=== %s (%s)" % (cfg["title"], cfg["bo3_name"]))
    glb = Glb(cfg["glb"]) if cfg["kind"] == "graywolf" else None
    if not os.path.isdir(EXPORT):
        raise HandoffPathError("EXPORT path does not exist: %s (set BW_HANDOFF_EXPORT or --export)" % EXPORT)
    geo = None
    summary_p = os.path.join(work, "geometry_summary.json")
    if not skip_geometry:
        geo = build_geometry(key, cfg, out, work, bw_models)
        with open(summary_p, "w", encoding="utf-8") as f:
            json.dump(geo, f, indent=1)
    elif os.path.isfile(summary_p):
        with open(summary_p, encoding="utf-8") as f:
            geo = json.load(f)
    else:
        # --skip-geometry with no prior build used to silently write a 0-room handoff. Refuse instead.
        raise HandoffError(
            "build --skip-geometry refused for %s: no prior geometry summary at %s. Run build without "
            "--skip-geometry first (or drop the flag) so the rooms are actually built." % (key, summary_p))
    mdb = ModelDb(cfg, glb)
    ents, roles, notes = build_entities(key, cfg, mdb, glb)
    edoc = {"schema": SCHEMA, "version": SCHEMA_VERSION, "map": key, "bo3_name": cfg["bo3_name"],
            "units": "inches", "up": "z", "angles": "pitch yaw roll degrees",
            "source": cfg.get("map") or cfg.get("map_ents"), "roles": dict(roles), "notes": notes,
            "role_list": list(ROLES), "entities": ents}
    with open(os.path.join(out, "entities.json"), "w", encoding="utf-8") as f:
        json.dump(edoc, f, indent=1)
    log("entities: %d (%s)" % (len(ents), ", ".join("%s %d" % kv for kv in roles.most_common())))
    mdoc = build_models(key, cfg, ents, mdb, geo, out_root)
    with open(os.path.join(out, "models.json"), "w", encoding="utf-8") as f:
        json.dump(mdoc, f, indent=1)
    log("models: %d (%d with source), textures %d, dds %s" % (mdoc["totals"]["models"], mdoc["totals"]["with_source"],
                                                              mdoc["totals"]["textures"], mdoc["totals"]["dds_targets"]))
    rigs = []
    if not skip_rigs:
        rigs = link_rigs(out, out_root)
        log("rigs: %d linked" % len(rigs))
    elif os.path.isfile(os.path.join(out, "rigs", "index.json")):
        with open(os.path.join(out, "rigs", "index.json"), encoding="utf-8") as f:
            rigs = json.load(f)["rigs"]
    else:
        log("warning: --skip-rigs with no prior rigs/index.json for %s; this handoff will list 0 rigs" % key)
    counts = {"rooms": len(geo["rooms"]) if geo else 0,
              "room_triangles": geo["totals"]["triangles"] if geo else 0,
              "geometry_textures": len(geo["textures"]) if geo else 0,
              "entities": len(ents), "entities_by_role": dict(roles), "models": mdoc["totals"]["models"],
              "model_placements": mdoc["totals"]["placements"], "textures": mdoc["totals"]["textures"],
              "rigs": len(rigs), "rigs_over_bo3_bone_limit": sum(1 for r in rigs if not r.get("within_bo3_bone_limit"))}
    with open(os.path.join(out, "README.md"), "w", encoding="utf-8", newline="\n") as f:
        f.write(README.format(title=cfg["title"], key=key, schema=SCHEMA, version=SCHEMA_VERSION,
                              made=time.strftime("%Y-%m-%d %H:%M"), bo3=cfg["bo3_name"], roles=", ".join(ROLES),
                              counts="\n".join("- %s: %s" % (k, v) for k, v in counts.items())))
    sources = []
    for k in ("map", "map_ents", "glb", "materials", "markers", "project"):
        p = cfg.get(k)
        if p and os.path.isfile(p):
            sources.append({"kind": k, "path": p, "bytes": os.path.getsize(p), "sha256": sha256(p)})
    man = {"schema": SCHEMA, "version": SCHEMA_VERSION, "made": time.strftime("%Y-%m-%d %H:%M"),
           "map": key, "title": cfg["title"], "bo3_name": cfg["bo3_name"],
           "units": "inches", "unit_scale_to_metres": 0.0254, "axis": {"up": "z", "handedness": "right",
                                                                         "forward_at_yaw0": "+x"},
           "frame": "BO3 source world (Radiant / GrayWolf world coordinates)",
           "angles": "pitch yaw roll, degrees",
           "runtime": "offline handoff data; not loaded by BO7 today",
           "texture_targets": "expected, unverified (see README)",
           "bo3_bone_limit": BO3_BONE_LIMIT, "bo7_bone_limit": BO7_BONE_LIMIT_LABEL, "counts": counts,
           "sources": sources,
           "bo7_placement": bo7_placement(cfg),
           "entry_points": {"entities": "entities.json", "models": "models.json", "geometry": "geometry/manifest.json",
                            "rigs": "rigs/index.json", "readme": "README.md"},
           "files": file_rows(out)}
    with open(os.path.join(out, "manifest.json"), "w", encoding="utf-8") as f:
        json.dump(man, f, indent=1)
    log("%s: done in %.0f s -> %s" % (key, time.time() - t0, out))
    return man


# ================================================================================================ validate
REQ_MAN = {"schema": str, "version": str, "map": str, "bo3_name": str, "units": str, "axis": dict, "counts": dict,
           "files": list, "entry_points": dict}
REQ_ENT = {"id": str, "source": str, "classname": str, "role": str, "subtype": str, "angles": list, "kv": dict}


def validate(key, out_root, check_hash=True, *, save=True):
    out = os.path.join(out_root, key)
    errors, warnings = [], []
    res = {"map": key, "made": time.strftime("%Y-%m-%d %H:%M"), "errors": errors, "warnings": warnings}

    def load(rel):
        p = os.path.join(out, rel)
        if not os.path.isfile(p):
            errors.append("missing %s" % rel)
            return None
        try:
            with open(p, encoding="utf-8") as f:
                return json.load(f)
        except ValueError as exc:
            errors.append("bad JSON %s: %s" % (rel, exc))
            return None
    man = load("manifest.json")
    if man:
        for k, t in REQ_MAN.items():
            if not isinstance(man.get(k), t):
                errors.append("manifest.%s missing or not %s" % (k, t.__name__))
        if man.get("schema") != SCHEMA:
            errors.append("manifest.schema is %r" % man.get("schema"))
        if man.get("units") != "inches" or (man.get("axis") or {}).get("up") != "z":
            errors.append("manifest units/axis are not inches / Z up")
        bad_hash = missing = 0
        for row in man.get("files", []):
            p = os.path.join(out, row["path"])
            if not os.path.isfile(p):
                missing += 1
                if missing <= 20:
                    errors.append("file listed but missing: %s" % row["path"])
                continue
            if os.path.getsize(p) != row["bytes"]:
                bad_hash += 1
                errors.append("size differs: %s" % row["path"])
            elif check_hash and sha256(p) != row["sha256"]:
                bad_hash += 1
                errors.append("sha256 differs: %s" % row["path"])
        res["files_checked"] = len(man.get("files", []))
        res["files_missing"], res["files_changed"] = missing, bad_hash
        for k, rel in man.get("entry_points", {}).items():
            if not os.path.isfile(os.path.join(out, rel)):
                errors.append("entry point %s missing: %s" % (k, rel))
    ed = load("entities.json")
    nan = 0
    if ed:
        if ed.get("schema") != SCHEMA:
            errors.append("entities.schema wrong")
        ids = set()
        roles = collections.Counter()
        far, no_clip = [], []
        for e in ed.get("entities", []):
            for k, t in REQ_ENT.items():
                if not isinstance(e.get(k), t):
                    errors.append("entity %s: %s missing" % (e.get("id"), k))
                    break
            if e.get("id") in ids:
                errors.append("duplicate id %s" % e.get("id"))
            ids.add(e.get("id"))
            if e.get("role") not in ROLES:
                errors.append("entity %s: unknown role %s" % (e.get("id"), e.get("role")))
            roles[e.get("role")] += 1
            for k in ("origin", "angles", "visual_origin", "interact_origin", "clip_mins", "clip_maxs", "clip_angles"):
                v = e.get(k)
                if v is not None and (not isinstance(v, list) or len(v) != 3 or not finite(v)):
                    nan += 1
                    if nan <= 20:
                        errors.append("entity %s: %s not 3 finite numbers: %r" % (e.get("id"), k, v))
            fp = e.get("footprint")
            fp_ok = False
            if fp is not None:
                mins, maxs = fp.get("mins"), fp.get("maxs")
                if mins is None or maxs is None:
                    # was a raw KeyError on fp["mins"]/fp["maxs"]; name the entity and the missing key instead
                    nan += 1
                    errors.append("entity %s: footprint missing %s (footprint=%r)"
                                  % (e.get("id"), "mins" if mins is None else "maxs", fp))
                elif not (finite(mins) and finite(maxs)):
                    nan += 1
                    errors.append("entity %s: footprint not finite" % e.get("id"))
                else:
                    fp_ok = True
            if e.get("role") in INTERACTABLE and e.get("origin") and e.get("interactable"):
                if not (e.get("interact_origin") and e.get("footprint") and e.get("interact_radius")):
                    errors.append("interactable %s (%s) lacks interact/footprint data" % (e["id"], e["role"]))
                elif fp_ok:
                    d = point_box_distance(e["interact_origin"], fp["mins"], fp["maxs"])
                    if d > INTERACT_SLACK:
                        far.append({"id": e["id"], "role": e["role"], "targetname": e.get("targetname"),
                                    "distance": round(d, 1), "interact_source": e.get("interact_source")})
            if e.get("role") == "door" and e.get("subtype") not in ("blocker",) and not e.get("clip_mins"):
                no_clip.append({"id": e["id"], "subtype": e.get("subtype"), "targetname": e.get("targetname"),
                                "target": e.get("target"), "origin": e.get("origin")})
        for f_ in far:
            warnings.append("interact_origin %.1f units outside footprint: %s %s (%s)"
                            % (f_["distance"], f_["role"], f_["id"], f_["interact_source"]))
        for d in no_clip:
            warnings.append("door without clip volume: %s %s target=%s" % (d["id"], d["subtype"], d["target"]))
        res["entities"] = len(ed.get("entities", []))
        res["roles"] = dict(roles)
        res["interact_far"] = far
        res["doors_without_clip"] = no_clip
    res["nan_values"] = nan
    md = load("models.json")
    if md:
        for m in md.get("models", []):
            b = m.get("bounds")
            if b:
                if b.get("mins") is None or b.get("maxs") is None:
                    errors.append("model %s: bounds missing %s"
                                  % (m["name"], "mins" if b.get("mins") is None else "maxs"))
                elif not (finite(b["mins"]) and finite(b["maxs"])):
                    errors.append("model %s bounds not finite" % m["name"])
        res["models"] = len(md.get("models", []))
        miss = [t["name"] for t in md.get("textures", []) if t.get("missing")]
        if miss:
            warnings.append("%d textures missing on disk (first: %s)" % (len(miss), ", ".join(miss[:5])))
    gm = load("geometry/manifest.json")
    if gm:
        gl_bad = 0
        for room in gm.get("rooms", []):
            for k in ("file", "mtl", "gltf", "bin"):
                rel = room["mesh"].get(k)
                if not rel or not os.path.isfile(os.path.join(out, "geometry", rel)):
                    errors.append("room %s: %s missing" % (room["room"], k))
            g = os.path.join(out, "geometry", room["mesh"].get("gltf", ""))
            if os.path.isfile(g):
                with open(g, encoding="utf-8") as f:
                    doc = json.load(f)
                bl = os.path.getsize(os.path.join(os.path.dirname(g), doc["buffers"][0]["uri"])) if doc.get("buffers") else 0
                if doc.get("buffers") and bl != doc["buffers"][0]["byteLength"]:
                    errors.append("room %s: .bin size mismatch" % room["room"])
                for a in doc.get("accessors", []):
                    if "min" in a and not (finite(a["min"]) and finite(a["max"])):
                        gl_bad += 1
                for im in doc.get("images", []):
                    if not os.path.isfile(os.path.normpath(os.path.join(os.path.dirname(g), im["uri"].replace("%20", " ")))):
                        errors.append("room %s: image missing %s" % (room["room"], im["uri"]))
        if gl_bad:
            errors.append("%d glTF accessors with non-finite bounds" % gl_bad)
        res["rooms"] = len(gm.get("rooms", []))
    ri = os.path.join(out, "rigs", "index.json")
    if os.path.isfile(ri):
        with open(ri, encoding="utf-8") as f:
            rd = json.load(f)
        over = []
        for r in rd.get("rigs", []):
            if not isinstance(r.get("bones"), int):
                errors.append("rig %s: bone count missing" % r["key"])
                continue
            if r["bones"] > BO3_BONE_LIMIT:
                over.append(r["key"])
            if r["bones"] == 0 or not r.get("skinned"):
                warnings.append("rig %s: no skeleton/skin" % r["key"])
            if not os.path.isfile(os.path.join(out, r["gltf"])):
                errors.append("rig %s: glTF missing" % r["key"])
        if over:
            errors.append("rigs over BO3's %d-bone limit (BO7 limit UNKNOWN; this check is BO3-only): %s"
                          % (BO3_BONE_LIMIT, ", ".join(over)))
        res["rigs"] = len(rd.get("rigs", []))
        res["bo7_bone_limit"] = BO7_BONE_LIMIT_LABEL
        res["rig_bones"] = dict(collections.Counter(r.get("bones") for r in rd.get("rigs", [])))
    else:
        warnings.append("no rigs/index.json")
    res["ok"] = not errors
    if save:
        with open(os.path.join(out, "validation.json"), "w", encoding="utf-8") as f:
            json.dump(res, f, indent=1)
    log("validate %s: %s - %d errors, %d warnings (entities %s, rooms %s, rigs %s, NaN %d)" % (
        key, "PASS" if res["ok"] else "FAIL", len(errors), len(warnings), res.get("entities"), res.get("rooms"),
        res.get("rigs"), nan))
    for e in errors[:15]:
        log("  ERROR " + e)
    for w in warnings[:8]:
        log("  warn  " + w)
    if len(warnings) > 8:
        log("  ... %d more warnings in validation.json" % (len(warnings) - 8))
    return res


# ================================================================================================ main
def main():
    global OUT_ROOT, EXPORT, BO3_PROJECT, BO3_TOOLS, LEGO_WORK, GW, MAPS
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cmd", choices=["build", "validate", "rigs", "list"])
    ap.add_argument("map", nargs="?", default="all")
    ap.add_argument("--out", default=OUT_ROOT)
    ap.add_argument("--skip-geometry", action="store_true")
    ap.add_argument("--skip-rigs", action="store_true")
    ap.add_argument("--bw-models", action="store_true", help="also run model_convert.py on the geometry (no .cast)")
    ap.add_argument("--no-hash", action="store_true")
    ap.add_argument("--limit", type=int)
    ap.add_argument("--force", action="store_true")
    ap.add_argument("--maps-config", default=None,
                    help="JSON map config file (env BW_HANDOFF_MAPS_CONFIG); adds maps without editing this file")
    ap.add_argument("--export", default=None, help="map-export root (env BW_HANDOFF_EXPORT)")
    ap.add_argument("--bo3-project", default=None, help="BO3 project root (env BW_BO3_PROJECT)")
    ap.add_argument("--bo3-tools", default=None, action="append",
                    help="BO3 install root(s), repeatable or os.pathsep-separated (env BW_BO3_TOOLS)")
    ap.add_argument("--lego-work", default=None, action="append",
                    help="LEGO .blend work root(s), repeatable or os.pathsep-separated (env BW_HANDOFF_LEGO_WORK)")
    a = ap.parse_args()
    OUT_ROOT = a.out
    try:
        # merge (claude-muse-b1): only build / rigs need the folders; list / validate keep working without them
        EXPORT, BO3_PROJECT, BO3_TOOLS, LEGO_WORK = resolve_paths(
            export=a.export, bo3_tools=a.bo3_tools, lego_work=a.lego_work, bo3_project=a.bo3_project,
            check_exists=a.cmd in ("build", "rigs"))
    except HandoffError as exc:
        raise SystemExit(str(exc))
    GW = os.path.join(EXPORT, r"giant\graywolf\bo3")
    try:
        MAPS = load_maps(a.maps_config)
    except HandoffError as exc:
        raise SystemExit(str(exc))
    keys = list(MAPS) if a.map == "all" else [a.map]
    for k in keys:
        if a.cmd in ("build", "validate") and k not in MAPS:
            raise SystemExit("unknown map %s (choose %s)" % (k, ", ".join(MAPS)))
    if a.cmd == "list":
        for k, c in MAPS.items():
            log("%-10s %-28s %s" % (k, c["bo3_name"], c.get("map") or c.get("map_ents")))
        return 0
    if a.cmd == "rigs":
        build_rig_cache(a.limit, a.force, a.out)
        return 0
    if a.cmd == "build":
        if not a.skip_rigs:
            build_rig_cache(a.limit, a.force, a.out)
        try:
            for k in keys:
                build(k, a.out, a.skip_geometry, a.skip_rigs, a.bw_models)
        except HandoffError as exc:
            raise SystemExit(str(exc))
        for k in keys:
            validate(k, a.out, not a.no_hash)
        return 0
    rc = 0
    for k in keys:
        if not validate(k, a.out, not a.no_hash)["ok"]:
            rc = 1
    return rc


if __name__ == "__main__":
    sys.exit(main())
