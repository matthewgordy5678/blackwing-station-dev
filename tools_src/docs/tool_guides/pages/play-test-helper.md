# Blackwing Play Test Helper
**Status:** Final (12-02). Checked against real match logs from 12-01, not yet used during a live match.
**Tool:** `tools\playtest_helper.pyw` · **Window:** Blackwing Play Test Helper · **Category:** test
**Registry:** `tools\registry\playtest_helper.json` · **Tests:** `tools\tests\test_playtest_core.py`

## What it is for
To find out if a map really works. While you play, it reads BO7's log and fills in half of the checklist. You answer the other half.

## Step by step
1. Pick the map. The steps to start it are at the top.
2. Play. Leave the window open on another screen; it updates every 3 seconds.
3. On the right, answer **Yes**, **No** or leave **Not checked**. Write a note if something was odd.
4. **Save result** keeps it. **Copy report** gives text you can paste to Claude.
5. **Open old log...** checks a match you already played.

## What the words mean
- **PASS:** the log proves it worked. **FAIL:** the log proves it did not.
- **WARN:** it worked, but something is odd.
- **NOT SEEN:** the log says nothing about it. That is not a pass.

The big line says **WORKS** only when nothing failed, everything was seen and you answered every question. With test mode on it says **NOT A REAL TEST**.

## What it does NOT do
- It never starts, clicks or changes BO7.
- It cannot see the screen. If something looks wrong, you have to say so.
- New maps are added in `data\playtest\checklists.json`.
