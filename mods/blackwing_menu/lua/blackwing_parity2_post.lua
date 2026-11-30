-- Blackwing Station: Outbreak - BO3 -> BO7 PARITY 2 rows + HUD lines (BO7 Kronos), 11-29, main pc helper PARITY 2.
-- Owner: "I want everything in our menu to work on BO7 from BO3", inside BO7's own pages (no F-key menus).
-- The UNOWNED rows of blackwing_bo7_prototype\docs\bo3_bo7_parity.md, in NEW code only:
--  1. BLACKWING_PARITY2.sections / .rows = Settings rows in the SAME shape as BLACKWING_QOL.rows / BLACKWING_PARITY.rows
--     ({ name, dvar, desc, opts = { { label, value } } }) for blackwing_native_pages_post.lua (the SETTINGS agent adds
--     them to BO7's own Settings tab, one section per entry of .sections). The GSC side is the scripts\
--     zm_blackwing_parity2_*.gsc files (qol, dmgnum, comp, luck, rules, turned, checkpoint, save, tasks, marker,
--     perma, events); each reads its dvars live, so every row also works from the console (e.g. `set bw_p2_nuke 1`).
--  2. A small HUD block under the PARITY one (top right): TURNED meter, NIGHTMARE battery, SIDE TASK / CRATE, TEAM GOAL,
--     TIME BOMB (dvars bw_p2_hud_* written by the GSC). Nudge: bw_p2_hud_x / bw_p2_hud_y. Off: bw_p2_hud 0.
--  3. The season for the IN SEASON choices: bw_p2_season = "yule" (1 Dec - 6 Jan), "newyear" (30 Dec - 1 Jan, wins over
--     yule), "halloween" (15 Oct - 2 Nov) or "" from os.date when this Lua has it (logged once when it does not).
--  4. The one-shot buttons (orders, trade, tester, time bomb, tasks, locker, save) go back to 0 in the lobby so they
--     never fire as the next match loads.
-- Locals only; the only global is BLACKWING_PARITY2 (rawset). A reload closes the older copy's timer and HUD.
-- Log lines (cod25\poi_reg.log): "k1 mod: blackwing parity2: ...".
do
  local G = _G
  local old = rawget(G, "BLACKWING_PARITY2")
  if type(old) == "table" then
    old.alive = false
    if type(old.drop) == "function" then pcall(old.drop) end
  end
  local P = { alive = true, version = "1.0", ms = 0, logged = {} }
  rawset(G, "BLACKWING_PARITY2", P)

  local CL = rawget(G, "CLUA")
  local hashName = rawget(G, "xhash") or rawget(G, "PushXHash") or (type(CL) == "table" and CL.PushXHash)
  local hashDvar = rawget(G, "xhashdvar") or rawget(G, "PushXHashDvar") or (type(CL) == "table" and CL.PushXHashDvar)

  local function log(s)
    local K = rawget(G, "KRONOS")
    if type(K) == "table" and type(K.log) == "function" then pcall(K.log, "blackwing parity2: " .. tostring(s)) end
  end
  local function once(key, s)
    if P.logged[key] == s then return end
    P.logged[key] = s
    log(s)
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
  local function num(name, def) return tonumber(getDvar(name, tostring(def))) or def end

  local function inMatch()
    local f = field(rawget(G, "Engine"), "InFrontend")
    if type(f) ~= "function" then return false end
    local ok, v = pcall(f)
    return ok and v == false
  end
  local function isZombies()
    local K = rawget(G, "KRONOS")
    local f = type(K) == "table" and K.gametype
    if type(f) ~= "function" then return true end
    local ok, gt = pcall(f)
    if not ok or gt == nil then return true end
    return tostring(gt):lower():sub(1, 2) == "zm"
  end

  -- ---------------------------------------------------------------- 1. the Settings rows (native pages shape)
  local OFF_ON = { { "OFF", "0" }, { "ON", "1" } }
  local SEASON = { { "OFF", "0" }, { "ON", "1" }, { "IN SEASON", "2" } }
  local QOL = {
    { name = "NUKE PAYS MORE", dvar = "bw_p2_nuke",
      desc = "A Nuke pays everyone 100 Essence for every zombie alive when it is grabbed (BO7's own 400 counts toward it).",
      opts = OFF_ON },
    { name = "MAX AMMO FILLS CLIPS", dvar = "bw_p2_maxclip",
      desc = "A Max Ammo also fills the magazine of every gun you hold, not only the reserve.",
      opts = OFF_ON },
    { name = "ZOMBIES AT ONCE", dvar = "bw_p2_maxz",
      desc = "The most zombies alive at the same time: new ones wait until some die. BO7 already sets its own most (more than that can't be added in BO7); fewer is easier and kinder to slower PCs.",
      opts = { { "BO7 NORMAL", "0" }, { "24", "24" }, { "20", "20" }, { "16", "16" }, { "12", "12" }, { "8", "8" } } },
    { name = "SPAWN DELAY", dvar = "bw_p2_spawn",
      desc = "The pause between two zombie spawns. NONE = BO3's NO SPAWN DELAY: the horde comes in as fast as the game allows.",
      opts = { { "NORMAL", "0" }, { "FAST (HALF)", "1" }, { "NONE", "2" }, { "SLOW (DOUBLE)", "3" } } },
    { name = "BOX + PACK PRICES", dvar = "bw_p2_prices",
      desc = "The Mystery Box and every Pack-a-Punch level at NORMAL, HALF or DOUBLE price (the box gives half back / takes the price again right after the spin). In Cursed, Cursed's own Pack-a-Punch prices win.",
      opts = { { "NORMAL", "0" }, { "HALF", "1" }, { "DOUBLE", "2" } } },
    { name = "POWER-UPS BY GAME", dvar = "bw_p2_puset",
      desc = "Which power-ups zombies drop: only that game's ones (a drop outside the set turns into one inside it). WORLD AT WAR: Max Ammo, Insta-Kill, Double Points, Nuke, Carpenter. BLACK OPS adds Fire Sale and the Death Machine. BLACK OPS II: Fire Sale and the Perk Bottle. BLACK OPS III: all of those. RANDOM: one of the four each match.",
      opts = { { "BO7 (ALL)", "0" }, { "WORLD AT WAR", "1" }, { "BLACK OPS", "2" }, { "BLACK OPS II", "3" }, { "BLACK OPS III", "4" }, { "RANDOM", "9" } } },
    { name = "DAMAGE NUMBERS", dvar = "bw_p2_dmgnum",
      desc = "Numbers pop where your hits land on a zombie (BO7's own damage-number widget). HEADS + KILLS: only headshots and killing blows. If BO7 already shows numbers for you, leave this OFF or you will see two.",
      opts = { { "OFF", "0" }, { "EVERY HIT", "1" }, { "HEADS + KILLS", "2" } } },
  }
  local COMP = {
    { name = "COMPUTER SKILL", dvar = "bw_p2_cskill",
      desc = "ROOKIE: wanders farther, slower to come and revive, weaker hits. VETERAN: as made. JEDI MASTER: stays close, quick revives, hard hits, heals itself. RANDOM: one each match.",
      opts = { { "VETERAN", "1" }, { "ROOKIE", "0" }, { "JEDI MASTER", "2" }, { "RANDOM", "9" } } },
    { name = "ORDER (IN MATCH)", dvar = "bw_p2_order",
      desc = "BO3's order keys as buttons: FOLLOW ME, HOLD POSITION (where you stand now), REGROUP on you, OPEN THIS DOOR (the closed door next to you; you pay its price). Revives come by themselves.",
      opts = { { "READY", "0" }, { "FOLLOW ME", "1" }, { "HOLD POSITION", "2" }, { "REGROUP", "3" }, { "OPEN THIS DOOR", "4" } } },
    { name = "COMPUTERS BUY DOORS", dvar = "bw_p2_cdoors",
      desc = "A computer teammate standing at a closed door opens it. ON: the host pays the door's price (no money, no door). FREE: no price.",
      opts = { { "OFF", "0" }, { "ON (HOST PAYS)", "1" }, { "FREE", "2" } } },
    { name = "BOT TEXT", dvar = "bw_p2_bottext",
      desc = "What the computer teammates say also shows on screen.",
      opts = OFF_ON },
    { name = "TESTER: COMPUTERS GOD MODE", dvar = "bw_p2_cgod",
      desc = "Computer teammates never die (their health is topped up all the time).",
      opts = OFF_ON },
  }
  local RULES = {
    { name = "CURSED ALTAR", dvar = "bw_p2_altar",
      desc = "Swap your Cursed Holocrons IN the match (pause > Settings or the Relics page) during rounds 1 and 2; from round 3 they are sealed. Every active holocron gives +15% Essence.",
      opts = OFF_ON },
    { name = "CARRY-FORWARD RULES", dvar = "bw_p2_carry",
      desc = "Everyone is told at the start what carries over (augments, research, rank, the pass, your Settings picks) and what starts fresh (guns, points, armor, Pack-a-Punch; SAVED MATCH > CONTINUE keeps those).",
      opts = OFF_ON },
    { name = "LUCKY DOORS", dvar = "bw_p2_lucky",
      desc = "Every door you buy rolls a surprise: mostly good (points, a free perk, a power-up, armor), sometimes bad (lose points, slowed, an ambush). The more doors bought, the better the luck and the pricier the doors still shut (+10% each, at most double).",
      opts = OFF_ON },
    { name = "GAMBLE POWER-UPS", dvar = "bw_p2_gamble",
      desc = "One power-up in four is a GAMBLE for whoever grabs it: another power-up, +1000, a free perk... or -500, a sprinting horde, a slow.",
      opts = OFF_ON },
    { name = "TRADE MY GUN (IN MATCH)", dvar = "bw_p2_trade",
      desc = "Stand next to a teammate: GIVE hands him the gun in your hands (with its ammo), SWAP trades your held guns.",
      opts = { { "READY", "0" }, { "GIVE", "1" }, { "SWAP", "2" } } },
    { name = "TEAM GOAL", dvar = "bw_p2_goal",
      desc = "A goal for the whole squad (shown top right). Met: +5000 each and a ring of power-ups.",
      opts = { { "OFF", "0" }, { "50,000 ESSENCE", "1" }, { "100,000 ESSENCE", "2" }, { "250,000 ESSENCE", "3" }, { "ROUND 20", "4" }, { "ROUND 30", "5" }, { "ROUND 50", "6" } } },
    { name = "TEAM ENDING", dvar = "bw_p2_ending",
      desc = "KEEP PLAYING after the TEAM GOAL, or END THE MATCH 15 seconds after it is met (a win).",
      opts = { { "KEEP PLAYING", "0" }, { "END THE MATCH", "1" } } },
    { name = "TESTER: TARGET", dvar = "bw_p2_ttarget",
      desc = "Who the TESTER buttons below act on: you (the host) or every player.",
      opts = { { "ME", "0" }, { "EVERYONE", "1" } } },
    { name = "TESTER: GIVE POINTS (IN MATCH)", dvar = "bw_p2_tpoints",
      desc = "Essence now, for the TESTER: TARGET.",
      opts = { { "READY", "0" }, { "+1,000", "1" }, { "+10,000", "2" }, { "+100,000", "3" }, { "+900,000", "4" } } },
    { name = "TESTER: REFILL GUNS (IN MATCH)", dvar = "bw_p2_tammo",
      desc = "Every gun's magazine and reserve full now, for the TESTER: TARGET.",
      opts = { { "READY", "0" }, { "REFILL NOW", "1" } } },
  }
  local TURNED = {
    { name = "TURNED", dvar = "bw_p2_turned",
      desc = "Zombie hits build up infection (top right). Full = TURNED for the rest of the round: zombies ignore you, your guns do nothing to them, your melee hits four times as hard. The next round cures you; a revive drops infection to 40, a Max Ammo halves it. FAST: twice the infection a hit.",
      opts = { { "OFF", "0" }, { "ON", "1" }, { "FAST", "2" } } },
    { name = "NIGHTMARE (HALLOWEEN)", dvar = "bw_p2_nightmare",
      desc = "Your flashlight battery drains 1 a second and kills charge it (+5). Flat: you stumble until a kill. Stray more than about 15 m from every teammate and you lose health (not in solo). IN SEASON: only from 15 Oct to 2 Nov.",
      opts = SEASON },
    { name = "CHRISTMAS (YULE)", dvar = "bw_p2_yule",
      desc = "Gift lines on every power-up, a festive line each round and a gift power-up for everyone every 5th round. IN SEASON: 1 Dec to 6 Jan.",
      opts = SEASON },
    { name = "NEW YEAR", dvar = "bw_p2_newyear",
      desc = "Once a match (from round 5) a MIDNIGHT ROUND: a countdown, the horde sprints, survive it for +2000 and a Max Ammo; cheer lines on power-ups. IN SEASON: 30 Dec to 1 Jan.",
      opts = SEASON },
  }
  local SAVES = {
    { name = "CHECKPOINTS", dvar = "bw_p2_checkpoints",
      desc = "Each round start is a checkpoint. When the whole squad goes down everyone gets a self revive; once all are up the round starts over with the guns, points and perks you had at its start.",
      opts = OFF_ON },
    { name = "TIME BOMB", dvar = "bw_p2_timebomb",
      desc = "One Time Bomb: PLANT it, and DETONATE later to send everyone back to that moment (place, guns, ammo, points, perks; the round starts over, or the counter is wound back). A Max Ammo brings a new bomb.",
      opts = OFF_ON },
    { name = "TIME BOMB (IN MATCH)", dvar = "bw_p2_bomb_act",
      desc = "PLANT the bomb now, or DETONATE the one planted.",
      opts = { { "READY", "0" }, { "PLANT", "1" }, { "DETONATE", "2" } } },
    { name = "SAVE EVERY ROUND", dvar = "bw_p2_autosave",
      desc = "The match is saved at the start of every round from round 2 (round, power, doors, and each player's Essence, perks and guns).",
      opts = OFF_ON },
    { name = "SAVE NOW (IN MATCH)", dvar = "bw_p2_save_now",
      desc = "BO3's SAVE AND QUIT: saves now; then leave from the pause menu.",
      opts = { { "READY", "0" }, { "SAVE NOW", "1" } } },
    { name = "CONTINUE SAVED MATCH", dvar = "bw_p2_continue",
      desc = "ON: the next match on the SAME map picks the saved match up when its first round starts (then this goes back to OFF).",
      opts = OFF_ON },
  }
  local TASKS = {
    { name = "SIDE TASKS", dvar = "bw_p2_tasks",
      desc = "Every 2nd round a team task (90 s) starts where the host stands, with a map marker: CULL, MELEE, HEADS, HOLD, CROUCH, POINT-BLANK or SURVIVE. Computer teammates' kills count. Done: +1500 each and a power-up.",
      opts = OFF_ON },
    { name = "START A TASK (IN MATCH)", dvar = "bw_p2_task_go",
      desc = "Starts a side task now (also with SIDE TASKS off).",
      opts = { { "READY", "0" }, { "START NOW", "1" } } },
    { name = "TASK CRATES", dvar = "bw_p2_crates",
      desc = "Done tasks fill the team crate a tier instead: COMMON, RARE, EPIC, LEGENDARY. Claim it (below) for everyone: more Essence each tier, a power-up from RARE, a free perk each from EPIC, a power-up ring at LEGENDARY.",
      opts = OFF_ON },
    { name = "CLAIM CRATE (IN MATCH)", dvar = "bw_p2_task_claim",
      desc = "Everyone gets the crate's tier reward now; the crate goes back to empty.",
      opts = { { "READY", "0" }, { "CLAIM NOW", "1" } } },
    { name = "PERMA-PERKS", dvar = "bw_p2_perma",
      desc = "Hidden bonuses earned by playing a certain way, kept between games for the host: HEADSHOTS (25 headshot kills in a row: +25% headshot damage), QUICK REVIVE (10 revives), CASH BACK (go prone right after a 500+ buy), JUGGERNOG (15 melee kills before round 6: 3 free hits a round), INSTA-KILL (25 Insta-Kill kills unhurt). Lost by the opposite.",
      opts = OFF_ON },
    { name = "PERMA-PERKS: SHOW MINE (IN MATCH)", dvar = "bw_p2_perma_show",
      desc = "Your perma-perks and how far you are with each, on screen.",
      opts = { { "READY", "0" }, { "SHOW", "1" } } },
    { name = "LOCKER: PUT GUN IN (IN MATCH)", dvar = "bw_p2_locker_put",
      desc = "The host's WEAPONS LOCKER: the gun in your hands goes in (ammo and Pack-a-Punch with it) and waits for any later match. Never your last gun, a wonder weapon or a knife.",
      opts = { { "READY", "0" }, { "PUT IN", "1" } } },
    { name = "LOCKER: TAKE GUN OUT (IN MATCH)", dvar = "bw_p2_locker_take",
      desc = "Takes the locker's gun back (this map must have that gun).",
      opts = { { "READY", "0" }, { "TAKE OUT", "1" } } },
  }
  P.sections = {
    { id = "bw_p2_qol", name = "BLACKWING STATION: QUALITY OF LIFE II", rows = QOL },
    { id = "bw_p2_comp", name = "BLACKWING STATION: COMPUTER ORDERS", rows = COMP },
    { id = "bw_p2_rules", name = "BLACKWING STATION: ALTAR, LUCK & TEAM", rows = RULES },
    { id = "bw_p2_turned", name = "BLACKWING STATION: TURNED & SEASONAL EVENTS", rows = TURNED },
    { id = "bw_p2_saves", name = "BLACKWING STATION: CHECKPOINTS, TIME BOMB & SAVED MATCH", rows = SAVES },
    { id = "bw_p2_tasks", name = "BLACKWING STATION: SIDE TASKS, PERMA-PERKS & LOCKER", rows = TASKS },
  }
  P.rows = {}
  for _, sec in ipairs(P.sections) do
    for _, r in ipairs(sec.rows) do P.rows[#P.rows + 1] = r end
  end
  local ONE_SHOTS = { "bw_p2_order", "bw_p2_trade", "bw_p2_tpoints", "bw_p2_tammo", "bw_p2_bomb_act", "bw_p2_save_now",
    "bw_p2_task_go", "bw_p2_task_claim", "bw_p2_perma_show", "bw_p2_locker_put", "bw_p2_locker_take" }
  P.oneShots = ONE_SHOTS
  local GSC = { "q", "d", "c", "l", "r", "t", "k", "v", "s", "m", "p", "e" }
  local GSC_NAME = { q = "qol", d = "dmgnum", c = "comp", l = "luck", r = "rules", t = "turned", k = "checkpoint",
    v = "save", s = "tasks", m = "marker", p = "perma", e = "events" }

  -- ---------------------------------------------------------------- 2. HUD block (top right, under the PARITY one)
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
  local function C(r, g, b) return math.floor(r * 255 + 0.5) * 65536 + math.floor(g * 255 + 0.5) * 256 + math.floor(b * 255 + 0.5) end
  local BLACK, GOLD, RED = 0, C(1, 0.84, 0.32), C(1, 0.45, 0.4)
  local function font()
    local f = rawget(G, "FONT_HANDLE")
    return field(f, "PrimaryBold") or field(f, "TertiaryMedium") or field(f, "SecondaryRegular")
  end
  local function newElem(kind)
    local L = rawget(G, "LUI")
    local cls = field(L, kind)
    if type(cls) ~= "table" or type(cls.new) ~= "function" then error("no LUI " .. tostring(kind), 0) end
    return cls.new()
  end
  local function newText()
    local L = rawget(G, "LUI")
    local cls = type(L) == "table" and (rawget(L, "UIStyledText") or field(L, "UIStyledText") or field(L, "UIText"))
    if type(cls) ~= "table" or type(cls.new) ~= "function" then error("no LUI text widget", 0) end
    return cls.new()
  end
  local function passive(e)
    pcall(function() e:SetHandleMouse(false) end)
    pcall(function() e:setFocusable(false) end)
  end
  local function box(e, l, r, t, b) e:SetAnchorsAndPosition(0, 1, 0, 1, l, r, t, b) end
  local function text(p, size, rgb, l, r, t, b)
    local e = newText()
    box(e, l, r, t, b)
    local f = font()
    if f then pcall(function() e:SetFont(f) end) end
    pcall(function() e:SetFontSize(size) end)
    pcall(function() e:SetAlignment(2) end)
    pcall(function() e:SetRGB(rgb, 0) end)
    pcall(function() e:setText("") end)
    p:addElement(e)
    return e
  end
  local function label(p, size, rgb, l, r, t, b)
    local sh = text(p, size, BLACK, l + 2, r + 2, t + 2, b + 2)
    pcall(function() sh:SetAlpha(0.75, 0) end)
    local fg = text(p, size, rgb, l, r, t, b)
    local o = { last = nil }
    function o.set(s)
      s = tostring(s or "")
      if s ~= o.last then
        o.last = s
        pcall(function() fg:setText(s) end)
        pcall(function() sh:setText(s) end)
      end
    end
    return o
  end

  local LINES = 5
  local function dropHud()
    if P.hud then close(P.hud.el) end
    P.hud = nil
  end
  local function buildHud(scr)
    local el = newElem("UIElement")
    passive(el)
    pcall(function() el:setPriority(897) end)
    local x, y = num("bw_p2_hud_x", 0), num("bw_p2_hud_y", 0)
    box(el, 1430 + x, 1890 + x, 262 + y, 262 + y + LINES * 24)
    scr:addElement(el)
    local h = { el = el, root = scr, lines = {} }
    for i = 1, LINES do
      h.lines[i] = label(el, 17, i == 1 and RED or GOLD, 0, 460, (i - 1) * 24, (i - 1) * 24 + 22)
    end
    return h
  end
  local HUD_DVARS = { "bw_p2_hud_turn", "bw_p2_hud_night", "bw_p2_hud_task", "bw_p2_hud_goal", "bw_p2_hud_bomb" }
  local function hudLines()
    local out = {}
    if getDvar("bw_p2_hud", "1") == "0" then return out end
    for _, d in ipairs(HUD_DVARS) do
      local s = getDvar(d, "")
      if s ~= "" then out[#out + 1] = s end
    end
    return out
  end
  local function refreshHud(scr)
    local lines = hudLines()
    if #lines == 0 then
      if P.hud then dropHud() end
      return
    end
    if not P.hud or P.hud.root ~= scr or not attached(P.hud.el) then
      dropHud()
      local ok, h = pcall(buildHud, scr)
      if ok and h then
        P.hud = h
        log("hud: built (top right, under PARITY)")
      else
        once("hudErr", "hud: build err " .. tostring(h))
        return
      end
    end
    for i = 1, LINES do P.hud.lines[i].set(lines[i] or "") end
  end

  -- ---------------------------------------------------------------- 3. the season
  local function seasonNow()
    local osT = rawget(G, "os")
    if type(osT) ~= "table" or type(osT.date) ~= "function" then return nil end
    local ok, m = pcall(osT.date, "%m")
    local ok2, d = pcall(osT.date, "%d")
    m, d = ok and tonumber(m), ok2 and tonumber(d)
    if not m or not d then return nil end
    if (m == 12 and d >= 30) or (m == 1 and d <= 1) then return "newyear" end
    if m == 12 or (m == 1 and d <= 6) then return "yule" end
    if (m == 10 and d >= 15) or (m == 11 and d <= 2) then return "halloween" end
    return ""
  end
  local function seasonTick()
    local s = seasonNow()
    if s == nil then
      once("season", "season: no os.date in this Lua; IN SEASON choices stay off (set bw_p2_season by hand)")
      return
    end
    if getDvar("bw_p2_season", "") ~= s then
      setDvar("bw_p2_season", s)
      log("season: '" .. s .. "'")
    end
  end

  -- ---------------------------------------------------------------- the 100 ms loop
  local wasIn = false
  local function tick()
    P.ms = P.ms + 100
    if P.ms % 5000 == 100 then pcall(seasonTick) end
    local inM = inMatch() and isZombies()
    if not inM then
      if wasIn then log("left the match") end
      wasIn = false
      if P.hud then dropHud() end
      for _, d in ipairs(ONE_SHOTS) do
        if getDvar(d, "0") ~= "0" then setDvar(d, "0") end
      end
      return
    end
    if not wasIn then
      wasIn = true
      local st = {}
      for _, k in ipairs(GSC) do
        st[#st + 1] = GSC_NAME[k] .. "=" .. getDvar("bw_p2" .. k .. "_gsc", "-")
      end
      log("match: nuke=" .. getDvar("bw_p2_nuke", "0") .. " maxclip=" .. getDvar("bw_p2_maxclip", "0") ..
        " maxz=" .. getDvar("bw_p2_maxz", "0") .. " spawn=" .. getDvar("bw_p2_spawn", "0") ..
        " prices=" .. getDvar("bw_p2_prices", "0") .. " puset=" .. getDvar("bw_p2_puset", "0") ..
        " turned=" .. getDvar("bw_p2_turned", "0") .. " checkpoints=" .. getDvar("bw_p2_checkpoints", "0") ..
        " continue=" .. getDvar("bw_p2_continue", "0") .. " season=" .. getDvar("bw_p2_season", "") ..
        " save=" .. getDvar("bw_p2_save_info", "-") .. " | gsc " .. table.concat(st, " "))
    end
    local scr = getScreen()
    if scr then pcall(refreshHud, scr) end
    -- the GSC debug lines, once each
    if P.ms % 500 == 0 then
      for _, k in ipairs(GSC) do
        local d = getDvar("bw_p2" .. k .. "_dbg", "")
        if d ~= "" then once("dbg" .. k, "gsc " .. GSC_NAME[k] .. ": " .. d) end
      end
    end
  end

  local function startTimer()
    if not P.alive then return end
    local scr = getScreen()
    if not scr then return end
    if P.timer then
      if attached(P.timer) then
        local ok, par = pcall(function() return P.timer:getParent() end)
        if ok and par == scr then return end
      end
      close(P.timer)
      P.timer = nil
    end
    pcall(function()
      local t = newElem("UIElement")
      passive(t)
      scr:addElement(t)
      P.timer = t
      local lastErr
      local function loop()
        if not P.alive or P.timer ~= t then return end
        local ok, err = pcall(tick)
        if not ok and tostring(err) ~= lastErr then lastErr = tostring(err); log("tick err " .. lastErr) end
        local okw, anim = pcall(function() return t:Wait(100) end)
        if okw and anim then anim.onComplete = function() pcall(loop) end else P.timer = nil end
      end
      loop()
    end)
  end

  P.drop = function()
    P.alive = false
    dropHud()
    close(P.timer)
    P.timer = nil
  end

  local K = rawget(G, "KRONOS")
  if type(K) == "table" and type(K.onRequire) == "function" then
    pcall(K.onRequire, function() if P.alive then pcall(startTimer) end end)
  end
  pcall(startTimer)
  local count = 0
  for _ in ipairs(P.rows) do count = count + 1 end
  log("loaded v" .. P.version .. ": " .. tostring(count) .. " settings rows in " .. tostring(#P.sections) .. " sections (BLACKWING_PARITY2.sections)")
end
