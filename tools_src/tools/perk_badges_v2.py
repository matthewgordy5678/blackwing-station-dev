"""Perk icons v2 (12-01, player feedback: "I wish they all had unique icons so we can SEE why each is different").

Every one of the 215 perks gets its OWN symbol on the menu/HUD badge bw_perk_<id>.png (the shield frame + the perk's colour
family stay as before; the tiny 2-letter badges are gone). The symbol is the same one the perk's Augments icon
bw_aug_perk_<id>.png already uses (tools\\augment_symbols.py, our own vector art), drawn as a light glyph with a dark rim
so it reads at 32 px. Kept as they were: the owner's own Blackwing badges (BO3 tools\\make_perk_icons.ps1 line art)
unless two of them look alike. Replaced: badges/aug icons that were copied pictures (35 "reused" perks) -> our own symbol.

    py -3.12 perk_badges_v2.py build  <out_dir>     images\\ + sheet_*.png + dupes.txt into <out_dir>
Reads the live images only (kronos\\mods\\blackwing_menu\\images); writes nothing there. Needs Pillow. Offline.
"""
import json
import math
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from PIL import Image, ImageChops, ImageDraw, ImageFont  # noqa: E402
import augment_symbols as A  # noqa: E402
from augment_symbols import sym  # noqa: E402
import make_augment_icons as mai  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LIVE = r"C:\BO7 Kronos\cod25\kronos\mods\blackwing_menu\images"
BO3_TEX = os.path.expanduser(r"~\Desktop\zm_battlefront_outbreak\zm_battlefront_outbreak\texture_assets\zm_battlefront_outbreak")
ICONS_JSON = os.path.join(ROOT, "data", "research", "icons.json")
PERKS_JSON = os.path.join(ROOT, "data", "perks", "perks.json")


# ---- three symbols the set was missing (drawn here from plain shapes, like augment_symbols) -----------------------
@sym
def s_spider(g):
    for sx in (-1, 1):
        for i, (a, kx, ky, ex, ey) in enumerate(((0, 70, -70, 120, -150), (1, 95, -20, 170, -40),
                                                (2, 95, 30, 170, 60), (3, 75, 75, 130, 165))):
            g.line([(200, 215), (200 + sx * kx, 215 + ky), (200 + sx * ex, 215 + ey)], 20, A.STEEL)
    g.ell(200, 250, 74, 86, A.GREY)
    g.circ(200, 150, 46, A.GREY)
    g.poly([(176, 205), (224, 205), (200, 250)], A.RED)
    g.poly([(176, 295), (224, 295), (200, 250)], A.RED)


@sym
def s_vulture(g):
    g.spoly([(110, 360), (120, 230), (170, 170), (250, 180), (300, 250), (310, 360), (250, 330), (200, 360), (150, 330)],
            A.BROWN, 2)
    g.ell(205, 182, 78, 34, A.OFF)                                      # the white ruff
    g.line([(205, 170), (235, 120)], 30, A.TAN)                       # bald neck
    g.circ(245, 100, 42, A.TAN)
    g.spoly([(275, 82), (335, 92), (348, 128), (322, 116), (282, 118)], A.GREY, 1)   # hooked beak
    g.circ(250, 92, 9, A.DK)


@sym
def s_turtle(g):
    for x in (120, 270):
        g.rect(x, 270, x + 40, 330, A.LIME, rad=14)
    g.ell(342, 248, 44, 36, A.LIME)
    g.circ(355, 240, 7, A.DK)
    g.poly([(60, 265), (20, 285), (64, 290)], A.LIME)
    g.pie(200, 280, 155, 180, 360, A.GREEN)
    g.rect(45, 268, 355, 292, A.DGREEN, rad=10)
    hx = [(200, 205)] + [(120, 225), (280, 225), (200, 150)]
    for x, y in hx:
        g.ngon(x, y, 40, 6, A.DGREEN, rot=0)
        g.ngon(x, y, 28, 6, A.LIME, rot=0)


@sym
def s_mace(g):
    g.line([(110, 340), (230, 190)], 30, A.BROWN)
    g.rect(92, 322, 150, 356, A.DSTEEL, rad=10)
    for i in range(8):
        a = i * 45
        x, y = A.rp(260, 150, 104, a)
        g.poly([A.rp(260, 150, 60, a - 16), (x, y), A.rp(260, 150, 60, a + 16)], A.GREY)
    g.circ(260, 150, 74, A.STEEL)
    g.circ(238, 128, 20, A.OFF)


@sym
def s_wetfloor(g):
    g.poly([(150, 40), (250, 40), (330, 330), (70, 330)], A.YEL)
    g.rect(60, 320, 340, 350, A.DGOLD, rad=8)
    g.circ(205, 120, 24, A.DK)
    g.line([(200, 150), (180, 220), (230, 250)], 20, A.DK)       # a falling figure
    g.line([(180, 220), (140, 260)], 18, A.DK)
    g.line([(195, 180), (250, 165)], 16, A.DK)
    g.sline([(110, 300), (150, 285), (200, 300), (250, 285), (290, 300)], 16, A.DK)


# ---- which symbol each badge shows ---------------------------------------------------------------------------------
# the 35 perks whose art was a copied picture: our own symbol instead (badge AND Augments icon)
REUSED_SYMBOL = {
    "teleport_shock": "tesla", "hound_hunter": "crosshair+wolf", "hound_tamer": "heart+wolf",
    "mainframe_surge": "heal_aura", "projectionist": "rift+coin", "lava_boots": "boot+flame", "firefly": "lightstar",
    "napalm_skin": "burst", "dragon_scale": "diamond+flame", "phd_slider": "swoosh+bomb", "phd_flopper": "bomb",
    "ethereal_razor": "saber+heart_plus", "dying_wish": "skull", "stone_cold": "guard", "bandolier_bandit": "bullets",
    "blaze_phase": "darkflare", "blood_wolf": "wolf+droplet", "death_perception": "eye", "winters_wail": "frostburst",
    "zombshell": "shatter", "widows_wine": "spider", "tombstone": "coffin", "vulture_aid": "vulture",
    "wisp_tea": "mist", "melee_macchiato": "glove", "elemental_pop": "atom", "electric_cherry": "pulse",
    "timeslip": "clock", "victorious_tortoise": "turtle", "obsidian_skin": "rocks", "ember_rounds": "flame+bullet",
    "slappy_taffy": "stun", "paladin_porter": "mace", "shifting_sherbet": "crown", "slip_trail": "wetfloor",
}
# generated perks whose symbol looked like another badge (4 drops, 5 cups, stairs = rising chart): a different symbol, badge AND aug icon
OVERRIDE = {"sith_blood": "heart_plus", "fighters_fizz": "refresh", "compound_interest": "vault"}
REUSED_SYMBOL.update(OVERRIDE)

# owner's own BO3 line-art badges that look like another badge (crosshair x3, bolt x2): use the aug symbol instead
OWN_CLASH = {"bounty_hunter", "jedi_reflex", "arc_discharge", "bacta_surge"}   # bacta = stock Quick Revive cross


def rgb(h):
    v = int(h, 16)
    return ((v >> 16) & 255, (v >> 8) & 255, v & 255)


def frame_colours(pid, perk_rgb):
    """the colour family the badge already had (top/bottom of its gradient), else from perks.json"""
    p = os.path.join(LIVE, "bw_perk_%s.png" % pid)
    try:
        im = Image.open(p).convert("RGBA")
        if im.size == (64, 64):
            top, bot = im.getpixel((8, 8)), im.getpixel((8, 47))
            if top[3] == 255 and bot[3] == 255 and sum(top[:3]) > 90:
                return top[:3], bot[:3]
    except OSError:
        pass
    c = rgb(perk_rgb)
    return tuple(min(255, int(x * .92 + 24)) for x in c), tuple(int(x * .58) for x in c)


SS = 8   # supersampling on the 64 grid


def frame(top, bot):
    S = 64 * SS
    out = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    m = Image.new("L", (S, S), 0)
    ImageDraw.Draw(m).polygon([(4 * SS, 3 * SS), (61 * SS, 3 * SS), (61 * SS, 51 * SS), (32.5 * SS, 63 * SS),
                               (4 * SS, 51 * SS)], fill=255)
    out.paste((18, 13, 14, 255), (0, 0, S, S), m)
    b = 3 * SS
    mi = Image.new("L", (S, S), 0)
    ImageDraw.Draw(mi).polygon([(4 * SS + b, 3 * SS + b), (61 * SS - b, 3 * SS + b), (61 * SS - b, 51 * SS - b * .4),
                                (32.5 * SS, 63 * SS - b * 2.2), (4 * SS + b, 51 * SS - b * .4)], fill=255)
    g = Image.new("RGBA", (1, S))
    for y in range(S):
        t = y / (S - 1)
        g.putpixel((0, y), tuple(int(top[i] * (1 - t) + bot[i] * t) for i in range(3)) + (255,))
    out.paste(g.resize((S, S)), (0, 0), mi)
    return out


def tone(v):
    """mono symbol greys -> a light glyph: dark rims stay dark, greys/whites lift to 172..255"""
    return 22 if v < 60 else int(125 + (min(v, 255) - 128) * 130 / 127) if v >= 128 else 125


def glyph(symbol):
    im = A.render(symbol, True, outline=11)
    if im is None:
        raise ValueError("no symbol %r" % symbol)
    L = im.convert("L").point(tone)
    return Image.merge("RGBA", (L, L, L.point(lambda v: min(255, v + 3)), im.getchannel("A")))


def badge(symbol, top, bot, size):
    f = frame(top, bot)
    gl = glyph(symbol)
    box = 43 * SS
    k = min(box / gl.width, 41 * SS / gl.height)
    gl = gl.resize((max(1, int(gl.width * k)), max(1, int(gl.height * k))), Image.LANCZOS)
    f.alpha_composite(gl, (int(32.5 * SS - gl.width / 2), int(28.5 * SS - gl.height / 2)))
    return f.resize((size, size), Image.LANCZOS)


# ---- likeness check --------------------------------------------------------------------------------------------------
def glyph_mask(im):
    """the light glyph of a badge (low saturation, bright) as a 32 x 32 grey picture"""
    im = im.convert("RGBA").resize((64, 64), Image.LANCZOS)
    out = Image.new("L", (64, 64), 0)
    px, po = im.load(), out.load()
    for y in range(64):
        for x in range(64):
            r, g, b, a = px[x, y]
            if a > 128 and max(r, g, b) - min(r, g, b) < 40 and max(r, g, b) > 90:
                po[x, y] = max(r, g, b)
    return out.crop((7, 6, 58, 52)).resize((32, 32), Image.LANCZOS)


def phash(gray32):
    v = list(gray32.get_flattened_data())
    n = 32
    cos = [[math.cos(math.pi * (2 * x + 1) * u / (2 * n)) for x in range(n)] for u in range(8)]
    rows = [[sum(v[y * n + x] * cos[u][x] for x in range(n)) for u in range(8)] for y in range(n)]
    dct = [[sum(rows[y][u] * cos[w][y] for y in range(n)) for u in range(8)] for w in range(8)]
    flat = [dct[w][u] for w in range(8) for u in range(8)][1:]
    med = sorted(flat)[len(flat) // 2]
    return sum(1 << i for i, c in enumerate(flat) if c > med)


def ham(a, b):
    return bin(a ^ b).count("1")


def iou(a, b):
    a, b = list(a.point(lambda v: 255 if v > 100 else 0).get_flattened_data()), list(b.point(lambda v: 255 if v > 100 else 0).get_flattened_data())
    i = sum(1 for x, y in zip(a, b) if x and y)
    u = sum(1 for x, y in zip(a, b) if x or y)
    return i / u if u else 1.0


# ---- sheet -------------------------------------------------------------------------------------------------------------
def sheet(items, path, cell, cols=12, title=""):
    rows = (len(items) + cols - 1) // cols
    lab = 26
    W, H = cols * (cell + 10), rows * (cell + lab) + 30
    sh = Image.new("RGB", (W, H), (24, 24, 28))
    d = ImageDraw.Draw(sh)
    try:
        f = ImageFont.truetype("arial.ttf", 11)
        ft = ImageFont.truetype("arialbd.ttf", 15)
    except OSError:
        f = ft = ImageFont.load_default()
    d.text((6, 6), title, fill=(255, 220, 120), font=ft)
    for i, (label, sub, im) in enumerate(items):
        x, y = (i % cols) * (cell + 10) + 5, (i // cols) * (cell + lab) + 30
        t = im.convert("RGBA").resize((cell, cell), Image.LANCZOS)
        sh.paste(t, (x, y), t)
        d.text((x, y + cell + 1), label[:int(cell / 6.2)], fill=(235, 235, 235), font=f)
        d.text((x, y + cell + 13), sub[:int(cell / 6.2)], fill=(140, 150, 165), font=f)
    sh.save(path, optimize=True)


def build(out):
    img_out = os.path.join(out, "images")
    os.makedirs(img_out, exist_ok=True)
    man = json.load(open(ICONS_JSON, encoding="utf-8"))
    perks = json.load(open(PERKS_JSON, encoding="utf-8"))["perks"]
    rows, plan = [], {}
    for p in perks:
        pid = p["id"]
        det = man["detail"].get("bw_aug_perk_" + pid, {})
        live_b = os.path.join(LIVE, "bw_perk_%s.png" % pid)
        size = Image.open(live_b).size
        own = os.path.join(BO3_TEX, "zm_outbreak_perk_%s_c.png" % pid)
        is_own = (os.path.isfile(own) and pid not in REUSED_SYMBOL and pid not in OWN_CLASH and det.get("art") != "reused"
                  and ImageChops.difference(Image.open(own).convert("RGBA"), Image.open(live_b).convert("RGBA")).getbbox() is None)
        if is_own:
            src, symbol = "owner BO3 badge (kept)", det.get("symbol", "")
            b = Image.open(live_b).convert("RGBA")
        else:
            symbol = REUSED_SYMBOL.get(pid) or det.get("symbol")
            if not symbol:
                raise SystemExit("no symbol for " + pid)
            top, bot = frame_colours(pid, p["rgb"])
            b = badge(symbol, top, bot, size[0])
            src = "new: " + symbol
        b.save(os.path.join(img_out, "bw_perk_%s.png" % pid), optimize=True)
        # Augments icon: new only where the symbol changed (copied picture -> our symbol); else the current file
        live_a = os.path.join(LIVE, "bw_aug_perk_%s.png" % pid)
        if pid in REUSED_SYMBOL:
            a = mai.emblem(rgb(p["rgb"]), A.render(symbol), "perk")
        else:
            a = Image.open(live_a).convert("RGBA")
        if a.size != Image.open(live_a).size:
            raise SystemExit("aug size changed for " + pid)
        a.save(os.path.join(img_out, "bw_aug_perk_%s.png" % pid), optimize=True)
        plan[pid] = {"name": p["name"], "symbol": symbol, "source": src, "badge_size": size[0]}
        rows.append((pid, p["name"], symbol, b, a))
    with open(os.path.join(out, "plan.json"), "w", encoding="utf-8") as fh:
        json.dump(plan, fh, indent=1)

    # contact sheets: badges big, badges at HUD size, aug icons
    items = [(n, s, b) for _, n, s, b, _ in rows]
    sheet(items[:108], os.path.join(out, "sheet_badges_1.png"), 96, title="perk badges v2 (1/2) - 96 px")
    sheet(items[108:], os.path.join(out, "sheet_badges_2.png"), 96, title="perk badges v2 (2/2) - 96 px")
    sheet(items, os.path.join(out, "sheet_badges_hud32.png"), 32, cols=24, title="all 215 badges at HUD size 32 px")
    sheet([(n, s, a) for _, n, s, _, a in rows], os.path.join(out, "sheet_aug.png"), 64, cols=16,
          title="Augments icons bw_aug_perk_* (%d replaced with our own symbol, rest unchanged)" % len(REUSED_SYMBOL))

    # likeness check: our 215 badges + the stock badges that share the HUD (deadshot, jugg ...)
    pool = [(pid, b) for pid, _, _, b, _ in rows]
    for extra in ("deadshot_daiquiri", "double_tap", "juggernog", "mule_kick", "quick_revive", "speed_cola", "stamin_up"):
        pe = os.path.join(LIVE, "bw_perk_%s.png" % extra)
        if os.path.isfile(pe):
            pool.append(("STOCK:" + extra, Image.open(pe)))
    masks = [(pid, glyph_mask(im)) for pid, im in pool]
    hashes = [(pid, m, phash(m)) for pid, m in masks]
    close = []
    for i in range(len(hashes)):
        for j in range(i + 1, len(hashes)):
            h = ham(hashes[i][2], hashes[j][2])
            o = iou(hashes[i][1], hashes[j][1])
            if (h <= 10 and o >= 0.6) or o >= 0.85:
                close.append((h, -o, hashes[i][0], hashes[j][0], o))
    close.sort()
    ahs = [(pid, phash(a.convert("L").crop((58, 58, 198, 198)).resize((32, 32), Image.LANCZOS))) for pid, _, _, _, a in rows]
    aclose = sorted((ham(x[1], y[1]), x[0], y[0]) for i, x in enumerate(ahs) for y in ahs[i + 1:] if ham(x[1], y[1]) <= 8)
    syms = {}
    for pid, v in plan.items():
        if v["source"].startswith("new"):
            syms.setdefault(v["symbol"], []).append(pid)
    with open(os.path.join(out, "dupes.txt"), "w", encoding="utf-8") as fh:
        fh.write("badge glyph likeness (perceptual hash distance of 63 bits; <= 12 or shape overlap >= 0.72 listed)\n")
        for h, _, a, b, o in close:
            fh.write("  %-28s %-28s hash %2d  overlap %.2f\n" % (a, b, h, o))
        fh.write("TOTAL close badge pairs: %d\n\nAugments icon likeness (symbol area, hash <= 8):\n" % len(close))
        for h, a, b in aclose:
            fh.write("  %-28s %-28s hash %2d\n" % (a, b, h))
        fh.write("TOTAL close aug pairs: %d\n\nsymbol used twice: %s\n" % (len(aclose), {k: v for k, v in syms.items() if len(v) > 1}))
    kept = sum(1 for v in plan.values() if v["source"].startswith("owner"))
    print("badges: %d (%d owner BO3 kept, %d new)  aug replaced: %d  close badge pairs: %d  close aug pairs: %d"
          % (len(plan), kept, len(plan) - kept, len(REUSED_SYMBOL), len(close), len(aclose)))
    for h, _, a, b, o in close[:40]:
        print("  close", a, b, h, "%.2f" % o)


if __name__ == "__main__":
    if len(sys.argv) >= 3 and sys.argv[1] == "build":
        build(sys.argv[2])
    else:
        print(__doc__)
        sys.exit(2)
