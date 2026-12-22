# Log Doctor
**Status:** Final — grounded in the registry entry and the tool's own help text at dev HEAD `b4b3578`.
**Tool:** `tools\log_doctor.pyw` · **Window:** Blackwing Log Doctor · **Category:** test
**Registry:** `tools\registry\log_doctor.json`
**Source:** Registry log_doctor.json.

## What it is for
Read BO7's poi_reg.log and explain it in plain English: a session summary, ranked problems with a cause, the responsible file and a fix, self-test and perk-test tables, and a diff against the previous session.

## When to use it
- A match crashed, misbehaved or ended oddly and you want to know why.
- You want a plain-English report of a session to send to Claude or ChatGPT.
- You want to compare this session with the previous one.

## Step by step
1. Open the Log Doctor.
2. Point it at BO7's poi_reg.log, or pick an old log from the logs folder. From the command line: log_doctor.pyw --report <log|live> [--json] [--out file] (add --prev <log> or --no-diff).
3. Read the session summary first: which mods and menus ran, which matches happened, and how it ended.
4. Work down the ranked problems. Each one gives a cause, the responsible file, and a fix.
5. Check the self-test / perk-test tables, and the diff against the previous session if you asked for one.
6. Press COPY REPORT to copy the whole report for Claude or ChatGPT.

## What good output looks like
The report reads in plain English, the session summary matches what actually happened, and each problem names its cause, file and fix. Exit code 0 means the log had no errors or crash; exit code 1 means errors or a crash were found (that is the report doing its job).

## When it fails
- **Exit code 2 — unreadable:** The log file could not be read. Pick a different log file, or use --report live for the current one.
- **The report names a file you do not recognise:** That is usually the point: the responsible file is often one you did not expect. Open the file it names before changing anything.
- **The diff looks empty:** Use --prev <log> to pick the previous session explicitly. Without it, the diff compares against whatever previous log it can find.

## What it does NOT do
- It does not fix anything by itself. It explains — you (or the tool it names) do the fixing.
- It does not launch BO7. It only reads logs BO7 already wrote.

## Screenshot slot
> **[SCREENSHOT SLOT — to capture on the PC]**
> Window: Blackwing Log Doctor window
> State to capture: a session summary with the ranked problems list, the top problem expanded to show cause, responsible file and fix
> Save as: `screenshots/log-doctor-01.png`
>
> No screenshot is included in this guide yet: there is no display in the
> offline build environment, so screenshots are never faked here. The PC
> operator captures this exact window and state — see
> [SCREENSHOT_CHECKLIST.md](../SCREENSHOT_CHECKLIST.md).

---
*Grounded in: Registry log_doctor.json. If the tool has changed since this page was written, its current file in `tools\registry\` is right, not this page.*
