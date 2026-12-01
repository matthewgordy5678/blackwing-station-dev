"""Tests for validate_package_manifest (upgrade #6). Synthetic GLB + streams only; no BO7, no game assets.

Run:  py -3.12 tools	ests	est_validate_package_manifest.py   (12-01, adapted from Muse's zip: tests the merged tools)
"""
import hashlib
import json
import os
import struct
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
UP = os.path.dirname(HERE)
TOOLS = UP
sys.path.insert(0, TOOLS)
import validate_package_manifest as M  # noqa: E402

PASS = []
PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 20  # minimal fake PNG (header only; the parser only checks the magic)


def check(name, cond, extra=""):
    PASS.append((name, bool(cond), extra))
    print(("PASS " if cond else "FAIL ") + name + ((" :: " + str(extra)) if extra and not cond else ""))


def make_glb(slots):
    """slots: [(material, vertices, triangles, png_name, png_bytes)] -> GLB bytes + per-slot png sha."""
    binary = bytearray()
    views, images, textures, materials, accessors, prims = [], [], [], [], [], []
    for i, (mat, verts, tris, png_name, png) in enumerate(slots):
        # image bufferView
        off = len(binary)
        binary += png
        views.append({"buffer": 0, "byteOffset": off, "byteLength": len(png)})
        images.append({"name": png_name, "mimeType": "image/png", "bufferView": len(views) - 1})
        textures.append({"source": len(images) - 1})
        # POSITION / indices / TEXCOORD bufferViews (zeros; only the counts matter here)
        pos_off = len(binary)
        binary += b"\x00" * (verts * 12)
        views.append({"buffer": 0, "byteOffset": pos_off, "byteLength": verts * 12})
        pos_acc = len(accessors)
        accessors.append({"bufferView": len(views) - 1, "componentType": 5126, "count": verts, "type": "VEC3"})
        idx_off = len(binary)
        binary += b"\x00" * (tris * 3 * 2)
        views.append({"buffer": 0, "byteOffset": idx_off, "byteLength": tris * 3 * 2})
        idx_acc = len(accessors)
        accessors.append({"bufferView": len(views) - 1, "componentType": 5123, "count": tris * 3, "type": "SCALAR"})
        uv_off = len(binary)
        binary += b"\x00" * (verts * 8)
        views.append({"buffer": 0, "byteOffset": uv_off, "byteLength": verts * 8})
        uv_acc = len(accessors)
        accessors.append({"bufferView": len(views) - 1, "componentType": 5126, "count": verts, "type": "VEC2"})
        materials.append({"name": mat, "pbrMetallicRoughness": {"baseColorTexture": {"index": len(textures) - 1}}})
        prims.append({"attributes": {"POSITION": pos_acc, "TEXCOORD_0": uv_acc},
                      "indices": idx_acc, "material": len(materials) - 1, "mode": 4})
    g = {"asset": {"version": "2.0"}, "meshes": [{"primitives": prims}], "materials": materials,
         "textures": textures, "images": images, "bufferViews": views, "accessors": accessors}
    jb = json.dumps(g).encode()
    jb += b" " * ((-len(jb)) % 4)
    out = struct.pack("<4sII", b"glTF", 2, 12 + 8 + len(jb) + 8 + len(binary))
    out += struct.pack("<II", len(jb), 0x4E4F534A) + jb
    out += struct.pack("<II", len(binary), 0x004E4942) + bytes(binary)
    return out


def make_handoff(tmp, name, slots):
    """Handoff dir with a source GLB + loader-handoff.json receipt. Returns (dir, glb bytes)."""
    d = os.path.join(tmp, "handoff_" + name)
    os.makedirs(d)
    glb = make_glb(slots)
    with open(os.path.join(d, "bw_test.source.glb"), "wb") as fh:
        fh.write(glb)
    mats = {s[0]: {"triangles": s[2], "base_colour": s[3],
                    "png_sha256": hashlib.sha256(s[4]).hexdigest()} for s in slots}
    receipt = {"output_kind": "maintainer_input_not_a_bo7_package", "requested_model_name": name,
               "input": {"file": "bw_test.source.glb", "sha256": hashlib.sha256(glb).hexdigest(),
                         "triangles": sum(s[2] for s in slots), "materials": mats}}
    with open(os.path.join(d, "loader-handoff.json"), "w") as fh:
        json.dump(receipt, fh)
    return d, glb


def make_streams(tmp, glb, slots, counts=None):
    """Streams folder matching the slots (counts override vertices/triangles per slot)."""
    d = os.path.join(tmp, "streams")
    os.makedirs(d)
    counts = counts or {s[0]: (s[1], s[2]) for s in slots}
    surfaces, shas = [], {}
    for ordinal, (mat, verts, tris, png_name, png) in enumerate(slots):
        v, t = counts[mat]
        files = {"positions": "surface%d.p21" % ordinal, "uv0": "surface%d.uv16" % ordinal,
                 "triangle_list": "surface%d.tri16" % ordinal, "base_colour": "surface%d.png" % ordinal}
        blobs = {files["positions"]: b"\x01\x00\x00\x00\x00\x00\x00\x00" * v,
                 files["uv0"]: struct.pack("<ee", 0.5, 0.5) * v,
                 files["triangle_list"]: b"".join(struct.pack("<HHH", 0, 0, 0) for _ in range(t)),
                 files["base_colour"]: png}
        for fn, data in blobs.items():
            with open(os.path.join(d, fn), "wb") as fh:
                fh.write(data)
            shas[fn] = hashlib.sha256(data).hexdigest()
        surfaces.append({"material": mat, "vertices": v, "triangles": t, "source_image": png_name,
                         "bounds": {"lo": [0, 0, 0], "hi": [1, 1, 1], "mid": [0.5, 0.5, 0.5], "scale": 1.0},
                         "files": files})
    man = {"format": "blackwing_experimental_prop_streams", "version": 1, "runtime": "not_loadable_by_bo7",
           "units": "inches; Z up; V=0 bottom", "source_glb_sha256": hashlib.sha256(glb).hexdigest(),
           "surfaces": surfaces, "sha256": shas}
    with open(os.path.join(d, "manifest.json"), "w") as fh:
        json.dump(man, fh)
    return d


SLOTS = [("mdl_harvest_room_a", 100, 50, "room_a_c.png", PNG + b"A"),
         ("mdl_harvest_room_b", 200, 70, "room_b_c.png", PNG + b"B")]


def main():
    tmp = tempfile.mkdtemp(prefix="bw_val_")
    # --- 1. GLB parsing (non-barrel names, non-barrel counts) ----------------------------------------------
    glb = make_glb(SLOTS)
    slots = M.glb_slots(glb)
    check("glb_slots reads vertices from POSITION counts",
          slots["mdl_harvest_room_a"]["vertices"] == 100 and slots["mdl_harvest_room_b"]["vertices"] == 200, slots)
    check("glb_slots reads triangles from index counts",
          slots["mdl_harvest_room_a"]["triangles"] == 50 and slots["mdl_harvest_room_b"]["triangles"] == 70, slots)
    check("glb_slots re-derives the PNG hash", slots["mdl_harvest_room_a"]["png_sha256"] ==
          hashlib.sha256(PNG + b"A").hexdigest())

    # --- 2. expected_counts from a handoff / explicit file ----------------------------------------------------
    hd, glb = make_handoff(tmp, "bw_test_room", SLOTS)
    exp = M.expected_counts(hd)
    check("expected_counts from the handoff GLB", exp == {"mdl_harvest_room_a": {"vertices": 100, "triangles": 50},
                                                         "mdl_harvest_room_b": {"vertices": 200, "triangles": 70}}, exp)
    exp_p = os.path.join(tmp, "expected.json")
    with open(exp_p, "w") as fh:
        json.dump({"mdl_harvest_room_a": [100, 50], "mdl_harvest_room_b": {"vertices": 200, "triangles": 70}}, fh)
    check("expected_counts from an explicit file (list + dict forms)",
          M.expected_counts(expected_path=exp_p) == exp)
    prop = M.load_prop_generic(hd)
    check("generic loader accepts a non-barrel handoff", prop["name"] == "bw_test_room"
          and len(prop["materials"]) == 2, prop["name"])
    try:
        M.expected_counts()
        check("expected_counts with no source fails loudly", False)
    except ValueError as e:
        check("expected_counts with no source fails loudly", "No expected counts" in str(e), e)

    # --- 3. tampered receipt is caught ---------------------------------------------------------------------------
    bad_hd = os.path.join(tmp, "handoff_bad")
    os.makedirs(bad_hd)
    with open(os.path.join(bad_hd, "bw_test.source.glb"), "wb") as fh:
        fh.write(glb)
    receipt = json.load(open(os.path.join(hd, "loader-handoff.json")))
    receipt["input"]["materials"]["mdl_harvest_room_a"]["png_sha256"] = "0" * 64
    with open(os.path.join(bad_hd, "loader-handoff.json"), "w") as fh:
        json.dump(receipt, fh)
    try:
        M.load_prop_generic(bad_hd)
        check("tampered receipt binding is rejected", False)
    except ValueError as e:
        check("tampered receipt binding is rejected", "does not match the GLB" in str(e), e)

    # --- 4. the patch + validate() end to end ----------------------------------------------------------------------
    patched = os.path.join(TOOLS, "validate_package.py")
    src = open(patched).read()
    check("no hard-coded VERTICES / 512 in the patched count check",
          "VERTICES[" not in src and "'triangles': 512" not in src and "== 2, 'Expected two" not in src, src)
    import validate_package as VP  # noqa: E402
    streams = make_streams(tmp, glb, SLOTS)
    res = VP.validate(__import__("pathlib").Path(streams), __import__("pathlib").Path(hd))
    check("validate() verifies a non-barrel model from its handoff",
          res["status"] == "verified_offline_only" and res["asset"] == "bw_test_room", res)
    check("validate() totals come from the manifest (300 vertices / 120 triangles, not 512)",
          res["vertices"] == 300 and res["triangles"] == 120 and res["surfaces"] == 2, res)
    bad_streams = make_streams(os.path.join(tmp, "bad"), glb, SLOTS,
                               counts={"mdl_harvest_room_a": (100, 51), "mdl_harvest_room_b": (200, 70)})
    try:
        VP.validate(__import__("pathlib").Path(bad_streams), __import__("pathlib").Path(hd))
        check("wrong triangle count fails validation", False)
    except ValueError as e:
        check("wrong triangle count fails validation", "Invalid counts" in str(e), e)
    res = VP.validate(__import__("pathlib").Path(streams), __import__("pathlib").Path(hd),
                      expected_path=exp_p)
    check("validate() accepts an explicit --expected file", res["triangles"] == 120, res)
    # CLI
    p = subprocess.run([sys.executable, patched, streams, hd], capture_output=True, text=True,
                       env=dict(os.environ, PYTHONPATH=TOOLS))
    check("CLI validates the synthetic model", p.returncode == 0 and "verified_offline_only" in p.stdout,
          p.stdout + p.stderr)

    bad = [n for n, ok, _ in PASS if not ok]
    print("\n%d checks, %d failed" % (len(PASS), len(bad)))
    print("ALL TESTS PASSED" if not bad else "FAILURES: " + ", ".join(bad))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
