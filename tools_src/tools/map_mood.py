"""Blackwing BO7 - per-map MOOD (lighting look) presets for imported maps (12-01).

Data: data\\map_moods.json (presets, which BO7 builtin each setting uses and how proven it is, map key -> preset).
This tool GENERATES a small GSC block, and map_import WIRES IT IN: map_import.mood_zs_gsc() emits the block into every
pack and calls it from the pack tick.

WIRING (done by map_import.mood_zs_gsc; what it does, for the record):
    usings = map_mood.gsc_usings(preset)           # add to the pack file's #using lines (gsc_bundle moves them up anyway)
    block  = map_mood.gsc_for(preset, key)         # paste after the pack's own functions
    call   : gp_<key>_mood(level.gp_<key>_want);   # inside the pack tick, just BEFORE "if (level.gp_<key>_want != 1) return;"
  The function is edge-triggered: 1 = apply once (and keep the vision / screen effect on new players), 0 = restore once.
  Kronos rules kept: no literal 0 (int("0")), all state in level / player fields (locals die across wait / calls), no
  wait inside, only builtins the working Forge mod already calls.

PROOF / A-B (12-01): every apply / restore writes one line through the pack's gp_<key>_log("mood", ...):
    geo_<key>_dbg = "geo <key> mood: <preset> applied (bank N (was M) | bank none ..., vision V, sun r g b i, sundir p y, pfx P, host <map>)"
    geo_<key>_dbg = "geo <key> mood: <preset> restored by <why> (bank back to M, ..., host <map>)"
    geo_<key>_dbg = "geo <key> mood: <preset> held OFF by bw_mood_off 1 (A/B: no mood, host <map>)"
  (also store file kronos\\geo_port_dbg, key <key>.mood). Switches, read on every tick:
    bw_mood_off 1          mood off on every map (restores if it was applied)
    bw_mood_<key> 0        mood off on this pack only; clear / any other value = on again
  Screenshot pair -> tools\\mood_compare.py on.png off.png

CLI (py -3.12 -I tools\\map_mood.py ...):
    list                         presets + which map keys use them
    show <map_key|preset>        the resolved preset and the GSC block
    check [--all | preset ...]   validate the data, compile each block with acts (gscc bo7_19) and count GetZero (gscd -a)
"""
import json
import os
import re
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
WORKBENCH = os.path.dirname(HERE)
DATA_JSON = os.path.join(WORKBENCH, "data", "map_moods.json")
sys.path.insert(0, HERE)
try:
    import bw_paths
    ACTS = bw_paths.acts()
except Exception:  # noqa: BLE001 - the tool must run without the shared settings
    ACTS = None
if not ACTS or not os.path.isfile(ACTS):
    ACTS = r"C:\BO7 Kronos\cod25\kronos\tools\acts.exe"
NOWIN = 0x08000000 if os.name == "nt" else 0

USING_BANK = r"scripts\common\lighting_pbg"
USING_VISION = r"scripts\mp\zm\systems\zm_lighting_visionset"
EMITTED = ("bank", "vision", "sun", "sundir", "pfx")


# ------------------------------------------------------------------------------------------------- shared helpers
def gnum(v):
    """a number for GSC without a literal 0 (Kronos GetZero rule)"""
    f = float(v)
    if f == 0:
        return 'int("0")'
    if f == int(f) and abs(f) < 1e9:
        return str(int(f))
    return ("%.4f" % f).rstrip("0").rstrip(".")


def gstr(s):
    return '"' + str(s).replace("\\", "\\\\").replace('"', "'") + '"'


def safe_key(key):
    k = re.sub(r"[^A-Za-z0-9_]", "_", str(key or "map")).lower()
    return k if k[:1].isalpha() else "m_" + k


def load(path=None):
    with open(path or DATA_JSON, encoding="utf-8") as fh:
        return json.load(fh)


def compile_check(gsc_text, name="map_mood_test", usings=()):
    """compile a standalone test file: returns dict(ok, bytes, getzero, log). Uses acts -t gscc -g bo7_19 -p pc, then
    gscd -a and counts GetZero. Skips (ok None) when acts.exe is missing."""
    res = {"ok": None, "bytes": 0, "getzero": None, "log": ""}
    if not os.path.isfile(ACTS):
        res["log"] = "acts.exe not found: " + ACTS
        return res
    work = tempfile.mkdtemp(prefix="bw_mood_")
    src = os.path.join(work, name + ".gsc")
    head = "".join("#using %s;\n" % u for u in usings)
    # a tiny autoexec so the test file is a complete script; it never runs (test file only)
    with open(src, "w", encoding="utf-8") as fh:
        fh.write(head + "\n" + gsc_text + "\n")
    base = os.path.join(work, name)
    try:
        p = subprocess.run([ACTS, "-t", "gscc", "-g", "bo7_19", "-p", "pc", "-o", base, src], cwd=os.path.dirname(ACTS),
                           capture_output=True, text=True, errors="replace", timeout=180, creationflags=NOWIN)
        res["log"] = ((p.stdout or "") + (p.stderr or ""))[-1500:]
        gscc = base + ".gscc"
        if p.returncode != 0 or not os.path.isfile(gscc):
            res["ok"] = False
            return res
        res["bytes"] = os.path.getsize(gscc)
        asm = base + "_asm"
        subprocess.run([ACTS, "-t", "gscd", "-a", "-o", asm, gscc], cwd=os.path.dirname(ACTS), capture_output=True,
                       text=True, errors="replace", timeout=180, creationflags=NOWIN)
        zero, files = 0, 0
        for root, _d, fs in os.walk(asm):
            for fn in fs:
                files += 1
                with open(os.path.join(root, fn), encoding="utf-8", errors="replace") as fh:
                    zero += len(re.findall(r"\bGetZero\b", fh.read()))
        res["getzero"] = zero if files else None
        res["ok"] = files > 0 and zero == 0
        res["src"] = src
    except (OSError, subprocess.SubprocessError) as e:
        res["ok"] = False
        res["log"] = str(e)
    return res


# ------------------------------------------------------------------------------------------------- data
def presets(data=None):
    return (data or load()).get("presets", {})


def preset_for_map(map_key, data=None):
    """the preset NAME for a map key (longest prefix in data['maps']), or None"""
    data = data or load()
    best, name = "", None
    for pfx, p in data.get("maps", {}).items():
        if pfx.startswith("_"):
            continue
        if str(map_key).lower().startswith(pfx.lower()) and len(pfx) > len(best):
            best, name = pfx, p
    return name


def resolve(preset_or_map, data=None):
    """(preset name, preset dict) from a preset name or a map key"""
    data = data or load()
    ps = presets(data)
    if preset_or_map in ps:
        return preset_or_map, ps[preset_or_map]
    n = preset_for_map(preset_or_map, data)
    if n and n in ps:
        return n, ps[n]
    raise KeyError("no mood preset for " + str(preset_or_map))


def validate(data=None):
    """[(level, where, text)]; level = error | warn | info"""
    data = data or load()
    out = []
    ps = presets(data)
    for name, p in ps.items():
        w = "preset " + name
        if not re.match(r"^[a-z0-9_]+$", name):
            out.append(("error", w, "preset names are lower case a-z 0-9 _"))
        if not any(k in p for k in EMITTED):
            out.append(("warn", w, "no emitted setting (bank / vision / sun / sundir / pfx): the block does nothing"))
        if "sun" in p:
            s = p["sun"]
            if not (isinstance(s, list) and len(s) == 4 and all(isinstance(x, (int, float)) for x in s)):
                out.append(("error", w, "sun must be [r, g, b, intensity]"))
            elif not all(0 <= x <= 1 for x in s[:3]) or not 0 <= s[3] <= 2:
                out.append(("error", w, "sun colour 0..1 and intensity 0..2"))
            out.append(("info", w, "sun has no proven restore (Forge: needs a relaunch); restore re-applies the bank (guess)"))
        if "sundir" in p and not (isinstance(p["sundir"], list) and len(p["sundir"]) == 2):
            out.append(("error", w, "sundir must be [pitch, yaw]"))
        if "bank" in p:
            if not isinstance(p["bank"], dict) or not p["bank"]:
                out.append(("error", w, "bank must be {host_map: 1-8}"))
            else:
                for h, b in p["bank"].items():
                    if not (isinstance(b, int) and 1 <= b <= 8):
                        out.append(("error", w, "bank for %s must be 1-8" % h))
                    if not re.match(r"^zm_sat_\w+$", h):
                        out.append(("warn", w, "bank host %s is not a zm_sat_* map name" % h))
        for k in ("vision", "pfx"):
            if k in p and not re.match(r"^[a-z0-9_]+$", str(p[k])):
                out.append(("error", w, "%s name must be lower case a-z 0-9 _" % k))
        for k in EMITTED:
            if k in p and "unverified" in str(p.get(k + "_status", "value_unverified")):
                out.append(("info", w, "%s value not yet seen in game" % k))
        for k in (p.get("wish") or {}):
            out.append(("info", w, "wish '%s' is not emitted (%s)" % (k, data.get("settings", {}).get(k, {}).get("status", "not_available"))))
    for pfx, n in data.get("maps", {}).items():
        if not pfx.startswith("_") and n not in ps:
            out.append(("error", "maps " + pfx, "unknown preset " + str(n)))
    return out


# ------------------------------------------------------------------------------------------------- GSC
def gsc_usings(preset, data=None):
    _n, p = resolve(preset, data) if isinstance(preset, str) else (None, preset)
    u = []
    if "bank" in p or "sun" in p:  # the sun restore re-applies the bank too
        u.append(USING_BANK)
    if "vision" in p:
        u.append(USING_VISION)
    return u


def _fmt(v):
    return ("%.3f" % float(v)).rstrip("0").rstrip(".") or "0"


def gsc_for(preset, key, data=None, log_fn=None):
    """the GSC block for one pack: function gp_<key>_mood(on). preset = name, map key or a preset dict.
    Status lines (12-01 proof): one line on apply, on restore and when the A/B switch holds the mood off, through the
    pack's own gp_<key>_log("mood", ...) -> dvar geo_<key>_dbg "geo <key> mood: <preset> applied (...)" + store file
    kronos\\geo_port_dbg (key <key>.mood). log_fn = another log function name taking (gate, msg) (tests).
    A/B switch, read every call: bw_mood_off "1" (all maps) or bw_mood_<key> "0" (this map) = mood off / restored."""
    name, p = resolve(preset, data) if isinstance(preset, str) else ("custom", preset)
    sk = safe_key(key)
    k = "gp_%s_m" % sk           # field prefix
    fn = "gp_%s_mood" % sk
    log = log_fn or "gp_%s_log" % sk
    z = k + "z"
    sw = "bw_mood_%s" % sk
    L = ["// MOOD %s (tools\\map_mood.py, data\\map_moods.json): call %s(level.gp_%s_want) from the pack tick." % (name, fn, sk),
         "// 1 = apply once + keep vision / screen fx on new players, 0 = restore once. Generated - do not edit by hand.",
         "// A/B: dvar bw_mood_off 1 (all maps) or %s 0 = off. Logs geo_%s_dbg 'mood: ...' on every change." % (sw, sk),
         "%s(on)" % fn, "{",
         "    level.%sw = on;" % k,
         "    if (!isdefined(level.%sd))" % k, "    {",
         "        level.%s = int(\"0\");" % z,
         "        level.%sd = level.%s;" % (k, z),
         "        level.%so = level.%s;" % (k, z),
         "        level.%sb = level.%s;" % (k, z), "    }",
         # ---- A/B switch
         "    level.%sx = \"\";" % k,
         "    if (getdvar(@\"bw_mood_off\", \"\") == \"1\")", "    {", "        level.%sx = \"bw_mood_off 1\";" % k, "    }",
         "    else if (getdvar(@\"%s\", \"\") == \"0\")" % sw, "    {", "        level.%sx = \"%s 0\";" % (k, sw), "    }",
         "    if (level.%sx != \"\" && level.%sw == 1)" % (k, k), "    {",
         "        level.%sw = level.%s;" % (k, z),
         "        if (level.%sd != 1 && level.%so != 1)" % (k, k), "        {",
         "            level.%so = 1;" % k,
         "            %s(\"mood\", %s + \" held OFF by \" + level.%sx + \" (A/B: no mood, host \" + level.script + \")\");" % (log, gstr(name), k),
         "        }", "    }",
         "    else if (level.%sx == \"\")" % k, "    {", "        level.%so = level.%s;" % (k, z), "    }"]
    has_bank_call = "bank" in p or "sun" in p
    per_player = "vision" in p or "pfx" in p
    # ---- apply
    L += ["    if (level.%sw == 1 && level.%sd != 1)" % (k, k), "    {", "        level.%sd = 1;" % k,
          "        level.%so = level.%s;" % (k, z),
          "        level.%st = \"\";" % k]
    if has_bank_call:
        L += ["        level.%sb = level.%s;" % (k, z),
              "        if (isdefined(level.lighting_pbg) && isdefined(level.lighting_pbg.var_615390b82c6a4a3a))", "        {",
              "            level.%sb = level.lighting_pbg.var_615390b82c6a4a3a + 1;" % k, "        }"]
    if "bank" in p:
        L.append("        level.%sn = level.%s;" % (k, z))
        for i, (host, b) in enumerate(sorted(p["bank"].items())):
            L += ["        %sif (level.%sb >= 1 && (\"\" + level.script) == %s)" % ("else " if i else "", k, gstr(host)),
                  "        {", "            lighting_pbg::function_eaa082ab7b0c93a8(%s, 2);" % gnum(b),
                  "            level.%sn = %s;" % (k, gnum(b)), "        }"]
        L += ["        if (level.%sn >= 1)" % k, "        {",
              "            level.%st = \"bank \" + level.%sn + \" (was \" + (level.%sb - 1) + \")\";" % (k, k, k), "        }",
              "        else", "        {",
              "            level.%st = \"bank none (host has no lighting_pbg bank for this preset)\";" % k, "        }"]
    else:
        L.append("        level.%st = \"bank -\";" % k)
    L.append("        level.%st = level.%st + \", vision %s, sun %s, sundir %s, pfx %s\";" % (
        k, k, p.get("vision", "-"),
        " ".join(_fmt(x) for x in p["sun"]) if "sun" in p else "-",
        " ".join(_fmt(x) for x in p["sundir"]) if "sundir" in p else "-",
        p.get("pfx", "-")))
    if "sun" in p:
        L.append("        setsuncolorandintensity(%s);" % ", ".join(gnum(x) for x in p["sun"]))
    if "sundir" in p:
        L.append("        setsundirection(anglestoforward((%s, %s, level.%s)));" % (gnum(p["sundir"][0]), gnum(p["sundir"][1]), z))
    L.append("        %s(\"mood\", %s + \" applied (\" + level.%st + \", host \" + level.script + \")\");" % (log, gstr(name), k))
    L.append("    }")
    # ---- restore
    L += ["    else if (level.%sw != 1 && level.%sd == 1)" % (k, k), "    {", "        level.%sd = level.%s;" % (k, z)]
    if "sundir" in p:
        L.append("        resetsundirection();")
    if has_bank_call:
        L += ["        if (level.%sb >= 1)" % k, "        {",
              "            lighting_pbg::function_eaa082ab7b0c93a8(level.%sb, 1);" % k, "        }"]
    L.append("        level.%st = \"pack off\";" % k)
    L += ["        if (level.%sx != \"\")" % k, "        {", "            level.%st = level.%sx;" % (k, k), "        }"]
    if has_bank_call:
        L += ["        level.%sr = \"no bank to restore\";" % k,
              "        if (level.%sb >= 1)" % k, "        {",
              "            level.%sr = \"bank back to \" + (level.%sb - 1);" % (k, k), "        }"]
    L.append("        %s(\"mood\", %s + \" restored by \" + level.%st + \" (%s, host \" + level.script + \")\");" % (
        log, gstr(name), k,
        ", ".join(x for x in [
            "\" + level.%sr + \"" % k if has_bank_call else "",
            "vision cleared" if "vision" in p else "", "pfx ended" if "pfx" in p else "",
            "sundir reset" if "sundir" in p else "",
            "sun has no proven restore" if "sun" in p else ""] if x)))
    if per_player:
        L += ["        if (isdefined(level.players))", "        {",
              "            for (level.%si = level.%s; level.%si < level.players.size; level.%si++)" % (k, z, k, k), "            {",
              "                level.%sp = level.players[level.%si];" % (k, k),
              "                if (isdefined(level.%sp) && isdefined(level.%sp.%sv))" % (k, k, k), "                {"]
        if "vision" in p:
            L.append("                    zm_lighting_visionset::function_1fb92966f89cb47e(level.%sp, undefined);" % k)
        if "pfx" in p:
            L.append("                    pbgpostfxbundleend(level.%sp, %s);" % (k, gstr(p["pfx"])))
        L += ["                    level.%sp.%sv = undefined;" % (k, k), "                }", "            }", "        }"]
    L.append("    }")
    # ---- keep (new / joining players)
    if per_player:
        L += ["    if (level.%sd != 1 || !isdefined(level.players))" % k, "    {", "        return;", "    }",
              "    for (level.%si = level.%s; level.%si < level.players.size; level.%si++)" % (k, z, k, k), "    {",
              "        level.%sp = level.players[level.%si];" % (k, k),
              "        if (isdefined(level.%sp) && isplayer(level.%sp) && !isbot(level.%sp) && !isdefined(level.%sp.%sv))" % (k, k, k, k, k),
              "        {"]
        if "vision" in p:
            L.append("            zm_lighting_visionset::function_1fb92966f89cb47e(level.%sp, %s);" % (k, gstr(p["vision"])))
        if "pfx" in p:
            L.append("            pbgpostfxbundlestart(level.%sp, %s);" % (k, gstr(p["pfx"])))
        L += ["            level.%sp.%sv = 1;" % (k, k), "        }", "    }"]
    L.append("}")
    return "\n".join(L) + "\n"


def gsc_test_file(preset, key="test", data=None):
    """a standalone file that calls the block (for the compile check only, never installed)"""
    sk = safe_key(key)
    # stand-in for the pack's own gp_<key>_log (bo3_room_to_bo7_geo.py template), same dvar line
    stub = ("\ngp_%s_log(gate, msg)\n{\n    setdvar(@\"geo_%s_dbg\", \"geo %s \" + gate + \": \" + msg);\n}\n" % (sk, sk, sk))
    return gsc_for(preset, key, data) + stub + (
        "\ngp_%s_mood_testcall()\n{\n    gp_%s_mood(1);\n    gp_%s_mood(int(\"0\"));\n}\n" % (sk, sk, sk))


def check(names=None, data=None):
    data = data or load()
    rows = []
    for n in names or sorted(presets(data)):
        txt = gsc_test_file(n, "mood_" + n, data)
        r = compile_check(txt, "mood_" + n, gsc_usings(n, data))
        r.update({"preset": n, "src_bytes": len(gsc_for(n, "imp_mustafar_m_lf_v2", data).encode())})
        rows.append(r)
    return rows


def main(argv):
    if not argv or argv[0] in ("-h", "--help", "help"):
        print(__doc__)
        return 0
    data = load()
    cmd = argv[0]
    if cmd == "list":
        inv = {}
        for pfx, n in data.get("maps", {}).items():
            if not pfx.startswith("_"):
                inv.setdefault(n, []).append(pfx)
        for n, p in presets(data).items():
            print("%-24s %-52s maps: %s" % (n, p.get("title", ""), ", ".join(inv.get(n, [])) or "-"))
        return 0
    if cmd == "show" and len(argv) >= 2:
        n, p = resolve(argv[1], data)
        print(json.dumps({n: p}, indent=2))
        print("usings:", gsc_usings(n, data))
        print(gsc_for(n, argv[1] if argv[1] not in presets(data) else "imp_example", data))
        return 0
    if cmd == "check":
        bad = 0
        for lv, w, t in validate(data):
            if lv != "info":
                print("%-5s %s: %s" % (lv.upper(), w, t))
            bad += lv == "error"
        names = [a for a in argv[1:] if not a.startswith("-")] or None
        for r in check(names, data):
            print("%-24s compile %s  gscc %5d B  GetZero %s  source %d B%s" % (
                r["preset"], {True: "OK", False: "FAIL", None: "SKIP"}[r["ok"]], r["bytes"], r["getzero"], r["src_bytes"],
                "" if r["ok"] else "\n   " + r["log"].strip().replace("\n", "\n   ")))
            bad += r["ok"] is False
        return 1 if bad else 0
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
