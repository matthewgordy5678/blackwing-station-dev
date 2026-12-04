r"""ee_bo3_export.py - the EE Maker's BO3 target (Target: BO3), 12-01. Run with py -3.12.

Writes one Easter egg (data\ee\<map>.json, or any EE Maker / map_ee_steps export file) as a self-contained Black Ops III
(T7) script: the same steps, triggers, items, rewards and boss fight as the BO7 runner (zm_blackwing_ee_runner.gsc), in
the style of the owner's BO3 quest (scripts\zm\zm_blackwing_quest.gsc: one level thread, a level flag per step, green
glow markers, squad items). The BO7 output (ee_core.write_to_mod) is not changed by this file.

    py -3.12 tools\ee_bo3_export.py <map key | path\to\ee.json> [--out D:\zm_bo7_staging\bo3_export\ee\<map>]
                                    [--bo3-anchor X Y Z] [--no-compile]

Positions (BO3 world units are what Radiant shows):
  frame "anchor" + bo3_anchor (Harvest port, Map Maker steps)  -> absolute BO3 points = bo3_anchor + offset ("abs")
  frame "anchor" without bo3_anchor (e.g. follow host)          -> offsets from the host's start spot, turned by yaw ("rel")
  frame "world" (BO7 world coordinates: meaningless in BO3)    -> offsets from the first step, around the host start ("rel")
  Any spot can be pinned in Radiant: a script_struct with targetname bw_ee_<step id> (boss: bw_ee_boss_arena) wins.
Output (<out>):
    scripts\zm\zm_bw_ee.gsc        the runner + this Easter egg's rows (no CSC / Lua / new pictures needed)
    zone\zm_bw_ee.zone             the zone line
    source_data\zm_bw_ee.gdt       an empty GDT (the EE uses stock models + effects only; kept for a uniform install)
    README.md                      install steps, step list with BO3 points, what maps how
    bo3_ee_report.json             per step / boss: how it maps (full / partial) + notes; untranslated list
The last line printed is "RESULT <json>". Offline only: never runs the BO3 linker, never touches a usermap / mod.
"""
import argparse
import datetime
import json
import math
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE) if HERE not in sys.path else None
import ee_core as E  # noqa: E402
from bo3_gums_ee import common as B  # noqa: E402

TPL = os.path.join(HERE, "bo3_gums_ee", "zm_bw_ee.gsc.tmpl")
OUT_ROOT = os.path.join(B.STAGING, "ee")
GSC_NAME = "zm_bw_ee"
ROWS_PER_FUNC = 40

TRIGGER_MAP = {
    "interact": ("full", "hold USE within radius for seconds (trigger_radius_use prompt + UseButtonPressed)"),
    "shoot": ("full", "weapon_fired: the shot line passes within radius of the spot (the BO7 runner's test)"),
    "kill": ("full", "zm_spawner zombie death callback, kills inside radius (0 = anywhere)"),
    "collect": ("full", "a spinning pickup with a glow; walk over it"),
    "survive": ("full", "seconds with someone inside radius (or anyone alive)"),
    "round": ("full", "level.round_number reaches N (count -N = N more rounds)"),
    "auto": ("full", "finishes after seconds"),
    "boss": ("full", "the boss fight (see boss)"),
    "song": ("full", "waits for level flag bw_ee_song_<id>_done (every song when empty)"),
    "relic": ("partial", "BO3 has no Relic Hunt: the step is done at once"),
}
SONG_ACT_MAP = {
    "use": ("full", "hold USE at the item (trigger_radius_use prompt, the owner's relay style)"),
    "shoot": ("full", "weapon_fired: the shot line passes within radius + SightTracePassed (the BO7 runner's test)"),
    "melee": ("full", "MeleeButtonPressed within radius"),
}
REWARD_MAP = {
    "none": ("full", "nothing"),
    "points": ("full", "zm_score::add_to_player_score for every player"),
    "powerup": ("full", "zm_powerups::specific_powerup_drop at the spot (a power-up the map lacks -> Max Ammo)"),
    "perk": ("full", "zm_perks::give_random_perk for every player"),
    "text": ("full", "a message"),
    "wonder": ("partial", "the weapon named by dvar bw_ee_wonder / level.bw_ee_wonder_weapon for every player; "
                          "unset = a Max Ammo drop (BO3 maps have no shared wonder weapon table)"),
}
ABILITY_MAP = {
    "none": ("full", "adds only"),
    "summon": ("full", "adds only"),
    "shockwave": ("full", "Earthquake + DoDamage to players within 350"),
    "heal": ("full", "boss health + value % of max"),
    "teleport": ("full", "ForceTeleport to a navmesh point in the arena"),
}
POWERUP_NOT_IN_BO3 = {"full_armor": "BO3 has no armor power-up: Max Ammo drops instead"}

RESULT = {"ok": False, "out": "", "map": "", "steps": 0, "checks": [], "warnings": [], "untranslated": []}


def check(name, ok, detail=""):
    RESULT["checks"].append({"check": name, "ok": bool(ok), "detail": detail})
    print(("OK   " if ok else "FAIL ") + name + (" - " + detail if detail else ""))
    return ok


def warn(text):
    RESULT["warnings"].append(text)
    print("WARN " + text)


def load_any(arg):
    """a map key in data\\ee, or a path to an EE json -> normalized EE dict"""
    if os.path.isfile(arg):
        with open(arg, encoding="utf-8-sig") as fh:
            return E.normalize(json.load(fh)), os.path.abspath(arg)
    return E.load(arg), E.path_of(arg)


def frame_of(ee, bo3_anchor=None):
    """-> (mode "abs"/"rel", yaw, convert(pos) -> [x, y, z], text)"""
    fr = ee.get("frame") or {}
    a3 = bo3_anchor or fr.get("bo3_anchor")
    if fr.get("mode") == "anchor" and a3:
        a3 = [float(v) for v in (list(a3) + [0, 0, 0])[:3]]
        return ("abs", 0, lambda p: [a3[0] + float(p[0]), a3[1] + float(p[1]), a3[2] + float(p[2])],
                "absolute BO3 points = the BO3 anchor %s + each offset" % " ".join(B.gsc_num(v) for v in a3))
    if fr.get("mode") == "anchor":
        warn("frame anchor without a BO3 anchor (follow %s): spots are offsets from where the host stands at the "
             "start (or dvar bw_ee_anchor) - place bw_ee_<step id> structs in Radiant for exact spots" % fr.get("follow"))
        return ("rel", float(fr.get("yaw") or 0), lambda p: [float(p[0]), float(p[1]), float(p[2])],
                "offsets from the host's start spot (or dvar bw_ee_anchor), turned by yaw %s" % B.gsc_num(fr.get("yaw") or 0))
    steps = [s for s in ee.get("steps") or [] if isinstance(s, dict)]
    o = (list(steps[0].get("pos") or [0, 0, 0]) + [0, 0, 0])[:3] if steps else [0, 0, 0]
    if not steps:       # a songs-only Easter egg: relative to the first song item
        its = [it for g in E.songs_of(ee) if isinstance(g, dict) for it in (g.get("items") or []) if isinstance(it, dict)]
        if its:
            o = (list(its[0].get("pos") or [0, 0, 0]) + [0, 0, 0])[:3]
    warn("frame world = BO7 world coordinates, which mean nothing on a BO3 map: spots are kept relative to the first "
         "step, around the host's start - place bw_ee_<step id> structs in Radiant")
    return ("rel", 0, lambda p: [float(p[0]) - o[0], float(p[1]) - o[1], float(p[2]) - o[2]],
            "BO7 world points moved to be relative to step 1, measured from the host's start spot")


def vec(p):
    p = (list(p) + [0, 0, 0])[:3]
    return "(%s, %s, %s)" % tuple(B.gsc_num(round(v, 2)) for v in p)


def rows(ee, conv, mode, yaw):
    rw = ee.get("reward") or {}
    out = ["    head(%s, %s, %s, %s, %s, %s, %s, %s);" % (
        B.gsc_str(ee.get("id")), B.gsc_str(ee.get("name")), B.gsc_str(ee.get("start_text")),
        B.gsc_str(ee.get("end_text")), B.gsc_str(rw.get("kind", "none")), B.gsc_str(rw.get("value", "")),
        B.gsc_str(mode), B.gsc_num(yaw))]
    for s in ee["steps"]:
        rw = s.get("reward") or {}
        out.append("    step(%s, %s, %s, %s, %s, %s, %d, %s, %s, %s, %s, %s, %s, %s, %s);" % (
            B.gsc_str(s["id"]), B.gsc_str(s.get("name")), B.gsc_str(s.get("hint")), B.gsc_str(s.get("trigger")),
            vec(conv(s.get("pos") or [0, 0, 0])), B.gsc_num(s.get("radius", 0)), int(s.get("count", 1) or 0),
            B.gsc_num(s.get("seconds", 0)), B.gsc_str(s.get("item")), B.gsc_str(s.get("needs")),
            B.gsc_str(rw.get("kind", "none")), B.gsc_str(rw.get("value", "")), B.gsc_str(s.get("next")),
            "true" if s.get("marker", True) else "false", B.gsc_str(s.get("song") or "")))
    out += song_rows(ee, conv)
    b = ee.get("boss")
    if b:
        rw = b.get("reward") or {}
        ar = b.get("arena") or {}
        out.append("    boss(%s, %d, %d, %s, %s, %s, %s, %s, %s, %s);" % (
            B.gsc_str(b.get("name")), int(b.get("health_base") or 0), int(b.get("health_per_player") or 0),
            vec(conv(ar.get("pos") or [0, 0, 0])), B.gsc_num(ar.get("radius", 0)),
            "true" if b.get("lockdown") else "false", B.gsc_str(rw.get("kind", "none")), B.gsc_str(rw.get("value", "")),
            B.gsc_str(b.get("start_text")), B.gsc_str(b.get("end_text"))))
        for ph in b.get("phases") or []:
            out.append("    phase(%s, %s, %s, %s, %s, %d, %s);" % (
                B.gsc_num(ph.get("health_pct", 100)), B.gsc_str(ph.get("name")), B.gsc_str(ph.get("ability", "none")),
                B.gsc_num(ph.get("value", 0)), B.gsc_num(ph.get("every_s", 10)), int(ph.get("adds_count", 0) or 0),
                B.gsc_str(ph.get("text"))))
    return out


def song_rows(ee, conv):
    """coexist() + song() / song_item() rows (12-01 any map + song Easter eggs)"""
    out = []
    if isinstance(ee.get("coexist"), dict) and ee["coexist"]:
        co = E.coexist_of(ee)
        out.append("    coexist(%s, %d, %s);" % (B.gsc_str(co.get("start", "now")), int(co.get("start_round") or 0),
                                                 B.gsc_str(co.get("stock_flag") or "")))
    for g in E.songs_of(ee):
        if not isinstance(g, dict):
            continue
        rw = g.get("reward") or {}
        out.append("    song(%s);" % ", ".join([
            B.gsc_str(g.get("id")), B.gsc_str(g.get("name")), B.gsc_str(g.get("activate", "use")),
            B.gsc_num(g.get("hold_s", 0)), B.gsc_num(g.get("radius", 0)), "true" if g.get("ordered") else "false",
            B.gsc_str(g.get("reset", "none")), "true" if g.get("repeat") else "false",
            B.gsc_num(max(1, float(g.get("cooldown_s", 120) or 120))), "true" if g.get("hide_found", True) else "false",
            B.gsc_str(g.get("bo3_alias") or E.BO3_SONG_ALIAS), B.gsc_str(g.get("music", "on")),
            B.gsc_str(g.get("bo3_feedback_alias") or E.BO3_FEEDBACK_ALIAS), B.gsc_str(g.get("bo3_done_alias") or ""),
            B.gsc_str(rw.get("kind", "none")), B.gsc_str(rw.get("value", "")), B.gsc_str(g.get("found_text") or "Found"),
            B.gsc_str(g.get("done_text")), B.gsc_str(g.get("credit"))]))
        for it in g.get("items") or []:
            if not isinstance(it, dict):
                continue
            out.append("    song_item(%s, %s, %s, %s, %s);" % (
                vec(conv(it.get("pos") or [0, 0, 0])), B.gsc_num(it.get("yaw", 0)), B.gsc_str(it.get("bo3_model") or ""),
                B.gsc_str(E.BO3_SONG_STAND), B.gsc_str(it.get("fx", "glow"))))
    return out


def bo3_models(ee):
    """xmodels the song items spawn (zone lines)"""
    ms = set()
    for g in E.songs_of(ee):
        for it in (g.get("items") or []) if isinstance(g, dict) else []:
            if isinstance(it, dict):
                if it.get("bo3_model"):
                    ms.add(it["bo3_model"])
                else:
                    ms.update((E.BO3_SONG_MODEL, E.BO3_SONG_STAND))
    return sorted(ms)


def make_gsc(ee, conv, mode, yaw, source):
    lines = rows(ee, conv, mode, yaw)
    calls, funcs = [], []
    for i in range(0, len(lines), ROWS_PER_FUNC):
        fn = "data_%d" % (i // ROWS_PER_FUNC + 1)
        calls.append("    %s();" % fn)
        funcs.append("function %s()\n{\n%s\n}\n" % (fn, "\n".join(lines[i:i + ROWS_PER_FUNC])))
    with open(TPL, encoding="utf-8") as fh:
        t = fh.read()
    rep = {"@EE_NAME@": re.sub(r"[\r\n]", " ", str(ee.get("name"))), "@SOURCE@": source.replace("\\", "/"),
           "@STAMP@": datetime.datetime.now().strftime("%Y-%m-%d %H:%M"),
           "@POS_MODE_TEXT@": "absolute BO3 points" if mode == "abs" else "offsets from the host's start / bw_ee_anchor",
           "@DATA@": "\n".join(calls), "@DATA_FUNCS@": "\n".join(funcs), "@BO3_SONG_MODEL@": E.BO3_SONG_MODEL}
    for k, v in rep.items():
        t = t.replace(k, v)
    return t


def translate(ee):
    """[(kind, id, status, how, notes)] + the untranslated list"""
    rep, untr = [], []
    items = set()
    for s in ee["steps"]:
        notes = []
        st, how = TRIGGER_MAP.get(s.get("trigger"), ("none", "unknown trigger"))
        rk = (s.get("reward") or {}).get("kind", "none")
        rst, rhow = REWARD_MAP.get(rk, ("none", "unknown reward"))
        if rk == "powerup" and (s.get("reward") or {}).get("value") in POWERUP_NOT_IN_BO3:
            rst = "partial"
            notes.append(POWERUP_NOT_IN_BO3[s["reward"]["value"]])
        if s.get("colour") and s.get("colour") != "yellow":
            notes.append("marker colour %s: BO3 shows one green glow for every step" % s["colour"])
        if s.get("needs") and s["needs"] not in items:
            notes.append("needs '%s' but no earlier step gives it: the step would wait forever" % s["needs"])
            warn("step %s needs '%s', which no earlier step gives" % (s["id"], s["needs"]))
        if s.get("item"):
            items.add(s["item"])
        status = "none" if "none" in (st, rst) else ("partial" if "partial" in (st, rst) else "full")
        rep.append({"kind": "step", "id": s["id"], "name": s.get("name"), "trigger": s.get("trigger"), "reward": rk,
                    "status": status, "bo3": how + "; reward: " + rhow, "notes": notes})
        if status == "none":
            untr.append({"id": s["id"], "why": how if st == "none" else rhow})
    for g in E.songs_of(ee):
        if not isinstance(g, dict):
            continue
        st, how = SONG_ACT_MAP.get(g.get("activate", "use"), ("none", "unknown activate"))
        notes = ["BO3 song alias %s + chime %s (the owner's aliases: sound\\aliases\\zm_outbreak_aliases.csv; on another "
                 "map copy those rows or set bo3_alias)" % (g.get("bo3_alias") or E.BO3_SONG_ALIAS,
                                                            g.get("bo3_feedback_alias") or E.BO3_FEEDBACK_ALIAS)]
        if any(isinstance(it, dict) and it.get("model") and not it.get("bo3_model") for it in g.get("items") or []):
            notes.append("BO7 item models are not BO3 models: the owner's relay (radio on a crate) stands there instead")
        rep.append({"kind": "song", "id": g.get("id"), "name": g.get("name"), "status": st,
                    "bo3": "%d items, %s%s; reset %s%s; then the song for everybody + reward %s" % (
                        len(g.get("items") or []), how, ", in order" if g.get("ordered") else "", g.get("reset", "none"),
                        ", repeatable" if g.get("repeat") else "", (g.get("reward") or {}).get("kind", "none")),
                    "notes": notes})
        if st == "none":
            untr.append({"id": "song " + str(g.get("id")), "why": how})
    co = E.coexist_of(ee)
    if isinstance(ee.get("coexist"), dict) and co.get("start") != "now":
        rep.append({"kind": "start", "id": co.get("start"), "name": "start gate", "status": "full",
                    "bo3": "after level flag '%s' / round %s / dvar bw_ee_stock_done 1" % (
                        co.get("stock_flag") or "-", co.get("start_round") or "-"), "notes": []})
    b = ee.get("boss")
    if b:
        notes = ["AI type %s (+ fallbacks) is a BO7 spawner: BO3 uses a 'bw_ee_boss_spawner' actor spawner if the map "
                 "has one, else a round zombie with the boss health" % b.get("ai_type")]
        if float(b.get("scale", 1) or 1) != 1:
            notes.append("scale %s is not applied (no T7 call for an AI's size)" % b.get("scale"))
        rk = (b.get("reward") or {}).get("kind", "none")
        rst = REWARD_MAP.get(rk, ("none", ""))[0]
        rep.append({"kind": "boss", "id": "boss", "name": b.get("name"), "status": "partial", "bo3":
                    "health %d + %d a player, arena %s units, lockdown %s; reward %s" % (
                        int(b.get("health_base") or 0), int(b.get("health_per_player") or 0),
                        (b.get("arena") or {}).get("radius"), bool(b.get("lockdown")), rk), "notes": notes})
        if rst == "none":
            untr.append({"id": "boss reward", "why": "unknown reward %s" % rk})
        for k, ph in enumerate(b.get("phases") or []):
            ast, ahow = ABILITY_MAP.get(ph.get("ability", "none"), ("none", "unknown ability"))
            pn = []
            if ph.get("adds_count") and ph.get("adds_type"):
                pn.append("adds type %s -> round zombies rising around the boss" % ph.get("adds_type"))
            rep.append({"kind": "phase", "id": "phase %d" % (k + 1), "name": ph.get("name"),
                        "status": "partial" if (ast == "full" and pn) else ast, "bo3": ahow, "notes": pn})
            if ast == "none":
                untr.append({"id": "phase %d" % (k + 1), "why": ahow})
    return rep, untr


README = r"""# Blackwing Easter egg for Black Ops III - {name}

Generated {stamp} by `tools\ee_bo3_export.py` (EE Maker, **Target: BO3**) from `{source}`
(BO7 map `{map}`): **{n} steps**{boss}. Nothing here was copied into any BO3 map or mod.

## Install (`<root>` = the BO3 Mod Tools folder)
1. **Script** - copy `scripts\zm\zm_bw_ee.gsc` to `<root>\usermaps\<map>\scripts\zm\` and add
   `#using scripts\zm\zm_bw_ee;` to the map's main script (`scripts\zm\<map>.gsc`). It registers itself; no CSC / Lua.
2. **Zone** - add the line of `zone\zm_bw_ee.zone` to `<map>\zone_source\<map>.zone`.
3. **Pictures** - none needed (stock glow effect + the Max Ammo model). `source_data\zm_bw_ee.gdt` is empty on purpose.
4. **Spots** - {pos_text}. To pin a spot exactly, place a `script_struct` in Radiant with `targetname` `bw_ee_<step id>`
   (boss arena: `bw_ee_boss_arena`); it wins over the exported point. A boss body: an actor spawner with `targetname`
   `bw_ee_boss_spawner` (else a round zombie wears the boss health).
5. Compile + link with the Launcher as usual.

## In game
- Starts by itself after the black screen (dvar `bw_ee 0` = off). Steps play in order (`next` jumps), each shows its
  name + hint; a green glow marks the spot. Items are shared by the squad; a step that `needs` an item waits for it.
- Level flags for other scripts: `bw_ee_<step id>_done` per step, `bw_ee_done` at the end (+ notify `bw_ee_step_done`).
- Runs beside the map's own Easter egg (never changes its flags / triggers). Start: {start}.
- Songs ({nsongs}): find the hidden items (owner's relay = a radio on a crate unless a BO3 model is set), a chime +
  "n of N" each, then the song plays for everybody once (`bw_ee_song_<id>_done`); dvar `bw_ee_music 0` = no song.
  Song aliases must be in the map's sound zone (the owner's `zmb_outbreak_song` / `zmb_outbreak_log_chime` live in
  `sound\aliases\zm_outbreak_aliases.csv`). Pin an item with a script_struct `bw_ee_song_<song id>_<n>`.
- Dev: `bw_ee_start N` (start at step N), `bw_ee_skip 1` (finish the current step / kill the boss).
- Wonder weapon reward: set dvar `bw_ee_wonder <weapon name>` or `level.bw_ee_wonder_weapon` in the map script.

## Steps (BO3 point = before any Radiant struct)
| # | Step | Trigger | Point | Radius | Count / s | Item / needs | Reward | BO3 |
|---|---|---|---|---|---|---|---|---|
{steps}

## How each part maps to BO3
{table}

## Not translated / changed
{untranslated}

Compiled offline with `acts gscc -g bo3` only (see `bo3_ee_report.json`); the BO3 linker was **not** run and nothing was
played in game.
"""


def _start_text(ee):
    co = E.coexist_of(ee)
    if co.get("start") == "round":
        return "at round %s" % co.get("start_round")
    if co.get("start") == "after_stock":
        return "after the map's own Easter egg (level flag `%s`, else round %s, else dvar `bw_ee_stock_done 1`)" % (
            co.get("stock_flag") or "-", co.get("start_round") or "-")
    return "with the match"


def export_ee(ee, out=None, source="", bo3_anchor=None, compile_check=True):
    """-> 0 ok / 1 problems. Fills RESULT."""
    out = out or os.path.join(OUT_ROOT, B.safe_name(ee.get("map") or "ee"))
    RESULT.update({"ok": False, "out": out, "map": ee.get("map"), "steps": len(ee.get("steps") or []), "checks": [],
                   "warnings": [], "untranslated": []})
    probs = E.problems(ee)
    errs = [t for lv, t in probs if lv == "error" and not t.startswith("navmesh")]
    if errs:
        check("Easter egg has no errors (EE Maker checks)", False, "; ".join(errs[:5]))
        print("RESULT " + json.dumps({k: RESULT[k] for k in ("ok", "out", "map", "steps", "warnings")}))
        return 1
    mode, yaw, conv, pos_text = frame_of(ee, bo3_anchor)
    B.clean_dir(out)
    for d in ("scripts\\zm", "zone", "source_data"):
        os.makedirs(os.path.join(out, d), exist_ok=True)
    gsc = make_gsc(ee, conv, mode, yaw, source or ee.get("map", ""))
    gsc_path = os.path.join(out, "scripts", "zm", GSC_NAME + ".gsc")
    with open(gsc_path, "w", encoding="utf-8", newline="\r\n") as fh:
        fh.write(gsc)
    with open(os.path.join(out, "zone", GSC_NAME + ".zone"), "w", encoding="utf-8", newline="\r\n") as fh:
        fh.write("// Blackwing Easter egg (ee_bo3_export.py): add to your map's .zone (zone_source)\n"
                 "scriptparsetree,scripts/zm/%s.gsc\n" % GSC_NAME + "".join("xmodel,%s\n" % m for m in bo3_models(ee)))
    with open(os.path.join(out, "source_data", GSC_NAME + ".gdt"), "w", encoding="utf-8", newline="\r\n") as fh:
        fh.write(B.gdt_text([]))
    rep, untr = translate(ee)
    RESULT["untranslated"] = untr
    # checks
    check("braces / parens balanced", B.braces_ok(gsc))
    check("one step() row per step", len(re.findall(r"^    step\(", gsc, re.M)) == len(ee["steps"]))
    handled = set(re.findall(r'case "([a-z_]+)":', gsc)) | {"interact"}      # interact = the default case
    check("every trigger is handled in the runner", {s["trigger"] for s in ee["steps"]} <= handled,
          ", ".join(sorted({s["trigger"] for s in ee["steps"]} - handled)))
    check("every Maker trigger / reward / ability has a BO3 mapping",
          set(E.TRIGGERS) <= set(TRIGGER_MAP) and set(E.REWARDS) <= set(REWARD_MAP) and set(E.ABILITIES) <= set(ABILITY_MAP))
    rk_all = {(s.get("reward") or {}).get("kind", "none") for s in ee["steps"]} | {(ee.get("reward") or {}).get("kind", "none")}
    if ee.get("boss"):
        rk_all.add((ee["boss"].get("reward") or {}).get("kind", "none"))
        check("one phase() row per boss phase",
              len(re.findall(r"^    phase\(", gsc, re.M)) == len(ee["boss"].get("phases") or []))
    check("every reward kind is handled", rk_all - {"none"} <= handled, ", ".join(sorted(rk_all - {"none"} - handled)))
    check("no [] literal / foreach (acts bo3)", not re.search(r"=\s*\[\]|\bforeach\s*\(", gsc))
    check("one song() row per song", len(re.findall(r"^    song\(", gsc, re.M)) == len(E.songs_of(ee)))
    for s in ee["steps"]:
        if any(isinstance(v, float) and math.isnan(v) for v in conv(s.get("pos") or [0, 0, 0])):
            check("step %s point is a number" % s["id"], False)
    if compile_check:
        ok, detail = B.acts_compile(gsc_path, os.path.join(out, "_compile"))
        if ok is None:
            warn(detail)
        else:
            check("acts gscc -g bo3 compiles zm_bw_ee.gsc", ok, detail)
        import shutil
        shutil.rmtree(os.path.join(out, "_compile"), ignore_errors=True)
    # README + report
    srows = []
    for k, s in enumerate(ee["steps"]):
        rw = s.get("reward") or {}
        p = conv(s.get("pos") or [0, 0, 0])
        r = rep[k]
        srows.append("| %d | %s (`%s`) | %s | %s | %s | %s | %s | %s | %s |" % (
            k + 1, s.get("name"), s["id"], s.get("trigger"), " ".join(B.gsc_num(round(v, 1)) for v in p),
            B.gsc_num(s.get("radius", 0)), "%s / %s" % (s.get("count", 1), B.gsc_num(s.get("seconds", 0))),
            "%s / %s" % (s.get("item") or "-", s.get("needs") or "-"),
            "%s %s" % (rw.get("kind", "none"), rw.get("value", "")), r["status"]))
    table = "| Part | Status | How | Notes |\n|---|---|---|---|\n" + "\n".join(
        "| %s %s | %s | %s | %s |" % (r["kind"], r["id"], r["status"], r["bo3"], "; ".join(r["notes"]) or "-")
        for r in rep)
    changed = [r for r in rep if r["status"] != "full" or r["notes"]]
    ut = "\n".join("- **%s %s** (%s): %s" % (r["kind"], r["id"], r["status"], "; ".join(r["notes"]) or r["bo3"])
                   for r in changed) or "- none"
    ut += "\n" + "\n".join("- " + w for w in RESULT["warnings"])
    if untr:
        ut += "\n- NOT translated: " + ", ".join("%s (%s)" % (u["id"], u["why"]) for u in untr)
    b = ee.get("boss")
    with open(os.path.join(out, "README.md"), "w", encoding="utf-8", newline="\r\n") as fh:
        fh.write(README.format(name=ee.get("name"), stamp=datetime.datetime.now().strftime("%Y-%m-%d %H:%M"),
                               source=source or ee.get("map"), map=ee.get("map"), n=len(ee["steps"]),
                               start=_start_text(ee), nsongs=len(E.songs_of(ee)),
                               boss=(" + boss **%s** (%d phases)" % (b.get("name"), len(b.get("phases") or []))) if b else "",
                               pos_text=pos_text, steps="\n".join(srows), table=table, untranslated=ut))
    RESULT["ok"] = all(c["ok"] for c in RESULT["checks"])
    with open(os.path.join(out, "bo3_ee_report.json"), "w", encoding="utf-8") as fh:
        json.dump({"result": RESULT, "position_mode": mode, "position_text": pos_text, "parts": rep,
                   "maps": {"triggers": TRIGGER_MAP, "rewards": REWARD_MAP, "abilities": ABILITY_MAP}}, fh, indent=1)
    print("RESULT " + json.dumps({k: RESULT[k] for k in ("ok", "out", "map", "steps", "warnings", "untranslated")}))
    return 0 if RESULT["ok"] else 1


def main(argv=None):
    ap = argparse.ArgumentParser(description="Blackwing Easter egg -> Black Ops III (T7) GSC + zone + README")
    ap.add_argument("ee", help="map key in data\\ee (e.g. zm_sat_firefly) or a path to an EE json")
    ap.add_argument("--out")
    ap.add_argument("--bo3-anchor", nargs=3, type=float, metavar=("X", "Y", "Z"),
                    help="BO3 point the offsets are measured from (makes absolute BO3 points)")
    ap.add_argument("--no-compile", action="store_true")
    a = ap.parse_args(argv)
    try:
        ee, src = load_any(a.ee)
    except (OSError, ValueError) as e:
        print("error: %s" % e, file=sys.stderr)
        return 2
    return export_ee(ee, a.out, src, a.bo3_anchor, compile_check=not a.no_compile)


if __name__ == "__main__":
    sys.exit(main())
