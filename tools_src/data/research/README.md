# RESEARCH tree data for BO7's Augments page (Blackwing Station, Kronos)

Data only. `blackwing_augments_post.lua` (Augments agent) loads these files. Nothing here is read by the game directly.

| File | Content | Made by |
|---|---|---|
| `perks_A_M.json` | 120 perks, display names A to M: 117 trees + 3 copies of BO7 perks | RESEARCH perks A-M |
| `perks_N_Z.json` | 95 perks, display names N to Z | RESEARCH perks N-Z |
| `ammo_mods.json`, `field_upgrades.json` | ammo mods and field upgrades | RESEARCH ammo+field |
| `icons.json` | item id -> icon image name | AUGMENT ICONS |

## Schema (perk files)

A JSON list, one object per perk:

```
{ "perk_id": "bacta_surge",      id in blackwing_perks_data_post.lua
  "idx": 150,                    idx there; the Augments row ref is bwaug_p_<idx>
  "name": "Bacta Surge",
  "copy_of": null,               or a BO7 perk id, e.g. "specialty_m_mod"
  "copy_of_name": "...",         only on copies: BO7's display name
  "base_kind": 4,                the perk's effect kind (1-17) in zm_blackwing_perks.gsc
  "source": "bo3 sheets/augments.json" | "new 11-29",
  "similar_to": "specialty_...", optional (A-M only): close to a BO7 perk but kept, see below
  "similar_note": "...",
  "slots": [ 9 x slot ] }        [] when copy_of is set
```

One slot:

```
{ "slot": 1..9,
  "kind": "major" | "minor",
  "name": "Bacta Drip",
  "effect": "+3 health regen",   the one line shown to the player
  "icon_hint": "bw_perk_bacta_surge",   image name in kronos\mods\blackwing_menu\images, else the item's own icon
  "gsc_effect": "regen",
  "value": 3,
  "needs_gsc": false,
  "gsc_spec": "...",             only when needs_gsc is true
  "bo3_kind": "regen", "bo3_value": 3,   optional: the BO3 sheet's kind and value it came from
  "bo3_own_text": "...",         optional: the BO3 augment had its own special effect (not ported; text kept for later)
  "bo3_minor_5": { ... } }       slot 9 only: the BO3 sheet's fifth Minor, kept as spare data (not shown)
```

### `copy_of`
Owner 11-29: our perks that duplicate one of BO7's own perks leave the list. They carry `copy_of` and `slots: []`; BO7's real row and real tree are used.

A-M copies: Death Perception -> `specialty_death_perception`, Elemental Pop -> `specialty_elemental_pop`, Melee Macchiato -> `specialty_m_mod`.

`similar_to` marks perks that are close to a BO7 perk but are NOT removed (they have a full tree). The owner decides: Element Roulette (same effect text as Elemental Pop), Deadeye Dewdrop (Deadshot Daiquiri), Double Draught (Double Tap), Mule Munchies (Mule name only).

### `gsc_effect` values (perks)
From the Augments agent's note (zm_blackwing_perks.gsc recalc, per owned perk):

| gsc_effect | value means | needs_gsc |
|---|---|---|
| `perk_boost` | +value % of this perk's own effect | no |
| `damage` | +value % damage | no |
| `max_health` | +value max health | no |
| `move_speed` | +value % speed | no |
| `points_per_kill` | +value points a kill | no |
| `points_every` | +value points every 5 kills | no |
| `heal_per_kill` | +value health a kill | no |
| `ammo_per_kill` | +value rounds a kill | no |
| `regen` | +value health regen | no |
| `round_refill` | 1 = refill at round end | no (unused in A-M) |
| `extra_minor_slot` | 1 = a second Minor may be equipped (slot 9) | no |
| `zap` | `self.bw_t_wisp += value` (existing kind 12 loop) | yes, one line |
| `dying_wish` | `self.bw_t_dying += value` (existing kind 9 block) | yes, one line |
| `second_wind` | `self.bw_t_wind += value` (existing kind 8 block) | yes, one line |

The three `needs_gsc` effects need no new behaviour: each adds to a total the GSC already has. `perk_boost` is only used on perks whose base kind scales by value (1, 2, 3, 4, 5, 7, 13, 16, 17).

### BO3 kind -> BO7 effect (same rules in A-M and N-Z)
armor v -> max_health 2v; hp v -> max_health v; dodge -> max_health 30; firsthit -> max_health 40; regen v -> regen v; dmg v -> damage v/2; lowdmg -> damage 8; elite -> damage 6; head -> damage 4; melee -> damage 4 (8 from 50); nth -> perk_boost 25 (damage 7 when the perk cannot be boosted); fullhp -> perk_boost 20 (damage 6); pts v -> points_per_kill v; salv v -> points_every 25v; heal v -> heal_per_kill v; clip v -> ammo_per_kill v; speed v -> move_speed v; blast -> zap 1; shield -> dying_wish 1; cheat -> second_wind 1.

BO3 slot order -> BO7 slot: minor_1, major_1, minor_2, major_2, minor_3, major_3, minor_4, major_4 -> slots 1 to 8; minor_5 -> `bo3_minor_5` under slot 9.

## Slot layout

3 rows of 3, read left to right:

| | | |
|---|---|---|
| 1 minor | 2 major | 3 minor |
| 4 major | 5 minor | 6 major |
| 7 minor | 8 major | 9 Extra Slot |

Slot 9 is "Extra Slot": kind `minor`, `gsc_effect: extra_minor_slot`. EQUIP = 1 major + 1 minor, plus a second minor once slot 9 is researched.

## BO7 slot-layout evidence

Read from BO7's UI bytecode in `E:\zm_bo7\ui\bo7\rawfiles` (LuaJIT, names are FNV-1a 64 of the lowercase word; a hash constant is `04 00` + 8 bytes little-endian).

Proven:
- **9 slots, in one chain.** `AugmentResearchItemDetail` (`luafile_535a068452236b61.luac`) holds nine children `slot1` .. `slot9` (hashes `e68c6c6bb1eebfa0`, ..., `e68c746bb1eecd38`; `slot1` and `slot3` checked by hashing, the other seven are the same FNV series) and nine `progress1` .. `progress9` reveal masks (`32f0ce6fec43aeb5` = progress1, `32f0c76fec43a2d0` = progress6, `32f0c86fec43a483` = progress7, `32f0d56fec43ba9a` = progress8, `32f0d66fec43bc4d` = progress9). It reads `zm.frontend.augment_list.focused_item`, `current_augment_research`, `research_progress`.
- **Each slot is one widget** `AugmentResearchSlot` (`luafile_3d9f5d9864a0e007.luac`): `name`, `description`, `icon`, `is_unlocked`, states `locked` / `unlocked` / `equipped`, children `lockicon`, `unlockedicon`, `equippedicon`.
- **Major or minor is data, not layout.** `ZMAUGMENT` (`luafile_21d788a9821adfa.luac`) writes for every augment row `name, displayname, description, icon, type, is_unlocked, loot_id`, where `type` is `major` (`9ffbb43d0bae02ea`) or `minor` (`0c8b207e47ab22e6`). The rows come from a string table (columns read: `file`, `cols`, `inventory_item`, `cer_achievement_id`, `order`, `amount`, `augment_unlocks`) and are sorted by `order`.
- **Equip = major + minor + bonus minor.** The loadout fields are `majorAugment`, `minorAugment`, `bonusMinorAugment`. `AugmentListItemDetail` (`luafile_19469561b24ea3a0.luac`) shows three equip slots: `focused.major`, `focused.minor`, `focused.bonus` (`0665e983390bedb2`), each with `is_empty`, and has `majoraugmentslot` / `minoraugmentslot` children. So "Extra Slot" (slot 9) unlocks the bonus Minor.
- `poi_reg.log`: `challenges: unlock_augments 1`, `extra_major_augments 3`, `extra_minor_augments 3` (progression.cfg); `ZMAugmentResearchMenu built`; BO7's first perk row is `specialty_staminup`, loot 55403, `research_total=100%`. The log has no line that lists the nine slots.
- `E:\zm_bo7\data\bo7\localize\eng_ingame_zm.csv` has part of the names (Dasher, Free Faller, Hard Target; many rows came out empty) and some effect lines ("Increase Tactical Sprint duration.", "Sliding distance and speed are increased.").

Not in the dump:
- The string table with the per-item augment rows (`order`, `type`) was not exported (not among the 74 + 37 string tables), so the major/minor of each slot could not be read as data.

Inferred:
- Slots 1 to 6 follow the owner's Stamin-Up list against the Black Ops 6 classes: Hard Target (minor), Free Faller (major), Quarterback (minor), Stalker (major), Hot Foot (minor), Dasher (major). That is minor/major alternating.
- Slots 7 and 8 (Footwork, Guns Up) are taken as minor, major by the same alternation. This is not confirmed by data. If a screenshot shows otherwise, only the `kind` of slots 7 and 8 changes.
