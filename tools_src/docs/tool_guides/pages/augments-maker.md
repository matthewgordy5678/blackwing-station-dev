# Blackwing Perk / Augment Maker
**Status:** Final (12-02, written from the registry entry and the tool's own code; not clicked through in the window).
**Tool:** `tools\perk_maker.pyw` · **Window:** Blackwing Perk - Augment Maker · **Category:** content
**Registry:** `tools\registry\perk_maker.json`

## What it is for
Make and change our perks, ammo mods and field upgrades, and their augments (the small upgrades you research for each one). It was called the **Perk Maker** and the **Augments Maker** before; `augments_maker.pyw` still opens the same window.

## When to use it
- You want a new perk, or a perk is too strong or too weak.
- You want to change an ammo mod, a field upgrade or their augments.
- You want to test one perk in BO7.

## Step by step
1. Open **Blackwing Perk - Augment Maker** in the Blackwing Tools folder, or click it in the Blackwing Studio sidebar under **CONTENT**.
2. Choose perks, ammo mods or field upgrades with the three buttons above the list.
3. Press **+ NEW PERK (step by step)** and answer the questions, or click one in the list and press **Duplicate**.
4. On the **Perk** tab (ammo mods and field upgrades: the **Item** tab) change the name, the text and the effect numbers.
5. On **Research (9 slots)** fill in the augments. On **Icon** choose or make the picture.
6. Press **1. Check**. It tests the menu code and the game script without changing the mod. Fix what it names.
7. Press **2. Save & Build**. It makes a backup first and copies the files into the mod only if every check passes. Close BO7 before you do this.
8. On **Test in game** turn the test on for that perk and start a NEW match.
9. No effect does what you want? **Request a new effect type** writes your idea down; the list is on the **Effect requests** tab.
10. For another game change **Target** first. BO3 files go to `D:\zm_bo7_staging\bo3_perks`.

## What good output looks like
Check is all OK, and the **Build log** names the backup folder and says the files were installed. The perk works in the next match.

## When it fails
- **The check names a perk:** fix that field. A bad perk is never copied into the mod.
- **The compile check is skipped with a note:** `acts.exe` (the script compiler) is missing. Install it.
- **The perk does not appear in the match:** turn its test on and start a new match. Building alone does not give it to you.
- **You built the wrong thing:** press **Undo last change** (it only remembers changes since you opened the window), then Check and Save & Build again. Every build also has its own backup folder.

## What it does NOT do
- It does not invent new kinds of effects. You can only use the ones the game script knows; ask for others with Request a new effect type.
- It does not place perk machines on a map. That is the Perk Machine Maker.
- It does not load models into BO7. Icons are pictures.
- It does not test other games. Files for games not installed here are UNVERIFIED.

## Screenshot slot
> **[SCREENSHOT SLOT — to capture on the PC]**
> Window: Blackwing Perk - Augment Maker
> State to capture: a perk selected with its fields filled in and the Check result visible
> Save as: `screenshots/augments-maker-01.png`
