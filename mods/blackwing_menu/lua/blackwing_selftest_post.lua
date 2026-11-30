-- Blackwing Station: AUTOMATIC SELF-TEST, Lua side (mods/blackwing_menu) v1.0, 11-29.
-- Owner: "do the play testing for everything". Kronos runs as admin, so nothing outside the game can click or type in
-- it: this file checks everything we inject into BO7's menus by itself and writes the results to cod25\poi_reg.log:
--   "k1 mod: selftest: FE <item> PASS|FAIL|SKIP|WAIT <detail>"  (front end: main menu + lobby, re-logged when it changes;
--                                                                 WAIT = not seen yet, a later line for the item wins)
--   "k1 mod: selftest: FE DONE pass=N fail=M skip=K"            (at the FE deadline, 120 s, or when the match starts)
--   in a match: every line of scripts/zm_blackwing_selftest.gsc (ring buffer bw_st_msg_seq + bw_st_msg_<n % 32>)
--   "k1 mod: selftest: <area> <step> PASS|FAIL|SKIP <detail>" ... "k1 mod: selftest: DONE pass=N fail=M skip=K"
-- and answers the GSC's questions about the HUD (bw_st_ask "n|what|arg" -> bw_st_ans "n|VERDICT|detail").
-- Summary table: py -3 blackwing_bo7_prototype\tools\selftest_report.py
--
-- SWITCH ON: dvar bw_selftest 1 (BO7 Settings > BLACKWING STATION: SELF-TEST), or the no-click trigger file
--   lua\blackwing_selftest_on_post.lua (made / removed by tools\selftest_switch.py) that only sets
--   BLACKWING_SELFTEST_ON = true; this file then sets bw_selftest 1 so the match tour runs as well.
-- bw_selftest_open 1 (experimental, off by default): also opens BO7 pages by name (luiOpenMenu, list in
--   bw_selftest_open_list, default "ZMModes") to force their build, then closes all menus.
-- Checks read our files' own data and tables only (nothing is changed; the Settings check calls our native-pages
-- section builder with a stub instead of BO7's, so no BO7 code runs). Features of files other agents are still
-- editing (augments, operators, research) are SKIP when absent, never FAIL.
-- Locals only; BLACKWING_SELFTEST is this file's own shared table (rows for the native Settings page + reload guard).
do
  local G = _G
  local old = rawget(G, "BLACKWING_SELFTEST")
  if type(old) == "table" then
    old.alive = false
    if type(old.drop) == "function" then pcall(old.drop) end
  end
  local ST = { alive = true, version = "1.1", ms = 0, fe = {}, feOrder = {}, feStart = nil, feDone = false,
    lastSeq = nil, lastAsk = nil, opened = 0, lastCheck = -100000 }
  -- 11-29 first run: after a match the front end reloads this file and the FE checks ran a 2nd time, failing pages
  -- nobody reopened. FE runs ONCE per game session: the results are carried over from the old table, and the dvar
  -- bw_st_fe_ran (set at FE START) stops a rerun when the old table is gone.
  if type(old) == "table" and (old.feStart ~= nil or old.feDone or old.feRanBefore) then
    ST.fe, ST.feOrder = old.fe or {}, old.feOrder or {}
    ST.feDone, ST.feRanBefore = true, true
  end
  rawset(G, "BLACKWING_SELFTEST", ST)

  local CL = rawget(G, "CLUA")
  local hashName = rawget(G, "xhash") or rawget(G, "PushXHash") or (type(CL) == "table" and CL.PushXHash)
  local hashDvar = rawget(G, "xhashdvar") or rawget(G, "PushXHashDvar") or (type(CL) == "table" and CL.PushXHashDvar)
  local hashAsset = rawget(G, "xhashasset") or (type(CL) == "table" and CL.PushXHashAsset)

  local function log(s)
    local K = rawget(G, "KRONOS")
    if type(K) == "table" and type(K.log) == "function" then pcall(K.log, "selftest: " .. tostring(s)) end
  end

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
  local function getDvar(name, def)
    local D = rawget(G, "Dvar")
    local f = field(D, "GetDvarString") or field(D, "0x254084d7ca2317bb")
    if type(f) == "function" then
      local ok, v = pcall(f, dkey(name))
      if ok and v ~= nil and tostring(v) ~= "" then return tostring(v) end
    end
    return def
  end
  local function execNow(cmd)
    local f = field(rawget(G, "Engine"), "ExecNow") or field(rawget(G, "Engine"), "0xeb81a5136c5503e4")
    if type(f) == "function" then return pcall(f, cmd, 0) end
    return false
  end
  local function setDvar(name, val)
    local s = tostring(val)
    local f = field(rawget(G, "Dvar"), "SetDvarString")
    if type(f) == "function" then pcall(f, dkey(name), s) end
    if getDvar(name, nil) ~= s then execNow("set " .. name .. " \"" .. s .. "\"") end
  end
  local function inMatch()
    local f = field(rawget(G, "Engine"), "InFrontend")
    if type(f) ~= "function" then return false end
    local ok, v = pcall(f)
    return ok and v == false
  end
  local function getScreen()
    local L = rawget(G, "LUI")
    local getRoot = field(L, "GetRoot")
    if type(getRoot) == "function" then
      local ok, r = pcall(getRoot)
      if ok and r ~= nil then return r end
    end
    return field(L, "primaryRoot")
  end
  local function attached(e)
    if e == nil then return false end
    local ok, p = pcall(function() return e:getParent() end)
    return ok and p ~= nil
  end
  local function close(e) if e ~= nil then pcall(function() e:closeTree() end) end end
  local function count(t)
    local n = 0
    if type(t) == "table" then pcall(function() for _ in pairs(t) do n = n + 1 end end) end
    return n
  end
  local function clean(s) return (tostring(s or ""):gsub("|", "/"):gsub("[\r\n]", " ")) end
  local function KH(hex, kind)
    local K = rawget(G, "KRONOS")
    if type(K) ~= "table" or type(K.H) ~= "function" then return nil end
    local ok, v = pcall(K.H, hex, kind)
    if ok then return v end
    return nil
  end

  local function isOn()
    if rawget(G, "BLACKWING_SELFTEST_ON") == true then
      if not ST.flagSeen then
        ST.flagSeen = true
        if getDvar("bw_selftest", "0") ~= "1" then setDvar("bw_selftest", "1") end
        if rawget(G, "BLACKWING_SELFTEST_OPEN") == true and getDvar("bw_selftest_open", "0") ~= "1" then setDvar("bw_selftest_open", "1") end
        if rawget(G, "BLACKWING_SELFTEST_NOCLAIM") == true then setDvar("bw_selftest_bp", "0") end
        if rawget(G, "BLACKWING_SELFTEST_KEEP") == true then setDvar("bw_selftest_cleanup", "0") end
        log("switched on by the trigger file lua\\blackwing_selftest_on_post.lua (bw_selftest = " .. getDvar("bw_selftest", "?") .. ")")
      end
      return true
    end
    return getDvar("bw_selftest", "0") == "1"
  end

  -- ------------------------------------------------------------------ front-end results
  -- item = { id, fn, visit = "fail" | "skip" (what a WAIT becomes at the deadline) }
  local ITEMS = {}
  local function item(id, visit, fn) ITEMS[#ITEMS + 1] = { id = id, visit = visit, fn = fn } end
  local function report(id, verdict, detail)
    local line = verdict .. " " .. clean(detail)
    local prev = ST.fe[id]
    if prev == nil then ST.feOrder[#ST.feOrder + 1] = id end
    if prev ~= line then
      ST.fe[id] = line
      log("FE " .. id .. " " .. line)
    end
  end

  -- 1. our files loaded (their shared tables). soft = another agent is still editing it: SKIP when absent
  local LOADS = {
    { "BLACKWING_MENU" }, { "BLACKWING_FRONTEND" }, { "BLACKWING_PASS" }, { "BLACKWING_PASS_DATA" },
    { "BLACKWING_ALL_PERKS" }, { "BLACKWING_ALL_HEROES" }, { "BLACKWING_HERO_ERAS" }, { "BLACKWING_HERO_SECTIONS" },
    { "BLACKWING_QOL" }, { "BLACKWING_NATIVE_PAGES" }, { "BLACKWING_CURSED_HOLOCRONS" }, { "BLACKWING_STOCK_RELICS" },
    { "BLACKWING_MENU_TILE" },
    { "BLACKWING_AUGMENTS", true }, { "BLACKWING_RESEARCH", true }, { "BLACKWING_OPERATORS", true },
    { "BLACKWING_OPERATORS_GRID", true }, { "BLACKWING_HERO_BODIES", true },
  }
  for _, ld in ipairs(LOADS) do
    local name, soft = ld[1], ld[2]
    item("load_" .. name:lower():gsub("^blackwing_", ""), soft and "skip" or "fail", function()
      local t = rawget(G, name)
      if type(t) ~= "table" then
        if soft then return "SKIP", name .. " not loaded (file being edited by another agent?)" end
        return "FAIL", name .. " missing: that Lua file did not load (look for its error in poi_reg.log)"
      end
      if t.alive == false then return "FAIL", name .. " is marked dead (alive = false)" end
      return "PASS", name .. " loaded (" .. count(t) .. " keys)"
    end)
  end
  item("load_rule_rows", "fail", function()
    local m = rawget(G, "BLACKWING_MENU")
    local rows = type(m) == "table" and m.ruleRows or nil
    if type(rows) ~= "table" then return "FAIL", "BLACKWING_MENU.ruleRows missing (blackwing_rules_post.lua)" end
    return "PASS", #rows .. " F5 rule rows published"
  end)

  -- 2. BLACKWING PASS tab on BO7's top bar and on the Zombies lobby bar
  local function passTab(kind, where)
    return function()
      local B = rawget(G, "BLACKWING_PASS")
      if type(B) ~= "table" then return "FAIL", "BLACKWING_PASS missing" end
      local added = type(B.injectedKinds) == "table" and B.injectedKinds[kind]
      local drawn = type(B.drawnKinds) == "table" and B.drawnKinds[kind]
      if added and drawn then return "PASS", "tab added and drawn on the " .. kind end
      if added then return "WAIT", "tab added to the " .. kind .. ", draw check not confirmed yet (" .. #(B.checks or {}) .. " checks queued)" end
      return "WAIT", "tab not added to the " .. kind .. " yet (" .. where .. "; added " .. tostring(B.injected or 0) .. " times so far)"
    end
  end
  item("pass_tab_topbar", "fail", passTab("top bar", "builds at the main menu"))
  item("pass_tab_zombiesbar", "fail", passTab("zombies lobby bar", "open the Zombies lobby"))
  item("pass_data", "fail", function()
    local P = rawget(G, "BLACKWING_PASS_DATA")
    if type(P) ~= "table" then return "FAIL", "BLACKWING_PASS_DATA missing" end
    local n = type(P.tiers) == "table" and #P.tiers or 0
    if n == 30 and tonumber(P.tier_xp) == 5000 then return "PASS", "30 tiers x 5000 XP" end
    return "FAIL", n .. " tiers, tier_xp " .. tostring(P.tier_xp) .. " (want 30 x 5000)"
  end)

  -- 3. Select Match: our 4 modes + the BLACKWING STATION rows (native modes file, on the launcher's catalogue)
  local function catalogue()
    local st = rawget(G, "LUMEN_ZM_LOCAL_START")
    local cat = type(st) == "table" and rawget(st, "catalogue") or nil
    if type(cat) ~= "table" then return nil, nil end
    return cat, rawget(cat, "bw_native_modes")
  end
  item("selectmatch_modes", "fail", function()
    local cat, A = catalogue()
    if not cat then return "WAIT", "launcher catalogue (LUMEN_ZM_LOCAL_START) not there yet" end
    if type(A) ~= "table" or not A.installed then return "WAIT", "native modes not installed on the catalogue yet" end
    local n, miss = 0, {}
    for i = 0, 3 do
      if type(cat.categories) == "table" and type(cat.categories[1000001100 + i]) == "table" then n = n + 1
      else miss[#miss + 1] = tostring(1000001100 + i) end
    end
    if n == 4 then return "PASS", "4 Blackwing modes registered (1000001100..1103), v" .. tostring(A.version) end
    return "FAIL", n .. "/4 modes registered, missing " .. table.concat(miss, ",")
  end)
  item("selectmatch_rows", "fail", function()
    local cat, A = catalogue()
    if not cat or type(A) ~= "table" or not A.installed then return "WAIT", "native modes not installed yet" end
    local n = 0
    if type(cat.by_id) == "table" then
      pcall(function()
        for k in pairs(cat.by_id) do
          local id = tonumber(k)
          if id and id >= 1000000400 and id <= 1000000549 then n = n + 1 end
        end
      end)
    end
    if n >= 1 then return "PASS", n .. " Blackwing map rows registered (ids 1000000400..549, BLACKWING STATION sections + mode maps)" end
    return "FAIL", "no Blackwing map rows in the catalogue (by_id 1000000400..549)"
  end)
  item("selectmatch_shown", "fail", function()
    local _, A = catalogue()
    if type(A) ~= "table" then return "WAIT", "native modes not installed yet" end
    if (tonumber(A.menu_injected) or 0) >= 1 then return "PASS", "our modes were added to BO7's Select Match rows " .. A.menu_injected .. " times" end
    return "WAIT", "Select Match has not listed our modes yet (open Zombies > Select Match)"
  end)

  -- 4. Operators: hero data (738 heroes, 9 eras / sections) and the page
  item("operators_heroes", "fail", function()
    local H = rawget(G, "BLACKWING_ALL_HEROES")
    if type(H) ~= "table" then return "FAIL", "BLACKWING_ALL_HEROES missing" end
    local n, noName = 0, 0
    for _, h in ipairs(H) do
      if type(h) == "table" and (tonumber(h.idx) or 0) >= 1 then
        n = n + 1
        if type(h.name) ~= "string" or h.name == "" then noName = noName + 1 end
      end
    end
    if n >= 738 and noName == 0 then return "PASS", n .. " heroes (+ RANDOM)" end
    return "FAIL", n .. " heroes (want 738), " .. noName .. " without a name"
  end)
  item("operators_eras", "fail", function()
    local E, S, H = rawget(G, "BLACKWING_HERO_ERAS"), rawget(G, "BLACKWING_HERO_SECTIONS"), rawget(G, "BLACKWING_ALL_HEROES")
    if type(E) ~= "table" or type(S) ~= "table" then return "FAIL", "BLACKWING_HERO_ERAS / BLACKWING_HERO_SECTIONS missing" end
    local names = type(S.names) == "table" and #S.names or 0
    local per, bad = {}, 0
    if type(S.of) == "function" and type(H) == "table" then
      for _, h in ipairs(H) do
        if type(h) == "table" and (tonumber(h.idx) or 0) >= 1 then
          local ok, sec = pcall(S.of, h.name)
          sec = ok and tonumber(sec) or nil
          if sec and sec >= 1 and sec <= names then per[sec] = (per[sec] or 0) + 1 else bad = bad + 1 end
        end
      end
    end
    local parts = {}
    for i = 1, names do parts[#parts + 1] = tostring(S.names[i]) .. " " .. tostring(per[i] or 0) end
    if #E >= 9 and names >= 9 and bad == 0 then return "PASS", #E .. " eras, sections: " .. table.concat(parts, ", ") end
    return "FAIL", #E .. " eras, " .. names .. " sections, " .. bad .. " heroes with no section"
  end)
  item("operators_page", "skip", function()
    local O = rawget(G, "BLACKWING_OPERATORS")
    if type(O) ~= "table" then return "SKIP", "BLACKWING_OPERATORS not loaded" end
    local seen = (tonumber(O.tabSeenN) or 0) + (tonumber(O.seenN) or 0)
    local Gd = rawget(G, "BLACKWING_OPERATORS_GRID")
    local gseen = type(Gd) == "table" and (tonumber(Gd.seenN) or 0) or 0
    if seen + gseen >= 1 then return "PASS", "Operators page built (tabs seen " .. tostring(O.tabSeenN or 0) .. ", widgets " .. tostring(O.seenN or 0) .. ", grid " .. gseen .. ")" end
    return "WAIT", "Operators page not opened yet"
  end)

  -- 5. Augments rows + research data, our perks list
  item("perks_data", "fail", function()
    local P = rawget(G, "BLACKWING_ALL_PERKS")
    if type(P) ~= "table" then return "FAIL", "BLACKWING_ALL_PERKS missing" end
    local n = #P
    if n >= 215 then return "PASS", n .. " Blackwing perks" end
    return "FAIL", n .. " perks (want 215)"
  end)
  item("augments_rows", "skip", function()
    local A = rawget(G, "BLACKWING_AUGMENTS")
    if type(A) ~= "table" then return "SKIP", "BLACKWING_AUGMENTS not loaded" end
    local am, fu = count(A.AMMO), count(A.FIELD)
    if am >= 1 and fu >= 1 then return "PASS", "ammo mod rows " .. am .. ", field upgrade rows " .. fu .. ", perk rows " .. #(rawget(G, "BLACKWING_ALL_PERKS") or {}) end
    return "FAIL", "ammo mod rows " .. am .. ", field upgrade rows " .. fu
  end)
  item("augments_page", "skip", function()
    local A = rawget(G, "BLACKWING_AUGMENTS")
    if type(A) ~= "table" then return "SKIP", "BLACKWING_AUGMENTS not loaded" end
    if (tonumber(A.seenN) or 0) >= 1 then return "PASS", "Augments list filled " .. tostring(A.seenN) .. " times with our rows" end
    return "WAIT", "Augments page not opened yet"
  end)
  item("research_data", "skip", function()
    local R = rawget(G, "BLACKWING_RESEARCH")
    if type(R) ~= "table" then return "SKIP", "BLACKWING_RESEARCH not loaded" end
    local out, badN = {}, 0
    for _, kind in ipairs({ "perk", "ammo", "field" }) do
      local seen, n = {}, 0
      if type(R[kind]) == "table" then
        for _, it in pairs(R[kind]) do
          if type(it) == "table" and not seen[it] then
            seen[it] = true; n = n + 1
            local slots = type(it.slots) == "table" and #it.slots or 0
            if slots ~= 9 and slots ~= 0 then badN = badN + 1 end
          end
        end
      end
      out[#out + 1] = kind .. " " .. n
    end
    if badN == 0 then return "PASS", "research trees: " .. table.concat(out, ", ") .. " (9 slots each, copies empty)" end
    return "FAIL", "research trees: " .. table.concat(out, ", ") .. ", " .. badN .. " without 9 slots"
  end)

  -- 6. BO7 Settings: our hook + every BLACKWING STATION section (built through our native-pages handler with a stub)
  local OKH = { id = "08b72e07b55c3ac0", sb = "7228576e3216368b", name = "c4bcadba8e631b86", list = "de7843f98867b161" }
  item("settings_hook", "skip", function()
    local O = rawget(G, "OPTIONS")
    if type(O) ~= "table" then return "WAIT", "BO7 OPTIONS table not there yet" end
    local key = KH("7bf7f57679e8d050")
    local ok, v = pcall(function() return O[key] end)
    if ok and type(v) == "table" and rawget(v, "__bw_native_pages") ~= nil then return "PASS", "our Settings hook is on BO7's OPTIONS sections slot" end
    return "WAIT", "Settings hook not on yet (it goes on after Kronos's own hook / the first Settings build)"
  end)
  local function buildSettings()
    local P = rawget(G, "BLACKWING_NATIVE_PAGES")
    if type(P) ~= "table" or type(P.handlers) ~= "table" or type(P.handlers.sections) ~= "function" then return nil, "BLACKWING_NATIVE_PAGES handlers missing" end
    local O = rawget(G, "OPTIONS")
    local TI = type(O) == "table" and field(O, "TabIds") or nil
    if type(TI) ~= "table" and type(TI) ~= "userdata" then return nil, "BO7 OPTIONS.TabIds not there yet" end
    local kid, kname, klist, ksb = KH(OKH.id), KH(OKH.name), KH(OKH.list), KH(OKH.sb)
    if kid == nil then return nil, "KRONOS.H missing" end
    local stub = function() return {} end
    for _, nm in ipairs({ "DEBUG", "ZOMBIE", "ZOMBIES", "GAMEPLAY", "GAME_SETUP", "GAMESETUP", "MATCH", "GENERAL", "INTERFACE" }) do
      local okT, tid = pcall(function() return TI[nm] end)
      if okT and tid ~= nil then
        local tab = { [kid] = tid }
        local ok, secs = pcall(P.handlers.sections, stub, tab, 0)
        if ok and type(secs) == "table" and #secs >= 1 then return secs, nm, P, kname, klist, ksb end
      end
    end
    return nil, "no settings tab accepted our sections (bw_native_pages 0? bw_native_settings_tab?)"
  end
  item("settings_sections", "fail", function()
    local secs, tabName, P, kname, klist, ksb = buildSettings()
    if not secs then return "WAIT", tostring(tabName) end
    local ours, rows, noData, names, haveST, haveQoL = 0, 0, 0, {}, false, false
    for _, s in ipairs(secs) do
      local okN, nm = pcall(function() return s[kname] end)
      nm = okN and tostring(nm or "") or ""
      if nm:find("BLACKWING STATION", 1, true) == 1 then
        ours = ours + 1
        names[#names + 1] = nm:gsub("^BLACKWING STATION: ", "")
        if nm:find("SELF-TEST", 1, true) then haveST = true end
        if nm:find("QUALITY OF LIFE", 1, true) then haveQoL = true end
        local okG, groups = pcall(function() return s[klist] end)
        if okG and type(groups) == "table" then
          for _, g in ipairs(groups) do
            local okI, items = pcall(function() return g[klist] end)
            if okI and type(items) == "table" then
              for _, it in ipairs(items) do
                rows = rows + 1
                local okS, sb = pcall(function() return it[ksb] end)
                local okD, d = pcall(P.handlers.data1, function() return nil end, okS and sb or nil)
                local okDn, dn = pcall(function() return d[kname] end)
                if not (okD and d ~= nil and okDn and type(dn) == "string" and dn ~= "") then noData = noData + 1 end
              end
            end
          end
        end
      end
    end
    local detail = ours .. " sections / " .. rows .. " rows on settings tab " .. tabName .. " [" .. table.concat(names, ", ") .. "]"
    if ours < 1 then return "FAIL", "no BLACKWING STATION sections built" end
    if noData > 0 then return "FAIL", detail .. ", " .. noData .. " rows without option data" end
    if not haveST then return "FAIL", detail .. ", SELF-TEST section missing" end
    if not haveQoL then return "FAIL", detail .. ", QUALITY OF LIFE section missing" end
    return "PASS", detail .. ", all rows have option data"
  end)

  -- 7. HUD themes registered with Kronos (blackwing_hud_styles: ids 990801..990811)
  item("hud_themes", "fail", function()
    local K = rawget(G, "KRONOS")
    local T = type(K) == "table" and type(K.hud) == "table" and K.hud.themes or nil
    if type(T) ~= "table" then return "WAIT", "KRONOS.hud.themes not there yet" end
    local found, names = {}, {}
    pcall(function()
      for k, v in pairs(T) do
        local id = (type(v) == "table" and tonumber(v.id)) or tonumber(k)
        if id and id >= 990801 and id <= 990811 and not found[id] then
          found[id] = true
          names[#names + 1] = tostring(type(v) == "table" and v.name or id)
        end
      end
    end)
    local n = count(found)
    if n >= 11 then return "PASS", "11/11 Blackwing HUD themes registered (" .. table.concat(names, ", ") .. ")" end
    return "WAIT", n .. "/11 Blackwing HUD themes registered (" .. table.concat(names, ", ") .. "), " .. count(T) .. " themes in all"
  end)

  -- 8. our pictures resolve to a real texture, not BO7's white stand-in
  local IMAGES = { "blackwing_menu_banner", "bw_bp_header", "bw_bp_title", "bw_bp_essence", "bw_face_bf17_kylo",
    "bw_face_bf17_rey", "bw_perk_tombstone", "blackwing_augments/bw_aug_perk_afterlife", "bw_hud_t10_preview" }
  local function mat(name)
    local RM = rawget(G, "RegisterMaterial")
    if type(RM) ~= "function" then return nil end
    local ok, m = pcall(RM, hashAsset and hashAsset(name) or name)
    if ok then return m end
    return nil
  end
  local function same(a, b)
    if a == nil or b == nil then return a == b end
    if a == b then return true end
    return tostring(a) == tostring(b)
  end
  item("images", "fail", function()
    if type(rawget(G, "RegisterMaterial")) ~= "function" then return "SKIP", "RegisterMaterial not available" end
    local miss1, miss2 = mat("bw_selftest_no_such_image_1"), mat("bw_selftest_no_such_image_2")
    if not same(miss1, miss2) then return "SKIP", "cannot tell a white stand-in from a real picture in this build (two missing names differ)" end
    local bad = {}
    for _, nm in ipairs(IMAGES) do
      local m = mat(nm)
      if m == nil or same(m, miss1) then bad[#bad + 1] = nm end
    end
    if #bad == 0 then return "PASS", #IMAGES .. "/" .. #IMAGES .. " sample pictures resolve (not the white stand-in)" end
    return "WAIT", (#IMAGES - #bad) .. "/" .. #IMAGES .. " resolve; white/missing: " .. table.concat(bad, ", ")
  end)

  -- ------------------------------------------------------------------ optional: open BO7 pages by name (experimental)
  local function openPages()
    if getDvar("bw_selftest_open", "0") ~= "1" then return end
    local list = {}
    for nm in string.gmatch(getDvar("bw_selftest_open_list", "ZMModes"), "[^,%s]+") do list[#list + 1] = nm end
    local i = ST.opened + 1
    if i > #list + 1 then return end
    if ST.nextOpen and ST.ms < ST.nextOpen then return end
    ST.opened = i
    ST.nextOpen = ST.ms + 6000
    if i <= #list then
      local nm = list[i]
      local ok, err = execNow("luiOpenMenu " .. nm)
      report("open_" .. nm, ok and "PASS" or "FAIL", ok and ("luiOpenMenu " .. nm .. " sent (checks run again while it is up)") or ("luiOpenMenu failed: " .. tostring(err)))
    else
      local FM = field(rawget(G, "LUI"), "FlowManager")
      local f = field(FM, "RequestCloseAllMenus")
      local ok = type(f) == "function" and pcall(f)
      report("open_close", ok and "PASS" or "FAIL", ok and "RequestCloseAllMenus after the page checks" or "RequestCloseAllMenus not available")
    end
  end

  local function runChecks(final)
    for _, it in ipairs(ITEMS) do
      -- a PASS is kept (no re-run: the Settings check runs our section builder, once is enough)
      if tostring(ST.fe[it.id] or ""):sub(1, 4) ~= "PASS" then
        local ok, v, d = pcall(it.fn)
        if not ok then v, d = "FAIL", "check error: " .. tostring(v) end
        if final and v == "WAIT" then
          if it.visit == "skip" then v, d = "SKIP", tostring(d) .. " (not visited before the deadline)"
          else v, d = "FAIL", tostring(d) .. " (still not seen at the deadline)" end
        end
        report(it.id, v, d)
      end
    end
  end

  local function feFinish(why)
    if ST.feDone then return end
    runChecks(true)
    ST.feDone = true
    local p, f, s = 0, 0, 0
    for _, id in ipairs(ST.feOrder) do
      local v = tostring(ST.fe[id]):match("^(%u+)")
      if v == "PASS" then p = p + 1 elseif v == "FAIL" then f = f + 1 else s = s + 1 end
    end
    log("FE DONE pass=" .. p .. " fail=" .. f .. " skip=" .. s .. " (" .. why .. ")")
  end

  -- ------------------------------------------------------------------ in a match: GSC lines + questions
  local function drain()
    local latest = tonumber(getDvar("bw_st_msg_seq", "0")) or 0
    if ST.lastSeq == nil or latest < ST.lastSeq then ST.lastSeq = math.max(0, latest - 32) end
    if latest - ST.lastSeq > 32 then
      log("(lost " .. (latest - ST.lastSeq - 32) .. " GSC lines: ring buffer overrun; see blackwing_selftest_out\\results.json)")
      ST.lastSeq = latest - 32
    end
    while ST.lastSeq < latest do
      ST.lastSeq = ST.lastSeq + 1
      local raw = getDvar("bw_st_msg_" .. tostring(ST.lastSeq % 32), "")
      local seq, msg = string.match(raw, "^(%d+)|(.+)$")
      if tonumber(seq) == ST.lastSeq and msg then log(msg) end
    end
  end

  local function answerFor(what, arg)
    if what == "ping" then return "PASS", "Lua self-test v" .. ST.version .. " answering in the match" end
    if what == "hudperk" then
      local M = rawget(G, "BLACKWING_MENU")
      if type(M) ~= "table" then return "FAIL", "BLACKWING_MENU missing (blackwing_menu_post.lua)" end
      local n = 0
      for _ in string.gmatch(arg or "", "(%d+):(%d+)") do n = n + 1 end
      local bar = M.hudBar
      local key = tostring(M.lastHudStr or "")
      if bar ~= nil and attached(bar) and (arg == "" or key:find(arg, 1, true) == 1) then
        return "PASS", "HUD perk row drawn and up to date (" .. n .. " recent perks in bw_perks_hud)"
      end
      if bar ~= nil and attached(bar) then return "FAIL", "HUD perk row drawn but not updated to the last buy (its key starts '" .. key:sub(1, 40) .. "')" end
      return "FAIL", "no HUD perk row on screen (BLACKWING_MENU.hudBar " .. (bar == nil and "nil" or "detached") .. ")"
    end
    if what == "zcount" then
      local Q = rawget(G, "BLACKWING_QOL")
      if type(Q) ~= "table" then return "FAIL", "BLACKWING_QOL missing (blackwing_qol_post.lua)" end
      local themed = 0
      for _, rec in ipairs(Q.themes or {}) do if attached(rec.root) then themed = themed + 1 end end
      if themed >= 1 then return "PASS", "counter drawn inside " .. themed .. " HUD theme(s), bw_zleft " .. tostring(arg) end
      if type(Q.def) == "table" and attached(Q.def.el) then return "PASS", "counter drawn on the BO7 HUD (top left), bw_zleft " .. tostring(arg) end
      return "FAIL", "no zombie counter widget on screen (bw_zleft " .. tostring(arg) .. ")"
    end
    return "SKIP", "unknown question " .. tostring(what)
  end

  local function answer()
    local raw = getDvar("bw_st_ask", "")
    if raw == "" or raw == ST.lastAsk then return end
    ST.lastAsk = raw
    local n, what, arg = string.match(raw, "^(%d+)|([^|]+)|?(.*)$")
    if not n then return end
    local ok, v, d = pcall(answerFor, what, arg)
    if not ok then v, d = "FAIL", "Lua check error: " .. tostring(v) end
    setDvar("bw_st_ans", n .. "|" .. tostring(v) .. "|" .. clean(d))
  end

  -- ------------------------------------------------------------------ the 100 ms loop
  local function tick()
    ST.ms = ST.ms + 100
    if inMatch() then
      if ST.feStart and not ST.feDone then feFinish("the match started") end
      pcall(drain)
      pcall(answer)
      return
    end
    if not isOn() then return end
    if ST.feDone then return end
    if not ST.feStart and getDvar("bw_st_fe_ran", "0") == "1" then
      ST.feDone, ST.feRanBefore = true, true
      log("FE checks already ran in this game session: not run again (restart the game for a fresh FE run)")
      return
    end
    if not ST.feStart then
      setDvar("bw_st_fe_ran", "1")
      ST.feStart = ST.ms
      log("FE START v" .. ST.version .. ": checking our injected menus for 120 s (bw_selftest_open=" .. getDvar("bw_selftest_open", "0") .. ")")
    end
    if ST.ms - ST.lastCheck >= 2000 then
      ST.lastCheck = ST.ms
      runChecks(false)
      if ST.ms - ST.feStart >= 20000 then pcall(openPages) end
    end
    if ST.ms - ST.feStart >= 120000 then feFinish("120 s deadline") end
  end

  local function startTimer()
    if not ST.alive then return end
    local scr = getScreen()
    if not scr then return end
    if ST.timer then
      if attached(ST.timer) then
        local ok, par = pcall(function() return ST.timer:getParent() end)
        if ok and par == scr then return end
      end
      close(ST.timer)
      ST.timer = nil
    end
    pcall(function()
      local L = rawget(G, "LUI")
      local cls = field(L, "UIElement")
      local t = cls.new()
      pcall(function() t:SetHandleMouse(false) end)
      pcall(function() t:setFocusable(false) end)
      scr:addElement(t)
      ST.timer = t
      local lastErr
      local function loop()
        if not ST.alive or ST.timer ~= t then return end
        local ok, err = pcall(tick)
        if not ok and tostring(err) ~= lastErr then lastErr = tostring(err); log("tick err " .. lastErr) end
        local okw, anim = pcall(function() return t:Wait(100) end)
        if okw and anim then anim.onComplete = function() pcall(loop) end else ST.timer = nil end
      end
      loop()
    end)
  end

  ST.drop = function() close(ST.timer); ST.timer = nil end
  ST.results = function() return ST.fe, ST.feOrder end

  -- rows for BO7's own Settings page (blackwing_native_pages_post.lua reads them lazily), same shape as BLACKWING_QOL.rows
  ST.rows = {
    { name = "SELF-TEST", dvar = "bw_selftest",
      desc = "Automatic self-test: checks our menus here, then tours every Blackwing feature by itself after you spawn in a "
        .. "Zombies match (about 5 minutes, god mode on, everything put back after). Results in poi_reg.log (selftest:).",
      opts = { { "OFF", "0" }, { "ON", "1" } } },
    { name = "SELF-TEST: CLAIM A PASS TIER", dvar = "bw_selftest_bp",
      desc = "Lets the self-test claim the first reached, unclaimed Blackwing Pass tier (a claim is kept for good).",
      opts = { { "ON", "1" }, { "OFF", "0" } } },
    { name = "SELF-TEST: CLEAN UP PERKS", dvar = "bw_selftest_cleanup",
      desc = "After the tour, takes back the Blackwing perks the self-test bought.",
      opts = { { "ON", "1" }, { "OFF", "0" } } },
    { name = "SELF-TEST: OPEN PAGES", dvar = "bw_selftest_open",
      desc = "Experimental: the menu self-test also opens BO7 pages by name (bw_selftest_open_list) and closes them again.",
      opts = { { "OFF", "0" }, { "ON", "1" } } },
  }

  local K = rawget(G, "KRONOS")
  if type(K) == "table" and type(K.onRequire) == "function" then
    pcall(K.onRequire, function() if ST.alive then pcall(startTimer) end end)
  end
  pcall(startTimer)
  log("v" .. ST.version .. " loaded (bw_selftest " .. getDvar("bw_selftest", "0") .. ", trigger file "
    .. (rawget(G, "BLACKWING_SELFTEST_ON") == true and "present" or "absent") .. ")")
end
