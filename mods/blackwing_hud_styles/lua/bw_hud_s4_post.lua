-- Blackwing HUD style s4: Vanguard (ported from the BO3 S4Hud_zm_factory menu).
-- Kronos HUD theme "VANGUARD": pick it in the game's HUD option. Self-contained, no new globals.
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
  local STYLE = "s4"
  local S = 1.5
  local CTRL = 0
  local PFX = "bw_hud_s4_"

  local function L(s)
    if type(K) == "table" and type(K.log) == "function" then pcall(K.log, "hud s4: " .. tostring(s)) end
  end

  local CL = rawget(G, "CLUA")
  local hashName = rawget(G, "xhash") or rawget(G, "PushXHash") or (type(CL) == "table" and CL.PushXHash)
  local hashDvar = rawget(G, "xhashdvar") or rawget(G, "PushXHashDvar") or (type(CL) == "table" and CL.PushXHashDvar)

  local function hk(name)
    if type(hashName) ~= "function" then return nil end
    local ok, v = pcall(hashName, name)
    if ok then return v end
    return nil
  end
  local function field(t, k)
    if t == nil then return nil end
    local ok, v = pcall(function() return t[k] end)
    if ok and v ~= nil then return v end
    local h = hk(k)
    if h ~= nil then
      ok, v = pcall(function() return t[h] end)
      if ok then return v end
    end
    return nil
  end
  local function H(x)
    if type(K) == "table" and type(K.H) == "function" then return K.H(x) end
    error("no KRONOS.H", 0)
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

  local function C(r, g, b) return math.floor(r * 255 + 0.5) * 65536 + math.floor(g * 255 + 0.5) * 256 + math.floor(b * 255 + 0.5) end
  local WHITE = C(1, 1, 1)
  local RED = C(0.85, 0.30, 0.21)
  local ORANGE = C(1, 0.62, 0.17)
  local LOSS = C(0.74, 0.31, 0.16)
  local SHIELD = C(0, 0.47, 0.96)

  -- glyph advance (width / height) for the bw_hud_s4_g<code> images
  local ADV = { [32] = 0.25, [39] = 0.25, [43] = 0.5, [45] = 0.3333, [46] = 0.25, [47] = 0.25, [48] = 0.5, [49] = 0.5, [50] = 0.5, [51] = 0.5, [52] = 0.5, [53] = 0.5, [54] = 0.5, [55] = 0.5, [56] = 0.5, [57] = 0.5, [58] = 0.3333, [65] = 0.6667, [66] = 0.6667, [67] = 0.6667, [68] = 0.6667, [69] = 0.5833, [70] = 0.5, [71] = 0.6667, [72] = 0.6667, [73] = 0.25, [74] = 0.5, [75] = 0.6667, [76] = 0.5, [77] = 0.75, [78] = 0.6667, [79] = 0.6667, [80] = 0.5833, [81] = 0.6667, [82] = 0.6667, [83] = 0.5833, [84] = 0.5, [85] = 0.6667, [86] = 0.5833, [87] = 0.8333, [88] = 0.5833, [89] = 0.5833, [90] = 0.5 }
  local TIGHT = 0.82 -- glyph boxes are padded to multiples of 4 px; pull letters together

  local function frac(a, b)
    if a and b then return 0, 1 elseif a then return 0, 0 elseif b then return 1, 1 end
    return 0.5, 0.5
  end
  local function box(e, h1, h2, l, r, v1, v2, t, b)
    local lf, rf = frac(h1, h2)
    local tf, bf = frac(v1, v2)
    e:SetAnchorsAndPosition(lf, 1 - rf, tf, 1 - bf, l * S, r * S, t * S, b * S)
  end
  local function mat(n) return lazyMat(n) end -- failed lookups are not cached (pictures load late)
  local function group(p, l, r, t, b)
    local g = LUI.UIElement.new()
    box(g, true, false, l, r, true, false, t, b)
    p:addElement(g)
    return g
  end
  local function img(p, name, l, r, t, b, rgb, a)
    local e = LUI.UIImage.new()
    box(e, true, false, l, r, true, false, t, b)
    pic(e, PFX .. name)
    if rgb then e:SetRGB(rgb, 0) end
    e:SetAlpha(a or 1, 0)
    p:addElement(e)
    return e
  end
  local function setBar(e, l, w, t, b)
    box(e, true, false, l, l + math.max(0, w), true, false, t, b)
  end

  -- glyph text row; align 0 left, 1 centre, 2 right
  local function textRow(p, l, r, t, b, align)
    local row = group(p, l, r, t, b)
    local w, h = (r - l) * S, (b - t) * S
    local glyphs = {}
    local o = { row = row, last = nil }
    function o.set(str, rgb)
      str = tostring(str or ""):upper()
      local key = str .. "|" .. tostring(rgb)
      if key == o.last then return end
      o.last = key
      local total = 0
      for i = 1, #str do
        local a = ADV[str:byte(i)]
        if a then total = total + a * h * TIGHT end
      end
      local x = align == 0 and 0 or align == 1 and (w - total) / 2 or (w - total)
      local n = 0
      for i = 1, #str do
        local c = str:byte(i)
        local a = ADV[c]
        if a then
          local gw = a * h
          if c ~= 32 then
            n = n + 1
            local g = glyphs[n]
            if not g then g = LUI.UIImage.new(); row:addElement(g); glyphs[n] = g end
            pic(g, PFX .. "g" .. c)
            local cx = x + gw * TIGHT / 2
            g:SetAnchorsAndPosition(0, 1, 0, 1, cx - gw / 2, cx + gw / 2, 0, h)
            g:SetAlpha(1, 0)
            g:SetRGB(rgb or WHITE, 0)
          end
          x = x + gw * TIGHT
        end
      end
      for i = n + 1, #glyphs do glyphs[i]:SetAlpha(0, 0) end
    end
    return o
  end

  local function val(ds)
    if ds == nil then return nil end
    local ok, v = pcall(function() return ds:GetValue(CTRL) end)
    if ok then return v end
    return nil
  end
  local function num(ds) return tonumber(val(ds)) or 0 end
  local function digitsOf(v)
    local s = tostring(v or "")
    return s:match("(%d[%d,]*)%s*$") or s
  end

  -- data sources (same paths as the working bo3_hud kit)
  local function src(fn)
    local ok, ds = pcall(fn)
    if ok then return ds end
    return nil
  end
  local function dsRound() return src(function() return _DataSources[H("08f73707b5922e00")][H("95ee2f82995715a1")][H("6e99a8003d10ccb8")][H("20fb205381cdb07d")] end) end
  local function dsScore() return src(function() return _DataSources[H("95ee2f82995715a1")][H("75a5fb9b890ad416")][H("bdf0226c0a2dac34")] end) end
  local function dsWeapon() return src(function() return DataSources.alwaysLoaded.player.currentWeapon end) end
  local function dsLabel() return src(function() return _DataSources[H("08a25107b54a1a2f")][H("4580fab03b7eb9c0")][H("a55a4e6de0bb623a")][H("455f116bf695c8f6")] end) end
  local function dsPlayer() return src(function() return DataSources.inGame.player end) end
  local function dsArmor() return src(function() return DataSources.inGame.ZM.health.armor end) end

  local MELEE = { "lamp", "knife", "sat_me_", "melee", "jutton", "juton", "throwing_star", "shuriken" }
  local function isMelee(ref)
    ref = tostring(ref or ""):lower()
    if ref:find("ballistic", 1, true) then return false end
    for _, t in ipairs(MELEE) do if ref:find(t, 1, true) then return true end end
    return false
  end

  ---------------------------------------------------------------- build
  local function build()
    local p = LUI.UIElement.new()
    p:SetAnchorsAndPosition(0, 0, 0, 0, 0, 0, 0, 0)
    p.id = "bw_hud_s4"
    local u = {}

    -- round counter: top right, like the BO3 S4 menu (Rounds at right -200..0, top 0..140)
    local okR, eR = pcall(function()
      local r = LUI.UIElement.new()
      box(r, false, true, -200, 0, true, false, 0, 140)
      p:addElement(r)
      local glow = img(r, "glow", 40, 196, 10, 120, RED, 0)
      local shade = img(r, "shade", 0, 200, 26, 100, nil, 0.55)
      local label = textRow(r, 40, 180, 22, 34, 2)
      label.set("ROUND", C(0.85, 0.85, 0.85))
      local digits = textRow(r, 20, 180, 36, 92, 2)
      local prev
      u.round = function()
        local n = math.floor(num(dsRound()))
        if n == prev then return end
        local was = prev
        prev = n
        r:SetAlpha(n > 0 and 1 or 0, 0)
        shade:SetAlpha(n > 0 and 0.55 or 0, 0)
        digits.set(tostring(n), RED)
        if was ~= nil and n > was then
          digits.set(tostring(n), WHITE)
          glow:SetAlpha(0.9, 0)
          glow:SetAlpha(0, 1800, LUI.EASING.linear)
          r:Wait(1200).onComplete = function()
            pcall(function() if prev == n then digits.set(tostring(n), RED) end end)
          end
        end
      end
    end)
    if not okR then L("round err " .. tostring(eR)) end

    -- points + health + shield: bottom left (S4SelfScore)
    local okS, eS = pcall(function()
      local s = LUI.UIElement.new()
      box(s, true, false, 0, 400, false, true, -120, 0)
      p:addElement(s)
      -- local coords: y = 120 + BO3 bottom-relative offset
      img(s, "glow", 12.5, 38.5, 33.5, 59.5, ORANGE, 0.55)
      img(s, "white", 22, 29, 43, 50, ORANGE, 1)
      local score = textRow(s, 37, 240, 36.5, 56.5, 0)
      local hpBg = img(s, "white", 19, 150.5, 63, 68, 0, 0.25)
      local hpLoss = img(s, "white", 19.5, 150, 63.5, 67, LOSS, 1)
      local hp = img(s, "white", 19.5, 150, 63.5, 67, WHITE, 1)
      local shBg = img(s, "white", 19, 150.5, 57, 62, 0, 0.25)
      local sh = img(s, "white", 19.5, 150, 57.5, 61, SHIELD, 1)
      local HPW = 130.5
      local lossF, lossGen = 1, 0
      u.score = function()
        local v = val(dsScore())
        if v ~= nil then score.set(digitsOf(v), WHITE) end
      end
      u.health = function()
        local P = dsPlayer()
        local h = num(P and src(function() return P.health end))
        local mx = num(P and src(function() return P.maxHealth end))
        local f = mx > 0 and math.max(0, math.min(1, h / mx)) or 0
        setBar(hp, 19.5, HPW * f, 63.5, 67)
        if f >= lossF then
          lossF = f
          setBar(hpLoss, 19.5, HPW * f, 63.5, 67)
        else
          lossGen = lossGen + 1
          local my = lossGen
          hpLoss:Wait(600).onComplete = function()
            pcall(function()
              if my ~= lossGen then return end
              lossF = f
              box(hpLoss, true, false, 19.5, 19.5 + HPW * f, true, false, 63.5, 67)
            end)
          end
        end
        hpBg:SetAlpha(mx > 0 and 0.25 or 0, 0)
        local A = dsArmor()
        local lvl = math.max(0, math.min(3, math.floor(num(A and src(function() return A.level end)))))
        local af = 0
        if lvl > 0 then af = math.max(0, math.min(1, num(A) / (lvl == 1 and 0.4167 or 1))) end
        shBg:SetAlpha(lvl > 0 and 0.25 or 0, 0)
        sh:SetAlpha(lvl > 0 and 1 or 0, 0)
        setBar(sh, 19.5, HPW * af, 57.5, 61)
      end
    end)
    if not okS then L("score err " .. tostring(eS)) end

    -- ammo: bottom right (S4AmmoInfo / S4AmmoContainer)
    local okA, eA = pcall(function()
      local a = LUI.UIElement.new()
      box(a, false, true, -400, 0, false, true, -160, 0)
      p:addElement(a)
      -- local coords: x = 400 + BO3 right-relative offset, y = 160 + bottom-relative offset
      local shade = img(a, "shade", 120, 400, 20, 140, nil, 0.6)
      local name = textRow(a, 40, 375, 34, 48, 2)
      local clip = textRow(a, 200, 330, 66, 98, 2)
      local slash = textRow(a, 330, 342, 74, 98, 1)
      slash.set("/", C(0.6, 0.6, 0.6))
      local stock = textRow(a, 342, 392, 78, 98, 0)
      local papGlow = img(a, "glow", 92, 112, 72, 92, ORANGE, 0)
      u.ammo = function()
        local W = dsWeapon()
        if not W then a:SetAlpha(0, 0) return end
        local ref = val(W.name)
        local none = ref == nil or (rawget(G, "WEAPON") and ref == WEAPON.none)
        local hide = none or isMelee(ref)
        a:SetAlpha(none and 0 or 1, 0)
        shade:SetAlpha(hide and 0 or 0.6, 0)
        for _, t in ipairs({ clip, slash, stock }) do t.row:SetAlpha(hide and 0 or 1, 0) end
        if hide then return end
        local right, left = num(W.clipAmmoRightDisplay), num(W.clipAmmoLeftDisplay)
        local c, st = right + left, num(W.stockAmmoCount)
        local fed = val(W.ammoFeedFromStock)
        if fed then c, st = c + st, 0 end
        local mx = num(W.clipAmmoMax)
        local low = c == 0 or (mx > 0 and c <= math.ceil(mx / 4))
        local shown = (left > 0 and not fed) and (tostring(left) .. " " .. tostring(right)) or tostring(c)
        clip.set(shown, low and RED or WHITE)
        stock.set(tostring(st), st == 0 and RED or C(0.55, 0.55, 0.55))
        local tier = src(function()
          return tonumber(_DataSources[H("08f73707b5922e00")][H("95ee2f82995715a1")][H("4580fab03b7eb9c0")][H("a0b610205f2c6e01")][H("b9be8bf7eb142070")]:GetValue(CTRL))
        end)
        papGlow:SetAlpha((tier and tier > 0) and 0.8 or 0, 0)
      end
      u.label = function()
        local v = val(dsLabel())
        name.set(v ~= nil and tostring(v) or "", WHITE)
      end
    end)
    if not okA then L("ammo err " .. tostring(eA)) end

    p.bwS4Update = function()
      for _, k in ipairs({ "round", "score", "health", "ammo", "label" }) do
        if u[k] then
          local ok, e = pcall(u[k])
          if not ok then
            local msg = tostring(e)
            if u["err_" .. k] ~= msg then u["err_" .. k] = msg; L(k .. " update err " .. msg) end
          end
        end
      end
    end
    L("built")
    return p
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
    local p = build()
    root:addElement(p)
    step = function() p.bwS4Update() end
    startLoop(root, ctrl, step, L)
    L("theme built")
    -- 11-29 QoL: zombies-left counter in this theme's look (mods/blackwing_menu/lua/blackwing_qol_post.lua)
    pcall(function() local Q = rawget(_G, "BLACKWING_QOL"); if type(Q) == "table" and type(Q.themeBuilt) == "function" then Q.themeBuilt("s4", root, ctrl) end end)
    return root
  end

  local okT, eT = pcall(function()
    KRONOS.hud.registerTheme({
      id = 990809,
      refHex = "3f037b59fb8582dd",
      name = "VANGUARD",
      desc = "Vanguard zombies HUD: glowing red round counter top right.",
      preview = "bw_hud_s4_preview",
      gumColor = 13639712,
      gumGlow = "uie_t7_core_hud_mapwidget_panelglow",
      build = function(ctrl, id)
        local ok, r = pcall(themeBuild, ctrl, id)
        if not ok then L("build err " .. tostring(r)); error(r, 0) end
        return r
      end,
    })
  end)
  if okT then L("theme registered") else L("theme register err " .. tostring(eT)) end
end
