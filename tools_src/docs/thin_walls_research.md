# Thin walls: research and plan (11-30)

Problem (handoff issue 4): imported corridors narrower than about 130 units close up, and rooms behind them become unreachable (12 on Mustafar / Paradox, about 60 on Totenreich). This note covers why that happens, what the probes and the BO7 scripts say about thinner collision, and a ranked plan with the exact changes for the owner of `map_import.py`, `bo3_room_to_bo7_geo.py` and `map_maker_core.py`.

This was research only. No tool, pack or game was touched or launched.

Sources:
- the probe stores in `kronos\geo_port_probe_<short>\` (firefly, mantis, scarab) and in the shared `kronos\geo_port_probe\` (ruby, hornet, locust);
- the BO7 GSC dump `E:\zm_bo7_voices\gsc_dec` (its strings are encrypted, so it gives structure, not names);
- the Forge and Phantom mods, for which builtins are proven to link.

## 1. Why corridors close today

1. **There are only a few player-solid classes, and they are fat.** These are the firm push blocks (moved under 75; a firm stop is about 50-75 and the control push about 380):

   | host | firm player-solid classes (x y z) | thinnest wall they make |
   |---|---|---|
   | Ashes (firefly) | task_col 69x86x197, 69x123x204, 70x151x173; perk_machine_choice_clip 70x116x147 | 69 (y-walls), 86 (x-walls, unturned) |
   | Paradox (mantis) | task_col 78x78x198 only (63 on one push; the same class gave 82 and 83 on others) | 78 |
   | Astra Malorum (ruby) | perk_machine_choice_clip 98x68x624; doorbuy_basement_1_dest_1_clip 57x61x116; task_col 81x81x198 (57 on one push, 278 on the other) | 57 |
   | Kowakujo (hornet) | task_col 56x67x134 | 56 |
   | Totenreich (locust) | rr_3_clip 129x182x222 | 129 (182 for unturned x-walls) |
   | Rex Infernus (scarab) | none firm (the push control was only 189) | - |

2. **The tiler centres a tile on the wall box's thin axis.** In `tile_box`, an axis with `n == 1` gets offset 0. `map_import.thicken()` grows a wall to at most 3 cells (96) away from the floor, but only over cells that are not floor.
   - On Mustafar / Paradox, **513 of 1106 wall boxes are still 32 thick and 593 are 64 thick.** Every one of them has floor close behind it, or `thicken` stopped.
   - A 78 tile on a 32 box sticks 23 into each side, so a 64-wide (2-cell) corridor keeps 18 units, less than the ~30 a player needs.
   - With the 129 class it is 48 per side, which explains the "about 130" in the handoff.
   - The "forced" fallback (the smallest class, centred, any protrusion) is worse still.

3. **Height rules keep some thinner classes out.** For a wall, the z overhang allowance is 64. So tall but thin player-solid classes never fit and fall to "forced":
   - Totenreich robot_head_antenna_clip 186x98x1618 (pushed 80: 31 units into a 128-deep box, nearly firm);
   - Astra perk_machine_choice_clip 98x68x624;
   - Kowakujo doorbuy_powered_door_1 258x66x970.

   They are invisible, so their height does not matter in game.

4. **Stale q rows in the shared store.** The hornet and locust files carry q rows from other maps of the same session:
   - hornet: q0 (Ashes task_col), q4 (Totenreich rr_3_clip) and q6 (Astra perk clip);
   - locust: q0 and q6.

   `read_catalog` counts every q row toward the global `no_turn` decision. It should only count q rows whose name and size match one of this map's own p rows.

## 2. Thin brush classes per host (the full list is in Appendix A)

The table lists classes under 40 on one horizontal axis that could be wall material. It leaves out mantle and mount helpers, ladders, flat IGC and platform slabs, and tiny props.

| host | thin classes (x y z) | push result |
|---|---|---|
| Ashes | **tactical_cover_col 7x62x52** (O), **riotshield_col 9x34x55** (O), tactical_ladder_col 6x22x170 (O); prefab walls pf..._auto 19x89x146, 23x87x143, 32x85x134, 33x135x151, 36x134x166; janus_to_farm_ts_db 925x32x831 | never pushed. The probe skips brushes thinner than 16 (`phs < 8`) and brushes whose middle is not the origin (O) |
| Paradox | **tactical_cover_col 7x62x52** (O), **riotshield_col 9x34x55** (O), tactical_ladder_col 6x22x170 (O); bf_house_clp / doorbuy_house_*_p / _f / doorbuy_garage_* 28-39 x 52-59 x 105-107 (both orientations exist); inside_clip 27x28x135; sapling_tree_clip 33x36x749 | 6 of the house / door clips pushed: **all let the player through** (341-369) |
| Astra | doorbuy_door_* slabs 14-33 thick (orrery_to_telescope 14x124, basement_to_yard 23x130, hall_to_yard 23x130, landing_to_hall 24x130, landing_to_planetarium 33x218, planetarium_to_yard 130x23, ...); doorbuy_*_clip 22-38 thick; step3_lockdown_collision 40x141x120 | planetarium_to_yard 130x23: through (352). 4 `_clip`s: through (209-260); one 38x64: partial (112). **step3_lockdown_collision 40x141x120: 83 = mostly blocked** (19 units in) |
| Kowakujo | doorbuy_door_2 13x290x144, doorbuy_door_7 16x141x127, clip_clearing_1 249x12x211, clip_clearing_4 17x195x211, clip_clearing_2 174x35x211, doorbuy_powered_door_2 33x129x98, doorbuy_powered_door_3 151x36x112, doorbuy_door_4/8/9/10/16 27-38 thick, n_shutt_1-3 17x70x69, (no name) 64x28x99 | n_shutt 1-3: through (189-217). 64x28x99: through. The clip_clearing_* and door slabs were never pushed |
| Totenreich | **db_downtown_mead 10x114x154 AND 114x10x154** (both orientations), db_power_village_ext 202x10x770, db_village_church 14x114x126/130 and 130x8x130, village_crypt_door 14x134x98, rr_3_clip_l/_r 10x55x162, wwq_path_1_clip 10x82x2898, db_start_to_lighthouse 18x165x1122, db_downtown_to_lighthouse 26x137x1122, db_lighthouse_back 137x33x134 / 138x38x134, db_power_bridge_foundry_side 35x166x170, db_power_bridge_village_side 38x192x170, lab_uranium_cell_door_clip 58x15x102, **db_shipyard_to_fishery 149x36x1046** | db_shipyard_to_fishery: 96 = partial (about 47 units into a 60-deep projection). The other db_* were never pushed: the 10-14 thick ones fail the `phs < 8` filter, and the y-long ones fail the name filter (`_db` does not match the `db_` prefix) |
| Rex Infernus | sbm_nathanhouse_blockers 11x1092x407 / 11x1041x410 / 1155x16x407, doorbuy_door_1 186x10x246 / 15x230x434, doorbuy_door_8 226x18x434 / 18x226x434, doorbuy_door_sw_temple_underground_exit 230x14x436, cals_srm_ent 29x230x146, doorbuy_door_nyxara_sideroom_1 226x30x434, doorbuy_door_18 115x38x106, doorbuy_safehouse_bedroom_2 39x135x132 | doorbuy_door_8 226x18: 133 (weak control, unclear). Poor host anyway (Directed mode crash) |

What this shows:
- Purchasable-door clips (`doorbuy_*_clip`, `bf_house_clp`, `n_shutt_*`) are consistently **not** player-solid when cloned.
- The dedicated blocker brushes (`db_*`, `clip_clearing_*`, `*_blockers`) and BO7's equipment collision brushes are the untested hope.
- Partial results (83, 96) say the push test needs to go **across the thin axis**. Today it pushes along the spot's yaw, so `hf` is a projection that mixes both axes.

## 3. Rotation (roll 90 / yaw 90): what the probes say

| host | class | 0 deg moved | yaw 90 moved | verdict |
|---|---|---|---|---|
| Ashes (run 6, 5 classes) | task_col 70x151x173, 69x123x204, 69x86x197, perk clip 70x116x147, task_col 83x108x122 | 51-53 (98) | 257-327 | **lost** |
| Ashes (v0.9) | task_col 83x108x122 | 100 | 331 | lost |
| Paradox | interactable_clip 83x76x113 | 83 | 242 | lost |
| Astra | perk_machine_choice_clip 98x68x624 | 64 | 262 | lost |
| Kowakujo | doorbuy_powered_door_1 258x66x970 | 79 | 103 | kept (partly) |
| Totenreich | rr_3_clip 129x182x222 | 65 | 70 | kept |
| Rex Infernus | script_brushmodel_pillar_clip 109x109x493 | 75 | 108 | kept? (weak control; square, so a turn changes nothing) |

- **Yaw 90: 3 of 6 classes keep their player collision; every one that keeps it is big** (at least 129 one way, or 258 long).
  - If the collision simply stayed unturned, the small classes would still stop a push aimed at their middle. They don't, so in the probe's sequence the collision is **displaced or dropped**, not just left unturned.
  - That sequence is: spawn at a holding spot 2000 up, set angles, clone, then move with `.origin` (`gpp_align`), then `solid()`.
  - Big brushes still catch the player after a displacement of a few tens of units; small ones don't. This fits "rotated, then moved after the clone".
- **Roll 90:** only traces were measured (`roll90_blocks_turned_band`).
  - Paradox (139x226x34 slab): 1, so the trace collision turns with roll.
  - Ashes (55x44x100), Totenreich, Astra, Kowakujo and Rex Infernus: 0 or inconclusive.
  - Players and traces are independent in BO7 (run 5), so **roll is unproven for players**.
- **BO7 itself rotates cloned brush collision all the time** (section 4). Every such use follows one pattern: `spawn(origin)` at the FINAL spot, `dontinterpolate()`, `.angles = ...`, `clonebrushmodeltoscriptmodel(src)`, then `linkto()`. There is **no** `.origin` write after the clone and **no** `solid()`.
  - Our probe and loader both move the entity after the clone. That is the untested difference.
  - The handoff's Tantive note ("a fresh clone ... spawn, clone, origin, solid ... blocked") points the same way.
- Doors in `scripts\mp\door.gsc` and `doorbuy.gsc` turn brush entities with `rotateto` / `rotateyaw` and stay solid. So a **mover** rotation after the clone is a second way to turn a tile that has not been tested yet.

Conclusion for question 2: **turning a fat class so its thin side faces the corridor is not available today.**
- The square classes (Paradox task_col 78x78, Astra task_col 81x81) gain nothing from a turn anyway.
- Rolling a flat player-clip slab into a wall (Paradox 139x227x34 / inside_clip 196x176x28, Rex m_pltfm_plyclip 246x266x31-37) would give 28-37 thick walls. That needs the probe tests B2/B3 first.

## 4. Thin collision that BO7 itself spawns at any yaw (the GSC dump)

All 10 `clonebrushmodeltoscriptmodel` calls in the dump:

| script | source brush | how it is spawned |
|---|---|---|
| `mp\common\equipment\tactical_cover.gsc` 1311-1328 `tac_cover_spawn_collision` | `level.taccovercollision` = the map brush **tactical_cover_col** | spawn at cover.origin, dontinterpolate, angles = cover.angles (any yaw: the player places it), clone, linkto(cover), setentityowner, disconnectpaths, createnavlink x2; then `cover validatecollision(collision, level.taccovercollision)` |
| `mp\common\supers\super_riotshield.gsc` 386-405 | **riotshield_col** | the same pattern |
| `mp\dmz\gametypes\dmz_samsites.gsc` 281 | samsite collision | the same, plus `createnavobstaclebybounds(boundsorigin, (150,120,200), angles)` |
| `mp\ammorestock.gsc` 584 / 635 / 713 | a brush targeted by the restock loc | spawn, angles = loc.angles + (0, 90.9, 0), clone |
| `mp\common\killstreaks\airdrop.gsc` 5167 | the mantle prefab brush | spawn at the crate, angles = crate angles, clone, linkto |
| `mp\gametypes\exfil.gsc` 420 | heli collision | angles **(-90, 0, 0)** (pitched), clone, linkto(vehicle) |
| `mp\common\equipment\disguise.gsc` 27, hashed dawg `script_61b40095fd0502f0.gsc` 2362 | conceal / trophy prefabs | the same pattern |

- **tactical_cover_col (7x62x52) and riotshield_col (9x34x55) exist on Ashes and Paradox.**
  - They are the stock MP equipment prefab, sitting next to the mantle / ladder helper brushes at about (-8640, 9312) on Ashes and (42499, -22201) on Paradox.
  - They are not in the Astra, Kowakujo, Totenreich or Rex Infernus censuses.
- They are made to block players at any yaw (deployable cover and riot shield), and they are 7 and 9 thick.
- They are short (52 / 55), so a wall needs 2-3 stacked; the player mantles or jumps a single one. One 62-long column, 3 high, gives 156 of wall for 3 entities.
- Their bounds middle is **not** the origin: the origin is at the base, with the middle at +24 / +26 in z. That is why the probe and catalog skipped them (flag O).
- Nav cutting for thin walls: BO7 uses **`createnavobstaclebybounds(origin, halfsize, angles)`** for thin shapes, for example (4, 192, 80) on a penthouse wall, (5, 86, 10) on an elevator and (10, 125, 10) on a garage door. It is a nav id, not an entity, and is freed with `destroynavobstacle(id)`.
  - Both builtins are proven to link: Forge `modtools_zm_anvil.gsc` 187-190 uses them.
  - `rotateto` and `rotateyaw` are proven too (Forge / Phantom).
  - `dontinterpolate` and `validatecollision` are NOT in Forge / Phantom, so the builtin audit would flag them. Leave them out, or prove them in a throwaway script first.

## 5. Thin models with collision (question 3)

- Hidden props lose their collision. hidden_ok is 0 on every host, which is why the loader's `m:` class (setmodel + hide) blocks nothing.
- Visible props are mostly walk-through. Push results for props (yaw 0 / yaw 90 moved; a firm stop for a prop is under 140):
  - **Paradox `fence_wood_planks_01_64`: 78 / 16, BLOCKS at both yaws.** It is a visible wooden plank fence, 64 long, and its collision turns with the model (the normal behaviour for xmodel collision).
  - **Totenreich `door_wooden_panel_02_glass_clean_mp_hero_locust`: 80 / 211.** It blocks at 0. At 90 it most likely swings out of the push line, because the origin is at the hinge.
  - Everything else is walk-through (350-372): chain-link fence, wood slats, wood doors, crates, barrels, rock walls, iron / driveway gates, pillars, signs.
- The GSC dump has the pattern but no readable names (the strings are encrypted). `content_manager.gsc spawn_script_model` does spawn, angles, setmodel, then `disconnectpaths()` if `cutnavmesh`. `zombie_mimic_prop_spawn.gsc` does prop `solid()` and `createnavobstaclebyent(model)`. So **model collision is per xmodel**, and the probe is the only way to find which models have it.
- The probe only pushes props that first stopped a trace, and traces do not predict player collision. The fence, panel and wall props with 0 trace hits were never pushed:
  - Totenreich: ee_fence_wood_plank_02_128_s1_f1 / f2, barrier_security_gate;
  - Ashes: ee_wall_precast_concrete_02, ee_wall_wooden_destructible_01, building_wall_bottom_damage_01;
  - Rex Infernus: me_structural_wall_stone_a_07/08/09_simple.

## 6. Ranked plan

### Rank 1: tool-only fixes, no new probe (do first; they help every host)

**1a. Flush placement instead of centring** (`bo3_room_to_bo7_geo.py`, `tile_box`).
- When a wall box carries `"floor_side"` (see 1c), put a single-row tile with its floor-side face flush with the box's floor-side face, so all of the extra thickness goes to the back.
- This fixes every walkway whose back is void or solid (catwalks, fences where the floor ends: likely most of the 12 Mustafar rooms).

```python
# new kwarg: tile_box(..., floor_side=None)   floor_side = (box axis 0|1, +1 if the floor is on the + side else -1)
# after `cnt, waste, e, perm, (pp, py, pr), s, T, n = best`, in the axes_pos loop:
for i in range(3):
    inset, _ov = allow[i]
    if n[i] == 1:
        off = 0.0
        if floor_side and i == floor_side[0] and T[i] > D[i]:
            # the floor is on side floor_side[1] (+1 / -1) of this axis: inner face flush, extra goes behind
            off = -floor_side[1] * (T[i] - D[i]) / 2.0
        axes_pos.append([off])
        continue
```
- `allowances()` must then allow the back overhang.
  - For `purpose in ("wall","block")` with a `floor_side`, the thin axis becomes `[max(GAP, half[thin]-2.0), 9999.0]` on the back and `8.0` on the floor side.
  - Simplest form: keep the check symmetric but compare `T[i] - D[i]` against `2 * back_free`, where `back_free` = the free cells behind × 32 (from 1c).
- `check_box()` (the independent check) needs the same offset, or it reports the protrusion.

**1b. Tall invisible tiles** (`allowances` / `tile_box`).
- For wall, door and block purposes, allow any z overhang **upward**: treat `T[2] > D[2] + 2*ov` as fine on axis 2, with `n[2] = 1` and the local z offset `+(T[2] - D[2]) / 2`, so the tile's bottom sits on the box's bottom.
- The loader already lifts the lowest row so its bottom is at most 8 under the ground.
- This unlocks Totenreich robot_head_antenna_clip (98 thick in y instead of rr_3_clip's 182 for x-walls), Astra perk_machine_choice_clip (68 in y) and Kowakujo doorbuy_powered_door_1 (66 in y).
- Keep it off for `platform`.

**1c. Thicken by the host's real tile thickness, and record the floor side** (`map_import.py`, `thicken()` and the wall loop around line 1162).

```python
def thicken(r, cells, want=3):
    ...  # unchanged growth, but remember the direction that grew
    return (i0, j0, i1, j1), side          # side = (axis, +1 if floor is on the + side else -1) or None

# caller: want = ceil(thinnest catalog thickness for this wall direction / C) + 0, at least 3
# (Paradox 78 -> 3, Ashes 86 -> 3, Totenreich 129 -> 5, 98 after 1b -> 4); store it:
proj["walls"].append({..., "floor_side": side, "back_free": cells_grown * C})
```
- The catalog is known at import time through `M.read_catalog(probe_path(host))`, or pass the thickness in as `--wall-cells`.
- Also fix the `"purpose"` rule. A box grown to 96 becomes `"block"` today (`min(hx,hy) <= C`), which changes its allowances. Keep `"wall"` when the box came from `thicken`.

**1d. Per-class turn flag and a cleaner push criterion** (`read_catalog`).
- Use only q rows whose `name|size` equals one of the same file's own brush p rows, and set `no_turn` per class, not globally.
- Accept a push as firm when `moved < 75`, or when `moved < 49 + 0.25 * 2 * hf` and `moved < 90`. That adds robot_head_antenna_clip (80, hf 64). It keeps out db_shipyard_to_fishery (96, hf 30) and Paradox interactable_clip (83, hf 53).

Expected effect: the corridors with free space behind both walls reopen. Thin partitions with floor on both sides (the 513 boxes still 32 thick on Mustafar) stay closed unless a thin class exists. That is Rank 2.

### Rank 2: probe v1.0, about 3 minutes per host, then thin tiles

Run on Paradox and Ashes first (the stock equipment brushes), then Totenreich and Kowakujo (db_* / clip_clearing_*).

New tests (new store keys `r<N>`, so the old p and q rows keep their meaning):
- **B1. Equipment brushes at any yaw, BO7's own pattern.** For tactical_cover_col and riotshield_col, at yaw 0, 90 and 37:
  - `t = spawn("script_model", final_origin); t.angles = (0, yaw, 0); t clonebrushmodeltoscriptmodel(src);` with no origin write afterwards, and run once without and once with `solid()`;
  - `final_origin` = the planned centre minus `Rz(yaw)·mid`, where mid = (0, 0, 24) / (1, 0, 26) from the census b rows;
  - push **across the thin axis**: the push direction is the tile's own thin axis after the turn (for 7x62 that is `anglestoforward((0, yaw, 0))`), so the player meets the 62-wide face head on;
  - then a **3-high stack** (z + 52, + 104) with a jump push (`setvelocity(fw*260 + (0,0,300))`) to check mantling.
  - Row: `r<N> = "anyyaw|name|size|yaw|stack|solid|moved|blocked|hf"`.
- **B2. The same pattern for a known fat blocker** (Paradox task_col 78x78x198 at yaw 37; Ashes task_col 69x86x197 at yaw 90). This tells whether "move after clone" was what killed the turned clones.
- **B3. Mover rotation:** clone at yaw 0 at the final spot, `solid()`, then `t rotateyaw(90, 0.05); wait 0.2;`, then push. Also roll 90 of the flat player-clip slab (Paradox 139x227x34) through `rotateto((0, 0, 90), 0.05)`.
- **B4. Thin host brushes:**
  - drop the `phs[0] < 8 || phs[1] < 8` filter (use `< 3`);
  - widen the name filter to `db_`, `door`, `clearing`, `blocker`, `clip`, `col`;
  - push perpendicular to the thinner axis;
  - test thin (min half < 20) candidates first, 30 per run.
  - Totenreich db_downtown_mead 10x114 + 114x10 (both orientations, no turning needed), db_power_village_ext 202x10, village_crypt_door, db_lighthouse_back, db_power_bridge_*; Kowakujo clip_clearing_1/2/4, doorbuy_door_2/7; Astra step3_lockdown_collision 40x141 (re-push across).
- **B5. Props regardless of trace hits:** every Forge prop whose name has fence / wall / panel / gate / barrier / door, at yaw 0 and 90, pushed at its middle. Measure its real bounds with traces (the m rows only hold the placeholder 64x64x96). Paradox fence_wood_planks_01_64 gets measured for its length and height.

Thin tiles only for **narrow** walls (the entity budget: a 3-high tactical_cover_col column costs 3 entities per 62 of wall against 1 per 78-86 for task_col, about 3.8 times more):
- `map_import.py` marks a wall `"thin": True` when the corridor in front of it is narrower than `2 * T_fat + 40`, or when `back_free < T_fat`. The corridor width is the run of floor cells along the normal until the next blocked cell.
- The tiler uses the any-yaw catalog entries only for `thin` walls.

### Rank 3: visible solid fence props (Paradox now; other hosts after B5)

`fence_wood_planks_01_64` blocks at both yaws, needs no hide, and doubles as the visible wall. It suits fences where a floor ends (walkways, cliffs). It needs a loader class without `hide()` (below). Cost: about 1 entity per 64 of fence. Height unknown until B5 measures it.

### Rank 4 (fallback without any thin collision): design around it

- Fence-only edges where the floor ends can drop collision on short catwalk stretches (under 256) and rely on the unstick / teleport rule to catch a player who walks off.
- For partitions between two floors, keep the fat tile and let the importer merge the two narrow corridors into one zone. The player loses the partition, not the room.
- Report both in the Checks tab.

## 7. Exact loader changes (`bo3_room_to_bo7_geo.py` LOADER template) for Rank 2 and Rank 3

Row format stays `cls|dx|dy|dz|pitch|yaw|roll|scale|flag`. Two new class prefixes, beside today's plain brush class and `m:`:
- `c:<XxYxZ>` = **pose clone**. dx/dy/dz is the entity **origin** (the tool has already subtracted `Rz(yaw)·mid`), and the tile is never moved after the clone.
- `v:<model>` = **visible solid prop**. It is `setmodel` with no `hide()`.

1. Where the row is parsed (next to `gp_@KEY@_isprop`), set `gp_@KEY@_ispose` / `gp_@KEY@_isvis` from `getsubstr(f[0], 0, 2) == "c:"` / `"v:"`. For `c:` rows, look up the source as `level.gp_@KEY@_cls[getsubstr(f[0], 2)]`. The census already keys zero-angle brushes by size, and tactical_cover_col has zero angles. The round-robin list `rrl` takes the same stripped key.
2. Ground snap: unchanged. For `c:` rows `grel` must use the stored origin height, not the middle: skip the `ghalf - 8` lift when `ispose == 1`, because the origin is already at the base.
3. The spawn block (replacing the part from `level.gp_@KEY@_m = spawn(...)` to `solid()` for these two kinds only):

```c
if (level.gp_@KEY@_ispose == 1)
{
    // BO7's own pattern (tactical_cover.gsc tac_cover_spawn_collision): final spot, angles, clone, never moved
    level.gp_@KEY@_m = spawn("script_model", level.gp_@KEY@_w);
    if (!isdefined(level.gp_@KEY@_m))
    {
        return;
    }
    level.gp_@KEY@_m.angles = level.gp_@KEY@_ang;
    level.gp_@KEY@_m clonebrushmodeltoscriptmodel(level.gp_@KEY@_src_b);
    if (getdvar(@"geo_@KEY@_posesolid", "@POSESOLID@") == "1")   // B1 decides: 1 if the solid() row blocked
    {
        level.gp_@KEY@_m solid();
    }
}
else if (level.gp_@KEY@_isvis == 1)
{
    level.gp_@KEY@_m = spawn("script_model", level.gp_@KEY@_w);
    if (!isdefined(level.gp_@KEY@_m))
    {
        return;
    }
    level.gp_@KEY@_m.angles = level.gp_@KEY@_ang;
    level.gp_@KEY@_m setmodel(getsubstr(level.gp_@KEY@_f[int("0")], 2));
    level.gp_@KEY@_m solid();
}
else
{
    // today's path, unchanged (brush clone + getboundsmidpoint move, or m: hidden prop)
}
```

   No `disconnectpaths()` for `c:` and `v:` rows. Carving a 7-thick entity is unreliable, and 3 stacked entities would carve three times. Use one nav obstacle per wall run instead (4).
   Keep the `gp_skey` / `slive` bookkeeping for `c:` rows, so the per-source clone cap logic still sees them.
4. Nav obstacles per thin wall run (new section `@NAVOBS@`, rows `o|room|cx|cy|cz|hx|hy|hz|yaw`, emitted by the tool for every `thin` wall box):

```c
// on room load, after its tiles:
level.gp_@KEY@_nid = createnavobstaclebybounds(level.gp_@KEY@_base + (float(level.gp_@KEY@_o[2]), float(level.gp_@KEY@_o[3]), float(level.gp_@KEY@_o[4])),
                                               (float(level.gp_@KEY@_o[5]), float(level.gp_@KEY@_o[6]), float(level.gp_@KEY@_o[7])),
                                               (float("0"), float(level.gp_@KEY@_o[8]) + level.gp_@KEY@_ry, float("0")));
level.gp_@KEY@_navs[level.gp_@KEY@_ri][level.gp_@KEY@_navs[level.gp_@KEY@_ri].size] = level.gp_@KEY@_nid;
// on room unload / evict:
foreach (level.gp_@KEY@_nv in level.gp_@KEY@_navs[level.gp_@KEY@_ri]) { destroynavobstacle(level.gp_@KEY@_nv); }
level.gp_@KEY@_navs[level.gp_@KEY@_ri] = [];
```

   (Write the `foreach` as the template's usual indexed `for` loop over `level.` fields.) The half sizes are the wall box's half sizes plus 8 on the thin axis. Bought doors: destroy the door's obstacle together with its slab tiles.
5. `@CLSCHECK@`: list `c:` keys as required classes too, so the census log reports a missing tactical_cover_col.
6. Builtin audit: every builtin used is proven (`spawn`, `clonebrushmodeltoscriptmodel`, `setmodel`, `solid`, `createnavobstaclebybounds`, `destroynavobstacle`). Do NOT add `dontinterpolate()` or `validatecollision()` unless a throwaway script links them first.

Tool side for 7 (`bo3_room_to_bo7_geo.py`):
- `read_catalog` reads the new `r<N>` rows. Each any-yaw class that blocked becomes an entry `{"key": "c:7x62x52", "full": [7, 62, 52], "mid": [0, 0, 24], "any_yaw": True, "stack": 52, "solid": 0|1}`. It reads the mid from the census b row of that name, and returns these entries in a separate list (`catalog_thin`) so the fat catalog is unchanged.
- In `tile_box`, for `thin` walls with `catalog_thin`, tile along the wall's long axis at the wall's own yaw: per column `ceil(h / 52)` rows, columns every `62 - 4` units. The tile yaw is `wall_yaw + (90 if full[1] > full[0] else 0)`, so the 62 side runs along the wall. Each row is written as `c:` with origin = `centre - rot_z(mid, yaw)`.
- The `harvest_pack` / import pack emitters pass `@POSESOLID@` from the probe row.
- `check_box` / tile cache: `c:` tiles have yaw at any angle, which `tile_obb` already handles.

`map_maker_core.py`: the Checks tab shows "thin walls: N boxes, M pose tiles, K nav obstacles", plus a warning when the host has no `catalog_thin` (Astra, Kowakujo, Totenreich and Rex until B4 finds db_* blockers).

## 8. Order of work

1. Rank 1a-1d (tools only). Rebuild Mustafar `_m_lf` and Totenreich imports and read the unreachable-room count in the live checks. Expect most of the 12 Mustafar rooms and many Totenreich ones to reopen.
2. Probe v1.0 (B1-B5): 4 hosts × about 3 minutes, launched by whoever runs tests.
3. If B1 blocks: loader `c:` and nav obstacles (section 7), only for `thin` walls. If B2 or B3 block: re-allow turned fat tiles (`no_turn` off for the classes that passed), which also cuts tile counts.
4. If B5 finds more solid fence or wall props: the `v:` class on fences where a floor ends.

---

## Appendix A. Every script_brushmodel class per host (probe census)

One row per distinct (targetname, size), sorted by the thinner horizontal axis. `x y z` = full bounds at the brush's own angles; `n` = brushes sharing it.
Flags: **T** = under 40 on one horizontal axis; **F** = flat (z under 40); **R** = non-zero angles; **O** = bounds middle not at the origin (today's catalog parser skips R and O).
`push` = probe p row: moved / blocked flag / half depth along the push (a firm stop is about 50-75; the control push is about 380); `yaw90` = the q row of the same class.

### zm_sat_firefly (Ashes of the Damned): 114 brushes, 109 classes

Source: `kronos\geo_port_probe_firefly`

| class | x | y | z | n | flags | push |
|---|---:|---:|---:|---:|---|---|
| mount64 | 66 | 2 | 2 | 1 | T F O |  |
| mount32 | 34 | 2 | 2 | 1 | T F O |  |
| mount128 | 130 | 2 | 2 | 1 | T F O |  |
| mount256 | 258 | 2 | 2 | 1 | T F O |  |
| mountCorner128 | 2 | 2 | 130 | 1 | T O |  |
| tactical_ladder_col | 6 | 22 | 170 | 1 | T O |  |
| tactical_cover_col | 7 | 62 | 52 | 1 | T O |  |
| riotshield_col | 9 | 34 | 55 | 1 | T O |  |
| mantle128 | 130 | 10 | 2 | 1 | T F |  |
| mantle32 | 34 | 10 | 2 | 1 | T F |  |
| mantle256 | 258 | 10 | 2 | 1 | T F |  |
| mantle64 | 66 | 10 | 2 | 1 | T F |  |
| ladderWood192 | 34 | 10 | 194 | 1 | T O |  |
| ladderMetal192 | 34 | 10 | 194 | 1 | T O |  |
| ladderWood264 | 34 | 10 | 266 | 1 | T O |  |
| ladderMetal264 | 34 | 10 | 266 | 1 | T O |  |
| (no name) | 15 | 37 | 10 | 3 | T F |  |
| ww_backface_patch | 16 | 16 | 22 | 1 | T F |  |
| pf7b27e09d54cbf71_auto9054765288876405435 | 19 | 89 | 146 | 1 | T |  |
| (no name) | 21 | 20 | 12 | 1 | T F |  |
| (no name) | 20 | 22 | 12 | 1 | T F |  |
| (no name) | 21 | 22 | 12 | 1 | T F |  |
| (no name) | 22 | 27 | 20 | 1 | T F |  |
| (no name) | 29 | 23 | 59 | 2 | T |  |
| pf7b27e09d54cbf71_auto9440044739553719762 | 32 | 23 | 117 | 1 | T |  |
| pf7b27e09d54cbf71_auto14247052507120585184 | 23 | 87 | 143 | 1 | T |  |
| pf7b27e09d54cbf71_auto5718914891423754710 | 24 | 30 | 121 | 1 | T |  |
| (no name) | 26 | 25 | 12 | 2 | T F |  |
| (no name) | 31 | 31 | 20 | 1 | T F |  |
| (no name) | 31 | 32 | 57 | 1 | T |  |
| pf7b27e09d54cbf71_auto15606030979714359240 | 32 | 85 | 134 | 1 | T |  |
| janus_to_farm_ts_db | 925 | 32 | 831 | 1 | T |  |
| pf7b27e09d54cbf71_auto13974859327285104943 | 33 | 135 | 151 | 1 | T |  |
| ww_use_clip_patch | 36 | 36 | 26 | 1 | T F |  |
| pf7b27e09d54cbf71_auto8602934067825332790 | 36 | 134 | 166 | 1 | T |  |
| (no name) | 46 | 39 | 159 | 1 | T |  |
| (no name) | 40 | 40 | 41 | 1 |  |  |
| care_package_small_col | 72 | 40 | 41 | 1 | O |  |
| (no name) | 41 | 41 | 54 | 1 |  |  |
| (no name) | 42 | 42 | 20 | 2 | F |  |
| pf7b27e09d54cbf71_auto2261951029101703032 | 44 | 84 | 145 | 1 |  |  |
| wwq_storage_clip | 56 | 45 | 100 | 1 |  | 360/0/28 |
| pf7b27e09d54cbf71_auto1061653901608125167 | 45 | 55 | 161 | 1 |  |  |
| pf7b27e09d54cbf71_auto9520772400400152788 | 46 | 54 | 161 | 1 |  |  |
| (no name) | 142 | 49 | 245 | 1 |  | 329/0/71 |
| care_package_col | 50 | 50 | 57 | 1 | O |  |
| care_package_large_col | 62 | 50 | 81 | 1 | O |  |
| player_conceal | 50 | 50 | 90 | 1 | O |  |
| sunken_brothel_db | 499 | 52 | 240 | 1 |  |  |
| rh_col_rock | 90 | 53 | 69 | 1 |  |  |
| pf7b27e09d54cbf71_auto3443928760985752487 | 495 | 55 | 153 | 1 |  |  |
| (no name) | 59 | 58 | 82 | 1 |  |  |
| (no name) | 60 | 60 | 26 | 1 | F |  |
| task_col | 115 | 65 | 165 | 1 |  |  |
| task_col | 69 | 86 | 197 | 1 |  | 53/1/35 |
| task_col | 69 | 123 | 204 | 1 |  | 51/1/35 |
| perk_machine_choice_clip | 70 | 116 | 147 | 1 |  | 52/1/36 |
| rh_col_coffin | 77 | 70 | 155 | 1 |  |  |
| task_col | 70 | 151 | 173 | 1 |  | 51/1/36 |
| task_col | 128 | 80 | 133 | 1 |  | 270/0/64 |
| task_col | 91 | 80 | 181 | 1 |  |  |
| farm_to_janus_ts_db | 80 | 1127 | 723 | 1 |  |  |
| eb_c | 97 | 81 | 87 | 1 |  | 297/0/49 |
| task_col | 83 | 108 | 122 | 1 |  | 100/1/42; yaw90 331/0 |
| task_col | 83 | 103 | 148 | 1 |  |  |
| (no name) | 86 | 86 | 4 | 1 | F |  |
| task_col | 99 | 88 | 162 | 1 |  |  |
| stairsHalfFlight128 | 130 | 98 | 74 | 1 | O |  |
| task_col | 105 | 109 | 158 | 1 |  |  |
| task_col | 112 | 110 | 152 | 1 |  |  |
| survival_magicbox_zone_launchpad | 141 | 122 | 114 | 1 |  |  |
| launchpad_underground_db | 153 | 123 | 154 | 1 |  |  |
| stairsFullFlight128 | 130 | 194 | 138 | 1 | O |  |
| sunken_sheriff_db | 179 | 495 | 211 | 1 |  |  |
| 115_to_launchpad_ts_db | 657 | 211 | 568 | 1 |  | 350/0/331 |
| lakefront_to_janus_ts_db | 276 | 215 | 691 | 1 |  | 307/0/140 |
| launchpad_to_115_ts_db | 265 | 222 | 711 | 1 |  | 293/0/134 |
| grom_lab_db | 269 | 348 | 134 | 1 |  |  |
| farm_garage_db | 344 | 290 | 120 | 1 |  | 360/0/175 |
| smoke_grenade_sight_clip_256 | 290 | 290 | 514 | 1 |  |  |
| launchpad_stairs_db | 350 | 319 | 226 | 1 |  |  |
| gunship_shadow_brush | 1118 | 322 | 274 | 1 | O |  |
| lt_c | 330 | 416 | 186 | 1 |  |  |
| wwq_clip | 358 | 360 | 166 | 1 |  |  |
| ant_clip_2 | 380 | 528 | 315 | 1 |  | 356/0/196 |
| hermes_vehicle_script_brushmodel | 474 | 403 | 253 | 1 |  |  |
| pf7b27e09d54cbf71_auto1578573696880918799 | 412 | 428 | 370 | 1 |  |  |
| janus_warehouse_db | 422 | 533 | 223 | 1 |  |  |
| janus_to_lakefront_ts_db | 443 | 523 | 764 | 1 |  | 301/0/227 |
| ant_clip_1 | 444 | 504 | 315 | 1 |  | 360/0/227 |
| sunken_shops_db | 572 | 930 | 207 | 1 |  |  |
| hermes_script_brushmodel | 659 | 615 | 432 | 1 |  | 111/0/336 |
| exit115_foodmart_db | 623 | 656 | 128 | 1 |  |  |
| farm_house_db | 661 | 735 | 389 | 1 |  |  |
| farm_barn_db | 673 | 1433 | 516 | 1 |  |  |
| exit115_diner_db | 1050 | 767 | 112 | 1 |  |  |
| sunken_bridge_db | 785 | 2116 | 649 | 1 |  |  |
| (no name) | 1081 | 876 | 332 | 1 |  |  |
| cabin_db | 983 | 985 | 263 | 1 |  |  |
| launchpad_db | 1901 | 1448 | 875 | 1 |  |  |
| (no name) | 1997 | 1543 | 875 | 1 |  |  |
| (no name) | 2674 | 2337 | 903 | 1 |  |  |
| sunken_to_lakefront_ts_db | 6794 | 3478 | 1691 | 1 |  |  |
| (no name) | 10670 | 4786 | 1994 | 1 |  |  |
| sunken_to_farm_ts_db | 8718 | 4824 | 1307 | 1 |  |  |
| sunken_to_115_ts_db | 12329 | 5007 | 1009 | 1 |  |  |
| sunken_to_launchpad_ts_db | 7924 | 5458 | 2284 | 1 |  |  |
| (no name) | 24730 | 9865 | 1705 | 1 |  |  |
| heli_height_mesh | 44546 | 20738 | 3074 | 1 |  |  |

### zm_sat_mantis (Paradox Junction): 169 brushes, 150 classes

Source: `kronos\geo_port_probe_mantis`

| class | x | y | z | n | flags | push |
|---|---:|---:|---:|---:|---|---|
| mount32 | 34 | 2 | 2 | 1 | T F O |  |
| mount64 | 66 | 2 | 2 | 1 | T F O |  |
| mount256 | 258 | 2 | 2 | 1 | T F O |  |
| mount128 | 130 | 2 | 2 | 1 | T F O |  |
| mountCorner128 | 2 | 2 | 130 | 1 | T O |  |
| tactical_ladder_col | 6 | 22 | 170 | 1 | T O |  |
| tactical_cover_col | 7 | 62 | 52 | 1 | T O |  |
| riotshield_col | 9 | 34 | 55 | 1 | T O |  |
| (no name) | 9 | 11 | 99 | 1 | T |  |
| (no name) | 9 | 11 | 102 | 1 | T |  |
| mantle32 | 34 | 10 | 2 | 1 | T F |  |
| mantle128 | 130 | 10 | 2 | 1 | T F |  |
| mantle256 | 258 | 10 | 2 | 1 | T F |  |
| mantle64 | 66 | 10 | 2 | 1 | T F |  |
| (no name) | 13 | 10 | 102 | 1 | T |  |
| ladderWood192 | 34 | 10 | 194 | 1 | T O |  |
| ladderMetal192 | 34 | 10 | 194 | 1 | T O |  |
| ladderMetal264 | 34 | 10 | 266 | 1 | T O |  |
| ladderWood264 | 34 | 10 | 266 | 1 | T O |  |
| (no name) | 27 | 26 | 87 | 1 | T |  |
| inside_clip | 27 | 28 | 135 | 1 | T |  |
| (no name) | 27 | 28 | 135 | 1 | T |  |
| (no name) | 28 | 34 | 12 | 1 | T F |  |
| doorbuy_house_1_p | 53 | 28 | 105 | 1 | T | 369/0/24 |
| doorbuy_house_1_p | 29 | 53 | 105 | 1 | T |  |
| doorbuy_house_1_p | 53 | 29 | 105 | 2 | T |  |
| (no name) | 31 | 30 | 96 | 2 | T |  |
| bf_house_clp | 57 | 30 | 107 | 1 | T | 348/0/26 |
| doorbuy_house_1_f | 57 | 30 | 107 | 1 | T |  |
| bf_house_clp | 32 | 58 | 107 | 1 | T |  |
| bf_house_clp | 58 | 32 | 107 | 1 | T | 343/0/27 |
| doorbuy_garage_1_f | 58 | 32 | 107 | 1 | T |  |
| doorbuy_house_1_f | 32 | 58 | 107 | 1 | T |  |
| bf_house_clp | 59 | 33 | 107 | 2 | T | 366/0/28; 345/0/28 |
| doorbuy_house_1_f | 59 | 33 | 107 | 2 | T | 341/0/28 |
| sapling_tree_clip | 33 | 36 | 749 | 1 | T |  |
| doorbuy_house_2_p | 34 | 52 | 106 | 1 | T |  |
| doorbuy_garage_1_p | 59 | 34 | 107 | 1 | T | 342/0/28 |
| (no name) | 38 | 35 | 10 | 1 | T F |  |
| doorbuy_house_2_p | 35 | 52 | 106 | 1 | T |  |
| doorbuy_house_2_p | 36 | 53 | 106 | 1 | T |  |
| doorbuy_house_2_p | 36 | 54 | 106 | 1 | T |  |
| bf_house_clp | 37 | 56 | 107 | 1 | T |  |
| doorbuy_house_2_f | 37 | 56 | 107 | 1 | T |  |
| doorbuy_house_2_f | 38 | 57 | 107 | 2 | T |  |
| bf_house_clp | 38 | 57 | 107 | 2 | T |  |
| bf_house_clp | 39 | 57 | 107 | 1 | T |  |
| doorbuy_house_2_f | 39 | 57 | 107 | 1 | T |  |
| (no name) | 39 | 43 | 133 | 1 | T |  |
| care_package_small_col | 72 | 40 | 41 | 1 | O |  |
| doorbuy_house_2_p_1_dest_1_clip | 45 | 42 | 133 | 1 |  |  |
| alchemy_clip | 54 | 44 | 177 | 1 |  |  |
| doorbuy_house_2_p_2_dest_1_clip | 57 | 45 | 126 | 1 |  |  |
| future_toy_box_clip | 48 | 46 | 45 | 1 |  |  |
| bf_house_clp | 96 | 47 | 75 | 1 |  |  |
| interactable_clip | 22572 | 49 | 102 | 1 |  |  |
| care_package_col | 50 | 50 | 57 | 1 | O |  |
| care_package_large_col | 62 | 50 | 81 | 1 | O |  |
| player_conceal | 50 | 50 | 90 | 1 | O |  |
| toy_box_clip | 51 | 51 | 50 | 1 |  |  |
| doorbuy_garage_2_p_1_dest_1_clip | 52 | 66 | 142 | 1 |  | 296/0/41 |
| doorbuy_house_1_p | 99 | 54 | 253 | 1 |  |  |
| doorbuy_house_2_p_3_dest_1_clip | 61 | 57 | 156 | 1 |  |  |
| doorbuy_truck_1_f | 60 | 95 | 125 | 2 |  |  |
| doorbuy_truck_1_p | 60 | 95 | 125 | 2 |  |  |
| rh_col_coffin | 62 | 75 | 126 | 1 |  |  |
| doorbuy_house_1_f | 108 | 65 | 138 | 1 |  |  |
| interactable_clip | 74 | 69 | 8 | 1 | F |  |
| interactable_clip | 74 | 69 | 42 | 1 |  |  |
| doorbuy_garage_1_p | 136 | 69 | 130 | 1 |  |  |
| doorbuy_garage_1_f | 136 | 69 | 130 | 1 |  |  |
| bf_house_clp | 131 | 71 | 131 | 1 |  |  |
| task_col | 79 | 71 | 198 | 1 |  | 247/0/49 |
| (no name) | 73 | 75 | 100 | 1 |  |  |
| doorbuy_truck_1_p | 119 | 74 | 123 | 1 |  |  |
| doorbuy_truck_1_f | 119 | 74 | 123 | 1 |  |  |
| task_col | 77 | 75 | 198 | 1 |  |  |
| interactable_clip | 83 | 76 | 113 | 1 |  | 83/1/53; yaw90 242/0 |
| task_col | 77 | 77 | 139 | 1 |  | 239/0/52 |
| task_col | 77 | 77 | 198 | 1 |  |  |
| doorbuy_house_2_p | 78 | 123 | 131 | 1 |  |  |
| task_col | 78 | 78 | 198 | 4 |  | 82/1/52; 83/1/52; 63/1/52 |
| interactable_clip | 80 | 78 | 2362 | 1 |  |  |
| task_col | 79 | 79 | 143 | 1 |  |  |
| (no name) | 80 | 80 | 32 | 1 | F |  |
| task_col | 81 | 81 | 198 | 4 |  |  |
| bf_house_clp | 82 | 126 | 131 | 1 |  |  |
| doorbuy_house_2_f | 82 | 126 | 131 | 1 |  |  |
| (no name) | 88 | 94 | 165 | 1 |  |  |
| (no name) | 89 | 151 | 160 | 2 |  |  |
| swing_clip_past | 102 | 95 | 777 | 1 |  |  |
| (no name) | 97 | 164 | 140 | 1 |  |  |
| stairsHalfFlight128 | 130 | 98 | 74 | 1 | O |  |
| (no name) | 98 | 165 | 140 | 1 |  |  |
| swing_clip_future | 119 | 102 | 777 | 1 |  |  |
| (no name) | 103 | 141 | 160 | 2 |  |  |
| perk_machine_choice_clip | 104 | 104 | 122 | 1 |  |  |
| interactable_clip | 105 | 104 | 159 | 1 |  |  |
| (no name) | 105 | 171 | 129 | 2 |  |  |
| (no name) | 107 | 172 | 129 | 2 |  |  |
| doorbuy_backyard_1_f | 192 | 115 | 578 | 1 |  | 317/0/95 |
| doorbuy_backyard_1_p | 193 | 115 | 578 | 1 |  |  |
| growth_tree_clip | 119 | 142 | 749 | 1 |  | 79/1/90 |
| doorbuy_backyard_1_p | 203 | 120 | 578 | 1 |  |  |
| doorbuy_backyard_3_f | 121 | 169 | 578 | 1 |  |  |
| doorbuy_backyard_1_f | 203 | 121 | 578 | 1 |  | 298/0/100 |
| doorbuy_backyard_3_p | 122 | 172 | 578 | 1 |  |  |
| interactable_clip | 123 | 159 | 90 | 1 |  |  |
| interactable_clip | 132 | 128 | 996 | 1 |  |  |
| stairsFullFlight128 | 130 | 194 | 138 | 1 | O |  |
| (no name) | 139 | 227 | 29 | 1 | F |  |
| (no name) | 139 | 227 | 34 | 1 | F |  |
| (no name) | 139 | 226 | 45 | 1 |  |  |
| doorbuy_house_2_p | 143 | 154 | 147 | 1 |  |  |
| bf_house_clp | 148 | 154 | 125 | 1 |  |  |
| doorbuy_backyard_3_f | 149 | 212 | 395 | 1 |  |  |
| doorbuy_backyard_3_p | 149 | 212 | 395 | 1 |  |  |
| doorbuy_house_2_f | 153 | 156 | 208 | 1 |  |  |
| clip_garage_door | 165 | 164 | 153 | 1 |  |  |
| (no name) | 174 | 189 | 71 | 1 |  |  |
| inside_clip | 196 | 176 | 28 | 1 | F |  |
| (no name) | 209 | 213 | 33 | 1 | F |  |
| boss_black_dome_clip_toybox | 210 | 210 | 135 | 1 |  | 87/1/141 |
| boss_black_dome_clip_fireplace | 210 | 210 | 135 | 1 |  |  |
| boss_black_dome_clip_piano | 210 | 210 | 135 | 1 |  |  |
| (no name) | 248 | 323 | 160 | 1 |  |  |
| (no name) | 249 | 323 | 160 | 1 |  |  |
| (no name) | 262 | 309 | 260 | 1 |  |  |
| (no name) | 276 | 324 | 20 | 1 | F |  |
| (no name) | 276 | 323 | 36 | 1 | F |  |
| (no name) | 278 | 326 | 13 | 1 | F |  |
| (no name) | 279 | 328 | 46 | 1 |  |  |
| smoke_grenade_sight_clip_256 | 290 | 290 | 514 | 1 |  |  |
| (no name) | 299 | 408 | 41 | 1 |  |  |
| (no name) | 307 | 422 | 111 | 1 |  | 371/0/258 |
| (no name) | 307 | 431 | 154 | 1 |  |  |
| (no name) | 307 | 431 | 155 | 1 |  |  |
| (no name) | 313 | 346 | 117 | 1 |  |  |
| (no name) | 314 | 328 | 1370 | 1 |  |  |
| (no name) | 314 | 328 | 2020 | 1 |  |  |
| gunship_shadow_brush | 1118 | 322 | 274 | 1 | O |  |
| (no name) | 348 | 458 | 71 | 1 |  |  |
| (no name) | 412 | 580 | 88 | 1 |  |  |
| sbm_igc_outro_all_shots | 734 | 821 | 34 | 1 | F |  |
| sbm_igc_dth_drk_hrt | 1009 | 983 | 29 | 1 | F |  |
| (no name) | 1062 | 1073 | 909 | 1 |  |  |
| (no name) | 1895 | 1491 | 202 | 1 |  |  |
| interactable_clip | 2808 | 2268 | 289 | 1 |  |  |
| interactable_clip | 25261 | 3352 | 706 | 1 |  |  |
| heli_pilot_mesh | 8194 | 8194 | 8194 | 2 |  |  |

### zm_sat_ruby (Astra Malorum): 63 brushes, 62 classes

Source: `kronos\geo_port_probe (shared store, rows b0..b62 / p0..p19 are ruby's)`

| class | x | y | z | n | flags | push |
|---|---:|---:|---:|---:|---|---|
| attic_ladder | 28 | 7 | 218 | 1 | T |  |
| doorbuy_door_orrery_to_telescope | 14 | 124 | 164 | 1 | T |  |
| doorbuy_door_orrery_to_telescope | 15 | 120 | 165 | 1 | T |  |
| doorbuy_door_orrery_to_yard | 138 | 17 | 186 | 1 | T |  |
| doorbuy_door_cliff_to_telescope | 120 | 20 | 122 | 1 | T |  |
| doorbuy_planetarium_to_yard_1_dest_1_clip | 22 | 59 | 104 | 1 | T |  |
| doorbuy_door_planetarium_to_yard | 130 | 23 | 154 | 1 | T | 352/0/65 |
| doorbuy_door_basement_to_yard | 23 | 130 | 170 | 1 | T |  |
| doorbuy_door_hall_to_yard | 23 | 130 | 194 | 1 | T |  |
| doorbuy_door_landing_to_hall | 24 | 130 | 112 | 1 | T |  |
| doorbuy_door_hall_to_orrery | 70 | 26 | 88 | 1 | T |  |
| doorbuy_door_hall_to_orrery | 115 | 26 | 114 | 1 | T |  |
| doorbuy_door_landing_to_hall_1_dest_2_clip | 58 | 29 | 104 | 1 | T | 209/0/31 |
| doorbuy_door_landing_to_planetarium | 33 | 218 | 150 | 1 | T |  |
| doorbuy_hall_to_yard_1_dest_2_clip | 64 | 34 | 104 | 1 | T |  |
| doorbuy_door_landing_to_hall_1_dest_1_clip | 56 | 34 | 107 | 1 | T |  |
| doorbuy_orrery_to_yard_1_dest_2_clip | 34 | 52 | 154 | 1 | T | 235/0/23 |
| doorbuy_hall_to_yard_1_dest_1_clip | 61 | 35 | 104 | 1 | T |  |
| doorbuy_door_cliff_to_telescope_1_dest_2_clip | 37 | 57 | 125 | 1 | T | 260/0/25 |
| doorbuy_planetarium_to_yard_1_dest_2_clip | 38 | 64 | 104 | 1 | T | 112/0/26 |
| step3_lockdown_collision | 40 | 141 | 120 | 1 |  | 83/1/37 |
| doorbuy_door_cliff_to_telescope_1_dest_1_clip | 41 | 63 | 126 | 1 |  | 112/0/27 |
| ruby_mq_attic_hatch | 42 | 42 | 10 | 1 | F |  |
| doorbuy_door_planetarium_to_cliff | 42 | 300 | 214 | 1 |  |  |
| doorbuy_door_hall_to_orrery | 67 | 45 | 102 | 1 |  |  |
| step3_lockdown_collision | 143 | 48 | 120 | 1 |  | 355/0/75 |
| boss_entrance_clip | 374 | 50 | 414 | 1 |  |  |
| doorbuy_orrery_to_yard_1_dest_1_clip | 68 | 53 | 155 | 1 |  | 309/0/39 |
| doorbuy_basement_1_dest_1_clip | 57 | 61 | 116 | 1 |  | 72/1/35 |
| doorbuy_basement_1_dest_2_clip | 58 | 63 | 113 | 1 |  |  |
| doorbuy_door_hall_to_orrery | 111 | 61 | 114 | 1 |  | 347/0/61 |
| task_col | 62 | 82 | 134 | 1 |  | 193/0/40 |
| task_col | 62 | 82 | 198 | 1 |  |  |
| task_col | 64 | 82 | 134 | 1 |  | 170/0/41 |
| rh_col_coffin | 65 | 77 | 135 | 1 |  |  |
| sq_echoes_objects_start | 220 | 65 | 147 | 1 |  |  |
| perk_machine_choice_clip | 98 | 68 | 624 | 1 |  | 64/1/56; yaw90 262/0 |
| task_col | 71 | 74 | 203 | 1 |  | 283/0/43 |
| task_col | 95 | 74 | 134 | 1 |  |  |
| task_col | 76 | 75 | 134 | 1 |  | 300/0/46 |
| task_col | 79 | 79 | 198 | 1 |  |  |
| task_col | 79 | 89 | 198 | 1 |  |  |
| task_col | 80 | 80 | 198 | 1 |  |  |
| task_col | 81 | 81 | 198 | 2 |  | 278/0/49; 57/1/49 |
| task_col | 82 | 82 | 130 | 1 |  |  |
| (no name) | 83 | 97 | 387 | 1 |  |  |
| step3_lockdown_collision | 116 | 136 | 120 | 1 |  |  |
| (no name) | 137 | 131 | 335 | 1 |  |  |
| (no name) | 134 | 134 | 49 | 1 |  |  |
| sbm_igc_outro_sh_060 | 172 | 159 | 18 | 1 | F |  |
| ee_ruby_rock_path_clip | 162 | 225 | 290 | 1 |  |  |
| task_col | 170 | 174 | 217 | 1 |  | 95/1/104 |
| step1_platform_floor_ai | 192 | 213 | 21 | 1 | F |  |
| step1_platform_floor | 193 | 213 | 54 | 1 |  |  |
| sq_echoes_objects_b2 | 414 | 234 | 154 | 1 |  | 222/0/230 |
| sbm_igc_outro_sh_150 | 248 | 273 | 18 | 1 | F |  |
| sbm_igc_outro_sh_130 | 248 | 273 | 18 | 1 | F |  |
| sbm_igc_outro_sh_030 | 258 | 354 | 18 | 1 | F |  |
| sbm_igc_outro_sh_160 | 328 | 308 | 18 | 1 | F |  |
| sbm_igc_outro_sh_040 | 349 | 420 | 18 | 1 | F |  |
| sq_echoes_objects_b3 | 485 | 791 | 152 | 1 |  |  |
| heli_pilot_mesh | 19970 | 19970 | 3330 | 1 |  |  |

### zm_sat_hornet (Kowakujo): 94 brushes, 85 classes

Source: `kronos\geo_port_probe (shared store, b0..b93 / p0..p20 are hornet's)`

| class | x | y | z | n | flags | push |
|---|---:|---:|---:|---:|---|---|
| streamer_col | 8 | 49 | 216 | 1 | T |  |
| streamer_col | 8 | 12 | 218 | 1 | T |  |
| kitchen_shelf_01_pantry_door | 23 | 10 | 26 | 1 | T F |  |
| clip_clearing_1 | 249 | 12 | 211 | 1 | T |  |
| doorbuy_door_2 | 13 | 290 | 144 | 1 | T |  |
| doorbuy_door_7 | 16 | 141 | 127 | 1 | T |  |
| n_shutt_1 | 17 | 70 | 69 | 1 | T | 217/0/35 |
| n_shutt_2 | 17 | 69 | 69 | 1 | T | 189/0/35 |
| clip_clearing_4 | 17 | 195 | 211 | 1 | T |  |
| n_shutt_3 | 18 | 81 | 69 | 1 | T | 209/0/41 |
| doorbuy_door_10 | 110 | 27 | 134 | 1 | T |  |
| doorbuy_door_9 | 111 | 28 | 98 | 1 | T |  |
| (no name) | 64 | 28 | 99 | 2 | T | 248/0/18; 353/0/18 |
| doorbuy_door_16 | 28 | 110 | 118 | 1 | T |  |
| doorbuy_door_8 | 112 | 29 | 98 | 1 | T |  |
| doorbuy_powered_door_2 | 33 | 129 | 98 | 1 | T |  |
| clip_clearing_2 | 174 | 35 | 211 | 1 | T |  |
| doorbuy_powered_door_3 | 151 | 36 | 112 | 1 | T |  |
| doorbuy_door_4 | 109 | 38 | 98 | 1 | T |  |
| pf61517176c3ef7274_auto6709476339590456469 | 58 | 41 | 144 | 1 |  | 257/0/24 |
| (no name) | 57 | 41 | 144 | 1 |  |  |
| pf61517176c3ef7274_auto17013418337360889201 | 41 | 61 | 351 | 1 |  |  |
| sbm_shadowcaster_worldspawn_block | 41 | 6752 | 9570 | 1 |  |  |
| (no name) | 54 | 42 | 158 | 2 |  | 352/0/24; 264/0/24 |
| (no name) | 42 | 65 | 354 | 2 |  |  |
| pf61517176c3ef7274_auto3539409996956517144 | 43 | 51 | 149 | 1 |  |  |
| doorbuy_powered_door_5 | 43 | 193 | 158 | 1 |  |  |
| clip_clearing_3 | 43 | 172 | 211 | 1 |  |  |
| clip_pap_pedestal | 46 | 44 | 100 | 1 |  | 259/0/25 |
| doorbuy_door_11 | 44 | 169 | 147 | 1 |  |  |
| pf61517176c3ef7274_auto13258642751261576522 | 45 | 76 | 167 | 1 |  |  |
| rky_pc_bm | 80 | 46 | 44 | 1 |  | 148/0/28 |
| doorbuy_door_15 | 46 | 215 | 193 | 1 |  |  |
| pf61517176c3ef7274_auto61217137793819189 | 47 | 53 | 155 | 1 |  |  |
| doorbuy_door_6 | 48 | 290 | 135 | 1 |  |  |
| (no name) | 48 | 48 | 159 | 2 |  |  |
| pf61517176c3ef7274_auto13925463469914376485 | 53 | 52 | 147 | 1 |  |  |
| pf61517176c3ef7274_auto17596869953384293576 | 54 | 52 | 351 | 1 |  |  |
| (no name) | 53 | 59 | 122 | 2 |  |  |
| rh_col_coffin | 55 | 66 | 70 | 1 |  |  |
| (no name) | 55 | 56 | 355 | 2 |  |  |
| task_col | 56 | 67 | 134 | 1 |  | 61/1/37 |
| doorbuy_door_3 | 58 | 288 | 194 | 1 |  |  |
| clip_clearing_5 | 292 | 58 | 211 | 1 |  | 120/0/50 |
| pf61517176c3ef7274_auto1057005600320150827 | 63 | 72 | 165 | 1 |  |  |
| doorbuy_door_1 | 278 | 65 | 794 | 1 |  |  |
| doorbuy_powered_door_1 | 258 | 66 | 970 | 1 |  | 79/1/51; yaw90 103/1 |
| perk_machine_choice_clip | 110 | 68 | 149 | 1 |  |  |
| doorbuy_door_15 | 68 | 157 | 158 | 1 |  |  |
| pf61517176c3ef7274_auto5079822329779041054 | 70 | 81 | 161 | 1 |  |  |
| doorbuy_door_16 | 70 | 214 | 313 | 1 |  |  |
| task_col | 72 | 120 | 147 | 1 |  | 284/0/64 |
| pf61517176c3ef7274_auto2035932885320198362 | 74 | 80 | 159 | 1 |  |  |
| (no name) | 75 | 119 | 167 | 2 |  |  |
| sbm_shadowcaster_worldspawn_block_dth | 75 | 15918 | 19534 | 1 |  |  |
| task_col | 78 | 103 | 148 | 1 |  | 306/0/56 |
| (no name) | 79 | 122 | 67 | 1 |  |  |
| (no name) | 79 | 106 | 173 | 2 |  |  |
| pf61517176c3ef7274_auto16967751373565320856 | 180 | 80 | 122 | 1 |  |  |
| task_col | 96 | 91 | 181 | 1 |  | 282/0/52 |
| pf61517176c3ef7274_auto10724905538207039993 | 91 | 205 | 222 | 1 |  |  |
| doorbuy_door_5 | 92 | 92 | 133 | 1 |  |  |
| clip_pap | 93 | 173 | 374 | 1 |  | 236/0/92 |
| pf61517176c3ef7274_auto16590897084005813058 | 99 | 99 | 162 | 1 |  |  |
| task_col | 105 | 100 | 147 | 1 |  | 210/0/57 |
| doorbuy_door_1b | 247 | 100 | 242 | 1 |  |  |
| task_col | 105 | 107 | 147 | 2 |  | 279/0/60 |
| task_col | 109 | 215 | 150 | 1 |  |  |
| sat_zm_jap_broken_stones_col | 157 | 121 | 117 | 1 |  |  |
| task_col | 168 | 123 | 265 | 1 |  |  |
| doorbuy_powered_door_1 | 257 | 133 | 1028 | 1 |  | 105/1/84 |
| task_col | 177 | 149 | 202 | 1 |  | 78/1/86 |
| pf61517176c3ef7274_auto9941938952513714858 | 340 | 187 | 477 | 1 |  |  |
| sbm_shadowcaster_worldspawn_block | 393 | 18486 | 27102 | 1 |  |  |
| doorbuy_powered_door_6 | 499 | 1125 | 579 | 1 |  |  |
| doorbuy_powered_door_7 | 551 | 1118 | 1408 | 1 |  |  |
| doorbuy_powered_door_4 | 552 | 566 | 138 | 1 |  |  |
| (no name) | 1799 | 856 | 1570 | 1 |  |  |
| (no name) | 1192 | 911 | 1154 | 1 |  |  |
| col_secondbailey | 994 | 1290 | 18 | 1 | F |  |
| nei_fl_lava_pt | 1758 | 1167 | 123 | 1 |  |  |
| mq_oyo_arna_doors | 1979 | 1423 | 395 | 1 |  |  |
| col_westbailey | 1476 | 1889 | 78 | 1 |  |  |
| sbm_igc_outro_all_shots | 4312 | 3504 | 18 | 1 | F |  |
| heli_pilot_mesh | 19970 | 19970 | 3330 | 1 |  |  |

### zm_sat_locust (Totenreich): 88 brushes, 86 classes

Source: `kronos\geo_port_probe (shared store, b0..b87 / p0..p29 are locust's)`

| class | x | y | z | n | flags | push |
|---|---:|---:|---:|---:|---|---|
| db_village_church | 130 | 8 | 130 | 1 | T |  |
| db_downtown_mead | 10 | 114 | 154 | 1 | T |  |
| db_downtown_mead | 114 | 10 | 154 | 1 | T |  |
| rr_3_clip_r | 10 | 55 | 162 | 1 | T |  |
| rr_3_clip_l | 10 | 55 | 162 | 1 | T |  |
| db_power_village_ext | 202 | 10 | 770 | 1 | T |  |
| wwq_path_1_clip | 10 | 82 | 2898 | 1 | T |  |
| radio_tower_ascender | 12 | 12 | 370 | 1 | T |  |
| village_crypt_door | 14 | 134 | 98 | 1 | T |  |
| db_village_church | 14 | 114 | 126 | 1 | T |  |
| db_village_church | 14 | 114 | 130 | 1 | T |  |
| lab_uranium_cell_door_clip | 58 | 15 | 102 | 1 | T |  |
| db_start_to_lighthouse | 18 | 165 | 1122 | 1 | T |  |
| db_downtown_to_lighthouse | 26 | 137 | 1122 | 1 | T |  |
| db_lighthouse_back | 137 | 33 | 134 | 1 | T |  |
| db_power_bridge_foundry_side | 35 | 166 | 170 | 1 | T |  |
| db_shipyard_to_fishery | 149 | 36 | 1046 | 1 | T | 96/1/30 |
| db_lighthouse_back | 138 | 38 | 134 | 1 | T |  |
| db_power_bridge_village_side | 38 | 192 | 170 | 1 | T |  |
| db_downtown_mead | 178 | 52 | 1314 | 1 |  | 110/0/41 |
| task_col | 54 | 115 | 258 | 1 |  |  |
| db_fishery_to_foundry | 56 | 195 | 362 | 1 |  |  |
| head_tube_clip | 58 | 58 | 242 | 1 |  | 158/0/33 |
| task_col | 58 | 178 | 722 | 1 |  | 310/0/92 |
| task_col | 142 | 59 | 754 | 1 |  | 138/0/41 |
| (no name) | 60 | 69 | 862 | 1 |  |  |
| (no name) | 61 | 66 | 862 | 1 |  |  |
| boss_grant_col_1 | 61 | 69 | 2010 | 1 |  | 268/0/39 |
| (no name) | 68 | 62 | 862 | 1 |  |  |
| (no name) | 66 | 65 | 862 | 1 |  |  |
| boss_grant_col_3 | 65 | 65 | 2138 | 1 |  |  |
| boss_grant_col_2 | 65 | 65 | 2394 | 1 |  |  |
| (no name) | 66 | 66 | 862 | 1 |  |  |
| task_col | 67 | 152 | 1130 | 1 |  |  |
| foundry_factory_power_room_door | 70 | 114 | 98 | 1 |  |  |
| db_start_to_lighthouse | 72 | 133 | 1378 | 1 |  |  |
| task_col | 74 | 113 | 1218 | 1 |  |  |
| db_downtown_to_fishery | 224 | 74 | 1218 | 1 |  |  |
| db_foundry_factory | 126 | 78 | 118 | 2 |  |  |
| db_foundry_factory | 78 | 126 | 118 | 1 |  |  |
| task_col | 142 | 78 | 1218 | 1 |  |  |
| db_fishery_to_village | 82 | 242 | 914 | 1 |  |  |
| db_downtown_to_lighthouse | 82 | 142 | 1378 | 1 |  |  |
| workshop_door | 135 | 84 | 194 | 1 |  | 157/0/52 |
| task_col | 86 | 166 | 1218 | 1 |  | 303/0/89 |
| perk_machine_choice_clip | 88 | 172 | 1126 | 1 |  |  |
| db_downtown | 290 | 90 | 1338 | 1 |  |  |
| task_col | 90 | 98 | 1922 | 1 |  |  |
| db_shipyard_warehouse | 138 | 91 | 114 | 1 |  | 131/0/56 |
| db_shipyard_warehouse | 144 | 92 | 114 | 1 |  |  |
| task_col | 98 | 170 | 378 | 1 |  | 221/0/92 |
| db_shipyard | 98 | 347 | 1362 | 1 |  |  |
| robot_head_antenna_clip | 186 | 98 | 1618 | 1 |  | 80/1/64 |
| pf6c060f9caddae84f_auto6071202325788546600 | 153 | 100 | 98 | 1 |  | 137/0/62 |
| task_col | 117 | 100 | 782 | 1 |  | 230/0/59 |
| db_downtown_to_fishery | 186 | 101 | 1090 | 1 |  |  |
| task_col | 137 | 104 | 434 | 1 |  |  |
| wwq_lh_blocker | 182 | 105 | 178 | 1 |  |  |
| db_shipyard_to_fishery | 211 | 107 | 890 | 1 |  | 137/0/70 |
| db_foundry_back | 182 | 114 | 1574 | 1 |  |  |
| task_col | 147 | 115 | 1994 | 1 |  | 182/0/69 |
| db_power_foundry_ext | 176 | 116 | 1670 | 1 |  |  |
| task_col | 142 | 118 | 722 | 1 |  | 153/0/70 |
| rh_col_coffin | 169 | 121 | 130 | 1 |  |  |
| task_col | 125 | 164 | 1230 | 1 |  | 276/0/91 |
| rr_3_clip | 129 | 182 | 222 | 2 |  | 65/1/100; yaw90 70/1 |
| rr_3_clip | 130 | 182 | 222 | 1 |  |  |
| task_col | 176 | 154 | 378 | 1 |  |  |
| fishery_lab_door | 155 | 242 | 170 | 1 |  |  |
| wwq_lh_door_clip | 224 | 213 | 144 | 1 |  |  |
| pfe0421593a1c71583_auto15241820509110085505 | 291 | 383 | 1018 | 1 |  |  |
| db_village_back | 292 | 327 | 1282 | 1 |  |  |
| workshop_staircase_blocker | 355 | 510 | 1638 | 1 |  |  |
| db_shipyard_warehouse | 642 | 394 | 570 | 1 |  |  |
| db_shipyard_warehouse | 685 | 422 | 570 | 1 |  |  |
| lighthouse_skyclip | 441 | 543 | 706 | 1 |  |  |
| robot_head_lm_clip | 531 | 533 | 758 | 1 | O |  |
| db_shipyard_warehouse | 532 | 667 | 583 | 1 |  |  |
| lighthouse_skyclip | 599 | 1077 | 978 | 1 |  |  |
| mq_locate_blocker | 804 | 614 | 190 | 1 |  |  |
| wwq_path_2_tube | 1299 | 1291 | 1602 | 1 |  |  |
| phase_3_collision | 2549 | 1603 | 5002 | 1 |  |  |
| igc_sunblock | 2882 | 1672 | 28 | 1 | F |  |
| wwq_path_1_tube | 1962 | 1706 | 722 | 1 |  |  |
| boss_arena_falling_col | 2618 | 4949 | 2626 | 1 |  |  |
| heli_pilot_mesh | 14196 | 15312 | 3330 | 1 |  |  |

### zm_sat_scarab (Rex Infernus): 215 brushes, 141 classes

Source: `kronos\geo_port_probe_scarab (push control only 189: push rows weak)`

| class | x | y | z | n | flags | push |
|---|---:|---:|---:|---:|---|---|
| portal_brush | 56 | 4 | 110 | 1 | T |  |
| um_vi_ra | 146 | 5 | 57 | 1 | T O |  |
| doorbuy_door_1 | 186 | 10 | 246 | 1 | T |  |
| sbm_nathanhouse_blockers | 11 | 1092 | 407 | 1 | T |  |
| sbm_nathanhouse_blockers | 11 | 1041 | 410 | 1 | T |  |
| doorbuy_door_sw_temple_underground_exit | 230 | 14 | 436 | 1 | T |  |
| doorbuy_door_1 | 15 | 230 | 434 | 1 | T |  |
| sbm_nathanhouse_blockers | 1155 | 16 | 407 | 1 | T |  |
| doorbuy_door_8 | 226 | 18 | 434 | 1 | T | 133/0/54 |
| doorbuy_door_8 | 18 | 226 | 434 | 1 | T |  |
| (no name) | 26 | 24 | 26 | 1 | T F |  |
| (no name) | 26 | 25 | 26 | 1 | T F |  |
| (no name) | 26 | 28 | 26 | 1 | T F |  |
| (no name) | 26 | 26 | 26 | 2 | T F |  |
| (no name) | 32 | 26 | 26 | 1 | T F |  |
| (no name) | 27 | 26 | 26 | 1 | T F |  |
| (no name) | 26 | 27 | 26 | 2 | T F |  |
| cals_srm_ent | 29 | 230 | 146 | 1 | T |  |
| doorbuy_door_nyxara_sideroom_1 | 226 | 30 | 434 | 2 | T |  |
| (no name) | 32 | 33 | 88 | 1 | T |  |
| doorbuy_door_18 | 115 | 38 | 106 | 1 | T |  |
| doorbuy_safehouse_bedroom_2 | 39 | 135 | 132 | 1 | T |  |
| rh_col_coffin | 42 | 46 | 43 | 1 |  | 181/0/29 |
| doorbuy_safehouse_bedroom_1 | 42 | 122 | 111 | 1 |  |  |
| doorbuy_safehouse_bedroom_1 | 120 | 42 | 112 | 1 |  |  |
| doorbuy_door_7 | 43 | 258 | 536 | 1 |  |  |
| doorbuy_safehouse_bedroom_2 | 46 | 138 | 111 | 1 |  |  |
| pf15286f255eae4e69_auto17667317531561486569 | 46 | 74 | 160 | 1 |  |  |
| perk_machine_choice_clip | 98 | 46 | 306 | 1 |  | 189/0/40 |
| (no name) | 149 | 46 | 306 | 1 |  | 147/0/51 |
| vertplat_rh_clip | 192 | 48 | 187 | 1 |  |  |
| pf15286f255eae4e69_auto2755243931016706253 | 70 | 50 | 158 | 1 |  |  |
| pf15286f255eae4e69_auto15139150618658332285 | 66 | 52 | 161 | 1 |  |  |
| vertplat_rh_clip | 180 | 52 | 181 | 1 |  |  |
| vertplat_rh_clip | 54 | 171 | 175 | 1 |  |  |
| wb_rh_clip | 175 | 55 | 161 | 1 |  |  |
| wb_rh_clip | 184 | 57 | 172 | 1 |  |  |
| vertplat_rh_clip | 184 | 57 | 183 | 1 | R |  |
| task_col | 82 | 58 | 146 | 1 |  |  |
| (no name) | 59 | 69 | 138 | 1 |  |  |
| task_col | 60 | 82 | 141 | 1 |  |  |
| task_col | 82 | 60 | 152 | 1 |  | 189/0/44 |
| task_col | 82 | 63 | 150 | 1 |  |  |
| wb_rh_clip | 64 | 183 | 173 | 1 |  |  |
| (no name) | 64 | 168 | 406 | 1 | R |  |
| wb_rh_clip | 65 | 176 | 160 | 1 | R |  |
| vertplat_rh_clip | 65 | 183 | 182 | 1 | R |  |
| wb_rh_clip | 177 | 66 | 162 | 1 | R |  |
| (no name) | 67 | 168 | 406 | 1 | R |  |
| task_col | 70 | 92 | 160 | 1 |  | 189/0/56 |
| wb_rh_clip | 70 | 178 | 162 | 1 | R |  |
| vertplat_rh_clip | 71 | 186 | 183 | 1 |  |  |
| task_col | 77 | 77 | 124 | 1 |  |  |
| wb_rh_clip | 79 | 178 | 162 | 1 |  | 131/0/97 |
| vertplat_rh_clip | 79 | 186 | 186 | 1 | R |  |
| task_col | 83 | 114 | 173 | 1 |  | 189/0/68 |
| task_col | 88 | 88 | 155 | 1 |  |  |
| task_col | 88 | 107 | 162 | 1 |  |  |
| task_col | 91 | 91 | 153 | 1 |  |  |
| forge_arch_clip | 778 | 98 | 194 | 1 |  |  |
| forge_arch_clip | 794 | 98 | 202 | 1 |  | 184/0/206 |
| (no name) | 98 | 131 | 525 | 1 |  |  |
| task_col | 101 | 100 | 167 | 1 |  |  |
| script_brushmodel_pillar_clip | 109 | 109 | 493 | 1 |  | 75/1/71; yaw90 108/1 |
| doorbuy_door_5 | 113 | 310 | 254 | 2 |  |  |
| task_col | 119 | 114 | 158 | 1 |  | 88/1/76 |
| wb_rh_clip | 118 | 192 | 181 | 1 | R |  |
| vertplat_rh_clip | 119 | 179 | 181 | 1 |  |  |
| wb_rh_clip | 123 | 178 | 160 | 1 |  |  |
| task_col | 135 | 125 | 177 | 1 |  | 99/1/84 |
| vertplat_rh_clip | 129 | 197 | 192 | 1 | R |  |
| task_col | 142 | 130 | 224 | 1 |  | 147/0/88 |
| task_col | 143 | 132 | 175 | 1 |  | 119/0/89 |
| wb_rh_clip | 176 | 134 | 165 | 1 |  |  |
| vertplat_rh_clip | 178 | 135 | 184 | 1 |  |  |
| zm_sat_scarab_doorbuy_westwing_to_ext_door | 135 | 135 | 242 | 1 |  |  |
| zm_sat_scarab_doorbuy_westwing_to_ext_door | 135 | 135 | 246 | 3 |  |  |
| to_w_transition_island_doorbuy | 156 | 157 | 260 | 1 |  |  |
| doorbuy_door_16 | 169 | 169 | 154 | 2 |  |  |
| doorbuy_door_16 | 169 | 169 | 434 | 1 |  |  |
| to_w_transition_island_doorbuy | 174 | 174 | 434 | 1 |  |  |
| doorbuy_door_2 | 178 | 306 | 210 | 1 |  |  |
| doorbuy_door_9 | 180 | 180 | 430 | 1 |  |  |
| m_pltfm_slickclip_btm | 182 | 189 | 57 | 11 |  |  |
| to_w_transition_island_doorbuy | 182 | 182 | 434 | 1 |  |  |
| pq_forge_obstacle_end | 191 | 235 | 81 | 1 |  |  |
| pq_forge_obstacle | 191 | 235 | 602 | 1 |  |  |
| m_pltfm_plyclip | 194 | 194 | 14 | 11 | F |  |
| sideroom_navmesh_plug | 226 | 242 | 130 | 1 |  |  |
| m_pltfm_slickclip | 238 | 238 | 58 | 11 |  |  |
| m_pltfm_plyclip | 246 | 266 | 31 | 4 | F |  |
| m_pltfm_plyclip | 246 | 266 | 32 | 3 | F |  |
| m_pltfm_plyclip | 246 | 266 | 34 | 2 | F |  |
| m_pltfm_plyclip | 246 | 266 | 37 | 1 | F |  |
| doorbuy_door_19 | 258 | 258 | 26 | 1 | F |  |
| m_pltfm_slickclip | 258 | 270 | 68 | 1 |  |  |
| m_pltfm_slickclip | 258 | 271 | 69 | 3 |  |  |
| m_pltfm_slickclip | 258 | 271 | 70 | 3 |  |  |
| m_pltfm_slickclip | 258 | 272 | 70 | 2 |  |  |
| m_pltfm_slickclip | 258 | 272 | 72 | 1 |  |  |
| movplat_rh_clip | 279 | 279 | 98 | 3 | R |  |
| movplat_rh_clip | 279 | 285 | 98 | 5 | R |  |
| movplat_rh_clip | 280 | 280 | 98 | 1 | R |  |
| movplat_rh_clip | 286 | 282 | 98 | 1 | R |  |
| titan_clip_b | 284 | 347 | 331 | 2 | R |  |
| movplat_rh_clip | 285 | 288 | 98 | 1 | R |  |
| doorbuy_door_4 | 302 | 290 | 218 | 4 |  | 180/0/193; 189/0/193; 189/0/193 |
| movplat_rh_slipclip | 293 | 293 | 34 | 1 | F R |  |
| titan_clip_a | 349 | 303 | 779 | 2 | R |  |
| doorbuy_door_3 | 326 | 306 | 210 | 4 |  | 189/0/206 |
| titan_clip_b | 309 | 561 | 604 | 2 | R |  |
| titan_clip_a | 321 | 315 | 327 | 2 | R |  |
| doorbuy_door_2 | 330 | 322 | 210 | 2 |  |  |
| titan_clip_b | 374 | 334 | 826 | 2 | R |  |
| titan_clip_b | 347 | 413 | 771 | 2 | R |  |
| titan_clip_a | 357 | 501 | 610 | 2 | R |  |
| qo_pillar_platform_clip | 367 | 367 | 74 | 1 |  |  |
| doorbuy_door_17 | 369 | 369 | 49 | 1 |  |  |
| titan_clip_a | 594 | 380 | 612 | 2 |  |  |
| hermes_vehicle_script_brushmodel | 474 | 403 | 253 | 1 |  |  |
| elevator_clip | 418 | 418 | 106 | 1 |  |  |
| doorbuy_door_2 | 426 | 590 | 418 | 1 |  |  |
| titan_clip_a | 427 | 466 | 882 | 2 |  |  |
| titan_clip_b | 433 | 501 | 612 | 2 | R |  |
| pq_forge_end_clip | 578 | 947 | 90 | 1 |  |  |
| hermes_script_brushmodel | 659 | 615 | 432 | 1 |  |  |
| titan_clip_b | 626 | 644 | 980 | 2 | R |  |
| titan_clip_a | 637 | 627 | 988 | 2 |  | 187/0/416 |
| sbm_igc_outro_all_shots | 953 | 969 | 18 | 1 | F |  |
| sbm_igc_weyward_plr_dth_vig | 956 | 1038 | 24 | 1 | F |  |
| pq_forge_platform_ai_nav | 1028 | 1026 | 26 | 1 | F |  |
| pq_forge_platform_ai_obstacle | 1026 | 1026 | 162 | 1 |  |  |
| pq_forge_platform_clip | 1026 | 1026 | 163 | 1 |  |  |
| sbm_nathanhouse_blockers | 1155 | 1101 | 20 | 1 | F |  |
| nexus_ring_1_link | 1410 | 1410 | 52 | 1 | R |  |
| nexus_ring_2_link | 1666 | 1666 | 53 | 1 |  |  |
| sbm_igc_weyward_intro_vig | 1695 | 2919 | 18 | 1 | F |  |
| nexus_ring_3_link | 1922 | 1922 | 53 | 1 | R |  |
| (no name) | 2373 | 2373 | 19 | 2 | F |  |
| boss_arena_edge_player_clip | 2681 | 2681 | 1049 | 1 |  |  |
| heli_pilot_mesh | 19970 | 19970 | 3330 | 1 |  |  |

