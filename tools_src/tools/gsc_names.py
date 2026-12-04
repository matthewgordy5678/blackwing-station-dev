r"""gsc_names.py - readable name -> BO7 hash, made by the compiler itself (12-02). Part of gsc_port_core."""
import os
import re


def make(core, names, work, line, pattern, prefix, tag):
    """{name: hash}. Names the compiler refuses (its own keywords) are dropped."""
    names, out = sorted(names), {}
    for k in range(0, len(names), 1500):
        part, msg, cc = names[k:k + 1500], "", None
        for _try in range(60):
            p = os.path.join(work, "%s_%d.gsc" % (tag, k))
            rows = ["#namespace bwnames;"]
            at = {}
            for a in range(0, len(part), 50):
                rows += ["function f%d()" % a, "{"]
                for n in part[a:a + 50]:
                    rows.append("    bwz( %d, %s );" % (len(at) + 1, line % n))
                    at[len(rows)] = n
                rows.append("}")
            with open(p, "w", encoding="utf-8") as fh:
                fh.write("\n".join(rows) + "\n")
            cc, msg = core.compile_gsc(p, work)
            if cc:
                break
            drop = {at[int(x)] for x in re.findall(r"\.gsc#(\d+):", msg) if int(x) in at}
            if not drop:
                raise RuntimeError("name hashing failed: " + msg)
            part = [n for n in part if n not in drop]
        if not cc:
            raise RuntimeError("name hashing failed: " + msg)
        order = list(at.values())
        for i, g in re.findall(pattern, core.decompile_hashed(cc, work, tag)):
            out[order[int(i) - 1]] = core.hx(g) if prefix == "function_" else core.nx(g)
    return out


def functions(core, names, work):
    names = {n.lower() for n in names if re.fullmatch(r"[A-Za-z_]\w*", n)} - core.KEYWORDS
    return make(core, names, work, "&bwq::%s", r"\( (\d+), &\w+::(\w+) \)", "function_", "n")


def spaces(core, names, work):
    return make(core, {n.lower() for n in names}, work, "&%s::f", r"\( (\d+), &(\w+)::\w+ \)", "namespace_", "s")
