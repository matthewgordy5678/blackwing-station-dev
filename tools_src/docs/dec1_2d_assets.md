# HUD, perk-icon, and portrait ZIP review (2026-12-01)

## Integrated

- HUD Maker shares the perk-wall layout math in `tools/perk_wall.py` with the Lua reference: up to three rows, 70% scale after the high-count threshold, and a `+N more` tile for hidden entries. This improves the desktop preview and overlap checks; it does not change in-game Lua behavior.
- `data/hud/hud.json` now describes the wall behavior.
- `tools/perk_icons.py` and `tools/make_augment_icons.py` now stop on unknown vector symbols instead of silently drawing the `sparkles` fallback.
- `tools/perk_icon_check.py` and `tools/portrait_check.py` are read-only integrity reports.

## Run the checkers

Use the project Python environment or `py -3.12` from the workbench root.

```powershell
py -3.12 tools\perk_icon_check.py check `
  --images "C:\BO7 Kronos\cod25\kronos\mods\blackwing_menu\images" `
  --manifest "data\research\icons.json" `
  --lua "C:\BO7 Kronos\cod25\kronos\mods\blackwing_menu\lua\blackwing_perks_data_post.lua" `
  --tools "tools" `
  --json "$env:TEMP\blackwing_perk_icon_check.json"

py -3.12 tools\portrait_check.py check `
  --characters "data\characters\characters.json" `
  --heroes-lua "C:\BO7 Kronos\cod25\kronos\mods\blackwing_menu\lua\blackwing_heroes_data_post.lua" `
  --images "C:\BO7 Kronos\cod25\kronos\mods\blackwing_menu\images" `
  --json "$env:TEMP\blackwing_portrait_check.json"
```

Both checks report problems; neither changes files. The portrait check can identify missing/invalid portraits and stale generated hero Lua. Cassian, Jyn, and Poe still need square 256 px renders and visual/in-game confirmation. Rey's suggested sibling portrait change remains unapplied because the generated Lua must be rebuilt with any character-data edit.

## Deliberately not applied

- The ZIP's `perk_build.py` hard gate: the ZIP reports 25 generated badges over its size threshold. The existing files should be reviewed and corrected before a hard gate is wired into a release path.
- `perk_icon_check.py fix-badges --apply`: no live image files were resized.
- The Rey character JSON patch: no character data or generated Lua changed.
- In-game checks: the perk wall's three rows and `+72 more`, a fixed badge spot-check, and Rey's face tile remain PC-side checks.

This integration improves HUD preview parity and catches broken symbol/image records earlier. It does not affect the BO3-to-BO7 model-loader limitation.
