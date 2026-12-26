# Map packaging

The scripts that build the private BO7 map zips and the installer inside them (`install.ps1`, `report.ps1`).

No maps, pictures, models or game files are here: they stay private. `make.py` needs the Blackwing tools folder and the mods in a Kronos install; `mk_world.py`, `mk_hy.py` and `mk_all.py` write the other makers from it. The installer was tested against a stand-in folder (Toontown: 35 of 36, the one fail is a check for another map name). No package has been installed on a real second PC.
