"""class_page_core.py - our guns in BO7's OWN class page (CUSTOM LOADOUT > weapon tabs: SMG, shotgun ... WONDER WEAPON), for Zombies.

  py -3.12 class_page_core.py list                  which gun is in which tab
  py -3.12 class_page_core.py move mp40 ar          put a gun in another tab (none = not shown)
  py -3.12 class_page_core.py make [--out folder]   write the mod folder (Lua + pictures), installs nothing
  py -3.12 class_page_core.py install | remove      into / out of BO7's mods (only while BO7 is closed; the old folder is backed up)
  py -3.12 class_page_core.py status

The guns are the original BO3 guns of bo3_weapon_pack.py, their pictures come from bo3_gun_icons.py. A tab choice is kept in data\\class_page.json.
The page only shows and saves the pick. The gun itself comes from the gun packs + zm_blackwing_bo3guns.gsc (see `install --guns`).
"""
import argparse, json, os, shutil, subprocess, sys, time
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import bo3_weapon_pack as P

MOD = "bw_class_guns"
GUNMOD = "bw_class_guns_start"
HUD = "D:/zm_bo7_staging/mods/bw_guns_hud"                                          # name, ammo and picture of the BO3 gun in BO7's own corner
ICONS = "E:/zm_bo7_custom_ff/_gun_icons2"
FF = "E:/zm_bo7_custom_ff"
MODS = "C:/BO7 Kronos/cod25/kronos/mods"
BACKUPS = "D:/zm_bo7_work/backups"
DATA = os.path.join(os.path.dirname(HERE), "data", "class_page.json")
CATS = [("own", "BLACKWING WEAPONS"), ("wonder", "WONDER WEAPONS"), ("smg", "SUBMACHINE GUNS"), ("ar", "ASSAULT RIFLES"), ("shotgun", "SHOTGUNS"), ("lmg", "LIGHT MACHINE GUNS"), ("dmr", "MARKSMAN RIFLES"),
        ("sniper", "SNIPER RIFLES"), ("pistol", "PISTOLS"), ("launcher", "LAUNCHERS"), ("melee", "MELEE")]
START = {
    "wonder": "raygun raygun2 raygun3 thundergun dg2 shrinkray mirg idg wavegun bow_base bow_storm bow_demon bow_rune bow_wolf staff arm reaper flamer zodsword",
    "smg": "thompson mp40 kuda vmp weevil vesper pharo razorback ppsh sten ak74u mp400 msmc nailgun quad",
    "ar": "stg44 kn44 icr1 hvk30 m8a7 manowar xr2 galil an94 famas m16 peacekeeper pulse",
    "shotgun": "krm262 brecci haymaker argus olympia banshii",
    "lmg": "mg08 brm dingo gorgon dredge rpk infinite",
    "dmr": "m14 garand sheiva",
    "sniper": "drakon svg100 locus xpr50 quickscope mosin",
    "pistol": "mc96 revolver38 m1911 mr6 rk5 lcar9 rift marshal",
    "launcher": "crossbow xm53 blackcell chinalake warmachine",
    "melee": "bowie spartan_bat katana sword axe"}
KIND = {"a": "Fully automatic", "s": "One shot per pull", "r": "Shots that explode where they hit", "t": "A blast of air that throws back everything in front of you",
        "w": "Lightning that jumps from zombie to zombie", "f": "A stream of fire", "m": "Close combat"}


def all_guns():
    return {k: g for pack in P.PACKS.values() for k, g in pack.items()}


def cats(data=None):
    """gun -> tab: the start list, then the owner's own choices"""
    m = {k: c for c, l in START.items() for k in l.split()}
    try:
        with open(data or DATA, encoding="utf-8") as f:
            m.update(json.load(f).get("tabs", {}))
    except (OSError, ValueError):
        pass
    return m


def move(gun, cat, data=None):
    if gun not in all_guns():
        raise ValueError("no such gun: " + gun)
    if cat != "none" and cat not in dict(CATS):
        raise ValueError("no such tab: %s (%s)" % (cat, " ".join(c for c, _ in CATS)))
    p = data or DATA
    try:
        with open(p, encoding="utf-8") as f:
            j = json.load(f)
    except (OSError, ValueError):
        j = {}
    j.setdefault("tabs", {})[gun] = cat
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "w", encoding="utf-8") as f:
        json.dump(j, f, indent=1)


def about(g):
    _src, _name, kind, rate, mag, res = g[:6]
    if kind == "m":
        return KIND[kind] + ". Original Black Ops 3 model."
    return "%s. Magazine %d, spare shots %d, %d shots a minute. Original Black Ops 3 model." % (KIND[kind], mag, res, rate)


def rows(data=None, icons=None, built=None):
    """[(gun, tab, name, text)] in page order. built = only these (guns whose model is really in a pack)"""
    m, g, order = cats(data), all_guns(), {c: i for i, (c, _) in enumerate(CATS)}
    first = {k: i for i, k in enumerate(k for l in START.values() for k in l.split())}
    out = [(k, m[k], g[k][1], about(g[k])) for k in g if m.get(k) in order and (built is None or k in built)
           and (icons is None or os.path.isfile(os.path.join(icons, "bw_gi_%s.png" % k)))]
    return sorted(out, key=lambda r: (order[r[1]], first.get(r[0], 999)))


def lq(s):
    return '"%s"' % str(s).replace("\\", "\\\\").replace('"', '\\"').replace("\n", " ")


def lua(rs):
    with open(os.path.join(HERE, "class_page_template.lua"), encoding="utf-8") as f:
        t = f.read()
    for mark in ("--GUNS", "--TITLE", "--CODES"):
        assert t.count(mark) == 1, mark
    t = t.replace("--GUNS", "\n" + "\n".join("    { %s }," % ", ".join(lq(x) for x in r) for r in rs))
    import bw_class_pick_codes as PC                                                   # CLASSPICK-395 (Claude 10): gun -> code for the host
    t = t.replace("--CODES", "\n" + PC.lua_rows(PC.load()))
    t = t.replace("--TITLE", "\n" + "\n".join("    %s = %s," % (c, lq(n if c == "own" else "BLACK OPS 3 " + n)) for c, n in CATS))
    check(t)
    return t


def check(t):
    """Lua syntax (same language version as the game: LuaJIT)"""
    try:
        from lupa.luajit21 import LuaRuntime
    except ImportError:
        return False
    r = LuaRuntime()
    ok = r.eval("function(s) local f, e = loadstring(s) return f and 'ok' or e end")(t)
    if ok != "ok":
        raise ValueError("Lua: %s" % ok)
    return True


def make(out, icons=ICONS, ff=FF, data=None):
    """the mod folder <out>/bw_class_guns"""
    rs = rows(data, icons, set(P.facts_of(ff)))
    if not rs:
        raise ValueError("no guns: make the packs (bo3_weapon_pack.py) and the pictures (bo3_gun_icons.py) first")
    d = os.path.join(out, MOD)
    if os.path.isdir(d):
        shutil.rmtree(d)
    os.makedirs(d + "/lua")
    os.makedirs(d + "/images")
    with open(d + "/lua/bw_class_guns_post.lua", "w", encoding="utf-8", newline="\n") as f:
        f.write(lua(rs))
    for r in rs:
        shutil.copy2(os.path.join(icons, "bw_gi_%s.png" % r[0]), d + "/images")
    with open(d + "/mod.json", "w", encoding="utf-8") as f:
        json.dump({"name": "Blackwing class page", "author": "Blackwing", "version": "1", "type": "ui",
                   "description": "%d original BO3 guns in BO7's own class page (Zombies). Made by the Class Page Maker." % len(rs)}, f, indent=1)
    return d, rs


def make_script(out, ff=FF):
    """the mod folder <out>/bw_class_guns_start: the script that gives the picked gun"""
    d = os.path.join(out, GUNMOD)
    if os.path.isdir(d):
        shutil.rmtree(d)
    os.makedirs(d + "/scripts")
    p, n = P.script(ff, d + "/scripts")
    with open(d + "/mod.json", "w", encoding="utf-8") as f:
        json.dump({"name": "Blackwing BO3 guns script", "author": "Blackwing", "version": "1", "type": "script",
                   "description": "Gives the original BO3 gun picked in the class page (%d guns). Needs the bw_guns_ packs." % n}, f, indent=1)
    return d


def bo7_running():
    r = subprocess.run(["tasklist", "/FI", "IMAGENAME eq cod25-cod.exe"], capture_output=True, text=True, creationflags=0x08000000)
    return "cod25-cod.exe" in r.stdout


def same_tree(a, b):
    def files(d):
        return {os.path.relpath(os.path.join(p, f), d): (os.path.getsize(os.path.join(p, f)), int(os.path.getmtime(os.path.join(p, f)))) for p, _s, fs in os.walk(d) for f in fs}
    return os.path.isdir(a) and os.path.isdir(b) and files(a) == files(b)


def put(src, mods=MODS, backups=BACKUPS):
    """one mod folder into BO7's mods; the folder that was there goes to the backups first"""
    if bo7_running():
        raise RuntimeError("BO7 is running. Close it first.")
    to, n = os.path.join(mods, os.path.basename(src.rstrip("/\\"))), None
    import bw_zone_gate as ZG                                                    # ZONE-NAME-GATE-301 (a RuntimeError)
    ZG.require_dir(src, os.path.basename(to))
    if same_tree(src, to):
        return to, None                                                          # already in: no copy and no backup of hundreds of MB
    if os.path.isdir(to):
        n = os.path.join(backups, "class_page_" + time.strftime("%Y%m%d_%H%M%S"), os.path.basename(to))
        shutil.copytree(to, n)
        shutil.rmtree(to)
    shutil.copytree(src, to)
    return to, n


def install(guns=False, mods=MODS, ff=FF, icons=ICONS, backups=BACKUPS):
    work = os.path.join(ff, "_class_page")
    d, rs = make(work, icons, ff)
    done = [put(d, mods, backups)]
    if guns:
        done.append(put(make_script(work, ff), mods, backups))
        done += [put(os.path.join(ff, p), mods, backups) for p in sorted(os.listdir(ff)) if p.startswith("bw_guns_") and os.path.isfile(os.path.join(ff, p, "mod.ff"))]
        if os.path.isdir(HUD) and ff == FF:
            done.append(put(HUD, mods, backups))
        snd = os.path.join(ff, "_gun_sounds", "bw_guns")                           # the original sounds (bo3_gun_sounds.py), Kronos plays them by file name
        if os.path.isdir(snd):
            import bo3_sound_names as N                                               # BO7 plays only names it has: every file goes in under a borrowed name
            src = {n[6:-4]: os.path.join(snd, n) for n in os.listdir(snd) if n.startswith("bw_gs_") and n.endswith(".ogg")}
            to = os.path.join(work, "sounds", "bw_guns")
            N.files("guns", {k: src[k] for k in sorted(src, key=N.order)}, to)
            done.append(put(to, os.path.join(os.path.dirname(mods), "Assets", "Audio"), backups))
    return done, rs


def remove(mods=MODS, backups=BACKUPS):
    if bo7_running():
        raise RuntimeError("BO7 is running. Close it first.")
    out, b = [], os.path.join(backups, "class_page_removed_" + time.strftime("%Y%m%d_%H%M%S"))
    for n in (MOD, GUNMOD, os.path.basename(HUD)):
        if os.path.isdir(os.path.join(mods, n)):
            os.makedirs(b, exist_ok=True)
            shutil.move(os.path.join(mods, n), os.path.join(b, n))
            out.append(n)
    return out


def status(mods=MODS):
    return {n: os.path.isdir(os.path.join(mods, n)) for n in (MOD, GUNMOD, "bw_guns_wonder", "bw_guns_rifles", "bw_guns_smgs", "bw_guns_heavy", "stock_mod_zones")}


def main(a=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cmd", choices=["list", "move", "make", "install", "remove", "status"])
    ap.add_argument("what", nargs="*")
    ap.add_argument("--out", default=FF + "/_class_page")
    ap.add_argument("--guns", action="store_true", help="install: also the gun packs and the script that gives the gun")
    o = ap.parse_args(a)
    if o.cmd == "list":
        for r in rows():
            print("%-9s %-12s %s" % (r[1], r[0], r[2]))
    elif o.cmd == "move":
        move(*o.what[:2])
        print("ok")
    elif o.cmd == "make":
        d, rs = make(o.out)
        print("%d guns in %s" % (len(rs), d))
    elif o.cmd == "install":
        done, rs = install(o.guns)
        print("%d guns, installed: %s" % (len(rs), done))
    elif o.cmd == "remove":
        print(remove())
    else:
        print(status())


if __name__ == "__main__":
    main()
