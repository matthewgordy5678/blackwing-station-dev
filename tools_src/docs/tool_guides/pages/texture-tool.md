# Blackwing Texture Tool
**Status:** Updated (12-03, code and focused tests verified; desktop controls not manually clicked through).
**Tool:** `tools\texture_tool.pyw` · **Window:** Blackwing Texture Tool · **Category:** maps
**Registry:** `tools\registry\texture_tool.json` · **Tests:** `tools\tests\test_texture_tool.py`

## What it is for
Gets pictures ready for a game: the right size, the right names, the missing extra pictures, and for BO3 the GDT file (the list that tells the Mod Tools which pictures make a material).

## When to use it
- You downloaded a material and want it in BO3, World at War or Black Ops 1.
- Pictures are too big, or the names do not fit.
- You want to know how close a map is to BO3's limit of 512 HUD (on-screen) pictures.

## Step by step
1. Open **Blackwing Texture Tool** in the Blackwing Tools folder, or click it in the Blackwing Studio sidebar under **MAPS**.
2. Press **Add files** or **Add folder**.
3. Look at the role of each picture (colour, normal, gloss and so on). *Normal* is the bump picture, *gloss* is how shiny it is. Wrong role? Right-click the row and change it.
4. Choose the **Target**. **Max size** shows the recommended size: 2048 for BO3, 1024 for WaW and BO1.
5. Type a **Name prefix** and, for BO3, a **GDT name**.
6. Press **Check**. It writes nothing and shows what is wrong.
7. Choose where the result goes: an **output folder**, the **library**, or **replace**. The library also needs source and licence.
8. Press **Process + GDT**, then **Open output**.
9. For BO3: copy the pictures into your project's texture folder and the `.gdt` into `source_data`. Then open APE (the Mod Tools' asset editor) once, so it sees them.
10. **HUD budget (512)** counts the HUD pictures of a map. **Rename copies** only makes copies with better names.
11. **BO7 asset names** searches a local GrayWolf `.gwi` index for existing indexed image, material, model or animation names. A hit means index membership only; it does not prove a zone loads in a match or that a world texture can be replaced.
12. **Camo pack…** copies selected PNG, DDS or TGA files into a checksummed `Camos` package. The main image preview is a 2D preview; no weapon/character model preview is provided.
13. **Install camo pack…** first shows a read-only conflict plan. If the existing `Kronos\Assets\Camos` directory exists and BO7 is closed, an explicit confirmation installs supported files after backing up name conflicts. **Restore camo pack…** restores saved originals only when installed files still match their recorded hashes; post-install edits are left untouched.

## What good output looks like
The check has no errors, and the output folder has one set of pictures per material plus the `.gdt` file.

## When it fails
- **no colour map:** every material needs a main picture. Name it with `_c`, `albedo` or `diffuse`, or set its role to colour.
- **pick an output folder:** choose where the files should go.
- **refusing to overwrite an original:** the output folder is the same as the source. Pick another one.
- **cannot read ...:** save the picture as PNG or TGA and add it again.
- **Bumps look inside out:** change **Normal in** (OpenGL or DirectX style) and process again.

## What it does NOT do
- It does not put world textures into BO7. The BO7 target is only for flat menu pictures.
- Camo packs are separate from image replacement. The local Kronos profile lists PNG/DDS/TGA under `Assets\Camos`, but this does not prove a specific custom camo name or slot works in a live match. Character and environment camo use are unverified. The current configured local `Assets\Camos` destination was not present when checked, so installation is unavailable until that supported folder exists.
- Preparing a camo package is not installation or in-game verification. No game launch was performed.
- It does not copy files into your BO3 project. You do that step.
- It does not touch your originals unless you choose **replace**. Then they are first copied to `_texture_tool_backup\<time>\`.
- It does not test WaW or BO1 output: those games are not installed here, so it is UNVERIFIED.
- Command line: `py -3.12 tools\texture_core.py check | process | budget`.

## Screenshot slot
> **[SCREENSHOT SLOT — to capture on the PC]**
> Window: Blackwing Texture Tool
> State to capture: one material with its pictures and roles, the Check result visible
> Save as: `screenshots/texture-tool-01.png`
