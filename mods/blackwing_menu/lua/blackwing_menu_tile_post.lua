-- Blackwing Station: Menu tile (mods/blackwing_menu)
-- Adds a "Blackwing Station: Menu" entry to Zombies > Survival / Cursed Survival (same proven public-hook method as
-- mods/blackwing_station). Selecting it does NOT start a match: it opens the Blackwing Station menu (no F7 needed),
-- like the BLACKWING STATION entry in the BO3 Zombies menu. Row IDs 1000000310..1000000313.
do
  local G = _G
  local old = rawget(G, "BLACKWING_MENU_TILE")
  if type(old) == "table" and old.installed then return end
  local C = rawget(G, "CLUA")
  local hash = type(C) == "table" and C.PushXHash or rawget(G, "xhash")
  if type(hash) ~= "function" then return end

  local A = { version = "1.0", installed = false, logged = {}, publishing = false, card_sources = {}, card_titles = {} }
  rawset(G, "BLACKWING_MENU_TILE", A)

  local function log(message)
    local K = rawget(G, "KRONOS")
    if type(K) == "table" and type(K.log) == "function" and pcall(K.log, "blackwing menu tile: " .. message) then return end
  end
  local function once(key, message)
    if A.logged[key] ~= message then A.logged[key] = message; log(message) end
  end

  local ROWS = {
    { id = 1000000340, source = 1000000000 },
    { id = 1000000341, source = 1000000001 },
    { id = 1000000342, source = 1000000008 },
    { id = 1000000343, source = 1000000009 },
  }
  local SOURCE = {}
  for _, spec in ipairs(ROWS) do SOURCE[spec.id] = spec.source end

  local OWNER = "blackwing_menu_tile_mod"
  local TITLE = "Blackwing Station: Menu"
  local DESC = "Open the Blackwing Station menu: 212 perks, bots, relics, sandbox and career. Press Enter on this tile. Esc closes it."
  local IMAGE = "blackwing_station_card"
  local CARD_PREFIX = "blackwing_menu_card_"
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
  local function pack(...) return { n = select("#", ...), ... } end
  local function copy(t)
    local out = {}; for k, v in pairs(t) do out[k] = v end; return out
  end
  local function put(t, name, value)
    local _, key = slot(t, name)
    rawset(t, key or hash(name), value)
  end
  local function pair(c, p) return tostring(c) .. ":" .. tostring(p) end
  local function hook(owner, name, make)
    local original, key = slot(owner, name)
    if type(original) ~= "function" then error("missing original hook: " .. name) end
    local replacement = make(original)
    rawset(owner, key, replacement)
    if rawget(owner, key) ~= replacement then error("original table rejected hook: " .. name) end
  end
  local function mine(entry) return type(entry) == "table" and entry.category_ref == OWNER end

  local function open_menu()
    local M = rawget(G, "BLACKWING_MENU")
    if type(M) == "table" and M.alive and type(M.openFromTile) == "function" then
      pcall(M.openFromTile)
    else
      log("menu not ready (BLACKWING_MENU missing)")
    end
  end

  local function install()
    if A.installed then return true end
    if rawget(G, "BLACKWING_MENU_TILE") ~= A then return false end
    local state = rawget(G, "LUMEN_ZM_LOCAL_START")
    local catalogue = type(state) == "table" and rawget(state, "catalogue")
    if type(catalogue) ~= "table" or type(catalogue.by_id) ~= "table" or type(catalogue.by_pair) ~= "table"
      or type(catalogue.publish) ~= "function" then
      return false
    end
    local engine, lobby, playlist = rawget(G, "Engine"), rawget(G, "Lobby"), rawget(G, "Playlist")
    local play_menu = rawget(G, "PLAY_MENU")
    local constructor = member(member(rawget(G, "LUI"), "DataSourceInGlobalModel"), "new")
    local frontend = slot(engine, "InFrontend")
    local party_id = member(member(lobby, "PartyUIData"), "PLAYLIST_ID")
    local required = {
      { lobby, "0x10ee58fa8f81e28a" }, { playlist, "DoPlaylistId" }, { playlist, "0x2d93afc74cfe7ce0" },
      { lobby, "0xbe6e03a0292da533" }, { play_menu, "0x15b97d8cf426b333" },
      { play_menu, "0x9ae1e225e2dd2df4" }, { play_menu, "0x2792b7f52ad7cc62" }
    }
    for _, item in ipairs(required) do
      if type((slot(item[1], item[2]))) ~= "function" then return false end
    end
    if type(constructor) ~= "function" or type(frontend) ~= "function" or party_id == nil then return false end

    local function read(p)
      local ds = constructor(p); local get = member(ds, "GetValue")
      return get(ds, 0)
    end
    local function write(p, value)
      if value == nil then return end
      local ds = constructor(p); local set = member(ds, "SetValue")
      set(ds, 0, value)
    end

    local function publish(base)
      if base ~= BASE or A.publishing or frontend() ~= true then return end
      A.publishing = true
      local ok, why = pcall(function()
        local by_id, by_pair = catalogue.by_id, catalogue.by_pair
        for _, spec in ipairs(ROWS) do
          local source = by_id[spec.source]
          local current = by_id[spec.id]
          if type(source) ~= "table" or mine(source) or type(source.row) ~= "table" or type(source.metadata) ~= "table" then
            if mine(current) then
              by_id[spec.id] = nil
              local key = pair(current.category, current.playlist_index)
              if by_pair[key] == current then by_pair[key] = nil end
            end
          elseif current ~= nil and not mine(current) then
            once("row" .. spec.id, "row " .. spec.id .. " taken by another mod")
          else
            local prefix = source.prefix
            local n = read(prefix .. ".count")
            if type(n) ~= "number" or n < 0 or n > 512 or n % 1 ~= 0 then error("invalid row count") end
            local at
            for p = 0, n - 1 do
              if read(prefix .. ".ID." .. p) == spec.id then at = p; break end
            end
            local card_ref = CARD_PREFIX .. spec.id
            local source_ref = source.row.playMenuRef
            if source_ref == nil or source_ref == card_ref then error("source card unavailable") end
            A.card_sources[card_ref] = source_ref; A.card_titles[card_ref] = TITLE
            local fresh = at ~= nil and current ~= nil and current.prefix == prefix and current.playlist_index == at
              and current.template_id == source.template_id and current.category == source.category
              and read(prefix .. ".name." .. at) == TITLE and read(prefix .. ".playMenuRef." .. at) == card_ref
            if not fresh then
              local position = at or n
              local row = {}
              for _, f in ipairs(FIELDS) do row[f] = source.row[f] end
              row.ID = spec.id; row.index = position; row.name = TITLE; row.desc = DESC; row.playMenuRef = card_ref
              row.mapName = source.row.mapName; row.image = IMAGE
              row.maxPlayerSize = 18; row.maxPartySize = 18
              local metadata = copy(source.metadata)
              put(metadata, "ID", spec.id); put(metadata, "name", TITLE); put(metadata, "desc", DESC)
              put(metadata, "playMenuRef", card_ref)
              put(metadata, "maxPlayerSize", 18); put(metadata, "maxPartySize", 18)
              for _, f in ipairs(FIELDS) do
                if f ~= "ID" then write(prefix .. "." .. f .. "." .. position, row[f]) end
              end
              write(prefix .. ".lumenLocalOwner." .. position, OWNER)
              write(prefix .. ".ID." .. position, spec.id)
              if position >= n then write(prefix .. ".count", position + 1) end
              if mine(current) then
                local key = pair(current.category, current.playlist_index)
                if by_pair[key] == current then by_pair[key] = nil end
              end
              local entry = {
                id = spec.id, source_id = spec.source, menu_id = spec.source, template_id = source.template_id,
                category = source.category, playlist_index = position, template_index = source.template_index,
                source_category = source.source_category, prefix = prefix, row = row, metadata = metadata,
                maps = source.maps, category_ref = OWNER
              }
              by_id[spec.id] = entry
              by_pair[pair(source.category, position)] = entry
              if type(catalogue.unavailable_pairs) == "table" then
                catalogue.unavailable_pairs[pair(source.category, position)] = nil
              end
              once("row" .. spec.id, "published " .. TITLE .. " row " .. spec.id .. " at #" .. position)
            end
          end
        end
      end)
      A.publishing = false
      if not ok then once("publish", "publish failed: " .. tostring(why)) end
    end

    local function shielded_pair(original)
      return function(category, index, ...)
        local by_pair = catalogue.by_pair; local key = pair(category, index); local entry = by_pair[key]
        if not mine(entry) then return original(category, index, ...) end
        local proxy = copy(entry); proxy.id = entry.source_id; by_pair[key] = proxy
        local result = pack(pcall(original, category, index, ...))
        if catalogue.by_pair[key] == proxy then catalogue.by_pair[key] = entry end
        if not result[1] then error(result[2], 0) end
        return unpack(result, 2, result.n)
      end
    end

    local function shielded_id(original)
      return function(id, ...)
        local by_id = catalogue.by_id; local entry = by_id[id]
        if not mine(entry) then return original(id, ...) end
        local proxy = copy(entry); proxy.id = entry.source_id; by_id[id] = proxy
        local result = pack(pcall(original, id, ...))
        if catalogue.by_id[id] == proxy then catalogue.by_id[id] = entry end
        if not result[1] then error(result[2], 0) end
        return unpack(result, 2, result.n)
      end
    end

    hook(play_menu, "0x15b97d8cf426b333", function(original)
      return function(ref, ...)
        local source_ref = A.card_sources[ref]
        if source_ref == nil then return original(ref, ...) end
        local card = original(source_ref, ...)
        if type(card) ~= "table" and type(card) ~= "userdata" then return card end
        return setmetatable({ bw_menu_card = true, bw_menu_title = A.card_titles[ref] },
          { __index = function(_, key) return card[key] end })
      end
    end)
    hook(play_menu, "0x9ae1e225e2dd2df4", function(original)
      return function(card, ...)
        if type(card) == "table" and rawget(card, "bw_menu_card") == true then return rawget(card, "bw_menu_title") or TITLE end
        return original(card, ...)
      end
    end)
    hook(play_menu, "0x2792b7f52ad7cc62", function(original)
      return function(card, ...)
        if type(card) == "table" and rawget(card, "bw_menu_card") == true then return DESC end
        return original(card, ...)
      end
    end)

    -- Selecting the tile opens the menu instead of starting a match. Every other playlist goes straight to the original.
    hook(playlist, "DoPlaylistId", function(original)
      return function(id, ...)
        if SOURCE[id] ~= nil and mine(catalogue.by_id[id]) then
          open_menu()
          return
        end
        return original(id, ...)
      end
    end)

    hook(playlist, "0x2d93afc74cfe7ce0", shielded_pair)
    for _, key in ipairs({ "0x3ea93feae1aa4d9e", "0xda449b9851cf679e" }) do
      if type((slot(playlist, key))) == "function" then hook(playlist, key, shielded_id) end
    end
    hook(lobby, "0x10ee58fa8f81e28a", function(original)
      return function(base, ...)
        local result = pack(original(base, ...))
        publish(base)
        return unpack(result, 1, result.n)
      end
    end)
    local utils = rawget(G, "PlaylistUtils")
    if type((slot(utils, "0xeda10385e76d30fe"))) == "function" then
      hook(utils, "0xeda10385e76d30fe", function(original)
        return function(...)
          local result = pack(original(...))
          publish(BASE)
          return unpack(result, 1, result.n)
        end
      end)
    end

    local function menu_templates()
      local key = ""
      for _, spec in ipairs(ROWS) do
        local source = catalogue.by_id[spec.source]
        key = key .. tostring(type(source) == "table" and source.template_id or "none") .. ";"
      end
      return key
    end
    if type((slot(lobby, "0x0abec982187838da"))) == "function" then
      hook(lobby, "0x0abec982187838da", function(original)
        return function(...)
          local args = pack(...)
          publish(BASE)
          local before = menu_templates()
          local result = pack(original(unpack(args, 1, args.n)))
          local after = menu_templates()
          if after ~= before then
            publish(BASE)
            result = pack(original(unpack(args, 1, args.n)))
          end
          return unpack(result, 1, result.n)
        end
      end)
    end

    A.installed = true
    log("v1.0 installed (rows 1000000310..1000000313)")
    publish(BASE)
    return true
  end

  local function try_install()
    local ok, res = pcall(install)
    if not ok then once("install", "install failed: " .. tostring(res)); return false end
    return res
  end

  local K = rawget(G, "KRONOS")
  if type(K) == "table" and type(K.onRequire) == "function" then
    K.onRequire(function()
      if not A.installed then try_install() end
    end)
  end
  try_install()
end
