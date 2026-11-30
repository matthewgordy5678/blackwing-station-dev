-- Blackwing menu spy: logs BO7 menu opens/closes, built menu refs, each opened menu's child widget ids, and the focused
-- element, to poi_reg.log ("k1 mod: menu spy: ..."), so one walk through BO7's menus names the real pages.
-- Read-only: it wraps MenuBuilder.BuildRegisteredType, LUI.FlowManager.Request* and LUI.UIRoot.QueueInput and always
-- calls the original; it never draws, blocks input or opens menus.
-- ON/OFF: dvar bw_menu_spy "1" = on, "0" = off; unset = SPY_DEFAULT below. Set SPY_DEFAULT = false after the walk.
-- Offline: resolve "#x0..." values with blackwing_bo7_prototype/data/bo7_menu_names.json (FNV-1a64 of the lowercased name).
-- Locals only (no new globals); state lives on the existing KRONOS table so a reload retires the old copy.
do
  local SPY_DEFAULT = false
  local MAX_LINES = 2500      -- per session, hard cap on spy lines
  local TREE_NODES = 260      -- child widgets listed per opened menu
  local TREE_DEPTH = 7
  local FOCUS_NODES = 5000    -- elements scanned when looking for the focused one

  local G = _G
  local K = rawget(G, "KRONOS")
  if type(K) ~= "table" then return end
  local old = rawget(K, "bwMenuSpy")
  if type(old) == "table" then old.alive = false end
  local S = { alive = true, lines = 0, built = {}, builtN = 0, pending = {}, wrapped = setmetatable({}, { __mode = "k" }),
    names = nil, lastFocus = nil, focusWant = 0, focusBroken = false, apiDumped = false, enabledCache = nil, enabledAge = 0 }
  rawset(K, "bwMenuSpy", S)

  local CL = rawget(G, "CLUA")
  local hashName = rawget(G, "xhash") or rawget(G, "PushXHash") or (type(CL) == "table" and CL.PushXHash)
  local hashDvar = rawget(G, "xhashdvar") or rawget(G, "PushXHashDvar") or (type(CL) == "table" and CL.PushXHashDvar)

  local function rawlog(s)
    if type(K.log) == "function" then pcall(K.log, "menu spy: " .. s) end
  end
  local function log(s)
    if S.lines >= MAX_LINES then return end
    S.lines = S.lines + 1
    if S.lines == MAX_LINES then rawlog("line cap reached, spy quiet until reload"); return end
    rawlog(s)
  end

  local function slot(t, k)
    if t == nil then return nil, nil end
    local ok, v = pcall(rawget, t, k)
    if ok and v ~= nil then return v, k end
    ok, v = pcall(function() return t[k] end)
    if ok and v ~= nil then return v, k end
    if type(hashName) == "function" then
      local okh, hk = pcall(hashName, k)
      if okh and hk ~= nil then
        ok, v = pcall(rawget, t, hk)
        if ok and v ~= nil then return v, hk end
        ok, v = pcall(function() return t[hk] end)
        if ok and v ~= nil then return v, hk end
      end
    end
    return nil, nil
  end
  local function field(t, k) return (slot(t, k)) end

  local function getDvar(name)
    local f = field(rawget(G, "Dvar"), "GetDvarString") or field(rawget(G, "Dvar"), "0x254084d7ca2317bb")
    if type(f) ~= "function" then return "" end
    local key = name
    if type(hashDvar) == "function" then
      local ok, h = pcall(hashDvar, name)
      if ok and h ~= nil then key = h end
    end
    local ok, v = pcall(f, key)
    if ok and v ~= nil then return tostring(v) end
    return ""
  end

  local function enabled()
    if not S.alive then return false end
    S.enabledAge = S.enabledAge - 1
    if S.enabledCache == nil or S.enabledAge <= 0 then
      local v = getDvar("bw_menu_spy")
      if v == "1" then S.enabledCache = true elseif v == "0" then S.enabledCache = false else S.enabledCache = SPY_DEFAULT end
      S.enabledAge = 40
    end
    return S.enabledCache
  end

  -- Known BO7/BO6 menu names (lowercase; hash is case-insensitive) so the log shows "zmplaymenu" instead of "#x0...".
  local KNOWN = "zmmainmenu zmplaymenu zmmatchselection zmmapselection zmmaplist zmmatchsettings zmlobbyinfopanel " ..
    "zmloadoutconfirmation zmpubliclobby relicselectmenu zmarsenalmenu zmaugmentlandingmenu zmaugmentlistmenu " ..
    "zmaugmentresearchmenu zmcraftingtablemenu zmintelmenu zmintelmapselectmenu zmperkchoicemenu zmsaveselectionmenu " ..
    "zmscoreboardmenu zmweaponupgrademenu zmplaylistselect zmbarracks zmcareeroverviewpanel zmcombatrecordlandingtab " ..
    "zmpausemenubuttons zmmenubutton zmintelsummary zmquestrewards zmquestlist zmrecentmatchesbutton zmtopmapbutton " ..
    "mainmenu mainmenutabs gamemainmenu hqmainmenu hqmenu codhqhome codhqgamebutton codhqmenubutton codhqmenutitle " ..
    "codhqtabsarrow codhqwhatshotbutton codhqlastplayedgamebutton codhqpanelnavigation codhqwishlist codhqbpstatus " ..
    "mainlockoutmenu lockoutmainmenu playerlogin splash_screens menutab menutitle menunavigationpopup " ..
    "mpmainmenu mpoperatormenu mpoperatormenubase mpbarracksmenu mpstoremenu mpbattlenetstoremenu mppausemenu " ..
    "mpweaponmenu mpcustomizemenu mpscoreboardmenu prelobbymainmenu playmenu playlistmenu modeselectmenu " ..
    "lobbyplaylistselectmenu lobbyplaylistselectbutton privatematchlobbyplaymenu operatorselect operatorselectscreen " ..
    "operatorlist operatorselectbutton solooperatorselectmenu singleoperatorselect operatorfilterpopup " ..
    "operatorcustomizebutton operatorcustomizeskinbutton operatorbodylist operatorheadlist operatorexecutionlist " ..
    "storeoperatorssubpagemenu pagedbattlepassmenu pagedbattlepasspurchasemenu pagedbattlepassftuemenu " ..
    "battlepasspurchasemenu storesubpagemenu storesubpagesearchmenu storegobblegumssubpagemenu storeblueprintssubpagemenu " ..
    "bundlestoresecondarymenu purchasemenu armorylandingscreen loadoutmenu addnewloadoutmenu openloadoutmenu " ..
    "loadoutoptionspopup gunsmithtabsmenu gunsmithprogressionmenu gobblegumpacksmenu gobblegumeditcustompackmenu " ..
    "customizemenu customizetabmenu customizeselectmenu challengesmenu challengemenu camochallengesmenu " ..
    "progressionmenu statsmenu leaderboardmenu hudcustomizationmenu openoptionsmenu optionsmenulayout settingsmenutab " ..
    "gamesetupoptionsmenu buttonlayoutoptionsmenu sticklayoutoptionsmenu pausemenubuttons brpausemenu " ..
    "firingrangepausemenu socialplayerprofilemenu socialinvitemenu socialmenuvertical smallsocialmenu " ..
    "socialpartyviewmenu socialreportmenu globalsocialparty fencedialog fencedialogpopup genericconfirmpopup " ..
    "loadingscreen loadscreen motdmenu eventmenu seasonaleventsseasoncontentmenu lpmainmenu lpplaymenu lpcareermenu " ..
    "findamatchbutton lobbyplayerlist lobbypartysettingsbutton lobbytokensbutton genericbutton tilebuttonbase"
  local function nameOf(ref)
    local s = tostring(ref)
    if type(ref) == "string" then return s end
    if S.names == nil then
      S.names = {}
      if type(hashName) == "function" then
        for nm in string.gmatch(KNOWN, "%S+") do
          local ok, h = pcall(hashName, nm)
          if ok and h ~= nil then S.names[tostring(h)] = nm end
        end
      end
    end
    local nm = S.names[s]
    if nm then return nm .. "(" .. s .. ")" end
    return s
  end

  local function elemId(e)
    local ok, id = pcall(function() return e.id end)
    if ok and id ~= nil then return tostring(id) end
    return nil
  end
  local function elemText(e)
    local f = field(e, "getText")
    if type(f) ~= "function" then return nil end
    local ok, t = pcall(f, e)
    if ok and type(t) == "string" and t ~= "" then return string.sub(t, 1, 28) end
    return nil
  end

  -- One line per ~900 chars: "d<depth>:<id>[=text]" for the menu's children (breadth first).
  local function dumpTree(tag, root)
    if root == nil then return end
    local out, len, count = {}, 0, 0
    local queue, depth, i = { root }, { 0 }, 1
    local function flush()
      if #out > 0 then log("tree " .. tag .. " " .. table.concat(out, " ")); out, len = {}, 0 end
    end
    while i <= #queue and count < TREE_NODES do
      local n, d = queue[i], depth[i]; i = i + 1
      if d > 0 then
        local id = elemId(n) or "?"
        local tx = elemText(n)
        local item = "d" .. d .. ":" .. id .. (tx and ("=" .. tx:gsub("%s", "_")) or "")
        out[#out + 1] = item; len = len + #item + 1; count = count + 1
        if len > 900 then flush() end
      end
      if d < TREE_DEPTH then
        local okF, c = pcall(function() return n:getFirstChild() end)
        local guard = 0
        while okF and c ~= nil and guard < 200 do
          queue[#queue + 1] = c; depth[#depth + 1] = d + 1; guard = guard + 1
          local okN, nx = pcall(function() return c:getNextSibling() end)
          if not okN then break end
          c = nx
        end
      end
    end
    flush()
    log("tree " .. tag .. " end (" .. count .. " widgets" .. (count >= TREE_NODES and ", capped" or "") .. ")")
  end

  local function getScreen()
    local getRoot = field(rawget(G, "LUI"), "GetRoot")
    if type(getRoot) == "function" then
      local ok, r = pcall(getRoot)
      if ok and r ~= nil then return r end
    end
    local pr = field(rawget(G, "LUI"), "primaryRoot")
    if pr ~= nil then return pr end
    local get = field(field(rawget(G, "LUI"), "UIRoot"), "GetRootForControllerIndex")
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

  -- Focused element: deepest element whose isInFocus() is true (whole tree up to FOCUS_NODES, only after an input press).
  local function scanFocus()
    if S.focusBroken then return end
    local root = getScreen()
    if root == nil then return end
    local probe = field(root, "isInFocus") or field(root, "IsInFocus")
    if type(probe) ~= "function" then
      S.focusBroken = true
      log("focus: no isInFocus on root element, focus logging off")
      return
    end
    local best, bestD, path = nil, -1, nil
    local queue, depth, parentIdx, i = { root }, { 0 }, { 0 }, 1
    while i <= #queue and i <= FOCUS_NODES do
      local n, d = queue[i], depth[i]
      local f = field(n, "isInFocus") or field(n, "IsInFocus")
      local okf, inF = false, false
      if type(f) == "function" then okf, inF = pcall(f, n) end
      if okf and inF == true and d > bestD then best, bestD, path = n, d, i end
      do
        local okF, c = pcall(function() return n:getFirstChild() end)
        local guard = 0
        while okF and c ~= nil and guard < 300 do
          queue[#queue + 1] = c; depth[#depth + 1] = d + 1; parentIdx[#parentIdx + 1] = i; guard = guard + 1
          local okN, nx = pcall(function() return c:getNextSibling() end)
          if not okN then break end
          c = nx
        end
      end
      i = i + 1
    end
    if best == nil or bestD < 1 then return end
    local chain, j = {}, path
    while j and j > 1 and #chain < 8 do
      chain[#chain + 1] = elemId(queue[j]) or "?"
      j = parentIdx[j]
    end
    local parts = {}
    for k = #chain, 1, -1 do parts[#parts + 1] = chain[k] end
    local s = table.concat(parts, " > ")
    local tx = elemText(best)
    if tx then s = s .. " [" .. tx .. "]" end
    if s ~= S.lastFocus then
      S.lastFocus = s
      log("focus " .. s)
    end
  end

  local function dumpApi()
    if S.apiDumped then return end
    S.apiDumped = true
    for _, pair in ipairs({ { "LUI.FlowManager", field(rawget(G, "LUI"), "FlowManager") },
      { "MenuBuilder", rawget(G, "MenuBuilder") or field(rawget(G, "LUI"), "MenuBuilder") } }) do
      local t = pair[2]
      if type(t) == "table" then
        local keys, n = {}, 0
        pcall(function()
          for k, v in pairs(t) do
            n = n + 1
            if n <= 160 then keys[#keys + 1] = tostring(k) .. (type(v) == "function" and "()" or "") end
          end
        end)
        log("api " .. pair[1] .. " keys(" .. n .. "): " .. table.concat(keys, " "))
      end
    end
  end

  local function wrapFn(owner, name, make)
    if type(owner) ~= "table" then return false end
    local orig, key = slot(owner, name)
    if type(orig) ~= "function" or S.wrapped[orig] then return false end
    local w = make(orig)
    S.wrapped[w] = true
    local ok = pcall(rawset, owner, key, w)
    if not ok or field(owner, name) ~= w then pcall(function() owner[key] = w end) end
    return field(owner, name) == w
  end

  local function argStr(v)
    if v == nil then return "nil" end
    local t = type(v)
    if t == "string" or t == "number" or t == "boolean" then return tostring(v) end
    if t == "table" then
      local id = elemId(v)
      return id and ("<" .. id .. ">") or "<table>"
    end
    return nameOf(v)
  end

  local function onBuilt(ref, menu)
    local s = tostring(ref)
    local mid = menu ~= nil and elemId(menu) or nil
    if not S.built[s] then
      S.built[s] = true; S.builtN = S.builtN + 1
      log("build " .. nameOf(ref) .. (mid and (" id=" .. mid) or "") .. " (#" .. S.builtN .. ")")
    end
    local pk = s
    if not S.pending[pk] and type(ref) == "string" and type(hashName) == "function" then
      local okh, h = pcall(hashName, ref)
      if okh and h ~= nil then pk = tostring(h) end
    end
    if menu ~= nil and S.pending[pk] then
      S.pending[pk] = nil
      S.dumpQueue = S.dumpQueue or {}
      S.dumpQueue[#S.dumpQueue + 1] = { tag = nameOf(ref), menu = menu, wait = 2 }
    end
  end

  local FLOW_FNS = { "RequestAddMenu", "RequestPopupMenu", "RequestLeaveMenu", "RequestLeaveMenuByName", "RequestRemoveMenu",
    "RequestCloseAllMenus", "RequestOpenMenu", "RequestRestoreMenu", "RequestErrorPopup", "OpenMenu", "CloseMenu",
    "PushMenu", "PopMenu", "GoBack", "LeaveMenu" }

  local function hookAll()
    if not S.alive then return end
    local lui = rawget(G, "LUI")
    for _, builder in ipairs({ rawget(G, "MenuBuilder") or false, field(lui, "MenuBuilder") or false }) do
      if type(builder) == "table" then
        wrapFn(builder, "BuildRegisteredType", function(orig)
          return function(ref, ...)
            local function after(menu, ...)
              if S.alive and enabled() then pcall(onBuilt, ref, menu); pcall(S.ensureTimer) end
              return menu, ...
            end
            return after(orig(ref, ...))
          end
        end)
      end
    end
    local flow = field(lui, "FlowManager")
    for _, fname in ipairs(FLOW_FNS) do
      wrapFn(flow, fname, function(orig)
        return function(...)
          if S.alive and enabled() then
            local a1, a2, a3 = ...
            pcall(function()
              -- RequestAddMenu(name, parent, controller, ...): the menu name is the first arg (or the second when a table comes first)
              local ref = a1
              if type(a1) == "table" and a2 ~= nil and type(a2) ~= "table" then ref = a2 end
              if fname ~= "RequestCloseAllMenus" and ref ~= nil and type(ref) ~= "table" then
                S.pending[tostring(ref)] = true
                if type(ref) == "string" and type(hashName) == "function" then
                  local okh, h = pcall(hashName, ref)
                  if okh and h ~= nil then S.pending[tostring(h)] = true end
                end
              end
              log(fname .. " " .. argStr(ref) .. "  args: " .. argStr(a1) .. ", " .. argStr(a2) .. ", " .. argStr(a3))
            end)
          end
          return orig(...)
        end
      end)
    end
    local root = field(lui, "UIRoot")
    wrapFn(root, "QueueInput", function(orig)
      return function(...)
        if S.alive and enabled() then
          local _, c, _, down = ...
          if down == true and (tonumber(c) or 0) == 0 then S.focusWant = 2 end
        end
        return orig(...)
      end
    end)
  end

  local function tick()
    if not enabled() then return end
    pcall(dumpApi)
    local q = S.dumpQueue
    if q and #q > 0 then
      local keep = {}
      for _, item in ipairs(q) do
        item.wait = item.wait - 1
        if item.wait <= 0 then pcall(dumpTree, item.tag, item.menu) else keep[#keep + 1] = item end
      end
      S.dumpQueue = keep
    end
    if S.focusWant > 0 then
      S.focusWant = S.focusWant - 1
      if S.focusWant == 0 then pcall(scanFocus) end
    end
  end

  local function startTimer()
    if not S.alive or S.timer then return end
    local scr = getScreen()
    if not scr then return end
    pcall(function()
      local t = LUI.UIElement.new()
      pcall(function() t:SetHandleMouse(false) end)
      scr:addElement(t)
      S.timer = t
      local function loop()
        if not S.alive or S.timer ~= t then return end
        pcall(hookAll)
        pcall(tick)
        local okp, par = pcall(function() return t:getParent() end)
        if okp and par == nil then S.timer = nil; return end
        local okw, anim = pcall(function() return t:Wait(250) end)
        if okw and anim then anim.onComplete = loop else S.timer = nil end
      end
      loop()
    end)
  end

  S.ensureTimer = function()
    if S.timer then
      local okp, par = pcall(function() return S.timer:getParent() end)
      if okp and par ~= nil then return end
      S.timer = nil
    end
    startTimer()
  end

  if type(K.onRequire) == "function" then
    K.onRequire(function()
      if S.alive then pcall(hookAll); pcall(startTimer) end
    end)
  end
  pcall(hookAll)
  pcall(startTimer)
  rawlog("loaded (default " .. (SPY_DEFAULT and "ON" or "OFF") .. "; dvar bw_menu_spy 1/0 overrides)")
end
