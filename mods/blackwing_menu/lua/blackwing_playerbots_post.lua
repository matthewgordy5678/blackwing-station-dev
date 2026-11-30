-- Blackwing Station: PLAYER BOTS RESEARCH, front-end Lua (main pc helper PLAYER BOTS RESEARCH, 11-29).
-- Real player bots crash a running Zombies match when added from GSC. The other road is the lobby: BO7's private match
-- lobby has its own Add Bots popup (numberOfBotsSelector / botDifficultySelector / confirmAddBots / removeBot in the
-- PRIVATE_MATCH lobby Lua), and every Zombies playlist sets lobby_maxPrivateMatchBots = 4 (MP global 16).
-- This file:
--   1. ALWAYS (read only): writes one line per change of the lobby facts to poi_reg.log
--      "k1 mod: blackwing playerbots: lobby ..." (xblive_privatematch, lobby_maxPrivateMatchBots, party_maxplayers,
--      lui_bot_setup_enabled, lui_game_setup_enabled, zm_test_bots);
--   2. ONLY while Kronos's own setting test_bots >= 1 (players\progression.cfg, dvar zm_test_bots; tools\player_bots_switch.py
--      exp lobbyui) and only in the front end: every 3 s sets, through Engine.ExecNow "set ...", the private match
--      menu dvars that may expose the bot rows: lui_bot_setup_enabled 1 ("Enables Bot Setup in Game Setup options"),
--      lui_game_setup_enabled 1, lui_custom_game_rules_enabled 1, lobby_maxPrivateMatchBots 4.
-- OFF by default (test_bots 0). Locals only; BLACKWING_PLAYERBOTS is this file's own table (rawset).
do
  local G = _G
  local old = rawget(G, "BLACKWING_PLAYERBOTS")
  if type(old) == "table" then
    old.alive = false
    if type(old.drop) == "function" then pcall(old.drop) end
  end
  local PB = { alive = true, version = "2.1", last = nil, n = 0 }
  rawset(G, "BLACKWING_PLAYERBOTS", PB)

  local CL = rawget(G, "CLUA")
  local hashName = rawget(G, "xhash") or rawget(G, "PushXHash") or (type(CL) == "table" and CL.PushXHash)
  local hashDvar = rawget(G, "xhashdvar") or rawget(G, "PushXHashDvar") or (type(CL) == "table" and CL.PushXHashDvar)

  local function log(s)
    local K = rawget(G, "KRONOS")
    if type(K) == "table" and type(K.log) == "function" then pcall(K.log, "blackwing playerbots: " .. tostring(s)) end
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

  local function getDvar(name, def)
    local key = name
    if type(hashDvar) == "function" then
      local ok, h = pcall(hashDvar, name)
      if ok and h ~= nil then key = h end
    end
    local f = field(rawget(G, "Dvar"), "GetDvarString") or field(rawget(G, "Dvar"), "0x254084d7ca2317bb")
    if type(f) == "function" then
      local ok, v = pcall(f, key)
      if ok and v ~= nil and tostring(v) ~= "" then return tostring(v) end
    end
    return def
  end

  -- console "set" only (never Dvar.SetDvarString on native engine dvars: blackwing_menu_post.lua 11-29 crash note)
  local function execSet(name, val)
    local exec = field(rawget(G, "Engine"), "ExecNow") or field(rawget(G, "Engine"), "0xeb81a5136c5503e4")
    if type(exec) == "function" then pcall(exec, "set " .. name .. " " .. tostring(val), 0) end
  end

  local function inFrontend()
    local f = field(rawget(G, "Engine"), "InFrontend")
    if type(f) ~= "function" then return true end
    local ok, v = pcall(f)
    return not (ok and v == false)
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

  local function close(e)
    if e ~= nil then pcall(function() e:closeTree() end) end
  end

  local SETS = {
    { "lui_bot_setup_enabled", "1" },
    { "lui_game_setup_enabled", "1" },
    { "lui_custom_game_rules_enabled", "1" },
    { "lobby_maxPrivateMatchBots", "4" },
  }
  local WATCH = { "zm_test_bots", "xblive_privatematch", "xblive_privatematch_solo", "lobby_maxPrivateMatchBots",
    "party_maxplayers", "lui_bot_setup_enabled", "lui_game_setup_enabled", "lui_custom_game_rules_enabled" }

  local function tick()
    PB.n = PB.n + 1
    local front = inFrontend()
    local on = (tonumber(getDvar("zm_test_bots", "0")) or 0) >= 1
    if on and front and (PB.n % 12) == 1 then
      for _, s in ipairs(SETS) do execSet(s[1], s[2]) end
    end
    if type(PB.uiTick) == "function" then
      local okU, errU = pcall(PB.uiTick, front)
      if not okU and tostring(errU) ~= PB.uiErr then PB.uiErr = tostring(errU); log("real bots ui err " .. PB.uiErr) end
    end
    if type(PB.featTick) == "function" then
      local okF, errF = pcall(PB.featTick, front)
      if not okF and tostring(errF) ~= PB.featErr then PB.featErr = tostring(errF); log("real bots err " .. PB.featErr) end
    end
    -- the old test AUTO (test_bots) never runs while the REAL BOTS setting is on
    if type(PB.auto) == "function" and (tonumber(PB.want) or 0) < 1 then
      local okA, errA = pcall(PB.auto, front, on)
      if not okA and tostring(errA) ~= PB.autoErr then PB.autoErr = tostring(errA); log("auto err " .. PB.autoErr) end
    end
    if (PB.n % 4) == 1 then
      local parts = { front and "front end" or "match", on and "SETS ON (test_bots)" or "read only" }
      for _, d in ipairs(WATCH) do parts[#parts + 1] = d .. "=" .. getDvar(d, "?") end
      local line = table.concat(parts, " ")
      if line ~= PB.last then
        PB.last = line
        log("lobby " .. line)
      end
    end
  end

  local function startTimer()
    if not PB.alive then return end
    local scr = getScreen()
    if not scr then return end
    if PB.timer then close(PB.timer); PB.timer = nil end
    pcall(function()
      local L = rawget(G, "LUI")
      local cls = field(L, "UIElement")
      if type(cls) ~= "table" or type(cls.new) ~= "function" then return end
      local t = cls.new()
      pcall(function() t:SetHandleMouse(false) end)
      pcall(function() t:setFocusable(false) end)
      scr:addElement(t)
      PB.timer = t
      local lastErr
      local function loop()
        if not PB.alive or PB.timer ~= t then return end
        local ok, err = pcall(tick)
        if not ok and tostring(err) ~= lastErr then lastErr = tostring(err); log("tick err " .. lastErr) end
        local okw, anim = pcall(function() return t:Wait(250) end)
        if okw and anim then anim.onComplete = function() pcall(loop) end else PB.timer = nil end
      end
      loop()
    end)
  end

  PB.drop = function() close(PB.timer); PB.timer = nil end

  -- ------------------------------------------------------------------ 11-29 ~19:15: PRIVATE MATCH BOTS buttons
  -- BO7's private match lobby Lua (luafile_7885e81cd2a347b0; names cracked from its fnv1a hashes) has an AddBots fly-in
  -- popup (numberOfBotsSelector, botDifficultySelector, confirmAddBots), Lobby functions AddBot / RemoveBot, menus
  -- GameSetupOverviewMenu, PrivateMatchPrivacySettings, WarzonePrivateMatchLobby, and the main menu tab layout
  -- PrivateMatchLobby -> PrivateMatchLobbyPlayMenu (Kronos's own Lua names that layout). The Zombies front end has no
  -- button to any of it, so this row reaches it directly. One action per pick; every step is logged.
  -- The row shows only while test_bots >= 1 (tools\player_bots_switch.py exp pmbots): BO7 Settings -> BLACKWING
  -- STATION: PRIVATE MATCH BOTS (blackwing_native_pages_post.lua sharedRows BLACKWING_PLAYERBOTS).
  local function execNow(cmd)
    local f = field(rawget(G, "Engine"), "ExecNow") or field(rawget(G, "Engine"), "0xeb81a5136c5503e4")
    if type(f) == "function" then return pcall(f, cmd, 0) end
    return false, "no Engine.ExecNow"
  end

  local CANDS = { "AddBot", "AddBots", "RemoveBot", "AddBotsToLobby", "AddBotToLobby", "PrivateMatchAddBots",
    "OpenAddBotsPopup", "ShowAddBotsPopup", "OpenAddBotsMenu", "AddBotsPopup", "IsBot", "GetMemberCount",
    "SetupPrivateMatchParty", "StartPrivateMatch", "JoinPrivateMatch", "IsPrivateMatch", "GetBotDifficulty",
    "SetBotDifficulty", "handleLeavePrivateLobbyAction", "CreatePrivateMatch" }
  local TABLES = { "Lobby", "PRIVATE_MATCH", "PrivateMatchUtils", "PopupsUtils", "SOCIAL", "Engine", "PLAY_MENU" }

  local function probe()
    for _, tn in ipairs(TABLES) do
      local t = rawget(G, tn)
      if type(t) ~= "table" then
        log("probe: table " .. tn .. " = " .. type(t))
      else
        local hits = {}
        for _, c in ipairs(CANDS) do
          local v = field(t, c)
          if v ~= nil then hits[#hits + 1] = c .. ":" .. type(v) end
        end
        log("probe: " .. tn .. " has " .. (#hits > 0 and table.concat(hits, " ") or "none of the candidates"))
      end
    end
    log("probe: xblive_privatematch=" .. getDvar("xblive_privatematch", "?") .. " lobby_maxPrivateMatchBots="
      .. getDvar("lobby_maxPrivateMatchBots", "?") .. " party_maxplayers=" .. getDvar("party_maxplayers", "?"))
  end

  local function openMenu(nm)
    log("about to open menu " .. nm .. " (luiOpenMenu)")
    local ok, err = execNow("luiOpenMenu " .. nm)
    log("luiOpenMenu " .. nm .. ": " .. (ok and "sent" or ("failed " .. tostring(err))))
    if not ok then
      local FM = field(rawget(G, "LUI"), "FlowManager")
      local f = field(FM, "RequestAddMenu")
      if type(f) == "function" then
        log("about to call LUI.FlowManager.RequestAddMenu(" .. nm .. ", true, 0)")
        local ok2, err2 = pcall(f, nm, true, 0)
        log("RequestAddMenu " .. nm .. ": " .. (ok2 and "ok" or ("error " .. tostring(err2))))
      end
    end
  end

  -- argument sets tried in order until one runs without a Lua error (a wrong one is a harmless Lua error)
  local ADD_ARGS = { { 0 }, { 0, 1 }, { 0, 1, 1 }, {}, { 1 }, { 1, 1 } }
  local unpackFn = rawget(G, "unpack") or (type(rawget(G, "table")) == "table" and rawget(G, "table").unpack)
  local function addBot(fname)
    local f = field(rawget(G, "Lobby"), fname)
    if type(f) ~= "function" then log("Lobby." .. fname .. " is " .. type(f) .. " - nothing called"); return end
    for i, args in ipairs(ADD_ARGS) do
      local shown = {}
      for j, a in ipairs(args) do shown[j] = tostring(a) end
      log("about to call Lobby." .. fname .. "(" .. table.concat(shown, ", ") .. ") try " .. i)
      local ok, err = pcall(f, unpackFn(args))
      log("Lobby." .. fname .. " try " .. i .. ": " .. (ok and ("ran, returned " .. tostring(err)) or ("Lua error " .. tostring(err))))
      if ok then break end
    end
  end

  local ACTIONS = {
    probe = probe,
    addbot = function() addBot("AddBot") end,
    addbots = function() addBot("AddBots") end,
    gamesetup = function() openMenu("GameSetupOverviewMenu") end,
    popup = function() openMenu("AddBots") end,
    pmlobby = function() openMenu("PrivateMatchLobbyPlayMenu") end,
    pmtabs = function() openMenu("PrivateMatchLobby") end,
  }
  PB.allRows = {
    { name = "PRIVATE MATCH BOTS (TEST)", dvar = "bw_pm_bots_act",
      desc = "Player bots research (11-29). Each pick runs ONE step and logs it (poi_reg.log 'blackwing playerbots:'). "
        .. "Order: PROBE, ADD 1 BOT, then the menus. Shown only while test_bots >= 1.",
      opts = { { "PICK A STEP", "0" }, { "PROBE: LOG LOBBY BOT FUNCTIONS", "probe" }, { "ADD 1 BOT (LOBBY.ADDBOT)", "addbot" },
        { "ADD BOTS (LOBBY.ADDBOTS)", "addbots" }, { "OPEN GAME SETUP", "gamesetup" },
        { "OPEN ADD BOTS POPUP", "popup" }, { "OPEN PRIVATE MATCH LOBBY", "pmlobby" },
        { "OPEN PRIVATE MATCH TABS", "pmtabs" } },
      get = function() return "0" end,
      set = function(v)
        local a = ACTIONS[tostring(v)]
        if not a then return end
        if not inFrontend() then log("step " .. tostring(v) .. " skipped: only in the front end"); return end
        log("step " .. tostring(v) .. " picked")
        local ok, err = pcall(a)
        if not ok then log("step " .. tostring(v) .. " Lua error " .. tostring(err)) end
      end },
  }
  -- ------------------------------------------------------------------ AUTO helpers (the run itself: AUTO v2 below)
  -- Member count is logged before / after each step. Count sources (the lobby Lua's own data source paths, plain or
  -- hashed keys): DataSources.alwaysLoaded.activeParty.memberCount, .privateParty.count, Lobby.GetMemberCount.
  local function dsValue(path)
    local node = rawget(G, "DataSources") or rawget(G, "_DataSources")
    for part in string.gmatch(path, "[^%.]+") do
      node = field(node, part)
      if node == nil then return nil end
    end
    local gv = field(node, "GetValue")
    if type(gv) ~= "function" then return nil end
    local ok, v = pcall(gv, node, 0)
    if ok and v ~= nil then return v end
    return nil
  end
  local function members()
    local a = dsValue("alwaysLoaded.activeParty.memberCount")
    local b = dsValue("alwaysLoaded.privateParty.count")
    local c
    local f = field(rawget(G, "Lobby"), "GetMemberCount")
    if type(f) == "function" then
      local ok, v = pcall(f, 0)
      if ok then c = v end
    end
    local n = tonumber(a) or tonumber(b) or tonumber(c)
    return n, "activeParty.memberCount=" .. tostring(a) .. " privateParty.count=" .. tostring(b)
      .. " Lobby.GetMemberCount=" .. tostring(c)
  end
  local function step(name, fn)
    local n0, s0 = members()
    log("AUTO step " .. name .. ": members before " .. s0)
    local ok, err = pcall(fn)
    if not ok then log("AUTO step " .. name .. " Lua error " .. tostring(err)) end
    local n1, s1 = members()
    log("AUTO step " .. name .. ": members right after " .. s1)
    return n0
  end

  -- ------------------------------------------------------------------ 11-29 ~19:50: AUTO v2 (pmauto3), no clicks
  -- 19:40 test: Lobby.AddBot is nil; Lobby.AddBots(0) / (0,1) = argument error, (0,1,1) ran and returned false (still 1
  -- member) while BO7 sat on CoD HQ with xblive_privatematch 0. The popup's confirm builds numBotsToAdd + difficultyIndex,
  -- so AddBots is (controller, count, difficulty). The private match is made by PLAY_MENU.CreatePrivateMatch (the
  -- createMatchButton of PrivateMatchPopupButtons; JoinPrivateMatch needs a join code). Flow:
  --   wait  : in the ZOMBIES front end (GameModesUtils active-mode check, as blackwing_menu_post.lua) for 15 s
  --   create: PROBE; if xblive_privatematch is 0: PLAY_MENU.CreatePrivateMatch(params) - 11-29 ~20:15 v3, decoded from
  --           its LuaJIT bytecode (luafile_3479061555f4eb43 proto 112, lines 2903-2933): ONE table argument. It first runs
  --           Engine.ExecNow(CoD[0x4c9995f06c8e8f8d](), params.controller) (the private match command), then reads
  --           params.forcePlayMode, params.modeInfo.bundle (two hashed fields), PRIVATE_MATCH.GetPrivateRecipe(modeInfo),
  --           params.useMainMenuKeyartTransition, and navigates (RequestAutomaticNavigation 11, { modeInfo }). The popup
  --           button calls it as PLAY_MENU.CreatePrivateMatch(a, b, c) with the popup opener's 3 arguments.
  --           We log the command string CoD[0x4c99..]() returns, look for a live modeInfo table, then call it with
  --           { controller = 0, modeInfo = <found or nil> }. Without modeInfo it errors AFTER the command ran.
  --   bots  : Lobby.AddBots(controller, count, difficulty) variants 3 s apart until the member count goes up; done
  -- Repeat guard: a Lua upvalue (PB.autoState) plus xblive_privatematch = 1 skips the create. The 20:05 test showed a
  -- console-set dvar (bw_pb_stage) cannot be created from the front end, so that dvar is gone.
  -- The popup step is gone (luiOpenMenu AddBots reloaded the UI).
  local function inZombiesFrontend()
    if not inFrontend() then return false end
    local modes = rawget(G, "GameModesUtils")
    if type(modes) == "table" and type(hashName) == "function" then
      local okH, hk = pcall(hashName, "0x589367a5b3c4aa7f")
      local active = okH and hk and modes[hk]
      if type(active) == "function" then
        local ok, v = pcall(active)
        if ok then return v == true end
      end
    end
    local st = rawget(G, "LUMEN_ZM_LOCAL_START")
    return type(st) == "table" and st.context == true
  end
  -- a live modeInfo table (selected Zombies mode) one level down in the UI module tables, plain or hashed key
  local function findModeInfo()
    for _, tn in ipairs({ "PLAY_MENU", "PRIVATE_MATCH", "GameModesUtils", "GameType", "Lobby", "CoD", "MP", "ZM" }) do
      local t = rawget(G, tn)
      if type(t) == "table" then
        local mi = field(t, "modeInfo")
        if type(mi) == "table" then
          log("AUTO modeInfo found at " .. tn .. ".modeInfo (bundle " .. type(field(mi, "bundle")) .. ")")
          return mi
        end
        local okP, nxt, val = pcall(next, t)
        local guard = 0
        while okP and nxt ~= nil and guard < 400 do
          guard = guard + 1
          if type(val) == "table" then
            local m2 = field(val, "modeInfo")
            if type(m2) == "table" then
              log("AUTO modeInfo found at " .. tn .. "[" .. tostring(nxt) .. "].modeInfo (bundle " .. type(field(m2, "bundle")) .. ")")
              return m2
            end
          end
          okP, nxt, val = pcall(next, t, nxt)
        end
      end
    end
    log("AUTO no modeInfo table found in the UI module tables")
    return nil
  end
  local function callTries(label, f, sets)
    for i, args in ipairs(sets) do
      local shown = {}
      for j, a in ipairs(args) do shown[j] = tostring(a) end
      log("about to call " .. label .. "(" .. table.concat(shown, ", ") .. ") try " .. i)
      local ok, r1, r2 = pcall(f, unpackFn(args))
      log(label .. " try " .. i .. ": " .. (ok and ("ran, returned " .. tostring(r1) .. ", " .. tostring(r2)) or ("Lua error " .. tostring(r1))))
      if ok then return true end
    end
    return false
  end
  local BOT_SETS = { { 0, 1, 1 }, { 0, 1, 0 }, { 0, 1, 2 }, { 0, 1, 3 }, { 0, 2, 1 }, { 0, 1, 1, 0 }, { 0, 1, 1, 1 },
    { 0, 1, 1, "allies" } }

  PB.autoState = "wait"
  PB.autoZm = 0
  -- 11-29 ~20:35 AUTO v4 (pmauto5). 20:25 test: CoD[0x4c99..]() = 'exec default_online_mp.cfg' (CreatePrivateMatch's
  -- first line is ExecNow of that), CreatePrivateMatch({controller=0}) still errors on that line (inside another file,
  -- line 6655), xblive_privatematch stayed 0. CreatePrivateMatch is no longer called. BO7's own private match entry
  -- (luafile_238aaefe43228dc0 proto 4, decoded) is: ExecNow("xsetupprivatematchparty"); then
  -- ExecNow(CONDITIONS[0xa55b42dedd42abe7]() and "exec private_match_cp_globals.cfg" or "exec private_match_mp_globals.cfg").
  -- Nothing in the Lua dump reads or sets xblive_privatematch (no hash hit): the x-commands set it natively.
  -- Steps, 3 s apart, member count + xblive_privatematch logged after each:
  --   A ExecNow("xsetupprivatematchparty")        B ExecNow("exec private_match_cp_globals.cfg")
  --   C ExecNow("xstartprivateparty") (only while xblive_privatematch is still 0)
  --   then Lobby.AddBots(controller, count, difficulty) sets, controller = Engine.GetPrimaryController() or 0.
  local function ctrl()
    local f = field(rawget(G, "Engine"), "GetPrimaryController")
    if type(f) == "function" then
      local ok, v = pcall(f)
      if ok and tonumber(v) then return tonumber(v) end
    end
    return 0
  end
  local function cond(h)
    local f = field(rawget(G, "CONDITIONS"), h)
    if type(f) ~= "function" then return type(f) end
    local ok, v = pcall(f)
    return ok and tostring(v) or ("error " .. tostring(v))
  end
  local function state()
    local _, sx = members()
    return sx .. " xblive_privatematch=" .. getDvar("xblive_privatematch", "?") .. " xblive_privatematch_solo="
      .. getDvar("xblive_privatematch_solo", "?") .. " zombies front end=" .. tostring(inZombiesFrontend())
  end
  local function cmdStep(name, cmd)
    log("AUTO step " .. name .. ": before " .. state())
    log("about to ExecNow '" .. cmd .. "' (controller " .. tostring(PB.ctrl) .. ")")
    local exec = field(rawget(G, "Engine"), "ExecNow")
    if type(exec) == "function" then
      local ok, err = pcall(exec, cmd, PB.ctrl)
      log("ExecNow '" .. cmd .. "': " .. (ok and "ran" or ("Lua error " .. tostring(err))))
    else
      log("no Engine.ExecNow")
    end
  end
  -- 11-29 ~20:55 AUTO v5 (pmauto6). 20:45 test: A/B/C ran, xblive_privatematch stayed 0, AddBots false; right after
  -- xsetupprivatematchparty Kronos logged "lobby: private match host xuid set to ..." + "party state updated" (its private
  -- match party setup hook fired), but Lobby.GetMemberCount stayed 0 (the game lobby Lobby.* talks to never started).
  -- Kronos (XINPUT9_1_0.dll strings) registers its own console commands: xstartlobby_patched, xpartygo,
  -- sv_systemlinkStartMatch, join_session, luiOpenMenu ... and BO7's xstartlobby refuses with "xblive_privatematch or
  -- systemlink must be set to true to start lobby!". Kronos's friends code hosts a party with xstartlobby_patched.
  -- Plan: A xsetupprivatematchparty -> B exec private_match_cp_globals.cfg -> C1 xstartlobby_patched -> (game lobby
  -- still empty) S set xblive_privatematch 1 + C2 xstartlobby -> Lobby.AddBots sets. Lobby.GetMemberCount logged each step.
  local function lobbyCount()
    local f = field(rawget(G, "Lobby"), "GetMemberCount")
    if type(f) ~= "function" then return nil end
    local ok, v = pcall(f, 0)
    return ok and tonumber(v) or nil
  end
  local PLAN = {
    function() cmdStep("A", "xsetupprivatematchparty") end,
    function() log("AUTO 3 s after A: " .. state()); cmdStep("B", "exec private_match_cp_globals.cfg") end,
    function() log("AUTO 3 s after B: " .. state()); cmdStep("C1", "xstartlobby_patched") end,
    function()
      log("AUTO 3 s after C1: " .. state())
      if (lobbyCount() or 0) < 1 then
        cmdStep("S", "set xblive_privatematch 1")
        log("AUTO after S: xblive_privatematch reads " .. getDvar("xblive_privatematch", "?"))
        PB.autoC2 = true
      else
        log("AUTO: game lobby has members after C1 - S / C2 skipped")
      end
    end,
    function() if PB.autoC2 then cmdStep("C2", "xstartlobby") end end,
    function() log("AUTO 3 s after C2: " .. state()) end,
  }

  -- 11-29 ~21:10 AUTO v6 (pmauto7): after the bot is in the party. 21:00 test: the bot joined (AddBots(0,1,1) true
  -- after xstartlobby), but the Zombies lobby waited forever at "PLAYERS TO READY UP" (the bot never readies).
  -- BO7 dvars (Kronos dvar table): pt_AliensReadyUpPrivateInUse / pt_AliensReadyUpPublicInUse ("Do we use the Aliens
  -- Ready Up feature in private / public lobbies?"), party_lobbyforcestarttime ("milliseconds to wait before allowing
  -- players to force start a match"). Kronos registers the console command xpartygo.
  --   R right away: set pt_AliensReadyUpPublicInUse 0, pt_AliensReadyUpPrivateInUse 0, party_lobbyforcestarttime 0
  --     (read back; a protected dvar reads its old value, like xblive_privatematch did)
  --   G from 60 s after the bot joined, every 30 s while still in the front end (4 tries): xpartygo, then on the
  --     2nd try sv_systemlinkStartMatch too. Pick the map + Ready Up within the first 60 s.
  local START_SETS = { { "pt_AliensReadyUpPublicInUse", "0" }, { "pt_AliensReadyUpPrivateInUse", "0" },
    { "party_lobbyforcestarttime", "0" } }
  local function startSteps()
    if PB.autoS == 0 then
      for _, d in ipairs(START_SETS) do
        local before = getDvar(d[1], "?")
        execSet(d[1], d[2])
        log("AUTO R: set " .. d[1] .. " " .. d[2] .. " (was " .. before .. ", reads " .. getDvar(d[1], "?") .. ")")
      end
      log("AUTO: start tries begin in 60 s - pick the map and Ready Up now. " .. state())
      PB.autoS = 1
      PB.autoAt = PB.n + 240
      return
    end
    if not inFrontend() then
      log("AUTO: left the front end (match loading) after start try " .. tostring(PB.autoS - 1))
      PB.autoState = "done"
      return
    end
    if PB.autoS > 4 then
      log("AUTO done: still in the front end after 4 start tries. " .. state())
      PB.autoState = "done"
      return
    end
    cmdStep("G" .. PB.autoS, "xpartygo")
    if PB.autoS == 2 then cmdStep("G2b", "sv_systemlinkStartMatch") end
    PB.autoS = PB.autoS + 1
    PB.autoAt = PB.n + 120
  end

  PB.auto = function(front, on)
    if not on or PB.autoState == "done" then return end
    if PB.autoState == "start" then
      if PB.n >= PB.autoAt then startSteps() end
      return
    end
    if not front then return end
    local s = PB.autoState
    if s == "wait" then
      if inZombiesFrontend() then PB.autoZm = PB.autoZm + 1 else PB.autoZm = 0 end
      if PB.autoZm == 1 then log("AUTO: Zombies front end seen; steps in 15 s") end
      if PB.autoZm >= 60 then
        PB.ctrl = ctrl()
        log("AUTO start (v4): " .. state() .. " controller " .. tostring(PB.ctrl)
          .. " CONDITIONS[0xa55b42dedd42abe7]()=" .. cond("0xa55b42dedd42abe7")
          .. " CONDITIONS[0x4dcfa593b1141755]()=" .. cond("0x4dcfa593b1141755"))
        step("PROBE", probe)
        local nowN = members()
        if nowN and nowN >= 2 then
          log("AUTO: party already has " .. tostring(nowN) .. " members - add steps skipped, going to the start steps")
          PB.autoState = "start"
          PB.autoS = 0
          PB.autoAt = PB.n
          return
        end
        PB.autoState = "plan"
        PB.autoP = 0
        PB.autoAt = PB.n
      end
    elseif s == "plan" and PB.n >= PB.autoAt then
      PB.autoP = PB.autoP + 1
      local f = PLAN[PB.autoP]
      if f then
        local ok, err = pcall(f)
        if not ok then log("AUTO plan step " .. PB.autoP .. " Lua error " .. tostring(err)) end
        PB.autoAt = PB.n + 12
      else
        PB.autoState = "bots"
        PB.autoI = 0
        PB.autoAt = PB.n
      end
    elseif s == "bots" and PB.n >= PB.autoAt then
      local f = field(rawget(G, "Lobby"), "AddBots")
      if PB.autoI == 0 then
        PB.autoBase = members()
        if type(f) ~= "function" then
          log("AUTO: Lobby.AddBots is " .. type(f) .. " - done")
          PB.autoState = "done"
          return
        end
      else
        local n, sx = members()
        log("AUTO 3 s after AddBots set " .. PB.autoI .. ": " .. sx)
        if n and PB.autoBase and n > PB.autoBase then
          log("AUTO RESULT: member count " .. tostring(PB.autoBase) .. " -> " .. tostring(n) .. " after Lobby.AddBots set " .. PB.autoI)
          PB.autoState = "start"
          PB.autoS = 0
          PB.autoAt = PB.n
          return
        end
      end
      PB.autoI = PB.autoI + 1
      local args = BOT_SETS[PB.autoI]
      if not args then
        log("AUTO done: no member joined after " .. #BOT_SETS .. " Lobby.AddBots sets. Last state: " .. state())
        PB.autoState = "done"
        return
      end
      local a2 = {}
      for j, v in ipairs(args) do a2[j] = v end
      a2[1] = PB.ctrl
      step("ADD BOTS set " .. PB.autoI, function() callTries("Lobby.AddBots", f, { a2 }) end)
      PB.autoAt = PB.n + 12
    end
  end

  -- ================================================================== REAL BOTS FEATURE (11-29 ~21:30, v2.0)
  -- Proven 11-29 21:20 (D:\zm_bo7_logs\poi_1129_4160_PLAYERBOT_IN_MATCH.log): a real BO7 bot player in a Zombies
  -- match. Recipe, Zombies front end, the host alone in his party:
  --   ExecNow xsetupprivatematchparty -> exec private_match_cp_globals.cfg -> xstartlobby_patched (Kronos) ->
  --   xstartlobby -> Lobby.AddBots(controller, count, difficulty) returns true, "lobby: N active players" ->
  --   the host picks a map + Ready Up (the bots never ready) -> Kronos's xpartygo starts the match.
  -- Setting: BO7 Settings -> BLACKWING STATION: COMPUTER PLAYERS -> COMPUTER PLAYERS (REAL BOTS) 0-31. OFF (0) by default.
  -- No-click: Kronos's players\progression.cfg test_bots 1-3 sets the count until the row is touched (Kronos describes
  -- that value as "zombies bots added to your lobby (0-3)"). So the old test AUTO (pmauto*) no longer runs with test_bots;
  -- the manual test-step row (shown while test_bots >= 1) stays for diagnostics.
  -- The choice lives in this file's table only (Lua can not make a dvar), so it is per game session.
  -- Start: when the lobby model says the host readied or matchmaking began (frontEnd.lobby.* paths below), xpartygo;
  -- if none of those paths can be read, the proven timer: 60 s after the bots joined, then every 30 s (4 tries);
  -- if they can be read but never signal, timed tries from 2 min after the join (4 tries, 30 s apart).
  PB.want = PB.want or 0
  PB.feat = { st = "idle" }
  if type(old) == "table" and tonumber(rawget(old, "storeCount")) then PB.storeCount = tonumber(rawget(old, "storeCount")) end
  do
    local v0 = math.floor(tonumber(getDvar("bw_real_bots", "")) or 0)
    if v0 >= 1 and v0 > (PB.storeCount or 0) then PB.storeCount = v0 end
  end
  -- 11-29 ~21:55 owner "try and spawn in the max 71": level.maxclients is 32 in a squad match, so 31 bots + the host is
  -- the client ceiling; the lobby caps (playlist lobby_maxPrivateMatchBots 4, 11 read in game) may stop it earlier.
  -- Above the real-bot count the Bot Brain's zombie computers fill up to 71.
  local MAX_BOTS = 31
  local READY_PATHS = { "frontEnd.lobby.isGameStartRequested", "frontEnd.lobby.isMatchmakingActive",
    "frontEnd.lobby.countdown", "frontEnd.lobby.starting" }
  local function readyState()
    local parts, any, known = {}, false, false
    for _, pth in ipairs(READY_PATHS) do
      local v = dsValue(pth)
      parts[#parts + 1] = pth:gsub("frontEnd%.lobby%.", "") .. "=" .. tostring(v)
      if v ~= nil then known = true end
      if v == true or (tonumber(v) or 0) > 0 then any = true end
    end
    return any, known, table.concat(parts, " ")
  end
  local function fexec(tag, cmd)
    local exec = field(rawget(G, "Engine"), "ExecNow")
    if type(exec) ~= "function" then log("real bots " .. tag .. ": no Engine.ExecNow"); return end
    local ok, err = pcall(exec, cmd, PB.ctrl or 0)
    log("real bots " .. tag .. ": ExecNow '" .. cmd .. "' " .. (ok and "ran" or ("Lua error " .. tostring(err))))
  end
  local SETUP = { "xsetupprivatematchparty", "exec private_match_cp_globals.cfg", "xstartlobby_patched", "xstartlobby" }

  -- 11-29 ~23:35: the 20-bot run stopped at party 21 (party_maxplayers 32, lobby_maxPrivateMatchBots 11, so neither).
  -- The playlist catalogue's global dvars hold one value 21 (#x3 5f206e3cb24881c) and one 24 (#x3 2d93bd0eac4c5e38),
  -- names unknown (not in the Kronos name table). capReport reads them by hash + the named size dvars; raiseCaps
  -- sets the named ones by console and the two hashed ones through Dvar.SetDvarInt / SetDvarString on the hash key
  -- (RISKY: SetDvarString on a native int dvar crashed BO7 at startup once - here it runs only in the lobby, last).
  local capReport, raiseCaps
  local NAMED_CAPS = { "party_maxplayers", "party_maxPrivatePartyPlayers", "party_gamesize", "party_maxSquadSize",
    "party_teamCount", "party_partyPlayerCount", "party_lobbyPlayerCount", "lobby_maxPrivateMatchBots", "ui_maxclients",
    "sv_maxclients", "com_maxclients", "bot_maxnumallybots" }
  local HASH_CAPS = { { "0x05f206e3cb24881c", "catalogue 21" }, { "0x2d93bd0eac4c5e38", "catalogue 24" } }
  local function hashKey(hx)
    if type(hashDvar) == "function" then
      local ok, h = pcall(hashDvar, hx)
      if ok and h ~= nil then return h end
    end
    if type(hashName) == "function" then
      local ok, h = pcall(hashName, hx)
      if ok and h ~= nil then return h end
    end
    return nil
  end
  local function hashGet(hx)
    local k = hashKey(hx)
    local f = field(rawget(G, "Dvar"), "GetDvarString") or field(rawget(G, "Dvar"), "0x254084d7ca2317bb")
    if k == nil or type(f) ~= "function" then return "?" end
    local ok, v = pcall(f, k)
    if ok and v ~= nil and tostring(v) ~= "" then return tostring(v) end
    return ok and "?" or ("err " .. tostring(v))
  end
  capReport = function()
    local parts = {}
    for _, d in ipairs(NAMED_CAPS) do parts[#parts + 1] = d .. "=" .. getDvar(d, "?") end
    for _, h in ipairs(HASH_CAPS) do parts[#parts + 1] = h[1] .. "(" .. h[2] .. ")=" .. hashGet(h[1]) end
    return table.concat(parts, " ")
  end
  raiseCaps = function(n)
    log("real bots: RAISE step at party " .. n .. " - before: " .. capReport())
    for _, d in ipairs({ "party_maxplayers", "party_maxPrivatePartyPlayers", "party_gamesize", "lobby_maxPrivateMatchBots",
      "party_maxSquadSize" }) do
      execSet(d, "32")
    end
    local D = rawget(G, "Dvar")
    for _, h in ipairs(HASH_CAPS) do
      local k = hashKey(h[1])
      local cur = tonumber(hashGet(h[1]))
      if k ~= nil and cur and cur < 32 then
        local fi = field(D, "SetDvarInt")
        local fs = field(D, "SetDvarString")
        log("real bots: RAISE about to set " .. h[1] .. " (" .. h[2] .. ", now " .. cur .. ") to 32 via " .. (type(fi) == "function" and "Dvar.SetDvarInt" or "Dvar.SetDvarString"))
        local ok, err
        if type(fi) == "function" then ok, err = pcall(fi, k, 32) elseif type(fs) == "function" then ok, err = pcall(fs, k, "32") end
        log("real bots: RAISE " .. h[1] .. ": " .. (ok and "ran" or ("error " .. tostring(err))) .. ", reads " .. hashGet(h[1]))
      else
        log("real bots: RAISE " .. h[1] .. " skipped (key " .. tostring(k) .. ", value " .. tostring(cur) .. ")")
      end
    end
    log("real bots: RAISE after: " .. capReport() .. " - retrying +1 batches")
  end

  PB.featTick = function(front)
    local F = PB.feat
    if not PB.slAdded then -- the status logger loads after this file (s > p)
      local SLx = rawget(G, "BLACKWING_STATUSLOG")
      if type(SLx) == "table" and type(SLx.add) == "function" then
        PB.slAdded = true
        pcall(SLx.add, "bw_real_bots_gsc"); pcall(SLx.add, "bw_real_bots")
      end
    end
    -- no-click path: until the row is touched, Kronos's own "zombies bots added to your lobby (0-3)" setting
    -- (players\progression.cfg test_bots, dvar zm_test_bots) is the bot count
    -- 11-29 ~22:05: Kronos clamps test_bots to 3 and this Lua has no io library. Bigger counts come from dvar
    -- bw_real_bots, set by gsc_src\zm_blackwing_realbots.gsc (bundle zm_bwb_realbots) in any match from the store
    -- kronoslackwing_playerbots\settings.json values.count (the switch also puts it in the store's "dvars" in case
    -- Kronos applies those at boot). So: first match with up to 3 (test_bots), from the next lobby on the full count.
    if not PB.userSet then
      local rawB = getDvar("bw_real_bots", "")
      local nb = math.floor(tonumber(rawB) or 0)
      -- 11-29 ~22:25 fix (maxtest1 log 7614 -> 7716): bw_real_bots read 31 at load and "" a few seconds later in the
      -- front end, so test_bots 3 won. The highest bw_real_bots seen in this game session is kept (PB.storeCount,
      -- carried over a reload of this file) and always wins over test_bots.
      if nb >= 1 and nb > (PB.storeCount or 0) then PB.storeCount = nb; log("real bots: store count " .. nb .. " seen (dvar bw_real_bots)") end
      if nb < 1 and (PB.storeCount or 0) >= 1 then nb = PB.storeCount; rawB = tostring(nb) .. " (remembered)" end
      local raw = getDvar("zm_test_bots", "0")
      local tb = math.floor(tonumber(raw) or 0)
      local src = "test_bots (progression.cfg, zm_test_bots reads '" .. tostring(raw) .. "')"
      if nb >= 1 then tb = nb; src = "dvar bw_real_bots '" .. tostring(rawB) .. "' (store count)" end
      if tb > MAX_BOTS then tb = MAX_BOTS end
      if tb >= 1 and tb ~= PB.want then PB.want = tb; log("real bots: count " .. tb .. " from " .. src) end
    end
    local want = tonumber(PB.want) or 0
    if want < 1 then
      if F.st ~= "idle" then log("real bots: setting 0 - stopped (" .. F.st .. ")"); F.st = "idle" end
      return
    end
    if F.st == "idle" then
      F.st = "wait"; F.zm = 0
      log("real bots: ON, " .. want .. " bot(s); waiting for the Zombies front end")
    end
    if F.st == "wait" then
      if not front then return end
      if inZombiesFrontend() then F.zm = F.zm + 1 else F.zm = 0 end
      if F.zm < 40 then return end
      PB.ctrl = ctrl()
      local n = members() or 1
      log("real bots: start, party " .. tostring(n) .. ", want " .. want .. " bot(s), controller " .. PB.ctrl
        .. ", lobby_maxPrivateMatchBots " .. getDvar("lobby_maxPrivateMatchBots", "?"))
      if n - 1 >= want then
        log("real bots: party already has " .. (n - 1) .. " extra member(s) - no add")
        F.st = "ready"; F.at = PB.n; F.joinedAt = PB.n
        return
      end
      F.st = "setup"; F.i = 0; F.at = PB.n
      F.bsize = 4; F.raised = nil; F.flat = 0; F.pend = nil; F.lastN = nil
    elseif F.st == "setup" and PB.n >= F.at then
      F.i = F.i + 1
      if SETUP[F.i] then
        fexec("setup " .. F.i, SETUP[F.i])
        F.at = PB.n + 12
      else
        F.st = "add"; F.tries = 0; F.at = PB.n; F.setupDone = true
      end
    elseif F.st == "add" and PB.n >= F.at then
      -- 11-29 ~22:15 owner "add 4 bots at a time till it crashes": try 1 = AddBots(N) in one call, then batches of
      -- AddBots(controller, 4, 1) 6 s apart. Each batch logs "batch K: +4 asked, party A -> B" (B is read 6 s later,
      -- right before the next batch), so the last batch line before a crash names the count. Stops at the target or
      -- when 2 batches in a row add nobody.
      local n = members() or 1
      if F.pend then
        log("real bots: batch " .. F.pend.k .. ": +" .. F.pend.c .. " asked, party " .. F.pend.a .. " -> " .. n
          .. " (returned " .. F.pend.r .. ")")
        if n <= F.pend.a then F.flat = (F.flat or 0) + 1 else F.flat = 0 end
        -- 11-29 ~23:35 owner "go to the next number": a refused batch steps the size down 4 -> 2 -> 1
        if n <= F.pend.a and (F.bsize or 4) > 1 and F.pend.k ~= "0 (first call)" then
          F.bsize = ((F.bsize or 4) == 4) and 2 or 1
          F.flat = 0
          log("real bots: batch refused at party " .. n .. " - batch size now " .. F.bsize)
        end
        F.pend = nil
      end
      local need = want - (n - 1)
      if need <= 0 then
        log("real bots: target reached: " .. (n - 1) .. " bot(s) in the party (" .. n .. " of " .. tostring(want + 1) .. ")")
        F.st = "ready"; F.joinedAt = PB.n; F.at = PB.n
        return
      end
      F.tries = F.tries + 1
      if ((F.flat or 0) >= 2 or F.tries > 60) and not F.raised and n > 1 then
        -- cap found with +1: log the cap candidates, then try to raise them once and retry +1 (RAISE step)
        F.raised = true
        F.flat = 0
        log("real bots: CAP at party " .. n .. " (" .. (n - 1) .. " bots), +1 refused twice. " .. capReport())
        raiseCaps(n)
        F.at = PB.n + 12
        return
      end
      if (F.flat or 0) >= 2 or F.tries > 60 then
        log("real bots: adding STOPPED at party " .. n .. " (" .. (n - 1) .. " bots) of " .. (want + 1) .. " wanted after "
          .. (F.tries - 1) .. " calls (" .. ((F.flat or 0) >= 2 and "2 batches in a row added nobody" or "60 calls")
          .. (F.raised and ", after the RAISE step" or "") .. "); "
          .. "lobby_maxPrivateMatchBots " .. getDvar("lobby_maxPrivateMatchBots", "?") .. ", party_maxplayers " .. getDvar("party_maxplayers", "?"))
        F.st = (n > 1) and "ready" or "failed"; F.joinedAt = PB.n; F.at = PB.n
        return
      end
      local f = field(rawget(G, "Lobby"), "AddBots")
      if type(f) ~= "function" then log("real bots: Lobby.AddBots is " .. type(f)); F.st = "failed"; return end
      if F.tries == 1 then
        log("real bots: count check before the first call: want " .. want .. " (bw_real_bots now '" .. getDvar("bw_real_bots", "")
          .. "', remembered " .. tostring(PB.storeCount) .. ", test_bots " .. getDvar("zm_test_bots", "?") .. ")")
      end
      local cnt = (F.tries == 1) and need or math.min(F.bsize or 4, need)
      local k = F.tries - 1
      if F.tries == 1 then
        log("real bots: first call: AddBots(" .. (PB.ctrl or 0) .. ", " .. cnt .. ", 1), party " .. n)
      else
        log("real bots: batch " .. k .. ": about to ask +" .. cnt .. ", party " .. n)
      end
      local ok, r = pcall(f, PB.ctrl or 0, cnt, 1)
      F.pend = { k = (F.tries == 1) and "0 (first call)" or tostring(k), c = cnt, a = n,
        r = ok and tostring(r) or ("Lua error " .. tostring(r)) }
      F.at = PB.n + 24
    elseif F.st == "ready" and PB.n >= F.at then
      F.at = PB.n + 4
      if not front or not inFrontend() then
        log("real bots: match loading (left the front end)")
        F.st = "inmatch"
        return
      end
      local any, known, txt = readyState()
      if txt ~= F.lastReady then F.lastReady = txt; log("real bots: lobby state " .. txt) end
      if known then
        if any and not F.went then
          F.went = PB.n
          log("real bots: host ready / start requested - sending xpartygo with party " .. tostring(members()) .. " (" .. tostring((members() or 1) - 1) .. " bots)")
          fexec("go", "xpartygo")
        elseif F.went and PB.n - F.went >= 120 then
          F.went = nil -- still here 30 s later: allow another go on the next ready signal
        end
        -- safety net if the readable state never signals the Ready Up: timed tries from 2 min after the join
        local since = PB.n - (F.joinedAt or PB.n)
        F.goN = F.goN or 0
        if not F.went and since >= 480 + F.goN * 120 and F.goN < 4 then
          F.goN = F.goN + 1
          log("real bots: no ready signal yet - timed xpartygo " .. F.goN .. " of 4, party " .. tostring(members()) .. " (" .. tostring((members() or 1) - 1) .. " bots)")
          fexec("go t" .. F.goN, "xpartygo")
        end
      else
        -- no readable lobby state: the proven timer
        local since = PB.n - (F.joinedAt or PB.n)
        F.goN = F.goN or 0
        if since >= 240 + F.goN * 120 and F.goN < 4 then
          F.goN = F.goN + 1
          log("real bots: no lobby ready state readable - party " .. tostring(members()) .. " - timed xpartygo " .. F.goN
            .. " of 4 (pick the map + Ready Up within 60 s of the bots joining)")
          fexec("go " .. F.goN, "xpartygo")
        end
      end
    elseif F.st == "inmatch" then
      if front and inFrontend() then
        log("real bots: back in the front end - bots are re-added for the next match")
        F.st = "wait"; F.zm = 0; F.went = nil; F.goN = 0; F.setupDone = nil
      end
    end
  end

  PB.featRows = {
    { name = "COMPUTER PLAYERS (REAL BOTS)", dvar = "bw_real_bots",
      desc = "Real BO7 bot players in your Zombies match (11-29). Pick 1-31 in the Zombies menu, wait for the bots to "
        .. "join your party (about 40 s), pick the map and Ready Up: the match starts by itself. Off by default; "
        .. "resets when the game restarts. Bot Brain gives them kit, hero and follow (kind player_lobby).",
      opts = { { "OFF", "0" }, { "1", "1" }, { "2", "2" }, { "3", "3" }, { "5", "5" }, { "7", "7" }, { "11", "11" },
        { "17", "17" }, { "23", "23" }, { "31 (MAX)", "31" } },
      get = function() return tostring(PB.want or 0) end,
      set = function(v)
        PB.want = tonumber(v) or 0
        PB.userSet = true
        log("real bots: setting COMPUTER PLAYERS (REAL BOTS) = " .. tostring(PB.want))
      end },
  }

  -- ================================================================== LOBBY BUTTONS (11-29 ~23:50, v2.1)
  -- Owner: "is there going to be an add bot button in the CoD menu?". A small panel on the Zombies front end
  -- (right side, under the party panel): a count line + ADD BOT (+1) / ADD 4 BOTS / REMOVE BOT / FILL BOTS (TO CAP),
  -- and TEAM SIZE -10 / +10 (the total the Bot Brain tops up to with zombie computers above the real-bot cap).
  -- Clicks: BO7's button action event (0xe7eefe998522ec88, like blackwing_cursed_holocrons_post.lua) and the F7
  -- menu's mouse hook (blackwing_menu_post.lua handleMouseClick calls BLACKWING_PLAYERBOTS.click(x, y), 1080p).
  -- Each click sets the target and runs the proven recipe (private party setup once per lobby, then AddBots,
  -- batches, xpartygo after Ready Up). Shown only in the Zombies front end. Every click is logged.
  local BTN = { x = 1530, w = 360, y = 560, h = 34, gap = 6 }
  local clickEvent = (type(hashName) == "function") and select(2, pcall(hashName, "0xe7eefe998522ec88")) or nil
  -- FILL = real bots up to the lobby cap: target 31, the batches step 4 -> 2 -> 1 and stop when +1 is refused twice.
  -- TEAM SIZE: dvar bw_team_size (made in every match by gsc_src\zm_blackwing_realbots.gsc from the count file
  -- kronoslackwing_playerbots\settings.json values.total, only while unset, so a -10 / +10 here stays for the session).
  -- The Bot Brain reads bw_team_size (else its spawn value) for the total. Before the first match of a session the
  -- dvar does not exist yet (Lua can not make one): -10 / +10 then only change the number shown and log it.
  PB.ui = PB.ui or {}

  local function bots() return math.max(0, (members() or 1) - 1) end
  local function target(n, why)
    local F = PB.feat
    PB.userSet = true
    PB.want = math.max(0, math.min(MAX_BOTS, n))
    log("real bots: button " .. why .. " -> target " .. PB.want .. " bot(s) (now " .. bots() .. ", state " .. tostring(F.st) .. ")")
    if PB.want < 1 then return end
    if F.st == "idle" or F.st == "wait" or F.st == "ready" or F.st == "failed" then
      F.went = nil; F.goN = 0; F.joinedAt = nil
      if F.setupDone then
        F.st = "add"; F.tries = 0; F.at = PB.n; F.bsize = 4; F.flat = 0; F.pend = nil
      else
        F.st = "wait"; F.zm = 40
      end
    end
  end
  local function removeBot()
    local f = field(rawget(G, "Lobby"), "RemoveBot")
    local before = bots()
    log("real bots: button REMOVE BOT (bots " .. before .. ", Lobby.RemoveBot is " .. type(f) .. ")")
    PB.userSet = true
    PB.want = math.max(0, before - 1)
    if type(f) ~= "function" then log("real bots: REMOVE BOT not available (no Lobby.RemoveBot); target lowered only"); return end
    for i, args in ipairs({ { PB.ctrl or 0 }, { PB.ctrl or 0, 1 }, {} }) do
      local ok, r = pcall(f, unpackFn(args))
      log("real bots: Lobby.RemoveBot try " .. i .. " (" .. #args .. " args): " .. (ok and ("returned " .. tostring(r)) or ("Lua error " .. tostring(r))))
      if ok then break end
    end
  end
  local ACTS = {
    { "ADD BOT (+1)", function() target(bots() + 1, "ADD BOT (+1)") end },
    { "ADD 4 BOTS", function() target(bots() + 4, "ADD 4 BOTS") end },
    { "REMOVE BOT", removeBot },
    { "FILL BOTS (TO CAP)", function() target(MAX_BOTS, "FILL BOTS (to the lobby cap)") end },
  }
  local function teamSize()
    local v = tonumber(getDvar("bw_team_size", ""))
    if v then return math.floor(v), true end
    return PB.teamSize, false
  end
  local function teamStep(d)
    local cur, isDvar = teamSize()
    local new = math.max(1, math.min(250, (cur or 71) + d))
    PB.teamSize = new
    if isDvar then
      execSet("bw_team_size", tostring(new))
      log("real bots: TEAM SIZE " .. tostring(cur) .. " -> " .. new .. " (dvar bw_team_size reads " .. getDvar("bw_team_size", "?") .. ")")
    else
      log("real bots: TEAM SIZE " .. tostring(cur) .. " -> " .. new .. " shown only: dvar bw_team_size does not exist before the first match (the count file values.total sets it then)")
    end
  end
  local SIZE_ACTS = {
    { "TEAM SIZE -10", function() teamStep(-10) end },
    { "TEAM SIZE +10", function() teamStep(10) end },
  }

  local function uiClose()
    if PB.ui.panel then pcall(function() PB.ui.panel:closeTree() end) end
    PB.ui.panel = nil; PB.ui.count = nil; PB.ui.hits = nil
  end
  local function uiBuild(scr)
    uiClose()
    local L = rawget(G, "LUI")
    local E = field(L, "UIElement"); local I = field(L, "UIImage"); local T = field(L, "UIStyledText") or field(L, "UIText")
    if type(E) ~= "table" or type(I) ~= "table" or type(T) ~= "table" then return end
    local panel = E.new()
    panel:SetAnchorsAndPosition(0, 1, 0, 1, 0, 1920, 0, 1080)
    pcall(function() panel:setPriority(900) end)
    pcall(function() panel:SetHandleMouse(false) end)
    scr:addElement(panel)
    PB.ui.panel = panel; PB.ui.hits = {}
    local font = field(rawget(G, "FONT_HANDLE"), "PrimaryBold")
    local function box(l, r, t, b, rgb, a)
      local u = I.new(); u:SetAnchorsAndPosition(0, 1, 0, 1, l, r, t, b)
      pcall(function() u:SetRGB(rgb) end); pcall(function() u:SetAlpha(a, 0) end)
      pcall(function() u:SetHandleMouse(false) end)
      panel:addElement(u); return u
    end
    local function text(s, l, r, t, b, size, rgb)
      local u = T.new(); u:SetAnchorsAndPosition(0, 1, 0, 1, l, r, t, b)
      if font then pcall(function() u:SetFont(font) end) end
      pcall(function() u:SetFontSize(size) end); pcall(function() u:SetAlignment(1) end)
      pcall(function() u:SetRGB(rgb) end); pcall(function() u:setText(s) end)
      panel:addElement(u); return u
    end
    local x, w, y, h, gap = BTN.x, BTN.w, BTN.y, BTN.h, BTN.gap
    box(x - 6, x + w + 6, y - 40, y + 4 * (h + gap) + 2 + 36 + h, 0x0b1320, 0.82)
    PB.ui.count = text("COMPUTER PLAYERS (REAL BOTS): 0", x, x + w, y - 36, y - 8, 18, 0xffd48d)
    for i, a in ipairs(ACTS) do
      local t = y + (i - 1) * (h + gap)
      box(x, x + w, t, t + h, 0x26344c, 1)
      text(a[1], x + 4, x + w - 4, t + 6, t + h - 4, 17, 0xffffff)
      PB.ui.hits[#PB.ui.hits + 1] = { l = x, r = x + w, t = t, b = t + h, act = a }
      local ctor = field(field(L, "UIButton"), "new")
      if type(ctor) == "function" and clickEvent ~= nil then
        local okB, btn = pcall(ctor)
        if okB and btn then
          pcall(function() btn:SetAnchorsAndPosition(0, 1, 0, 1, x, x + w, t, t + h) end)
          pcall(function() btn:SetHandleMouse(true) end)
          panel:addElement(btn)
          local on = field(btn, "addEventHandler") or field(btn, "registerEventHandler")
          if type(on) == "function" then
            pcall(on, btn, clickEvent, function() PB.press(a, "button event"); return true end)
          end
        end
      end
    end
    -- TEAM SIZE line + two half-width buttons
    local ty = y + 4 * (h + gap)
    PB.ui.size = text("TEAM SIZE: ?", x, x + w, ty + 4, ty + 30, 17, 0x9fd8ff)
    for i, a in ipairs(SIZE_ACTS) do
      local l = x + (i - 1) * (w / 2 + 3)
      local r = l + w / 2 - 3
      local t = ty + 34
      box(l, r, t, t + h, 0x26344c, 1)
      text(a[1], l + 4, r - 4, t + 6, t + h - 4, 16, 0xffffff)
      PB.ui.hits[#PB.ui.hits + 1] = { l = l, r = r, t = t, b = t + h, act = a }
      local ctor = field(field(L, "UIButton"), "new")
      if type(ctor) == "function" and clickEvent ~= nil then
        local okB, btn = pcall(ctor)
        if okB and btn then
          pcall(function() btn:SetAnchorsAndPosition(0, 1, 0, 1, l, r, t, t + h) end)
          pcall(function() btn:SetHandleMouse(true) end)
          panel:addElement(btn)
          local on = field(btn, "addEventHandler") or field(btn, "registerEventHandler")
          if type(on) == "function" then pcall(on, btn, clickEvent, function() PB.press(a, "button event"); return true end) end
        end
      end
    end
    log("real bots: lobby buttons shown (x " .. x .. "-" .. (x + w) .. ", y " .. (y - 40) .. "-" .. (y + 4 * (h + gap)) .. ")")
  end
  -- one press per 0.4 s (the button event and the mouse hook can both fire for one click)
  PB.press = function(a, how)
    if PB.lastPress and PB.n - PB.lastPress < 2 then return end
    PB.lastPress = PB.n
    log("real bots: CLICK '" .. a[1] .. "' (" .. how .. ")")
    local ok, err = pcall(a[2])
    if not ok then log("real bots: click Lua error " .. tostring(err)) end
  end
  PB.click = function(mx, my)
    if not PB.ui.panel or not PB.ui.hits then return false end
    for _, hit in ipairs(PB.ui.hits) do
      if mx >= hit.l and mx <= hit.r and my >= hit.t and my <= hit.b then
        PB.press(hit.act, "mouse " .. math.floor(mx) .. "," .. math.floor(my))
        return true
      end
    end
    return false
  end
  PB.uiTick = function(front)
    if (PB.n % 4) ~= 0 then return end
    local show = front and inFrontend() and inZombiesFrontend()
    if not show then
      if PB.ui.panel then uiClose(); log("real bots: lobby buttons hidden (not in the Zombies front end)") end
      return
    end
    local scr = getScreen()
    if not scr then return end
    local attachedOk = false
    if PB.ui.panel then
      local ok, par = pcall(function() return PB.ui.panel:getParent() end)
      attachedOk = ok and par == scr
    end
    if not attachedOk then uiBuild(scr) end
    if PB.ui.count then
      local s = "COMPUTER PLAYERS (REAL BOTS): " .. bots() .. ((tonumber(PB.want) or 0) > 0 and (" / target " .. PB.want) or "")
      if s ~= PB.ui.lastCount then PB.ui.lastCount = s; pcall(function() PB.ui.count:setText(s) end) end
    end
    if PB.ui.size then
      local ts, isDvar = teamSize()
      local s2 = "TEAM SIZE: " .. (ts and tostring(ts) or "?") .. (ts and (" (" .. bots() .. " real + " .. math.max(0, ts - 1 - bots()) .. " zombie computers)") or "") .. (isDvar and "" or " *")
      if s2 ~= PB.ui.lastSize then PB.ui.lastSize = s2; pcall(function() PB.ui.size:setText(s2) end) end
    end
  end

  -- the native pages read .rows lazily: the REAL BOTS row always, the test-step row only while test_bots >= 1
  setmetatable(PB, { __index = function(t, k)
    if k == "rows" then
      local out = {}
      for _, r in ipairs(rawget(t, "featRows") or {}) do out[#out + 1] = r end
      if (tonumber(getDvar("zm_test_bots", "0")) or 0) >= 1 then
        for _, r in ipairs(rawget(t, "allRows") or {}) do out[#out + 1] = r end
      end
      return out
    end
    return nil
  end })

  local SL = rawget(G, "BLACKWING_STATUSLOG")
  if type(SL) == "table" and type(SL.add) == "function" then
    pcall(SL.add, "bw_real_bots_gsc"); pcall(SL.add, "bw_real_bots")
  end
  local K = rawget(G, "KRONOS")
  if type(K) == "table" and type(K.onRequire) == "function" then
    pcall(K.onRequire, function() if PB.alive then pcall(startTimer) end end)
  end
  pcall(startTimer)
  log("v" .. PB.version .. " loaded (zm_test_bots " .. getDvar("zm_test_bots", "?") .. ", bw_real_bots " .. getDvar("bw_real_bots", "?") .. ")")
end
