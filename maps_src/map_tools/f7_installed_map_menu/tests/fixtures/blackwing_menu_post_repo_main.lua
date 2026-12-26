-- Blackwing Station: Outbreak 9-Tab Mod Menu, ALL 215 BO3 Perks & 18-Player Cap v3.0 (BO7 Kronos)
-- Press F7 (keyboard) or Aim (LT/L2) + D-pad Left (controller) anytime (lobby or in-match).
-- Q/E or LB/RB switches tabs: PLAY | HEROES | MODES | PERKS | WEAPONS | SANDBOX | BOTS | RELICS | CAREER
-- Up/Down (W/S) selects, Left/Right (A/D) changes value/filter, Enter/Space runs/buys/toggles, F7 / Esc closes.
do
  local G = _G
  local old = rawget(G, "BLACKWING_MENU")
  if type(old) == "table" and old.alive then
    old.alive = false
    if old.drop then pcall(old.drop) end
  end

  local M = {
    alive = true,
    open = false,
    tab = 1,
    sel = 1,
    scroll = 0,
    perkCatIdx = 1,
    cmdSeq = 0,
    perkCmdSeq = 0,
    lastPerkMsg = "",
    status = "",
    statusUntil = 0,
    ms = 0,
    root = nil,
    panel = nil,
    hudBar = nil,
    hudRoot = nil,
    lastHudStr = nil,
    fizzOpen = false,
    fizzSel = 1,
    fizzPanel = nil,
    fizzRoot = nil,
    lastFizzKey = nil,
    rows = {},
    tabEls = {},
    dirty = true,
    -- 11-29: the F5 rules rows (blackwing_rules_post.lua publishes them here) survive a reload of this file
    ruleRows = (type(old) == "table") and old.ruleRows or nil,
  }
  rawset(G, "BLACKWING_MENU", M)

  local CL = rawget(G, "CLUA")
  local hashName = rawget(G, "xhash") or rawget(G, "PushXHash") or (type(CL) == "table" and CL.PushXHash)
  local hashDvar = rawget(G, "xhashdvar") or rawget(G, "PushXHashDvar") or (type(CL) == "table" and CL.PushXHashDvar)
  local hashAsset = rawget(G, "xhashasset") or (type(CL) == "table" and CL.PushXHashAsset)

  local function log(s)
    local K = rawget(G, "KRONOS")
    if type(K) == "table" and type(K.log) == "function" then
      pcall(K.log, "blackwing menu: " .. tostring(s))
    end
  end

  local function field(t, k)
    if t == nil then return nil end
    local ok, v = pcall(function() return t[k] end)
    if ok and v ~= nil then return v end
    if type(hashName) == "function" then
      ok, v = pcall(function() return t[hashName(k)] end)
      if ok then return v end
    end
    return nil
  end

  local function getDvar(name, def)
    local D = rawget(G, "Dvar")
    local key = name
    if type(hashDvar) == "function" then
      local ok, h = pcall(hashDvar, name)
      if ok and h ~= nil then key = h end
    end
    local f = field(D, "GetDvarString") or field(D, "0x254084d7ca2317bb")
    if type(f) == "function" then
      local ok, v = pcall(f, key)
      if ok and v ~= nil and tostring(v) ~= "" then return tostring(v) end
    end
    return def
  end

  local function setDvar(name, val)
    local s = tostring(val)
    local D = rawget(G, "Dvar")
    local key = name
    if type(hashDvar) == "function" then
      local ok, h = pcall(hashDvar, name)
      if ok and h ~= nil then key = h end
    end
    local f = field(D, "SetDvarString")
    if type(f) == "function" then pcall(f, key, s) end
    local eng = rawget(G, "Engine")
    local exec = field(eng, "ExecNow") or field(eng, "0xeb81a5136c5503e4")
    if type(exec) == "function" then
      pcall(exec, "set " .. name .. " \"" .. s .. "\"", 0)
    end
  end

  local function inMatch()
    local f = field(rawget(G, "Engine"), "InFrontend")
    if type(f) ~= "function" then return false end
    local ok, v = pcall(f)
    return ok and v == false
  end

  local function getScreen()
    local getRoot = field(LUI, "GetRoot")
    if type(getRoot) == "function" then
      local ok, r = pcall(getRoot)
      if ok and r ~= nil then return r end
    end
    local pr = field(LUI, "primaryRoot")
    if pr ~= nil then return pr end
    local roots = field(LUI, "UIRoot")
    local get = field(roots, "GetRootForControllerIndex")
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

  -- 11-29 WHITE IMAGES fix: a material asked for before Kronos has made our image textures (frontend, right after
  -- boot) is BO7's plain white one; the old cache kept it forever. Entries now expire after 10 s, so the next redraw
  -- picks up the real picture.
  local mats = {}
  local function getMat(name)
    local c = mats[name]
    local now = M.ms or 0
    if c == nil or now - c.at >= 10000 then
      local ok, m = pcall(function()
        return RegisterMaterial(hashAsset and hashAsset(name) or name)
      end)
      c = { m = (ok and m) or false, at = now }
      mats[name] = c
    end
    return c.m or nil
  end

  local function setStatus(msg)
    M.status = msg
    M.statusUntil = M.ms + 3800
    M.dirty = true
  end

  local PRESETS = {
    { label = "Blackwing Outbreak", xp = 2, speed = "1.15", grav = "0", god = "0", inf = "0", gg = 0, sp = 2, regen = "1" },
    { label = "Standard BO7",       xp = 1, speed = "1.0",  grav = "0", god = "0", inf = "0", gg = 0, sp = 1, regen = "0" },
    { label = "Gun Gauntlet",       xp = 3, speed = "1.15", grav = "0", god = "0", inf = "0", gg = 1, sp = 1, regen = "1" },
    { label = "Sith Overdrive",     xp = 4, speed = "1.4",  grav = "1", god = "0", inf = "1", gg = 0, sp = 3, regen = "1" },
    { label = "Force Sandbox",      xp = 5, speed = "1.5",  grav = "1", god = "1", inf = "1", gg = 0, sp = 4, regen = "1" },
  }
  local SPEEDS = { "1.0", "1.15", "1.25", "1.4", "1.5", "2.0", "2.5" }
  local MAX_PLAYERS_OPTS = { 4, 8, 12, 18, 24, 32 }
  local GG_LABELS = { "OFF", "Standard (10 kills)", "Reverse (5 kills)" }
  local START_PTS = { 0, 2500, 10000, 50000 }
  local START_PTS_LABELS = { "Stock", "+2,500", "+10,000", "+50,000" }
  local POWERUPS = { "full_ammo", "full_armor", "full_power", "free_perk", "insta_kill", "double_points", "nuke", "fire_sale", "bonus_points_team", "carpenter" }
  local POWERUP_LABELS = { "Max Ammo", "Full Armor", "Full Power", "Free Perk", "Insta-Kill", "Double Points", "Nuke", "Fire Sale", "Bonus Points", "Carpenter" }
  local PERK_CATS = {
    "All 215 Perks",
    "Blackwing / Star Wars",
    "Classic & BO4/BO6",
    "Core & Combat",
    "Blackwing Station",
    "Mustafar",
    "Harvest Feast",
    "Map Specials",
    "Reaper Collection",
    "Owned Perks Only",
  }

  -- Blackwing Station holocrons currently shipped on Blackwing, Mustafar, and Harvest Feast.
  -- Photos are copied from the BO3 source and packaged as bw_holo_<id> materials.
  local HOLOCRONS = {
    { id="power_cell", name="Overcharged Power Cell", desc="+50% damage, but every shot uses 2 bullets", pts=1, kind=1 },
    { id="ash", name="Mustafar Ash", desc="Health comes back later and slower", pts=2, kind=1 },
    { id="fracture", name="Kyber Fracture", desc="Zombies only take damage from headshots and melee", pts=3, kind=1 },
    { id="detonator", name="Thermal Detonator Crate", desc="Your grenade changes every round", pts=1, kind=2 },
    { id="order66", name="Order 66 Datapad", desc="A perk machine gives a random perk, not the one shown", pts=2, kind=2 },
    { id="decree", name="Emperor's Decree", desc="Shock Troopers and Officers come from round 1", pts=3, kind=2 },
    { id="dragon_wings", name="Krayt Dragon Wings", desc="No power-ups drop from kills", pts=1, kind=3 },
    { id="bolt", name="Restraining Bolt", desc="4 perks at most", pts=2, kind=3 },
    { id="embargo", name="Imperial Embargo", desc="The ammo crates are shut", pts=3, kind=3 },
    { id="jawa_tax", name="Jawa Scrap Tax", desc="10% fewer points", pts=1, kind=4 },
    { id="blockade", name="Imperial Blockade", desc="No Mystery Box", pts=2, kind=4 },
    { id="ysalamiri", name="Ysalamiri", desc="Every augment is off", pts=3, kind=4 },
    { id="bantha", name="Bantha Saddle", desc="You move a little slower", pts=1, kind=5 },
    { id="hutt_debt", name="Hutt Debt", desc="Everyone pays a tenth of their points each round", pts=2, kind=5 },
    { id="hoth", name="Hoth Blizzard", desc="No sprinting", pts=3, kind=5 },
    { id="tusken", name="Tusken Gaderffii", desc="Zombies take 10% less damage", pts=1, kind=6 },
    { id="sith_wound", name="Sith Wound", desc="75 max health", pts=2, kind=6 },
    { id="executor", name="Executor's Shadow", desc="Zombies take half damage", pts=3, kind=6 },
    { id="mouse_droid", name="Mouse Droid", desc="The match starts with no points", pts=1, kind=7 },
    { id="darksaber", name="Darksaber Shard", desc="Zombies take 25% less damage", pts=2, kind=7 },
    { id="starkiller", name="Starkiller Core", desc="Half points", pts=3, kind=7 },
    { id="ewok_snare", name="Ewok Snare", desc="No tactical grenade", pts=1, kind=8 },
    { id="dagobah", name="Dagobah Swamp", desc="You move slower", pts=2, kind=8 },
    { id="malachor", name="Malachor Ruin", desc="2 perks at most", pts=3, kind=8 },
    { id="rancor", name="Rancor Hide", desc="Melee does no damage", pts=1, kind=9 },
    { id="exogorth", name="Exogorth'S Maw", desc="The wall guns are shut", pts=2, kind=9 },
    { id="sith_eternal", name="Sith Eternal", desc="Every zombie sprints", pts=3, kind=9 },
    { id="probe_droid", name="Probe Droid", desc="3 seconds between rounds, not 10", pts=1, kind=10 },
    { id="carbonite", name="Carbonite Slab", desc="No armor", pts=2, kind=10 },
    { id="vader_grip", name="Vader'S Grip", desc="50 max health", pts=3, kind=10 },
    { id="spoiled_cider", name="Spoiled Cider", desc="Power-ups start blinking after 5 seconds instead of 15", pts=1, kind=11 },
    { id="wishbone", name="Wishbone", desc="1 hit in 4 from a zombie does double damage", pts=2, kind=11 },
    { id="empty_cornucopia", name="Empty Cornucopia", desc="You carry one gun fewer (1, or 2 with Mule Kick)", pts=3, kind=11 },
    { id="burnt_pie", name="Burnt Pie", desc="Fire and explosions do half damage to zombies", pts=1, kind=12 },
    { id="hungry_crows", name="Hungry Crows", desc="Every zombie hit costs 100 points", pts=2, kind=12 },
    { id="frostbite", name="Frostbitten Harvest", desc="Stand still over 2 seconds and you lose health until you move", pts=3, kind=12 },
    { id="full_belly", name="Full Belly", desc="No jumping", pts=1, kind=13 },
    { id="uninvited_guests", name="Uninvited Guests", desc="Zombies spawn twice as fast", pts=2, kind=13 },
    { id="fallow_field", name="Fallow Field", desc="The Pack-a-Punch machine is shut", pts=3, kind=13 },
  }
  local HOLO_TIER_REWARDS = {
    "Beskar Armor at every spawn, points x1.5",
    "Every gun at least Mythosaur rarity, points x2",
    "Kyber Overload: Pack-a-Punch level 6 at the machine, points x2.5",
    "Max Ammo for everyone at every round start",
    "Points x3",
    "Every gun counts as Kyber rarity (the top gun rarity, renamed from Relic)",
    "One free random perk at the start",
    "Workbench salvage x2",
    "One free self-revive per match",
    "Start with a Pack-a-Punched gun",
    "Points x3.5",
    "Field upgrade charges twice as fast",
    "One extra GobbleGum slot",
    "Perk machines cost half",
    "Every perk bought is permanent at once",
    "Doors cost half",
    "Ammo mods on every gun",
    "Points x4",
    "Free Mystery Box spin at each round start",
    "Infection builds half as fast (Turned)",
    "Death Machine for 20 s at each round start",
    "Revive teammates twice as fast",
    "Pack-a-Punch costs half",
    "+50 max health",
    "Points x4.5",
    "Instakill for the first 30 s of each round",
    "A wonder weapon at spawn",
    "Armor repairs itself between rounds",
    "Wunderfizz free once per round",
    "Points x5",
    "Your saber as melee",
    "Every gun bought at Pack-a-Punch level 6",
    "Shared squad points",
    "Double rank and battle pass XP",
    "\"Emperor's Champion\" title in the menu and on the HUD",
  }

  local function getAllPerks()
    local list = rawget(G, "BLACKWING_ALL_PERKS")
    if type(list) == "table" then return list end
    return {}
  end

  local function getPerkLevels()
    return {getDvar("bw_plv0", ""), getDvar("bw_plv1", ""), getDvar("bw_plv2", ""), getDvar("bw_plv3", ""), getDvar("bw_plv4", "")}
  end

  local function getPerkLevel(idx, levels)
    local chunk = math.floor(idx / 53)
    local offset = (idx % 53) + 1
    local s = levels and levels[chunk + 1] or getDvar("bw_plv" .. tostring(chunk), "")
    if #s >= offset then
      return tonumber(string.sub(s, offset, offset)) or 0
    end
    return 0
  end

  -- 11-28: bots need a free player slot, and a Zombies match keeps the party size it was created with (the bot
  -- test logged party_maxplayers=1 even after GSC raised it). Raise it here, at menu load, BEFORE a match exists.
  pcall(function()
    if (tonumber(getDvar("party_maxplayers", "1")) or 1) < 4 then
      setDvar("party_maxplayers", "4")
      log("computers: party_maxplayers raised to 4 at menu load (room for bots)")
    end
  end)
  local requestedPlayers = tonumber(getDvar("bw_max_players", "18"))
  local maxPlayersIdx = 4
  for i, count in ipairs(MAX_PLAYERS_OPTS) do
    if count == requestedPlayers then maxPlayersIdx = i; break end
  end
  local S = {
    enabled = tonumber(getDvar("bw_enabled", "1")) ~= 0,
    presetIdx = 1,
    xpMult = math.max(1, math.min(10, tonumber(getDvar("bw_xp_mult", "2")) or 2)),
    maxPlayersIdx = maxPlayersIdx,
    god = getDvar("bw_godmode", "0") == "1",
    ignore = getDvar("bw_ignoreme", "0") == "1",
    infAmmo = getDvar("bw_inf_ammo", "0") == "1",
    speedIdx = 1,   -- 11-29: real value read from bw_speed by M.syncFromDvars() right after pushAll
    forceJump = getDvar("bw_force_jump", "0") == "1",
    meleeWonder = getDvar("bw_melee_wonder", "1") ~= "0",
    knifeOnly = getDvar("bw_knife_only", "0") == "1",
    ggMode = tonumber(getDvar("bw_gungame", "0")) or 0,
    startPtsIdx = 1,   -- 11-29: real value read from bw_start_points by M.syncFromDvars()
    roundAmmo = getDvar("bw_round_ammo", "0") == "1",
    fastRegen = getDvar("bw_fast_regen", "0") == "1",
    relicBroke = getDvar("bw_relic_broke", "0") == "1",
    relicLowHp = getDvar("bw_relic_lowhp", "0") == "1",
    relicSlow = getDvar("bw_relic_slow", "0") == "1",
    perkKeep = getDvar("bw_perk_keep", "1") ~= "0",
    perkFree = getDvar("bw_perk_free", "0") == "1",
    heroIdx = math.max(0, tonumber(getDvar("bw_hero", "0")) or 0),
    heroGrp = math.max(0, tonumber(getDvar("bw_hero_grp", "0")) or 0),
    heroBond = getDvar("bw_hero_bond", "0") == "1",
    thirdPerson = getDvar("cg_thirdPerson", "0") == "1",
    puIdx = 1,
    papIdx = 3,
    rarIdx = 4,
    dmgIdx = 1,
    rjIdx = 2,
    bossIdx = 1,
    rapid = false,
    esp = false,
    infField = false,
    chain = false,
    pinata = false,
    oitc = false,
    sharp = false,
    freezeAll = false,
  }

  local function relicCount()
    return (S.relicBroke and 1 or 0) + (S.relicLowHp and 1 or 0) + (S.relicSlow and 1 or 0) + (S.knifeOnly and 1 or 0)
  end

  local function effectiveXp()
    return math.min(10, S.xpMult + relicCount())
  end

  local function applyMaxPlayersDvars()
    local mp = MAX_PLAYERS_OPTS[S.maxPlayersIdx] or 18
    setDvar("bw_max_players", tostring(mp))
    -- Avoid Dvar.SetDvarString on native integer/latched engine dvars (party_maxplayers / sv_maxclients / com_maxclients),
    -- which causes cod25-cod.exe+a914414 0xc0000005 crash on startup; set them only via console command when triggered in-menu.
    local eng = rawget(G, "Engine")
    local exec = field(eng, "ExecNow") or field(eng, "0xeb81a5136c5503e4")
    if type(exec) == "function" then
      pcall(exec, "set party_maxplayers " .. tostring(mp), 0)
      pcall(exec, "set sv_maxclients " .. tostring(mp), 0)
    end
  end

  -- ===== Character select data helpers =====
  -- Hero list = BLACKWING_ALL_HEROES (blackwing_heroes_data_post.lua). idx 0 = RANDOM / stock operator; entry position = idx + 1.
  local STOCK_HERO = { idx = 0, name = "None (Stock BO7 Operator)", cap = "STOCK", era = 0, img = "", side = "NEUTRAL", perk = "Standard Issue", desc = "no hero perk active", grp = 0 }

  local function heroAt(idx)
    local list = rawget(G, "BLACKWING_ALL_HEROES")
    if type(list) == "table" then
      local h = list[(tonumber(idx) or 0) + 1]
      if type(h) == "table" then return h end
    end
    return STOCK_HERO
  end

  -- A BO7 body is applied ONLY when the hero entry carries a verified bo7_skin ref. The BO3 zm_outbreak_hero_* exports
  -- (bo3_export) are not BO7-ready and are never applied or offered as skins.
  local function heroSkin(h)
    local s = h and h.bo7_skin
    if type(s) == "string" and s ~= "" then return s end
    return ""
  end

  -- 11-29 MENU FIX: pushAll only writes a dvar whose menu value changed since the last read/push (M.pushed).
  -- Before, every F7 open pushed ALL values, and S.speedIdx / S.startPtsIdx always started at 1, so opening F7 in a
  -- match reset bw_speed to 1.0 and bw_start_points to 0 and wiped the bw_native_modes presets.
  -- pushAll(true) = only remember the current values as "already in the dvars" (used by M.syncFromDvars).
  local function pushAll(baselineOnly)
    local P = M.pushed or {}
    M.pushed = P
    local function put(name, val)
      if P[name] ~= val then
        P[name] = val
        if not baselineOnly then setDvar(name, val) end
      end
    end
    put("bw_enabled", S.enabled and "1" or "0")
    put("bw_xp_mult", tostring(effectiveXp()))
    put("bw_godmode", S.god and "1" or "0")
    put("bw_ignoreme", S.ignore and "1" or "0")
    put("bw_inf_ammo", S.infAmmo and "1" or "0")
    put("bw_speed", SPEEDS[S.speedIdx] or "1.0")
    put("bw_force_jump", S.forceJump and "1" or "0")
    put("bw_melee_wonder", S.meleeWonder and "1" or "0")
    put("bw_knife_only", S.knifeOnly and "1" or "0")
    put("bw_gungame", tostring(S.ggMode))
    put("bw_start_points", tostring(START_PTS[S.startPtsIdx] or 0))
    put("bw_round_ammo", S.roundAmmo and "1" or "0")
    put("bw_fast_regen", S.fastRegen and "1" or "0")
    put("bw_relic_broke", S.relicBroke and "1" or "0")
    put("bw_relic_lowhp", S.relicLowHp and "1" or "0")
    put("bw_relic_slow", S.relicSlow and "1" or "0")
    put("bw_perk_keep", S.perkKeep and "1" or "0")
    put("bw_perk_free", S.perkFree and "1" or "0")
    put("bw_hero", tostring(S.heroIdx or 0))
    put("bw_hero_grp", tostring(S.heroGrp or 0))
    put("bw_hero_bond", S.heroBond and "1" or "0")
    put("bw_hero_skin", heroSkin(heroAt(S.heroIdx)))
    if not baselineOnly and not inMatch() then applyMaxPlayersDvars() end
  end

  -- 11-29 MENU FIX: read the live dvars into S (nearest option for speed / start points), then mark them as pushed.
  -- Runs at load and every time the menu opens. bw_xp_mult holds the TOTAL (base + relics, as effectiveXp() pushes
  -- it, or a native-mode preset), so the base S.xpMult = total - relics (no more double-counted relic bonus).
  M.syncFromDvars = function()
    local function near(list, v)
      v = tonumber(v)
      local best, bestD = 1, nil
      if v == nil then return best end
      for i, o in ipairs(list) do
        local d = math.abs((tonumber(o) or 0) - v)
        if bestD == nil or d < bestD then best, bestD = i, d end
      end
      return best
    end
    S.enabled = tonumber(getDvar("bw_enabled", "1")) ~= 0
    S.god = getDvar("bw_godmode", "0") == "1"
    S.ignore = getDvar("bw_ignoreme", "0") == "1"
    S.infAmmo = getDvar("bw_inf_ammo", "0") == "1"
    S.speedIdx = near(SPEEDS, getDvar("bw_speed", "1.0"))
    S.forceJump = getDvar("bw_force_jump", "0") == "1"
    S.meleeWonder = getDvar("bw_melee_wonder", "1") ~= "0"
    S.knifeOnly = getDvar("bw_knife_only", "0") == "1"
    S.ggMode = tonumber(getDvar("bw_gungame", "0")) or 0
    S.startPtsIdx = near(START_PTS, getDvar("bw_start_points", "0"))
    S.roundAmmo = getDvar("bw_round_ammo", "0") == "1"
    S.fastRegen = getDvar("bw_fast_regen", "0") == "1"
    S.relicBroke = getDvar("bw_relic_broke", "0") == "1"
    S.relicLowHp = getDvar("bw_relic_lowhp", "0") == "1"
    S.relicSlow = getDvar("bw_relic_slow", "0") == "1"
    S.perkKeep = getDvar("bw_perk_keep", "1") ~= "0"
    S.perkFree = getDvar("bw_perk_free", "0") == "1"
    S.heroIdx = math.max(0, tonumber(getDvar("bw_hero", "0")) or 0)
    S.heroGrp = math.max(0, tonumber(getDvar("bw_hero_grp", "0")) or 0)
    S.heroBond = getDvar("bw_hero_bond", "0") == "1"
    local total = math.max(1, math.min(10, tonumber(getDvar("bw_xp_mult", "2")) or 2))
    local rc = relicCount()
    -- keep the base we already have when it still gives this total (base 9 + 2 relics = 10 stays base 9)
    if math.min(10, (tonumber(S.xpMult) or 1) + rc) ~= total then
      S.xpMult = math.max(1, total - rc)
    end
    pushAll(true)
  end
  M.syncFromDvars()

  -- Used by the "Blackwing Station: Menu" tile (blackwing_menu_tile_post.lua) to open this menu from the Zombies list.
  M.openFromTile = function()
    M.open = true; M.tab = 1; M.sel = 1; M.scroll = 0; M.dirty = true
    pcall(M.syncFromDvars)
    pcall(pushAll)
  end

  local function sendCmd(cmd)
    M.cmdSeq = M.cmdSeq + 1
    setDvar("bw_cmd", cmd .. "|" .. tostring(M.cmdSeq))
  end

  local function requestComputers(count)
    if not inMatch() then
      setStatus("Load into a Zombies match before adding computer teammates.")
      return
    end
    count = tonumber(count) or 0
    if count ~= 1 then
      setStatus("Add computers one at a time with +1 Computer (up to 4).")
      return
    end
    -- 11-28 (smartbots): up to 4 at once; GSC publishes how many are alive in bw_comp_count and picks each one's
    -- hero from the list size we send here (bw_comp_hero_n)
    local have = tonumber(getDvar("bw_comp_count", "0")) or 0
    if have >= 250 then
      setStatus("250 computer teammates is the limit.")
      return
    end
    local heroList = rawget(G, "BLACKWING_ALL_HEROES")
    setDvar("bw_comp_hero_n", tostring(type(heroList) == "table" and #heroList or 1))
    -- 11-28: BO7 Zombies has no free player slot for a bot (party_maxplayers stays 1), but a friendly AI soldier
    -- isn't a player. Forge Tools (kronos\modsorge_tool) spawns one from its scr_gb_spawn dvar:
    -- "<type> friendly" puts it on the player's team (owner's test: O.S.C.A.R. spawned with a green bar).
    local kind = getDvar("bw_computer_kind", "")
    if kind == "" then kind = "oscar" end   -- owner's test: O.S.C.A.R. spawns on Mars; "soldier" did not
    setDvar("scr_gb_spawn", kind .. " friendly")
    log("computers: friendly AI requested via Forge scr_gb_spawn = " .. kind .. " friendly")
    setStatus("Computer teammate (" .. kind .. ") on the way. Needs Forge Tools on in the Kronos launcher.")
  end

  local function sendPerkCmd(cmd)
    M.perkCmdSeq = M.perkCmdSeq + 1
    local request = cmd .. "|" .. tostring(M.perkCmdSeq)
    setDvar("bw_perk_cmd", request)
    log("perks: sent " .. request)
    return request
  end

  local function applyPreset(idx)
    S.presetIdx = idx
    local p = PRESETS[idx]
    S.enabled = true
    S.xpMult = p.xp
    S.god = p.god == "1"
    S.infAmmo = p.inf == "1"
    S.forceJump = p.grav == "1"
    S.ggMode = p.gg
    S.startPtsIdx = p.sp
    S.fastRegen = p.regen == "1"
    for i, sp in ipairs(SPEEDS) do
      if sp == p.speed then S.speedIdx = i break end
    end
    pushAll()
    setStatus("Preset applied: " .. p.label)
  end

  local function buildPerkItems()
    local all = getAllPerks()
    local cat = PERK_CATS[M.perkCatIdx] or "All 215 Perks"
    local items = {
      { label = "Wunderfizz Random Perk (" .. tostring(#all) .. ")",
        desc = "Roll a random unowned perk from all " .. tostring(#all) .. " BO3 perks (1,500 Essence or FREE)",
        val = function() return S.perkFree and "[FREE]" or "1500 pts" end,
        act = function()
          if not inMatch() then setStatus("Load into a Zombies match first") return end
          sendPerkCmd("wunderfizz"); setStatus("Rolling Wunderfizz across all " .. tostring(#all) .. " perks...")
        end },
      { label = "Research Category (L/R)",
        desc = "Browse all 215 custom Blackwing perks. Left/Right filters by category or owned status.",
        val = function() return "< " .. cat .. " >" end,
        act = function(d)
          M.perkCatIdx = ((M.perkCatIdx - 1 + (d or 1)) % #PERK_CATS) + 1
          M.sel = 2; M.scroll = 0
          setStatus("Research Filter: " .. PERK_CATS[M.perkCatIdx])
        end },
      { label = "Give All BO7 Perks (Eternal)",
        desc = "Grants every stock BO7 perk on the map and makes them Eternal (kept on down)",
        val = function() return "[RUN]" end,
        act = function() if not inMatch() then setStatus("Load into a Zombies match first") return end; sendPerkCmd("all_bo7"); setStatus("Granting all BO7 Eternal Perks...") end },
      { label = "Keep Perks on Down (Eternal)",
        desc = "Automatically keeps both BO7 perks and your Blackwing perks when revived",
        val = function() return S.perkKeep and "ON" or "OFF" end,
        act = function() S.perkKeep = not S.perkKeep; pushAll(); setStatus("Keep Perks on Down: " .. (S.perkKeep and "ON" or "OFF")) end },
      { label = "Blackwing Perk Cost Mode",
        desc = "Switch between Legit Essence pricing (25% Blackwing discount) or FREE Sandbox mode",
        val = function() return S.perkFree and "FREE" or "Essence" end,
        act = function() S.perkFree = not S.perkFree; pushAll(); setStatus("Perk Cost Mode: " .. (S.perkFree and "FREE (Sandbox)" or "Essence (Legit)")) end },
      { label = "Buy / Upgrade ALL " .. tostring(#all) .. " Perks",
        desc = "Buys or upgrades every perk (tip: set Cost Mode to FREE for instant access!)",
        val = function() return getDvar("bw_perks_count", "0/" .. tostring(#all)) end,
        act = function() if not inMatch() then setStatus("Load into a Zombies match first") return end; sendPerkCmd("all_bw"); setStatus("Granting all " .. tostring(#all) .. " Blackwing perks...") end },
    }
    for _, pk in ipairs(all) do
      local lv = getPerkLevel(pk.idx)
      local show = false
      if cat == "All 215 Perks" then show = true
      elseif cat == "Owned Perks Only" then show = (lv > 0)
      else show = (pk.cat == cat) end
      if show then
        local pdef = pk
        items[#items + 1] = {
          label = pdef.name,
          icon = pdef.icon,
          iconTag = pdef.tag,
          iconRGB = pdef.rgb,
          blackwingPerk = true,
          desc = "Next upgrade: Lv." .. tostring(math.min(6, lv + 1)) .. " of 6. " .. pdef.desc .. "  [" .. pdef.cat .. "]",
          val = function()
            local clv = getPerkLevel(pdef.idx)
            if clv >= 6 then return "MAX Lv.6" end
            local price = S.perkFree and 0 or (clv == 0 and pdef.cost or math.floor(pdef.cost * 0.5 * (clv + 1)))
            if clv == 0 then
              return price == 0 and "FREE" or (tostring(price) .. " pts")
            end
            return "Lv." .. tostring(clv) .. (price == 0 and " (+Free)" or (" (+" .. tostring(price) .. ")"))
          end,
          act = function()
            if not inMatch() then setStatus("Load into a Zombies match first") return end
            sendPerkCmd("buy|" .. tostring(pdef.idx))
            setStatus("Purchasing " .. pdef.name .. "...")
          end
        }
      end
    end
    items[#items + 1] = {
      label = "Clear All Blackwing Perks",
      desc = "Resets all owned Blackwing custom perks back to 0",
      val = function() return "[RESET]" end,
      act = function() if not inMatch() then setStatus("Load into a Zombies match first") return end; sendPerkCmd("clear_bw"); setStatus("Cleared Blackwing Perks") end
    }
    return items
  end

  -- WEAPONS, BOSSES, PAP, RARITY, DAMAGE & ROUND JUMP lists
  -- BO7-native Zombies Wonder Weapons. Full names from the local BO7 script-bundle references.
  local WW_LIST = {
    { "sat_ww_raygun_mp", "Ray Gun" }, { "sat_ww_raygunmark2_mp", "Ray Gun Mark II" },
    { "sat_ww_firefly_zm", "Necrofluid Gauntlet (Firefly)" },
    { "sat_ww_hornet_zm", "Nekomancer (Hornet)" }, { "sat_ww_locust_zm", "Jotunn Star (Locust)" },
    { "sat_ww_mantis_zm", "Blundergat (Mantis)" }, { "sat_ww_ruby_zm", "LGM-1 (Ruby)" },
    { "sat_ww_scarab_zm", "Warden's Blight (Scarab)" },
  }
  local AR_LIST = {
    { "sat_ar_kite", "Kite AR" }, { "sat_ar_falcon", "Falcon AR" }, { "sat_ar_condor", "Condor AR" }, { "sat_ar_eagle", "Eagle AR" },
    { "sat_ar_albatross", "Albatross AR" }, { "sat_ar_kiwi", "Kiwi AR" }, { "sat_ar_macaw", "Macaw AR" }, { "sat_ar_vulture", "Vulture AR" },
    { "sat_dm_solomon", "Solomon Burst DMR" }, { "sat_dm_kara", "Kara DMR" }, { "sat_dm_samar", "Samar DMR" },
  }
  local GUN_LIST = {
    { "sat_sm_komodo", "Komodo SMG" }, { "sat_sm_stoat", "Stoat PPSh SMG" }, { "sat_sm_cobra", "Cobra SMG" }, { "sat_sm_bear", "Bear SMG" },
    { "sat_sm_hyena", "Hyena SMG" }, { "sat_sm_puma", "Puma SMG" }, { "sat_sh_akita", "Akita Auto Shotgun" }, { "sat_sh_shepherd", "Shepherd Shotgun" },
    { "sat_sh_husky", "Husky Shotgun" }, { "sat_lm_typhon", "Typhon 102-Rd LMG" }, { "sat_lm_hades", "Hades LMG" }, { "sat_lm_zeus", "Zeus LMG" },
    { "sat_sn_drake", "Drake Heavy Sniper" }, { "sat_sn_aden", "Aden Sniper" }, { "sat_pi_orion", "Orion Burst Pistol" },
    { "sat_pi_alcor", "Alcor Pistol" }, { "sat_sl_crossbow", "Explosive Crossbow" }, { "sat_la_fang", "Fang Launcher" },
  }
  local PAP_LIST = { { 1, "Pack-a-Punch I" }, { 2, "Pack-a-Punch II" }, { 3, "Pack-a-Punch III" }, { 4, "Pack-a-Punch IV" } }
  local RARITY_LIST = { { 1, "Uncommon (Green)" }, { 2, "Rare (Blue)" }, { 3, "Epic (Purple)" }, { 4, "Legendary (Gold)" }, { 5, "Ultra (Wonder)" } }
  local DMG_LIST = { { "1", "1x (Stock)" }, { "2", "2x Double" }, { "5", "5x Heavy" }, { "10", "10x Sith" }, { "100000", "Insta-Kill" } }
  local RJ_LIST = { 5, 10, 15, 20, 30, 50, 100 }
  local BOSS_LIST = {
    { "sat_spawner_zombie_callisto_hvt_zm", "Callisto HVT" },
    { "sat_spawner_zombie_callisto_boss_ob", "Callisto Boss" },
    { "sat_spawner_zombie_galileo_zm", "Galileo Elite" },
    { "sat_spawner_zombie_karkinos_hvt", "Karkinos HVT" },
    { "sat_spawner_zombie_neptune_zm", "Neptune Elite" },
    { "sat_spawner_zombie_hermes_zm", "Hermes" },
    { "sat_spawner_zombie_shade_zm", "Shade" },
  }
  M.wwIdx = M.wwIdx or 1
  M.arIdx = M.arIdx or 1
  M.gunIdx = M.gunIdx or 1
  local function cycle(idx, list, d)
    return ((idx - 1 + (d or 1)) % #list) + 1
  end

  local OUR_MAPS = {
    { 1000000300, "Blackwing Station: Outbreak" },
    { 1000000304, "Battlefront: Mustafar" },
    { 1000000308, "Harvest Feast (1621)" },
  }
  M.mapIdx = M.mapIdx or 1

  local TABS = {
    {
      name = "PLAY",
      items = {
        { label = "Our Maps (L/R Pick, Enter Launch)", desc = "Left/Right picks Blackwing Station, Mustafar, or Harvest Feast; click name / press Enter in lobby to launch!",
          val = function() return OUR_MAPS[M.mapIdx][2] end,
          act = function(d)
            if d == -1 or (d == 1 and M.lastWasRight) then
              M.mapIdx = cycle(M.mapIdx, OUR_MAPS, d)
              setStatus("Selected Map: " .. OUR_MAPS[M.mapIdx][2] .. " (click name / Enter in lobby to launch!)")
              return
            end
            if inMatch() then setStatus("Exit to Zombies lobby first to launch a new map") return end
            local pl = rawget(G, "Playlist")
            local doPl = field(pl, "DoPlaylistId")
            if type(doPl) == "function" then
              M.open = false; M.dirty = true
              pcall(doPl, OUR_MAPS[M.mapIdx][1])
            else
              setStatus("Open Zombies > Standard or Survival first, then launch!")
            end
          end },
        { label = "Blackwing Mod", desc = "Master switch for all Blackwing Station Outbreak features in BO7.",
          val = function() return S.enabled and "ON" or "OFF" end,
          act = function() S.enabled = not S.enabled; pushAll(); setStatus("Blackwing Mod: " .. (S.enabled and "ON" or "OFF")) end },
        { label = "Lobby Max Players", desc = "Set before starting a match. 24 and 32 are trial settings. The BOTS tab shows the slots available in the match.",
          val = function() return tostring(MAX_PLAYERS_OPTS[S.maxPlayersIdx] or 18) .. " Players" end,
          act = function(d)
            if inMatch() then setStatus("Set player slots from the Zombies lobby before starting a match.") return end
            S.maxPlayersIdx = cycle(S.maxPlayersIdx, MAX_PLAYERS_OPTS, d)
            applyMaxPlayersDvars()
            setStatus("Requested " .. tostring(MAX_PLAYERS_OPTS[S.maxPlayersIdx]) .. " player slots for the next match.")
          end },
        { label = "Mode Preset", desc = "One-click gameplay preset: Blackwing Outbreak, Standard BO7, Gun Gauntlet, Sith Overdrive, or Force Sandbox.",
          val = function() return PRESETS[S.presetIdx].label end,
          act = function(d) applyPreset(cycle(S.presetIdx, PRESETS, d)) end },
        { label = "Starting Points Bonus", desc = "Bonus Essence granted automatically at the start of every match.",
          val = function() return START_PTS_LABELS[S.startPtsIdx] or "Stock" end,
          act = function(d) S.startPtsIdx = cycle(S.startPtsIdx, START_PTS, d); pushAll(); setStatus("Starting Points: " .. START_PTS_LABELS[S.startPtsIdx]) end },
        { label = "HUD Style (L/R)", desc = "Blackwing HUD Styles mod (turn it on in the Kronos launcher): Black Ops 1/2/4/6/7, World at War, Infinite Warfare, WWII, Vanguard, MW Remastered, CS:GO, or the normal BO7 HUD.",
          val = function()
            local cur = getDvar("bw_hud_style", "")
            for i, st in ipairs(M.HUD_STYLES) do if st[1] == cur then return st[2] end end
            return "BO7 (normal)"
          end,
          act = function(d)
            local cur, at = getDvar("bw_hud_style", ""), 1
            for i, st in ipairs(M.HUD_STYLES) do if st[1] == cur then at = i end end
            at = at + ((d and d < 0) and -1 or 1)
            if at < 1 then at = #M.HUD_STYLES elseif at > #M.HUD_STYLES then at = 1 end
            setDvar("bw_hud_style", M.HUD_STYLES[at][1])
            log("hud style picked: " .. M.HUD_STYLES[at][1])
            setStatus("HUD Style: " .. M.HUD_STYLES[at][2])
          end },
        -- 11-29 PERK ICON SIZE: the same setting as the Settings page row (BLACKWING_QOL.rows, saved between restarts)
        { label = "Perk Icon Size (L/R)", desc = "Size of the perk icons in the bottom row: Tiny 70%, Small 85%, Normal 100%, Large 125%, Extra Large 150%. Saved; applies within 1 s.",
          val = function()
            local pct = M.perkScalePct and M.perkScalePct() or 100
            local Q = rawget(G, "BLACKWING_QOL")
            if type(Q) == "table" and type(Q.perkScaleNames) == "function" then
              for _, o in ipairs(Q.perkScaleNames()) do if tonumber(o[2]) == pct then return o[1] end end
            end
            return tostring(pct) .. "%"
          end,
          act = function(d)
            local Q = rawget(G, "BLACKWING_QOL")
            local steps = { 70, 85, 100, 125, 150 }
            local cur, at = (M.perkScalePct and M.perkScalePct() or 100), 3
            for i, v in ipairs(steps) do if v == cur then at = i end end
            at = at + ((d and d < 0) and -1 or 1)
            if at < 1 then at = #steps elseif at > #steps then at = 1 end
            if type(Q) == "table" and type(Q.setPerkScale) == "function" then
              Q.setPerkScale(steps[at])
            else
              setDvar("bw_perk_scale", tostring(steps[at]))
            end
            setStatus("Perk Icon Size: " .. tostring(steps[at]) .. "%")
          end },
        { label = "Camera View (1st / 3rd Person)", desc = "Switch between First-Person and Third-Person camera in Zombies.",
          val = function() return S.thirdPerson and "Third Person" or "First Person" end,
          act = function()
            S.thirdPerson = not S.thirdPerson
            setDvar("cg_thirdPerson", S.thirdPerson and "1" or "0")
            if inMatch() then sendCmd("thirdperson|" .. (S.thirdPerson and "1" or "0")) end
            setStatus("Camera: " .. (S.thirdPerson and "Third Person" or "First Person"))
          end },
        { label = "Round Ammo Refill (QoL)", desc = "Automatically refills your equipped weapon's ammo at the start of each new round.",
          val = function() return S.roundAmmo and "ON" or "OFF" end,
          act = function() S.roundAmmo = not S.roundAmmo; pushAll(); setStatus("Round Ammo Refill: " .. (S.roundAmmo and "ON" or "OFF")) end },
        { label = "Fast Health Regen (QoL)", desc = "Speeds up health regeneration between zombie hits.",
          val = function() return S.fastRegen and "ON" or "OFF" end,
          act = function() S.fastRegen = not S.fastRegen; pushAll(); setStatus("Fast Regen: " .. (S.fastRegen and "ON" or "OFF")) end },
        { label = "Wonder Weapon Melee Slot", desc = "Allows holding an extra weapon in the melee slot.",
          val = function() return S.meleeWonder and "ON" or "OFF" end,
          act = function() S.meleeWonder = not S.meleeWonder; pushAll(); setStatus("Wonder Melee Slot: " .. (S.meleeWonder and "ON" or "OFF")) end },
        { label = "Keep Perks on Down (Eternal)", desc = "Preserves both BO7 perks and your 215 Blackwing perks when revived.",
          val = function() return S.perkKeep and "ON" or "OFF" end,
          act = function() S.perkKeep = not S.perkKeep; pushAll(); setStatus("Keep Perks on Down: " .. (S.perkKeep and "ON" or "OFF")) end },
        -- 11-29 MAX ZOMBIES (BO3 option) -> dvar bw_max_zombies (zm_blackwing_enemies.gsc creates it at match start)
        { label = "Max Zombies", desc = "Zombies alive at once, like BO3: Default (BO7's own spawning) / 24 / 32 / 48 / 56 / 64. Below BO7's number the round spawner waits; above it Forge Tools tops the round up. Works in the match within a second.", directClick = true,
          val = function() return "[" .. (((M.maxZombies or 0) > 0) and tostring(M.maxZombies) or "DEFAULT") .. "]" end,
          act = function(d)
            local opts = { 0, 24, 32, 48, 56, 64 }
            local cur, nxt = M.maxZombies or 0, 0
            for i, v in ipairs(opts) do
              if v == cur then nxt = opts[((i - 1 + ((d == -1) and -1 or 1)) % #opts) + 1] end
            end
            M.maxZombies = nxt
            setStatus("Max Zombies: " .. (nxt > 0 and tostring(nxt) or "Default (BO7)"))
          end },
        { label = "Jump to Round (L/R Pick)", desc = "Left/Right picks target round (5..100), click row name or press Enter to jump immediately!",
          val = function() return "Round " .. tostring(RJ_LIST[S.rjIdx]) end,
          act = function(d)
            if d == -1 or (d == 1 and M.lastWasRight) then
              S.rjIdx = cycle(S.rjIdx, RJ_LIST, d); setStatus("Target Round: " .. tostring(RJ_LIST[S.rjIdx]) .. " (click name / Enter to jump)"); return
            end
            if not inMatch() then setStatus("Load into a Zombies match first") return end
            sendCmd("roundjump|" .. tostring(RJ_LIST[S.rjIdx])); setStatus("Jumping to Round " .. tostring(RJ_LIST[S.rjIdx]) .. "!")
          end },
        { label = "Skip +1 Round / +5 Rounds", desc = "Click name (or Enter) to skip +1 round; click > (or Right) to skip +5 rounds.",
          val = function() return M.lastWasRight and "[+5 RNDS]" or "[+1 RND]" end,
          act = function()
            if not inMatch() then setStatus("Load into a Zombies match first") return end
            if M.lastWasRight then sendCmd("skip5"); setStatus("Jumping +5 rounds...") else sendCmd("nextround"); setStatus("Advancing +1 round...") end
          end },
      }
    },
    {
      name = "HEROES",
      -- The HEROES tab is drawn as the era grid (VIEW B); this single row only keeps the tab non-empty.
      items = {
        { label = "Character Select", desc = "Pick an era on the left, then a hero. Arrow keys / D-pad browse, PgUp / PgDn change era, Enter picks.",
          val = function() return heroAt(S.heroIdx).name end,
          act = function() setStatus("Pick a hero from the era grid.") end },
      }
    },
    {
      name = "MODES",
      items = {
        { label = "Gun Gauntlet (19-Gun Ladder)", desc = "Advance through all 19 BO7 weapon tiers on kills (+10,000 Essence finish bonus)!",
          val = function() return GG_LABELS[S.ggMode + 1] or "OFF" end,
          act = function(d) S.ggMode = (S.ggMode + (d or 1)) % 3; pushAll(); setStatus("Gun Gauntlet: " .. GG_LABELS[S.ggMode + 1]) end },
        { label = "One in the Chamber", desc = "Party Mode: 1 bullet in the chamber — every zombie kill grants 1 bullet back!",
          val = function() return S.oitc and "ON" or "OFF" end,
          act = function()
            if not inMatch() then setStatus("Load into a Zombies match first") return end
            S.oitc = not S.oitc; sendCmd("op|mode_oitc"); setStatus("One in the Chamber: " .. (S.oitc and "ON" or "OFF"))
          end },
        { label = "Sharpshooter (Random Gun Cycle)", desc = "Party Mode: Cycles everyone's weapon automatically on a timer!",
          val = function() return S.sharp and "ON" or "OFF" end,
          act = function()
            if not inMatch() then setStatus("Load into a Zombies match first") return end
            S.sharp = not S.sharp; sendCmd("op|mode_sharp"); setStatus("Sharpshooter: " .. (S.sharp and "ON" or "OFF"))
          end },
        { label = "Knife Only Challenge (+1x XP)", desc = "Strips firearms so only melee weapons remain (+1x bonus Relic XP).",
          val = function() return S.knifeOnly and "ON" or "OFF" end,
          act = function() S.knifeOnly = not S.knifeOnly; pushAll(); setStatus("Knife Only: " .. (S.knifeOnly and "ON" or "OFF")) end },
        { label = "Start S.A.M. Mini-Challenge (45s)", desc = "BO7 S.A.M. Trial: Survive 45 seconds to earn +15,000 Essence + Max Ammo!",
          val = function() return "[START]" end,
          act = function() if not inMatch() then setStatus("Load into a Zombies match first") return end; sendCmd("sam_trial"); setStatus("S.A.M. Trial started! Survive 45s for +15,000 Essence + Max Ammo!") end },
        { label = "Start Horde Rush Challenge (60s)", desc = "Endurance Trial: Survive 60 seconds to earn +25,000 Essence + Max Ammo!",
          val = function() return "[RUSH]" end,
          act = function() if not inMatch() then setStatus("Load into a Zombies match first") return end; sendCmd("horde_rush"); setStatus("Horde Rush started! Survive 60s for +25,000 Essence!") end },
        { label = "Spawn Boss / HVT (L/R Pick)", desc = "Left/Right selects a BO7 Boss/HVT loaded on the current map; click name / Enter to spawn!",
          val = function() return BOSS_LIST[S.bossIdx][2] end,
          act = function(d)
            if d == -1 or (d == 1 and M.lastWasRight) then
              S.bossIdx = cycle(S.bossIdx, BOSS_LIST, d); setStatus("Boss/HVT: " .. BOSS_LIST[S.bossIdx][2] .. " (click name / Enter to spawn)"); return
            end
            if not inMatch() then setStatus("Load into a Zombies match first") return end
            sendCmd("spawn|" .. BOSS_LIST[S.bossIdx][1]); setStatus("Spawning " .. BOSS_LIST[S.bossIdx][2] .. " (if loaded on this map)...")
          end },
        { label = "Clear Spawned Bosses", desc = "Removes any custom bosses/enemies spawned via the menu.",
          val = function() return "[CLEAR]" end,
          act = function() if not inMatch() then setStatus("Load into a Zombies match first") return end; sendCmd("clearspawn"); setStatus("Cleared custom spawned enemies!") end },
      }
    },
    {
      name = "PERKS",
      dynamic = buildPerkItems,
    },
    {
      name = "WEAPONS",
      items = {
        { label = "Pack-a-Punch Held Gun (L/R)", desc = "Left/Right selects PaP Tier I-IV; click row name or press Enter to upgrade your held weapon!",
          val = function() return PAP_LIST[S.papIdx][2] end,
          act = function(d)
            if d == -1 or (d == 1 and M.lastWasRight) then
              S.papIdx = cycle(S.papIdx, PAP_LIST, d); setStatus("Selected " .. PAP_LIST[S.papIdx][2] .. " (click name / Enter to apply)"); return
            end
            if not inMatch() then setStatus("Load into a Zombies match first") return end
            sendCmd("devdo|pap " .. tostring(PAP_LIST[S.papIdx][1])); setStatus("Applying " .. PAP_LIST[S.papIdx][2] .. " to held weapon!")
          end },
        { label = "Weapon Rarity Upgrade (L/R)", desc = "Left/Right picks Uncommon -> Ultra rarity; click row name or press Enter to apply!",
          val = function() return RARITY_LIST[S.rarIdx][2] end,
          act = function(d)
            if d == -1 or (d == 1 and M.lastWasRight) then
              S.rarIdx = cycle(S.rarIdx, RARITY_LIST, d); setStatus("Selected " .. RARITY_LIST[S.rarIdx][2] .. " (click name / Enter to apply)"); return
            end
            if not inMatch() then setStatus("Load into a Zombies match first") return end
            sendCmd("devdo|rarity " .. tostring(RARITY_LIST[S.rarIdx][1])); setStatus("Upgraded held weapon to " .. RARITY_LIST[S.rarIdx][2] .. "!")
          end },
        { label = "Max Loadout (PaP III + Gold + Perks)", desc = "One-click God Loadout: Eternal BO7 Perks + Golden Armor + PaP III + Legendary Rarity + Full Ammo!",
          val = function() return "[MAX ALL]" end,
          act = function()
            if not inMatch() then setStatus("Load into a Zombies match first") return end
            sendPerkCmd("all_bo7"); sendCmd("armor|golden"); sendCmd("devdo|pap 3;rarity 4"); sendCmd("fullheal")
            setStatus("Applied PaP III + Legendary + Golden Armor + All Eternal BO7 Perks!")
          end },
        { label = "Wonder Weapon (L/R Pick)", desc = "Left/Right picks any of the 8 BO7 Wonder Weapons; click row name or press Enter to give!",
          val = function() return WW_LIST[M.wwIdx][2] end,
          act = function(d)
            if d == -1 or (d == 1 and M.lastWasRight) then
              M.wwIdx = cycle(M.wwIdx, WW_LIST, d); setStatus("Wonder Weapon: " .. WW_LIST[M.wwIdx][2] .. " (click name / Enter to give)"); return
            end
            if not inMatch() then setStatus("Load into a Zombies match first") return end
            sendCmd("give|" .. WW_LIST[M.wwIdx][1]); setStatus("Giving " .. WW_LIST[M.wwIdx][2] .. "...")
          end },
        { label = "Assault / Marksman Rifle (L/R)", desc = "Left/Right picks a BO7 Assault or Marksman Rifle; click row name or press Enter to give!",
          val = function() return AR_LIST[M.arIdx][2] end,
          act = function(d)
            if d == -1 or (d == 1 and M.lastWasRight) then
              M.arIdx = cycle(M.arIdx, AR_LIST, d); setStatus("Rifle: " .. AR_LIST[M.arIdx][2] .. " (click name / Enter to give)"); return
            end
            if not inMatch() then setStatus("Load into a Zombies match first") return end
            sendCmd("give|" .. AR_LIST[M.arIdx][1]); setStatus("Giving " .. AR_LIST[M.arIdx][2] .. "...")
          end },
        { label = "SMG / Shotgun / Heavy (L/R)", desc = "Left/Right picks a BO7 SMG, Shotgun, LMG, Sniper, Pistol, or Crossbow; Enter to give!",
          val = function() return GUN_LIST[M.gunIdx][2] end,
          act = function(d)
            if d == -1 or (d == 1 and M.lastWasRight) then
              M.gunIdx = cycle(M.gunIdx, GUN_LIST, d); setStatus("Weapon: " .. GUN_LIST[M.gunIdx][2] .. " (click name / Enter to give)"); return
            end
            if not inMatch() then setStatus("Load into a Zombies match first") return end
            sendCmd("give|" .. GUN_LIST[M.gunIdx][1]); setStatus("Giving " .. GUN_LIST[M.gunIdx][2] .. "...")
          end },
        { label = "Rapid Fire + Instant Reload", desc = "5x fire rate + instant sleight-of-hand reload speed!",
          val = function() return S.rapid and "ON" or "OFF" end,
          act = function()
            if not inMatch() then setStatus("Load into a Zombies match first") return end
            S.rapid = not S.rapid; sendCmd("rapid"); setStatus("Rapid Fire + Instant Reload: " .. (S.rapid and "ON" or "OFF"))
          end },
        { label = "Give Ray Gun / Mark II", desc = "Click name for Ray Gun, click > for Ray Gun Mark II.",
          val = function() return M.lastWasRight and "[MARK II]" or "[RAY GUN]" end,
          act = function()
            if not inMatch() then setStatus("Load into a Zombies match first") return end
            if M.lastWasRight then sendCmd("mark2"); setStatus("Giving Ray Gun Mark II...") else sendCmd("raygun"); setStatus("Giving Ray Gun...") end
          end },
        { label = "Refill All Ammo", desc = "Refills clip and reserve ammo for every player.",
          val = function() return "[AMMO]" end,
          act = function() if not inMatch() then setStatus("Load into a Zombies match first") return end; sendCmd("refill"); setStatus("Ammo refilled!") end },
      }
    },
    {
      name = "SANDBOX",
      items = {
        { label = "God Mode (Offline)", desc = "Invulnerability to all zombie and explosive damage.",
          val = function() return S.god and "ON" or "OFF" end,
          act = function() S.god = not S.god; pushAll(); setStatus("God Mode: " .. (S.god and "ON" or "OFF")) end },
        { label = "Invisible to Zombies", desc = "Zombies ignore you completely.",
          val = function() return S.ignore and "ON" or "OFF" end,
          act = function() S.ignore = not S.ignore; pushAll(); setStatus("Invisible: " .. (S.ignore and "ON" or "OFF")) end },
        { label = "Infinite Ammo", desc = "Bottomless reserve and magazine ammo.",
          val = function() return S.infAmmo and "ON" or "OFF" end,
          act = function() S.infAmmo = not S.infAmmo; pushAll(); setStatus("Infinite Ammo: " .. (S.infAmmo and "ON" or "OFF")) end },
        { label = "Golden Armor / 3 Armor Plates", desc = "Click name for Golden Armor (auto-regenerating plates!), click > for 3 standard plates.",
          val = function() return M.lastWasRight and "[3 PLATES]" or "[GOLDEN]" end,
          act = function()
            if not inMatch() then setStatus("Load into a Zombies match first") return end
            if M.lastWasRight then sendCmd("armor|plates"); setStatus("Equipped 3 Armor Plates!") else sendCmd("armor|golden"); setStatus("Toggled Golden Armor!") end
          end },
        { label = "Infinite Field Upgrade", desc = "Keeps your BO7 Field Upgrade constantly charged.",
          val = function() return S.infField and "ON" or "OFF" end,
          act = function()
            if not inMatch() then setStatus("Load into a Zombies match first") return end
            S.infField = not S.infField; sendCmd("op|fieldup"); setStatus("Infinite Field Upgrade: " .. (S.infField and "ON" or "OFF"))
          end },
        { label = "Weapon Damage Multiplier (L/R)", desc = "Scale all bullet/melee damage against zombies (1x, 2x, 5x, 10x, or Insta-Kill)!",
          val = function() return DMG_LIST[S.dmgIdx][2] end,
          act = function(d)
            S.dmgIdx = cycle(S.dmgIdx, DMG_LIST, d)
            if inMatch() then sendCmd("op|dmg|" .. DMG_LIST[S.dmgIdx][1]) end
            setStatus("Damage Multiplier: " .. DMG_LIST[S.dmgIdx][2])
          end },
        { label = "Zombie ESP (Through Walls)", desc = "Highlights all alive zombies through walls with a red Sith outline.",
          val = function() return S.esp and "ON" or "OFF" end,
          act = function()
            if not inMatch() then setStatus("Load into a Zombies match first") return end
            S.esp = not S.esp; sendCmd("op|esp"); setStatus("Zombie ESP: " .. (S.esp and "ON" or "OFF"))
          end },
        { label = "Chain-Reaction Explosive Kills", desc = "Slain zombies detonate and blast nearby zombies!",
          val = function() return S.chain and "ON" or "OFF" end,
          act = function()
            if not inMatch() then setStatus("Load into a Zombies match first") return end
            S.chain = not S.chain; sendCmd("op|chain"); setStatus("Chain-Reaction Kills: " .. (S.chain and "ON" or "OFF"))
          end },
        { label = "Kill Pinata (Extra Power-Ups)", desc = "Zombie kills have a high chance to burst out bonus power-up drops!",
          val = function() return S.pinata and "ON" or "OFF" end,
          act = function()
            if not inMatch() then setStatus("Load into a Zombies match first") return end
            S.pinata = not S.pinata; sendCmd("op|pinata"); setStatus("Kill Pinata: " .. (S.pinata and "ON" or "OFF"))
          end },
        { label = "Movement Speed / Low Gravity", desc = "Left/Right changes sprint speed (1.0x..2.5x); click name to toggle Force Jump Low Gravity.",
          val = function() return (SPEEDS[S.speedIdx] or "1.0") .. "x" .. (S.forceJump and " +JUMP" or "") end,
          act = function(d)
            if d == -1 or (d == 1 and M.lastWasRight) then
              S.speedIdx = cycle(S.speedIdx, SPEEDS, d); pushAll(); setStatus("Speed: " .. SPEEDS[S.speedIdx] .. "x"); return
            end
            S.forceJump = not S.forceJump; pushAll(); setStatus("Force Jump Low Gravity: " .. (S.forceJump and "ON" or "OFF"))
          end },
        { label = "Drop Power-Up (L/R Pick)", desc = "Left/Right picks any of 10 BO7 Power-Ups; click name / Enter to spawn it at your feet!",
          val = function() return POWERUP_LABELS[S.puIdx] or "Max Ammo" end,
          act = function(d)
            if d == -1 or (d == 1 and M.lastWasRight) then
              S.puIdx = cycle(S.puIdx, POWERUPS, d); setStatus("Power-Up: " .. POWERUP_LABELS[S.puIdx] .. " (click name / Enter to drop)"); return
            end
            if not inMatch() then setStatus("Load into a Zombies match first") return end
            sendCmd("pu|" .. POWERUPS[S.puIdx]); setStatus("Dropped " .. POWERUP_LABELS[S.puIdx] .. "!")
          end },
        { label = "+50K / +250K Essence", desc = "Click name for +50,000 Essence; click > for +250,000 Essence!",
          val = function() return M.lastWasRight and "[+250K]" or "[+50K]" end,
          act = function()
            if not inMatch() then setStatus("Load into a Zombies match first") return end
            if M.lastWasRight then sendCmd("points250k"); setStatus("+250,000 Essence added!") else sendCmd("points50k"); setStatus("+50,000 Essence added!") end
          end },
        { label = "Kill All / Freeze All Zombies", desc = "Click name to wipe all alive zombies; click > to freeze/unfreeze all zombies in place.",
          val = function() return M.lastWasRight and (S.freezeAll and "[UNFREEZE]" or "[FREEZE]") or "[NUKE ALL]" end,
          act = function()
            if not inMatch() then setStatus("Load into a Zombies match first") return end
            if M.lastWasRight then S.freezeAll = not S.freezeAll; sendCmd("devdo|freezeall"); setStatus("Freeze All Zombies: " .. (S.freezeAll and "ON" or "OFF"))
            else sendCmd("devdo|killall"); setStatus("Eliminated all currently spawned zombies!") end
          end },
      }
    },
    {
      name = "BOTS",
      items = {
        { label = "Smart Computers", desc = "The Bot Brain (zm_blackwing_botbrain.gsc) drives your computer teammates: real bot players get a gun, armor, perks, their hero, squads, follow and revive; zombie computers get squads and follow. ON by default; OFF leaves them to BO7's own AI.", directClick = true,
          val = function() return "[" .. ((M.smartComp == false) and "OFF" or "ON") .. "]" end,
          act = function()
            M.smartComp = (M.smartComp == false)
            setStatus("Smart Computers: " .. (M.smartComp and "ON" or "OFF"))
          end },
        { label = "Zombie Teammates", desc = "Friendly ZOMBIE computer teammates on top of the real bot players (Bot Brain, zm_blackwing_botbrain.gsc): OFF (default) / 4 / 8 / 16 / 24 / 48. Changes in the match take effect within a few seconds (more join, fewer are dismissed). Needs Forge Tools on.", directClick = true,
          val = function() return "[" .. (((M.zombTeam or 0) > 0) and tostring(M.zombTeam) or "OFF") .. "]" end,
          act = function()
            local opts = { 0, 4, 8, 16, 24, 48 }
            local cur, nxt = M.zombTeam or 0, 0
            for i, v in ipairs(opts) do if v == cur then nxt = opts[(i % #opts) + 1] end end
            M.zombTeam = nxt
            setStatus("Zombie Teammates: " .. (nxt > 0 and tostring(nxt) or "OFF"))
          end },
        { label = "Spawn +1 Computer", desc = "Adds one friendly computer teammate (up to 4) with a random Blackwing hero name. It follows you, fights, and revives you when you go down. Needs Forge Tools on.", directClick = true,
          val = function() return "[" .. tostring(tonumber(getDvar("bw_comp_count", "0")) or 0) .. "/250]" end,
          act = function() requestComputers(1) end },
        { label = "Regroup Computers", desc = "Teleports every computer teammate to you.", directClick = true,
          val = function() return "[REGROUP]" end,
          act = function()
            if not inMatch() then setStatus("Load into a Zombies match first") return end
            M.compCmdSeq = (M.compCmdSeq or 0) + 1
            setDvar("bw_comp_cmd", "regroup|" .. tostring(M.compCmdSeq))
            setStatus("Regrouping computer teammates on you.")
          end },
        { label = "Dismiss All Computers", desc = "Removes every computer teammate (friendlies only, not Forge enemies).", directClick = true,
          val = function() return "[DISMISS]" end,
          act = function()
            if not inMatch() then setStatus("Load into a Zombies match first") return end
            M.compCmdSeq = (M.compCmdSeq or 0) + 1
            setDvar("bw_comp_cmd", "dismiss|" .. tostring(M.compCmdSeq))
            setStatus("Dismissing all computer teammates.")
          end },
        { label = "Arm All Bots (Ray Gun Mk II)", desc = "Gives every computer teammate a Ray Gun Mark II!",
          val = function() return "[ARM BOTS]" end,
          act = function() if not inMatch() then setStatus("Load into a Zombies match first") return end; sendCmd("botmark2"); setStatus("Armed all Computer teammates with Ray Gun Mark II!") end },
        { label = "Heal & Refill Entire Squad", desc = "Restores full health and max ammo to you and all computer teammates.",
          val = function() return "[HEAL ALL]" end,
          act = function() if not inMatch() then setStatus("Load into a Zombies match first") return end; sendCmd("fullheal"); setStatus("Full Health + Max Ammo restored for squad!") end },
        { label = "Kick All Computers (Bots)", desc = "Removes every computer teammate from your match.",
          val = function() return "[KICK ALL]" end,
          act = function()
            if not inMatch() then setStatus("Open a match to remove computer teammates."); return end
            sendCmd("kickbots"); setStatus("Removed all Computer teammates.")
          end },
      }
    },
    {
      name = "RELICS",
      items = {
        { label = "Base Rank XP Multiplier", desc = "Base match XP multiplier (stacks with active Cursed Relics up to 10x).",
          val = function() return tostring(S.xpMult) .. "x" end,
          act = function(d) S.xpMult = ((S.xpMult - 1 + (d or 1)) % 10) + 1; pushAll(); setStatus("Total XP Mult: " .. effectiveXp() .. "x") end },
        { label = "Relic: Start Broke (+1x XP)", desc = "Start match with 0 Essence in exchange for +1x Rank XP.",
          val = function() return S.relicBroke and "ON" or "OFF" end,
          act = function() S.relicBroke = not S.relicBroke; pushAll(); setStatus("Start Broke: " .. (S.relicBroke and "ON" or "OFF") .. " (XP " .. effectiveXp() .. "x)") end },
        { label = "Relic: Glass Cannon 75HP (+1x XP)", desc = "Caps max health at 75 HP in exchange for +1x Rank XP.",
          val = function() return S.relicLowHp and "ON" or "OFF" end,
          act = function() S.relicLowHp = not S.relicLowHp; pushAll(); setStatus("Glass Cannon: " .. (S.relicLowHp and "ON" or "OFF") .. " (XP " .. effectiveXp() .. "x)") end },
        { label = "Relic: Heavy Boots 0.85x (+1x XP)", desc = "Reduces base move speed to 0.85x in exchange for +1x Rank XP.",
          val = function() return S.relicSlow and "ON" or "OFF" end,
          act = function() S.relicSlow = not S.relicSlow; pushAll(); setStatus("Heavy Boots: " .. (S.relicSlow and "ON" or "OFF") .. " (XP " .. effectiveXp() .. "x)") end },
        { label = "Relic: Knife Only (+1x XP)", desc = "Melee-only survival challenge for +1x Rank XP.",
          val = function() return S.knifeOnly and "ON" or "OFF" end,
          act = function() S.knifeOnly = not S.knifeOnly; pushAll(); setStatus("Knife Only: " .. (S.knifeOnly and "ON" or "OFF") .. " (XP " .. effectiveXp() .. "x)") end },
        { label = "Total Effective XP", desc = "Combined Base XP + Relic Bonus.",
          val = function() return tostring(effectiveXp()) .. "x (" .. relicCount() .. " relics)" end,
          act = function() setStatus("Active Relics: " .. relicCount() .. " | Effective XP: " .. effectiveXp() .. "x") end },
        { label = "Career: Active Hero", desc = "Currently equipped Star Wars Hero & Signature Perk.",
          val = function() return heroAt(S.heroIdx).name end,
          act = function() setStatus("Switch heroes anytime in the HEROES tab!") end },
        { label = "Career: Owned Perks", desc = "Blackwing custom perks owned in the current match.",
          val = function() return getDvar("bw_perks_count", "0/215") end,
          act = function() setStatus("All 215 Blackwing custom perks are in the PERKS tab (Lv.1-Lv.6).") end },
        { label = "Career: Milestones Done", desc = "Persistent milestones: 50/150/500 kills, Round 10, Round 20, Gun Gauntlet.",
          val = function() return getDvar("bw_ch_done", "0/6") end,
          act = function() setStatus("Milestones: 50/150/500 kills, R10, R20, Gauntlet") end },
        { label = "Career: Total Kills", desc = "Lifetime Blackwing Zombies kills saved across sessions.",
          val = function() return getDvar("bw_total_kills", "0") end,
          act = function() setStatus("Saved automatically to kronos\\IO\\blackwing_challenges") end },
        { label = "Career: Best / Total Rounds", desc = "Highest round survived and total rounds cleared.",
          val = function() return "Best R" .. getDvar("bw_best_round", "0") .. " (" .. getDvar("bw_total_rounds", "0") .. " tot)" end,
          act = function() setStatus("Matches Played: " .. getDvar("bw_matches", "0") .. " | Gauntlet Wins: " .. getDvar("bw_gg_finishes", "0")) end },
        { label = "Close Blackwing Menu", desc = "Close the Blackwing Station menu (or right-click / Esc).",
          val = function() return "[CLOSE]" end,
          act = function() M.open = false; M.dirty = true end },
      }
    },
  }

  local function relicPointsNow()
    local points, count = 0, 0
    for _, h in ipairs(HOLOCRONS) do
      if getDvar("outbreak_relic_" .. h.id, "0") == "1" then points = points + h.pts; count = count + 1 end
    end
    return points, count
  end

  local function holocronSelected(h)
    return getDvar("outbreak_relic_" .. h.id, "0") == "1"
  end

  local function setHolocronSelected(h, enabled)
    setDvar("outbreak_relic_" .. h.id, enabled and "1" or "0")
    M.dirty = true
  end

  M.holocrons = {
    items = HOLOCRONS, rewards = HOLO_TIER_REWARDS,
    selected = holocronSelected, select = setHolocronSelected, points = relicPointsNow,
  }

  local function buildRelicItems()
    local base = TABS[8].baseItems or {}
    local items = {}
    for _, item in ipairs(base) do items[#items + 1] = item end
    local points, count = relicPointsNow()
    local tier = math.min(#HOLO_TIER_REWARDS, math.floor(points / 3))
    local nextReward = HOLO_TIER_REWARDS[tier + 1] or "All currently defined holocron reward tiers are reached"
    items[#items + 1] = {
      label = "HOLOCRONS: " .. tostring(points) .. " POINTS / TIER " .. tostring(tier) .. " OF " .. #HOLO_TIER_REWARDS,
      desc = tostring(count) .. " selected holocrons. Preview the next Cursed reward every 3 points. Next: " .. nextReward .. ".",
      val = function() return tostring(points) .. " pts / " .. tostring(count) .. " selected" end,
      act = function() setStatus("Cursed Holocrons: " .. points .. " points, Tier " .. tier .. "/" .. #HOLO_TIER_REWARDS .. ". Next reward: " .. nextReward) end,
    }
    for _, source in ipairs(HOLOCRONS) do
      local h = source
      local rarity = ({ "GRIM", "SINISTER", "WICKED" })[h.pts] or "HOLOCRON"
      local map = h.kind <= 3 and "BLACKWING" or (h.kind <= 6 and "MUSTAFAR" or (h.kind <= 10 and "MAP 5" or "HARVEST FEAST"))
      items[#items + 1] = {
        label = map .. " / " .. rarity .. " / " .. h.name,
        icon = "bw_holo_" .. h.id, iconTag = rarity, iconRGB = h.pts == 1 and 0x38bdf8 or (h.pts == 2 and 0xa855f7 or 0xff7628), showIcon = true, directClick = true,
        desc = h.desc .. "  |  " .. rarity .. " curse: +" .. h.pts .. " tier point(s). Click to toggle this holocron.",
        val = function() return holocronSelected(h) and ("ON / +" .. h.pts .. " pts") or ("OFF / +" .. h.pts .. " pts") end,
        act = function()
          local enabled = not holocronSelected(h)
          setHolocronSelected(h, enabled)
          local points = relicPointsNow()
          setStatus(h.name .. (enabled and " ON" or " OFF") .. " | " .. points .. " points")
        end,
      }
    end
    for n, reward in ipairs(HOLO_TIER_REWARDS) do
      local required = n * 3
      items[#items + 1] = {
        label = "TIER " .. tostring(n) .. " REWARD: " .. string.upper(reward),
        desc = "Preview the Cursed holocron reward at " .. required .. " points.",
        val = function() return points >= required and "REACHED" or ("" .. required .. " pts") end,
        act = function() setStatus("Tier " .. n .. " at " .. required .. " points: " .. reward) end,
      }
    end
    return items
  end

  TABS[8].baseItems = TABS[8].items
  TABS[8].items = nil
  TABS[8].dynamic = buildRelicItems

  local function currentItems()
    local tb = TABS[M.tab]
    if tb.dynamic then return tb.dynamic() end
    return tb.items
  end

  -- 11-29 NATIVE PAGES: blackwing_native_pages_post.lua shows these rows inside BO7's own Settings lists and runs the
  -- SAME F7 items (item.act / item.val) and helpers, so no menu logic is copied. Read-only references; F7 is unchanged.
  M.TABS = TABS
  M.S = S
  M.lists = { SPEEDS = SPEEDS, MAX_PLAYERS_OPTS = MAX_PLAYERS_OPTS, GG_LABELS = GG_LABELS, START_PTS = START_PTS,
    START_PTS_LABELS = START_PTS_LABELS, POWERUPS = POWERUPS, POWERUP_LABELS = POWERUP_LABELS, PRESETS = PRESETS,
    WW_LIST = WW_LIST, AR_LIST = AR_LIST, GUN_LIST = GUN_LIST, PAP_LIST = PAP_LIST, RARITY_LIST = RARITY_LIST,
    DMG_LIST = DMG_LIST, RJ_LIST = RJ_LIST, BOSS_LIST = BOSS_LIST }
  M.api = { setStatus = setStatus, pushAll = pushAll, sendCmd = sendCmd, sendPerkCmd = sendPerkCmd,
    requestComputers = requestComputers, applyPreset = applyPreset, applyMaxPlayersDvars = applyMaxPlayersDvars,
    inMatch = inMatch, getDvar = getDvar, setDvar = setDvar, effectiveXp = effectiveXp, relicCount = relicCount,
    heroAt = heroAt }

  local function dropHudBar()
    if M.hudBar then pcall(function() M.hudBar:closeTree() end) end
    M.hudBar = nil; M.hudRoot = nil; M.lastHudStr = nil
  end

  local function dropUI()
    if M.panel then pcall(function() M.panel:closeTree() end) end
    M.panel = nil; M.listView = nil; M.heroView = nil; M.rows = {}; M.tabEls = {}; M.eraEls = {}; M.gridEls = {}
    M.descTitle = nil; M.statusText = nil; M.careerText = nil; M.hintText = nil
    M.hBigImg = nil; M.hName = nil; M.hMeta = nil; M.hPerk = nil; M.hDesc = nil; M.hBondTxt = nil; M.hPageTxt = nil
    M.root = nil
  end
  M.drop = function() dropUI(); dropHudBar() end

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

  local function label(parent, font, size, rgb, align, l, r, t, b, text)
    local e = LUI.UIStyledText.new()
    e:SetAnchorsAndPosition(0, 1, 0, 1, l, r, t, b)
    if font then pcall(function() e:SetFont(font) end) end
    pcall(function() e:SetFontSize(size) end)
    pcall(function() e:SetAlignment(align) end)
    e:SetRGB(rgb)
    pcall(function() e:setText(text or "") end)
    parent:addElement(e)
    return e
  end

  -- 11-28 (owner: "the og perks are still big ... shrink them"): BO7's own perk row (widget id "perkcontainer",
  -- found the way Gauty's custom_perks finds it) scaled to half so its icons match the Blackwing bar.
  local NATIVE_PERK_SCALE = -0.5   -- SetScale takes scale - 1 (as bo3_hud does): -0.5 = half size
  M.HUD_STYLES = { { "", "BO7 (normal)" }, { "t5", "Black Ops 1" }, { "t6", "Black Ops 2" }, { "t4", "World at War" },
    { "t8", "Black Ops 4" }, { "t10", "Black Ops 6" }, { "t11", "Black Ops 7 (Blackwing)" }, { "iw7", "Infinite Warfare" },
    { "s2", "WWII" }, { "s4", "Vanguard" }, { "h1", "MW Remastered" }, { "csgo", "CS:GO" } }
  local function shrinkNativePerks(root)
    if not root then return end
    local node = M.nativePerkNode
    if node then
      local okP, parent = pcall(function() return node:getParent() end)
      if not okP or parent == nil then node = nil; M.nativePerkNode = nil end
    end
    if not node then
      M.nativePerkSearchWait = (M.nativePerkSearchWait or 0) - 1
      if M.nativePerkSearchWait > 0 then return end
      M.nativePerkSearchWait = 20
      local queue, seen, i = { root }, {}, 1
      while i <= #queue and i <= 20000 do
        local n = queue[i]; i = i + 1
        if n ~= nil and not seen[n] then
          seen[n] = true
          local okId, id = pcall(function() return n.id end)
          if okId and id == "perkcontainer" then node = n; break end
          local okF, child = pcall(function() return n:getFirstChild() end)
          local guard = 0
          while okF and child and guard < 256 do
            queue[#queue + 1] = child; guard = guard + 1
            local okN, nx = pcall(function() return child:getNextSibling() end)
            if not okN then break end
            child = nx
          end
        end
      end
      if node then
        M.nativePerkNode = node
        log("perk HUD: found BO7 perkcontainer, shrinking it")
      end
    end
    if node and M.nativePerkScaled ~= node then
      local ok = pcall(function() node:SetScale(NATIVE_PERK_SCALE, 0) end)
      if ok then M.nativePerkScaled = node end
    end
  end

  -- 11-29 PERK ICON SIZE (owner: "an option for perk icon smaller or bigger"): Settings row / F7 item pick 70 / 85 /
  -- 100 / 125 / 150 % (bw_perk_scale, saved by blackwing_qol_post.lua + zm_blackwing_qol.gsc). Size and spacing are
  -- multiplied; the row stays one centred line as wide as the 100 % row at most (bigger icons wrap only past that, so
  -- they never run off the screen); icons up to 100 % keep the top at y 948, bigger ones grow upward so the bottom edge
  -- stays where today's row ends (y 996, above the bottom of the screen and BO7's own HUD). The level badge scales too.
  local function perkScalePct()
    local Q = rawget(G, "BLACKWING_QOL")
    if type(Q) == "table" and type(Q.perkScale) == "function" then
      local ok, v = pcall(Q.perkScale)
      if ok and tonumber(v) then return tonumber(v) end
    end
    local v = tonumber(getDvar("bw_perk_scale", "100")) or 100
    if v < 50 or v > 200 then v = 100 end
    return v
  end
  -- layout for n icons at pct %: { size, step, cols, top, badge, font, tagFont, boxes = { { l, t, r, b }, ... } }
  local function perkRowLayout(n, pct)
    local sc = (tonumber(pct) or 100) / 100
    -- 11-29 (all-perks test, 230 icons covered the screen): past 40 perks the icons shrink to 70 % at most and the wall
    -- stops at 3 rows along the bottom; what does not fit becomes one "+N more" tile (L.shown / L.more)
    local many = (tonumber(n) or 0) > 40
    if many and sc > 0.7 then sc = 0.7 end
    local step, size, cols = 51, 48, 34   -- 11-28 (owner): same size as BO7's own perk icons (~48 px at 1080p)
    local maxW = cols * step              -- the 100 % row's width (never wider, so it stays on screen)
    local bottom = 948 + size             -- the 100 % row's bottom edge (y 996)
    local s2 = math.max(8, math.floor(size * sc + 0.5))
    local st2 = math.max(s2 + 1, math.floor(step * sc + 0.5))
    local c2 = math.max(1, math.floor(maxW / st2))
    local lift = math.max(0, s2 - size)   -- bigger than 100 %: move up only as much as the icon grew
    local L = { size = s2, step = st2, cols = c2, top = 948 - lift, bottom = bottom,
      badge = math.max(8, math.floor(16 * sc + 0.5)), font = math.max(6, math.floor(11 * sc + 0.5)),
      tagFont = math.max(5, math.floor(6 * sc + 0.5)), boxes = {} }
    step, size, cols = st2, s2, c2
    L.shown, L.more = n, 0
    if many and n > cols * 3 then
      L.shown = cols * 3 - 1
      L.more = n - L.shown
      n = cols * 3
    end
    for i = 1, n do
      local col = (i - 1) % cols
      local row = math.floor((i - 1) / cols)
      local rowCount = math.min(cols, n - row * cols)
      local ix = math.floor((1920 - rowCount * step) / 2) + col * step
      local iy = 948 - row * step
      iy = iy - lift
      L.boxes[i] = { ix, iy, ix + size, iy + size }
    end
    return L
  end
  M.perkRowLayout = perkRowLayout
  M.perkScalePct = perkScalePct

  -- 11-29: true while BO7's pause menu (and its popups like Leave Match) is up: our perk wall / computer cards sit at
  -- priority 900+ above every menu, so they are hidden then. The same checks other mods use: Engine.IsPaused,
  -- CoD.GetPauseMenuFromCurrentContext + LUI.FlowManager.IsInStack, IsInStack of the pause / scoreboard menus by name.
  local PAUSE_MENUS = { "MPPauseMenu", "ZMPauseMenu", "SPPauseMenu", "ZMScoreboardMenu", "MPScoreboardMenu" }
  local function uiCovered()
    local eng = rawget(G, "Engine")
    local paused = field(eng, "IsPaused")
    if type(paused) == "function" then
      local ok, v = pcall(paused)
      if ok and v then return true end
    end
    local flow = field(rawget(G, "LUI"), "FlowManager")
    local inStack = field(flow, "IsInStack")
    if type(inStack) ~= "function" then return false end
    local getPause = field(rawget(G, "CoD"), "GetPauseMenuFromCurrentContext")
    if type(getPause) == "function" then
      local okm, menu = pcall(getPause)
      if okm and menu ~= nil then
        local oks, v = pcall(inStack, menu)
        if oks and v == true then return true end
      end
    end
    if type(hashName) == "function" then
      for _, nm in ipairs(PAUSE_MENUS) do
        local okh, h = pcall(hashName, nm)
        if okh and h ~= nil then
          local oks, v = pcall(inStack, h)
          if oks and v == true then return true end
        end
      end
    end
    return false
  end
  local function coverLayers()
    local hide = uiCovered()
    local a = hide and 0 or 1
    if M.coverAlpha ~= a then
      M.coverAlpha = a
      if hide then log("HUD: pause / popup open - perk wall and computer cards hidden") end
    end
    if M.hudBar then pcall(function() M.hudBar:SetAlpha(a) end) end
    if M.compHud then pcall(function() M.compHud:SetAlpha(a) end) end
  end
  M.uiCovered = uiCovered

  local function refreshPerksHud()
    if not inMatch() then
      if M.hudBar then dropHudBar() end
      return
    end
    local hIdx = S.heroIdx or 0
    local levels = getPerkLevels()
    -- GSC publishes recent owned perks as idx:level pairs. Use that list to
    -- put recent purchases first, then append every other owned custom perk.
    local recent = getDvar("bw_perks_hud", "")
    -- 11-28: BO7's own perks the player owns (GSC bw_sync_perks_hud writes "id,id,"), drawn in this bar at the
    -- same size as ours (owner: "make them all the same size")
    local stockOwned = getDvar("bw_stock_owned", "")
    local pct = perkScalePct()
    local key = recent .. "|" .. table.concat(levels, "|") .. "|h" .. tostring(hIdx) .. "|s" .. stockOwned .. "|z" .. tostring(pct)
    local scr = getScreen()
    -- 11-28: BO7's perk icons stay at their own size now; ours were grown to match instead of shrinking theirs
    if not scr then
      if M.lastHudDebugState ~= "no-root" then log("perk HUD: waiting for LUI root") end
      M.lastHudDebugState = "no-root"
      return
    end
    if M.hudBar and M.hudRoot == scr and M.lastHudStr == key then return end
    dropHudBar()
    local all = getAllPerks()
    local list, seen = {}, {}
    local byIdx = {}
    for _, pk in ipairs(all) do
      byIdx[tonumber(pk.idx)] = pk
    end
    for idx, lv in string.gmatch(recent, "(%d+):(%d+)") do
      local n = tonumber(idx)
      local pk = byIdx[n]
      if pk and not seen[n] then
        list[#list + 1] = { pk = pk, lv = tonumber(lv) or 1 }
        seen[n] = true
      end
    end
    for _, pk in ipairs(all) do
      local idx = tonumber(pk.idx)
      local lv = getPerkLevel(idx, levels)
      if lv > 0 then
        if seen[idx] then
          for _, it in ipairs(list) do
            if tonumber(it.pk.idx) == idx then it.lv = lv; break end
          end
        else
          list[#list + 1] = { pk = pk, lv = lv }
          seen[idx] = true
        end
      end
    end
    local stockList = {}
    for entry in string.gmatch(stockOwned, "([^,]+)") do
      local sid, slv = string.match(entry, "^([^:]+):?(%d*)$")
      sid = sid or entry
      slv = tonumber(slv) or 1
      local icon = "bw_stock_" .. sid   -- our own same-style badge (imagesw_stock_<id>.png); BO7's icon names drew white
      local short = string.upper(string.gsub(string.gsub(sid, "^specialty_", ""), "_", " "))
      stockList[#stockList + 1] = { pk = { icon = (icon ~= "" and icon or nil), tag = string.sub(short, 1, 6), rgb = 0x1f6feb }, lv = slv }
    end
    if #stockList > 0 then
      for _, it in ipairs(list) do stockList[#stockList + 1] = it end
      list = stockList
    end
    local debugState = "catalog=" .. tostring(#all) .. " visible=" .. tostring(#list) .. " recent_chars=" .. tostring(#recent) .. " bo7=" .. tostring(#stockOwned > 0 and select(2, string.gsub(stockOwned, ",", ",")) or 0)
    if M.lastHudDebugState ~= debugState then
      M.lastHudDebugState = debugState
      log("perk HUD sync: " .. debugState)
    end
    if #list == 0 and hIdx <= 0 then return end
    local ok, err = pcall(function()
      local font = makeFont()
      local bar = LUI.UIElement.new()
      M.hudBar = bar
      pcall(function() bar:SetHandleMouse(false) end)
      pcall(function() bar:setPriority(900) end)
      bar:SetAnchorsAndPosition(0, 1, 0, 1, 0, 1920, 0, 1080)
      scr:addElement(bar)
      local x = 0
      -- Draw active BO3 Hero Portrait + Signature Perk badge first!
      if hIdx > 0 then
        local allH = (rawget(G, "BLACKWING_ALL_HEROES") or {})
        local curH = allH[hIdx + 1]
        if curH then
          local hw = 196
          x = 36
          rect(bar, 0x050912, 0.90, x, x + hw, 765, 809)
          rect(bar, 0xe8611a, 0.95, x, x + hw, 765, 768)
          local hm = (curH.img and curH.img ~= "") and getMat(curH.img) or nil
          if hm then
            local himg = LUI.UIImage.new()
            himg:SetAnchorsAndPosition(0, 1, 0, 1, x + 4, x + 42, 769, 807)
            himg:setImage(hm, 0)
            bar:addElement(himg)
          end
          label(bar, font, 12, 0xffd24d, 0, x + 48, x + hw - 4, 770, 787, tostring(curH.cap or curH.name))
          label(bar, font, 11, 0x55ff88, 0, x + 48, x + hw - 4, 788, 805, tostring(curH.perk or "Signature Perk"))
        end
      end
      local LY = perkRowLayout(#list, pct)
      local size, bs = LY.size, LY.badge
      if M.lastPerkScaleLog ~= pct then
        M.lastPerkScaleLog = pct
        local K = rawget(G, "KRONOS")
        if type(K) == "table" and type(K.log) == "function" then
          pcall(K.log, "blackwing perks: icon scale " .. string.format("%.2f", pct / 100) .. " (size " .. tostring(LY.size) .. " px, row y " ..
            tostring(LY.top) .. ") step " .. tostring(LY.step) .. ", " .. tostring(LY.cols) .. " per line, " .. tostring(#list) .. " icons")
        end
      end
      for i, it in ipairs(list) do
        if i > (LY.shown or #list) then break end
        local ix, iy = LY.boxes[i][1], LY.boxes[i][2]
        local mat = it.pk.icon and getMat(it.pk.icon) or nil
        if mat then
          local pic = LUI.UIImage.new()
          pic:SetAnchorsAndPosition(0, 1, 0, 1, ix, ix + size, iy, iy + size)
          pic:setImage(mat, 0)
          bar:addElement(pic)
        else
          rect(bar, it.pk.rgb or 0xd81b28, 0.95, ix, ix + size, iy, iy + size)
          label(bar, font, LY.tagFont, 0xffffff, 1, ix, ix + size, iy + math.floor(size / 12 + 0.5), iy + math.floor(size * 22 / 48 + 0.5), tostring(it.pk.tag or "BW"))
        end
        if it.lv > 1 then
          rect(bar, 0xffd269, 0.95, ix + size - bs, ix + size, iy + size - bs, iy + size)
          label(bar, font, LY.font, 0x111111, 1, ix + size - bs, ix + size, iy + size - bs, iy + size, tostring(it.lv))
        end
      end
      if (LY.more or 0) > 0 and LY.boxes[LY.shown + 1] then
        local mx, my = LY.boxes[LY.shown + 1][1], LY.boxes[LY.shown + 1][2]
        rect(bar, 0x050912, 0.92, mx, mx + size, my, my + size)
        label(bar, font, math.max(8, LY.font), 0xffd269, 1, mx, mx + size, my + math.floor(size / 4), my + size - math.floor(size / 4), "+" .. tostring(LY.more))
      end
      M.hudBar = bar
      M.hudRoot = scr
      M.lastHudStr = key
      if M.coverAlpha == 0 then pcall(function() bar:SetAlpha(0) end) end
    end)
    if not ok then
      dropHudBar()
      if M.lastHudError ~= tostring(err) then
        M.lastHudError = tostring(err)
        log("perk HUD error: " .. M.lastHudError)
      end
    end
  end

  -- 11-28 (smartbots): computer teammate scorecards, stacked above the hero badge (x 36, cards end at y 761).
  -- GSC (zm_blackwing_computers.gsc bw_comp_publish) writes bw_comp_hud = "slot,hero,kills,revives,secs,hp,maxhp;..."
  local function dropCompHud()
    if M.compHud then pcall(function() M.compHud:closeTree() end) end
    M.compHud = nil; M.compHudRoot = nil; M.compHudStr = nil
  end

  local dropBeforeComp = M.drop
  M.drop = function() if dropBeforeComp then dropBeforeComp() end; dropCompHud() end

  local function refreshComputersHud()
    if not inMatch() then
      if M.compHud then dropCompHud() end
      return
    end
    -- 11-29 ZOMBIE TEAMMATES option -> dvar bw_zomb_team (the brain creates it at match start; Lua cannot create dvars)
    pcall(function()
      local want = tostring(M.zombTeam or 0)
      if getDvar("bw_zomb_team", "") ~= want then setDvar("bw_zomb_team", want) end
      local smart = (M.smartComp == false) and "0" or "1"
      if getDvar("bw_bb_smart", "") ~= smart then setDvar("bw_bb_smart", smart) end
    end)
    -- 11-29 MAX ZOMBIES option -> dvar bw_max_zombies (0 = Default; the enemies GSC creates the dvar at match start)
    pcall(function()
      local want = tostring(M.maxZombies or 0)
      if getDvar("bw_max_zombies", "") ~= want then setDvar("bw_max_zombies", want) end
    end)
    local data = getDvar("bw_comp_hud", "")
    local scr = getScreen()
    if not scr then return end
    -- 11-28 (owner: "break the scoreboard up", like BO3's squads of 4): one squad of 4 cards at a time, flipping to the
    -- next squad every ~5 s (this runs every 250 ms, so 20 ticks)
    M.compTick = (M.compTick or 0) + 1
    local nCards = 0
    for _ in string.gmatch(data, ";") do nCards = nCards + 1 end
    local squads = math.max(1, math.ceil(nCards / 4))
    local page = math.floor(M.compTick / 20) % squads
    -- 11-29 (Bot Brain, zm_blackwing_botbrain.gsc): bw_bb_hud = "slot,prof,spent,stuck,deaths,revives;..." (empty while the
    -- brain is off), bw_bb_pn = profile initials "R,V,E,C"
    local bbData = getDvar("bw_bb_hud", "")
    -- 11-29 squads (zm_blackwing_botbrain.gsc): bw_bb_squads = "1:C1,P1,C2;2:C3,..." (squad 1 = you + 3), real bots in
    -- bw_bb_pbots = "n,hero,kills,revs,secs,hp,mx;". Empty while the brain is off = the old pages of 4 by slot.
    local sqData = getDvar("bw_bb_squads", "")
    local pbData = getDvar("bw_bb_pbots", "")
    local sqList = {}
    for grp in string.gmatch(sqData, "([^;]+)") do
      local num, members = string.match(grp, "^(%d+):(.*)$")
      if num then
        local g = { n = tonumber(num) or (#sqList + 1), keys = {} }
        for k in string.gmatch(members, "([^,]+)") do g.keys[#g.keys + 1] = k end
        sqList[#sqList + 1] = g
      end
    end
    if #sqList > 0 then
      squads = #sqList
      page = math.floor(M.compTick / 20) % squads
    end
    local key = data .. "|p" .. tostring(page) .. "|" .. bbData .. "|" .. sqData .. "|" .. pbData
    if M.compHud and M.compHudRoot == scr and M.compHudStr == key then return end
    dropCompHud()
    local cards = {}
    for slot, hero, kills, revs, secs, hp, mx in string.gmatch(data, "(%d+),(%d+),(%-?%d+),(%-?%d+),(%-?%d+),(%-?%d+),(%-?%d+);") do
      cards[#cards + 1] = { slot = tonumber(slot) or 1, hero = tonumber(hero) or 1, kills = tonumber(kills) or 0,
        revs = tonumber(revs) or 0, secs = tonumber(secs) or 0, hp = tonumber(hp) or 0, mx = tonumber(mx) or 1 }
    end
    M.compHudStr = key
    M.compHudRoot = scr
    if #cards == 0 and getDvar("bw_bb_pbots", "") == "" then return end
    local bb, bbInit = {}, {}
    for ini in string.gmatch(getDvar("bw_bb_pn", ""), "([^,]+)") do bbInit[#bbInit + 1] = ini end
    for bs, bp, bsp, bst, bd in string.gmatch(bbData, "(%d+),(%d+),(%-?%d+),(%-?%d+),(%-?%d+),%-?%d+;") do
      bb[tonumber(bs) or 0] = { p = bbInit[tonumber(bp) or 0] or "", spent = tonumber(bsp) or 0, stuck = tonumber(bst) or 0, dead = tonumber(bd) or 0 }
    end
    table.sort(cards, function(a, b) return a.slot < b.slot end)
    local shown = {}
    local squadText
    if #sqList > 0 then
      local byKey = {}
      for _, c in ipairs(cards) do byKey["C" .. tostring(c.slot)] = c end
      local nReal = 0
      for slot, hero, kills, revs, secs, hp, mx in string.gmatch(pbData, "(%d+),(%d+),([%-%?%d]+),(%-?%d+),(%-?%d+),(%-?%d+),(%-?%d+);") do
        nReal = nReal + 1
        byKey["P" .. slot] = { slot = tonumber(slot) or 1, real = true, hero = tonumber(hero) or 1, kills = tonumber(kills) or 0,
          revs = tonumber(revs) or 0, secs = tonumber(secs) or 0, hp = tonumber(hp) or 0, mx = tonumber(mx) or 1 }
      end
      local g = sqList[page + 1]
      for _, k in ipairs(g.keys) do if byKey[k] then shown[#shown + 1] = byKey[k] end end
      squadText = "SQUAD " .. tostring(g.n) .. "/" .. tostring(#sqList) .. ((g.n == 1) and "  YOU + " .. tostring(#shown) or "") ..
        "  (" .. tostring(#cards + nReal) .. " computers" .. ((nReal > 0) and (", " .. tostring(nReal) .. " real") or "") .. ")"
    else
      for i = page * 4 + 1, math.min(#cards, page * 4 + 4) do shown[#shown + 1] = cards[i] end
      squadText = (squads > 1) and ("SQUAD " .. tostring(page + 1) .. "/" .. tostring(squads) .. "  (" .. tostring(#cards) .. " computers)") or nil
    end
    cards = shown
    local ok, err = pcall(function()
      local font = makeFont()
      local box = LUI.UIElement.new()
      M.compHud = box
      pcall(function() box:SetHandleMouse(false) end)
      pcall(function() box:setPriority(901) end)
      box:SetAnchorsAndPosition(0, 1, 0, 1, 0, 1920, 0, 1080)
      scr:addElement(box)
      local x, hw = 36, 196
      if squadText then
        local ht = 765 - (#cards + 1) * 48 + 20
        rect(box, 0x050912, 0.88, x, x + hw, ht, ht + 24)
        label(box, font, 12, 0x55ff88, 0, x + 6, x + hw - 4, ht + 4, ht + 20, squadText)
      end
      for i, c in ipairs(cards) do
        local top = 765 - i * 48
        local h = heroAt(c.hero)
        -- 11-29 (Operators page FOR: COMPUTER N, blackwing_operators_grid_post.lua): a hero picked for this computer
        local pk = c.real and 0 or (tonumber(getDvar("bw_comp_pick_" .. tostring(c.slot), "")) or 0)
        if pk >= 1 then
          local ph = heroAt(pk)
          local pn = getDvar("bw_comp_pick_name_" .. tostring(c.slot), "")
          h = { img = ph.img, name = ph.name, cap = (pn ~= "" and pn) or ph.cap or ph.name }
        end
        rect(box, 0x050912, 0.88, x, x + hw, top, top + 44)
        rect(box, 0x2f9e44, 0.95, x, x + hw, top, top + 3)
        local hm = (h.img and h.img ~= "") and getMat(h.img) or nil
        if hm then
          local himg = LUI.UIImage.new()
          himg:SetAnchorsAndPosition(0, 1, 0, 1, x + 4, x + 42, top + 4, top + 42)
          himg:setImage(hm, 0)
          box:addElement(himg)
        else
          rect(box, 0x1f6feb, 0.9, x + 4, x + 42, top + 4, top + 42)
          label(box, font, 12, 0xffffff, 1, x + 4, x + 42, top + 14, top + 32, (c.real and "P" or "C") .. tostring(c.slot))
        end
        label(box, font, 12, 0xffd24d, 0, x + 48, x + hw - 4, top + 4, top + 20, tostring(h.cap or h.name or "COMPUTER"))
        local mins = math.floor(c.secs / 60)
        local s = c.secs - mins * 60
        local t = tostring(mins) .. ":" .. (s < 10 and "0" or "") .. tostring(s)
        local line2 = "K " .. tostring(c.kills) .. "   R " .. tostring(c.revs) .. "   " .. t
        local bc = (not c.real) and bb[c.slot] or nil
        if bc then
          line2 = "K " .. tostring(c.kills) .. " R " .. tostring(c.revs) .. " $" .. tostring(bc.spent) .. " S" .. tostring(bc.stuck) .. " D" .. tostring(bc.dead) .. (bc.p ~= "" and (" [" .. bc.p .. "]") or "")
        end
        label(box, font, 10, 0xffffff, 0, x + 48, x + hw - 4, top + 20, top + 33, line2)
        local frac = c.hp / math.max(1, c.mx)
        if frac > 1 then frac = 1 end
        if frac < 0 then frac = 0 end
        local bl, br = x + 48, x + hw - 6
        rect(box, 0x333333, 0.9, bl, br, top + 35, top + 40)
        if frac > 0 then
          rect(box, frac > 0.35 and 0x55ff88 or 0xff4444, 0.95, bl, bl + math.floor((br - bl) * frac), top + 35, top + 40)
        end
      end
    end)
    if not ok then
      dropCompHud()
      M.compHudStr = data
      if M.lastCompHudError ~= tostring(err) then
        M.lastCompHudError = tostring(err)
        log("computer HUD error: " .. M.lastCompHudError)
      end
    end
  end

  -- Separate stock-Wunderfizz shop: a full-screen icon grid, independent of the main Blackwing menu.
  local FIZZ_GRID = { x = 78, y = 166, cols = 22, rows = 11, w = 78, h = 71, gx = 2, gy = 3 }
  local function closeFizzShop()
    if M.fizzPanel then pcall(function() M.fizzPanel:closeTree() end) end
    M.fizzPanel = nil; M.fizzRoot = nil; M.fizzOpen = false; M.lastFizzKey = nil
    M.fizzEntries = nil
    M.fizzQueue = nil
  end

  local function fizzItems(stock)
    local out, available = {}, {}
    for id, price, owned in string.gmatch(stock, "([%w_]+):(%d+):([01])") do
      available[id] = { cost = tonumber(price), owned = owned == "1" }
    end
    for _, pk in ipairs(rawget(G, "BLACKWING_BO7_PERKS") or {}) do
      local state = available[pk.id]
      if state then
        out[#out + 1] = {
          nativeId = pk.id, icon = getDvar("bw_fizz_icon_" .. pk.id, pk.stockIcon or pk.icon), fallbackIcon = pk.icon,
          name = pk.name, desc = pk.desc,
          cost = state.cost, owned = state.owned, rgb = 0xffd269,
        }
      end
    end
    local all = getAllPerks()
    for _, pk in ipairs(all) do
      if pk.codClassic then out[#out + 1] = pk end
    end
    for _, pk in ipairs(all) do
      if not pk.codClassic then out[#out + 1] = pk end
    end
    out[#out + 1] = { random = true, name = "Random Perk", tag = "RANDOM", cost = 1500, rgb = 0xffa52a }
    return out
  end

  local function fizzPrice(pk, level, free)
    if pk.owned or level >= 6 or free then return 0 end
    if level == 0 then return pk.cost end
    return math.floor(pk.cost * 0.5 * (level + 1))
  end

  local function renderFizzShop()
    if not M.fizzOpen then return end
    local scr = getScreen()
    if not scr then return end
    local levels = getPerkLevels()
    local stock = getDvar("bw_fizz_stock", "")
    local essence = getDvar("bw_fizz_essence", "-")
    local balance = tonumber(essence)
    local free = getDvar("bw_perk_free", "0") == "1"
    local statusActive = M.status ~= "" and M.ms < M.statusUntil
    local key = table.concat(levels, "|") .. "|" .. stock .. "|" .. essence .. "|" .. tostring(free) .. "|" .. tostring(M.fizzSel) .. "|" .. tostring(M.status) .. "|" .. tostring(statusActive)
    if M.fizzPanel and M.fizzRoot == scr and M.lastFizzKey == key then return true end
    if M.fizzPanel then pcall(function() M.fizzPanel:closeTree() end) end
    local panel = LUI.UIElement.new()
    M.fizzPanel = panel
    pcall(function() panel:SetHandleMouse(true) end)
    pcall(function() panel:setPriority(1000) end)
    panel:SetAnchorsAndPosition(0, 1, 0, 1, 0, 1920, 0, 1080)
    scr:addElement(panel)
    rect(panel, 0x020611, 0.96, 40, 1880, 38, 1042)
    rect(panel, 0x172747, 0.98, 40, 1880, 38, 148)
    rect(panel, 0xff7628, 1, 40, 1880, 145, 149)
    local font = makeFont()
    label(panel, font, 34, 0xffd24d, 0, 68, 900, 54, 100, "BLACKWING WONDERFIZZ")
    local entries = fizzItems(stock)
    label(panel, font, 17, 0xffffff, 2, 1000, 1846, 66, 98, tostring(#entries - 1) .. " PERKS  |  ESSENCE " .. essence)
    local selected = entries[math.max(1, math.min(#entries, M.fizzSel or 1))]
    local lv = selected and selected.idx ~= nil and getPerkLevel(selected.idx, levels) or 0
    local price = selected and fizzPrice(selected, lv, free) or 0
    local status
    if selected.random then
      status = "Random Blackwing perk  |  " .. (price == 0 and "Free" or tostring(price) .. " Essence")
    else
      local source = selected.nativeId and "BO7" or (selected.codClassic and "CLASSIC COD" or "BLACKWING")
      local purchase = price == 0 and "Free" or tostring(price) .. " Essence"
      if selected.owned then
        purchase = "Owned"
      elseif lv >= 6 then
        purchase = "Max level"
      elseif lv > 0 then
        purchase = "Lv." .. lv .. " to Lv." .. (lv + 1) .. "  |  " .. purchase
      end
      status = source .. "  |  " .. selected.name .. "  |  " .. purchase .. "  |  " .. (selected.desc or "")
    end
    label(panel, font, 15, 0xc8d8f0, 0, 70, 1848, 112, 142, status)
    for i, pk in ipairs(entries) do
      local z = i - 1
      local col = z % FIZZ_GRID.cols
      local row = math.floor(z / FIZZ_GRID.cols)
      local x = FIZZ_GRID.x + col * (FIZZ_GRID.w + FIZZ_GRID.gx)
      local y = FIZZ_GRID.y + row * (FIZZ_GRID.h + FIZZ_GRID.gy)
      local ownLv = pk.idx ~= nil and getPerkLevel(pk.idx, levels) or 0
      local cost = fizzPrice(pk, ownLv, free)
      local rgb = pk.rgb or 0xffa52a
      local isSel = i == M.fizzSel
      rect(panel, isSel and 0xff7628 or 0x0d1421, isSel and 0.98 or 0.92, x, x + FIZZ_GRID.w, y, y + FIZZ_GRID.h)
      rect(panel, rgb, isSel and 1 or 0.62, x, x + FIZZ_GRID.w, y, y + 3)
      local mat = (pk.icon and getMat(pk.icon)) or (pk.fallbackIcon and getMat(pk.fallbackIcon))
      if mat then
        local image = LUI.UIImage.new()
        image:SetAnchorsAndPosition(0, 1, 0, 1, x + 19, x + 59, y + 6, y + 46)
        image:setImage(mat, 0)
        panel:addElement(image)
      else
        rect(panel, rgb, 0.95, x + 19, x + 59, y + 6, y + 46)
        label(panel, font, 8, 0xffffff, 1, x + 19, x + 59, y + 17, y + 38, tostring(pk.tag or "BW"))
      end
      local name = pk.nativeId and pk.name or tostring(pk.tag or pk.name or "PERK")
      label(panel, font, 8, 0xffffff, 1, x + 2, x + FIZZ_GRID.w - 2, y + 47, y + 58, name)
      local priceText = cost == 0 and "FREE" or tostring(cost)
      if pk.owned then
        priceText = "OWNED"
      elseif ownLv >= 6 then
        priceText = "MAX"
      elseif ownLv > 0 then
        priceText = "Lv" .. ownLv .. " / " .. priceText
      end
      local priceColor = balance and cost > balance and 0xffad8f or 0xffd24d
      label(panel, font, 8, priceColor, 1, x + 2, x + FIZZ_GRID.w - 2, y + 58, y + 69, priceText)
      if ownLv >= 6 then rect(panel, 0xffd24d, 0.95, x + 4, x + FIZZ_GRID.w - 4, y + FIZZ_GRID.h - 3, y + FIZZ_GRID.h) end
    end
    rect(panel, 0x172747, 0.98, 40, 1880, 1008, 1042)
    local footer = statusActive and (M.status .. "  |  CLICK A PERK TO BUY  |  ARROWS + ENTER: SELECT / BUY  |  ESC / F7: CLOSE") or "CLICK A PERK TO BUY  |  ARROWS + ENTER: SELECT / BUY  |  ESC / F7: CLOSE"
    label(panel, font, 14, 0xffffff, 0, 68, 1845, 1014, 1038, footer)
    M.fizzEntries = entries
    M.fizzRoot = scr
    M.lastFizzKey = key
    return true
  end

  local function refreshFizzShop()
    local ok, rendered = pcall(renderFizzShop)
    if not ok or not rendered then
      closeFizzShop()
      if not ok then log("Wunderfizz grid error: " .. tostring(rendered)) end
      return false
    end
    return true
  end

  local function openFizzShop()
    if M.fizzOpen then return true end
    M.fizzOpen = true
    M.fizzSel = 1
    M.lastFizzKey = nil
    if not refreshFizzShop() then return false end
    M.open = false
    dropUI()
    log("opened full perk grid from Wunderfizz use key")
    return true
  end

  local function advanceFizzQueue()
    if M.fizzPending then
      if getDvar("bw_fizz_ack", "") == M.fizzPending.request then
        M.fizzPending = nil
      elseif M.ms >= M.fizzPending.untilMs then
        M.fizzPending = nil
        M.fizzQueue = nil
        if M.fizzOpen then setStatus("No purchase response from BO7. Try the perk again.") end
        return
      else
        return
      end
    end
    if not M.fizzOpen or not M.fizzQueue or #M.fizzQueue == 0 then return end
    local nextBuy = table.remove(M.fizzQueue, 1)
    M.fizzPending = { request = sendPerkCmd(nextBuy.command), untilMs = M.ms + 3000 }
    if not nextBuy.waited then setStatus("Buying " .. nextBuy.name .. "...") end
  end

  local function buyFizzSelection()
    local items = M.fizzEntries or {}
    local selected = items[math.max(1, math.min(#items, M.fizzSel or 1))]
    if not selected then return end
    local command
    if selected.random then
      command = "fizzroll"
    elseif selected.nativeId then
      if selected.owned then
        setStatus("You already own " .. selected.name)
        return
      end
      command = "fizzstock|" .. selected.nativeId
    else
      command = "fizzbuy|" .. tostring(selected.idx)
    end
    M.fizzQueue = M.fizzQueue or {}
    if #M.fizzQueue >= 16 then
      setStatus("Wait for the pending purchases to finish.")
      return
    end
    M.fizzQueue[#M.fizzQueue + 1] = { command = command, name = selected.name, waited = M.fizzPending ~= nil }
    advanceFizzQueue()
    M.lastFizzKey = nil
  end
  local dropAllUi = M.drop
  M.drop = function() if dropAllUi then dropAllUi() end; closeFizzShop() end

  -- Era + portrait grid helpers for the HEROES tab (738 heroes across 9 eras from blackwing_heroes_data_post.lua)
  M.heroEra = M.heroEra or 1
  M.heroPage = M.heroPage or 0
  M.heroCur = M.heroCur or 1
  local GRID_COLS, GRID_ROWS = 8, 3
  local GRID_PER_PAGE = GRID_COLS * GRID_ROWS -- 24 portraits per page

  local function getHeroEras()
    return rawget(G, "BLACKWING_HERO_ERAS") or {
      { id = 0, name = "RANDOM" }, { id = 1, name = "CALL OF DUTY" }, { id = 2, name = "THE OLD REPUBLIC" },
      { id = 3, name = "THE CLONE WARS" }, { id = 4, name = "REIGN OF THE EMPIRE" }, { id = 5, name = "AGE OF REBELLION" },
      { id = 6, name = "THE NEW REPUBLIC" }, { id = 7, name = "RISE OF THE FIRST ORDER" }, { id = 8, name = "HOLIDAY" },
    }
  end

  local function getAllHeroes()
    local list = rawget(G, "BLACKWING_ALL_HEROES")
    if type(list) == "table" and #list > 0 then return list end
    return { STOCK_HERO }
  end

  -- Heroes of one era, sorted by name (variants of the same character sit together). Cached per hero table.
  local function heroesInEra(eraIdx)
    local eras = getHeroEras()
    local eraObj = eras[eraIdx] or eras[1]
    local all = getAllHeroes()
    if M.heroEraCacheSrc ~= all then M.heroEraCacheSrc = all; M.heroEraCache = {} end
    local cached = M.heroEraCache[eraObj.id]
    if not cached then
      cached = {}
      for _, h in ipairs(all) do
        if h.era == eraObj.id then cached[#cached + 1] = h end
      end
      table.sort(cached, function(a, b)
        local an, bn = string.upper(a.name or ""), string.upper(b.name or "")
        if an ~= bn then return an < bn end
        return (a.idx or 0) < (b.idx or 0)
      end)
      if #cached == 0 then cached[1] = all[1] end
      M.heroEraCache[eraObj.id] = cached
    end
    return cached, eraObj.name
  end

  -- Move the era/page/cursor to the currently selected hero (used when the HEROES tab opens).
  local function heroJumpToSelected()
    local eras = getHeroEras()
    local h = heroAt(S.heroIdx)
    for ei, er in ipairs(eras) do
      if er.id == h.era then
        local list = heroesInEra(ei)
        for pos, e in ipairs(list) do
          if e.idx == h.idx then
            M.heroEra = ei; M.heroCur = pos; M.heroPage = math.floor((pos - 1) / GRID_PER_PAGE)
            return
          end
        end
      end
    end
    M.heroEra = 1; M.heroCur = 1; M.heroPage = 0
  end

  local function selectHeroEntry(h)
    if not h then return end
    S.heroIdx = h.idx or 0
    S.heroGrp = h.grp or 0
    pushAll()
    local body = (heroSkin(h) ~= "") and ("BO7 body: " .. heroSkin(h)) or "no matching BO7 body - plays as your stock BO7 operator"
    setStatus("Selected " .. tostring(h.name) .. " - " .. tostring(h.perk) .. " active; " .. body)
  end

  -- Keyboard / controller browsing for the HEROES tab. Returns true when the key was used (caller refreshes the UI).
  -- Left/Right (A/D): previous/next hero, rolling into the neighbouring era at the ends. Up/Down (W/S): one grid row.
  -- PgUp/PgDn: previous/next era. Enter/Space/A-button: pick the highlighted hero.
  local function heroKeyNav(kn, bn)
    local eras = getHeroEras()
    local list = heroesInEra(M.heroEra)
    local cur = math.max(1, math.min(#list, M.heroCur or 1))
    if kn == "leftarrow" or kn == "left" or kn == "a" or bn == "left" or bn == "dpad_left" then
      cur = cur - 1
      if cur < 1 then
        M.heroEra = ((M.heroEra - 2) % #eras) + 1
        list = heroesInEra(M.heroEra); cur = #list
      end
    elseif kn == "rightarrow" or kn == "right" or kn == "d" or bn == "right" or bn == "dpad_right" then
      cur = cur + 1
      if cur > #list then
        M.heroEra = (M.heroEra % #eras) + 1
        list = heroesInEra(M.heroEra); cur = 1
      end
    elseif kn == "uparrow" or kn == "up" or kn == "w" or bn == "up" or bn == "dpad_up" then
      cur = math.max(1, cur - GRID_COLS)
    elseif kn == "downarrow" or kn == "down" or kn == "s" or bn == "down" or bn == "dpad_down" then
      cur = math.min(#list, cur + GRID_COLS)
    elseif kn == "pgup" then
      M.heroEra = ((M.heroEra - 2) % #eras) + 1
      list = heroesInEra(M.heroEra); cur = 1
    elseif kn == "pgdn" then
      M.heroEra = (M.heroEra % #eras) + 1
      list = heroesInEra(M.heroEra); cur = 1
    elseif kn == "enter" or kn == "return" or kn == "kp_enter" or kn == "space" or bn == "primary" then
      selectHeroEntry(list[cur])
      return true
    else
      return false
    end
    M.heroCur = cur
    M.heroPage = math.floor((cur - 1) / GRID_PER_PAGE)
    return true
  end

  -- Shared layout constants (1920x1080 LUI units) used by both buildUI and QueueMouseInput hit-testing.
  local MAX_ROWS = 12
  local UI = {
    X0 = 80, Y0 = 48, W = 1120,
    ROW_H = 32, HEADER_H = 124, FOOTER_H = 44,
    LEFT_W = 540, SPLIT_X = 330,
    TAB_X0 = 24, TAB_W = 112, TAB_GAP = 6, TAB_T = 78, TAB_B = 110,
    -- BO3 Character Select Grid coordinates (inside panel p)
    ERA_X = 20, ERA_W = 176, ERA_Y0 = 156, ERA_H = 34,
    GRID_X0 = 208, GRID_Y0 = 156, CELL_W = 66, CELL_H = 92, CELL_GAP_X = 4, CELL_GAP_Y = 8,
    DOS_X = 776,
  }
  UI.H = UI.HEADER_H + 34 + (MAX_ROWS * UI.ROW_H) + UI.FOOTER_H + 18

  -- True ONLY after the player selects Zombies in the BO7 frontend (false on CoD HQ / MP / Campaign and false in-match).
  local function inZombiesFrontend()
    if inMatch() then return false end
    local modes = rawget(G, "GameModesUtils")
    if type(modes) == "table" and type(hashName) == "function" then
      local okH, hk = pcall(hashName, "0x589367a5b3c4aa7f")
      local active = okH and hk and modes[hk]
      if type(active) == "function" then
        local ok, v = pcall(active)
        if ok then return v == true end
      end
    end
    local state = rawget(G, "LUMEN_ZM_LOCAL_START")
    if type(state) == "table" and state.context == true then return true end
    return false
  end

  local refreshUI

  -- Secondary native button listener (BO7 button_action = 0xe7eefe998522ec88); primary mouse handling is in hookMouseInput.
  local function clickable(parent, l, r, t, b, fn)
    local ctor = (LUI.UIButton and LUI.UIButton.new) or LUI.UIElement.new
    local e = ctor()
    e:SetAnchorsAndPosition(0, 1, 0, 1, l, r, t, b)
    pcall(function() e:SetHandleMouse(true) end)
    parent:addElement(e)
    local function handler() pcall(fn); pcall(refreshUI); return true end
    if type(hashName) == "function" then
      pcall(function()
        local add = e.addEventHandler or e.registerEventHandler
        if add then add(e, hashName("0xe7eefe998522ec88"), handler) end
      end)
    end
    return e
  end

  -- Select Match starts near y=857 on the Zombies landing screen.
  local lobbyButton = { l = 90, r = 520, t = 796, b = 844 }
  if type(hashName) == "function" then lobbyButton.menu = hashName("0x89e9918304f5ed42") end
  local coveredLobbyMenus = { "0x6f25f1422590a999", "0xb87e923e71d969f0", "0xa9dc6b835240282b",
    "0x51330ed90c8b545d", "0xdaab7b8cbabe4aac" }

  local function lobbyInStack(ref)
    local inStack = field(field(LUI, "FlowManager"), "IsInStack")
    if type(inStack) ~= "function" then return false end
    local ok, present = pcall(inStack, ref)
    return ok and present == true
  end

  local function openFromLobby()
    if M.open or inMatch() then return false end
    M.openFromTile()
    pcall(refreshUI)
    return true
  end

  local function attachLobbyButton(menu)
    if menu == nil or M.lobbyMenu == menu then return end
    if M.lobbyEntry then pcall(function() M.lobbyEntry:closeTree() end) end
    local b = lobbyButton
    local entry = LUI.UIElement.new()
    entry:SetAnchorsAndPosition(0, 1, 0, 1, 0, 1920, 0, 1080)
    pcall(function() entry:setPriority(1000) end)
    menu:addElement(entry)
    rect(entry, 0x141d30, 0.96, b.l, b.r, b.t, b.b)
    rect(entry, 0xf1913e, 1, b.l, b.l + 4, b.t, b.b)
    label(entry, makeFont(), 21, 0xffd798, 0, b.l + 16, b.r - 12, b.t + 7, b.b - 6, "BLACKWING STATION")
    clickable(entry, b.l, b.r, b.t, b.b, openFromLobby)
    M.lobbyMenu, M.lobbyEntry = menu, entry
    log("attached Blackwing Station button above Select Match")
  end

  local function hookLobbyBuilder()
    if not lobbyButton.menu then return end
    M.lobbyBuilders = M.lobbyBuilders or setmetatable({}, { __mode = "k" })
    local candidates = { rawget(G, "MenuBuilder") or false, field(LUI, "MenuBuilder") or false }
    for _, builder in ipairs(candidates) do
      if type(builder) == "table" and not M.lobbyBuilders[builder] then
        local original = field(builder, "BuildRegisteredType")
        if type(original) == "function" then
          local wrapper = function(ref, ...)
            if not M.alive or (ref ~= lobbyButton.menu and ref ~= "ZMMainMenu" and ref ~= hashName("ZMMainMenu")) then
              return original(ref, ...)
            end
            local function attach(menu, ...)
              local ok, err = pcall(attachLobbyButton, menu)
              if not ok then log("lobby button error: " .. tostring(err)) end
              return menu, ...
            end
            return attach(original(ref, ...))
          end
          local ok = pcall(function() builder.BuildRegisteredType = wrapper end)
          if not ok or field(builder, "BuildRegisteredType") ~= wrapper then
            pcall(function() builder[hashName("BuildRegisteredType")] = wrapper end)
          end
          M.lobbyBuilders[builder] = field(builder, "BuildRegisteredType") == wrapper
        end
      end
    end
  end

  local dropWithFizz = M.drop
  M.drop = function()
    dropWithFizz()
    if M.lobbyEntry then pcall(function() M.lobbyEntry:closeTree() end) end
    M.lobbyEntry, M.lobbyMenu = nil, nil
  end

  local function buildUI(parent)
    dropUI()
    local W = UI.W
    local ROW_H = UI.ROW_H
    local HEADER_H = UI.HEADER_H
    local FOOTER_H = UI.FOOTER_H
    local H = UI.H
    local X0, Y0 = UI.X0, UI.Y0
    local LEFT_W = UI.LEFT_W
    local RIGHT_X = LEFT_W + 44
    local RIGHT_W = W - RIGHT_X - 24

    local p = LUI.UIElement.new()
    pcall(function() p:SetHandleMouse(true) end)
    pcall(function() p:setPriority(1200) end)
    p:SetAnchorsAndPosition(0, 1, 0, 1, X0, X0 + W, Y0, Y0 + H)
    parent:addElement(p)

    local font = makeFont()
    -- Deep space-blue BO3 Blackwing Station glass backdrop
    rect(p, 0x050912, 0.93, 0, W, 0, H)
    rect(p, 0x0b1526, 0.85, 0, W, 0, 74)
    rect(p, 0x2a405e, 0.90, 0, W, 0, 2)
    rect(p, 0x2a405e, 0.90, 0, W, H - 2, H)
    rect(p, 0x2a405e, 0.70, 0, 2, 0, H)
    rect(p, 0x2a405e, 0.70, W - 2, W, 0, H)

    local bm = getMat("blackwing_menu_banner")
    if bm then
      local img = LUI.UIImage.new()
      img:SetAnchorsAndPosition(0, 1, 0, 1, 2, W - 2, 2, 74)
      img:setImage(bm, 0)
      img:SetAlpha(0.28, 0)
      p:addElement(img)
    end

    -- Gold Star Wars title + iconic subtitle + clickable [CLOSE] pill
    label(p, font, 34, 0xffd24d, 0, 24, 560, 16, 56, "BLACKWING STATION")
    label(p, font, 14, 0xd8b85a, 2, 520, W - 124, 30, 52, "A LONG TIME AGO, ON A STATION FAR, FAR AWAY...")
    rect(p, 0x1a2842, 0.90, W - 108, W - 20, 22, 54)
    rect(p, 0xe8611a, 0.95, W - 108, W - 20, 22, 24)
    label(p, font, 14, 0xffd24d, 1, W - 108, W - 20, 29, 49, "CLOSE [X]")

    -- Horizontal BO3 tab strip (orange active pill, dark slate inactive)
    rect(p, 0x0d1729, 0.92, 2, W - 2, 74, 114)
    rect(p, 0x2b4160, 0.85, 2, W - 2, 74, 75)
    rect(p, 0x2b4160, 0.85, 2, W - 2, 113, 115)
    M.tabEls = {}
    local tw = UI.TAB_W
    for ti, tb in ipairs(TABS) do
      local tx = UI.TAB_X0 + (ti - 1) * (tw + UI.TAB_GAP)
      local tbg = rect(p, 0xe8611a, 0.14, tx, tx + tw, UI.TAB_T, UI.TAB_B)
      local txt = label(p, font, 16, 0xd8e0ec, 1, tx, tx + tw, 84, 106, tb.name)
      M.tabEls[ti] = { bg = tbg, txt = txt }
      clickable(p, tx, tx + tw, UI.TAB_T, UI.TAB_B, function()
        M.tab = ti; M.sel = 1; M.scroll = 0; M.dirty = true
      end)
    end

    -- =========================================================================
    -- VIEW A: Standard 12-Row BO3 Options List + Right Description/Telemetry
    -- =========================================================================
    local lv = LUI.UIElement.new()
    lv:SetAnchorsAndPosition(0, 1, 0, 1, 0, W, 0, H)
    pcall(function() lv:SetHandleMouse(false) end)
    p:addElement(lv)
    M.listView = lv

    label(lv, font, 14, 0xc8d4e6, 0, 24, 340, HEADER_H + 4, HEADER_H + 26, "BLACKWING STATION: OUTBREAK")
    rect(lv, 0x16243b, 0.85, LEFT_W - 156, LEFT_W - 68, HEADER_H + 2, HEADER_H + 26)
    label(lv, font, 12, 0xffd24d, 1, LEFT_W - 156, LEFT_W - 68, HEADER_H + 6, HEADER_H + 24, "^ PAGE UP")
    rect(lv, 0x16243b, 0.85, LEFT_W - 62, LEFT_W + 24, HEADER_H + 2, HEADER_H + 26)
    label(lv, font, 12, 0xffd24d, 1, LEFT_W - 62, LEFT_W + 24, HEADER_H + 6, HEADER_H + 24, "v PAGE DN")

    M.rows = {}
    local splitX = UI.SPLIT_X
    for i = 1, MAX_ROWS do
      local y = HEADER_H + 30 + (i - 1) * ROW_H
      local bgL = rect(lv, 0x101c30, 0.65, 24, splitX - 4, y, y + ROW_H - 4)
      local bgR = rect(lv, 0x101c30, 0.65, splitX, LEFT_W + 24, y, y + ROW_H - 4)
      local hi = rect(lv, 0xe8611a, 0, splitX, LEFT_W + 24, y, y + ROW_H - 4)
      local bar = rect(lv, 0xe8611a, 0, 20, 24, y, y + ROW_H - 4)
      local iconBg = rect(lv, 0x17243a, 0, 34, 58, y + 3, y + ROW_H - 7)
      local iconTagEl = label(lv, font, 9, 0xffffff, 1, 34, 58, y + 8, y + ROW_H - 12, "")
      local iconImg = LUI.UIImage.new()
      pcall(function() iconImg:SetHandleMouse(false) end)
      iconImg:SetAnchorsAndPosition(0, 1, 0, 1, 34, 58, y + 3, y + ROW_H - 7)
      iconImg:SetAlpha(0, 0)
      lv:addElement(iconImg)
      local nameEl = label(lv, font, 14, 0xd8e0ec, 0, 34, splitX - 10, y + 6, y + ROW_H - 6, "")
      local valEl = label(lv, font, 14, 0xd8e0ec, 1, splitX + 6, LEFT_W + 18, y + 6, y + ROW_H - 6, "")
      M.rows[i] = { bg = hi, bgL = bgL, bgR = bgR, bar = bar, iconBg = iconBg, iconTag = iconTagEl, iconImg = iconImg, name = nameEl, val = valEl }
    end

    local ry = HEADER_H + 30
    rect(lv, 0xeaf0f8, 0.96, RIGHT_X, RIGHT_X + 320, ry, ry + 34)
    M.descTitle = label(lv, font, 20, 0x08101e, 0, RIGHT_X + 10, RIGHT_X + 314, ry + 6, ry + 30, "BLACKWING STATION")
    M.statusText = label(lv, font, 15, 0xd8e2f0, 0, RIGHT_X, RIGHT_X + RIGHT_W, ry + 48, ry + 130, "")

    local cy = ry + 160
    rect(lv, 0x0d1729, 0.85, RIGHT_X, RIGHT_X + RIGHT_W, cy, cy + 124)
    rect(lv, 0xe8611a, 0.90, RIGHT_X, RIGHT_X + RIGHT_W, cy, cy + 2)
    label(lv, font, 13, 0xffd24d, 0, RIGHT_X + 14, RIGHT_X + RIGHT_W - 14, cy + 10, cy + 30, "LIVE SESSION TELEMETRY")
    M.careerText = label(lv, font, 14, 0xc8d4e6, 0, RIGHT_X + 14, RIGHT_X + RIGHT_W - 14, cy + 38, cy + 72, "")
    M.hintText = label(lv, font, 13, 0x8ea4c4, 0, RIGHT_X + 14, RIGHT_X + RIGHT_W - 14, cy + 80, cy + 114, "Click any Tab or Row (or use Q/E, Arrows, Mouse Wheel). Right-Click or CLOSE [X] to exit.")

    -- =========================================================================
    -- VIEW B: BO3 Visual Character Select (9 Eras + 314 Hero Portrait Grid!)
    -- =========================================================================
    local hv = LUI.UIElement.new()
    hv:SetAnchorsAndPosition(0, 1, 0, 1, 0, W, 0, H)
    pcall(function() hv:SetHandleMouse(false) end)
    hv:SetAlpha(0, 0)
    p:addElement(hv)
    M.heroView = hv

    label(hv, font, 14, 0xeaf0f8, 0, UI.ERA_X, UI.ERA_X + 200, HEADER_H + 4, HEADER_H + 26, "CHARACTER SELECT")
    -- Page switcher above the 8x3 portrait grid (for Eras with > 24 heroes)
    rect(hv, 0x16243b, 0.88, UI.GRID_X0, UI.GRID_X0 + 104, HEADER_H + 2, HEADER_H + 26)
    label(hv, font, 12, 0xffd24d, 1, UI.GRID_X0, UI.GRID_X0 + 104, HEADER_H + 6, HEADER_H + 24, "< PREV PAGE")
    M.hPageTxt = label(hv, font, 13, 0xc8d4e6, 1, UI.GRID_X0 + 110, UI.GRID_X0 + 250, HEADER_H + 5, HEADER_H + 25, "PAGE 1 / 1")
    rect(hv, 0x16243b, 0.88, UI.GRID_X0 + 256, UI.GRID_X0 + 360, HEADER_H + 2, HEADER_H + 26)
    label(hv, font, 12, 0xffd24d, 1, UI.GRID_X0 + 256, UI.GRID_X0 + 360, HEADER_H + 6, HEADER_H + 24, "NEXT PAGE >")
    M.hCurName = label(hv, font, 12, 0xd8e2f0, 0, UI.GRID_X0 + 372, UI.DOS_X - 6, HEADER_H + 6, HEADER_H + 24, "")

    -- Left column: 9 Era buttons (matching BO3: dark box + gold left accent bar when selected)
    M.eraEls = {}
    local eras = getHeroEras()
    for ei, er in ipairs(eras) do
      local ey = UI.ERA_Y0 + (ei - 1) * UI.ERA_H
      local ebg = rect(hv, 0x0e1828, 0.78, UI.ERA_X, UI.ERA_X + UI.ERA_W, ey, ey + UI.ERA_H - 4)
      local ebar = rect(hv, 0xffd24d, 0, UI.ERA_X, UI.ERA_X + 4, ey, ey + UI.ERA_H - 4)
      local etxt = label(hv, font, 11, 0xc8d4e6, 0, UI.ERA_X + 10, UI.ERA_X + UI.ERA_W - 36, ey + 7, ey + UI.ERA_H - 9, er.name)
      local ecnt = label(hv, font, 11, 0x8ea4c4, 0, UI.ERA_X + UI.ERA_W - 34, UI.ERA_X + UI.ERA_W - 4, ey + 7, ey + UI.ERA_H - 9, tostring(#(heroesInEra(ei))))
      M.eraEls[ei] = { bg = ebg, bar = ebar, txt = etxt, cnt = ecnt }
    end

    -- Center: 8x3 = 24 Hero Portrait Cards (66x92 each: 60x60 portrait photo + short name caption)
    M.gridEls = {}
    for gi = 1, GRID_PER_PAGE do
      local col = (gi - 1) % GRID_COLS
      local row = math.floor((gi - 1) / GRID_COLS)
      local gx = UI.GRID_X0 + col * (UI.CELL_W + UI.CELL_GAP_X)
      local gy = UI.GRID_Y0 + row * (UI.CELL_H + UI.CELL_GAP_Y)
      local frame = rect(hv, 0xe8611a, 0, gx - 2, gx + UI.CELL_W + 2, gy - 2, gy + UI.CELL_W + 2)
      local cbg = rect(hv, 0x101c30, 0.85, gx, gx + UI.CELL_W, gy, gy + UI.CELL_W)
      local img = LUI.UIImage.new()
      img:SetAnchorsAndPosition(0, 1, 0, 1, gx + 2, gx + UI.CELL_W - 2, gy + 2, gy + UI.CELL_W - 2)
      img:SetAlpha(0, 0)
      hv:addElement(img)
      local initTxt = label(hv, font, 16, 0xffd24d, 1, gx, gx + UI.CELL_W, gy + 20, gy + 44, "")
      local cap = label(hv, font, 10, 0xd8e0ec, 1, gx - 2, gx + UI.CELL_W + 2, gy + UI.CELL_W + 4, gy + UI.CELL_H - 2, "")
      M.gridEls[gi] = { frame = frame, bg = cbg, img = img, init = initTxt, cap = cap }
    end

    -- Right column: BO3 Character Dossier (white CHARACTER SELECT title + large portrait + Signature Perk + Hero Bond button)
    local dx = UI.DOS_X
    local dw = W - dx - 20
    rect(hv, 0xeaf0f8, 0.96, dx, dx + 260, UI.ERA_Y0, UI.ERA_Y0 + 34)
    label(hv, font, 20, 0x08101e, 0, dx + 10, dx + 254, UI.ERA_Y0 + 6, UI.ERA_Y0 + 30, "CHARACTER SELECT")

    rect(hv, 0x0d1729, 0.90, dx, dx + dw, UI.ERA_Y0 + 44, UI.ERA_Y0 + 344)
    rect(hv, 0xe8611a, 0.95, dx, dx + dw, UI.ERA_Y0 + 44, UI.ERA_Y0 + 47)
    rect(hv, 0x16243b, 0.95, dx + 12, dx + 100, UI.ERA_Y0 + 58, UI.ERA_Y0 + 146)
    local bigImg = LUI.UIImage.new()
    bigImg:SetAnchorsAndPosition(0, 1, 0, 1, dx + 14, dx + 98, UI.ERA_Y0 + 60, UI.ERA_Y0 + 144)
    bigImg:SetAlpha(0, 0)
    hv:addElement(bigImg)
    M.hBigImg = bigImg

    M.hName = label(hv, font, 16, 0xffd24d, 0, dx + 110, dx + dw - 10, UI.ERA_Y0 + 62, UI.ERA_Y0 + 88, "RANDOM")
    M.hMeta = label(hv, font, 12, 0x9ec0e6, 0, dx + 110, dx + dw - 10, UI.ERA_Y0 + 92, UI.ERA_Y0 + 114, "ERA: RANDOM")
    M.hPerk = label(hv, font, 13, 0x55ff88, 0, dx + 110, dx + dw - 10, UI.ERA_Y0 + 118, UI.ERA_Y0 + 140, "PERK: FORCE ATTUNEMENT")
    M.hDesc = label(hv, font, 14, 0xd8e2f0, 0, dx + 14, dx + dw - 14, UI.ERA_Y0 + 160, UI.ERA_Y0 + 232, "")

    -- Clickable Hero Bond (1.5x Signature Perk Overdrive) button inside Dossier
    rect(hv, 0x162844, 0.95, dx + 14, dx + dw - 14, UI.ERA_Y0 + 252, UI.ERA_Y0 + 290)
    rect(hv, 0xffd24d, 0.90, dx + 14, dx + 18, UI.ERA_Y0 + 252, UI.ERA_Y0 + 290)
    M.hBondTxt = label(hv, font, 13, 0xffd24d, 1, dx + 22, dx + dw - 18, UI.ERA_Y0 + 261, UI.ERA_Y0 + 283, "HERO BOND OVERDRIVE: OFF (1.0x)")
    M.hBody = label(hv, font, 12, 0xffb066, 0, dx + 14, dx + dw - 14, UI.ERA_Y0 + 298, UI.ERA_Y0 + 316, "BO7 BODY: none (stock operator)")
    label(hv, font, 11, 0x8ea4c4, 0, dx + 14, dx + dw - 14, UI.ERA_Y0 + 318, UI.ERA_Y0 + 336, "Era > hero. Arrows browse, PgUp/PgDn era, Enter picks")

    -- Bottom BO3 prompt bar
    local fy = H - FOOTER_H
    rect(p, 0x08101e, 0.95, 2, W - 2, fy, H - 2)
    rect(p, 0x2b4160, 0.80, 2, W - 2, fy, fy + 1)
    label(p, font, 13, 0xc8d4e6, 0, 24, W - 24, fy + 12, H - 10, "CLICK Tabs / Rows    |    Q / E (LB/RB) Tabs    |    UP / DOWN / L / R / ENTER    |    Right-Click / Esc Close")

    M.panel = p
    M.root = parent
  end

  refreshUI = function()
    if not M.open then
      M.heroSync = false
      if M.panel then dropUI() end
      return
    end
    local scr = getScreen()
    if not scr then return end
    if not M.panel or M.root ~= scr then
      local ok, err = pcall(buildUI, scr)
      if not ok then log("buildUI error: " .. tostring(err)); return end
    end
    for ti, te in ipairs(M.tabEls) do
      local act = (ti == M.tab)
      te.bg:SetRGB(act and 0xe8611a or 0x162238)
      te.bg:SetAlpha(act and 0.96 or 0.60, 0)
      te.txt:SetRGB(act and 0x080c14 or 0xc8d4e6)
    end

    -- Toggle between VIEW B (BO3 Visual Character Select on Tab 2 = HEROES) and VIEW A (Standard 12-Row List)
    local isHeroTab = (TABS[M.tab] and TABS[M.tab].name == "HEROES")
    if M.listView then M.listView:SetAlpha(isHeroTab and 0 or 1, 0) end
    if M.heroView then M.heroView:SetAlpha(isHeroTab and 1 or 0, 0) end

    if isHeroTab then
      local eras = getHeroEras()
      if M.heroEra < 1 or M.heroEra > #eras then M.heroEra = 1 end
      if not M.heroSync then
        M.heroSync = true
        heroJumpToSelected()
      end
      for ei, ee in ipairs(M.eraEls or {}) do
        local ea = (ei == M.heroEra)
        ee.bg:SetRGB(ea and 0x1c2c48 or 0x0e1828)
        ee.bg:SetAlpha(ea and 0.96 or 0.75, 0)
        ee.bar:SetAlpha(ea and 1 or 0, 0)
        ee.txt:SetRGB(ea and 0xffd24d or 0xc8d4e6)
        if ee.cnt then ee.cnt:SetRGB(ea and 0xffd24d or 0x8ea4c4) end
      end
      local list, eraName = heroesInEra(M.heroEra)
      local totalPages = math.max(1, math.ceil(#list / GRID_PER_PAGE))
      if M.heroCur < 1 then M.heroCur = 1 end
      if M.heroCur > #list then M.heroCur = #list end
      if M.heroPage >= totalPages then M.heroPage = totalPages - 1 end
      if M.heroPage < 0 then M.heroPage = 0 end
      if M.hPageTxt then
        pcall(function() M.hPageTxt:setText("PAGE " .. tostring(M.heroPage + 1) .. " / " .. tostring(totalPages) .. " (" .. tostring(#list) .. ")") end)
      end
      local curEntry = list[M.heroCur]
      if M.hCurName then
        pcall(function()
          local nm = curEntry and tostring(curEntry.name) or ""
          if #nm > 30 then nm = string.sub(nm, 1, 28) .. ".." end
          M.hCurName:setText(nm)
        end)
      end

      for gi = 1, GRID_PER_PAGE do
        local cell = M.gridEls[gi]
        local h = list[M.heroPage * GRID_PER_PAGE + gi]
        if cell and h then
          local sel = ((S.heroIdx or 0) == h.idx)
          local onCur = (M.heroPage * GRID_PER_PAGE + gi == M.heroCur)
          cell.frame:SetRGB(sel and 0xe8611a or 0xeaf0f8)
          cell.frame:SetAlpha(sel and 0.96 or (onCur and 0.75 or 0), 0)
          cell.bg:SetRGB(sel and 0x263a5c or 0x101c30)
          cell.bg:SetAlpha(0.90, 0)
          local m = (h.img and h.img ~= "") and getMat(h.img) or nil
          if m then
            cell.img:setImage(m, 0)
            cell.img:SetAlpha(1, 0)
            pcall(function() cell.init:setText("") end)
          else
            cell.img:SetAlpha(0, 0)
            pcall(function() cell.init:setText(string.sub(h.cap or "?", 1, 3)) end)
          end
          cell.cap:SetRGB((sel or onCur) and 0xffd24d or 0xd8e0ec)
          pcall(function() cell.cap:setText(h.cap or h.name) end)
        elseif cell then
          cell.frame:SetAlpha(0, 0); cell.bg:SetAlpha(0, 0); cell.img:SetAlpha(0, 0)
          pcall(function() cell.init:setText(""); cell.cap:setText("") end)
        end
      end

      local curH = heroAt(S.heroIdx)
      do
        local curEraName = eraName
        for _, er in ipairs(eras) do if er.id == curH.era then curEraName = er.name break end end
        local bm = (curH.img and curH.img ~= "") and getMat(curH.img) or nil
        if M.hBigImg then
          if bm then M.hBigImg:setImage(bm, 0); M.hBigImg:SetAlpha(1, 0) else M.hBigImg:SetAlpha(0, 0) end
        end
        if M.hName then pcall(function() M.hName:setText("YOUR HERO: " .. tostring(curH.name)) end) end
        if M.hMeta then pcall(function() M.hMeta:setText("ERA: " .. tostring(curEraName) .. "   |   " .. tostring(curH.side) .. " SIDE") end) end
        if M.hPerk then pcall(function() M.hPerk:setText("SIGNATURE PERK: " .. string.upper(tostring(curH.perk))) end) end
        if M.hDesc then pcall(function() M.hDesc:setText("Effect in BO7 Zombies: " .. tostring(curH.desc) .. ".") end) end
        if M.hBody then
          local sk = heroSkin(curH)
          pcall(function() M.hBody:setText(sk ~= "" and ("BO7 BODY: " .. sk) or "BO7 BODY: none matched (stock operator)") end)
        end
      end
      if M.hBondTxt then
        pcall(function() M.hBondTxt:setText("HERO BOND OVERDRIVE: " .. (S.heroBond and "ON (1.5x EFFECT)" or "OFF (1.0x)")) end)
      end
      M.dirty = false
      return
    end
    M.heroSync = false

    local items = currentItems()
    if M.sel > #items then M.sel = #items end
    if M.sel < 1 then M.sel = 1 end
    if M.sel - 1 < M.scroll then M.scroll = M.sel - 1 end
    if M.sel > M.scroll + MAX_ROWS then M.scroll = M.sel - MAX_ROWS end
    if M.scroll < 0 then M.scroll = 0 end

    for i = 1, MAX_ROWS do
      local r = M.rows[i]
      local idx = M.scroll + i
      local item = items[idx]
      if item then
        local active = (idx == M.sel)
        r.bgL:SetAlpha(active and 0.92 or 0.60, 0)
        r.bgR:SetAlpha(active and 0.92 or 0.60, 0)
        r.bg:SetAlpha(active and 0.88 or 0, 0)
        r.bar:SetAlpha(active and 1 or 0, 0)
        local hasPerkIcon = (item.blackwingPerk or item.showIcon) and item.icon and getMat(item.icon)
        pcall(function()
          r.iconImg:SetAlpha(hasPerkIcon and 1 or 0, 0)
          r.iconBg:SetAlpha((item.blackwingPerk or item.showIcon) and (hasPerkIcon and 0.18 or 0.92) or 0, 0)
          r.iconTag:SetAlpha((item.blackwingPerk or item.showIcon) and (hasPerkIcon and 0 or 1) or 0, 0)
          if hasPerkIcon then r.iconImg:setImage(getMat(item.icon), 0) end
          if item.blackwingPerk or item.showIcon then
            r.iconBg:SetRGB(item.iconRGB or 0xe8611a)
            r.name:SetAnchorsAndPosition(0, 1, 0, 1, 66, splitX - 10, HEADER_H + 36 + (i - 1) * ROW_H + 6, HEADER_H + 30 + i * ROW_H - 6)
            r.iconTag:setText(tostring(item.iconTag or "BW"))
          else
            r.name:SetAnchorsAndPosition(0, 1, 0, 1, 34, splitX - 10, HEADER_H + 36 + (i - 1) * ROW_H + 6, HEADER_H + 30 + i * ROW_H - 6)
          end
        end)
        r.name:SetRGB(active and 0xffffff or 0xc4d0e2)
        pcall(function() r.name:setText(item.label) end)
        local v = item.val()
        local isGreen = (v == "ON" or v == "FREE" or v == "[FREE]" or v == "MAX Lv.6" or string.sub(v, 1, 3) == "Lv.")
        r.val:SetRGB(active and 0xffffff or (isGreen and 0x55ff88 or (v == "OFF" and 0xff7b7b or 0xffd24d)))
        pcall(function() r.val:setText("< " .. tostring(v) .. " >") end)
      else
        r.bgL:SetAlpha(0, 0); r.bgR:SetAlpha(0, 0)
        r.bg:SetAlpha(0, 0); r.bar:SetAlpha(0, 0)
        r.iconImg:SetAlpha(0, 0); r.iconBg:SetAlpha(0, 0); r.iconTag:SetAlpha(0, 0)
        pcall(function() r.name:setText("") end)
        pcall(function() r.val:setText("") end)
      end
    end
    local curItem = items[M.sel]
    if M.descTitle and curItem then
      pcall(function() M.descTitle:setText(string.upper(tostring(curItem.label or "BLACKWING STATION"))) end)
    end
    if M.statusText then
      local msg
      if M.status ~= "" and M.ms < M.statusUntil then
        msg = M.status
      elseif curItem and curItem.desc then
        msg = curItem.desc
      else
        msg = "Configure Blackwing Station match settings, perks, bots, relics, and sandbox tools."
      end
      pcall(function() M.statusText:setText(msg) end)
    end
    if M.careerText then
      local cur = getDvar("bw_current_round", "-")
      local best = getDvar("bw_best_round", "0")
      local kills = getDvar("bw_total_kills", "0")
      local pcnt = getDvar("bw_perks_count", "0/215")
      pcall(function()
        M.careerText:setText("Item " .. tostring(M.sel) .. "/" .. tostring(#items) .. "   |   Perks: " .. pcnt .. "   |   Round: " .. cur .. " (Best " .. best .. ")   |   Kills: " .. kills)
      end)
    end
    M.dirty = false
  end

  -- In-game Der Wunderfizz 215-Perk Companion Dock (shows automatically on the right when standing at Der Wunderfizz!)
  local FIZZ = { l = 1230, r = 1690, t = 180, b = 380 }

  local function dropFizzBtn()
    if M.fizzBtn then pcall(function() M.fizzBtn:closeTree() end) end
    M.fizzBtn = nil; M.fizzRoot = nil
  end

  local prevDrop = M.drop
  M.drop = function() if prevDrop then prevDrop() end; dropFizzBtn() end

  local function refreshFizzBtn()
    -- Keep the floating dock hidden. The stock machine interaction opens the dedicated perk grid;
    -- the full Blackwing Station menu remains available separately with F7.
    if M.fizzBtn then dropFizzBtn() end
    M.dockPerks = nil
    M.dockPerkIdx = nil
  end

  -- F7 toggles the full menu. Leave F untouched so BO7 can use it to operate Wunderfizz.
  local function hookInput()
    local api = field(LUI, "UIRoot")
    local orig = field(api, "QueueInput")
    if type(orig) ~= "function" or M.hooked == orig then return end
    -- 11-29: install ONCE per menu load. Forge Tools (zm_builder_post.lua) also re-wraps QueueInput whenever it is not
    -- its own wrap, so re-wrapping here whenever ours was wrapped made the two take turns forever (14,349 installs in
    -- one session, each adding a layer). If someone wrapped around ours we are still in their chain: keep it. Only a
    -- reset to the stock function (or a fresh UIRoot) installs again.
    if M.wrap and orig ~= rawget(G, "BlackwingMenuOrigInput") then
      M.hooked = orig
      return
    end
    local prev = rawget(G, "BlackwingMenuOrigInput")
    if prev and M.wrap == orig then orig = prev end
    rawset(G, "BlackwingMenuOrigInput", orig)
    local wrap
    wrap = function(root, c, rootName, down, button, bind, qualifier, x, y, reset, k, uiBind)
      if M.alive and (tonumber(c) or 0) == 0 then
        local kn = tostring(k or ""):lower():gsub("^key_", "")
        local bn = tostring(button or ""):lower():gsub("^button_", "")
        local bd = (tostring(bind or "") .. " " .. tostring(uiBind or "")):lower()

        if down == true and not (M.open or M.fizzOpen) then
          local holocrons = rawget(G, "BLACKWING_CURSED_HOLOCRONS")
          if type(holocrons) == "table" and type(holocrons.key) == "function" then
            local ok, handled = pcall(holocrons.key, kn, bn)
            if ok and handled then return true end
          end
        end

        if not M.fizzOpen and down == true and (kn == "f" or bn == "f") and inMatch() and getDvar("bw_at_fizz", "0") == "1" then
          if openFizzShop() then return true end
        end

        if M.fizzOpen and down == true then
          local count = #(M.fizzEntries or {})
          local sel = math.max(1, math.min(count, M.fizzSel or 1))
          if kn == "escape" or kn == "backspace" or bn == "secondary" or kn == "f7" or bn == "f7" then
            closeFizzShop(); return true
          elseif kn == "leftarrow" or kn == "left" or kn == "a" or bn == "left" or bn == "dpad_left" then
            M.fizzSel = math.max(1, sel - 1)
          elseif kn == "rightarrow" or kn == "right" or kn == "d" or bn == "right" or bn == "dpad_right" then
            M.fizzSel = math.min(count, sel + 1)
          elseif kn == "uparrow" or kn == "up" or kn == "w" or bn == "up" or bn == "dpad_up" then
            M.fizzSel = math.max(1, sel - FIZZ_GRID.cols)
          elseif kn == "downarrow" or kn == "down" or kn == "s" or bn == "down" or bn == "dpad_down" then
            M.fizzSel = math.min(count, sel + FIZZ_GRID.cols)
          elseif kn == "enter" or kn == "return" or kn == "kp_enter" or kn == "space" or bn == "primary" then
            buyFizzSelection()
          else
            return true
          end
          M.lastFizzKey = nil
          refreshFizzShop()
          return true
        end

        local isAds = (bn == "ltrig" or bn == "lt" or bn == "left_trigger" or bd:find("speed_throw", 1, true) or bd:find("+ads", 1, true))
        if isAds then
          if down == true then M.adsHeld = true elseif down == false then M.adsHeld = false end
        end

        local isF7 = (kn == "f7" or bn == "f7")
        local isPadToggle = (M.adsHeld == true and (bn == "left" or bn == "dpad_left") and not M.open)
        if isF7 or isPadToggle then
          if down == true then
            M.open = not M.open
            M.dirty = true
            log("toggle v3.0 open=" .. tostring(M.open) .. " (k=" .. kn .. " b=" .. bn .. ")")
            if M.open then pcall(M.syncFromDvars); pushAll() end
            pcall(refreshUI)
          end
          return true
        end

        if M.open and down == true then
          if kn == "escape" or kn == "backspace" or bn == "secondary" then
            M.open = false; M.dirty = true; pcall(refreshUI); return true
          end
          if TABS[M.tab] and TABS[M.tab].name == "HEROES" and heroKeyNav(kn, bn) then
            M.dirty = true; pcall(refreshUI); return true
          end
          local items = currentItems()
          if #items > 0 then
            if kn == "q" or bn == "shoulderl" or bn == "lb" then
              M.tab = ((M.tab - 2) % #TABS) + 1; M.sel = 1; M.scroll = 0; M.dirty = true; pcall(refreshUI); return true
            elseif kn == "e" or bn == "shoulderr" or bn == "rb" then
              M.tab = (M.tab % #TABS) + 1; M.sel = 1; M.scroll = 0; M.dirty = true; pcall(refreshUI); return true
            elseif kn == "pgup" then
              M.sel = math.max(1, M.sel - 10); M.dirty = true; pcall(refreshUI); return true
            elseif kn == "pgdn" then
              M.sel = math.min(#items, M.sel + 10); M.dirty = true; pcall(refreshUI); return true
            elseif kn == "uparrow" or kn == "up" or kn == "w" or bn == "up" or bn == "dpad_up" then
              M.sel = ((M.sel - 2) % #items) + 1; M.dirty = true; pcall(refreshUI); return true
            elseif kn == "downarrow" or kn == "down" or kn == "s" or bn == "down" or bn == "dpad_down" then
              M.sel = (M.sel % #items) + 1; M.dirty = true; pcall(refreshUI); return true
            elseif kn == "leftarrow" or kn == "left" or kn == "a" or bn == "left" or bn == "dpad_left" then
              M.lastWasRight = false; pcall(items[M.sel].act, -1); M.dirty = true; pcall(refreshUI); return true
            elseif kn == "rightarrow" or kn == "right" or kn == "d" or bn == "right" or bn == "dpad_right" then
              M.lastWasRight = true; pcall(items[M.sel].act, 1); M.dirty = true; pcall(refreshUI); return true
            elseif kn == "enter" or kn == "return" or kn == "kp_enter" or kn == "space" or kn == "f" or bn == "primary" then
              M.lastWasRight = false; pcall(items[M.sel].act); M.dirty = true; pcall(refreshUI); return true
            end
          end
        end
      end
      return orig(root, c, rootName, down, button, bind, qualifier, x, y, reset, k, uiBind)
    end
    M.wrap = wrap
    pcall(function() api.QueueInput = wrap end)
    if field(api, "QueueInput") ~= wrap and type(hashName) == "function" then
      pcall(function() api[hashName("QueueInput")] = wrap end)
    end
    M.hooked = field(api, "QueueInput")
    log("input hook installed verified=" .. tostring(M.hooked == wrap) .. " (F7 menu toggle / Q / E / Enter / Esc)")
  end

  local startTimer

  -- Hook LUI.UIRoot.QueueMouseInput so left-clicks work on the Zombies lobby button, all 7 tabs, all 12 rows, Page Up/Down, and Close.
  local function handleMouseClick(mx, my, isRight)
    if not (M.open or M.fizzOpen or isRight) and M.lobbyEntry and not inMatch() then
      local b = lobbyButton
      if mx >= b.l and mx <= b.r and my >= b.t and my <= b.b and lobbyInStack(b.menu) then
        local covered = false
        for _, ref in ipairs(coveredLobbyMenus) do
          if lobbyInStack(hashName(ref)) then covered = true; break end
        end
        if not covered and openFromLobby() then return true end
      end
    end
    local panel = rawget(G, "BLACKWING_CURSED_HOLOCRONS")
    if not (M.open or M.fizzOpen or isRight) and type(panel) == "table" and
        type(panel.click) == "function" and panel.click(mx, my) then return true end
    -- 11-29 real bots lobby buttons (blackwing_playerbots_post.lua: ADD BOT / ADD 4 / REMOVE / FILL / TEAM SIZE)
    local pbots = rawget(G, "BLACKWING_PLAYERBOTS")
    local pbClick = type(pbots) == "table" and rawget(pbots, "click")
    if not (M.open or M.fizzOpen or isRight) and type(pbClick) == "function" and pbClick(mx, my) then return true end
    if M.fizzOpen then
      if isRight then closeFizzShop(); return true end
      local fx, fy = mx, my
      if fx >= FIZZ_GRID.x and fy >= FIZZ_GRID.y then
        local col = math.floor((fx - FIZZ_GRID.x) / (FIZZ_GRID.w + FIZZ_GRID.gx))
        local row = math.floor((fy - FIZZ_GRID.y) / (FIZZ_GRID.h + FIZZ_GRID.gy))
        local tileX = FIZZ_GRID.x + col * (FIZZ_GRID.w + FIZZ_GRID.gx)
        local tileY = FIZZ_GRID.y + row * (FIZZ_GRID.h + FIZZ_GRID.gy)
        if col >= 0 and col < FIZZ_GRID.cols and row >= 0 and row < FIZZ_GRID.rows and fx <= tileX + FIZZ_GRID.w and fy <= tileY + FIZZ_GRID.h then
          local idx = row * FIZZ_GRID.cols + col + 1
          if idx <= #(M.fizzEntries or {}) then
            M.fizzSel = idx
            buyFizzSelection()
            M.lastFizzKey = nil
            refreshFizzShop()
          end
          return true
        end
      end
      if fy >= 38 and fy <= 148 then closeFizzShop(); return true end
      return true
    end
    if not M.open then return false end
    if isRight then
      M.open = false; M.dirty = true; pcall(refreshUI); return true
    end

    local px, py = mx - UI.X0, my - UI.Y0
    if px < 0 or px > UI.W or py < 0 or py > UI.H then return false end

    -- Header close button.
    if px >= UI.W - 108 and px <= UI.W - 20 and py >= 22 and py <= 54 then
      M.open = false; M.dirty = true; pcall(refreshUI); return true
    end

    -- Clickable menu tabs.
    if py >= UI.TAB_T and py <= UI.TAB_B then
      for ti = 1, #TABS do
        local left = UI.TAB_X0 + (ti - 1) * (UI.TAB_W + UI.TAB_GAP)
        if px >= left and px <= left + UI.TAB_W then
          M.tab = ti; M.sel = 1; M.scroll = 0; M.dirty = true; pcall(refreshUI); return true
        end
      end
    end

    local isHeroTab = TABS[M.tab] and TABS[M.tab].name == "HEROES"
    if isHeroTab then
      local eras = getHeroEras()
      -- Era list.
      if px >= UI.ERA_X and px <= UI.ERA_X + UI.ERA_W and py >= UI.ERA_Y0 then
        local era = math.floor((py - UI.ERA_Y0) / UI.ERA_H) + 1
        if era >= 1 and era <= #eras then
          M.heroEra = era; M.heroPage = 0; M.heroCur = 1; M.dirty = true; pcall(refreshUI); return true
        end
      end
      -- Previous/next portrait pages.
      if py >= UI.HEADER_H + 2 and py <= UI.HEADER_H + 26 then
        local list = heroesInEra(M.heroEra)
        local pages = math.max(1, math.ceil(#list / GRID_PER_PAGE))
        if px >= UI.GRID_X0 and px <= UI.GRID_X0 + 104 then
          M.heroPage = math.max(0, M.heroPage - 1); M.heroCur = M.heroPage * GRID_PER_PAGE + 1; M.dirty = true; pcall(refreshUI); return true
        elseif px >= UI.GRID_X0 + 256 and px <= UI.GRID_X0 + 360 then
          M.heroPage = math.min(pages - 1, M.heroPage + 1); M.heroCur = M.heroPage * GRID_PER_PAGE + 1; M.dirty = true; pcall(refreshUI); return true
        end
      end
      -- Portrait grid and captions.
      local gridW = GRID_COLS * UI.CELL_W + (GRID_COLS - 1) * UI.CELL_GAP_X
      local gridH = GRID_ROWS * UI.CELL_H + (GRID_ROWS - 1) * UI.CELL_GAP_Y
      if px >= UI.GRID_X0 and px <= UI.GRID_X0 + gridW and py >= UI.GRID_Y0 and py <= UI.GRID_Y0 + gridH then
        local col = math.floor((px - UI.GRID_X0) / (UI.CELL_W + UI.CELL_GAP_X))
        local row = math.floor((py - UI.GRID_Y0) / (UI.CELL_H + UI.CELL_GAP_Y))
        local cellX = UI.GRID_X0 + col * (UI.CELL_W + UI.CELL_GAP_X)
        local cellY = UI.GRID_Y0 + row * (UI.CELL_H + UI.CELL_GAP_Y)
        if col >= 0 and col < GRID_COLS and row >= 0 and row < GRID_ROWS and px <= cellX + UI.CELL_W and py <= cellY + UI.CELL_H then
          local list = heroesInEra(M.heroEra)
          local h = list[M.heroPage * GRID_PER_PAGE + row * GRID_COLS + col + 1]
          if h then
            M.heroCur = M.heroPage * GRID_PER_PAGE + row * GRID_COLS + col + 1
            selectHeroEntry(h)
          end
          pcall(refreshUI); return true
        end
      end
      -- Hero Bond button in the dossier.
      local dx, dw = UI.DOS_X, UI.W - UI.DOS_X - 20
      if px >= dx + 14 and px <= dx + dw - 14 and py >= UI.ERA_Y0 + 252 and py <= UI.ERA_Y0 + 290 then
        S.heroBond = not S.heroBond; pushAll()
        setStatus("Hero Bond Overdrive: " .. (S.heroBond and "ON (1.5x)" or "OFF"))
        pcall(refreshUI); return true
      end
      return true
    end

    local items = currentItems()
    -- Page controls above the options list.
    if py >= UI.HEADER_H + 2 and py <= UI.HEADER_H + 26 then
      if px >= UI.LEFT_W - 156 and px <= UI.LEFT_W - 68 then
        M.scroll = math.max(0, M.scroll - MAX_ROWS); M.sel = math.max(1, M.sel - MAX_ROWS)
        M.dirty = true; pcall(refreshUI); return true
      elseif px >= UI.LEFT_W - 62 and px <= UI.LEFT_W + 24 then
        M.scroll = math.min(math.max(0, #items - MAX_ROWS), M.scroll + MAX_ROWS)
        M.sel = math.min(#items, M.sel + MAX_ROWS)
        M.dirty = true; pcall(refreshUI); return true
      end
    end

    -- Clicking a row selects it; clicking its value applies the right-hand action.
    local rowTop = UI.HEADER_H + 30
    local rowOffset = py - rowTop
    if rowOffset >= 0 and rowOffset < MAX_ROWS * UI.ROW_H and px >= 20 and px <= UI.LEFT_W + 24 then
      local visibleRow = math.floor(rowOffset / UI.ROW_H) + 1
      local idx = M.scroll + visibleRow
      local item = items[idx]
      if item then
        M.sel = idx
        if px >= UI.SPLIT_X and item.act then
          M.lastWasRight = true; pcall(item.act, 1)
        elseif (item.blackwingPerk or item.directClick) and item.act then
          -- A single click on one of the custom perk rows buys/upgrades that perk.
          M.lastWasRight = false; pcall(item.act)
        end
        M.dirty = true; pcall(refreshUI); return true
      end
    end
    return true
  end
  local rightHashes
  local function isRightBtnArg(v)
    if v == nil then return false end
    local s = tostring(v):lower()
    if s == "right" or s == "mouse2" or s == "rightmousedown" or s == "button_right" then return true end
    if not rightHashes and type(hashName) == "function" then
      rightHashes = {}
      for _, nm in ipairs({ "right", "mouse2", "rightmousedown", "rightmouseup" }) do
        local ok, h = pcall(hashName, nm)
        if ok and h ~= nil then rightHashes[tostring(h)] = true end
      end
    end
    return rightHashes and rightHashes[tostring(v)] == true or false
  end

  -- Convert window pixel coordinates (e.g. 2560x1440 or 3840x2160 from QueueMouseInput) into 1920x1080 LUI design units!
  local function pixelsTo1080p(rootArg, mx, my)
    local r = rootArg or getScreen()
    if r then
      local rpu = field(r, "RootPixelsToUnits")
      if type(rpu) == "function" then
        local ok, ux, uy = pcall(rpu, r, mx, my)
        if ok and type(ux) == "number" and type(uy) == "number" and ux >= 0 and uy >= 0 then
          return ux, uy
        end
      end
      local gw, gh = field(r, "getWidth"), field(r, "getHeight")
      if type(gw) == "function" and type(gh) == "function" then
        local okW, rw = pcall(gw, r)
        local okH, rh = pcall(gh, r)
        if okW and okH and type(rw) == "number" and type(rh) == "number" and rw > 640 and rh > 480 then
          return mx * 1920 / rw, my * 1080 / rh
        end
      end
    end
    if M.resW and M.resH then
      return mx * 1920 / M.resW, my * 1080 / M.resH
    end
    -- Track observed peak coordinates as a resolution fallback (2560x1440 vs 3840x2160 vs 1920x1080)
    M.maxPxX = math.max(M.maxPxX or 1920, mx)
    M.maxPxY = math.max(M.maxPxY or 1080, my)
    if M.maxPxY > 1460 or M.maxPxX > 2600 then
      M.resW, M.resH = 3840, 2160
      return mx * 1920 / 3840, my * 1080 / 2160
    elseif M.maxPxY > 1090 or M.maxPxX > 1940 then
      M.resW, M.resH = 2560, 1440
      return mx * 1920 / 2560, my * 1080 / 1440
    end
    return mx, my
  end

  local function hookMouseInput()
    local api = field(LUI, "UIRoot")
    local orig = field(api, "QueueMouseInput")
    if type(orig) ~= "function" or M.mouseHooked == orig then return end
    local prev = rawget(G, "BlackwingMenuOrigMouseInput")
    if prev and M.mouseWrap == orig then orig = prev end
    rawset(G, "BlackwingMenuOrigMouseInput", orig)
    local wrapMouse
    wrapMouse = function(...)
      if M.alive then
        local rootArg = select(1, ...)
        local n = select("#", ...)
        local down = nil
        local isRight = false
        local nums = {}
        for i = 2, n do
          local v = select(i, ...)
          local tv = type(v)
          if tv == "boolean" and down == nil then
            down = v
          elseif tv == "number" then
            nums[#nums + 1] = v
          elseif isRightBtnArg(v) then
            isRight = true
          end
        end
        local rawX = #nums >= 2 and nums[#nums - 1] or nil
        local rawY = #nums >= 2 and nums[#nums] or nil
        M.rawClickX, M.rawClickY = rawX, rawY
        local mx, my = nil, nil
        if rawX and rawY then
          mx, my = pixelsTo1080p(rootArg, rawX, rawY)
        end
        if down == true and mx and my then
          local okH, consumed = pcall(handleMouseClick, mx, my, isRight)
          if okH and consumed == true then
            return true
          end
        elseif down == false and (M.open or M.fizzOpen) and mx and my then
          if M.fizzOpen then return true end
          local px, py = mx - UI.X0, my - UI.Y0
          if px >= 0 and px <= UI.W and py >= 0 and py <= UI.H then return true end
        end
      end
      local okO, res = pcall(orig, ...)
      if okO and type(res) == "boolean" then return res end
      return false
    end
    M.mouseWrap = wrapMouse
    pcall(function() api.QueueMouseInput = wrapMouse end)
    if field(api, "QueueMouseInput") ~= wrapMouse and type(hashName) == "function" then
      pcall(function() api[hashName("QueueMouseInput")] = wrapMouse end)
    end
    M.mouseHooked = field(api, "QueueMouseInput")
    log("mouse hook installed verified=" .. tostring(M.mouseHooked == wrapMouse))
  end

  startTimer = function()
    if not M.alive then return end
    local scr = getScreen()
    if not scr then return end
    if M.timer then
      local ok, par = pcall(function() return M.timer:getParent() end)
      if ok and par == scr then return end
      pcall(function() M.timer:closeTree() end)
      M.timer = nil
    end
    pcall(function()
      local t = LUI.UIElement.new()
      pcall(function() t:SetHandleMouse(false) end)
      scr:addElement(t)
      M.timer = t
      local function loop()
        if not M.alive or M.timer ~= t then return end
        M.ms = M.ms + 250
        pcall(hookInput)
        pcall(hookMouseInput)
        pcall(hookLobbyBuilder)
        if M.lobbyEntry then
          pcall(function() M.lobbyEntry:SetAlpha(M.open and 0 or 1, 0) end)
        end
        local machineReq = getDvar("bw_fizz_shop_request", "")
        if machineReq == "" then
          M.lastMachineMenuRequest = nil
        elseif machineReq ~= M.lastMachineMenuRequest and inMatch() then
          M.lastMachineMenuRequest = machineReq
          openFizzShop()
        end
        local pmsg = getDvar("bw_perks_msg", "")
        if pmsg ~= "" and pmsg ~= M.lastPerkMsg then
          M.lastPerkMsg = pmsg
          local clean = string.match(pmsg, "^%d+|(.+)$") or pmsg
          setStatus(clean)
          log("perks: " .. clean)
        end
        advanceFizzQueue()
        -- Drain the GSC ring buffer. GSC can emit several checkpoints in one
        -- frame; a single latest-message dvar would overwrite those before
        -- this 250 ms poll gets a chance to read them.
        local latestBotSeq = tonumber(getDvar("bw_bots_msg_seq", "0")) or 0
        local nextBotSeq = tonumber(M.lastBotMsgSeq) or 0
        if latestBotSeq < nextBotSeq then nextBotSeq = 0 end -- new match/reset
        if latestBotSeq - nextBotSeq > 32 then
          local skipped = latestBotSeq - nextBotSeq - 32
          log("computers: missed " .. tostring(skipped) .. " old checkpoint(s); ring buffer wrapped")
          nextBotSeq = latestBotSeq - 32
        end
        local sawBotMsg = false
        while nextBotSeq < latestBotSeq do
          nextBotSeq = nextBotSeq + 1
          local slot = nextBotSeq % 32
          local queued = getDvar("bw_bots_msg_" .. tostring(slot), "")
          local queuedSeq, answer = string.match(queued, "^(%d+)|(.+)$")
          if tonumber(queuedSeq) == nextBotSeq then
            sawBotMsg = true
            if inMatch() then setStatus(answer) end
            log("computers: " .. answer)
          else
            log("computers: checkpoint " .. tostring(nextBotSeq) .. " unavailable in ring buffer")
          end
        end
        M.lastBotMsgSeq = latestBotSeq
        if sawBotMsg and M.open then pcall(refreshUI) end
        local gbInfo = getDvar("scr_gb_spawn_info", "")
        if gbInfo ~= "" and gbInfo ~= M.lastGbInfo then
          M.lastGbInfo = gbInfo
          if string.find(gbInfo, "spawned") or string.find(gbInfo, "failed") or string.find(gbInfo, "friendly") then
            log("computers: Forge says: " .. gbInfo)
          end
        end
        local botSlots = getDvar("bw_bots_slots", "")
        if botSlots ~= M.lastBotSlots then
          M.lastBotSlots = botSlots
          if M.open and TABS[M.tab].name == "BOTS" then pcall(refreshUI) end
        end
        pcall(refreshPerksHud)
        pcall(refreshComputersHud)
        pcall(coverLayers)
        if M.fizzOpen then
          if inMatch() then refreshFizzShop() else closeFizzShop() end
        end
        pcall(refreshFizzBtn)
        local okw, anim = pcall(function() return t:Wait(250) end)
        if okw and anim then anim.onComplete = loop else M.timer = nil end
      end
      loop()
    end)
  end

  local K = rawget(G, "KRONOS")
  if type(K) == "table" and type(K.onRequire) == "function" then
    K.onRequire(function()
      if M.alive then
        pcall(hookInput)
        pcall(hookMouseInput)
        pcall(hookLobbyBuilder)
        pcall(startTimer)
      end
    end)
  end

  -- Do not call applyMaxPlayersDvars() at early startup (crashes cod25-cod.exe+a914414 before LUI init finishes).
  pcall(hookInput)
  pcall(hookMouseInput)
  pcall(hookLobbyBuilder)
  pcall(startTimer)
  log("Blackwing Station Mod Menu v3.0 loaded (215 custom perks + 18-Player Cap)")
end
