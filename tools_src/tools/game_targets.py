r"""game_targets.py - the ONE list of Call of Duty targets every Blackwing maker's Target switch uses (12-01,
claude-cod-coverage). Data: data\game_targets.json (targets + capabilities + what each tool supports per target).

    import game_targets as GT
    GT.labels_for("text_maker")          -> ("BO7", "BO3", "WaW", "BO1", "CoD4", "CoD2")   (done / partial only)
    GT.initial_target("text_maker")      -> the Target the Studio asked for (env BW_TARGET or --target X), else "BO7"
    GT.key_of("WaW") -> "waw" ; GT.label_of("iw4x") -> "MW2"
    GT.export("text_maker", "WaW", log)  -> runs that tool's backend for a non-BO7 / non-BO3 target
    GT.status(game)                      -> {"installed": bool, "where": path, "tools": bool, "label": "UNVERIFIED ..."}

Only games with legitimate offline / private-server modding are listed. GT.key_of() refuses every game in 'blocked'
(online anti-cheat: BO4, Cold War, Vanguard, MW2019+, BO6, BO7 online). Read-only checks; nothing is launched.
"""
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
if HERE not in sys.path:
    sys.path.insert(0, HERE)


def default_data_path():
    """Find the target catalog from source or a PyInstaller one-file bundle.

    Helpers and data are unpacked under ``sys._MEIPASS``.  A bundled helper's
    ``__file__`` can be one level below that root, so walking above ``HERE``
    may incorrectly resolve ``%TEMP%/data`` instead of the bundled catalog.
    """
    bundle_root = getattr(sys, "_MEIPASS", None)
    if bundle_root:
        bundled = os.path.join(bundle_root, "data", "game_targets.json")
        if os.path.isfile(bundled):
            return bundled
    return os.path.join(REPO, "data", "game_targets.json")


DATA = default_data_path()
ORDER = ("bo7", "bo3", "waw", "bo1", "bo2", "iw4x", "iw5", "cod4", "cod2")
USABLE = ("done", "partial")
_cache = {}


def load(path=DATA):
    st = os.path.getmtime(path) if os.path.exists(path) else 0
    if _cache.get("k") != (path, st):
        with open(path, encoding="utf-8-sig") as fh:
            _cache["d"] = json.load(fh)
        _cache["k"] = (path, st)
    return _cache["d"]


def targets():
    return load()["targets"]


def blocked():
    return set(load()["blocked"]["games"])


def label_of(key):
    return targets()[key]["label"]


ALIASES = {"t4": "waw", "worldatwar": "waw", "t5": "bo1", "blackops": "bo1", "blackops1": "bo1", "t7": "bo3",
           "blackops3": "bo3", "t6": "bo2", "plutoniumt6": "bo2", "mw2": "iw4x", "iw4": "iw4x", "mw3": "iw5",
           "plutoniumiw5": "iw5", "iw3": "cod4", "cod4mw": "cod4", "iw2": "cod2", "kronos": "bo7"}
BLOCK_WORDS = {"bo4", "coldwar", "cw", "vanguard", "vg", "mw2019", "mw19", "mw2022", "mwii", "mw2023", "mwiii",
               "mw3_2023", "bo6", "warzone", "bo7online"}


def key_of(name):
    """'WaW' / 'waw' / 'T4' / 'MW2' -> 'waw' / 'iw4x' ... ; ValueError for unknown or blocked games"""
    n = str(name or "").strip().lower().replace(" ", "").replace("-", "")
    if n in BLOCK_WORDS or n in blocked():
        raise ValueError("%r has online anti-cheat: no Blackwing tool writes for it, ever" % name)
    for k, t in targets().items():
        if n == k or n == t["label"].lower():
            return k
    if n in ALIASES:
        return ALIASES[n]
    raise ValueError("unknown game target %r (known: %s)" % (name, ", ".join(t["label"] for t in targets().values())))


def support(tool_id, game):
    """-> 'done' | 'partial' | 'na' | 'gap' | '' (tool not in the table)"""
    row = load()["tools"].get(tool_id) or {}
    return row.get(key_of(game), "")


def backend(tool_id, game):
    row = load()["tools"].get(tool_id) or {}
    return (row.get("_backends") or {}).get(key_of(game), "")


def note(tool_id, game):
    row = load()["tools"].get(tool_id) or {}
    return (row.get("_notes") or {}).get(key_of(game), "")


def keys_for(tool_id, default=("bo7", "bo3")):
    row = load()["tools"].get(tool_id)
    if not row:
        return tuple(default)
    return tuple(k for k in ORDER if row.get(k) in USABLE)


def labels_for(tool_id, only=None):
    """Target combobox values for a maker; only = restrict to these keys (what the window can really run)"""
    ks = keys_for(tool_id)
    if only is not None:
        ks = tuple(k for k in ks if k in only)
    return tuple(label_of(k) for k in ks)


def tools_for(game):
    """[(tool id, status)] the tools that can write for this game (done / partial)"""
    g = key_of(game)
    return [(t, row[g]) for t, row in load()["tools"].items() if row.get(g) in USABLE]


def initial_target(tool_id=None, default="BO7", argv=None):
    """the Target to preselect: --target X on the command line, else env BW_TARGET (set by the Studio's game tabs)"""
    argv = sys.argv if argv is None else argv
    want = None
    for i, a in enumerate(argv):
        if a == "--target" and i + 1 < len(argv):
            want = argv[i + 1]
        elif a.startswith("--target="):
            want = a.split("=", 1)[1]
    want = want or os.environ.get("BW_TARGET")
    if not want:
        return default
    try:
        k = key_of(want)
    except ValueError:
        return default
    if tool_id and load()["tools"].get(tool_id) and k not in keys_for(tool_id):
        return default
    return label_of(k)


# ---------------------------------------------------------------- install status (read only)
STEAM_LIBS = [r"C:\Program Files (x86)\Steam\steamapps\common", r"C:\Program Files\Steam\steamapps\common",
              r"D:\SteamLibrary\steamapps\common", r"E:\SteamLibrary\steamapps\common", r"F:\SteamLibrary\steamapps\common",
              r"D:\Steam\steamapps\common", r"E:\Steam\steamapps\common", r"F:\Steam\steamapps\common"]


def status(game):
    """{'installed', 'where', 'tools', 'verified', 'label'} - os.path checks only"""
    g = key_of(game)
    t = targets()[g]
    inst = t.get("install") or {}
    kind = inst.get("kind")
    where, tools = None, False
    if kind == "kronos":
        for p in inst.get("paths", []):
            if os.path.isdir(p):
                where, tools = p, os.path.isdir(os.path.join(p, "kronos"))
    elif kind == "steam":
        for lib in STEAM_LIBS:
            for d in inst.get("dirs", []):
                root = os.path.join(lib, d)
                if os.path.isdir(root):
                    where = root
                    tools = any(os.path.exists(os.path.join(root, x)) for x in inst.get("tools", []))
                    break
            if where:
                break
    elif kind in ("plutonium", "iw4x"):
        try:
            import t6iw_target as TI
            where, _f = TI.find_install({"t6": "bo2", "iw5": "iw5"}.get(inst.get("storage"), "iw4x"))
            tools = bool(where)
        except Exception:  # noqa: BLE001
            where = None
    verified = bool(where and tools)
    if g == "bo7":
        label = "Kronos found" if where else "Kronos not found"
    elif verified:
        label = "installed, mod tools found (outputs still need an in-game test)"
    elif where:
        label = "installed, mod tools NOT found: outputs UNVERIFIED"
    else:
        label = "not installed: outputs UNVERIFIED"
    return {"game": g, "installed": bool(where), "where": where or "", "tools": tools, "verified": verified, "label": label}


# ---------------------------------------------------------------- one export entry for the makers' Target switches
def export(tool_id, game, log=print, **kw):
    """run the backend for (tool, game) when the game is not BO7 / BO3 (those stay in each maker). -> result dict"""
    g = key_of(game)
    if support(tool_id, g) not in USABLE:
        raise ValueError("%s cannot write for %s (%s)" % (tool_id, label_of(g), support(tool_id, g) or "not listed"))
    if g in ("waw", "bo1"):
        if tool_id == "round_maker":
            import zm_oldcod_gen as ZO
            return ZO.run(g, "all", out=kw.get("out"), count_pct=kw.get("count_pct", 100))
        import oldcod_content_gen as OC
        kind = OC.KIND_OF_TOOL.get(tool_id)
        if kind:
            return OC.export(kind, g, say=log, **kw)
        if tool_id == "menu_maker":
            import menu_maker_core as M
            return M.build(M.load_layout(), "WaW" if g == "waw" else "BO1", log=log)
    if g in ("cod4", "cod2"):
        import iw_classic_gen as IC
        kind = IC.KIND_OF_TOOL.get(tool_id)
        if kind:
            return IC.export(kind, g, say=log, **kw)
    if g == "bo2":
        if tool_id == "round_maker":
            import zm_t6_gen as ZM
            return ZM.run(rounds_key=kw.get("rounds_key", "*"), rounds_dict=kw.get("rounds_dict"), out=kw.get("out"))
        import t6_content_gen as T6C
        kind = T6C.KIND_OF_TOOL.get(tool_id)
        if kind:
            return T6C.export(kind, g, say=log, **kw)
    if g in ("iw4x", "iw5") and tool_id in ("perk_maker", "round_maker", "weapon_maker", "box_maker"):
        import iw_mods_gen as IWM
        return IWM.run(g, **kw)
    if g == "bo3" and tool_id == "fx_lighting_maker":
        import fx_lighting_bo3_export as FX3
        return FX3.export(say=log, **kw)
    raise ValueError("no backend wired for %s / %s here: use the tool's own button (%s)"
                     % (tool_id, label_of(g), backend(tool_id, g) or "-"))


def is_other(target):
    """True for a Target the maker itself does not handle (anything but BO7 / BO3)"""
    return str(target or "BO7").upper() not in ("BO7", "BO3")


def gui_export(root, tool_id, target, log=None, app="Blackwing", **kw):
    """for a maker window: run export(tool_id, target) in a thread, then (on the Tk thread) log the lines and show
    where the files went. log = the window's own log function (called on the Tk thread only)."""
    import threading
    import queue
    from tkinter import messagebox
    q = queue.Queue()

    def work():
        lines = []
        try:
            r = export(tool_id, target, log=lines.append, **kw)
            q.put((r, None, lines))
        except Exception as e:  # noqa: BLE001
            q.put((None, "%s: %s" % (type(e).__name__, e), lines))

    def poll():
        try:
            r, err, lines = q.get_nowait()
        except queue.Empty:
            root.after(150, poll)
            return
        for ln in lines:
            if log:
                log(ln)
        if err:
            if log:
                log("ERROR %s export: %s" % (target, err))
            messagebox.showerror(app, "%s export failed:\n%s" % (target, err))
            return
        r = r if isinstance(r, dict) else {}
        out = r.get("out") or (r.get("files") or [""])[0]
        notes = len(r.get("cant_map") or [])
        msg = "%s files written to\n%s\n\n%s\nREADME.txt says how to install them.%s" % (
            target, out, (r or {}).get("verified", "UNVERIFIED (game not installed)"),
            ("\n%d notes in cant_map.txt." % notes) if notes else "")
        if log:
            log("%s export -> %s" % (target, out))
        messagebox.showinfo(app, msg)
    threading.Thread(target=work, daemon=True).start()
    root.after(150, poll)


def main(argv=None):
    import argparse
    ap = argparse.ArgumentParser(description="Blackwing game targets")
    ap.add_argument("cmd", choices=("list", "status", "tools", "export"))
    ap.add_argument("game", nargs="?")
    ap.add_argument("tool", nargs="?")
    a = ap.parse_args(argv)
    if a.cmd == "list":
        for k in ORDER:
            print("%-5s %-5s %s" % (k, label_of(k), targets()[k]["title"]))
    elif a.cmd == "status":
        for k in ([key_of(a.game)] if a.game else ORDER):
            s = status(k)
            print("%-5s %s %s" % (label_of(k), s["label"], s["where"]))
    elif a.cmd == "tools":
        for t, s in tools_for(a.game):
            print("%-20s %s" % (t, s))
    elif a.cmd == "export":
        r = export(a.tool, a.game)
        print(json.dumps({k: v for k, v in (r or {}).items() if isinstance(v, (str, int, float))}, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
