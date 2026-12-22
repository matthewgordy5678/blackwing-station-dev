# Overnight test (all maps)
**Status:** Final — grounded in the registry entry and the tool's own help text at dev HEAD `b4b3578`.
**Tool:** `tools\auto_tester.pyw` · **Window:** Blackwing Auto Tester · **Category:** test
**Registry:** `tools\registry\overnight_tester.json`
**Source:** Registry overnight_tester.json.

## What it is for
Run the map pack self-test for every pack of the installed bundle, one after another overnight — one BO7 at a time — and wake up to a report with PASS / WARN / FAIL per map.

## When to use it
- You want every map tested overnight instead of one at a time by hand.
- You want the wall-pieces check run on every host as well (the walls plan).

## Step by step
1. Open the Auto Tester and pick the overnight_all_maps script (or wall_pieces_all_hosts for the wall plan).
2. Or run it from the command line: py -3.12 tools\bo7_test_runner.py --overnight [--dry-run] [--maps k1,k2] [--bundle B] [--plan maps|walls|both] [--hours 9] [--apply] [--no-resume].
3. Dry-run first to see the plan. Then start the real run before you leave the PC alone.
4. It runs one pack at a time, one BO7 at a time, with an idle / foreground / screen / remote gate, a time budget per map and overall. Security prompts are never touched. STOP or hold Esc for 2 seconds to stop it.
5. It resumes after a crash or a reboot — do not restart it by hand.
6. In the morning read data\autotest\reports\overnight_<date>.md (and .json): PASS / WARN / FAIL per map, plus a group-chat line.
7. To read a log after the fact without running anything: py -3.12 tools\overnight_tester.py --parse-log <poi_reg.log> — a read-only report.

## What good output looks like
The morning report lists every map with PASS / WARN / FAIL, and any FAIL names the map and the step. A crash or reboot mid-night shows as a resume, not a lost night.

## When it fails
- **A map FAILs:** Read its row in the morning report, then reproduce that one map with the Auto Tester's map pack test (dry run first) instead of re-running the whole night.
- **The run stopped and did not resume:** Check the report and the log: the resume only works if the run was started properly. A STOP (or Esc) is a deliberate stop — it does not resume.
- **A whole-bundle install is refused:** Each map is tested one at a time because the whole bundle would push the match over the 64-script Kronos cap. That refusal is the slot gate working.

## What it does NOT do
- It never touches security prompts, and it never runs two BO7s at once.
- It does not test a map that is not installed. Install the bundle (one map at a time) first.

## Screenshot slot
> **[SCREENSHOT SLOT — to capture on the PC]**
> Window: Blackwing Auto Tester window
> State to capture: the overnight_all_maps script selected with its plan shown, plus the morning report open beside it showing per-map PASS / WARN / FAIL
> Save as: `screenshots/overnight-tester-01.png`
>
> No screenshot is included in this guide yet: there is no display in the
> offline build environment, so screenshots are never faked here. The PC
> operator captures this exact window and state — see
> [SCREENSHOT_CHECKLIST.md](../SCREENSHOT_CHECKLIST.md).

---
*Grounded in: Registry overnight_tester.json. If the tool has changed since this page was written, its current file in `tools\registry\` is right, not this page.*
