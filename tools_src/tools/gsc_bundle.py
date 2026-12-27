"""Blackwing GSC bundler (main pc helper GSC 66 LIMIT, 11-29).

WHY: Kronos (XINPUT9_1_0.dll) keeps at most 64 custom GSC scripts per game session. It has a fixed table of 64
entries (code: cmp r14d,0x40 / jge right before "gsc: %s -> %016llx placed"); script 65 and later are dropped
WITHOUT any log line. Scripts are taken in this order: kronos\\custom_scripts, then every enabled mod in
alphabetical order (mods.json "enabled": false skips a mod, a mod missing from mods.json is ON), then the files of
each mod's scripts\\ folder alphabetically. The bytes have their own, much bigger budget: the custom region is
4 MB (0x400000, "gsc: %s does not fit"); we use about 1.3 MB.

So blackwing_menu's ~42 scripts are concatenated into a few bundles (zm_bwb_*.gsc) and only those sit in
mods\\blackwing_menu\\scripts\\. The editable per-file sources live in
    kronos\\mods\\blackwing_menu\\gsc_src\\zm_blackwing_*.gsc   (bw_paths.menu_gsc_src(); Kronos only reads scripts\\)
Every source keeps its own namespace (a "#namespace <file name>;" line opens each section, the file's own
#namespace lines stay), so every function name, function pointer and autoexec is unchanged; the #using lines of
all sources are merged at the top.

    py -3 -I gsc_bundle.py status      slot count (what Kronos would load), stale bundles, loose files
    py -3 -I gsc_bundle.py stage       build + compile-check the bundles into <workbench>\\staged\\gsc_bundle (no mod change)
    py -3 -I gsc_bundle.py install     stage, then (all checks green) back up and write the bundles into the mod
    py -3 -I gsc_bundle.py slots       list every script in Kronos load order with its slot number

"Loose" files: a *.gsc in mods\\blackwing_menu\\scripts that is not a bundle (a maker or a person wrote it there the
old way). install moves it into gsc_src first (the newer of the two copies wins, the other is backed up), so
nothing written the old way is lost; it just costs a slot until the next install.
A new source that does not compile on its own is left OUT of its bundle and kept as its own loose script (the same
thing that happened before bundling: only that file fails), so one broken maker never takes the others down.
A source that IS in a bundle now and does not compile any more: nothing is installed and its name is printed, so the old
version stays in the game (left out, its feature would be gone while the tool that packs says "installed").
A script that had to stay loose like that and was then taken out of scripts\\ (BO7 refuses it, it only costs memory) stays
out: install does not put it back. It is tried again when its source in gsc_src changes (state.json "taken_out").
Checks per bundle: acts gscc -g bo7 -p pc, gscd -a with 0 GetZero, and the Kronos compile itself
(acts gscc -g bo7 -p bo7 --name custom_scripts/<bundle>.gsc, the exact line Kronos runs) whose .gscc goes into
scripts\\compiled\\ so the match load does not have to compile it.
Backups: tools\\bw_backup.py label gsc_bundle. Exit code 0 = ok, 1 = a problem (printed).
"""
import concurrent.futures
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
try:
    import bw_paths
    KRONOS = bw_paths.kronos()
    WORKBENCH = bw_paths.workbench()
    ACTS = bw_paths.acts()
except ImportError:  # pragma: no cover
    bw_paths = None
    KRONOS = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "cod25", "kronos")
    WORKBENCH = os.path.dirname(HERE)
    ACTS = os.path.join(KRONOS, "tools", "acts.exe")

KRONOS = os.environ.get("BW_GSCBUNDLE_KRONOS") or KRONOS   # tests: a copy of the kronos folder
SLOT_CAP = 64           # Kronos table size (proven: XINPUT9_1_0.dll + 12 logs on 11-29, every session placed exactly 64)
SLOT_WARN = 60          # release_check goes red above this
BYTE_CAP = 0x400000     # custom region size ("does not fit")
MOD_NAME = "blackwing_menu"
MOD = os.path.join(KRONOS, "mods", MOD_NAME)
SCRIPTS = os.path.join(MOD, "scripts")
COMPILED = os.path.join(SCRIPTS, "compiled")
PREFIX = "zm_bwb_"
WORKBENCH = os.environ.get("BW_GSCBUNDLE_WORKBENCH") or WORKBENCH   # tests: state + stage away from the real ones
DATA = os.path.join(WORKBENCH, "data", "gsc_bundles")
CONFIG = os.path.join(DATA, "bundles.json")
STATE = os.path.join(DATA, "state.json")
STAGE = os.path.join(WORKBENCH, "staged", "gsc_bundle")
USING_RE = re.compile(r"^\s*#using\s+([^;]+?)\s*;\s*(//.*)?$")

DEFAULT_CONFIG = {
    "about": "Which zm_blackwing_* source goes into which bundle (gsc_bundle.py). A source not listed goes into "
             "'default'. Order inside a bundle = the order here (autoexecs run in that order). Keep bundles "
             "under ~300 KB of source: acts compile time grows faster than the size (1.3 MB in one = 80 s).",
    "default": "zm_bwb_extra",
    "bundles": {
        "zm_bwb_core": ["zm_blackwing_aug_nosprint", "zm_blackwing_aug_store", "zm_blackwing_battlepass",
                        "zm_blackwing_bf_modes", "zm_blackwing_computers", "zm_blackwing_ee_data",
                        "zm_blackwing_ee_runner", "zm_blackwing_gums", "zm_blackwing_hero_store",
                        "zm_blackwing_heroes", "zm_blackwing_heroes_arms", "zm_blackwing_menu",
                        "zm_blackwing_modemaker", "zm_blackwing_modes", "zm_blackwing_qol", "zm_blackwing_relics",
                        "zm_blackwing_rules", "zm_blackwing_sounds", "zm_blackwing_testmode"],
        "zm_bwb_parity": ["zm_blackwing_parity2_checkpoint", "zm_blackwing_parity2_comp",
                          "zm_blackwing_parity2_dmgnum", "zm_blackwing_parity2_events", "zm_blackwing_parity2_luck",
                          "zm_blackwing_parity2_marker", "zm_blackwing_parity2_perma", "zm_blackwing_parity2_qol",
                          "zm_blackwing_parity2_rules", "zm_blackwing_parity2_save", "zm_blackwing_parity2_tasks",
                          "zm_blackwing_parity2_turned", "zm_blackwing_parity_holocrons",
                          "zm_blackwing_parity_modes"],
        "zm_bwb_makers": ["zm_blackwing_perks", "zm_blackwing_fieldup"],
        "zm_bwb_makers2": ["zm_blackwing_enemies", "zm_blackwing_weapons", "zm_blackwing_botbrain",
                           "zm_blackwing_botbrain_move", "zm_blackwing_botlooks", "zm_blackwing_heroassault"],
        "zm_bwb_test": ["zm_blackwing_perktest", "zm_blackwing_selftest"],
    },
}


# ------------------------------------------------------------------------------------------------ small helpers

def src_dir():
    return os.path.join(MOD, "gsc_src")


def say(*a):
    print(*a, flush=True)


def sha_text(t):
    return hashlib.sha1(t.encode("utf-8")).hexdigest()


def sha_file(p):
    with open(p, "rb") as fh:
        return hashlib.sha1(fh.read()).hexdigest()


def read(p):
    with open(p, encoding="utf-8-sig", errors="replace") as fh:
        return fh.read()


def write(p, text):
    os.makedirs(os.path.dirname(p), exist_ok=True)
    tmp = p + ".tmp_bwb"
    with open(tmp, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(text)
    os.replace(tmp, p)


def load_json(p, default):
    try:
        with open(p, encoding="utf-8-sig") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return default


def config():
    c = load_json(CONFIG, None)
    if not isinstance(c, dict) or not isinstance(c.get("bundles"), dict):
        c = json.loads(json.dumps(DEFAULT_CONFIG))
        try:
            os.makedirs(DATA, exist_ok=True)
            with open(CONFIG, "w", encoding="utf-8") as fh:
                json.dump(c, fh, indent=1)
        except OSError:
            pass
    return c


def is_bundle(fn):
    return os.path.basename(fn).lower().startswith(PREFIX)


# ------------------------------------------------------------------------------------------------ Kronos load order

def mods_enabled():
    d = load_json(os.path.join(KRONOS, "mods.json"), {})
    return (d.get("enabled") or {}) if isinstance(d, dict) else {}


def _dir_scripts(d):
    """the files Kronos takes from one scripts folder, in its order: *.gscc, and *.gsc without a same-name .gscc"""
    if not os.path.isdir(d):
        return []
    names = sorted((f for f in os.listdir(d) if os.path.isfile(os.path.join(d, f))), key=lambda s: s.lower())
    stems_cc = {os.path.splitext(f)[0].lower() for f in names if f.lower().endswith(".gscc")}
    out = []
    for f in names:
        low = f.lower()
        if low.endswith(".gscc") or (low.endswith(".gsc") and os.path.splitext(low)[0] not in stems_cc):
            out.append(f)
    return out


def load_order(kronos=None):
    """[(source, file, full path)] in the order Kronos places them (source = 'custom_scripts' or the mod name)"""
    k = kronos or KRONOS
    en = mods_enabled() if kronos is None else load_json(os.path.join(k, "mods.json"), {}).get("enabled", {})
    rows = [("custom_scripts", f, os.path.join(k, "custom_scripts", f))
            for f in _dir_scripts(os.path.join(k, "custom_scripts"))]
    md = os.path.join(k, "mods")
    mods = sorted((m for m in os.listdir(md) if os.path.isdir(os.path.join(md, m))), key=lambda s: s.lower()) \
        if os.path.isdir(md) else []
    for m in mods:
        if en.get(m, True) is False:
            continue
        d = os.path.join(md, m, "scripts")
        rows += [(m, f, os.path.join(d, f)) for f in _dir_scripts(d)]
    return rows


def slot_report(kronos=None):
    rows = load_order(kronos)
    placed, dropped = rows[:SLOT_CAP], rows[SLOT_CAP:]
    per = {}
    for src, _f, _p in rows:
        per[src] = per.get(src, 0) + 1
    return {"count": len(rows), "cap": SLOT_CAP, "warn": SLOT_WARN, "placed": placed, "dropped": dropped,
            "per_source": per, "menu": per.get(MOD_NAME, 0)}


# ------------------------------------------------------------------------------------------------ build

SECTION_RE = re.compile(r"^// ======== source: (\w+)\.gsc ========\n#namespace \1;\n\n", re.M)
MOVED_RE = re.compile(r"^// \(#using ([^;\n]+); moved to the top\)$", re.M)


def split_bundle(text):
    """{stem: source text} of one generated bundle, the reverse of bundle_text(); {} for a script that is no such bundle"""
    text = text.replace("\r\n", "\n")
    marks = list(SECTION_RE.finditer(text))
    out = {}
    for i, m in enumerate(marks):
        end = marks[i + 1].start() - 2 if i + 1 < len(marks) else len(text) - 1
        out[m.group(1)] = MOVED_RE.sub(lambda q: "#using %s;" % q.group(1), text[m.end():end])
    return out


def from_bundles(have):
    """({stem: (text, bundle path)}, [bundles that are no generated ones]). A menu mod from the Workshop or from a friend has only the
    finished bundles, no gsc_src. Packing without this would build bundles with nothing in them but the one new script.
    Only on a PC where gsc_bundle never installed from its own sources: there the sources are the truth, and a source that was taken
    out stays out. After a menu update (a bundle differs from what was installed) its scripts are read again; one that was changed on
    this PC since the last install is kept."""
    st = load_json(STATE, {})
    if st and not st.get("from_bundles"):
        return {}, []
    out, other = {}, []
    done, was = st.get("bundles", {}), st.get("sources", {})
    for f in sorted(os.listdir(SCRIPTS)) if os.path.isdir(SCRIPTS) else []:
        if not f.lower().endswith(".gsc") or not is_bundle(f):
            continue
        p = os.path.join(SCRIPTS, f)
        text = read(p)
        parts = split_bundle(text)
        if not parts:
            other.append(p)
            continue
        if done.get(os.path.splitext(f)[0], {}).get("sha1") == sha_text(text):
            continue                                            # as we installed it: gsc_src has everything
        for stem, t in parts.items():
            if stem not in have or (stem in was and sha_text(have[stem][0]) != sha_text(t) and sha_file(have[stem][1]) == was[stem]):
                out[stem] = (t, p)
    return out, other


def fill_sources():
    """a menu mod with only finished bundles gets its gsc_src, so a tool that changes one script can put the old one back. -> how many were written"""
    if game_open():
        return 0
    sd = src_dir()
    have = {f[:-4]: (read(os.path.join(sd, f)), os.path.join(sd, f)) for f in os.listdir(sd) if f.lower().endswith(".gsc")} if os.path.isdir(sd) else {}
    found, _other = from_bundles(have)
    if not found:
        return 0
    for stem, (text, _p) in found.items():
        write(os.path.join(sd, stem + ".gsc"), text)
    st = load_json(STATE, {})
    st["from_bundles"] = True
    st.setdefault("sources", {}).update({s: sha_file(os.path.join(sd, s + ".gsc")) for s in found})
    os.makedirs(DATA, exist_ok=True)
    with open(STATE, "w", encoding="utf-8") as fh:
        json.dump(st, fh, indent=1)
    return len(found)


def collect_sources():
    """{stem: (text, origin path, kind)} from gsc_src plus loose files in the mod (loose newer -> loose wins)"""
    out, notes = {}, []
    sd = src_dir()
    if os.path.isdir(sd):
        for f in sorted(os.listdir(sd)):
            if f.lower().endswith(".gsc"):
                p = os.path.join(sd, f)
                out[os.path.splitext(f)[0]] = (read(p), p, "src")
    state = load_json(STATE, {})
    standalone = set(state.get("standalone", []))
    if os.path.isdir(SCRIPTS):
        for f in sorted(os.listdir(SCRIPTS)):
            low = f.lower()
            if not low.endswith(".gsc") or is_bundle(f):
                continue
            p = os.path.join(SCRIPTS, f)
            stem = os.path.splitext(f)[0]
            t = read(p)
            if stem in out:
                if sha_text(out[stem][0]) == sha_text(t):
                    if stem not in standalone:
                        notes.append("loose copy of %s is the same as gsc_src (removed on install)" % f)
                    continue
                if os.path.getmtime(p) > os.path.getmtime(out[stem][1]):
                    notes.append("loose %s is NEWER than gsc_src: it wins (gsc_src copy backed up)" % f)
                    out[stem] = (t, p, "loose")
                else:
                    notes.append("loose %s is OLDER than gsc_src: gsc_src wins (loose copy backed up)" % f)
            else:
                notes.append("loose %s is new: moved into gsc_src on install" % f)
                out[stem] = (t, p, "loose")
    found, _other = from_bundles(out)
    if found:
        notes.append("%d scripts read from the finished bundles of the menu mod (it has no sources of its own)" % len(found))
        out.update({s: (t, p, "bundle") for s, (t, p) in found.items()})
    return out, notes


def taken_out(sources):
    """scripts that had to stay loose at an earlier install and are not in scripts\\ any more: somebody took them out, they stay out"""
    st = load_json(STATE, {})
    names = set(st.get("standalone", [])) | set(st.get("taken_out", []))
    return {s for s in names if s in sources and not os.path.isfile(os.path.join(SCRIPTS, s + ".gsc"))}


def bundles_out(groups, sources):
    """whole bundles somebody took out of the game while the others stayed (12-25: zm_bwb_test, 219 KB of script space). They stay out until one of
    their sources changes."""
    st = load_json(STATE, {})
    known, was = st.get("bundles") or {}, st.get("sources") or {}
    if not any(os.path.isfile(os.path.join(SCRIPTS, b + ".gsc")) for b in known):       # nothing is in: a new install, not a choice
        return set()
    names = set(st.get("bundles_out", [])) | set(known)
    return {b for b in names if b in groups and not os.path.isfile(os.path.join(SCRIPTS, b + ".gsc"))
            and all(s in was and s in sources and sources[s][2] == "src" and sha_file(sources[s][1]) == was[s] for s in groups[b])}


def plan(sources):
    cfg = config()
    groups, seen = {}, set()
    for b, stems in cfg["bundles"].items():
        groups[b] = [s for s in stems if s in sources]
        seen.update(stems)
    rest = sorted(s for s in sources if s not in seen)
    if rest:
        groups.setdefault(cfg.get("default", PREFIX + "extra"), []).extend(rest)
    return {b: s for b, s in groups.items() if s}


def bundle_text(name, stems, sources):
    usings, body = [], []
    for stem in stems:
        text = sources[stem][0].replace("\r\n", "\n")
        rest = []
        for line in text.split("\n"):
            m = USING_RE.match(line)
            if m:
                u = m.group(1).strip()
                if u.lower() not in [x.lower() for x in usings]:
                    usings.append(u)
                rest.append("// (#using %s; moved to the top)" % u)  # keeps the line numbers of the section
            else:
                rest.append(line)
        body.append("// ======== source: %s.gsc ========\n#namespace %s;\n\n%s\n" % (stem, stem, "\n".join(rest)))
    head = ("// %s.gsc - GENERATED by tools\\gsc_bundle.py. DO NOT EDIT THIS FILE.\n"
            "// Edit the sources in %s, then run gsc_bundle.py install (Studio: GSC Bundler).\n"
            "// Why: Kronos loads at most 64 custom scripts per match (docs\\TOOL_AGENT_RULES.md, GSC 64 limit).\n"
            "// Sources (%d): %s\n") % (name, src_dir(), len(stems), ", ".join(stems))
    return head + "".join("#using %s;\n" % u for u in usings) + "\n" + "\n".join(body)


def run(args, timeout=900):
    try:
        for last in (False, True):                             # stopped without a word (seen once, 12-25, the same file was good a minute later): one more try
            r = subprocess.run(args, capture_output=True, text=True, cwd=os.path.dirname(ACTS), timeout=timeout,
                               creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            if last or r.returncode == 0 or (r.stdout or "").strip() or (r.stderr or "").strip():
                break
            time.sleep(2)
        return r.returncode, (r.stdout or "") + (r.stderr or "")
    except (OSError, subprocess.TimeoutExpired) as e:
        return 1, str(e)


def link_problem(path, work):
    """one call to a function BO7 does not have = BO7 refuses the WHOLE bundle (12-02: getdvarstring killed zm_bwb_core).
    Text of the problem, or "" when BO7 should take it. BW_SKIP_LINK_CHECK=1 turns it off."""
    if os.environ.get("BW_SKIP_LINK_CHECK") == "1":
        return ""
    try:
        here = os.path.dirname(os.path.abspath(__file__))
        if here not in sys.path:
            sys.path.insert(0, here)
        import gsc_port_core as G
        r = G.check(path, work=work)
    except Exception as e:  # Missing evidence must not look like a clean link check.
        return "BO7 link check unavailable: %s" % e
    if r.get("compile"):
        return "BO7 link check could not compile: %s" % r["compile"]
    for field, label in (("missing", "BO7 would refuse this script"),
                         ("unproven", "Unverified BO7 builtin")):
        calls = r.get(field)
        if not isinstance(calls, list):
            return "Incomplete BO7 link check: missing %s results" % field
        if calls:
            return label + ": " + "; ".join("%s (%s)" % (m["call"], m["why"]) for m in calls[:8])
    return "" if r.get("ok") is True else "BO7 link check did not pass"


def check_gsc(path, work, kronos_name=None):
    """compile checks for one .gsc; returns dict ok, detail, gscc (Kronos-style .gscc path or None)"""
    stem = os.path.splitext(os.path.basename(path))[0]
    os.makedirs(work, exist_ok=True)
    base = os.path.join(work, stem + "_pc")
    t0 = time.time()
    # 12-25: the compile for the check and the one for Kronos do not need each other, so they run side by side (one core each)
    kb = os.path.join(work, "k_" + stem)
    pool = concurrent.futures.ThreadPoolExecutor(max_workers=1)
    side = pool.submit(run, [ACTS, "gscc", path, "-o", kb, "-g", "bo7", "-p", "bo7", "--name",
                             "custom_scripts/%s.gsc" % kronos_name]) if kronos_name else None
    pool.shutdown(wait=False)
    try:
        return _check_gsc(path, work, base, kb, side, t0)
    finally:
        if side:
            concurrent.futures.wait([side])               # no acts.exe of ours is left running when the lock goes back


def _check_gsc(path, work, base, kb, side, t0):
    code, out = run([ACTS, "-t", "gscc", "-g", "bo7", "-p", "pc", "-o", base, path])
    if code != 0 or not os.path.isfile(base + ".gscc"):
        return {"ok": False, "detail": "acts gscc -g bo7 failed: " + out.strip()[-600:], "gscc": None}
    asm = base + "_asm"
    run([ACTS, "-t", "gscd", "-a", "-o", asm, base + ".gscc"])
    zero, files = 0, 0
    for root, _d, fs in os.walk(asm):
        for fn in fs:
            files += 1
            zero += len(re.findall(r"\bGetZero\b", read(os.path.join(root, fn))))
    if not files or zero:
        return {"ok": False, "detail": "gscd: %d asm files, GetZero %d (must be 0)" % (files, zero), "gscc": None}
    kgscc = None
    if side:
        code, out = side.result()
        if code != 0 or not os.path.isfile(kb + ".gscc"):
            return {"ok": False, "detail": "Kronos-style compile failed: " + out.strip()[-600:], "gscc": None}
        kgscc = kb + ".gscc"
    bad = link_problem(kgscc or path, work)
    if bad:
        return {"ok": False, "detail": bad, "gscc": None}
    return {"ok": True, "detail": "compiles, GetZero 0, %d bytes, %.0f s" % (os.path.getsize(base + ".gscc"),
                                                                             time.time() - t0),
            "gscc": kgscc, "bytes": os.path.getsize(base + ".gscc")}


def stage(verbose=True):
    """build + check every bundle into STAGE. Returns a result dict (ok, bundles, standalone, notes, ...)"""
    if not ACTS or not os.path.isfile(ACTS):
        return {"ok": False, "notes": ["acts.exe not found: cannot compile-check, nothing staged"]}
    sources, notes = collect_sources()
    if not sources:
        return {"ok": False, "notes": ["no sources in %s and no loose scripts in %s" % (src_dir(), SCRIPTS)]}
    gone, state = taken_out(sources), load_json(STATE, {})
    was, packed = state.get("sources", {}), {s for b in (state.get("bundles") or {}).values() for s in b.get("sources", [])}
    packed |= {s for s, v in sources.items() if v[2] == "bundle"}           # in the game now, so it may not be lost either
    asleep = {s for s in gone if sha_file(sources[s][1]) == was.get(s)}     # a changed source is tried again
    if asleep:
        notes.append("left out (taken out of the game earlier, the source stays in gsc_src): " + ", ".join(sorted(asleep)))
    groups = plan({s: v for s, v in sources.items() if s not in asleep})
    out = bundles_out(groups, sources)
    for b in out:
        notes.append("left out (somebody took this bundle out of the game, the sources stay in gsc_src): " + b)
        del groups[b]
    if os.path.isdir(STAGE):
        shutil.rmtree(STAGE, ignore_errors=True)
    os.makedirs(os.path.join(STAGE, "scripts"), exist_ok=True)
    work = tempfile.mkdtemp(prefix="gsc_bundle_")
    res = {"ok": True, "bundles": {}, "standalone": [], "notes": notes, "work": work}

    def one(b):
        p = os.path.join(STAGE, "scripts", b + ".gsc")
        text = bundle_text(b, groups[b], sources)
        write(p, text)
        # unchanged since the last install (same text, installed file + Kronos .gscc still there): no recompile
        old = (load_json(STATE, {}).get("bundles") or {}).get(b) or {}
        live, cc = os.path.join(SCRIPTS, b + ".gsc"), os.path.join(COMPILED, b + ".gscc")
        if old.get("sha1") == sha_text(text) and os.path.isfile(live) and os.path.isfile(cc) \
                and sha_text(read(live)) == old.get("sha1") and os.path.getmtime(cc) >= os.path.getmtime(live):
            return b, {"ok": True, "detail": "unchanged since the last install (checks passed then)", "gscc": cc,
                       "bytes": old.get("bytes", 0), "cached": True}
        return b, check_gsc(p, os.path.join(work, b), kronos_name=b)

    with concurrent.futures.ThreadPoolExecutor(max_workers=3) as ex:
        results = dict(ex.map(one, list(groups)))
    for b in list(groups):
        r = results[b]
        if not r["ok"]:
            # find the source(s) that do not compile alone; leave them out, keep them as their own script
            bad = []
            for stem in groups[b]:
                sp = os.path.join(work, "single", stem + ".gsc")
                write(sp, sources[stem][0])
                if not check_gsc(sp, os.path.join(work, "single_" + stem))["ok"]:
                    bad.append(stem)
            if bad:
                notes.append("%s: left OUT of %s (does not compile alone) - stays its own script: %s"
                             % (", ".join(bad), b, r["detail"][:300]))
                res["standalone"] += bad
                groups[b] = [s for s in groups[b] if s not in bad]
                if groups[b]:
                    b2, r = one(b)
                else:
                    del groups[b]
                    continue
            if not r["ok"]:
                res["ok"] = False
                res["why"] = "BUNDLE %s FAILS even though every source compiles alone: %s" % (b, r["detail"])
                notes.append(res["why"])
        if b in groups:
            res["bundles"][b] = {"sources": groups[b], "check": r,
                                 "sha1": sha_text(read(os.path.join(STAGE, "scripts", b + ".gsc")))}
            if r.get("gscc"):
                os.makedirs(os.path.join(STAGE, "scripts", "compiled"), exist_ok=True)
                shutil.copy2(r["gscc"], os.path.join(STAGE, "scripts", "compiled", b + ".gscc"))
    lost = sorted(packed & set(res["standalone"]))
    if lost:
        res["ok"] = False
        res["why"] = "%s.gsc is in the game now, but its new version in gsc_src does not work. The old version stays. Repair that " \
                     "script or take it out of gsc_src, then try again" % ".gsc, ".join(lost)
        notes.append(res["why"])
    res["bundles_out"] = sorted(out)
    res["taken_out"] = sorted(asleep | (gone & set(res["standalone"])))     # still refused: it is not put back
    res["standalone"] = [s for s in res["standalone"] if s not in gone]
    for stem in res["standalone"]:
        write(os.path.join(STAGE, "scripts", stem + ".gsc"), sources[stem][0])
    res["sources"] = {s: {"origin": v[1], "kind": v[2], "sha1": sha_text(v[0]), **({"text": v[0]} if v[2] == "bundle" else {})}
                      for s, v in sources.items()}
    total = sum(v["check"].get("bytes", 0) for v in res["bundles"].values())
    res["bytes"] = total
    if verbose:
        for b, v in res["bundles"].items():
            say("  %-16s %2d sources  %s" % (b, len(v["sources"]), v["check"]["detail"]))
        for n in notes:
            say("  note: " + n)
        say("  staged in %s (%d bundles + %d standalone, %d compiled bytes of the %d MB custom region)"
            % (STAGE, len(res["bundles"]), len(res["standalone"]), total, BYTE_CAP >> 20))
    with open(os.path.join(STAGE, "result.json"), "w", encoding="utf-8") as fh:
        json.dump({k: v for k, v in res.items() if k != "work"}, fh, indent=1, default=str)
    return res


def game_open():
    """is BO7 running? (a copy of the kronos folder has nothing to do with it)"""
    if os.environ.get("BW_GSCBUNDLE_KRONOS") or os.name != "nt":
        return False
    try:
        out = subprocess.run(["tasklist", "/FO", "CSV", "/NH"], capture_output=True, text=True, errors="replace",
                             creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).stdout
    except OSError:
        return False
    return '"cod25' in out.lower()


class OneAtATime:
    """two makers must not pack at the same time: both use the same stage folder. Windows gives the lock back when a program ends or dies"""
    held = 0

    def __enter__(self):
        if not OneAtATime.held and os.name == "nt":
            import msvcrt
            os.makedirs(DATA, exist_ok=True)
            OneAtATime.fh = open(os.path.join(DATA, "install.lock"), "a+b")
            told = False
            while True:
                try:
                    OneAtATime.fh.seek(0)
                    msvcrt.locking(OneAtATime.fh.fileno(), msvcrt.LK_NBLCK, 1)
                    break
                except OSError:
                    if not told:
                        say("waiting: another tool is packing scripts right now")
                    told = True
                    time.sleep(1)
        OneAtATime.held += 1

    def __exit__(self, *_e):
        OneAtATime.held -= 1
        if not OneAtATime.held and os.name == "nt":
            OneAtATime.fh.close()


def _bytes(p):
    try:
        with open(p, "rb") as fh:
            return fh.read()
    except OSError:
        return None


def _put_back(before):
    """every file as it was before this install; the ones that do not come back"""
    left = []
    for p, old in before.items():
        if _bytes(p) == old:
            continue
        for wait in (0, .5, 1, 2, 4):                          # a virus scanner lets go after a moment
            time.sleep(wait)
            try:
                if old is None:
                    os.remove(p)
                else:
                    with open(p, "wb") as fh:
                        fh.write(old)
                break
            except OSError:
                pass
        if _bytes(p) != old:
            left.append(p)
    for p in before:                                           # Kronos takes a .gscc only when it is not older than its .gsc
        if p.lower().endswith(".gscc") and os.path.isfile(p):
            os.utime(p)
    return left


def install(verbose=True):
    with OneAtATime():
        return _install(verbose)


def _install(verbose=True):
    res = stage(verbose)
    if not res.get("ok"):
        say("NOT installed, the mod is unchanged: " + (res.get("why") or (res.get("notes") or ["the stage has a red check"])[-1]))
        return res
    import bw_backup
    sd = src_dir()
    os.makedirs(sd, exist_ok=True)
    sources = res["sources"]
    staged_scripts = os.path.join(STAGE, "scripts")
    # every file we may change or remove
    loose = [os.path.join(SCRIPTS, f) for f in os.listdir(SCRIPTS)
             if f.lower().endswith(".gsc") and not is_bundle(f)] if os.path.isdir(SCRIPTS) else []
    old_bundles = [os.path.join(SCRIPTS, f) for f in os.listdir(SCRIPTS) if is_bundle(f) and f.lower().endswith(".gsc")] \
        if os.path.isdir(SCRIPTS) else []
    new_bundles = [os.path.join(SCRIPTS, b + ".gsc") for b in res["bundles"]]
    caches = [os.path.join(COMPILED, os.path.splitext(os.path.basename(p))[0] + ".gscc")
              for p in set(loose + old_bundles + new_bundles)]
    src_files = [os.path.join(sd, s + ".gsc") for s in sources]
    paths = sorted(set(loose + old_bundles + new_bundles + [c for c in caches if os.path.isfile(c)] + src_files))
    bid = bw_backup.backup(paths, "gsc_bundle", tool="gsc_bundle",
                           note="before gsc_bundle install: %d bundles" % len(res["bundles"]))
    if game_open():
        say("NOT installed: BO7 was started meanwhile. Nothing was written into the mod. Close BO7 and try again.")
        res["ok"] = False
        return res
    before = {p: _bytes(p) for p in set(paths) | set(caches) | set(new_bundles) | {STATE} | {os.path.join(SCRIPTS, s + ".gsc") for s in res["standalone"]}}
    try:
        _copy_in(res, sd, sources, staged_scripts, loose, old_bundles, bid)
    except Exception as e:  # noqa: BLE001 - half of the bundles new and half old would be the worst: all back
        left = _put_back(before)
        say("NOT installed: %s" % e)
        say("ROLLED BACK: every file is as it was before." if not left else "NOT BACK: %s. Restore the backup %s." % (", ".join(left), bid))
        res["ok"] = False
        return res
    res["backup"] = bid
    sr = slot_report()
    try:  # 12-01 Test Everything WATCH: queue a smoke test of the new bundles (never raises)
        import test_everything_core
        test_everything_core.enqueue("other", "gsc_bundle", source="gsc_bundle install")
    except Exception:  # noqa: BLE001
        pass
    if verbose:
        say("INSTALLED %d bundles (backup %s). blackwing_menu now uses %d slots; Kronos total %d of %d."
            % (len(res["bundles"]), bid, sr["menu"], sr["count"], SLOT_CAP))
    return res


def _copy_in(res, sd, sources, staged_scripts, loose, old_bundles, bid):
    # 1 sources: loose winners into gsc_src
    for stem, v in sources.items():
        dst = os.path.join(sd, stem + ".gsc")
        if v["kind"] == "loose":
            shutil.copy2(v["origin"], dst)
        elif v["kind"] == "bundle":
            write(dst, v["text"])
    # 2 bundles + their Kronos .gscc (written after the .gsc so the cache is newer)
    os.makedirs(COMPILED, exist_ok=True)
    fresh = [b for b, v in res["bundles"].items() if not v["check"].get("cached")]
    for b in fresh:
        shutil.copy2(os.path.join(staged_scripts, b + ".gsc"), os.path.join(SCRIPTS, b + ".gsc"))
    if fresh:
        time.sleep(1.1)
    for b in fresh:
        sc = os.path.join(staged_scripts, "compiled", b + ".gscc")
        if os.path.isfile(sc):
            shutil.copyfile(sc, os.path.join(COMPILED, b + ".gscc"))
    # 3 old bundles no longer planned
    for p in old_bundles:
        if os.path.splitext(os.path.basename(p))[0] not in res["bundles"]:
            os.remove(p)
            c = os.path.join(COMPILED, os.path.splitext(os.path.basename(p))[0] + ".gscc")
            if os.path.isfile(c):
                os.remove(c)
    # 4 loose files: removed, except standalone ones (a source that does not compile alone)
    keep = set(res["standalone"])
    for p in loose:
        stem = os.path.splitext(os.path.basename(p))[0]
        if stem in keep:
            continue
        os.remove(p)
        c = os.path.join(COMPILED, stem + ".gscc")
        if os.path.isfile(c):
            os.remove(c)
    for stem in keep:
        shutil.copy2(os.path.join(sd, stem + ".gsc"), os.path.join(SCRIPTS, stem + ".gsc"))
    state = {"time": time.strftime("%Y-%m-%d %H:%M:%S"), "backup": bid, "standalone": sorted(keep),
             "taken_out": res.get("taken_out", []), "bundles_out": res.get("bundles_out", []),
             "from_bundles": bool(load_json(STATE, {}).get("from_bundles")) or any(v["kind"] == "bundle" for v in sources.values()),
             "bundles": {b: {"sources": v["sources"], "sha1": v["sha1"], "bytes": v["check"].get("bytes", 0)}
                         for b, v in res["bundles"].items()},
             "sources": {s: sha_file(os.path.join(sd, s + ".gsc")) for s in sources}}
    os.makedirs(DATA, exist_ok=True)
    with open(STATE, "w", encoding="utf-8") as fh:
        json.dump(state, fh, indent=1)


def stale():
    """reasons the installed bundles do not match the sources (empty list = up to date)"""
    why = []
    sd = src_dir()
    st = load_json(STATE, {})
    if not st:
        return ["never installed (no %s)" % STATE] if os.path.isdir(sd) else []
    cur = {os.path.splitext(f)[0]: sha_file(os.path.join(sd, f)) for f in os.listdir(sd)
           if f.lower().endswith(".gsc")} if os.path.isdir(sd) else {}
    old = st.get("sources", {})
    for s in sorted(set(cur) | set(old)):
        if cur.get(s) != old.get(s):
            why.append("%s.gsc %s since the last install" % (s, "changed" if s in cur and s in old else
                                                            ("is new" if s in cur else "was removed")))
    out = bundles_out(st.get("bundles") and {b: v["sources"] for b, v in st["bundles"].items()} or {}, collect_sources()[0])
    for b, v in st.get("bundles", {}).items():
        if b in out:
            continue
        p = os.path.join(SCRIPTS, b + ".gsc")
        if not os.path.isfile(p):
            why.append("bundle %s.gsc is missing from the mod" % b)
        elif sha_file(p) != v.get("sha1") and sha_text(read(p)) != v.get("sha1"):
            why.append("bundle %s.gsc was edited by hand (it is generated)" % b)
    standalone = set(st.get("standalone", []))
    if os.path.isdir(SCRIPTS):
        for f in os.listdir(SCRIPTS):
            if f.lower().endswith(".gsc") and not is_bundle(f) and os.path.splitext(f)[0] not in standalone:
                why.append("loose script %s (written the old way; costs a slot until install)" % f)
    return why


def status():
    sr = slot_report()
    say("Kronos would place %d custom scripts (cap %d, red above %d); blackwing_menu uses %d."
        % (sr["count"], SLOT_CAP, SLOT_WARN, sr["menu"]))
    say("  per source: " + ", ".join("%s %d" % kv for kv in sr["per_source"].items()))
    if sr["dropped"]:
        say("  NOT LOADED (past slot %d): %s" % (SLOT_CAP, ", ".join("%s\\%s" % (s, f) for s, f, _p in sr["dropped"])))
    w = stale()
    say("  bundles: " + ("up to date" if not w else "STALE - run gsc_bundle.py install"))
    for x in w:
        say("    " + x)
    return 0 if (not w and sr["count"] <= SLOT_WARN) else 1


def main(argv):
    cmd = argv[1] if len(argv) > 1 else "status"
    if cmd == "status":
        return status()
    if cmd == "slots":
        sr = slot_report()
        for i, (s, f, _p) in enumerate(sr["placed"] + sr["dropped"], 1):
            say("%3d %s %s\\%s" % (i, "  " if i <= SLOT_CAP else "XX", s, f))
        return 0
    if cmd == "stage":
        with OneAtATime():
            return 0 if stage().get("ok") else 1
    if cmd == "install":
        r = install()
        return 0 if r.get("ok") else 1
    say(__doc__)
    return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
