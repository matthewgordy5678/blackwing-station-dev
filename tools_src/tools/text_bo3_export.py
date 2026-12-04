r"""text_bo3_export.py - the Text Maker's "Target: BO3" output (12-01, claude-bo3-char-voice-text).

Every player-facing string the Text Maker scanned (data\text\strings.json; area "test" left out) as a Black Ops III
localized strings file in the owner's format (his community_assets\sat_perks\share\raw\localizedstrings\
perkmachines.str: VERSION / CONFIG / FILENOTES header, REFERENCE + LANG_ENGLISH pairs, &&1 for a value).

  REFERENCE  = the string id in capitals, [A-Z0-9_] only (perk.jugg.name -> PERK_JUGG_NAME); too long -> cut + hash
  in game    = &BLACKWING_<REFERENCE>  (file blackwing.str -> prefix BLACKWING_), zone line  localize,blackwing
  values     = Lua / GSC format codes %s %d %i %.1f -> &&1 &&2 ... in order; %% -> %
  languages  = saved Text Maker translations (strings.json "translations": de / fr / es / it / pt / pl / ru / ja ...)
               -> LANG_GERMAN, LANG_FRENCH ... lines under the same REFERENCE

Out: D:\zm_bo7_staging\bo3_export\text\  (BW_BO3_EXPORT_OUT moves the root)
  share\raw\localizedstrings\blackwing.str   (his build reads .str files from share\raw\localizedstrings)
  zone\blackwing_text.zone                   localize,blackwing
  string_refs.json                           id -> &BLACKWING_<REF>, text, area (for scripts: SetHintString(&"..."))
  cant_map.txt  README.txt
Offline only: never runs the BO3 linker, never writes his project or usermaps, never touches Kronos.

  py -3.12 tools\text_bo3_export.py [--out DIR] [--areas perk,hero] [--name blackwing]
"""
import argparse
import hashlib
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import bo3_target as T  # noqa: E402

STRINGS_JSON = os.path.join(T.REPO, "data", "text", "strings.json")
KIND = "text"
FILE_NAME = "blackwing"
SKIP_AREAS = {"test"}
REF_MAX = 56                     # REFERENCE length kept short (the in-game name adds the file prefix)
TEXT_MAX = 1023                  # longer texts are cut by the game's string table
LANGS = {"en": "LANG_ENGLISH", "fr": "LANG_FRENCH", "de": "LANG_GERMAN", "it": "LANG_ITALIAN", "es": "LANG_SPANISH",
         "ru": "LANG_RUSSIAN", "pl": "LANG_POLISH", "ja": "LANG_JAPANESE", "pt": "LANG_PORTUGUESE",
         "zh": "LANG_SIMPLIFIED_CHINESE", "zh_tw": "LANG_TRADITIONAL_CHINESE", "ko": "LANG_KOREAN", "ar": "LANG_ARABIC"}
FMT = re.compile(r"%%|%[-+0#]*\d*(?:\.\d+)?[sdifgxXq](?![A-Za-z])")   # no space flag: "20% damage" is text


def load_json(p, default=None):
    try:
        with open(p, encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return default


def ref_of(sid, used):
    r = re.sub(r"_+", "_", re.sub(r"[^A-Z0-9]+", "_", str(sid).upper())).strip("_") or "TEXT"
    if r[0].isdigit():
        r = "T_" + r
    if len(r) > REF_MAX:
        r = r[:REF_MAX - 9].rstrip("_") + "_" + hashlib.sha1(str(sid).encode("utf-8")).hexdigest()[:8].upper()
    base, n = r, 2
    while r in used:
        r = "%s_%d" % (base, n)
        n += 1
    used.add(r)
    return r


def to_bo3(text):
    """-> (BO3 text, problems). Format codes -> &&n; quotes / newlines escaped for the .str file"""
    probs, n = [], [0]

    def sub(m):
        if m.group(0) == "%%":
            return "%"
        n[0] += 1
        return "&&%d" % n[0]
    t = FMT.sub(sub, str(text))
    if n[0] > 9:
        probs.append("more than 9 values (&&1..&&9 only)")
    if len(t) > TEXT_MAX:
        probs.append("longer than %d characters (cut)" % TEXT_MAX)
        t = t[:TEXT_MAX]
    if any(ord(c) > 0xFFFF for c in t):
        probs.append("characters outside the BO3 fonts (emoji ...)")
        t = "".join(c for c in t if ord(c) <= 0xFFFF)
    t = t.replace("\\", "\\\\").replace('"', '\\"').replace("\r", "").replace("\n", "\\n").replace("\t", " ")
    return t, probs


def export(out=None, areas=None, name=FILE_NAME, strings_json=STRINGS_JSON, say=print):
    if out:
        os.environ["BW_BO3_EXPORT_OUT"] = out
    doc = load_json(strings_json, {}) or {}
    strings = doc.get("strings") or []
    trans = doc.get("translations") or {}
    d = T.out_dir(KIND)
    prefix = name.upper() + "_"
    used, refs, cant, body = set(), {}, [], []
    lang_used = {}
    for lang in trans:
        if lang.lower() not in LANGS:
            cant.append("translation '%s': no BO3 language for this code (BO3: %s)" % (lang, ", ".join(sorted(LANGS))))
    for s in sorted(strings, key=lambda x: x.get("id", "")):
        if s.get("area") in SKIP_AREAS or (areas and s.get("area") not in areas):
            continue
        text = s.get("text")
        if not isinstance(text, str) or not text.strip():
            continue
        if all(k == "unclear" for k, *_r in (s.get("where") or [["unclear"]])):
            cant.append("%s: only in files of an unknown generator (Text Maker 'unclear') - exported, check it" % s["id"])
        r = ref_of(s["id"], used)
        t, probs = to_bo3(text)
        for p in probs:
            cant.append("%s: %s" % (s["id"], p))
        body.append("REFERENCE\t\t\t%s" % r)
        body.append("LANG_ENGLISH\t\t\t\"%s\"" % t)
        for lang, rows in sorted(trans.items()):
            L = LANGS.get(lang.lower())
            if L and L != "LANG_ENGLISH" and rows.get(s["id"]):
                body.append("%s\t\t\t\"%s\"" % (L, to_bo3(rows[s["id"]])[0]))
                lang_used[L] = lang_used.get(L, 0) + 1
        body.append("")
        refs[s["id"]] = {"ref": "&" + prefix + r, "reference": r, "area": s.get("area"), "text": text,
                         "values": len(FMT.findall(text)) - text.count("%%")}
    head = ['VERSION\t\t\t"1"', 'CONFIG\t\t\t"C:\\projects\\cod\\t5\\bin\\StringEd.cfg"',
            'FILENOTES\t\t\t"Blackwing Text Maker, Target: BO3 (%s): %d strings"' % (T.stamp(), len(refs)), ""]
    T.write_text(os.path.join(d, "share", "raw", "localizedstrings", name + ".str"),
                 "\n".join(head + body) + "\nENDMARKER\n", crlf=True)
    T.write_text(os.path.join(d, "zone", "blackwing_text.zone"), "localize,%s\n" % name)
    T.write_json(os.path.join(d, "string_refs.json"), refs)
    T.write_text(os.path.join(d, "cant_map.txt"), "What could not map to BO3 (%d)\n\n" % len(cant) + "\n".join(cant) + "\n"
                 "\nNot a BO3 string: the BO7 Lua menus build some texts at run time (joined pieces); only the scanned\n"
                 "literals are here. BO3 shows a localized string only where a script / menu asks for &%s<REFERENCE>.\n" % prefix)
    by_area = {}
    for v in refs.values():
        by_area[v["area"]] = by_area.get(v["area"], 0) + 1
    T.write_text(os.path.join(d, "README.txt"), T.readme("Blackwing text for Black Ops III", [
        "Text Maker strings as a BO3 localized strings file (the owner's .str format). Nothing was copied into the BO3",
        "project by the tool.",
        "",
        "1. Copy share\\raw\\localizedstrings\\%s.str into <BO3 root>\\share\\raw\\localizedstrings\\ (his build_mod.ps1" % name,
        "   copies perkmachines.str there the same way).",
        "2. Zone: add  localize,%s  (zone\\blackwing_text.zone) to the map's or the mod's .zone." % name,
        "3. Use: GSC  self SetHintString( &\"%sPERK_JUGG_NAME\" );  Lua  Engine.Localize( \"%sPERK_JUGG_NAME\" );" % (prefix, prefix),
        "   string_refs.json maps every Text Maker id to its reference. A text with values (&&1) takes them as",
        "   extra arguments: SetHintString( &\"...\", cost ).",
        "",
        "Exported %d strings (%s); languages: English%s; %d notes (cant_map.txt)." % (
            len(refs), ", ".join("%s %d" % kv for kv in sorted(by_area.items())),
            "".join(", %s %d" % kv for kv in sorted(lang_used.items())), len(cant)),
    ]))
    say("BO3 text export -> %s (%d strings, %d notes)" % (d, len(refs), len(cant)))
    return {"out": d, "strings": len(refs), "by_area": by_area, "langs": lang_used, "cant_map": cant}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--out", help="export root (default D:\\zm_bo7_staging\\bo3_export)")
    ap.add_argument("--areas", help="comma list of Text Maker areas (default all but test)")
    ap.add_argument("--name", default=FILE_NAME, help="the .str file name = the reference prefix")
    a = ap.parse_args(argv)
    export(a.out, set(a.areas.split(",")) if a.areas else None, a.name)
    return 0


if __name__ == "__main__":
    sys.exit(main())
