"""Tests for map_d_composite.py - synthetic data only, no game assets.

Run:  python3 tests/test_map_d_composite.py

Ported to tools/tests by merge d2 (12-01): the "real converter" is tools/model_convert.py, which now carries the
map_d hook. Section 3 runs it with the hook switched off (MC.MDC = None, the pre-merge behaviour); section 7 runs the
merged hook itself (default: map_d recorded, nothing composited; --map-d-composite: a NEW *_dissolved.png).
Output goes to a temp folder.

The real-converter checks need tools/model_convert.py from the public dev
repo (main). It is looked for in, order: tests/repo_tools/,
$BLACKWING_REPO_TOOLS, or a tools/ dir next to this folder. If it is not
there those checks SKIP (counted, reported) and the unit checks still run.
"""
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import map_d_composite as MDC  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(tempfile.gettempdir(), "bw_map_d_test")
PASS = []
SKIPPED = []


def check(name, cond, detail=""):
    PASS.append((name, bool(cond), detail))
    print(("PASS " if cond else "FAIL ") + name + ((" -- " + str(detail)) if detail and not cond else ""))


def skip(name, reason):
    SKIPPED.append(name)
    print("SKIP " + name + " -- " + reason)


def sha(path):
    with open(path, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


def write_png(path, mode, size, fn):
    """fn(x, y) -> pixel tuple; writes a real PNG with Pillow."""
    from PIL import Image
    w, h = size
    im = Image.new(mode, (w, h))
    px = im.load()
    for y in range(h):
        for x in range(w):
            px[x, y] = fn(x, y)
    im.save(path)


def make_visual_bundle(root):
    """Synthetic visual bundle mirroring visual_bundle.py's layout:
    manifest + rooms/<room>/<room>.obj/.mtl + textures/.

    Materials:
    * glass     -- RGBA colour (alpha 200), map_d left->right 0..255 gradient, d 0.8
    * opaque    -- RGB colour (no alpha), map_d step 128 left / 255 right, no d
    * plain     -- RGB colour, no map_d (control)
    * solid     -- Kd only, map_d present, no colour map (material_scalars owns it)
    """
    from PIL import Image
    os.makedirs(os.path.join(root, "textures"), exist_ok=True)
    # glass colour: RGBA, alpha 200 everywhere, size 64x64
    write_png(os.path.join(root, "textures", "glass_c.png"), "RGBA", (64, 64),
              lambda x, y: (120, 90, 40, 200))
    # glass map_d: horizontal gradient 0 (x=0) .. 255 (x=63); 32x64 (different size!)
    write_png(os.path.join(root, "textures", "glass_d.png"), "L", (32, 64),
              lambda x, y: round(x * 255 / 31))
    # opaque colour: RGB, size 64x64
    write_png(os.path.join(root, "textures", "opaque_c.png"), "RGB", (64, 64),
              lambda x, y: (200, 180, 140))
    # opaque map_d: step, 128 left half / 255 right half, same size
    write_png(os.path.join(root, "textures", "opaque_d.png"), "L", (64, 64),
              lambda x, y: 128 if x < 32 else 255)
    # plain colour: RGB
    write_png(os.path.join(root, "textures", "plain_c.png"), "RGB", (64, 64),
              lambda x, y: (60, 120, 200))
    rooms = []
    for rid, mtl_text, mats in [
        ("glassroom",
         "newmtl glass\nKd 0.50 0.40 0.20\nmap_d glass_d.png\nd 0.8\n",
         [{"name": "glass", "textures": {"map_kd": "glass_c.png"},
           "colour_map": "glass_c.png", "normal_map": None, "notes": []}]),
        ("opaqueroom",
         "newmtl opaque\nKd 0.80 0.70 0.55\nmap_d opaque_d.png\n",
         [{"name": "opaque", "textures": {"map_kd": "opaque_c.png"},
           "colour_map": "opaque_c.png", "normal_map": None, "notes": []}]),
        ("plainroom",
         "newmtl plain\nKd 0.25 0.50 0.80\n",
         [{"name": "plain", "textures": {"map_kd": "plain_c.png"},
           "colour_map": "plain_c.png", "normal_map": None, "notes": []}]),
        ("solidroom",
         "newmtl solid\nKd 0.10 0.70 0.20\nmap_d glass_d.png\nd 0.6\n",
         [{"name": "solid", "textures": {}, "colour_map": None,
           "normal_map": None, "notes": []}]),
    ]:
        d = os.path.join(root, "rooms", rid)
        os.makedirs(d, exist_ok=True)
        obj = ("mtllib %s.mtl\nv 0 0 0\nv 100 0 0\nv 100 100 0\nv 0 100 0\n"
               "vt 0 0\nvt 1 0\nvt 1 1\nvt 0 1\nvn 0 0 1\nusemtl %s\n"
               "f 1/1/1 2/2/1 3/3/1\nf 1/1/1 3/3/1 4/4/1\n" % (rid, mats[0]["name"]))
        open(os.path.join(d, rid + ".obj"), "w").write(obj)
        open(os.path.join(d, rid + ".mtl"), "w").write(mtl_text)
        rooms.append({"room": rid, "name": rid, "level": 0, "transform": {},
                      "mesh": {"format": "obj", "file": "rooms/%s/%s.obj" % (rid, rid),
                               "mtl": "rooms/%s/%s.mtl" % (rid, rid)},
                      "materials": mats, "verts": 4, "uvs": 4, "normals": 1,
                      "triangles": 2, "bounds_bo7": None, "objects": 1,
                      "top_objects": []})
    man = {"format": "blackwing_visual_bundle", "version": 1, "project": "test",
           "host": "", "rooms": rooms}
    json.dump(man, open(os.path.join(root, "manifest.json"), "w"), indent=1)
    return root


def find_repo_tools():
    for cand in (os.path.dirname(HERE), os.path.join(HERE, "repo_tools"),
                 os.environ.get("BLACKWING_REPO_TOOLS") or "",
                 os.path.join(HERE, "..", "tools")):
        if cand and os.path.isfile(os.path.join(cand, "model_convert.py")):
            return cand
    return None


def main():
    shutil.rmtree(OUT, ignore_errors=True)
    os.makedirs(OUT, exist_ok=True)

    # --- 1. MTL parsing -------------------------------------------------
    parsed = MDC.parse_mtl_lines(
        "newmtl glass\nKd 0.5 0.4 0.2\nmap_d glass_d.png\nd 0.8\n"
        "newmtl solid\nmap_d -bm 0.5 solid_d.png\nTr 0.25\n".splitlines())
    check("parse map_d", parsed["glass"]["alpha_map"] == "glass_d.png", parsed)
    check("parse d as opacity", parsed["glass"]["opacity"] == 0.8, parsed)
    check("parse map_d with MTL option takes last token",
          parsed["solid"]["alpha_map"] == "solid_d.png", parsed)
    check("parse Tr inverts to opacity", parsed["solid"]["opacity"] == 0.75, parsed)
    check("scalars dict carries alpha_map",
          MDC.map_d_from_scalars({"alpha_map": "x.png", "opacity": 0.5}) == ("x.png", 0.5))

    # --- 2. Core composite: exact pixel math -----------------------------
    bundle = make_visual_bundle(os.path.join(OUT, "bundle"))
    tex = os.path.join(bundle, "textures")
    work = os.path.join(OUT, "work")
    os.makedirs(work, exist_ok=True)
    from PIL import Image
    import numpy as np

    # glass: colour alpha 200, map_d gradient (resized 32->64 BOX), opacity 0.8
    rep = MDC.composite_map_d(os.path.join(tex, "glass_c.png"),
                              os.path.join(tex, "glass_d.png"),
                              os.path.join(work, "glass_dissolved.png"), opacity=0.8)
    check("composite returns stats", rep["size"] == [64, 64] and rep["map_d_resized"] is True, rep)
    got = np.asarray(Image.open(os.path.join(work, "glass_dissolved.png")).convert("RGBA"))
    # expected: colour alpha 200 * resized map_d / 255 * 0.8, RGB unchanged
    dmap = np.asarray(Image.open(os.path.join(tex, "glass_d.png")).convert("L")
                      .resize((64, 64), Image.BOX)).astype(float)
    exp_a = np.rint(200.0 * dmap / 255.0 * 0.8).astype(np.uint8)
    check("glass dissolved alpha matches map_d x colour alpha x d, pixel-by-pixel",
          bool((got[:, :, 3] == exp_a).all()),
          "mismatch %d px" % int((got[:, :, 3] != exp_a).sum()))
    check("glass dissolved RGB unchanged",
          bool((got[:, :, :3] == np.asarray([120, 90, 40])).all()))
    check("glass dissolved alpha range 0..160",
          int(got[:, :, 3].min()) == 0 and int(got[:, :, 3].max()) == 160,
          (int(got[:, :, 3].min()), int(got[:, :, 3].max())))
    check("glass dissolved is RGBA", Image.open(os.path.join(work, "glass_dissolved.png")).mode == "RGBA")

    # opaque: RGB colour, map_d step 128/255, no opacity -> RGBA 128/255
    rep2 = MDC.composite_map_d(os.path.join(tex, "opaque_c.png"),
                               os.path.join(tex, "opaque_d.png"),
                               os.path.join(work, "opaque_dissolved.png"))
    got2 = np.asarray(Image.open(os.path.join(work, "opaque_dissolved.png")).convert("RGBA"))
    check("opaque dissolved left half alpha 128, right half 255",
          bool((got2[:, :32, 3] == 128).all() and (got2[:, 32:, 3] == 255).all()))
    check("opaque dissolved RGB unchanged",
          bool((got2[:, :, :3] == np.asarray([200, 180, 140])).all()))

    # fully-opaque map_d + opaque colour -> RGB output, no alpha channel
    write_png(os.path.join(work, "white_d.png"), "L", (64, 64), lambda x, y: 255)
    rep3 = MDC.composite_map_d(os.path.join(tex, "plain_c.png"),
                               os.path.join(work, "white_d.png"),
                               os.path.join(work, "plain_dissolved.png"))
    check("fully opaque map_d gives RGB output, alpha_present False",
          rep3["alpha_present"] is False
          and Image.open(os.path.join(work, "plain_dissolved.png")).mode == "RGB", rep3)

    # safety: never overwrite the source in place
    try:
        MDC.composite_map_d(os.path.join(tex, "glass_c.png"),
                            os.path.join(tex, "glass_d.png"),
                            os.path.join(tex, "glass_c.png"), opacity=0.8)
        check("refuses to overwrite source PNG in place", False, "no error raised")
    except ValueError:
        check("refuses to overwrite source PNG in place", True)

    # --- 3. Real converter: default leaves map_d alone -------------------
    repo_tools = find_repo_tools()
    if not repo_tools:
        skip("real model_convert default run", "no repo tools found (see header)")
        skip("annotate post-process on real bundle", "no repo tools found")
        skip("composite post-process on real bundle", "no repo tools found")
        skip("patched convert --map-d-composite", "no repo tools found")
        skip("patch applies cleanly", "no repo tools found")
    else:
        sys.path.insert(0, repo_tools)
        import model_convert as MC
        _hook = MC.MDC
        MC.MDC = None      # pre-merge behaviour: no map_d hook
        out, _idx = MC.convert(bundle, log=lambda *a: None)
        MC.MDC = _hook
        rows = {}
        for room in ("glassroom", "opaqueroom", "plainroom", "solidroom"):
            rows[room] = json.load(open(os.path.join(out, room, "material.json")))["materials"][0]
        check("before: glass alpha is blend from colour alpha (map_d invisible)",
              rows["glassroom"]["alpha"] == "blend", rows["glassroom"])
        # merge d2: material_scalars (merged by e1 after Muse wrote this) now reads the MTL alpha map and marks the
        # material blend, so the audit gap is closed by scalars when that companion is present.
        _ms = (rows["opaqueroom"].get("scalars") or {}).get("alpha_map")
        check("before: opaque alpha is opaque despite map_d (the audit gap) - or blend via material_scalars",
              rows["opaqueroom"]["alpha"] == "opaque" or (_ms and rows["opaqueroom"]["alpha"] == "blend"),
              rows["opaqueroom"])
        check("before: no map_d key anywhere",
              all("map_d" not in r for r in rows.values()), rows)
        check("before: no dissolved PNG exists",
              not [f for f in os.listdir(os.path.join(out, "textures"))
                   if "dissolved" in f])
        src_sha = {f: sha(os.path.join(out, "textures", f))
                   for f in os.listdir(os.path.join(out, "textures"))
                   if f.endswith("_col.png")}

        # --- 4. annotate (default): record only, source untouched --------
        rep_a = MDC.process_bundle(out, bundle, composite=False)
        rows_a = {}
        for room in ("glassroom", "opaqueroom", "plainroom", "solidroom"):
            rows_a[room] = json.load(open(os.path.join(out, room, "material.json")))["materials"][0]
        check("annotate report counts",
              rep_a["with_map_d"] == 3 and rep_a["composited"] == 0
              and rep_a["annotated_only"] == 2, rep_a)
        check("annotate: glass map_d recorded, not composited",
              rows_a["glassroom"]["map_d"]["file"] == "glass_d.png"
              and rows_a["glassroom"]["map_d"]["composited"] is False
              and rows_a["glassroom"]["map_d"]["present"] is True, rows_a["glassroom"])
        check("annotate: opaque map_d recorded with no opacity key",
              rows_a["opaqueroom"]["map_d"]["file"] == "opaque_d.png"
              and "opacity" not in rows_a["opaqueroom"]["map_d"], rows_a["opaqueroom"])
        check("annotate: plain has no map_d",
              "map_d" not in rows_a["plainroom"], rows_a["plainroom"])
        check("annotate: solid notes the scalars owner, no composite",
              rows_a["solidroom"]["map_d"]["composited"] is False, rows_a["solidroom"])
        check("annotate: no dissolved PNG written",
              not [f for f in os.listdir(os.path.join(out, "textures"))
                   if "dissolved" in f])
        check("annotate: source colour PNGs byte-identical",
              all(sha(os.path.join(out, "textures", f)) == s for f, s in src_sha.items()))
        check("annotate: original textures.colour kept",
              rows_a["glassroom"]["textures"]["colour"]["png"].endswith("_col.png")
              and "colour_dissolved" not in rows_a["glassroom"]["textures"])

        # --- 5. composite (opt-in): new file, source untouched -----------
        rep_c = MDC.process_bundle(out, bundle, composite=True)
        rows_c = {}
        for room in ("glassroom", "opaqueroom", "plainroom", "solidroom"):
            rows_c[room] = json.load(open(os.path.join(out, room, "material.json")))["materials"][0]
        check("composite report counts",
              rep_c["composited"] == 2 and rep_c["with_map_d"] == 3, rep_c)
        diss = [f for f in os.listdir(os.path.join(out, "textures")) if "dissolved" in f]
        check("composite: exactly 2 dissolved PNGs written", len(diss) == 2, diss)
        check("composite: source colour PNGs still byte-identical",
              all(sha(os.path.join(out, "textures", f)) == s for f, s in src_sha.items()))
        g = rows_c["glassroom"]
        check("composite: glass keeps original colour entry, adds colour_dissolved",
              g["textures"]["colour"]["png"].endswith("_col.png")
              and g["textures"]["colour_dissolved"]["png"].endswith("_dissolved.png")
              and g["textures"]["colour_dissolved"]["map_d"] == "glass_d.png"
              and g["textures"]["colour_dissolved"]["colour_png"].endswith("_col.png"), g["textures"])
        check("composite: glass map_d entry records output + sha",
              g["map_d"]["composited"] is True
              and g["map_d"]["output"] == g["textures"]["colour_dissolved"]["png"]
              and len(g["map_d"]["sha256"]) == 64, g["map_d"])
        check("composite: glass alpha range recorded 0..160",
              g["map_d"]["out_alpha_min"] == 0 and g["map_d"]["out_alpha_max"] == 160, g["map_d"])
        o = rows_c["opaqueroom"]
        check("composite: opaque row flips to blend",
              o["alpha"] == "blend" and o["alpha_mode"] == "blend", o)
        check("composite: opaque alpha range recorded 128..255",
              o["map_d"]["out_alpha_min"] == 128 and o["map_d"]["out_alpha_max"] == 255, o["map_d"])
        # pixel-by-pixel verification of the written glass file
        gpath = os.path.join(out, g["textures"]["colour_dissolved"]["png"])
        ggot = np.asarray(Image.open(gpath).convert("RGBA"))
        check("composite: written glass file matches formula pixel-by-pixel",
              bool((ggot[:, :, 3] == exp_a).all())
              and bool((ggot[:, :, :3] == np.asarray([120, 90, 40])).all()))
        opath = os.path.join(out, o["textures"]["colour_dissolved"]["png"])
        ogot = np.asarray(Image.open(opath).convert("RGBA"))
        check("composite: written opaque file matches step pixel-by-pixel",
              bool((ogot[:, :32, 3] == 128).all() and (ogot[:, 32:, 3] == 255).all()))
        check("composite: solid material got no dissolved file",
              "colour_dissolved" not in rows_c["solidroom"]["textures"])
        diss_sha = {f: sha(os.path.join(out, "textures", f)) for f in diss}

        # --- 6. Idempotence + dry-run ------------------------------------
        rep_c2 = MDC.process_bundle(out, bundle, composite=True)
        check("second composite run is a no-op",
              rep_c2["composited"] == 0
              and all(p["status"] in ("already-composited", "no-map_d",
                                      "no-colour-texture", "solid-colour")   # merge d2: scalars solid colour
                      for p in rep_c2["per_material"]), rep_c2)
        check("second run leaves dissolved bytes identical",
              all(sha(os.path.join(out, "textures", f)) == s for f, s in diss_sha.items()))
        rep_d = MDC.process_bundle(out, bundle, composite=True, dry_run=True)
        check("dry-run writes no new files",
              rep_d["composited"] == 0
              and len([f for f in os.listdir(os.path.join(out, "textures"))
                       if "dissolved" in f]) == 2, rep_d)

        # --- 7. merged hook (tools/model_convert.py) ---------------------
        check("model_convert carries the map_d hook", MC.MDC is MDC, repr(MC.MDC))
        MC2, MDC2 = MC, MDC
        patched = os.path.join(OUT, "patched_tools")
        os.makedirs(os.path.join(patched, "tools"), exist_ok=True)
        shutil.copy(os.path.join(repo_tools, "map_d_composite.py"),
                    os.path.join(patched, "tools", "map_d_composite.py"))
        # patched convert, default: map_d recorded, no dissolved file
        out2, _ = MC2.convert(bundle, out=os.path.join(OUT, "bw_models_patched"),
                              log=lambda *a: None)
        prow = json.load(open(os.path.join(out2, "glassroom", "material.json")))["materials"][0]
        check("patched convert default: map_d recorded, nothing composited",
              prow.get("map_d", {}).get("file") == "glass_d.png"
              and prow.get("map_d", {}).get("composited") is False
              and "colour_dissolved" not in prow["textures"], prow)
        check("patched convert default: no dissolved PNG on disk",
              not [f for f in os.listdir(os.path.join(out2, "textures"))
                   if "dissolved" in f])
        # patched convert, opt-in flag: dissolved file written at convert time
        MDC2.OPT_IN = True
        out3, _ = MC2.convert(bundle, out=os.path.join(OUT, "bw_models_patched_optin"),
                              log=lambda *a: None)
        MDC2.OPT_IN = False
        prow3 = json.load(open(os.path.join(out3, "glassroom", "material.json")))["materials"][0]
        check("patched convert --map-d-composite: dissolved written at convert time",
              prow3.get("map_d", {}).get("composited") is True
              and prow3["textures"].get("colour_dissolved", {}).get("png", "").endswith("_dissolved.png")
              and os.path.isfile(os.path.join(out3, prow3["textures"]["colour_dissolved"]["png"])),
              prow3)
        check("patched convert opt-in: original colour PNG still present",
              os.path.isfile(os.path.join(out3, prow3["textures"]["colour"]["png"])))
        # CLI smoke test on the patched copy
        r = subprocess.run([sys.executable,
                            os.path.join(patched, "tools", "map_d_composite.py"),
                            "composite", out2, "--bundle", bundle, "--json"],
                           capture_output=True, text=True)
        check("CLI composite exits 0 and writes dissolved PNGs", r.returncode == 0, r.stderr)
        cli_rep = json.loads(r.stdout)
        check("CLI composite report counts", cli_rep["composited"] == 2, cli_rep)

    bad = [n for n, ok, _ in PASS if not ok]
    print("\n%d checks, %d failed, %d skipped" % (len(PASS), len(bad), len(SKIPPED)))
    print("ALL TESTS PASSED" if not bad else "FAILURES: %s" % bad)
    return 0 if not bad else 1


if __name__ == "__main__":
    sys.exit(main())
