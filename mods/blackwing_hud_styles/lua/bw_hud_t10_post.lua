-- Blackwing HUD style "t10" (Black Ops 6 look), ported from our BO3 T10Hud_zm_factory.
-- Kronos HUD theme "BLACK OPS 6": pick it in the game's HUD option. Self-contained, no new globals.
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
  local STYLE = "t10"
  local PREFIX = "bw_hud_t10_"

  local function log(s)
    local K = rawget(G, "KRONOS")
    if type(K) == "table" and type(K.log) == "function" then pcall(K.log, "hud t10: " .. tostring(s)) end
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
    local f = field(D, "GetDvarString") or field(D, "0x254084d7ca2317bb")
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
    if type(K) == "table" and type(K.H) == "function" then return K.H(k) end
    return k
  end

  local function C(r, g, b) return math.floor(r * 255 + 0.5) * 65536 + math.floor(g * 255 + 0.5) * 256 + math.floor(b * 255 + 0.5) end
  local WHITE, GOLD, GREY, RED, ROUND_RED = C(1, 1, 1), C(0.9, 0.8, 0.2), C(0.8, 0.8, 0.8), C(1, 0.2, 0.2), C(0.72, 0.05, 0.04)
  local ARMOR_BLUE, LOSS = C(0, 0.47, 1), C(0.74, 0.31, 0.16)

  local function mat(n) return lazyMat(n) end -- failed lookups are not cached (pictures load late)

  -- anchor: "tl", "tr", "bl", "br"; offsets in 1920x1080 units from that corner
  local ANCH = { tl = { 0, 1, 0, 1 }, tr = { 1, 0, 0, 1 }, bl = { 0, 1, 1, 0 }, br = { 1, 0, 1, 0 } }
  local function place(e, a, l, r, t, b)
    local q = ANCH[a]
    e:SetAnchorsAndPosition(q[1], q[2], q[3], q[4], l, r, t, b)
  end
  local function img(p, name, a, l, r, t, b, rgb, alpha)
    local e = LUI.UIImage.new()
    place(e, a, l, r, t, b)
    pic(e, PREFIX .. name)
    if rgb then e:SetRGB(rgb, 0) end
    e:SetAlpha(alpha or 1, 0)
    p:addElement(e)
    return e
  end
  local function text(p, a, l, r, t, b, size, align, rgb)
    local e = newText()
    place(e, a, l, r, t, b)
    local font = field(rawget(G, "FONT_HANDLE"), "PrimaryBold")
    if font then pcall(function() e:SetFont(font) end) end
    pcall(function() e:SetFontSize(fontSize(size)) end)
    pcall(function()
      local A = LUI.Alignment
      e:SetAlignment(align == "left" and A.Left or align == "right" and A.Right or A.Center)
    end)
    e:SetRGB(rgb or WHITE, 0)
    pcall(function() e:setText("") end)
    p:addElement(e)
    return e
  end
  -- BO6 text has a soft dark drop shadow; draw a shadow copy behind the face.
  local function shadowText(p, a, l, r, t, b, size, align, rgb)
    local sh = text(p, a, l + 2, r + 2, t + 2, b + 2, size, align, C(0.08, 0.08, 0.08))
    sh:SetAlpha(0.8, 0)
    local face = text(p, a, l, r, t, b, size, align, rgb)
    local o = { last = nil }
    function o.set(s, col)
      s = tostring(s or "")
      if s ~= o.last then
        o.last = s
        pcall(function() sh:setText(s) end)
        pcall(function() face:setText(s) end)
      end
      if col and col ~= o.col then o.col = col; face:SetRGB(col, 0) end
    end
    function o.alpha(v) sh:SetAlpha(v * 0.8, 0); face:SetAlpha(v, 0) end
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
    return {
      round = grab(function() return _DS[H("08f73707b5922e00")][H("95ee2f82995715a1")][H("6e99a8003d10ccb8")][H("20fb205381cdb07d")] end),
      score = grab(function() return _DS[H("95ee2f82995715a1")][H("75a5fb9b890ad416")][H("bdf0226c0a2dac34")] end),
      wname = grab(function() return _DS[H("08a25107b54a1a2f")][H("4580fab03b7eb9c0")][H("a55a4e6de0bb623a")][H("455f116bf695c8f6")] end),
      clip = grab(function() return DS.alwaysLoaded.player.currentWeapon.clipAmmoRightDisplay end),
      clipL = grab(function() return DS.alwaysLoaded.player.currentWeapon.clipAmmoLeftDisplay end),
      stock = grab(function() return DS.alwaysLoaded.player.currentWeapon.stockAmmoCount end),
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

    -- round (top right, as in our BO3 T10RoundContainer): big red BO6 numeral
    local okR, eR = pcall(function()
      u.roundLabel = shadowText(layer, "tr", -300, -30, 24, 54, 24, "right", GREY)
      u.roundLabel.set("ROUND")
      u.round = shadowText(layer, "tr", -300, -30, 50, 170, 110, "right", ROUND_RED)
    end)
    if not okR then log("round err " .. tostring(eR)) end

    -- self score (bottom left, T10SelfScore): portrait disc + ring, name, health bar, armor pips, points
    local okS, eS = pcall(function()
      img(layer, "disc", "bl", 40, 120, -118, -28, C(0.55, 0.06, 0.06), 0.9)
      img(layer, "ring", "bl", 40, 120, -118, -28, C(0.7, 0.35, 0.35), 1)
      u.slot = shadowText(layer, "bl", 40, 120, -96, -50, 34, "center", WHITE)
      u.name = shadowText(layer, "bl", 130, 560, -150, -116, 26, "left", WHITE)
      u.hpText = shadowText(layer, "bl", 130, 330, -112, -88, 22, "left", WHITE)
      u.pips = {}
      for i = 1, 3 do
        local l = 127.5 + (i - 1) * 48.75
        u.pips[i] = img(layer, "pip", "bl", l, l + 47, -86, -67, ARMOR_BLUE, 0.15)
      end
      img(layer, "white", "bl", 128, 327, -67, -61, 0, 0.25)
      u.loss = img(layer, "white", "bl", 128, 327, -67, -61, LOSS, 0.9)
      u.hp = img(layer, "bar", "bl", 128, 327, -67, -61, WHITE, 1)
      img(layer, "points", "bl", 128, 158, -56, -26, nil, 1)
      u.score = shadowText(layer, "bl", 164, 520, -62, -20, 36, "left", GOLD)
    end)
    if not okS then log("score err " .. tostring(eS)) end

    -- ammo (bottom right, T10AmmoContainer/T10AmmoInfo): slant + panel, white clip, grey stock "%03d"
    local okA, eA = pcall(function()
      img(layer, "slant", "br", -477, -226, -94, -38, C(0.3, 0.3, 0.3), 0.85)
      img(layer, "panel", "br", -477, -226, -94, -38, nil, 0.6)
      u.clip = shadowText(layer, "br", -470, -345, -112, -32, 64, "right", WHITE)
      u.stock = shadowText(layer, "br", -340, -232, -86, -44, 36, "left", GREY)
      u.wname = shadowText(layer, "br", -760, -232, -134, -104, 26, "right", WHITE)
    end)
    if not okA then log("ammo err " .. tostring(eA)) end

    local hpShown, lossTimer = nil, 0
    function u.update()
      if not (src.round and src.score and src.clip) then src = sources() end
      local r = num(src.round, ctrl)
      if u.round then u.round.set(r and r > 0 and tostring(math.floor(r)) or "") end
      local s = val(src.score, ctrl)
      if u.score and s ~= nil then
        local n = tonumber((tostring(s):gsub(",", "")))
        u.score.set(n and commas(n) or tostring(s))
      end
      if u.name then
        local g = val(src.gamertag, ctrl)
        u.name.set(g and tostring(g) or "")
        u.slot.set(tostring((ctrl or 0) + 1))
      end
      local h, mh = num(src.health, ctrl), num(src.maxHealth, ctrl)
      if u.hp and h then
        if not mh or mh <= 0 then mh = 100 end
        local f = math.max(0, math.min(1, h / mh))
        local w = 199 * f
        if f ~= hpShown then
          if hpShown and f < hpShown then lossTimer = 6 end
          hpShown = f
          place(u.hp, "bl", 128, 128 + math.max(w, 0.01), -67, -61)
        end
        if lossTimer > 0 then lossTimer = lossTimer - 1
        else place(u.loss, "bl", 128, 128 + math.max(w, 0.01), -67, -61) end
        u.hpText.set(tostring(math.ceil(h)))
      end
      local pl = num(src.plates, ctrl) or 0
      if u.pips then for i = 1, 3 do u.pips[i]:SetAlpha(i <= pl and 1 or 0.15, 0) end end
      if u.clip then
        local c, cl, st = num(src.clip, ctrl), num(src.clipL, ctrl), num(src.stock, ctrl)
        if c and c >= 0 then
          local cs = tostring(math.floor(c))
          if cl and cl > 0 then cs = tostring(math.floor(cl)) .. " " .. cs end
          u.clip.set(cs, c == 0 and RED or WHITE)
          u.stock.set(st and string.format("%03d", math.max(0, math.floor(st))) or "", (st or 0) == 0 and RED or GREY)
          u.clip.alpha(1); u.stock.alpha(1)
        else
          u.clip.alpha(0); u.stock.alpha(0)
        end
        local wn = val(src.wname, ctrl)
        u.wname.set(wn and tostring(wn) or "")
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
    pcall(function() local Q = rawget(_G, "BLACKWING_QOL"); if type(Q) == "table" and type(Q.themeBuilt) == "function" then Q.themeBuilt("t10", root, ctrl) end end)
    return root
  end

  local okT, eT = pcall(function()
    KRONOS.hud.registerTheme({
      id = 990805,
      refHex = "e0a2a05b4446e21c",
      name = "BLACK OPS 6",
      desc = "Black Ops 6 zombies HUD: round ring, points panel and salvage.",
      preview = "bw_hud_t10_preview",
      gumColor = 14715422,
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
