-- Blackwing HUD style "t4" (World at War), ported from the BO3 mod's T4Hud_zm_factory
-- Kronos HUD theme "WORLD AT WAR": pick it in the game's HUD option. Self-contained, no new globals.
-- Self-contained: own helpers, own images (bw_hud_t4_*), no globals.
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
  local K = rawget(G, "KRONOS")

  local CL = rawget(G, "CLUA")
  local hashName = rawget(G, "xhash") or rawget(G, "PushXHash") or (type(CL) == "table" and CL.PushXHash)
  local hashDvar = rawget(G, "xhashdvar") or rawget(G, "PushXHashDvar") or (type(CL) == "table" and CL.PushXHashDvar)
  local hashAsset = rawget(G, "xhashasset") or (type(CL) == "table" and CL.PushXHashAsset)

  local function log(s)
    if type(K) == "table" and type(K.log) == "function" then pcall(K.log, "hud t4: " .. tostring(s)) end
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

  local function H(x)
    if type(K) == "table" and type(K.H) == "function" then return K.H(x) end
    return x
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

  local function inZombiesMatch()
    local f = field(rawget(G, "Engine"), "InFrontend")
    if type(f) ~= "function" then return false end
    local ok, v = pcall(f)
    if not ok or v ~= false then return false end
    if type(K) == "table" and type(K.gametype) == "function" then
      local okG, gt = pcall(K.gametype)
      if okG and type(gt) == "string" and gt ~= "" then return gt:sub(1, 2) == "zm" end
    end
    return true
  end

  local function getScreen()
    local getRoot = field(LUI, "GetRoot")
    if type(getRoot) == "function" then
      local ok, r = pcall(getRoot)
      if ok and r ~= nil then return r end
    end
    return field(LUI, "primaryRoot")
  end

  local function getMat(name) return lazyMat(name) end -- failed lookups are not cached (pictures load late)

  local function C(r, g, b)
    return math.floor(r * 255 + 0.5) * 65536 + math.floor(g * 255 + 0.5) * 256 + math.floor(b * 255 + 0.5)
  end
  local RED = C(0.41, 0, 0)
  local WHITE = C(1, 1, 1)
  local LOW = C(0.71, 0.21, 0.21)

  local function makeFont()
    local fonts = rawget(G, "FONT_HANDLE")
    return field(fonts, "PrimaryBold") or field(fonts, "TertiaryMedium") or field(fonts, "SecondaryRegular")
  end

  local function img(parent, name, rgb, a, l, r, t, b)
    local e = LUI.UIImage.new()
    e:SetAnchorsAndPosition(0, 1, 0, 1, l, r, t, b)
    if name then pic(e, name) end
    if rgb then e:SetRGB(rgb, 0) end
    e:SetAlpha(a or 1, 0)
    parent:addElement(e)
    return e
  end

  local function label(parent, font, size, rgb, align, l, r, t, b)
    local e = newText()
    e:SetAnchorsAndPosition(0, 1, 0, 1, l, r, t, b)
    if font then pcall(function() e:SetFont(font) end) end
    pcall(function() e:SetFontSize(size) end)
    pcall(function() e:SetAlignment(align) end)
    e:SetRGB(rgb, 0)
    pcall(function() e:setText("") end)
    parent:addElement(e)
    return e
  end

  -- text with WaW-style 1px black drop shadow; returns setter
  local function shadowText(parent, font, size, rgb, align, l, r, t, b)
    local sh = label(parent, font, size, 0, align, l + 1.5, r + 1.5, t + 1.5, b + 1.5)
    local fg = label(parent, font, size, rgb, align, l, r, t, b)
    local last
    return function(str, col)
      str = tostring(str or "")
      if str ~= last then
        last = str
        pcall(function() sh:setText(str) end)
        pcall(function() fg:setText(str) end)
      end
      if col then pcall(function() fg:SetRGB(col, 0) end) end
    end
  end

  local function val(ds, ctrl)
    if ds == nil then return nil end
    local ok, v = pcall(function() return ds:GetValue(ctrl) end)
    if ok then return v end
    return nil
  end
  local function num(ds, ctrl) return tonumber(val(ds, ctrl)) or 0 end

  -- data sources (same paths the bo3_hud kit uses)
  local function roundDs()
    local ok, ds = pcall(function() return _DataSources[H("08f73707b5922e00")][H("95ee2f82995715a1")][H("6e99a8003d10ccb8")][H("20fb205381cdb07d")] end)
    return ok and ds or nil
  end
  local function scoreDs()
    local ok, ds = pcall(function() return _DataSources[H("95ee2f82995715a1")][H("75a5fb9b890ad416")][H("bdf0226c0a2dac34")] end)
    return ok and ds or nil
  end
  local function weaponLabelDs()
    local ok, ds = pcall(function() return _DataSources[H("08a25107b54a1a2f")][H("4580fab03b7eb9c0")][H("a55a4e6de0bb623a")][H("455f116bf695c8f6")] end)
    return ok and ds or nil
  end
  local function offhandCountDs(node)
    local ok, ds = pcall(function() return _DataSources[H("08a25107b54a1a2f")][H("4580fab03b7eb9c0")][H("3b7f64c7c967adef")][H(node)][H("8c7e9f83af1a970f")] end)
    return ok and ds or nil
  end
  local function weaponDs()
    local ok, w = pcall(function() return DataSources.alwaysLoaded.player.currentWeapon end)
    return ok and w or nil
  end


  -- ---------------------------------------------------------------- the WaW HUD
  local MAXPIPS, PIPROW = 60, 30
  local function build(scr, ctrl)
    local font = makeFont()
    local root = LUI.UIElement.new()
    pcall(function() root:SetHandleMouse(false) end)
    pcall(function() root:setPriority(800) end)
    root.id = "bw_hud_t4"
    root:SetAnchorsAndPosition(0, 1, 0, 1, 0, 1920, 0, 1080)
    scr:addElement(root)
    local o = { root = root }

    -- round: chalk tallies 1-10, red number above 10 (bottom left)
    o.chalk1 = img(root, "bw_hud_t4_chalk1", RED, 0, -12, 130, 937, 1079)
    o.chalk2 = img(root, "bw_hud_t4_chalk1", RED, 0, 130, 273, 937, 1079)
    o.roundText = shadowText(root, font, 120, RED, 0, 6, 600, 945, 1075)

    -- points: red score bar with white number (bottom right)
    o.bar = img(root, "bw_hud_t4_scorebar", RED, 1, 1687, 1910, 894, 941)
    o.score = shadowText(root, font, 30, WHITE, 1, 1687, 1910, 899, 937)

    -- weapon name, grenades, ammo pips + stock
    o.wname = shadowText(root, font, 24, WHITE, 2, 1100, 1905, 947, 975)
    o.nade = img(root, "bw_hud_t4_grenade", nil, 0, 1752, 1788, 982, 1018)
    o.nadeCount = shadowText(root, font, 24, WHITE, 0, 1792, 1840, 986, 1014)
    o.tacCount = shadowText(root, font, 24, C(0.8, 0.8, 0.8), 2, 1660, 1745, 986, 1014)
    o.pips = {}
    for i = 1, MAXPIPS do
      local idx = i - 1
      local col = idx % PIPROW
      local row = math.floor(idx / PIPROW)
      local r = 1744 - col * 7
      local b = 1077 - row * 17
      o.pips[i] = img(root, "bw_hud_t4_bullet", WHITE, 0, r - 6, r, b - 14, b)
    end
    o.stock = shadowText(root, font, 34, WHITE, 0, 1752, 1915, 1040, 1078)
    return o
  end

  local function update(o, ctrl)
    -- round
    local n = math.floor(num(roundDs(), ctrl))
    if n ~= o.lastRound then
      o.lastRound = n
      local a1, a2, i1, i2, txt = 0, 0, nil, nil, ""
      if n >= 1 and n <= 5 then
        a1, i1 = 1, n
      elseif n >= 6 and n <= 10 then
        a1, i1, a2, i2 = 1, 5, 1, n - 5
      elseif n > 10 then
        txt = tostring(n)
      end
      if i1 then pic(o.chalk1, "bw_hud_t4_chalk" .. i1) end
      if i2 then pic(o.chalk2, "bw_hud_t4_chalk" .. i2) end
      o.chalk1:SetAlpha(a1, 0)
      o.chalk2:SetAlpha(a2, 0)
      o.roundText(txt, RED)
    end

    -- score
    local sv = val(scoreDs(), ctrl)
    if sv ~= nil then
      local s = tostring(sv)
      o.score(s:match("(%d[%d,]*)%s*$") or s)
    end

    -- weapon + ammo
    local W = weaponDs()
    local ref = W and val(field(W, "name"), ctrl)
    local none = ref == nil or ref == field(rawget(G, "WEAPON"), "none")
    local lbl = val(weaponLabelDs(), ctrl)
    o.wname(none and "" or tostring(lbl or ""))
    local right = W and num(field(W, "clipAmmoRightDisplay"), ctrl) or 0
    local left = W and num(field(W, "clipAmmoLeftDisplay"), ctrl) or 0
    local stock = W and num(field(W, "stockAmmoCount"), ctrl) or 0
    local mx = W and num(field(W, "clipAmmoMax"), ctrl) or 0
    local fed = W and val(field(W, "ammoFeedFromStock"), ctrl)
    local clip = right + math.max(0, left)
    if fed then clip, stock = clip + stock, 0 end
    if mx < clip then mx = clip end
    local showAmmo = not none and (mx > 0 or stock > 0)
    local pipsTotal, pipsFull = 0, 0
    if showAmmo and not fed then
      pipsTotal = math.min(MAXPIPS, mx)
      pipsFull = mx > MAXPIPS and math.floor(clip * MAXPIPS / mx + 0.5) or clip
    end
    local lowClip = mx > 0 and clip <= math.ceil(mx / 4)
    local key = pipsTotal .. ":" .. pipsFull .. ":" .. tostring(lowClip)
    if key ~= o.lastPips then
      o.lastPips = key
      for i, p in ipairs(o.pips) do
        if i <= pipsTotal then
          p:SetAlpha(i <= pipsFull and 1 or 0.22, 0)
          p:SetRGB(lowClip and LOW or WHITE, 0)
        else
          p:SetAlpha(0, 0)
        end
      end
    end
    if showAmmo then
      local stockLow = stock <= math.max(1, mx)
      o.stock(fed and tostring(clip) or tostring(stock), (fed and lowClip or (not fed and stockLow)) and LOW or WHITE)
    else
      o.stock("")
    end

    -- grenades
    local leth = math.floor(num(offhandCountDs("7f544678d77c8bf5"), ctrl))
    local tac = math.floor(num(offhandCountDs("17cbb4a98618cd49"), ctrl))
    o.nade:SetAlpha(leth > 0 and 1 or 0, 0)
    o.nadeCount(leth > 0 and tostring(leth) or "")
    o.tacCount(tac > 0 and ("TAC " .. tostring(tac)) or "")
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
    local o = build(root, ctrl)
    step = function() update(o, ctrl) end
    startLoop(root, ctrl, step, log)
    log("theme built")
    -- 11-29 QoL: zombies-left counter in this theme's look (mods/blackwing_menu/lua/blackwing_qol_post.lua)
    pcall(function() local Q = rawget(_G, "BLACKWING_QOL"); if type(Q) == "table" and type(Q.themeBuilt) == "function" then Q.themeBuilt("t4", root, ctrl) end end)
    return root
  end

  local okT, eT = pcall(function()
    KRONOS.hud.registerTheme({
      id = 990801,
      refHex = "d1bb7a1328daa576",
      name = "WORLD AT WAR",
      desc = "World at War zombies HUD: chalk round tallies, score bar, bullet pips.",
      preview = "bw_hud_t4_preview",
      gumColor = 9116186,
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
