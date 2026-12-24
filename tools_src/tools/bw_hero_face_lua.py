"""The picture of the picked operator at the bottom left of the screen and in the scorecard (mod bw_hero_face, rev 7 of thread d902dbdf,
staged/operator_slots_1223). OLD = the build it replaces; a file that is neither is somebody's own work and stays."""
OLD = {'920efe3e10ad565489b7be1aa726fb9f575b920edc320b1b746095230e5d3f02'}
TEXT = r'''-- bw_hero_face REV 7 (2026-12-23, claude_2): the picked operator's own picture in BO7's HUD instead of the Call of Duty operator.
-- OFFLINE TESTED ONLY (test_slots.py), never run in BO7. Display only; the BO7 loadout is not changed. Needs blackwing_menu.
-- Why rev 5 did nothing: it searched the screen for the picture of OPERATOR.GetIcon(operatorRef) with pairs(), but screen elements
-- are userdata (pairs never works on them), and BO7's in-match lists use another picture: OPERATOR.GetSkinIcon(skin of the client).
-- Rev 7 does not search the screen. Three layers, each switched by a dvar (1 = on, default):
--   bw_hero_face_answer  BO7 asks OPERATOR.GetSkinIcon / GetIcon for MY operator in a match -> it gets our picture
--   bw_hero_face_score   the scorecard row that is me -> its operator_icon is set to our picture after BO7 fills the row
--   bw_hero_face_cover   our picture is drawn exactly over the portrait at the bottom left (same way as the Blackwing hero card,
--                        which is known to work). Place measured in the owner's video of 12-23 09:55; move it with
--                        bw_hero_face_pos "left right top bottom" (1920 x 1080 units).
-- bw_hero_face 0 = all off. Only the local player's own operator is changed: other players' rows stay as BO7 fills them.
do
  local G = _G
  local old = rawget(G, "BLACKWING_HERO_FACE")
  if type(old) == "table" and old.alive then
    old.alive = false
    if old.drop then pcall(old.drop) end
  end
  local F = { alive = true, rev = 7, ms = 0, everyMs = 500, lines = 0, answers = 0, rows = 0, wraps = {} }
  rawset(G, "BLACKWING_HERO_FACE", F)

  local CTRL = 0
  local POS = { 51, 133, 966, 1058 }
  local GET_ICON, GET_SKIN_ICON = "b921894f90835216", "e6b881a971cf2d1b"       -- OPERATOR.*
  local FILL_ROW, ROW_ICON = "80ded9d1a01f2bed", "0ed864360df10173"             -- SCOREBOARD.*, row.operator_icon
  local CLIENT_SKIN, LOCAL_CLIENT = "c306f4978c9e5b8c", "e51cb5c434c63793"      -- Game.*
  local CL = rawget(G, "CLUA")
  local hashName = rawget(G, "xhash") or rawget(G, "PushXHash") or (type(CL) == "table" and CL.PushXHash)
  local hashDvar = rawget(G, "xhashdvar") or rawget(G, "PushXHashDvar") or (type(CL) == "table" and CL.PushXHashDvar)
  local hashAsset = rawget(G, "xhashasset") or (type(CL) == "table" and CL.PushXHashAsset)

  local function log(s)
    if F.lines >= 60 then return end
    F.lines = F.lines + 1
    local K = rawget(G, "KRONOS")
    if type(K) == "table" and type(K.log) == "function" then pcall(K.log, "hero face: " .. tostring(s)) end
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
  local function hx(h)
    local K = rawget(G, "KRONOS")
    if type(K) == "table" and type(K.H) == "function" then local ok, v = pcall(K.H, h); if ok and v ~= nil then return v end end
    if type(hashName) == "function" then local ok, v = pcall(hashName, "0x" .. h); if ok and v ~= nil then return v end end
    return h
  end
  local function call(tbl, key, ...)
    local f = field(rawget(G, tbl), hx(key))
    if type(f) ~= "function" then return nil end
    local ok, v = pcall(f, ...)
    if ok then return v end
    return nil
  end
  local function getDvar(name, def)
    local f = field(rawget(G, "Dvar"), "GetDvarString") or field(rawget(G, "Dvar"), "0x254084d7ca2317bb")
    if type(f) == "function" then
      local key = name
      if type(hashDvar) == "function" then local ok, h = pcall(hashDvar, name); if ok and h ~= nil then key = h end end
      local ok, v = pcall(f, key)
      if ok and v ~= nil and tostring(v) ~= "" then return tostring(v) end
    end
    return def
  end
  local function on(layer) return getDvar("bw_hero_face", "1") ~= "0" and getDvar("bw_hero_face_" .. layer, "1") ~= "0" end
  local function inMatch()
    local f = field(rawget(G, "Engine"), "InFrontend")
    if type(f) ~= "function" then return false end
    local ok, v = pcall(f)
    return ok and v == false
  end
  -- two handles of one asset need not be ==; their text is the same when it shows the hash ("xhash: #x...")
  local function same(a, b)
    if a == nil or b == nil or a == "" or b == "" then return false end
    if a == b then return true end
    local x, y = tostring(a), tostring(b)
    return x == y and string.find(x, "#", 1, true) ~= nil
  end

  -- ============ who am I, what do I show ============
  local function wantFace()
    local O = rawget(G, "BLACKWING_OPERATORS")
    if type(O) ~= "table" or type(O.heroAt) ~= "function" then return nil end
    local idx = tonumber((type(O.pickMem) == "table" and O.pickMem["bw_hero"]) or getDvar("bw_hero", "0")) or 0
    if idx < 1 then return nil end
    local ok, h = pcall(O.heroAt, idx)
    if not ok or type(h) ~= "table" or type(h.img) ~= "string" or h.img == "" then return nil end
    return h.img, tostring(h.name), idx
  end
  local function faceHash(img) return hashAsset and hashAsset(img) or img end
  local function faceMat(img)          -- asked again every 10 s: an early request gets BO7's white stand-in
    local c = F.mat
    if not c or c.img ~= img or F.ms - c.at >= 10000 then
      local ok, m = pcall(function() return RegisterMaterial(faceHash(img)) end)
      c = { img = img, at = F.ms, m = ok and m or nil }
      F.mat = c
    end
    return c.m
  end
  local function localClient() return call("Game", LOCAL_CLIENT) end
  local function localRef()
    local ok, v = pcall(function() return DataSources.inGame.player.operatorRef:GetValue(CTRL) end)
    if ok then return v end
    return nil
  end
  -- F.img is only set while I am in a match with a hero picked and its picture really loaded

  -- ============ wraps: BO7's function runs first, always; ours only changes the answer for me ============
  local function wrap(tbl, key, make)
    local id = tbl .. "." .. key
    if F.wraps[id] then return end
    local T = rawget(G, tbl)
    local real = field(T, hx(key))
    if type(real) ~= "function" then return end
    local mine = make(real)
    local ok = pcall(function() T[hx(key)] = mine end)
    if ok and field(T, hx(key)) == mine then
      F.wraps[id] = { t = T, k = hx(key), real = real, mine = mine }
    else
      F.wraps[id] = {}                 -- BO7 does not let us: say it once, do not try again
      log("cannot answer for " .. id)
    end
  end
  local function unwrap()
    for id, w in pairs(F.wraps) do
      if w.t and field(w.t, w.k) == w.mine then pcall(function() w.t[w.k] = w.real end) end
      F.wraps[id] = nil
    end
  end
  local function answer(what, mine)
    return function(real)
      return function(ref, ...)
        local r = real(ref, ...)
        if F.alive and F.img and ref ~= nil then
          local ok, yes = pcall(function() return on("answer") and same(ref, mine()) end)
          if ok and yes then
            F.answers = F.answers + 1
            if not F["said" .. what] then F["said" .. what] = true; log("BO7 asked for my picture (" .. what .. "): ours given") end
            return faceHash(F.img)
          end
        end
        return r
      end
    end
  end
  local function installWraps()
    wrap("OPERATOR", GET_SKIN_ICON, answer("skin icon", function() return call("Game", CLIENT_SKIN, localClient()) end))
    wrap("OPERATOR", GET_ICON, answer("operator icon", localRef))
    wrap("SCOREBOARD", FILL_ROW, function(real)
      return function(a, row, c, info, d, ctrl, ...)
        local r = real(a, row, c, info, d, ctrl, ...)
        if F.alive and F.img then
          pcall(function()
            if not on("score") then return end
            local who = info.client
            if who == nil then who = info.clientNum end
            if not (info.isMe == true or (who ~= nil and who == localClient())) then return end
            local src = field(row, hx(ROW_ICON))
            if src == nil then return end
            src:SetValue(ctrl, faceHash(F.img))
            F.rows = F.rows + 1
            if F.rows == 1 then log("scorecard: my row has our picture") end
          end)
        end
        return r
      end
    end)
  end

  -- ============ the cover over the portrait ============
  local function getScreen()
    local f = field(rawget(G, "LUI"), "GetRoot")
    if type(f) == "function" then local ok, r = pcall(f); if ok and r ~= nil then return r end end
    return field(rawget(G, "LUI"), "primaryRoot")
  end
  local function attached(e)
    if e == nil then return false end
    local ok, p = pcall(function() return e:getParent() end)
    return ok and p ~= nil
  end
  local function dropCover()
    if F.cover then pcall(function() F.cover:closeTree() end) end
    F.cover, F.coverKey = nil, nil
  end
  local function place()
    local t = {}
    for n in string.gmatch(getDvar("bw_hero_face_pos", ""), "%-?%d+%.?%d*") do t[#t + 1] = tonumber(n) end
    if #t == 4 and t[2] - t[1] >= 8 and t[4] - t[3] >= 8 then return t end
    return POS
  end
  local function covered()             -- pause menu, scoreboard, our own menu: the same question the hero card asks
    local M = rawget(G, "BLACKWING_MENU")
    if type(M) == "table" and type(M.uiCovered) == "function" then
      local ok, v = pcall(M.uiCovered)
      if ok then return v == true end
    end
    return false
  end
  local function drawCover(img, mat)
    local scr = getScreen()
    if not scr then return end
    local p = place()
    local key = img .. "|" .. table.concat(p, " ") .. "|" .. tostring(F.mat and F.mat.at)
    if F.cover and attached(F.cover) and F.coverRoot == scr and F.coverKey == key then return end
    dropCover()
    local box
    local ok, err = pcall(function()
      box = LUI.UIElement.new()
      pcall(function() box:SetHandleMouse(false) end)
      pcall(function() box:setPriority(890) end)
      box:SetAnchorsAndPosition(0, 1, 0, 1, 0, 1920, 0, 1080)
      scr:addElement(box)
      local function part(rgb, l, r, t, b, m)
        local e = LUI.UIImage.new()
        e:SetAnchorsAndPosition(0, 1, 0, 1, l, r, t, b)
        if rgb then e:SetRGB(rgb, 0) end
        if m then e:setImage(m, 0) end
        box:addElement(e)
      end
      local l, r, t, b = p[1], p[2], p[3], p[4]
      part(0x0a0e17, l, r, t, b)                           -- a closed plate first: BO7's face must not show at the edges
      local s = math.min(r - l, b - t) - 4                 -- the picture is square
      local x, y = (l + r - s) / 2, (t + b - s) / 2
      part(nil, x, x + s, y, y + s, mat)
      for _, c in ipairs({ { l, t }, { r - 10, t }, { l, b - 2 }, { r - 10, b - 2 } }) do part(0xd8d8d8, c[1], c[1] + 10, c[2], c[2] + 2) end
      for _, c in ipairs({ { l, t }, { r - 2, t }, { l, b - 10 }, { r - 2, b - 10 } }) do part(0xd8d8d8, c[1], c[1] + 2, c[2], c[2] + 10) end
    end)
    if not ok then
      if box then pcall(function() box:closeTree() end) end
      if F.err ~= tostring(err) then F.err = tostring(err); log("cover error: " .. F.err) end
      return
    end
    F.cover, F.coverRoot, F.coverKey = box, scr, key
    if not F.saidCover then F.saidCover = true; log("cover drawn at " .. table.concat(p, " ")) end
  end

  -- ============ every 500 ms ============
  local function step()
    if not inMatch() then
      F.img, F.shown, F.since = nil, nil, nil
      dropCover()
      return
    end
    installWraps()
    F.since = F.since or F.ms
    local img, name, idx = wantFace()
    local mat = img and getDvar("bw_hero_face", "1") ~= "0" and faceMat(img) or nil
    if not mat then
      if img and not F.saidMissing then F.saidMissing = true; log("picture " .. img .. " is not there: BO7's own stays") end
      F.img, F.shown = nil, nil
      dropCover()
      return
    end
    F.img = img
    if F.shown ~= img then F.shown = img; log("operator " .. tostring(idx) .. " " .. name .. ": " .. img) end
    local ref = localRef()             -- no operator yet = the HUD is not up yet
    local wait = tonumber(getDvar("bw_hero_face_wait", "3000")) or 3000
    if on("cover") and ref ~= nil and ref ~= "" and F.ms - F.since >= wait then
      drawCover(img, mat)
      if F.cover then local a = covered() and 0 or 1; pcall(function() F.cover:SetAlpha(a, 0) end) end
    else
      dropCover()
    end
  end
  F.step = step
  F.drop = function()
    F.img = nil
    dropCover()
    unwrap()
    if F.timer then pcall(function() F.timer:closeTree() end) end
    F.timer = nil
  end

  local function startTimer()
    if not F.alive then return end
    if F.timer then
      if attached(F.timer) then return end
      pcall(function() F.timer:closeTree() end)
      F.timer = nil
    end
    local scr = getScreen()
    if not scr then return end
    pcall(function()
      local t = LUI.UIElement.new()
      pcall(function() t:SetHandleMouse(false) end)
      scr:addElement(t)
      F.timer = t
      local function loop()
        if not F.alive or F.timer ~= t then return end
        F.ms = F.ms + F.everyMs
        local ok, err = pcall(step)
        if not ok and F.lastErr ~= tostring(err) then F.lastErr = tostring(err); log("step error: " .. F.lastErr) end
        local okw, anim = pcall(function() return t:Wait(F.everyMs) end)
        if okw and anim then anim.onComplete = loop else F.timer = nil end
      end
      loop()
    end)
  end
  local K = rawget(G, "KRONOS")
  if type(K) == "table" and type(K.onRequire) == "function" then
    K.onRequire(function() if F.alive then pcall(startTimer) end end)
  end
  pcall(startTimer)
  log("rev 7 loaded (bw_hero_face 0 = off)")
end
'''
