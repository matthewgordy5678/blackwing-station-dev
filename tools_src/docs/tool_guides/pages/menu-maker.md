# Menu Maker
**Status:** Final (12-02, written from the registry entry and the tool's own code; not clicked through in the window).
**Tool:** `tools\menu_maker.pyw` · **Window:** Blackwing Menu Maker · **Category:** content
**Registry:** `tools\registry\menu_maker.json` · **Tests:** `tools\tests\test_menu_maker.py`

## What it is for
Changes our in-game F7 menu without code: the tabs, the order of the rows, the names, the colours, and your own rows. It also shows which rows are known to work.

## When to use it
- A tab is messy, or a row should be somewhere else or hidden.
- You want your own button or switch in the F7 menu.

## Step by step
1. Open **Blackwing Menu Maker** in the Blackwing Tools folder, or click it in the Blackwing Studio sidebar under **CONTENT**.
2. Leave **Target** on BO7 unless you want the menu for another game.
3. Left, **TABS**: click a tab. **Up** / **Down** move it, **+ Tab** makes a new one, **Hide this tab** hides it. Built-in tabs can be hidden but not removed.
4. Middle, **ROWS**: click a row. Move it up or down, or pick another tab and press **Move**. The status next to it says WORKS, BROKEN, NEEDS MOD, UNKNOWN or INFO.
5. Change the label and description, or tick **Hidden**. To make your own row press **+ Custom row** and choose its kind (toggle, cycle, pick, button, info) and what it does: change a *dvar* (a game setting) or run a command.
6. Right: pick a colour preset or your own colours and look at the preview.
7. Press **1. Check**, then **2. Save & Build**. The layout is saved to `data\menu_layout.json` and the finished files go to `D:\zm_bo7_staging\menu_maker`. The game is not changed yet.
8. To put it in the game: close BO7 and run `py -3.12 tools\menu_maker_core.py install` in the workbench folder. It makes a backup first.
9. Optional: **World Selector** shows a globe with your map catalogue. It is a preview only and cannot start a map.

## What good output looks like
The check shows no errors, and the build says the files are staged (ready in the staging folder).

## When it fails
- **not staged yet ... Save & Build first:** press 2. Save & Build before you run the install command.
- **The install refuses because BO7 is running:** close BO7 completely and run it again.
- **A file is locked:** another tool or session is editing it. Wait and try again.
- **Tabs do not fit:** the F7 strip has room for 6 tabs. Hide or join some.
- **It asks for lupa:** install the Python package `lupa` for Python 3.12. The tool uses it to run the menu code for the check.

## What it does NOT do
- It does not install by itself. Save & Build only prepares the files.
- It does not fix a row marked BROKEN. It can only hide it.
- It does not lose the saved menu with **Reset to built-in menu** until you save again.
- It does not test other games. BO3 files go to `D:\zm_bo7_staging\bo3_export\menu`; menus for games not installed here are UNVERIFIED.

## Screenshot slot
> **[SCREENSHOT SLOT — to capture on the PC]**
> Window: Blackwing Menu Maker
> State to capture: a tab selected, its rows with status marks, and the preview on the right
> Save as: `screenshots/menu-maker-01.png`
