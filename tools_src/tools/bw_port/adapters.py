"""The thin part: find the files of one export and read them. Both adapters give the same raw data, everything else is shared.

raw = {kind, adapter, game, name, display, known (unit and axes are Call of Duty's), files [(role, path)], parts [(part, {bones, meshes})],
       pictures {material: slots}, colours {material: rgb}, clips [clip], sounds {name: file}, stats {}, preset {}, skin {}, licence, flags []}

A preset is a small JSON beside the model (<model>.preset.json) or given by hand; every field may be left out:
  weapon:   {"name", "display", "archetype", "view", "world", "stats": {"damage", "rpm", "clip", "reserve", "reload_s", "pellets"}, "forward": [1,0,0],
             "clips": {"fire": "Shoot"}, "sounds": {"fire": "bang.wav"}, "licence", "called": its name in the game it comes from}
  operator: {"name", "display", "faction": "LIGHT|DARK", "role", "voice", "head", "gear": [], "id", "variant", "camo", "lego": true, "clips", "licence"}"""
import json
import os
import re

import cross_porter_core as XPC
import import_sources as IS

from . import PortError
from . import assets as A
from . import model as M

MODELS = (".cast", ".semodel", ".xmodel_export", ".glb", ".gltf", ".fbx", ".obj")
COD = (".cast", ".semodel", ".xmodel_export")
FIELDS = ("name", "display", "called", "archetype", "view", "world", "faction", "role", "voice", "head", "variant", "camo", "units", "licence")
SOUNDS = (".wav", ".flac", ".mp3", ".ogg")
HEAD = r"head|hair|face|helmet|hat|mask|beard|eye"
GEAR = r"gear|backpack|pack|vest|pouch|belt|holster|strap|cape|armou?r|rig"


def _preset(path, given, more=None):
    p = _read_preset(path, given)
    p["_hand"] = set(p) if given else set()                      # what a person gave; the rest came with the files
    for k in more or ():                                         # --set field=value, one of the preset's own fields
        a, eq, v = k.partition("=")
        if not eq or a not in FIELDS:
            raise PortError("--set takes one of: %s (field=value), not %r" % (", ".join(FIELDS), k))
        p[a] = v
        p["_hand"].add(a)
    return p


def _named(preset, field, folder, name, kinds=None):
    """a file the preset names. One that came with the model may only name files of its own export: the folder of the model and the one above it"""
    p = os.path.normpath(os.path.join(folder, name)) if field in preset["_hand"] else M.inside(os.path.dirname(folder), folder, name)
    if p is None:
        raise PortError("the preset beside the model names a file outside its export: %s. If you trust it, give the preset with --preset" % name)
    if kinds and not p.lower().endswith(kinds):
        raise PortError("the preset field %s takes a file of these kinds: %s, not %s" % (field, ", ".join(kinds), name))
    return p


def _read_preset(path, given):
    if isinstance(given, dict):
        return dict(given)
    stem = os.path.splitext(path)[0]
    for p in (given, stem + ".preset.json", os.path.join(os.path.dirname(path), "preset.json")):
        if p and os.path.isfile(p):
            with open(p, encoding="utf-8-sig") as f:
                return dict(json.load(f), _file=p)
    if given:
        raise PortError("the preset is not there: %s" % given)
    return {}


def _lod(n):
    return re.sub(r"_lod\d+$", "", os.path.splitext(os.path.basename(n))[0].lower())


def _raw(kind, adapter, game, name, preset, **k):
    r = {"kind": kind, "adapter": adapter, "game": game, "name": A.C.asset_name(preset.get("name") or name), "display": preset.get("display") or preset.get("name") or (A.title(preset["called"]) if preset.get("called") else name), "known": False, "files": [], "parts": [],
         "pictures": {}, "colours": {}, "clips": [], "sounds": {}, "stats": {}, "preset": preset, "licence": preset.get("licence") or "unknown: ask the maker before you share it", "flags": []}
    r.update(k)
    if preset.get("_file"):
        r["files"].append(("preset", preset["_file"]))
    return r


def _stats(raw, path):
    p = raw["preset"]
    has = bool(path)
    s = XPC.read_stats(path) if path else {}
    if path:
        raw["files"].append(("stats", path))
    s.update(p.get("stats") or {})
    s["_has_class"] = bool(p.get("archetype") or (has and s.get("class")))
    raw["stats"] = s


def _sounds(raw, folder):
    for e, f in (raw["preset"].get("sounds") or {}).items():
        q = _named(raw["preset"], "sounds", folder, f, SOUNDS)
        if not os.path.isfile(q):
            raise PortError("the preset names a sound that is not there: %s" % q)
        raw["sounds"]["%s.%s" % (e, os.path.basename(f))] = q


def is_cod(path):
    if os.path.isdir(path):
        return any(f.lower().endswith(COD) for _d, _s, fs in os.walk(path) for f in fs)
    return path.lower().endswith(COD)


# --------------------------------------------------------------------------------------------- Call of Duty: Greyhound, GrayWolf, acts
def cod(kind, path, work, preset=None, game="auto", anims=None, sounds=None, stats=None, more=None, log=print):
    """a .cast, .semodel or .xmodel_export, or the folder of one model. Finds the pictures, the world model or head, and the clips by the names Call of Duty uses"""
    if os.path.isdir(path):
        fs = sorted((os.path.join(d, f) for d, _s, x in os.walk(path) for f in x if f.lower().endswith(COD)), key=lambda p: (not p.lower().endswith(".cast"), "lod" in p.lower() and not re.search("lod0", p, re.I), p))
        first = {"weapon": r"^(viewmodel|vm)_|_vm$", "operator": r"body|fullbody"}[kind]
        path = next((p for p in fs if re.search(first, _lod(p))), fs[0] if fs else None)
        if path is None:
            raise PortError("no .cast, .semodel or .xmodel_export in this folder")
    path = os.path.abspath(path)
    preset, stem, folder = _preset(path, preset, more), _lod(path), os.path.dirname(path)
    home = os.path.dirname(folder) if _lod(folder) == stem else folder       # GrayWolf: models/<name>/<name>_LOD0.cast; Greyhound: the same
    base = re.sub(r"^(viewmodel|vm|weapon|wm|worldmodel|mp_body|sp_body|mp_fullbody|body|fullbody|c)_", "", stem)
    twin = os.path.splitext(path)[0] + ".glb"
    export = kind == "weapon" and os.path.isfile(twin) and os.path.isfile(os.path.join(M.export_root(folder), "export_report.json"))
    raw = _raw(kind, "cod", game if game != "auto" else _game(path), os.path.splitext(os.path.basename(path))[0] if export else base if kind == "weapon" else stem, preset, known=True)
    index = {}

    def beside(names):
        """another model of the same export, in its own folder or in this one"""
        for n in names:
            for d in (os.path.join(home, n), folder, home):
                for e in ("_LOD0.cast", "_LOD0.semodel", "_LOD0.xmodel_export", ".cast", ".semodel", ".xmodel_export"):
                    if os.path.isfile(os.path.join(d, n + e)):
                        return os.path.join(d, n + e)

    def add(part, p):
        d = M.read(p, work, log)
        raw["parts"].append((part, {k: d[k] for k in ("bones", "meshes")}))
        raw["files"].append((part, p))
        q = os.path.dirname(p)
        own = _own_gun(q, d, work)
        if export and os.path.isfile(os.path.splitext(p)[0] + ".glb"):      # the export's own list of pictures, read with the .glb beside it
            g = M.read(os.path.splitext(p)[0] + ".glb", work, log)
            raw["flags"] += [f for f in g["flags"] if f["code"].startswith("picture")]
            for m, r in g["materials"].items():
                own[m] = A.pbr_pictures(m, r, os.path.join(work, "_slots"))
                raw["colours"][m] = r["colour"][:3]
        if q not in index:
            index[q] = IS.ghosts_folder(q)
        for m in {m["m"] for m in d["meshes"] if m["m"]}:
            raw["pictures"].setdefault(m, own.get(m) or IS.ghosts_pictures(m, index[q]))
    given = lambda k, kinds=COD: _named(preset, k, folder, preset[k], kinds) if preset.get(k) else None
    if kind == "weapon":
        view = given("view") or (path if export or not re.match(r"(weapon|wm|worldmodel)_", stem) else beside(["viewmodel_" + base, "vm_" + base]))
        world = given("world") or (path if view != path else beside(["weapon_" + base, "wm_" + base, "worldmodel_" + base]))
        for part, p in (("viewmodel", view), ("worldmodel", world)):
            if p:
                add(part, p)
        stems = [_lod(view or path), base]
    else:
        add("body", path)
        head = given("head") or (None if "fullbody" in stem else beside(["head_" + base, "mp_head_" + base, "head_" + stem]))
        if head:
            add("head", head)
        for g in preset.get("gear") or []:
            add("gear", _named(preset, "gear", folder, g, COD))
        stems = [stem, base]
    for d in [anims] if anims else [os.path.join(folder, "anims"), os.path.join(home, "anims"), os.path.join(os.path.dirname(home), "anims"), folder]:
        files = {}
        if os.path.isdir(d):
            for f in sorted(os.listdir(d)):
                n, e = os.path.splitext(f.lower())
                if e in (".seanim", ".cast") and (export or any(n.startswith(s + "_") for s in stems)) and _lod(f) != _lod(path):
                    files.setdefault(n, os.path.join(d, f))
        if export and files:                                     # every clip here is this gun's, also those for things that can be put on it
            s = A.gun_stem(files)
            if s is not None:
                words = {w for v in A.WORDS["weapon"].values() for w in v}
                asked = {A.plain(v) for v in (preset.get("clips") or {}).values()}
                stems, files = [s], {n: f for n, f in files.items() if n in asked or s and n.startswith(s + "_") and n[len(s) + 1:] in words}
            # no stem can be read out of the clips: the model's own stems stay, and every clip here stays a candidate
        if files:
            raw["clips"] = _cod_clips(kind, files, stems, preset, raw)
            break
    _stats(raw, stats or given("stats_file", None))
    if sounds:
        raw["sounds"] = {os.path.relpath(os.path.join(d, f), sounds): os.path.join(d, f) for d, _s, fs in os.walk(sounds) for f in fs if f.lower().endswith(SOUNDS)}
    _sounds(raw, folder)
    raw["licence"] = preset.get("licence") or "game asset, for this PC only"
    return raw


def _own_gun(folder, d, work):
    """a gun this project converted before (gun.json + materials.json beside the model): its lengths are inches already, and its pictures stand in the
    list. -> {material: slots}"""
    try:
        with open(os.path.join(folder, "gun.json"), encoding="utf-8-sig") as f:
            if json.load(f).get("format") != "blackwing_own_weapon/1":
                return {}
        with open(os.path.join(folder, "materials.json"), encoding="utf-8-sig") as f:
            rows = json.load(f)["materials"]
    except (OSError, ValueError, KeyError, AttributeError):
        return {}
    M.change(d, None, M.CM)
    out = {}
    for r in rows:
        if r["name"] in {m["m"] for m in d["meshes"]}:
            f = {k: M.inside(folder, folder, r[k]["path"]) for k in ("albedo", "normal", "roughness", "occlusion") if (r.get(k) or {}).get("path")}
            f = {k: p for k, p in f.items() if p and os.path.isfile(p)}
            out[r["name"]] = A.pbr_pictures(r["name"], {"albedo": f.get("albedo"), "colour": [1, 1, 1, 1], "normal": f.get("normal"), "roughness": None, "occlusion": f.get("occlusion"),
                                                        ("gloss" if r["roughness"].get("invert") else "rough") if "roughness" in f else "_": f.get("roughness")}, os.path.join(work, "_slots"))
    return out


def _game(path):
    s = path.replace(os.sep, "/").lower()
    return next((g for g, rx in (("iw6", r"ghosts|iw6"), ("t7", r"bo3|/t7|black_ops_3"), ("t6", r"bo2|/t6"), ("t5", r"bo1|/t5"), ("sat", r"bo7|/sat")) if re.search(rx, s)), "Call of Duty")


def _cod_clips(kind, files, stems, preset, raw):
    from bw_asset_readers import read_anim
    got, out, rest = [], [], {b[0]: (b[3], b[4]) for _w, p in reversed(raw["parts"]) for b in p["bones"]}
    for slot, n in {**A.choose(kind, files, stems), **{k: A.plain(v) for k, v in (preset.get("clips") or {}).items()}}.items():
        if n not in files:
            raise PortError("the preset names a clip that is not there: %s" % n)
        a = read_anim(files[n])
        raw["files"].append(("clip:" + slot, files[n]))
        got.append({"slot": slot, "name": n, "fps": a["fps"], "source_fps": a["fps"], "frames": a["frames"], "tracks": {b.lower(): t for b, t in a["tracks"].items()}, "notes": a.get("notes") or [],
                    "modifiers": {b.lower(): v for b, v in (a.get("modifiers") or {}).items()}, "anim_type": a.get("anim_type") or 0,
                               "modes": {b.lower(): m for b, m in (a.get("modes") or {}).items()}})
    parts = A.from_rest(got, rest) if kind == "weapon" else ()
    if parts:
        raw["flags"].append(M.flag("clip_parts_from_rest", raw["name"], "%s: the clips call their places absolute, but count them from the rest place" % ", ".join(sorted(parts)[:6])))
    for c in got:
        out.append(A.absolute(c, rest, raw["flags"], raw["name"]))
    return out


# --------------------------------------------------------------------------------------------- Unreal, Unity, Source, Blender, LEGO, ...
def generic(kind, path, work, preset=None, game="auto", anims=None, sounds=None, stats=None, more=None, log=print):
    """one .glb / .gltf / .fbx / .obj with everything inside, or a folder of them; the preset says what the file can not"""
    if os.path.isdir(path):
        fs = [os.path.join(d, f) for d, _s, x in os.walk(path) for f in x if f.lower().endswith(MODELS)]
        if not fs:
            raise PortError("no model (%s) in this folder" % ", ".join(MODELS))
        path = max(fs, key=os.path.getsize)
    path = os.path.abspath(path)
    preset, folder = _preset(path, preset, more), os.path.dirname(path)
    raw = _raw(kind, "generic", game if game != "auto" else preset.get("game") or "other", os.path.splitext(os.path.basename(path))[0], preset)
    view, looks = _named(preset, "view", folder, preset["view"], MODELS) if preset.get("view") else path, {}

    def add(part, p):
        d = M.read(p, work, log)
        raw["files"].append((part, p))
        raw["flags"] += d["flags"]
        new = {}
        for n, m in d["materials"].items():
            look = json.dumps({k: A.sha(v) if isinstance(v, str) and os.path.isfile(v) else v for k, v in m.items()}, sort_keys=True)
            k, i = n, 1
            while looks.setdefault(k, look) != look:                 # "Material" of the head is not "Material" of the body
                i += 1
                k = "%s_%s%s" % (n, part, "" if i == 2 else i)
            new[n] = k
            if k not in raw["pictures"]:
                raw["pictures"][k] = A.pbr_pictures(k, m, os.path.join(work, "_slots"))
                raw["colours"][k] = m["colour"][:3]
        for q in d["meshes"]:
            q["m"] = new.get(q["m"], q["m"])
        return d
    if kind == "weapon":
        d = add("viewmodel", view)
        raw["parts"].append(("viewmodel", {k: d[k] for k in ("bones", "meshes")}))
        if preset.get("world"):
            w = add("worldmodel", _named(preset, "world", folder, preset["world"], MODELS))
            raw["parts"].append(("worldmodel", {k: w[k] for k in ("bones", "meshes")}))
    else:
        d = add("body", view)
        rest, sort = [], {"head": [], "gear": []}
        if any(m.get("held") for m in d["meshes"]):              # helpers like the shapes Blender draws for bones hang on nothing
            stray = [m for m in d["meshes"] if not m["held"]]
            d["meshes"] = [m for m in d["meshes"] if m["held"] or m["m"] != "no_material"]
            for m in stray:
                raw["flags"].append(M.flag("stray_mesh", m["name"], "not on the skeleton" + (" and without a material: left out" if m["m"] == "no_material" else ": it will not move with the body"), "review"))
        for m in d["meshes"]:                                    # one file, told apart by the names of its meshes and materials
            k = next((k for k, rx in (("head", HEAD), ("gear", GEAR)) if re.search(r"(^|[^a-z])(%s)" % rx, A.plain(m["name"]).replace("_", " "))), None)
            (sort[k] if k else rest).append(m)
        if not rest:
            rest, sort = d["meshes"], {"head": [], "gear": []}
        raw["parts"].append(("body", {"bones": d["bones"], "meshes": rest}))
        for k in ("head", "gear"):
            if sort[k]:
                raw["parts"].append((k, M.copy_of({"bones": d["bones"], "meshes": sort[k]})))
            for f in ([preset["head"]] if k == "head" and preset.get("head") else preset.get("gear") or [] if k == "gear" else []):
                e = add(k, _named(preset, k, folder, f, MODELS))
                raw["parts"].append((k, {q: e[q] for q in ("bones", "meshes")}))
    clips = {}
    for c in d["clips"]:                                         # FBX has one clip per object: Slide|Slide|Fire and Bolt|Bolt|Fire are one
        n = c["name"].split("|")[-1]
        if n in clips and not set(clips[n]["tracks"]) & set(c["tracks"]):
            clips[n]["tracks"].update(c["tracks"])
            clips[n]["frames"] = max(clips[n]["frames"], c["frames"])
        else:
            clips[n if n not in clips else c["name"]] = c
    if anims:                                                    # one file per clip, as Mixamo and Unreal write them
        for f in sorted(os.listdir(anims)):
            if f.lower().endswith((".glb", ".gltf", ".fbx")):
                got = M.read(os.path.join(anims, f), work, log, pictures=False)["clips"]
                for c in got:
                    clips[os.path.splitext(f)[0] if len(got) == 1 else c["name"]] = c
    for slot, n in {**A.choose(kind, clips), **(preset.get("clips") or {})}.items():
        if n not in clips:
            raise PortError("the preset names a clip that is not in the file: %s (there are %s)" % (n, ", ".join(sorted(clips)) or "none"))
        raw["clips"].append(M.copy.deepcopy(dict(clips[n], slot=slot, name=n)))
    _stats(raw, stats)
    if sounds:
        raw["sounds"] = {os.path.relpath(os.path.join(d_, f), sounds): os.path.join(d_, f) for d_, _s, fs in os.walk(sounds) for f in fs if f.lower().endswith(SOUNDS)}
    _sounds(raw, folder)
    return raw


def _twin(path, k):
    """a gun of our own Call of Duty export lies there as .glb and as .cast. The .cast has the bones as the game has them, and the gun's own
    moves fit only those: until 12-26 the .glb was taken and every gun got BO7's stand-in moves"""
    cast = os.path.splitext(path)[0] + ".cast"
    if not path.lower().endswith(".glb") or not os.path.isfile(cast) or not os.path.isfile(os.path.join(M.export_root(os.path.dirname(os.path.abspath(path))), "export_report.json")):
        return path, k
    more = []
    for q in k.get("more") or []:
        if q.startswith("world=") and q.lower().endswith(".glb"):
            w = q[6:-4] + ".cast"
            if not os.path.isfile(os.path.join(os.path.dirname(os.path.abspath(path)), w)):
                return path, k
            q = "world=" + w
        more.append(q)
    return cast, dict(k, more=more)


def load(kind, path, work, adapter="auto", **k):
    if not os.path.exists(path):
        raise PortError("not there: %s" % path)
    if adapter == "auto" and kind == "weapon":
        path, k = _twin(path, k)
    if adapter == "auto":
        adapter = "cod" if is_cod(path) else "generic"
    return {"cod": cod, "generic": generic}[adapter](kind, path, work, **k)
