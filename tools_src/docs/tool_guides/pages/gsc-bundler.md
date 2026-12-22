# Blackwing GSC Bundler
**Status:** Final — grounded in the registry entry and the tool's own help text at dev HEAD `b4b3578`.
**Tool:** `tools\gsc_bundler.pyw` · **Window:** Blackwing GSC Bundler · **Category:** release
**Registry:** `tools\registry\gsc_bundler.json`
**Source:** Registry gsc_bundler.json + tools\gsc_bundler.pyw docstring.

## What it is for
Pack Blackwing's GSC sources into a few bundle scripts so the match stays under Kronos's 64-custom-script limit — with a compile check, a backup, and a slot count that shows which scripts would not load.

## When to use it
- After you edit any GSC source in mods\blackwing_menu\gsc_src — press Build + install, every time.
- You want to know how many script slots are used and which scripts would be dropped.
- A match is behaving as if a script is missing (it may have been dropped for being over the cap).

## Step by step
1. Edit your GSC in mods\blackwing_menu\gsc_src — never in the built scripts folder directly.
2. Double-click the GSC Bundler (or run py -3 -I tools\gsc_bundle.py status | slots | stage | install).
3. Press Status first: look only, it shows the slot count.
4. Press Slot list to see every script and which ones would not load.
5. Press Build + install. It compiles every bundle with acts (0 GetZero required) and backs up first, then writes the scripts\zm_bwb_*.gsc bundles. It takes about a minute when a bundle changed.
6. Use Build only (stage) if you want the compiled bundles staged without installing them.

## What good output looks like
Status shows the slot count at or under 64, Build + install completes with 0 GetZero, and the bundles are written with a backup made first.

## When it fails
- **Slot count is OVER 64:** Kronos loads at most 64 custom scripts per match, and script 65+ is dropped without any log line. Bundle more sources together or remove scripts until the count is under the cap. Do not ship over the cap — the dropped script fails silently in-game.
- **Compile fails or GetZero is not 0:** Do not install. Fix the named GSC source (a literal 0 is the usual cause — write int("0") instead) and build again.
- **acts.exe is missing:** The bundler needs acts.exe (cod25\kronos\tools). Without it the compile check cannot run.

## What it does NOT do
- It does not raise the 64-script cap. Nothing can — the cap is Kronos's.
- It does not edit your GSC sources. It only packs what is already in gsc_src.

## Screenshot slot
> **[SCREENSHOT SLOT — to capture on the PC]**
> Window: Blackwing GSC Bundler window
> State to capture: after pressing Status, with the slot count and the bundle list visible in the text area
> Save as: `screenshots/gsc-bundler-01.png`
>
> No screenshot is included in this guide yet: there is no display in the
> offline build environment, so screenshots are never faked here. The PC
> operator captures this exact window and state — see
> [SCREENSHOT_CHECKLIST.md](../SCREENSHOT_CHECKLIST.md).

---
*Grounded in: Registry gsc_bundler.json + tools\gsc_bundler.pyw docstring. If the tool has changed since this page was written, its current file in `tools\registry\` is right, not this page.*
