# Blackwing BO3 → BO7 Map Porting Guide (Easy Step-by-Step)

A plain-English guide to the 5 tools used to port or fix a Black Ops 3 Zombies map (models, solid floors/walls, collision tiles, and map script) in Black Ops 7 (Kronos).

---

## The 5 Tools (and What Each One Does)

1. **GrayWolf** *(the grabber)*
   - Pulls the 3D map shape (`.glb` / `.cast` models) and pictures (textures) out of your Black Ops 3 game so our tools can read them.
2. **`tools/bo3_solid_map.py`** *(the floor finder)*
   - Looks at your 3D map and figures out where the **solid floors, walls, and zombie walking paths** are, then saves them into a file called **`solid.json`**.
3. **`tools/own_map_collision_tiles.py`** *(the solid-ground maker)*
   - Takes `solid.json` and turns those floors and walls into real BO7 **collision tiles** (invisible solid blocks so you and zombies can walk on them without falling through).
4. **`tools/bo3_own_map.py`** *(the big all-in-one builder)*
   - Runs all the steps in order — puts the 3D building together, packs it into BO7 `.ff` files (using `bo7-linker.exe`), lifts the map high up in the sky (like `+4300` above Ashes so it doesn't crash into Ashes), and writes **`zm_blackwing_own_maps.gsc`** (the script that spawns the map, perk machines, doors, and zombies).
5. **Stock Mod Zones (`stock_mod_zones`)** *(the loader inside Kronos)*
   - Tells BO7 to load your custom `.ff` files when you start a match (and turns off the old BO7 ground under your map so it doesn't get in the way).

---

## How to Use Them Step-by-Step

### Step 1 — Open PowerShell in your tools folder
Click the Windows Start menu → type **PowerShell** → open it, then paste:

```powershell
cd "C:\BO7 Kronos\blackwing_bo7_prototype"
```

### Step 2 — See your maps

```powershell
py -3.12 tools\bo3_own_map.py list
```

This shows every BO3 map you have (like `zm_prototype` for Nacht, `zm_theater` for Kino, `zm_factory` for The Giant) and which steps are already done.

### Step 3 — Build or fix a map (the easy one-command way)

```powershell
py -3.12 tools\bo3_own_map.py zm_prototype --out E:\Blackwing_Temp\my_map
```

- That runs **everything** automatically and saves the finished files into `E:\Blackwing_Temp\my_map` (so it can't mess up your real game).
- Want to redo **just** the solid floors/collision after changing the height in `recipe.json`?
  ```powershell
  py -3.12 tools\bo3_own_map.py zm_prototype --step collision --out E:\Blackwing_Temp\my_map
  ```
- Want to redo **just** the game script (`zm_blackwing_own_maps.gsc`)?
  ```powershell
  py -3.12 tools\bo3_own_map.py zm_prototype --again script --out E:\Blackwing_Temp\my_map
  ```

### Step 4 — Or make collision for your own custom `.glb` map

1. Turn your `.glb` into `solid.json`:
   ```powershell
   py -3.12 tools\bo3_solid_map.py my_map.glb --start 0 0 60 --box -2000 -2000 -200 2000 2000 600 --out solid.json
   ```
   *(Put any spot you can stand on for `--start`, and the size of your map for `--box`.)*
2. Turn `solid.json` into BO7 solid collision tiles at the exact spot your map sits in BO7:
   ```powershell
   py -3.12 tools\own_map_collision_tiles.py solid.json --at 9167 2715 5096 --out E:\Blackwing_Temp\my_coll
   ```

### Step 5 — Put it in BO7 safely

1. **Close BO7 and KronosLauncher first** (super important!).
2. Copy the finished mod folder into `C:\BO7 Kronos\cod25\kronos\mods\`.
3. Turn it ON in Kronos Library (make sure `stock_mod_zones` is ON too).
4. Run this 1-second safety check before launching BO7:
   ```powershell
   py -3.12 tools\gsc_pool_check.py --quiet
   ```
   If it says **`OK`**, open BO7 and play!

---

### Prefer Point-and-Click Windows?
You can also double-click **`tools/map_maker.pyw`** (Map Maker) or **`tools/custom_ff_maker.pyw`** (Custom FF Maker) instead of typing commands.
