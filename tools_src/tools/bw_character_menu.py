#!/usr/bin/env python3
"""Audit BO7 operator model availability and maintain the menu mappings.

Status separates model files, enabled dependencies, map scope and current Lua
references. Configured does not imply loaded, wearable or tested in a match.
Install only emits globally eligible mappings. A per-map model must never
replace the normal skin in the lobby for every map. No Library settings change.
"""
import argparse
import re
import subprocess
from pathlib import Path
import json
import os
import shutil
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import bw_paths  # noqa: E402


LUA = "blackwing_operators_post.lua"
BEGIN = "-- BWH_ORIGINAL_MODELS begin"
END = "-- BWH_ORIGINAL_MODELS end"
HOOK_BODY = "  O.bodyFor = function(h)\n"
HOOK_SKIN = "  local function heroSkin(h)\n"


# ------------------------------------------------------------------ what exists
def installed_models(mods=None, enabled_only=True):
    """-> {(model name): (zone folder, zone name)} for every bw_ch_* model in an installed (and enabled) mod"""
    mods = mods or bw_paths.kronos_mods()
    out = {}
    if not os.path.isdir(mods):
        return out
    enabled = _read_object(Path(mods).parent / "mods.json").get("enabled")
    if not isinstance(enabled, dict):
        if enabled_only:
            return out
        enabled = {}
    # switched-on packs come last: when two packs hold the same model, the one that is on counts
    for d in sorted(os.listdir(mods), key=lambda d: (enabled.get(d) is True, d)):
        if enabled_only and enabled.get(d) is not True:
            continue
        p = os.path.join(mods, d, "bw_models.json")
        if not os.path.isfile(p):
            continue
        try:
            with open(p, encoding="utf-8-sig") as f:
                j = json.load(f)
        except (OSError, ValueError):
            continue
        if not isinstance(j, dict) or not isinstance(j.get("models"), list):
            continue
        for m in j["models"]:
            if not isinstance(m, dict):
                continue
            if str(m.get("name", "")).startswith("bw_ch_"):
                out[m["name"]] = (d, j.get("zone"))
    return out


def _read_object(path):
    try:
        value = path.read_text(encoding="utf-8-sig")
        data = json.loads(value)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def audit(mods, rows, text, map_name=None):
    root = Path(mods)
    enabled = _read_object(root.parent / "mods.json").get("enabled")
    enabled = enabled if isinstance(enabled, dict) else {}
    block_text = text.partition(BEGIN)[2].partition(END)[0]
    mapped = {int(i): m for i, m in re.findall(r'(?m)^\s*\[(\d+)\]\s*=\s*"(bw_ch_\w+)"', block_text)}
    packs, eligible = {}, []
    for row in rows:
        idx, name, slug, model, folder, zone = row
        if folder not in packs:
            path = root / folder
            meta = _read_object(path / "mod.json")
            reasons = []
            if not meta:
                reasons.append("invalid mod metadata")
            if enabled.get(folder) is not True:
                reasons.append("disabled" if enabled.get(folder) is False else "enablement unknown")
            dependencies = meta.get("requires", [])
            if not isinstance(dependencies, list) or not all(isinstance(x, str) for x in dependencies):
                reasons.append("invalid dependencies")
            else:
                reasons.extend("dependency unavailable: " + x for x in dependencies if enabled.get(x) is not True)
            ff = path / "mod.ff"
            if not ff.is_file() or not ff.stat().st_size:
                reasons.append("missing or empty mod.ff")
            maps = meta.get("zone_maps", [])
            if not isinstance(maps, list) or not all(isinstance(x, str) for x in maps):
                reasons.append("invalid map scope")
                maps = []
            if "zone_maps" in meta:
                # a named map must be in the list; without a name a pack for the usual four maps counts as open
                if (map_name not in maps) if map_name else len(maps) < 4:
                    reasons.append("map restricted")
            packs[folder] = dict(count=0, maps=maps, reasons=reasons)
        info = packs[folder]
        info["count"] += 1
        if not info["reasons"]:
            eligible.append(row)
    allowed = {r[0]: r[3] for r in eligible}
    return dict(packs=packs, mapped=mapped, eligible=eligible,
                stale=sorted(i for i, model in mapped.items() if allowed.get(i) != model))


def game_closed():
    try:
        result = subprocess.run(["tasklist", "/FO", "CSV", "/NH"], capture_output=True, timeout=10)
    except (OSError, subprocess.TimeoutExpired):
        return False
    listing = result.stdout.lower()
    return (result.returncode == 0 and b'.exe"' in listing
            and not any(b'"' + name + b'.exe"' in listing for name in (b"cod25-cod", b"cod25", b"cod", b"bo7")))


def offered(mods=None, enabled_only=True):
    """-> [(idx, name, slug, model, zone folder, zone)] for heroes that have an installed original model"""
    have = installed_models(mods, enabled_only=enabled_only)
    if not have:
        return []
    import own_character as O
    by_model = {O.model_name(h): h for h in O.heroes()}
    rows = []
    for model, (folder, zone) in have.items():
        h = by_model.get(model)
        if not h:
            continue
        rows.append((h["idx"], h["name"], h["slug"], model, folder, zone))
    return sorted(rows)


# ------------------------------------------------------------------ the Lua block
def block(rows):
    lines = [BEGIN,
             "-- Generated by tools/bw_character_menu.py from globally eligible character packs - do not edit by hand.",
             "-- A hero listed here is worn as its own converted model (Route B): heroSkin() stands down so Route A does",
             "-- not put a BO7 operator skin over it. Regenerate with:  py -3.12 tools\\bw_character_menu.py install"]
    if rows:
        lines.append("  local BWH_ORIGINAL_MODELS = {")
        for idx, name, slug, model, folder, zone in rows:
            lines.append('    [%d] = "%s", -- %s  (%s)' % (idx, model, name, folder))
        lines.append("  }")
    else:
        lines.append("  local BWH_ORIGINAL_MODELS = {}")
    lines.append(END)
    return "\n".join(lines) + "\n"


def patch(text, rows):
    """insert or replace the block and the two hooks. -> new text. Idempotent."""
    src = text
    if BEGIN in src and END in src:
        a = src.index(BEGIN)
        b = src.index(END, a) + len(END)
        if src[b:b + 1] == "\n":
            b += 1
        src = src[:a] + block(rows) + src[b:]
    else:
        if HOOK_SKIN not in src:
            raise SystemExit("REFUSED: %s does not contain the expected line %r -- the file was changed by hand; the "
                             "menu patch is not applied." % (LUA, HOOK_SKIN.strip()))
        src = src.replace(HOOK_SKIN, block(rows) + HOOK_SKIN, 1)
    # hook 1: Route A stands down
    old = HOOK_SKIN + "    local s = h and h.bo7_skin\n"
    new = (HOOK_SKIN +
           "    if BWH_ORIGINAL_MODELS[tonumber(h and h.idx) or 0] then return \"\" end   -- has its own model (Route B)\n" +
           "    local s = h and h.bo7_skin\n")
    if new not in src:
        if old not in src:
            raise SystemExit("REFUSED: heroSkin() is not in the shape this tool knows; nothing written")
        src = src.replace(old, new, 1)
    # hook 2: Route B gets the real model
    old = HOOK_BODY + "    if type(h) ~= \"table\" or (tonumber(h.idx) or 0) <= 0 then return \"\" end\n"
    new = (HOOK_BODY +
           "    local m = BWH_ORIGINAL_MODELS[tonumber(h and h.idx) or 0]\n" +
           "    if m then return m end                                                     -- its own converted model\n" +
           "    if type(h) ~= \"table\" or (tonumber(h.idx) or 0) <= 0 then return \"\" end\n")
    if new not in src:
        if old not in src:
            raise SystemExit("REFUSED: O.bodyFor() is not in the shape this tool knows; nothing written")
        src = src.replace(old, new, 1)
    return src


def unpatch(text):
    a = text.find(BEGIN)
    if a < 0:
        return text
    b = text.index(END, a) + len(END)
    if text[b:b + 1] == "\n":
        b += 1
    out = text[:a] + text[b:]
    out = out.replace("    if BWH_ORIGINAL_MODELS[tonumber(h and h.idx) or 0] then return \"\" end   -- has its own model (Route B)\n", "", 1)
    out = out.replace("    local m = BWH_ORIGINAL_MODELS[tonumber(h and h.idx) or 0]\n"
                      "    if m then return m end                                                     -- its own converted model\n", "", 1)
    # Old menu versions used the generated table in the appearance label too.
    out = re.sub(r'(?m)^    if BWH_ORIGINAL_MODELS\[.*? then return "In match: ORIGINAL .*? end\n', '', out)
    return out


# ------------------------------------------------------------------ checks
def lua_ok(text):
    """Verify Lua 5.1 syntax using lupa.lua51 (falls back to character_maker_core)."""
    try:
        import lupa.lua51 as l51
        L = l51.LuaRuntime(unpack_returned_tuples=True)
        ok, err = L.eval("function(s, n) local f, e = loadstring(s, n); return f ~= nil, e or '' end")(text, LUA)
        return bool(ok), (err if not ok else "loads clean (lua51)")
    except Exception:  # noqa: BLE001
        pass
    try:
        from character_maker_core import Model
    except Exception as e:  # noqa: BLE001
        return False, "Lua engine not importable (%s): syntax check skipped" % str(e)[:120]
    try:
        L = Model(use_lua=True).lua()
        err = L.eval("function(s, n) local f, e = load(s, n) return e end")(text, LUA)
        return (err is None), (err or "loads clean")
    except Exception as e:  # noqa: BLE001
        return False, str(e)[:300]


def write_checked(path, before, after):
    path = Path(path)
    if not game_closed() or path.read_text(encoding="utf-8") != before:
        raise SystemExit("REFUSED: game state or menu changed")
    tmp = path.with_suffix(".lua.%d.new" % time.time_ns())
    with tmp.open("x", encoding="utf-8", newline="\n") as f:
        f.write(after)
    if not game_closed() or path.read_text(encoding="utf-8") != before:
        raise SystemExit("REFUSED: game state or menu changed")
    os.replace(tmp, path)


def appearance_evidence(lines):
    """Use only the latest operator selection. A requested body is not a visual result."""
    hero = body = observed = None
    status = "No operator request recorded"
    for line in lines:
        if "blackwing operators: " not in line:
            continue
        msg = line.partition("blackwing operators: ")[2]
        req = re.match(r"(?:picked hero |in match: bw_hero=)(\d+)\b.*?\bbody=([\w.-]+)", msg)
        if msg.startswith("loaded ("):
            hero = body = observed = None
            status = "No operator request recorded"
            continue
        if req:
            if msg.startswith("in match:") and (hero, body) == req.groups():
                continue
            hero, body = req.groups()
            observed = None
            status = "Awaiting model readback"
            continue
        if hero is None or not msg.startswith("hero gsc: "):
            continue
        # The rest of the line can contain old arms/import diagnostics.
        main = msg.split(" || ", 1)[0]
        owner = re.search(r"\| hero (\d+)\b", main)
        if owner and owner.group(1) != hero:
            continue
        current = re.search(r"\bmodel now ([\w.-]+)", main)
        if "NONE " in main or "off (bw_hero" in main:
            observed, status = None, "Stock or operator script inactive"
        elif current and re.search(r"\bBODY " + re.escape(body) + r"\b", main):
            observed = current.group(1)
            status = ("Model name matched" if observed == body and body != "-"
                      else "Model mismatch")
        elif re.search(r"\bSKIN ", main):
            observed, status = None, "BO7 skin reported"
    return dict(hero=hero, requested=body, observed=observed, status=status)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("cmd", choices=("status", "install", "uninstall"))
    ap.add_argument("--log", type=Path, help="status only: read operator events from this game log")
    ap.add_argument("--map", dest="map_name", help="status only: inspect a specific map without changing the menu")
    a = ap.parse_args(argv)
    if (a.map_name or a.log) and a.cmd != "status":
        ap.error("--log and --map require status")

    rows = offered(enabled_only=False)
    lua_dir = os.path.join(bw_paths.kronos_mods(), "blackwing_menu", "lua")
    path = os.path.join(lua_dir, LUA)
    if not os.path.isfile(path):
        print("REFUSED: %s is not there (is blackwing_menu installed?)" % path)
        return 2

    with open(path, encoding="utf-8") as f:
        txt = f.read()
    own_lists = "O.ownModel = function" in txt                                 # since 12-22 every pack says itself what it holds
    if own_lists and a.cmd != "status":
        print("Nothing to write: the menu reads the lists inside the character packs. Switch packs with the Character Studio, page My operator.")
        return 0
    info = audit(bw_paths.kronos_mods(), rows, txt, a.map_name)
    if own_lists:
        info["mapped"], info["stale"] = {r[0]: r[3] for r in info["eligible"]}, []
    print("Roster models on disk: %d | menu references: %d | configuration candidates: %d" %
          (len(rows), len(info["mapped"]), len(info["eligible"])))
    for folder, data in info["packs"].items():
        print("%s (%d), maps=%s: %s" % (folder, data["count"], ",".join(data["maps"]) or "no map filter",
                                       "; ".join(data["reasons"]) or "configured, runtime unverified"))
    print("Unavailable menu IDs:", info["stale"])
    print("No in-game appearance verification. Menu:", path)
    if a.cmd == "status":
        log = a.log or Path(bw_paths.kronos_mods()).parents[1] / "poi_reg.log"
        try:
            with log.open(encoding="utf-8", errors="replace") as stream:
                print("Log evidence (not visual confirmation):", json.dumps(appearance_evidence(stream)))
        except OSError as exc:
            print("No log evidence:", exc)
            if a.log:
                return 2
        for row in rows:
            print("  %d %s %s [%s]" % (row[0], row[1], row[3], row[4]))
        return 0
    if a.cmd == "install" and not info["eligible"] and info["mapped"]:
        print("REFUSED: no eligible mappings. Check the Library and map filters before replacing the menu.")
        return 2
    rows = info["eligible"]
    if not game_closed():
        print("REFUSED: BO7 is running or its state is unknown")
        return 2

    if a.cmd == "uninstall":
        out = unpatch(txt)
        ok, why = lua_ok(out)
        if not ok:
            print("REFUSED: the result would not load in Lua (%s); nothing written" % why)
            return 3
        if out == txt:
            print("nothing to remove")
            return 0
        bak = path + ".bak_charselect_" + time.strftime("%Y%m%d_%H%M%S")
        shutil.copyfile(path, bak)
        write_checked(path, txt, out)
        print("removed. backup: %s" % bak)
        return 0

    out = patch(txt, rows)
    ok, why = lua_ok(out)
    if not ok:
        print("REFUSED: the patched file would not load in Lua (%s); nothing written" % why)
        return 3
    if out == txt:
        print("already up to date, nothing written")
        return 0
    bak = path + ".bak_charselect_" + time.strftime("%Y%m%d_%H%M%S")
    shutil.copyfile(path, bak)
    write_checked(path, txt, out)
    print("written. backup: %s" % bak)
    print("Lua check: %s" % why)
    return 0


if __name__ == "__main__":
    sys.exit(main())
