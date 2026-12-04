"""Blackwing VOICE MAKER - the data side (no window). Used by tools/voice_maker.pyw and tools/tests/test_voice_maker.py.

BO7 (Kronos) side
  data/bo7_vo_slots_real.json   BO7's real Zombies operator voice slots (tools/bo7_vo_real_slots.py): per operator code,
                                every battlechatter event -> the sound alias it plays (hash). One slot = one alias.
  data/bo3_hero_vo_lines.json   our BO3 lines per hero (bo3_vo_pack.py lines)
  data/hero_vo_assign_real.json which hero voices which BO7 operator (bo3_vo_pack.py assign --slots real)
  data/voice_maker/vo_plan.json NEW, written by this tool: per operator, the line chosen for every slot
                                (line id; null = left empty on purpose so BO7's own line plays)
  data/characters/characters.json  the Character Maker's hero rows; "voice" = the operator code of the hero's pack
  Build = bo3_vo_pack.py build --slots real --plan vo_plan.json --hash full  (-> <voices>\\<op>\\)
  Install / Uninstall = packs_v2\\install_pack.ps1 (copies bw_vo_<hero>\\ into kronos\\Assets\\Audio)

  File names: Kronos takes hash_<16hex>.ogg as-is and hashes named files with FNV-1a 64 over ALL 64 bits
  (poi_reg.log: uin_cer_zm_squadvote_accept -> b917d1f507ea6148). The sound banks / GrayWolf / acts print the same
  value with bit 63 cleared ("alias_hash"). The packs built before 11-29 used that cleared value (the old tool's
  top-bit bug); this tool always builds hash_<full 64-bit value>.ogg.

BO3 side (read only): sheets/voices.json (Blackwing + Mustafar), map3/sheets/voices.json (Thanksgiving),
  map4/sheets/voices.json (Christmas), sound/aliases/*.csv (4,000-line cap each), sound/zoneconfig/<map>.szc (each
  alias CSV listed once), map3/map4 zone_strip.json "sound_drop" (alias names a stripped map leaves out of its bank).

Never starts or touches a game, never runs Mod Tools, never downloads anything.
"""
import array
import copy
import csv
import datetime
import glob
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import wave

NOWIN = 0x08000000 if os.name == "nt" else 0
U64 = (1 << 64) - 1
MASK63 = (1 << 63) - 1
FNV_OFFSET = 0xCBF29CE484222325
FNV_PRIME = 0x100000001B3
ALIAS_LINE_CAP = 4000          # tools/deploy.py ALIAS_LINE_CAP in the BO3 project
SILENT_PEAK = 64               # 16-bit peak below this (about -54 dB) = a silent file
SHORT_S = 0.12

TOOLS = os.path.dirname(os.path.abspath(__file__))


def _bw(name, default):
    """a folder from tools\\bw_paths.py (shared settings of the Blackwing tools / .exe, TOOLS EXE 11-29); old path if missing"""
    try:
        if TOOLS not in sys.path:
            sys.path.insert(0, TOOLS)
        import bw_paths
        return getattr(bw_paths, name)()
    except Exception:  # noqa: BLE001
        return default


# ------------------------------------------------------------------ hashes
def fnv_continue(h, s):
    """FNV-1a 64 continued from h over the lower-case UTF-8 bytes of s (all 64 bits kept)."""
    for b in s.lower().encode("utf-8"):
        h = ((h ^ b) * FNV_PRIME) & U64
    return h


def fnv64(s):
    """What Kronos computes for <name>.ogg: FNV-1a 64 of the lower-case name, ALL 64 bits."""
    return fnv_continue(FNV_OFFSET, s)


def bank63(h):
    """The sound bank's / acts' printed value: the same hash with bit 63 cleared."""
    return h & MASK63


def kronos_name(full_hex):
    return "hash_%016x.ogg" % int(full_hex, 16)


# ------------------------------------------------------------------ paths
class Paths:
    def __init__(self, **over):
        self.proto = _bw("workbench", os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        self.data = os.path.join(self.proto, "data")
        self.tools = os.path.join(self.proto, "tools")
        if not os.path.isdir(self.tools):  # TOOLS EXE 11-29: a workbench without tools\ uses the scripts packed in the exe
            self.tools = TOOLS
        self.packs = _bw("voices", "")
        self.kronos_audio = os.path.join(_bw("kronos", os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "cod25", "kronos")), "Assets", "Audio")
        self.bo3 = _bw("bo3_project", os.path.join(os.path.expanduser("~"), "Desktop", "zm_battlefront_outbreak", "zm_battlefront_outbreak"))
        self.backups = _bw("backups", os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "Backups"))
        self.doctor = _bw("port_doctor", "")
        self.cache = os.path.join(os.environ.get("LOCALAPPDATA") or os.environ.get("TEMP") or TOOLS, "BlackwingVoiceMaker")
        for k, v in over.items():
            setattr(self, k, v)

    def d(self, *p): return os.path.join(self.data, *p)
    @property
    def slots(self): return self.d("bo7_vo_slots_real.json")
    @property
    def lines(self): return self.d("bo3_hero_vo_lines.json")
    @property
    def assign(self): return self.d("hero_vo_assign_real.json")
    @property
    def plan(self): return self.d("voice_maker", "vo_plan.json")
    @property
    def export_dir(self): return self.d("voice_maker", "export")
    @property
    def characters(self): return self.d("characters", "characters.json")
    @property
    def pack_script(self): return os.path.join(self.tools, "bo3_vo_pack.py")
    @property
    def install_ps1(self): return os.path.join(self.packs, "install_pack.ps1")


def load_json(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def read_bytes(path):
    with open(path, "rb") as f:
        return f.read()


def read_text(path):
    with open(path, encoding="utf-8", newline="") as f:
        return f.read()


def write_text(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".vm_tmp"
    with open(tmp, "w", encoding="utf-8", newline="") as f:
        f.write(text)
    os.replace(tmp, path)


def sha(text):
    return hashlib.sha1(text.encode("utf-8")).hexdigest()


def python_exe():
    """python.exe next to the running interpreter (pythonw.exe has no console output to capture)."""
    exe = sys.executable or "python"
    if os.path.basename(exe).lower() == "pythonw.exe":
        c = os.path.join(os.path.dirname(exe), "python.exe")
        if os.path.isfile(c):
            return c
    return exe


def ffmpeg_exe():
    return shutil.which("ffmpeg")


def bo7_running():
    """names of running BO7 processes (Kronos runs BO7 as cod25-cod.exe; Steam COD HQ as cod.exe)."""
    try:
        out = subprocess.run(["tasklist", "/FO", "CSV", "/NH"], capture_output=True, text=True, creationflags=NOWIN,
                             timeout=20).stdout
    except (OSError, subprocess.SubprocessError):
        return []
    found = []
    for line in out.splitlines():
        name = line.split(",")[0].strip('"').lower()
        if name.startswith("cod25") or name in ("cod.exe", "cod24.exe", "cod26.exe"):
            found.append(name)
    return sorted(set(found))


def character_maker_running():
    """True when a Character Maker window is open (its own save would write characters.json from memory)."""
    try:
        r = subprocess.run(["powershell", "-NoProfile", "-Command",
                            "(Get-CimInstance Win32_Process -Filter \"Name like 'py%'\" | Where-Object { $_.CommandLine -like '*character_maker.pyw*' }).Count"],
                           capture_output=True, text=True, creationflags=NOWIN, timeout=30)
        return (r.stdout.strip() or "0") not in ("0", "")
    except (OSError, subprocess.SubprocessError):
        return False


# ------------------------------------------------------------------ friendly words
GROUP_LABEL = {
    "perk_drink": "Perk drink", "box": "Mystery box", "wonder_weapon": "Wonder weapon / Ray Gun from the box",
    "box_bad": "Mystery box: bad pull", "pack_a_punch": "Pack-a-Punch", "round_milestone": "Round milestone",
    "downed": "Downed", "reviving": "Reviving a teammate", "revived": "Got revived", "surrounded": "Surrounded",
    "multikill": "Multi-kill", "headshot": "Critical kill", "kill_melee": "Melee kill", "kill": "Kill",
    "teammate_kill": "Teammate's critical kill", "special_first_kill": "First kill of a special zombie",
    "ammo_mod_kill": "Ammo mod kill", "gobblegum": "Gobblegum", "exfil": "Exfil",
    "flavor_positive": "Feeling good", "flavor_negative": "Close call / bad moment", "no_ammo": "Low ammo",
    "field_upgrade": "Field upgrade", "equipment": "Equipment (grenades, mines ...)",
    "killstreak": "Scorestreak", "ping": "Ping callout", "other": "Other battle chatter",
}
GROUP_ORDER = ["perk_drink", "box", "wonder_weapon", "box_bad", "pack_a_punch", "round_milestone", "downed", "reviving",
               "revived", "surrounded", "multikill", "headshot", "kill_melee", "kill", "teammate_kill",
               "special_first_kill", "ammo_mod_kill", "gobblegum", "exfil", "flavor_positive", "flavor_negative",
               "no_ammo", "field_upgrade", "equipment", "killstreak", "ping", "other"]
BO3_EVENT_LABEL = {
    "round_start": "round start", "hero_dealt": "first spawn", "player_down": "downed", "player_revived": "revived",
    "perk_bought": "perk bought", "pap_first": "first Pack-a-Punch", "box_bought": "box bought", "box_move": "box moves",
    "multi_kill": "multi-kill", "kill": "kill", "boss_killed": "boss killed", "last_zombie": "last zombie",
    "low_health": "low health", "low_ammo": "low ammo", "reload": "reload", "game_over": "game over",
    "power_on": "power on", "quest_complete": "quest done", "player_turned": "turned", "purge_start": "purge",
    "bacta_used": "bacta", "generic": "any moment",
}


def group_label(g):
    return GROUP_LABEL.get(g, g.replace("_", " "))


def event_label(conv):
    if not conv or re.fullmatch(r"[0-9a-f]{16}", conv):
        return "(unnamed BO7 event %s)" % (conv or "?")
    s = re.sub(r"^(bc_|zm_general_|zm_status_|zm_)", "", conv)
    s = re.sub(r"_t10(_zm)?$|_use$|_react$", "", s)
    return s.replace("_", " ")


def bo3_event_label(e):
    return BO3_EVENT_LABEL.get(e, (e or "").replace("_", " "))


# ------------------------------------------------------------------ BO7 model
class Model:
    """Everything the window shows and changes. Changes stay in memory until save()."""

    def __init__(self, paths=None):
        self.p = paths or Paths()
        self.messages = []
        self.load()

    # ---------------- load
    def load(self):
        p = self.p
        self.messages = []
        if p.tools not in sys.path:
            sys.path.insert(0, p.tools)
        import bo3_vo_pack  # noqa: F401  (pick() + HEROES, same rules as the builder)
        self.vp = bo3_vo_pack
        sd = load_json(p.slots)
        self.selectable_names = sd.get("selectable_operators", {})
        self.wants = {(e["conversation"] or e["conversation_id"]): e["bo3_wants"] for e in sd["events"]}
        self.key_of = {(e["conversation"] or e["conversation_id"]): e["key_fnv_prefix"] for e in sd["events"]}
        self.ops = {}
        for o in sd["operators"]:
            evs = sorted(o["events"].items(),
                         key=lambda kv: (not any(z.startswith(("eng_ingame_zm", "eng_zm_")) for z in kv[1]["zones"]), kv[0]))
            slots, by_alias = [], {}
            for conv, ev in evs:
                a = ev["alias_hash"]
                if a in by_alias:
                    by_alias[a]["events"].append(conv)
                    continue
                s = {"alias": a, "full": ev["fnv64_full"], "events": [conv], "group": ev["group"],
                     "zones": ev["zones"], "variants": ev["variants"],
                     "zm": any(z.startswith(("eng_ingame_zm", "eng_zm_")) for z in ev["zones"])}
                by_alias[a] = s
                slots.append(s)
            by_conv = {}
            for s in slots:
                for c in s["events"]:
                    by_conv[c] = s["alias"]
            self.ops[o["op"]] = {"op": o["op"], "name": o.get("name") or "", "selectable": bool(o["selectable_in_install"]),
                                 "zm_zone_slots": o.get("zm_zone_slots", 0), "all_slots": o.get("slots", 0),
                                 "slots": slots, "by_alias": by_alias, "by_conv": by_conv}
        sel = [len(o["slots"]) for o in self.ops.values() if o["selectable"]]
        self.max_slots = max(sel) if sel else max(len(o["slots"]) for o in self.ops.values())
        ld = load_json(p.lines)
        self.heroes = ld["heroes"]
        self.line_index = {k: {l["id"]: l for l in h["lines"]} for k, h in self.heroes.items()}
        # assignment
        self.assign_text = read_text(p.assign)
        self.assign_doc = json.loads(self.assign_text)
        # characters (only the "voice" field is ever changed, as text, so the file stays byte-identical otherwise)
        self.chars_text = read_text(p.characters) if os.path.isfile(p.characters) else None
        self.chars_text_loaded = self.chars_text
        self.chars_sha_loaded = sha(self.chars_text) if self.chars_text is not None else None
        # plan
        self.plan_text_disk = read_text(p.plan) if os.path.isfile(p.plan) else None
        if self.plan_text_disk is not None:
            self.plan = json.loads(self.plan_text_disk)
            self.messages.append("plan loaded: %s" % p.plan)
        else:
            self.plan = self.import_plan()
            self.messages.append("first start: the slot plan was read from the built packs in %s (SAVE writes %s)" % (p.packs, p.plan))
        self.sync_plan()
        self.loaded_sha = {"assign": sha(self.assign_text), "plan": sha(self.plan_text_disk) if self.plan_text_disk else None,
                           "chars": self.chars_sha_loaded}

    def hero_of(self, op):
        for r in self.assign_doc["assign"]:
            if r["op"] == op:
                return r["hero"]
        return None

    def op_of(self, hero):
        for r in self.assign_doc["assign"]:
            if r["hero"] == hero:
                return r["op"]
        return None

    def hero_display(self, hero):
        h = self.heroes.get(hero)
        return h["display"] if h else (hero or "")

    def pack_json(self, op):
        j = os.path.join(self.p.packs, op, "pack.json")
        try:
            return load_json(j)
        except (OSError, ValueError):
            return None

    def import_plan(self):
        """first start: what the built packs carry now, slot by slot (line ids); ops with no pack get an automatic fill"""
        plan = {"about": "Blackwing VOICE MAKER slot plan (desktop shortcut 'Blackwing Voice Maker', tools/voice_maker.pyw). "
                         "Per BO7 operator: the hero and, for every BO7 voice slot (key = the alias hash, bit 63 cleared, "
                         "as in bo7_vo_slots_real.json), the id of our BO3 line that plays there (bo3_hero_vo_lines.json); "
                         "null = left empty on purpose, BO7's own line plays. Built by bo3_vo_pack.py build --slots real "
                         "--plan <this file> --hash full.",
                "version": 1, "hash_rule": "full64", "ops": {}}
        for r in self.assign_doc["assign"]:
            op, hero = r["op"], r["hero"]
            if op not in self.ops or hero not in self.heroes:
                continue
            slots = {}
            pk = self.pack_json(op)
            idx = self.line_index[hero]
            by_wav = {}
            for l in self.heroes[hero]["lines"]:      # one WAV can be several rows (same words, other BO3 moment)
                w = os.path.normcase(l["wav"])
                by_wav.setdefault((w, l.get("text", ""), l["event"]), l["id"])
                by_wav.setdefault((w, l.get("text", ""), None), l["id"])
                by_wav.setdefault((w, None, None), l["id"])
            # the builder's own automatic choice per slot (same rules, same order): when it gives the same WAV as the
            # built file, its line id is the one the pack was built from (one WAV can sit under several line ids)
            auto = {"hero": hero, "slots": {}}
            self._autofill(auto, op, "any", only=[s["alias"] for s in self.ops[op]["slots"]])
            if pk and pk.get("hero") == hero:
                for f in pk.get("files", []):
                    lid = f.get("line_id")
                    a_id = auto["slots"].get(f.get("alias_hash"))
                    w = os.path.normcase(f.get("wav", ""))
                    if lid not in idx and a_id in idx and os.path.normcase(idx[a_id]["wav"]) == w and \
                            idx[a_id]["event"] == f.get("bo3_event", idx[a_id]["event"]):
                        lid = a_id
                    if lid not in idx:
                        lid = (by_wav.get((w, f.get("text", ""), f.get("bo3_event"))) or
                               by_wav.get((w, f.get("text", ""), None)) or by_wav.get((w, None, None)))
                    if lid and f.get("alias_hash") in self.ops[op]["by_alias"]:
                        slots[f["alias_hash"]] = lid
                for a in pk.get("empty_slots") or []:
                    slots[a] = None
            plan["ops"][op] = {"hero": hero, "slots": {s["alias"]: slots.get(s["alias"]) for s in self.ops[op]["slots"]
                                                       if s["alias"] in slots}}
            missing = [s for s in self.ops[op]["slots"] if s["alias"] not in slots]
            if missing:
                self._autofill(plan["ops"][op], op, "any", only=[s["alias"] for s in missing])
        return plan

    def sync_plan(self):
        """plan rows follow the assign file: one per assigned operator, slots in BO7 order (a new slot = automatic)"""
        ops = self.plan.setdefault("ops", {})
        for r in self.assign_doc["assign"]:
            op, hero = r["op"], r["hero"]
            if op not in self.ops:
                continue
            e = ops.get(op)
            if e is None or e.get("hero") != hero:
                self.messages.append("%s: no plan rows for %s yet - filled automatically" % (op, self.hero_display(hero)))
                ops[op] = {"hero": hero, "slots": {}}
                self._autofill(ops[op], op, "any")
            else:
                new = [s["alias"] for s in self.ops[op]["slots"] if s["alias"] not in e["slots"]]
                if new:
                    self._autofill(e, op, "any", only=new)
                    self.messages.append("%s: %d new BO7 slots filled automatically" % (op, len(new)))
                order = [s["alias"] for s in self.ops[op]["slots"]]
                if list(e["slots"]) != [a for a in order if a in e["slots"]]:
                    e["slots"] = {a: e["slots"][a] for a in order if a in e["slots"]}
        for op in [o for o in ops if self.hero_of(o) is None]:
            del ops[op]

    # ---------------- slot rules
    def wants_of(self, op, alias):
        s = self.ops[op]["by_alias"][alias]
        return self.wants.get(s["events"][0], ["hero_dealt", "round_start"])

    def quality(self, op, alias, line_id):
        hero = self.plan["ops"][op]["hero"]
        l = self.line_index.get(hero, {}).get(line_id)
        if not l:
            return "missing" if line_id else "empty"
        w = self.wants_of(op, alias)
        return "exact" if l["event"] == w[0] else "related" if l["event"] in w else "generic"

    def _autofill(self, entry, op, mode, only=None):
        """fill slots (all empty ones, or only these aliases) like the builder does: best fitting, least used line.
        mode 'fit' = only lines from a matching or nearby BO3 moment (exact/related); 'any' = any line of the hero."""
        hero = entry["hero"]
        pool = self.heroes.get(hero, {}).get("lines", [])
        if not pool:
            return 0
        import collections
        used = collections.Counter(v for v in entry["slots"].values() if v)
        n = 0
        targets = only if only is not None else [s["alias"] for s in self.ops[op]["slots"] if not entry["slots"].get(s["alias"])]
        for a in targets:
            line, qual = self.vp.pick(pool, self.wants_of(op, a), used)
            if mode == "fit" and qual == "generic":
                if only is not None:
                    entry["slots"][a] = None
                continue
            entry["slots"][a] = line["id"]
            used[line["id"]] += 1
            n += 1
        if only is not None:
            entry["slots"] = {s["alias"]: entry["slots"].get(s["alias"]) for s in self.ops[op]["slots"] if s["alias"] in entry["slots"]}
        return n

    def autofill(self, op, mode="fit"):
        return self._autofill(self.plan["ops"][op], op, mode)

    def refill_all(self, op):
        e = self.plan["ops"][op]
        e["slots"] = {}
        return self._autofill(e, op, "any", only=[s["alias"] for s in self.ops[op]["slots"]])

    def set_slot(self, op, alias, line_id):
        self.plan["ops"][op]["slots"][alias] = line_id or None

    def clear_generic(self, op):
        n = 0
        for a, lid in list(self.plan["ops"][op]["slots"].items()):
            if lid and self.quality(op, a, lid) == "generic":
                self.plan["ops"][op]["slots"][a] = None
                n += 1
        return n

    def coverage(self, op):
        o = self.ops[op]
        e = self.plan["ops"].get(op)
        c = {"op": op, "op_name": o["name"], "selectable": o["selectable"], "slots": len(o["slots"]),
             "max_slots": self.max_slots, "hero": e["hero"] if e else None,
             "hero_display": self.hero_display(e["hero"]) if e else "", "filled": 0, "exact": 0, "related": 0,
             "generic": 0, "missing": 0, "empty": 0, "zm_slots": sum(1 for s in o["slots"] if s["zm"]), "zm_filled": 0}
        used = set()
        for s in o["slots"]:
            lid = e["slots"].get(s["alias"]) if e else None
            q = self.quality(op, s["alias"], lid) if e else "empty"
            c[q] += 1
            if q in ("exact", "related", "generic"):
                c["filled"] += 1
                used.add(lid)
                if s["zm"]:
                    c["zm_filled"] += 1
        c["distinct"] = len(used)
        c["hero_lines"] = len(self.heroes.get(c["hero"], {}).get("lines", [])) if c["hero"] else 0
        return c

    def coverage_text(self, op):
        c = self.coverage(op)
        who = c["hero_display"] or "(no hero)"
        t = "%s: %d of %d slots filled" % (who, c["filled"], c["slots"])
        if c["slots"] < c["max_slots"]:
            t += " (BO7 gives %s only %d of the %d slots the full operators have)" % (c["op_name"] or op, c["slots"], c["max_slots"])
        return t

    def line_use(self, op):
        import collections
        e = self.plan["ops"].get(op)
        return collections.Counter(v for v in (e["slots"].values() if e else []) if v)

    # ---------------- operators / heroes
    def op_rows(self):
        rows = []
        for op, o in self.ops.items():
            hero = self.hero_of(op)
            if hero is None and not o["selectable"]:
                continue
            rows.append(op)
        prio = {op: i for i, (_h, op) in enumerate(getattr(self.vp, "REAL_MAIN", []))}   # owner's order: carv=Luke first
        rows.sort(key=lambda op: (not self.ops[op]["selectable"], self.hero_of(op) is None, prio.get(op, 99), op))
        return rows

    def free_ops(self):
        return [op for op in self.ops if self.hero_of(op) is None and self.ops[op]["slots"]]

    def move_hero(self, op_from, op_to):
        """put the hero of op_from on op_to; op_to's hero (if any) goes to op_from. Choices follow the BO7 event."""
        if op_from == op_to:
            return "same operator"
        ha, hb = self.hero_of(op_from), self.hero_of(op_to)
        if ha is None:
            raise ValueError("%s has no hero" % op_from)
        plan = self.plan["ops"]
        old_a, old_b = plan.get(op_from), plan.get(op_to)
        plan[op_to] = self._carry(old_a, op_from, op_to)
        if hb is not None:
            plan[op_from] = self._carry(old_b, op_to, op_from)
        else:
            plan.pop(op_from, None)
        # the assign file: op fields stay with the op, hero fields move
        rows = self.assign_doc["assign"]
        ra = next(r for r in rows if r["op"] == op_from)
        rb = next((r for r in rows if r["op"] == op_to), None)
        hero_keys = ("hero", "hero_display", "lines", "lines_by_event")
        if rb is not None:
            for k in hero_keys:
                if k in ra or k in rb:
                    ra[k], rb[k] = rb.get(k), ra.get(k)
        else:
            o = self.ops[op_to]
            ra["op"] = op_to
            if "op_name" in ra:
                ra["op_name"] = o["name"]
            if "selectable_in_install" in ra:
                ra["selectable_in_install"] = o["selectable"]
            if "zm_slots" in ra:
                ra["zm_slots"] = o["zm_zone_slots"]
            if "all_slots" in ra:
                ra["all_slots"] = o["all_slots"]
            free = self.assign_doc.setdefault("free_operators", [])
            if op_to in free:
                free.remove(op_to)
            if op_from not in free:
                free.insert(0, op_from)
        # the Character Maker's link: heroes linked to op_from <-> op_to
        if self.chars_text is not None:
            def sw(m):
                return '"voice": "%s"' % (op_to if m.group(1) == op_from else op_from)
            self.chars_text = re.sub(r'"voice": "(%s|%s)"' % (re.escape(op_from), re.escape(op_to)), sw, self.chars_text)
        return "%s now voices %s%s" % (self.hero_display(ha), op_to,
                                       ("; %s now voices %s" % (self.hero_display(hb), op_from)) if hb else "")

    def _carry(self, old, op_old, op_new):
        """the same hero moved to another operator: each slot keeps the line chosen for the same BO7 event"""
        hero = old["hero"]
        new = {"hero": hero, "slots": {}}
        ob = self.ops[op_old]
        for s in self.ops[op_new]["slots"]:
            got = False
            for c in s["events"]:
                a_old = ob["by_conv"].get(c)
                if a_old is not None and a_old in old["slots"]:
                    new["slots"][s["alias"]] = old["slots"][a_old]
                    got = True
                    break
            if not got:
                new["slots"][s["alias"]] = ""
        todo = [a for a, v in new["slots"].items() if v == ""]
        for a in todo:
            new["slots"][a] = None
        if todo:
            self._autofill(new, op_new, "any", only=todo)
        return new

    def characters_linked(self, op):
        """Character Maker rows whose voice pack is this operator: [(idx, name)]"""
        if self.chars_text is None:
            return []
        try:
            doc = json.loads(self.chars_text)
        except ValueError:
            return []
        return [(h["idx"], h["row"].get("name", "")) for h in doc.get("heroes", []) if h.get("voice") == op]

    # ---------------- undo snapshots
    def snapshot(self):
        return (copy.deepcopy(self.plan), copy.deepcopy(self.assign_doc), self.chars_text)

    def restore_snapshot(self, snap):
        self.plan, self.assign_doc, self.chars_text = copy.deepcopy(snap[0]), copy.deepcopy(snap[1]), snap[2]

    # ---------------- text of the files
    def plan_text(self):
        return json.dumps(self.plan, indent=1, ensure_ascii=False) + "\n"

    def assign_out_text(self):
        if json.loads(self.assign_text) == self.assign_doc:
            return self.assign_text
        # same layout as bo3_vo_pack.wjson (indent 1, text mode on Windows = CRLF, no final newline); keep what the file had
        t = json.dumps(self.assign_doc, indent=1, ensure_ascii=False)
        if "\r\n" in self.assign_text:
            t = t.replace("\n", "\r\n")
        if self.assign_text.endswith("\n") and not t.endswith("\n"):
            t += "\r\n" if "\r\n" in self.assign_text else "\n"
        return t

    def pending(self):
        """[(path, what)] of the files SAVE would write"""
        out = []
        if self.plan_text_disk != self.plan_text():
            out.append((self.p.plan, "the slot plan"))
        if self.assign_out_text() != self.assign_text:
            out.append((self.p.assign, "which hero voices which operator"))
        if self.chars_text is not None and sha(self.chars_text) != self.chars_sha_loaded:
            out.append((self.p.characters, "the Character Maker's voice links"))
        return out

    def changed_on_disk(self):
        bad = []
        if sha(read_text(self.p.assign)) != self.loaded_sha["assign"]:
            bad.append(self.p.assign)
        if os.path.isfile(self.p.plan) and (self.loaded_sha["plan"] is None or sha(read_text(self.p.plan)) != self.loaded_sha["plan"]):
            bad.append(self.p.plan)
        if self.chars_sha_loaded and os.path.isfile(self.p.characters) and sha(read_text(self.p.characters)) != self.chars_sha_loaded:
            bad.append(self.p.characters)
        return bad

    def backup_dir(self, tag="voicemaker"):
        stamp = datetime.datetime.now().strftime("%m%d_%H%M%S")
        b = os.path.join(self.p.backups, "%s_%s" % (stamp, tag))
        os.makedirs(b, exist_ok=True)
        return b

    def save(self, log=print):
        """backup, then write the changed data files. Refuses when another tool changed one since loading."""
        todo = self.pending()
        if not todo:
            return {"ok": True, "written": [], "backup": None}
        bad = [p for p in self.changed_on_disk() if p in [t[0] for t in todo]]
        chars_out = None
        if self.p.characters in [t[0] for t in todo]:
            # only the "voice" fields we changed are put onto the file as it is NOW (the Character Maker may have saved)
            chars_out = self._merge_chars()
            if chars_out is None and self.p.characters not in bad:
                chars_out = self.chars_text
            if chars_out is not None and self.p.characters in bad:
                bad.remove(self.p.characters)
        if bad:
            return {"ok": False, "error": "changed by another tool since the Voice Maker loaded it - press Reload first:\n  " +
                                          "\n  ".join(bad)}
        b = self.backup_dir()
        man = []
        for path, _w in todo:
            if os.path.isfile(path):
                dst = os.path.join(b, "data", os.path.relpath(path, self.p.data))
                os.makedirs(os.path.dirname(dst), exist_ok=True)
                shutil.copy2(path, dst)
                man.append({"file": path, "backup": dst, "sha1": sha(read_text(path))})
            else:
                man.append({"file": path, "backup": None, "note": "new file (restore = delete it)"})
        write_text(os.path.join(b, "manifest.json"), json.dumps({"tool": "voice_maker", "files": man}, indent=1))
        write_text(os.path.join(b, "RESTORE.txt"), "Blackwing Voice Maker backup. Copy the files under data\\ back into "
                                                   "%s (or use 'Restore last backup' in the Voice Maker).\n" % self.p.data)
        written = []
        for path, what in todo:
            if path == self.p.plan:
                txt = self.plan_text()
                write_text(path, txt)
                self.plan_text_disk = txt
                self.loaded_sha["plan"] = sha(txt)
            elif path == self.p.assign:
                txt = self.assign_out_text()
                write_text(path, txt)
                self.assign_text = txt
                self.loaded_sha["assign"] = sha(txt)
            elif path == self.p.characters:
                write_text(path, chars_out)
                self.chars_text = self.chars_text_loaded = chars_out
                self.chars_sha_loaded = sha(chars_out)
                self.loaded_sha["chars"] = self.chars_sha_loaded
            written.append(path)
            log("wrote %s (%s)" % (path, what))
        return {"ok": True, "written": written, "backup": b}

    def _merge_chars(self):
        """our 'voice' edits (loaded file -> now) applied to the file on disk; None if that file is not plain
        indent-1 JSON (then the save is refused instead)"""
        try:
            before = {h["idx"]: h.get("voice") for h in json.loads(self.chars_text_loaded)["heroes"]}
            now = {h["idx"]: h.get("voice") for h in json.loads(self.chars_text)["heroes"]}
            disk_text = read_text(self.p.characters)
            disk = json.loads(disk_text)
        except (OSError, ValueError, KeyError, TypeError):
            return None
        if json.dumps(disk, indent=1, ensure_ascii=False) + "\n" != disk_text:
            return None
        for h in disk["heroes"]:
            i = h.get("idx")
            if i in now and now[i] != before.get(i):
                h["voice"] = now[i]
        return json.dumps(disk, indent=1, ensure_ascii=False) + "\n"

    def last_backup(self):
        c = sorted(glob.glob(os.path.join(self.p.backups, "*_voicemaker")))
        return c[-1] if c else None

    def restore(self, bdir, log=print):
        man = load_json(os.path.join(bdir, "manifest.json"))
        n = 0
        for f in man["files"]:
            if f.get("backup") and os.path.isfile(f["backup"]):
                shutil.copy2(f["backup"], f["file"])
                n += 1
                log("restored %s" % f["file"])
            elif f.get("backup") is None and os.path.isfile(f["file"]):
                os.remove(f["file"])
                n += 1
                log("removed %s (it did not exist before)" % f["file"])
        for d in (man.get("packs") or []):
            src, dst = d["backup"], d["folder"]
            if os.path.isdir(src):
                if os.path.isdir(dst):
                    shutil.rmtree(dst)
                shutil.copytree(src, dst)
                n += 1
                log("restored %s" % dst)
        return n

    # ---------------- build / install
    def build(self, ops, out=None, log=print, backup=True):
        """bo3_vo_pack.py build --slots real --plan <saved plan> --hash full for these operators. Needs a saved plan."""
        out = out or self.p.packs
        if self.pending():
            return {"ok": False, "error": "save first (the builder reads the saved plan)"}
        if not ffmpeg_exe():
            return {"ok": False, "error": "ffmpeg is not on PATH (it converts our WAV lines to Ogg Opus)"}
        bdir = None
        if backup and os.path.abspath(out).lower() == os.path.abspath(self.p.packs).lower():
            bdir = self.backup_dir("voicemaker_packs")
            packs = []
            for op in ops:
                src = os.path.join(out, op)
                if os.path.isdir(src):
                    dst = os.path.join(bdir, "packs_v2", op)
                    shutil.copytree(src, dst)
                    packs.append({"folder": src, "backup": dst})
            write_text(os.path.join(bdir, "manifest.json"), json.dumps({"tool": "voice_maker build", "files": [], "packs": packs}, indent=1))
            log("backup of %d pack folder(s): %s" % (len(packs), bdir))
        cmd = [python_exe(), "-I", self.p.pack_script, "build", "--slots", "real", "--ops", ",".join(ops),
               "--plan", self.p.plan, "--hash", "full", "--out", out, "--data", self.p.data]
        log("running: bo3_vo_pack.py build --slots real --ops %s --plan vo_plan.json --hash full" % ",".join(ops))
        r = subprocess.run(cmd, capture_output=True, text=True, creationflags=NOWIN, cwd=self.p.tools)
        for line in (r.stdout + r.stderr).splitlines():
            if line.strip():
                log(line)
        if r.returncode != 0:
            return {"ok": False, "error": "the builder stopped (exit %d)" % r.returncode, "backup": bdir}
        problems = []
        for op in ops:
            pk = None
            try:
                pk = load_json(os.path.join(out, op, "pack.json"))
            except (OSError, ValueError):
                problems.append("%s: no pack.json written" % op)
                continue
            c = self.coverage(op)
            folder = os.path.join(out, op, pk["folder"])
            names = set(os.listdir(folder)) if os.path.isdir(folder) else set()
            want = {kronos_name(self.ops[op]["by_alias"][a]["full"]) for a, v in self.plan["ops"][op]["slots"].items() if v}
            if names != want:
                problems.append("%s: %d files written, %d planned (%d differ)" % (op, len(names), len(want), len(names ^ want)))
            if pk.get("hash_rule") != "full64":
                problems.append("%s: pack built with %s names" % (op, pk.get("hash_rule")))
            log("%s: %d files, %d empty slots, names = full 64-bit FNV  (%s)" % (op, len(names), c["empty"], folder))
        return {"ok": not problems, "error": "\n".join(problems), "backup": bdir}

    def name_index(self):
        """file name -> (op, rule) for every slot of every operator ('full', 'bank' or 'both')"""
        idx = {}
        for op, o in self.ops.items():
            for s in o["slots"]:
                f, b = kronos_name(s["full"]), kronos_name(s["alias"])
                if f == b:
                    idx[f] = (op, "both")
                else:
                    idx[f] = (op, "full")
                    idx[b] = (op, "bank")
        return idx

    def installed(self, target=None):
        """installed bw_vo_* folders: {folder: {"files": n, "ops": {op: n}, "rule": full/bank/mixed}}"""
        target = target or self.p.kronos_audio
        idx = self.name_index()
        out = {}
        for d in sorted(glob.glob(os.path.join(target, "bw_vo_*"))):
            if not os.path.isdir(d):
                continue
            import collections
            ops, rules, n = collections.Counter(), collections.Counter(), 0
            for f in os.listdir(d):
                if not f.lower().endswith(".ogg"):
                    continue
                n += 1
                hit = idx.get(f.lower())
                if hit:
                    ops[hit[0]] += 1
                    rules[hit[1]] += 1
            rule = "full" if rules["full"] and not rules["bank"] else "bank" if rules["bank"] and not rules["full"] else \
                "mixed" if rules["full"] and rules["bank"] else "both"
            out[os.path.basename(d)] = {"files": n, "ops": dict(ops), "rule": rule, "path": d}
        return out

    def installed_for(self, op, target=None):
        return {f: i for f, i in self.installed(target).items() if op in i["ops"]}

    def _ps(self, args, target=None):
        cmd = ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", self.p.install_ps1] + args
        if target:
            cmd += ["-Target", target]
        r = subprocess.run(cmd, capture_output=True, text=True, creationflags=NOWIN, cwd=self.p.packs)
        return r.returncode, (r.stdout + r.stderr).strip()

    def install(self, op, target=None, log=print):
        target = target or self.p.kronos_audio
        run = bo7_running()
        if run:
            return {"ok": False, "error": "BO7 is running (%s) - close the game first, then Install." % ", ".join(run)}
        pk = self.pack_json(op)
        if not pk:
            return {"ok": False, "error": "no pack built for %s yet - press BUILD first" % op}
        if pk.get("hero") != self.hero_of(op):
            return {"ok": False, "error": "the built pack of %s is %s, but %s is assigned now - press BUILD first" % (
                op, pk.get("hero_display"), self.hero_display(self.hero_of(op)))}
        if pk.get("hash_rule") != "full64":
            return {"ok": False, "error": "the built pack of %s still has the old 63-bit file names - press BUILD first" % op}
        stale = {f: i for f, i in self.installed_for(op, target).items() if f != pk["folder"]}
        here = os.path.join(target, pk["folder"])
        other_in_target = {}
        if os.path.isdir(here):
            other_in_target = {o: n for o, n in self.installed(target).get(pk["folder"], {}).get("ops", {}).items() if o != op}
        b = self.backup_dir("voicemaker_install")
        saved = []
        for f in list(stale) + ([pk["folder"]] if os.path.isdir(here) else []):
            src = os.path.join(target, f)
            if os.path.isdir(src):
                shutil.copytree(src, os.path.join(b, "Audio", f))
                saved.append({"folder": src, "backup": os.path.join(b, "Audio", f)})
        write_text(os.path.join(b, "manifest.json"), json.dumps({"tool": "voice_maker install", "files": [], "packs": saved}, indent=1))
        if saved:
            log("backup of the installed folder(s): %s" % b)
        for f in stale:
            p = os.path.join(target, f)
            if os.path.basename(p).startswith("bw_vo_") and os.path.dirname(os.path.abspath(p)).lower() == os.path.abspath(target).lower():
                shutil.rmtree(p)
                log("removed the old pack %s (it also carried %s's slots)" % (f, op))
        code, text = self._ps(["-Op", op], target if target != self.p.kronos_audio else None)
        for line in text.splitlines():
            log(line)
        if code != 0:
            return {"ok": False, "error": text or "install_pack.ps1 exit %d" % code, "backup": b}
        note = ""
        if other_in_target:
            note = "the folder %s held the pack of %s before; that operator has no installed voice now" % (
                pk["folder"], ", ".join(sorted(other_in_target)))
            log(note)
        return {"ok": True, "backup": b, "note": note}

    def uninstall(self, op, target=None, log=print):
        target = target or self.p.kronos_audio
        run = bo7_running()
        if run:
            return {"ok": False, "error": "BO7 is running (%s) - close the game first." % ", ".join(run)}
        found = self.installed_for(op, target)
        if not found:
            return {"ok": True, "note": "%s has no installed pack" % op}
        b = self.backup_dir("voicemaker_uninstall")
        saved = []
        for f in found:
            src = os.path.join(target, f)
            shutil.copytree(src, os.path.join(b, "Audio", f))
            saved.append({"folder": src, "backup": os.path.join(b, "Audio", f)})
        write_text(os.path.join(b, "manifest.json"), json.dumps({"tool": "voice_maker uninstall", "files": [], "packs": saved}, indent=1))
        for f in found:
            p = os.path.join(target, f)
            if f.startswith("bw_vo_"):
                shutil.rmtree(p)
                log("removed %s" % p)
        return {"ok": True, "backup": b}

    # ---------------- export
    def export(self, folder=None, bo3=None):
        folder = folder or self.p.export_dir
        os.makedirs(folder, exist_ok=True)
        inst = self.installed()
        rows = []
        for op in self.op_rows():
            c = self.coverage(op)
            folders = [f for f, i in inst.items() if op in i["ops"]]
            rule = ",".join(sorted({inst[f]["rule"] for f in folders}))
            pk = self.pack_json(op) or {}
            rows.append({"op": op, "bo7 operator": c["op_name"], "selectable in BO7": "yes" if c["selectable"] else "no",
                         "hero": c["hero_display"], "BO7 slots": c["slots"], "filled": c["filled"],
                         "exact": c["exact"], "related": c["related"], "generic": c["generic"],
                         "empty": c["empty"] + c["missing"], "ZM slots filled": "%d/%d" % (c["zm_filled"], c["zm_slots"]),
                         "lines used": c["distinct"], "hero lines": c["hero_lines"],
                         "built": "yes (%s)" % pk.get("hash_rule", "bank63") if pk else "no",
                         "installed": ("%s (%s names)" % (",".join(folders), rule)) if folders else "no",
                         "coverage": self.coverage_text(op)})
        cp = os.path.join(folder, "voice_coverage.csv")
        with open(cp, "w", encoding="utf-8-sig", newline="") as f:
            w = csv.DictWriter(f, fieldnames=list(rows[0]))
            w.writeheader()
            w.writerows(rows)
        md = ["# Blackwing voice coverage (BO7 operator packs)", "",
              "Made by the Blackwing Voice Maker %s. Only the 12 operators BO7 lets you pick can be heard; each hero pack "
              "rides on one operator. New audio comes only from our own BO3 lines." % datetime.datetime.now().strftime("%Y-%m-%d %H:%M"), "",
              "| " + " | ".join(k for k in rows[0] if k != "coverage") + " |", "|" + "---|" * (len(rows[0]) - 1)]
        for r in rows:
            md.append("| " + " | ".join(str(r[k]) for k in r if k != "coverage") + " |")
        out = [cp]
        if bo3 is not None:
            bp = os.path.join(folder, "bo3_voice_check.csv")
            with open(bp, "w", encoding="utf-8-sig", newline="") as f:
                w = csv.writer(f)
                w.writerow(["character", "speaker", "lines", "problems", "missing/silent/dropped lines"])
                for sp in bo3.speakers():
                    probs = [l for l in bo3.by_speaker[sp] if l["problems"]]
                    w.writerow([bo3.speaker_name(sp), sp, len(bo3.by_speaker[sp]), len(probs),
                                "; ".join("%s [%s]" % (l["id"], ", ".join(p[1] for p in l["problems"])) for l in probs[:30])])
            md += ["", "## BO3 characters with voice problems", "", "| character | lines | problems |", "|---|---|---|"]
            for sp in bo3.speakers():
                probs = [l for l in bo3.by_speaker[sp] if l["problems"]]
                if probs:
                    md.append("| %s (%s) | %d | %d: %s |" % (bo3.speaker_name(sp), sp, len(bo3.by_speaker[sp]), len(probs),
                                                           ", ".join(sorted({p[1] for l in probs for p in l["problems"]}))))
            out.append(bp)
        mp = os.path.join(folder, "voice_coverage.md")
        write_text(mp, "\n".join(md) + "\n")
        out.append(mp)
        tsv = "\t".join(k for k in rows[0]) + "\n" + "\n".join("\t".join(str(r[k]) for k in r) for r in rows) + "\n"
        return out, tsv

    def refresh_lines(self, log=print):
        """bo3_vo_pack.py lines: re-read our BO3 lines into data/bo3_hero_vo_lines.json (backup first)"""
        b = self.backup_dir("voicemaker")
        dst = os.path.join(b, "data", "bo3_hero_vo_lines.json")
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        shutil.copy2(self.p.lines, dst)
        write_text(os.path.join(b, "manifest.json"), json.dumps({"tool": "voice_maker lines", "files": [
            {"file": self.p.lines, "backup": dst}]}, indent=1))
        r = subprocess.run([python_exe(), "-I", self.p.pack_script, "lines", "--data", self.p.data], capture_output=True, text=True,
                           creationflags=NOWIN, cwd=self.p.tools)
        for line in (r.stdout + r.stderr).splitlines()[-40:]:
            log(line)
        return r.returncode == 0, b


# ------------------------------------------------------------------ playback (Windows' own player, no downloads)
def _play_fingerprint(path):
    """sha1 of a file's bytes (streamed, 1 MiB at a time); None if it cannot be read.
    The preview cache key is path + CONTENT hash (was: path + size + mtime): a
    file re-encoded to the same size with its mtime kept reused the old preview
    wav, so the Maker played the wrong line. Same 16-hex-char layout as before.
    (12-01 Muse voice_play_cache_fix, merged f1)"""
    h = hashlib.sha1()
    try:
        with open(path, "rb") as fh:
            while True:
                chunk = fh.read(1 << 20)
                if not chunk:
                    break
                h.update(chunk)
    except OSError:
        return None
    return hashlib.sha1((os.path.abspath(path) + "|" + h.hexdigest()).encode()).hexdigest()[:16]


class Player:
    def __init__(self, cache):
        self.dir = os.path.join(cache, "play")
        os.makedirs(self.dir, exist_ok=True)

    def stop(self):
        try:
            import winsound
            winsound.PlaySound(None, 0)
        except Exception:
            pass

    def play_wav(self, path):
        import winsound
        self.stop()
        winsound.PlaySound(path, winsound.SND_FILENAME | winsound.SND_ASYNC | winsound.SND_NODEFAULT)

    def as_wav(self, path):
        """any file ffmpeg reads (the built .ogg) -> a temp 16-bit WAV that Windows can play"""
        ff = ffmpeg_exe()
        if not ff:
            raise RuntimeError("ffmpeg is not on PATH, so only our source WAV files can be played")
        key = _play_fingerprint(path)
        if key is None:
            raise RuntimeError("cannot read %s" % path)
        dst = os.path.join(self.dir, key + ".wav")
        if not os.path.isfile(dst):
            r = subprocess.run([ff, "-hide_banner", "-loglevel", "error", "-y", "-i", path, "-ac", "1", "-ar", "48000",
                                "-c:a", "pcm_s16le", dst], capture_output=True, text=True, creationflags=NOWIN)
            if r.returncode != 0:
                try:
                    os.remove(dst)  # a failed encode must not leave a partial file the next call trusts
                except OSError:
                    pass
                raise RuntimeError("ffmpeg could not read %s: %s" % (path, r.stderr.strip()[:200]))
        return dst

    def play(self, path):
        if path.lower().endswith(".wav"):
            try:
                self.play_wav(path)
                return
            except RuntimeError:
                pass
        self.play_wav(self.as_wav(path))


# ------------------------------------------------------------------ BO3 voices (read only)
BO3_MAPS = [
    # name, voices sheet, strip sheet, alias file name of that map (the deploy writes <map>_aliases.csv)
    ("Blackwing + Mustafar", os.path.join("sheets", "voices.json"), None),
    ("Thanksgiving", os.path.join("map3", "sheets", "voices.json"), os.path.join("map3", "zone_strip.json")),
    ("Christmas", os.path.join("map4", "sheets", "voices.json"), os.path.join("map4", "zone_strip.json")),
]


def wav_info(path):
    """(seconds, 16-bit peak) of a PCM WAV; peak from every 7th sample (enough to tell silence from a voice)"""
    with wave.open(path, "rb") as w:
        n, sr, sw = w.getnframes(), w.getframerate(), w.getsampwidth()
        data = w.readframes(n)
    dur = n / float(sr or 1)
    if sw == 2:
        a = array.array("h")
        a.frombytes(data[: len(data) // 2 * 2])
        s = a[::7]
        peak = max(max(s), -min(s)) if len(s) else 0
    elif sw == 1:
        peak = (max(data) - 128) * 256 if data else 0
    else:
        peak = 32767
    return round(dur, 3), int(peak)


class BO3Voices:
    """every voice line of every BO3 map, with its problems: no alias row, alias CSV not in the .szc, WAV missing,
    silent or very short WAV, or dropped from a stripped map's bank by its zone_strip sound_drop"""

    def __init__(self, root, cache_dir, scan_wavs=True, log=None):
        self.root = root
        self.cache_path = os.path.join(cache_dir, "wavscan.json")
        self.log = log or (lambda s: None)
        try:
            self.wcache = load_json(self.cache_path)
        except (OSError, ValueError):
            self.wcache = {}
        self.load(scan_wavs)

    def load(self, scan_wavs=True):
        r = self.root
        # alias CSVs
        self.alias = {}
        self.csvs = []
        adir = os.path.join(r, "sound", "aliases")
        szc_path = os.path.join(r, "sound", "zoneconfig", "zm_battlefront_outbreak.szc")
        szc = read_bytes(szc_path) if os.path.isfile(szc_path) else b""
        for f in sorted(glob.glob(os.path.join(adir, "*.csv"))):
            name = os.path.basename(f)
            raw = read_bytes(f)
            lines = raw.count(b"\n")
            listed = szc.count(('"' + name[:-4] + '"').encode()) == 1 and szc.count(('"' + name + '"').encode()) == 1
            self.csvs.append({"file": name, "lines": lines, "cap": ALIAS_LINE_CAP, "over": lines > ALIAS_LINE_CAP,
                              "in_szc": listed, "needs_szc": name.lower().startswith("zm_outbreak_aliases")})
            with open(f, encoding="latin1", newline="") as fh:
                rd = csv.reader(fh)
                next(rd, None)
                for row in rd:
                    if row and row[0] and not row[0].startswith("#"):
                        self.alias.setdefault(row[0].strip(), (name, row[3].strip() if len(row) > 3 else ""))
        csv_ok = {c["file"]: (c["in_szc"] or not c["needs_szc"]) and not c["over"] for c in self.csvs}
        # speakers -> BO7 hero (bo3_vo_pack.HEROES)
        self.hero_of_speaker, self.hero_name = {}, {}
        try:
            if TOOLS not in sys.path:
                sys.path.insert(0, TOOLS)
            import bo3_vo_pack
            for key, disp, speakers, _rx, _sex in bo3_vo_pack.HEROES:
                for s in speakers:
                    self.hero_of_speaker.setdefault(s, key)
                self.hero_name[key] = disp
        except Exception:
            pass
        self.lines = []
        self.by_speaker = {}
        for mname, sheet, strip in BO3_MAPS:
            sp = os.path.join(r, sheet)
            if not os.path.isfile(sp):
                continue
            drop = []
            if strip and os.path.isfile(os.path.join(r, strip)):
                try:
                    drop = [re.compile(x) for x in load_json(os.path.join(r, strip)).get("sound_drop", [])]
                except (ValueError, re.error):
                    drop = []
            for v in load_json(sp):
                if v.get("kind") != "line":
                    continue
                if v.get("only_map"):
                    where = {"zm_harvest_feast": "Thanksgiving", "zm_battlefront_mustafar": "Mustafar",
                             "zm_battlefront_outbreak": "Blackwing", "zm_yule_market": "Christmas"}.get(v["only_map"], v["only_map"])
                else:
                    where = mname
                a = v.get("alias", "")
                probs = []
                row = self.alias.get(a)
                wav = None
                if not row:
                    probs.append(("ERR", "no alias row in sound/aliases (silent)"))
                else:
                    if not csv_ok.get(row[0], True):
                        probs.append(("ERR", "%s is over the line cap or not listed once in the .szc" % row[0]))
                    wav = os.path.join(r, "sound_assets", row[1]) if row[1] else None
                if wav is None:
                    cand = os.path.join(r, "sound_assets", "zm_outbreak", v.get("file", ""))
                    wav = cand if v.get("file") and os.path.isfile(cand) else None
                if wav is None or not os.path.isfile(wav):
                    probs.append(("ERR", "WAV file missing"))
                    wav = None
                for rx in drop:
                    if a and rx.fullmatch(a):
                        probs.append(("ERR", "dropped from the %s bank (zone_strip sound_drop %s)" % (mname, rx.pattern)))
                        break
                l = {"id": v["id"], "speaker": v.get("speaker", "?"), "event": v.get("event", ""), "text": v.get("text", ""),
                     "film": v.get("film", ""), "alias": a, "map": where, "sheet": sheet, "wav": wav, "problems": probs,
                     "dur": None, "peak": None}
                self.lines.append(l)
                self.by_speaker.setdefault(l["speaker"], []).append(l)
        if scan_wavs:
            self.scan_wavs()

    def scan_wavs(self, progress=None):
        """silent / very short WAV check (cached by size + time in %LOCALAPPDATA%\\BlackwingVoiceMaker\\wavscan.json)"""
        done = 0
        todo = sorted({l["wav"] for l in self.lines if l["wav"]})
        info = {}
        for i, w in enumerate(todo):
            try:
                st = os.stat(w)
                key = "%s|%d|%d" % (w.lower(), st.st_size, int(st.st_mtime))
                if key not in self.wcache:
                    self.wcache[key] = list(wav_info(w))
                    done += 1
                info[w] = self.wcache[key]
            except (OSError, wave.Error, EOFError) as e:
                info[w] = ["bad", str(e)[:80]]
            if progress and i % 50 == 0:
                progress(i, len(todo))
        for l in self.lines:
            if not l["wav"] or l["wav"] not in info:
                continue
            d = info[l["wav"]]
            if d[0] == "bad":
                l["problems"].append(("ERR", "WAV cannot be read: %s" % d[1]))
                continue
            l["dur"], l["peak"] = d
            if d[1] < SILENT_PEAK:
                l["problems"].append(("ERR", "silent WAV (peak %d)" % d[1]))
            elif d[0] < SHORT_S:
                l["problems"].append(("WARN", "very short WAV (%.2f s)" % d[0]))
        if done:
            try:
                write_text(self.cache_path, json.dumps(self.wcache))
            except OSError:
                pass
        return done

    def speakers(self):
        return sorted(self.by_speaker, key=lambda s: (-sum(1 for l in self.by_speaker[s] if l["problems"]), self.speaker_name(s).lower()))

    def speaker_name(self, sp):
        k = self.hero_of_speaker.get(sp)
        if k and k in self.hero_name:
            return self.hero_name[k] + ("" if sp == k else " (%s)" % sp)
        return sp.replace("_", " ").title()

    def summary(self):
        n_err = sum(1 for l in self.lines if any(p[0] == "ERR" for p in l["problems"]))
        return {"lines": len(self.lines), "speakers": len(self.by_speaker), "lines_with_errors": n_err,
                "csvs": self.csvs}


def run_doctor(paths, map_key, only="alias_caps,szc_once", log=print):
    """the BO3 port doctor (Settings > Paths), read-only, on the live project"""
    if not os.path.isfile(paths.doctor):
        return 2, ("the port doctor is not at %s" % paths.doctor if paths.doctor else
                   "BO3 port doctor not set: set it in Settings > Paths (optional)")
    cmd = [python_exe(), "-I", paths.doctor, "--root", paths.bo3, "--map", map_key, "--only", only, "--no-mod-tools", "--quiet"]
    r = subprocess.run(cmd, capture_output=True, text=True, creationflags=NOWIN, cwd=paths.bo3)
    return r.returncode, (r.stdout + r.stderr).strip()


def main(argv):
    """CLI: python -I voice_maker_core.py coverage | export | bo3   (--target bo3: voice_bo3_export.py)"""
    if "--target" in argv:   # 12-01 claude-bo3-char-voice-text: --target bo3 = the BO3 export (voice_bo3_export.py), BO7 unchanged
        i = argv.index("--target")
        if i + 1 < len(argv) and str(argv[i + 1]).lower() == "bo3":
            import voice_bo3_export
            return voice_bo3_export.main([x for j, x in enumerate(argv) if j not in (i, i + 1)])
        argv = [x for j, x in enumerate(argv) if j not in (i, i + 1)]
    m = Model()
    for s in m.messages:
        print(s)
    if not argv or argv[0] == "coverage":
        for op in m.op_rows():
            print("%-5s %s" % (op, m.coverage_text(op)))
    elif argv[0] == "export":
        b = BO3Voices(m.p.bo3, m.p.cache)
        files, _ = m.export(bo3=b)
        print("\n".join(files))
    elif argv[0] == "bo3":
        b = BO3Voices(m.p.bo3, m.p.cache)
        print(json.dumps(b.summary(), indent=1))
        for sp in b.speakers()[:40]:
            probs = [l for l in b.by_speaker[sp] if l["problems"]]
            if probs:
                print("%-40s %3d lines, %3d with problems: %s" % (b.speaker_name(sp), len(b.by_speaker[sp]), len(probs),
                                                                  sorted({p[1][:60] for l in probs for p in l["problems"]})[:3]))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
