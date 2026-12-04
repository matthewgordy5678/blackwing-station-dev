"""Blackwing ASSET INDEX - one shared list of every asset we know (main pc helper ASSET BROWSER, 11-29).

Any tool that needs a "pick an asset" box uses this module instead of reading the dumps itself:

    import asset_index as AI
    AI.search(kind="body", text="robe")            -> list of entry dicts (best first)
    AI.search(kind="image", tags=["perks"])        -> tags must ALL match
    AI.search(text="zombie hornet", proven=True)   -> every word must match (name, label or tag)
    AI.get("c_sat_zmb_hornet_zombie_male_robe_brown")   -> entry dict or None (get(name, kind=...) to pick one)
    AI.get_all(name)                               -> every entry with that name (a name can be e.g. a prop AND a material)
    AI.kinds()                                     -> {"body": 1234, "prop": ...}
    AI.tags(kind=None, top=200)                    -> [(tag, count), ...]
    AI.used_by(name)                               -> [(file, line_no, line_text), ...] grep of our mods
    AI.rebuild()                                   -> rewrites data\\assets\\index.json, returns the summary dict

Entry fields (always present): name, kind, label, source (list), tags (list), proven (bool), proof (str).
Optional: size [x, y, z] (game units, bounds), lo/hi, dims [w, h] (pixels), bytes, path (file on disk),
thumb (PNG path for a thumbnail), maps (list), extra (dict).

KINDS
  body       BO7 character bodies usable on players (Forge "play as" pool + hero_bodies.json)
  prop       BO7 models (Forge spawn pool + GrayWolf prop catalogs with real bounds)
  ai         BO7 AI / zombie / boss spawn types (Forge spawn lists; tag boss / elite / special / normal)
  vehicle    BO7 vehicles (Forge vehicle lists)
  fx         BO7 effects (Forge FX lists)
  postfx     BO7 screen post effects            vision   BO7 vision sets
  sound      BO7 sound aliases (Forge sound lists)
  vo_alias   BO7 operator voice slots (hash_<alias>.ogg names from data\\bo7_vo_slots_real.json)
  material   BO7 materials named by the prop catalogs
  weapon     BO7 weapon stems (data\\weapons_map.json)
  brush      BO7 map brush / trigger entities SEEN IN GAME by the geo probe (geo_port_probe\\*.json)
  image      OUR images (mods\\blackwing_menu\\images, Assets\\Images) - thumb = the PNG itself
  audio      OUR audio (Assets\\Audio)
  bo3_model / bo3_material   source assets of our BO3 maps (prop_match bo3 catalogs)

"proven" = we have evidence from a real BO7 session: the geo probe saw it on a map, a game log names it, or our
shipping mod code uses it (our images; Kronos loads mod images). Everything else is "in the game files" only.
Read-only on every source. Standard library only (no Pillow needed here).
"""
import collections
import glob
import json
import os
import re
import struct
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
try:
    import bw_paths as P
except Exception:  # pragma: no cover - keeps the module usable on its own
    P = None

VERSION = 1
SOURCE_INDEX_SCHEMA = "blackwing.asset_source_index"
SOURCE_INDEX_VERSION = 1

# Editable source formats which are useful to the BO3/BO7 portability tools.
# The index stores file identity and provenance; it does not claim that any of
# these files are accepted by a BO7 runtime.
SOURCE_SUFFIX_KINDS = {
    ".xmodel_export": "model", ".semodel": "model", ".obj": "model",
    ".glb": "model", ".gltf": "model",
    ".tif": "texture", ".tiff": "texture", ".tga": "texture",
    ".png": "texture", ".dds": "texture", ".iwi": "texture",
    ".gdt": "material_definition", ".mtl": "material_definition",
    ".xanim_export": "animation", ".atr": "animation", ".anim": "animation",
    ".wav": "audio", ".ogg": "audio", ".flac": "audio", ".mp3": "audio",
    ".wem": "audio",
    ".gsc": "script", ".csc": "script", ".gsh": "script",
    ".map": "map", ".nav": "navigation", ".navmesh": "navigation",
    ".aabb": "collision", ".colmap": "collision",
}
SOURCE_INDEX_IGNORED_DIRS = {
    ".git", ".hg", ".svn", "__pycache__", ".pytest_cache", "node_modules",
    "compiled", "build", "dist", "publish", "staging", "staged", "backups",
    "cache", "caches", "temp", "tmp", "logs", "crashdumps",
}


def _wb():
    return P.workbench() if P else os.path.dirname(HERE)


def _kronos():
    return P.kronos() if P else os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "cod25", "kronos")


def _cod25():
    return P.cod25() if P else os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "cod25")


def index_path():
    return os.path.join(_wb(), "data", "assets", "index.json")


def source_index_path():
    """Path for the separately versioned editable BO3 source asset catalog."""
    return os.path.join(_wb(), "data", "assets", "bo3_source_index.json")


def scan_source_assets(roots, progress=None, cancel=None):
    """Index supported editable source files under *roots* without modifying them.

    The result intentionally includes every matching path, even when multiple
    files share a stem. Consumers must handle conflicts instead of relying on
    filesystem order. Hashes are deferred to selected assets so a large shared
    texture pool can be indexed quickly.
    """
    if isinstance(roots, (str, os.PathLike)):
        roots = [roots]
    normalized = []
    seen_roots = set()
    for raw in roots or ():
        try:
            root = os.path.realpath(os.fspath(raw))
        except (TypeError, ValueError):
            continue
        key = os.path.normcase(root)
        if os.path.isdir(root) and key not in seen_roots:
            seen_roots.add(key)
            normalized.append(root)

    rows = []
    seen_paths = set()
    for root_index, root in enumerate(normalized):
        for current, directories, filenames in os.walk(root, followlinks=False):
            directories[:] = sorted(
                name for name in directories
                if name.casefold() not in SOURCE_INDEX_IGNORED_DIRS
            )
            for filename in sorted(filenames, key=str.casefold):
                is_cancelled = cancel() if callable(cancel) else bool(cancel.is_set()) if hasattr(cancel, "is_set") else bool(cancel)
                if is_cancelled:
                    raise InterruptedError("Source asset indexing cancelled")
                extension = os.path.splitext(filename)[1].casefold()
                kind = SOURCE_SUFFIX_KINDS.get(extension)
                if not kind:
                    continue
                path = os.path.realpath(os.path.join(current, filename))
                key = os.path.normcase(path)
                if key in seen_paths:
                    continue
                seen_paths.add(key)
                try:
                    stat = os.stat(path)
                except OSError:
                    continue
                rel = os.path.relpath(path, root).replace(os.sep, "/")
                rows.append({
                    "name": os.path.splitext(filename)[0],
                    "stem": os.path.splitext(filename)[0].casefold(),
                    "kind": kind,
                    "extension": extension,
                    "path": path,
                    "root": root,
                    "root_index": root_index,
                    "relative_path": rel,
                    "bytes": stat.st_size,
                    "mtime_ns": stat.st_mtime_ns,
                })
        if progress:
            progress("Indexed source root %d/%d: %s" % (root_index + 1, len(normalized), root))
    rows.sort(key=lambda row: (row["kind"], row["stem"], row["path"].casefold()))
    return {
        "schema": SOURCE_INDEX_SCHEMA,
        "version": SOURCE_INDEX_VERSION,
        "roots": normalized,
        "built": time.strftime("%Y-%m-%d %H:%M:%S"),
        "total": len(rows),
        "counts": dict(collections.Counter(row["kind"] for row in rows)),
        "assets": rows,
    }


def rebuild_source_index(roots=None, path=None, progress=None, cancel=None):
    """Persist the editable-source index for reuse by Asset Hub and makers.

    With no roots, use the configured BO3 project and Mod Tools folders. The
    compiled BO3 game install is deliberately excluded; it is not editable
    source and can be very large.
    """
    if roots is None:
        configured = []
        if P:
            for key in ("bo3_project", "bo3_tools_root"):
                value = P.get(key)
                if value:
                    configured.append(value)
        roots = configured
    doc = scan_source_assets(roots, progress=progress, cancel=cancel)
    output = os.path.abspath(os.fspath(path or source_index_path()))
    os.makedirs(os.path.dirname(output), exist_ok=True)
    temp = output + ".tmp"
    with open(temp, "w", encoding="utf-8") as stream:
        json.dump(doc, stream, separators=(",", ":"))
    os.replace(temp, output)
    return {"path": output, "total": doc["total"], "counts": doc["counts"], "roots": doc["roots"]}


def load_source_index(path=None):
    """Read the persisted editable-source index, returning None if it is stale/missing."""
    doc = _jload(path or source_index_path())
    if not isinstance(doc, dict) or doc.get("schema") != SOURCE_INDEX_SCHEMA or doc.get("version") != SOURCE_INDEX_VERSION:
        return None
    if not isinstance(doc.get("assets"), list) or not isinstance(doc.get("roots"), list):
        return None
    return doc


KIND_INFO = collections.OrderedDict([
    ("body", "BO7 character body (play as)"),
    ("prop", "BO7 model / prop"),
    ("ai", "BO7 AI / zombie type"),
    ("vehicle", "BO7 vehicle"),
    ("fx", "BO7 effect"),
    ("postfx", "BO7 screen effect"),
    ("vision", "BO7 vision set"),
    ("sound", "BO7 sound alias"),
    ("vo_alias", "BO7 operator voice slot"),
    ("material", "BO7 material"),
    ("weapon", "BO7 weapon stem"),
    ("brush", "BO7 map entity seen in game"),
    ("image", "our image"),
    ("audio", "our audio"),
    ("bo3_model", "BO3 source model"),
    ("bo3_material", "BO3 source material"),
])
KIND_ORDER = {k: i for i, k in enumerate(KIND_INFO)}

# folders of mods that are not ours (read for names, but "used by" ignores them)
FOREIGN_MODS = {"forge_tool"}
TEXT_EXT = (".lua", ".gsc", ".csc", ".gsh", ".json", ".csv", ".txt", ".cfg", ".str")


# ================================================================================ build helpers
class _Builder:
    def __init__(self):
        self.e = {}          # (kind, name) -> entry
        self.notes = []

    def add(self, kind, name, source, tags=(), label=None, **kw):
        if not name:
            return None
        key = (kind, name)
        ent = self.e.get(key)
        if ent is None:
            ent = {"name": name, "kind": kind, "label": label or "", "source": [], "tags": [],
                   "proven": False, "proof": ""}
            self.e[key] = ent
        if label and not ent["label"]:
            ent["label"] = label
        if source and source not in ent["source"]:
            ent["source"].append(source)
        for t in tags:
            if t and t not in ent["tags"]:
                ent["tags"].append(t)
        for k, v in kw.items():
            if v is None or v == "" or v == [] or v == {}:
                continue
            if k == "maps":
                ent.setdefault("maps", [])
                for m in v:
                    if m not in ent["maps"]:
                        ent["maps"].append(m)
            elif k == "extra":
                ent.setdefault("extra", {}).update(v)
            elif k not in ent:
                ent[k] = v
        return ent

    def prove(self, ent, why):
        if ent is None:
            return
        ent["proven"] = True
        if why not in ent["proof"]:
            ent["proof"] = (ent["proof"] + "; " if ent["proof"] else "") + why


def _jload(p):
    try:
        with open(p, encoding="utf-8-sig") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return None


def _read(p):
    try:
        with open(p, encoding="utf-8", errors="replace") as fh:
            return fh.read()
    except OSError:
        return ""


def _png_dims(p):
    try:
        with open(p, "rb") as fh:
            h = fh.read(24)
        if h[:8] == b"\x89PNG\r\n\x1a\n":
            return list(struct.unpack(">II", h[16:24]))
    except OSError:
        pass
    return None


def _r(v, n=1):
    try:
        return [round(float(x), n) for x in v]
    except (TypeError, ValueError):
        return None


# ---------------------------------------------------------------- Forge (third-party mod, read only)
B62 = "0123456789abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ"
PART_TOKENS = set("""head head1 arm arms forearm upperarm shoulder shoulderpad forearmpad thighpad thigh upperleg lowerleg leg
foot shin wrist neck torso chest back gib gibs hitbox chunk chunks corpse dismembered fxanim prop gear armorpiece
dmg dest vfx static pose tag bag shards hat cap mask_only hair hands hand glove gloves legs viewhands vm attach
skull reveal spawn stage trap mid front top lod cin
stomach knee elbow pelvis hip waist belt boot boots kneepad elbowpad le ri vest pouch holster backpack""".split())


def usable_body(name):
    """same rule as tools\\match_heroes_to_bo7_bodies.py: a whole character body, not a part"""
    if not (name.startswith("body_") or name.startswith("c_")):
        return False
    t = set(name.lower().split("_"))
    if t & PART_TOKENS:
        return False
    if name.startswith("c_") and not ({"body", "pl", "hero", "npc", "zombie", "zmb", "mp", "sp"} & t):
        return False
    return True


def _forge_dir():
    return os.path.join(_kronos(), "mods", "forge_tool", "lua")


def _section_tag(label, mapn):
    lab = label.lower()
    if lab.startswith("zombies"):
        return "zm_all" if mapn in ("", "all maps") else mapn
    if lab == "every mode":
        return "every_mode"
    if lab.startswith("endgame"):
        return "endgame" if mapn in ("", "all maps") else "endgame_" + mapn
    if lab.startswith("multiplayer"):
        return "mp"
    if lab.startswith("warzone"):
        return "warzone"
    return (mapn or lab).replace(" ", "_").replace(":", "")


def _add_forge_models(b):
    p = os.path.join(_forge_dir(), "zm_builder_models_post.lua")
    src = _read(p)
    if "pool=[==[" not in src:
        b.notes.append("forge model pool missing: " + p)
        return
    pool_txt = src.split("pool=[==[", 1)[1].split("]==]", 1)[0]
    pool = [l.strip() for l in pool_txt.splitlines() if l.strip()]
    where = collections.defaultdict(set)
    for m in re.finditer(r'\{"([^"]*)","([^"]*)",(\d+),"([0-9a-zA-Z]*)"', src):
        label, mapn, ids = m.group(1), m.group(2), m.group(4)
        tag = _section_tag(label, mapn)
        for i in range(0, len(ids) - 2, 3):
            try:
                n = B62.index(ids[i]) * 3844 + B62.index(ids[i + 1]) * 62 + B62.index(ids[i + 2])
            except ValueError:
                continue
            if n < len(pool):
                where[pool[n]].add(tag)
    for name in pool:
        maps = sorted(where.get(name, ()))
        zm = any(t.startswith("zm_") or t == "every_mode" for t in maps)
        tags = ["forge"] + (["loads_in_zombies"] if zm else [])
        kind = "body" if usable_body(name) else "prop"
        b.add(kind, name, "forge model pool", tags, maps=maps)


def _lua_block(src, start_pat):
    i = src.find(start_pat)
    if i < 0:
        return ""
    j = src.find("\n}\n", i)
    return src[i:j if j > 0 else len(src)]


def _add_forge_lists(b):
    src = _read(os.path.join(_forge_dir(), "zm_builder_post.lua"))
    if not src:
        b.notes.append("forge_tool zm_builder_post.lua missing")
        return
    # AI spawn types: local AISEC={ {"Section",{ {"label","id","tag"}, ... }}, ... }
    blk = _lua_block(src, "local AISEC={")
    sec = ""
    for line in blk.splitlines():
        m = re.match(r'^\s*\{"([^"]+)",\{\s*$', line)
        if m:
            sec = m.group(1)
            continue
        m = re.match(r'^\s*\{"([^"]*)","([^"]*)","([^"]*)"\}', line)
        if m and m.group(2):
            lab, ident, grp = m.groups()
            tags = ["forge", sec.lower()] + ([grp] if grp else []) + (["boss"] if sec == "Bosses" else [])
            b.add("ai", ident, "forge spawn list", tags, label=lab, extra={"spawn": "scr_gb_spawn " + ident})
    blk = _lua_block(src, "local VEHSEC={")
    sec = ""
    for line in blk.splitlines():
        m = re.match(r'^\s*\{"([^"]+)",\{\s*$', line)
        if m:
            sec = m.group(1)
            continue
        m = re.match(r'^\s*\{"([^"]*)","([^"]*)"\}', line)
        if m and m.group(2):
            b.add("vehicle", m.group(2), "forge vehicle list", ["forge", sec.lower()], label=m.group(1))
    for line in src.splitlines():
        if line.startswith("S.FXMODE=") or line.startswith("S.SNDMODE="):
            kind = "fx" if line.startswith("S.FXMODE=") else "sound"
            for part in re.finditer(r'(MP|ZM|OB)=\{(.*?)\}\}', line):
                mode = part.group(1).lower()
                for m in re.finditer(r'\{"([^"]*)","([^"]*)","([^"]*)"\}', part.group(2) + "}"):
                    name, script, mapn = m.groups()
                    if name in ("", "missing"):
                        continue
                    tags = ["forge", mode] + ([script] if script else [])
                    b.add(kind, name, "forge %s list" % kind, tags,
                          maps=[mapn] if mapn and mapn != "all" else [])
        elif line.startswith("S.BDFX=") or line.startswith("S.BDSND="):
            kind = "fx" if line.startswith("S.BDFX=") else "sound"
            for m in re.finditer(r'"([a-z0-9_]{6,})"', line):
                if m.group(1) != "none":
                    b.add(kind, m.group(1), "forge door/build list", ["forge", "build_mode"])
        elif line.startswith("S.PFXPRE="):
            for m in re.finditer(r'\{"([^"]*)","([^"]*)"\}', line):
                b.add("postfx", m.group(1), "forge post fx list", ["forge"], label=m.group(2))
        elif line.startswith("S.VISPRE="):
            for m in re.finditer(r'"([^"]+)"', line):
                b.add("vision", m.group(1), "forge vision list", ["forge"])


# ---------------------------------------------------------------- workbench data
def _add_props(b):
    d = os.path.join(_wb(), "data", "prop_match")
    allp = _jload(os.path.join(d, "bo7_props_all.json")) or {}
    for name, r in allp.items():
        kind = "body" if usable_body(name) else "prop"
        tags = ["graywolf_export", r.get("kind") or ""]
        zone = r.get("zone")
        ent = b.add(kind, name, "prop_match bo7_props_all", tags, size=_r(r.get("size")), lo=_r(r.get("lo")),
                    hi=_r(r.get("hi")), maps=[zone] if zone else [],
                    extra={"tris": r.get("tris"), "rgb": r.get("rgb"), "mats": r.get("mats")})
        for mt in r.get("mats") or []:
            b.add("material", mt, "prop_match bo7_props_all", ["graywolf_export"], maps=[zone] if zone else [],
                  extra={"on_model": name})
    for p in sorted(glob.glob(os.path.join(d, "bo7_catalog_*.json"))):
        c = _jload(p) or {}
        bmap = c.get("bo7map", "")
        for r in c.get("props", []):
            name = r.get("name")
            kind = "body" if usable_body(name or "") else "prop"
            tags = ["catalog", r.get("kind") or "", r.get("category") or ""] + list(r.get("themes") or [])
            b.add(kind, name, "prop_match catalog " + bmap, tags, size=_r(r.get("size")),
                  maps=[bmap] if bmap else [], extra={"tris": r.get("tris")})
            for mt in r.get("mats") or []:
                b.add("material", mt, "prop_match catalog " + bmap, ["catalog"], maps=[bmap] if bmap else [])
    for p in sorted(glob.glob(os.path.join(d, "bo3_catalog_*.json"))):
        c = _jload(p) or {}
        m3 = c.get("map", "")
        for name, r in (c.get("models") or {}).items():
            tags = ["bo3", m3, r.get("kind") or "", r.get("category") or ""]
            b.add("bo3_model", name, "prop_match bo3 catalog " + m3, tags, size=_r(r.get("size")),
                  lo=_r(r.get("lo")), hi=_r(r.get("hi")), maps=[m3],
                  extra={"tris": r.get("tris"), "placements": r.get("placements"), "rooms": r.get("rooms")})
        mats = c.get("materials") or {}
        for name, r in (mats.items() if isinstance(mats, dict) else []):
            r = r if isinstance(r, dict) else {}
            b.add("bo3_material", name, "prop_match bo3 catalog " + m3, ["bo3", m3, r.get("kind") or ""], maps=[m3])


def _add_bodies(b):
    hb = _jload(os.path.join(_wb(), "data", "hero_bodies.json")) or {}
    wearers = collections.defaultdict(list)
    cats = {}
    zm = {}
    for idx, r in hb.items():
        body = r.get("body")
        if body:
            wearers[body].append(r.get("name", idx))
            cats[body] = r.get("body_cat")
            zm[body] = r.get("zombies")
    for body, heroes in wearers.items():
        tags = ["hero_body", cats.get(body) or ""] + (["loads_in_zombies"] if zm.get(body) else [])
        b.add("body", body, "hero_bodies.json", tags,
              extra={"heroes": heroes[:40], "hero_count": len(heroes), "test": "set scr_gb_playas " + body})


def _add_weapons(b):
    w = _jload(os.path.join(_wb(), "data", "weapons_map.json")) or {}
    for g in w.get("guns", []):
        for stem in g.get("bo7_stems") or []:
            b.add("weapon", stem, "weapons_map.json", ["weapon", g.get("bo3_class") or "", g.get("group") or ""],
                  label=g.get("our_name") or "", extra={"bo3_id": g.get("bo3_id")})


def _add_vo(b):
    v = _jload(os.path.join(_wb(), "data", "bo7_vo_slots_real.json")) or {}
    for op in v.get("operators", []):
        o = op.get("op", "")
        sel = op.get("selectable_in_install")
        for ev_key, s in (op.get("events") or {}).items():
            ah = s.get("alias_hash")
            if not ah:
                continue
            ev = s.get("event") or ev_key
            tags = ["vo", o, s.get("group") or ""] + list(s.get("zones") or []) + (["selectable_op"] if sel else [])
            b.add("vo_alias", "hash_" + ah, "bo7_vo_slots_real.json", tags, label="%s %s" % (op.get("name", o), ev),
                  extra={"operator": o, "event": ev, "kronos_file": s.get("kronos_file"), "variants": s.get("variants")})


def _add_geo_probe(b):
    for p in sorted(glob.glob(os.path.join(_kronos(), "geo_port_probe", "*.json"))):
        c = _jload(p) or {}
        mapn = os.path.splitext(os.path.basename(p))[0]
        vals = c.get("values") or {}
        for k, v in vals.items():
            if not (isinstance(v, str) and len(k) > 1 and k[0] == "k" and k[1:].isdigit()):
                continue
            parts = v.split("|")
            name = parts[0]
            if not name:
                continue
            size = _r(parts[1].split()) if len(parts) > 1 else None
            blocks = len(parts) > 3 and parts[2] == "1"
            ent = b.add("brush", name, "geo probe " + mapn, ["geo_probe", mapn] + (["blocks_player"] if blocks else []),
                        size=size, maps=[mapn])
            b.prove(ent, "seen by the geo probe on " + mapn)


# ---------------------------------------------------------------- our files
def _image_dirs():
    k = _kronos()
    return [("blackwing_menu", os.path.join(k, "mods", "blackwing_menu", "images")),
            ("kronos_assets", os.path.join(k, "Assets", "Images"))]


def _add_our_files(b):
    seen = {}
    for src, root in _image_dirs():
        for dp, _, fns in os.walk(root):
            rel = os.path.relpath(dp, root)
            sub = [] if rel == "." else [s.lower().replace(" ", "_") for s in rel.split(os.sep)]
            for fn in fns:
                if not fn.lower().endswith(".png"):
                    continue
                path = os.path.join(dp, fn)
                name = fn[:-4]
                if ("image", name) in b.e and b.e[("image", name)].get("path") != path:
                    b.e[("image", name)].setdefault("extra", {}).setdefault("also_at", []).append(path)
                    continue
                pre = name.split("_")[0] if "_" in name else ""
                b.add("image", name, src, ["ours", src] + sub + ([pre] if pre else []), path=path, thumb=path,
                      dims=_png_dims(path), bytes=os.path.getsize(path))
    root = os.path.join(_kronos(), "Assets", "Audio")
    for dp, _, fns in os.walk(root):
        rel = os.path.relpath(dp, root)
        sub = [] if rel == "." else rel.split(os.sep)
        for fn in fns:
            stem, ext = os.path.splitext(fn)
            if ext.lower() not in (".ogg", ".wav", ".flac", ".mp3"):
                continue
            path = os.path.join(dp, fn)
            name = stem
            n = seen.get(stem, 0)
            seen[stem] = n + 1
            if n:
                name = "/".join(sub + [stem])  # same alias in two packs: keep both
            b.add("audio", name, "kronos_assets", ["ours"] + sub + [ext[1:].lower()], path=path,
                  bytes=os.path.getsize(path))


# ---------------------------------------------------------------- evidence
_WORD = re.compile(r"[A-Za-z0-9_]{4,}")


def _mod_text_files(include_foreign=False):
    k = _kronos()
    roots = []
    mods = os.path.join(k, "mods")
    try:
        for m in sorted(os.listdir(mods)):
            if include_foreign or m not in FOREIGN_MODS:
                roots.append(os.path.join(mods, m))
    except OSError:
        pass
    roots.append(os.path.join(k, "Assets", "Lua"))
    roots.append(os.path.join(k, "Assets", "Scripts"))
    out = []
    for r in roots:
        for dp, dns, fns in os.walk(r):
            dns[:] = [d for d in dns if d.lower() != "images"]
            for fn in fns:
                if fn.lower().endswith(TEXT_EXT):
                    out.append(os.path.join(dp, fn))
    return out


def _log_files():
    out = [os.path.join(_cod25(), "poi_reg.log")]
    out += sorted(glob.glob(os.path.join(P.logs(), "*.log"))) if P else []
    return [p for p in out if os.path.isfile(p)]


def _apply_evidence(b):
    mod_words = set()
    for p in _mod_text_files():
        mod_words.update(_WORD.findall(_read(p)))
    log_words = set()
    audio_loaded = set()   # Kronos prints "audio: hash_x -> x <bytes> ..." for every replacement file it loaded
    for p in _log_files():
        txt = _read(p)
        audio_loaded.update(re.findall(r"^audio: (\S+) ->", txt, re.M))
        log_words.update(_WORD.findall(txt))
    for (kind, name), ent in b.e.items():
        if name in mod_words:
            if "used_in_mod" not in ent["tags"]:
                ent["tags"].append("used_in_mod")
            if kind == "image":
                b.prove(ent, "used by our mod code (Kronos loads mod images)")
        if kind in ("audio", "vo_alias"):
            if name.rsplit("/", 1)[-1] in audio_loaded:
                b.prove(ent, "Kronos loaded a replacement file for it (game log 'audio:' line)")
        elif kind != "image" and name in log_words:
            b.prove(ent, "named in a BO7 game log")
    return len(mod_words), len(log_words)


# ================================================================================ public API
_cache = None
_by_name = None


def rebuild(progress=None):
    """re-read every source and write data\\assets\\index.json. Returns the summary dict."""
    t0 = time.time()
    b = _Builder()
    steps = [("Forge model pool", _add_forge_models), ("Forge spawn / FX / sound lists", _add_forge_lists),
             ("prop catalogs", _add_props), ("hero bodies", _add_bodies), ("weapons", _add_weapons),
             ("operator voice slots", _add_vo), ("geo probe", _add_geo_probe), ("our images + audio", _add_our_files)]
    for label, fn in steps:
        if progress:
            progress(label)
        try:
            fn(b)
        except Exception as ex:  # one bad source must not stop the index
            b.notes.append("%s failed: %r" % (label, ex))
    if progress:
        progress("evidence (mod code + game logs)")
    nmod, nlog = _apply_evidence(b)
    entries = sorted(b.e.values(), key=lambda e: (KIND_ORDER.get(e["kind"], 99), e["name"]))
    for e in entries:
        e["tags"] = [t for t in e["tags"] if t]
    counts = collections.Counter(e["kind"] for e in entries)
    proven = collections.Counter(e["kind"] for e in entries if e["proven"])
    summary = {"built": time.strftime("%Y-%m-%d %H:%M"), "seconds": round(time.time() - t0, 1),
               "total": len(entries), "counts": dict(counts), "proven": dict(proven), "notes": b.notes,
               "mod_words": nmod, "log_words": nlog}
    doc = {"about": "Blackwing asset index, made by tools\\asset_index.py (rebuild() or the Asset Browser's Rebuild "
                    "button). Do not edit by hand.", "version": VERSION, "summary": summary,
           "kinds": KIND_INFO, "entries": entries}
    out = index_path()
    os.makedirs(os.path.dirname(out), exist_ok=True)
    tmp = out + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(doc, fh, separators=(",", ":"))
    os.replace(tmp, out)
    _set(doc)
    return summary


def _set(doc):
    global _cache, _by_name
    _cache = doc
    _by_name = collections.defaultdict(list)
    for e in doc["entries"]:
        e["_hay"] = " ".join([e["name"].lower(), (e.get("label") or "").lower()] + [t.lower() for t in e["tags"]])
        _by_name[e["name"].lower()].append(e)


def load(refresh=False):
    """the index document (builds it the first time if it does not exist yet)"""
    if _cache is not None and not refresh:
        return _cache
    doc = _jload(index_path())
    if not doc or doc.get("version") != VERSION:
        rebuild()
        return _cache
    _set(doc)
    return _cache


def summary():
    return load()["summary"]


def kinds():
    """{kind: count} in display order"""
    c = collections.Counter(e["kind"] for e in load()["entries"])
    return collections.OrderedDict((k, c[k]) for k in sorted(c, key=lambda k: KIND_ORDER.get(k, 99)))


def kind_label(kind):
    return KIND_INFO.get(kind, kind)


def tags(kind=None, top=200):
    c = collections.Counter()
    for e in load()["entries"]:
        if kind is None or e["kind"] == kind:
            c.update(e["tags"])
    return c.most_common(top)


def _public(e):
    return {k: v for k, v in e.items() if not k.startswith("_")}


def search(kind=None, text="", tags=None, proven=None, limit=None):
    """entries matching ALL words of text (in name, label or tags) and ALL tags. kind = str or list.
    Best first: exact name, then name starts with the text, then proven, then name."""
    kinds_ok = None if not kind else ({kind} if isinstance(kind, str) else set(kind))
    words = [w for w in (text or "").lower().split() if w]
    want = [t.lower() for t in (tags or [])]
    q = (text or "").strip().lower()
    hits = []
    for e in load()["entries"]:
        if kinds_ok and e["kind"] not in kinds_ok:
            continue
        if proven is not None and bool(e["proven"]) != bool(proven):
            continue
        hay = e["_hay"]
        if any(w not in hay for w in words):
            continue
        if want:
            et = {t.lower() for t in e["tags"]}
            if any(t not in et for t in want):
                continue
        n = e["name"].lower()
        rank = 0 if n == q else (1 if q and n.startswith(q) else (2 if q and q in n else 3))
        hits.append((rank, 0 if e["proven"] else 1, n, e))
    hits.sort(key=lambda h: h[:3])
    if limit:
        hits = hits[:limit]
    return [_public(h[3]) for h in hits]


def get_all(name):
    load()
    return [_public(e) for e in _by_name.get((name or "").lower(), [])]


def get(name, kind=None):
    """one entry by exact name (case-insensitive); with several kinds, kind= picks one, else the first in KIND order"""
    al = get_all(name)
    if kind:
        al = [e for e in al if e["kind"] == kind]
    if not al:
        return None
    al.sort(key=lambda e: KIND_ORDER.get(e["kind"], 99))
    return al[0]


def thumbnail(entry_or_name):
    e = get(entry_or_name) if isinstance(entry_or_name, str) else entry_or_name
    p = e and e.get("thumb")
    return p if p and os.path.isfile(p) else None


def used_by(name, max_hits=300, include_foreign=False):
    """grep our mod (kronos\\mods\\* except Forge, Assets\\Lua, Assets\\Scripts) for the name, whole word.
    Returns [(file, line_no, line_text)]."""
    if not name:
        return []
    pat = re.compile(r"(?<![A-Za-z0-9_])" + re.escape(name) + r"(?![A-Za-z0-9_])", re.I)
    out = []
    for p in _mod_text_files(include_foreign):
        txt = _read(p)
        if name.lower() not in txt.lower():
            continue
        for i, line in enumerate(txt.splitlines(), 1):
            if pat.search(line):
                out.append((p, i, line.strip()[:240]))
                if len(out) >= max_hits:
                    return out
    return out


def _main(argv):
    if argv and argv[0] == "rebuild":
        s = rebuild(progress=lambda s: print("..", s))
        print(json.dumps(s, indent=1))
    elif argv and argv[0] == "search":
        kind = argv[1] if len(argv) > 1 and argv[1] != "-" else None
        for e in search(kind, " ".join(argv[2:]), limit=40):
            print("%-10s %-60s %s %s" % (e["kind"], e["name"], "PROVEN" if e["proven"] else "", e.get("size") or ""))
    else:
        for k, n in kinds().items():
            print("%-12s %6d  %s" % (k, n, kind_label(k)))
        print("usage: asset_index.py [rebuild | search <kind|-> <text>]")


if __name__ == "__main__":
    _main(sys.argv[1:])
