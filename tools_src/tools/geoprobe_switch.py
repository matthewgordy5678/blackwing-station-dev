"""Switch the map port GEO PROBE on / off with no clicks (run it BEFORE the game starts). Same pattern as
selftest_switch.py.

    py -3 geoprobe_switch.py on
    py -3 geoprobe_switch.py off
    py -3 geoprobe_switch.py status

'on' writes two small files (Kronos reads both at game start):
  1. kronos\\mods\\blackwing_geo_probe\\lua\\blackwing_geoprobe_on_post.lua - at load sets dvar geo_probe "auto"
     (and BLACKWING_GEOPROBE_ON = true); it sets it again on every Kronos re-require.
  2. kronos\\geo_port_probe_cfg\\settings.json - nengine store read by zm_geo_port_probe_<map>.gsc: values.run = 1 acts
     as geo_probe auto whenever the dvar is empty or 0 (fallback if the Lua side did not run).
'off' removes both (a running game keeps its dvar until restart; the Settings row can also set it OFF).
The probe only does anything on Astra Malorum (zm_sat_ruby), Ashes of the Damned (zm_sat_firefly) and Kowakujo
(zm_sat_hornet); once per map per game session. Results: kronos\\geo_port_probe\\<map>.json.
"""
import json
import os
import sys

try:  # bw_paths (TOOLS EXE 11-29): the folders come from the shared settings
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import bw_paths
    KRONOS = bw_paths.kronos()
except ImportError:
    KRONOS = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "cod25", "kronos")
MOD = os.path.join(KRONOS, "mods", "blackwing_geo_probe")
TRIGGER = os.path.join(MOD, "lua", "blackwing_geoprobe_on_post.lua")
STORE_DIR = os.path.join(KRONOS, "geo_port_probe_cfg")
STORE = os.path.join(STORE_DIR, "settings.json")
RESULTS = os.path.join(KRONOS, "geo_port_probe")
MAPS = ("zm_sat_ruby", "zm_sat_firefly", "zm_sat_hornet")

LUA = r'''-- Blackwing GEO PROBE trigger (made by blackwing_bo7_prototype\tools\geoprobe_switch.py; delete = off).
-- Sets dvar geo_probe "auto" at load: zm_geo_port_probe_<map>.gsc then runs its automatic tour on ruby / firefly /
-- hornet. Only global: BLACKWING_GEOPROBE_ON (rawset).
do
  local G = _G
  rawset(G, "BLACKWING_GEOPROBE_ON", true)
  local CL = rawget(G, "CLUA")
  local hashName = rawget(G, "xhash") or rawget(G, "PushXHash") or (type(CL) == "table" and CL.PushXHash)
  local hashDvar = rawget(G, "xhashdvar") or rawget(G, "PushXHashDvar") or (type(CL) == "table" and CL.PushXHashDvar)
  local function field(t, k)
    if t == nil then return nil end
    local ok, v = pcall(function() return t[k] end)
    if ok and v ~= nil then return v end
    if type(hashName) == "function" and type(k) == "string" then
      ok, v = pcall(function() return t[hashName(k)] end)
      if ok then return v end
    end
    return nil
  end
  local function dkey(name)
    if type(hashDvar) == "function" then
      local ok, h = pcall(hashDvar, name)
      if ok and h ~= nil then return h end
    end
    return name
  end
  local function getDvar(name)
    local f = field(rawget(G, "Dvar"), "GetDvarString")
    if type(f) == "function" then
      local ok, v = pcall(f, dkey(name))
      if ok and v ~= nil then return tostring(v) end
    end
    return nil
  end
  local function log(s)
    local K = rawget(G, "KRONOS")
    if type(K) == "table" and type(K.log) == "function" then pcall(K.log, "blackwing geoprobe: " .. tostring(s)) end
  end
  local function switchOn()
    if getDvar("geo_probe") == "auto" then return end
    local f = field(rawget(G, "Dvar"), "SetDvarString")
    if type(f) == "function" then pcall(f, dkey("geo_probe"), "auto") end
    if getDvar("geo_probe") ~= "auto" then
      local ex = field(rawget(G, "Engine"), "ExecNow")
      if type(ex) == "function" then pcall(ex, "set geo_probe \"auto\"", 0) end
    end
    log("trigger file: geo_probe = " .. tostring(getDvar("geo_probe")) .. " at load (nil = the dvar cannot be made this early;"
      .. " blackwing_geoprobe_post.lua retries every 0.5 s and the GSC reads kronos/geo_port_probe_cfg/settings.json)")
  end
  pcall(switchOn)
  local K = rawget(G, "KRONOS")
  if type(K) == "table" and type(K.onRequire) == "function" then
    pcall(K.onRequire, function() pcall(switchOn) end)
  end
end
'''


def status():
    print("trigger lua : %s" % ("ON  " + TRIGGER if os.path.isfile(TRIGGER) else "off (no " + TRIGGER + ")"))
    run = None
    if os.path.isfile(STORE):
        try:
            with open(STORE, encoding="utf-8") as fh:
                run = json.load(fh).get("values", {}).get("run")
        except (OSError, ValueError):
            run = "unreadable"
    print("store file  : %s" % (("run=%s  %s" % (run, STORE)) if run is not None else "off (no " + STORE + ")"))
    for m in MAPS:
        p = os.path.join(RESULTS, m + ".json")
        res = ""
        if os.path.isfile(p):
            try:
                with open(p, encoding="utf-8") as fh:
                    res = json.load(fh).get("values", {}).get("result", "(no result key yet)")
            except (OSError, ValueError):
                res = "unreadable"
        print("result %-15s: %s" % (m, res or "(none yet)"))


def main(argv):
    if not argv or argv[0] not in ("on", "off", "status"):
        print(__doc__)
        return 2
    cmd = argv[0]
    if cmd == "on":
        if not os.path.isdir(MOD):
            print("no %s - build it first: bo3_room_to_bo7_geo.py probe --bo7map %s --mod-dir \"%s\"" % (MOD, ",".join(MAPS), MOD))
            return 1
        os.makedirs(os.path.dirname(TRIGGER), exist_ok=True)
        with open(TRIGGER, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(LUA)
        os.makedirs(STORE_DIR, exist_ok=True)
        with open(STORE, "w", encoding="utf-8", newline="\n") as fh:
            json.dump({"dvars": {}, "values": {"run": 1}, "version": 1}, fh, indent=4)
            fh.write("\n")
        print("geo probe ON for the next game start.")
    elif cmd == "off":
        for p in (TRIGGER, STORE):
            if os.path.isfile(p):
                os.remove(p)
        print("geo probe OFF (trigger files removed; a running game keeps geo_probe until restart).")
    status()
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
