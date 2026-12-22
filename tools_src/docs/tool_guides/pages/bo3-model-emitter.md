# BO3 Model Emitter (CLI)
**Status:** Final (12-02, written from the registry entry and the tool's own code; not clicked through in the window).
**Tool:** `tools\bo3_model_emit.py` · **Window:** none (command line) · **Category:** content
**Registry:** `tools\registry\bo3_model_emit.json` · **Tests:** `tools\tests\test_bw_target_emit.py`

## What it is for
Reads a `bw_models` folder (the model bundle our converter `model_convert.py` writes) and makes the text lists the BO3 Mod Tools need: the materials, the images and a list of model names.

## When to use it
- You converted models with our converter and want to set up their materials in BO3 without typing every line.

## Step by step
1. Open a terminal in the workbench folder. This tool has no window and no .exe; you type the command.
2. Do a dry run first (a run that only shows the plan): `py -3.12 tools\bo3_model_emit.py emit <bw_models folder>`. Nothing is written.
3. To do only some models add `--models name1,name2`.
4. When the plan looks right, run it again with `--write`. Files go to `<bw_models folder>\bo3_emit`, or where you say with `--out <folder>`.
5. Read `emit_report.md` first. It says what was left out and why.
6. Use `bw_materials.gdt` (material list), `images.csv` and `xmodel_refs.txt` (the model names to export) in the Mod Tools. `sound_aliases.csv` only has its header line, because these bundles carry no sounds.

## What good output looks like
It ends with exit code 0 and the files are in the output folder. `PARTIAL-UNPROVEN-SLOTS` in the report is normal: only the colour picture is written, the other picture types are listed for you to do by hand.

## When it fails
- **REFUSED MISSING_INPUT / BAD_INDEX / BAD_MODEL:** the folder is not a complete `bw_models` bundle. Make it again with the converter.
- **REFUSED MISSING_TEXTURE / MISSING_COLOUR:** a material has no colour picture. Add it, or use `--allow-untextured` to write that material without one.
- **REFUSED OUTPUT_EXISTS:** the files are already there. Add `--overwrite` if you really want to replace them.
- **REFUSED UNPROVEN_SLOT:** you used `--strict`. Leave it off to get the colour-only files plus the report.

## What it does NOT do
- It does not write the models themselves (no `.xmodel` files). Those must come from the BO3 Mod Tools exporter.
- It does not guess normal, specular or glow settings. They are reported as UNPROVEN and left out.
- It does not write map files or scripts, and it never touches BO7 or Kronos.

## Screenshot slot
> **[SCREENSHOT SLOT — to capture on the PC]**
> Window: Terminal window
> State to capture: a dry run of one bundle with the plan printed
> Save as: `screenshots/bo3-model-emitter-01.png`
