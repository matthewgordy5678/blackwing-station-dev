-- Blackwing Station: Outbreak - BO3 -> BO7 PARITY rows + HUD extras (BO7 Kronos), 11-29, main pc helper BO3->BO7 PARITY.
-- Owner: "I want everything in our menu to work on BO7 from BO3", inside BO7's own pages (no F-key menus).
-- This file adds what the BO3 menu had and BO7 did not, in NEW code only (docs: blackwing_bo7_prototype\docs\bo3_bo7_parity.md):
--  1. BLACKWING_PARITY.rows / .sections = Settings rows in the SAME shape as BLACKWING_MENU.ruleRows / BLACKWING_QOL.rows
--     ({ name, dvar, desc, opts = { { label, value } } }) for blackwing_native_pages_post.lua (the NATIVE PAGES agent adds
--     them to BO7's own Settings tab, one section per entry of .sections). The GSC side is
--     scripts\zm_blackwing_parity_modes.gsc (mutators, round modifiers, FEAST, gum game, host tools) and
--     scripts\zm_blackwing_parity_holocrons.gsc (what a picked Cursed Holocron does, + tier rewards).
--  2. A small HUD block, top right: CLOCK (bw_par_clock), SPEEDRUN TIMER with round splits (bw_par_speedrun) and a
--     MODE TRACKER (bw_par_tracker): FEAST meter, this round's modifier, mutators, holocron tier. Nudge: bw_par_hud_x / _y.
--  3. COMPUTERS AT START (bw_par_comp_start N): once the first round runs, asks for N computer teammates one at a time
--     through the F7 menu's own requestComputers (BLACKWING_MENU.api), so the BOTS logic is not copied.
-- The one-shot host rows (bw_par_doors / bw_par_power) are put back to 0 while in the lobby so they never fire on load.
-- Locals only; the only global is BLACKWING_PARITY (rawset). A reload closes the older copy's timer and HUD.
-- Log lines (cod25\poi_reg.log): "k1 mod: blackwing parity: ...".
do
  local G = _G
  local old = rawget(G, "BLACKWING_PARITY")
  if type(old) == "table" then
    old.alive = false
    if type(old.drop) == "function" then pcall(old.drop) end
  end
  local P = { alive = true, version = "1.0", ms = 0, logged = {} }
  rawset(G, "BLACKWING_PARITY", P)

  local CL = rawget(G, "CLUA")
  local hashName = rawget(G, "xhash") or rawget(G, "PushXHash") or (type(CL) == "table" and CL.PushXHash)
  local hashDvar = rawget(G, "xhashdvar") or rawget(G, "PushXHashDvar") or (type(CL) == "table" and CL.PushXHashDvar)

  local function log(s)
    local K = rawget(G, "KRONOS")
    if type(K) == "table" and type(K.log) == "function" then pcall(K.log, "blackwing parity: " .. tostring(s)) end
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
  local ON_OFF = { { "ON", "1" }, { "OFF", "0" } }
  local MODES = {
    { name = "MUTATORS", dvar = "bw_par_mutators",
      desc = "BO3 mutators the match starts with. CHAOS: something random every 30 s (power-ups, gums, a sprinting or slow horde, points, ammo, socialism, invincibility...). FASTER EVERY KILL: the horde speeds up with kills (10 / 25 / 45), back to normal each round. RANDOM: one of the three every match. Sharpshooter is in PARTY MODES.",
      opts = { { "NONE", "0" }, { "CHAOS", "1" }, { "FASTER EVERY KILL", "2" }, { "CHAOS + FASTER", "3" }, { "RANDOM", "9" } } },
    { name = "CHAOS EVERY", dvar = "bw_par_chaos_s",
      desc = "Seconds between two CHAOS events.",
      opts = { { "30 S", "30" }, { "15 S", "15" }, { "60 S", "60" }, { "120 S", "120" } } },
    { name = "ROUND MODIFIERS", dvar = "bw_par_roundmods",
      desc = "Each round one random modifier, announced at its start and put back at the next: double / triple drops, a free perk, fire sale, insta-kill, triple points, infinite ammo, invincible, max ammo every 30 s (good) or zombie health doubled, sprinters, lose half your points, no points, headshots only, melee does nothing (bad).",
      opts = { { "OFF", "0" }, { "GOOD ONLY", "1" }, { "MIXED", "2" }, { "BAD ONLY", "3" } } },
    { name = "EVENT MODE", dvar = "bw_par_event",
      desc = "FEAST (Thanksgiving), on top of any mode: every kill fills a shared FEAST meter (knife kills 3, every 5th round double); a full meter (75) gives everyone 1500 Essence, full health and a Max Ammo; back up from a down = +500 for you and the reviver; the top killer of each round +1000.",
      opts = { { "OFF", "0" }, { "FEAST (THANKSGIVING)", "1" } } },
    { name = "GUM GAME", dvar = "bw_par_gumgame",
      desc = "Everyone gets one random GobbleGum free at the start of every round, into an empty gum slot (full slots skip that round).",
      opts = OFF_ON },
    { name = "HOLOCRON EFFECTS", dvar = "bw_holocron_fx",
      desc = "The Cursed Holocrons you pick (Relics page / CURSED HOLOCRONS) really change the match, and their tier rewards pay: points x1.5 up to x4.5, Max Ammo every round (tier 4), a free perk (tier 7), insta-kill openings (tier 26). OFF: holocrons are picked but do nothing.",
      opts = ON_OFF },
  }
  local HUD = {
    { name = "CLOCK", dvar = "bw_par_clock",
      desc = "The time of day, top right.",
      opts = OFF_ON },
    { name = "SPEEDRUN TIMER", dvar = "bw_par_speedrun",
      desc = "The match time, top right, with the round you are on and how long the last round took.",
      opts = OFF_ON },
    { name = "MODE TRACKER", dvar = "bw_par_tracker",
      desc = "Top right while it matters: the FEAST meter, this round's ROUND MODIFIER, the MUTATORS running and your HOLOCRON tier and points multiplier.",
      opts = ON_OFF },
  }
  local HOST = {
    { name = "COMPUTERS AT START", dvar = "bw_par_comp_start",
      desc = "How many computer teammates join by themselves when the first round starts (Forge Tools on). The COMPUTER TEAMMATES rows still add or remove them in the match.",
      opts = { { "0", "0" }, { "1", "1" }, { "2", "2" }, { "3", "3" }, { "4", "4" }, { "6", "6" }, { "8", "8" } } },
    { name = "OPEN ALL DOORS (IN MATCH)", dvar = "bw_par_doors",
      desc = "Opens every buyable door of the map at once (BO3 TESTER: OPEN ALL DOORS).",
      opts = { { "READY", "0" }, { "OPEN NOW", "1" } } },
    { name = "POWER ON (IN MATCH)", dvar = "bw_par_power",
      desc = "Turns the map's power on at once (BO3 TESTER: POWER ON).",
      opts = { { "READY", "0" }, { "TURN ON NOW", "1" } } },
    { name = "POWER-UP EVERY ROUND", dvar = "bw_par_pu_round",
      desc = "This power-up drops at the host's feet at the start of every round (BO3 TESTER: POWER-UP ON ME).",
      opts = { { "NONE", "0" }, { "MAX AMMO", "1" }, { "FULL ARMOR", "2" }, { "FULL POWER", "3" }, { "FREE PERK", "4" },
        { "INSTA-KILL", "5" }, { "DOUBLE POINTS", "6" }, { "NUKE", "7" }, { "FIRE SALE", "8" }, { "BONUS POINTS", "9" }, { "CARPENTER", "10" } } },
    { name = "CREDITS", dvar = "bw_par_credits",
      desc = "BO3 menu: lobby lists after Scobalula's Bo3Mutators; Lua by L3akMod (The D3V Team). BO7: Kronos, Forge Tools and the community packs credited in the BO3 mods. All Blackwing code is our own.",
      opts = { { "BLACKWING STATION TEAM", "0" } } },
  }
  P.sections = {
    { id = "bw_par_modes", name = "BLACKWING STATION: MUTATORS, EVENTS & HOLOCRONS", rows = MODES },
    { id = "bw_par_hud", name = "BLACKWING STATION: HUD EXTRAS", rows = HUD },
    { id = "bw_par_host", name = "BLACKWING STATION: HOST TOOLS", rows = HOST },
  }
  P.rows = {}
  for _, sec in ipairs(P.sections) do
    for _, r in ipairs(sec.rows) do P.rows[#P.rows + 1] = r end
  end

  -- ---------------------------------------------------------------- 2. HUD block (top right)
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
  local WHITE, BLACK, GOLD = C(1, 1, 1), 0, C(1, 0.84, 0.32)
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

  local LINES = 4
  local function dropHud()
    if P.hud then close(P.hud.el) end
    P.hud = nil
  end
  local function buildHud(scr)
    local el = newElem("UIElement")
    passive(el)
    pcall(function() el:setPriority(898) end)
    local x, y = num("bw_par_hud_x", 0), num("bw_par_hud_y", 0)
    box(el, 1430 + x, 1890 + x, 150 + y, 150 + y + LINES * 26)
    scr:addElement(el)
    local h = { el = el, root = scr, lines = {} }
    for i = 1, LINES do
      h.lines[i] = label(el, 18, i == 1 and WHITE or GOLD, 0, 460, (i - 1) * 26, (i - 1) * 26 + 24)
    end
    return h
  end

  -- real time: Engine.GetMilliseconds when there is one, else our own 100 ms ticks (the UI Wait timer is real time)
  local function nowMs()
    local f = field(rawget(G, "Engine"), "GetMilliseconds")
    if type(f) == "function" then
      local ok, v = pcall(f)
      if ok and type(v) == "number" then return v end
    end
    return P.ms
  end
  local function fmt(ms)
    if ms < 0 then ms = 0 end
    local s = math.floor(ms / 1000)
    local h, m, sec = math.floor(s / 3600), math.floor((s % 3600) / 60), s % 60
    local tenth = math.floor((ms % 1000) / 100)
    if h > 0 then return string.format("%d:%02d:%02d", h, m, sec) end
    return string.format("%02d:%02d.%d", m, sec, tenth)
  end
  local function clockText()
    local osT = rawget(G, "os")
    if type(osT) == "table" and type(osT.date) == "function" then
      local ok, s = pcall(osT.date, "%H:%M")
      if ok and type(s) == "string" and s ~= "" then return s end
    end
    return nil
  end

  -- speedrun state: match start time, the round we saw last and when it began, the last round's length
  local function runReset()
    P.run = { start = nowMs(), round = nil, roundAt = nil, last = nil }
  end

  local function hudLines()
    local out = {}
    local top = {}
    if getDvar("bw_par_clock", "0") == "1" then
      local c = clockText()
      if c then top[#top + 1] = c else once("clock", "clock: no os.date in this Lua; CLOCK row shows nothing") end
    end
    if getDvar("bw_par_speedrun", "0") == "1" and P.run then
      local r = P.run
      local s = "RUN " .. fmt(nowMs() - r.start)
      if r.round then s = s .. "  R" .. tostring(r.round) end
      if r.last then s = s .. "  (LAST " .. fmt(r.last) .. ")" end
      top[#top + 1] = s
    end
    if #top > 0 then out[#out + 1] = table.concat(top, "   ") end
    if getDvar("bw_par_tracker", "1") ~= "0" then
      local feast = getDvar("bw_par_feast", "")
      if feast ~= "" then out[#out + 1] = "FEAST " .. feast end
      local mod = getDvar("bw_par_mod", "")
      if mod ~= "" then out[#out + 1] = "ROUND: " .. mod end
      local mut = getDvar("bw_par_mut", "")
      if mut ~= "" then out[#out + 1] = mut end
      local holo = getDvar("bw_ph_status", "")
      local n, pts, tier, mult = string.match(holo, "^(%d+) holocrons (%d+) pts tier (%d+) x([%d%.]+)")
      if n and tonumber(n) and tonumber(n) > 0 then
        out[#out + 1] = "HOLOCRONS " .. n .. "  TIER " .. tier .. "  POINTS x" .. mult
      end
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
        log("hud: built (top right)")
      else
        once("hudErr", "hud: build err " .. tostring(h))
        return
      end
    end
    for i = 1, LINES do P.hud.lines[i].set(lines[i] or "") end
  end

  -- ---------------------------------------------------------------- 3. computers at start
  local function compTick()
    local want = math.floor(num("bw_par_comp_start", 0))
    if want < 1 then P.comp = nil; return end
    local round = tonumber(getDvar("bw_current_round", "0")) or 0
    if round < 1 then return end
    if not P.comp then P.comp = { asked = 0, next = P.ms + 3000, want = want } end
    local c = P.comp
    if c.done or P.ms < c.next then return end
    local have = tonumber(getDvar("bw_comp_count", "0")) or 0
    if have >= c.want or c.asked >= c.want * 3 then
      c.done = true
      log("computers at start: " .. tostring(have) .. " of " .. tostring(c.want) .. " after " .. tostring(c.asked) .. " requests")
      return
    end
    local m = rawget(G, "BLACKWING_MENU")
    local api = type(m) == "table" and m.api or nil
    if type(api) ~= "table" or type(api.requestComputers) ~= "function" then
      once("noapi", "computers at start: BLACKWING_MENU.api.requestComputers missing (blackwing_menu_post.lua not loaded?)")
      c.done = true
      return
    end
    c.asked = c.asked + 1
    c.next = P.ms + 2500
    local ok, err = pcall(api.requestComputers, 1)
    if not ok then log("computers at start: request err " .. tostring(err)) end
  end

  -- ---------------------------------------------------------------- the 100 ms loop
  local wasIn = false
  local function tick()
    P.ms = P.ms + 100
    local inM = inMatch() and isZombies()
    if not inM then
      if wasIn then log("left the match") end
      wasIn = false
      if P.hud then dropHud() end
      P.comp = nil
      P.run = nil
      -- the one-shot host rows must not fire as the next match loads
      if getDvar("bw_par_doors", "0") ~= "0" then setDvar("bw_par_doors", "0") end
      if getDvar("bw_par_power", "0") ~= "0" then setDvar("bw_par_power", "0") end
      return
    end
    if not wasIn then
      wasIn = true
      runReset()
      log("match: mutators=" .. getDvar("bw_par_mutators", "0") .. " roundmods=" .. getDvar("bw_par_roundmods", "0") ..
        " event=" .. getDvar("bw_par_event", "0") .. " gumgame=" .. getDvar("bw_par_gumgame", "0") ..
        " holocron_fx=" .. getDvar("bw_holocron_fx", "1") .. " comp_start=" .. getDvar("bw_par_comp_start", "0") ..
        " | gsc modes=" .. getDvar("bw_pm_gsc", "-") .. " holocrons=" .. getDvar("bw_ph_gsc", "-"))
    end
    -- round splits (zm_blackwing_menu.gsc writes bw_current_round)
    local r = tonumber(getDvar("bw_current_round", ""))
    if r and P.run and r ~= P.run.round then
      local t = nowMs()
      if P.run.round and P.run.roundAt then P.run.last = t - P.run.roundAt end
      P.run.round, P.run.roundAt = r, t
    end
    pcall(compTick)
    local scr = getScreen()
    if scr then pcall(refreshHud, scr) end
    -- GSC debug lines once each
    local d1, d2 = getDvar("bw_pm_dbg", ""), getDvar("bw_ph_dbg", "")
    if d1 ~= "" then once("pmdbg", "gsc modes: " .. d1) end
    if d2 ~= "" then once("phdbg", "gsc holocrons: " .. d2) end
    local st = getDvar("bw_ph_status", "")
    if st ~= "" then once("phst", "holocrons: " .. st) end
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
    close(P.timer); P.timer = nil
    dropHud()
  end

  local K = rawget(G, "KRONOS")
  if type(K) == "table" and type(K.onRequire) == "function" then
    pcall(K.onRequire, function() if P.alive then pcall(startTimer) end end)
  end
  pcall(startTimer)
  log("loaded v" .. P.version .. ": " .. #P.rows .. " settings rows in " .. #P.sections .. " sections (BLACKWING_PARITY.sections), HUD extras, computers at start")
end
