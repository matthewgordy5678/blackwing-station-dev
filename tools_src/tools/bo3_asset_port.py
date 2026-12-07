"""bo3_asset_port.py - take BO3 assets of our maps and make them work in BO7 (main pc helper BO3 ASSET PORT, 11-29).

The Map Maker (tools\\map_maker.pyw) and every other tool call ONE function:

    import bo3_asset_port as BAP
    r = BAP.port_asset("zm_outbreak_autumn_barrel")            # any BO3 model / material / image / sound name
    r["paths"]["A"]  -> {"status": "ready", "bo7_model": "decor_barrel_wood_01", "scale": .82, "yaw": 0, "offset": [..],
                          "score": .90, "reason": "...", "alternates": [...], "host": "zm_sat_firefly"}
    r["paths"]["B"]  -> texture re-skin: what Kronos can / cannot override for it (+ the staged test)
    r["paths"]["C"]  -> the source files + the open-format copy (.glb) a future real-model loader needs
    r["paths"]["D"]  -> sounds: the BO3 file + the Kronos Assets\\Audio name it would take
    r["best"]        -> "A" | "D" | ... : the path that works TODAY

Other calls: map_table(map) (rows of the per-map table), coverage(map), texture_test_stage()/install()/uninstall()/
status(), bo7_named_images(), xhash(name) (the image hash Kronos and the game use).

WHAT KRONOS v1.42 CAN DO (read from XINPUT9_1_0.dll, 11-29, see docs\\bo3_asset_port.md):
  * images: every PNG in kronos\\Assets\\Images and mods\\*\\images becomes a GfxImage whose hash is
    XHash(file name without .png) = FNV-1a 64 from 0x47F5817A5EF961BA, lower case, '\\'->'/', bit 63 cleared
    (DLL 0x1800CB3D0). The SAME hash the game uses for its images (checked against GrayWolf's fnv1a_v2_ximages.wni).
  * a detour on exe+0x3A516E0 (the asset lookup beside DB_FindXAssetHeader) answers type 14 (image) lookups with
    the Kronos image of that hash. So any engine code that LOOKS UP an image by hash gets ours (UI does: proven).
  * there is NO "hash_<hex>" form for images (audio has one), so only images whose NAME we know can be targeted.
    Every albedo / normal map of every BO7 prop and body we exported (8,216 hashes) is UNNAMED in every name list
    we have; the named ones are layer masks (_m0_v2 ...), thermal maps and a few shared tiles.
Usage (py -3.12):  tools\\bo3_asset_port.py table --map harvest | coverage | port <name> | pack --map harvest
                   tools\\bo3_asset_port.py texture-test stage|install|uninstall|status [--set prop|skin|all]
"""
import argparse
import collections
import csv
import glob
import json
import math
import os
import re
import shutil
import struct
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
try:
    import bw_paths as P
except Exception:  # pragma: no cover
    P = None


def _bw(name, default):
    try:
        return getattr(P, name)() or default
    except Exception:  # noqa: BLE001
        return default


WB = _bw("workbench", os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
KRONOS = _bw("kronos", os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "cod25", "kronos"))
COD25 = _bw("cod25", os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "cod25"))
BO3 = _bw("bo3_project", os.path.join(os.path.expanduser("~"), "Desktop", "zm_battlefront_outbreak", "zm_battlefront_outbreak"))
DATA = os.path.join(WB, "data", "bo3_asset_port")
PM_OUT = os.path.join(WB, "data", "prop_match")
EXPORT = _bw("map_export", "")                   # read only (BO3 rooms / models as OBJ + PNG)
GW_OUT = _bw("graywolf_out", "")                 # GrayWolf exports (BO7 + BO3 stock), read only here
PACK = _bw("bo3_pack", "")                       # Path C output (big files stay off the workbench)
KR_IMAGES = os.path.join(KRONOS, "Assets", "Images")
KR_AUDIO = os.path.join(KRONOS, "Assets", "Audio")
LOG = os.path.join(COD25, "poi_reg.log")

MAPS = {
    "harvest": dict(host="zm_sat_firefly", theme="harvest", bo3="zm_harvest_feast",
                    zpkg=["zone_source/zm_harvest_feast_models.zpkg"]),
    "mustafar": dict(host="zm_sat_hornet", theme="mustafar", bo3="zm_battlefront_mustafar", zpkg=[],
                     map_models=True, map_actor_models=True),   # WIRING-019b: on for Mustafar only
    "blackwing": dict(host="zm_sat_ruby", theme="blackwing", bo3="zm_battlefront_outbreak", zpkg=[]),
}
# Stock BO3 prefabs our maps place (their machines): BO7's own machine of the host map stands in (no prop needed)
PREFABS = {
    "vending_bgb_machine_initial_struct": ("host map's own GobbleGum / Augment machine", "machine"),
    "jukeboxprefab": ("music: Assets\\Audio + our menu jukebox (no prop)", "machine"),
    "power_switch": ("host map's power / our GSC trigger on a lever prop", "machine"),
    "vending_weapon_upgrade_spawnable": ("host map's own Pack-a-Punch", "machine"),
}


# ------------------------------------------------------------------------------------------------ hashes
def xhash(name):
    """The image hash Kronos gives <name>.png (DLL 0x1800CB3D0) = the game's own image name hash."""
    h = 0x47F5817A5EF961BA
    for ch in name.lower().replace("\\", "/"):
        h ^= ord(ch)
        h = (h * 0x100000001B3) & 0xFFFFFFFFFFFFFFFF
    return h & 0x7FFFFFFFFFFFFFFF


def audio_hash(name):
    """What Kronos computes for <name>.ogg (shared with the Voice Maker; plain FNV-1a 64)."""
    try:
        import voice_maker_core as V
        return V.fnv64(name)
    except Exception:  # noqa: BLE001
        h = 0xCBF29CE484222325
        for b in name.lower().encode("utf-8"):
            h = ((h ^ b) * 0x100000001B3) & 0xFFFFFFFFFFFFFFFF
        return h


def _jload(p, default=None):
    try:
        with open(p, encoding="utf-8") as f:
            return json.load(f)
    except Exception:  # noqa: BLE001
        return default


# ------------------------------------------------------------------------------------------------ BO3 inventory
_INVC = {}


def _map_models(path):
    """(classname, model) for every top-level entity with a "model" key in a Radiant .map (brush blocks skipped)."""
    out, depth, cur = [], 0, None
    for line in open(path, encoding="utf-8", errors="replace"):
        s = line.strip()
        if s == "{":
            depth += 1
            if depth == 1:
                cur = {}
        elif s == "}":
            if depth == 1 and cur is not None and "model" in cur:
                out.append((cur.get("classname", ""), cur["model"]))
            depth -= 1
        elif depth == 1:
            m = re.match(r'"([^"]+)"\s+"([^"]*)"', s)
            if m:
                cur[m.group(1)] = m.group(2)
    return out


# placeholder / test models that stay out of every shipped map (MUSTAFAR-REFS-013: Claude 1 decision 2026-12-07)
NOT_SHIPPED = {"c_zom_test_body1"}


def bo3_inventory(mapkey):
    if mapkey not in _INVC:
        _INVC[mapkey] = _bo3_inventory(mapkey)
    return _INVC[mapkey]


def _bo3_inventory(mapkey):
    """Every BO3 asset the map uses: placed models (room.json), zone-listed models (zpkg), prefabs, brush materials.
    -> {name: {"kind": "model"|"prefab"|"material", "placements": n, "from": [...], "rooms": [...]}}"""
    inv = collections.OrderedDict()

    def add(name, kind, src, n=1, room=None):
        e = inv.setdefault(name, dict(kind=kind, placements=0, sources=[], rooms=[]))
        e["placements"] += n
        if src not in e["sources"]:
            e["sources"].append(src)
        if room and room not in e["rooms"]:
            e["rooms"].append(room)

    root = os.path.join(EXPORT, mapkey)
    for rj in sorted(glob.glob(os.path.join(root, "rooms", "*", "room.json"))):
        d = _jload(rj, {}); r = os.path.basename(os.path.dirname(rj))
        for m in d.get("models", []):
            add(m["model"], "model", "placed (.map)", 1, r)
        for p in d.get("prefabs", []) or []:
            nm = p.get("prefab") if isinstance(p, dict) else str(p)
            nm = os.path.splitext(os.path.basename(nm or ""))[0]
            if nm:
                add(nm, "prefab", "prefab (.map)", 1, r)
    summ = _jload(os.path.join(root, "map_summary.json"), {}) or {}
    for p in (summ.get("stats") or {}).get("prefabs", []):
        nm = os.path.splitext(os.path.basename(p))[0]
        if nm not in inv:
            add(nm, "prefab", "prefab (.map)", 1)
    for z in MAPS[mapkey]["zpkg"]:
        p = os.path.join(BO3, z)
        if os.path.isfile(p):
            for line in open(p, encoding="utf-8", errors="replace"):
                if line.startswith("xmodel,"):
                    nm = line.strip().split(",", 1)[1]
                    if nm not in inv:
                        add(nm, "model", "zone (script-spawned)", 0)
                    elif "zone (script-spawned)" not in inv[nm]["sources"]:
                        inv[nm]["sources"].append("zone (script-spawned)")
    # MUSTAFAR-WIRING-019b: models placed in the BO3 .map but not in the room export. OPT-IN per map (MAPS[...]["map_models"]),
    # because on Harvest / Blackwing they are wallbuy display structs that the room export already handles another way.
    # Actor spawners (AI models, e.g. zombie_wolf on the dog spawner) are a separate opt-in ("map_actor_models"): an AI is not
    # placed geometry. Prefabs and NOT_SHIPPED names stay out.
    if MAPS[mapkey].get("map_models"):
        mp = os.path.join(BO3, "map_source", "zm", MAPS[mapkey]["bo3"] + ".map")
        for cls, nm in (_map_models(mp) if os.path.isfile(mp) else ()):
            if nm.lower().endswith(".map") or "/" in nm or nm in NOT_SHIPPED or nm in inv:
                continue
            if cls.startswith("actor_") and not MAPS[mapkey].get("map_actor_models"):
                continue
            add(nm, "model", "placed (.map, not in the room export)", 0)
    cat = _jload(os.path.join(PM_OUT, "bo3_catalog_%s.json" % mapkey), {}) or {}
    for nm, d in (cat.get("materials") or {}).items():
        add(nm, "material", "brush material (.map)", 0)
        inv[nm]["area_sqft"] = d.get("area_sqft")
    return inv


# ------------------------------------------------------------------------------------------------ Path A
_MATCH = {}


def _match(mapkey):
    if mapkey not in _MATCH:
        m = MAPS[mapkey]
        _MATCH[mapkey] = _jload(os.path.join(PM_OUT, "%s_on_%s.json" % (mapkey, m["host"])), {}) or {}
    return _MATCH[mapkey]


PART_WORDS = dict(cat="category", aspect="proportions", size="size", sil="silhouette", colour="colour",
                  kind="material", theme="theme", name="name")


def reason_of(r):
    """Plain words for a prop_match score."""
    parts = r.get("parts") or {}
    b3, b7 = r.get("bo3") or {}, r.get("bo7") or {}
    good = [PART_WORDS[k] for k, v in sorted(parts.items(), key=lambda kv: -kv[1]) if v >= 0.8 and k in PART_WORDS]
    weak = [PART_WORDS[k] for k, v in sorted(parts.items(), key=lambda kv: kv[1]) if v < 0.45 and k in PART_WORDS]
    bits = []
    if b3.get("category"):
        bits.append("%s -> %s" % (b3.get("category"), b7.get("category")) if b3.get("category") != b7.get("category")
                    else "same category (%s)" % b3.get("category"))
    if good:
        bits.append("good " + ", ".join(good[:4]))
    if weak:
        bits.append("weak " + ", ".join(weak[:3]))
    if r.get("dE") is not None:
        bits.append("colour diff %.0f" % r["dE"])
    if r.get("forced"):
        bits.append("hand pick (overrides)")
    return "; ".join(bits)


def _bo7_catalog(host):
    try:
        import prop_match as PMX
        return PMX.load_bo7(host)
    except Exception:  # noqa: BLE001
        return []


def _describe_source(name, mapkey):
    """prop_match-style description (size, silhouette, colour) of a BO3 model from its OBJ or xmodel_export."""
    import prop_match as PMX
    for path, reader in ((os.path.join(EXPORT, mapkey, "models", name + ".obj"), PMX.read_obj),
                         (_xmodel_export_path(name), read_xmodel_export)):
        if path and os.path.isfile(path):
            try:
                d = PMX.describe(reader(path), name)
                d["category"] = PMX.bo3_category(name)
                return d
            except Exception:  # noqa: BLE001
                pass
    return None


def substitute_unmatched(name, mapkey, limit=4):
    """Path A for a model prop_match has not matched (zone-only / script-spawned): same scorer, own geometry."""
    import prop_match as PMX
    m = MAPS[mapkey]
    d3 = _describe_source(name, mapkey)
    if not d3:
        return None
    cands = _bo7_catalog(m["host"])
    tok = PMX.tokens(name)
    res = [r for r in (PMX.score_pair(d3, tok, p, m["theme"]) for p in cands) if r]
    res.sort(key=lambda r: -r["score"])
    if not res:
        return None
    best = dict(res[0])
    best["bo3"] = dict(category=d3["category"], kind=d3["kind"], size=d3["size"], rgb=d3.get("rgb"))
    p7 = next((p for p in cands if p["name"] == best["bo7_model"]), {})
    best["bo7"] = dict(category=p7.get("category"), kind=p7.get("kind"), size=p7.get("size"), themes=p7.get("themes"))
    best["offset"] = PMX.offset_for(d3, p7, best["scale"], best["yaw"]) if p7.get("lo") else [0, 0, 0]
    best["alternates"] = [dict(bo7_model=r["bo7_model"], score=r["score"], scale=r["scale"], yaw=r["yaw"])
                          for r in res[1:limit + 1]]
    best["computed"] = "bo3_asset_port (prop_match scorer, live)"
    return best


_LIVE = {}


def path_a(name, mapkey=None):
    maps = [mapkey] if mapkey else list(MAPS)
    for mk in maps:
        mt = _match(mk)
        r = (mt.get("models") or {}).get(name)
        if r and r.get("bo7_model"):
            return dict(status="ready", map=mk, host=MAPS[mk]["host"], bo7_model=r["bo7_model"], scale=r.get("scale"),
                        yaw=r.get("yaw"), offset=r.get("offset"), score=r.get("score"), reason=reason_of(r),
                        alternates=r.get("alternates", [])[:4], source="data\\prop_match\\%s_on_%s.json" % (mk, MAPS[mk]["host"]))
        mat = (mt.get("materials") or {}).get(name)
        if mat:
            pk = (mat.get("picks") or [{}])[0]
            pick = pk.get("bo7_model")
            return dict(status="ready" if pick else "partial", map=mk, host=MAPS[mk]["host"], kind="surface",
                        bo7_model=pick, score=pk.get("score"),
                        reason="brush %s (%s, %.0f sq ft): BO7 %s panel as the visual over invisible collision tiles; "
                               "colour diff %s" % (mat.get("surface"), mat.get("kind"), mat.get("area_sqft") or 0,
                                                   pk.get("thin_axis") and "flat" or "", pk.get("dE")),
                        alternates=[dict(bo7_model=p.get("bo7_model"), score=p.get("score")) for p in (mat.get("picks") or [])[1:4]])
    for rx, (bo7, sc, why) in RULES:
        if re.search(rx, name):
            mapkey = mapkey or next((mk for mk in MAPS if name in bo3_inventory(mk)), None)
            return dict(status="ready", map=mapkey, host=MAPS[mapkey]["host"] if mapkey else None, bo7_model=bo7,
                        scale=1.0, yaw=0, offset=[0, 0, 0], score=sc, reason=why, source="bo3_asset_port RULES")
    for mk in maps:
        inv = bo3_inventory(mk)
        e = inv.get(name)
        if not e:
            continue
        if e["kind"] == "prefab":
            what, _c = PREFABS.get(name, ("host map's own machine", "machine"))
            return dict(status="ready", map=mk, host=MAPS[mk]["host"], bo7_model=None, score=0.9,
                        reason="BO3 prefab (machine): " + what)
        key = "%s|%s" % (name, mk)
        if not _LIVE:
            _LIVE.update(_jload(os.path.join(DATA, "live_matches.json"), {}) or {})
            _LIVE.setdefault("_", 1)
        if key not in _LIVE:
            _LIVE[key] = substitute_unmatched(name, mk)
            try:
                os.makedirs(DATA, exist_ok=True)
                with open(os.path.join(DATA, "live_matches.json"), "w", encoding="utf-8") as f:
                    json.dump(_LIVE, f, indent=0)
            except OSError:
                pass
        r = _LIVE[key]
        if r:
            return dict(status="ready", map=mk, host=MAPS[mk]["host"], bo7_model=r["bo7_model"], scale=r["scale"],
                        yaw=r["yaw"], offset=r.get("offset"), score=r["score"], reason=reason_of(r),
                        alternates=r["alternates"], source=r["computed"])
        r = name_only_match(name, mk)
        if r:
            return r
        return dict(status="missing", map=mk, reason="no geometry source found to measure it (no OBJ, no xmodel_export)")
    return dict(status="unknown", reason="not used by Harvest / Mustafar / Blackwing")


# Functional stand-ins: things BO7 already has as a working object (score = how well it does the same job).
RULES = [
    (r"_machine_(?!z_mod)", ("sat_zm_machine_wunderfizz_fxanim", 0.7,
                             "perk machine -> BO7 Der Wunderfizz machine (loads in every mode); our perks are sold "
                             "through our perk / augment scripts, the BO3 cabinet look is lost")),
    (r"^zm_outbreak_chalk_", (None, 0.6, "wall-buy chalk decal -> our wall-buy GSC marks the spot (BO7 has no decal "
                                        "spawn; a Kronos image can only show in the HUD prompt)")),
]


ADJ = {"vintage", "open", "lid", "lrg", "large", "small", "sml", "med", "old", "new", "worn", "dirty", "clean",
       "cai", "hallway", "short", "long", "top", "side", "left", "right", "full", "empty"}


def name_only_match(name, mapkey):
    """Last resort: no geometry to measure, so pick by category + name words + theme (score capped at 0.5)."""
    try:
        import prop_match as PMX
    except Exception:  # noqa: BLE001
        return None
    m = MAPS[mapkey]
    cat3 = PMX.bo3_category(name)
    tok = PMX.tokens(name) - ADJ                       # nouns decide ("book", "jar"), not "vintage" / "open"
    best = None
    for p in _bo7_catalog(m["host"]):
        th = PMX.theme_score(p["themes"], m["theme"])
        if th is None:
            continue
        cat = 1.0 if p["category"] == cat3 else 0.0
        nm = len(tok & PMX.tokens(p["name"])) / max(1, len(tok))
        s = 0.5 * (0.35 * cat + 0.5 * nm + 0.15 * th)
        if best is None or s > best[0]:
            best = (s, p, cat, nm)
    if not best or best[0] < 0.15:
        return None
    s, p, cat, nm = best
    return dict(status="ready", map=mapkey, host=m["host"], bo7_model=p["name"], scale=1.0, yaw=0, offset=[0, 0, 0],
                score=round(s, 3), reason="NAME ONLY (no BO3 geometry here): %s, %d%% name words, theme ok; check by eye"
                % ("same category " + cat3 if cat else "category %s->%s" % (cat3, p["category"]), 100 * nm),
                source="bo3_asset_port name_only_match")


# ------------------------------------------------------------------------------------------------ Path B
# Named BO7 images Kronos can target (a PNG with this exact name replaces it, IF the engine looks it up).
TEST_SETS = {
    "prop": [
        dict(name="decor_training_target_01_m0_v2", size=(256, 256), pattern="checker_bw",
             used_by="decor_training_target_01_big (firefly zone; Forge spawn list, Zombies firefly)",
             slot="0x61 layer mask (m0)", look="black/white squares on the target's surface layer"),
        dict(name="fence_garden_metal_set_m0_v2", size=(512, 512), pattern="checker_bw",
             used_by="fence_garden_metal_06 (our Harvest layer spawns it twice on firefly: zm_blackwing_harvest_feast.gsc)",
             slot="0x61 layer mask (m0)", look="square pattern on the garden fence paint / rust layer"),
        dict(name="lm_street_trashcan_metal_01_m0_v2", size=(64, 64), pattern="checker_bw",
             used_by="lm_street_trashcan_metal_01 (code_post_gfx, loads on every map; Forge spawn list)",
             slot="0x61 layer mask (m0)", look="square pattern on the metal trash can"),
    ],
    "skin": [
        dict(name="c_zmb_reveal_cloudy_tile", size=(512, 512), pattern="checker_magenta",
             used_by="slots 0x72 + 0x82 of EVERY material of the zombie-type hero bodies we checked: "
                     "c_sat_zmb_hornet_zombie_male_robe_brown (Luke / Mace / Anakin), c_sat_zmb_scarab_zombie_male_hood "
                     "(Obi-Wan), c_sat_zmb_farm_zombie_overalls_male_heavy_white (Clone Trooper Ph II 2017, Stormtrooper FU), "
                     "c_sat_zmb_dlc3_zombie_light_armor_helmet (Stormtrooper 2005); also every BO7 zombie",
             slot="0x72/0x82 layer noise (reveal / blood layer)", look="magenta squares on the robe / zombie skin"),
        dict(name="c_sat_zmb_hornet_zombie_heavy_vest_thermalmap", size=(256, 256), pattern="checker_bw",
             used_by="robe body vest (m/c_sat_zmb_hornet_zombie_heavy_vest_brown) slot 0x05",
             slot="0x05 thermal map", look="only through a THERMAL optic: squares on the vest"),
        dict(name="c_t10_pl_base_male_body_hand_m0_v2", size=(256, 256), pattern="checker_bw",
             used_by="operator world-body hands (azure operators); third-person / other players only",
             slot="0x61 layer mask (m0)", look="square pattern on an operator's hands (not first-person arms)"),
    ],
}


def _test_dir():
    return os.path.join(DATA, "texture_test")


def _make_png(spec, path):
    from PIL import Image, ImageDraw
    w, h = spec["size"]
    im = Image.new("RGBA", (w, h), (0, 0, 0, 255))
    dr = ImageDraw.Draw(im)
    cell = max(2, w // 8)
    on = (255, 0, 255, 255) if spec["pattern"] == "checker_magenta" else (255, 255, 255, 255)
    for y in range(0, h, cell):
        for x in range(0, w, cell):
            if (x // cell + y // cell) % 2 == 0:
                dr.rectangle([x, y, x + cell - 1, y + cell - 1], fill=on)
    im.save(path)


def texture_test_stage():
    """Write the test PNGs to data\\bo3_asset_port\\texture_test\\files (NOT installed). Returns the plan dict."""
    d = _test_dir(); fd = os.path.join(d, "files")
    os.makedirs(fd, exist_ok=True)
    plan = dict(made=time.strftime("%Y-%m-%d %H:%M"), install_to=KR_IMAGES, sets={})
    for set_name, specs in TEST_SETS.items():
        rows = []
        for s in specs:
            p = os.path.join(fd, s["name"] + ".png")
            _make_png(s, p)
            rows.append(dict(s, size=list(s["size"]), file=p, hash="%016x" % xhash(s["name"])))
        plan["sets"][set_name] = rows
    with open(os.path.join(d, "plan.json"), "w", encoding="utf-8") as f:
        json.dump(plan, f, indent=1)
    return plan


def _plan():
    p = _jload(os.path.join(_test_dir(), "plan.json"))
    return p or texture_test_stage()


def _sets(which):
    plan = _plan()
    names = list(plan["sets"]) if which in (None, "all") else [which]
    return [r for n in names for r in plan["sets"].get(n, [])]


def texture_test_install(which="all"):
    """Copy the staged PNGs into kronos\\Assets\\Images (backup first). They take effect at the NEXT BO7 launch."""
    rows = _sets(which)
    targets = [os.path.join(KR_IMAGES, r["name"] + ".png") for r in rows]
    clash = [t for t in targets if os.path.exists(t)]
    if clash:
        raise RuntimeError("already there (not ours?), nothing copied: " + ", ".join(clash))
    bid = None
    try:
        import bw_backup
        bid = bw_backup.backup(targets, "bo3_asset_port_texture_test", tool="bo3_asset_port",
                               note="texture override test: these files did not exist before")
    except Exception as e:  # noqa: BLE001
        bid = "backup failed: %s" % e
    done = []
    for r, t in zip(rows, targets):
        shutil.copyfile(r["file"], t)
        done.append(t)
    with open(os.path.join(_test_dir(), "installed.json"), "w", encoding="utf-8") as f:
        json.dump(dict(time=time.strftime("%Y-%m-%d %H:%M"), files=done, backup=bid), f, indent=1)
    return dict(installed=done, backup=bid)


def texture_test_uninstall():
    """Delete exactly the files texture_test_install copied (and only if they are still our test PNGs)."""
    inst = _jload(os.path.join(_test_dir(), "installed.json"), {}) or {}
    names = {os.path.basename(r["file"]): r["file"] for r in _sets("all")}
    removed, kept = [], []
    for t in inst.get("files") or [os.path.join(KR_IMAGES, n) for n in names]:
        b = os.path.basename(t)
        if not os.path.isfile(t):
            continue
        src = names.get(b)
        if src and os.path.isfile(src) and open(src, "rb").read() == open(t, "rb").read():
            os.remove(t); removed.append(t)
        else:
            kept.append(t)
    return dict(removed=removed, kept_not_ours=kept)


def texture_test_status():
    """Installed? Loaded by Kronos at the last launch (poi_reg.log 'images: <name> texture ...')?"""
    log = ""
    try:
        log = open(LOG, encoding="utf-8", errors="replace").read()
    except OSError:
        pass
    out = []
    for r in _sets("all"):
        t = os.path.join(KR_IMAGES, r["name"] + ".png")
        m = re.search(r"images: %s texture ([0-9a-f]{8})" % re.escape(r["name"]), log)
        out.append(dict(name=r["name"], installed=os.path.isfile(t), loaded_last_launch=bool(m),
                        texture=m.group(1) if m else None, look=r["look"]))
    return out


def bo7_named_images(refresh=False):
    """{image name: {"hash", "semantics", "models", "zones"}} for every BO7 image whose NAME is known (GrayWolf
    exports). Only these can be replaced through Kronos Assets\\Images today."""
    cache = os.path.join(DATA, "bo7_named_images.json")
    if not refresh:
        c = _jload(cache)
        if c:
            return c
    out = {}
    for mj in glob.glob(os.path.join(GW_OUT, "*", "bo7", "models", "*", "*.materials.json")):
        zone = os.path.relpath(mj, GW_OUT).split(os.sep)[0]
        model = os.path.basename(os.path.dirname(mj))
        d = _jload(mj, {}) or {}
        for m in d.get("materials", []):
            for s in m.get("sources", []):
                b = os.path.basename(s["path"])[:-4]
                if b.startswith("ximage_"):
                    continue
                e = out.setdefault(b, dict(hash="%016x" % xhash(b), semantics=[], models=[], zones=[], materials=[]))
                for k, v in (("semantics", s["semantic"]), ("models", model), ("zones", zone), ("materials", m["name"])):
                    if v not in e[k] and len(e[k]) < 12:
                        e[k].append(v)
    os.makedirs(DATA, exist_ok=True)
    with open(cache, "w", encoding="utf-8") as f:
        json.dump(out, f, indent=0, sort_keys=True)
    return out


def path_b(name, mapkey=None):
    """Texture re-skin view of a BO3 asset: which BO7 images its stand-in uses and whether any can be targeted."""
    a = path_a(name, mapkey)
    target = a.get("bo7_model")
    named = []
    if target:
        idx = bo7_named_images()
        named = sorted(n for n, e in idx.items() if any(m.endswith(target) for m in e["models"]))
    tex = _bo3_textures(name, mapkey)
    return dict(status="blocked" if not named else "mask_only",
                bo3_textures=tex[:8],
                bo7_target=target,
                targetable_bo7_images=named[:12],
                reason=("The stand-in's colour maps are unnamed hashes; Kronos v1.42 only replaces images by NAME, so "
                        "no BO3 texture can be put on it today." if not named else
                        "Only layer masks / thermal maps of the stand-in have known names (not its colour map)."),
                needs=("Kronos: accept Assets\\Images\\hash_<16 hex>.png like Assets\\Audio already does; then the "
                       "staged texture test decides whether world materials pick the override up."))


def _bo3_textures(name, mapkey=None):
    out = []
    for mk in ([mapkey] if mapkey else list(MAPS)):
        mtl = os.path.join(EXPORT, mk, "models", name + ".mtl")
        if os.path.isfile(mtl):
            for line in open(mtl, encoding="utf-8", errors="replace"):
                if line.split(None, 1)[0:1] in (["map_Kd"], ["map_Bump"], ["map_bump"], ["norm"]):
                    p = os.path.join(os.path.dirname(mtl), line.split(None, 1)[1].strip())
                    if p not in out:
                        out.append(p)
            break
    xe = _xmodel_export_path(name)
    if xe:
        for line in open(xe, encoding="utf-8", errors="replace"):
            if line.startswith("MATERIAL "):
                img = line.rsplit('"', 2)[-2]
                p = _find_texture(img)
                if p and p not in out:
                    out.append(p)
    return out


_TEXIDX = None


def _bo3_texture_slots(name, mapkey=None):
    """Like _bo3_textures, but slot-aware: {material: {"colour": path|None, "normal": path|None}}.

    Colour is map_Kd; normal is map_Bump / map_bump / norm -- the same
    keywords _bo3_textures already collects, kept separate here so path_c
    can hand the normal to write_glb as normalTexture (audit item 8).
    Paths are resolved against the .mtl directory; a missing file stays in
    the dict as a path and the caller checks os.path.isfile before use.
    """
    slots = {}
    for mk in ([mapkey] if mapkey else list(MAPS)):
        mtl = os.path.join(EXPORT, mk, "models", name + ".mtl")
        if os.path.isfile(mtl):
            cur = None
            for line in open(mtl, encoding="utf-8", errors="replace"):
                parts = line.split(None, 1)
                if not parts:
                    continue
                if parts[0] == "newmtl" and len(parts) == 2:
                    cur = parts[1].strip()
                    slots.setdefault(cur, {"colour": None, "normal": None})
                elif cur is not None and len(parts) == 2:
                    p = os.path.join(os.path.dirname(mtl), parts[1].strip())
                    if parts[0] == "map_Kd" and slots[cur]["colour"] is None:
                        slots[cur]["colour"] = p
                    elif parts[0] in ("map_Bump", "map_bump", "norm") and slots[cur]["normal"] is None:
                        slots[cur]["normal"] = p
            break
    return slots


def _find_texture(fname):
    global _TEXIDX
    if _TEXIDX is None:
        _TEXIDX = {}
        for root in (os.path.join(BO3, "texture_assets"), os.path.join(BO3, "model_export")):
            for dp, _dn, fns in os.walk(root):
                for f in fns:
                    _TEXIDX.setdefault(f.lower(), os.path.join(dp, f))
    return _TEXIDX.get(os.path.basename(fname).lower())


# ------------------------------------------------------------------------------------------------ Path C
_XEIDX = None


def _xmodel_export_path(name):
    global _XEIDX
    if _XEIDX is None:
        _XEIDX = {}
        # MUSTAFAR-REFS-013/PROPS-017: recurse and match the extension case-insensitively; also the Mod Tools model_export
        for root in (os.path.join(BO3, "model_export"), _modtools_model_export()):
            for dp, _dn, fs in (os.walk(root) if root and os.path.isdir(root) else ()):
                for f in fs:
                    if f.lower().endswith(".xmodel_export"):
                        k = f[:-len(".xmodel_export")].lower()
                        _XEIDX.setdefault(k, os.path.join(dp, f))
                        if k.endswith("_lod0"):
                            _XEIDX.setdefault(k[:-len("_lod0")], os.path.join(dp, f))
    return _XEIDX.get(name.lower())


_XBIDX = None


def _modtools_model_export():
    """The BO3 Mod Tools model_export folder (read only)."""
    r = _bw("bo3_modtools", "") or "D:/SteamLibrary/steamapps/common/Call of Duty Black Ops III 455130"
    return os.path.join(r, "model_export")


def _xmodel_bin_path(name):
    """A Mod Tools .xmodel_bin for the name (lod0 preferred), or None."""
    global _XBIDX
    if _XBIDX is None:
        _XBIDX = {}
        root = _modtools_model_export()
        for dp, _dn, fs in (os.walk(root) if os.path.isdir(root) else ()):
            for f in fs:
                if f.lower().endswith(".xmodel_bin"):
                    k = f[:-len(".xmodel_bin")].lower()
                    if k.endswith("_lod0"):
                        _XBIDX[k[:-len("_lod0")]] = os.path.join(dp, f)
                    else:
                        _XBIDX.setdefault(k, os.path.join(dp, f))
    return _XBIDX.get(name.lower())


def read_xmodel_bin(path):
    """Mod Tools .xmodel_bin -> prop_match mesh list (inches, Z up). Winding is checked against the stored vertex normals
    and flipped when most faces disagree (Mod Tools props: all disagree). Colour map: <material>_c.tif next to it -> PNG
    beside the pack (write_glb embeds PNG only). Verified in MUSTAFAR-PROPS-017 on kiosk / radio / zombie_wolf."""
    import xmodel_bin_reader as XB
    m = XB.read(path, to_cm=False)
    d = os.path.dirname(path)
    out = []
    for me in m["meshes"]:
        idx = me.get("indices") or []
        if not idx:
            continue
        p, n = me["positions"], me.get("normals") or []
        tris = [tuple(idx[i:i + 3]) for i in range(0, len(idx) - 2, 3)]
        agree = 0
        for a, b, c in (tris if n else ()):
            u = [p[b][k] - p[a][k] for k in range(3)]; v = [p[c][k] - p[a][k] for k in range(3)]
            g = (u[1] * v[2] - u[2] * v[1], u[2] * v[0] - u[0] * v[2], u[0] * v[1] - u[1] * v[0])
            agree += sum(g[k] * (n[a][k] + n[b][k] + n[c][k]) for k in range(3)) > 0
        if n and agree < len(tris) / 2:
            tris = [(a, c, b) for a, b, c in tris]
        mat = me.get("material") or "?"
        fs = os.listdir(d)
        c = [f for f in fs if f.lower().endswith("_c.tif") and mat.lower().replace("mtl_", "") in f.lower()] or             [f for f in fs if f.lower().endswith("_c.tif")]
        tex = None
        if c:
            tex = os.path.join(PACK or d, "_tex", os.path.splitext(c[0])[0] + ".png")
            if not os.path.isfile(tex):
                from PIL import Image
                os.makedirs(os.path.dirname(tex), exist_ok=True)
                Image.open(os.path.join(d, c[0])).convert("RGBA").save(tex)
        out.append(dict(pos=p, uv=me.get("uvs") or [(0.5, 0.5)] * len(p), tris=tris, mat=mat, tex=tex, alpha="opaque", vflip=False))
    return out


def read_xmodel_export(path):
    """CoD xmodel_export (text, VERSION 6/7) -> prop_match mesh list (one mesh per material)."""
    verts, mats, meshes = [], {}, {}
    cur_tri = None; tri_v = []
    lines = open(path, encoding="utf-8", errors="replace").read().splitlines()
    i, n = 0, len(lines)
    while i < n:
        s = lines[i].strip()
        if s.startswith("OFFSET ") and cur_tri is None and verts is not None and lines[i - 1].strip().startswith("VERT "):
            verts.append(tuple(float(x) for x in s[7:].replace(",", " ").split()[:3]))
        elif s.startswith("TRI "):
            if cur_tri is not None and len(tri_v) == 3:
                meshes.setdefault(cur_tri, []).append(tri_v)
            cur_tri = int(s.split()[2]); tri_v = []
        elif cur_tri is not None and s.startswith("VERT "):
            tri_v.append([int(s.split()[1]), (0.0, 0.0)])
        elif cur_tri is not None and s.startswith("UV ") and tri_v:
            u, v = s.split()[2:4]
            tri_v[-1][1] = (float(u), float(v))
        elif s.startswith("NUMOBJECTS"):
            if cur_tri is not None and len(tri_v) == 3:
                meshes.setdefault(cur_tri, []).append(tri_v)
            cur_tri = None
        elif s.startswith("MATERIAL "):
            parts = re.findall(r'"([^"]*)"', s)
            mats[int(s.split()[1])] = (parts[0], parts[-1] if len(parts) > 2 else "")
        i += 1
    out = []
    for mi, tris in meshes.items():
        uv, tuv, tl = [], [], []
        for t in tris:
            base = len(uv)
            for _vi, u in t:
                uv.append(u)
            tl.append(tuple(t[k][0] for k in range(3)))
            tuv.append((base, base + 1, base + 2))
        mname, img = mats.get(mi, ("default", ""))
        out.append(dict(pos=verts, uv=uv, tris=tl, tuv=tuv, mat=mname, tex=_find_texture(img) if img else None,
                        alpha="opaque", vflip=False))
    return out


def write_glb(meshes, path, embed_textures=True):
    """Minimal glTF 2.0 binary writer (positions, UVs, one primitive per material, PNG textures embedded).
    Inches -> metres, Z-up -> Y-up (glTF), so Blender / any viewer opens it at the right size."""
    bin_chunks, views, accessors, prims, materials, images, textures = [], [], [], [], [], [], []
    off = 0

    def add_view(data, target=None):
        nonlocal off
        pad = (-len(data)) % 4
        bin_chunks.append(data + b"\0" * pad)
        v = dict(buffer=0, byteOffset=off, byteLength=len(data))
        if target:
            v["target"] = target
        views.append(v); off += len(data) + pad
        return len(views) - 1

    img_index = {}
    for m in meshes:
        if not m["tris"]:
            continue
        pos, uvs, idx = [], [], []
        for ti, t in enumerate(m["tris"]):
            for k in range(3):
                p = m["pos"][t[k]]
                pos.append((p[0] * 0.0254, p[2] * 0.0254, -p[1] * 0.0254))
                try:
                    u, v = m["uv"][m["tuv"][ti][k]]
                except (IndexError, KeyError):
                    u, v = 0.0, 0.0
                uvs.append((u, 1.0 - v if m.get("vflip") else v))
                idx.append(len(pos) - 1)
        pb = struct.pack("<%df" % (len(pos) * 3), *[c for p in pos for c in p])
        ub = struct.pack("<%df" % (len(uvs) * 2), *[c for q in uvs for c in q])
        ib = struct.pack("<%dI" % len(idx), *idx)
        lo = [min(p[k] for p in pos) for k in range(3)]; hi = [max(p[k] for p in pos) for k in range(3)]
        accessors.append(dict(bufferView=add_view(pb, 34962), componentType=5126, count=len(pos), type="VEC3", min=lo, max=hi))
        pa = len(accessors) - 1
        accessors.append(dict(bufferView=add_view(ub, 34962), componentType=5126, count=len(uvs), type="VEC2"))
        ua = len(accessors) - 1
        accessors.append(dict(bufferView=add_view(ib, 34963), componentType=5125, count=len(idx), type="SCALAR"))
        ia = len(accessors) - 1
        mat = dict(name=m["mat"], pbrMetallicRoughness=dict(metallicFactor=0.0, roughnessFactor=0.8), doubleSided=True)
        tex = m.get("tex")
        if embed_textures and tex and os.path.isfile(tex) and tex.lower().endswith(".png"):
            if tex not in img_index:
                images.append(dict(bufferView=add_view(open(tex, "rb").read()), mimeType="image/png", name=os.path.basename(tex)))
                textures.append(dict(source=len(images) - 1))
                img_index[tex] = len(textures) - 1
            mat["pbrMetallicRoughness"]["baseColorTexture"] = dict(index=img_index[tex])
        # Audit item 8 (glb_normal_maps): carry the normal map as
        # normalTexture on the same UV set as the base colour. PNG only,
        # like the base colour above; supplied via mesh["normal_tex"] by
        # prop_match.read_obj (map_Bump) or by path_c below. A missing /
        # non-PNG normal simply leaves the slot off -- never invented.
        ntex = m.get("normal_tex")
        if embed_textures and ntex and os.path.isfile(ntex) and ntex.lower().endswith(".png"):
            if ntex not in img_index:
                images.append(dict(bufferView=add_view(open(ntex, "rb").read()), mimeType="image/png", name=os.path.basename(ntex)))
                textures.append(dict(source=len(images) - 1))
                img_index[ntex] = len(textures) - 1
            mat["normalTexture"] = dict(index=img_index[ntex])
        materials.append(mat)
        prims.append(dict(attributes=dict(POSITION=pa, TEXCOORD_0=ua), indices=ia, material=len(materials) - 1))
    if not prims:
        raise ValueError("no triangles")
    gl = dict(asset=dict(version="2.0", generator="bo3_asset_port.py"), scene=0, scenes=[dict(nodes=[0])],
              nodes=[dict(mesh=0, name=os.path.splitext(os.path.basename(path))[0])], meshes=[dict(primitives=prims)],
              accessors=accessors, bufferViews=views, buffers=[dict(byteLength=off)], materials=materials)
    if images:
        gl["images"] = images; gl["textures"] = textures
    js = json.dumps(gl, separators=(",", ":")).encode()
    js += b" " * ((-len(js)) % 4)
    binb = b"".join(bin_chunks)
    total = 12 + 8 + len(js) + 8 + len(binb)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as f:
        f.write(struct.pack("<III", 0x46546C67, 2, total))
        f.write(struct.pack("<II", len(js), 0x4E4F534A)); f.write(js)
        f.write(struct.pack("<II", len(binb), 0x004E4942)); f.write(binb)
    return path


def path_c(name, mapkey=None, convert=False):
    """Where the real BO3 model lives + its open-format copy. convert=True writes the .glb into bw_paths.bo3_pack()."""
    import prop_match as PMX
    src, reader, kind = None, None, None
    for mk in ([mapkey] if mapkey else list(MAPS)):
        p = os.path.join(EXPORT, mk, "models", name + ".obj")
        if os.path.isfile(p):
            src, reader, kind, mapkey = p, PMX.read_obj, "obj (map export)", mk
            break
    if not src and _xmodel_export_path(name):
        src, reader, kind = _xmodel_export_path(name), read_xmodel_export, "xmodel_export (BO3 project model_export)"
    if not src:
        st = PMX.bo3_stock_cast(name) if hasattr(PMX, "bo3_stock_cast") else None
        if st:
            src, reader, kind = st, PMX.read_cast, "cast (GrayWolf export of the BO3 game files)"
    if not src and _xmodel_bin_path(name):
        src, reader, kind = _xmodel_bin_path(name), read_xmodel_bin, "xmodel_bin (BO3 Mod Tools model_export)"
    tex = _bo3_textures(name, mapkey)
    out = dict(status="missing", source=src, source_kind=kind, textures=tex, glb=None,
               missing=[], loader_needs="BO7 XModel + XModelSurfs + XSurface + Material built in memory (no public "
               "tool; see docs\\real_geometry_roadmap.md (b)), or a public ZoneTool for BO7")
    if not src:
        out["missing"].append("no geometry source (not in the map export, model_export or the BO3 game-file exports)")
        return out
    glb = os.path.join(PACK, mapkey or "shared", "models", name + ".glb")
    out["glb"] = glb if os.path.isfile(glb) else None
    out["status"] = "source_ready" if out["glb"] else "source_found"
    if not tex:
        out["missing"].append("colour map not found next to the source")
    if convert and not out["glb"]:
        try:
            meshes = reader(src)
            # Audit item 8 (glb_normal_maps): carry the .mtl normal map
            # (map_Bump / map_bump / norm) into the GLB as normalTexture.
            # prop_match.read_obj already sets mesh["normal_tex"] from the
            # .mtl; this covers readers that do not (xmodel_export / cast).
            slots = _bo3_texture_slots(name, mapkey)
            normals = {m: s.get("normal") for m, s in slots.items() if s.get("normal")}
            mats = {m.get("mat") for m in meshes}
            single = next(iter(normals.values())) if len(normals) == 1 and len(mats) == 1 else None
            for m in meshes:
                if not m.get("normal_tex"):
                    cand = normals.get(m.get("mat")) or single
                    if cand and os.path.isfile(cand) and cand.lower().endswith(".png"):
                        m["normal_tex"] = cand
            write_glb(meshes, glb)
            out["glb"] = glb; out["status"] = "source_ready"
        except Exception as e:  # noqa: BLE001
            out["missing"].append("glb convert failed: %s" % e)
    return out


def build_pack(mapkey, log=print):
    """Path C for a whole map: .glb per model + manifest.json in <bo3_pack>\\<map>."""
    inv = bo3_inventory(mapkey)
    man = dict(map=mapkey, made=time.strftime("%Y-%m-%d %H:%M"), units="glb: metres, Y up (converted from BO3 inches, Z up)",
               models={})
    for nm, e in inv.items():
        if e["kind"] != "model":
            continue
        r = path_c(nm, mapkey, convert=True)
        man["models"][nm] = r
        log("%-45s %s" % (nm, r["status"]))
    os.makedirs(os.path.join(PACK, mapkey), exist_ok=True)
    with open(os.path.join(PACK, mapkey, "manifest.json"), "w", encoding="utf-8") as f:
        json.dump(man, f, indent=1)
    return man


# ------------------------------------------------------------------------------------------------ Path D
_ALIASES = None


def _aliases():
    """BO3 sound aliases of the project: name -> (FileSpec, csv)."""
    global _ALIASES
    if _ALIASES is None:
        _ALIASES = {}
        for p in sorted(glob.glob(os.path.join(BO3, "sound", "aliases", "*.csv"))):
            try:
                with open(p, encoding="utf-8", errors="replace", newline="") as f:
                    for row in csv.DictReader(f):
                        nm = (row.get("Name") or "").strip()
                        if nm and not nm.startswith("#") and nm not in _ALIASES:
                            _ALIASES[nm] = ((row.get("FileSpec") or "").strip(), os.path.basename(p))
            except OSError:
                pass
    return _ALIASES


def _sound_file(spec):
    if not spec:
        return None
    for root in [os.path.join(BO3, "sound_assets")] + ([os.path.join(_bw("bo3_root", ""), "sound_assets")] if _bw("bo3_root", "") else []):
        p = os.path.join(root, spec)
        if os.path.isfile(p):
            return p
    return None


def path_d(name, bo7_alias=None):
    """Sound route: BO3 alias -> its WAV -> the Kronos Assets\\Audio file name that replaces a BO7 sound.
    The BO7 sound to replace is chosen by the Sound Maker (tools\\sound_maker.pyw) / the caller (bo7_alias)."""
    spec, csvf = _aliases().get(name, (None, None))
    wav = _sound_file(spec)
    out = dict(status="missing", bo3_alias=name if spec is not None else None, alias_csv=csvf, wav=wav,
               bo7_alias=bo7_alias, kronos_file=None,
               how="Kronos replaces a BO7 sound by hash: Assets\\Audio\\<bo7 alias>.ogg or hash_<16 hex>.ogg "
                   "(voice_maker_core.fnv64). Converting WAV -> OGG and picking the BO7 alias is the Sound Maker's job.")
    if spec is None:
        out["reason"] = "not a BO3 sound alias of the project"
        return out
    if not wav:
        out["status"] = "no_file"; out["reason"] = "alias found, WAV missing (%s)" % spec
        return out
    out["status"] = "ready" if bo7_alias else "needs_bo7_alias"
    if bo7_alias:
        out["kronos_file"] = "hash_%016x.ogg" % audio_hash(bo7_alias)
    return out


def map_sounds(mapkey):
    """BO3 sounds a map names (map3/sheets/sounds.json for Harvest; the alias CSVs otherwise)."""
    if mapkey == "harvest":
        d = _jload(os.path.join(BO3, "map3", "sheets", "sounds.json"), []) or []
        return [r.get("id") for r in d if r.get("id")]
    if mapkey == "mustafar":
        return [n for n in _aliases() if "mus" in n.lower() or "lava" in n.lower()]
    return [n for n, (s, c) in _aliases().items() if c == "zm_outbreak_aliases.csv" and not n.startswith("wpn_")]


# ------------------------------------------------------------------------------------------------ the API
def port_asset(bo3_name, map=None, convert=False):  # noqa: A002 - "map" reads naturally for callers
    """THE call for the Map Maker. One BO3 asset name -> every path's answer + the one that works today."""
    mk = map if map in MAPS else None
    a = path_a(bo3_name, mk)
    d = path_d(bo3_name)
    sheet_sound = a["status"] == "unknown" and any(bo3_name in map_sounds(m) for m in (["harvest", "mustafar"] if not mk else [mk]))
    kind = "sound" if (d["bo3_alias"] or sheet_sound) and a["status"] in ("unknown", "missing") else (a.get("kind") or "model")
    if kind == "sound" and not d["bo3_alias"]:
        d.update(status="no_file", reason="named in the map's sound sheet, but no BO3 alias / WAV yet (placeholder)")
    res = dict(name=bo3_name, kind=kind, map=a.get("map") or mk, paths={})
    if kind == "sound":
        res["paths"]["D"] = d
        res["best"] = "D" if d["status"] in ("ready", "needs_bo7_alias") else None
        return res
    res["paths"]["A"] = a
    res["paths"]["B"] = path_b(bo3_name, mk)
    res["paths"]["C"] = path_c(bo3_name, mk, convert=convert)
    res["best"] = "A" if a["status"] == "ready" else None
    return res


def map_table(mapkey):
    """Rows for the per-map table: BO3 asset, BO7 stand-in, score, reason, + B/C status."""
    rows = []
    for nm, e in bo3_inventory(mapkey).items():
        a = path_a(nm, mapkey)
        c = path_c(nm, mapkey) if e["kind"] == "model" else dict(status="n/a")
        rows.append(dict(bo3=nm, kind=e["kind"], placements=e["placements"], sources="+".join(e["sources"]),
                         bo7=a.get("bo7_model") or "", score=a.get("score"), reason=a.get("reason", ""),
                         path_a=a["status"], path_b="blocked (unnamed BO7 colour maps)", path_c=c["status"]))
    return rows


def write_table(mapkey):
    rows = map_table(mapkey)
    os.makedirs(DATA, exist_ok=True)
    base = os.path.join(DATA, "%s_assets" % mapkey)
    with open(base + ".json", "w", encoding="utf-8") as f:
        json.dump(dict(map=mapkey, host=MAPS[mapkey]["host"], made=time.strftime("%Y-%m-%d %H:%M"), rows=rows), f, indent=1)
    with open(base + ".csv", "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]) if rows else ["bo3"])
        w.writeheader(); w.writerows(rows)
    return base + ".json", rows


def coverage(mapkey, sounds=True):
    """Share of the map's assets each path handles TODAY (by distinct asset and by placement)."""
    rows = map_table(mapkey)
    tot = len(rows); place = sum(max(1, r["placements"]) for r in rows)
    a = [r for r in rows if r["path_a"] == "ready"]
    c = [r for r in rows if r["path_c"] in ("source_found", "source_ready")]
    out = dict(map=mapkey, assets=tot, placements=place,
               A_assets=len(a), A_pct=round(100.0 * len(a) / tot, 1) if tot else 0,
               A_placements_pct=round(100.0 * sum(max(1, r["placements"]) for r in a) / place, 1) if place else 0,
               B_pct=0.0, B_note="0% recoloured today: Kronos replaces images by name and every BO7 colour map is unnamed",
               C_assets=len(c), C_pct=round(100.0 * len(c) / max(1, sum(1 for r in rows if r["kind"] == "model")), 1),
               A_quality=dict(good_0_7=sum(1 for r in a if (r["score"] or 0) >= 0.7),
                              fair_0_5=sum(1 for r in a if 0.5 <= (r["score"] or 0) < 0.7),
                              weak=sum(1 for r in a if (r["score"] or 0) < 0.5)),
               by_kind=dict(collections.Counter(r["kind"] for r in rows)))
    if sounds:
        snd = map_sounds(mapkey)
        ok = [s for s in snd if path_d(s)["status"] in ("ready", "needs_bo7_alias")]
        out.update(D_sounds=len(snd), D_with_file=len(ok), D_pct=round(100.0 * len(ok) / len(snd), 1) if snd else 0)
    return out


# ------------------------------------------------------------------------------------------------ CLI
def main(argv=None):
    ap = argparse.ArgumentParser(description="BO3 -> BO7 asset port")
    sp = ap.add_subparsers(dest="cmd")
    p = sp.add_parser("port"); p.add_argument("name"); p.add_argument("--map"); p.add_argument("--convert", action="store_true")
    p = sp.add_parser("table"); p.add_argument("--map", default="harvest")
    p = sp.add_parser("coverage"); p.add_argument("--map", default="all")
    p = sp.add_parser("pack"); p.add_argument("--map", default="harvest")
    p = sp.add_parser("named-images"); p.add_argument("--refresh", action="store_true")
    p = sp.add_parser("texture-test"); p.add_argument("action", choices=["stage", "install", "uninstall", "status"])
    p.add_argument("--set", default="all", choices=["all", "prop", "skin"])
    a = ap.parse_args(argv)
    if a.cmd == "port":
        print(json.dumps(port_asset(a.name, a.map, a.convert), indent=1))
    elif a.cmd == "table":
        path, rows = write_table(a.map)
        for r in rows:
            print("%-44s %-8s x%-3s -> %-42s %-6s %s" % (r["bo3"], r["kind"], r["placements"], r["bo7"],
                                                     "" if r["score"] is None else "%.2f" % r["score"], r["reason"][:70]))
        print("wrote", path)
    elif a.cmd == "coverage":
        for mk in (list(MAPS) if a.map == "all" else [a.map]):
            print(json.dumps(coverage(mk)))
    elif a.cmd == "pack":
        m = build_pack(a.map)
        print(collections.Counter(r["status"] for r in m["models"].values()))
    elif a.cmd == "named-images":
        idx = bo7_named_images(a.refresh)
        print(len(idx), "named BO7 images")
    elif a.cmd == "texture-test":
        fn = dict(stage=lambda: texture_test_stage(), install=lambda: texture_test_install(a.set),
                  uninstall=texture_test_uninstall, status=texture_test_status)[a.action]
        print(json.dumps(fn(), indent=1))
    else:
        ap.print_help()


if __name__ == "__main__":
    main()
