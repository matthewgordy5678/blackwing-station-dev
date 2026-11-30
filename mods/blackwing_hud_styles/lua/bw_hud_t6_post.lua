-- Blackwing HUD Styles: t6 (Black Ops 2 zombies look) for BO7 Kronos.
-- Kronos HUD theme "BLACK OPS 2": pick it in the game's HUD option. Self-contained, no new globals.
-- Drawn: red chalk round tallies (1-10, then a red number), points under a soft bar with "+N" pop-ups,
-- dark red ammo corner with clip / stock (red when low), weapon name and grenade pips.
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
  local STYLE = "t6"
  local CL = rawget(G, "CLUA")
  local hashName = rawget(G, "xhash") or rawget(G, "PushXHash") or (type(CL) == "table" and CL.PushXHash)
  local hashDvar = rawget(G, "xhashdvar") or rawget(G, "PushXHashDvar") or (type(CL) == "table" and CL.PushXHashDvar)
  local hashAsset = rawget(G, "xhashasset") or (type(CL) == "table" and CL.PushXHashAsset)
  local S = 1.5 -- authored in 1280x720 units, the screen is 1920x1080

  local function log(s)
    local K = rawget(G, "KRONOS")
    if type(K) == "table" and type(K.log) == "function" then pcall(K.log, "hud t6: " .. tostring(s)) end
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

  -- hex hash key the way the bo3_hud kit reads them (KRONOS.H), with xhash as fallback
  local function HX(k)
    local K = rawget(G, "KRONOS")
    if type(K) == "table" and type(K.H) == "function" then
      local ok, v = pcall(K.H, k)
      if ok and v ~= nil then return v end
    end
    if type(hashName) == "function" then
      local ok, v = pcall(hashName, "0x" .. k)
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
      if ok and v ~= nil then return tostring(v) end
    end
    return def
  end

  local function inMatch()
    local f = field(rawget(G, "Engine"), "InFrontend")
    if type(f) ~= "function" then return false end
    local ok, v = pcall(f)
    return ok and v == false
  end

  local function getScreen()
    local getRoot = field(LUI, "GetRoot")
    if type(getRoot) == "function" then
      local ok, r = pcall(getRoot)
      if ok and r ~= nil then return r end
    end
    return field(LUI, "primaryRoot")
  end

  local function mat(n) return lazyMat(n) end -- failed lookups are not cached (pictures load late)

  local function C(r, g, b) return math.floor(r * 255 + 0.5) * 65536 + math.floor(g * 255 + 0.5) * 256 + math.floor(b * 255 + 0.5) end
  local RED, WHITE, YELLOW, BLOOD = C(0.72, 0.03, 0.03), C(1, 1, 1), C(1, 0.86, 0.2), C(0.21, 0, 0)

  -- anchor helpers (1280 units). corner: "bl" bottom-left, "br" bottom-right
  local function place(e, corner, l, r, t, b)
    local lf, rf = 0, 1
    if corner == "br" then lf, rf = 1, 0 end
    e:SetAnchorsAndPosition(lf, rf, 1, 0, l * S, r * S, t * S, b * S)
  end
  local function inner(e, l, r, t, b)
    e:SetAnchorsAndPosition(0, 1, 0, 1, l * S, r * S, t * S, b * S)
  end
  local function image(parent, name, rgb, a)
    local e = LUI.UIImage.new()
    pic(e, name)
    if rgb then e:SetRGB(rgb, 0) end
    e:SetAlpha(a or 1, 0)
    parent:addElement(e)
    return e
  end
  local function font()
    local fonts = rawget(G, "FONT_HANDLE")
    return field(fonts, "PrimaryBold") or field(fonts, "TertiaryMedium") or field(fonts, "SecondaryRegular")
  end
  local function text(parent, size, rgb, align)
    local e = newText()
    local f = font()
    if f then pcall(function() e:SetFont(f) end) end
    pcall(function() e:SetFontSize(size * S) end)
    pcall(function() e:SetAlignment(align) end)
    e:SetRGB(rgb, 0)
    pcall(function() e:setText("") end)
    parent:addElement(e)
    return e
  end
  local function setText(e, s) pcall(function() e:setText(tostring(s)) end) end

  -- data sources (same keys the bo3_hud kit uses)
  local function ds(...)
    local t = rawget(G, "_DataSources")
    for _, k in ipairs({ ... }) do
      if t == nil then return nil end
      local key = HX(k)
      if key == nil then return nil end
      local ok, v = pcall(function() return t[key] end)
      t = ok and v or nil
    end
    return t
  end
  local function val(d)
    if not d then return nil end
    local ok, v = pcall(function() return d:GetValue(0) end)
    return ok and v or nil
  end
  local function num(d) return tonumber(val(d)) or 0 end
  local function digitsOf(v)
    local s = tostring(v or "")
    return s:match("(%d[%d,]*)%s*$") or s
  end
  local function weaponDs()
    local ok, w = pcall(function() return DataSources.alwaysLoaded.player.currentWeapon end)
    return ok and w or nil
  end

  local T = { root = nil, on = false, hidden = {}, hiddenList = {}, scanWait = 0, loggedIds = {}, lastScore = nil }


  local function build(scr)
    local root = LUI.UIElement.new()
    root.id = "bw_hud_t6_root"
    root:SetAnchorsAndPosition(0, 0, 0, 0, 0, 0, 0, 0)
    pcall(function() root:SetHandleMouse(false) end)
    scr:addElement(root)
    local U = { root = root }

    -- round: chalk tallies bottom-left (two groups of five), red number past 10
    local rnd = LUI.UIElement.new()
    place(rnd, "bl", 24, 224, -110, -20)
    root:addElement(rnd)
    U.tally = {}
    for g = 1, 2 do
      local e = image(rnd, "bw_hud_t6_tally_5", RED, 0)
      inner(e, (g - 1) * 84, (g - 1) * 84 + 80, 6, 86)
      U.tally[g] = e
    end
    U.roundNum = text(rnd, 64, RED, 0)
    inner(U.roundNum, 0, 200, 10, 86)

    -- points: bottom-right above the ammo corner
    local sc = LUI.UIElement.new()
    place(sc, "br", -230, -20, -168, -138)
    root:addElement(sc)
    local bar = image(sc, "bw_hud_t6_score_bar", C(0.95, 0.95, 0.95), 0.22)
    inner(bar, 0, 210, 0, 30)
    U.score = text(sc, 22, WHITE, 2)
    inner(U.score, 0, 204, 4, 28)
    U.pops = {}
    for i = 1, 6 do
      local p = text(sc, 18, YELLOW, 0)
      inner(p, 214, 300, 6, 26)
      p:SetAlpha(0, 0)
      U.pops[i] = p
    end
    U.popNext = 0

    -- ammo corner
    local am = LUI.UIElement.new()
    place(am, "br", -300, 0, -140, 10)
    root:addElement(am)
    local bg = image(am, "bw_hud_t6_ammo_bg", nil, 1)
    inner(bg, 0, 300, 0, 150)
    U.wname = text(am, 16, WHITE, 2)
    inner(U.wname, 20, 280, 50, 68)
    U.ammo = text(am, 30, WHITE, 2)
    inner(U.ammo, 20, 280, 72, 106)
    U.leth, U.tac = {}, {}
    for i = 1, 4 do
      local l = image(am, "bw_hud_t6_white", C(0.85, 0.85, 0.85), 0)
      inner(l, 280 - i * 10, 280 - i * 10 + 7, 112, 120)
      U.leth[i] = l
      local t = image(am, "bw_hud_t6_white", C(0.55, 0.75, 1), 0)
      inner(t, 180 - i * 10, 180 - i * 10 + 7, 112, 120)
      U.tac[i] = t
    end
    local ok = pcall(function() local d = image(am, "bw_hud_t6_white", BLOOD, 0.6); inner(d, 0, 300, 146, 150) end)
    if not ok then log("trim skipped") end
    return U
  end

  local function popup(U, delta)
    U.popNext = U.popNext % #U.pops + 1
    local p = U.pops[U.popNext]
    local y = 6 + (U.popNext % 3) * 4
    setText(p, (delta > 0 and "+" or "") .. tostring(delta))
    p:SetRGB(delta > 0 and YELLOW or RED, 0)
    inner(p, 214, 300, y, y + 20)
    p:SetAlpha(1, 0)
    pcall(function()
      p:SetAnchorsAndPosition(0, 1, 0, 1, 254 * S, 340 * S, (y - 40) * S, (y - 20) * S, 900, LUI.EASING.linear)
      p:SetAlpha(0, 900, LUI.EASING.linear)
    end)
  end

  local DS_ROUND = { "08f73707b5922e00", "95ee2f82995715a1", "6e99a8003d10ccb8", "20fb205381cdb07d" }
  local DS_SCORE = { "95ee2f82995715a1", "75a5fb9b890ad416", "bdf0226c0a2dac34" }
  local DS_LABEL = { "08a25107b54a1a2f", "4580fab03b7eb9c0", "a55a4e6de0bb623a", "455f116bf695c8f6" }
  local DS_OFF = { "08a25107b54a1a2f", "4580fab03b7eb9c0", "3b7f64c7c967adef" }

  local function refresh(U)
    -- round
    local r = math.floor(num(ds(DS_ROUND[1], DS_ROUND[2], DS_ROUND[3], DS_ROUND[4])))
    if r ~= U.lastRound then
      U.lastRound = r
      local tallies = r >= 1 and r <= 10
      for g = 1, 2 do
        local n = r - (g - 1) * 5
        local e = U.tally[g]
        if tallies and n >= 1 then
          pic(e, "bw_hud_t6_tally_" .. tostring(math.min(n, 5)))
          e:SetAlpha(1, 0)
        else
          e:SetAlpha(0, 0)
        end
      end
      setText(U.roundNum, (r > 10) and tostring(r) or "")
    end
    -- points
    local sv = val(ds(DS_SCORE[1], DS_SCORE[2], DS_SCORE[3]))
    if sv ~= nil then
      local s = digitsOf(sv)
      if s ~= U.lastScoreText then U.lastScoreText = s; setText(U.score, s) end
      local n = tonumber((s:gsub(",", "")))
      if n and U.lastScore and n ~= U.lastScore and U.armed then pcall(popup, U, n - U.lastScore) end
      if n then U.lastScore = n end
    end
    -- ammo
    local W = weaponDs()
    if W then
      local ref = val(W.name)
      local none = ref == nil or (rawget(G, "WEAPON") and ref == WEAPON.none)
      local label = val(ds(DS_LABEL[1], DS_LABEL[2], DS_LABEL[3], DS_LABEL[4]))
      if label ~= U.lastLabel then U.lastLabel = label; setText(U.wname, label and tostring(label) or "") end
      local right, left, st = num(W.clipAmmoRightDisplay), num(W.clipAmmoLeftDisplay), num(W.stockAmmoCount)
      local fed = val(W.ammoFeedFromStock)
      local mx = num(W.clipAmmoMax)
      local s
      if none then
        s = ""
      elseif fed == true or fed == 1 then
        s = tostring(right + left + st)
      elseif left > 0 then
        s = tostring(left) .. " | " .. tostring(right) .. "/" .. tostring(st)
      else
        s = tostring(right) .. "/" .. tostring(st)
      end
      if s ~= U.lastAmmo then U.lastAmmo = s; setText(U.ammo, s) end
      local active = right + left
      local low = not none and (active == 0 or (mx > 0 and active <= math.ceil(mx / 4)))
      if low ~= U.lastLow then U.lastLow = low; U.ammo:SetRGB(low and C(1, 0.15, 0.15) or WHITE, 0) end
    end
    -- grenade pips
    local leth = num(ds(DS_OFF[1], DS_OFF[2], DS_OFF[3], "7f544678d77c8bf5", "8c7e9f83af1a970f"))
    local tac = num(ds(DS_OFF[1], DS_OFF[2], DS_OFF[3], "17cbb4a98618cd49", "8c7e9f83af1a970f"))
    for i = 1, 4 do
      U.leth[i]:SetAlpha(i <= leth and 0.9 or 0, 0)
      U.tac[i]:SetAlpha(i <= tac and 0.9 or 0, 0)
    end
  end

  local function isZombies()
    local K = rawget(G, "KRONOS")
    if type(K) == "table" and type(K.gametype) == "function" then
      local ok, gt = pcall(K.gametype)
      if ok and type(gt) == "string" and gt:lower():find("^zm") then return true end
    end
    return num(ds(DS_ROUND[1], DS_ROUND[2], DS_ROUND[3], DS_ROUND[4])) > 0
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
    local U = build(root)
    pcall(function() U.root:Wait(2500).onComplete = function() U.armed = true end end)
    step = function() refresh(U) end
    startLoop(root, ctrl, step, log)
    log("theme built")
    -- 11-29 QoL: zombies-left counter in this theme's look (mods/blackwing_menu/lua/blackwing_qol_post.lua)
    pcall(function() local Q = rawget(_G, "BLACKWING_QOL"); if type(Q) == "table" and type(Q.themeBuilt) == "function" then Q.themeBuilt("t6", root, ctrl) end end)
    return root
  end

  local okT, eT = pcall(function()
    KRONOS.hud.registerTheme({
      id = 990803,
      refHex = "ba2277e1be59a9b8",
      name = "BLACK OPS 2",
      desc = "Black Ops 2 zombies HUD: chalk tallies, score bar, ammo and grenade pips.",
      preview = "bw_hud_t6_preview",
      gumColor = 11538448,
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
