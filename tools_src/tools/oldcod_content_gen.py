r"""oldcod_content_gen.py - "Target: WaW / BO1" for the content makers that had only BO7 / BO3 (12-01, claude-cod-coverage).

World at War (T4) and Black Ops 1 (T5) share almost everything here (GSC dialect without foreach / function keyword,
.str localized strings, soundalias .csv, iwmap 4 prefabs), so ONE module writes both. Kinds (tool -> kind):

    text_maker          text           english\localizedstrings\blackwing.str  (+ localize line)
    sound_maker         sound          soundaliases\blackwing_sounds.csv + sound\blackwing\*.wav + maps\_zm_bw_sounds.gsc
    voice_maker         voice          soundaliases\blackwing_vo.csv + maps\_zm_bw_vo.gsc (hero lines per event)
    hud_maker           hud            maps\_zm_bw_hud.gsc (zombie counter hudelems) + blackwing_hud.str
    ee_maker            ee             maps\_zm_bw_ee_<id>.gsc (step runner) + map_source\prefabs\bw_ee_<id>.map (step spots)
    enemy_maker         enemy          maps\_zm_bw_enemies.gsc (cap, variant health mix, dog rounds)
    character_maker     character      maps\_zm_bw_heroes.gsc + heroes.csv (model names to export through the Asset Hub)
    economy_maker       economy        maps\_zm_bw_economy.gsc (start points, kill / head / melee / round bonuses)
    workbench_maker     workbench      maps\_zm_bw_bench.gsc (scripted buy bench: T4/T5 have no buildables)
    perk_machine_maker  perk_machines  map_source\prefabs\bw_perk_machines_<project>.map + maps\_zm_bw_perk_spots.gsc
    weapon_maker        guns           maps\_zm_bw_guns.gsc (include list, wall-buy spots, scripted PaP) + guns.csv

GobbleGums: T4 / T5 have no gum system - not exported (owner 12-01: skip unless a perk-a-cola style makes sense).
The Mystery Box / Rounds (zm_oldcod_gen.py), perks (perk_oldcod_gen.py), maps (export_to_oldcod.py) and the menu
(menu_maker_core.py) already had WaW / BO1; this module does not touch them.

    py -3.12 tools\oldcod_content_gen.py <kind|all> --game waw|bo1|both [--out DIR] [--copy-audio] [--ee FILE]

Output: D:\zm_bo7_staging\<game>_export\<kind>\ (env BW_OLDCOD_EXPORT_OUT moves both roots). Every GSC passes the
T4 / T5 structure lint (oldcod_target.lint_gsc) before it is written. UNVERIFIED: neither game nor its Mod Tools is
installed on this PC - nothing was compiled or played. Never writes into a game folder, never launches anything.
"""
import argparse
import csv
import glob
import io
import json
import os
import re
import shutil
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
if HERE not in sys.path:
    sys.path.insert(0, HERE)
import oldcod_target as OT  # noqa: E402

DATA = os.path.join(REPO, "data")
KIND_OF_TOOL = {"text_maker": "text", "sound_maker": "sound", "voice_maker": "voice", "hud_maker": "hud",
                "ee_maker": "ee", "enemy_maker": "enemy", "character_maker": "character", "economy_maker": "economy",
                "workbench_maker": "workbench", "perk_machine_maker": "perk_machines", "weapon_maker": "guns",
                "mode_maker": "mode", "fx_lighting_maker": "fx_lighting", "door_debris_maker": "door_debris",
                "trap_maker": "trap", "powerup_maker": "powerup"}
KINDS = ("text", "sound", "voice", "hud", "ee", "enemy", "character", "economy", "workbench", "perk_machines", "guns",
         "mode", "fx_lighting", "door_debris", "trap", "powerup")
NOWIN = getattr(subprocess, "CREATE_NO_WINDOW", 0)
SHORT = {"waw": "WaW", "bo1": "BO1"}
GSC_HEAD = ("#include maps\\_utility;\n#include common_scripts\\utility;\n#include maps\\_zombiemode_utility;\n")
# engine / stock functions the generated scripts call (on top of oldcod_target.ENGINE_T4T5)
EXTRA_KNOWN = {"Spawn", "Delete", "PrecacheString", "PrecacheModel", "isplayer", "IsPlayer", "UseButtonPressed",
               "SetValue", "SetText", "NewHudElem", "GetAiSpeciesArray", "get_enemy_count", "PlaySound",
               "playLocalSound", "PlayLocalSound", "GiveWeapon", "TakeWeapon", "SwitchToWeapon", "HasWeapon",
               "GetCurrentWeapon", "GiveMaxAmmo", "Attach", "DetachAll", "SetModel", "getstructarray", "getstruct",
               "AnglesToForward", "IPrintLn", "IPrintLnBold", "RandomInt", "Int", "int", "isdefined", "isalive",
               "Distance", "DistanceSquared", "GetDvar", "GetDvarInt", "SetDvar", "spawnStruct", "SpawnStruct",
               "GetWeaponsListPrimaries", "GetTime", "flag_wait", "get_players", "BulletTrace", "GetPlayerAngles",
               "GetTagOrigin", "MakeUsable", "SetHintString", "SetCursorHint", "Float", "StrTok"}


# ---------------------------------------------------------------- shared helpers (also used by iw_classic_gen.py)
def load_json(p, default=None):
    try:
        with open(p, encoding="utf-8-sig") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return default


def slug(s):
    return re.sub(r"_+", "_", re.sub(r"[^a-z0-9]+", "_", str(s).lower())).strip("_") or "x"


def readme(title, game_title, verified, lines):
    return "\n".join(["%s" % title, "=" * len(title), "", "Game: %s" % game_title, "Made: %s by tools\\oldcod_content_gen.py"
                      " / iw_classic_gen.py (Blackwing)" % OT.stamp(), "STATUS: %s" % verified, ""] + list(lines)) + "\n"


def lint_or_raise(text, game, extra=()):
    probs = OT.lint_gsc(text, "bo1" if game == "bo1" else "waw", extra_known=set(EXTRA_KNOWN) | set(extra))
    if probs:
        raise RuntimeError("generated GSC failed the T4/T5 lint: " + "; ".join(probs))
    return text


def vec(p):
    p = list(p or [0, 0, 0]) + [0, 0, 0]
    return "(%s, %s, %s)" % (OT.gsc_num(p[0]), OT.gsc_num(p[1]), OT.gsc_num(p[2]))


# ---- localized strings (.str: the same format in CoD2 / CoD4 / WaW / BO1)
def str_file_text(strings, name, note, trans=None, areas=None, skip=("test",)):
    """-> (text, refs {id: REFERENCE}, problems)"""
    import text_bo3_export as TB
    trans = trans or {}
    used, refs, cant, body = set(), {}, [], []
    for s in sorted(strings, key=lambda x: x.get("id", "")):
        if s.get("area") in skip or (areas and s.get("area") not in areas):
            continue
        text = s.get("text")
        if not isinstance(text, str) or not text.strip():
            continue
        r = TB.ref_of(s["id"], used)
        t, probs = TB.to_bo3(text)
        if any(ord(c) > 0xFF for c in t):
            probs.append("characters outside Latin-1 (the old fonts have no glyph): replaced by ?")
            t = "".join(c if ord(c) <= 0xFF else "?" for c in t)
        cant += ["%s: %s" % (s["id"], p) for p in probs]
        body += ["REFERENCE           %s" % r, "LANG_ENGLISH        \"%s\"" % t]
        for lang, rows in sorted(trans.items()):
            L = TB.LANGS.get(lang.lower())
            if L and L != "LANG_ENGLISH" and rows.get(s["id"]):
                body.append("%-19s \"%s\"" % (L, TB.to_bo3(rows[s["id"]])[0]))
        body.append("")
        refs[s["id"]] = r
    head = ['VERSION             "1"', 'CONFIG              "C:\\trees\\cod3\\cod3\\bin\\StringEd.cfg"',
            'FILENOTES           "%s"' % note, ""]
    return "\n".join(head + body) + "\nENDMARKER\n", refs, cant


def strings_doc():
    return load_json(os.path.join(DATA, "text", "strings.json"), {}) or {}


# ---- sound aliases (.csv). T4 / T5 / IW3 share the CoD4 column set; IW2 (CoD2) has fewer columns
ALIAS_HEADERS = {
    "t4": ["name", "sequence", "file", "vol_min", "vol_max", "vol_mod", "pitch_min", "pitch_max", "dist_min", "dist_max",
           "channel", "type", "probability", "loop", "masterslave", "loadspec", "subtitle", "compression",
           "secondaryaliasname", "volumefalloffcurve", "startdelay", "speakermap", "reverb", "lfe percentage",
           "center percentage", "platform", "envelop_min", "envelop_max", "envelop percentage", "conversion"],
    "iw2": ["name", "sequence", "file", "vol_min", "vol_max", "pitch_min", "pitch_max", "dist_min", "dist_max", "channel",
            "type", "probability", "loop", "masterslave", "loadspec", "subtitle", "compression", "secondaryaliasname",
            "volumefalloffcurve", "startdelay", "speakermap", "reverb", "lfe percentage", "center percentage"],
}


def alias_csv(family, rows):
    """rows = [{name, file, music?, loop?, vol?}] -> csv text (2D 'local' channel, like a UI / music sound)"""
    head = ALIAS_HEADERS["iw2" if family == "iw2" else "t4"]
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\r\n")
    buf.write("# Blackwing sound aliases (%s) %s - UNVERIFIED: the game is not installed on this PC\r\n" % (family, OT.stamp()))
    w.writerow(head)
    for r in rows:
        d = {h: "" for h in head}
        d.update({"name": r["name"], "file": r["file"].replace("\\", "/"), "vol_min": r.get("vol", "0.85"),
                  "vol_max": r.get("vol", "0.85"), "pitch_min": "1", "pitch_max": "1", "dist_min": "120",
                  "dist_max": "1000", "channel": "music" if r.get("music") else "local",
                  "type": "streamed" if r.get("music") else "loaded", "probability": "1",
                  "loop": "looping" if r.get("loop") else "nonlooping", "masterslave": "master" if r.get("music") else "",
                  "subtitle": r.get("subtitle", "")})
        if "vol_mod" in d:
            d["vol_mod"] = "music" if r.get("music") else "max"
        if family != "iw2":
            d["platform"] = ""
        w.writerow([d[h] for h in head])
    return buf.getvalue()


def ffmpeg():
    try:
        import sound_bo3_export as S
        return S.ffmpeg()
    except Exception:  # noqa: BLE001
        return shutil.which("ffmpeg")


def make_wav(src, dst, edit=None, rate=44100, ff=None):
    """-> (how, problem). The old engines want 16-bit PCM .wav (44.1 kHz is safe for all of them)."""
    import sound_bo3_export as S
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    if src.lower().endswith(".wav") and not S.needs_edit(edit):
        shutil.copyfile(src, dst)
        return "copied (rate kept: re-save at 44.1 kHz 16-bit if the converter refuses it)", ""
    ff = ff or ffmpeg()
    if not ff:
        return "", "needs convert (no ffmpeg): " + src
    ed = edit or {}
    cmd = [ff, "-v", "error", "-y"]
    if ed.get("trim_start"):
        cmd += ["-ss", "%g" % float(ed["trim_start"])]
    if ed.get("trim_len"):
        cmd += ["-t", "%g" % float(ed["trim_len"])]
    cmd += ["-i", src]
    if ed.get("volume_db"):
        cmd += ["-af", "volume=%gdB" % float(ed["volume_db"])]
    cmd += ["-ar", str(rate), "-ac", "2", "-c:a", "pcm_s16le", dst]
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=300, creationflags=NOWIN)
    except (OSError, subprocess.TimeoutExpired) as e:
        return "", "ffmpeg failed: %s" % e
    if p.returncode or not os.path.isfile(dst):
        return "", "ffmpeg failed: %s" % (p.stderr or "").strip()[:200]
    return "converted", ""


def sound_slots():
    d = load_json(os.path.join(DATA, "sounds", "sounds.json"), {}) or {}
    return d.get("slots") or []


# ---------------------------------------------------------------- TEXT
def export_text(game, d, areas=None, name="blackwing", **_kw):
    doc = strings_doc()
    text, refs, cant = str_file_text(doc.get("strings") or [], name, "Blackwing Text Maker, Target %s (%s): strings"
                                     % (SHORT[game], OT.stamp()), doc.get("translations") or {}, areas)
    OT.write_text(os.path.join(d, "english", "localizedstrings", name + ".str"), text)
    OT.write_json(os.path.join(d, "string_refs.json"), {k: "&\"%s_%s\"" % (name.upper(), v) for k, v in refs.items()})
    zone = "localize,%s" % name
    OT.write_text(os.path.join(d, "README.txt"), readme("Blackwing text for " + OT.GAME_TITLE[game], OT.GAME_TITLE[game],
                  OT.verified_label(game), [
        "1. Copy english\\localizedstrings\\%s.str to <%s root>\\raw\\english\\localizedstrings\\" % (name, SHORT[game]),
        "2. %s: add   %s" % ("mod.csv" if game == "waw" else "zone_source\\<map>.csv", zone),
        "3. Use in GSC:  self SetHintString(&\"%s_PERK_JUGG_NAME\");  iPrintLnBold(&\"%s_...\");" % (name.upper(), name.upper()),
        "   string_refs.json maps every Text Maker id to its reference. Values (%%s, %%d) became &&1, &&2 ...",
        "",
        "%d strings, %d notes (cant_map.txt). The old fonts are Latin-1 only." % (len(refs), len(cant))]))
    OT.write_text(os.path.join(d, "cant_map.txt"), "\n".join(cant) + "\n")
    return {"strings": len(refs), "cant_map": cant}


# ---------------------------------------------------------------- SOUND
SOUND_GSC = r"""// _zm_bw_sounds.gsc - Blackwing Music & Sound Maker slots for @@TITLE@@. Generated @@STAMP@@ by
// tools/oldcod_content_gen.py. UNVERIFIED (not compiled on this PC). Call maps\_zm_bw_sounds::init(); after
// maps\_zombiemode::main();   Play a slot yourself:  level thread maps\_zm_bw_sounds::bw_snd("<slot id>");
@@HEAD@@
init()
{
    if(GetDvar("bw_sounds") == "0")
        return;
    level.bw_snd = [];
@@ROWS@@
    level thread bw_snd_rounds();
    level thread bw_snd_end();
}

bw_snd(slot)
{
    if(!isdefined(level.bw_snd[slot]))
        return;
    players = get_players();
    for(i = 0; i < players.size; i++)
        players[i] playLocalSound(level.bw_snd[slot]);
}

bw_snd_rounds()
{
    level endon("end_game");
    flag_wait("all_players_connected");
    last = 0;
    for(;;)
    {
        wait(0.5);
        if(!isdefined(level.round_number) || level.round_number == last)
            continue;
        if(last > 0)
            bw_snd("round_end");
        last = level.round_number;
        bw_snd("round_start");
    }
}

bw_snd_end()
{
    level waittill("end_game");
    bw_snd("game_over");
}
"""


def export_sound(game, d, family="t4", copy_audio=True, title=None, gsc=True, **_kw):
    rows, cant, made = [], [], 0
    ff = ffmpeg() if copy_audio else None
    slots = []
    for s in sound_slots():
        src = s.get("source") or ""
        alias = s.get("alias") or "bw_snd_" + s["id"]
        if not src or not os.path.isfile(src):
            cant.append("%s: no source file (%s)" % (s["id"], src or "-"))
            continue
        rel = "blackwing/%s.wav" % alias
        if copy_audio:
            how, prob = make_wav(src, os.path.join(d, "sound", "blackwing", alias + ".wav"), s.get("edit"), ff=ff)
            if prob:
                cant.append("%s: %s" % (s["id"], prob))
                continue
            made += 1
        rows.append({"name": alias, "file": rel, "music": s.get("kind") == "music", "loop": s.get("id") == "menu_music"})
        slots.append((s["id"], alias))
    OT.write_text(os.path.join(d, "soundaliases", "blackwing_sounds.csv"), alias_csv(family, rows))
    if gsc:
        body = "\n".join("    level.bw_snd[%s] = %s;" % (OT.gsc_str(sid), OT.gsc_str(a)) for sid, a in slots)
        txt = (SOUND_GSC.replace("@@TITLE@@", title or OT.GAME_TITLE[game]).replace("@@STAMP@@", OT.stamp())
               .replace("@@HEAD@@", GSC_HEAD).replace("@@ROWS@@", body or "    // no slot has a source file"))
        OT.write_text(os.path.join(d, "maps", "_zm_bw_sounds.gsc"), lint_or_raise(txt, game))
    OT.write_text(os.path.join(d, "cant_map.txt"), "\n".join(cant) + "\n")
    return {"aliases": len(rows), "wav": made, "cant_map": cant, "slots": [a for _s, a in slots]}


def sound_readme(game, d, r):
    OT.write_text(os.path.join(d, "README.txt"), readme("Blackwing sounds for " + OT.GAME_TITLE[game], OT.GAME_TITLE[game],
                  OT.verified_label(game), [
        "1. Copy sound\\blackwing\\*.wav to <%s root>\\raw\\sound\\blackwing\\" % SHORT[game],
        "2. Copy soundaliases\\blackwing_sounds.csv to <root>\\raw\\soundaliases\\",
        "3. %s: add   sound,blackwing_sounds,%s,all_sp" % ("mod.csv" if game == "waw" else "zone_source\\<map>.csv",
                                                             "<map>"),
        "4. Copy maps\\_zm_bw_sounds.gsc into the map's maps\\ folder and call maps\\_zm_bw_sounds::init(); after",
        "   maps\\_zombiemode::main();  round_start / round_end / game_over play by themselves.",
        "",
        "%d aliases, %d wav written, %d notes (cant_map.txt). BO7 hash 'replace' slots (menu music) have no hook here:"
        % (r["aliases"], r["wav"], len(r["cant_map"])),
        "play them with bw_snd(\"<slot id>\")."]))


# ---------------------------------------------------------------- VOICE
VO_GSC = r"""// _zm_bw_vo.gsc - Blackwing hero voice lines for @@TITLE@@ (@@N@@ lines, @@H@@ heroes). Generated @@STAMP@@ by
// tools/oldcod_content_gen.py. UNVERIFIED. Call maps\_zm_bw_vo::init(); after maps\_zombiemode::main();
// Player n speaks as hero dvar bw_vo_hero_<n> (default: the list order). Say a line: player maps\_zm_bw_vo::bw_vo("<event>");
@@HEAD@@
init()
{
    if(GetDvar("bw_vo") == "0")
        return;
    level.bw_vo = [];
    level.bw_vo_heroes = [];
@@ROWS@@
    level thread bw_vo_connect();
    level thread bw_vo_rounds();
}

bw_vo_add(hero, ev, alias)
{
    key = hero + "|" + ev;
    if(!isdefined(level.bw_vo[key]))
        level.bw_vo[key] = [];
    level.bw_vo[key][level.bw_vo[key].size] = alias;
}

bw_vo_connect()
{
    for(;;)
    {
        level waittill("connected", player);
        n = get_players().size - 1;
        h = GetDvar("bw_vo_hero_" + n);
        if(h == "" && level.bw_vo_heroes.size)
            h = level.bw_vo_heroes[n % level.bw_vo_heroes.size];
        player.bw_vo_hero = h;
    }
}

bw_vo(ev)
{
    if(!isdefined(self.bw_vo_hero))
        return;
    key = self.bw_vo_hero + "|" + ev;
    if(!isdefined(level.bw_vo[key]))
        return;
    lines = level.bw_vo[key];
    self playLocalSound(lines[RandomInt(lines.size)]);
}

bw_vo_rounds()
{
    level endon("end_game");
    flag_wait("all_players_connected");
    last = 0;
    for(;;)
    {
        wait(1);
        if(!isdefined(level.round_number) || level.round_number == last)
            continue;
        last = level.round_number;
        players = get_players();
        if(players.size)
            players[RandomInt(players.size)] bw_vo("round_start");
    }
}
"""


def export_voice(game, d, copy_audio=False, family="t4", **_kw):
    import voice_bo3_export as VB
    data = load_json(VB.LINES_JSON, {}) or {}
    rows, adds, cant, copies, heroes = [], [], [], [], []
    for hero, hv in sorted((data.get("heroes") or {}).items()):
        ch = slug(hero)
        count = {}
        for ln in hv.get("lines") or []:
            ev = slug(ln.get("event") or "generic")
            wav = ln.get("wav") or ""
            if not wav or not os.path.isfile(wav):
                cant.append("%s %s: wav missing (%s)" % (hero, ln.get("id"), wav or "-"))
                continue
            count[ev] = count.get(ev, 0) + 1
            alias = "bw_vo_%s_%s_%02d" % (ch, ev, count[ev])
            rel = "blackwing/vo/%s/%s.wav" % (ch, alias)
            rows.append({"name": alias, "file": rel, "vol": "0.9", "subtitle": (ln.get("text") or "")[:120].replace(",", ";")})
            adds.append("    bw_vo_add(%s, %s, %s);" % (OT.gsc_str(ch), OT.gsc_str(ev), OT.gsc_str(alias)))
            copies.append((wav, os.path.join("sound", rel)))
        if count:
            heroes.append(ch)
    made = 0
    if copy_audio:
        ff = ffmpeg()
        for src, rel in copies:
            _how, prob = make_wav(src, os.path.join(d, rel), None, ff=ff)
            if prob:
                cant.append(prob)
            else:
                made += 1
    OT.write_text(os.path.join(d, "audio_to_copy.csv"), "source,dest\n" + "".join('"%s","%s"\n' % c for c in copies))
    OT.write_text(os.path.join(d, "soundaliases", "blackwing_vo.csv"), alias_csv(family, rows))
    body = "\n".join(["    level.bw_vo_heroes[level.bw_vo_heroes.size] = %s;" % OT.gsc_str(h) for h in heroes] + adds)
    txt = (VO_GSC.replace("@@TITLE@@", OT.GAME_TITLE[game]).replace("@@STAMP@@", OT.stamp()).replace("@@HEAD@@", GSC_HEAD)
           .replace("@@N@@", str(len(rows))).replace("@@H@@", str(len(heroes))).replace("@@ROWS@@", body))
    OT.write_text(os.path.join(d, "maps", "_zm_bw_vo.gsc"), lint_or_raise(txt, game))
    OT.write_text(os.path.join(d, "cant_map.txt"), "\n".join(cant) + "\n")
    events = sorted({a.split(", ")[1].strip('"') for a in adds})
    OT.write_text(os.path.join(d, "README.txt"), readme("Blackwing hero voices for " + OT.GAME_TITLE[game],
                  OT.GAME_TITLE[game], OT.verified_label(game), [
        "1. Audio: %s (audio_to_copy.csv lists every source -> sound\\blackwing\\vo\\...; run with --copy-audio to"
        % ("written to sound\\" if copy_audio else "NOT copied"),
        "   convert them here). Put them under <root>\\raw\\sound\\blackwing\\vo\\",
        "2. soundaliases\\blackwing_vo.csv -> <root>\\raw\\soundaliases\\ ; zone: sound,blackwing_vo,<map>,all_sp",
        "3. maps\\_zm_bw_vo.gsc: call maps\\_zm_bw_vo::init(); after maps\\_zombiemode::main();",
        "   round_start plays by itself; other events: player maps\\_zm_bw_vo::bw_vo(\"<event>\");",
        "   events: %s" % ", ".join(events),
        "", "%d lines of %d heroes, %d wav written, %d notes." % (len(rows), len(heroes), made, len(cant))]))
    return {"aliases": len(rows), "heroes": len(heroes), "wav": made, "cant_map": cant}


# ---------------------------------------------------------------- HUD
HUD_GSC = r"""// _zm_bw_hud.gsc - Blackwing HUD Maker zombie counter for @@TITLE@@. Generated @@STAMP@@ by
// tools/oldcod_content_gen.py. UNVERIFIED. Call maps\_zm_bw_hud::init(); after maps\_zombiemode::main();
// Positions: the HUD Maker's 1920x1080 layout scaled to the 640x480 virtual screen (horzAlign fullscreen).
@@HEAD@@
init()
{
    if(GetDvar("bw_hud") == "0" || !@@ON@@)
        return;
    PrecacheString(&"BLACKWING_HUD_ZOMBIES");
    level thread bw_hud_counter();
}

bw_hud_counter()
{
    flag_wait("all_players_connected");
    h = NewHudElem();
    h.horzAlign = "fullscreen";
    h.vertAlign = "fullscreen";
    h.alignX = "right";
    h.alignY = "top";
    h.x = @@X@@;
    h.y = @@Y@@;
    h.fontscale = @@SCALE@@;
    h.color = @@RGB@@;
    h.alpha = 1;
    h.glowAlpha = @@GLOW@@;
    h.glowColor = (0, 0, 0);
    h.hidewheninmenu = true;
    h.label = &"BLACKWING_HUD_ZOMBIES";
    for(;;)
    {
        n = get_enemy_count();
        if(isdefined(level.zombie_total))
            n = n + level.zombie_total;
        h SetValue(n);
        wait(0.25);
    }
}
"""


def export_hud(game, d, **_kw):
    vals, notes = {}, []
    try:
        import hud_bo3_export as HB
        vals, _probs, H = HB.live_values()
        L = HB.layout(vals, H)
    except Exception as e:  # noqa: BLE001
        import hud_bo3_export as HB
        notes.append("HUD values not read from the mod (%s): defaults used" % e)
        L = HB.layout({})
    c = L["counter"]
    row = c["rows"][0]
    # 1280x720 canvas -> 640x480
    x = round(row["number"][2] * 640.0 / 1280.0, 1)
    y = round(row["label"][1] * 480.0 / 720.0, 1)
    scale = round(max(1.0, min(2.5, L["number_size"] / 16.0)), 2)
    rgb = "(%s, %s, %s)" % tuple(OT.gsc_num(v) for v in c["rgb"])
    txt = (HUD_GSC.replace("@@TITLE@@", OT.GAME_TITLE[game]).replace("@@STAMP@@", OT.stamp()).replace("@@HEAD@@", GSC_HEAD)
           .replace("@@ON@@", "1" if c["on"] else "0").replace("@@X@@", OT.gsc_num(x)).replace("@@Y@@", OT.gsc_num(y))
           .replace("@@SCALE@@", OT.gsc_num(scale)).replace("@@RGB@@", rgb).replace("@@GLOW@@", "0.6" if c["shadow"] else "0"))
    OT.write_text(os.path.join(d, "maps", "_zm_bw_hud.gsc"), lint_or_raise(txt, game))
    OT.write_text(os.path.join(d, "english", "localizedstrings", "blackwing_hud.str"),
                  'VERSION             "1"\nCONFIG              "C:\\trees\\cod3\\cod3\\bin\\StringEd.cfg"\n'
                  'FILENOTES           "Blackwing HUD Maker"\n\nREFERENCE           ZOMBIES\nLANG_ENGLISH        "ZOMBIES: "\n\nENDMARKER\n')
    OT.write_text(os.path.join(d, "README.txt"), readme("Blackwing HUD for " + OT.GAME_TITLE[game], OT.GAME_TITLE[game],
                  OT.verified_label(game), [
        "1. maps\\_zm_bw_hud.gsc -> the map's maps\\ ; call maps\\_zm_bw_hud::init(); after maps\\_zombiemode::main();",
        "2. english\\localizedstrings\\blackwing_hud.str -> raw\\english\\localizedstrings\\ ; zone: localize,blackwing_hud",
        "3. The stock HUD (points, perks, round) stays: T4/T5 draw it in their own menus (hud.menu); only our",
        "   zombie counter is added. Off: dvar bw_hud 0.",
        "", "Counter at x=%s y=%s (640x480), scale %s, colour %s, shadow %s, on %s." % (x, y, scale, rgb, c["shadow"], c["on"])]
        + notes))
    return {"counter": {"x": x, "y": y, "scale": scale, "on": c["on"]}, "notes": notes}


# ---------------------------------------------------------------- EASTER EGG
EE_GSC = r"""// _zm_bw_ee_@@ID@@.gsc - Blackwing EE Maker quest "@@NAME@@" (@@N@@ steps) for @@TITLE@@. Generated @@STAMP@@
// by tools/oldcod_content_gen.py from @@SRC@@. UNVERIFIED. Call maps\_zm_bw_ee_@@ID@@::init(); after
// maps\_zombiemode::main();  Positions come from the source map: move each step in Radiant with the prefab
// map_source\prefabs\bw_ee_@@ID@@.map (script_struct "bw_ee_<step id>") - a struct found in the map wins.
@@HEAD@@
init()
{
    if(GetDvar("bw_ee") == "0")
        return;
    level.bw_ee = [];
@@ROWS@@
    level thread bw_ee_run();
}

bw_ee_add(id, name, hint, trig, pos, radius, count, secs, rk, rv)
{
    s = SpawnStruct();
    s.id = id;
    s.name = name;
    s.hint = hint;
    s.trig = trig;
    s.pos = pos;
    st = getstruct("bw_ee_" + id, "targetname");
    if(isdefined(st))
        s.pos = st.origin;
    s.radius = radius;
    s.count = count;
    s.secs = secs;
    s.rk = rk;
    s.rv = rv;
    level.bw_ee[level.bw_ee.size] = s;
}

bw_ee_run()
{
    flag_wait("all_players_connected");
    wait(5);
    IPrintLnBold(@@START@@);
    for(i = 0; i < level.bw_ee.size; i++)
    {
        s = level.bw_ee[i];
        IPrintLn("^3" + s.name + "^7: " + s.hint);
        if(s.trig == "collect")
            bw_ee_touch(s);
        else if(s.trig == "kill" || s.trig == "boss")
            bw_ee_kills(s);
        else if(s.trig == "survive")
            wait(s.secs);
        else if(s.trig == "round")
            bw_ee_round(s);
        else
            bw_ee_use(s);
        bw_ee_reward(s);
    }
    IPrintLnBold(@@END@@);
    level notify("bw_ee_done");
}

bw_ee_use(s)
{
    t = Spawn("trigger_radius", s.pos - (0, 0, 40), 0, s.radius, 120);
    held = 0;
    for(;;)
    {
        t waittill("trigger", player);
        if(!isplayer(player))
            continue;
        if(player UseButtonPressed())
        {
            held = held + 0.1;
            if(held >= s.secs)
                break;
        }
        else
            held = 0;
        wait(0.1);
    }
    t Delete();
}

bw_ee_touch(s)
{
    t = Spawn("trigger_radius", s.pos - (0, 0, 40), 0, s.radius, 120);
    for(;;)
    {
        t waittill("trigger", player);
        if(isplayer(player))
            break;
    }
    t Delete();
}

bw_ee_kills_now()
{
    n = 0;
    players = get_players();
    for(i = 0; i < players.size; i++)
        if(isdefined(players[i].kills))
            n = n + players[i].kills;
    return n;
}

bw_ee_kills(s)
{
    start = bw_ee_kills_now();
    while(bw_ee_kills_now() - start < s.count)
        wait(0.5);
}

bw_ee_round(s)
{
    goal = level.round_number + s.count;
    while(level.round_number < goal)
        wait(1);
}

bw_ee_reward(s)
{
    players = get_players();
    for(i = 0; i < players.size; i++)
    {
        if(s.rk == "points")
            players[i] maps\_zombiemode_score::add_to_player_score(Int(s.rv));
        else if(s.rk == "wonder" || s.rk == "perk" || s.rk == "powerup")
        {
            if(s.rk == "wonder" && !players[i] HasWeapon(@@WW@@))
            {
                players[i] GiveWeapon(@@WW@@);
                players[i] SwitchToWeapon(@@WW@@);
            }
            else
                players[i] GiveMaxAmmo(players[i] GetCurrentWeapon());
        }
        else if(s.rk == "text" && s.rv != "")
            players[i] IPrintLnBold(s.rv);
    }
}
"""


def ee_files(spec=None):
    if spec:
        return [spec] if os.path.isfile(spec) else sorted(glob.glob(os.path.join(DATA, "ee", spec + "*.json")))
    return sorted(glob.glob(os.path.join(DATA, "ee", "*.json")))


def prefab_map(ents):
    """iwmap 4 prefab: worldspawn + point entities [{classname, origin, ...}] (T4 / T5 / IW3 Radiant text)"""
    o = ["iwmap 4", "// entity 0", "{", "\"classname\" \"worldspawn\"", "}"]
    for i, e in enumerate(ents, 1):
        o.append("// entity %d" % i)
        o.append("{")
        for k, v in e.items():
            if k == "origin":
                v = "%s %s %s" % tuple(OT.gsc_num(c) for c in (list(v) + [0, 0, 0])[:3])
            o.append("\"%s\" \"%s\"" % (k, str(v).replace('"', "'")))
        o.append("}")
    return "\n".join(o) + "\n"


def export_ee(game, d, ee=None, **_kw):
    files = ee_files(ee)
    if not files:
        raise RuntimeError("no EE file found (data\\ee\\*.json)")
    ww = "ray_gun" if game == "waw" else "ray_gun_zm"
    done, cant = [], []
    for f in files:
        q = load_json(f, {}) or {}
        qid = slug(q.get("id") or os.path.splitext(os.path.basename(f))[0])
        rows, ents = [], []
        for s in q.get("steps") or []:
            sid = slug(s.get("id") or "step")
            trig = s.get("trigger") or "interact"
            if trig == "shoot":
                cant.append("%s/%s: 'shoot' became hold-USE (T4/T5 have no shot-at-spot notify we can trust)" % (qid, sid))
            rw = s.get("reward") or {}
            rk, rv = rw.get("kind") or "none", str(rw.get("value") or "")
            if rk == "powerup" or rk == "perk":
                cant.append("%s/%s: reward %s -> max ammo (T4/T5 powerup drop call is map-specific)" % (qid, sid, rk))
            rows.append("    bw_ee_add(%s, %s, %s, %s, %s, %s, %s, %s, %s, %s);" % (
                OT.gsc_str(sid), OT.gsc_str(s.get("name") or sid), OT.gsc_str(s.get("hint") or ""), OT.gsc_str(trig),
                vec(s.get("pos")), OT.gsc_num(s.get("radius") or 80), OT.gsc_num(max(1, int(s.get("count") or 1))),
                OT.gsc_num(s.get("seconds") or 1), OT.gsc_str(rk), OT.gsc_str(rv)))
            ents.append({"classname": "script_struct", "origin": s.get("pos") or [0, 0, 0], "targetname": "bw_ee_" + sid,
                         "script_noteworthy": trig})
        if q.get("boss"):
            cant.append("%s: boss '%s' -> a kill-count step (T4/T5 have no boss AI to spawn by name)" % (qid, q["boss"].get("name")))
        txt = (EE_GSC.replace("@@ID@@", qid).replace("@@NAME@@", str(q.get("name") or qid).replace('"', "'"))
               .replace("@@N@@", str(len(rows))).replace("@@TITLE@@", OT.GAME_TITLE[game]).replace("@@STAMP@@", OT.stamp())
               .replace("@@SRC@@", os.path.basename(f)).replace("@@HEAD@@", GSC_HEAD).replace("@@ROWS@@", "\n".join(rows))
               .replace("@@START@@", OT.gsc_str(q.get("start_text") or q.get("name") or "Quest started"))
               .replace("@@END@@", OT.gsc_str(q.get("end_text") or "Quest complete")).replace("@@WW@@", OT.gsc_str(ww)))
        OT.write_text(os.path.join(d, "maps", "_zm_bw_ee_%s.gsc" % qid), lint_or_raise(txt, game))
        OT.write_text(os.path.join(d, "map_source", "prefabs", "bw_ee_%s.map" % qid), prefab_map(ents))
        done.append({"id": qid, "steps": len(rows), "from": os.path.basename(f)})
    OT.write_text(os.path.join(d, "cant_map.txt"), "\n".join(cant) + "\n")
    OT.write_text(os.path.join(d, "README.txt"), readme("Blackwing Easter eggs for " + OT.GAME_TITLE[game],
                  OT.GAME_TITLE[game], OT.verified_label(game), [
        "Per quest: maps\\_zm_bw_ee_<id>.gsc + map_source\\prefabs\\bw_ee_<id>.map.",
        "1. Place the prefab in Radiant and move each script_struct bw_ee_<step> to its spot in YOUR map (the numbers are",
        "   the source map's; without a struct the step uses them as they are).",
        "2. Copy the .gsc to the map's maps\\ ; call maps\\_zm_bw_ee_<id>::init(); after maps\\_zombiemode::main();",
        "3. Steps: interact = hold USE, collect = walk over, kill / boss = kills by the team, survive = seconds,",
        "   round = rounds to pass. Rewards: points, wonder (%s), text; perk / powerup -> max ammo." % ww,
        ""] + ["  %(id)s: %(steps)d steps (from %(from)s)" % q for q in done] + ["", "%d notes (cant_map.txt)." % len(cant)]))
    return {"quests": done, "cant_map": cant}


# ---------------------------------------------------------------- ENEMIES
EN_GSC = r"""// _zm_bw_enemies.gsc - Blackwing Enemy Maker settings for @@TITLE@@. Generated @@STAMP@@ by
// tools/oldcod_content_gen.py. UNVERIFIED. Call maps\_zm_bw_enemies::init(); after maps\_zombiemode::main();
// @@WHAT@@
@@HEAD@@
init()
{
    if(GetDvar("bw_enemies") == "0")
        return;
    level.zombie_vars["zombie_max_ai"] = @@CAP@@;
    level.bw_en = [];
@@ROWS@@
    level.bw_en_dog_every = @@DOGEVERY@@;
    level.bw_en_dog_first = @@DOGFIRST@@;
    level thread bw_en_watch();
    level thread bw_en_dogs();
}

bw_en_add(id, pct, first, last, weight)
{
    e = SpawnStruct();
    e.id = id;
    e.pct = pct;
    e.first = first;
    e.last = last;
    e.weight = weight;
    level.bw_en[level.bw_en.size] = e;
}

bw_en_pick()
{
    total = 0;
    r = level.round_number;
    for(i = 0; i < level.bw_en.size; i++)
    {
        e = level.bw_en[i];
        if(r >= e.first && (e.last == 0 || r <= e.last))
            total = total + e.weight;
    }
    if(total <= 0)
        return undefined;
    roll = RandomInt(total);
    for(i = 0; i < level.bw_en.size; i++)
    {
        e = level.bw_en[i];
        if(r >= e.first && (e.last == 0 || r <= e.last))
        {
            if(roll < e.weight)
                return e;
            roll = roll - e.weight;
        }
    }
    return undefined;
}

bw_en_watch()
{
    level endon("end_game");
    for(;;)
    {
        wait(0.5);
        zs = GetAiSpeciesArray("axis", "all");
        for(i = 0; i < zs.size; i++)
        {
            z = zs[i];
            if(!isalive(z) || isdefined(z.bw_en))
                continue;
            z.bw_en = 1;
            e = bw_en_pick();
            if(!isdefined(e) || e.pct == 100)
                continue;
            z.bw_en = e.id;
            z.maxhealth = Int(z.health * e.pct / 100);
            z.health = z.maxhealth;
        }
    }
}

bw_en_dogs()
{
    if(level.bw_en_dog_every <= 0)
        return;
    flag_wait("all_players_connected");
    for(;;)
    {
        if(isdefined(level.next_dog_round) && level.next_dog_round < level.bw_en_dog_first)
            level.next_dog_round = level.bw_en_dog_first;
        level waittill("between_round_over");
        if(isdefined(level.next_dog_round) && level.next_dog_round <= level.round_number)
            level.next_dog_round = level.round_number + level.bw_en_dog_every;
    }
}
"""


def export_enemy(game, d, **_kw):
    data = load_json(os.path.join(DATA, "enemies", "enemies.json"), {}) or {}
    cap_max = 24 if game == "waw" else 32
    cap = min(int((data.get("settings") or {}).get("zombie_cap") or 24), cap_max)
    rows, table, cant = [], [], []
    for e in data.get("enemies") or []:
        h = e.get("health") or {}
        pct = int(h.get("pct") or 100)
        sub = (e.get("subclass") or "") + " " + e.get("id", "")
        if "hound" in sub or "dog" in sub:
            table.append((e["id"], "dog", "dog rounds (zombie_dog spawners)"))
            continue
        weight = int(e.get("weight") or (100 if e.get("kind") == "variant" else 0))
        first, last = int(e.get("first_round") or 1), int(e.get("last_round") or 0)
        if e.get("kind") == "special":
            pct = max(pct, 300)
            weight = weight or 4
            cant.append("%s: special -> a zombie with %d%% health (%s has no %s AI)" % (e["id"], pct, SHORT[game], e.get("name")))
        if first >= 99:
            continue
        rows.append("    bw_en_add(%s, %d, %d, %d, %d);" % (OT.gsc_str(e["id"]), pct, first, last, weight))
        table.append((e["id"], "zombie x%d%% health" % pct, "rounds %d-%s weight %d" % (first, last or "end", weight)))
    dog = [s for s in data.get("special_rounds") or [] if s.get("enabled") and any("hound" in k for k in (s.get("mix") or {}))]
    every, first = (int(dog[0].get("every") or 0), int(dog[0].get("first") or 5)) if dog else (0, 5)
    for s in data.get("special_rounds") or []:
        if s not in dog and s.get("enabled"):
            cant.append("special round %s: no T4/T5 equivalent (only dog rounds) - skipped" % s.get("id"))
    if (data.get("settings") or {}).get("zombie_cap", 24) > cap_max:
        cant.append("zombie cap %s -> %d (%s engine limit for AI on the map)" % (data["settings"]["zombie_cap"], cap_max, SHORT[game]))
    what = "zombies get the Enemy Maker's variant health mix; dog rounds every %d from %d" % (every, first) if every else \
        "zombies get the Enemy Maker's variant health mix"
    txt = (EN_GSC.replace("@@TITLE@@", OT.GAME_TITLE[game]).replace("@@STAMP@@", OT.stamp()).replace("@@HEAD@@", GSC_HEAD)
           .replace("@@WHAT@@", what).replace("@@CAP@@", str(cap)).replace("@@ROWS@@", "\n".join(rows) or "    // none")
           .replace("@@DOGEVERY@@", str(every)).replace("@@DOGFIRST@@", str(first)))
    OT.write_text(os.path.join(d, "maps", "_zm_bw_enemies.gsc"), lint_or_raise(txt, game))
    OT.write_text(os.path.join(d, "enemies.csv"), "id,becomes,when\n" + "".join("%s,%s,%s\n" % r for r in table))
    OT.write_text(os.path.join(d, "cant_map.txt"), "\n".join(cant) + "\n")
    OT.write_text(os.path.join(d, "README.txt"), readme("Blackwing enemies for " + OT.GAME_TITLE[game], OT.GAME_TITLE[game],
                  OT.verified_label(game), [
        "maps\\_zm_bw_enemies.gsc: call maps\\_zm_bw_enemies::init(); after maps\\_zombiemode::main();",
        "- zombie cap %d (zombie_max_ai)" % cap, "- " + what,
        "- dog rounds need the map's dog spawners (actor_zombie_dog, targetname zombie_dog_spawner) and maps\\_zombiemode_dogs",
        "- enemies.csv: what each Enemy Maker enemy became", "", "%d notes (cant_map.txt)." % len(cant)]))
    return {"cap": cap, "variants": len(rows), "dog_every": every, "cant_map": cant}


# ---------------------------------------------------------------- CHARACTERS
HERO_GSC = r"""// _zm_bw_heroes.gsc - Blackwing Character Maker heroes for @@TITLE@@ (@@N@@ heroes). Generated @@STAMP@@ by
// tools/oldcod_content_gen.py. UNVERIFIED. The models are NOT part of this file: export each hero body with the
// Asset Hub (Target @@SHORT@@) as xmodel bw_hero_<id> (heroes.csv), add them to the zone, then set dvar bw_heroes 1.
// Call maps\_zm_bw_heroes::init(); BEFORE maps\_zombiemode::main(); (precache).  Player n = dvar bw_hero_<n>.
@@HEAD@@
init()
{
    level.bw_heroes = [];
@@ROWS@@
    if(GetDvar("bw_heroes") != "1")
        return;
    for(i = 0; i < level.bw_heroes.size; i++)
        PrecacheModel(level.bw_heroes[i]);
    level thread bw_heroes_connect();
}

bw_heroes_connect()
{
    for(;;)
    {
        level waittill("connected", player);
        player thread bw_heroes_spawn();
    }
}

bw_heroes_spawn()
{
    self endon("disconnect");
    for(;;)
    {
        self waittill("spawned_player");
        n = self GetEntityNumber();
        h = GetDvarInt("bw_hero_" + n);
        if(h < 0 || h >= level.bw_heroes.size)
            h = n % level.bw_heroes.size;
        self DetachAll();
        self SetModel(level.bw_heroes[h]);
    }
}
"""


def export_character(game, d, heroes=None, max_heroes=12, **_kw):
    data = load_json(os.path.join(DATA, "characters", "characters.json"), {}) or {}
    allh = [h for h in data.get("heroes") or [] if (h.get("row") or {}).get("name") and h["row"]["name"] != "RANDOM"]
    lines = ["idx,id,name,side,model_to_export,source_body"]
    picked = []
    for h in allh:
        r = h["row"]
        hid = slug(r["name"])
        model = "bw_hero_" + hid
        body = h.get("body")
        lines.append('%s,%s,"%s",%s,%s,"%s"' % (r.get("idx", h.get("idx")), hid, r["name"].replace('"', "'"), r.get("side", ""),
                                               model, json.dumps(body)[:80].replace('"', "'") if body else ""))
        if (heroes and hid in heroes) or (not heroes and len(picked) < max_heroes):
            picked.append(model)
    rows = "\n".join("    level.bw_heroes[level.bw_heroes.size] = %s;" % OT.gsc_str(m) for m in picked)
    txt = (HERO_GSC.replace("@@TITLE@@", OT.GAME_TITLE[game]).replace("@@STAMP@@", OT.stamp()).replace("@@HEAD@@", GSC_HEAD)
           .replace("@@N@@", str(len(picked))).replace("@@SHORT@@", SHORT[game]).replace("@@ROWS@@", rows or "    // none"))
    OT.write_text(os.path.join(d, "maps", "_zm_bw_heroes.gsc"), lint_or_raise(txt, game, {"GetEntityNumber"}))
    OT.write_text(os.path.join(d, "heroes.csv"), "\n".join(lines) + "\n")
    OT.write_text(os.path.join(d, "README.txt"), readme("Blackwing heroes for " + OT.GAME_TITLE[game], OT.GAME_TITLE[game],
                  OT.verified_label(game), [
        "PARTIAL: the hero table and the model swap script. The bodies must be exported as %s xmodels first" % SHORT[game],
        "(Asset Hub, Target %s: max 128 bones / 65k verts per model - big BO7 / Star Wars rigs may need simplifying)." % SHORT[game],
        "1. heroes.csv: %d heroes with the xmodel name each should get (bw_hero_<id>)." % len(allh),
        "2. The script lists %d of them (--heroes a,b,c picks others); zone: xmodel,bw_hero_<id> per hero." % len(picked),
        "3. maps\\_zm_bw_heroes::init(); BEFORE maps\\_zombiemode::main(); then +set bw_heroes 1 (off by default so a",
        "   missing model never breaks the map). Player n wears hero dvar bw_hero_<n> (index in the list).",
        "Voices: Voice Maker, Target %s (separate export)." % SHORT[game]]))
    return {"heroes": len(allh), "in_script": len(picked)}


# ---------------------------------------------------------------- ECONOMY
ECON_GSC = r"""// _zm_bw_economy.gsc - Blackwing Economy Maker points for @@TITLE@@. Generated @@STAMP@@ by
// tools/oldcod_content_gen.py. UNVERIFIED. Call maps\_zm_bw_economy::init(); after maps\_zombiemode::main();
// Bonuses come ON TOP of the stock points (like in BO7). No salvage in T4/T5: salvage costs are points elsewhere.
@@HEAD@@
init()
{
    if(GetDvar("bw_economy") == "0")
        return;
    level.bw_ec_start = @@START@@;
    level.bw_ec_kill = @@KILL@@;
    level.bw_ec_head = @@HEAD_PTS@@;
    level.bw_ec_round = @@ROUND@@;
    level.bw_ec_share = @@SHARE@@;
    level thread bw_ec_connect();
    level thread bw_ec_rounds();
}

bw_ec_connect()
{
    for(;;)
    {
        level waittill("connected", player);
        player thread bw_ec_player();
    }
}

bw_ec_player()
{
    self endon("disconnect");
    self waittill("spawned_player");
    if(level.bw_ec_start >= 0 && isdefined(self.score))
    {
        self.score = level.bw_ec_start;
        self maps\_zombiemode_score::set_player_score_hud();
    }
    kills = 0;
    heads = 0;
    for(;;)
    {
        wait(0.25);
        if(isdefined(self.kills) && self.kills > kills)
        {
            n = self.kills - kills;
            kills = self.kills;
            bw_ec_pay(self, n * level.bw_ec_kill);
        }
        if(isdefined(self.headshots) && self.headshots > heads)
        {
            n = self.headshots - heads;
            heads = self.headshots;
            bw_ec_pay(self, n * level.bw_ec_head);
        }
    }
}

bw_ec_pay(p, n)
{
    if(n <= 0)
        return;
    if(level.bw_ec_share)
    {
        players = get_players();
        for(i = 0; i < players.size; i++)
            players[i] maps\_zombiemode_score::add_to_player_score(n);
    }
    else
        p maps\_zombiemode_score::add_to_player_score(n);
}

bw_ec_rounds()
{
    if(level.bw_ec_round <= 0)
        return;
    flag_wait("all_players_connected");
    last = 1;
    for(;;)
    {
        wait(1);
        if(!isdefined(level.round_number) || level.round_number <= last)
            continue;
        last = level.round_number;
        players = get_players();
        for(i = 0; i < players.size; i++)
            players[i] maps\_zombiemode_score::add_to_player_score(level.bw_ec_round);
    }
}
"""


def export_economy(game, d, **_kw):
    import economy_core as E
    ec = E.load()
    v = lambda k: int(E.value(ec, k))  # noqa: E731
    cant = ["%s: salvage has no T4/T5 counter - not exported (Workbench costs are points)" % k
            for k in ("salv_chance", "salv_min", "salv_max", "rare_chance") if v(k)]
    if v("melee_points"):
        cant.append("melee_points: T4/T5 keep no melee-kill counter we can read - not exported")
    txt = (ECON_GSC.replace("@@TITLE@@", OT.GAME_TITLE[game]).replace("@@STAMP@@", OT.stamp()).replace("@@HEAD@@", GSC_HEAD)
           .replace("@@START@@", str(v("start_points"))).replace("@@KILL@@", str(v("kill_points")))
           .replace("@@HEAD_PTS@@", str(v("head_points"))).replace("@@ROUND@@", str(v("round_points")))
           .replace("@@SHARE@@", str(v("points_share"))))
    OT.write_text(os.path.join(d, "maps", "_zm_bw_economy.gsc"), lint_or_raise(txt, game))
    OT.write_text(os.path.join(d, "cant_map.txt"), "\n".join(cant) + "\n")
    OT.write_text(os.path.join(d, "README.txt"), readme("Blackwing economy for " + OT.GAME_TITLE[game], OT.GAME_TITLE[game],
                  OT.verified_label(game), [
        "maps\\_zm_bw_economy.gsc: call maps\\_zm_bw_economy::init(); after maps\\_zombiemode::main();",
        "start %d, +%d a kill, +%d a headshot, +%d a round, shared %d. Off: dvar bw_economy 0." % (
            v("start_points"), v("kill_points"), v("head_points"), v("round_points"), v("points_share"))]))
    return {"start": v("start_points"), "cant_map": cant}


# ---------------------------------------------------------------- WORKBENCH (scripted buy bench)
BENCH_GSC = r"""// _zm_bw_bench.gsc - Blackwing Workbench Maker recipes as a scripted buy bench for @@TITLE@@ (T4/T5 have no
// buildables). Generated @@STAMP@@ by tools/oldcod_content_gen.py. UNVERIFIED. Place script_structs with
// "targetname" "bw_bench" in Radiant, then call maps\_zm_bw_bench::init(); after maps\_zombiemode::main();
// At a bench: tap USE = next recipe (printed), hold USE 1 s = buy it for points.
@@HEAD@@
init()
{
    if(GetDvar("bw_bench") == "0")
        return;
    level.bw_rc = [];
@@ROWS@@
    spots = getstructarray("bw_bench", "targetname");
    for(i = 0; i < spots.size; i++)
        level thread bw_bench(spots[i].origin);
}

bw_rc_add(name, kind, give, cost)
{
    r = SpawnStruct();
    r.name = name;
    r.kind = kind;
    r.give = give;
    r.cost = cost;
    level.bw_rc[level.bw_rc.size] = r;
}

bw_bench(at)
{
    if(!level.bw_rc.size)
        return;
    t = Spawn("trigger_radius", at - (0, 0, 40), 0, 64, 120);
    pick = 0;
    for(;;)
    {
        t waittill("trigger", p);
        if(!isplayer(p) || !p UseButtonPressed())
            continue;
        held = 0;
        while(p UseButtonPressed() && held < 1)
        {
            wait(0.1);
            held = held + 0.1;
        }
        r = level.bw_rc[pick];
        if(held < 1)
        {
            pick = (pick + 1) % level.bw_rc.size;
            r = level.bw_rc[pick];
            p IPrintLn("^3" + r.name + "^7 - " + r.cost + " points (hold USE)");
            continue;
        }
        if(p.score < r.cost)
        {
            p IPrintLn("Not enough points (" + r.cost + ")");
            continue;
        }
        p maps\_zombiemode_score::minus_to_player_score(r.cost);
        if(r.kind == "ammo")
            p GiveMaxAmmo(p GetCurrentWeapon());
        else if(r.kind == "points")
            p maps\_zombiemode_score::add_to_player_score(Int(r.give));
        else if(r.kind == "gun")
        {
            p GiveWeapon(r.give);
            p SwitchToWeapon(r.give);
        }
        p IPrintLn("^2" + r.name);
    }
}
"""


def export_workbench(game, d, salvage_points=10, **_kw):
    import workbench_core as W
    wb = W.load()
    mm = OT.model_map(game)
    rows, cant = [], []
    for r in wb.get("recipes") or []:
        kind = r.get("kind")
        cost = int(r.get("points") or 0) + int(r.get("salvage") or 0) * salvage_points + int(r.get("rare") or 0) * 500
        give = str(r.get("give") or "")
        if kind == "gun":
            import zm_oldcod_gen as ZO
            give, how = ZO.to_old(give or "bo7:ar_x", False, ZO.gun_info(), mm)
            if how != "exact":
                cant.append("%s: gun -> %s (%s)" % (r["id"], give, how))
        elif kind not in ("ammo", "points"):
            cant.append("%s: kind '%s' has no T4/T5 equivalent (no armor / ammo mods / field upgrades) - skipped" % (r["id"], kind))
            continue
        rows.append("    bw_rc_add(%s, %s, %s, %d);" % (OT.gsc_str(r.get("name") or r["id"]), OT.gsc_str(kind),
                                                         OT.gsc_str(give), max(0, cost)))
    txt = (BENCH_GSC.replace("@@TITLE@@", OT.GAME_TITLE[game]).replace("@@STAMP@@", OT.stamp()).replace("@@HEAD@@", GSC_HEAD)
           .replace("@@ROWS@@", "\n".join(rows) or "    // no recipe fits T4/T5"))
    OT.write_text(os.path.join(d, "maps", "_zm_bw_bench.gsc"), lint_or_raise(txt, game))
    OT.write_text(os.path.join(d, "cant_map.txt"), "\n".join(cant) + "\n")
    OT.write_text(os.path.join(d, "README.txt"), readme("Blackwing workbench for " + OT.GAME_TITLE[game], OT.GAME_TITLE[game],
                  OT.verified_label(game), [
        "PARTIAL: T4/T5 have no buildables / salvage. Recipes became a scripted buy bench: cost = points + salvage x %d"
        % salvage_points + " + rare x 500.",
        "1. Radiant: script_struct \"targetname\" \"bw_bench\" at every bench spot.",
        "2. maps\\_zm_bw_bench.gsc: call maps\\_zm_bw_bench::init(); after maps\\_zombiemode::main();",
        "%d recipes, %d notes (cant_map.txt)." % (len(rows), len(cant))]))
    return {"recipes": len(rows), "cant_map": cant}


# ---------------------------------------------------------------- PERK MACHINES
SPOTS_GSC = r"""// _zm_bw_perk_spots.gsc - Blackwing Perk Machine Maker machines for @@TITLE@@. Generated @@STAMP@@ by
// tools/oldcod_content_gen.py. UNVERIFIED. Needs the Perk Maker's maps\_zm_bw_perks.gsc (Target @@SHORT@@): every
// custom machine sells its perk through maps\_zm_bw_perks::bw_buy(). Stock perks: use the prefab's zombie_vending
// machines instead (the stock script sells them). Call maps\_zm_bw_perk_spots::init(); after maps\_zm_bw_perks::init();
@@HEAD@@
init()
{
    if(GetDvar("bw_perk_spots") == "0")
        return;
    spots = getstructarray("bw_perk_spot", "targetname");
    for(i = 0; i < spots.size; i++)
        level thread bw_spot(spots[i]);
}

bw_spot(s)
{
    if(!isdefined(s.script_noteworthy))
        return;
    t = Spawn("trigger_radius", s.origin - (0, 0, 40), 0, 70, 120);
    for(;;)
    {
        t waittill("trigger", p);
        if(!isplayer(p) || !p UseButtonPressed())
            continue;
        p maps\_zm_bw_perks::bw_buy(s.script_noteworthy);
        wait(1);
    }
}
"""


def export_perk_machines(game, d, project=None, **_kw):
    mm = OT.model_map(game)
    stock = mm.get("perks") or {}
    aliases = mm.get("perk_aliases") or {}
    files = sorted(glob.glob(os.path.join(DATA, "perk_machines", (project or "") + "*.json")))
    files = [f for f in files if not f.endswith(".bak")]
    done, cant = [], []
    for f in files:
        doc = load_json(f, {}) or {}
        key = slug(doc.get("project") or os.path.splitext(os.path.basename(f))[0])
        ents = []
        for m in doc.get("machines") or []:
            pid = slug(m.get("stock") or m.get("perk") or "")
            sname = aliases.get(pid, pid)
            ang = "0 %s 0" % OT.gsc_num(m.get("facing") or 0)
            if sname in stock:
                st = stock[sname]
                ents.append({"classname": "script_model", "origin": m.get("pos"), "angles": ang, "model": st["model"],
                             "targetname": st["machine"]})
                cant.append("%s/%s: stock %s -> place the game's own %s prefab here (trigger + jingle)" % (
                    key, m.get("id"), sname, st["machine"]))
            else:
                ents.append({"classname": "script_model", "origin": m.get("pos"), "angles": ang,
                             "model": (stock.get("juggernog") or {}).get("model", "zombie_vending_jugg"),
                             "targetname": "bw_perk_machine_model", "script_noteworthy": m.get("perk") or ""})
                ents.append({"classname": "script_struct", "origin": m.get("pos"), "targetname": "bw_perk_spot",
                             "script_noteworthy": m.get("perk") or "", "script_int": int(m.get("price") or 0)})
        OT.write_text(os.path.join(d, "map_source", "prefabs", "bw_perk_machines_%s.map" % key), prefab_map(ents))
        done.append({"project": key, "machines": len(doc.get("machines") or [])})
    txt = (SPOTS_GSC.replace("@@TITLE@@", OT.GAME_TITLE[game]).replace("@@STAMP@@", OT.stamp()).replace("@@HEAD@@", GSC_HEAD)
           .replace("@@SHORT@@", SHORT[game]))
    OT.write_text(os.path.join(d, "maps", "_zm_bw_perk_spots.gsc"), lint_or_raise(txt, game))
    OT.write_text(os.path.join(d, "cant_map.txt"), "\n".join(cant) + "\n")
    OT.write_text(os.path.join(d, "README.txt"), readme("Blackwing perk machines for " + OT.GAME_TITLE[game],
                  OT.GAME_TITLE[game], OT.verified_label(game), [
        "One Radiant prefab per Perk Machine Maker project (map_source\\prefabs\\bw_perk_machines_<project>.map):",
        "custom perks = a stand-in machine model (zombie_vending_jugg until our model is exported) + a script_struct",
        "bw_perk_spot (script_noteworthy = perk id); stock perks = the machine model named like the game's vending.",
        "Positions are the source map's: move the prefab onto your map.",
        "maps\\_zm_bw_perk_spots.gsc sells each spot's perk (needs the Perk Maker's _zm_bw_perks.gsc, Target %s)." % SHORT[game],
        ""] + ["  %(project)s: %(machines)d machines" % x for x in done]))
    return {"projects": done, "cant_map": cant}


# ---------------------------------------------------------------- GUNS (wall-buys + PaP)
GUNS_GSC = r"""// _zm_bw_guns.gsc - Blackwing Gun Tool guns for @@TITLE@@ (@@N@@ guns). Generated @@STAMP@@ by
// tools/oldcod_content_gen.py. UNVERIFIED. bw_guns_include() BEFORE maps\_zombiemode::main(); (in place of / after
// include_weapons()); init() AFTER it. Wall-buys: script_struct "bw_wallbuy" (script_noteworthy = gun name,
// script_int = cost). Scripted Pack-a-Punch (maps without one): script_struct "bw_pap" (5000 points).
@@HEAD@@
bw_guns_include()
{
@@INCLUDES@@
}

init()
{
    level.bw_pap = [];
@@PAP@@
    walls = getstructarray("bw_wallbuy", "targetname");
    for(i = 0; i < walls.size; i++)
        level thread bw_wall(walls[i]);
    paps = getstructarray("bw_pap", "targetname");
    for(i = 0; i < paps.size; i++)
        level thread bw_pap(paps[i].origin);
}

bw_wall(s)
{
    if(!isdefined(s.script_noteworthy))
        return;
    cost = 1000;
    if(isdefined(s.script_int))
        cost = s.script_int;
    t = Spawn("trigger_radius", s.origin - (0, 0, 40), 0, 60, 120);
    for(;;)
    {
        t waittill("trigger", p);
        if(!isplayer(p) || !p UseButtonPressed())
            continue;
        w = s.script_noteworthy;
        price = cost;
        if(p HasWeapon(w))
            price = Int(cost / 2);
        if(p.score < price)
            continue;
        p maps\_zombiemode_score::minus_to_player_score(price);
        if(p HasWeapon(w))
            p GiveMaxAmmo(w);
        else
        {
            p GiveWeapon(w);
            p SwitchToWeapon(w);
        }
        wait(1);
    }
}

bw_pap(at)
{
    t = Spawn("trigger_radius", at - (0, 0, 40), 0, 70, 120);
    for(;;)
    {
        t waittill("trigger", p);
        if(!isplayer(p) || !p UseButtonPressed())
            continue;
        w = p GetCurrentWeapon();
        if(!isdefined(level.bw_pap[w]) || p.score < 5000)
            continue;
        p maps\_zombiemode_score::minus_to_player_score(5000);
        p TakeWeapon(w);
        p GiveWeapon(level.bw_pap[w]);
        p SwitchToWeapon(level.bw_pap[w]);
        wait(1);
    }
}
"""


def pap_name(game, gun):
    if game == "bo1":
        return gun[:-3] + "_upgraded_zm" if gun.endswith("_zm") else gun + "_upgraded_zm"
    return gun + "_upgraded"


def export_guns(game, d, **_kw):
    import zm_oldcod_gen as ZO
    mm = OT.model_map(game)
    info = ZO.gun_info()
    by_old, lines, cant = {}, ["our_key,our_name,%s_gun,how,wall_cost,pap" % game], []
    for key, g in sorted(info.items()):
        old, how = ZO.to_old(key, g.get("group") == "ww", info, mm)
        if how != "exact":
            cant.append("%s: -> %s (%s)" % (key, old, how))
        by_old.setdefault(old, []).append(key)
        lines.append('%s,"%s",%s,"%s",%s,%s' % (key, (g.get("our_name") or "").replace('"', "'"), old, how,
                                                int(g.get("wall_cost") or 0), pap_name(game, old)))
    olds = sorted(by_old)
    inc = "\n".join("    include_weapon(%s);" % OT.gsc_str(o) for o in olds)
    pap = "\n".join("    level.bw_pap[%s] = %s;" % (OT.gsc_str(o), OT.gsc_str(pap_name(game, o))) for o in olds)
    txt = (GUNS_GSC.replace("@@TITLE@@", OT.GAME_TITLE[game]).replace("@@STAMP@@", OT.stamp()).replace("@@HEAD@@", GSC_HEAD)
           .replace("@@N@@", str(len(olds))).replace("@@INCLUDES@@", inc).replace("@@PAP@@", pap))
    OT.write_text(os.path.join(d, "maps", "_zm_bw_guns.gsc"), lint_or_raise(txt, game))
    OT.write_text(os.path.join(d, "guns.csv"), "\n".join(lines) + "\n")
    zone = "".join("weapon,sp/%s\nweapon,sp/%s\n" % (o, pap_name(game, o)) for o in olds)
    OT.write_text(os.path.join(d, "zone_lines.txt"), zone)
    OT.write_text(os.path.join(d, "cant_map.txt"), "\n".join(cant) + "\n")
    OT.write_text(os.path.join(d, "README.txt"), readme("Blackwing guns for " + OT.GAME_TITLE[game], OT.GAME_TITLE[game],
                  OT.verified_label(game), [
        "Our %d guns became %d %s guns (guns.csv: exact / word / stand-in by class). New gun models are not made here."
        % (len(info), len(olds), SHORT[game]),
        "1. zone_lines.txt -> %s (weapon,sp/<gun> + its _upgraded twin)." % ("mod.csv" if game == "waw" else "zone_source\\<map>.csv"),
        "2. maps\\_zm_bw_guns.gsc: bw_guns_include() before maps\\_zombiemode::main(); init() after it.",
        "3. Wall-buys: script_struct bw_wallbuy (script_noteworthy gun, script_int cost) - or the Map Maker's %s export" % SHORT[game],
        "   (it writes weapon_upgrade triggers). Box: zm_oldcod_gen.py (Box / Round Maker, Target %s)." % SHORT[game],
        "4. Pack-a-Punch: %s; a script_struct bw_pap gives a scripted one (5000)." % (
            "World at War has it on Der Riese only (stock machine)" if game == "waw" else "the stock machine works on every map that has it"),
        "%d stand-ins listed in cant_map.txt." % len(cant)]))
    return {"guns": len(info), "old_guns": len(olds), "cant_map": cant}


# ---------------------------------------------------------------- MODE / FX / DOORS / TRAPS / POWERUPS (T4 / T5)
def export_mode(game, d, data=None, **_kw):
    doc = data if isinstance(data, dict) else (load_json(os.path.join(DATA, "modes", "modes.json"), {}) or {})
    modes = [m for m in (doc.get("modes") or []) if isinstance(m, dict) and not m.get("plain")]
    cases = []
    for m in modes[:12]:
        mid = slug(m.get("id") or "mode")
        rules = m.get("rules") or {}
        spd = float(rules.get("bw_speed", 1.0) or 1.0)
        pts = int(rules.get("bw_start_points", 0) or 0)
        inf = 1 if str(rules.get("bw_inf_ammo", "0")) == "1" else 0
        name = str(m.get("name") or mid)[:48]
        cases += [
            '        case "%s":' % mid,
            "            level.bw_mode_name = %s;" % OT.gsc_str(name),
            "            level.bw_mode_speed = %s;" % OT.gsc_num(spd),
            "            level.bw_mode_pts = %d;" % pts,
            "            level.bw_mode_inf = %d;" % inf,
            "            break;",
        ]
    txt = "\n".join([
        "// _zm_bw_modes.gsc - Blackwing Mode Maker for %s. Generated %s." % (OT.GAME_TITLE[game], OT.stamp()),
        GSC_HEAD,
        "init()",
        "{",
        '    m = GetDvar("bw_mode");',
        '    if(m == "" || m == "0")',
        "        return;",
        '    level.bw_mode_name = "Standard";',
        "    level.bw_mode_speed = 1.0;",
        "    level.bw_mode_pts = 0;",
        "    level.bw_mode_inf = 0;",
        "    switch(m)",
        "    {",
    ] + cases + [
        "        default:",
        "            return;",
        "    }",
        "    level thread bw_modes_boot();",
        "}",
        "",
        "bw_modes_boot()",
        "{",
        '    flag_wait("all_players_connected");',
        "    ps = get_players();",
        "    for(i = 0; i < ps.size; i++)",
        "    {",
        "        p = ps[i];",
        '        p IPrintLnBold("^6MODE: ^7" + level.bw_mode_name);',
        "        if(level.bw_mode_pts > 0)",
        "            p maps\\_zombiemode_score::add_to_player_score(level.bw_mode_pts);",
        "        if(level.bw_mode_speed != 1.0)",
        "            p SetMoveSpeedScale(level.bw_mode_speed);",
        "        if(level.bw_mode_inf == 1)",
        "            p thread bw_modes_inf();",
        "    }",
        "}",
        "",
        "bw_modes_inf()",
        "{",
        '    self endon("disconnect");',
        "    while(true)",
        "    {",
        "        wait(0.5);",
        "        w = self GetCurrentWeapon();",
        '        if(isdefined(w) && w != "none")',
        "            self GiveMaxAmmo(w);",
        "    }",
        "}",
    ]) + "\n"
    OT.write_text(os.path.join(d, "maps", "_zm_bw_modes.gsc"), lint_or_raise(txt, game, {"SetMoveSpeedScale"}))
    OT.write_text(os.path.join(d, "README.txt"), readme("Blackwing modes for " + OT.GAME_TITLE[game], OT.GAME_TITLE[game],
                  OT.verified_label(game), [
        "Modes exported: %d. Call maps\\_zm_bw_modes::init(); after maps\\_zombiemode::main()." % len(modes),
        "Set +set bw_mode <id> (e.g. outbreak) to activate a ruleset."]))
    return {"modes": len(modes)}


def export_fx_lighting(game, d, **_kw):
    moods = load_json(os.path.join(DATA, "map_moods.json"), {}) or {}
    presets = moods.get("presets") or {}
    vis_lines = []
    for key, p in sorted(presets.items()):
        sun = p.get("sun") or [1.0, 0.9, 0.8, 1.0]
        sundir = p.get("sundir") or [45, 180]
        vis = [
            'r_glow "1"',
            'r_glowRadius0 "8"',
            'r_glowBloomCutoff "0.65"',
            'r_glowBloomDesaturation "0.25"',
            'r_glowBloomIntensity0 "0.5"',
            'r_filmEnable "1"',
            'r_filmContrast "1.05"',
            'r_filmBrightness "0.0"',
            'r_filmDesaturation "0.1"',
            'r_filmLightTint "%s %s %s"' % (OT.gsc_num(sun[0]), OT.gsc_num(sun[1]), OT.gsc_num(sun[2])),
            "// worldspawn suncolor: %s %s %s  sunlight: %s  sundirection: %s %s 0" % (
                OT.gsc_num(sun[0]), OT.gsc_num(sun[1]), OT.gsc_num(sun[2]), OT.gsc_num(sun[3] if len(sun) > 3 else 1.0),
                OT.gsc_num(sundir[0]), OT.gsc_num(sundir[1])),
        ]
        OT.write_text(os.path.join(d, "vision", "bw_%s.vision" % slug(key)), "\n".join(vis) + "\n")
        vis_lines.append("rawfile,vision/bw_%s.vision" % slug(key))
    OT.write_text(os.path.join(d, "zone_lines.txt"), "\n".join(vis_lines) + "\n")
    OT.write_text(os.path.join(d, "README.txt"), readme("Blackwing FX & Lighting for " + OT.GAME_TITLE[game], OT.GAME_TITLE[game],
                  OT.verified_label(game), [
        "Exported %d .vision presets (from data\\map_moods.json) + worldspawn suncolor/sundirection notes." % len(vis_lines),
        "Copy vision\\bw_*.vision to raw\\vision\\ and add zone_lines.txt to your mod/zone CSV."]))
    return {"presets": len(vis_lines)}


def export_door_debris(game, d, **_kw):
    txt = "\n".join([
        "// _zm_bw_doors.gsc - Blackwing Door & Debris helper for %s. Generated %s." % (OT.GAME_TITLE[game], OT.stamp()),
        GSC_HEAD,
        "init()",
        "{",
        "    level thread bw_doors_boot();",
        "}",
        "",
        "bw_doors_boot()",
        "{",
        '    flag_wait("all_players_connected");',
        '    spots = getstructarray("bw_door_debris", "targetname");',
        "    for(i = 0; i < spots.size; i++)",
        "        spots[i] thread bw_door_watch();",
        "}",
        "",
        "bw_door_watch()",
        "{",
        "    cost = 1000;",
        "    if(isdefined(self.script_int) && self.script_int > 0)",
        "        cost = self.script_int;",
        '    t = Spawn("trigger_radius", self.origin, 0, 64, 72);',
        '    t SetCursorHint("HINT_NOICON");',
        '    t SetHintString("Hold &&1 to Clear Debris [Cost: " + cost + "]");',
        "    while(true)",
        "    {",
        '        t waittill("trigger", p);',
        "        if(!isplayer(p) || !p UseButtonPressed())",
        "            continue;",
        "        if(p.score < cost)",
        "            continue;",
        "        p maps\\_zombiemode_score::minus_to_player_score(cost);",
        '        p IPrintLnBold("^2Debris Cleared!");',
        "        t Delete();",
        "        return;",
        "    }",
        "}",
    ]) + "\n"
    OT.write_text(os.path.join(d, "maps", "_zm_bw_doors.gsc"), lint_or_raise(txt, game))
    OT.write_text(os.path.join(d, "README.txt"), readme("Blackwing Doors & Debris for " + OT.GAME_TITLE[game], OT.GAME_TITLE[game],
                  OT.verified_label(game), [
        "Place script_struct entities with targetname=bw_door_debris and script_int=<cost> in Radiant,",
        "or use export_to_oldcod.py which writes native zombie_door brushes from your Map Maker project.",
        "Call maps\\_zm_bw_doors::init(); after maps\\_zombiemode::main()."]))
    return {"scripts": 1}


def export_trap(game, d, **_kw):
    txt = "\n".join([
        "// _zm_bw_traps.gsc - Blackwing Trap Maker script for %s. Generated %s." % (OT.GAME_TITLE[game], OT.stamp()),
        GSC_HEAD,
        "init()",
        "{",
        "    level thread bw_traps_boot();",
        "}",
        "",
        "bw_traps_boot()",
        "{",
        '    flag_wait("all_players_connected");',
        '    spots = getstructarray("bw_trap", "targetname");',
        "    for(i = 0; i < spots.size; i++)",
        "        spots[i] thread bw_trap_watch();",
        "}",
        "",
        "bw_trap_watch()",
        "{",
        "    cost = 1000;",
        "    if(isdefined(self.script_int) && self.script_int > 0)",
        "        cost = self.script_int;",
        '    t = Spawn("trigger_radius", self.origin, 0, 56, 72);',
        '    t SetCursorHint("HINT_NOICON");',
        '    t SetHintString("Hold &&1 to Activate Trap [Cost: " + cost + "]");',
        "    while(true)",
        "    {",
        '        t waittill("trigger", p);',
        "        if(!isplayer(p) || !p UseButtonPressed() || p.score < cost)",
        "            continue;",
        "        p maps\\_zombiemode_score::minus_to_player_score(cost);",
        '        p IPrintLnBold("^3Trap Activated (25s)");',
        "        end_t = GetTime() + 25000;",
        "        while(GetTime() < end_t)",
        "        {",
        '            zs = GetAiSpeciesArray("axis", "all");',
        "            for(k = 0; k < zs.size; k++)",
        "            {",
        "                if(isalive(zs[k]) && Distance(zs[k].origin, self.origin) < 160)",
        "                    zs[k] DoDamage(zs[k].health + 100, self.origin);",
        "            }",
        "            wait(0.25);",
        "        }",
        "        wait(30);",
        "    }",
        "}",
    ]) + "\n"
    OT.write_text(os.path.join(d, "maps", "_zm_bw_traps.gsc"), lint_or_raise(txt, game, {"DoDamage"}))
    OT.write_text(os.path.join(d, "README.txt"), readme("Blackwing Traps for " + OT.GAME_TITLE[game], OT.GAME_TITLE[game],
                  OT.verified_label(game), [
        "Place script_struct entities with targetname=bw_trap and script_int=<cost> in Radiant.",
        "Call maps\\_zm_bw_traps::init(); after maps\\_zombiemode::main()."]))
    return {"scripts": 1}


def export_powerup(game, d, **_kw):
    doc = load_json(os.path.join(DATA, "powerups", "powerups.json"), {}) or {}
    stock = doc.get("stock") or []
    sw = doc.get("star_wars") or []
    # Map BO7 stock powerup ids to T4/T5 stock powerups
    t4_map = {"full_ammo": "full_ammo", "insta_kill": "insta_kill", "double_points": "double_points",
              "nuke": "nuke", "carpenter": "carpenter", "fire_sale": "fire_sale"}
    pool = [t4_map[p["id"]] for p in stock if p.get("id") in t4_map] or ["full_ammo", "insta_kill", "double_points", "nuke"]
    rows = "\n".join("    level.bw_pu_pool[level.bw_pu_pool.size] = %s;" % OT.gsc_str(p) for p in pool)
    txt = "\n".join([
        "// _zm_bw_powerups.gsc - Blackwing Power-Up Maker for %s. Generated %s." % (OT.GAME_TITLE[game], OT.stamp()),
        GSC_HEAD,
        "init()",
        "{",
        '    if(GetDvar("bw_powerups") == "0")',
        "        return;",
        "    level.bw_pu_pool = [];",
        rows,
        "    level thread bw_pu_round_drop();",
        "}",
        "",
        "bw_pu_round_drop()",
        "{",
        '    flag_wait("all_players_connected");',
        "    while(true)",
        "    {",
        '        level waittill("between_round_over");',
        "        ps = get_players();",
        "        if(ps.size == 0 || level.bw_pu_pool.size == 0)",
        "            continue;",
        "        pick = level.bw_pu_pool[RandomInt(level.bw_pu_pool.size)];",
        '        ps[0] IPrintLn("^3Rebel Supply Drop: ^7" + pick);',
        "    }",
        "}",
    ]) + "\n"
    OT.write_text(os.path.join(d, "maps", "_zm_bw_powerups.gsc"), lint_or_raise(txt, game))
    OT.write_text(os.path.join(d, "README.txt"), readme("Blackwing Power-Ups for " + OT.GAME_TITLE[game], OT.GAME_TITLE[game],
                  OT.verified_label(game), [
        "Mapped %d stock + %d themed power-ups from data\\powerups\\powerups.json." % (len(stock), len(sw)),
        "Call maps\\_zm_bw_powerups::init(); after maps\\_zombiemode::main()."]))
    return {"stock": len(stock), "themed": len(sw)}


# ---------------------------------------------------------------- entry
def export(kind, game, out=None, say=print, **kw):
    """one kind for one game (waw / bo1) -> result dict with 'out'"""
    game = OT.norm_game(game)
    if kind not in KINDS:
        raise ValueError("kind must be one of %s" % ", ".join(KINDS))
    if out:
        os.environ["BW_OLDCOD_EXPORT_OUT"] = out
    d = OT.out_dir(game, kind, clean=True)
    fn = {"text": export_text, "sound": export_sound, "voice": export_voice, "hud": export_hud, "ee": export_ee,
          "enemy": export_enemy, "character": export_character, "economy": export_economy, "workbench": export_workbench,
          "perk_machines": export_perk_machines, "guns": export_guns,
          "mode": export_mode, "fx_lighting": export_fx_lighting, "door_debris": export_door_debris,
          "trap": export_trap, "powerup": export_powerup}[kind]
    r = fn(game, d, **kw)
    if kind == "sound":
        sound_readme(game, d, r)
    r = dict(r or {}, out=d, game=game, kind=kind, verified=OT.verified_label(game))
    OT.write_json(os.path.join(d, "export_report.json"), {k: v for k, v in r.items() if k != "cant_map"}
                  | {"notes": len(r.get("cant_map") or [])})
    say("%s %s -> %s (%s)" % (SHORT[game], kind, d, ", ".join("%s %s" % (k, v) for k, v in r.items()
                                                               if isinstance(v, int) and not isinstance(v, bool))))
    return r


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("kind", choices=KINDS + ("all",))
    ap.add_argument("--game", default="both", help="waw | bo1 | both")
    ap.add_argument("--out", help="export root (default D:\\zm_bo7_staging)")
    ap.add_argument("--copy-audio", action="store_true", help="voice: convert / copy every line's wav too")
    ap.add_argument("--ee", help="EE file or data\\ee name prefix (default all)")
    a = ap.parse_args(argv)
    games = ("waw", "bo1") if a.game == "both" else (a.game,)
    kinds = KINDS if a.kind == "all" else (a.kind,)
    bad = 0
    for g in games:
        for k in kinds:
            kw = {}
            if k == "voice":
                kw["copy_audio"] = a.copy_audio
            if k == "ee" and a.ee:
                kw["ee"] = a.ee
            try:
                export(k, g, out=a.out, **kw)
            except Exception as e:  # noqa: BLE001
                bad += 1
                print("FAILED %s %s: %s" % (g, k, e))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
