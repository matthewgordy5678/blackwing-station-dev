# Preview contract — what a converted BO3 body bundle must contain

This is the contract `character_body_preview_check.py` validates against.
It is grounded in two things only: what `model_convert.py` writes, and
what the 3D preview actually consumes
(`character_look_confidence.preview_still` →
`model_viewer_core.load_model` / `_load_bw_model` / `_decode_lod`, plus
`model_bundle_check.check_model`). Nothing here is invented, and no real
BO3 body bundle exists yet — real BO3 bodies live on the owner's PC, not
in the public repo. Every example in this file is synthetic.

## Where the bundle lives

```
<bw_models>/                 (the dir model_convert.py wrote, e.g. mods\<mod>\models\)
  index.json                 (bw_model_index v1 — see below)
  textures/
    <name>_col.png / .dds
    <name>_nog.png / .dds
  <folder>/                  (one folder per converted body)
    mesh.json
    material.json
    collision.json           (optional for the preview)
    lod0.bin  lod1.bin  lod2.bin  lod3.bin
    <model>_LOD<n>.cast      (optional)
```

The preview resolves a hero to a folder in this order
(`character_look_confidence.resolve_body_source`):

1. The `hero_body_models.json` registry: `by_idx` (hero idx), then
   `by_bo3_id`, then `by_bo3_body`. Values are folder names under the
   bw_models dir, or absolute paths.
2. A scan of the bw_models dir for a folder whose `mesh.json` **name**
   or **room** equals the hero's `bo3_id`, `bo3_body`, or hero name with
   spaces as underscores (case-insensitive), or whose **folder name
   contains** the hero's `bo3_id`.

So a converted body is findable when its folder is named after the
`bo3_id` (e.g. `model_anakin`), or its `mesh.json` name/room is the
`bo3_id` / `bo3_body`, or a registry entry points at it. The
`bo3_body` name comes from the BO3 sheet
(`character_maker_core.bo3_info`: the `body` field of the
`player_characters.json` row for the hero's `bo3_id`); in
`characters.json` alone every hero's `bo3_body` is empty, so matching
falls back to `bo3_id` + hero name.

## mesh.json (required)

Written by `model_convert.convert_room`. Must parse, be
`{"format": "bw_model", "version": 1}`, and have a non-empty `name`
(`bw_<bundle>_<id>`). Required fields for the preview:

| field | contents |
|---|---|
| `name` | model name, e.g. `bw_body_model_anakin` |
| `room` | the folder / source id, e.g. `model_anakin` |
| `pivot_world_bo7` | `[x, y, z]` pivot (== `placement.origin`) |
| `placement` | `{origin: [x,y,z], angles: [0,0,0], scale: 1.0}` |
| `bounds_model` | `{lo: [x,y,z], hi: [x,y,z], radius: <float>}` |
| `limits` | `{max_surface_verts: 32000, max_surface_tris: 32000}` |
| `lods` | list of LOD rows (below); at least one entry |

Each LOD row: `{"lod": N, "ratio": <float>, "tris": <int>, "verts": <int>,
"surfaces": [...], "buffer": "lod<N>.bin", "views": [...],
"switch_distance": <float>}`. Each surface row:
`{"material": <name>, "verts": <int>, "tris": <int>,
"index_type": "u16" | "u32", "uv_check": {...}}`.

## lod\<N\>.bin (required for LOD0; LODs 1–3 optional)

Little-endian buffers. Per surface, the views appear in this order,
each padded to a 4-byte boundary **before** the view, never after the
last one:

| view | type | bytes per vertex |
|---|---|---|
| `position` | f32x3 | 12 |
| `normal` | f32x3 | 12 |
| `tangent` | f32x4 | 16 |
| `uv0` | f32x2 | 8 |
| `index` | u16 or u32 | 2 or 4 per index |

That is **48 bytes per vertex** for the vertex attributes, plus the
index block. The checker decodes each LOD through its view table and
requires the decoded triangle count to equal the count `mesh.json`
declares, per surface and in total, with all indices in range and
finite positions/UVs. A LOD with no usable view table cannot be decoded
by the Model Viewer at all (`_decode_lod` skips every surface), so an
undecodable **LOD0 is BROKEN**; a missing or undecodable LOD 1–3 is
only a warning and is named (`missing LODs: 1, 2`) — the preview still
works at LOD0.

## material.json (required)

Must parse, be `{"format": "bw_material", "version": 1}`, and have at
least one material. Each material:

```json
{"name": "skin",
 "textures": {"colour": {"png": "textures/skin_col.png", "size": [64, 64],
                         "srgb": true, "alpha": false, "semantic": "0x47 albedo"},
              "nog":    {"png": "textures/skin_nog.png", "size": [64, 64],
                         "srgb": false, "semantic": "0x48 normal/occlusion/gloss"}},
 "notes": [], "extra_slots": {}, "alpha": "opaque",
 "source": {"colour_map": "skin.png", "normal_map": null}}
```

Texture `png` paths are **relative to the bw_models root**
(`textures/...`, not per-model). Every referenced file must exist on
disk — a referenced-but-missing file is BROKEN and the exact path is
named. A material with no `colour` slot at all only warns (it renders
untextured). Extra slots carried by `model_convert_fix`
(emissive / detail / thermal) are checked the same way when they carry
a `png` field. The NOG layout is BO7's 0x48 slot: R gloss, G normal Y,
B occlusion, A normal X.

## collision.json (optional for the preview)

If present it must parse and be `{"format": "bw_collision",
"version": 1, "kind": "aabb_boxes", "box_layout": "x0 y0 z0 x1 y1 z1",
"data": [[x0,y0,z0,x1,y1,z1], ...]}`. If absent, the preview renders
without collision boxes — a missing `collision.json` is only a note,
never BROKEN. (This is a deliberate divergence from
`model_bundle_check`, which treats a missing `collision.json` as bad;
the checker downgrades that one line to a warning, because the preview
itself loads fine without it.)

## index.json (optional for the preview, recommended)

At the bw_models root: `{"format": "bw_model_index", "version": 1,
"models": [{"model", "room", "lods": [[tris, verts], ...],
"surfaces", "materials", "collision_boxes", "uv_problems"}], "totals":
{"models", "tris_per_lod", "bytes", "textures"}}`. When `index.json`
lists a folder, the checker additionally runs
`model_bundle_check.check_model()` on it as a deep check (view offsets,
buffer sizes, UV audit, collision box count vs the index row). When
there is no index row for a folder, the checker runs the bundled
`model_bundle_check.audit_serialized_uv()` directly instead. When
`model_bundle_check` cannot be imported at all, the checker's own
inline checks still run and the report says so.

## .cast files (optional)

`<model>_LOD<n>.cast` per LOD. The preview does not need them; a
missing `.cast` is only a note.

## .obj sources (registry only)

The resolver also accepts a registry value pointing at a plain `.obj`
file. The Model Viewer loads it as a single LOD with no materials
(`model_viewer_core.load_obj`), so a parseable OBJ with at least one
face is READY — with the plain note that it has no LODs, no
`material.json` and no textures until converted with
`model_convert.py`. The bw_models dir scan only sees folders, so an
OBJ can only ever be found through the registry.

## What the preview shows (and does not)

Static mesh only. CAST has no skeleton, so there is no pose and no
animation. LOD0 is the default; higher LODs are switchable in the
viewer when present. Textures come from the `textures/` dir; a bundle
with no `colour` texture renders untextured. Collision boxes show as
wireframes when the viewer is asked (`--boxes`).

## Verdicts

| verdict | meaning |
|---|---|
| READY | the preview can render this body (warnings/notes may still apply) |
| NO BODY SOURCE | no converted BO3 body found — the normal state until a body is converted; nothing is faked |
| BROKEN | a source was found but it cannot preview; the exact missing file / mismatch is named |

A registry entry that exists but is not a model folder is BROKEN
(`not_a_model_folder`) — and it **shadows** any good scan match, because
the resolver tries registry candidates first and stops at the first
existing one. A registry entry pointing at nothing is skipped silently
and the scan match wins.
