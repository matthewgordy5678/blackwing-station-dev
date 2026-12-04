r"""port_bo3_map_oldcod.py - MAP PORT: the owner's Black Ops III Radiant map -> a World at War (T4) / Black Ops 1 (T5)
Radiant map (12-01, claude-old-cod-waw-bo1). Also the T7 -> T4/T5 converter that tools\export_to_oldcod.py uses for
the Map Maker's WaW / BO1 target (one conversion, two entry points).

    py -3.12 tools\port_bo3_map_oldcod.py port --game waw|bo1 --preset mustafar_start
    py -3.12 tools\port_bo3_map_oldcod.py port --game bo1 --map <bo3 .map> --name <out name> [--rect x0 y0 x1 y1 ...]
    py -3.12 tools\port_bo3_map_oldcod.py survey             effort list for every BO3 map of the owner (no output map)

What the conversion does (BO3 "iwmap 4" with guids / layers -> the T4 / T5 "iwmap 4" text):
  - drops guid / layer lines and the T7-only layer header; brush face lines keep their 13-number tail (the same in T4-T7)
  - materials: data\<game>_export\model_map.json "materials" (clip / caulk / trigger / sky ...); stock T7 materials ->
    caulk; the owner's own materials keep their name (listed in materials_needed.txt with the PNG to make them from)
  - patches (curve / mesh blocks): T7 patch syntax is not T4/T5's - dropped and counted (the Mustafar map has none)
  - entities, per class (keys kept from a whitelist, the rest counted in the report):
      worldspawn          T4/T5 sun keys; info_volume (zones) kept; info_player_start / initial_spawn_points kept
      riser / spawn structs  -> one zombie actor spawner each (class + riser key from the model map), targetname = the
                          zone's spawner name; the BO3 actor_spawner pair above the map is dropped
      zombie_door triggers + their script_brushmodel slabs: kept (same keys in T4/T5: zombie_cost, script_flag, target,
                          script_vector, script_transition_time)
      stock perk prefabs  -> trigger_use "zombie_vending" + the machine script_model (the game's own vending model) when
                          that perk exists in the game, else a script_struct "bw_perk_machine" (tools\perk_oldcod_gen.py)
      wall-buys           -> trigger_use "weapon_upgrade" with zombie_weapon_upgrade = the game's gun (model map)
      magic box           -> the game's treasure chest prefab + a "bw_box_spot" struct (prefab path UNVERIFIED)
      PaP / power switch  -> BO1 PaP trigger + machine; WaW (no PaP) / power: marker structs + README lines
      misc_model          -> kept when the xmodel is the owner's own (model_export); stock T7 models dropped (listed)
      lights              -> origin / _color / radius / intensity only; reflection probes kept; T7 volumes dropped
  - optional crop: --rect boxes (a brush / entity is kept when its centre is inside one, + --margin)
Model check (models_check.json): every kept misc_model's xmodel_export (owner's project, READ ONLY) against the old
limits (bones, verts, tris, materials, texture size / power of two) -> ok / must be simplified, with reasons.
Nothing of the game's or of a ripped asset is copied: the output is the .map, scripts and lists. assets_to_copy.txt
names the owner's model_export / texture files to bring over by hand (README step).

UNVERIFIED: World at War / Black Ops 1 and their Mod Tools are not installed on this PC (2026-12-01).
"""
import argparse
import json
import math
import os
import re
import struct
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import oldcod_target as OT  # noqa: E402

REPO = os.path.dirname(HERE)
OWNER_BO3 = os.environ.get("BW_BO3_PROJECT") or os.path.join(os.path.expanduser("~"), "Desktop", "zm_battlefront_outbreak",
                                                                "zm_battlefront_outbreak")
HEADER_OLD = ["iwmap 4", '"000_Global" flags  active', '"The Map" flags  ']
WORLD_OLD = [("classname", "worldspawn"), ("ambient", ".08"), ("_color", "1 1 1"), ("sundirection", "-45 135 0"),
             ("suncolor", "1 0.93 0.82"), ("sunlight", "1.3"), ("diffusefraction", ".35")]
PRESETS = {
    "mustafar_start": {
        "map": os.path.join("map2", "zm_battlefront_mustafar.map"),
        "name": "zm_bw_mustafar_start",
        "title": "Mustafar start area (hangar + ramp + rock slab = BO3 start_zone)",
        # data\maps\startroom_bo3_mustafar.json 'about': start_zone volume
        "rects": [(-1792, -4288, 512, -2240), (-1472, -2240, 192, -1792), (-1152, -4928, -128, -4288)],
        "keep_zones": ["start_zone"],
    },
}
KEEP_KEYS = {
    "info_volume": {"targetname", "target", "script_noteworthy", "script_string"},
    "info_player_start": {"origin", "angles"},
    "trigger_use": {"targetname", "target", "zombie_cost", "script_flag", "script_noteworthy", "script_string",
                    "zombie_weapon_upgrade", "spawnflags"},
    "trigger_radius": {"targetname", "target", "radius", "height", "spawnflags", "origin", "script_noteworthy", "script_flag"},
    "trigger_multiple": {"targetname", "target", "spawnflags", "script_noteworthy", "script_flag"},
    "trigger_hurt": {"targetname", "dmg", "spawnflags", "script_noteworthy"},
    "script_brushmodel": {"targetname", "target", "script_string", "script_vector", "script_angles",
                          "script_transition_time", "script_noteworthy", "script_flag", "spawnflags"},
    "script_model": {"origin", "angles", "model", "targetname", "target", "script_noteworthy", "modelscale"},
    "misc_model": {"origin", "angles", "model", "modelscale"},
    "light": {"origin", "_color", "radius", "intensity"},
    "reflection_probe": {"origin"},
    "script_struct": None,     # structs keep every key except the T7-only ones below
}
T7_KEYS = re.compile(r"^(guid|layer|zbarrier.*|barrieranimtime|showalternatemodel|showupgradedmodel|ssi\d*|wsi|fsi|lutmaterial|"
                     r"num\w*ShadowSlices|state_alias_\d|sky_intensity_factor\d|lightingquality|samplescale|export|MAKEROOM|"
                     r"ALERTONSPAWN|SCRIPT_FORCESPAWN|SPAWNER|engage\w+Dist|sm_active_count_\w+|shadow_casting|DYNAMICPATH|"
                     r"high_detail|in_play_space|ao_\w+|blend_\w+|box|client_server|debug\w*|exploderFade|grid_density|"
                     r"placement_offset|size_max|size_min|name|_bw_note|script_disable_bleeder|script_dropammo)$")
DROP_CLASSES = {"volume_sun", "umbra_volume", "volume_fpstool", "volume_exposure", "volume_worldfog", "zbarrier_zmcore_MagicBox",
                "actor_spawner_zm_factory_zombie", "actor_spawner_zm_factory_zombie_dog", "volume_lightgrid", "volume_decal",
                "lightprobe_volume", "volume_umbra"}
STOCK_T7_MODEL = re.compile(r"^(p7_|p6_|wpn_t7_|c_zom_|c_t7_|t7_|zombie_wolf$|veh_t7_|fx_|tag_origin$|zm_[a-z]+_t7)")
FACE_RE = re.compile(r"^\s*(\(\s*\S+\s+\S+\s+\S+\s*\)\s*\(\s*\S+\s+\S+\s+\S+\s*\)\s*\(\s*\S+\s+\S+\s+\S+\s*\))\s+(\S+)(.*)$")
PT_RE = re.compile(r"\(\s*(\S+)\s+(\S+)\s+(\S+)\s*\)")


# ---------------------------------------------------------------- parse (raw, lossless for brush faces)
def parse(text):
    """-> [entity {"keys": [(k, v)], "brushes": [[face line]], "patches": n}] ; header ignored"""
    lines = text.splitlines()
    i, n, ents = 0, len(lines), []
    while i < n and not lines[i].startswith("// entity"):
        i += 1
    while i < n:
        s = lines[i].strip()
        if not s.startswith("// entity"):
            i += 1
            continue
        i += 1
        while i < n and lines[i].strip() != "{":
            i += 1
        i += 1
        ent = {"keys": [], "brushes": [], "patches": 0}
        while i < n:
            s = lines[i].strip()
            if s == "}":
                i += 1
                break
            if s.startswith("// brush"):
                i += 1
                while i < n and lines[i].strip() != "{":
                    i += 1
                i += 1
                depth, faces, patch = 1, [], False
                while i < n and depth:
                    t = lines[i].strip()
                    if t.endswith("{") or t == "{":
                        depth += 1
                    elif t == "}":
                        depth -= 1
                    elif t in ("mesh", "curve") or t.startswith("mesh") or t.startswith("curve"):
                        patch = True
                    elif t.startswith("(") and not patch:
                        faces.append(lines[i])
                    i += 1
                if patch:
                    ent["patches"] += 1
                elif faces:
                    ent["brushes"].append(faces)
                continue
            m = re.match(r'^"([^"]*)"\s+"([^"]*)"$', s)
            if m:
                ent["keys"].append((m.group(1), m.group(2)))
            i += 1
        ents.append(ent)
    return ents


def brush_box(faces):
    xs, ys, zs = [], [], []
    for f in faces:
        for p in PT_RE.findall(f)[:3]:
            try:
                xs.append(float(p[0])); ys.append(float(p[1])); zs.append(float(p[2]))
            except ValueError:
                pass
    if not xs:
        return None
    return (min(xs), min(ys), min(zs), max(xs), max(ys), max(zs))


def vec(s, default=(0.0, 0.0, 0.0)):
    try:
        v = [float(x) for x in (s or "").split()]
        return tuple(v[:3]) if len(v) >= 3 else default
    except ValueError:
        return default


def fmt(v):
    v = round(float(v), 3)
    return "%g" % (0.0 if v == 0 else v)


def fvec(p):
    return " ".join(fmt(c) for c in p)


def box_faces(c, h, mat):
    """an axis box in the T4/T5 face format (the winding export_to_bo3 / the owner's gen_map use)"""
    cx, cy, cz = c
    hx, hy, hz = h
    x0, y0, z0, x1, y1, z1 = cx - hx, cy - hy, cz - hz, cx + hx, cy + hy, cz + hz
    faces = [((x1, y1, z0), (x0, y1, z0), (x0, y0, z0)), ((x0, y0, z1), (x0, y1, z1), (x1, y1, z1)),
             ((x0, y0, z1), (x1, y0, z1), (x1, y0, z0)), ((x1, y0, z1), (x1, y1, z1), (x1, y1, z0)),
             ((x1, y1, z1), (x0, y1, z1), (x0, y1, z0)), ((x0, y1, z1), (x0, y0, z1), (x0, y0, z0))]
    tail = "%s 64 64 0 0 0 0 lightmap_gray 16384 16384 0 0 0 0" % mat
    return [" " + " ".join("( %s %s %s )" % (fmt(a), fmt(b), fmt(cc)) for a, b, cc in f) + " " + tail for f in faces]


# ---------------------------------------------------------------- convert
class Conv:
    def __init__(self, game, mm=None, rects=None, margin=64.0, keep_zones=None, owner_models=None):
        self.game = OT.norm_game(game)
        self.mm = mm or OT.model_map(self.game)
        self.rects = rects or []
        self.margin = margin
        self.keep_zones = set(keep_zones or [])
        self.owner_models = owner_models if owner_models is not None else owner_model_index()
        self.out = []                 # [(keys, brushes)]
        self.world = []
        self.rep = {"game": self.game, "counts": {}, "dropped_classes": {}, "dropped_keys": {}, "dropped_models": {},
                    "materials_remapped": {}, "owner_materials": {}, "owner_models": {}, "notes": [], "patches_dropped": 0}

    def count(self, k, n=1, where="counts"):
        d = self.rep[where]
        d[k] = d.get(k, 0) + n

    def inside(self, x, y, extra=0.0):
        if not self.rects:
            return True
        m = self.margin + extra
        return any(r[0] - m <= x <= r[2] + m and r[1] - m <= y <= r[3] + m for r in self.rects)

    def mat(self, m):
        mats = self.mm["materials"]
        if m in mats:
            new = mats[m] or "caulk"
        elif m.startswith(("t7_", "core_", "p7_", "mtl_t7", "luts_", "i_")) or m.startswith("t6_"):
            new = mats.get("stock_t7_fallback", "caulk")
        else:
            self.count(m, 1, "owner_materials")
            return m
        if new != m:
            self.count("%s -> %s" % (m, new), 1, "materials_remapped")
        return new

    def faces(self, faces):
        out = []
        for f in faces:
            m = FACE_RE.match(f)
            if not m:
                continue
            out.append(" %s %s%s" % (m.group(1), self.mat(m.group(2)), m.group(3)))
        return out

    def ent(self, keys, brushes=()):
        self.out.append((keys, list(brushes)))
        cls = dict(keys).get("classname", "?")
        self.count(cls)

    def struct(self, keys):
        self.ent([("classname", "script_struct")] + keys)

    def clean(self, keys, cls):
        allow = KEEP_KEYS.get(cls)
        out = []
        for k, v in keys:
            if k == "classname":
                continue
            if (allow is not None and k not in allow and k not in ("origin", "angles")) or T7_KEYS.match(k):
                self.count("%s.%s" % (cls, k), 1, "dropped_keys")
                continue
            out.append((k, v))
        return [("classname", cls)] + out

    def ent_center(self, e):
        k = dict(e["keys"])
        if "origin" in k:
            return vec(k["origin"])
        boxes = [b for b in (brush_box(f) for f in e["brushes"]) if b]
        if not boxes:
            return None
        return (sum((b[0] + b[3]) / 2 for b in boxes) / len(boxes), sum((b[1] + b[4]) / 2 for b in boxes) / len(boxes),
                sum((b[2] + b[5]) / 2 for b in boxes) / len(boxes))

    # -------------------------------------------------------------- per class
    def run(self, ents):
        E = self.mm["entities"]
        for e in ents:
            self.rep["patches_dropped"] += e["patches"]
        world = ents[0] if ents and dict(ents[0]["keys"]).get("classname") == "worldspawn" else None
        if world:
            for faces in world["brushes"]:
                b = brush_box(faces)
                if b is None or not self.inside((b[0] + b[3]) / 2, (b[1] + b[4]) / 2):
                    self.count("world_brushes_cropped")
                    continue
                self.world.append(self.faces(faces))
                self.count("world_brushes")
        for e in ents[1:] if world else ents:
            k = dict(e["keys"])
            cls = k.get("classname", "?")
            c = self.ent_center(e)
            zone_keep = cls == "info_volume" and k.get("targetname") in self.keep_zones
            big = 2048.0 if cls == "misc_model" and str(k.get("model", "")).startswith("zm_mus_bldg") else 0.0
            if c is not None and not zone_keep and not self.inside(c[0], c[1], big):
                self.count("entities_cropped")
                continue
            if cls in DROP_CLASSES:
                self.count(cls, 1, "dropped_classes")
                continue
            self.one(e, k, cls, E)
        return self

    def one(self, e, k, cls, E):
        o = k.get("origin", "0 0 0")
        yaw = vec(k.get("angles", "0 0 0"))[1]
        if cls == "script_struct":
            sn, tn = k.get("script_noteworthy", ""), k.get("targetname", "")
            if sn in ("riser_location", "spawn_location", "faller_location", "dog_location") and tn.endswith("_spawners"):
                self.spawner(k, sn, E)
                return
            if tn == "treasure_chest_use":
                self.box(k, E)
                return
            if tn == "bw_perk_spot":
                self.perk([sn, sn.replace("_", "")], vec(o), yaw, E)
                return
            if tn == "weapon_upgrade":
                self.wallbuy(k.get("zombie_weapon_upgrade", ""), vec(o), yaw, E)
                return
            self.ent(self.clean(e["keys"], "script_struct"))
            return
        if cls == "misc_prefab":
            self.prefab(k, E)
            return
        if cls in ("misc_model", "script_model"):
            m = k.get("model", "")
            if m in self.owner_models:
                self.count(m, 1, "owner_models")
                self.ent(self.clean(e["keys"], cls))
            elif "models" in self.mm and m in self.mm["models"]:
                keys = [(kk, self.mm["models"][m] if kk == "model" else v) for kk, v in e["keys"]]
                self.ent(self.clean(keys, cls))
            else:
                self.count(m or "(none)", 1, "dropped_models")
            return
        if cls == "light":
            keys = self.clean(e["keys"], "light")
            if "radius" not in dict(keys):
                keys.append(("radius", "300"))
            self.ent(keys)
            return
        if cls in KEEP_KEYS or cls in ("info_player_start",):
            brushes = [self.faces(f) for f in e["brushes"]]
            self.ent(self.clean(e["keys"], cls), brushes)
            return
        self.count(cls, 1, "dropped_classes")

    def spawner(self, k, kind, E):
        if kind == "dog_location":
            keys = [("classname", E["dog_spawner_class"]), ("targetname", E["dog_spawner_targetname"])]
        else:
            keys = [("classname", E["zombie_spawner_class"]), ("targetname", k.get("targetname"))]
            keys += list(E["zombie_spawner_keys"].items())
            if kind == "riser_location":
                keys.append(tuple(E["riser_key"]))
        keys += [("origin", k.get("origin", "0 0 0")), ("angles", k.get("angles", "0 0 0"))]
        self.ent(keys)
        self.count("zombie_spawners_from_structs")

    def box(self, k, E):
        o, a = k.get("origin", "0 0 0"), k.get("angles", "0 0 0")
        self.ent([("classname", "misc_prefab"), ("model", E["box_prefab"]), ("origin", o), ("angles", a)])
        self.struct([("targetname", "bw_box_spot"), ("origin", o), ("angles", a), ("zombie_cost", k.get("zombie_cost", "950")),
                     ("script_noteworthy", k.get("script_noteworthy", "start_chest"))])
        self.rep["notes"].append("Magic box at %s: the game's treasure chest prefab '%s' (UNVERIFIED path) + a bw_box_spot struct."
                                 % (o, E["box_prefab"]))

    def wallbuy(self, bo3_name, origin, yaw, E):
        gun = self.mm["weapons_by_bo3_id"].get(bo3_name) or match_gun(bo3_name, self.mm)
        if not gun:
            cls = re.split(r"[_\d]", bo3_name)[0] if bo3_name else "ar"
            gun = self.mm["weapons_by_class"].get(cls, self.mm["weapons_by_class"]["ar"])
            self.rep["notes"].append("Wall-buy '%s': no %s twin, stand-in %s." % (bo3_name, self.game, gun))
        c = (origin[0], origin[1], origin[2] + 40)
        self.ent([("classname", "trigger_use"), ("targetname", E["wallbuy_trigger_targetname"]),
                  ("zombie_weapon_upgrade", gun), ("script_noteworthy", bo3_name or gun)],
                 [box_faces(c, (32, 32, 40), "trigger")])
        self.count("wallbuys")

    def perk(self, words, origin, yaw, E):
        al = self.mm["perk_aliases"]
        pid = next((al.get(w, w) for w in words if al.get(w, w) in self.mm["perks"]), None)
        o = fvec(origin)
        if pid:
            p = self.mm["perks"][pid]
            self.ent([("classname", "trigger_use"), ("targetname", E["perk_trigger_targetname"]),
                      ("script_noteworthy", p["specialty"]), ("target", p["machine"])],
                     [box_faces((origin[0], origin[1], origin[2] + 48), (40, 40, 48), "trigger")])
            self.ent([("classname", "script_model"), ("model", p["model"]), ("targetname", p["machine"]), ("origin", o),
                      ("angles", "0 %s 0" % fmt(yaw))])
            self.count("perks_stock")
        else:
            self.struct([("targetname", "bw_perk_machine"), ("origin", o), ("angles", "0 %s 0" % fmt(yaw)),
                         ("script_noteworthy", "_".join(words[:1]))])
            self.count("perks_blackwing_spot")

    def prefab(self, k, E):
        m = k.get("model", "")
        base = os.path.splitext(os.path.basename(m))[0]
        origin, yaw = vec(k.get("origin")), vec(k.get("angles", "0 0 0"))[1]
        if "bgb" in base or "gum" in base:
            self.struct([("targetname", "bw_gum_spot"), ("origin", fvec(origin)), ("angles", "0 %s 0" % fmt(yaw))])
            self.rep["notes"].append("Gobblegum machine at %s: WaW / BO1 have no gums - a bw_gum_spot struct marks it." % fvec(origin))
            self.count("gum_spots")
        elif base.startswith("vending_") and base.endswith("_struct"):
            w = base[len("vending_"):-len("_struct")]
            words = [w, {"juggernaut": "juggernog", "sleight": "speed_cola", "doubletap": "double_tap", "revive": "quick_revive",
                         "marathon": "stamin_up", "additionalprimaryweapon": "mule_kick"}.get(w, w)]
            self.perk(words, origin, yaw, E)
        elif base.startswith("spawnable_weapon_"):
            self.wallbuy(base[len("spawnable_weapon_"):], origin, yaw, E)
        elif base.startswith("vending_weapon_upgrade"):
            if E.get("pap_supported"):
                self.ent([("classname", "trigger_use"), ("targetname", E["pap_trigger_targetname"]), ("target", "bw_pap_machine")],
                         [box_faces((origin[0], origin[1], origin[2] + 48), (40, 40, 48), "trigger")])
                self.ent([("classname", "script_model"), ("model", E["pap_model"]), ("targetname", "bw_pap_machine"),
                          ("origin", fvec(origin)), ("angles", "0 %s 0" % fmt(yaw))])
                self.count("pap")
            else:
                self.struct([("targetname", "bw_pap_spot"), ("origin", fvec(origin)), ("angles", "0 %s 0" % fmt(yaw))])
                self.rep["notes"].append("Pack-a-Punch at %s: World at War has no PaP - a bw_pap_spot struct marks it." % fvec(origin))
        elif base == "power_switch":
            self.struct([("targetname", "bw_power_switch"), ("origin", fvec(origin)), ("angles", "0 %s 0" % fmt(yaw))])
            self.rep["notes"].append("Power switch at %s: place the game's power switch prefab there (bw_power_switch struct)."
                                     % fvec(origin))
        else:
            self.count(m, 1, "dropped_classes")

    # -------------------------------------------------------------- text
    def text(self):
        lines = list(HEADER_OLD)
        ents = [(list(WORLD_OLD), self.world)] + self.out
        for i, (keys, brushes) in enumerate(ents):
            lines += ["// entity %d" % i, "{"]
            for kk, v in keys:
                lines.append('"%s" "%s"' % (kk, str(v).replace('"', "'")))
            for j, faces in enumerate(brushes):
                lines += ["// brush %d" % j, "{"] + faces + ["}"]
            lines.append("}")
        return "\n".join(lines) + "\n"


def convert_text(text, game, **kw):
    c = Conv(game, **kw).run(parse(text))
    return c.text(), c


def match_gun(name, mm):
    """a gun of this game whose name holds a word of ours ('smg_thompson' -> 'thompson'), else None"""
    guns = sorted(set(mm["weapons_by_bo3_id"].values()) | set(mm["weapons_by_class"].values()))
    for tok in [t for t in re.split(r"[_\d]+", (name or "").lower()) if len(t) >= 4]:
        for g in guns:
            if tok in g:
                return g
    return None


# ---------------------------------------------------------------- validation of the old-format text
def validate_old(text):
    probs = []
    if not text.startswith("iwmap 4"):
        probs.append("header is not 'iwmap 4'")
    if "guid" in text:
        probs.append("T7 guid lines left")
    if re.search(r"^layer ", text, re.M):
        probs.append("T7 layer lines left")
    if text.count("{") != text.count("}"):
        probs.append("unbalanced braces")
    ents = parse(text)
    if not ents or dict(ents[0]["keys"]).get("classname") != "worldspawn":
        probs.append("entity 0 is not worldspawn")
    tails = set()
    bad = 0
    for e in ents:
        for faces in e["brushes"]:
            if len(faces) < 4:
                bad += 1
            for f in faces:
                m = FACE_RE.match(f)
                if not m:
                    bad += 1
                    continue
                tails.add(len(m.group(3).split()))
    if bad:
        probs.append("%d broken brushes / faces" % bad)
    if tails and tails != {13}:
        probs.append("face tails %s (T4/T5: 13 numbers after the material)" % sorted(tails))
    names = {dict(e["keys"]).get("targetname") for e in ents if dict(e["keys"]).get("classname") == "script_brushmodel"}
    for e in ents:
        k = dict(e["keys"])
        if k.get("targetname") == "zombie_door" and k.get("target") not in names:
            probs.append("zombie_door -> %s has no slab" % k.get("target"))
    return probs, ents


# ---------------------------------------------------------------- owner models + limits
def owner_model_index(root=None):
    """xmodel name -> its xmodel_export path in the owner's BO3 project (READ ONLY)"""
    root = root or OWNER_BO3
    out = {}
    d = os.path.join(root, "model_export")
    if os.path.isdir(d):
        for base, _dirs, files in os.walk(d):
            for f in files:
                if f.endswith(".xmodel_export"):
                    out.setdefault(f[:-len(".xmodel_export")], os.path.join(base, f))
    return out


_TEX = None


def texture_index(root=None):
    global _TEX
    if _TEX is None:
        _TEX = {}
        d = os.path.join(root or OWNER_BO3, "texture_assets")
        if os.path.isdir(d):
            for base, _dirs, files in os.walk(d):
                for f in files:
                    _TEX.setdefault(f.lower(), os.path.join(base, f))
    return _TEX


def image_size(path):
    try:
        with open(path, "rb") as fh:
            head = fh.read(32)
        if head[:8] == b"\x89PNG\r\n\x1a\n":
            return struct.unpack(">II", head[16:24])
        if path.lower().endswith(".tga") and len(head) >= 16:
            return struct.unpack("<HH", head[12:16])
        if head[:4] == b"DDS ":
            h, w = struct.unpack("<II", head[12:20])
            return w, h
    except OSError:
        pass
    return None


def xmodel_stats(path):
    st = {"bones": 0, "verts": 0, "tris": 0, "materials": 0, "images": [], "version": None}
    with open(path, encoding="utf-8", errors="replace") as fh:
        for line in fh:
            if line.startswith("VERSION"):
                st["version"] = line.split()[1]
            elif line.startswith("NUMBONES"):
                st["bones"] = int(line.split()[1])
            elif line.startswith("NUMVERTS"):
                st["verts"] += int(line.split()[1])
            elif line.startswith("NUMFACES"):
                st["tris"] += int(line.split()[1])
            elif line.startswith("NUMMATERIALS"):
                st["materials"] = int(line.split()[1])
            elif line.startswith("MATERIAL "):
                m = re.findall(r'"([^"]*)"', line)
                if len(m) >= 3:
                    st["images"].append(m[2])
    return st


def check_model(name, path, limits):
    st = xmodel_stats(path)
    why = []
    if st["version"] not in ("6", str(limits.get("xmodel_export_version", 6))):
        why.append("xmodel_export VERSION %s (T4/T5 read 6)" % st["version"])
    if st["bones"] > limits["max_bones"]:
        why.append("%d bones > %d" % (st["bones"], limits["max_bones"]))
    if st["verts"] > limits["max_verts_per_model"]:
        why.append("%d verts > %d" % (st["verts"], limits["max_verts_per_model"]))
    if st["tris"] > limits["max_tris_per_model"]:
        why.append("%d tris > %d" % (st["tris"], limits["max_tris_per_model"]))
    if st["materials"] > limits["max_materials_per_model"]:
        why.append("%d materials > %d" % (st["materials"], limits["max_materials_per_model"]))
    warn = []
    if limits.get("max_tris_comfortable") and st["tris"] > limits["max_tris_comfortable"]:
        warn.append("%d tris: heavy for T4/T5 (add LODs)" % st["tris"])
    imgs = []
    tex = texture_index()
    for im in st["images"]:
        p = tex.get(os.path.basename(im).lower())
        sz = image_size(p) if p else None
        rec = {"image": im, "found": bool(p), "size": list(sz) if sz else None, "path": p}
        if sz:
            w, h = sz
            if max(w, h) > limits["max_texture_side"]:
                why.append("%s is %dx%d > %d" % (im, w, h, limits["max_texture_side"]))
            if limits.get("texture_power_of_two") and (w & (w - 1) or h & (h - 1)):
                why.append("%s is %dx%d (not a power of two)" % (im, w, h))
        imgs.append(rec)
    return {"model": name, "xmodel_export": path, "stats": {k: v for k, v in st.items() if k != "images"}, "images": imgs,
            "verdict": "must be simplified" if why else "ok", "why": why, "warn": warn}


# ---------------------------------------------------------------- the port
def zone_links_old(game, links, start_zone, mm):
    fn = mm["entities"]["zone_manager"]
    L = ["// zone_links.gsc - written by tools/port_bo3_map_oldcod.py / export_to_oldcod.py for %s (UNVERIFIED)."
         % OT.GAME_TITLE[game],
         "// Paste into maps\\<map>.gsc; before maps\\_zombiemode::main(); set  level.zone_manager_init_func = ::bw_zone_init;",
         "// and the start zone(s) for the zone manager: \"%s\"." % start_zone, "bw_zone_init()", "{",
         "    flag_init(\"always_on\");", "    flag_set(\"always_on\");"]
    for a, b, flag, why in links:
        L.append("    %s(\"%s\", \"%s\", \"%s\");    // %s" % (fn, a, b, flag, why))
    L += ["}", ""]
    return "\n".join(L)


def links_from_map(ents):
    """door triggers (script_flag) between zone volumes: the zone each door's trigger touches on either side"""
    vols = []
    for e in ents:
        k = dict(e["keys"])
        if k.get("classname") == "info_volume" and k.get("targetname"):
            for f in e["brushes"]:
                b = brush_box(f)
                if b:
                    vols.append((k["targetname"], b))
    out, seen = [], set()
    for e in ents:
        k = dict(e["keys"])
        if k.get("targetname") != "zombie_door" or not e["brushes"]:
            continue
        b = brush_box(e["brushes"][0])
        if not b:
            continue
        zs = sorted({z for z, v in vols if not (b[3] + 64 < v[0] or v[3] + 64 < b[0] or b[4] + 64 < v[1] or v[4] + 64 < b[1])})
        for i, a in enumerate(zs):
            for c in zs[i + 1:]:
                if (a, c) not in seen:
                    seen.add((a, c))
                    out.append((a, c, k.get("script_flag") or "enter_" + c, "door " + str(k.get("target"))))
    return out


README_PORT = """# {name} - {title}

{game_title} Radiant map ported from the owner's Black Ops III map `{src}` by `tools/port_bo3_map_oldcod.py` ({stamp}).

STATUS: {verified}

## Files
- `map_source/{name}.map` - the Radiant map (iwmap 4, T4/T5 face format, no guids / layers)
- `zone_links.gsc` - zone adjacency lines for maps\\{name}.gsc (old zone manager syntax)
- `materials_needed.txt` - the owner's own materials the map uses: make each one in Asset Manager (world phong / lambert)
  from the PNG named there
- `models_check.json` - every owner xmodel the map places, against the {short} limits (ok / must be simplified + why)
- `assets_to_copy.txt` - owner model_export / texture files to bring over by hand (NOT copied here: game / ripped
  assets never go into this folder)
- `port_report.json` - counts, what was dropped / remapped

## Counts
{counts}

## Install ({short})
1. Copy `map_source\\{name}.map` to `<{short} root>\\map_source\\`. Open it in Radiant ({radiant}).
2. Models: copy the files in assets_to_copy.txt to `<root>\\model_export\\blackwing\\` and `<root>\\texture_assets\\blackwing\\`
   (PNG -> TGA first: the T4/T5 converter reads TGA / DDS), make each xmodel + material in Asset Manager (xmodel type
   rigid, filename model_export\\blackwing\\<name>.xmodel_export). Models marked "must be simplified" in
   models_check.json will not convert until reduced.
3. Script: maps\\{name}.gsc = the stock zombie map template ({template}); paste zone_links.gsc there; add the Blackwing
   scripts from ..\\..\\perks, ..\\..\\box_rounds (their README files) if wanted.
4. Zone file: {zone} - add the xmodels / materials of steps 2 + the scripts.
5. Compile BSP + lights + paths (zombies need path nodes in WaW / BO1: place pathnodes over every floor - the BO3 map
   used a navmesh, which T4/T5 do not have), then build the fast file and run the map.

## Not carried over
{dropped}

## Notes
{notes}
"""


def port(game, src, name, title="", rects=None, keep_zones=None, margin=64.0, out=None):
    game = OT.norm_game(game)
    mm = OT.model_map(game)
    with open(src, encoding="utf-8", errors="replace") as fh:
        text = fh.read()
    new, conv = convert_text(text, game, mm=mm, rects=rects, margin=margin, keep_zones=keep_zones)
    out = out or OT.out_dir(game, os.path.join("maps", name))
    map_path = OT.write_text(os.path.join(out, "map_source", name + ".map"), new)
    probs, ents = validate_old(new)
    rep = conv.rep
    rep["source"] = src
    rep["validation"] = probs or "ok"
    rep["map"] = map_path
    zones = [dict(e["keys"]).get("targetname") for e in ents if dict(e["keys"]).get("classname") == "info_volume"]
    start = "start_zone" if "start_zone" in zones else (zones[0] if zones else "start_zone")
    OT.write_text(os.path.join(out, "zone_links.gsc"), zone_links_old(game, links_from_map(ents), start, mm))
    tex = texture_index()
    mats = ["// owner material -> source image (texture_assets, READ ONLY); make each in Asset Manager"]
    for m in sorted(rep["owner_materials"]):
        hit = [p for f, p in tex.items() if f.startswith(m.lower())][:1]
        mats.append("%s\t%s" % (m, hit[0] if hit else "(no PNG found under texture_assets - check the material's GDT)"))
    OT.write_text(os.path.join(out, "materials_needed.txt"), "\n".join(mats) + "\n")
    models = []
    idx = owner_model_index()
    for m in sorted(rep["owner_models"]):
        models.append(check_model(m, idx[m], mm["limits"]))
    OT.write_json(os.path.join(out, "models_check.json"), {"limits": mm["limits"], "models": models})
    copy = ["# owner files to copy by hand into the %s Mod Tools (README step 2). Source = the owner's BO3 project (READ ONLY)."
            % OT.TARGET_NAMES[game]]
    for r in models:
        copy.append(r["xmodel_export"])
        copy += [i["path"] for i in r["images"] if i["path"]]
    OT.write_text(os.path.join(out, "assets_to_copy.txt"), "\n".join(copy) + "\n")
    rep["models_must_simplify"] = [r["model"] for r in models if r["verdict"] != "ok"]
    rep["models_ok"] = [r["model"] for r in models if r["verdict"] == "ok"]
    OT.write_json(os.path.join(out, "port_report.json"), rep)
    dropped = []
    for what in ("dropped_classes", "dropped_models"):
        for k, v in sorted(rep[what].items(), key=lambda kv: -kv[1]):
            dropped.append("- %s: %s x%d" % (what.replace("_", " "), k, v))
    if rep["patches_dropped"]:
        dropped.append("- patches (T7 curve / mesh syntax): %d" % rep["patches_dropped"])
    E = mm["entities"]
    OT.write_text(os.path.join(out, "README.md"), README_PORT.format(
        name=name, title=title or name, game_title=OT.GAME_TITLE[game], src=src, stamp=OT.stamp(),
        verified=OT.verified_label(game), short=OT.TARGET_NAMES[game],
        counts="\n".join("- %s: %d" % kv for kv in sorted(rep["counts"].items())),
        radiant="CoDWaWRadiant" if game == "waw" else "BlackOps Radiant",
        template="nazi_zombie_prototype / _zombiemode main()" if game == "waw" else "zombie_theater-style _zombiemode main()",
        zone=mm["zone_file"], dropped="\n".join(dropped) or "- nothing",
        notes="\n".join("- " + n for n in rep["notes"] + [
            "Zombie spawners: one %s per BO3 riser / spawn struct (riser key %s) - UNVERIFIED class name, edit "
            "data\\%s_export\\model_map.json." % (E["zombie_spawner_class"], E["riser_key"], game),
            "Lights: %d BO3 lights kept as plain point lights (origin / colour / radius): relight in Radiant." % rep["counts"].get("light", 0),
            "Validation: %s" % ("ok" if not probs else "; ".join(probs))])), crlf=False)
    return {"ok": not probs, "game": game, "out": out, "map": map_path, "problems": probs, "counts": rep["counts"],
            "models_ok": len(rep["models_ok"]), "models_must_simplify": rep["models_must_simplify"],
            "owner_materials": len(rep["owner_materials"]), "dropped_models": sum(rep["dropped_models"].values()),
            "verified": OT.verified_label(game)}


def survey():
    """effort list for every BO3 map of the owner (counts only, no output map)"""
    rows = []
    for rel in ("map_source/zm", "map2", "map3", "map4", "map5"):
        d = os.path.join(OWNER_BO3, rel)
        if not os.path.isdir(d):
            continue
        for f in sorted(os.listdir(d)):
            if not f.endswith(".map"):
                continue
            p = os.path.join(d, f)
            with open(p, encoding="utf-8", errors="replace") as fh:
                ents = parse(fh.read())
            cls, models, patches, brushes = {}, set(), 0, 0
            for e in ents:
                k = dict(e["keys"])
                cls[k.get("classname", "?")] = cls.get(k.get("classname", "?"), 0) + 1
                if k.get("model") and k.get("classname") in ("misc_model", "script_model"):
                    models.add(k["model"])
                patches += e["patches"]
                brushes += len(e["brushes"])
            idx = owner_model_index()
            own = sorted(m for m in models if m in idx)
            heavy = [m for m in own if xmodel_stats(idx[m])["tris"] > 20000]
            hours = round(2 + brushes / 1500 + len(own) * 0.25 + len(heavy) * 1.5 + cls.get("light", 0) / 400
                          + patches / 50, 1)
            rows.append({"map": os.path.relpath(p, OWNER_BO3), "entities": len(ents), "brushes": brushes, "patches": patches,
                         "owner_models": len(own), "heavy_models": heavy, "stock_models": len(models) - len(own),
                         "lights": cls.get("light", 0), "est_hours_per_game": hours})
    return rows


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sp = ap.add_subparsers(dest="cmd", required=True)
    p = sp.add_parser("port")
    p.add_argument("--game", required=True, help="waw / bo1 / both")
    p.add_argument("--preset", choices=sorted(PRESETS))
    p.add_argument("--map")
    p.add_argument("--name")
    p.add_argument("--rect", nargs=4, type=float, action="append", metavar=("X0", "Y0", "X1", "Y1"))
    p.add_argument("--margin", type=float, default=64.0)
    p.add_argument("--zone", action="append", help="keep this zone volume whole")
    sp.add_parser("survey")
    a = ap.parse_args(argv)
    if a.cmd == "survey":
        rows = survey()
        for r in rows:
            print(json.dumps(r))
        print("RESULT " + json.dumps({"ok": True, "maps": rows}))
        return 0
    if a.preset:
        pr = PRESETS[a.preset]
        src, name, rects, zones, title = os.path.join(OWNER_BO3, pr["map"]), pr["name"], pr["rects"], pr["keep_zones"], pr["title"]
    else:
        if not a.map or not a.name:
            ap.error("--map and --name (or --preset)")
        src, name, rects, zones, title = a.map, a.name, [tuple(r) for r in (a.rect or [])], a.zone or [], a.name
    games = OT.GAMES if a.game == "both" else (OT.norm_game(a.game),)
    allres = []
    for g in games:
        res = port(g, src, name, title, rects, zones, a.margin)
        allres.append(res)
        print("[%s] %s: %s - %s" % (g, "OK" if res["ok"] else "PROBLEMS", res["map"], res["problems"] or "valid"))
        print("     counts %s" % res["counts"])
        print("     models ok %d, must simplify %s; owner materials %d; stock models dropped %d"
              % (res["models_ok"], res["models_must_simplify"], res["owner_materials"], res["dropped_models"]))
    print("RESULT " + json.dumps(allres))
    return 0 if all(r["ok"] for r in allres) else 1


if __name__ == "__main__":
    sys.exit(main())
