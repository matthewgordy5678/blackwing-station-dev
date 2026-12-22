# Blackwing Weapon Tool
**Status:** Final (12-22, new window; every page clicked through on a copy of the game, not yet tried in a match).
**Tool:** `tools\weapon_maker.pyw` · **Window:** Blackwing Weapon Tool (was: Blackwing Gun Tool, Weapon Maker) · **Category:** content
**Registry:** `tools\registry\weapon_maker.json`

## What it is for
Everything about guns in one window: put real BO3 guns in your game or take them out, turn BO3 guns into BO7 ones, and edit names, stats, Mystery Box, wall guns, Pack-a-Punch, rarity and the armory. It also replaces the **Mystery Box Maker** (that name opens this window on the Mystery Box tab).

## The pages
- **Armory:** every gun as a picture. Full colour = in your game, blue hologram = not yet. **View**, **Install**, **Update** and **Remove** are on each gun.
- **Workbench:** the editor for names, stats, box, walls, Pack-a-Punch and rarity (all tabs of the old Gun Tool).
- **Convert:** every gun of your own Black Ops 3 and its mods. **From a folder** takes a gun that somebody sent you.
- **History:** what this tool changed, with **Undo** for the newest change.
- **Settings:** blade colour, folders, and how much room each map has left for models.

## Put a gun in your game
1. Close BO7.
2. Find the gun in the **Armory** and press **Install**. The tool says what else its pack brings, makes a backup and switches it on.
3. Start BO7. The gun is in the Mystery Box and on the class page.
4. Not what you wanted? **Remove**, or **History > Undo**.

## Make a new gun out of BO3
1. **Convert**, find the gun, press **Convert**. It lands in the Armory as *Not built yet*.
2. Press **Build** (BO7 closed, takes a few minutes, needs the owner's build approval to be open).
3. Press **Install**.

## Change names, stats, box and prices (Workbench)
1. Press **+ NEW WEAPON**, or click a gun and press **Duplicate**.
2. On the **Weapon** tab fill in the name, the BO7 gun it is based on, the stats and the effects.
3. Press **1. Check**. It tests the menu code and the game script without changing anything.
4. Press **2. Save & Build** (BO7 closed). It makes a backup first and copies the files only if every check passes.
5. **Test in game > Give it in the next match**, then play. **Show the last result** reads what happened.
6. **Mystery Box**, **Wall Guns**, **Pack-a-Punch**, **Rarity** and **Armory** have their OWN bar with Target, Check and Save & Build. Tick **Install** there.

## When it fails
- **Install says there is no room:** a map can hold 14 model packs. Switch other models off, or let the gun load on the other maps only; the tool offers that.
- **Save & Build is grey:** press 1. Check first. It stays grey if the check failed or nothing changed.
- **The compile check is skipped with a note:** `acts.exe` (the script compiler) is missing.
- **The gun does not show up in the match:** start a NEW match.

## What it does NOT do
- It does not play gun sounds: BO7 crashed with added sounds on 10 December, so they are left out.
- Own guns work for the host's class pick. Co-op is not tested.
- It never starts BO7 and changes nothing while BO7 runs.
- "In your game" means the files are in place and on. Only a match shows how a gun plays.

## Screenshot slot
> **[SCREENSHOT SLOT — to capture on the PC]**
> Window: Blackwing Weapon Tool
> State to capture: the Armory page with guns in full colour and as holograms
> Save as: `screenshots/weapon-maker-01.png`
