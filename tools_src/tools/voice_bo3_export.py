r"""voice_bo3_export.py - the Voice Maker's "Target: BO3" output (12-01, claude-bo3-char-voice-text).

Our hero voice lines (data\bo3_hero_vo_lines.json, made by bo3_vo_pack.py lines from the owner's own voice sheets
and sound_assets) as Black Ops III voice-over for any BO3 map, in the owner's format:
  * aliases  sound\aliases\blackwing_vo.csv - his full T7 header (zm_outbreak_aliases_*.csv), Template UIN_MOD,
             VolMin / VolMax 85, FileSpec zm_outbreak\<file>.wav = the SAME wav his project already has (nothing is
             copied unless --copy-audio or the wav lives outside his sound_assets). Split at 4,000 rows.
             Alias names: zmb_outbreak_vox_plr_<char>_<event>_<NN>
  * hooks    plr_<char>_<event> = every alias of that hero for that BO3 event (scripts\zm\zm_blackwing_vo_bo3.gsc:
             plr_vo( player, event ) plays a random one on the player; round start / player down / revived /
             first spawn / game over wire themselves; any other: level notify( "bw_vo", event, player );)
  * sheet    sheets\voices_blackwing.json - the same lines as rows of his sheets\voices.json (id / kind / event /
             speaker / alias / text) for his own maps, where outbreak_voices.gsc already plays them.
The Voice Maker's plan (data\voice_maker\vo_plan.json) only decides BO7 slots; for BO3 the lines it picked come first
in each hook (flag "planned"); lines it left out are still exported (BO3 has no stock line to fall back on).

Out: D:\zm_bo7_staging\bo3_export\voice\  (BW_BO3_EXPORT_OUT moves the root)
  sound\aliases\blackwing_vo.csv  sound\zoneconfig\blackwing_vo_szc_sources.json
  scripts\zm\zm_blackwing_vo_bo3.gsc  sheets\voices_blackwing.json  hooks.json  cant_map.txt  README.txt
  [sound_assets\zm_outbreak\*.wav  with --copy-audio]
Offline only: never runs the BO3 linker, never writes his project or usermaps, never touches Kronos.

  py -3.12 tools\voice_bo3_export.py [--out DIR] [--heroes luke,vader] [--copy-audio]
"""
import argparse
import json
import os
import re
import shutil
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import bo3_target as T  # noqa: E402
import sound_bo3_export as S  # noqa: E402  (owner alias header, csv writer, budget check)

LINES_JSON = os.path.join(T.REPO, "data", "bo3_hero_vo_lines.json")
PLAN_JSON = os.path.join(T.REPO, "data", "voice_maker", "vo_plan.json")
KIND = "voice"
CSV_NAME = "blackwing_vo"
PREFIX = "zmb_outbreak_vox_plr_"
CHUNK = 150
# BO3 events our lines use -> how the GSC wires them ("" = the map calls level notify("bw_vo", event, player))
AUTO = {"round_start": "level start_of_round", "game_over": "level end_game", "player_down": "player player_downed",
        "player_revived": "player player_revived", "hero_dealt": "player first spawn"}
# events of the owner's outbreak_voices.gsc that have no stock BO3 notify (his script detects them itself)
MANUAL = ["multi_kill", "low_health", "last_zombie", "generic", "purge_start", "pap_first", "boss_killed", "power_on",
          "boss_wave_early", "kill", "quest_complete", "boss_wave_5", "perk_bought", "player_turned", "boss_wave_6",
          "low_ammo", "box_bought", "box_move", "c3po_troll"]


def load_json(p, default=None):
    try:
        with open(p, encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return default


def slug(s):
    return re.sub(r"_+", "_", re.sub(r"[^a-z0-9]+", "_", str(s or "").lower())).strip("_")


def planned_ids(plan):
    out = {}
    for op in (plan or {}).get("ops", {}).values():
        for lid in (op.get("slots") or {}).values():
            if lid:
                out.setdefault(op.get("hero"), set()).add(lid)
    return out


def file_spec(wav, bo3):
    """-> (FileSpec, needs_copy). In place when the wav is under his sound_assets\\"""
    root = os.path.join(bo3, "sound_assets")
    try:
        if os.path.commonpath([os.path.abspath(root), os.path.abspath(wav)]) == os.path.abspath(root):
            return os.path.relpath(wav, root), False
    except ValueError:
        pass
    return "blackwing_vo\\" + os.path.basename(wav), True


def gsc_text(hooks, body_of):
    L = ["// scripts/zm/zm_blackwing_vo_bo3.gsc - Blackwing Voice Maker, Target: BO3 (%s)." % T.stamp(),
         "// Hero voice hooks plr_<char>_<event> -> sound\\aliases\\%s.csv. The speaker of a player = his look" % CSV_NAME,
         "// (player.outbreak_player_look, set by the owner's outbreak_heroes.gsc or zm_blackwing_characters_bo3::give_look)",
         "// or player.bw_vo_char when a map sets it. Not needed on the owner's maps: outbreak_voices.gsc plays the same",
         "// lines from sheets\\voices.json (merge sheets\\voices_blackwing.json there instead).",
         "// No #insert / macros, no [] literals, no foreach: also compiles with acts gscc -g bo3 (the offline check).",
         "#using scripts\\codescripts\\struct;",
         "#using scripts\\shared\\callbacks_shared;",
         "#using scripts\\shared\\system_shared;",
         "",
         "#namespace zm_blackwing_vo_bo3;",
         "",
         "function autoexec __init__sytem__()",
         "{",
         "    system::register( \"zm_blackwing_vo_bo3\", &__init__, undefined, undefined );",
         "}",
         "",
         "function __init__()",
         "{",
         "    level.bw_vo = array();",
         "    level.bw_vo_char = array();"]
    keys = sorted(hooks)
    parts = [keys[i:i + CHUNK] for i in range(0, len(keys), CHUNK)]
    for n in range(len(parts)):
        L.append("    add_part%d();" % (n + 1))
    bparts = sorted(body_of.items())
    for body, ch in bparts:
        L.append("    level.bw_vo_char[\"%s\"] = \"%s\";" % (body, ch))
    L += ["    callback::on_spawned( &on_spawned );",
          "    level thread on_level( \"start_of_round\", \"round_start\" );",
          "    level thread on_level( \"end_game\", \"game_over\" );",
          "    level thread on_notify();",
          "}"]
    for n, part in enumerate(parts):
        L += ["", "function add_part%d()" % (n + 1), "{"]
        for k in part:
            L.append("    level.bw_vo[\"%s\"] = array( %s );" % (k, ", ".join('"%s"' % a for a in hooks[k])))
        L.append("}")
    L += ["",
          "function char_of( player )",
          "{",
          "    if ( isdefined( player.bw_vo_char ) )",
          "        return player.bw_vo_char;",
          "    if ( isdefined( player.outbreak_player_look ) && isdefined( level.bw_vo_char[ player.outbreak_player_look ] ) )",
          "        return level.bw_vo_char[ player.outbreak_player_look ];",
          "    return \"\";",
          "}",
          "",
          "function plr_vo( player, event )",
          "{",
          "    if ( !isdefined( player ) || !IsPlayer( player ) )",
          "        return false;",
          "    key = \"plr_\" + char_of( player ) + \"_\" + event;",
          "    if ( !isdefined( level.bw_vo[ key ] ) )",
          "        return false;",
          "    if ( isdefined( player.bw_vo_busy ) && GetTime() < player.bw_vo_busy )",
          "        return false;",
          "    player.bw_vo_busy = GetTime() + 4000;",
          "    list = level.bw_vo[ key ];",
          "    player PlaySound( list[ RandomInt( list.size ) ] );",
          "    return true;",
          "}",
          "",
          "function on_spawned()",
          "{",
          "    self endon( \"disconnect\" );",
          "    if ( !( isdefined( self.bw_vo_greeted ) && self.bw_vo_greeted ) )",
          "    {",
          "        self.bw_vo_greeted = true;",
          "        wait RandomFloatRange( 2, 8 );",
          "        plr_vo( self, \"hero_dealt\" );",
          "    }",
          "    self thread on_player( \"player_downed\", \"player_down\" );",
          "    self thread on_player( \"player_revived\", \"player_revived\" );",
          "}",
          "",
          "function on_player( note, event )",
          "{",
          "    self endon( \"disconnect\" );",
          "    self endon( \"death\" );",
          "    self notify( \"bw_vo_\" + note );",
          "    self endon( \"bw_vo_\" + note );",
          "    while ( true )",
          "    {",
          "        self waittill( note );",
          "        plr_vo( self, event );",
          "    }",
          "}",
          "",
          "function on_level( note, event )",
          "{",
          "    if ( note != \"end_game\" )",
          "        level endon( \"end_game\" );",
          "    while ( true )",
          "    {",
          "        level waittill( note );",
          "        players = GetPlayers();",
          "        if ( players.size > 0 )",
          "            plr_vo( players[ RandomInt( players.size ) ], event );",
          "        if ( note == \"end_game\" )",
          "            return;",
          "    }",
          "}",
          "",
          "function on_notify()",
          "{",
          "    while ( true )",
          "    {",
          "        level waittill( \"bw_vo\", event, player );",
          "        plr_vo( player, event );",
          "    }",
          "}",
          ""]
    return "\n".join(L)


def bodies_for(hero, speakers, bo3):
    """bodies of his player_characters.json whose look gives this speaker (outbreak_voices.gsc jedi_of: the name after
    zm_outbreak_jedi_ / zm_outbreak_hero_)"""
    out = []
    rows = load_json(os.path.join(bo3, "sheets", "player_characters.json"), []) or []
    want = {hero} | set(speakers or [])
    for r in rows:
        b = (r or {}).get("body") or ""
        for pre in ("zm_outbreak_jedi_", "zm_outbreak_hero_"):
            rest = b[len(pre):] if b.startswith(pre) else None
            if rest is not None and (rest in want or any(rest.startswith(w + "_") for w in want)):
                out.append(b)
    return out


def export(out=None, only=None, copy_audio=False, lines_json=LINES_JSON, plan_json=PLAN_JSON, bo3=None, say=print):
    if out:
        os.environ["BW_BO3_EXPORT_OUT"] = out
    bo3 = bo3 or T.bo3_project()
    data = load_json(lines_json, {}) or {}
    planned = planned_ids(load_json(plan_json, {}))
    d = T.out_dir(KIND)
    header = S.owner_header()
    rows, hooks, sheet_rows, cant, body_of, copied = [], {}, [], [], {}, 0
    for hero, hv in sorted((data.get("heroes") or {}).items()):
        if only and hero not in only:
            continue
        ch = slug(hero)
        for b in bodies_for(hero, hv.get("speakers"), bo3):
            body_of.setdefault(b, ch)
        lines = list(hv.get("lines") or [])
        mine = planned.get(hero, set())
        lines.sort(key=lambda l: (l.get("id") not in mine,))
        count = {}
        for ln in lines:
            ev = ln.get("event") or "generic"
            wav = ln.get("wav") or ""
            if not wav or not os.path.isfile(wav):
                cant.append("%s %s: wav missing (%s)" % (hero, ln.get("id"), wav or "-"))
                continue
            count[ev] = count.get(ev, 0) + 1
            alias = "%s%s_%s_%02d" % (PREFIX, ch, ev, count[ev])
            spec, need = file_spec(wav, bo3)
            if need or copy_audio:
                dst = os.path.join(d, "sound_assets", spec)
                os.makedirs(os.path.dirname(dst), exist_ok=True)
                shutil.copyfile(wav, dst)
                copied += 1
            row = {h: "" for h in header}
            row.update(Name=alias, FileSpec=spec, Template=S.TEMPLATE_2D, VolMin=S.VOLUME, VolMax=S.VOLUME)
            rows.append([row[h] for h in header])
            key = "plr_%s_%s" % (ch, ev)
            hooks.setdefault(key, []).append(alias)
            sheet_rows.append({"id": "v_bw_%s_%s_%02d" % (ch, ev, count[ev]), "kind": "line", "event": ev,
                               "speaker": hero, "alias": alias, "text": ln.get("text", ""), "planned": ln.get("id") in mine,
                               "from": ln.get("id")})
        if not body_of or hero not in body_of.values():
            cant.append("%s: no zm_outbreak_jedi_/hero_ body in his player_characters.json gives this speaker - set "
                        "player.bw_vo_char = \"%s\" on a map that wants it" % (hero, ch))
    events = sorted({r["event"] for r in sheet_rows})
    manual = [e for e in events if e not in AUTO]
    csvs = []
    for i in range(0, max(1, len(rows)), S.ROWS_PER_CSV):
        part = rows[i:i + S.ROWS_PER_CSV]
        name = CSV_NAME if i == 0 else "%s_%d" % (CSV_NAME, i // S.ROWS_PER_CSV + 1)
        p = T.write_text(os.path.join(d, "sound", "aliases", name + ".csv"), S.csv_text(header, part))
        csvs.append({"name": name, "file": p, "rows": len(part)})
    T.write_json(os.path.join(d, "sound", "zoneconfig", "blackwing_vo_szc_sources.json"),
                 [{"Type": "ALIAS", "Name": c["name"], "Filename": c["name"] + ".csv", "Specs": []} for c in csvs])
    T.write_text(os.path.join(d, "scripts", "zm", "zm_blackwing_vo_bo3.gsc"), gsc_text(hooks, body_of))
    T.write_json(os.path.join(d, "sheets", "voices_blackwing.json"), sheet_rows)
    T.write_json(os.path.join(d, "hooks.json"), {"hooks": hooks, "body_to_char": body_of, "auto": AUTO, "manual_events": manual})
    T.write_text(os.path.join(d, "cant_map.txt"), "What could not map to BO3 (%d)\n\n" % len(cant) + "\n".join(cant) + "\n"
                 "\nBO7 voice slots (data\\bo7_vo_slots_real.json) have no BO3 twin: BO3 has no operator battlechatter table,\n"
                 "so the Voice Maker's per-slot picks become plain hooks per BO3 event (planned lines first).\n")
    try:
        import sound_budget
        budget = sound_budget.bo3_alias_check([c["file"] for c in csvs])
    except Exception as e:  # noqa: BLE001
        budget = {"verdict": "?", "error": str(e)}
    T.write_text(os.path.join(d, "README.txt"), T.readme("Blackwing hero voices for Black Ops III", [
        "Our hero lines as BO3 aliases + hooks. Nothing was copied into the BO3 project by the tool.",
        "",
        "Layout (the owner's): sound_assets\\zm_outbreak\\<wav> (already in his project; FileSpec points there),",
        "sound\\aliases\\%s.csv, sound\\zoneconfig\\<map>.szc Sources += the entries of" % CSV_NAME,
        "sound\\zoneconfig\\blackwing_vo_szc_sources.json; his build copies alias csvs to share\\raw\\sound\\aliases.",
        "",
        "His maps: merge sheets\\voices_blackwing.json rows into sheets\\voices.json (outbreak_voices.gsc plays them;",
        "  tools\\gen_gsc.py regenerates _tuning_voices*.gsc) - or skip it: his sheet already has these lines.",
        "Other maps: scripts\\zm\\zm_blackwing_vo_bo3.gsc (#using + scriptparsetree,scripts/zm/zm_blackwing_vo_bo3.gsc).",
        "  Wired by itself: %s." % ", ".join("%s (%s)" % kv for kv in AUTO.items()),
        "  Call yourself: level notify( \"bw_vo\", \"<event>\", player );  for %s." % ", ".join(manual),
        "",
        "Exported %d lines of %d heroes in %d hooks, %d csv; %d wav copied; %d can't map (cant_map.txt)." % (
            len(rows), len({r["speaker"] for r in sheet_rows}), len(hooks), len(csvs), copied, len(cant)),
        "Alias budget: %s" % (budget or {}).get("text", (budget or {}).get("verdict", "?")),
    ]))
    say("BO3 voice export -> %s (%d aliases, %d hooks, %d can't map)" % (d, len(rows), len(hooks), len(cant)))
    return {"out": d, "aliases": len(rows), "hooks": len(hooks), "csv": csvs, "cant_map": cant, "copied": copied,
            "budget": budget}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--out", help="export root (default D:\\zm_bo7_staging\\bo3_export)")
    ap.add_argument("--heroes", help="comma list of hero keys (default all)")
    ap.add_argument("--copy-audio", action="store_true", help="also copy every wav into the export (for a new project)")
    a = ap.parse_args(argv)
    only = set(a.heroes.split(",")) if a.heroes else None
    export(a.out, only, a.copy_audio)
    return 0


if __name__ == "__main__":
    sys.exit(main())
