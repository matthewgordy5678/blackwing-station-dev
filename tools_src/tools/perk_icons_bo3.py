"""perk_icons_bo3.py - every BO7 perk icon EXACTLY like the owner's BO3 mod (12-01, owner request).

Which BO3 picture belongs to which perk (the BO3 mod is the source of truth, nothing guessed):
  1. a Blackwing perk with its own HUD badge  texture_assets\\zm_battlefront_outbreak\\zm_outbreak_perk_<id>_c.png
     (what the Blackwing map's HUD shows; the stock-map copy zm_outbreak_sp_<id> is the same picture)
  2. else the icon the menu mod's Wunderfizz row names (companion_mod ...\\OutbreakAnyFizzRows.lua, icon = "i_<image>")
  3. else unmatched (keeps our v2 icon).
OWN vs GAME-ART:
  - zm_outbreak_perk_<id> is OWN when the owner's draw scripts made it (tools\\make_perk_icons.ps1,
    make_stock_perk_badges.ps1); the 20 badges those scripts do NOT draw are the West / SAT packs' BO4/BO7 perk icons
    (sheets\\perks.json icon_note "the pack's icon") = GAME-ART.
  - zm_outbreak_sp_<id> (make_sp_icons_from_blackwing.ps1) is a copy or a hue-turned copy of a donor badge: it is
    GAME-ART when its donor is.
LICENCE RULE: GAME-ART pictures are for the owner's PC only (local set). The public set uses our own v2 icon for them,
and data\\perk_icons_gameart_hashes.json lets publish_safety.py BLOCK any of them (exact file or same pixels).

    py -3.12 tools\\perk_icons_bo3.py build [out_dir]     (default D:\\zm_bo7_staging\\perk_icons_bo3)
writes  <out>\\local\\  (every matched perk, BO3 picture)   <out>\\public\\  (own BO3 pictures + v2 for the rest)
        <out>\\sheet_local.png  <out>\\sheet_public.png  <out>\\report.txt
        data\\perk_icons_bo3_map.json  data\\perk_icons_gameart_hashes.json
Never writes into kronos\\mods. Needs Pillow.
"""
import glob
import hashlib
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from PIL import Image, ImageDraw, ImageFont  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BO3 = os.path.expanduser(r"~\Desktop\zm_battlefront_outbreak\zm_battlefront_outbreak")
TEX = os.path.join(BO3, "texture_assets", "zm_battlefront_outbreak")
ART256 = os.path.join(BO3, "art_src", "perk_badges_256")
ROWS_LUA = os.path.join(BO3, "companion_mod", "zm_outbreak_menu", "ui", "uieditor", "widgets", "OutbreakAnyFizz",
                        "OutbreakAnyFizzRows.lua")
SHEET = os.path.join(BO3, "sheets", "perks.json")
PLAN_TSV = os.path.join(BO3, "logs", "perk_icon_plan.tsv")
DRAW_SCRIPTS = [os.path.join(BO3, "tools", "make_perk_icons.ps1"), os.path.join(BO3, "tools", "make_stock_perk_badges.ps1")]
LIVE = r"C:\BO7 Kronos\cod25\kronos\mods\blackwing_menu\images"
V2 = r"D:\zm_bo7_staging\perk_icons_v2\images"
PERKS_JSON = os.path.join(ROOT, "data", "perks", "perks.json")
MAP_JSON = os.path.join(ROOT, "data", "perk_icons_bo3_map.json")
HASH_JSON = os.path.join(ROOT, "data", "perk_icons_gameart_hashes.json")
OUT_DEFAULT = r"D:\zm_bo7_staging\perk_icons_bo3"

# make_sp_icons_from_blackwing.ps1: the plan symbol -> the donor badge (copied from that script)
SP_DONOR = {
    "2316": "deadshot_daiquiri", "2694": "vibro_edge", "E945": "arc_discharge", "ECAD": "blaze_phase",
    "2744": "cryo_shock", "COIN": "wishbone_tonic", "EB52": "bacta_surge", "271A": "quick_revive",
    "E74A": "force_leap", "EC4A": "hyperdrive_cola", "EA18": "juggernog", "270A": "sith_rage",
    "BULLET": "deep_pockets", "231B": "time_dilation", "2620": "blood_wolf", "269B": "timeslip",
    "E7BA": "sith_lightning", "E7B3": "death_perception", "ED1A": "cloaking_device", "2605": "power_synergy",
    "E916": "time_dilation", "2727": "wisp_drone", "EC32": "stuffing_stout",
}
# texture files in the BO3 folder that are game art whatever perk uses them (name prefixes)
GAMEART_PREFIXES = ("zm_outbreak_cp_zmb_perk_icon_", "zm_outbreak_csgo_perk_", "zm_outbreak_h1_perk_",
                    "zm_outbreak_v_ui_icons_zombies_perks_", "t7_", "t8_", "specialty_", "ui_icon_")


def sha_file(p):
    with open(p, "rb") as h:
        return hashlib.sha256(h.read()).hexdigest()


def sha_pixels(im):
    im = im.convert("RGBA")
    return hashlib.sha256(("%dx%d:" % im.size).encode() + im.tobytes()).hexdigest()


def drawn_ids():
    ids = set()
    for f in DRAW_SCRIPTS:
        ids |= set(re.findall(r"^\s{4}([a-z_]+)\s+= ", open(f, encoding="utf-8-sig").read(), re.M))
    return ids


def badge_path(pid):
    return os.path.join(TEX, "zm_outbreak_perk_%s_c.png" % pid)


def classify():
    """-> (mapping {pid: {...}}, unmatched [pid], gameart_badges set)"""
    perks = json.load(open(PERKS_JSON, encoding="utf-8"))["perks"]
    drawn = drawn_ids()
    badges = {os.path.basename(p)[17:-6] for p in glob.glob(os.path.join(TEX, "zm_outbreak_perk_*_c.png"))}
    gameart = {b for b in badges if b not in drawn and b != "glow"}
    rows = dict(re.findall(r'id = "([^"]+)".*?icon = "([^"]+)"', open(ROWS_LUA, encoding="utf-8").read()))
    sheet_icon = {}
    for r in json.load(open(SHEET, encoding="utf-8")):
        h = r.get("hud_icon") or ""
        if h.startswith("zm_outbreak_perk_"):
            sheet_icon[r["id"]] = h[len("zm_outbreak_perk_"):]
    plan_sym = {}
    for line in open(PLAN_TSV, encoding="utf-8"):
        p = line.rstrip("\n").split("\t")
        if len(p) > 2:
            plan_sym[p[0]] = p[2]

    def sp_donor(x):
        """the badge zm_outbreak_sp_<x> was made from (make_sp_icons_from_blackwing.ps1 rules)"""
        if x in badges:
            return x, "copy"
        d = sheet_icon.get(x)
        if not d or d not in badges:
            d = SP_DONOR.get(plan_sym.get(x, ""))
        return (d or "stuffing_stout"), "hue-turned"

    out, unmatched = {}, []
    for p in perks:
        pid = p["id"]
        if pid in badges:
            src = badge_path(pid)
            via, donor, how = "Blackwing HUD badge zm_outbreak_perk_%s" % pid, pid, "own badge"
        elif pid in rows and rows[pid].startswith("i_"):
            img = rows[pid][2:]
            src = os.path.join(TEX, img + "_c.png")
            if not os.path.isfile(src):
                unmatched.append(pid)
                continue
            via = "menu-mod Wunderfizz row icon %s" % img
            if img.startswith("zm_outbreak_sp_"):
                donor, how = sp_donor(img[len("zm_outbreak_sp_"):])
                # check by the picture: a copy / hue turn keeps the donor's alpha exactly. No badge with that alpha =
                # a shield the owner's scripts drew on their own (e.g. the 6 Mustafar-update ones) -> own drawing
                alpha = Image.open(src).convert("RGBA").getchannel("A").tobytes()

                def same(b):
                    im = Image.open(badge_path(b)).convert("RGBA")
                    return im.getchannel("A").tobytes() == alpha
                if not same(donor):
                    hits = [b for b in sorted(badges) if same(b)]
                    donor, how = (hits[0], "alpha match") if hits else (None, "own sp drawing")
            else:
                donor, how = None, "other"
        else:
            unmatched.append(pid)
            continue
        name = os.path.basename(src)
        if donor is None:
            own = not name.startswith(GAMEART_PREFIXES)
        else:
            own = donor not in gameart
        out[pid] = {"src": src, "own": own, "via": via, "donor_badge": donor, "how": how,
                    "why": ("drawn by the owner's BO3 scripts" if own else
                            "from the West/SAT perk pack's BO4/BO7 game icon (%s)" % donor)}
    return out, unmatched, gameart, perks


def hi_res(pid_src, donor, own, size):
    """the BO3 picture as RGBA; for big targets use the owner's 256 px copy of the same drawing when there is one"""
    im = Image.open(pid_src).convert("RGBA")
    if size > im.width and own and donor and os.path.basename(pid_src).startswith("zm_outbreak_perk_"):
        p256 = os.path.join(ART256, donor + ".png")
        if os.path.isfile(p256):
            big = Image.open(p256).convert("RGBA")
            # only when it really is the same drawing (same look once shrunk)
            small = big.resize(im.size, Image.LANCZOS)
            diff = sum(abs(a - b) for a, b in zip(small.tobytes(), im.tobytes())) / (im.width * im.height * 4)
            if diff < 12:
                return big
    return im


def to_size(im, size):
    return im if im.size == (size, size) else im.resize((size, size), Image.LANCZOS)


def rgb(h):
    v = int(h, 16)
    return ((v >> 16) & 255, (v >> 8) & 255, v & 255)


def sheet(items, path, cell=72, cols=14, title=""):
    lab = 28
    rows = (len(items) + cols - 1) // cols
    W, H = cols * (cell * 2 + 14), rows * (cell + lab) + 34
    sh = Image.new("RGB", (W, H), (24, 24, 28))
    d = ImageDraw.Draw(sh)
    try:
        f, ft = ImageFont.truetype("arial.ttf", 11), ImageFont.truetype("arialbd.ttf", 15)
    except OSError:
        f = ft = ImageFont.load_default()
    d.text((6, 8), title, fill=(255, 220, 120), font=ft)
    for i, (label, tag, col, b, a) in enumerate(items):
        x, y = (i % cols) * (cell * 2 + 14) + 5, (i // cols) * (cell + lab) + 34
        for k, im in enumerate((b, a)):
            t = im.convert("RGBA").resize((cell, cell), Image.LANCZOS)
            sh.paste(t, (x + k * (cell + 2), y), t)
        d.text((x, y + cell + 1), label[:int(cell / 3.2)], fill=(235, 235, 235), font=f)
        d.text((x, y + cell + 14), tag, fill=col, font=f)
    sh.save(path, optimize=True)


def build(out):
    import make_augment_icons as mai
    mapping, unmatched, gameart, perks = classify()
    loc, pub = os.path.join(out, "local"), os.path.join(out, "public")
    for d in (loc, pub):
        os.makedirs(d, exist_ok=True)
        for old in glob.glob(os.path.join(d, "*.png")):
            os.remove(old)
    hashes = {"_about": "GAME-ART perk pictures (Activision/Treyarch art via the West/SAT packs or game rips): "
                        "local use only. publish_safety.py BLOCKS any published image whose file sha256 or RGBA pixel "
                        "sha256 is listed here. Written by tools/perk_icons_bo3.py.",
              "file_sha256": {}, "pixel_sha256": {}}

    def add_hash(label, path=None, im=None):
        if path:
            hashes["file_sha256"][sha_file(path)] = label
            im = Image.open(path)
        if im is not None:
            hashes["pixel_sha256"][sha_pixels(im)] = label

    # every game-art source file in the BO3 texture folder, whatever uses it
    for p in glob.glob(os.path.join(TEX, "*.png")):
        n = os.path.basename(p)
        if n.startswith(GAMEART_PREFIXES) or n in {"zm_outbreak_perk_%s_c.png" % g for g in gameart}:
            add_hash("BO3 source " + n, p)
    for pid, m in mapping.items():
        if not m["own"]:
            add_hash("BO3 source " + os.path.basename(m["src"]), m["src"])

    items_l, items_p, counts = [], [], {"own": 0, "gameart": 0}
    for p in perks:
        pid = p["id"]
        live_b = os.path.join(LIVE, "bw_perk_%s.png" % pid)
        live_a = os.path.join(LIVE, "bw_aug_perk_%s.png" % pid)
        bsize, asize = Image.open(live_b).size[0], Image.open(live_a).size[0]
        v2b = Image.open(os.path.join(V2, "bw_perk_%s.png" % pid)).convert("RGBA")
        v2a = Image.open(os.path.join(V2, "bw_aug_perk_%s.png" % pid)).convert("RGBA")
        m = mapping.get(pid)
        if m:
            src = hi_res(m["src"], m["donor_badge"], m["own"], bsize)
            b = to_size(src, bsize)
            art = hi_res(m["src"], m["donor_badge"], m["own"], 256)
            a = mai.emblem(rgb(p["rgb"]), art, "perk")
            a = to_size(a, asize)
            b.save(os.path.join(loc, "bw_perk_%s.png" % pid), optimize=True)
            a.save(os.path.join(loc, "bw_aug_perk_%s.png" % pid), optimize=True)
            m["badge_size"], m["aug_size"] = bsize, asize
            if m["own"]:
                counts["own"] += 1
                pb, pa = b, a
            else:
                counts["gameart"] += 1
                add_hash("local-set bw_perk_%s (game art)" % pid, os.path.join(loc, "bw_perk_%s.png" % pid))
                add_hash("local-set bw_aug_perk_%s (game art)" % pid, os.path.join(loc, "bw_aug_perk_%s.png" % pid))
                pb, pa = v2b, v2a
            tag, col = ("OWN" if m["own"] else "GAME-ART: v2 in public"), ((120, 220, 120) if m["own"] else (255, 120, 90))
            items_l.append((p["name"], tag if m["own"] else "GAME-ART local only", col, b, a))
        else:
            pb, pa = v2b, v2a
            items_l.append((p["name"], "UNMATCHED (v2, not in local)", (150, 150, 160), v2b, v2a))
            tag, col = "UNMATCHED: v2", (150, 150, 160)
        if pb.size != (bsize, bsize) or pa.size != (asize, asize):
            raise SystemExit("size mismatch " + pid)
        pb.save(os.path.join(pub, "bw_perk_%s.png" % pid), optimize=True)
        pa.save(os.path.join(pub, "bw_aug_perk_%s.png" % pid), optimize=True)
        items_p.append((p["name"], tag, col, pb, pa))

    # the public set must not contain a single game-art picture
    for f in glob.glob(os.path.join(pub, "*.png")):
        if sha_file(f) in hashes["file_sha256"] or sha_pixels(Image.open(f)) in hashes["pixel_sha256"]:
            raise SystemExit("public set holds a game-art picture: " + f)

    sheet(items_l, os.path.join(out, "sheet_local.png"),
          title="LOCAL set (owner PC only): BO3 pictures, badge + Augments icon. %d matched (%d own, %d game-art), %d unmatched"
                % (len(mapping), counts["own"], counts["gameart"], len(unmatched)))
    sheet(items_p, os.path.join(out, "sheet_public.png"),
          title="PUBLIC set: own BO3 pictures + our v2 icon for game-art / unmatched perks (safe for GitHub / Workshop / Drive)")
    rec = {"_about": "perk id -> the owner's BO3 picture (src) and whether it is his own drawing (own) or game art "
                     "(local only). Written by tools/perk_icons_bo3.py; unmatched perks keep the v2 icon.",
           "unmatched": unmatched, "perks": mapping}
    json.dump(rec, open(MAP_JSON, "w", encoding="utf-8"), indent=1)
    json.dump(hashes, open(HASH_JSON, "w", encoding="utf-8"), indent=1)
    rep = ["matched %d / %d   own %d   game-art %d   unmatched %d: %s" % (len(mapping), len(perks), counts["own"],
           counts["gameart"], len(unmatched), ", ".join(unmatched)),
           "local:  %s (%d files)" % (loc, len(os.listdir(loc))), "public: %s (%d files)" % (pub, len(os.listdir(pub))),
           "game-art hashes: %d file, %d pixel" % (len(hashes["file_sha256"]), len(hashes["pixel_sha256"])), "",
           "GAME-ART perks (local only):"]
    rep += ["  %-24s %s" % (k, os.path.basename(v["src"]) + "  <- " + v["why"]) for k, v in mapping.items() if not v["own"]]
    open(os.path.join(out, "report.txt"), "w", encoding="utf-8").write("\n".join(rep) + "\n")
    print("\n".join(rep[:5]))


if __name__ == "__main__":
    if len(sys.argv) >= 2 and sys.argv[1] == "build":
        build(sys.argv[2] if len(sys.argv) > 2 else OUT_DEFAULT)
    else:
        print(__doc__)
        sys.exit(2)
