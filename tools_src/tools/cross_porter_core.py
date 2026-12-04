r"""cross_porter_core.py - Blackwing Cross-Game Porter engine (12-01, claude-cross-porter).

Owner 12-01: "if I want to port any characters or weapons from one game to the other it will work".
Ports ONE character (body / head / viewhands) or ONE weapon (view + world model + stats) from one CoD game to
another, from files ALREADY ON DISK only:
    the owner's own mod assets, official Mod Tools raw / model_export folders, Greyhound / Wraith / Cordycep exports he
    made (licence game-asset-local-only), Asset Hub library entries (their asset_manifest.json licence is carried).
No extraction code, no downloads, nothing is run in a game, nothing is written into kronos\mods, a game folder or the
owner's BO3 project. Output: D:\zm_bo7_staging\ports\<name>_<from>_to_<to>\ (BW_PORTS_OUT moves the root) + README.

Targets (the game list + labels come from data\game_targets.json when it exists - owner 'claude-cod-coverage'):
    MODEL targets   bo3 (T7), waw (T4), bo1 (T5), cod4 (IW3), cod2 (IW2): the model is rewritten as a skinned
                    xmodel_export (bones renamed / collapsed for the target family, weights capped), textures go through
                    the Texture Tool (tools\texture_core.py) to the target's size / format, + GDT, zone lines, the
                    character entry (BO3: the owner's player_characters.json row format via character_bo3_export) or
                    weapon file / GDT with converted stats + Pack-a-Punch version.
    SCRIPT targets  bo2 (Plutonium T6), iw4x (MW2), iw5 (Plutonium MW3): these clients can only setModel / giveWeapon
                    names the game ALREADY ships. A port = the nearest existing model / gun (data\cross_porter\
                    stock_targets.json, data\bo2_plutonium_export\model_map.json) + a GSC that applies it (+ stat
                    overrides a script can really do). Custom models are NOT loadable there - the report says so.
    KRONOS target   bo7: Kronos cannot load models -> nearest existing BO7 body (data\asset_hub_bo7_index.json +
                    data\hero_bodies.json) / BO7 gun stem (data\bo3_export\weapon_map.json, data\weapons_map.json).
    Blocked (online anti-cheat) games are never a target.

Readers (skinned): .xmodel_export (VERSION 5/6/7 text), .semodel (SE Formats binary). Rigid fallback through the Asset
Hub (tools\asset_hub_core.load_source): .obj .gltf .glb .fbx (Blender) .cast - one bone, the report says re-skin.

Every port writes port_report.json + README.txt: what converted, what was mapped to an existing asset, what needs
manual work, the target's limits (tris / bones / influences / texture side), and the licence tag. A local-only licence
(game-asset-local-only / no-redistribute / mod-tools-raw) is written as an Asset Hub asset_manifest.json in the port
folder AND every output file's head sha256 goes into data\asset_hub_local_only_hashes.json (library = ports root),
so tools\publish_safety.py BLOCKS it from any release.

CLI:
  py -3.12 tools\cross_porter_core.py matrix
  py -3.12 tools\cross_porter_core.py character --from bo3 --to waw --name hero --body b.xmodel_export [--head h]
            [--hands v] [--hints "soldier coat"] [--licence auto]
  py -3.12 tools\cross_porter_core.py weapon --from bo1 --to bo3 --name gun [--view v] [--world w] [--stats file]
            [--gun-key ar_standard] [--class ar]
"""
import argparse
import datetime
import hashlib
import json
import math
import os
import re
import shutil
import struct
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
if HERE not in sys.path:
    sys.path.insert(0, HERE)

APP = "Blackwing Cross-Game Porter"
OWNER = "claude-cross-porter"
DATA = os.path.join(ROOT, "data")
GAME_TARGETS_JSON = os.path.join(DATA, "game_targets.json")
STOCK_JSON = os.path.join(DATA, "cross_porter", "stock_targets.json")
HASH_FILE = os.path.join(DATA, "asset_hub_local_only_hashes.json")
DEFAULT_OUT = r"D:\zm_bo7_staging\ports"
HEAD_BYTES = 8 << 20
LOCAL_ONLY = ("game-asset-local-only", "no-redistribute", "mod-tools-raw")
MODEL_EXT = (".xmodel_export", ".semodel", ".obj", ".gltf", ".glb", ".fbx", ".cast")
IMAGE_EXT = (".png", ".tga", ".dds", ".jpg", ".jpeg", ".bmp", ".tif", ".tiff")


class PortError(Exception):
    pass


def _log(msg):
    print(msg)


def out_root():
    return os.environ.get("BW_PORTS_OUT") or DEFAULT_OUT


# ================================================================================================ games
# mode: model = custom models load (Mod Tools); script = setModel / giveWeapon of EXISTING names only; kronos = BO7
# tex = texture_core target used for the texture pass (cod4 / cod2 use the WaW rules: same Asset Manager family)
GAMES = {
    "bo3": {"label": "BO3", "family": "T7", "mode": "model", "bones": 384, "tris": 60000, "influences": 8,
            "tex": "bo3", "max_tex": 4096, "xver": 6, "tools": "Black Ops III Mod Tools (APE + linker)",
            "weapon_fmt": "gdt", "zombies": True},
    "waw": {"label": "WaW", "family": "T4-T5", "mode": "model", "bones": 128, "tris": 15000, "influences": 4,
            "tex": "waw", "max_tex": 2048, "xver": 6, "tools": "World at War Mod Tools (Asset Manager + converter)",
            "weapon_fmt": "weaponfile", "weapon_dir": "weapons\\sp", "suffix": "", "zombies": True},
    "bo1": {"label": "BO1", "family": "T4-T5", "mode": "model", "bones": 128, "tris": 25000, "influences": 4,
            "tex": "bo1", "max_tex": 2048, "xver": 6, "tools": "Black Ops Mod Tools (Asset Manager + converter)",
            "weapon_fmt": "weaponfile", "weapon_dir": "weapons\\sp", "suffix": "_zm", "zombies": True},
    "cod4": {"label": "CoD4", "family": "IW3-IW5", "mode": "model", "bones": 128, "tris": 20000, "influences": 4,
             "tex": "waw", "max_tex": 2048, "xver": 6, "tools": "CoD4 Mod Tools (Asset Manager + converter)",
             "weapon_fmt": "weaponfile", "weapon_dir": "weapons\\mp", "suffix": "_mp", "zombies": False},
    "cod2": {"label": "CoD2", "family": "IW2", "mode": "model", "bones": 128, "tris": 10000, "influences": 4,
             "tex": "waw", "max_tex": 2048, "xver": 6, "tools": "CoD2 Mod Tools (Asset Manager + converter)",
             "weapon_fmt": "weaponfile", "weapon_dir": "weapons\\mp", "suffix": "_mp", "zombies": False},
    "bo2": {"label": "BO2", "family": "T6", "mode": "script", "tools": "Plutonium T6 (GSC scripts only)",
            "zombies": True},
    "iw4x": {"label": "MW2", "family": "IW3-IW5", "mode": "script", "tools": "IW4x (GSC scripts only)",
             "zombies": False},
    "iw5": {"label": "MW3", "family": "IW3-IW5", "mode": "script", "tools": "Plutonium IW5 (GSC scripts only)",
            "zombies": False},
    "bo7": {"label": "BO7", "family": "IW9+", "mode": "kronos", "tools": "Kronos (BO7 offline; no model loading)",
            "zombies": True},
}
# extra SOURCE-only keys: files exported from these games (Greyhound / Cordycep) can be ported FROM, never TO.
SOURCE_ONLY = {"bo4": "BO4", "cw": "Cold War", "vg": "Vanguard", "mw2019": "MW (2019)", "mw2022": "MW II (2022)",
               "mw2023": "MW III (2023)", "bo6": "BO6", "own": "Own / Blender / other engine"}
SOURCE_FAMILY = {"bo4": "T8+", "cw": "T8+", "vg": "IW9+", "mw2019": "IW9+", "mw2022": "IW9+", "mw2023": "IW9+",
                 "bo6": "IW9+", "own": "other"}
BLOCKED_TARGETS = {"bo4", "cw", "coldwar", "vg", "vanguard", "mw2019", "mw19", "mw2022", "mwii", "mw2023", "mwiii",
                   "bo6", "warzone", "bo7online"}
ALIASES = {"t4": "waw", "worldatwar": "waw", "t5": "bo1", "blackops": "bo1", "blackops1": "bo1", "t7": "bo3",
           "blackops3": "bo3", "t6": "bo2", "plutoniumt6": "bo2", "mw2": "iw4x", "iw4": "iw4x", "mw3": "iw5",
           "plutoniumiw5": "iw5", "iw3": "cod4", "cod4mw": "cod4", "iw2": "cod2", "kronos": "bo7",
           "coldwar": "cw", "vanguard": "vg", "other": "own", "blender": "own"}


def _load_game_targets():
    """merge data\\game_targets.json (claude-cod-coverage) into GAMES: labels + blocked list. Read only."""
    try:
        with open(GAME_TARGETS_JSON, encoding="utf-8-sig") as fh:
            d = json.load(fh)
    except (OSError, ValueError):
        return None
    for k, t in (d.get("targets") or {}).items():
        if k in GAMES and isinstance(t, dict) and t.get("label"):
            GAMES[k]["label"] = t["label"]
    for g in ((d.get("blocked") or {}).get("games") or []):
        BLOCKED_TARGETS.add(str(g).lower().replace(" ", ""))
    return d


GAME_TARGETS = _load_game_targets()


def norm_game(g, as_target=False):
    n = str(g or "").strip().lower().replace(" ", "").replace("-", "").replace("(", "").replace(")", "")
    for k, t in GAMES.items():
        if n == t["label"].lower().replace(" ", "").replace("(", "").replace(")", ""):
            n = k
    n = ALIASES.get(n, n)
    if as_target:
        if n in BLOCKED_TARGETS or n in SOURCE_ONLY and n != "own":
            raise PortError("%r is not a target: online anti-cheat game (BO4 / Cold War / Vanguard / MW2019+ / BO6) - "
                            "no Blackwing tool writes for it, ever" % g)
        if n not in GAMES:
            raise PortError("unknown target game %r (targets: %s)" % (g, ", ".join(GAMES)))
        return n
    if n not in GAMES and n not in SOURCE_ONLY:
        raise PortError("unknown source game %r (known: %s)" % (g, ", ".join(list(GAMES) + list(SOURCE_ONLY))))
    return n


def family(g):
    return GAMES[g]["family"] if g in GAMES else SOURCE_FAMILY.get(g, "other")


def label(g):
    return GAMES[g]["label"] if g in GAMES else SOURCE_ONLY.get(g, g)


def tools_installed(g):
    """read-only: is the target's Mod Tools / client on this PC? -> (bool, where or '')"""
    try:
        if g == "bo3":
            import bo3_target as T
            p = getattr(T, "bo3_root", None)
            root = p() if callable(p) else None
            if not root:
                for lib in (r"D:\SteamLibrary\steamapps\common", r"C:\Program Files (x86)\Steam\steamapps\common"):
                    for n in ("Call of Duty Black Ops III", "Call of Duty Black Ops III 455130"):
                        q = os.path.join(lib, n)
                        if os.path.isfile(os.path.join(q, "bin", "linker_modtools.exe")):
                            root = q
            return bool(root), root or ""
        if g in ("waw", "bo1"):
            import oldcod_target as OT
            root, tools = OT.find_install(g)
            return bool(root and "linker" in tools), root or ""
        if g in ("bo2", "iw4x", "iw5"):
            import t6iw_target as TI
            root, _ = TI.find_install(g)
            return bool(root), root or ""
    except Exception:  # noqa: BLE001 - a detection problem only lowers the label to UNVERIFIED
        return False, ""
    return False, ""


def pair_support(src, dst, kind="character"):
    """-> (level, why). level: full | partial | mapped | no"""
    try:
        src = norm_game(src)
        dst = norm_game(dst, as_target=True)
    except PortError as e:
        return "no", str(e)
    t = GAMES[dst]
    sf = family(src)
    rig = ("same skeleton family" if sf == t["family"] else
           "CoD rig: bone names mostly shared, family extras renamed / collapsed" if sf != "other" else
           "non-CoD rig: bones renamed through the alias tables (Mixamo / Unreal / Frostbite) - check the bind")
    if t["mode"] == "script":
        return "mapped", ("%s loads only models / guns the game ships: nearest existing %s + GSC (custom models NOT "
                          "loadable)" % (t["label"], "body" if kind == "character" else "gun"))
    if t["mode"] == "kronos":
        return "mapped", ("Kronos cannot load models: nearest existing BO7 %s" % ("body" if kind == "character" else
                                                                                 "gun stem"))
    ok, _ = tools_installed(dst)
    lim = "limits %d bones / %d tris / %dpx" % (t["bones"], t["tris"], t["max_tex"])
    if kind == "weapon":
        anim = "anims + sounds mapped to the target's stock gun of the same class"
        if ok and sf == t["family"]:
            return "full", "model + GDT + stats + PaP written; %s; %s; %s" % (rig, anim, lim)
        return "partial", ("model + %s + stats + PaP written; %s; %s; %s%s" % (
            "GDT" if t.get("weapon_fmt") == "gdt" else "weapon file", rig, anim, lim,
            "" if ok else "; %s not installed here: UNVERIFIED format" % t["tools"]))
    if ok and sf != "other":
        return "full", "skinned model + GDT + textures + character entry; %s; %s" % (rig, lim)
    return "partial", ("skinned model + GDT + textures + character entry; %s; %s%s" % (
        rig, lim, "" if ok else "; %s not installed here: UNVERIFIED" % t["tools"]))


def matrix(kind="character"):
    """[(src, dst, level, why)] for every source x target"""
    rows = []
    for s in list(GAMES) + list(SOURCE_ONLY):
        for d in GAMES:
            lv, why = pair_support(s, d, kind)
            rows.append((s, d, lv, why))
    return rows


# ================================================================================================ bone tables
def _sides(names):
    out = []
    for n in names:
        if "{s}" in n:
            out += [n.format(s="le"), n.format(s="ri")]
        else:
            out.append(n)
    return out


FINGERS = ["j_%s_%s_%d" % (f, s, i) for s in ("le", "ri") for f in ("thumb", "index", "mid", "ring", "pinky")
           for i in (1, 2, 3)]
# the humanoid skeleton every CoD body since CoD4 shares (IW3 / T4 / T5 / T6 / T7) - names a stock anim drives
BODY_CORE = ["tag_origin", "j_mainroot", "j_spinelower", "j_spineupper", "j_spine4", "j_neck", "j_head", "j_head_end",
             "j_helmet"] + _sides([
                 "j_hip_{s}", "j_knee_{s}", "j_ankle_{s}", "j_ball_{s}", "j_hiptwist_{s}", "j_knee_bulge_{s}",
                 "j_clavicle_{s}", "j_shoulder_{s}", "j_elbow_{s}", "j_wrist_{s}", "j_shouldertwist_{s}",
                 "j_elbow_bulge_{s}", "j_wristtwist_{s}", "j_coatfront_{s}", "j_coatrear_{s}"]) + FINGERS + \
    ["tag_eye", "tag_weapon_left", "tag_weapon_right", "tag_inhand", "tag_stowed_back", "tag_stowed_hip_rear",
     "tag_shield_back", "j_gun"]
VIEWHANDS_CORE = ["tag_view", "tag_torso", "j_gun", "tag_weapon"] + _sides([
    "j_clavicle_{s}", "j_shoulder_{s}", "j_elbow_{s}", "j_wrist_{s}", "j_shouldertwist_{s}", "j_elbow_bulge_{s}",
    "j_wristtwist_{s}"]) + FINGERS
WEAPON_CORE = ["tag_origin", "tag_weapon", "tag_flash", "tag_flash_silenced", "tag_brass", "tag_clip", "tag_sight_on",
               "tag_scope", "tag_knife_attach", "tag_knife_fx", "tag_silencer", "tag_grip", "tag_ammo", "j_bolt",
               "j_slide", "j_trigger", "j_hammer", "j_mag1", "j_mag2", "j_ammo", "j_gun", "tag_flash_2"]
FACE_PREFIX = ("j_brow", "j_cheek", "j_jaw", "j_lip", "j_eye", "j_eyelid", "j_nose", "j_mouth", "j_chin", "j_levator",
               "j_smile", "j_uppercheek", "j_tongue", "j_sneer", "j_mid_brow", "j_head_face", "j_teeth", "j_lid",
               "j_lowerlip", "j_upperlip", "j_nostril", "j_ear")
# families whose heads have a face rig the game animates (others: face bones collapse into j_head)
FACE_RIG = {"T7", "T6", "IW9+", "T8+"}
REQUIRED = {
    "body": ["j_mainroot", "j_spinelower", "j_spineupper", "j_neck", "j_head"] + _sides(
        ["j_shoulder_{s}", "j_elbow_{s}", "j_wrist_{s}", "j_hip_{s}", "j_knee_{s}", "j_ankle_{s}"]),
    "head": ["j_head"],
    "viewhands": _sides(["j_shoulder_{s}", "j_elbow_{s}", "j_wrist_{s}"]),
    "weapon_view": ["tag_weapon", "tag_flash", "tag_brass"],
    "weapon_world": ["tag_flash"],
}
CORE = {"body": BODY_CORE, "head": BODY_CORE, "viewhands": VIEWHANDS_CORE, "weapon_view": WEAPON_CORE,
        "weapon_world": WEAPON_CORE}

# non-CoD rigs -> CoD names (keys: lower case, namespace stripped). Mixamo / Frostbite (BF2017) / Unreal / Source.
_ALIAS_BASE = {
    "hips": "j_mainroot", "pelvis": "j_mainroot", "root_pelvis": "j_mainroot", "spine": "j_spinelower",
    "spine_01": "j_spinelower", "spine1": "j_spineupper", "spine_02": "j_spineupper", "spine2": "j_spine4",
    "spine_03": "j_spine4", "chest": "j_spine4", "neck": "j_neck", "neck_01": "j_neck", "neck1": "j_neck",
    "head": "j_head", "headtop_end": "j_head_end", "head_end": "j_head_end",
    # newer CoD / other exports
    "tag_weapon_le": "tag_weapon_left", "tag_weapon_ri": "tag_weapon_right",
}
_SIDE_PARTS = {  # part name -> CoD name with {s}
    "shoulder": "j_clavicle_{s}", "clavicle": "j_clavicle_{s}", "arm": "j_shoulder_{s}", "upperarm": "j_shoulder_{s}",
    "forearm": "j_elbow_{s}", "lowerarm": "j_elbow_{s}", "hand": "j_wrist_{s}", "upleg": "j_hip_{s}",
    "thigh": "j_hip_{s}", "leg": "j_knee_{s}", "calf": "j_knee_{s}", "foot": "j_ankle_{s}", "toebase": "j_ball_{s}",
    "ball": "j_ball_{s}", "armroll": "j_shouldertwist_{s}", "upperarm_twist_01": "j_shouldertwist_{s}",
    "forearmroll": "j_wristtwist_{s}", "lowerarm_twist_01": "j_wristtwist_{s}", "uplegroll": "j_hiptwist_{s}",
    "thigh_twist_01": "j_hiptwist_{s}",
}
_FINGER_WORD = {"thumb": "thumb", "index": "index", "middle": "mid", "mid": "mid", "ring": "ring", "pinky": "pinky"}
WEAPON_ALIAS = {
    "tag_weapon_right": "tag_weapon", "j_gun": "tag_weapon", "tag_muzzle": "tag_flash", "j_muzzle": "tag_flash", "muzzle": "tag_flash",
    "tag_barrel_end": "tag_flash", "tag_eject": "tag_brass", "j_eject": "tag_brass", "tag_shell_eject": "tag_brass",
    "ejection_port": "tag_brass", "tag_mag": "tag_clip", "magazine": "tag_clip", "mag": "tag_clip",
    "tag_ads": "tag_sight_on", "tag_sight": "tag_sight_on",
}


def _strip_ns(name):
    return re.split(r"[:|]", str(name))[-1].strip()


def alias_bone(name, part="body"):
    """source bone name -> CoD name (or the name itself when it already is a CoD name / unknown)"""
    raw = _strip_ns(name)
    low = raw.lower()
    if low.startswith(("j_", "tag_")) and part.startswith("weapon"):
        return WEAPON_ALIAS.get(low, low)
    if part.startswith("weapon"):
        return WEAPON_ALIAS.get(low, raw)
    if low.startswith(("j_", "tag_")):
        return low
    if low in _ALIAS_BASE:
        return _ALIAS_BASE[low]
    # side detection: LeftArm / RightArm, upperarm_l / _r, Arm.L / .R, l_arm
    side, core = None, low
    for pre, s in (("left", "le"), ("right", "ri")):
        if core.startswith(pre):
            side, core = s, core[len(pre):]
    if side is None:
        m = re.match(r"^(.*?)[_.](l|r)$", core) or re.match(r"^(.*?)_(l|r)_?(\d*)$", core)
        if m:
            side, core = ("le" if m.group(2) == "l" else "ri"), m.group(1)
        else:
            m = re.match(r"^(l|r)[_.](.*)$", core)
            if m:
                side, core = ("le" if m.group(1) == "l" else "ri"), m.group(2)
    if side is None:
        return raw
    core = core.strip("_.")
    m = re.match(r"^(?:hand)?(thumb|index|middle|mid|ring|pinky)_?0?(\d)$", core)
    if m:
        i = max(1, min(3, int(m.group(2)) if int(m.group(2)) > 0 else 1))
        return "j_%s_%s_%d" % (_FINGER_WORD[m.group(1)], side, i)
    if core in _SIDE_PARTS:
        return _SIDE_PARTS[core].format(s=side)
    return raw


def is_face_bone(name):
    return name.lower().startswith(FACE_PREFIX) and name.lower() not in ("j_eyeball_le", "j_eyeball_ri")


# ================================================================================================ model
class Bone:
    __slots__ = ("name", "parent", "pos", "axes", "scale")

    def __init__(self, name, parent=-1, pos=(0.0, 0.0, 0.0), axes=None, scale=(1.0, 1.0, 1.0)):
        self.name, self.parent = name, parent
        self.pos = tuple(float(v) for v in pos)
        self.axes = axes or ((1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0))
        self.scale = tuple(scale)


class Model:
    """bones [Bone]; verts [(pos, [(bone, w)])]; faces [(obj, mat, [(v, normal, colour, uv)] x3)] (uv: CoD space);
    materials [(name, file)]; objects [names]; skinned = real weights came from the source."""

    def __init__(self, name="model", path=""):
        self.name, self.path = name, path
        self.bones, self.verts, self.faces, self.materials, self.objects = [], [], [], [], []
        self.skinned, self.notes, self.textures = False, [], {}

    def tris(self):
        return len(self.faces)


def _floats(s):
    return [float(x) for x in re.findall(r"[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?", s)]


def _quoted(s):
    return re.findall(r'"([^"]*)"', s)


def read_xmodel_export(path):
    """text xmodel_export (VERSION 5 / 6 / 7: Mod Tools raw, Greyhound, Wraith, Maya / Blender CoD exporters)"""
    m = Model(os.path.splitext(os.path.basename(path))[0], path)
    with open(path, encoding="utf-8", errors="replace") as fh:
        lines = [ln.strip() for ln in fh]
    state, nbones, cur_bone, cur_vert, face, version = None, 0, None, None, None, 6
    vmap = {}
    for ln in lines:
        if not ln or ln.startswith("//"):
            continue
        tok = ln.split(None, 1)
        key, rest = tok[0].upper(), (tok[1] if len(tok) > 1 else "")
        if key == "VERSION":
            version = int(_floats(rest)[0]) if _floats(rest) else 6
        elif key == "NUMBONES":
            nbones, state = int(_floats(rest)[0]), "bonedecl"
        elif key == "BONE":
            q = _quoted(rest)
            nums = _floats(rest.split('"')[0]) if q else _floats(rest)
            if q and state == "bonedecl":
                m.bones.append(Bone(q[0], int(nums[1]) if len(nums) > 1 else -1))
            elif state == "vert" and cur_vert is not None and len(nums) >= 2:
                m.verts[cur_vert][1].append((int(nums[0]), float(nums[1])))
            elif len(nums) == 1 and int(nums[0]) < len(m.bones):
                state, cur_bone = "bonedata", int(nums[0])
        elif key == "OFFSET" and state == "bonedata" and cur_bone is not None:
            m.bones[cur_bone].pos = tuple(_floats(rest)[:3])
        elif key == "SCALE" and state == "bonedata" and cur_bone is not None:
            m.bones[cur_bone].scale = tuple(_floats(rest)[:3])
        elif key in ("X", "Y", "Z") and state == "bonedata" and cur_bone is not None:
            ax = list(m.bones[cur_bone].axes)
            ax["XYZ".index(key)] = tuple(_floats(rest)[:3])
            m.bones[cur_bone].axes = tuple(ax)
        elif key in ("NUMVERTS", "NUMVERTS32"):
            state = "vert"
        elif key in ("VERT", "VERT32") and state in ("vert",):
            idx = int(_floats(rest)[0])
            vmap[idx] = len(m.verts)
            m.verts.append([(0.0, 0.0, 0.0), []])
            cur_vert = vmap[idx]
        elif key == "OFFSET" and state == "vert" and cur_vert is not None:
            m.verts[cur_vert][0] = tuple(_floats(rest)[:3])
        elif key == "BONES" and state == "vert":
            pass
        elif key == "NUMFACES":
            state = "face"
        elif key in ("TRI", "TRI16") and state == "face":
            n = _floats(rest)
            face = [int(n[0]) if n else 0, int(n[1]) if len(n) > 1 else 0, []]
            m.faces.append(face)
        elif key in ("VERT", "VERT32") and state == "face" and face is not None:
            face[2].append([vmap.get(int(_floats(rest)[0]), int(_floats(rest)[0])), (0.0, 0.0, 1.0),
                            (1.0, 1.0, 1.0, 1.0), (0.0, 0.0)])
        elif key == "NORMAL" and state == "face" and face and face[2]:
            face[2][-1][1] = tuple(_floats(rest)[:3])
        elif key == "COLOR" and state == "face" and face and face[2]:
            face[2][-1][2] = tuple((_floats(rest) + [1.0] * 4)[:4])
        elif key == "UV" and state == "face" and face and face[2]:
            f = _floats(rest)
            face[2][-1][3] = (f[1], f[2]) if len(f) >= 3 else tuple(f[:2])
        elif key == "NUMOBJECTS":
            state = "obj"
        elif key == "OBJECT":
            q = _quoted(rest)
            m.objects.append(q[0] if q else "object")
        elif key == "NUMMATERIALS":
            state = "mat"
        elif key == "MATERIAL":
            q = _quoted(rest)
            m.materials.append((q[0] if q else "material", q[2] if len(q) > 2 else ""))
    for v in m.verts:
        if not v[1]:
            v[1] = [(0, 1.0)]
    m.verts = [(tuple(p), [(int(b), float(w)) for b, w in ws]) for p, ws in m.verts]
    m.faces = [(f[0], f[1], [tuple(c) for c in f[2]]) for f in m.faces if len(f[2]) == 3]
    if not m.bones:
        m.bones = [Bone("tag_origin")]
    m.skinned = len(m.bones) > 1
    m.notes.append("read xmodel_export VERSION %d: %d bones, %d verts, %d tris" % (version, len(m.bones), len(m.verts),
                                                                                   len(m.faces)))
    return m


def _quat_axes(q):
    x, y, z, w = q
    n = math.sqrt(x * x + y * y + z * z + w * w) or 1.0
    x, y, z, w = x / n, y / n, z / n, w / n
    r = ((1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)),
         (2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)),
         (2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)))
    return tuple(tuple(r[i][c] for i in range(3)) for c in range(3))   # columns = the bone's X / Y / Z axes


def _cstr(b, o):
    e = b.index(b"\0", o)
    return b[o:e].decode("utf-8", "replace"), e + 1


def read_semodel(path):
    """SE Formats SEModel v1 (Greyhound / Cordycep / Wraith export): bones with global matrices, weights, UVs"""
    with open(path, "rb") as fh:
        b = fh.read()
    if b[:7] != b"SEModel":
        raise PortError("not an SEModel file: %s" % path)
    o = 9
    hsize = struct.unpack_from("<H", b, o)[0]
    dflags, bflags, mflags, nb, nm, nmat = struct.unpack_from("<BBBIII", b, o + 2)
    o += hsize
    m = Model(os.path.splitext(os.path.basename(path))[0], path)
    names = []
    for _ in range(nb):
        s, o = _cstr(b, o)
        names.append(s)
    for i in range(nb):
        flags, parent = struct.unpack_from("<Bi", b, o)
        o += 5
        pos, axes = (0.0, 0.0, 0.0), None
        if bflags & 1:
            pos = struct.unpack_from("<3f", b, o)
            axes = _quat_axes(struct.unpack_from("<4f", b, o + 12))
            o += 28
        if bflags & 2:
            o += 28
        scale = (1.0, 1.0, 1.0)
        if bflags & 4:
            scale = struct.unpack_from("<3f", b, o)
            o += 12
        m.bones.append(Bone(names[i], parent, pos, axes, scale))
    bfmt = "<B" if nb <= 0xFF else "<H" if nb <= 0xFFFF else "<I"
    bsz = struct.calcsize(bfmt)
    for mi in range(nm):
        flags, layers, infl, vc, fc = struct.unpack_from("<BBBII", b, o)
        o += 11
        pos = [struct.unpack_from("<3f", b, o + 12 * i) for i in range(vc)]
        o += 12 * vc
        uvs = [(0.0, 0.0)] * vc
        if mflags & 1:
            uvs = []
            for i in range(vc):
                uvs.append(struct.unpack_from("<2f", b, o))
                o += 8 * layers
        nrm = [(0.0, 0.0, 1.0)] * vc
        if mflags & 2:
            nrm = [struct.unpack_from("<3f", b, o + 12 * i) for i in range(vc)]
            o += 12 * vc
        col = [(1.0, 1.0, 1.0, 1.0)] * vc
        if mflags & 4:
            col = [tuple(c / 255.0 for c in b[o + 4 * i:o + 4 * i + 4]) for i in range(vc)]
            o += 4 * vc
        weights = [[(0, 1.0)] for _ in range(vc)]
        if mflags & 8:
            weights = []
            for i in range(vc):
                w = []
                for _ in range(infl):
                    bi = struct.unpack_from(bfmt, b, o)[0]
                    wt = struct.unpack_from("<f", b, o + bsz)[0]
                    o += bsz + 4
                    if wt > 0:
                        w.append((bi, wt))
                weights.append(w or [(0, 1.0)])
        ffmt = "<3B" if vc <= 0xFF else "<3H" if vc <= 0xFFFF else "<3I"
        fsz = struct.calcsize(ffmt)
        faces = [struct.unpack_from(ffmt, b, o + fsz * i) for i in range(fc)]
        o += fsz * fc
        mats = struct.unpack_from("<%di" % layers, b, o) if layers else (0,)
        o += 4 * layers
        base = len(m.verts)
        for i in range(vc):
            m.verts.append((tuple(pos[i]), weights[i]))
        m.objects.append("%s_mesh%d" % (m.name, mi))
        for f in faces:
            m.faces.append((mi, max(0, mats[0]), [(base + v, tuple(nrm[v]), col[v], tuple(uvs[v])) for v in f]))
    for _ in range(nmat):
        s, o = _cstr(b, o)
        simple = b[o]
        o += 1
        tex = ""
        if simple:
            d, o = _cstr(b, o)
            nmap, o = _cstr(b, o)
            spec, o = _cstr(b, o)
            tex = d
            m.textures[s] = {"colour": d, "normal": nmap, "specular": spec}
        m.materials.append((s, tex))
    if not m.bones:
        m.bones = [Bone("tag_origin")]
    m.skinned = nb > 1 and bool(mflags & 8)
    m.notes.append("read SEModel: %d bones, %d verts, %d tris, %d materials" % (nb, len(m.verts), len(m.faces), nmat))
    return m


def read_rigid(path, log=_log):
    """OBJ / glTF / GLB / FBX / .cast through the Asset Hub: geometry + UVs, no skin -> one bone"""
    import tempfile
    import asset_hub_core as HUB
    work = tempfile.mkdtemp(prefix="bw_port_")
    try:
        src = HUB.load_source(path, work, log=log)
        HUB.normalise(src, units="auto", up="auto")
    finally:
        shutil.rmtree(work, ignore_errors=True)
    m = Model(os.path.splitext(os.path.basename(path))[0], path)
    m.bones = [Bone("tag_origin")]
    for si, s in enumerate(src.surfaces):
        mat = s.get("material") or "material%d" % si
        names = [x[0] for x in m.materials]
        if mat not in names:
            tex = (src.materials.get(mat) or {}).get("colour") or ""
            m.materials.append((mat, os.path.basename(tex) if tex else ""))
            if tex:
                m.textures[mat] = {k: v for k, v in (src.materials.get(mat) or {}).items() if v}
        mi = [x[0] for x in m.materials].index(mat)
        base = len(m.verts)
        pos, uv, idx = s["pos"], s["uv"], s["idx"]
        nrm = s.get("nrm")
        for i in range(len(pos)):
            m.verts.append((tuple(float(v) for v in pos[i]), [(0, 1.0)]))
        for t in idx:
            m.faces.append((0, mi, [(base + int(v), tuple(float(x) for x in nrm[v]) if nrm is not None else (0, 0, 1),
                                     (1.0, 1.0, 1.0, 1.0), (float(uv[v][0]), 1.0 - float(uv[v][1]))) for v in t]))
    m.objects = [m.name]
    m.skinned = False
    m.notes.append("read %s through the Asset Hub: rigid (no skin weights) - %d verts, %d tris" % (
        os.path.splitext(path)[1], len(m.verts), len(m.faces)))
    return m


def pick_model_file(path):
    """a file, or a folder (Asset Hub library entry / export folder): the best model file inside (LOD0 first)"""
    if os.path.isfile(path):
        return path
    if not os.path.isdir(path):
        raise PortError("not found: %s" % path)
    found = []
    for dp, _dn, fns in os.walk(path):
        for fn in fns:
            ext = os.path.splitext(fn)[1].lower()
            if ext in MODEL_EXT and not re.search(r"_lod[1-9]", fn, re.I):
                found.append((MODEL_EXT.index(ext), len(dp), os.path.join(dp, fn)))
    if not found:
        raise PortError("no model file (%s) in %s" % (" ".join(MODEL_EXT), path))
    return sorted(found)[0][2]


def read_model(path, log=_log):
    path = pick_model_file(path)
    ext = os.path.splitext(path)[1].lower()
    if ext == ".xmodel_export":
        return read_xmodel_export(path)
    if ext == ".semodel":
        return read_semodel(path)
    if ext in MODEL_EXT:
        return read_rigid(path, log)
    raise PortError("unsupported model file: %s" % path)


# ------------------------------------------------------------------------------------------------ rig conversion
def remap_rig(m, part, dst):
    """rename bones to the target family's names, collapse what the target can't use, cap influences.
    -> report dict {renamed, collapsed, kept, missing_required, bones_before, bones_after}"""
    t = GAMES[dst]
    fam = t["family"]
    budget, max_inf = t.get("bones", 384), t.get("influences", 4)
    core = set(CORE[part])
    src_n = len(m.bones)
    new_names, renamed = [], {}
    used = set()
    for b in m.bones:
        n = alias_bone(b.name, part)
        if n.lower() in used:            # two source bones aliasing to one name: keep the first, rename the second back
            n = b.name
        if n != b.name:
            renamed[b.name] = n
        used.add(n.lower())
        new_names.append(n)
    keep = [True] * src_n
    reason = {}
    for i, n in enumerate(new_names):
        if i == 0:
            continue
        if part in ("body", "head") and fam not in FACE_RIG and is_face_bone(n):
            keep[i], reason[i] = False, "face rig not animated in %s" % fam
    # bone budget: collapse non-core leaves (deepest first) until it fits
    depth = []
    for i, b in enumerate(m.bones):
        d, p, guard = 0, b.parent, 0
        while p >= 0 and guard < 1000:
            d, p, guard = d + 1, m.bones[p].parent, guard + 1
        depth.append(d)
    order = sorted((i for i in range(1, src_n) if keep[i] and new_names[i].lower() not in core),
                   key=lambda i: -depth[i])
    for i in order:
        if sum(keep) <= budget:
            break
        keep[i], reason[i] = False, "over the %d-bone limit of %s" % (budget, t["label"])
    if sum(keep) > budget:
        for i in sorted(range(1, src_n), key=lambda i: -depth[i]):
            if sum(keep) <= budget:
                break
            if keep[i]:
                keep[i], reason[i] = False, "over the %d-bone limit (core bone)" % budget

    def kept_ancestor(i):
        guard = 0
        while i >= 0 and not keep[i] and guard < 1000:
            i, guard = m.bones[i].parent, guard + 1
        return max(i, 0)

    target_of = [i if keep[i] else kept_ancestor(i) for i in range(src_n)]
    # topological order (parent before child) of the kept bones
    kept = [i for i in range(src_n) if keep[i]]
    placed, ordered, guard = set(), [], 0
    while len(ordered) < len(kept) and guard < len(kept) + 5:
        guard += 1
        for i in kept:
            if i in placed:
                continue
            p = kept_ancestor(m.bones[i].parent) if m.bones[i].parent >= 0 else -1
            if p < 0 or p in placed or p == i:
                ordered.append(i)
                placed.add(i)
    for i in kept:
        if i not in placed:
            ordered.append(i)
    new_index = {old: n for n, old in enumerate(ordered)}
    bones = []
    for old in ordered:
        b = m.bones[old]
        p = kept_ancestor(b.parent) if b.parent >= 0 else -1
        bones.append(Bone(new_names[old], new_index.get(p, -1) if p != old and p >= 0 else -1, b.pos, b.axes, b.scale))
    if bones:
        bones[0].parent = -1
    added_root = False
    if part in ("body", "head", "weapon_world") and bones and bones[0].name != "tag_origin" and \
            "tag_origin" not in [x.name for x in bones]:
        bones.insert(0, Bone("tag_origin"))
        for b in bones[1:]:
            b.parent = b.parent + 1 if b.parent >= 0 else 0
        new_index = {k: v + 1 for k, v in new_index.items()}
        added_root = True
    capped = 0
    verts = []
    for p, ws in m.verts:
        acc = {}
        for bi, w in ws:
            if 0 <= bi < src_n:
                ni = new_index[target_of[bi]]
                acc[ni] = acc.get(ni, 0.0) + w
        items = sorted(acc.items(), key=lambda x: -x[1]) or [(0, 1.0)]
        if len(items) > max_inf:
            capped += 1
            items = items[:max_inf]
        tot = sum(w for _, w in items) or 1.0
        verts.append((p, [(bi, w / tot) for bi, w in items]))
    collapsed = {m.bones[i].name: "%s (%s)" % (new_names[target_of[i]], reason.get(i, ""))
                 for i in range(src_n) if not keep[i]}
    m.bones, m.verts = bones, verts
    names = {b.name.lower() for b in bones}
    missing = [r for r in REQUIRED.get(part, []) if r not in names]
    return {"bones_before": src_n, "bones_after": len(bones), "renamed": renamed, "collapsed": collapsed,
            "added_tag_origin": added_root, "influences_capped": capped, "max_influences": max_inf,
            "missing_required": missing, "bone_budget": budget}


def write_xmodel_export(path, m, comment=""):
    """skinned CoD text model, VERSION 6 (CoD4 / WaW / BO1 format; the BO3 Mod Tools read it too).
    Faces are wound to agree with their vertex normals (what tools\\barrel_glb_to_xmodel.py does for BO3)."""
    L = ["// %s" % (comment or m.name), "// written by the %s (tools/cross_porter_core.py)" % APP, "MODEL",
         "VERSION 6", "", "NUMBONES %d" % len(m.bones)]
    for i, b in enumerate(m.bones):
        L.append('BONE %d %d "%s"' % (i, b.parent, b.name))
    L.append("")
    for i, b in enumerate(m.bones):
        L += ["BONE %d" % i, "OFFSET %.6f, %.6f, %.6f" % tuple(b.pos), "SCALE %.6f, %.6f, %.6f" % tuple(b.scale)]
        for k, ax in zip("XYZ", b.axes):
            L.append("%s %.6f, %.6f, %.6f" % ((k,) + tuple(ax)))
        L.append("")
    L.append("NUMVERTS %d" % len(m.verts))
    for i, (p, ws) in enumerate(m.verts):
        L += ["VERT %d" % i, "OFFSET %.6f, %.6f, %.6f" % tuple(p), "BONES %d" % len(ws)]
        L += ["BONE %d %.6f" % (bi, w) for bi, w in ws]
        L.append("")
    L.append("NUMFACES %d" % len(m.faces))
    flipped = 0
    for obj, mat, corners in m.faces:
        a, b_, c = (m.verts[x[0]][0] for x in corners)
        u = [b_[j] - a[j] for j in range(3)]
        w = [c[j] - a[j] for j in range(3)]
        cr = (u[1] * w[2] - u[2] * w[1], u[2] * w[0] - u[0] * w[2], u[0] * w[1] - u[1] * w[0])
        nn = [sum(x[1][j] for x in corners) for j in range(3)]
        cs = list(corners)
        if sum(cr[j] * nn[j] for j in range(3)) < 0:
            cs = [cs[0], cs[2], cs[1]]
            flipped += 1
        L.append("TRI %d %d 0 0" % (min(obj, max(0, len(m.objects) - 1)), mat))
        for v, n, col, uv in cs:
            L += ["VERT %d" % v, "NORMAL %.6f %.6f %.6f" % tuple(n[:3]),
                  "COLOR %.6f %.6f %.6f %.6f" % tuple((list(col) + [1.0] * 4)[:4]), "UV 1 %.6f %.6f" % tuple(uv[:2])]
    objs = m.objects or [m.name]
    L += ["", "NUMOBJECTS %d" % len(objs)] + ['OBJECT %d "%s"' % (i, o) for i, o in enumerate(objs)]
    L += ["", "NUMMATERIALS %d" % len(m.materials)]
    for i, (name, tex) in enumerate(m.materials):
        L += ['MATERIAL %d "%s" "Lambert" "%s"' % (i, name, tex or (name + "_c.png")),
              "COLOR 0.000000 0.000000 0.000000 1.000000", "TRANSPARENCY 0.000000 0.000000 0.000000 1.000000",
              "AMBIENTCOLOR 0.000000 0.000000 0.000000 1.000000", "INCANDESCENCE 0.000000 0.000000 0.000000 1.000000",
              "COEFFS 0.800000 0.000000", "GLOW 0.000000 0", "REFRACTIVE 6 1.000000",
              "SPECULARCOLOR -1.000000 -1.000000 -1.000000 1.000000",
              "REFLECTIVECOLOR -1.000000 -1.000000 -1.000000 1.000000", "REFLECTIVE -1 -1.000000",
              "BLINN -1.000000 -1.000000", "PHONG -1.000000", ""]
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="ascii", errors="replace", newline="\n") as fh:
        fh.write("\n".join(L))
    return {"verts": len(m.verts), "tris": len(m.faces), "bones": len(m.bones), "materials": len(m.materials),
            "faces_rewound": flipped}


# ------------------------------------------------------------------------------------------------ textures
def find_textures(m, extra_dirs=()):
    """image files on disk for the model's materials: MATERIAL file names, SEModel simple maps, and pictures in the
    model folder / _images\\<model> / extra dirs whose name starts with a material name"""
    dirs = [os.path.dirname(m.path)] if m.path else []
    if m.path:
        d = os.path.dirname(m.path)
        for sub in ("_images", "images", "textures", os.path.join("_images", m.name), os.path.join("..", "_images", m.name)):
            dirs.append(os.path.normpath(os.path.join(d, sub)))
    dirs += [x for x in extra_dirs if x]
    files = {}
    mat_names = [x[0].lower() for x in m.materials]
    wanted = set()
    for _n, tex in m.materials:
        if tex:
            wanted.add(os.path.basename(tex.replace("\\", "/")).lower())
    for maps in m.textures.values():
        for v in maps.values():
            if v:
                wanted.add(os.path.basename(str(v).replace("\\", "/")).lower())
    stems = {os.path.splitext(w)[0] for w in wanted}
    for d in dirs:
        if not os.path.isdir(d):
            continue
        for fn in os.listdir(d):
            low = fn.lower()
            if os.path.splitext(low)[1] not in IMAGE_EXT:
                continue
            stem = os.path.splitext(low)[0]
            if low in wanted or stem in stems or any(stem.startswith(mn) for mn in mat_names if len(mn) > 2):
                files.setdefault(low, os.path.join(d, fn))
    return sorted(files.values())


def convert_textures(files, out_dir, dst, gdt_name, folder, log=_log):
    t = GAMES[dst]
    if not files:
        return {"status": "none found", "files": [], "gdt": None, "errors": []}
    try:
        import texture_core as TC
    except Exception as e:  # noqa: BLE001
        return {"status": "texture tool unavailable: %s" % e, "files": [], "gdt": None, "errors": [str(e)]}
    os.makedirs(out_dir, exist_ok=True)
    opts = {"target": t["tex"], "max_side": min(t["max_tex"], TC.TARGETS[t["tex"]]["max"]), "gdt_name": gdt_name,
            "asset_folder": folder, "write_gdt": True}
    try:
        res = TC.process(files, out_dir, options=opts, mode="folder", log=lambda s: log("  [texture] " + str(s)))
    except Exception as e:  # noqa: BLE001
        return {"status": "texture conversion failed: %s" % e, "files": [], "gdt": None, "errors": [str(e)]}
    written = []
    for r in res.get("results", []):
        written += [str(p) for p in (r.get("files") or {}).values()]
    return {"status": "converted with the Texture Tool (target rules: %s)" % t["tex"], "files": written,
            "gdt": res.get("gdt"), "errors": res.get("errors", []), "sets": len(res.get("results", []))}


# ================================================================================================ licence
def _manifest_licence(path):
    d = os.path.dirname(os.path.abspath(path)) if os.path.isfile(path) else os.path.abspath(path)
    for _ in range(6):
        mp = os.path.join(d, "asset_manifest.json")
        if os.path.isfile(mp):
            try:
                with open(mp, encoding="utf-8") as fh:
                    man = json.load(fh)
                if man.get("format") == "blackwing_asset_manifest":
                    lic = man.get("licence") or {}
                    return lic.get("id"), lic, mp
            except (OSError, ValueError):
                pass
        nd = os.path.dirname(d)
        if nd == d:
            break
        d = nd
    return None, None, None


def detect_licence(paths, src_game, given="auto"):
    """-> {id, why, author, url}. Strictest rule wins over all input files."""
    import asset_hub_core as HUB
    if given and given != "auto":
        if given not in HUB.LICENCES:
            raise PortError("unknown licence %r (pick: %s)" % (given, ", ".join(HUB.LICENCES)))
        return {"id": given, "why": "picked by the owner", "author": "", "url": ""}
    rank = {"own": 0, "CC0": 0, "CC-BY": 1, "no-redistribute": 2, "mod-tools-raw": 3, "game-asset-local-only": 4}
    best = None
    for p in paths:
        if not p:
            continue
        lid, lic, mp = _manifest_licence(p)
        low = os.path.abspath(p).lower()
        if lid:
            cand = {"id": lid, "why": "Asset Hub manifest %s" % mp, "author": (lic or {}).get("author", ""),
                    "url": (lic or {}).get("url", "")}
        elif re.search(r"greyhound|wraith|cordycep|exported_files|husky|lion|saluki|frosty|fmodel", low):
            cand = {"id": "game-asset-local-only", "why": "Greyhound / Wraith / Cordycep / Frosty export folder: %s" % p,
                    "author": "", "url": ""}
        elif re.search(r"[\\/](model_export|texture_assets|raw)[\\/]", low) and re.search(
                r"steamapps|call of duty|mod ?tools", low):
            cand = {"id": "mod-tools-raw", "why": "official Mod Tools raw folder: %s" % p, "author": "", "url": ""}
        elif src_game == "own":
            cand = {"id": "own", "why": "source game 'own' (our own work)", "author": "", "url": ""}
        else:
            cand = {"id": "game-asset-local-only", "why": "a %s game asset with no manifest: local use only (safe "
                                                          "default)" % label(src_game), "author": "", "url": ""}
        if best is None or rank.get(cand["id"], 4) > rank.get(best["id"], 4):
            best = cand
    return best or {"id": "own" if src_game == "own" else "game-asset-local-only", "why": "no input files",
                    "author": "", "url": ""}


def _head_sha(path):
    with open(path, "rb") as fh:
        return hashlib.sha256(fh.read(HEAD_BYTES)).hexdigest()


def write_manifest(port_dir, name, kind, src, dst, lic, inputs, outputs):
    import asset_hub_core as HUB
    lid = lic["id"]
    man = {"format": "blackwing_asset_manifest", "version": 1, "name": os.path.basename(port_dir), "kind": kind,
           "date": datetime.datetime.now().strftime("%Y-%m-%d %H:%M"),
           "source": {"key": "greyhound" if lid == "game-asset-local-only" else "oldcod_raw" if lid == "mod-tools-raw"
                      else "own", "label": "Cross-Game Porter: %s -> %s" % (label(src), label(dst)), "tool": APP,
                      "game_or_site": label(src)},
           "licence": {"id": lid, "author": lic.get("author", ""), "url": lic.get("url", ""), "title": name},
           "local_only": lid in LOCAL_ONLY, "publish": HUB.LICENCES.get(lid, {}).get("publish", "block"),
           "inputs": [{"file": p, "head_sha256": _head_sha(p)} for p in inputs if p and os.path.isfile(p)],
           "outputs": [{"file": os.path.relpath(p, port_dir), "head_sha256": _head_sha(p)} for p in outputs
                       if os.path.isfile(p)],
           "targets": {dst: {"status": "ported"}}}
    path = os.path.join(port_dir, "asset_manifest.json")
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(man, fh, indent=1)
    return path, man


def register_hashes(man, hash_file=None, library=None, log=_log):
    """local-only outputs -> data\\asset_hub_local_only_hashes.json (library = ports root, so the Asset Hub's rebuild
    keeps them). Uses edit_lock; if the file is busy the manifest alone still blocks the port folder."""
    if man["licence"]["id"] not in LOCAL_ONLY:
        return 0
    hash_file = hash_file or HASH_FILE
    library = library or out_root()
    try:
        import edit_lock as EL
        got = EL.acquire(hash_file, OWNER, ttl=120, wait=10, note="cross porter: local-only hashes")
    except Exception:  # noqa: BLE001
        EL, got = None, True
    if not got:
        log("hash list busy (another tool holds its lock): the port folder's asset_manifest.json still blocks it")
        return 0
    try:
        try:
            with open(hash_file, encoding="utf-8") as fh:
                d = json.load(fh)
        except (OSError, ValueError):
            d = {"_about": "Asset Import Hub hash list (see tools/asset_hub_core.py)", "local_only": {},
                 "attribution": {}, "cleared": {}}
        n = 0
        for f in man.get("outputs", []) + man.get("inputs", []):
            h = f.get("head_sha256")
            if not h:
                continue
            d.setdefault("local_only", {})[h] = {"label": "port/%s %s" % (man["name"], os.path.basename(f["file"])),
                                                 "licence": man["licence"]["id"], "library": library, "author": "",
                                                 "url": ""}
            for sec in ("attribution", "cleared"):
                (d.get(sec) or {}).pop(h, None)
            n += 1
        tmp = hash_file + ".tmp"
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(d, fh, indent=1)
        os.replace(tmp, hash_file)
        return n
    finally:
        if EL is not None:
            try:
                EL.release(hash_file, OWNER)
            except Exception:  # noqa: BLE001
                pass


# ================================================================================================ helpers
def safe_id(s, fallback="port"):
    s = re.sub(r"[^a-z0-9_]+", "_", str(s or "").lower()).strip("_")
    return (s or fallback)[:48]


def _jload(p, default=None):
    try:
        with open(p, encoding="utf-8-sig") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return default


def port_dir_for(name, src, dst, root=None):
    root = os.path.abspath(root or out_root())
    d = os.path.abspath(os.path.join(root, "%s_%s_to_%s" % (safe_id(name), src, dst)))
    if os.path.commonpath([root, d]) != root or d == root:
        raise PortError("refusing to write outside the ports folder: %s" % d)
    if os.path.isdir(d):
        shutil.rmtree(d)
    os.makedirs(d)
    return d


def _write(path, text, crlf=False):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\r\n" if crlf else "\n") as fh:
        fh.write(text)
    return path


def _words(*texts):
    out = set()
    for t in texts:
        for w in re.split(r"[^a-z0-9]+", str(t or "").lower()):
            if len(w) > 1 and not w.isdigit():
                out.add(w)
    syn = {"robe": {"robed", "cloak", "hood", "jedi", "sith"}, "soldier": {"trooper", "clone", "military", "army"},
           "armor": {"armour", "armored", "plate", "heavy"}, "female": {"woman", "girl", "fem", "f"},
           "zombie": {"undead", "zmb", "zom"}, "civilian": {"civ", "villager", "pilgrim"}}
    extra = set()
    for k, vs in syn.items():
        if out & vs or k in out:
            extra |= (vs | {k}) - out
    return WordSet(out, extra)


class WordSet(set):
    """the words given (score 10 each) + their synonyms (.extra, score 3 each)"""

    def __init__(self, direct, extra=()):
        super().__init__(direct)
        self.extra = set(extra)

    def score(self, tags):
        tags = set(tags)
        return 10 * len(self & tags) + 3 * len(self.extra & tags)


def limits_text(dst):
    t = GAMES[dst]
    if t["mode"] != "model":
        return {"custom_models": False, "why": t["tools"]}
    return {"custom_models": True, "max_bones": t["bones"], "lod0_tris_guide": t["tris"],
            "max_influences_per_vertex": t["influences"], "max_texture_side": t["max_tex"],
            "xmodel_export_version": t["xver"], "tools": t["tools"],
            "verified": tools_installed(dst)[0],
            "note": ("BO3 numbers: 384 bones is the limit we hit 11-19; tris / 4096 textures = our working line" if dst
                     == "bo3" else "community-documented guidelines (data\\<game>_export\\model_map.json limits); "
                                   "UNVERIFIED here - check in the Mod Tools when a model comes close")}


# ================================================================================================ BO7 + stock maps
def _score(words, tags):
    return words.score(tags) if isinstance(words, WordSet) else 10 * len(set(words) & set(tags))


def nearest_bo7_body(words, limit=5):
    """BO7 body names: proven ones (data\\hero_bodies.json, loads in Zombies) score a bonus; rest from the Asset Hub
    BO7 model index (names only - Kronos spawns them by name)."""
    cands = {}
    hb = _jload(os.path.join(DATA, "hero_bodies.json"), {}) or {}
    for r in hb.values():
        if isinstance(r, dict) and r.get("body"):
            c = cands.setdefault(r["body"], {"name": r["body"], "proven": False, "cats": set()})
            c["proven"] = c["proven"] or bool(r.get("zombies"))
            c["cats"] |= {str(r.get("body_cat") or ""), str(r.get("hero_cat") or "")}
    idx = _jload(os.path.join(DATA, "asset_hub_bo7_index.json"), {}) or {}
    for r in idx.get("models", []) if isinstance(idx.get("models"), list) else []:
        n = r.get("name", "")
        if n.startswith("body_") and "corpse" not in n:
            c = cands.setdefault(n, {"name": n, "proven": False, "cats": set()})
            c["cats"] |= set(r.get("tags") or [])
            c["proven"] = c["proven"] or bool(r.get("known_spawnable"))
    scored = []
    for n, c in cands.items():
        cw = _words(n, " ".join(c["cats"]))
        s = _score(words, cw) + (25 if c["proven"] else 0) + (5 if "_pl_" in n else 0)
        scored.append((s, n, c["proven"]))
    scored.sort(key=lambda x: (-x[0], x[1]))
    return [{"body": n, "score": s, "proven": p} for s, n, p in scored[:limit]]


def nearest_stock_body(dst, words, prefer_map=""):
    st = _jload(STOCK_JSON, {}) or {}
    rows = (st.get(dst) or {}).get("bodies") or []
    best = []
    for r in rows:
        s = _score(words, r.get("tags") or []) + (8 if prefer_map and prefer_map in (r.get("maps") or []) else 0)
        best.append((s, r))
    best.sort(key=lambda x: -x[0])
    return [dict(r, score=s) for s, r in best[:5]]


# ================================================================================================ GSC
def _lint(text, dst, extra=()):
    try:
        if dst in ("bo2", "iw4x", "iw5"):
            import t6iw_target as TI
            return TI.lint_gsc(text, dst, extra_known=extra)
        import oldcod_target as OT
        return OT.lint_gsc(text, "bo1" if dst == "bo1" else "waw", extra_known=extra)
    except Exception as e:  # noqa: BLE001
        return ["lint unavailable: %s" % e]


def character_gsc(dst, fn, body, head, hands, note):
    """player model script. Model targets: our ported names; script targets: stock names."""
    L = ["// %s.gsc - %s (%s). %s" % (fn, APP, datetime.date.today().isoformat(), note),
         "// Call  level thread %s::init();  early in your map / mod main(), or copy init() into your script." % ("maps\\%s" % fn if dst in GAMES and GAMES[dst]["mode"] == "model" else "scripts\\%s" % fn), ""]
    if dst in ("iw4x", "iw5", "bo2"):
        L += ["#include maps\\mp\\_utility;", ""]
    L += ["init()", "{"]
    for mdl in (body, head, hands):
        if mdl:
            L.append('\tprecacheModel("%s");' % mdl)
    L += ["\tlevel thread bw_port_on_connect();", "}", "", "bw_port_on_connect()", "{", "\tfor(;;)", "\t{",
          '\t\tlevel waittill("connected", player);', "\t\tplayer thread bw_port_on_spawn();", "\t}", "}", "",
          "bw_port_on_spawn()", "{", '\tself endon("disconnect");', "\tfor(;;)", "\t{",
          '\t\tself waittill("spawned_player");', "\t\tself bw_port_apply();", "\t}", "}", "",
          "bw_port_apply()", "{", "\tself detachAll();", '\tself setModel("%s");' % body]
    if head:
        L.append('\tself attach("%s", "", true);' % head)
    if hands:
        L.append('\tself setViewModel("%s");' % hands)
    L += ["}", ""]
    return "\n".join(L)


# ================================================================================================ CHARACTER port
def port_character(name, src, dst, body, head=None, hands=None, hints="", licence="auto", out=None, prefer_map="",
                   texture_dirs=(), hash_file=None, log=_log):
    src = norm_game(src)
    dst = norm_game(dst, as_target=True)
    if not body:
        raise PortError("pick the body model (file or export folder)")
    t = GAMES[dst]
    pid = safe_id(name)
    pdir = port_dir_for(name, src, dst, out)
    lic = detect_licence([body, head, hands], src, licence)
    level, why = pair_support(src, dst, "character")
    rep = {"tool": APP, "date": datetime.datetime.now().isoformat(timespec="seconds"), "kind": "character",
           "name": name, "id": pid, "from": src, "to": dst, "from_label": label(src), "to_label": label(dst),
           "from_family": family(src), "to_family": t["family"], "target_mode": t["mode"], "support": level,
           "support_why": why, "licence": dict(lic, local_only=lic["id"] in LOCAL_ONLY), "converted": [],
           "mapped": [], "manual": [], "warnings": [], "limits": limits_text(dst), "parts": {}, "files": []}
    inputs = [p for p in (body, head, hands) if p]
    outputs = []
    words = _words(name, hints, *(os.path.basename(str(p)) for p in inputs))
    log("%s: character '%s' %s -> %s (%s)" % (APP, name, label(src), label(dst), t["mode"]))

    if t["mode"] == "model":
        mdir = os.path.join(pdir, "model_export", "blackwing_ports", pid)
        tex_files, names = [], {}
        for part, path in (("body", body), ("head", head), ("viewhands", hands)):
            if not path:
                continue
            m = read_model(path, log)
            inputs.append(m.path)
            rig = remap_rig(m, part, dst)
            mname = "c_bw_%s_%s" % (pid, {"body": "fb", "head": "head", "viewhands": "viewhands"}[part])
            m.name = mname
            fpath = os.path.join(mdir, mname + ".xmodel_export")
            st = write_xmodel_export(fpath, m, "%s %s ported %s -> %s" % (name, part, label(src), label(dst)))
            outputs.append(fpath)
            names[part] = mname
            tex_files += find_textures(m, texture_dirs)
            rep["parts"][part] = {"source": m.path, "model": mname, "file": os.path.relpath(fpath, pdir),
                                  "stats": st, "rig": rig, "source_notes": m.notes, "skinned": m.skinned}
            rep["converted"].append("%s -> %s.xmodel_export (%d bones -> %d, %d tris)" % (
                part, mname, rig["bones_before"], rig["bones_after"], st["tris"]))
            if not m.skinned and part != "head":
                rep["manual"].append("%s had no skin weights (%s): it is rigid on one bone - skin it to the CoD "
                                     "skeleton in Blender / Maya before it can animate" % (part, os.path.basename(m.path)))
            if rig["missing_required"]:
                rep["manual"].append("%s is missing bones the %s anims drive: %s - rename them in the rig (or add an "
                                     "alias in cross_porter_core.py)" % (part, t["label"], ", ".join(rig["missing_required"])))
            if st["tris"] > t["tris"]:
                rep["warnings"].append("%s has %d tris, over the %s guide of %d: reduce it (LODs) before linking" % (
                    part, st["tris"], t["label"], t["tris"]))
            if rig["collapsed"]:
                rep["converted"].append("%s: %d bones collapsed into their parents (weights kept)" % (
                    part, len(rig["collapsed"])))
            if rig["influences_capped"]:
                rep["converted"].append("%s: %d vertices had more than %d weights - capped + renormalised" % (
                    part, rig["influences_capped"], rig["max_influences"]))
        if "body" not in names:
            raise PortError("the body model could not be read")
        tx = convert_textures(sorted(set(tex_files)), os.path.join(pdir, "texture_assets", "blackwing_ports", pid),
                              dst, "bw_port_%s_materials" % pid, "blackwing_ports\\%s" % pid, log)
        rep["textures"] = tx
        outputs += [p for p in tx["files"] if os.path.isfile(p)]
        if tx["files"]:
            rep["converted"].append("%d textures resized / repacked for %s (%s)" % (len(tx["files"]), t["label"],
                                                                                   tx["status"]))
        else:
            rep["manual"].append("textures: %s - add the model's pictures with the Texture Tool (target %s)" % (
                tx["status"], t["tex"]))
        # GDT + zone
        rows = ["{"]
        for part, mn in names.items():
            rel = rep["parts"][part]["file"]
            typ = "viewhands" if part == "viewhands" and dst != "bo3" else "animated"
            rows += ['\t"%s" ( "xmodel.gdf" )' % mn, "\t{", '\t\t"filename" "%s"' % rel.replace("\\", "\\\\"),
                     '\t\t"type" "%s"' % typ, "\t}"]
        rows.append("}")
        gdt = _write(os.path.join(pdir, "source_data", "bw_port_%s.gdt" % pid), "\n".join(rows) + "\n", crlf=True)
        outputs.append(gdt)
        rep["converted"].append("GDT with the model entries: %s" % os.path.relpath(gdt, pdir))
        zone = _write(os.path.join(pdir, "zone_source", "bw_port_%s.csv" % pid if dst != "bo3" else
                                   "bw_port_%s.zone" % pid), "\n".join("xmodel,%s" % n for n in names.values()) + "\n")
        outputs.append(zone)
        # character entry
        if dst == "bo3":
            try:
                import character_bo3_export as CB
                row = CB.hero_row({"row": {"name": name}, "idx": 0}, {"source": "port", "body": names["body"]}, 900)
            except Exception as e:  # noqa: BLE001
                row = {"id": "model_bw_%s" % pid, "kind": "model", "role": "hero", "shown_name": name.title(),
                       "body": names["body"], "attach": True, "order": 900}
                rep["warnings"].append("character_bo3_export unavailable (%s): row written by hand" % e)
            row.update({"credit": "Cross-Game Port from %s (%s)" % (label(src), lic["id"]), "bw_source": "cross_port"})
            if "head" in names:
                row["head"] = names["head"]
            if "viewhands" in names:
                row["viewhands"] = names["viewhands"]
            p = _write(os.path.join(pdir, "sheets", "player_characters_port.json"), json.dumps([row], indent=1))
            outputs.append(p)
            rep["converted"].append("character entry: sheets\\player_characters_port.json (merge into the owner's "
                                    "sheets\\player_characters.json, then tools\\gen_gsc.py)")
        else:
            fn = "bw_port_%s" % pid
            g = character_gsc(dst, fn, names["body"], names.get("head"), names.get("viewhands"),
                              "Ported model on %s." % t["label"])
            probs = _lint(g, dst, ("precacheModel", "detachAll", "attach", "setViewModel", "setModel"))
            p = _write(os.path.join(pdir, "raw", "maps", fn + ".gsc"), g, crlf=True)
            outputs.append(p)
            rep["gsc_lint"] = probs
            rep["converted"].append("character script maps\\%s.gsc (player model + head + viewhands%s)" % (
                fn, "" if not probs else "; LINT: " + "; ".join(probs)))
        rep["manual"].append("anims: the body plays %s's own player anims - they drive the standard CoD bone names "
                             "listed in the report; custom anims are not converted" % t["label"])
    elif t["mode"] == "script":
        cands = nearest_stock_body(dst, words, prefer_map)
        if not cands:
            raise PortError("no stock bodies for %s in %s" % (dst, STOCK_JSON))
        best = cands[0]
        fn = "bw_port_%s" % pid
        g = character_gsc(dst, fn, best["body"], best.get("head"), best.get("viewhands"),
                          "NEAREST EXISTING %s model (custom models cannot load in this client)." % t["label"])
        probs = _lint(g, dst, ("precacheModel", "detachAll", "attach", "setViewModel", "setModel"))
        p = _write(os.path.join(pdir, "scripts", fn + ".gsc"), g, crlf=True)
        outputs.append(p)
        rep["gsc_lint"] = probs
        rep["mapped"].append("body -> %s%s%s (score %d)" % (best["body"], ", head %s" % best["head"] if best.get("head")
                                                         else "", ", viewhands %s" % best["viewhands"] if
                                                         best.get("viewhands") else "", best["score"]))
        rep["alternatives"] = cands[1:]
        if best.get("maps"):
            rep["warnings"].append("%s exists only on: %s" % (best["body"], ", ".join(best["maps"])))
        rep["manual"].append("%s CANNOT load custom models: the ported look is the nearest stock model. Names are "
                             "UNVERIFIED (data\\cross_porter\\stock_targets.json - fix a wrong name there)" % t["label"])
        rep["converted"].append("GSC %s.gsc%s" % (fn, "" if not probs else " (LINT: %s)" % "; ".join(probs)))
    else:  # bo7
        cands = nearest_bo7_body(words)
        if not cands:
            raise PortError("no BO7 body names found (data\\hero_bodies.json / data\\asset_hub_bo7_index.json)")
        best = cands[0]
        row = {"name": name.upper(), "body": "body_" + best["body"] if not best["body"].startswith("body_")
               else best["body"], "score": best["score"], "zombies": best["proven"],
               "reason": "cross port from %s: nearest existing BO7 body (%s)" % (
                   label(src), "proven in Zombies" if best["proven"] else "NOT proven in Zombies yet - test it")}
        p = _write(os.path.join(pdir, "bo7", "hero_body_port.json"), json.dumps({"row": row, "alternatives": cands[1:]},
                                                                                indent=1))
        outputs.append(p)
        rep["mapped"].append("body -> %s (score %d, %s)" % (row["body"], best["score"],
                                                            "proven" if best["proven"] else "unproven"))
        rep["manual"].append("Kronos cannot load models: add the row to the Character Maker (data\\hero_bodies.json "
                             "format) to use that BO7 body; no custom mesh / texture reaches BO7")
    return _finish(rep, pdir, name, "character", src, dst, lic, inputs, outputs, hash_file, log)


# ================================================================================================ WEAPON stats
CLASSES = ("pistol", "smg", "ar", "lmg", "shotgun", "sniper", "launcher", "special", "melee")
CLASS_FROM = {"rifle": "ar", "assault": "ar", "mg": "lmg", "spread": "shotgun", "rocketlauncher": "launcher",
              "pistol": "pistol", "smg": "smg", "lmg": "lmg", "shotgun": "shotgun", "sniper": "sniper",
              "launcher": "launcher", "special": "special", "wonder": "special", "ww": "special", "melee": "melee",
              "knife": "melee", "ar": "ar", "pi": "pistol", "sm": "smg", "sn": "sniper", "sh": "shotgun", "la": "launcher",
              "me": "melee", "mr": "sniper"}
CLASS_TO_FILE = {"pistol": "pistol", "smg": "smg", "ar": "rifle", "lmg": "mg", "shotgun": "spread", "sniper": "rifle",
                 "launcher": "rocketlauncher", "special": "rifle", "melee": "melee"}
FIRE_TYPES = {"auto": "Full Auto", "semi": "Single Shot", "burst2": "2-Round Burst", "burst3": "3-Round Burst",
              "burst4": "4-Round Burst"}
# canonical stat -> weapon file / BO3 GDT field (the T4 / T5 / T7 / IW3 weapon field names are shared)
STAT_FIELDS = {"damage": "damage", "damage_min": "minDamage", "range_max": "maxDamageRange",
               "range_min": "minDamageRange", "mag": "clipSize", "reserve": "maxAmmo", "reload_s": "reloadTime",
               "reload_empty_s": "reloadEmptyTime", "display": "displayName"}
ANIM_FIELDS = ("idleAnim", "fireAnim", "lastShotAnim", "reloadAnim", "reloadEmptyAnim", "raiseAnim", "dropAnim",
               "firstRaiseAnim", "altRaiseAnim", "sprintInAnim", "sprintLoopAnim", "sprintOutAnim", "adsFireAnim",
               "adsUpAnim", "adsDownAnim", "meleeAnim", "emptyIdleAnim")
SOUND_FIELDS = ("fireSound", "fireSoundPlayer", "lastShotSound", "lastShotSoundPlayer", "pickupSound",
                "pickupSoundPlayer", "raiseSound", "putawaySound", "emptyFireSound", "reloadSound")
DEFAULT_PAP = {"damage_mult": 2.0, "mag_mult": 1.0, "reserve_mult": 1.5}


def _num(v, d=None):
    try:
        return float(str(v).strip())
    except (TypeError, ValueError):
        return d


def parse_weaponfile(text):
    """WaW / BO1 / CoD4 / CoD2 raw weapon file: WEAPONFILE\\key\\value\\key\\value..."""
    parts = text.strip().split("\\")
    if not parts or parts[0].strip().upper() != "WEAPONFILE":
        raise PortError("not a WEAPONFILE")
    kv = {}
    for i in range(1, len(parts) - 1, 2):
        kv[parts[i].strip()] = parts[i + 1].strip()
    return kv


def parse_gdt_weapon(text, want=None):
    """first (or 'want') weapon.gdf entry of a BO3 / APE GDT -> {field: value}"""
    for m in re.finditer(r'"([^"]+)"\s*\(\s*"(\w+)\.gdf"\s*\)\s*\{(.*?)\n\s*\}', text, re.S):
        if m.group(2).lower() != "weapon" or (want and m.group(1) != want):
            continue
        kv = dict(re.findall(r'"([^"]+)"\s+"([^"]*)"', m.group(3)))
        kv["_name"] = m.group(1)
        return kv
    raise PortError("no weapon.gdf entry in this GDT")


def stats_from_fields(kv):
    """weapon-file / GDT fields -> canonical stats"""
    s = {}
    for c, f in STAT_FIELDS.items():
        if f in kv and kv[f] != "":
            s[c] = kv[f] if c == "display" else _num(kv[f])
    ft = _num(kv.get("fireTime"))
    if ft:
        s["rpm"] = round(60.0 / ft, 1)
    ftype = (kv.get("fireType") or "").lower()
    s["fire"] = "auto" if "auto" in ftype else "burst3" if "3" in ftype else "burst2" if "2" in ftype else \
        "burst4" if "4" in ftype else "semi" if ftype else ""
    wc = (kv.get("weaponClass") or "").lower()
    if wc:
        s["class"] = CLASS_FROM.get(wc, "ar")
        if s["class"] == "ar" and (_num(kv.get("fireTime"), 0) or 0) >= 0.5 and "auto" not in ftype:
            s["class"] = "sniper"
    for k in ("gunModel", "worldModel", "viewModel"):
        if kv.get(k):
            s.setdefault("models", {})[k] = kv[k]
    s["anims"] = {k: kv[k] for k in ANIM_FIELDS if kv.get(k)}
    s["sounds"] = {k: kv[k] for k in SOUND_FIELDS if kv.get(k)}
    return s


def read_stats(path=None, gun_key="", cls="", log=_log):
    """stats from: our JSON ({damage, rpm, mag, reserve, reload_s, range_max, class, pap{}}), a WEAPONFILE, a BO3 GDT,
    + the Gun Tool's data\\weapons_map.json row (class, names, PaP name) for gun_key"""
    s, src = {}, []
    if path:
        with open(path, encoding="utf-8", errors="replace") as fh:
            text = fh.read()
        st = text.lstrip()
        if st.startswith("{") and path.lower().endswith(".json"):
            d = json.loads(text)
            s.update(d.get("stats", d))
            src.append("stats JSON %s" % os.path.basename(path))
        elif st.upper().startswith("WEAPONFILE"):
            s.update(stats_from_fields(parse_weaponfile(text)))
            src.append("weapon file %s" % os.path.basename(path))
        elif '.gdf"' in text:
            s.update(stats_from_fields(parse_gdt_weapon(text)))
            src.append("BO3 GDT %s" % os.path.basename(path))
        else:
            raise PortError("stats file not understood (JSON / WEAPONFILE / GDT): %s" % path)
    if gun_key:
        wm = _jload(os.path.join(DATA, "weapons_map.json"), {}) or {}
        row = next((r for r in wm.get("guns", []) if r.get("key") == gun_key or r.get("bo3_id") == gun_key), None)
        if row:
            s.setdefault("class", CLASS_FROM.get(str(row.get("bo3_class") or "").lower(), "ar"))
            s.setdefault("display", row.get("our_name") or gun_key)
            s.setdefault("pap", {}).setdefault("name", row.get("pap_name") or "")
            s["gun_key"] = row.get("key")
            s["bo3_id"] = row.get("bo3_id")
            s["bo7_stem"] = row.get("bo7_stem")
            src.append("Gun Tool row %s (data\\weapons_map.json)" % row.get("key"))
        else:
            log("gun key %r not in data\\weapons_map.json" % gun_key)
    if cls:
        s["class"] = CLASS_FROM.get(cls.lower(), cls.lower())
    s.setdefault("class", "ar")
    if s["class"] not in CLASSES:
        s["class"] = CLASS_FROM.get(s["class"], "ar")
    s["_sources"] = src
    return s


def pap_stats(s):
    p = dict(DEFAULT_PAP)
    given = s.get("pap") or {}
    p.update({k: v for k, v in given.items() if v not in (None, "")})
    out = dict(s)
    if s.get("damage") is not None:
        out["damage"] = round(float(given.get("damage") or s["damage"] * float(p["damage_mult"])))
    if s.get("damage_min") is not None:
        out["damage_min"] = round(float(s["damage_min"]) * float(p["damage_mult"]))
    if s.get("mag") is not None:
        out["mag"] = int(round(float(given.get("mag") or s["mag"] * float(p["mag_mult"]))))
    if s.get("reserve") is not None:
        out["reserve"] = int(round(float(given.get("reserve") or s["reserve"] * float(p["reserve_mult"]))))
    out["display"] = given.get("name") or "%s (Upgraded)" % (s.get("display") or "Weapon")
    out["_pap_rule"] = "from the source / Gun Tool" if given else "default rule (damage x2, reserve x1.5)"
    return out


def stat_fields(s, dst):
    """canonical stats -> weapon file / GDT field dict for a model target"""
    f = {}
    for c, k in STAT_FIELDS.items():
        if s.get(c) not in (None, ""):
            v = s[c]
            f[k] = v if isinstance(v, str) else (("%.3f" % v).rstrip("0").rstrip(".") if isinstance(v, float) and
                                                 v != int(v) else str(int(v)))
    if s.get("rpm"):
        f["fireTime"] = "%.4f" % (60.0 / float(s["rpm"]))
    if s.get("fire"):
        f["fireType"] = FIRE_TYPES.get(s["fire"], "Full Auto")
    f["weaponClass"] = CLASS_TO_FILE.get(s.get("class", "ar"), "rifle")
    if dst in ("waw", "bo1", "cod4", "cod2") and s.get("class") == "melee":
        f["weaponClass"] = "pistol"
    return f


def _stock_weapon_file(dst, cls):
    """official Mod Tools raw weapon file of the target's stock gun of this class (read only), if installed"""
    mm = {}
    if dst in ("waw", "bo1"):
        mm = _jload(os.path.join(DATA, "%s_export" % dst, "model_map.json"), {}) or {}
    name = (mm.get("weapons_by_class") or {}).get(cls) or (mm.get("weapons_by_class") or {}).get(
        {"special": "wonder"}.get(cls, cls))
    root, _ = (None, None)
    try:
        if dst in ("waw", "bo1"):
            import oldcod_target as OT
            root, _ = OT.find_install(dst)
    except Exception:  # noqa: BLE001
        root = None
    if name and root:
        for sub in ("sp", "mp"):
            p = os.path.join(root, "raw", "weapons", sub, name)
            if os.path.isfile(p):
                return name, p
    return name, None


def nearest_gun(dst, s):
    """script targets / BO7: the existing gun closest to the source (same class, closest rpm + mag)"""
    cls = s.get("class", "ar")
    if dst == "bo2":
        mm = _jload(os.path.join(DATA, "bo2_plutonium_export", "model_map.json"), {}) or {}
        if s.get("bo3_id") and (mm.get("weapons_by_bo3_id") or {}).get(s["bo3_id"]):
            return {"name": mm["weapons_by_bo3_id"][s["bo3_id"]], "why": "same BO3 id %s" % s["bo3_id"]}
        n = (mm.get("weapons_by_class") or {}).get(cls) or (mm.get("weapons_by_class") or {}).get("ar")
        return {"name": n, "why": "BO2 stock %s" % cls}
    if dst == "bo7":
        if s.get("bo7_stem"):
            return {"name": s["bo7_stem"], "why": "Gun Tool row's BO7 stem"}
        wm = _jload(os.path.join(DATA, "weapons_map.json"), {}) or {}
        rows = [r for r in wm.get("guns", []) if r.get("bo7_stem") and
                CLASS_FROM.get(str(r.get("bo3_class") or "").lower(), "") == cls]
        rows.sort(key=lambda r: (not r.get("proven_give"), -int(r.get("confidence") or 0)))
        if rows:
            return {"name": rows[0]["bo7_stem"], "why": "BO7 gun of class %s used by %s (%s)" % (
                cls, rows[0].get("key"), "proven give" if rows[0].get("proven_give") else "unproven")}
        return {"name": "", "why": "no BO7 gun of class %s in data\\weapons_map.json" % cls}
    st = _jload(STOCK_JSON, {}) or {}
    rows = ((st.get("weapons") or {}).get(dst) or {}).get(cls) or ((st.get("weapons") or {}).get(dst) or {}).get("ar")
    if not rows:
        return {"name": "", "why": "no stock list"}
    rpm, mag = float(s.get("rpm") or 0), float(s.get("mag") or 0)

    def dist(r):
        d = 0.0
        if rpm:
            d += abs(math.log((r.get("rpm") or rpm) / rpm))
        if mag:
            d += 0.5 * abs(math.log(max(1, r.get("mag") or mag) / max(1.0, mag)))
        return d
    best = min(rows, key=dist)
    return {"name": best["name"], "why": "closest %s by fire rate / mag (%s rpm, %s mag)" % (
        cls, best.get("rpm"), best.get("mag"))}


def weapon_override_gsc(dst, fn, gun, s, sp):
    """script-target gun: give the stock gun with our reserve ammo + scale its damage by the source's damage ratio"""
    mult = 1.0
    if s.get("damage") and s.get("_target_damage"):
        mult = float(s["damage"]) / float(s["_target_damage"])
    L = ["// %s.gsc - %s (%s). NEAREST EXISTING gun %s stands in for '%s'." % (fn, APP, datetime.date.today(), gun,
                                                                             s.get("display") or fn),
         "// Custom weapon files / models cannot load in this client: only the stock gun + script overrides.",
         "// UNVERIFIED (client not installed here): structure-linted only.", "#include maps\\mp\\_utility;", "",
         "init()", "{", '\tlevel.bw_port_gun = "%s";' % gun, "\tlevel.bw_port_reserve = %d;" % int(s.get("reserve") or 0),
         "\tlevel.bw_port_clip = %d;" % int(s.get("mag") or 0), "\tlevel.bw_port_dmg = %.3f;" % mult]
    if dst == "bo2":
        L += ["\tmaps\\mp\\zombies\\_zm_spawner::register_zombie_damage_callback(::bw_port_zombie_damage);"]
    else:
        L += ["\tlevel.bw_port_orig_damage = level.callbackPlayerDamage;",
              "\tlevel.callbackPlayerDamage = ::bw_port_player_damage;"]
    L += ["}", "", "bw_port_give()", "{", "\tself giveWeapon(level.bw_port_gun);",
          "\tif(level.bw_port_clip > 0 && level.bw_port_clip < weaponClipSize(level.bw_port_gun))",
          "\t\tself setWeaponAmmoClip(level.bw_port_gun, level.bw_port_clip);",
          "\tif(level.bw_port_reserve > 0)", "\t\tself setWeaponAmmoStock(level.bw_port_gun, level.bw_port_reserve);",
          "\tself switchToWeapon(level.bw_port_gun);", "}", ""]
    if dst == "bo2":
        L += ["bw_port_zombie_damage(mod, hit_location, hit_origin, player, amount)", "{",
              "\tif(!isDefined(player) || !isPlayer(player) || level.bw_port_dmg == 1)", "\t\treturn false;",
              "\tif(player getCurrentWeapon() != level.bw_port_gun)", "\t\treturn false;",
              "\textra = int(amount * (level.bw_port_dmg - 1));", "\tif(extra > 0)",
              "\t\tself doDamage(extra, hit_origin, player);", "\treturn false;", "}", ""]
    else:
        L += ["bw_port_player_damage(eInflictor, eAttacker, iDamage, iDFlags, sMeansOfDeath, sWeapon, vPoint, vDir, "
              "sHitLoc, psOffsetTime)", "{", "\tif(isDefined(sWeapon) && sWeapon == level.bw_port_gun)",
              "\t\tiDamage = int(iDamage * level.bw_port_dmg);",
              "\tself [[level.bw_port_orig_damage]](eInflictor, eAttacker, iDamage, iDFlags, sMeansOfDeath, sWeapon, "
              "vPoint, vDir, sHitLoc, psOffsetTime);", "}", ""]
    return "\n".join(L)


def weaponfile_text(fields):
    keys = sorted(fields, key=lambda k: (k != "displayName", k.lower()))
    return "WEAPONFILE\\" + "\\".join("%s\\%s" % (k, fields[k]) for k in keys)


def gdt_weapon_text(entries):
    rows = ["{"]
    for name, fields in entries:
        rows += ['\t"%s" ( "weapon.gdf" )' % name, "\t{"]
        rows += ['\t\t"%s" "%s"' % (k, str(v).replace('"', "'")) for k, v in sorted(fields.items())]
        rows.append("\t}")
    rows.append("}")
    return "\n".join(rows) + "\n"


# ================================================================================================ WEAPON port
def port_weapon(name, src, dst, view=None, world=None, stats=None, gun_key="", cls="", licence="auto", out=None,
                texture_dirs=(), hash_file=None, log=_log):
    src = norm_game(src)
    dst = norm_game(dst, as_target=True)
    t = GAMES[dst]
    pid = safe_id(name)
    s = read_stats(stats, gun_key, cls, log)
    s.setdefault("display", name)
    pdir = port_dir_for(name, src, dst, out)
    inputs = [p for p in (view, world, stats) if p]
    lic = detect_licence([view, world, stats] if (view or world or stats) else [], src, licence)
    level, why = pair_support(src, dst, "weapon")
    rep = {"tool": APP, "date": datetime.datetime.now().isoformat(timespec="seconds"), "kind": "weapon", "name": name,
           "id": pid, "from": src, "to": dst, "from_label": label(src), "to_label": label(dst),
           "from_family": family(src), "to_family": t["family"], "target_mode": t["mode"], "support": level,
           "support_why": why, "licence": dict(lic, local_only=lic["id"] in LOCAL_ONLY), "converted": [], "mapped": [],
           "manual": [], "warnings": [], "limits": limits_text(dst), "parts": {}, "files": [],
           "stats_in": {k: v for k, v in s.items() if not k.startswith("_")}, "stats_sources": s["_sources"]}
    outputs = []
    missing_stats = [k for k in ("damage", "rpm", "mag", "reserve", "reload_s") if s.get(k) in (None, "")]
    if missing_stats:
        rep["warnings"].append("stats not given: %s - the target keeps its template / stock value for those" %
                               ", ".join(missing_stats))
    log("%s: weapon '%s' %s -> %s (%s)" % (APP, name, label(src), label(dst), t["mode"]))
    if t["mode"] == "model":
        if not (view or world):
            rep["manual"].append("no view / world model given: only the stats + weapon entry were written")
        mdir = os.path.join(pdir, "model_export", "blackwing_ports", pid)
        names, tex_files = {}, []
        for part, path in (("weapon_view", view), ("weapon_world", world)):
            if not path:
                continue
            m = read_model(path, log)
            inputs.append(m.path)
            rig = remap_rig(m, part, dst)
            mname = "%s_bw_%s" % ("viewmodel" if part == "weapon_view" else "wpn", pid) if dst != "bo3" else \
                "wpn_t7_bw_%s_%s" % (pid, "view" if part == "weapon_view" else "world")
            m.name = mname
            fpath = os.path.join(mdir, mname + ".xmodel_export")
            st = write_xmodel_export(fpath, m, "%s %s ported %s -> %s" % (name, part, label(src), label(dst)))
            outputs.append(fpath)
            names[part] = (mname, len(m.bones))
            tex_files += find_textures(m, texture_dirs)
            rep["parts"][part] = {"source": m.path, "model": mname, "file": os.path.relpath(fpath, pdir), "stats": st,
                                  "rig": rig, "source_notes": m.notes, "skinned": m.skinned}
            rep["converted"].append("%s -> %s.xmodel_export (%d tags/bones, %d tris)" % (part, mname, rig["bones_after"],
                                                                                         st["tris"]))
            if rig["renamed"]:
                rep["converted"].append("%s tags renamed: %s" % (part, ", ".join("%s->%s" % kv for kv in
                                                                                  list(rig["renamed"].items())[:12])))
            if rig["missing_required"]:
                rep["manual"].append("%s is missing tags %s needs: %s (muzzle flash / shell eject / hand attach would "
                                     "sit at the origin) - add them in Blender / Maya" % (
                                         part, t["label"], ", ".join(rig["missing_required"])))
            if st["tris"] > t["tris"]:
                rep["warnings"].append("%s has %d tris (guide %d for %s)" % (part, st["tris"], t["tris"], t["label"]))
        tx = convert_textures(sorted(set(tex_files)), os.path.join(pdir, "texture_assets", "blackwing_ports", pid), dst,
                              "bw_port_%s_materials" % pid, "blackwing_ports\\%s" % pid, log)
        rep["textures"] = tx
        outputs += [p for p in tx["files"] if os.path.isfile(p)]
        if tx["files"]:
            rep["converted"].append("%d textures converted for %s" % (len(tx["files"]), t["label"]))
        elif names:
            rep["manual"].append("textures: %s - run them through the Texture Tool (target %s)" % (tx["status"], t["tex"]))
        # weapon entries
        base = stat_fields(s, dst)
        up = stat_fields(pap_stats(s), dst)
        rep["stats_out"] = base
        rep["pap_out"] = up
        rep["pap_rule"] = pap_stats(s)["_pap_rule"]
        stock_name, stock_file = (None, None)
        anims_sounds = {}
        if dst in ("waw", "bo1"):
            stock_name, stock_file = _stock_weapon_file(dst, s.get("class", "ar"))
            if stock_file:
                kv = parse_weaponfile(open(stock_file, encoding="utf-8", errors="replace").read())
                anims_sounds = {k: kv[k] for k in ANIM_FIELDS + SOUND_FIELDS if kv.get(k)}
                rep["mapped"].append("anims + sounds -> %s's stock %s (%d fields, read from the Mod Tools raw)" % (
                    t["label"], stock_name, len(anims_sounds)))
        if not anims_sounds:
            same = src == dst or family(src) == t["family"]
            src_as = dict(s.get("anims") or {}, **(s.get("sounds") or {}))
            if same and src_as:
                anims_sounds = src_as
                rep["mapped"].append("anims + sounds: kept the source's names (same engine family %s)" % t["family"])
            else:
                rep["manual"].append("anims + sounds: copy the %s fields from %s's stock %s gun%s in Asset Manager / APE "
                                     "(custom anims are not converted between engines)" % (
                                         ", ".join(ANIM_FIELDS[:6]) + " ...", t["label"], s.get("class"),
                                         " (%s)" % stock_name if stock_name else ""))
        models = {}
        if "weapon_view" in names:
            models["gunModel"] = names["weapon_view"][0]
        if "weapon_world" in names:
            models["worldModel"] = names["weapon_world"][0]
        wname = pid + t.get("suffix", "")
        uname = pid + "_upgraded" + t.get("suffix", "")
        base_all = dict(anims_sounds, **base, **models)
        up_all = dict(anims_sounds, **up, **models)
        if t.get("weapon_fmt") == "gdt":
            gdt = _write(os.path.join(pdir, "source_data", "bw_port_%s_weapons.gdt" % pid),
                         gdt_weapon_text([(wname, base_all), (uname, up_all)]), crlf=True)
            outputs.append(gdt)
            rep["converted"].append("BO3 weapon GDT %s (+ %s Pack-a-Punched)" % (wname, uname))
            rep["manual"].append("BO3: in APE copy a stock gun of class %s (fields not written here: anims, sounds, "
                                 "fx, attachments) and paste these stat fields - field names are the T7 weapon.gdf "
                                 "names, check any APE rejects" % s.get("class"))
            mrows = ["{"]
            for mn, nb in names.values():
                p = [v for v in rep["parts"].values() if v["model"] == mn][0]["file"]
                mrows += ['\t"%s" ( "xmodel.gdf" )' % mn, "\t{", '\t\t"filename" "%s"' % p.replace("\\", "\\\\"),
                          '\t\t"type" "%s"' % ("animated" if nb > 1 else "rigid"), "\t}"]
            mrows.append("}")
            outputs.append(_write(os.path.join(pdir, "source_data", "bw_port_%s_models.gdt" % pid),
                                  "\n".join(mrows) + "\n", crlf=True))
            try:
                import weapon_bo3_export as WB
                header = WB.HEADER
                vo = WB.VO_OF.get(CLASS_TO_FILE.get(s.get("class", "ar"), "rifle"), "rifle")
            except Exception:  # noqa: BLE001
                header = ["weapon_name", "upgrade_name", "hint", "cost", "weaponVO"]
                vo = "rifle"
            row = {h: "" for h in header}
            row.update({"weapon_name": wname, "upgrade_name": uname, "hint": "&ZOMBIE_WEAPON_%s" % pid.upper(),
                        "cost": "1000", "weaponVO": vo, "class": CLASS_TO_FILE.get(s.get("class", "ar"), "rifle")})
            for h in header:
                if h.endswith("_false") or h in ("is_limited", "is_aat_exempt", "is_wonder_weapon", "in_box",
                                                 "upgrade_in_box", "create_vox", "wallbuy_autospawn"):
                    row[h] = row[h] or ("TRUE" if h in ("in_box", "upgrade_in_box") else "FALSE")
            csv = _write(os.path.join(pdir, "gamedata", "weapons", "zm", "bw_port_%s.csv" % pid),
                         ",".join(header) + "\n" + ",".join(str(row[h]) for h in header) + "\n")
            outputs.append(csv)
            rep["converted"].append("zombies weapon table row (the owner's zm weapons CSV columns)")
            zone_lines = ["weapon,%s" % wname, "weapon,%s" % uname] + ["xmodel,%s" % n for n, _ in names.values()]
            outputs.append(_write(os.path.join(pdir, "zone", "bw_port_%s.zone" % pid), "\n".join(zone_lines) + "\n"))
        else:
            wdir = os.path.join(pdir, "raw", t["weapon_dir"])
            outputs.append(_write(os.path.join(wdir, wname), weaponfile_text(base_all)))
            rep["converted"].append("weapon file raw\\%s\\%s" % (t["weapon_dir"], wname))
            if t.get("zombies"):
                outputs.append(_write(os.path.join(wdir, uname), weaponfile_text(up_all)))
                rep["converted"].append("Pack-a-Punch weapon file %s (%s)" % (uname, rep["pap_rule"]))
                snip = ["// zombies registration for %s (%s) - paste into your map's weapon setup" % (wname, t["label"])]
                if dst == "waw":
                    snip += ['// maps\\_zombiemode_weapons.gsc init_weapons():',
                             'add_zombie_weapon( "%s", &"ZOMBIE_WEAPON_%s", 1000, "vox_%s" );' % (
                                 wname, pid.upper(), CLASS_TO_FILE.get(s.get("class"), "rifle"))]
                else:
                    snip += ['include_weapon( "%s" );' % wname, 'include_weapon( "%s", false );' % uname,
                             '// + a row for %s in your map\'s zombie weapon table (cost, upgrade name %s)' % (wname, uname)]
                outputs.append(_write(os.path.join(pdir, "zombies_weapon_snippet.txt"), "\n".join(snip) + "\n"))
            else:
                rep["warnings"].append("%s has no zombies mode: no Pack-a-Punch weapon written (MP weapon only)" %
                                       t["label"])
            zl = ["weapon,%s/%s" % (t["weapon_dir"].split("\\")[-1], wname)] + ["xmodel,%s" % n for n, _ in names.values()]
            outputs.append(_write(os.path.join(pdir, "zone_source", "bw_port_%s.csv" % pid), "\n".join(zl) + "\n"))
            mrows = ["{"]
            for mn, nb in names.values():
                p = [v for v in rep["parts"].values() if v["model"] == mn][0]["file"]
                mrows += ['\t"%s" ( "xmodel.gdf" )' % mn, "\t{", '\t\t"filename" "%s"' % p.replace("\\", "\\\\"),
                          '\t\t"type" "%s"' % ("animated" if nb > 1 else "rigid"), "\t}"]
            mrows.append("}")
            if names:
                outputs.append(_write(os.path.join(pdir, "source_data", "bw_port_%s_models.gdt" % pid),
                                      "\n".join(mrows) + "\n", crlf=True))
        rep["converted"].append("stats: %s" % ", ".join("%s=%s" % (k, v) for k, v in base.items()))
    else:
        g = nearest_gun(dst, s)
        if not g.get("name"):
            raise PortError("no existing %s gun found for class %s (%s)" % (t["label"], s.get("class"), g.get("why")))
        rep["mapped"].append("gun -> %s (%s)" % (g["name"], g["why"]))
        rep["mapped"].append("model / anims / sounds -> the stock %s's own" % g["name"])
        if t["mode"] == "script":
            fn = "bw_port_%s" % pid
            txt = weapon_override_gsc(dst, fn, g["name"], s, None)
            extra = ("register_zombie_damage_callback", "giveWeapon", "switchToWeapon", "weaponClipSize",
                     "setWeaponAmmoClip", "setWeaponAmmoStock", "doDamage", "getCurrentWeapon")
            probs = _lint(txt, dst, extra)
            outputs.append(_write(os.path.join(pdir, "scripts", fn + ".gsc"), txt, crlf=True))
            rep["gsc_lint"] = probs
            rep["converted"].append("GSC %s.gsc: give %s with reserve %s%s%s" % (
                fn, g["name"], s.get("reserve") or "stock", ", damage x%.2f (needs the stock damage in the stats as "
                "'_target_damage')" % (float(s["damage"]) / float(s["_target_damage"])) if s.get("damage") and
                s.get("_target_damage") else "", "" if not probs else " (LINT: %s)" % "; ".join(probs)))
            rep["manual"].append("%s CANNOT load custom weapon files / models: fire rate, reload time, range and the "
                                 "model stay the stock gun's; a script can only lower the clip, set reserve ammo and "
                                 "scale damage" % t["label"])
        else:
            row = {"key": "port_%s" % pid, "our_name": s.get("display") or name, "bo7_stem": g["name"],
                   "bo3_class": CLASS_TO_FILE.get(s.get("class"), "rifle"), "pap_name": pap_stats(s)["display"],
                   "source": "cross port from %s" % label(src)}
            outputs.append(_write(os.path.join(pdir, "bo7", "weapons_map_row.json"), json.dumps(row, indent=1)))
            rep["converted"].append("BO7 weapons_map row (merge into data\\weapons_map.json via the Gun Tool)")
            rep["manual"].append("Kronos cannot load weapon models or weapon files: the gun IS the BO7 stem %s; only "
                                 "the Gun Tool's damage %% / PaP data applies (no clip-size raise)" % g["name"])
    return _finish(rep, pdir, name, "weapon", src, dst, lic, inputs, outputs, hash_file, log)


# ================================================================================================ finish
def _finish(rep, pdir, name, kind, src, dst, lic, inputs, outputs, hash_file, log):
    outputs = [p for p in dict.fromkeys(outputs) if p and os.path.isfile(p)]
    man_path, man = write_manifest(pdir, name, kind, src, dst, lic, list(dict.fromkeys(inputs)), outputs)
    rep["files"] = [os.path.relpath(p, pdir) for p in outputs] + ["asset_manifest.json", "port_report.json",
                                                                  "README.txt"]
    if lic["id"] in LOCAL_ONLY:
        rep["licence"]["publish"] = "BLOCKED: %s - local use only; publish_safety blocks this folder" % lic["id"]
        n = register_hashes(man, hash_file, log=log)
        rep["licence"]["hashes_registered"] = n
    else:
        rep["licence"]["publish"] = "ok (%s)" % lic["id"]
    if rep["target_mode"] == "model" and not rep["manual"] and not rep["warnings"] and rep["support"] == "full":
        rep["result"] = "full"
    elif rep["target_mode"] == "model":
        rep["result"] = "partial"
    else:
        rep["result"] = "mapped"
    with open(os.path.join(pdir, "port_report.json"), "w", encoding="utf-8") as fh:
        json.dump(rep, fh, indent=1, default=str)
    _write(os.path.join(pdir, "README.txt"), readme(rep), crlf=True)
    # Offline loader packaging is additive; preserve the existing export on failure.
    try:
        from loader_contract import package_port_export
        rep["loader_package"] = package_port_export(pdir, rep)
        rep["files"].append("asset-package.json")
    except Exception as exc:
        rep["loader_package"] = {"status": "package_failed", "error": str(exc), "runtime_ready": False}
        log("offline loader packaging failed: %s" % exc)
    rep["dir"] = pdir
    log("port written: %s (%s)" % (pdir, rep["result"]))
    return rep


def readme(rep):
    L = ["%s - %s port: %s" % (APP, rep["kind"], rep["name"]), "=" * 72,
         "From %s (%s)  ->  To %s (%s), target mode: %s" % (rep["from_label"], rep["from_family"], rep["to_label"],
                                                            rep["to_family"], rep["target_mode"]),
         "Result: %s   (pair support: %s - %s)" % (rep.get("result", "?").upper(), rep["support"], rep["support_why"]),
         "Made: %s" % rep["date"], "",
         "LICENCE: %s  (%s)" % (rep["licence"]["id"], rep["licence"].get("why", "")),
         "  %s" % rep["licence"].get("publish", ""), ""]
    for title, key in (("CONVERTED", "converted"), ("MAPPED TO AN EXISTING ASSET", "mapped"),
                       ("NEEDS MANUAL WORK", "manual"), ("WARNINGS", "warnings")):
        L.append(title + ":")
        L += ["  - %s" % x for x in rep.get(key) or ["(none)"]]
        L.append("")
    L.append("TARGET LIMITS (%s):" % rep["to_label"])
    L += ["  %s: %s" % kv for kv in rep["limits"].items()]
    for part, p in (rep.get("parts") or {}).items():
        rig = p.get("rig") or {}
        L += ["", "%s: %s  <- %s" % (part.upper(), p["model"], p["source"]),
              "  bones %s -> %s, renamed %d, collapsed %d, influences capped %d" % (
                  rig.get("bones_before"), rig.get("bones_after"), len(rig.get("renamed") or {}),
                  len(rig.get("collapsed") or {}), rig.get("influences_capped", 0))]
        if rig.get("missing_required"):
            L.append("  MISSING bones the target's anims need: %s" % ", ".join(rig["missing_required"]))
    L += ["", "FILES (copy into the target's Mod Tools / scripts folder yourself; this tool never writes there):"]
    L += ["  %s" % f for f in rep.get("files", [])]
    L += ["", "Nothing here was run in a game. Full details: port_report.json"]
    return "\n".join(L) + "\n"


# ================================================================================================ CLI
def main(argv=None):
    ap = argparse.ArgumentParser(description=APP)
    sub = ap.add_subparsers(dest="cmd", required=True)
    mx = sub.add_parser("matrix")
    mx.add_argument("--kind", default="character", choices=("character", "weapon"))
    c = sub.add_parser("character")
    w = sub.add_parser("weapon")
    for p in (c, w):
        p.add_argument("--from", dest="src", required=True)
        p.add_argument("--to", dest="dst", required=True)
        p.add_argument("--name", required=True)
        p.add_argument("--licence", default="auto")
        p.add_argument("--out")
        p.add_argument("--textures", action="append", default=[])
    c.add_argument("--body", required=True)
    c.add_argument("--head")
    c.add_argument("--hands")
    c.add_argument("--hints", default="")
    c.add_argument("--map", default="")
    w.add_argument("--view")
    w.add_argument("--world")
    w.add_argument("--stats")
    w.add_argument("--gun-key", default="")
    w.add_argument("--class", dest="cls", default="")
    a = ap.parse_args(argv)
    try:
        if a.cmd == "matrix":
            for s, d, lv, why in matrix(a.kind):
                print("%-7s -> %-5s %-8s %s" % (s, d, lv, why))
            return 0
        if a.cmd == "character":
            r = port_character(a.name, a.src, a.dst, a.body, a.head, a.hands, a.hints, a.licence, a.out, a.map,
                               a.textures)
        else:
            r = port_weapon(a.name, a.src, a.dst, a.view, a.world, a.stats, a.gun_key, a.cls, a.licence, a.out,
                            a.textures)
    except PortError as e:
        print("ERROR: %s" % e)
        return 1
    print(readme(r))
    return 0


if __name__ == "__main__":
    sys.exit(main())
