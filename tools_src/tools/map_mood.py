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
    check [--all | preset ...]   validate the data, compile each block with acts (gscc bo7) and count GetZero (gscd -a)
    amb-patch <loader.gsc> [out.gsc] [--key=imp_startroom]
                                 replace the mood block of an already built loader / start-room bundle with the current
                                 one (incl. AMBIENCE); make_startroom.py builds pick it up by themselves

AMBIENCE (12-01, preset "amb" in the data; see gsc_amb): BO7 fx + sound aliases round the room for the pack keys in
amb.keys (Starting Room: imp_startroom, Mustafar on zm_sat_mantis). Dvars bw_sr_amb 0 = off, bw_sr_amb_cap,
bw_sr_amb_refresh, geo_<key>_amb_z (z lift; level.gp_<key>_padz is added too); status bw_sr_amb_st + geo_<key>_dbg.
"""
import json
import os
import re
import subprocess
try:  # ACTS-LOCK-TESTS-289: acts.exe runs under the shared acts lock (bw_acts_lock); other commands pass through
    from bw_acts_lock import subprocess_run as _acts_run
except ImportError:  # pragma: no cover - tool copied without bw_acts_lock: old behaviour
    _acts_run = subprocess.run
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
    """compile a standalone test file: returns dict(ok, bytes, getzero, log). Uses acts -t gscc -g bo7 -p pc, then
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
        p = _acts_run([ACTS, "-t", "gscc", "-g", "bo7", "-p", "pc", "-o", base, src], cwd=os.path.dirname(ACTS),
                           capture_output=True, text=True, errors="replace", timeout=180, creationflags=NOWIN)
        res["log"] = ((p.stdout or "") + (p.stderr or ""))[-1500:]
        gscc = base + ".gscc"
        if p.returncode != 0 or not os.path.isfile(gscc):
            res["ok"] = False
            return res
        res["bytes"] = os.path.getsize(gscc)
        asm = base + "_asm"
        _acts_run([ACTS, "-t", "gscd", "-a", "-o", asm, gscc], cwd=os.path.dirname(ACTS), capture_output=True,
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
    amb = amb_for(p, sk)
    if amb:                      # 12-01 ambience: the mood body becomes _mood1, _mood(on) = mood1 + amb (see gsc_amb)
        fn = "gp_%s_mood1" % sk
    z = k + "z"
    sw = "bw_mood_%s" % sk
    L = ["// MOOD %s (tools\\map_mood.py, data\\map_moods.json): call gp_%s_mood(level.gp_%s_want) from the pack tick." % (name, sk, sk),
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
    if amb:
        L += ["", "gp_%s_mood(on)" % sk, "{", "    gp_%s_mood1(on);" % sk,
              "    gp_%s_amb(level.%sw);" % (sk, k), "}", "", gsc_amb(name, amb, sk, log).rstrip("\n")]
    return "\n".join(L) + "\n"


# ------------------------------------------------------------------------------------------------- AMBIENCE (12-01)
# preset["amb"] (data\map_moods.json): looped / random BO7 fx + BO7 sound aliases round an imported room, placed in
# the room's own BO3 frame (offsets from amb["anchor_bo3"] = the loader's anchor point) and turned / moved exactly
# like the loader's tiles: world = level.gp_<key>_base + yaw-turn(dx, dy) + (0, 0, dz + zoff), yaw = dvar
# geo_<key>_yaw, zoff = dvar geo_<key>_amb_z (+ level.gp_<key>_padz when a pad-lift sets it). When base / yaw / zoff
# change (pad lift, re-anchor) everything is re-placed. Emitted only for the pack keys in amb["keys"].
# Runs in its OWN thread (an fx name this host does not load just gives undefined = skipped and reported; if
# anything in it fails, only the ambience stops, never the loader tick). Switch: dvar amb["switch"] (default
# bw_sr_amb; "0" = off, anything else = on). Status: dvar amb["status"] + gp_<key>_log("amb", ...) -> geo_<key>_dbg.
AMB_LOOPED = ("fire", "glow", "smoke")     # kinds kept alive (looped playfx handles, refreshed)
AMB_RANDOM = ("erupt", "spark")            # kinds fired at random intervals (one-shot playfx [+ sound])
# 12-01 claude-sr-front: amb["lamps"] = {"fx": name, "cap": 8, "spots": [{"at": [x, y], "dz": z}]} = LOOPED lamp glows
# (BO3 wall / gantry lamp spots) with their OWN cap (dvar <switch>_lamps, default lamps.cap, hard max 8), not counted in
# the fire / glow cap; rows kind "lamp" after the spots.
AMB_LAMP_MAX = 8


def amb_lamps(a):
    """-> (fx name or None, cap, [(dx, dy, dz)]) of amb["lamps"] (at most AMB_LAMP_MAX rows)"""
    lc = a.get("lamps") if isinstance(a.get("lamps"), dict) else None
    if not lc or not lc.get("fx") or not lc.get("spots"):
        return None, 0, []
    ax, ay = float(a["anchor_bo3"][0]), float(a["anchor_bo3"][1])
    cap = max(0, min(AMB_LAMP_MAX, int(lc.get("cap", AMB_LAMP_MAX))))
    rows = [(round(float(sp["at"][0]) - ax), round(float(sp["at"][1]) - ay), round(float(sp.get("dz", 0))))
            for sp in lc["spots"][:cap]]
    return lc["fx"], cap, rows


def amb_for(p, sk):
    a = p.get("amb") if isinstance(p, dict) else None
    if not a or not isinstance(a, dict):
        return None
    keys = [safe_key(x) for x in a.get("keys", [])]
    return a if sk in keys else None


def amb_rows(a):
    """[(kind, dx, dy, dz)] from the data spots (BO3 frame) relative to anchor_bo3"""
    ax, ay = float(a["anchor_bo3"][0]), float(a["anchor_bo3"][1])
    out = []
    for s in a.get("spots", []):
        out.append((s["kind"], round(float(s["at"][0]) - ax), round(float(s["at"][1]) - ay), round(float(s.get("dz", 0)))))
    for dx, dy, dz in amb_lamps(a)[2]:
        out.append(("lamp", dx, dy, dz))
    return out


def gsc_amb(name, a, sk, log):
    K = "gp_%s" % sk
    A = "level.gp_%s_amb" % sk
    sw = a.get("switch", "bw_sr_amb")
    st = a.get("status", "bw_sr_amb_st")
    fx = dict(a.get("fx", {}))
    lfx, lcap, lrows = amb_lamps(a)
    if lfx and lrows:
        fx["lamp"] = lfx
    snd = a.get("sound", {})
    rows = amb_rows(a)
    kinds = [k for k in AMB_LOOPED + AMB_RANDOM + ("lamp",) if k in fx]
    ivl = a.get("intervals", {})
    cap = int(a.get("cap", 12))
    ref = float(a.get("refresh", 10))
    # 12-01 (claude-mus-audio): sound.loop_every S > 0 = the loop alias is a one-shot REPLACEMENT clip (Kronos can only
    # replace stock aliases; no unused stock *_lp alias exists on mantis), so the run thread re-plays it at the loop spot
    # every S s (0.5 s ticks; the clip is a bit longer than S with equal-power fades = crossfade) instead of playloopsound.
    lev = float(snd.get("loop_every", 0) or 0) if snd.get("loop") else 0.0
    lev_ticks = max(1, int(round(lev * 2))) if lev > 0 else 0
    L = ["// AMBIENCE %s (tools\\map_mood.py gsc_amb, data\\map_moods.json presets.%s.amb): %d spots in the room's BO3 frame"
         % (name, name, len(rows)),
         "// fx %s; loop sound %s; random sounds %s." % (", ".join("%s=%s" % (k, fx[k]) for k in kinds),
                                                          snd.get("loop", "-"), "/".join(snd.get("erupt", [])) or "-"),
         "// Dvars: %s 0 = off | %s_cap N looped fx (default %d) | %s_refresh S (default %g, 0 = never) | geo_%s_amb_z Z lift."
         % (sw, sw, cap, sw, ref, sk),
         "// Status: dvar %s + geo_%s_dbg 'amb: ...'. Own thread; Kronos rules: no literal 0, level fields only." % (st, sk),
         "%s_amb(on)" % K, "{",
         "    if (!isdefined(%s_live))" % A, "    {",
         '        %s_live = int("0");' % A, '        %s_want = int("0");' % A, '        %s_lwhy = "";' % A, "    }",
         '    %s_want = int("0");' % A,
         '    %s_why = "";' % A,
         "    if (on != 1)", "    {", '        %s_why = "mood off for this variant / A-B switch";' % A, "    }",
         '    else if (getdvar(@"%s", "1") == "0")' % sw, "    {", '        %s_why = "%s 0";' % (A, sw), "    }"]
    hosts = a.get("hosts") or []
    if hosts:
        cond = " && ".join('("" + level.script) != %s' % gstr(h) for h in hosts)
        L += ["    else if (!isdefined(level.script) || (%s))" % cond, "    {",
              '        %s_why = "host " + level.script + " has no ambience spots (%s only)";' % (A, " ".join(hosts)), "    }"]
    L += ["    else if (!isdefined(level.%s_anchored) || level.%s_anchored != 1 || !isdefined(level.%s_base))" % (K, K, K),
          "    {", '        %s_why = "waiting for the room anchor";' % A, "    }",
          "    else", "    {", '        %s_want = int("1");' % A, "    }",
          "    if (%s_want == 1 && %s_live != 1)" % (A, A), "    {",
          '        %s_live = int("1");' % A, '        %s_lwhy = "";' % A,
          "        level thread %s_amb_run();" % K, "    }",
          "    else if (%s_want != 1 && %s_live != 1 && %s_why != %s_lwhy)" % (A, A, A, A), "    {",
          "        %s_lwhy = %s_why;" % (A, A),
          '        setdvar(@"%s", "off: " + %s_why);' % (st, A),
          "    }", "}", "",
          # ---- rows
          "%s_amb_rows()" % K, "{", "    r = [];"]
    for kind, dx, dy, dz in rows:
        L.append('    r[r.size] = "%s|%d|%d|%d";' % (kind, dx, dy, dz))
    L += ["    return r;", "}", "",
          # ---- place: world positions for every row (same transform as the loader's tiles)
          "%s_amb_place()" % K, "{",
          '    %s_moved = int("0");' % A,
          "    if (!isdefined(level.%s_base))" % K, "    {", "        return;", "    }",
          '    %s_ry = float(getdvar(@"geo_%s_yaw", "0"));' % (A, sk),
          '    %s_zo = float(getdvar(@"geo_%s_amb_z", "0"));' % (A, sk),
          "    if (isdefined(level.%s_padz))" % K, "    {", "        %s_zo = %s_zo + level.%s_padz;" % (A, A, K), "    }",
          "    %s_c = cos(%s_ry);" % (A, A), "    %s_s = sin(%s_ry);" % (A, A),
          "    %s_b = level.%s_base;" % (A, K),
          '    %s_sig = "" + int(%s_b[int("0")]) + " " + int(%s_b[1]) + " " + int(%s_b[2]) + " " + int(%s_ry) + " " + int(%s_zo);'
          % (A, A, A, A, A, A),
          '    %s_moved = int("0");' % A,
          "    if (%s_sig == %s_lsig)" % (A, A), "    {", "        return;", "    }",
          "    %s_lsig = %s_sig;" % (A, A), '    %s_moved = int("1");' % A,
          "    %s_pos = [];" % A, "    %s_kind = [];" % A,
          "    for (%s_i = int(\"0\"); %s_i < %s_rows.size; %s_i++)" % (A, A, A, A), "    {",
          '        %s_f = strtok(%s_rows[%s_i], "|");' % (A, A, A),
          "        %s_dx = float(%s_f[1]);" % (A, A), "        %s_dy = float(%s_f[2]);" % (A, A),
          "        %s_dz = float(%s_f[3]) + %s_zo;" % (A, A, A),
          '        %s_kind[%s_kind.size] = %s_f[int("0")];' % (A, A, A),
          "        %s_pos[%s_pos.size] = %s_b + (%s_dx * %s_c - %s_dy * %s_s, %s_dx * %s_s + %s_dy * %s_c, %s_dz);"
          % (A, A, A, A, A, A, A, A, A, A, A, A),
          "    }"]
    if snd.get("loop"):
        L += ["    if (isdefined(%s_snde))" % A, "    {", "        %s_snde stoploopsound();" % A,
              "        %s_snde delete();" % A, "    }",
              "    %s_snde = undefined;" % A,
              "    for (%s_i = int(\"0\"); %s_i < %s_pos.size; %s_i++)" % (A, A, A, A), "    {",
              '        if (%s_kind[%s_i] == "loop" && !isdefined(%s_snde))' % (A, A, A), "        {",
              '            %s_snde = spawn("script_model", %s_pos[%s_i]);' % (A, A, A),
              "            if (isdefined(%s_snde))" % A, "            {",
              '                %s_snde.bw_ours = int("1");' % A,
              '                %s_snde setmodel("tag_origin");' % A,
              "                %s_snde playloopsound(%s);" % (A, gstr(snd["loop"])) if not lev else
              "                %s_tls = int(\"0\");" % A,     # 12-01 loop_every: re-trigger from the run thread
              "            }", "        }", "    }"]
    L += ["}", "",
          # ---- (re)start the looped fx: new handles first, then kill the old ones (no gap)
          "%s_amb_loops()" % K, "{",
          '    %s_cap = getdvarint(@"%s_cap", %s);' % (A, sw, gnum(cap)),
          "    %s_old = %s_h;" % (A, A), "    %s_h = [];" % A,
          '    %s_nlp = int("0");' % A, '    %s_nlm = int("0");' % A]
    if "lamp" in fx:
        L += ['    %s_lcap = getdvarint(@"%s_lamps", %s);' % (A, sw, gnum(lcap)),
              "    if (%s_lcap > %s)" % (A, gnum(AMB_LAMP_MAX)), "    {", "        %s_lcap = %s;" % (A, gnum(AMB_LAMP_MAX)), "    }"]
    L += ["    for (%s_i = int(\"0\"); %s_i < %s_pos.size; %s_i++)" % (A, A, A, A), "    {",
          "        %s_fx = undefined;" % A]
    if "lamp" in fx:
        L += ['        if (%s_kind[%s_i] == "lamp")' % (A, A), "        {",
              "            if (%s_nlm < %s_lcap)" % (A, A), "            {",
              "                %s_fx = %s_f_lamp;" % (A, A), "                %s_nlm = %s_nlm + 1;" % (A, A),
              "            }", "        }",
              "        else if (%s_nlp < %s_cap)" % (A, A), "        {"]
    else:
        L += ["        if (%s_nlp < %s_cap)" % (A, A), "        {"]
    first = True
    for k in AMB_LOOPED:
        if k in fx:
            L += ['            %sif (%s_kind[%s_i] == "%s")' % ("" if first else "else ", A, A, k), "            {",
                  "                %s_fx = %s_f_%s;" % (A, A, k), "            }"]
            first = False
    L += ["            if (isdefined(%s_fx))" % A, "            {", "                %s_nlp = %s_nlp + 1;" % (A, A),
          "            }", "        }"]
    L += ["        if (isdefined(%s_fx))" % A, "        {",
          "            %s_hh = playfx(%s_fx, %s_pos[%s_i], undefined, undefined, undefined, undefined, 1);" % (A, A, A, A),
          "            if (isdefined(%s_hh))" % A, "            {", "                %s_h[%s_h.size] = %s_hh;" % (A, A, A),
          "            }", "        }", "    }",
          "    %s_amb_kill(%s_old);" % (K, A), "}", "",
          "%s_amb_kill(hl)" % K, "{",
          "    if (!isdefined(hl))", "    {", "        return;", "    }",
          "    for (%s_ki = int(\"0\"); %s_ki < hl.size; %s_ki++)" % (A, A, A), "    {",
          "        if (isdefined(hl[%s_ki]))" % A, "        {", "            killfx(hl[%s_ki]);" % A, "        }", "    }", "}", "",
          # ---- one random burst of a kind (+ a sound)
          "%s_amb_burst(kind, fx)" % K, "{",
          "    %s_bn = [];" % A,
          "    for (%s_bi = int(\"0\"); %s_bi < %s_pos.size; %s_bi++)" % (A, A, A, A), "    {",
          "        if (%s_kind[%s_bi] == kind)" % (A, A), "        {", "            %s_bn[%s_bn.size] = %s_bi;" % (A, A, A),
          "        }", "    }",
          "    if (%s_bn.size < 1)" % A, "    {", "        return;", "    }",
          "    %s_bp = %s_pos[%s_bn[randomint(%s_bn.size)]];" % (A, A, A, A),
          "    if (isdefined(fx))", "    {", "        playfx(fx, %s_bp);" % A, "    }"]
    es = snd.get("erupt", [])
    ss = snd.get("spark", [])
    for kind, lst in (("erupt", es), ("spark", ss)):
        if not lst:
            continue
        L += ['    if (kind == "%s")' % kind, "    {", "        %s_si = randomint(%d);" % (A, len(lst))]
        for i, s in enumerate(lst):
            L += ["        %sif (%s_si == %s)" % ("" if i == 0 else "else ", A, gnum(i)), "        {",
                  "            playsoundatpos(%s_bp, %s);" % (A, gstr(s)), "        }"]
        L.append("    }")
    L += ["    %s_nb = %s_nb + 1;" % (A, A), "}", ""]
    # ---- the thread
    def rnd(kind, d_lo, d_hi):
        lo, hi = ivl.get(kind, [d_lo, d_hi])
        lo2, hi2 = max(1, int(round(float(lo) * 2))), max(1, int(round(float(hi) * 2)))
        return "%d + randomint(%d)" % (lo2, max(1, hi2 - lo2 + 1))
    L += ["%s_amb_run()" % K, "{",
          '    %s_nb = int("0");' % A, "    %s_h = [];" % A, '    %s_sig = "";' % A, '    %s_lsig = "-";' % A,
          '    %s_tls = int("0");' % A,
          "    %s_rows = %s_amb_rows();" % (A, K)]
    for k in kinds:
        L.append("    %s_f_%s = loadfxasset(%s);" % (A, k, gstr(fx[k])))
    L.append('    %s_fxst = "";' % A)
    for k in kinds:
        L += ["    if (isdefined(%s_f_%s))" % (A, k), "    {", '        %s_fxst = %s_fxst + " %s ok";' % (A, A, k), "    }",
              "    else", "    {", '        %s_fxst = %s_fxst + " %s MISSING";' % (A, A, k), "    }"]
    L += ['    %s_n = int("0");' % A, '    %s_tref = int("0");' % A,
          '    %s_rf = float(getdvar(@"%s_refresh", "%s"));' % (A, sw, _fmt(ref)),
          '    %s_cap = getdvarint(@"%s_cap", %s);' % (A, sw, gnum(cap)), '    %s_pos = [];' % A, '    %s_kind = [];' % A,
          "    %s_ter = %s;" % (A, rnd("erupt", 6, 14)), "    %s_tsp = %s;" % (A, rnd("spark", 3, 8)),
          "    while (%s_want == 1)" % A, "    {",
          "        %s_amb_place();" % K,
          "        if (%s_moved == 1)" % A, "        {",
          "            %s_amb_loops();" % K,
          '            %s_rf = float(getdvar(@"%s_refresh", "%s"));' % (A, sw, _fmt(ref)),
          "            %s_tref = %s_n + int(%s_rf * 2);" % (A, A, A),
          '            %s("amb", %s + " ambience on: " + %s_h.size + " looped fx (" + %s_nlm + " lamps) of " + %s_pos.size + " spots (cap " + %s_cap + "), fx" + %s_fxst + ", loop sound %s, base/yaw/z " + %s_sig + ", host " + level.script);'
          % (log, gstr(name), A, A, A, A, A, snd.get("loop", "-") + (" every %gs" % lev if lev else ""), A),
          "        }",
          '        else if (%s_rf > int("0") && %s_n >= %s_tref)' % (A, A, A), "        {",
          "            %s_amb_loops();" % K,
          '            %s_rf = float(getdvar(@"%s_refresh", "%s"));' % (A, sw, _fmt(ref)),
          "            %s_tref = %s_n + int(%s_rf * 2);" % (A, A, A),
          "        }"]
    if lev_ticks:
        L += ["        if (isdefined(%s_snde) && %s_n >= %s_tls)" % (A, A, A), "        {",
              "            playsoundatpos(%s_snde.origin, %s);" % (A, gstr(snd["loop"])),
              "            %s_tls = %s_n + %d;" % (A, A, lev_ticks), "        }"]
    if "erupt" in fx or es:
        L += ["        if (%s_n >= %s_ter)" % (A, A), "        {",
              '            %s_amb_burst("erupt", %s);' % (K, "%s_f_erupt" % A if "erupt" in fx else "undefined"),
              "            %s_ter = %s_n + %s;" % (A, A, rnd("erupt", 6, 14)), "        }"]
    if "spark" in fx or ss:
        L += ["        if (%s_n >= %s_tsp)" % (A, A), "        {",
              '            %s_amb_burst("spark", %s);' % (K, "%s_f_spark" % A if "spark" in fx else "undefined"),
              "            %s_tsp = %s_n + %s;" % (A, A, rnd("spark", 3, 8)), "        }"]
    L += ['        setdvar(@"%s", "on: " + %s_h.size + " looped fx, " + %s_nb + " bursts, fx" + %s_fxst + " (" + %s_sig + ")");'
          % (st, A, A, A, A),
          "        wait 0.5;", "        %s_n = %s_n + 1;" % (A, A), "    }",
          "    %s_amb_kill(%s_h);" % (K, A), "    %s_h = [];" % A,
          "    if (isdefined(%s_snde))" % A, "    {", "        %s_snde stoploopsound();" % A, "        %s_snde delete();" % A,
          "    }", "    %s_snde = undefined;" % A,
          '    %s_live = int("0");' % A, '    %s_lwhy = "";' % A,
          '    %s("amb", %s + " ambience off (" + %s_why + "), " + %s_nb + " bursts played");' % (log, gstr(name), A, A),
          "}"]
    return "\n".join(L) + "\n"


def amb_patch(bundle_path, key="imp_startroom", preset=None, out_path=None, data=None):
    """replace the mood block inside an already generated loader / bundle .gsc with the current gsc_for() output
    (incl. the ambience) - the same text make_startroom.merge() would paste (bank field renamed _mn -> _mbank).
    Returns the new text; writes out_path (default: in place)."""
    sk = safe_key(key)
    with open(bundle_path, encoding="utf-8") as fh:
        t = fh.read()
    start = t.find("// MOOD ")
    if start < 0:
        raise SystemExit("amb_patch: no '// MOOD' block in " + bundle_path)
    m = re.search(r"\n(gp_%s_sr_load\(\)|gp_%s_v\d+_)" % (sk, sk), t[start:])
    # the mood block ends where the next generated part starts (merge: mood text, then a blank line, then sr_load)
    end = start + m.start() if m else len(t)
    if not preset:
        mm = re.match(r"// MOOD (\w+) ", t[start:])
        preset = mm.group(1)
    new = gsc_for(preset, key, data)
    new = re.sub(r"(gp_%s)_mn\b" % sk, r"\1_mbank", new)
    t2 = t[:start] + new.rstrip("\n") + "\n" + t[end:]
    with open(out_path or bundle_path, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(t2)
    return t2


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
        for ak in ((presets(data)[n].get("amb") or {}).get("keys") or []):     # 12-01: + the ambience build
            txt = gsc_test_file(n, ak, data)
            r = compile_check(txt, "mood_amb_" + safe_key(ak), gsc_usings(n, data))
            r.update({"preset": n + " +amb " + ak, "src_bytes": len(gsc_for(n, ak, data).encode())})
            rows.append(r)
    return rows


def main(argv):
    if not argv or argv[0] in ("-h", "--help", "help"):
        print(__doc__)
        return 0
    if argv[0] == "apply" and len(argv) >= 3:  # upgrade #2: before data = load() (apply takes --data)
        try:
            import map_mood_apply as _APPLY
        except Exception as e:  # noqa: BLE001
            print("map_mood_apply.py is missing next to map_mood.py: %s" % e)
            return 2
        return _APPLY.main(["apply"] + argv[1:])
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
    if cmd == "amb-patch" and len(argv) >= 2:
        out = argv[2] if len(argv) >= 3 else None
        key = next((a.split("=", 1)[1] for a in argv if a.startswith("--key=")), "imp_startroom")
        out = None if (out or "").startswith("--") else out
        t = amb_patch(argv[1], key, None, out, data)
        print("amb-patch: %s -> %s (%d bytes)" % (argv[1], out or argv[1], len(t.encode())))
        return 0
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
