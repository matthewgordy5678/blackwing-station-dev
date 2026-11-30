-- Blackwing HUD style "t8" (Black Ops 4), ported from the BO3 mod's T8Hud_zm_factory + T8* widgets.
-- Kronos HUD theme "BLACK OPS 4": pick it in the game's HUD option. Self-contained, no new globals.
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
  local STYLE = "t8"
  local S = 1.5 -- BO3 1280x720 layout units -> BO7 screen units (same factor as bo3_hud)
  local st = { alive = true, on = false, layer = nil, root = nil, timer = nil, hidden = {}, scanWait = 0, logged = {} }

  local CL = rawget(G, "CLUA")
  local hashName = rawget(G, "xhash") or rawget(G, "PushXHash") or (type(CL) == "table" and CL.PushXHash)
  local hashDvar = rawget(G, "xhashdvar") or rawget(G, "PushXHashDvar") or (type(CL) == "table" and CL.PushXHashDvar)
  local hashAsset = rawget(G, "xhashasset") or (type(CL) == "table" and CL.PushXHashAsset)

  local function log(s)
    local K = rawget(G, "KRONOS")
    if type(K) == "table" and type(K.log) == "function" then pcall(K.log, "hud t8: " .. tostring(s)) end
  end
  local function logOnce(key, s)
    if st.logged[key] then return end
    st.logged[key] = true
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
  local function H(k)
    local K = rawget(G, "KRONOS")
    if type(K) == "table" and type(K.H) == "function" then return K.H(k) end
    if type(hashName) == "function" then return hashName(k) end
    return k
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

  local function inZombiesMatch()
    local f = field(rawget(G, "Engine"), "InFrontend")
    if type(f) ~= "function" then return false end
    local ok, v = pcall(f)
    if not ok or v ~= false then return false end
    local K = rawget(G, "KRONOS")
    if type(K) == "table" and type(K.gametype) == "function" then
      local okG, gt = pcall(K.gametype)
      if okG and type(gt) == "string" and gt ~= "" then return gt:lower():sub(1, 2) == "zm" end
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

  local function C(r, g, b) return math.floor(r * 255 + 0.5) * 65536 + math.floor(g * 255 + 0.5) * 256 + math.floor(b * 255 + 0.5) end
  local WHITE, LOWRED, ROUNDRED, DIM = C(1, 1, 1), C(1, 0.33, 0.33), C(0.78, 0.04, 0.04), C(0.08, 0.08, 0.08)

  local function mat(n) return lazyMat(n) end -- failed lookups are not cached (pictures load late)

  -- ax: 0 = measured from the left edge, 1 = from the right; ay: 0 = from the top, 1 = from the bottom (BO3 units)
  local function place(e, ax, ay, l, r, t, b)
    local a1, a2 = ax == 1 and 1 or 0, ax == 1 and 0 or 1
    local b1, b2 = ay == 1 and 1 or 0, ay == 1 and 0 or 1
    e:SetAnchorsAndPosition(a1, a2, b1, b2, l * S, r * S, t * S, b * S)
  end
  local function img(p, name, ax, ay, l, r, t, b, rgb, a)
    local e = LUI.UIImage.new()
    place(e, ax, ay, l, r, t, b)
    pic(e, name)
    if rgb then e:SetRGB(rgb, 0) end
    e:SetAlpha(a or 1, 0)
    p:addElement(e)
    return e
  end
  local function font()
    local fonts = rawget(G, "FONT_HANDLE")
    return field(fonts, "PrimaryBold") or field(fonts, "TertiaryMedium") or field(fonts, "SecondaryRegular")
  end
  local function text(p, ax, ay, l, r, t, b, size, align, rgb)
    local e = newText()
    place(e, ax, ay, l, r, t, b)
    local f = font()
    if f then pcall(function() e:SetFont(f) end) end
    pcall(function() e:SetFontSize(size * S) end)
    pcall(function() e:SetAlignment(align) end)
    e:SetRGB(rgb or WHITE, 0)
    pcall(function() e:setText("") end)
    p:addElement(e)
    return e
  end
  local function setText(e, s) pcall(function() e:setText(tostring(s or "")) end) end

  local function num(ds, ctrl)
    local ok, v = pcall(function() return ds:GetValue(ctrl) end)
    return ok and tonumber(v) or 0
  end
  local function digitsOf(v)
    local s = tostring(v or "")
    return s:match("(%d[%d,]*)%s*$") or s
  end
  local function subscribe(panel, ctrl, ds, fn)
    if ds == nil then return end
    pcall(function() ds:AddSubscriber(panel, ctrl, function() pcall(fn) end) end)
  end

  -- data sources (same paths bo3_hud reads)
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
  local function weaponDs()
    local ok, W = pcall(function() return DataSources.alwaysLoaded.player.currentWeapon end)
    return ok and W or nil
  end
  local function playerDs()
    local ok, P = pcall(function() return DataSources.inGame.player end)
    return ok and P or nil
  end

  -- T8ScoreWidget/T8SelfScore: ammowidget_bg plate bottom-left, score text, health bar
  local function buildScore(p, ctrl)
    img(p, "bw_hud_t8_bg_glow", 0, 1, 25.5, 237, -96, -23, nil, 0.5)
    img(p, "bw_hud_t8_bg", 0, 1, 25.5, 237, -96, -23)
    local score = text(p, 0, 1, 91, 237, -77.5, -47.5, 26, 0, WHITE)
    img(p, "bw_hud_t8_white", 0, 1, 124, 213.5, -46, -41, DIM, 0.6)
    local bar = img(p, "bw_hud_t8_healthbar", 0, 1, 124, 213.5, -46, -41)
    local hp = text(p, 0, 1, 99, 122, -49, -38, 10, 2, WHITE)
    local sds, P = scoreDs(), playerDs()
    local function upd()
      sds, P = sds or scoreDs(), P or playerDs()
      if sds then setText(score, digitsOf(sds:GetValue(ctrl))) end
      if P then
        local h, mx = num(P.health, ctrl), num(P.maxHealth, ctrl)
        local f = mx > 0 and math.max(0, math.min(1, h / mx)) or 1
        place(bar, 0, 1, 124, 124 + 89.5 * f, -46, -41)
        bar:SetRGB(f <= 0.25 and C(1, 0, 0) or WHITE, 0)
        setText(hp, mx > 0 and math.floor(h + 0.5) or "")
      end
    end
    subscribe(p, ctrl, sds, upd)
    if P then subscribe(p, ctrl, P.health, upd); subscribe(p, ctrl, P.maxHealth, upd) end
    pcall(upd)
    return upd
  end

  -- T8AmmoWidget/T8AmmoContainer + T8AmmoInfo: same plate bottom-right, clip over stock with a divider, weapon name
  local function buildAmmo(p, ctrl)
    local g = LUI.UIElement.new()
    g:SetAnchorsAndPosition(0, 0, 0, 0, 0, 0, 0, 0)
    p:addElement(g)
    img(g, "bw_hud_t8_bg_glow", 1, 1, -237, -25.5, -96, -23, nil, 0.5)
    img(g, "bw_hud_t8_bg", 1, 1, -237, -25.5, -96, -23)
    img(g, "bw_hud_t8_white", 1, 1, -83, -41, -51.5, -50.5, WHITE, 0.8)
    local clip = text(g, 1, 1, -108, -16, -80, -52, 28, 1, WHITE)
    local stock = text(g, 1, 1, -108, -16, -49, -36, 12, 1, WHITE)
    local name = text(g, 1, 1, -235, -110, -82, -70, 10, 0, WHITE)
    local W, lds = weaponDs(), weaponLabelDs()
    local function upd()
      W, lds = W or weaponDs(), lds or weaponLabelDs()
      if not W then return end
      local okN, ref = pcall(function() return W.name:GetValue(ctrl) end)
      local none = okN and rawget(G, "WEAPON") and ref == WEAPON.none
      g:SetAlpha(none and 0 or 1, 0)
      if none then return end
      local right, left = num(W.clipAmmoRightDisplay, ctrl), num(W.clipAmmoLeftDisplay, ctrl)
      local stk, mx = num(W.stockAmmoCount, ctrl), num(W.clipAmmoMax, ctrl)
      local okF, fed = pcall(function() return W.ammoFeedFromStock:GetValue(ctrl) end)
      fed = okF and fed and fed ~= 0
      local c = right
      if fed then c, stk = right + left + stk, 0 end
      local shown = (left > 0 and not fed) and (left .. " | " .. right) or tostring(c)
      local low = c == 0 or (mx > 0 and c <= math.ceil(mx / 4))
      setText(clip, shown)
      clip:SetRGB(low and LOWRED or WHITE, 0)
      setText(stock, fed and "" or stk)
      stock:SetRGB(stk == 0 and LOWRED or WHITE, 0)
      if lds then
        local okL, lab = pcall(function() return lds:GetValue(ctrl) end)
        if okL and lab ~= nil then setText(name, tostring(lab):upper()) end
      end
    end
    if W then
      for _, k in ipairs({ "clipAmmoRightDisplay", "clipAmmoLeftDisplay", "stockAmmoCount", "clipAmmoMax", "ammoFeedFromStock", "name" }) do
        local ok, ds = pcall(function() return W[k] end)
        if ok then subscribe(p, ctrl, ds, upd) end
      end
    end
    subscribe(p, ctrl, lds, upd)
    pcall(upd)
    return upd
  end

  -- Round: the factory T8 HUD keeps the round counter top-left; drawn as the BO4 blood-red number
  local function buildRound(p, ctrl)
    local shadow = text(p, 0, 0, 30, 220, 20, 92, 64, 0, C(0, 0, 0))
    shadow:SetAlpha(0.6, 0)
    local n = text(p, 0, 0, 28, 218, 18, 90, 64, 0, ROUNDRED)
    local ds, prev = roundDs(), nil
    local function upd()
      ds = ds or roundDs()
      if not ds then return end
      local v = num(ds, ctrl)
      if v == prev then return end
      prev = v
      local s = v > 0 and tostring(v) or ""
      setText(n, s); setText(shadow, s)
    end
    subscribe(p, ctrl, ds, upd)
    pcall(upd)
    return upd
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
    local ups = {}
    for _, f in ipairs({ { "round", buildRound }, { "score", buildScore }, { "ammo", buildAmmo } }) do
      local ok, r = pcall(f[2], root, ctrl)
      if ok then ups[#ups + 1] = r else log(f[1] .. " err " .. tostring(r)) end
    end
    step = function() for _, u in ipairs(ups) do if type(u) == "function" then pcall(u) end end end
    startLoop(root, ctrl, step, log)
    log("theme built")
    -- 11-29 QoL: zombies-left counter in this theme's look (mods/blackwing_menu/lua/blackwing_qol_post.lua)
    pcall(function() local Q = rawget(_G, "BLACKWING_QOL"); if type(Q) == "table" and type(Q.themeBuilt) == "function" then Q.themeBuilt("t8", root, ctrl) end end)
    return root
  end

  local okT, eT = pcall(function()
    KRONOS.hud.registerTheme({
      id = 990804,
      refHex = "f6dcf648f70dc2bd",
      name = "BLACK OPS 4",
      desc = "Black Ops 4 zombies HUD: blood-red round number, player card and ammo.",
      preview = "bw_hud_t8_preview",
      gumColor = 10490910,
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
