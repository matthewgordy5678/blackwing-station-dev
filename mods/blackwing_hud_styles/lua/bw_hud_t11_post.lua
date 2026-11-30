-- Blackwing HUD style "t11" (our BO3 mod's "Black Ops 7" tactical style), ported from
-- Kronos HUD theme "BLACK OPS 7 (BLACKWING)": pick it in the game's HUD option. Self-contained, no new globals.
-- (round header top right, operator/status plate bottom left, loadout/ammo plate bottom right).
-- Draws only while dvar bw_hud_style == "t11" in a Zombies match. No globals are created.
do
  -- ---------------------------------------------------------------- theme plumbing (hud2, same in every style file)
  -- Pictures load late in Kronos: pic() remembers each element's picture, retries the ones that were not
  -- ready on the next ticks, and re-applies all of them 1.5 s, 5 s and 15 s after build. Failed lookups are
  -- never cached. startLoop() runs the 100 ms update; a newer build of this theme stops the old loop and a
  -- detached HUD only polls once a second.
  local PICS, PICS_LATE, MATCACHE, BUILD_GEN = {}, {}, {}, {}
  local function freshMat(name)
    local reg = rawget(_G, "RegisterMaterial")
    if type(reg) ~= "function" then return nil end
    local cl = rawget(_G, "CLUA")
    local toAsset = rawget(_G, "xhashasset") or (type(cl) == "table" and cl.PushXHashAsset)
    local ok, m = pcall(function()
      if type(toAsset) == "function" then return reg(toAsset(name)) end
      return reg(name)
    end)
    if ok and m then return m end
    return nil
  end
  local function lazyMat(name)
    if type(name) ~= "string" then return nil end
    local m = MATCACHE[name]
    if m then return m end
    m = freshMat(name)
    if m then MATCACHE[name] = m end
    return m
  end
  local function pic(e, name)
    if e == nil or type(name) ~= "string" then return nil end
    PICS[e] = name
    local m = lazyMat(name)
    if m and pcall(function() e:setImage(m, 0) end) then
      PICS_LATE[e] = nil
      return m
    end
    PICS_LATE[e] = true
    return nil
  end
  local function repic(all)
    if all then MATCACHE = {} end
    local list = {}
    for e in pairs(all and PICS or PICS_LATE) do list[#list + 1] = e end
    for _, e in ipairs(list) do
      local n = PICS[e]
      if n then pic(e, n) else PICS_LATE[e] = nil end
    end
  end
  local function newText()
    local L = rawget(_G, "LUI")
    local cls = type(L) == "table" and (rawget(L, "UIStyledText") or L.UIStyledText or L.UIText)
    if type(cls) ~= "table" or type(cls.new) ~= "function" then error("no LUI text widget", 0) end
    return cls.new()
  end
  local function fontSize(n)
    local pt = tonumber(rawget(_G, "_PT")) or 1
    return (tonumber(n) or 0) * pt
  end
  local REPIC_AT = { [1500] = true, [5000] = true, [15000] = true }
  local function startLoop(root, ctrl, step, logf)
    BUILD_GEN[ctrl] = (BUILD_GEN[ctrl] or 0) + 1
    local gen = BUILD_GEN[ctrl]
    local timer = LUI.UIElement.new()
    pcall(function() timer:SetHandleMouse(false) end)
    root:addElement(timer)
    local lastErr, elapsed, seen = nil, 0, false
    local function loop()
      if BUILD_GEN[ctrl] ~= gen then return end
      local okP, par = pcall(function() return root:getParent() end)
      local attached = okP and par ~= nil
      if attached then seen = true end
      local away = seen and not attached
      if not away then
        if type(step) == "function" then
          local ok, e = pcall(step)
          if not ok and tostring(e) ~= lastErr then lastErr = tostring(e); pcall(logf, "update err " .. lastErr) end
        end
        elapsed = elapsed + 100
        if elapsed % 500 == 0 and elapsed <= 30000 and next(PICS_LATE) ~= nil then pcall(repic, false) end
        if REPIC_AT[elapsed] then pcall(repic, true) end
      end
      local okW, anim = pcall(function() return timer:Wait(away and 1000 or 100) end)
      if okW and anim then anim.onComplete = function() pcall(loop) end end
    end
    loop()
  end
  local function freshBuild()
    PICS, PICS_LATE = setmetatable({}, { __mode = "k" }), setmetatable({}, { __mode = "k" })
  end
  -- ---------------------------------------------------------------- end theme plumbing
  local G = _G
  local STYLE = "t11"
  local PREFIX = "bw_hud_t11_"

  local function log(s)
    local K = rawget(G, "KRONOS")
    if type(K) == "table" and type(K.log) == "function" then pcall(K.log, "hud t11: " .. tostring(s)) end
  end

  local CL = rawget(G, "CLUA")
  local hashName = rawget(G, "xhash") or rawget(G, "PushXHash") or (type(CL) == "table" and CL.PushXHash)
  local hashDvar = rawget(G, "xhashdvar") or rawget(G, "PushXHashDvar") or (type(CL) == "table" and CL.PushXHashDvar)
  local hashAsset = rawget(G, "xhashasset") or (type(CL) == "table" and CL.PushXHashAsset)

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
    local f = field(D, "GetDvarString")
    if type(f) == "function" then
      local ok, v = pcall(f, key)
      if ok and v ~= nil and tostring(v) ~= "" then return tostring(v) end
    end
    return def
  end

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

  local function H(k)
    local K = rawget(G, "KRONOS")
    if type(K) == "table" and type(K.H) == "function" then
      local ok, v = pcall(K.H, k)
      if ok then return v end
    end
    return k
  end

  local function C(r, g, b) return math.floor(r * 255 + 0.5) * 65536 + math.floor(g * 255 + 0.5) * 256 + math.floor(b * 255 + 0.5) end
  -- BO3 T11 palette
  local CYAN, GOLD, SLATE = C(0.08, 0.78, 0.94), C(0.98, 0.72, 0.16), C(0.04, 0.06, 0.09)
  local PALE, AMBER, WHITE = C(0.72, 0.86, 0.96), C(0.98, 0.78, 0.28), C(1, 1, 1)
  local RED, SITH = C(1, 0.24, 0.22), C(0.86, 0.08, 0.12)

  local function mat(n) return lazyMat(n) end -- failed lookups are not cached (pictures load late)

  -- BO3 units (1280x720) -> BO7 (1920x1080)
  local S = 1.5
  -- anchor: "tl", "tr", "bl", "br"; offsets in BO3 units from that corner
  local ANCH = { tl = { 0, 1, 0, 1 }, tr = { 1, 0, 0, 1 }, bl = { 0, 1, 1, 0 }, br = { 1, 0, 1, 0 } }
  local function place(e, a, l, r, t, b)
    local q = ANCH[a]
    e:SetAnchorsAndPosition(q[1], q[2], q[3], q[4], l * S, r * S, t * S, b * S)
  end
  local function rect(p, a, l, r, t, b, rgb, alpha, name)
    local e = LUI.UIImage.new()
    place(e, a, l, r, t, b)
    pic(e, PREFIX .. (name or "white"))
    if rgb then e:SetRGB(rgb, 0) end
    e:SetAlpha(alpha or 1, 0)
    p:addElement(e)
    return e
  end

  -- glyph text (images bw_hud_t11_g<byte>.png, height 48, width = advance)
  local ADV = { [32] = 0.25, [33] = 0.25, [38] = 0.5, [39] = 0.1667, [40] = 0.25, [41] = 0.25, [43] = 0.3333, [44] = 0.25,
    [45] = 0.3333, [46] = 0.25, [47] = 0.3333, [48] = 0.4167, [49] = 0.3333, [50] = 0.4167, [51] = 0.4167, [52] = 0.4167,
    [53] = 0.4167, [54] = 0.4167, [55] = 0.4167, [56] = 0.4167, [57] = 0.4167, [58] = 0.25, [65] = 0.4167, [66] = 0.4167,
    [67] = 0.4167, [68] = 0.4167, [69] = 0.4167, [70] = 0.4167, [71] = 0.4167, [72] = 0.4167, [73] = 0.25, [74] = 0.3333,
    [75] = 0.4167, [76] = 0.4167, [77] = 0.5, [78] = 0.4167, [79] = 0.4167, [80] = 0.4167, [81] = 0.4167, [82] = 0.4167,
    [83] = 0.4167, [84] = 0.3333, [85] = 0.4167, [86] = 0.4167, [87] = 0.5833, [88] = 0.4167, [89] = 0.3333, [90] = 0.4167 }
  -- align: 0 left, 1 center, 2 right
  local function textRow(p, a, l, r, t, b, align, rgb, alpha)
    local row = LUI.UIElement.new()
    place(row, a, l, r, t, b)
    p:addElement(row)
    local w, h = (r - l) * S, (b - t) * S
    local glyphs = {}
    local o = { last = nil, col = rgb or WHITE }
    row:SetAlpha(alpha or 1, 0)
    function o.set(str, col)
      str = tostring(str or ""):upper()
      col = col or o.col
      if str == o.last and col == o.col then return end
      o.last, o.col = str, col
      local h = (b - t) * S
      local total = 0
      for i = 1, #str do total = total + (ADV[str:byte(i)] or 0) * h end
      if total > w and total > 0 then
        -- shrink to fit
        h = h * w / total
        total = w
      end
      local x = align == 0 and 0 or align == 1 and (w - total) / 2 or (w - total)
      local y0 = ((b - t) * S - h) / 2
      local n = 0
      for i = 1, #str do
        local c = str:byte(i)
        local adv = ADV[c]
        if adv then
          local gw = adv * h
          if c ~= 32 then
            n = n + 1
            local g = glyphs[n]
            if not g then g = LUI.UIImage.new(); row:addElement(g); glyphs[n] = g end
            pic(g, PREFIX .. "g" .. c)
            g:SetAnchorsAndPosition(0, 1, 0, 1, x, x + gw, y0, y0 + h)
            g:SetRGB(col, 0)
            g:SetAlpha(1, 0)
          end
          x = x + gw
        end
      end
      for i = n + 1, #glyphs do glyphs[i]:SetAlpha(0, 0) end
    end
    function o.alpha(v) row:SetAlpha(v, 0) end
    return o
  end

  local function num(ds, ctrl)
    if ds == nil then return nil end
    local ok, v = pcall(function() return ds:GetValue(ctrl) end)
    if ok then return tonumber(v) end
    return nil
  end
  local function val(ds, ctrl)
    if ds == nil then return nil end
    local ok, v = pcall(function() return ds:GetValue(ctrl) end)
    if ok then return v end
    return nil
  end
  local function grab(fn)
    local ok, v = pcall(fn)
    if ok then return v end
    return nil
  end
  local function commas(n)
    local s = tostring(math.floor(n))
    local out = s:reverse():gsub("(%d%d%d)", "%1,"):reverse()
    if out:sub(1, 1) == "," then out = out:sub(2) end
    return out
  end

  ---------------------------------------------------------------- build
  local function build(root, ctrl)
    local function sources()
    local DS = rawget(G, "DataSources")
    local _DS = rawget(G, "_DataSources")
    local W = grab(function() return DS.alwaysLoaded.player.currentWeapon end)
    return {
      round = grab(function() return _DS[H("08f73707b5922e00")][H("95ee2f82995715a1")][H("6e99a8003d10ccb8")][H("20fb205381cdb07d")] end),
      score = grab(function() return _DS[H("95ee2f82995715a1")][H("75a5fb9b890ad416")][H("bdf0226c0a2dac34")] end),
      wname = grab(function() return _DS[H("08a25107b54a1a2f")][H("4580fab03b7eb9c0")][H("a55a4e6de0bb623a")][H("455f116bf695c8f6")] end),
      leth = grab(function() return _DS[H("08a25107b54a1a2f")][H("4580fab03b7eb9c0")][H("3b7f64c7c967adef")][H("7f544678d77c8bf5")][H("8c7e9f83af1a970f")] end),
      tac = grab(function() return _DS[H("08a25107b54a1a2f")][H("4580fab03b7eb9c0")][H("3b7f64c7c967adef")][H("17cbb4a98618cd49")][H("8c7e9f83af1a970f")] end),
      clip = grab(function() return W.clipAmmoRightDisplay end),
      clipL = grab(function() return W.clipAmmoLeftDisplay end),
      stock = grab(function() return W.stockAmmoCount end),
      fed = grab(function() return W.ammoFeedFromStock end),
      ref = grab(function() return W.name end),
      health = grab(function() return DS.inGame.player.health end),
      maxHealth = grab(function() return DS.inGame.player.maxHealth end),
      plates = grab(function() return DS.inGame.player.healthEquipment.armorPlateCount end),
      gamertag = grab(function() return DS.inGame.player.gamerTag end),
    }
    end
    -- looked up again while missing, so a HUD built before the data exists still fills in
    local src = sources()
    local layer = LUI.UIElement.new()
    layer:SetAnchorsAndPosition(0, 0, 0, 0, 0, 0, 0, 0)
    pcall(function() layer:setHandleMouse(false) end)
    root:addElement(layer)
    local u = {}

    -- 1. top-right round header (BO3: rail 18-21, slate 21-38, gold tick, "BO7 // ZOMBIES")
    local okR, eR = pcall(function()
      rect(layer, "tr", -196, -16, 18, 21, CYAN, 0.92)
      rect(layer, "tr", -196, -16, 21, 38, SLATE, 0.65)
      rect(layer, "tr", -196, -193, 18, 38, GOLD, 0.95)
      textRow(layer, "tr", -188, -22, 23, 36, 2, CYAN, 0.9).set("BO7 // ZOMBIES")
      -- round plate under the header (round number lives here in BO7 style)
      rect(layer, "tr", -196, -16, 40, 84, SLATE, 0.55)
      rect(layer, "tr", -100, -16, 40, 84, SLATE, 0.6, "fade")
      rect(layer, "tr", -196, -193, 40, 84, CYAN, 0.85)
      rect(layer, "tr", -196, -16, 84, 86, GOLD, 0.65)
      textRow(layer, "tr", -188, -110, 46, 58, 0, PALE, 0.8).set("ROUND")
      u.round = textRow(layer, "tr", -150, -22, 42, 84, 2, WHITE, 1)
    end)
    if not okR then log("round err " .. tostring(eR)) end

    -- 2. bottom-left operator / status plate (points, health, armor, teammates)
    local okS, eS = pcall(function()
      rect(layer, "bl", 20, 290, -138, -135, CYAN, 0.9)
      rect(layer, "bl", 20, 24, -138, -28, CYAN, 0.85)
      rect(layer, "bl", 20, 290, -30, -28, GOLD, 0.65)
      rect(layer, "bl", 24, 290, -135, -30, SLATE, 0.45)
      textRow(layer, "bl", 30, 280, -152, -140, 0, PALE, 0.78).set("OPERATOR // STATUS")
      u.name = textRow(layer, "bl", 32, 280, -130, -116, 0, PALE, 0.9)
      textRow(layer, "bl", 32, 90, -110, -98, 0, AMBER, 0.85).set("POINTS")
      u.score = textRow(layer, "bl", 32, 280, -98, -66, 0, GOLD, 1)
      -- health bar
      rect(layer, "bl", 32, 232, -58, -52, SLATE, 0.8)
      u.hp = rect(layer, "bl", 32, 232, -58, -52, CYAN, 0.95)
      u.hpText = textRow(layer, "bl", 238, 282, -62, -48, 0, WHITE, 0.9)
      -- armor plates (3 gold pips)
      u.pips = {}
      for i = 1, 3 do
        local l = 32 + (i - 1) * 34
        u.pips[i] = rect(layer, "bl", l, l + 30, -46, -40, GOLD, 0.15)
      end
      -- teammates above the plate
      u.team = {}
      for i = 1, 3 do
        local t = -160 - i * 18
        local row = {}
        row.bar = rect(layer, "bl", 20, 23, t, t + 15, CYAN, 0)
        row.bg = rect(layer, "bl", 23, 200, t, t + 15, SLATE, 0)
        row.text = textRow(layer, "bl", 28, 196, t + 2, t + 13, 0, PALE, 0)
        u.team[i] = row
      end
    end)
    if not okS then log("score err " .. tostring(eS)) end

    -- 3. bottom-right loadout / ammo plate
    local okA, eA = pcall(function()
      rect(layer, "br", -310, -20, -138, -135, GOLD, 0.9)
      rect(layer, "br", -24, -20, -138, -28, CYAN, 0.85)
      rect(layer, "br", -310, -20, -30, -28, CYAN, 0.65)
      rect(layer, "br", -310, -24, -135, -30, SLATE, 0.45)
      textRow(layer, "br", -304, -28, -152, -140, 2, AMBER, 0.82).set("LOADOUT // AMMO")
      u.wname = textRow(layer, "br", -300, -32, -130, -114, 2, WHITE, 0.95)
      rect(layer, "br", -300, -32, -110, -109, CYAN, 0.35)
      u.clip = textRow(layer, "br", -300, -120, -104, -50, 2, WHITE, 1)
      u.slash = textRow(layer, "br", -118, -100, -92, -60, 1, CYAN, 0.9)
      u.slash.set("/")
      u.stock = textRow(layer, "br", -98, -32, -88, -62, 0, PALE, 1)
      textRow(layer, "br", -300, -250, -46, -34, 0, PALE, 0.75).set("LETHAL")
      u.leth = textRow(layer, "br", -246, -220, -48, -32, 0, GOLD, 1)
      textRow(layer, "br", -210, -160, -46, -34, 0, PALE, 0.75).set("TAC")
      u.tac = textRow(layer, "br", -180, -150, -48, -32, 0, GOLD, 1)
    end)
    if not okA then log("ammo err " .. tostring(eA)) end

    local NONE = grab(function() return rawget(G, "WEAPON").none end)
    function u.update()
      if not (src.round and src.score and src.clip) then src = sources() end
      if NONE == nil then NONE = grab(function() return rawget(G, "WEAPON").none end) end
      local r = num(src.round, ctrl)
      if u.round then u.round.set(r and r > 0 and tostring(math.floor(r)) or "", SITH) end
      local s = val(src.score, ctrl)
      if u.score and s ~= nil then
        local n = tonumber((tostring(s):gsub(",", "")))
        u.score.set(n and commas(n) or tostring(s))
      end
      if u.name then
        local g = val(src.gamertag, ctrl)
        u.name.set(g and tostring(g) or "")
      end
      local h, mh = num(src.health, ctrl), num(src.maxHealth, ctrl)
      if u.hp and h then
        if not mh or mh <= 0 then mh = 100 end
        local f = math.max(0, math.min(1, h / mh))
        if f ~= u.hpShown then
          u.hpShown = f
          place(u.hp, "bl", 32, 32 + math.max(200 * f, 0.01), -58, -52)
          u.hp:SetRGB(f <= 0.35 and RED or CYAN, 0)
        end
        u.hpText.set(tostring(math.ceil(h)))
      end
      local pl = num(src.plates, ctrl) or 0
      if u.pips then for i = 1, 3 do u.pips[i]:SetAlpha(i <= pl and 1 or 0.15, 0) end end
      if u.team then
        local fn = rawget(G, "__kronosTeam")
        local others = {}
        if type(fn) == "function" then
          local ok, t = pcall(fn)
          if ok and type(t) == "table" then others = t end
        end
        for i, row in ipairs(u.team) do
          local o = others[i]
          local on = o ~= nil
          row.bar:SetAlpha(on and 0.9 or 0, 0)
          row.bg:SetAlpha(on and 0.5 or 0, 0)
          row.text.alpha(on and 1 or 0)
          if on then
            local sc = tonumber((tostring(o.score or 0):gsub(",", ""))) or 0
            row.text.set(tostring(o.name or ""):sub(1, 14) .. "  " .. commas(sc))
          end
        end
      end
      if u.clip then
        local ref = val(src.ref, ctrl)
        local none = ref == nil or (NONE ~= nil and ref == NONE)
        local c, cl, st = num(src.clip, ctrl), num(src.clipL, ctrl), num(src.stock, ctrl)
        if not none and c and c >= 0 then
          if val(src.fed, ctrl) then c, st = c + (cl or 0) + (st or 0), nil; cl = 0 end
          local cs = tostring(math.floor(c))
          if cl and cl > 0 then cs = tostring(math.floor(cl)) .. " " .. cs end
          u.clip.set(cs, c == 0 and RED or WHITE)
          u.stock.set(st and tostring(math.max(0, math.floor(st))) or "", (st or 1) == 0 and RED or PALE)
          u.clip.alpha(1); u.stock.alpha(1); u.slash.alpha(st and 0.9 or 0)
        else
          u.clip.alpha(0); u.stock.alpha(0); u.slash.alpha(0)
        end
        local wn = val(src.wname, ctrl)
        u.wname.set(wn and not none and tostring(wn) or "")
        local le, ta = num(src.leth, ctrl), num(src.tac, ctrl)
        u.leth.set(le and tostring(math.floor(le)) or "-", (le or 0) == 0 and RED or GOLD)
        u.tac.set(ta and tostring(math.floor(ta)) or "-", (ta or 0) == 0 and RED or GOLD)
      end
    end
    u.layer = layer
    return u
  end

  -- Kronos HUD theme: picked in the game's HUD option. Kronos swaps BO7's HUD for the element build returns
  -- and closes it when another theme is picked; the update timer is a child of it, so it stops with it.
  local function themeBuild(ctrl, id)
    ctrl = tonumber(ctrl) or 0
    freshBuild()
    local root = LUI.UIElement.new()
    root:SetAnchorsAndPosition(0, 0, 0, 0, 0, 0, 0, 0)
    root.id = id
    pcall(function() root:SetHandleMouse(false) end)
    local step
    local u = build(root, ctrl)
    step = u.update
    startLoop(root, ctrl, step, log)
    log("theme built")
    -- 11-29 QoL: zombies-left counter in this theme's look (mods/blackwing_menu/lua/blackwing_qol_post.lua)
    pcall(function() local Q = rawget(_G, "BLACKWING_QOL"); if type(Q) == "table" and type(Q.themeBuilt) == "function" then Q.themeBuilt("t11", root, ctrl) end end)
    return root
  end

  local okT, eT = pcall(function()
    KRONOS.hud.registerTheme({
      id = 990806,
      refHex = "be4ad67d8ef09d35",
      name = "BLACK OPS 7 (BLACKWING)",
      desc = "Black Ops 7 style zombies HUD with clean white glyph text.",
      preview = "bw_hud_t11_preview",
      gumColor = 15921906,
      gumGlow = "uie_t7_core_hud_mapwidget_panelglow",
      build = function(ctrl, id)
        local ok, r = pcall(themeBuild, ctrl, id)
        if not ok then log("build err " .. tostring(r)); error(r, 0) end
        return r
      end,
    })
  end)
  if okT then log("theme registered") else log("theme register err " .. tostring(eT)) end
end
