# Power-Up Maker
**Status:** Final (12-01, checked against the merged tool).
**Tool:** `tools\powerup_maker.pyw` (window) + `tools\powerup_maker.py` (CLI + core) · **Window:** Blackwing Power-Up Maker · **Category:** content
**Registry:** `tools\registry\powerup_maker.json` · **Data:** `data\powerups\powerups.json` · **Tests:** `py -3.12 -m unittest tools/tests/test_powerup_maker.py`

## What it is for
Set how often each power-up drops (Max Ammo, Nuke, Insta-Kill ...) and the Star Wars themed drops (Rebel Supply Drop, Force Push, Sith Lightning, Jedi Reflex), then build the BO7 script for main Claude to install.

## When to use it
- You want different drop rates, or a themed drop to favour other power-ups.
- You want the power-up script rebuilt after a table change.

## Step by step
1. Open **Blackwing Power-Up Maker**. The stock pool and the four Star Wars drops are listed with their rates.
2. Double-click a rate (or **Edit rate...**) and type a new one (0 to 1, steps of 0.001).
3. Press **Validate**: every pool must add up to exactly 1.000.
4. Press **Save table** (it validates first, then writes `data\powerups\powerups.json`).
5. Target **BO7** + **Build for target**: stages `zm_blackwing_powerups.gsc` and `INSTALL.txt` in `D:\zm_bo7_staging\powerups`, compiled with acts (GetZero must be 0). Tick the pool check to also bundle it in a sandbox and check the Kronos script pool (a few minutes).
6. Target **BO3** + **Build for target**: writes the table and a reference list to `D:\zm_bo7_staging\bo3_export\powerups` (data only).

CLI: `py -3.12 tools\powerup_maker.py list | validate | emit [--target bo7|bo3] [--out DIR] | stage [--out DIR] [--pool]`

## What good output looks like
`Table OK: 10 stock, 4 Star Wars drops`, then `compile: OK (... bytes, GetZero 0)` and `Staged to ... - OK`.

## When it fails
- **"rates sum to 0.950, not 1.0"**: fix the pool until it adds up to 1.000.
- **"not a multiple of 0.001"**: use at most three decimals.
- **"stock id ... is not one of the 10 repo-proven stock power-up ids"**: only the 10 stock BO7 ids can drop.
- **compile FAILED**: the log shows the acts message; nothing is installed.

## What it does NOT do
- It never writes into `kronos\mods`. Main Claude installs the staged GSC into the existing `zm_bwb_makers2` bundle (no new script slot).
- In game the script is OFF until dvar `bw_powerups 1`, and nothing calls the drop functions yet: it is a library for a later caller.
- Themed drops always drop a stock power-up; there is no custom Force Push / lightning effect.
- No BO3 script or GDT (no proven BO3 power-up format).

## Screenshot slot
> **[SCREENSHOT SLOT - to capture on the PC]**
> Window: Blackwing Power-Up Maker
> State to capture: table listed, Validate OK in the log
> Save as: `screenshots/power-up-maker-01.png`
