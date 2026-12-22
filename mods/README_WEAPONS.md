# Blackwing BO3 Weapons Pack for BO7 (Kronos)

Includes our 3 original code/UI mods for the **87 BO3 Weapons** in BO7 Zombies:
- `mods/blackwing_bo3guns/` — `zm_blackwing_bo3guns.gsc` + compiled `zm_blackwing_bo3guns.gscc` (`436b` motion-track runtime)
- `mods/bw_class_guns/` — Loadout/Weapons tab selector (`bw_class_guns_post.lua` + 87 gun icons)
- `mods/bw_guns_hud/` — Custom BO3 weapon HUD icon & name display (`bw_guns_hud_post.lua`)

## Install
1. Copy `blackwing_bo3guns`, `bw_class_guns`, and `bw_guns_hud` into `cod25\kronos\mods\`.
2. Enable all three in `cod25\kronos\mods.json` (plus `blackwing_menu` for the **BO3 WEAPONS** lobby tab).
3. **3D BO3 Weapon Models (`.ff` zone):** Retail BO3 3D weapon `.ff` zones (`bw_own_theater_guns` / `bw_own_theater_guns2`) are built locally from your own BO3 install using `tools_src/` (`bo3_weapons_to_bo7.py` / `custom_ff_maker.pyw`) and served via `stock_mod_zones` (never redistributed as retail game binaries).
