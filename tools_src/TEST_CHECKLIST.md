# Blackwing Station BO7 - in-game test checklist (v2)

Written 11-29 from group_chat.md and the mod sources (blackwing_menu, blackwing_rooms, blackwing_hud_styles). Prep only: the writer ran nothing in game.

## Before you start
- Log file: `C:\BO7 Kronos\cod25\poi_reg.log`. The game REWRITES it on launch, so copy it after every session.
- Search: PowerShell `Select-String -Path "C:\BO7 Kronos\cod25\poi_reg.log" -Pattern "<string>"`. Mod lines are prefixed `k1 mod:`.
- First check: grep `not linked`. ANY hit means a whole GSC file failed to link (e.g. `gsc: zm_blackwing_modes.gsc not linked`). Note it; the matching GSC sections below will fail.
- Dvars: open the Kronos console and type `set <dvar> <value>`.
- (T) = seen in game per chat. (U) = never seen in game yet.
- Known bug fixed 11-29 03:20, untested: our pictures drew WHITE because images load after the page is built. Expect real pictures within ~2 s. Check order with `images: 1573 loaded` and `images: bw_bp_`.
- Mods installed in `C:\BO7 Kronos\cod25\kronos\mods\`: blackwing_menu, blackwing_rooms, blackwing_hud_styles.

---
## 1. Main menu takeover - F6 (U)
Keys: at the CoD HQ main menu press F6 (pad: Aim/LT + D-pad Right). Tiles: PLAY / HEROES / MODES / PERKS / RELICS / BOTS. Left/Right or click choose, Enter/A open, Esc or BO7 MENU hides, F6 or the top button brings it back.
Log proof: `blackwing frontend: loaded`, `loaded (Blackwing Station main-menu takeover`, `input hook installed verified=`, `mouse hook installed verified=`, `attached Blackwing Station button above Select Match`.
Pass: page opens on F6, banner + portrait show real pictures (not white) within ~2 s, Esc returns to BO7's menu with no stuck focus.
Fail: no page; white boxes after 5 s; `lobby button error:` / `build err` lines.

## 2. BLACKWING PASS top tab (T tab seen; pictures were white)
Where: main menu top bar HOME / ALL GAMES / STORE / BATTLE PASS, then BLACKWING PASS. Focus it (Q/E or click).
Docked keys: Left/Right = tier, Up/Down = 10 tiers, Enter/A = claim/equip. F9 = full-screen page (also in match).
Log proof (prefix `k1 mod: blackwing pass:`): `SetTabs hooked`, `BO7 MainMenuTabs built (top bar)`, `BLACKWING PASS tab added`, `BLACKWING PASS tab focused`, `claimed tier`.
Bad lines: `tab inject err`, `BO7 tab bar rejected BLACKWING PASS tab`, `MainMenuTabs was built but no matching` (then try dvar `bw_bp_tab_mode all` or `bw_bp_tab_sig`).
Pass: tab visible, page draws under the bar with real pictures, a claim logs `claimed tier`, any other tab hides the page. 30 tiers, Essence rewards.

## 3. Select Match: native modes + BLACKWING STATION section (U on screen; log OK)
Where: ZM lobby > PLAY > SELECT MATCH. Expect 4 new modes after Cursed Survival (Blackwing Outbreak, Gun Gauntlet, Sith Overdrive, Force Sandbox) and a BLACKWING STATION map section (Blackwing Station, Battlefront: Mustafar, Harvest Feast) under Standard / Directed / Survival / Cursed Standard / Cursed Survival.
Log proof: `native modes: v1.0 installed`, `published 4 modes + 5 sections: 102 rows`; on start `starting Blackwing Station: Outbreak on`, `start row`.
Dvars: `bw_native_modes 0` turns it off (set BEFORE entering Zombies). Map mapping: Blackwing = zm_sat_ruby, Mustafar = zm_sat_hornet (Kowakujo), Harvest = zm_sat_firefly. A start sets `bw_<key>`, `bw_<key>_props`, `bw_<key>_play` to 1 (keys: blackwing, mustafar, harvest_feast); a non-Blackwing start restores them.
Open question: native rows have an empty subCategoryName, so "section" grouping may just be appended rows. Note what you see.
Pass: modes + 3 maps listed; each launches the right map with its dvars set (check with `get bw_<key>_play`).
Fail: rows missing; wrong map; dvars not restored after a stock start.

## 4. Operators page heroes (U)
Where: ZM lobby OPERATORS page. Expect 8 era tabs after BO7's tabs, or one BLACKWING HEROES tab (dvar `bw_ops_tabs eras|one|off`). With no tab bar: a "BLACKWING HEROES [F6]" button (`bw_ops_btn_y`, default 930). List top: `bw_ops_top` (250). Drawn buttons: `bw_ops_native_buttons 0`. Overrides: `bw_ops_menu_ref`, `bw_ops_tab_index`, `bw_ops_tab_offset`.
Log proof: `loaded (heroes inside BO7's Operators page`, `PLAY tab (ZMPlayMenu) built with tabIndex`, `Operators page found`, `tab list (`, `added 8 era tabs`, `lobby tab content built`, `hero panel built (`, `picked hero`; fallback `no tab bar on the Operators page - added BLACKWING HEROES`.
In match: dvars `bw_hero`, `bw_hero_grp`, `bw_hero_skin`, `bw_hero_body`; 8 s in, `scr_gb_playas` applies the body (`bw_hero_playas 0` = off). Log `hero body via Forge play-as:`.
Pass: hero list inside the page, BO7 operators untouched, picked hero's body appears in match.
Fail: `Operators page closed` with no `found`; `hero panel built` missing.

## 5. F7 menu tabs (T)
Key F7 (pad Aim + D-pad Left), lobby or in match. Tabs: PLAY / HEROES / MODES / PERKS / WEAPONS / SANDBOX / BOTS / RELICS. (F8 is Forge World Builder, not ours.)
Log: `Blackwing Station Mod Menu v3.0 loaded`, `toggle v3.0 open=`; errors `buildUI error:`, `panel build error:`, `update err`, `build error:`.
Pass: every tab opens, buttons change state, F7/Esc closes, pictures real.
Note: menu spy (`bw_menu_spy`) logs `menu spy:` lines and hits `line cap reached`; it should be off for a release build.

## 6. Perks + effects (T, owner confirmed perk HUD good)
In match: F7 > PERKS, or Wunderfizz (`opened full perk grid from Wunderfizz use key`). 215 custom perks plus BO7 perks at Lv.1-6. Buy: Midi-Chlorian Tonic, Fat Wallet, Wisp Drone, Rebel Supply Drop, Cloaking Device.
Dvars: `bw_perk_cmd`, `bw_perk_free 1`, `bw_perk_keep`, `bw_perks_hud`, `bw_perks_count`.
Log: `perks:`, `perks: sent`, `perk HUD: found BO7 perkcontainer, shrinking it`, `perk HUD sync:`. Bad: `perk HUD error:`, `Wunderfizz grid error:`.
Pass: bought perk appears in the bottom bar (48 px) with level, its effect is visible (all 17 effect kinds), levels persist after restart.
Fail: no icon; effect does nothing (zero bug); error lines.

## 7. Computer teammates up to 71 + scorecards (T: 71 spawned, no failure)
F7 > BOTS > +1 Computer (Forge friendly AI; default kind `oscar`, dvar `bw_computer_kind`). Commands via dvar `bw_comp_cmd` ("regroup|N", "dismiss|N"). Follow: `bw_computers_follow 1`. Hero list size `bw_comp_hero_n`; slots `bw_bots_slots`.
Log (prefix `computers:`): `friendly AI requested via Forge scr_gb_spawn =`, `Forge says:`, `checkpoint`, `missed`; at the cap `71 is the limit, dismissed the extra one`.
Scorecards: 4 at a time with hero name/portrait (kills, revives, time, HP; dvars `bw_comp_hud`, `bw_comp_count`).
Pass: press +1 Computer up to 71 with no crash; cards update; teammates follow/revive the host; the 72nd is dismissed.
Fail: game closes; `zm_blackwing_computers.gsc not linked`.

## 8. HUD themes (U in latest build)
Where: the game's own HUD option. 11 themes: WORLD AT WAR, BLACK OPS 1, BLACK OPS 2, BLACK OPS 4, BLACK OPS 6, BLACK OPS 7 (BLACKWING), INFINITE WARFARE, WWII, VANGUARD, MW REMASTERED, CS:GO. Dvar `bw_hud_style`.
Log: `theme registered`, `theme built`, `hud style picked:`, `hud t5:` (per-style prefix). Bad: `theme register err`.
Pass: each theme selectable; round/score/ammo/weapon text draws and updates in a match; no overlap with the perk row; stock HUD restores.

## 9. F5 rules page (T earlier; recheck)
Key F5 (pad Aim + D-pad Right). Up/Down select, Left/Right/Enter change, Esc close.
Dvars `bw_rule_*` (0 = stock): speed, zspeed, headshots, difficulty, hardcore, vampire, start_round, drops, pts, hp. Reload bumps `bw_rules_lua_gen`.
Log: `rules page loaded (F5)`, `blackwing rules:`.
Pass: Hardcore, Vampire and zombie speed visibly change play; setting back to 0 restores stock.

## 10. Map layouts: Mustafar / Blackwing / Harvest (U, never seen in game)
Easiest: start from the BLACKWING STATION section. Manual: before loading, `set bw_<key> 1`, `bw_<key>_marks 1`, `bw_<key>_props 1`, `bw_<key>_play 1` on the right map. Keys: mustafar (zm_sat_hornet), blackwing (zm_sat_ruby), harvest_feast (zm_sat_firefly). `bw_mustafar_anymap 1` runs Mustafar on any map. `_play` = start teleport, zombies to open-zone spots, buyable doors, perk/wall-buy/box/PaP/power points.
Expected counts (floor/marks/props/play): Mustafar 12 rooms 141/32/26/31; Blackwing 16 rooms 136/53/68/51; Harvest 14 rooms 153/54/143/53.
Spawn Bay blockout: `set bw_proto_v2 1` spawns 89 props around the host, `0` removes them (never compiled in game).
Log: `not linked` must be absent for zm_blackwing_mustafar/blackwing/harvest_feast.gsc. Mustafar once linked but never spawned (waited on level.gamemodebundle; anchors now after spawn) - confirm props actually appear.
Pass: props visible, stock route not blocked, player not stuck, zombies reach the player, doors buyable.
Fail: nothing spawns; stuck player; Com errors. (No new collision or navmesh exists.)

## 11. Weapons (U, STAGED - not installed)
Files: `blackwing_bo7_prototype\staged\weapons` (blackwing_weapons_post.lua + zm_blackwing_weapons.gsc). They are not in the mods yet: copy them into blackwing_menu, back up first.
Dvars: `bw_sw_weapons 1` = mystery box swap to our list with name label; `bw_sw_gauntlet 1` = 19-gun Star Wars ladder.
Log: check `not linked` first; weapon lines from the lua.
Pass: box gives mapped weapons with our names; gauntlet climbs 19 tiers on kills; dvars 0 = stock.

## 12. Voices (U)
Test files in `C:\BO7 Kronos\cod25\kronos\Assets\Audio`: bw_voice_test_luke.ogg, evt_boat_race_checkpoint.ogg, hash_1abc94f16ad5ef00.ogg, uin_cer_zm_squadvote_accept.ogg. In match: F8 > Sounds > play `evt_boat_race_checkpoint`.
Log: `audio: ... -> <hash>`.
Pass: the replaced line plays (Luke test voice); removing the file restores stock. 52 voice slots staged at D:\zm_bo7_voices\Audio, not installed.

## 13. Wrap-up
1. grep `not linked`, `error`, `err ` and record every hit. 2. Copy poi_reg.log. 3. Update RELEASE_NOTES_v2.md tested/untested marks. 4. Turn menu spy and test settings off, then rebuild `G:\My Drive\blackwing_menu_mod.zip` only after tests pass.
