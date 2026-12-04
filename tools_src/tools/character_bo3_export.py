r"""character_bo3_export.py - the Character Maker's "Target: BO3" output (12-01, claude-bo3-char-voice-text).

Every Character Maker hero (data\characters\characters.json) becomes a Black Ops III playable character in the
owner's own setup (his BO3 mod, READ ONLY):
  * heroes  = rows of his sheets\player_characters.json (kind "model", role "hero", body / face / attach / order /
              outfits), dealt by his scripts\zm\outbreak_heroes.gsc (tools\gen_gsc.py makes the GSC from the sheet)
  * slots   = his source_data\zm_outbreak_characters.gdt: the stock character models c_zom_*_mpc_fb (body),
              _viewhands, _viewlegs replaced BY NAME (the game draws a player from the character table). A hero with
              "bo3_slot": 0..8 in characters.json takes that slot's body here; arms / legs stay his template's.
  * signature perks = rows of his sheets\signature_perks.json "characters" (name / side / perk / kind / value)

Body of each hero, in this order (only the owner's own assets or stock BO3 names ever reach the output):
  1. its bo3_id row in his player_characters.json (his own fitted model)            source "owner"
  2. a BO3 multiplayer specialist by name (OUTRIDER, SERAPH ...: stock c_t7_mp_*)  source "stock"
  3. data\bo3_export\model_map.json (the Map Maker's BO7 -> BO3 model map)        source "model_map"
  else it is listed in cant_map.txt (a BO7 body cannot ship in BO3).

Out: D:\zm_bo7_staging\bo3_export\characters\  (BW_BO3_EXPORT_OUT moves the root)
  sheets\player_characters_blackwing.json   rows to merge into his sheets\player_characters.json
  sheets\signature_perks_blackwing.json     "characters" rows for his sheets\signature_perks.json
  source_data\blackwing_characters.gdt      slot body / viewhands / viewlegs entries (+ GDT for bodies that have none)
  zone\blackwing_characters.zone            xmodel lines (bodies, outfits, slot models)
  scripts\zm\zm_blackwing_characters_bo3.gsc  the hero table for a map without his outbreak_heroes.gsc
  roster_bo3.json  cant_map.txt  README.txt
Offline only: never runs the BO3 linker, never writes his project or usermaps, never touches Kronos.

  py -3.12 tools\character_bo3_export.py [--out DIR] [--ids 1,2,3] [--no-gdt-scan]
"""
import argparse
import glob
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import bo3_target as T  # noqa: E402

CHARS_JSON = os.path.join(T.REPO, "data", "characters", "characters.json")
MODEL_MAP = os.path.join(T.DATA, "model_map.json")
KIND = "characters"
SLOT_GDT = os.path.join("source_data", "zm_outbreak_characters.gdt")
# BO3 multiplayer specialists: shown name -> stock body (Mod Tools zone_source\all\assetlist names; the owner already
# ships Ruin / Battery / Prophet as c_t7_mp_<code>_mpc_fb1 from the Mod Tools' own model_export)
SPECIALISTS = {
    "RUIN": "c_t7_mp_warrior_mpc_fb1", "BATTERY": "c_t7_mp_battery_mpc_fb1", "PROPHET": "c_t7_mp_technomancer_mpc_fb1",
    "OUTRIDER": "c_t7_mp_hunter_mpc_fb1_skin1", "SERAPH": "c_t7_mp_gunslinger_mpc_fb1_skin1",
    "NOMAD": "c_t7_mp_nomad_mpc_fb1_skin1", "REAPER": "c_t7_mp_reaper_mpc_fb1_skin1",
    "SPECTRE": "c_t7_mp_assassin_mpc_fb1_skin1", "FIREBREAK": "c_t7_mp_firebreak_mpc_fb1_skin1",
}
# the ones the Mod Tools ship as model files (the rest are only in the stock fastfiles' asset lists: link test first)
SPECIALISTS_IN_MODTOOLS = {"c_t7_mp_warrior_mpc_fb1", "c_t7_mp_battery_mpc_fb1", "c_t7_mp_technomancer_mpc_fb1"}
CHUNK = 150   # rows per GSC function (the owner splits his generated tables the same way)
SLOT_NAMES = ["dempsey", "nikolai", "richtofen", "takeo", "beast", "boxer", "detective", "femme", "magician"]


def load_json(p, default=None):
    try:
        with open(p, encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return default


def slug(s):
    return re.sub(r"_+", "_", re.sub(r"[^a-z0-9]+", "_", str(s or "").lower())).strip("_")


def base_name(shown):
    return re.sub(r"\s*\([^()]*\)\s*$", "", str(shown or "")).strip()


# ---------------------------------------------------------------- the owner's project (read only)
def owner_sheet(bo3=None):
    rows = load_json(os.path.join(bo3 or T.bo3_project(), "sheets", "player_characters.json"), []) or []
    return {r.get("id"): r for r in rows if isinstance(r, dict) and r.get("id")}


def owner_sig(bo3=None):
    return load_json(os.path.join(bo3 or T.bo3_project(), "sheets", "signature_perks.json"), {}) or {}


def owner_zone_models(bo3=None):
    out = set()
    for z in glob.glob(os.path.join(bo3 or T.bo3_project(), "zone_source", "*.zone")):
        try:
            with open(z, encoding="utf-8", errors="replace") as fh:
                for line in fh:
                    if line.startswith("xmodel,"):
                        out.add(line.strip()[7:])
        except OSError:
            pass
    return out


GDT_ENTRY = re.compile(r'^\s*"([^"]+)" \( "(\w+)\.gdf" \)')
GDT_FILE = re.compile(r'^\s*"filename" "([^"]*)"')


def owner_gdt_xmodels(bo3=None):
    """{xmodel name: filename} of every xmodel entry in his source_data\\*.gdt (streamed: one file is 90 MB)"""
    out = {}
    for g in glob.glob(os.path.join(bo3 or T.bo3_project(), "source_data", "*.gdt")):
        cur = None
        try:
            with open(g, encoding="utf-8", errors="replace") as fh:
                for line in fh:
                    m = GDT_ENTRY.match(line)
                    if m:
                        cur = m.group(1) if m.group(2) == "xmodel" else None
                        continue
                    if cur:
                        f = GDT_FILE.match(line)
                        if f:
                            out.setdefault(cur, f.group(1))
                            cur = None
        except OSError:
            pass
    return out


def slot_gdt_entries(bo3=None):
    """[(name, entry text)] of his zm_outbreak_characters.gdt xmodel entries (the 9 slots x body/viewhands/viewlegs)"""
    p = os.path.join(bo3 or T.bo3_project(), SLOT_GDT)
    try:
        with open(p, encoding="utf-8", errors="replace") as fh:
            lines = fh.read().splitlines()
    except OSError:
        return []
    out, i = [], 0
    while i < len(lines):
        m = GDT_ENTRY.match(lines[i])
        if m and m.group(2) == "xmodel":
            j, depth, started = i + 1, 0, False
            while j < len(lines):
                s = lines[j].strip()
                if s == "{":
                    depth += 1
                    started = True
                elif s == "}":
                    depth -= 1
                    if started and depth == 0:
                        break
                j += 1
            out.append((m.group(1), "\n".join(lines[i:j + 1])))
            i = j + 1
        else:
            i += 1
    return out


def model_map_lookup(name, mm):
    if not name or not mm:
        return None
    for key in ("manual", "bo7_to_bo3"):
        v = (mm.get(key) or {}).get(name)
        if v:
            return v
    return None


# ---------------------------------------------------------------- export
def resolve(h, sheet, mm):
    """-> dict(source, body, row) or dict(source=None, why=...)"""
    rid = h.get("bo3_id")
    if rid and rid in sheet and sheet[rid].get("body"):
        return {"source": "owner", "body": sheet[rid]["body"], "row": sheet[rid]}
    name = str(h["row"].get("name", "")).upper()
    key = re.sub(r"\s*\(.*$", "", name).strip()
    if key in SPECIALISTS:
        return {"source": "stock", "body": SPECIALISTS[key], "row": None}
    for cand in (h["row"].get("bo3_export"), h.get("body"), h["row"].get("bo7_skin")):
        v = model_map_lookup(cand, mm)
        if v:
            return {"source": "model_map", "body": v, "row": None}
    why = "no BO3 row (bo3_id), not a BO3 specialist, BO7 body %s not in model_map.json" % (h.get("body") or "-")
    return {"source": None, "why": why}


def hero_row(h, res, order):
    """a row in the owner's player_characters.json format"""
    r = res.get("row")
    if r:
        row = {k: r[k] for k in ("id", "kind", "role", "shown_name", "body", "face", "head", "attach", "order",
                                 "body_scale", "outfits", "credit", "built") if k in r}
        shown = str(h["row"].get("name", ""))
        if shown and shown.upper() != str(r.get("shown_name", "")).upper():
            row["shown_name_blackwing"] = shown.title()
    else:
        shown = base_name(h["row"].get("name", "")).title() or "Hero %d" % h["idx"]
        row = {"id": "model_bw_%s" % (slug(h["row"].get("name")) or h["idx"]), "kind": "model", "role": "hero",
               "shown_name": shown, "body": res["body"], "face": slug(base_name(h["row"].get("name"))),
               "attach": True, "order": order, "built": res["source"] == "stock",
               "credit": "stock Black Ops III model (Treyarch / Activision)" if res["source"] == "stock"
               else "owner's model from data\\bo3_export\\model_map.json"}
    row["bw_idx"] = h["idx"]
    row["bw_source"] = res["source"]
    if h.get("bo3_slot") is not None:
        row["bw_slot"] = h["bo3_slot"]
    return row


def sig_row(h, res):
    s = h.get("sig")
    if not s or len(s) < 4:
        return None
    name = base_name((res.get("row") or {}).get("shown_name") or h["row"].get("name", "")).strip()
    if not res.get("row"):
        name = name.title()
    return {"name": name, "side": str(s[0]).lower(), "perk": s[1], "kind": s[2], "value": s[3]}


def slot_gdt_text(entries, slot_bodies, gdt_files, extra_bodies):
    """his slot entries with the filename of a re-assigned slot body swapped; + entries for bodies without a GDT"""
    parts = ["{"]
    tmpl = None
    for name, text in entries:
        if name.endswith("_mpc_fb") and tmpl is None:
            tmpl = (name, text)
        new_body = slot_bodies.get(name)
        if new_body and new_body in gdt_files:
            fn = gdt_files[new_body]          # as written in his GDT (backslashes already doubled)
            text = re.sub(r'("filename" ")[^"]*(")', lambda m: m.group(1) + fn + m.group(2), text, count=1)
            text = "\t// Blackwing slot %s -> %s\n" % (name, new_body) + text
        parts.append(text)
    for body, fn in extra_bodies:
        if tmpl is None:
            break
        t = tmpl[1].replace('"%s" (' % tmpl[0], '"%s" (' % body, 1)
        t = re.sub(r'("filename" ")[^"]*(")', lambda m: m.group(1) + fn + m.group(2), t, count=1)
        parts.append("\t// Blackwing: no GDT entry for this body in the owner's source_data (cloned from %s)\n%s" % (tmpl[0], t))
    parts.append("}")
    return "\n".join(parts) + "\n"


def gsc_text(rows):
    L = ["// scripts/zm/zm_blackwing_characters_bo3.gsc - Blackwing Character Maker, Target: BO3 (%s)." % T.stamp(),
         "// The hero table for a map WITHOUT the owner's outbreak_heroes.gsc (his maps: merge",
         "// sheets\\player_characters_blackwing.json into sheets\\player_characters.json and run tools\\gen_gsc.py instead).",
         "// give_look() attaches the hero body the way his heroes do (attach = true: a blank body + the hero attached).",
         "// No #insert / macros, no [] literals, no foreach: also compiles with acts gscc -g bo3 (the offline check).",
         "#using scripts\\codescripts\\struct;",
         "#using scripts\\shared\\system_shared;",
         "",
         "#namespace zm_blackwing_characters_bo3;",
         "",
         "function autoexec __init__sytem__()",
         "{",
         "    system::register( \"zm_blackwing_characters_bo3\", &__init__, undefined, undefined );",
         "}",
         "",
         "function __init__()",
         "{",
         "    level.bw_heroes = array();"]
    parts = [rows[i:i + CHUNK] for i in range(0, len(rows), CHUNK)]
    for n in range(len(parts)):
        L.append("    add_part%d();" % (n + 1))
    L.append("}")
    for n, part in enumerate(parts):
        L += ["", "function add_part%d()" % (n + 1), "{"]
        for r in part:
            L.append("    add( %d, \"%s\", \"%s\", \"%s\" );" % (r["bw_idx"], str(r["shown_name"]).replace('"', "'"),
                                                          r["body"], r.get("face") or ""))
        L.append("}")
    L += ["",
          "function add( idx, name, body, face )",
          "{",
          "    h = SpawnStruct();",
          "    h.idx = idx;",
          "    h.name = name;",
          "    h.model = body;",
          "    h.face = face;",
          "    level.bw_heroes[ level.bw_heroes.size ] = h;",
          "}",
          "",
          "function find( name )",
          "{",
          "    for ( i = 0; i < level.bw_heroes.size; i++ )",
          "        if ( level.bw_heroes[ i ].name == name )",
          "            return level.bw_heroes[ i ];",
          "    return undefined;",
          "}",
          "",
          "function give_look( player, h )",
          "{",
          "    if ( !isdefined( h ) )",
          "        return;",
          "    if ( isdefined( player.bw_attached ) )",
          "        player Detach( player.bw_attached );",
          "    player Attach( h.model );",
          "    player.bw_attached = h.model;",
          "    player.outbreak_player_look = h.model;   // the name the owner's voice script reads",
          "}",
          ""]
    return "\n".join(L)


def export(out=None, only=None, chars_json=CHARS_JSON, heroes=None, bo3=None, scan_gdt=True, say=print):
    if out:
        os.environ["BW_BO3_EXPORT_OUT"] = out
    bo3 = bo3 or T.bo3_project()
    if heroes is None:
        heroes = (load_json(chars_json, {}) or {}).get("heroes", [])
    sheet = owner_sheet(bo3)
    sig_sheet = owner_sig(bo3)
    mm = load_json(MODEL_MAP, {}) or {}
    zone_have = owner_zone_models(bo3)
    gdt_files = owner_gdt_xmodels(bo3) if scan_gdt else {}
    d = T.out_dir(KIND)
    rows, sigs, cant, roster, models = [], [], [], [], []
    order = 1 + max([int(r.get("order") or 0) for r in sheet.values() if isinstance(r.get("order"), (int, float))] or [0])
    for h in sorted(heroes, key=lambda x: x.get("idx", 0)):
        if h.get("idx", 0) <= 0:
            continue                                   # RANDOM: the menu's pick, not a character
        if only and h["idx"] not in only:
            continue
        name = h["row"].get("name", "")
        res = resolve(h, sheet, mm)
        if not res.get("source"):
            cant.append("hero %d %s: %s" % (h["idx"], name, res["why"]))
            roster.append({"idx": h["idx"], "name": name, "bo3": None, "why": res["why"]})
            continue
        row = hero_row(h, res, order)
        if not res.get("row"):
            order += 1
        rows.append(row)
        models.append(row["body"])
        for o in row.get("outfits") or []:
            if o.get("model"):
                models.append(o["model"])
        if h.get("outfits") and not row.get("outfits"):
            cant.append("hero %d %s: %d BO7 outfit(s) - BO7 skins have no BO3 model (his sheet has no outfits row)"
                        % (h["idx"], name, len(h["outfits"])))
        if res["source"] == "stock" and row["body"] not in SPECIALISTS_IN_MODTOOLS:
            cant.append("hero %d %s: stock %s is only in the stock asset lists, not the Mod Tools' model_export "
                        "(link test first)" % (h["idx"], name, row["body"]))
        if res.get("row") and res["row"].get("built") is False:
            cant.append("hero %d %s: his row %s is not built yet" % (h["idx"], name, row["id"]))
        s = sig_row(h, res)
        if s:
            sigs.append(s)
        roster.append({"idx": h["idx"], "name": name, "bo3": row["id"], "body": row["body"], "source": res["source"],
                       "in_his_zone": row["body"] in zone_have, "has_gdt": row["body"] in gdt_files or res["source"] == "stock",
                       "slot": h.get("bo3_slot"), "voice": h.get("voice")})
    # slots: his 9 stock character slots; a hero with bo3_slot takes that slot's body
    slot_bodies = {}
    for r in rows:
        s = r.get("bw_slot")
        if isinstance(s, int) and 0 <= s < len(SLOT_NAMES):
            stock = [x for x in sheet.values() if x.get("kind") == "slot" and x.get("index") == s]
            sname = (stock[0].get("stock") if stock else "") or ("c_zom_der_%s" % SLOT_NAMES[s] if s < 4 else "c_zom_zod_%s" % SLOT_NAMES[s])
            slot_bodies[sname + "_mpc_fb"] = r["body"]
            if r["body"] not in gdt_files:
                cant.append("slot %d (%s): %s has no GDT filename in his source_data - slot left as it is" % (s, sname, r["body"]))
    entries = slot_gdt_entries(bo3)
    extra = []
    for b in sorted(set(models)):
        if b in gdt_files or b.startswith("c_") or b in zone_have or not scan_gdt:    # c_* = stock BO3 names (no GDT of his)
            continue
        if glob.glob(os.path.join(bo3, "model_export", "**", b + ".xmodel_*"), recursive=True):
            sub = os.path.relpath(glob.glob(os.path.join(bo3, "model_export", "**", b + ".xmodel_*"), recursive=True)[0],
                                  os.path.join(bo3, "model_export"))
            extra.append((b, sub.replace("\\", "\\\\")))
        else:
            cant.append("body %s: no GDT entry and no model_export file in his project" % b)
    T.write_text(os.path.join(d, "source_data", "blackwing_characters.gdt"), slot_gdt_text(entries, slot_bodies, gdt_files, extra))
    zone = ["// Blackwing characters (Character Maker, Target: BO3, %s). Lines his zone already has are marked." % T.stamp()]
    for n, _t in entries:
        zone.append("xmodel,%s" % n)
    for b in sorted(set(models)):
        zone.append("xmodel,%s%s" % (b, "" if b not in zone_have else "        // already in his zone"))
    T.write_text(os.path.join(d, "zone", "blackwing_characters.zone"), "\n".join(zone) + "\n")
    T.write_json(os.path.join(d, "sheets", "player_characters_blackwing.json"), rows)
    T.write_json(os.path.join(d, "sheets", "signature_perks_blackwing.json"),
                 {"about": "rows for the 'characters' list of sheets\\signature_perks.json (then tools\\gen_signature_perks.py)",
                  "characters": sigs})
    T.write_text(os.path.join(d, "scripts", "zm", "zm_blackwing_characters_bo3.gsc"), gsc_text(rows))
    T.write_json(os.path.join(d, "roster_bo3.json"), roster)
    T.write_text(os.path.join(d, "cant_map.txt"), "What could not map to BO3 (%d)\n\n" % len(cant) + "\n".join(cant) + "\n")
    src = {}
    for r in rows:
        src[r["bw_source"]] = src.get(r["bw_source"], 0) + 1
    new_rows = [r for r in rows if r["bw_source"] != "owner"]
    T.write_text(os.path.join(d, "README.txt"), T.readme("Blackwing characters for Black Ops III", [
        "Character Maker heroes in the owner's BO3 character setup. Nothing was copied into the BO3 project by the tool.",
        "",
        "His maps (zm_battlefront_outbreak & co.):",
        "1. sheets\\player_characters_blackwing.json: rows with bw_source 'owner' are HIS rows (compare: shown_name_blackwing",
        "   = a rename made in the Character Maker); merge the %d new rows into sheets\\player_characters.json." % len(new_rows),
        "2. sheets\\signature_perks_blackwing.json: copy changed rows into signature_perks.json 'characters', then",
        "   tools\\gen_signature_perks.py.",
        "3. tools\\gen_gsc.py regenerates the hero GSC from the sheet; zone\\blackwing_characters.zone lists the xmodel lines",
        "   (marked = his zone has it already).",
        "4. source_data\\blackwing_characters.gdt = his zm_outbreak_characters.gdt slot entries (c_zom_*_mpc_fb / _viewhands /",
        "   _viewlegs) with any bo3_slot re-assignment applied, plus GDT entries for bodies that had none. Put it in",
        "   source_data\\ in place of zm_outbreak_characters.gdt only if a slot changed.",
        "",
        "A map without his scripts: scripts\\zm\\zm_blackwing_characters_bo3.gsc (hero table + give_look(player, hero)),",
        "  #using it and add  scriptparsetree,scripts/zm/zm_blackwing_characters_bo3.gsc  + the zone lines.",
        "",
        "Exported %d heroes (%s), %d signature perks; %d could not map (cant_map.txt)." % (
            len(rows), ", ".join("%s %d" % kv for kv in sorted(src.items())), len(sigs), len(cant)),
        "Only the owner's own models or stock BO3 names are used; a BO7 body never reaches these files.",
    ]))
    say("BO3 character export -> %s (%d heroes, %d can't map)" % (d, len(rows), len(cant)))
    return {"out": d, "heroes": len(rows), "sources": src, "sigs": len(sigs), "cant_map": cant, "rows": rows}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--out", help="export root (default D:\\zm_bo7_staging\\bo3_export)")
    ap.add_argument("--ids", help="comma list of hero idx (default all)")
    ap.add_argument("--no-gdt-scan", action="store_true", help="skip reading his source_data GDTs (faster)")
    a = ap.parse_args(argv)
    only = {int(x) for x in a.ids.split(",")} if a.ids else None
    r = export(a.out, only, scan_gdt=not a.no_gdt_scan)
    print("sources:", r["sources"])
    return 0


if __name__ == "__main__":
    sys.exit(main())
