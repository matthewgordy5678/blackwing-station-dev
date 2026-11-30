BLACKWING TOOLS (Windows .exe)
==============================

Double-click tools for the Blackwing BO7 (Kronos) mod. They need no Python install:
each .exe carries its own Python 3.12, Pillow, lupa (Lua 5.1-5.5 + LuaJIT) and tkinter.

START HERE: Blackwing Studio.exe - one window with every tool in a sidebar (maps / content / test / release),
BO7 running or not, every test switch with ON / OFF, Release check and Open Backups. Clicking a tool starts that
tool's own .exe from this folder, so keep the .exe files together. Every tool also works on its own.

  Blackwing Studio.exe                  ONE WINDOW WITH EVERY TOOL (start here)
  Blackwing BO3 Asset Port.exe          Take any BO3 asset of our maps and make it work in BO7: Path A BO7 stand-in
                                        (name, size, shape, colour, theme score + reason) per map table; Path B Kr
  Blackwing EE Maker.exe                Easter eggs + boss fights for BO7 maps without code: step list with an
                                        editor per step (shoot / interact / kill N in area / collect / survive /
                                        reach
  Blackwing Map Maker.exe               Our BO3 maps on a BO7 host, edited in a window: top-down rooms, walls, doors
                                        + prices, buy spots, perks, spawns and props over the host navmesh; draw
  Blackwing Asset Browser.exe           Search every asset we know (BO7 bodies, props, AI types, FX, sounds, voice
                                        slots, materials, weapons, our images + audio): thumbnails, proven-in-game
  Blackwing Augments Maker.exe          Perks, ammo mods and field upgrades (the old Perk Maker): edit, validate,
                                        Write to mod (backup + lupa + acts checks) and the Perk test switch
  Blackwing Battle Pass Maker.exe       Edit the BLACKWING PASS: tiers (30+, up to 60), hero cards / titles /
                                        Essence / free perks by drag and drop, rarity, XP, seasons, page preview;
                                        Write
  Blackwing Character Maker.exe         Heroes: names, eras, portraits, signature perks, outfits; matched to BO7
                                        bodies and skins; Write to mod with backup and checks.
  Blackwing Enemy Maker.exe             Make our zombie types and special enemies from BO7's own AI (health per
                                        round, speed mix by round, damage, ability, spawn weight, max alive, points
                                        /
  Blackwing GobbleGum Maker.exe         Make and edit our GobbleGums for BO7: name, description, rarity, colour,
                                        activation (auto / timed / rounds / uses), duration, effect (17 effects a
                                        BO7
  Blackwing HUD Maker.exe               Move and restyle our BO7 HUD pieces (zombie counter BO3 block + theme boxes,
                                        perk row, TEST MODE tag) on a real match screenshot with BO7's own HUD sh
  Blackwing Mode Maker.exe              Add and edit the game modes on BO7's Zombies Select Match page (name, text,
                                        picture, rules: rounds, weapons, points, win / lose, enemies, timers)
  Blackwing Relic Maker.exe             Make and edit relics (difficulty modifiers you equip): name, map, tier,
                                        unlock (challenge / EE step), effect, icon, video note
  Blackwing Sound Maker.exe             Pick the music and sounds for every BO7 moment (menu music, round start/end,
                                        game over, Easter egg songs, boss music, box / Pack-a-Punch stingers, per
  Blackwing Text Maker.exe              Every player-facing name, description, menu / HUD label and hint (perks,
                                        heroes, guns, modes, pass, gums, relics, augments) in one searchable table
                                        wi
  Blackwing Voice Maker.exe             BO3 voice lines to BO7 operator voice packs: pick lines per hero, preview,
                                        build (ffmpeg on PATH) and install (refuses while BO7 runs).
  Blackwing Weapon Maker.exe            BO3 weapons to BO7: stats, names, Pack-a-Punch, wall buys; writes the weapon
                                        GSC + Lua from the templates after lupa + acts checks and a backup; Weapo
  Blackwing Auto Tester.exe             Runs test scripts against BO7: launch, menu clicks, log waits, screenshots,
                                        test switches
  Blackwing Control Panel.exe           Every test switch with ON / OFF (Test Mode, Self-test, Perk test, Wall test,
                                        Harvest pack, Mode test, EE test, Relic test, Weapon test), release check
  Blackwing Log Doctor.exe              Reads BO7's poi_reg.log (or an old log in D:\zm_bo7_logs) and explains it in
                                        plain English: session summary (mods, menus, matches, how it ended), rank
  Blackwing Backup Manager.exe          See every backup in D:\zm_bo7_backups, what changed since (text diff), and
                                        undo: restore selected files (the current versions are backed up first, so
  Blackwing One-Click Release.exe       Guided BO7 release in one window: BO7 closed, test switches off, release
                                        check, GSC (0 GetZero) + Lua checks, backup, Drive zip (size/count, +10%
                                        grow
  acts\                                 Atian COD Tools (acts.exe), used for the GSC compile check


FIRST START
-----------
The first time any of the tools starts it asks two questions:

  1. "Where is your BO7 Kronos folder?"  The folder that holds cod25\kronos (for example C:\BO7 Kronos).
  2. "Where is the data / workbench folder?"  blackwing_bo7_prototype: the folder with data\, lua\ and tools\.
     Default: the folder this .exe sits in (if it is a workbench), else C:\BO7 Kronos\blackwing_bo7_prototype.

The answers are saved in %APPDATA%\BlackwingTools\settings.json and shared by all the tools.
To change them later, start a tool with --settings (for example from a shortcut:
"Blackwing Control Panel.exe" --settings), or delete that settings.json.

Optional lines you can add to settings.json by hand (all are optional):
  "backups":          where Save & Build puts its backups (default D:\zm_bo7_backups if a D: drive exists,
                      otherwise a Backups folder inside the workbench folder)
  "acts":             a folder or full path of acts.exe, if it is somewhere else
  "voices":           the voice packs folder (default E:\zm_bo7_voices\packs_v2)
  "portraits":        the operator portrait pack folder (default E:\zm_bo7_portraits)
  "bo3_project":      the BO3 mod project (default Desktop\zm_battlefront_outbreak\zm_battlefront_outbreak)
  "drive_zip_script": the Drive zip script run after a save (default D:\zm_bo7_publish\make_drive_zip.py;
                      skipped when it is missing)


OPTIONAL PARTS
--------------
acts.exe: the tools look next to the .exe (acts.exe or acts\acts.exe), then in <BO7 Kronos>\cod25\kronos\tools,
then at the "acts" path in settings.json. If none is there, Save & Build still works but the GSC compile check is
skipped and the log says "checks limited: acts.exe not found".
acts is free software by Antoine Willerval (ate47), MIT or GPL-3 licence:
https://github.com/ate47/atian-cod-tools (releases page = the latest acts). Its licence texts are in acts\.

ffmpeg (not included): the Voice Maker needs ffmpeg on the PATH to BUILD voice packs (it turns our WAV lines into
Ogg). Without it, everything else in the Voice Maker works and Build says "ffmpeg is not on PATH".
Get it from https://ffmpeg.org/download.html (or: winget install ffmpeg).

Missing extras (voice packs folder, BO3 project, portrait pack, Drive zip script) only turn off the buttons that
need them; the tool tells you which.


SAFETY
------
- The tools never start, stop or touch the game. Most changes reach the game at its next start.
- Save & Build always backs up first, builds in a stage folder, checks (lupa runs the Lua, acts compiles the GSC)
  and copies only when every check passes.
- Close BO7 before installing voice packs (the Voice Maker refuses while it runs).


ANTIVIRUS NOTE
--------------
These .exe files are made with PyInstaller (one-file mode). Some antivirus programs, Windows Defender
SmartScreen included, now and then flag PyInstaller programs as suspicious even when they are clean,
because the same packer is also used by real malware. The files are not signed. If Windows says
"Windows protected your PC", click "More info" -> "Run anyway" only if you got the files from the
Blackwing team's own share. You can also run the same tools from source with Python 3.12
(py -3.12 -m pip install pillow lupa, then double-click the .pyw files in blackwing_bo7_prototype\tools).

Each start unpacks the program into a temporary folder (%TEMP%\_MEI...) and removes it on exit;
the first start after a download can take a few seconds while antivirus scans it.


LICENCES
--------
See THIRD_PARTY\ : Python (PSF licence, with its bundled libraries incl. Tcl/Tk, OpenSSL, zlib, libffi...),
Pillow (MIT-CMU + its bundled image libraries), lupa (MIT) with Lua (MIT) and LuaJIT (MIT),
the PyInstaller bootloader (GPL-2 with a run-time exception that allows this use), and acts (MIT / GPL-3).
