# Effects & Lighting Maker
**Status:** Final (12-01, checked against the merged tool).
**Tool:** `tools\fx_lighting_maker.pyw` (window) + `tools\fx_plan.py` (core) over `tools\map_mood.py` · **Window:** Blackwing FX & Lighting Maker · **Category:** maps
**Registry:** `tools\registry\fx_lighting_maker.json` · **Data:** `data\map_moods.json`, plans in `data\fx_plans\` · **Tests:** `py -3.12 -m unittest tools/tests/test_fx_lighting_maker.py tools/tests/test_fx_lighting_maker_gui.py`

## What it is for
Pick a map's mood (lighting bank, visionset, sun colour and direction, post effects), sketch effect spots, lamps and an ambience sound as a plan, and preview it all without starting the game.

## When to use it
- You want to see which mood preset a map gets and what GSC it produces.
- You want to plan where fog, embers or lamps should go before anyone builds them.

## Step by step
1. Open **Blackwing FX & Lighting Maker**. It loads `tools\map_mood.py` and the real `data\map_moods.json` by itself.
2. **Mood preset** tab: type the map key (for example `imp_mustafar`) and pick a preset. Only bank / vision / sun / sundir / pfx are emitted; wish keys are shown but never emitted.
3. **Effects per spot**, **Lamps**, **Ambience sound** tabs: add rows (plan units on a sketch grid).
4. **Preview** tab: text summary, validation and the mood GSC, plus a diagram. **Validate plan** and **Refresh preview** update it; **Sample data** fills in an example.
5. **Save plan...** writes `data\fx_plans\<map key>.json`. **Export mood GSC...** (Target BO7) asks where to save and writes the `map_mood.gsc_for()` block. **Load plan...** opens a saved plan again.

## What good output looks like
`VALIDATION (0 error(s))` and a GSC block starting `// MOOD <preset>`. The sample mood compiles with GetZero 0 (checked by the tests).

## When it fails
- **"field ... is not proven"**: the preset holds a key map_mood.py does not emit.
- **"not GSC-safe"**: the map key would be renamed by map_mood; use lower case letters, digits, `_`.
- **"GSC preview refused"**: fix the validation errors first.

## What it does NOT do
- Spots, lamps and ambience are **plan only**: no GSC is written for them. The proven per-room fx / sound path is the preset's `amb` block in `data\map_moods.json` (map_mood.py), edited there.
- It never launches the game and never writes into the mod. Wiring the mood into a pack is map_import's job, as before.
- No BO3 export (BO3 lighting lives in Radiant).

## Screenshot slot
> **[SCREENSHOT SLOT - to capture on the PC]**
> Window: Blackwing FX & Lighting Maker
> State to capture: Preview tab with mustafar_lava_glow picked, GSC and diagram visible
> Save as: `screenshots/effects-lighting-maker-01.png`
