# Map Test Tools
**Status:** Final — grounded in the registry entry and the tool's own help text at dev HEAD `b4b3578`.
**Tool:** `tools\map_test_tools.pyw` · **Window:** Blackwing Map Test Tools · **Category:** test
**Registry:** `tools\registry\map_test_tools.json`
**Source:** Registry map_test_tools.json + tools\map_test_tools.pyw docstring.

## What it is for
The 12-01 map tools in one window: one-button Test in BO7 (dry run first), wall piece checker, navmesh survey and fit, sound budget meter, and the imported map picker.

## When to use it
- You want to test one map: its walls, its navmesh fit, its sound budget, and a real BO7 run — without opening five tools.
- You want a wall piece check or a nav survey for a project.

## Step by step
1. Open Map Test Tools.
2. Pick the project at the top (Browse if you need to find it).
3. Test in BO7: press it for a dry run first. A real run asks before it starts, and uses bo7_test_runner make_plan / run (the same engine as the Auto Tester).
4. Wall pieces: check, build, read_results, apply. Apply is a dry run unless you tick it — the tick is what makes it real.
5. Navmesh: build the survey for the project, collect it, and check the fit.
6. Sound budget: scan, plan, check the meter.
7. Map pick: opens the imported map picker.
8. Long jobs run in a worker thread; watch the log box for output.

## What good output looks like
The log box shows each step finishing, the dry run prints its plan before any real run is offered, and the wall/nav/sound checks report pass or name what failed.

## When it fails
- **Apply changed nothing:** Apply is a dry run unless ticked. Tick it to apply for real — and only after the dry run looks right.
- **The log box is empty while a job runs:** Long jobs run in a worker thread. Wait for the log box — the window is not frozen, the job is still running.
- **A real test run is offered without a dry run:** That should not happen: Test in BO7 dry-runs first. If the dry run failed, fix what it names before you accept a real run.

## What it does NOT do
- Nothing here installs anything by itself except the real test run — which backs up and restores. Every other button is offline or staging only.
- It does not run BO7 by itself. BO7 + Kronos are only needed for a real test run.

## Screenshot slot
> **[SCREENSHOT SLOT — to capture on the PC]**
> Window: Blackwing Map Test Tools window
> State to capture: a project loaded, the five tool rows visible, and the log box showing a dry-run result
> Save as: `screenshots/map-test-tools-01.png`
>
> No screenshot is included in this guide yet: there is no display in the
> offline build environment, so screenshots are never faked here. The PC
> operator captures this exact window and state — see
> [SCREENSHOT_CHECKLIST.md](../SCREENSHOT_CHECKLIST.md).

---
*Grounded in: Registry map_test_tools.json + tools\map_test_tools.pyw docstring. If the tool has changed since this page was written, its current file in `tools\registry\` is right, not this page.*
