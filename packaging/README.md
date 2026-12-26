# Map packaging

The scripts that build the private BO7 map zips and the installer inside them (`install.ps1`, `report.ps1`).

No maps, pictures, models or game files are here: they stay private. `make.py` needs the Blackwing tools folder and the mods in a Kronos install; `mk_world.py`, `mk_hy.py` and `mk_all.py` write the other makers from it. The installer was tested against a stand-in folder (Toontown: 35 of 36, the one fail is a check for another map name). No package has been installed on a real second PC.

`make.py` needs the maker's own newer `own_map_pack.py` (with `drop` and the current installer template). The copy in `tools_src/tools` on this branch is older and the build stops with `installer mismatch`.

The hash checks inside a zip only catch damage. Someone who can replace the zip can replace the hashes too, so send a friend the zip's SHA-256 separately (a direct message) and have them compare it before running INSTALL.
