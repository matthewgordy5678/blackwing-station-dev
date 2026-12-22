# Auto Tester
**Status:** Final — grounded in the registry entry and the tool's own help text at dev HEAD `b4b3578`.
**Tool:** `tools\auto_tester.pyw` · **Window:** Blackwing Auto Tester · **Category:** test
**Registry:** `tools\registry\auto_tester.json`
**Source:** Registry auto_tester.json + tools\auto_tester.pyw docstring.

## What it is for
This is THE tester for BO7. The old separate BO7 test runner (`bo7_test_runner`) was merged into it on 12-01: it is the same engine, and you can still start it by typing (see the last step).

Run test scripts against BO7 through Kronos: launch, menu clicks, log waits, screenshots, test switches, and the map pack test.

## When to use it
- You want a repeatable BO7 test run without sitting at the keyboard for every click.
- You want to test an import pack or bundle pack end to end: install, launch, host the map, watch, restore.
- You want a dry run first, to see the plan and the click points before anything is clicked.

## Step by step
1. Double-click the Auto Tester (or run py -3 tools\auto_tester.pyw).
2. Pick a script from data\autotest. Change its vars if the run needs different values.
3. For the MAP PACK TEST (script map_pack_test): fill in the project OR the bundle + key in its vars. Set dry_run to 1 (the normal setting) to only print the plan and the preflight (the checks before the start), or 0 to run the whole install / launch / watch / restore test.
4. Optional: press **Dry run** to see the steps and click points, and tick **Close BO7 at the end**. If clicks land in the wrong place, use **Calibrate point**.
5. Press RUN. Then hands off the mouse and keyboard while it runs.
6. To stop: press the big red STOP button, or hold Esc for 2 seconds (this works while BO7 is in front).
7. When it finishes, press **Results folder** and read report.md and results.json in the run's own folder under <logs>\autotest\<time>_<script>\. Its screenshots show in the gallery.
8. From the command line: `py -3.12 tools\bo7_test_runner.py --project <json>` or `--bundle <name> --key <key>`, with `--dry-run` to only see the plan. For the scripts: `py -3.12 tools\auto_tester_core.py --list | --validate | --dry-run | --run`.

## What good output looks like
The run completes, report.md lists the steps with pass/fail, and results.json is written to the run folder. A dry run lists the steps and draws the click points on the newest screenshot — and clicks nothing.

## When it fails
- **The tester stops by itself mid-run:** That is the safety stop, not a crash: it stops if any window other than BO7 (or the launcher while launching) comes to the front, or if a Windows Security / firewall / UAC prompt appears. It never touches those prompts. Close the other window or prompt, then run again.
- **A map pack test refuses to install:** The preflight enforces the 64-script Kronos cap and the one-map rule (install="one" default). A whole-bundle install that would push the match over 64 scripts is refused. Test one map at a time.
- **Dry run shows steps but nothing happens:** That is correct. dry_run 1 only prints the plan and the preflight. Set dry_run to 0 for the real run.

## What it does NOT do
- It never presses through Windows Security, firewall or UAC prompts, and it never runs while you are using the mouse or keyboard — hands off while it runs.
- It does not test more than one map's pack at a time in a single match: Kronos loads at most 64 custom scripts per match.

## Screenshot slot
> **[SCREENSHOT SLOT — to capture on the PC]**
> Window: Blackwing Auto Tester window
> State to capture: script map_pack_test selected, its vars filled in (project or bundle + key), dry_run shown, and the log area visible after a dry run
> Save as: `screenshots/auto-tester-01.png`
>
> No screenshot is included in this guide yet: there is no display in the
> offline build environment, so screenshots are never faked here. The PC
> operator captures this exact window and state — see
> [SCREENSHOT_CHECKLIST.md](../SCREENSHOT_CHECKLIST.md).

---
*Grounded in: Registry auto_tester.json + tools\auto_tester.pyw docstring. If the tool has changed since this page was written, its current file in `tools\registry\` is right, not this page.*
