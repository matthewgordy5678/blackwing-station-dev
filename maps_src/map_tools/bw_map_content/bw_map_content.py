#!/usr/bin/env python3
"""bw_map_content.py — one front door for the Blackwing map-content
tools, v3, re-routed 2026-12-08 against the PC's CURRENT tools
(batch 2 sources). v3 fixes Claude 9's check-2 finding on v2: the
safety fallback was looser than the live protected_reason — a
script_model with a script_noteworthy, or with an empty model, came
out CANDIDATE in the fallback but is PROTECTED live. Now the live
function, when available, judges EVERY entity (it is total: a
missing "erasable" is itself a protection), and the fallback carries
the same noteworthy and empty-model checks.

  hide    -> map_remove_hide.py   the project's hide layer over a host
                                  (preview / list / gsc / export)
  clear   -> map_clear_replace.py clear-and-replace: inventory, dump,
                                  parse-dump, plan, validate, gsc,
                                  apply-to-project — WITH the live
                                  12-01 protections in that file
  remove-all -> clear plan --erase-all, behind the wrapper's own
                                  --yes-delete guard (below)
  safety  -> classify a host entity dump BEFORE anything is planned:
             CANDIDATE vs PROTECTED per entity. When the dump carries
             the live remover's own fields (erasable / brush), the
             verdict comes from map_clear_replace.protected_reason
             itself — the same function the remover enforces, not a
             copy of its rules. Older dump shapes fall back to the
             built-in rules from the 2026-12-01 remover test.

The sibling tools are never reimplemented here; they must sit in the
same folder (on the PC: tools_src/tools). Extra arguments pass
through after `--`.

The wrapper adds two things of its own:

1. The `safety` audit (above).
2. A delete guard: `remove-all` (an erase-all plan) and `clear gsc`
   refuse to run without --yes-delete at the wrapper, on top of
   whatever the plan's own validation says. Hide work never needs it.
   (Owner exception, 2026-12-08: cleaning a HOST map — removing the
   host's doors / perks / box / wall-buys / spawners — is allowed
   list-first, per map, with the owner's OK on the list. That flow is
   bw_clean_host's; this guard stays as the speed bump that makes
   every erase-all deliberate.)

Usage
-----
  py -3.12 bw_map_content.py tools
  py -3.12 bw_map_content.py safety --entities host_entities.json [--near x,y,z,r]
  py -3.12 bw_map_content.py hide preview project.json --host zm_sat_firefly --mode all
  py -3.12 bw_map_content.py clear inventory --host zm_sat_firefly --entities host_entities.json
  py -3.12 bw_map_content.py clear plan --host zm_sat_firefly --entities host_entities.json --erase-category prop --out plan.json
  py -3.12 bw_map_content.py remove-all --host zm_sat_firefly --entities host_entities.json --out plan.json --yes-delete
  py -3.12 bw_map_content.py clear gsc --plan plan.json --yes-delete
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import math
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
TOOLS = {
    "hide": "map_remove_hide.py",
    "clear": "map_clear_replace.py",
}

GAMEPLAY_WORDS = ("mystery", "magic_box", "perk", "vending", "wunderfizz",
                  "packapunch", "pack_a_punch", "pap_", "wallbuy",
                  "wall_buy", "teleport", "trap", "power", "gobble",
                  "gum", "ammo", "weapon", "chalk")
OWN_WORDS = ("bw_", "kmod_", "blackwing")
PROTECTED_KINDS = {"door", "machine", "buyable", "spawn", "trigger"}
PROTECTED_CLASSNAMES = {"trigger_use", "trigger_radius", "trigger_multiple",
                        "trigger_hurt", "info_player_start", "info_player",
                        "mp_dm_spawn", "script_brushmodel", "worldspawn"}


def find_tool(key: str) -> Path | None:
    p = HERE / TOOLS[key]
    return p if p.exists() else None


def route(key: str, rest: list[str]) -> int:
    tool = find_tool(key)
    if tool is None:
        print(f"{TOOLS[key]} not found beside bw_map_content.py "
              f"(looked in {HERE}). Put this file in tools_src/tools.")
        return 2
    cmd = [sys.executable, str(tool), *rest]
    print("+ " + " ".join(cmd[1:]))
    return subprocess.call(cmd)


def load_live_protected_reason():
    """map_clear_replace.protected_reason, imported from the sibling
    file when present — the remover's own rule, not a copy."""
    tool = find_tool("clear")
    if tool is None:
        return None
    try:
        spec = importlib.util.spec_from_file_location("map_clear_replace_live", tool)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        return getattr(mod, "protected_reason", None)
    except Exception:  # noqa: BLE001 — fall back to built-in rules
        return None


def classify_fallback(ent: dict) -> tuple[str, str]:
    eid = str(ent.get("id") or "")
    classname = str(ent.get("classname") or "")
    kind = str(ent.get("kind") or "")
    model = str(ent.get("model") or "")
    hay = f"{eid} {model} {kind}".lower()
    if any(o in hay for o in OWN_WORDS):
        return "PROTECTED", "our own pack prop — never hide/remove our pieces"
    if not classname:
        return "PROTECTED", "no classname — cannot confirm it is a plain prop"
    if ent.get("targetname"):
        return "PROTECTED", "named (targetname) — scripts find it by name"
    if ent.get("script_noteworthy") or ent.get("noteworthy"):
        return "PROTECTED", "has script_noteworthy — scripts find it by it"
    if classname in PROTECTED_CLASSNAMES or kind.lower() in PROTECTED_KINDS:
        return "PROTECTED", f"gameplay entity ({classname or kind})"
    if any(w in hay for w in GAMEPLAY_WORDS):
        return "PROTECTED", "model/id names a gameplay thing (box/perk/PaP/wallbuy/...)"
    if classname == "script_model":
        if not model:
            return "PROTECTED", "no model name — the in-game clear only deletes an exact model match"
        return "CANDIDATE", "unnamed script_model prop"
    return "PROTECTED", f"classname {classname} is not a plain prop"


def classify(ent: dict, live_reason=None) -> tuple[str, str]:
    if live_reason is not None:
        # The live function is total: it protects anything not
        # erasable, named, noteworthy, protected-kind or word-matched,
        # so it judges every entity, whatever fields the dump has.
        why = live_reason(ent)
        if why is None:
            return "CANDIDATE", "the live remover's own rules allow it"
        return "PROTECTED", f"live remover: {why}"
    return classify_fallback(ent)


def cmd_safety(args: argparse.Namespace) -> int:
    try:
        data = json.loads(Path(args.entities).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        print(f"Cannot read entities file: {exc}")
        return 2
    near = None
    if args.near:
        try:
            near = [float(v) for v in args.near.split(",")]
            assert len(near) == 4
        except (ValueError, AssertionError):
            print("--near must be x,y,z,r")
            return 2
    live_reason = load_live_protected_reason()
    cand, prot, skipped = [], [], 0
    for ent in data.get("entities", []):
        if near:
            org = ent.get("origin") or [0, 0, 0]
            d = math.hypot(float(org[0]) - near[0], float(org[1]) - near[1])
            if d > near[3]:
                skipped += 1
                continue
        verdict, why = classify(ent, live_reason)
        (cand if verdict == "CANDIDATE" else prot).append(
            (ent.get("id"), why))
    print(f"rule source: {'map_clear_replace.protected_reason (live)' if live_reason else 'built-in fallback'}")
    print(f"CANDIDATE ({len(cand)}) — plain unnamed props, safe to plan against:")
    for eid, why in cand:
        print(f"  {eid} — {why}")
    print(f"PROTECTED ({len(prot)}) — left alone:")
    for eid, why in prot:
        print(f"  {eid} — {why}")
    if skipped:
        print(f"({skipped} entit(ies) outside the --near radius, not classified)")
    return 0


def split_rest(argv: list[str]) -> list[str]:
    return argv[1:] if argv and argv[0] == "--" else argv


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if not argv:
        print(__doc__)
        return 2
    cmd, rest = argv[0], split_rest(argv[1:])

    if cmd == "tools":
        for key, name in TOOLS.items():
            p = find_tool(key)
            print(f"{key:<6} {name:<22} {'found' if p else 'MISSING'}")
        print(f"{'safety':<6} {'(built in)':<22} found")
        return 0

    if cmd == "safety":
        ap = argparse.ArgumentParser(prog="bw_map_content.py safety")
        ap.add_argument("--entities", required=True)
        ap.add_argument("--near", help="x,y,z,r — only classify within r (2D) of x,y")
        return cmd_safety(ap.parse_args(rest))

    if cmd == "remove-all":
        ap = argparse.ArgumentParser(prog="bw_map_content.py remove-all")
        ap.add_argument("--host", required=True)
        ap.add_argument("--entities")
        ap.add_argument("--out", required=True)
        ap.add_argument("--yes-delete", action="store_true",
                        help="required: an erase-all plan deletes in game")
        args, extra = ap.parse_known_args(rest)
        if not args.yes_delete:
            print("remove-all writes an erase-ALL plan. Re-run with "
                  "--yes-delete if that is really what you want. "
                  "(For cleaning a host map, the approved flow is "
                  "bw_clean_host: list first, owner OK per map.)")
            return 2
        fwd = ["plan", "--host", args.host, "--out", args.out, "--erase-all"]
        if args.entities:
            fwd += ["--entities", args.entities]
        return route("clear", fwd + extra)

    if cmd in TOOLS:
        if cmd == "clear" and rest and rest[0] == "gsc" \
                and "--yes-delete" not in rest:
            print("clear gsc emits the delete block. Re-run with "
                  "--yes-delete at the wrapper (the plan's own "
                  "validation still applies).")
            return 2
        if "--yes-delete" in rest:
            rest = [r for r in rest if r != "--yes-delete"]
        return route(cmd, rest)

    print(f"Unknown command {cmd!r}. Commands: hide, clear, remove-all, "
          "safety, tools. See the module docstring.")
    return 2


if __name__ == "__main__":
    sys.exit(main())
