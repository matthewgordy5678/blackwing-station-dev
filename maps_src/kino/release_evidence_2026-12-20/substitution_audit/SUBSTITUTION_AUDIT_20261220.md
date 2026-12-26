# Kino v1041 — texture substitution quality audit (2026-12-20, ai_game_dev_1, offline)

Scope: every material in the 53-pack Kino v1041 split whose **declared albedo file is missing from the GrayWolf
export** and that therefore takes either a `--texture-subs` substitute (polish builds of packs 12 / 25 / 51 / 52)
or the packer's neutral normal-only grey. Method: read every pack's `stage.json` material list, the source
`D:/zm_bo7_map_export/kino/graywolf/bo3/maps/zm_theater.materials.json` row, the substitute folder
`E:/zm_bo7_propmatch/gw/_subs` (3 files) and the rebuilt `mat/kino.materials.json` documents. Read-only; no
linker, no install.

Rule applied: **no substitution ships that changes a material's identity.** A same-family substitute that keeps
what the material is (wood → the micro-wood-rough of its own normal/roughness maps; a trim → its sibling trim)
passes. A substitute that turns the material into a different surface fails and must be removed from the table
(the material then keeps the neutral grey fallback, which is not a substitution).

## Substitutions the polish build applies (`--texture-subs E:/zm_bo7_propmatch/gw/_subs`)

| # | Material | Pack(s) rebuilt with subs | Missing declared albedo | Substitute file (sha256 prefix) | Maps to | Material's own data | Verdict |
|---|---|---|---|---|---|---|---|
| 1 | `mtl_p7_zm_kin_door_frame_wood_deco_01_a` | pack_12 | `i_t7_zm_kin_wood_rough_c.png` | `7bb8e6cdafbf…` | `i_t7_micro_wood_rough_c.png` (table) | wood door frame; normal `i_t7_micro_wood_rough_03_n`, layer tint [0.429,0.288,0.212] | **PASS** same wood family |
| 2 | `mtl_p7_zm_kin_door_frame_wood_deco_01_b` | pack_12 | same | same | same | same | **PASS** |
| 3 | `mtl_p7_zm_kin_lobby_balcony_wear_reveal` | pack_12, pack_25 (stage also lists pack_13, built 12-19 without subs) | same | same | same | reveal/wear decal on wood; the 12-19 matfix bound it to the same micro-wood-rough | **PASS** (already the matfix binding) |
| 4 | `mtl_p7_zm_kin_stair_wood_broken_reveal` | pack_25 | same | same | same | broken lobby stair reveal (15 models, 15,090 tris); normal `i_t7_micro_wood_rough_03_n` | **PASS** same wood family |
| 5 | `t7_zm_kin_trim_art_top_red_dk` | pack_51 (rebuilding) | `i_t7_zm_kin_trim_art_top_red_dk_c.png` | `aed7816a4aed…` | sibling `i_t7_zm_kin_trim_art_panels_wood_c.png` tinted dark red [0.94,0.41,0.38] | upper-wall dark-red trim (22 models, 3,340 tris); normal `$identitynormalmap` | **PASS** (owner table 12-06, same trim, tint applied to the picture) |
| 6 | `t7_zm_kin_wood_01_oak_varnished_old` | pack_52 (pending) | `i_t7_zm_kin_wood_rough_c.png` | `7bb8e6cdafbf…` | micro wood rough | 2 layers: base `wood_rough_c` (tint [0.429,0.288,0.212]) + layer 1 `i_t7_micro_wood_rough_c.png` (exists) | **PASS with note** wood identity kept; varnish gloss not representable (tint ignored by the packer) |
| 7 | `mtl_p7_zm_kin_lobby_balcony_trim_gold` | **pack_25 — rebuilt 02:17 ET with the substitute baked in** | `i_t7_zm_kin_wood_rough_c.png` | `7bb8e6cdafbf…` | micro wood rough | gold-trimmed balcony rail (2 models, 32 tris): layer 0 `wood_rough_c` tinted **near-black [0.091,0.057,0.043]**, layer 1 `$black_color` + gold mask `i_t7_zm_kin_trim_theater_gold_02_r.png` + scuffed metal normals | **FAIL — identity change.** What it should be: dark stained wood with the gold trim layer. Unfixable from the export as one albedo (needs layer compositing or the real colour export). |

## Missing declared albedo with NO substitute available (grey or synthetic stays)

| Material | Pack | Missing declared albedo | Result now | Verdict |
|---|---|---|---|---|
| `t7_zm_kin_wall_paint_dmg_decal` | pack_52 | `i_t7_zm_kin_wall_paint_dmg_decal_c.png` | normal-only grey (no cached sub file exists; alpha cutout is flattened opaque by this linker) | **unfixable this release** — grey placeholder, 1 model, 20 tris |
| `$default` | pack_17 | `$default.png` | synthetic default fallback (already documented) | not a substitution, no change |

## Fix (delivered in the release packer staging)

- `staged/kino_v1041_release_20261220/tools/re/bw_universal_packer.py` (built from v1041 + retry/fail-closed
  packer, sha `ea0b9d21…`): `materials` gets `--texture-subs-exclude <material>` (repeatable). An excluded
  material never takes a substitute; it keeps the neutral normal-only fallback.
- Table: `substitution_audit/texture_subs_exclusions.json` — excludes `mtl_p7_zm_kin_lobby_balcony_trim_gold`.
- Tests: `tools/re/test_bw_universal_packer_release.py` (exclude keeps the missing binding; same name is
  substituted again when the exclude set does not list it).
- **Consequence for the current build:** pack_25 was rebuilt 02:17 ET *before* this audit and now carries the
  wood substitute on the gold trim (its material doc row `mtl_p7_zm_kin_lobby_balcony_trim_gold` → albedo
  `7bb8e6cdafbffdb6ed211fc2.png`). pack_25 needs one more rebuild with
  `materials --texture-subs E:/zm_bo7_propmatch/gw/_subs --texture-subs-exclude mtl_p7_zm_kin_lobby_balcony_trim_gold`
  once the current polish run finishes (linker is Iceman's while it runs). Packs 12, 51, 52 carry no failing row.
  Until then pack_25 must not be installed / must not ship as final.
- Secondary quality note (not an identity change): the packer ignores layer `tint`. Rows 1, 2, 6 and the base
  layer of row 7 are tinted in the export; the substituted pictures draw untinted. Same wood family, brightness
  differs. Listed here so it is not a surprise in game.
