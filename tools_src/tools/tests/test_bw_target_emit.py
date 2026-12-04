"""Tests for bw_target.py + bo3_model_emit.py (stdlib unittest only).

Covers: target validation, bo7-default byte-identical behaviour, emitter
refuse-on-unproven-field / refuse-on-missing-input, emitter output contents
for a synthetic Barrel-style bundle, dry-run vs write.

Grounding: one test parses the REAL bo3_gdt_textures.py vendored in
tests/fixtures/ (verbatim copy of tools_src/tools/bo3_gdt_textures.py at dev
repo HEAD 4f62359) and asserts the emitter's confirmed GDT field map matches
the field names that file's FIELD regex actually proves. If the repo ever
confirms another field, that test fails until the emitter is updated with a
citation - which is the point.

Run:  python3 -m unittest discover -s tests -v   (from this folder)
"""

import csv
import io
import json
import os
import re
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import bw_target
import bo3_model_emit as eme

FIXTURES = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures")


# ---------------------------------------------------------------------------
# Synthetic bw_models bundle builder (Barrel-style: 512 tris, 2 surfaces).
# Mirrors the real model_convert.py layout exactly (bw_model_index v1,
# bw_model v1, bw_material v1, bw_collision v1, lod<N>.bin 48 bytes/vert).
# Texture files are synthetic placeholders (plain text, NOT real game art).
# ---------------------------------------------------------------------------

def _write(path, content):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    mode = "wb" if isinstance(content, bytes) else "w"
    with open(path, mode, encoding=None if isinstance(content, bytes) else "utf-8") as f:
        f.write(content)


def make_barrel_bundle(root, *, with_colour=True, with_nog=True,
                       with_extra_slots=False, lod0_tris=512):
    """Build a synthetic bw_models bundle for model bw_barrel, room 'barrel'.

    2 surfaces / 2 materials, LOD0 512 tris. Returns the bundle dir.
    """
    bundle = os.path.join(root, "bw_models")
    texdir = os.path.join(bundle, "textures")
    mdir = os.path.join(bundle, "barrel")
    os.makedirs(texdir, exist_ok=True)
    os.makedirs(mdir, exist_ok=True)

    # 512 tris over 2 surfaces; verts chosen so lod0.bin size is exact.
    # Surface A: 300 tris, 320 verts. Surface B: 212 tris, 240 verts.
    surf_a = {"material": "barrel_metal", "verts": 320, "tris": 300,
              "index_type": "u16", "uv_check": {"ok": True}}
    surf_b = {"material": "barrel_wood", "verts": 240, "tris": 212,
              "index_type": "u16", "uv_check": {"ok": True}}
    verts = 320 + 240
    views = []
    offset = 0
    for si, s in enumerate((surf_a, surf_b)):
        for attr, comp, n in (("position", 3, s["verts"]), ("normal", 3, s["verts"]),
                              ("tangent", 4, s["verts"]), ("uv0", 2, s["verts"])):
            nbytes = n * comp * 4
            views.append({"surface": si, "attr": attr, "offset": offset,
                          "bytes": nbytes, "type": "f32", "components": comp})
            offset += nbytes
        nbytes = s["tris"] * 3 * 2
        views.append({"surface": si, "attr": "index", "offset": offset,
                      "bytes": nbytes, "type": "u16", "components": 1})
        offset += nbytes
    lod0_bin = bytes(offset)  # vertex data is verts*48 by construction
    assert offset >= verts * 48
    _write(os.path.join(mdir, "lod0.bin"), lod0_bin)

    mesh = {
        "format": "bw_model", "version": 1, "name": "bw_barrel", "room": "barrel",
        "level": 0, "units": "inches (1 BO7 unit)", "up": "z", "handedness": "right",
        "uv": "v = 0 at the bottom (OBJ)",
        "pivot_world_bo7": [0.0, 0.0, 0.0],
        "placement": {"origin": [0.0, 0.0, 0.0], "angles": [0, 0, 0], "scale": 1.0},
        "bounds_model": {"lo": [-16.0, -16.0, 0.0], "hi": [16.0, 16.0, 32.0], "radius": 24.0},
        "lods": [{"lod": 0, "ratio": 1.0, "tris": lod0_tris, "verts": verts,
                  "surfaces": [surf_a, surf_b], "buffer": "lod0.bin",
                  "views": views, "switch_distance": 0.0}],
    }
    _write(os.path.join(mdir, "mesh.json"), json.dumps(mesh, indent=1))

    materials = []
    for mname in ("barrel_metal", "barrel_wood"):
        colour = None
        if with_colour:
            png = "textures/bw_barrel_%s_col.png" % mname.split("_")[1]
            _write(os.path.join(bundle, png), "synthetic placeholder, not game art\n")
            colour = {"png": png, "size": [512, 512], "srgb": True, "alpha": False,
                      "semantic": "0x47 albedo", "target_format": "BC7 sRGB"}
        nog = None
        if with_nog:
            png = "textures/bw_barrel_%s_nog.png" % mname.split("_")[1]
            _write(os.path.join(bundle, png), "synthetic placeholder, not game art\n")
            nog = {"png": png, "size": [512, 512], "srgb": False,
                   "layout": {"R": "gloss", "G": "normal_y", "B": "occlusion", "A": "normal_x"},
                   "semantic": "0x48 normal/occlusion/gloss"}
        extra = {"emissive": {"png": "textures/bw_barrel_%s_emi.png" % mname.split("_")[1]}} \
            if with_extra_slots else {}
        materials.append({
            "name": mname,
            "textures": {"colour": colour, "nog": nog},
            "notes": [], "extra_slots": extra, "alpha": "opaque",
            "source": {"colour_map": "barrel_%s_c.png" % mname.split("_")[1],
                       "normal_map": "barrel_%s_n.png" % mname.split("_")[1]},
        })
    _write(os.path.join(mdir, "material.json"),
           json.dumps({"format": "bw_material", "version": 1, "model": "bw_barrel",
                       "materials": materials}, indent=1))
    _write(os.path.join(mdir, "collision.json"),
           json.dumps({"format": "bw_collision", "version": 1, "model": "bw_barrel",
                       "space": "model (same as mesh.json)", "kind": "aabb_boxes",
                       "voxel": 32.0, "voxels": 4, "boxes": 2,
                       "box_layout": "x0 y0 z0 x1 y1 z1",
                       "data": [[-16.0, -16.0, 0.0, 16.0, 16.0, 32.0],
                                [-8.0, -8.0, 32.0, 8.0, 8.0, 40.0]]}, indent=1))
    index = {
        "format": "bw_model_index", "version": 1, "made": "2026-12-01 00:00",
        "bundle": "synthetic-barrel", "project": None, "host": None,
        "lod_ratios": [1.0],
        "models": [{"model": "bw_barrel", "room": "barrel", "lods": [(lod0_tris, verts)],
                    "surfaces": 2, "materials": 2, "collision_boxes": 2, "uv_problems": 0}],
        "totals": {"models": 1, "tris_per_lod": [lod0_tris], "bytes": 0, "textures": 4},
        "runtime": "synthetic test fixture",
    }
    _write(os.path.join(bundle, "index.json"), json.dumps(index, indent=1))
    return bundle


class TestTargetValidation(unittest.TestCase):
    def test_valid_targets(self):
        self.assertEqual(bw_target.validate_target("bo7").name, "bo7")
        self.assertEqual(bw_target.validate_target("bo3").name, "bo3")

    def test_case_insensitive_but_canonical(self):
        self.assertEqual(bw_target.validate_target("BO7").name, "bo7")
        self.assertEqual(bw_target.validate_target("  Bo3 ").name, "bo3")

    def test_unknown_targets_refused(self):
        for bad in ("", "bo8", "bo6", "xbox", "bo7+", "bo3-mod-tools", None, 7, "bo"):
            with self.subTest(bad=bad):
                with self.assertRaises(bw_target.UnknownTargetError):
                    bw_target.validate_target(bad)

    def test_unknown_error_names_valid_set(self):
        with self.assertRaises(bw_target.UnknownTargetError) as ctx:
            bw_target.validate_target("bo8")
        self.assertIn("bo7", str(ctx.exception))
        self.assertIn("bo3", str(ctx.exception))

    def test_target_names(self):
        self.assertEqual(bw_target.target_names(), ("bo7", "bo3"))
        self.assertEqual(bw_target.DEFAULT_TARGET, "bo7")


class TestTargetSpecs(unittest.TestCase):
    def test_bo7_script_cap_proven_64(self):
        spec = bw_target.validate_target("bo7")
        self.assertEqual(spec.script_cap, 64)
        self.assertTrue(spec.script_cap_proven)
        self.assertFalse(spec.can_load_models)
        self.assertFalse(spec.can_load_materials)
        self.assertFalse(spec.can_load_world_textures)
        self.assertTrue(spec.can_load_scripts)

    def test_bo3_no_cap_invented(self):
        # The repo proves no BO3 script cap: it must be None + unproven,
        # never a guessed number.
        spec = bw_target.validate_target("bo3")
        self.assertIsNone(spec.script_cap)
        self.assertFalse(spec.script_cap_proven)
        self.assertTrue(spec.can_load_models)
        self.assertIn("gdt", spec.output_formats)

    def test_bo7_default_byte_identical(self):
        # A tool gaining --target must behave exactly as before when the
        # flag is absent: default parses to the bo7 spec, and the bo7 spec
        # is the same object as validate_target("bo7").
        spec = bw_target.parse_target_args([])
        self.assertEqual(spec, bw_target.validate_target("bo7"))
        self.assertEqual(spec.script_cap, 64)
        spec3 = bw_target.parse_target_args(["--target", "bo3"])
        self.assertEqual(spec3.name, "bo3")

    def test_add_target_arg_keeps_existing_args(self):
        import argparse
        p = argparse.ArgumentParser()
        p.add_argument("--foo", default="x")
        bw_target.add_target_arg(p)
        a = p.parse_args([])
        self.assertEqual((a.foo, a.target), ("x", "bo7"))


class TestEmitterGrounding(unittest.TestCase):
    def test_confirmed_fields_match_real_repo_file(self):
        """The emitter's field map must equal what bo3_gdt_textures.py proves.

        Parses the vendored REAL repo file (HEAD 4f62359) and extracts the
        field names from its FIELD regex; asserts the emitter confirms
        exactly those, no more (no guessed normalMap/specularMap/emissive).
        """
        path = os.path.join(FIXTURES, "bo3_gdt_textures.py")
        src = open(path, encoding="utf-8").read()
        # Extract the alternation inside the FIELD regex of the real repo file.
        m = re.search(r'FIELD = re\.compile\(r\'\^"\(\s*([^)]+?)\s*\)', src)
        self.assertIsNotNone(m, "FIELD regex not found in vendored repo file")
        proven = set(x.strip() for x in m.group(1).split("|"))
        self.assertEqual(proven, {"colorMap", "baseImage"})
        emitted = set()
        for kind, fields in eme.CONFIRMED_GDT_FIELDS.items():
            emitted.update(fields)
        self.assertEqual(emitted, proven)
        self.assertNotIn("normalMap", emitted)
        self.assertNotIn("specularMap", emitted)
        self.assertNotIn("emissive", emitted)

    def test_emitted_gdt_parses_with_repo_field_regex(self):
        """Emitted GDT lines must match the repo HEADER/FIELD regexes."""
        header = re.compile(r'^"([^"]+)"\s*\(\s*"(material|image)\.gdf"\s*\)\s*\{?$', re.I)
        field = re.compile(r'^"(colorMap|baseImage)"\s+"((?:\\.|[^"\\])*)"', re.I)
        with tempfile.TemporaryDirectory() as tmp:
            bundle = make_barrel_bundle(tmp)
            _report, files = eme.plan_emit(bundle)
            for line in files["bw_materials.gdt"].splitlines():
                s = line.strip()
                if not s or s.startswith("//"):
                    continue
                if s == "}":
                    continue
                self.assertTrue(header.fullmatch(s) or field.match(s),
                                "GDT line matches neither repo regex: %r" % line)


class TestEmitterBarrel(unittest.TestCase):
    def test_output_contents(self):
        with tempfile.TemporaryDirectory() as tmp:
            bundle = make_barrel_bundle(tmp)
            report, files = eme.plan_emit(bundle)
            self.assertEqual(report["status"], "PARTIAL-UNPROVEN-SLOTS")
            self.assertEqual(report["models_emitted"], 1)
            self.assertEqual(report["materials_emitted"], 2)
            self.assertEqual(report["images_emitted"], 2)
            self.assertEqual(report["sounds_emitted"], 0)

            gdt = files["bw_materials.gdt"]
            # Only confirmed fields appear as real (non-comment) GDT lines.
            self.assertIn('"bw_barrel_metal" ("material.gdf") {', gdt)
            self.assertIn('"colorMap" "bw_barrel_metal_col"', gdt)
            self.assertIn('"bw_barrel_metal_col" ("image.gdf") {', gdt)
            self.assertIn('"baseImage" "textures/bw_barrel_metal_col.png"', gdt)
            self.assertIn('"bw_barrel_wood" ("material.gdf") {', gdt)
            # No unproven field name on any real (non-comment) GDT line.
            data_lines = [l.strip() for l in gdt.splitlines()
                          if l.strip() and not l.strip().startswith("//")]
            for bad in ("normalMap", "specularMap", "emissive"):
                self.assertNotIn(bad, "\n".join(data_lines))
            # Every real GDT line is a confirmed header or a confirmed field.
            for line in data_lines:
                if line == "}":
                    continue
                self.assertTrue(line.startswith('"colorMap"') or line.startswith('"baseImage"')
                                or line.endswith('("material.gdf") {')
                                or line.endswith('("image.gdf") {'),
                                "unproven field emitted: %r" % line)

            # xmodel refs: names + stats only, no fabricated .xmodel content.
            # (Header comments may mention ".xmodel" to explain what is NOT
            # written; check only the data lines.)
            refs = files["xmodel_refs.txt"]
            self.assertIn("xmodel bw_barrel", refs)
            self.assertIn("512 tris", refs)
            self.assertIn("2 surfaces", refs)
            data_lines = [l for l in refs.splitlines() if l and not l.startswith("#")]
            self.assertNotIn(".xmodel", "\n".join(data_lines))

            # images.csv rows.
            rows = list(csv.DictReader(io.StringIO(files["images.csv"])))
            self.assertEqual(len(rows), 2)
            self.assertEqual(rows[0]["image"], "bw_barrel_metal_col")
            self.assertEqual(rows[0]["baseImage"], "textures/bw_barrel_metal_col.png")

            # sound aliases: header only, no fabricated sounds.
            snd = list(csv.reader(io.StringIO(files["sound_aliases.csv"])))
            self.assertEqual(snd, [["alias", "file", "model", "note"]])

            # Unproven slots reported with source detail, never emitted.
            slots = {(u["material"], u["slot"]) for u in report["unproven_slots"]}
            self.assertIn(("barrel_metal", "nog_normal"), slots)
            self.assertIn(("barrel_metal", "nog_occlusion"), slots)
            self.assertIn(("barrel_metal", "nog_gloss"), slots)
            self.assertNotIn(("barrel_metal", "extra_slots"), slots)

    def test_extra_slots_reported(self):
        with tempfile.TemporaryDirectory() as tmp:
            bundle = make_barrel_bundle(tmp, with_extra_slots=True)
            report, _files = eme.plan_emit(bundle)
            slots = {(u["material"], u["slot"]) for u in report["unproven_slots"]}
            self.assertIn(("barrel_metal", "extra_slots"), slots)

    def test_dry_run_writes_nothing(self):
        with tempfile.TemporaryDirectory() as tmp:
            bundle = make_barrel_bundle(tmp)
            out = os.path.join(tmp, "out")
            log = io.StringIO()
            report, written = eme.emit(bundle, out_dir=out, dry_run=True,
                                       log=lambda *a: print(*a, file=log))
            self.assertEqual(written, [])
            self.assertFalse(os.path.exists(out))
            self.assertIn("dry-run", log.getvalue())

    def test_write_then_refuse_overwrite(self):
        with tempfile.TemporaryDirectory() as tmp:
            bundle = make_barrel_bundle(tmp)
            out = os.path.join(tmp, "out")
            _r, written = eme.emit(bundle, out_dir=out, dry_run=False,
                                   log=lambda *a: None)
            self.assertEqual(len(written), 6)
            for name in ("bw_materials.gdt", "xmodel_refs.txt", "images.csv",
                         "sound_aliases.csv", "emit_report.json", "emit_report.md"):
                self.assertTrue(os.path.isfile(os.path.join(out, name)), name)
            # Second write without --overwrite refuses.
            with self.assertRaises(eme.EmitRefusal) as ctx:
                eme.emit(bundle, out_dir=out, dry_run=False, log=lambda *a: None)
            self.assertEqual(ctx.exception.code, "OUTPUT_EXISTS")
            # With --overwrite it succeeds.
            _r, written2 = eme.emit(bundle, out_dir=out, dry_run=False,
                                    overwrite=True, log=lambda *a: None)
            self.assertEqual(len(written2), 6)


class TestEmitterRefusals(unittest.TestCase):
    def _expect(self, code, fn, *args, **kw):
        with self.assertRaises(eme.EmitRefusal) as ctx:
            fn(*args, **kw)
        self.assertEqual(ctx.exception.code, code, ctx.exception)

    def test_missing_bundle(self):
        self._expect("MISSING_INPUT", eme.plan_emit, "/nonexistent/bw_models")

    def test_bad_index_format(self):
        with tempfile.TemporaryDirectory() as tmp:
            bundle = make_barrel_bundle(tmp)
            idx = json.load(open(os.path.join(bundle, "index.json"), encoding="utf-8"))
            idx["format"] = "something_else"
            json.dump(idx, open(os.path.join(bundle, "index.json"), "w", encoding="utf-8"))
            self._expect("BAD_INDEX", eme.plan_emit, bundle)

    def test_missing_model_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            bundle = make_barrel_bundle(tmp)
            os.remove(os.path.join(bundle, "barrel", "material.json"))
            self._expect("MISSING_INPUT", eme.plan_emit, bundle)

    def test_missing_colour_refuses(self):
        # A material with no colour texture: no colorMap can be emitted.
        with tempfile.TemporaryDirectory() as tmp:
            bundle = make_barrel_bundle(tmp, with_colour=False)
            self._expect("MISSING_COLOUR", eme.plan_emit, bundle)

    def test_missing_colour_allowed_with_flag(self):
        with tempfile.TemporaryDirectory() as tmp:
            bundle = make_barrel_bundle(tmp, with_colour=False)
            report, files = eme.plan_emit(bundle, allow_untextured=True)
            self.assertIn("UNTEXTURED", files["bw_materials.gdt"])
            self.assertTrue(all(m["untextured"] for m in report["models"][0]["materials"]))
            # No real colorMap field line (header comments may name the field).
            field_lines = [l.strip() for l in files["bw_materials.gdt"].splitlines()
                           if l.strip().startswith('"colorMap"')]
            self.assertEqual(field_lines, [])

    def test_missing_texture_file_refuses(self):
        with tempfile.TemporaryDirectory() as tmp:
            bundle = make_barrel_bundle(tmp)
            os.remove(os.path.join(bundle, "textures", "bw_barrel_metal_col.png"))
            self._expect("MISSING_TEXTURE", eme.plan_emit, bundle)

    def test_corrupt_lod_refuses(self):
        with tempfile.TemporaryDirectory() as tmp:
            bundle = make_barrel_bundle(tmp)
            with open(os.path.join(bundle, "barrel", "lod0.bin"), "wb") as f:
                f.write(b"\x00" * 10)  # far below verts*48
            self._expect("CORRUPT_LOD", eme.plan_emit, bundle)

    def test_strict_refuses_on_unproven_slot(self):
        with tempfile.TemporaryDirectory() as tmp:
            bundle = make_barrel_bundle(tmp)  # has NOG -> unproven slots
            self._expect("UNPROVEN_SLOT", eme.plan_emit, bundle, strict=True)

    def test_strict_passes_without_unproven_slots(self):
        with tempfile.TemporaryDirectory() as tmp:
            bundle = make_barrel_bundle(tmp, with_nog=False)
            report, _files = eme.plan_emit(bundle, strict=True)
            self.assertEqual(report["status"], "COMPLETE")
            self.assertEqual(report["unproven_slots"], [])

    def test_cli_exit_codes(self):
        with tempfile.TemporaryDirectory() as tmp:
            bundle = make_barrel_bundle(tmp)
            # dry-run ok -> 0
            self.assertEqual(eme.main(["emit", bundle]), 0)
            # missing bundle -> 2
            self.assertEqual(eme.main(["emit", "/nonexistent/bw_models"]), 2)
            # strict with NOG -> 2
            self.assertEqual(eme.main(["emit", bundle, "--strict"]), 2)


if __name__ == "__main__":
    unittest.main(verbosity=2)
