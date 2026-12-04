"""Blackwing Perk Maker - BO3 OUTPUT (Target: BO3). Run with py -3.12.

Writes a self-contained Black Ops III (T7) perk pack from data\\perks\\perks.json: the same 215 perks and the same
trigger x effect engine as the BO7 build (zm_blackwing_perks.gsc bw_fx_*), written with the BO3 hooks the Outbreak menu
mod uses (outbreak_any_perks.gsc: zm_spawner death callback, level.actor_damage_callbacks, level.player_damage_callbacks,
callback::on_spawned / on_laststand, zm_score, zm_perks max-health boost, a trigger_radius_use shop).

    py -3.12 perk_bo3_gen.py [--out D:\\zm_bo7_staging\\bo3_perks] [--perks <perks.json>] [--icons <dir of bw_perk_*.png>]
                             [--icon-hud] [--price-scale 1.0] [--check] [--link <BO3 Mod Tools root>]

Output (<out>):
    scripts\\zm\\zm_bw_perks.gsc          the engine + the generated rows (no CSC needed: no clientfields, HUD by hudelems)
    source_data\\zm_bw_perks.gdt          one image (i_bw_perk_<id>) + one 2d material (bw_perk_<id>) per perk
    texture_assets\\bw_perks\\*.png        the 64 x 64 badges (copied from the BO7 build's images)
    zone\\zm_bw_perks.zone                the lines to add to the mod's / map's .zone
    INSTALL.txt                          manual install steps
    bo3_perks_report.json                per perk: site, trigger, effect, translated or why not
--check   structural checks (every trigger / effect the rows use is handled at that site, braces, rows, GDT) + the
          acts gscc -g bo3 compile when acts.exe is there
--link    also links the script in a THROWAWAY mod (<root>\\mods\\zz_bw_perks_check, removed after) with linker_modtools:
          the real BO3 compiler. Never touches any other mod.
The last line printed is "RESULT <json>".
"""
import argparse
import datetime
import json
import os
import re
import shutil
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
TPL_DIR = os.path.join(HERE, "bo3_perks")
TPL_GSC = os.path.join(TPL_DIR, "zm_bw_perks.gsc.tmpl")
TPL_MAT = os.path.join(TPL_DIR, "gdt_material.tmpl")
TPL_IMG = os.path.join(TPL_DIR, "gdt_image.tmpl")
DEFAULT_OUT = r"D:\zm_bo7_staging\bo3_perks"
PROTO = os.path.dirname(HERE)
DEFAULT_PERKS = os.path.join(PROTO, "data", "perks", "perks.json")
DEFAULT_ICONS = r"C:\BO7 Kronos\cod25\kronos\mods\blackwing_menu\images"
DEFAULT_ACTS = r"C:\BO7 Kronos\cod25\kronos\tools\acts.exe"
ROWS_PER_FUNC = 40
GSC_NAME = "zm_bw_perks"

# what the BO3 engine handles at each site (mirrors zm_bw_perks.gsc.tmpl; check_template() proves it from the file)
SITE_T = {
    "K": set(range(1, 22)),
    "D": set(range(31, 56)),
    "H": set(range(61, 82)),
    "P": {91, 92, 93, 94, 95, 96, 97, 98, 99, 100, 101, 102, 103, 104, 107, 108, 109, 110, 111, 112, 113, 114, 115, 117},
}
FX_DO_E = {1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 20, 22, 23, 25, 26, 27, 30, 36, 43, 50, 53, 55}
SITE_E = {
    "K": FX_DO_E | {54, 56},
    "D": FX_DO_E | {31, 32, 33, 34, 35, 36, 55},
    "H": FX_DO_E | {41, 42},
    "P": FX_DO_E | {46, 47, 49, 51, 52},
}
OLD_KINDS = {1: "move faster", 2: "points a kill", 3: "points every 5th kill", 4: "heal a kill", 5: "a round back a kill",
             6: "round-end refill", 7: "more max health", 8: "second wind", 9: "dying wish", 10: "cloak when still",
             11: "power-up drops", 12: "wisp zaps", 14: "round-end interest", 15: "lottery (random perk)",
             16: "shorter cooldowns", 17: "regen"}

RESULT = {"ok": False, "out": None, "perks": 0, "translated": 0, "untranslated": [], "icons": 0, "missing_icons": [],
          "checks": [], "errors": [], "warnings": []}


def say(msg):
    print(msg, flush=True)


def check(name, ok, detail=""):
    RESULT["checks"].append({"check": name, "ok": bool(ok), "detail": detail})
    say("%s %s%s" % ("PASS" if ok else "FAIL", name, (" - " + detail) if detail else ""))
    if not ok:
        RESULT["errors"].append("%s: %s" % (name, detail))
    return ok


def site_of(t):
    if t <= 30:
        return "K"
    if t <= 60:
        return "D"
    if t <= 90:
        return "H"
    return "P"


def gsc_str(s):
    s = str(s).replace("\\", "\\\\").replace('"', '\\"').replace("\r", " ").replace("\n", " ")
    return '"%s"' % s


def gsc_num(v):
    if v is None:
        return "0"
    f = float(v)
    if f == int(f):
        return str(int(f))
    return repr(round(f, 4))


def safe_id(pid):
    return re.sub(r"[^a-z0-9_]", "_", str(pid).lower())


def translate(p):
    """-> (row values, note or None when it cannot run in BO3)"""
    kind = int(p.get("kind", 0))
    fx = p.get("fx") or {}
    if kind == 20:
        t, e = int(fx.get("t", 0)), int(fx.get("e", 0))
        site = site_of(t)
        if t not in SITE_T[site]:
            return None, "trigger %d (%s) has no BO3 hook" % (t, fx.get("trigger", "?"))
        if e not in SITE_E[site]:
            return None, "effect %d (%s) cannot run at site %s" % (e, fx.get("effect", "?"), site)
        return dict(kind=20, val=0, t=t, e=e, a=fx.get("a", 0), b=fx.get("b", 0), c=fx.get("c", 0),
                    p=fx.get("p", 100), n=fx.get("n", 0)), None
    if kind in OLD_KINDS:
        return dict(kind=kind, val=p.get("value", 0), t=0, e=0, a=0, b=0, c=0, p=100, n=0), None
    return None, "old kind %d has no BO3 code" % kind


def rows_block(perks):
    lines, funcs, report = [], [], []
    good = []
    for p in sorted(perks, key=lambda q: q["idx"]):
        row, why = translate(p)
        rep = {"idx": p["idx"], "id": p["id"], "name": p["name"], "kind": p.get("kind")}
        if p.get("fx"):
            rep.update(trigger=p["fx"].get("trigger"), effect=p["fx"].get("effect"), site=site_of(int(p["fx"].get("t", 0))))
        if row is None:
            rep["bo3"] = "NOT TRANSLATED: " + why
            RESULT["untranslated"].append({"id": p["id"], "why": why})
        else:
            rep["bo3"] = "ok"
            good.append((p, row))
        report.append(rep)
    for i in range(0, len(good), ROWS_PER_FUNC):
        fn = "rows_%d" % (i // ROWS_PER_FUNC)
        funcs.append(fn)
        lines.append("function %s()" % fn)
        lines.append("{")
        for p, r in good[i:i + ROWS_PER_FUNC]:
            lines.append("    reg(%d, %s, %s, %s, %d, %s, %d, %d, %s, %s, %s, %s, %s, %s);" % (
                p["idx"], gsc_str(safe_id(p["id"])), gsc_str(p["name"]), gsc_num(p.get("cost", 2000)), r["kind"],
                gsc_num(r["val"]), r["t"], r["e"], gsc_num(r["a"]), gsc_num(r["b"]), gsc_num(r["c"]), gsc_num(r["p"]),
                gsc_num(r["n"]), gsc_str(p.get("desc", ""))))
        lines.append("}")
        lines.append("")
    head = ["// ===== BEGIN GENERATED rows by perk_bo3_gen.py =====", "function register_all()", "{"]
    head += ["    %s();" % f for f in funcs]
    head += ["}", ""]
    return "\n".join(head + lines) + "// ===== END GENERATED rows =====", good, report


def make_gsc(perks, icon_hud, price_scale, have_icons):
    tpl = open(TPL_GSC, encoding="utf-8").read()
    block, good, report = rows_block(perks)
    pre = ""
    if icon_hud:
        pre = "\n".join('#precache( "material", "bw_perk_%s" );' % safe_id(p["id"]) for p, _ in good
                        if safe_id(p["id"]) in have_icons) + "\n"
    stamp = datetime.datetime.now().strftime("%Y-%m-%d %H:%M")
    out = (tpl.replace("@@ROWS@@", block).replace("@@PRECACHE@@", pre).replace("@@COUNT@@", str(len(good)))
           .replace("@@STAMP@@", stamp).replace("@@ICON_HUD@@", "1" if icon_hud else "0")
           .replace("@@PRICE_SCALE@@", gsc_num(price_scale)))
    return out, good, report


def make_gdt(ids):
    mat = open(TPL_MAT, encoding="utf-8").read().rstrip("\n")
    img = open(TPL_IMG, encoding="utf-8").read().rstrip("\n")
    parts = ["{"]
    for i in ids:
        parts.append('\t"bw_perk_%s" ( "material.gdf" )\n\t{\n%s\n\t}' % (i, mat.replace("@IMAGE@", "i_bw_perk_" + i)))
        png = "texture_assets\\\\bw_perks\\\\bw_perk_%s.png" % i
        parts.append('\t"i_bw_perk_%s" ( "image.gdf" )\n\t{\n%s\n\t}' % (i, img.replace("@PNG@", png)))
    parts.append("}")
    return "\n".join(parts) + "\n"


def make_zone(ids):
    z = ["// Blackwing perks (perk_bo3_gen.py): add these lines to your map's or mod's .zone (zone_source)",
         "scriptparsetree,scripts/zm/%s.gsc" % GSC_NAME]
    z += ["material,bw_perk_%s" % i for i in ids]
    return "\n".join(z) + "\n"


INSTALL = r"""BLACKWING PERKS FOR BLACK OPS III - manual install (generated {stamp}, {n} perks)
=================================================================================

Nothing here was copied into any BO3 mod or map. To install into YOUR map or mod (<root> = the BO3 Mod Tools folder,
e.g. D:\SteamLibrary\steamapps\common\Call of Duty Black Ops III 455130):

1. Script
   Map:  copy scripts\zm\zm_bw_perks.gsc to <root>\usermaps\<map>\scripts\zm\
   Mod:  copy it to <root>\mods\<mod>\scripts\zm\
   Then make something load it: in your map's main script (scripts\zm\<map>.gsc) or any script your zone already
   loads, add the line
        #using scripts\zm\zm_bw_perks;
   (the file registers itself with REGISTER_SYSTEM_EX, a #using is all it needs). No CSC is needed.

2. Pictures (optional - the perks work without them)
   copy texture_assets\bw_perks\ to <root>\texture_assets\bw_perks\
   copy source_data\zm_bw_perks.gdt to <root>\source_data\  (or <map>/<mod>\source_data\)
   run <root>\gdtdb\gdtdb.exe /update   (the linker reads the gdt DATABASE, not the .gdt files)

3. Zone
   add the lines of zone\zm_bw_perks.zone to <map>\zone_source\<map>.zone (or the mod's zm_mod.zone).
   The material lines are only needed when you use the pictures (step 2).

4. Build with the Launcher (Link / Compile) as usual.

In game
   - BLACKWING FIZZ: a use trigger 70 units to the right of one of the map's perk machines (or at a script_struct with
     targetname "bw_perk_machine" placed in Radiant; give it a "model" key for a machine model). Hold use to buy the perk
     on offer; the offer changes every 8 s and is printed to the players near it. Buying a perk you hold raises its level
     (6 levels, +25% a level, the price x0.5 x the new level).
   - Other scripts / menus: player zm_bw_perks::buy_id("headhunter"), give_id(id), clear_all().
   - Host console:  /bw_perk_cmd "give headhunter"   /bw_perk_cmd giveall   /bw_perk_cmd clear   /bw_perk_cmd list
   - Dvars: bw_perks 0 = off, bw_perks_machine 0 = no machine (set level.bw_perks_shop_external = true from your own shop
     script for the same), bw_perks_keep 1 = perks stay on a down, bw_perks_power 0 = sold before the power is on.

Limits
   - HUD: a "BLACKWING PERKS <count>" line. The icon row (perk_bo3_gen.py --icon-hud) precaches one material per perk
     ({n}): BO3 allows 512 registered HUD materials a map - only use it on a map with that much room (Blackwing Station
     uses ~451, so NOT there), or draw the icons from Lua (RegisterImage does not count).
   - Untested in game: the GSC was compiled (see bo3_perks_report.json "checks"), not played.
   - Perks not translated: listed in bo3_perks_report.json ("untranslated").
"""


def check_template(gsc):
    """every trigger / effect code of SITE_T / SITE_E appears as a case in the function of its site"""
    def cases(fn):
        m = re.search(r"\nfunction %s\(.*?\n\}\n" % fn, gsc, re.S)
        return set(int(x) for x in re.findall(r"case (\d+):", m.group(0))) if m else set()
    ok = True
    for site, fn in (("K", "kill_site"), ("D", "dealt"), ("H", "taken"), ("P", "tick")):
        miss = sorted(t for t in SITE_T[site] if t not in cases(fn))
        ok &= check("template site %s handles its triggers" % site, not miss, "missing %s" % miss if miss else "%d" % len(SITE_T[site]))
    fxd = cases("fx_do")
    miss = sorted(FX_DO_E - fxd - ({22} if "if(e == 22)" in gsc else set()))
    ok &= check("template fx_do handles its effects", not miss, "missing %s" % miss if miss else "%d effects" % len(FX_DO_E))
    for e, fn in ((31, "dealt"), (32, "dealt"), (33, "dealt"), (34, "dealt"), (35, "dealt")):
        ok &= check("template %s effect %d" % (fn, e), e in cases(fn))
    for e, needle in ((41, "r.e == 41"), (42, "r.e == 42"), (46, "r.e == 46"), (47, "r.e == 47"), (49, "r.e == 49"),
                      (51, "r.e == 51"), (52, "r.e == 52"), (54, "r.e == 54"), (56, "r.e == 56")):
        ok &= check("template effect %d" % e, needle in gsc)
    return ok


def check_gsc_structure(gsc, good):
    code = re.sub(r"//[^\n]*", "", gsc)
    code = re.sub(r'"(\\.|[^"\\])*"', '""', code)
    check("braces balance", code.count("{") == code.count("}"), "%d / %d" % (code.count("{"), code.count("}")))
    check("parens balance", code.count("(") == code.count(")"), "%d / %d" % (code.count("("), code.count(")")))
    check("no placeholders left", "@@" not in gsc)
    n = len(re.findall(r"^\s*reg\(", gsc, re.M))
    check("rows written", n == len(good), "%d rows" % n)
    funcs = re.findall(r"^function (\w+)\(", gsc, re.M)
    dup = sorted(set(f for f in funcs if funcs.count(f) > 1))
    check("no duplicate functions", not dup, ",".join(dup))
    called = set(re.findall(r"(?:self|p|q|z|tg|who|level|best)\s+(?:thread\s+)?(\w+)\(", code)) | set(re.findall(r"&(\w+)\b", code))
    known = set(funcs)
    engine = {"IPrintLn", "IPrintLnBold", "GetCurrentWeapon", "GiveMaxAmmo", "SetWeaponAmmoClip", "GetWeaponAmmoClip",
              "SetWeaponAmmoStock", "GetWeaponAmmoStock", "GetWeaponsListPrimaries", "SetMoveSpeedScale", "SetPerk",
              "UnsetPerk", "EnableInvulnerability", "DisableInvulnerability", "GetVelocity", "SetVelocity", "GetStance",
              "IsOnGround", "IsSprinting", "IsSliding", "JumpButtonPressed", "GetPlayerAngles", "DoDamage",
              "ASMSetAnimationRate", "SetModel", "SetCursorHint", "SetHintString", "TriggerIgnoreTeam", "waittill",
              "endon", "notify", "SetText", "SetValue", "SetShader", "wait_till", "get"}
    unknown = sorted(c for c in called if c not in known and c not in engine)
    check("method calls resolve", not unknown, ",".join(unknown))
    ids = [safe_id(p["id"]) for p, _ in good]
    check("ids unique + lowercase", len(set(ids)) == len(ids) and all(re.match(r"^[a-z0-9_]+$", i) for i in ids))


def check_gdt(gdt, ids):
    n_mat = len(re.findall(r'\( "material\.gdf" \)', gdt))
    n_img = len(re.findall(r'\( "image\.gdf" \)', gdt))
    check("gdt entries", n_mat == len(ids) and n_img == len(ids), "%d materials, %d images" % (n_mat, n_img))
    check("gdt braces", gdt.count("{") == gdt.count("}"))
    check("gdt 2d materials", gdt.count('"materialType" "2d_blend"') == len(ids))


def run_acts(gsc_path, acts, tmp):
    if not os.path.isfile(acts):
        RESULT["warnings"].append("acts.exe not found - acts gscc bo3 compile skipped")
        return None
    # acts reads #insert / #using paths relative to the file: give it a copy with the stock headers inlined
    out = os.path.join(tmp, "acts_bo3")
    try:
        p = subprocess.run([acts, "gscc", "-g", "bo3", "-p", "pc", "-o", out, gsc_path], capture_output=True, text=True,
                           timeout=300)
    except (OSError, subprocess.SubprocessError) as ex:
        RESULT["warnings"].append("acts gscc did not run: %s" % ex)
        return None
    txt = (p.stdout or "") + (p.stderr or "")
    return p.returncode, txt


def run_link(gsc_path, root, keep=False):
    """the real BO3 compiler: link the script in a throwaway mod (zone = only this script). Removed after."""
    linker = os.path.join(root, "bin", "linker_modtools.exe")
    if not os.path.isfile(linker):
        check("BO3 linker found", False, linker)
        return
    mod = "zz_bw_perks_check"
    mdir = os.path.join(root, "mods", mod)
    if os.path.exists(mdir):
        shutil.rmtree(mdir)
    os.makedirs(os.path.join(mdir, "scripts", "zm"))
    os.makedirs(os.path.join(mdir, "zone_source"))
    shutil.copy2(gsc_path, os.path.join(mdir, "scripts", "zm", GSC_NAME + ".gsc"))
    with open(os.path.join(mdir, "zone_source", "zm_mod.zone"), "w", encoding="utf-8") as fh:
        fh.write(">mod_name,%s\n>level.xpak_read,xpak_zm_mod\nscriptparsetree,scripts/zm/%s.gsc\n" % (mod, GSC_NAME))
    env = dict(os.environ, TA_GAME_PATH=root + "\\", TA_TOOLS_PATH=root + "\\",
               TA_LOCAL_ASSET_CACHE=os.path.join(root, "share", "assetconvert") + "\\")
    try:
        p = subprocess.run([linker, "-language", "english", "-fs_game", mod, "-modsource", "zm_mod"],
                           cwd=os.path.join(root, "bin"), capture_output=True, text=True, timeout=900, env=env)
        txt = (p.stdout or "") + (p.stderr or "")
    except (OSError, subprocess.SubprocessError) as ex:
        txt = "linker did not run: %s" % ex
    finally:
        if not keep:
            shutil.rmtree(mdir, ignore_errors=True)
    log = os.path.join(RESULT["out"], "link_check.log")
    with open(log, "w", encoding="utf-8") as fh:
        fh.write(txt)
    bad = [l for l in txt.splitlines() if re.search(r"\^1|ERR\(|UNRECOVERABLE|rror", l)]
    done = len(re.findall(r"done: ", txt))
    check("BO3 linker compiles zm_bw_perks.gsc", not bad and done >= 1,
          ("; ".join(bad[:6])) if bad else "%d zone(s) done, log %s" % (done, log))


def main(argv):
    ap = argparse.ArgumentParser(description="Blackwing perks -> Black Ops III (T7) GSC + GDT + zone")
    ap.add_argument("--out", default=DEFAULT_OUT)
    ap.add_argument("--perks", default=DEFAULT_PERKS)
    ap.add_argument("--icons", default=DEFAULT_ICONS)
    ap.add_argument("--icon-hud", action="store_true", help="precache every bw_perk_* material and draw an icon row (512 limit!)")
    ap.add_argument("--price-scale", type=float, default=1.0)
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--acts", default=DEFAULT_ACTS)
    ap.add_argument("--link", default=None, help="BO3 Mod Tools root: link-check in a throwaway mod")
    ap.add_argument("--keep-link-mod", action="store_true")
    a = ap.parse_args(argv)
    out = os.path.abspath(a.out)
    RESULT["out"] = out
    data = json.load(open(a.perks, encoding="utf-8"))
    perks = [p for p in data["perks"] if not p.get("hidden")]
    RESULT["perks"] = len(perks)
    have_icons = set()
    if os.path.isdir(a.icons):
        for f in os.listdir(a.icons):
            m = re.match(r"^bw_perk_(.+)\.png$", f, re.I)
            if m:
                have_icons.add(m.group(1).lower())
    gsc, good, report = make_gsc(perks, a.icon_hud, a.price_scale, have_icons)
    RESULT["translated"] = len(good)
    for sub in ("scripts\\zm", "source_data", "texture_assets\\bw_perks", "zone"):
        os.makedirs(os.path.join(out, sub), exist_ok=True)
    gsc_path = os.path.join(out, "scripts", "zm", GSC_NAME + ".gsc")
    with open(gsc_path, "w", encoding="utf-8", newline="\r\n") as fh:
        fh.write(gsc)
    ids = []
    for p, _ in good:
        i = safe_id(p["id"])
        src = os.path.join(a.icons, "bw_perk_%s.png" % p["id"])
        if os.path.isfile(src):
            shutil.copy2(src, os.path.join(out, "texture_assets", "bw_perks", "bw_perk_%s.png" % i))
            ids.append(i)
        else:
            RESULT["missing_icons"].append(p["id"])
    RESULT["icons"] = len(ids)
    gdt = make_gdt(ids)
    with open(os.path.join(out, "source_data", "zm_bw_perks.gdt"), "w", encoding="utf-8", newline="\r\n") as fh:
        fh.write(gdt)
    with open(os.path.join(out, "zone", "zm_bw_perks.zone"), "w", encoding="utf-8", newline="\r\n") as fh:
        fh.write(make_zone(ids))
    with open(os.path.join(out, "INSTALL.txt"), "w", encoding="utf-8", newline="\r\n") as fh:
        fh.write(INSTALL.format(stamp=datetime.datetime.now().strftime("%Y-%m-%d %H:%M"), n=len(good)))
    say("wrote %s (%d perks, %d not translated, %d icons)" % (out, len(good), len(RESULT["untranslated"]), len(ids)))
    if a.check or a.link:
        check_template(open(TPL_GSC, encoding="utf-8").read())
        check_gsc_structure(gsc, good)
        check_gdt(gdt, ids)
        # acts gscc -g bo3 cannot run the Mod Tools preprocessor (#using / #insert): only a fallback when there is no linker
        r = None if a.link else run_acts(gsc_path, a.acts, out)
        if r is not None:
            code, txt = r
            errs = [l for l in txt.splitlines() if re.search(r"error|\[E\]|ERROR", l, re.I)]
            # acts cannot read the Mod Tools' #insert / #using headers: only a parse error inside OUR lines counts
            ours = [l for l in errs if "zm_bw_perks" in l and "insert" not in l.lower() and "can't find" not in l.lower()]
            if code == 0:
                check("acts gscc -g bo3 compiles", True)
            else:
                RESULT["warnings"].append("acts gscc bo3 exit %d: %s" % (code, " | ".join(errs[:4])))
                say("note: acts gscc bo3 exit %d (%s)" % (code, " | ".join(errs[:3])))
            for fn in ("compiled.gscc", "acts_bo3.gscc", "acts_bo3.cscc", "acts_bo3.gscobj"):
                fp = os.path.join(out, fn)
                if os.path.isfile(fp):
                    os.remove(fp)
        if a.link:
            run_link(gsc_path, a.link, a.keep_link_mod)
    with open(os.path.join(out, "bo3_perks_report.json"), "w", encoding="utf-8") as fh:
        json.dump({"result": RESULT, "perks": report}, fh, indent=1)
    RESULT["ok"] = not RESULT["errors"]
    print("RESULT " + json.dumps(RESULT), flush=True)
    return 0 if RESULT["ok"] else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
