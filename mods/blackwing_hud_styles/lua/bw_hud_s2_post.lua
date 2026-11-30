-- Blackwing HUD style s2: WWII (Sledgehammer) zombies HUD, ported from our BO3 S2Hud_zm_factory
-- Kronos HUD theme "WWII": pick it in the game's HUD option. Self-contained, no new globals.
-- Round number top-left (cream, shadowed), points + bottom-left, clip | stock + weapon name bottom-right.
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

  local function L(s)
    local K = rawget(G, "KRONOS")
    if type(K) == "table" and type(K.log) == "function" then pcall(K.log, "hud s2: " .. tostring(s)) end
  end
  local function H(x)
    local K = rawget(G, "KRONOS")
    return K.H(x)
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
    local ok, gt = pcall(function() return K.gametype() end)
    gt = ok and tostring(gt or ""):lower() or ""
    return gt:find("zm", 1, true) ~= nil
  end
  local function getScreen()
    local getRoot = field(LUI, "GetRoot")
    if type(getRoot) == "function" then
      local ok, r = pcall(getRoot)
      if ok and r ~= nil then return r end
    end
    return field(LUI, "primaryRoot")
  end
  local function mat(name) return lazyMat(name) end
  local function C(r, g, b) return math.floor(r * 255 + 0.5) * 65536 + math.floor(g * 255 + 0.5) * 256 + math.floor(b * 255 + 0.5) end

  local CREAM, GREY, TAN, RED, SHADOW = C(0.89, 0.87, 0.76), C(0.66, 0.66, 0.66), C(0.65, 0.63, 0.57), C(1, 0.22, 0.22), C(0.11, 0.11, 0.11)
  local S = 1.5 -- BO3 720p layout -> BO7 1080p

  -- ax/ay: 0 = anchored left/top, 1 = anchored right/bottom; positions in BO3 720p units
  local function place(e, ax, ay, l, r, t, b)
    e:SetAnchorsAndPosition(ax, 1 - ax, ay, 1 - ay, l * S, r * S, t * S, b * S)
  end
  local function font()
    local fonts = rawget(G, "FONT_HANDLE")
    return field(fonts, "PrimaryBold") or field(fonts, "TertiaryMedium") or field(fonts, "SecondaryRegular")
  end
  local function text1(p, size, rgb, align, ax, ay, l, r, t, b)
    local e = newText()
    place(e, ax, ay, l, r, t, b)
    local f = font()
    if f then pcall(function() e:SetFont(f) end) end
    pcall(function() e:SetFontSize(size * S) end)
    pcall(function() e:SetAlignment(align) end)
    e:SetRGB(rgb, 0)
    pcall(function() e:setText("") end)
    p:addElement(e)
    return e
  end
  -- WWII look: every label has a dark copy 1.5 px down-left (the BO3 "...Shadow" twins)
  local function label(p, size, rgb, align, ax, ay, l, r, t, b)
    local sh = text1(p, size, SHADOW, align, ax, ay, l - 1.5, r - 1.5, t + 1.5, b + 1.5)
    local fg = text1(p, size, rgb, align, ax, ay, l, r, t, b)
    local o = { fg = fg, sh = sh }
    function o.set(s, col)
      s = tostring(s or "")
      if s ~= o.last then
        o.last = s
        pcall(function() sh:setText(s) end)
        pcall(function() fg:setText(s) end)
      end
      if col then pcall(function() fg:SetRGB(col, 0) end) end
    end
    function o.alpha(a) pcall(function() sh:SetAlpha(a, 0); fg:SetAlpha(a, 0) end) end
    return o
  end
  local function img(p, name, rgb, a, ax, ay, l, r, t, b)
    local e = LUI.UIImage.new()
    place(e, ax, ay, l, r, t, b)
    pic(e, name)
    if rgb then e:SetRGB(rgb, 0) end
    e:SetAlpha(a or 1, 0)
    p:addElement(e)
    return e
  end
  local function num(ds, ctrl)
    local ok, v = pcall(function() return ds:GetValue(ctrl) end)
    return ok and tonumber(v) or 0
  end
  local function watch(p, ctrl, list, fn)
    for _, ds in ipairs(list) do
      pcall(function() p:SubscribeToModel(ds:GetModel(ctrl), function() pcall(fn) end) end)
    end
    pcall(fn)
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
  local function weaponDs() return find(function() return DataSources.alwaysLoaded.player.currentWeapon end) end
  local function val(ds, ctrl)
    if ds == nil then return nil end
    local ok, v = pcall(function() return ds:GetValue(ctrl) end)
    if ok then return v end
    return nil
  end

  local function buildRound(p, ctrl)
    -- BO3: RoundsText 0..100 x 30..100 at scale 0.5, skorzhen font, cream
    local r = label(p, 46, CREAM, 1, 0, 0, 0, 100, 40, 90)
    local function refresh()
      local ds = roundDs()
      if ds == nil then return end
      local n = num(ds, ctrl)
      r.set(n > 0 and tostring(math.floor(n)) or "")
    end
    local ds = roundDs()
    if ds then watch(p, ctrl, { ds }, refresh) else pcall(refresh) end
    return refresh
  end

  local function buildScore(p, ctrl)
    -- BO3: portrait 26.5..104 bottom -132..-54.5, score text right of it at -116..-78.5
    img(p, "bw_hud_s2_shade", nil, 0.8, 0, 1, 20, 260, -128, -70)
    local sc = label(p, 26, CREAM, 0, 0, 1, 40, 300, -118, -82)
    local function apply(v)
      if v == nil then return end
      local s = tostring(v):match("(%d[%d,]*)%s*$") or tostring(v)
      sc.set(s)
    end
    local function refresh() apply(val(scoreDs(), ctrl)) end
    local ds = scoreDs()
    if ds then pcall(function() ds:AddSubscriber(p, ctrl, function(v) pcall(apply, v) end) end) end
    pcall(refresh)
    return refresh
  end

  local function buildAmmo(p, ctrl)
    img(p, "bw_hud_s2_shade", nil, 0.8, 1, 1, -330, -40, -145, -80)
    -- clip right-aligned ending at -158, divider at -149.5, stock to the right of it
    local clip = label(p, 30, TAN, 2, 1, 1, -330, -158, -140, -108)
    local dw = label(p, 30, TAN, 2, 1, 1, -400, -208, -140, -108)
    local bar = img(p, "bw_hud_s2_white", TAN, 1, 1, 1, -150, -149, -135.5, -103.5)
    local stock = label(p, 16, TAN, 0, 1, 1, -144, -40, -128, -108)
    local name = label(p, 13, GREY, 2, 1, 1, -420, -111.5, -101, -86)
    local function refresh()
      local W = weaponDs()
      local ref = W and val(W.name, ctrl)
      local WP = rawget(_G, "WEAPON")
      local none = W == nil or ref == nil or (type(WP) == "table" and ref == WP.none)
      local a = none and 0 or 1
      clip.alpha(a); stock.alpha(a); name.alpha(a); dw.alpha(0)
      pcall(function() bar:SetAlpha(a, 0) end)
      if none then return end
      local lab = val(labelDs(), ctrl)
      if lab ~= nil then name.set(lab) end
      local right, left = num(W.clipAmmoRightDisplay, ctrl), num(W.clipAmmoLeftDisplay, ctrl)
      local st = num(W.stockAmmoCount, ctrl)
      local fed = val(W.ammoFeedFromStock, ctrl)
      fed = fed ~= nil and fed ~= false and fed ~= 0
      local c = right
      if fed then c, st = right + left + st, 0 end
      local mx = num(W.clipAmmoMax, ctrl)
      local low = c == 0 or (mx > 0 and c <= math.ceil(mx / 4))
      clip.set(tostring(c), low and RED or TAN)
      if left > 0 and not fed then dw.alpha(1); dw.set(tostring(left), low and RED or TAN) end
      stock.set(fed and "" or tostring(st), st == 0 and not fed and RED or TAN)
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
    local lds = labelDs()
    if lds then pcall(function() lds:AddSubscriber(p, ctrl, function() pcall(refresh) end) end) end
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
    pcall(function() local Q = rawget(_G, "BLACKWING_QOL"); if type(Q) == "table" and type(Q.themeBuilt) == "function" then Q.themeBuilt("s2", root, ctrl) end end)
    return root
  end

  local okT, eT = pcall(function()
    KRONOS.hud.registerTheme({
      id = 990808,
      refHex = "e2c8208a203c96ed",
      name = "WWII",
      desc = "WWII Nazi Zombies HUD: cream stencil text with dark shadows.",
      preview = "bw_hud_s2_preview",
      gumColor = 14933698,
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
