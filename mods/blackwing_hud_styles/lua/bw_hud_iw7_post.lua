-- Blackwing HUD Styles: Infinite Warfare (iw7) zombies HUD, ported from the BO3 mod's IW7Hud_zm_factory.
-- Kronos HUD theme "INFINITE WARFARE": pick it in the game's HUD option. Self-contained, no new globals.
-- (top right, with a middle clapboard card on each new round), "$ points" with the operator portrait
-- (bottom left), and clip / stock / weapon name / lethal and tactical counts (bottom right).
-- Hides the stock BO7 round, squad/score and loadout (ammo) widgets only while on; restores them when off.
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
  local K = rawget(_G, "KRONOS")
  if type(K) ~= "table" then return end

  local function L(s) pcall(K.log, "hud iw7: " .. tostring(s)) end
  local function H(...) return K.H(...) end
  local S = 1.5
  local function C(r, g, b) return math.floor(r * 255 + 0.5) * 65536 + math.floor(g * 255 + 0.5) * 256 + math.floor(b * 255 + 0.5) end
  local WHITE, RED, PINK = C(1, 1, 1), C(1, 0.22, 0.22), C(0.85, 0.16, 0.47)

  -- glyphs bw_hud_iw7_g<code>.png are 48 px tall; ADV = advance / 48, PW = picture width in px
  local ADV = { [32] = 0.2292, [33] = 0.2708, [34] = 0.4167, [35] = 0.5, [36] = 0.4792, [37] = 0.7292, [38] = 0.7083, [39] = 0.25, [40] = 0.3125, [41] = 0.3125, [42] = 0.375, [43] = 0.5833, [44] = 0.2292, [45] = 0.3333, [46] = 0.2292, [47] = 0.375, [48] = 0.4792, [49] = 0.4792, [50] = 0.4792, [51] = 0.4792, [52] = 0.4792, [53] = 0.4792, [54] = 0.4792, [55] = 0.4792, [56] = 0.4792, [57] = 0.4792, [58] = 0.2292, [59] = 0.2292, [60] = 0.5833, [61] = 0.5833, [62] = 0.5833, [63] = 0.375, [64] = 0.7917, [65] = 0.5833, [66] = 0.5417, [67] = 0.5208, [68] = 0.625, [69] = 0.4375, [70] = 0.4375, [71] = 0.5833, [72] = 0.6458, [73] = 0.2708, [74] = 0.375, [75] = 0.5417, [76] = 0.4167, [77] = 0.7917, [78] = 0.6667, [79] = 0.625, [80] = 0.5208, [81] = 0.625, [82] = 0.5417, [83] = 0.4583, [84] = 0.4792, [85] = 0.6042, [86] = 0.5625, [87] = 0.8333, [88] = 0.5417, [89] = 0.5, [90] = 0.5, [91] = 0.3125, [92] = 0.3542, [93] = 0.3125, [94] = 0.5833, [95] = 0.3542, [96] = 0.2708, [97] = 0.4583, [98] = 0.5208, [99] = 0.3958, [100] = 0.5208, [101] = 0.4583, [102] = 0.3125, [103] = 0.5208, [104] = 0.5, [105] = 0.2292, [106] = 0.2292, [107] = 0.4583, [108] = 0.2292, [109] = 0.7708, [110] = 0.5, [111] = 0.5, [112] = 0.5208, [113] = 0.5208, [114] = 0.3333, [115] = 0.375, [116] = 0.3333, [117] = 0.5, [118] = 0.4583, [119] = 0.6667, [120] = 0.4583, [121] = 0.4583, [122] = 0.3958, [123] = 0.3125, [124] = 0.2708, [125] = 0.3125, [126] = 0.5833 }
  local PW = { [33] = 20, [34] = 24, [35] = 28, [36] = 28, [37] = 40, [38] = 40, [39] = 16, [40] = 20, [41] = 20, [42] = 24, [43] = 32, [44] = 16, [45] = 20, [46] = 16, [47] = 24, [48] = 28, [49] = 28, [50] = 28, [51] = 28, [52] = 28, [53] = 28, [54] = 28, [55] = 28, [56] = 28, [57] = 28, [58] = 16, [59] = 16, [60] = 32, [61] = 32, [62] = 32, [63] = 24, [64] = 44, [65] = 32, [66] = 32, [67] = 32, [68] = 36, [69] = 28, [70] = 28, [71] = 32, [72] = 36, [73] = 20, [74] = 24, [75] = 32, [76] = 24, [77] = 44, [78] = 36, [79] = 36, [80] = 32, [81] = 36, [82] = 32, [83] = 28, [84] = 28, [85] = 36, [86] = 32, [87] = 44, [88] = 32, [89] = 28, [90] = 28, [91] = 20, [92] = 24, [93] = 20, [94] = 32, [95] = 24, [96] = 20, [97] = 28, [98] = 32, [99] = 24, [100] = 32, [101] = 28, [102] = 20, [103] = 32, [104] = 28, [105] = 16, [106] = 16, [107] = 28, [108] = 16, [109] = 44, [110] = 28, [111] = 28, [112] = 32, [113] = 32, [114] = 20, [115] = 24, [116] = 20, [117] = 28, [118] = 28, [119] = 36, [120] = 28, [121] = 28, [122] = 24, [123] = 20, [124] = 20, [125] = 20, [126] = 32 }


  local function field(t, k)
    if t == nil then return nil end
    local ok, v = pcall(function() return t[k] end)
    if ok then return v end
    return nil
  end
  local function getDvar(name, def)
    local G = _G
    local CL = rawget(G, "CLUA")
    local hashDvar = rawget(G, "xhashdvar") or rawget(G, "PushXHashDvar") or (type(CL) == "table" and field(CL, "PushXHashDvar"))
    local key = name
    if type(hashDvar) == "function" then
      local ok, h = pcall(hashDvar, name)
      if ok and h ~= nil then key = h end
    end
    local f = field(rawget(G, "Dvar"), "GetDvarString")
    if type(f) == "function" then
      local ok, v = pcall(f, key)
      if ok and v ~= nil and tostring(v) ~= "" then return tostring(v) end
    end
    return def
  end
  local function isZm()
    local ok, m = pcall(K.mode)
    return ok and m == "zm"
  end

  local function frac(a, b)
    if a and b then return 0, 1 elseif a then return 0, 0 elseif b then return 1, 1 end
    return 0.5, 0.5
  end
  local function box(e, h1, h2, l, r, v1, v2, t, b)
    local lf, rf = frac(h1, h2)
    local tf, bf = frac(v1, v2)
    e:SetAnchorsAndPosition(lf, 1 - rf, tf, 1 - bf, l * S, r * S, t * S, b * S)
  end
  local function mat(n) return lazyMat(n) end
  -- side: "tl" top-left, "tr" top-right, "bl" bottom-left, "br" bottom-right, "tc" top-centre
  local SIDES = { tl = { true, false, true, false }, tr = { false, true, true, false }, bl = { true, false, false, true },
    br = { false, true, false, true }, tc = { false, false, true, false } }
  local function place(e, side, l, r, t, b)
    local s = SIDES[side]
    box(e, s[1], s[2], l, r, s[3], s[4], t, b)
  end
  local function group(p, side, l, r, t, b)
    local g = LUI.UIElement.new()
    place(g, side, l, r, t, b)
    p:addElement(g)
    return g
  end
  local function img(p, name, side, l, r, t, b, rgb, a)
    local e = LUI.UIImage.new()
    place(e, side, l, r, t, b)
    pic(e, name)
    if rgb then e:SetRGB(rgb, 0) end
    e:SetAlpha(a or 1, 0)
    p:addElement(e)
    return e
  end
  -- text drawn from glyph pictures; box is the BO3 UIText box (font size = box height); align 0 left, 1 centre, 2 right
  local function textRow(p, side, l, r, t, b, align)
    local grow = (b - t) * 0.1
    local row = group(p, side, l, r, t - grow, b + grow)
    local w, h = (r - l) * S, (b - t + 2 * grow) * S
    local glyphs = {}
    local o = { row = row, width = 0 }
    function o.set(str, rgb)
      str = tostring(str or "")
      local key = str .. "|" .. tostring(rgb)
      if key == o.last then return end
      o.last = key
      local total = 0
      for i = 1, #str do total = total + (ADV[str:byte(i)] or 0) * h end
      o.width = total / S
      local x = align == 0 and 0 or align == 1 and (w - total) / 2 or (w - total)
      local n = 0
      for i = 1, #str do
        local c = str:byte(i)
        local a = ADV[c]
        if a then
          local gw = a * h
          if PW[c] then
            n = n + 1
            local g = glyphs[n]
            if not g then g = LUI.UIImage.new(); row:addElement(g); glyphs[n] = g end
            pic(g, "bw_hud_iw7_g" .. c)
            local pw = PW[c] / 48 * h
            local gx = x + (gw - pw) / 2
            g:SetAnchorsAndPosition(0, 1, 0, 1, gx, gx + pw, 0, h)
            g:SetRGB(rgb or WHITE, 0)
            g:SetAlpha(1, 0)
          end
          x = x + gw
        end
      end
      for i = n + 1, #glyphs do glyphs[i]:SetAlpha(0, 0) end
    end
    return o
  end
  local function num(ds, ctrl)
    local ok, v = pcall(function() return ds:GetValue(ctrl) end)
    return ok and tonumber(v) or 0
  end
  local function digitsOf(v)
    local s = tostring(v or "")
    return s:match("(%d[%d,]*)%s*$") or s
  end
  local function watch(p, ctrl, list, fn)
    for _, ds in ipairs(list) do
      pcall(function() p:SubscribeToModel(ds:GetModel(ctrl), function() pcall(fn) end) end)
    end
    pcall(fn)
    return fn
  end
  local function subscribe(p, ctrl, ds, fn)
    local ok = pcall(function() ds:AddSubscriber(p, ctrl, function(v) pcall(fn, v) end) end)
    if not ok then watch(p, ctrl, { ds }, function() fn(ds:GetValue(ctrl)) end) end
  end

  -- data nodes are looked up on every refresh (nil-safe), so a HUD built before the data exists still fills in
  local function find(fn)
    local ok, v = pcall(fn)
    if ok then return v end
    return nil
  end
  local function roundDs() return find(function() return _DataSources[H("08f73707b5922e00")][H("95ee2f82995715a1")][H("6e99a8003d10ccb8")][H("20fb205381cdb07d")] end) end
  local function scoreDs() return find(function() return _DataSources[H("95ee2f82995715a1")][H("75a5fb9b890ad416")][H("bdf0226c0a2dac34")] end) end
  local function labelDs() return find(function() return _DataSources[H("08a25107b54a1a2f")][H("4580fab03b7eb9c0")][H("a55a4e6de0bb623a")][H("455f116bf695c8f6")] end) end
  local function offDs(node) return find(function() return _DataSources[H("08a25107b54a1a2f")][H("4580fab03b7eb9c0")][H("3b7f64c7c967adef")][H(node)][H("8c7e9f83af1a970f")] end) end
  local function weaponDs() return find(function() return DataSources.alwaysLoaded.player.currentWeapon end) end
  local function opRefDs() return find(function() return DataSources.inGame.player.operatorRef end) end
  local function val(ds, ctrl)
    if ds == nil then return nil end
    local ok, v = pcall(function() return ds:GetValue(ctrl) end)
    if ok then return v end
    return nil
  end

  local function buildRound(p, ctrl)
    -- top-right clapboard: BO3 ClapboardTopRight (-133..22, 11..137) inside Rounds (+10, +10)
    img(p, "bw_hud_iw7_clapboard", "tr", -123, 32, 21, 147)
    local scene = textRow(p, "tr", -123, 0, 44, 58, 1)
    scene.set("SCENE", WHITE)
    local roundText = textRow(p, "tr", -123, 0, 62, 108, 1)
    -- middle clapboard card shown when a new round starts
    local card = group(p, "tc", -80, 80, 80, 240)
    card:SetAlpha(0, 0)
    img(card, "bw_hud_iw7_clap_arm", "tl", -10, 170, 22, 38)
    img(card, "bw_hud_iw7_clap_base", "tl", 0, 160, 40, 160)
    local cardScene = textRow(card, "tl", 0, 160, 62, 92, 1)
    local cardMap = textRow(card, "tl", 0, 160, 110, 126, 1)
    cardMap.set("ZOMBIES", PINK)
    local prev, gen = nil, 0
    local function refresh()
      local ds = roundDs()
      if ds == nil then return end
      local n = math.floor(num(ds, ctrl))
      if n == prev then return end
      local was = prev
      prev = n
      roundText.set(n > 0 and tostring(n) or "", WHITE)
      if was == nil or n < 1 or n < was then return end
      gen = gen + 1
      local my = gen
      cardScene.set("SCENE " .. n, WHITE)
      card:SetAlpha(1, 250)
      local okW, anim = pcall(function() return card:Wait(3250) end)
      if okW and anim then
        anim.onComplete = function()
          if gen == my then pcall(function() card:SetAlpha(0, 500, LUI.EASING.linear) end) end
        end
      end
    end
    local ds = roundDs()
    if ds then watch(p, ctrl, { ds }, refresh) else pcall(refresh) end
    return refresh
  end

  local function buildScore(p, ctrl)
    -- BO3 IW7SelfScore inside Score (-30, +20)
    local port = img(p, "bw_hud_iw7_white", "bl", -14.5, 94.5, -220.5, -79.75, WHITE, 0)
    local shownRef
    local function portrait()
      local ref = val(opRefDs(), ctrl)
      if ref == nil or ref == "" or ref == shownRef then return end
      local O = rawget(_G, "OPERATOR")
      local okM, m = pcall(function() return RegisterMaterial(O[H("b921894f90835216")](ref)) end)
      if okM and m and pcall(function() port:setImage(m, 0) end) then
        shownRef = ref
        port:SetAlpha(1, 0)
      end
    end
    img(p, "bw_hud_iw7_score_bg", "bl", 92.5, 188.5, -103.5, -80, nil, 0.5)
    local score = textRow(p, "bl", 95.5, 400, -103.5, -80, 0)
    score.set("$ 0", WHITE)
    local function refresh()
      pcall(portrait)
      local v = val(scoreDs(), ctrl)
      if v ~= nil then score.set("$ " .. digitsOf(v), WHITE) end
    end
    local ds = scoreDs()
    if ds then subscribe(p, ctrl, ds, function() refresh() end) end
    pcall(refresh)
    return refresh
  end

  local function buildAmmo(p, ctrl)
    -- BO3 IW7AmmoContainer inside Ammo (+48 right, -53 bottom); offsets below are from the screen's right/bottom
    local info = group(p, "br", -1280, 0, -720, 0)
    img(info, "bw_hud_iw7_score_bg", "br", -218.5, -90.5, -111.5, -79.5, nil, 0.5)
    local clip = textRow(info, "br", -600, -144.5, -111.5, -79.5, 2)
    local clipDW = textRow(info, "br", -600, -192, -111.5, -79.5, 2)
    local stock = textRow(info, "br", -600, -121, -94, -79, 2)
    local name = textRow(p, "br", -900, -122, -208, -193, 2)
    local leth = img(p, "bw_hud_iw7_lethal", "br", -158.5, -138.5, -135, -115, WHITE, 0)
    local lethN = textRow(p, "br", -300, -122, -128, -113, 2)
    local tac = img(p, "bw_hud_iw7_tactical", "br", -203.5, -183.5, -135, -115, WHITE, 0)
    local tacN = textRow(p, "br", -300, -167, -128, -113, 2)
    local function refresh()
      local W = weaponDs()
      if W == nil then info:SetAlpha(0, 0); name.row:SetAlpha(0, 0); return end
      local ref = val(W.name, ctrl)
      local WP = rawget(_G, "WEAPON")
      local none = ref == nil or (type(WP) == "table" and ref == WP.none)
      info:SetAlpha(none and 0 or 1, 0)
      name.row:SetAlpha(none and 0 or 1, 0)
      local lab = val(labelDs(), ctrl)
      if lab ~= nil then name.set(tostring(lab), WHITE) end
      for _, it in ipairs({ { "7f544678d77c8bf5", leth, lethN }, { "17cbb4a98618cd49", tac, tacN } }) do
        local n = tonumber(val(offDs(it[1]), ctrl)) or 0
        it[2]:SetAlpha(n > 0 and 1 or 0.35, 0)
        it[3].set(tostring(math.floor(n)), WHITE)
      end
      if none then return end
      local right, left = num(W.clipAmmoRightDisplay, ctrl), num(W.clipAmmoLeftDisplay, ctrl)
      local st = num(W.stockAmmoCount, ctrl)
      local fed = val(W.ammoFeedFromStock, ctrl)
      fed = fed ~= nil and fed ~= false and fed ~= 0
      if fed then right, left, st = right + left + st, 0, 0 end
      local mx = num(W.clipAmmoMax, ctrl)
      local function col(c) return (c == 0 or (mx > 0 and c <= math.ceil(mx / 4))) and RED or WHITE end
      clip.set(tostring(right), col(right))
      clipDW.set(left > 0 and tostring(left) or "", col(left))
      stock.set(fed and "" or tostring(st), st == 0 and RED or WHITE)
    end
    local W = weaponDs()
    if W then
      local list = {}
      for _, k in ipairs({ "clipAmmoRightDisplay", "clipAmmoLeftDisplay", "stockAmmoCount", "clipAmmoMax", "ammoFeedFromStock", "name" }) do
        local ds = find(function() return W[k] end)
        if ds then list[#list + 1] = ds end
      end
      watch(p, ctrl, list, refresh)
    else
      pcall(refresh)
    end
    for _, ds in ipairs({ labelDs(), offDs("7f544678d77c8bf5"), offDs("17cbb4a98618cd49") }) do
      subscribe(p, ctrl, ds, function() refresh() end)
    end
    return refresh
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
    local ups = {}
    for _, f in ipairs({ { "round", buildRound }, { "score", buildScore }, { "ammo", buildAmmo } }) do
      local ok, e = pcall(f[2], root, ctrl)
      if not ok then L(f[1] .. " err " .. tostring(e)) elseif type(e) == "function" then ups[#ups + 1] = e end
    end
    -- subscriptions update at once; the 100 ms poll is the fallback when a subscription does not fire
    local step = function() for _, u in ipairs(ups) do pcall(u) end end
    startLoop(root, ctrl, step, L)
    L("theme built")
    -- 11-29 QoL: zombies-left counter in this theme's look (mods/blackwing_menu/lua/blackwing_qol_post.lua)
    pcall(function() local Q = rawget(_G, "BLACKWING_QOL"); if type(Q) == "table" and type(Q.themeBuilt) == "function" then Q.themeBuilt("iw7", root, ctrl) end end)
    return root
  end

  local okT, eT = pcall(function()
    KRONOS.hud.registerTheme({
      id = 990807,
      refHex = "da9079ec6b2a7dd2",
      name = "INFINITE WARFARE",
      desc = "Infinite Warfare zombies HUD: movie clapboard round counter, pink score.",
      preview = "bw_hud_iw7_preview",
      gumColor = 14231928,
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
