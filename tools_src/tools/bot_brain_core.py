"""Blackwing Bot Brain core (main pc helper BOT BRAIN, 11-29): computer-teammate profiles, checks and the game files.

Data: data\\bots\\brain.json (profiles Rookie / Veteran / Elite / Custom, assignment for computers 1-71, perks, wall
guns, chat lines, global numbers). "Write to mod" makes the Kronos store kronos\\blackwing_botbrain\\brain.json, which
mods\\blackwing_menu\\scripts\\zm_blackwing_botbrain.gsc (brain + heroes on computers, one file) reads
at match load - no recompile needed for data changes. The GSC is compile-checked (acts gscc -g bo7_19 -p pc, gscd 0
GetZero, every bare builtin used by a working mod OTHER than our own bot files) before anything is written, and every
file is backed up first with tools\\bw_backup.py.
Switches (all OFF by default): kronos\\blackwing_botbrain_cfg\\settings.json values run / looks / move / debug;
in game dvars bw_botbrain, bw_bb_looks, bw_bb_move (1 / 0) win over the file.
Results: the brain writes kronos\\blackwing_botbrain_out\\results.json every few seconds (read_results()).

CLI (no window):
  py -3 bot_brain_core.py check            validate brain.json + compile checks
  py -3 bot_brain_core.py write            checks + write the store (backup first)
  py -3 bot_brain_core.py switch on|off|status [--looks] [--move] [--spawn N] [--kinds a,b] [--kind zombie|player|player_tc] [--player-risky] [--rig hero|hero_try|player|player_skin] [--rig-body host|<model>] [--ee-help] [--zcap N] [--zfill] [--zomb-team N] [--allperks 1|2] [--no-debug]
  py -3 bot_brain_core.py bundle           gsc_bundle.py install (after a GSC source change)
  py -3 bot_brain_core.py results          print the last results file
  py -3 bot_brain_core.py defaults         (re)make data\\bots\\brain.json from the built-in defaults (backup first)
"""
import copy
import glob
import json
import os
import re
import shutil
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
try:
    import bw_paths
except ImportError:  # pragma: no cover
    bw_paths = None
import bw_backup  # noqa: E402
import bot_switch_preserve  # noqa: E402  (switch merge + test_bots warning)

WORKBENCH = bw_paths.workbench() if bw_paths else os.path.dirname(HERE)
KRONOS = bw_paths.kronos() if bw_paths else os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "cod25", "kronos")
DATA = os.path.join(WORKBENCH, "data", "bots", "brain.json")
EXP_DIR = os.path.join(WORKBENCH, "data", "bots", "experimental")
CHAR_JSON = os.path.join(WORKBENCH, "data", "characters", "characters.json")
VO_JSON = os.path.join(WORKBENCH, "data", "bo3_hero_vo_lines.json")
MOD_SCRIPTS = os.path.join(KRONOS, "mods", "blackwing_menu", "gsc_src")  # GSC 64 LIMIT: sources, gsc_bundle.py bundles them
GSC_SRC = MOD_SCRIPTS
BUNDLER = os.path.join(HERE, "gsc_bundle.py")
BRAIN_GSC = os.path.join(GSC_SRC, "zm_blackwing_botbrain.gsc")
MOVE_NAME = "zm_blackwing_botbrain_move.gsc"
# builtins of the BO7 game scripts that no working mod uses yet: only in the isolated zm_bwb_botmove bundle
MOVE_UNPROVEN = ("setgoalpos", "botsetscriptgoal", "botlookatpoint", "botpressbutton", "botsetstance")
MOVE_SRC = os.path.join(EXP_DIR, MOVE_NAME)
MOVE_GSC = os.path.join(GSC_SRC, MOVE_NAME)   # own bundle zm_bwb_botmove (data\gsc_bundles\bundles.json)
OWN_GSC = {"zm_blackwing_botbrain.gsc", "zm_blackwing_botlooks.gsc", MOVE_NAME, "zm_blackwing_botprobe.gsc"}
PROBE_GSC = os.path.join(GSC_SRC, "zm_blackwing_botprobe.gsc")   # own bundle zm_bwb_botprobe: agent-limit builtins
STORE = os.path.join(KRONOS, "blackwing_botbrain", "brain.json")
CFG = os.path.join(KRONOS, "blackwing_botbrain_cfg", "settings.json")
PROGRESSION = os.path.join(os.path.dirname(KRONOS), "players", "progression.cfg")
RESULTS = os.path.join(KRONOS, "blackwing_botbrain_out", "results.json")
CACHE = os.path.join(os.environ.get("LOCALAPPDATA") or os.environ.get("TEMP") or HERE, "BlackwingBotBrain")
STAGE = os.path.join(CACHE, "stage")
NOWIN = getattr(subprocess, "CREATE_NO_WINDOW", 0)
MAX_SLOTS = 250   # 11-29 owner: 71 -> 100 -> 250


class BotBrainError(Exception):
    """Named bot-brain error: bad brain.json, or a missing GSC / move source.

    Raised instead of a raw traceback (JSONDecodeError, AttributeError,
    FileNotFoundError) so the CLI / Maker can report the file and the fix.
    Same name / message style as bot_brain_validate.BotBrainError.
    """

TARGETS = {1: "closest", 2: "most dangerous", 3: "protect host"}
REVIVE_PRI = {1: "low", 2: "normal", 3: "high"}
PERSONALITIES = ["deal", "chatty", "hothead", "careful", "quiet"]
EFFECTS = {"health": "% more max health", "damage": "% harder hits", "regen": "health a second",
           "revive": "ms faster squad revives"}
ASSIGN_MODES = {"all": "every computer uses one profile", "random": "random mix (weights per profile)",
                "era": "by the hero's era", "role": "by squad position (1-4 in each squad of 4)",
                "slots": "only the per-computer picks (others use the 'all' profile)"}
ERA_NAMES = ["CALL OF DUTY", "THE OLD REPUBLIC", "THE CLONE WARS", "REIGN OF THE EMPIRE", "AGE OF REBELLION",
             "THE NEW REPUBLIC", "RISE OF THE FIRST ORDER", "HOLIDAY", "LEGO"]
EVENTS = ["joined", "round_start", "player_down", "player_revived", "perk_bought", "computer_down", "powerup", "pap",
          "door", "retreat", "streak", "save", "boss", "reply", "medic", "share", "last_z",
          "ammo_help", "milestone", "order_ack"]
# our chat events -> the BO3 hero voice events (data\\bo3_hero_vo_lines.json, from the Voice Maker data)
VO_EVENT = {"joined": "hero_dealt", "round_start": "round_start", "player_revived": "player_revived",
            "perk_bought": "perk_bought", "computer_down": "player_down", "pap": "pap_first"}

# behaviour fields: key -> (group, label, kind, min, max, tooltip). kind: bool | int | choice
FIELDS = [
    ("fol_on", "Follow", "follow the host", "bool", 0, 1, "REAL. Catch-up teleport when further than the follow distance for 4 s (not while fighting)."),
    ("fol_d", "Follow", "follow distance", "int", 150, 2000, "Units (40 = 1 m). Humanness adds a random 0..2x looseness per computer, so they spread out."),
    ("rev_on", "Revive", "revive players", "bool", 0, 1, "REAL via zm_blackwing_computers.gsc (teleport next to the downed player + self revive)."),
    ("rev_pri", "Revive", "revive priority", "choice", 1, 3, "1 low = 5 s, 2 normal = 3 s, 3 high = 1.5 s before the revive; humanness adds a look-around (up to +1 s)."),
    ("rev_max", "Revive", "max revive distance", "int", 200, 20000, "Published as dvar bw_comp_revive_max. zm_blackwing_computers.gsc does NOT read it yet (it always sends the nearest computer)."),
    ("tgt", "Target", "target choice", "choice", 1, 3, "PARTIAL: 1 closest, 2 most dangerous (highest max health), 3 protect host (the zombie nearest the host). Sets .favoriteenemy (needs an in-game test)."),
    ("sight", "Target", "sight range", "int", 200, 3000, "Units a computer looks for zombies (hotheads x1.2)."),
    ("dmg", "Target", "hit strength %", "int", 10, 500, "REAL: a computer's hits x this % (damage callback). 100 = normal."),
    ("react", "Target", "reaction delay ms", "int", 0, 5000, "Time before a newly seen zombie becomes its target; humanness adds up to the same again at random."),
    ("miss", "Target", "miss chance %", "int", 0, 90, "REAL: % of hits that only graze (1 damage), scaled by humanness/50 - imperfect aim."),
    ("hum", "Human", "humanness 0-100", "int", 0, 100, "Like real people: random reaction spread, misses, loose follow, a pause at round start, look-around before revives, exploring."),
    ("buy_on", "Buying", "buy things", "bool", 0, 1, "Each computer has a wallet: start points + points per kill + round bonus."),
    ("b_door", "Buying", "open doors", "bool", 0, 1, "REAL: the closed door next to it opens (doorbuy::doorbuy_used). Who pays: global 'door_pay'."),
    ("b_wall", "Buying", "wall guns", "bool", 0, 1, "SIM: buys the next wall-gun tier = harder hits (zombie bodies hold no guns)."),
    ("b_perk", "Buying", "perks", "bool", 0, 1, "SIM: perks in the order list = buffs (health, damage, regen, revive time)."),
    ("b_pap", "Buying", "Pack-a-Punch", "bool", 0, 1, "SIM: hits x pap_mult % once bought."),
    ("b_box", "Buying", "mystery box", "bool", 0, 1, "SIM: only when rich (box_rich): +5 % damage."),
    ("lim", "Buying", "spend limit / round", "int", 0, 100000, "Most points it spends in one round."),
    ("keep", "Buying", "keep points", "int", 0, 50000, "Never spends below this (kept for later, like BO3 reserve_points)."),
    ("ret_on", "Retreat", "retreat when hurt", "bool", 0, 1, "REAL: jumps back behind its leader (careful ones 15 % earlier)."),
    ("ret_hp", "Retreat", "retreat below health %", "int", 5, 95, "Health % that counts as hurt."),
    ("ret_n", "Retreat", "zombies close", "int", 1, 20, "Zombies within 300 units needed to retreat."),
    ("kite_on", "Retreat", "avoid trains", "bool", 0, 1, "REAL: a crowd around it -> out to the leader's side."),
    ("kite_n", "Retreat", "train size", "int", 2, 40, "Zombies within the train radius (hotheads +2)."),
    ("kite_r", "Retreat", "train radius", "int", 100, 1000, "Units."),
    ("pu_on", "Power-ups", "pick up power-ups", "bool", 0, 1, "PARTIAL: a power-up near it is carried to the nearest player (needs an in-game test)."),
    ("pu_r", "Power-ups", "power-up reach", "int", 50, 2000, "Units."),
    ("ee_on", "EE help", "stay out of the way", "bool", 0, 1, "REAL: while an Easter egg step runs (bw_ee_state), keeps ee_r away from the players."),
    ("ee_r", "EE help", "EE distance", "int", 50, 1000, "Units."),
    ("chat_on", "Chat", "chat lines", "bool", 0, 1, "REAL: text on events (chatty x2, quiet x0.5). Hero lines from the Voice Maker data come first."),
    ("chat_pct", "Chat", "chat chance %", "int", 0, 100, "Chance per event (cool-downs: chat_cd per computer, chat_gcd for everyone)."),
    ("uns_on", "Unstuck", "unstuck", "bool", 0, 1, "REAL: hardly moved for N s while away from its leader -> teleport next to it."),
    ("uns_s", "Unstuck", "stuck seconds", "int", 2, 60, "Seconds."),
    ("exp_on", "Human", "explore nearby", "bool", 0, 1, "EXPERIMENTAL: writes a walk goal; only the optional move probe (setgoalpos) walks it."),
    ("exp_pct", "Human", "explore chance %", "int", 0, 100, "Chance per calm think (x humanness)."),
    ("strafe", "Human", "strafe while fighting", "bool", 0, 1, "EXPERIMENTAL: side-step goal next to its target; only the move probe walks it."),
]
FIELD_KEYS = [f[0] for f in FIELDS]
FIELD_BY_KEY = {f[0]: f for f in FIELDS}

GLOBALS = [
    ("tick_ms", 100, 2000, "Brain tick (ms). Every tick at most max_tick computers think."),
    ("max_tick", 1, 250, "Thinks per tick (CPU cap). 16 per 250 ms = 64 thinks a second (enough for 100 computers)."),
    ("near_ms", 250, 10000, "How often a computer near the players thinks (ms)."),
    ("far_ms", 500, 20000, "How often a far computer thinks (ms)."),
    ("far_u", 500, 20000, "Further than this from its leader = far (units)."),
    ("full_cap", 0, 250, "Card slots up to this get the full brain; higher slots a lite brain (follow + unstuck + stats)."),
    ("start_pts", 0, 50000, "Wallet at the start."),
    ("kill_pts", 0, 1000, "Points per kill."),
    ("round_pts", 0, 10000, "Bonus each new round."),
    ("door_from", 1, 100, "First round it buys doors (BO3 door_from_round)."),
    ("max_perks", 0, 20, "Most perks per computer."),
    ("pbot_rev_s", 0, 120, "A downed REAL player bot is revived automatically after this many seconds (0 = off; the game's Healing Aura revive call, move bundle)."),
    ("ee_help_default", 0, 1, "1 = the EE helper is ON unless the switch file or dvar bw_bb_ee_help says 0 (turn on once it is tested)."),
    ("comp_regen", 0, 500, "Health a second every computer heals (on top of perk regen); 0 = none."),
    ("comp_hp", 0, 100000, "Health a computer gets when it joins (0 = leave the zombie body's own; they died in ~1-2 min on Ashes 11-29)."),
    ("pap_cost", 0, 50000, "Pack-a-Punch price."),
    ("pap_mult", 100, 1000, "Pack-a-Punch hit strength %."),
    ("pap_from", 1, 100, "First round it Pack-a-Punches."),
    ("box_cost", 0, 50000, "Box price."),
    ("box_rich", 0, 100000, "Box only with at least this much."),
    ("chat_cd", 0, 600, "Seconds between two lines of one computer."),
    ("chat_gcd", 0, 120, "Seconds between any two computer lines (71 computers must not spam)."),
    ("chat_screen", 0, 1, "1 = lines also on screen (iprintln)."),
    ("stall_s", 3, 120, "Watchdog: restart the brain loop when it has not beaten for this long."),
    ("out_s", 1, 120, "Seconds between two results-file writes."),
]
GLOBAL_KEYS = [g[0] for g in GLOBALS]


# ===================================================================================================== defaults
def _profile(name, desc, mix, perks, pers="deal", **kv):
    p = {"name": name, "desc": desc, "mix": mix, "perks": list(perks), "pers": pers}
    base = {"fol_on": 1, "fol_d": 350, "rev_on": 1, "rev_pri": 2, "rev_max": 3000, "tgt": 1, "sight": 800, "dmg": 100,
            "react": 500, "miss": 10, "hum": 50, "buy_on": 1, "b_door": 1, "b_wall": 1, "b_perk": 1, "b_pap": 1,
            "b_box": 0, "lim": 4000, "keep": 1000, "ret_on": 1, "ret_hp": 35, "ret_n": 3, "kite_on": 1, "kite_n": 6,
            "kite_r": 260, "pu_on": 1, "pu_r": 250, "ee_on": 1, "ee_r": 150, "chat_on": 1, "chat_pct": 50,
            "uns_on": 1, "uns_s": 5, "exp_on": 1, "exp_pct": 20, "strafe": 1}
    base.update(kv)
    p.update(base)
    return p


def defaults():
    bo3 = _bo3_chat()
    chat = {
        "joined": ["Ready when you are.", "Reporting in.", "Good to see you. Need anything?"],
        "round_start": bo3.get("round_start") or ["Here they come!", "Next wave, get ready!"],
        "player_down": bo3.get("teammate_down") or ["Someone's down!", "We've got a man down!"],
        "player_revived": bo3.get("revive_done") or ["Got you up. Back in the fight.", "You're up. Watch yourself."],
        "perk_bought": ["Grabbing some upgrades.", "That's better.", "Perk-a-Cola, don't mind if I do."],
        "computer_down": bo3.get("downed") or ["I'm down! Need a revive!", "They got me! Help!"],
        "powerup": bo3.get("powerup_seen") or ["Max Ammo down! Grab it!", "Power-up, coming your way!"],
        "pap": ["Pack-a-Punched! This thing shreds now.", "Weapon upgraded - bring on the elites!", "Just hit Pack-a-Punch, I'll take point."],
        "door": ["Door's open! Push through!", "Got the door, watch the new spawns.", "Cleared the barrier - let's move up."],
        "retreat": ["Too many here, kiting back to the group!", "Regrouping - they're swarming my corner!", "Pulling back to reload, cover!"],
        "streak": ["On a tear! Dropping them left and right!", "12+ streak - keep 'em coming!", "Nobody's getting past this lane!"],
        "save": ["Got that one off your back!", "Watch your six - dropped him for you.", "Close call! I've got you covered."],
        "boss": ["Heavy contact! Focus fire on the big one!", "Elite on the field - aim for crits!", "Boss is pushing in, kite and burn it down!"],
        "reply": ["Copy that, right behind you.", "Nice! Keep the pressure on.", "Roger that, watching the flank.", "Good call, staying sharp."],
        "medic": ["Tossing you a field stim! Stay in the fight!", "Patched you up (+25 HP) - watch your flanks!", "Stim out, you're good to push!"],
        "share": ["Wired you 500 Essence - grab a perk or open a door!", "Sent you 500 Essence from my stash, spend it well!"],
        "last_z": ["Last couple zombies! Hold one if you need perks or Pack-a-Punch.", "Almost clear - tell me if you want to hit the box first."],
        "ammo_help": ["You're running dry! Tossing you a spare ammo pack!", "Dropped some reserve mags for you - keep firing!"],
        "milestone": ["Milestone round! This squad is locked in!", "Another 5 waves down - keep the upgrades rolling!"],
        "order_ack": ["Copy that! Moving on your order.", "Roger that, forming up now!"],
    }
    perks = [
        {"id": "juggernog", "name": "Juggernog", "cost": 2500, "effect": "health", "value": 100},
        {"id": "quick_revive", "name": "Quick Revive", "cost": 1500, "effect": "revive", "value": 500},
        {"id": "double_tap", "name": "Double Tap", "cost": 2000, "effect": "damage", "value": 25},
        {"id": "stamin_up", "name": "Stamin-Up", "cost": 2000, "effect": "regen", "value": 3},
        {"id": "deadshot", "name": "Deadshot", "cost": 1500, "effect": "damage", "value": 15},
        {"id": "phd_flopper", "name": "PhD Flopper", "cost": 2000, "effect": "health", "value": 25},
        {"id": "widows_wine", "name": "Widow's Wine", "cost": 4000, "effect": "regen", "value": 5},
    ]
    walls = [
        {"name": "SMG off the wall", "cost": 1000, "dmg": 10, "from": 2},
        {"name": "Assault rifle", "cost": 1500, "dmg": 15, "from": 4},
        {"name": "LMG", "cost": 3000, "dmg": 20, "from": 8},
    ]
    profiles = [
        _profile("Rookie", "New to zombies: slow to react, misses, revives late, saves its points.", 2,
                 ["juggernog", "quick_revive"], fol_d=500, rev_pri=1, rev_max=1500, tgt=1, sight=600, dmg=70,
                 react=900, miss=25, hum=80, b_door=0, b_wall=1, b_pap=0, lim=2000, keep=500, ret_on=0, kite_on=0,
                 pu_r=150, chat_pct=40, uns_s=8, exp_pct=30),
        _profile("Veteran", "Plays like a solid human teammate (the BO3 default).", 3,
                 ["juggernog", "quick_revive", "double_tap", "stamin_up"]),
        _profile("Elite", "Sweaty: fast, accurate, protects the host, buys everything.", 2,
                 ["juggernog", "double_tap", "quick_revive", "deadshot", "stamin_up"], fol_d=250, rev_pri=3,
                 rev_max=6000, tgt=3, sight=1000, dmg=140, react=200, miss=3, hum=25, b_box=1, lim=8000, keep=1500,
                 ret_hp=45, ret_n=2, kite_n=4, kite_r=300, pu_r=400, chat_pct=65, uns_s=3, exp_pct=10),
        _profile("Squad Pro", "Human-like co-op pro: bodyguard targeting, fast revives, active comms, buys perks/PaP/doors.", 3,
                 ["juggernog", "quick_revive", "double_tap", "stamin_up", "deadshot"], pers="chatty",
                 fol_d=280, rev_pri=3, rev_max=6000, tgt=3, sight=1100, dmg=125, react=220, miss=6, hum=45,
                 b_door=1, b_wall=1, b_perk=1, b_pap=1, b_box=1, lim=10000, keep=1000, ret_on=1, ret_hp=40,
                 ret_n=3, kite_on=1, kite_n=5, kite_r=280, pu_r=450, chat_pct=80, uns_s=3, exp_pct=15),
        _profile("Custom", "Your own mix (starts as a Veteran copy).", 0,
                 ["juggernog", "quick_revive", "double_tap", "stamin_up"]),
    ]
    return {
        "about": "Blackwing BOT BRAIN data (tools\\bot_brain_maker.pyw). Profiles drive the computer teammates through "
                 "zm_blackwing_botbrain.gsc; 'Write to mod' turns this file into the Kronos store kronos\\blackwing_botbrain\\brain.json.",
        "version": 1,
        "globals": {"tick_ms": 250, "max_tick": 16, "near_ms": 1000, "far_ms": 3000, "far_u": 2000, "full_cap": 24,
                    "start_pts": 500, "comp_hp": 1000, "comp_regen": 5, "pbot_rev_s": 6, "ee_help_default": 0, "kill_pts": 60, "round_pts": 200, "door_from": 2, "door_pay": "wallet",
                    "max_perks": 4, "pap_cost": 5000, "pap_mult": 200, "pap_from": 6, "box_cost": 950,
                    "box_rich": 3000, "chat_cd": 12, "chat_gcd": 4, "chat_screen": 1, "stall_s": 10, "out_s": 5},
        "personality_order": ["chatty", "hothead", "careful", "quiet"],
        "profiles": profiles,
        "assign": {"mode": "all", "all": "Veteran", "era": {}, "role": ["Veteran", "Elite", "Veteran", "Rookie"],
                   "slots": {}, "heroes": {}},
        "perks": perks,
        "walls": walls,
        "chat": chat,
        "chat_sounds": {},
        "hero_voice": True,
    }


def _bo3_chat():
    """the BO3 computer voice lines (sheets/computer_voice.json, read only) -> {kind: [lines]}"""
    root = bw_paths.bo3_project() if bw_paths and hasattr(bw_paths, "bo3_project") else None
    root = root or os.path.join(os.path.expanduser("~"), "Desktop", "zm_battlefront_outbreak", "zm_battlefront_outbreak")
    p = os.path.join(root, "sheets", "computer_voice.json")
    try:
        rows = json.load(open(p, encoding="utf-8-sig"))
        return {r["kind"]: [str(x) for x in r.get("lines", [])][:6] for r in rows if r.get("kind")}
    except (OSError, ValueError, KeyError, TypeError):
        return {}


# ===================================================================================================== load / save
def load():
    if not os.path.isfile(DATA):
        return defaults()
    try:
        with open(DATA, encoding="utf-8-sig") as fh:
            d = json.load(fh)
    except json.JSONDecodeError as e:
        raise BotBrainError("brain.json is not valid JSON: %s (line %d, column %d) -- fix that "
                            "spot, or delete the file and run: py -3 bot_brain_core.py defaults"
                            % (e.msg, e.lineno, e.colno))
    except UnicodeDecodeError as e:
        raise BotBrainError("brain.json is not valid UTF-8: %s -- re-save it as UTF-8" % e)
    except OSError as e:
        raise BotBrainError("brain.json cannot be read: %s (%s)" % (DATA, e))
    return normalize(d)


def normalize(d):
    # bot_brain_validate (merged 12-01): wrong shapes used to raise a raw
    # AttributeError here ({"profiles": "nope"}). Missing keys are still fine
    # -- defaults() fills them in below -- only wrong TYPES are an error.
    if not isinstance(d, dict):
        raise BotBrainError("brain.json: top level must be an object {...}, got %s"
                            % type(d).__name__)
    for _k, _t in (("profiles", list), ("globals", dict), ("assign", dict), ("chat", dict),
                   ("perks", list), ("walls", list)):
        if _k in d and not isinstance(d[_k], _t):
            raise BotBrainError("brain.json: '%s' must be %s, got %s"
                                % (_k, _t.__name__, type(d[_k]).__name__))
    if isinstance(d.get("profiles"), list):
        for _i, _p in enumerate(d["profiles"]):
            if not isinstance(_p, dict):
                raise BotBrainError("brain.json: profiles[%d] must be an object {...}" % _i)
    if isinstance(d.get("assign"), dict):
        for _k in ("era", "slots", "heroes"):
            if _k in d["assign"] and not isinstance(d["assign"][_k], dict):
                raise BotBrainError("brain.json: assign.%s must be an object {...}" % _k)
        if "role" in d["assign"] and not isinstance(d["assign"]["role"], list):
            raise BotBrainError("brain.json: assign.role must be a list of 4 profile names")
    base = defaults()
    for k, v in base.items():
        d.setdefault(k, copy.deepcopy(v))
    for k, v in base["globals"].items():
        d["globals"].setdefault(k, v)
    for p in d["profiles"]:
        ref = _profile("x", "", 1, [])
        for k in FIELD_KEYS + ["mix", "perks", "pers", "desc"]:
            p.setdefault(k, ref[k])
    for k in ("era", "slots", "heroes"):
        d["assign"].setdefault(k, {})
    d["assign"].setdefault("role", ["Veteran"] * 4)
    for ev in EVENTS:
        d["chat"].setdefault(ev, [])
    return d


def save(d, backup=True):
    if backup:
        bw_backup.backup([DATA], "botbrain_data", tool="bot_brain_maker")
    os.makedirs(os.path.dirname(DATA), exist_ok=True)
    tmp = DATA + ".tmp"
    with open(tmp, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(d, fh, indent=2, ensure_ascii=False)
        fh.write("\n")
    os.replace(tmp, DATA)


# ===================================================================================================== heroes
_HEROES_UNREADABLE = False  # set by heroes(): True when characters.json could not be read


def heroes():
    """[(idx, name, era, body, skin)] from data\\characters\\characters.json (idx 0 = RANDOM left out)"""
    try:
        d = json.load(open(CHAR_JSON, encoding="utf-8-sig"))
    except (OSError, ValueError):
        global _HEROES_UNREADABLE
        _HEROES_UNREADABLE = True
        return []
    _HEROES_UNREADABLE = False
    out = []
    for h in d.get("heroes", []):
        row = h.get("row") or {}
        i = h.get("idx", row.get("idx"))
        if not isinstance(i, int) or i < 1:
            continue
        out.append((i, str(row.get("name") or "HERO %d" % i), int(row.get("era") or 0), h.get("body") or "",
                    row.get("bo7_skin") or ""))
    return out


def _norm(s):
    return re.sub(r"[^a-z0-9]", "", str(s).lower())


def hero_voice_lines():
    """{hero idx: {our event: [lines]}} matched by name from the Voice Maker data"""
    try:
        vo = json.load(open(VO_JSON, encoding="utf-8-sig")).get("heroes", {})
    except (OSError, ValueError):
        return {}
    by_name = {}
    for key, e in vo.items():
        by_name[_norm(e.get("display") or key)] = e
    out = {}
    for idx, name, _era, _b, _s in heroes():
        e = by_name.get(_norm(name))
        if not e:
            continue
        ev = {}
        for ours, theirs in VO_EVENT.items():
            lines = [clean(x.get("text", "")) for x in e.get("lines", []) if x.get("event") == theirs]
            lines = [x for x in lines if x][:6]
            if lines:
                ev[ours] = lines
        if ev:
            out[idx] = ev
    return out


# ===================================================================================================== checks
def clean(s):
    return re.sub(r"[\r\n\t~]", " ", str(s)).replace('"', "'").strip()


def pnames(d):
    return [p["name"] for p in d["profiles"]]


def problems(d):
    """[(level, text)]"""
    out = []
    # bot_brain_validate (merged 12-01): grossly wrong shapes used to crash
    # here (AttributeError / TypeError). Report one error instead; the full
    # shape report lives in bot_brain_validate.load_checked().
    if not isinstance(d, dict):
        return [("error", "brain data must be an object {...}")]
    for _k in ("profiles", "perks", "walls"):
        if _k in d and not isinstance(d[_k], list):
            return [("error", "brain data: '%s' must be a list" % _k)]
    for _k in ("globals", "assign", "chat"):
        if _k in d and not isinstance(d[_k], dict):
            return [("error", "brain data: '%s' must be an object {...}" % _k)]
    if any(not isinstance(_p, dict) for _p in d["profiles"]):
        return [("error", "brain data: every profile must be an object {...}")]
    names = pnames(d)
    if not d["profiles"]:
        out.append(("error", "no profiles"))
    if len(set(n.lower() for n in names)) != len(names):
        out.append(("error", "two profiles have the same name"))
    for p in d["profiles"]:
        n = p.get("name", "?")
        if not re.fullmatch(r"[A-Za-z0-9 _\-]{1,24}", n or ""):
            out.append(("error", "profile name '%s': letters, digits, space, - or _ (max 24)" % n))
        for k, grp, label, kind, lo, hi, _tip in FIELDS:
            v = p.get(k)
            if not isinstance(v, int) or isinstance(v, bool):
                out.append(("error", "%s: %s must be a whole number" % (n, label)))
            elif not lo <= v <= hi:
                out.append(("error", "%s: %s = %s (allowed %s..%s)" % (n, label, v, lo, hi)))
        for pid in p.get("perks", []):
            if pid not in {x["id"] for x in d["perks"]}:
                out.append(("error", "%s: perk order names unknown perk '%s'" % (n, pid)))
        if p.get("pers") not in PERSONALITIES:
            out.append(("error", "%s: personality must be one of %s" % (n, ", ".join(PERSONALITIES))))
        if p.get("keep", 0) > 0 and p.get("lim", 0) == 0 and p.get("buy_on"):
            out.append(("warn", "%s: buying is on but the spend limit is 0" % n))
        if p.get("tgt") == 3 and not p.get("fol_on"):
            out.append(("warn", "%s: 'protect host' works best with follow on" % n))
    g = d["globals"]
    for k, lo, hi, _t in GLOBALS:
        v = g.get(k)
        if not isinstance(v, int) or isinstance(v, bool) or not lo <= v <= hi:
            out.append(("error", "global %s = %r (allowed %s..%s)" % (k, v, lo, hi)))
    if g.get("door_pay") not in ("wallet", "host", "free"):
        out.append(("error", "global door_pay must be wallet, host or free"))
    if isinstance(g.get("max_tick"), int) and isinstance(g.get("tick_ms"), int) and g["tick_ms"] > 0:
        per_s = g["max_tick"] * 1000.0 / g["tick_ms"]
        if per_s > 80:
            out.append(("warn", "%.0f thinks a second is a lot of script time; 64 covers 100 computers; above that thinks queue (slower, still safe)" % per_s))
    ids = [x.get("id") for x in d["perks"]]
    if len(set(ids)) != len(ids):
        out.append(("error", "two perks have the same id"))
    for x in d["perks"]:
        if not isinstance(x, dict):
            out.append(("error", "perk entry must be an object {...}"))
            continue
        if not re.fullmatch(r"[a-z0-9_]{1,32}", str(x.get("id", ""))):
            out.append(("error", "perk id '%s': a-z 0-9 _ only" % x.get("id")))
        if x.get("effect") not in EFFECTS:
            out.append(("error", "perk %s: effect must be %s" % (x.get("id"), ", ".join(EFFECTS))))
        if not isinstance(x.get("cost"), int) or not isinstance(x.get("value"), int):
            out.append(("error", "perk %s: cost and value are whole numbers" % x.get("id")))
    for w in d["walls"]:
        if not isinstance(w, dict):
            out.append(("error", "wall gun entry must be an object {...}"))
            continue
        if not all(isinstance(w.get(k), int) for k in ("cost", "dmg", "from")):
            out.append(("error", "wall gun %s: cost, dmg, from are whole numbers" % w.get("name")))
    a = d["assign"]
    if a.get("mode") not in ASSIGN_MODES:
        out.append(("error", "assign mode must be one of %s" % ", ".join(ASSIGN_MODES)))
    for where, v in [("all", a.get("all"))] + \
            [("era " + k, v) for k, v in (a["era"] if isinstance(a.get("era"), dict) else {}).items()] + \
            [("role %d" % (i + 1), v) for i, v in enumerate(a["role"] if isinstance(a.get("role"), list) else [])] + \
            [("computer " + k, v) for k, v in (a["slots"] if isinstance(a.get("slots"), dict) else {}).items()]:
        if v not in names:
            out.append(("error", "assignment %s names unknown profile '%s'" % (where, v)))
    for k in list(a["slots"] if isinstance(a.get("slots"), dict) else {}) + \
            list(a["heroes"] if isinstance(a.get("heroes"), dict) else {}):
        if not str(k).isdigit() or not 1 <= int(k) <= MAX_SLOTS:
            out.append(("error", "computer number '%s' must be 1..%d" % (k, MAX_SLOTS)))
    if a.get("mode") == "random" and not any(isinstance(p.get("mix"), int) and p.get("mix", 0) > 0
                                              for p in d["profiles"]):
        out.append(("error", "random mix: every profile has weight 0"))
    # --- extra checks (bot_brain_validate, merged 12-01): gaps problems() used to miss ---
    for _k in ("era", "slots", "heroes"):
        if _k in a and not isinstance(a.get(_k), dict):
            out.append(("error", "assign.%s must be an object {...}, got %s"
                                 % (_k, type(a.get(_k)).__name__)))
    # Era keys must be the NUMBER "0".."8": the Maker writes str(i), store_values()
    # passes the key through as as_era_<key>, and the GSC reads as_era_<hero era NUMBER>
    # (bwbb_pick_profile). A name key is silently ignored by the GSC, so it is an error.
    for _k in (a.get("era") if isinstance(a.get("era"), dict) else {}):
        if str(_k) not in {str(_i) for _i in range(len(ERA_NAMES))}:
            out.append(("error", "assign era key '%s': use the era number 0..%d (%s) -- the GSC "
                                 "looks up as_era_<number>, so a name key is silently ignored"
                                 % (_k, len(ERA_NAMES) - 1,
                                    ", ".join("%d=%s" % (_i, _n) for _i, _n in enumerate(ERA_NAMES)))))
    if not isinstance(a.get("role"), list) or len(a.get("role") or []) != 4:
        out.append(("error", "assign role must be a list of exactly 4 profiles "
                             "(one per squad position), got %r" % (a.get("role"),)))
    for _p in d["profiles"]:
        _mix = _p.get("mix")
        if not isinstance(_mix, int) or isinstance(_mix, bool) or not 0 <= _mix <= 99:
            out.append(("error", "%s: mix = %r (allowed 0..99; the store silently clamps "
                                 "negatives to 0)" % (_p.get("name", "?"), _mix)))
        _perks = _p.get("perks", [])
        if isinstance(_perks, list):
            _seen = set()
            for _pid in _perks:
                if _pid in _seen:
                    out.append(("error", "%s: perk order lists '%s' twice" % (_p.get("name", "?"), _pid)))
                _seen.add(_pid)
    _po = d.get("personality_order")
    if _po is not None:
        if not isinstance(_po, list):
            out.append(("error", "personality_order must be a list of personalities"))
        else:
            for _pers in _po:
                if _pers not in PERSONALITIES:
                    out.append(("error", "personality_order names unknown personality '%s' "
                                         "(one of %s)" % (_pers, ", ".join(PERSONALITIES))))
    for _w in d["walls"]:
        if not isinstance(_w, dict):
            continue
        for _k in ("cost", "dmg"):
            if isinstance(_w.get(_k), int) and not isinstance(_w.get(_k), bool) and _w[_k] < 0:
                out.append(("error", "wall gun %s: %s = %s (must be >= 0)"
                                     % (_w.get("name"), _k, _w[_k])))
        if isinstance(_w.get("from"), int) and not isinstance(_w.get("from"), bool) \
                and not 1 <= _w["from"] <= 100:
            out.append(("error", "wall gun %s: from = %s (must be 1..100)"
                                 % (_w.get("name"), _w["from"])))
    hid = {h[0] for h in heroes()}
    for k, v in (a["heroes"] if isinstance(a.get("heroes"), dict) else {}).items():
        if not isinstance(v, int) or (hid and v not in hid):
            out.append(("error", "computer %s: hero %r is not in characters.json" % (k, v)))
    if _HEROES_UNREADABLE and a.get("heroes"):
        out.append(("warn", "characters.json unreadable: hero assignments not checked"))
    for ev, lines in (d["chat"] if isinstance(d.get("chat"), dict) else {}).items():
        if ev not in EVENTS:
            out.append(("warn", "chat event '%s' is never sent by the brain" % ev))
        for ln in lines:
            if len(ln) > 160:
                out.append(("warn", "chat %s: a line is longer than 160 letters" % ev))
    for ev, slot in (d.get("chat_sounds") if isinstance(d.get("chat_sounds"), dict) else {}).items():
        if slot and not re.fullmatch(r"[A-Za-z0-9_]{1,64}", slot):
            out.append(("error", "chat sound for %s: Sound Maker slot id letters/digits/_ only" % ev))
    return out


# ===================================================================================================== store
ENEMIES_JSON = os.path.join(WORKBENCH, "data", "enemies", "enemies.json")
# hero -> Star Wars zombie look class (the classes of data\enemies\enemies.json star_wars_zombies), first match wins
HERO_CLASS_WORDS = [
    ("trooper_heavy", r"\barc\b|heavy|dark trooper|death trooper|mandalor|boba|jango|mando|commando|purge|shock"),
    ("droid", r"droid|\bhk\b|hk-|\bb1\b|\bb2\b|\big-|\bbx\b|magnaguard|grievous|\bk-2|\bkx\b|probe"),
    ("snow", r"snow|hoth"),
    ("officer", r"officer|admiral|\bmoff\b|general|tarkin|royal guard|krennic|imperial|governor|thrawn|director"),
    ("pilot", r"pilot|\btie\b|x-wing|wedge|biggs"),
    ("creature", r"wookie|wookiee|chewbacca|gamorrean|rakghoul|tusken|jawa|ewok|trandoshan|bossk"),
    ("trooper_white", r"trooper|clone|\brex\b|\bcody\b|commander|engineer|scout|sergeant|captain|\bbad batch|echo|fives|hunter|wrecker|tech\b|crosshair"),
    ("robed", r"jedi|sith|darth|vader|kenobi|obi-wan|skywalker|anakin|yoda|windu|ahsoka|maul|dooku|emperor|palpatine|sidious|kylo|\brey\b|revan|kestis|starkiller|\bkyle\b|katarn|\bmara\b|\bkota\b|satele|malgus|kreia|jaden|aayla|ki-adi|mundi|inquisitor|knight|master|padawan|plo koon|luminara|barriss|qui-gon|ventress|savage|bastila|exile|nihilus|sion|marr|snoke|ben solo"),
]


def hero_class(name, era=0):
    """the Star Wars zombie class whose bodies stand in for this hero on a map that lacks its own body"""
    if not era:
        return "rebel"   # CALL OF DUTY era: soldiers
    low = str(name).lower()
    for cls, rx in HERO_CLASS_WORDS:
        if re.search(rx, low):
            return cls
    return "rebel"


def sw_bodies():
    """{"<map>_<class>" | "any_<class>": ["body:attach" ...]} from the swz data (only non-full-body rows)"""
    try:
        d = json.load(open(ENEMIES_JSON, encoding="utf-8-sig")).get("star_wars_zombies", {})
    except (OSError, ValueError):
        return {}
    per = {}
    anyl = {}
    for b in d.get("bodies", []):
        if b.get("full_body"):
            continue
        cell = "%s:%s" % (b["body"], b["attach"]) if b.get("attach") else b["body"]
        if b.get("map") == "any":
            anyl.setdefault(b["class"], []).append(cell)
        else:
            per.setdefault((b["map"], b["class"]), []).append(cell)
    res = {}
    for (mp, cls), rows in per.items():
        res["%s_%s" % (mp, cls)] = rows + anyl.get(cls, [])
    for cls, rows in anyl.items():
        res["any_" + cls] = rows
    return res


# 11-29 (rig test: setmodel body_c_sat_usa_pl_jack_base + the host's head on a computer works): a hero's BO7 operator
# look = the skin's own models by BO7 naming: <x>_skin -> body_c_<x> + head_c_<x> (zm_blackwing_heroes.gsc maps the
# other way). Forge lists almost all of them as "cosmetic (does not spawn in a match)" (689 of 735 hero skins), so the
# GSC only setmodels one that this map loads; else the stock operator body every mode loads (jack / jill base).
GENERIC_OP = {"m": ("body_c_sat_usa_pl_jack_base", "head_c_sat_usa_pl_jack_base"),
              "f": ("body_c_sat_usa_pl_jill_base", "head_c_sat_usa_pl_jill_base")}
FEMALE_WORDS = r"leia|ahsoka|\brey\b|\bmara\b|aayla|satele|\blana\b|padm|amidala|jyn|sabine|hera\b|ventress|barriss|luminara|bastila|kreia|visas|mission vao|ziost|shae vizla|bo-katan|fennec|cara dune|qi'ra|iden|zare|jill|female|woman|\bher\b|queen|princess|lady|mother|sister|nightsister|merrin|cere|trilla|second sister|kira|jaina|jade|\bjuno\b|vette|elara|tharan|risha|akaavi|kaliyo|temple|amber|maya|scarlet|purple|magenta|iris|brie|raven"


def hero_gender(name):
    return "f" if re.search(FEMALE_WORDS, str(name).lower()) else "m"


def _state(model):
    """"any" | comma list of zm maps | "cos" (cosmetic / unknown: never setmodel it without the try switch)"""
    if _AI is None:
        body_maps("c_sat_zmb_x")   # loads the index
    e = _AI.get(model) if _AI else None
    if not e:
        return "cos"
    maps = e.get("maps") or []
    if "zm_all" in maps or "every_mode" in maps:
        return "any"
    zm = [m for m in maps if m.startswith("zm_")]
    return ",".join(zm) if zm else "cos"


def operator_look(skin):
    """"body;head;body_state;head_state" for a hero's BO7 operator skin, "-" when it has none"""
    if not skin or not skin.endswith("_skin"):
        return "-"
    base = skin[:-len("_skin")]
    b, h = "body_c_" + base, "head_c_" + base
    if _AI is None:
        body_maps("c_sat_zmb_x")
    if not _AI or not _AI.get(b):
        return "-"
    hs = _state(h) if _AI.get(h) else "none"
    return "%s;%s;%s;%s" % (b, h if _AI.get(h) else "-", _state(b), hs)


ZM_MAPS = ["zm_sat_firefly", "zm_sat_hornet", "zm_sat_locust", "zm_sat_mantis", "zm_sat_ruby", "zm_sat_scarab", "zm_sat_ztron4"]
OP_BODY = re.compile(r"^body_c_(?:sat|t10)_[a-z]+_pl_[a-z0-9_]+$")
OP_SKIP = re.compile(r"scorestreak|juggerbot|viewlegs")


def operator_pool():
    """{map: ["body:head:g", ...]} player-rig operator bodies Forge lists on that Zombies map (or every mode) whose own head
    (head_c_<x>, _high, _clean) is loaded there too. 11-29: setmodel to a model the map does not load crashes at
    cod25-cod.exe+abd7e00, so nothing else."""
    if _AI is None:
        body_maps("c_sat_zmb_x")
    if not _AI:
        return {}
    out = {m: [] for m in ZM_MAPS}
    for e in _AI.search("body", ""):
        b = e["name"]
        if not OP_BODY.match(b) or OP_SKIP.search(b):
            continue
        bs = _state(b)
        if bs == "cos":
            continue
        base = b[len("body_c_"):]
        g = hero_gender(base.replace("_", " "))
        for mp in ZM_MAPS:
            if bs != "any" and mp not in bs.split(","):
                continue
            head = None
            for h in ("head_c_" + base, "head_c_" + base + "_high", "head_c_" + base + "_clean"):
                if _AI.get(h):
                    hs = _state(h)
                    if hs == "any" or mp in hs.split(","):
                        head = h
                        break
            if head:
                out[mp].append("%s:%s:%s" % (b, head, g))
    return {m: sorted(set(x)) for m, x in out.items() if x}


def vo_table():
    """{hero idx: full 64-bit alias hash} - one installed 'hero_dealt' (else round_start) line per Voice Maker hero"""
    try:
        plan = json.load(open(os.path.join(WORKBENCH, "data", "voice_maker", "vo_plan.json"), encoding="utf-8-sig"))["ops"]
        lines = json.load(open(VO_JSON, encoding="utf-8-sig"))["heroes"]
        real = json.load(open(os.path.join(WORKBENCH, "data", "bo7_vo_slots_real.json"), encoding="utf-8-sig"))
    except (OSError, ValueError, KeyError):
        return {}
    full = {}
    for ev in real.get("events", []):
        for op, o in (ev.get("operators") or {}).items():
            if o.get("alias_hash") and o.get("fnv64_full"):
                full[o["alias_hash"]] = o["fnv64_full"]
    installed = set()
    for f in glob.glob(os.path.join(KRONOS, "Assets", "Audio", "**", "hash_*.ogg"), recursive=True):
        installed.add(os.path.basename(f)[5:-4].lower())
    ev_of = {l["id"]: l["event"] for e in lines.values() for l in e.get("lines", [])}
    disp = {k: e.get("display") or k for k, e in lines.items()}
    by_name = {}
    for idx, name, _e, _b, _s in heroes():
        by_name.setdefault(_norm(name), idx)
    out = {}
    for op, d in plan.items():
        hk = d.get("hero")
        idx = by_name.get(_norm(disp.get(hk, hk)))
        if not idx:
            continue
        pick = None
        for want in ("hero_dealt", "round_start"):
            for alias, lid in sorted((d.get("slots") or {}).items()):
                if lid and ev_of.get(lid) == want and alias.lower() in installed and alias in full:
                    pick = full[alias]
                    break
            if pick:
                break
        if pick:
            out[idx] = pick
    return out


def write_vo_table(log=print):
    """rewrites the generated block at the end of the brain GSC (backup first). True when the file changed."""
    if not os.path.isfile(BRAIN_GSC):
        raise BotBrainError("brain GSC not found: %s -- run: py -3 gsc_bundle.py install / "
                            "re-fetch the mod (the brain GSC must exist before the voice "
                            "table can be written)" % BRAIN_GSC)
    try:
        t = open(BRAIN_GSC, encoding="utf-8").read()
    except OSError as e:
        raise BotBrainError("brain GSC cannot be read: %s (%s)" % (BRAIN_GSC, e))
    a, b = t.find("// BEGIN BWBB VO TABLE"), t.find("// END BWBB VO TABLE")
    if a < 0 or b < 0:
        log("warn  no generated VO block in the brain GSC")
        return False
    vt = vo_table()
    body = ["// BEGIN BWBB VO TABLE", "bwbb_vo_table()", "{", "    level.bwbb_vo = [];"]
    for idx in sorted(vt):
        body.append('    level.bwbb_vo[%d] = #"hash_%s";' % (idx, vt[idx]))
    body.append("}")
    new = t[:a] + "\n".join(body) + "\n" + t[b:]
    if new == t:
        return False
    bw_backup.backup([BRAIN_GSC], "botbrain_vo", tool="bot_brain_maker")
    with open(BRAIN_GSC, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(new)
    log("OK    hero voice table: %d heroes have a spawn line (Voice Maker packs installed)" % len(vt))
    return True


# 11-29 (Admiral Saul Karath got c_sat_zmb_farm_zombie_shirtless_male): never a hero's OWN body (stand-ins keep them)
BAD_LOOK = re.compile(r"shirtless|underwear|boxer|naked|nude|briefs|bikini|_shorts")

_AI = None
SAFE_BODY = re.compile(r"^c_sat_zmb_")
UNSAFE_RIG = re.compile(r"abom|mangler|mimic|dog|hound|worm|amalgam|parasite|vermin|disciple|mech|juggerbot|raptor|npc|_pl_|callisto|galileo|neptune|viper|phobos|europa|hermes|aeon|uranus|wither|karkinos|methone|shade|ghoul|orion|boss|hvt|zursa|scorpio|_body$|virgil|dark_heart|zmb_cat|helmet|armor_pecs")


def body_maps(model):
    """"any" | [maps] the model loads on (asset index, Forge lists) | None (unknown or cosmetic: never setmodel it)"""
    global _AI
    if _AI is None:
        try:
            import asset_index
            _AI = asset_index
        except Exception:  # noqa: BLE001
            _AI = False
    if not _AI:
        return None
    if not SAFE_BODY.match(model or "") or UNSAFE_RIG.search(model):
        return None   # only human-rig zombie bodies on a zombie AI (as sw_zombie_map.py: no player / civilian / boss rigs)
    e = _AI.get(model)
    if not e:
        return None
    maps = e.get("maps") or []
    if "zm_all" in maps or "every_mode" in maps:
        return "any"
    maps = [m for m in maps if m.startswith("zm_")]
    return maps or None


def store_values(d):
    v = {}
    g = d["globals"]
    for k in GLOBAL_KEYS:
        v[k] = str(int(g[k]))
    v["door_pay"] = g["door_pay"]
    names = pnames(d)
    v["np"] = str(len(d["profiles"]))
    for i, p in enumerate(d["profiles"], 1):
        v["p%d" % i] = p["name"]
        for k in FIELD_KEYS:
            v["p%d_%s" % (i, k)] = str(int(p[k]))
        v["p%d_perks" % i] = ",".join(p["perks"]) or "-"
        v["p%d_pers" % i] = p["pers"]
    v["pers"] = ",".join(d.get("personality_order") or ["chatty", "hothead", "careful", "quiet"])
    a = d["assign"]
    v["assign"] = a["mode"]
    v["as_all"] = str(names.index(a["all"]) + 1) if a["all"] in names else "1"
    mix = []
    for i, p in enumerate(d["profiles"], 1):
        mix += [str(i)] * max(0, int(p.get("mix", 0)))
    v["mix"] = ",".join(mix or ["1"])
    for e, pn in a["era"].items():
        if pn in names:
            v["as_era_%s" % e] = str(names.index(pn) + 1)
    for m, pn in enumerate(a["role"][:4], 1):
        if pn in names:
            v["as_role_%d" % m] = str(names.index(pn) + 1)
    for s, pn in a["slots"].items():
        if pn in names:
            v["as_slot_%s" % s] = str(names.index(pn) + 1)
    for s, h in a["heroes"].items():
        v["hp_%s" % s] = str(int(h))
    v["nperk"] = str(len(d["perks"]))
    for i, x in enumerate(d["perks"], 1):
        v["perk%d" % i] = "%s|%s|%d|%s|%d" % (x["id"], clean(x["name"]).replace("|", "/"), x["cost"], x["effect"], x["value"])
    v["nwall"] = str(len(d["walls"]))
    for i, w in enumerate(d["walls"], 1):
        v["wall%d" % i] = "%s|%d|%d|%d" % (clean(w["name"]).replace("|", "/"), w["cost"], w["dmg"], w["from"])
    for ev in EVENTS:
        lines = [clean(x) for x in d["chat"].get(ev, []) if clean(x)]
        if lines:
            v["ch_" + ev] = "~".join(lines)
        snd = (d.get("chat_sounds") or {}).get(ev)
        if snd:
            v["cs_" + ev] = snd
    hs = heroes()
    era = {}
    pool = []
    # 11-29 (17:20 crash: Luke's Hornet-only body setmodel'd on Ashes): every body with the maps it loads on, from the
    # asset index (Forge lists). "any" = every Zombies map; cosmetic / unknown bodies are dropped ("-").
    stand = {}
    for idx, name, e, body, skin in hs:
        era[idx] = e
        maps = body_maps(body) if body and not BAD_LOOK.search(body) else None
        if maps is None:
            body = ""
            mtxt = "-"
        else:
            mtxt = "any" if maps == "any" else ",".join(maps)
            for m in ([("any")] if maps == "any" else maps):
                stand.setdefault(m, set()).add(body)
        v["hb_%d" % idx] = "%s|%d|%s|%s|%s|%s|%s|%s" % (clean(name).replace("|", "/"), e, body or "-", skin or "-", mtxt,
                                                      hero_class(name, e), operator_look(skin), hero_gender(name))
        if body or skin:
            pool.append(str(idx))
    # the Star Wars zombie bodies per map and class (zm_blackwing_enemies swz applies these safely); full bodies left out
    for key, rows in sw_bodies().items():
        v["swb_" + key] = ",".join(rows)
    for mp, cells in operator_pool().items():
        v["opool_" + mp] = ",".join(cells)
    anyb = sorted(stand.get("any", set()))
    v["lbody_any"] = ",".join(anyb)
    for m, bs in stand.items():
        if m != "any":
            v["lbody_" + m] = ",".join(sorted(bs | set(anyb)))
    top = max(era) if era else 0
    v["hero_era"] = ",".join(str(era.get(i, 0)) for i in range(top + 1))
    v["looks_rand"] = ",".join(pool)
    if d.get("hero_voice", True):
        for idx, evs in hero_voice_lines().items():
            for ev, lines in evs.items():
                v["hv_%d_%s" % (idx, ev)] = "~".join(lines)
    return v


def store_json(d):
    return {"dvars": {}, "values": store_values(d), "version": 1}


# ===================================================================================================== compile checks
def acts_exe():
    if bw_paths:
        return bw_paths.acts()
    p = os.path.join(KRONOS, "tools", "acts.exe")
    return p if os.path.isfile(p) else None


GSC_KEYWORDS = {"if", "for", "while", "return", "switch", "foreach", "waittill", "thread", "wait", "case", "isdefined",
                "else", "notify", "endon"}
_corpus = None


def _bare_calls(text):
    code = re.sub(r"//[^\n]*", "", text)
    code = re.sub(r'"(?:[^"\\]|\\.)*"', '""', code)
    defs = set(re.findall(r"^\s*(?:autoexec\s+)?([A-Za-z_]\w*)\s*\([^;{]*\)\s*$", code, re.M))
    calls = set(m.group(1).lower() for m in re.finditer(r"(?<![\w:.&])([A-Za-z_]\w*)\s*\(", code))
    low = {x.lower() for x in defs}
    return sorted(c for c in calls if c not in GSC_KEYWORDS and c not in low)


def builtin_audit(text):
    """bare calls that no working mod uses - our own bot files do NOT count as proof"""
    global _corpus
    if _corpus is None:
        parts = []
        for p in ([p for p in glob.glob(os.path.join(KRONOS, "mods", "*", "scripts", "*.gsc")) if not os.path.basename(p).lower().startswith("zm_bwb_")] + glob.glob(os.path.join(KRONOS, "mods", "*", "gsc_src", "*.gsc"))):
            if os.path.basename(p).lower() in OWN_GSC:
                continue
            try:
                parts.append(open(p, encoding="utf-8", errors="replace").read().lower())
            except OSError:
                pass
        _corpus = "\n".join(parts)
    return [c for c in _bare_calls(text) if not re.search(r"(?<![\w:.])" + re.escape(c) + r"\s*\(", _corpus)]


def compile_check(path, allow_unproven=()):
    """[(ok, text)] for one GSC file"""
    res = []
    name = os.path.basename(path)
    try:
        text = open(path, encoding="utf-8").read()
    except OSError as e:
        return [(False, "%s: cannot read (%s)" % (name, e))]
    if text.startswith("\ufeff"):
        res.append((False, name + ": starts with a UTF-8 BOM"))
    unknown = builtin_audit(text)
    hard = [u for u in unknown if u not in allow_unproven]
    soft = [u for u in unknown if u in allow_unproven]
    res.append((not hard, name + ": every bare builtin is used by a working mod" if not hard else
                name + ": builtins NOT seen in any working mod: " + ", ".join(hard)))
    if soft:
        res.append((True, name + ": EXPERIMENTAL builtin(s) kept in their own file on purpose: " + ", ".join(soft)))
    acts = acts_exe()
    if not acts:
        res.append((True, name + ": SKIP compile - acts.exe not found"))
        return res
    out = os.path.join(STAGE, "compiled", os.path.splitext(name)[0])
    os.makedirs(os.path.dirname(out), exist_ok=True)
    for f in glob.glob(out + ".gscc"):
        os.remove(f)
    r = subprocess.run([acts, "-t", "gscc", "-g", "bo7_19", "-p", "pc", "-o", out, path], capture_output=True,
                       text=True, cwd=os.path.dirname(acts), creationflags=NOWIN, errors="replace")
    gscc = out + ".gscc"
    if r.returncode != 0 or not os.path.isfile(gscc):
        res.append((False, name + ": COMPILE FAILED: " + ((r.stdout or "") + (r.stderr or "")).strip()[-900:]))
        return res
    res.append((True, name + ": compiles (acts gscc -g bo7_19 -p pc, %d bytes)" % os.path.getsize(gscc)))
    asm = out + "_asm"
    shutil.rmtree(asm, ignore_errors=True)
    subprocess.run([acts, "-t", "gscd", "-a", "-o", asm, gscc], capture_output=True, text=True,
                   cwd=os.path.dirname(acts), creationflags=NOWIN, errors="replace")
    zero, files = 0, 0
    for root, _d, fs in os.walk(asm):
        for fn in fs:
            files += 1
            zero += len(re.findall(r"\bGetZero\b", open(os.path.join(root, fn), encoding="utf-8", errors="replace").read()))
    res.append((zero == 0 and files > 0, name + (": GetZero = %d (no literal zero)" % zero if files else ": gscd wrote nothing")))
    return res


def run_checks(d, log=print, with_move=None):
    lines, ok = [], True
    for lv, t in problems(d):
        if lv == "error":
            ok = False
        lines.append(("ERROR " if lv == "error" else "warn  ") + t)
    files = [(BRAIN_GSC, ())]   # the hero looks live in the brain file too (Kronos links only 66 GSC files)
    if with_move is None:
        with_move = os.path.isfile(MOVE_GSC)
    if with_move:
        files.append((MOVE_GSC if os.path.isfile(MOVE_GSC) else MOVE_SRC, MOVE_UNPROVEN))
    if os.path.isfile(PROBE_GSC):
        files.append((PROBE_GSC, ("getmaxagents", "getfreeagentcount")))
    for path, allow in files:
        for good, t in compile_check(path, allow):
            ok = ok and good
            lines.append(("OK    " if good else "FAIL  ") + t)
    v = store_values(d)
    lines.append("OK    store: %d values (%d profiles, %d heroes, %d hero chat lines)" % (
        len(v), len(d["profiles"]), sum(1 for k in v if k.startswith("hb_")), sum(1 for k in v if k.startswith("hv_"))))
    for ln in lines:
        log(ln)
    return ok, lines


def write_to_mod(d, log=print):
    changed = write_vo_table(log)
    ok, _ = run_checks(d, log)
    if ok and changed:
        log("GSC changed: running gsc_bundle.py install")
        ok = bundle_install(log)
    if not ok:
        log("NOT written: fix the errors above first")
        return False
    bid = bw_backup.backup([STORE, DATA], "botbrain", tool="bot_brain_maker")
    log("backup " + bid)
    save(d, backup=False)
    os.makedirs(os.path.dirname(STORE), exist_ok=True)
    tmp = STORE + ".tmp"
    with open(tmp, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(store_json(d), fh, indent=4, ensure_ascii=False)
        fh.write("\n")
    os.replace(tmp, STORE)
    log("written " + STORE + " (the brain reads it at the next match load)")
    return True


# ===================================================================================================== switches
def read_cfg():
    if not os.path.isfile(CFG):
        return None
    try:
        return json.load(open(CFG, encoding="utf-8")).get("values", {})
    except (OSError, ValueError):
        return {"run": "unreadable"}


def switch_on(looks=None, move=None, debug=None, log=print, spawn=None, kinds=None, kind=None, risky=None, rig=None, rig_body=None, ee_help=None, zcap=None, zfill=None, zomb_team=None, allperks=None):
    """Switch the Bot Brain on, MERGING with the existing settings file.

    Only the arguments actually passed are overwritten; every other key
    (prep, kind, player_risky, spawn, kinds, and any future keys) is kept
    from the existing file (bot_switch_preserve.merge_switch_on).  None
    means "not passed, preserve" -- so the Maker's toggle_test, which
    passes only looks / move / spawn, no longer wipes a player-bots
    experiment set by player_bots_switch.py.  With no existing file the
    old defaults apply.  A corrupt existing file logs a named
    BotSwitchError and returns False, leaving the file untouched.
    """
    try:
        doc = bot_switch_preserve.merge_switch_on(
            CFG, looks=looks, move=move, debug=debug, spawn=spawn, kinds=kinds, kind=kind,
            risky=risky, rig=rig, rig_body=rig_body, ee_help=ee_help, zcap=zcap,
            zfill=zfill, zomb_team=zomb_team, allperks=allperks)
    except bot_switch_preserve.BotSwitchError as exc:
        log("ERROR BotSwitchError: %s (settings file left unchanged)" % exc)
        return False
    bw_backup.backup([CFG, MOVE_GSC], "botbrain_switch", tool="bot_brain_maker")
    bot_switch_preserve.write_settings(CFG, doc)
    v = doc["values"]
    set_move_file(v.get("move") == "1", log)
    log("switch ON: brain%s%s%s -> %s" % (" + hero looks" if v.get("looks") == "1" else "",
                                          " + move probe" if v.get("move") == "1" else "",
                                          (" + spawn %s computers" % v.get("spawn"))
                                          if v.get("spawn") not in (None, "", "0") else "", CFG))
    return True


def switch_off(log=print):
    bw_backup.backup([CFG, MOVE_GSC], "botbrain_switch", tool="bot_brain_maker")
    if os.path.isfile(CFG):
        os.remove(CFG)
    try:
        os.rmdir(os.path.dirname(CFG))
    except OSError:
        pass
    log("switch OFF (no %s)" % CFG)
    # Footgun: deleting the settings file does NOT clear Kronos lobby bots.
    # Warn only -- do NOT change test_bots here, so no behaviour is silently changed.
    bot_switch_preserve.test_bots_warning(PROGRESSION, log=log)


def set_move_file(on, log=print):
    """11-29 (bundler): the move probe sits in gsc_src as its own bundle zm_bwb_botmove and is switched by values.move"""
    if on and not os.path.isfile(MOVE_GSC):
        if not os.path.isfile(MOVE_SRC):
            raise BotBrainError("move probe source not found: %s -- the experimental move GSC "
                                "is absent; turn the move probe off, or re-fetch "
                                "data\\bots\\experimental\\%s" % (MOVE_SRC, MOVE_NAME))
        shutil.copyfile(MOVE_SRC, MOVE_GSC)
        log("move probe copied into gsc_src (run gsc_bundle.py install): " + MOVE_GSC)


def bundle_install(log=print):
    """py -3 -I gsc_bundle.py install (builds + checks the bundles, backs up, writes them into the mod)"""
    r = subprocess.run([sys.executable, "-I", BUNDLER, "install"], capture_output=True, text=True, cwd=HERE,
                       creationflags=NOWIN, errors="replace")
    for ln in ((r.stdout or "") + (r.stderr or "")).splitlines()[-25:]:
        log(("OK    " if r.returncode == 0 else "FAIL  ") + ln)
    return r.returncode == 0


def status_text():
    v = read_cfg()
    s = []
    if v is None:
        s.append("bot brain test switch: OFF (no %s)" % CFG)
    else:
        s.append("bot brain test switch: ON  run=%s looks=%s move=%s debug=%s spawn=%s kind=%s player_risky=%s" % (v.get("run"), v.get("looks"), v.get("move"), v.get("debug"), v.get("spawn", "0"), v.get("kind") or "zombie", v.get("player_risky", "0")) + "  looks_rig=%s rig_body=%s ee_help=%s zcap=%s zfill=%s" % (v.get("looks_rig") or "-", v.get("rig_body") or "host", v.get("ee_help", "0"), v.get("zcap", "0"), v.get("zfill", "0")) + " allperks=%s" % v.get("allperks", "0"))
    s.append("store: " + (STORE if os.path.isfile(STORE) else "not written yet"))
    s.append("move probe source in gsc_src: " + ("yes" if os.path.isfile(MOVE_GSC) else "no") + " (bundle zm_bwb_botmove)")
    s.append("dvars in game: bw_botbrain / bw_bb_looks / bw_bb_move 1 or 0, bw_bb_spawn N win over the file")
    return "\n".join(s)


# ===================================================================================================== results
RESULT_KEYS = ["time", "round", "computers", "revives", "spent", "deaths", "stuck", "teleports", "retreats", "kites",
               "targets", "misses", "doors", "perks", "walls", "pap", "box", "powerups", "ee_steps_aside",
               "explore_goals", "chat", "saves", "medics", "shares", "ammo_drops", "boss_calls", "stalls", "thinks", "warn"]
SLOT_COLS = ["slot", "profile", "revives", "spent", "stuck", "deaths", "wallet", "perks", "pap", "personality"]


def read_results(d=None):
    """(totals dict, [slot row dicts], file mtime) or (None, [], None)"""
    if not os.path.isfile(RESULTS):
        return None, [], None
    try:
        v = json.load(open(RESULTS, encoding="utf-8")).get("values", {})
    except (OSError, ValueError):
        return None, [], None
    names = pnames(d) if d else []
    rows = []
    for part in str(v.get("slots", "")).split(";"):
        f = part.split(",")
        if len(f) < len(SLOT_COLS):
            continue
        r = dict(zip(SLOT_COLS, f))
        try:
            pi = int(r["profile"])
            if names and 1 <= pi <= len(names):
                r["profile"] = names[pi - 1]
        except ValueError:
            pass
        rows.append(r)
    rows.sort(key=lambda r: int(r["slot"]) if r["slot"].isdigit() else 999)
    return {k: v.get(k, "") for k in RESULT_KEYS}, rows, os.path.getmtime(RESULTS)


# ===================================================================================================== CLI
def main(argv):
    if not argv:
        print(__doc__)
        return 2
    cmd = argv[0]
    if cmd == "check":
        ok, _ = run_checks(load())
        return 0 if ok else 1
    if cmd == "write":
        return 0 if write_to_mod(load()) else 1
    if cmd == "defaults":
        save(defaults())
        print("written", DATA)
        return 0
    if cmd == "switch":
        if len(argv) < 2 or argv[1] not in ("on", "off", "status"):
            print("switch on|off|status [--looks] [--move] [--spawn N] [--kinds a,b] [--kind zombie|player|player_tc] [--player-risky] [--rig hero|hero_try|player|player_skin] [--rig-body host|<model>] [--ee-help] [--zcap N] [--zfill] [--zomb-team N] [--allperks 1|2] [--no-debug]")
            return 2
        if argv[1] == "on":
            # None = flag not given = keep whatever the settings file already
            # has (bot_switch_preserve merge).  Passing the old defaults here
            # would defeat the merge and wipe a player-bots experiment.
            n = None
            if "--spawn" in argv:
                i = argv.index("--spawn")
                if i + 1 >= len(argv) or not argv[i + 1].isdigit() or not 0 <= int(argv[i + 1]) <= MAX_SLOTS:
                    print("--spawn needs a number 0..%d" % MAX_SLOTS)
                    return 2
                n = int(argv[i + 1])
            kinds = None
            if "--kinds" in argv:
                i = argv.index("--kinds")
                kinds = argv[i + 1] if i + 1 < len(argv) else ""
                if not re.fullmatch(r"[a-z0-9_,]*", kinds):
                    print("--kinds: comma list of Forge kinds / spawner names (a-z 0-9 _)")
                    return 2
            kind = None
            if "--kind" in argv:
                i = argv.index("--kind")
                kind = argv[i + 1] if i + 1 < len(argv) else ""
                if kind not in ("", "zombie", "player", "player_tc"):
                    print("--kind zombie|player|player_tc")
                    return 2
            ap = None
            if "--allperks" in argv:
                i = argv.index("--allperks")
                ap = int(argv[i + 1]) if i + 1 < len(argv) and argv[i + 1].isdigit() else 1
            zt = None
            if "--zomb-team" in argv:
                i = argv.index("--zomb-team")
                if i + 1 >= len(argv) or not argv[i + 1].isdigit():
                    print("--zomb-team needs a number (0 = off)")
                    return 2
                zt = int(argv[i + 1])
            zc = None
            if "--zcap" in argv:
                i = argv.index("--zcap")
                if i + 1 >= len(argv) or not argv[i + 1].isdigit():
                    print("--zcap needs a number")
                    return 2
                zc = int(argv[i + 1])
            rig, rig_body = None, None
            if "--rig" in argv:
                i = argv.index("--rig")
                rig = argv[i + 1] if i + 1 < len(argv) else ""
                if rig not in ("", "player", "player_skin", "hero", "hero_try"):
                    print("--rig hero|hero_try|player|player_skin")
                    return 2
            if "--rig-body" in argv:
                i = argv.index("--rig-body")
                rig_body = argv[i + 1] if i + 1 < len(argv) else "host"
                if not re.fullmatch(r"[a-z0-9_]+", rig_body):
                    print("--rig-body host | a model name")
                    return 2
            switch_on("--looks" in argv or None, "--move" in argv or None,
                      False if "--no-debug" in argv else None, spawn=n, kinds=kinds, kind=kind,
                      risky=True if "--player-risky" in argv else None, rig=rig, rig_body=rig_body,
                      ee_help=True if "--ee-help" in argv else None,
                      zcap=zc, zfill=True if "--zfill" in argv else None, zomb_team=zt, allperks=ap)
        elif argv[1] == "off":
            switch_off()
        print(status_text())
        return 0
    if cmd == "bundle":
        return 0 if bundle_install() else 1
    if cmd == "results":
        tot, rows, mt = read_results(load())
        if tot is None:
            print("no results yet:", RESULTS)
            return 1
        print(json.dumps(tot, indent=1))
        for r in rows:
            print(r)
        return 0
    print(__doc__)
    return 2


if __name__ == "__main__":
    try:
        sys.exit(main(sys.argv[1:]))
    except BotBrainError as e:
        print("ERROR " + str(e))
        sys.exit(1)
