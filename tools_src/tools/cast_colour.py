"""cast_colour.py - carry MTL base_colour into the Cast colour layer (c0/cl).

Offline only. No BO7 touch, no injection, no anti-tamper bypass, no game
assets published. Built 2026-12-01 for Blackwing Station (follow-up #7 in
tools_audit_3d.md).

**This does NOT make BO7 load any model or texture in-game.** Kronos
v1.42 cannot load new models, materials, zones or world textures; that
still waits for a supported loader (Kronos / Hina / official). This only
makes the offline `.cast` handoff carry the colour the source material
already declares, instead of dropping it.

## The gap (grounded in the public dev repo)

* `tools/model_convert.py`, `write_cast`: writes `vp vn vt u0 ul f m`
  but no `c0` / `cl` (colour layer) and no `wb` / `wv` / `mi`, although
  `docs/3d_models_plan.md` §1.1 lists `c0 cl wb wv mi` among the Cast
  properties seen on the 1,158 GrayWolf surfaces, and the converter's own
  docstring says a surface carries "one UV set (u0), one colour layer
  (c0)". The `.cast` handoff is therefore thinner than a real GrayWolf
  Cast.
* The colour to carry comes from the scalars upgrade
  (`model_material_scalars`, #1): it records `base_colour` (MTL `Kd` as
  0-255 RGB) and `opacity` in `material.json`. This module reads that
  value from `material.json` and never invents a colour: no `base_colour`
  means no `c0`, full stop.

## What it does

1. `decide_colour(row)` — for one `material.json` row, returns the
   per-vertex RGBA (0-1 floats) to write, or why there is none:
   - present only when the row has a valid `base_colour` **and** the
     material has no real colour map. When a colour map exists the map
     is the colour (the scalars upgrade's own rule: "Kd recorded;
     colour map kept (map wins in the viewer)") — writing `Kd` as a
     vertex tint on top of the map would double-apply the colour. The
     scalars solid-colour fallback PNG (written *from* Kd when there
     is no map, `"source": "scalar Kd (no colour map)"`) does NOT count
     as a map: it IS the base colour, so `c0` is still carried for
     those materials. Pass `carry_textured=True` to override the rule
     entirely (documented, off by default).
   - alpha comes from the row's `opacity` (MTL `d` / `1 - Tr`), clamped
     to 0-1; 1.0 when no opacity is recorded.
2. `write_cast` patch (see `patches/`) — per mesh surface, after `ul`,
   writes `c0` (type `v4`, one RGBA float per vertex, all equal to the
   material's base colour) and `cl` (`b`, [1]) — the same relative order
   as GrayWolf (`... u0 ul c0 cl ... f m`).
3. Post-process CLI — `cast_colour.py colour <bw_models dir>` rewrites
   already-converted `.cast` files, adding `c0`/`cl` from the
   `material.json` next to them. Idempotent: a mesh that already has
   `c0` is left byte-identical.

## What is NOT carried (labelled, not faked)

* `wb` / `wv` — bone indices / bone weights. The visual bundle has no
  skeleton or rig data, so any bone index or weight would be invented.
  `3d_models_plan.md` §1.1: "world props are rigid, one bone" — a loader
  treats a mesh with no `wb`/`wv` as rigid; we do not fabricate a bone.
* `mi` — Cast `mi` is the **maximum weight influence** (per the public
  Cast spec, `dtzxporter/cast`, `Mesh.MaximumWeightInfluence`), not a
  material index. It only has meaning together with `wb`/`wv`, so it is
  not written without them. The material link is already carried by
  `m` (material node hash), which the writer has always written.

## Encoding choices (labelled assumptions, not verified mappings)

* `c0` is written as type `v4` (float RGBA per vertex) — the unpacked
  form in the public Cast spec (`Mesh.SetVertexColorBuffer` writes `4v`
  for float input; the packed-integer `i` / `CastColor` form is the
  alternative). Our writer already writes all vertex data as floats,
  and the spec library reads both forms.
* `cl` is written as type `b` with value `[1]`, exactly like the
  writer's existing `ul` (`b`, `[1]`).
* The colour is written **as authored** (MTL `Kd`, sRGB 0-255 -> 0-1
  floats). No sRGB->linear conversion is applied: the Cast spec ships
  `CastColor.sRGBToLinear`, but GrayWolf's convention for `c0` is not
  verifiable from repo data. A loader author should check this against
  a real GrayWolf export before trusting the tint.

## Use

    py -3.12 tools\\cast_colour.py colour <bw_models dir> [--colour-textured] [--dry-run] [--json]
    py -3.12 tools\\cast_colour.py check <file.cast>

Exit 0 = at least one mesh carries a c0 layer after the run,
1 = none / bad input. A `cast_colour_report.json` is written next to
`index.json` (unless --dry-run). With the `model_convert` patch
applied, c0 is written at convert time and the post-process step is a
no-op for those files (it skips meshes that already carry c0).

Merge order: the **scalars patch lands FIRST** (it is what puts
`base_colour` in `material.json`), then this patch. If this patch is
applied first nothing breaks — `c0` simply stays absent until the
scalars land — but nothing is gained either.
"""

import argparse
import json
import os
import struct
import sys

import numpy as np

NOT_CARRIED = {
    "wb": "no skeleton/rig data in the visual bundle - a bone index would be invented",
    "wv": "no skeleton/rig data in the visual bundle - a bone weight would be invented",
    "mi": "Cast 'mi' is maximum weight influence (dtzxporter/cast); meaningless without wb/wv",
}

# Cast property types: identifier -> (byte size per element, struct fmt, components).
# Mirrors the public Cast spec (dtzxporter/cast, libraries/python/cast.py,
# CastProperty_t) and model_convert.py's _cast_prop.
_PROP_TYPES = {
    "b": (1, "B", 1), "h": (2, "H", 1), "i": (4, "I", 1), "l": (8, "Q", 1),
    "f": (4, "f", 1), "d": (8, "d", 1), "s": (0, "s", 1),
    "2v": (8, "2f", 2), "3v": (12, "3f", 3), "4v": (16, "4f", 4),
}

CAST_IDS = {"root": 0x746F6F72, "model": 0x6C646F6D, "mesh": 0x6873656D,
            "material": 0x6C74616D, "file": 0x656C6966}


# ---------------------------------------------------------------------------
# Colour decision: material.json row -> c0 value (or why there is none)
# ---------------------------------------------------------------------------
def _valid_base_colour(row):
    """base_colour as [r, g, b] floats 0-1, or None. Strict: 3 numbers,
    each 0-255; anything else is corrupt input, never silently fixed
    into a colour."""
    bc = row.get("base_colour") if isinstance(row, dict) else None
    if not isinstance(bc, (list, tuple)) or len(bc) != 3:
        return None
    if any(isinstance(v, bool) or not isinstance(v, (int, float)) for v in bc):
        return None
    if any(v < 0 or v > 255 for v in bc):
        return None
    return [float(v) / 255.0 for v in bc]


def _has_real_colour_map(row):
    """True when the material has a real colour map. The scalars upgrade
    writes a solid-colour PNG *from* Kd when there is no map (its
    "source" is "scalar Kd (no colour map)"); that PNG IS the base
    colour, not a map that wins over it, so it does not count here."""
    tex = row.get("textures") or {}
    colour = tex.get("colour")
    if colour is None:
        return False
    return colour.get("source") != "scalar Kd (no colour map)"


def decide_colour(mat_row, carry_textured=False):
    """Decide the c0 colour for one material.json row.

    Returns {"present": bool, "rgb01": [r, g, b] | None, "alpha": float,
             "source": str | None, "reason": str}.
    Never invents a colour: without a valid base_colour there is no c0.
    """
    row = mat_row if isinstance(mat_row, dict) else {}
    rgb = _valid_base_colour(row)
    if rgb is None:
        return {"present": False, "rgb01": None, "alpha": 1.0, "source": None,
                "reason": "no base_colour (scalars patch not applied, or no Kd in the MTL)"}
    if _has_real_colour_map(row) and not carry_textured:
        return {"present": False, "rgb01": None, "alpha": 1.0, "source": None,
                "reason": "textured: colour map wins (Kd %s recorded, not used as a tint)"
                          % (row.get("base_colour"),)}
    opacity = row.get("opacity")
    alpha = 1.0
    if isinstance(opacity, (int, float)) and not isinstance(opacity, bool):
        alpha = max(0.0, min(1.0, float(opacity)))
    return {"present": True, "rgb01": rgb, "alpha": alpha,
            "source": "base_colour Kd %s (opacity %.3f)" % (row.get("base_colour"), alpha),
            "reason": "carried from material.json base_colour"}


def colour_layer(nverts, decision):
    """Per-vertex RGBA float32 array (n, 4) for a c0 decision."""
    arr = np.empty((int(nverts), 4), dtype=np.float32)
    if int(nverts):
        arr[:, 0] = decision["rgb01"][0]
        arr[:, 1] = decision["rgb01"][1]
        arr[:, 2] = decision["rgb01"][2]
        arr[:, 3] = decision["alpha"]
    return arr


def cast_c0_report(mat_row, carry_textured=False):
    """The material.json-side record of the c0 decision (written by the
    model_convert patch and by the post-process CLI)."""
    d = decide_colour(mat_row, carry_textured=carry_textured)
    return {"c0": bool(d["present"]),
            "source": d["source"],
            "reason": d["reason"],
            "rgb01": d["rgb01"],
            "alpha": d["alpha"],
            "not_carried": dict(NOT_CARRIED)}


# ---------------------------------------------------------------------------
# Minimal Cast reader/writer (stdlib only apart from numpy-free paths).
# Format: 16-byte header (magic 'cast', version, root count, 0), then
# nodes: <IIQII (id, size, hash, nprops, nkids), props, kids. Property:
# <2sHI (type id, name length, element count), name bytes, payload.
# Type ids are stored as in model_convert._cast_prop: "3v" for v3,
# "b" (+ NUL pad) for a byte. Mirrors the public spec's load/save.
# ---------------------------------------------------------------------------
def _pack_prop(name, type_id, values):
    nb = name.encode("utf-8")
    if type_id == "s":
        payload = values[0].encode("utf-8") + b"\0"
        return struct.pack("<2sHI", b"s", len(nb), 1) + nb + payload
    _size, fmt, ncomp = _PROP_TYPES[type_id]
    flat = list(values)
    reps = len(flat) // ncomp
    return (struct.pack("<2sHI", type_id.encode("ascii"), len(nb), reps)
            + nb + struct.pack("<%s" % (fmt * reps), *flat))


def _read_prop(f):
    raw = f.read(8)
    if len(raw) < 8:
        raise ValueError("truncated cast property header")
    tid_raw, name_len, count = struct.unpack("<2sHI", raw)
    name = f.read(name_len).decode("utf-8")
    tid = tid_raw.decode("ascii").rstrip("\0")
    if tid not in _PROP_TYPES:
        raise ValueError("unknown cast property type %r on %r" % (tid, name))
    size, fmt, ncomp = _PROP_TYPES[tid]
    if tid == "s":
        buf = bytearray()
        while True:
            b = f.read(1)
            if not b or b == b"\0":
                break
            buf += b
        return (name, tid, [buf.decode("utf-8")])
    data = f.read(size * count)
    if len(data) < size * count:
        raise ValueError("truncated cast property %r" % name)
    return (name, tid, list(struct.unpack("<%s" % (fmt * count), data)))


def _read_node(f):
    raw = f.read(24)
    if len(raw) < 24:
        raise ValueError("truncated cast node header")
    nid, _size, nhash, nprops, nkids = struct.unpack("<IIQII", raw)
    props = [_read_prop(f) for _ in range(nprops)]
    kids = [_read_node(f) for _ in range(nkids)]
    return {"id": nid, "hash": nhash, "props": props, "kids": kids}


def read_cast(path):
    """Parse a .cast file into nested node dicts."""
    with open(path, "rb") as f:
        header = struct.unpack("<IIII", f.read(16))
        if header[0] != 0x74736163:
            raise ValueError("not a cast file: %s (bad magic)" % path)
        return {"version": header[1], "roots": [_read_node(f) for _ in range(header[2])]}


def _pack_node(node):
    body = b"".join(_pack_prop(n, t, v) for n, t, v in node["props"])
    body += b"".join(_pack_node(k) for k in node["kids"])
    return (struct.pack("<IIQII", node["id"], 24 + len(body), node["hash"],
                        len(node["props"]), len(node["kids"])) + body)


def write_cast_file(path, cast):
    """Serialise parsed cast dicts back to a .cast file."""
    out = struct.pack("<IIII", 0x74736163, 1, len(cast["roots"]), 0)
    out += b"".join(_pack_node(r) for r in cast["roots"])
    with open(path, "wb") as f:
        f.write(out)
    return len(out)


def _prop(node, name):
    for n, _t, v in node["props"]:
        if n == name:
            return v
    return None


def _mesh_material_name(model_node, mesh_node):
    """Resolve a mesh's material name via its 'm' hash link."""
    m = _prop(mesh_node, "m")
    if not m:
        return None
    for kid in model_node["kids"]:
        if kid["id"] == CAST_IDS["material"] and kid["hash"] == m[0]:
            n = _prop(kid, "n")
            return n[0] if n else None
    return None


def iter_meshes(cast):
    """Yield (model_node, mesh_node) for every mesh in the file."""
    for root in cast["roots"]:
        for model in root["kids"]:
            if model["id"] != CAST_IDS["model"]:
                continue
            for kid in model["kids"]:
                if kid["id"] == CAST_IDS["mesh"]:
                    yield model, kid


# ---------------------------------------------------------------------------
# Post-process: add c0/cl to an existing .cast file
# ---------------------------------------------------------------------------
def add_colour_to_cast(path, materials_by_name, carry_textured=False, dry_run=False):
    """Add c0/cl to the meshes of one .cast file, from material.json rows.

    materials_by_name: {material name: material.json row}.
    Returns a report dict. Idempotent: meshes that already carry c0 are
    left untouched (byte-identical). Never invents a colour.
    """
    cast = read_cast(path)
    report = {"file": path, "meshes": [], "added": 0, "already_present": 0, "skipped": 0}
    changed = False
    for model, mesh in iter_meshes(cast):
        mname = _mesh_material_name(model, mesh)
        n = _prop(mesh, "n")
        mesh_name = n[0] if n else "?"
        vp = _prop(mesh, "vp") or []
        nverts = len(vp) // 3
        entry = {"mesh": mesh_name, "material": mname, "verts": nverts}
        if _prop(mesh, "c0") is not None:
            entry["status"] = "already-present"
            cl = _prop(mesh, "cl")
            entry["reason"] = "c0 already present (cl=%s)" % (cl,)
            report["already_present"] += 1
        else:
            row = materials_by_name.get(mname) if mname else None
            if row is None:
                entry["status"] = "skipped"
                entry["reason"] = "unknown material %r (not in material.json)" % (mname,)
                report["skipped"] += 1
            else:
                d = decide_colour(row, carry_textured=carry_textured)
                if not d["present"]:
                    entry["status"] = "skipped"
                    entry["reason"] = d["reason"]
                    report["skipped"] += 1
                else:
                    rgba = colour_layer(nverts, d)
                    c0_prop = ("c0", "4v", [float(x) for x in rgba.reshape(-1)])
                    cl_prop = ("cl", "b", [1])
                    props = mesh["props"]
                    anchor = next((i for i, (pn, _t, _v) in enumerate(props) if pn == "ul"), None)
                    if anchor is not None:
                        props[anchor + 1:anchor + 1] = [c0_prop, cl_prop]
                    else:
                        anchor = next((i for i, (pn, _t, _v) in enumerate(props) if pn == "f"), None)
                        if anchor is not None:
                            props[anchor:anchor] = [c0_prop, cl_prop]
                        else:
                            props.extend([c0_prop, cl_prop])
                    entry["status"] = "added"
                    entry["reason"] = d["source"]
                    entry["rgb01"] = d["rgb01"]
                    entry["alpha"] = d["alpha"]
                    report["added"] += 1
                    changed = True
        report["meshes"].append(entry)
    if changed and not dry_run:
        write_cast_file(path, cast)
    report["changed"] = changed and not dry_run
    return report


# ---------------------------------------------------------------------------
# Bundle post-process: bw_models/<room>/material.json + *.cast
# ---------------------------------------------------------------------------
def process_bundle(bw_models_dir, carry_textured=False, dry_run=False):
    """Add c0/cl to every .cast under a bw_models dir.

    Reads base_colour from each room's material.json (written by the
    scalars upgrade); rows without base_colour are reported, never
    coloured. Updates each row's "cast_c0" record in material.json and
    writes cast_colour_report.json next to index.json.
    """
    if not os.path.isdir(bw_models_dir):
        raise SystemExit("no such directory: %s" % bw_models_dir)
    report = {"bundle": bw_models_dir, "models": 0, "casts": 0, "meshes": 0,
              "added": 0, "already_present": 0, "skipped": 0,
              "no_base_colour": 0, "per_model": []}
    for room in sorted(os.listdir(bw_models_dir)):
        mdir = os.path.join(bw_models_dir, room)
        mat_path = os.path.join(mdir, "material.json")
        if not os.path.isdir(mdir) or not os.path.isfile(mat_path):
            continue
        with open(mat_path, encoding="utf-8") as f:
            mat = json.load(f)
        rows = mat.get("materials") or []
        by_name = {r.get("name"): r for r in rows}
        report["no_base_colour"] += sum(1 for r in rows if _valid_base_colour(r) is None)
        casts = sorted(fn for fn in os.listdir(mdir) if fn.endswith(".cast"))
        mrep = {"room": room, "casts": [], "materials": len(rows)}
        for fn in casts:
            crep = add_colour_to_cast(os.path.join(mdir, fn), by_name,
                                      carry_textured=carry_textured, dry_run=dry_run)
            mrep["casts"].append(crep)
            report["casts"] += 1
            report["meshes"] += len(crep["meshes"])
            report["added"] += crep["added"]
            report["already_present"] += crep["already_present"]
            report["skipped"] += crep["skipped"]
        if mrep["casts"]:
            report["models"] += 1
        # Record the c0 decision on every material row (same helper the
        # convert-time patch uses, so both paths agree).
        for r in rows:
            r["cast_c0"] = cast_c0_report(r, carry_textured=carry_textured)
        if not dry_run:
            with open(mat_path, "w", encoding="utf-8") as f:
                json.dump(mat, f, indent=1)
        report["per_model"].append(mrep)
    if not dry_run:
        with open(os.path.join(bw_models_dir, "cast_colour_report.json"), "w", encoding="utf-8") as f:
            json.dump(report, f, indent=1)
    return report


def check_cast(path):
    """Print one .cast file's meshes: props and any c0 layer."""
    cast = read_cast(path)
    out = {"file": path, "meshes": []}
    for _model, mesh in iter_meshes(cast):
        n = _prop(mesh, "n")
        c0 = _prop(mesh, "c0")
        entry = {"mesh": n[0] if n else "?",
                 "props": [pn for pn, _t, _v in mesh["props"]],
                 "verts": len(_prop(mesh, "vp") or []) // 3,
                 "colour_layers": (_prop(mesh, "cl") or [0])[0],
                 "c0_first_vertex": list(c0[:4]) if c0 else None}
        out["meshes"].append(entry)
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    pc = sub.add_parser("colour", help="add c0/cl to .cast files under a bw_models dir")
    pc.add_argument("bw_models")
    pc.add_argument("--colour-textured", action="store_true",
                    help="also write c0 for materials that have a colour map (tints the map; off by default)")
    pc.add_argument("--dry-run", action="store_true")
    pc.add_argument("--json", action="store_true")
    pk = sub.add_parser("check", help="dump the colour layers of one .cast file")
    pk.add_argument("cast")
    a = ap.parse_args(argv)
    if a.cmd == "colour":
        rep = process_bundle(a.bw_models, carry_textured=a.colour_textured, dry_run=a.dry_run)
        if a.json:
            print(json.dumps(rep, indent=1))
        else:
            print("cast_colour %s: %d models, %d casts, %d meshes: %d c0 added, %d already present, "
                  "%d skipped, %d materials without base_colour%s"
                  % (a.bw_models, rep["models"], rep["casts"], rep["meshes"], rep["added"],
                     rep["already_present"], rep["skipped"], rep["no_base_colour"],
                     " (dry run)" if a.dry_run else ""))
            for m in rep["per_model"]:
                for c in m["casts"]:
                    for e in c["meshes"]:
                        print("  %-28s %-16s %-15s %s" % (e["mesh"], e["material"], e["status"], e["reason"]))
        return 0 if (rep["added"] or rep["already_present"]) else 1
    rep = check_cast(a.cast)
    print(json.dumps(rep, indent=1))
    return 0 if any(m["c0_first_vertex"] is not None for m in rep["meshes"]) else 1


if __name__ == "__main__":
    sys.exit(main())
