"""mk_world.py: writes make_world.py = make.py for the big Toontown (all ten playgrounds, zm_bw_ttcc_world)."""
import re
s = open('make.py', encoding='utf-8').read()
def cut(a, b, new):
    global s
    i, j = s.index(a), s.index(b); s = s[:i] + new + s[j:]
cut("LEVEL = 'bw_own_level_ttcc_ttc'", "SKIP = {", """LEVEL = 'bw_own_level_ttcc_world'
MODS = [LEVEL, 'bw_own_ttcc_world_00', 'bw_own_ttcc_world_01', 'bw_own_ttcc_world_out', 'bw_net_ttcc_world', 'bw_toontown', 'bw_toontown_perks',
        'bw_own_guns2_toontown', 'bw_box_bo3', 'bw_box_light', 'blackwing_own_maps', 'blackwing_bo3guns', 'bw_guns_hud', 'bw_zombie_walk']
SOUNDS = ['bw_toontown', 'bw_toontown_music', 'bw_box', 'bw_guns']
STORE = ['blackwing_gun_moves']
""")
cut("README = '''", "def read(p):", """README = '''BIG TOONTOWN (all ten playgrounds) in Black Ops 7, Kronos - for friends only
Version: {ver}

NEEDS
  - Black Ops 7 with Kronos (made with v1.43)
  - The mod "Stock Mod Zones" {smz} or newer (made by someone else, not in this zip)
  - {gb} GB free disk space, and plenty of memory (about {mem} GB for BO7, an estimate)

INSTALL
  1. Extract the zip. Do not run anything from inside it.
  2. Close BO7 and KronosLauncher.
  3. Double-click INSTALL and wait for the green READY. It can switch your other mods off for this; press Enter for yes.

PLAY
  Start the launcher and the game. Zombies > Select Match > CUSTOM MAPS > Toontown. Private match only, never public.

TAKE IT OUT
  Close BO7 and the launcher, double-click REMOVE. Keep this folder until then.

WHAT TO KNOW
  - This zip and its installer have NOT been tried on another PC yet.
  - The maker played this map once, for about a minute: it loaded and there was no crash.
  - Known: dogs in the special rounds may get stuck; one building has a flat black doorway; some BO7 items
    (turret, missile drone) can be invisible; one short freeze was seen.

Please do not post this zip anywhere public: it is made from Toontown's and Black Ops' own files.
'''

FEEDBACK = '''Big Toontown, version {ver}. What broke, and where in the town were you:
'''


""")
for a, b in [('own_zm_ttcc_ttc', 'KEY'), ('bw_own_zm_ttcc_ttc_', 'bw_own_zm_ttcc_full_map_'), ("'Toontown_Central_BO7_", "'Big_Toontown_BO7_"),
             ('only Toontown Central, for friends', 'only Toontown, for friends'), ('Toontown Central', 'Toontown'), ('I:/Blackwing_Work/toontown_share', 'I:/Blackwing_Work/toontown_world_share')]:
    s = s.replace(a, b)
s = s.replace('KEY', 'own_zm_ttcc_full_map')
open('make_world.py', 'w', encoding='utf-8').write(s)
