r"""own_map_rows.py (12-04): puts our own maps (tools\bo3_own_map.py) into the Select Match map lists: it writes the block
"-- OWN MAPS BEGIN ... -- OWN MAPS END" of lua\blackwing_native_modes_post.lua from all recipe.json files.

  py -3.12 tools\own_map_rows.py list             the maps, their group, their row ids and if they go into the menu
  py -3.12 tools\own_map_rows.py write            write the block (old file goes to backups\own_map_rows\<time>\)
  py -3.12 tools\own_map_rows.py write --check    only say what would change
  py -3.12 tools\own_map_rows.py write --all      also maps that have no finished mod yet (they would be dead buttons)

A map goes into the menu when its mod is there: a Lua file in D:\zm_bo7_staging\mods\*\lua (or --mods) that sets
BLACKWING_OWN_MAPS for that map name, or "ready": true in its recipe ("ready": false = never).
Every map keeps its slot (0..39, row ids 1000002000 + slot * 2 and 1000002100 + slot * 2) as long as it stays in the
block; a new map takes the lowest free one. Writes only the local source, never under cod25."""
import argparse
import datetime
import glob
import json
import os
import re
import shutil
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
LUA = os.path.join(ROOT, "lua", "blackwing_native_modes_post.lua")
BACKUPS = os.path.join(ROOT, "backups", "own_map_rows")
# bo3_own_map.py writes to _own; "own" is the name in the first plan
RECIPES = [r"E:\zm_bo7_custom_ff\_own", r"E:\zm_bo7_custom_ff\own"]
MODS = [r"D:\zm_bo7_staging\mods"]
FORMAT = "blackwing_own_map/1"
BEGIN, END = "  -- OWN MAPS BEGIN", "  -- OWN MAPS END"
MAX_MAPS = 40
STD_BASE, LIST_BASE = 1000002000, 1000002100
GAMES = ["WaW", "BO1", "BO2", "BO3", "BO4", "CW", "BO6", "Blackwing", "Ghosts"]  # = GROUPS in the Lua, same order
HOSTS = ("zm_sat_ruby", "zm_sat_firefly", "zm_sat_mantis", "zm_sat_locust", "zm_sat_hornet", "zm_sat_scarab")  # = BASE_MAPS in the Lua
# the game each map of BO3 came from FIRST (wins over the recipe), in release order
FIRST_GAME = {"zm_prototype": "WaW", "zm_asylum": "WaW", "zm_sumpf": "WaW", "zm_theater": "BO1", "zm_cosmodrome": "BO1",
              "zm_temple": "BO1", "zm_moon": "BO1", "zm_tomb": "BO2", "zm_zod": "BO3", "zm_factory": "BO3",
              "zm_castle": "BO3", "zm_island": "BO3", "zm_stalingrad": "BO3", "zm_genesis": "BO3",
              "zm_town": "Ghosts", "zm_armory": "Ghosts", "zm_beacon": "Ghosts", "zm_dlc3": "Ghosts", "zm_last": "Ghosts"}
ORDER = {m: i for i, m in enumerate(FIRST_GAME)}
NAME_RE = re.compile(r"^[a-z0-9_]{1,40}$")
PICTURE_RE = re.compile(r"^[A-Za-z0-9_]{1,64}$")


def read_text(p):
    with open(p, encoding="utf-8", newline="") as f:
        return f.read()


def lua_str(s):
    """a Lua string in plain ASCII (other letters as their UTF-8 bytes)"""
    out = ""
    for b in " ".join(str(s).split()).encode("utf-8"):
        c = chr(b)
        out += "\\" + c if c in '\\"' else c if 32 <= b < 127 else "\\%03d" % b
    return '"' + out + '"'


def built_maps(mods):
    """map names that a mod's Lua registers in BLACKWING_OWN_MAPS"""
    out = set()
    for root in mods:
        for p in glob.glob(os.path.join(root, "*", "lua", "*.lua")):
            try:
                with open(p, encoding="utf-8", errors="replace") as f:
                    t = f.read()
            except OSError:
                continue
            if "BLACKWING_OWN_MAPS" in t and os.path.basename(p) != os.path.basename(LUA):
                out.update(re.findall(r"\bzm_[a-z0-9_]+\b", t))
    return out


def read_recipes(roots):
    """(good maps, messages about the others)"""
    maps, bad = {}, []
    for root in roots:
        for p in sorted(glob.glob(os.path.join(root, "*", "recipe.json"))):
            try:
                with open(p, encoding="utf-8-sig") as f:
                    r = json.load(f)
            except (OSError, ValueError) as e:
                bad.append("%s: can not be read (%s)" % (p, e))
                continue
            if not isinstance(r, dict) or r.get("format") != FORMAT:
                bad.append("%s: not a %s file" % (p, FORMAT))
                continue
            name = str(r.get("map") or "")
            game = FIRST_GAME.get(name) or r.get("game")
            why = (not NAME_RE.match(name) and "bad map name %r" % name
                   or name in maps and "%s is there twice" % name
                   or game not in GAMES and "game %r is none of %s" % (game, ", ".join(GAMES))
                   or r.get("host") not in HOSTS and "host %r is no BO7 map we have rows for" % r.get("host"))
            if why:
                bad.append("%s: %s" % (p, why))
                continue
            pics = r.get("pictures")
            card = pics.get("card") if isinstance(pics, dict) else None
            if card and not PICTURE_RE.match(str(card)):
                bad.append("%s: picture name %r left out" % (p, card))
                card = None
            title = " ".join(str(r.get("title") or name).split())[:48]
            desc = r.get("desc") or ("%s on its own stage, high above a BO7 map. What is not built yet is BO7's own. "
                                     "Offline / private only." % title)
            maps[name] = {"own": name, "title": title, "game": game, "host": r["host"], "image": card, "ready": r.get("ready"),
                          "desc": " ".join(str(desc).split())[:300]}
    return maps, bad


def block_span(text):
    b, e = text.find(BEGIN), text.find(END)
    if b < 0 or e < b or text.count(BEGIN) != 1 or text.count(END) != 1:
        raise SystemExit("the Lua file has no single OWN MAPS BEGIN ... END block (is it v1.9?)")
    return b, text.index("\n", e) + 1


def old_slots(text):
    b, e = block_span(text)
    return {m: int(s) for s, m in re.findall(r'\{ slot = (\d+), key = "[^"]*", own = "([^"]+)"', text[b:e])}


def give_slots(maps, old):
    if len(maps) > MAX_MAPS:
        raise SystemExit("%d maps, but there is only room for %d" % (len(maps), MAX_MAPS))
    out, used = {}, set()
    for n in maps:
        if n in old and old[n] < MAX_MAPS and old[n] not in used:
            out[n] = old[n]
            used.add(old[n])
    free = iter(s for s in range(MAX_MAPS) if s not in used)
    for n in sort_maps(maps):
        if n not in out:
            out[n] = next(free)
    return out


def sort_maps(maps):
    return sorted(maps, key=lambda n: (GAMES.index(maps[n]["game"]), ORDER.get(n, 999), maps[n]["title"].lower(), n))


def make_block(maps, slots):
    L = [BEGIN + " (generated by tools\\own_map_rows.py: run it again, do not edit here)", "  local OWN = {"]
    for n in sort_maps(maps):
        m = maps[n]
        L.append("    { slot = %d, key = %s, own = %s, title = %s," % (slots[n], lua_str("own_" + n), lua_str(n), lua_str(m["title"])))
        L.append("      game = %s, map = %s,%s" % (lua_str(m["game"]), lua_str(m["host"]),
                                                   " image = %s," % lua_str(m["image"]) if m["image"] else ""))
        L.append("      desc = %s }," % lua_str(m["desc"]))
    return "\n".join(L + ["  }", END]) + "\n"


def lua_error(text):
    """None = compiles, else the error; 'not checked' without lupa"""
    try:
        from lupa import lua51
    except ImportError:
        return "not checked"
    return lua51.LuaRuntime().eval("function(s) local f, e = loadstring(s, 'native_modes'); return e end")(text)


def plan(lua, recipes, mods, everything=False):
    """-> (new Lua text, old Lua text, maps in the menu, slots, maps that wait, messages)"""
    text = read_text(lua)
    maps, bad = read_recipes(recipes)
    built = built_maps(mods)
    go = {n: m for n, m in maps.items() if m["ready"] is not False and (everything or m["ready"] is True or n in built)}
    slots = give_slots(go, old_slots(text))
    b, e = block_span(text)
    block = make_block(go, slots)
    if "\r\n" in text:
        block = block.replace("\n", "\r\n")
    return text[:b] + block + text[e:], text, go, slots, {n: m for n, m in maps.items() if n not in go}, bad


def write(lua, new, old, backups=BACKUPS):
    if "cod25" in [p.lower() for p in os.path.realpath(lua).split(os.sep)]:
        raise SystemExit("this tool does not write into the BO7 folder: write the local source, then install that file")
    err = lua_error(new)
    if err == "not checked":
        print("NOTE: lupa is missing, the Lua was not checked (use py -3.12)")
    elif err:
        raise SystemExit("nothing written, the new Lua does not compile: %s" % err)
    d = os.path.join(backups, datetime.datetime.now().strftime("%Y%m%d_%H%M%S_%f"))
    os.makedirs(d)
    shutil.copy2(lua, d)
    tmp = lua + ".tmp"
    with open(tmp, "w", encoding="utf-8", newline="") as f:
        f.write(new)
    if read_text(lua) != old:  # another agent wrote it in the meantime
        os.remove(tmp)
        raise SystemExit("nothing written: the Lua file changed while this tool was running, run it again")
    os.replace(tmp, lua)
    return d


def lost(old, new):
    """maps the menu has now and would not have after the write"""
    keys = lambda t: set(re.findall(r'"(zm_[a-z0-9_]+)"', t or ""))
    return sorted(keys(old) - keys(new))


def main(argv=None):
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    a.add_argument("do", choices=("list", "write"))
    a.add_argument("--lua", default=LUA)
    a.add_argument("--recipes", action="append", help="folder with <map>\\recipe.json (can be given more than once)")
    a.add_argument("--mods", action="append", help="folder with finished mods (can be given more than once)")
    a.add_argument("--all", action="store_true", help="also maps without a finished mod")
    a.add_argument("--check", action="store_true", help="write nothing")
    a.add_argument("--drop", action="store_true", help="let maps go out of the menu whose finished mod is not found")
    o = a.parse_args(argv)
    new, old, go, slots, wait, bad = plan(o.lua, o.recipes or RECIPES, o.mods or MODS, o.all)
    for n in sort_maps(go):
        s = slots[n] * 2
        print("%-4s %-22s %-16s rows %d/%d + %d/%d" % (go[n]["game"], go[n]["title"], n, STD_BASE + s, STD_BASE + s + 1,
                                                       LIST_BASE + s, LIST_BASE + s + 1))
    for n in sort_maps(wait):
        print("%-4s %-22s %-16s waits: no finished mod yet" % (wait[n]["game"], wait[n]["title"], n))
    for b in bad:
        print("LEFT OUT", b)
    print("%d maps in the menu, %d wait, %d messages" % (len(go), len(wait), len(bad)))
    if o.do == "write":
        if new == old:
            print("the block is already like this, nothing written")
        elif lost(old, new) and not o.drop:
            print("NOT written: these maps are in the menu now and would go out of it: %s\nTheir finished mods were not found in the folders asked. "
                  "Give the right --mods / --recipes, or --drop when they really have to go. New maps go in with the One-Click Map tool."
                  % ", ".join(lost(old, new)))
            return 1
        elif o.check:
            print("the block would change (--check: nothing written)")
        else:
            print("written: %s\nold file: %s" % (o.lua, write(o.lua, new, old)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
