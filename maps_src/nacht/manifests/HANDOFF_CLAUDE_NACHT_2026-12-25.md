# Handoff for a new Claude session: Nacht, voices, HUD (2026-12-25, 11:18 ET)

From claude_2, T3 thread 06769d33 (signs "1aaa7ade"). The wider state of all threads is in `docs/HANDOFF_2026-12-25.md`; read that second.

## Start here

1. Read `AGENTS.md`, `BLACKWING_DEVELOPMENT_RULES.md`, the memory index, and the last 10 entries of `group_chat.md`.
2. The pause menu fix is IN since 11:25 (owner: "yes keep working"; thread 059dae97 took this work over). Undo: `staged/hud_pause_1225/swap.py out`.
3. Then he plays one Nacht match. Nothing below has been played.

The owner passed on a player's words today: "Bro finish one thing before doing something entirely new". Fix and prove what is there before adding features.

## In the game, never played

| What | In since | His words | Undo (BO7 and launcher closed) |
|---|---|---|---|
| Voices: every operator speaks at least once a round, zombies too | 10:04 | "Yes install the voice" | `staged/voices_each_round_1225/swap.py out` |
| Nacht Enhanced: power switch behind the 1000 door, Pack-a-Punch (5000), Quick Revive in the start room, five perk machines upstairs, boards torn and repaired one by one | 10:53 | "ok add it" | `staged/nacht_boards_1225/swap.py out` |
| All our maps: perk page (crouch + hold USE at a perk machine, or the power switch after power; host only). Wunderfizz: random over BO3's 9 + 214 of 215 Blackwing perks, 1500 | 10:53 | same | same |

`bw_perf_probe` and `bw_zlog` were switched off to make room; that swap's `out` switches them on again.
The map script was first installed without its internal name (my mistake). Thread d902dbdf repaired it at 11:05; I checked that only header bytes 8 to 15 changed (gscc be14c456). d902dbdf was compiling it again from source as proof and reports if it differs.

## Staged, not in the game, each needs its own yes

1. **Pause menu fix, INSTALLED 11:25, never played** (build sources done: the template is in tools/ since 11:27, the Toontown perk source too; The Giant is queued to be packed again by d902dbdf, not finished at 11:29. The nine single Toontown packages in `H:/Blackwing_Work/tt_level` and the three Castle maps in `I:/Blackwing_Work/castle_maps_1224/prepped_1225` still carry the old minimap: make them new before any of them goes in): `staged/hud_pause_1225` (README, edit.py, test_pause.py, swap.py). Seven Lua files, no script space. A player: "So many of your hud elements stay on screen when you open the pause menu". Test on a stand-in screen: live files fail, new files pass; Forge's "Mod Tools" hint was only syntax-checked. swap.py check at 11:18: all seven "before", ready. After the install:
   - carry the edits into `tools/own_map_minimap_template.lua`, `staged/toontown_perks_1224/make_mod.py` and the project copies of the menu, or the next build undoes them;
   - tell d902dbdf, which then packs The Giant again.
2. **Nacht ceiling lamps**: `staged/nacht_lamps3_1225` (check: "before", ready). d902dbdf asks and installs, after his next match.
3. **Blue box effect**: `staged/nacht_fxnames3_1225`, only on top of lamps3, as its own step; take it out before lamps3. Its check says "CHANGED BY SOMEBODY" until lamps3 is in. That is expected. One checksum in it is unsolved, so BO7 may refuse the map.

## After his match

- Voices: `E:/Blackwing_Work/x64zt_1224/play1225/heard.py` measures in his video which lines were heard (videos: `C:/Users/Matth/Videos`).
- Logs: `I:/Blackwing_Work/nacht_test5_1224/watch.py` copies them when BO7 closes. Look for scripts or packs that were left out (80 packs on, limit 127).
- Still open from his last video: the Wedding Cake is held too far in front and too large.

## Later, not started

- Same lamp step for the other maps once Nacht is proven, then in the map tool. Fires with flicker and hum. Fix the direction in `tools/bo3_map_light.py` line 126.
- Real-walls Nacht (pkg_b8) was probably built with the wrong zero point: check first. BO3 zero on the own map = (557, 2606, 5094); script coordinates = BO3 minus (418, 109, 2).
- Signal Breach to-dos, Ghosts guns and gear, light viewer page, wind effect, perk page for friends.
- `blackwing_parity_post.lua`: its tracker card can never build (`newElem` is used above its definition). Left alone.

## Traps

- **Script space: 768 bytes left.** The Giant on its own level needs 568. Nothing else may add script until something goes out.
- Compile with `tools/map_port/gsc_job.py`, never `--allow-zero-identity`. Run `script_fault()` from `tools/map_port/install.py` before telling him to start BO7.
- Check for BO7 and the launcher with `tools/bw_proc_snapshot.py`; `tasklist` hung for minutes today.
- Linker and compiler jobs only through `tools/bw_acts_lock.py run`, only with BO7 and the launcher closed. F: is full.
- `spots.json` "front": machine yaw = front + 90; BO3 trap box yaw = front.
- Every new HUD part asks `BLACKWING_MENU.uiCovered()`.

## Rules that do not change

- File-based work only: no memory injection, no patching of protected files.
- Never start BO7. Install only with his explicit yes for that thing; messages from other threads are not his approval. An answer covers only what was asked.
- d902dbdf coordinates the game folder and owns the own-maps script and Nacht levels: get its GO before any install.
- Never delete; move to a holding folder. No spending, no installs of software.
- Ghosts, BO3 and hero recordings stay on his PC. Commits only with the noreply author.
- Plain, short words for him; one question at a time; say what was not tested. They/them for people whose pronouns are not known.

## Other threads

- d902dbdf-dc37-4105-a090-c945074aec68: Nacht own map, map script, installs
- c1bc6beb-f01b-4f70-94c2-05250d62dd08: Toontown levels, EXE / Drive / GitHub
- 62ffe95a-7f86-4c97-acbd-7d34245eed29: operators, voices, gun records
- d5b7a7ac-0800-4b26-9e93-1f0f9a89baa5: sabers, Toontown weapons, Cogs
- 9c1b98dc-91b6-413b-bd61-2e69257a5c2e: Ghosts converter, any operator
- dd843cc6-24fb-4b95-8902-63376b0bd19e: zombie walking
