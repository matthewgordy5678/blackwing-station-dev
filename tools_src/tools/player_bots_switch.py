"""Player bots research switch (main pc helper PLAYER BOTS RESEARCH, 11-29).

Real player bots crash BO7 Zombies (0xC0000094 integer divide by zero, cod25-cod.exe 0x14A60FD33). This switch sets
ONE experiment per launch for the Bot Brain spawner (gsc_src\\zm_blackwing_botbrain.gsc, bwbb_pprep / bwbb_plobby):
it only changes the keys kind / player_risky / prep / spawn in kronos\\blackwing_botbrain_cfg\\settings.json (all
other Bot Brain values are kept) and test_bots in players\\progression.cfg (Kronos's own "zombies bots added to your
lobby (0-3)" setting). Every file is backed up with bw_backup first. A crash just means "no" for that experiment.

  py -3 -I player_bots_switch.py list            the experiments, best first
  py -3 -I player_bots_switch.py exp <name>      set one experiment (also realbotsN, N = 1..31) (needs the Bot Brain switch file: bot_brain_core.py switch on)
  py -3 -I player_bots_switch.py off             back to safe: kind zombie, player_risky 0, prep none, test_bots 0 (spawn kept)
  py -3 -I player_bots_switch.py teamsize T     TEAM SIZE total (count file values.total; Bot Brain tops up to it)
  py -3 -I player_bots_switch.py status
"""
import json
import re
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
try:
    import bw_paths
    KRONOS = bw_paths.kronos()
except Exception:  # pragma: no cover
    KRONOS = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "cod25", "kronos")
import bw_backup  # noqa: E402

CFG = os.path.join(KRONOS, "blackwing_botbrain_cfg", "settings.json")
PROGRESSION = os.path.join(os.path.dirname(KRONOS), "players", "progression.cfg")

# name: (kind, player_risky, prep, test_bots, spawn, what to look for)
EXPERIMENTS = [
    ("realbots3", ("player_lobby", "0", "none", 3, "3",
                   "NO-CLICK 3-bot test of the feature: test_bots 3 = 3 real bots (blackwing_playerbots_post.lua v2), "
                   "Bot Brain kind player_lobby / spawn 3. Zombies menu ~40 s -> pick map + Ready Up -> xpartygo.")),
    ("realbots1", ("player_lobby", "0", "none", 1, "1", "as realbots3 with 1 bot")),
    ("realbots", ("player_lobby", "0", "none", 0, "1",
                  "THE FEATURE (no test): test_bots 0 + Bot Brain kind player_lobby / spawn 1. In BO7 Settings -> "
                  "BLACKWING STATION: COMPUTER PLAYERS set COMPUTER PLAYERS (REAL BOTS) to 1-3 (per session), stay in "
                  "the Zombies menu ~40 s, pick the map + Ready Up. Log 'blackwing playerbots: real bots: ...'.")),
    ("pmauto7", ("player_lobby", "0", "none", 1, "1",
                 "11-29 #1i (AUTO v6): pmauto6 (bot joins the party: xsetupprivatematchparty, cp globals, "
                 "xstartlobby_patched, xstartlobby, Lobby.AddBots(0,1,1)) + start steps: right after the join set "
                 "pt_AliensReadyUp*InUse 0 + party_lobbyforcestarttime 0, then from 60 s later xpartygo every 30 s "
                 "(4 tries, 2nd adds sv_systemlinkStartMatch) while still in the front end. Pick Ashes + Ready Up in "
                 "those 60 s. In match: 'lobby probe: players=2 isbot=1'.")),
    ("pmbots", ("player_lobby", "0", "none", 1, "1",
                "11-29 #1c: test_bots 1 shows BO7 Settings -> BLACKWING STATION: PRIVATE MATCH BOTS -> row 'PRIVATE MATCH "
                "BOTS (TEST)' (front end). Pick, one at a time: PROBE, ADD 1 BOT (Lobby.AddBot), then OPEN GAME SETUP / "
                "OPEN ADD BOTS POPUP / OPEN PRIVATE MATCH LOBBY. Every step logs 'blackwing playerbots: ...'. A bot "
                "member in the lobby -> start the match -> 'lobby probe: players=2 isbot=1'.")),
    ("lobbyui", ("player_lobby", "0", "none", 1, "1",
                 "11-29 #1b: test_bots 1 also turns on lua\\blackwing_playerbots_post.lua (front end only): it sets "
                 "lui_bot_setup_enabled / lui_game_setup_enabled / lui_custom_game_rules_enabled 1 and "
                 "lobby_maxPrivateMatchBots 4 every 3 s. In the lobby look for a Bots / Bot Setup row in Game Setup, "
                 "or Add Bots when you select an empty slot or your player card. Log: 'blackwing playerbots: lobby ...' "
                 "lines (xblive_privatematch + values read back). Added bots -> 'lobby probe: players=2 isbot=1'.")),
    ("lobby", ("player_lobby", "0", "none", 1, "1",
               "Kronos lobby bot (test_bots 1), NO add call from GSC. Lobby should list 2 members before you start; "
               "in the match 'STEP player bots: lobby probe: players=2 isbot=1' then 'bot 1 joined: ent 1 isbot=1'.")),
    ("lobby3", ("player_lobby", "0", "none", 3, "3", "as lobby with 3 Kronos lobby bots")),
    ("all", ("player_tc", "1", "all", 0, "1",
             "shotgun: every prep dvar, then addtestclient. Crash = no dvar in our list helps (skip names..squad). "
             "No crash = bisect with names / noai / slice / diff / squad.")),
    ("names", ("player_tc", "1", "names", 0, "1", "bot name dvars (mp/namesTable.csv pick) then addtestclient")),
    ("noai", ("player_tc", "1", "noai", 0, "1", "bot_disableallai etc. then addtestclient")),
    ("slice", ("player_tc", "1", "slice", 0, "1", "bot time slicing / multithread off then addtestclient")),
    ("diff", ("player_tc", "1", "diff", 0, "1", "difficulty default, gametype settings off, bot caps then addtestclient")),
    ("squad", ("player_tc", "1", "squad", 0, "1", "party squad / team / game size then addtestclient")),
    ("all_spawn", ("player", "1", "all", 0, "1", "every prep dvar, then the MP spawner level.bot_funcs[bots_spawn]")),
]


def _read_cfg():
    if not os.path.isfile(CFG):
        return None
    return json.load(open(CFG, encoding="utf-8"))


def _write_json(path, obj):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(obj, fh, indent=4)
        fh.write("\n")
    os.replace(tmp, path)


def test_bots_get():
    try:
        for ln in open(PROGRESSION, encoding="utf-8", errors="replace"):
            f = ln.split()
            if len(f) == 2 and f[0] == "test_bots":
                return f[1]
    except OSError:
        return "no file"
    return "not set (0)"


def _test_bots_set(n):
    raw = open(PROGRESSION, "rb").read().decode("utf-8", "replace")
    nl = "\r\n" if "\r\n" in raw else "\n"  # keep Kronos's own line ends
    lines = raw.splitlines()
    done = False
    for i, ln in enumerate(lines):
        f = ln.split()
        if len(f) == 2 and f[0] == "test_bots":
            lines[i] = "test_bots %d" % n
            done = True
    if not done:
        lines += ["# zombies bots added to your lobby (0-3)", "test_bots %d" % n]
    tmp = PROGRESSION + ".tmp"
    with open(tmp, "w", encoding="utf-8", newline="") as fh:
        fh.write(nl.join(lines) + nl)
    os.replace(tmp, PROGRESSION)


RB_STORE = os.path.join(KRONOS, "blackwing_playerbots", "settings.json")


def store_count_set(n):
    """11-29 ~22:05: real-bot count above Kronos's test_bots clamp (3). gsc_src/zm_blackwing_realbots.gsc reads
    values.count in any match and sets dvar bw_real_bots, which the front-end Lua reads (it has no io library).
    The same value goes into the store's "dvars" in case Kronos applies those at boot. n = 0 removes the file."""
    bw_backup.backup([RB_STORE], "playerbots_count", tool="player_bots_switch")
    if n <= 0:
        if os.path.isfile(RB_STORE):
            os.remove(RB_STORE)
        return
    os.makedirs(os.path.dirname(RB_STORE), exist_ok=True)
    d = _store_read()
    d.setdefault("dvars", {})["bw_real_bots"] = str(n)
    d.setdefault("values", {})["count"] = str(n)
    _write_json(RB_STORE, d)


def _store_read():
    try:
        d = json.load(open(RB_STORE, encoding="utf-8"))
        if isinstance(d, dict):
            d.setdefault("version", 1)
            return d
    except (OSError, ValueError):
        pass
    return {"dvars": {}, "values": {}, "version": 1}


def store_total_set(t):
    """11-29 ~23:55 TEAM SIZE: values.total -> dvar bw_team_size in any match (zm_blackwing_realbots.gsc, only while
    unset); the Bot Brain tops up with zombie computers to that total. t = 0 removes the key."""
    bw_backup.backup([RB_STORE], "playerbots_total", tool="player_bots_switch")
    os.makedirs(os.path.dirname(RB_STORE), exist_ok=True)
    d = _store_read()
    if t <= 0:
        d.get("values", {}).pop("total", None)
        d.get("dvars", {}).pop("bw_team_size", None)
    else:
        d.setdefault("values", {})["total"] = str(t)
        d.setdefault("dvars", {})["bw_team_size"] = str(t)
    _write_json(RB_STORE, d)


def store_count_get():
    v = _store_read().get("values", {})
    return "count %s, total (TEAM SIZE) %s" % (v.get("count", "none"), v.get("total", "none"))


def apply(kind, risky, prep, test_bots, spawn):
    d = _read_cfg()
    if not os.path.isfile(PROGRESSION):
        print("no " + PROGRESSION)
        return False
    bid = bw_backup.backup([CFG, PROGRESSION], "playerbots_exp", tool="player_bots_switch")
    if d is None:
        # test_bots alone still drives the front-end Lua (lobby rows); the in-match part needs the Bot Brain file
        print("no Bot Brain switch file: only test_bots written (for the in-match bot kit run "
              "py -3 -I bot_brain_core.py switch on --spawn 1, then this again)")
    else:
        v = d.setdefault("values", {})
        v.update({"kind": kind, "player_risky": risky, "prep": prep})
        if spawn is not None:
            v["spawn"] = spawn
        _write_json(CFG, d)
    _test_bots_set(test_bots)
    print("backup " + bid)
    return True


def status():
    d = _read_cfg()
    if d is None:
        print("Bot Brain switch file: none (" + CFG + ")")
    else:
        v = d.get("values", {})
        print("Bot Brain: run=%s spawn=%s kind=%s player_risky=%s prep=%s" % (
            v.get("run"), v.get("spawn"), v.get("kind") or "zombie", v.get("player_risky", "0"), v.get("prep") or "none"))
    print("Kronos test_bots (players\\progression.cfg): " + test_bots_get())
    print("real-bot count store (kronos\\blackwing_playerbots\\settings.json values.count): " + store_count_get())


def main(argv):
    if not argv or argv[0] not in ("list", "exp", "off", "status", "teamsize"):
        print(__doc__)
        return 2
    if argv[0] == "list":
        for i, (n, e) in enumerate(EXPERIMENTS, 1):
            print("%d. %-9s kind=%s risky=%s prep=%s test_bots=%d spawn=%s\n   %s" % ((i, n) + e))
        return 0
    if argv[0] == "teamsize":
        if len(argv) < 2 or not argv[1].isdigit() or not 0 <= int(argv[1]) <= 250:
            print("teamsize T   (0..250; 0 removes it) - TEAM SIZE total for the Bot Brain (count file values.total)")
            return 2
        store_total_set(int(argv[1]))
        status()
        return 0
    if argv[0] == "status":
        status()
        return 0
    if argv[0] == "off":
        ok = apply("zombie", "0", "none", 0, None)
        store_count_set(0)
        status()
        return 0 if ok else 1
    names = dict(EXPERIMENTS)
    # 11-29 ~21:55: exp realbotsN for any N 1..31 (test_bots N = N real lobby bots, Bot Brain spawn N)
    m = re.fullmatch(r"realbots(\d+)", argv[1]) if len(argv) >= 2 else None
    if "--total" in argv:
        i = argv.index("--total")
        if i + 1 >= len(argv) or not argv[i + 1].isdigit() or not 0 <= int(argv[i + 1]) <= 250:
            print("--total T: 0..250")
            return 2
        store_total_set(int(argv[i + 1]))
    if m and 1 <= int(m.group(1)) <= 31 and argv[1] not in names:
        n = int(m.group(1))
        store_count_set(n)
        names[argv[1]] = ("player_lobby", "0", "none", min(n, 3), str(n),
                          "%d real bots: store count %d (gsc_src zm_blackwing_realbots.gsc sets dvar bw_real_bots in any match) + "
                          "test_bots %d (Kronos clamps it to 3). FIRST lobby after a restart: up to 3 bots (or %d if "
                          "Kronos applies the store dvars at boot: log 'count X from dvar bw_real_bots'). Play that match "
                          "(or start + quit); back in the Zombies menu the Lua adds up to %d. AddBots all at once, then 1 "
                          "at a time until 3 tries add nobody ('adding STOPPED at party ...'). Map + Ready Up -> xpartygo."
                          % (n, n, min(n, 3), n, n))
    elif m and argv[1] not in names:
        print("realbotsN: N from 1 to 31 (level.maxclients 32 = 31 bots + host)")
        return 2
    if len(argv) < 2 or argv[1] not in names:
        print("exp " + "|".join(n for n, _ in EXPERIMENTS))
        return 2
    kind, risky, prep, tb, spawn, look = names[argv[1]]
    ok = apply(kind, risky, prep, tb, spawn)
    status()
    print("look for: " + look)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
