"""bo3_voices_to_bo7.py - BO3 Outbreak character voice lines -> BO7 Kronos audio replacements.

Kronos (cod25\\XINPUT9_1_0.dll) loads Ogg Opus files from cod25\\kronos\\Assets\\Audio and
replaces an EXISTING BO7 sound (matched by file name -> 64-bit sound hash) when its bank loads.
It can't add new aliases, so every voice line has to take over a "slot": an existing BO7 ZM sound
that we can do without. SLOTS below come from the forge_tool sound table
(mods\\forge_tool\\lua\\zm_builder_post.lua, ZM list: {sound, script that plays it, map}).

The output goes to a STAGING folder only (default <voices_work>\\..\\Audio):
  by_alias\\<alias>.ogg      naming variant 1 (plain alias name)
  by_hash\\hash_<hex>.ogg    naming variant 2 (FNV-1a 64 masked to 63 bits = acts.exe h64)
  voice_slots.json           slot -> alias, hash, character, event, line text, source wav
Kronos files must be Ogg Opus with packets of 20 ms or less and at most 2 channels.

Usage:
  python bo3_voices_to_bo7.py                         # default heroes/events, all slots
  python bo3_voices_to_bo7.py --chars luke,vader --events kill,player_down --limit 10
  python bo3_voices_to_bo7.py --dry-run               # mapping JSON only, no ffmpeg
  python bo3_voices_to_bo7.py --list-slots
  python bo3_voices_to_bo7.py --hash evt_boat_race_checkpoint
"""
import argparse
import json
import os
import shutil
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))) if os.path.dirname(os.path.abspath(__file__)) not in sys.path else None
import bw_paths  # noqa: E402  PORTABLE TOOLS 11-30: folders come from the shared config
REPO = bw_paths.bo3_project()
VOICES_JSON = os.path.join(REPO, "sheets", "voices.json")
WAV_DIR = os.path.join(REPO, "sound_assets", "zm_outbreak")
OUT_DIR = os.path.join(os.path.dirname(bw_paths.voices_work()), "Audio")

DEFAULT_CHARS = ["luke", "han", "yoda", "obiwan", "anakin", "vader", "mace", "leia", "maul", "dooku", "radio"]
DEFAULT_EVENTS = ["kill", "player_down", "player_revived", "round_start", "perk_bought"]

# (alias, map it is loaded on ('all' = shared ZM script), what normally plays it)
# 'all' slots first: they're in shared ZM scripts, so they should be loaded on every ZM map.
SLOTS = [
    ("evt_boat_race_checkpoint", "all", "tedd_tasks: boat race task checkpoint"),
    ("uin_cer_zm_tasks_loot_upgrade_2", "all", "tedd_tasks: loot upgrade reward tier 2"),
    ("uin_cer_zm_tasks_loot_upgrade_3", "all", "tedd_tasks: loot upgrade reward tier 3"),
    ("uin_cer_zm_squadvote_accept", "all", "vote_system_shared: squad vote accept"),
    ("uin_cer_zm_squadvote_decline", "all", "vote_system_shared: squad vote decline"),
    ("uin_cer_zm_squadvote_fail", "all", "vote_system_shared: squad vote failed"),
    ("ui_mp_suitcasebomb_timer", "all", "gamelogic: MP bomb timer tick (unused in ZM)"),
    ("ui_mp_suitcasebomb_timer_urgent", "all", "gamelogic: MP bomb timer urgent tick (unused in ZM)"),
    ("br_gas_mask_crack_plr", "all", "common_item_gasmask: gas mask cracks"),
    ("br_gas_mask_depleted_plr", "all", "common_item_gasmask: gas mask depleted"),
    ("br_gas_mask_off_plr", "all", "common_item_gasmask: gas mask off"),
    ("br_gas_mask_on_plr", "all", "common_item_gasmask: gas mask on"),
    ("br_legendary_2_loot_pickup_warzone_build", "all", "common_item: warzone legendary pickup"),
    ("eqp_fug_mary_paris_mrpeeks_attack", "all", "field_upgrades_mary_paris: Mr Peeks attack"),
    ("eqp_fug_mary_paris_mrpeeks_dash", "all", "field_upgrades_mary_paris: Mr Peeks dash"),
    ("eqp_fug_mus_mary_paris_dance_mix_17s", "all", "field_upgrades_mary_paris: dance music 17s"),
    ("eqp_fug_wf_fireball_shoot", "all", "field_upgrades_wiley_fox: fireball shot"),
    ("eqp_fug_aethershroud_deactivate", "all", "field_upgrades_dark_flare: aether shroud ends"),
    ("deadsilence_end", "all", "field_upgrades_dark_flare: dead silence ends"),
    ("evt_ee_unlock_relic_stinger", "all", "zm_rb_r_mod: relic unlocked stinger"),
    ("evt_m_mod_augment_bell", "all", "m_mod_augments: perk augment bell"),
    ("evt_perk_aug_dp_deathstare_proc", "all", "deathperception_augments: death stare proc"),
    ("evt_ammomod_brainrot_ai_explode", "all", "brainrot_augments: brain rot zombie pops"),
    ("prj_ammomod_fireworks_fire", "all", "fw_ammomod: fireworks ammo mod fire"),
    ("prj_ammomod_shadowvortex_biggame_land", "all", "shadow_rift: big game land"),
    ("dx_ob_joav_oban_oann_abox", "all", "magicbox: announcer dialogue line (dx_)"),
    # map-only slots (only replace something when that map is loaded)
    ("evt_dance_battle_countdown", "zm_sat_scarab", "ee_dance_off countdown"),
    ("evt_portal_open", "zm_sat_scarab", "ee_grp_challenge portal"),
    ("evt_scarab_anvil_spawn", "zm_sat_scarab", "ee_anvil spawn"),
    ("mus_scarab_phonography_sams_dream", "zm_sat_scarab", "ee_song music"),
    ("dx_zm_fesd_estg_zpas_ffesdaxrr", "zm_sat_firefly", "arcxd racing quest dialogue"),
    ("dx_zm_ffet_esdt_dtwn_ffesdtsgn", "zm_sat_firefly", "two sister ee dialogue"),
    ("dx_zm_ffet_esdt_ltwn_ffesdtsgn", "zm_sat_firefly", "two sister ee dialogue"),
    ("evt_arcxd_race_countdown", "zm_sat_firefly", "arcxd race countdown"),
    ("evt_arcxd_race_player_finish", "zm_sat_firefly", "arcxd race finish"),
    ("evt_ee_ts_tv_stare_riser", "zm_sat_firefly", "two sister ee riser"),
    ("uin_t10_training_course_objective_success", "zm_sat_firefly", "training course"),
    ("uin_t10_training_course_tutorial_start", "zm_sat_firefly", "training course"),
    ("evt_item_placed_generic", "zm_sat_ruby", "ee_phonos item placed"),
    ("evt_mq_alien_artifact_calling", "zm_sat_ruby", "main quest"),
    ("evt_mq_brain_pickup", "zm_sat_ruby", "main quest"),
    ("mus_ruby_rocket", "zm_sat_ruby", "ee_rocket music"),
    ("ui_ruby_ee_grandfather_timer_countdown", "zm_sat_ruby", "ee_clocks"),
    ("evt_jumpscare_angel_right", "zm_sat_mantis", "ee_jumpscare"),
    ("evt_mantis_piano_a_high", "zm_sat_mantis", "main quest piano"),
    ("evt_bloodstone_bookshelf_interact", "zm_sat_hornet", "intel bookshelf"),
    ("evt_capture_win_stinger", "zm_sat_hornet", "assault rounds"),
    ("evt_caputre_lost_stinger", "zm_sat_hornet", "assault rounds (BO7 typo is real)"),
    ("mus_mq_evidence_room", "zm_sat_hornet", "main quest music"),
    ("evt_ee_barrel_lid_open", "zm_sat_locust", "ee_richtofen"),
    ("evt_ee_jump_scare_cursed_scream", "zm_sat_locust", "ee_richtofen"),
    ("mus_constellation_stinger", "zm_sat_locust", "quest_ww"),
]


def h64(name):
    """FNV-1a 64 of the lower-case name, top bit cleared. Matches 'acts.exe h64'
    (abc=671fa2190541574b, evt_boat_race_checkpoint=7d3d5347df7f1dd2)."""
    h = 0xCBF29CE484222325
    for b in name.lower().encode("utf-8"):
        h = ((h ^ b) * 0x100000001B3) & 0xFFFFFFFFFFFFFFFF
    return h & 0x7FFFFFFFFFFFFFFF


def pick_lines(voices, chars, events, per):
    """[(char, event, entry)] in round-robin order: every char/event gets one line before seconds."""
    by_key = {}
    for v in voices:
        if v.get("kind") != "line" or not v.get("file"):
            continue
        if v.get("speaker") in chars and v.get("event") in events:
            by_key.setdefault((v["speaker"], v["event"]), []).append(v)
    out = []
    for n in range(per):
        for ev in events:
            for ch in chars:
                lst = by_key.get((ch, ev), [])
                if n < len(lst):
                    out.append((ch, ev, lst[n]))
    return out


def find_wav(name):
    """voices.json 'file', else vox_<file> (BF2 quotes were copied as vox_bf2_*), else the raw quote."""
    for c in (name, "vox_" + name):
        p = os.path.join(WAV_DIR, c)
        if os.path.isfile(p):
            return p
    raw = os.path.join(REPO, "sound_assets", "zm_mustafar_quotes", name.replace("bf2_", "").upper())
    return raw if os.path.isfile(raw) else None


def convert(ffmpeg, src, dst):
    cmd = [ffmpeg, "-hide_banner", "-loglevel", "error", "-y", "-i", src, "-c:a", "libopus",
           "-frame_duration", "20", "-ac", "1", "-ar", "48000", "-b:a", "48k", "-map_metadata", "-1", dst]
    r = subprocess.run(cmd, capture_output=True, text=True)
    return r.returncode == 0, r.stderr.strip()


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--chars", default=",".join(DEFAULT_CHARS))
    ap.add_argument("--events", default=",".join(DEFAULT_EVENTS))
    ap.add_argument("--per", type=int, default=3, help="max lines per character+event")
    ap.add_argument("--limit", type=int, default=len(SLOTS), help="max slots to fill")
    ap.add_argument("--maps", default="", help="only slots for these maps (comma list, 'all' = shared)")
    ap.add_argument("--out", default=OUT_DIR)
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--list-slots", action="store_true")
    ap.add_argument("--hash", metavar="NAME")
    a = ap.parse_args()

    if a.hash:
        print("%s=%016x" % (a.hash, h64(a.hash)))
        return 0
    slots = [s for s in SLOTS if not a.maps or s[1] in a.maps.split(",")][: a.limit]
    if a.list_slots:
        for al, mp, why in slots:
            print("%-45s hash_%016x  %-15s %s" % (al, h64(al), mp, why))
        return 0

    voices = json.load(open(VOICES_JSON, encoding="utf-8"))
    lines = pick_lines(voices, a.chars.split(","), a.events.split(","), a.per)
    ffmpeg = shutil.which("ffmpeg")
    if not a.dry_run and not ffmpeg:
        sys.exit("ffmpeg not found on PATH")
    da, dh = os.path.join(a.out, "by_alias"), os.path.join(a.out, "by_hash")
    if not a.dry_run:
        os.makedirs(da, exist_ok=True)
        os.makedirs(dh, exist_ok=True)

    mapping, li = [], 0
    for alias, mp, why in slots:
        while li < len(lines):
            ch, ev, v = lines[li]
            li += 1
            src = find_wav(v["file"])
            if src:
                break
            print("missing wav, skipped:", v["file"])
        else:
            break
        hx = "%016x" % h64(alias)
        row = {"slot": alias, "hash": hx, "slot_map": mp, "slot_normally": why, "character": ch,
               "event": ev, "text": v.get("text", ""), "voice_id": v.get("id"), "bo3_alias": v.get("alias"),
               "wav": src, "alias_file": "by_alias/%s.ogg" % alias, "hash_file": "by_hash/hash_%s.ogg" % hx}
        if not a.dry_run:
            ok, err = convert(ffmpeg, src, os.path.join(da, alias + ".ogg"))
            if not ok:
                print("ffmpeg failed:", src, err)
                continue
            shutil.copyfile(os.path.join(da, alias + ".ogg"), os.path.join(dh, "hash_%s.ogg" % hx))
        mapping.append(row)
        print("%-42s <- %-10s %-15s %s" % (alias, ch, ev, row["text"][:60]))

    os.makedirs(a.out, exist_ok=True)
    with open(os.path.join(a.out, "voice_slots.json"), "w", encoding="utf-8") as f:
        json.dump({"note": "slot = existing BO7 sound replaced by Kronos; play it from GSC "
                           "(playsoundtoplayer/playlocalsound) or Lua Engine.PlaySound to hear the line",
                   "slots": mapping}, f, indent=1, ensure_ascii=False)
    print("%d slots filled, %d lines available -> %s" % (len(mapping), len(lines), a.out))
    return 0


if __name__ == "__main__":
    sys.exit(main())
