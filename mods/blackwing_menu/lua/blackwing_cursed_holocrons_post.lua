do
  local G = _G
  local clua = rawget(G, "CLUA")
  local hash = rawget(G, "xhash") or (type(clua) == "table" and clua.PushXHash)
  local asset = rawget(G, "xhashasset") or (type(clua) == "table" and clua.PushXHashAsset)
  if type(hash) ~= "function" then return end

  local previous = rawget(G, "BLACKWING_CURSED_HOLOCRONS")
  if previous then
    previous.alive = false
    if previous.close then pcall(previous.close) end
  end
  local M = { alive = true }
  rawset(G, "BLACKWING_CURSED_HOLOCRONS", M)

  local menuName = "RelicSelectMenu"
  local menuHash = hash("0xa9dc6b835240282b")
  local clickEvent = hash("0xe7eefe998522ec88")
  local firstRowY = 613
  local rowStride = 112
  local tileSize = 100
  local firstExtraX = 1664
  local extraColumns = 2
  local rewardArt = {
    "armor", "weapon", "upgrade", "ammo", "points", "crystal", "perk", "cache", "revive",
    "weapon", "points", "crystal", "perk", "points", "perk", "points", "ammo", "points",
    "cache", "revive", "weapon", "revive", "upgrade", "revive", "points", "crystal",
    "weapon", "armor", "perk", "points", "saber", "upgrade", "points", "champion", "champion",
  }
  local details = { x = 1463, right = 1841, top = 185, bottom = 425 }
  local classes = { "Grim", "Sinister", "Wicked" }
  local colors = { 0x72c6e3, 0xc2a0fb, 0xff8188 }
  local installed = setmetatable({}, { __mode = "k" })
  local icons = {}

  local function member(object, key)
    if object == nil then return nil end
    local ok, value = pcall(function() return object[key] end)
    if ok and value ~= nil then return value, key end
    local hashed = hash(key)
    ok, value = pcall(function() return object[hashed] end)
    if ok then return value, hashed end
  end

  local function log(message)
    local k = rawget(G, "KRONOS")
    if type(k) == "table" and type(k.log) == "function" then
      pcall(k.log, "blackwing holocrons: " .. message)
    end
  end

  local function menuIsRelics(ref)
    return ref == menuName or ref == menuHash or ref == hash(menuName)
  end

  local function catalog()
    local bw = rawget(G, "BLACKWING_MENU")
    return type(bw) == "table" and bw.holocrons or nil
  end

  local function picture(id, prefix)
    local name = (prefix or "bw_holo_") .. id
    if icons[name] == nil then
      local ok, material = pcall(function() return RegisterMaterial(asset and asset(name) or name) end)
      icons[name] = ok and material or false
    end
    return icons[name]
  end

  local function setBounds(ui, x, xmax, y, ymax)
    ui:SetAnchorsAndPosition(0, 1, 0, 1, x, xmax, y, ymax)
  end

  local function box(parent, x, xmax, y, ymax, rgb, alpha)
    local ui = LUI.UIImage.new()
    setBounds(ui, x, xmax, y, ymax)
    ui:SetRGB(rgb)
    ui:SetAlpha(alpha, 0)
    parent:addElement(ui)
    return ui
  end

  local function line(parent, font, size, rgb, align, x, xmax, y, ymax, content)
    local ui = LUI.UIStyledText.new()
    setBounds(ui, x, xmax, y, ymax)
    if font then pcall(function() ui:SetFont(font) end) end
    pcall(function() ui:SetFontSize(size) end)
    pcall(function() ui:SetAlignment(align) end)
    ui:SetRGB(rgb)
    ui:setText(content)
    parent:addElement(ui)
  end

  local function wrapText(value, limit)
    local lines, current = {}, ""
    for word in value:gmatch("%S+") do
      if current ~= "" and #current + #word + 1 > limit then
        lines[#lines + 1] = current
        current = ""
      end
      current = current == "" and word or (current .. " " .. word)
    end
    if current ~= "" then lines[#lines + 1] = current end
    return lines
  end

  local function clear(record)
    if record.panel then pcall(function() record.panel:closeTree() end) end
    record.panel = nil
    record.hits = {}
  end
  M.close = function()
    if M.current then clear(M.current) end
    M.current = nil
  end

  local function draw(record)
    local api = catalog()
    if not api then return end
    clear(record)
    local panel = LUI.UIElement.new()
    record.panel = panel
    setBounds(panel, 0, 1920, 0, 1080)
    pcall(function() panel:setPriority(1000) end)
    record.menu:addElement(panel)

    local font = member(rawget(G, "FONT_HANDLE"), "PrimaryBold")
    local function text(content, l, r, t, b, size, color, centered)
      line(panel, font, size, color, centered and 1 or 0, l, r, t, b, content)
    end
    local function hit(l, r, t, b, action)
      record.hits[#record.hits + 1] = { l = l, r = r, t = t, b = b, action = action }
      local ctor = member(member(LUI, "UIButton"), "new")
      if type(ctor) ~= "function" then return end
      local button = ctor()
      setBounds(button, l, r, t, b)
      pcall(function() button:SetHandleMouse(true) end)
      panel:addElement(button)
      local on = member(button, "addEventHandler") or member(button, "registerEventHandler")
      if type(on) == "function" then
        pcall(on, button, clickEvent, function() return M.activate(record, action) end)
      end
    end
    local points, count = api.points()
    local tier = math.min(#api.rewards, math.floor(points / 3))
    local stock = rawget(G, "BLACKWING_STOCK_RELICS") or {}
    local groupIndex = math.min(record.group or 0, #stock)
    local group = stock[groupIndex]
    local groupName = group and group.name or "CUSTOM MAP RELICS"
    local items = group and group.items or api.items

    local function useImage(name, prefix, left, right, top, bottom)
      local material = picture(name, prefix)
      if material then
        box(panel, left, right, top, bottom, 0xffffff, 1):setImage(material, 0)
      end
    end
    local function button(label, left, right, top, bottom, action)
      box(panel, left, right, top, bottom, 0x26344c, 1)
      text(label, left + 3, right - 3, top, bottom, 13, 0xffd48d, true)
      hit(left, right, top, bottom, action)
    end

    local rewardsPerPage = 6
    local maxPage = math.ceil(#api.rewards / rewardsPerPage)
    local page = record.rewardPage or 1
    local firstReward = (page - 1) * rewardsPerPage + 1
    box(panel, 445, 1455, 134, 417, 0x0d1522, 0.97)
    text("BLACKWING CURSED REWARDS  /  PREVIEW", 485, 1415, 140, 165, 16, 0xffd48d, true)
    for index = firstReward, math.min(firstReward + rewardsPerPage - 1, #api.rewards) do
      local slot = index - firstReward
      local x = 465 + (slot % 3) * 330
      local y = 173 + math.floor(slot / 3) * 102
      box(panel, x, x + 310, y, y + 95, 0x16243a, 1)
      local key = rewardArt[index]
      local prefix = (key == "saber" or key == "cache") and "bw_holo_" or "bw_tier_"
      useImage(key, prefix, x + 7, x + 87, y + 7, y + 87)
      local status = index > 18 and "PLANNED" or (tier >= index and "REACHED IN PREVIEW" or "REWARD PREVIEW")
      text("TIER " .. index .. "  /  " .. index * 3 .. " POINTS",
        x + 97, x + 305, y + 5, y + 22, 12, 0xffd48d)
      text(status, x + 97, x + 305, y + 23, y + 39, 10, 0xb8c7db)
      for i, detail in ipairs(wrapText(api.rewards[index], 30)) do
        local lineY = y + 40 + (i - 1) * 14
        text(detail, x + 97, x + 305, lineY, lineY + 15, 12, 0xffffff)
      end
    end
    button("< REWARDS", 458, 575, 383, 409, function()
      record.rewardPage = math.max(1, page - 1)
    end)
    text("TIERS " .. firstReward .. "-" .. math.min(page * rewardsPerPage, #api.rewards)
      .. " OF " .. #api.rewards .. "  /  " .. points .. " POINTS SELECTED",
      583, 1317, 384, 407, 13, 0xdbe7f6, true)
    button("REWARDS >", 1325, 1442, 383, 409, function()
      record.rewardPage = math.min(maxPage, page + 1)
    end)

    local function selectGroup(newIndex)
      record.group = newIndex
      record.relicPage = 1
      record.focus = nil
    end
    if #stock > 0 then
      button("< RELICS", 549, 659, 532, 559, function()
        selectGroup((groupIndex - 1) % (#stock + 1))
      end)
      button(groupName .. "  /  " .. (groupIndex + 1) .. " OF " .. (#stock + 1),
        668, 1232, 532, 559, function()
          selectGroup(groupIndex == 0 and 1 or 0)
        end)
      button("RELICS >", 1241, 1351, 532, 559, function()
        selectGroup((groupIndex + 1) % (#stock + 1))
      end)
    end

    local relicPage = record.relicPage or 1
    local relicPageCount = math.ceil(#items / (#classes * extraColumns))
    if relicPageCount > 1 then
      local function browse(step)
        record.relicPage = (relicPage - 1 + step) % relicPageCount + 1
        record.focus = nil
      end
      button("<", firstExtraX, firstExtraX + 35, 581, 608, function() browse(-1) end)
      text("RELICS " .. relicPage .. " / " .. relicPageCount,
        firstExtraX + 40, firstExtraX + 171, 581, 608, 12, 0xffd48d, true)
      button(">", firstExtraX + 176, firstExtraX + 211, 581, 608, function() browse(1) end)
    end

    local order, rowSize = {}, {}
    local firstItem = (relicPage - 1) * extraColumns + 1
    for row = 1, #classes do
      local rowItems = {}
      for _, h in ipairs(items) do
        if h.pts == row then rowItems[#rowItems + 1] = h end
      end
      local lastItem = math.min(#rowItems, firstItem + extraColumns - 1)
      rowSize[row] = math.max(0, lastItem - firstItem + 1)
      local t = firstRowY + (row - 1) * rowStride
      for itemIndex = firstItem, lastItem do
        local h = rowItems[itemIndex]
        order[#order + 1] = h
        local index = #order
        local x = firstExtraX + (itemIndex - firstItem) * (tileSize + 11)
        local right, bottom = x + tileSize, t + tileSize
        local selected = not group and api.selected(h)
        local focused = index == record.focus
        box(panel, x, right, t, bottom, selected and 0x66513e or 0x27374e, 1)
        box(panel, x, right, t, t + 3, colors[row], 1)
        if focused then box(panel, x, right, bottom - 3, bottom, 0xffd48d, 1) end
        useImage(h.art or h.id, nil, x + 16, right - 16, t + 16, bottom - 16)
        if selected then text("+", right - 21, right - 2, t + 4, t + 22, 13, 0xffd48d, true) end
        hit(x, right, t, bottom, function()
          record.focus = index
          if not group then api.select(h, not api.selected(h)) end
        end)
      end
    end
    record.order, record.rowSize, record.isStock = order, rowSize, group ~= nil

    local focus = order[record.focus]
    if not focus then return end
    local x, right, top = details.x, details.right, details.top
    box(panel, x, right, top, details.bottom, 0x0e1829, 1)
    box(panel, x, right, top, top + 3, 0xd49b58, 1)
    text("RELIC EFFECT PREVIEW", x + 15, right - 80, top + 12, top + 35, 14, 0xffd48d)
    if not group then
      button("CLEAR", right - 68, right - 8, top + 8, top + 36, function() M.clearSelections(record) end)
    end
    useImage(focus.art or focus.id, nil, x + 14, x + 104, top + 52, top + 142)
    text(focus.name, x + 113, right - 10, top + 49, top + 73, 15, 0xffffff)
    text(classes[focus.pts] .. "  /  " .. focus.pts .. (focus.pts == 1 and " point" or " points"),
      x + 113, right - 10, top + 75, top + 94, 12, colors[focus.pts])
    for i, detail in ipairs(wrapText(focus.desc, 34)) do
      local y = top + 96 + (i - 1) * 15
      text(detail, x + 113, right - 10, y, y + 15, 12, 0xd7e0ef)
    end
    local footer = focus.deed and ("BO3 unlock: " .. focus.deed)
      or (count .. " selected  /  " .. points .. " points  /  Preview Tier " .. tier)
    for i, detail in ipairs(wrapText(footer, 48)) do
      local y = top + 155 + (i - 1) * 16
      text(detail, x + 15, right - 12, y, y + 16, 12, 0xd7e0ef)
    end
  end

  local function redraw(record)
    local ok, err = pcall(draw, record)
    if not ok then
      clear(record)
      log("could not draw on RelicSelectMenu: " .. tostring(err))
    end
    return ok and record.panel ~= nil
  end

  function M.activate(record, action)
    if not M.alive or record ~= M.current then return false end
    local ok, err = pcall(action)
    if not ok then log(tostring(err)); return false end
    return redraw(record)
  end

  function M.clearSelections(record)
    local api = catalog()
    if not api then return end
    for _, h in ipairs(api.items) do
      if api.selected(h) then api.select(h, false) end
    end
  end

  local function activeRecord()
    local record = M.current
    if not (M.alive and record and record.panel) then return nil end
    local flow = member(rawget(G, "LUI"), "FlowManager")
    local inStack = member(flow, "IsInStack")
    if type(inStack) ~= "function" then return nil end
    local ok, present = pcall(inStack, menuHash)
    if not (ok and present == true) then return nil end
    local parent = member(record.menu, "getParent")
    if type(parent) == "function" then
      local found, value = pcall(parent, record.menu)
      if found and value == nil then return nil end
    end
    return record
  end

  function M.click(x, y)
    local record = activeRecord()
    if not record then return false end
    for _, hit in ipairs(record.hits) do
      if x >= hit.l and x <= hit.r and y >= hit.t and y <= hit.b then
        return M.activate(record, hit.action)
      end
    end
    if record.focus and y >= 600 and y <= 952 and x >= 395 and x <= 1655 then
      record.focus = nil
      redraw(record)
      return false
    end
    return record.focus ~= nil and x >= details.x and x <= details.right
      and y >= details.top and y <= details.bottom
  end

  function M.key(kn, bn)
    local record = activeRecord()
    if not record or not record.focus then return false end
    local rowWidth = record.rowSize[1] or 0
    local steps = { left=-1, leftarrow=-1, dpad_left=-1, right=1, rightarrow=1, dpad_right=1,
      up=-rowWidth, uparrow=-rowWidth, dpad_up=-rowWidth,
      down=rowWidth, downarrow=rowWidth, dpad_down=rowWidth }
    local step = steps[kn] or steps[bn]
    if step then
      record.focus = math.max(1, math.min(#record.order, record.focus + step))
    elseif kn == "escape" or kn == "backspace" or bn == "secondary" then
      record.focus = nil
      redraw(record)
      return false
    elseif kn == "enter" or kn == "return" or kn == "space" or bn == "primary" then
      local api = catalog()
      local h = record.order[record.focus]
      if api and h and not record.isStock then api.select(h, not api.selected(h)) end
    else
      return false
    end
    redraw(record)
    return true
  end

  local function attach(menu)
    if not M.alive or menu == nil or not catalog() then return end
    if M.current and M.current.menu == menu and M.current.panel then return end
    M.close()
    M.current = { menu = menu, hits = {} }
    if redraw(M.current) then log("attached to stock RelicSelectMenu") end
  end

  local function pack(...)
    return { n = select("#", ...), ... }
  end

  local function hookBuilder(builder)
    if type(builder) ~= "table" then return end
    local marks = installed[builder] or {}
    installed[builder] = marks
    if not marks.build then
      local original, key = member(builder, "BuildRegisteredType")
      if type(original) == "function" then
        local replacement = function(ref, ...)
          local result = pack(original(ref, ...))
          if M.alive and menuIsRelics(ref) then pcall(attach, result[1]) end
          return unpack(result, 1, result.n)
        end
        if pcall(function() builder[key] = replacement end) then marks.build = true end
      end
    end
    if not marks.register then
      local original, key = member(builder, "registerType")
      if type(original) == "function" then
        local replacement = function(ref, constructor, ...)
          if M.alive and menuIsRelics(ref) and type(constructor) == "function" then
            local build = constructor
            constructor = function(...)
              local result = pack(build(...))
              pcall(attach, result[1])
              return unpack(result, 1, result.n)
            end
          end
          return original(ref, constructor, ...)
        end
        if pcall(function() builder[key] = replacement end) then marks.register = true end
      end
    end
  end

  local function install()
    if not M.alive then return end
    hookBuilder(rawget(G, "MenuBuilder"))
    hookBuilder(member(rawget(G, "LUI"), "MenuBuilder"))
  end
  local kronos = rawget(G, "KRONOS")
  if type(kronos) == "table" and type(kronos.onRequire) == "function" then
    kronos.onRequire(install)
  end
  install()
end
