"""powerup_maker.py - custom power-up drops for Blackwing Station (BO7 Zombies).

A maker, not a mod: it validates a power-up table (stock + Star Wars themed
drops) and emits the files main-pc Claude merges. It edits nothing in the repo
itself and never touches the game, the launcher, or any binary.

The BO7 drop path (proven in the dev repo, HEAD b4b3578)
---------------------------------------------------------
``powerups::powerup_drop("<id>", origin + (0, 0, 40))`` from the stock BO7
common script ``scripts\\common\\powerups`` (``#using scripts\\common\\powerups;``).
Proven by the repo itself: custom_perks perk_nuka_cola / perk_magnet_margarita
- see mods/blackwing_menu/gsc_src/zm_blackwing_perks.gsc:2388-2392, which also
records that the OLD shared function ``dropPowerup`` is NOT registered in BO7
("so this never dropped anything"). The generated GSC therefore never calls
``dropPowerup``. Grab detection is the proven ``#"player_powerup"`` callback
(``level callback::add(#"player_powerup", &handler)`` with
``params.powerup.str_powerup``), as used in zm_blackwing_parity2_qol.gsc:75,
zm_blackwing_parity2_events.gsc:75, zm_blackwing_parity2_luck.gsc:61 and
zm_blackwing_parity2_checkpoint.gsc:77.

What is proven vs what is new
-----------------------------
* STOCK power-ups: the 10 ids in the built-in table are the exact ids the
  repo's own drop pools use (see powerups.json ``provenance`` per id and
  tests/fixtures/repo_drop_pools.json). They are droppable in BO7 as-is.
  "Max Ammo" IS ``full_ammo`` in BO7 (gums "Firearm Formulation" drops "a Max
  Ammo power-up"; the repo drops ``full_ammo`` for it - gums.gsc:86, and the
  parity2 checkpoint treats ``full_ammo``/``max_ammo`` together at
  zm_blackwing_parity2_checkpoint.gsc:485). "Nuke" IS ``nuke``.
* STAR WARS power-ups: NO Star Wars power-up id exists in the repo - checked
  at HEAD b4b3578. The names in the built-in table are repo-grounded only:
  "Rebel Supply Drop" (perks.gsc:2391), "Force Push" (heroassault.gsc:22,137;
  perk 142 force_push), "Sith Lightning" (perks.gsc:204; heroassault.gsc:23,138),
  "Jedi Reflex" (perks.gsc:190). Each themed drop's ACTUAL drop is always a
  stock power-up id from its pool, announced under the themed name - exactly
  the pattern the repo already uses for Rebel Supply Drop (perks.gsc:2388-2392).
  The stock-drop mapping inside each themed pool is a NEW design choice,
  flagged in the table, for the owner to confirm. A true custom effect (a real
  Force Push stun cone, chain lightning, ...) would need a new GSC handler on
  the player_powerup callback; no such handler exists in the repo, so none is
  emitted - that is a follow-up, not something this tool fakes.
* DROP RATES: the repo's pools pick uniformly at random (``randomint``); no
  drop-rate numbers exist in the repo. The default rates in powerups.json are
  new design choices. Rates are shares of a pool and must sum to exactly 1.0.
* BO3: data + validation ONLY. No BO3 power-up format is proven anywhere in
  the repo (export_to_bo3.py and bo3_gdt_textures.py contain zero power-up
  references; the only confirmed GDT fields are colorMap/baseImage). The BO3
  emitter therefore refuses to write any .gsc/.csc/.gdt for power-ups.

Validation refusals (hard errors, exit code 2)
----------------------------------------------
* a drop rate outside [0, 1], or not a multiple of 0.001 (rates are emitted
  as per-mille integers so the GSC needs only the proven ``randomint``);
* a pool whose rates do not sum to exactly 1.0;
* a duplicate power-up id (across stock + themed);
* an effect with no handler (``handler`` not in HANDLERS);
* a stock id that is not one of the 10 repo-proven ids;
* a themed drop whose stock pool names an unknown id, or that has no
  repo-grounding (``repo_name_source`` / ``provenance`` empty);
* an unknown ``--target`` (via bw_target.validate_target).

Usage (stdlib only, Python 3.12, offline)::

    python3 powerup_maker.py list
    python3 powerup_maker.py validate [--in powerups.json]
    python3 powerup_maker.py emit [--target bo7|bo3] [--in powerups.json] [--out DIR]
    python3 powerup_maker.py emit --target bo3 --out DIR   # data + validation only

``emit`` with no ``--out`` is a dry run: it prints what would be written and
writes nothing. ``--target`` defaults to ``bo7``; BO7 output is byte-identical
whether the flag is passed or not (see tests).
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
try:  # ACTS-LOCK-TESTS-289: acts.exe runs under the shared acts lock (bw_acts_lock); other commands pass through
    from bw_acts_lock import subprocess_run as _acts_run
except ImportError:  # pragma: no cover - tool copied without bw_acts_lock: old behaviour
    _acts_run = subprocess.run
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
WORKBENCH = os.path.dirname(HERE)
TOOL_ID = "powerup_maker"
# 12-01 merge (main PC): the table lives in data\powerups\powerups.json; BO7 game parts are STAGED (never written
# into kronos\mods): main Claude installs zm_blackwing_powerups.gsc into mods\blackwing_menu\gsc_src and adds it to
# an EXISTING bundle in data\gsc_bundles\bundles.json (zm_bwb_makers2), so it costs no new Kronos script slot.
DATA_JSON = os.path.join(WORKBENCH, "data", "powerups", "powerups.json")
STAGE_DIR = os.environ.get("BW_POWERUP_STAGE") or r"D:\zm_bo7_staging\powerups"
BUNDLE = "zm_bwb_makers2"
GSC_NAME = "zm_blackwing_powerups.gsc"


class UnknownTargetError(ValueError):
    """--target names a game this maker cannot write for (or an unknown / blocked game)."""


class _Spec(object):
    def __init__(self, name):
        self.name = name


class _Targets(object):
    """Replaces Muse's vendored bw_target.py: the project's ONE target list is data\\game_targets.json
    (tools\\game_targets.py). This maker writes bo7 (GSC) and bo3 (data only)."""
    UnknownTargetError = UnknownTargetError
    DEFAULT_TARGET = "bo7"

    @staticmethod
    def validate_target(name):
        if not isinstance(name, str) or not name.strip():
            raise UnknownTargetError("target must be a non-empty string, got %r; valid targets: bo7, bo3" % (name,))
        try:
            import game_targets as GT
            key = GT.key_of(name)
        except ImportError:
            key = name.strip().lower()
        except ValueError as e:
            raise UnknownTargetError("unknown target %r: %s" % (name, e))
        if key not in ("bo7", "bo3"):
            raise UnknownTargetError("unknown target %r for the power-up maker; valid targets: bo7, bo3" % (name,))
        return _Spec(key)

    @staticmethod
    def add_target_arg(parser, default="bo7"):
        parser.add_argument("--target", default=default, metavar="TARGET",
                            help="build target: bo7 (default) or bo3 (data\\game_targets.json)")
        return parser


bw_target = _Targets

__all__ = [
    "CATALOGUE_VERSION",
    "HANDLERS",
    "PROVEN_STOCK_IDS",
    "PowerupError",
    "default_catalogue_path",
    "load_table",
    "validate_table",
    "emit",
    "emit_bo7",
    "emit_bo3",
    "main",
]

CATALOGUE_VERSION = 1
REPO_HEAD = "b4b3578"
REPO_URL = "https://github.com/matthewgordy5678/blackwing-station-dev"

# The 10 stock BO7 power-up ids the repo's own drop pools use, in the order
# of tools_src/data/gums/gums.json "powerup_values" (1-10). See
# tests/fixtures/repo_powerup_values.json (verbatim extract) and
# tests/fixtures/repo_drop_pools.json (every pool the repo defines).
PROVEN_STOCK_IDS = (
    "full_ammo",
    "full_armor",
    "full_power",
    "free_perk",
    "insta_kill",
    "double_points",
    "nuke",
    "fire_sale",
    "bonus_points_team",
    "carpenter",
)

# Handlers the generated BO7 GSC actually implements. Anything else is an
# effect with no handler and is refused at validation time.
HANDLERS = {
    "stock": (
        "powerups::powerup_drop(id, origin + (0, 0, 40)) - stock BO7 common "
        "script, proven in repo (perks.gsc:2388-2392)."
    ),
    "stock_plus_announce": (
        "powerups::powerup_drop(stock_id, origin + (0, 0, 40)) plus a themed "
        "iprintlnbold announce under the Star Wars name - the Rebel Supply "
        "Drop pattern, proven in repo (perks.gsc:2388-2392)."
    ),
}

_ID_RE = None  # compiled lazily to keep import cheap; see _id_ok()


class PowerupError(ValueError):
    """A validation refusal: the table (or the request) is not shippable."""


def default_catalogue_path() -> str:
    """Path of the built-in powerups.json next to this module."""
    return DATA_JSON if os.path.isfile(DATA_JSON) else os.path.join(HERE, "powerups.json")


def load_table(path: str | None = None) -> dict:
    """Load a power-up table (default: the built-in catalogue)."""
    path = path or default_catalogue_path()
    try:
        with open(path, "r", encoding="utf-8") as fh:
            table = json.load(fh)
    except FileNotFoundError:
        raise PowerupError("power-up table not found: %s" % path)
    except json.JSONDecodeError as exc:
        raise PowerupError("power-up table %s is not valid JSON: %s" % (path, exc))
    if not isinstance(table, dict):
        raise PowerupError("power-up table %s must be a JSON object" % path)
    return table


def _id_ok(value) -> bool:
    import re

    global _ID_RE
    if _ID_RE is None:
        _ID_RE = re.compile(r"^[a-z][a-z0-9_]*$")
    return isinstance(value, str) and bool(_ID_RE.match(value))


def _check_rate(rate, where: str, errors: list[str]) -> int | None:
    """Validate one rate in [0, 1] and a multiple of 0.001. Returns per-mille."""
    if isinstance(rate, bool) or not isinstance(rate, (int, float)):
        errors.append("%s: rate %r is not a number" % (where, rate))
        return None
    if rate < 0 or rate > 1:
        errors.append("%s: rate %s is outside [0, 1]" % (where, rate))
        return None
    mille = round(rate * 1000)
    if abs(rate * 1000 - mille) > 1e-9:
        errors.append(
            "%s: rate %s is not a multiple of 0.001 "
            "(rates are emitted as per-mille integers so the GSC needs only "
            "the proven randomint)" % (where, rate)
        )
        return None
    return mille


def _check_pool_sum(milles: list[int], where: str, errors: list[str]) -> None:
    if sum(milles) != 1000:
        errors.append(
            "%s: rates sum to %.3f, not 1.0 "
            "(rates are shares of the pool and must sum to exactly 1.0)"
            % (where, sum(milles) / 1000.0)
        )


def validate_table(table: dict) -> list[str]:
    """Validate a power-up table. Returns a list of warnings (may be empty).

    Raises PowerupError listing every hard refusal found, so one run reports
    all problems instead of failing on the first.
    """
    errors: list[str] = []
    warnings: list[str] = []

    if not isinstance(table, dict):
        raise PowerupError("power-up table must be a JSON object")
    if table.get("version") != CATALOGUE_VERSION:
        errors.append(
            "version is %r, expected %d" % (table.get("version"), CATALOGUE_VERSION)
        )
    for key in table:
        if key not in ("version", "_about", "stock", "star_wars"):
            warnings.append("unknown top-level key %r (ignored)" % key)

    stock = table.get("stock", [])
    star_wars = table.get("star_wars", [])
    if not isinstance(stock, list) or not stock:
        errors.append("'stock' must be a non-empty list")
        stock = stock if isinstance(stock, list) else []
    if not isinstance(star_wars, list):
        errors.append("'star_wars' must be a list")
        star_wars = star_wars if isinstance(star_wars, list) else []

    seen: dict[str, str] = {}

    def _check_entry(entry, where: str, is_stock: bool) -> None:
        if not isinstance(entry, dict):
            errors.append("%s: entry is not an object" % where)
            return
        pid = entry.get("id")
        if not _id_ok(pid):
            errors.append("%s: id %r is not a valid power-up id" % (where, pid))
            return
        if pid in seen:
            errors.append(
                "duplicate power-up id %r (%s and %s)" % (pid, seen[pid], where)
            )
        else:
            seen[pid] = where
        if is_stock and pid not in PROVEN_STOCK_IDS:
            errors.append(
                "%s: stock id %r is not one of the 10 repo-proven stock "
                "power-up ids %s - a new id belongs in 'star_wars' with a "
                "stock_pool, it cannot be claimed as stock"
                % (where, pid, ", ".join(PROVEN_STOCK_IDS))
            )
        for field in ("display", "effect"):
            if not isinstance(entry.get(field), str) or not entry[field].strip():
                errors.append("%s: %r must be a non-empty string" % (where, field))
        handler = entry.get("handler")
        if handler not in HANDLERS:
            errors.append(
                "%s: effect %r has no handler - handler %r is not one of %s"
                % (where, entry.get("effect"), handler, ", ".join(HANDLERS))
            )
        prov = entry.get("provenance")
        if not isinstance(prov, list) or not prov or not all(
            isinstance(p, str) and p.strip() for p in prov
        ):
            errors.append(
                "%s: 'provenance' must be a non-empty list of repo citations "
                "(file:line) - ungrounded entries are refused" % where
            )

    stock_milles: list[int] = []
    for i, entry in enumerate(stock):
        where = "stock[%d]" % i
        _check_entry(entry, where, is_stock=True)
        if isinstance(entry, dict):
            mille = _check_rate(entry.get("default_rate"), where + " default_rate", errors)
            if mille is not None:
                stock_milles.append(mille)
    if stock and len(stock_milles) == len(stock):
        _check_pool_sum(stock_milles, "stock pool", errors)

    for i, entry in enumerate(star_wars):
        where = "star_wars[%d]" % i
        _check_entry(entry, where, is_stock=False)
        if not isinstance(entry, dict):
            continue
        if not isinstance(entry.get("repo_name"), str) or not entry["repo_name"].strip():
            errors.append(
                "%s: 'repo_name' must name the repo-grounded concept this "
                "themed drop takes its name from - a Star Wars power-up the "
                "repo does not name is refused" % where
            )
        if not isinstance(entry.get("repo_name_source"), str) or not entry[
            "repo_name_source"
        ].strip():
            errors.append(
                "%s: 'repo_name_source' must cite where the repo names it "
                "(file:line) - ungrounded themed drops are refused" % where
            )
        pool = entry.get("stock_pool")
        if not isinstance(pool, list) or not pool:
            errors.append("%s: 'stock_pool' must be a non-empty list" % where)
            continue
        pool_milles: list[int] = []
        for j, row in enumerate(pool):
            pwhere = "%s stock_pool[%d]" % (where, j)
            if not isinstance(row, dict):
                errors.append("%s: row is not an object" % pwhere)
                continue
            sid = row.get("id")
            if sid not in PROVEN_STOCK_IDS:
                errors.append(
                    "%s: stock_pool id %r is not a repo-proven stock power-up "
                    "id - a themed drop may only drop stock power-ups"
                    % (pwhere, sid)
                )
            mille = _check_rate(row.get("rate"), pwhere + " rate", errors)
            if mille is not None:
                pool_milles.append(mille)
        if len(pool_milles) == len(pool):
            _check_pool_sum(pool_milles, where + " stock_pool", errors)

    if errors:
        raise PowerupError(
            "power-up table refused (%d problem%s):\n- %s"
            % (len(errors), "" if len(errors) == 1 else "s", "\n- ".join(errors))
        )
    return warnings


def _canonical_json(table: dict) -> str:
    return json.dumps(table, indent=1, sort_keys=True, ensure_ascii=False) + "\n"


def _per_mille(rate: float) -> int:
    return round(rate * 1000)


def _gsc_escape(text: str) -> str:
    return text.replace("\\", "\\\\").replace('"', '\\"')


def build_gsc(table: dict) -> str:
    """Build the BO7 GSC (new file) for a validated table.

    Only proven calls are used: ``powerups::powerup_drop`` (stock common
    script), ``level callback::add(#"player_powerup", ...)`` (proven in the
    parity2 files), ``iprintlnbold`` (proven announce), ``randomint`` (proven
    weighted-pick source) and ``int("0")`` for zero (repo GSC convention - no
    literal 0). ``dropPowerup`` is never called: it is not registered in BO7.
    """
    stock = table["stock"]
    star_wars = table.get("star_wars", [])
    lines = []
    lines.append("// zm_blackwing_powerups.gsc - Blackwing Station custom power-up drops.")
    lines.append("//")
    lines.append("// NEW FILE - not in the dev repo at HEAD %s. Generated by powerup_maker.py" % REPO_HEAD)
    lines.append("// from powerups.json - edit the JSON and re-run the maker, never this file.")
    lines.append("// (The maker follows the gum_core.py pattern: a GENERATED block in the source.)")
    lines.append("//")
    lines.append("// Proven path only: powerups::powerup_drop(id, origin + (0, 0, 40)) from the")
    lines.append("// stock BO7 common script scripts\\common\\powerups, proven by custom_perks")
    lines.append("// (zm_blackwing_perks.gsc:2388-2392). The old shared function dropPowerup is NOT")
    lines.append("// registered in BO7, so it is never called here. Star Wars drops are themed names")
    lines.append("// over a stock drop (the Rebel Supply Drop pattern, perks.gsc:2388-2392): the")
    lines.append("// actual power-up is always a stock id, so no custom power-up registration exists")
    lines.append("// or is needed. A true custom effect (Force Push stun cone, chain lightning, ...)")
    lines.append("// needs a new handler on the player_powerup callback - that handler does not exist")
    lines.append("// in the repo and is a follow-up, NOT faked here.")
    lines.append("//")
    lines.append("// OFF by default: dvar bw_powerups (1 = on). Mirrors bw_gums (gums.gsc:207).")
    lines.append("#using scripts\\common\\utility;")
    lines.append("#using scripts\\common\\callbacks;")
    lines.append("#using scripts\\common\\powerups;")
    lines.append("")
    lines.append("autoexec bw_pu_init()")
    lines.append("{")
    lines.append("    level thread bw_pu_main();")
    lines.append("}")
    lines.append("")
    lines.append("bw_pu_main()")
    lines.append("{")
    lines.append("    while (!isdefined(level.gamemodebundle))")
    lines.append("    {")
    lines.append("        waitframe();")
    lines.append("    }")
    lines.append("    wait 1;")
    lines.append("    if (!utility::iszm())")
    lines.append("    {")
    lines.append("        return;")
    lines.append("    }")
    lines.append("    level.bw_pu_on = (getdvarint(\"bw_powerups\", int(\"0\")) >= 1);")
    lines.append("    if (!level.bw_pu_on)")
    lines.append("    {")
    lines.append("        return;")
    lines.append("    }")
    lines.append("    // ===== BEGIN GENERATED by powerup_maker.py from powerups.json =====")
    # Stock pool: ids + per-mille cumulative weights.
    lines.append("    level.bw_pu_ids = [];")
    lines.append("    level.bw_pu_cum = [];")
    cum = 0
    for entry in stock:
        cum += _per_mille(entry["default_rate"])
        lines.append("    level.bw_pu_ids[level.bw_pu_ids.size] = \"%s\";" % entry["id"])
        lines.append("    level.bw_pu_cum[level.bw_pu_cum.size] = %d;" % cum)
    lines.append("    // ===== END GENERATED (stock pool: %d ids, weights sum to 1000 per-mille) =====" % len(stock))
    lines.append("    level callback::add(#\"player_powerup\", &bw_pu_on_powerup);")
    lines.append("}")
    lines.append("")
    lines.append("// Drop a random stock power-up from the weighted pool at an origin.")
    lines.append("// self = none. Returns the id dropped, or undefined when the maker is off.")
    lines.append("bw_pu_drop_random(origin)")
    lines.append("{")
    lines.append("    if (!isdefined(level.bw_pu_on) || !level.bw_pu_on || !isdefined(origin))")
    lines.append("    {")
    lines.append("        return undefined;")
    lines.append("    }")
    lines.append("    level.bw_pu_roll = randomint(1000);")
    lines.append("    for (level.bw_pu_i = int(\"0\"); level.bw_pu_i < level.bw_pu_ids.size; level.bw_pu_i++)")
    lines.append("    {")
    lines.append("        if (level.bw_pu_roll < level.bw_pu_cum[level.bw_pu_i])")
    lines.append("        {")
    lines.append("            level.bw_pu_pick = level.bw_pu_ids[level.bw_pu_i];")
    lines.append("            level thread powerups::powerup_drop(level.bw_pu_pick, origin + (0, 0, 40));")
    lines.append("            return level.bw_pu_pick;")
    lines.append("        }")
    lines.append("    }")
    lines.append("    return undefined;")
    lines.append("}")
    lines.append("")
    for entry in star_wars:
        fn = "bw_pu_drop_%s" % entry["id"]
        lines.append("// %s: themed drop - announces the Star Wars name, drops a stock power-up" % entry["display"])
        lines.append("// from its pool (the Rebel Supply Drop pattern). No custom power-up is registered.")
        lines.append("%s(origin)" % fn)
        lines.append("{")
        lines.append("    if (!isdefined(level.bw_pu_on) || !level.bw_pu_on || !isdefined(origin))")
        lines.append("    {")
        lines.append("        return undefined;")
        lines.append("    }")
        lines.append("    level.bw_pu_roll = randomint(1000);")
        lines.append("    level.bw_pu_pick = undefined;")   # 12-01 merge: never re-drop a stale pick
        cum = 0
        first = True
        for row in entry["stock_pool"]:
            cum += _per_mille(row["rate"])
            cond = "if" if first else "else if"
            first = False
            lines.append("    %s (level.bw_pu_roll < %d)" % (cond, cum))
            lines.append("    {")
            lines.append("        level.bw_pu_pick = \"%s\";" % row["id"])
            lines.append("    }")
        lines.append("    if (!isdefined(level.bw_pu_pick))")
        lines.append("    {")
        lines.append("        return undefined;")
        lines.append("    }")
        lines.append("    iprintlnbold(\"^3%s: ^7\" + level.bw_pu_pick + \"!\");" % _gsc_escape(entry["display"]))
        lines.append("    level thread powerups::powerup_drop(level.bw_pu_pick, origin + (0, 0, 40));")
        lines.append("    return level.bw_pu_pick;")
        lines.append("}")
        lines.append("")
    lines.append("// Announce themed grabs: when a stock power-up is picked up, say which themed")
    lines.append("// drop it came from is NOT knowable here (the stock grab carries only the stock")
    lines.append("// id), so this handler only reports the stock id - the themed announce happens")
    lines.append("// at drop time, above. Kept minimal on purpose; Blackwing extras that already")
    lines.append("// exist (NUKE PAYS MORE, Max Ammo clip fill) live in zm_blackwing_parity2_qol.gsc")
    lines.append("// and are NOT duplicated here.")
    lines.append("bw_pu_on_powerup(params)")
    lines.append("{")
    lines.append("    if (!isdefined(params) || !isdefined(params.powerup) || !isdefined(level.bw_pu_on) || !level.bw_pu_on)")
    lines.append("    {")
    lines.append("        return;")
    lines.append("    }")
    lines.append("    level.bw_pu_grab = params.powerup.str_powerup;")
    lines.append("    if (!isdefined(level.bw_pu_grab))")
    lines.append("    {")
    lines.append("        return;")
    lines.append("    }")
    lines.append("    // No-op by design: the stock effect already ran. This hook exists so a")
    lines.append("    // future custom-effect handler has the proven callback to hang from.")
    lines.append("}")
    return "\n".join(lines) + "\n"


def _report(table: dict, target: str, files: list[str], skipped: list[str]) -> dict:
    return {
        "tool": "powerup_maker.py",
        "repo_head": REPO_HEAD,
        "target": target,
        "stock_ids": [e["id"] for e in table["stock"]],
        "star_wars_ids": [e["id"] for e in table.get("star_wars", [])],
        "files_written": files,
        "skipped": skipped,
        "notes": [
            "BO7 drop path: powerups::powerup_drop(id, origin + (0, 0, 40)) "
            "(stock common script; perks.gsc:2388-2392). dropPowerup is NOT "
            "registered in BO7 and is never emitted.",
            "Star Wars drops are themed names over stock drops (Rebel Supply "
            "Drop pattern). No custom power-up registration exists in the "
            "repo; true custom effects are a follow-up, not emitted.",
            "Default rates are new design choices (repo pools pick uniformly "
            "at random); rates sum to 1.0 per pool.",
        ],
    }


def _write(outdir: str, name: str, content: str, files: list[str]) -> None:
    path = os.path.join(outdir, name)
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(content)
    files.append(name)


def emit_bo7(table: dict, outdir: str | None) -> dict:
    """Emit the BO7 files (validated table -> powerups.json + GSC + reports).

    With outdir=None this is a dry run: nothing is written.
    """
    files = ["powerups.json", "zm_blackwing_powerups.gsc", "emit_report.json", "emit_report.md"]
    report = _report(table, "bo7", files, skipped=[])
    gsc = build_gsc(table)
    report_md = (
        "# Power-Up Maker - BO7 emit report\n\n"
        "Target: bo7 (dev repo HEAD %s). Drop path: "
        "`powerups::powerup_drop(id, origin + (0, 0, 40))` (stock common script; "
        "proven at mods/blackwing_menu/gsc_src/zm_blackwing_perks.gsc:2388-2392).\n\n"
        "## Stock power-ups (%d)\n\n" % (REPO_HEAD, len(table["stock"]))
    )
    for entry in table["stock"]:
        report_md += "- `%s` (%s) - rate %.3f - %s\n" % (
            entry["id"], entry["display"], entry["default_rate"], entry["effect"]
        )
    report_md += "\n## Star Wars themed drops (%d)\n\n" % len(table.get("star_wars", []))
    for entry in table.get("star_wars", []):
        pool = ", ".join("%s %.3f" % (r["id"], r["rate"]) for r in entry["stock_pool"])
        report_md += "- `%s` (%s) - stock pool: %s\n  - %s\n" % (
            entry["id"], entry["display"], pool, entry["effect"]
        )
    report_md += (
        "\n## Notes\n\n"
        "- `zm_blackwing_powerups.gsc` is a NEW FILE (not in the repo at HEAD %s). "
        "Claude: add it under mods/blackwing_menu/gsc_src/ with an edit lock and "
        "confirm the build picks it up; it is OFF by default (dvar bw_powerups).\n"
        "- `dropPowerup` is never called: it is not registered in BO7 "
        "(perks.gsc:2388).\n"
        "- No custom power-up is registered and no custom effect handler is "
        "emitted. Star Wars drops are themed names over stock drops; true custom "
        "effects (Force Push stun cone, chain lightning, ...) are a follow-up.\n"
        "- Default rates are new design choices; the repo's pools pick uniformly "
        "at random, so no rate numbers exist in the repo.\n" % REPO_HEAD
    )
    if outdir is None:
        return report
    os.makedirs(outdir, exist_ok=True)
    _write(outdir, "powerups.json", _canonical_json(table), [])
    _write(outdir, "zm_blackwing_powerups.gsc", gsc, [])
    _write(outdir, "emit_report.json", json.dumps(report, indent=1, sort_keys=True) + "\n", [])
    _write(outdir, "emit_report.md", report_md, [])
    return report


def emit_bo3(table: dict, outdir: str | None) -> dict:
    """Emit the BO3 files: data + validation ONLY. No .gsc/.csc/.gdt is written.

    Nothing about a BO3 power-up format is proven in the repo: export_to_bo3.py
    and bo3_gdt_textures.py contain zero power-up references, and the only
    confirmed GDT field names are colorMap/baseImage. Emitting BO3 GSC or GDT
    for power-ups would be inventing a format, so this emitter refuses to.
    """
    files = ["powerups.json", "powerups_bo3_reference.txt", "BO3_NOTES.md",
             "emit_report.json", "emit_report.md"]
    skipped = [
        "BO3 GSC/CSC power-up script - no BO3 power-up format is proven in "
        "the repo; emitting one would invent it.",
        "BO3 GDT power-up entries - only colorMap/baseImage GDT fields are "
        "proven (bo3_gdt_textures.py); no power-up GDT shape is proven.",
        "BO3 xmodel / model for themed drops - BO7 cannot load new models and "
        "no BO3 power-up model is named in the repo.",
    ]
    report = _report(table, "bo3", files, skipped)
    reference = (
        "# Blackwing power-ups - BO3 reference (DATA ONLY, not a Mod Tools input)\n"
        "# Generated by powerup_maker.py --target bo3 from powerups.json.\n"
        "# No BO3 power-up format is proven in the repo: wire these by hand in\n"
        "# the BO3 Mod Tools. Do NOT treat this file as a linker input.\n\n"
    )
    for entry in table["stock"]:
        reference += "stock %s %s rate=%.3f effect=%s\n" % (
            entry["id"], entry["display"], entry["default_rate"], entry["effect"]
        )
    for entry in table.get("star_wars", []):
        pool = ",".join("%s:%.3f" % (r["id"], r["rate"]) for r in entry["stock_pool"])
        reference += "star_wars %s %s stock_pool=%s\n" % (
            entry["id"], entry["display"], pool
        )
    notes = (
        "# BO3 notes - Power-Up Maker\n\n"
        "Target: bo3 (dev repo HEAD %s). This emitter produces DATA + VALIDATION\n"
        "ONLY. No BO3 GSC, CSC, Lua or GDT is emitted for power-ups: no BO3\n"
        "power-up format is proven anywhere in the repo.\n\n"
        "- `tools_src/tools/export_to_bo3.py` (Map Maker -> Radiant .map) contains\n"
        "  zero power-up references.\n"
        "- `tools_src/tools/bo3_gdt_textures.py` proves only the GDT field names\n"
        "  `colorMap` (material) and `baseImage` (image). No power-up GDT shape.\n"
        "- No BO3 GSC/CSC power-up registration or drop call is quoted anywhere\n"
        "  in the repo, so no BO7 GSC line (``powerups::powerup_drop``) may be\n"
        "  assumed to run as-is under BO3.\n\n"
        "What to do on the BO3 side (by hand, in the BO3 Mod Tools): take\n"
        "`powerups.json` / `powerups_bo3_reference.txt`, register the stock\n"
        "power-ups the map needs in the BO3 power-up system, and wire the four\n"
        "Star Wars themed drops as named drops over those stock power-ups (the\n"
        "same themed-name-over-stock-drop design the BO7 side uses). If the BO3\n"
        "Mod Tools turn out to need a different shape, update this emitter with\n"
        "a citation to the repo file or Mod Tools doc that proves it - do not\n"
        "guess.\n\n"
        "BO7 behaviour is unchanged by the BO3 target: run the same table with\n"
        "`--target bo7` (the default) for the GSC emitter.\n" % REPO_HEAD
    )
    report_md = (
        "# Power-Up Maker - BO3 emit report\n\n"
        "Target: bo3 (dev repo HEAD %s). DATA + VALIDATION ONLY - no BO3 GSC, "
        "CSC or GDT was emitted, because no BO3 power-up format is proven in "
        "the repo (see BO3_NOTES.md).\n\n"
        "## Stock power-ups (%d)\n\n" % (REPO_HEAD, len(table["stock"]))
    )
    for entry in table["stock"]:
        report_md += "- `%s` (%s) - rate %.3f\n" % (
            entry["id"], entry["display"], entry["default_rate"]
        )
    report_md += "\n## Star Wars themed drops (%d)\n\n" % len(table.get("star_wars", []))
    for entry in table.get("star_wars", []):
        report_md += "- `%s` (%s)\n" % (entry["id"], entry["display"])
    report_md += "\n## Skipped (proposed-not-verified, refused by design)\n\n"
    for item in skipped:
        report_md += "- %s\n" % item
    if outdir is None:
        return report
    os.makedirs(outdir, exist_ok=True)
    _write(outdir, "powerups.json", _canonical_json(table), [])
    _write(outdir, "powerups_bo3_reference.txt", reference, [])
    _write(outdir, "BO3_NOTES.md", notes, [])
    _write(outdir, "emit_report.json", json.dumps(report, indent=1, sort_keys=True) + "\n", [])
    _write(outdir, "emit_report.md", report_md, [])
    return report


def emit(table: dict, target: str, outdir: str | None) -> dict:
    """Validate the target, then emit for it (dry run when outdir is None)."""
    spec = bw_target.validate_target(target)
    if spec.name == "bo3":
        return emit_bo3(table, outdir)
    return emit_bo7(table, outdir)


# ===================================================================================================== 12-01 stage
def _acts():
    try:
        import bw_paths
        a = bw_paths.acts()
    except Exception:  # noqa: BLE001
        a = None
    return a if a and os.path.isfile(a) else r"C:\BO7 Kronos\cod25\kronos\tools\acts.exe"


def _kronos():
    try:
        import bw_paths
        return bw_paths.kronos()
    except Exception:  # noqa: BLE001
        return r"C:\BO7 Kronos\cod25\kronos"


def _run(argv, cwd=None, env=None, timeout=600):
    p = _acts_run(argv, cwd=cwd, env=env, capture_output=True, text=True, errors="replace", timeout=timeout,
                       creationflags=(0x08000000 if os.name == "nt" else 0))
    return p.returncode, (p.stdout or "") + (p.stderr or "")


def compile_check(gsc_path):
    """acts gscc -g bo7 -p pc + gscd -a -> {"ok": True/False/None, "bytes", "getzero", "log"} (None = no acts)."""
    acts = _acts()
    res = {"ok": None, "bytes": 0, "getzero": None, "log": ""}
    if not os.path.isfile(acts):
        res["log"] = "acts.exe not found: " + acts
        return res
    work = tempfile.mkdtemp(prefix="bw_pu_cc_")
    try:
        base = os.path.join(work, "zm_blackwing_powerups")
        code, txt = _run([acts, "-t", "gscc", "-g", "bo7", "-p", "pc", "-o", base, gsc_path], cwd=os.path.dirname(acts))
        res["log"] = txt.strip()[-1200:]
        if code != 0 or not os.path.isfile(base + ".gscc"):
            res["ok"] = False
            return res
        res["bytes"] = os.path.getsize(base + ".gscc")
        asm = base + "_asm"
        _run([acts, "-t", "gscd", "-a", "-o", asm, base + ".gscc"], cwd=os.path.dirname(acts))
        zero, files = 0, 0
        for root, _d, fs in os.walk(asm):
            for fn in fs:
                files += 1
                with open(os.path.join(root, fn), encoding="utf-8", errors="replace") as fh:
                    zero += len(re.findall(r"\bGetZero\b", fh.read()))
        res["getzero"] = zero if files else None
        res["ok"] = bool(files) and zero == 0
        return res
    finally:
        shutil.rmtree(work, ignore_errors=True)


def pool_check(gsc_path, stage_dir):
    """Sandbox copy of mods\\blackwing_menu (gsc_src + scripts) + this GSC as a source placed in the EXISTING bundle
    BUNDLE, gsc_bundle.py stage there, then gsc_pool_check --candidate -> (ok, detail). Never touches kronos\\mods."""
    kronos = _kronos()
    mod = os.path.join(kronos, "mods", "blackwing_menu")
    src = os.path.join(mod, "gsc_src")
    if not os.path.isdir(src):
        return None, "no %s (pool check skipped)" % src
    sand = tempfile.mkdtemp(prefix="bw_pu_pool_")
    try:
        k = os.path.join(sand, "kronos")
        wb = os.path.join(sand, "wb")
        shutil.copytree(src, os.path.join(k, "mods", "blackwing_menu", "gsc_src"))
        if os.path.isdir(os.path.join(mod, "scripts")):
            shutil.copytree(os.path.join(mod, "scripts"), os.path.join(k, "mods", "blackwing_menu", "scripts"))
        shutil.copy2(gsc_path, os.path.join(k, "mods", "blackwing_menu", "gsc_src", GSC_NAME))
        if os.path.isfile(os.path.join(kronos, "mods.json")):
            shutil.copy2(os.path.join(kronos, "mods.json"), os.path.join(k, "mods.json"))
        real = os.path.join(WORKBENCH, "data", "gsc_bundles")
        os.makedirs(os.path.join(wb, "data", "gsc_bundles"))
        if os.path.isfile(os.path.join(real, "state.json")):
            shutil.copy2(os.path.join(real, "state.json"), os.path.join(wb, "data", "gsc_bundles", "state.json"))
        with open(os.path.join(real, "bundles.json"), encoding="utf-8") as fh:
            cfg = json.load(fh)
        stem = os.path.splitext(GSC_NAME)[0]
        if not any(stem in v for v in cfg["bundles"].values()):
            cfg["bundles"].setdefault(BUNDLE, []).append(stem)
        with open(os.path.join(wb, "data", "gsc_bundles", "bundles.json"), "w", encoding="utf-8") as fh:
            json.dump(cfg, fh, indent=1)
        env = dict(os.environ, BW_GSCBUNDLE_KRONOS=k, BW_GSCBUNDLE_WORKBENCH=wb)
        code, txt = _run([sys.executable, "-I", os.path.join(HERE, "gsc_bundle.py"), "stage"], env=env, timeout=1800)
        staged = os.path.join(wb, "staged", "gsc_bundle", "scripts")
        if code != 0 or not os.path.isdir(staged):
            return False, "gsc_bundle stage failed: " + txt.strip()[-600:]
        cand = os.path.join(stage_dir, "pool_candidate", "blackwing_menu")
        shutil.rmtree(cand, ignore_errors=True)
        shutil.copytree(staged, os.path.join(cand, "scripts"))
        cdir = os.path.join(cand, "scripts", "compiled")
        if os.path.isdir(cdir):
            for f in os.listdir(cdir):
                os.utime(os.path.join(cdir, f), None)
        code, txt = _run([sys.executable, "-I", os.path.join(HERE, "gsc_pool_check.py"), "--candidate", cand, "--json"],
                         timeout=900)
        try:
            r = json.loads(txt[txt.index("{"):])
        except ValueError:
            return False, "gsc_pool_check gave no JSON: " + txt.strip()[-400:]
        det = "%s: %s of %s bytes used, %d scripts placed of %d" % (
            r.get("status"), "{:,}".format(r.get("used", 0)), "{:,}".format(r.get("pool", 0)),
            r.get("placed", 0), r.get("scripts", 0))
        return (not r.get("refused")), det
    finally:
        shutil.rmtree(sand, ignore_errors=True)


def stage_bo7(table, out=None, pool=False, log=print):
    """Emit the BO7 files into the stage folder, compile-check the GSC (GetZero 0) and optionally pool-check it.
    Writes INSTALL.txt for main Claude. -> {"ok", "out", "compile", "pool"}."""
    out = out or STAGE_DIR
    emit_bo7(table, out)
    gsc = os.path.join(out, GSC_NAME)
    cc = compile_check(gsc)
    log("compile: %s (%s bytes, GetZero %s)" % ({True: "OK", False: "FAILED", None: "SKIPPED"}[cc["ok"]],
                                                cc["bytes"], cc["getzero"]))
    if cc["ok"] is False:
        log(cc["log"])
    pr = (None, "not run (add --pool)")
    if pool and cc["ok"]:
        log("pool check: gsc_bundle stage in a sandbox + gsc_pool_check --candidate (a few minutes)...")
        pr = pool_check(gsc, out)
        log("pool: %s - %s" % ({True: "OK", False: "REFUSED", None: "SKIPPED"}[pr[0]], pr[1]))
    with open(os.path.join(out, "INSTALL.txt"), "w", encoding="utf-8") as fh:
        fh.write("Power-Up Maker - staged BO7 game part (main Claude installs; tools never write kronos\\mods)\n\n"
                 "1. Copy %s to cod25\\kronos\\mods\\blackwing_menu\\gsc_src\\ (edit lock).\n"
                 "2. Add \"%s\" to the \"%s\" list in data\\gsc_bundles\\bundles.json (an EXISTING bundle: no new\n"
                 "   Kronos script slot; the default bundle zm_bwb_extra does not exist yet and would cost one).\n"
                 "3. py -3.12 -I tools\\gsc_bundle.py install, then gsc_bundle.py status (slots must stay 60).\n"
                 "4. In game it is OFF until dvar bw_powerups 1; nothing calls bw_pu_drop_* yet (library + no-op\n"
                 "   player_powerup hook), so ON changes nothing either until a caller is wired.\n\n"
                 "compile: ok=%s bytes=%s GetZero=%s\npool: %s %s\n"
                 % (GSC_NAME, os.path.splitext(GSC_NAME)[0], BUNDLE, cc["ok"], cc["bytes"], cc["getzero"],
                    pr[0], pr[1]))
    return {"ok": cc["ok"] is not False and pr[0] is not False, "out": out, "compile": cc, "pool": pr}


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Blackwing Station custom power-up drops: validate a "
                    "power-up table and emit the BO7 GSC (or BO3 data-only "
                    "reference). Offline, stdlib only."
    )
    parser.add_argument(
        "--in",
        dest="input",
        default=None,
        metavar="FILE",
        help="power-up table JSON (default: data\\powerups\\powerups.json)",
    )
    bw_target.add_target_arg(parser)
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("list", help="print the power-up table (stock + Star Wars)")
    sub.add_parser("validate", help="validate the table; refuse on any problem")
    emit_p = sub.add_parser("emit", help="emit files for the target (dry run unless --out is given)")
    # `emit --target bo3` and `--target bo3 emit` both work; SUPPRESS so the sub-parser never overwrites the
    # top-level value with its own default (12-01 merge fix)
    bw_target.add_target_arg(emit_p, default=argparse.SUPPRESS)
    emit_p.add_argument(
        "--out",
        default=None,
        metavar="DIR",
        help="output directory (omit for a dry run: print what would be written)",
    )
    stage_p = sub.add_parser("stage", help="BO7: emit + acts compile (GetZero 0) [+ --pool sandbox bundle check] "
                                           "into the stage folder (default %s)" % STAGE_DIR)
    stage_p.add_argument("--out", default=None, metavar="DIR")
    stage_p.add_argument("--pool", action="store_true",
                         help="also gsc_bundle stage in a sandbox + gsc_pool_check --candidate (a few minutes)")
    return parser


def main(argv=None) -> int:
    args = _build_parser().parse_args(argv)
    try:
        table = load_table(args.input)
        warnings = validate_table(table)
    except PowerupError as exc:
        print("error: %s" % exc, file=sys.stderr)
        return 2
    for warning in warnings:
        print("warning: %s" % warning, file=sys.stderr)

    if args.command == "list":
        print("stock power-ups (%d):" % len(table["stock"]))
        for entry in table["stock"]:
            print("  %-18s %-22s rate %.3f  %s" % (
                entry["id"], entry["display"], entry["default_rate"], entry["effect"]
            ))
        print("star wars themed drops (%d):" % len(table.get("star_wars", [])))
        for entry in table.get("star_wars", []):
            pool = ", ".join("%s %.3f" % (r["id"], r["rate"]) for r in entry["stock_pool"])
            print("  %-18s %-22s pool: %s" % (entry["id"], entry["display"], pool))
        return 0

    if args.command == "validate":
        print("power-up table OK: %d stock, %d star wars themed drops"
              % (len(table["stock"]), len(table.get("star_wars", []))))
        return 0

    if args.command == "stage":
        r = stage_bo7(table, args.out, pool=args.pool)
        print("staged to %s - %s" % (r["out"], "OK" if r["ok"] else "PROBLEM"))
        return 0 if r["ok"] else 1

    # emit
    try:
        report = emit(table, args.target, args.out)
    except bw_target.UnknownTargetError as exc:
        print("error: %s" % exc, file=sys.stderr)
        return 2
    if args.out is None:
        print("dry run (no --out, nothing written) - target %s would write:" % report["target"])
        for name in report["files_written"]:
            print("  %s" % name)
        for item in report["skipped"]:
            print("  skipped: %s" % item)
    else:
        print("wrote %d files to %s (target %s):" % (
            len(report["files_written"]), args.out, report["target"]))
        for name in report["files_written"]:
            print("  %s" % name)
        for item in report["skipped"]:
            print("  skipped: %s" % item)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
