"""Mode Maker smoke test (main pc helper MODE MAKER, 11-29). Never touches the game or the live mod.

    E:\\bw_tools_build\\venv\\Scripts\\python.exe -I tools\\tests\\mode_maker_smoke.py [--keep]

Makes a sandbox (E:\\bw_tools_test\\modemaker\\<stamp>) with copies of data\\modes\\modes.json, the live
blackwing_native_modes_post.lua, every GSC script and the banner picture, then, through the real code path:
  1 Write to mod with the data as it is (puts the MODE MAKER markers in)
  2 ONE REAL EDIT: Hunt's description + Gun Gauntlet's XP multiplier 3 -> 4, Write to mod again
  3 the written Lua file passes lupa (loadstring) + runs with no new globals; it holds the new text / number;
    a backup folder with RESTORE.txt was made
  4 a bad value (bw_xp_mult 99) is refused (nothing written)
  5 a new mode from the Purge template with its rule set passes the strict check, Write to mod passes
  6 Test in BO7 switch: on --mode hunt writes the store file (mode / n / k / v), off removes it
  7 Undo (restore_last) puts the step-5 files back
  8 the window opens and closes (BW_MODEMAKER_AUTOCLOSE)
Prints PASS / FAIL lines and "SMOKE OK" / "SMOKE FAILED".
"""
import datetime
import json
import os
import re
import shutil
import subprocess
import sys

TOOLS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WB_LIVE = os.path.dirname(TOOLS)
MOD_LIVE = r"C:\BO7 Kronos\cod25\kronos\mods\blackwing_menu"
PY = sys.executable
fails = []


def check(name, ok, detail=""):
    print("%s %s%s" % ("PASS" if ok else "FAIL", name, (" - " + detail) if detail else ""), flush=True)
    if not ok:
        fails.append(name)


def main():
    stamp = datetime.datetime.now().strftime("%m%d_%H%M%S")
    sb = os.path.join(r"E:\bw_tools_test\modemaker", stamp)
    wb = os.path.join(sb, "workbench")
    kr = os.path.join(sb, "kronos")
    mod = os.path.join(kr, "mods", "blackwing_menu")
    os.makedirs(os.path.join(wb, "data", "modes"))
    os.makedirs(os.path.join(mod, "lua"))
    os.makedirs(os.path.join(mod, "images"))
    shutil.copy2(os.path.join(WB_LIVE, "data", "modes", "modes.json"), os.path.join(wb, "data", "modes"))
    shutil.copy2(os.path.join(WB_LIVE, "data", "modes", "rulesets.json"), os.path.join(wb, "data", "modes"))
    shutil.copy2(os.path.join(MOD_LIVE, "lua", "blackwing_native_modes_post.lua"), os.path.join(mod, "lua"))
    shutil.copytree(os.path.join(MOD_LIVE, "scripts"), os.path.join(mod, "scripts"),
                    ignore=shutil.ignore_patterns("compiled"))
    shutil.copy2(os.path.join(MOD_LIVE, "images", "blackwing_menu_banner.png"), os.path.join(mod, "images"))
    env = dict(os.environ, BW_MODEMAKER_WORKBENCH=wb, BW_MODEMAKER_KRONOS=kr, BW_MODEMAKER_BACKUP=os.path.join(sb, "backups"),
               BW_MODEMAKER_NO_ZIP="1")
    os.environ.update(env)
    sys.path.insert(0, TOOLS)
    import mode_build as MB
    data_p = os.path.join(wb, "data", "modes", "modes.json")
    lua_p = os.path.join(mod, "lua", "blackwing_native_modes_post.lua")
    check("sandbox paths used", MB.LUA_PATH == lua_p and MB.DATA_JSON == data_p, sb)

    def build(apply=True, data=None):
        cmd = [PY, "-I", os.path.join(TOOLS, "mode_build.py"), "build", "--stage", os.path.join(sb, "stage")]
        if data:
            cmd += ["--data", data]
        if apply:
            cmd.append("--apply")
        r = subprocess.run(cmd, capture_output=True, text=True, env=env, errors="replace")
        res = {}
        for ln in r.stdout.splitlines():
            if ln.startswith("RESULT "):
                res = json.loads(ln[7:])
        return res, r.stdout

    # 1 first write: markers
    res, out = build()
    check("1 first Write to mod (markers in)", res.get("ok") and res.get("applied"),
          "%d changed" % len(res.get("changed") or []) if res.get("ok") else out[-600:])
    lua1 = open(lua_p, encoding="utf-8").read()
    # 12-01: the live Lua is v1.5 now (any version from 1.4 has the markers)
    check("1 Lua has MODE MAKER markers + v1.4+", MB.BEGIN in lua1 and MB.END in lua1
          and re.search(r'version = "1\.([4-9]|\d\d)', lua1) is not None)

    # 2 one real edit
    d = json.load(open(data_p, encoding="utf-8"))
    hunt = next(m for m in d["modes"] if m["id"] == "hunt")
    gg = next(m for m in d["modes"] if m["id"] == "gungame")
    new_desc = "Battlefront Hunt (smoke edit): from round 5, every 5th round a huge Hunter chases one player for 90 s."
    hunt["description"] = new_desc
    gg["rules"]["bw_xp_mult"] = "4"
    edit_p = os.path.join(sb, "edit.json")
    json.dump(d, open(edit_p, "w", encoding="utf-8"), indent=2)
    res, out = build(data=edit_p)
    check("2 Write to mod with the edit", res.get("ok") and res.get("applied"), out[-600:] if not res.get("ok") else
          "backup " + str(res.get("backup")))
    lua2 = open(lua_p, encoding="utf-8").read()
    check("2 new description is in the Lua", MB.lua_str(new_desc) in lua2)
    check("2 Gun Gauntlet XP is 4 in the Lua", '{ "bw_xp_mult", "4" }' in lua2.split('title = "Gun Gauntlet"')[1][:800])
    check("2 modes.json saved with the edit",
          next(m for m in MB.load_data()["modes"] if m["id"] == "hunt")["description"] == new_desc)
    bk = res.get("backup") or ""
    check("2 backup folder + RESTORE.txt", os.path.isfile(os.path.join(bk, "RESTORE.txt")), bk)

    # 3 lupa on the written file itself
    e = MB.lua_syntax(lua2, "written")
    check("3 lupa syntax check of the written Lua", e is None, e or "%d bytes" % len(lua2))
    L = MB.lua_runtime()
    L.execute(MB.STUBS)
    before = set(L.eval(MB.GLOBALS_FN).values())
    err = L.eval("function(s) local f, e = loadstring(s); if not f then return e end; local ok, e2 = pcall(f); "
                 "if not ok then return tostring(e2) end end")(lua2)
    new = set(L.eval(MB.GLOBALS_FN).values()) - before
    check("3 written Lua runs, no new globals", err is None and not new, str(err or sorted(new)))
    modes, plain, tpl = MB.lua_tables(lua2[lua2.find(MB.BEGIN):lua2.find("\n", lua2.find(MB.END)) + 1])
    check("3 Lua block gives 10 modes back", len(modes) == 10 and modes[8]["desc"] == new_desc)

    # 4 bad value refused
    gg["rules"]["bw_xp_mult"] = "99"
    json.dump(d, open(edit_p, "w", encoding="utf-8"), indent=2)
    res, out = build(data=edit_p)
    check("4 bad value refused, nothing written", not res.get("ok") and open(lua_p, encoding="utf-8").read() == lua2,
          (res.get("errors") or ["?"])[0][:120])
    gg["rules"]["bw_xp_mult"] = "4"

    # 5 Purge template (12-25: every template must pass the strict check as it is)
    import mode_blocks as K
    pm = MB.new_mode(d, "purge", "Purge Protocol")
    rs = K.load_rulesets()  # the wizard makes the rule set too (sandbox copy)
    rs["rulesets"].append(K.template_ruleset("purge", pm["id"], pm["name"], pm["description"]))
    rs["rulesets"][-1]["ship"] = True
    K.save_rulesets(rs)
    d["modes"].append(pm)
    probs = [p for p in MB.validate(d) if p[1] == pm["id"] and p[0] == "ERROR"]
    check("5 Purge template passes the strict check", not probs, "; ".join(p[2][:80] for p in probs))
    json.dump(d, open(edit_p, "w", encoding="utf-8"), indent=2)
    res, out = build(data=edit_p)
    lua5 = open(lua_p, encoding="utf-8").read()
    gsc5 = open(MB.GSC_PATH, encoding="utf-8").read()  # 12-01: gsc_src since the GSC 64 LIMIT change (11-30)
    check("5 Write to mod with a 10th mode", res.get("ok") and "bw_zm_category_purge_protocol" in lua5
          and all(k + "|" in gsc5 for k in pm["rules"]), out[-500:] if not res.get("ok") else "index %s rows %s" % (pm["index"], pm["row_base"]))

    # 6 test switch
    sw = [PY, "-I", os.path.join(TOOLS, "modetest_switch.py")]
    r = subprocess.run(sw + ["on", "--mode", "hunt"], capture_output=True, text=True, env=env)
    store = os.path.join(kr, "blackwing_modetest", "settings.json")
    v = json.load(open(store, encoding="utf-8"))["values"] if os.path.isfile(store) else {}
    keys = {v.get("k%d" % i): v.get("v%d" % i) for i in range(1, int(v.get("n", "0")) + 1)}
    check("6 Test in BO7 on: store file", v.get("mode") == "hunt" and keys.get("bw_bf_hunt") == "1"
          and keys.get("bw_enabled") == "1" and keys.get("bw_speed") == "1.0", r.stdout.strip().splitlines()[0][:150])
    r = subprocess.run(sw + ["status"], capture_output=True, text=True, env=env)
    check("6 status says ON", "mode test   : ON" in r.stdout)
    subprocess.run(sw + ["off"], capture_output=True, text=True, env=env)
    check("6 off removes the store file", not os.path.exists(store))

    # 7 undo
    bdir, n = MB.restore_last(os.path.join(sb, "backups"))
    check("7 Undo restores the step-5 backup", bdir and open(lua_p, encoding="utf-8").read() == lua2, "%s files" % n)

    # 8 window
    try:
        r = subprocess.run([PY, os.path.join(TOOLS, "mode_maker.pyw")], capture_output=True, text=True,
                           env=dict(env, BW_MODEMAKER_AUTOCLOSE="4"), timeout=90, errors="replace")
        check("8 window opens and closes", r.returncode == 0, (r.stderr or "")[-400:])
    except subprocess.TimeoutExpired:
        check("8 window opens and closes", False, "timeout")

    print("sandbox:", sb)
    if "--keep" not in sys.argv and not fails:
        shutil.rmtree(sb, ignore_errors=True)
    print("SMOKE OK" if not fails else "SMOKE FAILED: " + ", ".join(fails))
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
