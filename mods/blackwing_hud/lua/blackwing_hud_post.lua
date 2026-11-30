do
  local function C(r, g, b)
    return math.floor(r * 255 + 0.5) * 65536 + math.floor(g * 255 + 0.5) * 256 + math.floor(b * 255 + 0.5)
  end

  local function blackwingSparks(k, name)
    local ADD = k.blend()
    local layers = {}
    for i, o in ipairs({ { 0, 1, C(1, 0.22, 0.18) }, { 1, 0, C(1, 0.72, 0.2) } }) do
      local e = LUI.UIImage.new()
      local m = k.mat("bw_hud_rnd_spk2")
      if m then e:setImage(m, 0) end
      if ADD then e:SetBlendMode(ADD) end
      if o[3] then e:SetRGB(o[3], 0) end
      e:SetAlpha(0, 0)
      name.row:addElement(e)
      layers[i] = { e = e, l = o[1], r = o[2] }
    end
    local gen = 0
    return function()
      if not name.hasText then return end
      local h, inset = name.height, name.height
      local x0, x1 = name.leftEdge - inset, name.rightEdge + inset
      gen = gen + 1
      local my = gen
      for _, ly in ipairs(layers) do
        local e = ly.e
        e:SetAnchorsAndPosition(0, 1, 0, 1, x0 + ly.l * inset, x1 - ly.r * inset, -0.59 * h, 1.46 * h)
        e:SetAlpha(0, 0)
        local i, keys = 0, { { 9, 0 }, { 60, 1 }, { 110, 0.85 }, { 79, 0 } }
        local function step()
          i = i + 1
          local key = keys[i]
          if not key or gen ~= my then return end
          e:SetAlpha(key[2], key[1], LUI.EASING.linear)
          e:Wait(key[1]).onComplete = step
        end
        pcall(step)
      end
    end
  end

  local GLOW_LOOP = {
    { 1, 0 }, { 200, 0.15 }, { 70, 0.32 }, { 60, 0.24 }, { 79, 0.42 }, { 60, 0.34 },
    { 70, 0.52 }, { 60, 0.44 }, { 60, 0.62 }, { 60, 0.54 }, { 59, 0.72 }, { 60, 0.6 },
    { 60, 0.88 }, { 50, 0.68 }, { 89, 0.25 }, { 90, 0.82 }, { 90, 1 }, { 49, 0.45 },
    { 39, 0.9 }, { 50, 0.15 }, { 49, 0.45 }, { 50 }, { 39, 1 }, { 49, 0.65 },
    { 50, 0.93 }, { 39, 0.7 }, { 39, 0.88 }, { 50, 0.6 }, { 49, 0.81 }, { 50, 0.4 },
    { 39, 0.75 }, { 49, 0.5 }, { 50, 0.69 }, { 89, 0.63 }, { 49, 0.2 }, { 50, 0.56 },
    { 89, 0.5 }, { 39, 0.8 }, { 49, 0.44 }, { 50, 1 }, { 49, 0.37 }, { 89, 0.31 },
    { 49, 0.1 }, { 39, 0.25 }, { 100, 0.18 }, { 99, 0.12 }, { 90, 0.06 }, { 89, 0 }, { 1000, 0 }
  }

  local function blackwingNumber(k, p, l, r, t, b, total)
    local GLOW, img = k.GLOW, k.img
    local g = k.group(p, l, r, t, b)
    local parts = { group = g }
    if total then
      parts.glow = img(g, GLOW, -6.88, 83.9, -17, 69, { rgb = C(0.68, 0.05, 0.09), a = 0.78, blend = "add", z = -4 })
      parts.top = img(g, GLOW, 20.8, 65.2, 4, 48.75, { rgb = C(1, 0.28, 0.22), a = 0.14, z = -4 })
      parts.text = k.outlined(g, "wt", 7.71, 73.9, 4, 48, 1)
      parts.text.row:SetAlpha(0.95, 0)
    else
      parts.top = img(g, GLOW, 15.4, 89.6, -13.75, 62, { rgb = C(0.76, 0.06, 0.1), a = 0.78, z = -4 })
      parts.glow = img(g, GLOW, 22.5, 83.28, -9, 53.5, { rgb = C(1, 0.34, 0.24), a = 0.16, blend = "add", z = -4 })
      parts.text = k.outlined(g, "wt", 0, 108, -9, 55, 1)
    end
    return parts
  end

  local LENS = { cx = 333.5, cy = 143.5, half = 39, yaw = 33, roll = 7, scale = 1.2 }

  local function buildAmmo(panel, ctrl, k)
    local GLOW, img, group, box = k.GLOW, k.img, k.group, k.box
    local root = LUI.UIElement.new()
    box(root, false, true, -424, 6, false, true, -245.5, 3)
    panel:addElement(root)
    local z = LUI.UIElement.new()
    box(z, false, true, -430, 0, false, true, -249, 0)
    root:addElement(z)

    img(z, GLOW, 54, 515, 52.25, 215.75, { rgb = C(0.28, 0.12, 0.14), a = 0.48, blend = "mul", z = -4 })

    local prop = group(z, 164.69, 398, 62, 206)
    local holo = img(prop, "bw_hud_ammo_projection_small", -10.87, 258.42, -25.27, 183.91, { rgb = C(1, 0.18, 0.22), a = 0.85 })
    k.alphaLoop(holo, { { 100, 1 }, { 1, 0.82 } })
    for _, y in ipairs({ { 42.09, 116.7, 1 }, { 39.7, 114.3, 2 }, { 40.7, 115.3, 3 } }) do
      local fx = group(prop, 31.33, 174.81, y[1], y[2], { z = -10 })
      img(fx, "bw_hud_ammo_projection_p" .. y[3], 0, 143.48, 0, 74.61, { rgb = C(1, 0.16, 0.2), blend = "add" })
    end

    img(prop, "bw_hud_ammo_dpadbase", 122.96, 249.66, 11, 152.7, { rgb = C(0.86, 0.78, 0.8) })
    local reflect = img(prop, "bw_hud_ammo_dpadbasereflect", 122.58, 249.42, 26, 152.85, { rgb = C(1, 0.24, 0.24), a = 0.65 })
    k.alphaLoop(reflect, { { 100, 0.24 }, { 1, 0.65 } })
    local gl = group(prop, 119, 179, 65.39, 125.39, { scale = 0.8 })
    k.alphaLoop(img(gl, "bw_hud_ammo_dpadbaseglowanim", 0, 60, 0, 60, { rgb = C(1, 0.15, 0.2), a = 0 }), GLOW_LOOP)

    img(z, GLOW, 167.43, 338.42, 69.38, 209.88, { rgb = C(0.95, 0.08, 0.14), a = 0.28, z = -4 })

    local info = group(z, 162.34, 297.34, 117.5, 174.5, { y = -30 })
    local clip = blackwingNumber(k, info, -12, 96, 0, 48, false)
    local okFx, clipFx = pcall(k.clipEffects, clip, { { e = clip.glow, base = 0.16, peak = 0.65 }, { e = clip.top, base = 0.78, peak = 1 } }, C(1, 0.35, 0.25))
    if not okFx then clipFx = nil end
    local stock = blackwingNumber(k, info, 57, 165, 4.5, 52.5, true)
    local dualLayer = group(info, 0, 110, 0, 48)
    local dual = {
      layer = dualLayer,
      left = k.textRow(dualLayer, "wt", 0, 43, -1, 45, 1),
      right = k.textRow(dualLayer, "wt", 48, 91, -1, 45, 1),
      bar = img(dualLayer, GLOW, 44, 46, 10, 37, { rgb = C(1, 0.88, 0.62), a = 0.9, blend = "add" }),
    }
    dualLayer:SetAlpha(0, 0)

    local eq = group(z, 220.35, 292.5, 94.78, 146, { y = -30 })
    local WHITE, CRIMSON = C(1, 1, 1), C(1, 0.26, 0.26)
    local tac, tacIcon = k.equipTac(eq, 7.15, 44.15, 4.07, 36.07, WHITE, CRIMSON)
    local leth, lethIcon = k.equipTac(eq, 37.15, 74.15, 3.82, 35.82, WHITE, CRIMSON)

    local name = k.glowingWeaponName(info, 10, 165, 54, 72, 1)
    pcall(function() k.rot(name.row, -6) end)
    k.setInfoRow(name.row)
    local okS, sparks = pcall(blackwingSparks, k, name)
    if not okS then sparks = function() end end

    pcall(k.fieldUpgrade, z, ctrl, { 304, 368, 115, 179 }, LENS)
    pcall(k.buildWeaponSlot, name, panel, ctrl, C(1, 0.26, 0.26))

    k.bindAmmo(panel, ctrl, {
      info = info, clip = clip, stock = stock, name = name, dual = dual, clipFx = clipFx,
      tac = tac, leth = leth, tacIcon = tacIcon, lethIcon = lethIcon,
      clipBox = { -12, 96 }, stockBox = { single = { 57, 165 }, dual = { 76, 184 } },
      red = C(1, 0.82, 0.28),
      colors = function(low, st)
        clip.top:SetRGB(low and C(1, 0.72, 0.14) or C(0.76, 0.06, 0.1), 0)
        clip.glow:SetRGB(low and C(1, 0.45, 0.08) or C(1, 0.34, 0.24), 0)
        stock.glow:SetRGB(st == 0 and C(1, 0.72, 0.14) or C(0.68, 0.05, 0.09), 0)
        stock.top:SetRGB(st == 0 and C(1, 0.45, 0.08) or C(1, 0.28, 0.22), 0)
      end,
      onSwitch = sparks,
    })
  end

  local style = {
    name = "Blackwing Station",
    ammo = buildAmmo,
    armorIcon = C(1, 0.26, 0.26),
    armorGlow = C(0.92, 0.06, 0.14),
    salvageMarker = C(1, 0.84, 0.34),
    tubeEmpty = C(0.26, 0.2, 0.22),
    tubeFill = function(f)
      return C(0.18 + 0.82 * f, 0.02 + 0.22 * f, 0.04 + 0.16 * f)
    end,
  }

  KRONOS.hud.registerTheme({
    id = 990777,
    refHex = "7b3a91c4e2d805f1",
    name = "BLACKWING STATION",
    desc = "Blackwing Station: Outbreak - Star Wars Sith crimson holographic zombies HUD.",
    preview = "blackwing_theme_preview",
    gumColor = 15740964,
    gumGlow = "uie_t7_core_hud_mapwidget_panelglow",
    build = function(ctrl, id)
      local kit = KRONOS.require("bo3_hud")
      if not kit then error("the BO3 HUD kit mod (bo3_hud) is not installed or not enabled", 0) end
      return kit.build(ctrl, id, style)
    end,
  })
end
