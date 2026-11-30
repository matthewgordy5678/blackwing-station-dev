-- Blackwing Station: NATIVE PAGES (mods/blackwing_menu) v1.0, 11-29.
-- Owner: "I don't wanna press f6, I wanna scroll what's there already" / "have our menu integrated into bo7".
-- Puts the rest of our menu (F5 rules, F7 PLAY options, WEAPONS, SANDBOX, MODES party modes, BOTS, RELICS, holocrons,
-- career numbers) INTO BO7's own SETTINGS page as real option rows (BO7's own Dropdown / ToggleButton widgets, scrolled
-- and changed like every stock setting). Settings opens from the lobby and from the pause menu, so in-match rows work.
--
-- Mechanism = the one Kronos itself uses for its own rows in BO7's settings (Assets/Lua/ui/LUIFPSCounter.lua,
-- hookDebugOptions: "Unlock Everything", "Zombies Test Bots", "Mystery Box Weapons" ...). BO7's global OPTIONS table:
--   OPTIONS[0x7bf7f57679e8d050](tab, controller, sectionIndex) -> the tab's sections { name, autoId, list = groups },
--      group = { name, list = items }, item = { sb = <scriptbundle hash> }  (tab[0x08b72e07b55c3ac0] == OPTIONS.TabIds.X)
--   OPTIONS[0xe7686f7a9907efd8](sb) / OPTIONS[0x9f6c4b08602983fb](sb, controller) -> one option's data:
--      type "ToggleButton" / "Dropdown", name, desc, labels, value(c) -> 1-based index, action(c, index).
-- We append our own sections (one per F7 tab) to the chosen tab(s) and answer the option data for our own ids.
-- Kronos re-wraps those three OPTIONS functions every time a settings menu is built unless the slot already holds its
-- own wrapper, and a second Kronos wrapper doubles its Debug rows. So our hook sits ON TOP of Kronos's as a callable
-- table (Kronos only wraps plain functions, so it leaves the slot alone) and is put in only after Kronos's own hook is
-- there (checked by asking for Kronos's "Unlock Everything" row), or right after a settings menu was built.
--
-- Every row runs the EXISTING code: the F7 item's own act()/val() (blackwing_menu_post.lua exposes BLACKWING_MENU.TABS,
-- .S, .lists, .api for this), the F5 rows' bw_rule_* dvars (BLACKWING_MENU.ruleRows from blackwing_rules_post.lua), the
-- holocron api (BLACKWING_MENU.holocrons) and the Star Wars gun dvars (bw_sw_weapons / bw_sw_box / bw_sw_gauntlet /
-- bw_sw_gg_kills, read by scripts/zm_blackwing_weapons.gsc). Nothing is copied; F7 / F5 stay as hidden fallbacks.
-- Not here (other agents' pages): heroes (Operators grid), perks / ammo mods / field upgrades (Augments), Select Match
-- modes + our maps (native modes), map layouts (blackwing_rooms), battle pass. HUD themes are already native: Kronos
-- lists every blackwing_hud_styles theme in BO7's own HUD theme list (KRONOS.hud.registerTheme).
--
-- Dvars: bw_native_pages 0 = off (stock settings untouched).
--        bw_native_settings_tab "" = auto: the best gameplay-like settings tab (ZOMBIE / GAMEPLAY / GAME_SETUP / MATCH /
--          GENERAL / INTERFACE) AND Kronos's DEBUG tab; "debug" = only DEBUG; any OPTIONS.TabIds name = only that tab.
--        bw_native_settings_style "sections" (own headers, default) | "merge" (rows added to the tab's first list).
-- Log lines (cod25\poi_reg.log): "k1 mod: native pages: ...". BLACKWING_NATIVE_PAGES = this file's own table.
do
  local G = _G
  local old = rawget(G, "BLACKWING_NATIVE_PAGES")
  if type(old) == "table" then old.alive = false end
  local P = { alive = true, version = "1.0", logged = {}, byId = {}, idOf = {}, nextId = 0, handlers = {},
    builds = 0, tabsSeen = {}, mineBRT = setmetatable({}, { __mode = "k" }) }
  rawset(G, "BLACKWING_NATIVE_PAGES", P)

  local CL = rawget(G, "CLUA")
  local hashDvar = rawget(G, "xhashdvar") or rawget(G, "PushXHashDvar") or (type(CL) == "table" and CL.PushXHashDvar)
  local hashName = rawget(G, "xhash") or rawget(G, "PushXHash") or (type(CL) == "table" and CL.PushXHash)
  local unpackT = rawget(G, "unpack") or table.unpack

  local function log(s)
    local K = rawget(G, "KRONOS")
    if type(K) == "table" and type(K.log) == "function" then pcall(K.log, "native pages: " .. tostring(s)) end
  end
  local function once(key, s)
    if P.logged[key] == s then return end
    P.logged[key] = s
    log(s)
  end

  -- Kronos hash constants: KRONOS.H(hex, kind) (kind 3 = scriptbundle id), cached.
  local hc = {}
  local function H(hex, kind)
    local ck = hex .. ":" .. tostring(kind or 0)
    local v = hc[ck]
    if v ~= nil then return v or nil end
    local K = rawget(G, "KRONOS")
    if type(K) == "table" and type(K.H) == "function" then
      local ok, r = pcall(K.H, hex, kind)
      if ok then v = r end
    end
    hc[ck] = (v ~= nil) and v or false
    return v
  end

  -- option / section field keys (same table as Kronos's OK in LUIFPSCounter.lua)
  local OK = { id = "08b72e07b55c3ac0", sb = "7228576e3216368b", type = "a79439ef7bfa9c2d", name = "c4bcadba8e631b86",
    desc = "0cc44970c8397929", labels = "4bc513f856980a8a", value = "7ce4fd9430e80cea", action = "6568640b035a56df",
    def = "1230e315819fab00", list = "de7843f98867b161", autoId = "488ca93aa60dc466" }
  local F_SECTIONS, F_DATA1, F_DATA2 = "7bf7f57679e8d050", "e7686f7a9907efd8", "9f6c4b08602983fb"
  local OPT_MENUS = { "62fef28ef5004504", "8b6bb2344d54f08f" }
  local MARK = "__bw_native_pages"

  local function k(name) return H(OK[name]) end
  local function autoX(t)
    local X = rawget(G, "XHash")
    if type(X) == "table" and type(X.SetAutoXHashMetatable) == "function" then
      local ok, r = pcall(X.SetAutoXHashMetatable, t, 0)
      if ok and r ~= nil then return r end
    end
    return t
  end

  -- ------------------------------------------------------------------ dvars (same helpers as the other menu files)
  local function field(t, key)
    if t == nil then return nil end
    local ok, v = pcall(function() return t[key] end)
    if ok and v ~= nil then return v end
    if type(hashName) == "function" and type(key) == "string" then
      ok, v = pcall(function() return t[hashName(key)] end)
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
    local f = field(rawget(G, "Dvar"), "GetDvarString") or field(rawget(G, "Dvar"), "0x254084d7ca2317bb")
    if type(f) == "function" then
      local ok, v = pcall(f, dkey(name))
      if ok and v ~= nil and tostring(v) ~= "" then return tostring(v) end
    end
    return def
  end
  local function setDvar(name, val)
    local s = tostring(val)
    local f = field(rawget(G, "Dvar"), "SetDvarString")
    if type(f) == "function" then pcall(f, dkey(name), s) end
    if getDvar(name, nil) ~= s then
      local exec = field(rawget(G, "Engine"), "ExecNow") or field(rawget(G, "Engine"), "0xeb81a5136c5503e4")
      if type(exec) == "function" then pcall(exec, "set " .. name .. " \"" .. s .. "\"", 0) end
    end
  end
  local function enabled() return getDvar("bw_native_pages", "1") ~= "0" end

  -- ------------------------------------------------------------------ F7 bridge (runs F7's own items)
  local function BM()
    local m = rawget(G, "BLACKWING_MENU")
    if type(m) == "table" then return m end
    return nil
  end
  local function S() local m = BM(); return m and type(m.S) == "table" and m.S or nil end
  local function L(name) local m = BM(); return m and type(m.lists) == "table" and m.lists[name] or nil end
  local function f7item(tabName, prefix)
    local m = BM()
    if not m or type(m.TABS) ~= "table" then return nil end
    for _, tb in ipairs(m.TABS) do
      if tb.name == tabName then
        local items = tb.items or tb.baseItems
        if type(items) == "table" then
          for _, it in ipairs(items) do
            if type(it) == "table" and type(it.label) == "string" and it.label:sub(1, #prefix) == prefix then return it end
          end
        end
      end
    end
    return nil
  end
  local function valOf(it)
    if not it or type(it.val) ~= "function" then return "" end
    local ok, v = pcall(it.val)
    return ok and tostring(v) or ""
  end
  local function inMatch()
    local f = field(rawget(G, "Engine"), "InFrontend")
    if type(f) ~= "function" then return false end
    local ok, v = pcall(f)
    return ok and v == false
  end
  local function runAct(spec, it, d, right)
    local m = BM()
    if not m or not it or type(it.act) ~= "function" then return end
    local before = m.status
    m.lastWasRight = right and true or false
    local ok, err = pcall(it.act, d)
    m.lastWasRight = false
    m.dirty = true
    if not ok then spec.last = "error " .. tostring(err)
    elseif m.status ~= before and m.status ~= nil then spec.last = tostring(m.status)
    else spec.last = "done" end
    log("settings: " .. tostring(spec.name) .. " -> " .. spec.last)
  end

  -- ------------------------------------------------------------------ row specs
  -- spec = { key, name, desc, kind = "toggle" | "list", get() -> bool (toggle), set(bool), labels() -> {str},
  --          index() -> n, choose(n), match = true when it only works during a match }
  local SPECS
  local function reg(spec)
    if not spec then return nil end
    local hex = P.idOf[spec.key]
    if not hex then
      P.nextId = P.nextId + 1
      hex = string.format("5a6db1ac%08x", P.nextId)
      P.idOf[spec.key] = hex
    end
    spec.hex = hex
    local id = H(hex, 3)
    if id == nil then return nil end
    local prev = P.byId[id]
    if prev and prev.last then spec.last = prev.last end
    P.byId[id] = spec
    spec.id = id
    return spec
  end
  local function inName(name, match) return match and (name .. " (in match)") or name end

  local function tItem(key, tab, prefix, name, match)
    local it = f7item(tab, prefix)
    if not it then once("miss:" .. key, "F7 row missing: " .. tab .. " / " .. prefix); return nil end
    local spec = { key = key, name = inName(name, match), desc = it.desc, kind = "toggle", match = match }
    spec.get = function() return valOf(it) == "ON" end
    spec.set = function(want) if want ~= spec.get() then runAct(spec, it, 1, false) end end
    return spec
  end
  -- L/R cyclers: put the index one step before the wanted one, then let F7's act(+1) step onto it (its own push / status /
  -- in-match guard). If F7 refused (guard), the old index is put back.
  local function stepItem(key, tab, prefix, name, labels, getIdx, setIdx, right)
    local it = f7item(tab, prefix)
    if not it then once("miss:" .. key, "F7 row missing: " .. tab .. " / " .. prefix); return nil end
    local spec = { key = key, name = name, desc = it.desc, kind = "list" }
    spec.labels = labels
    spec.index = getIdx
    spec.choose = function(v)
      local n = #labels()
      if n < 1 or v < 1 or v > n or getIdx() == v then return end
      local before = getIdx()
      setIdx(((v - 2) % n) + 1)
      runAct(spec, it, 1, right)
      if getIdx() ~= v then setIdx(before) end
    end
    return spec
  end
  -- pick-and-run (F7 "L/R pick, Enter apply"): set F7's own pick index, then run the item's apply branch (act(nil)).
  local function pickItem(key, tab, prefix, name, labelsOf, setIdx, match)
    local it = f7item(tab, prefix)
    if not it then once("miss:" .. key, "F7 row missing: " .. tab .. " / " .. prefix); return nil end
    local spec = { key = key, name = inName(name, match), desc = it.desc, kind = "list", match = match }
    spec.labels = function()
      local out = { "Choose" }
      for _, s in ipairs(labelsOf()) do out[#out + 1] = s end
      return out
    end
    spec.index = function() return 1 end
    spec.choose = function(v)
      if v <= 1 then return end
      setIdx(v - 1)
      runAct(spec, it, nil, false)
    end
    return spec
  end
  -- buttons: variants = { { label, right } } (right = F7's "click >" variant)
  local function btnItem(key, tab, prefix, name, variants, match)
    local it = f7item(tab, prefix)
    if not it then once("miss:" .. key, "F7 row missing: " .. tab .. " / " .. prefix); return nil end
    local spec = { key = key, name = inName(name, match), desc = it.desc, kind = "list", match = match }
    spec.labels = function()
      local out = { "Ready" }
      for _, vv in ipairs(variants) do out[#out + 1] = vv[1] end
      return out
    end
    spec.index = function() return 1 end
    spec.choose = function(v)
      local vv = variants[v - 1]
      if vv then runAct(spec, it, nil, vv[2]) end
    end
    return spec
  end
  local function infoRow(key, name, desc, textFn)
    local spec = { key = key, name = name, desc = desc, kind = "list" }
    spec.labels = function() local ok, s = pcall(textFn); return { ok and tostring(s) or "-" } end
    spec.index = function() return 1 end
    spec.choose = function() end
    return spec
  end
  local function f7info(key, tab, prefix, name)
    local it = f7item(tab, prefix)
    if not it then return nil end
    return infoRow(key, name, it.desc, function() return valOf(it) end)
  end
  local function dvarToggle(key, name, desc, dvar, def)
    local spec = { key = key, name = name, desc = desc, kind = "toggle" }
    spec.get = function() return getDvar(dvar, def) == "1" end
    spec.set = function(want)
      setDvar(dvar, want and "1" or "0")
      spec.last = dvar .. " = " .. (want and "1" or "0")
      log("settings: " .. dvar .. " = " .. (want and "1" or "0"))
    end
    return spec
  end
  -- getFn / setFn (optional, 11-29 PERK ICON SIZE): the row's own value reader / writer (row.get / row.set), for a
  -- setting whose dvar only exists in a match (the owner file keeps the pick in memory and pushes it in later)
  local function dvarList(key, name, desc, dvar, opts, def, getFn, setFn)
    local spec = { key = key, name = name, desc = desc, kind = "list" }
    spec.labels = function() local out = {}; for i, o in ipairs(opts) do out[i] = o[1] end; return out end
    spec.index = function()
      local v = getDvar(dvar, def)
      if type(getFn) == "function" then
        local okG, gv = pcall(getFn)
        if okG and gv ~= nil and tostring(gv) ~= "" then v = tostring(gv) end
      end
      for i, o in ipairs(opts) do if o[2] == v then return i end end
      return 1
    end
    spec.choose = function(v)
      local o = opts[v]
      if not o then return end
      if type(setFn) == "function" then pcall(setFn, o[2]) else setDvar(dvar, o[2]) end
      log("settings: " .. dvar .. " = " .. o[2])
    end
    return spec
  end

  local function titleCase(s)
    -- words with a digit stay upper case (BO7, BO3, PAP3, 75HP)
    return (tostring(s):lower():gsub("(%a)([%w']*)", function(a, b)
      if b:find("%d") then return a:upper() .. b:upper() end
      return a:upper() .. b
    end))
  end
  local function listLabels(name, fn)
    return function()
      local out, lst = {}, L(name)
      if type(lst) == "table" then for i, e in ipairs(lst) do out[i] = fn(e, i) end end
      return out
    end
  end
  local function sGet(fieldName, offset)
    return function() local s = S(); return s and ((tonumber(s[fieldName]) or 0) + (offset or 0)) or 1 end
  end
  local function sSet(fieldName, offset)
    return function(i) local s = S(); if s then s[fieldName] = i - (offset or 0) end end
  end
  local function mSet(fieldName) return function(i) local m = BM(); if m then m[fieldName] = i end end end

  -- ------------------------------------------------------------------ the sections (one per F7 tab / page)
  local function add(list, spec) local s = reg(spec); if s then list[#list + 1] = s end end

  -- Rows other files publish in the F5 rule-row shape { name, dvar, desc, opts = { { label, value } } } (first option =
  -- default): BLACKWING_QOL.rows, BLACKWING_PARITY.sections, BLACKWING_SELFTEST.rows, BLACKWING_GEOPROBE.rows ...
  -- A table may give .sections = { { id, name, rows } } or a flat .rows (then one section called `name`). Read lazily.
  local function dvarSection(secs, prefix, id, name, rows)
    if type(rows) ~= "table" then return 0 end
    local q = {}
    for _, row in ipairs(rows) do
      if type(row) == "table" and type(row.dvar) == "string" and type(row.opts) == "table" and #row.opts > 0 then
        -- an option may be { label, value }, { label = , value = } or a plain string (label = value); an optional
        -- row.default (BLACKWING_AUGMENTS.rows) is the value used while the dvar is unset, else the first option's
        local opts = {}
        for _, o in ipairs(row.opts) do
          local lab, val
          if type(o) == "table" then
            lab = o[1] or o.label or o.name
            val = o[2]; if val == nil then val = o.value end
            if val == nil then val = lab end
          elseif o ~= nil then
            lab, val = o, o
          end
          if lab ~= nil then opts[#opts + 1] = { titleCase(lab), tostring(val) } end
        end
        if #opts > 0 then
          local def = row.default ~= nil and tostring(row.default) or opts[1][2]
          add(q, dvarList(prefix .. row.dvar, titleCase(row.name or row.dvar), row.desc, row.dvar, opts, def,
            type(row.get) == "function" and row.get or nil, type(row.set) == "function" and row.set or nil))
        end
      end
    end
    if #q == 0 then return 0 end
    name = tostring(name)
    if name:find("BLACKWING STATION", 1, true) ~= 1 then name = "BLACKWING STATION: " .. name end
    secs[#secs + 1] = { id = tostring(id), name = name, rows = q }
    return #q
  end
  local function sharedRows(secs, globalName, id, name, fileName)
    local g = rawget(G, globalName)
    local n = 0
    if type(g) == "table" then
      if type(g.sections) == "table" and #g.sections > 0 then
        for i, s in ipairs(g.sections) do
          if type(s) == "table" then
            n = n + dvarSection(secs, globalName .. ".", s.id or (id .. "_" .. i), s.name or name, s.rows)
          end
        end
      else
        n = dvarSection(secs, globalName .. ".", id, name, g.rows)
      end
    end
    if n == 0 then
      once("noshared:" .. globalName, globalName .. " rows not published yet (" .. tostring(fileName) .. "); left out this time")
    end
    return n
  end

  -- "add N computers": F7's requestComputers takes one at a time (one Forge spawn dvar), so the F7 "+1 Computer" item
  -- is run once now and then every 2 s until N were asked for (stops when the match ends or this file reloads).
  local function getRoot()
    local Lu = rawget(G, "LUI")
    local f = field(Lu, "GetRoot")
    if type(f) == "function" then
      local ok, r = pcall(f)
      if ok and r ~= nil then return r end
    end
    return field(Lu, "primaryRoot")
  end
  local function stopQueue()
    if P.qTimer then pcall(function() P.qTimer:closeTree() end) end
    P.qTimer = nil
    P.queue = nil
  end
  local function addComputers(spec, it, n)
    if not inMatch() then runAct(spec, it, nil, false); return end
    stopQueue()
    runAct(spec, it, nil, false)
    if n <= 1 then return end
    P.queue = { left = n - 1, spec = spec, it = it }
    local scr = getRoot()
    local Lu = rawget(G, "LUI")
    if not scr or type(Lu) ~= "table" or type(Lu.UIElement) ~= "table" then
      spec.last = "only 1 added (no UI timer)"; P.queue = nil; return
    end
    local ok = pcall(function()
      local t = Lu.UIElement.new()
      pcall(function() t:SetHandleMouse(false) end)
      scr:addElement(t)
      P.qTimer = t
      local loop
      loop = function()
        if not P.alive or P.qTimer ~= t or not P.queue or P.queue.left < 1 or not inMatch() then
          if P.qTimer == t then stopQueue() end
          return
        end
        local okw, anim = pcall(function() return t:Wait(2000) end)
        if okw and anim then
          anim.onComplete = function()
            local q = P.queue
            if P.alive and P.qTimer == t and q and q.left > 0 and inMatch() then
              runAct(q.spec, q.it, nil, false)
              q.left = q.left - 1
            end
            loop()
          end
        else
          stopQueue()
        end
      end
      loop()
    end)
    if not ok then spec.last = "only 1 added (timer error)"; stopQueue() end
    log("settings: add " .. n .. " computers requested (1 every 2 s)")
  end

  local function buildSpecs()
    local m = BM()
    if m and type(m.syncFromDvars) == "function" then pcall(m.syncFromDvars) end
    local secs = {}

    -- MATCH RULES: F5 rules + F7 PLAY options (set before the match; most also count in a match)
    local r = {}
    add(r, tItem("play.enabled", "PLAY", "Blackwing Mod", "Blackwing Station Mod"))
    add(r, stepItem("play.preset", "PLAY", "Mode Preset", "Mode Preset",
      listLabels("PRESETS", function(e) return tostring(e.label) end), sGet("presetIdx"), sSet("presetIdx"), false))
    local rows = m and m.ruleRows
    if type(rows) == "table" then
      for _, row in ipairs(rows) do
        if type(row) == "table" and type(row.dvar) == "string" and type(row.opts) == "table" then
          local opts = {}
          for i, o in ipairs(row.opts) do opts[i] = { titleCase(o[1]), tostring(o[2]) } end
          add(r, dvarList("rule." .. row.dvar, titleCase(row.name), row.desc, row.dvar, opts, opts[1] and opts[1][2] or "0"))
        end
      end
    else
      once("norules", "F5 rule rows not published yet (blackwing_rules_post.lua); rules rows left out this time")
    end
    add(r, stepItem("play.startpts", "PLAY", "Starting Points Bonus", "Starting Points Bonus",
      function() local l = L("START_PTS_LABELS"); return type(l) == "table" and l or {} end, sGet("startPtsIdx"), sSet("startPtsIdx"), false))
    add(r, stepItem("play.maxplayers", "PLAY", "Lobby Max Players", "Lobby Max Players (lobby only)",
      listLabels("MAX_PLAYERS_OPTS", function(e) return tostring(e) .. " Players" end), sGet("maxPlayersIdx"), sSet("maxPlayersIdx"), false))
    add(r, tItem("play.roundammo", "PLAY", "Round Ammo Refill", "Round Ammo Refill"))
    add(r, tItem("play.regen", "PLAY", "Fast Health Regen", "Fast Health Regen"))
    add(r, tItem("play.meleeww", "PLAY", "Wonder Weapon Melee Slot", "Wonder Weapon Melee Slot"))
    add(r, tItem("play.keepperks", "PLAY", "Keep Perks on Down", "Keep Perks on Down"))
    do
      -- 11-29 MAX ZOMBIES (BO3 option): the same value as F7 PLAY > Max Zombies (BLACKWING_MENU.maxZombies -> bw_max_zombies)
      local MZ = { 0, 24, 32, 48, 56, 64 }
      local spec = { key = "play.maxzombies", name = "Max Zombies", kind = "list",
        desc = "Zombies alive at once, like BO3: Default (BO7's own spawning) / 24 / 32 / 48 / 56 / 64. Below BO7's number the round spawner waits; above it Forge Tools tops the round up (Forge Tools on)." }
      spec.labels = function() return { "Default", "24", "32", "48", "56", "64" } end
      spec.index = function()
        local MM = rawget(G, "BLACKWING_MENU")
        local cur = (type(MM) == "table" and tonumber(MM.maxZombies)) or 0
        for i, v in ipairs(MZ) do if v == cur then return i end end
        return 1
      end
      spec.choose = function(v)
        local MM = rawget(G, "BLACKWING_MENU")
        if type(MM) == "table" then MM.maxZombies = MZ[v] or 0 end
        log("settings: MAX ZOMBIES = " .. tostring(MZ[v] or 0))
      end
      add(r, spec)
    end
    do
      local it = f7item("PLAY", "Camera View")
      if it then
        local spec = { key = "play.camera", name = "Camera View", desc = it.desc, kind = "list" }
        spec.labels = function() return { "First Person", "Third Person" } end
        spec.index = function() local s = S(); return (s and s.thirdPerson) and 2 or 1 end
        spec.choose = function(v) local s = S(); if s and ((v == 2) ~= (s.thirdPerson and true or false)) then runAct(spec, it, nil, false) end end
        add(r, spec)
      end
    end
    secs[#secs + 1] = { id = "bw_rules", name = "BLACKWING STATION: MATCH RULES", rows = r }

    -- QUALITY OF LIFE: zombie counter + point sharing rows from blackwing_qol_post.lua (BLACKWING_QOL.rows, same shape
    -- as the F5 rule rows; read here at build time because that file may load after this one)
    sharedRows(secs, "BLACKWING_QOL", "bw_qol", "BLACKWING STATION: QUALITY OF LIFE", "blackwing_qol_post.lua")

    -- ARMORY (WEAPONS): Star Wars guns + gauntlets (dvars) and the in-match gun actions
    local w = {}
    add(w, dvarToggle("sw.weapons", "Star Wars Guns",
      "Our Star Wars guns (BO7 guns with our names and the name shown by the ammo). Needed for the box swap below.",
      "bw_sw_weapons", "0"))
    add(w, dvarToggle("sw.box", "Star Wars Guns in the Mystery Box",
      "A Mystery Box gun is swapped for one of our Star Wars guns (wonder weapons are kept).", "bw_sw_box", "1"))
    add(w, dvarToggle("sw.gauntlet", "Star Wars Gun Gauntlet",
      "19-rung Star Wars gun ladder: kills move you to the next gun. Wins over the BO7 Gun Gauntlet below.", "bw_sw_gauntlet", "0"))
    add(w, dvarList("sw.ggkills", "Gauntlet Kills per Gun", "Kills needed on each rung of the Star Wars Gun Gauntlet.",
      "bw_sw_gg_kills", { { "5", "5" }, { "10", "10" }, { "15", "15" }, { "20", "20" }, { "25", "25" } }, "10"))
    add(w, stepItem("modes.gg", "MODES", "Gun Gauntlet", "Gun Gauntlet (BO7 Guns)",
      function() local l = L("GG_LABELS"); return type(l) == "table" and l or {} end, sGet("ggMode", 1), sSet("ggMode", 1), false))
    -- (weapons agent 11-29) ALL our BO3 guns: rows from blackwing_weapons_post.lua (BLACKWING_WEAPONS.rows, same shape
    -- as the F5 rule rows; read at build time). Picking a gun sets bw_wp_give_<row>; zm_blackwing_weapons.gsc gives it.
    local bww = rawget(G, "BLACKWING_WEAPONS")
    if type(bww) == "table" and type(bww.rows) == "table" then
      for _, row in ipairs(bww.rows) do
        if type(row) == "table" and type(row.dvar) == "string" and type(row.opts) == "table" then
          add(w, dvarList("bww." .. row.dvar, tostring(row.name), row.desc, row.dvar, row.opts, row.def or "0"))
        end
      end
    else
      once("nobww", "weapon rows not published yet (blackwing_weapons_post.lua); our BO3 gun rows left out this time")
    end
    add(w, pickItem("wpn.ww", "WEAPONS", "Wonder Weapon", "Give Wonder Weapon",
      listLabels("WW_LIST", function(e) return tostring(e[2]) end), mSet("wwIdx"), true))
    add(w, pickItem("wpn.ar", "WEAPONS", "Assault / Marksman Rifle", "Give Rifle",
      listLabels("AR_LIST", function(e) return tostring(e[2]) end), mSet("arIdx"), true))
    add(w, pickItem("wpn.gun", "WEAPONS", "SMG / Shotgun / Heavy", "Give SMG / Shotgun / Heavy",
      listLabels("GUN_LIST", function(e) return tostring(e[2]) end), mSet("gunIdx"), true))
    add(w, btnItem("wpn.raygun", "WEAPONS", "Give Ray Gun", "Give Ray Gun", { { "Ray Gun", false }, { "Ray Gun Mark II", true } }, true))
    add(w, pickItem("wpn.pap", "WEAPONS", "Pack-a-Punch Held Gun", "Pack-a-Punch Held Gun",
      listLabels("PAP_LIST", function(e) return tostring(e[2]) end), sSet("papIdx"), true))
    add(w, pickItem("wpn.rarity", "WEAPONS", "Weapon Rarity Upgrade", "Held Gun Rarity",
      listLabels("RARITY_LIST", function(e) return tostring(e[2]) end), sSet("rarIdx"), true))
    add(w, btnItem("wpn.max", "WEAPONS", "Max Loadout", "Max Loadout (PaP III + Gold + Perks)", { { "Apply", false } }, true))
    add(w, tItem("wpn.rapid", "WEAPONS", "Rapid Fire", "Rapid Fire + Instant Reload", true))
    add(w, btnItem("wpn.refill", "WEAPONS", "Refill All Ammo", "Refill All Ammo", { { "Refill", false } }, true))
    secs[#secs + 1] = { id = "bw_armory", name = "BLACKWING STATION: ARMORY", rows = w }

    -- SANDBOX
    local x = {}
    add(x, tItem("sb.god", "SANDBOX", "God Mode", "God Mode"))
    add(x, tItem("sb.ignore", "SANDBOX", "Invisible to Zombies", "Invisible to Zombies"))
    add(x, tItem("sb.infammo", "SANDBOX", "Infinite Ammo", "Infinite Ammo"))
    add(x, btnItem("sb.armor", "SANDBOX", "Golden Armor", "Armor", { { "Golden Armor", false }, { "3 Armor Plates", true } }, true))
    add(x, tItem("sb.field", "SANDBOX", "Infinite Field Upgrade", "Infinite Field Upgrade", true))
    add(x, stepItem("sb.dmg", "SANDBOX", "Weapon Damage Multiplier", "Weapon Damage Multiplier",
      listLabels("DMG_LIST", function(e) return tostring(e[2]) end), sGet("dmgIdx"), sSet("dmgIdx"), false))
    add(x, tItem("sb.esp", "SANDBOX", "Zombie ESP", "Zombie ESP (Through Walls)", true))
    add(x, tItem("sb.chain", "SANDBOX", "Chain-Reaction", "Chain-Reaction Explosive Kills", true))
    add(x, tItem("sb.pinata", "SANDBOX", "Kill Pinata", "Kill Pinata (Extra Power-Ups)", true))
    add(x, stepItem("sb.speed", "SANDBOX", "Movement Speed", "Movement Speed",
      listLabels("SPEEDS", function(e) return tostring(e) .. "x" end), sGet("speedIdx"), sSet("speedIdx"), true))
    do
      local it = f7item("SANDBOX", "Movement Speed")
      if it then
        local spec = { key = "sb.grav", name = "Low Gravity (Force Jump)", desc = it.desc, kind = "toggle" }
        spec.get = function() local s = S(); return s and s.forceJump and true or false end
        spec.set = function(want) if want ~= spec.get() then runAct(spec, it, nil, false) end end
        add(x, spec)
      end
    end
    add(x, pickItem("sb.powerup", "SANDBOX", "Drop Power-Up", "Drop Power-Up",
      function() local l = L("POWERUP_LABELS"); return type(l) == "table" and l or {} end, sSet("puIdx"), true))
    add(x, btnItem("sb.essence", "SANDBOX", "+50K / +250K Essence", "Add Essence", { { "+50,000", false }, { "+250,000", true } }, true))
    add(x, btnItem("sb.zombies", "SANDBOX", "Kill All / Freeze All", "Zombies", { { "Kill All", false }, { "Freeze / Unfreeze", true } }, true))
    add(x, pickItem("play.jump", "PLAY", "Jump to Round", "Jump to Round",
      listLabels("RJ_LIST", function(e) return "Round " .. tostring(e) end), sSet("rjIdx"), true))
    add(x, btnItem("play.skip", "PLAY", "Skip +1 Round", "Skip Rounds", { { "+1 Round", false }, { "+5 Rounds", true } }, true))
    secs[#secs + 1] = { id = "bw_sandbox", name = "BLACKWING STATION: SANDBOX", rows = x }

    -- PARTY MODES + CHALLENGES (F7 MODES tab; Select Match modes are the native modes file's)
    local md = {}
    add(md, tItem("modes.oitc", "MODES", "One in the Chamber", "One in the Chamber", true))
    add(md, tItem("modes.sharp", "MODES", "Sharpshooter", "Sharpshooter (Random Gun Cycle)", true))
    add(md, tItem("modes.knife", "MODES", "Knife Only", "Knife Only (+1x XP)"))
    add(md, btnItem("modes.sam", "MODES", "Start S.A.M.", "S.A.M. Trial (45 s)", { { "Start", false } }, true))
    add(md, btnItem("modes.horde", "MODES", "Start Horde Rush", "Horde Rush (60 s)", { { "Start", false } }, true))
    add(md, pickItem("modes.boss", "MODES", "Spawn Boss", "Spawn Boss / HVT",
      listLabels("BOSS_LIST", function(e) return tostring(e[2]) end), sSet("bossIdx"), true))
    add(md, btnItem("modes.clear", "MODES", "Clear Spawned Bosses", "Clear Spawned Bosses", { { "Clear", false } }, true))
    secs[#secs + 1] = { id = "bw_party", name = "BLACKWING STATION: PARTY MODES", rows = md }

    -- BO3 -> BO7 PARITY rows (blackwing_parity_post.lua): MUTATORS, EVENTS & HOLOCRONS / HUD EXTRAS / HOST TOOLS
    sharedRows(secs, "BLACKWING_PARITY", "bw_par", "BLACKWING STATION: BO3 EXTRAS", "blackwing_parity_post.lua")

    -- COMPUTER TEAMMATES (F7 BOTS)
    local b = {}
    add(b, infoRow("bots.count", "Computers in This Match", "Friendly computer teammates alive now (GSC publishes bw_comp_count).",
      function() return tostring(tonumber(getDvar("bw_comp_count", "0")) or 0) end))
    do
      local it = f7item("BOTS", "Spawn +1 Computer")
      if it then
        local spec = { key = "bots.add", name = inName("Add Computer Teammates", true), desc = it.desc, kind = "list", match = true }
        spec.labels = function() return { "Ready", "Add 1", "Add 5" } end
        spec.index = function() return 1 end
        spec.choose = function(v)
          if v == 2 then addComputers(spec, it, 1) elseif v == 3 then addComputers(spec, it, 5) end
        end
        add(b, spec)
      end
    end
    do
      -- 11-29 SMART COMPUTERS (Bot Brain on / off for real bots + zombie computers), same value as F7 BOTS
      local spec = { key = "bots.smart", name = "Smart Computers", kind = "list",
        desc = "The Bot Brain drives your computer teammates (gun, armor, perks, hero, squads, follow, revive). ON by default; OFF leaves them to BO7's own AI." }
      spec.labels = function() return { "ON", "OFF" } end
      spec.index = function()
        local MM = rawget(G, "BLACKWING_MENU")
        return (type(MM) == "table" and MM.smartComp == false) and 2 or 1
      end
      spec.choose = function(v)
        local MM = rawget(G, "BLACKWING_MENU")
        if type(MM) == "table" then MM.smartComp = (v ~= 2) end
        log("settings: SMART COMPUTERS = " .. ((v ~= 2) and "ON" or "OFF"))
      end
      add(b, spec)
    end
    do
      -- 11-29 ZOMBIE TEAMMATES (Bot Brain): the same value as F7 BOTS > Zombie Teammates (BLACKWING_MENU.zombTeam)
      local ZT = { 0, 4, 8, 16, 24, 48 }
      local spec = { key = "bots.zombteam", name = "Zombie Teammates", kind = "list",
        desc = "Friendly ZOMBIE computer teammates on top of the real bot players: OFF (default) / 4 / 8 / 16 / 24 / 48. Works in the lobby and in the match (more join, fewer are dismissed). Needs Forge Tools on." }
      spec.labels = function() return { "OFF", "4", "8", "16", "24", "48" } end
      spec.index = function()
        local MM = rawget(G, "BLACKWING_MENU")
        local cur = (type(MM) == "table" and tonumber(MM.zombTeam)) or 0
        for i, v in ipairs(ZT) do if v == cur then return i end end
        return 1
      end
      spec.choose = function(v)
        local MM = rawget(G, "BLACKWING_MENU")
        if type(MM) == "table" then MM.zombTeam = ZT[v] or 0 end
        log("settings: ZOMBIE TEAMMATES = " .. tostring(ZT[v] or 0))
      end
      add(b, spec)
    end
    add(b, btnItem("bots.regroup", "BOTS", "Regroup Computers", "Regroup Computers", { { "Regroup", false } }, true))
    add(b, btnItem("bots.dismiss", "BOTS", "Dismiss All Computers", "Dismiss All Computers", { { "Dismiss", false } }, true))
    add(b, btnItem("bots.arm", "BOTS", "Arm All Bots", "Arm Computers (Ray Gun Mk II)", { { "Arm", false } }, true))
    add(b, btnItem("bots.heal", "BOTS", "Heal & Refill", "Heal & Refill Squad", { { "Heal", false } }, true))
    add(b, btnItem("bots.kick", "BOTS", "Kick All Computers", "Kick All Computers", { { "Kick", false } }, true))
    secs[#secs + 1] = { id = "bw_bots", name = "BLACKWING STATION: COMPUTER TEAMMATES", rows = b }

    -- RELICS + XP (F7 RELICS base rows)
    local rl = {}
    add(rl, stepItem("relic.xp", "RELICS", "Base Rank XP Multiplier", "Base Rank XP Multiplier",
      function() local o = {}; for i = 1, 10 do o[i] = i .. "x" end; return o end, sGet("xpMult"), sSet("xpMult"), false))
    add(rl, tItem("relic.broke", "RELICS", "Relic: Start Broke", "Relic: Start Broke (+1x XP)"))
    add(rl, tItem("relic.lowhp", "RELICS", "Relic: Glass Cannon", "Relic: Glass Cannon 75 HP (+1x XP)"))
    add(rl, tItem("relic.slow", "RELICS", "Relic: Heavy Boots", "Relic: Heavy Boots 0.85x (+1x XP)"))
    add(rl, tItem("relic.knife", "RELICS", "Relic: Knife Only", "Relic: Knife Only (+1x XP)"))
    add(rl, f7info("relic.total", "RELICS", "Total Effective XP", "Total Effective XP"))
    secs[#secs + 1] = { id = "bw_relics", name = "BLACKWING STATION: RELICS & XP", rows = rl }

    -- CURSED HOLOCRONS (same api as the F7 RELICS list and the RelicSelectMenu tiles)
    local hapi = m and m.holocrons
    if type(hapi) == "table" and type(hapi.items) == "table" then
      local hl = {}
      add(hl, infoRow("holo.points", "Holocron Points", "Selected holocrons and their tier points (a Cursed reward every 3 points).",
        function()
          local p, c = 0, 0
          if type(hapi.points) == "function" then p, c = hapi.points() end
          return tostring(p) .. " pts / " .. tostring(c) .. " selected"
        end))
      for _, src in ipairs(hapi.items) do
        local h = src
        if type(h) == "table" and type(h.id) == "string" then
          local rar = ({ "Grim", "Sinister", "Wicked" })[tonumber(h.pts) or 0] or "Holocron"
          local spec = { key = "holo." .. h.id, name = tostring(h.name) .. " (" .. rar .. " +" .. tostring(h.pts) .. ")",
            desc = tostring(h.desc or ""), kind = "toggle" }
          spec.get = function() local ok, v = pcall(hapi.selected, h); return ok and v and true or false end
          spec.set = function(want)
            pcall(hapi.select, h, want and true or false)
            spec.last = (want and "ON" or "OFF")
            log("settings: holocron " .. h.id .. " " .. spec.last)
          end
          add(hl, spec)
        end
      end
      secs[#secs + 1] = { id = "bw_holocrons", name = "BLACKWING STATION: CURSED HOLOCRONS", rows = hl }
    end

    -- CAREER numbers (read-only)
    local c = {}
    add(c, f7info("career.hero", "RELICS", "Career: Active Hero", "Active Hero"))
    add(c, f7info("career.perks", "RELICS", "Career: Owned Perks", "Owned Blackwing Perks"))
    add(c, f7info("career.miles", "RELICS", "Career: Milestones", "Milestones Done"))
    add(c, f7info("career.kills", "RELICS", "Career: Total Kills", "Total Kills"))
    add(c, f7info("career.rounds", "RELICS", "Career: Best / Total Rounds", "Best / Total Rounds"))
    secs[#secs + 1] = { id = "bw_career", name = "BLACKWING STATION: CAREER", rows = c }

    -- SELF-TEST: the automatic self-test switch rows from blackwing_selftest_post.lua (BLACKWING_SELFTEST.rows, same
    -- shape as the QoL rows; read here at build time because that file may load after this one). Last, so the ids of
    -- every row above stay the same.
    local stt = rawget(G, "BLACKWING_SELFTEST")
    local strows = type(stt) == "table" and stt.rows or nil
    if type(strows) == "table" then
      local q = {}
      for _, row in ipairs(strows) do
        if type(row) == "table" and type(row.dvar) == "string" and type(row.opts) == "table" then
          local opts = {}
          for i, o in ipairs(row.opts) do opts[i] = { titleCase(o[1]), tostring(o[2]) } end
          add(q, dvarList("selftest." .. row.dvar, titleCase(row.name), row.desc, row.dvar, opts, opts[1] and opts[1][2] or "0"))
        end
      end
      secs[#secs + 1] = { id = "bw_selftest", name = "BLACKWING STATION: SELF-TEST", rows = q }
    else
      once("noselftest", "self-test rows not published yet (blackwing_selftest_post.lua); SELF-TEST section left out this time")
    end

    -- more rows other agents publish (read lazily, left out until their file is loaded): the geometry probe and a
    -- second parity batch. Same { name, dvar, desc, opts } shape, .rows or .sections.
    sharedRows(secs, "BLACKWING_GEOPROBE", "bw_geoprobe", "BLACKWING STATION: GEO PROBE", "geoprobe file")
    sharedRows(secs, "BLACKWING_PARITY2", "bw_par2", "BLACKWING STATION: BO3 EXTRAS 2", "parity file 2")
    -- perk / augment settings (blackwing_augments_post.lua; its rows carry a `default`) and the hero assault rows
    sharedRows(secs, "BLACKWING_AUGMENTS", "bw_augments", "BLACKWING STATION: PERKS & AUGMENTS", "blackwing_augments_post.lua")
    sharedRows(secs, "BLACKWING_HEROASSAULT", "bw_heroassault", "BLACKWING STATION: HERO ASSAULT", "hero assault file")
    sharedRows(secs, "BLACKWING_TESTMODE", "bw_testmode", "BLACKWING STATION: TEST MODE", "blackwing_testmode_post.lua")
    sharedRows(secs, "BLACKWING_HARVESTTEST", "bw_harvesttest", "BLACKWING STATION: HARVEST FEAST TEST", "blackwing_harvesttest_post.lua")
    -- RELIC MAKER picker rows (tools\relic_maker.pyw; blackwing_relicmaker_post.lua is only in the mod while switched on)
    sharedRows(secs, "BLACKWING_RELICMAKER", "bw_relicmaker", "BLACKWING STATION: RELIC MAKER", "blackwing_relicmaker_post.lua")
    -- REAL BOTS (11-29): COMPUTER PLAYERS (REAL BOTS) 0-3 always; the private match test steps only while test_bots >= 1
    sharedRows(secs, "BLACKWING_PLAYERBOTS", "bw_playerbots", "BLACKWING STATION: COMPUTER PLAYERS", "blackwing_playerbots_post.lua")

    SPECS = secs
    return secs
  end

  -- ------------------------------------------------------------------ option data for one of our rows
  local function descOf(spec)
    local d = tostring(spec.desc or "")
    if spec.match then d = d .. "  Works during a match (Settings from the pause menu)." end
    if spec.last and spec.last ~= "" then d = d .. "  Last: " .. spec.last end
    return d
  end
  local function dataOf(spec)
    local t, id = {}, spec.id
    t[k("id")] = id; t[k("sb")] = id
    t[k("name")] = spec.name
    t[k("desc")] = descOf(spec)
    t[k("def")] = 1
    if spec.kind == "toggle" then
      t[k("type")] = "ToggleButton"
      t[k("labels")] = { "Off", "On" }
      t[k("value")] = function()
        local ok, v = pcall(spec.get)
        return (ok and v) and 2 or 1
      end
      t[k("action")] = function(_, v)
        local ok, err = pcall(spec.set, tonumber(v) == 2)
        if not ok then log("settings: " .. spec.key .. " error " .. tostring(err)) end
      end
    else
      local okL, labels = pcall(spec.labels)
      if not okL or type(labels) ~= "table" or #labels == 0 then labels = { "-" } end
      t[k("type")] = "Dropdown"
      t[k("labels")] = labels
      t[k("value")] = function()
        local ok, v = pcall(spec.index)
        v = ok and tonumber(v) or 1
        if v < 1 or v > #labels then v = 1 end
        return v
      end
      t[k("action")] = function(_, v)
        local ok, err = pcall(spec.choose, tonumber(v) or 1)
        if not ok then log("settings: " .. spec.key .. " error " .. tostring(err)) end
      end
    end
    return autoX(t)
  end

  -- ------------------------------------------------------------------ which settings tab(s) get our sections
  local PREFER = { "ZOMBIE", "GAMEPLAY", "GAME_SETUP", "GAMESETUP", "MATCH", "GENERAL", "INTERFACE" }
  local SKIP = { DEBUG = true, GRAPHICS = true, CODHQ = true, CODCASTER = true, FILE_MANAGEMENT = true, NONE = true }
  local function tabIds()
    local O = rawget(G, "OPTIONS")
    local TI = type(O) == "table" and field(O, "TabIds") or nil
    return type(TI) == "table" and TI or nil
  end
  -- TabIds may be a LockTable (BO7 locks some tables: pairs() can come back empty, a missing key can throw), so the
  -- names are read with pairs AND probed one by one, each read in pcall.
  local PROBE = { "ZOMBIES", "ZOMBIE", "ZM", "GAMEPLAY", "GAME_SETUP", "GAMESETUP", "GAME_SETTINGS", "MATCH_SETTINGS",
    "GENERAL", "INTERFACE", "ACCESSIBILITY", "CONTROLLER", "KEYBOARD_MOUSE", "AUDIO", "ACCOUNT", "ACCOUNT_NETWORK", "DEBUG" }
  local function tget(TI, name)
    local ok, v = pcall(function() return TI[name] end)
    if ok then return v end
    return nil
  end
  local function tabNames(TI)
    local names, seen = {}, {}
    pcall(function()
      for name in pairs(TI) do
        if type(name) == "string" and not seen[name] then seen[name] = true; names[#names + 1] = name end
      end
    end)
    for _, name in ipairs(PROBE) do
      if not seen[name] and tget(TI, name) ~= nil then seen[name] = true; names[#names + 1] = name end
    end
    table.sort(names)
    return names
  end
  local function targets()
    local TI = tabIds()
    if not TI then return {} end
    local want = tostring(getDvar("bw_native_settings_tab", "")):upper()
    local out = {}
    if want ~= "" and want ~= "AUTO" then
      local v = tget(TI, want)
      if v ~= nil then out[#out + 1] = { name = want, id = v } end
      return out
    end
    if P.namesFor ~= TI then P.names = tabNames(TI); P.namesFor = TI end
    local names = P.names
    local best
    for _, pat in ipairs(PREFER) do
      for _, name in ipairs(names) do
        if not SKIP[name] and name:find(pat, 1, true) then best = name; break end
      end
      if best then break end
    end
    if best then out[#out + 1] = { name = best, id = tget(TI, best) } end
    local dbgId = tget(TI, "DEBUG")
    if dbgId ~= nil then out[#out + 1] = { name = "DEBUG", id = dbgId } end
    return out
  end
  local function targetOf(tab)
    if type(tab) ~= "table" and type(tab) ~= "userdata" then return nil end
    local ok, id = pcall(function() return tab[k("id")] end)
    if not ok or id == nil then return nil end
    for _, t in ipairs(targets()) do
      if t.id == id then return t.name end
    end
    return nil
  end

  local function sectionsFor(orig, tab, c, tabName)
    local stock = orig(tab, c)
    local out = {}
    if type(stock) == "table" then for i, s in ipairs(stock) do out[i] = s end end
    local specs = buildSpecs()
    local rowsN = 0
    local style = getDvar("bw_native_settings_style", "sections")
    if style == "merge" and out[1] ~= nil then
      -- rows appended to the tab's first list (no own headers): copy section 1 + group 1, never change BO7's tables
      local s1 = out[1]
      local groups = s1[k("list")]
      local g1 = type(groups) == "table" and groups[1] or nil
      local items = {}
      if g1 and type(g1[k("list")]) == "table" then for i, it in ipairs(g1[k("list")]) do items[i] = it end end
      for _, sec in ipairs(specs) do
        for _, spec in ipairs(sec.rows) do items[#items + 1] = autoX({ [k("sb")] = spec.id }); rowsN = rowsN + 1 end
      end
      local ng = {}
      if type(groups) == "table" then for i, g in ipairs(groups) do ng[i] = g end end
      ng[1] = autoX({ [k("name")] = g1 and g1[k("name")], [k("list")] = items })
      out[1] = autoX({ [k("name")] = s1[k("name")], [k("autoId")] = s1[k("autoId")] or "bw_native", [k("list")] = ng })
    else
      for _, sec in ipairs(specs) do
        if #sec.rows > 0 then
          local items = {}
          for _, spec in ipairs(sec.rows) do items[#items + 1] = autoX({ [k("sb")] = spec.id }) end
          rowsN = rowsN + #items
          local group = autoX({ [k("name")] = sec.name, [k("list")] = items })
          out[#out + 1] = autoX({ [k("name")] = sec.name, [k("autoId")] = sec.id, [k("list")] = { group } })
        end
      end
    end
    once("tab:" .. tabName, "settings: " .. #specs .. " Blackwing sections / " .. rowsN .. " rows added to settings tab "
      .. tabName .. " (style " .. style .. ", BO7 sections " .. (type(stock) == "table" and #stock or 0) .. ")")
    return out
  end

  P.handlers.sections = function(orig, tab, c, idx, ...)
    if not P.alive or not enabled() then return orig(tab, c, idx, ...) end
    local okT, tabName = pcall(targetOf, tab)
    if not okT or not tabName then return orig(tab, c, idx, ...) end
    local ok, secs = pcall(sectionsFor, orig, tab, c, tabName)
    if not ok or type(secs) ~= "table" then
      once("secerr", "settings: section build error " .. tostring(secs) .. " (stock sections kept)")
      return orig(tab, c, idx, ...)
    end
    if idx then
      local s = secs[idx]
      return s and s[k("list")]
    end
    return secs
  end
  local function ourData(sb)
    if sb == nil or not P.alive or not enabled() then return nil end
    local okS, spec = pcall(function() return P.byId[sb] end)
    if not okS or not spec then return nil end
    local ok, d = pcall(dataOf, spec)
    if ok then return d end
    once("dataerr:" .. tostring(spec.key), "settings: data error " .. tostring(spec.key) .. " " .. tostring(d))
    return nil
  end
  P.handlers.data1 = function(orig, sb, ...)
    local d = ourData(sb)
    if d then return d end
    return orig(sb, ...)
  end
  P.handlers.data2 = function(orig, sb, c, ...)
    local d = ourData(sb)
    if d then return d end
    return orig(sb, c, ...)
  end

  -- ------------------------------------------------------------------ install on BO7's OPTIONS table
  -- callable table: BO7 calls OPTIONS[key](...) as before; Kronos sees a non-function and does not wrap it again.
  -- The current BLACKWING_NATIVE_PAGES handler is looked up on every call, so a reload of this file just takes over.
  local function callable(inner, which)
    local t = { inner = inner }
    t[MARK] = which
    return setmetatable(t, { __call = function(self, ...)
      local f = rawget(self, "inner")
      local cur = rawget(G, "BLACKWING_NATIVE_PAGES")
      local h = type(cur) == "table" and cur.alive and type(cur.handlers) == "table" and cur.handlers[which] or nil
      if h then return h(f, ...) end
      return f(...)
    end })
  end
  local function ours(v) return type(v) == "table" and rawget(v, MARK) ~= nil end
  local SLOTS = { { F_SECTIONS, "sections" }, { F_DATA1, "data1" }, { F_DATA2, "data2" } }
  local function installed(O)
    for _, s in ipairs(SLOTS) do
      local key = H(s[1])
      local okv, v = pcall(function() return O[key] end)
      if not okv or not ours(v) then return false end
    end
    return true
  end
  local function kronosHooked(O)
    local key, kid = H(F_DATA1), H("5a6d0000000000a1", 3)
    if key == nil or kid == nil then return false end
    local f = O[key]
    if type(f) ~= "function" and not ours(f) then return false end
    local ok, d = pcall(f, kid)
    if not ok or d == nil then return false end
    local okn, n = pcall(function() return d[k("name")] end)
    return okn and n == "Unlock Everything"
  end
  local function tryInstall(force)
    if not P.alive or not enabled() then return false end
    local O = rawget(G, "OPTIONS")
    if type(O) ~= "table" then return false end
    local TI = tabIds()
    if not TI then return false end
    if installed(O) then return true end
    if tget(TI, "DEBUG") ~= nil and not force and not kronosHooked(O) then return false end
    local n = 0
    for _, s in ipairs(SLOTS) do
      local key = H(s[1])
      if key ~= nil then
        local cur = O[key]
        if type(cur) == "function" then
          local okw = pcall(function() O[key] = callable(cur, s[2]) end)
          if okw then n = n + 1 end
        end
      end
    end
    local names = {}
    for _, name in ipairs(tabNames(TI)) do names[#names + 1] = name .. "=" .. tostring(tget(TI, name)) end
    local tg = {}
    for _, t in ipairs(targets()) do tg[#tg + 1] = t.name end
    log("settings: OPTIONS hooked (" .. n .. "/3 slots" .. (force and ", after a settings build" or ", Kronos hook seen") ..
      ") TabIds [" .. table.concat(names, " ") .. "] -> our sections go to [" .. table.concat(tg, ", ") .. "]")
    return installed(O)
  end

  -- ------------------------------------------------------------------ MenuBuilder hook (settings menus being built)
  local optRefs
  local function isOptRef(ref)
    if not optRefs then
      optRefs = {}
      for _, hx in ipairs(OPT_MENUS) do local h = H(hx); if h ~= nil then optRefs[tostring(h)] = true end end
    end
    return optRefs[tostring(ref)] == true
  end
  local function pack(...) return { n = select("#", ...), ... } end
  local function hookBuilder()
    local MB = rawget(G, "MenuBuilder")
    if type(MB) ~= "table" then return end
    local orig = field(MB, "BuildRegisteredType")
    if type(orig) ~= "function" or P.mineBRT[orig] then return end
    local wrapper = function(ref, ...)
      if not P.alive then return orig(ref, ...) end
      local opt = false
      pcall(function() opt = isOptRef(ref) end)
      if opt then pcall(tryInstall, false) end
      local r = pack(orig(ref, ...))
      P.builds = P.builds + 1
      if opt or P.builds % 25 == 0 then pcall(tryInstall, opt) end
      return unpackT(r, 1, r.n)
    end
    P.mineBRT[wrapper] = true
    pcall(function() MB.BuildRegisteredType = wrapper end)
    if field(MB, "BuildRegisteredType") ~= wrapper and type(hashName) == "function" then
      pcall(function() MB[hashName("BuildRegisteredType")] = wrapper end)
    end
    log("MenuBuilder.BuildRegisteredType hooked=" .. tostring(field(MB, "BuildRegisteredType") == wrapper))
  end

  if H(OK.id) == nil then
    log("v" .. P.version .. " not started: KRONOS.H missing")
    return
  end
  pcall(hookBuilder)
  pcall(tryInstall, false)
  log("v" .. P.version .. " loaded (Blackwing rows in BO7 Settings: rules, armory, sandbox, party modes, computers, relics, "
    .. "holocrons, career; dvar bw_native_pages 0 = off)")
end
