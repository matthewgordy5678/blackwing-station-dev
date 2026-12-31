"""bw_class_to_game.py - puts a saved Create-a-Class preset into the picks file BO7 reads (kronos/bo6/picks.json): your operator and ONE custom gun.
The operator entry is made by the game's own menu Lua, run offline, so it is what the in-game menu would save. Everything else in the file stays.
BO7 must be closed. The old file is kept, undo() puts it back. Mods, scripts and protected files are never touched.
What the game can NOT take from a class yet is said in "left_out": a second custom gun, the HUD, lethal, tactical and perks.

  py -3.12 tools/bw_class_to_game.py check <class name>     nothing is written
  py -3.12 tools/bw_class_to_game.py send  <class name>
  py -3.12 tools/bw_class_to_game.py undo
Library: check(base, name) / send(base, name) / undo(base) -> {"ok", "says": [...], "left_out": [...], "problems": [...]}"""
import hashlib, json, os, re, sys, time
from pathlib import Path

if str(Path(__file__).parent) not in sys.path: sys.path.insert(0, str(Path(__file__).parent))
import bw_game_mounts as M
import bw_proc_snapshot as P

KRONOS = Path("C:/BO7 Kronos/cod25/kronos")
SLOTS = (("primary_weapon", 0), ("secondary_weapon", 1))


def _plain(s): return re.sub(r"[^A-Z0-9]", "", str(s).upper())
def _text(p): return Path(p).read_text(encoding="utf-8-sig")
def _sha(b): return hashlib.sha256(b).hexdigest()


def switched_on(kronos):
    j = json.loads(re.sub(r",(\s*[}\]])", r"\1", _text(Path(kronos) / "mods.json")))
    return {k for k, v in j.get("enabled", j).items() if v is True}


def guns(kronos):
    """key -> name of every gun BO7's class page offers"""
    t = _text(Path(kronos) / "mods/bw_class_guns/lua/bw_class_guns_post.lua")
    a = t.index("local GUNS = {"); return dict(re.findall(r'^\s*\{ "(\w+)", "\w+", "([^"]+)"', t[a:t.index("\n  }", a)], re.M))


def with_operator(kronos, picks, number):
    """-> (picks with the operator, name): the menu's own pickHero does it"""
    from lupa.lua51 import LuaRuntime
    mods = Path(kronos) / "mods"; lua = mods / "blackwing_menu/lua"; on = switched_on(kronos)
    L = LuaRuntime(unpack_returned_tuples=True)
    L.execute("vars={}; Dvar={GetDvarString=function(k)return vars[k] end,SetDvarString=function(k,v)vars[k]=v end}\n"
              "Engine={InFrontend=function()return true end}; KRONOS={log=function()end}; xhashdvar=function(x)return x end")
    L.globals().vars["kronos_bo6_var"] = picks
    packs = [p for p in sorted(mods.glob("bw_own_chars_*/lua/*.lua")) if p.parents[1].name in on]
    packs += [p for p in sorted(mods.glob("bw_quad_saber/lua/*.lua")) if "bw_quad_saber" in on]      # four-armed Grievous brings his own menu row
    for p in (lua / "blackwing_heroes_data_post.lua", lua / "blackwing_hero_bodies_data_post.lua", *packs, lua / "blackwing_operators_post.lua"):
        L.execute(_text(p))
    name = L.eval("(function(n) local o=BLACKWING_OPERATORS; for _,h in ipairs(BLACKWING_ALL_HEROES) do if h.idx==n and o.pickHero(h) then return tostring(h.name or n) end end end)")(number)
    if not name: raise ValueError("operator %s is not in the game's menu" % number)
    new = L.globals().vars["kronos_bo6_var"]
    if (re.search(r"(?:^|;)bwhero=(\d+)\.", new) or [0, ""])[1] != str(number): raise ValueError("the menu did not take operator %s" % number)
    return new, name


def current(kronos=KRONOS):
    """-> (operator number or None, gun key or None) that BO7 has saved now"""
    picks = json.loads(_text(Path(kronos) / "bo6/picks.json"))["values"]["picks"]
    hero, gun = re.search(r"(?:^|;)bwhero=(\d+)\.", picks), re.search(r"(?:^|;)bwgun=(\w+)\.", picks)
    return int(hero[1]) or None if hero else None, gun[1] if gun and gun[1] != "none" else None


def with_gun(picks, key, slot):
    out = [e for e in picks.split(";") if e and not e.startswith("bwgun=")]
    return ";".join(out + ["bwgun=%s.%d" % (key, slot)]) + ";"


def manual_items(lo):
    """Selections that cannot go into the menu picks file, even for a map-only class."""
    out = []
    if (lo.get("map") or {}).get("id"):
        out.append("Map: open this preset in Station's Create-a-Class to review the map separately.")
    for k, n in (("hud_theme", "HUD"), ("lethal", "Lethal"), ("tactical", "Tactical"), ("perks", "Perks")):
        v = lo.get(k); v = v.get("id") if isinstance(v, dict) else [p for p in v if p] if isinstance(v, list) else v
        if v: out.append("%s: set it in BO7 itself for now." % n)
    return out


def plan(preset, kronos=KRONOS):
    """-> (report, new bytes of picks.json or None)"""
    r = {"ok": False, "says": [], "left_out": [], "problems": []}; f = Path(kronos) / "bo6/picks.json"
    lo = preset.get("loadout") if isinstance(preset, dict) else None
    if M.loadout_errors(lo):
        r["problems"].append("Invalid class file. Check the map, weapons, operator and HUD.")
        return r, None
    r["left_out"] = manual_items(lo)
    try:
        raw = f.read_bytes(); j = json.loads(raw.decode("utf-8-sig")); picks = j["values"]["picks"]
        if not isinstance(picks, str) or "bwhero=" not in picks: raise ValueError("no picks in it yet")
    except (OSError, ValueError, KeyError, TypeError) as e:
        r["problems"].append("BO7's saved picks can not be read (%s). Start BO7 once with the Blackwing menu on, then close it." % e); return r, None
    try:
        op = str((lo.get("operator") or {}).get("id", "")).strip()
        if op:
            n = re.match(r"\d+", op)
            if not n: r["problems"].append("Operator \"%s\" is not in BO7 yet. Pick another one." % op)
            else:
                new, name = with_operator(kronos, picks, int(n[0])); want = _plain(op[n.end():])
                if want and want != _plain(name): r["problems"].append("Number %s is %s in BO7, not%s. Pick the operator again." % (n[0], name, op[n.end():]))
                else: picks = new; r["says"].append("Operator: " + name)
        have, sent, missing = guns(kronos), None, []
        for what, slot in SLOTS:
            key = str((lo.get(what) or {}).get("id", "")).strip(); label = what.split("_")[0]
            if not key: continue
            if key not in have: missing.append("%s gun %s: it is not on BO7's class page yet, so it can not be sent." % (label.capitalize(), key))
            elif sent: r["left_out"].append("%s gun %s: BO7 takes one custom gun, it gets the %s." % (label, have[key], sent))
            else: picks = with_gun(picks, key, slot); sent = have[key]; r["says"].append("%s gun: %s" % (label.capitalize(), sent))
        r["left_out" if r["says"] else "problems"] += missing                 # a gun BO7 does not have never holds up the operator
    except (OSError, ValueError, ImportError) as e: r["problems"].append(str(e))
    if not r["says"] and not r["problems"]: r["problems"].append("This class has no operator and no gun in it.")
    if r["problems"]: return r, None
    j["values"]["picks"] = picks; r["ok"] = True
    return r, json.dumps(j, indent=4, ensure_ascii=False).encode("utf-8")


def _closed():
    n = P.any_running("cod25")
    return None if n is False else "Close BO7 first." if n else "It can not be told if BO7 is closed, so nothing was changed."


def _put(f, data):
    t = f.with_name(f.name + ".bw_tmp"); t.write_bytes(data)
    if t.read_bytes() != data: t.unlink(); raise OSError("not the same after writing")
    os.replace(t, f)


def _keep(base): return Path(base) / "backups/class_to_game"


def load(base, name):
    """a saved class by name, or a class that is already open (a dict)"""
    if isinstance(name, dict): return name
    p = M.presets_dir(base) / (name + ".json")
    if name not in M.list_presets(base): raise ValueError("No saved class called \"%s\"." % name)
    return json.loads(_text(p))


def check(base, name, kronos=KRONOS):
    try: return plan(load(base, name), kronos)[0]
    except (OSError, ValueError) as e: return {"ok": False, "says": [], "left_out": [], "problems": [str(e)]}


def send(base, name, kronos=KRONOS, closed=_closed):
    try: r, new = plan(load(base, name), kronos)
    except (OSError, ValueError) as e: return {"ok": False, "says": [], "left_out": [], "problems": [str(e)]}
    if not r["ok"]: return r
    f = Path(kronos) / "bo6/picks.json"; stop = closed()
    if stop: r["ok"] = False; r["problems"].append(stop); return r
    try:
        old = f.read_bytes()
        if old == new:                                       # 12-27: a second Send wrote the same picks and its backup made Undo bring back nothing
            r["says"].append("BO7 already has these picks. Nothing was written, so Undo Send still brings back the ones before."); return r
        d = _keep(base); d.mkdir(parents=True, exist_ok=True); k = d / (time.strftime("%Y%m%d_%H%M%S_") + str(time.time_ns() % 10**9).zfill(9) + ".json")
        k.write_bytes(old)
        if k.read_bytes() != old: raise OSError("the backup is not the same")
        _put(f, new); (d / "last.txt").write_text("%s %s" % (k.name, _sha(new)), encoding="utf-8")
    except OSError as e: r["ok"] = False; r["problems"].append("Not sent: %s" % e); return r
    r["says"].append("Sent. BO7 uses it at its next start."); return r


def can_undo(base, kronos=KRONOS):
    """would undo() find the picks as Send left them? (BO7 open or not is asked by undo itself)"""
    try:
        k, h = (_keep(base) / "last.txt").read_text(encoding="utf-8").split()
        return (_keep(base) / k).is_file() and _sha((Path(kronos) / "bo6/picks.json").read_bytes()) == h
    except (OSError, ValueError): return False


def undo(base, kronos=KRONOS, closed=_closed):
    r = {"ok": False, "says": [], "left_out": [], "problems": []}; d = _keep(base); f = Path(kronos) / "bo6/picks.json"; stop = closed()
    try:
        if stop: raise ValueError(stop)
        if not (d / "last.txt").is_file(): raise ValueError("Nothing to undo.")
        k, h = (d / "last.txt").read_text(encoding="utf-8").split()
        if _sha(f.read_bytes()) != h: raise ValueError("The picks were changed again after that Send, so they were left alone.")
        _put(f, (d / k).read_bytes()); (d / "last.txt").unlink(); r["ok"] = True; r["says"].append("Your old picks are back.")
    except (OSError, ValueError) as e: r["problems"].append(str(e))
    return r


if __name__ == "__main__":
    a = sys.argv[1:]; base = Path(__file__).resolve().parents[1]
    if a[:1] == ["undo"] and len(a) == 1: r = undo(base)
    elif len(a) == 2 and a[0] in ("check", "send"): r = {"check": check, "send": send}[a[0]](base, a[1])
    else: print(__doc__); sys.exit(2)
    for k in ("says", "left_out", "problems"):
        for x in r[k]: print({"says": "  ", "left_out": "- ", "problems": "! "}[k] + x)
    sys.exit(not r["ok"])
