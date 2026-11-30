-- Harvest Feast Survival Map Tile (mods/harvest_feast_survival)
-- Unique rows 1000000308..1000000311 (non-conflicting with all other Survival mods).
do
  local G = _G
  local old = rawget(G, "HARVEST_FEAST_MOD")
  if type(old) == "table" and old.installed then return end
  local C = rawget(G, "CLUA")
  local hash = type(C) == "table" and C.PushXHash or rawget(G, "xhash")
  if type(hash) ~= "function" then return end

  local A = { version = "1.0", installed = false, logged = {}, publishing = false, card_sources = {}, card_titles = {} }
  rawset(G, "HARVEST_FEAST_MOD", A)

  local function log(m)
    local K = rawget(G, "KRONOS")
    if type(K) == "table" and type(K.log) == "function" then pcall(K.log, "harvest feast: " .. m) end
  end
  local function once(k, m) if A.logged[k] ~= m then A.logged[k] = m; log(m) end end

  local ROWS = {
    { id = 1000000308, source = 1000000008, launch = 1000000008, cursed = false },
    { id = 1000000309, source = 1000000009, launch = 1000000009, cursed = false },
    { id = 1000000310, source = 1000000068, launch = 1000000068, cursed = true },
    { id = 1000000311, source = 1000000069, launch = 1000000069, cursed = true },
    { id = 1000000324, source = 1000000000, launch = 1000000008, cursed = false },
    { id = 1000000325, source = 1000000001, launch = 1000000009, cursed = false },
  }
  local SOURCE, ROW_OF = {}, {}
  for _, s in ipairs(ROWS) do SOURCE[s.id] = s.launch or s.source; ROW_OF[s.launch or s.source] = s.id end

  local OWNER = "harvest_feast_mod"
  local TITLE = "Harvest Feast"
  local DESC = "Harvest Feast autumn farm survival arena (Vandorn Farm). Press F7 for Blackwing Menu, F8 for World Builder."
  local IMAGE = "harvest_feast_card"
  local CARD_PREFIX = "harvest_feast_card_"
  local MAP = "zm_sat_firefly"
  local POI_KEY, POI = "0xdddf7dca1a52e591", "zone_farm"
  local BASE = "frontEnd.playlists.category"
  local FIELDS = {
    "name","desc","mapName","subCategoryName","image","index","minPlayerSize","maxPlayerSize",
    "minPartySize","maxPartySize","timeLimit","scoreLimit","numRounds","isNew","isFeatured","gamemodekey",
    "xpScale","weaponXpScale","battlePassXpScale","isLimitedTime","ID","playMenuRef","tags","missionName",
    "startTime","endTime","isTimerHidden","isOneParty","isRestrictF2P","isCasualQuickplay",
    "isZMSurvivalPlaylist","ZMCursedTierMin","ZMCursedTierMax","isOpen","isPersistentLobby","isExternal",
    "attestationPolicy"
  }

  local unpack = rawget(G, "unpack") or table.unpack
  local function slot(t, s)
    if type(t) ~= "table" then return end
    local v = rawget(t, s); if v ~= nil then return v, s end
    local k = hash(s); v = rawget(t, k); if v ~= nil then return v, k end
  end
  local function member(t, s)
    local v = slot(t, s); if v ~= nil then return v end
    if type(t) ~= "table" and type(t) ~= "userdata" then return end
    local ok; ok, v = pcall(function() return t[s] end)
    if ok and v ~= nil then return v end
    ok, v = pcall(function() return t[hash(s)] end); if ok then return v end
  end
  local function path(t, ...)
    for i = 1, select("#", ...) do t = member(t, select(i, ...)); if t == nil then return end end
    return t
  end
  local function pack(...) return { n = select("#", ...), ... } end
  local function copy(t) local o = {}; for k, v in pairs(t) do o[k] = v end; return o end
  local function put(t, n, v) local _, k = slot(t, n); rawset(t, k or hash(n), v) end
  local function pair(c, p) return tostring(c) .. ":" .. tostring(p) end
  local function hook(o, n, make)
    local orig, k = slot(o, n)
    if type(orig) ~= "function" then error("missing hook: " .. n) end
    local rep = make(orig); rawset(o, k, rep)
  end
  local function mine(e) return type(e) == "table" and e.category_ref == OWNER end

  local function set_dvar(name, val)
    local eng = rawget(G, "Engine")
    local ex = slot(eng, "ExecNow") or slot(eng, "0xeb81a5136c5503e4")
    if type(ex) == "function" then pcall(ex, "set " .. name .. " \"" .. tostring(val) .. "\"", 0) end
  end
  local function dvar_text(name)
    local get = slot(rawget(G, "Dvar"), "0x254084d7ca2317bb") or slot(rawget(G, "Dvar"), "GetDvarString")
    local push = type(C) == "table" and C.PushXHashDvar
    if type(get) ~= "function" or type(push) ~= "function" then return nil end
    local ok, v = pcall(function() return get(push(name)) end)
    if ok and type(v) == "string" then return v end
  end
  local function in_frontend()
    local f = slot(rawget(G, "Engine"), "InFrontend")
    if type(f) ~= "function" then return nil end
    local ok, v = pcall(f)
    if ok and type(v) == "boolean" then return v end
  end
  local function active_match()
    if in_frontend() ~= false then return false end
    local st = rawget(G, "LUMEN_ZM_LOCAL_START")
    local req = type(st) == "table" and rawget(st, "request") or nil
    if type(req) == "table" and req.harvest_feast == true then return true end
    local map = dvar_text("ui_mapname") == MAP or dvar_text("mapname") == MAP
    return map and dvar_text("bw_harvest_active") == "1"
  end

  local function hook_names()
    local mi = rawget(G, "MapInfo")
    if not A.load_hooked then
      local o, k = slot(mi, "0x615ea1db2da9249a")
      if type(o) == "function" then
        rawset(mi, k, function(...)
          local r = pack(o(...))
          if active_match() and type(r[1]) == "string" and r[1] ~= "" then r[1] = TITLE end
          return unpack(r, 1, r.n)
        end)
        A.load_hooked = true
      end
    end
    if not A.lookup_hooked then
      local o, k = slot(mi, "0x5c034961620dbc3c")
      if type(o) == "function" then
        rawset(mi, k, function(map, ...)
          local r = pack(o(map, ...))
          if map == MAP and active_match() and type(r[1]) == "string" and r[1] ~= "" then r[1] = TITLE end
          return unpack(r, 1, r.n)
        end)
        A.lookup_hooked = true
      end
    end
  end
  pcall(hook_names)

  local function install()
    if A.installed then return true end
    local state = rawget(G, "LUMEN_ZM_LOCAL_START")
    local cat = type(state) == "table" and rawget(state, "catalogue")
    if type(cat) ~= "table" or type(cat.by_id) ~= "table" or type(cat.by_pair) ~= "table" or type(cat.publish) ~= "function" then return false end
    local engine, lobby, playlist, pm = rawget(G, "Engine"), rawget(G, "Lobby"), rawget(G, "Playlist"), rawget(G, "PLAY_MENU")
    local ctor = member(member(rawget(G, "LUI"), "DataSourceInGlobalModel"), "new")
    local fe = slot(engine, "InFrontend")
    local pid = member(member(lobby, "PartyUIData"), "PLAYLIST_ID")
    if type(ctor) ~= "function" or type(fe) ~= "function" or pid == nil then return false end
    for _, req in ipairs({
      { lobby, "0x10ee58fa8f81e28a" }, { playlist, "DoPlaylistId" }, { playlist, "0x2d93afc74cfe7ce0" },
      { lobby, "0xbe6e03a0292da533" }, { pm, "0x15b97d8cf426b333" },
      { pm, "0x9ae1e225e2dd2df4" }, { pm, "0x2792b7f52ad7cc62" }
    }) do
      if type((slot(req[1], req[2]))) ~= "function" then return false end
    end

    local function read(p) local d = ctor(p); return member(d, "GetValue")(d, 0) end
    local function write(p, v) if v == nil then return end; local d = ctor(p); member(d, "SetValue")(d, 0, v) end

    local function publish(base)
      if base ~= BASE or A.publishing or fe() ~= true then return end
      A.publishing = true
      pcall(function()
        local by_id, by_pair = cat.by_id, cat.by_pair
        for _, spec in ipairs(ROWS) do
          local src, cur = by_id[spec.source], by_id[spec.id]
          if type(src) == "table" and not mine(src) and type(src.row) == "table" and type(src.metadata) == "table" and (cur == nil or mine(cur)) then
            local prefix = src.prefix
            local n = read(prefix .. ".count")
            if type(n) == "number" and n >= 0 and n <= 512 then
              local at
              for p = 0, n - 1 do if read(prefix .. ".ID." .. p) == spec.id then at = p; break end end
              local cref = CARD_PREFIX .. spec.id
              local sref = src.row.playMenuRef
              if sref and sref ~= cref then
                A.card_sources[cref] = sref; A.card_titles[cref] = TITLE
                local fresh = at and cur and cur.prefix == prefix and cur.playlist_index == at
                  and cur.template_id == src.template_id and cur.category == src.category
                  and read(prefix .. ".name." .. at) == TITLE and read(prefix .. ".playMenuRef." .. at) == cref
                if not fresh then
                  local pos = at or n
                  local row = {}
                  for _, f in ipairs(FIELDS) do row[f] = src.row[f] end
                  row.ID = spec.id; row.index = pos; row.name = TITLE; row.desc = DESC; row.playMenuRef = cref
                  row.mapName = src.row.mapName; row.image = IMAGE
                  row.maxPlayerSize = 18; row.maxPartySize = 18
                  local md = copy(src.metadata)
                  put(md, "ID", spec.id); put(md, "name", TITLE); put(md, "desc", DESC); put(md, "playMenuRef", cref)
                  put(md, "maxPlayerSize", 18); put(md, "maxPartySize", 18)
                  for _, f in ipairs(FIELDS) do if f ~= "ID" then write(prefix .. "." .. f .. "." .. pos, row[f]) end end
                  write(prefix .. ".lumenLocalOwner." .. pos, OWNER)
                  write(prefix .. ".ID." .. pos, spec.id)
                  if pos >= n then write(prefix .. ".count", pos + 1) end
                  if mine(cur) then local k = pair(cur.category, cur.playlist_index); if by_pair[k] == cur then by_pair[k] = nil end end
                  local entry = {
                    id = spec.id, source_id = spec.source, menu_id = spec.source, template_id = src.template_id,
                    category = src.category, playlist_index = pos, template_index = src.template_index,
                    source_category = src.source_category, prefix = prefix, row = row, metadata = md,
                    maps = src.maps, category_ref = OWNER
                  }
                  by_id[spec.id] = entry; by_pair[pair(src.category, pos)] = entry
                  if type(cat.unavailable_pairs) == "table" then cat.unavailable_pairs[pair(src.category, pos)] = nil end
                  once("row" .. spec.id, "published " .. TITLE .. " row " .. spec.id)
                end
              end
            end
          end
        end
      end)
      A.publishing = false
    end

    local function spair(orig)
      return function(c, i, ...)
        local k = pair(c, i); local e = cat.by_pair[k]
        if not mine(e) then return orig(c, i, ...) end
        local px = copy(e); px.id = e.source_id; cat.by_pair[k] = px
        local r = pack(pcall(orig, c, i, ...))
        if cat.by_pair[k] == px then cat.by_pair[k] = e end
        if not r[1] then error(r[2], 0) end
        return unpack(r, 2, r.n)
      end
    end
    local function sid(orig)
      return function(id, ...)
        local e = cat.by_id[id]
        if not mine(e) then return orig(id, ...) end
        local px = copy(e); px.id = e.source_id; cat.by_id[id] = px
        local r = pack(pcall(orig, id, ...))
        if cat.by_id[id] == px then cat.by_id[id] = e end
        if not r[1] then error(r[2], 0) end
        return unpack(r, 2, r.n)
      end
    end
    local function select_pl(ctrl, id)
      local ds = path(rawget(G, "_DataSources"), "0xf71428806887f67d", "0x1ccae3b6ef72f533", "0xe14ec899fcdc838f")
      slot(lobby, "0xbe6e03a0292da533")(pid, id)
      member(ds, "SetValue")(ds, ctrl, id)
    end

    hook(pm, "0x15b97d8cf426b333", function(orig)
      return function(ref, ...)
        local sref = A.card_sources[ref]
        if not sref then return orig(ref, ...) end
        local card = orig(sref, ...)
        if type(card) ~= "table" and type(card) ~= "userdata" then return card end
        return setmetatable({ hf_card = true, hf_title = A.card_titles[ref] }, { __index = function(_, k) return card[k] end })
      end
    end)
    hook(pm, "0x9ae1e225e2dd2df4", function(orig)
      return function(card, ...) if type(card) == "table" and rawget(card, "hf_card") then return rawget(card, "hf_title") or TITLE end; return orig(card, ...) end
    end)
    hook(pm, "0x2792b7f52ad7cc62", function(orig)
      return function(card, ...) if type(card) == "table" and rawget(card, "hf_card") then return DESC end; return orig(card, ...) end
    end)

    hook(playlist, "DoPlaylistId", function(orig)
      return function(id, ...)
        local src = SOURCE[id]
        if not src or not mine(cat.by_id[id]) then
          set_dvar("bw_harvest_active", "0")
          return orig(id, ...)
        end
        set_dvar("bw_harvest_active", "1")
        local ctrl = state.scope or state.controller or 0
        pcall(select_pl, ctrl, src)
        local before = state.request
        local r = pack(orig(src, ...))
        local req = state.request
        if type(req) == "table" and req ~= before and req.id == src then
          if type(req.record) == "table" and type(req.record.configuration) == "table" then
            local rec = copy(req.record)
            local cfg = {}
            for i, entry in ipairs(req.record.configuration) do
              if type(entry) == "table" and entry.key == POI_KEY then
                local ch = copy(entry); ch.value = POI; cfg[i] = ch
              else
                cfg[i] = entry
              end
            end
            rec.configuration = cfg
            rec.poi = POI
            rec.harvest_feast = true
            req.record = rec
          end
          req.harvest_feast = true; req.harvest_row = id
        end
        return unpack(r, 1, r.n)
      end
    end)

    local function hrow()
      local req = state.request
      if type(req) == "table" and req.harvest_feast then return ROW_OF[req.id] end
    end
    if type((slot(pm, "0x38eb2c388629179b"))) == "function" then
      hook(pm, "0x38eb2c388629179b", function(orig)
        return function(ctrl, ...)
          local row = hrow()
          if row then local c = slot(pm, "0x15b97d8cf426b333")(CARD_PREFIX .. row); if c then return c end end
          return orig(ctrl, ...)
        end
      end)
    end
    local mp = rawget(G, "MP")
    if type((slot(mp, "0xa781132808ca573a"))) == "function" then
      hook(mp, "0xa781132808ca573a", function(orig)
        return function(ctrl, ...)
          local r = pack(orig(ctrl, ...))
          if hrow() and type(r[1]) == "string" and r[1] ~= "" then r[1] = TITLE end
          return unpack(r, 1, r.n)
        end
      end)
    end
    local function card_pic()
      if A.pic ~= nil then return A.pic end
      local asset = rawget(G, "xhashasset") or (type(C) == "table" and C.PushXHashAsset)
      local reg = rawget(G, "RegisterMaterial")
      if type(asset) ~= "function" or type(reg) ~= "function" then return nil end
      local ok, v = pcall(asset, IMAGE)
      if not ok or v == nil then return nil end
      pcall(reg, v); A.pic = v; return v
    end
    if type((slot(lobby, "0xd09afe8ce7a0ee8a"))) == "function" then
      hook(lobby, "0xd09afe8ce7a0ee8a", function(orig)
        return function(...)
          local r = pack(orig(...))
          if r[1] == TITLE and hrow() then local p = card_pic(); if p then r[2] = p; if r.n < 2 then r.n = 2 end end end
          return unpack(r, 1, r.n)
        end
      end)
    end

    hook(playlist, "0x2d93afc74cfe7ce0", spair)
    for _, k in ipairs({ "0x3ea93feae1aa4d9e", "0xda449b9851cf679e" }) do
      if type((slot(playlist, k))) == "function" then hook(playlist, k, sid) end
    end
    hook(lobby, "0x10ee58fa8f81e28a", function(orig)
      return function(b, ...) local r = pack(orig(b, ...)); publish(b); return unpack(r, 1, r.n) end
    end)
    local utils = rawget(G, "PlaylistUtils")
    if type((slot(utils, "0xeda10385e76d30fe"))) == "function" then
      hook(utils, "0xeda10385e76d30fe", function(orig)
        return function(...) local r = pack(orig(...)); publish(BASE); return unpack(r, 1, r.n) end
      end)
    end
    if type((slot(lobby, "0x0abec982187838da"))) == "function" then
      hook(lobby, "0x0abec982187838da", function(orig)
        return function(...)
          local args = pack(...)
          publish(BASE)
          local r = pack(orig(unpack(args, 1, args.n)))
          publish(BASE)
          return unpack(r, 1, r.n)
        end
      end)
    end
    A.installed = true; log("v1.0 installed (rows 1000000308..311)"); publish(BASE); return true
  end

  local K = rawget(G, "KRONOS")
  if type(K) == "table" and type(K.onRequire) == "function" then
    K.onRequire(function() pcall(hook_names); if not A.installed then pcall(install) end end)
  end
  pcall(install)
end
