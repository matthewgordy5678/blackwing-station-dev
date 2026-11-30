-- Blackwing Station: our heroes INSIDE BO7's own OPERATORS lobby page (Zombies lobby: PLAY / WEAPONS / OPERATORS / CAREER).
-- Mechanism (same as Kronos's own HUD-editor "PERK ICONS" tab and scoreboard "OBJECTIVE" tab, LUIFPSCounter.lua):
--  1. MenuBuilder.BuildRegisteredType is wrapped to spot the Operators page widget when the lobby builds that tab
--     (menu names are FNV-1a 64 of the lowercase name, e.g. zmplaymenu = 7b4082f076a1aac5; see OPS_REAL / OPS_HEX / dvars below).
--     11-29: real BO7 names first (OperatorSelectScreen, SoloOperatorSelectMenu, MPOperatorMenu ...), then guessed
--     names, then the tabIndex guess; or the lobby tab page above an operator-only widget (OperatorSelectButton ...).
--     Pictures: getMat cache expires after 2 s and the portrait/banner are re-applied every 2 s (white-picture fix).
--  2. LUI.TabManager.SetTabs is wrapped: a tab list set up by the Operators page gets our era tabs appended to BO7's
--     own tabs (BO7's operators stay on BO7's tabs). Focusing one of our tabs shows the hero list inside the page;
--     focusing a BO7 tab removes it again.
--  3. If the Operators page has no TabManager tabs, a native BO7 button "BLACKWING HEROES" is added to the page
--     (and F6 opens it); the hero list then has its own era chips.
--  Hero rows / action buttons are BO7's own ZMMenuButton widgets (the ones Kronos builds for its Start Match tile).
-- Picking a hero sets the F7 HEROES dvars (bw_hero, bw_hero_grp, bw_hero_skin) + F7's in-memory S when reachable, and
-- bw_hero_body = look-alike BO7 body (BLACKWING_HERO_BODIES / O.bodyMap / h.playas_body). The body is played through
-- Forge Tools' "play as" (dvar scr_gb_playas) 8 s into the match (dvar bw_hero_playas 0 turns that off).
-- Blackwing main-menu HEROES (blackwing_frontend_post.lua) still calls O.openMenu(): inside the Operators page when it
-- is open, else as the old full-screen page. Locals only (BLACKWING_OPERATORS is the existing shared table).
do
  local G = _G
  local old = rawget(G, "BLACKWING_OPERATORS")
  if type(old) == "table" and old.alive then
    old.alive = false
    if old.drop then pcall(old.drop) end
  end
  local O = { alive = true, open = false, era = 1, pg = 0, cur = 1, hits = {}, seen = {}, seenN = 0, tabSeen = {}, tabSeenN = 0,
    buildDepth = 0, buildRank = 0, eaten = {}, ms = 0, bodyMap = (type(old) == "table" and type(old.bodyMap) == "table") and old.bodyMap or {},
    learnedHex = (type(old) == "table") and old.learnedHex or nil,
    tabPages = setmetatable({}, { __mode = "k" }), opWidgets = setmetatable({}, { __mode = "k" }) }
  rawset(G, "BLACKWING_OPERATORS", O)
  -- 11-29 CHARACTERS LOAD: Lua cannot CREATE a dvar, and the whole Lua state is rebuilt at map load, so a lobby pick in
  -- a fresh game was lost (15:55 + 16:15 tests). The picks live in O.pickMem AND as one entry "bwhero=v1.v2..." (ENTRY_KEYS
  -- order, "-" = empty) in Kronos's own dvar kronos_bo6_var: it exists in the lobby, survives the map load, and Kronos's
  -- custom_scripts\mp_bo6_store.gsc saves it to its store file (restart-proof) - the same path custom_perks uses for
  -- "bo7cp=". zm_blackwing_heroes.gsc (bwh_import) creates + fills the pick dvars from that entry at match start;
  -- syncPicks below writes picks into the dvars once they exist and keeps the entry up to date.
  O.pickMem = (type(old) == "table" and type(old.pickMem) == "table") and old.pickMem or {}
  O.pickPushed = (type(old) == "table" and type(old.pickPushed) == "table") and old.pickPushed or {}
  local PICK_KEYS = { "bw_hero", "bw_hero_grp", "bw_hero_skin", "bw_hero_body", "bw_hero_outfit", "bw_hero_outfit_name", "bw_op_skin",
    "bw_comp_pick_1", "bw_comp_pick_2", "bw_comp_pick_3", "bw_comp_pick_4", "bw_comp_pick_5",
    "bw_comp_pick_name_1", "bw_comp_pick_name_2", "bw_comp_pick_name_3", "bw_comp_pick_name_4", "bw_comp_pick_name_5" }
  local PICK_SET = {}
  for _, k in ipairs(PICK_KEYS) do PICK_SET[k] = true end
  local ENTRY_DVAR, ENTRY_KEY = "kronos_bo6_var", "bwhero"
  local ENTRY_KEYS = { "bw_hero", "bw_hero_grp", "bw_hero_skin", "bw_hero_body", "bw_hero_outfit", "bw_op_skin",
    "bw_comp_pick_1", "bw_comp_pick_2", "bw_comp_pick_3", "bw_comp_pick_4", "bw_comp_pick_5" }
  do local e = {}; for i = 1, #ENTRY_KEYS do e[i] = "-" end; O.entryEmpty = table.concat(e, ".") end

  local CL = rawget(G, "CLUA")
  local hashName = rawget(G, "xhash") or rawget(G, "PushXHash") or (type(CL) == "table" and CL.PushXHash)
  local hashDvar = rawget(G, "xhashdvar") or rawget(G, "PushXHashDvar") or (type(CL) == "table" and CL.PushXHashDvar)
  local hashAsset = rawget(G, "xhashasset") or (type(CL) == "table" and CL.PushXHashAsset)
  local unpackT = rawget(G, "unpack") or table.unpack

  local function log(s)
    local K = rawget(G, "KRONOS")
    if type(K) == "table" and type(K.log) == "function" then pcall(K.log, "blackwing operators: " .. tostring(s)) end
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

  -- Kronos hash constant from hex (KRONOS.H), xhash("0x..") as fallback.
  local khCache = {}
  local function KH(hex)
    if khCache[hex] ~= nil then return khCache[hex] or nil end
    local v
    local K = rawget(G, "KRONOS")
    if type(K) == "table" and type(K.H) == "function" then
      local ok, r = pcall(K.H, hex)
      if ok then v = r end
    end
    if v == nil and type(hashName) == "function" then
      local ok, r = pcall(hashName, "0x" .. (hex:gsub("^0+", "")))
      if ok then v = r end
    end
    khCache[hex] = (v ~= nil) and v or false
    return v
  end

  -- "xhash: #x07b4082f076a1aac5" -> "7b4082f076a1aac5" (kind digit dropped, no leading zeros); plain names -> nil
  local function hexOf(ref)
    local s = tostring(ref)
    local h = s:match("#x%x(%x+)")
    if h then return (h:gsub("^0+", "")):lower() end
    return nil
  end

  local function dvarKey(name)
    if type(hashDvar) == "function" then
      local ok, h = pcall(hashDvar, name)
      if ok and h ~= nil then return h end
    end
    return name
  end

  local function getDvar(name, def)
    local f = field(rawget(G, "Dvar"), "GetDvarString") or field(rawget(G, "Dvar"), "0x254084d7ca2317bb")
    if type(f) == "function" then
      local ok, v = pcall(f, dvarKey(name))
      if ok and v ~= nil and tostring(v) ~= "" then return tostring(v) end
    end
    return def
  end

  local function setDvar(name, val)
    local s = tostring(val)
    if PICK_SET[name] then O.pickMem[name] = s end
    local f = field(rawget(G, "Dvar"), "SetDvarString")
    if type(f) == "function" then pcall(f, dvarKey(name), s) end
    local exec = field(rawget(G, "Engine"), "ExecNow") or field(rawget(G, "Engine"), "0xeb81a5136c5503e4")
    if type(exec) == "function" then pcall(exec, "set " .. name .. " \"" .. s .. "\"", 0) end
  end

  local function ctrl()
    local K = rawget(G, "KRONOS")
    if type(K) == "table" and type(K.ctrl) == "function" then
      local ok, c = pcall(K.ctrl)
      if ok and type(c) == "number" then return c end
    end
    return 0
  end

  local function inFrontend()
    local f = field(rawget(G, "Engine"), "InFrontend")
    if type(f) ~= "function" then return true end
    local ok, v = pcall(f)
    return not (ok and v == false)
  end
  local function inMatch() return not inFrontend() end

  local function getScreen()
    local getRoot = field(LUI, "GetRoot")
    if type(getRoot) == "function" then
      local ok, r = pcall(getRoot)
      if ok and r ~= nil then return r end
    end
    local pr = field(LUI, "primaryRoot")
    if pr ~= nil then return pr end
    local get = field(field(LUI, "UIRoot"), "GetRootForControllerIndex")
    if type(get) ~= "function" then return nil end
    local ok, e = pcall(get, 0)
    if not ok or e == nil then return nil end
    for _ = 1, 16 do
      local okp, up = pcall(function() return e:getParent() end)
      if not okp or up == nil or up == e then break end
      e = up
    end
    return e
  end

  local function parentOf(e)
    if e == nil then return nil end
    local ok, p = pcall(function() return e:getParent() end)
    if ok then return p end
    return nil
  end

  local function topOf(e)
    local cur = e
    for _ = 1, 80 do
      local p = parentOf(cur)
      if p == nil then return cur end
      cur = p
    end
    return cur
  end

  -- true while the element still hangs off the UI root (no parent, or a subtree cut off from the root = closed)
  local function attached(e)
    if e == nil or parentOf(e) == nil then return false end
    local s = getScreen()
    if s == nil then return true end
    return topOf(e) == topOf(s)
  end

  local function isUnder(e, anc)
    if e == nil or anc == nil then return false end
    local cur = e
    for _ = 1, 40 do
      if cur == anc then return true end
      cur = parentOf(cur)
      if cur == nil then return false end
    end
    return false
  end

  -- 11-29 WHITE IMAGES fix (as blackwing_frontend_post.lua / blackwing_battlepass_post.lua): Kronos makes our image
  -- textures AFTER our pages can first be built, and a material asked for that early is BO7's plain white stand-in; the
  -- old cache kept it forever. Entries now expire after 2 s (O.ms, advanced by the 250 ms timer) and the timer puts the
  -- portrait + banner back on every 2 s while the hero list shows (fresh = true skips the cache).
  local mats = {}
  local function getMat(name, fresh)
    if not name or name == "" then return nil end
    local c = mats[name]
    local now = O.ms or 0
    if fresh or c == nil or now - c.at >= 2000 then
      local ok, m = pcall(function() return RegisterMaterial(hashAsset and hashAsset(name) or name) end)
      c = { m = (ok and m) or false, at = now }
      mats[name] = c
    end
    return c.m or nil
  end

  local function makeFont()
    local fonts = rawget(G, "FONT_HANDLE")
    return field(fonts, "PrimaryBold") or field(fonts, "TertiaryMedium") or field(fonts, "SecondaryRegular")
  end

  local function rect(parent, rgb, a, l, r, t, b)
    local e = LUI.UIImage.new()
    e:SetAnchorsAndPosition(0, 1, 0, 1, l, r, t, b)
    e:SetRGB(rgb); e:SetAlpha(a, 0)
    parent:addElement(e)
    return e
  end

  local function image(parent, l, r, t, b)
    local e = LUI.UIImage.new()
    e:SetAnchorsAndPosition(0, 1, 0, 1, l, r, t, b)
    e:SetAlpha(0, 0)
    parent:addElement(e)
    return e
  end

  local function label(parent, font, size, rgb, l, r, t, b, text)
    local e = LUI.UIStyledText.new()
    e:SetAnchorsAndPosition(0, 1, 0, 1, l, r, t, b)
    if font then pcall(function() e:SetFont(font) end) end
    pcall(function() e:SetFontSize(size) end)
    pcall(function() e:SetAlignment(0) end)
    e:SetRGB(rgb)
    pcall(function() e:setText(text or "") end)
    parent:addElement(e)
    return e
  end

  local function setText(e, s) if e then pcall(function() e:setText(s or "") end) end end
  local function setAlpha(e, a) if e then pcall(function() e:SetAlpha(a, 0) end) end end

  -- ===== hero data (blackwing_heroes_data_post.lua) =====
  -- 11-29 (owner): the BO3 sections are the source of truth - same order and names as CoD.OutbreakHeroSections, and each
  -- hero's tab comes from the ported BO3 classifier (blackwing_hero_sections_data_post.lua, BLACKWING_HERO_SECTIONS.of);
  -- h.era is only the fallback when that file is missing.
  local ERA_TABS = {
    { id = 1, name = "CALL OF DUTY" }, { id = 2, name = "THE OLD REPUBLIC" }, { id = 3, name = "THE CLONE WARS" },
    { id = 4, name = "REIGN OF THE EMPIRE" }, { id = 5, name = "AGE OF REBELLION" }, { id = 6, name = "THE NEW REPUBLIC" },
    { id = 7, name = "RISE OF THE FIRST ORDER" }, { id = 8, name = "HOLIDAY" }, { id = 9, name = "LEGO" },
  }
  O.eraTabs_ = ERA_TABS

  local function allHeroes()
    local list = rawget(G, "BLACKWING_ALL_HEROES")
    if type(list) == "table" then return list end
    return {}
  end

  local secCache = setmetatable({}, { __mode = "k" })
  local function secOf(h)
    if type(h) ~= "table" then return 0 end
    local c = secCache[h]
    if c then return c end
    local S = rawget(G, "BLACKWING_HERO_SECTIONS")
    local s
    if type(S) == "table" and type(S.of) == "function" and h.name then
      local ok, r = pcall(S.of, h.name)
      if ok and type(r) == "number" then s = r end
    end
    s = s or tonumber(h.era) or 1
    secCache[h] = s
    return s
  end
  O.secOf = secOf

  local function heroAt(idx)
    local h = allHeroes()[(tonumber(idx) or 0) + 1]
    if type(h) == "table" then return h end
    return { idx = 0, name = "STOCK BO7 OPERATOR", cap = "STOCK", era = 0, img = "", perk = "Standard Issue", desc = "no hero perk active", grp = 0 }
  end

  -- BO7 operator skins through Forge Tools (scr_operator_skin) - only listed on the full-screen fallback page;
  -- inside the Operators page BO7's own tabs already hold BO7's operators.
  local OP_THUMBS = {}
  O.opThumbs = OP_THUMBS
  local function opCount()
    local n = tonumber(getDvar("gb_bot_skins", "")) or 0
    if n > 0 then
      if tostring(n) ~= getDvar("bw_op_count", "") then setDvar("bw_op_count", tostring(n)) end
      return n
    end
    return tonumber(getDvar("bw_op_count", "0")) or 0
  end
  local function opEntries()
    local out, n = {}, opCount()
    if n < 1 then
      out[1] = { opLoad = true, idx = -1, name = "LOAD BO7 OPERATORS", cap = "LOAD BO7 OPS", img = "bw_op_tile",
        perk = "BO7 operator skins", desc = "asks Forge Tools to count BO7's operator skins (works in a match; the list is remembered)" }
      return out
    end
    for i = 1, n do
      out[i] = { op = i, idx = -1 - i, name = "BO7 OPERATOR " .. i, cap = "BO7 OP " .. i,
        img = OP_THUMBS[i] and ("bw_op_" .. i) or "bw_op_tile", side = "BO7", perk = "Stock BO7 operator (no hero perk)",
        desc = "plays as BO7 operator skin " .. i .. " via Forge Tools (scr_operator_skin)" }
    end
    return out
  end

  local cacheSrc, cache = nil, {}
  local function eraList(ti, withOps)
    local tab = ERA_TABS[ti] or ERA_TABS[1]
    local all = allHeroes()
    if cacheSrc ~= all then cacheSrc = all; cache = {} end
    local c = cache[tab.id]
    if not c then
      c = {}
      for _, h in ipairs(all) do if type(h) == "table" and (tonumber(h.idx) or 0) > 0 and secOf(h) == tab.id then c[#c + 1] = h end end
      table.sort(c, function(a, b)
        local an, bn = string.upper(a.name or ""), string.upper(b.name or "")
        if an ~= bn then return an < bn end
        return (a.idx or 0) < (b.idx or 0)
      end)
      cache[tab.id] = c
    end
    if tab.id == 1 and withOps then
      local all2 = {}
      for _, h in ipairs(c) do all2[#all2 + 1] = h end
      for _, e in ipairs(opEntries()) do all2[#all2 + 1] = e end
      return all2
    end
    return c
  end

  local function heroSkin(h)
    local s = h and h.bo7_skin
    if type(s) == "string" and s ~= "" then return s end
    return ""
  end

  -- Update the F7 menu's private S table (local in blackwing_menu_post.lua) through debug upvalues, if available.
  local function syncF7(h)
    local M, dbg = rawget(G, "BLACKWING_MENU"), rawget(G, "debug")
    if type(M) ~= "table" or type(dbg) ~= "table" or type(dbg.getupvalue) ~= "function" then return false end
    local function up(fn, name)
      if type(fn) ~= "function" then return nil end
      for i = 1, 120 do
        local ok, n, v = pcall(dbg.getupvalue, fn, i)
        if not ok or n == nil then return nil end
        if n == name then return v end
      end
      return nil
    end
    local S = up(up(M.openFromTile, "pushAll"), "S")
    if type(S) ~= "table" then return false end
    S.heroIdx = h.idx or 0
    S.heroGrp = h.grp or 0
    M.dirty = true
    return true
  end

  -- Look-alike BO7 body for Forge "play as": O.bodyMap (filled by blackwing_hero_bodies_data_post.lua when installed),
  -- BLACKWING_HERO_BODIES (same file, whatever the load order), or h.playas_body in the hero data.
  O.bodyFor = function(h)
    if type(h) ~= "table" or (tonumber(h.idx) or 0) <= 0 then return "" end
    local b = O.bodyMap[h.idx] or h.playas_body
    if type(b) ~= "string" then
      local B = rawget(G, "BLACKWING_HERO_BODIES")
      if type(B) == "table" then b = B[h.idx] end
    end
    if type(b) == "string" then return b end
    return ""
  end

  local function pickHero(h)
    if type(h) ~= "table" then return end
    if h.opLoad then
      setDvar("scr_operator_skin", "list")
      O.status = inMatch() and "Counting BO7 operators..." or "BO7 operator list loads in a match (Forge Tools GSC); open this page in-game once"
      return
    end
    if h.op then
      setDvar("bw_op_skin", tostring(h.op))
      setDvar("bw_hero", "0"); setDvar("bw_hero_grp", "0"); setDvar("bw_hero_skin", ""); setDvar("bw_hero_body", "")
      pcall(function() syncF7({ idx = 0, grp = 0 }) end)
      if inMatch() then setDvar("scr_operator_skin", tostring(h.op)) end
      O.status = "SELECTED " .. h.name .. (inMatch() and " - applied" or " - applies when the match starts") .. " (hero pick cleared)"
      return
    end
    local body = O.bodyFor(h)
    setDvar("bw_op_skin", "")
    setDvar("bw_hero_body", body)
    setDvar("bw_hero", tostring(h.idx or 0))
    setDvar("bw_hero_grp", tostring(h.grp or 0))
    setDvar("bw_hero_skin", heroSkin(h))
    if inMatch() and body ~= "" and getDvar("bw_hero_playas", "1") ~= "0" then setDvar("scr_gb_playas", body) end
    local synced = false
    pcall(function() synced = syncF7(h) end)
    O.status = "SELECTED " .. tostring(h.name) .. "  -  " .. tostring(h.perk) .. (synced and "" or "  (F7 sync: dvars only)")
    log("picked hero " .. tostring(h.idx) .. " " .. tostring(h.name) .. " body=" .. (body ~= "" and body or "-") .. " f7sync=" .. tostring(synced))
  end
  -- ===== SIGNATURE PERKS (11-29, parity row MODES 75): each hero's BO3 signature perk (BLACKWING_HERO_EXTRAS.sig, from
  -- BO3 outbreak_any_sigperks_data.gsc) as the BO3 "own perk" rule: the effect x own_scale 1.5, plus kills pay 10 more.
  -- Applied through the EXISTING perk dvar bw_aug_perks ("idx:lv,..."), which zm_blackwing_perks.gsc already gives free
  -- to every real player at spawn (bw_aug_loadout_apply): the BO3 kind -> the BO7 Blackwing perk of the same kind (the BO3
  -- any-map perks, same names in BO7's 215). Our part is remembered in bw_hero_sig / bw_hero_sig_base so a hero change
  -- or the Augments page's own edits are kept apart. bw_hero_sig_on 0 = off. The BO3 shrine side rules (drinking another
  -- hero's perk: LIGHT / DARK good or bad effects, bonds, rivals) need the shrine in GSC and are not ported.
  local SIG_PERK = {
    dmg = { "Hard Hitter", 43, 0.15 }, hit_resist = { "Tough Hide", 41, 0.15 }, speed = { "Quick Feet", 42, 0.10 },
    pts_every = { "Bank Job", 24, 150 }, round_refill = { "Second Helping", 44 }, pts_kill = { "Bus Fare", 20, 15 },
    headshot = { "Warden's Key", 27, 0.5 }, ammo_kill = { "Tommy Drum", 28, 1 }, melee_stun = { "Shank", 29, 2 },
    heal_kill = { "Shipwreck", 38, 10 }, hit_shock = { "Cosmic Ray", 53 }, blast_resist = { "Lava Boots", 22, 0.67 },
    fall_immune = { "Vertigo", 30 }, dmg_near_box = { "Hut Warden", 47, 0.2 }, regen_near_box = { "Lift Music", 32 },
    melee_mult = { "Melee Macchiato", 162, 3 },
  }
  local FACTOR = { dmg = true, speed = true, headshot = true, dmg_near_box = true, hit_resist = true, blast_resist = true, melee_mult = true }
  local OWN_PTS = { "Fat Wallet", 3 }
  local perkIdxCache = {}
  local function perkIdx(name, fallback)
    if perkIdxCache[name] then return perkIdxCache[name] end
    local list = rawget(G, "BLACKWING_ALL_PERKS")
    local found
    if type(list) == "table" then
      for _, p in ipairs(list) do if type(p) == "table" and p.name == name then found = tonumber(p.idx); break end end
    end
    found = found or fallback
    perkIdxCache[name] = found
    return found
  end
  local function sigOf(h)
    local X = rawget(G, "BLACKWING_HERO_EXTRAS")
    local r = type(X) == "table" and type(X.sig) == "table" and type(h) == "table" and X.sig[tonumber(h.idx) or -1]
    if type(r) ~= "table" then return nil end
    return { side = r[1], perk = r[2], kind = r[3], val = tonumber(r[4]) or 1, words = r[5] }
  end
  O.sigOf = sigOf
  -- { [perk idx] = level } for a hero (empty for RANDOM / stock)
  local function sigLoadout(h)
    local out = {}
    if type(h) ~= "table" or (tonumber(h.idx) or 0) <= 0 then return out end
    local s = sigOf(h)
    if not s then return out end
    local X = rawget(G, "BLACKWING_HERO_EXTRAS")
    local scale = (type(X) == "table" and tonumber(X.own_scale)) or 1.5
    local m = SIG_PERK[s.kind]
    if m then
      local lv = 1
      if m[3] then
        local amount = FACTOR[s.kind] and math.abs(s.val - 1) or s.val
        lv = math.floor(amount * scale / m[3] + 0.5)
      end
      lv = math.max(1, math.min(6, lv))
      local idx = perkIdx(m[1], m[2])
      if idx then out[idx] = lv end
    end
    local own = perkIdx(OWN_PTS[1], OWN_PTS[2])
    if own then out[own] = math.max(out[own] or 0, 1) end
    return out
  end
  O.sigLoadout = sigLoadout
  local function parseLv(s)
    local t = {}
    for i, l in tostring(s or ""):gmatch("(%d+):(%d+)") do t[tonumber(i)] = tonumber(l) end
    return t
  end
  local function joinLv(t, keepZero)
    local keys = {}
    for i, l in pairs(t) do if keepZero or (l or 0) >= 1 then keys[#keys + 1] = i end end
    table.sort(keys)
    local out = {}
    for _, i in ipairs(keys) do out[#out + 1] = tostring(i) .. ":" .. tostring(t[i]) end
    return table.concat(out, ",")
  end
  local function mergeSig(why)
    local cur = parseLv(getDvar("bw_aug_perks", ""))
    local wrote, base = parseLv(getDvar("bw_hero_sig", "")), parseLv(getDvar("bw_hero_sig_base", ""))
    -- take our last part back out (only where the Augments page did not change that perk since)
    for i, w in pairs(wrote) do
      if cur[i] == w then
        if (base[i] or 0) >= 1 then cur[i] = base[i] else cur[i] = nil end
      end
    end
    local want = {}
    if getDvar("bw_hero_sig_on", "1") ~= "0" and not tonumber(getDvar("bw_op_skin", "")) then
      want = sigLoadout(heroAt(getDvar("bw_hero", "0")))
    end
    local nb, nw = {}, {}
    for i, l in pairs(want) do
      nb[i] = cur[i] or 0
      cur[i] = math.max(cur[i] or 0, l)
      nw[i] = cur[i]
    end
    local s = joinLv(cur)
    if s ~= getDvar("bw_aug_perks", "") then
      setDvar("bw_aug_perks", s)
      log("signature perk loadout (" .. tostring(why) .. "): bw_aug_perks = " .. (s ~= "" and s or "-"))
    end
    local sw, sb = joinLv(nw), joinLv(nb, true)
    if sw ~= getDvar("bw_hero_sig", "") then setDvar("bw_hero_sig", sw) end
    if sb ~= getDvar("bw_hero_sig_base", "") then setDvar("bw_hero_sig_base", sb) end
  end
  O.mergeSig = function(why) local ok, e = pcall(mergeSig, why); if not ok then log("signature perk merge error: " .. tostring(e)) end end

  -- shared with blackwing_operators_grid_post.lua (hero tiles inside BO7's own operator grid): the exact same pick path
  O.pickHero = function(h)
    local ok, e = pcall(pickHero, h)
    if not ok then log("pickHero error: " .. tostring(e)) end
    O.mergeSig("pick")
    if O.syncPicks then pcall(O.syncPicks) end -- saves the pick at once (the 1 s timer may not run in the lobby)
  end
  O.heroAt = heroAt
  O.allHeroes = allHeroes

  local function jumpToSelected(per)
    local h = heroAt(getDvar("bw_hero", "0"))
    for ti, tab in ipairs(ERA_TABS) do
      if tab.id == secOf(h) then
        for pos, e in ipairs(eraList(ti)) do
          if e.idx == h.idx then
            O.era, O.cur, O.pg = ti, pos, math.floor((pos - 1) / per)
            return
          end
        end
      end
    end
  end

  -- ===== BO7 native button (ZMMenuButton, as Kronos's Start Match tile) =====
  local BTN_HEX, PRESS_HEX, FOCUS_HEX = "3246871af1e086b7", "e7eefe998522ec88", "b0a3c7cac3e03af5"
  local LABEL_HEX = { "69f6cc5b1a5cbb83", "39f7fcec8fcb623d" }

  local function nativeButton(p, l, r, t, b, text, fn, onFocus)
    local MB = rawget(G, "MenuBuilder") or field(LUI, "MenuBuilder")
    local build = field(MB, "BuildRegisteredType")
    local ref = KH(BTN_HEX)
    if type(build) ~= "function" or ref == nil then return nil end
    local req = rawget(G, "requirexhash")
    if type(req) == "function" then pcall(req, ref) end
    local ok, btn = pcall(build, ref, { controllerIndex = ctrl() })
    if not ok or btn == nil then return nil end
    pcall(function() btn:SetAnchorsAndPosition(0, 1, 0, 1, l, r, t, b) end)
    local labels = {}
    for _, hx in ipairs(LABEL_HEX) do
      local key = KH(hx)
      local el = key ~= nil and field(btn, key) or nil
      if el ~= nil then
        local set = field(el, "setText")
        if type(set) == "function" then
          labels[#labels + 1] = { el = el, set = set }
          pcall(function() el.setText = function() end end) -- BO7's own data binding must not overwrite our text
        end
      end
    end
    if #labels == 0 then pcall(function() btn:closeTree() end); return nil end
    local lastFire = -1
    local function fire()
      local clk = (type(os) == "table" and type(os.clock) == "function") and os.clock() or nil
      if clk then
        if clk - lastFire < 0.3 then return end
        lastFire = clk
      end
      if O.alive and fn then pcall(fn) end
      pcall(O.refresh)
    end
    local pk, fk = KH(PRESS_HEX), KH(FOCUS_HEX)
    if pk ~= nil then pcall(function() btn:addEventHandler(pk, function() fire() end) end) end
    if fk ~= nil and onFocus then pcall(function() btn:addEventHandler(fk, function() if O.alive then pcall(onFocus); pcall(O.refresh) end end) end) end
    p:addElement(btn)
    local o = { el = btn, native = true }
    o.set = function(s) for _, L in ipairs(labels) do pcall(L.set, L.el, s or "") end end
    o.show = function(a) setAlpha(btn, a) end
    o.set(text)
    return o
  end

  local function drawnButton(p, font, l, r, t, b, text, fn, hits)
    local bg = rect(p, 0x141d30, 0.96, l, r, t, b)
    local acc = rect(p, 0xf1913e, 1, l, l + 4, t, b)
    local tx = label(p, font, 22, 0xffd798, l + 16, r - 8, t + math.floor((b - t - 24) / 2), b - 4, text)
    hits[#hits + 1] = { l = l, r = r, t = t, b = b, fn = function() if fn then fn() end end }
    local o = { el = bg, native = false }
    o.set = function(s) setText(tx, s) end
    o.show = function(a) setAlpha(bg, a * 0.96); setAlpha(acc, a); setAlpha(tx, a) end
    return o
  end

  local function makeButton(v, l, r, t, b, text, fn, onFocus)
    if v.native then
      local o = nativeButton(v.root, l, r, t, b, text, fn, onFocus)
      if o then v.nNative = (v.nNative or 0) + 1; return o end
      v.nFallback = (v.nFallback or 0) + 1
    end
    return drawnButton(v.root, v.font, l, r, t, b, text, fn, v.hits or O.hits)
  end

  -- ===== the hero panel =====
  -- mode "page": child of BO7's Operators page (native buttons, BO7 input passes through except our nav keys)
  -- mode "overlay": full-screen on the UI root (old page; drawn buttons, all input ours)
  local refresh

  local function dropView()
    local v = O.view
    O.view, O.hits = nil, {}
    if v and v.root then pcall(function() v.root:closeTree() end) end
  end

  local function perPage(v) return v.cols * v.rows end

  local function moveCursor(pos)
    local v = O.view
    if not v then return end
    local n = #eraList(O.era, v.mode == "overlay")
    O.cur = math.max(1, math.min(math.max(1, n), pos))
    O.pg = math.floor((O.cur - 1) / perPage(v))
  end

  local function setEra(ti)
    O.era = ((ti - 1) % #ERA_TABS) + 1
    O.pg, O.cur = 0, 1
  end

  local function buildView(parent, mode)
    dropView()
    local v = { mode = mode, parent = parent, native = (mode == "page") and getDvar("bw_ops_native_buttons", "1") ~= "0",
      chips = (mode == "overlay") or not O.eraTabs, font = makeFont(), cells = {}, chipEls = {} }
    local root = LUI.UIElement.new()
    root:SetAnchorsAndPosition(0, 1, 0, 1, 0, 1920, 0, 1080)
    pcall(function() root:SetHandleMouse(mode == "overlay") end)
    pcall(function() root:setPriority(mode == "overlay" and 1300 or 900) end)
    parent:addElement(root)
    v.root = root
    O.view = v
    local font = v.font
    local top = (mode == "overlay") and 130 or (tonumber(getDvar("bw_ops_top", "")) or 250)
    v.top = top
    if mode == "overlay" then
      rect(root, 0x05080f, 0.97, 0, 1920, 0, 1080)
      rect(root, 0x0d1421, 1, 0, 1920, 0, 110)
      rect(root, 0xff7628, 1, 0, 1920, 110, 114)
      -- bw_frontend_banner (1000x272), as the frontend page: blackwing_menu_banner (512x512) drew white in the owner's test
      local ban = image(root, 40, 360, 14, 101)
      local bm = getMat("bw_frontend_banner")
      if bm then pcall(function() ban:setImage(bm, 0); ban:SetAlpha(1, 0) end) end
      v.ban = ban
      label(root, font, 44, 0xffd798, 430, 1500, 24, 72, "OPERATORS  //  BLACKWING HEROES")
      v.closeBtn = makeButton(v, 1560, 1880, 30, 84, "BO7 MENU  [ESC]", function() O.close() end)
    else
      -- backdrop over BO7's operator list / 3D preview, below the page's tab bar (dvar bw_ops_top moves it)
      rect(root, 0x05080f, 0.95, 0, 1920, top - 12, 1000)
      rect(root, 0xff7628, 1, 40, 1880, top - 12, top - 9)
    end
    v.header = label(root, font, 26, 0xffd798, 60, 940, top, top + 34, "")
    local y = top + 44
    if v.chips then
      local tg = 6
      local tw = math.floor((1840 - (#ERA_TABS - 1) * tg) / #ERA_TABS)
      for ti, tab in ipairs(ERA_TABS) do
        local l = 40 + (ti - 1) * (tw + tg)
        local ch = makeButton(v, l, l + tw, y, y + 52, tab.name, function() setEra(ti) end)
        local bar = rect(root, 0xff7628, 0, l, l + tw, y + 52, y + 57)
        v.chipEls[ti] = { btn = ch, bar = bar }
      end
      y = y + 66
    end
    local rowH, gap = 60, 8
    local rows = math.floor((900 - y) / (rowH + gap))
    v.rows = math.max(4, math.min(10, rows))
    v.cols = 2
    for i = 1, perPage(v) do
      local col, row = math.floor((i - 1) / v.rows), (i - 1) % v.rows -- column-major: down the left column first
      local l = 60 + col * 444
      local t = y + row * (rowH + gap)
      local c = {}
      c.btn = makeButton(v, l, l + 424, t, t + rowH, "", function()
        local list = eraList(O.era, v.mode == "overlay")
        local pos = O.pg * perPage(v) + i
        if list[pos] then
          if v.native or O.cur == pos then pickHero(list[pos]) end
          O.cur = pos
        end
      end, function()
        local pos = O.pg * perPage(v) + i
        if eraList(O.era, v.mode == "overlay")[pos] then O.cur = pos end
      end)
      c.bar = rect(root, 0xff7628, 0, l - 10, l - 3, t, t + rowH)
      v.cells[i] = c
    end
    local py = y + v.rows * (rowH + gap) + 4
    v.prevBtn = makeButton(v, 60, 300, py, py + 56, "< PREV PAGE", function() moveCursor((O.pg - 1) * perPage(v) + 1) end)
    v.pageTxt = label(root, font, 22, 0xffffff, 320, 680, py + 16, py + 44, "")
    v.nextBtn = makeButton(v, 688, 928, py, py + 56, "NEXT PAGE >", function() moveCursor((O.pg + 1) * perPage(v) + 1) end)
    -- detail panel
    rect(root, 0x0d1421, 0.95, 960, 1880, y, py - 8)
    v.big = image(root, 990, 1290, y + 20, y + 320)
    v.name = label(root, font, 32, 0xffd798, 1310, 1870, y + 20, y + 60, "")
    v.meta = label(root, font, 18, 0x9fb3c8, 1310, 1870, y + 66, y + 90, "")
    v.perk = label(root, font, 22, 0xff7628, 1310, 1870, y + 100, y + 128, "")
    v.desc = label(root, font, 18, 0xffffff, 1310, 1870, y + 136, y + 216, "")
    v.body = label(root, font, 16, 0x9fb3c8, 990, 1870, y + 334, y + 356, "")
    v.selTxt = label(root, font, 18, 0x7ee787, 990, 1870, y + 364, y + 388, "")
    v.selBtn = makeButton(v, 968, 1400, py, py + 56, "SELECT HERO", function()
      local h = eraList(O.era, v.mode == "overlay")[O.cur]
      if h then pickHero(h) end
    end)
    v.rndBtn = makeButton(v, 1410, 1640, py, py + 56, "RANDOM", function() pickHero(heroAt(0)) end)
    v.stockBtn = makeButton(v, 1650, 1880, py, py + 56, "STOCK BO7", function()
      pickHero({ idx = 0, grp = 0, name = "STOCK BO7 OPERATOR", perk = "your BO7 operator, random hero perk each match" })
    end)
    v.statusTxt = label(root, font, 20, 0x7ee787, 60, 1860, py + 64, py + 88, "")
    local help
    if mode == "overlay" then
      help = "Q/E or LB/RB: era   Arrows/D-pad: move   PgUp/PgDn: page   Enter/A: select   R: random   Esc/B: back to BO7"
    elseif v.chips then
      help = "Q/E, Z/C or LB/RB: era   Arrows/D-pad: move   PgUp/PgDn: page   Enter/A: select   R: random   Esc/B: BO7's operators"
    else
      help = "Era tabs above (LB/RB)   Arrows/D-pad: move   PgUp/PgDn: page   Enter/A or click: select   R: random"
    end
    label(root, font, 16, 0x9fb3c8, 60, 1860, py + 92, py + 114, help)
    log("hero panel built (" .. mode .. ", native buttons " .. tostring(v.nNative or 0) .. ", drawn fallback " .. tostring(v.nFallback or 0) .. ", " .. v.cols .. "x" .. v.rows .. ")")
    return v
  end

  refresh = function()
    local v = O.view
    if not O.open or not v then return end
    local list = eraList(O.era, v.mode == "overlay")
    local per = perPage(v)
    local pages = math.max(1, math.ceil(#list / per))
    O.cur = math.max(1, math.min(math.max(1, #list), O.cur))
    O.pg = math.max(0, math.min(pages - 1, O.pg))
    if O.cur <= O.pg * per or O.cur > (O.pg + 1) * per then O.cur = O.pg * per + 1 end
    for ti, ce in ipairs(v.chipEls) do setAlpha(ce.bar, (ti == O.era) and 1 or 0) end
    local chosen = tonumber(getDvar("bw_hero", "0")) or 0
    local opSel = tonumber(getDvar("bw_op_skin", ""))
    if opSel then chosen = -1 - opSel end
    for i, c in ipairs(v.cells) do
      local pos = O.pg * per + i
      local h = list[pos]
      if h then
        c.btn.set(((h.idx == chosen) and "* " or "") .. tostring(h.name or h.cap or "?"))
        c.btn.show(1)
        setAlpha(c.bar, (pos == O.cur) and 1 or ((h.idx == chosen) and 0.6 or 0))
        pcall(function() c.bar:SetRGB((pos == O.cur) and 0xff7628 or 0x7ee787) end)
      else
        c.btn.set(""); c.btn.show(0); setAlpha(c.bar, 0)
      end
    end
    local tab = ERA_TABS[O.era] or ERA_TABS[1]
    setText(v.header, "BLACKWING HEROES  //  " .. tab.name .. "  -  " .. tostring(#list) .. "  (" .. tostring(math.max(0, #allHeroes() - 1)) .. " total)")
    setText(v.pageTxt, "PAGE " .. tostring(O.pg + 1) .. " / " .. tostring(pages))
    local h = list[O.cur]
    if h then
      local m = getMat(h.img)
      if m then pcall(function() v.big:setImage(m, 0) end); setAlpha(v.big, 1) else setAlpha(v.big, 0) end
      v.bigName = m and h.img or nil
      setText(v.name, h.name)
      setText(v.meta, "ERA: " .. tab.name .. "   |   " .. tostring(h.side or "NEUTRAL") .. " SIDE")
      setText(v.perk, "SIGNATURE PERK: " .. string.upper(tostring(h.perk or "")))
      setText(v.desc, tostring(h.desc or "") .. ".")
      local body = O.bodyFor(h)
      local sk = heroSkin(h)
      if body ~= "" then
        setText(v.body, "BO7 LOOK-ALIKE BODY: " .. body .. "  (Forge play-as, 8 s into the match)")
      elseif sk ~= "" then
        setText(v.body, "BO7 BODY: " .. sk)
      else
        setText(v.body, "BODY: your BO7 operator (no look-alike mapped)")
      end
    else
      v.bigName = nil
      setAlpha(v.big, 0); setText(v.name, "NO HEROES IN THIS ERA"); setText(v.meta, ""); setText(v.perk, ""); setText(v.desc, ""); setText(v.body, "")
    end
    setText(v.selTxt, "CURRENT: " .. (opSel and ("BO7 OPERATOR " .. opSel) or tostring(heroAt(chosen).name)))
    setText(v.statusTxt, O.status or "")
  end
  O.refresh = function() pcall(refresh) end

  -- timer, every 2 s while the list shows: ask again for the pictures on screen (see getMat: the first material may be
  -- BO7's white stand-in from before Kronos had loaded our images)
  local function reapplyPics()
    local v = O.view
    if not O.open or not v then return end
    if v.big and v.bigName then
      local m = getMat(v.bigName, true)
      if m then pcall(function() v.big:setImage(m, 0) end) end
    end
    if v.ban then
      local bm = getMat("bw_frontend_banner", true)
      if bm then pcall(function() v.ban:setImage(bm, 0) end) end
    end
  end

  -- before the page has been seen on the root once, a parent is enough (root detection may differ per build)
  local function hostOk()
    if O.host == nil then return false end
    if attached(O.host) then return true end
    return not O.hostSeen and parentOf(O.host) ~= nil
  end

  local function showPanel(mode)
    local parent = (mode == "page") and O.host or getScreen()
    if parent == nil then return false end
    if not O.view or O.view.parent ~= parent or O.view.mode ~= mode then
      local ok, err = pcall(buildView, parent, mode)
      if not ok then log("panel build error: " .. tostring(err)); dropView(); return false end
    end
    O.open = true
    pcall(refresh)
    return true
  end

  local function hidePanel()
    O.open = false
    dropView()
  end

  O.openMenu = function()
    O.status = nil
    if inFrontend() == false and opCount() < 1 then setDvar("scr_operator_skin", "list") end
    local mode = hostOk() and "page" or "overlay"
    pcall(jumpToSelected, 18)
    if showPanel(mode) and O.view then pcall(jumpToSelected, perPage(O.view)); pcall(refresh) end
  end
  O.close = function() hidePanel() end
  O.drop = function()
    hidePanel()
    if O.entry then pcall(function() O.entry.el:closeTree() end); O.entry = nil end
    if O.timer then pcall(function() O.timer:closeTree() end); O.timer = nil end
  end

  -- ===== finding BO7's Operators page =====
  local PLAY_HEX = "7b4082f076a1aac5" -- ZMPlayMenu (PLAY tab content; Kronos adds its Start Match tile there)
  -- small widgets that may also carry a tabIndex (top-bar tab buttons etc.) - never the page itself
  local NOT_PAGE = { ["91248403c7baaa89"] = true, ["a4b3acf19c88894f"] = true, ["1ace5905ff11b354"] = true, -- MenuTab, MainMenuTabs, TabHighlight
    ["3246871af1e086b7"] = true, ["e4df62cf810d16c2"] = true, ["70095edf07506af0"] = true, -- ZMMenuButton, GenericButton, TileButtonBase
    ["e7207fad9cee4361"] = true, ["5581b8d8a3324627"] = true, ["89e9918304f5ed42"] = true } -- CategoryTabs, ZMPublicLobby, ZMMainMenu
  -- 11-29 REAL BO7 names (data\bo7_menu_names.md + menu_parts\collect_tools.json: file names / registerType strings in
  -- BO7's own frontend_ui luac; hash = FNV-1a 64 of the lowercase name). OperatorSelectScreen + SoloOperatorSelectMenu
  -- are BO7 menu files, MPOperatorMenu(+Base) is the frontend operators widget (likely the lobby OPERATORS tab content).
  -- These rank above the old guessed names and above the tabIndex guess.
  local OPS_REAL = {
    ["c237cdbc21584fa1"] = "operatorselectscreen", ["b471632b068c2845"] = "solooperatorselectmenu",
    ["cfeb1d29dc9d2d0f"] = "mpoperatormenu", ["236425ef00938d72"] = "mpoperatormenubase",
    ["6f5877a0229c03a2"] = "solooperatorselect", ["a5cb88df1ecad8e9"] = "singleoperatorselect",
    ["af607df09ca18395"] = "operatorselect", ["b8c29f3fa0d757d7"] = "zmoperatormenu",
    ["bf43cf74e69735ec"] = "zmoperatorselectscreen", ["21e5b9febca384e"] = "zmoperatorsmenu",
    ["e4cbd7455271f3a8"] = "zmpersonalizecharactermain", ["ac7f3bdb04a1df05"] = "zmpersonalizecharacter",
    ["79015fd075300b1f"] = "zmoperatorselectmenu", ["58881dd33961db6a"] = "operatorselectmenu",
  }
  -- widgets that only live on an operators page (BO7 widget files under widgets/frontend/operator etc.). When one is
  -- built and no page matched by name, the tab page above it (a widget built with a tabIndex) is taken as the page.
  local OPS_WIDGETS = {
    ["8c48d79d0a3c0781"] = "operatorselectbutton", ["be7499a35f2eb5ec"] = "operatorselectbuttonbase",
    ["830b559187400e41"] = "buttonoperatorselect", ["8453edfe2ecf9caa"] = "operatorskincarousel",
    ["e86fd41518134581"] = "operatorskincarouselitem", ["296938b542685157"] = "operatorcard",
    ["6a35d727484cd099"] = "operatorbio", ["5ac14709e33864ad"] = "operatorbiobutton",
    ["510c3f2d6f65997f"] = "detailoperatorname", ["a4ea979868f05fb8"] = "operatorfactionname",
    ["1b42749d5caf9d7b"] = "operatorfactionfavorite", ["4bec25a728e3c448"] = "operatorselectprompts",
    ["7d865f5a50a64b2c"] = "solooperatorbasicinfo", ["f104843ca0bc93d4"] = "solooperatorbio",
    ["835f1bafce02b84f"] = "operatorskincount", ["53b5328c342c0b94"] = "operatorcustomizebutton",
    ["10d44fd112d5f0fd"] = "operatorcustomizeskinbutton", ["caa011a60f5199a6"] = "operatorquippreview",
    ["1a904e7f1111f049"] = "factionswitchprompt",
  }
  -- guessed names (FNV-1a 64): {ZM,,MP} x {Operators,Operator,OperatorSelect,OperatorSelection,Characters,CharacterSelect,
  -- Personalize,Personalization,Customize,Customization} x {Menu,Tab,Page,Screen,Hub} + ZMOperators/Operators/..Select(ion),
  -- minus the OPS_REAL ones. 11-29: "Barracks" names dropped - barracks* widgets belong to the CAREER tab.
  local OPS_HEX = {
    "e556206446d71280", "5ee74b457c05f93a", "236e01557f1dd57d", "919c4645b6a0360", "286d773a849a57ef", "7895664b862f351b",
    "9048ed76b4d12a14", "d5ee8b3ae6f322ff", "83a3e5aafab443e7", "b8aa47656cc86843", "a46d89ab0cbf2aa7", "c13234afd4833531",
    "65828f43eb131e5d", "91aa14861d163ca5", "73adad36732e8c32", "cdb88b44262d3a55", "7b8916d28b409e1b", "204ebe8f0a0eaef3",
    "1ebf172cfb030eff", "52e02a20357a56d0", "fc1e1a8ef51eec33", "69af6b7b1e5e3420", "388a6adcdd0756e6", "f1b51c6f6270e154",
    "47e8aca80d234a3", "8b7656dc7b0b5db6", "7e96e926176726f5", "e1fe3efb814a551", "3d8f9031fc052a19", "3ffa308a56aea9ee",
    "bb8607f01a56c3d9", "12e2592493197bf", "36a84d2f400bf507", "40d70d2740c9f4e3", "b080ad688cbf58c", "5771f12f5216dbc7",
    "d7cc2bfe392c0964", "f643f1240ace2aca", "9bf1f31bcbb58168", "6eb1bb7bb0f9c4f", "a3c645246d29159a", "2bfd97e96b0112e6",
    "5a65268afc6efa88", "35028707246e3652", "d014393c07954bc5", "77a3a8b5e6ca6b8", "dc5c364cff6ffb6d", "f951113176cbcad9",
    "9a1efee90df393f1", "2c396be9a66dcb36", "6f0a530ed8f02d1", "e0aaab4312bb3c52", "aae77c26dbbc2254", "4d0513264422212e",
    "ce676be137e4e679", "13db4827177715c4", "fa6e49ee6463667c", "c413653863f58f66", "ec47c5eeed2e631c", "7dd6b0e6cf7a8b2",
    "aa0fd72628fb3e34", "1db3d2f6865eeb8e", "9f294b162fef41d9", "f9da32661d308a4", "c8609b5ecf1f180e", "d75e5e2f29595440",
    "78488aff747904fa", "42f738d49d51733d", "fb22022f3dec4520", "5db162b943f544df", "121f01ed9aee7a7", "f07a4a4950ad8103",
    "61e453a6406ef2ac", "2552941eee9eaa67", "14f9dd385e5807ba", "b2831a1450565cac", "7f0205a84eec0036", "88277c4b777bf291",
    "8ebf76143bc36bcc", "ae486ee06effb764", "a4614c834fc8c4ca", "726e35fe01892f68", "7738d35469407a4f", "51e3a083b223af9a",
    "301220f3473c033f", "e0814ea52c9f1b87", "6fbb08883ed46063", "15894ab74cc9ad0c", "14af2a53eaa0247", "f5f64baf9be0eca9",
    "61895973458814e5", "1bb66b02f544367d", "baf6e0c479324aba", "53ea0573cec549ad", "ba1354bc9d4d736", "682f7fe1c0097bb8",
    "3af3457581142522", "21c6fe33896c5875", "ffa7b3e184a9a728", "bc1d8e747b3b9bf7", "e10a5c99a3561f3", "f0947daa1317a4fc",
    "c9d81273f2158077", "2ba14c1537b3527", "5b3a2d75b1bf901f", "ec40bcd93989ac2b", "204e1bfe1e6db344", "f24561757602e9af",
    "c9960848455d8df9", "2549d3ab8ee632d5", "445808a17cc2714d", "1f3b89b9a654c92a", "1351fab7a0ecf9d", "80977d9eea521e43",
    "4c3151ab28cc5ab", "78009e8131439ae7", "496184baaf8be0a8", "57ae011a508f197b", "9922e12d83b61468", "e40959c9834fc75e",
    "76c3508cb415e47c", "f70af0aa767f213b", "d947d5ca0efc39fe", "b2d7ea5d1c27070d", "9741a1dd584280f9", "1d7bb2fe158c7391",
    "af7bc562a59450d6", "a4e135dccf05b8f1", "e88a602f4fa25e67", "439086a5042dc55f", "d211084735b0d56b", "fd417ca82113dd84",
    "de02baa4cb55faef", "5c45e5da1871954c", "2db8fa0c23163ac2", "f3cdcd7bd2b68b10", "9a931711ba6124c7", "517c9e0c37a92ba2",
    "717667b8b628353e", "c57c69dff290c350", "77fe78669864786a", "bb5e8d457cfba38d", "d3a2eddf69c5c6b0", "7102c9665dd216d9",
    "468ece5c04fe522a", "87008b3694c66498", "e54382eee9ac1abd", "af0e84ab1353641e",
  }
  -- (the same names also go through xhash at runtime, in case its hash differs)
  local OPS_NAMES = {}
  for _, p in ipairs({ "ZM", "", "MP" }) do
    for _, c in ipairs({ "Operators", "Operator", "OperatorSelect", "OperatorSelection", "Characters", "CharacterSelect",
      "Personalize", "Personalization", "Customize", "Customization" }) do
      for _, s in ipairs({ "Menu", "Tab", "Page", "Screen", "Hub" }) do OPS_NAMES[#OPS_NAMES + 1] = p .. c .. s end
    end
  end
  for _, n in ipairs({ "ZMOperators", "Operators", "ZMOperatorSelect", "ZMOperatorSelection", "OperatorSelection" }) do
    OPS_NAMES[#OPS_NAMES + 1] = n
  end
  -- ranks: 4 = dvar bw_ops_menu_ref / bw_ops_tab_index, 3 = real BO7 name or a page learned from its widgets,
  -- 2 = guessed name or "tab page above an operator widget", 1 = tabIndex guess (ZMPlayMenu's tabIndex + 2)
  local opsSet, realSet, widgetSet
  local function buildOpsSet()
    opsSet, realSet, widgetSet = {}, {}, {}
    for _, hx in ipairs(OPS_HEX) do opsSet[hx] = true end
    for hx, nm in pairs(OPS_REAL) do realSet[hx] = nm; realSet[nm] = nm end
    for hx, nm in pairs(OPS_WIDGETS) do widgetSet[hx] = nm; widgetSet[nm] = nm end
    local function addRuntime(set, nm, val)
      if type(hashName) ~= "function" then return end
      local ok, h = pcall(hashName, nm)
      local hx = ok and hexOf(h)
      if hx and set[hx] == nil then set[hx] = val end
    end
    for _, nm in ipairs(OPS_NAMES) do
      opsSet[nm:lower()] = true
      addRuntime(opsSet, nm, true)
    end
    for _, nm in pairs(OPS_REAL) do addRuntime(realSet, nm, nm) end
    for _, nm in pairs(OPS_WIDGETS) do addRuntime(widgetSet, nm, nm) end
  end

  -- readable name for a ref in the log
  local function refName(ref)
    if not opsSet then buildOpsSet() end
    local hx = hexOf(ref)
    local nm = hx and (realSet[hx] or widgetSet[hx])
    if nm then return nm .. " (" .. tostring(ref) .. ")" end
    return tostring(ref)
  end

  -- dvars read by the per-build check are cached by the timer (4x a second), not read on every widget build
  O.cfg = { want = "", exact = nil, offset = 2, guess = true }
  local function readCfg()
    O.cfg.want = getDvar("bw_ops_menu_ref", "")
    O.cfg.exact = tonumber(getDvar("bw_ops_tab_index", ""))
    O.cfg.offset = tonumber(getDvar("bw_ops_tab_offset", "")) or 2
    O.cfg.guess = getDvar("bw_ops_guess", "1") ~= "0"
  end
  pcall(readCfg)

  local function wantRef(ref)
    local want = O.cfg.want
    if want == "" then return false end
    local s = tostring(ref)
    local hx = hexOf(ref)
    local w = want:lower():gsub("^0x", ""):gsub("^0+", "")
    if s:lower() == want:lower() or (hx and hx == w) then return true end
    if type(hashName) == "function" then
      local ok, h = pcall(hashName, want)
      if ok and h ~= nil and hexOf(h) == hx and hx ~= nil then return true end
    end
    return false
  end

  -- returns rank (number) or false, then the hex and tabIndex of the ref
  local function classify(ref, data)
    if not inFrontend() then return false end
    local hx = hexOf(ref)
    local tabIndex = type(data) == "table" and tonumber(field(data, "tabIndex")) or nil
    if tabIndex and hx == PLAY_HEX then
      if O.playIdx ~= tabIndex then log("PLAY tab (ZMPlayMenu) built with tabIndex " .. tabIndex) end
      O.playIdx = tabIndex
    end
    if tabIndex then
      local key = tostring(ref) .. "#" .. tabIndex
      if not O.tabSeen[key] and O.tabSeenN < 60 then
        O.tabSeen[key] = true; O.tabSeenN = O.tabSeenN + 1
        log("lobby tab content built: " .. refName(ref) .. " tabIndex=" .. tabIndex)
      end
    end
    if wantRef(ref) then return 4, hx, tabIndex end
    if tabIndex and O.cfg.exact and hx ~= PLAY_HEX and not NOT_PAGE[hx or ""] and tabIndex == O.cfg.exact then return 4, hx, tabIndex end
    if not opsSet then buildOpsSet() end
    local key = hx or tostring(ref):lower()
    if realSet[key] then return 3, hx, tabIndex end
    if hx and O.learnedHex and hx == O.learnedHex then return 3, hx, tabIndex end
    if opsSet[key] then return 2, hx, tabIndex end
    if tabIndex and O.cfg.guess and not O.cfg.exact and O.playIdx and hx ~= PLAY_HEX and not NOT_PAGE[hx or ""]
      and tabIndex == O.playIdx + O.cfg.offset then
      return 1, hx, tabIndex
    end
    return false, hx, tabIndex
  end

  local function attachHost(menu, ref, rank, how)
    if menu == nil then return end
    rank = rank or 1
    if O.host == menu then -- same page again (e.g. its own widget proved it): keep its tabs, raise the rank
      O.hostRank = math.max(O.hostRank or 0, rank)
      if O.pendingTabs then O.eraTabs = O.pendingTabs end
      O.pendingTabs = nil
      return
    end
    if O.host ~= nil and O.host ~= menu and hostOk() and (O.hostRank or 0) > rank then
      local k = "keep:" .. tostring(ref)
      if not O.seen[k] and O.seenN < 400 then
        O.seen[k] = true; O.seenN = O.seenN + 1
        log("not switching to " .. refName(ref) .. " (rank " .. rank .. "): keeping Operators page " .. tostring(O.hostRef) .. " (rank " .. tostring(O.hostRank) .. ")")
      end
      O.pendingTabs = nil
      return
    end
    if O.host ~= menu then
      -- a page opened on top of the Operators page (e.g. SoloOperatorSelectMenu): go back to this one when it closes
      if O.host ~= nil and hostOk() then
        O.prev = { host = O.host, ref = O.hostRef, rank = O.hostRank, eraTabs = O.eraTabs, opsList = O.opsList }
      end
      hidePanel()
      if O.entry then pcall(function() O.entry.el:closeTree() end); O.entry = nil end
    end
    O.host, O.opsMenu, O.hostRef, O.hostSeen, O.hostAge, O.hostRank = menu, menu, refName(ref), false, 0, rank
    O.eraTabs = O.pendingTabs
    O.pendingTabs = nil
    O.entryCheckMs = 0
    log("Operators page found: " .. O.hostRef .. " rank " .. rank .. " (" .. tostring(how or "build") .. ")"
      .. (O.eraTabs and (" - era tabs added to BO7's tab bar (" .. O.eraTabs .. ")") or " - no tab bar seen yet"))
  end

  -- timer: an operator-only widget was built but no page matched by name -> take the tab page above it
  local function checkOpWidgets()
    if next(O.opWidgets) == nil then return end
    if not opsSet then buildOpsSet() end
    if O.host ~= nil and hostOk() and (O.hostRank or 0) >= 2 then O.opWidgets = setmetatable({}, { __mode = "k" }); return end
    for w, nm in pairs(O.opWidgets) do
      if parentOf(w) ~= nil then
        local cur, found = w, nil
        for _ = 1, 40 do
          cur = parentOf(cur)
          if cur == nil then break end
          if O.tabPages[cur] then found = cur; break end
        end
        O.opWidgets[w] = nil
        if found then
          local info = O.tabPages[found]
          local hx = hexOf(info.ref)
          if hx and hx ~= PLAY_HEX and not NOT_PAGE[hx] then
            if not realSet[hx] then O.learnedHex = hx end
            log("operator widget " .. nm .. " sits on tab page " .. refName(info.ref) .. " tabIndex=" .. tostring(info.tabIndex)
              .. " -> using it as the Operators page (pin it: set bw_ops_menu_ref " .. hx .. ")")
            O.pendingTabs = nil
            attachHost(found, info.ref, 2, "widget " .. nm)
            return
          end
        else
          local k = "orphan:" .. nm
          if not O.seen[k] and O.seenN < 400 then
            O.seen[k] = true; O.seenN = O.seenN + 1
            log("operator widget " .. nm .. " is on screen but no lobby tab page was seen above it")
          end
        end
      end
    end
  end

  -- every built element we may need later: tab pages (tabIndex) and operator-only widgets
  local function noteBuilt(el, ref, hx, tabIndex)
    if el == nil or not inFrontend() then return end
    if tabIndex and hx ~= PLAY_HEX and not NOT_PAGE[hx or ""] then O.tabPages[el] = { ref = ref, tabIndex = tabIndex } end
    if not opsSet then buildOpsSet() end
    local nm = widgetSet[hx or tostring(ref):lower()]
    if nm then
      local n = 0
      for _ in pairs(O.opWidgets) do n = n + 1 end
      if n < 40 then O.opWidgets[el] = nm end
      local k = "w:" .. nm
      if not O.seen[k] and O.seenN < 400 then
        O.seen[k] = true; O.seenN = O.seenN + 1
        log("operator widget built: " .. nm .. (O.host and (" (page " .. tostring(O.hostRef) .. ")") or " (no Operators page yet)"))
      end
    end
  end

  -- native entry button on the page when the page has no tab bar of its own
  local function addEntry()
    if O.entry or not hostOk() or O.eraTabs then return end
    -- 11-29 owner: "I don't wanna press F6" - no button while the heroes sit in BO7's own operator grid
    -- (blackwing_operators_grid_post.lua sets O.gridOn; it clears it again if the grid could not take our tiles)
    if O.gridOn or O.gridPending then return end
    local y = tonumber(getDvar("bw_ops_btn_y", "")) or 930
    O.entryHits = {}
    local v = { root = O.host, native = getDvar("bw_ops_native_buttons", "1") ~= "0", font = makeFont(), hits = O.entryHits }
    local o = makeButton(v, 1436, 1860, y, y + 56, "BLACKWING HEROES  [F6]", function() O.openMenu() end)
    O.entry = o
    log("no tab bar on the Operators page - added BLACKWING HEROES button (" .. (o.native and "native" or "drawn") .. ")")
  end

  -- ===== LUI.TabManager.SetTabs: our era tabs in BO7's own tab bar =====
  local ourTab = setmetatable({}, { __mode = "k" })
  local wrappedEntry = setmetatable({}, { __mode = "k" })

  local function onForeignTab(list)
    if not O.alive then return end
    if O.open and O.view and O.view.mode == "page" and (list == O.opsList or not O.eraTabs) then
      hidePanel()
    end
  end

  local function onOurTab(ti)
    if not O.alive then return end
    if ti then setEra(ti) end
    O.status = nil
    if hostOk() then showPanel("page") end
  end

  local function tabName(t)
    local n = field(t, "name")
    return tostring(n)
  end

  local function onSetTabs(self, list)
    if not O.alive or not inFrontend() then return end
    local sig = tostring(#list)
    for _, t in ipairs(list) do if type(t) == "table" then sig = sig .. "|" .. tabName(t) end end
    if not O.seen["tabs:" .. sig] and O.seenN < 400 then
      O.seen["tabs:" .. sig] = true; O.seenN = O.seenN + 1
      log("tab list (" .. #list .. "): " .. sig:sub(1, 400) .. (O.buildDepth > 0 and "  [during Operators page build]" or ""))
    end
    local mine = O.buildDepth > 0 or (O.host ~= nil and isUnder(self, O.host))
    for _, t in ipairs(list) do
      if type(t) == "table" and not ourTab[t] and not wrappedEntry[t] then
        local f = field(t, "focusFunction")
        if type(f) == "function" then
          wrappedEntry[t] = true
          local lst = list
          t.focusFunction = function(...)
            pcall(onForeignTab, lst)
            return f(...)
          end
        end
      end
    end
    if not mine then return end
    for _, t in ipairs(list) do if type(t) == "table" and ourTab[t] then return end end
    local tpl
    for _, t in ipairs(list) do if type(t) == "table" then tpl = t; break end end
    if not tpl then return end
    local style = getDvar("bw_ops_tabs", "auto")
    if style == "off" then return end
    if style == "auto" then style = (#list + #ERA_TABS <= 12) and "eras" or "one" end
    local function add(name, ti)
      local e = { type = field(tpl, "type"), index = #list + 1, name = name, buildCondition = field(tpl, "buildCondition"),
        useTextWidthBasedSizing = field(tpl, "useTextWidthBasedSizing"), disabled = false,
        focusFunction = function() pcall(onOurTab, ti) end }
      ourTab[e] = true
      list[#list + 1] = e
    end
    if style == "one" then
      add("BLACKWING HEROES", nil)
    else
      for ti, tab in ipairs(ERA_TABS) do add(tab.name, ti) end
    end
    O.opsList = list
    if O.buildDepth > 0 then O.pendingTabs = style else O.eraTabs = style end
    if O.entry then pcall(function() O.entry.el:closeTree() end); O.entry = nil end
    log("added " .. (style == "one" and "BLACKWING HEROES tab" or (#ERA_TABS .. " era tabs")) .. " to the Operators page tab bar (BO7 has " .. (#list - (style == "one" and 1 or #ERA_TABS)) .. ")")
  end

  local function hookTabs()
    local TM = field(LUI, "TabManager")
    if type(TM) ~= "table" then return end
    O.tmHooked = O.tmHooked or setmetatable({}, { __mode = "k" })
    if O.tmHooked[TM] then return end
    local orig = field(TM, "SetTabs")
    if type(orig) ~= "function" then return end
    local wrap = function(self, list, ...)
      if O.alive and type(list) == "table" then
        local ok, err = pcall(onSetTabs, self, list)
        if not ok then log("SetTabs hook error: " .. tostring(err)) end
      end
      return orig(self, list, ...)
    end
    local ok = pcall(function() TM.SetTabs = wrap end)
    O.tmHooked[TM] = true
    log("TabManager.SetTabs hooked=" .. tostring(ok and TM.SetTabs == wrap))
  end

  -- ===== MenuBuilder.BuildRegisteredType: spot the Operators page as it is built =====
  local function pack(...) return { n = select("#", ...), ... } end

  local function hookBuilder()
    O.builders = O.builders or setmetatable({}, { __mode = "k" })
    for _, builder in ipairs({ rawget(G, "MenuBuilder") or false, field(LUI, "MenuBuilder") or false }) do
      if type(builder) == "table" and not O.builders[builder] then
        local original = field(builder, "BuildRegisteredType")
        if type(original) == "function" then
          local wrapper = function(ref, data, ...)
            if not O.alive then return original(ref, data, ...) end
            local okc, rank, hx, tabIndex = pcall(classify, ref, data)
            if not okc then rank, hx, tabIndex = false, nil, nil end
            if type(rank) ~= "number" then
              local s = tostring(ref)
              if not O.seen[s] and O.seenN < 400 and inFrontend() then
                O.seen[s] = true; O.seenN = O.seenN + 1
                log("built menu ref " .. s)
              end
              if not okc or not inFrontend() then return original(ref, data, ...) end
              local r = pack(original(ref, data, ...))
              pcall(noteBuilt, r[1], ref, hx, tabIndex)
              return unpackT(r, 1, r.n)
            end
            -- nested matches (e.g. MPOperatorMenuBase inside MPOperatorMenu): the outermost one becomes the page,
            -- with the best rank seen inside it
            local outer = O.buildDepth == 0
            if outer then O.pendingTabs = nil; O.buildRank = 0 end
            O.buildRank = math.max(O.buildRank or 0, rank)
            O.buildDepth = O.buildDepth + 1
            local r = pack(pcall(original, ref, data, ...))
            O.buildDepth = math.max(0, O.buildDepth - 1)
            if not r[1] then error(r[2], 0) end
            pcall(noteBuilt, r[2], ref, hx, tabIndex)
            if outer then
              local oka, erra = pcall(attachHost, r[2], ref, O.buildRank, "build")
              if not oka then log("attach error: " .. tostring(erra)) end
              O.buildRank = 0
            end
            return unpackT(r, 2, r.n)
          end
          local ok = pcall(function() builder.BuildRegisteredType = wrapper end)
          if (not ok or field(builder, "BuildRegisteredType") ~= wrapper) and type(hashName) == "function" then
            pcall(function() builder[hashName("BuildRegisteredType")] = wrapper end)
          end
          O.builders[builder] = true
        end
      end
    end
  end

  -- ===== input =====
  local function isKey(kn, bn, keys, btns)
    for _, k in ipairs(keys) do if kn == k then return true end end
    for _, b in ipairs(btns or {}) do if bn == b then return true end end
    return false
  end

  -- returns true when the key was ours
  local function onKey(kn, bn)
    local v = O.view
    if not v then return false end
    local list = eraList(O.era, v.mode == "overlay")
    local n = #list
    local rows, per = v.rows, perPage(v)
    local ownEras = v.chips
    local ownBack = v.mode == "overlay" or not O.eraTabs
    if isKey(kn, bn, { "escape", "backspace" }, { "secondary", "b" }) then
      if ownBack then O.close(); return true end
      return false
    end
    if ownEras and isKey(kn, bn, { "q", "z" }, { "shoulderl", "lb" }) then setEra(O.era - 1)
    elseif ownEras and isKey(kn, bn, { "e", "c" }, { "shoulderr", "rb" }) then setEra(O.era + 1)
    elseif ownEras and isKey(kn, bn, {}, { "lefttrigger", "ltrig" }) then setEra(O.era - 1)
    elseif ownEras and isKey(kn, bn, {}, { "righttrigger", "rtrig" }) then setEra(O.era + 1)
    elseif isKey(kn, bn, { "uparrow", "up" }, { "up", "dpad_up" }) then moveCursor(O.cur - 1)
    elseif isKey(kn, bn, { "downarrow", "down" }, { "down", "dpad_down" }) then moveCursor(math.min(n, O.cur + 1))
    elseif isKey(kn, bn, { "leftarrow", "left" }, { "left", "dpad_left" }) then
      if (O.cur - 1) % per >= rows then moveCursor(O.cur - rows) else moveCursor(O.cur - per + rows) end
    elseif isKey(kn, bn, { "rightarrow", "right" }, { "right", "dpad_right" }) then
      if (O.cur - 1) % per < rows then moveCursor(math.min(n, O.cur + rows)) else moveCursor(math.min(n, O.cur + per - rows)) end
    elseif isKey(kn, bn, { "pgup" }, {}) then moveCursor((O.pg - 1) * per + 1)
    elseif isKey(kn, bn, { "pgdn" }, {}) then moveCursor((O.pg + 1) * per + 1)
    elseif isKey(kn, bn, { "enter", "return", "kp_enter", "space" }, { "primary" }) then
      if list[O.cur] then pickHero(list[O.cur]) end
    elseif isKey(kn, bn, { "r" }, { "alt1", "x" }) then pickHero(heroAt(0))
    else
      return false
    end
    return true
  end

  local function hookInput()
    if O.inHooked then return end
    local api = field(LUI, "UIRoot")
    local orig = field(api, "QueueInput")
    if type(orig) ~= "function" then return end
    local wrap = function(...)
      local _, c, _, down, button, _, _, _, _, _, k = ...
      if O.alive and (tonumber(c) or 0) == 0 and inFrontend() then
        local kn = tostring(k or ""):lower():gsub("^key_", "")
        local bn = tostring(button or ""):lower():gsub("^button_", "")
        if not O.open and kn == "f6" and hostOk() and not O.gridOn then
          if down == true then O.openMenu() end
          return true
        end
        if O.open and O.view and kn ~= "f7" and bn ~= "f7" then
          if O.view.mode == "overlay" then
            if down == true then pcall(onKey, kn, bn); pcall(refresh) end
            return true
          end
          -- page mode: only our keys are eaten (press and its release), the rest reaches BO7 (tabs, back, mouse)
          local id = kn .. "/" .. bn
          if down == true then
            local okk, mine = pcall(onKey, kn, bn)
            if okk and mine then
              O.eaten[id] = true
              pcall(refresh)
              return true
            end
          elseif O.eaten[id] then
            O.eaten[id] = nil
            return true
          end
        end
      end
      return orig(...)
    end
    pcall(function() api.QueueInput = wrap end)
    if field(api, "QueueInput") ~= wrap and type(hashName) == "function" then
      pcall(function() api[hashName("QueueInput")] = wrap end)
    end
    O.inHooked = true
    log("input hook installed verified=" .. tostring(field(api, "QueueInput") == wrap))
  end

  local function toUnits(rootArg, mx, my)
    local r = rootArg or getScreen()
    local rpu = r and field(r, "RootPixelsToUnits")
    if type(rpu) == "function" then
      local ok, ux, uy = pcall(rpu, r, mx, my)
      if ok and type(ux) == "number" and type(uy) == "number" and ux >= 0 and uy >= 0 then return ux, uy end
    end
    local gw, gh = r and field(r, "getWidth"), r and field(r, "getHeight")
    if type(gw) == "function" and type(gh) == "function" then
      local okW, rw = pcall(gw, r)
      local okH, rh = pcall(gh, r)
      if okW and okH and type(rw) == "number" and type(rh) == "number" and rw > 640 and rh > 480 then
        return mx * 1920 / rw, my * 1080 / rh
      end
    end
    return mx, my
  end

  local function hookMouse()
    if O.mouseHooked then return end
    local api = field(LUI, "UIRoot")
    local orig = field(api, "QueueMouseInput")
    if type(orig) ~= "function" then return end
    local wrap = function(...)
      local v = O.view
      local hits = (O.open and v) and O.hits or ((O.entry and not O.entry.native and O.entryHits) or nil)
      local overlay = O.open and v and v.mode == "overlay"
      if O.alive and inFrontend() and hits and (#hits > 0 or overlay) then
        local n = select("#", ...)
        local down, nums = nil, {}
        for i = 2, n do
          local x = select(i, ...)
          if type(x) == "boolean" and down == nil then down = x
          elseif type(x) == "number" then nums[#nums + 1] = x end
        end
        local used = false
        if down == true and #nums >= 2 then
          local mx, my = toUnits(select(1, ...), nums[#nums - 1], nums[#nums])
          for i = #hits, 1, -1 do
            local h = hits[i]
            if mx >= h.l and mx <= h.r and my >= h.t and my <= h.b then
              pcall(h.fn); used = true; break
            end
          end
          if used then pcall(refresh) end
        end
        if overlay or used then return true end
      end
      return orig(...)
    end
    pcall(function() api.QueueMouseInput = wrap end)
    if field(api, "QueueMouseInput") ~= wrap and type(hashName) == "function" then
      pcall(function() api[hashName("QueueMouseInput")] = wrap end)
    end
    O.mouseHooked = true
  end

  -- ===== timer: page lifetime, entry button, match-start apply =====
  -- the dvar itself (nil = it does not exist yet)
  local function rawDvar(name)
    local f = field(rawget(G, "Dvar"), "GetDvarString") or field(rawget(G, "Dvar"), "0x254084d7ca2317bb")
    if type(f) ~= "function" then return nil end
    local ok, v = pcall(f, dvarKey(name))
    if ok and v ~= nil then return tostring(v) end
    return nil
  end
  -- blackwing_operators_grid_post.lua records its own dvar writes (computer picks, outfit) here
  O.remember = function(name, val)
    if PICK_SET[name] then
      O.pickMem[name] = tostring(val)
      if O.syncPicks then pcall(O.syncPicks) end
    end
  end
  -- the saved entry: pack / read / write (only [%w_] values; anything else is saved as "-")
  local function packPicks()
    local out = {}
    for i, k in ipairs(ENTRY_KEYS) do
      local v = O.pickMem[k]
      out[i] = (type(v) == "string" and v ~= "" and v:match("^[%w_]+$")) and v or "-"
    end
    return table.concat(out, ".")
  end
  local function readEntry()
    return (";" .. (rawDvar(ENTRY_DVAR) or "")):match(";" .. ENTRY_KEY .. "=([^;]*)")
  end
  local function writeEntry(value)
    local out = {}
    for e in (rawDvar(ENTRY_DVAR) or ""):gmatch("[^;]+") do
      if e:match("^([^=]*)=") ~= ENTRY_KEY then out[#out + 1] = e end
    end
    out[#out + 1] = ENTRY_KEY .. "=" .. value
    local all = table.concat(out, ";") .. ";"
    local f = field(rawget(G, "Dvar"), "SetDvarString")
    if type(f) == "function" then pcall(f, dvarKey(ENTRY_DVAR), all) end
    if rawDvar(ENTRY_DVAR) ~= all then
      local exec = field(rawget(G, "Engine"), "ExecNow") or field(rawget(G, "Engine"), "0xeb81a5136c5503e4")
      if type(exec) == "function" then pcall(exec, "set " .. ENTRY_DVAR .. " \"" .. all .. "\"", 0) end
    end
    return readEntry() == value
  end
  -- once a second: (1) first time after a (re)load: the saved entry fills the memory; (2) a pick made HERE (pickMem
  -- differs from what we last pushed) -> the dvar, when the dvar exists, otherwise a dvar value (F7 menu / game) is
  -- taken into memory, never overwritten; (3) the memory -> the saved entry when it differs
  local function syncPicks()
    if not O.entryRead then
      O.entryRead = true
      local e = readEntry()
      if e then
        local i = 0
        for v in (e .. "."):gmatch("([^.]*)%.") do
          i = i + 1
          local k = ENTRY_KEYS[i]
          if k and O.pickMem[k] == nil and v ~= "-" and v ~= "" then O.pickMem[k] = v end
        end
        log("hero pick: saved entry read: " .. e)
      else
        log("hero pick: no saved entry yet (" .. ENTRY_DVAR .. (rawDvar(ENTRY_DVAR) and " exists)" or " missing)"))
      end
    end
    for _, k in ipairs(PICK_KEYS) do
      local mv, dv = O.pickMem[k], rawDvar(k)
      if dv ~= nil then
        if mv ~= nil and mv ~= O.pickPushed[k] then
          if dv ~= mv then setDvar(k, mv) end
          if rawDvar(k) == mv then
            O.pickPushed[k] = mv
            log("hero pick: pushed " .. k .. " = '" .. mv .. "' into the dvar")
          end
        elseif dv ~= (mv or "") then
          O.pickMem[k], O.pickPushed[k] = dv, dv
          if dv ~= "" then log("hero pick: took " .. k .. " = '" .. dv .. "' from the dvar (store file / earlier match)") end
        end
      end
    end
    local want = packPicks()
    if want ~= O.entryLast and want ~= O.entryEmpty then
      if readEntry() == want or writeEntry(want) then
        O.entryLast = want
        log("hero pick: saved entry " .. ENTRY_KEY .. "=" .. want)
      elseif not O.entryFailLogged then
        O.entryFailLogged = true
        log("hero pick: could not write " .. ENTRY_DVAR .. " (entry " .. want .. ")")
      end
    end
  end

  O.syncPicks = syncPicks
  pcall(syncPicks) -- reads the saved entry right at load

  local function tick()
    pcall(hookInput); pcall(hookMouse); pcall(hookBuilder); pcall(hookTabs)
    O.ms = (O.ms or 0) + 250
    if O.ms % 1000 == 0 then pcall(syncPicks) end
    local fe = inFrontend()
    if fe then
      pcall(readCfg)
      if O.ms % 1000 == 0 then O.mergeSig("frontend") end -- keeps the hero's signature perk in bw_aug_perks before a match
      O.appliedOp, O.matchMs = false, 0
      pcall(checkOpWidgets)
      local hostOn = O.host ~= nil and attached(O.host)
      if hostOn and not O.hostSeen then O.hostSeen = true; log("Operators page is on screen: " .. tostring(O.hostRef)) end
      O.hostAge = (O.hostAge or 0) + 250
      if O.host and not hostOn and (O.hostSeen or (O.hostAge > 5000 and parentOf(O.host) == nil)) then
        log("Operators page closed: " .. tostring(O.hostRef))
        if O.view and O.view.mode == "page" then hidePanel() end
        if O.entry then pcall(function() O.entry.el:closeTree() end) end
        O.host, O.opsMenu, O.entry, O.eraTabs, O.opsList, O.hostSeen, O.hostRank = nil, nil, nil, nil, nil, false, nil
        local pv = O.prev
        O.prev = nil
        if pv and attached(pv.host) then -- back on the page under it
          O.host, O.opsMenu, O.hostRef, O.hostRank, O.eraTabs, O.opsList = pv.host, pv.host, pv.ref, pv.rank, pv.eraTabs, pv.opsList
          O.hostSeen, O.hostAge, O.entryCheckMs = true, 0, 0
          log("back on Operators page " .. tostring(pv.ref))
        end
      end
      if O.prev and not attached(O.prev.host) and parentOf(O.prev.host) == nil then O.prev = nil end
      if O.open and O.view and O.ms % 2000 == 0 then pcall(reapplyPics) end
      if O.host and not O.eraTabs and not O.entry then
        O.entryCheckMs = (O.entryCheckMs or 0) + 250
        if O.entryCheckMs >= 750 then pcall(addEntry) end
      end
      if O.open and O.view and not attached(O.view.root) then O.open = false; O.view = nil; O.hits = {} end
    else
      if O.open then hidePanel() end
      pcall(opCount)
      if not O.appliedOp then
        O.matchMs = (O.matchMs or 0) + 250
        if O.matchMs >= 8000 then -- give the GSC time to spawn the host
          O.appliedOp = true; O.matchMs = 0
          local n = tonumber(getDvar("bw_op_skin", ""))
          if n then setDvar("scr_operator_skin", tostring(n)); log("applied stored BO7 operator skin " .. n) end
          local body = getDvar("bw_hero_body", "")
          if body ~= "" and (tonumber(getDvar("bw_hero", "0")) or 0) > 0 and getDvar("bw_hero_playas", "1") ~= "0" then
            setDvar("scr_gb_playas", body)
            log("hero body via Forge play-as: " .. body)
          end
          log("in match: bw_hero=" .. getDvar("bw_hero", "-") .. " skin=" .. getDvar("bw_hero_skin", "-") .. " body="
            .. getDvar("bw_hero_body", "-") .. " playas=" .. getDvar("bw_hero_playas", "-"))
        end
      end
      -- 11-29 CHARACTERS LOAD: copy the hero GSC's status lines (zm_blackwing_heroes*.gsc only write dvars) into the log
      O.stMs = (O.stMs or 0) + 250
      if O.stMs >= 1000 and (O.stN or 0) < 40 then
        O.stMs = 0
        local st = getDvar("bw_hero_status", "") .. " || arms: " .. getDvar("bw_hero_arms_status", "") .. " || import: "
          .. getDvar("bw_hero_import", "")
        if st ~= O.stLast then O.stLast = st; O.stN = (O.stN or 0) + 1; log("hero gsc: " .. st) end
      end
    end
  end

  local function startTimer()
    if not O.alive then return end
    if O.timer then
      if attached(O.timer) then return end
      pcall(function() O.timer:closeTree() end)
      O.timer = nil
    end
    local scr = getScreen()
    if not scr then return end
    pcall(function()
      local t = LUI.UIElement.new()
      pcall(function() t:SetHandleMouse(false) end)
      scr:addElement(t)
      O.timer = t
      local function loop()
        if not O.alive or O.timer ~= t then return end
        pcall(tick)
        local okw, anim = pcall(function() return t:Wait(250) end)
        if okw and anim then anim.onComplete = loop else O.timer = nil end
      end
      loop()
    end)
  end

  local K = rawget(G, "KRONOS")
  if type(K) == "table" and type(K.onRequire) == "function" then
    K.onRequire(function()
      if O.alive then pcall(hookInput); pcall(hookMouse); pcall(hookBuilder); pcall(hookTabs); pcall(startTimer) end
    end)
  end
  pcall(hookInput); pcall(hookMouse); pcall(hookBuilder); pcall(hookTabs); pcall(startTimer)
  log("loaded (heroes inside BO7's Operators page: era tabs in its tab bar / BLACKWING HEROES button; F6)")
end
