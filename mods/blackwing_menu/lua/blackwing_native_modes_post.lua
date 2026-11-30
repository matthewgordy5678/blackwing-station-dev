-- Blackwing Station: NATIVE MODES (mods/blackwing_menu) v1.5
-- v1.5 (11-30): our modes sit on the ADDITIONAL MODES tab of Select Match, not FEATURED. BO7 calls Lobby
--   0x6c04ce0f78723cd7 once per tab; the FEATURED list (Standard ... Dead Ops 4) no longer gets copies (any of ours
--   found there are taken out); the ADDITIONAL list (Starting Room, Rogue Run, Cursed Survival, then ours from the
--   model) gets copies only for modes BO7 did not list itself. dvar bw_native_modes_tab featured = old placement.
-- v1.4 (11-29): MODE MAKER (tools\mode_maker.pyw) writes the MODES block below from data\modes\modes.json;
--   per-mode picture (m.image), m.plain instead of the index test; scripts\zm_blackwing_modemaker.gsc creates
--   the mode dvars at match load (Lua cannot create a dvar), so the BO3 mode switches can be set.
-- v1.3 (11-29): the other BO3 MODE choices as Select Match modes (indices 1000001104..1108, rows 1000000600..699):
--   Classic, Directed (Blackwing) (cloned from BO7's Directed, so BO7's own quest guidance runs), Lockdown (teams of 2,
--   no door buys), Capture the Holocron, Hunt. Each starts from plain rules, then sets bw_game_mode + its bw_bf_* dvar;
--   the game side is scripts\zm_blackwing_bf_modes.gsc. Every mode now has its own template mode (m.template).
-- v1.2 (11-29): the 4 modes were in the model (frontEnd.playlists.category.18..21) but NOT in Select Match. Select
--   Match does not list model categories: it lists the rows that PLAY_MENU 0xe6b778578fd0ceca / 0x8bd23c233e881a48 /
--   0x07a629ebdf95b4b3 and Lobby 0x6c04ce0f78723cd7 build from BO7's play-menu cards (the Kronos launcher hides Project
--   RADS by filtering exactly those rows; its own Starting Room / Rogue Run / Cursed Survival show only because their
--   refs are real BO7 cards). Our refs (bw_zm_category_*) have no card, so no row was ever built for them. Now:
--   a) those four list functions are wrapped (probe-safe against the launcher re-wrapping them): where the Standard row
--      (sat_zm_category_classic) is listed with other Zombies modes, a copy per mode is put after the last Zombies mode
--      (= after Cursed Survival), with ref / index / name / slot swapped to ours;
--   b) Engine 0xf06093d047200548 (the native card lookup; the launcher aliases its Rogue Run cards the same way) maps
--      our refs to Standard's card, so code that looks the card up natively finds one (our PLAY_MENU card hook still
--      gives our title / text / picture);
--   c) F7 "Our Maps" (ids 1000000300/304/308) start our matching BLACKWING STATION row when dedupe holds the old row.
--   One-time log lines describe the rows BO7 built ("menu rows ...", "menu template row ...") for the next fix round.
-- Puts our content INTO BO7's own Zombies "Select Match" pages (no overlay), using the same public tables the Kronos
-- launcher (Assets/Lua/zm_local_start_post.lua) uses for its own Starting Room / Echo / Cursed Survival modes:
--   * a mode in Select Match = one slot of the global model frontEnd.playlists.category.<c>.<field>, registered in
--     LUMEN_ZM_LOCAL_START.catalogue.categories[index] = { native_index, position, spec } so the launcher's category
--     query hooks answer for it with the template mode (Standard);
--   * a map in a mode's MAP SELECTION = one row of frontEnd.playlists.category.<c>.playlist.<field>.<p>, registered in
--     catalogue.by_id / by_pair (same as mods/mustafar_survival, mods/blackwing_station, mods/harvest_feast_survival).
-- What it adds:
--   1) Four modes (Blackwing Outbreak, Gun Gauntlet, Sith Overdrive, Force Sandbox = the F7 menu presets). Each lists
--      the six BO7 maps plus our three maps. Starting one sets that preset's bw_* dvars.
--   2) In Standard, Directed, Survival, Cursed and Cursed Survival: a "BLACKWING STATION" section (subCategoryName) with
--      Blackwing Station (zm_sat_ruby), Battlefront: Mustafar (zm_sat_hornet), Harvest Feast (zm_sat_firefly).
--   Starting one of our maps launches the real base-map row and sets bw_<key>=1, bw_<key>_props=1, bw_<key>_play=1
--   (blackwing_rooms reads them) plus the old mod's bw_*_active (its loading picture). Starting any other row, or
--   coming back to the menu after our match, puts every dvar we changed back (saved copy also kept in dvar
--   bw_native_saved, so it survives a Lua reload).
-- v1.1: each map once per mode: the older single-map mods (blackwing_station / mustafar_survival /
--   harvest_feast_survival, rows 1000000300..325, other base maps) are held back in every mode where our BLACKWING
--   STATION row for that map is listed (their ID is reserved in the catalogue so they skip it; a row they already wrote
--   is taken out of the list). dvar bw_native_dedupe 0 = show both. Pictures: our own blackwing_menu_banner for the
--   modes + Blackwing; old mods' cards for Mustafar / Harvest when those mods are loaded, else BO7's own map picture.
--   dvar bw_native_modes_img 0 = BO7's own pictures everywhere. Gun Gauntlet = Star Wars ladder (bw_sw_gauntlet 1,
--   bw_gungame 0). Restore uses the menu defaults (bw_enabled 1, bw_xp_mult 2, bw_speed 1.0) for dvars that were unset.
-- Rows 1000000400..1000000549 + 1000000600..1000000699, mode indices 1000001100..1000001108. Set dvar bw_native_modes 0 to turn it off.
-- Log lines: poi_reg.log "k1 mod: native modes: ...". Locals only: no new globals (state lives on the catalogue table).
do
  local G = _G
  local C = rawget(G, "CLUA")
  local hash = type(C) == "table" and C.PushXHash or rawget(G, "xhash")
  local ahash = type(C) == "table" and C.PushXHashAsset or rawget(G, "xhashasset")
  if type(hash) ~= "function" then return end
  local unpack = rawget(G, "unpack") or table.unpack

  local A = { version = "1.5", installed = false, logged = {}, publishing = false, card_sources = {}, card_info = {},
    rows = {}, saved = nil, diag_done = false, publications = 0, match_seen = false,
    tpls = {}, mode_slots = {}, menu_heads = {}, probe = nil, probe_hit = false, engine_alias = {}, redirect = {},
    menu_injected = 0, tpl_rows = {} }

  local function log(m)
    local K = rawget(G, "KRONOS")
    if type(K) == "table" and type(K.log) == "function" then pcall(K.log, "native modes: " .. tostring(m)) end
  end
  local function once(k, m) if A.logged[k] ~= m then A.logged[k] = m; log(m) end end
  local function first(k, m) if A.logged[k] == nil then A.logged[k] = m; log(m) end end

  -- ------------------------------------------------------------------ data
  local OWNER = "bw_native_modes"
  local BASE = "frontEnd.playlists.category"
  local SECTION = "BLACKWING STATION"
  local CARD_PREFIX = "bw_native_card_"
  local IMAGE_KEY = "0x1a03af08b21e93ad" -- PLAY_MENU card field the launcher reads pictures from
  local FIELDS = {
    "name","desc","mapName","subCategoryName","image","index","minPlayerSize","maxPlayerSize",
    "minPartySize","maxPartySize","timeLimit","scoreLimit","numRounds","isNew","isFeatured","gamemodekey",
    "xpScale","weaponXpScale","battlePassXpScale","isLimitedTime","ID","playMenuRef","tags","missionName",
    "startTime","endTime","isTimerHidden","isOneParty","isRestrictF2P","isCasualQuickplay",
    "isZMSurvivalPlaylist","ZMCursedTierMin","ZMCursedTierMax","isOpen","isPersistentLobby","isExternal",
    "attestationPolicy"
  }
  local CATEGORY_FIELDS = { "index","name","disabled","type","desc","image","playMenuRef","tags","startTime","endTime" }

  -- our maps: key = layout dvar stem used by mods/blackwing_rooms (bw_<key>, bw_<key>_props, bw_<key>_play).
  -- image = picture name (Kronos mod images are global); image_needs = Lua global of the mod that ships that picture
  -- (missing -> BO7's own base-map picture). active = the old single-map mod's dvar (its loading picture / GSC).
  local CUSTOM = {
    { key = "blackwing", title = "Blackwing Station", map = "zm_sat_ruby", image = "blackwing_menu_banner",
      active = "bw_station_active",
      desc = "Blackwing Station: Outbreak rebuilt on Astra Malorum: floor plan, props and the playable doors / machines." },
    { key = "mustafar", title = "Battlefront: Mustafar", map = "zm_sat_hornet", image = "mustafar_survival_card",
      image_needs = "MUSTAFAR_SURVIVAL_MOD", active = "bw_mustafar_active",
      desc = "Battlefront: Mustafar rebuilt on Kowakujo: floor plan, props and the playable doors / machines." },
    { key = "harvest_feast", title = "Harvest Feast", map = "zm_sat_firefly", image = "harvest_feast_card",
      image_needs = "HARVEST_FEAST_MOD", active = "bw_harvest_active",
      desc = "Harvest Feast rebuilt on Ashes of the Damned: floor plan, props and the playable doors / machines." },
  }
  -- rows the older single-map mods add for the same maps: { their row id, their source row, our map key }
  local OLD_ROWS = {
    { 1000000300, 1000000008, "blackwing" }, { 1000000301, 1000000009, "blackwing" },
    { 1000000302, 1000000068, "blackwing" }, { 1000000303, 1000000069, "blackwing" },
    { 1000000320, 1000000000, "blackwing" }, { 1000000321, 1000000001, "blackwing" },
    { 1000000304, 1000000010, "mustafar" }, { 1000000305, 1000000011, "mustafar" },
    { 1000000306, 1000000070, "mustafar" }, { 1000000307, 1000000071, "mustafar" },
    { 1000000322, 1000000000, "mustafar" }, { 1000000323, 1000000001, "mustafar" },
    { 1000000308, 1000000008, "harvest_feast" }, { 1000000309, 1000000009, "harvest_feast" },
    { 1000000310, 1000000068, "harvest_feast" }, { 1000000311, 1000000069, "harvest_feast" },
    { 1000000324, 1000000000, "harvest_feast" }, { 1000000325, 1000000001, "harvest_feast" },
  }
  local OUR_SECTION_LO, OUR_SECTION_HI = 1000000500, 1000000549
  local BASE_MAPS = { "zm_sat_ruby", "zm_sat_firefly", "zm_sat_mantis", "zm_sat_locust", "zm_sat_hornet", "zm_sat_scarab" }

  -- candidate source rows per mode (category playMenuRef) and base map: { solo ids }, { squad ids }.
  -- plain numbers = BO7's own rows; 10000000xx = the Kronos launcher's rows. First one present in the menu is used.
  local SRC = {
    sat_zm_category_classic = {
      zm_sat_ruby = { { 72 }, { 50, 217 } }, zm_sat_firefly = { { 58 }, { 24, 223 } },
      zm_sat_mantis = { { 1000000000 }, { 1000000001 } }, zm_sat_locust = { { 1000000002 }, { 1000000003 } },
      zm_sat_hornet = { { 1000000004 }, { 1000000005 } }, zm_sat_scarab = { { 1000000006 }, { 1000000007 } },
    },
    sat_zm_category_guided = {
      zm_sat_ruby = { { 287 }, { 285, 286 } }, zm_sat_firefly = { { 290 }, { 288, 289 } },
      zm_sat_hornet = { { 1000000035 }, { 1000000033, 1000000034 } },
    },
    sat_zm_category_survival = {
      zm_sat_ruby = { { 1000000010 }, { 1000000011 } }, zm_sat_firefly = { { 1000000008 }, { 1000000009 } },
      zm_sat_hornet = { { 1000000016 }, { 1000000017 } },
    },
    sat_zm_category_r_mod = {
      zm_sat_ruby = { { 416 }, { 414, 415 } }, zm_sat_firefly = { { 197 }, { 172, 417 } },
      zm_sat_hornet = { { 1000000031 }, { 1000000030, 1000000032 } },
    },
    sat_zm_category_r_mod_survival = {
      zm_sat_ruby = { { 1000000070 }, { 1000000071 } }, zm_sat_firefly = { { 1000000068 }, { 1000000069 } },
      zm_sat_hornet = { { 1000000076 }, { 1000000077 } },
    },
  }
  -- BO7 modes that get a BLACKWING STATION section (row ids base + map slot * 2 + squad)
  local SECTIONS = {
    { ref = "sat_zm_category_classic", base = 1000000500 },
    { ref = "sat_zm_category_guided", base = 1000000510 },
    { ref = "sat_zm_category_survival", base = 1000000520 },
    { ref = "sat_zm_category_r_mod", base = 1000000530 },
    { ref = "sat_zm_category_r_mod_survival", base = 1000000540 },
  }
  -- MODE MAKER BEGIN (generated 11-29 15:25 by tools\mode_maker.pyw from data\modes\modes.json: edit there, not here)
  -- our modes: index = Select Match mode, base = first of its 18 map rows (base + map slot * 2 + squad);
  -- plain = starts from PLAIN (below), then its own dv; image = its picture (nil = MODE_IMAGE)
  local MODES = {
    { index = 1000001100, ref = "bw_zm_category_outbreak", base = 1000000400, title = "Blackwing Outbreak",
      desc = "Blackwing Station rules: 2x XP, faster movement, +2,500 start points, fast health regen.",
      dv = { { "bw_xp_mult", "2" }, { "bw_speed", "1.15" }, { "bw_force_jump", "0" }, { "bw_godmode", "0" },
        { "bw_inf_ammo", "0" }, { "bw_gungame", "0" }, { "bw_sw_gauntlet", "0" }, { "bw_start_points", "2500" },
        { "bw_fast_regen", "1" } } },
    { index = 1000001101, ref = "bw_zm_category_gungame", base = 1000000420, title = "Gun Gauntlet",
      desc = "Gun Game: every 10 kills moves you up a 19-gun Star Wars ladder (SE-14 to Kyber Disruptor). 3x XP.",
      dv = { { "bw_xp_mult", "3" }, { "bw_speed", "1.15" }, { "bw_force_jump", "0" }, { "bw_godmode", "0" },
        { "bw_inf_ammo", "0" }, { "bw_gungame", "0" }, { "bw_sw_gauntlet", "1" }, { "bw_start_points", "0" },
        { "bw_fast_regen", "1" } } },
    { index = 1000001102, ref = "bw_zm_category_sith", base = 1000000440, title = "Sith Overdrive",
      desc = "Overpowered Sith: infinite ammo, Force jump, 1.4x speed, +10,000 start points, 4x XP.",
      dv = { { "bw_xp_mult", "4" }, { "bw_speed", "1.4" }, { "bw_force_jump", "1" }, { "bw_godmode", "0" },
        { "bw_inf_ammo", "1" }, { "bw_gungame", "0" }, { "bw_sw_gauntlet", "0" }, { "bw_start_points", "10000" },
        { "bw_fast_regen", "1" } } },
    { index = 1000001103, ref = "bw_zm_category_sandbox", base = 1000000460, title = "Force Sandbox",
      desc = "Sandbox: god mode, infinite ammo, Force jump, 1.5x speed, +50,000 start points, 5x XP.",
      dv = { { "bw_xp_mult", "5" }, { "bw_speed", "1.5" }, { "bw_force_jump", "1" }, { "bw_godmode", "1" },
        { "bw_inf_ammo", "1" }, { "bw_gungame", "0" }, { "bw_sw_gauntlet", "0" }, { "bw_start_points", "50000" },
        { "bw_fast_regen", "1" } } },
    { index = 1000001104, ref = "bw_zm_category_classic", base = 1000000600, title = "Classic",
      plain = true,
      desc = "BO3 Classic: the map as it is, normal speed and points, no presets. 2x XP.",
      dv = { { "bw_game_mode", "classic" } } },
    { index = 1000001105, ref = "bw_zm_category_directed", base = 1000000620, title = "Directed (Blackwing)",
      template = "sat_zm_category_guided", plain = true,
      desc = "BO3 Directed on BO7's own Directed mode: the quest guides you, with our three maps added. 2x XP.",
      dv = { { "bw_game_mode", "directed" } } },
    { index = 1000001106, ref = "bw_zm_category_lockdown", base = 1000000640, title = "Lockdown",
      plain = true,
      desc = "BO3 Lockdown: no door can be bought all match. The squad splits into teams of 2, each team placed past a different door. Use what is in your room.",
      dv = { { "bw_game_mode", "lockdown" }, { "bw_bf_lockdown", "1" }, { "bw_bf_teams", "2" } } },
    { index = 1000001107, ref = "bw_zm_category_holocron", base = 1000000660, title = "Capture the Holocron",
      plain = true,
      desc = "Battlefront one-flag CTF: grab the holocron out on the map and carry it back to base. A capture pays the squad (carrier x2) and drops a power-up.",
      dv = { { "bw_game_mode", "holocron" }, { "bw_bf_holocron", "1" } } },
    { index = 1000001108, ref = "bw_zm_category_hunt", base = 1000000680, title = "Hunt",
      plain = true,
      desc = "Battlefront Hunt: from round 5, every 5th round a huge Hunter chases one player for 90 s. Survive it for points, kill it for double and a Max Ammo.",
      dv = { { "bw_game_mode", "hunt" }, { "bw_bf_hunt", "1" } } },
  }
  local MODE_TEMPLATE = "sat_zm_category_classic"
  local MODE_INDEX = {}
  -- plain modes start from these rules (their own dvars after these)
  local PLAIN = { { "bw_xp_mult", "2" }, { "bw_speed", "1.0" }, { "bw_force_jump", "0" }, { "bw_godmode", "0" },
    { "bw_inf_ammo", "0" }, { "bw_gungame", "0" }, { "bw_sw_gauntlet", "0" }, { "bw_start_points", "0" },
    { "bw_fast_regen", "0" }, { "bw_bf_lockdown", "0" }, { "bw_bf_teams", "0" }, { "bw_bf_holocron", "0" },
    { "bw_bf_hunt", "0" } }
  for _, m in ipairs(MODES) do
    m.template = m.template or MODE_TEMPLATE; MODE_INDEX[m.index] = true
    if m.plain then
      local dv = {}
      for _, d in ipairs(PLAIN) do dv[#dv + 1] = d end
      for _, d in ipairs(m.dv) do dv[#dv + 1] = d end
      m.dv = dv
    end
  end
  -- MODE MAKER END
  local MODE_IMAGE = "blackwing_menu_banner" -- ships in mods/blackwing_menu/images, so it is there whenever this file is

  -- ------------------------------------------------------------------ helpers
  local function slot(t, s)
    if type(t) ~= "table" then return end
    local v = rawget(t, s); if v ~= nil then return v, s end
    local k = hash(s); v = rawget(t, k); if v ~= nil then return v, k end
  end
  local function member(t, s)
    local v = slot(t, s); if v ~= nil then return v end
    if type(t) ~= "table" and type(t) ~= "userdata" then return end
    local ok; ok, v = pcall(function() return t[s] end)
    if ok and v ~= nil then return v end
    ok, v = pcall(function() return t[hash(s)] end); if ok then return v end
  end
  local function path(t, ...)
    for i = 1, select("#", ...) do t = member(t, select(i, ...)); if t == nil then return end end
    return t
  end
  local function pack(...) return { n = select("#", ...), ... } end
  local function copy(t) local o = {}; for k, v in pairs(t) do o[k] = v end; return o end
  local function put(t, n, v) local _, k = slot(t, n); rawset(t, k or hash(n), v) end
  local function pair(c, p) return tostring(c) .. ":" .. tostring(p) end
  local function hook(o, n, make)
    local orig, k = slot(o, n)
    if type(orig) ~= "function" then error("missing hook: " .. n) end
    rawset(o, k, make(orig))
  end
  local function mine(e) return type(e) == "table" and e.category_ref == OWNER end
  local function asset(s)
    if type(ahash) ~= "function" then return nil end
    local ok, v = pcall(ahash, s); if ok then return v end
  end
  local function is_ref(v, name) return v ~= nil and (v == name or v == asset(name)) end
  local IMAGE_KEY_H
  do local ok, v = pcall(hash, IMAGE_KEY); if ok then IMAGE_KEY_H = v end end

  local function set_dvar(name, val)
    local eng = rawget(G, "Engine")
    local ex = slot(eng, "ExecNow") or slot(eng, "0xeb81a5136c5503e4")
    if type(ex) == "function" then pcall(ex, "set " .. name .. " \"" .. tostring(val) .. "\"", 0) end
  end
  local function dvar_text(name)
    local get = slot(rawget(G, "Dvar"), "0x254084d7ca2317bb") or slot(rawget(G, "Dvar"), "GetDvarString")
    local push = type(C) == "table" and C.PushXHashDvar
    if type(get) ~= "function" or type(push) ~= "function" then return nil end
    local ok, v = pcall(function() return get(push(name)) end)
    if ok and type(v) == "string" then return v end
  end
  local function in_frontend()
    local f = slot(rawget(G, "Engine"), "InFrontend")
    if type(f) ~= "function" then return nil end
    local ok, v = pcall(f)
    if ok and type(v) == "boolean" then return v end
  end

  -- pictures: ours unless bw_native_modes_img 0, or the mod that ships the picture is not loaded (-> nil = BO7's own)
  local function own_pictures() return dvar_text("bw_native_modes_img") ~= "0" end
  local function custom_image(c)
    if type(c) ~= "table" or not own_pictures() then return nil end
    if c.image_needs and rawget(G, c.image_needs) == nil then return nil end
    return c.image
  end

  -- every dvar this file may change (restored when a non-Blackwing row starts / after our match)
  local TOUCHED = { "bw_enabled" }
  local DEFAULTS = { bw_enabled = "1", bw_xp_mult = "2", bw_speed = "1.0" } -- = blackwing_menu defaults; others "0"
  local SAVE_DVAR, ROW_DVAR, SEEN_DVAR = "bw_native_saved", "bw_native_row", "bw_native_seen"
  do
    local seen = { bw_enabled = true }
    local function add(n) if not seen[n] then seen[n] = true; TOUCHED[#TOUCHED + 1] = n end end
    for _, m in ipairs(MODES) do
      for _, d in ipairs(m.dv) do add(d[1]) end
    end
    for _, c in ipairs(CUSTOM) do
      add("bw_" .. c.key); add("bw_" .. c.key .. "_props"); add("bw_" .. c.key .. "_play")
      if c.active then add(c.active) end
    end
  end
  local function row_pending()
    local v = dvar_text(ROW_DVAR)
    return v ~= nil and v ~= "" and v ~= "0"
  end
  local function restore(why)
    local s = A.saved
    if not s then
      if not row_pending() then return end
      s = {}
      for item in string.gmatch(dvar_text(SAVE_DVAR) or "", "[^;]+") do
        local n, v = string.match(item, "^([%w_]+)=(.*)$")
        if n then s[n] = v end
      end
    end
    A.saved = nil; A.match_seen = false
    for _, n in ipairs(TOUCHED) do
      local v = s[n]
      if v == nil or v == "" then v = DEFAULTS[n] or "0" end
      set_dvar(n, v)
    end
    set_dvar(ROW_DVAR, "0"); set_dvar(SAVE_DVAR, ""); set_dvar(SEEN_DVAR, "0")
    log("restored " .. #TOUCHED .. " dvars (" .. tostring(why or "non-Blackwing start") .. ")")
  end
  local function apply(r)
    restore("switching rows")
    local s, parts = {}, {}
    for _, n in ipairs(TOUCHED) do
      local v = dvar_text(n) or ""
      if string.find(v, "[;=\"]") then v = "" end
      s[n] = v; parts[#parts + 1] = n .. "=" .. v
    end
    A.saved = s; A.match_seen = false
    set_dvar(SAVE_DVAR, table.concat(parts, ";")); set_dvar(ROW_DVAR, tostring(r.id)); set_dvar(SEEN_DVAR, "0")
    if r.mode then
      set_dvar("bw_enabled", "1")
      for _, d in ipairs(r.mode.dv) do set_dvar(d[1], d[2]) end
    end
    for _, c in ipairs(CUSTOM) do
      local on = (r.custom and r.custom.key == c.key) and "1" or "0"
      set_dvar("bw_" .. c.key, on); set_dvar("bw_" .. c.key .. "_props", on); set_dvar("bw_" .. c.key .. "_play", on)
      if c.active then set_dvar(c.active, on) end
    end
    log("start row " .. r.id .. " (" .. (r.mode and r.mode.title or "section") .. " / " .. r.title .. ") -> launch "
      .. tostring(r.launch) .. " on " .. tostring(r.map))
  end
  -- called from hooks that run while a match loads / runs: marks "our match happened" for the restore on return
  local function seen_match()
    if A.match_seen or in_frontend() ~= false then return end
    if A.saved or row_pending() then A.match_seen = true; set_dvar(SEEN_DVAR, "1") end
  end

  -- ------------------------------------------------------------------ install
  local function install()
    if A.installed then return true end
    local state = rawget(G, "LUMEN_ZM_LOCAL_START")
    local cat = type(state) == "table" and rawget(state, "catalogue")
    if type(cat) ~= "table" or type(cat.by_id) ~= "table" or type(cat.by_pair) ~= "table"
      or type(cat.categories) ~= "table" or type(cat.publish) ~= "function" then return false end
    local prev = rawget(cat, "bw_native_modes")
    if type(prev) == "table" and prev.installed then A = prev; return true end
    local engine, lobby, playlist, pm = rawget(G, "Engine"), rawget(G, "Lobby"), rawget(G, "Playlist"), rawget(G, "PLAY_MENU")
    local ctor = member(member(rawget(G, "LUI"), "DataSourceInGlobalModel"), "new")
    local fe = slot(engine, "InFrontend")
    local pid = member(member(lobby, "PartyUIData"), "PLAYLIST_ID")
    if type(ctor) ~= "function" or type(fe) ~= "function" or pid == nil then return false end
    for _, req in ipairs({
      { lobby, "0x10ee58fa8f81e28a" }, { playlist, "DoPlaylistId" }, { playlist, "0x2d93afc74cfe7ce0" },
      { playlist, "0xcf9235692c85c724" }, { lobby, "0xbe6e03a0292da533" }, { pm, "0x15b97d8cf426b333" },
      { pm, "0x9ae1e225e2dd2df4" }, { pm, "0x2792b7f52ad7cc62" }
    }) do
      if type((slot(req[1], req[2]))) ~= "function" then return false end
    end

    local function read(p) local d = ctor(p); return member(d, "GetValue")(d, 0) end
    local function write(p, v) if v == nil then return end; local d = ctor(p); member(d, "SetValue")(d, 0, v) end
    local function commit(p, v) if v == nil then return end; if read(p) ~= v then write(p, v) end end

    local function card_alias(cref, source_ref, title, desc, image)
      A.card_sources[cref] = source_ref
      A.card_info[cref] = { title = title, desc = desc, image = image }
    end

    -- one pass over the model: categories with their rows
    local function scan()
      local count = read(BASE .. ".count")
      if type(count) ~= "number" or count < 1 or count > 256 or count % 1 ~= 0 then return nil end
      local cats, by_index, where = {}, {}, {}
      for c = 0, count - 1 do
        local prefix = BASE .. "." .. c .. ".playlist"
        local n = read(prefix .. ".count")
        if type(n) ~= "number" or n < 0 or n > 512 or n % 1 ~= 0 then n = 0 end
        local k = { c = c, index = read(BASE .. ".index." .. c), ref = read(BASE .. ".playMenuRef." .. c),
          prefix = prefix, n = n, ids = {} }
        for p = 0, n - 1 do
          local id = read(prefix .. ".ID." .. p)
          if id ~= nil then k.ids[id] = p; if where[id] == nil then where[id] = { cat = k, p = p } end end
        end
        cats[#cats + 1] = k
        if k.index ~= nil then by_index[k.index] = k end
      end
      return { count = count, cats = cats, by_index = by_index, where = where }
    end
    local function find_cat(S, ref)
      for _, k in ipairs(S.cats) do if is_ref(k.ref, ref) then return k end end
    end
    -- the BO7 category whose list the launcher's list hook uses for category k (Kronos modes map to a native one)
    local function native_cat(S, k)
      local reg = cat.categories[k.index]
      if type(reg) == "table" and reg.native_index ~= nil then return S.by_index[reg.native_index] end
      return k
    end

    -- where a source row lives and which BO7 template backs it
    local function source_info(S, id)
      local e = cat.by_id[id]
      if type(e) == "table" and not mine(e) then
        if type(e.prefix) == "string" and e.playlist_index ~= nil and read(e.prefix .. ".ID." .. e.playlist_index) == id then
          return { id = id, prefix = e.prefix, p = e.playlist_index, template_id = e.template_id,
            source_category = e.source_category, template_index = e.template_index }
        end
        return nil
      end
      local w = S.where[id]
      if w and w.cat.index ~= nil and cat.categories[w.cat.index] == nil then
        local ti = read(w.cat.prefix .. ".index." .. w.p)
        if ti == nil then ti = w.p end
        return { id = id, prefix = w.cat.prefix, p = w.p, template_id = id, source_category = w.cat.index, template_index = ti }
      end
    end
    local function pick(S, list, template_cat)
      if type(list) ~= "table" or not template_cat then return nil end
      for _, id in ipairs(list) do
        local si = source_info(S, id)
        if si and template_cat.ids[si.template_id] ~= nil then return si end
      end
    end

    local function make_entry(spec, si, target_index, prefix, pos)
      local row = {}
      for _, f in ipairs(FIELDS) do row[f] = read(si.prefix .. "." .. f .. "." .. si.p) end
      row.ID = spec.id; row.index = pos
      local byid = slot(playlist, "0xcf9235692c85c724")
      local raw = byid(si.id)
      if type(raw) ~= "table" then error("no playlist metadata for source " .. tostring(si.id)) end
      local md = copy(raw)
      if spec.custom then
        local cref = CARD_PREFIX .. spec.id
        local img = custom_image(spec.custom)
        if row.playMenuRef ~= nil and row.playMenuRef ~= cref then
          card_alias(cref, row.playMenuRef, spec.custom.title, spec.custom.desc, img)
        end
        row.name = spec.custom.title; row.desc = spec.custom.desc; row.playMenuRef = cref
        if img then row.image = img end -- else keep the source row's own BO7 picture
        row.subCategoryName = SECTION
        put(md, "name", row.name); put(md, "desc", row.desc); put(md, "playMenuRef", cref)
        if row.image ~= nil then put(md, "image", row.image) end
        put(md, "subCategoryName", SECTION)
      end
      put(md, "ID", spec.id)
      return {
        id = spec.id, source_id = si.id, menu_id = si.id, template_id = si.template_id,
        category = target_index, playlist_index = pos, template_index = si.template_index,
        source_category = si.source_category, prefix = prefix, row = row, metadata = md, category_ref = OWNER
      }
    end
    local function write_entry(e)
      for _, f in ipairs(FIELDS) do if f ~= "ID" then commit(e.prefix .. "." .. f .. "." .. e.playlist_index, e.row[f]) end end
      commit(e.prefix .. ".lumenLocalOwner." .. e.playlist_index, OWNER)
      commit(e.prefix .. ".ID." .. e.playlist_index, e.id)
    end

    -- one-time log of what BO7's Select Match model holds (sections, pictures)
    local function diag(S)
      if A.diag_done then return end
      A.diag_done = true
      for _, k in ipairs(S.cats) do
        local subs, seen = {}, {}
        for p = 0, math.min(k.n, 40) - 1 do
          local s = tostring(read(k.prefix .. ".subCategoryName." .. p))
          if not seen[s] then seen[s] = true; subs[#subs + 1] = s end
        end
        local img = read(BASE .. ".image." .. k.c)
        local rimg = k.n > 0 and read(k.prefix .. ".image.0") or nil
        log("model cat " .. k.c .. " index=" .. tostring(k.index) .. " ref=" .. tostring(k.ref)
          .. " name=" .. tostring(read(BASE .. ".name." .. k.c)) .. " type=" .. tostring(read(BASE .. ".type." .. k.c))
          .. " tags=" .. tostring(read(BASE .. ".tags." .. k.c)) .. " disabled=" .. tostring(read(BASE .. ".disabled." .. k.c))
          .. " rows=" .. k.n .. " sub=" .. table.concat(subs, "|")
          .. " image=" .. type(img) .. ":" .. tostring(img) .. " row0image=" .. type(rimg) .. ":" .. tostring(rimg))
      end
    end

    -- plan of everything we publish, no model writes (so rows can be re-planned after the clean-up below)
    local function plan(S)
      local P = { entries = {}, rows = {}, skipped = {}, cats = {}, counts = {}, ids = {}, keys = {} }
      -- 1) our modes: category slot + rows (each mode cloned from its template mode: Standard, or Directed)
      local next_pos = S.count
      for _, m in ipairs(MODES) do
        local tc = find_cat(S, m.template)
        if not (tc and cat.categories[tc.index] == nil) then
          P.notemplate = (P.notemplate and (P.notemplate .. ", ") or "") .. m.title .. " (" .. m.template .. ")"
        else
          local srcs = SRC[m.template]
          local k = S.by_index[m.index]
          if not k then
            k = { c = next_pos, index = m.index, ref = m.ref, prefix = BASE .. "." .. next_pos .. ".playlist", n = 0,
              ids = {}, new = true }
            next_pos = next_pos + 1
          end
          P.cats[#P.cats + 1] = { m = m, k = k, tc = tc }
          local list = {}
          for s, map in ipairs(BASE_MAPS) do
            if srcs[map] then list[#list + 1] = { slot = s - 1, map = map } end
          end
          for s, c in ipairs(CUSTOM) do list[#list + 1] = { slot = #BASE_MAPS + s - 1, map = c.map, custom = c } end
          local pos_row = 0
          for _, it in ipairs(list) do
            for sq = 1, 2 do
              local id = m.base + it.slot * 2 + (sq - 1)
              local si = pick(S, srcs[it.map] and srcs[it.map][sq], tc)
              if si then
                local e = make_entry({ id = id, custom = it.custom }, si, m.index, k.prefix, pos_row)
                P.entries[#P.entries + 1] = e
                P.rows[id] = { id = id, launch = si.id, map = it.map, mode = m, custom = it.custom,
                  title = it.custom and it.custom.title or tostring(e.row.name) }
                pos_row = pos_row + 1
              else P.skipped[#P.skipped + 1] = m.title .. "/" .. it.map .. "/" .. sq end
            end
          end
          P.counts[#P.counts + 1] = { k.prefix .. ".count", pos_row }
        end
      end
      -- 2) BLACKWING STATION section in BO7's own modes
      for _, sec in ipairs(SECTIONS) do
        local k = find_cat(S, sec.ref)
        local nk = k and native_cat(S, k)
        if k and nk and k.index ~= nil then
          local n = k.n
          for s, c in ipairs(CUSTOM) do
            for sq = 1, 2 do
              local id = sec.base + (s - 1) * 2 + (sq - 1)
              local si = pick(S, SRC[sec.ref][c.map] and SRC[sec.ref][c.map][sq], nk)
              if si then
                local pos = k.ids[id]
                if pos == nil then pos = n; n = n + 1 end
                P.entries[#P.entries + 1] = make_entry({ id = id, custom = c }, si, k.index, k.prefix, pos)
                P.rows[id] = { id = id, launch = si.id, map = c.map, custom = c, title = c.title }
                P.keys[pair(k.index, c.key)] = true
              else P.skipped[#P.skipped + 1] = sec.ref .. "/" .. c.map .. "/" .. sq end
            end
          end
          if n ~= k.n then P.counts[#P.counts + 1] = { k.prefix .. ".count", n } end
        else P.skipped[#P.skipped + 1] = sec.ref .. " (mode not in menu)" end
      end
      for _, e in ipairs(P.entries) do P.ids[e.id] = true end
      return P
    end

    -- old single-map mod rows that duplicate one of ours in the same mode -> hidden; returns hide list + model rows
    -- to take out (theirs already in the list, and our own stale BLACKWING STATION rows that are no longer planned)
    local function duplicates(S, P)
      local hide, drop = {}, {}
      if dvar_text("bw_native_dedupe") ~= "0" then
        for _, o in ipairs(OLD_ROWS) do
          local w = S.where[o[1]]
          local ci = w and w.cat.index
          if ci == nil then
            local se = cat.by_id[o[2]]
            if type(se) == "table" and not mine(se) then ci = se.category end
          end
          if ci ~= nil and P.keys[pair(ci, o[3])] then
            hide[#hide + 1] = o
            if w then drop[#drop + 1] = { k = w.cat, p = w.p } end
          end
        end
      end
      for _, k in ipairs(S.cats) do
        if not (type(k.index) == "number" and MODE_INDEX[k.index]) then
          for id, p in pairs(k.ids) do
            if type(id) == "number" and id >= OUR_SECTION_LO and id <= OUR_SECTION_HI and not P.ids[id] then
              drop[#drop + 1] = { k = k, p = p }
            end
          end
        end
      end
      return hide, drop
    end

    -- take rows out of a mode's list: later rows move up one slot (model + every catalogue entry that points at them)
    local function drop_rows(drop)
      local per = {}
      for _, d in ipairs(drop) do
        local g = per[d.k.prefix]
        if not g then g = { k = d.k, gone = {} }; per[d.k.prefix] = g end
        g.gone[d.p] = true
      end
      local removed = 0
      for prefix, g in pairs(per) do
        local n = read(prefix .. ".count")
        if type(n) == "number" and n >= 0 and n <= 512 and n % 1 == 0 then
          local moves, dst, first = {}, 0, nil
          for p = 0, n - 1 do
            if g.gone[p] then
              if first == nil then first = p end
            else
              if first ~= nil and dst ~= p then
                for _, f in ipairs(FIELDS) do
                  if f ~= "ID" and f ~= "index" then write(prefix .. "." .. f .. "." .. dst, read(prefix .. "." .. f .. "." .. p)) end
                end
                write(prefix .. ".lumenLocalOwner." .. dst, read(prefix .. ".lumenLocalOwner." .. p))
                write(prefix .. ".ID." .. dst, read(prefix .. ".ID." .. p))
                write(prefix .. ".index." .. dst, dst)
                moves[p] = dst
              end
              dst = dst + 1
            end
          end
          write(prefix .. ".count", dst)
          removed = removed + (n - dst)
          -- catalogue: forget entries of removed rows, move entries of shifted rows
          local touched = {}
          for id, e in pairs(cat.by_id) do
            if type(e) == "table" and e.prefix == prefix and type(e.playlist_index) == "number"
              and (g.gone[e.playlist_index] or moves[e.playlist_index]) then
              touched[#touched + 1] = { id = id, e = e }
            end
          end
          for _, t in ipairs(touched) do
            local key = pair(t.e.category, t.e.playlist_index)
            if cat.by_pair[key] == t.e then cat.by_pair[key] = nil end
          end
          for _, t in ipairs(touched) do
            local e = t.e
            if g.gone[e.playlist_index] then
              if cat.by_id[t.id] == e then cat.by_id[t.id] = nil end
            else
              e.playlist_index = moves[e.playlist_index]
              if type(e.row) == "table" then e.row.index = e.playlist_index end
              cat.by_pair[pair(e.category, e.playlist_index)] = e
            end
          end
        end
      end
      return removed
    end

    local function publish_all()
      if fe() ~= true then return end
      if dvar_text("bw_native_modes") == "0" then
        if A.saved or row_pending() then pcall(restore, "bw_native_modes 0") end
        return
      end
      -- back in the menu after one of our matches (or after a Lua reload): put the dvars back
      if state.request == nil and ((A.saved and (A.match_seen or dvar_text(SEEN_DVAR) == "1"))
        or (not A.saved and row_pending())) then
        pcall(restore, "back in the menu after a Blackwing match")
      end
      local S = scan(); if not S then return end
      pcall(diag, S)
      local P = plan(S)
      local hide, drop = duplicates(S, P)
      if #drop > 0 then
        local removed = drop_rows(drop)
        once("drop", "took " .. removed .. " duplicate / stale rows out of the map lists")
        S = scan(); if not S then return end
        P = plan(S)
        hide = duplicates(S, P)
      end

      -- our mode categories
      for _, it in ipairs(P.cats) do
        local m, k, tc = it.m, it.k, it.tc
        for _, f in ipairs(CATEGORY_FIELDS) do
          local v = read(BASE .. "." .. f .. "." .. tc.c)
          if f == "index" then v = m.index
          elseif f == "name" then v = m.title
          elseif f == "desc" then v = m.desc
          elseif f == "playMenuRef" then v = m.ref
          elseif f == "image" and own_pictures() then
            -- keep the value type BO7 uses there (string picture name); anything else -> keep Standard's picture
            if v == nil or type(v) == "string" then v = m.image or MODE_IMAGE end
          end
          commit(BASE .. "." .. f .. "." .. k.c, v)
        end
        if k.new then
          commit(k.prefix .. ".count", 0)
          if (read(BASE .. ".count") or 0) <= k.c then commit(BASE .. ".count", k.c + 1) end
          k.new = nil
        end
        cat.categories[m.index] = { native_index = tc.index, position = k.c,
          spec = { ref = m.ref, index = m.index, template_ref = m.template, image_key = IMAGE_KEY } }
        local img = own_pictures() and (m.image or MODE_IMAGE) or nil
        card_alias(m.ref, tc.ref, m.title, m.desc, img)
        local a = asset(m.ref); if a ~= nil then card_alias(a, tc.ref, m.title, m.desc, img) end
        local okh, hv = pcall(hash, m.ref); if okh and hv ~= nil then card_alias(hv, tc.ref, m.title, m.desc, img) end
        A.mode_slots[m.index] = k.c
        A.tpls[m.template] = { index = tc.index, c = tc.c, name = read(BASE .. ".name." .. tc.c),
          desc = read(BASE .. ".desc." .. tc.c) }
      end
      if P.notemplate then once("notemplate", "template mode not in the menu yet, these modes wait: " .. P.notemplate) end
      for _, c in ipairs(P.counts) do commit(c[1], c[2]) end

      -- swap our catalogue entries in one go (+ reserve the hidden old-mod IDs), then write the model rows
      for id, e in pairs(cat.by_id) do if mine(e) then cat.by_id[id] = nil end end
      for key, e in pairs(cat.by_pair) do if mine(e) then cat.by_pair[key] = nil end end
      for _, e in ipairs(P.entries) do
        cat.by_id[e.id] = e
        cat.by_pair[pair(e.category, e.playlist_index)] = e
        if type(cat.unavailable_pairs) == "table" then cat.unavailable_pairs[pair(e.category, e.playlist_index)] = nil end
      end
      local redirect = {}
      for _, o in ipairs(hide) do
        local cur = cat.by_id[o[1]]
        if type(cur) == "table" and cur.category ~= nil and cur.playlist_index ~= nil then
          local key = pair(cur.category, cur.playlist_index)
          if cat.by_pair[key] == cur then cat.by_pair[key] = nil end
        end
        local se = cat.by_id[o[2]]
        -- F7 "Our Maps" starts the old id: send it to our BLACKWING STATION row for the same mode / map / solo-squad
        local sci = type(se) == "table" and se.category or nil
        for _, sec in ipairs(SECTIONS) do
          local sk = find_cat(S, sec.ref)
          if sk and sci ~= nil and sk.index == sci then
            for s, c in ipairs(CUSTOM) do
              local rid = sec.base + (s - 1) * 2 + (o[2] % 2)
              if c.key == o[3] and P.rows[rid] then redirect[o[1]] = rid end
            end
          end
        end
        -- placeholder: no category / position, so no list or pair query ever finds it; the old mod sees the ID taken
        cat.by_id[o[1]] = { id = o[1], category_ref = OWNER, bw_hidden = true, category = "bw_hidden",
          playlist_index = -1, prefix = "", source_id = o[2], menu_id = o[2],
          template_id = type(se) == "table" and se.template_id or o[2], row = {},
          metadata = type(se) == "table" and type(se.metadata) == "table" and se.metadata or {} }
      end
      A.rows = P.rows
      A.redirect = redirect
      for _, e in ipairs(P.entries) do write_entry(e) end
      A.publications = A.publications + 1
      once("pub", "published " .. #MODES .. " modes + " .. #SECTIONS .. " sections: " .. #P.entries .. " rows"
        .. ", held back " .. #hide .. " old-mod duplicate rows"
        .. (#P.skipped > 0 and (", skipped " .. table.concat(P.skipped, ", ")) or ""))
    end
    -- ---------------------------------------------------------------- Select Match rows (v1.2)
    -- BO7 builds Select Match from play-menu cards, not from the model categories, so a mode with an invented ref
    -- gets no row. The rows come from these functions (the launcher filters Project RADS out of the same ones).
    local MENU_FNS = {
      { owner = "PLAY_MENU", key = "0xe6b778578fd0ceca", grouped = false },
      { owner = "PLAY_MENU", key = "0x8bd23c233e881a48", grouped = true },
      { owner = "PLAY_MENU", key = "0x07a629ebdf95b4b3", grouped = true },
      { owner = "Lobby", key = "0x6c04ce0f78723cd7", grouped = false },
    }
    local ZM_REFS = { "sat_zm_category_classic", "sat_zm_category_guided", "sat_zm_category_survival",
      "sat_zm_category_r_mod", "sat_zm_category_daisy", "sat_zm_ztron4_category", "sat_zm_category_starting_room",
      "sat_zm_category_echo", "sat_zm_category_r_mod_survival" }
    -- v1.5: modes BO7 lists on the ADDITIONAL MODES tab of Select Match (the Kronos launcher's own modes). Lobby
    -- 0x6c04ce0f78723cd7 is called once per tab: FEATURED = Standard, Directed, Survival, Cursed Standard, Dead Ops 4;
    -- ADDITIONAL MODES = Starting Room, Rogue Run, Cursed Survival + every other model category (ours included).
    local ADDL_REFS = { "sat_zm_category_starting_room", "sat_zm_category_echo", "sat_zm_category_r_mod_survival" }
    -- dvar bw_native_modes_tab featured = old placement (copies added to FEATURED); anything else = ADDITIONAL MODES
    local function featured_tab() return dvar_text("bw_native_modes_tab") == "featured" end
    local IDX_KEYS = {}
    for _, n in ipairs({ "index", "categoryIndex", "category", "categoryId", "categoryID", "catIndex", "position",
      "categoryPosition", "playlistCategory", "playlistCategoryIndex", "modelIndex" }) do
      IDX_KEYS[n] = true
      local okh, hv = pcall(hash, n); if okh and hv ~= nil then IDX_KEYS[hv] = true end
    end
    local function href(name) local okh, hv = pcall(hash, name); if okh then return hv end end
    -- a menu row's ref matches a category ref (plain string, asset hash or xhash)
    local function same_ref(v, name)
      if v == nil then return false end
      if v == name then return true end
      local a = asset(name); if a ~= nil and v == a then return true end
      local h = href(name); return h ~= nil and v == h
    end
    -- the same kind of value as v, for ref name
    local function ref_like(v, tref, name)
      if v == tref then return name end
      local a = asset(tref); if a ~= nil and v == a then return asset(name) end
      return href(name)
    end
    local function row_ref(r)
      if type(r) ~= "table" then return nil end
      local okr, v = pcall(member, r, "playlistRef"); if okr then return v end
    end
    local function row_children(r)
      if type(r) ~= "table" then return nil end
      local okr, v = pcall(function() return r.rowData end)
      if okr and type(v) == "table" then return v end
    end
    local function describe(r)
      if type(r) ~= "table" then return type(r) .. ":" .. tostring(r) end
      local parts, n = {}, 0
      for k, v in pairs(r) do
        n = n + 1; if n > 30 then parts[#parts + 1] = "..."; break end
        local s
        if type(v) == "table" then s = "table#" .. #v else s = type(v) .. ":" .. string.sub(tostring(v), 1, 70) end
        parts[#parts + 1] = tostring(k) .. "=" .. s
      end
      return "{" .. table.concat(parts, " ") .. "}"
    end
    -- copy of the template mode's row (Standard / Directed) for mode m: every template value (ref, index, model slot,
    -- name, text) -> ours
    local function clone_row(r, m, depth)
      local T = A.tpls[m.template]
      local slot_c = A.mode_slots[m.index]
      local o, swapped = {}, {}
      for k, v in pairs(r) do
        local nv = v
        if same_ref(v, m.template) then
          nv = ref_like(v, m.template, m.ref)
        elseif type(v) == "string" then
          if T.name ~= nil and v == T.name then nv = m.title
          elseif T.desc ~= nil and T.desc ~= "" and v == T.desc then nv = m.desc
          elseif slot_c ~= nil then
            local head = BASE .. "." .. tostring(T.c)
            if v == head or string.sub(v, 1, #head + 1) == head .. "." then nv = BASE .. "." .. slot_c .. string.sub(v, #head + 1) end
          end
        elseif type(v) == "number" then
          if v == T.index then nv = m.index
          elseif slot_c ~= nil and v == T.c and IDX_KEYS[k] then nv = slot_c end
        elseif type(v) == "table" then
          if depth < 2 and getmetatable(v) == nil then nv = clone_row(v, m, depth + 1) end
        end
        if nv ~= v then swapped[#swapped + 1] = tostring(k) end
        o[k] = nv
      end
      local mt = getmetatable(r); if type(mt) == "table" then setmetatable(o, mt) end
      return o, swapped
    end
    -- rows = one list BO7 built; returns a new list with our modes after the last Zombies mode, or rows unchanged
    local function inject_rows(rows, depth, fkey)
      if type(rows) ~= "table" or depth > 3 then return rows, false end
      local changed, items = false, {}
      for i, r in ipairs(rows) do
        local item = r
        local kids = row_children(r)
        if kids then
          local nk, ch = inject_rows(kids, depth + 1, fkey)
          if ch then
            item = {}; for k, v in pairs(r) do item[k] = v end; item.rowData = nk
            local mt = getmetatable(r); if type(mt) == "table" then setmetatable(item, mt) end
            changed = true
          end
        end
        items[i] = item
      end
      local tpl, last, zm, have, refs, at, addl, ours = nil, nil, 0, {}, {}, {}, nil, {}
      for i, r in ipairs(items) do
        local ref = row_ref(r)
        if #refs < 24 then refs[#refs + 1] = tostring(ref) end
        if ref ~= nil then
          if not tpl and same_ref(ref, MODE_TEMPLATE) then tpl = i end
          for _, m in ipairs(MODES) do
            if at[m.template] == nil and same_ref(ref, m.template) then at[m.template] = i end
          end
          for _, z in ipairs(ZM_REFS) do if same_ref(ref, z) then zm = zm + 1; last = i; break end end
          for _, z in ipairs(ADDL_REFS) do if same_ref(ref, z) then addl = i; break end end
          for _, m in ipairs(MODES) do
            if same_ref(ref, m.ref) then have[m.index] = true; last = i; ours[#ours + 1] = i end
          end
        end
      end
      -- v1.5: remember BO7's template rows (Standard / Directed) from whichever list shows them (FEATURED), so the
      -- ADDITIONAL MODES list (no Standard in it) can still get copies of them
      for tref, ti in pairs(at) do A.tpl_rows[tref] = items[ti] end
      local legacy = featured_tab()
      if not legacy then
        -- FEATURED (Standard listed, none of the additional-tab modes): take our rows out, never add them
        if tpl and not addl then
          if #ours > 0 then
            local gone, out = {}, {}
            for _, i in ipairs(ours) do gone[i] = true end
            for i, r in ipairs(items) do if not gone[i] then out[#out + 1] = r end end
            items = out; changed = true
            first("featout" .. fkey, "took " .. #ours .. " of our modes out of the FEATURED list (" .. fkey .. ")")
          end
        elseif addl then
          -- ADDITIONAL MODES (or BO7's all-modes list): ours after the last Zombies mode, in MODES order
          local add, names = {}, {}
          for _, m in ipairs(MODES) do
            local base = at[m.template] and items[at[m.template]] or A.tpl_rows[m.template]
            if base and A.tpls[m.template] and not have[m.index] and type(cat.categories[m.index]) == "table" then
              local c, swapped = clone_row(base, m, 0)
              add[#add + 1] = c; names[#names + 1] = m.title
              first("swap" .. fkey, "menu row copy (" .. fkey .. "): swapped " .. table.concat(swapped, ","))
            end
          end
          if #add > 0 then
            local out = {}
            for i = 1, last do out[#out + 1] = items[i] end
            for _, c in ipairs(add) do out[#out + 1] = c end
            for i = last + 1, #items do out[#out + 1] = items[i] end
            items = out; changed = true
            first("inj" .. fkey, "added " .. #add .. " modes to the ADDITIONAL MODES rows (" .. fkey .. ") after row " .. last
              .. ": " .. table.concat(names, ", "))
          end
          if #add > 0 or #ours > 0 then
            A.menu_injected = A.menu_injected + 1
            first("addl" .. fkey, "our modes are in the ADDITIONAL MODES rows (" .. fkey .. "): " .. (#ours) .. " listed by BO7, "
              .. #add .. " added")
          end
        end
      end
      if depth == 0 or tpl then
        local nkey = "rowsn" .. fkey
        local seen_n = A.logged[nkey] or 0
        local sig = "rows" .. fkey .. ":" .. depth .. ":" .. #items .. ":" .. tostring(tpl)
        if seen_n < 8 and A.logged[sig] == nil then
          A.logged[nkey] = seen_n + 1
          first(sig, "menu rows " .. fkey .. " depth " .. depth .. ": " .. #items .. " rows, Standard at "
            .. tostring(tpl) .. ", zombies modes " .. zm .. ", refs " .. table.concat(refs, "|"))
        end
      end
      if legacy and tpl and zm >= 2 then
        first("tplrow" .. fkey, "menu template row (" .. fkey .. "): " .. describe(items[tpl]))
        local add, names = {}, {}
        for _, m in ipairs(MODES) do
          local ti = at[m.template]
          if ti and A.tpls[m.template] and not have[m.index] and type(cat.categories[m.index]) == "table" then
            local c, swapped = clone_row(items[ti], m, 0)
            add[#add + 1] = c; names[#names + 1] = m.title
            first("swap" .. fkey, "menu row copy (" .. fkey .. "): swapped " .. table.concat(swapped, ","))
          end
        end
        if #add > 0 then
          local out = {}
          for i = 1, last do out[#out + 1] = items[i] end
          for _, c in ipairs(add) do out[#out + 1] = c end
          for i = last + 1, #items do out[#out + 1] = items[i] end
          items = out; changed = true
          A.menu_injected = A.menu_injected + 1
          first("inj" .. fkey, "added " .. #add .. " modes to Select Match rows (" .. fkey .. ") after row " .. last
            .. ": " .. table.concat(names, ", "))
        end
      end
      if not changed then return rows, false end
      for k, v in pairs(rows) do if type(k) ~= "number" then items[k] = v end end
      local mt = getmetatable(rows); if type(mt) == "table" then setmetatable(items, mt) end
      return items, true
    end
    local function menu_wrapper(h, orig)
      return function(...)
        if A.probe == h.key then A.probe_hit = true; return end
        local r = pack(orig(...))
        local self = (...)
        if dvar_text("bw_native_modes") ~= "0" then
          local okw, why = pcall(function()
            if h.grouped then
              local okr, rows = pcall(function() return self._modifiedMenuData end)
              if okr and type(rows) == "table" then
                local nr, ch = inject_rows(rows, 0, h.key)
                if ch then
                  for i = #rows, 1, -1 do rows[i] = nil end
                  for i, row in ipairs(nr) do rows[i] = row end
                end
              end
            else
              local nr, ch = inject_rows(r[1], 0, h.key)
              if ch then r[1] = nr end
            end
          end)
          if not okw then once("menuerr" .. h.key, "Select Match rows (" .. h.key .. ") not changed: " .. tostring(why)) end
        end
        return unpack(r, 1, r.n)
      end
    end
    -- wrap each list function once; if something (the launcher's filter refresh) wrapped it again, a probe call tells
    -- whether ours is still inside (our wrapper answers the probe without calling BO7), so the chain never grows
    local function ensure_menu_hooks()
      for _, h in ipairs(MENU_FNS) do
        local owner = rawget(G, h.owner)
        local cur = slot(owner, h.key)
        if type(cur) == "function" then
          local heads = A.menu_heads[h.key]
          local known = heads ~= nil and heads[cur] == true
          if not known and heads ~= nil then
            A.probe = h.key; A.probe_hit = false
            pcall(cur)
            A.probe = nil
            if A.probe_hit then heads[cur] = true; known = true end
            A.probe_hit = false
          end
          if not known then
            local okh, why = pcall(hook, owner, h.key, function(orig) return menu_wrapper(h, orig) end)
            if okh then
              heads = heads or setmetatable({}, { __mode = "k" })
              heads[slot(owner, h.key)] = true
              A.menu_heads[h.key] = heads
              once("mh" .. h.key, "Select Match row hook on " .. h.owner .. "." .. h.key)
            else
              once("mherr" .. h.key, "Select Match row hook failed on " .. h.owner .. "." .. h.key .. ": " .. tostring(why))
            end
          end
        end
      end
    end

    local function publish(base)
      if base ~= BASE or A.publishing then return end
      A.publishing = true
      local ok, why = pcall(publish_all)
      A.publishing = false
      if not ok then once("err", "publish failed: " .. tostring(why)) end
      pcall(ensure_menu_hooks)
    end

    -- the launcher's pair / id queries see the source row's id for our rows (its records only know those)
    local function spair(orig)
      return function(c, i, ...)
        local k = pair(c, i); local e = cat.by_pair[k]
        if not mine(e) then return orig(c, i, ...) end
        local px = copy(e); px.id = e.source_id; cat.by_pair[k] = px
        local r = pack(pcall(orig, c, i, ...))
        if cat.by_pair[k] == px then cat.by_pair[k] = e end
        if not r[1] then error(r[2], 0) end
        return unpack(r, 2, r.n)
      end
    end
    local function sid(orig)
      return function(id, ...)
        local e = cat.by_id[id]
        if not mine(e) then return orig(id, ...) end
        local px = copy(e); px.id = e.source_id; cat.by_id[id] = px
        local r = pack(pcall(orig, id, ...))
        if cat.by_id[id] == px then cat.by_id[id] = e end
        if not r[1] then error(r[2], 0) end
        return unpack(r, 2, r.n)
      end
    end
    local function select_pl(ctrl, id)
      local ds = path(rawget(G, "_DataSources"), "0xf71428806887f67d", "0x1ccae3b6ef72f533", "0xe14ec899fcdc838f")
      slot(lobby, "0xbe6e03a0292da533")(pid, id)
      if ds then member(ds, "SetValue")(ds, ctrl, id) end
    end

    -- cards: our map rows and our modes show the source card with our title / description / picture
    hook(pm, "0x15b97d8cf426b333", function(orig)
      return function(ref, ...)
        local sref = A.card_sources[ref]
        if sref == nil then return orig(ref, ...) end
        local card = orig(sref, ...)
        if type(card) ~= "table" and type(card) ~= "userdata" then return card end
        local info = A.card_info[ref] or {}
        return setmetatable({ bwnm_card = true, bwnm_title = info.title, bwnm_desc = info.desc },
          { __index = function(_, k)
            local v = card[k]
            if info.image and (k == IMAGE_KEY or (IMAGE_KEY_H ~= nil and k == IMAGE_KEY_H))
              and (v == nil or type(v) == "string") then return info.image end
            return v
          end })
      end
    end)
    hook(pm, "0x9ae1e225e2dd2df4", function(orig)
      return function(card, ...)
        if type(card) == "table" and rawget(card, "bwnm_card") and rawget(card, "bwnm_title") then return rawget(card, "bwnm_title") end
        return orig(card, ...)
      end
    end)
    hook(pm, "0x2792b7f52ad7cc62", function(orig)
      return function(card, ...)
        if type(card) == "table" and rawget(card, "bwnm_card") and rawget(card, "bwnm_desc") then return rawget(card, "bwnm_desc") end
        return orig(card, ...)
      end
    end)

    -- native card lookup (Engine 0xf06093d047200548, the one the launcher aliases its Rogue Run cards on): our mode
    -- refs -> Standard's card, so BO7 code that resolves a mode card natively finds one
    local alias_on = false
    if type((slot(engine, "0xf06093d047200548"))) == "function" then
      for _, m in ipairs(MODES) do
        local tpl_a, tpl_h = asset(m.template), href(m.template)
        local a = asset(m.ref); if a ~= nil and tpl_a ~= nil then A.engine_alias[a] = tpl_a end
        local h = href(m.ref); if h ~= nil and tpl_h ~= nil then A.engine_alias[h] = tpl_h end
        A.engine_alias[m.ref] = m.template
      end
      alias_on = pcall(hook, engine, "0xf06093d047200548", function(orig)
        return function(ref, ...)
          local to = ref ~= nil and A.engine_alias[ref] or nil
          if to ~= nil then return orig(to, ...) end
          return orig(ref, ...)
        end
      end)
    end
    -- PLAY_MENU list functions can be (re)defined when a menu file loads: check our row hooks after each load
    local mb = rawget(G, "MenuBuilder") or slot(rawget(G, "LUI"), "MenuBuilder")
    if type((slot(mb, "LoadFile"))) == "function" then
      pcall(hook, mb, "LoadFile", function(orig)
        return function(...)
          local r = pack(orig(...))
          pcall(ensure_menu_hooks)
          return unpack(r, 1, r.n)
        end
      end)
    end

    -- start: our row -> its real base-map row, with our dvars; any other row -> our dvars back first
    hook(playlist, "DoPlaylistId", function(orig)
      return function(id, ...)
        local e = cat.by_id[id]
        if mine(e) and e.bw_hidden and A.redirect[id] ~= nil then
          local to = A.redirect[id]
          once("redirect" .. tostring(id), "old row " .. tostring(id) .. " is held back: starting our row " .. tostring(to))
          id = to; e = cat.by_id[id]
        end
        local r = A.rows[id]
        if not r or not mine(e) or e.bw_hidden then
          pcall(restore, "non-Blackwing start")
          return orig(id, ...)
        end
        pcall(apply, r)
        local ctrl = state.scope or state.controller or 0
        pcall(select_pl, ctrl, r.launch)
        local before = state.request
        local res = pack(orig(r.launch, ...))
        local req = state.request
        if type(req) == "table" and req ~= before then
          req.bw_native_row = id
          if r.custom then req.bw_native_title = r.custom.title; req.bw_native_map = r.map; req.bw_native_image = r.custom.image end
        end
        return unpack(res, 1, res.n)
      end
    end)

    -- lobby / loading names while one of our maps is starting or running
    local function cur()
      local req = state.request
      if type(req) == "table" and rawget(req, "bw_native_title") then return req end
    end
    if type((slot(pm, "0x38eb2c388629179b"))) == "function" then
      hook(pm, "0x38eb2c388629179b", function(orig)
        return function(ctrl, ...)
          local req = cur()
          if req then
            local ok, c = pcall(slot(pm, "0x15b97d8cf426b333"), CARD_PREFIX .. tostring(req.bw_native_row))
            if ok and c then return c end
          end
          return orig(ctrl, ...)
        end
      end)
    end
    local mp = rawget(G, "MP")
    if type((slot(mp, "0xa781132808ca573a"))) == "function" then
      hook(mp, "0xa781132808ca573a", function(orig)
        return function(ctrl, ...)
          pcall(seen_match)
          local r = pack(orig(ctrl, ...))
          local req = cur()
          if req and type(r[1]) == "string" and r[1] ~= "" then r[1] = req.bw_native_title end
          return unpack(r, 1, r.n)
        end
      end)
    end
    local mi = rawget(G, "MapInfo")
    if type((slot(mi, "0x615ea1db2da9249a"))) == "function" then
      hook(mi, "0x615ea1db2da9249a", function(orig)
        return function(...)
          pcall(seen_match)
          local r = pack(orig(...))
          local req = cur()
          if req and in_frontend() == false and type(r[1]) == "string" and r[1] ~= ""
            and (dvar_text("ui_mapname") == req.bw_native_map or dvar_text("mapname") == req.bw_native_map) then
            r[1] = req.bw_native_title
          end
          return unpack(r, 1, r.n)
        end
      end)
    end
    if type((slot(mi, "0x5c034961620dbc3c"))) == "function" then
      hook(mi, "0x5c034961620dbc3c", function(orig)
        return function(map, ...)
          pcall(seen_match)
          local r = pack(orig(map, ...))
          local req = cur()
          if req and map == req.bw_native_map and in_frontend() == false and type(r[1]) == "string" and r[1] ~= "" then
            r[1] = req.bw_native_title
          end
          return unpack(r, 1, r.n)
        end
      end)
    end

    hook(playlist, "0x2d93afc74cfe7ce0", spair)
    for _, k in ipairs({ "0x3ea93feae1aa4d9e", "0xda449b9851cf679e" }) do
      if type((slot(playlist, k))) == "function" then hook(playlist, k, sid) end
    end
    hook(lobby, "0x10ee58fa8f81e28a", function(orig)
      return function(b, ...) local r = pack(orig(b, ...)); publish(b); return unpack(r, 1, r.n) end
    end)
    local utils = rawget(G, "PlaylistUtils")
    if type((slot(utils, "0xeda10385e76d30fe"))) == "function" then
      hook(utils, "0xeda10385e76d30fe", function(orig)
        return function(...) local r = pack(orig(...)); publish(BASE); return unpack(r, 1, r.n) end
      end)
    end
    if type((slot(lobby, "0x0abec982187838da"))) == "function" then
      hook(lobby, "0x0abec982187838da", function(orig)
        return function(...)
          local args = pack(...)
          publish(BASE)
          local r = pack(orig(unpack(args, 1, args.n)))
          publish(BASE)
          return unpack(r, 1, r.n)
        end
      end)
    end
    A.installed = true
    rawset(cat, "bw_native_modes", A)
    log("v" .. A.version .. " installed (" .. #MODES .. " modes, rows 1000000400..549 + 600..999, old-mod dedupe on, Select Match rows"
      .. " hook on, card alias " .. (alias_on and "on" or "OFF") .. ")")
    pcall(ensure_menu_hooks)
    publish(BASE)
    return true
  end

  local K = rawget(G, "KRONOS")
  if type(K) == "table" and type(K.onRequire) == "function" then
    pcall(K.onRequire, function() if not A.installed then pcall(install) end end)
  end
  pcall(install)
end
