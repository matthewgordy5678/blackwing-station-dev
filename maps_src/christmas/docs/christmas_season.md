# The "christmas" event season (for Map 4, Yuletide of the Dead, zm_yule_market)

Added 2026-11-22 on branch agent/yule_season. Shared script support only: Map 4's own build, sheets and generator
(`tools/map4_yule_rooms.py`, `map4/sheets`) are not in the repo yet (draft in the share's `proposed/christmas/`).

## What a season is

A sheet row (today: perks.json; the power-up gate reads the same field) may carry `"event_season"`. Before 11-22 the
scripts only knew `"thanksgiving"` and treated any tagged row as "on in November or in FEAST". Now the value counts:

| event_season | on when (scripts/zm/outbreak_autumn.gsc `season_on`) |
|---|---|
| `"thanksgiving"` | the FEAST mode, or November 2026 (UTC), as before. Never on the Christmas map. |
| `"christmas"` | always on the Christmas map (mapname `zm_yule_market`); on every other map 1 Dec 2026 to 6 Jan 2027 (UTC). |
| anything else | never on (the row is held back like an out-of-season one) |

Every gate that read `level.autumn_event_on` now asks `outbreak_autumn::off_season(row)`:
outbreak_perk_slots.gsc (tester ALL PERKS, the purchase refusal and its message), outbreak_fizz.gsc (Wunderfizz pool),
outbreak_custom_perks.gsc (Secret Sauce pool), outbreak_powerups_new.gsc, outbreak_selftest.gsc.
An off-season purchase says "<name> is a Christmas event perk: back in December." for a christmas row.
`level.autumn_event_on` (thanksgiving) and the new `level.yule_event_on` (christmas) keep the answers for tests.
The autumn props of the Thanksgiving event never stand on the Christmas map.

No generator change was needed: `tools/gen_gsc.py` writes `event_season` as any other text field.

## What Map 4 does with it

1. **Event perks.** In `tools/map4_yule_rooms.py`, where the six Thanksgiving event perks get their Yule names
   (`SEASON_YULE`), also set `r["event_season"] = "christmas"` (the draft keeps "thanksgiving" and says the season is
   a script change: it is done now). Then they sell at the Wunderfizz on the Christmas map all year, and nowhere else
   outside December. Leave `hud_group "yule event"` as the draft has it. Update the assert/comment there that says
   only "thanksgiving" exists.
2. **Any other Christmas-only row** (a power-up, a perk added later) gets `"event_season": "christmas"` in Map 4's
   sheet. The base sheets (`sheets/`) carry no christmas rows today, so Maps 1 to 3 play as
   before, also in December.
3. **New-feature switches default ON on the Christmas map** (owner 11-22: there ALL new Christmas features default
   ON; everywhere else they stay OFF). A Christmas feature's GSC asks
   `outbreak_autumn::feature_on("outbreak_<feature>")` instead of `GetDvarInt("outbreak_<feature>", 0)`.
   The dvar has three values: `0` = the map's default (ON on zm_yule_market, OFF elsewhere), `1` = ON, `2` = OFF.
   0 cannot mean OFF because the menu writes the row's default (0) the first time the row is shown, and `seta` keeps
   it for every map. The menu row passes `CoD.OutbreakSeasonSwitchOptions` (outbreak_switches.lua) as its options
   (5th field of a ROWS entry), e.g.
   `{ "NORTH STAR", "The North Star freeze ray build. ...", "NorthStar", "outbreak_north_star", CoD.OutbreakSeasonSwitchOptions }`.
   The older 11-21 switches keep their ON/OFF meaning (0 = OFF) and do not call `feature_on`.
   A later holiday map can set `level.season_features_default = true` in its own script before the features ask,
   instead of adding its name to `outbreak_autumn::map_default_on`.
4. **Map name.** The checks use the literal `"zm_yule_market"` (`YULE_MAP` in outbreak_autumn.gsc). If Map 4 is built
   with another name, change that one define.

## Risks to watch

- Map 4's `zone_strip.json` `text_swap` / `word_swap` (made Tue 11-24 from Map 3's) must never swap the quoted season
  ids `"thanksgiving"` / `"christmas"` or the map name `"zm_yule_market"` in the scripts' copy, or the gates break.
- Map 3 (Thanksgiving) is NOT forced into its season: from 1 Dec its six event perks leave its Wunderfizz, exactly as
  before this change. Owner's call if that map should keep them all year (a one-line `is_harvest_map` like
  `is_yule_map` in `event_on`).
- Untested (no builds or launches on this branch): needs a Map 1 load (in November: the six Thanksgiving perks
  still sell; tester ALL PERKS still gives them) and a Map 4 load once it exists.

## Touches on every map (job xmas_any, 11-22)

YULE SNOW, YULE GIFTS and YULE ROUND CALLS (menu mod, `outbreak_any_yule.gsc/.csc`, season switches
`outbreak_yule_snow` / `outbreak_yule_gifts` / `outbreak_yule_rounds`): docs/xmas_any.md.
