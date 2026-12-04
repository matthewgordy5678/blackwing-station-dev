r"""relic_hunt_core.py - relics for BO7's own maps + the Relic Trials that find them (12-02).

Data: data\relics\hunt.json (maps, relics, the two new tiers). From it this makes:
  data\relics\relics.json                                the same relics for the Relic Maker (their effects)
  gsc_src\zm_blackwing_relic_trials.gsc                  portals, trials, the saved "found" list (tools\relic_hunt_gsc.txt)
  lua\blackwing_relic_hunt_post.lua                      the relic page's data + found / equipped functions
  images\bw_head_*.png, bw_rel_*.png                     the tier heads (relic_heads.py) and one picture per relic (relic_icons.py)

    py -3.12 -I tools\relic_hunt_core.py check           validate + build in memory, change nothing
    py -3.12 -I tools\relic_hunt_core.py write           back up, then write all of the above (refused while BO7 runs)
    py -3.12 -I tools\relic_hunt_core.py reset           forget every found relic (the saved files are backed up first)
After write: gsc_bundle.py install, gsc_pool_check.py --quiet, release_check.py.
"""
import json
import os
import re
import shutil
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import relic_maker_core as RM  # noqa: E402

HUNT = os.path.join(RM.RELIC_DIR, "hunt.json")
TEMPLATE = os.path.join(RM.HERE, "relic_hunt_gsc.txt")
GSC = os.path.join(RM.MOD, "gsc_src", "zm_blackwing_relic_trials.gsc")
LUA = os.path.join(RM.MOD, "lua", "blackwing_relic_hunt_post.lua")
ART = os.path.join(RM.RELIC_DIR, "art")
BUNDLES = os.path.join(RM.WORKBENCH, "data", "gsc_bundles", "bundles.json")
CLASSES = {1: "GRIM", 2: "SINISTER", 3: "WICKED", 4: "DOOMED", 5: "ETERNAL"}
POINTS = {1: 1, 2: 2, 3: 3}
DIFFICULTY_BANDS = {1: "easy", 2: "medium", 3: "hard", 4: "hard", 5: "hard"}
DIFFICULTY_COLORS = {"easy": "#4ade80", "medium": "#fbbf24", "hard": "#f87171"}
# 12-03 owner: like BO7, easy green, middle yellow, hard (Wicked and up) red. The portal's colour word comes from the same bands.
BAND_WORDS = {"easy": "green", "medium": "orange", "hard": "red"}
COLOURS = {c: BAND_WORDS[b] for c, b in DIFFICULTY_BANDS.items()}
# the kill steps before the portal
KIND_TEXT = {"cull": "kill %d zombies", "heads": "%d headshot kills", "melee": "%d melee kills", "close": "%d kills up close",
             "low": "%d kills crouched or prone", "hip": "%d kills without aiming"}
# 12-03 owner: the trials follow BO7's own. 13 main rules and 9 second rules; every relic has its own pair.
# The same words are on the card and on the screen in the trial.
RULES = {"cull": "any weapon works", "heads": "only headshots work", "melee": "only melee works", "close": "only hits up close work",
         "far": "only hits from 10 m away work", "low": "only hits while crouched or prone work", "hip": "only shots without aiming work",
         "aim": "only aimed shots work", "still": "only hits while you stand still work", "boom": "only explosives work, you get a launcher",
         "sniper": "only snipers work, you get one", "hold": "stay near the marker", "clean": "a hit you take costs 2 kills"}
TWISTS = {"": "", "essence": "each shot costs 20 essence", "noregen": "no healing inside a wave", "noperks": "no perks", "half": "guns do half damage",
          "fog": "far from the marker you lose health", "burst": "dead zombies explode", "mend": "zombies heal when not hit",
          "fast": "zombies run faster", "hungry": "15 seconds without a kill hurts you"}
KINDS = tuple(RULES)
# pairs that make no sense or are not fair
CLASH = {("hold", "fog"), ("hold", "mend"), ("far", "burst"), ("melee", "essence"), ("melee", "half"), ("melee", "burst"), ("melee", "noperks"),
         ("melee", "fast"), ("close", "burst"), ("still", "burst"), ("still", "fast"), ("clean", "burst"), ("clean", "fog"), ("clean", "fast"),
         ("clean", "hungry"), ("sniper", "half"), ("boom", "half")}
# class: (first round = the lowest zombie level, waves, strong waves, seconds for each wave)
WAVES = {1: (20, 4, (2, 4), 120), 2: (40, 5, (2, 5), 140), 3: (60, 6, (3, 6), 160), 4: (70, 7, (3, 5, 7), 180)}
# 12-03 owner: like BO7's own relics. These steps come first (2 to 4 for each relic), then the green portal opens.
STEP_TEXT = {"find": "find %d %s", "shoot": "shoot %d %s", "race": "touch %d %s in 45 seconds", "souls": "kill %d zombies at %s",
             "stand": "stand at %s for %d seconds", "pay": "give %d essence to %s"}
STEP_KILLS = ("cull", "heads", "melee", "close", "low", "hip")
STEP_MAX = {"find": 8, "shoot": 8, "race": 5, "souls": 40, "stand": 60, "pay": 10000}
ROUNDS = {c: w[0] for c, w in WAVES.items()}
BO7_HAS = ("headshot_only", "no_powerups", "no_mystery_box", "perk_cap", "extra_ammo_per_shot")   # BO7's own relics do these
TIER_ICON = {"doomed": "bw_tier_champion", "eternal": "bw_tier_crystal"}


def load():
    with open(HUNT, encoding="utf-8-sig") as fh:
        return json.load(fh)


def tier_points(H, cls):
    if cls in POINTS:
        return POINTS[cls]
    return {t["num"]: t["points"] for t in H["tiers"]}[cls]


def difficulty_band(relic_class):
    """Display difficulty, independent of BO7's tier names and runtime behavior."""
    try:
        return DIFFICULTY_BANDS[int(relic_class)]
    except (KeyError, TypeError, ValueError):
        raise ValueError("unknown relic class for difficulty coloring: %r" % (relic_class,))


def difficulty_color(relic_class):
    return DIFFICULTY_COLORS[difficulty_band(relic_class)]


def rows(H):
    """[(map, relic)] in the saved-bit order"""
    return [(m, r) for m in H["maps"] for r in m["relics"]]


def step_text(st):
    kind, n, thing = st
    if kind in STEP_KILLS:
        return KIND_TEXT[kind] % n
    return STEP_TEXT[kind] % ((thing, n) if kind == "stand" else (n, thing))


def step_errors(r):
    """[plain words] what is wrong with this relic's steps"""
    out, steps = [], r.get("steps")
    if not isinstance(steps, list) or not 2 <= len(steps) <= 4:
        return ["needs 2 to 4 steps"]
    for i, st in enumerate(steps, 1):
        if not (isinstance(st, list) and len(st) == 3 and (st[0] in STEP_TEXT or st[0] in STEP_KILLS)):
            out.append("step %d: unknown kind" % i)
            continue
        kind, n, thing = st
        top = STEP_MAX.get(kind, 40)
        if type(n) is not int or not (2 if kind == "race" else 1) <= n <= top:
            out.append("step %d: the number must be 1 to %d" % (i, top))
        if kind in STEP_TEXT and not re.fullmatch(r"[A-Za-z0-9' -]{3,28}", thing):
            out.append("step %d: name the thing or place (3 to 28 letters)" % i)
        if kind in STEP_KILLS and thing:
            out.append("step %d: a kill step has no thing or place" % i)
        if kind == "melee" and r["effect"] == "melee_no_damage":
            out.append("step %d: melee step for a no-melee relic" % i)
    return out


def trial_text(r):
    """10 kills a wave: only headshots work, no perks"""
    if r["class"] == 5:
        return ""
    s = "%d seconds a wave: " % r["need"] if r["trial"] == "hold" else "%d kills a wave: " % r["need"]
    return s + RULES[r["trial"]] + (", " + TWISTS[r["twist"]] if r.get("twist") else "")


def trial_errors(r):
    """[plain words] what is wrong with this relic's trial"""
    if r["class"] == 5:
        return []
    k, t, n = r.get("trial"), r.get("twist", ""), r.get("need")
    if k not in RULES:
        return ["unknown trial"]
    if t not in TWISTS:
        return ["unknown second rule"]
    out = []
    top = 60 if k == "hold" else 40
    if type(n) is not int or not 5 <= n <= top:
        out.append("trial: the number for each wave must be 5 to %d" % top)
    if (k, t) in CLASH:
        out.append("trial: these two rules do not go together")
    if t == "fast" and r["class"] > 2:
        out.append("trial: zombies already run at that level, take another second rule")
    if k == "melee" and r["effect"] == "melee_no_damage":
        out.append("melee trial for a no-melee relic")
    return out


def how(m, r):
    if r["class"] == 5:
        return "Find the other 10 relics of %s. This one then comes by itself." % m["name"].title()
    s = " ".join("%d) %s." % (i, step_text(x).capitalize()) for i, x in enumerate(r["steps"], 1))
    after = "" if r["class"] == 1 else ", after all %s relics" % CLASSES[r["class"] - 1].title()
    return "%s, round %d%s. %s Then the %s portal: %d waves, %s." % (
        m["name"].title(), ROUNDS[r["class"]], after, s, COLOURS[r["class"]], WAVES[r["class"]][1], trial_text(r))


def validate(H):
    errs, ids, used, steps, pairs = [], set(), {}, {}, {}
    pics = RM.image_names()
    for m in H.get("maps", []):
        if not re.fullmatch(r"zm_[a-z0-9_]+", m.get("id", "")):
            errs.append("map id %r" % m.get("id"))
        cl = [r.get("class") for r in m["relics"]]
        if cl.count(4) != 1 or cl.count(5) != 1 or any(not 1 <= cl.count(c) <= 3 for c in (1, 2, 3)):
            errs.append("%s: needs 1-3 Grim, Sinister and Wicked relics, one Doomed and one Eternal" % m["name"])
        for r in m["relics"]:
            if r["id"] in ids:
                errs.append(r["id"] + ": used twice")
            ids.add(r["id"])
            errs += ["%s: %s" % (r["id"], e) for e in trial_errors(r)]
            if r["class"] < 5:
                p = (r["trial"], r.get("twist", ""))
                if p in pairs:
                    errs.append("%s: the same trial as %s" % (r["id"], pairs[p]))
                pairs.setdefault(p, r["id"])
                errs += ["%s: %s" % (r["id"], e) for e in step_errors(r)]
                k = json.dumps(r.get("steps"))
                if k in steps:
                    errs.append("%s: the same steps as %s" % (r["id"], steps[k]))
                steps.setdefault(k, r["id"])
            if not RM.EFFECTS.get(r["effect"], {}).get("gsc"):
                errs.append(r["id"] + ": effect %s does nothing in BO7" % r["effect"])
            # 12-03 owner: every relic its own effect (another number is the same effect), and nothing BO7's own relics do
            if r["effect"] in used:
                errs.append("%s: effect %s is already used by %s" % (r["id"], r["effect"], used[r["effect"]]))
            used.setdefault(r["effect"], r["id"])
            if r["effect"] in BO7_HAS:
                errs.append("%s: %s is something BO7 already has" % (r["id"], r["effect"]))
            if len(RM.card_lines(r["description"])) > 2:
                errs.append(r["id"] + ": the text does not fit the card (2 lines of 31 letters)")
            if (r["art"] if r["art"].startswith("bw_") else "bw_holo_" + r["art"]).lower() not in pics:
                errs.append(r["id"] + ": picture %s is missing" % r["art"])
            if any(c in r["name"] + r["description"] for c in '"\\\n|;='):
                errs.append(r["id"] + ": a character that is not allowed in the name or text")
    if len(ids) > 120:
        errs.append("over 120 relics: the lobby save (900 characters) gets too long")
    return errs


def merged(H, D):
    """the Relic Maker data with our relics and tiers in it (replaced by id, the rest untouched)"""
    D = json.loads(json.dumps(D))
    mine = {r["id"] for _m, r in rows(H)}
    other = [r for r in D["relics"] if r["id"] not in mine]
    clash = [r["id"] for r in D["relics"] if r["id"] in mine and r.get("source") != "hunt"]
    if clash:
        raise ValueError("these relic ids are already used: " + ", ".join(clash))
    tid = {t["num"]: t["id"] for t in H["tiers"]}
    new = []
    for m, r in rows(H):
        x = dict(id=r["id"], name=r["name"], map=m["name"].title(), points=tier_points(H, r["class"]),
                 description=r["description"], unlock=dict(type="trial", text=how(m, r), ee_step=""),
                 effect=dict(type=r["effect"], value=r["value"]), icon=r["art"] if r["art"].startswith("bw_") else "bw_holo_" + r["art"], owner="relic_maker",
                 enabled=True, source="hunt", difficulty_band=difficulty_band(r["class"]),
                 video=dict(status="later", voice="owner", note=""))
        if r["class"] > 3:
            x["tier"] = tid[r["class"]]
        new.append(x)
    D["relics"] = other + new
    keep = [t for t in D.get("tiers") or [] if t["id"] not in tid.values()]
    D["tiers"] = keep + [dict(t, icon=t.get("icon") or TIER_ICON[t["id"]]) for t in H["tiers"]]
    return D


def gsc_text(H):
    L = ["    // ---- RELIC HUNT DATA (generated; %d relics)" % len(rows(H))]
    for c, (rnd, waves, strong, secs) in sorted(WAVES.items()):
        L += ["    level.bw_rt_lvl[%d] = %d;" % (c, rnd), "    level.bw_rt_wvn[%d] = %d;" % (c, waves),
              '    level.bw_rt_wst[%d] = ",%s,";' % (c, ",".join(map(str, strong))), "    level.bw_rt_wvs[%d] = %d;" % (c, secs)]
    L += ['    level.bw_rt_rtx["%s"] = "%s";' % x for x in RULES.items()] + ['    level.bw_rt_ttx["%s"] = "%s";' % x for x in TWISTS.items() if x[0]]
    for m, r in rows(H):
        L.append('    bw_rt_add("%s", "%s", "%s", %d, "%s", "%s", %d, %d, "%s");' % (
            r["id"], r["name"], m["id"], r["class"], r["trial"] or "none", r.get("twist", ""), r["need"] or 1, tier_points(H, r["class"]),
            "|".join("%s,%d%s" % (k, n, "," + t if t else "") for k, n, t in r.get("steps") or [])))
    return RM.read(TEMPLATE).replace("@@DATA@@", "\n".join(L))


LUA_HEAD = r'''-- Blackwing Station: RELIC HUNT (12-02) - GENERATED by tools\relic_hunt_core.py from data\relics\hunt.json: edit that.
-- The relics of BO7's own maps for the relic page (blackwing_cursed_holocrons_post.lua) + their found / equipped state.
-- Saved in Kronos's own lobby dvar: kronos_bo6_var entry bwrel=<found>.<equipped>.<show all>.<hunted number>
-- (one 0 / 1 for each relic). zm_blackwing_relic_trials.gsc reads + writes the same entry in a match.
do
  local G = _G
'''
LUA_API = r'''  local KEY = "kronos_bo6_var"
  local function raw() return getDvar(KEY, "") end
  local function bits(s)
    local out = {}
    for i = 1, #H.list do out[i] = string.sub(s or "", i, i) == "1" end
    return out
  end
  -- 12-02 owner: a relic stays locked (?) until its Relic Trial is done. Only the host's test dvar bw_rt_test 1 may show all.
  function H.testMode() return getDvar("bw_rt_test", "0") == "1" end
  local function state()
    local v = (";" .. raw()):match(";bwrel=([^;]*)") or ""
    local f, e, u, t = v:match("^([01]*)%.([01]*)%.([01])%.(%d+)$")
    return { found = bits(f), eq = bits(e), all = u == "1" and H.testMode(), hunt = tonumber(t) or 0 }
  end
  local function str(b)
    local out = {}
    for i = 1, #H.list do out[i] = b[i] and "1" or "0" end
    return table.concat(out)
  end
  local function save(s)
    local out = {}
    for e in raw():gmatch("[^;]+") do
      if e:match("^([^=]*)=") ~= "bwrel" then out[#out + 1] = e end
    end
    out[#out + 1] = "bwrel=" .. str(s.found) .. "." .. str(s.eq) .. "." .. (s.all and "1" or "0") .. "." .. tostring(s.hunt)
    local nv = table.concat(out, ";") .. ";"
    if #nv > 900 then return false end
    setDvar(KEY, nv)
    return raw() == nv
  end
  function H.found(h) return state().found[h.n] == true end
  function H.known(h) local s = state(); return s.all or s.found[h.n] == true end
  function H.showAll() return state().all end
  function H.setShowAll(on) local s = state(); s.all = on and true or false; return save(s) end
  function H.hunted(h) return state().hunt == h.n end
  function H.hunt(h) local s = state(); s.hunt = s.hunt ~= h.n and h.n or 0; return save(s) end
  function H.selected(h)
    local s = state()
    return s.eq[h.n] == true and (s.all or s.found[h.n] == true)
  end
  function H.select(h, on)
    local s = state()
    if on and not (s.all or s.found[h.n]) then return false end
    s.eq[h.n] = on and true or false
    return save(s)
  end
  function H.equipped()
    local s, out = state(), {}
    for i, h in ipairs(H.list) do
      if s.eq[i] and (s.all or s.found[i]) then out[#out + 1] = h end
    end
    return out
  end
  function H.clear() local s = state(); s.eq = {}; return save(s) end
  -- points, equipped, found, total, { [class] = equipped }
  function H.totals()
    local s, p, n, f, by = state(), 0, 0, 0, {}
    for i, h in ipairs(H.list) do
      if s.found[i] then f = f + 1 end
      if s.eq[i] and (s.all or s.found[i]) then p = p + h.pts; n = n + 1; by[h.class] = (by[h.class] or 0) + 1 end
    end
    return p, n, f, #H.list, by
  end
  function H.foundOf(g)
    local s, f = state(), 0
    for _, h in ipairs(g.items) do if s.found[h.n] then f = f + 1 end end
    return f, #g.items
  end
  rawset(G, "BLACKWING_RELIC_HUNT", H)
end
'''


def lua_text(H):
    q = RM.lstr
    L = [LUA_HEAD.rstrip("\n"), RM.LUA_HELPERS.rstrip("\n"), "  local H = { version = \"1.0\", groups = {}, list = {}, tiers = {} }",
         "  local function map(id, name)", "    local g = { id = id, name = name, live = true, items = {} }",
         "    H.groups[#H.groups + 1] = g", "    return function(rid, rname, cls, pts, desc, deed, art)",
         "      local h = { id = rid, name = rname, class = cls, pts = pts, desc = desc, deed = deed, art = art, n = #H.list + 1, map = name }",
         "      H.list[h.n] = h; g.items[#g.items + 1] = h", "    end", "  end"]
    for t in H["tiers"]:
        L.append("  H.tiers[%d] = { id = %s, name = %s, rgb = %s, fx = %s }" % (
            t["num"], q(t["id"]), q(t["name"].upper()), RM.rgb_num(t["color"]), q(RM.tier_effect_text(t))))
    L.append("  local add")
    for m in H["maps"]:
        L.append("  add = map(%s, %s)" % (q(m["id"]), q(m["name"])))
        for r in m["relics"]:
            L.append("  add(%s, %s, %d, %d, %s, %s, %s)" % (q(r["id"]), q(r["name"]), r["class"], tier_points(H, r["class"]),
                                                            q(r["description"]), q(how(m, r)), q(r["art"])))
    return "\n".join(L) + "\n" + LUA_API


def lua_proof(text, n):
    """run it in Lua 5.1 with a pretend game: save, find, equip, show all -> error text or None"""
    L = RM.lua_runtime()
    return L.eval("""function(src, want)
      local store = { kronos_bo6_var = "bwhero=1.2;bwsr=-;" }
      Dvar = { GetDvarString = function(k) return store[k] end, SetDvarString = function(k, v) store[k] = v end }
      local before = {}; for k in pairs(_G) do before[k] = true end
      local f, e = loadstring(src, 'hunt'); if not f then return e end
      local ok, e2 = pcall(f); if not ok then return e2 end
      for k in pairs(_G) do if not before[k] and k ~= 'BLACKWING_RELIC_HUNT' then return 'new global ' .. k end end
      local H = BLACKWING_RELIC_HUNT
      if #H.list ~= want then return 'list ' .. #H.list end
      local h = H.list[4]
      if H.known(h) or H.select(h, true) or H.selected(h) then return 'a relic that is not found could be equipped' end
      if not H.hunt(h) or not H.hunted(h) then return 'hunt' end
      H.setShowAll(true)
      if H.known(h) or H.select(h, true) then return 'show all works without the test dvar' end
      store.bw_rt_test = '1'
      if not H.setShowAll(true) or not H.known(h) or H.found(h) then return 'show all' end
      if not H.select(h, true) or not H.selected(h) then return 'select' end
      local p, n, f2, t = H.totals()
      if p ~= h.pts or n ~= 1 or f2 ~= 0 or t ~= want then return 'totals' end
      H.setShowAll(false)
      if H.selected(h) or H.totals() ~= 0 then return 'still on after show all off' end
      local s = store.kronos_bo6_var
      store.kronos_bo6_var = s:gsub('bwrel=0000', 'bwrel=0001')
      if not H.found(h) or not H.selected(h) then return 'found bit' end
      if not H.clear() or H.selected(h) or not H.found(h) then return 'clear' end
      if not store.kronos_bo6_var:find('bwhero=1.2;bwsr=-;', 1, true) then return 'other entries lost' end
      store.kronos_bo6_var = 'x=' .. string.rep('a', 880) .. ';'
      if H.setShowAll(true) then return 'a full lobby save was overwritten' end
      return nil
    end""")(text, n)


def bo7_running():
    out = subprocess.run(["tasklist", "/FI", "IMAGENAME eq cod25-cod.exe"], capture_output=True, text=True).stdout
    return "cod25-cod" in out.lower()


def put(p, text, changed):
    if not os.path.isfile(p) or RM.read(p) != text:
        RM.write(p, text)
        changed.append(p)


def build(write=False, say=print):
    H = load()
    errs = validate(H)
    if errs:
        say("FAIL  hunt.json: " + "; ".join(errs[:8]))
        return False
    D = merged(H, RM.load())
    g, lt = gsc_text(H), lua_text(H)
    bad = lua_proof(lt, len(rows(H)))
    say("FAIL  page data: %s" % bad if bad else "PASS  page data: %d relics on %d maps, save / find / equip work in Lua 5.1"
        % (len(rows(H)), len(H["maps"])))
    import tempfile
    with tempfile.TemporaryDirectory(prefix="bw_hunt_") as t:
        p = os.path.join(t, "zm_blackwing_relics.gsc")   # compile_gsc's fixed output name
        RM.write(p, g)
        ok, det = RM.compile_gsc(p, t)
    say(("PASS" if ok else "FAIL") + "  trial script compiles: " + str(det))
    R = RM.build(D, apply=False, say=lambda s: None if s.startswith("note") else say(s))
    if bad or not ok or not R["ok"]:
        return False
    if not write:
        return True
    if bo7_running():
        say("STOP  BO7 is running: nothing written. Close it and run this again.")
        return False
    old = [p for p in (RM.RELICS_JSON, RM.GSC, GSC, LUA, BUNDLES) if os.path.isfile(p)]
    say("backup: " + RM.backup(old, "relic hunt"))
    RM.save(D)
    if not RM.build(D, apply=True, say=lambda s: None)["ok"]:
        say("FAIL  Relic Maker write")
        return False
    ch = []
    put(GSC, g, ch)
    put(LUA, lt, ch)
    cfg = json.loads(RM.read(BUNDLES))
    stem = os.path.splitext(os.path.basename(GSC))[0]
    if not any(stem in v for v in cfg["bundles"].values()):
        cfg["bundles"]["zm_bwb_parity"].append(stem)
        RM.write(BUNDLES, json.dumps(cfg, indent=2) + "\n")
        ch.append(BUNDLES)
    for f in sorted(os.listdir(ART)):
        dst = os.path.join(RM.IMAGES, f)
        if f.startswith(("bw_head_", "bw_rel_")) and (not os.path.isfile(dst) or RM.sha(dst) != RM.sha(os.path.join(ART, f))):
            shutil.copy2(os.path.join(ART, f), dst)
            ch.append(dst)
    say("written: %s" % (", ".join(os.path.basename(p) for p in ch) or "no change"))
    return True


def reset(say=print):
    """forget the found relics: our store file + the bwrel entry in Kronos's saved picks"""
    if bo7_running():
        say("STOP  close BO7 first")
        return False
    store = os.path.join(RM.KRONOS, "blackwing_relichunt", "found.json")
    picks = os.path.join(RM.KRONOS, "bo6", "picks.json")
    old = [p for p in (store, picks) if os.path.isfile(p)]
    if old:
        say("backup: " + RM.backup(old, "relic hunt reset"))
    if os.path.isfile(store):
        os.remove(store)
    if os.path.isfile(picks):
        j = json.loads(RM.read(picks))
        v = j.get("values", {}).get("picks", "")
        j["values"]["picks"] = re.sub(r"bwrel=[^;]*;?", "", v)
        RM.write(picks, json.dumps(j, indent=4) + "\n")
    say("every relic is a ? again")
    return True


def main(argv):
    if argv[:1] == ["reset"]:
        return 0 if reset() else 1
    if argv[:1] in (["check"], ["write"]):
        return 0 if build(argv[0] == "write") else 1
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
