-- Blackwing Station: NATIVE MODES (mods/blackwing_menu) v2.0
-- v2.0 (12-04): two own tabs in Select Match: FEATURED | ADDITIONAL MODES | CUSTOM MAPS (one entry per game, also games without a map yet: "Coming Soon") |
--   GAME MODES (our modes). ADDITIONAL MODES has only BO7's and the launcher's modes again. Dvar bw_native_modes_tab old = without
--   them. OFFLINE TESTED ONLY, not seen in BO7 yet.
-- v1.9 (12-04): MAP GROUPS by the game a map came from first: WORLD AT WAR, BLACK OPS, BLACK OPS 2, BLACK OPS 3, COLD
--   WAR, BLACK OPS 6 (table GROUPS). OFFLINE TESTED ONLY (tools\tests\test_own_map_rows.py), not seen in BO7 yet.
--   * each group is its own section heading in Standard's map list, after BLACKWING STATION, and its own entry
--     ("Black Ops Maps") on the ADDITIONAL MODES tab of Select Match, right after Cursed Survival and before our MODES.
--     The entry is a category cloned from Standard with only that group's maps and no rules of its own.
--     A group without a map makes no heading, no category and no entry.
--   * the maps come from the block OWN MAPS BEGIN .. END, written by tools\own_map_rows.py (from the recipe.json files
--     of tools\bo3_own_map.py). Kino der Toten (kino_real) is now in BLACK OPS: same key, rows 508/509, bwkino=2.
--   * start: the host's real Standard row + lobby handoff bwown=<map name> ("-" on every other start). A picture only
--     when the Lua global BLACKWING_OWN_MAPS[<map name>] is true (the map's mod sets it), else BO7's host picture.
--   * ids: every CUSTOM section has room for 5 maps (10 ids) and is full, MODE MAKER may use rows up to 1000000999 and
--     indices up to 1000001199, the Kronos launcher uses 1000000000..207 and 1000001000..1002. So the groups have:
--       1000001200..1207  Select Match index of the 8 groups
--       1000002000..2079  Standard rows: 2000 + slot * 2 + squad, slot 0..39 (2080..2099 kept free)
--       1000002100..2179  the same maps in their group's own list (2180..2197 kept free)
--       1000002198..2199  Kino der Toten (kino_real) in the Black Ops list
--     A map keeps its slot (the tool reads the old block first), so its ids never change. New games / maps: only append.
-- v1.8 (12-03): KINO DER TOTEN (HYBRID) row in Standard (Ashes of the Damned): c.only = BO7 modes that list it; c.kino
--   travels as lobby handoff bwkino=1 ("-" for every other start), read by mods/blackwing_kino/scripts/zm_blackwing_kino.gsc
-- v1.7 (12-01): the MUSTAFAR row stays in the Starting Room list but LAUNCHES Paradox Junction's Standard (classic,
--   round-based) row 1000000000/001 (SR_CUSTOM launch_ref): BO7's Starting Room gametype puts players back into the
--   host start room even with out-of-bounds immunity (live test 19:04). bwsr=<pick> still travels in kronos_bo6_var;
--   zm_blackwing_startroom_mode.gsc now switches the start room on in any gametype when bwsr is set. A waiting
--   imported-map pick is never applied to a start-room row (both would build on Paradox).
-- v1.6 (12-01): MUSTAFAR as its own map in BO7's Starting Room mode (Select Match > Additional Modes > Starting
--   Room): a BLACKWING STATION row "MUSTAFAR" (rows 1000000550/551) that starts Paradox Junction's Starting Room
--   row (1000000046/047) with our Mustafar start room. The pick travels in the lobby handoff kronos_bo6_var as
--   bwsr=<pick> (written on EVERY start, "-" for any other row); zm_blackwing_startroom_mode.gsc uses it for that
--   match only (dvar bw_startroom_pick and the saved settings pick are left alone, so plain Paradox stays as set).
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
-- Rows 1000000400..1000000551 + 1000000600..1000000699 + 1000002000..1000002199, mode indices 1000001100..1000001108
-- + 1000001200..1000001207 (map groups). Set dvar bw_native_modes 0 to turn it off.
-- Log lines: poi_reg.log "k1 mod: native modes: ...". Locals only: no new globals (state lives on the catalogue table).
do
  local G = _G
  local C = rawget(G, "CLUA")
  local hash = type(C) == "table" and C.PushXHash or rawget(G, "xhash")
  local ahash = type(C) == "table" and C.PushXHashAsset or rawget(G, "xhashasset")
  if type(hash) ~= "function" then return end
  local unpack = rawget(G, "unpack") or table.unpack

  local A = { version = "1.9", installed = false, logged = {}, publishing = false, card_sources = {}, card_info = {},
    rows = {}, saved = nil, diag_done = false, publications = 0, match_seen = false,
    tpls = {}, mode_slots = {}, menu_heads = {}, probe = nil, probe_hit = false, engine_alias = {}, redirect = {},
    menu_injected = 0, tpl_rows = {}, empty = {} }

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
    { key = "blackwing", title = "Blackwing Station (Props)", map = "zm_sat_ruby", image = "blackwing_station_card",
      image_needs = "BLACKWING_STATION_MOD",
      active = "bw_station_active",
      desc = "Host Map Mode: Blackwing Station rebuilt on Astra Malorum: floor plan, props and playable doors / machines." },
    { key = "mustafar", title = "Battlefront: Mustafar", map = "zm_sat_hornet", image = "mustafar_survival_card",
      image_needs = "MUSTAFAR_SURVIVAL_MOD", active = "bw_mustafar_active",
      desc = "Battlefront: Mustafar rebuilt on Kowakujo: floor plan, props and the playable doors / machines." },
    { key = "harvest_feast", title = "Harvest Feast", map = "zm_sat_firefly", image = "harvest_feast_card",
      image_needs = "HARVEST_FEAST_MOD", active = "bw_harvest_active",
      desc = "Harvest Feast rebuilt on Ashes of the Damned: floor plan, props and the playable doors / machines." },
    -- 12-06 owner: "delete the older version if we don't need it" -> Kino (Hybrid) row HIDDEN, files kept (backup in F:\Blackwing_Backups\hide_kino_hybrid_*)
    -- { key = "kino", title = "Kino der Toten", map = "zm_sat_firefly", image = "blackwing_kino_card",
    -- image_needs = "BLACKWING_KINO_MOD", kino = "1", only = { sat_zm_category_classic = true },
    -- desc = "HYBRID: the Kino rooms, doors, power, perks, teleporter and rounds rebuilt with BO7 parts on Ashes of the Damned. Not the original BO3 map files." },
    -- 12-06 owner: "have the one remove it from the game or hide it" -> kino_real row HIDDEN (backup in F:\Blackwing_Backups\hide_kino_real_*)
    -- { key = "kino_real", title = "Kino der Toten", map = "zm_sat_firefly", image = "blackwing_kino_real_card",
    -- image_needs = "BLACKWING_KINO_REAL", kino = "2", only = { sat_zm_category_classic = true },
    -- group = "BO1", group_base = 1000002198,
    -- desc = "The original BO3 Kino der Toten models (from your own BO3), high above Ashes of the Damned. Machines, zombies and guns are BO7's. Offline / private only." },
    -- 12-06 HYBRID rows (Claude): appended so earlier row ids never move. row_base = fixed ids in the free 560-599 range
    -- (slot ids 510+ would collide with the Directed section base 1000000510): giant 1000000560/561, origins 1000000562/563.
    -- src_sq = 2: both rows launch Kronos's squad source row (maxparty 4; played solo). 12-06 05:47 the solo row 1000000000
    -- on zm_sat_mantis was refused by Kronos ("selected map was not accepted"); its squad row 1000000001 reached a match 12-01.
    -- hyb = lobby handoff key the map's GSC waits for (=1 only for its own row, "-" for every other start)
    -- 12-14 OWNER "need the hybrid gone": this row is OFF. It was the only PLAYABLE Giant (the own-map content over
    -- the host); the row that remains, "THE GIANT - native", is a renamed stock template with none of the Giant in
    -- it until content is packed into zm_giant. Un-comment the three lines below to bring it straight back.
    { key = "giant", title = "The Giant", map = "zm_sat_mantis", hyb = "bwgiant", row_base = 1000000560, cursed_base = 1000002400, cursed_surv_base = 1000002500, src_sq = 2,
      only = { sat_zm_category_classic = true, sat_zm_category_r_mod = true, sat_zm_category_r_mod_survival = true },
      desc = "HYBRID: The Giant's doors, power, perks, teleporters and Pack-a-Punch built with BO7 parts around the Paradox Junction start. Not the original BO3 map files." },
    { key = "origins", title = "Origins", map = "zm_sat_locust", hyb = "bworigins", row_base = 1000000562, cursed_base = 1000002402, cursed_surv_base = 1000002502, src_sq = 2,
      only = { sat_zm_category_classic = true, sat_zm_category_r_mod = true, sat_zm_category_r_mod_survival = true },
      desc = "HYBRID: Origins' generators, dig spots, staff pieces, perks and Pack-a-Punch built with BO7 parts around the Totenreich start. Not the original BO3 map files." },
    -- 2026-12-16 muse repair (owner live-test failure): Kino row was hidden since 12-06, so
    -- selecting Kino fell through to vanilla Ashes (GSC correctly stood down without bwkino=1).
    -- Restored in the current hyb pattern (row_base 564 free after origins 562/563); Dec-06
    -- evidence showed this row launching with handoff read-back ok. Backup: backups/muse_kino_menu_fix_20261216_pre.
    { key = "kino", title = "Kino der Toten (Hybrid)", map = "zm_sat_firefly", hyb = "bwkino", kino = "1", row_base = 1000000564, cursed_base = 1000002404, cursed_surv_base = 1000002504, src_sq = 2,
      image = "blackwing_kino_card", image_needs = "BLACKWING_KINO_MOD",
      only = { sat_zm_category_classic = true, sat_zm_category_r_mod = true, sat_zm_category_r_mod_survival = true },
      desc = "HYBRID: Kino rooms, doors, power, perks, teleporter and rounds rebuilt with BO7 parts on Ashes of the Damned. Not the original BO3 map files." },
  }
  -- 12-01 STARTING ROOM maps: our start rooms as their own map rows in BO7's Starting Room mode. pick = the
  -- bw_startroom_pick value for that match only (lobby handoff bwsr=, read by zm_blackwing_startroom_mode.gsc)
  local SR_CUSTOM = {
    { key = "sr_mustafar", title = "MUSTAFAR", map = "zm_sat_mantis", pick = "mustafar", image = "mustafar_survival_card",
      image_needs = "MUSTAFAR_SURVIVAL_MOD", launch_ref = "sat_zm_category_classic",
      desc = "Battlefront: Mustafar: the BO3 landing pad start room, built on Paradox Junction's start area." },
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
  local OLD_FAMILY = {}
  for _, o in ipairs(OLD_ROWS) do OLD_FAMILY[o[1]] = o[3] end
  -- 11-30 imported maps: family -> { import pack key, Classic mode solo row of its BO7 host (base 1000000600 + slot*2) }
  local IMPORT_OF = {
    blackwing = { "imp_blackwing_ashes_v2", 1000000602 },      -- Ashes of the Damned
    mustafar = { "imp_mustafar_m_lf_v2", 1000000604 },   -- Paradox Junction (v2 bundle)
    harvest_feast = { "imp_harvest_lf_v2", 1000000608 }, -- Kowakujo (v2 bundle)
  }
  -- v2 bundle (mods\blackwing_import_maps_v2): the 9 packs it holds; exactly one is switched on per start
  local IMPORT_KEYS = { "imp_blackwing_ashes_v2", "imp_mustafar_m_lf_v2", "imp_harvest_lf_v2", "imp_naboo_temple_v2",
    "imp_tantive_lf_v2", "imp_giant_fb_lf", "imp_giant_farm", "imp_harvest_castle", "imp_giant_kowa_v2" }
  local IMPORT_HOST = { imp_blackwing_ashes_v2 = "zm_sat_firefly", imp_mustafar_m_lf_v2 = "zm_sat_mantis",
    imp_giant_kowa_v2 = "zm_sat_hornet",
    imp_harvest_lf_v2 = "zm_sat_hornet", imp_naboo_temple_v2 = "zm_sat_mantis", imp_tantive_lf_v2 = "zm_sat_mantis",
    imp_giant_fb_lf = "zm_sat_firefly", imp_giant_farm = "zm_sat_firefly", imp_harvest_castle = "zm_sat_hornet" }
  local OUR_SECTION_LO, OUR_SECTION_HI = 1000000500, 1000000599
  local OWN_LO, OWN_HI = 1000002000, 1000002099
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
      zm_sat_mantis = { { 1000000019 }, { 1000000018, 1000000020 } },
      zm_sat_locust = { { 1000000025 }, { 1000000024, 1000000026 } },
      zm_sat_hornet = { { 1000000031 }, { 1000000030, 1000000032 } },
      zm_sat_scarab = { { 1000000037 }, { 1000000036, 1000000038 } },
    },
    sat_zm_category_starting_room = {
      zm_sat_mantis = { { 1000000046 }, { 1000000047 } },
    },
    sat_zm_category_r_mod_survival = {
      zm_sat_ruby = { { 1000000070 }, { 1000000071 } }, zm_sat_firefly = { { 1000000068 }, { 1000000069 } },
      zm_sat_mantis = { { 1000000072 }, { 1000000073 } }, zm_sat_locust = { { 1000000074 }, { 1000000075 } },
      zm_sat_hornet = { { 1000000076 }, { 1000000077 } },
    },
  }
  -- row id -> its base map, for every source row above (the imported-map pick only applies on its host map)
  local ROW_MAP = {}
  for _, maps in pairs(SRC) do
    for map, lists in pairs(maps) do
      for _, ids in ipairs(lists) do
        for _, rid in ipairs(ids) do
          ROW_MAP[rid] = map
        end
      end
    end
  end
  -- BO7 modes that get a BLACKWING STATION section (row ids base + map slot * 2 + squad)
  local SECTIONS = {
    { ref = "sat_zm_category_classic", base = 1000000500 },
    { ref = "sat_zm_category_guided", base = 1000000510 },
    { ref = "sat_zm_category_survival", base = 1000000520 },
    { ref = "sat_zm_category_r_mod", base = 1000000530 },
    { ref = "sat_zm_category_r_mod_survival", base = 1000000540 },
    -- 12-01: Starting Room gets the start-room maps (SR_CUSTOM) instead of the three full maps
    { ref = "sat_zm_category_starting_room", base = 1000000550, custom = SR_CUSTOM },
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
    { index = 1000001101, ref = "bw_zm_category_gungame", base = 1000000424, title = "Gun Gauntlet",
      desc = "Gun Game: every 10 kills moves you up a 19-gun Star Wars ladder (SE-14 to Kyber Disruptor). 3x XP.",
      dv = { { "bw_xp_mult", "3" }, { "bw_speed", "1.15" }, { "bw_force_jump", "0" }, { "bw_godmode", "0" },
        { "bw_inf_ammo", "0" }, { "bw_gungame", "0" }, { "bw_sw_gauntlet", "1" }, { "bw_start_points", "0" },
        { "bw_fast_regen", "1" } } },
    { index = 1000001102, ref = "bw_zm_category_sith", base = 1000000448, title = "Sith Overdrive",
      desc = "Overpowered Sith: infinite ammo, Force jump, 1.4x speed, +10,000 start points, 4x XP.",
      dv = { { "bw_xp_mult", "4" }, { "bw_speed", "1.4" }, { "bw_force_jump", "1" }, { "bw_godmode", "0" },
        { "bw_inf_ammo", "1" }, { "bw_gungame", "0" }, { "bw_sw_gauntlet", "0" }, { "bw_start_points", "10000" },
        { "bw_fast_regen", "1" } } },
    { index = 1000001103, ref = "bw_zm_category_sandbox", base = 1000000472, title = "Force Sandbox",
      desc = "Sandbox: god mode, infinite ammo, Force jump, 1.5x speed, +50,000 start points, 5x XP.",
      dv = { { "bw_xp_mult", "5" }, { "bw_speed", "1.5" }, { "bw_force_jump", "1" }, { "bw_godmode", "1" },
        { "bw_inf_ammo", "1" }, { "bw_gungame", "0" }, { "bw_sw_gauntlet", "0" }, { "bw_start_points", "50000" },
        { "bw_fast_regen", "1" } } },
    { index = 1000001104, ref = "bw_zm_category_classic", base = 1000000600, title = "Classic",
      plain = true,
      desc = "BO3 Classic: the map as it is, normal speed and points, no presets. 2x XP.",
      dv = { { "bw_game_mode", "classic" } } },
    { index = 1000001105, ref = "bw_zm_category_directed", base = 1000000624, title = "Directed (Blackwing)",
      template = "sat_zm_category_guided", plain = true,
      desc = "BO3 Directed on BO7's own Directed mode: the quest guides you, with our three maps added. 2x XP.",
      dv = { { "bw_game_mode", "directed" } } },
    { index = 1000001106, ref = "bw_zm_category_lockdown", base = 1000000648, title = "Lockdown",
      plain = true,
      desc = "BO3 Lockdown: no door can be bought all match. The squad splits into teams of 2, each team placed past a different door. Use what is in your room.",
      dv = { { "bw_game_mode", "lockdown" }, { "bw_bf_lockdown", "1" }, { "bw_bf_teams", "2" } } },
    { index = 1000001107, ref = "bw_zm_category_holocron", base = 1000000672, title = "Capture the Holocron",
      plain = true,
      desc = "Battlefront one-flag CTF: grab the holocron out on the map and carry it back to base. A capture pays the squad (carrier x2) and drops a power-up.",
      dv = { { "bw_game_mode", "holocron" }, { "bw_bf_holocron", "1" } } },
    { index = 1000001108, ref = "bw_zm_category_hunt", base = 1000000696, title = "Hunt",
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
  -- OWN MAPS BEGIN (generated by tools\own_map_rows.py: run it again, do not edit here)
  local OWN = {
    { slot = 0, key = "own_zm_prototype", own = "zm_prototype", title = "Nacht der Untoten",
      game = "WaW", map = "zm_sat_firefly",
      desc = "Nacht der Untoten on its own stage, high above a BO7 map. What is not built yet is BO7's own. Offline / private only." },
    { slot = 1, key = "own_zm_theater", own = "zm_theater", title = "Kino der Toten",
      game = "BO1", map = "zm_sat_ruby",
      desc = "Kino der Toten on its own stage, high above a BO7 map. What is not built yet is BO7's own. Offline / private only." },
    { slot = 2, key = "own_zm_factory", own = "zm_factory", title = "The Giant",
      game = "BO3", map = "zm_sat_locust", image = "bw_own_zm_factory_card",
      desc = "The Giant on a map of its own. What is not built yet is BO7's own. Offline / private only." },
    { slot = 3, key = "own_zm_harvest_feast", own = "zm_harvest_feast", title = "Harvest Feast",
      game = "Blackwing", map = "zm_sat_hornet", image = "bw_own_zm_harvest_feast_card",
      desc = "Harvest Feast on its own stage, high above a BO7 map. What is not built yet is BO7's own. Offline / private only." },
    { slot = 4, key = "own_zm_battlefront_outbreak", own = "zm_battlefront_outbreak", title = "Blackwing Station",
      game = "Blackwing", map = "zm_sat_mantis", image = "bw_own_zm_battlefront_outbreak_card",
      desc = "Blackwing Station on its own stage, high above a BO7 map. What is not built yet is BO7's own. Offline / private only." },
    { slot = 5, key = "own_zm_battlefront_mustafar", own = "zm_battlefront_mustafar", title = "Battlefront: Mustafar",
      game = "Blackwing", map = "zm_sat_locust",
      desc = "Mustafar on its own stage, high above a BO7 map. What is not built yet is BO7's own. Offline / private only." },
    { slot = 6, key = "own_zm_yule_market", own = "zm_yule_market", title = "Yuletide of the Dead",
      game = "Blackwing", map = "zm_sat_hornet",
      desc = "Yuletide of the Dead on its own stage, high above a BO7 map. What is not built yet is BO7's own. Offline / private only." },
    { slot = 7, key = "own_zm_mp_raid", own = "zm_mp_raid", title = "Raid",
      game = "Blackwing", map = "zm_sat_firefly",
      desc = "BO7's own Multiplayer map Raid as a Zombies map: rounds, doors to buy, perks, wall guns, Mystery Box, Pack-a-Punch. First version. Offline / private only." },
    { slot = 8, key = "own_zm_mp_nuketown", own = "zm_mp_nuketown", title = "Nuketown 2025",
      game = "Blackwing", map = "zm_sat_firefly",
      desc = "BO7's own Multiplayer map Nuketown 2025 as a Zombies map: rounds, doors to buy, perks, wall guns, Mystery Box, Pack-a-Punch. First version. Offline / private only." },
    { slot = 9, key = "own_zm_mp_hijacked", own = "zm_mp_hijacked", title = "Hijacked",
      game = "Blackwing", map = "zm_sat_firefly",
      desc = "BO7's own Multiplayer map Hijacked as a Zombies map: rounds, doors to buy, perks, wall guns, Mystery Box, Pack-a-Punch. First version. Offline / private only." },
    { slot = 10, key = "own_zm_mp_shipyard", own = "zm_mp_shipyard", title = "Shipyard",
      game = "Blackwing", map = "zm_sat_firefly",
      desc = "BO7's own Multiplayer map Shipyard as a Zombies map: rounds, doors to buy, perks, wall guns, Mystery Box, Pack-a-Punch. First version. Offline / private only." },
  }
  -- OWN MAPS END
  -- v1.9 map groups, in menu order. They are Select Match entries like MODES, but without rules (no dv)
  local GROUPS = {
    { game = "WaW", section = "WORLD AT WAR", index = 1000001200, ref = "bw_zm_category_maps_waw", title = "World at War",
      desc = "Zombies maps that first came with World at War, with Standard rules." },
    { game = "BO1", section = "BLACK OPS", index = 1000001201, ref = "bw_zm_category_maps_bo1", title = "Black Ops 1",
      desc = "Zombies maps that first came with Black Ops, with Standard rules." },
    { game = "BO2", section = "BLACK OPS 2", index = 1000001202, ref = "bw_zm_category_maps_bo2", title = "Black Ops 2",
      desc = "Zombies maps that first came with Black Ops 2, with Standard rules." },
    { game = "BO3", section = "BLACK OPS 3", index = 1000001203, ref = "bw_zm_category_maps_bo3", title = "Black Ops 3",
      desc = "Zombies maps that first came with Black Ops 3, with Standard rules." },
    { game = "BO4", section = "BLACK OPS 4", index = 1000001207, ref = "bw_zm_category_maps_bo4", title = "Black Ops 4",
      desc = "Zombies maps that first came with Black Ops 4. There is no map here yet." },
    { game = "CW", section = "COLD WAR", index = 1000001204, ref = "bw_zm_category_maps_cw", title = "Cold War",
      desc = "Zombies maps that first came with Black Ops Cold War, with Standard rules." },
    { game = "BO6", section = "BLACK OPS 6", index = 1000001205, ref = "bw_zm_category_maps_bo6", title = "Black Ops 6",
      desc = "Zombies maps that first came with Black Ops 6, with Standard rules." },
    { game = "Blackwing", section = "BLACKWING MAPS", index = 1000001206, ref = "bw_zm_category_maps_own", title = "Blackwing Maps",
      desc = "Our own Zombies maps, with Standard rules." },
    { game = "Ghosts", section = "GHOSTS", index = 1000001208, ref = "bw_zm_category_maps_ghosts", title = "Ghosts",
      desc = "The Extinction maps of Call of Duty: Ghosts as Zombies maps, with Standard rules." },
  }
  GROUPS.maps_only = true -- 12-06 owner: our maps only under their game (see GROUP_OF below); false = old placement
  -- 12-22 rows only for maps that are switched on. CLUA.GetMods = Kronos' own list of the mods. It counts only
  -- when it says that this menu is on; else every row stays. c.off = true: left out everywhere, ids of the others do not move
  do
    local needs = { blackwing = { "blackwing_rooms" }, mustafar = { "blackwing_rooms" }, harvest_feast = { "blackwing_rooms" },
      giant = { "blackwing_giant" }, origins = { "blackwing_origins" }, kino = { "blackwing_kino" } }
    local function yes(v) return v == true or v == 1 or v == "1" or v == "true" or v == "on" or v == "enabled" end
    local function mods_on()
      local f = rawget(G, "CLUA")
      f = type(f) == "table" and f.GetMods or nil
      if type(f) ~= "function" then return nil, "no GetMods" end
      local ok, raw = pcall(f)
      if not ok then return nil, "GetMods failed" end
      local on, n = {}, 0
      if type(raw) == "string" then
        for line in string.gmatch(raw, "[^\r\n]+") do
          local id, flag = string.match(line, "^%s*([^\t]+)\t[^\t]*\t%s*(%w+)")
          if id then n = n + 1; if yes(flag) then on[id] = true end end
        end
        if n == 0 then                                                   -- the same list as JSON objects
          for obj in string.gmatch(raw, "{[^{}]*}") do
            local id = string.match(obj, '"id"%s*:%s*"([^"]*)"') or string.match(obj, '"folder"%s*:%s*"([^"]*)"')
            if id then
              n = n + 1
              local flag = string.match(obj, '"enabled"%s*:%s*"?(%w+)') or string.match(obj, '"on"%s*:%s*"?(%w+)')
              if yes(flag) then on[id] = true end
            end
          end
        end
      elseif type(raw) == "table" then
        for k, v in pairs(type(raw.mods) == "table" and raw.mods or raw) do
          if type(v) == "table" then
            local id = v.id or v.folder or v.dir or v.key or (type(k) == "string" and k) or v.name
            if id ~= nil then n = n + 1; if yes(v.enabled) or yes(v.on) or yes(v.active) then on[tostring(id)] = true end end
          elseif type(k) == "string" then n = n + 1; if yes(v) then on[k] = true end end
        end
      end
      if on["blackwing_menu"] ~= true then
        return nil, "list not understood (" .. type(raw) .. ", " .. n .. " mods: " .. string.sub(string.gsub(tostring(raw), "%c", "|"), 1, 90) .. ")"
      end
      return on, n
    end
    local fine, on, info = pcall(mods_on)
    if not fine then on, info = nil, tostring(on) end
    local d = rawget(G, "Dvar")
    local okd, all = pcall(function() return (d.GetDvarString or d["0x254084d7ca2317bb"])(C.PushXHashDvar("bw_native_modes_all")) end)
    if okd and all == "1" then on, info = nil, "bw_native_modes_all 1" end
    if on == nil then log("switched-on maps: every row stays (" .. tostring(info) .. ")")
    else
      local gone = {}
      for _, c in ipairs(CUSTOM) do
        for _, id in ipairs(needs[c.key] or {}) do if not on[id] then c.off = true end end
        if c.off then gone[#gone + 1] = c.title .. " (needs " .. table.concat(needs[c.key], ", ") .. ")" end
      end
      -- the older single-map mods list the same maps once more (Survival): away too
      for _, o in ipairs(OLD_ROWS) do for _, c in ipairs(CUSTOM) do if c.key == o[3] and c.off then o.off = true end end end
      for _, o in ipairs(OWN) do
        local stem, has = "bw_own_" .. string.gsub(tostring(o.own), "^zm_", "") .. "_", false
        for id in pairs(on) do
          if string.sub(id, 1, #stem) == stem then
            local tail = string.sub(id, #stem + 1)
            if string.find(tail, "^%d%d") or string.find(tail, "^p%d") or string.find(tail, "^w_p%d") then has = true end
          end
        end
        if not has then o.off = true; gone[#gone + 1] = o.title .. " (own map, no pack " .. stem .. "NN/pN is on)" end
      end
      log("switched-on maps: " .. #gone .. " rows left out: " .. (#gone > 0 and table.concat(gone, "; ") or "none"))
    end
  end
  local GROUP_REF = "sat_zm_category_classic" -- the BO7 mode that gets the group headings and is cloned for the entries
  local ENTRIES = {} -- everything that is an entry of ours in Select Match: MODES, then GROUPS
  do
    for _, m in ipairs(MODES) do ENTRIES[#ENTRIES + 1] = m end
    local by_game, used = {}, {}
    -- 12-06 owner: maps only in their game's entry (World at War / Black Ops 1..6 / Blackwing), not in BO7's own
    -- modes. Map key -> game + its 2 list ids (1000000570..581, free in our section range). false = old placement.
    if GROUPS.maps_only then
      local GROUP_OF = {
      blackwing = { "Blackwing", 1000000570 },
      mustafar = { "Blackwing", 1000000572 },
      harvest_feast = { "Blackwing", 1000000574 },
      kino = { "BO1", 1000000576 },
      origins = { "BO2", 1000000578 },
      giant = { "BO3", 1000000580 },
      }
      for _, c in ipairs(CUSTOM) do
        local gi = GROUP_OF[c.key]
        if gi and not c.group then c.group = gi[1]; c.group_base = gi[2] end
      end
    end
    for _, g in ipairs(GROUPS) do
      g.template = GROUP_REF; g.maps = {}
      by_game[g.game] = g; MODE_INDEX[g.index] = true; ENTRIES[#ENTRIES + 1] = g
    end
    -- maps of CUSTOM that belong to a game keep their own Standard row ids (std = nil: section base + slot)
    for s, c in ipairs(CUSTOM) do
      local g = c.group and by_game[c.group]
      if g then c.section = g.section end
      if g and c.off then g.off = (g.off and g.off .. ", " or "") .. c.title
      elseif g then g.maps[#g.maps + 1] = { c = c, custom_slot = s, list = c.group_base } end
    end
    for _, o in ipairs(OWN) do
      local g = by_game[o.game]
      if g and type(o.slot) == "number" and o.slot >= 0 and o.slot < 40 and o.slot % 1 == 0 and not used[o.slot] then
        used[o.slot] = true
        o.section = g.section
        if o.off then g.off = (g.off and g.off .. ", " or "") .. o.title
        else g.maps[#g.maps + 1] = { c = o, std = OWN_LO + o.slot * 2, list = OWN_LO + 100 + o.slot * 2 } end
      else log("own map " .. tostring(o.own) .. " left out: game " .. tostring(o.game) .. ", slot " .. tostring(o.slot)) end
    end
    -- 12-23 (owner's screenshot): BO7 did not show our "Switched Off" row, it listed its own six maps under Black Ops 3. So a group
    -- without a switched-on map has no entry at all; it comes back by itself with its first map. GROUPS.empty_rows = true: old way.
    -- owner 12-04: every game has its entry, also without a map yet. Its only row says so (it starts BO7's own map, nothing of ours)
    for i, g in ipairs(GROUPS) do
      if GROUPS.empty_rows and #g.maps == 0 and (g.off or g.game ~= "Blackwing") then
        g.soon = true
        g.maps[1] = { one = true, list = OWN_LO + 180 + i, c = { key = "soon", soon = true, title = g.off and "Switched Off" or "Coming Soon", map = "zm_sat_firefly", section = g.section,
          desc = (g.off and "Switched off now: " .. g.off .. ". Switch a map on with the Blackwing One-Click Map tool, BO7 closed." or "There is no map of this game here yet.")
            .. " This row starts BO7's own Ashes of the Damned." } }
      end
    end
  end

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
  -- 11-30 LOBBY HANDOFF: kronos_bo6_var is registered by Kronos itself, so it exists in the lobby and survives the map
  -- load ("key=value;" entries, mp_bo6_store.gsc also saves it to kronos\bo6\picks.json). We own the entries bwmap=
  -- (imported map) and bwset= (Max Zombies . Zombie Teammates). Read-modify-write keeps every other entry
  -- (same as custom_perks bo7cp= / our bwhero=). Values never hold ; = or ".
  local HANDOFF = "kronos_bo6_var"
  local function handoff_entry(key)
    return (";" .. (dvar_text(HANDOFF) or "")):match(";" .. key .. "=([^;]*)")
  end
  local function handoff_write(key, value)
    value = string.gsub(tostring(value or "-"), "[;=\"]", "")
    if value == "" then value = "-" end
    local cur = dvar_text(HANDOFF) or ""
    local out = {}
    for e in cur:gmatch("[^;]+") do
      if e:match("^([^=]*)=") ~= key then out[#out + 1] = e end
    end
    out[#out + 1] = key .. "=" .. value
    local nv = table.concat(out, ";") .. ";"
    if #nv > 900 then return false end
    if cur ~= nv then
      local f = slot(rawget(G, "Dvar"), "SetDvarString")
      local push = type(C) == "table" and C.PushXHashDvar
      if type(f) == "function" and type(push) == "function" then pcall(function() f(push(HANDOFF), nv) end) end
      if dvar_text(HANDOFF) ~= nv then
        local eng = rawget(G, "Engine")
        local ex = slot(eng, "ExecNow") or slot(eng, "0xeb81a5136c5503e4")
        if type(ex) == "function" then pcall(ex, "set " .. HANDOFF .. " \"" .. nv .. "\"", 0) end
      end
    end
    return handoff_entry(key) == value
  end
  -- 12-22 for starts that do not come through DoPlaylistId (blackwing_mp_zombies: "map mp_..."): no map of ours stays noted
  A.clear_handoff = function()
    for _, k in ipairs({ "bwmap", "bwsr", "bwkino", "bwgiant", "bworigins", "bwanim", "bwown", "bwrooms" }) do handoff_write(k, "-") end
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
    if c.own then
      local t = rawget(G, "BLACKWING_OWN_MAPS")
      if type(t) ~= "table" or t[c.own] ~= true then return nil end
    end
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
        row.subCategoryName = spec.custom.section or SECTION
        put(md, "name", row.name); put(md, "desc", row.desc); put(md, "playMenuRef", cref)
        if row.image ~= nil then put(md, "image", row.image) end
        put(md, "subCategoryName", row.subCategoryName)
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
      local P = { entries = {}, rows = {}, skipped = {}, cats = {}, counts = {}, ids = {}, keys = {}, empty = {} }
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
          for s, c in ipairs(CUSTOM) do if not c.only and not c.off then list[#list + 1] = { slot = #BASE_MAPS + s - 1, map = c.map, custom = c } end end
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
      -- 1b) v1.9 the map groups: category slot + only that group's maps. No maps (or no host row yet) = no category
      for _, g in ipairs(GROUPS) do
        local k, tc = S.by_index[g.index], find_cat(S, GROUP_REF)
        if tc and cat.categories[tc.index] == nil and (k or #g.maps > 0) then
          local new = not k
          if new then
            k = { c = next_pos, index = g.index, ref = g.ref, prefix = BASE .. "." .. next_pos .. ".playlist", n = 0,
              ids = {}, new = true }
          end
          local pos_row = 0
          for _, gm in ipairs(g.maps) do
            local c = gm.c
            for sq = 1, gm.one and 1 or 2 do
              local si = pick(S, SRC[GROUP_REF][c.map] and SRC[GROUP_REF][c.map][sq], tc)
              if si then
                local id = gm.list + sq - 1
                P.entries[#P.entries + 1] = make_entry({ id = id, custom = c }, si, g.index, k.prefix, pos_row)
                P.rows[id] = { id = id, launch = si.id, map = c.map, custom = c, title = c.title }
                pos_row = pos_row + 1
              else P.skipped[#P.skipped + 1] = g.title .. "/" .. c.key .. "/" .. sq end
            end
          end
          if pos_row == 0 then P.empty[g.index] = true end
          if pos_row > 0 or not new then
            if new then next_pos = next_pos + 1 end
            P.cats[#P.cats + 1] = { m = g, k = k, tc = tc }
            P.counts[#P.counts + 1] = { k.prefix .. ".count", pos_row }
          end
        end
      end
      -- 2) BLACKWING STATION section in BO7's own modes, then (Standard only) one section for each map group
      for _, sec in ipairs(SECTIONS) do
        local k = find_cat(S, sec.ref)
        local nk = k and native_cat(S, k)
        if k and nk and k.index ~= nil then
          local n = k.n
          local want, ready, at = {}, {}, {}
          for s, c in ipairs(sec.custom or CUSTOM) do
            if not c.off and not c.group and (not c.only or c.only[sec.ref]) then
              local rb = c.row_base
              if sec.ref == "sat_zm_category_r_mod" and c.cursed_base then rb = c.cursed_base
              elseif sec.ref == "sat_zm_category_r_mod_survival" and c.cursed_surv_base then rb = c.cursed_surv_base end
              want[#want + 1] = { c = c, base = rb or (sec.base + (s - 1) * 2) }
            end
          end
          -- 12-20 Antigravity: include own-map rows (Nacht, Kino, Giant, Harvest Feast) + Mustafar start-room under Cursed & Cursed Survival
          if sec.ref == "sat_zm_category_r_mod" or sec.ref == "sat_zm_category_r_mod_survival" then
            local ext_base = (sec.ref == "sat_zm_category_r_mod") and 1000002406 or 1000002506
            local extra_n = 0
            for _, g in ipairs(GROUPS) do
              for _, gm in ipairs(g.soon and {} or g.maps) do
                if gm.c and gm.c.own then
                  -- BO7's Multiplayer maps start from a Standard row only (bw_own_mp_maps_post.lua). The number stays used, so no other row moves
                  if not gm.c.own:find("^zm_mp_") then want[#want + 1] = { c = gm.c, base = ext_base + extra_n * 2 } end
                  extra_n = extra_n + 1
                end
              end
            end
            for _, ssec in ipairs(SECTIONS) do
              if ssec.ref == "sat_zm_category_starting_room" and ssec.custom then
                for _, sr in ipairs(ssec.custom) do
                  local sr_cursed = {
                    key = sr.key, title = sr.title, map = sr.map, pick = sr.pick,
                    image = sr.image, image_needs = sr.image_needs, desc = sr.desc,
                  }
                  want[#want + 1] = { c = sr_cursed, base = ext_base + extra_n * 2 }
                  extra_n = extra_n + 1
                end
              end
            end
          end
          if sec.ref == GROUP_REF and not GROUPS.maps_only then
            for _, g in ipairs(GROUPS) do
              for _, gm in ipairs(g.soon and {} or g.maps) do
                want[#want + 1] = { c = gm.c, base = gm.std or (sec.base + (gm.custom_slot - 1) * 2) }
              end
            end
          end
          for _, w in ipairs(want) do
            local c = w.c
            for sq = 1, 2 do
              local id = w.base + (sq - 1)
              local si = pick(S, SRC[sec.ref][c.map] and SRC[sec.ref][c.map][c.src_sq or sq], nk)
              if si then
                local pos = k.ids[id]
                if pos == nil then pos = n; n = n + 1 end
                at[#at + 1] = pos
                ready[#ready + 1] = { id = id, c = c, sq = sq, si = si }
              else P.skipped[#P.skipped + 1] = sec.ref .. "/" .. c.map .. "/" .. sq end
            end
          end
          -- our places in the list, filled in menu order: a row that came late cannot split a heading in two
          table.sort(at)
          for i, w in ipairs(ready) do
            local id, c, sq, si = w.id, w.c, w.sq, w.si
            P.entries[#P.entries + 1] = make_entry({ id = id, custom = c }, si, k.index, k.prefix, at[i])
            -- v1.7: c.launch_ref = the BO7 mode whose row really starts (shown in this list, launched as that mode)
            local launch = si.id
            if c.launch_ref and SRC[c.launch_ref] and SRC[c.launch_ref][c.map] then
              local lk = find_cat(S, c.launch_ref)
              local lsi = lk and pick(S, SRC[c.launch_ref][c.map][sq], lk)
              if lsi then launch = lsi.id
              else P.skipped[#P.skipped + 1] = sec.ref .. "/" .. c.key .. "/" .. sq .. " launch " .. c.launch_ref
                .. " row missing (starts " .. tostring(si.id) .. ")" end
            end
            P.rows[id] = { id = id, launch = launch, map = c.map, custom = c, title = c.title }
            P.keys[pair(k.index, c.key)] = true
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
          if ci ~= nil and (o.off or P.keys[pair(ci, o[3])]) then
            hide[#hide + 1] = o
            if w then drop[#drop + 1] = { k = w.cat, p = w.p } end
          end
        end
      end
      for _, k in ipairs(S.cats) do
        if not (type(k.index) == "number" and MODE_INDEX[k.index]) then
          for id, p in pairs(k.ids) do
            if type(id) == "number" and not P.ids[id]
              and ((id >= OUR_SECTION_LO and id <= OUR_SECTION_HI) or (id >= OWN_LO and id <= OWN_HI)
                or (id >= 1000002400 and id <= 1000002599)) then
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

      -- our mode categories (MODES + map groups)
      A.empty = P.empty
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
            for s, c in ipairs(sec.custom or CUSTOM) do
              local rid = (c.row_base or (sec.base + (s - 1) * 2)) + (o[2] % 2)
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
      once("pub", "published " .. #P.cats .. " modes / map groups + " .. #SECTIONS .. " sections: " .. #P.entries .. " rows"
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
      -- v1.9: a map group whose list is empty now is not shown (no dead buttons)
      if next(A.empty) ~= nil then
        local keep = {}
        for _, r in ipairs(items) do
          local ref, dead = row_ref(r), false
          for _, g in ipairs(GROUPS) do if A.empty[g.index] and same_ref(ref, g.ref) then dead = true end end
          if dead then changed = true else keep[#keep + 1] = r end
        end
        items = keep
      end
      local tpl, last, zm, have, refs, at, addl, ours = nil, nil, 0, {}, {}, {}, nil, {}
      for i, r in ipairs(items) do
        local ref = row_ref(r)
        if #refs < 24 then refs[#refs + 1] = tostring(ref) end
        if ref ~= nil then
          if not tpl and same_ref(ref, MODE_TEMPLATE) then tpl = i end
          for _, m in ipairs(ENTRIES) do
            if at[m.template] == nil and same_ref(ref, m.template) then at[m.template] = i end
          end
          for _, z in ipairs(ZM_REFS) do if same_ref(ref, z) then zm = zm + 1; last = i; break end end
          for _, z in ipairs(ADDL_REFS) do if same_ref(ref, z) then addl = i; break end end
          for _, m in ipairs(ENTRIES) do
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
          -- ADDITIONAL MODES (or BO7's all-modes list): ours after the last Zombies mode, in ENTRIES order
          local add, names = {}, {}
          for _, m in ipairs(ENTRIES) do
            local base = at[m.template] and items[at[m.template]] or A.tpl_rows[m.template]
            if base and A.tpls[m.template] and not have[m.index] and not A.empty[m.index]
              and type(cat.categories[m.index]) == "table" then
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
          -- v1.9: the map groups stand right after BO7's last mode here (Cursed Survival), our MODES after them
          local grp, rest, cut = {}, {}, 0
          for i, r in ipairs(items) do
            local ref, is = row_ref(r), false
            for _, g in ipairs(GROUPS) do if ref ~= nil and same_ref(ref, g.ref) then is = true end end
            if is then grp[#grp + 1] = r else rest[#rest + 1] = r; if i <= addl then cut = #rest end end
          end
          if #grp > 0 then
            local out = {}
            for i = 1, cut do out[#out + 1] = rest[i] end
            for _, r in ipairs(grp) do out[#out + 1] = r end
            for i = cut + 1, #rest do out[#out + 1] = rest[i] end
            items = out; changed = true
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
        for _, m in ipairs(ENTRIES) do
          local ti = at[m.template]
          if ti and A.tpls[m.template] and not have[m.index] and not A.empty[m.index]
              and type(cat.categories[m.index]) == "table" then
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
    -- ---------------------------------------------------------------- v2.0: own tabs CUSTOM MAPS and GAME MODES
    -- BO7's UI file 3479061555f4eb43 (read 12-04): Lobby 0x900c59327cc736c4(menu, controller) gives the tab strip
    -- menu[0xe7207fad9cee4361] its two tabs with SetTabs{ { name, disabled, hasDefaultFocus, focusFunction } ... }. The
    -- focusFunction writes which part of the one mode list is shown (0 = FEATURED, 1 = the rest) and asks for the list
    -- again. Ours are two more entries that focus the rest like ADDITIONAL MODES does; A.tab says which of those rows stay:
    -- custom = the map groups, modes = our MODES, addl = BO7's own (and the launcher's). A.tab nil = no own tabs (as before).
    local LIST_KEY, STRIP_KEY, BACK_KEY = "0x6c04ce0f78723cd7", "0x900c59327cc736c4", "0x61750438fe062999"
    local function row_kind(r)
      local ref = row_ref(r)
      if ref ~= nil then
        for _, g in ipairs(GROUPS) do if same_ref(ref, g.ref) then return "custom" end end
        for _, m in ipairs(MODES) do if same_ref(ref, m.ref) then return "modes" end end
      end
      return "addl"
    end
    local function tab_rows(rows)
      if A.tab == nil or A.tab == "featured" or type(rows) ~= "table" then return rows end
      for _, r in ipairs(rows) do if same_ref(row_ref(r), MODE_TEMPLATE) then return rows end end -- the FEATURED part
      local out = {}
      for _, r in ipairs(rows) do if row_kind(r) == A.tab then out[#out + 1] = r end end
      if A.tab == "custom" then -- in the order of GROUPS (BO7 lists the groups in the order it gave them a place)
        local sorted = {}
        for _, g in ipairs(GROUPS) do
          for _, r in ipairs(out) do if same_ref(row_ref(r), g.ref) then sorted[#sorted + 1] = r end end
        end
        if #sorted == #out then out = sorted end
      end
      return out
    end
    local function shown(list)
      for _, m in ipairs(list) do if type(cat.categories[m.index]) == "table" and not A.empty[m.index] then return true end end
      return false
    end
    local function own_tabs(tabs)
      if type(tabs) ~= "table" or #tabs ~= 2 then return tabs end
      local base = tabs[2]
      local function focus(entry, what)
        local f = entry.focusFunction
        if type(f) ~= "function" then error("a tab without a focus function", 0) end
        return function(...) A.tab = what; return f(...) end
      end
      local out, first_f, addl_f = {}, focus(tabs[1], "featured"), focus(base, "addl")
      for i, e in ipairs(tabs) do out[i] = copy(e) end
      out[1].focusFunction, out[2].focusFunction = first_f, addl_f
      local function add(name, what)
        local e = copy(base); e.name, e.hasDefaultFocus, e.focusFunction = name, false, focus(base, what)
        out[#out + 1] = e
      end
      if shown(GROUPS) then add("CUSTOM MAPS", "custom") end
      if shown(MODES) then add("GAME MODES", "modes") end
      return out
    end
    local function strip_wrapper(orig)
      return function(menu, ...)
        if A.probe == STRIP_KEY then A.probe_hit = true; return end
        A.tab = nil
        local strip = member(menu, "0xe7207fad9cee4361")
        local set = strip ~= nil and member(strip, "SetTabs")
        local off = dvar_text("bw_native_modes") == "0" or dvar_text("bw_native_modes_tab") == "old" or featured_tab()
        if off or (type(strip) ~= "table" and type(strip) ~= "userdata") or type(set) ~= "function" then -- a menu element is a table or a userdata
          once("tabsno", "no own tabs: " .. (off and "switched off" or ("menu " .. type(menu) .. ", strip " .. type(strip) .. ", SetTabs " .. type(set))))
          return orig(menu, ...)
        end
        local got
        local function catch(self, tabs, ...) got = tabs; return nil end
        local keys, before = { "SetTabs", href("SetTabs") }, {}
        local raw = type(strip) == "table"
        for i, k in pairs(keys) do
          if raw then before[i] = rawget(strip, k); rawset(strip, k, catch)
          else pcall(function() before[i] = strip[k]; strip[k] = catch end) end
        end
        local res = pack(pcall(orig, menu, ...))
        for i, k in pairs(keys) do
          if raw then rawset(strip, k, before[i]) else pcall(function() strip[k] = before[i] end) end
        end
        if got == nil then once("tabsno", "no own tabs: BO7 gave its tabs another way (strip " .. type(strip) .. ")") end
        if got ~= nil then
          local okt, tabs = pcall(own_tabs, got)
          if not okt then once("tabs", "own tabs not made: " .. tostring(tabs)); tabs = got; A.tab = nil
          else
            if #tabs > #got then A.tab = "featured" else A.tab = nil; tabs = got end
            once("tabs", "Select Match has " .. #tabs .. " tabs now")
          end
          set(strip, tabs)
        end
        if not res[1] then error(res[2], 0) end
        return unpack(res, 2, res.n)
      end
    end
    -- BO7 looks for the mode of the last match and answers its place in the list: the place in OUR part of it
    local function back_wrapper(orig)
      return function(c, ...)
        if A.probe == BACK_KEY then A.probe_hit = true; return end
        local r = pack(orig(c, ...))
        if A.tab ~= nil and type(r[1]) == "number" then
          local keep = A.tab
          local okb, why = pcall(function()
            local lists = member(rawget(G, "Lobby"), LIST_KEY)
            A.tab = nil
            local row = lists(c)[r[1]]
            if row == nil or same_ref(row_ref(lists(c)[1]), MODE_TEMPLATE) then A.tab = "featured"; return end
            A.tab = row_kind(row)
            for i, o in ipairs(lists(c)) do if row_ref(o) == row_ref(row) then r[1] = i end end
          end)
          if not okb then A.tab = keep; once("tabback", "last mode not found again: " .. tostring(why)) end
        end
        return unpack(r, 1, r.n)
      end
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
              if h.key == LIST_KEY then r[1] = tab_rows(r[1]) end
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
      for _, h in ipairs({ MENU_FNS[1], MENU_FNS[2], MENU_FNS[3], MENU_FNS[4],
          { owner = "Lobby", key = STRIP_KEY, wrap = strip_wrapper }, { owner = "Lobby", key = BACK_KEY, wrap = back_wrapper } }) do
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
            local okh, why = pcall(hook, owner, h.key, h.wrap or function(orig) return menu_wrapper(h, orig) end)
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
      A.sel_own = true
      pcall(slot(lobby, "0xbe6e03a0292da533"), pid, id)
      A.sel_own = nil
      if ds then member(ds, "SetValue")(ds, ctrl, id) end
    end
    -- 12-25 READY UP TWICE (claude_2; owner's match 08:31: Nacht, READY UP, back to the loadout, READY UP = Ashes). A start of our
    -- row selects BO7's own row (58) for Kronos. When the player goes back, our row is selected again, as before READY UP.
    function A.back_to_row(before)
      if type(before) ~= "table" or before.bw_native_row == nil or state.request ~= nil or fe() ~= true then return end
      local own = cat.by_id[before.bw_native_row]
      if not mine(own) or own.bw_hidden then return end
      local ok = pcall(select_pl, before.controller or state.controller or 0, before.bw_native_row)
      log("start taken back: row " .. tostring(before.bw_native_row) .. " is selected again (" .. (ok and "ok" or "FAILED") .. ")")
    end
    for _, w in ipairs({ { lobby, "0x922bb4eaa6147f67" }, { engine, "ExecNow" }, { engine, "Exec" }, { engine, "0xeb81a5136c5503e4" } }) do
      if type((slot(w[1], w[2]))) == "function" then
        hook(w[1], w[2], function(orig)
          return function(...)
            local before = state.request
            if before == nil then return orig(...) end
            local r = pack(orig(...))
            if state.request == nil then pcall(A.back_to_row, before) end
            return unpack(r, 1, r.n)
          end
        end)
      end
    end
    -- what the player selected last (Kronos and we select too while a start runs: that does not count)
    hook(lobby, "0xbe6e03a0292da533", function(orig)
      return function(field, value, ...)
        if field == pid and not A.sel_own and state.request == nil then A.picked = value end
        return orig(field, value, ...)
      end
    end)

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
      for _, m in ipairs(ENTRIES) do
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
        -- 11-30 imported maps (mods\blackwing_import_maps). A start fired from the F7 menu hangs, so the menu's Our Maps
        -- only leaves a PICK (A.import_pick, also dvar bw_import_pick); it is applied when the player starts a match on
        -- that pick's host map from Select Match (a start on another map leaves it waiting). Our Select Match map
        -- tiles (old rows 1000000300.. and the BLACKWING STATION section) start their imported map on its host's
        -- Classic row. Every other start switches all imported maps off (geo_<key> 0).
        local pick = A.import_pick or dvar_text("bw_import_pick") or ""
        -- READY UP TWICE, second net: BO7's row of our last start comes again and the player selected nothing else in between
        if A.last_start and id == A.last_start.launch and A.picked == A.last_start.id and state.request == nil and mine(cat.by_id[A.last_start.id])
          and not cat.by_id[A.last_start.id].bw_hidden then
          log("row " .. tostring(id) .. " again without a new pick: it is our row " .. tostring(A.last_start.id))
          id = A.last_start.id
        end
        local id_in = id
        local r0 = A.rows[id]
        local rowmap = (r0 and r0.map) or ROW_MAP[id]
        local use = ""
        -- a row whose map we do not know (e.g. a Survival arena row missing from SRC) takes the pick too: the pack
        -- itself only builds on its own host map
        if pick ~= "" and IMPORT_HOST[pick] ~= nil and (IMPORT_HOST[pick] == rowmap or rowmap == nil) then use = pick end
        -- v1.7: a start-room row (SR_CUSTOM pick) never takes a waiting imported-map pick (both build on Paradox)
        if r0 and r0.custom and (r0.custom.pick or r0.custom.kino or r0.custom.own or r0.custom.hyb) then use = "" end
        -- Only legacy imported-map rows auto-route through IMPORT_OF. Native CUSTOM rows keep their
        -- configured host (e.g. Station -> Astra, Mustafar -> Kowakujo); explicit import picks above
        -- still route through IMPORT_HOST when the selected BO7 host matches.
        local fam = OLD_FAMILY[id]
        if use == "" and fam and IMPORT_OF[fam] and A.rows[IMPORT_OF[fam][2]] then
          use = IMPORT_OF[fam][1]
          log("our map row " .. tostring(id) .. " -> imported " .. use .. ", Classic row " .. tostring(IMPORT_OF[fam][2]))
          id = IMPORT_OF[fam][2]
        end
        -- the same start can come through here twice (the second time the pick is already used up): keep the map on
        local okt, now = pcall(function() return os.time() end)
        now = okt and now or 0
        if use == "" and pick == "" and A.import_live and A.import_live ~= "" and A.import_live_row == id_in
          and now - (A.import_live_t or 0) <= 60 then
          use = A.import_live
          once("import_again" .. tostring(id_in), "imported map " .. use .. " kept for the repeated start of row " .. tostring(id_in))
        end
        for _, k in ipairs(IMPORT_KEYS) do set_dvar("geo_" .. k, (k == use) and "1" or "0") end
        -- bw_import_live carries the choice into the match (the import GSC creates it at match start, so it exists
        -- from the first match on); the Lua tables here are rebuilt when the match loads
        set_dvar("bw_import_live", (use ~= "") and use or "-")
        -- the lobby handoff that really reaches the match (written on EVERY start, "-" too, so a stale one never wins;
        -- the import bundle's GSC reads it once at match start and consumes it)
        local hv = (use ~= "") and use or "-"
        local hok = handoff_write("bwmap", hv)
        log("our maps: handoff bwmap=" .. hv .. " (read back " .. (hok and "ok" or "FAIL") .. ")")
        -- 12-01 Starting Room map rows (SR_CUSTOM): their start-room pick, "-" for every other start
        local sr0 = A.rows[id_in]
        local srv = (sr0 and sr0.custom and sr0.custom.pick) or "-"
        local sok = handoff_write("bwsr", srv)
        -- v1.8 Kino (Hybrid): its own handoff, "-" for every other start
        local kv = (sr0 and sr0.custom and sr0.custom.kino) or "-"
        local kok = handoff_write("bwkino", kv)
        -- 12-06 hybrid maps (Giant / Origins): each GSC starts only on bw<map>=1; every other start writes "-"
        local hyb = (sr0 and sr0.custom and sr0.custom.hyb) or ""
        -- 12-06: a hybrid armed by the Playtest Center autostart (BLACKWING_AUTOSTART.arm) is used once by the next start;
        -- its GSC still runs only on its own host map (level.script check)
        local ast = rawget(G, "BLACKWING_AUTOSTART")
        if hyb == "" and type(ast) == "table" and type(ast.arm) == "string" and ast.arm ~= "" then
          -- isolation: only a plain BO7 list start may use the arm; our own rows (Starting Room, Kino, imports)
          -- discard it, so a Giant arm never runs inside e.g. the Mustafar start-room match
          if (sr0 and sr0.custom) or srv ~= "-" or kv ~= "-" or use ~= "" then
            log("hybrid: armed " .. ast.arm .. " DISCARDED: row " .. tostring(id_in) .. " is its own map (isolation)")
            ast.arm = nil
          elseif type(ast.arm_map) == "string" and rowmap ~= nil and rowmap ~= ast.arm_map then
            log("hybrid: armed " .. ast.arm .. " DISCARDED: row " .. tostring(id_in) .. " starts " .. tostring(rowmap)
              .. ", not its host " .. ast.arm_map .. " (isolation)")
            ast.arm = nil
          elseif now > 0 and type(ast.arm_t) == "number" and ast.arm_t > 0 and now - ast.arm_t > 900 then
            log("hybrid: armed " .. ast.arm .. " DISCARDED: armed " .. tostring(now - ast.arm_t) .. " s ago (over 15 min, stale)")
            ast.arm = nil
          else
            hyb = ast.arm; ast.arm = nil
            log("hybrid: armed " .. hyb .. " used for this start (row " .. tostring(id_in) .. ")")
          end
        end
        for _, hk in ipairs({ "bwgiant", "bworigins", "bwanim", "bwkino" }) do -- bwanim = 12-06 animation probe (test); bwkino = 2026-12-16 kino row restore (was missing: hyb row never wrote bwkino=1)
          local hv1 = (hyb == hk) and "1" or "-"
          local hok1 = handoff_write(hk, hv1)
          if hv1 ~= "-" then log("hybrid: handoff " .. hk .. "=" .. hv1 .. " (read back " .. (hok1 and "ok" or "FAIL") .. ")") end
        end
        -- v1.9 own maps (OWN MAPS block): which map the host has to build, "-" for every other start
        local ov = (sr0 and sr0.custom and sr0.custom.own) or "-"
        local ook = handoff_write("bwown", ov)
        if ov ~= "-" then log("own map: handoff bwown=" .. ov .. " (read back " .. (ook and "ok" or "FAIL") .. ")") end
        -- 12-08 MUSTAFAR-NOT-BUILT-340 (Claude 5): the plain bw_<key> dvars set in apply() never reach the match; the
        -- blackwing_rooms map GSCs read this handoff instead: bwrooms=<key of the started CUSTOM row>, "-" otherwise
        local rv = (sr0 and sr0.custom and sr0.custom.key and not sr0.custom.pick and not sr0.custom.own
          and not sr0.custom.kino and not sr0.custom.hyb and sr0.custom.key) or "-"
        local rok = handoff_write("bwrooms", rv)
        if rv ~= "-" then log("our maps: handoff bwrooms=" .. rv .. " (read back " .. (rok and "ok" or "FAIL") .. ")") end
        if kv ~= "-" then log("kino: handoff bwkino=" .. kv .. " (read back " .. (kok and "ok" or "FAIL") .. ")") end
        if srv ~= "-" then log("start room map: handoff bwsr=" .. srv .. " (read back " .. (sok and "ok" or "FAIL") .. ")") end
        A.import_live = use
        A.import_live_row = id_in
        A.import_live_t = now
        if use ~= "" then
          A.import_pick = nil
          set_dvar("bw_import_pick", "")
          log("imported map " .. use .. " switched on, starting row " .. tostring(id) .. " on " .. tostring(IMPORT_HOST[use]))
        elseif pick ~= "" then
          log("imported map pick " .. pick .. " waits for a start on " .. tostring(IMPORT_HOST[pick]) .. " (this start: "
            .. tostring(rowmap) .. ", row " .. tostring(id) .. ")")
        end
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
        -- 12-06 owner: a hybrid row (Giant / Origins) cannot start its Kronos local host row from Lua (Kronos refuses
        -- it). The row ARMS the hybrid instead and says which BO7 map to pick; nothing starts here. The arm keeps its
        -- isolation rules (own rows discard it, other host maps discard it, 15 min expiry).
        if r.custom and r.custom.hyb and ({ bwgiant = 1, bworigins = 1 })[r.custom.hyb] then
          local hs = ({ bwgiant = "Paradox Junction", bworigins = "Totenreich" })[r.custom.hyb]
          local as = rawget(G, "BLACKWING_AUTOSTART")
          if type(as) ~= "table" then as = {}; rawset(G, "BLACKWING_AUTOSTART", as) end
          as.arm = r.custom.hyb; as.arm_map = r.map; as.arm_t = now
          log("hybrid row " .. tostring(id) .. " (" .. tostring(r.custom.title) .. "): armed " .. r.custom.hyb
            .. " - nothing started; the player starts " .. hs .. " from Standard > Play Solo > MAP SELECTION")
          if type(as.show) == "function" then
            pcall(as.show, "Blackwing: " .. tostring(r.custom.title) .. " is armed. Now start " .. hs
              .. " from Standard > Play Solo > MAP SELECTION.")
          end
          return nil
        end
        pcall(apply, r)
        local ctrl = state.scope or state.controller or 0
        pcall(select_pl, ctrl, r.launch)
        local before = state.request
        local res = pack(orig(r.launch, ...))
        local req = state.request
        A.last_start = { id = id, launch = r.launch }
        if type(req) == "table" and req ~= before then
          req.bw_native_row = id
          -- 12-22 OWN HOST (claude_2): a typed "ui_mapname" is refused when the lobby's playlist belongs to another map (12-22 13:22
          -- Astra Malorum "was not accepted"; Ashes worked). Kronos has a step of its own for that, "party_map", which it uses in
          -- shared parties. It is put right after the game type (that is how Paradox Junction started on 12-06). Own maps only,
          -- and never for Ashes, which works without it. Nothing of Kronos is changed; its own check of the map name stays.
          if r.custom and r.custom.own and r.map ~= "zm_sat_firefly" and type(req.steps) == "table" then
            local at, has
            for i, s in ipairs(req.steps) do
              if type(s) == "table" and s.kind == "party_map" then has = true end
              if type(s) == "table" and s.kind == "gametype" then at = i end
            end
            if at and not has then
              table.insert(req.steps, at + 1, { kind = "party_map", delay = 1500 })
              log("own map: host " .. tostring(r.map) .. ": Kronos's party_map step added after step " .. at)
            else
              log("own map: host " .. tostring(r.map) .. ": start steps left as they are (" .. (has and "party_map is there" or "no gametype step") .. ")")
            end
          end
          if r.custom then req.bw_native_title = r.custom.title; req.bw_native_map = r.map
            if r.custom.own then req.bw_native_image = custom_image(r.custom); req.bw_native_own = r.custom.own
            else req.bw_native_image = r.custom.image end
          end
        end
        return unpack(res, 1, res.n)
      end
    end)

    -- lobby / loading names while one of our maps is starting or running
    local function cur()
      local req = state.request
      if type(req) == "table" and rawget(req, "bw_native_title") then return req end
    end
    -- 12-22 own-map names: in the match the Lua state is new and the launcher's request is gone, so the names below never
    -- showed there (owner's match 12-22 09:29: "ASHES OF THE DAMNED" on the Blackwing Station loading screen). The match
    -- is known by the lobby handoff bwown=<map> (written on every Select Match start, "-" for every other row; the map
    -- script reads the same entry), as blackwing_sr_art_post.lua knows its match by bwsr. Titles: the OWN MAPS block.
    local function names()
      local req = cur()
      if req then return req end
      if in_frontend() ~= false then return nil end
      -- (read here with dvar_text: install() is at Lua 5.1's limit of 60 outer locals, handoff_entry would be one more)
      local own = (";" .. (dvar_text("kronos_bo6_var") or "")):match(";bwown=([^;]*)")
      if own == nil or own == "" or own == "-" then return nil end
      local m = A.own_names
      if type(m) ~= "table" or m.bw_native_own ~= own then
        m = { bw_native_own = own }
        for _, o in ipairs(OWN) do
          if o.own == own and type(o.title) == "string" and o.title ~= "" then m.bw_native_title = o.title; m.bw_native_map = o.map end
        end
        A.own_names = m
        log("own map: handoff bwown=" .. own .. " in the match: " .. (m.bw_native_title and ("names say " .. m.bw_native_title
          .. " (host " .. tostring(m.bw_native_map) .. ")") or "not in the OWN MAPS block, BO7's names stay"))
      end
      if m.bw_native_title then return m end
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
          local req = names()
          -- an old handoff must not name a match on another BO7 map (ZM: Raid starts without writing a new one)
          if req and req.bw_native_own and in_frontend() == false and dvar_text("ui_mapname") ~= req.bw_native_map
            and dvar_text("mapname") ~= req.bw_native_map then req = nil end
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
          local req = names()
          if req and in_frontend() == false and type(r[1]) == "string" and r[1] ~= ""
            and (dvar_text("ui_mapname") == req.bw_native_map or dvar_text("mapname") == req.bw_native_map) then
            if req.bw_native_own then once("own_load_name", "own map: loading name " .. req.bw_native_title .. " (was " .. r[1] .. ")") end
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
          local req = names()
          -- 12-22 own-map names: also in the lobby while an own map's start is waiting (header "ROUND BASED | <map>")
          local front = in_frontend()
          if req and map == req.bw_native_map and (front == false or (front == true and req.bw_native_own ~= nil))
            and type(r[1]) == "string" and r[1] ~= "" then
            if req.bw_native_own then
              once("own_name_" .. tostring(front), "own map: " .. (front and "lobby" or "match") .. " name " .. req.bw_native_title
                .. " (was " .. r[1] .. ")")
            end
            r[1] = req.bw_native_title
          end
          return unpack(r, 1, r.n)
        end
      end)
    end

    -- 12-04 LOBBY CARD: BO7 asks MapInfo for the host map's picture and MP for its name ("ASHES OF THE DAMNED" over Kino).
    -- While one of our maps is picked both answer with ours. Not seen in BO7 yet.
    if type((slot(mi, "0x1a244aa904f18315"))) == "function" then
      hook(mi, "0x1a244aa904f18315", function(orig)
        return function(map, ...)
          local r = pack(orig(map, ...))
          local req = cur()
          local img = req and map == req.bw_native_map and req.bw_native_image
          if img and in_frontend() ~= false and r[1] ~= nil then
            if type(r[1]) == "string" then r[1] = img
            else local ok, h = pcall(ahash, img); if ok and h ~= nil then r[1] = h end end
          end
          return unpack(r, 1, r.n)
        end
      end)
    end
    if type((slot(mp, "0x43bb743c01674954"))) == "function" then
      hook(mp, "0x43bb743c01674954", function(orig)
        return function(map, ...)
          local r = pack(orig(map, ...))
          local req = cur()
          if req and map == req.bw_native_map and in_frontend() ~= false and type(r[1]) == "string" and r[1] ~= "" then r[1] = "BLACKWING MAPS" end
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
    log("v" .. A.version .. " installed (" .. #MODES .. " modes, " .. #OWN .. " own maps, rows 1000000400..599 + 600..999 + 2000..2199, old-mod dedupe on, Select Match rows"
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
