# External tools (tools\external_tools.py)

`tools\external_tools.py` finds third-party tools on this PC and uses them as **outside programs only**.
None of their code is copied, imported or shipped with Blackwing.

```
py -3.12 tools\external_tools.py status
py -3.12 tools\external_tools.py plan data\maps\imp_harvest_lf_v2.json
py -3.12 tools\external_tools.py exports [--root DIR]
py -3.12 tools\external_tools.py import <greyhound export folder> <map_key>
py -3.12 tools\external_tools.py open-greyhound
```

## PRIVATE USE ONLY

Game art exported with these tools (Greyhound / Cordycep exports, Aperion conversions, acts dumps) is
for **private use on the owner's PC**. Never publish it: not on Workshop, GitHub, Drive shares or in a
release zip. `tools\publish_safety.py` blocks `greyhound`, `cordycep`, `exported_files` and `xmodels`
folders, and `.cast`, `.semodel`, `.xmodel_bin`, `.obj`, `.dds` and similar files. The catalogs this module
writes (`data\prop_match\greyhound_catalog_<key>.json`) hold only names and sizes, and are marked `private_use_only`.

## Verified flag

`data\external_tools.json` holds `paths` (where a tool is, if auto-detect misses it) and `verified`.
Only the owner or the main-PC Claude sets `verified`, after checking the program. An unverified tool is
only reported, never started. `open_greyhound()` refuses until `verified.greyhound` is true, and
**Aperion is never executed** until it is verified. To detect a tool, the module reads the exe's version
resource and does not run the tool.

## Tools, credits, licences

| Tool | Use here | Credit / licence |
|---|---|---|
| Greyhound | GUI started for the user; its export folder is read | Scobalula and contributors, GPL-3.0. Used as an outside program only, no code copied |
| acts.exe | version reported (Kronos tools folder) | Atian COD Tools (ships with Kronos) |
| Cordycep | detect only | Scobalula, under its own licence |
| Aperion | detect only, never run until verified (default folder `D:\tools_downloads\aperion`) | Check its licence when it is installed |
| Blender 5.2 | detect + version | Blender Foundation, GPL |
| BO3 Mod Tools (linker / Radiant) | detect only | Activision / Treyarch Mod Tools EULA |

## BO3 port pipeline (`bo3_port_plan`)

1. Map Maker project (`data\maps\<key>.json`)
2. `tools\export_to_bo3.py <key>` writes a Radiant `.map` to `D:\zm_bo7_staging\bo3_export\<key>\`
3. Greyhound export of the original art (private use only)
4. Aperion converts it to `.xmodel_bin` / `.gdt` (only once Aperion is verified)
5. Radiant (BO3 Mod Tools): finish, compile and link

The idle and foreground safety in `tools\auto_tester_core.py` (input gate) is our own code. The idea is
credited to rehan-remade/universal-modder (MIT).
