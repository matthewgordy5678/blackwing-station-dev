-- Blackwing Station: BLACKWING PASS page (BO3 battle pass ported to BO7 Kronos)
-- F9 (keyboard) or Aim (LT/L2) + D-pad Right (controller) opens / closes it, lobby or in-match.
-- Left/Right (A/D, D-pad) picks a tier, Q/E (LB/RB) jumps 10 tiers, Enter/Space (A) claims or equips, Esc / F9 closes.
-- 11-29 NATIVE TAB: also a 5th "BLACKWING PASS" tab on BO7's top Call of Duty bar (HOME / ALL GAMES / STORE /
-- BATTLE PASS). Same mechanism Kronos itself uses for its HUD-editor "PERK ICONS" and scoreboard "OBJECTIVE" tabs:
-- wrap LUI.TabManager.SetTabs and append one entry { name, focusFunction }. The main bar is recognised by the widget
-- being built (MainMenuTabs = FNV-1a64 "mainmenutabs" a4b3acf19c88894f, seen in poi_reg.log) or by its localized tab
-- names. Focusing our tab draws the pass page under the bar; any other tab hides it. Dvars: bw_bp_tab_mode
-- (auto = top bar + Zombies lobby bar | main | zm | all = every frontend tab bar | off), bw_bp_tab_sig (force: substring
-- of a "SetTabs" log line), bw_bp_tab_id (own = our own tab id hash, copy = reuse the template tab's id).
-- 11-29 PASS TAB fix: the tab entry is now a full copy of a real BO7 entry (id, parent, menuSound, focusCondition ...);
-- the old 3-field entry was accepted by SetTabs but never drawn. Also added after CAREER on the Zombies lobby bar
-- (PLAY | WEAPONS | OPERATORS | CAREER). Log: "tab added" / "tab drawn?" (read back of the bar's children) / "tab focused".
-- F9 full-screen page stays as a hidden extra (and works in a match).
-- 11-29 12:20 (owner: "won't come off the screen", "clicking other tabs does not change the screen"): the docked page
-- ate mouse clicks that reached QueueInput as "primary" (claim) / "left"; mouse input now always goes on to BO7. New
-- way off: X button (top right), BACK button (bottom right), Esc / B / right-click, F9 (closes when the page is up);
-- all of them hide the page and put the bar back on its first tab (MainMenuTabs:FocusTabByID). Safety net: BO7's
-- activeTabWidget changed for > 1 s -> page hidden (dvar bw_bp_safety 0 = off). Page sits on the screen root now
-- (bw_bp_dock_host menu = old), menu leave / close / bar rebuild drop every reference to BO7's bar first (crash guard).
-- Pictures still BO7's white stand-in (Kronos makes our textures only once the Zombies content loads) are hidden with
-- the text fallback showing and the page rebuilds when they resolve; log "picture <name> -> resolved yes/no".
-- Data: blackwing_battlepass_data_post.lua. XP / save: scripts/zm_blackwing_battlepass.gsc (dvars bw_bp_*).
-- Nothing is locked behind the pass (owner 11-28): rewards are extras.
-- 11-29 PASS LIKE BO7: the page is drawn in BO7's own Battle Pass layout (header top left, PASS XP BANK top right,
-- big reward preview centre, reward card strip, tier rail with checkmarks, page buttons). See "page" below.
-- Log: "page drawn in BO7 battle pass style (docked|full): ...".
do
  local G = _G
  local old = rawget(G, "BLACKWING_PASS")
  if type(old) == "table" and old.alive then
    old.alive = false
    if old.drop then pcall(old.drop) end
  end

  local B = { alive = true, open = false, sel = 1, ms = 0, panel = nil, root = nil, toast = nil, toastUntil = 0, lastMsg = nil }
  -- 11-29 PHOTOS: "pictures ready" survives a Lua reload in the same game session (see imagesReady below)
  if type(old) == "table" and old.imgReady then B.imgReady = true; B.imgWhy = old.imgWhy; B.logPos = old.logPos end
  rawset(G, "BLACKWING_PASS", B)

  local CL = rawget(G, "CLUA")
  local hashName = rawget(G, "xhash") or rawget(G, "PushXHash") or (type(CL) == "table" and CL.PushXHash)
  local hashDvar = rawget(G, "xhashdvar") or rawget(G, "PushXHashDvar") or (type(CL) == "table" and CL.PushXHashDvar)
  local hashAsset = rawget(G, "xhashasset") or (type(CL) == "table" and CL.PushXHashAsset)

  local function log(s)
    local K = rawget(G, "KRONOS")
    if type(K) == "table" and type(K.log) == "function" then pcall(K.log, "blackwing pass: " .. tostring(s)) end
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

  local function setDvar(name, val)
    local s = tostring(val)
    local D = rawget(G, "Dvar")
    local key = name
    if type(hashDvar) == "function" then
      local ok, h = pcall(hashDvar, name)
      if ok and h ~= nil then key = h end
    end
    local f = field(D, "SetDvarString")
    if type(f) == "function" then pcall(f, key, s) end
    local exec = field(rawget(G, "Engine"), "ExecNow") or field(rawget(G, "Engine"), "0xeb81a5136c5503e4")
    if type(exec) == "function" then pcall(exec, "set " .. name .. " \"" .. s .. "\"", 0) end
  end

  local function inMatch()
    local f = field(rawget(G, "Engine"), "InFrontend")
    if type(f) ~= "function" then return false end
    local ok, v = pcall(f)
    return ok and v == false
  end

  local function getScreen()
    local L = rawget(G, "LUI")
    local getRoot = field(L, "GetRoot")
    if type(getRoot) == "function" then
      local ok, r = pcall(getRoot)
      if ok and r ~= nil then return r end
    end
    local pr = field(L, "primaryRoot")
    if pr ~= nil then return pr end
    local get = field(field(L, "UIRoot"), "GetRootForControllerIndex")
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

  -- 11-29 PHOTOS ("the battle pass needs photos of what it is"). poi_reg.log 14:46 (pid 14448): the page was drawn on
  -- the CoD HQ top bar at line 3885, but Kronos made ALL its image textures (1869, ours included: "images: bw_bp_essence
  -- texture", "images: bw_face_bf17_han texture" ...) only at line 3968+, after "lua: challenge state" = when Black Ops 7
  -- itself loads. Every RegisterMaterial before that hands back BO7's grey/white placeholder, and the old stand-in compare
  -- could not see it (every unknown name gets its own material: all logged "resolved yes").
  -- Now NO picture is asked for until Kronos has made them (imagesReady). Until then the page draws its own fallbacks
  -- (hero initials, E coin, title / perk badges) plus a line saying the photos come once Black Ops 7 has loaded; the
  -- moment they are ready the material cache is emptied and the page is rebuilt with the real photos.
  -- Ready when (first one wins, kept across Lua reloads in the same game): poi_reg.log shows "images: bw_bp_essence
  -- texture" / "images: bw_face_" after this run's "---- pid" line (read with io when Kronos's Lua has it), or the
  -- Zombies lobby bar was built, or we are in a match. Dvar bw_bp_img_ready 1 / 0 forces it.
  local mats = {}
  local function markReady(why)
    if B.imgReady then return end
    B.imgReady = true; B.imgWhy = why
    for k in pairs(mats) do mats[k] = nil end
    B.standInAt = nil
    log("photos ready: " .. tostring(why) .. " (page " .. (B.panel and "rebuilt with the photos" or "not on screen") .. ")")
    B.wantRebuild = true
  end
  local function imagesReady()
    local f = getDvar("bw_bp_img_ready", "")
    if f == "1" then return true elseif f == "0" then return false end
    if B.imgReady then return true end
    if inMatch() then markReady("in a match"); return true end
    return false
  end
  local function scanLog()
    if B.imgReady or B.logScanOff then return end
    local IO = rawget(G, "io")
    local open = type(IO) == "table" and IO.open
    if type(open) ~= "function" then
      B.logScanOff = true; log("photos: no io library in this Lua, waiting for the Zombies lobby / a match instead")
      return
    end
    local okO, fh = pcall(open, "poi_reg.log", "rb")
    if not okO or not fh then
      B.logScanOff = true; log("photos: poi_reg.log not readable (" .. tostring(fh) .. "), waiting for the Zombies lobby / a match instead")
      return
    end
    local found = false
    pcall(function()
      local size = fh:seek("end")
      local from = B.logPos or 0
      if from > size then from = 0 end
      if size - from > 8000000 then from = size - 8000000 end
      fh:seek("set", from)
      local chunk = fh:read(size - from) or ""
      if from == 0 then   -- only this game run: text after the last "---- pid" header
        local last, pos = nil, 1
        for _ = 1, 50 do
          local a = string.find(chunk, "---- pid", pos, true)
          if not a then break end
          last = a; pos = a + 8
        end
        if last then chunk = string.sub(chunk, last) end
      end
      B.logPos = math.max(0, size - 80)
      found = (string.find(chunk, "images: bw_bp_essence texture", 1, true) ~= nil)
        or (string.find(chunk, "images: bw_face_", 1, true) ~= nil)
    end)
    pcall(function() fh:close() end)
    if found then markReady("Kronos made our textures (poi_reg.log)") end
  end

  local function getMat(name)
    if not name or name == "" then return nil end
    if not imagesReady() then return nil end   -- never ask before Kronos has made them (BO7 caches the placeholder)
    local c = mats[name]
    if c == nil or B.ms - c.at >= 2000 then
      local ok, m = pcall(function() return RegisterMaterial(hashAsset and hashAsset(name) or name) end)
      c = { m = (ok and m) or false, at = B.ms }
      mats[name] = c
    end
    return c.m or nil
  end

  local function makeFont()
    local fonts = rawget(G, "FONT_HANDLE")
    return field(fonts, "PrimaryBold") or field(fonts, "TertiaryMedium") or field(fonts, "SecondaryRegular")
  end

  local function rect(parent, rgb, a, l, r, t, b)
    local e = LUI.UIImage.new()
    e:SetAnchorsAndPosition(0, 1, 0, 1, math.floor(l), math.floor(r), math.floor(t), math.floor(b))
    e:SetRGB(rgb); e:SetAlpha(a, 0)
    parent:addElement(e)
    return e
  end

  -- 11-29 12:15 stand-in compare (kept as a second check; dvar bw_bp_img_check 0 = off): a material equal to the one of
  -- a name that surely does not exist = not loaded.
  local function standIn()
    if B.standInAt == nil or B.ms - B.standInAt >= 2000 then
      local ok, m = pcall(function() return RegisterMaterial(hashAsset and hashAsset("bw_bp_no_such_image_zz") or "bw_bp_no_such_image_zz") end)
      local s = (ok and m ~= nil) and tostring(m) or false
      if s and not s:find("%x%x%x%x") then s = false end   -- no address in the text: can't compare, trust all
      B.standIn = s; B.standInAt = B.ms
    end
    return B.standIn
  end
  local function resolved(m)
    if not m then return false end
    if getDvar("bw_bp_img_check", "1") == "0" then return true end
    local s = standIn()
    return not (s and tostring(m) == s)
  end
  local picLog = {}
  local function notePic(name, m, ok)
    local st = ok and "yes" or (imagesReady() and "no" or "waiting for Kronos")
    if picLog[name] == st then return end
    picLog[name] = st
    log("picture " .. tostring(name) .. " -> resolved " .. st .. (m and (" (" .. tostring(m) .. ")") or ""))
  end

  local function pic(parent, name, a, l, r, t, b, rgb)
    local m = getMat(name)
    local ok = resolved(m)
    notePic(name, m, ok)
    B.pics = B.pics or {}
    if not m then B.pics[#B.pics + 1] = { name = name, ok = false }; return nil end
    local e = LUI.UIImage.new()
    e:SetAnchorsAndPosition(0, 1, 0, 1, math.floor(l), math.floor(r), math.floor(t), math.floor(b))
    if ok then
      e:setImage(m, 0)
      if rgb then pcall(function() e:SetRGB(rgb) end) end
      e:SetAlpha(a, 0)
    else
      e:SetAlpha(0, 0)
    end
    parent:addElement(e)
    B.pics[#B.pics + 1] = { e = e, name = name, ok = ok }
    return ok and e or nil   -- nil: the caller draws its fallback
  end

  local function label(parent, font, size, rgb, align, l, r, t, b, text)
    local e = LUI.UIStyledText.new()
    e:SetAnchorsAndPosition(0, 1, 0, 1, math.floor(l), math.floor(r), math.floor(t), math.floor(b))
    if font then pcall(function() e:SetFont(font) end) end
    pcall(function() e:SetFontSize(size) end)
    pcall(function() e:SetAlignment(align) end)
    e:SetRGB(rgb)
    pcall(function() e:setText(text or "") end)
    parent:addElement(e)
    return e
  end

  -- ---------------- pass state (dvars from the GSC) ----------------
  local function data()
    local P = rawget(G, "BLACKWING_PASS_DATA")
    if type(P) == "table" and type(P.tiers) == "table" then return P end
    return { season = 0, season_name = "SEASON 0", clock_text = "", tier_xp = 5000, tiers = {} }
  end
  -- 11-29 PASS MAKER: total XP needed for tier i (the tier's own xp, written by tools\battlepass_maker.pyw only when
  -- tiers cost different XP; else i x tier_xp, the same numbers as before)
  local function needXp(P, i)
    local t = P.tiers[i]
    local v = type(t) == "table" and tonumber(t.xp) or nil
    if v then return v end
    return i * (P.tier_xp or 5000)
  end

  local function state()
    local P = data()
    local n = #P.tiers
    local xpStr = getDvar("bw_bp_xp", "")
    local xp = tonumber(xpStr) or 0
    local tier = 0
    for i = 1, n do
      if xp >= needXp(P, i) then tier = i end
    end
    local claimed = getDvar("bw_bp_claimed", "")
    if #claimed < n then claimed = claimed .. string.rep("0", n - #claimed) end
    return {
      P = P, n = n, xp = xp, tier = tier, synced = (xpStr ~= ""), claimed = claimed,
      title = getDvar("bw_bp_title", ""), card = getDvar("bw_bp_card", ""),
    }
  end

  local function rewardName(t)
    if not t then return "" end
    if t.kind == "essence" then return "+" .. tostring(t.amount) .. " ESSENCE" end
    if t.kind == "title" then return "TITLE: " .. string.upper(t.name or "") end
    if t.kind == "card" then return "CARD: " .. string.upper(t.name or "") end
    if t.kind == "badge" then return "BADGE: " .. string.upper(t.name or "") end
    return string.upper(tostring(t.name or t.kind))
  end

  local function rewardDesc(t)
    if not t then return "" end
    if t.desc then return t.desc end
    if t.kind == "essence" then return "Once claimed: +" .. tostring(t.amount) .. " starting Essence at the start of every Zombies match." end
    if t.kind == "title" then return "A title for your Blackwing Pass. Claim it, then press Enter again to equip it." end
    if t.kind == "card" then return "A portrait calling card for your Blackwing Pass. Claim it, then press Enter again to equip it." end
    if t.kind == "badge" then return "A " .. tostring(t.name) .. " perk badge (in BO3 this tier gave the perk; on BO7 it is a keepsake)." end
    return ""
  end

  -- 11-29 PHOTOS: hero cards take the portrait from the Character Maker data (BLACKWING_ALL_HEROES img, files in
  -- mods\blackwing_menu\images, loaded by bare name); the data file's img is kept when it is one of those portraits,
  -- else the hero is found by name (the BATTLEFRONT II 2017 version first). Perks take the perk icon from
  -- BLACKWING_BO7_PERKS (bw_perk_*); Essence = bw_bp_essence; titles = bw_bp_title (or the tier's own img).
  local heroImgs
  local function heroImg(t)
    local H = rawget(G, "BLACKWING_ALL_HEROES")
    if type(H) ~= "table" then return t.img end
    if not heroImgs then
      heroImgs = { byImg = {}, byName = {} }
      for _, h in ipairs(H) do
        if type(h) == "table" and type(h.img) == "string" and h.img ~= "" then
          heroImgs.byImg[h.img] = true
          local nm = string.upper(tostring(h.name or ""))
          local base = string.gsub(nm, "%s*%(.*%)%s*$", "")
          if heroImgs.byName[base] == nil or string.find(nm, "BATTLEFRONT II 2017", 1, true) then heroImgs.byName[base] = h.img end
        end
      end
    end
    if t.img and heroImgs.byImg[t.img] then return t.img end
    return heroImgs.byName[string.upper(tostring(t.name or ""))] or t.img
  end
  local function rewardImg(t)
    if not t then return nil end
    if t.kind == "card" then return heroImg(t) end
    if t.kind == "perk" then
      local list = rawget(G, "BLACKWING_BO7_PERKS")
      if type(list) == "table" and t.perk then
        for _, pk in ipairs(list) do
          if type(pk) == "table" and pk.id == t.perk and type(pk.icon) == "string" then return pk.icon end
        end
      end
      return t.img
    end
    if t.img then return t.img end
    if t.kind == "essence" then return "bw_bp_essence" end
    if t.kind == "title" then return "bw_bp_title" end
    return nil
  end

  local function isClaimed(s, i) return string.sub(s.claimed, i, i) == "1" end

  local function activate()
    local s = state()
    local i = B.sel
    local t = s.P.tiers[i]
    if not t then return end
    if i > s.tier then
      B.note = "Tier " .. i .. " needs " .. tostring(needXp(s.P, i) - s.xp) .. " more XP. Play Zombies to earn it."
      return
    end
    if not isClaimed(s, i) then
      local c = string.sub(s.claimed, 1, i - 1) .. "1" .. string.sub(s.claimed, i + 1)
      setDvar("bw_bp_claimed", c)
      B.note = "Claimed tier " .. i .. ": " .. rewardName(t) .. (inMatch() and "" or "  (saved at your next Zombies match)")
      log("claimed tier " .. i)
      return
    end
    if t.kind == "title" then
      local v = (s.title == t.name) and "" or t.name
      setDvar("bw_bp_title", v)
      B.note = (v == "") and "Title removed" or ("Title equipped: " .. t.name)
    elseif t.kind == "card" then
      local v = (s.card == t.img) and "" or t.img
      setDvar("bw_bp_card", v)
      B.note = (v == "") and "Card removed" or ("Card equipped: " .. t.name)
    else
      B.note = "Tier " .. i .. " is already claimed."
    end
  end

  -- ---------------- page ----------------
  -- 11-29 PASS LIKE BO7 (owner sent BO7 Season 2's Battle Pass page): same layout as BO7's own pass page.
  --   top left   = "BLACKWING PASS" + season name + clock (BO7: BATTLE PASS / season / days left)
  --   top right  = PASS XP BANK with BO7's own XP token icon (BO7: TOKEN BANK 20)
  --   centre     = big preview of the selected reward (BO7: 3D operator preview; ours = the hero portrait, there are no
  --                Star Wars 3D models), its name + rarity / type ("EPIC / HERO CALLING CARD", BO7: "SAGE / OPERATOR SKIN")
  --                and the CLAIM / EQUIP button; right = what is equipped
  --   middle     = reward card strip, 10 per page, rarity-coloured like BO7's loot cards, check / lock corner icons
  --   bottom     = tier rail 1..10 with checkmarks and "NEW HERO" / "FREE PERK" tags (BO7: "NEW WEAPON"), then page
  --                buttons TIERS 1-10 / 11-20 / 21-30 (BO7: OVERVIEW / BLACKCELL / INSTANT REWARDS) and BACK.
  -- Why not BO7's real page: PagedBattlePassMenu (luafile_4aec2dd6033eb279) is only a loader that waits for the online
  -- _DataSources.frontend.battle_pass model (AE user state, loot ids, token spend through Commerce; see
  -- luafile_1091412182e144a0). Our rewards are not BO7 loot items, and faking that model would also change BO7's own pass.
  -- BO7 pieces reused: its fonts (FONT_HANDLE), its stock images icon_xp_token, battlepass_lock and
  -- challenges_challenge_complete_check (frontend_ui; text / plain fallback when a picture is not loaded). Claim / equip / save logic is unchanged (activate(), dvars bw_bp_*, zm_blackwing_battlepass.gsc).
  local X0, W = 40, 1840
  local CELLS, CELL_W, CELL_H, CELL_GAP = 10, 160, 196, 8
  local C = { bg = 0x0b0d11, panel = 0x15181e, panel2 = 0x1f232b, line = 0x2e333c, white = 0xffffff, grey = 0x9aa3ad,
    dim = 0x5c646f, accent = 0xff7a1a, green = 0x5fd36b, cyan = 0x6fd3ff, black = 0x000000 }
  local RARITY = {
    common = { "COMMON", 0x9aa3ad }, uncommon = { "UNCOMMON", 0x47c26b }, rare = { "RARE", 0x3d8bff },
    epic = { "EPIC", 0xa75cff }, legendary = { "LEGENDARY", 0xffa21f }, ultra = { "ULTRA", 0xff4d3d },
  }
  local KIND_LABEL = { essence = "ESSENCE BONUS", card = "HERO CALLING CARD", title = "PLAYER TITLE", perk = "FREE PERK", badge = "BADGE" }
  local KIND_SHORT = { essence = "ESSENCE", card = "CALLING CARD", title = "TITLE", perk = "PERK", badge = "BADGE" }
  local RAIL_TAG = { essence = "ESSENCE", card = "NEW HERO", title = "NEW TITLE", perk = "FREE PERK", badge = "BADGE" }

  -- rarity: data field t.rarity wins; else by kind (last tier = ULTRA, like BO7's final pass reward)
  local function rarityOf(t, i, n)
    if not t then return RARITY.common end
    local r = t.rarity
    if not r then
      if i == n then r = "ultra"
      elseif t.kind == "essence" then
        local a = tonumber(t.amount) or 0
        r = (a >= 1000 and "legendary") or (a >= 750 and "epic") or (a >= 500 and "rare") or "uncommon"
      elseif t.kind == "card" then r = "epic"
      elseif t.kind == "perk" then r = "legendary"
      elseif t.kind == "title" then r = "rare"
      else r = "common" end
    end
    return RARITY[r] or RARITY.common
  end
  local function commas(v)
    local out = tostring(math.floor(tonumber(v) or 0))
    for _ = 1, 6 do
      local k
      out, k = string.gsub(out, "^(-?%d+)(%d%d%d)", "%1,%2")
      if k == 0 then break end
    end
    return out
  end
  local function shortName(t)
    if not t then return "" end
    if t.kind == "essence" then return "+" .. commas(t.amount) .. " ESSENCE" end
    return string.upper(tostring(t.name or t.kind))
  end
  local function clip(s, n)
    s = tostring(s or "")
    if #s > n then return string.sub(s, 1, n - 2) .. ".." end
    return s
  end
  local function wrapText(s, maxc)
    local lines, cur = {}, ""
    for w in tostring(s or ""):gmatch("%S+") do
      if cur == "" then cur = w
      elseif #cur + 1 + #w <= maxc then cur = cur .. " " .. w
      else lines[#lines + 1] = cur; cur = w end
    end
    if cur ~= "" then lines[#lines + 1] = cur end
    return lines
  end
  local function bodyFont()
    local fonts = rawget(G, "FONT_HANDLE")
    return field(fonts, "SecondaryRegular") or field(fonts, "PrimaryRegular") or makeFont()
  end
  -- claimed / equipped / ready (reached, not claimed) / locked
  local function tierState(s, i, t)
    if isClaimed(s, i) then
      if (t.kind == "title" and s.title ~= "" and s.title == t.name) or (t.kind == "card" and t.img and s.card == t.img) then
        return "equipped"
      end
      return "claimed"
    end
    if i <= s.tier then return "ready" end
    return "locked"
  end
  local function essenceBonus(s)
    local sum = 0
    for i, t in ipairs(s.P.tiers) do
      if t.kind == "essence" and isClaimed(s, i) then sum = sum + (tonumber(t.amount) or 0) end
    end
    return sum
  end

  local function initials(name)
    local out = ""
    for w in tostring(name or ""):gmatch("%a+") do
      out = out .. string.upper(string.sub(w, 1, 1))
      if #out >= 2 then break end
    end
    if #out < 2 then out = string.upper(string.sub(tostring(name or "?"), 1, 2)) end
    return out
  end
  -- the reward's photo; until Kronos has made the pictures (or if one is missing) a drawn badge in its rarity colour
  local function art(parent, t, i, n, l, r, tp, b, a)
    local img = rewardImg(t)
    if img and pic(parent, img, a, l, r, tp, b) then return true end
    local rar = rarityOf(t, i, n)
    local w, h = r - l, b - tp
    local f = makeFont()
    if t.kind == "essence" then
      rect(parent, 0xffc23a, a, l + w * 0.12, r - w * 0.12, tp + h * 0.12, b - h * 0.12)
      rect(parent, 0xb07a10, a, l + w * 0.2, r - w * 0.2, tp + h * 0.2, b - h * 0.2)
      local sz = math.floor(h * 0.42)
      label(parent, f, sz, 0xffe9a8, 1, l, r, tp + (h - sz) / 2, tp + (h + sz) / 2, "E")
    else
      rect(parent, rar[2], 0.30 * a, l, r, tp, b)
      rect(parent, rar[2], a, l, r, b - math.max(3, math.floor(h * 0.03)), b)
      local txt
      if t.kind == "card" then txt = initials(t.name)
      elseif t.kind == "perk" then txt = "PERK"
      elseif t.kind == "title" then txt = "TITLE"
      else txt = string.upper(tostring(t.kind)) end
      local sz = (t.kind == "card") and math.floor(h * 0.42) or math.floor(h * 0.18)
      label(parent, f, sz, C.white, 1, l, r, tp + (h - sz) / 2, tp + (h + sz) / 2, txt)
    end
    return false
  end

  local function drop()
    if B.panel then pcall(function() B.panel:closeTree() end) end
    B.panel = nil
    B.builtMode = nil
    B.pics = nil
    B.hits = {}
  end
  -- forget a page that sat inside a BO7 menu which is being torn down: never call into its elements again
  local function forget()
    B.panel = nil; B.builtMode = nil; B.pics = nil; B.hits = {}
  end

  -- docked = our tab on BO7's top bar is focused (page drawn under the bar, inside BO7's frontend)
  local function otherPageUp()
    local F = rawget(G, "BLACKWING_FRONTEND")
    if type(F) == "table" and F.alive and F.wanted then return true end
    local M = rawget(G, "BLACKWING_MENU")
    if type(M) == "table" and M.alive and (M.open or M.fizzOpen) then return true end
    local O = rawget(G, "BLACKWING_OPERATORS")
    if type(O) == "table" and O.alive and O.open then return true end
    return false
  end
  local function dockedVisible()
    return B.docked == true and not B.open and not inMatch() and not otherPageUp()
  end
  local function wantMode()
    if B.open then return "full" end
    if dockedVisible() then return "docked" end
    return nil
  end
  B.drop = function()
    drop()
    if B.toast then pcall(function() B.toast:closeTree() end) end
    B.toast = nil
  end

  -- 11-29 12:20 CLOSE: the page had no way off the screen with the mouse. closePage() hides it (both modes) and puts
  -- BO7's bar back on its first tab (HOME / PLAY) through MainMenuTabs' own FocusTabByID. B.closeFn is set below.
  local function closePage(why)
    if B.closeFn then return B.closeFn(why) end
    B.open = false; B.docked = false; drop()
  end
  local function hit(l, r, t, b, fn) B.hits[#B.hits + 1] = { l = l, r = r, t = t, b = b, fn = fn } end

  local build
  build = function()
    drop()
    B.hits = {}
    local mode = wantMode()
    if not mode then return end
    local docked = (mode == "docked")
    local Y0, H = 90, 900
    if docked then   -- below BO7's top tab bar (its real bottom edge when we could read it at focus time)
      Y0, H = 150, 860
      if type(B.barBottom) == "number" and B.barBottom > Y0 and B.barBottom <= 210 then Y0 = math.floor(B.barBottom) + 6 end
    end
    local scr = getScreen()
    if not scr then return end
    local s = state()
    local P = s.P
    if B.sel < 1 then B.sel = 1 end
    if B.sel > s.n then B.sel = math.max(1, s.n) end

    -- docked: add the page to BO7's own menu that holds the tab bar (popups then draw over it and it closes with it)
    -- 11-29 12:20 BACK-NAV CRASH guard: by default the page now sits on the screen root, never inside BO7's menu, so
    -- leaving / rebuilding that menu can't leave us holding (and later closing) a torn-down widget.
    -- Dvar bw_bp_dock_host menu = old behaviour (inside the menu that holds the bar).
    local host = scr
    if docked and B.tabOwner ~= nil and getDvar("bw_bp_dock_host", "root") == "menu" then
      local e = B.tabOwner
      for _ = 1, 40 do
        local ok, up = pcall(function() return e:getParent() end)
        if not ok or up == nil then break end
        if up == scr then host = e; B.ownerAttached = true; break end
        e = up
      end
    end
    local p = LUI.UIElement.new()
    pcall(function() p:SetHandleMouse(true) end)
    pcall(function() p:setPriority(docked and 1200 or 1300) end)
    p:SetAnchorsAndPosition(0, 1, 0, 1, X0, X0 + W, Y0, Y0 + H)
    B.onRoot = (host == scr)
    B.ownerWanted = docked and getDvar("bw_bp_dock_host", "root") == "menu"
    if not pcall(function() host:addElement(p) end) then scr:addElement(p); B.onRoot = true end
    B.panel = p; B.root = scr; B.builtMode = mode
    local font = makeFont()
    local body = bodyFont()
    local function hitp(l, r, t, b, fn) hit(X0 + l, X0 + r, Y0 + t, Y0 + b, fn) end
    -- click a card / rail node: select it; click the selected one again: claim / equip
    local function pick(i)
      return function()
        if B.sel == i then activate() else B.sel = i; B.note = nil end
        pcall(build)
      end
    end

    local tierXp = P.tier_xp or 5000
    local base = (s.tier >= 1) and needXp(P, s.tier) or 0
    local span = (s.tier < s.n) and (needXp(P, s.tier + 1) - base) or tierXp
    if span <= 0 then span = tierXp end
    local into = (s.tier < s.n) and (s.xp - base) or span
    local frac = math.max(0, math.min(1, into / span))

    -- backdrop
    rect(p, C.bg, 0.97, 0, W, 0, H)
    rect(p, C.line, 1, 0, W, 0, 2)

    -- ===== header, top left (BO7: BATTLE PASS / season / days left) =====
    label(p, font, 46, C.white, 0, 40, 960, 8, 60, "BLACKWING PASS")
    label(p, font, 20, C.accent, 0, 40, 960, 62, 86, string.upper(P.season_name or ""))
    label(p, body, 16, C.grey, 0, 40, 960, 88, 108, string.upper(P.clock_text or ""))

    -- ===== PASS XP BANK, top right (BO7: TOKEN BANK) =====
    local tbL, tbR = W - 560, W - 92
    rect(p, C.panel, 0.95, tbL, tbR, 10, 90)
    rect(p, C.accent, 1, tbL, tbL + 4, 10, 90)
    if not pic(p, "icon_xp_token", 1, tbL + 14, tbL + 80, 17, 83) then
      rect(p, C.panel2, 1, tbL + 14, tbL + 80, 17, 83)
      label(p, font, 26, C.white, 1, tbL + 14, tbL + 80, 36, 64, "XP")
    end
    label(p, font, 16, C.grey, 0, tbL + 94, tbR - 12, 16, 36, "PASS XP BANK")
    label(p, font, 34, C.white, 0, tbL + 94, tbR - 12, 38, 78, s.synced and commas(s.xp) or "--")
    label(p, font, 18, C.accent, 2, tbL + 94, tbR - 16, 16, 38, "TIER " .. s.tier .. " / " .. s.n)
    label(p, body, 14, C.grey, 2, tbL + 94, tbR - 16, 60, 80, "+" .. commas(essenceBonus(s)) .. " ESSENCE / MATCH")

    -- CLOSE (X), top right; click / Esc / B / right-click
    rect(p, C.panel2, 0.95, W - 76, W - 16, 10, 70)
    rect(p, C.line, 1, W - 76, W - 16, 68, 70)
    label(p, font, 34, C.white, 1, W - 76, W - 16, 20, 60, "X")
    hitp(W - 80, W - 12, 6, 74, function() closePage("X clicked") end)
    label(p, body, 13, C.dim, 2, W - 1100, W - 16, 96, 114, docked
      and "CLICK A CARD / LEFT - RIGHT: TIER   |   UP / DOWN: 10 TIERS   |   CLICK AGAIN / ENTER / A: CLAIM - EQUIP   |   ESC / B / RIGHT-CLICK: BACK"
      or "LEFT / RIGHT: TIER   |   Q / E: 10 TIERS   |   ENTER / A: CLAIM - EQUIP   |   ESC / B / RIGHT-CLICK / X / F9: CLOSE")

    local t = P.tiers[B.sel]
    local st = t and tierState(s, B.sel, t) or "locked"
    local rar = rarityOf(t, B.sel, s.n)

    -- ===== left: selected reward (BO7: "SAGE / OPERATOR SKIN") + CLAIM / EQUIP button + tier progress =====
    if t then
      label(p, font, 20, C.accent, 0, 40, 640, 128, 152, "TIER " .. B.sel)
      local nm = shortName(t)
      label(p, font, (#nm > 16) and 34 or 48, C.white, 0, 40, 530, 154, 208, nm)
      -- the reward's photo next to its name (bottom-left detail)
      rect(p, C.panel2, 1, 538, 662, 126, 250)
      art(p, t, B.sel, s.n, 540, 660, 128, 248, (st == "locked") and 0.6 or 1)
      label(p, font, 20, rar[2], 0, 40, 530, 212, 236, rar[1] .. "  /  " .. (KIND_LABEL[t.kind] or string.upper(tostring(t.kind))))
      local lines = wrapText(rewardDesc(t), 54)
      for k = 1, math.min(3, #lines) do
        label(p, body, 18, C.grey, 0, 40, 660, 246 + (k - 1) * 24, 268 + (k - 1) * 24, lines[k])
      end
      local bl, br, bt, bb = 40, 380, 332, 384
      local txt, fill, tc
      if st == "ready" then txt, fill, tc = "CLAIM", C.accent, C.black
      elseif st == "equipped" then txt, fill, tc = "UNEQUIP", C.white, C.black
      elseif st == "claimed" then
        if t.kind == "title" or t.kind == "card" then txt, fill, tc = "EQUIP", C.white, C.black
        else txt, fill, tc = "CLAIMED", C.panel2, C.green end
      else txt, fill, tc = "LOCKED", C.panel2, C.grey end
      rect(p, fill, 1, bl, br, bt, bb)
      label(p, font, 24, tc, 1, bl, br, bt + 13, bb - 13, txt)
      label(p, body, 16, C.dim, 0, br + 14, 660, bt + 17, bt + 37, "[ENTER] / (A)")
      hitp(bl, br, bt, bb, function() activate(); pcall(build) end)
      local why, wc
      if st == "equipped" then why, wc = "EQUIPPED", C.cyan
      elseif st == "claimed" then why, wc = "OWNED", C.green
      elseif st == "ready" then why, wc = "TIER REACHED: CLAIM IT", C.accent
      else why, wc = commas(needXp(P, B.sel) - s.xp) .. " XP TO UNLOCK", C.grey end
      label(p, font, 18, wc, 0, 40, 660, 394, 416, why)
    end
    label(p, font, 16, C.grey, 0, 40, 660, 432, 452, (s.tier < s.n) and ("PROGRESS TO TIER " .. (s.tier + 1)) or "PASS COMPLETE")
    rect(p, C.line, 1, 40, 640, 458, 468)
    rect(p, C.accent, 1, 40, 40 + math.floor(600 * frac), 458, 468)
    label(p, body, 16, C.white, 0, 40, 660, 476, 496, s.synced
      and ((s.tier < s.n) and (commas(into) .. " / " .. commas(span) .. " XP") or (commas(s.xp) .. " XP"))
      or "PLAY A ZOMBIES MATCH TO LOAD YOUR PASS")
    label(p, body, 14, C.dim, 0, 40, 660, 500, 518, commas(P.xp_kill or 25) .. " XP PER KILL   |   " .. commas(P.xp_round or 250) .. " PER ROUND   |   " .. commas(P.xp_match or 1000) .. " PER MATCH")

    -- ===== centre: big preview (BO7: 3D model; ours: the portrait / reward icon on a rarity-lit stage) =====
    local pl, pr, pt, pb = 690, 1210, 122, 524
    rect(p, C.panel, 0.7, pl, pr, pt, pb)
    for k = 0, 6 do   -- rarity-lit floor (soft vertical fade, brighter towards the bottom)
      rect(p, rar[2], 0.025 + k * 0.022, pl, pr, pb - 168 + k * 24, pb - 144 + k * 24)
    end
    rect(p, rar[2], 1, pl, pr, pb - 3, pb)
    if t then
      local big = (t.kind == "card") or (t.kind == "title" and t.img ~= nil)
      local sz = big and 360 or 220
      local cx, cy = math.floor((pl + pr) / 2), math.floor((pt + pb) / 2) - 6
      local h2 = math.floor(sz / 2)
      art(p, t, B.sel, s.n, cx - h2, cx + h2, cy - h2, cy + h2, (st == "locked") and 0.6 or 1)
      if st == "locked" then
        pic(p, "battlepass_lock", 0.95, pr - 52, pr - 16, pt + 14, pt + 50, C.white)
      elseif st == "claimed" or st == "equipped" then
        pic(p, "challenges_challenge_complete_check", 1, pr - 52, pr - 16, pt + 14, pt + 50, C.green)
      end
    end
    if not imagesReady() then
      label(p, body, 14, C.grey, 1, pl, pr, pb - 28, pb - 10, "PHOTOS APPEAR AS SOON AS BLACK OPS 7 HAS LOADED")
    end

    -- ===== right: what is equipped =====
    local rl, rr = 1250, W - 40
    rect(p, C.panel, 0.7, rl, rr, 122, 524)
    label(p, font, 18, C.white, 0, rl + 20, rr - 20, 134, 156, "EQUIPPED")
    rect(p, C.line, 1, rl + 20, rr - 20, 162, 164)
    label(p, body, 14, C.grey, 0, rl + 20, rr - 20, 174, 192, "TITLE")
    label(p, font, 24, C.white, 0, rl + 20, rr - 20, 194, 224, (s.title ~= "") and string.upper(s.title) or "NONE")
    label(p, body, 14, C.grey, 0, rl + 20, rr - 20, 238, 256, "CALLING CARD")
    if s.card ~= "" then
      local cardName, cardTier, cardI = "", nil, 0
      for ci, ct in ipairs(P.tiers) do
        if ct.kind == "card" and ct.img == s.card then cardName = string.upper(tostring(ct.name or "")); cardTier = ct; cardI = ci end
      end
      rect(p, C.panel2, 1, rl + 20, rl + 170, 260, 410)
      if cardTier then art(p, cardTier, cardI, s.n, rl + 20, rl + 170, 260, 410, 1)
      else pic(p, s.card, 1, rl + 20, rl + 170, 260, 410) end
      label(p, font, 20, C.white, 0, rl + 184, rr - 20, 320, 346, cardName)
    else
      label(p, font, 24, C.white, 0, rl + 20, rr - 20, 260, 290, "NONE")
    end
    label(p, body, 14, C.grey, 0, rl + 20, rr - 20, 420, 438, "ESSENCE BONUS")
    label(p, font, 22, C.accent, 0, rl + 20, rr - 20, 440, 468, "+" .. commas(essenceBonus(s)) .. " EVERY MATCH")
    label(p, body, 14, C.green, 0, rl + 20, rr - 20, 488, 506, "NOTHING IS LOCKED BEHIND THE PASS")

    -- ===== reward card strip, 10 per page (BO7's reward cards) =====
    local first = math.floor((B.sel - 1) / CELLS) * CELLS + 1
    local sy = H - 318
    local sx = math.floor((W - (CELLS * CELL_W + (CELLS - 1) * CELL_GAP)) / 2)
    if first > 1 then
      rect(p, C.panel2, 0.95, sx - 56, sx - 12, sy + 60, sy + 136)
      label(p, font, 32, C.white, 1, sx - 56, sx - 12, sy + 80, sy + 116, "<")
      hitp(sx - 60, sx - 8, sy + 56, sy + 140, function() B.sel = math.max(1, first - CELLS); B.note = nil; pcall(build) end)
    end
    if first + CELLS <= s.n then
      local ax = sx + CELLS * CELL_W + (CELLS - 1) * CELL_GAP
      rect(p, C.panel2, 0.95, ax + 12, ax + 56, sy + 60, sy + 136)
      label(p, font, 32, C.white, 1, ax + 12, ax + 56, sy + 80, sy + 116, ">")
      hitp(ax + 8, ax + 60, sy + 56, sy + 140, function() B.sel = math.min(s.n, first + CELLS); B.note = nil; pcall(build) end)
    end
    local nodes = {}
    for k = 0, CELLS - 1 do
      local i = first + k
      local tt = P.tiers[i]
      if tt then
        local x = sx + k * (CELL_W + CELL_GAP)
        local cst = tierState(s, i, tt)
        local cr = rarityOf(tt, i, s.n)
        local active = (i == B.sel)
        local y = active and (sy - 8) or sy
        if active then rect(p, C.white, 1, x - 3, x + CELL_W + 3, y - 3, y + CELL_H + 3) end
        rect(p, C.panel2, 1, x, x + CELL_W, y, y + CELL_H)
        rect(p, cr[2], 0.16, x, x + CELL_W, y + 70, y + CELL_H)
        rect(p, cr[2], 1, x, x + CELL_W, y + CELL_H - 4, y + CELL_H)
        art(p, tt, i, s.n, x + 22, x + CELL_W - 22, y + 10, y + 126, (cst == "locked") and 0.5 or 1)
        rect(p, C.black, 0.55, x, x + CELL_W, y + 132, y + CELL_H - 4)
        label(p, font, 15, C.white, 1, x + 4, x + CELL_W - 4, y + 138, y + 158, clip(shortName(tt), 18))
        label(p, body, 12, cr[2], 1, x + 4, x + CELL_W - 4, y + 159, y + 174, KIND_SHORT[tt.kind] or "")
        local stt, sc
        if cst == "equipped" then stt, sc = "EQUIPPED", C.cyan
        elseif cst == "claimed" then stt, sc = "OWNED", C.green
        elseif cst == "ready" then stt, sc = "CLAIM", C.accent
        else stt, sc = commas(needXp(P, i) - s.xp) .. " XP", C.grey end
        label(p, font, 12, sc, 1, x + 4, x + CELL_W - 4, y + 175, y + 190, stt)
        if cst == "claimed" or cst == "equipped" then
          if not pic(p, "challenges_challenge_complete_check", 1, x + CELL_W - 30, x + CELL_W - 6, y + 6, y + 30, C.green) then
            rect(p, C.green, 1, x + CELL_W - 26, x + CELL_W - 8, y + 8, y + 26)
          end
        elseif cst == "locked" then
          pic(p, "battlepass_lock", 0.9, x + CELL_W - 30, x + CELL_W - 6, y + 6, y + 30, C.grey)
        else
          rect(p, C.accent, 1, x + 6, x + 52, y + 6, y + 24)
          label(p, font, 12, C.black, 1, x + 6, x + 52, y + 8, y + 22, "NEW")
        end
        hitp(x, x + CELL_W, y, y + CELL_H, pick(i))
        nodes[#nodes + 1] = { cx = x + math.floor(CELL_W / 2), i = i, st = cst, t = tt }
      end
    end

    -- ===== tier rail with checkmarks (BO7: 1 .. 10, checks, "NEW WEAPON") =====
    local ry = sy + CELL_H + 26
    if #nodes > 0 then
      local a, z = nodes[1].cx, nodes[#nodes].cx
      rect(p, C.line, 1, a, z, ry - 2, ry + 2)
      local fillTo
      if s.tier >= nodes[#nodes].i then fillTo = z
      elseif s.tier >= nodes[1].i then
        local k = s.tier - nodes[1].i + 1
        local nd, nx = nodes[k], nodes[k + 1]
        if nd then fillTo = nd.cx + (nx and math.floor((nx.cx - nd.cx) * frac) or 0) end
      end
      if fillTo and fillTo > a then rect(p, C.accent, 1, a, fillTo, ry - 2, ry + 2) end
      for _, nd in ipairs(nodes) do
        local reached = nd.i <= s.tier
        local h = 15
        rect(p, (nd.i == B.sel) and C.white or (reached and C.accent or C.line), 1, nd.cx - h, nd.cx + h, ry - h, ry + h)
        rect(p, reached and C.accent or C.panel2, 1, nd.cx - h + 2, nd.cx + h - 2, ry - h + 2, ry + h - 2)
        local owned = (nd.st == "claimed" or nd.st == "equipped")
        if not (owned and pic(p, "challenges_challenge_complete_check", 1, nd.cx - 11, nd.cx + 11, ry - 11, ry + 11, C.black)) then
          label(p, font, 16, reached and C.black or C.grey, 1, nd.cx - h, nd.cx + h, ry - 9, ry + 9, tostring(nd.i))
        end
        label(p, body, 12, (nd.t.kind == "card" or nd.t.kind == "perk") and C.white or C.dim, 1,
          nd.cx - 80, nd.cx + 80, ry + 18, ry + 32, RAIL_TAG[nd.t.kind] or "")
        hitp(nd.cx - 40, nd.cx + 40, ry - h, ry + 34, pick(nd.i))
      end
    end

    -- ===== bottom: page buttons (BO7: OVERVIEW / BLACKCELL / INSTANT REWARDS), note, BACK =====
    local pages = math.max(1, math.ceil(s.n / CELLS))
    local bx = 40
    for pg = 1, pages do
      local a1, a2 = (pg - 1) * CELLS + 1, math.min(s.n, pg * CELLS)
      local on = (first == a1)
      local bw = 220
      rect(p, on and C.panel2 or C.panel, 0.95, bx, bx + bw, H - 54, H - 12)
      if on then rect(p, C.accent, 1, bx, bx + bw, H - 15, H - 12) end
      label(p, font, 18, on and C.white or C.grey, 1, bx, bx + bw, H - 44, H - 22, "TIERS " .. a1 .. "-" .. a2)
      hitp(bx, bx + bw, H - 54, H - 12, function() B.sel = a1; B.note = nil; pcall(build) end)
      bx = bx + bw + 10
    end
    label(p, font, 18, C.accent, 0, bx + 20, W - 270, H - 44, H - 22, B.note or "")
    -- BACK prompt, bottom right (same as the X)
    rect(p, C.panel2, 0.95, W - 240, W - 24, H - 54, H - 12)
    rect(p, C.line, 1, W - 240, W - 24, H - 15, H - 12)
    label(p, font, 18, C.white, 1, W - 240, W - 24, H - 44, H - 22, "BACK  [ESC / B]")
    hitp(W - 244, W - 20, H - 58, H - 8, function() closePage("BACK clicked") end)
    if not B.styleLogged then
      B.styleLogged = true
      log("page drawn in BO7 battle pass style (" .. mode .. "): " .. s.n .. " tiers, tier " .. s.tier .. ", page " .. first .. "-" .. math.min(s.n, first + CELLS - 1))
    end
  end

  local function showToast(text)
    local scr = getScreen()
    if not scr then return end
    if B.toast then pcall(function() B.toast:closeTree() end) end
    local e = LUI.UIElement.new()
    pcall(function() e:SetHandleMouse(false) end)
    pcall(function() e:setPriority(1250) end)
    e:SetAnchorsAndPosition(0, 1, 0, 1, 660, 1260, 120, 170)
    scr:addElement(e)
    rect(e, 0x050912, 0.85, 0, 600, 0, 50)
    rect(e, 0xe8611a, 1, 0, 600, 46, 50)
    label(e, makeFont(), 20, 0xffd24d, 1, 0, 600, 12, 38, text)
    B.toast = e
    B.toastUntil = B.ms + 4500
  end

  -- ---------------- input ----------------
  local installed = setmetatable({}, { __mode = "k" })
  local function hookInput()
    local api = field(rawget(G, "LUI"), "UIRoot")
    local orig = field(api, "QueueInput")
    if type(orig) ~= "function" or installed[api] then return end
    local wrap = function(root, c, rootName, down, button, bind, qualifier, x, y, reset, k, uiBind, ...)
      local handled = false
      pcall(function()
        if not B.alive or (tonumber(c) or 0) ~= 0 then return end
        local kn = tostring(k or ""):lower():gsub("^key_", "")
        local bn = tostring(button or ""):lower():gsub("^button_", "")
        local bd = (tostring(bind or "") .. " " .. tostring(uiBind or "")):lower()
        if bn == "ltrig" or bn == "lt" or bn == "left_trigger" or bd:find("speed_throw", 1, true) or bd:find("+ads", 1, true) then
          if down == true then B.ads = true elseif down == false then B.ads = false end
        end
        local toggle = (kn == "f9" or bn == "f9") or (B.ads == true and not B.open and (bn == "right" or bn == "dpad_right"))
        if toggle then
          handled = true
          -- F9 with the page on screen (full or docked) = close it; otherwise open the full-screen page
          if down == true then
            if B.open or dockedVisible() then closePage("F9") else B.open = true; B.note = nil; build() end
          end
          return
        end
        -- 11-29 12:20 CLICKS: a mouse click can also reach QueueInput (as "primary" / "left"); the docked page used to
        -- eat it as claim / previous tier, so clicks on BO7's other tabs never arrived. Mouse-made input now always
        -- goes on to BO7 (our own buttons are hit-tested in QueueMouseInput instead).
        local isBack = (kn == "escape" or kn == "backspace" or bn == "secondary")
        local mouseish = (kn:find("mouse", 1, true) or bn:find("mouse", 1, true)
          or (kn == "" and B.lastMouseMs ~= nil and B.ms - B.lastMouseMs <= 250)) and not isBack
        if B.open and mouseish then handled = true; return end
        if not B.open then
          -- docked on our BO7 tab: take only tier keys + Esc / B (close); Q / E, LB / RB and the mouse stay BO7's
          if not dockedVisible() then return end
          if isBack then
            handled = true
            if down == true then closePage("Esc / B") end
            return
          end
          if mouseish then return end
          local n = #data().tiers
          local act
          if kn == "leftarrow" or kn == "left" or kn == "a" or bn == "left" or bn == "dpad_left" then
            act = function() B.sel = math.max(1, B.sel - 1) end
          elseif kn == "rightarrow" or kn == "right" or kn == "d" or bn == "right" or bn == "dpad_right" then
            act = function() B.sel = math.min(n, B.sel + 1) end
          elseif kn == "uparrow" or kn == "up" or kn == "w" or bn == "up" or bn == "dpad_up" then
            act = function() B.sel = math.max(1, B.sel - 10) end
          elseif kn == "downarrow" or kn == "down" or kn == "s" or bn == "down" or bn == "dpad_down" then
            act = function() B.sel = math.min(n, B.sel + 10) end
          elseif kn == "enter" or kn == "return" or kn == "kp_enter" or kn == "space" or bn == "primary" then
            act = activate
          end
          if not act then return end
          handled = true
          if down == true then act(); build() end
          return
        end
        handled = true
        if down ~= true then return end
        local n = #data().tiers
        if kn == "escape" or kn == "backspace" or bn == "secondary" then
          B.open = false
          if B.docked then closePage("Esc / B (full screen)"); return end
        elseif kn == "leftarrow" or kn == "left" or kn == "a" or bn == "left" or bn == "dpad_left" then
          B.sel = math.max(1, B.sel - 1)
        elseif kn == "rightarrow" or kn == "right" or kn == "d" or bn == "right" or bn == "dpad_right" then
          B.sel = math.min(n, B.sel + 1)
        elseif kn == "q" or bn == "shoulderl" or bn == "lb" or kn == "uparrow" or kn == "up" or bn == "up" or bn == "dpad_up" then
          B.sel = math.max(1, B.sel - 10)
        elseif kn == "e" or bn == "shoulderr" or bn == "rb" or kn == "downarrow" or kn == "down" or bn == "down" or bn == "dpad_down" then
          B.sel = math.min(n, B.sel + 10)
        elseif kn == "enter" or kn == "return" or kn == "kp_enter" or kn == "space" or bn == "primary" then
          activate()
        else
          return
        end
        build()
      end)
      if handled then return true end
      return orig(root, c, rootName, down, button, bind, qualifier, x, y, reset, k, uiBind, ...)
    end
    installed[api] = true
    pcall(function() api.QueueInput = wrap end)
    if field(api, "QueueInput") ~= wrap and type(hashName) == "function" then
      pcall(function() api[hashName("QueueInput")] = wrap end)
    end
    log("input hook installed (F9 / Aim + D-pad Right)")
  end

  -- ---------------- mouse: X / BACK / tier clicks, right-click = back ----------------
  local function toUnits(rootArg, mx, my)
    local r = rootArg or getScreen()
    local rpu = r and field(r, "RootPixelsToUnits")
    if type(rpu) == "function" then
      local ok, ux, uy = pcall(rpu, r, mx, my)
      if ok and type(ux) == "number" and type(uy) == "number" and ux >= 0 and uy >= 0 then return ux, uy end
    end
    local gw, gh = r and field(r, "getWidth"), r and field(r, "getHeight")
    if type(gw) == "function" and type(gh) == "function" then
      local okW, rw = pcall(gw, r)
      local okH, rh = pcall(gh, r)
      if okW and okH and type(rw) == "number" and type(rh) == "number" and rw > 640 and rh > 480 then
        return mx * 1920 / rw, my * 1080 / rh
      end
    end
    return mx, my
  end
  local rightHashes
  local function isRightArg(v)
    if type(v) ~= "string" and type(v) ~= "userdata" then return false end
    local s = tostring(v):lower()
    if s == "right" or s == "mouse2" or s == "rightmousedown" or s == "button_right" then return true end
    if not rightHashes and type(hashName) == "function" then
      rightHashes = {}
      for _, nm in ipairs({ "right", "mouse2", "rightmousedown" }) do
        local ok, h = pcall(hashName, nm)
        if ok and h ~= nil then rightHashes[tostring(h)] = true end
      end
    end
    return rightHashes ~= nil and rightHashes[s] == true
  end
  local mouseDone = setmetatable({}, { __mode = "k" })
  local function hookMouse()
    local api = field(rawget(G, "LUI"), "UIRoot")
    local orig = field(api, "QueueMouseInput")
    if type(orig) ~= "function" or mouseDone[api] then return end
    local wrap = function(...)
      local used = false
      local argv = { n = select("#", ...), ... }
      pcall(function()
        if not B.alive then return end
        B.lastMouseMs = B.ms
        if not B.panel or not (B.open or dockedVisible()) then return end
        local down, nums, right = nil, {}, false
        for i = 2, argv.n do
          local v = argv[i]
          if type(v) == "boolean" and down == nil then down = v
          elseif type(v) == "number" then nums[#nums + 1] = v
          elseif isRightArg(v) then right = true end
        end
        if down ~= true then return end
        if right then used = true; closePage("right-click"); return end
        if #nums < 2 then return end
        local mx, my = toUnits(argv[1], nums[#nums - 1], nums[#nums])
        local hits = B.hits or {}
        for i = #hits, 1, -1 do
          local h = hits[i]
          if mx >= h.l and mx <= h.r and my >= h.t and my <= h.b then used = true; pcall(h.fn); return end
        end
      end)
      if used then return true end
      return orig(...)
    end
    mouseDone[api] = true
    pcall(function() api.QueueMouseInput = wrap end)
    if field(api, "QueueMouseInput") ~= wrap and type(hashName) == "function" then
      pcall(function() api[hashName("QueueMouseInput")] = wrap end)
    end
    log("mouse hook installed (X / BACK / tier clicks, right-click = back)")
  end

  -- ---------------- native tab on BO7's top bar ----------------
  local TAB_LABEL = "BLACKWING PASS"
  local MAIN_TABS = { "a4b3acf19c88894f", "mainmenutabs" }   -- MainMenuTabs widget (FNV-1a64 of the lowercase name)
  local buildStack = {}
  local unpackF = rawget(G, "unpack") or table.unpack
  local maxnF = table.maxn or function(t) local m = 0; for k in pairs(t) do if type(k) == "number" and k > m then m = k end end; return m end
  local function refHex(ref)
    local s = tostring(ref):lower()
    local h = s:match("^#x(%x+)$") or s:match("^0x(%x+)$")
    if not h then return s end
    if #h > 16 then h = h:sub(-16) end
    return string.rep("0", 16 - #h) .. h
  end
  local function refIs(ref, names)
    local s = refHex(ref)
    return s == names[1] or s == names[2]
  end
  local function stackHas(names)
    for i = #buildStack, 1, -1 do
      if refIs(buildStack[i], names) then return true end
    end
    return false
  end

  -- 11-29: the Zombies lobby names come with a control byte in front ("\31Play|\31Weapons|..." in poi_reg.log 5555),
  -- so the lobby bar was never matched. Control bytes and edge spaces are now stripped before comparing.
  local function clean(s)
    s = tostring(s):gsub("%c", "")
    s = s:gsub("^%s+", ""):gsub("%s+$", "")
    return s
  end
  local function tabText(name)
    if type(name) == "string" and not name:find("^#x") then return clean(name) end
    local f = field(rawget(G, "Engine"), "Localize")
    if type(f) == "function" then
      local ok, v = pcall(f, name)
      if ok and type(v) == "string" and v ~= "" then return clean(v) end
    end
    return clean(name)
  end

  local function isMainBarByText(texts)
    local hits = 0
    for _, t in ipairs(texts) do
      local u = string.upper(t)
      if u:find("BATTLE PASS", 1, true) or u == "STORE" or u == "HOME" or u:find("ALL GAMES", 1, true) then hits = hits + 1 end
    end
    return hits >= 2
  end

  -- Zombies lobby bar: PLAY (or LOBBY) | WEAPONS | OPERATORS | CAREER (poi_reg.log 11-29 lines 2494 / 4597)
  local function isZmLobbyByText(texts)
    local hits, core = 0, 0
    for _, t in ipairs(texts) do
      local u = string.upper(t)
      if u == "OPERATORS" or u == "CAREER" then hits = hits + 1; core = core + 1
      elseif u == "WEAPONS" or u == "PLAY" or u == "LOBBY" then hits = hits + 1 end
    end
    return hits >= 3 and core >= 1
  end

  -- 11-29 PASS TAB fix: the old entry carried only name / disabled / focusFunction, while every real BO7 entry on these
  -- bars also has id, auto_id, parent (the owning menu), menuSound, focusCondition, loseFocusFunction,
  -- notUsingTextSize, allowSplitScreenSignIn and useTabNavigationDelay (poi_reg.log 1862). SetTabs accepted the list,
  -- but the tab button is made later by the bar from those fields, so ours never showed. Now the entry is a full copy
  -- of a real BO7 entry (BATTLE PASS on the top bar, CAREER on the Zombies lobby bar) with only our own fields changed.
  local SKIP_COPY = { name = true, focusFunction = true, loseFocusFunction = true, focusCondition = true,
    hasDefaultFocus = true, isDestinationTabWhenBacking = true, bwPass = true, bwKind = true, contextualMenu = true }
  local ownIds = {}
  local function ownId(key, like)
    if getDvar("bw_bp_tab_id", "own") == "copy" or type(hashName) ~= "function" then return like end
    if ownIds[key] == nil then
      local ok, h = pcall(hashName, key)
      ownIds[key] = (ok and h ~= nil) and h or false
    end
    local h = ownIds[key]
    if h and type(h) == type(like) then return h end
    return like
  end

  local ownFns = setmetatable({}, { __mode = "k" })
  local sigsLogged, sigsN = {}, 0
  local function injectTab(tm, list)
    if type(list) ~= "table" or inMatch() then return false end
    local tabMode = string.lower(getDvar("bw_bp_tab_mode", "auto"))
    if tabMode == "off" then return false end
    local texts, keys = {}, {}
    for i, t in ipairs(list) do
      if type(t) ~= "table" then return false end
      if t.bwPass or t.name == TAB_LABEL then return false end -- already ours
      texts[i] = tabText(t.name)
    end
    if #list == 0 then return false end
    for k, v in pairs(list[1]) do keys[#keys + 1] = tostring(k) .. ":" .. type(v) end
    table.sort(keys)
    local top = {}
    for i = #buildStack, math.max(1, #buildStack - 2), -1 do top[#top + 1] = refHex(buildStack[i]) end
    local sig = "n=" .. #list .. " in=[" .. table.concat(top, ",") .. "] tabs=[" .. table.concat(texts, "|") .. "] keys=[" .. table.concat(keys, " ") .. "]"
    if not sigsLogged[sig] and sigsN < 40 then
      sigsLogged[sig] = true; sigsN = sigsN + 1
      log("SetTabs " .. sig)
    end
    local force = getDvar("bw_bp_tab_sig", "")
    local kind
    if (tabMode == "auto" or tabMode == "main") and (stackHas(MAIN_TABS) or isMainBarByText(texts)) then kind = "top bar"
    elseif (tabMode == "auto" or tabMode == "zm") and isZmLobbyByText(texts) then kind = "zombies lobby bar"
    elseif force ~= "" and sig:find(force, 1, true) ~= nil then kind = "forced bar"
    elseif tabMode == "all" and #list >= 2 then kind = "bar"
    end
    if not kind then return false end
    -- the Zombies lobby only exists after Black Ops 7 has loaded, and with it every Kronos picture (poi_reg.log 11-29)
    if kind == "zombies lobby bar" then pcall(markReady, "Zombies lobby bar built") end
    if B.docked and B.tabOwner ~= nil and B.tabOwner ~= tm and B.tabKind == kind then
      -- BO7 rebuilt this bar: the old one (and maybe the menu around it) is going away; never touch it again
      B.docked = false
      if B.onRoot then pcall(drop) else forget() end
      B.tabOwner = nil; B.layout = nil
      log("docked page hidden: BO7 rebuilt the " .. kind)
    end

    -- template = the real BO7 entry we sit next to (BATTLE PASS on the top bar, else the last tab, e.g. CAREER)
    local tpl = list[#list]
    for i, t in ipairs(list) do
      if string.upper(texts[i] or ""):find("BATTLE PASS", 1, true) then tpl = t end
    end
    for i, t in ipairs(list) do
      local f = t.focusFunction
      if type(f) == "function" and not ownFns[f] then
        local nm = texts[i]
        local w = function(...)
          if B.docked then
            B.docked = false; B.note = nil; pcall(build)
            log("docked page hidden: BO7 tab " .. tostring(nm) .. " focused")
          end
          return f(...)
        end
        ownFns[w] = true
        t.focusFunction = w
      end
    end
    -- first tab of this bar (HOME / PLAY): where X / BACK / Esc return to
    B.bars = B.bars or setmetatable({}, { __mode = "k" })
    B.bars[tm] = { kind = kind, homeId = list[1].id, homeName = texts[1] }
    local focus = function(...)
      if B.tabOwner ~= tm then B.ownerAttached = false end
      B.docked = true; B.open = false; B.tabOwner = tm; B.tabKind = kind; B.note = nil
      B.dockAt = B.ms; B.dockBase = nil; B.offFor = 0
      -- the bar is alive right now: read its bottom edge (page goes under it) and find MainMenuTabs (FocusTabByID)
      B.barBottom = nil; B.layout = nil
      pcall(function()
        local okR, l, t, r, b = pcall(function() return tm:getCurrentGlobalRect() end)
        if okR and type(b) == "number" and type(t) == "number" then B.barBottom = math.max(t, b) end
        local e = tm
        for _ = 1, 6 do
          if type(field(e, "FocusTabByID")) == "function" then B.layout = e; break end
          local okP, up = pcall(function() return e:getParent() end)
          if not okP or up == nil then break end
          e = up
        end
      end)
      pcall(build)
      log("BLACKWING PASS tab focused (" .. kind .. ") page " .. (B.panel and ("docked under the bar" .. (B.onRoot and " (on screen root)" or " (inside BO7's menu)")) or "NOT built")
        .. " bar bottom=" .. tostring(B.barBottom) .. " FocusTabByID=" .. tostring(B.layout ~= nil))
    end
    local loseFocus = function(...)
      if B.docked and B.tabOwner == tm then
        B.docked = false; B.note = nil; pcall(drop)
        log("BLACKWING PASS tab lost focus (" .. kind .. ")")
      end
    end
    ownFns[focus] = true; ownFns[loseFocus] = true
    local entry = {}
    local copied = {}
    for k, v in pairs(tpl) do
      if not SKIP_COPY[k] then entry[k] = v; copied[#copied + 1] = tostring(k) end
    end
    table.sort(copied)
    entry.name = TAB_LABEL
    entry.bwPass = true
    entry.disabled = false
    entry.focusFunction = focus
    entry.loseFocusFunction = loseFocus
    entry.focusCondition = function() return true end
    if tpl.hasDefaultFocus ~= nil then entry.hasDefaultFocus = (type(tpl.hasDefaultFocus) == "function") and function() return false end or false end
    if tpl.isDestinationTabWhenBacking ~= nil then entry.isDestinationTabWhenBacking = false end
    if tpl.id ~= nil then entry.id = ownId("bw_blackwing_pass_tab", tpl.id) end
    if tpl.auto_id ~= nil then entry.auto_id = ownId("bw_blackwing_pass_tab_auto", tpl.auto_id) end
    if tpl.index ~= nil then entry.index = #list + 1 end
    if tpl.indexTable ~= nil and type(tpl.indexTable) == "number" then entry.indexTable = #list end
    if type(tpl.buildCondition) == "function" then entry.buildCondition = function() return true end end
    list[#list + 1] = entry
    B.injected = (B.injected or 0) + 1
    B.injectedKinds = B.injectedKinds or {}
    B.injectedKinds[kind] = true
    log("BLACKWING PASS tab added to BO7 " .. kind .. " (" .. #list .. " tabs) copied from " .. tabText(tpl.name)
      .. " [" .. table.concat(copied, " ") .. "] id=" .. ((entry.id ~= tpl.id) and "own" or "copied") .. " | " .. sig)
    return #list, kind
  end

  -- ---- read back what the bar built (tab drawn / not drawn) ----
  local function kidsOf(e)
    local out = {}
    local okF, c = pcall(function() return e:getFirstChild() end)
    if not okF then return out end
    local n = 0
    while c ~= nil and n < 64 do
      n = n + 1
      out[n] = c
      local okN, nx = pcall(function() return c:getNextSibling() end)
      if not okN then break end
      c = nx
    end
    return out
  end
  local function textOf(e)
    for _, m in ipairs({ "getText", "GetText" }) do
      local ok, v = pcall(function() return e[m](e) end)
      if ok and type(v) == "string" and v ~= "" then return v end
    end
    return nil
  end
  local tmKeysLogged = {}
  local function probeBar(c)
    local tm, n = c.tm, c.n
    local rowsN, rowsN1, nodes, ourText, maxKids = 0, 0, 0, false, 0
    local queue, qi = { { tm, 0 } }, 1
    while qi <= #queue and nodes < 600 do
      local e, d = queue[qi][1], queue[qi][2]; qi = qi + 1
      nodes = nodes + 1
      local t = textOf(e)
      if t and string.upper(t):find(TAB_LABEL, 1, true) then ourText = true end
      if d < 7 then
        local ks = kidsOf(e)
        if #ks > maxKids then maxKids = #ks end
        if #ks == n then rowsN = rowsN + 1 elseif #ks == n - 1 then rowsN1 = rowsN1 + 1 end
        for _, k in ipairs(ks) do queue[#queue + 1] = { k, d + 1 } end
      end
    end
    -- the TabManager's own fields: log once per bar kind, and lift a cached tab count that still says n - 1
    local fixed = {}
    if not tmKeysLogged[c.kind] then
      tmKeysLogged[c.kind] = true
      local ks = {}
      pcall(function()
        for k, v in pairs(tm) do
          if #ks < 48 then ks[#ks + 1] = tostring(k) .. ":" .. type(v) .. ((type(v) == "number") and ("=" .. v) or "") end
        end
      end)
      table.sort(ks)
      log("tab bar fields (" .. c.kind .. "): " .. table.concat(ks, " "))
    end
    pcall(function()
      for k, v in pairs(tm) do
        if type(k) == "string" and type(v) == "number" and v == n - 1 then
          local lk = k:lower()
          if (lk:find("num", 1, true) or lk:find("count", 1, true)) and lk:find("tab", 1, true) then
            tm[k] = n; fixed[#fixed + 1] = k
          end
        end
      end
    end)
    if #fixed > 0 then log("tab bar count fixed (" .. c.kind .. "): " .. table.concat(fixed, ",") .. " " .. (n - 1) .. " -> " .. n) end
    local verdict
    if ourText then verdict = "YES (our label found)"
    elseif rowsN > 0 then verdict = "YES (a row of " .. n .. " found)"
    elseif rowsN1 > 0 then verdict = "NO (only a row of " .. (n - 1) .. " found: BO7 left ours out)"
    elseif nodes <= 1 then verdict = "UNKNOWN (bar has no children yet)"
    else verdict = "UNKNOWN (no row of " .. n .. " or " .. (n - 1) .. ")" end
    return verdict, "children walked=" .. nodes .. " widest=" .. maxKids, (ourText or rowsN > 0)
  end
  B.checks = {}
  local function queueCheck(tm, n, kind)
    B.checks[#B.checks + 1] = { tm = tm, n = n, kind = kind, at = B.ms, tries = 0 }
  end
  local function runChecks()
    local keep = {}
    for _, c in ipairs(B.checks) do
      if B.ms >= c.at then
        local ok, verdict, info, good = pcall(probeBar, c)
        c.tries = c.tries + 1
        if not ok then verdict, info, good = "ERR " .. tostring(verdict), "", false end
        if good or c.tries >= 4 then
          log("BLACKWING PASS tab drawn? " .. tostring(verdict) .. " on BO7 " .. c.kind .. " (" .. c.n .. " tabs, check " .. c.tries .. ") " .. tostring(info))
          if good then B.drawnKinds = B.drawnKinds or {}; B.drawnKinds[c.kind] = true end
        else
          c.at = B.ms + 750 * c.tries
          keep[#keep + 1] = c
        end
      else
        keep[#keep + 1] = c
      end
    end
    B.checks = keep
  end

  -- close the page (X / BACK / Esc / B / right-click / F9) and put BO7's bar back on its first tab
  B.closeFn = function(why)
    local tm, layout = B.tabOwner, B.layout
    local wasDocked = B.docked
    B.open = false; B.docked = false; B.note = nil
    pcall(drop)
    local info = tm and B.bars and B.bars[tm]
    local how = "page hidden"
    if wasDocked and layout and info and info.homeId ~= nil then
      local f = field(layout, "FocusTabByID")
      local ok, err = false, "no FocusTabByID"
      if type(f) == "function" then ok, err = pcall(f, layout, info.homeId) end
      how = ok and ("bar back on " .. tostring(info.homeName)) or ("bar left as is: " .. tostring(err))
    end
    log("BLACKWING PASS page closed (" .. tostring(why) .. "): " .. how)
  end

  local tmDone = setmetatable({}, { __mode = "k" })
  local function hookTabs()
    local TM = field(rawget(G, "LUI"), "TabManager")
    if type(TM) ~= "table" or tmDone[TM] then return end
    local orig = field(TM, "SetTabs")
    if type(orig) ~= "function" then return end
    -- chains: orig is whatever SetTabs was when we hooked (BO7's own, Kronos's perk-icon wrap, or another mod's);
    -- wrappers hooked after us (blackwing operators) call this one in turn
    local wrap = function(self, list, ...)
      if not B.alive then return orig(self, list, ...) end
      local okI, at, kind = pcall(injectTab, self, list)
      if not okI then log("tab inject err " .. tostring(at)); at = false end
      if not at then return orig(self, list, ...) end
      local res = { pcall(orig, self, list, ...) }
      if res[1] then
        pcall(queueCheck, self, at, kind)
        return unpackF(res, 2, maxnF(res))
      end
      -- the bar refused our entry: take it back out and build BO7's tabs as they were
      log("BO7 " .. tostring(kind) .. " rejected BLACKWING PASS tab: " .. tostring(res[2]))
      if list[at] and list[at].bwPass then table.remove(list, at) end
      B.injected = (B.injected or 1) - 1
      return orig(self, list, ...)
    end
    pcall(function() TM.SetTabs = wrap end)
    if field(TM, "SetTabs") ~= wrap and type(hashName) == "function" then
      pcall(function() TM[hashName("SetTabs")] = wrap end)
    end
    tmDone[TM] = true
    log("LUI.TabManager.SetTabs hooked (BLACKWING PASS top-bar tab)")
  end

  local bDone = setmetatable({}, { __mode = "k" })
  local function hookBuilder()
    for _, builder in ipairs({ rawget(G, "MenuBuilder") or false, field(rawget(G, "LUI"), "MenuBuilder") or false }) do
      if type(builder) == "table" and not bDone[builder] then
        local orig = field(builder, "BuildRegisteredType")
        if type(orig) == "function" then
          local wrap = function(ref, ...)
            if not B.alive then return orig(ref, ...) end
            local depth = #buildStack + 1
            buildStack[depth] = ref
            local res = { pcall(orig, ref, ...) }
            for i = #buildStack, depth, -1 do buildStack[i] = nil end
            if not res[1] then error(res[2], 0) end
            if res[2] ~= nil and refIs(ref, MAIN_TABS) and not inMatch() then
              B.mainTabsSeen = true
              if not B.mainTabsLogged then B.mainTabsLogged = true; log("BO7 MainMenuTabs built (top bar)") end
            end
            return unpackF(res, 2, maxnF(res))
          end
          pcall(function() builder.BuildRegisteredType = wrap end)
          if field(builder, "BuildRegisteredType") ~= wrap and type(hashName) == "function" then
            pcall(function() builder[hashName("BuildRegisteredType")] = wrap end)
          end
          bDone[builder] = true
        end
      end
    end
  end

  -- opening any other BO7 menu or popup from the frontend hides the docked page (it would sit over it otherwise)
  local flowDone = setmetatable({}, { __mode = "k" })
  local function hookFlow()
    local FM = field(rawget(G, "LUI"), "FlowManager")
    if type(FM) ~= "table" or flowDone[FM] then return end
    -- 11-29 BACK-NAV CRASH guard: leaving / closing menus (back from the Zombies lobby) hides the page and drops every
    -- reference to BO7's tab bar BEFORE BO7 tears it down, so nothing of ours touches a destroyed widget afterwards.
    local LEAVE = { RequestLeaveMenu = true, RequestLeaveMenuByName = true, RequestCloseAllMenus = true, LeaveMenu = true }
    for _, nm in ipairs({ "RequestAddMenu", "RequestPopupMenu", "RequestErrorPopup",
                          "RequestLeaveMenu", "RequestLeaveMenuByName", "RequestCloseAllMenus", "LeaveMenu" }) do
      local orig = field(FM, nm)
      if type(orig) == "function" then
        local wrap = function(...)
          if B.alive then
            local a1 = (...)
            pcall(function()
              if B.docked then
                B.docked = false
                log("docked page hidden: BO7 " .. nm .. " " .. tostring(a1))
                drop()
              end
              if LEAVE[nm] then
                B.tabOwner = nil; B.layout = nil; B.ownerAttached = false; B.checks = {}
                if B.panel and not B.onRoot then forget() end
              end
            end)
          end
          return orig(...)
        end
        pcall(function() FM[nm] = wrap end)
        if field(FM, nm) ~= wrap and type(hashName) == "function" then pcall(function() FM[hashName(nm)] = wrap end) end
      end
    end
    flowDone[FM] = true
  end

  -- ---------------- timer ----------------
  local startTimer
  startTimer = function()
    if not B.alive then return end
    local scr = getScreen()
    if not scr then return end
    if B.timer then
      local ok, par = pcall(function() return B.timer:getParent() end)
      if ok and par == scr then return end
      pcall(function() B.timer:closeTree() end)
      B.timer = nil
    end
    pcall(function()
      local t = LUI.UIElement.new()
      pcall(function() t:SetHandleMouse(false) end)
      scr:addElement(t)
      B.timer = t
      local function loop()
        if not B.alive or B.timer ~= t then return end
        B.ms = B.ms + 250
        pcall(hookInput); pcall(hookMouse); pcall(hookTabs); pcall(hookBuilder); pcall(hookFlow)
        if #B.checks > 0 then pcall(runChecks) end
        if B.docked then
          -- we left the frontend: forget the bar (menu leave / rebuild is caught in hookFlow / injectTab, so the timer
          -- no longer calls into BO7's tab bar widget, which may already be torn down)
          if inMatch() then B.docked = false; B.tabOwner = nil; B.layout = nil; B.ownerAttached = false end
        end
        -- safety net: BO7 put another tab's page up (MainMenuTabs.activeTabWidget changed after we docked) and our page
        -- is still showing for over 1 s -> hide it. Dvar bw_bp_safety 0 = off.
        if B.docked and B.layout and getDvar("bw_bp_safety", "1") ~= "0" and B.ms - (B.dockAt or 0) >= 1500 then
          local okA, cur = pcall(field, B.layout, "activeTabWidget")
          cur = okA and cur or false
          if B.dockBase == nil then B.dockBase = cur; B.offFor = 0
          elseif cur ~= B.dockBase then
            B.offFor = (B.offFor or 0) + 250
            if B.offFor > 1000 then
              B.docked = false; B.note = nil; pcall(drop)
              log("docked page hidden: safety net (another BO7 tab page has been up for over 1 s)")
            end
          else
            B.offFor = 0
          end
        end
        local mode = wantMode()
        if mode and (not B.panel or B.root ~= getScreen() or B.builtMode ~= mode
          or (mode == "docked" and B.onRoot and B.ownerWanted and B.ms % 1000 == 0)) then pcall(build) end
        if not mode and B.panel then drop() end
        -- pictures that were still BO7's white stand-in: rebuild the page once Kronos has made their textures
        if B.panel and B.pics and B.ms % 1000 == 0 then
          local flip = false
          for _, pc in ipairs(B.pics) do
            if not pc.ok then
              local m = getMat(pc.name)
              if m and resolved(m) then flip = true; notePic(pc.name, m, true) end
            end
          end
          if flip then pcall(build) end
        end
        -- 11-29 PHOTOS: watch for Kronos making our pictures (every 2 s until then), then rebuild with the photos
        if not B.imgReady and B.ms % 2000 == 0 and not inMatch() then pcall(scanLog) end
        if B.wantRebuild then
          B.wantRebuild = false
          if B.panel then pcall(build) end
        end
        if not inMatch() and B.mainTabsSeen and not B.injected and not B.noTabLogged then
          B.noTabWait = (B.noTabWait or 0) + 250
          if B.noTabWait >= 10000 then
            B.noTabLogged = true
            log("MainMenuTabs was built but no matching LUI.TabManager.SetTabs call came through (see SetTabs lines; try bw_bp_tab_mode all)")
          end
        end
        if mode and B.ms % 2000 == 0 then
          local key = getDvar("bw_bp_xp", "") .. getDvar("bw_bp_claimed", "") .. getDvar("bw_bp_title", "") .. getDvar("bw_bp_card", "")
          if key ~= B.lastKey then B.lastKey = key; pcall(build) end
        end
        local msg = getDvar("bw_bp_msg", "")
        if msg ~= B.lastMsg then
          if B.lastMsg ~= nil and msg ~= "" and inMatch() then
            local text = string.match(msg, "^%d+|(.+)$") or msg
            pcall(showToast, text)
          end
          B.lastMsg = msg
        end
        if B.toast and B.ms > B.toastUntil then
          pcall(function() B.toast:closeTree() end)
          B.toast = nil
        end
        local okw, anim = pcall(function() return t:Wait(250) end)
        if okw and anim then anim.onComplete = loop else B.timer = nil end
      end
      loop()
    end)
  end

  local K = rawget(G, "KRONOS")
  if type(K) == "table" and type(K.onRequire) == "function" then
    pcall(K.onRequire, function()
      if B.alive then pcall(hookInput); pcall(hookMouse); pcall(hookTabs); pcall(hookBuilder); pcall(hookFlow); pcall(startTimer) end
    end)
  end
  pcall(hookInput)
  pcall(hookMouse)
  pcall(hookTabs)
  pcall(hookBuilder)
  pcall(hookFlow)
  pcall(startTimer)
  log("Blackwing Pass loaded (BLACKWING PASS tab on BO7's top bar + Zombies lobby bar; F9 hidden extra)")
end
