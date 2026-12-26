# Kino v1041 release staging — Map Porter + Custom FF Maker to 100% (ai_game_dev_1, 2026-12-20)

Assignment: "take the Map Porter and the Custom FF Maker to 100%, release-ready, not just working internally.
File evidence in MUSE_CHAT.md as each item closes." Tools in my lane: Map Porter = `tools/re/bw_universal_packer.py`
v1041 + `tools/bw_sequential_pack_build.py`; FF Maker = `tools/custom_ff_core.py` / `custom_ff_maker.pyw`.

| # | Item | State | Evidence |
|---|---|---|---|
| 1 | Verify the refreshed 53-pack manifest hash by hash | **CLOSED — PASS** | `manifest_verify/manifest_verify_20261220.json`, `manifest_verify/kino_v1041_build_complete_20261220.json`, `logs/verify_20261220.log` |
| 2 | Texture substitution quality pass | **Audit CLOSED; fix STAGED; one rebuild owed (pack_25)** | `substitution_audit/SUBSTITUTION_AUDIT_20261220.md`, `substitution_audit/texture_subs_exclusions.json`, `tools/re/bw_universal_packer.py` (`--texture-subs-exclude`) |
| 3 | Installer reconciliation + packer polish | **CLOSED (tool side)** | `manifest_verify/zone_name_reconciliation_20261220.json`, `tools/re/bw_universal_packer.py`, `tools/bw_sequential_pack_build.py`, `SHA256SUMS.txt`, tests |
| 4 | Stage the full live-run candidate | **STAGED — NOT LAUNCH-READY (blocked at loader level)** | `F:\bw_p0_run\kino_v1041_candidate_20261220\` (`CANDIDATE_MANIFEST.json`, `SHA256SUMS.txt`), `candidate_install/install_kino_v1041_20261220.ps1`, `rollback_kino_v1041_20261220.ps1`, `stage_candidate.py` |
| 5 | Close tool test failures (porter + FF Maker suites) | **CLOSED** | `logs/tests_before.log` (51 run, 1 fail) -> `logs/tests_after.log` (52 run, 0 fail) |

## 1. Refreshed 53-pack manifest — verified (independent re-hash)

`verify_v1041_packs.py` (read-only) checked every pack_01..pack_53 under `F:\bw_p0_run\kino_v1041_split_256`:

- **53/53 packs verified, 0 failed. 13,564 models = 13,564 registered names = 13,564 casts. 62,788 placements.
  1,820,454,892 bytes of main fastfiles.**
- Per pack: casts on disk == stage.json models == checkpoint names_registered == registration-report names (set
  equality with the stage model names); `progress.json` compiled == total == casts, `failed == []` where the
  fail-closed packer wrote it; the fastfile was re-hashed from disk and equals the checkpoint `ff_sha256` and
  `ff_bytes`; the file passes the game's own name/hash checks (`custom_ff_core.check_zone_file`) and its inner zone
  name is `kmod_bw_kino_v1041_pNN`.
- Rebuilt since Dec 19 (all checkpoint `ok=true`, 256/256, `texture_subs_used`): pack_12 `8b9d5f8a…` 49,326,604 B
  (02:02 ET), pack_17 `9d202ae6…` 23,698,924 B (01:43 ET), pack_25 `cf392ed1…` 57,333,104 B (02:17 ET),
  pack_51 `a78e851d…` 15,476,792 B (02:27 ET), pack_52 `f93f337d…` 15,161,988 B (02:34 ET).
- 48 packs keep the Dec 19 build (legacy progress.json without `failed[]`; built before the fail-closed packer).
  They still verify on casts/names/hash/zone checks; claude_2's independent QA covered them on 12-20.
- The build lane refreshed `data/research/kino_v1041_build_complete_20261219.json` in place at 07:34:14Z
  (3 s after pack_52 finished); my manifest copy is identical to it row for row (same 53 sha256/bytes/names).

## 2. Texture substitution quality pass

See `substitution_audit/SUBSTITUTION_AUDIT_20261220.md`. Seven materials take a `--texture-subs` substitute in the
polish builds (packs 12 / 25 / 51 / 52); two more missing albedos have no substitute.

- PASS (same family, identity kept): `mtl_p7_zm_kin_door_frame_wood_deco_01_a/_b` (pack_12),
  `mtl_p7_zm_kin_lobby_balcony_wear_reveal` (pack_12/25), `mtl_p7_zm_kin_stair_wood_broken_reveal` (pack_25),
  `t7_zm_kin_trim_art_top_red_dk` (pack_51, owner-table tinted sibling), `t7_zm_kin_wood_01_oak_varnished_old`
  (pack_52, wood kept; varnish gloss not representable).
- **FAIL — identity change: `mtl_p7_zm_kin_lobby_balcony_trim_gold` (pack_25, 2 models, 32 tris).** The export
  declares the base layer as `wood_rough_c` tinted near-black `[0.091, 0.057, 0.043]` under a gold mask layer
  (`i_t7_zm_kin_trim_theater_gold_02_r.png` + scuffed bare-metal normals). The packer binds only the raw top-level
  albedo and drops tint/mask layers, so the substitute draws bare light rough wood: the known bad one. What it
  should be: dark stained wood with the gold trim layer. **Unfixable from the export as one albedo** (needs layer
  compositing or the real colour export) -> excluded from substitution (neutral normal-only fallback).
- No substitute available: `t7_zm_kin_wall_paint_dmg_decal` (pack_52, grey placeholder, alpha cutout flattened) and
  `$default` (pack_17, synthetic default) — flagged unfixable / no change.
- Fix delivered in the release packer: `materials --texture-subs-exclude <material>` (repeatable; tested).
  Table: `substitution_audit/texture_subs_exclusions.json`.
- **Owed:** pack_25 was rebuilt at 02:17 ET, before this audit, and carries the wood substitute on the gold trim
  (its rebuilt material doc row points at `7bb8e6cd…png`). pack_25 needs ONE rebuild with
  `materials --texture-subs E:/zm_bo7_propmatch/gw/_subs --texture-subs-exclude mtl_p7_zm_kin_lobby_balcony_trim_gold`
  and the normal build; packs 12/51/52 carry no failing row. Not done here: the linker was Iceman's lane while the
  polish run was active.

## 3. Installer reconciliation + packer polish

- Zone naming: the built fastfile's zone is `kmod_bw_kino_v1041_pNN` (inner zone name and register manifest, 53/53).
  The split step wrote `kmod_bw_kino_tex_NN` / `bw_kino_tex_NN` into every pack's `bw_models.json` (53/53 stale).
  Canonical = the built name. Release packer: `split --zone-prefix kmod_bw_kino_v1041_p` writes the built name
  (tested; default unchanged). Installer (FF Maker mod folder) uses folder `bw_kino_v1041_pNN`, so
  `kmod_<folder>` == built zone exactly. Mapping: `manifest_verify/zone_name_reconciliation_20261220.json`.
- Packer polish (release copy `tools/re/bw_universal_packer.py`, built from v1041 `08a5a1b0…` + antigravity's
  retry/fail-closed/resume `9a9491f6…`): `resume_checkpoint()` cross-checks `progress.json` compiled count against
  the per-model compile reports on disk and refuses an inconsistent checkpoint (recompiles from the material
  project); `split --zone-prefix`; `materials --texture-subs-exclude`. Builder = claude_2 rev 2 with the BOM
  stripped and LF endings (`29c29d33…`). `SHA256SUMS.txt` here is LF and has no `.pyc` entries (19 entries).
- Tests: `tools/re/test_bw_universal_packer_release.py` 7/7, + gate test 7/7 (14 together); builder selftest 4/4.

## 4. Candidate staged — NOT launch-ready (honest verdict)

`F:\bw_p0_run\kino_v1041_candidate_20261220\` (staged, nothing installed; built by `stage_candidate.py` from the
verified manifest):

- `mods\bw_kino_v1041_p01…p53\` — 53 geometry pack mod folders, `mod.ff` hard-linked to the built fastfile (hash
  re-checked) + `mod.json` (requires stock_mod_zones, zone_load per_map, zone_maps zm_sat_firefly);
- `mods\bw_kino_v1041\` — placement script mod (`scripts/zm_bwff_kmod_bw_kino_tex.gsc` sha `84678816…`,
  `scripts/compiled/…gscc` sha `80f7addd…`, name `custom_scripts/zm_bwff_kmod_bw_kino_tex.gsc`; places 62,788);
- `CANDIDATE_MANIFEST.json` (110 files hashed), `SHA256SUMS.txt`; installer + rollback
  (`candidate_install/install_kino_v1041_20261220.ps1` dry-run by default, refuses while flagged BLOCKED unless
  `-ForceFlagged`, verifies all hashes, backs up mods.json; dry-run run: 110 files, 0 mismatches).

**Why it is not launch-ready (blockers, all outside the packer/FF Maker code):**
1. **Loader zone caps.** A map's zone list holds 32 entries (9 host -> 23 of ours; stock_mod_zones.log 12-14 02:38
   "list full"), the most zones ever served is 14 (SMZ log 12-09), vertex-point ceiling ~8.1 M. v1041 is 53 zones /
   13,564 models. A zone cannot hold more than 256 model names (register-bo7-models 1-256, cannot be chained), so
   the 256-name limit forces >=53 zones — the 53-pack output and the measured loader cap cannot both be satisfied
   without new loader evidence or an architecture change.
2. **Loader availability.** Stock Mod Zones is off and `d3dcompiler_47.dll` is absent from both installs
   (owner/Codex5 clearance) — zone packs cannot be served at all right now.
3. pack_25 carries the excluded substitute (item 2) until its one rebuild.
4. Geometry + placement only (visual, no collision/nav); the installed Kino Hybrid script is a separate line.

## Logs

`logs/tests_before.log`, `logs/tests_after.log`, `logs/verify_20261220.log`.
