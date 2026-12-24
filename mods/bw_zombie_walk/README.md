# Blackwing zombie walk (version 3)

Our own maps have no BO7 walk mesh, so the map script carries every zombie on an invisible mover and BO7's zombie kept its standing pose: it slid.
This script holds the carried zombie in BO7's own scripted state and plays a walk, run, sprint or crawl loop of its own animation set at the speed it moves with. Close to a player the zombie is let go, so it hits as always.

- Needs `blackwing_own_maps`: without a map script that carries zombies (`bw_a_mv`) it does nothing.
- On our own maps it also switches the even mover on (`bw_zmv` 1) and BO7's damage for being outside its own map off.
- Console: `bw_zwalk` 0 = off.
- `zm_blackwing_ownhud.gsc` hides the quest text of the BO7 map underneath.

**Played** on The Giant on December 24, 2026 (offline match): zombies walked in every look at their feet, none stood still while moving. Other maps: not played with this version yet.
Compiled files are not here; compile the two scripts with acts, or let Kronos do it.
