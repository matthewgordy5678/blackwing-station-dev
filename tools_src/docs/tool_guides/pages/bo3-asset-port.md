# BO3 Asset Port
**Status:** Final — grounded in the registry entry and the tool's own help text at dev HEAD `b4b3578`.
**Tool:** `tools\bo3_asset_port.pyw` · **Window:** Blackwing BO3 Asset Port · **Category:** maps
**Registry:** `tools\registry\bo3_asset_port.json`
**Source:** Registry bo3_asset_port.json + tools\bo3_asset_port.pyw docstring.

## What it is for
Take any BO3 asset from Blackwing's maps and work out how it can appear in BO7: as a BO7 stand-in, as a Kronos texture-override test, as a source pack for a future real-model loader, or through the sound route.

## When to use it
- A BO3 map needs a prop, model or texture in BO7 and you need to know the honest answer for that asset.
- You want to test whether a Kronos texture override works for one asset before you commit to it.
- You want the .glb source pack for an asset, kept ready for a future supported loader.

## Step by step
1. Open the BO3 Asset Port window. It has four tabs.
2. One asset tab: type a BO3 name and read every path's answer for it — Path A BO7 stand-in (name, size, shape, colour, theme score and reason) per map table; Path B Kronos texture-override test; Path C source pack (.glb copies); Path D sound route.
3. Map table tab: the Harvest / Mustafar / Blackwing tables, one row per asset.
4. Texture test tab: stage, install, uninstall, or check the status of the Kronos texture-override test. Remember the status line: Kronos can swap images by NAME only.
5. Source pack tab: build the .glb copies for a future real-model loader.
6. The Map Maker calls the same logic through bo3_asset_port.port_asset(name), so an answer you see here is the answer the Map Maker uses.

## What good output looks like
The One asset tab gives a stand-in with a theme score and a reason, or says plainly which path applies. The texture test tab shows stage / install / status for the override.

## When it fails
- **Texture test refuses to install:** The install refuses while BO7 is running. Close BO7 first, then install.
- **An asset has no good stand-in:** That is a real answer, not a failure: Path A scores it low and says why. Use Path C (source pack) to keep it ready for a future loader, and do not force a bad stand-in onto the map.

## What it does NOT do
- It does not load BO3 models into BO7. Path C is only .glb copies kept for a future real-model loader — Kronos v1.42 cannot load new models.
- It does not replace stock BO7 models. A texture override swaps an image by name; it does not put a BO3 model in the game.

## Screenshot slot
> **[SCREENSHOT SLOT — to capture on the PC]**
> Window: Blackwing BO3 Asset Port window
> State to capture: One asset tab with a BO3 name typed in and its Path A stand-in answer visible, including theme score and reason
> Save as: `screenshots/bo3-asset-port-01.png`
>
> No screenshot is included in this guide yet: there is no display in the
> offline build environment, so screenshots are never faked here. The PC
> operator captures this exact window and state — see
> [SCREENSHOT_CHECKLIST.md](../SCREENSHOT_CHECKLIST.md).

---
*Grounded in: Registry bo3_asset_port.json + tools\bo3_asset_port.pyw docstring. If the tool has changed since this page was written, its current file in `tools\registry\` is right, not this page.*
