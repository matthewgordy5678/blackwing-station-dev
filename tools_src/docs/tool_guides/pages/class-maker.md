# Class Maker
**Status:** Final (12-02, written from the registry entry and the tool's own code; not clicked through in the window).
**Tool:** `tools\class_maker.pyw` · **Window:** Blackwing Class Maker · **Category:** content
**Registry:** `tools\registry\class_maker.json` · **Tests:** `py -3.12 -m unittest tools/tests/test_class_maker.py`

## What it is for
Make your own classes (loadouts): two guns, grenades, perks, a field upgrade, an ammo mod, starting points and armor. One list works for BO7 and seven older Call of Duty games.

## When to use it
- You want players to start with a set you chose instead of the standard pistol.
- You want several classes that players can switch between when they spawn.

## Step by step
1. Open **Blackwing Class Maker** in the Blackwing Tools folder, or click it in the Blackwing Studio sidebar under **CONTENT**.
2. Press **New** under the list on the left. (**Copy** starts from an existing class.)
3. Type a **Name**, pick an **Icon**, then pick the **Primary** and **Secondary** gun. *Rarity* is for BO7 only.
4. Pick perks: our own perks are in the left box, the standard ones in the right box. Hold Ctrl to pick more than one.
5. Set the field upgrade, ammo mod, start points and armor plates. **Maps** decides where the class is allowed (all, only, except).
6. At the top choose **Class locks the starting loadout only** (first spawn) or **Refill on respawn** (every spawn). **Players pick at spawn** lets them change class with D-pad left for a few seconds.
7. Press **Save**, then **Check**. Fix every ERROR line.
8. Choose the **Target** game and press **Build target**. The BO7 build takes a few minutes. **Open output** shows the files in `D:\zm_bo7_staging\classes\<game>\`.
9. **Add rows to F7 menu** puts Class, Class Mode and Give Class Now into the MATCH SETUP tab of the menu layout. Rebuild the menu in the Menu Maker afterwards.

## What good output looks like
`CHECK: 0 errors`, then `bo7 OK` with an OK line for the script compile and the script space check. Each game's folder has its own files to copy.

## When it fails
- **gun ... is not in the Weapon Tool catalogue:** pick another gun, or add it in the Weapon Tool first.
- **no gun - players keep the start pistol:** only a warning. Pick a primary gun if you did not mean that.
- **more than 30 classes:** the F7 menu row has room for 30. Delete some.
- **menu layout is locked by ...:** another tool is editing the menu. Try again later.

## What it does NOT do
- It does not install anything into BO7. The files are only prepared; the README in the output folder says how they are installed, with BO7 closed.
- It does not change BO7 attachments. BO7 guns keep their standard ones.
- It does not promise grenades in BO7: that option is off at first because the BO7 names are UNVERIFIED.
- It does not test the other games. Scripts for games not installed on this PC are marked UNVERIFIED.

## Screenshot slot
> **[SCREENSHOT SLOT — to capture on the PC]**
> Window: Blackwing Class Maker
> State to capture: one class filled in, with the Check result in the log
> Save as: `screenshots/class-maker-01.png`
