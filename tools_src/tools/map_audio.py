"""Blackwing MAP AUDIO (main pc helper 11-30): our imported BO7 maps play their own music + ambience while they are live.

How Kronos plays mod audio (learned from sound_maker_core.py / voice_maker_core.py and poi_reg.log):
  * a file  kronos\\Assets\\Audio\\<any folder>\\<alias>.ogg  is registered at game start as sound FNV-1a64(alias)
    (log line "audio: bw_voice_test_luke -> 9af298fc9a928296 ...");  hash_<hex>.ogg REPLACES a stock BO7 sound instead.
  * format = Ogg Opus 48 kHz, 20 ms frames (music stereo 96k, short sounds mono 64k) - what Kronos already loads.
  * GSC plays it by name: player playsoundtoplayer("<alias>", player)  (zm_blackwing_sounds.gsc).  New aliases carry no
    loop flag, so the ambience loops by RE-PLAYING the clip every (length - 0.5 s); each clip fades 0.5 s in and out, so
    the overlap is a crossfade.  player stopsounds() stops it (modtools.gsc uses the same call).

Sources (all publishable):  music = Kevin MacLeod (incompetech.com) CC BY 4.0 tracks the BO3 maps already use (jukebox +
hidden songs; credit line in README).  Ambience = our own, synthesised here with ffmpeg (no game audio).  No Treyarch audio
is used, so the Giant packs are NOT local-only.

    py -3.12 map_audio.py build  [out_dir]          -> <out>\\bw_imp_audio\\*.ogg + manifest.json  (needs ffmpeg)
    py -3.12 map_audio.py gsc    [out.gsc]           -> the audio block alone (for a compile check)
    py -3.12 map_audio.py gate   [folder]            -> sound budget check of the built .ogg (exit 2 = WILL CRASH)
    py -3.12 map_audio.py stage  [live bundle dir]   -> D:\\zm_bo7_staging\\mods\\blackwing_import_maps_v5_audio
                                                        (= live bundle sources + the audio block in its smallest part)
map_import.py build_bundle() appends the same block automatically when this file is next to it.
Kronos GSC rules: no literal 0 (int("0")), state on level fields only, no arrays, no cross-file calls.
"""
import json
import os
import shutil
import subprocess
import sys

TOOLS = os.path.dirname(os.path.abspath(__file__))
FOLDER = "bw_imp_audio"          # kronos\Assets\Audio\bw_imp_audio
STAGE_ROOT = r"D:\zm_bo7_staging"
JUKE = os.path.join(os.path.expanduser("~"), "Desktop", "zm_battlefront_outbreak", "zm_battlefront_outbreak",
                    "community_assets", "wetegg_jukebox", "sound_assets", "jukeboxsongs")
CREDIT = "Kevin MacLeod (incompetech.com), licensed under Creative Commons: By Attribution 4.0"


def audio_gate(folder, log=print, warn_only=False, base=None):
    """12-01 sound gate (idea from Muse's map_audio_gate): this pack crashed BO7 at startup (heap corruption,
    12-01 01:15). build() and stage() now run sound_budget.check() on the built .ogg files: WILL CRASH = refuse
    (SystemExit) unless warn_only, RISKY = loud warning, and sound_budget.plan() prints what would fit.
    Returns the check dict (+ "fitting"); verdict UNKNOWN when sound_budget.py can't be loaded (never a silent pass)."""
    try:
        if TOOLS not in sys.path:
            sys.path.insert(0, TOOLS)
        import sound_budget
    except Exception as ex:  # noqa: BLE001
        log("SOUND GATE: UNKNOWN - tools/sound_budget.py could not be loaded (%s); budget NOT checked. "
            "Do not install this audio until the meter says SAFE." % ex)
        return {"verdict": "UNKNOWN", "refuse": False}
    base = base or sound_budget.scan(None, log=None)
    r = sound_budget.check([folder], log=log, base=base)
    try:
        r["fitting"] = sound_budget.plan(log=None, base=base)["options"]
    except Exception:  # noqa: BLE001 - the plan is advice only
        r["fitting"] = []
    for o in r["fitting"][:4]:
        log("SOUND GATE: %-46s -> fits %.1f s mono / %.1f s stereo" % (o["option"][:46], o["mono_seconds"],
                                                                        o["stereo_seconds"]))
    r["refuse"] = r["verdict"] == "WILL CRASH" and not warn_only
    if r["verdict"] == "WILL CRASH":
        log("SOUND GATE: WILL CRASH - over the known-crash point (BO7 heap corruption at startup). %s" % (
            "warn-only: NOT refused" if warn_only else "REFUSED: shorten the clips or free audio first"))
    elif r["verdict"] == "RISKY":
        log("SOUND GATE: RISKY - between the known-OK and known-crash points; only a boot test settles it.")
    if r["refuse"]:
        raise SystemExit("SOUND GATE REFUSE: %s would take Kronos audio to %s samples (WILL CRASH); not staged."
                         % (folder, "{:,}".format(r["new_total"])))
    return r

# theme: music (jukebox wav index, title, start s, length s or 0 = whole) + ambience synth (ffmpeg lavfi, mono)
THEMES = {
    "station": {"music": (0, "Space Fighter Loop", 0, 0),
                "amb": "anoisesrc=c=pink:a=0.25:r=48000:d=30,lowpass=f=900,tremolo=f=0.1:d=0.3[n];"
                       "sine=f=55:r=48000:d=30,volume=0.10[s1];sine=f=110:r=48000:d=30,volume=0.05[s2];"
                       "[n][s1][s2]amix=inputs=3:normalize=0"},
    "lava": {"music": (4, "Volatile Reaction", 0, 80),
             "amb": "anoisesrc=c=brown:a=0.7:r=48000:d=30,lowpass=f=260,tremolo=f=0.2:d=0.5[r];"
                    "anoisesrc=c=white:a=0.04:r=48000:d=30,highpass=f=2500,tremolo=f=7:d=0.9[c];"
                    "[r][c]amix=inputs=2:normalize=0"},
    "harvest": {"music": (3, "Heroic Age", 0, 0),
                "amb": "anoisesrc=c=pink:a=0.35:r=48000:d=30,bandpass=f=600:w=500,tremolo=f=0.1:d=0.6[w];"
                       "anoisesrc=c=pink:a=0.06:r=48000:d=30,highpass=f=3000,tremolo=f=0.2:d=0.8[l];"
                       "[w][l]amix=inputs=2:normalize=0"},
    "temple": {"music": (6, "Lightless Dawn", 0, 80),
               "amb": "anoisesrc=c=pink:a=0.18:r=48000:d=30,bandpass=f=400:w=300,tremolo=f=0.1:d=0.4[w];"
                      "sine=f=98:r=48000:d=30,volume=0.05[s1];sine=f=147:r=48000:d=30,volume=0.03[s2];"
                      "[w][s1][s2]amix=inputs=3:normalize=0"},
    "ship": {"music": (1, "Crusade", 0, 80),
             "amb": "anoisesrc=c=pink:a=0.18:r=48000:d=30,highpass=f=200,lowpass=f=1500[n];"
                    "sine=f=60:r=48000:d=30,volume=0.08[s1];sine=f=120:r=48000:d=30,volume=0.05[s2];"
                    "sine=f=180:r=48000:d=30,volume=0.02[s3];[n][s1][s2][s3]amix=inputs=4:normalize=0"},
    "giant": {"music": (5, "Darkling", 0, 80),
              "amb": "anoisesrc=c=brown:a=0.5:r=48000:d=30,lowpass=f=400,tremolo=f=0.1:d=0.6[w];"
                     "sine=f=73:r=48000:d=30,vibrato=f=0.2:d=0.3,volume=0.05[s];[w][s]amix=inputs=2:normalize=0"},
}
PACKS = {  # pack key -> theme
    "imp_harvest_lf_v2": "harvest", "imp_harvest_castle": "harvest",
    "imp_mustafar_m_lf_v2": "lava",
    "imp_naboo_temple_v2": "temple",
    "imp_tantive_lf_v2": "ship",
    "imp_blackwing_ashes_v2": "station",
    "imp_giant_fb_lf": "giant", "imp_giant_farm": "giant", "imp_giant_kowa_v2": "giant",
}
JUKE_FILES = ["Space_Fighter_Loop", "Crusade", "Five_Armies", "Heroic_Age", "Volatile_Reaction", "Darkling",
              "Lightless_Dawn", "Interloper"]  # = tools/jukebox_install.py SONGS (jukesong0..7.wav)


def amb_alias(theme):
    return "bw_imp_amb_" + theme


def mus_alias(theme):
    return "bw_imp_mus_" + theme


def _ff(name):
    p = shutil.which(name)
    if not p:
        raise SystemExit("%s is not installed / not on PATH - stop (no downloads)" % name)
    return p


def probe_ms(path):
    r = subprocess.run([_ff("ffprobe"), "-v", "error", "-show_entries", "format=duration:stream=codec_name,sample_rate,channels",
                        "-of", "json", path], capture_output=True, text=True)
    j = json.loads(r.stdout)
    st = (j.get("streams") or [{}])[0]
    return {"ms": int(float(j["format"]["duration"]) * 1000), "codec": st.get("codec_name"),
            "rate": int(st.get("sample_rate") or 0), "channels": int(st.get("channels") or 0)}


def build(out_root=None, log=print):
    out_root = out_root or os.path.join(STAGE_ROOT, "map_audio")
    od = os.path.join(out_root, FOLDER)
    os.makedirs(od, exist_ok=True)
    ff = _ff("ffmpeg")
    man = {"folder": FOLDER, "format": "Ogg Opus 48 kHz 20 ms; music stereo 96k, ambience mono 64k", "themes": {},
           "packs": PACKS, "credit": CREDIT}
    for th, t in THEMES.items():
        # ambience: 30 s synth, 0.5 s fade in + out (the GSC re-plays it 0.5 s early = crossfade), -26 LUFS
        a = os.path.join(od, amb_alias(th) + ".ogg")
        fc = t["amb"] + ",afade=t=in:d=0.5,afade=t=out:st=29.5:d=0.5,loudnorm=I=-26:TP=-3:LRA=7"
        cmd = [ff, "-hide_banner", "-loglevel", "error", "-y", "-filter_complex", fc, "-t", "30", "-map_metadata", "-1",
               "-c:a", "libopus", "-frame_duration", "20", "-ac", "1", "-ar", "48000", "-b:a", "64k", a]
        r = subprocess.run(cmd, capture_output=True, text=True)
        if r.returncode:
            raise SystemExit("ffmpeg ambience %s: %s" % (th, r.stderr[-500:]))
        # music: a jukebox track (CC BY), trimmed with a 4 s fade when cut, -16 LUFS
        idx, title, ss, ln = t["music"]
        src = os.path.join(JUKE, "jukesong%d.wav" % idx)
        if not os.path.isfile(src):
            raise SystemExit("music source missing: %s" % src)
        m = os.path.join(od, mus_alias(th) + ".ogg")
        cmd = [ff, "-hide_banner", "-loglevel", "error", "-y"]
        if ss:
            cmd += ["-ss", str(ss)]
        if ln:
            cmd += ["-t", str(ln)]
        af = "loudnorm=I=-16:TP=-1.5:LRA=11"
        if ln:
            af = "afade=t=out:st=%d:d=4," % (ln - 4) + af
        cmd += ["-i", src, "-vn", "-map_metadata", "-1", "-af", af, "-c:a", "libopus", "-frame_duration", "20",
                "-ac", "2", "-ar", "48000", "-b:a", "96k", m]
        r = subprocess.run(cmd, capture_output=True, text=True)
        if r.returncode:
            raise SystemExit("ffmpeg music %s: %s" % (th, r.stderr[-500:]))
        pa, pm = probe_ms(a), probe_ms(m)
        man["themes"][th] = {"amb": {"alias": amb_alias(th), "file": os.path.basename(a), "bytes": os.path.getsize(a), **pa},
                             "music": {"alias": mus_alias(th), "file": os.path.basename(m), "bytes": os.path.getsize(m),
                                       "title": title, "source": src, "licence": "CC BY 4.0", **pm}}
        log("%-8s amb %6d B %5d ms %s/%d Hz/%dch | music %-18s %7d B %6d ms" % (th, os.path.getsize(a), pa["ms"], pa["codec"],
            pa["rate"], pa["channels"], title, os.path.getsize(m), pm["ms"]))
    with open(os.path.join(out_root, "manifest.json"), "w", encoding="utf-8", newline="\n") as f:
        json.dump(man, f, indent=1)
    audio_gate(od, log=log)  # 12-01: refuse a pack that would crash BO7 at startup
    return man


def load_manifest(out_root=None):
    p = os.path.join(out_root or os.path.join(STAGE_ROOT, "map_audio"), "manifest.json")
    return json.load(open(p, encoding="utf-8")) if os.path.isfile(p) else None


def gsc_block(keys, man=None):
    """the audio GSC for the bundle packs in keys (only those with a theme). '' when none."""
    man = man or load_manifest()
    keys = [k for k in keys if k in PACKS]
    if not keys:
        return ""
    def ms(th, kind, default):
        try:
            return int(man["themes"][th][kind]["ms"])
        except (TypeError, KeyError):
            return default
    pick = []
    for k in keys:
        th = PACKS[k]
        pick.append(
            '    if (level.bwia_k == "" && isdefined(level.gp_%(k)s_want) && level.gp_%(k)s_want == 1 && '
            'isdefined(level.gp_%(k)s_anchored) && level.gp_%(k)s_anchored == 1)\n'
            '    {\n'
            '        level.bwia_k = "%(k)s";\n'
            '        level.bwia_a = "%(a)s";\n'
            '        level.bwia_ad = %(ad)d;\n'
            '        level.bwia_m = "%(m)s";\n'
            '        level.bwia_md = %(md)d;\n'
            '    }\n' % {"k": k, "a": amb_alias(th), "ad": ms(th, "amb", 30000), "m": mus_alias(th),
                         "md": ms(th, "music", 90000)})
    return (r'''
// ---------------------------------------------------------------- MAP AUDIO (tools/map_audio.py via map_import bundle)
// The live import pack (level.gp_<key>_want 1 = dvar geo_<key> / bw_import_live / store run, and anchored on its host)
// plays its own ambience loop + music to every player: kronos\Assets\Audio\bw_imp_audio\<alias>.ogg (Kronos registers
// FNV-1a64(alias)). Ambience re-plays every (length - 0.5 s) = crossfade; music at the pick and at each round start
// when not still playing. Off switch: dvar bw_imp_audio 0 (created here as 1). Debug: dvar bw_imp_audio_st.
// Packs: ''' + ", ".join(keys) + r'''
autoexec bwia_init()
{
    level thread bwia_main();
}

bwia_main()
{
    while (!isdefined(level.gamemodebundle))
    {
        waitframe();
    }
    wait 3;
    if (getdvar("bw_imp_audio") == "")
    {
        setdvar("bw_imp_audio", "1");
    }
    level.bwia_cur = "";
    level.bwia_ambt = int("0");
    level.bwia_must = int("0");
    level.bwia_rnd = int("0");
    level.bwia_mnow = int("0");
    setdvar("bw_imp_audio_st", "loaded, waiting for a live pack");
    for (;;)
    {
        bwia_pick();
        if (getdvar("bw_imp_audio") == "0")
        {
            level.bwia_k = "";
        }
        if (level.bwia_k != level.bwia_cur)
        {
            if (level.bwia_cur != "")
            {
                bwia_stop();
            }
            level.bwia_cur = level.bwia_k;
            level.bwia_ca = level.bwia_a;
            level.bwia_cad = level.bwia_ad;
            level.bwia_cm = level.bwia_m;
            level.bwia_cmd = level.bwia_md;
            level.bwia_ambt = int("0");
            level.bwia_must = int("0");
            level.bwia_mnow = int("1");
            if (isdefined(level.round_number))
            {
                level.bwia_rnd = level.round_number;
            }
            setdvar("bw_imp_audio_st", "pack '" + level.bwia_cur + "' at " + int(gettime() / 1000) + " s");
        }
        if (level.bwia_cur != "")
        {
            if (gettime() >= level.bwia_ambt)
            {
                bwia_all(level.bwia_ca);
                level.bwia_ambt = gettime() + level.bwia_cad - 500;
            }
            if (isdefined(level.round_number) && level.round_number != level.bwia_rnd)
            {
                level.bwia_rnd = level.round_number;
                level.bwia_mnow = int("1");
            }
            if (level.bwia_mnow == 1)
            {
                level.bwia_mnow = int("0");
                if (gettime() >= level.bwia_must)
                {
                    bwia_all(level.bwia_cm);
                    level.bwia_must = gettime() + level.bwia_cmd + 1000;
                    setdvar("bw_imp_audio_st", "pack '" + level.bwia_cur + "' music " + level.bwia_cm + " at " + int(gettime() / 1000) + " s");
                }
            }
        }
        wait 0.1;
    }
}

bwia_pick()
{
    level.bwia_k = "";
    level.bwia_a = "";
    level.bwia_ad = 30000;
    level.bwia_m = "";
    level.bwia_md = 90000;
''' + "".join(pick) + r'''}

bwia_all(alias)
{
    level.bwia_snd = alias;
    if (!isdefined(level.players) || level.bwia_snd == "")
    {
        return;
    }
    foreach (p in level.players)
    {
        if (isdefined(p) && isplayer(p))
        {
            p playsoundtoplayer(level.bwia_snd, p);
        }
    }
}

bwia_stop()
{
    setdvar("bw_imp_audio_st", "stopped '" + level.bwia_cur + "' at " + int(gettime() / 1000) + " s");
    if (!isdefined(level.players))
    {
        return;
    }
    foreach (p in level.players)
    {
        if (isdefined(p) && isplayer(p))
        {
            p stopsounds();
        }
    }
}
''')


def compile_check(gsc):
    sys.path.insert(0, TOOLS)
    import bo3_room_to_bo7_geo as geo
    return geo.compile_check(gsc)


def stage(live=None, name="maps_v5_audio", log=print):
    """live bundle sources + audio block (in its smallest part) -> <staging>\\mods\\blackwing_import_<name>"""
    live = live or r"C:\BO7 Kronos\cod25\kronos\mods\blackwing_import_maps_v4_tour"
    info = json.load(open(os.path.join(live, "bundle.json"), encoding="utf-8"))
    ad = os.path.join(STAGE_ROOT, "map_audio", FOLDER)
    if os.path.isdir(ad):
        audio_gate(ad, log=log)  # 12-01: never stage the block for a pack that WILL CRASH
    else:
        log("SOUND GATE: no built audio at %s (run build first); staging the GSC block only" % ad)
    keys = [p["key"] for p in info["packs"]]
    src = sorted(f for f in os.listdir(os.path.join(live, "scripts")) if f.endswith(".gsc"))
    old = os.path.basename(live)[len("blackwing_import_"):]
    d = os.path.join(STAGE_ROOT, "mods", "blackwing_import_" + name)
    os.makedirs(os.path.join(d, "scripts"), exist_ok=True)
    for f in os.listdir(os.path.join(d, "scripts")):
        if f.endswith(".gsc"):
            os.remove(os.path.join(d, "scripts", f))
    sizes = {f: os.path.getsize(os.path.join(live, "scripts", f)) for f in src}
    small = min(sizes, key=sizes.get)
    block = gsc_block(keys)
    out = []
    for f in src:
        nf = f.replace(old, name)
        text = open(os.path.join(live, "scripts", f), encoding="utf-8").read()
        if f == small:
            text = text.rstrip("\n") + "\n" + block
        gp = os.path.join(d, "scripts", nf)
        with open(gp, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(text)
        out.append(gp)
        log("%s: %d bytes%s" % (gp, os.path.getsize(gp), " (+ audio block)" if f == small else ""))
        for p in info["packs"]:
            if p.get("script") == f:
                p["script"] = nf
    mj = json.load(open(os.path.join(live, "mod.json"), encoding="utf-8"))
    mj["description"] = mj.get("description", "") + " Map audio: each map's own music + ambience (dvar bw_imp_audio 0 = off)."
    with open(os.path.join(d, "mod.json"), "w", encoding="utf-8", newline="\n") as fh:
        json.dump(mj, fh, indent=4)
    info["audio"] = {"from": live, "block_in": small.replace(old, name), "made_by": "tools/map_audio.py stage"}
    with open(os.path.join(d, "bundle.json"), "w", encoding="utf-8", newline="\n") as fh:
        json.dump(info, fh, indent=1)
    ok = True
    for gp in out:
        if os.path.getsize(gp) > 2400000:
            log("TOO BIG for one Kronos script: %s" % gp)
            ok = False
        ok = (compile_check(gp) is not False) and ok
    log("STAGE %s %s" % (d, "OK" if ok else "FAILED"))
    return ok


if __name__ == "__main__":
    a = sys.argv[1:] or ["help"]
    if a[0] == "build":
        build(a[1] if len(a) > 1 else None)
    elif a[0] == "gsc":
        p = a[1] if len(a) > 1 else os.path.join(STAGE_ROOT, "map_audio", "zm_bw_map_audio_block.gsc")
        with open(p, "w", encoding="utf-8", newline="\n") as fh:
            fh.write("#using scripts\\common\\utility;\n" + gsc_block(list(PACKS)))
        print(p)
        compile_check(p)
    elif a[0] == "gate":
        g = audio_gate(a[1] if len(a) > 1 else os.path.join(STAGE_ROOT, "map_audio", FOLDER), warn_only=True)
        sys.exit({"SAFE": 0, "RISKY": 1, "WILL CRASH": 2}.get(g["verdict"], 2))
    elif a[0] == "stage":
        sys.exit(0 if stage(a[1] if len(a) > 1 else None) else 1)
    else:
        print(__doc__)
