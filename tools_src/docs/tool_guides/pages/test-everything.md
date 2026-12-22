# Blackwing Test Everything
**Status:** Final (12-02, written from the registry entry and the tool's own code; not clicked through in the window).
**Tool:** `tools\test_everything.pyw` · **Window:** Blackwing Test Everything · **Category:** test
**Registry:** `tools\registry\test_everything.json` · **Tests:** `tools\tests\test_test_everything.py`

## What it is for
One button that checks all our mods, maps and tools and writes one report in green, yellow and red. It has offline tests (the game stays closed) and in-game tests (it starts BO7 and plays by itself).

## When to use it
- After a lot of changes, or before you share something.
- Overnight, when nobody uses the PC.

## Step by step
1. Open **Blackwing Test Everything** in the Blackwing Tools folder, or click it in the Blackwing Studio sidebar under **TEST**.
2. Start with **Offline only**. It runs the 10 offline tests: unit tests, script space, script compile, menu code, release and publishing checks, every tool window, the data files, the BO3 files and in-game readiness.
3. To run only some tests, tick them and press **Run selected**.
4. Wait until it is done and press **Open report**. Red is broken, yellow needs a look, green is fine.
5. Before in-game tests, press **In-game dry run**. It only shows what it would do.
6. For the real in-game tests close BO7, tick the ones you want and press **Run selected**. Leave the mouse and keyboard alone: it starts only after 2 minutes without input.
7. **Run all** and **Overnight + group chat** also include the in-game tests. Overnight tries a failed test again. At the end it adds one plain report to the group chat file: needs fixing, works in BO7, look at, not tested, and what each tool can do in BO7.
8. Stop at any time with **STOP**, or hold **Esc** for 2 seconds.
9. Optional: **WATCH** puts a matching test in a waiting list after a build or install. It is off at first.

## What good output looks like
The report is in `D:\zm_bo7_logs\testall_<date>\report.html`, with every row green or with a clear reason.

## When it fails
- **A run is going on. Press STOP first.:** only one run at a time. Wait, or press STOP.
- **gate closed: ...:** a safety rule is not met, for example BO7 is open or someone is using the PC. The text names it.
- **An in-game test waits or is skipped:** BO7 must be in front, the screen in landscape, and no remote session open.
- **No report in the group chat:** Google Drive must be running, and **Settings > Paths > Group chat file** must point to `group_chat.md`. Post it by hand: `py -3.12 tools	est_chat_report.py post`.
- **One test is red:** open the report and read that row first. It names the file or map.

## What it does NOT do
- The relic test opens a portal by itself and plays one short trial. It does not unlock a relic and does not test the save.
- It does not repair anything. It only tells you what is wrong.
- It does not click security prompts.
- It does not write into `kronos\mods` while BO7 runs. Test mode is on only during a run, and BO7 is closed after each in-game test.
- It does not prove a map is fun or looks right. Play it yourself too.
- Command line: `py -3.12 tools\test_everything_core.py --offline | --all [--overnight] | --suites a,b | --ingame-dry-run | --list`.

## Screenshot slot
> **[SCREENSHOT SLOT — to capture on the PC]**
> Window: Blackwing Test Everything
> State to capture: a finished offline run with its coloured results
> Save as: `screenshots/test-everything-01.png`
