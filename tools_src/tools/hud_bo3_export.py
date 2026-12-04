r"""hud_bo3_export.py - the HUD Maker's "Target: BO3" output (12-01, claude-bo3-hud-snd-wpn).

The same HUD values the BO7 mod uses (read live by tools\hud_maker.pyw from the Kronos Lua / GSC with the
data\hud\hud.json patterns) written as a Black Ops III LUI widget in the owner's style (his ui\uieditor\menus\hud\
T11Hud_zm_factory.lua: LUI.UIImage + "$white", LUI.UIText + fonts/escom.ttf, pcall around engine calls, visibility
sync, NO new bare globals - only the table field CoD.BlackwingHudBo3), plus image GDT entries cloned from his own
i_zm_outbreak_bp_jugg / zm_outbreak_bp_jugg pair, zone lines and a clientuimodel GSC / CSC pair for the numbers.

Pieces: zombie counter (BO3 top-right block: ZOMBIES + HITS "taken / total"), perk row layout (cells for n perks,
CoD.BlackwingHudBo3.perkCell), TEST MODE tag (dvar bw_testmode 1). 1920x1080 BO7 pixels -> BO3 1280x720 (x 2/3).

Out: D:\zm_bo7_staging\bo3_export\hud\  (BW_BO3_EXPORT_OUT moves it)
  ui\uieditor\widgets\HUD\BlackwingHud\BlackwingHudBo3.lua
  scripts\zm\zm_blackwing_hud_bo3.gsc + .csc        (the counter's numbers as clientuimodel fields)
  texture_assets\blackwing_hud\bw_hud_plate_c.png   (counter plate, 64x16 RGBA)
  source_data\blackwing_hud.gdt                     (image + 2d material per picture)
  zone_lines.txt   layout.json   README.txt
Offline only: never runs the BO3 linker, never writes the owner's BO3 project, never touches Kronos.

  py -3.12 tools\hud_bo3_export.py [--values values.json] [--perks N] [--perk-icons] [--out DIR]
"""
import argparse
import importlib.machinery
import importlib.util
import json
import math
import os
import re
import struct
import sys
import zlib

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import bo3_target as T  # noqa: E402

LUA_REL = r"ui\uieditor\widgets\HUD\BlackwingHud\BlackwingHudBo3.lua"
LUA_REQ = "ui.uieditor.widgets.HUD.BlackwingHud.BlackwingHudBo3"
SX = 1280.0 / 1920.0
MAT_LIMIT = 512          # memory bo3-512-material-limit: registered HUD materials per map (scripts use ~451)
PLATE = "bw_hud_plate"


def hud_maker():
    """tools\\hud_maker.pyw as a module (its core functions have no Tk)"""
    p = os.path.join(HERE, "hud_maker.pyw")
    loader = importlib.machinery.SourceFileLoader("bw_hud_maker_core", p)
    spec = importlib.util.spec_from_loader("bw_hud_maker_core", loader)
    m = importlib.util.module_from_spec(spec)
    loader.exec_module(m)
    return m


def live_values():
    """the HUD values from the mod files (same reader as the HUD Maker); (vals, problems)"""
    H = hud_maker()
    spec = H.load_spec()
    vals, _raws, probs = H.read_values(spec, H.read_files(spec))
    return vals, probs, H


def _rgb(v, default=(1.0, 1.0, 1.0)):
    if isinstance(v, (list, tuple)) and len(v) == 3:
        return tuple(round(float(c), 3) for c in v)
    return default


def s(v):
    return round(float(v) * SX, 1)


def lr(x1, x2):
    """BO3 anchors for a 1280 box: right half anchors right (offsets from the right edge)"""
    if (x1 + x2) / 2 > 640:
        return "false, true, %g, %g" % (round(x1 - 1280, 1), round(x2 - 1280, 1))
    return "true, false, %g, %g" % (x1, x2)


def tb(y1, y2):
    if (y1 + y2) / 2 > 360:
        return "false, true, %g, %g" % (round(y1 - 720, 1), round(y2 - 720, 1))
    return "true, false, %g, %g" % (y1, y2)


def layout(vals, H=None, perks=None):
    """the BO3 1280x720 layout {counter, perks, tag} from the HUD values (1920x1080)"""
    b3 = vals.get("b3") or {"S": 1.5, "right_margin": 40, "top_y": 60, "line_height": 26, "label_width": 110, "digits": 5,
                             "digit_width": 16, "label_gap": 8, "lsize": 22, "nsize": 26, "rgb": (1, 1, 1)}
    S = float(b3["S"])
    right = 1920 - b3["right_margin"] * S
    numW = b3["digits"] * b3["digit_width"] * S
    labW = b3["label_width"] * S
    labX = right - numW - b3["label_gap"] * S - labW
    dx = (vals.get("zcount_x") or {}).get("v", 0)
    dy = (vals.get("zcount_y") or {}).get("v", 0)
    y0 = b3["top_y"] * S + dy
    lh = b3["line_height"] * S
    rows = []
    for i, name in enumerate(("ZOMBIES", "HITS")):
        t = y0 + i * lh
        lt = t + (lh - b3["lsize"] * S) / 2
        nt = t + (lh - b3["nsize"] * S) / 2
        rows.append({"name": name, "model": "bw_zcount" if name == "ZOMBIES" else "bw_hits",
                     "label": [s(labX + dx), s(lt), s(labX + labW + dx), s(lt + b3["lsize"] * S)],
                     "number": [s(right - numW + dx), s(nt), s(right + dx), s(nt + b3["nsize"] * S)]})
    plate = [min(r["label"][0] for r in rows) - 6, min(r["label"][1] for r in rows) - 4,
             max(r["number"][2] for r in rows) + 6, max(r["number"][3] for r in rows) + 4]
    counter = {"rows": rows, "plate": [round(c, 1) for c in plate], "rgb": _rgb(b3.get("rgb")),
               "shadow": bool((vals.get("b3_shadow") or {}).get("v", True)),
               "on": bool((vals.get("zcount_on") or {}).get("v", True)),
               "hitdmg": int((vals.get("hitdmg") or {}).get("v", 45))}
    pr = vals.get("perkrow") or {"step": 51, "size": 48, "cols": 34}
    py = (vals.get("perkrow_y") or {}).get("v", 948)
    n = perks
    if n is None and H is not None:
        try:
            n = H.live_perk_count()
        except Exception:
            n = None
    perk = {"size": s(pr["size"]), "step": s(pr["step"]), "cols": int(pr["cols"]), "y": s(py), "count": n or 0,
            "rule": "owner 11-11: all perks small in one bottom row on every HUD style"}
    tm = vals.get("tm_box") or {"w": 300, "h": 30}
    ty = (vals.get("tm_y") or {}).get("y", 6)
    tag = {"box": [s(960 - tm["w"] / 2), s(ty), s(960 + tm["w"] / 2), s(ty + tm["h"])],
           "font": s((vals.get("tm_font") or {}).get("v", 20)),
           "plate": _rgb((vals.get("tm_plate") or {}).get("v"), (0.55, 0.04, 0.04)),
           "text": _rgb((vals.get("tm_text") or {}).get("v"))}
    return {"canvas": [1280, 720], "scale_from_1920": round(SX, 6), "counter": counter, "perks": perk, "tag": tag,
            "label_size": s(b3["lsize"] * S), "number_size": s(b3["nsize"] * S)}


# ------------------------------------------------------------------------------------------------------ Lua
def lua_text(L):
    c, p, t = L["counter"], L["perks"], L["tag"]
    r, g, b = c["rgb"]
    rows = []
    for row in c["rows"]:
        la, nb = row["label"], row["number"]
        rows.append('\t\t{ name = "%s", model = "%s", label = { %s, %s }, number = { %s, %s } },'
                    % (row["name"], row["model"], lr(la[0], la[2]), tb(la[1], la[3]), lr(nb[0], nb[2]), tb(nb[1], nb[3])))
    pl = c["plate"]
    tg = t["box"]
    return "\n".join([
        "-- " + LUA_REL.replace("\\", "/"),
        "-- Made by the Blackwing HUD Maker, Target: BO3 (%s). The BO7 mod's HUD values (data\\hud\\hud.json) scaled" % T.stamp(),
        "-- 1920x1080 -> 1280x720. Owner style (T11Hud_zm_factory.lua): $white + fonts/escom.ttf, pcall, visibility sync.",
        "-- 0 new bare globals: only the table field CoD.BlackwingHudBo3 (memory: a bare global stops the whole file).",
        "-- Materials: $white + %s (one picture, see source_data\\blackwing_hud.gdt). Use from a HUD menu:" % PLATE,
        '--     require( "%s" )' % LUA_REQ,
        "--     CoD.BlackwingHudBo3.new( self, controller )",
        "-- Numbers: clientuimodel fields bw_zcount, bw_hits_taken, bw_hits_total (scripts\\zm\\zm_blackwing_hud_bo3.gsc/.csc).",
        "",
        "local BW = {",
        "\tcounter = {",
        "\t\ton = %s, rgb = { %g, %g, %g }, shadow = %s, labelSize = %g, numberSize = %g," % (
            "true" if c["on"] else "false", r, g, b, "true" if c["shadow"] else "false", L["label_size"], L["number_size"]),
        "\t\tplate = { %s, %s }," % (lr(pl[0], pl[2]), tb(pl[1], pl[3])),
        "\t\trows = {",
    ] + rows + [
        "\t\t},",
        "\t},",
        "\tperks = { size = %g, step = %g, cols = %d, y = %g }," % (p["size"], p["step"], p["cols"], p["y"]),
        "\ttag = { box = { %s, %s }, font = %g, plate = { %g, %g, %g }, text = { %g, %g, %g } }," % (
            lr(tg[0], tg[2]), tb(tg[1], tg[3]), t["font"], *t["plate"], *t["text"]),
        "}",
        "",
        "local function bwPlace( el, a )",
        "\tel:setLeftRight( a[1], a[2], a[3], a[4] )",
        "\tel:setTopBottom( a[5], a[6], a[7], a[8] )",
        "end",
        "",
        "local function bwBox( lr, tb )",
        "\treturn { lr[1], lr[2], lr[3], lr[4], tb[1], tb[2], tb[3], tb[4] }",
        "end",
        "",
        "local function bwRect( parent, a, image, r, g, b, alpha )",
        "\tlocal el = LUI.UIImage.new()",
        "\tbwPlace( el, a )",
        "\tpcall( function () el:setImage( RegisterImage( image or \"$white\" ) ) end )",
        "\tel:setRGB( r, g, b )",
        "\tel:setAlpha( alpha or 1 )",
        "\tparent:addElement( el )",
        "\treturn el",
        "end",
        "",
        "local function bwText( parent, a, str, r, g, b, align )",
        "\tlocal t = LUI.UIText.new()",
        "\tbwPlace( t, a )",
        "\tpcall( function () t:setTTF( \"fonts/escom.ttf\" ) end )",
        "\tif align then",
        "\t\tpcall( function () t:setAlignment( align ) end )",
        "\tend",
        "\tt:setRGB( r, g, b )",
        "\tt:setText( str or \"\" )",
        "\tparent:addElement( t )",
        "\treturn t",
        "end",
        "",
        "local function bwModelInt( controller, name )",
        "\tlocal v = 0",
        "\tpcall( function ()",
        "\t\tlocal m = Engine.GetModel( Engine.GetModelForController( controller ), name )",
        "\t\tif m then v = Engine.GetModelValue( m ) or 0 end",
        "\tend )",
        "\treturn v",
        "end",
        "",
        "-- perk row cell i (1-based) of n perks: centred rows of BW.perks.cols, bottom row at BW.perks.y, next rows above",
        "local function bwPerkCell( i, n )",
        "\tlocal P = BW.perks",
        "\tlocal cols = math.max( 1, P.cols )",
        "\tlocal row = math.floor( ( i - 1 ) / cols )",
        "\tlocal col = ( i - 1 ) % cols",
        "\tlocal cnt = math.min( cols, n - row * cols )",
        "\tlocal x = ( 1280 - cnt * P.step ) / 2 + col * P.step",
        "\tlocal y = P.y - row * P.step",
        "\treturn x, y, x + P.size, y + P.size",
        "end",
        "",
        "CoD.BlackwingHudBo3 = CoD.BlackwingHudBo3 or {}",
        "CoD.BlackwingHudBo3.layout = BW",
        "CoD.BlackwingHudBo3.perkCell = bwPerkCell",
        "",
        "CoD.BlackwingHudBo3.new = function ( menu, controller )",
        "\tlocal root = LUI.UIElement.new()",
        "\troot:setLeftRight( true, true, 0, 0 )",
        "\troot:setTopBottom( true, true, 0, 0 )",
        "\tpcall( function ()",
        "\t\tlocal C = BW.counter",
        "\t\tlocal cr, cg, cb = C.rgb[1], C.rgb[2], C.rgb[3]",
        "\t\tlocal block = LUI.UIElement.new()",
        "\t\tblock:setLeftRight( true, true, 0, 0 )",
        "\t\tblock:setTopBottom( true, true, 0, 0 )",
        "\t\troot:addElement( block )",
        "\t\tbwRect( block, bwBox( { C.plate[1], C.plate[2], C.plate[3], C.plate[4] }, { C.plate[5], C.plate[6], C.plate[7], C.plate[8] } ), \"%s\", 1, 1, 1, 0.55 )" % PLATE,
        "\t\tlocal nums = {}",
        "\t\tfor _, row in ipairs( C.rows ) do",
        "\t\t\tlocal la = { row.label[1], row.label[2], row.label[3], row.label[4], row.label[5], row.label[6], row.label[7], row.label[8] }",
        "\t\t\tlocal na = { row.number[1], row.number[2], row.number[3], row.number[4], row.number[5], row.number[6], row.number[7], row.number[8] }",
        "\t\t\tif C.shadow then",
        "\t\t\t\tbwText( block, { la[1], la[2], la[3] + 1, la[4] + 1, la[5], la[6], la[7] + 1, la[8] + 1 }, row.name, 0, 0, 0, Enum.LUIAlignment.LUI_ALIGNMENT_LEFT )",
        "\t\t\tend",
        "\t\t\tbwText( block, la, row.name, cr, cg, cb, Enum.LUIAlignment.LUI_ALIGNMENT_LEFT )",
        "\t\t\tnums[row.name] = bwText( block, na, \"0\", cr, cg, cb, Enum.LUIAlignment.LUI_ALIGNMENT_RIGHT )",
        "\t\tend",
        "\t\tlocal function syncNumbers()",
        "\t\t\tif nums.ZOMBIES then",
        "\t\t\t\tnums.ZOMBIES:setText( tostring( bwModelInt( controller, \"bw_zcount\" ) ) )",
        "\t\t\tend",
        "\t\t\tif nums.HITS then",
        "\t\t\t\tlocal tot = bwModelInt( controller, \"bw_hits_total\" )",
        "\t\t\t\tif tot > 0 then",
        "\t\t\t\t\tnums.HITS:setText( tostring( bwModelInt( controller, \"bw_hits_taken\" ) ) .. \" / \" .. tostring( tot ) )",
        "\t\t\t\telse",
        "\t\t\t\t\tnums.HITS:setText( \"\" )",
        "\t\t\t\tend",
        "\t\t\tend",
        "\t\tend",
        "\t\tfor _, name in ipairs( { \"bw_zcount\", \"bw_hits_taken\", \"bw_hits_total\" } ) do",
        "\t\t\tpcall( function ()",
        "\t\t\t\tblock:subscribeToModel( Engine.CreateModel( Engine.GetModelForController( controller ), name ), syncNumbers )",
        "\t\t\tend )",
        "\t\tend",
        "\t\tsyncNumbers()",
        "\t\tif not C.on then",
        "\t\t\tblock:setAlpha( 0 )",
        "\t\tend",
        "",
        "\t\tlocal G = BW.tag",
        "\t\tlocal tag = LUI.UIElement.new()",
        "\t\ttag:setLeftRight( true, true, 0, 0 )",
        "\t\ttag:setTopBottom( true, true, 0, 0 )",
        "\t\troot:addElement( tag )",
        "\t\tbwRect( tag, G.box, \"$white\", G.plate[1], G.plate[2], G.plate[3], 0.85 )",
        "\t\tlocal tt = bwText( tag, G.box, \"TEST MODE\", G.text[1], G.text[2], G.text[3], Enum.LUIAlignment.LUI_ALIGNMENT_CENTER )",
        "\t\tlocal on = 0",
        "\t\tpcall( function () on = Engine.DvarInt( nil, \"bw_testmode\" ) end )",
        "\t\ttag:setAlpha( ( on == 1 ) and 1 or 0 )",
        "\tend )",
        "",
        "\tlocal function syncVis()",
        "\t\tlocal show = true",
        "\t\tpcall( function ()",
        "\t\t\tshow = Engine.IsVisibilityBitSet( controller, Enum.UIVisibilityBit.BIT_HUD_VISIBLE )",
        "\t\t\t\tand not Engine.IsVisibilityBitSet( controller, Enum.UIVisibilityBit.BIT_GAME_ENDED )",
        "\t\t\t\tand not Engine.IsVisibilityBitSet( controller, Enum.UIVisibilityBit.BIT_SCOREBOARD_OPEN )",
        "\t\t\t\tand not Engine.IsVisibilityBitSet( controller, Enum.UIVisibilityBit.BIT_UI_ACTIVE )",
        "\t\tend )",
        "\t\troot:setAlpha( show and 1 or 0 )",
        "\tend",
        "\tfor _, bit in ipairs( {",
        "\t\tEnum.UIVisibilityBit.BIT_HUD_VISIBLE,",
        "\t\tEnum.UIVisibilityBit.BIT_GAME_ENDED,",
        "\t\tEnum.UIVisibilityBit.BIT_SCOREBOARD_OPEN,",
        "\t\tEnum.UIVisibilityBit.BIT_UI_ACTIVE,",
        "\t} ) do",
        "\t\tpcall( function ()",
        "\t\t\troot:subscribeToModel( Engine.CreateModel( Engine.GetModelForController( controller ), \"UIVisibilityBit.\" .. bit ), syncVis )",
        "\t\tend )",
        "\tend",
        "\tsyncVis()",
        "\tif menu then",
        "\t\tmenu:addElement( root )",
        "\t\tmenu.BlackwingHudBo3 = root",
        "\tend",
        "\treturn root",
        "end",
        "",
    ])


def gsc_text(hitdmg):
    return "\n".join([
        "// scripts/zm/zm_blackwing_hud_bo3.gsc - Blackwing HUD Maker, Target: BO3 (%s)." % T.stamp(),
        "// The numbers of CoD.BlackwingHudBo3 (ui/uieditor/widgets/HUD/BlackwingHud/BlackwingHudBo3.lua) as clientuimodel",
        "// fields, the road outbreak_bo6_hud.gsc uses: bw_zcount (zombies left this round), bw_hits_taken / bw_hits_total",
        "// (zombie hits taken / hits from full health to down, %d damage a hit = dvar bw_qol_hitdmg as in BO7)." % hitdmg,
        "#using scripts\\codescripts\\struct;",
        "#using scripts\\shared\\callbacks_shared;",
        "#using scripts\\shared\\clientfield_shared;",
        "#using scripts\\shared\\system_shared;",
        "#using scripts\\zm\\_zm_utility;",
        "#using scripts\\shared\\ai\\zombie_utility;",
        "",
        "#insert scripts\\shared\\shared.gsh;",
        "#insert scripts\\shared\\version.gsh;",
        "",
        "#namespace zm_blackwing_hud_bo3;",
        "",
        "REGISTER_SYSTEM_EX( \"zm_blackwing_hud_bo3\", &__init__, undefined, undefined )",
        "",
        "function __init__()",
        "{",
        "    clientfield::register( \"clientuimodel\", \"bw_zcount\", VERSION_SHIP, 10, \"int\" );",
        "    clientfield::register( \"clientuimodel\", \"bw_hits_taken\", VERSION_SHIP, 7, \"int\" );",
        "    clientfield::register( \"clientuimodel\", \"bw_hits_total\", VERSION_SHIP, 7, \"int\" );",
        "    callback::on_spawned( &bw_hud_loop );",
        "}",
        "",
        "function bw_hud_loop()",
        "{",
        "    self endon( \"disconnect\" );",
        "    self notify( \"bw_hud_loop\" );",
        "    self endon( \"bw_hud_loop\" );",
        "    while ( true )",
        "    {",
        "        hit = GetDvarInt( \"bw_qol_hitdmg\", %d );" % hitdmg,
        "        if ( hit < 1 )",
        "            hit = %d;" % hitdmg,
        "        left = zombie_utility::get_current_zombie_count();",
        "        if ( isdefined( level.zombie_total ) )",
        "            left += level.zombie_total;",
        "        self clientfield::set_player_uimodel( \"bw_zcount\", int( min( left, 1023 ) ) );",
        "        tot = int( ( self.maxhealth + hit - 1 ) / hit );",
        "        now = int( ( self.health + hit - 1 ) / hit );",
        "        self clientfield::set_player_uimodel( \"bw_hits_total\", int( min( tot, 127 ) ) );",
        "        self clientfield::set_player_uimodel( \"bw_hits_taken\", int( min( max( tot - now, 0 ), 127 ) ) );",
        "        wait 0.25;",
        "    }",
        "}",
        "",
    ])


def csc_text():
    return "\n".join([
        "// scripts/zm/zm_blackwing_hud_bo3.csc - client half of zm_blackwing_hud_bo3.gsc (Blackwing HUD Maker, Target: BO3).",
        "#using scripts\\codescripts\\struct;",
        "#using scripts\\shared\\clientfield_shared;",
        "#using scripts\\shared\\system_shared;",
        "",
        "#insert scripts\\shared\\shared.gsh;",
        "#insert scripts\\shared\\version.gsh;",
        "",
        "#namespace zm_blackwing_hud_bo3;",
        "",
        "REGISTER_SYSTEM_EX( \"zm_blackwing_hud_bo3\", &__init__, undefined, undefined )",
        "",
        "function __init__()",
        "{",
        "    clientfield::register( \"clientuimodel\", \"bw_zcount\", VERSION_SHIP, 10, \"int\", undefined, !CF_HOST_ONLY, !CF_CALLBACK_ZERO_ON_NEW_ENT );",
        "    clientfield::register( \"clientuimodel\", \"bw_hits_taken\", VERSION_SHIP, 7, \"int\", undefined, !CF_HOST_ONLY, !CF_CALLBACK_ZERO_ON_NEW_ENT );",
        "    clientfield::register( \"clientuimodel\", \"bw_hits_total\", VERSION_SHIP, 7, \"int\", undefined, !CF_HOST_ONLY, !CF_CALLBACK_ZERO_ON_NEW_ENT );",
        "}",
        "",
    ])


# ------------------------------------------------------------------------------------------------------ PNG
def png_bytes(w, h, rgba_fn):
    raw = b"".join(b"\x00" + b"".join(bytes(rgba_fn(x, y)) for x in range(w)) for y in range(h))

    def chunk(tag, data):
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 6, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b""))


def plate_png():
    """64x16 dark plate, left-to-right fade (white in alpha = tinted by setRGB in Lua; dark here)"""
    def px(x, y):
        a = int(200 * (0.35 + 0.65 * x / 63.0))
        return (12, 16, 22, a)
    return png_bytes(64, 16, px)


# ------------------------------------------------------------------------------------------------------ export
def check_lua(text):
    """structure checks: [problems]. No bare global assignment at file level (only CoD.<x> fields), balanced blocks,
    and (when lupa is installed) the text compiles as Lua."""
    probs = []
    depth = 0
    for i, line in enumerate(text.splitlines(), 1):
        code = line.split("--", 1)[0]
        if not code.strip():
            continue
        if depth == 0:
            m = re.match(r"^([A-Za-z_][A-Za-z0-9_]*)\s*=[^=]", code)
            if m and m.group(1) not in ("local",):
                probs.append("line %d: bare global '%s'" % (i, m.group(1)))
            m = re.match(r"^function\s+([A-Za-z_][A-Za-z0-9_]*)\s*\(", code)
            if m:
                probs.append("line %d: global function '%s'" % (i, m.group(1)))
        depth += len(re.findall(r"\b(function|do|then)\b", code)) - len(re.findall(r"\bend\b", code))
        depth -= len(re.findall(r"\belseif\b", code))
        depth += code.count("{") - code.count("}")
    if depth != 0:
        probs.append("blocks / braces not balanced (%d)" % depth)
    try:
        import lupa  # noqa: F401
        from lupa import LuaRuntime
        lua = LuaRuntime()
        ok = lua.eval("function(src) local f, e = load(src) if f then return 'ok' end return e end")(text)
        if ok != "ok":
            probs.append("lua compile: %s" % ok)
    except ImportError:
        pass
    return probs


def export(vals=None, out=None, perks=None, perk_icons=False, say=print):
    H = None
    probs = []
    if vals is None:
        vals, probs, H = live_values()
    if out:
        os.environ["BW_BO3_EXPORT_OUT"] = out
    d = T.out_dir("hud")
    L = layout(vals, H, perks)
    lua = lua_text(L)
    lua_probs = check_lua(lua)
    T.write_text(os.path.join(d, LUA_REL), lua)
    T.write_text(os.path.join(d, "scripts", "zm", "zm_blackwing_hud_bo3.gsc"), gsc_text(L["counter"]["hitdmg"]))
    T.write_text(os.path.join(d, "scripts", "zm", "zm_blackwing_hud_bo3.csc"), csc_text())
    pics = [(PLATE, r"texture_assets\blackwing_hud\%s_c.png" % PLATE)]
    os.makedirs(os.path.join(d, "texture_assets", "blackwing_hud"), exist_ok=True)
    with open(os.path.join(d, "texture_assets", "blackwing_hud", PLATE + "_c.png"), "wb") as fh:
        fh.write(plate_png())
    icon_note = []
    if perk_icons:   # opt-in: our BO7 Augments perk icons as BO3 pictures (each one = one more registered material)
        try:
            with open(os.path.join(T.REPO, "data", "research", "icons.json"), encoding="utf-8") as fh:
                icons = json.load(fh)
            src_dir = icons.get("folder", "")
            for perk, img in sorted((icons.get("perk") or {}).items()):
                src = os.path.join(src_dir, img + ".png")
                if os.path.isfile(src):
                    rel = r"texture_assets\blackwing_hud\%s_c.png" % img
                    with open(src, "rb") as a, open(os.path.join(d, rel), "wb") as b:
                        b.write(a.read())
                    pics.append((img, rel))
        except (OSError, ValueError) as e:
            icon_note.append("perk icons skipped: %s" % e)
    T.write_text(os.path.join(d, "source_data", "blackwing_hud.gdt"), T.ui_image_gdt(pics), crlf=True)
    zone = ["// add to zone_source\\<map>.zone (the owner's zone lists rawfile / material / image lines like these)",
            "rawfile," + LUA_REL.replace("\\", "/"),
            "scriptparsetree,scripts/zm/zm_blackwing_hud_bo3.gsc",
            "scriptparsetree,scripts/zm/zm_blackwing_hud_bo3.csc"]
    for mat, _rel in pics:
        zone += ["material," + mat, "image,i_" + mat]
    T.write_text(os.path.join(d, "zone_lines.txt"), "\n".join(zone) + "\n")
    mats = len(pics) + 1
    L["materials"] = {"new": len(pics), "limit": MAT_LIMIT, "note": "memory: 512 registered HUD materials per map, "
                      "the owner's scripts use ~451 - new pictures should replace, not add"}
    if len(pics) > 40:
        icon_note.append("WARNING %d new pictures: over the ~61 free of the 512 HUD material limit? check before linking" % len(pics))
    T.write_json(os.path.join(d, "layout.json"), L)
    T.write_text(os.path.join(d, "README.txt"), T.readme("Blackwing HUD for Black Ops III", [
        "Same HUD values as the BO7 mod (HUD Maker), as a BO3 LUI widget. Copy the folders into the BO3 mod root",
        "(the owner's zm_battlefront_outbreak or any usermap) - nothing was copied there by the tool.",
        "",
        "1. Copy ui\\, scripts\\, texture_assets\\ into the mod root (same relative paths).",
        "2. source_data\\blackwing_hud.gdt -> the mod's source_data (or paste its entries into an open GDT in APE).",
        "3. Add zone_lines.txt to zone_source\\<map>.zone.",
        "4. In the HUD menu Lua (e.g. ui\\uieditor\\menus\\hud\\T7Hud_zm_factory.lua or the HUD style file), after the menu",
        "   is made:   require( \"%s\" )   then   CoD.BlackwingHudBo3.new( self, controller )" % LUA_REQ,
        "5. In the map .gsc / .csc #using scripts\\zm\\zm_blackwing_hud_bo3; (it registers itself as a system).",
        "6. Perk row: CoD.BlackwingHudBo3.perkCell( i, n ) gives x1, y1, x2, y2 (1280x720) for perk icon i of n;",
        "   all perks small in one bottom row (owner rule 11-11).",
        "7. TEST MODE tag shows when dvar bw_testmode is 1 (off for the owner's play, memory testmode-off-for-owner).",
        "",
        "New pictures: %d (limit: 512 registered HUD materials per map, ~451 used - check before linking)." % len(pics),
        "Lua checks: %s" % ("PASS (no bare globals, balanced%s)" % (", compiles" if _has_lupa() else "") if not lua_probs
                             else "; ".join(lua_probs)),
        "Not done here: BO3 linker, in-game test. Coordinates are the BO7 pixels x 2/3; check the block position in game.",
    ] + ["Read problems: " + p for p in probs] + icon_note))
    say("BO3 HUD export -> %s (%d pictures, Lua %s)" % (d, len(pics), "OK" if not lua_probs else "PROBLEMS"))
    return {"out": d, "lua": os.path.join(d, LUA_REL), "pictures": len(pics), "materials": mats,
            "lua_problems": lua_probs, "read_problems": probs, "layout": L}


def _has_lupa():
    try:
        import lupa  # noqa: F401
        return True
    except ImportError:
        return False


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--values", help="a JSON file of HUD values (as hud_maker --cli status); default: live from the mod")
    ap.add_argument("--perks", type=int, help="perk count for the layout (default: the live count)")
    ap.add_argument("--perk-icons", action="store_true", help="also export our perk icons as BO3 pictures (adds materials)")
    ap.add_argument("--out", help="export root (default D:\\zm_bo7_staging\\bo3_export)")
    a = ap.parse_args(argv)
    vals = None
    if a.values:
        with open(a.values, encoding="utf-8") as fh:
            vals = json.load(fh)
    r = export(vals, a.out, a.perks, a.perk_icons)
    print("RESULT " + json.dumps({k: v for k, v in r.items() if k != "layout"}))
    return 0 if not r["lua_problems"] else 1


if __name__ == "__main__":
    sys.exit(main())
