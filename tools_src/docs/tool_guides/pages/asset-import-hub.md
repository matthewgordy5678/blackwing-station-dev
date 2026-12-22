# Blackwing Asset Import Hub
**Status:** Final (12-02, written from the registry entry and the tool's own code; not clicked through in the window).
**Tool:** `tools\asset_hub.pyw` · **Window:** Blackwing Asset Import Hub · **Category:** maps
**Registry:** `tools\registry\asset_hub.json` · **Tests:** `tools\tests\test_asset_hub.py`

## What it is for
Bring models, pictures and sounds you ALREADY have on disk into one tidy library, converted for BO3, World at War and Black Ops 1. It keeps the source, the licence and the credits with every asset, so nothing private gets published by accident.

## When to use it
- You exported something yourself (Frosty, FModel, AssetRipper, Greyhound) or downloaded it (Sketchfab, Poly Haven, Quixel) and want it ready for a map.
- You want to look through the official Mod Tools raw folders (the loose files Treyarch shipped for modders).
- You want to find one of BO7's own models by name, colour or size for a look-alike.

## Step by step
1. Open **Blackwing Asset Import Hub** in the Blackwing Tools folder, or click it in the Blackwing Studio sidebar under **MAPS**.
2. On the **Import** tab set **Source** (where the files came from) and **Licence** (what you are allowed to do with them). For CC-BY also fill in **Author** and **URL**.
3. Press **Add folder...** or **Add files...**. Everything it can read shows up in the list.
4. Pick one row and press **Preview** to look at it before you convert it.
5. Under **Cleanup + targets** tick the games you want. The automatic settings for units and up direction are a good start. *LOD0* is the closest, most detailed version of a model; **Fit LOD0 to triangle budget** keeps it inside the game's limit.
6. Press **Import + convert selected** (or **Import all**). Files go to `D:\zm_bo7_staging\asset_library\<source>\<name>\` with an `asset_manifest.json`.
7. On the **Library** tab check the result. **Open folder** shows the files, **Rebuild credits + hash list** refreshes the credits, **Publish safety check** tells you if the entry may be shared.
8. **Older CoD** tab: **Find installs**, **Index raw folders**, then **Search**. **BO7 models** tab: search BO7's own model names; **Use in look-alike** adds the picked name to a look-alike profile.

## What good output looks like
The log prints `->` with the new folder, a check verdict and one status per game. The asset then shows in the Library tab with its licence.

## When it fails
- **CC-BY needs the author's name / web page:** fill in Author and URL. They go into CREDITS.txt.
- **FBX needs Blender (not found):** install Blender, or export the model as glTF or OBJ instead.
- **cannot read texture:** save the picture as PNG or TGA and add it again.
- **The model has no textures:** `.cast`, `.semodel` and `.xmodel_export` files are read as shape only. Use OBJ or glTF if you need the texture layout.

## What it does NOT do
- It does not rip files out of a game and does not download anything.
- It does not put new models into BO7. The BO7 target is only a placeholder in case Kronos ever adds model support.
- It does not let local-only assets be published: the publish safety check blocks them.
- It does not keep two versions: importing the same name from the same source again replaces that library folder.

## Screenshot slot
> **[SCREENSHOT SLOT — to capture on the PC]**
> Window: Blackwing Asset Import Hub
> State to capture: Import tab with one model in the list, source and licence set, preview visible
> Save as: `screenshots/asset-import-hub-01.png`
