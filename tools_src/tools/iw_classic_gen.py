r"""iw_classic_gen.py - "Target: CoD4 / CoD2" for the Blackwing makers (12-01, claude-cod-coverage).

Call of Duty 4 (IW3, 2007) and Call of Duty 2 (IW2, 2005) have official Mod Tools (Radiant .map, menudef .menu, GSC,
.str localized strings, soundalias .csv) but NO zombies mode: these targets are MULTIPLAYER content only.
ONE module for both (IW2 / IW3 share the formats; IW4x / IW5 are script-only clients: t6iw_target.py, other agent).

    map_maker    map    map_source\bw_<project>.map   the Map Maker layout through the WaW export, then:
                        zombie spawners / zones / doors / buy triggers / zombie prefabs dropped, the zombie map's
                        player + respawn spots -> mp_dm_spawn / mp_tdm_spawn_allies / _axis + mp_global_intermission
    menu_maker   menu   ui_mp\bw_menu_<tab>.menu + bw_menu.txt + maps\mp\_bw_menu_maker.gsc (MP handler)
    weapon_maker guns   maps\mp\_bw_guns.gsc (precache + give by dvar) + guns.csv (our guns -> stock MP guns)
    text_maker   text   english\localizedstrings\blackwing.str
    sound_maker  sound  soundaliases\blackwing_sounds.csv + sound\blackwing\*.wav

    py -3.12 tools\iw_classic_gen.py <map|menu|guns|text|sound|all> --game cod4|cod2|both [--project KEY] [--out DIR]

Output: D:\zm_bo7_staging\cod4_export | cod2_export\<kind>\  (env BW_IWCLASSIC_EXPORT_OUT moves both roots).
UNVERIFIED: neither game nor its Mod Tools is installed on this PC (2026-12-01). CoD2's Radiant text is assumed to be
the same iwmap brush format minus the layer lines; nothing was compiled or played. Never writes into a game folder.
"""
import argparse
import os
import re
import shutil
import sys
import tempfile
import zlib

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
import oldcod_target as OT  # noqa: E402
import oldcod_content_gen as OC  # noqa: E402

GAMES = ("cod4", "cod2")
SHORT = {"cod4": "CoD4", "cod2": "CoD2"}
GAME_TITLE = {"cod4": "Call of Duty 4: Modern Warfare (IW3) multiplayer", "cod2": "Call of Duty 2 (IW2) multiplayer"}
DEFAULT_OUT = {"cod4": r"D:\zm_bo7_staging\cod4_export", "cod2": r"D:\zm_bo7_staging\cod2_export"}
KIND_OF_TOOL = {"map_maker": "map", "menu_maker": "menu", "weapon_maker": "guns", "text_maker": "text",
                "sound_maker": "sound", "voice_maker": "voice", "character_maker": "character"}
KINDS = ("map", "menu", "guns", "text", "sound", "voice", "character")

# stock MP guns per class (the games' own weapon files; nothing is copied)
GUNS = {
    "cod4": {"pistol": ["beretta_mp", "colt45_mp", "usp_mp", "deserteagle_mp"],
             "smg": ["mp5_mp", "uzi_mp", "ak74u_mp", "p90_mp", "skorpion_mp"],
             "ar": ["m16_mp", "ak47_mp", "m4_mp", "g3_mp", "g36c_mp", "m14_mp", "mp44_mp"],
             "lmg": ["rpd_mp", "saw_mp", "m60e4_mp"], "shotgun": ["winchester1200_mp", "m1014_mp"],
             "sniper": ["m40a3_mp", "remington700_mp", "barrett_mp", "dragunov_mp", "m21_mp"],
             "launcher": ["rpg_mp"], "wonder": ["m60e4_mp"], "melee": ["deserteagle_mp"]},
    "cod2": {"pistol": ["colt_mp", "luger_mp", "webley_mp", "tt30_mp"],
             "smg": ["thompson_mp", "mp40_mp", "ppsh_mp", "sten_mp", "greasegun_mp", "pps42_mp"],
             "ar": ["m1garand_mp", "mp44_mp", "bar_mp", "svt40_mp", "g43_mp", "m1carbine_mp"],
             "lmg": ["bren_mp", "bar_mp"], "shotgun": ["shotgun_mp"],
             "sniper": ["springfield_mp", "kar98k_sniper_mp", "mosin_nagant_sniper_mp", "enfield_scope_mp"],
             "launcher": ["shotgun_mp"], "wonder": ["bren_mp"], "melee": ["colt_mp"]},
}
CLASS_WORDS = [("pistol", ("pi_", "pistol", "dl44", "dc17", "revolver")), ("smg", ("sm_", "smg")),
               ("lmg", ("lm_", "lmg", "z6", "mg")), ("shotgun", ("sh_", "shotgun", "scatter")),
               ("sniper", ("sn_", "sniper", "dmr", "dm_", "dc15x", "crossbow", "bowcaster")),
               ("launcher", ("la_", "launcher", "rocket")), ("wonder", ("ww_", "ray", "wonder")), ("melee", ("me_", "saber", "knife"))]


def norm_game(g):
    g = str(g or "").strip().lower().replace(" ", "")
    g = {"iw3": "cod4", "cod4mw": "cod4", "iw2": "cod2"}.get(g, g)
    if g not in GAMES:
        raise ValueError("game must be cod4 or cod2, not %r" % g)
    return g


def out_root(game):
    base = os.environ.get("BW_IWCLASSIC_EXPORT_OUT")
    return os.path.join(base, game + "_export") if base else DEFAULT_OUT[game]


def out_dir(game, kind, clean=True):
    root = os.path.abspath(out_root(game))
    d = os.path.abspath(os.path.join(root, kind))
    if os.path.commonpath([root, d]) != root or d == root:
        raise RuntimeError("refusing to write outside the export root: " + d)
    if clean and os.path.isdir(d):
        shutil.rmtree(d)
    os.makedirs(d, exist_ok=True)
    return d


def verified_label(game):
    try:
        import game_targets as GT
        s = GT.status(game)
    except Exception:  # noqa: BLE001
        s = {"verified": False, "installed": False, "where": ""}
    if s["verified"]:
        return "VERIFIED-READY (Mod Tools found at %s; output still not compiled by this tool)" % s["where"]
    return "UNVERIFIED (%s and its Mod Tools are not installed on this PC: built from the documented formats only)" \
        % GAME_TITLE[game]


def lint(text, game, extra=()):
    probs = OT.lint_gsc(text, "waw", extra_known=set(OC.EXTRA_KNOWN) | set(extra))
    if re.search(r"_zombiemode|get_players\s*\(", OT.strip_gsc(text)):
        probs.append("zombie-mode call in an MP script")
    if probs:
        raise RuntimeError("generated GSC failed the IW2/IW3 lint: " + "; ".join(probs))
    return text


# ---------------------------------------------------------------- MAP
SPAWN_TN = re.compile(r"(initial_spawn_points|player_respawn_point|_respawn_spots)$")
DROP_TN = re.compile(r"^(zombie_|door_|start_spawners|zone_|bw_|weapon_upgrade|vending_|audio_bump|exterior_goal)")


def split_entities(text):
    """iwmap text -> (head lines, [entity text blocks]) - blocks keep their brushes"""
    lines = text.splitlines()
    head, ents, cur, depth = [], [], None, 0
    for ln in lines:
        s = ln.strip()
        if cur is None:
            if s == "{":
                cur, depth = [ln], 1
            elif not s.startswith("// entity"):
                head.append(ln)
            continue
        cur.append(ln)
        if s == "{":
            depth += 1
        elif s == "}":
            depth -= 1
            if depth == 0:
                ents.append(cur)
                cur = None
    return head, ents


def ent_keys(block):
    keys, depth = {}, 0
    for ln in block:
        s = ln.strip()
        if s == "{":
            depth += 1
            continue
        if s == "}":
            depth -= 1
            continue
        m = re.match(r'^"([^"]+)"\s+"([^"]*)"$', s)
        if m and depth == 1:
            keys[m.group(1)] = m.group(2)
    return keys


def mp_from_zombie_map(text, game):
    """WaW zombie map text -> (MP map text, counts)"""
    head, ents = split_entities(text)
    out, spawns, counts = [], [], {}
    keep_cls = {"worldspawn", "misc_model", "script_model", "script_brushmodel", "light", "info_null", "func_group",
                "reflection_probe", "info_player_start"}
    for b in ents:
        k = ent_keys(b)
        cls, tn = k.get("classname", ""), k.get("targetname", "")
        if cls == "script_struct" and SPAWN_TN.search(tn):
            spawns.append((k.get("origin", "0 0 0"), k.get("angles", "0 0 0")))
            continue
        if cls == "info_player_start":
            spawns.insert(0, (k.get("origin", "0 0 0"), k.get("angles", "0 0 0")))
            continue
        drop = cls not in keep_cls or (tn and DROP_TN.search(tn)) or (game == "cod2" and cls == "reflection_probe")
        if cls == "worldspawn":
            drop = False
        counts["dropped_" + cls if drop else "kept_" + cls] = counts.get("dropped_" + cls if drop else "kept_" + cls, 0) + 1
        if not drop:
            out.append(b)
    if not spawns:
        spawns = [("0 0 16", "0 0 0")]
    seen, uniq = set(), []
    for o, a in spawns:
        if o not in seen:
            seen.add(o)
            uniq.append((o, a))
    new = []
    x, y, z = (float(v) for v in uniq[0][0].split()[:3])
    new.append({"classname": "mp_global_intermission", "origin": "%g %g %g" % (x, y, z + 96), "angles": uniq[0][1]})
    for i, (o, a) in enumerate(uniq):
        x, y, z = (float(v) for v in o.split()[:3])
        o2 = "%g %g %g" % (x, y, z + 1)
        new.append({"classname": "mp_dm_spawn", "origin": o2, "angles": a})
        new.append({"classname": "mp_tdm_spawn", "origin": o2, "angles": a})
        if game == "cod4":
            new.append({"classname": "mp_tdm_spawn_allies_start" if i % 2 == 0 else "mp_tdm_spawn_axis_start",
                        "origin": o2, "angles": a})
    counts["mp_spawns"] = len(uniq)
    lines = ["iwmap 4"] + ([ln for ln in head if ln.strip() and ln.strip() != "iwmap 4"] if game == "cod4" else [])
    n = 0
    for b in out:
        lines.append("// entity %d" % n)
        lines += b
        n += 1
    for e in new:
        lines.append("// entity %d" % n)
        lines.append("{")
        lines += ['"%s" "%s"' % kv for kv in e.items()]
        lines.append("}")
        n += 1
    return "\n".join(lines) + "\n", counts


MP_MAP_GSC = r"""// mp_bw_@@KEY@@.gsc - map script for the Blackwing Map Maker export (@@TITLE@@). Generated @@STAMP@@ by
// tools/iw_classic_gen.py. UNVERIFIED.
main()
{
    maps\mp\_load::main();
    game["allies"] = "@@ALLIES@@";
    game["axis"] = "@@AXIS@@";
@@EXTRA@@
}
"""


def export_map(game, d, project=None, **_kw):
    import export_to_oldcod as EX
    import export_to_bo3 as X3
    import port_bo3_map_oldcod as PORT
    if not project:
        raise ValueError("map: --project <Map Maker project key or .json> is needed")
    tmp = tempfile.mkdtemp(prefix="bw_iwc_")
    try:
        source_project, source_path = X3.load_project(project)
        gkey = game + "_model"
        target_props = [p for p in source_project.get("props", []) if p.get(gkey)]
        # Keep target-native Asset Hub model rows out of the intermediate WaW conversion;
        # they are written below as target-specific misc_model entities instead.
        source_project = dict(source_project, props=[p for p in source_project.get("props", []) if not p.get(gkey)])
        source_dir = os.path.join(tmp, "source")
        out_dir = os.path.join(tmp, "intermediate")
        os.makedirs(source_dir, exist_ok=True)
        os.makedirs(out_dir, exist_ok=True)
        source_copy = os.path.join(source_dir, os.path.basename(source_path))
        OT.write_json(source_copy, source_project)
        r = EX.export(source_copy, "waw", out=out_dir, log=lambda *a: None)
        with open(r["map"], encoding="utf-8") as fh:
            text = fh.read()
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    mp, counts = mp_from_zombie_map(text, game)
    if target_props:
        blocks = []
        for index, prop in enumerate(target_props, 1):
            model = str(prop.get(gkey) or "").strip()
            if not model:
                continue
            pos = prop.get("pos") or (0, 0, 0)
            if not isinstance(pos, (list, tuple)) or len(pos) < 3:
                raise ValueError("Asset Hub prop %s has an invalid position." % prop.get("id", index))
            block = ["// Blackwing Asset Hub prop %d" % index, "{",
                     '"classname" "misc_model"', '"model" "%s"' % model,
                     '"origin" "%s"' % PORT.fvec(pos),
                     '"angles" "0 %s 0"' % PORT.fmt(prop.get("yaw", 0) or 0)]
            scale = float(prop.get("scale", 1.0) or 1.0)
            if abs(scale - 1.0) > 1e-3:
                block.append('"modelscale" "%s"' % PORT.fmt(scale))
            block.append("}")
            blocks.extend(block)
        if blocks:
            mp = mp.rstrip() + "\n" + "\n".join(blocks) + "\n"
            counts["asset_hub_model_props"] = len(target_props)
    key = re.sub(r"[^a-z0-9_]", "_", r["key"].lower())
    name = "mp_bw_" + key
    OT.write_text(os.path.join(d, "map_source", name + ".map"), mp)
    extra = ('    game["attackers"] = "allies";\n    game["defenders"] = "axis";\n    maps\\mp\\_compass::setupMiniMap("compass_map_%s");'
             % name) if game == "cod4" else '    setCullFog(0, 8000, 0.7, 0.85, 1.0, 0);'
    gsc = (MP_MAP_GSC.replace("@@KEY@@", key).replace("@@TITLE@@", GAME_TITLE[game]).replace("@@STAMP@@", OT.stamp())
           .replace("@@ALLIES@@", "marines" if game == "cod4" else "american")
           .replace("@@AXIS@@", "opfor" if game == "cod4" else "german").replace("@@EXTRA@@", extra))
    OT.write_text(os.path.join(d, "maps", "mp", name + ".gsc"), lint(gsc, game, {"setCullFog"}))
    zone = ("col_map_mp,maps/mp/%s.d3dbsp\nrawfile,maps/mp/%s.gsc\nimpactfx,%s\nsound,common,%s,!all_mp\n" % (name, name, name, name)
            if game == "cod4" else "(CoD2: no zone file - pack maps\\mp\\%s.bsp + .gsc + .arena into a .iwd)\n" % name)
    OT.write_text(os.path.join(d, "zone_source", name + ".csv"), zone)
    if game == "cod2":
        OT.write_text(os.path.join(d, "mp", name + ".arena"),
                      '{\n\tmap\t\t"%s"\n\tlongname\t"BLACKWING %s"\n\tgametype\t"dm tdm sd hq ctf"\n}\n' % (name, key.upper()))
    OT.write_json(os.path.join(d, "export_counts.json"), counts)
    OT.write_text(os.path.join(d, "README.txt"), OC.readme("Blackwing MP map for " + GAME_TITLE[game], GAME_TITLE[game],
                  verified_label(game), [
        "Map Maker project %s -> map_source\\%s.map (multiplayer: no zombies mode in %s)." % (r["key"], name, SHORT[game]),
        "Zombie spawners, zones, doors, buy triggers and zombie prefabs were dropped; every zombie player / respawn spot",
        "became mp_dm_spawn + mp_tdm_spawn + a team start (%d spots) and one mp_global_intermission." % counts["mp_spawns"],
        "1. Copy map_source\\%s.map to <%s root>\\map_source\\ and open it in Radiant." % (name, SHORT[game]),
        "2. Walls / floors carry placeholder materials (caulk / our names): retexture with %s materials." % SHORT[game],
        "3. Compile BSP + lights (+ reflections on CoD4), %s." % (
            "build the fast file with zone_source\\%s.csv" % name if game == "cod4" else "pack the .bsp, .gsc and mp\\%s.arena into a .iwd" % name),
        "4. maps\\mp\\%s.gsc is the map script." % name,
        "", "Counts: " + ", ".join("%s %d" % kv for kv in sorted(counts.items()))]))
    return {"map": name, "spawns": counts["mp_spawns"], "counts": counts}


# ---------------------------------------------------------------- MENU
def export_menu(game, d, layout=None, **_kw):
    import menu_maker_core as M
    L = M.normalize(layout or M.load_layout())
    menus, mlist, names = M.gen_oldcod_menus(L, "waw")
    inc = '#include "ui/menudef.h"' if game == "cod4" else '#include "ui_mp/menudef.h"'
    files = []
    for fn, text in menus.items():
        text = text.replace('#include "ui/menudef.h"', inc).replace("World at War", SHORT[game]).replace("WAW tab", "%s tab" % SHORT[game])
        probs = [p for p in M.menu_problems(text, names) if "menudef.h" not in p]
        if probs:
            raise RuntimeError("%s: %s" % (fn, probs))
        files.append(OT.write_text(os.path.join(d, "ui_mp", "scriptmenus", fn), text))
    OT.write_text(os.path.join(d, "ui_mp", "scriptmenus", "bw_menu.txt"),
                  mlist.replace("ui/", "ui_mp/scriptmenus/").replace("(WAW)", "(%s)" % SHORT[game]))
    gsc = M.gen_oldcod_gsc(L, "waw")
    gsc = (gsc.replace("World at War", SHORT[game]).replace("WAW menu handler", "%s menu handler" % SHORT[game])
           .replace("maps\\_bw_menu_maker::init(); from your map's main() after _zombiemode::main();",
                    "maps\\mp\\_bw_menu_maker::init(); from the gametype / map main()")
           .replace("get_players()", "bw_players()"))
    gsc = re.sub(r"(\w+(?:\[\w+\])?)\s+maps\\_zombiemode_score::add_to_player_score\(([^;]*)\);", r"\1.score += \2;", gsc)
    gsc += "\nbw_players()\n{\n\treturn GetEntArray(\"player\", \"classname\");\n}\n"
    lint(gsc, game, {"precacheMenu", "spawnStruct", "strTok", "getDvar", "setDvar", "openMenu", "setClientDvar", "iPrintLn",
                     "GetWeaponsListPrimaries", "GiveMaxAmmo", "SetMoveSpeedScale", "Float", "isDefined"})
    files.append(OT.write_text(os.path.join(d, "maps", "mp", "_bw_menu_maker.gsc"), gsc))
    zone = "".join("menufile,ui_mp/scriptmenus/%s.menu\n" % n for n in names) if game == "cod4" else ""
    OT.write_text(os.path.join(d, "README.txt"), OC.readme("Blackwing menu for " + GAME_TITLE[game], GAME_TITLE[game],
                  verified_label(game), [
        "The Menu Maker tabs as script menus (%d) + an MP handler. Rows cycle a dvar / run a command like the WaW build." % len(names),
        "1. Copy ui_mp\\scriptmenus\\*.menu into %s." % ("raw\\ui_mp\\scriptmenus\\ (mod.csv: " + zone.strip().replace("\n", " ; ") + ")"
                                                         if game == "cod4" else "the mod .iwd under ui_mp\\scriptmenus\\"),
        "2. maps\\mp\\_bw_menu_maker.gsc: call maps\\mp\\_bw_menu_maker::init(); from the gametype or map main().",
        "3. Open: bind a key to  openScriptMenu bw_menu open  (or call player bw_menu_open()).",
        "Zombie-only rows (points cheats) give MP score instead."]))
    return {"menus": len(names), "files": len(files)}


# ---------------------------------------------------------------- GUNS
GUNS_GSC = r"""// _bw_guns.gsc - Blackwing Gun Tool list for @@TITLE@@ (@@N@@ stock guns stand in for our @@OURS@@). Generated
// @@STAMP@@ by tools/iw_classic_gen.py. UNVERIFIED. Call maps\mp\_bw_guns::init(); from the gametype / map main().
// dvar bw_gun <index> = every player spawns with that gun (guns.csv lists the index); -1 / unset = stock classes.
#include maps\mp\_utility;

init()
{
    level.bw_guns = [];
@@ROWS@@
    for(i = 0; i < level.bw_guns.size; i++)
        precacheItem(level.bw_guns[i]);
    level thread bw_guns_connect();
}

bw_guns_connect()
{
    for(;;)
    {
        level waittill("connected", player);
        player thread bw_guns_spawn();
    }
}

bw_guns_spawn()
{
    self endon("disconnect");
    for(;;)
    {
        self waittill("spawned_player");
        if(GetDvar("bw_gun") == "")
            continue;
        i = GetDvarInt("bw_gun");
        if(i < 0 || i >= level.bw_guns.size)
            continue;
        self bw_give_gun(level.bw_guns[i]);
    }
}

bw_give_gun(w)
{
    self TakeAllWeapons();
    self GiveWeapon(w);
    self GiveMaxAmmo(w);
    self SwitchToWeapon(w);
}
"""


def gun_class(key, g):
    c = (g.get("bo3_class") or "").lower()
    if c in GUNS["cod4"]:
        return c
    t = (key + " " + (g.get("bo3_id") or "")).lower()
    if g.get("group") == "ww":
        return "wonder"
    for cls, words in CLASS_WORDS:
        if any(w in t for w in words):
            return cls
    return "ar"


def export_guns(game, d, **_kw):
    import zm_oldcod_gen as ZO
    info = ZO.gun_info()
    rows, used = ["our_key,our_name,class,%s_gun" % game], []
    for key, g in sorted(info.items()):
        cls = gun_class(key, g)
        pool = GUNS[game].get(cls) or GUNS[game]["ar"]
        gun = pool[zlib.crc32(key.encode()) % len(pool)]
        rows.append('%s,"%s",%s,%s' % (key, (g.get("our_name") or "").replace('"', "'"), cls, gun))
        if gun not in used:
            used.append(gun)
    used.sort()
    rows.append("")
    rows += ["index,%s_gun" % game] + ["%d,%s" % (i, gname) for i, gname in enumerate(used)]
    body = "\n".join("    level.bw_guns[level.bw_guns.size] = %s;" % OT.gsc_str(gname) for gname in used)
    txt = (GUNS_GSC.replace("@@TITLE@@", GAME_TITLE[game]).replace("@@STAMP@@", OT.stamp()).replace("@@N@@", str(len(used)))
           .replace("@@OURS@@", str(len(info))).replace("@@ROWS@@", body))
    OT.write_text(os.path.join(d, "maps", "mp", "_bw_guns.gsc"), lint(txt, game, {"precacheItem", "TakeAllWeapons"}))
    OT.write_text(os.path.join(d, "guns.csv"), "\n".join(rows) + "\n")
    OT.write_text(os.path.join(d, "README.txt"), OC.readme("Blackwing guns for " + GAME_TITLE[game], GAME_TITLE[game],
                  verified_label(game), [
        "Our %d Gun Tool guns -> %d stock %s MP guns by class (guns.csv). No new gun models / weapon files are made."
        % (len(info), len(used), SHORT[game]),
        "1. maps\\mp\\_bw_guns.gsc -> raw\\maps\\mp\\ (or the mod .iwd); call maps\\mp\\_bw_guns::init(); in the gametype main().",
        "2. +set bw_gun <index> = everyone spawns with that gun (index list at the end of guns.csv).",
        "No Mystery Box / wall-buys / Pack-a-Punch: %s multiplayer has none." % SHORT[game]]))
    return {"guns": len(info), "stock_guns": len(used)}


# ---------------------------------------------------------------- TEXT / SOUND
def export_text(game, d, areas=None, name="blackwing", **_kw):
    doc = OC.strings_doc()
    text, refs, cant = OC.str_file_text(doc.get("strings") or [], name, "Blackwing Text Maker, Target %s (%s)"
                                        % (SHORT[game], OT.stamp()), doc.get("translations") or {}, areas)
    OT.write_text(os.path.join(d, "english", "localizedstrings", name + ".str"), text)
    OT.write_json(os.path.join(d, "string_refs.json"), {k: "&\"%s_%s\"" % (name.upper(), v) for k, v in refs.items()})
    OT.write_text(os.path.join(d, "cant_map.txt"), "\n".join(cant) + "\n")
    OT.write_text(os.path.join(d, "README.txt"), OC.readme("Blackwing text for " + GAME_TITLE[game], GAME_TITLE[game],
                  verified_label(game), [
        "1. english\\localizedstrings\\%s.str -> %s" % (name, "raw\\english\\localizedstrings\\ ; mod.csv: localize,%s" % name
                                                        if game == "cod4" else "the mod .iwd (localizedstrings are read from it)"),
        "2. GSC: iPrintLnBold(&\"%s_<REFERENCE>\"); menus: text \"@%s_<REFERENCE>\"" % (name.upper(), name.upper()),
        "%d strings, %d notes." % (len(refs), len(cant))]))
    return {"strings": len(refs), "cant_map": cant}


def export_sound(game, d, copy_audio=True, **_kw):
    r = OC.export_sound(game, d, family="iw2" if game == "cod2" else "t4", copy_audio=copy_audio, gsc=False)
    OT.write_text(os.path.join(d, "README.txt"), OC.readme("Blackwing sounds for " + GAME_TITLE[game], GAME_TITLE[game],
                  verified_label(game), [
        "1. sound\\blackwing\\*.wav -> %s" % ("raw\\sound\\blackwing\\" if game == "cod4" else "the mod .iwd under sound\\blackwing\\"),
        "2. soundaliases\\blackwing_sounds.csv -> %s" % ("raw\\soundaliases\\ ; mod.csv: sound,blackwing_sounds,,all_mp"
                                                          if game == "cod4" else "the mod .iwd under soundaliases\\"),
        "3. Play: player playLocalSound(\"bw_snd_<slot>\");  (no zombie round hooks in MP)",
        "%d aliases, %d wav, %d notes." % (r["aliases"], r["wav"], len(r["cant_map"]))]))
    return r


def export_voice(game, d, **_kw):
    doc = OC.load_json(os.path.join(OC.DATA, "bo3_hero_vo_lines.json"), {}) or {}
    rows = []
    if isinstance(doc, dict):
        for hero, lines in sorted(doc.items()):
            if isinstance(lines, list):
                for i, ln in enumerate(lines[:16]):
                    alias = "bw_vo_%s_%02d" % (OC.slug(hero), i + 1)
                    rows.append({"name": alias, "file": "blackwing/vo/%s.wav" % alias, "vol": "0.9"})
    if not rows:
        rows = [{"name": "bw_vo_squad_01", "file": "blackwing/vo/bw_vo_squad_01.wav", "vol": "0.9"}]
    csv_txt = OC.alias_csv("iw2" if game == "cod2" else "t4", rows)
    OT.write_text(os.path.join(d, "soundaliases", "blackwing_vo.csv"), csv_txt)
    OT.write_text(os.path.join(d, "README.txt"), OC.readme("Blackwing voice aliases for " + GAME_TITLE[game], GAME_TITLE[game],
                  verified_label(game), [
        "Exported %d plain voice-over sound aliases (no zombie hooks in MP)." % len(rows),
        "Copy soundaliases\\blackwing_vo.csv to raw\\soundaliases\\ (CoD4) or your mod .iwd (CoD2).",
        "Play in MP GSC: player playLocalSound(\"bw_vo_<hero>_01\");"]))
    return {"aliases": len(rows)}


def export_character(game, d, **_kw):
    if game != "cod4":
        raise ValueError("character_maker export is for CoD4 (IW3) only; CoD2 uses stock team models")
    doc = OC.load_json(os.path.join(OC.DATA, "characters", "characters.json"), {}) or {}
    chars = doc.get("characters") if isinstance(doc, dict) else []
    csv_lines = ["id,name,body_model,head_model"]
    for c in (chars or []):
        if isinstance(c, dict):
            cid = OC.slug(c.get("id") or c.get("name") or "hero")
            name = str(c.get("name") or cid).replace('"', "'")
            csv_lines.append('%s,"%s",body_mp_usmc_assault,head_mp_usmc_tactical_mich' % (cid, name))
    gsc = "\n".join([
        "// _bw_heroes.gsc - Blackwing MP character model hook for CoD4 (IW3). Generated %s." % OT.stamp(),
        "#include maps\\mp\\_utility;",
        "#include common_scripts\\utility;",
        "",
        "init()",
        "{",
        "    level thread bw_heroes_connect();",
        "}",
        "",
        "bw_heroes_connect()",
        "{",
        "    while(true)",
        "    {",
        '        level waittill("connected", p);',
        "        p thread bw_heroes_spawn();",
        "    }",
        "}",
        "",
        "bw_heroes_spawn()",
        "{",
        '    self endon("disconnect");',
        "    while(true)",
        "    {",
        '        self waittill("spawned_player");',
        '        m = GetDvar("bw_hero_model");',
        '        if(m != "")',
        "            self SetModel(m);",
        "    }",
        "}",
    ]) + "\n"
    OT.write_text(os.path.join(d, "maps", "mp", "_bw_heroes.gsc"), lint(gsc, game))
    OT.write_text(os.path.join(d, "heroes.csv"), "\n".join(csv_lines) + "\n")
    OT.write_text(os.path.join(d, "README.txt"), OC.readme("Blackwing characters for " + GAME_TITLE[game], GAME_TITLE[game],
                  verified_label(game), [
        "Exported %d hero rows (heroes.csv) + maps\\mp\\_bw_heroes.gsc." % len(chars or []),
        "Custom xmodels come from Asset Hub / Cross-Game Porter (128-bone IW3 limit).",
        "Set +set bw_hero_model <xmodel_name> to apply on spawn."]))
    return {"characters": len(chars or [])}


# ---------------------------------------------------------------- entry
def export(kind, game, out=None, say=print, **kw):
    game = norm_game(game)
    if kind not in KINDS:
        raise ValueError("kind must be one of %s" % ", ".join(KINDS))
    if out:
        os.environ["BW_IWCLASSIC_EXPORT_OUT"] = out
    d = out_dir(game, kind)
    fn = {"map": export_map, "menu": export_menu, "guns": export_guns, "text": export_text,
          "sound": export_sound, "voice": export_voice, "character": export_character}[kind]
    r = dict(fn(game, d, **kw) or {}, out=d, game=game, kind=kind, verified=verified_label(game))
    OT.write_json(os.path.join(d, "export_report.json"), {k: v for k, v in r.items() if k != "cant_map"})
    say("%s %s -> %s" % (SHORT[game], kind, d))
    return r


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("kind", choices=KINDS + ("all",))
    ap.add_argument("--game", default="both", help="cod4 | cod2 | both")
    ap.add_argument("--project", help="map: Map Maker project key or .json")
    ap.add_argument("--out", help="export root (default D:\\zm_bo7_staging)")
    a = ap.parse_args(argv)
    games = GAMES if a.game == "both" else (a.game,)
    kinds = KINDS if a.kind == "all" else (a.kind,)
    bad = 0
    for g in games:
        for k in kinds:
            if k == "map" and not a.project:
                if a.kind == "all":
                    continue
            try:
                export(k, g, out=a.out, **({"project": a.project} if k == "map" else {}))
            except Exception as e:  # noqa: BLE001
                bad += 1
                print("FAILED %s %s: %s" % (g, k, e))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
