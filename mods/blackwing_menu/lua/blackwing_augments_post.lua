-- Blackwing Station: our perks, ammo mods and field upgrades as REAL ROWS in BO7's own Zombies AUGMENTS lists
-- (owner 11-29: "i want are menu input with bo7 tabs that in the game already", "I don't wanna press F6, I wanna scroll
-- what's there already"). Tabs PERK-A-COLAS / AMMO MODS / FIELD UPGRADES, EQUIP and RESEARCH views.
--
-- How BO7 builds those lists (read from BO7's own UI bytecode, E:\zm_bo7\ui\bo7\rawfiles; names = FNV-1a 64 lower):
--  * ZMAugmentListMenu (luafile_23f121b5c8fd8dab, #xf0a4f777f9ca50cc) and ZMAugmentResearchMenu (luafile_48329a76c91590ca,
--    #xeac9bd119eaba8cd) both make a UIGrid2 (element #xd22af17c2fb96699) with
--      datasource = _DataSources.zm.frontend.augment_list.equipment_items._array, childtype = AugmentListItemSlot.
--  * ZMAUGMENT (luafile_21d788a9821adfa) fills that list: ZMAUGMENT[#x236a81b14f8791e4](controller, ...) reads the current
--    type (augment_list.current_equipment_type: perk 0 / ammo_mod 1 / field_upgrade 2), gets BO7's items (ZMPERK / WEAPON /
--    SUPER) and writes rows equipment_items[i].{name, description, icon, image, ref, loot_id, is_unlocked, command, ...}
--    and equipment_items.count. The tab bar (SetTabs in ZMAugmentListMenu: Perk-A-Colas | Ammo Mods | Field Upgrades)
--    calls ZMAUGMENT[#x515aa053261d6809](c, type), which calls that fill again.
--  * A row (AugmentListItemSlot) shows row.name, row.researchpercent ("100%"), the augment dots; pressing it runs
--    row.command (a LUI.Command, as the OPERATORS tiles, see blackwing_operators_grid_post.lua). The right panel
--    (AugmentListItemDetail) shows the focused row's name / description / icon.
-- So: ZMAUGMENT's fill is wrapped once; after BO7 wrote its own rows we append OUR rows after them (BO7's rows are never
-- touched, BO7's perks / augments / field upgrades keep working) and raise the count. Our row's command does our action:
--   PERK-A-COLAS  (215 Blackwing perks, BLACKWING_ALL_PERKS): lobby = start-of-match loadout level 1..6 (press again to
--                 raise, after 6 = off), dvar bw_aug_perks "idx:lv,..." given free at spawn by zm_blackwing_perks.gsc;
--                 in a match = buy the next level (bw_perk_cmd buy|idx, the F7 PERKS path).
--   AMMO MODS     (10, BO3 port): dvar bw_am_pick 1..10 (press the equipped one again = off). zm_blackwing_fieldup.gsc.
--   FIELD UPGRADES (18, BO3 port): dvar bw_fu_pick 1..18. Fired by BO7's own field-upgrade use / bw_fu_use (see that GSC).
-- When BO7's list cannot hold all of ours, the last two of our rows are "< PREV PAGE" / "NEXT PAGE >" rows (still rows).
-- Our refs are "bwaug_*" and our loot ids 99071000+; ZMAUGMENT's augment-slot fill (#xb0cb2030105b43ff) and customization
-- lookup (#x9d4e390d3af2a061) are wrapped once to skip them (no BO7 augments exist for our items).
-- dvars: bw_aug_rows 0 = off, bw_aug_rebind 0 = no grid refresh after writing, bw_aug_debug 1 = dump BO7's first row.
-- Locals only; BLACKWING_AUGMENTS is this file's own shared table (reload guard).
do
  local G = _G
  local old = rawget(G, "BLACKWING_AUGMENTS")
  if type(old) == "table" then old.alive = false; if old.drop then pcall(old.drop) end end
  local A = { alive = true, ms = 0, seen = {}, seenN = 0, page = { 1, 1, 1 }, wrapped = setmetatable({}, { __mode = "k" }),
    hosts = setmetatable({}, { __mode = "k" }), seq = 0 }
  rawset(G, "BLACKWING_AUGMENTS", A)
  -- 12:15 log "dvar write check bw_aug_perks: wrote '24:1' read 'nil'": Lua cannot CREATE a dvar. Our values live in
  -- this memory table (kept across reloads of this file: BLACKWING_AUGMENTS_MEM) and are pushed into the dvars once
  -- they exist: zm_blackwing_aug_store.gsc creates them at match start (and refills them from its Kronos store file
  -- kronoslackwing_augments\loadout.json, so the picks also survive a restart); the timer below then writes our
  -- values into them in the match (and in the lobby after the first match, when the dvars exist).
  A.mem = rawget(G, "BLACKWING_AUGMENTS_MEM")
  if type(A.mem) ~= "table" then A.mem = {}; rawset(G, "BLACKWING_AUGMENTS_MEM", A.mem) end
  local PUSH_KEYS = { "bw_aug_perks", "bw_aug_bo7", "bw_aug_fx", "bw_aug_eq_p", "bw_aug_eq_a", "bw_aug_eq_f",
    "bw_am_pick", "bw_fu_pick", "bw_am_aug", "bw_am_fx", "bw_fu_aug", "bw_fu_fx" }

  local CL = rawget(G, "CLUA")
  local hashName = rawget(G, "xhash") or rawget(G, "PushXHash") or (type(CL) == "table" and CL.PushXHash)
  local hashDvar = rawget(G, "xhashdvar") or rawget(G, "PushXHashDvar") or (type(CL) == "table" and CL.PushXHashDvar)
  local hashAsset = rawget(G, "xhashasset") or (type(CL) == "table" and CL.PushXHashAsset)
  local unpackT = rawget(G, "unpack") or table.unpack

  local function log(s)
    local K = rawget(G, "KRONOS")
    if type(K) == "table" and type(K.log) == "function" then pcall(K.log, "blackwing augments: " .. tostring(s)) end
  end
  local function once(key, s)
    if A.seen[key] or A.seenN > 600 then return end
    A.seen[key] = true; A.seenN = A.seenN + 1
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

  -- FNV-1a 64 of the lowercase names (checked against BO7's bytecode constants)
  local H_ = {
    zm = "08f73707b5922e00", frontend = "f71428806887f67d", augment_list = "245fe50101913181",
    equipment_items = "8b8108ecc36be35c", array = "3eb72f3d9e8ec417", count = "b1e5e28e4479a274",
    cur_type = "20d2f5bcd520f15a", focused = "d5fe8eb2e4108e89", index = "83cf8e8f9081468b",
    major = "9ffbb43d0bae02ea", minor = "c8b207e47ab22e6", bonus = "665e983390bedb2", is_empty = "53fe3500ca90ab53",
    name = "c4bcadba8e631b86", displayname = "455f116bf695c8f6", description = "0cc44970c8397929",
    icon = "dbff4cc56c2092f0", image = "2ab612888528489a", hudicon = "6c2af16c46114bd3",
    ref = "89e9c01960f4c582", loot_id = "dab83a8cc61e6325", lootid = "8028887f70bf5eba",
    is_unlocked = "5e09c11abaef610b", lock = "ce14f5ad70f6ece2", is_locked = "44b612ba739b38f0",
    equipped = "635f3a3e30c35450", is_equipped = "200b683c98b9b2a3", is_new = "62dfa8c003416ac8",
    command = "66655dca2c3e8a12", researchpercent = "a05e05f3a75ffb15", research_done = "a74bbb7d2f7ae8f5",
    research_active = "52bffff582210ec", research_total = "8c215085cf1a31ff",
    equipment_type = "f8e9bcb276da4950", t_perk = "dfc4700dd7103cfd", t_ammo = "cf352102512cc494", t_field = "3fd3555ae0c9b5c4",
    grid = "d22af17c2fb96699", setgrid = "a2e75a327dce993a",
    -- ZMAUGMENT functions
    z_fill_list = "236a81b14f8791e4", z_cur_type = "93128cf791aa31b5", z_fill_aug = "b0cb2030105b43ff", z_custom = "9d4e390d3af2a061",
    -- menus
    m_list = "f0a4f777f9ca50cc", m_research = "eac9bd119eaba8cd", m_landing = "71159a6814a9ba25",
    -- 3D bottle model refs on a row
    model = "9de543933e6e703a", model_select = "68753451b32877ef", model_research = "477b83a54f389536",
    -- research tree / augment picker
    augment_select = "4c6b47851c61594d", tree = "dc3869b7df05af9a", list_major = "933808a8de957383", list_minor = "3f937278aa507b87",
    item = "2841a0c596d6f426", type = "a79439ef7bfa9c2d", k_major = "d52e23a5083356c2", k_minor = "81a1af62b7d5740e",
    f13d8 = "13d8bd2b211db6cc", f3cec = "3cece79b585cc6fc", research_progress = "9c2b9299f979b7a2", progress = "f9909144862249c6",
    progress1 = "32f0ce6fec43aeb5", progress4 = "32f0c96fec43a636", progress7 = "32f0c86fec43a483",
    z_research = "bd666394faa4374c", z_equip = "348b7ddbf9e80091", localize = "aed84c33ec5f01ea",
  }
  local HOST_MENUS = { [H_.m_list] = "ZMAugmentListMenu", [H_.m_research] = "ZMAugmentResearchMenu" }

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
    -- 11-29: owner's test pressed a perk twice and read "Lv.1" both times - the new dvar did not read back, so the
    -- value we last wrote is also kept in memory (A.mem) and used when the dvar reads empty
    local m = A.mem and A.mem[name]
    if m ~= nil and m ~= "" then return m end
    return def
  end
  -- the dvar itself only (nil = it does not exist yet / empty)
  local function rawDvar(name)
    local f = field(rawget(G, "Dvar"), "GetDvarString") or field(rawget(G, "Dvar"), "0x254084d7ca2317bb")
    if type(f) ~= "function" then return nil end
    local ok, v = pcall(f, dvarKey(name))
    if ok and v ~= nil then return tostring(v) end
    return nil
  end
  local function setDvar(name, val)
    local s = tostring(val)
    A.mem[name] = s
    local f = field(rawget(G, "Dvar"), "SetDvarString")
    if type(f) == "function" then pcall(f, dvarKey(name), s) end
    local exec = field(rawget(G, "Engine"), "ExecNow") or field(rawget(G, "Engine"), "0xeb81a5136c5503e4")
    if type(exec) == "function" then pcall(exec, "set " .. name .. " \"" .. s .. "\"", 0) end
    if not (A.checked and A.checked[name]) and s ~= "" then
      A.checked = A.checked or {}
      A.checked[name] = true
      local g = field(rawget(G, "Dvar"), "GetDvarString") or field(rawget(G, "Dvar"), "0x254084d7ca2317bb")
      local okR, back = false, nil
      if type(g) == "function" then okR, back = pcall(g, dvarKey(name)) end
      if A.seenN < 600 then
        A.seenN = A.seenN + 1
        local K = rawget(G, "KRONOS")
        if type(K) == "table" and type(K.log) == "function" then
          pcall(K.log, "blackwing augments: dvar write check " .. name .. ": wrote '" .. s .. "' read '" .. tostring(okR and back) .. "'")
        end
      end
    end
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

  -- ===== our items =====
  local KIND_PERK, KIND_AMMO, KIND_FIELD = 1, 2, 3
  local KIND_NAME = { "PERK-A-COLAS", "AMMO MODS", "FIELD UPGRADES" }
  local LOOT_BASE = 99071000

  local AMMO = {
    -- ===== BEGIN GENERATED by blackwing_bo7_prototype\tools\items_gen.py from data\perks\items_ammo.json (Augments Maker) =====
    { n = 1, name = "Final Nail", img = "bw_holo_seal", desc = "A hit that leaves a zombie under 15% health kills it (not bosses)" },
    { n = 2, name = "Rockfall Rounds", img = "bw_holo_exogorth", desc = "+6% damage for every other zombie within 200 of the one hit, up to +60%" },
    { n = 3, name = "Rune Brand", img = "bw_holo_idol", desc = "20% chance a hit brands the zombie for 5 s: it takes +20% damage from everyone" },
    { n = 4, name = "Rot Rounds", img = "bw_holo_spoiled_cider", desc = "A hit zombie rots for 4 s: knife hits on it do triple damage" },
    { n = 5, name = "Riot Rounds", img = "bw_holo_blockade", desc = "+50% damage up close, falling to nothing at long range" },
    { n = 6, name = "Opening Hand", img = "bw_holo_charm", desc = "Your first hit on each zombie does double damage" },
    { n = 7, name = "Light Mend", img = "bw_holo_candle", desc = "Hits can heal you and nearby squadmates (short cooldown)" },
    { n = 8, name = "Shadow Rift", img = "bw_holo_malachor", desc = "Hits can open a rift that pulls in and hurts nearby zombies" },
    { n = 9, name = "Shatter Charge", img = "bw_holo_fracture", desc = "15% a hit: a blast that hurts every zombie around the target; bosses and elites take double" },
    { n = 10, name = "Bacta Rounds", img = "bw_holo_dagobah", desc = "20% a hit: 20 health back for you, 10 for squadmates near you" },
    -- ===== END GENERATED items_gen.py =====
  }
  local FIELD = {
    -- ===== BEGIN GENERATED by blackwing_bo7_prototype\tools\items_gen.py from data\perks\items_field.json (Augments Maker) =====
    { n = 1, name = "Energy Mine", img = "bw_holo_detonator", cd = 45, desc = "A mine at your feet that blows up when a zombie comes near" },
    { n = 2, name = "Healing Aura", img = "bw_holo_lantern", cd = 60, desc = "Heals you and the survivors near you and revives downed ones close by" },
    { n = 3, name = "Frenzied Guard", img = "bw_holo_mask", cd = 75, desc = "Zombies go for you; you take half damage and kills refill your armor" },
    { n = 4, name = "Aether Shroud", img = "bw_holo_ysalamiri", cd = 60, desc = "Zombies ignore you for a few seconds" },
    { n = 5, name = "Shock Pulse", img = "bw_holo_bolt", cd = 60, desc = "An electric pulse that stuns and hurts the zombies around you" },
    { n = 6, name = "Lockdown Field", img = "bw_holo_carbonite", cd = 75, desc = "A field that holds the zombies inside it in place" },
    { n = 7, name = "Scarecrow", img = "bw_holo_hungry_crows", cd = 90, desc = "Planted at your feet: zombies go for it for 12 s, then it bursts" },
    { n = 8, name = "Sun Disc", img = "bw_holo_crown", cd = 90, desc = "A glow circles you for 12 s, cutting the zombies it touches" },
    { n = 9, name = "Wolf Howl", img = "bw_holo_rancor", cd = 100, desc = "A spirit runs from zombie to zombie biting them: 6 bites in 10 s" },
    { n = 10, name = "Valkyrie Drone", img = "bw_holo_probe_droid", cd = 110, desc = "A drone hovers over you for 20 s, shooting the nearest zombie" },
    { n = 11, name = "Spring Pad", img = "bw_holo_power_cell", cd = 90, desc = "A pad at your feet for 30 s: players are flung forward, zombies knocked down" },
    { n = 12, name = "Bank Heist", img = "bw_holo_hutt_debt", cd = 120, desc = "For 20 s your kills pay triple points" },
    { n = 13, name = "Thorn Patch", img = "bw_holo_fallow_field", cd = 75, desc = "Thorns at your feet slow and cut zombies for 12 s" },
    { n = 14, name = "Tesla Storm", img = "bw_holo_shard", cd = 90, desc = "15 s of wires to nearby survivors that shock and hold zombies" },
    { n = 15, name = "Smart Mine", img = "bw_holo_mouse_droid", cd = 60, desc = "A mine that waits for a group, then blows 3 times" },
    { n = 16, name = "Brawler Aura", img = "bw_holo_vader_grip", cd = 90, desc = "12 s: a shove, 30% less damage, attackers hurt back, kills repair armor" },
    { n = 17, name = "Dark Flare", img = "bw_holo_sith_eternal", cd = 90, desc = "A piercing shadow beam forward for 6 s" },
    { n = 18, name = "Frost Blast", img = "bw_holo_frostbite", cd = 75, desc = "A blizzard burst and a freezing dome that holds zombies" },
    -- ===== END GENERATED items_gen.py =====
  }
  A.AMMO, A.FIELD = AMMO, FIELD

  local function allPerks()
    local list = rawget(G, "BLACKWING_ALL_PERKS")
    if type(list) == "table" then return list end
    return {}
  end

  -- start-of-match loadout levels: dvar bw_aug_perks "idx:lv,idx:lv"
  local function readLoadout()
    local t = {}
    for idx, lv in tostring(getDvar("bw_aug_perks", "")):gmatch("(%d+):(%d+)") do
      local i, l = tonumber(idx), tonumber(lv)
      if i and l and l >= 1 then t[i] = math.min(6, l) end
    end
    return t
  end
  local function writeLoadout(t)
    local keys = {}
    for i in pairs(t) do keys[#keys + 1] = i end
    table.sort(keys)
    local out = {}
    for _, i in ipairs(keys) do if (t[i] or 0) >= 1 then out[#out + 1] = tostring(i) .. ":" .. tostring(t[i]) end end
    setDvar("bw_aug_perks", table.concat(out, ","))
  end
  -- live levels from the match (bw_plv0..4, 53 digits each, as blackwing_menu_post.lua getPerkLevel)
  local function liveLevel(idx)
    local chunk = math.floor(idx / 53)
    local off = (idx % 53) + 1
    local s = getDvar("bw_plv" .. tostring(chunk), "")
    if #s >= off then return tonumber(s:sub(off, off)) or 0 end
    return 0
  end

  local function perkCmd(cmd)
    A.seq = A.seq + 1
    local req = cmd .. "|aug" .. tostring(A.seq) .. "_" .. tostring(A.ms)
    setDvar("bw_perk_cmd", req)
    log("perk cmd " .. req)
  end

  -- ===== research trees (9 slots) + equipped augments =====
  -- Data: BLACKWING_RESEARCH (blackwing_research_data_post.lua, made by blackwing_bo7_prototype\tools\research_to_lua.py
  -- from data\research\*.json): { perk = {[id|normname] = item}, ammo = {...}, field = {...}, icons = {["perk:<id>"] = image} },
  -- item = { id, name, copy_of, icon, slots = { {slot, kind = "major"|"minor", name, effect, icon, gsc, value}, ... } }.
  -- Missing data -> a built-in tree (majors on slots 1/4/7, 6 minors), so a tree is never empty.
  local AUG_BASE = 99100000
  local KIND_OFF = { 0, 3000, 4000 }
  local KIND_KEY = { "perk", "ammo", "field" }
  local KIND_LETTER = { "p", "a", "f" }
  local function norm(s)
    s = string.lower(tostring(s or ""))
    s = s:gsub("'s", "s"):gsub("^specialty_", ""):gsub("^super_", ""):gsub("^ammomod_", ""):gsub("^ammo_mod_", "")
    s = s:gsub("[^%w]", "")
    for _, suf in ipairs({ "cola", "nog", "soda", "daiquiri", "rounds", "round" }) do
      if #s > #suf + 2 and s:sub(-#suf) == suf then s = s:sub(1, -#suf - 1) end
    end
    return s
  end
  A.norm = norm
  local function research() local R = rawget(G, "BLACKWING_RESEARCH"); if type(R) == "table" then return R end return nil end
  local function dataFor(kind, id, name)
    local R = research()
    local t = R and R[KIND_KEY[kind]]
    if type(t) ~= "table" then return nil end
    return t[id] or t[norm(id)] or t[norm(name)]
  end
  local function iconFor(kind, id, name, def)
    local R = research()
    local ic = R and type(R.icons) == "table" and (R.icons[KIND_KEY[kind] .. ":" .. tostring(id)] or R.icons[KIND_KEY[kind] .. ":" .. norm(name)])
    if type(ic) == "string" and ic ~= "" then return ic end
    local d = dataFor(kind, id, name)
    if d and type(d.icon) == "string" and d.icon ~= "" then return d.icon end
    return def
  end

  local FALLBACK = {
    [KIND_PERK] = {
      major = { { "Overcharge", "+50% to this perk's effect", "perk_boost", 50 }, { "Bounty", "+15 points a kill", "points_per_kill", 15 },
        { "Bulwark", "+40 max health", "max_health", 40 } },
      minor = { { "Potency", "+20% to this perk's effect", "perk_boost", 20 }, { "Tip Jar", "+5 points a kill", "points_per_kill", 5 },
        { "Vigor", "+10 max health", "max_health", 10 }, { "Quick Step", "+2% move speed", "move_speed", 2 },
        { "Keen Edge", "+3% damage", "damage", 3 }, { "Mending", "+1 health regen", "regen", 1 } } },
    [KIND_AMMO] = {
      major = { { "Overload", "+30% ammo mod damage", "damage", 30 }, { "Wide Burst", "+40% ammo mod radius", "radius", 40 },
        { "Rapid Cycle", "-30% ammo mod cooldown", "cooldown", 30 } },
      minor = { { "Hair Trigger", "+15% proc chance", "chance", 15 }, { "Hot Load", "+10% ammo mod damage", "damage", 10 },
        { "Spread", "+15% radius", "radius", 15 }, { "Quick Reset", "-10% cooldown", "cooldown", 10 },
        { "Field Medic", "+20% heals", "heal", 20 }, { "Lucky Shot", "+10% proc chance", "chance", 10 } } },
    [KIND_FIELD] = {
      major = { { "Overclock", "-30% cooldown", "cooldown", 30 }, { "Amplify", "+40% power", "power", 40 },
        { "Extended", "+40% duration", "duration", 40 } },
      minor = { { "Quick Charge", "-10% cooldown", "cooldown", 10 }, { "Boost", "+15% power", "power", 15 },
        { "Linger", "+15% duration", "duration", 15 }, { "Reach", "+20% radius", "radius", 20 },
        { "Tune-Up", "-5% cooldown", "cooldown", 5 }, { "Charge", "+10% power", "power", 10 } } },
  }
  local function treeFor(kind, key, id, name, img)
    local d = dataFor(kind, id, name)
    local tree = {}
    if d and type(d.slots) == "table" and #d.slots >= 1 then
      for i, s in ipairs(d.slots) do
        local k = tonumber(s.slot) or i
        if k >= 1 and k <= 9 then
          tree[k] = { slot = k, kind = (tostring(s.kind):lower() == "major") and "major" or "minor", name = tostring(s.name or ("Augment " .. k)),
            effect = tostring(s.effect or ""), icon = (type(s.icon) == "string" and s.icon ~= "") and s.icon or img,
            gsc = tostring(s.gsc or s.gsc_effect or ""), value = tonumber(s.value) or 0 }
        end
      end
    end
    local fb = FALLBACK[kind]
    local mi, ma = 0, 0
    for k = 1, 9 do
      if not tree[k] then
        local isMajor = (k % 3) == 1
        local src
        if isMajor then ma = ma + 1; src = fb.major[((ma - 1) % #fb.major) + 1] else mi = mi + 1; src = fb.minor[((mi - 1) % #fb.minor) + 1] end
        tree[k] = { slot = k, kind = isMajor and "major" or "minor", name = src[1], effect = src[2], icon = img, gsc = src[3], value = src[4] }
      end
    end
    for k = 1, 9 do
      local s = tree[k]
      s.loot = AUG_BASE + KIND_OFF[kind] + key * 10 + k
      s.ref = "bwaug_x" .. KIND_LETTER[kind] .. "_" .. key .. "_" .. k
    end
    return tree
  end
  local function decodeAug(v)
    local n = tonumber(v)
    if not n or n < AUG_BASE or n >= AUG_BASE + 5000 then return nil end
    local off = n - AUG_BASE
    local kind = (off >= KIND_OFF[3]) and 3 or ((off >= KIND_OFF[2]) and 2 or 1)
    local rem = off - KIND_OFF[kind]
    return kind, math.floor(rem / 10), rem % 10
  end

  -- equipped augments: dvars bw_aug_eq_p / _a / _f = "key:M:m1:m2;..." (slot numbers 1..9, 0 = empty)
  local EQ_DV = { "bw_aug_eq_p", "bw_aug_eq_a", "bw_aug_eq_f" }
  local function readEq(kind)
    local t = {}
    for key, M, m1, m2 in tostring(getDvar(EQ_DV[kind], "")):gmatch("(%d+):(%d+):(%d+):(%d+)") do
      t[tonumber(key)] = { M = tonumber(M) or 0, m1 = tonumber(m1) or 0, m2 = tonumber(m2) or 0 }
    end
    return t
  end
  local function writeEq(kind, t)
    local keys = {}
    for k in pairs(t) do keys[#keys + 1] = k end
    table.sort(keys)
    local out = {}
    for _, k in ipairs(keys) do
      local e = t[k]
      if (e.M or 0) + (e.m1 or 0) + (e.m2 or 0) >= 1 then out[#out + 1] = k .. ":" .. (e.M or 0) .. ":" .. (e.m1 or 0) .. ":" .. (e.m2 or 0) end
    end
    setDvar(EQ_DV[kind], table.concat(out, ";"))
  end

  A.byRef, A.byKey = {}, { {}, {}, {} }
  local function treeOf(kind, key)
    local e = A.byKey[kind][key]
    return e and e.tree
  end

  -- what the GSC reads: bw_aug_fx (perks: "idx,boost%,code:value/code:value;..."), bw_am_aug / bw_fu_aug (summed percents)
  local PERK_CODE = { points_per_kill = 1, max_health = 2, move_speed = 3, damage = 4, regen = 5, ammo_per_kill = 6,
    round_refill = 7, points_every = 8, heal_per_kill = 9, zap = 10, dying_wish = 11, second_wind = 12 }
  local AM_ORDER = { "chance", "damage", "cooldown", "radius", "heal" }
  local FU_ORDER = { "cooldown", "power", "duration", "radius" }
  local function equippedSlots(e)
    local out = {}
    if e then for _, s in ipairs({ e.M, e.m1, e.m2 }) do if (s or 0) >= 1 then out[#out + 1] = s end end end
    return out
  end
  local function pushFx()
    local parts = {}
    for key, e in pairs(readEq(KIND_PERK)) do
      local tree = treeOf(KIND_PERK, key)
      if tree then
        local boost, flats = 0, {}
        for _, sl in ipairs(equippedSlots(e)) do
          local s = tree[sl]
          if s then
            if s.gsc == "perk_boost" then boost = boost + s.value
            elseif PERK_CODE[s.gsc] then flats[#flats + 1] = PERK_CODE[s.gsc] .. ":" .. tostring(math.floor((tonumber(s.value) or 0) + 0.5)) end
          end
        end
        parts[#parts + 1] = key .. "," .. math.floor(boost) .. "," .. table.concat(flats, "/")
      end
    end
    setDvar("bw_aug_fx", table.concat(parts, ";"))
    for _, kind in ipairs({ KIND_AMMO, KIND_FIELD }) do
      local pick = tonumber(getDvar(kind == KIND_AMMO and "bw_am_pick" or "bw_fu_pick", "0")) or 0
      local order = (kind == KIND_AMMO) and AM_ORDER or FU_ORDER
      local sums = {}
      for _, nm in ipairs(order) do sums[nm] = 0 end
      local tree = treeOf(kind, pick)
      local fx = {}
      if tree then
        for _, sl in ipairs(equippedSlots(readEq(kind)[pick])) do
          local s = tree[sl]
          if s and sums[s.gsc] then sums[s.gsc] = sums[s.gsc] + s.value
          elseif s and s.gsc ~= "" and s.gsc ~= "extra_minor_slot" then fx[#fx + 1] = s.gsc .. ":" .. tostring(s.value) end
        end
      end
      local vals = {}
      for _, nm in ipairs(order) do vals[#vals + 1] = tostring(math.floor(sums[nm])) end
      setDvar(kind == KIND_AMMO and "bw_am_aug" or "bw_fu_aug", table.concat(vals, ","))
      -- the item-specific research effects (json gsc_effect names), read by zm_blackwing_fieldup.gsc
      setDvar(kind == KIND_AMMO and "bw_am_fx" or "bw_fu_fx", table.concat(fx, ","))
    end
  end
  A.pushFx = pushFx

  local function eqText(kind, key)
    local tree = treeOf(kind, key)
    local e = readEq(kind)[key]
    if not tree or not e then return "" end
    local s = {}
    if (e.M or 0) >= 1 and tree[e.M] then s[#s + 1] = tree[e.M].name end
    for _, m in ipairs({ e.m1, e.m2 }) do if (m or 0) >= 1 and tree[m] then s[#s + 1] = tree[m].name end end
    if #s == 0 then return "" end
    return "\nAugments: " .. table.concat(s, ", ")
  end
  local function sentence(s)
    s = tostring(s or ""):gsub("^%s+", ""):gsub("%s+$", "")
    if s == "" then return s end
    s = s:sub(1, 1):upper() .. s:sub(2)
    if not s:find("[%.!?]$") then s = s .. "." end
    return s
  end

  -- entries for one kind: { kind, key, id, base, ref, loot, name, desc, img, tree, act = function, on = bool, pct = 0..100 }
  local function entriesFor(kind)
    local out = {}
    local live = not inFrontend()
    local function add(e)
      e.kind = kind
      e.tree = treeFor(kind, e.key, e.id, e.base, e.img)
      local d = dataFor(kind, e.id, e.base)
      e.copy_of = d and d.copy_of or nil
      e.hide = d and (d.hide_ours == true or (d.copy_of ~= nil and d.copy_of ~= false and d.copy_of ~= "")) or false
      out[#out + 1] = e
      A.byRef[e.ref] = e
      A.byKey[kind][e.key] = e
    end
    if kind == KIND_PERK then
      local lo = readLoadout()
      for _, p in ipairs(allPerks()) do
        if type(p) == "table" and p.idx ~= nil then
          local idx = tonumber(p.idx) or 0
          local lv = live and liveLevel(idx) or (lo[idx] or 0)
          local cost = tonumber(p.cost) or 0
          local how
          if live then
            how = (lv >= 6) and "Lv.6 (max)" or ("Lv." .. lv .. " - press: buy Lv." .. (lv + 1) .. " for " .. (lv == 0 and cost or math.floor(cost * 0.5 * (lv + 1))))
          else
            how = (lv >= 1) and ("Starts at Lv." .. lv .. " of 6 - press to " .. (lv >= 6 and "turn off" or ("raise to Lv." .. (lv + 1)))) or "Press to start the match with it (Lv.1, free)"
          end
          add({
            key = idx, id = tostring(p.id), base = tostring(p.name or "?"),
            ref = "bwaug_p_" .. idx, loot = LOOT_BASE + idx,
            img = iconFor(KIND_PERK, tostring(p.id), p.name, p.icon or ("bw_perk_" .. tostring(p.id))),
            name = string.upper(tostring(p.name or "?")) .. (lv >= 1 and ("  LV" .. lv) or ""),
            desc = sentence(p.desc) .. "\n" .. how .. eqText(KIND_PERK, idx),
            on = lv >= 1, pct = math.floor(lv * 100 / 6),
            act = function()
              if not inFrontend() then
                perkCmd("buy|" .. idx)
                return "buying " .. tostring(p.name)
              end
              local t = readLoadout()
              local cur = t[idx] or 0
              t[idx] = (cur >= 6) and 0 or (cur + 1)
              writeLoadout(t)
              return tostring(p.name) .. " loadout Lv." .. tostring(t[idx])
            end,
          })
        end
      end
    else
      local src = (kind == KIND_AMMO) and AMMO or FIELD
      local dv = (kind == KIND_AMMO) and "bw_am_pick" or "bw_fu_pick"
      local pick = tonumber(getDvar(dv, "0")) or 0
      for _, e in ipairs(src) do
        local on = pick == e.n
        local extra = (kind == KIND_FIELD) and ("Cooldown " .. e.cd .. " s") or "Every gun you hold"
        local id = e.name:lower():gsub("[^%w]+", "_")
        add({
          key = e.n, id = id, base = e.name,
          ref = (kind == KIND_AMMO and "bwaug_a_" or "bwaug_f_") .. e.n,
          loot = LOOT_BASE + (kind == KIND_AMMO and 500 or 700) + e.n,
          img = iconFor(kind, id, e.name, e.img),
          name = string.upper(e.name) .. (on and "  [EQUIPPED]" or ""),
          desc = sentence(e.desc) .. "\n" .. extra .. (on and " - equipped, press to unequip" or " - press to equip") .. eqText(kind, e.n),
          on = on, pct = 100,
          act = function()
            local now = tonumber(getDvar(dv, "0")) or 0
            local nv = (now == e.n) and 0 or e.n
            setDvar(dv, tostring(nv))
            pcall(pushFx)
            return e.name .. (nv == 0 and " unequipped" or " equipped")
          end,
        })
      end
    end
    return out
  end

  -- ===== materials (images load late: cache expires after 2 s; rows' pictures re-written every 2 s) =====
  local mats = {}
  local function getMat(name)
    local c = mats[name]
    if c == nil or A.ms - c.at >= 2000 then
      local ok, m = pcall(function() return RegisterMaterial(hashAsset and hashAsset(name) or name) end)
      c = { m = (ok and m) or false, at = A.ms }
      mats[name] = c
    end
    return c.m or nil
  end
  -- 11-29 12:15 owner: our icons show WHITE. Image name: Kronos names Assets\Images files by their path
  -- ("blackwing_augments/bw_aug_perk_x", as its own HUD-editor icons "perks/<set>/<stem>"); dvar bw_aug_icon_prefix
  -- "0" = request the bare file name instead (dvar "1" or empty = keep the path). The value written must be the SAME
  -- kind of hash as BO7's own (xhash: #x<kind digit>...): asset hash, plain hash, material - the one whose kind digit
  -- matches BO7's row value wins. Every distinct request is logged once ("icon <name> -> <kind> ...").
  local function iconName(name)
    name = tostring(name or "")
    -- 13:40: bare file names are the default now (the icons are also in modslackwing_menu\images);
    -- dvar bw_aug_icon_prefix 1 = ask for the "blackwing_augments/<stem>" path name instead
    name = name:gsub("^blackwing_augments/", "")
    if getDvar("bw_aug_icon_prefix", "0") == "1" then name = "blackwing_augments/" .. name end
    return name
  end
  A.iconLog = A.iconLog or {}
  local function imageValue(name, native)
    name = iconName(name)
    local okA, a = pcall(function() return hashAsset and hashAsset(name) end)
    local okH, h = pcall(function() return hashName and hashName(name) end)
    local m = getMat(name)
    local pick
    if type(native) == "string" then
      pick = name
    else
      local cands = { okA and a or nil, okH and h or nil, m, name }
      if native ~= nil then
        for _, c in ipairs(cands) do
          if pick == nil and c ~= nil and type(c) == type(native) and tostring(c):sub(1, 9) == tostring(native):sub(1, 9) then pick = c end
        end
      end
      if pick == nil then for _, c in ipairs(cands) do if pick == nil and c ~= nil then pick = c end end end
    end
    if not A.iconLog[name] and A.seenN < 600 then
      A.iconLog[name] = true
      A.iconN = (A.iconN or 0) + 1
      if A.iconN <= 12 then
        log("icon '" .. name .. "' -> " .. tostring(pick) .. " (" .. type(pick) .. ")  BO7 kind '" .. tostring(native) .. "'  asset "
          .. tostring(okA and a) .. "  hash " .. tostring(okH and h) .. "  material " .. tostring(m))
      end
    end
    return pick or name
  end

  -- ===== "is this one of ours" (refs / loot ids we write) =====
  local function ourRefOf(v, c)
    local t = type(v)
    if t == "string" then return (v:sub(1, 6) == "bwaug_") and v or nil end
    if t == "number" then return nil end
    if t == "table" or t == "userdata" then
      local ok, r = pcall(function() return v.ref end)
      if ok and type(r) == "string" and r:sub(1, 6) == "bwaug_" then return r end
      local rv = value(part(v, H_.ref), c or ctrl())
      if type(rv) == "string" and rv:sub(1, 6) == "bwaug_" then return rv end
    end
    return nil
  end
  local function isOurs(v)
    if type(v) == "number" then return (v >= LOOT_BASE and v < LOOT_BASE + 1000) or decodeAug(v) ~= nil end
    return ourRefOf(v) ~= nil
  end
  local function anyOurs(...)
    for i = 1, select("#", ...) do if isOurs((select(i, ...))) then return true end end
    return false
  end
  -- our row entry from any argument (ref string, row loot id, augment loot id, model node with .ref)
  local function entryOf(...)
    for i = 1, select("#", ...) do
      local v = select(i, ...)
      if type(v) == "number" then
        local k, key = decodeAug(v)
        if k and A.byKey[k][key] then return A.byKey[k][key] end
        if v >= LOOT_BASE and v < LOOT_BASE + 1000 then
          for _, e in pairs(A.byRef) do if e.loot == v then return e end end
        end
      else
        local r = ourRefOf(v)
        if r and A.byRef[r] then return A.byRef[r] end
      end
    end
    return nil
  end

  -- ===== BO7's own perks get our Lv.1-6 too (owner 11-29) =====
  -- dvar bw_aug_bo7 = "specialty_x:lv,..." (lobby pick, Lv.1 = BO7 normal). zm_blackwing_perks.gsc puts it into the
  -- existing BO7-perk level system (self.bw_stock_lv, the same one buying an owned BO7 perk again raises) at spawn.
  -- Pressing a BO7 perk row raises it (after 6 back to 1); BO7's own press action still runs. bw_aug_bo7_levels 0 = off.
  -- Our hidden duplicates (copy_of a BO7 perk) show their loadout level on BO7's row (the higher one).
  local EXTRA_DUPES = { wisp_drone = "specialty_w_mod", stasis_web = "specialty_y_mod", element_roulette = "specialty_elemental_pop" }
  local function readBo7()
    local t = {}
    for ref, lv in tostring(getDvar("bw_aug_bo7", "")):gmatch("([%w_]+):(%d+)") do t[ref] = math.max(1, math.min(6, tonumber(lv) or 1)) end
    return t
  end
  local function writeBo7(t)
    local keys = {}
    for k in pairs(t) do keys[#keys + 1] = k end
    table.sort(keys)
    local out = {}
    for _, k in ipairs(keys) do if (t[k] or 1) >= 2 then out[#out + 1] = k .. ":" .. t[k] end end
    setDvar("bw_aug_bo7", table.concat(out, ","))
  end
  local function dupOf(p)
    local id = tostring(p.id or "")
    if EXTRA_DUPES[id] then return EXTRA_DUPES[id] end
    local d = dataFor(KIND_PERK, id, p.name)
    if d and type(d.copy_of) == "string" and d.copy_of ~= "" then return d.copy_of end
    return nil
  end
  local function bo7Level(ref)
    local lv = readBo7()[ref] or 1
    local lo = readLoadout()
    for _, p in ipairs(allPerks()) do
      if type(p) == "table" and dupOf(p) == ref then lv = math.max(lv, lo[tonumber(p.idx) or -1] or 0) end
    end
    return lv
  end
  A.bo7Level = bo7Level

  -- BO7 rows of the PERK-A-COLAS list: "<name>  LV3"
  local function labelBo7Rows(L, c, names)
    if getDvar("bw_aug_bo7_levels", "1") == "0" then return end
    for i = L.first, L.first + L.base - 1 do
      local row = at(L.items, i)
      local ref = value(part(row, H_.ref), c)
      if type(ref) == "string" and ref:sub(1, 10) == "specialty_" then
        local txt = names[ref]
        if txt then put(part(row, H_.name), c, string.upper(txt) .. "  LV" .. bo7Level(ref)) end
      end
    end
  end

  -- press on a BO7 perk row (AugmentListItemSlot): raise its level, never eats the press
  local pressHooked = setmetatable({}, { __mode = "k" })
  local function hookRowButton(btn)
    if btn == nil or pressHooked[btn] then return end
    pressHooked[btn] = true
    local pk = KH("e7eefe998522ec88")
    if pk == nil then return end
    pcall(function() btn:addEventHandler(pk, function()
      if not A.alive or A.kind ~= KIND_PERK or not inFrontend() or getDvar("bw_aug_bo7_levels", "1") == "0" then return nil end
      pcall(function()
        local ds = btn:GetDataSource()
        local c = A.c or ctrl()
        local ref = value(part(ds, H_.ref), c)
        if type(ref) ~= "string" or ref:sub(1, 10) ~= "specialty_" then return end
        if A.lastBo7 and A.lastBo7.ref == ref and A.ms - A.lastBo7.at < 300 then return end
        A.lastBo7 = { ref = ref, at = A.ms }
        local t = readBo7()
        local cur = t[ref] or 1
        t[ref] = (cur >= 6) and 1 or (cur + 1)
        writeBo7(t)
        A.dirty = KIND_PERK
        log("BO7 perk " .. ref .. " -> Lv." .. t[ref])
      end)
      return nil
    end) end)
  end

  -- ===== the list =====
  local function listNode()
    local DS = rawget(G, "_DataSources")
    return part(part(part(part(DS, H_.zm), H_.frontend), H_.augment_list), H_.equipment_items)
  end
  local function curKind(c)
    local Z = rawget(G, "ZMAUGMENT")
    local v
    local f = part(Z, H_.z_cur_type)
    if type(f) == "function" then
      local ok, r = pcall(f, c)
      if ok then v = r end
    end
    if v == nil then
      local DS = rawget(G, "_DataSources")
      v = value(part(part(part(part(DS, H_.zm), H_.frontend), H_.augment_list), H_.cur_type), c)
    end
    local ET = part(Z, H_.equipment_type)
    local p, am, fu = part(ET, H_.t_perk), part(ET, H_.t_ammo), part(ET, H_.t_field)
    if p == nil then p, am, fu = 0, 1, 2 end
    if v == p then return KIND_PERK, v end
    if v == am then return KIND_AMMO, v end
    if v == fu then return KIND_FIELD, v end
    return nil, v
  end

  local function filled(v)
    if v == nil or v == false or v == "" or v == 0 then return false end
    local s = tostring(v)
    return not (s:find("#x00$") or s:find("0000000000000000", 1, true))
  end

  -- learn the list layout: base count, 0/1-based rows, room, value kinds
  local function probe(c)
    local items = listNode()
    if items == nil then once("nolist", "augment list not found (_DataSources.zm.frontend.augment_list.equipment_items)"); return nil end
    local cnt = part(items, H_.count)
    local n = tonumber(value(cnt, c)) or 0
    local zero = filled(value(part(at(items, 0), H_.name), c)) and not filled(value(part(at(items, n), H_.name), c))
    local first = zero and 0 or 1
    -- our rows from an earlier write still counted (re-write after a press): BO7's part ends at our first row
    for i = first, first + n - 1 do
      if isOurs(value(part(at(items, i), H_.ref), c)) then n = i - first; break end
    end
    local tpl = at(items, first)
    local cap = n
    local i = zero and n or n + 1
    while i < 1500 do
      local row = at(items, i)
      if row == nil or not canSet(part(row, H_.command)) then break end
      cap = cap + 1
      i = i + 1
    end
    local L = { items = items, cnt = cnt, list = part(items, H_.array), base = n, zero = zero, first = first, tpl = tpl, cap = cap,
      nativeIcon = value(part(tpl, H_.icon), c), nativeImage = value(part(tpl, H_.image), c), nativeHud = value(part(tpl, H_.hudicon), c) }
    local key = "probe" .. n .. "/" .. cap
    once(key, "augment list: " .. n .. " BO7 rows (" .. (zero and "0" or "1") .. "-based), room for " .. (cap - n) .. " more, icon '"
      .. tostring(L.nativeIcon) .. "' (" .. type(L.nativeIcon) .. "), image '" .. tostring(L.nativeImage) .. "', ref '"
      .. tostring(value(part(tpl, H_.ref), c)) .. "' (" .. type(value(part(tpl, H_.ref), c)) .. "), loot " .. tostring(value(part(tpl, H_.loot_id), c))
      .. ", SetCount " .. tostring(type(field(L.list, "SetCount")) == "function"))
    if getDvar("bw_aug_debug", "0") == "1" or not A.dumped then
      A.dumped = true
      local names = { "name", "displayname", "description", "icon", "image", "hudicon", "ref", "loot_id", "lootid", "is_unlocked", "lock",
        "is_locked", "equipped", "is_equipped", "is_new", "command", "researchpercent", "research_done", "research_active", "research_total" }
      local s = {}
      for _, nm in ipairs(names) do
        local nd = part(tpl, H_[nm])
        if nd ~= nil then s[#s + 1] = nm .. "=" .. tostring(value(nd, c)) .. (canSet(nd) and "" or "(ro)") end
      end
      log("BO7 first row fields: " .. table.concat(s, "  "))
    end
    return L
  end

  local function cmdFor(e, kind)
    local LC = field(LUI, "Command")
    local mk = LC and field(LC, "new")
    if type(mk) ~= "function" then return nil end
    local ok, cmd = pcall(mk, function()
      if not A.alive then return false end
      local now = A.ms
      if A.lastFire and A.lastFire.ref == e.ref and now - A.lastFire.at < 300 then return true end
      A.lastFire = { ref = e.ref, at = now }
      local okA, msg = pcall(e.act)
      log("row pressed: " .. tostring(e.ref) .. " -> " .. tostring(okA and msg or ("error " .. tostring(msg))))
      A.dirty = kind
      return true
    end, function() return true end)
    if ok then return cmd end
    return nil
  end

  local function setCount(L, c, n)
    local sc = field(L.list, "SetCount")
    if type(sc) == "function" then
      local ok = pcall(sc, L.list, c, n)
      if ok then put(L.cnt, c, n); return true end
    end
    return put(L.cnt, c, n)
  end

  -- copy BO7's first row's value of a field (so focus / preview code finds the same kind of value), when it has one
  local COPY = { "is_new", "research_active", "research_total" }

  local function writeRow(L, c, r, e, kind)
    local row = at(L.items, r)
    if row == nil then return false end
    for _, nm in ipairs(COPY) do
      local v = value(part(L.tpl, H_[nm]), c)
      if v ~= nil then put(part(row, H_[nm]), c, v) end
    end
    put(part(row, H_.name), c, e.name)
    put(part(row, H_.displayname), c, e.name)
    put(part(row, H_.description), c, e.desc)
    put(part(row, H_.icon), c, imageValue(e.img, L.nativeIcon))
    put(part(row, H_.image), c, imageValue(e.img, L.nativeImage or L.nativeIcon))
    put(part(row, H_.hudicon), c, imageValue(e.img, L.nativeHud or L.nativeIcon))
    -- no BO7 bottle for ours (else the 3D preview keeps the last BO7 perk's bottle); dvar bw_aug_models 0 = leave them
    if getDvar("bw_aug_models", "1") ~= "0" then
      put(part(row, H_.model), c, ""); put(part(row, H_.model_select), c, ""); put(part(row, H_.model_research), c, "")
    end
    put(part(row, H_.ref), c, e.ref)
    put(part(row, H_.loot_id), c, e.loot)
    put(part(row, H_.lootid), c, e.loot)
    put(part(row, H_.is_unlocked), c, true)
    put(part(row, H_.lock), c, false)
    put(part(row, H_.is_locked), c, false)
    put(part(row, H_.equipped), c, e.on and true or false)
    put(part(row, H_.is_equipped), c, e.on and true or false)
    put(part(row, H_.research_done), c, true)
    local pv = value(part(L.tpl, H_.researchpercent), c)
    if type(pv) == "string" then put(part(row, H_.researchpercent), c, tostring(e.pct) .. "%")
    else put(part(row, H_.researchpercent), c, e.pct) end
    return put(part(row, H_.command), c, cmdFor(e, kind))
  end

  local function pagerEntry(kind, dir, page, pages)
    return {
      ref = "bwaug_pg_" .. kind .. "_" .. dir, loot = LOOT_BASE + 990 + (dir > 0 and 1 or 0), img = "bw_frontend_banner",
      name = (dir > 0) and ("BLACKWING  NEXT PAGE >  (" .. page .. "/" .. pages .. ")") or ("BLACKWING  < PREV PAGE  (" .. page .. "/" .. pages .. ")"),
      desc = "More Blackwing " .. KIND_NAME[kind] .. " than BO7's list holds at once. Press to show the " .. ((dir > 0) and "next" or "previous") .. " page.",
      on = false, pct = 100,
      act = function()
        local p = A.page[kind] or 1
        A.page[kind] = ((p - 1 + dir) % pages) + 1
        A.repage = kind
        return "page " .. A.page[kind] .. "/" .. pages
      end,
    }
  end

  local function inject(c, why)
    if getDvar("bw_aug_rows", "1") == "0" or not inFrontend() then return false end
    local kind, raw = curKind(c)
    if kind == nil then once("kind" .. tostring(raw), "unknown augment type " .. tostring(raw) .. " - nothing added"); return false end
    local L = probe(c)
    if L == nil then return false end
    local room = L.cap - L.base
    -- owner 11-29: ours that are the same as a BO7 item are not shown (BO7's own row stays)
    local bo7, bo7names = {}, {}
    local loc = part(rawget(G, "Engine"), H_.localize)
    for i = L.first, L.first + L.base - 1 do
      local row = at(L.items, i)
      local ref = value(part(row, H_.ref), c)
      local nm = value(part(row, H_.name), c)
      local txt = nil
      if type(loc) == "function" and nm ~= nil then
        local okL, t = pcall(loc, nm)
        if okL and type(t) == "string" and t ~= "" then txt = t end
      end
      if type(nm) == "string" and txt == nil then txt = nm end
      if txt then txt = txt:gsub("%s+LV%d+$", "") end
      if txt and type(ref) == "string" then bo7names[ref] = txt end
      local show = tostring(txt or ref or "?")
      if ref ~= nil then bo7[norm(ref)] = show end
      if txt then bo7[norm(txt)] = show end
      for _, bp in ipairs(rawget(G, "BLACKWING_BO7_PERKS") or {}) do
        if type(bp) == "table" and bp.id == ref and bp.name then bo7[norm(bp.name)] = show end
      end
    end
    A.bo7Logged = A.bo7Logged or {}
    if not A.bo7Logged[kind] then
      A.bo7Logged[kind] = true
      local names = {}
      for k2, v2 in pairs(bo7) do names[#names + 1] = k2 .. "=" .. v2 end
      table.sort(names)
      log("BO7 " .. KIND_NAME[kind] .. " rows (normalised=shown): " .. table.concat(names, ", "))
    end
    local all = {}
    for _, e in ipairs(entriesFor(kind)) do
      local hit = bo7[norm(e.base)] or bo7[norm(e.id)] or (e.copy_of and bo7[norm(e.copy_of)])
        or (EXTRA_DUPES[e.id] and bo7[norm(EXTRA_DUPES[e.id])])
      if not hit and e.hide then hit = tostring(e.copy_of or "(research data: hide_ours)") end
      if hit then
        once("dup" .. e.ref, "hid duplicate " .. tostring(e.base) .. " = BO7 " .. tostring(hit))
      else
        all[#all + 1] = e
      end
    end
    if kind == KIND_PERK then pcall(labelBo7Rows, L, c, bo7names) end

    local list, pages = all, 1
    if #all > room then
      if room < 3 then
        once("noroom" .. kind, "BO7's " .. KIND_NAME[kind] .. " list has room for only " .. room .. " extra rows (" .. #all .. " wanted) - showing what fits")
        list = { unpackT(all, 1, math.max(0, room)) }
      else
        local per = room - 2
        pages = math.ceil(#all / per)
        local pg = math.max(1, math.min(pages, A.page[kind] or 1))
        A.page[kind] = pg
        list = {}
        for i = (pg - 1) * per + 1, math.min(#all, pg * per) do list[#list + 1] = all[i] end
        list[#list + 1] = pagerEntry(kind, 1, pg, pages)
        list[#list + 1] = pagerEntry(kind, -1, pg, pages)
      end
    end
    local start = L.zero and L.base or (L.base + 1)
    local rows, bad = {}, 0
    for k, e in ipairs(list) do
      local r = start + k - 1
      if writeRow(L, c, r, e, kind) then rows[r] = e else bad = bad + 1 end
    end
    local total = L.base + #list
    local okn = setCount(L, c, total)
    local back = tonumber(value(L.cnt, c))
    if back and back ~= total then
      once("took" .. kind .. back, "BO7's list took " .. back .. " rows, not " .. total)
    end
    if A.expect ~= total or A.kind ~= kind or why == "fill" then A.needRefresh = true end
    A.L, A.injRows, A.kind, A.expect, A.c = L, rows, kind, total, c
    local key = "inj" .. kind .. "_" .. L.base .. "_" .. #list .. "_" .. (A.page[kind] or 1) .. "_" .. bad
    once(key, KIND_NAME[kind] .. ": " .. #list .. " Blackwing rows after " .. L.base .. " BO7 rows (rows " .. start .. "-" .. (start + #list - 1)
      .. (pages > 1 and (", page " .. (A.page[kind] or 1) .. "/" .. pages) or "") .. "), count -> " .. total .. " ok=" .. tostring(okn)
      .. ", row write fails " .. bad .. " (" .. tostring(why) .. ")")
    if okn and bad == 0 and #list > 0 then
      local ref = value(part(at(L.items, start), H_.ref), c)
      once("refback" .. kind, "our first row reads back ref '" .. tostring(ref) .. "' (" .. type(ref) .. "), command "
        .. tostring(value(part(at(L.items, start), H_.command), c) ~= nil))
    end
    return okn
  end

  -- ===== grid refresh (deferred to the timer; dvar bw_aug_rebind 0 = off) =====
  local function refreshGrid()
    if getDvar("bw_aug_rebind", "1") == "0" then return "off" end
    local out = {}
    for host in pairs(A.hosts) do
      if attached(host) then
        local grid = part(host, H_.grid)
        if grid ~= nil and A.L and A.L.list ~= nil then
          local f = part(grid, H_.setgrid) or field(grid, "SetGridDataSource")
          if type(f) == "function" then out[#out + 1] = "rebind=" .. tostring((pcall(f, grid, A.L.list))) end
          local rc = field(grid, "RefreshContent")
          if type(rc) == "function" then out[#out + 1] = "refresh=" .. tostring((pcall(rc, grid))) end
        else
          out[#out + 1] = "nogrid"
        end
      end
    end
    return table.concat(out, " ")
  end

  -- focused row = one of ours: empty BO7's augment slots in the right panel (BO7 has no augments for our items)
  local function focusedOurs(c)
    if not A.injRows then return nil end
    local DS = rawget(G, "_DataSources")
    local fe = part(part(part(part(DS, H_.zm), H_.frontend), H_.augment_list), H_.focused)
    local fi = tonumber(value(part(fe, H_.index), c))
    if fi == nil then return nil end
    -- grid indices: 0-based by default (dvar bw_aug_focus_base 1 = 1-based); rows can be 0- or 1-based
    local off = (A.L and A.L.zero) and 0 or 1
    if getDvar("bw_aug_focus_base", "0") == "1" then off = off - 1 end
    local e = A.injRows[fi + off]
    if A.lastFi ~= fi then A.lastFi = fi; if A.seenN < 600 and e then once("fi" .. fi, "focus index " .. fi .. " -> our row " .. tostring(e.ref)) end end
    return e
  end

  local function writeImages(c)
    local L = A.L
    if not L or not A.injRows then return end
    -- images load late: for the first 20 s on the page the value is cleared and set again (a model only re-draws when
    -- its value CHANGES, so writing the same hash again did nothing); after that it is only re-written
    local rebind = (A.ms - (A.openAt or 0)) <= 20000
    for r, e in pairs(A.injRows) do
      local row = at(L.items, r)
      for _, hx in ipairs({ H_.icon, H_.image, H_.hudicon }) do
        local nd = part(row, hx)
        if nd ~= nil then
          local nat = (hx == H_.icon and L.nativeIcon) or (hx == H_.image and (L.nativeImage or L.nativeIcon)) or (L.nativeHud or L.nativeIcon)
          if rebind then put(nd, c, nil) end
          put(nd, c, imageValue(e.img, nat))
        end
      end
    end
  end

  -- ===== RESEARCH view (9-slot tree) and EQUIP view (major / minor slots) for our items =====
  -- BO7: ZMAUGMENT[#xbd666394faa4374c](c, focused_item) writes _DataSources.zm.frontend.augment_select[#xdc3869b7df05af9a]
  --   .slot1..slot9 {name, displayname, description, icon, type, is_unlocked, research_progress, progress, loot_id, ...}
  --   (+ research_progress / progress1 / progress4 / progress7 on the tree). Wrapped: ours -> our tree.
  -- BO7: ZMAUGMENT[#xb0cb2030105b43ff](c, item) fills augment_select.<major list>/<minor list> [i].item.{loot_id, ...} for
  --   the augment picker; ZMAUGMENT[#x348b7ddbf9e80091](c, slotIdx, aug, item, cat, isMajor) equips. Ours -> our lists /
  --   our dvars (bw_aug_eq_p/_a/_f, resolved for the GSC by pushFx).
  local SLOT_HEX = { "e68c6c6bb1eebfa0", "e68c6f6bb1eec4b9", "e68c6e6bb1eec306", "e68c716bb1eec81f", "e68c706bb1eec66c",
    "e68c736bb1eecb85", "e68c726bb1eec9d2", "e68c756bb1eeceeb", "e68c746bb1eecd38" }
  local SLOT_FIELDS = { "name", "displayname", "description", "icon", "type", "is_unlocked", "f13d8", "research_progress", "progress",
    "loot_id", "lootid", "f3cec", "ref", "is_locked", "lock" }
  local TREE_TOP = { "research_progress", "progress1", "progress4", "progress7" }
  local ENTRY_FIELDS = { "name", "displayname", "description", "icon", "image", "loot_id", "lootid", "ref", "is_unlocked", "is_locked", "lock", "type" }
  A.learn = A.learn or { slot = {}, top = {}, entry = {} }

  -- 13:35 log "research tree node keys: 1:table .. 9:table _parent _parentKey": the tree is an ARRAY 1..9 of slot
  -- models (slot1..slot9 are only the widget names) - so slot k = tree[k]; the hashed name stays as a fallback
  local function slotNode(tree, k)
    local n = nil
    pcall(function() n = rawget(tree, k) end)
    if n == nil then n = at(tree, k) end
    if n == nil then n = part(tree, SLOT_HEX[k]) end
    return n
  end
  local function selNode()
    local DS = rawget(G, "_DataSources")
    return part(part(part(DS, H_.zm), H_.frontend), H_.augment_select)
  end
  local function typeValue(kind)
    local Z = rawget(G, "ZMAUGMENT")
    local v = part(part(Z, H_.type), kind == "major" and H_.k_major or H_.k_minor)
    if v ~= nil then return v end
    return kind == "major"
  end

  local function readFields(node, names, c)
    local t = {}
    for _, nm in ipairs(names) do
      local nd = part(node, H_[nm])
      if nd ~= nil then t[nm] = value(nd, c) end
    end
    return t
  end
  local function fmt(t, names)
    local s = {}
    for _, nm in ipairs(names) do if t[nm] ~= nil then s[#s + 1] = nm .. "=" .. tostring(t[nm]) end end
    return table.concat(s, " ")
  end

  -- after BO7 wrote a tree for one of its own items: remember slot values (lock / progress kinds) once
  local function learnTree(c)
    local tree = part(selNode(), H_.tree)
    if tree == nil then once("notree", "research tree node not found (augment_select.#xdc3869b7df05af9a)"); return end
    local slots, n = {}, 0
    for k = 1, 9 do
      slots[k] = readFields(slotNode(tree, k), SLOT_FIELDS, c)
      for _ in pairs(slots[k]) do n = n + 1 end
    end
    -- 12:15 log: the first call came at menu init with no item -> all empty and nothing learned. Only a filled tree
    -- counts now (retried on every BO7 research fill); the node keys are dumped once to learn the real layout.
    if not A.learn.dumped then
      A.learn.dumped = true
      local ok, ks = pcall(function()
        local out = {}
        for k2, v2 in pairs(tree) do out[#out + 1] = tostring(k2) .. ":" .. type(v2) end
        return table.concat(out, " ")
      end)
      log("research tree node keys: " .. tostring(ok and ks or ("pairs failed: " .. tostring(ks))))
    end
    if n == 0 then
      A.learn.tries = (A.learn.tries or 0) + 1
      if A.learn.tries <= 3 then log("BO7 research tree read empty (try " .. A.learn.tries .. ")") end
      return
    end
    A.learn.slot = slots
    A.learn.top = readFields(tree, TREE_TOP, c)
    A.learn.logged = true
    log("BO7 research tree: " .. fmt(A.learn.top, TREE_TOP))
    for k = 1, 9 do log("BO7 research slot" .. k .. ": " .. fmt(A.learn.slot[k], SLOT_FIELDS)) end
  end

  local function writeSlot(node, c, s, learned)
    for nm, v in pairs(learned or {}) do
      if v ~= nil and nm ~= "name" and nm ~= "displayname" and nm ~= "description" and nm ~= "icon" and nm ~= "ref"
        and nm ~= "loot_id" and nm ~= "lootid" and nm ~= "type" then put(part(node, H_[nm]), c, v) end
    end
    local nativeIcon = learned and learned.icon
    put(part(node, H_.name), c, string.upper(s.name))
    put(part(node, H_.displayname), c, string.upper(s.name))
    put(part(node, H_.description), c, s.effect)
    put(part(node, H_.icon), c, imageValue(s.icon, nativeIcon or (A.L and A.L.nativeIcon)))
    put(part(node, H_.type), c, typeValue(s.kind))
    put(part(node, H_.ref), c, s.ref)
    put(part(node, H_.loot_id), c, s.loot)
    put(part(node, H_.lootid), c, s.loot)
    put(part(node, H_.is_unlocked), c, true)
    put(part(node, H_.is_locked), c, false)
    put(part(node, H_.lock), c, false)
    if learned == nil or learned.progress == nil then put(part(node, H_.progress), c, 1) end
    if learned == nil or learned.research_progress == nil then put(part(node, H_.research_progress), c, 1) end
  end

  local function writeTree(c, e)
    local tree = part(selNode(), H_.tree)
    if tree == nil then return false end
    for k = 1, 9 do
      local s = e.tree[k]
      if s then writeSlot(slotNode(tree, k), c, s, A.learn.slot[k]) end
    end
    for _, nm in ipairs(TREE_TOP) do
      local v = A.learn.top[nm]
      if v == nil then v = 1 end
      put(part(tree, H_[nm]), c, v)
    end
    A.treeRef, A.treeAt = e.ref, A.ms
    local s1 = slotNode(tree, 1)
    -- per-slot read-back, once per item
    if not (A.slotLogged and A.slotLogged[e.ref]) then
      A.slotLogged = A.slotLogged or {}
      A.slotLogged[e.ref] = true
      local nSlot = 0
      for k = 1, 9 do
        local sn = slotNode(tree, k)
        if sn ~= nil and nSlot < 9 and A.seenN < 600 then
          nSlot = nSlot + 1
          log("  " .. e.ref .. " slot" .. k .. " (" .. tostring(e.tree[k] and e.tree[k].kind) .. "): name '" .. tostring(value(part(sn, H_.name), c))
            .. "' unlocked " .. tostring(value(part(sn, H_.is_unlocked), c)) .. " icon " .. tostring(value(part(sn, H_.icon), c))
            .. " desc '" .. tostring(value(part(sn, H_.description), c)) .. "'")
        end
      end
      if nSlot == 0 then log("  " .. e.ref .. ": no slot node found in the tree") end
    end
    once("tree" .. e.ref, "research tree written for " .. e.ref .. " (" .. (A.learn.logged and "BO7 layout learned" or "no BO7 tree seen yet")
      .. "), slot1 reads back name '" .. tostring(value(part(s1, H_.name), c)) .. "' unlocked " .. tostring(value(part(s1, H_.is_unlocked), c))
      .. " icon " .. tostring(value(part(s1, H_.icon), c)))
    return true
  end

  -- augment picker lists (major / minor) for one of ours
  local function learnLists(c)
    if A.learn.entryLogged then return end
    local sel = selNode()
    local item = part(at(part(sel, H_.list_major), 1), H_.item)
    local t = readFields(item, ENTRY_FIELDS, c)
    if next(t) == nil then return end
    A.learn.entry = t
    A.learn.entryLogged = true
    log("BO7 augment picker entry 1: " .. fmt(t, ENTRY_FIELDS) .. " | major count "
      .. tostring(value(part(part(sel, H_.list_major), H_.count), c)) .. ", minor count " .. tostring(value(part(part(sel, H_.list_minor), H_.count), c)))
  end

  local function fillLists(c, e)
    local sel = selNode()
    if sel == nil then return end
    local eq = readEq(e.kind)[e.key] or {}
    for _, which in ipairs({ "major", "minor" }) do
      local list = part(sel, which == "major" and H_.list_major or H_.list_minor)
      local n = 0
      for k = 1, 9 do
        local s = e.tree[k]
        if s and s.kind == which and s.gsc ~= "extra_minor_slot" then
          n = n + 1
          local ent = at(list, n)
          local item = part(ent, H_.item)
          put(part(item, H_.name), c, string.upper(s.name))
          put(part(item, H_.displayname), c, string.upper(s.name))
          put(part(item, H_.description), c, s.effect)
          put(part(item, H_.icon), c, imageValue(s.icon, A.learn.entry.icon or (A.L and A.L.nativeIcon)))
          put(part(item, H_.image), c, imageValue(s.icon, A.learn.entry.image or A.learn.entry.icon))
          put(part(item, H_.loot_id), c, s.loot)
          put(part(item, H_.lootid), c, s.loot)
          put(part(item, H_.ref), c, s.ref)
          put(part(item, H_.type), c, typeValue(s.kind))
          put(part(item, H_.is_unlocked), c, true)
          put(part(item, H_.is_locked), c, false)
          put(part(item, H_.lock), c, false)
          put(part(ent, H_.is_equipped), c, (eq.M == k) or (eq.m1 == k) or (eq.m2 == k))
        end
      end
      local arr = part(list, H_.array)
      local sc = field(arr, "SetCount")
      if type(sc) == "function" then pcall(sc, arr, c, n) end
      put(part(list, H_.count), c, n)
    end
    once("lists" .. e.ref, "augment picker lists written for " .. e.ref)
  end

  -- right panel: MAJOR / MINOR / MINOR slots of the focused one of ours
  local function writeEquipped(c, e)
    local DS = rawget(G, "_DataSources")
    local fe = part(part(part(part(DS, H_.zm), H_.frontend), H_.augment_list), H_.focused)
    local eq = readEq(e.kind)[e.key] or {}
    local sig = e.ref .. ":" .. tostring(eq.M) .. ":" .. tostring(eq.m1) .. ":" .. tostring(eq.m2)
    if A.dispSig == sig and A.ms - (A.dispAt or 0) < 2000 then return end
    A.dispSig, A.dispAt = sig, A.ms
    for i, hx in ipairs({ H_.major, H_.minor, H_.bonus }) do
      local nd = part(fe, hx)
      local sl = (i == 1 and eq.M) or (i == 2 and eq.m1) or eq.m2
      local s = (sl or 0) >= 1 and e.tree[sl] or nil
      put(part(nd, H_.is_empty), c, s == nil)
      if s then
        put(part(nd, H_.name), c, string.upper(s.name))
        put(part(nd, H_.description), c, s.effect)
        put(part(nd, H_.icon), c, imageValue(s.icon, A.L and A.L.nativeIcon))
        put(part(nd, H_.loot_id), c, s.loot)
        put(part(nd, H_.lootid), c, s.loot)
      end
    end
  end

  local function equip(c, e, slot, slotIdx)
    local s = e.tree[slot]
    if not s then return "no such augment" end
    local t = readEq(e.kind)
    local eq = t[e.key] or { M = 0, m1 = 0, m2 = 0 }
    t[e.key] = eq
    local msg
    if s.kind == "major" then
      if eq.M == slot then eq.M = 0; msg = "removed" else eq.M = slot; msg = "major" end
    else
      if eq.m1 == slot then eq.m1 = 0; msg = "removed"
      elseif eq.m2 == slot then eq.m2 = 0; msg = "removed"
      elseif slotIdx == 2 then eq.m2 = slot; msg = "minor 2"
      elseif (eq.m1 or 0) == 0 then eq.m1 = slot; msg = "minor 1"
      elseif (eq.m2 or 0) == 0 then eq.m2 = slot; msg = "minor 2"
      else eq.m1 = slot; msg = "minor 1 (replaced)" end
    end
    writeEq(e.kind, t)
    pcall(pushFx)
    A.dispSig = nil
    pcall(fillLists, c, e)
    pcall(writeEquipped, c, e)
    A.dirty = e.kind
    return e.ref .. " augment " .. slot .. " " .. s.name .. " -> " .. msg
  end
  A.equip = equip

  -- the big flask on the right is BO7's 3D perk bottle of the last BO7 row: cover it with our picture while ours is focused
  -- (dvars bw_aug_art 0 = off, bw_aug_art_x / _y / _size move it)
  local function showArt(e)
    local host
    for h in pairs(A.hosts) do if attached(h) then host = h; break end end
    -- 12:15 owner: a big WHITE box in the middle (misplaced, image unresolved) -> OFF by default (bw_aug_art 1 = on)
    if not host or getDvar("bw_aug_art", "0") ~= "1" then e = nil end
    local v = A.art
    if v and (v.host ~= host or not attached(v.root)) then pcall(function() v.root:closeTree() end); v = nil; A.art = nil end
    if not e then if v then pcall(function() v.root:SetAlpha(0, 0) end) end return end
    if not v then
      local ok, nv = pcall(function()
        local x = tonumber(getDvar("bw_aug_art_x", "")) or 790
        local y = tonumber(getDvar("bw_aug_art_y", "")) or 300
        local sz = tonumber(getDvar("bw_aug_art_size", "")) or 420
        local root = LUI.UIElement.new()
        root:SetAnchorsAndPosition(0, 1, 0, 1, x, x + sz, y, y + sz)
        pcall(function() root:SetHandleMouse(false) end)
        local back = LUI.UIImage.new()
        back:SetAnchorsAndPosition(0, 1, 0, 1, -30, sz + 30, -30, sz + 30)
        back:SetRGB(0x05080f); back:SetAlpha(0.82, 0)
        root:addElement(back)
        local img = LUI.UIImage.new()
        img:SetAnchorsAndPosition(0, 1, 0, 1, 0, sz, 0, sz)
        img:SetAlpha(0, 0)
        root:addElement(img)
        host:addElement(root)
        return { root = root, img = img, host = host }
      end)
      if not ok then once("arterr", "art panel error: " .. tostring(nv)); return end
      v = nv; A.art = v
      log("art panel added over the 3D bottle")
    end
    local m = getMat(iconName(e.img))
    if m and (v.cur ~= e.img or A.ms % 2000 == 0) then
      pcall(function() v.img:setImage(m, 0); v.img:SetAlpha(1, 0) end)
      v.cur = e.img
    end
    pcall(function() v.root:SetAlpha(1, 0) end)
  end

  local function pack(...) return { n = select("#", ...), ... } end

  -- ===== ZMAUGMENT wraps (each wrapped ONCE per ZMAUGMENT table, so Kronos's own wrappers stay stable) =====
  local function hookZ()
    local Z = rawget(G, "ZMAUGMENT")
    if type(Z) ~= "table" then return end
    A.wrapped[Z] = A.wrapped[Z] or {}
    local W = A.wrapped[Z]
    local function wrapKey(hex, make, label)
      if W[hex] then return end
      local key = KH(hex)
      if key == nil then return end
      local orig = Z[key]
      if type(orig) ~= "function" then return end
      W[hex] = true
      Z[key] = make(orig)
      log("ZMAUGMENT " .. label .. " wrapped")
    end
    -- the list fill: BO7 first, then our rows
    wrapKey(H_.z_fill_list, function(orig)
      return function(...)
        local r = pack(orig(...))
        if A.alive then
          local a1 = ...
          local c = (type(a1) == "number") and a1 or ctrl()
          local ok, err = pcall(inject, c, "fill")
          if not ok then log("inject error: " .. tostring(err)) end
        end
        return unpackT(r, 1, r.n)
      end
    end, "list fill")
    -- BO7's augment slots fill for the focused item: not for ours
    wrapKey(H_.z_fill_aug, function(orig)
      return function(...)
        local a1 = ...
        local c = (type(a1) == "number") and a1 or ctrl()
        if A.alive then
          local e = entryOf(...)
          if e then pcall(fillLists, c, e); return end
          if anyOurs(...) then return end
        end
        local r = pack(orig(...))
        if A.alive then pcall(learnLists, c) end
        return unpackT(r, 1, r.n)
      end
    end, "augment-slot fill")
    -- research tree for the focused item: ours -> our 9 slots
    wrapKey(H_.z_research, function(orig)
      return function(...)
        local a1 = ...
        local c = (type(a1) == "number") and a1 or ctrl()
        if A.alive then
          local e = entryOf(select(2, ...))
          if e then
            local ok, err = pcall(writeTree, c, e)
            if not ok then log("tree error: " .. tostring(err)) end
            return
          end
        end
        local r = pack(orig(...))
        if A.alive and not A.learn.logged and (A.learn.tries or 0) < 40 then pcall(learnTree, c) end
        return unpackT(r, 1, r.n)
      end
    end, "research tree fill")
    -- equip an augment: ours -> our dvars
    wrapKey(H_.z_equip, function(orig)
      return function(c, slotIdx, aug, item, ...)
        if A.alive then
          local k, key, slot = decodeAug(aug)
          local e = (k and A.byKey[k][key]) or nil
          if e and slot and slot >= 1 then
            local ok, msg = pcall(equip, (type(c) == "number") and c or ctrl(), e, slot, tonumber(slotIdx))
            log("equip: " .. tostring(ok and msg or ("error " .. tostring(msg))))
            return
          end
          if entryOf(item) then return end
        end
        return orig(c, slotIdx, aug, item, ...)
      end
    end, "augment equip")

    -- customization lookup (major / minor augment of an item): none for ours
    wrapKey(H_.z_custom, function(orig)
      return function(...)
        if A.alive and anyOurs(...) then return nil end
        return orig(...)
      end
    end, "customization lookup")
  end

  -- ===== spotting the list / research pages (for the grid refresh) =====
  local function hookBuilder()
    A.builders = A.builders or setmetatable({}, { __mode = "k" })
    for _, builder in ipairs({ rawget(G, "MenuBuilder") or false, field(LUI, "MenuBuilder") or false }) do
      if type(builder) == "table" and not A.builders[builder] then
        local original = field(builder, "BuildRegisteredType")
        if type(original) == "function" then
          local wrapper = function(ref, data, ...)
            if not A.alive then return original(ref, data, ...) end
            local hx = hexOf(ref)
            if hx == "bd501a6c2cf42e43" then -- AugmentListItemSlot (a list row button)
              local rb = pack(original(ref, data, ...))
              if rb[1] ~= nil then pcall(hookRowButton, rb[1]) end
              return unpackT(rb, 1, rb.n)
            end
            local name = hx and HOST_MENUS[hx]
            if not name then return original(ref, data, ...) end
            local r = pack(original(ref, data, ...))
            if r[1] ~= nil then
              A.hosts[r[1]] = name
              log(name .. " built (grid " .. tostring(part(r[1], H_.grid) ~= nil) .. ")")
              pcall(hookZ)
              A.needRefresh = true
              A.dirty = true -- the timer writes our rows too, in case BO7's fill ran before our wrap
            end
            return unpackT(r, 1, r.n)
          end
          local ok = pcall(function() builder.BuildRegisteredType = wrapper end)
          if (not ok or field(builder, "BuildRegisteredType") ~= wrapper) and type(hashName) == "function" then
            pcall(function() builder[hashName("BuildRegisteredType")] = wrapper end)
          end
          A.builders[builder] = true
        end
      end
    end
  end

  local function pageOpen()
    local open, res = false, false
    for host, name in pairs(A.hosts) do
      if attached(host) then open = true; if name == "ZMAugmentResearchMenu" then res = true end end
    end
    A.researchOpen = res
    return open
  end

  -- ===== timer =====
  local hookInput
  local function tick()
    pcall(hookZ); pcall(hookBuilder); pcall(hookInput)
    A.ms = A.ms + 250
    -- once a second: our remembered values -> the dvars, when the dvar exists (store GSC made it) and differs;
    -- a dvar the GSC filled from its store file while we have nothing in memory is taken over (lobby shows it)
    -- 11-29 PERK FIXES 2: push only a value that changed HERE since our last good push (A.pushed). A dvar the game
    -- changed (perk sweep, aug_store GSC, fieldup, console) is adopted into memory instead of being overwritten
    -- every second - the old "dv ~= mv -> push mv" undid every GSC write within 1 s (13:40 sweep: 132 augment FAILs).
    if A.ms % 1000 == 0 then
      A.pushed = A.pushed or {}
      for _, k in ipairs(PUSH_KEYS) do
        local mv, dv = A.mem[k], rawDvar(k)
        if dv ~= nil then
          if mv ~= nil and mv ~= A.pushed[k] then
            if dv ~= mv then setDvar(k, mv) end
            if rawDvar(k) == mv then
              A.pushed[k] = mv
              once("push" .. k .. mv, "pushed " .. k .. " = '" .. mv .. "' into the dvar")
            end
          elseif mv == nil and dv ~= "" then
            A.mem[k] = dv
            A.pushed[k] = dv
            once("took" .. k, "took " .. k .. " = '" .. dv .. "' from the dvar (store file / earlier match)")
          elseif mv ~= nil and dv ~= mv then
            A.mem[k] = dv
            A.pushed[k] = dv
            once("adopt" .. k, "adopted " .. k .. " = '" .. dv .. "' (changed in the game; logged once)")
          end
        end
      end
    end
    if not inFrontend() then return end
    local open = pageOpen()
    if not open then
      if A.wasOpen then log("augments page closed") end
      A.wasOpen = false
      return
    end
    if not A.wasOpen then A.wasOpen = true; A.openAt = A.ms; log("augments page on screen") end
    local c = A.c or ctrl()
    if A.repage or A.dirty then
      A.repage, A.dirty = nil, nil
      local ok, err = pcall(inject, c, "update")
      if not ok then log("inject error: " .. tostring(err)) end
    end
    if A.needRefresh then
      A.needRefresh = false
      once("rf" .. tostring(A.kind) .. "_" .. tostring(A.expect), "grid refresh: " .. tostring(refreshGrid()))
    end
    if A.ms % 2000 == 0 then pcall(writeImages, c) end
    local okF, e = pcall(focusedOurs, c)
    if not okF then e = nil end
    if e and A.lastFocus ~= e.ref then
      A.lastFocus = e.ref
      once("focus" .. e.ref, "focused " .. e.ref)
      pcall(fillLists, c, e)
      if A.researchOpen then pcall(writeTree, c, e) end
    end
    if not e then A.lastFocus = nil end
    if e then pcall(writeEquipped, c, e) end
    -- keep our 9 slots on screen: BO7 may write its (empty) tree after ours; check twice a second and re-write when
    -- slot1 no longer shows our name (logged once)
    if e and A.researchOpen and (A.ms % 500) == 0 then
      local tree = part(selNode(), H_.tree)
      local nm = value(part(slotNode(tree, 1), H_.name), c)
      local want = e.tree and e.tree[1] and string.upper(e.tree[1].name)
      if want and nm ~= want then
        if A.treeRef == e.ref then once("over" .. e.ref, "research tree of " .. e.ref .. " was overwritten (slot1 now '" .. tostring(nm) .. "') - writing it again") end
        pcall(writeTree, c, e)
      end
    end
    pcall(showArt, e)
  end

  local function startTimer()
    if not A.alive then return end
    if A.timer then
      if attached(A.timer) then return end
      pcall(function() A.timer:closeTree() end)
      A.timer = nil
    end
    local scr = getScreen()
    if not scr then return end
    pcall(function()
      local t = LUI.UIElement.new()
      pcall(function() t:SetHandleMouse(false) end)
      scr:addElement(t)
      A.timer = t
      local function loop()
        if not A.alive or A.timer ~= t then return end
        pcall(tick)
        local okw, anim = pcall(function() return t:Wait(250) end)
        if okw and anim then anim.onComplete = loop else A.timer = nil end
      end
      loop()
    end)
  end

  -- ===== in a match: BO7's field-upgrade key also fires OUR field upgrade (bw_fu_use counter for zm_blackwing_fieldup.gsc).
  -- The key is never eaten (BO7's own field upgrade still works). Matched by its bind ("super" / "field" in the bind text)
  -- or by dvar bw_fu_key (a key name, e.g. "x"). The first 24 different binds pressed in a match are logged once (to learn
  -- BO7's real bind name). The GSC's cooldown stops a double fire.
  hookInput = function()
    local api = field(LUI, "UIRoot")
    local orig = field(api, "QueueInput")
    if type(orig) ~= "function" or A.inHooked then return end
    A.inHooked = true
    local wrap = function(...)
      local _, c, _, down, button, bind, _, _, _, _, k, uiBind = ...
      if A.alive and down == true and (tonumber(c) or 0) == 0 and not inFrontend() then
        pcall(function()
          local kn = tostring(k or ""):lower():gsub("^key_", "")
          local bn = tostring(button or ""):lower():gsub("^button_", "")
          local bd = (tostring(bind or "") .. " " .. tostring(uiBind or "")):lower()
          local sig = bd .. "|" .. kn .. "|" .. bn
          A.binds = A.binds or {}
          if not A.binds[sig] and (A.bindsN or 0) < 24 then
            A.binds[sig] = true; A.bindsN = (A.bindsN or 0) + 1
            log("match key: k=" .. kn .. " b=" .. bn .. " bind=" .. bd)
          end
          local want = getDvar("bw_fu_key", "")
          local hit = bd:find("super", 1, true) or bd:find("field", 1, true) or (want ~= "" and (kn == want or bn == want))
          if hit and (tonumber(getDvar("bw_fu_pick", "0")) or 0) >= 1 then
            A.fuSeq = (A.fuSeq or 0) + 1
            setDvar("bw_fu_use", tostring(A.fuSeq) .. "_" .. tostring(A.ms))
            log("field upgrade key -> bw_fu_use (" .. kn .. "/" .. bn .. " " .. bd .. ")")
          end
        end)
      end
      return orig(...)
    end
    A.inWrap = wrap
    pcall(function() api.QueueInput = wrap end)
    if field(api, "QueueInput") ~= wrap and type(hashName) == "function" then
      pcall(function() api[hashName("QueueInput")] = wrap end)
    end
  end

  -- ===== settings rows for the Settings agent (parity rows owned by the Augments agent) =====
  -- BLACKWING_AUGMENTS.rows = { { name, dvar, desc, opts = { { label, value }, ... }, default }, ... }; the GSC reads the dvars
  -- (zm_blackwing_perks.gsc unless noted). Missing dvar = the default.
  local function onOff(def) return { { "OFF", "0" }, { "ON", "1" } }, def end
  A.rows = {
    { name = "PERK LIMIT", dvar = "bw_perk_limit", default = "0",
      desc = "Most perks a player can own (Blackwing + BO7 perks). Raising a level is always allowed. OFF = no limit.",
      opts = { { "OFF", "0" }, { "4", "4" }, { "6", "6" }, { "8", "8" }, { "10", "10" } } },
    { name = "TESTER: PLAYER HEALTH", dvar = "bw_tester_hp", default = "0",
      desc = "Sets every player's max health to this value (replaces perks and Jugger-Nog health). OFF = normal.",
      opts = { { "OFF", "0" }, { "100", "100" }, { "250", "250" }, { "500", "500" }, { "1000", "1000" }, { "5000", "5000" } } },
    { name = "UNLIMITED SPRINT", dvar = "bw_unlimited_sprint", default = "0",
      desc = "Sprint without running out (BO7's unlimited sprint perk, given to every player).", opts = (onOff()) },
    { name = "SOLO QUICK REVIVE UNLIMITED", dvar = "bw_solo_qr_unlimited", default = "0",
      desc = "Solo only: Quick Revive comes back after every self-revive, no use limit.", opts = (onOff()) },
    { name = "MULE KICK KEEPS THIRD GUN", dvar = "bw_mule_keep", default = "0",
      desc = "The third gun you carried with Mule Kick is given back after you go down.", opts = (onOff()) },
    { name = "BO7 PERK LEVELS", dvar = "bw_aug_bo7_levels", default = "1",
      desc = "BO7's own perks show and use Lv.1-6 on the Augments page (press a BO7 perk row to raise it).", opts = (onOff()) },
    { name = "AUGMENTS: PICTURE OVER BOTTLE", dvar = "bw_aug_art", default = "0",
      desc = "Shows our item's picture over BO7's 3D perk bottle while one of our rows is selected.", opts = (onOff()) },
  }

  A.drop = function()
    if A.timer then pcall(function() A.timer:closeTree() end); A.timer = nil end
  end

  local K = rawget(G, "KRONOS")
  if type(K) == "table" and type(K.onRequire) == "function" then
    K.onRequire(function()
      if A.alive then pcall(hookZ); pcall(hookBuilder); pcall(startTimer) end
    end)
  end
  pcall(hookZ); pcall(hookBuilder); pcall(startTimer)
  log("loaded (" .. #allPerks() .. " perks, " .. #AMMO .. " ammo mods, " .. #FIELD .. " field upgrades as rows in BO7's Augments lists)")
end
