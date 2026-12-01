"""portrait_check.py - hero portrait integrity (Blackwing, 2D).

Portraits are the face pictures on the hero tiles in the F7 menu. They live
on the PC in kronos/mods/blackwing_menu/images (bw_face_*.png); the public
dev repo has NONE of them (0 bw_face_ files at commit 700d62e), so this
checker takes the images folder as an argument and skips the file checks
with a clear note when it is not given.

  py -3.12 portrait_check.py check --characters <characters.json>
                                    [--heroes-lua <blackwing_heroes_data_post.lua>]
                                    [--images <images dir>] [--json <report.json>]

What it checks, per hero (idx 0 RANDOM is skipped on purpose: the menu hides
it, blackwing_frontend_post.lua L278):
  * no img set -> WARN no_picture (the menu shows the fallback bw_op_tile,
    blackwing_operators_grid_post.lua L217-218) + a render-worklist entry
    with the exact target filename the portrait pipeline would use
    (character_maker_core.py _portrait_jobs: "bw_face_" + slug(name));
  * img set but the file is missing from the images folder -> ERROR
    picture_missing (only when --images is given);
  * img file present: must be a PNG, square, at least 128 px (256 looks
    best -- character_roster.py problems()), and not blank / near-solid
    (a render that came out black or empty);
  * two heroes sharing one picture -> WARN picture_shared;
  * a sibling version of the same person HAS a picture (same person name
    once the "(...)" tag is stripped, character_roster.py person()) ->
    INFO pic_sibling with the exact fix (this is the fix the Character
    Maker itself offers as "pic_sibling");
  * the generated heroes Lua agrees with characters.json (every hero's img
    in the Lua is the JSON's img) -- a stale Lua shows the wrong face.

It never creates portrait art: the 3 missing portraits (Cassian Andor,
Jyn Erso, Poe Dameron) need renders on Matthew's PC. It only finds and
reports them. The one safe fix, Rey (idx 738) <- bw_face_bf17_rey from her
Battlefront II 2017 sibling (idx 378), is delivered as a patch file, not
applied here (see patches/characters_rey_738.json.patch).

Exit code: 0 = no ERRORs, 1 = an ERROR, 2 = usage.
No game, no models, no loader work: 2D pictures only, offline, read-only.
"""

import json
import os
import re
import struct
import sys

FALLBACK_IMG = "bw_op_tile"
RECOMMENDED_SIZE = 256
MIN_SIZE = 128

IDX_RE = re.compile(r"""\{\s*idx\s*=\s*(\d+)\s*,\s*name\s*=\s*"((?:[^"\\]|\\.)*)"[^}]*?\bimg\s*=\s*"([^"]*)\"""")
IMG_RE = re.compile(r"""img\s*=\s*"([^"]*)\"""")


def norm(s):
    return re.sub(r"[^A-Z0-9]+", " ", str(s or "").upper()).strip()


def base_name(shown):
    """character_maker_core.py base_name: strip a trailing "(...)" tag."""
    return re.sub(r"\s*\(.*\)\s*$", "", str(shown)).strip()


def person(name):
    """character_roster.py person(): 'LUKE SKYWALKER (2005)' -> 'LUKE SKYWALKER'."""
    b = base_name(name)
    b = re.sub(r",\s*(FEMALE|MALE|NO HAT).*$", "", b, flags=re.I)
    return norm(b)


def slug(name):
    """character_maker_core.py _portrait_jobs: the filename a new portrait gets."""
    return "bw_face_" + re.sub(r"[^a-z0-9]+", "_", str(name or "").lower()).strip("_")


def png_info(path):
    """(w, h, mode) from the header, or (None, None, None) when not a PNG.
    mode: 6 = RGBA, 2 = RGB, 3 = palette, 0 = greyscale, 4 = grey+alpha."""
    try:
        with open(path, "rb") as fh:
            head = fh.read(33)
    except OSError:
        return None, None, None
    if len(head) < 25 or head[12:16] != b"IHDR":
        return None, None, None
    w, h = struct.unpack(">II", head[16:24])
    return w, h, head[25]


def is_blank(path):
    """True when the picture is (near-)solid: the mean channel standard
    deviation of a 32px thumbnail is under 4 (a render that came out black,
    empty, or one flat colour). Flat two-tone graphics are NOT blank by this
    rule -- only pictures with (almost) no variation at all. None when
    Pillow or the file is unavailable (the check is then skipped)."""
    try:
        from PIL import Image, ImageStat  # noqa: PLC0415
        with Image.open(path) as im:
            rgb = im.convert("RGB")
            rgb.thumbnail((32, 32), Image.LANCZOS)
            return sum(ImageStat.Stat(rgb).stddev) / 3.0 < 4.0
    except Exception:  # noqa: BLE001
        return None


def parse_heroes_lua(text):
    """{idx: img} from blackwing_heroes_data_post.lua rows."""
    out = {}
    for m in IDX_RE.finditer(text):
        out[int(m.group(1))] = m.group(3)
    return out


def check(characters, heroes_lua_text=None, images_dir=None):
    """-> {"findings": [(level, code, idx, text)], "counts": {...},
    "render_worklist": [...], "sibling_fixes": [...]}"""
    findings = []

    def add(level, code, idx, text):
        findings.append((level, code, idx, text))

    heroes = characters.get("heroes", [])
    by_person = {}
    for h in heroes:
        if h.get("idx"):
            by_person.setdefault(person(h["row"].get("name")), []).append(h)
    img_users = {}
    for h in heroes:
        img = (h["row"].get("img") or "")
        if img:
            img_users.setdefault(img, []).append(h["idx"])

    files = None
    if images_dir is not None:
        if not os.path.isdir(images_dir):
            add("ERROR", "images_dir_missing", None, "images folder does not exist: %s" % images_dir)
            images_dir = None
        else:
            files = set(os.listdir(images_dir))
    if images_dir is None:
        add("INFO", "images_not_checked", None,
            "no --images folder given (portraits live on the PC, not in the repo): file checks skipped")

    render_worklist = []
    sibling_fixes = []
    for h in heroes:
        idx = h.get("idx")
        if not idx:
            continue  # RANDOM: the menu hides it (frontend L278)
        row = h["row"]
        name = row.get("name", "")
        img = row.get("img") or ""
        sib_pic = next((o for o in by_person.get(person(name), [])
                        if o is not h and (o["row"].get("img") or "")), None)
        if not img:
            if sib_pic:
                sibling_fixes.append({"idx": idx, "name": name,
                                      "from_idx": sib_pic["idx"],
                                      "from_name": sib_pic["row"].get("name"),
                                      "img": sib_pic["row"]["img"]})
                add("WARN", "no_picture_sibling", idx,
                    "no picture (menu shows fallback %s); the %s version has %s"
                    % (FALLBACK_IMG, sib_pic["row"].get("name"), sib_pic["row"]["img"]))
            else:
                target = slug(name)
                render_worklist.append({"idx": idx, "name": name, "target": target + ".png"})
                add("WARN", "no_picture_render_needed", idx,
                    "no picture (menu shows fallback %s); needs a render as %s.png"
                    % (FALLBACK_IMG, target))
            continue
        if files is not None:
            if img + ".png" not in files:
                add("ERROR", "picture_missing", idx,
                    "picture %s.png is not in the images folder" % img)
                continue
            path = os.path.join(images_dir, img + ".png")
            w, hh, mode = png_info(path)
            if w is None:
                add("ERROR", "picture_not_png", idx, "%s.png is not a PNG" % img)
                continue
            if w != hh or w < MIN_SIZE:
                add("INFO", "picture_shape", idx,
                    "picture is %dx%d (the menu tile is square, %d looks best)" % (w, hh, RECOMMENDED_SIZE))
            blank = is_blank(path)
            if blank:
                add("WARN", "picture_blank", idx,
                    "%s.png looks blank / near-solid: check the render" % img)
        others = [i for i in img_users.get(img, []) if i != idx]
        if others:
            # sharing a picture with another version of the SAME person is the
            # sibling fix working as intended (INFO); sharing it with a
            # different person shows the wrong face in the menu (WARN).
            by_idx = {h["idx"]: h for h in heroes}
            non_sib = [i for i in others
                       if person(by_idx[i]["row"].get("name")) != person(name)]
            if non_sib:
                add("WARN", "picture_shared", idx,
                    "picture %s is also used by idx %s (a different person)"
                    % (img, non_sib))
            else:
                add("INFO", "picture_shared_sibling", idx,
                    "picture %s is also used by idx %s (same person, sibling portrait)"
                    % (img, others))

    lua_imgs = {}
    if heroes_lua_text is not None:
        lua_imgs = parse_heroes_lua(heroes_lua_text)
        for h in heroes:
            idx = h.get("idx")
            if idx is None:
                continue
            want = h["row"].get("img") or ""
            got = lua_imgs.get(idx)
            if got is None:
                add("WARN", "lua_row_missing", idx, "hero idx %d is not in the heroes Lua" % idx)
            elif got != want:
                add("ERROR", "lua_img_mismatch", idx,
                    "Lua says img=%r but characters.json says %r (stale Lua shows the wrong face)"
                    % (got, want))
    counts = {"heroes": len([h for h in heroes if h.get("idx")]),
              "with_picture": sum(1 for h in heroes if h.get("idx") and h["row"].get("img")),
              "no_picture": sum(1 for h in heroes if h.get("idx") and not h["row"].get("img")),
              "errors": sum(1 for l, _c, _i, _t in findings if l == "ERROR"),
              "warnings": sum(1 for l, _c, _i, _t in findings if l == "WARN")}
    return {"findings": findings, "counts": counts,
            "render_worklist": render_worklist, "sibling_fixes": sibling_fixes}


def main(argv=None):
    import argparse
    ap = argparse.ArgumentParser(description="hero portrait checker (see module docstring)")
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("check")
    c.add_argument("--characters", required=True)
    c.add_argument("--heroes-lua", default=None)
    c.add_argument("--images", default=None)
    c.add_argument("--json", default=None)
    a = ap.parse_args(argv)
    with open(a.characters, encoding="utf-8") as fh:
        characters = json.load(fh)
    lua_text = None
    if a.heroes_lua:
        with open(a.heroes_lua, encoding="utf-8", errors="replace") as fh:
            lua_text = fh.read()
    rep = check(characters, lua_text, a.images)
    for level, code, idx, text in rep["findings"]:
        print("%-5s %-24s %-5s %s" % (level, code, "" if idx is None else idx, text))
    print("counts: %(heroes)d heroes, %(with_picture)d with a picture, %(no_picture)d without; "
          "%(errors)d errors, %(warnings)d warnings" % rep["counts"])
    if rep["sibling_fixes"]:
        print("sibling fixes (safe, same person):")
        for f in rep["sibling_fixes"]:
            print("  idx %(idx)d %(name)s <- %(img)s (from idx %(from_idx)d %(from_name)s)"
                  % f)
    if rep["render_worklist"]:
        print("renders needed on the PC (do NOT invent these):")
        for f in rep["render_worklist"]:
            print("  idx %(idx)d %(name)s -> %(target)s" % f)
    if a.json:
        with open(a.json, "w", encoding="utf-8") as fh:
            json.dump({"findings": [list(x) for x in rep["findings"]], "counts": rep["counts"],
                       "render_worklist": rep["render_worklist"],
                       "sibling_fixes": rep["sibling_fixes"]}, fh, indent=1)
    return 0 if rep["counts"]["errors"] == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
