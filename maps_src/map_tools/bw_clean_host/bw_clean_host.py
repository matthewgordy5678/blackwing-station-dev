#!/usr/bin/env python3
"""bw_clean_host.py — clean a BO7 host map for a Blackwing build.

What "clean" can and cannot mean (proven across the map tools):
the host's SCRIPT-PLACED things can be deleted by GSC at match start —
its doors, perk machines, wall-buys, mystery box, zombie spawners,
triggers and props. The host's BAKED-IN things cannot: ground, rocks,
buildings and sky are brush/worldspawn inside the map file itself, and
no GSC can delete them (that is the native work, still blocked). A
clean host is therefore: script layer emptied by this tool + a build
that covers or lifts above the baked layer (Kino was lifted 4,300
units for exactly this reason).

Owner decision (2026-12-08): removing the HOST's doors, perks, box,
wall-buys and spawners is allowed for clean-host work — list first,
per map, owner OK on each list. (The 12-01 protections still govern
everywhere else; this tool is the named exception, for hosts whose
gameplay the build replaces with its own.)

This tool reads a host entity dump (the map_clear_replace dump /
parse-dump JSON: {"entities": [...]}) and produces, for ONE map:

  list    a removal list grouped by category — the document Matthew
          approves per map before anything is installed. Default mode.
  gsc     the delete() GSC block for an approved list (named entities
          by targetname; unnamed script_models by model + origin
          match — the proven getentarray / distance2d / model-guard
          constructs from map_clear_replace). Writing the GSC installs
          nothing; it is a file for Claude to merge after approval.

Classification in clean mode:
  REMOVE  script entities (script_model / script_brushmodel) and named
          gameplay entities: props, doors, machines, buyables, mystery
          box, host zombie spawners / risers, host triggers.
  KEEP    player starts (the engine needs them for the first spawn;
          the pack moves players to its own anchor right after),
          our own pack props (bw_ / kmod_ / blackwing), brush /
          worldspawn (cannot be deleted — listed so the list is honest
          about what stays), and anything with no classname (cannot be
          confirmed erasable — the safe side is to leave it).
  --remove-player-starts exists for completeness and is labelled
  DANGEROUS in the output; a map with no player start may not start.

GSC follows the team rules: state in level. fields, no literal 0
(written int("0")).

Usage
-----
  py -3.12 bw_clean_host.py list --entities host_entities.json
             [--out removal_list.md] [--json plan.json]
  py -3.12 bw_clean_host.py gsc --entities host_entities.json
             --out bw_clean_host.gsc [--key imp_kino]
             [--remove-player-starts]
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path

SCRIPT_CLASSNAMES = {"script_model", "script_brushmodel"}
OWN_PROP = ("bw_", "kmod_", "blackwing")
CATEGORIES = [
    ("mystery box", ("mystery", "magic_box")),
    ("doors", ("door",)),
    ("perk machines", ("perk", "machine")),
    ("wall-buys", ("wallbuy", "buyable", "buy")),
    ("zombie spawns", ("spawner", "riser", "zombie_spawn", "spawn")),
    ("triggers", ("trigger",)),
    ("props", ("prop",)),
]


def categorise(ent: dict) -> str:
    hay = f"{ent.get('id') or ''} {ent.get('model') or ''} " \
          f"{ent.get('kind') or ''} {ent.get('targetname') or ''}".lower()
    for name, keys in CATEGORIES:
        if any(k in hay for k in keys):
            return name
    return "props"


def classify(ent: dict, remove_player_starts: bool = False) -> tuple[str, str]:
    eid = str(ent.get("id") or "")
    model = str(ent.get("model") or "")
    kind = str(ent.get("kind") or "")
    classname = str(ent.get("classname") or "")
    hay = f"{eid} {model} {kind}".lower()
    if any(o in hay for o in OWN_PROP):
        return "KEEP", "our own pack prop — never remove our pieces"
    if not classname:
        return "KEEP", "no classname — erasable cannot be confirmed"
    if classname in ("worldspawn", "brush") or kind.lower() == "brush":
        return "KEEP", "baked into the map file (brush/worldspawn) — GSC cannot delete it"
    is_player_start = ("player_start" in hay or "info_player" in classname
                       or "player start" in hay)
    if is_player_start and not remove_player_starts:
        return "KEEP", "player start — the engine needs it for the first spawn"
    if not ent.get("targetname") and not model:
        return "KEEP", "no model and no name — cannot be matched exactly in game (the live remover protects these too)"
    if classname in SCRIPT_CLASSNAMES or ent.get("targetname"):
        return "REMOVE", categorise(ent)
    return "KEEP", f"classname {classname} is not a script entity"


def build_plan(entities: list[dict], remove_player_starts: bool = False) -> dict:
    remove, keep = [], []
    for ent in entities:
        verdict, why = classify(ent, remove_player_starts)
        row = {"id": ent.get("id"), "classname": ent.get("classname"),
               "kind": ent.get("kind"), "model": ent.get("model"),
               "targetname": ent.get("targetname"),
               "origin": ent.get("origin"), "why": why}
        (remove if verdict == "REMOVE" else keep).append(row)
    return {"remove": remove, "keep": keep,
            "remove_player_starts": remove_player_starts}


def fmt_num(v) -> str:
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        return "int(\"0\")"
    if v == 0:
        return 'int("0")'
    if isinstance(v, float) and v.is_integer():
        return str(int(v))
    return repr(v)


def emit_gsc(plan: dict, key: str) -> str:
    lines = [
        f"// bw_clean_host for {key} — generated by bw_clean_host.py.",
        "// Deletes the host map's SCRIPT-PLACED entities at match start.",
        "// Brush/worldspawn (ground, rocks, buildings, sky) is NOT and",
        "// cannot be touched by this block. Merge only after the owner",
        "// approved this map's removal list. Not installed by itself.",
        "",
        f"function bw_clean_host_{key}()",
        "{",
    ]
    named = [r for r in plan["remove"] if r["targetname"]]
    unnamed = [r for r in plan["remove"] if not r["targetname"]]
    for r in named:
        lines.append(f"    // {r['id']} ({r['why']})")
        lines.append(f"    ents = getentarray( \"{r['targetname']}\", "
                     "\"targetname\" );")
        lines.append("    foreach ( e in ents )")
        lines.append("    {")
        lines.append("        if ( isdefined( e ) )")
        lines.append("        {")
        lines.append("            e delete();")
        lines.append("        }")
        lines.append("    }")
    if unnamed:
        lines.append("    props = getentarray( \"script_model\", "
                     "\"classname\" );")
        lines.append("    foreach ( e in props )")
        lines.append("    {")
        lines.append("        if ( !isdefined( e ) || !isdefined( e.model ) )")
        lines.append("        {")
        lines.append("            continue;")
        lines.append("        }")
        for r in unnamed:
            org = r["origin"] or [0, 0, 0]
            vec = "( " + ", ".join(fmt_num(v) for v in org[:3]) + " )"
            lines.append(f"        // {r['id']} ({r['why']})")
            if r["model"]:
                lines.append(f"        if ( e.model == \"{r['model']}\" && "
                             f"distance2d( e.origin, {vec} ) < 8 )")
            else:
                lines.append(f"        if ( distance2d( e.origin, {vec} ) < 8 )")
            lines.append("        {")
            lines.append("            e delete();")
            lines.append("            continue;")
            lines.append("        }")
        lines.append("    }")
    lines.append("}")
    lines.append("")
    return "\n".join(lines)


def render_list(plan: dict, host: str) -> str:
    out = [f"# Clean-host removal list — {host}", ""]
    by_cat: dict[str, list[dict]] = {}
    for r in plan["remove"]:
        by_cat.setdefault(r["why"], []).append(r)
    out.append(f"## REMOVE ({len(plan['remove'])}) — host script-placed, "
               "deleted at match start")
    for cat in sorted(by_cat):
        out.append(f"\n### {cat} ({len(by_cat[cat])})")
        for r in by_cat[cat]:
            out.append(f"- {r['id']}")
    out.append(f"\n## KEEP ({len(plan['keep'])}) — stays, with reasons")
    for r in plan["keep"]:
        out.append(f"- {r['id']} — {r['why']}")
    out.append("")
    out.append("Baked into the map file (ground, rocks, buildings, sky) "
               "cannot be removed by any script — cover it or lift the "
               "build above it.")
    return "\n".join(out) + "\n"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Clean-host removal list + GSC (offline, approval-first).")
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("list", "gsc"):
        sp = sub.add_parser(name)
        sp.add_argument("--entities", required=True)
        sp.add_argument("--remove-player-starts", action="store_true",
                        help="DANGEROUS: also remove player starts")
        if name == "list":
            sp.add_argument("--out", help="write the removal list here (default: print)")
            sp.add_argument("--json", help="also write the plan JSON here")
        else:
            sp.add_argument("--out", required=True)
            sp.add_argument("--key", default="imp_map")
    args = ap.parse_args(argv)

    try:
        data = json.loads(Path(args.entities).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        print(f"Cannot read entities file: {exc}")
        return 2
    plan = build_plan(data.get("entities", []), args.remove_player_starts)
    host = data.get("host", "host map")

    if args.cmd == "list":
        text = render_list(plan, host)
        if args.out:
            Path(args.out).write_text(text, encoding="utf-8")
            print(f"wrote {args.out}: {len(plan['remove'])} to remove, "
                  f"{len(plan['keep'])} kept")
        else:
            print(text)
        if args.json:
            Path(args.json).write_text(json.dumps(plan, indent=2),
                                       encoding="utf-8")
        return 0
    gsc = emit_gsc(plan, args.key)
    if args.remove_player_starts:
        gsc = ("// DANGEROUS: built with --remove-player-starts. A map "
               "with no\n// player start may not start at all.\n" + gsc)
    Path(args.out).write_text(gsc, encoding="utf-8")
    print(f"wrote {args.out}: deletes {len(plan['remove'])} entit(ies); "
          f"{len(plan['keep'])} kept. NOT installed — merge after approval.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
