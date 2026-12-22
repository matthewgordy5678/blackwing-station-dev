# Blackwing Asset Browser
**Status:** Final — grounded in the registry entry and the tool's own help text at dev HEAD `b4b3578`.
**Tool:** `tools\asset_browser.pyw` · **Window:** Blackwing Asset Browser · **Category:** content
**Registry:** `tools\registry\asset_browser.json`
**Source:** Registry asset_browser.json + tools\asset_browser.pyw docstring.

## What it is for
Search every asset Blackwing knows about — BO7 bodies, props, AI types, FX, sounds, voice slots, materials, weapons, and Blackwing's own images and audio — with thumbnails and a proven-in-game flag.

## When to use it
- You need the exact name of a BO7 body, prop, sound, FX or voice slot to use in another maker.
- You want to check whether an asset is proven in-game before you rely on it.
- You want to see everywhere in the mod a name is already used before you reuse it.

## Step by step
1. Double-click the Asset Browser (or run py -3 tools\asset_browser.pyw). No commands are needed.
2. Type in the search box. Every word you type must match the name, label or a tag.
3. Pick a kind and/or a tag to narrow the list. Tick "Proven in game only" to see only things there is evidence for.
4. Switch to the Thumbnails tab to see images as a thumbnail grid.
5. Click a row to see its details on the right.
6. COPY NAME puts the asset's name on the clipboard. USED BY lists every line of the mod that uses the name. OPEN FOLDER shows the file.
7. If the list looks stale, press REBUILD INDEX. It re-reads all the dumps in about 2 seconds.

## What good output looks like
The row you need shows its details, COPY NAME gives you the exact name, and USED BY tells you where it is already used. The index rebuilds in about 2 seconds.

## When it fails
- **No results at all:** Loosen the search: fewer words, a broader kind, untick "Proven in game only". The search needs every word to match.
- **Thumbnails look plain or missing:** Pillow is optional for nicer thumbnails. The browser still works without it; install Pillow if you want the nicer grid.
- **A name you expected is not there:** Run REBUILD INDEX. The index only knows what the dumps contain; a name added since the last rebuild will not show until then.

## What it does NOT do
- It never changes the mod, never starts or touches a game, and never downloads anything. It is read-only.
- It does not load BO3 models into BO7. It only searches names Blackwing already knows.

## Screenshot slot
> **[SCREENSHOT SLOT — to capture on the PC]**
> Window: Blackwing Asset Browser window
> State to capture: a search typed in the box, results listed, one row selected with its details pane visible, Thumbnails tab also captured if you take a second shot
> Save as: `screenshots/asset-browser-01.png`
>
> No screenshot is included in this guide yet: there is no display in the
> offline build environment, so screenshots are never faked here. The PC
> operator captures this exact window and state — see
> [SCREENSHOT_CHECKLIST.md](../SCREENSHOT_CHECKLIST.md).

---
*Grounded in: Registry asset_browser.json + tools\asset_browser.pyw docstring. If the tool has changed since this page was written, its current file in `tools\registry\` is right, not this page.*
