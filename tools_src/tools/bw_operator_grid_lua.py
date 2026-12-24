"""BO7's own OPERATORS page with the heroes in it (blackwing_menu, grid v8 of 2026-12-23: the looks open in the same grid, a BO7 operator
ends the hero pick, the list page only when the grid is not there). OLD = the build it replaces; any other file is somebody's own work and stays."""
OLD = {'067901458f210f7af6f8a773ae807c01917f1b4a4eb4423b94759cac6aa03b24'}
TEXT = r'''-- v8 12-23 (STAGED, not yet seen in BO7): heroes are picked the same way as BO7's own operators, without the separate list page.
--  * A character with several looks shows them IN this grid: first tile = back, then one tile per look (Q.look). Back also: the open
--    era button, Z / C, another era button. Esc / B still leaves the page as BO7 does (closing the page forgets the open character).
--  * On a hero tile EQUIP (R / alt1) picks it (several looks: opens them) and CUSTOMIZE (space) opens the looks. Which button is
--    which: BO7's prompt widget, luafile_6c1172b2ad366f06 #22 (condition 65b2cac5 false on this page: CUSTOMIZE = button_primary,
--    EQUIP = button_alt1, FAVORITE = button_alt2). Favourite stays without effect on our tiles.
--  * Equipping one of BO7's own operators takes the hero pick back (O.pickHero with idx 0; the match script then gives the player's
--    own BO7 operator, zm_blackwing_heroes.gsc bwh_restore). BO7 equips on this page only in page:UpdateOperatorEquipped
--    (luafile_18b681130b27a7ac #81), called by the EQUIP prompt; a PRESS on a BO7 tile opens BO7's customize menu instead, and a skin
--    equipped in there runs OPERATOR[a441e949ce2518cf] (luafile_75af86f68419335f #12) - also watched, only while that menu is on
--    screen and right after a press. The one press that DOES equip on this page is BO7's RANDOM tile (page:_SelectRandomOperator,
--    #55 / #59): watched too. The mouse prompts below the grid run page["OperatorPrompts"]._promptData[..].action: see hookPrompts.
--  * F6 and BLACKWING_OPERATORS.openMenu go to the hero tabs of this grid. From the Blackwing main menu BO7 is asked for its own
--    OPERATORS tab with MAINMENUTABS[6926f61952be9052] (luafile_1f0fe7d0a6d883fd #337, the call BO7's own code uses); no page after
--    5 s = the list as before. dvar bw_ops_direct 0 = never ask BO7, open the list at once. bw_ops_grid 0 = all as before v5.
-- v2 11-29 ~09:30 (first in-game test: era buttons fine, grid unchanged): the list BO7 shows is NOT the build-time
-- customization..faction.operators path (that one had 1 row, no images) and page[operatorgrid2] was nil. v2 catches the
-- grid through SetGridDataSource (class + instance wrap, child walk fallback), waits for BO7's real list (>= 2 rows with
-- an image), and gives the grid a LUI.DataSourceFromList = BO7's own rows (untouched) + our hero rows. All 738 heroes
-- get a box (no portrait -> bw_op_tile). Era buttons / info line moved up 25 px (615 / 571). See "the grid and its data
-- source" below; the v1 notes that follow describe the tile fields, which are unchanged.
-- Blackwing heroes as REAL TILES in BO7's own Zombies OPERATORS grid (owner 11-29: "add them all here",
-- "I don't wanna press F6, I wanna scroll what's there already", one box per hero, split by era like BO3).
--
-- How BO7 builds that grid (read from BO7's own UI bytecode, E:\zm_bo7\ui\bo7\rawfiles; names = FNV-1a 64):
--  * widget SoloOperatorSelect (luafile_3ba5ac9a640c57e3, #x06f5877a0229c03a2) builds
--      self.operatorgrid2 = LUI.UIGrid2.new(self, { ..., datasource = _DataSources.customization[#3b47f7b402e868].faction.operators._array,
--                                                    virtualizedatasource = true, childtype = ButtonOperatorSelect, wrap = true }, ...)
--    and calls self.operatorgrid2:setgriddatasource(that _array).
--  * Each tile (ButtonOperatorSelect, luafile_253bceccdb736315) reads its row of that array:
--      item.generic_data.image (portrait), item.generic_data.is_locked, item.generic_data.is_equipped (checkmark),
--      item.item_bundle (operator preview), item.command (a LUI.Command run on press: button:SetCommand(row.item.command, ...)).
--  * The array is a data-model list: rows operators[i], operators.count, operators._array:SetCount(controller, n)
--    - the same kind of list Kronos fills itself (LUIFPSCounter.lua: HUD-editor rows, friends list, K5 retail saves).
-- So our heroes are appended as extra ROWS after BO7's own operators (BO7's rows are never touched -> BO7's operators stay
-- exactly as they are and selectable). Our rows get the hero portrait, is_locked = false, a copy of the first stock row's
-- item_bundle (so focus/preview code gets a valid bundle) and OUR LUI.Command, which runs BLACKWING_OPERATORS.pickHero
-- (the same path as the old F6 panel: bw_hero / bw_hero_grp / bw_hero_skin / bw_hero_body). The grid scrolls natively.
--
-- Era tabs (BO3 sections, BLACKWING_HERO_SECTIONS from blackwing_hero_sections_data_post.lua): a row of BO7 native buttons
-- above the grid: BO7 (BO7's operators only) + the non-empty sections (LEGO always kept). Z / C or LT / RT also switch.
-- Each era shows RANDOM first, then that era's heroes in their BO3 place order. Pressing the open era again = its next page
-- when the list is bigger than BO7's array can hold.
-- dvars: bw_ops_grid 0 = off (old F6 panel comes back), bw_grid_tabs_x / bw_grid_tabs_y move the era buttons,
--        bw_grid_info_y moves the hero name line, bw_grid_rebind 0 = do not call setgriddatasource again after writing.
-- Locals only; BLACKWING_OPERATORS_GRID is this file's own shared table (reload guard).
do
  local G = _G
  local old = rawget(G, "BLACKWING_OPERATORS_GRID")
  -- drop first: while it is alive its refresh still cleans our pictures and "< BACK" off BO7's tiles
  if type(old) == "table" then if old.drop then pcall(old.drop) end; old.alive = false end
  local function weak() return setmetatable({}, { __mode = "k" }) end
  local Q = { alive = true, ms = 0, pages = weak(), seen = {}, seenN = 0, tab = nil, page = 1,
    seenGrids = weak(), tiles = weak(), nameW = weak(), nameTexts = weak(), og = weak(), ogChild = weak(), ogHooked = weak(), gridNew = weak(), newHooked = weak(), instHooked = weak(), origSet = weak(), ours = weak(), classHooked = weak(), backLab = weak(), held = {}, mine = {}, origOf = {} }
  rawset(G, "BLACKWING_OPERATORS_GRID", Q)

  local CL = rawget(G, "CLUA")
  local hashName = rawget(G, "xhash") or rawget(G, "PushXHash") or (type(CL) == "table" and CL.PushXHash)
  local hashDvar = rawget(G, "xhashdvar") or rawget(G, "PushXHashDvar") or (type(CL) == "table" and CL.PushXHashDvar)
  local hashAsset = rawget(G, "xhashasset") or (type(CL) == "table" and CL.PushXHashAsset)
  local unpackT = rawget(G, "unpack") or table.unpack

  local function log(s)
    local K = rawget(G, "KRONOS")
    if type(K) == "table" and type(K.log) == "function" then pcall(K.log, "blackwing opsgrid: " .. tostring(s)) end
  end
  local function once(key, s)
    if Q.seen[key] or Q.seenN > 600 then return end
    Q.seen[key] = true; Q.seenN = Q.seenN + 1
    log(s)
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
  local function hexOf(ref)
    local h = tostring(ref):match("#x%x(%x+)")
    if h then return (h:gsub("^0+", "")):lower() end
    return nil
  end

  -- data-model helpers (as Kronos's K5 code: part / value / put)
  local function part(node, hex)
    if node == nil then return nil end
    local key = KH(hex)
    if key == nil then return nil end
    local ok, v = pcall(function() return node[key] end)
    if ok then return v end
    return nil
  end
  local function at(node, i)
    if node == nil then return nil end
    local ok, v = pcall(function() return node[i] end)
    if ok then return v end
    return nil
  end
  local function value(node, c)
    if node == nil then return nil end
    local ok, v = pcall(function() return node:GetValue(c) end)
    if ok then return v end
    return nil
  end
  local function put(node, c, v)
    if node == nil then return false end
    local ok = pcall(function() node:SetValue(c, v) end)
    return ok
  end
  local function canSet(node)
    if node == nil then return false end
    local ok, f = pcall(function() return node.SetValue end)
    return ok and type(f) == "function"
  end

  local H_ = {
    customization = "65bd4931568b0af6", cust_sub = "3b47f7b402e868", faction = "d75736026043571b", operators = "468ece5c04fe522a",
    array = "3eb72f3d9e8ec417", count = "b1e5e28e4479a274", item = "2841a0c596d6f426", generic = "4171ce3b7cadb207",
    image = "2ab612888528489a", locked = "44b612ba739b38f0", equipped = "200b683c98b9b2a3", bundle = "759640ab1b85567b",
    command = "66655dca2c3e8a12", display_name = "2d21d7cd66bd5a5d", is_new = "62dfa8c003416ac8",
    grid = "8d9975ee6c1682b1", setgrid = "a2e75a327dce993a", focusIdx = "7c8bf6056926ab44",
    page = "6f5877a0229c03a2", -- SoloOperatorSelect
  }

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

  local function getScreen()
    local getRoot = field(LUI, "GetRoot")
    if type(getRoot) == "function" then
      local ok, r = pcall(getRoot)
      if ok and r ~= nil then return r end
    end
    return field(LUI, "primaryRoot")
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
  local function attached(e)
    if e == nil or parentOf(e) == nil then return false end
    local s = getScreen()
    if s == nil then return true end
    return topOf(e) == topOf(s)
  end

  local function OPS() local O = rawget(G, "BLACKWING_OPERATORS"); if type(O) == "table" and O.alive then return O end return nil end
  local function allHeroes()
    local list = rawget(G, "BLACKWING_ALL_HEROES")
    if type(list) == "table" then return list end
    return {}
  end
  local function secOf(h)
    local O = OPS()
    if O and type(O.secOf) == "function" then return O.secOf(h) end
    local S = rawget(G, "BLACKWING_HERO_SECTIONS")
    if type(S) == "table" and type(S.of) == "function" then
      local ok, r = pcall(S.of, h.name)
      if ok and type(r) == "number" then return r end
    end
    return tonumber(h.era) or 1
  end
  local function sectionNames()
    local S = rawget(G, "BLACKWING_HERO_SECTIONS")
    if type(S) == "table" and type(S.names) == "table" then return S.names end
    return { "CALL OF DUTY", "THE OLD REPUBLIC", "THE CLONE WARS", "REIGN OF THE EMPIRE", "AGE OF REBELLION",
      "THE NEW REPUBLIC", "RISE OF THE FIRST ORDER", "HOLIDAY", "LEGO" }
  end
  local SHORT = { "CALL OF DUTY", "OLD REPUBLIC", "CLONE WARS", "THE EMPIRE", "REBELLION", "NEW REPUBLIC", "FIRST ORDER",
    "HOLIDAY", "LEGO" }

  -- BO3 tabs: RANDOM is its own cell first; a section's heroes in place order (idx); empty sections hidden except LEGO.
  -- 11-29 owner "add all the characters": EVERY hero gets a box - one without a portrait shows bw_op_tile (FALLBACK_IMG).
  local FALLBACK_IMG = "bw_op_tile"
  local groupsSrc, groups
  local function heroGroups()
    local all = allHeroes()
    if groupsSrc == all and groups then return groups end
    groups = {}
    for s = 1, #sectionNames() do groups[s] = {} end
    for _, h in ipairs(all) do
      if type(h) == "table" and (tonumber(h.idx) or 0) > 0 then
        local s = secOf(h)
        if groups[s] then groups[s][#groups[s] + 1] = h end
      end
    end
    for _, g in pairs(groups) do table.sort(g, function(a, b) return (a.idx or 0) < (b.idx or 0) end) end
    groupsSrc = all
    return groups
  end
  -- tab list: { sec = 0 (BO7 only) | 1..9, label }
  local function tabList()
    local gs = heroGroups()
    local out = { { sec = 0, label = "BO7" } }
    for s, _ in ipairs(sectionNames()) do
      if #(gs[s] or {}) > 0 or s == 9 then out[#out + 1] = { sec = s, label = SHORT[s] or sectionNames()[s] } end
    end
    return out
  end

  -- ===== materials (images load late: cache expires after 2 s, as blackwing_operators_post.lua) =====
  local mats = {}
  local function getMat(name)
    local c = mats[name]
    if c == nil or Q.ms - c.at >= 2000 then
      local ok, m = pcall(function() return RegisterMaterial(hashAsset and hashAsset(name) or name) end)
      c = { m = (ok and m) or false, at = Q.ms }
      mats[name] = c
    end
    return c.m or nil
  end
  -- the image value in the same form as BO7's own rows (asset hash, material or string), as Kronos's HUD editor imageFor
  local function imageValue(name, native)
    local cands = {}
    local okA, a = pcall(function() return hashAsset and hashAsset(name) end)
    local m = getMat(name)
    if Q.imgKind == "material" then cands = { m, okA and a or nil, name }
    elseif Q.imgKind == "string" then return name
    else cands = { okA and a or nil, m, name } end
    if native ~= nil then
      for _, c in ipairs(cands) do
        if c ~= nil and type(c) == type(native) and tostring(c):sub(1, 9) == tostring(native):sub(1, 9) then return c end
      end
    end
    for _, c in ipairs(cands) do if c ~= nil then return c end end
    return name
  end

  -- ===== the grid and its data source =====
  -- 11-29 in-game result of v1: _DataSources.customization[..].faction.operators had count 1 and no images, and
  -- page[operatorgrid2] was nil - BO7 fills the grid through another (filtered) data source set later with
  -- grid:SetGridDataSource(ds). So now: SetGridDataSource is wrapped on BO7's grid classes (LUI.UIGrid2 /
  -- UIDataSourceGrid) and on the found grid to catch the operators grid and BO7's own list; our list is a
  -- LUI.DataSourceFromList (the object BO7 builds for its own playlist grids: new(count) + MakeDataSourceAtIndex) that
  -- returns BO7's own rows first, unchanged (ds:GetDataSourceAtIndex), then our hero rows. BO7's list is never written to.
  local function rowImage(row) return part(part(part(row, H_.item), H_.generic), H_.image) end
  local function call(obj, name, ...)
    if obj == nil then return false end
    local f = field(obj, name)
    if type(f) ~= "function" then return false end
    return pcall(f, obj, ...)
  end
  local function dsCount(ds, c)
    if ds == nil then return nil end
    local ok, n = call(ds, "GetCountValue")
    if ok and tonumber(n) then return tonumber(n) end
    ok, n = call(ds, "GetCountValue", c)
    if ok and tonumber(n) then return tonumber(n) end
    return tonumber(value(part(ds, H_.count), c))
  end
  local function dsRow(ds, i, c)
    local ok, r = call(ds, "GetDataSourceAtIndex", i, c)
    if ok then return r end
    return nil
  end
  local function filled(v)
    if v == nil or v == false or v == "" or v == 0 then return false end
    local s = tostring(v)
    return not (s:find("#x00$") or s:find("0000000000000000", 1, true))
  end

  -- scratch model rows for our heroes (real data-model nodes: GetValue / SetValue / subscribers work as on BO7's rows;
  -- v1 proved SetValue works on this list up to index 1200)
  local SCRATCH0 = 400
  local function scratchRow(k)
    local DS = rawget(G, "_DataSources")
    local list = part(part(part(part(DS, H_.customization), H_.cust_sub), H_.faction), H_.operators)
    return at(list, SCRATCH0 + k)
  end

  -- BO7's list: count, index base (rows 1..n or 0..n-1), first row's image (value type) and item_bundle
  local function readBase(ds, c, relaxed)
    local n = dsCount(ds, c)
    -- v3: the count may read wrong (14:40 test: 1 while ~60 tiles were drawn) - then count the rows that have a picture
    if not n or n < 2 then
      local probe, gap = 0, 0
      for i = 0, 400 do
        if filled(value(rowImage(dsRow(ds, i, c)), c)) then probe = i; gap = 0 else gap = gap + 1; if gap > 3 and i > 3 then break end end
      end
      if probe >= 2 then
        local f0 = filled(value(rowImage(dsRow(ds, 0, c)), c))
        local pn = f0 and (probe + 1) or probe
        once("probe" .. tostring(ds) .. c, "list " .. tostring(ds) .. " says count " .. tostring(n) .. " but has pictures up to row " .. probe
          .. " (controller " .. c .. ") - using " .. pn .. " rows")
        n = pn
      end
    end
    if not n or n < 1 then return nil, "count " .. tostring(n) end
    local img1 = value(rowImage(dsRow(ds, 1, c)), c)
    local img0 = value(rowImage(dsRow(ds, 0, c)), c)
    local imgN = value(rowImage(dsRow(ds, n, c)), c)
    local first = 1
    if filled(img0) and not filled(imgN) then first = 0 end
    local native = (first == 0) and img0 or img1
    if n < 2 or (not relaxed and not filled(native)) then return nil, "count " .. n .. ", first image " .. tostring(native) end
    local tpl = dsRow(ds, first, c)
    local B = { ds = ds, n = n, first = first, native = native, tplBundle = value(part(part(tpl, H_.item), H_.bundle), c) }
    Q.imgKind = type(native) == "string" and "string" or (tostring(native):lower():find("material", 1, true) and "material" or "hash")
    return B
  end

  -- 11-29 extras: who a tile press picks for (Q.target 0 = you, 1..5 = computer teammate N; the FOR button cycles it)
  -- and hero OUTFITS (BLACKWING_HERO_EXTRAS.outfits from BO3 outbreak_outfits.lua): one extra tile per outfit after its hero.
  local MAX_COMP = 5
  local function setD(name, v)
    -- 11-29 CHARACTERS LOAD: the operators file keeps picks in memory until zm_blackwing_hero_store.gsc made the dvar
    local OP = rawget(G, "BLACKWING_OPERATORS")
    if type(OP) == "table" and type(OP.remember) == "function" then pcall(OP.remember, name, v) end
    local f = field(rawget(G, "Dvar"), "SetDvarString")
    if type(f) == "function" then pcall(f, dvarKey(name), tostring(v)) end
    local exec = field(rawget(G, "Engine"), "ExecNow") or field(rawget(G, "Engine"), "0xeb81a5136c5503e4")
    if type(exec) == "function" then pcall(exec, "set " .. name .. " \"" .. tostring(v) .. "\"", 0) end
  end
  -- v8: the pick as the operators file keeps it (its memory first: the dvar does not exist before the first match)
  local function pickVal(name)
    local O = OPS()
    local v = O and type(O.pickMem) == "table" and O.pickMem[name]
    if v ~= nil and v ~= false then return tostring(v) end
    return getDvar(name, "")
  end
  -- v8: is this tile's hero worn? (a character with several looks: one of its looks)
  local function worn(e)
    if e.back then return false end
    local cur = tonumber(pickVal("bw_hero")) or 0
    if cur == 0 then return false end
    local of = tonumber(pickVal("bw_hero_outfit")) or 0
    local function one(x) return (tonumber(x.hero.idx) or 0) == cur and (tonumber(x.outfit) or 0) == of end
    if type(e.group) == "table" then
      for _, x in ipairs(e.group.skins or {}) do if one(x) then return true end end
      return false
    end
    return one(e)
  end
  local function clock()
    return (type(os) == "table" and type(os.clock) == "function") and os.clock() or nil
  end
  -- v8: the tiles were changed a moment ago: the same press must not also hit the new tile under it
  local function tooSoon()
    local t = clock()
    return t ~= nil and Q.viewAt ~= nil and t >= Q.viewAt and t - Q.viewAt < 0.25
  end
  local function tileName(e)
    if e.back then return "< ALL CHARACTERS" end
    local n = tostring((e.group and e.group.name) or (e.hero and e.hero.name) or "")
    if e.group and type(e.group.skins) == "table" and #e.group.skins > 1 then n = n .. "   (" .. tostring(#e.group.skins) .. ")" end
    if e.outfitName then n = n .. "  -  " .. e.outfitName end
    return n
  end

  local function pickEntry(e)
      if not Q.alive then return false end
      -- an operator with more than one look is OPENED, never picked: the press shows its looks (see entriesFor)
      -- v8: in this same grid (Q.openLook below); the list page only if the grid cannot take them
      if e.back then return Q.closeLook("back tile") end
      if type(e.group) == "table" then return Q.openLook(e.group) end
      local h = e.hero
      local t = Q.target or 0
      if t >= 1 then
        -- a computer teammate's hero: its HUD card (blackwing_menu_post.lua) shows this name + portrait
        setD("bw_comp_pick_" .. t, tostring(h.idx or 0))
        setD("bw_comp_pick_name_" .. t, tileName(e))
        log("grid pick for computer " .. t .. ": hero " .. tostring(h.idx) .. " " .. tileName(e))
        Q.lastInfo = nil
        return true
      end
      local O = OPS()
      -- Commit bw_hero_outfit, body and skin together before saving the lobby selection.
      if not O or type(O.selectLook) ~= "function" or not O.selectLook(e) then
        log("pick: operator selection unavailable")
        return false
      end
      Q.equipDirty = true
      log("grid pick: hero " .. tostring(h.idx) .. " " .. tileName(e))
      if Q.ogGrid then pcall(function() Q.inSet = true; Q.ogGrid:RefreshContent() end); Q.inSet = false end
      return true
  end
  Q.pickEntry = pickEntry
  local function cmdFor(e)
    local LC = field(LUI, "Command")
    local mk = LC and field(LC, "new")
    if type(mk) ~= "function" then return nil end
    local ok, cmd = pcall(mk, function() return pickEntry(e) end, function() return true end)
    if ok then return cmd end
    return nil
  end

  local MAX_OURS = 790 -- scratch rows 401..1190 (the list takes SetValue up to 1200)
  local function entriesFor(tab, page)
    local list = {}
    if tab.sec == 0 then return list, 1 end
    local O = OPS()
    local rnd = O and type(O.heroAt) == "function" and O.heroAt(0) or { idx = 0, name = "RANDOM", grp = 0 }
    local X = rawget(G, "BLACKWING_HERO_EXTRAS")
    local OUT = (type(X) == "table" and type(X.outfits) == "table") and X.outfits or {}
    local g = heroGroups()[tab.sec] or {}
    -- ONE TILE PER OPERATOR (12-13, owner). The roster names every look as its own hero - "OBI-WAN KENOBI",
    -- "OBI-WAN KENOBI (2005)", "OBI-WAN KENOBI, JEDI MASTER (LEGO)" - so one tab drew several OBI-WAN tiles next to each
    -- other, and each hero's outfits added more. They are grouped here by the character name in front of the first
    -- bracket or comma (O.baseName, shared with blackwing_operators_post.lua - never a second copy), together with that
    -- hero's outfits, and the looks are offered when the tile is pressed (pickEntry -> BLACKWING_OPERATORS.openSkins).
    -- A hero with only one look stays a plain tile that picks on press, exactly as before.
    local bn = (O and type(O.baseName) == "function") and O.baseName or function(n) return tostring(n or "") end
    local all, gset, order = {}, {}, {}
    for _, h in ipairs(g) do
      local k = bn(h.name)
      local gy = gset[k]
      if not gy then
        gy = { name = k, group = true, hero = h, skins = {} }
        gset[k] = gy
        order[#order + 1] = gy
      end
      local img = (type(h.img) == "string" and h.img ~= "") and h.img or FALLBACK_IMG
      gy.skins[#gy.skins + 1] = { hero = h, img = img }
      local of = OUT[tonumber(h.idx) or -1]
      if type(of) == "table" then
        for j = 2, #of do gy.skins[#gy.skins + 1] = { hero = h, img = img, outfit = j - 1, outfitName = tostring(of[j]) } end
      end
    end
    table.sort(order, function(a, b) return string.upper(a.name or "") < string.upper(b.name or "") end)
    -- v8: inside one character: back + its looks
    if Q.look then
      local gy = Q.look.sec == tab.sec and gset[Q.look.name] or nil
      if gy and #gy.skins > 1 then
        list[1] = { back = true, hero = { idx = 0, name = "", grp = 0 }, img = FALLBACK_IMG, of = gy.name, ofN = #gy.skins }
        for i = 1, math.min(#gy.skins, MAX_OURS - 1) do list[#list + 1] = gy.skins[i] end
        return list, 1
      end
      Q.look = nil
    end
    for _, gy in ipairs(order) do
      local img = (type(gy.hero.img) == "string" and gy.hero.img ~= "") and gy.hero.img or FALLBACK_IMG
      if #gy.skins > 1 then all[#all + 1] = { hero = gy.hero, img = img, group = gy }
      else all[#all + 1] = { hero = gy.hero, img = img } end
    end
    local per = MAX_OURS - 1
    local pages = math.max(1, math.ceil(#all / per))
    page = math.max(1, math.min(pages, page))
    list[1] = { hero = rnd, img = "icon_generic_random" }
    for i = (page - 1) * per + 1, math.min(#all, page * per) do list[#list + 1] = all[i] end
    return list, pages
  end

  local function writeRow(k, e, B, c)
    local row = scratchRow(k)
    local item = part(row, H_.item)
    local gd = part(item, H_.generic)
    local ok = put(part(item, H_.command), c, cmdFor(e))
    put(part(item, H_.bundle), c, B.tplBundle)
    put(part(gd, H_.image), c, imageValue(e.img, B.native))
    put(part(gd, H_.locked), c, false)
    put(part(gd, H_.equipped), c, false)
    put(part(gd, H_.is_new), c, false)
    put(part(gd, H_.display_name), c, tileName(e))
    return row, ok
  end

  local function writeEquipped(c)
    if not Q.rows then return end
    for k, e in ipairs(Q.rows) do
      put(part(part(part(scratchRow(k), H_.item), H_.generic), H_.equipped), c, (Q.target or 0) == 0 and worn(e))
    end
  end
  local function writeImages(c)
    if not Q.rows or not Q.B then return end
    for k, e in ipairs(Q.rows) do put(rowImage(scratchRow(k)), c, imageValue(e.img, Q.B.native)) end
  end

  -- BO7 rows first (its own data sources, untouched), then ours
  local function makeList(B, nOurs)
    local DFL = field(LUI, "DataSourceFromList")
    local mk = DFL and field(DFL, "new")
    if type(mk) ~= "function" then return nil, "LUI.DataSourceFromList missing" end
    local ok, L = pcall(mk, B.n + nOurs)
    if not ok or L == nil then return nil, "DataSourceFromList.new failed: " .. tostring(L) end
    local base, first = B.ds, B.first
    local okm = pcall(function()
      L.MakeDataSourceAtIndex = function(self, i, c)
        local off = (tonumber(i) or 0) - first
        if off < B.n then return dsRow(base, i, c) end
        return scratchRow(off - B.n + 1)
      end
    end)
    if not okm then return nil, "MakeDataSourceAtIndex could not be set" end
    Q.ours[L] = true
    return L
  end

  local function gridChildren(grid)
    local ok, kids = call(grid, "GetBuiltChildren")
    if ok and type(kids) == "table" then return #kids end
    ok, kids = call(grid, "GetNumChildren")
    if ok and tonumber(kids) then return tonumber(kids) end
    return "?"
  end

  local function apply(why)
    local c = Q.ctl or ctrl()
    local grid, B = Q.grid, Q.B
    if not grid or not B then return false end
    local tabs = tabList()
    local tab = tabs[Q.tab or 1] or tabs[1]
    local list, pages = entriesFor(tab, Q.page)
    Q.pagesN = pages
    local ds, err = B.ds, nil
    local bad = 0
    Q.rows = {}
    if #list > 0 then
      for k, e in ipairs(list) do
        local _, okc = writeRow(k, e, B, c)
        if not okc then bad = bad + 1 end
        Q.rows[k] = e
      end
      ds, err = makeList(B, #list)
    end
    if ds == nil then log("cannot build the hero list: " .. tostring(err)); return false end
    Q.inSet = true
    local orig = Q.origSet[grid] or field(grid, "SetGridDataSource")
    local ok, e = pcall(orig, grid, ds)
    Q.inSet = false
    Q.applied = ds
    Q.appliedAt = Q.ms
    call(grid, "RefreshContent")
    writeEquipped(c)
    local O = OPS()
    if O then
      O.gridOn = ok or nil
      O.gridPending = nil
      if O.gridOn and O.entry then pcall(function() O.entry.el:closeTree() end); O.entry = nil end
      if O.gridOn and O.open and type(O.close) == "function" then pcall(O.close) end
    end
    log("tab " .. tab.label .. (pages > 1 and (" page " .. Q.page .. "/" .. pages) or "") .. ": " .. #list .. " hero tiles after "
      .. B.n .. " BO7 tiles -> grid list of " .. (B.n + #list) .. " (list count reads " .. tostring(dsCount(ds, c))
      .. "), SetGridDataSource ok=" .. tostring(ok) .. (ok and "" or (" " .. tostring(e))) .. ", command fails " .. bad
      .. ", grid children now " .. tostring(gridChildren(grid)) .. " (" .. tostring(why) .. ")")
    Q.checkKidsAt = Q.ms + 1000
    return ok
  end

  -- ----- catching the grid: SetGridDataSource wrapped on BO7's grid classes and on the found instance -----
  local function isUnder(e, anc)
    local cur = e
    for _ = 1, 60 do
      if cur == nil then return false end
      if cur == anc then return true end
      cur = parentOf(cur)
    end
    return false
  end
  local function onSet(grid, ds)
    if Q.inSet or ds == nil or Q.ours[ds] then return ds end
    Q.seenGrids[grid] = ds
    if Q.host and grid == Q.grid then
      -- BO7 set a new list (filter / faction change): it becomes our base, and our heroes go after it again
      Q.B = nil
      Q.newBaseAt = Q.ms
      log("BO7 set a new list on the operator grid (count " .. tostring(dsCount(ds, ctrl())) .. ")")
    end
    return ds
  end
  local function wrapSet(tbl, key, label)
    local ok, orig = pcall(function() return tbl[key] end)
    if not ok or type(orig) ~= "function" or Q.mine[orig] then return false end
    local w = function(self, ds, ...)
      if Q.alive then
        local okw, nds = pcall(onSet, self, ds)
        if okw then ds = nds end
      end
      return orig(self, ds, ...)
    end
    Q.mine[w] = true
    Q.origOf[w] = orig
    local okset = pcall(function() tbl[key] = w end)
    if okset then log("SetGridDataSource hooked on " .. label) end
    return okset
  end
  local function hookGridClasses()
    if type(LUI) ~= "table" and type(LUI) ~= "userdata" then return end
    local hk = KH(H_.setgrid)
    local function one(cls, label)
      if cls == nil or Q.classHooked[cls] then return end
      local a = wrapSet(cls, "SetGridDataSource", label)
      local b = hk and wrapSet(cls, hk, label .. " (hash key)")
      if a or b then Q.classHooked[cls] = true end
    end
    for _, nm in ipairs({ "UIGrid2", "UIDataSourceGrid", "UIGrid" }) do one(field(LUI, nm), "LUI." .. nm) end
    -- v4: LUI.UIGrid2.new(menu, options, controller, ...) - SoloOperatorSelect passes its list in the options
    -- (options[#f19120fccff9f8e5] = { virtualizedatasource = true, datasource = ... }); remember it per grid
    local function hookNew(cls, label)
      if cls == nil or Q.newHooked[cls] then return end
      local okn, orig = pcall(function() return cls.new end)
      if not okn or type(orig) ~= "function" or Q.mine[orig] then return end
      local w = function(...)
        local r = { orig(...) }
        local args = { ... }
        if Q.alive and r[1] ~= nil then
          pcall(function()
            local opts = args[2]
            local sub = type(opts) == "table" and opts[KH("f19120fccff9f8e5")]
            local ds = type(sub) == "table" and sub[KH("51776a6b6d9d8f98")]
            Q.gridNew[r[1]] = { opts = opts, ds = ds, at = Q.ms }
            Q.gridNewN = (Q.gridNewN or 0) + 1
          end)
        end
        return unpackT(r)
      end
      Q.mine[w] = true
      if pcall(function() cls.new = w end) then Q.newHooked[cls] = true; log("UIGrid2.new watched on " .. label) end
    end
    hookNew(field(LUI, "UIGrid2"), "LUI.UIGrid2")
    hookNew(part(LUI, "671573e84386c1b7"), "LUI[uigrid2]")
    -- v3 diagnostics: the first 40 SetDataSource calls on elements of the Operators page (10 s after it opens) -
    -- shows how the drawn tiles get their rows if no grid list is found
    local UE = field(LUI, "UIElement")
    if UE and not Q.sdsHooked then
      local okg, origSDS = pcall(function() return UE.SetDataSource end)
      if okg and type(origSDS) == "function" and not Q.mine[origSDS] then
        local w = function(self, ds, ...)
          if Q.alive and Q.host and (Q.hostMs or 0) < 10000 and (Q.sdsN or 0) < 40 then
            pcall(function()
              if isUnder(self, Q.host) then
                Q.sdsN = (Q.sdsN or 0) + 1
                local it = part(ds, H_.item)
                log("page SetDataSource " .. Q.sdsN .. ": element " .. tostring(self) .. " tile " .. tostring(Q.tiles[self] == true)
                  .. " ds " .. tostring(ds) .. " name='" .. tostring(value(part(part(it, H_.generic), H_.display_name), Q.ctl or ctrl()))
                  .. "' image=" .. tostring(value(part(part(it, H_.generic), H_.image), Q.ctl or ctrl()))
                  .. " count=" .. tostring(dsCount(ds, Q.ctl or ctrl())))
              end
            end)
          end
          return origSDS(self, ds, ...)
        end
        Q.mine[w] = true
        if pcall(function() UE.SetDataSource = w end) then Q.sdsHooked = true; log("SetDataSource watch on LUI.UIElement (diagnostics, first 10 s on the page)") end
      end
    end
    one(part(LUI, "671573e84386c1b7"), "LUI[uigrid2]")
  end

  -- children walk (LUI: getFirstChild / getNextSibling)
  -- (v4: also GetFirstChild / GetNextSibling, or a getChildren / GetChildren list; the first form that works is remembered)
  local function eachChild(e, fn)
    for _, pair in ipairs({ { "getFirstChild", "getNextSibling" }, { "GetFirstChild", "GetNextSibling" } }) do
      local okf, c = call(e, pair[1])
      if okf then
        if Q.childApi ~= pair[1] then Q.childApi = pair[1]; once("childapi" .. pair[1], "child walk uses " .. pair[1] .. " / " .. pair[2]) end
        local n = 0
        while c ~= nil and n < 400 do
          fn(c)
          local ok2, nx = call(c, pair[2])
          if not ok2 then return end
          c = nx; n = n + 1
        end
        return
      end
    end
    for _, nm in ipairs({ "getChildren", "GetChildren", "GetBuiltChildren" }) do
      local okc, kids = call(e, nm)
      if okc and type(kids) == "table" then
        once("childapi" .. nm, "child walk uses " .. nm)
        for _, k in ipairs(kids) do fn(k) end
        return
      end
    end
    once("childapi-none", "child walk: no child API works on " .. tostring(e))
  end
  local function looksLikeGrid(e)
    if e == nil then return false end
    if field(e, "_isGrid2") == true then return true end
    local idk = KH("8b72e07b55c3ac0") -- "id" key as BO7's generated code writes it
    local id = idk and field(e, idk)
    if id ~= nil and hexOf(id) == H_.grid then return true end
    if hexOf(field(e, "id")) == H_.grid then return true end
    local hk = KH(H_.setgrid)
    if hk and type(field(e, hk)) == "function" then return true end
    if type(field(e, "SetGridDataSource")) == "function" then return true end
    return false
  end
  -- v4 diagnostics: the page's element tree (depth, element, id, data source + its picture), 260 lines max
  local function dumpTree(host, c)
    local n = 0
    local idk = KH("8b72e07b55c3ac0")
    local function walk(e, d)
      if n >= 260 or d > 12 then return end
      n = n + 1
      local id = (idk and field(e, idk)) or field(e, "id")
      local okd, ds = call(e, "GetDataSource")
      local it = okd and part(ds, H_.item) or nil
      local img = it and value(part(part(it, H_.generic), H_.image), c)
      local grid = looksLikeGrid(e)
      log("tree " .. n .. " d" .. d .. ": " .. tostring(e) .. " id " .. tostring(id) .. (grid and " GRID" or "")
        .. (Q.tiles[e] and " TILE" or "") .. (okd and ds ~= nil and (" ds " .. tostring(ds) .. (img ~= nil and (" image " .. tostring(img)) or "")) or "")
        .. (grid and (" children " .. tostring((function() local ok, k = call(e, "GetBuiltChildren"); return ok and type(k) == "table" and #k or "?" end)())) or ""))
      eachChild(e, function(ch) walk(ch, d + 1) end)
    end
    walk(host, 0)
    log("tree: " .. n .. " elements logged")
  end
  local function findGrid(host)
    local g = part(host, H_.grid)
    if g ~= nil then return g, "page field" end
    for grid, _ in pairs(Q.seenGrids) do
      if isUnder(grid, host) then return grid, "SetGridDataSource call" end
    end
    local found, seen = nil, 0
    local function walk(e, d)
      if found or d > 14 or seen > 4000 then return end
      seen = seen + 1
      if e ~= host and looksLikeGrid(e) then found = e; return end
      eachChild(e, function(ch) walk(ch, d + 1) end)
    end
    walk(host, 0)
    if found then return found, "child walk (" .. seen .. " elements)" end
    return nil, "not found (" .. seen .. " elements walked)"
  end
  local function gridDS(grid)
    local ds = Q.seenGrids[grid]
    if ds ~= nil and not Q.ours[ds] then return ds, "SetGridDataSource call" end
    for _, k in ipairs({ "_dataSource", "_gridDataSource", "dataSource" }) do
      local v = field(grid, k)
      if v ~= nil and not Q.ours[v] and type(field(v, "GetDataSourceAtIndex")) == "function" then return v, "grid." .. k end
    end
    local ok, v = call(grid, "GetGridDataSource")
    if ok and v ~= nil and not Q.ours[v] then return v, "GetGridDataSource()" end
    local DS = rawget(G, "_DataSources")
    local arr = part(part(part(part(part(DS, H_.customization), H_.cust_sub), H_.faction), H_.operators), H_.array)
    if arr ~= nil then return arr, "customization.faction.operators._array (build-time path)" end
    return nil, "none"
  end
  local function hookInstance(grid)
    if Q.instHooked[grid] then return end
    Q.instHooked[grid] = true
    local cur = field(grid, "SetGridDataSource")
    if type(cur) ~= "function" then return end
    Q.origSet[grid] = Q.origOf[cur] or cur
    if not Q.mine[cur] then
      local w = function(self, ds, ...)
        if Q.alive then local okw, nds = pcall(onSet, self, ds); if okw then ds = nds end end
        return cur(self, ds, ...)
      end
      Q.mine[w] = true
      pcall(function() grid.SetGridDataSource = w end)
    end
  end

  local function restore(why)
    local grid, B = Q.grid, Q.B
    if grid and B and Q.applied and attached(grid) then
      Q.inSet = true
      pcall(Q.origSet[grid] or field(grid, "SetGridDataSource"), grid, B.ds)
      Q.inSet = false
      log("BO7's own list put back on the grid (" .. why .. ")")
    end
    Q.applied, Q.rows = nil, nil
  end

  -- ===== v5: THE REAL GRID (11-29 14:47 dump) =====
  -- The live game's operator grid is page["operatorgrid"] (id #x06f9269969df7d039 = FNV "operatorgrid"; tiles are
  -- "buttonoperatorselect0", "...1" ...). It is a Lua-driven LUI.UIGrid, NOT a data-source grid: BO7's OPERATOR module
  -- (luafile_18b681130b27a7ac) does grid:SetNumRows(ceil(count / grid:GetNumColumns())), grid:SetNumChildren(count),
  -- grid:SetRefreshChild(function(child, x, y) idx = grid:GetContentIndex(x, y) + 1 ... child._operatorInfo =
  -- self._operators[idx]; child:SetImage(OPERATOR.geticon(ref)); child:registerEventHandler(button_action, select) ...)
  -- and grid:RefreshContent(). So: SetRefreshChild / SetNumChildren / SetNumRows are wrapped on LUI.UIGrid; for the
  -- operator grid our count goes on top of BO7's, and our refresh fills the children past BO7's last index with our
  -- heroes (SetImage = RegisterMaterial(our portrait), SetUnlocked, SetEquipped, our button_action handler = the same
  -- pick path); BO7's children go through BO7's own refresh, untouched.
  local OG_ID = "6f9269969df7d039"
  local function isOpGrid(g)
    local idk = KH("8b72e07b55c3ac0")
    local id = (idk and field(g, idk)) or field(g, "id")
    return id ~= nil and hexOf(id) == OG_ID
  end
  local function ogOf(g)
    local o = Q.og[g]
    if not o then o = { n = 0 }; Q.og[g] = o end
    return o
  end
  local function ogActive(o)
    return Q.host ~= nil and Q.ogGrid == o.grid and (Q.M or 0) > 0
  end
  local function ogPortrait(name)
    local ok, a = pcall(function() return hashAsset and hashAsset(name) end)
    if ok and a ~= nil then return a end
    return name
  end
  -- v8: "< BACK" written on the back tile (children are reused, so it is hidden again on every other tile)
  local function backLabel(child, on)
    local t = Q.backLab[child]
    if t == nil then
      if not on then return end
      t = LUI.UIStyledText.new()
      t:SetAnchorsAndPosition(0, 1, 0, 1, 8, 200, 6, 32)
      local f = field(rawget(G, "FONT_HANDLE"), "PrimaryBold") or field(rawget(G, "FONT_HANDLE"), "TertiaryMedium")
      if f then pcall(function() t:SetFont(f) end) end
      pcall(function() t:SetFontSize(20) end)
      pcall(function() t:SetHandleMouse(false) end)
      t:SetRGB(0xffd798)
      t:setText("< BACK")
      child:addElement(t)
      Q.backLab[child] = t
    end
    t:SetAlpha(on and 1 or 0)
  end
  local function ogSetup(grid, child, k)
    local e = Q.rows and Q.rows[k]
    if not e then return false end
    local o = Q.og[grid]
    Q.ogChild[child] = k
    pcall(function() child.isRandom = false end)
    pcall(function() child.randomType = nil end)
    if o and o.tplInfo ~= nil then
      pcall(function() child._operatorInfo = o.tplInfo end)
      pcall(function() child._operatorIndex = o.tplIndex or 1 end)
    end
    call(child, "SetImage", ogPortrait(e.img), false)
    local badge = part(child, "835f1bafce02b84f") -- operatorskincount
    if badge ~= nil then call(badge, "SetVisible", false) end
    local prem = part(child, "3ef6ec8977d63a58") -- BO7 sets it from operatorInfo (premium / BlackCell look)
    if type(prem) == "function" then pcall(prem, child, false) end
    call(child, "SetUnlocked", true)
    call(child, "SetEquipped", (Q.target or 0) == 0 and worn(e))
    pcall(backLabel, child, e.back == true)
    call(child, "SetFavorite", false)
    call(child, "RemoveContextualMenuFromElement")
    local pk = KH("e7eefe998522ec88") -- button_action
    if pk then
      call(child, "registerEventHandler", pk, function()
        if not tooSoon() then pcall(pickEntry, e) end
        return true
      end)
    end
    return true
  end
  local function ogRefreshFor(grid, bo7fn)
    return function(child, x, y, ...)
      if Q.alive then
        local o = Q.og[grid]
        local okI, ci = pcall(function() return grid:GetContentIndex(x, y) end)
        ci = okI and tonumber(ci) or nil
        if o and ogActive(o) and ci and ci >= 0 then
          local okS = pcall(ogSetup, grid, child, ci + 1)
          if okS then return end
        end
        if Q.ogChild[child] then
          Q.ogChild[child] = nil
          -- v8: BO7's refresh leaves a tile alone when _operatorIndex is already right (luafile_18b681130b27a7ac #67): forget
          -- the copied one, or that BO7 tile would keep our picture and our press
          pcall(function() child._operatorIndex = nil end)
          pcall(backLabel, child, false)
        end
      end
      local r = { bo7fn(child, x, y, ...) }
      if Q.alive then
        pcall(function()
          local o = Q.og[grid]
          if o and o.tplInfo == nil and child._operatorInfo ~= nil and not child.isRandom then
            o.tplInfo = child._operatorInfo
            o.tplIndex = child._operatorIndex
          end
        end)
      end
      return unpackT(r)
    end
  end
  local function ogWrapClass(cls, label)
    if cls == nil or Q.ogHooked[cls] then return end
    local okR, origR = pcall(function() return cls.SetRefreshChild end)
    local okN, origN = pcall(function() return cls.SetNumChildren end)
    local okW, origW = pcall(function() return cls.SetNumRows end)
    if not okR or type(origR) ~= "function" or Q.mine[origR] then return end
    Q.ogOrig = Q.ogOrig or {}
    local wR = function(self, fn, ...)
      if Q.alive and type(fn) == "function" and isOpGrid(self) then
        local o = ogOf(self)
        o.grid, o.refresh = self, fn
        Q.ogSeenN = (Q.ogSeenN or 0) + 1
        return origR(self, ogRefreshFor(self, fn), ...)
      end
      return origR(self, fn, ...)
    end
    Q.mine[wR] = true
    pcall(function() cls.SetRefreshChild = wR end)
    if okN and type(origN) == "function" and not Q.mine[origN] then
      local wN = function(self, n, ...)
        if Q.alive and not Q.inSet and isOpGrid(self) then
          local o = ogOf(self)
          o.grid = self
          local nn = tonumber(n)
          if nn and nn >= 0 then
            o.n = nn
            o.setAt = Q.ms
            if ogActive(o) then
              local total = Q.M or 0 -- v6: an era tab shows only our tiles
              local okc, cols = pcall(function() return self:GetNumColumns() end)
              cols = (okc and tonumber(cols) and tonumber(cols) > 0) and tonumber(cols) or nil
              if cols and type(origW) == "function" then pcall(origW, self, math.ceil(total / cols)) end
              return origN(self, total, ...)
            end
          end
        end
        return origN(self, n, ...)
      end
      Q.mine[wN] = true
      pcall(function() cls.SetNumChildren = wN end)
    end
    Q.ogOrig[cls] = { R = origR, N = origN, W = origW }
    Q.ogHooked[cls] = true
    log("operator grid hooks (SetRefreshChild / SetNumChildren) on " .. label)
  end
  local function ogHookAll()
    if type(LUI) ~= "table" and type(LUI) ~= "userdata" then return end
    for _, nm in ipairs({ "UIGrid", "UIGrid2", "UIDataSourceGrid" }) do ogWrapClass(field(LUI, nm), "LUI." .. nm) end
  end
  local function ogCall(grid, name, ...)
    -- the unwrapped method (our wrappers pass through while Q.inSet)
    Q.inSet = true
    local ok, r = call(grid, name, ...)
    Q.inSet = false
    return ok, r
  end
  local function applyOG(why)
    local grid = Q.ogGrid
    local o = grid and Q.og[grid]
    if not o then return false end
    local tabs = tabList()
    local tab = tabs[Q.tab or 1] or tabs[1]
    local list, pages = entriesFor(tab, Q.page)
    Q.pagesN = pages
    Q.rows = list
    Q.M = #list
    local total = (Q.M > 0) and Q.M or o.n -- v6: era tab = only our tiles, BO7 tab = BO7's own
    local okc, cols = pcall(function() return grid:GetNumColumns() end)
    cols = (okc and tonumber(cols) and tonumber(cols) > 0) and tonumber(cols) or 1
    ogCall(grid, "SetNumRows", math.ceil(total / cols))
    local okn = ogCall(grid, "SetNumChildren", total)
    local okr = ogCall(grid, "RefreshContent")
    local O = OPS()
    if O then
      O.gridOn = okn or nil
      O.gridPending = nil
      if O.gridOn and O.entry then pcall(function() O.entry.el:closeTree() end); O.entry = nil end
      if O.gridOn and O.open and type(O.close) == "function" then pcall(O.close) end
    end
    Q.appliedAt = Q.ms
    log("tab " .. tab.label .. (pages > 1 and (" page " .. Q.page .. "/" .. pages) or "") .. ": " .. Q.M .. " hero tiles (BO7 has "
      .. o.n .. ", shown only on the BO7 tab) -> grid of " .. total .. " (" .. cols .. " columns), SetNumChildren ok=" .. tostring(okn)
      .. ", RefreshContent ok=" .. tostring(okr) .. ", BO7 refresh " .. tostring(o.refresh ~= nil) .. ", template info "
      .. tostring(o.tplInfo ~= nil) .. " (" .. tostring(why) .. ")")
    return okn
  end
  -- our pictures load late: refresh our children again (SetImage) for 20 s after a list change
  local function ogReapply()
    if not Q.ogGrid or not Q.rows then return end
    for child, k in pairs(Q.ogChild) do
      local e = Q.rows[k]
      if e and attached(child) then
        call(child, "SetImage", ogPortrait(e.img), false)
        local badge = part(child, "835f1bafce02b84f")
        if badge ~= nil then call(badge, "SetVisible", false) end
      end
    end
  end

  -- ===== era buttons (BO7's ZMMenuButton, as blackwing_operators_post.lua nativeButton) =====
  local BTN_HEX, PRESS_HEX = "3246871af1e086b7", "e7eefe998522ec88"
  local LABEL_HEX = { "69f6cc5b1a5cbb83", "39f7fcec8fcb623d" }
  local function nativeButton(p, l, r, t, b, text, fn)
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
          pcall(function() el.setText = function() end end)
        end
      end
    end
    local last = -1
    local pk = KH(PRESS_HEX)
    if pk ~= nil then pcall(function() btn:addEventHandler(pk, function()
      local clk = (type(os) == "table" and type(os.clock) == "function") and os.clock() or nil
      if clk then if clk - last < 0.3 then return true end; last = clk end
      if Q.alive and fn then pcall(fn) end
      return true
    end) end) end
    p:addElement(btn)
    local o = { el = btn }
    o.set = function(s) for _, L in ipairs(labels) do pcall(L.set, L.el, s or "") end end
    o.set(text)
    return o
  end

  local function dropUi()
    if Q.ui then
      for _, b in ipairs(Q.ui.btns or {}) do pcall(function() b.el:closeTree() end) end
      if Q.ui.info then pcall(function() Q.ui.info:closeTree() end) end
    end
    if Q.shot then pcall(function() Q.shot:closeTree() end) end
    Q.shot, Q.shotHost = nil, nil
    Q.ui = nil
  end

  local function paintTabs()
    if not Q.ui then return end
    local tabs = tabList()
    for i, b in ipairs(Q.ui.btns) do
      local t = tabs[i]
      if t then
        local lab = t.label
        if i == Q.tab then
          lab = "> " .. lab .. ((Q.pagesN or 1) > 1 and (" " .. Q.page .. "/" .. Q.pagesN) or "")
        end
        b.set(lab)
      end
    end
  end

  -- ===== v8: focus, and the looks of one character inside the grid =====
  -- focus tile k the way BO7's page does it after building its grid (luafile_18b681130b27a7ac #72)
  local function focusTile(k)
    local g = Q.ogGrid
    if not g or not k then return end
    local okp, pos = call(g, "GetPositionForIndex", k - 1)
    if not okp or type(pos) ~= "table" then return end
    call(g, "SetFocusedPosition", pos, true, false)
    local vert = field(field(LUI, "DIRECTION"), "vertical")
    if vert ~= nil then call(g, "SetTargetLine", vert, pos.y, false, true) end
    call(g, "UpdateScrolling")
  end
  local function rowOf(test)
    for k, e in ipairs(Q.rows or {}) do if test(e) then return k end end
    return nil
  end
  local function showRows(why)
    local ok, r = false, nil
    if Q.ogGrid then ok, r = pcall(applyOG, why) elseif Q.grid and Q.B then ok, r = pcall(apply, why) end
    Q.viewAt = clock()
    pcall(paintTabs)
    return ok and r and true or false
  end
  -- run fn after the press that asked for it is over (the pressed tile itself may go away); the 250 ms tick is the safety net
  local function runTodo()
    local f = Q.todo
    Q.todo = nil
    if f and Q.host and attached(Q.host) then
      local ok, e = pcall(f)
      if not ok then once("todo:" .. tostring(e), "view change error: " .. tostring(e)) end
    end
  end
  Q.runTodo = runTodo
  local function later(fn)
    Q.todo = fn
    pcall(function()
      if Q.shot == nil or Q.shotHost ~= Q.host then
        local t = LUI.UIElement.new()
        pcall(function() t:SetHandleMouse(false) end)
        Q.host:addElement(t)
        Q.shot, Q.shotHost = t, Q.host
      end
      local anim = Q.shot:Wait(10)
      if anim then anim.onComplete = function() if Q.alive and Q.todo then runTodo() end end end
    end)
  end
  Q.openLook = function(g)
    if not Q.host then return false end
    Q.viewAt = clock()
    later(function()
      local tab = tabList()[Q.tab or 1] or {}
      Q.look = { name = g.name, sec = tab.sec }
      local ok = showRows("looks of " .. tostring(g.name))
      if ok and Q.look then
        focusTile(rowOf(worn) or 2)
        log("grid open operator " .. tostring(g.name) .. ": " .. tostring(#(g.skins or {})) .. " looks in the grid")
        return
      end
      -- the grid did not take them: everything back, and the list page as before v8
      Q.look = nil
      showRows("looks failed")
      local O = OPS()
      local okg = false
      if O and type(O.openSkins) == "function" then
        Q.listOnly = true
        local okc, r = pcall(O.openSkins, g)
        Q.listOnly = nil
        okg = okc and r
      end
      log("grid open operator " .. tostring(g.name) .. ": the grid did not take the looks, list page -> " .. tostring(okg))
    end)
    return true
  end
  Q.closeLook = function(why)
    if not Q.look then return false end
    Q.viewAt = clock()
    later(function()
      local name = Q.look and Q.look.name
      Q.look = nil
      showRows(why)
      if name then focusTile(rowOf(function(e) return e.group and e.group.name == name end)) end
    end)
    return true
  end

  local function selectTab(i, samePressNextPage)
    local tabs = tabList()
    if i < 1 then i = #tabs elseif i > #tabs then i = 1 end
    Q.look, Q.todo = nil, nil
    if (tabs[i] or {}).sec ~= 0 then Q.eraTab = i end
    if samePressNextPage and i == Q.tab and (Q.pagesN or 1) > 1 then
      Q.page = (Q.page % Q.pagesN) + 1
    elseif i ~= Q.tab then
      Q.page = 1
    end
    Q.tab = i
    if Q.ogGrid then pcall(applyOG, "tab") elseif Q.grid and Q.B then pcall(apply, "tab") end
    pcall(paintTabs)
  end

  -- the FOR button's text: who a hero press picks for (kept when the page is closed and opened again)
  local function forText() return (Q.target or 0) == 0 and "FOR: YOU" or ("FOR: COMPUTER " .. Q.target) end
  local function buildUi()
    dropUi()
    local host = Q.host
    if host == nil then return end
    local tabs = tabList()
    local x0 = tonumber(getDvar("bw_grid_tabs_x", "")) or 380
    local y0 = tonumber(getDvar("bw_grid_tabs_y", "")) or 615
    local forW = 190
    local w = math.floor((1880 - forW - 8 - x0 - (#tabs - 1) * 4) / #tabs)
    local ui = { btns = {} }
    Q.ui = ui
    for i, t in ipairs(tabs) do
      local l = x0 + (i - 1) * (w + 4)
      local b = nativeButton(host, l, l + w, y0, y0 + 46, t.label, function() selectTab(i, true) end)
      if b then ui.btns[#ui.btns + 1] = b end
    end
    local fb = nativeButton(host, 1880 - forW, 1880, y0, y0 + 46, forText(), function()
      Q.target = ((Q.target or 0) + 1) % (MAX_COMP + 1)
      Q.lastInfo = nil
      if Q.ui and Q.ui.forBtn then Q.ui.forBtn.set(forText()) end
      -- the check mark is the player's own hero: draw the tiles again
      if Q.ogGrid and (Q.M or 0) > 0 then ogCall(Q.ogGrid, "RefreshContent") else Q.equipDirty = true end
      log("picking for " .. (Q.target == 0 and "you" or ("computer " .. Q.target)))
    end)
    if fb then ui.forBtn = fb; ui.btns[#ui.btns + 1] = fb end
    -- hero name line for a focused hero tile (BO7's own name panel shows the copied stock operator)
    local ok, info = pcall(function()
      local e = LUI.UIStyledText.new()
      local iy = tonumber(getDvar("bw_grid_info_y", "")) or 571
      e:SetAnchorsAndPosition(0, 1, 0, 1, x0, 1880, iy, iy + 34)
      local fonts = rawget(G, "FONT_HANDLE")
      local f = field(fonts, "PrimaryBold") or field(fonts, "TertiaryMedium")
      if f then pcall(function() e:SetFont(f) end) end
      pcall(function() e:SetFontSize(26) end)
      e:SetRGB(0xffd798)
      pcall(function() e:setText("") end)
      host:addElement(e)
      return e
    end)
    if ok then ui.info = info end
    -- Lobby 3D Operator Showcase (full hangar backdrop hiding Dempsey + clean tall cutout of selected Star Wars/LEGO operator)
    pcall(function()
      local rm = rawget(G, "RegisterMaterial")
      local bg = LUI.UIImage.new()
      bg:SetAnchorsAndPosition(0, 1, 0, 1, 0, 1920, 76, 610)
      bg:SetRGB(0xffffff); bg:SetAlpha(0)
      if type(rm) == "function" then
        local okb, bm = pcall(rm, "bw_opshow_bg")
        if okb and bm then pcall(function() bg:setImage(bm) end) end
      end
      host:addElement(bg); ui.showBg = bg

      local bar = LUI.UIImage.new()
      bar:SetAnchorsAndPosition(0, 1, 0, 1, 0, 1920, 608, 610)
      bar:SetRGB(0x38bdf8); bar:SetAlpha(0)
      host:addElement(bar); ui.showBar = bar

      local img = LUI.UIImage.new()
      img:SetAnchorsAndPosition(0, 1, 0, 1, 710, 1210, 82, 582)
      img:SetRGB(0xffffff); img:SetAlpha(0)
      host:addElement(img); ui.showImg = img

      local fonts = rawget(G, "FONT_HANDLE")
      local f = field(fonts, "PrimaryBold") or field(fonts, "TertiaryMedium")
      local nm = LUI.UIStyledText.new()
      nm:SetAnchorsAndPosition(0, 1, 0, 1, 60, 640, 140, 186)
      if f then pcall(function() nm:SetFont(f) end) end
      pcall(function() nm:SetFontSize(38) end)
      nm:SetRGB(0xffd798); nm:SetAlpha(0)
      pcall(function() nm:setText("") end)
      host:addElement(nm); ui.showName = nm

      local sub = LUI.UIStyledText.new()
      sub:SetAnchorsAndPosition(0, 1, 0, 1, 60, 640, 192, 222)
      if f then pcall(function() sub:SetFont(f) end) end
      pcall(function() sub:SetFontSize(18) end)
      sub:SetRGB(0x7dd3fc); sub:SetAlpha(0)
      pcall(function() sub:setText("") end)
      host:addElement(sub); ui.showSub = sub
    end)
    pcall(paintTabs)
    log("era buttons added: " .. #ui.btns .. "/" .. #tabs .. " (" .. table.concat((function() local s = {} for _, t in ipairs(tabs) do s[#s + 1] = t.label end return s end)(), ", ") .. ")")
  end

  -- v6: the focused tile of the operator grid, if it is one of ours -> its entry
  local function ogFocused()
    local g = Q.ogGrid
    if not g or not Q.rows or (Q.M or 0) <= 0 then return nil end
    local okf, idx = call(g, "GetFocusPositionIndex")
    if not okf or idx == nil then return nil end
    local okp, pos = call(g, "GetPositionForIndex", idx)
    if not okp or type(pos) ~= "table" then return nil end
    local oke, el = call(g, "GetElementAtPosition", pos.x, pos.y)
    local k = oke and el and Q.ogChild[el]
    return k and Q.rows[k] or nil, el
  end
  Q.ogFocused = ogFocused
  -- v8: the focused tile when it is one of BO7's own
  local function bo7Focused()
    local g = Q.ogGrid
    if not g then return nil end
    local okf, idx = call(g, "GetFocusPositionIndex")
    if not okf or idx == nil then return nil end
    local okp, pos = call(g, "GetPositionForIndex", idx)
    if not okp or type(pos) ~= "table" then return nil end
    local oke, el = call(g, "GetElementAtPosition", pos.x, pos.y)
    if not oke or el == nil or Q.ogChild[el] then return nil end
    return el
  end
  local function isEquipped(el)
    local ok, v = call(el, "IsEquipped")
    return ok and v ~= nil and v ~= false
  end

  -- ===== v8: a BO7 operator equipped by the player wins over the hero =====
  local function giveBack(why)
    local O = OPS()
    if not O or type(O.pickHero) ~= "function" or not inFrontend() then return false end
    local op = pickVal("bw_op_skin")
    if (tonumber(pickVal("bw_hero")) or 0) == 0 and (op == "" or op == "0") then return false end
    local was = pickVal("bw_hero")
    -- the same object as the list page's STOCK BO7 button
    local ok = O.pickHero({ idx = 0, grp = 0, name = "STOCK BO7 OPERATOR", perk = "your BO7 operator, random hero perk each match" })
    Q.lastInfo = nil
    log("hero " .. was .. " taken back, the player equipped a BO7 operator (" .. tostring(why) .. ") -> " .. tostring(ok))
    return ok
  end
  local function visibleMenu()
    local f = field(field(LUI, "FlowManager"), "GetVisibleMenu")
    if type(f) ~= "function" then return nil end
    local ok, m = pcall(f)
    if not ok or m == nil then return nil end
    return hexOf(field(m, "id")) or nil, m
  end
  -- BO7's menus that open over / from this page: OPERATOR.CustomizationMenuRef, PreviewMenuRef, BioMenuRef, OperatorSkinMenuRef
  -- (luafile_5d4da7af2f61fcac); [id] = true: a skin can be equipped there
  local SUB_MENUS = { ["f221e718c2e8e646"] = true, ["a967e4c26cb834e8"] = true, ["3d3637e4927b58a8"] = false, ["6a35d727484cd099"] = false }
  -- GetVisibleMenu gives the top menu element of BO7's stack (luafile_315674bb82215b4 #34). Any menu or popup that does not hold
  -- this page is on top of it: its keys are not ours. The menu that was there when the page came up (Q.baseMenu) and BO7's main
  -- menu always count as the page's own, so the keys also work if the page is not a child of that element.
  local function covered()
    local id, m = visibleMenu()
    if m == nil then return false end
    if id and SUB_MENUS[id] ~= nil then return true end
    if Q.host and isUnder(Q.host, m) then return false end
    local b = Q.baseMenu
    if b and (b.el == m or (id and b.id == id)) then return false end
    local okn, name = pcall(part(rawget(G, "MenuUtils"), "feadf92c2e0d6809"))
    if id and (id == H_.page or (okn and name ~= nil and hexOf(name) == id)) then return false end
    once("covered" .. tostring(id), "another BO7 menu is on top of the page (" .. tostring(id) .. "): equip / customize keys left to BO7")
    return true
  end
  -- BO7's customize menu: a skin equipped there equips the operator through OPERATOR[a441e949ce2518cf]. Other callers of that
  -- function are not presses, so only right after a press and while that menu is on screen.
  local function hookEquip()
    local OP = rawget(G, "OPERATOR")
    local key = KH("a441e949ce2518cf")
    if OP == nil or key == nil then return end
    local okf, f = pcall(function() return OP[key] end)
    if not okf or type(f) ~= "function" or Q.mine[f] then return end
    local w = function(...)
      if Q.alive then
        pcall(function()
          local t = clock()
          if SUB_MENUS[visibleMenu() or ""] and Q.pressAt and (t == nil or t - Q.pressAt < 1.5) then giveBack("BO7's customize menu") end
        end)
      end
      return f(...)
    end
    Q.mine[w] = true
    if pcall(function() OP[key] = w end) then log("BO7's equip watched (customize menu)") end
  end
  -- R / alt1 on a BO7 tile: BO7 gets the key as always; when that tile is (or becomes) the equipped one, the hero goes. Needed
  -- because BO7 shows EQUIPPED without an action on the operator that is already equipped.
  local function watchEquip()
    local el = bo7Focused()
    if el ~= nil then Q.eqW = { el = el, idx = field(el, "_operatorIndex"), till = Q.ms + 1000 } end
  end
  local function checkEquip()
    local w = Q.eqW
    if not w then return end
    if Q.ms > w.till or bo7Focused() ~= w.el or field(w.el, "_operatorIndex") ~= w.idx then Q.eqW = nil; return end
    if isEquipped(w.el) then Q.eqW = nil; giveBack("EQUIP on its tile") end
  end
  -- EQUIP / CUSTOMIZE on one of our tiles
  local function keyAct(act, e)
    local t = clock()
    if tooSoon() or (t and Q.actAt and t >= Q.actAt and t - Q.actAt < 0.25) then return end
    if act == "looks" and not (e.back or e.group) then return end -- one look: nothing to customize
    Q.actAt = t
    pickEntry(e)
  end
  -- BO7's prompts clicked with the mouse: each click runs page["OperatorPrompts"]._promptData[name].action, looked up at the click
  -- (luafile_7ffaa07237bd5c44 #1, luafile_6c1172b2ad366f06 #22). On a hero tile the tile carries a copied BO7 operator, so BO7's own
  -- CUSTOMIZE / favourite action would work on that hidden operator. EQUIPPED has no action in BO7: ours takes the hero back on
  -- BO7's equipped tile, and picks on a hero tile (BO7 shows EQUIPPED there when the copied operator is the equipped one).
  local PROMPTS = { CUSTOMIZE = "looks", SKINS = "looks", FAVORITE = "none", EQUIPPED = "equip" }
  local function hookPrompts(host)
    local data = field(part(host, "964680debbdd0100"), "_promptData")
    if type(data) ~= "table" then log("BO7's prompts not found: mouse clicks on them stay BO7's"); return end
    for nm, act in pairs(PROMPTS) do
      local d = data[nm]
      local f = type(d) == "table" and d.action or nil
      if type(d) == "table" and (nm == "EQUIPPED" or type(f) == "function") and not (f and Q.mine[f]) then
        local w = function(...)
          if Q.alive then
            local ok, e = pcall(ogFocused)
            if ok and e then
              if act ~= "none" and not Q.overlayUp() then pcall(keyAct, act, e) end
              return
            end
            if nm == "EQUIPPED" then
              pcall(function()
                local el = bo7Focused()
                if el ~= nil and isEquipped(el) then giveBack("EQUIPPED prompt") end
              end)
            end
          end
          if type(f) == "function" then return f(...) end
        end
        Q.mine[w] = true
        d.action = w
      end
    end
  end
  local function hookPage(host)
    pcall(hookPrompts, host)
    -- BO7's RANDOM tile: a plain press equips it at once (#66 -> #55 -> page:_SelectRandomOperator #59, looked up at the press)
    local rf = field(host, "_SelectRandomOperator")
    if type(rf) == "function" and not Q.mine[rf] then
      local w = function(self, btn, ...)
        local r = { rf(self, btn, ...) }
        if Q.alive and not Q.inSet then
          pcall(function() if btn ~= nil and not Q.ogChild[btn] and isEquipped(btn) then giveBack("RANDOM tile") end end)
        end
        return unpackT(r)
      end
      Q.mine[w] = true
      host._SelectRandomOperator = w
    end
    for _, nm in ipairs({ "UpdateOperatorEquipped", "SetFocusedOperatorToFavorite" }) do
      local f = field(host, nm)
      if type(f) == "function" and not Q.mine[f] then
        local equip = nm == "UpdateOperatorEquipped"
        local w = function(self, ...)
          local e = Q.alive and ogFocused() or nil
          if e then
            if equip and not Q.inSet and not Q.overlayUp() and not covered() then pcall(keyAct, "equip", e) -- BO7's EQUIP prompt, clicked on our tile
            else once("pguard" .. nm, "BO7 page " .. nm .. " skipped: one of our hero tiles is focused") end
            return
          end
          local r = { f(self, ...) }
          if equip and Q.alive and not Q.inSet then
            pcall(function()
              local el = bo7Focused()
              if el ~= nil and isEquipped(el) then giveBack("EQUIP prompt") end
            end)
          end
          return unpackT(r)
        end
        Q.mine[w] = true
        host[nm] = w
      end
    end
  end
  -- v6: BO7's big operator name (DetailOperatorName widget, caught in the builder hook) shows the copied BO7
  -- template's name on our tiles - write our hero's name into its first text, blank the others
  local function textsOf(e, out, d)
    if d > 8 or #out > 12 then return end
    if d > 0 and type(field(e, "setText")) == "function" then
      local okc, ch = call(e, "getFirstChild")
      if not (okc and ch ~= nil) then out[#out + 1] = e end -- a text leaf, not a container
    end
    eachChild(e, function(ch) textsOf(ch, out, d + 1) end)
  end
  -- v7: lines per widget kind; BO7 writes its own text again on each focus change, so this runs every tick while one
  -- of our tiles is focused
  local function setHeader(e)
    local h = e.hero
    if e.back then h = { idx = 0, name = "", side = "", perk = "", desc = "" } end
    local name = string.upper(tileName(e))
    local O = OPS()
    local sg = O and type(O.sigOf) == "function" and O.sigOf(h) or nil
    local sec = sectionNames()[secOf(h)] or ""
    local side = sg and (string.upper(tostring(sg.side)) .. " SIDE") or tostring(h.side or "")
    local perk = sg and (string.upper(sg.perk) .. ": " .. tostring(sg.words)) or tostring(h.perk or "")
    local lines = {
      name = { name },
      basic = { name, sec, side .. "  //  " .. perk },
      bio = { perk, tostring(h.desc or "") },
    }
    if e.back then lines.basic = { name, tostring(e.of), tostring(e.ofN) .. " LOOKS" }; lines.bio = {} end
    for w, kind in pairs(Q.nameW) do
      if attached(w) and isUnder(w, Q.host) then
        local ts = Q.nameTexts[w]
        if not ts then
          ts = {}
          textsOf(w, ts, 0)
          Q.nameTexts[w] = ts
          local was = {}
          for i, t in ipairs(ts) do
            local okg, tx = call(t, "getText")
            was[#was + 1] = i .. "='" .. tostring(okg and tx or "?") .. "'"
          end
          log("operator " .. tostring(kind) .. " widget: " .. #ts .. " text elements (" .. table.concat(was, ", ") .. ")")
        end
        local L = lines[kind] or { name }
        for i, t in ipairs(ts) do pcall(function() t:setText(L[i] or "") end) end
      end
    end
  end

  local function updateInfo(c)
    if not Q.ui or not Q.ui.info then return end
    local DS = rawget(G, "_DataSources")
    local fi = tonumber(value(part(part(part(DS, H_.customization), H_.operators), H_.focusIdx), c))
    local txt = ""
    if Q.ogGrid and Q.rows then
      fi = nil
      local fe = ogFocused()
      if fe then
        Q.headerName = tileName(fe)
        pcall(setHeader, fe)
      else
        Q.headerName = nil
      end
      local g = Q.ogGrid
      local okf, idx = call(g, "GetFocusPositionIndex")
      if okf and idx ~= nil then
        local okp, pos = call(g, "GetPositionForIndex", idx)
        if okp and type(pos) == "table" then
          local oke, el = call(g, "GetElementAtPosition", pos.x, pos.y)
          local k = oke and el and Q.ogChild[el]
          local e = k and Q.rows[k]
          if e then
            local h = e.hero
            local O = OPS()
            local s = O and type(O.sigOf) == "function" and O.sigOf(h) or nil
            local perk = s and (s.perk .. ": " .. tostring(s.words) .. "  (" .. string.upper(tostring(s.side)) .. " SIDE)") or tostring(h.perk or "")
            txt = tileName(e) .. ((perk ~= "") and ("   //   " .. string.upper(perk)) or "")
              .. (worn(e) and "   [SELECTED]" or "")
            if e.back then txt = tileName(e) .. "   //   " .. tostring(e.of) .. "  -  " .. tostring(e.ofN) .. " LOOKS" end
          end
        end
      end
    end
    if fi and Q.rows and Q.B then
      -- focused index -> position after BO7's rows (index base as BO7's list)
      local e = Q.rows[fi - Q.B.first - Q.B.n + 1]
      if e then
        local h = e.hero
        local O = OPS()
        local s = O and type(O.sigOf) == "function" and O.sigOf(h) or nil
        local perk = s and (s.perk .. ": " .. tostring(s.words) .. "  (" .. string.upper(tostring(s.side)) .. " SIDE)")
          or tostring(h.perk or "")
        txt = tileName(e) .. ((perk ~= "") and ("   //   " .. string.upper(perk)) or "")
          .. (worn(e) and "   [SELECTED]" or "")
      end
    end
    if (Q.target or 0) >= 1 then
      local cur = getDvar("bw_comp_pick_name_" .. Q.target, "")
      if (tabList()[Q.tab or 1] or {}).sec == 0 then
        -- BO7 equips its own operators for the player only
        txt = "BO7'S OPERATORS ARE ALWAYS FOR YOU   (COMPUTER " .. Q.target .. ": " .. (cur ~= "" and cur or "random") .. ")"
      else
        txt = "PICKING FOR COMPUTER " .. Q.target .. " (now: " .. (cur ~= "" and cur or "random") .. ")   " .. txt
      end
    end
    if txt == "" then
      local tabs = tabList()
      local t = tabs[Q.tab or 1]
      if t and t.sec > 0 then
        local names = sectionNames()
        txt = "BLACKWING HEROES  //  " .. tostring(names[t.sec]) .. "  -  " .. #(heroGroups()[t.sec] or {}) .. " heroes   (Z / C or LT / RT: era)"
      end
    end
    if txt ~= Q.lastInfo then Q.lastInfo = txt; pcall(function() Q.ui.info:setText(txt) end) end
    -- Update Lobby 3D Operator Showcase Panel
    if Q.ui and Q.ui.showImg then
      local feShow = (Q.ogGrid and Q.rows) and ogFocused() or nil
      if feShow and feShow.hero and (tonumber(feShow.hero.idx) or 0) > 0 then
        local h = feShow.hero
        local sid = tostring(h.idx)
        local nowMs = Q.ms or 0
        if Q.lastShowId ~= sid or (nowMs - (Q.lastShowMatMs or 0)) >= 1500 then
          Q.lastShowId = sid
          Q.lastShowMatMs = nowMs
          local rm = rawget(G, "RegisterMaterial")
          local matName = "bw_opshow_" .. sid
          local mat = nil
          if type(rm) == "function" then
            local okb, bm = pcall(rm, "bw_opshow_bg")
            if okb and bm then pcall(function() Q.ui.showBg:setImage(bm) end) end
            local okm, m = pcall(rm, matName)
            if okm and m then mat = m end
            if not mat and type(feShow.img) == "string" and feShow.img ~= "" then
              local okf, mf = pcall(rm, feShow.img)
              if okf and mf then mat = mf end
            end
          end
          if mat then pcall(function() Q.ui.showImg:setImage(mat) end) end
          pcall(function() Q.ui.showName:setText(string.upper(tileName(feShow))) end)
          local O = OPS()
          local ml = (O and type(O.matchLabel) == "function") and O.matchLabel(h) or "In match: custom operator"
          pcall(function() Q.ui.showSub:setText(ml) end)
        end
        pcall(function() Q.ui.showBg:SetAlpha(1) end)
        pcall(function() Q.ui.showBar:SetAlpha(0.75) end)
        pcall(function() Q.ui.showImg:SetAlpha(1) end)
        pcall(function() Q.ui.showName:SetAlpha(1) end)
        pcall(function() Q.ui.showSub:SetAlpha(0.95) end)
      else
        if Q.lastShowId ~= "" then
          Q.lastShowId = ""
          pcall(function() Q.ui.showBg:SetAlpha(0) end)
          pcall(function() Q.ui.showBar:SetAlpha(0) end)
          pcall(function() Q.ui.showImg:SetAlpha(0) end)
          pcall(function() Q.ui.showName:SetAlpha(0) end)
          pcall(function() Q.ui.showSub:SetAlpha(0) end)
        end
      end
    end
  end

  -- ===== spotting the page (SoloOperatorSelect) =====
  local function hookBuilder()
    Q.builders = Q.builders or setmetatable({}, { __mode = "k" })
    for _, builder in ipairs({ rawget(G, "MenuBuilder") or false, field(LUI, "MenuBuilder") or false }) do
      if type(builder) == "table" and not Q.builders[builder] then
        local orig = field(builder, "BuildRegisteredType")
        if type(orig) == "function" then
          local function pack(...) return { n = select("#", ...), ... } end
          local wrap = function(ref, data, ...)
            if not Q.alive then return orig(ref, data, ...) end
            local hx = hexOf(ref)
            local rs = tostring(ref)
            -- v4 diagnostics: every widget built while the Operators page builds and for 5 s after (150 lines max)
            local isPage = (hx == H_.page)
            if isPage then Q.inPageBuild = (Q.inPageBuild or 0) + 1 end
            local res = pack(pcall(orig, ref, data, ...))
            if isPage then Q.inPageBuild = math.max(0, (Q.inPageBuild or 1) - 1); Q.buildLogUntil = Q.ms + 5000 end
            if not res[1] then error(res[2], 0) end
            local el = res[2]
            pcall(function()
              if ((Q.inPageBuild or 0) > 0 or (Q.buildLogUntil and Q.ms <= Q.buildLogUntil)) and (Q.buildLogN or 0) < 150 then
                Q.buildLogN = (Q.buildLogN or 0) + 1
                log("built (page " .. tostring((Q.inPageBuild or 0) > 0 and "building" or "after") .. ") " .. Q.buildLogN .. ": "
                  .. rs .. " -> " .. tostring(el))
              end
            end)
            if el ~= nil then
              if isPage then
                Q.pages[el] = true
                Q.newPage = el
              elseif hx == "510c3f2d6f65997f" or rs:lower():find("detailoperatorname", 1, true) then
                Q.nameW[el] = "name" -- DetailOperatorName: BO7's big operator name
              elseif hx == "7d865f5a50a64b2c" or rs:lower():find("solooperatorbasicinfo", 1, true) then
                Q.nameW[el] = "basic" -- SoloOperatorBasicInfo: name / faction tag / role line
              elseif hx == "f104843ca0bc93d4" or rs:lower():find("solooperatorbio", 1, true) then
                Q.nameW[el] = "bio" -- SoloOperatorBio: the blurb on the right
              elseif hx == "830b559187400e41" or rs:lower():find("buttonoperatorselect", 1, true) then
                Q.tiles[el] = true -- ButtonOperatorSelect: an operator tile the grid drew
                Q.tileN = (Q.tileN or 0) + 1
              end
            end
            return unpackT(res, 2, res.n)
          end
          local ok = pcall(function() builder.BuildRegisteredType = wrap end)
          if (not ok or field(builder, "BuildRegisteredType") ~= wrap) and type(hashName) == "function" then
            pcall(function() builder[hashName("BuildRegisteredType")] = wrap end)
          end
          Q.builders[builder] = true
        end
      end
    end
  end

  local function closePage(why)
    pcall(restore, why)
    dropUi()
    if Q.ogGrid and attached(Q.ogGrid) and Q.og[Q.ogGrid] then
      Q.M = 0
      local o = Q.og[Q.ogGrid]
      pcall(function() Q.ogGrid:SetNumRows(math.ceil(o.n / Q.ogGrid:GetNumColumns())) end)
      pcall(function() Q.inSet = true; Q.ogGrid:SetNumChildren(o.n); Q.ogGrid:RefreshContent() end)
      Q.inSet = false
    end
    Q.host, Q.hostMs, Q.grid, Q.B, Q.ctl, Q.ogGrid, Q.M = nil, 0, nil, nil, nil, nil, 0
    Q.look, Q.todo, Q.eqW, Q.baseMenu = nil, nil, nil, nil
    local O = OPS()
    if O then O.gridOn, O.gridPending = nil, nil end
  end

  local function tabForPick()
    local cur = tonumber(pickVal("bw_hero")) or 0
    local tabs = tabList()
    if cur > 0 then
      local O = OPS()
      local h = O and type(O.heroAt) == "function" and O.heroAt(cur)
      if h then
        local s = secOf(h)
        for i, t in ipairs(tabs) do if t.sec == s then return i end end
      end
    end
    return tabs[2] and 2 or 1
  end

  -- ===== v8: F6 / BLACKWING_OPERATORS.openMenu -> the hero tabs of BO7's page; the list page is the fallback =====
  local function gridUp() return Q.host ~= nil and not Q.gaveUp and (Q.ogGrid ~= nil or (Q.grid ~= nil and Q.B ~= nil)) end
  local function goHeroes(why)
    if (tabList()[Q.tab or 1] or {}).sec == 0 then selectTab(Q.eraTab or tabForPick(), false) end
    later(function() focusTile(rowOf(worn) or 1) end)
    log("hero tabs of the grid opened (" .. tostring(why) .. ")")
  end
  Q.goHeroes = goHeroes
  local function frontend()
    local F = rawget(G, "BLACKWING_FRONTEND")
    return type(F) == "table" and F or nil
  end
  -- another Blackwing screen is on top: its keys are not ours
  local function overlayUp()
    local O, F, M = OPS(), frontend(), rawget(G, "BLACKWING_MENU")
    if O and O.open then return true end
    if F and F.alive and F.wanted then return true end
    if type(M) == "table" and M.alive and M.open then return true end
    return false
  end
  Q.overlayUp = overlayUp
  -- ask BO7 for its OPERATORS tab. BO7's own function (luafile_1f0fe7d0a6d883fd #337) sends the main menu {tabID = ..} when it is up,
  -- or closes the menus above it first; the main menu then runs FocusTabByID (luafile_264cdfcb5b318bf8 #31 / #33).
  local function askForPage()
    local T = rawget(G, "MAINMENUTABS")
    local d = part(field(T, "TabData"), H_.page)
    local go = part(T, "6926f61952be9052")
    if d == nil or type(go) ~= "function" then return false, "no OPERATORS tab in MAINMENUTABS" end
    local can = part(T, "b77f469e4bff3ad")
    if type(can) == "function" then
      local ok, v = pcall(can, ctrl(), KH(H_.page))
      if ok and not v then return false, "the OPERATORS tab is disabled" end
    end
    local nameF = part(rawget(G, "MenuUtils"), "feadf92c2e0d6809")
    local okn, name = pcall(nameF)
    if not okn or name == nil then return false, "main menu name unknown" end
    local FM = field(LUI, "FlowManager")
    local oke, ent = pcall(function() return FM.GetMenuByName(name) end)
    local oks, inS = pcall(function() return FM.IsInStack(name) end)
    if not ((oke and ent and field(ent, "menu") ~= nil) or (oks and inS)) then return false, "BO7's main menu is not open" end
    local ok, e = pcall(go, ctrl(), field(d, "menuName") or KH(H_.page))
    if not ok then return false, "BO7's function failed: " .. tostring(e) end
    return true
  end
  -- true = handled here, false = the caller opens the list page as before
  local function openMenuNew()
    local O = OPS()
    if Q.listOnly or not O or O.open or not inFrontend() or getDvar("bw_ops_grid", "1") == "0" then return false end
    local F = frontend()
    if Q.host and attached(Q.host) then
      if Q.gaveUp or type(O.skins) == "table" then return false end
      if F and F.wanted then F.wanted = false end
      if gridUp() then goHeroes("open menu") else Q.route = Q.route or { at = Q.ms } end
      return true
    end
    if type(O.skins) == "table" or getDvar("bw_ops_direct", "1") == "0" then return false end
    if Q.route then return true end
    local ok, why = askForPage()
    if not ok then log("BO7's OPERATORS page cannot be opened from here (" .. tostring(why) .. ") - list page"); return false end
    Q.route = { at = Q.ms, F = F, wanted = F and F.wanted }
    if F then F.wanted = false end
    log("asked BO7 for its OPERATORS page")
    return true
  end
  local function hookOpenMenu()
    local O = OPS()
    if not O then return end
    local f = O.openMenu
    if type(f) ~= "function" or Q.mine[f] then return end
    local w = function(...)
      if Q.alive then
        local ok, done = pcall(openMenuNew)
        if ok and done then return end
        if not ok then Q.route = nil; once("openmenu:" .. tostring(done), "open menu error: " .. tostring(done)) end
      end
      return f(...)
    end
    Q.mine[w] = true
    Q.openW, Q.openF = w, f
    O.openMenu = w
  end
  local function routeTick()
    local r = Q.route
    if not r then return end
    if gridUp() then Q.route = nil; goHeroes("BO7's page is up"); return end
    if Q.host and not Q.gaveUp then return end -- the page is there, its grid is still being looked for
    if not Q.host and Q.ms - r.at < 5000 then return end
    Q.route = nil
    log("no OPERATORS grid came up - list page")
    if r.F and r.wanted then r.F.wanted = true end
    if Q.openF then pcall(Q.openF) end
  end
  local function hookAll()
    pcall(hookOpenMenu)
    pcall(hookEquip)
  end

  local function tick()
    pcall(hookAll)
    pcall(hookBuilder)
    pcall(hookGridClasses)
    pcall(ogHookAll)
    Q.ms = Q.ms + 250
    if not inFrontend() then Q.route = nil; if Q.host then closePage("match") end return end
    if getDvar("bw_ops_grid", "1") == "0" then Q.route = nil; if Q.host then closePage("bw_ops_grid 0") end return end
    -- newest SoloOperatorSelect on screen
    if Q.newPage and Q.newPage ~= Q.host and attached(Q.newPage) then
      if Q.host then closePage("new page") end
      Q.host, Q.hostMs, Q.grid, Q.B, Q.gaveUp, Q.ctl, Q.searchN = Q.newPage, 0, nil, nil, nil, nil, 0
      Q.newPage = nil
      Q.tab = tabForPick(); Q.page = 1
      local bid, bel = visibleMenu()
      if bel ~= nil and (bid == nil or SUB_MENUS[bid] == nil) then Q.baseMenu = { id = bid, el = bel } end
      log("Operators grid page on screen (SoloOperatorSelect) - looking for its operator grid")
    end
    pcall(routeTick)
    if not Q.host then return end
    if not attached(Q.host) then closePage("page closed"); log("Operators grid page closed"); return end
    Q.hostMs = Q.hostMs + 250
    if Q.todo then Q.runTodo() end
    if Q.eqW then pcall(checkEquip) end
    local O = OPS()
    local c = Q.ctl or ctrl()
    if Q.gaveUp then return end
    if not Q.ui and Q.hostMs >= 500 then pcall(buildUi) end
    -- v5: the real operator grid (LUI.UIGrid, page["operatorgrid"]) seen through our SetRefreshChild hook
    if not Q.ogGrid then
      for g, o in pairs(Q.og) do
        if o.refresh and isUnder(g, Q.host) then Q.ogGrid = g; break end
      end
      if Q.ogGrid then
        local o = Q.og[Q.ogGrid]
        log("operator grid (LUI.UIGrid " .. tostring(Q.ogGrid) .. ") with BO7's own refresh: " .. tostring(o.n) .. " BO7 tiles")
        pcall(hookPage, Q.host)
        Q.B = Q.B or { n = o.n, first = 0, native = nil }
        if (tabList()[Q.tab or 1] or {}).sec ~= 0 then pcall(applyOG, "page open") end
        pcall(paintTabs)
      elseif Q.hostMs == 3000 then
        local g = part(Q.host, OG_ID)
        log("operator grid hook status: page[operatorgrid] " .. tostring(g) .. ", grids seen by SetRefreshChild " .. tostring(Q.ogSeenN or 0)
          .. (g and Q.og[g] and (" (this one: count " .. tostring(Q.og[g].n) .. ", refresh " .. tostring(Q.og[g].refresh ~= nil) .. ")") or ""))
      end
    end
    if Q.ogGrid then
      if O and O.gridOn == nil and (Q.M or 0) == 0 then O.gridPending = nil end
      if Q.equipDirty then Q.equipDirty = nil end
      if Q.ms % 2000 == 0 and Q.ms - (Q.appliedAt or 0) <= 20000 then pcall(ogReapply) end
      pcall(updateInfo, c)
      return
    end
    -- 1+2. v3 (11-29 14:40 test: the grid caught through SetGridDataSource had a list of 1 row with no image = another
    -- grid on the page, e.g. a one-tab bar). Now every candidate is tried and logged: first the grid ABOVE the drawn
    -- operator tiles (ButtonOperatorSelect elements built on this page), then every grid BO7 set a list on under the page,
    -- then a child walk; each with every data source it offers and controllers 0-3. The first one with >= 2 rows and a real
    -- first image wins. Diagnostics (tiles' own rows, all candidates) go to the log once at 2 s and again at 8 s.
    if not Q.B then
      if O and not O.gridOn then O.gridPending = true end
      -- v4: one search a second on the page's own clock (v3 compared Q.hostMs to 2000 / 8000 on a clock that never hit
      -- them, so no diagnostics printed); full diagnostics on the 2nd and 8th search
      if Q.hostMs >= 1000 and Q.hostMs % 1000 == 0 then
        Q.searchN = (Q.searchN or 0) + 1
        local verbose = (Q.searchN == 2 or Q.searchN == 8)
        if verbose then
          log("search " .. Q.searchN .. ": operator tiles built so far " .. tostring(Q.tileN or 0) .. ", UIGrid2.new so far " .. tostring(Q.gridNewN or 0) .. ", grids given a list so far "
            .. tostring((function() local k = 0 for _ in pairs(Q.seenGrids) do k = k + 1 end return k end)()))
          pcall(dumpTree, Q.host, c)
        end
        local found, serr = pcall(function()
          local cands, seenC = {}, {}
          local function addC(g, how)
            if g ~= nil and not seenC[g] then seenC[g] = true; cands[#cands + 1] = { g = g, how = how } end
          end
          -- a: the grid above the tiles
          local nt = 0
          for tile, _ in pairs(Q.tiles) do
            if isUnder(tile, Q.host) then
              nt = nt + 1
              local cur = tile
              for d = 1, 14 do
                cur = parentOf(cur)
                if cur == nil or cur == Q.host then break end
                if Q.seenGrids[cur] ~= nil or field(cur, "_isGrid2") == true or type(field(cur, "SetGridDataSource")) == "function" then
                  addC(cur, "above the tiles (" .. d .. " up)")
                  break
                end
              end
              if verbose and nt <= 3 then
                local okr, row = call(tile, "GetDataSource")
                local it = okr and part(row, H_.item)
                log("tile " .. nt .. ": row " .. tostring(row) .. " name='" .. tostring(value(part(part(it, H_.generic), H_.display_name), c))
                  .. "' image=" .. tostring(value(part(part(it, H_.generic), H_.image), c)) .. " (ctl " .. c .. "), image ctl0="
                  .. tostring(value(part(part(it, H_.generic), H_.image), 0)))
              end
            end
          end
          if verbose then log("drawn operator tiles on this page: " .. nt) end
          -- b: grids BO7 set a list on, under this page
          for g, _ in pairs(Q.seenGrids) do if isUnder(g, Q.host) then addC(g, "SetGridDataSource call") end end
          for g, _ in pairs(Q.gridNew) do if isUnder(g, Q.host) then addC(g, "UIGrid2.new") end end
          -- c: child walk
          local wg, whow = findGrid(Q.host)
          if wg then addC(wg, whow) end
          for ci, cand in ipairs(cands) do
            local g = cand.g
            local idk = KH("8b72e07b55c3ac0")
            local gid = (idk and field(g, idk)) or field(g, "id")
            local opts = {}
            local sds = Q.seenGrids[g]
            if sds ~= nil and not Q.ours[sds] then opts[#opts + 1] = { sds, "its SetGridDataSource list" } end
            local gn = Q.gridNew[g]
            if gn and gn.ds ~= nil and not Q.ours[gn.ds] then opts[#opts + 1] = { gn.ds, "its UIGrid2.new options datasource" } end
            for _, k in ipairs({ "_dataSource", "_gridDataSource", "dataSource", "_datasource" }) do
              local v = field(g, k)
              if v ~= nil and not Q.ours[v] then opts[#opts + 1] = { v, "grid." .. k } end
            end
            local okg, v = call(g, "GetGridDataSource")
            if okg and v ~= nil and not Q.ours[v] then opts[#opts + 1] = { v, "GetGridDataSource()" } end
            okg, v = call(g, "GetDataSource")
            if okg and v ~= nil and not Q.ours[v] then opts[#opts + 1] = { v, "GetDataSource()" } end
            for _, o in ipairs(opts) do
              for _, cc in ipairs({ c, 0, 1, 2, 3 }) do
                local B, why = readBase(o[1], cc, cand.how:sub(1, 5) == "above")
                if verbose then
                  log("candidate " .. ci .. " grid " .. tostring(g) .. " id " .. tostring(gid) .. " (" .. cand.how .. "), " .. o[2]
                    .. " ctl " .. cc .. ": " .. (B and (B.n .. " rows, image " .. tostring(B.native)) or tostring(why)))
                end
                if B then
                  Q.grid, Q.B, Q.ctl = g, B, cc
                  hookInstance(g)
                  log("BO7 operator list: grid " .. tostring(g) .. " id " .. tostring(gid) .. " (" .. cand.how .. "), " .. o[2]
                    .. ", controller " .. cc .. ": " .. B.n .. " rows, " .. B.first .. "-based, image value " .. type(B.native)
                    .. " '" .. tostring(B.native) .. "' (" .. tostring(Q.imgKind) .. "), bundle " .. tostring(B.tplBundle ~= nil)
                    .. ", grid children " .. tostring(gridChildren(g)))
                  return
                end
              end
            end
            if verbose and #opts == 0 then log("candidate " .. ci .. " grid " .. tostring(g) .. " id " .. tostring(gid) .. " (" .. cand.how .. "): no data source readable") end
          end
          if verbose and #cands == 0 then log("no grid candidates on the page yet") end
        end)
        if not found then log("grid search error: " .. tostring(serr)) end
        if Q.B then
          local B, cc = Q.B, Q.ctl
          if not Q.dumped then
            Q.dumped = true
            for i = B.first, B.first + B.n - 1 do
              local row = dsRow(B.ds, i, cc)
              log("stock row " .. i .. ": name='" .. tostring(value(part(part(part(row, H_.item), H_.generic), H_.display_name), cc))
                .. "' image=" .. tostring(value(rowImage(row), cc)))
            end
          end
          if (tabList()[Q.tab or 1] or {}).sec ~= 0 then pcall(apply, Q.newBaseAt and "BO7 list changed" or "page open") end
          Q.newBaseAt = nil
          pcall(paintTabs)
        elseif Q.hostMs >= 20000 then
          log("no BO7 operator list with rows found in 20 s (see the candidate lines) - BLACKWING HEROES button comes back")
          Q.gaveUp = true
          if O then O.gridPending = nil; O.gridOn = nil end
        end
      end
      return
    end
    if O and O.gridOn == nil then O.gridPending = nil end
    if Q.checkKidsAt and Q.ms >= Q.checkKidsAt then
      Q.checkKidsAt = nil
      log("1 s after the list change: grid children " .. tostring(gridChildren(Q.grid)) .. ", grid list count "
        .. tostring(dsCount(Q.applied or Q.B.ds, c)))
    end
    if Q.equipDirty then Q.equipDirty = nil; pcall(writeEquipped, c) end
    -- pictures load late: put the portraits back every 2 s for the first 20 s after a list change
    if Q.ms % 2000 == 0 and Q.ms - (Q.appliedAt or 0) <= 20000 then pcall(writeImages, c) end
    pcall(updateInfo, c)
  end

  -- ===== keys: Z / C, LT / RT switch era while the page is up =====
  local function hookInput()
    if Q.inHooked then return end
    local api = field(LUI, "UIRoot")
    local orig = field(api, "QueueInput")
    if type(orig) ~= "function" then return end
    -- names come as text ("alt1" / "button_alt1", "r" / "key_r"); a hashed name is turned back into its text
    local GUARD = { alt1 = true, alt2 = true, x = true, y = true, square = true, triangle = true, rs = true, ls = true,
      right_stick = true, left_stick = true, rightstick = true, leftstick = true, start = true }
    local GKEY = { f = true, r = true, g = true, t = true, v = true, space = true, mouse3 = true, ["5"] = true } -- v8: 5 = favourite
    local byHex = nil
    local function plain(v, prefix)
      local hx = v ~= nil and type(v) ~= "string" and hexOf(v) or nil
      if hx then
        if not byHex then
          byHex = {}
          for _, n in ipairs({ "f", "r", "g", "t", "v", "z", "c", "space", "mouse3", "5", "f6", "escape", "alt1", "alt2", "x", "y", "rs", "ls",
            "start", "lefttrigger", "righttrigger", "ltrig", "rtrig", "secondary" }) do
            for _, p in ipairs({ "", "key_", "button_" }) do
              local ok, h = pcall(hashName, p .. n)
              local hh = ok and h ~= nil and hexOf(h)
              if hh then byHex[hh] = n end
            end
          end
        end
        return byHex[hx] or hx
      end
      return (tostring(v or ""):lower():gsub("^" .. prefix, ""))
    end
    local function onKey(down, button, k)
      local kn, bn = plain(k, "key_"), plain(button, "button_")
      local O = OPS()
      local id = kn .. "/" .. bn
      if down ~= true then Q.held[id] = nil end
      if down == true and Q.route and (kn == "escape" or bn == "secondary") then Q.route = nil end -- the player went on
      if not (Q.ui and Q.host) then return false end
      if kn == "f6" and gridUp() and not overlayUp() then
        if down == true then goHeroes("F6") end
        return true
      end
      local dir = nil
      if kn == "z" or bn == "lefttrigger" or bn == "ltrig" then dir = -1
      elseif kn == "c" or bn == "righttrigger" or bn == "rtrig" then dir = 1 end
      if dir and not (O and O.open) then
        if down == true then selectTab((Q.tab or 1) + dir, false) end
        return true
      end
      local act = ((kn == "r" or bn == "alt1") and "equip") or (kn == "space" and "looks") or nil
      if not (act or GUARD[bn] or GKEY[kn]) or not Q.ogGrid or overlayUp() or covered() then return false end
      local e = ogFocused()
      if not e then
        if act == "equip" and down == true then watchEquip() end -- BO7's own tile: BO7 gets the key
        return false
      end
      if down == true then
        local fresh = not Q.held[id] or Q.ms - Q.held[id] > 2000 -- a held key repeats: one act per press
        Q.held[id] = Q.ms
        if not act then once("guard" .. bn .. kn, "BO7's own " .. (bn ~= "" and bn or kn) .. " action blocked on our hero tile (favorite)")
        elseif fresh then
          once("act" .. act .. kn .. bn, act .. " on a hero tile with key '" .. kn .. "' button '" .. bn .. "'")
          keyAct(act, e)
        end
      end
      return true
    end
    local wrap = function(...)
      local _, c, _, down, button, _, _, _, _, _, k = ...
      if Q.alive and (tonumber(c) or 0) == 0 then
        if down == true then Q.pressAt = clock() end
        local ok, mine = pcall(onKey, down, button, k)
        if ok and mine then return true end
        if not ok then once("key:" .. tostring(mine), "key error: " .. tostring(mine)) end
      end
      return orig(...)
    end
    pcall(function() api.QueueInput = wrap end)
    if field(api, "QueueInput") ~= wrap and type(hashName) == "function" then pcall(function() api[hashName("QueueInput")] = wrap end) end
    -- mouse: only the time of the last press (for BO7's customize menu, see hookEquip); every call goes on unchanged
    local origM = field(api, "QueueMouseInput")
    if type(origM) == "function" then
      local wm = function(...)
        if Q.alive then
          for i = 2, select("#", ...) do if (select(i, ...)) == true then Q.pressAt = clock(); break end end
        end
        return origM(...)
      end
      pcall(function() api.QueueMouseInput = wm end)
      if field(api, "QueueMouseInput") ~= wm and type(hashName) == "function" then pcall(function() api[hashName("QueueMouseInput")] = wm end) end
    end
    Q.inHooked = true
  end

  local function startTimer()
    if not Q.alive then return end
    if Q.timer then
      if attached(Q.timer) then return end
      pcall(function() Q.timer:closeTree() end)
      Q.timer = nil
    end
    local scr = getScreen()
    if not scr then return end
    pcall(function()
      local t = LUI.UIElement.new()
      pcall(function() t:SetHandleMouse(false) end)
      scr:addElement(t)
      Q.timer = t
      local function loop()
        if not Q.alive or Q.timer ~= t then return end
        local ok, e = pcall(tick)
        if not ok then once("tickerr:" .. tostring(e), "tick error: " .. tostring(e)) end
        local okw, anim = pcall(function() return t:Wait(250) end)
        if okw and anim then anim.onComplete = loop else Q.timer = nil end
      end
      loop()
    end)
  end

  Q.drop = function()
    pcall(closePage, "reload")
    Q.route = nil
    local O = rawget(G, "BLACKWING_OPERATORS")
    if type(O) == "table" and Q.openW and O.openMenu == Q.openW then O.openMenu = Q.openF end
    if Q.timer then pcall(function() Q.timer:closeTree() end); Q.timer = nil end
  end
  Q.selectTab = selectTab

  local K = rawget(G, "KRONOS")
  if type(K) == "table" and type(K.onRequire) == "function" then
    K.onRequire(function() if Q.alive then pcall(hookAll); pcall(hookBuilder); pcall(hookInput); pcall(startTimer) end end)
  end
  pcall(hookBuilder); pcall(ogHookAll); pcall(hookInput); pcall(startTimer)
  local gs = heroGroups()
  local parts, total = {}, 0
  for s, nm in ipairs(sectionNames()) do parts[#parts + 1] = nm .. " " .. #(gs[s] or {}); total = total + #(gs[s] or {}) end
  log("loaded - hero tiles in BO7's operator grid, " .. total .. " heroes by BO3 era: " .. table.concat(parts, ", "))
end
'''
