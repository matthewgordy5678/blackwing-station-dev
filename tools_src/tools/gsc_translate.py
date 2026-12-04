r"""gsc_translate.py - turns a BO3 .gsc into a BO7 draft that compiles, plus an honest report (12-02).

What it does by itself
  * expands the BO3 macros (#insert .gsh, #define), drops #precache / dev blocks, makes new #using lines
  * keeps every call BO7 really has (tools\gsc_port_core.py knows them from BO7's own scripts)
  * copies small BO3 helper functions (util, array, math, flag, struct ...) into the file when BO7 does not have them
  * writes 0 and false the way Kronos needs them, and never puts a game call straight into a local variable
  * every call BO7 does not have becomes a STUB: an empty function with a clear name, so the script links and you can see
    exactly what is left to do by hand

What it cannot do: know if a BO7 function with the same name behaves the same, bring models / sounds / effects along,
or translate client scripts (.csc), classes and animation trees. Always play test the result.
"""
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
import bw_paths  # noqa: E402
import gsc_port_core as C  # noqa: E402

PULL = {"util", "array", "math", "flag", "flagsys", "struct", "vectorlib", "string"}     # BO3 helpers worth copying
MAX_PULL = 60
IDENT = re.compile(r"[A-Za-z_]\w*$")
EVENTS = {"notify", "endon", "waittill", "waittillmatch"}


def default_raw():
    return os.path.join(bw_paths.bo3_tools_root(), "share", "raw")


def read(p):
    with open(p, encoding="utf-8", errors="replace") as fh:
        return fh.read().replace("\r\n", "\n")


def sig(t, i, step):
    """index of the next / previous token that is not space or a comment (or -1)"""
    i += step
    while 0 <= i < len(t):
        if not t[i].isspace() and not t[i].startswith(("//", "/*")):
            return i
        i += step
    return -1


# ------------------------------------------------------------------ preprocessor
def preprocess(text, folders, defs, missing, depth=0):
    """defs: {name: (params or None, tokens)} grows; returns the text without #insert / #define lines"""
    text = re.sub(r"\\\n", " ", text)
    out = []
    skip = []
    for line in text.split("\n"):
        s = line.strip()
        m = re.match(r"#insert\s+([\w\\/. ]+?)\s*;", s)
        if m:
            rel = m.group(1).replace("\\", os.sep).replace("/", os.sep)
            p = next((os.path.join(f, rel) for f in folders if os.path.isfile(os.path.join(f, rel))), None)
            if p and depth < 12:
                preprocess(read(p), folders, defs, missing, depth + 1)
            elif not p:
                missing.append(m.group(1))
            out.append("")
            continue
        if re.match(r"#if(n?def)?\b", s):
            skip.append(bool(re.match(r"#ifdef\s+(\w+)", s) and re.match(r"#ifdef\s+(\w+)", s).group(1) not in defs))
            out.append("")
            continue
        if re.match(r"#else\b", s) and skip:
            skip[-1] = not skip[-1]
            out.append("")
            continue
        if re.match(r"#endif\b", s) and skip:
            skip.pop()
            out.append("")
            continue
        if any(skip):
            out.append("")
            continue
        m = re.match(r"#define\s+(\w+)(\(([^)]*)\))?(.*)$", s)
        if m:
            body = [x for x in C.lex(m.group(4).strip()) if not x.startswith(("//", "/*"))]
            defs[m.group(1)] = ([x.strip() for x in m.group(3).split(",") if x.strip()] if m.group(2) else None, body)
            out.append("")
            continue
        out.append(line)
    return "\n".join(out)


def expand(t, defs, active=()):
    out, i = [], 0
    while i < len(t):
        x = t[i]
        d = defs.get(x) if x not in active else None
        if d is None:
            out.append(x)
            i += 1
            continue
        params, body = d
        if params is None:
            out += expand(body, defs, active + (x,))
            i += 1
            continue
        j = sig(t, i, 1)
        if j < 0 or t[j] != "(":
            out.append(x)
            i += 1
            continue
        args, cur, depth, k = [], [], 0, j
        while k < len(t):
            if t[k] in "([{" and len(t[k]) == 1:
                depth += 1
                if depth > 1:
                    cur.append(t[k])
            elif t[k] in ")]}" and len(t[k]) == 1:
                depth -= 1
                if not depth:
                    break
                cur.append(t[k])
            elif t[k] == "," and depth == 1:
                args.append(cur)
                cur = []
            else:
                cur.append(t[k])
            k += 1
        args.append(cur)
        got = {p: C.lex("".join(a).strip()) for p, a in zip(params, args)}
        for p in params:
            got.setdefault(p, [])
        new = []
        for b in body:
            new += got[b] if b in got else [b]
        out += expand(new, defs, active + (x,))
        i = k + 1
    return out


def drop_dev(t):
    out, dev = [], False
    for x in t:
        if x == "/#":
            dev = True
        elif x == "#/":
            dev = False
        elif not dev:
            out.append(x)
    return out


def functions_of(t):
    """[(name, start index, end index)] of every function in a token list"""
    out, i = [], 0
    while i < len(t):
        if t[i] == "function":
            j = sig(t, i, 1)
            while t[j] in ("autoexec", "private"):
                j = sig(t, j, 1)
            name = t[j].lower()
            k, depth = j, 0
            while k < len(t):
                if t[k] == "{":
                    depth += 1
                elif t[k] == "}":
                    depth -= 1
                    if not depth:
                        break
                k += 1
            out.append((name, i, min(k, len(t) - 1)))
            i = k
        i += 1
    return out


def namespace_of(text, path):
    m = re.search(r"^\s*#namespace\s+(\w+)\s*;", text, re.M)
    return (m.group(1) if m else os.path.splitext(os.path.basename(path))[0]).lower()


class Helpers:
    """BO3's own shared helper functions, read when needed"""

    def __init__(self, raw):
        self.raw, self.files, self.index = raw, {}, None

    def find(self, ns, name):
        if self.index is None:
            self.index = {}
            base = os.path.join(self.raw, "scripts")
            for sub in ("shared", "codescripts"):
                for f in sorted(os.listdir(os.path.join(base, sub))) if os.path.isdir(os.path.join(base, sub)) else []:
                    if f.endswith(".gsc"):
                        p = os.path.join(base, sub, f)
                        self.index.setdefault(namespace_of(read(p), p), []).append(p)
        for p in self.index.get(ns, []):
            if p not in self.files:
                defs = {}
                t = drop_dev(expand(C.lex(preprocess(read(p), [self.raw], defs, [])), defs))
                self.files[p] = (t, {n: (a, b) for n, a, b in functions_of(t)})
            t, fs = self.files[p]
            if name in fs:
                return t[fs[name][0]:fs[name][1] + 1]
        return None


# ------------------------------------------------------------------ translation
class Job:
    def __init__(self, db, raw, work):
        self.db, self.work = db, work
        self.space_key = {n: k for k, n in db["spaces"].items()}
        self.keys = {}
        self.helpers = Helpers(raw)
        self.using, self.stubs, self.kept, self.pulled, self.notes = set(), {}, {}, {}, []
        self.todo = []

    def learn(self, names):
        names = {n.lower() for n in names} - set(self.keys)
        if names:
            got = C.hash_names(names, self.work)
            for n in names:
                self.keys[n] = got.get(n, n)

    def script_func(self, ns, name):
        space = self.db["functions"].get(self.space_key.get(ns, ns), {})
        return space.get(self.keys.get(name, name)) or space.get(name)

    def builtin(self, name):
        return self.db["builtins"].get(self.keys.get(name, name)) or self.db["builtins"].get(name)

    def stub(self, ns, name, argc):
        s = "bwstub_" + (ns + "_" if ns else "") + name
        e = self.stubs.setdefault(s, {"bo3": (ns + "::" if ns else "") + name, "args": 0, "times": 0})
        e["args"], e["times"] = max(e["args"], argc or 0), e["times"] + 1
        return s

    def note(self, text):
        if text not in self.notes:
            self.notes.append(text)

    def resolve(self, ns, name, argc, own, own_ns, prefix=""):
        """-> (text to write, was it kept as a game call?)"""
        if not ns or ns == own_ns:
            if name in own:
                return prefix + name, False
            if ns and not prefix:
                return self.stub(ns, name, argc), False
        if not ns:
            b = self.builtin(name)
            if not b:
                return self.stub("", name, argc), False
            if argc is not None and not b[0] <= argc <= b[1]:
                if argc > b[1]:
                    self.note("%s: BO3 passes %d argument(s), BO7's scripts pass %s: check this call" % (
                        name, argc, b[0] if b[0] == b[1] else "%d to %d" % (b[0], b[1])))
            self.kept[name] = self.kept.get(name, 0) + 1
            return name, True
        f = self.script_func(ns, name)
        if f and (argc is None or argc <= f["p"][1]) and not C.map_zones(f["z"]):
            self.using.add(f["f"])
            self.kept[ns + "::" + name] = self.kept.get(ns + "::" + name, 0) + 1
            return ns + "::" + name, True
        if ns in PULL:
            mine = "bo3_%s_%s" % (ns, name)
            if mine in self.pulled:
                return mine, False
            body = self.helpers.find(ns, name) if len(self.pulled) < MAX_PULL else None
            if body and len(body) < 4000 and "class" not in body:
                self.pulled[mine] = ns
                self.todo.append((mine, ns, name, body))
                return mine, False
        return self.stub(ns, name, argc), False

    def body(self, t, own, own_ns, prefix=""):
        """translate one token list"""
        t = list(t)
        self.learn({x for x in t if IDENT.match(x)} - C.KEYWORDS)
        game = set()                                   # token positions that are game calls
        i = 0
        while i < len(t):
            x, low = t[i], t[i].lower()
            n, p = sig(t, i, 1), sig(t, i, -1)
            nx, pv = t[n] if n >= 0 else "", t[p] if p >= 0 else ""
            if x == "0" or (low == "false" and pv != "."):
                if pv == "case":
                    self.note("'case 0' is in a switch: Kronos reads a plain 0 wrong, rewrite that switch by hand")
                else:
                    t[i] = 'int( "0" )'
            elif low == "true" and pv != ".":
                t[i] = "1"
            elif low in EVENTS and nx == "(":
                a = sig(t, n, 1)
                if t[a].startswith('"') and len(t[a]) > 2:
                    t[a] = "#" + t[a]
            elif x.startswith("#using_animtree") or x == "#animtree":
                self.note("animation trees cannot be translated")
            elif IDENT.match(x) and low not in C.KEYWORDS and pv not in (".", "function", "autoexec", "private", "->"):
                if nx == "::":
                    f = sig(t, n, 1)
                    after = t[sig(t, f, 1)] if sig(t, f, 1) >= 0 else ""
                    if IDENT.match(t[f]):
                        call = after == "("
                        argc = C.call_args([y for y in t[f + 1:f + 6000] if not y.isspace() and not y.startswith(("//", "/*"))],
                                           0)[0] if call else None
                        new, g = self.resolve(low, t[f].lower(), argc, own, own_ns, prefix)
                        t[i] = new
                        for k in range(i + 1, f + 1):
                            t[k] = ""
                        if g and call:
                            game.add(i)
                        i = f
                elif nx == "(":
                    e = self.close(t, n)
                    if low == "array":
                        t[i], t[n], t[e] = "", "[", "]"
                    else:
                        argc = C.call_args([y for y in t[n:e + 1] if not y.isspace() and not y.startswith(("//", "/*"))], 0)[0]
                        new, g = self.resolve("", low, argc, own, own_ns, prefix)
                        t[i] = new
                        if g:
                            game.add(i)
                elif pv == "&" and t[sig(t, p, -1)] in ("(", ",", "=", "return", "[", "?", ":", "&&", "||"):
                    t[i] = self.resolve("", low, None, own, own_ns, prefix)[0]
            elif x.startswith("%") and nx and IDENT.match(nx) and pv in ("(", ",", "="):
                self.note("animation %s is a BO3 animation: BO7 does not have it" % nx)
            i += 1
        return self.no_local_calls(t, game)

    @staticmethod
    def close(t, i):
        depth = 0
        for j in range(i, len(t)):
            if t[j] == "(":
                depth += 1
            elif t[j] == ")":
                depth -= 1
                if not depth:
                    return j
        return len(t) - 1

    @staticmethod
    def no_local_calls(t, game):
        """x = getsomething();  ->  { level.bw_r = getsomething(); x = level.bw_r; }   (Kronos loses the direct form)"""
        out, i, paren = [], 0, 0
        while i < len(t):
            x = t[i]
            paren += (x == "(") - (x == ")")
            p = sig(t, i, -1)
            if not paren and IDENT.match(x) and x.lower() not in C.KEYWORDS and (p < 0 or t[p] in (";", "{", "}", ")", "else", "do", ":")):
                e = sig(t, i, 1)
                if e >= 0 and t[e] == "=":
                    k, depth, hit = e + 1, 0, False
                    while k < len(t) and not (t[k] == ";" and not depth):
                        depth += (t[k] in ("(", "[")) - (t[k] in (")", "]"))
                        hit = hit or k in game
                        k += 1
                    if hit:
                        rhs = "".join(t[e + 1:k]).strip()
                        out.append("{ level.bw_r = %s; %s = level.bw_r; }" % (rhs, x))
                        i = k + 1
                        continue
            out.append(x)
            i += 1
        return out


def translate_text(text, name, raw=None, db=None, work=None, folders=()):
    """{code, stubs, pulled, kept, notes, using}"""
    raw = raw or default_raw()
    db = db or C.load_db()
    defs, missing = {}, []
    ns = namespace_of(text, name)
    flat = preprocess(text, list(folders) + [raw], defs, missing)
    flat = re.sub(r"(?m)^\s*#(using|precache|using_animtree|namespace)\b[^\n;]*;?", "", flat)
    t = drop_dev(expand(C.lex(flat), defs))
    job = Job(db, raw, work)
    for m in missing:
        job.note("the BO3 file %s was not found, its macros are missing" % m)
    if any(x == "class" for x in t):
        job.note("this script uses classes: BO7 scripts cannot do that, rewrite them by hand")
    own = {n for n, _a, _b in functions_of(t)}
    main = "".join(job.body(t, own, ns))
    extra = []
    while job.todo:
        mine, hns, hname, body = job.todo.pop(0)
        k = next(i for i, x in enumerate(body) if x.lower() == hname)
        body = body[:k] + [mine] + body[k + 1:]
        # inside a helper, a bare call to another function of the same helper file is that helper too
        i = k + 1
        while i < len(body):
            x = body[i]
            n, p = sig(body, i, 1), sig(body, i, -1)
            if IDENT.match(x) and x.lower() not in C.KEYWORDS and n >= 0 and body[n] == "(" and body[p] not in (".", "::") \
                    and job.helpers.find(hns, x.lower()):
                body[i:i + 1] = [hns, "::", x]
                i += 2
            i += 1
        extra.append("".join(job.body(body, {mine}, "")))
    head = ["// %s - translated from BO3 by gsc_translate.py. A DRAFT: read the report, finish the stubs, play test it."
            % os.path.basename(name)]
    head += ["#using %s;" % u for u in sorted(job.using)]
    head += ["", "#namespace %s;" % ns, ""]
    tail = []
    if extra:
        tail += ["", "// ---- BO3 helper functions BO7 does not have (copied from the BO3 Mod Tools) ----", "\n\n".join(extra)]
    if job.stubs:
        tail += ["", "// ---- STUBS: BO7 does not have these (or no BO7 script proves it). They do NOTHING yet. ----"]
        for s, e in sorted(job.stubs.items()):
            tail += ["// BO3: %s, used %d time(s)" % (e["bo3"], e["times"]),
                     "function %s( %s )" % (s, ", ".join("a%d = undefined" % i for i in range(1, e["args"] + 1))), "{", "}", ""]
    code = "\n".join(head) + re.sub(r"\n{4,}", "\n\n\n", main).strip("\n") + "\n" + "\n".join(tail) + "\n"
    return {"code": code, "ns": ns, "stubs": job.stubs, "pulled": sorted(job.pulled), "kept": job.kept, "notes": job.notes,
            "using": sorted(job.using)}


def translate_file(path, out_dir, raw=None, db=None):
    import tempfile
    db = db or C.load_db()
    if path.lower().endswith(".csc"):
        raise ValueError("client scripts (.csc) cannot be translated: Kronos has no client script path")
    folders = []
    d = os.path.abspath(path)
    while os.path.dirname(d) != d:                 # the folder that holds "scripts\" is the mod's own root
        d = os.path.dirname(d)
        if os.path.basename(d).lower() == "scripts":
            folders.append(os.path.dirname(d))
    with tempfile.TemporaryDirectory() as work:
        r = translate_text(read(path), path, raw, db, work, folders)
        os.makedirs(out_dir, exist_ok=True)
        r["source"] = path
        r["out"] = os.path.join(out_dir, re.sub(r"^_+", "", os.path.splitext(os.path.basename(path))[0]) + "_bo7.gsc")
        with open(r["out"], "w", encoding="utf-8", newline="\n") as fh:
            fh.write(r["code"])
        r["link"] = C.check(r["out"], db, work)
    with open(r["out"][:-4] + "_report.txt", "w", encoding="utf-8") as fh:
        fh.write(report(r))
    return r


def score(r):
    kept = sum(r["kept"].values())
    return kept, kept + sum(e["times"] for e in r["stubs"].values())


def report(r):
    a, b = score(r)
    o = ["%s -> %s" % (os.path.basename(r["source"]), r["out"]),
         "BO7 check: %s" % C.verdict(r["link"]),
         "Game calls BO7 also has: %d of %d%s" % (a, b, " (%d%%)" % (100 * a // b) if b else ""),
         "BO3 helper functions copied in: %d" % len(r["pulled"]),
         "STUBS left to write by hand: %d" % len(r["stubs"])]
    o += ["  %-44s x%d" % (e["bo3"] + "()", e["times"]) for _s, e in sorted(r["stubs"].items(), key=lambda kv: -kv[1]["times"])]
    if r["notes"]:
        o += ["Look at:"] + ["  " + n for n in r["notes"]]
    if r["link"]["compile"]:
        o += ["Compiler:", r["link"]["compile"]]
    o += ["", "A script that links is not proof it plays the same. Same-named functions can act differently in BO7."]
    return "\n".join(o)
