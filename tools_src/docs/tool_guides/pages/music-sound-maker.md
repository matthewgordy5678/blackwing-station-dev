# Blackwing Music & Sound Maker
**Status:** Final — grounded in the registry entry and the tool's own help text at dev HEAD `b4b3578`.
**Tool:** `tools\sound_maker.pyw` · **Window:** Blackwing Music & Sound Maker · **Category:** content
**Registry:** `tools\registry\sound_maker.json`
**Source:** Registry sound_maker.json.

## What it is for
Pick the music and sounds for every BO7 moment — menu music, round start/end, game over, Easter egg songs, boss music, box / Pack-a-Punch stingers, perk jingles, power-ups — then convert, install and hook them in.

## When to use it
- A moment in the game needs its music or sound (menu, round start, boss, Pack-a-Punch, a perk jingle).
- You want to change the volume, trim or fade of a sound, or install a new one into Kronos Assets\Audio.

## Step by step
1. Open the Music & Sound Maker.
2. Pick the moment (menu music, round start/end, game over, Easter egg songs, boss music, box / Pack-a-Punch stingers, perk jingles, power-ups) and choose the sound from Blackwing's sounds.
3. Play it back. Set volume, trim and fade.
4. Convert to Ogg Opus and install into Kronos Assets\Audio, with a backup first. Install is refused while BO7 runs — close BO7 first.
5. Hook slots get a compile-checked GSC that stays OFF until its switch is on. The switch is the HOOKS button: hooks.json values.on = 1 turns a hook on; off means the file is absent.
6. What is written: kronos\Assets\Audio\bw_menu_music, kronos\Assets\Audio\bw_snd_*, kronos\mods\blackwing_menu\scripts\zm_blackwing_sounds.gsc, kronos\blackwing_sounds\hooks.json, data\sounds\installed.json.

## What good output looks like
The sound plays back correctly, the install completes with a backup, installed.json lists it, and the hook stays OFF until you turn it on.

## When it fails
- **Install is refused:** BO7 is running. Close BO7 and install again.
- **Conversion or preview fails:** ffmpeg + ffprobe must be on PATH to convert or preview. Ready Ogg Opus files are copied without ffmpeg — only conversion and preview need it.
- **The sound does not fit:** Kronos sound memory is nearly full (about 2 seconds free). New audio has to fit the budget — trim it, shorten it, or replace a sound instead of adding one.
- **The GSC check fails:** The hook GSC needs acts.exe for its check. Without it the check cannot run.

## What it does NOT do
- It does not add sound memory. Kronos sound memory is nearly full, so the budget — not the maker — decides what fits.
- It does not turn hooks on by itself. A hook stays OFF until its switch is on.

## Screenshot slot
> **[SCREENSHOT SLOT — to capture on the PC]**
> Window: Blackwing Music & Sound Maker window
> State to capture: a moment selected (for example menu music) with the sound loaded and volume / trim / fade controls visible
> Save as: `screenshots/music-sound-maker-01.png`
>
> No screenshot is included in this guide yet: there is no display in the
> offline build environment, so screenshots are never faked here. The PC
> operator captures this exact window and state — see
> [SCREENSHOT_CHECKLIST.md](../SCREENSHOT_CHECKLIST.md).

---
*Grounded in: Registry sound_maker.json. If the tool has changed since this page was written, its current file in `tools\registry\` is right, not this page.*
