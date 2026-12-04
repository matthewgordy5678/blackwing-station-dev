r"""sound_bo3_export.py - the Sound Maker's "Target: BO3" output (12-01, claude-bo3-hud-snd-wpn).

Every Sound Maker slot that has a source file (data\sounds\sounds.json) becomes a Black Ops III sound alias in the
owner's own format (his sound\aliases\zm_outbreak_aliases_*.csv: the full T7 column header, 2D Template UIN_MOD,
VolMin / VolMax 85, FileSpec <folder>\<file>.wav under sound_assets), plus the .szc Sources entry to add to his
sound\zoneconfig\<map>.szc and a small GSC that plays the slots on the BO3 events.

Audio: a .wav source with no edits is copied byte for byte; anything else (ogg / mp3 / edits: volume, trim, fade,
normalize) is made with ffmpeg as 48 kHz 16-bit PCM .wav. No ffmpeg -> that slot is listed as "needs convert".
The BO7 hash "replace" slots (menu music) have no BO3 twin: they get an alias too, wire it where you want it.
Limits (memory sound-zone-budget): about 4,096 rows per alias .csv - files are split at 4,000 rows; 6,057 rows in
one map loaded fine. tools\sound_budget.py bo3 <csv...> checks a set.

Out: D:\zm_bo7_staging\bo3_export\sound\  (BW_BO3_EXPORT_OUT moves it)
  sound_assets\blackwing\<alias>.wav
  sound\aliases\blackwing_sounds.csv   (blackwing_sounds_2.csv ... past 4,000 rows)
  sound\zoneconfig\blackwing_sounds_szc_sources.json  (the "Sources" entries to paste into the map's .szc)
  scripts\zm\zm_blackwing_sounds_bo3.gsc
  slots.json  README.txt
Offline only: never runs the BO3 linker, never writes the owner's BO3 project, never touches Kronos.

  py -3.12 tools\sound_bo3_export.py [--slots a,b] [--out DIR] [--no-convert]
"""
import argparse
import csv
import io
import json
import os
import shutil
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import bo3_target as T  # noqa: E402

REPO = T.REPO
SOUNDS_JSON = os.path.join(REPO, "data", "sounds", "sounds.json")
FOLDER = "blackwing"
CSV_NAME = "blackwing_sounds"
ROWS_PER_CSV = 4000
NOWIN = getattr(subprocess, "CREATE_NO_WINDOW", 0)
# the owner's alias header (sound\aliases\zm_outbreak_aliases_rc.csv, 12-01); read live when his project is there
HEADER = ("Name,Behavior,Storage,FileSpec,FileSpecSustain,FileSpecRelease,Template,Loadspec,Secondary,SustainAlias,"
          "ReleaseAlias,Bus,VolumeGroup,DuckGroup,Duck,ReverbSend,CenterSend,VolMin,VolMax,DistMin,DistMaxDry,DistMaxWet,"
          "DryMinCurve,DryMaxCurve,WetMinCurve,WetMaxCurve,LimitCount,LimitType,EntityLimitCount,EntityLimitType,PitchMin,"
          "PitchMax,PriorityMin,PriorityMax,PriorityThresholdMin,PriorityThresholdMax,AmplitudePriority,PanType,Pan,Futz,"
          "Looping,RandomizeType,Probability,StartDelay,EnvelopMin,EnvelopMax,EnvelopPercent,OcclusionLevel,IsBig,"
          "DistanceLpf,FluxType,FluxTime,Subtitle,Doppler,ContextType,ContextValue,ContextType1,ContextValue1,ContextType2,"
          "ContextValue2,ContextType3,ContextValue3,Timescale,IsMusic,IsCinematic,FadeIn,FadeOut,Pauseable,StopOnEntDeath,"
          "Compression,StopOnPlay,DopplerScale,FutzPatch,VoiceLimit,IgnoreMaxDist,NeverPlayTwice,ContinuousPan,FileSource,"
          "FileSourceSustain,FileSourceRelease,FileTarget,FileTargetSustain,FileTargetRelease,Platform,Language,"
          "OutputDevices,PlatformMask,WiiUMono,StopAlias,DistanceLpfMin,DistanceLpfMax,FacialAnimationName,"
          "RestartContextLoops,SilentInCPZ,ContextFailsafe,GPAD,GPADOnly,MuteVoice,MuteMusic,RowSourceFileName,"
          "RowSourceShortName,RowSourceLineNumber").split(",")
TEMPLATE_2D = "UIN_MOD"      # the owner's 2D template (every zm_outbreak_aliases_*.csv voice row)
VOLUME = "85"
AUTO_HOOKS = {"round_start": "start_of_round", "round_end": "end_of_round", "game_over": "end_game"}


def owner_header():
    p = os.path.join(T.bo3_project(), "sound", "aliases", "zm_outbreak_aliases_rc.csv")
    try:
        with open(p, encoding="utf-8-sig") as fh:
            h = fh.readline().strip().split(",")
        if h and h[0] == "Name" and "FileSpec" in h and "Template" in h:
            return h
    except OSError:
        pass
    return list(HEADER)


def load_slots(path=SOUNDS_JSON):
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def alias_of(slot):
    return slot.get("alias") or ("bw_snd_" + slot["id"])


def needs_edit(ed):
    ed = ed or {}
    return bool(ed.get("volume_db") or ed.get("trim_start") or ed.get("trim_len") or ed.get("fade_out") or ed.get("normalize"))


def ffmpeg():
    try:
        import voice_maker_core as V
        return V.ffmpeg_exe()
    except Exception:
        return shutil.which("ffmpeg")


def make_wav(src, dst, ed, ff):
    """-> (how, problem). Copy a plain .wav; else ffmpeg to 48 kHz 16-bit PCM with the slot's edits."""
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    if src.lower().endswith(".wav") and not needs_edit(ed):
        shutil.copyfile(src, dst)
        return "copied", ""
    if not ff:
        return "", "needs convert (no ffmpeg): " + src
    ed = ed or {}
    cmd = [ff, "-v", "error", "-y"]
    if ed.get("trim_start"):
        cmd += ["-ss", "%g" % float(ed["trim_start"])]
    if ed.get("trim_len"):
        cmd += ["-t", "%g" % float(ed["trim_len"])]
    cmd += ["-i", src]
    af = []
    if ed.get("volume_db"):
        af.append("volume=%gdB" % float(ed["volume_db"]))
    if ed.get("normalize"):
        af.append("loudnorm")
    if ed.get("fade_out") and ed.get("trim_len"):
        fo = float(ed["fade_out"])
        af.append("afade=t=out:st=%g:d=%g" % (max(0.0, float(ed["trim_len"]) - fo), fo))
    if af:
        cmd += ["-af", ",".join(af)]
    cmd += ["-ar", "48000", "-c:a", "pcm_s16le", dst]
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=300, creationflags=NOWIN)
    except (OSError, subprocess.SubprocessError) as e:
        return "", "ffmpeg failed: %s" % e
    if r.returncode != 0 or not os.path.isfile(dst):
        return "", "ffmpeg failed: %s" % (r.stderr or "").strip()[:300]
    return "converted", ""


def alias_row(header, alias, slot):
    row = {h: "" for h in header}
    row["Name"] = alias
    row["FileSpec"] = "%s\\%s.wav" % (FOLDER, alias)
    row["Template"] = TEMPLATE_2D
    row["VolMin"] = VOLUME
    row["VolMax"] = VOLUME
    if slot.get("kind") == "music" and "IsMusic" in row:
        row["IsMusic"] = "yes"
    return [row[h] for h in header]


def csv_text(header, rows):
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\r\n")
    w.writerow(header)
    w.writerows(rows)
    return buf.getvalue()


def gsc_text(done):
    by_hook = {}
    for s in done:
        by_hook.setdefault(s["hook"] or "", []).append(s)
    lines = [
        "// scripts/zm/zm_blackwing_sounds_bo3.gsc - Blackwing Sound Maker, Target: BO3 (%s)." % T.stamp(),
        "// Plays our sound slots (sound\\aliases\\%s.csv) on BO3 events. Round start / end and game over wait on the" % CSV_NAME,
        "// stock level notifies; every other slot plays on  level notify( \"bw_snd_play\", \"<slot id>\" );  or by calling",
        "// zm_blackwing_sounds_bo3::play( \"<slot id>\", player ) from the perk / box / PaP / power-up script (not wired here:",
        "// those notifies differ per map - see README.txt).",
        "#using scripts\\codescripts\\struct;",
        "#using scripts\\shared\\system_shared;",
        "",
        "#insert scripts\\shared\\shared.gsh;",
        "",
        "#namespace zm_blackwing_sounds_bo3;",
        "",
        "REGISTER_SYSTEM_EX( \"zm_blackwing_sounds_bo3\", &__init__, undefined, undefined )",
        "",
        "function __init__()",
        "{",
        "    level.bw_snd_alias = [];",
        "    level.bw_snd_to = [];",
    ]
    for s in done:
        lines.append("    level.bw_snd_alias[\"%s\"] = \"%s\";" % (s["id"], s["alias"]))
        lines.append("    level.bw_snd_to[\"%s\"] = \"%s\";" % (s["id"], s.get("to") or "all"))
    for hook, note in AUTO_HOOKS.items():
        for s in by_hook.get(hook, []):
            lines.append("    level thread bw_on_level_notify( \"%s\", \"%s\" );" % (note, s["id"]))
    lines += [
        "    level thread bw_on_play_notify();",
        "}",
        "",
        "function play( slot, player )",
        "{",
        "    if ( !isdefined( level.bw_snd_alias[slot] ) )",
        "        return;",
        "    if ( isdefined( player ) && level.bw_snd_to[slot] == \"self\" )",
        "    {",
        "        player PlayLocalSound( level.bw_snd_alias[slot] );",
        "        return;",
        "    }",
        "    foreach ( p in GetPlayers() )",
        "        p PlayLocalSound( level.bw_snd_alias[slot] );",
        "}",
        "",
        "function bw_on_level_notify( note, slot )",
        "{",
        "    if ( note != \"end_game\" )",
        "        level endon( \"end_game\" );",
        "    while ( true )",
        "    {",
        "        level waittill( note );",
        "        play( slot );",
        "        if ( note == \"end_game\" )",
        "            return;",
        "    }",
        "}",
        "",
        "function bw_on_play_notify()",
        "{",
        "    while ( true )",
        "    {",
        "        level waittill( \"bw_snd_play\", slot, player );",
        "        play( slot, player );",
        "    }",
        "}",
        "",
    ]
    return "\n".join(lines)


def export(out=None, only=None, convert=True, sounds_json=SOUNDS_JSON, say=print):
    if out:
        os.environ["BW_BO3_EXPORT_OUT"] = out
    data = load_slots(sounds_json)
    d = T.out_dir("sound")
    header = owner_header()
    ff = ffmpeg() if convert else None
    rows, done, skipped, problems = [], [], [], []
    for slot in data.get("slots", []):
        if only and slot["id"] not in only:
            continue
        src = slot.get("source") or ""
        if not src:
            skipped.append({"id": slot["id"], "why": "no source file set"})
            continue
        if not os.path.isfile(src):
            skipped.append({"id": slot["id"], "why": "source missing: " + src})
            continue
        alias = alias_of(slot)
        dst = os.path.join(d, "sound_assets", FOLDER, alias + ".wav")
        how, prob = make_wav(src, dst, slot.get("edit"), ff)
        if prob:
            problems.append({"id": slot["id"], "problem": prob})
            continue
        rows.append(alias_row(header, alias, slot))
        done.append({"id": slot["id"], "alias": alias, "kind": slot.get("kind"), "mode": slot.get("mode"),
                     "hook": slot.get("hook") or ("replace" if slot.get("mode") == "replace" else ""),
                     "to": slot.get("to") or "all", "match": slot.get("match", ""), "how": how,
                     "file": "sound_assets\\%s\\%s.wav" % (FOLDER, alias), "source": src})
    csvs = []
    for i in range(0, max(1, len(rows)), ROWS_PER_CSV):
        part = rows[i:i + ROWS_PER_CSV]
        name = CSV_NAME if i == 0 else "%s_%d" % (CSV_NAME, i // ROWS_PER_CSV + 1)
        p = T.write_text(os.path.join(d, "sound", "aliases", name + ".csv"), csv_text(header, part))
        csvs.append({"name": name, "file": p, "rows": len(part)})
    sources = [{"Type": "ALIAS", "Name": c["name"], "Filename": c["name"] + ".csv", "Specs": []} for c in csvs]
    T.write_json(os.path.join(d, "sound", "zoneconfig", "blackwing_sounds_szc_sources.json"), sources)
    T.write_text(os.path.join(d, "scripts", "zm", "zm_blackwing_sounds_bo3.gsc"), gsc_text(done))
    T.write_json(os.path.join(d, "slots.json"), {"exported": done, "skipped": skipped, "problems": problems, "csv": csvs})
    budget = None
    try:
        import sound_budget
        budget = sound_budget.bo3_alias_check([c["file"] for c in csvs])
    except Exception as e:
        budget = {"verdict": "?", "error": str(e)}
    wire = [s for s in done if s["hook"] not in AUTO_HOOKS and s["hook"] != "notify"]
    T.write_text(os.path.join(d, "README.txt"), T.readme("Blackwing sounds for Black Ops III", [
        "Sound Maker slots as BO3 aliases (owner format: full T7 header, Template %s, volume %s). Nothing was copied" % (TEMPLATE_2D, VOLUME),
        "into the BO3 project by the tool.",
        "",
        "1. Copy sound_assets\\%s\\ into the mod's sound_assets\\ (FileSpec is %s\\<alias>.wav)." % (FOLDER, FOLDER),
        "2. Copy sound\\aliases\\*.csv into the mod's sound\\aliases\\.",
        "3. Paste the entries of sound\\zoneconfig\\blackwing_sounds_szc_sources.json into the \"Sources\" list of",
        "   sound\\zoneconfig\\<map>.szc (the owner's zm_battlefront_outbreak.szc has the same ALIAS entries).",
        "4. Zone: the map's existing  sound,<map>  line already carries the .szc; nothing else to add.",
        "5. Optional: scripts\\zm\\zm_blackwing_sounds_bo3.gsc  (#using it + add  scriptparsetree,scripts/zm/zm_blackwing_sounds_bo3.gsc).",
        "   Round start / round end / game over play by themselves; others: level notify( \"bw_snd_play\", \"<slot id>\", player );",
        "",
        "Exported %d slots, %d alias rows in %d csv; skipped %d (no source), problems %d." % (len(done), len(rows), len(csvs), len(skipped), len(problems)),
        "Alias budget: %s" % (budget or {}).get("text", (budget or {}).get("verdict", "?")),
    ] + ["Wire yourself (%s hook): %s -> alias %s%s" % (s["hook"], s["id"], s["alias"], (" (match %s)" % s["match"]) if s["match"] else "")
         for s in wire] + ["PROBLEM %s: %s" % (p["id"], p["problem"]) for p in problems] + [
        "", "Voice lines: our BO3 voices already live in the owner's own alias csvs (the Voice Maker took them FROM BO3), so",
        "they are not exported again here."]))
    say("BO3 sound export -> %s (%d aliases, %d skipped, %d problems)" % (d, len(rows), len(skipped), len(problems)))
    return {"out": d, "aliases": len(rows), "csv": csvs, "skipped": len(skipped), "problems": problems,
            "budget": budget, "exported": done}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--slots", help="comma list of slot ids (default: every slot with a source)")
    ap.add_argument("--out", help="export root (default D:\\zm_bo7_staging\\bo3_export)")
    ap.add_argument("--no-convert", action="store_true", help="copy plain .wav only, list the rest")
    ap.add_argument("--sounds-json", default=SOUNDS_JSON)
    a = ap.parse_args(argv)
    only = set(a.slots.split(",")) if a.slots else None
    r = export(a.out, only, not a.no_convert, a.sounds_json)
    print("RESULT " + json.dumps({k: v for k, v in r.items() if k != "exported"}))
    return 0 if not r["problems"] else 1


if __name__ == "__main__":
    sys.exit(main())
