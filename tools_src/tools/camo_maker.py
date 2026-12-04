"""camo_maker.py - Blackwing weapon camo preparation for the existing Kronos Assets/Camos interface.

    py -3.12 camo_maker.py make <name> <picture> --camo <BO7 camo name> [--slots 0-6,21-27,35] [--size 1024]
    py -3.12 camo_maker.py world <name> <picture> --output <new folder> --carrier ak27_baseline [--camo <name>] [--glow 5]
    py -3.12 camo_maker.py test --camo <BO7 camo name>      every slot gets its own number and colour: shows which slot is what
    py -3.12 camo_maker.py list | check <name> | install <name> | restore [name]
    py -3.12 camo_maker.py names [word]                     BO7 camo names we know (the Capability Lab reads them out of a match)

How Kronos uses it (read in the DLL, not guessed): Assets/Camos/<pack>/<camo name>/<slot>.png, slot 0 to 35. Kronos looks up the BO7
camo with the hash of that folder name and puts our picture in the slot. 1,024 slots and 4,096 pictures at most.
LIVE VERIFIED: base-color slots 0-6 and glow slot 21 were seen on stock AK-27 weapon meshes spawned as world props
with function_2535619d314c1099. Slot 21 is kept dark (5% recommended at night). Slots 22-27 stay black. The
`world` command prepares this tested hybrid route. It does not rebind ordinary prop materials or load BO3 models.
"""
import argparse
import ast
import hashlib
import json
import os
import re
import shutil
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
import bo3_asset_port as P  # noqa: E402
import bo7_texture_pack as T  # noqa: E402
import bo7_hybrid_surface as HS  # noqa: E402

MADE = os.path.join(P.WB, "data", "camo_packs")
WEAPON_SKINS = os.path.join(P.WB, "data", "bo3_weapon_skins")
BO3_WEAPON_PACK_SOURCE = os.path.join(HERE, "bo3_weapon_pack.py")
NAMES = os.path.join(P.DATA, "bo7_camo_names.json")
LIVE = os.path.join(P.KRONOS, "Assets", "Camos")
MARK = "bw_camo_pack.json"
SLOTS = 36
OTHER_FORMAT = set(range(7, 21)) | set(range(28, 35))      # Kronos gives these slots another format
COLOUR_SLOTS = [i for i in range(SLOTS) if i not in OTHER_FORMAT]


def clean(s):
    return re.sub(r"[^a-z0-9_]+", "_", str(s).lower()).strip("_")


def slots_of(text):
    if not text:
        return list(COLOUR_SLOTS)
    out = set()
    for part in str(text).split(","):
        a, _, b = part.strip().partition("-")
        if not a.isdigit() or (b and not b.isdigit()):
            raise RuntimeError("slots look like 0-6,21-27,35 (not %r)" % text)
        out |= set(range(int(a), int(b or a) + 1))
    if not out or max(out) >= SLOTS:
        raise RuntimeError("a camo has the slots 0 to %d" % (SLOTS - 1))
    return sorted(out)


def camo_folder(camo):
    """the folder name Kronos must see: the name itself, or (for a hash) a name that gives the same hash"""
    if T.is_hidden(camo):
        n = T.names_for([camo]).get(camo)
        if not n:
            raise RuntimeError("no folder name found for " + camo)
        return n
    c = str(camo).lower().strip()
    if not re.fullmatch(r"[a-z0-9_.]+", c):
        raise RuntimeError("that is not a BO7 camo name: %r" % camo)
    return c


def _save(name, camo, pics):
    name = clean(name)
    if not name:
        raise RuntimeError("the camo needs a name")
    camo_dir = camo_folder(camo)                 # ask first, so a wrong name leaves the old pack alone
    top = os.path.join(MADE, name)
    if os.path.isdir(top):
        shutil.rmtree(top)
    d = os.path.join(top, "camo", camo_dir)
    os.makedirs(d)
    for slot, im in pics.items():
        im.save(os.path.join(d, "%d.png" % slot))
    info = {"name": name, "camo": camo, "folder": camo_dir, "slots": sorted(pics), "made": time.strftime("%Y-%m-%d %H:%M"),
            "memory_mb": round(sum(i.size[0] * i.size[1] * 4 for i in pics.values()) / 1e6, 1), "proven_in_game": False}
    T.jsave(os.path.join(top, "pack.json"), info)
    _preview(pics, os.path.join(top, "preview.png"))
    return info


def _preview(pics, out):
    from PIL import Image, ImageDraw
    im = Image.new("RGB", (9 * 108 + 8, 4 * 126 + 8), (24, 24, 28))
    dr = ImageDraw.Draw(im)
    for i in range(SLOTS):
        x, y = 8 + i % 9 * 108, 8 + i // 9 * 126
        if i in pics:
            im.paste(pics[i].convert("RGB").resize((100, 100)), (x, y))
        else:
            dr.rectangle((x, y, x + 99, y + 99), outline=(80, 80, 84))
        dr.text((x, y + 103), "slot %d%s" % (i, "" if i in COLOUR_SLOTS else " (other)"), fill=(230, 230, 230))
    im.save(out)


def make(name, picture, camo, slots=None, size=1024):
    from PIL import Image
    if not os.path.isfile(picture):
        raise RuntimeError("picture not found: %s" % picture)
    if not 4 <= size <= 8192:
        raise RuntimeError("size: 4 to 8192")
    with Image.open(picture) as im:
        im = im.convert("RGBA")
        k = min(im.size)                         # square from the middle: a camo repeats, stretching looks wrong
        x, y = (im.width - k) // 2, (im.height - k) // 2
        im = im.crop((x, y, x + k, y + k)).resize((T._pot(size),) * 2, Image.Resampling.LANCZOS)
    return _save(name, camo, {s: im for s in slots_of(slots)})


def bo3_weapon_catalog():
    """Read the existing 87-gun catalog without importing or editing Claude's pack builder."""
    with open(BO3_WEAPON_PACK_SOURCE, "r", encoding="utf-8") as handle:
        source = handle.read()
    tree = ast.parse(source, filename=BO3_WEAPON_PACK_SOURCE)
    pack_node = next((node for node in tree.body if isinstance(node, ast.Assign) and
                      any(isinstance(target, ast.Name) and target.id == "PACKS" for target in node.targets)), None)
    if pack_node is None:
        raise RuntimeError("PACKS catalog was not found in bo3_weapon_pack.py")
    packs = ast.literal_eval(pack_node.value)
    result = []
    for group_key_node, group_node in zip(pack_node.value.keys, pack_node.value.values):
        group = ast.literal_eval(group_key_node)
        entries = ast.literal_eval(group_node)
        for weapon_node in group_node.keys:
            weapon_id = ast.literal_eval(weapon_node)
            model, shown, kind, rpm, clip, reserve, reload_tenths = entries[weapon_id][:7]
            result.append({
                "id": weapon_id, "group": group, "model": model, "display_name": shown,
                "pack_kind_code": kind, "rounds_per_minute_hint": rpm,
                "pack_clip_estimate": clip, "pack_reserve_estimate": reserve,
                "pack_reload_tenths_estimate": reload_tenths,
                "source": {"path": "tools/bo3_weapon_pack.py", "line": weapon_node.lineno,
                           "catalog": "PACKS.%s.%s" % (group, weapon_id)},
            })
    # Keep the extraction deterministic and fail closed if the source shape changes.
    if len(result) != sum(len(group) for group in packs.values()):
        raise RuntimeError("Could not read every gun from the existing PACKS catalog")
    return result


def bo3_weapon_skin_packs():
    """List offline normal/Pack-a-Punch texture pairs; this does not install anything."""
    found = []
    if not os.path.isdir(WEAPON_SKINS):
        return found
    for gun_id in sorted(os.listdir(WEAPON_SKINS)):
        gun_dir = os.path.join(WEAPON_SKINS, gun_id)
        if not os.path.isdir(gun_dir):
            continue
        for skin_id in sorted(os.listdir(gun_dir)):
            info_path = os.path.join(gun_dir, skin_id, "skin.json")
            if os.path.isfile(info_path):
                try:
                    with open(info_path, "r", encoding="utf-8") as handle:
                        info = json.load(handle)
                    info["path"] = os.path.dirname(info_path)
                    info["preview_path"] = os.path.join(info["path"], info.get("preview_image", "preview.png"))
                    found.append(info)
                except (OSError, ValueError):
                    continue
    return found


def make_bo3_weapon_skin(gun_id, skin_name, normal_picture, pap_picture=None, size=1024):
    """Create an offline skin pair and preview for one gun from the existing BO3 catalog."""
    from PIL import Image, ImageDraw

    catalog = {item["id"]: item for item in bo3_weapon_catalog()}
    weapon = catalog.get(str(gun_id))
    if weapon is None:
        raise RuntimeError("Choose a gun from the existing BO3 weapon catalog")
    if not normal_picture or not os.path.isfile(normal_picture):
        raise RuntimeError("Choose a normal-skin picture that exists")
    if pap_picture and not os.path.isfile(pap_picture):
        raise RuntimeError("The Pack-a-Punch picture was not found")
    if not 32 <= int(size) <= 4096:
        raise RuntimeError("Skin preview size must be between 32 and 4096")

    skin_id = clean(skin_name)
    if not skin_id:
        raise RuntimeError("Give this skin a name")
    dest = os.path.join(WEAPON_SKINS, weapon["id"], skin_id)
    if os.path.exists(dest):
        raise FileExistsError("That skin already exists for this gun; choose another name to preserve the existing package")
    os.makedirs(dest, exist_ok=False)

    def prepare(path):
        with Image.open(path) as source:
            dims = list(source.size)
            image = source.convert("RGBA")
            edge = min(image.size)
            left, top = (image.width - edge) // 2, (image.height - edge) // 2
            image = image.crop((left, top, left + edge, top + edge))
            image = image.resize((T._pot(int(size)),) * 2, Image.Resampling.LANCZOS)
        with open(path, "rb") as handle:
            digest = hashlib.sha256(handle.read()).hexdigest()
        return image, {"file_name": os.path.basename(path), "sha256": digest, "source_dimensions": dims}

    try:
        normal, normal_source = prepare(normal_picture)
        if pap_picture:
            pap, pap_source = prepare(pap_picture)
        else:
            pap, pap_source = normal.copy(), {**normal_source, "same_as_normal": True}
        normal_path = os.path.join(dest, "normal.png")
        pap_path = os.path.join(dest, "pack_a_punch.png")
        normal.save(normal_path)
        pap.save(pap_path)

        thumb_w, thumb_h = 384, 384
        preview = Image.new("RGB", (thumb_w * 2 + 36, thumb_h + 74), (22, 24, 30))
        draw = ImageDraw.Draw(preview)
        draw.text((12, 9), "NORMAL", fill=(242, 242, 245))
        draw.text((thumb_w + 24, 9), "PACK-A-PUNCH", fill=(242, 242, 245))
        preview.paste(normal.convert("RGB").resize((thumb_w, thumb_h)), (12, 42))
        preview.paste(pap.convert("RGB").resize((thumb_w, thumb_h)), (thumb_w + 24, 42))
        preview_path = os.path.join(dest, "preview.png")
        preview.save(preview_path)

        info = {
            "schema": "blackwing.bo3_weapon_skin_pair/1", "gun_id": weapon["id"],
            "gun_name": weapon["display_name"], "bo3_model": weapon["model"],
            "skin_name": str(skin_name).strip(), "skin_id": skin_id,
            "normal_image": "normal.png", "pack_a_punch_image": "pack_a_punch.png",
            "preview_image": "preview.png", "size": list(normal.size),
            "sources": {"normal": normal_source, "pack_a_punch": pap_source},
            "runtime_status": "offline_asset_authoring_only_unverified",
            "installed": False,
            "online_sync": {"status": "local_package_ready_for_existing_project_sync",
                            "cloud_replication_verified": False},
        }
        with open(os.path.join(dest, "skin.json"), "w", encoding="utf-8", newline="\n") as handle:
            json.dump(info, handle, indent=2, ensure_ascii=False)
            handle.write("\n")
        return {**info, "path": dest, "preview_path": preview_path}
    except Exception:
        shutil.rmtree(dest, ignore_errors=True)
        raise


def make_test(camo, name="slot_test"):
    import colorsys
    from PIL import Image, ImageDraw, ImageFont
    pics = {}
    for s in range(SLOTS):
        rgb = tuple(int(255 * c) for c in colorsys.hsv_to_rgb(s * 7 % SLOTS / SLOTS, 1, 1))
        im = Image.new("RGBA", (256, 256), rgb + (255,))
        dr = ImageDraw.Draw(im)
        dr.rectangle((58, 58, 198, 198), fill=(0, 0, 0, 255))
        dr.text((74, 74), "%02d" % s, fill=(255, 255, 255, 255), font=ImageFont.load_default(96))
        pics[s] = im
    return _save(name, camo, pics)


def make_world_surface(name, picture, output, camo=None, glow=HS.TESTED_GLOW_PCT, carriers=24,
                       carrier_id=None, allow_experimental=False):
    """Prepare a selected carrier package; unresolved identifiers never fall back to AK-27."""
    pack_name = "bw_" + clean(name or "mustafar_surface")
    return HS.prepare_package(picture, output, pack_name=pack_name, camo_name=camo,
                              carrier_count=carriers, glow_pct=glow, carrier_id=carrier_id,
                              allow_experimental=allow_experimental)


def info(name):
    d = T.jload(os.path.join(MADE, clean(name), "pack.json"), None)
    if not d:
        raise RuntimeError("there is no camo called %s" % name)
    return d


def packs():
    return [d for d in (T.jload(os.path.join(MADE, m, "pack.json"), None) for m in (sorted(os.listdir(MADE)) if os.path.isdir(MADE) else [])) if d]


def installed(live=None):
    live = live or LIVE
    return [m[3:] for m in (os.listdir(live) if os.path.isdir(live) else []) if m.startswith("bw_") and os.path.isfile(os.path.join(live, m, MARK))]


def check(name, live=None):
    """[(STOP | WARN, text)]"""
    d, live, out, slots = info(name), live or LIVE, [], 0
    if "%016x" % P.xhash(d["folder"]) != T.image_hash(d["camo"]):
        out.append(("STOP", "the folder name does not fit the camo"))
    known = T.jload(NAMES, {})
    if not known:
        out.append(("WARN", "we have no list of real BO7 camo names yet, so nobody can say if '%s' exists" % d["camo"]))
    elif T.image_hash(d["camo"]) not in {T.image_hash(n) for n in known}:
        out.append(("WARN", "'%s' is not in our list of BO7 camos" % d["camo"]))
    for dp, _dn, fs in os.walk(live):
        if os.path.relpath(dp, live).split(os.sep)[0] == "bw_" + d["name"]:
            continue
        pngs = [f for f in fs if re.fullmatch(r"\d+\.png", f.lower())]
        slots += len(pngs)
        if pngs and P.xhash(os.path.basename(dp)) == P.xhash(d["folder"]):
            out.append(("STOP", "this camo is already changed by " + dp))
    if slots + len(d["slots"]) > 1024:
        out.append(("STOP", "Kronos takes 1,024 camo pictures at most: %d are there already" % slots))
    out.append(("WARN", "not seen in a match yet"))
    return out


def _closed(running):
    import relic_hunt_core as RH
    if RH.bo7_running() if running is None else running:
        raise RuntimeError("BO7 is running: close it first, nothing was changed")


def install(name, live=None, running=None):
    _closed(running)
    d, live = info(name), live or LIVE
    bad = [t for k, t in check(name, live) if k == "STOP"]
    if bad:
        raise RuntimeError("; ".join(bad))
    dst = os.path.join(live, "bw_" + d["name"])
    if os.path.isdir(dst):
        if not os.path.isfile(os.path.join(dst, MARK)):
            raise RuntimeError("%s exists and is not ours" % dst)
        shutil.rmtree(dst)
    shutil.copytree(os.path.join(MADE, d["name"], "camo"), dst)
    T.jsave(os.path.join(dst, MARK), {"name": d["name"], "installed": time.strftime("%Y-%m-%d %H:%M")})
    return dst


def restore(name=None, live=None, running=None):
    _closed(running)
    live, gone = live or LIVE, []
    for m in installed(live):
        if name is None or m == clean(name):
            shutil.rmtree(os.path.join(live, "bw_" + m))
            gone.append(m)
    return gone


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cmd", choices=("make", "test", "world", "list", "check", "install", "restore", "names"))
    ap.add_argument("what", nargs="*")
    ap.add_argument("--camo")
    ap.add_argument("--slots")
    ap.add_argument("--size", type=int, default=1024)
    ap.add_argument("--output", help="new destination folder for the non-installing world-camo package")
    ap.add_argument("--glow", type=int, default=HS.TESTED_GLOW_PCT)
    ap.add_argument("--carriers", type=int, default=24)
    ap.add_argument("--carrier", help="exact carrier profile ID; AK-27 is the only live-verified production profile")
    ap.add_argument("--experimental", action="store_true", help="allow an explicitly selected unverified carrier for staging only")
    a = ap.parse_args(argv)
    one = a.what[0] if a.what else None
    if a.cmd == "world":
        if len(a.what) != 2 or not a.output:
            raise RuntimeError("world needs a name, source texture, and --output <new folder>")
        if not a.carrier:
            raise RuntimeError("world requires --carrier <exact profile ID>; no AK-27 fallback will be applied")
        info = make_world_surface(one, a.what[1], a.output, a.camo, a.glow, a.carriers,
                                  a.carrier, a.experimental)
        print("hybrid texture package prepared: %s (%d carriers; %s)" % (
            os.path.abspath(a.output), info["hybrid_fixture"]["carrier_count"], info["carrier"]["profile_id"]))
        print("BO7 not launched; package not installed; original BO3 geometry is not included")
    elif a.cmd in ("make", "test"):
        if not a.camo:
            raise RuntimeError("say which BO7 camo to change: --camo <name>")
        if a.cmd == "make" and len(a.what) != 2:
            raise RuntimeError("make needs a name and a picture")
        d = make(one, a.what[1], a.camo, a.slots, a.size) if a.cmd == "make" else make_test(a.camo)
        print("%s: %d slots, %s MB, preview %s" % (d["name"], len(d["slots"]), d["memory_mb"], os.path.join(MADE, d["name"], "preview.png")))
    elif a.cmd == "check":
        c = check(one or "")
        for k, t in c:
            print("%s  %s" % (k, t))
        return 1 if any(k == "STOP" for k, _ in c) else 0
    elif a.cmd == "install":
        print("in the game: " + install(one or ""))
    elif a.cmd == "restore":
        print("removed: " + (", ".join(restore(one)) or "nothing, no camo of ours was in the game"))
    elif a.cmd == "names":
        known = [n for n in sorted(T.jload(NAMES, {})) if not one or one.lower() in n]
        print("\n".join(known) or "none yet: they come out of the first Capability Lab match")
    else:
        live = installed()
        for d in packs():
            print("%-24s changes %-30s %2d slots  %s" % (d["name"], d["camo"], len(d["slots"]), "IN THE GAME" if d["name"] in live else ""))
        if not packs():
            print("no camos made yet")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except RuntimeError as e:
        print("STOP: %s" % e)
        sys.exit(1)
