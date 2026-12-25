-- bw_own_nacht_names_post.lua (Claude 2, 2026-12-23): the lobby card, the lobby header and the loading screen say NACHT DER UNTOTEN.
-- Owner's video 12-23 10:29: header "ROUND BASED | ASHES OF THE DAMNED" with BO7's pictures, loading screen "ASTRA MALORUM" over our title.
-- Why: the menu file blackwing_native_modes_post.lua knows Nacht by its old host map (zm_sat_firefly); the map is zm_bw_nacht now, and its
-- map record is made from Astra Malorum's, so BO7 answers with that name and picture.
-- What BO7 does (read in its own menu files): Lobby 0xd09afe8ce7a0ee8a gives name + picture of the card; the lobby puts both ONE time into
-- _DataSources f71428806887f67d / 1ccae3b6ef72f533 / d534bee2afa676cd (c4bcadba8e631b86 = name, 2ab612888528489a = picture) when the row is
-- picked, that is BEFORE our start changes the map. So this file answers those questions for zm_bw_nacht and writes the two values again.
--   * only for the map zm_bw_nacht, or while OUR start is waiting; every other map keeps BO7's name and picture
--   * dvar bw_nacht_names 0 = off. Log lines: poi_reg.log "k1 mod: bw_own_nacht_names: ..."
-- NOT SEEN IN BO7 YET.
do
  local G = _G
  local C = rawget(G, "CLUA")
  local hash = type(C) == "table" and C.PushXHash
  if type(hash) ~= "function" then return end
  local unpack = rawget(G, "unpack") or table.unpack
  local MAP, OLD, TEMPLATE, TITLE = "zm_bw_nacht", "zm_sat_firefly", "zm_sat_ruby", "Nacht der Untoten"
  local CARD, LOADING = "bw_own_zm_prototype_card", "bw_own_zm_bw_nacht_loading"
  local S = { hooked = {}, said = {} }
  rawset(G, "BW_OWN_NACHT_NAMES", S)

  local function log(m)
    if S.said[m] then return end
    S.said[m] = true
    local K = rawget(G, "KRONOS")
    if type(K) == "table" and type(K.log) == "function" then pcall(K.log, "bw_own_nacht_names: " .. tostring(m)) end
  end
  local function slot(t, s)
    if type(t) ~= "table" then return nil end
    local v = rawget(t, s); if v ~= nil then return v, s end
    local ok, k = pcall(hash, s)
    if ok and k ~= nil then v = rawget(t, k); if v ~= nil then return v, k end end
    return nil
  end
  local function member(t, s)
    if t == nil then return nil end
    local ok, v = pcall(function() return t[s] end)
    if ok and v ~= nil then return v end
    ok, v = pcall(function() return t[hash(s)] end)
    if ok then return v end
    return nil
  end
  local function call(o, name, ...)
    local f = member(o, name)
    if type(f) ~= "function" then error("missing " .. name, 0) end
    return f(o, ...)
  end
  local function pack(...) return { n = select("#", ...), ... } end
  local function dvar_text(name)
    local get = slot(rawget(G, "Dvar"), "0x254084d7ca2317bb") or slot(rawget(G, "Dvar"), "GetDvarString")
    local push = C.PushXHashDvar
    if type(get) ~= "function" or type(push) ~= "function" then return nil end
    local ok, v = pcall(function() return get(push(name)) end)
    if ok and type(v) == "string" then return v end
    return nil
  end
  local function in_frontend()
    local e = rawget(G, "Engine")
    local f = member(e, "InFrontend") or member(e, "0x112586a3f4fb490e")
    if type(f) ~= "function" then return nil end
    local ok, v = pcall(f)
    if ok and type(v) == "boolean" then return v end
    return nil
  end

  local function request()                                       -- the launcher's start request, nil = none waits
    local st = rawget(G, "LUMEN_ZM_LOCAL_START")
    if type(st) ~= "table" then return nil end
    local ok, r = pcall(function() return st.request end)
    if ok and type(r) == "table" then return r end
    return nil
  end
  local function waiting()                                       -- it is ours, as bw_own_nacht_map_post.lua changed it
    local r = request()
    return r ~= nil and type(r.record) == "table" and r.record.map == MAP
  end
  local function active()                                        -- Nacht starts now, or it is the map that is picked / played
    if dvar_text("bw_nacht_names") == "0" then return false end
    if request() ~= nil then return waiting() end                -- another map was started after Nacht
    return dvar_text("ui_mapname") == MAP or dvar_text("mapname") == MAP
  end
  local function ours(map)                                       -- is this question about our map?
    if dvar_text("bw_nacht_names") == "0" then return false end
    if map == MAP then return true end
    if map == OLD then return waiting() end
    return map == TEMPLATE and in_frontend() == false and active()
  end

  local pic
  local function picture()
    if pic ~= nil then return pic end
    local reg, ah = rawget(G, "RegisterMaterial"), C.PushXHashAsset
    if type(reg) ~= "function" or type(ah) ~= "function" then return nil end
    local ok, v = pcall(ah, CARD)
    if not ok or v == nil then return nil end
    local ok2, m = pcall(reg, v)
    if not ok2 or m == nil then log("card picture " .. CARD .. " is not there"); return nil end
    pic = v
    return v
  end

  -- ---------------------------------------------------------------- BO7's questions
  local function wrap(tbl, name, make)
    local orig, k = slot(tbl, name)
    if type(orig) ~= "function" then return false end
    if S.hooked[name] == orig then return true end               -- ours is still in place
    if S.hooked[name] ~= nil and S.hooked[name .. "#t"] == tbl then return true end      -- another file wrapped ours: one time is enough
    local rep = make(orig)
    tbl[k] = rep
    S.hooked[name], S.hooked[name .. "#t"] = rep, tbl
    return true
  end
  local function name_by(which, arg)                             -- the answer is a text, the question has the map at place arg (nil = no map)
    return function(orig)
      return function(...)
        local r = pack(orig(...))
        local ok, hit = pcall(function(...)
          if arg == nil then return active() end
          return ours((select(arg, ...)))
        end, ...)
        if ok and hit and r[1] ~= nil and r[1] ~= "" then
          log(which .. (in_frontend() and " (menu)" or " (match)") .. ": " .. TITLE .. ", was " .. tostring(r[1]))
          r[1] = TITLE
        end
        return unpack(r, 1, r.n)
      end
    end
  end
  local function map_picture(orig)
    return function(map, ...)
      local r = pack(orig(map, ...))
      local ok, hit = pcall(ours, map)
      -- only the menus: the loading screen has its own picture
      if ok and hit and in_frontend() ~= false then
        local p = picture()
        if p ~= nil then r[1] = p; if r.n < 1 then r.n = 1 end; log("picture of the map: " .. CARD) end
      end
      return unpack(r, 1, r.n)
    end
  end
  local function card(orig)
    return function(...)
      local r = pack(orig(...))
      local ok, hit = pcall(active)
      if ok and hit and in_frontend() ~= false then
        local p = picture()
        log("lobby card: " .. TITLE .. " (was " .. tostring(r[1]) .. ", " .. tostring(r[2]) .. "), picture " .. tostring(p ~= nil))
        r[1] = TITLE
        if p ~= nil then r[2] = p end
        if r.n < 2 then r.n = 2 end
      end
      return unpack(r, 1, r.n)
    end
  end
  -- ---------------------------------------------------------------- the small line above the lobby card: "ROUND BASED | <row>"
  -- (owner's picture 12-24 18:53: it said ASHES OF THE DAMNED.) It is the name of the PLAYLIST ROW, and Nacht starts from Ashes' row 58.
  -- _DataSources f71428806887f67d / 1ccae3b6ef72f533 / 41a8ce9a41361a5a makes the text; two lobby parts listen to it with
  -- AddSubscriber(part, controller, function(text, part)). Only these listeners get our title: the map list keeps Ashes' own name.
  local function strip_source()
    local ds = rawget(G, "_DataSources")
    for _, k in ipairs({ "0xf71428806887f67d", "0x1ccae3b6ef72f533", "0x41a8ce9a41361a5a" }) do ds = member(ds, k) end
    return ds
  end
  local function hook_strip()
    local ds = strip_source()
    if ds == nil then return false end
    local orig = member(ds, "AddSubscriber")
    if type(orig) ~= "function" then return false end
    if S.strip ~= nil and S.strip_on == ds then return true end      -- one time is enough, also when another map's file wrapped ours
    local rep = function(self, part, ctrl, fn, ...)
      if type(fn) ~= "function" then return orig(self, part, ctrl, fn, ...) end
      return orig(self, part, ctrl, function(text, ...)
        local ok, hit = pcall(active)
        if ok and hit and type(text) == "string" and text ~= "" and in_frontend() ~= false then
          log("lobby line: " .. TITLE .. ", was " .. text)
          text = TITLE
        end
        return fn(text, ...)
      end, ...)
    end
    if not pcall(function() ds.AddSubscriber = rep end) or member(ds, "AddSubscriber") ~= rep then return false end
    S.strip, S.strip_on = rep, ds
    return true
  end
  local function strip_again(ctrl)                               -- BO7's own way to have the line made again (Lobby a0e7702a84286419 does the same)
    local ds = strip_source()
    if ds == nil or S.strip == nil then return end
    local model = call(ds, "GetModel", ctrl)
    if model ~= nil then call(model, "0x190b1fa96032b9dd") end
  end

  local function hook_all()
    local mi, mp = rawget(G, "MapInfo"), rawget(G, "MP")
    local t = {
      wrap(mi, "0x5c034961620dbc3c", name_by("map name", 1)), wrap(mi, "0x615ea1db2da9249a", name_by("load name", nil)),
      wrap(mi, "0x1a244aa904f18315", map_picture), wrap(mp, "0xa781132808ca573a", name_by("card name", 2)),
      wrap(rawget(G, "Lobby"), "0xd09afe8ce7a0ee8a", card) }
    local okl, line = pcall(hook_strip)
    log("lobby line: " .. (okl and line and "hooked" or "not there yet " .. tostring(okl and "" or line)))
    log("hooks: map name " .. tostring(t[1]) .. ", load name " .. tostring(t[2]) .. ", map picture " .. tostring(t[3]) .. ", card name " .. tostring(t[4]) .. ", lobby card " .. tostring(t[5]))
  end

  -- ---------------------------------------------------------------- the lobby header and its picture (one time for each start)
  local function header()
    if in_frontend() ~= true or not waiting() then S.header = nil; return end
    local req = request()
    if S.header == req then return end
    local ds = rawget(G, "_DataSources")
    for _, k in ipairs({ "0xf71428806887f67d", "0x1ccae3b6ef72f533", "0xd534bee2afa676cd" }) do ds = member(ds, k) end
    if ds == nil then return end
    S.header = req
    local st = rawget(G, "LUMEN_ZM_LOCAL_START")
    local ctrl = rawget(st, "scope") or rawget(st, "controller") or 0
    local a, why = pcall(function() call(member(ds, "0xc4bcadba8e631b86"), "SetValue", ctrl, TITLE) end)
    local p, b = picture(), false
    if p ~= nil then b = pcall(function() call(member(ds, "0x2ab612888528489a"), "SetValue", ctrl, p) end) end
    local c, whyc = pcall(strip_again, ctrl)
    log("lobby line: made again " .. tostring(c) .. (c and "" or " " .. tostring(whyc)))
    log("lobby header: name " .. tostring(a) .. (a and "" or " " .. tostring(why)) .. ", picture " .. tostring(b))
  end

  -- ---------------------------------------------------------------- loading screen: the same picture without a painted title (BO7 writes the name itself)
  local function loading()
    if in_frontend() ~= false or not active() then return end
    local w = rawget(G, "BW_OWN_MAP_LOADING")                    -- the watcher of mods/blackwing_own_maps has put its picture there
    local img = type(w) == "table" and rawget(w, "image") or nil
    if img == nil or S.loading == img then return end
    S.loading = img
    local m = rawget(G, "RegisterMaterial")(C.PushXHashAsset(LOADING))
    if m == nil then log("loading picture " .. LOADING .. " is not there"); return end
    call(img, "setImage", m, 0)
    log("loading picture " .. LOADING)
  end

  local function tick()
    pcall(header); pcall(loading)
    local anim = call(S.host, "Wait", 100)
    if anim then anim.onComplete = function() pcall(tick) end end
  end
  local function start()
    if S.host ~= nil then return end
    local lui = rawget(G, "LUI")
    local root, new = member(lui, "GetRoot"), member(member(lui, "UIElement"), "new")
    if type(root) ~= "function" or type(new) ~= "function" then return end
    local h = new()
    pcall(call, h, "SetHandleMouse", false)
    call(root(), "addElement", h)
    S.host = h
    tick()
  end
  S.active, S.header_now, S.loading_now, S.hook_now = active, header, loading, hook_strip
  pcall(hook_all)
  pcall(start)
  local K = rawget(G, "KRONOS")
  if type(K) == "table" and type(K.onRequire) == "function" then
    pcall(K.onRequire, function() pcall(hook_all); pcall(start) end)
  end
end
