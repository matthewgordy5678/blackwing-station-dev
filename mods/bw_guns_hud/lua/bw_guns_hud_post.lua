-- bw_guns_hud: the name and ammo of the ORIGINAL BO3 gun (script zm_blackwing_bo3guns) in the HUD.
-- The script writes the dvar bw_rg_hud = "on|name|clip|reserve|clip size|upgraded|kind|count|key"; empty = no BO3 gun is out.
-- Every HUD (BO7's own, the BO3 kit, The Giant, Kino, the Blackwing styles) reads BO7's data of the weapon in the hand. While a BO3 gun is out this
-- file puts the BO3 gun's values there and keeps BO7's own ones; when the gun is put away they go back. No HUD file is changed.
-- The picture in the gun ring is bw_gi_<key> of the mod bw_class_guns (without that mod BO7's picture stays).
-- Dvars: bw_rg_hudmode 0 = off, 1 = the HUD's own place, 2 (default, BO7 hides its ammo numbers when the weapon is put away: seen live 12-04) = also our ammo number (when a HUD hides its ammo corner),
-- 3 = only the own text.   bw_rg_luast = what this file last did.
do
  local G = _G
  local K = rawget(G, "KRONOS")
  if type(K) ~= "table" then return end
  local CL = rawget(G, "CLUA")
  local hash = (type(CL) == "table" and CL.PushXHash) or rawget(G, "xhash")
  local CTRL, STEP = 0, 100
  local GEN = (tonumber(rawget(K, "bw_guns_hud_gen")) or 0) + 1
  rawset(K, "bw_guns_hud_gen", GEN)
  local old = rawget(K, "bw_guns_hud_off") -- this file ran before in the same UI: give BO7's values back first
  if type(old) == "function" then pcall(old) end

  local function log(s) if type(K.log) == "function" then pcall(K.log, "guns hud: " .. tostring(s)) end end
  local function member(t, k)
    if t == nil then return nil end
    local ok, v = pcall(function() return t[k] end)
    if ok and v ~= nil then return v end
    if type(hash) == "function" then
      ok, v = pcall(function() return t[hash(k)] end)
      if ok then return v end
    end
    return nil
  end
  local function dvarFn(names)
    local d = rawget(G, "Dvar")
    for _, n in ipairs(names) do
      local f = member(d, n)
      if type(f) == "function" then return f end
    end
  end
  local function key(name)
    local push = (type(CL) == "table" and CL.PushXHashDvar) or rawget(G, "xhashdvar")
    if type(push) == "function" then
      local ok, h = pcall(push, name)
      if ok and h ~= nil then return h end
    end
    return name
  end
  local function dvar(name)
    local get = dvarFn({ "0x254084d7ca2317bb", "GetDvarString" })
    if not get then return "" end
    local ok, v = pcall(function() return get(key(name)) end)
    return ok and v ~= nil and tostring(v) or ""
  end
  local function inMatch()
    local e = rawget(G, "Engine")
    local f = member(e, "InFrontend") or member(e, "0x112586a3f4fb490e")
    if type(f) ~= "function" then return false end
    local ok, v = pcall(f)
    return ok and v == false
  end

  -- "on|Zeus Cannon|4|24|4|1|t|13" -> table or nil
  local function parse(s)
    if type(s) ~= "string" or s:sub(1, 3) ~= "on|" then return nil end
    local p = {}
    for x in (s .. "|"):gmatch("([^|]*)|") do p[#p + 1] = x end
    if #p < 7 or p[2] == "" then return nil end
    return { name = p[2], clip = tonumber(p[3]) or 0, stock = tonumber(p[4]) or 0, max = tonumber(p[5]) or 0, up = p[6] == "1", melee = p[7] == "m", key = p[9] }
  end

  -- the data of the HUD
  local function weapon(k)
    local ok, v = pcall(function() return DataSources.alwaysLoaded.player.currentWeapon[k] end)
    return ok and v or nil
  end
  local function deep(...)
    local t = rawget(G, "_DataSources")
    for _, k in ipairs({ ... }) do
      if t == nil then return nil end
      local h
      if type(K.H) == "function" then local ok, v = pcall(K.H, k); h = ok and v or nil end
      if h == nil and type(hash) == "function" then local ok, v = pcall(hash, "0x" .. k); h = ok and v or nil end
      if h == nil then return nil end
      local ok, v = pcall(function() return t[h] end)
      t = ok and v or nil
    end
    return t
  end
  local FIELDS = {
    { "clipAmmoRightDisplay", function(g) return g.clip end },
    { "clipAmmoLeftDisplay", function() return 0 end },
    { "stockAmmoCount", function(g) return g.stock end },
    { "clipAmmoMax", function(g) return g.max end },
    { "ammoFeedFromStock", function() return false end },
    { "displayName", function(g) return g.name end, "text" },
    { "displayNameMultiline", function(g) return g.name end, "text" },
    { "label", function(g) return g.name end, "text", function() return deep("08a25107b54a1a2f", "4580fab03b7eb9c0", "a55a4e6de0bb623a", "455f116bf695c8f6") end },
    { "tier", function(g) return g.up and 1 or 0 end, "number", function() return deep("08f73707b5922e00", "95ee2f82995715a1", "4580fab03b7eb9c0", "a0b610205f2c6e01", "b9be8bf7eb142070") end },
  }
  local S = { on = false, gun = nil, rows = {}, lastRef = nil, text = nil, busy = false }

  local function rawGet(r) -- BO7's value, past our own GetValue
    local ok, v = pcall(function() return r.get(r.ds, CTRL) end)
    if ok then return true, v end
    return false, nil
  end
  local function rawSet(r, v)
    local set = member(r.ds, "SetValue")
    if type(set) ~= "function" then return false end
    S.busy = true
    local ok = pcall(function() set(r.ds, CTRL, v) end)
    S.busy = false
    return ok
  end
  local function row(id, find, kind)
    local r = S.rows[id]
    if r then return r end
    local ds = find()
    local get = member(ds, "GetValue")
    if ds == nil or type(get) ~= "function" then return nil end
    r = { ds = ds, get = get, kind = kind, id = id }
    S.rows[id] = r
    return r
  end
  local function cover(r) -- readers that ask in between get the BO3 gun's value too
    if r.covered or type(r.ds) ~= "table" then return end
    r.own = rawget(r.ds, "GetValue")
    r.covered = pcall(rawset, r.ds, "GetValue", function(self, c, ...)
      if S.on and r.want ~= nil and (c == nil or c == CTRL) then return r.want end
      return r.get(self, c, ...)
    end)
  end
  local function uncover(r)
    if not r.covered then return end
    pcall(rawset, r.ds, "GetValue", r.own)
    r.covered = nil
  end
  local function put(r, want)
    local ok, now = rawGet(r)
    if not ok then return end
    if r.kind == "text" and r.want == nil and type(now) ~= "string" then return end   -- only where BO7 keeps plain text
    local ours = r.want ~= nil and (now == r.want or (r.back ~= nil and now == r.back))
    if not ours then r.native, r.has = now, true end                                  -- BO7 wrote: remember it for later
    if r.kind ~= "ref" then                                                           -- the same kind of value BO7 keeps there
      if type(want) == "boolean" and type(r.native) == "number" then want = want and 1 or 0 end
      if type(want) == "number" and type(r.native) == "string" then want = tostring(want) end
    end
    local had = r.want
    r.want = want
    cover(r)
    if not ours or had ~= want then
      rawSet(r, want)
      local okB, back = rawGet(r)
      r.back = okB and back or nil
    end
  end
  local function apply()
    local g = S.gun
    if not g then return end
    for _, f in ipairs(FIELDS) do
      local r = row(f[1], f[4] or function() return weapon(f[1]) end, f[3] or "number")
      if r then put(r, f[2](g)) end
    end
    local n = row("name", function() return weapon("name") end, "ref")
    local W = rawget(G, "WEAPON")
    if n and type(W) == "table" and W.none ~= nil and S.lastRef ~= nil then
      local ok, now = rawGet(n)
      if ok and (now == W.none or n.want ~= nil) then
        if now ~= W.none and now ~= n.want then -- a real weapon is back
          S.lastRef = now
          n.want, n.back, n.native, n.has = nil, nil, nil, nil
          uncover(n)
        else
          put(n, S.lastRef)
        end
      end
    end
  end
  local function restore()
    S.on, S.gun = false, nil
    for _, r in pairs(S.rows) do
      uncover(r)
      if r.want ~= nil then
        local ok, now = rawGet(r)
        local mine = ok and (now == r.want or (r.back ~= nil and now == r.back))
        r.want, r.back = nil, nil
        if mine and r.has then rawSet(r, r.native) end -- BO7 wrote something newer: leave it
      end
      r.native, r.has = nil, nil
    end
  end

  -- the picture: BO7's own element (WeaponImage) of the weapon in the hand gets our picture, its own one comes back later
  local function hx(h)
    if type(K.H) == "function" then local ok, v = pcall(K.H, h); if ok and v ~= nil then return v end end
    if type(hash) == "function" then local ok, v = pcall(hash, "0x" .. h); if ok and v ~= nil then return v end end
    return h
  end
  local function hmem(o, h)
    local ok, v = pcall(function() return o[hx(h)] end)
    return ok and v or nil
  end
  local function did(o, f, ...)
    local fn = member(o, f)
    if type(fn) ~= "function" then return false end return pcall(fn, o, ...)
  end
  local P = { els = {}, n = 0, wait = 0, mats = {}, shown = nil }
  local hashAsset = rawget(G, "xhashasset") or (type(CL) == "table" and CL.PushXHashAsset)
  local function picture(k)
    if not k or k == "" then return nil end
    if P.mats[k] == nil then
      local n = "bw_gi_" .. k
      local ok, m = pcall(function() return RegisterMaterial(hashAsset and hashAsset(n) or n) end)
      P.mats[k] = ok and m or false
    end
    return P.mats[k] or nil
  end
  local function shape(e, h) pcall(function() G.ACTIONS.AnimateSequence(e, hx(h)) end) end
  local function find()
    local image = weapon("image")
    local got, n, looked = {}, 0, 0
    local function walk(e, depth)
      while e and looked < 20000 do
        looked = looked + 1
        if member(e, "heldImageDataSource") ~= nil and image ~= nil and member(e, "heldImageDataSource") == image and hmem(e, "dbff4cc56c2092f0") then
          got[e] = true; n = n + 1
        elseif depth < 40 then
          local ok, c = did(e, "getFirstChild")
          if ok and c then walk(c, depth + 1) end
        end
        local ok, s = did(e, "getNextSibling")
        e = ok and s or nil
      end
    end
    local ok, c = did(G.LUI.GetRoot(), "getFirstChild")
    if ok and c then walk(c, 1) end
    P.els, P.n = got, n
    if P.said ~= n then P.said = n; log("gun picture: " .. n .. " places, looked at " .. looked) end
  end
  local function unpicture()
    if not P.shown then return end
    P.shown = nil
    for e in pairs(P.els) do
      pcall(function()
        local img, live = hmem(e, "dbff4cc56c2092f0"), hmem(e, "090ec91eb9e7dd84")
        local name = member(e, "_imageName")
        if name ~= nil and name ~= "" then
          local m = RegisterMaterial(name)
          did(img, "setImage", m)
          local okA, a = pcall(function() return G.Engine[hx("b5b4ab50cf5d1ddd")](m) end)
          shape(e, (okA and a == 1) and "8af9d7e04d1158dc" or "922694e050b5c29d")
        end
        local isLive = member(e, "_weaponRenderIconUpdateSuccess") == true
        did(img, "SetAlpha", (isLive or name == nil or name == "") and 0 or 1)
        if live then did(live, "SetAlpha", isLive and 1 or 0) end
      end)
    end
  end
  local function paint(g)
    local m = picture(g.key)
    if not m then unpicture(); return end
    P.wait = P.wait - 1
    if P.wait <= 0 then find(); P.wait = P.n > 0 and 50 or 15 end   -- a HUD can be built again (new round, other theme)
    for e in pairs(P.els) do
      local img, live = hmem(e, "dbff4cc56c2092f0"), hmem(e, "090ec91eb9e7dd84")
      if P.shown ~= g.key then shape(e, "922694e050b5c29d") end     -- the wide shape, our pictures are 2 : 1
      did(img, "setImage", m)
      did(img, "SetAlpha", 1)
      if live then did(live, "SetAlpha", 0) end
    end
    P.shown = g.key
  end
  rawset(K, "bw_guns_hud_off", function() pcall(unpicture); restore() end)

  -- the own text (mode 2 and 3)
  local function panel(g)
    local L = rawget(G, "LUI")
    if g == nil then
      if S.text then pcall(function() S.text.box:SetAlpha(0, 0) end) end
      return
    end
    if not S.text then
      local ok, t = pcall(function()
        local cls = L.UIStyledText or L.UIText
        local box = L.UIElement.new()
        box:SetAnchorsAndPosition(0, 0, 0, 0, 0, 0, 0, 0)
        pcall(function() box:SetHandleMouse(false) end)
        local function line(size, top, right)
          local e = cls.new()
          local F = rawget(G, "FONT_HANDLE")
          local f = F and (member(F, "PrimaryBold") or member(F, "TertiaryMedium"))
          if f then pcall(function() e:SetFont(f) end) end
          pcall(function() e:SetFontSize(size) end)
          pcall(function() e:SetAlignment(2) end)
          e:SetAnchorsAndPosition(1, 0, 1, 0, right - 700, right, top, top + size + 6)
          box:addElement(e)
          return e
        end
        local r = { box = box, ammo = line(44, -182, -346), name = line(28, -212, -346) }      -- left of the weapon disc, under the name
        S.host:addElement(box)
        return r
      end)
      if not ok then log("own text: " .. tostring(t)); S.text = false; return end
      S.text = t
    end
    if not S.text then return end
    pcall(function()
      S.text.box:SetAlpha(1, 0)
      S.text.name:setText(S.mode == 3 and g.name or "")      -- in mode 2 the HUD shows the name itself
      S.text.name:SetRGB(g.up and 0xB070FF or 0xFFFFFF, 0)
      S.text.ammo:setText(g.melee and "" or (g.clip .. " / " .. g.stock))
      S.text.ammo:SetRGB((not g.melee and g.max > 0 and g.clip <= math.ceil(g.max / 4)) and 0xFF4040 or 0xFFFFFF, 0)
    end)
  end

  local function status(s)
    if s == S.said then return end
    S.said = s
    log(s)
    local set = dvarFn({ "SetDvarString", "SetDvar" })
    if set then pcall(function() set(key("bw_rg_luast"), s) end) end
  end

  local function tick()
    local match = inMatch()
    local mode = match and (tonumber(dvar("bw_rg_hudmode")) or 2) or 0
    S.mode = mode
    local g = mode > 0 and parse(dvar("bw_rg_hud")) or nil
    if not g then
      if S.on then unpicture(); restore(); status("off, BO7's own values are back") end
      panel(nil)
      local n = match and weapon("name") -- remember the last real weapon
      if n then
        local W = rawget(G, "WEAPON")
        local ok, v = pcall(function() return n:GetValue(CTRL) end)
        if ok and v ~= nil and not (type(W) == "table" and v == W.none) then S.lastRef = v end
      end
      return
    end
    S.gun = g
    if mode ~= 3 then
      S.on = true
      apply()
      paint(g)
    elseif S.on then
      unpicture()
      restore()
    end
    panel(mode >= 2 and g or nil)
    status("on " .. g.name .. " " .. g.clip .. " / " .. g.stock .. (g.up and " upgraded" or "") .. ", pictures " .. P.n)
  end

  -- the clock
  local L = rawget(G, "LUI")
  local okH, host = pcall(function() return L.UIElement.new() end)
  if not okH or not host then log("no UI element, not started"); return end
  S.host = host
  pcall(function() host:SetAnchorsAndPosition(0, 0, 0, 0, 0, 0, 0, 0) end)
  pcall(function() host:SetHandleMouse(false) end)
  local okR = pcall(function() L.GetRoot():addElement(host) end)
  if not okR then log("no UI root, not started"); return end
  -- when BO7 writes one of the values itself, ours goes back on top at once (not only at the next look)
  local watched = {}
  local function watch()
    for id, r in pairs(S.rows) do
      if not watched[id] and r.kind ~= "ref" then
        watched[id] = true
        pcall(function()
          host:SubscribeToModel(r.ds:GetModel(CTRL), function()
            if S.on and not S.busy and r.want ~= nil then
              local ok, now = rawGet(r)
              if ok and now ~= r.want and now ~= r.back then pcall(put, r, r.want) end
            end
          end)
        end)
      end
    end
  end
  local lastErr
  local function loop()
    if rawget(K, "bw_guns_hud_gen") ~= GEN then return end
    local ok, e = pcall(tick)
    if not ok and tostring(e) ~= lastErr then lastErr = tostring(e); log("error " .. lastErr) end
    if S.on then pcall(watch) end
    local okW, anim = pcall(function() return host:Wait(STEP) end)
    if okW and anim then anim.onComplete = function() pcall(loop) end end
  end
  loop()
  log("ready")
end
