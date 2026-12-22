"""map_port: the shared modules behind the one-click map tool (bw_one_click.py / bw_one_click.pyw).

env      folders, running programs, the owner's approval, safe file writing
gsc      the own-maps script: add a map, take it out, check, compile
menu     map row, loading picture list, minimap row, mods.json
zones    zone packs: what a map needs, how much of BO7's room it takes
convert  BO3 export -> rooms, collision, walk points, script data (drives bw_uce.py and bo3_own_map.py)
gate     every check a map has to pass before it may be installed
packed   started from an EXE: hand over to the real tool in the tools folder
package  the staged result with checksums and the hand-over file
install  put it into Kronos, take it out again, receipts
pipeline the button
"""
