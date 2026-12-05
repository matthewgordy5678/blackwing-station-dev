r"""gsc_port_core.py - BO7 script link checker + BO3 -> BO7 script translator (12-02).

WHY: one call to a function BO7 does not have makes BO7 refuse the whole script ("unresolved imports" / link -1).
The compiler does not notice that. And every ported BO3 script had to be rewritten by hand.

WHERE THE KNOWLEDGE COMES FROM: BO7's own server scripts, exported offline by GrayWolf from the owner's game files and
decompiled by acts. Every engine function those scripts call, and how many arguments they pass, is proof it exists.
Names are compared as the game's own hashes (the compiler makes them), so functions whose real name nobody knows count.

    build-db   <hashed folder>      make data\gsc_port\bo7_api.json   (folder with one sub folder per zone)
    check      <file.gsc|.gscc>     will BO7 link it? lists every call BO7 does not know, or with odd argument counts
    translate  <bo3 file> --out D   BO3 .gsc -> BO7 draft + report; what cannot be translated becomes a marked stub

HONEST LIMITS: "known" means a stock BO7 script calls it. An engine function no stock script uses is reported as not
proven, not as missing. Translating makes a script that compiles and links. It does NOT prove it behaves the same.
"""
import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
import bw_paths  # noqa: E402
import gsc_names  # noqa: E402

KEYWORDS = {"if", "while", "for", "foreach", "switch", "return", "wait", "function", "case", "else", "do", "in", "thread",
            "childthread", "waittill", "notify", "endon", "waittillmatch", "isdefined", "waittillframeend", "new", "class",
            "autoexec", "private", "constructor", "destructor", "waitrealtime", "break", "continue", "default", "const",
            "var", "profilestart", "profilestop", "prof_begin", "prof_end", "vectorscale", "assert", "assertmsg",
            "self", "level", "game", "undefined", "true", "false", "anim", "world", "breakpoint"}
TOKEN = re.compile(r"""//[^\n]*|/\*.*?\*/|/\#|\#/|[\#&@]?"(?:\\.|[^"\\\n])*"|'(?:\\.|[^'\\\n])*'|\#[A-Za-z_]+"""
                   r"""|0[xX][0-9a-fA-F]+|(?:\d+\.\d*|\.\d+|\d+)(?:[eE][+-]?\d+)?f?|[A-Za-z_][A-Za-z_0-9]*|::|->|\+\+|--|&&|\|\||<<=?|>>=?"""
                   r"""|===|!==|[-+*/%&|^=!<>]=|\.\.\.|\s+|.""", re.S)


def db_path():
    return os.path.join(bw_paths.workbench(), "data", "gsc_port", "bo7_api.json")


def load_db(path=None):
    with open(path or db_path(), encoding="utf-8") as fh:
        return json.load(fh)


def lex(text):
    return TOKEN.findall(text)


def code_tokens(text):
    return [t for t in lex(text) if not t.isspace() and not t.startswith(("//", "/*")) and t not in ("/#", "#/")]


def call_args(t, i):
    """t[i] is '(' -> (number of arguments, index of the matching ')')"""
    depth, n, some = 0, 1, False
    for j in range(i, len(t)):
        if t[j] in ("(", "[", "{"):
            depth += 1
        elif t[j] in (")", "]", "}"):
            depth -= 1
            if not depth:
                return (n if some else 0), j
        elif t[j] == "," and depth == 1:
            n += 1
        if depth and j > i:
            some = True
    return (n if some else 0), len(t) - 1


def parse(text):
    """{ns, using, defs: {name: (required, all)}, calls: [(ns or '', name, argc)], refs: [(ns, name)]} - all lower case"""
    t = code_tokens(text)
    out = {"ns": "", "using": [], "defs": {}, "calls": [], "refs": []}
    out["using"] = [u.lower().replace("/", "\\") for u in re.findall(r"^\s*#using\s+([\w\\/]+)\s*;", text, re.M)]
    i = 0
    while i < len(t):
        x = t[i]
        if x == "#namespace" and i + 1 < len(t):
            out["ns"] = t[i + 1].lower()
            i += 2
            continue
        if x == "function":
            j = i + 1
            while j < len(t) and t[j] in ("autoexec", "private"):
                j += 1
            if j + 1 < len(t) and t[j + 1] == "(":
                n, e = call_args(t, j + 1)
                req = n - sum(1 for k in range(j + 2, e) if t[k] == "=")
                out["defs"][t[j].lower()] = (req, 99 if "..." in t[j + 1:e] else n)
                i = e + 1
                continue
        if re.match(r"[A-Za-z_]", x) and i + 1 < len(t):
            ns = t[i - 2].lower() if i >= 2 and t[i - 1] == "::" and re.match(r"[A-Za-z_]", t[i - 2]) else ""
            before = t[i - 3] if ns and i >= 3 else t[i - 1] if i else ""
            if t[i + 1] == "(" and x.lower() not in KEYWORDS and before not in (".", "->", "function"):
                out["calls"].append((ns, x.lower(), call_args(t, i + 1)[0]))
            elif t[i + 1] not in ("::", "(") and before == "&" and (ns or (i >= 2 and t[i - 2] in
                                                                         ("(", ",", "=", "return", "[", "&&", "||", "?", ":"))):
                out["refs"].append((ns, x.lower()))
        i += 1
    return out


def call_forms(text):
    """{engine call: "m" (on something: self foo()), "f" (alone: foo()) or "fm"}. After a ")" it can not be told, so it is left out.
    12-03: findpath exists in BO7 only as "entity findpath()", alone the game refuses the whole script."""
    t, out = code_tokens(text), {}
    for i in range(1, len(t) - 1):
        x = t[i]
        if t[i + 1] != "(" or not re.match(r"[A-Za-z_]", x) or x.lower() in KEYWORDS:
            continue
        b = t[i - 1].lower()
        if b == "thread" and i > 1:
            b = t[i - 2].lower()
        if b in ("::", ".", "->", "function", "autoexec", "private", ")"):
            continue
        if b == "]" or b in ("self", "level", "game", "world") or (re.match(r"[a-z_]", b) and b not in KEYWORDS):
            f = "m"
        else:
            f = "f"
        out[x.lower()] = "".join(sorted(set(out.get(x.lower(), "") + f)))
    return out


def forms_path():
    return os.path.join(os.path.dirname(db_path()), "bo7_forms.json")


def build_forms(folder, out=None):
    """how BO7's own scripts use each engine call (alone or on something)"""
    got = {}
    for dp, _d, fs in os.walk(folder):
        for f in fs:
            if f.endswith(".gsc"):
                with open(os.path.join(dp, f), encoding="utf-8", errors="replace") as fh:
                    for n, v in call_forms(fh.read()).items():
                        got[hx(n)] = "".join(sorted(set(got.get(hx(n), "") + v)))
    with open(out or forms_path(), "w", encoding="utf-8") as fh:
        json.dump(got, fh, separators=(",", ":"), sort_keys=True)
    return got


def load_forms(path=None):
    try:
        with open(path or forms_path(), encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return {}


# ------------------------------------------------------------------ acts (compiler)
def run_acts(args, timeout=600):
    exe = bw_paths.acts()
    if not exe:
        raise RuntimeError("acts.exe was not found (set it in Settings > Paths)")
    try:
        r = subprocess.run([exe] + args, capture_output=True, cwd=os.path.dirname(exe), timeout=timeout,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except subprocess.TimeoutExpired:
        return 1, "the compiler took too long"
    return r.returncode, (r.stdout + r.stderr).decode("utf-8", "replace")


def compile_gsc(path, work):
    """(gscc path or None, message)"""
    base = os.path.join(work, "c_" + re.sub(r"\W", "_", os.path.splitext(os.path.basename(path))[0]))
    code, out = run_acts(["-t", "gscc", "-g", "bo7", "-p", "bo7", "--name", "custom_scripts/%s.gsc" %
                          os.path.splitext(os.path.basename(path))[0], "-o", base, os.path.abspath(path)])
    return (base + ".gscc", "") if code == 0 and os.path.isfile(base + ".gscc") else (None, out.strip()[-900:])


def decompile_hashed(gscc, work, tag="d"):
    d = os.path.join(work, "dec_" + tag)
    shutil.rmtree(d, ignore_errors=True)
    run_acts(["-t", "-N", "-I", "gscd", "-g", "-o", d, gscc])
    out = []
    for dp, _d, fs in os.walk(d):
        for f in fs:
            if f.endswith(".gsc"):
                with open(os.path.join(dp, f), encoding="utf-8", errors="replace") as fh:
                    out.append(fh.read())
    if not out:
        raise RuntimeError("the compiled script could not be read back")
    return "\n".join(out)


def hash_names(names, work):
    return gsc_names.functions(sys.modules[__name__], names, work)


def hash_spaces(names, work):
    return gsc_names.spaces(sys.modules[__name__], names, work)


def hx(name):
    m = re.fullmatch(r"function_([0-9a-f]{1,16})", name)
    return m.group(1).zfill(16) if m else name


def nx(name):
    return name[10:] if name.startswith("namespace_") else name


# ------------------------------------------------------------------ database
def build_db(folder, names_from=(), out=None):
    files = []
    for zone in sorted(os.listdir(folder)):
        for dp, _d, fs in os.walk(os.path.join(folder, zone)):
            for f in fs:
                if f.endswith(".gsc"):
                    with open(os.path.join(dp, f), encoding="utf-8", errors="replace") as fh:
                        rel = os.path.relpath(os.path.join(dp, f), os.path.join(folder, zone))[:-4]
                        files.append((zone, rel.split(os.sep)[-1] if rel.startswith("hashed") else rel.replace("/", os.sep), parse(fh.read())))
    funcs, builtins = {}, {}
    local = {}
    for zone, f, p in files:
        space = funcs.setdefault(nx(p["ns"]), {})
        for n, (req, allp) in p["defs"].items():
            e = space.setdefault(hx(n), {"p": [req, allp], "z": [], "f": f})
            e["p"] = [min(e["p"][0], req), max(e["p"][1], allp)]
            if zone not in e["z"]:
                e["z"].append(zone)
        local.setdefault((zone, p["ns"]), set()).update(p["defs"])
    for zone, f, p in files:
        own = set(p["defs"]) | local.get((zone, p["ns"]), set())
        for ns, n, c in p["calls"]:
            if not ns and n not in own:
                b = builtins.setdefault(hx(n), [c, c, 0])
                b[0], b[1], b[2] = min(b[0], c), max(b[1], c), b[2] + 1
    db = {"version": 1, "scripts": len({f for _z, f, _p in files}), "zones": sorted({z for z, _f, _p in files}),
          "builtins": builtins, "functions": funcs, "names": {}, "spaces": {}}
    with tempfile.TemporaryDirectory() as w:
        names, spaces = set(), set()
        for root in names_from:
            for dp, _d, fs in os.walk(root):
                for f in fs:
                    if f.endswith((".gsc", ".csc", ".gsh", ".htm")):
                        with open(os.path.join(dp, f), encoding="utf-8", errors="replace") as fh:
                            txt = fh.read()
                        names |= set(re.findall(r"\b([A-Za-z_]\w{2,60})\s*\(", txt))
                        spaces |= set(re.findall(r"\b([A-Za-z_]\w{1,60})::", txt))
                        spaces |= set(re.findall(r"#namespace (\w+);", txt))
        names = {n for n in names if not re.match(r"(function|namespace|script)_[0-9a-f]{6,}", n)}
        spaces = {n for n in spaces if not n.startswith("namespace_")} - KEYWORDS
        if names:
            have = set(builtins) | {h for s in funcs.values() for h in s}
            db["names"] = {h: n for n, h in hash_names(names, w).items() if h in have}
            db["spaces"] = {h: n for n, h in hash_spaces(spaces, w).items() if h in funcs}
    out = out or db_path()
    os.makedirs(os.path.dirname(out), exist_ok=True)
    with open(out + ".tmp", "w", encoding="utf-8") as fh:
        json.dump(db, fh, separators=(",", ":"), sort_keys=True)
    os.replace(out + ".tmp", out)
    return db


# ------------------------------------------------------------------ what the real game did (Kronos writes it to its log)
def seen_path():
    return os.path.join(bw_paths.workbench(), "data", "gsc_port", "bo7_seen.json")


def load_seen(path=None):
    try:
        with open(path or seen_path(), encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return {"fn_ok": {}, "bi_ok": {}, "fn_no": {}, "bi_no": {}}


def game_log():
    return os.path.join(bw_paths.cod25(), "poi_reg.log")


def read_game_log(path=None):
    """{script: {"ok": n, "refused": n, "why": [..]}} - one line per script per match, as the game's script loader saw it"""
    out = {}
    with open(path or game_log(), encoding="utf-8", errors="replace") as fh:
        for ln in fh:
            m = re.search(r"gsc: link (\S+?)\.gscc? -> (-?\d+)", ln)
            if m:
                e = out.setdefault(m[1].lower(), {"ok": 0, "refused": 0, "why": []})
                e["ok" if m[2] == "0" else "refused"] += 1
                continue
            m = re.search(r"gsc: (\S+?)\.gscc? (not linked|unknown builtin|unresolved import|include)\b(.*)", ln)
            if m:
                e = out.setdefault(m[1].lower(), {"ok": 0, "refused": 0, "why": []})
                if m[2] == "not linked":
                    e["refused"] += 1
                elif (m[2] + m[3]).strip() not in e["why"]:
                    e["why"].append((m[2] + m[3]).strip())
    return out


def learn(log=None, folders=None, out=None):
    """Scripts the game linked prove every call in them. Calls the game complained about are proven wrong."""
    log = log or game_log()
    got, seen, when = read_game_log(log), load_seen(out), os.path.getmtime(log)
    kronos = bw_paths.kronos()
    files = {}
    for root in folders or (os.path.join(kronos, "mods"), os.path.join(kronos, "custom_scripts")):
        for dp, _d, fs in os.walk(root):
            if "gsc_src" in dp or "backup" in dp.lower():
                continue
            for f in fs:
                if f.endswith((".gsc", ".gscc")):
                    b = f.rsplit(".", 1)[0].lower()
                    if b not in files or f.endswith(".gscc"):
                        files[b] = os.path.join(dp, f)
    used = 0
    with tempfile.TemporaryDirectory() as w:
        for name, e in sorted(got.items()):
            for y in e["why"]:
                m = re.match(r"unknown builtin ([0-9a-f]+)", y)
                if m:
                    seen["bi_no"][m[1].zfill(16)] = name
                m = re.match(r"unresolved import ([0-9a-f]+) \(ns ([0-9a-f]+)\)", y)
                if m:
                    seen["fn_no"][m[2].zfill(16) + "::" + m[1].zfill(16)] = name
            p = files.get(name)
            if not p or not e["ok"] or e["refused"] or os.path.getmtime(p) > when:
                continue                                        # changed after that match: proves nothing about today's file
            try:
                cc = p if p.endswith(".gscc") else compile_gsc(p, w)[0]
                if not cc:
                    continue
                ps = [parse(x) for x in re.split(r"(?m)^(?=#namespace )", decompile_hashed(cc, w, "l"))]
            except (OSError, RuntimeError):
                continue
            used += 1
            own = {hx(n) for q in ps for n in q["defs"]}
            for q in ps:
                for ns, n in [(a, b) for a, b, _c in q["calls"]] + q["refs"]:
                    if ns:
                        seen["fn_ok"].setdefault(nx(ns).zfill(16) + "::" + hx(n), name)
                    elif hx(n) not in own:
                        seen["bi_ok"].setdefault(hx(n), name)
    for a, b in (("fn_ok", "fn_no"), ("bi_ok", "bi_no")):
        for k in set(seen[a]) & set(seen[b]):                   # it linked somewhere, so it exists (maybe only on some maps)
            del seen[b][k]
    out = out or seen_path()
    with open(out + ".tmp", "w", encoding="utf-8") as fh:
        json.dump(seen, fh, separators=(",", ":"), sort_keys=True)
    os.replace(out + ".tmp", out)
    return {"scripts": used, "log": got, "seen": seen}


# ------------------------------------------------------------------ link check
def map_zones(z):
    """None = there in every zombies match, else the map zones it needs"""
    return None if any(x in ("srv_ingame_zm", "srv_ingame_shared_mp", "srv_ingame", "srv_ingame_base_mp", "global", "global_shared_mp") for x in z) else z


def check(path, db=None, work=None, names=None, siblings=(), seen=None):
    """Will BO7 link this script? {ok, compile, missing: [...], unproven: [...], args: [...], maps: [...], calls}
    siblings = parsed (hashed) scripts of the same mod, their functions count as known."""
    db = db or load_db()
    seen_bo7 = seen if seen is not None else load_seen()
    tmp = None
    if not work:
        tmp = tempfile.TemporaryDirectory()
        work = tmp.name
    try:
        res = {"file": os.path.basename(path), "ok": False, "compile": "", "missing": [], "unproven": [], "args": [],
               "maps": [], "calls": 0}
        cc = path
        src = ""
        if not path.lower().endswith(".gscc"):
            with open(path, encoding="utf-8", errors="replace") as fh:
                src = fh.read()
            cc, msg = compile_gsc(path, work)
            if not cc:
                res["compile"] = msg
                return res
        p = [parse(x) for x in re.split(r"(?m)^(?=#namespace )", decompile_hashed(cc, work, "k"))]
        rev = dict(db["names"])
        back = {}
        sp_back = {}
        if src:
            s = parse(src)
            mine = {n for _ns, n, _c in s["calls"]} | {n for _ns, n in s["refs"]} | set(names or ())
            back = {h: n for n, h in hash_names(mine, work).items()}
            # a group name BO7 knows but the decompiler does not translate (wallbuy): hash the names this script writes
            sp_back = {h.lstrip("0"): n for n, h in hash_spaces({ns for ns, _n, _c in s["calls"] if ns} | {ns for ns, _n in s["refs"] if ns}, work).items()}
        rev.update(back)
        own = {}
        for q in list(p) + list(siblings):
            own.setdefault(nx(q["ns"]), {}).update({hx(n): v for n, v in q["defs"].items()})
        alldefs = {n for s in own.values() for n in s}
        seen = {}
        need = None
        for q in p:
            for ns, n, c in q["calls"] + [(a, b, None) for a, b in q["refs"]]:
                k = (nx(ns), hx(n), c)
                seen[k] = seen.get(k, 0) + 1
        for (ns, h, c), n in sorted(seen.items(), key=str):
            res["calls"] += n
            shown = (db["spaces"].get(ns, ns) + "::" if ns else "") + rev.get(h, "function_" + h)
            row = {"call": shown, "args": c, "times": n}
            if ns:
                if h in own.get(ns, {}):
                    continue
                f = (db["functions"].get(ns) or db["functions"].get(sp_back.get(ns.lstrip("0")), {})).get(h)
                real = ns.zfill(16) + "::" + h
                if real in seen_bo7["fn_no"] and not f:
                    res["missing"].append(dict(row, why="BO7 refused this call in a real match (%s)" % seen_bo7["fn_no"][real]))
                    continue
                if not f and real in seen_bo7["fn_ok"]:
                    continue                                    # proven by a script the game linked
                if not f:
                    res["missing"].append(dict(row, why="BO7 has no script function with this name"))
                    continue
                z = map_zones(f["z"])
                if z:
                    res["maps"].append(dict(row, why="only in " + ", ".join(z), zones=z))
                    need = set(z) if need is None else need & set(z)
                if c is not None and c > f["p"][1]:
                    res["args"].append(dict(row, why="takes at most %d" % f["p"][1]))
            else:
                if h in alldefs:
                    continue
                b = db["builtins"].get(h)
                if h in seen_bo7["bi_no"]:
                    res["missing"].append(dict(row, why="BO7 refused this call in a real match (%s)" % seen_bo7["bi_no"][h]))
                elif not b and h in seen_bo7["bi_ok"]:
                    continue
                elif not b:
                    res["unproven"].append(dict(row, why="no BO7 script uses this engine function"))
                elif c is not None and not b[0] <= c <= b[1]:
                    res["args"].append(dict(row, why="BO7's own scripts pass %s" % (b[0] if b[0] == b[1] else "%d to %d" % (b[0], b[1]))))
        if src:
            fm = load_forms()
            for n, v in sorted(call_forms(src).items()):
                b = fm.get(hx(n), "")
                if n not in s["defs"] and hx(n) in db["builtins"] and b and not set(v) <= set(b):
                    res["missing"].append({"call": n, "args": None, "times": 1, "why": "BO7 only has it as %s" % (
                        "entity %s()" % n if b == "m" else "%s() alone, not on an entity" % n)})
        if src:                                             # a function of ours that is called but is nowhere (bw_rg_hitat, live 12-04): BO7 looks for it in the engine and refuses the file
            plain = re.sub(r'//[^\n]*|/\*.*?\*/|"(?:[^"\\\n]|\\.)*"', ' ', src, flags=re.S)
            own = set(re.findall(r'(?m)^(?:(?:function|autoexec|private)\s+)*(\w+)\s*\([^;{]*\)\s*\{?\s*$', plain))
            for n in sorted(set(re.findall(r'(?<![\w:.&])(bw_\w+)\s*\(', plain)) - own):
                res["missing"].append({"call": n, "args": None, "times": 1, "why": "a function of ours that is not in this script"})
        res["only_on"] = sorted(need) if need is not None else None
        res["ok"] = not res["missing"]
        return res
    finally:
        if tmp:
            tmp.cleanup()


def verdict(r):
    if r["compile"]:
        return "DOES NOT COMPILE"
    if r["missing"]:
        return "BO7 WILL REFUSE IT: %d unknown script function(s)" % len(r["missing"])
    if r.get("only_on") is not None:
        return "LINKS ONLY ON: " + (", ".join(z.replace("srv_", "") for z in r["only_on"]) or "no map (it needs functions from different maps)")
    if r["unproven"]:
        return "NOT SURE: %d engine function(s) no BO7 script uses" % len(r["unproven"])
    return "SHOULD LINK" + (", but %d call(s) have an odd number of arguments" % len(r["args"]) if r["args"] else "")


def report(r):
    o = ["%s: %s" % (r["file"], verdict(r))]
    if r["compile"]:
        o.append(r["compile"])
    for k, title in (("missing", "Not in BO7"), ("unproven", "Not proven"), ("args", "Odd argument count"), ("maps", "Only on some maps")):
        if r[k]:
            o.append("%s:" % title)
            o += ["  %s(%s)  x%d  %s" % (x["call"], "" if x["args"] is None else x["args"], x["times"], x["why"]) for x in r[k][:60]]
    return "\n".join(o)


def main(argv=None):
    ap = argparse.ArgumentParser(description="BO7 script link check and BO3 -> BO7 translation.")
    sp = ap.add_subparsers(dest="cmd", required=True)
    p = sp.add_parser("build-db")
    p.add_argument("folder")
    p.add_argument("--names", action="append", default=[], help="folder with readable scripts to learn names from")
    p = sp.add_parser("check")
    p.add_argument("files", nargs="+")
    p.add_argument("--json", action="store_true")
    sp.add_parser("learn", help="read the last game log: what linked, what BO7 refused")
    p = sp.add_parser("translate")
    p.add_argument("file")
    p.add_argument("--out", required=True)
    p.add_argument("--raw", default=None, help="BO3 share\\raw folder (default: from Settings)")
    a = ap.parse_args(argv)
    try:
        if a.cmd == "build-db":
            db = build_db(a.folder, a.names)
            print("%d scripts, %d engine functions (%d named), %d script functions -> %s" % (
                db["scripts"], len(db["builtins"]), sum(h in db["names"] for h in db["builtins"]),
                sum(len(x) for x in db["functions"].values()), db_path()))
            return 0
        if a.cmd == "check":
            db = load_db()
            rs = [check(f, db) for f in a.files]
            print(json.dumps(rs, indent=1) if a.json else "\n\n".join(report(r) for r in rs))
            return 0 if all(r["ok"] for r in rs) else 1
        if a.cmd == "learn":
            g = learn()
            bad = {k: v for k, v in g["log"].items() if v["refused"]}
            print("learned from %d linked scripts. Known good: %d script functions, %d engine functions. Known bad: %d" % (
                g["scripts"], len(g["seen"]["fn_ok"]), len(g["seen"]["bi_ok"]), len(g["seen"]["fn_no"]) + len(g["seen"]["bi_no"])))
            for k, v in sorted(bad.items()):
                print("  BO7 refused %s (%d of %d matches): %s" % (k, v["refused"], v["refused"] + v["ok"], "; ".join(v["why"]) or "no reason in the log"))
            return 0
        import gsc_translate
        r = gsc_translate.translate_file(a.file, a.out, a.raw)
        print(gsc_translate.report(r))
        return 0 if r["link"]["ok"] else 1
    except (OSError, RuntimeError, ValueError) as e:
        print("ERROR: %s" % e)
        return 2


if __name__ == "__main__":
    sys.exit(main())
