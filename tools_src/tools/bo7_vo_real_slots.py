"""bo7_vo_real_slots.py - BO7's REAL Zombies operator voice-over aliases (per operator code + event), from the game files.

How BO7 picks an operator VO line (found 11-29 from the game's own data, nothing downloaded):
  1. scripts/mp/zm/systems/zm_vo.gsc + scripts/mp/battlechatter_mp.gsc (srv_ingame_zm, decompiled with acts gscd):
     ZM operator VO is battlechatter. The gametype bundle's battlechatterlist names a script bundle of type
     battlechatterlist; its arrays battlechatterevents / pingevents hold {eventname, conversation, soundevent}.
     battlechatter_mp::function_694f04feb7ef7c08(event) -> level.bcinfo[event].conversation, then playsoundevent().
  2. The conversation/soundevent asset (global_shared_mp) holds one 64-bit KEY (+ a fallback soundevent).
  3. The key is FNV-1a 64 of a name PREFIX (e.g. "dx_op_bttl_promotionreact_" = 20d89c54a6c4d8be, checked), and the
     alias the game plays for operator <op> is that prefix + the 4-letter operator code: alias hash =
     FNV-1a64 continued from the key over "<op>". Verified: the result is a real alias in a loaded sound bank
     (GrayWolf sndlinks of the eng_* zones) for 600+ keys x 80+ operator codes; nothing is guessed.
  So the real alias NAMES are still unknown (prefix strings not cracked), but every alias HASH is exact.

Kronos: Assets\\Audio\\hash_<16hex>.ogg is taken as-is. We write the bank's own value (63-bit, top bit clear = what
the sound bank stores and what GrayWolf/acts print). That matches whether Kronos masks bit 63 or not.

Inputs (made 11-29 on the main PC, kept in <voices_root>):
  gw_sndlinks_all\\bo7\\sndlinks\\*.tsv   GrayWolf disk-export --type sndlinks of eng_*.ff + zm zones (alias -> files)
  real_work\\soundevents.csv             'soundevent,' rows of GrayWolf --type refs (all those zones), zone prefixed
  real_work\\<bundle>.json               GrayWolf --type bundles: the battlechatterlist bundles (type 769e8a5bb4c97a04)
  real_work\\acts_names.txt              acts hashreplacer names for the event/conversation hashes
Run: python -I tools\\bo7_vo_real_slots.py   -> data\\bo7_vo_slots_real.json + .md
"""
import collections
import glob
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))) if os.path.dirname(os.path.abspath(__file__)) not in sys.path else None
import bw_paths  # noqa: E402  PORTABLE TOOLS 11-30: folders come from the shared config
PROTO = bw_paths.workbench()
DATA = os.path.join(PROTO, "data")
VO = bw_paths.voices_root()
SNDLINKS = os.path.join(VO, r"gw_sndlinks_all\bo7\sndlinks")
WORK = os.path.join(VO, "real_work")
OUT_JSON = os.path.join(DATA, "bo7_vo_slots_real.json")
MASK = 0x7FFFFFFFFFFFFFFF
P = 0x100000001B3
U64 = (1 << 64) - 1

# ZM battlechatter lists = the battlechatterlist bundles that carry the zm_* events (global_shared_mp)
ZM_LISTS = ["199dcba19ed55f0e", "19e5aaa19f12dc9e"]
# sound zones a Zombies match loads (English); eng_ingame_br/mp/ob are other modes
ZM_ZONES_PREFIX = ("eng_ingame_zm", "eng_zm_", "eng_global_stream_mp", "eng_global")

# operator codes that the BO7 install has a select portrait for (ui_icon_operators_select_<name>, portraits helper 11-29)
SELECTABLE = {"carv": "Carver", "grey": "Grey", "maya": "Maya", "weav": "Weaver", "brie": "Brie", "iris": "Iris",
              "voss": "Voss", "rave": "Raven", "ambr": "Amber", "prpl": "Purple", "scar": "Scarlet", "mgnt": "Magenta"}

# real event (conversation name) -> (group, our BO3 events best first); first regex that matches wins
EVENT_RULES = [
    (r"kill_zombie_generic$", "kill", ["kill", "multi_kill", "hero_dealt"]),
    (r"kill_zombie_critical_kill$", "headshot", ["kill", "multi_kill", "hero_dealt"]),
    (r"kill_zombie_melee$", "kill_melee", ["kill", "multi_kill", "hero_dealt"]),
    (r"see_critical_kill$", "teammate_kill", ["hero_dealt", "kill"]),
    (r"scoreevent_zm_multikill$|scoreevent_zm_vehilcekill$", "multikill", ["multi_kill", "kill"]),
    (r"^bc_ammomod_", "ammo_mod_kill", ["multi_kill", "kill", "hero_dealt"]),
    (r"zm_firstkill_", "special_first_kill", ["boss_killed", "multi_kill", "kill"]),
    (r"player_last_stand$", "downed", ["player_down", "low_health"]),
    (r"action_reviving$", "reviving", ["player_revived", "hero_dealt"]),
    (r"player_revived$|selfrevived$|action_selfrevive$", "revived", ["player_revived", "round_start"]),
    (r"mystery_box_pickup_raygun$|mystery_box_pickup_ww$", "wonder_weapon", ["pap_first", "box_bought"]),
    (r"mystery_box_reveal_negative$", "box_bad", ["box_move", "low_ammo", "player_down"]),
    (r"mystery_box", "box", ["box_bought", "pap_first"]),
    (r"pap_weapon_react$", "pack_a_punch", ["pap_first", "box_bought"]),
    (r"_perk_.*_use$", "perk_drink", ["perk_bought", "power_on"]),
    (r"zm_round_\d+_react$", "round_milestone", ["round_start", "last_zombie"]),
    (r"gobblegum_consume$", "gobblegum", ["perk_bought", "power_on"]),
    (r"exfil_call_in$", "exfil", ["game_over", "quest_complete", "round_start"]),
    (r"zombies_surrounding_me$|see_teammate_surrounded$", "surrounded", ["low_health", "player_down"]),
    (r"flavor_player_negative$|flavor_player_closecall$", "flavor_negative", ["low_health", "player_down"]),
    (r"flavor_player_", "flavor_positive", ["hero_dealt", "multi_kill", "round_start"]),
    (r"lowammo$|last_mag|reloading$", "no_ammo", ["low_ammo", "reload"]),
    (r"_super_action_|fieldupgrade_action", "field_upgrade", ["hero_dealt", "power_on"]),
    (r"equipment_", "equipment", ["hero_dealt", "round_start"]),
    (r"killstreak_", "killstreak", ["hero_dealt", "power_on"]),
    (r"ping", "ping", ["round_start", "hero_dealt"]),
]


def cont(h, s):
    for b in s.lower().encode():
        h = ((h ^ b) * P) & U64
    return h


def fnv(s):
    return cont(0xCBF29CE484222325, s)


def group_of(name):
    import re
    for rx, g, w in EVENT_RULES:
        if re.search(rx, name):
            return g, w
    return "other", ["hero_dealt", "round_start"]


def main():
    need = [SNDLINKS, os.path.join(WORK, "soundevents.csv"), os.path.join(WORK, "acts_names.txt")]
    for p in need:
        if not os.path.exists(p):
            sys.exit("missing input " + p + " (see the docstring for how it was made)")
    # 1. aliases present in loaded sound banks: hash -> {zone: variant file count}
    alias = collections.defaultdict(dict)
    for f in glob.glob(os.path.join(SNDLINKS, "*.tsv")):
        z = os.path.basename(f)[:-4]
        for line in open(f):
            a = int(line.split("\t", 1)[0], 16) & MASK
            alias[a][z] = alias[a].get(z, 0) + 1
    # 2. soundevent -> key(s), fallback
    se = collections.defaultdict(lambda: {"keys": set(), "fallback": set(), "zones": set()})
    for line in open(os.path.join(WORK, "soundevents.csv"), encoding="utf-8"):
        z, _, sid, what, val = line.rstrip("\n").split(",", 4)
        d = se[sid.zfill(16)]
        d["zones"].add(z)
        if what == "hash" and not val.startswith("0000"):
            d["keys"].add(int(val, 16))
        elif what == "ptr" and ":" in val:
            d["fallback"].add(val.split(":", 1)[1].zfill(16))
    # 3. names (acts hash index) for event + conversation hashes
    names = {}
    for line in open(os.path.join(WORK, "acts_names.txt"), encoding="utf-8"):
        h, _, n = line.rstrip("\n").partition(",")
        names[int(h, 16) & MASK] = n
    nm = lambda h: names.get(int(h, 16) & MASK, "") if h else ""
    # 4. ZM battlechatter list events
    events = {}
    for b in ZM_LISTS:
        j = json.load(open(os.path.join(WORK, b + ".json"), encoding="utf-8"))
        for fld in j["fields"]:
            kind = "battlechatter" if fld["key_hash"].endswith("ad8dd502d7db365") else "ping"
            for ent in fld["value"] if isinstance(fld["value"], list) else []:
                d = {x["key_hash"][-15:]: x.get("value") for x in ent if isinstance(x, dict)}
                ev, conv = d.get("55ff29a262a17dc"), d.get("b12dd51bd633a86")
                if not conv:
                    continue
                cid = conv.zfill(16)
                e = events.setdefault(cid, {"conversation_id": cid, "conversation": nm(conv), "event_hash": ev,
                                            "event": nm(ev) or ev, "kind": kind, "lists": []})
                if b not in e["lists"]:
                    e["lists"].append(b)
    # 5. speaker codes: every 4-char suffix that turns a key into a bank alias (brute force over [a-z0-9]{1,4},
    #    real_work\speaker_suffix_brute.json, made with real_work\sufbrute.js); checked again here per key
    codes = [c for c, _ in json.load(open(os.path.join(WORK, "speaker_suffix_brute.json")))]
    ops = collections.defaultdict(lambda: {"events": {}})
    ev_out, missing = [], []
    for cid, e in sorted(events.items(), key=lambda kv: kv[1]["conversation"] or kv[0]):
        s = se.get(cid)
        if not s or not s["keys"]:
            continue
        grp, wants = group_of(e["conversation"] or e["event"])
        per, key = {}, None
        # a soundevent can list 2 hashes (its key + a fallback event id): keep the one that reaches bank aliases
        for k in sorted(s["keys"]):
            got = {}
            for op in codes:
                full = cont(k, op)
                h = full & MASK
                zs = alias.get(h)
                if not zs:
                    continue
                zm_zs = {z: n for z, n in zs.items() if z.startswith(ZM_ZONES_PREFIX)}
                if not zm_zs:
                    continue
                got[op] = {"alias_hash": "%016x" % h, "fnv64_full": "%016x" % full,
                           "kronos_file": "hash_%016x.ogg" % h, "zones": sorted(zm_zs),
                           "variants": max(zm_zs.values())}
            if len(got) > len(per):
                per, key = got, k
        if not per:
            missing.append({"event": e["event"], "conversation": e["conversation"], "conversation_id": cid,
                            "keys": ["%016x" % k for k in sorted(s["keys"])]})
            continue
        row = {"event": e["event"], "conversation": e["conversation"], "conversation_id": cid, "kind": e["kind"],
               "group": grp, "bo3_wants": wants, "key_fnv_prefix": "%016x" % key,
               "fallback_soundevent": sorted(s["fallback"]), "fallback_name": [nm(x) for x in sorted(s["fallback"])],
               "operators": per}
        ev_out.append(row)
        for op, v in per.items():
            ops[op]["events"][e["conversation"] or cid] = dict(v, group=grp, event=e["event"])
    op_rows = []
    for op, o in ops.items():
        zm_only = sum(1 for v in o["events"].values() if any(z.startswith(("eng_ingame_zm", "eng_zm_")) for z in v["zones"]))
        op_rows.append({"op": op, "name": SELECTABLE.get(op, ""), "selectable_in_install": op in SELECTABLE,
                        "slots": len(o["events"]), "zm_zone_slots": zm_only,
                        "variants_total": sum(v["variants"] for v in o["events"].values()), "events": o["events"]})
    op_rows.sort(key=lambda r: (not r["selectable_in_install"], -r["zm_zone_slots"], r["op"]))
    out = {
        "note": "REAL BO7 Zombies operator VO aliases, read from the game files (Steam COD HQ cod25) on 11-29. "
                "alias hash = FNV-1a64(prefix + op) where FNV(prefix) is the KEY stored in the battlechatter "
                "conversation/soundevent asset; every alias listed exists in a sound bank a ZM match loads. "
                "Names of the prefixes are not cracked, so Kronos files are hash_<alias_hash>.ogg.",
        "confidence": "verified: alias hash present in the zone's sound bank (GrayWolf sndlinks) AND reached from a "
                      "ZM battlechatter event's soundevent key + the operator code. Not yet heard in game.",
        "kronos_file_rule": "hash_<alias_hash>.ogg, alias_hash = the bank's 63-bit value (bit 63 clear). fnv64_full "
                            "is the unmasked value Kronos would print for the (unknown) name; only use it if a test "
                            "shows hash_<alias_hash> does not swap.",
        "proof": {"prefix_check": "fnv('dx_op_bttl_promotionreact_') = %016x is a soundevent key; + 'carv' etc = the "
                                  "dx_op_bttl_promotionreact_<op> aliases in the acts index" % fnv("dx_op_bttl_promotionreact_"),
                  "script": "srv_ingame_zm: scripts/mp/zm/systems/zm_vo.gsc -> battlechatter_mp.gsc "
                            "function_694f04feb7ef7c08 / playsoundevent",
                  "lists": ZM_LISTS},
        "zones_used": list(ZM_ZONES_PREFIX),
        "selectable_operators": SELECTABLE,
        "events": ev_out,
        "events_without_bank_lines": [m for m in missing if m["conversation"].startswith(("zm_", "bc_general", "bc_zm", "bc_status"))],
        "operators": op_rows,
    }
    with open(OUT_JSON, "w", encoding="utf-8") as f:
        json.dump(out, f, indent=1)
    # markdown
    md = ["# BO7 Zombies operator VO - REAL aliases", "", out["note"], "", "Confidence: " + out["confidence"], "",
          "Kronos: " + out["kronos_file_rule"], "", "Proof: " + out["proof"]["prefix_check"] + ". Script path: " +
          out["proof"]["script"] + ".", "",
          "## Operators (%d codes with ZM lines)" % len(op_rows), "",
          "| op | name | selectable here | slots | in ZM zones | variant files |", "|---|---|---|---|---|---|"]
    for r in op_rows:
        md.append("| %s | %s | %s | %d | %d | %d |" % (r["op"], r["name"], "yes" if r["selectable_in_install"] else "",
                                                       r["slots"], r["zm_zone_slots"], r["variants_total"]))
    md += ["", "## Events (%d)" % len(ev_out), "",
           "| group | conversation (event) | ops with a line | example (carv) | zone |", "|---|---|---|---|---|"]
    for e in sorted(ev_out, key=lambda e: (e["group"], e["conversation"])):
        ex = e["operators"].get("carv") or next(iter(e["operators"].values()))
        md.append("| %s | %s%s | %d | %s | %s |" % (e["group"], e["conversation"],
                  "" if e["event"] == e["conversation"] else " (%s)" % e["event"], len(e["operators"]),
                  ex["kronos_file"], ",".join(ex["zones"])))
    md += ["", "## ZM events with NO operator line in any loaded bank (%d)" % len(out["events_without_bank_lines"]), "",
           "These play nothing per operator (or only their fallback event): " +
           ", ".join(m["conversation"] or m["event"] for m in out["events_without_bank_lines"])]
    open(OUT_JSON[:-5] + ".md", "w", encoding="utf-8").write("\n".join(md) + "\n")
    print("%d ZM events, %d operator codes, %d selectable -> %s" % (len(ev_out), len(op_rows),
          sum(1 for r in op_rows if r["selectable_in_install"]), OUT_JSON))
    for r in op_rows[:16]:
        print("  %-5s %-8s slots %3d (zm zones %3d)" % (r["op"], r["name"], r["slots"], r["zm_zone_slots"]))


if __name__ == "__main__":
    main()
