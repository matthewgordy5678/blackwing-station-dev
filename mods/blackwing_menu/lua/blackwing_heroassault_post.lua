-- Blackwing Station: Outbreak - HERO ASSAULT rows + kits + HUD line (BO7 Kronos), 11-29, main pc helper HERO ASSAULT.
-- The game side is scripts\zm_blackwing_heroassault.gsc (dvar bw_hero_assault 0/1, BO3 MODES row 63). This file:
--  1. BLACKWING_HEROASSAULT.rows = Settings rows ({ name, dvar, desc, opts = { { label, value } } }); the Settings page
--     (blackwing_native_pages_post.lua) already reads BLACKWING_HEROASSAULT and shows "BLACKWING STATION: HERO ASSAULT".
--  2. Every second: the KIT of the picked hero (bw_hero -> BLACKWING_ALL_HEROES) -> dvar bw_ha_kit 1..6
--     (1 JEDI, 2 SITH, 3 TROOPER, 4 DROID, 5 GUNNER, 6 CALL OF DUTY), bw_ha_kit_name; the computer teammates' kits from
--     their HUD cards (bw_comp_hud "slot,hero,...;") -> bw_ha_ckit_<slot>; and for an Operators grid pick of computer
--     1-5 (bw_comp_pick_<N>, blackwing_operators_grid_post.lua) the hero's group / kit / body -> bw_comp_pick_grp_<N>,
--     bw_comp_pick_kit_<N>, bw_comp_pick_body_<N> (read by zm_blackwing_computers.gsc when the computer joins).
--  3. In a match with Hero Assault on: a small line bottom centre from the GSC's bw_ha_hud (kit, ultimate %, power
--     cooldowns, villains). bw_ha_hud_show 0 hides it.
-- Locals only; the only global is BLACKWING_HEROASSAULT (rawset). A reload closes the older copy's timer and HUD.
-- Log lines (cod25\poi_reg.log): "k1 mod: blackwing hero assault: ...".
do
  local G = _G
  local old = rawget(G, "BLACKWING_HEROASSAULT")
  if type(old) == "table" then
    old.alive = false
    if type(old.drop) == "function" then pcall(old.drop) end
  end
  local P = { alive = true, version = "1.0", logged = {}, ckit = {} }
  rawset(G, "BLACKWING_HEROASSAULT", P)

  local CL = rawget(G, "CLUA")
  local hashName = rawget(G, "xhash") or rawget(G, "PushXHash") or (type(CL) == "table" and CL.PushXHash)
  local hashDvar = rawget(G, "xhashdvar") or rawget(G, "PushXHashDvar") or (type(CL) == "table" and CL.PushXHashDvar)

  local function log(s)
    local K = rawget(G, "KRONOS")
    if type(K) == "table" and type(K.log) == "function" then pcall(K.log, "blackwing hero assault: " .. tostring(s)) end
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
    if getDvar(name, "") ~= s then
      local exec = field(rawget(G, "Engine"), "ExecNow") or field(rawget(G, "Engine"), "0xeb81a5136c5503e4")
      if type(exec) == "function" then pcall(exec, "set " .. name .. " \"" .. s .. "\"", 0) end
    end
  end
  -- only when it differs (no dvar spam every second)
  local function putDvar(name, val)
    local s = tostring(val)
    if getDvar(name, "") ~= s then setDvar(name, s) end
  end
  local function inMatch()
    local f = field(rawget(G, "Engine"), "InFrontend")
    if type(f) ~= "function" then return false end
    local ok, v = pcall(f)
    return ok and v == false
  end

  -- ---------------------------------------------------------------- 1. Settings rows
  local OFF_ON = { { "OFF", "0" }, { "ON", "1" } }
  P.rows = {
    { name = "HERO ASSAULT", dvar = "bw_hero_assault",
      desc = "BO3 HERO ASSAULT (Battlefront II 2005): you are your hero, with three powers by its kind. Aim + Use = power 1, knife = power 2, and an ULTIMATE charged by kills (hold Aim + Use when the bar is full). JEDI: Force Push / Saber Strike / Force Repulse. SITH: Force Lightning / Saber Strike / Force Storm. TROOPER: Barrage / Ammo Pack / Orbital Strike. DROID: Ion Pulse / Self Repair / Overcharge. GUNNER: Thermal Detonator / Rally / Supply Drop. CALL OF DUTY: Frag Out / Combat Stim / Airstrike. From round 2 a villain rises each round (two every 5th round). Not on the Harvest Feast map.",
      opts = OFF_ON },
    { name = "VILLAINS FROM ROUND", dvar = "bw_ha_villain_from",
      desc = "The first round a Battlefront villain (Boba Fett, Grievous, Maul, Kylo, Vader, the Emperor, ...) rises among the horde. Its fall pays everyone, drops a Max Ammo and fills the killer's ultimate.",
      opts = { { "ROUND 2", "2" }, { "ROUND 3", "3" }, { "ROUND 5", "5" }, { "ROUND 10", "10" }, { "NEVER", "999" } } },
    { name = "VILLAIN HEALTH", dvar = "bw_ha_villain_hp",
      desc = "A villain's base health; it grows 35 percent for each player past the first and 8 percent a round.",
      opts = { { "4000", "4000" }, { "2000", "2000" }, { "8000", "8000" }, { "16000", "16000" } } },
    { name = "VILLAIN REWARD", dvar = "bw_ha_villain_pts",
      desc = "Essence everyone standing gets when a villain falls.",
      opts = { { "1000", "1000" }, { "500", "500" }, { "2000", "2000" }, { "NONE", "0" } } },
    { name = "ULTIMATE CHARGE", dvar = "bw_ha_ult_kill",
      desc = "How much of the ultimate bar one kill fills (100 = full).",
      opts = { { "3 A KILL", "3" }, { "2 A KILL", "2" }, { "5 A KILL", "5" }, { "10 A KILL", "10" } } },
    { name = "HERO ASSAULT HUD", dvar = "bw_ha_hud_show",
      desc = "The line bottom centre: your kit, the ultimate bar, the power cooldowns and the villains alive.",
      opts = { { "ON", "1" }, { "OFF", "0" } } },
    { name = "COMPUTER HERO BODIES (TEST)", dvar = "bw_comp_pick_body",
      desc = "A computer you picked a hero for on the Operators page also wears that hero's BO7 look-alike body. Untested in BO7 (a body on a Forge friendly), so OFF by default.",
      opts = OFF_ON },
  }

  -- ---------------------------------------------------------------- 2. kits
  local KIT_NAMES = { "JEDI", "SITH", "TROOPER", "DROID", "GUNNER", "CALL OF DUTY" }
  -- whole words / phrases (matched on the name without its "(GAME)" part) and plain substrings
  local DROID_SUB = { "DROID", "MAGNAGUARD", "GRIEVOUS", "R2-D2", "R5-D4", "C-3PO", "BB-8", "BB-9E", "K-2SO", "IG-", "HK-",
    "M1-4X", "T7-O1", "GNK", "BD-1", "CHOPPER", "2-1B", "AP-5", "L3-37" }
  local DROID_W = { "PROXY", "BX", "SCORPIO" }
  local SITH_W = { "DARTH", "VADER", "PALPATINE", "SIDIOUS", "EMPEROR", "MAUL", "DOOKU", "KYLO", "REN", "VENTRESS", "SAVAGE",
    "INQUISITOR", "SISTER", "BROTHER", "DESANN", "TAVION", "JEREC", "SARISS", "GORC", "BOC", "PIC", "DARK JEDI",
    "DARK APPRENTICE", "REBORN", "ALORA", "KOTHOS", "MARIS", "KREIA", "SCOURGE", "MALGUS", "ARCANN", "VAYLIN",
    "VITIATE", "VALKORION", "TENEBRAE", "ACINA", "XALEK", "BRONTES", "STYRAK", "DREAD MASTER", "SNOKE", "BAYLAN",
    "SHIN", "MARROK", "REVA", "TRILLA", "MALAK", "NIHILUS", "SION", "TRAYA", "UTHAR", "YUTHURA", "JORAK", "LANA",
    "SITH ACOLYTE", "SITH ASSASSIN", "SITH APPRENTICE", "SITH LORD", "SITH WARRIOR", "SITH INQUISITOR",
    "SITH SORCERER", "SABER GUARD", "FORCE ZOMBIE", "ZASH", "THANATON", "ANGRAL", "BARAS", "JADUS", "VOWRAWN",
    "ARKOUS", "HEXID", "RAVAGE", "LORD", "NIGHTSISTER" }
  local JEDI_W = { "JEDI", "LUKE", "OBI-WAN", "MACE", "AHSOKA", "CAL", "KANAN", "EZRA", "ANAKIN", "YODA", "ORGUS",
    "QUI-GON", "KIT FISTO", "PLO KOON", "AAYLA", "LUMINARA", "BARRISS", "KI-ADI-MUNDI", "SHAAK TI", "REY", "KATARN",
    "JADEN", "ROSH", "MARA JADE", "BASTILA", "JOLEE", "JUHANI", "REVAN", "STARKILLER", "KOTA", "KIRA", "SATELE",
    "MASTER", "ZEZ-KAI", "ATRIS", "VISAS", "DISCIPLE", "NOMEN", "ASHARA", "JAESA", "GNOST-DURAL", "CERE",
    "BEN SOLO", "GROGU", "QUINLAN", "DEPA", "EETH", "SAESEE", "AGEN", "STASS", "ADI GALLIA", "HANDMAIDEN", "MIRA",
    "ATTON", "BAO-DUR", "SENYA", "KAVAR", "VANDAR", "ZHAR", "DORAK", "VROOK" }
  local TROOPER_SUB = { "TROOPER" }   -- STORMTROOPER, SNOWTROOPER, SANDTROOPER, SHADOWTROOPER, FLAMETROOPER ...
  local TROOPER_W = { "CLONE", "COMMANDO", "COMMANDER", "CAPTAIN", "SOLDIER", "PILOT", "GUARD",
    "OFFICER", "MARKSMAN", "ENGINEER", "SHARPSHOOTER", "VANGUARD", "DRIVER", "SCOUT", "REX", "CODY", "FIVES", "ECHO",
    "WRECKER", "CROSSHAIR", "PHASMA", "FINN", "IDEN", "MEEKO", "HASK", "ZAY", "BOSS", "FIXER", "SCORCH", "SEV",
    "WOOKIEE WARRIOR", "REBEL", "ADMIRAL", "GENERAL", "MOFF", "AT-AT", "AT-ST", "SERGEANT", "LIEUTENANT", "JORGAN",
    "ELARA" }
  local function norm(name)
    local up = string.upper(tostring(name or ""))
    up = up:gsub("%b()", " ")
    up = up:gsub("[^%w%-]", " ")
    return " " .. up:gsub("%s+", " ") .. " "
  end
  local function anyWord(s, list)
    for _, w in ipairs(list) do
      if s:find(" " .. w .. " ", 1, true) then return true end
    end
    return false
  end
  local function anySub(s, list)
    for _, w in ipairs(list) do
      if s:find(w, 1, true) then return true end
    end
    return false
  end
  local function kitOf(h)
    if type(h) ~= "table" or (tonumber(h.idx) or 0) <= 0 then return 6 end
    if tonumber(h.kit) and KIT_NAMES[tonumber(h.kit)] then return tonumber(h.kit) end -- owner pick (Character Maker: kit=N)
    if (tonumber(h.era) or 0) == 1 then return 6 end
    local s = norm(h.name)
    if anySub(s, DROID_SUB) or anyWord(s, DROID_W) then return 4 end
    if anyWord(s, SITH_W) then return 2 end
    if anyWord(s, JEDI_W) then return 1 end
    if anySub(s, TROOPER_SUB) or anyWord(s, TROOPER_W) then return 3 end
    if anyWord(s, { "SITH", "DARK" }) then return 2 end
    return 5
  end
  P.kitOf = kitOf
  P.kitNames = KIT_NAMES

  local function heroAt(idx)
    local list = rawget(G, "BLACKWING_ALL_HEROES")
    local i = tonumber(idx) or 0
    if type(list) == "table" and i >= 1 then
      local h = list[i + 1]
      if type(h) == "table" and tonumber(h.idx) == i then return h end
      for _, x in ipairs(list) do
        if type(x) == "table" and tonumber(x.idx) == i then return x end
      end
    end
    return nil
  end
  local function bodyFor(h)
    local O = rawget(G, "BLACKWING_OPERATORS")
    if type(O) == "table" and type(O.bodyFor) == "function" then
      local ok, b = pcall(O.bodyFor, h)
      if ok and type(b) == "string" then return b end
    end
    local B = rawget(G, "BLACKWING_HERO_BODIES")
    if type(B) == "table" and type(B[h.idx]) == "string" then return B[h.idx] end
    return ""
  end

  local function publishKits()
    -- the player's hero
    local hi = tonumber(getDvar("bw_hero", "0")) or 0
    local h = heroAt(hi)
    local k = kitOf(h)
    if hi >= 1 and not h then
      once("nohero", "hero " .. tostring(hi) .. " not in BLACKWING_ALL_HEROES yet; kit left to the GSC (bw_hero_grp)")
    else
      putDvar("bw_ha_kit", tostring(k))
      putDvar("bw_ha_kit_name", KIT_NAMES[k])
      once("kit", "kit for hero " .. tostring(hi) .. " " .. tostring(h and h.name or "STOCK") .. " = " .. KIT_NAMES[k])
    end
    -- computer 1-5 picks from the Operators grid
    for n = 1, 5 do
      local pk = tonumber(getDvar("bw_comp_pick_" .. n, "")) or 0
      local ph = pk >= 1 and heroAt(pk) or nil
      if ph then
        local pkit = kitOf(ph)
        putDvar("bw_comp_pick_grp_" .. n, tostring(tonumber(ph.grp) or 0))
        putDvar("bw_comp_pick_kit_" .. n, tostring(pkit))
        putDvar("bw_comp_pick_body_" .. n, bodyFor(ph))
        once("pick" .. n, "computer " .. n .. " pick: hero " .. pk .. " " .. tostring(ph.name) .. " grp " .. tostring(ph.grp)
          .. " kit " .. KIT_NAMES[pkit] .. " body " .. (bodyFor(ph) ~= "" and bodyFor(ph) or "-"))
      elseif getDvar("bw_comp_pick_kit_" .. n, "") ~= "" then
        setDvar("bw_comp_pick_grp_" .. n, "")
        setDvar("bw_comp_pick_kit_" .. n, "")
        setDvar("bw_comp_pick_body_" .. n, "")
        once("pick" .. n, "computer " .. n .. " pick cleared (random hero)")
      end
    end
    -- every computer on the HUD cards: its kit
    local hud = getDvar("bw_comp_hud", "")
    if hud ~= P.lastCompHud then
      P.lastCompHud = hud
      for slot, hero in string.gmatch(hud, "(%d+),(%d+),[^;]*;") do
        local ch = heroAt(hero)
        local ck = tostring(kitOf(ch))
        if not ch then ck = "3" end
        if P.ckit[slot] ~= ck then
          P.ckit[slot] = ck
          putDvar("bw_ha_ckit_" .. slot, ck)
        end
      end
    end
  end

  -- ---------------------------------------------------------------- 3. HUD line (bottom centre)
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
  local WHITE, BLACK, GOLD, RED = C(1, 1, 1), 0, C(1, 0.84, 0.32), C(1, 0.35, 0.3)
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
    pcall(function() e:SetAlignment(1) end)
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
  local function dropHud()
    if P.hud then close(P.hud.el) end
    P.hud = nil
  end
  local function buildHud(scr)
    local el = newElem("UIElement")
    passive(el)
    pcall(function() el:setPriority(897) end)
    box(el, 560, 1360, 880, 960)
    scr:addElement(el)
    local h = { el = el, root = scr }
    h.l1 = label(el, 18, GOLD, 0, 800, 0, 24)
    h.l2 = label(el, 16, WHITE, 0, 800, 26, 48)
    h.l3 = label(el, 16, RED, 0, 800, 50, 72)
    return h
  end
  local function bar(pct)
    local n = math.floor((tonumber(pct) or 0) / 10 + 0.0001)
    if n < 0 then n = 0 end
    if n > 10 then n = 10 end
    return "[" .. string.rep("|", n) .. string.rep(".", 10 - n) .. "]"
  end
  local function cd(s) s = tonumber(s) or 0; return s > 0 and (tostring(s) .. " S") or "READY" end
  local function hudLines()
    if getDvar("bw_hero_assault", "0") ~= "1" or getDvar("bw_ha_hud_show", "1") == "0" then return nil end
    local raw = getDvar("bw_ha_hud", "")
    if raw == "" then return nil end
    local kit, ult, c1, c2, p1, p2, un, vil = string.match(raw, "^([^|]*)|([^|]*)|([^|]*)|([^|]*)|([^|]*)|([^|]*)|([^|]*)|(.*)$")
    if not kit then return nil end
    local u = tonumber(ult) or 0
    local l1 = "HERO ASSAULT: " .. kit .. "   ULTIMATE " .. bar(u) .. " " .. tostring(u) .. "%" .. (u >= 100 and "  HOLD AIM + USE" or "")
    local l2 = "AIM + USE " .. p1 .. " " .. cd(c1) .. "     KNIFE " .. p2 .. " " .. cd(c2) .. "     ULT " .. un
    local l3 = (vil and vil ~= "") and ("VILLAIN: " .. vil) or ""
    return l1, l2, l3
  end
  local function refreshHud(scr)
    local l1, l2, l3 = hudLines()
    if not l1 then
      if P.hud then dropHud() end
      return
    end
    if not P.hud or P.hud.root ~= scr or not attached(P.hud.el) then
      dropHud()
      local ok, h = pcall(buildHud, scr)
      if ok and h then
        P.hud = h
        log("hud: built (bottom centre)")
      else
        once("hudErr", "hud: build err " .. tostring(h))
        return
      end
    end
    P.hud.l1.set(l1)
    P.hud.l2.set(l2)
    P.hud.l3.set(l3)
  end

  -- ---------------------------------------------------------------- the loop (250 ms; kits every second)
  local wasIn = false
  local function tick()
    P.n = (P.n or 0) + 1
    if P.n % 4 == 1 then pcall(publishKits) end
    local inM = inMatch()
    if not inM then
      if wasIn then log("left the match") end
      wasIn = false
      if P.hud then dropHud() end
      return
    end
    if not wasIn then
      wasIn = true
      log("match: bw_hero_assault=" .. getDvar("bw_hero_assault", "0") .. " kit=" .. getDvar("bw_ha_kit_name", "-")
        .. " villains_from=" .. getDvar("bw_ha_villain_from", "2") .. " | gsc=" .. getDvar("bw_ha_gsc", "-"))
    end
    local d = getDvar("bw_ha_dbg", "")
    if d ~= "" then once("dbg", "gsc: " .. d) end
    local scr = getScreen()
    if scr then pcall(refreshHud, scr) end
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
        local okw, anim = pcall(function() return t:Wait(250) end)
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
  log("loaded v" .. P.version .. ": " .. #P.rows .. " settings rows (BLACKWING_HEROASSAULT.rows), kits, HUD line")
end
