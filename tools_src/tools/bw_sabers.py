r"""The lightsabers of the Weapon Tool: one folder with a weapon manifest per colour (moves, sounds, effects, eight crystals), a dry run, and the
words for the Armory card.

    py -3.12 tools\bw_sabers.py check  [frost ...] [--out <folder>]      dry run: makes the manifest in a folder of its own and shows wired / fallback / missing
    py -3.12 tools\bw_sabers.py crystals                                 dry run of the eight crystals: fields, effect names, models, colours
    py -3.12 tools\bw_sabers.py build  <folder> [frost ...]              the manifests of all ten colours (or the named ones)
    py -3.12 tools\bw_sabers.py status                                   what is really in the game, one line per saber

Only files. It never writes into the game's folder and never starts BO7. The tables are in data/sabers. The recordings and the models are parts of
other games: they stay on this PC and are looked for beside the converted guns (or in the folder BW_SABER_SOUNDS names)."""
import argparse
import json
import os
import re
import shutil
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
PREFIX = "zm_outbreak_saber_held_"
MOD, SCRIPT = "bw_lightsaber_melee", "scripts/zm_blackwing_lightsaber.gsc"
GUNS = os.environ.get("BW_OWN_GUNS") or "E:/zm_bo7_custom_ff/_own_guns/guns"
PLACES = {"tag_weapon": 0.0, "tag_ik_loc_ri": 0.0, "tag_ik_loc_le": -3.0, "tag_flash": 6.0, "tag_blade_start": 6.0, "tag_brass": 1.0, "tag_ads": 7.0}          # inches from the hand along the blade; the tip comes from the mesh


class Stop(Exception):
    pass


def data(name, folder=None):
    own = folder or os.environ.get("BW_SABER_DATA")
    for d in [own] if own else [os.path.join(os.path.dirname(HERE), "data", "sabers"), os.path.join(HERE, "data", "sabers")]:      # the second: inside an EXE
        if os.path.isfile(os.path.join(d, name + ".json")):
            with open(os.path.join(d, name + ".json"), encoding="utf-8") as f:
                return json.load(f)
    raise Stop("The table data/sabers/%s.json is not there." % name)


def recordings():
    return os.environ.get("BW_SABER_SOUNDS") or os.path.join(os.path.dirname(GUNS), "_saber_kit")


def kit(colour, folder=None):
    return {"colour": colour, "prefix": PREFIX, "clips": data("clips", folder), "sounds": data("sounds", folder), "elements": data("elements", folder), "models": data("models", folder), "recordings": recordings()}


def _source(k, work):
    """the converted saber of this colour. The six colours made later are one of the first four with another blade"""
    d = k["elements"]["colours"][k["colour"]]
    src = os.path.join(GUNS, PREFIX + d.get("base", k["colour"]))
    if not os.path.isfile(os.path.join(src, "view.cast")):
        raise Stop("The converted saber is not on this PC: %s" % src)
    if "blade_rgb" not in d:
        return src
    from PIL import Image
    to = os.path.join(work, PREFIX + k["colour"])
    shutil.copytree(src, to, dirs_exist_ok=True)
    n = 0
    for f in os.listdir(os.path.join(to, "textures")):
        if "blade" in f and f.endswith("_col.png"):
            Image.new("RGBA", (16, 16), (*d["blade_rgb"], 255)).save(os.path.join(to, "textures", f))
            n += 1
    if not n:
        raise Stop("No blade picture was found in %s" % src)
    return to


def _sockets(k, src):
    """the hand holds the hilt 6 inches below the emitter. In the world model the blade runs along +X from the hilt's own zero point"""
    c, tip = k["clips"], k["clips"]["blade_to"]
    with open(os.path.join(src, "gun.json"), encoding="utf-8-sig") as f:
        world_tip = float(json.load(f)["model"]["muzzle"][0])
    at = {**PLACES, "tag_blade_tip": tip}
    return {"viewmodel": {s: [h + b * d for h, b in zip(c["hand"], c["blade"])] for s, d in at.items()}, "worldmodel": {s: [world_tip - tip + d, 0.0, 0.0] for s, d in at.items()}}


def build(colour, out, log=print, folder=None):
    """-> the result of bw_port.weapon for one colour"""
    from bw_port import port
    k = kit(colour, folder)
    if colour not in k["elements"]["colours"]:
        raise Stop("There is no saber colour %s (there are: %s)." % (colour, ", ".join(k["elements"]["colours"])))
    work = os.path.join(os.path.abspath(out), "_work", "sabers")
    src = _source(k, work)
    with open(os.path.join(src, "gun.json"), encoding="utf-8-sig") as f:
        facts = json.load(f)["facts"]
    name = PREFIX + colour
    stats = {"clip": facts["clip"], "reserve": facts["reserve"], "rpm": facts["rpm"], "reload_s": facts["reload"], "damage": facts["damage"], "pellets": facts["pellets"]}
    preset = {"name": name, "display": "Lightsaber (%s)" % k["elements"]["colours"][colour]["name"], "archetype": "melee", "view": os.path.join(src, "view.cast"), "world": os.path.join(src, "gun.cast"),
              "licence": "game asset, for this PC only", "stats": stats, "sockets": _sockets(k, src), "melee": k}
    return port.weapon(os.path.join(src, "gun.cast"), out, name=name, preset=preset, log=log)


# --------------------------------------------------------------------------------------------- what the dry run says
def known_effects():
    import fx_stock_check as F
    return {k for k, v in F.parse_db().items() if any("every" in m.lower() and "zombies" in m.lower() for m in v)}


def rows(man, stock=None, models=()):
    """[(group, slot, wired | fallback | MISSING, words)] of one manifest"""
    m, out = man["melee"], []
    for s, c in m["animations"].items():
        out.append(("move", s, "wired" if c["method"] == "source" else "fallback", "%.2f s at %d pictures a second" % (c["seconds"], c["fps"]) if c["path"] else c["bo7"]["donor"] + " stands in"))
    for s, a in m["audio"].items():
        out.append(("sound", s, "wired" if a["method"] == "source" else "fallback", ", ".join("%s (%d ms%s)" % (f["font"], f["ms"], ", loop" if a["loop"] else "") for f in a["files"]) or a["bank"] + " stands in"))
    for s, f in m["vfx"].items():
        there = f["id"] in (stock if f["kind"] == "BO7 effect" else models) if stock is not None else bool(f["id"])
        out.append(("effect", s, f["method"] if there else "MISSING", f["id"]))
    return out


def crystal_rows(man, stock, models):
    """[(crystal, {check: problem or ""})]: fields and colours by the schema, every name against BO7's list and the pack"""
    from bw_port import schema as S
    bad, out = S.problems(man), []
    for k, p in man["elemental_variant"]["presets"].items():
        fx = [p[f] for f in ("light_fx", "impact_fx", "decal_fx", "stay_fx", "end_fx")]
        out.append((k, {"fields": "; ".join(b for b in bad if ".%s" % k in b or b.startswith(k + ".")), "effects": ", ".join(x for x in fx if x not in stock), "ribbon": "" if p["ribbon_model"] in models else p["ribbon_model"],
                        "light": "" if len(p["light_rgb"]) == 3 and all(isinstance(x, int) and 0 <= x <= 255 for x in p["light_rgb"]) and max(p["light_rgb"]) > 0 else str(p["light_rgb"]),
                        "sound": "" if p["sound"]["files"] else "no recording"}))
    return out


# --------------------------------------------------------------------------------------------- the Armory card
def _fresh(p, seen={}):
    """a text of the game, read again only when the file changed"""
    s = os.stat(p)
    if seen.get(p, (None,))[0] != (s.st_mtime_ns, s.st_size):
        with open(p, encoding="utf-8", errors="replace") as f:
            seen[p] = (s.st_mtime_ns, s.st_size), f.read()
    return seen[p][1]


def is_saber(key):
    return key.startswith(PREFIX)


def card(key, kronos, models, on=True, folder=None):
    """the words of one saber as it really is in the game. models = names in the packs that are on; on = is a mod switched on (function or bool)"""
    colour = key[len(PREFIX):]
    e = data("elements", folder)
    d, script = e["colours"].get(colour), os.path.join(kronos, "mods", MOD, *SCRIPT.split("/"))
    live = on(MOD) if callable(on) else on
    try:
        t = re.sub(r"(?m)^\s*//.*$", "", _fresh(script)) if live else ""
    except OSError:
        t = ""
    names = re.findall(r'bwl_sn\["(\w+)"\] = "(\w+)";', t)
    top = os.path.join(kronos, "Assets", "Audio")
    there = {f.lower() for d_ in [top, *(os.path.join(top, x) for x in os.listdir(top))] if os.path.isdir(d_) for f in os.listdir(d_)} if names and os.path.isdir(top) else set()
    gone = [n for n, f in names if f.lower() + ".ogg" not in there]
    fx = set(re.findall(r'bwl_load\("\w+", "(\w+)"\)', t))
    want = {e["light_fx"][d["light_fx"]], *e["base"].values()} if d else set()
    out = ["hands OK" if "bw_v_" + key in models else "no hands yet",
           "sound OK" if names and not gone else "%d of %d sounds" % (len(names) - len(gone), len(names)) if names and len(gone) < len(names) else "no sound yet",
           "fx OK" if t and want and want <= fx and "bw_g_%s_t" % key in models else "no fx yet"]
    if d and re.search(r"bwl_add\([^;]*\"%s\"" % colour, t):
        out += ["moves OK"] if "bwl_path(" in t else ["no moves yet"]
        out.append("crystal: " + e["crystals"][d["crystal"]]["label"])
    return out


def words(key, kronos, models, on=True):
    """card() for the Armory: None = this is no saber, or the lightsaber mod is not in the game, then the Armory's own words are right"""
    if not is_saber(key) or not (on(MOD) if callable(on) else on) or not os.path.isfile(os.path.join(kronos, "mods", MOD, *SCRIPT.split("/"))):
        return None
    try:
        return card(key, kronos, models, on)
    except (Stop, OSError, ValueError, KeyError):
        return None


def main(argv=None):
    ap = argparse.ArgumentParser(prog="bw_sabers", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sp = ap.add_subparsers(dest="cmd", required=True)
    for c in ("check", "crystals", "build", "status"):
        p = sp.add_parser(c)
        if c == "build":
            p.add_argument("out")
        if c in ("check", "crystals"):
            p.add_argument("--out")
        if c in ("check", "build"):
            p.add_argument("colours", nargs="*")
        if c == "status":
            p.add_argument("--kronos")
    o = ap.parse_args(argv)
    try:
        if o.cmd == "status":
            import bw_armory_core as AC
            import kronos_merge_core as K
            g = K.Game(o.kronos) if o.kronos else K.Game()
            sw, models = g.switches(), set()
            for d in g.folders():
                if g.on(d, sw) and os.path.isfile(os.path.join(g.mods, d, "mod.ff")):
                    models |= {n for n in AC.pack_models(os.path.join(g.mods, d)) if "saber" in n}
            for c in data("elements")["colours"]:
                print("%-8s %s" % (c, " · ".join(card(PREFIX + c, g.kronos, models, lambda m: g.on(m, sw)))))
            return 0
        every = list(data("elements")["colours"])
        cs = getattr(o, "colours", None) or (every if o.cmd == "build" else ["frost"])
        out = o.out or tempfile.mkdtemp(prefix="bw_sabers_")
        stock, models, worst = known_effects(), set(data("models")), 0
        for c in cs:
            r = build(c, out, log=lambda *a: None)
            man, q = r["data"], []
            if o.cmd == "crystals":
                for k, tests in crystal_rows(man, stock, models):
                    b = {t: x for t, x in tests.items() if x}
                    worst |= bool(b)
                    print("%-9s %s  %s" % (k, "FAIL" if b else "PASS", "; ".join("%s: %s" % x for x in b.items()) or "fields, 5 effects, ribbon, light, sound"))
            else:
                q = rows(man, stock, models)
                if o.cmd == "check":
                    for g_, s, w, t in q:
                        print("%-7s %-17s %-9s %s" % (g_, s, w, t))
                n = {w: sum(x[2] == w for x in q) for w in ("wired", "fallback", "MISSING")}
                stand = sum(t["state"] != "ok" for t in man["textures"])
                bad = r["result"] != "PASS" or n["MISSING"] or stand
                print("%-8s %s  %d wired, %d fallback, %d missing, %d placeholder pictures%s" % (c, "FAIL" if bad else "PASS", n["wired"], n["fallback"], n["MISSING"], stand, "".join("\n   " + p for p in r["problems"][:9])))
                worst |= bool(bad)
        print("Files: %s (nothing of it was loaded by BO7)" % out)
        return worst
    except (Stop, OSError) as e:
        print("STOPPED: %s" % e, file=sys.stderr)
        return 2
    except Exception as e:                                       # bw_port's own stop, without needing it for the Armory card
        if type(e).__name__ != "PortError":
            raise
        print("STOPPED: %s" % e, file=sys.stderr)
        return 2


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.exit(main())
