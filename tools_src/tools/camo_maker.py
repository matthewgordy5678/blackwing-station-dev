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
