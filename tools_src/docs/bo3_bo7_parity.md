# BO3 -> BO7 menu parity (Blackwing Station)

Owner goal (11-29): "I want everything in our menu to work on BO7 from BO3", placed inside BO7's own pages (no F-key menus).
Written 11-29 by the main pc helper BO3->BO7 PARITY. Nothing here was tested in game (no launch); "BUILT" = compiled / syntax-checked only.

Sources read: BO3 menu mod `companion_mod\zm_outbreak_menu` (ui\outbreak\frontend\*.lua tabs PLAY / HEROES / MODES / BOTS / PASS /
RANK / CLASSES / AUGMENTS / HOLOCRONS, ui\uieditor\outbreak_startmenu.lua Esc tabs, scripts\zm\outbreak_any_*.gsc), the map
scripts, sheets\mutators.json; BO7 mods in `C:\BO7 Kronos\cod25\kronos\mods\` (blackwing_menu lua + scripts, custom_perks,
cursed_reimagined, forge_tool, blackwing_rooms ...) and this prototype's RELEASE_NOTES_v2.md / TEST_CHECKLIST.md.

## Counts

| | count |
|---|---|
| BO3 menu features listed | **172** |
| WORKS in BO7 (ours or BO7's own page) | **64** |
| BUILT 11-29 by the PARITY helper (untested) | **15** |
| BUILT 11-29 by the PARITY 2 helper (untested, "P2") | **31** |
| PARTLY | **20** |
| MISSING | **21** |
| IMPOSSIBLE in Kronos BO7 (new models / BO3 stock maps / BO3-only / no over-head text) | **21** |

11-29 PARITY 2: every UNOWNED row is now BUILT (31) or judged impossible (NAMED ZOMBIES; HEALTH BARS on plain zombies),
except CHARACTER VOICES (10 h, audio work, not a menu row). See "What PARITY 2 built" below. The owner line below is
from before PARITY 2.

Owners of what is still PARTLY / MISSING: map layouts 15 rows (~50 h), nobody yet 35 rows (~118 h), Operators 6 (~16 h),
Augments 5 (~8 h), BO7 Settings rows 5 (~4.5 h), Select Match 3 (~23 h), weapons 2 (~5 h), battle pass 1 (~1 h).
Left on this helper's own builds: ~17 h (the other 21 holocrons, more tier rewards, the player half of FASTER EVERY KILL,
the last 9 BO3 round modifiers).

Owner short names in the table: BO7 = BO7's own page / nothing to do, PARITY = this helper, OPS = Operators agent,
AUG = Augments agent, MODES = Select Match (native modes) agent, PASS = battle pass agent, SETTINGS = BO7 Settings rows
(native pages) agent, QOL = zombie counter / point share agent, WPN = weapons agent, ROOMS = map layouts (blackwing_rooms),
UNOWNED = nobody yet (hours below).

## What was built 11-29 (new files only, no existing file changed)

| File | What |
|---|---|
| `kronos\mods\blackwing_menu\scripts\zm_blackwing_parity_holocrons.gsc` | CURSED HOLOCRON EFFECTS: until now a picked holocron (RelicSelectMenu / F7 / Settings set `outbreak_relic_<id>` = 1) did nothing. 18 of 39 now act (power_cell, ash, fracture, jawa_tax, blockade, hutt_debt, tusken, sith_wound, executor, mouse_droid, darksaber, starkiller, rancor, sith_eternal, vader_grip, burnt_pie, frostbite, full_belly). Tier rewards (3 holocron points a tier): points x1.5 / x2 / x2.5 / x3 / x3.5 / x4 / x4.5 (tiers 1/2/3/5/11/18/25), Max Ammo every round (T4), a free random perk (T7), insta-kill for the first 30 s of each round (T26). Publishes `bw_ph_speed_mult`, `bw_ph_nosprint`, `bw_ph_perk_cap`, `bw_ph_aug_off`, `bw_ph_maxhp_bonus` for the Augments agent. Off: `bw_holocron_fx 0`. |
| `kronos\mods\blackwing_menu\scripts\zm_blackwing_parity_modes.gsc` | MUTATORS (`bw_par_mutators`: CHAOS with 13 BO3 events every `bw_par_chaos_s`, FASTER EVERY KILL, both, RANDOM), ROUND MODIFIERS (`bw_par_roundmods` good / mixed / bad, 15 modifiers), EVENT MODE FEAST (`bw_par_event 1`: shared 75 meter, knife 3, gobble rounds x2, 1500 + full health + Max Ammo, +500 revive, top killer +1000), GUM GAME (`bw_par_gumgame`, Forge Tools' own gum slot calls), HOST TOOLS (`bw_par_doors` / `bw_par_power` one-shots, `bw_par_pu_round` power-up every round). |
| `kronos\mods\blackwing_menu\lua\blackwing_parity_post.lua` | `BLACKWING_PARITY.sections` (3 sections, 14 rows, the same `{name, dvar, desc, opts}` shape as `BLACKWING_MENU.ruleRows` / `BLACKWING_QOL.rows`) for the Settings agent; HUD block top right: CLOCK, SPEEDRUN TIMER with round splits, MODE TRACKER (FEAST meter, round modifier, mutators, holocron tier); COMPUTERS AT START (`bw_par_comp_start`, through the F7 menu's own `api.requestComputers`). |

Checks: `acts gscc -g bo7_19 -p pc` OK for both GSC files, `acts gscd -a` = 0 GetZero each; no .gscc placed in
scripts\compiled. Lua: lupa 5.1 syntax OK + mock run (14 rows / 3 sections, HUD lines drawn, 2 computers requested, no
new globals besides BLACKWING_PARITY). Only builtins / namespaces already used by linked BO7 scripts (rules, qol, perks,
custom_perks, Forge Tools).

Settings sections (for blackwing_native_pages_post.lua, read like BLACKWING_QOL.rows):
- BLACKWING STATION: MUTATORS, EVENTS & HOLOCRONS: Mutators, Chaos Every, Round Modifiers, Event Mode, Gum Game, Holocron Effects
- BLACKWING STATION: HUD EXTRAS: Clock, Speedrun Timer, Mode Tracker
- BLACKWING STATION: HOST TOOLS: Computers at Start, Open All Doors (in match), Power On (in match), Power-Up Every Round, Credits

Until the Settings agent adds them, every row works from the console too: e.g. `set bw_par_mutators 1`.

### Log lines to check (cod25\poi_reg.log)
- `gsc: link zm_blackwing_parity_holocrons.gsc -> 0` and `gsc: link zm_blackwing_parity_modes.gsc -> 0` (non-zero / missing = an unknown builtin in that file; the other file still works)
- `k1 mod: blackwing parity: loaded v1.0: 14 settings rows in 3 sections ...`
- `k1 mod: blackwing parity: match: mutators=.. roundmods=.. event=.. gumgame=.. holocron_fx=.. comp_start=.. | gsc modes=loaded holocrons=loaded` (`-` = that GSC did not start)
- `k1 mod: blackwing parity: gsc modes: hooked` / `round modifier: <id>` / `mutators 9 -> 2` / `gum pool <n>` / `doors opened` / `power on`
- `k1 mod: blackwing parity: gsc holocrons: hooked` / `round N ...` / `blockade: N boxes hidden`; `holocrons: <n> holocrons <p> pts tier <t> x<mult>`
- `k1 mod: blackwing parity: hud: built (top right)`; `clock: no os.date in this Lua ...` (then CLOCK shows nothing)
- `k1 mod: blackwing parity: computers at start: N of M after K requests`

### Quick test (owner, ~20 min)
1. MUTATORS = CHAOS, CHAOS EVERY = 15 S -> a gold "CHAOS: ..." line every 15 s.
2. ROUND MODIFIERS = MIXED -> "ROUND MODIFIER: ..." at each round start; top right "ROUND: <name>".
3. EVENT MODE = FEAST -> top right "FEAST n/75" rises with kills; at 75 "FEAST TIME!" + 1500.
4. Relics page: pick Kyber Fracture + Executor's Shadow -> body shots do nothing, headshots half damage; top right "HOLOCRONS 2 TIER 1 POINTS x1.5"; kills pay 1.5x.
5. GUM GAME = ON with an empty gum slot -> a gum appears at the next round.
6. HOST TOOLS in a match (pause > Settings): OPEN ALL DOORS -> OPEN NOW -> "EVERY DOOR IS OPEN"; POWER ON the same.
7. COMPUTERS AT START = 2 -> 2 computer teammates join when round 1 starts (Forge Tools on).

## What PARITY 2 built 11-29 (new files only, no existing file changed; nothing launched)

All in `C:\BO7 Kronos\cod25\kronos\mods\blackwing_menu\`. Twelve GSC files so one refused builtin only stops its own
file; all compile with `acts gscc -g bo7_19 -p pc` and `acts gscd -a` shows 0 GetZero each; every builtin / namespace is
one other linked Kronos mods already call (custom_perks, cursed_reimagined, forge_tool, phantom_menu, ours). No .gscc in
scripts\compiled. Lua: lupa 5.1 syntax + mock run (40 rows / 6 sections, HUD lines drawn, one-shots reset in the lobby,
season from os.date, only new global BLACKWING_PARITY2). zm_blackwing_computers.gsc was NOT edited (its own dvars are used).

| File | Rows (dvars) |
|---|---|
| `scripts\zm_blackwing_parity2_qol.gsc` | NUKE PAYS MORE `bw_p2_nuke`, MAX AMMO FILLS CLIPS `bw_p2_maxclip`, ZOMBIES AT ONCE `bw_p2_maxz` (zm_round_spawning pause at the cap), SPAWN DELAY `bw_p2_spawn` (level.var_7f3b57eeced54ded hook, chained like phantom_menu), BOX + PACK PRICES `bw_p2_prices` (level.get_pap_cost_override chained; box = refund / charge again after the spin), POWER-UPS BY GAME `bw_p2_puset` (powerup_dropped + str_powerup) |
| `scripts\zm_blackwing_parity2_dmgnum.gsc` | DAMAGE NUMBERS `bw_p2_dmgnum` (BO7's own mp_agent_damage::display_damage_number) |
| `scripts\zm_blackwing_parity2_comp.gsc` | COMPUTER SKILL `bw_p2_cskill`, ORDER buttons `bw_p2_order`, COMPUTERS BUY DOORS `bw_p2_cdoors`, BOT TEXT `bw_p2_bottext`, TESTER: COMPUTERS GOD MODE `bw_p2_cgod` |
| `scripts\zm_blackwing_parity2_luck.gsc` | LUCKY DOORS `bw_p2_lucky` (doorbuy_bought), GAMBLE POWER-UPS `bw_p2_gamble`, TRADE MY GUN `bw_p2_trade`, TEAM GOAL `bw_p2_goal`, TEAM ENDING `bw_p2_ending` |
| `scripts\zm_blackwing_parity2_rules.gsc` | CURSED ALTAR `bw_p2_altar`, CARRY-FORWARD RULES `bw_p2_carry`, TESTER: TARGET `bw_p2_ttarget`, GIVE POINTS `bw_p2_tpoints`, REFILL GUNS `bw_p2_tammo` |
| `scripts\zm_blackwing_parity2_turned.gsc` | TURNED `bw_p2_turned` |
| `scripts\zm_blackwing_parity2_checkpoint.gsc` | CHECKPOINTS `bw_p2_checkpoints` (player_laststand_pre_enter + self revive), TIME BOMB `bw_p2_timebomb` + `bw_p2_bomb_act` |
| `scripts\zm_blackwing_parity2_save.gsc` | SAVE EVERY ROUND `bw_p2_autosave`, SAVE NOW `bw_p2_save_now`, CONTINUE SAVED MATCH `bw_p2_continue` (kronos\bw_p2_save\match.json) |
| `scripts\zm_blackwing_parity2_tasks.gsc` + `..._marker.gsc` | SIDE TASKS `bw_p2_tasks`, START A TASK `bw_p2_task_go`, TASK CRATES `bw_p2_crates`, CLAIM CRATE `bw_p2_task_claim`; the marker file draws the objective icon |
| `scripts\zm_blackwing_parity2_perma.gsc` | PERMA-PERKS `bw_p2_perma` + SHOW `bw_p2_perma_show`, LOCKER `bw_p2_locker_put` / `bw_p2_locker_take` (kronos\bw_p2_perma, kronos\bw_p2_locker) |
| `scripts\zm_blackwing_parity2_events.gsc` | CHRISTMAS (YULE) `bw_p2_yule`, NEW YEAR `bw_p2_newyear`, NIGHTMARE `bw_p2_nightmare` (0 off / 1 on / 2 in season) |
| `lua\blackwing_parity2_post.lua` | `BLACKWING_PARITY2.sections` (6 sections, 40 rows, `{name, dvar, desc, opts}`; flat `.rows`, `.oneShots`), HUD lines top right under PARITY's (bw_p2_hud_turn / _night / _task / _goal / _bomb), bw_p2_season |

Settings sections for the SETTINGS agent: QUALITY OF LIFE II (7), COMPUTER ORDERS (5), ALTAR, LUCK & TEAM (10),
TURNED & SEASONAL EVENTS (4), CHECKPOINTS, TIME BOMB & SAVED MATCH (6), SIDE TASKS, PERMA-PERKS & LOCKER (8).

Text over zombies: DAMAGE NUMBERS work through BO7's own widget (the game places the number). HEALTH BARS and NAMED
ZOMBIES are not buildable now: Kronos Lua has no world-to-screen call, and the objective builtins the mods use can show an
icon over a spot (objective_icon / objective_position) but no text or progress. Only an icon marker would be possible.

### Log lines to check (cod25\poi_reg.log)
- `gsc: link zm_blackwing_parity2_<name>.gsc -> 0` for qol, dmgnum, comp, luck, rules, turned, checkpoint, save, tasks,
  marker, perma, events (non-zero / missing = that file refused a builtin; the others still run)
- `k1 mod: blackwing parity2: loaded v1.0: 40 settings rows in 6 sections (BLACKWING_PARITY2.sections)`
- `k1 mod: blackwing parity2: match: nuke=.. maxclip=.. ... | gsc qol=loaded dmgnum=loaded comp=loaded ...` (`-` = that GSC did not start)
- `k1 mod: blackwing parity2: gsc <name>: <step>`, e.g. `gsc qol: cap 12: spawning paused at 12`, `gsc qol: nuke paid 1600`,
  `gsc qol: power-up swapped (n): -> nuke`, `gsc qol: box 950 -> half`, `gsc qol: pap price hooked (1)`,
  `gsc dmgnum: n numbers shown`, `gsc comp: skill 2 -> JEDI MASTER`, `gsc comp: doors opened n`, `gsc luck: lucky door n (depth d)`,
  `gsc rules: altar sealed: n holocrons`, `gsc turned: turned n`, `gsc checkpoint: checkpoint saved, round n` /
  `restored cp round n`, `gsc save: saved (auto) round n, p players` / `continued round n doors d`, `gsc tasks: task CULL need 15` /
  `task done (n)`, `gsc marker: marker placed <id>`, `gsc perma: store perma=1 locker=...` / `earned hs`, `gsc events: midnight round ...`
- `k1 mod: blackwing parity2: season: 'yule'` (or `season: no os.date ...`), `hud: built (top right, under PARITY)`

### Quick test (owner, ~30 min; console `set` works for every row)
1. `bw_p2_nuke 1` + `bw_p2_maxclip 1`: grab a Nuke with many zombies up (+100 each), a Max Ammo (magazines full).
2. `bw_p2_maxz 8`: never more than 8 zombies up; `bw_p2_spawn 2`: they pour in.
3. `bw_p2_prices 1`: a box spin gives half back; PaP costs half. `bw_p2_puset 1`: only WaW power-ups drop.
4. `bw_p2_dmgnum 1`: numbers over hit zombies (two numbers = BO7 shows its own: set it back to 0).
5. Computers (Forge Tools on): `bw_p2_cskill 2`, `bw_p2_order 2` (they hold), `bw_p2_order 4` at a door, `bw_p2_cdoors 1`.
6. `bw_p2_lucky 1` and buy a door; `bw_p2_gamble 1`; `bw_p2_goal 4` + `bw_p2_ending 0`; with 2 players `bw_p2_trade 1`.
7. `bw_p2_turned 2`: let zombies hit you (INFECTION top right); at 100 "YOU HAVE TURNED".
8. `bw_p2_checkpoints 1`, go down solo -> self revive -> the round restarts. `bw_p2_timebomb 1`, `bw_p2_bomb_act 1` then `2`.
9. `bw_p2_autosave 1` to round 3, quit; `bw_p2_continue 1`, the same map again -> round 3, doors, guns back.
10. `bw_p2_task_go 1` (marker + TASK line), `bw_p2_crates 1`; `bw_p2_perma 1` + `bw_p2_perma_show 1`; `bw_p2_locker_put 1`.
11. `bw_p2_yule 1` / `bw_p2_newyear 1` (round 5 midnight) / `bw_p2_nightmare 1` (BATTERY top right).

### Still missing after PARITY 2 (hours)
- CHARACTER VOICES from each game: 10 h (audio, not a menu row; nobody owns it).
- Plain-zombie HEALTH BARS / NAMED ZOMBIES: impossible until a world-to-screen call or an objective text builtin is found
  (2 h if someone wants an icon-only version: an objective icon over the last-hit zombie).
- Parts left out of the P2 builds (~14 h): ZOMBIES AT ONCE above BO7's own cap (impossible); the computers' "go buy perks"
  order and Essence for computers (impossible: the AI can't shop); LUCKY DOORS ambush spawns, wall gun and gum rewards (~2 h);
  TIME BOMB as a box item / tactical with slow-mo (~3 h, needs a tactical-slot API); CHECKPOINTS holding off Game Over
  without a self revive (~2 h, needs the end-game counter); NIGHTMARE real darkness, YULE snow, NEW YEAR fireworks (need a
  vision set / fx names: ~3 h); PERMA-PERKS BOARDS + FLOPPER (no BO7 hook); CONTINUE saving computers + a Select Match
  card for it (~2 h); a terminal prop for SIDE TASKS (~1 h); CURSED ALTAR as a placed prop (~1 h).
- Everything above is untested in game: allow ~6 h of fixes after the first test.

## The table

### PLAY tab

| # | Feature | BO3 location | BO7 status | BO7 place | Owner | Hours left |
|---|---|---|---|---|---|---|
| 1 | CONTINUE (saved match: round, points, perks, guns, doors, power, computers) | PLAY / OutbreakStation | BUILT 11-29 P2 (untested) | Settings CHECKPOINTS, TIME BOMB & SAVED MATCH: SAVE EVERY ROUND / SAVE NOW / CONTINUE SAVED MATCH (kronos\bw_p2_save\match.json; round, power, doors, Essence, perks, guns + PaP) - computers not saved; no Select Match card | PARITY2 | 1 |
| 2 | OUR MAPS tiles (pick a map, Workshop link) | PLAY | WORKS | Select Match: BLACKWING STATION section | MODES | - |
| 3 | TEXTURE QUALITY | PLAY | WORKS | BO7 Settings > Graphics (native) | BO7 | - |
| 4 | PLAYERS 2-18 | PLAY | WORKS | Settings MATCH RULES: Lobby Max Players | SETTINGS | - |
| 5 | PERK ROTATION (machines move each N rounds) | PLAY | PARTLY | map layouts (random_perk_spawns moves them once on load) | ROOMS | 3 |
| 6 | PERK SWAP ON BUY | PLAY | MISSING | map layouts | ROOMS | 2 |
| 7 | TURNED (infection, turned players join the horde) | PLAY | BUILT 11-29 P2 (untested) | Settings TURNED & SEASONAL EVENTS: TURNED (infection meter top right; full = turned for the round: ignored by zombies, melee only x4) - no player zombie body in BO7 | PARITY2 | - |
| 8 | HYPERSPACE JUMP between rooms | PLAY | MISSING | map layouts | ROOMS | 4 |
| 9 | DAMAGE NUMBERS | PLAY | BUILT 11-29 P2 (untested) | Settings QUALITY OF LIFE II: DAMAGE NUMBERS through BO7's own widget mp_agent_damage::display_damage_number (no projection needed) | PARITY2 | - |
| 10 | HEALTH BARS over hit zombies | PLAY | PARTLY | BO7 bars on elites / HVTs only. Plain zombies: NOT buildable - no world-to-screen in Kronos Lua, no objective label/progress builtin (only icons) | - | - |
| 11 | SIDE TASKS (task terminal + reward chest) | PLAY | BUILT 11-29 P2 (untested) | Settings SIDE TASKS, PERMA-PERKS & LOCKER: SIDE TASKS + START A TASK (7 kinds, map marker; no terminal prop) | PARITY2 | - |
| 12 | ITEM DROPS (points, plates, grenades, self-revive, gum, ammo crate) | PLAY | WORKS | BO7 native drops + Settings MATCH RULES: Power-Up Drops | BO7 | - |
| 13 | CAMERA first / third person | PLAY | WORKS | Settings MATCH RULES: Camera View | SETTINGS | - |
| 14 | CHARACTER (OTHER MAPS) | PLAY | WORKS | Operators page era grid (every map) | OPS | - |
| 15 | HUD STYLE (11 styles) | PLAY | WORKS | BO7 HUD theme list (Kronos registerTheme) | BO7 | - |
| 16 | CLOCK | PLAY | BUILT 11-29 (untested) | Settings HUD EXTRAS: Clock (bw_par_clock) - needs os.date in Kronos Lua; logs once if missing | PARITY | - |
| 17 | POWER-UPS by game (WaW / BO1 / BO2 / BO3 sets) | PLAY | BUILT 11-29 P2 (untested) | Settings QUALITY OF LIFE II: POWER-UPS BY GAME (drops outside the set swapped on powerup_dropped) | PARITY2 | - |
| 18 | GUM GAME (free random gum each round) | PLAY | BUILT 11-29 (untested) | Settings MUTATORS, EVENTS & HOLOCRONS: Gum Game | PARITY | - |
| 19 | GUM PACK (BO6-style 5-gum pack) | PLAY | WORKS | BO7 native GobbleGum pack (Loadout) | BO7 | - |
| 20 | GUM RARITIES | PLAY | WORKS | BO7 native gum rarities | BO7 | - |
| 21 | GUM LOADOUT / MY GUM PACK rows | PLAY | WORKS | BO7 native GobbleGum page | BO7 | - |
| 22 | MINIMAP allowed / off for everyone | PLAY | WORKS | BO7 Settings minimap (native) | BO7 | - |
| 23 | START: teams / together / alone | PLAY | MISSING | map layouts | ROOMS | 4 |
| 24 | DIFFICULTY (EASY..EXPERT, RANDOM) | PLAY | PARTLY | Settings MATCH RULES: Difficulty (4 of 6: no EXPERT box/wall rules, no RANDOM) | SETTINGS | 2 |
| 25 | ZOMBIES AT ONCE (12..56, HORDE) | PLAY | BUILT 11-29 P2 (untested) | Settings QUALITY OF LIFE II: ZOMBIES AT ONCE 8-24 (round spawner paused at the cap) - above BO7's own cap impossible | PARITY2 | - |
| 26 | START ROUND | PLAY | WORKS | Settings MATCH RULES: Start Round | SETTINGS | - |
| 27 | ZOMBIE SPEED | PLAY | WORKS | Settings MATCH RULES: Zombie Speed | SETTINGS | - |
| 28 | PERK LIMIT 4 / 6 / 8 / 10 | PLAY | MISSING | Augments / Settings | AUG | 2 |
| 29 | BOX + PACK PRICES (half / double) | PLAY | BUILT 11-29 P2 (untested) | Settings QUALITY OF LIFE II: BOX + PACK PRICES (PaP: get_pap_cost_override; box: refund / charge again after the spin) | PARITY2 | - |
| 30 | BOSS ATTACKS (boss console, any boss wave) | PLAY | PARTLY | Settings PARTY MODES: Spawn Boss / HVT | ROOMS | 4 |
| 31 | WALL GUNS pack (BO3/BO1/BO2/BO4/CW/Star Wars/random) | PLAY | PARTLY | Settings ARMORY: Star Wars guns in box + gauntlet | WPN | 3 |
| 32 | CREDITS | PLAY | BUILT 11-29 (untested) | Settings HOST TOOLS: Credits | PARITY | - |
| 33 | FIELD UPGRADE pick | PLAY | WORKS | Augments FIELD UPGRADES | AUG | - |
| 34 | TESTER: UNLOCK ALL | PLAY | WORKS | Kronos Debug tab: Unlock Everything | BO7 | - |
| 35 | TESTER: GOD MODE | PLAY | WORKS | Settings SANDBOX: God Mode | SETTINGS | - |
| 36 | TESTER: POINTS (900k) | PLAY | WORKS | Settings SANDBOX: Add Essence / Starting Points | SETTINGS | - |
| 37 | TESTER: ZOMBIE HEALTH % | PLAY | PARTLY | Settings SANDBOX: Weapon Damage Multiplier (the inverse) | SETTINGS | - |
| 38 | TESTER: MAX ZOMBIES ALIVE | PLAY | BUILT 11-29 P2 (untested) | = ZOMBIES AT ONCE | PARITY2 | - |
| 39 | TESTER: PLAYER HEALTH | PLAY | MISSING | Augments perks own max health | AUG | 1 |
| 40 | TESTER: POWER-UP ON ME (each round) | PLAY | BUILT 11-29 (untested) | Settings HOST TOOLS: Power-Up Every Round | PARITY | - |
| 41 | TESTER: TARGET (me / all players) | PLAY | BUILT 11-29 P2 (untested) | Settings ALTAR, LUCK & TEAM: TESTER: TARGET + GIVE POINTS + REFILL GUNS (God Mode / Infinite Ammo already hit everyone) | PARITY2 | - |
| 42 | TESTER: INFINITE AMMO | PLAY | WORKS | Settings SANDBOX: Infinite Ammo | SETTINGS | - |
| 43 | TESTER: JUMP TO ROUND | PLAY | WORKS | Settings SANDBOX: Jump to Round / Skip | SETTINGS | - |
| 44 | TESTER: OPEN ALL DOORS | PLAY | BUILT 11-29 (untested) | Settings HOST TOOLS: Open All Doors | PARITY | - |
| 45 | TESTER: POWER ON | PLAY | BUILT 11-29 (untested) | Settings HOST TOOLS: Power On | PARITY | - |
| 46 | TESTER: ALL PERKS / PERK UPGRADES | PLAY | WORKS | Settings ARMORY: Max Loadout + Augments levels | AUG | - |
| 47 | TESTER: FLAG RECORDER / ESC LIST | PLAY | IMPOSSIBLE | BO3 debug only | BO7 | - |

### MODES tab

| # | Feature | BO3 location | BO7 status | BO7 place | Owner | Hours left |
|---|---|---|---|---|---|---|
| 1 | MODE (Classic, Directed, Lockdown, Gun Game, Round Modifiers ... 20+) | MODES | PARTLY | Select Match: 4 Blackwing modes | MODES | 12 |
| 2 | EVENT MODE: FEAST (Thanksgiving) | MODES | BUILT 11-29 (untested) | Settings MUTATORS, EVENTS & HOLOCRONS: Event Mode | PARITY | - |
| 3 | EVENT MODE: NIGHTMARE (Halloween flashlight) | MODES | BUILT 11-29 P2 (untested) | Settings TURNED & SEASONAL EVENTS: NIGHTMARE (battery, slowed when flat, health drain alone) - no real darkness / flashlight API | PARITY2 | - |
| 4 | TEAMS (LOCKDOWN) split | MODES | MISSING | Select Match / map layouts | MODES | 3 |
| 5 | MUTATORS: CHAOS | MODES | BUILT 11-29 (untested) | Settings: Mutators (13 events) | PARITY | - |
| 6 | MUTATORS: FASTER EVERY KILL | MODES | BUILT 11-29 (untested) | Settings: Mutators (zombie side; player speed waits on the perks' speed sum) | PARITY | 1 |
| 7 | MUTATORS: SHARPSHOOTER | MODES | WORKS | Settings PARTY MODES: Sharpshooter | SETTINGS | - |
| 8 | HARDCORE | MODES | WORKS | Settings MATCH RULES | SETTINGS | - |
| 9 | VAMPIRE | MODES | WORKS | Settings MATCH RULES | SETTINGS | - |
| 10 | HEADSHOTS ONLY | MODES | WORKS | Settings MATCH RULES | SETTINGS | - |
| 11 | ENEMIES SHOOT (droids / troopers) | MODES | IMPOSSIBLE | no shooting droid AI or models in BO7 | BO7 | - |
| 12 | ROUND MODIFIERS MIX | MODES | BUILT 11-29 (untested) | Settings: Round Modifiers (15 modifiers) - BO3 had 24 + big events (boss fight, horde surge, fire zones); the rest need new hooks | PARITY | 2 |
| 13 | QOL: NUKE PAYS MORE | MODES | BUILT 11-29 P2 (untested) | Settings QUALITY OF LIFE II: NUKE PAYS MORE | PARITY2 | - |
| 14 | QOL: MAX AMMO FILLS CLIPS | MODES | BUILT 11-29 P2 (untested) | Settings QUALITY OF LIFE II: MAX AMMO FILLS CLIPS | PARITY2 | - |
| 15 | QOL: CARPENTER FIXES SHIELD | MODES | IMPOSSIBLE | no shields in BO7 Zombies | BO7 | - |
| 16 | QOL: WONDER WEAPON FIX | MODES | IMPOSSIBLE | BO3 engine bug only | BO7 | - |
| 17 | QOL: NO SPAWN DELAY | MODES | BUILT 11-29 P2 (untested) | Settings QUALITY OF LIFE II: SPAWN DELAY (NONE = no spawn delay; round spawner hook) | PARITY2 | - |
| 18 | QOL: MAP TWEAKS (Ascension, Kino, Origins) | MODES | IMPOSSIBLE | BO3 stock maps | BO7 | - |
| 19 | NAMED ZOMBIES | MODES | IMPOSSIBLE | needs over-head text: no world-to-screen in Kronos Lua, no objective label builtin | - | - |
| 20 | HITMARKERS | MODES | WORKS | BO7 native hitmarkers | BO7 | - |
| 21 | CHECKPOINTS | MODES | BUILT 11-29 P2 (untested) | Settings CHECKPOINTS...: CHECKPOINTS (a wipe gives self revives, then the round restarts with the round-start loadouts) | PARITY2 | - |
| 22 | LUCKY DOORS (random reward on door buy) | MODES | BUILT 11-29 P2 (untested) | Settings ALTAR, LUCK & TEAM: LUCKY DOORS (doorbuy_bought hook, depth, price rise) - no ambush spawns, no wall gun / gum rewards | PARITY2 | - |
| 23 | SPEEDRUN TIMER | MODES | BUILT 11-29 (untested) | Settings HUD EXTRAS: Speedrun Timer | PARITY | - |
| 24 | AFTER ACTION REPORT / LAST MATCH | MODES | WORKS | BO7 native after-action report | BO7 | - |
| 25 | DAILY + WEEKLY CHALLENGES, XP TOKENS | MODES | WORKS | BO7 native challenges + XP tokens | BO7 | - |
| 26 | CAMO CHALLENGES / mastery | MODES | WORKS | BO7 native camos | BO7 | - |
| 27 | PERMA-PERKS | MODES | BUILT 11-29 P2 (untested) | Settings SIDE TASKS, PERMA-PERKS & LOCKER: PERMA-PERKS (5 of 7: HEADSHOTS, QUICK REVIVE, CASH BACK, JUGGERNOG, INSTA-KILL; host saved in kronos\bw_p2_perma) - BOARDS / FLOPPER impossible | PARITY2 | - |
| 28 | WEAPONS LOCKER | MODES | BUILT 11-29 P2 (untested) | Settings SIDE TASKS, PERMA-PERKS & LOCKER: LOCKER PUT IN / TAKE OUT (host, kronos\bw_p2_locker) | PARITY2 | - |
| 29 | REAL EGG STEPS / MAP STEPS markers (yellow + red) | MODES | MISSING | map layouts | ROOMS | 10 |
| 30 | BOSS TRIGGER (full egg / power + doors) | MODES | MISSING | map layouts | ROOMS | 1 |
| 31 | BOSS HEALTH BAR | MODES | WORKS | BO7 native boss bar | BO7 | - |
| 32 | PERK LIMIT 99 / 150 (ours) | MODES | WORKS | no cap in BO7 for our perks | AUG | - |
| 33 | ZOMBIE COUNTER | MODES | WORKS | Settings QUALITY OF LIFE | QOL | - |
| 34 | STARTING POINTS | MODES | WORKS | Settings MATCH RULES: Starting Points Bonus | SETTINGS | - |
| 35 | NEW AMMO MODS | MODES | WORKS | Augments AMMO MODS | AUG | - |
| 36 | S.A.M. TRIALS (BO7) | MODES | WORKS | BO7 native + PARTY MODES | BO7 | - |
| 37 | MISSING STOCK PERKS stall | MODES | WORKS | BO7 machines + Wunderfizz | BO7 | - |
| 38 | MAP PERK BONUSES | MODES | IMPOSSIBLE | BO3 stock maps | BO7 | - |
| 39 | WORKSHOP STACK MODE / SAVE GUARD | MODES | IMPOSSIBLE | BO3 Workshop only | BO7 | - |
| 40 | WONDER WEAPON / SABER / MUSTAFAR OUTDOOR EGG STEPS | MODES | MISSING | map layouts | ROOMS | 6 |
| 41 | PURGE: COMMANDER HUNT | MODES | IMPOSSIBLE | needs the tactical droid AI | BO7 | - |
| 42 | YULE SNOW / GIFTS / ROUND CALLS (Christmas) | MODES | BUILT 11-29 P2 (untested) | Settings TURNED & SEASONAL EVENTS: CHRISTMAS (YULE): gift lines, round calls, gift power-ups every 5th round - no snow (no fx) | PARITY2 | - |
| 43 | KINO LADDER / CATWALK ZOMBIES | MODES | IMPOSSIBLE | BO3 Kino only | BO7 | - |
| 44 | NEW DOORS ON STOCK MAPS / WAW POWER + PAP | MODES | IMPOSSIBLE | BO3 stock maps | BO7 | - |
| 45 | TIME BOMB | MODES | BUILT 11-29 P2 (untested) | Settings CHECKPOINTS, TIME BOMB...: TIME BOMB + PLANT / DETONATE buttons (no box item / tactical slot, no slow-mo) | PARITY2 | - |
| 46 | DLC GUNS IN BOX | MODES | WORKS | BO7 box holds every gun | BO7 | - |
| 47 | WEAPON TRADING | MODES | BUILT 11-29 P2 (untested) | Settings ALTAR, LUCK & TEAM: TRADE MY GUN (GIVE / SWAP with the nearest teammate) | PARITY2 | - |
| 48 | MEDI GUN / MEAT HOOK | MODES | IMPOSSIBLE | new weapon assets (Kronos loads none) | BO7 | - |
| 49 | TABBED MAP SELECT | MODES | WORKS | Select Match sections | MODES | - |
| 50 | MUSTAFAR PERK MACHINES | MODES | MISSING | map layouts | ROOMS | 2 |
| 51 | WALL WEAPONS mix | MODES | MISSING | Armory | WPN | 2 |
| 52 | KNIFE ONLY | MODES | WORKS | Settings PARTY MODES | SETTINGS | - |
| 53 | KEEP PERKS WHEN REVIVED | MODES | WORKS | Settings MATCH RULES: Keep Perks on Down | SETTINGS | - |
| 54 | UNLIMITED SPRINT | MODES | MISSING | Augments (perk::giveperk specialty_unlimitedsprint?) | AUG | 1 |
| 55 | SOLO QUICK REVIVE UNLIMITED | MODES | MISSING | Augments | AUG | 2 |
| 56 | COMPUTERS BUY DOORS | MODES | BUILT 11-29 P2 (untested) | Settings COMPUTER ORDERS: COMPUTERS BUY DOORS (host pays / free) | PARITY2 | - |
| 57 | GUN GAME: ONE STEP DOWN | MODES | PARTLY | Gun Gauntlet (no step down on a down) | SETTINGS | 1 |
| 58 | REAPER PERKS (3 batches) / SLIP TRAIL / OLDER PERKS | MODES | WORKS | Augments PERK-A-COLAS (215) | AUG | - |
| 59 | NEW FIELD UPGRADES | MODES | WORKS | Augments FIELD UPGRADES | AUG | - |
| 60 | CURSED ALTAR (swap holocrons in match) | MODES | BUILT 11-29 P2 (untested) | Settings ALTAR, LUCK & TEAM: CURSED ALTAR (holocron rows live in rounds 1-2, sealed from 3, +15% Essence each) - no altar prop | PARITY2 | - |
| 61 | YODA TUNING | MODES | IMPOSSIBLE | BO3 body only | BO7 | - |
| 62 | CARRY-FORWARD RULES | MODES | BUILT 11-29 P2 (untested) | Settings ALTAR, LUCK & TEAM: CARRY-FORWARD RULES (level.carry_forward_on + the rule told at spawn) | PARITY2 | - |
| 63 | HERO ASSAULT | MODES | MISSING | Operators / hero abilities | OPS | 4 |
| 64 | OUR HUD STYLES ON ANY MAP | MODES | WORKS | Kronos HUD themes on every map | BO7 | - |
| 65 | HARVEST CURSES II | MODES | BUILT 11-29 (untested) | holocron kinds 11-13 (effects in the new holocron GSC) | PARITY | - |
| 66 | NEW YEAR FIREWORKS / MIDNIGHT ROUND / CHEER DROPS | MODES | BUILT 11-29 P2 (untested) | Settings TURNED & SEASONAL EVENTS: NEW YEAR (midnight round, cheer drops) - no fireworks (no fx) | PARITY2 | - |
| 67 | JET TROOPER JUMPS / BOSSES IN 2005 BODIES | MODES | IMPOSSIBLE | BO3 models | BO7 | - |
| 68 | CAPTURE THE HOLOCRON / HUNT (Battlefront modes) | MODES | MISSING | Select Match modes | MODES | 8 |
| 69 | REAPER GUMS | MODES | IMPOSSIBLE | new gum assets | BO7 | - |
| 70 | GUM PACK KEYS | MODES | WORKS | BO7 native gum keys | BO7 | - |
| 71 | HELD SABER | MODES | IMPOSSIBLE | no saber model | BO7 | - |
| 72 | EASTER EGG CREDIT + RECORDS | MODES | MISSING | map layouts | ROOMS | 2 |
| 73 | MULE KICK KEEPS THIRD GUN | MODES | MISSING | Augments | AUG | 2 |
| 74 | GAMBLE POWER-UP | MODES | BUILT 11-29 P2 (untested) | Settings ALTAR, LUCK & TEAM: GAMBLE POWER-UPS (1 grab in 4 rolls) | PARITY2 | - |
| 75 | SIGNATURE PERKS (per hero) | MODES | PARTLY | hero data has them; bw_hero_bond only | OPS | 4 |
| 76 | TASK CRATES | MODES | BUILT 11-29 P2 (untested) | Settings SIDE TASKS...: TASK CRATES + CLAIM CRATE | PARITY2 | - |
| 77 | GRUDGE WINCH | MODES | IMPOSSIBLE | BO3 asset | BO7 | - |
| 78 | BO7 WEAPONS / START WEAPON | MODES | WORKS | BO7 native | BO7 | - |
| 79 | EGG GUIDE CONTROLS / EGG PRACTICE MODE | MODES | MISSING | map layouts | ROOMS | 3 |
| 80 | TEAM ENDING + GOAL | MODES | BUILT 11-29 P2 (untested) | Settings ALTAR, LUCK & TEAM: TEAM GOAL + TEAM ENDING (level notify end_game) | PARITY2 | - |
| 81 | TESTER: GOD AND POINTS for computers | MODES | PARTLY | Settings COMPUTER ORDERS: TESTER: COMPUTERS GOD MODE built (P2, untested); points: BO7 computers have no Essence | PARITY2 | - |

### BOTS tab

| # | Feature | BO3 location | BO7 status | BO7 place | Owner | Hours left |
|---|---|---|---|---|---|---|
| 1 | COMPUTER TEAMMATES count at start | BOTS | BUILT 11-29 (untested) | Settings HOST TOOLS: Computers at Start | PARITY | - |
| 2 | Add / regroup / dismiss / arm / heal / kick computers | BOTS + Esc COMPUTERS | WORKS | Settings COMPUTER TEAMMATES | SETTINGS | - |
| 3 | ADD 5 COMPUTERS | Esc COMPUTERS | MISSING | Settings COMPUTER TEAMMATES | SETTINGS | 0.5 |
| 4 | COMPUTER SKILL (rookie / veteran / jedi master) | BOTS | BUILT 11-29 P2 (untested) | Settings COMPUTER ORDERS: COMPUTER SKILL (writes the brain's bw_comp_far / leash / revive_ms + damage x0.6/1/1.6, Jedi heal) | PARITY2 | - |
| 5 | ORDER KEYS (open door, follow, hold, revive me, buy perks) | BOTS | BUILT 11-29 P2 (untested) | Settings COMPUTER ORDERS: ORDER buttons FOLLOW / HOLD POSITION / REGROUP / OPEN THIS DOOR (revive is automatic; buy perks impossible: AI can't shop) | PARITY2 | - |
| 6 | BOT TEXT | BOTS | BUILT 11-29 P2 (untested) | Settings COMPUTER ORDERS: BOT TEXT (the brain's bw_bots_msg ring on screen) | PARITY2 | - |
| 7 | BOT LANGUAGE | BOTS | IMPOSSIBLE | needs per-language VO in BO7 | BO7 | - |
| 8 | COMPUTER 1-5 HERO | BOTS | PARTLY | random hero names (bw_comp_hero_n) | OPS | 2 |

### PASS / RANK / CLASSES / HEROES

| # | Feature | BO3 location | BO7 status | BO7 place | Owner | Hours left |
|---|---|---|---|---|---|---|
| 1 | BATTLE PASS 30 tiers | PASS | WORKS | BLACKWING PASS tab (top bar + lobby bar) | PASS | - |
| 2 | BATTLE PASS CARD (in-match) | Esc | PARTLY | pass page only | PASS | 1 |
| 3 | RANK + PRESTIGE | RANK | WORKS | BO7 native rank / prestige | BO7 | - |
| 4 | GUN RANKS / most used guns | RANK | WORKS | BO7 native weapon levels | BO7 | - |
| 5 | CAREER / COMBAT RECORD (our stats) | RANK + career screen | PARTLY | Settings CAREER (read-only) + BO7 combat record | SETTINGS | 1 |
| 6 | CLASS IN USE + loadout (primary, rarity, melee, field, lethal, tactical, perk, gum) | CLASSES + BO7 weapon screen | WORKS | BO7 native Loadout / Weapons tab | BO7 | - |
| 7 | HERO pick | CLASSES / HEROES | WORKS | Operators page era grid (738) | OPS | - |
| 8 | Hero body in the match | HEROES | PARTLY | look-alike BO7 bodies | OPS | - |
| 9 | SABER COLOUR | CLASSES | IMPOSSIBLE | no sabers in BO7 | BO7 | - |
| 10 | TITLE (pass titles) | CLASSES | WORKS | BLACKWING PASS title equip | PASS | - |
| 11 | OUTFITS per hero | outfits screen | MISSING | Operators (no outfit entries yet) | OPS | 6 |
| 12 | CHARACTER VOICES from each game | heroes | PARTLY | Kronos Assets\Audio (1 line in, 52 staged) | UNOWNED | 10 |

### AUGMENTS / HOLOCRONS

| # | Feature | BO3 location | BO7 status | BO7 place | Owner | Hours left |
|---|---|---|---|---|---|---|
| 1 | Perk augments (minor / major) + research | AUGMENTS | WORKS | BO7 Augments PERK-A-COLAS + RESEARCH | AUG | - |
| 2 | Ammo mod augments | AUGMENTS | WORKS | BO7 Augments AMMO MODS | AUG | - |
| 3 | Field upgrade augments | AUGMENTS | WORKS | BO7 Augments FIELD UPGRADES | AUG | - |
| 4 | Cursed holocron pick (39) | HOLOCRONS | WORKS | BO7 RelicSelectMenu + Settings CURSED HOLOCRONS | BO7 | - |
| 5 | Holocron EFFECTS (18 of 39 now) | HOLOCRONS | BUILT 11-29 (untested) | scripts\zm_blackwing_parity_holocrons.gsc - 21 left, see the plan | PARITY | 8 |
| 6 | Holocron TIER rewards (9 of 35 tiers) | HOLOCRONS | BUILT 11-29 (untested) | points multipliers, max ammo, free perk, insta openings | PARITY | 6 |
| 7 | Stock-map relics (19 BO3 maps) | stock relic rows | IMPOSSIBLE | BO3 stock maps (catalog preview only) | BO7 | - |

### Esc menu (in match)

| # | Feature | BO3 location | BO7 status | BO7 place | Owner | Hours left |
|---|---|---|---|---|---|---|
| 1 | HUD style / minimap / dive to prone / camera | Esc | WORKS | BO7 pause > Settings (native + ours) | BO7 | - |
| 2 | FAST RESTART | Esc HOST | WORKS | BO7 pause menu restart (private match) | BO7 | - |
| 3 | SAVE AND QUIT | Esc HOST | BUILT 11-29 P2 (untested) | Settings ...SAVED MATCH: SAVE NOW (= CONTINUE) | PARITY2 | - |
| 4 | PAUSE / RESUME FOR EVERYONE | Esc HOST | PARTLY | BO7 pauses solo only | BO7 | - |
| 5 | Host rules in the match (difficulty, speed, mutators, prices, start round...) | Esc HOST | WORKS | BO7 pause > Settings (our rows work in match) | SETTINGS | - |
| 6 | OPEN 6 PLAYER SLOTS | Esc HOST | IMPOSSIBLE | BO7 sets slots in the lobby | BO7 | - |
| 7 | WUNDERFIZZ tab (every perk + random) | Esc WUNDERFIZZ | WORKS | custom_perks Wunderfizz grid + perks GSC | AUG | - |
| 8 | AUGMENTS / RESEARCH / CLASSES in match | Esc | WORKS | BO7 Augments / Loadout | AUG | - |
| 9 | EGG GUIDE: NEXT / PREV / SWITCH CHAIN | Esc | MISSING | map layouts | ROOMS | 1 |

### Map features

| # | Feature | BO3 location | BO7 status | BO7 place | Owner | Hours left |
|---|---|---|---|---|---|---|
| 1 | Crafting table | maps | WORKS | BO7 native | BO7 | - |
| 2 | Armor wall buy (glowing) | maps | PARTLY | BO7 armor at the crafting table | ROOMS | 2 |
| 3 | Wunderfizz on every map | maps | WORKS | custom_perks | AUG | - |
| 4 | Perk machines / PaP / box points per map | maps | PARTLY | blackwing_rooms (untested) | ROOMS | - |
| 5 | Boss + arena per map | maps | PARTLY | Spawn Boss / HVT | ROOMS | 6 |
| 6 | Star Wars guns in the box | maps | WORKS | Settings ARMORY | WPN | - |
| 7 | Perk HUD row at the bottom | maps | WORKS | perk HUD strip | AUG | - |
| 8 | Squad scorecards with hero names | maps | PARTLY | built, untested | OPS | - |

## Plan for every remaining gap (hours are estimates; main pc puts them in the sheet)

### This helper's own leftovers (~17 h)
- Holocron effects, the other 21 (~8 h): detonator (lethal swap each round: needs the lethal slot name), order66 (random perk at a machine: perk_machine shared func, like zm_classic_perks_2500), decree (elites from round 1: zone_spawner select_spawn_loc + an elite spawner), dragon_wings (no drops: `player_powerup` callback + delete), embargo (ammo crates shut: ammo_cache), ewok_snare (no tactical), exogorth (wall guns shut: wallbuy scriptables), probe_droid (3 s between rounds: zm_round_logic), carbonite (no armor: zm_armor), spoiled_cider (power-up timer), wishbone + hungry_crows (need a player-damage hook), empty_cornucopia (one gun fewer), uninvited_guests (faster spawns), fallow_field (PaP shut: pack_a_punch). bantha / dagobah / hoth / bolt / malachor / ysalamiri are published as dvars; the Augments agent applies them in the perks GSC.
- Tier rewards (~6 h): Beskar armor at spawn (T1), rarity floors (T2/T6), PaP 6 (T3), salvage x2 (T8), self-revive (T9), PaP gun at spawn (T10), field charge x2 (T12), extra gum slot (T13), half-price perks / doors / PaP (T14/T16/T23), Death Machine (T21), faster revives (T22), +50 max health (T24, dvar published).
- FASTER EVERY KILL player speed (~1 h): needs the perks GSC to multiply its final speed by a dvar (asked from the Augments agent).
- Round modifiers 16-24 (~2 h): no grenades, locked to your weapon, slower + no jumping, no wonder weapons in the box, horde surge, fire zones, fire tornado, boss fight, nuke.

### Nobody owns yet (~118 h), in the order players would use them - 11-29: all BUILT by PARITY 2 (see above) except CHARACTER VOICES
| Gap | Hours | Plan |
|---|---|---|
| CONTINUE / SAVE AND QUIT | 10 | GSC writes round, Essence, perks (bw_plv*), guns, opened doors, power, computers to kronos\IO on a "Save and quit" Settings button; the next load of the same map restores them (round jump code from zm_blackwing_rules.gsc, doorbuy open, force_turn_power). |
| TURNED (infection) | 8 | Infection meter from damage taken (player loop) + a bar in the parity HUD; full meter = bleed-out + "TURNED" toast. The BO3 "play on as a zombie" part is impossible (no player zombie body). |
| DAMAGE NUMBERS + HEALTH BARS + NAMED ZOMBIES | 14 | All three need a world-to-screen position in BO7 LUI. Research first (2 h): a 3D-anchored widget (BO7 waypoints / objective markers) in the UI dumps; without one they are impossible. |
| PERMA-PERKS + WEAPONS LOCKER | 10 | kronos\IO save like the battle pass career.json; tasks from outbreak_any_perma.gsc; locker = keep the held gun's ref, give it back next match. |
| SIDE TASKS + TASK CRATES | 7 | Task terminal = a Forge-style interact at a perk machine; tasks (kills in an area, headshots, hold a spot) on the parity GSC kill hook; reward = powerup_drop / Essence. |
| CHECKPOINTS / TIME BOMB | 8 | Snapshot at a checkpoint round (same data as CONTINUE), restore on a team wipe / time bomb use. |
| ZOMBIES AT ONCE / NO SPAWN DELAY | 5 | Find the AI cap and spawn delay in zm_round_spawning (cursed_reimagined #uses it) and expose them as rows. |
| BOX + PACK PRICES / POWER-UPS BY GAME | 6 | Find the box / PaP cost (magicbox, pack_a_punch bundles) the way Forge re-prices wallbuys; power-up set = filter the drop list. |
| LUCKY DOORS / WEAPON TRADING / GAMBLE POWER-UP / TEAM ENDING | 9 | doorbuy hook + random reward; trade = take the held gun + give it to the teammate you look at (point-share style); gamble = a CHAOS roll; team ending = squad Essence >= goal ends the match. |
| COMPUTERS: SKILL, ORDERS, BUY DOORS, BOT TEXT, GOD AND POINTS | 10 | zm_blackwing_computers.gsc has no owner: dvars it reads (skill = leash / teleport / aim numbers; orders as Settings buttons: hold here / follow / revive me / open this door). |
| NIGHTMARE event, YULE (Christmas), NEW YEAR | 12 | Seasonal rows in the parity GSC: Yule gifts = timed power-up drops, round calls = toasts; Nightmare needs a player light (unknown). Christmas is due Dec 19. |
| QOL: NUKE PAYS MORE, MAX AMMO FILLS CLIPS | 2.5 | `player_powerup` callback: nuke = +100 a zombie alive; full_ammo = refill clips. Natural fit for the QoL agent. |
| CURSED ALTAR, CARRY-FORWARD, TESTER TARGET | 5 | Altar = RelicSelectMenu from the pause menu (check it opens in a match); carry-forward already happens through saved dvars (check); target = me / all on the host rows. |
| CHARACTER VOICES | 10 | Kronos Assets\Audio slots (52 staged): finish the VO map per hero. |

### Handed to the area agents (group chat 11-29, "### main pc helper BO3->BO7 PARITY" AFTER note)
- SETTINGS agent: read `BLACKWING_PARITY.sections` (3 sections, 14 rows) like BLACKWING_QOL.rows; DIFFICULTY EXPERT + RANDOM; ADD 5 COMPUTERS; Gun Gauntlet one step down on a down; career rows.
- AUGMENTS agent: perk limit 4 / 6 / 8 / 10; holocron dvars `bw_ph_speed_mult` (multiply the final move speed), `bw_ph_nosprint`, `bw_ph_perk_cap`, `bw_ph_aug_off`, `bw_ph_maxhp_bonus`; tester player health; unlimited sprint; solo Quick Revive unlimited; Mule Kick keeps the third gun.
- OPERATORS agent: outfits per hero, signature perk effects, computer 1-5 hero picks, HERO ASSAULT, hero bodies.
- SELECT MATCH agent: the other BO3 MODE choices (Classic / Directed / Lockdown + teams / Capture the Holocron / Hunt ...); a tile may also set `bw_par_event 1` (FEAST) or `bw_par_roundmods 2`.
- BATTLE PASS agent: an in-match pass card.
- WEAPONS agent: wall gun pack choice (BO3 / BO1 / BO2 / BO4 / CW / Star Wars / random) and the wall weapons mix.
- MAP LAYOUTS agent: perk rotation, perk swap on buy, hyperspace jump, START teams / together / alone, boss console + arena, egg steps + MAP STEPS markers + egg guide, boss trigger, armor wall buy, Mustafar machines, egg credit.

## REAL PLAYER BOTS: WORKING RECIPE (11-29 21:20, main pc helper PLAYER BOTS RESEARCH)
Proven in game: `D:\zm_bo7_logs\poi_1129_4160_PLAYERBOT_IN_MATCH.log` (lobby join: `poi_1129_10716_pmauto6_BOTJOINED.log`).
A real BO7 bot player ("croix2013" / "PizzaAim") joined the Zombies party, the match started on Ashes, and in the match:
`lobby probe: players=2 isbot=1`, `bot 1 joined: ent 1 isbot=1 team=allies`, host weapon given, operator skin
`sat_usa_pl_director_base_bc_skin` (hero 52 IMPERIAL OFFICER) applied. No crash.

**The rule: add bots in the LOBBY (front-end Lua), never in a running match.** Adding a client mid-match (`bots_spawn` /
`addtestclient` from GSC) still crashes with 0xC0000094 at cod25-cod.exe 0x14A60FD33. Lobby bots come in with the party when
the match loads.

Recipe (front-end Lua, Zombies front end, host alone in his party; `Engine.ExecNow(cmd, controller)`, 3 s between steps):
1. `xsetupprivatematchparty`. Kronos logs `lobby: private match host xuid set to ...` + `lobby: party state updated`.
2. `exec private_match_cp_globals.cfg` (BO7's own private match entry runs 1 + 2, luafile_238aaefe43228dc0).
3. `xstartlobby_patched` (a Kronos console command; BO7's plain `xstartlobby` refuses without xblive_privatematch / systemlink).
4. `xstartlobby`
5. `Lobby.AddBots(controller, count, difficulty)`, e.g. `(0, 1, 1)`. It returns true, then `lobby: 2 active players`,
   `DataSources.alwaysLoaded.activeParty.memberCount` 1 -> 2. Before step 1-4 it returned false. (0) and (0, 1) are argument
   errors. `Lobby.AddBot` does not exist.
6. The host picks the map + Ready Up. The bots never ready, so the lobby waits at "PLAYERS TO READY UP".
7. `xpartygo` (Kronos console command) starts the match.

Notes:
- `xblive_privatematch` stays 0 (console `set` cannot change it). `Lobby.GetMemberCount` stays 0. `pt_AliensReadyUp*InUse` /
  `party_lobbyforcestarttime` read "?" (not settable): xpartygo alone gets past the ready-up wait.
- `PLAY_MENU.CreatePrivateMatch(params)` (one table; first line ExecNow "exec default_online_mp.cfg") errors in our context.
  It is not needed.
- `lobby_maxPrivateMatchBots` = 4 in the Zombies playlists, 11 read in game.
- Kronos's `players\progression.cfg` `test_bots` ("zombies bots added to your lobby") only sets dvar `zm_test_bots`. It adds
  nothing by itself.
- BO7 Lua hash = fnv1a(lowercase name), basis 0xcbf29ce484222325. Dvar hash = fnv1a(lowercase), basis 0xcdfc5623b728aa5c
  (catalogue keys `#x3<hash>`). The LuaJIT bytecode is custom: string const = len+6, hash const = tag 4 + flag + 8 bytes.
  Opcodes: 0x37 GGET, 0x3c TGETS, 0x3b TGETV, 0x28 KCDATA, 0x27 KSTR, 0x45 CALL (FR2), 0x2e UGET.
- Engine[0xeb81a5136c5503e4] = Engine.ExecNow.

Feature: `mods\blackwing_menu\lua\blackwing_playerbots_post.lua` v2.0. BO7 Settings -> BLACKWING STATION: COMPUTER PLAYERS ->
**COMPUTER PLAYERS (REAL BOTS)** OFF / 1 / 2 / 3. It is OFF by default and the choice lasts one game session (Lua cannot make a
dvar). With it on, in the Zombies front end the file runs steps 1-5 (all bots at once, then one at a time, 6 tries). xpartygo
fires when `frontEnd.lobby.isGameStartRequested / isMatchmakingActive / countdown / starting` signals the Ready Up; if those
can't be read it uses the proven timer (60 s after the join, every 30 s, 4 tries). If they are readable but silent, timed tries
start 2 min after the join. After a match it re-adds bots for the next one. Log lines: `blackwing playerbots: real bots: ...`.
In the match the Bot Brain (zm_blackwing_botbrain.gsc, `kind = player_lobby`, `spawn >= 1`) gives them kit, hero skin and follow.
11-29 ~21:55 (owner: "try the max 71"): the count goes up to 31 (level.maxclients 32 = 31 bots + host); progression.cfg
test_bots N (switch `player_bots_switch.py exp realbotsN`) or the row (OFF/1/2/3/5/7/11/17/23/31). AddBots(count) all at once,
then 1 per try until 3 tries in a row add nobody: the log line "adding STOPPED at party X" shows the real cap (expected 11 =
lobby_maxPrivateMatchBots, or the playlist 4). Above the real-bot count the Bot Brain zombie computers fill up to 71.
Old diagnostics (test_bots >= 1, `tools\player_bots_switch.py exp pmauto7`, the test-step row) stay. They never run while the
setting is on.

Old finding (kept): mid-match adds crash. The MP bot system IS present in a ZM match: `level.bot_funcs` has 15 keys, `bots_spawn` exists, shared func `bots.botsetstance` exists (the bot scripts themselves are not in our GSC dump). Play Solo = 1 player slot: `bots_spawn` runs but no bot joins (no free slot); `party_maxplayers` cannot be raised from GSC once the match exists. Standard -> PLAY IN A SQUAD gives `level.maxclients = 32` (party_maxplayers still reads 1). With a free slot BOTH `level.bot_funcs["bots_spawn"](1, "allies")` and `addtestclient()` crash the engine about 1 s later: Error 0xC0000094 (integer divide by zero), cod25-cod.exe 0x14A60FD33, signature B2D2202C-73EE1D1F-8C4481BD-9C518188. Same spot for both = the native client-add path; a GSC field cannot fix a native divide (likely bot settings / difficulty data a ZM match never loads). Kept in zm_blackwing_botbrain.gsc as `kind = player` / `player_tc`, LOCKED unless