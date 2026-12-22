# Blackwing Studio Health
**Status:** Final (12-02, written from the registry entry and the tool's own code; not clicked through in the window).
**Tool:** `tools\studio_health.pyw` · **Window:** Blackwing Studio Health · **Category:** test
**Registry:** `tools\registry\studio_health.json` · **Tests:** `tools\tests\test_studio_health.py`

## What it is for
A quick check of the tools themselves. It looks for broken registry files (the small files that put a tool in the Studio list), missing files and Python typing errors. It only reads.

## When to use it
- A tool does not open, or is missing from the Studio sidebar.
- Tools were just changed or copied to another PC.

## Step by step
1. Open Blackwing Studio and click **Blackwing Studio Health** in the sidebar under **TEST**. There is no separate .exe or shortcut for it in the Blackwing Tools folder yet; from the workbench folder you can also run `py -3.12 tools\studio_health.pyw`.
2. It starts scanning by itself. Press **Scan all tools** to scan again.
3. Look at `registry_entries` and `source_files`: how many tools and code files it checked.
4. Look down the `entries` list. An empty `issues` list means that tool is fine.
5. Look at `syntax_errors` at the end. It should be empty.
6. **Save report** writes the result to a file you choose.

## What good output looks like
Every `issues` list is empty and `syntax_errors` is empty. `native_runtime_verified: false` is always there: it only reminds you that nothing was run in the game.

## When it fails
- **script / core / data / icon missing:** the named file is not where the registry says. Put it back, or have the registry entry corrected. Some entries write a description there instead of one file name; those are listed too, even if the tool works.
- **helper missing:** a helper file the tool needs is gone.
- **duplicate ID:** two registry files use the same id.
- **A file under syntax_errors:** that code file has a typing error. The message gives the place.

## What it does NOT do
- It does not repair anything.
- It does not open the tools or run their tests. Use Test Everything for that.
- It does not start or check BO7.
- Command line: `py -3.12 tools\studio_health.py [--output report.json]`. It ends with 1 if it found any problem.

## Screenshot slot
> **[SCREENSHOT SLOT — to capture on the PC]**
> Window: Blackwing Studio Health
> State to capture: a finished scan with the entry counts visible
> Save as: `screenshots/studio-health-01.png`

## Permanent upgrade tracker

The health report now includes an `upgrade_tracking` section for every registered tool and the separately packaged Studio application. It shows recorded improvements and pending integration, version, source-vs-EXE timestamp state, test evidence, build/smoke evidence, source and EXE Drive SHA-256 status, known bugs, responsible agent, and flags for rebuild/synchronization.

Use **Upgrade tracker + Drive SHA-256** to refresh a real EXE hash comparison against the configured Drive folder. This may take longer because all packaged EXEs are hashed. “Not recorded,” “unknown,” and “unverified” mean evidence is absent; they are not passes. Record test notes only after running them with `py -3.12 tools\tool_upgrade_tracker.py --record-test <tool_id> <passed|failed|partial|not_run> "<evidence summary>" --test-file <path>`.
