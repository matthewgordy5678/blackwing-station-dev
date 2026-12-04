r"""gum_bo3_export.py - the GobbleGum Maker's BO3 target (Target: BO3), 12-01. Run with py -3.12.

Writes a self-contained Black Ops III (T7) GobbleGum pack from data\gums\gums.json - the same gums, effects, values
and rules as the BO7 build (zm_blackwing_gums.gsc), in the style of the owner's BO3 map (scripts\zm\outbreak_gums.gsc:
our own consumables beside the sealed stock bgb system, 3 held gum slots, tap = pick / hold = chew, a dispenser).
The BO7 output (gum_core.write_to_mod) is not changed by this file.

    py -3.12 tools\gum_bo3_export.py [--out D:\zm_bo7_staging\bo3_export\gums] [--gums <gums.json>]
                                     [--no-icon-hud] [--input 2] [--price 500] [--per-round 2] [--no-compile]

Output (<out>):
    scripts\zm\zm_bw_gums.gsc          the engine + the generated gum rows (no CSC / Lua needed: HUD by hudelems)
    source_data\zm_bw_gums.gdt         one image (i_bw_gum_<id>) + one 2D material (bw_gum_<id>) per gum
    texture_assets\bw_gums\*.png       the 256 x 256 gum icons (the same drawing as the BO7 icons)
    zone\zm_bw_gums.zone               the lines to add to the map's / mod's .zone
    README.md                          install steps + what maps how
    bo3_gums_report.json               per gum: effect, how it maps to BO3 (full / partial), notes; untranslatable list
Checks: every effect the rows use is handled in the engine, braces, GDT entries = icons = zone materials, and the
offline acts gscc -g bo3 compile (when acts.exe is there). Never runs the BO3 linker; never touches a usermap / mod.
The last line printed is "RESULT <json>".
"""
import argparse
import datetime
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE) if HERE not in sys.path else None
import gum_core as C  # noqa: E402
from bo3_gums_ee import common as B  # noqa: E402

TPL = os.path.join(HERE, "bo3_gums_ee", "zm_bw_gums.gsc.tmpl")
DEFAULT_OUT = os.path.join(B.STAGING, "gums")
GSC_NAME = "zm_bw_gums"
ROWS_PER_FUNC = 40

# effect -> (status, how it is done in BO3). status: full = same behaviour; partial = works, with the difference noted
EFFECT_MAP = {
    "points": ("full", "zm_score::add_to_player_score"),
    "ammo": ("full", "SetWeaponAmmoClip(held gun, clipSize)"),
    "max_ammo": ("full", "GiveMaxAmmo on every primary"),
    "powerup": ("full", "zm_powerups::specific_powerup_drop in front of the player; a power-up the map lacks -> random"),
    "revive": ("full", "self-revive charges: the next downs auto-revive (zm_laststand::auto_revive, owner's Last Light)"),
    "bo7_gum": ("partial", "a random STOCK BO3 GobbleGum through bgb::give (BO7 gums do not exist in BO3); a gum the "
                           "map does not load does nothing"),
    "speed": ("full", "SetMoveSpeedScale(1 + value%), back to 1 when it ends"),
    "damage": ("full", "zm::register_actor_damage_callback multiplies the chewer's damage"),
    "invisible": ("full", "player.ignoreme"),
    "infinite_ammo": ("full", "held gun's magazine kept full every 0.1 s (owner's Endless Power Cell)"),
    "invulnerable": ("full", "EnableInvulnerability + a player damage callback returning 0"),
    "points_per_kill": ("full", "zm_spawner zombie death callback + add_to_player_score"),
    "heal_per_kill": ("full", "zm_spawner zombie death callback, health + value"),
    "ammo_per_kill": ("full", "zm_spawner zombie death callback, magazine + value"),
    "regen": ("full", "health + value every second"),
    "zap": ("full", "every 2 s up to value zombies within 320 take 45% health + 150 (DoDamage)"),
    "points_mult": ("full", "per player: each score rise pays value % more (the stock point scalar is per team)"),
}
# BO7 power-up names (gum_core.POWERUPS) BO3 does not have -> the drop is random instead
POWERUP_NOT_IN_BO3 = {"full_armor": "BO3 has no armor power-up", "full_power": "BO3 has no Full Power power-up"}
# stock BO3 classic / mega gums the "bo7_gum" effect may hand out (owner's sheets/gums.json, allowed stock gums)
STOCK_GUMS = ["always_done_swiftly", "arms_grace", "coagulant", "in_plain_sight", "stock_option", "sword_flay",
              "impatient", "firing_on_all_cylinders", "anywhere_but_here", "aftertaste", "armamental_accomplishment",
              "arsenal_accelerator", "alchemical_antithesis", "now_you_see_me", "lucky_crit", "danger_closest"]

RESULT = {"ok": False, "out": "", "gums": 0, "checks": [], "warnings": [], "untranslated": []}


def check(name, ok, detail=""):
    RESULT["checks"].append({"check": name, "ok": bool(ok), "detail": detail})
    print(("OK   " if ok else "FAIL ") + name + (" - " + detail if detail else ""))
    return ok


def translate(g):
    fx = g.get("effect")
    st, how = EFFECT_MAP.get(fx, ("none", "no BO3 code for this effect"))
    notes = []
    if fx == "powerup":
        v = int(g.get("value") or 0)
        pu = C.POWERUPS[v] if 0 <= v < len(C.POWERUPS) else "random"
        if pu in POWERUP_NOT_IN_BO3:
            st = "partial"
            notes.append("%s: %s - a random power-up drops instead" % (pu, POWERUP_NOT_IN_BO3[pu]))
    return {"id": g["id"], "name": g["name"], "effect": fx, "activation": g.get("activation"), "status": st,
            "bo3": how, "notes": notes}


def row_line(g, icons):
    mat = ("bw_gum_" + B.safe_name(g["id"])) if icons else ""
    return "    reg(%s, %s, %s, %s, %s, %s, %s, %s, %s);" % (
        B.gsc_str(g["id"]), B.gsc_str(g["name"]), B.gsc_str(g["rarity"]), B.gsc_str(g["activation"]),
        B.gsc_num(g.get("duration") or 0), B.gsc_str(g["effect"]), B.gsc_num(g.get("value") or 0),
        B.gsc_str(g.get("description", "")), B.gsc_str(mat))


def make_gsc(gums, icons=True, inp=2, price=500, per_round=2, hold_s=0.5):
    with open(TPL, encoding="utf-8") as fh:
        t = fh.read()
    calls, funcs = [], []
    for i in range(0, max(1, len(gums)), ROWS_PER_FUNC):
        fn = "rows_%d" % (i // ROWS_PER_FUNC + 1)
        calls.append("    %s();" % fn)
        funcs.append("function %s()\n{\n%s\n}\n" % (fn, "\n".join(row_line(g, icons) for g in gums[i:i + ROWS_PER_FUNC])))
    pre = "\n".join('#precache( "material", "bw_gum_%s" );' % B.safe_name(g["id"]) for g in gums) if icons else \
        "// (no HUD pictures: exported with --no-icon-hud)"
    rep = {"@STAMP@": datetime.datetime.now().strftime("%Y-%m-%d %H:%M"), "@PRECACHE@": pre,
           "@ICONS@": "true" if icons else "false", "@HOLD_MS@": str(int(hold_s * 1000)), "@HOLD_S@": str(hold_s),
           "@INPUT@": str(int(inp)), "@PRICE@": str(int(price)), "@PER_ROUND@": str(int(per_round)),
           "@ROW_CALLS@": "\n".join(calls), "@ROW_FUNCS@": "\n".join(funcs),
           "@POWERUP_NAMES@": ", ".join('"%s"' % p for p in C.POWERUPS),
           "@STOCK_GUMS@": ", ".join('"%s"' % s for s in STOCK_GUMS)}
    for k, v in rep.items():
        t = t.replace(k, v)
    return t


def make_zone(gums, icons=True):
    z = ["// Blackwing GobbleGums (gum_bo3_export.py): add these lines to your map's or mod's .zone (zone_source)",
         "scriptparsetree,scripts/zm/%s.gsc" % GSC_NAME]
    if icons:
        z += ["material,bw_gum_%s" % B.safe_name(g["id"]) for g in gums]
    return "\n".join(z) + "\n"


README = r"""# Blackwing GobbleGums for Black Ops III

Generated {stamp} by `tools\gum_bo3_export.py` (GobbleGum Maker, **Target: BO3**) from `data\gums\gums.json`:
**{n} gums**. Nothing here was copied into any BO3 map or mod.

## Install (`<root>` = the BO3 Mod Tools folder, e.g. `D:\SteamLibrary\steamapps\common\Call of Duty Black Ops III`)

1. **Script** - copy `scripts\zm\zm_bw_gums.gsc` to `<root>\usermaps\<map>\scripts\zm\` (a mod: `<root>\mods\<mod>\scripts\zm\`).
   Add `#using scripts\zm\zm_bw_gums;` to your map's main script (`scripts\zm\<map>.gsc`); the file registers itself
   (system::register), nothing else to call. No CSC or Lua is needed.
2. **Pictures** - copy `texture_assets\bw_gums\` to `<root>\texture_assets\bw_gums\` and `source_data\zm_bw_gums.gdt`
   to `<root>\source_data\` (or the map's `source_data`). Run `<root>\gdtdb\gdtdb.exe /update` (the linker reads the
   GDT database). Skip this and step 3's material lines only if you exported with `--no-icon-hud`.
3. **Zone** - add the lines of `zone\zm_bw_gums.zone` to `<map>\zone_source\<map>.zone` (or the mod's `zm_mod.zone`).
4. **Dispenser** (optional) - place `script_struct`s with `targetname` `bw_gum_dispenser` in Radiant (`angles` turns it,
   a `model` key adds a machine model). Without any, one stands 96 units in front of the first `initial_spawn_points`
   struct (dvar `bw_gum_dispenser_auto 0` = none).
5. Compile + link with the Launcher as usual.

## In game
- Buy a gum at a dispenser ({price} points, {per_round} a round; dvar `bw_gum_price`). Gums go into **3 gum slots**:
  **tap** `[{{+actionslot {inp}}}]` picks the next one, **hold** it {hold} s to chew (dvar `bw_gum_input 1-4`).
- Auto gums act at once; timed / rounds gums run (one at a time); uses gums can be chewed several times.
- Host console: `/bw_gum_cmd "give <id>"`, `"give random"`, `"giveall <id>"`, `chew`, `clear`, `list`.
- Other scripts: `player zm_bw_gums::give_id("<id>")`, `player zm_bw_gums::chew_picked()`.
- `bw_gums 0` turns the whole pack off.

## Limits
- HUD: the picked gum's picture + the running gum's (small). Each gum adds one HUD material - BO3 allows **512 registered
  HUD materials a map** (Blackwing Station uses ~451). Export with `--no-icon-hud` to add none.
- Compiled offline with `acts gscc -g bo3` only (see `bo3_gums_report.json` checks); the BO3 linker was **not** run and
  nothing was played in game.

## How each effect maps to BO3
{table}

## Not translated / changed
{untranslated}
"""


def main(argv=None):
    ap = argparse.ArgumentParser(description="Blackwing GobbleGums -> Black Ops III (T7) GSC + GDT + zone")
    ap.add_argument("--out", default=DEFAULT_OUT)
    ap.add_argument("--gums", default=C.GUMS_JSON)
    ap.add_argument("--no-icon-hud", action="store_true")
    ap.add_argument("--input", type=int, default=2, help="action slot 1-4 for tap / hold (owner's map: 2)")
    ap.add_argument("--price", type=int, default=500)
    ap.add_argument("--per-round", type=int, default=2)
    ap.add_argument("--no-compile", action="store_true")
    ap.add_argument("--no-icons", action="store_true", help="do not draw the PNGs (tests)")
    a = ap.parse_args(argv)
    return export(a.gums, a.out, icons=not a.no_icon_hud, inp=a.input, price=a.price, per_round=a.per_round,
                  compile_check=not a.no_compile, draw=not a.no_icons)


def export(gums_json=None, out=DEFAULT_OUT, icons=True, inp=2, price=500, per_round=2, compile_check=True, draw=True,
           log=print):
    """-> 0 ok / 1 problems. Fills RESULT."""
    RESULT.update({"ok": False, "out": out, "gums": 0, "checks": [], "warnings": [], "untranslated": []})
    with open(gums_json or C.GUMS_JSON, encoding="utf-8") as fh:
        data = json.load(fh)
    res = C.check_all(data)
    if C.count(res, "ERROR"):
        check("gums have no errors (GobbleGum Maker checks)", False, "%d error(s) - fix them first" % C.count(res, "ERROR"))
        print("RESULT " + json.dumps(RESULT))
        return 1
    gums = [g for g in data["gums"] if g.get("enabled", True)]
    RESULT["gums"] = len(gums)
    B.clean_dir(out)
    for d in ("scripts\\zm", "source_data", "texture_assets\\bw_gums", "zone"):
        os.makedirs(os.path.join(out, d), exist_ok=True)
    gsc = make_gsc(gums, icons, inp, price, per_round)
    gsc_path = os.path.join(out, "scripts", "zm", GSC_NAME + ".gsc")
    with open(gsc_path, "w", encoding="utf-8", newline="\r\n") as fh:
        fh.write(gsc)
    rep = [translate(g) for g in gums]
    for r in rep:
        if r["status"] == "none":
            RESULT["untranslated"].append({"id": r["id"], "why": r["bo3"]})
    # icons
    entries = []
    if icons:
        if draw:
            ok, msg = C.make_icons({"gums": gums}, os.path.join(out, "texture_assets", "bw_gums"))
            check("gum icons drawn", ok, msg)
        for g in gums:
            entries.append(("bw_gum_" + B.safe_name(g["id"]), "texture_assets\\bw_gums\\bw_gum_%s.png" % g["id"]))
        with open(os.path.join(out, "source_data", GSC_NAME + ".gdt"), "w", encoding="utf-8", newline="\r\n") as fh:
            fh.write(B.gdt_text(entries))
    with open(os.path.join(out, "zone", GSC_NAME + ".zone"), "w", encoding="utf-8", newline="\r\n") as fh:
        fh.write(make_zone(gums, icons))
    # checks
    check("braces / parens balanced", B.braces_ok(gsc))
    handled = set(re.findall(r'case "([a-z0-9_]+)":', gsc))
    if 'fx != "damage"' in gsc:
        handled.add("damage")              # the actor damage callback, not a switch case
    missing = sorted({g["effect"] for g in gums} - handled)
    check("every effect the gums use is handled in the engine", not missing, ", ".join(missing))
    check("every BO7 effect has a BO3 mapping", set(C.EFFECTS) <= set(EFFECT_MAP),
          ", ".join(sorted(set(C.EFFECTS) - set(EFFECT_MAP))))
    check("no [] literal (acts bo3 has no CreateArray)", not re.search(r"=\s*\[\]", gsc))
    check("one reg() row per gum", len(re.findall(r"^    reg\(", gsc, re.M)) == len(gums))
    if icons:
        with open(os.path.join(out, "source_data", GSC_NAME + ".gdt"), encoding="utf-8") as fh:
            gdt = B.parse_gdt(fh.read())
        mats = {n for n, (k, _v) in gdt.items() if k == "material"}
        want = {e[0] for e in entries}
        check("GDT: a material + image per gum", mats == want and len(gdt) == 2 * len(want))
        if draw:
            pngs = {os.path.splitext(f)[0] for f in os.listdir(os.path.join(out, "texture_assets", "bw_gums"))}
            check("an icon PNG per gum", {"bw_gum_" + g["id"] for g in gums} <= pngs)
    if compile_check:
        ok, detail = B.acts_compile(gsc_path, os.path.join(out, "_compile"))
        if ok is None:
            RESULT["warnings"].append(detail)
            print("SKIP " + detail)
        else:
            check("acts gscc -g bo3 compiles zm_bw_gums.gsc", ok, detail)
        import shutil
        shutil.rmtree(os.path.join(out, "_compile"), ignore_errors=True)
    # report + README
    table = "\n".join("| %s | %s | %s | %s | %s |" % (r["name"], r["effect"], r["activation"], r["status"],
                                                      r["bo3"] + ("; " + "; ".join(r["notes"]) if r["notes"] else ""))
                      for r in rep)
    table = "| Gum | Effect | Activation | BO3 | How |\n|---|---|---|---|---|\n" + table
    changed = [r for r in rep if r["status"] != "full"]
    untr = "\n".join("- **%s** (%s): %s" % (r["name"], r["status"], "; ".join([r["bo3"]] + r["notes"])) for r in changed)
    untr = untr or "- none: every gum maps fully."
    untr += ("\n- Every Maker effect has BO3 code (%d of %d). Rules that differ from BO7: 3 held gum slots (BO3 / "
             "owner's map) instead of 1; points_mult is per player by score polling." % (len(EFFECT_MAP), len(C.EFFECTS)))
    with open(os.path.join(out, "README.md"), "w", encoding="utf-8", newline="\r\n") as fh:
        fh.write(README.format(stamp=datetime.datetime.now().strftime("%Y-%m-%d %H:%M"), n=len(gums), price=price,
                               per_round=per_round, inp=inp, hold=0.5, table=table, untranslated=untr))
    RESULT["ok"] = all(c["ok"] for c in RESULT["checks"])
    with open(os.path.join(out, "bo3_gums_report.json"), "w", encoding="utf-8") as fh:
        json.dump({"result": RESULT, "gums": rep, "effect_map": {k: list(v) for k, v in EFFECT_MAP.items()},
                   "powerups_not_in_bo3": POWERUP_NOT_IN_BO3}, fh, indent=1)
    print("RESULT " + json.dumps({k: RESULT[k] for k in ("ok", "out", "gums", "warnings", "untranslated")}))
    return 0 if RESULT["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
