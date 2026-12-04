"""bo7_texture_pack.py - put our own (for example original BO3) pictures on BO7 surfaces, with the normal Kronos images folder.

Kronos answers "give me image <hash>" with our PNG when the hash of the FILE NAME is the same. Almost all BO7 world textures
have no known name, so the NAME FINDER (native\\bo7_name_finder.exe) makes a file name with the right hash (3 to 35 seconds each,
remembered in data\\bo3_asset_port\\bo7_texture_names.json).

    py -3.12 bo7_texture_pack.py scan                                   read the exported BO7 materials (which picture is on what)
    py -3.12 bo7_texture_pack.py name <image or hash> [...]             file name(s) that hit this BO7 picture
    py -3.12 bo7_texture_pack.py match <our picture> --map zm_sat_mantis [--kind wall|floor|prop]   BO7 surfaces that look closest
    py -3.12 bo7_texture_pack.py auto mustafar --map zm_sat_firefly [--count 12] [--chance]    our BO3 map's walls / floors, matched by itself
    py -3.12 bo7_texture_pack.py fairtest --map zm_sat_firefly          loud numbered pictures: pink = should work, blue = to compare
    py -3.12 bo7_texture_pack.py build <plan.json> [--name mustafar]    make the pack + preview in data\\texture_packs\\<name>
    py -3.12 bo7_texture_pack.py check|install|restore|status <name>

plan.json: {"name": "mustafar", "map": "zm_sat_mantis", "rows": [{"material": "twc/...", "colour": "x.png", "normal": "x_n.png",
            "gloss": "x_g.png", "ao": "x_o.png"}]}        (only "material" + "colour" are needed)

HONEST, read this:
* NOT PROVEN in a match. On 11-30 a picture replaced on a fence loaded, but the fence did not change. There the fence, its
  material and its picture are in ONE game file, so BO7 has no reason to look the picture up. Rows marked "shared file" have
  the picture in ANOTHER file, there BO7 has to look it up: those are the ones worth testing first ("chance").
* A picture belongs to every object that uses it. The tool counts them ("also on"), it cannot change one single object.
* Kronos loads pictures when BO7 starts, for every map. "Pack for one map" = switch the pack on, restart BO7, play that map.
"""
import argparse
import collections
import json
import os
import re
import shutil
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
import bo3_asset_port as P  # noqa: E402

DATA = P.DATA
NAMES = os.path.join(DATA, "bo7_texture_names.json")
USE = os.path.join(DATA, "bo7_texture_use.json")
PACKS = os.path.join(P.WB, "data", "texture_packs")
MODS = os.path.join(P.KRONOS, "mods")
FINDER = os.path.join(HERE, "native", "bo7_name_finder.exe")
SOURCES = [P.GW_OUT or r"E:\zm_bo7_propmatch\gw", r"E:\zm_bo7\mapzones"]
IMAGE_CAP = 4096                 # Kronos stops loading pictures after this many
COLOUR, NORMAL, SPEC = 0x47, 0x48, 0x49
MARK = "bw_texture_pack.json"


def jload(p, default):
    try:
        with open(p, encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return default


def jsave(p, d):
    os.makedirs(os.path.dirname(p), exist_ok=True)
    tmp = p + ".tmp"
    with open(tmp, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(d, fh, indent=1)
    os.replace(tmp, p)


# ------------------------------------------------------------------------------------------------ names
def image_hash(image):
    """BO7 image name, 'ximage_<hex>' or plain hex -> 16 hex digits"""
    s = os.path.basename(str(image)).lower()
    s = re.sub(r"\.png$", "", s)
    m = re.fullmatch(r"(?:ximage_|hash_|0x)?([0-9a-f]{12,16})", s)
    return "%016x" % (int(m.group(1), 16) & (1 << 63) - 1) if m else "%016x" % P.xhash(s)


def is_hidden(image):
    return bool(re.fullmatch(r"(?:ximage_|hash_|0x)?[0-9a-f]{12,16}", str(image).lower()))


def names_for(images, log=print, threads=None, finder=None):
    """{image: file name without .png}. Known names are used as they are, hidden ones are searched (and remembered)."""
    cache = jload(NAMES, {})
    out, todo = {}, []
    for im in images:
        h = image_hash(im)
        if not is_hidden(im):
            out[im] = im
        elif h in cache and "%016x" % P.xhash(cache[h]) == h:
            out[im] = cache[h]
        elif h not in todo:
            todo.append(h)
    exe = finder or FINDER
    if todo and not os.path.isfile(exe):
        raise RuntimeError("the name finder is missing: %s (native\\build.bat makes it)" % exe)
    n = threads or max(2, (os.cpu_count() or 4) - 4)
    for i in range(0, len(todo), 200):
        part = todo[i:i + 200]
        log("searching names for %d hidden pictures (up to %d seconds) ..." % (len(part), 35 * len(part)))
        p = subprocess.Popen([exe, "bwt_", "26", str(n)] + part, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True,
                             creationflags=getattr(subprocess, "BELOW_NORMAL_PRIORITY_CLASS", 0))
        for line in p.stdout:
            h, _, nm = line.strip().partition(" ")
            if nm and nm != "NONE" and "%016x" % P.xhash(nm) == h:
                cache[h] = nm
                jsave(NAMES, cache)
        p.wait()
    for im in images:
        if im not in out:
            nm = cache.get(image_hash(im))
            if nm:
                out[im] = nm
    return out


# ------------------------------------------------------------------------------------------------ which picture is on what
def _read_materials(roots, log):
    """(material, {semantic: image}, folder of the pictures, model or None) from both kinds of GrayWolf export"""
    for root in roots:
        for dp, dn, fs in os.walk(root):
            dn[:] = [d for d in dn if not d.startswith("bo3_") and d != "images"]
            for f in fs:
                if not f.endswith(".json"):
                    continue
                j = jload(os.path.join(dp, f), None)
                if not isinstance(j, dict):
                    continue
                if j.get("game") == "bo7" and isinstance(j.get("materials"), list):
                    for m in j["materials"]:
                        s = {}
                        for r in m.get("sources") or []:
                            s.setdefault(int(str(r["semantic"]), 16), re.sub(r"\.png$", "", os.path.basename(r["path"])))
                        yield m["name"], s, os.path.join(dp, "images"), f.split("_LOD")[0]
                elif isinstance(j.get("images"), list) and "techset" in j:
                    s = {}
                    for r in j["images"]:
                        s.setdefault(int(r["semantic"]), r["name"])
                    top = dp
                    while os.path.basename(top) not in ("materials", "") and top != os.path.dirname(top):
                        top = os.path.dirname(top)
                    yield j["name"], s, os.path.join(os.path.dirname(top), "images"), None


def scan(roots=None, db=None, log=print):
    """write bo7_texture_use.json: {"materials": {name: row}, "images": {image: [materials]}}"""
    import bo7_zone_db as Z
    db = db or Z.ZoneDB()
    from PIL import Image
    files = collections.defaultdict(set)
    for (t, n), rows in db.names.items():
        if t in (2, 22):
            files[(t, n)] = {db.file_names[db.file_of[i]] for i in rows}
    mats, seen_img = {}, {}
    for name, slots, folder, model in _read_materials(roots or SOURCES, log):
        r = mats.setdefault(name, {"slots": {}, "models": [], "files": []})
        if model and model not in r["models"]:
            r["models"].append(model)
        if r["slots"] or COLOUR not in slots:
            continue
        r["slots"] = {"%02x" % k: v for k, v in sorted(slots.items())}
        c = slots[COLOUR]
        r["files"] = sorted(files.get((22, name), ()))
        own, pic = set(r["files"]), files.get((2, c), set())
        r["chance"] = "unknown" if not own or not pic else "one file" if own <= pic else "shared file"
        r["picture_in"] = sorted(pic)
        if c not in seen_img:
            p = os.path.join(folder, c + ".png")
            seen_img[c] = {}
            if os.path.isfile(p):
                try:
                    with Image.open(p) as im:
                        size = im.size
                        im.draft("RGB", (64, 64))
                        one = im.convert("RGB").resize((1, 1), Image.Resampling.BOX).getpixel((0, 0))
                    seen_img[c] = {"size": list(size), "rgb": list(one), "png": p}
                except (OSError, ValueError):
                    pass
        r.update(seen_img[c])
    mats = {k: v for k, v in mats.items() if v["slots"]}
    by = collections.defaultdict(list)
    for k, v in mats.items():
        by[v["slots"]["47"]].append(k)
    d = {"made": time.strftime("%Y-%m-%d %H:%M"), "index": db.path, "materials": mats, "images": dict(by)}
    jsave(USE, d)
    return d


def use():
    d = jload(USE, None)
    if not d:
        raise RuntimeError("no list of BO7 surfaces yet: run 'bo7_texture_pack.py scan'")
    return d


def surface_kind(material, row=None):
    """'prop' (on a model) or 'world' (walls, floors, ground of the map itself): BO7 puts it in the first letters of the name.
    Big parts of a map are models called <map>_ins_<hex>: those count as world too."""
    if row and any("_ins_" in m for m in row["models"]):
        return "world"
    pre = material.split("/")[0].lstrip("~#") if "/" in material else ""
    return "world" if "w" in pre or material.startswith(("terrain", "~tm")) else "prop"


def chance_on(row, zm_map=None):
    """'shared file' = on this map BO7 gets the picture from ANOTHER file than the surface, so it has to look it up"""
    if not zm_map:
        return row["chance"]
    import bo7_zone_db as Z
    own = {f for f in row["files"] if Z.loaded_on(f, zm_map)}
    pic = {f for f in row.get("picture_in", ()) if Z.loaded_on(f, zm_map)}
    return "unknown" if not own or not pic else "one file" if own & pic else "shared file"


def match(rgb, zm_map=None, kind=None, words=(), limit=12, only_chance=False, data=None):
    """BO7 materials with the closest average colour; [(distance, name, row)]"""
    import bo7_zone_db as Z
    import prop_match as M
    lab = M.lab(rgb)
    out = []
    for n, r in (data or use())["materials"].items():
        if "rgb" not in r or (kind and surface_kind(n, r) != kind) or (only_chance and chance_on(r, zm_map) != "shared file"):
            continue
        if zm_map and not any(Z.loaded_on(f, zm_map) for f in r["files"]):
            continue
        if words and not all(w in n.lower() for w in words):
            continue
        d = sum((a - b) ** 2 for a, b in zip(lab, M.lab(r["rgb"]))) ** 0.5
        out.append((round(d, 1), n, r))
    return sorted(out, key=lambda x: x[0])[:limit]


# ------------------------------------------------------------------------------------------------ whole map plan
ROLE = {"floor": re.compile(r"floor|ground|slab|tile|concrete|asphalt|paving|carpet|dirt|grate"),
        "wall": re.compile(r"wall|brick|plaster|panel|siding|metal|steel|stone|wood|concrete|paint"),
        "ceiling": re.compile(r"ceiling|roof|panel|plaster|beam|metal|wood")}
NOT_A_SURFACE = re.compile(r"decal|glass|water|blood|foliage|leaf|grass|tree|shadow|caulk|black_solid|_fx|fxp|sky|puddle|cloth|paper|"
                           r"sign|poster|screen|light|plant|ivy|cable|snow")


def bo3_surfaces(bo3_map, root=None, bo3=None):
    """our map's own wall / floor materials, biggest first: [{name, surface, area, rgb, colour, normal, gloss}]"""
    import bo3_gdt_textures as G
    import prop_match as M
    folder = os.path.join(root or P.EXPORT, bo3_map)
    if not os.path.isfile(os.path.join(folder, "whole_map", bo3_map + ".obj")):
        raise RuntimeError("no export of %s in %s" % (bo3_map, folder))
    b = M.brush_materials(folder, bo3_map)
    slots, _rep = G.resolve_slots(bo3 or P.BO3, sorted(b))
    out, thumbs = [], []
    for n, r in sorted(b.items(), key=lambda x: -x[1]["area_sqft"]):
        s = slots.get(n, {})
        if s.get("colour"):
            t = _fit(s["colour"], (16, 16), "RGB").tobytes()
            if any(sum(abs(x - y) for x, y in zip(t, o)) < 2 * len(t) for o in thumbs):
                continue                                 # the same picture under another name
            thumbs.append(t)
            out.append({"name": n, "surface": r["surface"], "area": r["area_sqft"], "rgb": r["rgb"],
                        "colour": s["colour"], "normal": s.get("normal"), "gloss": s.get("gloss")})
    return out


def plan_from_map(bo3_map, zm_map, count=12, only_chance=False, data=None, surfaces=None):
    """automatic: our map's biggest surfaces -> BO7 surfaces of the same sort (floor on floor, wall on wall).
    Order of choice: picture in another game file, right role word, on few other surfaces, close colour. Every BO7 picture once."""
    import bo7_zone_db as Z
    import prop_match as M
    d = data or use()
    cand = [(n, r) for n, r in d["materials"].items()
            if "rgb" in r and surface_kind(n, r) == "world" and not NOT_A_SURFACE.search(n.lower()) and min(r["size"]) >= 128
            and any(Z.loaded_on(f, zm_map) for f in r["files"]) and not (only_chance and chance_on(r, zm_map) != "shared file")]
    chance = {n: chance_on(r, zm_map) for n, r in cand}
    taken, rows = set(), []
    for s in (surfaces if surfaces is not None else bo3_surfaces(bo3_map)):
        if len(rows) >= count:
            break
        lab, best = M.lab(s["rgb"]), None
        for n, r in cand:
            if set(r["slots"].values()) & taken:
                continue
            role = bool(ROLE[s["surface"]].search(n.lower()))
            dist = sum((a - b) ** 2 for a, b in zip(lab, M.lab(r["rgb"]))) ** 0.5
            cost = dist - (200 if chance[n] == "shared file" else 0) - (60 if role else 0) + min(40, 2 * len(d["images"][r["slots"]["47"]]))
            if best is None or cost < best[0]:
                best = (cost, n, r)
        if best is None:
            break
        taken |= set(best[2]["slots"].values())
        rows.append({"material": best[1], "colour": s["colour"], "normal": s["normal"], "gloss": s["gloss"], "from": s["name"],
                     "surface": s["surface"], "chance": chance[best[1]]})
    return {"name": "%s_on_%s" % (bo3_map, zm_map.replace("zm_sat_", "")), "map": zm_map, "bo3_map": bo3_map, "rows": rows}


# objects the Capability Lab puts in front of the player (zm_blackwing_caplab.gsc). The ammo crate has both kinds in ONE object.
TEST_PROPS = {"m/military_crate_slim_stackable": "military_ammo_restock", "m/ee_decor_painting_frames_a": "ee_decor_painting_a_animal_03_med",
              "m/military_crate_large_stackable_01": "military_ammo_restock", "m/art_stadium_ball_easima_field_ball": "art_stadium_ball"}


def fair_test(zm_map="zm_sat_firefly", data=None, folder=None):
    """plan with loud numbered pictures: every usable 'shared file' world surface of the map + 3 'one file' ones to compare"""
    import bo7_zone_db as Z
    from PIL import Image, ImageDraw
    d = data or use()
    ok = [(n, r) for n, r in sorted(d["materials"].items())
          if surface_kind(n, r) == "world" and not re.search(r"black_solid|shadow|absolute_black|glass", n) and min(r.get("size") or [1]) >= 128
          and any(Z.loaded_on(f, zm_map) for f in r["files"])]
    props = [(n, d["materials"][n]) for n in TEST_PROPS if n in d["materials"]]
    shared = [x for x in props if chance_on(x[1], zm_map) == "shared file"]
    seen = {r["slots"]["47"] for _n, r in shared}
    for n, r in ok:
        if chance_on(r, zm_map) == "shared file" and r["slots"]["47"] not in seen:
            seen.add(r["slots"]["47"])
            shared.append((n, r))
    one = sorted(((n, r) for n, r in ok if chance_on(r, zm_map) == "one file" and ROLE["floor"].search(n) and not NOT_A_SURFACE.search(n)),
                 key=lambda x: (-len(x[1]["models"]), x[0]))[:3]
    one = [x for x in props if x not in shared] + one
    folder = folder or os.path.join(PACKS, "_test_pictures")
    os.makedirs(folder, exist_ok=True)
    rows = []
    for i, (n, r) in enumerate(shared + one, 1):
        test = i <= len(shared)
        im = Image.new("RGB", (256, 256), (255, 0, 220) if test else (0, 230, 255))
        dr = ImageDraw.Draw(im)
        for k in range(0, 256, 64):
            for q in range(0, 256, 64):
                if (k + q) // 64 % 2:
                    dr.rectangle((k, q, k + 63, q + 63), fill=(20, 20, 20))
        dr.rectangle((64, 64, 191, 191), fill=(255, 255, 0))
        big = ImageDraw.Draw(im)
        try:
            from PIL import ImageFont
            font = ImageFont.load_default(96)
        except TypeError:
            font = None
        big.text((76 if i < 10 else 72, 72), str(i), fill=(0, 0, 0), font=font)
        pic = os.path.join(folder, "%s_%02d.png" % (zm_map, i))
        im.save(pic)
        rows.append({"material": n, "colour": pic, "surface": "test" if test else "compare", "number": i, "prop": TEST_PROPS.get(n)})
    return {"name": "fair_test_" + zm_map.replace("zm_sat_", ""), "map": zm_map, "rows": rows}


# ------------------------------------------------------------------------------------------------ pictures
def _fit(path, size, mode):
    from PIL import Image
    with Image.open(path) as im:
        return im.convert(mode).resize(size, Image.Resampling.LANCZOS)


def _pot(n):
    k = 1
    while k * 2 <= n:
        k *= 2
    return k


def convert(row, size):
    """{slot: PIL picture}. 47 = colour (RGB), 48 = BO7's packed map: R gloss, G normal y, B ambient occlusion, A normal x."""
    from PIL import Image
    out = {"47": _fit(row["colour"], size, "RGBA")}
    if row.get("normal") or row.get("gloss") or row.get("ao"):
        flat = Image.new("L", size, 128)
        if row.get("normal"):
            nx, ny, _z = _fit(row["normal"], size, "RGB").split()
        else:
            nx = ny = flat
        gloss = _fit(row["gloss"], size, "L") if row.get("gloss") else Image.new("L", size, 80)
        ao = _fit(row["ao"], size, "L") if row.get("ao") else Image.new("L", size, 255)
        out["48"] = Image.merge("RGBA", (gloss, ny, ao, nx))
    return out


def build(plan, name=None, log=print, max_size=1024, data=None, namer=names_for):
    """make data\\texture_packs\\<name>\\images\\*.png + pack.json + preview.png. Nothing goes into the game yet."""
    name = re.sub(r"[^a-z0-9_]+", "_", (name or plan.get("name") or "pack").lower()).strip("_") or "pack"
    d = data or use()
    rows, want, notes = [], {}, []
    for r in plan["rows"]:
        b = d["materials"].get(r["material"])
        if not b:
            notes.append("BO7 has no exported surface called %s: left out" % r["material"])
            continue
        if not os.path.isfile(r.get("colour") or ""):
            notes.append("%s: our picture is missing (%s): left out" % (r["material"], r.get("colour")))
            continue
        sw, sh = b.get("size") or (max_size, max_size)
        size = (max(4, min(_pot(sw), max_size)), max(4, min(_pot(sh), max_size)))
        for slot, im in convert(r, size).items():
            target = b["slots"].get(slot)
            if not target:
                continue
            if target in want:
                prior = want[target]
                same_image = (prior["pic"].mode == im.mode and prior["pic"].size == im.size
                              and prior["pic"].tobytes() == im.tobytes())
                if prior["material"] != r["material"] or not same_image:
                    notes.append("CONFLICT: %s and %s request different content for the BO7 picture %s: only the first one is used"
                                 % (prior["material"], r["material"], target))
                    continue
                # Identical assignments are harmless; retain the first material's metadata.
                continue
            want[target] = {"material": r["material"], "slot": slot, "pic": im, "ours": r["colour"], "bo7": b}
    names = namer(list(want), log=log)
    folder = os.path.join(PACKS, name)
    img = os.path.join(folder, "images")
    if os.path.isdir(img):
        shutil.rmtree(img)
    os.makedirs(img)
    for target, w in want.items():
        fn = names.get(target)
        if not fn:
            notes.append("no file name found for %s: left out" % target)
            continue
        w["pic"].save(os.path.join(img, fn + ".png"))
        also = [m for m in d["images"].get(target, []) if m != w["material"]]
        models = sorted({x for m in [w["material"]] + also for x in d["materials"][m]["models"]})
        rows.append({"file": fn + ".png", "hash": image_hash(target), "bo7_picture": target, "slot": w["slot"], "material": w["material"],
                     "ours": w["ours"], "size": list(w["pic"].size), "chance": chance_on(w["bo7"], plan.get("map")), "also_on": also, "models": models[:40]})
    pack = {"name": name, "map": plan.get("map"), "made": time.strftime("%Y-%m-%d %H:%M"), "rows": rows, "notes": notes,
            "memory_mb": round(sum(r["size"][0] * r["size"][1] * 4 for r in rows) / 1e6, 1),
            "proven_in_game": False}
    jsave(os.path.join(folder, "pack.json"), pack)
    preview(pack, want, os.path.join(folder, "preview.png"))
    return pack


def preview(pack, want, out):
    """left = the BO7 picture now, right = ours"""
    from PIL import Image, ImageDraw
    rows = [r for r in pack["rows"] if r["slot"] == "47"][:40]
    W, H = 700, 150
    im = Image.new("RGB", (W, max(1, len(rows)) * H), (24, 24, 28))
    dr = ImageDraw.Draw(im)
    for i, r in enumerate(rows):
        y = i * H + 8
        p = want[r["bo7_picture"]]["bo7"].get("png")
        if p and os.path.isfile(p):
            im.paste(_fit(p, (132, 132), "RGB"), (8, y))
        im.paste(want[r["bo7_picture"]]["pic"].convert("RGB").resize((132, 132)), (160, y))
        dr.text((310, y), "\n".join([r["material"], "now (left) -> ours (right)", "picture is in: " + r["chance"],
                                     "also on %d other surfaces" % len(r["also_on"]), os.path.basename(r["ours"])]), fill=(230, 230, 230))
    im.save(out)


# ------------------------------------------------------------------------------------------------ game folder
def mod_dir(name):
    return os.path.join(MODS, "bw_tex_" + name)


def other_pictures(name, kronos=None):
    """{image hash: file} of every PNG Kronos would load that is not this pack"""
    k = kronos or P.KRONOS
    out, n = {}, 0
    roots = [os.path.join(k, "Assets", "Images")] + \
            [os.path.join(k, "mods", m, "images") for m in (os.listdir(os.path.join(k, "mods")) if os.path.isdir(os.path.join(k, "mods")) else [])
             if m != "bw_tex_" + name]
    for r in roots:
        for dp, _dn, fs in os.walk(r):
            for f in fs:
                if f.lower().endswith(".png"):
                    n += 1
                    rel = os.path.relpath(os.path.join(dp, f), r).replace("\\", "/")[:-4]
                    out["%016x" % P.xhash(rel)] = os.path.join(dp, f)
    return out, n


def check(name, kronos=None):
    """problems that stop or weaken the pack; [(STOP | WARN, text)]"""
    pack = jload(os.path.join(PACKS, name, "pack.json"), None)
    if not pack:
        return [("STOP", "there is no pack called %s" % name)]
    out = [("WARN", n) for n in pack["notes"]]
    others, n = other_pictures(name, kronos)
    if not pack["rows"]:
        out.append(("STOP", "the pack is empty"))
    if n + len(pack["rows"]) > IMAGE_CAP:
        out.append(("STOP", "Kronos loads %d pictures at most: %d are there already and this pack has %d" % (IMAGE_CAP, n, len(pack["rows"]))))
    for r in pack["rows"]:
        if r["hash"] in others:
            out.append(("STOP", "%s is already replaced by %s" % (r["material"], others[r["hash"]])))
        if len(r["also_on"]) > 5:
            out.append(("WARN", "%s: the same picture is on %d other surfaces, they change too" % (r["material"], len(r["also_on"]))))
        if "%016x" % P.xhash(r["file"][:-4]) != r["hash"]:
            out.append(("STOP", "%s: the file name does not fit the BO7 picture" % r["file"]))
    one = sum(r["chance"] != "shared file" for r in pack["rows"])
    if one:
        out.append(("WARN", "%d of %d pictures sit in the same game file as the surface: the one test we did of that kind changed nothing"
                    % (one, len(pack["rows"]))))
    if pack["memory_mb"] > 1500:
        out.append(("WARN", "the pack needs %d MB of graphics memory" % pack["memory_mb"]))
    return out


def install(name, running=None):
    import relic_hunt_core as RH
    if (RH.bo7_running() if running is None else running):
        raise RuntimeError("BO7 is running: close it first, nothing was changed")
    bad = [t for k, t in check(name) if k == "STOP"]
    if bad:
        raise RuntimeError("; ".join(bad))
    src, dst = os.path.join(PACKS, name), mod_dir(name)
    if os.path.isdir(dst) and not os.path.isfile(os.path.join(dst, MARK)):
        raise RuntimeError("%s exists and is not ours" % dst)
    if os.path.isdir(dst):
        shutil.rmtree(dst)
    shutil.copytree(os.path.join(src, "images"), os.path.join(dst, "images"))
    pack = jload(os.path.join(src, "pack.json"), {})
    jsave(os.path.join(dst, "mod.json"), {"name": "Blackwing textures: " + name, "author": "Blackwing", "version": "1", "type": "ui",
                                          "description": "Test: our pictures on BO7 surfaces. Remove with bo7_texture_pack.py restore."})
    jsave(os.path.join(dst, MARK), {"name": name, "installed": time.strftime("%Y-%m-%d %H:%M"), "files": len(pack.get("rows", []))})
    return dst


def restore(name=None, running=None):
    """take one pack (or all) out of the game again. Only folders this tool made."""
    import relic_hunt_core as RH
    if (RH.bo7_running() if running is None else running):
        raise RuntimeError("BO7 is running: close it first, nothing was changed")
    gone = []
    for m in (os.listdir(MODS) if os.path.isdir(MODS) else []):
        p = os.path.join(MODS, m)
        if m.startswith("bw_tex_") and (name is None or m == "bw_tex_" + name) and os.path.isfile(os.path.join(p, MARK)):
            shutil.rmtree(p)
            gone.append(m)
    return gone


def status():
    inst = [m[7:] for m in (os.listdir(MODS) if os.path.isdir(MODS) else []) if m.startswith("bw_tex_")]
    made = [m for m in (os.listdir(PACKS) if os.path.isdir(PACKS) else []) if os.path.isfile(os.path.join(PACKS, m, "pack.json"))]
    return {"packs": made, "in_the_game": inst, "names_known": len(jload(NAMES, {}))}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cmd", choices=("scan", "name", "match", "build", "auto", "fairtest", "check", "install", "restore", "status"))
    ap.add_argument("what", nargs="*")
    ap.add_argument("--map")
    ap.add_argument("--kind", choices=("world", "prop"))
    ap.add_argument("--chance", action="store_true", help="only surfaces whose picture is in another game file")
    ap.add_argument("--name")
    ap.add_argument("--count", type=int, default=12, help="auto: how many of our surfaces")
    a = ap.parse_args(argv)
    one = a.what[0] if a.what else None
    if a.cmd == "scan":
        d = scan()
        c = collections.Counter((surface_kind(k, v), v["chance"]) for k, v in d["materials"].items())
        print("%d surfaces, %d colour pictures" % (len(d["materials"]), len(d["images"])))
        for k, v in sorted(c.items()):
            print("   %-6s %-12s %d" % (k + (v,)))
    elif a.cmd == "name":
        for k, v in names_for(a.what).items():
            print("%-30s %s.png" % (k, v))
    elif a.cmd == "match":
        from PIL import Image
        with Image.open(one) as im:
            rgb = im.convert("RGB").resize((1, 1), Image.Resampling.BOX).getpixel((0, 0))
        for d, n, r in match(rgb, a.map, a.kind, [w.lower() for w in a.what[1:]], only_chance=a.chance):
            print("%5.1f  %-60s %-11s also on %d" % (d, n, r["chance"], len(use()["images"][r["slots"]["47"]]) - 1))
    elif a.cmd in ("build", "auto", "fairtest"):
        if a.cmd == "auto":
            plan = plan_from_map(one or "mustafar", a.map or "zm_sat_firefly", a.count, a.chance)
        elif a.cmd == "fairtest":
            plan = fair_test(a.map or "zm_sat_firefly")
        else:
            plan = jload(one, None)
            if not plan or "rows" not in plan:
                raise RuntimeError("%s is not a plan file" % one)
        p = build(plan, a.name)
        print("%s: %d pictures, %s MB, preview %s" % (p["name"], len(p["rows"]), p["memory_mb"], os.path.join(PACKS, p["name"], "preview.png")))
        for n in p["notes"]:
            print("   " + n)
    elif a.cmd == "check":
        c = check(one)
        for k, t in c:
            print("%s  %s" % (k, t))
        return 1 if any(k == "STOP" for k, _ in c) else 0
    elif a.cmd == "install":
        print("in the game: " + install(one))
    elif a.cmd == "restore":
        print("removed: " + (", ".join(restore(one)) or "nothing, no pack was in the game"))
    else:
        for k, v in status().items():
            print("%-14s %s" % (k, v))
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except RuntimeError as e:
        print("STOP: %s" % e)
        sys.exit(1)
