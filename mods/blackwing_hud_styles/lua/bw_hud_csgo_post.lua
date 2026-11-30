-- Blackwing HUD style "csgo": Counter-Strike: Global Offensive style zombies HUD (port of BO3 CSGOHud_zm_factory).
-- Kronos HUD theme "CS:GO": pick it in the game's HUD option. Self-contained, no new globals.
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
  local STYLE = "csgo"
  local S = 1.5 -- BO3 720p layout -> BO7 1080p
  local CL = rawget(G, "CLUA")
  local hashName = rawget(G, "xhash") or rawget(G, "PushXHash") or (type(CL) == "table" and CL.PushXHash)
  local hashDvar = rawget(G, "xhashdvar") or rawget(G, "PushXHashDvar") or (type(CL) == "table" and CL.PushXHashDvar)
  local hashAsset = rawget(G, "xhashasset") or (type(CL) == "table" and CL.PushXHashAsset)

  local function log(s)
    local K = rawget(G, "KRONOS")
    if type(K) == "table" and type(K.log) == "function" then pcall(K.log, "hud csgo: " .. tostring(s)) end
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
    return K.H(k)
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
    local ok, g = pcall(f)
    if not ok or g == nil then return true end
    return tostring(g):lower():find("zm", 1, true) ~= nil
  end

  local function getScreen()
    local lui = rawget(G, "LUI")
    local getRoot = field(lui, "GetRoot")
    if type(getRoot) == "function" then
      local ok, r = pcall(getRoot)
      if ok and r ~= nil then return r end
    end
    local pr = field(lui, "primaryRoot")
    if pr ~= nil then return pr end
    local roots = field(lui, "UIRoot")
    local get = field(roots, "GetRootForControllerIndex")
    if type(get) ~= "function" then return nil end
    local ok, e = pcall(get, 0)
    if not ok or e == nil then return nil end
    for _ = 1, 16 do
      local okp, up = pcall(function() return e:getParent() end)
      if not okp or up == nil or up == e then break end
      e = up
    end
    return e
  end

  local function getMat(name) return lazyMat(name) end

  local function makeFont()
    local fonts = rawget(G, "FONT_HANDLE")
    return field(fonts, "PrimaryBold") or field(fonts, "TertiaryMedium") or field(fonts, "SecondaryRegular")
  end

  local function C(r, g, b) return math.floor(r * 255 + 0.5) * 65536 + math.floor(g * 255 + 0.5) * 256 + math.floor(b * 255 + 0.5) end
  local TXT, RED, BLACK, DARK = C(0.9, 0.9, 0.9), C(1, 0.11, 0.11), 0, C(0.11, 0.11, 0.11)
  local AMMO_RED = C(1, 0.22, 0.22)

  -- BO3 coords (720p). right = anchored to right edge, bottom = anchored to bottom edge.
  local function place(e, l, r, t, b, right, bottom)
    local la, ra = 0, 1
    if right then la, ra = 1, 0 end
    local ta, ba = 0, 1
    if bottom then ta, ba = 1, 0 end
    e:SetAnchorsAndPosition(la, ra, ta, ba, l * S, r * S, t * S, b * S)
  end

  local function rect(p, rgb, a, l, r, t, b, right, bottom)
    local e = LUI.UIImage.new()
    place(e, l, r, t, b, right, bottom)
    pic(e, "bw_hud_h1_white") -- solid colour boxes need a white picture, like bo3_hud's soe_white
    e:SetRGB(rgb, 0)
    e:SetAlpha(a, 0)
    p:addElement(e)
    return e
  end

  local function picture(p, name, l, r, t, b, right, bottom)
    local e = LUI.UIImage.new()
    place(e, l, r, t, b, right, bottom)
    pic(e, name)
    e:SetRGB(TXT, 0)
    p:addElement(e)
    return e
  end

  local function text(p, font, align, l, r, t, b, right, bottom, size)
    local e = newText()
    place(e, l, r, t, b, right, bottom)
    if font then pcall(function() e:SetFont(font) end) end
    pcall(function() e:SetFontSize((size or (b - t)) * S) end)
    pcall(function() e:SetAlignment(align) end)
    e:SetRGB(TXT, 0)
    pcall(function() e:setText("") end)
    p:addElement(e)
    local last
    return {
      e = e,
      set = function(s, rgb)
        s = tostring(s)
        if s ~= last then last = s; pcall(function() e:setText(s) end) end
        if rgb then e:SetRGB(rgb, 0) end
      end,
    }
  end

  local function num(ds, ctrl)
    if not ds then return nil end
    local ok, v = pcall(function() return ds:GetValue(ctrl) end)
    if not ok then return nil end
    local n = tonumber(v)
    if n == nil and type(v) == "string" then n = tonumber((v:gsub("[^%d%-%.]", ""))) end
    if n == nil or n ~= n or n == math.huge or n == -math.huge then return nil end
    return n
  end

  -- data sources (same ones the bo3_hud kit uses)
  local function sources()
    local D, HD = rawget(G, "DataSources"), rawget(G, "_DataSources")
    local s = {}
    pcall(function() s.health = D.inGame.player.health end)
    pcall(function() s.maxHealth = D.inGame.player.maxHealth end)
    pcall(function() s.armor = D.inGame.ZM.health.armor end)
    pcall(function() s.armorLevel = D.inGame.ZM.health.armor.level end)
    pcall(function() s.score = HD[H("95ee2f82995715a1")][H("75a5fb9b890ad416")][H("bdf0226c0a2dac34")] end)
    pcall(function() s.round = HD[H("08f73707b5922e00")][H("95ee2f82995715a1")][H("6e99a8003d10ccb8")][H("20fb205381cdb07d")] end)
    pcall(function()
      local W = D.alwaysLoaded.player.currentWeapon
      s.clipR, s.clipL, s.stock, s.clipMax, s.feed, s.weapon = W.clipAmmoRightDisplay, W.clipAmmoLeftDisplay,
        W.stockAmmoCount, W.clipAmmoMax, W.ammoFeedFromStock, W.name
    end)
    return s
  end

  local ARMOR_FULL = { [1] = 0.4167 }

  local function build(scr, ctrl)
    local font = makeFont()
    local p = LUI.UIElement.new()
    pcall(function() p:SetHandleMouse(false) end)
    pcall(function() p:setPriority(850) end)
    p:SetAnchorsAndPosition(0, 0, 0, 0, 0, 0, 0, 0)
    p.id = "bw_hud_csgo"
    scr:addElement(p)
    local o = { panel = p }

    -- bottom left: health + armor (CSGOSelfScore)
    rect(p, BLACK, 0.2, 0, 290, -35, 0, false, true)
    picture(p, "bw_hud_csgo_health", 19.5, 32, -24, -11.5, false, true)
    o.hpText = text(p, font, 1, 32, 82.5, -30, -4, false, true, 26)
    rect(p, DARK, 0.25, 82.5, 137, -21, -13, false, true)
    o.hpBar = rect(p, TXT, 1, 82.5, 137, -21, -13, false, true)
    o.armorIcon = picture(p, "bw_hud_csgo_shield", 157.5, 170, -24, -11.5, false, true)
    o.arText = text(p, font, 1, 170, 220.5, -30, -4, false, true, 26)
    rect(p, DARK, 0.25, 220.5, 275, -21, -13, false, true)
    o.arBar = rect(p, TXT, 1, 220.5, 275, -21, -13, false, true)

    -- money (CSGOSelfScore ScoreBG / ScoreText)
    rect(p, BLACK, 0.2, 0, 110, 234.5, 265.5)
    o.score = text(p, font, 0, 20, 200, 239, 261, false, false, 22)

    -- top centre: round (CSGORound)
    o.roundBg = rect(p, BLACK, 0.5, 612, 668, 20, 38)
    o.round = text(p, font, 1, 611, 669, 20, 38, false, false, 18)

    -- bottom right: ammo (CSGOAmmoContainer / CSGOAmmoInfo)
    o.ammoBg = rect(p, BLACK, 0.2, -290, 0, -35, 0, true, true)
    o.clip = text(p, font, 2, -200, -97, -32, -3, true, true, 29)
    o.stock = text(p, font, 0, -96, -30, -23, -6, true, true, 17)
    o.bullet = picture(p, "bw_hud_csgo_bullet", -28, -16, -24, -8, true, true)

    o.ds = sources()
    o.ctrl = ctrl
    return o
  end

  local function setFill(bar, f, l, r)
    f = math.max(0, math.min(1, f))
    place(bar, l, l + (r - l) * f, -21, -13, false, true)
    bar:SetAlpha(f > 0 and 1 or 0, 0)
  end

  local function update(o)
    if not (o.ds and o.ds.round and o.ds.score and o.ds.weapon) then o.ds = sources() end
    local d, c = o.ds, o.ctrl
    -- health
    local hp, mx = num(d.health, c), num(d.maxHealth, c)
    if hp and mx and mx > 0 then
      local f = hp / mx
      o.hpText.set(math.max(0, math.floor(f * 100 + 0.5)))
      setFill(o.hpBar, f, 82.5, 137)
      o.hpBar:SetRGB(f <= 0.25 and RED or TXT, 0)
    end
    -- armor
    local a, lvl = num(d.armor, c), num(d.armorLevel, c)
    if a then
      lvl = math.max(0, math.floor(lvl or 1))
      local full = ARMOR_FULL[lvl] or 1
      local f = lvl > 0 and math.max(0, math.min(1, a / full)) or 0
      o.arText.set(math.floor(f * 100 + 0.5))
      setFill(o.arBar, f, 220.5, 275)
      o.arBar:SetRGB(f <= 0.25 and RED or TXT, 0)
    else
      o.arText.set("0")
      o.arBar:SetAlpha(0, 0)
    end
    -- money
    local sc = num(d.score, c)
    if sc then o.score.set("$" .. tostring(math.floor(sc))) end
    -- round
    local rn = num(d.round, c)
    if rn then
      o.round.set(rn > 0 and tostring(math.floor(rn)) or "")
      o.roundBg:SetAlpha(rn > 0 and 0.5 or 0, 0)
    end
    -- ammo
    local okNone, none = pcall(function()
      local W = rawget(G, "WEAPON")
      return W and d.weapon and d.weapon:GetValue(c) == W.none
    end)
    local right, left, st = num(d.clipR, c) or 0, num(d.clipL, c) or 0, num(d.stock, c) or 0
    local okFed, fed = pcall(function() return d.feed and d.feed:GetValue(c) end)
    fed = okFed and fed and fed ~= 0 or false
    local hide = okNone and none or false
    local alpha = hide and 0 or 1
    o.clip.e:SetAlpha(alpha, 0)
    o.stock.e:SetAlpha(alpha, 0)
    o.bullet:SetAlpha(alpha, 0)
    if not hide then
      local clip = right + left
      if fed then clip, st = clip + st, 0 end
      local cm = num(d.clipMax, c) or 0
      local low = clip == 0 or (cm > 0 and clip <= math.ceil(cm / 4))
      local s = (left > 0 and not fed) and (tostring(left) .. " | " .. tostring(right)) or tostring(clip)
      o.clip.set(s, low and AMMO_RED or TXT)
      o.stock.set("/ " .. tostring(math.floor(st)))
    end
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
    local hud = build(root, ctrl)
    step = function() update(hud) end
    startLoop(root, ctrl, step, log)
    log("theme built")
    -- 11-29 QoL: zombies-left counter in this theme's look (mods/blackwing_menu/lua/blackwing_qol_post.lua)
    pcall(function() local Q = rawget(_G, "BLACKWING_QOL"); if type(Q) == "table" and type(Q.themeBuilt) == "function" then Q.themeBuilt("csgo", root, ctrl) end end)
    return root
  end

  local okT, eT = pcall(function()
    KRONOS.hud.registerTheme({
      id = 990811,
      refHex = "08404b462cccfe7a",
      name = "CS:GO",
      desc = "Counter-Strike: Global Offensive style HUD: health, armor, money, ammo.",
      preview = "bw_hud_csgo_preview",
      gumColor = 15124560,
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
