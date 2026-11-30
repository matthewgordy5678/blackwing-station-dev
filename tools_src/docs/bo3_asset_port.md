# BO3 asset port: findings (11-29)

Tool: `tools\bo3_asset_port.py` (API `port_asset(name)`) + window `tools\bo3_asset_port.pyw`. Data: `data\bo3_asset_port\`.

## Kronos image override (read from XINPUT9_1_0.dll v1.42)
- Every PNG in `kronos\Assets\Images` (and `mods\*\images`, sub-folders as `set\name`) becomes a 64-byte GfxImage.
  Its hash is XHash(file name without `.png`): FNV-1a 64 from `0x47F5817A5EF961BA`, lower case, `\` to `/`,
  bit 63 cleared (`0x1800CB3D0`). This is the game's own image hash: `c_zmb_reveal_cloudy_tile` hashes to
  `78d690db79305c6d`, which is in GrayWolf's `fnv1a_v2_ximages.wni`.
- A detour on `exe+0x3A516E0` (the asset lookup next to DB_FindXAssetHeader, `0x1800C24B0`) answers lookups of
  type 14 (image) with the Kronos image of the same hash, and type 0x40 with Kronos scripts. Camos (type 113) get their
  image slots overwritten (`Assets\Camos`).
- Images have **no `hash_<hex>` form** (Audio has one, `0x1800C29BB`). Only images whose NAME we know can be replaced.
- GrayWolf exports of 6 hero bodies (robe brown, scarab hood, farm overalls heavy white, dlc3 light armor helmet,
  usa amber proto, usa white proto) and about 2,300 props: **0 named colour maps (semantic 0x47)**. The named images
  are thermal maps (0x05), layer masks `*_m0_v2/_m1_v2/_m2_v2` (0x61/0x71/0x81), snow reveal (0x42), weapon camo masks
  (`_pri/_sec/_dmg`) and the shared zombie tile `c_zmb_reveal_cloudy_tile` (0x72/0x82 on every zombie-type body).
  `body_c_sat_usa_pl_white_proto` has no named image at all.
- Unknown until the in-game test: whether world materials resolve their images through that lookup (cross-zone
  references are stored as hashes, so it is possible) or by direct pointer (then nothing happens).

## Texture test (staged, not installed)
`py -3.12 tools\bo3_asset_port.py texture-test stage|install|uninstall|status [--set prop|skin|all]`.
Files: `data\bo3_asset_port\texture_test\files\*.png`, plan in `plan.json`. Install = copy to `kronos\Assets\Images`
(bw_backup first). Uninstall deletes only byte-identical copies.

## Even with a PASS
1. Kronos must accept `hash_<16 hex>.png` for images (owner / Kronos dev ask), or we must learn the names.
2. BF2 2017 textures are laid out for BF2 UVs. They must be re-baked onto the BO7 body's UVs (Blender: both meshes
   exist, the BO7 Cast exports and the BF2 .glb/.fbx), one colour map per BO7 material slot.

## Path C pack
`D:\zm_bo7_bo3_pack\<map>\models\*.glb` (metres, Y up, PNG embedded; opens in Blender 5.2) + `manifest.json`.
Missing sources are stock BO3 `p7_*` models with no GrayWolf export yet (`prop_match.py bo3stock` can add them).
