"""validate_package_manifest.py - expected vertex/triangle counts from the handoff, not literals (upgrade #6, 2026-12-01).

validate_package.py validated only the barrel trial: VERTICES hard-coded
mdl_zm_outbreak_autumn_iron 384 / ..._wood 1152 and triangles 512 in the
return dict, and load_handoff() itself refuses any model that is not
bw_barrel with 512 triangles. The checker was therefore useless for every
model except the one barrel - including the 25 Harvest rooms.

This module derives the expected counts from the handoff instead:

  glb_slots(data)            -> {material slot: {vertices, triangles, base_colour, png_sha256}}
                                from a GLB's own accessors (POSITION count, indices
                                count / 3, embedded base-colour PNG). No EXPECTED table,
                                no model name - any GLB in the handoff shape works.
  load_prop_generic(handoff) -> {"name", "glb", "materials": ((slot, png, sha), ...)}
                                like loader_contract.load_handoff, but without the
                                bw_barrel / 512 locks. It still verifies the receipt:
                                the GLB's SHA-256, the total triangle count, and every
                                material's base-colour name + PNG hash against the GLB.
  expected_counts(handoff, expected_path=None)
                             -> {slot: {"vertices": int, "triangles": int}} from, in order:
                                1. an explicit expected-counts JSON file (--expected, or
                                   <handoff>/expected_counts.json): {"slot": {"vertices": N,
                                   "triangles": N}} (a [vertices, triangles] list works too).
                                   This is the path for models with no single GLB in the
                                   handoff shape (e.g. Harvest rooms).
                                2. the handoff's own GLB (loader-handoff.json + source GLB).
                                3. prepare_handoff.EXPECTED for triangles (barrel only) +
                                   the GLB's POSITION counts for vertices.
                                Raises ValueError naming what is missing - it never
                                silently falls back to the barrel counts.

validate_package.py (patched) uses this module: the count check and the
totals in its return dict come from expected_counts(), and the surface count
must equal the number of expected slots instead of always 2. When the generic
loader cannot read a handoff, validate() falls back to the legacy
load_handoff() path, so the barrel trial keeps working exactly as before.

Offline only. Reads handoff files, never launches BO7, never loads a model
in-game. Nothing here makes BO7 load any BO3 model.

Usage:
  py -3.12 tools\\validate_package.py <streams> <handoff> [--expected expected_counts.json]
  import validate_package_manifest; validate_package_manifest.expected_counts(handoff_dir)
"""
import hashlib
import json
import struct
from pathlib import Path

try:
    import dual_target_check as _DUAL
except ImportError:  # BO3 checks need the shim next to this module; BO7 paths do not
    _DUAL = None


def glb_slots(data):
    """{material slot: {vertices, triangles, base_colour, png_sha256}} from GLB bytes.

    vertices = POSITION accessor count, triangles = indices accessor count / 3,
    base_colour = the embedded PNG's image name + SHA-256 (re-derived from the
    GLB, never trusted from an editable receipt binding).
    """
    if len(data) < 20 or struct.unpack_from("<4sII", data) != (b"glTF", 2, len(data)):
        raise ValueError("Invalid GLB header")
    size, kind = struct.unpack_from("<II", data, 12)
    if kind != 0x4E4F534A:
        raise ValueError("No GLB JSON chunk")
    g = json.loads(data[20:20 + size])
    n, kind = struct.unpack_from("<II", data, 20 + size)
    if kind != 0x004E4942 or n != len(data) - (28 + size):
        raise ValueError("No GLB BIN chunk")
    binary = data[28 + size:]
    meshes = g.get("meshes") or []
    if not meshes:
        raise ValueError("GLB has no meshes")
    accessors = g.get("accessors") or []
    materials = g.get("materials") or []
    textures = g.get("textures") or []
    images = g.get("images") or []
    views = g.get("bufferViews") or []

    def image_bytes(img):
        view = views[img["bufferView"]]
        off = view.get("byteOffset", 0)
        return binary[off:off + view["byteLength"]]

    out = {}
    for mesh in meshes:
        for prim in mesh.get("primitives", []):
            attrs = prim.get("attributes") or {}
            if "POSITION" not in attrs or "indices" not in prim:
                raise ValueError("Primitive is missing POSITION or indices")
            mat = materials[prim["material"]]
            name = mat["name"]
            if name in out:
                raise ValueError("Duplicate material slot in GLB: %s" % name)
            verts = int(accessors[attrs["POSITION"]]["count"])
            idx = int(accessors[prim["indices"]]["count"])
            if idx % 3:
                raise ValueError("Index count for %s is not a multiple of 3" % name)
            tex = (mat.get("pbrMetallicRoughness") or {}).get("baseColorTexture") or {}
            img = images[textures[tex["index"]]["source"]]
            png = image_bytes(img)
            if not png.startswith(b"\x89PNG\r\n\x1a\n"):
                raise ValueError("Base-colour image for %s is not an embedded PNG" % name)
            out[name] = {"vertices": verts, "triangles": idx // 3,
                         "base_colour": img.get("name"), "png_sha256": hashlib.sha256(png).hexdigest()}
    if not out:
        raise ValueError("GLB has no primitives")
    return out


def load_prop_generic(handoff):
    """Read a loader handoff without the bw_barrel / 512 locks. Returns a dict
    {"name", "glb", "materials": ((slot, png name, sha), ...)}. Verifies the
    receipt's GLB SHA-256, total triangles and material bindings against the GLB."""
    handoff = Path(handoff)
    receipt = json.loads((handoff / "loader-handoff.json").read_text(encoding="utf-8"))
    if receipt.get("output_kind") != "maintainer_input_not_a_bo7_package":
        raise ValueError("Not a maintainer-input handoff (output_kind)")
    src = receipt.get("input") or {}
    data = (handoff / src["file"]).read_bytes()
    if hashlib.sha256(data).hexdigest() != src.get("sha256"):
        raise ValueError("GLB checksum mismatch")
    slots = glb_slots(data)
    if src.get("triangles") is not None and int(src["triangles"]) != sum(s["triangles"] for s in slots.values()):
        raise ValueError("Receipt triangle total does not match the GLB")
    receipt_mats = src.get("materials") or {}
    if receipt_mats:
        if set(receipt_mats) != set(slots):
            raise ValueError("Receipt material slots do not match the GLB")
        for slot, m in receipt_mats.items():
            if m.get("base_colour") != slots[slot]["base_colour"] or \
                    m.get("png_sha256") != slots[slot]["png_sha256"]:
                raise ValueError("Receipt material binding for %s does not match the GLB" % slot)
    return {"name": receipt.get("requested_model_name"), "glb": data,
            "materials": tuple((s, slots[s]["base_colour"], slots[s]["png_sha256"]) for s in slots)}


def _read_expected_file(path):
    raw = json.loads(Path(path).read_text(encoding="utf-8"))
    out = {}
    for slot, v in raw.items():
        if isinstance(v, dict):
            out[slot] = {"vertices": int(v["vertices"]), "triangles": int(v["triangles"])}
        elif isinstance(v, (list, tuple)) and len(v) == 2:
            out[slot] = {"vertices": int(v[0]), "triangles": int(v[1])}
        else:
            raise ValueError("Expected counts for %s must be {vertices, triangles} or [vertices, triangles]" % slot)
    if not out:
        raise ValueError("Expected-counts file is empty: %s" % path)
    return out


def expected_counts(handoff=None, expected_path=None):
    """{slot: {"vertices": int, "triangles": int}} for a handoff. See module docstring for the order."""
    if expected_path is not None:
        return _read_expected_file(expected_path)
    if handoff is not None:
        handoff = Path(handoff)
        local = handoff / "expected_counts.json"
        if local.is_file():
            return _read_expected_file(local)
        prop = load_prop_generic(handoff)
        slots = glb_slots(prop["glb"])
        return {s: {"vertices": v["vertices"], "triangles": v["triangles"]} for s, v in slots.items()}
    # Last resort: the barrel's EXPECTED table for triangles + GLB vertices is
    # not possible without a handoff, so fail loudly instead of guessing.
    raise ValueError("No expected counts: give a handoff dir (with loader-handoff.json + source GLB) "
                     "or --expected <expected_counts.json>")


def expected_triangles_from_prepare_handoff(handoff):
    """Barrel-only helper: triangles from prepare_handoff.EXPECTED, vertices from the handoff GLB.

    Kept for the one model whose handoff predates this module; expected_counts()
    above (generic GLB path) covers it too. Raises ValueError when the handoff
    has no GLB or a slot is not in EXPECTED.
    """
    from prepare_handoff import EXPECTED
    prop = load_prop_generic(handoff)
    slots = glb_slots(prop["glb"])
    out = {}
    for slot, v in slots.items():
        if slot not in EXPECTED:
            raise ValueError("Slot %s is not in prepare_handoff.EXPECTED" % slot)
        out[slot] = {"vertices": v["vertices"], "triangles": int(EXPECTED[slot][1])}
    return out


def validate_bo3_outputs(handoff, bo3_root=None, xmodel_dir=None):
    """Validate a loader handoff against BO3 emitter outputs.

    ``handoff`` is a loader-handoff dir (loader-handoff.json + source
    GLB); ``bo3_root`` is a BO3 Mod Tools root holding *.gdt files;
    ``xmodel_dir`` holds <model>.xmodel_export files from the repo
    emitter. See dual_target_check.check_manifest_bo3 for exactly what
    is checked. Sound aliases are always reported not_checked: no BO3
    sound-alias format is proven in the repo, so none is invented.

    Returns the dual_target_check.check_manifest_bo3 dict. Raises
    ValueError only for an unreadable handoff; a missing BO3 reference
    is a problem in the returned dict, never an exception. Raises
    RuntimeError when dual_target_check.py is not importable.
    """
    if _DUAL is None:
        raise RuntimeError(
            "dual_target_check.py is missing next to validate_package_manifest.py: "
            "BO3 checks need it (copy it into tools_src/tools/; no edit lock, it is a new file)")
    prop = load_prop_generic(handoff)
    slots = glb_slots(prop["glb"])
    return _DUAL.check_manifest_bo3(prop, slots, bo3_root=bo3_root, xmodel_dir=xmodel_dir)


def _bo3_cli(argv=None):
    """Minimal CLI: --target bo7 prints expected_counts; --target bo3 runs validate_bo3_outputs."""
    import argparse

    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("handoff", type=Path)
    p.add_argument("--target", choices=["bo7", "bo3"], default="bo7",
                   help="validation target: bo7 (default, print expected counts) or "
                        "bo3 (validate the handoff against BO3 emitter outputs)")
    p.add_argument("--bo3-root", default=None,
                   help="BO3 Mod Tools root holding texture_assets/ art_assets/ source_data (*.gdt)")
    p.add_argument("--xmodel-dir", default=None,
                   help="directory holding <model>.xmodel_export files from the repo emitter")
    a = p.parse_args(argv)
    try:
        if a.target == "bo7":
            print(json.dumps(expected_counts(a.handoff), indent=2))
            return 0
        if a.bo3_root is None and a.xmodel_dir is None:
            p.exit(2, "--target bo3 needs --bo3-root and/or --xmodel-dir\n")
        result = validate_bo3_outputs(a.handoff, bo3_root=a.bo3_root, xmodel_dir=a.xmodel_dir)
    except (OSError, ValueError, KeyError, TypeError, AttributeError, IndexError, struct.error) as exc:
        p.exit(2, "BO3 package validation incomplete: %s\n" % exc)
    print(json.dumps(result, indent=2))
    return 1 if result["problems"] else 0


if __name__ == "__main__":
    raise SystemExit(_bo3_cli())
