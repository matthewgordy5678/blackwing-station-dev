# External Tool Bridges
**Status:** Final — grounded in the registry entry and the tool's own help text at dev HEAD `b4b3578`.
**Tool:** `tools\external_tools.py` · **Window:** Command line only — no window · **Category:** maps
**Registry:** `tools\registry\external_tools.json`
**Source:** Registry external_tools.json + tools\external_tools.py docstring.

## What it is for
Find third-party tools on this PC (Greyhound, acts, Cordycep, Aperion, Blender 5.2, BO3 mod tools) and use them as outside programs only — status, versions, verified flags, the Greyhound GUI, Greyhound export folders, and a BO3 port plan.

## When to use it
- You want to know which outside tools are installed on this PC and whether each one is verified.
- You have a Greyhound export folder and want its contents fed into the Prop Match catalog.
- You want a BO3 port plan for a Map Maker project.

## Step by step
1. Open a terminal in the workbench folder (`C:\BO7 Kronos\blackwing_bo7_prototype`).
2. Run: py -3.12 tools\external_tools.py status — lists each tool with found, path, version, verified flag and a note.
3. For a port plan: py -3.12 tools\external_tools.py plan data\maps\<project>.json.
4. To list Greyhound export folders: py -3.12 tools\external_tools.py exports [--root DIR].
5. To import one: py -3.12 tools\external_tools.py import <export folder> <map_key> — it writes data\prop_match\greyhound_catalog_<key>.json.
6. To open the Greyhound GUI: py -3.12 tools\external_tools.py open-greyhound — this needs the tool to be verified first.

## What good output looks like
status shows every tool with its version and verified flag. import writes the greyhound catalog JSON for the map key. The port plan lists its steps with a ready count.

## When it fails
- **A tool shows as not verified:** That is not an error. "Verified" comes only from data\external_tools.json, set by a human or the main-PC Claude — never by this module. A tool is only usable once a human has verified it on this PC.
- **open-greyhound refuses:** Greyhound needs to be verified first (see above). It will not open until then.
- **Aperion does nothing:** Aperion is never executed by this module — it is not verified on this PC yet.

## What it does NOT do
- It never copies, imports or bundles third-party code (Greyhound is GPL-3.0). It only finds the program, reads its version and settings, and starts its GUI when a human asked for it.
- Game art exported with these tools is for PRIVATE use on the owner's PC only. It is never published — publish_safety.py BLOCKs greyhound / cordycep folders and .cast / .semodel / .xmodel_bin / .obj / .dds files.

## Screenshot slot
> **[SCREENSHOT SLOT — to capture on the PC]**
> Window: Terminal window
> State to capture: py -3.12 tools\external_tools.py status output showing the tools table with found, version and verified columns
> Save as: `screenshots/external-tools-01.png`
>
> No screenshot is included in this guide yet: there is no display in the
> offline build environment, so screenshots are never faked here. The PC
> operator captures this exact window and state — see
> [SCREENSHOT_CHECKLIST.md](../SCREENSHOT_CHECKLIST.md).

---
*Grounded in: Registry external_tools.json + tools\external_tools.py docstring. If the tool has changed since this page was written, its current file in `tools\registry\` is right, not this page.*
