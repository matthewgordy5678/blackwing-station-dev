# Blackwing Character Studio
**Tool:** `tools\bw_character_studio.pyw` · **Registry:** `tools\registry\character_studio.json` · **Added:** 2026-12-22, one button 2026-12-23
**Status:** tested offline (settings, script, compile, link check, write and undo on a copy). Not yet confirmed in a BO7 match.

## What it is for
Operators and zombies in one window, with one button: play your own operator in the match and on the home screen, put your own characters on the zombies, see what is ready, and open every character tool as a page.

## Step by step
1. Open Blackwing Character Studio.
2. Page **My operator**: find your hero (type a name or a number) and click **Play this hero**. No click is needed when you picked one in the game's OPERATORS menu already.
3. Answer the one question with **Yes, do it**. The same thing happens when you press the big button **Put my characters in the game** on the Start page.
4. Start BO7 yourself when the button says **Everything is in the game**.

## New characters
1. Page **New characters**: press **Add characters** and choose model files (glb, gltf, fbx, blend, cast, xmodel_bin or a zip), or **Add a folder**. They are copied; your own files stay where they are.
2. Say who wears each one: **You**, **Zombies**, both, or nobody yet. The usual choice is both; when several come at once, the first one is you. Only one can be you.
3. Press the big button once. It makes the model, gives the hero a face and a number, packs him, puts the pack in the game, makes him your operator and puts him on the zombies.

- A character that cannot come in stays in the list with one sentence that says why. The others go in without him.
- Under **Look at the picture first** stands a character that was made but may look wrong. Press **Look**, then **Looks right** (the next click puts him in) or **Take it out**.
- No room for him? His card says **Not in yet** and why. The choice stays: switch a map or gun pack off and press the big button again. The operator from before stays in as long.
- Closed the window, or BO7 was opened in the middle? The choice is kept, and the next click goes on.
- **Undo the last change** also takes the new character off the zombies and gives you the operator from before. The character stays on this PC, so the next click puts him in again.
- How long making a pack takes was not measured yet.

## Voices
Page **Voices**: which hero speaks with its own recordings, which with a voice of the same kind (all clones share one), and who has none. Click a hero to read its lines; **Play** plays one here on the PC (needs the program ffmpeg). The search box finds heroes and lines.

- The voices go in with the big button, as part of *all operators ready*, and **Undo** takes them out again. They need the voice folder on this PC (Settings, Paths: **Hero voices**) and a script that passed its compile check. Until then only the page works.
- A recording with the same name that is in the game already is never replaced, not even one that arrives during the click.
- When a newer voice script cannot go in, the page says that the one from before is still in the game.
- All mods together have 4,194,304 bytes for scripts. When the voices do not fit, they stay out and the button says so.
- A hero without recordings stays silent.
- The recordings stay on this PC. They are in no download.
- Never heard in a BO7 match yet.

## What the one click does
That one click does only what is still missing:
- all operators ready: twelve character packs, four script files and the heroes' own voices (the first time, 3 to 15 minutes);
- the pack of your operator switched on for the menus and every map, and your operator picked;
- the zombies' script written, checked, compiled and packed (1 to 6 minutes), and the zombie looks switched on.

When BO7 or the Kronos launcher is open, it waits. Leave the Character Studio open: when they are closed it goes on by itself. When you open BO7 in the middle of a step, that step is put right and done again after you close it. It also waits when another build is running on this PC. Click the button again to stop the waiting.

**Undo the last change** takes back the whole last click, with one question. Press it again for the click before that. When BO7 is opened in the middle of an undo, the big button says **Finish the undo**: it brings back the rest of the old files and puts nothing new in.

## Good to know
- The finished packs and `packs.json` must be on this PC (Settings, Paths: **Character packs**). Without them the button only does the zombies.
- 715 heroes have their own body. 29 others (Call of Duty crew and four Star Wars names) still wear a BO7 body, because this PC has no model of them.
- At most 14 model packs fit on one map. When there is no room, the pack of the zombies' characters makes way and the zombies wear BO7 bodies. The button offers to bring it back as soon as there is room.
- The zombies wear your characters on Ashes of the Damned, Astra Malorum, Paradox Junction and Rex Infernus.
- Your own first-person hands are not changed yet: you see BO7 hands.
- Page **My characters:** gold = the zombies wear it. Click the button on a tile to change that, then press the big button.
- After a match, **Last match** on the Start page says, from the game's own log, what really happened.

## If something goes wrong
- A part that fails puts its old files back by itself. What was done before it stays in, and the next click goes on from there.
- If the PC goes off in the middle, the button says **Repair the last change** or does the repair first.
- **"Not everything is in the game":** everything that can go in is in, and something is left out: no room, a file that cannot be used, the voices. Click the button to read what and why.
- **"Something stops it":** click the button to read what. If it names a script file of another mod, take that mod out with its own remove program.
- **Zombies: characters off** keeps your choices and gives the zombies their BO7 bodies back.

## What it does NOT do
- It does not start or close BO7, and it changes no game file while BO7 runs. Only the switch **Zombies: characters off** is saved at any time; it counts from the next match, and Undo leaves it as you set it.
- Star Wars characters never go on Harvest Feast.

## The tools inside
Character Maker, Voice Maker, Cross-Game Porter, Ready or Not, Enemy Maker, Round Maker, Class Maker, Class Page Maker, Bot Brain. Each is still its own program and can be started alone.
