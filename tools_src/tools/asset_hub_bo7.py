r"""asset_hub_bo7.py - Asset Import Hub: the BO7 MODEL BROWSER (12-01).

BO7 cannot load new models, but our look-alikes place BO7's OWN models by name. This module indexes every BO7 xmodel
name we can already see, so agents and the owner stop picking from the few names they remember:

  sources (all read only)
    data\prop_match\bo7_props_all.json        GrayWolf exports: bounds, colour, Lab, materials, tris, .cast path, zone
    data\prop_match\bo7_catalog_<map>.json    per host map: models exported FROM that map's zone (= in its loaded assets)
    data\assets\index.json (asset_index.py)   Forge spawn pools per map + 'proven' evidence (geo probe / logs / mods)
    data\lookalike\*.json, data\prop_match\lookalike_*.json   names our look-alikes already use (validated)
    the owner's Greyhound / Cordycep BO7 export folder, when external_tools finds one (thumbnails only)
  per model: size (CoD units = inches), dominant colour + colour words (warm brown, orange, grey ...), tags
    (wall / floor / pipe / rock / machine / vehicle / light / door / crate / rail / hazard stripes ...),
    hosts: {map: "zone" | "forge" | "used"}; 'known spawnable on <map>' only when a zone export, a Forge pool, our
    look-alike data or asset_index proof says so.

Index (names + numbers only, fine to keep): data\asset_hub_bo7_index.json. Thumbnails are rendered from the exported
mesh (.cast via import_sources + model_viewer_core) into D:\zm_bo7_staging\asset_library\_bo7_thumbs (LOCAL ONLY:
exported BO7 meshes / textures / renders are never published; publish_safety blocks the folder).

'Use in look-alike' adds a name to a look-alike profile (data\lookalike\<profile>.json) under an edit_lock.

CLI: py -3.12 tools\asset_hub_bo7.py build | search "<text>" [--colour "warm brown"] [--min 50] [--max 400]
                                            [--host zm_sat_mantis] [--spawnable]
     py -3.12 tools\asset_hub_bo7.py thumb <name> | use <profile.json> <name> --role palette|wall|rail|floor
"""
import argparse
import colorsys
import datetime
import glob
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
if HERE not in sys.path:
    sys.path.insert(0, HERE)

DATA = os.path.join(ROOT, "data")
INDEX_FILE = os.path.join(DATA, "asset_hub_bo7_index.json")
PM = os.path.join(DATA, "prop_match")
LOOK_DIR = os.path.join(DATA, "lookalike")
THUMB_DIR = os.environ.get("BW_BO7_THUMBS") or r"D:\zm_bo7_staging\asset_library\_bo7_thumbs"
LOCK_OWNER = "claude-asset-hub"

TAG_WORDS = {
    "wall": ("wall", "panel", "fence", "partition", "corrugated", "sheet", "facade", "brick", "siding", "barrier"),
    "floor": ("floor", "tile", "plate", "grate", "deck", "slab", "rug", "carpet", "mat_", "ground"),
    "pipe": ("pipe", "duct", "tube", "conduit", "vent", "hose", "valve"),
    "rock": ("rock", "boulder", "stone", "cliff", "rubble", "debris", "chunk", "lava"),
    "machine": ("machine", "generator", "engine", "pump", "console", "terminal", "computer", "electronics", "server",
                "turbine", "tank", "boiler", "transformer", "panel_electric", "control"),
    "vehicle": ("veh", "car", "truck", "tank_", "heli", "boat", "ship", "plane", "jeep", "van", "bus", "apc"),
    "light": ("light", "lamp", "lantern", "bulb", "fixture", "spotlight", "flood", "neon", "glow"),
    "door": ("door", "gate", "hatch", "shutter", "roller"),
    "crate": ("crate", "box", "container", "barrel", "drum", "case", "pallet", "sack", "bag"),
    "rail": ("rail", "railing", "guard", "handrail", "banister", "barricade", "bollard"),
    "stairs": ("stair", "step", "ladder", "ramp"),
    "metal": ("metal", "steel", "iron", "corrugated", "girder", "beam", "truss", "scaffold"),
    "wood": ("wood", "plank", "log", "timber", "crate_wood", "board"),
    "concrete": ("concrete", "cement", "jersey", "cinder", "block"),
    "furniture": ("table", "chair", "desk", "shelf", "cabinet", "bed", "couch", "sofa", "locker", "bench"),
    "plant": ("tree", "bush", "plant", "grass", "foliage", "fern", "shrub", "hedge", "vine"),
    "hazard stripes": ("hazard", "stripe", "caution", "warning", "chevron"),
}


def colour_words(rgb):
    """dominant colour -> words a person would search for"""
    if not rgb:
        return []
    r, g, b = [max(0, min(255, int(x))) / 255.0 for x in rgb[:3]]
    h, s, v = colorsys.rgb_to_hsv(r, g, b)
    h *= 360
    out = []
    if v < 0.16:
        return ["black", "dark"]
    if s < 0.13:
        out.append("white" if v > 0.85 else "light grey" if v > 0.6 else "grey" if v > 0.33 else "dark grey")
        out.append("grey")
        return list(dict.fromkeys(out))
    if h < 12 or h >= 340:
        out.append("red" if v > 0.35 else "dark red")
    elif h < 48:
        if v < 0.55 or s < 0.4:
            out += ["warm brown", "brown"]
        else:
            out.append("orange")
        if s < 0.35 and v > 0.5:
            out += ["tan", "beige"]
        out.append("warm")
    elif h < 70:
        out.append("yellow" if v > 0.55 and s > 0.4 else "olive")
        out.append("warm")
    elif h < 165:
        out.append("green")
    elif h < 200:
        out.append("teal")
    elif h < 255:
        out.append("blue")
        out.append("cool")
    else:
        out.append("purple")
    if v < 0.35:
        out.append("dark")
    return list(dict.fromkeys(out))


def tags_for(name, mats=(), kind="", category="", themes=()):
    low = (" ".join([name] + list(mats or []) + [kind or "", category or ""] + list(themes or []))).lower()
    tags = [t for t, words in TAG_WORDS.items() if any(w in low for w in words)]
    for extra in (kind, category):
        if extra and extra not in ("other", "misc") and extra not in tags:
            tags.append(extra)
    return tags


def _jload(p, default=None):
    try:
        with open(p, encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return default


def _used_names(known):
    """names our look-alike data already uses -> {name: [files]}"""
    used = {}
    files = glob.glob(os.path.join(LOOK_DIR, "*.json")) + glob.glob(os.path.join(PM, "lookalike_*.json"))
    rx = re.compile(r'"([a-z0-9_]{4,120})"')
    for f in files:
        try:
            if os.path.getsize(f) > 30 << 20:
                continue
            txt = open(f, encoding="utf-8", errors="replace").read()
        except OSError:
            continue
        for m in set(rx.findall(txt)):
            if m in known:
                used.setdefault(m, []).append(os.path.basename(f))
    return used


def build_index(index_file=None, log=print):
    rows = {}

    def row(name):
        return rows.setdefault(name, {"name": name, "size": None, "rgb": None, "tris": None, "mats": [], "kind": "",
                                      "category": "", "themes": [], "hosts": {}, "cast": None, "proof": ""})
    allp = _jload(os.path.join(PM, "bo7_props_all.json"), {}) or {}
    for n, d in allp.items():
        r = row(n)
        r.update(size=d.get("size"), rgb=d.get("rgb"), tris=d.get("tris"), mats=d.get("mats") or [],
                 kind=d.get("kind") or "", cast=d.get("cast"), lab=d.get("lab"))
        if d.get("zone"):
            r["hosts"][d["zone"]] = "zone"
    for f in sorted(glob.glob(os.path.join(PM, "bo7_catalog_*.json"))):
        c = _jload(f, {}) or {}
        host = c.get("bo7map") or os.path.basename(f)[len("bo7_catalog_"):-5]
        for p in c.get("props") or []:
            r = row(p["name"])
            r["size"] = r["size"] or p.get("size")
            r["rgb"] = r["rgb"] or p.get("rgb")
            r["tris"] = r["tris"] or p.get("tris")
            r["kind"] = r["kind"] or p.get("kind") or ""
            r["category"] = p.get("category") or r["category"]
            r["themes"] = sorted(set(r["themes"]) | set(p.get("themes") or []))
            r["mats"] = r["mats"] or p.get("mats") or []
            r["hosts"][host] = "zone"
    n_forge = 0
    try:
        import asset_index as AI
        for e in AI.load().get("entries", []) if isinstance(AI.load(), dict) else []:
            if e.get("kind") != "prop":
                continue
            r = row(e["name"])
            for m in e.get("maps") or []:
                r["hosts"].setdefault(m, "forge")
            if e.get("size") and not r["size"]:
                r["size"] = e["size"]
            if e.get("proven"):
                r["proof"] = e.get("proof") or "asset_index proven"
            n_forge += 1
    except Exception as ex:  # noqa: BLE001 - the index file is read directly below
        log("asset_index not used (%s), reading data\\assets\\index.json" % ex)
        d = _jload(os.path.join(DATA, "assets", "index.json"), {}) or {}
        for e in d.get("entries", []):
            if e.get("kind") != "prop":
                continue
            r = row(e["name"])
            for m in e.get("maps") or []:
                r["hosts"].setdefault(m, "forge")
            if e.get("proven"):
                r["proof"] = e.get("proof") or "asset_index proven"
            n_forge += 1
    used = _used_names(set(rows))
    for n, files in used.items():
        rows[n]["used_by"] = sorted(set(files))[:6]
    for r in rows.values():
        r["colour"] = colour_words(r["rgb"])
        r["tags"] = tags_for(r["name"], r["mats"], r["kind"], r["category"], r["themes"])
        sz = r["size"] or []
        r["max_dim"] = round(max(sz), 1) if sz else None
        r["height"] = round(sz[2], 1) if len(sz) > 2 else None
        r["spawnable_on"] = sorted(m for m, how in r["hosts"].items() if how in ("zone", "forge"))
        r["known_spawnable"] = bool(r.get("used_by") or r["proof"])
    d = {"_about": "BO7 model NAMES we can see (no meshes / textures): size in CoD units (inches), colour, tags, "
                   "hosts {map: zone (exported from that map's loaded assets) | forge (Forge spawn pool)}; "
                   "known_spawnable = used by our look-alikes or proven in game. Built by tools/asset_hub_bo7.py.",
         "made": datetime.datetime.now().strftime("%Y-%m-%d %H:%M"), "count": len(rows),
         "with_size": sum(1 for r in rows.values() if r["size"]), "forge_rows": n_forge,
         "used_by_lookalike": len(used), "models": sorted(rows.values(), key=lambda r: r["name"])}
    p = index_file or INDEX_FILE
    with open(p + ".tmp", "w", encoding="utf-8") as fh:
        json.dump(d, fh, separators=(",", ":"))
    os.replace(p + ".tmp", p)
    log("BO7 model index: %d names (%d with size, %d used by look-alikes) -> %s" % (
        d["count"], d["with_size"], d["used_by_lookalike"], p))
    return d


_CACHE = {}


def load_index(index_file=None, rebuild=False):
    p = index_file or INDEX_FILE
    if rebuild or not os.path.isfile(p):
        return build_index(p, log=lambda *_a: None)
    k = (p, os.path.getmtime(p))
    if k not in _CACHE:
        _CACHE.clear()
        _CACHE[k] = _jload(p, {"models": []})
    return _CACHE[k]


def search(text="", colour="", min_size=None, max_size=None, host="", spawnable=False, tag="", limit=500,
           index=None):
    """text: every word must be in the name or tags. colour: a colour word ('warm brown', 'orange', 'grey').
    min/max_size: on the largest dimension (inches). host: a map name. spawnable: only names with any host proof."""
    d = index or load_index()
    words = [w for w in (text or "").lower().split() if w]
    col = (colour or "").strip().lower()
    out = []
    for r in d.get("models", []):
        hay = r["name"] + " " + " ".join(r.get("tags", [])) + " " + " ".join(r.get("colour", []))
        if words and not all(w in hay for w in words):
            continue
        if col and col not in r.get("colour", []):
            continue
        if tag and tag not in r.get("tags", []):
            continue
        md = r.get("max_dim")
        if min_size is not None and (md is None or md < min_size):
            continue
        if max_size is not None and (md is None or md > max_size):
            continue
        if host and host not in r.get("hosts", {}):
            continue
        if spawnable and not (r.get("spawnable_on") or r.get("known_spawnable")):
            continue
        out.append(r)
    # names with real proof and a size first
    out.sort(key=lambda r: (not r.get("known_spawnable"), not r.get("size"), r["name"]))
    return out[:limit] if limit else out


def get(name, index=None):
    for r in (index or load_index()).get("models", []):
        if r["name"] == name:
            return r
    return None


def describe(r):
    sz = r.get("size")
    hosts = ", ".join("%s (%s)" % (m, how) for m, how in sorted(r.get("hosts", {}).items())[:8]) or "no host proof"
    lines = [r["name"],
             "size: %s in (W x D x H)" % (" x ".join("%.0f" % x for x in sz) if sz else "unknown"),
             "colour: %s %s" % (", ".join(r.get("colour") or ["?"]), tuple(r["rgb"]) if r.get("rgb") else ""),
             "tags: %s" % (", ".join(r.get("tags") or []) or "-"),
             "tris: %s" % (r.get("tris") or "?"),
             "hosts: %s" % hosts]
    if r.get("known_spawnable"):
        lines.append("KNOWN SPAWNABLE: %s" % (("used by " + ", ".join(r.get("used_by") or [])) if r.get("used_by")
                                               else r.get("proof")))
    elif r.get("spawnable_on"):
        lines.append("in the loaded assets of: %s (spawns there only)" % ", ".join(r["spawnable_on"][:6]))
    return "\n".join(lines)


# ------------------------------------------------------------------------------------------------ thumbnails
def thumbnail(name, size=192, index=None, thumb_dir=None):
    """-> PNG path (cached) or None. Rendered from the exported .cast (geometry) in the model's dominant colour."""
    thumb_dir = thumb_dir or THUMB_DIR
    p = os.path.join(thumb_dir, re.sub(r"[^A-Za-z0-9_]+", "_", name) + ".png")
    if os.path.isfile(p):
        return p
    r = get(name, index)
    if not r or not r.get("cast") or not os.path.isfile(r["cast"]):
        return None
    try:
        import numpy as np
        import import_sources as IS
        import model_viewer_core as MVC
        meshes, _up = IS.read_cast(r["cast"], log=lambda *_a: None)
        m = MVC.Model("obj", os.path.dirname(r["cast"]), name)
        surfs = []
        for ms in meshes:
            if ms.f:
                surfs.append(MVC.Surface("c", np.array(ms.v) / 2.54, None, np.array(ms.f)))   # cast = cm
        if not surfs:
            return None
        m.lods = [surfs]
        rgb = r.get("rgb") or [150, 150, 150]
        from PIL import Image
        m.materials = {"c": {"image": Image.new("RGB", (4, 4), tuple(int(x) for x in rgb[:3]))}}
        for s in surfs:
            s.has_uv = True
        cam = MVC.Camera()
        cam.frame(m.bounds())
        img, _n = MVC.render(MVC.Scene(m), cam, size, size)
        os.makedirs(thumb_dir, exist_ok=True)
        img.save(p)
        return p
    except Exception:  # noqa: BLE001 - a thumbnail is optional
        return None


# ------------------------------------------------------------------------------------------------ look-alike profile
ROLES = ("palette", "wall", "rail", "floor")


def use_in_lookalike(profile_path, name, role="palette", note="", owner=LOCK_OWNER, index=None):
    """Write a BO7 model name into a look-alike profile under an edit_lock.
    wall  -> walls.models     rail -> walls.rail_models     floor -> floor.model (replaces)
    palette -> hub_palette [{model, size, rgb, tags, added, note}] (a pick list for whoever tunes the profile)"""
    import edit_lock as EL
    if role not in ROLES:
        raise ValueError("role must be one of %s" % ", ".join(ROLES))
    if not EL.acquire(profile_path, owner, ttl=300, wait=10, note="Asset Hub: use %s as %s" % (name, role)):
        info = EL.who_has(profile_path) or {}
        raise RuntimeError("%s is locked by %s - try again later" % (os.path.basename(profile_path), info.get("owner")))
    try:
        prof = _jload(profile_path, None)
        if prof is None:
            prof = {"about": "look profile started by the Asset Hub BO7 model browser"} \
                if not os.path.exists(profile_path) else None
        if prof is None:
            raise RuntimeError("%s is not valid JSON - not touched" % profile_path)
        r = get(name, index) or {"name": name}
        if role == "wall":
            lst = prof.setdefault("walls", {}).setdefault("models", [])
            if name not in lst:
                lst.append(name)
        elif role == "rail":
            lst = prof.setdefault("walls", {}).setdefault("rail_models", [])
            if name not in lst:
                lst.append(name)
        elif role == "floor":
            prof.setdefault("floor", {})["model"] = name
        else:
            pal = prof.setdefault("hub_palette", [])
            if not any(p.get("model") == name for p in pal):
                pal.append({"model": name, "size": r.get("size"), "rgb": r.get("rgb"), "tags": r.get("tags"),
                            "hosts": sorted(r.get("hosts", {}))[:6], "added": datetime.date.today().isoformat(),
                            "note": note or "picked in the Asset Hub BO7 model browser"})
        tmp = profile_path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(prof, fh, indent=1)
        os.replace(tmp, profile_path)
        return prof
    finally:
        EL.release(profile_path, owner)


def profiles():
    return sorted(p for p in glob.glob(os.path.join(LOOK_DIR, "*_profile.json")))


def main(argv=None):
    ap = argparse.ArgumentParser(description="BO7 model browser (names only)")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("build")
    s = sub.add_parser("search")
    s.add_argument("text", nargs="?", default="")
    s.add_argument("--colour", default="")
    s.add_argument("--tag", default="")
    s.add_argument("--min", type=float)
    s.add_argument("--max", type=float)
    s.add_argument("--host", default="")
    s.add_argument("--spawnable", action="store_true")
    s.add_argument("--limit", type=int, default=40)
    t = sub.add_parser("thumb")
    t.add_argument("name")
    u = sub.add_parser("use")
    u.add_argument("profile")
    u.add_argument("name")
    u.add_argument("--role", default="palette", choices=ROLES)
    a = ap.parse_args(argv)
    if a.cmd == "build":
        build_index()
    elif a.cmd == "search":
        for r in search(a.text, a.colour, a.min, a.max, a.host, a.spawnable, a.tag, a.limit):
            print("%-55s %-18s %-26s %s" % (r["name"], "x".join("%.0f" % x for x in r["size"]) if r.get("size") else "?",
                                            ",".join(r.get("colour", [])[:2]), ",".join(r.get("spawnable_on", [])[:3])))
    elif a.cmd == "thumb":
        print(thumbnail(a.name) or "no exported mesh for %s" % a.name)
    else:
        use_in_lookalike(a.profile, a.name, a.role)
        print("added %s as %s to %s" % (a.name, a.role, a.profile))
    return 0


if __name__ == "__main__":
    sys.exit(main())
