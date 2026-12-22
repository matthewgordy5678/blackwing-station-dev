# Blackwing Voice Maker
**Status:** Final — grounded in the registry entry and the tool's own help text at dev HEAD `b4b3578`.
**Tool:** `tools\voice_maker.pyw` · **Window:** Blackwing Voice Maker · **Category:** content
**Registry:** `tools\registry\voice_maker.json`
**Source:** Registry voice_maker.json.

## What it is for
Turn BO3 voice lines into BO7 operator voice packs: pick lines per hero, preview them, build the pack, and install it — with a sound-budget check (SAFE / RISKY / WILL CRASH) before every install.

## When to use it
- A hero needs BO3 voice lines in BO7.
- You want to build or reinstall an operator voice pack, or check the sound budget of the installed audio.

## Step by step
1. Open the Voice Maker.
2. Pick the lines per hero and preview them.
3. Build the pack. Building needs ffmpeg on PATH.
4. Before the install, it runs the sound budget check on the new pack files — SAFE, RISKY or WILL CRASH, counted net of the copy it replaces. If the verdict is not SAFE it asks you to confirm.
5. Install. Install is refused while BO7 runs — close BO7 first.
6. The Sound budget button shows the meter of the installed audio at any time.

## What good output looks like
The pack builds, the budget verdict is SAFE, the install completes, and the hero's lines play in the match.

## When it fails
- **Verdict WILL CRASH:** Do not install. Trim the pack or replace a bigger pack first — the verdict means the install would crash the game on sound memory.
- **Verdict RISKY:** It asks you to confirm. Only confirm if you accept the risk; otherwise trim the pack.
- **Install is refused:** BO7 is running. Close BO7 and install again.
- **Build fails:** Building needs ffmpeg on PATH. Install ffmpeg (or use the exe, which carries what it needs) and build again.

## What it does NOT do
- It does not add sound memory. The budget verdict is the limit — a pack that does not fit cannot be forced in.
- It does not load BO3 audio as new slots beyond the BO7 operator voice pack system.

## Screenshot slot
> **[SCREENSHOT SLOT — to capture on the PC]**
> Window: Blackwing Voice Maker window
> State to capture: a hero's lines listed with the preview controls and the sound-budget verdict (SAFE / RISKY / WILL CRASH) visible
> Save as: `screenshots/voice-maker-01.png`
>
> No screenshot is included in this guide yet: there is no display in the
> offline build environment, so screenshots are never faked here. The PC
> operator captures this exact window and state — see
> [SCREENSHOT_CHECKLIST.md](../SCREENSHOT_CHECKLIST.md).

---
*Grounded in: Registry voice_maker.json. If the tool has changed since this page was written, its current file in `tools\registry\` is right, not this page.*
