# Black Ops III specialists as BO7 operators

Our scripts that make Outrider, Seraph, Nomad, Reaper, Spectre, Firebreak and Blackjack from **your own** Black Ops III install, with their real default colours.
No game models, textures, sounds or finished packs are in this repository: every player makes them on his own PC.

Order (each only reads Black Ops III):

1. `unpack.py core_specialists`, `core_common`, `core_frontend`: opens the zones into a work folder (about 1.1 GB, private, delete it afterwards).
2. `tints.py` and `colours.py`, `getm.py`, `getm2.py`: the base colours and the colours of the default outfit, plus their masks.
3. (`own_character.py` of the December 25 tools or newer) `make.py 739 740 741 742 743 744 750`: the bodies (750 = Blackjack) and a picture of each. Uses `own_character.py` and `bake.py`.
4. `faces.py outrider seraph ...`: the small portraits for the menu.
5. `pack.py` (with `lock_retry.py`, which is here): two packs with the gun bone and every check of `bw_new_characters.py`.
6. `spikes.py`: the pack with the Gravity Spikes. First run `own_weapon.py add hero_gravityspikes_melee`.

The folders at the top of the files (`I:/Blackwing_Work/...`, `E:/...`, `C:/BO7 Kronos/...`) are the ones of our PC: change them to yours. The Custom FF Maker and the BO7 Linker are needed too (see `EXCLUDED.md`).

The menu rows (heroes 739 to 745) and the rows for Tempest, H.I.V.E., Ripper and Gravity Spikes are in `mods/`. A gun or body whose pack is not there is left out by itself.

State: checked offline. NOT yet played in BO7.

The compiled gun script in `mods/blackwing_bo3guns/scripts/compiled` is still the older one without these four guns: compile `zm_blackwing_bo3guns.gsc` yourself (`bw_gscc_build.py`).
