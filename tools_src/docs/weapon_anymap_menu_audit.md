# BO7 weapon any-map and menu compatibility audit

Read-only audit of the currently installed Blackwing weapon layer. No game was
launched and no build, install, or asset conversion was run for this audit.

## Findings

### Where the live integration is

- Kronos currently has `blackwing_menu` enabled in `C:/BO7 Kronos/cod25/kronos/mods.json`.
- Editable source is `mods/blackwing_menu/gsc_src/zm_blackwing_weapons.gsc`. It is bundled into `scripts/zm_bwb_makers2.gsc`; the live compiled bundle is `scripts/compiled/zm_bwb_makers2.gscc`. A missing standalone `scripts/zm_blackwing_weapons.gsc` is expected because the GSC bundler combines sources to stay under Kronos's script-slot limit.
- The Lua menu source is `mods/blackwing_menu/lua/blackwing_weapons_post.lua`. It publishes `BLACKWING_WEAPONS.rows`; `blackwing_native_pages_post.lua` adds those rows under **Settings → BLACKWING STATION: ARMORY**.

### Map scope: global ZM hook, conditional weapon availability

- `bw_sw_init()` is an `autoexec`. Its main thread waits for the game-mode bundle, then returns early only when `utility::iszm()` is false. Static review found no `level.script` or named-map gate in this weapon initialization path. Therefore, with `blackwing_menu` loaded, the hook is designed to run on Zombies maps generally.
- The Lua ARMORY list is not filtered by map name. The installed list has **151 selectable entries**. `weapons_map.json`'s larger count of 173 includes records outside those 151 live give entries (including parked pack guns); it should not be described as 173 selectable menu guns.
- A menu row being present does **not** mean its gun is usable on every map. `bw_wp_resolve()` checks each configured BO7 weapon stem through `bw_sw_real()`, which consults the current map's `level.weaponmapdata` / `weaponexists`. If none of a row's candidate stems is known on that map, the give path reports **“no BO7 gun for it on this map.”** Thus the implementation is any-ZM-aware, but map coverage depends on the BO7 stand-in being available there.
- Static-review item for a one-gun runtime check: `bw_sw_real()` can return a concrete `_zm`/`_mp` variant, while `bw_wp_resolve()` returns the configured candidate string after the check. Confirm on a suffix-only map that the give API accepts that configured string; static inspection cannot settle the runtime behavior.

### What “weapon menu” currently means

- The guns appear in the **Blackwing ARMORY settings section** as “Give … (in match)” rows. The row sets a dvar; the GSC gives the selected weapon during the match. This is not an addition to BO7's stock lobby loadout / Gunsmith / native Zombies weapon-select catalog.
- The menu entries primarily rename and group **existing BO7 weapons**. Current Kronos cannot load the project's BO3 xmodels as new BO7 weapons through this layer. BO3 weapon bodies, animations, materials, and weapon definitions are not being imported by this install.
- Mystery Box swapping is separately controlled by `bw_sw_weapons`; initialization sets it to `0` by default. The manual ARMORY give rows are a distinct path.

## Whole-weapon goal: required bundle and current blockers

The owner's target is a real weapon port: the source game's mesh and behavior should be represented end-to-end, then selectable in BO7. A name/label on an existing BO7 weapon is a stand-in and does not satisfy that target.

### Complete bundle contract

An importable weapon package needs to carry or explicitly declare all of these parts:

| Part | Required bundle data |
|---|---|
| Identity and rights | source game/version, original asset IDs, creator/license/credits, files and hashes |
| Meshes | first-person viewmodel and third-person/world model, mesh/material assignment, scale/axis/origin, LODs, collision policy |
| Rig and sockets | source rig/bind pose, hand/weapon mount, muzzle, shell/ejector, magazine and attachment socket transforms |
| Materials and textures | per-material albedo/base color, normal, roughness/metal/occlusion maps, alpha rules and conversion settings |
| Animation | source clip names and rig, target rig/retarget profile, idle/fire/reload/raise/lower/ADS/sprint/switch/inspect clips, event markers |
| Audio and effects | fire, reload, dry-fire, equip and impact sounds; muzzle/projectile/impact FX; target asset aliases |
| Weapon behavior | fire mode, projectiles/pellets, damage/range, RPM/interval, spread/recoil, ammo/clip/reserve, reload style/timings, ADS/sprint timings, alternate fire |
| Target integration | target weapon definition, asset registration/zone, menu/category/icon IDs, Pack-a-Punch/upgrade links, map availability and spawn route |

`data/weapons_map.json` plus the current GSC/Lua generator covers the metadata/label/effect subset. It does not contain or load the BO3 weapon meshes, BO3 animation clips, material assets, or new BO7 weapon definitions.

### Evidence-backed current blockers

- The active generator `tools/bo3_weapons_to_bo7.py` explicitly maps each BO3 weapon to an **existing BO7 weapon stem**. Its docstring says it emits a stand-in and notes that parked gun-pack entries are not ported. `tools/weapon_build.py` validates and stages the JSON, GSC, and Lua; its build path is not an asset compiler.
- The live `blackwing_menu` weapon layer contains script and Lua integration. It does not add weapon xmodels, material files, a GDT/BO7 weapon definition, or a custom weapon zone to Kronos.
- The local Kronos capability audit in `docs/own_map_port_tool.md` records that v1.42's mod-facing asset paths cover GSC, Lua, PNG images, audio, and camos, but expose no model, material, fastfile, or zone loader. The related `docs/map_visuals_research.md` says `setmodel` only uses already-loaded xmodels and that `loadinfiltransient` loads installed BO7 transient zones, not loose mod files.
- A BO3 `.xmodel_export`/GDT/zone can be compiled for BO3 Mod Tools; that does not make it a BO7 asset. No local public BO7 linker/zone builder or supported Kronos custom weapon-asset registration path was found in the active pipeline. Treat custom model loading as **blocked pending a supported BO7 asset-loading mechanism**, not as a conversion step already available.
- Texture-only image overrides do not solve this: the local Kronos audit describes image injection by image name, but does not show a route that registers a new world material or binds a newly imported weapon mesh to its textures.
- BO7 stock audio can be addressed by the supported audio path where hashes/aliases are known; it does not supply missing weapon definitions, animation packages, or models.

### Practical boundary for current work

**Converter-ready now:** normalize/source-manifest input data; inspect/convert mesh and texture files offline; calculate or author weapon stats; map a weapon to a BO7 stand-in; generate Blackwing ARMORY rows and GSC gameplay effects; validate which BO7 stems exist on each target map.

**Not supported by the current public mod path:** load a new BO3 viewmodel/world model into BO7, register its new materials, load/retarget its animation package as a new weapon, or create a new BO7 weapon definition/zone from mod files. These are the critical missing steps for true plug-and-play weapons.

The separate source-neutral `weapon_bundle/1` proposal is a data contract, not an asset converter or loader. It should report these blocked steps explicitly until the engine/Kronos side has a proven import route.

## Wonder weapons, PaP forms, and equipment coverage

This is a catalog coverage check, not a claim that these weapons were runtime-tested.

- `data/weapons_map.json` has **26 entries in group `ww`**, and the live Lua menu exposes them in the **Give Wonder Weapon (ours)** row. Seven are the Ray Gun, Sith Lightning Cannon/Wunderwaffe stand-in, Kyber Disruptor/Mark III stand-in, Force Repulsor/Thundergun stand-in, Mandalorian Scattergun/Blundergat stand-in, Ice Rotary Cannon, and the Grudge Winch. The other 19 are the custom stock-map EE weapons sourced from this project's BO3 menu scripts.
- This is **not a complete catalog of canonical BO3 wonder weapons**. The current `ww` records do not include separate entries for several major BO3 weapon families/variants such as the elemental Der Eisendrache bows, KT-4/Masamune, or Apothicon Servant. The available CSV appears to describe this project’s weapon set, so a full BO3 inventory still needs an authoritative source list before anyone can claim “all BO3 wonder weapons.”
- Every current `ww` entry is a **proxy mapping** to a BO7 stem (`bo7_stem`/`bo7_stems`). The PaP field is a display label. The game upgrades the BO7 stand-in through its own Pack-a-Punch behavior; the package does not define/import a separate BO3 PaP mesh, animation, sound, projectile, weapon definition, or independent stat table.
- The custom GSC effect field adds selected hit-triggered effects (freeze, chain, burn, blast, and others) using BO7 script callbacks and loaded BO7 effect assets. The catalog reports **14 partial effect entries**; several original alt-fire behaviors are explicitly absent or approximated in `weapons_review.md`. This does not recreate each source weapon's projectile simulation or unique VFX/SFX. Current mapped firing, ammo, reload and base damage still come from the chosen BO7 stand-in.
- Equipment has **six catalog records**, but `equip` is not a selectable ARMORY row group. Four map to BO7-native items (frag grenade, cymbal monkey, bouncing betty, and Li'l Arnie); two are marked not possible (Rocket Shield and Ragnarok DG-4). The mapped items use BO7's own equipment implementation, not imported BO3 equipment assets/behavior.

**Catalog verdict:** there is a useful 151-entry Blackwing selectable stand-in menu (including 26 `ww` aliases), plus 20 BO7-native inventory records and 2 unsupported equipment records in the larger catalog. It does not yet meet the owner's request for every BO3 wonder weapon/special variant as an exact asset-and-behavior port.

## Status

| Requirement | Static audit result |
|---|---|
| Blackwing weapon script is integrated into the live menu mod | Yes: bundled GSC source + compiled bundle present |
| Runs on Zombies maps without a hard-coded named-map restriction | Appears so: `utility::iszm()` guard; no named-map gate found |
| Every menu row is available on every Zombies map | Not guaranteed: each BO7 stand-in stem is checked against that map's weapon data |
| Appears in a BO7 weapon menu | Yes in the Blackwing **Settings → ARMORY**; no in the stock loadout/Gunsmith catalog |
| Full BO3 weapon model/material/animation/definition is loaded into BO7 | No: current install uses BO7 stand-ins and script effects |
| In-game verification of all maps | Not done; requires one-match checks on the target maps |

## Recommended next verification

In a private Zombies match with `blackwing_menu` enabled, select one ordinary
rifle from **Settings → BLACKWING STATION: ARMORY** on two different maps. Check
that the menu row is present, the give succeeds, and the weapon label appears.
Then try a map-specific candidate and confirm a clean “not available on this
map” result rather than a failed grant. This is the smallest check that
separates global menu/script loading from per-map BO7 weapon availability.
