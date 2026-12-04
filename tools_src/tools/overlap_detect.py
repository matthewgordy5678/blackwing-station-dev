#!/usr/bin/env python3
"""overlap_detect.py - Blackwing tool overlap detector (read-only, offline).

Finds merge candidates across Blackwing tools WITHOUT executing any of them:
every file is read as text and parsed with ``ast`` only. Nothing is imported,
run, built, installed, or pushed.

Inputs (any mix, repeatable):
  * a tools directory (e.g. tools_src/tools/) - scans *.py / *.pyw, top level
    plus one level of subdirectories (giant/, re/, startroom/, test_runner/,
    tests/ are listed separately, not merged into the top-level counts)
  * a .zip file - .py/.pyw members are read in-memory via zipfile
  * --registry <dir> - tools_src/tools/registry/*.json; reports which tool
    files no registry entry points at (script + helpers), and which registry
    JSONs fail strict parsing (BOM / bad escapes, repaired leniently)
  * --baseline <file> - one tool filename per line (e.g. the 4f62359 list);
    zip members that are already in the repo are labelled repo-file instead
    of new-module

Findings reported:
  1. dup_names      - same top-level def/class name in >1 file
  2. identical_bodies - same function body (normalised AST) in >1 file
  3. thin_wrappers  - files that only import + delegate to another tool
                     (runpy pattern, or a main() that just calls a sibling)
  4. maker_core     - <name>_maker.pyw / <name>_core.py / <name>_build.py /
                     <name>_gen.py groups (window + data side of one maker)
  5. switch_family  - *_switch.py files (one store-file pattern, many copies)
  6. import_edges   - which tool imports which sibling (what breaks on merge)
  7. unregistered   - tool files no registry entry covers
  8. zip_inventory  - per-zip: new modules vs tests vs repo-file copies

Usage:
  py -3.12 overlap_detect.py <path...> [--registry <dir>] [--baseline <file>]
      [--json out.json] [--md out.md]
  Re-run at a new HEAD by pointing it at a fresh tools dir (or fresh raw
  fetches) and a fresh registry dir; the baseline file stays pinned to the
  old HEAD so new files stand out.

Exit code: 0 always (findings are data, not failures). Parse failures of
individual files are reported, never fatal.
"""

import ast
import hashlib
import json
import os
import re
import sys
import zipfile

TOOL_EXTS = (".py", ".pyw")
SKIP_DIRS = {"__pycache__"}


def _is_tool(name):
    return name.endswith(TOOL_EXTS)


def _read_text(data):
    if isinstance(data, bytes):
        return data.decode("utf-8-sig", errors="replace")
    return data


def collect(paths):
    """Return list of dicts: {origin, name, text}.

    origin is '<dir>' or '<zip>' the file came from; name is the bare
    filename (or the zip member path for zip inputs).
    """
    out = []
    for p in paths:
        if os.path.isdir(p):
            for root, dirs, files in os.walk(p):
                dirs[:] = [d for d in dirs if d not in SKIP_DIRS]
                # only top level + one level of subdirs
                rel = os.path.relpath(root, p)
                depth = 0 if rel == "." else rel.count(os.sep) + 1
                if depth > 1:
                    dirs[:] = []
                    continue
                for fn in sorted(files):
                    if _is_tool(fn):
                        fp = os.path.join(root, fn)
                        try:
                            text = open(fp, encoding="utf-8-sig", errors="replace").read()
                        except OSError as e:
                            out.append({"origin": p, "name": fn, "text": None,
                                        "error": str(e)})
                            continue
                        # name is the path relative to the scanned root, so
                        # the same module name in two work dirs stays distinct
                        out.append({"origin": p,
                                    "name": os.path.relpath(fp, p),
                                    "text": text,
                                    "subdir": None if rel == "." else rel})
        elif p.endswith(".zip") and os.path.isfile(p):
            try:
                zf = zipfile.ZipFile(p)
            except zipfile.BadZipFile as e:
                out.append({"origin": p, "name": os.path.basename(p),
                            "text": None, "error": "bad zip: %s" % e})
                continue
            for member in sorted(zf.namelist()):
                base = os.path.basename(member)
                if _is_tool(base):
                    try:
                        text = _read_text(zf.read(member))
                    except Exception as e:  # noqa: BLE001 - report, don't die
                        out.append({"origin": p, "name": member, "text": None,
                                    "error": str(e)})
                        continue
                    out.append({"origin": p, "name": member, "text": text,
                                "subdir": os.path.dirname(member) or None})
        elif os.path.isfile(p) and _is_tool(p):
            try:
                text = open(p, encoding="utf-8-sig", errors="replace").read()
            except OSError as e:
                out.append({"origin": p, "name": os.path.basename(p),
                            "text": None, "error": str(e)})
                continue
            out.append({"origin": os.path.dirname(p) or ".",
                        "name": os.path.basename(p), "text": text,
                        "subdir": None})
        else:
            out.append({"origin": p, "name": os.path.basename(p),
                        "text": None, "error": "no such file or directory"})
    return out


def _module_defs(text):
    """(defs, imports, tree) for one file; defs = {name: (kind, ast-dump)}."""
    defs = {}
    imports = set()
    try:
        tree = ast.parse(text)
    except SyntaxError as e:
        return defs, imports, None, "syntax error: %s" % e
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            defs[node.name] = ("def", ast.dump(node, include_attributes=False))
        elif isinstance(node, ast.ClassDef):
            defs[node.name] = ("class", ast.dump(node, include_attributes=False))
        elif isinstance(node, ast.Import):
            for a in node.names:
                imports.add(a.name.split(".")[0])
        elif isinstance(node, ast.ImportFrom):
            if node.module:
                imports.add(node.module.split(".")[0])
    return defs, imports, tree, None


def _is_thin_wrapper(tree, text):
    """True when a file only imports something and delegates to it.

    Recognised shapes: a runpy.run_path/run_module call; a main() whose body
    is a single call/return of an imported sibling; a file whose only
    top-level statements are imports + a dunder-main guard.
    """
    if tree is None:
        return False, ""
    # real runpy call in the AST (not a docstring mention of the word)
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
            if (isinstance(node.func.value, ast.Name)
                    and node.func.value.id == "runpy"
                    and node.func.attr in ("run_path", "run_module")):
                return True, "runpy delegation"
    stmts = [n for n in tree.body
             if not isinstance(n, (ast.Import, ast.ImportFrom))]
    # docstring only + imports
    if not stmts:
        return True, "imports only"
    # single main() def + optional if __name__ guard, delegating to an import
    defs = [n for n in stmts if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))]
    guards = [n for n in stmts if isinstance(n, ast.If)]
    if len(defs) == 1 and defs[0].name == "main" and len(stmts) == len(defs) + len(guards):
        body = [n for n in defs[0].body
                if not (isinstance(n, ast.Expr) and isinstance(n.value, ast.Constant))]
        imported = set()
        for n in tree.body:
            if isinstance(n, ast.Import):
                imported.update(a.asname or a.name.split(".")[0] for a in n.names)
            elif isinstance(n, ast.ImportFrom):
                imported.update(a.asname or a.name for a in n.names)
        if len(body) == 1 and isinstance(body[0], (ast.Expr, ast.Return)):
            call = body[0].value
            if isinstance(call, ast.Call):
                func = call.func
                root = None
                if isinstance(func, ast.Name):
                    root = func.id
                elif isinstance(func, ast.Attribute):
                    v = func
                    while isinstance(v, ast.Attribute):
                        v = v.value
                    if isinstance(v, ast.Name):
                        root = v.id
                if root in imported:
                    return True, "single main() delegating to import"
    # single if __name__ guard only
    if len(stmts) == 1 and isinstance(stmts[0], ast.If):
        return True, "dunder-main guard only"
    return False, ""


def analyze(files):
    """files: collect() output. Returns a findings dict (JSON-able)."""
    per_file = {}
    dup_names = {}
    identical = {}
    wrappers = []
    imports = {}
    parse_errors = []
    for f in files:
        name = f["name"]
        if f.get("text") is None:
            parse_errors.append({"file": name, "origin": f["origin"],
                                 "error": f.get("error", "unreadable")})
            continue
        defs, imps, tree, err = _module_defs(f["text"])
        if err:
            parse_errors.append({"file": name, "origin": f["origin"],
                                 "error": err})
        per_file[name] = {"origin": f["origin"], "defs": list(defs),
                          "lines": len(f["text"].splitlines()),
                          "subdir": f.get("subdir")}
        imports[name] = sorted(imps)
        for dname, (kind, dump) in defs.items():
            dup_names.setdefault(dname, []).append(name)
            h = hashlib.sha256(dump.encode()).hexdigest()[:16]
            identical.setdefault(h, {"name": dname, "kind": kind,
                                     "files": []})
            if name not in identical[h]["files"]:
                identical[h]["files"].append(name)
        wrap, why = _is_thin_wrapper(tree, f["text"])
        if wrap:
            wrappers.append({"file": name, "origin": f["origin"], "why": why})

    dup_names = {k: sorted(set(v)) for k, v in dup_names.items()
                 if len(set(v)) > 1}
    identical = {h: v for h, v in identical.items() if len(v["files"]) > 1}

    # maker / core groups by stem (plural-aware: perks_gen -> perk)
    stems = {}
    for name in per_file:
        base = re.sub(r"\.pyw?$", "", os.path.basename(name))
        stem = re.sub(r"(_maker|_core|_build|_gen|_ui)$", "", base)
        if stem.endswith("ies") and len(stem) > 4:
            stem = stem[:-3] + "y"
        elif (stem.endswith("s") and not stem.endswith("ss")
                and stem not in ("status", "boss", "glass", "chaos")):
            stem = stem[:-1]
        stems.setdefault(stem, []).append(name)
    maker_core = {s: sorted(v) for s, v in stems.items() if len(v) > 1}

    switch_family = sorted(n for n in per_file
                           if os.path.basename(n).endswith("_switch.py"))

    return {
        "files_seen": len(per_file),
        "parse_errors": parse_errors,
        "dup_names": dup_names,
        "identical_bodies": identical,
        "thin_wrappers": wrappers,
        "maker_core_groups": maker_core,
        "switch_family": switch_family,
        "import_edges": imports,
        "per_file": per_file,
    }


def registry_coverage(registry_dir, tool_names):
    """tool_names: set of bare tool filenames. Returns coverage report."""
    covered = set()
    entries = []
    parse_fail = []
    total = 0
    if not registry_dir or not os.path.isdir(registry_dir):
        return {"files": 0, "entries": 0, "covered": [],
                "unregistered": sorted(tool_names),
                "parse_fail": parse_fail, "note": "no registry dir given"}
    for fn in sorted(os.listdir(registry_dir)):
        if not fn.endswith(".json"):
            continue
        total += 1
        raw = open(os.path.join(registry_dir, fn),
                   encoding="utf-8-sig", errors="replace").read()
        try:
            d = json.loads(raw)
        except json.JSONDecodeError as e:
            parse_fail.append({"file": fn, "error": str(e)[:100]})
            continue
        entries.append(fn)
        script = (d.get("script") or "").replace("\\", "/").split("/")[-1]
        if script:
            covered.add(script)
        for h in d.get("helpers") or []:
            covered.add(str(h).replace("\\", "/").split("/")[-1])
    return {
        "files": total,
        "entries": len(entries),
        "covered": sorted(covered & set(tool_names)),
        "unregistered": sorted(set(tool_names) - covered),
        "covered_not_a_tool_file": sorted(covered - set(tool_names)),
        "parse_fail": parse_fail,
    }


def zip_inventory(zip_paths, baseline=None):
    """Per-zip: new modules vs tests vs repo-file copies vs other members."""
    base = set(baseline or [])
    out = {}
    for zp in sorted(zip_paths):
        try:
            zf = zipfile.ZipFile(zp)
        except zipfile.BadZipFile as e:
            out[os.path.basename(zp)] = {"error": "bad zip: %s" % e}
            continue
        members = zf.namelist()
        pys = [m for m in members if _is_tool(os.path.basename(m))]
        new_mod, tests, repo_copy, other = [], [], [], []
        for m in pys:
            b = os.path.basename(m)
            if b.startswith("test_"):
                tests.append(m)
            elif b in base:
                repo_copy.append(m)
            else:
                new_mod.append(m)
        out[os.path.basename(zp)] = {
            "members": len(members),
            "py_files": len(pys),
            "new_modules": sorted(new_mod),
            "test_files": sorted(tests),
            "repo_file_copies": sorted(repo_copy),
            "other_members": sorted(m for m in members if m not in pys),
        }
    return out


def to_markdown(findings, reg=None, zinv=None):
    lines = ["# overlap_detect report", ""]
    lines.append("- files seen: %d" % findings["files_seen"])
    lines.append("- parse errors: %d" % len(findings["parse_errors"]))
    for e in findings["parse_errors"]:
        lines.append("  - %s (%s): %s" % (e["file"], e["origin"], e["error"]))
    lines.append("")
    lines.append("## Duplicated top-level def/class names (%d)"
                 % len(findings["dup_names"]))
    for name in sorted(findings["dup_names"]):
        lines.append("- `%s`: %s" % (name, ", ".join(findings["dup_names"][name])))
    lines.append("")
    lines.append("## Identical function bodies (%d)"
                 % len(findings["identical_bodies"]))
    for h, v in sorted(findings["identical_bodies"].items(),
                       key=lambda kv: kv[1]["name"]):
        lines.append("- `%s` (%s): %s"
                     % (v["name"], v["kind"], ", ".join(sorted(v["files"]))))
    lines.append("")
    lines.append("## Thin wrappers (%d)" % len(findings["thin_wrappers"]))
    for w in findings["thin_wrappers"]:
        lines.append("- %s (%s): %s" % (w["file"], w["origin"], w["why"]))
    lines.append("")
    lines.append("## Maker / core groups (%d)" % len(findings["maker_core_groups"]))
    for stem in sorted(findings["maker_core_groups"]):
        lines.append("- %s: %s" % (stem, ", ".join(findings["maker_core_groups"][stem])))
    lines.append("")
    lines.append("## Switch family (%d): %s"
                 % (len(findings["switch_family"]),
                    ", ".join(findings["switch_family"])))
    if reg:
        lines.append("")
        lines.append("## Registry coverage")
        lines.append("- registry JSON files: %d, parsed: %d, parse failures: %d"
                     % (reg["files"], reg["entries"], len(reg["parse_fail"])))
        for pf in reg["parse_fail"]:
            lines.append("  - %s: %s" % (pf["file"], pf["error"]))
        lines.append("- unregistered tool files: %d" % len(reg["unregistered"]))
        for u in reg["unregistered"]:
            lines.append("  - %s" % u)
    if zinv:
        lines.append("")
        lines.append("## Zip inventory (%d zips)" % len(zinv))
        for z in sorted(zinv):
            v = zinv[z]
            if "error" in v:
                lines.append("- %s: ERROR %s" % (z, v["error"]))
                continue
            lines.append("- %s: %d members, %d .py/.pyw, new modules: %s"
                         % (z, v["members"], v["py_files"],
                            ", ".join(v["new_modules"]) or "none"))
    return "\n".join(lines) + "\n"


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    paths, reg_dir, baseline_path = [], None, None
    json_out, md_out = None, None
    i = 0
    while i < len(argv):
        a = argv[i]
        if a == "--registry" and i + 1 < len(argv):
            reg_dir, i = argv[i + 1], i + 2
        elif a == "--baseline" and i + 1 < len(argv):
            baseline_path, i = argv[i + 1], i + 2
        elif a == "--json" and i + 1 < len(argv):
            json_out, i = argv[i + 1], i + 2
        elif a == "--md" and i + 1 < len(argv):
            md_out, i = argv[i + 1], i + 2
        elif a in ("-h", "--help"):
            print(__doc__)
            return 0
        else:
            paths.append(a)
            i += 1
    if not paths:
        print(__doc__)
        return 2
    files = collect(paths)
    findings = analyze(files)
    baseline = None
    if baseline_path:
        baseline = [ln.strip() for ln in
                    open(baseline_path, encoding="utf-8")
                    if ln.strip()]
    tool_names = {os.path.basename(f["name"]) for f in files
                  if f.get("text") is not None}
    reg = registry_coverage(reg_dir, tool_names) if reg_dir else None
    zips = [p for p in paths if p.endswith(".zip")]
    zinv = zip_inventory(zips, baseline) if zips else None
    report = {"findings": findings, "registry": reg, "zip_inventory": zinv}
    if json_out:
        with open(json_out, "w", encoding="utf-8") as fh:
            json.dump(report, fh, indent=1, sort_keys=True)
    md = to_markdown(findings, reg, zinv)
    if md_out:
        with open(md_out, "w", encoding="utf-8") as fh:
            fh.write(md)
    print(md)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
