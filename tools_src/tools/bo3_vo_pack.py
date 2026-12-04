"""bo3_vo_pack.py - our BO3 hero voice lines -> per-operator BO7 Zombies voice-over packs for Kronos.

Kronos (cod25\\XINPUT9_1_0.dll) loads Ogg Opus files from cod25\\kronos\\Assets\\Audio and swaps an EXISTING BO7
sound for each file whose name hashes to it (<alias>.ogg: Kronos hashes the name itself with FNV-1a 64 of the
lower-case name, ALL 64 bits, e.g. uin_cer_zm_squadvote_accept -> b917d1f507ea6148 in poi_reg.log; or
hash_<16hex>.ogg taken as-is). So a pack = one .ogg per BO7 operator VO alias, carrying one of our hero's lines.

Steps (python -I, stdlib + ffmpeg on PATH):
  python -I bo3_vo_pack.py slots       # -> data\\bo7_vo_slots.json + .md (BO7 operator VO aliases, by operator/event)
  python -I bo3_vo_pack.py lines       # -> data\\bo3_hero_vo_lines.json (our lines per hero per event)
  python -I bo3_vo_pack.py assign      # -> data\\hero_vo_assign.json (one hero per BO7 operator)
  python -I bo3_vo_pack.py build [--ops wood,sims] [--naming variant|base|both] [--dry-run]
                                       # -> <staging>\\<op>\\Audio\\*.ogg + pack.json, install_pack.ps1, coverage.md
  python -I bo3_vo_pack.py all         # the four steps in order
REAL BO7 names (11-29): python -I bo7_vo_real_slots.py, then
  python -I bo3_vo_pack.py assign --slots real && python -I bo3_vo_pack.py build --slots real   # -> <voices>
  build --slots real also takes --plan <vo_plan.json> (the Voice Maker's slot choices: line id per slot, null = leave
  the slot empty so BO7's own line plays, slot not listed = automatic pick) and --hash full|bank:
    full (default since 11-29, Voice Maker) = hash_<FNV-1a64 of the alias, all 64 bits>.ogg, the way Kronos hashes names
    bank = hash_<the same value with bit 63 cleared>.ogg (what GrayWolf/acts print; the packs built before 11-29 13:30)
  The two names are the same for about half of the slots (bit 63 already clear).
Staging default <voices_root>\\packs (Settings > Paths). Nothing is installed: install_pack.ps1 does that, run by the owner.

Where the slot names come from (no downloads; everything is already on this PC):
  * acts hash index kronos\\tools\\package_index\\hashes-xassets-xsounds.cdb, dumped with
    `acts -t dzporter_cdb_read <copy>.cdb` to <voices_work>\\hashes-xassets-xsounds.csv: the file paths
    vox/scripted/zm_operators/<op>/vox_<op>_zm_<event>_<NN>.<fmt>.pc.<lang>.snd = the Zombies operator VO template
    (45 events, ~313 lines per operator, 37 operator codes). These are BO6-era names (t10); BO7 (sat) did not resolve
    any of its own operator VO names in the index, so they are a best guess for BO7 (see confidence in the json).
  * hashes-global-bo7.cdb: dx_op_bttl_promotionreact_<op> gives the BO7 operator code list (33 codes);
    dx_zm_* (24 names) and forge_tool's sound table show BO7's own dialogue naming (dx_<mode>_<4>_<4>_<4>_<line>).
"""
import argparse
import collections
import glob
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))) if os.path.dirname(os.path.abspath(__file__)) not in sys.path else None
import bw_paths  # noqa: E402  PORTABLE TOOLS 11-30: folders come from the shared config
REPO = bw_paths.bo3_project()
PROTO = bw_paths.workbench()
DATA = os.path.join(PROTO, "data")
WORK = bw_paths.voices_work()
XSOUNDS_CSV = os.path.join(WORK, "hashes-xassets-xsounds.csv")
GLOBAL_CSV = os.path.join(WORK, "hashes-global-bo7.csv")
FORGE_LUA = os.path.join(bw_paths.kronos_mods(), "forge_tool", "lua", "zm_builder_post.lua")
STAGING = os.path.join(bw_paths.voices_root(), "packs")
CACHE = os.path.join(bw_paths.voices_root(), "cache")
KRONOS_AUDIO = os.path.join(bw_paths.kronos(), "Assets", "Audio")
WAV_DIR = os.path.join(REPO, "sound_assets", "zm_outbreak")

SLOTS_JSON = os.path.join(DATA, "bo7_vo_slots.json")
LINES_JSON = os.path.join(DATA, "bo3_hero_vo_lines.json")
ASSIGN_JSON = os.path.join(DATA, "hero_vo_assign.json")
# --slots real: BO7's REAL operator VO aliases (tools/bo7_vo_real_slots.py, read from the game files 11-29)
REAL_SLOTS_JSON = os.path.join(DATA, "bo7_vo_slots_real.json")
REAL_ASSIGN_JSON = os.path.join(DATA, "hero_vo_assign_real.json")
REAL_STAGING = bw_paths.voices()
# owner 11-29: main heroes on operators this BO7 install can select (portrait exists); owner priority order
REAL_MAIN = [("luke", "carv"), ("vader", "weav"), ("obiwan", "voss"), ("han", "prpl"), ("leia", "grey"),
             ("yoda", "mgnt"), ("chewbacca", "ambr"), ("anakin", "scar"), ("maul", "rave"), ("mace", "maya"),
             ("emperor", "brie"), ("ahsoka", "iris")]

# BO7 operator code -> (display guess, gender guess f/m/?). Codes are real (dx_op_bttl_promotionreact_<code> in the
# BO7 index); the names/genders are guesses from the codes, only used to put female heroes on female operators.
BO7_OPS_INFO = {
    "carv": ("Carver", "m"), "grey": ("Grey", "f"), "maya": ("Maya", "f"), "park": ("Park", "f"),
    "sims": ("Sims", "m"), "wood": ("Woods", "m"), "huds": ("Hudson", "m"), "harp": ("Harper", "f"),
    "iris": ("Iris", "f"), "karm": ("Karma", "f"), "prya": ("Priya", "f"), "rave": ("Raven", "f"),
    "scar": ("Scarlett", "f"), "yara": ("Yara", "f"), "brie": ("Brie", "f"), "ambr": ("Amber", "f"),
    "wlin": ("Wei Lin", "f"), "davi": ("David", "m"), "vrmk": ("Vermaak", "m"), "voss": ("Voss", "m"),
    "ward": ("Ward", "m"), "cain": ("Cain", "m"), "andr": ("Andr?", "?"), "dark": ("Dark?", "?"),
    "evil": ("Evil?", "?"), "fang": ("Fang", "?"), "five": ("Five", "?"), "mgnt": ("Magnet?", "?"),
    "milk": ("Milk?", "?"), "oney": ("Oney?", "?"), "prpl": ("Purple?", "?"), "taro": ("Taro", "?"),
    "thai": ("Thai?", "?"),
}
# confidence order for operators: A = the same code has the full ZM operator VO template in the index
# (BO6 names, same 4-letter code in BO7), B = BO7 Zombies story crew, C = other BO7 operators (pure guess)
CREW_B = ["grey", "carv", "maya", "huds"]
BO6_ALIAS_CODE = {"huds": "hdsn"}   # BO6 wrote Hudson as hdsn; a huds pack writes both spellings

# BO7 slot event -> our BO3 events, best first. 'group' is for the summary.
EVENT_MAP = [
    ("kill_zombie_generic", "kill", ["kill", "multi_kill", "hero_dealt"]),
    ("kill_zombie_headshot", "headshot", ["kill", "multi_kill"]),
    ("se_kill_mult_streak_5", "multikill", ["multi_kill", "kill"]),
    ("se_kill_mult_streak_10", "multikill", ["multi_kill", "kill"]),
    ("se_kill_mult_streak_15", "multikill", ["multi_kill", "kill"]),
    ("se_kill_mult_streak_20", "multikill", ["multi_kill", "kill"]),
    ("se_kill_mult_streak_25", "multikill", ["multi_kill", "kill"]),
    ("se_kill_mult_one_shot", "multikill", ["multi_kill", "kill"]),
    ("se_kill_mult_explo_shot", "multikill", ["multi_kill", "kill"]),
    ("se_kill_mult_melee", "multikill", ["multi_kill", "kill"]),
    ("se_kill_mult_monkey", "multikill", ["multi_kill", "kill"]),
    ("se_kill_mult_tank_taunt", "multikill", ["multi_kill", "kill"]),
    ("se_kill_mult_ww_science", "wonder_weapon", ["pap_first", "multi_kill", "kill"]),
    ("se_kill_mult_ww_ancient", "wonder_weapon", ["pap_first", "multi_kill", "kill"]),
    ("se_kill_mult_aether_shroud", "field_upgrade", ["multi_kill", "kill"]),
    ("se_kill_mult_energy_mine", "field_upgrade", ["multi_kill", "kill"]),
    ("se_kill_mult_frost_blast", "field_upgrade", ["multi_kill", "kill"]),
    ("se_kill_mult_heal_aura", "field_upgrade", ["bacta_used", "multi_kill", "kill"]),
    ("se_kill_mult_ring_fire", "field_upgrade", ["multi_kill", "kill"]),
    ("se_kill_mult_toxic_growth", "field_upgrade", ["multi_kill", "kill"]),
    ("se_kill_mult_lightning_links", "field_upgrade", ["multi_kill", "kill"]),
    ("se_kill_elite", "boss", ["boss_killed", "multi_kill", "kill"]),
    ("se_kill_special", "boss", ["boss_killed", "multi_kill", "kill"]),
    ("se_kill_boss", "boss", ["boss_killed", "quest_complete", "kill"]),
    ("se_critical_finish", "round_end", ["last_zombie", "kill"]),
    ("revive_downed", "downed", ["player_down", "low_health"]),
    ("revive_revive", "reviving", ["player_revived", "hero_dealt"]),
    ("revive_revive_response", "revived", ["player_revived", "round_start"]),
    ("pick_up_weapon_generic", "box_weapon", ["box_bought", "pap_first"]),
    ("pick_up_weapon_assault_rifle", "box_weapon", ["box_bought", "pap_first"]),
    ("pick_up_weapon_tactical_rifle", "box_weapon", ["box_bought", "pap_first"]),
    ("pick_up_weapon_smg", "box_weapon", ["box_bought", "pap_first"]),
    ("pick_up_weapon_lmg", "box_weapon", ["box_bought", "pap_first"]),
    ("pick_up_weapon_shotgun", "box_weapon", ["box_bought", "pap_first"]),
    ("pick_up_weapon_sniper_rifle", "box_weapon", ["box_bought", "pap_first"]),
    ("pick_up_weapon_pistol", "box_weapon", ["box_bought", "pap_first"]),
    ("pick_up_weapon_launcher", "box_weapon", ["box_bought", "pap_first"]),
    ("pick_up_weapon_ray_gun", "wonder_weapon", ["pap_first", "box_bought"]),
    ("pick_up_weapon_ww_generic", "wonder_weapon", ["pap_first", "box_bought"]),
    ("pick_up_box_self_revive", "perk_item", ["perk_bought", "bacta_used", "box_bought"]),
    ("pick_up_box_equipment", "perk_item", ["perk_bought", "box_bought"]),
    ("eq_generic_use_fail", "no_ammo", ["low_ammo", "reload"]),
    ("eq_monkey_bomb_use", "equipment", ["hero_dealt", "round_start"]),
    ("eq_razor_wire_use", "equipment", ["hero_dealt", "round_start"]),
    ("exfil_call_in", "exfil", ["game_over", "quest_complete", "round_start"]),
]
EVENT_GROUP = {e: g for e, g, _ in EVENT_MAP}
EVENT_WANTS = {e: w for e, _, w in EVENT_MAP}

# heroes in the owner's priority order: key, display, speakers in voices.json, regex for extra wav-only files, gender
HEROES = [
    ("luke", "Luke Skywalker", ["luke", "jko_luke", "jka_luke", "eaw_luke", "eaw_luke_jedi"], r"_luke_", "m"),
    ("vader", "Darth Vader", ["vader", "vader_2005", "tfu1_vader", "tfu2_vader", "eaw_vader"], r"vader", "m"),
    ("han", "Han Solo", ["han", "eaw_han"], r"^vox_han|_han_", "m"),
    ("obiwan", "Obi-Wan Kenobi", ["obiwan", "eaw_obiwan", "ben_kenobi", "obiwan_2005"], r"obiwan|kenobi", "m"),
    ("yoda", "Yoda", ["yoda", "eaw_yoda", "tfu2_yoda"], r"yoda", "m"),
    ("chewbacca", "Chewbacca (Wookiee roars)", ["jka_chewbacca", "chewbacca", "chewie"], r"chew|wookiee", "?"),
    ("leia", "Leia Organa", ["leia"], r"leia", "f"),
    ("maul", "Darth Maul", ["maul"], r"_maul|maul_", "m"),
    ("anakin", "Anakin Skywalker", ["anakin"], r"anakin", "m"),
    ("mace", "Mace Windu", ["mace"], r"mace", "m"),
    ("emperor", "Emperor Palpatine", ["emperor", "palpatine_2005", "eaw_palpatine", "tfu1_emperor"], r"emperor|palpatine", "m"),
    ("ahsoka", "Ahsoka Tano", ["ahsoka"], r"ahsoka", "f"),
    ("dooku", "Count Dooku", ["dooku"], r"dooku", "m"),
    ("grievous", "General Grievous", ["grievous"], r"grievous", "m"),
    ("boba", "Boba Fett", ["bobafett", "jka_boba", "eaw_boba"], r"boba", "m"),
    ("jango", "Jango Fett", ["jango", "bh_jango"], r"jango", "m"),
    ("kyle", "Kyle Katarn", ["jko_kyle", "df2_kyle", "mots_kyle", "jka_kyle", "eaw_kyle"], r"kyle", "m"),
    ("starkiller", "Starkiller", ["tfu1_starkiller", "tfu2_starkiller"], r"starkiller", "m"),
    ("aayla", "Aayla Secura", ["aayla"], r"aayla", "f"),
    ("rex", "Captain Rex", ["rh_rex"], r"_rex_", "m"),
    ("mara", "Mara Jade", ["mots_mara"], r"mara", "f"),
    ("kota", "Rahm Kota", ["tfu2_kota"], r"kota", "m"),
    ("revan", "Revan", ["k1_revan", "swtor_revan"], r"revan", "m"),
    ("hk47", "HK-47", ["k2_hk47", "k1_hk47"], r"hk47", "?"),
    ("kreia", "Kreia", ["k2_kreia"], r"kreia", "f"),
    ("lando", "Lando Calrissian", ["jko_lando"], r"lando", "m"),
    ("kiadimundi", "Ki-Adi-Mundi", ["kiadimundi"], r"kiadi", "m"),
    ("clone_commander", "Clone Commander", ["clone_commander", "clone"], r"clone_commander", "m"),
    ("b1_droid", "B1 Battle Droid", ["b1_droid", "super_droid"], r"b1_droid", "?"),
    ("satele", "Satele Shan", ["swtor_satele"], r"satele", "f"),
    ("lana", "Lana Beniko", ["swtor_lana"], r"swtor_lana", "f"),
    ("malgus", "Darth Malgus", ["swtor_malgus"], r"malgus", "m"),
    ("theron", "Theron Shan", ["swtor_theron"], r"theron", "m"),
    ("jaden_f", "Jaden Korr", ["jk_jaden_f"], r"jaden", "f"),
    # wanted by the owner but no voice lines in the project yet: they get no pack (see report)
    ("rey", "Rey", ["rey"], None, "f"),
    ("kylo", "Kylo Ren", ["kylo", "kylo_ren"], None, "m"),
    ("mando", "The Mandalorian (Din Djarin)", ["mando", "din_djarin"], None, "m"),
]


def xhash(name):
    """What Kronos computes for <name>.ogg: FNV-1a 64 of the lower-case name, all 64 bits."""
    h = 0xCBF29CE484222325
    for b in name.lower().encode("utf-8"):
        h = ((h ^ b) * 0x100000001B3) & 0xFFFFFFFFFFFFFFFF
    return h


def wjson(path, obj):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(obj, f, indent=1, ensure_ascii=False)


# ---------------------------------------------------------------- step 1: BO7 operator VO slots
def cmd_slots(a):
    if not os.path.isfile(XSOUNDS_CSV):
        sys.exit("missing %s: copy kronos\\tools\\package_index\\hashes-xassets-xsounds.cdb to %s and run "
                 "`acts -t dzporter_cdb_read <copy>` from kronos\\tools" % (XSOUNDS_CSV, WORK))
    rx = re.compile(r"/zm_operators/([a-z0-9]+)/vox_([a-z0-9]+)_zm_(.+)_(\d+)\.[a-z0-9]+\.pc\.en\.snd")
    tmpl = collections.defaultdict(lambda: collections.defaultdict(set))
    langs = collections.Counter()
    with open(XSOUNDS_CSV, encoding="utf-8", errors="replace") as f:
        for line in f:
            if "/zm_operators/" not in line:
                continue
            m = re.search(r"\.pc\.([a-z]+)\.snd", line)
            if m:
                langs[m.group(1)] += 1
            m = rx.search(line)
            if m:
                tmpl[m.group(1)][m.group(3)].add(int(m.group(4)))
    bo7_ops, dx_zm = set(), []
    with open(GLOBAL_CSV, encoding="utf-8", errors="replace") as f:
        for line in f:
            n = line.rstrip("\n").split(",", 1)[-1].strip()
            m = re.match(r"dx_op_bttl_promotionreact_([a-z0-9]+)$", n)
            if m:
                bo7_ops.add(m.group(1))
            elif n.startswith("dx_zm_"):
                dx_zm.append(n)
    forge = []
    if os.path.isfile(FORGE_LUA):
        txt = open(FORGE_LUA, encoding="utf-8", errors="replace").read()
        forge = sorted(set(re.findall(r'\{"((?:dx|vox)_[a-z0-9_]+)","([a-z0-9_]+)","(zm[a-z0-9_]*)"\}', txt)))
    # template counts: take Park's set (the most common 313-line template), else the per-event mode
    mode = {}
    for e, _, _ in EVENT_MAP:
        cnts = [len(tmpl[o][e]) for o in tmpl if e in tmpl[o]]
        mode[e] = max(set(cnts), key=cnts.count) if cnts else 4
    ops = []
    order = [o for o in sorted(bo7_ops) if o in tmpl] + [o for o in CREW_B if o in bo7_ops and o not in tmpl] + \
            sorted(o for o in bo7_ops if o not in tmpl and o not in CREW_B)
    for op in order:
        src = op if op in tmpl else BO6_ALIAS_CODE.get(op) if BO6_ALIAS_CODE.get(op) in tmpl else None
        conf = "A" if op in tmpl else "B" if op in CREW_B else "C"
        events = {}
        for e, grp, _ in EVENT_MAP:
            n = len(tmpl[src][e]) if src and e in tmpl[src] else mode[e]
            if src and e not in tmpl[src]:
                continue
            names = ["vox_%s_zm_%s_%02d" % (op, e, i) for i in range(n)]
            events[e] = {"group": grp, "variants": n, "base_alias": "vox_%s_zm_%s" % (op, e), "aliases": names}
        info = BO7_OPS_INFO.get(op, (op, "?"))
        ops.append({"op": op, "name_guess": info[0], "gender_guess": info[1], "confidence": conf,
                    "counts_from": src or "template mode", "slot_count": sum(v["variants"] for v in events.values()),
                    "events": events, "also_write_code": BO6_ALIAS_CODE.get(op)})
    bo6_only = sorted(o for o in tmpl if o not in bo7_ops)
    out = {
        "note": "BO7 Zombies operator voice-over slots for Kronos Assets\\Audio (<alias>.ogg). Names follow the ZM "
                "operator VO template found in the acts xsounds index (vox_<op>_zm_<event>_<NN>, file paths "
                "vox/scripted/zm_operators/<op>/...). That template is BO6-era (t10); BO7's own operator VO names "
                "are NOT in any index on this PC, so every name here is unconfirmed for BO7 until a probe "
                "(forge_tool 'Play typed sound') or Kronos test plays it. Confidence: A = the same 4-letter code is a "
                "BO7 operator (dx_op_bttl_promotionreact_<op>) AND has the full template in the index; B = BO7 "
                "Zombies crew code, names guessed from the template; C = other BO7 operator, names guessed.",
        "kronos_hash": "Kronos hashes <name>.ogg as FNV-1a64(lowercase name) with all 64 bits (poi_reg.log: "
                       "uin_cer_zm_squadvote_accept -> b917d1f507ea6148). acts h64 clears bit 63 - do not use it "
                       "for hash_<hex>.ogg names.",
        "bo7_dialogue_naming": "BO7's own dialogue aliases look like dx_<mode>_<4>_<4>_<4>_<line> (e.g. "
                               "dx_op_bttl_promotionreact_wood, dx_zm_ffet_esdt_dtwn_ffesdtsgn). If BO7 operator "
                               "ZM VO uses that scheme instead, the real names have to come from the community "
                               "pack's file names (WaW/WW2 voicelines) or a tool that can read BO7 sound aliases.",
        "bo7_operator_codes": sorted(bo7_ops),
        "bo6_template_codes_not_in_bo7": bo6_only,
        "template_languages": dict(langs),
        "event_groups": {g: [e for e, gg, _ in EVENT_MAP if gg == g] for g in dict.fromkeys(g for _, g, _ in EVENT_MAP)},
        "known_bo7_dx_zm_aliases": sorted(set(dx_zm)),
        "forge_vo_aliases": [{"alias": s, "script": sc, "map": m} for s, sc, m in forge],
        "operators": ops,
    }
    wjson(SLOTS_JSON, out)
    md = ["# BO7 Zombies operator VO slots", "", "Generated by tools/bo3_vo_pack.py slots. Full list: bo7_vo_slots.json.", "",
          out["note"], "", "Kronos hash: " + out["kronos_hash"], "",
          "## Operators (%d BO7 codes)" % len(ops), "", "| op | name (guess) | sex (guess) | confidence | slots |",
          "|---|---|---|---|---|"]
    for o in ops:
        md.append("| %s | %s | %s | %s | %d |" % (o["op"], o["name_guess"], o["gender_guess"], o["confidence"], o["slot_count"]))
    md += ["", "## Events (per operator, template counts)", "", "| group | event | variants |", "|---|---|---|"]
    ref = ops[0]["events"] if ops else {}
    for e, g, _ in EVENT_MAP:
        md.append("| %s | %s | %s |" % (g, e, ref.get(e, {}).get("variants", mode[e])))
    md += ["", "Not in the template (no BO7 slot known): round start/end announcements, perk machine buy, Pack-a-Punch "
           "use, power-ups, low health, reload. Those would need sacrificial slots + our own script trigger "
           "(tools/bo3_voices_to_bo7.py, 52 slots).", "",
           "BO6 template codes that are NOT BO7 operators: " + ", ".join(bo6_only), "",
           "Known BO7 dx_zm aliases (%d): %s" % (len(out["known_bo7_dx_zm_aliases"]), ", ".join(out["known_bo7_dx_zm_aliases"]))]
    open(SLOTS_JSON[:-5] + ".md", "w", encoding="utf-8").write("\n".join(md) + "\n")
    print("%d BO7 operator codes, %d with the template (A), slots per op %s -> %s" %
          (len(ops), sum(1 for o in ops if o["confidence"] == "A"), ops[0]["slot_count"] if ops else 0, SLOTS_JSON))


# ---------------------------------------------------------------- step 2: our lines per hero per event
def find_wav(name):
    for c in (name, "vox_" + name):
        p = os.path.join(WAV_DIR, c)
        if os.path.isfile(p):
            return p
    raw = os.path.join(REPO, "sound_assets", "zm_mustafar_quotes", name.replace("bf2_", "").replace("vox_", "").upper())
    return raw if os.path.isfile(raw) else None


def infer_event(fname):
    f = fname.lower()
    for pat, ev in ((r"killedenemy|victory|taunt|kill|attack|whoop", "kill"), (r"hurt|pain", "low_health"),
                    (r"death|die\d|_die", "player_down"), (r"reload", "reload")):
        if re.search(pat, f):
            return ev
    return "generic"


def cmd_lines(a):
    rows, seen = [], set()
    for f in [os.path.join(REPO, "sheets", "voices.json")] + sorted(glob.glob(os.path.join(REPO, "map*", "sheets", "voices.json"))):
        for v in json.load(open(f, encoding="utf-8")):
            if v.get("kind") == "line" and v.get("id") not in seen:
                seen.add(v["id"])
                rows.append(v)
    used = set()
    out = {"note": "Our BO3 voice lines per hero per event (sheets/voices.json of every map + wav-only files matched "
                   "by name). Events are the BO3 mod's (scripts/zm/outbreak_voices.gsc).", "heroes": {}}
    for key, disp, speakers, rx, sex in HEROES:
        lines = []
        for v in rows:
            if v["speaker"] in speakers:
                w = find_wav(v["file"])
                if w:
                    lines.append({"event": v["event"], "text": v.get("text", ""), "wav": w, "id": v["id"], "src": "voices.json"})
                    used.add(os.path.basename(w).lower())
        out["heroes"][key] = {"display": disp, "gender": sex, "speakers": speakers, "rx": rx, "lines": lines}
    # wav-only extras (e.g. Wookiee roars, creature chatter) that no voices.json row uses
    allw = sorted(os.listdir(WAV_DIR)) if os.path.isdir(WAV_DIR) else []
    for key, disp, speakers, rx, sex in HEROES:
        if not rx:
            continue
        h = out["heroes"][key]
        have = {os.path.basename(l["wav"]).lower() for l in h["lines"]}
        for w in allw:
            if not w.lower().startswith("vox") or not w.lower().endswith(".wav") or w.lower() in have:
                continue
            if w.lower() in used and key != "chewbacca":
                continue
            if re.search(rx, w.lower()):
                h["lines"].append({"event": infer_event(w), "text": "(%s)" % w[:-4], "wav": os.path.join(WAV_DIR, w),
                                   "id": w[:-4], "src": "wav name"})
    for k, h in out["heroes"].items():
        c = collections.Counter(l["event"] for l in h["lines"])
        h["by_event"] = dict(c.most_common())
        h["count"] = len(h["lines"])
    out["total_lines_all_speakers"] = len(rows)
    wjson(LINES_JSON, out)
    for k, h in out["heroes"].items():
        print("%-16s %3d lines %s" % (k, h["count"], h["by_event"]))


# ---------------------------------------------------------------- step 3: hero -> operator
def cmd_assign_real(a):
    real = json.load(open(REAL_SLOTS_JSON, encoding="utf-8"))
    lines = json.load(open(LINES_JSON, encoding="utf-8"))["heroes"]
    ops = {o["op"]: o for o in real["operators"]}
    taken, assign, skipped = set(), [], []
    order = [h for h, _ in REAL_MAIN] + [k for k, *_ in HEROES if k not in dict(REAL_MAIN)]
    rest = [o["op"] for o in real["operators"] if not o["selectable_in_install"] and o["zm_zone_slots"] > 0]
    rest.sort(key=lambda op: (-ops[op]["zm_zone_slots"], op))
    for key in order:
        h = lines.get(key)
        disp = next((d for k, d, *_ in HEROES if k == key), key)
        if not h or h["count"] == 0:
            skipped.append({"hero": key, "display": disp, "why": "no voice lines in the project"})
            continue
        op = dict(REAL_MAIN).get(key)
        if op not in ops or op in taken:
            op = next((o for o in rest if o not in taken), None)
        if not op:
            skipped.append({"hero": key, "display": disp, "why": "no BO7 operator left"})
            continue
        taken.add(op)
        o = ops[op]
        assign.append({"op": op, "op_name": o["name"], "selectable_in_install": o["selectable_in_install"],
                       "zm_slots": o["zm_zone_slots"], "all_slots": o["slots"], "hero": key, "hero_display": disp,
                       "lines": h["count"], "lines_by_event": h["by_event"]})
    wjson(REAL_ASSIGN_JSON, {"note": "REAL BO7 slots (bo7_vo_slots_real.json). Owner 11-29: main heroes on the 12 "
                                     "operators this install can select; the rest on other codes that have ZM lines "
                                     "(only useful if that operator can be picked). Edit and re-run build --slots real.",
                             "assign": assign, "unassigned_heroes": skipped,
                             "free_operators": [o for o in rest if o not in taken]})
    for r in assign:
        print("%-5s %-8s %s <- %-16s %d lines, %d zm slots" % (r["op"], r["op_name"], "SEL" if r["selectable_in_install"] else "   ",
                                                               r["hero"], r["lines"], r["zm_slots"]))
    for s in skipped:
        print("skip", s["hero"], "-", s["why"])


def cmd_assign(a):
    if a.slots == "real":
        return cmd_assign_real(a)
    slots = json.load(open(SLOTS_JSON, encoding="utf-8"))
    lines = json.load(open(LINES_JSON, encoding="utf-8"))["heroes"]
    free = [o for o in slots["operators"]]
    rank = {"A": 0, "B": 1, "C": 2}
    free.sort(key=lambda o: rank[o["confidence"]])
    assign, skipped = [], []
    for key, disp, _, _, sex in HEROES:
        h = lines.get(key)
        if not h or h["count"] == 0:
            skipped.append({"hero": key, "display": disp, "why": "no voice lines in the project"})
            continue
        if not free:
            skipped.append({"hero": key, "display": disp, "why": "no BO7 operator left"})
            continue
        best = None
        for o in free:  # same sex first, '?' fits anyone, never a known mismatch while another op is left
            g = o["gender_guess"]
            if sex == "?" or g == "?" or g == sex:
                best = o
                break
        best = best or free[0]
        free.remove(best)
        assign.append({"op": best["op"], "op_name_guess": best["name_guess"], "op_confidence": best["confidence"],
                       "hero": key, "hero_display": disp, "lines": h["count"], "lines_by_event": h["by_event"]})
    wjson(ASSIGN_JSON, {"note": "One BO7 operator voice set per hero (owner's priority order; confidence-A operators "
                                "first; female heroes on female-guess operators). Edit and re-run `build`.",
                        "assign": assign, "unassigned_heroes": skipped,
                        "free_operators": [o["op"] for o in free]})
    for r in assign:
        print("%-5s (%s) <- %-16s %d lines" % (r["op"], r["op_confidence"], r["hero"], r["lines"]))
    for s in skipped:
        print("skip", s["hero"], "-", s["why"])


# ---------------------------------------------------------------- step 4: build packs
def _source_fingerprint(src):
    """sha1 of a voice source's bytes (streamed 1 MiB at a time); None if it cannot be read."""
    h = hashlib.sha1()
    try:
        with open(src, "rb") as fh:
            for chunk in iter(lambda: fh.read(1 << 20), b""):
                h.update(chunk)
    except OSError:
        return None
    return h.hexdigest()


def convert(ffmpeg, src):
    os.makedirs(CACHE, exist_ok=True)
    fp = _source_fingerprint(src)
    if fp is None:
        return None, "cannot read voice source %s" % src
    # cache key = path + CONTENT hash (was path + size: a same-size re-encode reused the old .ogg)
    key = hashlib.sha1((os.path.abspath(src) + "|" + fp).encode()).hexdigest()[:20]
    dst = os.path.join(CACHE, key + ".ogg")
    if os.path.isfile(dst) and os.path.getsize(dst) > 0:
        return dst, None
    cmd = [ffmpeg, "-hide_banner", "-loglevel", "error", "-y", "-i", src, "-c:a", "libopus", "-frame_duration", "20",
           "-ac", "1", "-ar", "48000", "-b:a", "48k", "-map_metadata", "-1", dst]
    r = subprocess.run(cmd, capture_output=True, text=True)
    return (dst, None) if r.returncode == 0 else (None, r.stderr.strip())


def pick(lines, wants, used_ct):
    """Best line for a slot: first wanted event that has lines, least used line first. -> (line, quality)"""
    rank = {ev: i for i, ev in enumerate(wants)}
    c = [l for l in lines if l["event"] in rank]
    if c:
        # least-used first (more different lines per event), then the better-fitting event
        l = min(c, key=lambda x: (used_ct[x["id"]], rank[x["event"]]))
        return l, "exact" if rank[l["event"]] == 0 else "related"
    l = min(lines, key=lambda x: used_ct[x["id"]])
    return l, "generic"


INSTALL_PS1 = r'''# install_pack.ps1 - copy ONE BO7 operator voice pack into Kronos as its own subfolder
# (kronos\Assets\Audio\bw_vo_<hero>\, the layout Kronos sound packs use), or delete that folder again.
#   powershell -ExecutionPolicy Bypass -File install_pack.ps1 -List
#   powershell -ExecutionPolicy Bypass -File install_pack.ps1 -Op wood            (install the Woods pack = Vader)
#   powershell -ExecutionPolicy Bypass -File install_pack.ps1 -Op wood -Uninstall (delete Assets\Audio\bw_vo_vader)
#   powershell -ExecutionPolicy Bypass -File install_pack.ps1 -Installed
# Close BO7 first. Only folders named bw_vo_* are ever created or deleted.
param([string]$Op, [switch]$Uninstall, [switch]$List, [switch]$Installed,
      [string]$Target = "__TARGET__")
$here = Split-Path -Parent $MyInvocation.MyCommand.Path
if ($List) { Get-ChildItem $here -Directory | ForEach-Object { $j = Join-Path $_.FullName 'pack.json'; if (Test-Path $j) { $p = Get-Content $j -Raw | ConvertFrom-Json; '{0,-6} {1,-28} {2,-22} {3,4} files' -f $_.Name, $p.hero_display, $p.folder, $p.files.Count } }; exit 0 }
if ($Installed) { Get-ChildItem $Target -Directory -Filter 'bw_vo_*' -ErrorAction SilentlyContinue | ForEach-Object { '{0} ({1} files)' -f $_.Name, (Get-ChildItem $_.FullName -Filter *.ogg).Count }; exit 0 }
if (-not $Op) { Write-Host 'give -Op <code> (see -List)'; exit 1 }
$j = Join-Path $here "$Op\pack.json"
if (-not (Test-Path $j)) { Write-Host "no pack $Op"; exit 1 }
$p = Get-Content $j -Raw | ConvertFrom-Json
if ($p.folder -notlike 'bw_vo_*') { Write-Host "bad folder name in pack.json"; exit 1 }
$src = Join-Path $here "$Op\$($p.folder)"
$dst = Join-Path $Target $p.folder
# BO7 under Kronos runs as <BO7 Kronos>\cod25\cod25-cod.exe (11-29: the old '*Call of Duty HQ*' test alone missed it)
if (Get-Process -ErrorAction SilentlyContinue | Where-Object { $_.ProcessName -like 'cod25*' -or $_.Path -like '*Call of Duty HQ*' -or $_.Path -like '*\cod25\cod25*' }) { Write-Host 'BO7 seems to be running - close it first'; exit 1 }
if ($Uninstall) {
  if (Test-Path $dst) { Remove-Item $dst -Recurse -Force; Write-Host "removed $dst" } else { Write-Host "$dst is not installed" }
  exit 0
}
# a pack of this operator under another folder name, with either file naming (old 63-bit bank names or full 64-bit)
$probe = @($p.files[0].file)
if ($p.files[0].alias_hash) { $probe += ('hash_' + $p.files[0].alias_hash + '.ogg') }
if ($p.files[0].fnv64_full) { $probe += ('hash_' + $p.files[0].fnv64_full + '.ogg') }
foreach ($other in Get-ChildItem $Target -Directory -Filter 'bw_vo_*' -ErrorAction SilentlyContinue) {
  if ($other.Name -eq $p.folder) { continue }
  foreach ($n in ($probe | Select-Object -Unique)) {
    if (Test-Path (Join-Path $other.FullName $n)) {
      Write-Host "operator $Op already has pack $($other.Name) installed - uninstall it first (two files for one sound = 'duplicates another file, skipped')"; exit 1 }
  }
}
if (Test-Path $dst) { Remove-Item $dst -Recurse -Force }
New-Item -ItemType Directory -Force $dst | Out-Null
Copy-Item (Join-Path $src '*.ogg') $dst
Write-Host ("installed {0} files ({1} on operator {2}) into {3}" -f (Get-ChildItem $dst -Filter *.ogg).Count, $p.hero_display, $Op, $dst)
'''


def cmd_build_real(a):
    """One hash_<alias>.ogg per (operator, real BO7 event). Kronos swaps the whole alias (all its variants)."""
    real = json.load(open(REAL_SLOTS_JSON, encoding="utf-8"))
    lines = json.load(open(LINES_JSON, encoding="utf-8"))["heroes"]
    assign = json.load(open(REAL_ASSIGN_JSON, encoding="utf-8"))["assign"]
    ops = {o["op"]: o for o in real["operators"]}
    wants = {e["conversation"] or e["conversation_id"]: e["bo3_wants"] for e in real["events"]}
    want = set(a.ops.split(",")) if a.ops else None
    out = a.out if a.out != STAGING else REAL_STAGING
    if os.path.splitdrive(os.path.abspath(out))[0].upper() == "C:":
        sys.exit("refusing to stage on C: (low space) - use E: or D:")
    if os.path.abspath(out).lower() == os.path.abspath(STAGING).lower():
        sys.exit("real packs go to a separate folder (default %s), not over the template packs" % REAL_STAGING)
    ffmpeg = shutil.which("ffmpeg")
    if not a.dry_run and not ffmpeg:
        sys.exit("ffmpeg not found on PATH")
    hash_full = getattr(a, "hash", "full") != "bank"
    plan = None
    if getattr(a, "plan", None):
        plan = json.load(open(a.plan, encoding="utf-8")).get("ops", {})
    os.makedirs(out, exist_ok=True)
    groups = list(dict.fromkeys(e["group"] for e in real["events"]))
    total, built = 0, 0
    for r in assign:
        op = r["op"]
        if want and op not in want:
            continue
        o, h = ops[op], lines[r["hero"]]
        pool, used_ct, files, q = h["lines"], collections.Counter(), [], collections.Counter()
        by_id = {l["id"]: l for l in pool}
        pp = None
        if plan is not None and op in plan:
            if plan[op].get("hero") == r["hero"]:
                pp = plan[op].get("slots") or {}
                for lid in pp.values():          # lines the plan already uses: automatic picks spread around them
                    if lid in by_id:
                        used_ct[lid] += 1
            else:
                print("plan: %s names hero %s but the assign file says %s - plan not used for %s" %
                      (op, plan[op].get("hero"), r["hero"], op))
        folder = "bw_vo_" + r["hero"]
        audio = os.path.join(out, op, folder)
        if not a.dry_run:
            for old in glob.glob(os.path.join(out, op, "*")):
                if os.path.isdir(old):
                    shutil.rmtree(old)
            os.makedirs(audio, exist_ok=True)
        # ZM-zone events first so the hero's best lines land on the lines heard most in Zombies
        evs = sorted(o["events"].items(), key=lambda kv: (not any(z.startswith(("eng_ingame_zm", "eng_zm_")) for z in kv[1]["zones"]), kv[0]))
        done, empty, from_plan = set(), [], 0
        for conv, ev in evs:
            if ev["kronos_file"] in done:   # several BO7 events can share one alias: one file
                continue
            done.add(ev["kronos_file"])
            w = wants.get(conv, ["hero_dealt", "round_start"])
            src = "auto"
            if pp is not None and ev["alias_hash"] in pp:
                lid = pp[ev["alias_hash"]]
                if not lid:                 # left empty on purpose: BO7's own line plays for this event
                    empty.append(ev["alias_hash"])
                    continue
                line = by_id.get(lid)
                if line is None:
                    print("plan: %s slot %s wants line %s, which %s no longer has - automatic pick" % (op, ev["alias_hash"], lid, r["hero"]))
                    line, qual = pick(pool, w, used_ct)
                    used_ct[line["id"]] += 1
                else:
                    qual = "exact" if line["event"] == w[0] else "related" if line["event"] in w else "generic"
                    src = "plan"
                    from_plan += 1
            else:
                line, qual = pick(pool, w, used_ct)
                used_ct[line["id"]] += 1
            q[qual] += 1
            # Kronos takes hash_<16hex>.ogg as-is; it hashes alias names with all 64 bits (uin_cer_zm_squadvote_accept
            # -> b917d1f507ea6148), so the full value is the default; --hash bank = the old bit-63-cleared names
            fname = ("hash_%s.ogg" % ev["fnv64_full"]) if hash_full else ev["kronos_file"]
            if not a.dry_run:
                ogg, err = convert(ffmpeg, line["wav"])
                if not ogg:
                    print("ffmpeg failed:", line["wav"], err)
                    continue
                shutil.copyfile(ogg, os.path.join(audio, fname))
            files.append({"file": fname, "alias_hash": ev["alias_hash"], "fnv64_full": ev["fnv64_full"],
                          "bo7_event": conv, "group": ev["group"], "zones": ev["zones"], "bo7_variants": ev["variants"],
                          "quality": qual, "bo3_event": line["event"], "text": line["text"], "wav": line["wav"],
                          "line_id": line["id"], "source": src})
        distinct = len({f["line_id"] for f in files})
        pack = {"op": op, "op_name": o["name"], "selectable_in_install": o["selectable_in_install"], "hero": r["hero"],
                "hero_display": h["display"], "folder": folder, "slots": "real (bo7_vo_slots_real.json)",
                "hash_rule": "full64" if hash_full else "bank63",
                "plan": os.path.abspath(a.plan) if pp is not None else None,
                "distinct_lines": distinct, "hero_lines": len(pool), "quality": dict(q),
                "empty_slots": empty, "files": files}
        if not a.dry_run:
            wjson(os.path.join(out, op, "pack.json"), pack)
        total += len(files)
        built += 1
        print("%-5s %-8s %-28s %4d files (%d from the plan), %d empty, %3d of %3d lines used, exact %d related %d generic %d" %
              (op, o["name"], h["display"], len(files), from_plan, len(empty), distinct, len(pool), q["exact"], q["related"], q["generic"]))
    if not a.dry_run:
        open(os.path.join(out, "install_pack.ps1"), "w", encoding="utf-8").write(INSTALL_PS1.replace("__TARGET__", KRONOS_AUDIO))
        write_coverage_real(out, groups)
    print("%d files in %d packs -> %s" % (total, built, out))


def write_coverage_real(out, groups):
    """coverage.md from EVERY pack.json in the folder (a build of one operator keeps the others' rows)."""
    rows = []
    for j in sorted(glob.glob(os.path.join(out, "*", "pack.json"))):
        try:
            p = json.load(open(j, encoding="utf-8"))
        except (OSError, ValueError):
            continue
        g = collections.defaultdict(collections.Counter)
        for f in p.get("files", []):
            g[f.get("group", "other")][f.get("quality", "generic")] += 1
        rows.append((not p.get("selectable_in_install"), p, collections.Counter(p.get("quality") or {}), g))
    rows.sort(key=lambda r: (r[0], r[1]["op"]))
    md = ["# BO7 voice packs v2 (REAL BO7 operator VO aliases)", "",
          "Built by bo3_vo_pack.py build --slots real. One file per BO7 operator VO alias. Kronos swaps the whole alias, "
          "so every variant of that line becomes this one file. Names: full64 = hash_<FNV-1a64, all 64 bits>.ogg (how "
          "Kronos hashes names; default since 11-29), bank63 = hash_<bit 63 cleared> (older builds). Aliases come from "
          "bo7_vo_slots_real.json (verified against the game's sound banks, not yet heard in game). exact/related/generic "
          "= how well our BO3 line fits the BO7 event; empty = left out on purpose (BO7's own line plays).", "",
          "| op | name | selectable | hero | files | empty | names | distinct lines used / hero lines | exact | related | generic |",
          "|---|---|---|---|---|---|---|---|---|---|---|"]
    for _, p, q, _g in rows:
        md.append("| %s | %s | %s | %s | %d | %d | %s | %d / %d | %d | %d | %d |" % (
            p["op"], p.get("op_name") or "-", "yes" if p.get("selectable_in_install") else "", p.get("hero_display"),
            len(p.get("files", [])), len(p.get("empty_slots") or []), p.get("hash_rule", "bank63"),
            p.get("distinct_lines", 0), p.get("hero_lines", 0), q["exact"], q["related"], q["generic"]))
    md += ["", "## Per event group (exact/related/generic)", "", "| op | " + " | ".join(groups) + " |", "|---" * (len(groups) + 1) + "|"]
    for _, p, _q, g in rows:
        md.append("| %s | " % p["op"] + " | ".join("%d/%d/%d" % (g[x]["exact"], g[x]["related"], g[x]["generic"]) for x in groups) + " |")
    md += ["", "Test one pack: close BO7, `install_pack.ps1 -Op carv` (Luke on Carver), play Zombies as Carver, buy a perk "
           "or open the box; poi_reg.log `audio: hash_... -> <hex>` lines show the files were accepted. Or use the "
           "desktop shortcut 'Blackwing Voice Maker' (tools\\voice_maker.pyw)."]
    open(os.path.join(out, "coverage.md"), "w", encoding="utf-8").write("\n".join(md) + "\n")


def cmd_build(a):
    if a.slots == "real":
        return cmd_build_real(a)
    slots = json.load(open(SLOTS_JSON, encoding="utf-8"))
    lines = json.load(open(LINES_JSON, encoding="utf-8"))["heroes"]
    assign = json.load(open(ASSIGN_JSON, encoding="utf-8"))["assign"]
    ops = {o["op"]: o for o in slots["operators"]}
    want = set(a.ops.split(",")) if a.ops else None
    out = a.out
    if os.path.splitdrive(os.path.abspath(out))[0].upper() == "C:":
        sys.exit("refusing to stage on C: (low space) - use E: or D:")
    ffmpeg = shutil.which("ffmpeg")
    if not a.dry_run and not ffmpeg:
        sys.exit("ffmpeg not found on PATH")
    os.makedirs(out, exist_ok=True)
    cov_rows, total = [], 0
    for r in assign:
        op = r["op"]
        if want and op not in want:
            continue
        o, h = ops[op], lines[r["hero"]]
        pool = h["lines"]
        used_ct = collections.Counter()
        files, q = [], collections.Counter()
        grp_cov = collections.defaultdict(collections.Counter)
        folder = "bw_vo_" + r["hero"]          # = the subfolder name under kronos\Assets\Audio
        audio = os.path.join(out, op, folder)
        if not a.dry_run:
            for old in glob.glob(os.path.join(out, op, "*")):
                if os.path.isdir(old):
                    shutil.rmtree(old)
            os.makedirs(audio, exist_ok=True)
        codes = [op] + ([o["also_write_code"]] if o.get("also_write_code") else [])
        for e, ev in o["events"].items():
            names = []
            if a.naming in ("variant", "both"):
                names += list(range(ev["variants"]))
            if a.naming in ("base", "both"):
                names.append(None)
            for idx in names:
                line, qual = pick(pool, EVENT_WANTS[e], used_ct)
                used_ct[line["id"]] += 1
                q[qual] += 1
                grp_cov[ev["group"]][qual] += 1
                ogg = None
                if not a.dry_run:
                    ogg, err = convert(ffmpeg, line["wav"])
                    if not ogg:
                        print("ffmpeg failed:", line["wav"], err)
                        continue
                for code in codes:
                    alias = ("vox_%s_zm_%s_%02d" % (code, e, idx)) if idx is not None else "vox_%s_zm_%s" % (code, e)
                    if ogg:
                        shutil.copyfile(ogg, os.path.join(audio, alias + ".ogg"))
                    files.append({"file": alias + ".ogg", "alias": alias, "kronos_hash": "%016x" % xhash(alias),
                                  "event": e, "group": ev["group"], "quality": qual, "bo3_event": line["event"],
                                  "text": line["text"], "wav": line["wav"]})
        distinct = len(used_ct)
        pack = {"op": op, "op_name_guess": o["name_guess"], "op_confidence": o["confidence"], "hero": r["hero"],
                "hero_display": h["display"], "folder": folder, "naming": a.naming, "distinct_lines": distinct,
                "hero_lines": len(pool), "quality": dict(q), "files": files}
        if not a.dry_run:
            wjson(os.path.join(out, op, "pack.json"), pack)
        total += len(files)
        cov_rows.append((op, o["confidence"], h["display"], len(files), distinct, len(pool), q, grp_cov))
        print("%-5s %-28s %4d files, %3d of %3d lines used, exact %d related %d generic %d" %
              (op, h["display"], len(files), distinct, len(pool), q["exact"], q["related"], q["generic"]))
    if not a.dry_run:
        open(os.path.join(out, "install_pack.ps1"), "w", encoding="utf-8").write(INSTALL_PS1.replace("__TARGET__", KRONOS_AUDIO))
    groups = list(dict.fromkeys(g for _, g, _ in EVENT_MAP))
    md = ["# BO7 voice packs coverage", "", "Built by bo3_vo_pack.py build (naming=%s). Slot = one BO7 alias file. "
          "exact = a line from the matching BO3 event, related = a nearby event, generic = any line of that hero "
          "(re-used lines are spread evenly)." % a.naming, "",
          "| op | conf | hero | slots | distinct lines used / hero lines | exact | related | generic |",
          "|---|---|---|---|---|---|---|---|"]
    for op, c, disp, n, d, p, q, _ in cov_rows:
        md.append("| %s | %s | %s | %d | %d / %d | %d | %d | %d |" % (op, c, disp, n, d, p, q["exact"], q["related"], q["generic"]))
    md += ["", "## Per event group (exact/related/generic)", "", "| op | " + " | ".join(groups) + " |", "|---" * (len(groups) + 1) + "|"]
    for op, c, disp, n, d, p, q, g in cov_rows:
        md.append("| %s | " % op + " | ".join("%d/%d/%d" % (g[x]["exact"], g[x]["related"], g[x]["generic"]) for x in groups) + " |")
    if not a.dry_run:
        open(os.path.join(out, "coverage.md"), "w", encoding="utf-8").write("\n".join(md) + "\n")
    print("%d files in %d packs -> %s" % (total, len(cov_rows), out))


def set_data_dir(d):
    global DATA, SLOTS_JSON, LINES_JSON, ASSIGN_JSON, REAL_SLOTS_JSON, REAL_ASSIGN_JSON
    DATA = d
    SLOTS_JSON = os.path.join(DATA, "bo7_vo_slots.json")
    LINES_JSON = os.path.join(DATA, "bo3_hero_vo_lines.json")
    ASSIGN_JSON = os.path.join(DATA, "hero_vo_assign.json")
    REAL_SLOTS_JSON = os.path.join(DATA, "bo7_vo_slots_real.json")
    REAL_ASSIGN_JSON = os.path.join(DATA, "hero_vo_assign_real.json")


def main():
    a = sys.argv[1:]
    if "--target" in a:   # 12-01 claude-bo3-char-voice-text: --target bo3 = BO3 aliases + hooks (voice_bo3_export.py)
        i = a.index("--target")
        if i + 1 < len(a) and a[i + 1].lower() == "bo3":
            import voice_bo3_export
            return voice_bo3_export.main([x for j, x in enumerate(a) if j not in (i, i + 1)])
        sys.argv = [sys.argv[0]] + [x for j, x in enumerate(a) if j not in (i, i + 1)]
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("step", choices=["slots", "lines", "assign", "build", "all"])
    ap.add_argument("--ops", default="", help="build only these operator codes (comma list)")
    ap.add_argument("--naming", default="variant", choices=["variant", "base", "both"],
                    help="variant = vox_<op>_zm_<event>_NN.ogg (one per line), base = vox_<op>_zm_<event>.ogg")
    ap.add_argument("--slots", default="template", choices=["template", "real"],
                    help="template = guessed BO6-style vox_<op>_zm_* names (old packs); real = BO7's real aliases "
                         "from data\\bo7_vo_slots_real.json (tools/bo7_vo_real_slots.py) -> packs_v2")
    ap.add_argument("--plan", default="", help="(build --slots real) the Voice Maker's slot plan, data\\voice_maker\\vo_plan.json")
    ap.add_argument("--hash", default="full", choices=["full", "bank"],
                    help="(build --slots real) file names: full = all 64 bits (default), bank = bit 63 cleared (old)")
    ap.add_argument("--out", default=STAGING)
    ap.add_argument("--data", default="", help="data folder to read/write instead of %s (Voice Maker tests: a sandbox copy)" % DATA)
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()
    if a.data:
        set_data_dir(a.data)
    steps = ["slots", "lines", "assign", "build"] if a.step == "all" else [a.step]
    for s in steps:
        globals()["cmd_" + s](a)
    return 0


if __name__ == "__main__":
    sys.exit(main())
