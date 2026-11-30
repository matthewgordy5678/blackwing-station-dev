-- Blackwing HUD Styles: h1 = Modern Warfare Remastered (ported from our BO3 H1Hud_zm_factory + H1* widgets,
-- Kronos HUD theme "MW REMASTERED": pick it in the game's HUD option. Self-contained, no new globals.
-- Layout is the BO3 1280x720 layout scaled x1.5 onto the 1920x1080 LUI root.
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
    if type(K) == "table" and type(K.log) == "function" then pcall(K.log, "hud h1: " .. tostring(s)) end
  end


  local function H(k)
    if type(K) == "table" and type(K.H) == "function" then
      local ok, v = pcall(K.H, k)
      if ok then return v end
    end
    return k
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

  local function findFn(tbl, name)
    for _, key in ipairs({ name, type(hashName) == "function" and hashName(name) or nil, type(hashName) == "function" and hashName(name:lower()) or nil }) do
      local ok, f = pcall(function() return tbl[key] end)
      if ok and type(f) == "function" then return key, f end
    end
    return nil, nil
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
    if type(K) ~= "table" or type(K.gametype) ~= "function" then return true end
    local ok, gt = pcall(K.gametype)
    if not ok or gt == nil then return true end
    gt = tostring(gt):lower()
    return gt:find("zm", 1, true) ~= nil or gt == ""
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
  local WHITE, BLACK = C(1, 1, 1), 0
  local RED = C(0.94, 0.21, 0.27)
  local HP_RGB, HP_LOSS, SHIELD_RGB = C(1, 1, 1), C(0.74, 0.31, 0.16), C(0, 0.47, 0.96)

  local function font()
    local f = rawget(G, "FONT_HANDLE")
    return field(f, "PrimaryBold") or field(f, "TertiaryMedium") or field(f, "SecondaryRegular")
  end

  local function img(parent, name, rgb, a, l, r, t, b)
    local e = LUI.UIImage.new()
    e:SetAnchorsAndPosition(0, 1, 0, 1, l, r, t, b)
    if name then pic(e, name) end
    e:SetRGB(rgb or WHITE, 0)
    e:SetAlpha(a or 1, 0)
    parent:addElement(e)
    return e
  end

  local function text(parent, fnt, size, rgb, align, l, r, t, b)
    local e = newText()
    e:SetAnchorsAndPosition(0, 1, 0, 1, l, r, t, b)
    if fnt then pcall(function() e:SetFont(fnt) end) end
    pcall(function() e:SetFontSize(size) end)
    pcall(function() e:SetAlignment(align) end)
    e:SetRGB(rgb or WHITE, 0)
    pcall(function() e:setText("") end)
    parent:addElement(e)
    return e
  end

  -- MWR text = white with a 1.5px black drop shadow (RoundsTextShadow / WaveCompletedShadow)
  local function shadowText(parent, fnt, size, rgb, align, l, r, t, b)
    local sh = text(parent, fnt, size, BLACK, align, l - 2, r - 2, t + 2, b + 2)
    local fg = text(parent, fnt, size, rgb, align, l, r, t, b)
    local o = { last = nil }
    function o.set(s, col)
      s = tostring(s or "")
      if s ~= o.last then
        o.last = s
        pcall(function() sh:setText(s) end)
        pcall(function() fg:setText(s) end)
      end
      if col and col ~= o.col then o.col = col; pcall(function() fg:SetRGB(col, 0) end) end
    end
    function o.alpha(a) pcall(function() sh:SetAlpha(a, 0) end); pcall(function() fg:SetAlpha(a, 0) end) end
    return o
  end

  local function getv(ds)
    if ds == nil then return nil end
    local ok, v = pcall(function() return ds:GetValue(0) end)
    if ok then return v end
    return nil
  end
  local function numv(ds) return tonumber(getv(ds)) or 0 end
  local function path(root, keys)
    local ok, v = pcall(function()
      local n = root
      for _, k in ipairs(keys) do n = n[H(k)] end
      return n
    end)
    return ok and v or nil
  end

  -- data sources (same nodes the working bo3_hud mod reads)
  local SRC = {}
  local function sources()
    local DS, PDS = rawget(G, "_DataSources"), rawget(G, "DataSources")
    SRC.round = SRC.round or path(DS, { "08f73707b5922e00", "95ee2f82995715a1", "6e99a8003d10ccb8", "20fb205381cdb07d" })
    SRC.score = SRC.score or path(DS, { "95ee2f82995715a1", "75a5fb9b890ad416", "bdf0226c0a2dac34" })
    SRC.wname = SRC.wname or path(DS, { "08a25107b54a1a2f", "4580fab03b7eb9c0", "a55a4e6de0bb623a", "455f116bf695c8f6" })
    SRC.leth = SRC.leth or path(DS, { "08a25107b54a1a2f", "4580fab03b7eb9c0", "3b7f64c7c967adef", "7f544678d77c8bf5", "8c7e9f83af1a970f" })
    SRC.tac = SRC.tac or path(DS, { "08a25107b54a1a2f", "4580fab03b7eb9c0", "3b7f64c7c967adef", "17cbb4a98618cd49", "8c7e9f83af1a970f" })
    if not SRC.W then pcall(function() SRC.W = PDS.alwaysLoaded.player.currentWeapon end) end
    if not SRC.P then pcall(function() SRC.P = PDS.inGame.player end) end
    if not SRC.armor then pcall(function() SRC.armor = PDS.inGame.ZM.health.armor end) end
  end


  -- build the MWR layout
  local V
  local function build(scr)
    local fnt = font()
    local p = LUI.UIElement.new()
    pcall(function() p:SetHandleMouse(false) end)
    pcall(function() p:setPriority(850) end)
    p:SetAnchorsAndPosition(0, 1, 0, 1, 0, 1920, 0, 1080)
    scr:addElement(p)
    local v = { panel = p }

    -- round (H1Round: big centred number top-left)
    v.round = shadowText(p, fnt, 72, WHITE, 1, 0, 150, 40, 130)

    -- score panel (H1SelfScore: blur box + black border 15..350 x -100..-15)
    img(p, "bw_hud_h1_panel", BLACK, 0.55, 22, 525, 930, 1058)
    img(p, "bw_hud_h1_border", BLACK, 0.9, 22, 525, 930, 942)
    img(p, "bw_hud_h1_border", BLACK, 0.9, 22, 525, 1046, 1058)
    v.score = shadowText(p, fnt, 48, WHITE, 0, 106, 520, 948, 1010)
    -- health + shield bars (HealthBG/Health/HealthLoss, ShieldBG/Shield)
    local bx0, bx1 = 104, 256
    img(p, "bw_hud_h1_white", BLACK, 0.5, bx0 - 2, bx1 + 2, 1018, 1028)
    v.hpLoss = img(p, "bw_hud_h1_white", HP_LOSS, 1, bx0, bx1, 1020, 1026)
    v.hp = img(p, "bw_hud_h1_white", HP_RGB, 1, bx0, bx1, 1020, 1026)
    v.shBG = img(p, "bw_hud_h1_white", BLACK, 0.5, bx0 - 2, bx1 + 2, 1030, 1040)
    v.sh = img(p, "bw_hud_h1_white", SHIELD_RGB, 1, bx0, bx1, 1032, 1038)
    v.bx0, v.bx1 = bx0, bx1
    v.hpShown = 1

    -- ammo panel (H1AmmoContainer: border at right -446..-111 x -100..-15)
    local ax0, ax1 = 1920 - 669, 1920 - 166
    v.ammoGroup = LUI.UIElement.new()
    v.ammoGroup:SetAnchorsAndPosition(0, 1, 0, 1, 0, 1920, 0, 1080)
    p:addElement(v.ammoGroup)
    local g = v.ammoGroup
    img(g, "bw_hud_h1_panel", BLACK, 0.55, ax0, ax1, 930, 1058)
    img(g, "bw_hud_h1_border", BLACK, 0.9, ax0, ax1, 930, 942)
    img(g, "bw_hud_h1_border", BLACK, 0.9, ax0, ax1, 1046, 1058)
    v.wname = shadowText(g, fnt, 26, WHITE, 2, ax0 + 10, ax1 - 150, 948, 980)
    v.stock = shadowText(g, fnt, 52, WHITE, 2, ax1 - 140, ax1 - 14, 960, 1030)
    -- ammo pips (H1AmmoInfo AmmoPips: one bar per round in the clip, right to left)
    v.pips = {}
    v.pipRight, v.pipTop = ax1 - 150, 990
    for k = 1, 60 do v.pips[k] = img(g, "bw_hud_h1_white", WHITE, 0, 0, 1, 0, 1) end
    v.clipText = shadowText(g, fnt, 22, WHITE, 2, ax0 + 10, ax1 - 150, 1012, 1040)

    -- lethal / tactical boxes (H1AmmoEquipment: small bordered boxes right of the ammo panel)
    local ex = ax1 + 10
    for idx, key in ipairs({ "leth", "tac" }) do
      local x = ex + (idx - 1) * 76
      img(g, "bw_hud_h1_panel", BLACK, 0.55, x, x + 68, 986, 1058)
      img(g, "bw_hud_h1_border", BLACK, 0.9, x, x + 68, 986, 990)
      v[key] = shadowText(g, fnt, 30, WHITE, 1, x, x + 68, 1004, 1044)
      v[key .. "Tag"] = shadowText(g, fnt, 14, C(0.8, 0.8, 0.8), 1, x, x + 68, 990, 1006)
      v[key .. "Tag"].set(key == "leth" and "LETHAL" or "TACTICAL")
    end
    return v
  end

  local function setBar(e, x0, x1, f, t, b)
    pcall(function() e:SetAnchorsAndPosition(0, 1, 0, 1, x0, x0 + (x1 - x0) * math.max(0, math.min(1, f)), t, b) end)
  end

  local function update(v)
    sources()
    local rnd = numv(SRC.round)
    v.round.set(rnd > 0 and tostring(math.floor(rnd)) or "")

    local sc = getv(SRC.score)
    if sc ~= nil then v.score.set((tostring(sc):match("(%d[%d,]*)%s*$")) or tostring(sc)) end

    local P = SRC.P
    if P then
      local hp, mx = numv(P.health), numv(P.maxHealth)
      local f = mx > 0 and hp / mx or 1
      setBar(v.hp, v.bx0, v.bx1, f, 1020, 1026)
      -- HealthLoss trails behind the real bar
      if f < v.hpShown then v.hpShown = math.max(f, v.hpShown - 0.02) else v.hpShown = f end
      setBar(v.hpLoss, v.bx0, v.bx1, v.hpShown, 1020, 1026)
    end
    local A = SRC.armor
    local lvl = A and numv(A.level) or 0
    local ar = A and numv(A) or 0
    local on = lvl > 0
    pcall(function() v.shBG:SetAlpha(on and 0.5 or 0, 0) end)
    pcall(function() v.sh:SetAlpha(on and 1 or 0, 0) end)
    if on then setBar(v.sh, v.bx0, v.bx1, math.min(1, ar / ((lvl == 1) and 0.4167 or 1)), 1032, 1038) end

    local W = SRC.W
    if W then
      local ref = getv(W.name)
      local none = ref == nil or (rawget(G, "WEAPON") and ref == WEAPON.none)
      pcall(function() v.ammoGroup:SetAlpha(none and 0 or 1, 0) end)
      if not none then
        local right, left = numv(W.clipAmmoRightDisplay), numv(W.clipAmmoLeftDisplay)
        local clip, st = right + left, numv(W.stockAmmoCount)
        if getv(W.ammoFeedFromStock) then clip, st = clip + st, 0 end
        local mx = math.max(numv(W.clipAmmoMax), clip)
        v.stock.set(tostring(math.floor(st)), st == 0 and RED or WHITE)
        local low = clip == 0 or (mx > 0 and clip <= math.ceil(mx / 4))
        v.clipText.set(tostring(math.floor(clip)) .. " / " .. tostring(math.floor(mx)), low and RED or WHITE)
        -- pips: up to 60, 2 rows of 30 when the mag is big
        local n = math.min(60, math.floor(mx))
        local perRow = n > 30 and 30 or math.max(n, 1)
        local pw = math.min(10, math.floor(300 / perRow))
        local key = n .. ":" .. math.floor(clip) .. ":" .. tostring(low)
        if key ~= v.pipKey then
          v.pipKey = key
          for k = 1, 60 do
            local e = v.pips[k]
            if k <= n then
              local row, col = math.floor((k - 1) / perRow), (k - 1) % perRow
              local x1 = v.pipRight - col * pw
              local y0 = v.pipTop + row * 12
              pcall(function() e:SetAnchorsAndPosition(0, 1, 0, 1, x1 - pw + 2, x1, y0, y0 + 10) end)
              local full = k <= clip
              pcall(function() e:SetRGB(low and RED or WHITE, 0) end)
              pcall(function() e:SetAlpha(full and 1 or 0.2, 0) end)
            else
              pcall(function() e:SetAlpha(0, 0) end)
            end
          end
        end
      end
    end
    local nm = getv(SRC.wname)
    if nm ~= nil then v.wname.set(nm) end
    v.leth.set(tostring(math.floor(numv(SRC.leth))))
    v.tac.set(tostring(math.floor(numv(SRC.tac))))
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
    for k in pairs(SRC) do SRC[k] = nil end -- data nodes are looked up again for every new HUD
    local v = build(root)
    step = function() update(v) end
    startLoop(root, ctrl, step, log)
    log("theme built")
    -- 11-29 QoL: zombies-left counter in this theme's look (mods/blackwing_menu/lua/blackwing_qol_post.lua)
    pcall(function() local Q = rawget(_G, "BLACKWING_QOL"); if type(Q) == "table" and type(Q.themeBuilt) == "function" then Q.themeBuilt("h1", root, ctrl) end end)
    return root
  end

  local okT, eT = pcall(function()
    KRONOS.hud.registerTheme({
      id = 990810,
      refHex = "11fa9d4cea7a5066",
      name = "MW REMASTERED",
      desc = "Modern Warfare Remastered style HUD: bordered panels and bullet pips.",
      preview = "bw_hud_h1_preview",
      gumColor = 16777215,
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
