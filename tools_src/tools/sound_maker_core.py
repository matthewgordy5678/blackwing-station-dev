"""Blackwing MUSIC & SOUND MAKER - the data side (no window). Used by tools/sound_maker.pyw; also a small command line:

    python -I sound_maker_core.py status
    python -I sound_maker_core.py set <slot> <source file|-> [volume_db trim_start trim_len fade_out]
    python -I sound_maker_core.py install <slot> | uninstall <slot> [--keep-original]
    python -I sound_maker_core.py gsc-check | write-gsc | hooks on|off|status | fire <slot>

Data: data/sounds/sounds.json   (slots, sound libraries, format) - written by this tool, backup first
      data/sounds/installed.json what this tool put into Kronos (per slot: file, sha1, source, backup, original backup)

Two kinds of slot
  replace  BO7 already plays the sound; Kronos swaps its audio by hash: Assets\\Audio\\<folder>\\hash_<bo7_hash>.ogg.
           Example: menu music = hash 6526fc73ec97ec7a (bw_menu_music). Nothing in our scripts.
  hook     BO7 has no sound of ours there (or its alias is not cracked): the file is Assets\\Audio\\<folder>\\<alias>.ogg
           (Kronos registers it as FNV-1a64(alias), like bw_voice_test_luke -> 9af298fc9a928296 in poi_reg.log) and
           mods\\blackwing_menu\\scripts\\zm_blackwing_sounds.gsc (made by this tool) plays it on the event
           (round start, round end, game over, perk bought, PaP, box, power-up, or level notify "bw_snd_play" <slot>).
           That script does NOTHING until kronos\\blackwing_sounds\\hooks.json has values.on = 1 (the HOOKS switch).

Hashes, BO7-running check, ffmpeg, playback and small file helpers come from voice_maker_core.py (shared, not copied).
Format: Ogg Opus 48 kHz, 20 ms frames (music stereo 96k, short sounds mono 64k) = what Kronos already loads.
A source that is already Ogg Opus 48 kHz with the right channel count and no edits is copied byte for byte.
Never starts or touches a game, never downloads anything.
"""
import datetime
import fnmatch
import glob
import hashlib
import json
import os
import re
import shutil
import subprocess
try:  # ACTS-LOCK-TESTS-289: acts.exe runs under the shared acts lock (bw_acts_lock); other commands pass through
    from bw_acts_lock import subprocess_run as _acts_run
except ImportError:  # pragma: no cover - tool copied without bw_acts_lock: old behaviour
    _acts_run = subprocess.run
import sys

TOOLS = os.path.dirname(os.path.abspath(__file__))
if TOOLS not in sys.path:
    sys.path.insert(0, TOOLS)
from asset_codecs import decoded_audio
import voice_maker_core as V  # noqa: E402  (fnv64, kronos_name, bo7_running, ffmpeg_exe, Player, load_json, write_text)
import bw_put_in_game  # noqa: E402

TOOL_ID = "sound_maker"
AUDIO_EXT = (".wav", ".ogg", ".mp3", ".flac", ".opus", ".wem")
NOWIN = V.NOWIN
GSC_NAME = "zm_blackwing_sounds.gsc"
STORE = "blackwing_sounds"
HOOK_KINDS = ("round_start", "round_end", "game_over", "notify", "box", "pap", "perk", "powerup")
HOOK_WORDS = {"round_start": "level.round_number changes", "round_end": "level notify on_round_end",
              "game_over": "level notify game_ended", "notify": "level notify bw_snd_play <slot> (from our scripts)",
              "box": "callback magicbox_used", "pap": "player notify weapon_level_changed",
              "perk": "player notify perk_bought", "powerup": "callback player_powerup"}
LICENCE_WORDS = {"own": "ours", "cc-by": "CC BY - credit needed", "community": "community pack - check its licence / credit",
                 "game": "from a game the owner owns - same rule as the BO3 mod"}


# ------------------------------------------------------------------ paths
class Paths:
    def __init__(self, **over):
        cache = os.path.join(os.environ.get("LOCALAPPDATA") or os.environ.get("TEMP") or TOOLS, "BlackwingSoundMaker")
        self.v = V.Paths(cache=cache)
        self.proto = self.v.proto
        self.data = os.path.join(self.proto, "data", "sounds")
        self.kronos = os.path.dirname(os.path.dirname(self.v.kronos_audio))
        self.audio = self.v.kronos_audio
        self.backups = self.v.backups
        self.cache = cache
        self.mod_scripts = os.path.join(self.kronos, "mods", "blackwing_menu", "gsc_src")  # GSC 64 LIMIT: sources
        self.store_dir = os.path.join(self.kronos, STORE)
        self.acts = None
        try:
            import bw_paths
            self.acts = bw_paths.acts()
        except Exception:  # noqa: BLE001
            c = os.path.join(self.kronos, "tools", "acts.exe")
            self.acts = c if os.path.isfile(c) else None
        for k, val in over.items():
            setattr(self, k, val)

    @property
    def sounds(self): return os.path.join(self.data, "sounds.json")
    @property
    def state(self): return os.path.join(self.data, "installed.json")
    @property
    def gsc(self): return os.path.join(self.mod_scripts, GSC_NAME)
    @property
    def store(self): return os.path.join(self.store_dir, "hooks.json")


def sha1_file(path):
    h = hashlib.sha1()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def new_backup_dir(paths, tag=TOOL_ID):
    """<backups>\\<MMDD_HHMM>_sound_maker[_n] (TOOL_AGENT_RULES)"""
    stamp = datetime.datetime.now().strftime("%m%d_%H%M")
    b = os.path.join(paths.backups, "%s_%s" % (stamp, tag))
    n = 2
    while os.path.exists(b):
        b = os.path.join(paths.backups, "%s_%s_%d" % (stamp, tag, n))
        n += 1
    os.makedirs(b)
    return b


def backup_files(paths, files, note, tag=TOOL_ID):
    """copy existing files into one new backup folder (<backup>\\<parent folder>\\<file> + manifest.json); folder or None"""
    files = [f for f in files if f and os.path.isfile(f)]
    if not files:
        return None
    b = new_backup_dir(paths, tag)
    rows = []
    for f in files:
        f = os.path.abspath(f)
        dst = os.path.join(b, os.path.basename(os.path.dirname(f)), os.path.basename(f))  # <folder>\<file>; manifest = full path
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        shutil.copy2(f, dst)
        rows.append({"file": f, "backup": dst})
    V.write_text(os.path.join(b, "manifest.json"), json.dumps({"tool": TOOL_ID, "note": note, "files": rows}, indent=1))
    return b


# ------------------------------------------------------------------ data
class Model:
    def __init__(self, paths=None):
        self.p = paths or Paths()
        self.reload()

    def reload(self):
        self.doc = V.load_json(self.p.sounds)
        self.loaded_sha = sha1_file(self.p.sounds)
        self.state = V.load_json(self.p.state) if os.path.isfile(self.p.state) else {"version": 1, "slots": {}}
        self.dirty = False

    # ---- slots
    def slots(self):
        return self.doc["slots"]

    def slot(self, sid):
        for s in self.doc["slots"]:
            if s["id"] == sid:
                return s
        raise KeyError("no slot %r" % sid)

    def groups(self):
        out = []
        for s in self.doc["slots"]:
            if s["group"] not in out:
                out.append(s["group"])
        return out

    def target(self, s):
        """(folder path, file name, 64-bit hash hex) the slot writes in Kronos Assets\\Audio"""
        folder = os.path.join(self.p.audio, s["folder"])
        if s["mode"] == "replace":
            h = s.get("bo7_hash") or "%016x" % V.fnv64(s["bo7_name"])
            return folder, V.kronos_name(h), "%016x" % int(h, 16)
        return folder, s["alias"] + ".ogg", "%016x" % V.fnv64(s["alias"])

    def fmt(self, s):
        f = self.doc["format"]
        k = f["music"] if s.get("kind") == "music" else f["short"]
        return {"rate": f["rate"], "frame_ms": f["frame_ms"], "channels": k["channels"], "kbps": k["kbps"]}

    def set_source(self, sid, path, **edit):
        s = self.slot(sid)
        s["source"] = path or ""
        for k, val in edit.items():
            if k in s["edit"]:
                s["edit"][k] = type(s["edit"][k])(val) if not isinstance(s["edit"][k], bool) else bool(val)
        self.dirty = True

    def set_replace(self, sid, bo7_name):
        """turn a slot into a REPLACE of a named BO7 alias (from the Asset Browser's sound list)"""
        s = self.slot(sid)
        s["mode"] = "replace"
        s["bo7_name"] = bo7_name
        s["bo7_hash"] = "%016x" % V.fnv64(bo7_name)
        s.setdefault("folder", "bw_snd_" + sid)
        self.dirty = True

    def set_hook(self, sid):
        s = self.slot(sid)
        if s["mode"] == "hook" or not s.get("hook"):
            return False
        s["mode"] = "hook"
        self.dirty = True
        return True

    def save(self):
        """backup, then write sounds.json. Refuses when someone else changed it since loading."""
        if os.path.isfile(self.p.sounds) and sha1_file(self.p.sounds) != self.loaded_sha:
            return {"ok": False, "error": "sounds.json was changed by someone else since loading - press Reload first"}
        b = backup_files(self.p, [self.p.sounds], "sounds.json before save")
        V.write_text(self.p.sounds, json.dumps(self.doc, indent=1, ensure_ascii=False) + "\n")
        self.loaded_sha = sha1_file(self.p.sounds)
        self.dirty = False
        return {"ok": True, "backup": b}

    def save_state(self):
        V.write_text(self.p.state, json.dumps(self.state, indent=1, ensure_ascii=False) + "\n")

    # ---- libraries
    def library(self, lid):
        for l in self.doc["libraries"]:
            if l["id"] == lid:
                return l
        return None

    def licence_of(self, path):
        best = None
        ap = os.path.abspath(path or "").lower()
        for l in self.doc["libraries"]:
            root = os.path.abspath(l["path"]).lower()
            if ap.startswith(root + os.sep) and (best is None or len(root) > len(os.path.abspath(best["path"]))):
                if _lib_wants(l, ap):
                    best = l
        return best

    def scan(self, lib_ids=None, progress=None):
        """every audio file of the libraries -> [{path, name, lib, licence, ext, bytes}]; read only"""
        out = []
        for l in self.doc["libraries"]:
            if lib_ids and l["id"] not in lib_ids:
                continue
            root = l["path"]
            if not os.path.isdir(root):
                continue
            if progress:
                progress(l["name"])
            for f in library_files(l):
                try:
                    size = os.path.getsize(f)
                except OSError:
                    continue
                out.append({"path": f, "name": os.path.splitext(os.path.basename(f))[0], "lib": l["id"],
                            "licence": l["licence"], "ext": os.path.splitext(f)[1].lower().lstrip("."), "bytes": size,
                            "rel": os.path.relpath(f, root)})
        return out

    # ---- install state
    def installed_info(self, s):
        """('ours'|'other'|'none'|'changed', text)"""
        folder, fn, _h = self.target(s)
        path = os.path.join(folder, fn)
        st = self.state["slots"].get(s["id"])
        if not os.path.isfile(path):
            return ("none", "not installed") if not st else ("changed", "installed file is gone")
        if not st:
            return "other", "a file is there that this tool did not put (it is kept as the original)"
        if sha1_file(path) != st.get("sha1"):
            return "changed", "the installed file was changed by something else"
        return "ours", "installed: %s" % os.path.basename(st.get("source") or "?")

    def build(self, s, log=print):
        """make the Kronos file for slot s from its source + edits in the cache -> (path, how) or raise"""
        src = s.get("source") or ""
        if not src or not os.path.isfile(src):
            raise RuntimeError("%s: no source file picked (or it is gone): %s" % (s["name"], src or "-"))
        want = self.fmt(s)
        out_dir = os.path.join(self.p.cache, "build", s["id"])
        os.makedirs(out_dir, exist_ok=True)
        _folder, fn, _h = self.target(s)
        dst = os.path.join(out_dir, fn)
        info = probe(src)
        if passthrough_ok(info, want, s["edit"]) and src.lower().endswith(".ogg"):
            shutil.copy2(src, dst)
            return dst, "copied as is (already Ogg Opus %d Hz %dch)" % (info["rate"], info["channels"])
        encode(src, dst, want, s["edit"], info.get("duration"))
        return dst, "converted to Ogg Opus %d Hz %dch %dk" % (want["rate"], want["channels"], want["kbps"])

    def install(self, sid, log=print):
        s = self.slot(sid)
        run = V.bo7_running()
        if run:
            return {"ok": False, "error": "BO7 is running (%s) - close the game first, then Install." % ", ".join(run)}
        try:
            built, how = self.build(s, log)
        except (RuntimeError, OSError) as e:
            return {"ok": False, "error": str(e)}
        folder, fn, h = self.target(s)
        dst = os.path.join(folder, fn)
        if os.path.abspath(os.path.dirname(dst)).lower() != os.path.abspath(os.path.join(self.p.audio, s["folder"])).lower():
            return {"ok": False, "error": "refused: target outside Kronos Assets\\Audio"}
        here = sorted(glob.glob(os.path.join(folder, "*")))
        here = [f for f in here if os.path.isfile(f)]
        b = backup_files(self.p, here, "Assets\\Audio\\%s before installing slot %s" % (s["folder"], sid))
        st_old = self.state["slots"].get(sid) or {}
        orig = st_old.get("original_backup")
        if not st_old and here:
            orig = b  # first time: what was there before this tool = the original (uninstall puts it back)
        os.makedirs(folder, exist_ok=True)
        for f in here:
            if f.lower().endswith(".ogg") or os.path.basename(f).lower() == fn.lower():
                os.remove(f)
        shutil.copy2(built, dst)
        info = probe(dst)
        ok = info.get("codec") == "opus" and info.get("rate") == 48000
        self.state["slots"][sid] = {"folder": s["folder"], "file": fn, "hash": h, "sha1": sha1_file(dst),
                                    "source": s.get("source"), "edit": dict(s["edit"]), "mode": s["mode"],
                                    "alias": s.get("alias") or s.get("bo7_name") or "", "bytes": os.path.getsize(dst),
                                    "channels": info.get("channels"), "seconds": info.get("duration"),
                                    "at": datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"), "backup": b,
                                    "original_backup": orig, "original_files": st_old.get("original_files") or
                                    ([os.path.basename(f) for f in here] if orig else [])}
        self.save_state()
        log("%s -> %s (%s, %d bytes, %s ch, %.1f s)%s" % (s["name"], dst, how, os.path.getsize(dst), info.get("channels"),
                                                          info.get("duration") or 0, ("; backup " + b) if b else ""))
        res = {"ok": ok, "path": dst, "how": how, "backup": b, "probe": info,
               "error": None if ok else "the installed file does not read back as Ogg Opus 48 kHz"}
        if s["mode"] == "hook":
            res["gsc"] = self.refresh_gsc(log)
        return res

    def refresh_gsc(self, log=print):
        """after a hook slot changed: rewrite the hook script if it is in the mod already (compile-checked, still OFF)"""
        if not os.path.isfile(self.p.gsc):
            log("hook script not in the mod yet - press 'Write hooks to the mod' to add it")
            return None
        r = self.write_gsc(log)
        if not r["ok"]:
            log("hook script NOT updated: %s" % r["error"])
        return r

    def uninstall(self, sid, restore_original=True, log=print):
        s = self.slot(sid)
        run = V.bo7_running()
        if run:
            return {"ok": False, "error": "BO7 is running (%s) - close the game first." % ", ".join(run)}
        folder, fn, _h = self.target(s)
        st = self.state["slots"].get(sid)
        if not st:
            return {"ok": True, "note": "%s: nothing of ours installed (left as it is)" % s["name"]}
        here = [f for f in glob.glob(os.path.join(folder, "*")) if os.path.isfile(f)]
        b = backup_files(self.p, here, "Assets\\Audio\\%s before uninstalling slot %s" % (s["folder"], sid))
        for f in here:
            os.remove(f)
        restored = []
        ob = st.get("original_backup")
        if restore_original and ob and os.path.isdir(ob):
            man = V.load_json(os.path.join(ob, "manifest.json"))
            for row in man["files"]:
                if os.path.dirname(os.path.abspath(row["file"])).lower() == os.path.abspath(folder).lower():
                    os.makedirs(folder, exist_ok=True)
                    shutil.copy2(row["backup"], row["file"])
                    restored.append(row["file"])
        if not restored and os.path.isdir(folder) and not os.listdir(folder):
            os.rmdir(folder)
        del self.state["slots"][sid]
        self.save_state()
        if s["mode"] == "hook":
            self.refresh_gsc(log)
        log("%s uninstalled%s%s" % (s["name"], ("; original put back: " + ", ".join(restored)) if restored else "",
                                    ("; backup " + b) if b else ""))
        return {"ok": True, "backup": b, "restored": restored}

    # ---- hooks (GSC)
    def hook_slots(self, only_ready=True):
        out = []
        for s in self.doc["slots"]:
            if s["mode"] != "hook" or s.get("hook") not in HOOK_KINDS:
                continue
            if only_ready and s["id"] not in self.state["slots"]:
                continue  # only INSTALLED hook slots go into the script (no alias without its file)
            out.append(s)
        return out

    def gsc_text(self):
        return gsc_text(self.hook_slots())

    def gsc_check(self, text=None, log=print):
        return gsc_check(self.p, text if text is not None else self.gsc_text(), log)

    @bw_put_in_game.guard("Sound Maker (hooks)", "dict")
    def write_gsc(self, log=print):
        text = self.gsc_text()
        r = self.gsc_check(text, log)
        if not r["ok"]:
            return r
        old = V.read_text(self.p.gsc) if os.path.isfile(self.p.gsc) else None
        if old == text:
            r["note"] = "the script in the mod is already this one"
            return r
        r["backup"] = backup_files(self.p, [self.p.gsc], "zm_blackwing_sounds.gsc before write")
        V.write_text(self.p.gsc, text)
        log("wrote %s (%d hook slots)%s" % (self.p.gsc, len(self.hook_slots()), ("; backup " + r["backup"]) if r["backup"] else ""))
        return r

    def remove_gsc(self, log=print):
        if not os.path.isfile(self.p.gsc):
            return {"ok": True, "note": "no hook script in the mod"}
        b = backup_files(self.p, [self.p.gsc], "zm_blackwing_sounds.gsc before remove")
        os.remove(self.p.gsc)
        log("removed %s; backup %s" % (self.p.gsc, b))
        return {"ok": True, "backup": b}

    def hooks_on(self):
        try:
            return int(str(V.load_json(self.p.store).get("values", {}).get("on", 0))) >= 1
        except (OSError, ValueError):
            return False

    def set_hooks(self, on, log=print):
        if on:
            os.makedirs(self.p.store_dir, exist_ok=True)
            V.write_text(self.p.store, json.dumps({"dvars": {}, "values": {"on": "1"}, "version": 1}, indent=4) + "\n")
            log("HOOKS ON: %s (the sound hooks run from the next match load)" % self.p.store)
        elif os.path.isfile(self.p.store):
            os.remove(self.p.store)
            log("HOOKS OFF: removed %s" % self.p.store)
        return {"ok": True, "on": self.hooks_on()}

    def status_rows(self):
        rows = []
        for s in self.doc["slots"]:
            word, text = self.installed_info(s)
            _f, fn, h = self.target(s)
            rows.append({"id": s["id"], "group": s["group"], "name": s["name"], "mode": s["mode"], "hook": s.get("hook", ""),
                         "file": "%s\\%s" % (s["folder"], fn), "hash": h, "source": s.get("source") or "", "state": word,
                         "text": text})
        return rows


def _lib_wants(l, path_low):
    rel = path_low
    if l.get("only") and not any(fnmatch.fnmatch(rel, pat.lower()) for pat in l["only"]):
        return False
    if l.get("skip") and any(fnmatch.fnmatch(rel, pat.lower()) for pat in l["skip"]):
        return False
    return True


def library_files(l):
    """audio files of one library. Kronos Assets\\Audio comes from the Asset Browser's index when it has it."""
    root = l["path"]
    files = None
    if l["id"] == "kronos_audio":
        files = _asset_index_audio(root)
    if files is None:
        files = []
        for dp, _dn, fns in os.walk(root):
            for fn in fns:
                if fn.lower().endswith(AUDIO_EXT):
                    files.append(os.path.join(dp, fn))
    return sorted(f for f in files if _lib_wants(l, os.path.abspath(f).lower()))


def _asset_index_audio(root):
    """Asset Browser API (tools\\asset_index.py): search('audio') = our files in Kronos Assets\\Audio. None = not there."""
    try:
        import asset_index
        hits = asset_index.search("audio", "")
    except Exception:  # noqa: BLE001
        return None
    out = [e["path"] for e in hits if e.get("path") and os.path.isfile(e["path"])
           and os.path.abspath(e["path"]).lower().startswith(os.path.abspath(root).lower())]
    return out or None


def bo7_sound_aliases(text=""):
    """named BO7 sound aliases (Asset Browser, Forge sound lists) for a REPLACE slot: [(name, hash, tags)]"""
    try:
        import asset_index
        hits = asset_index.search("sound", text)
    except Exception:  # noqa: BLE001
        return []
    return [(e["name"], "%016x" % V.fnv64(e["name"]), e.get("tags", [])) for e in hits]


# ------------------------------------------------------------------ audio
def ffprobe_exe():
    ff = V.ffmpeg_exe()
    if ff:
        c = os.path.join(os.path.dirname(ff), "ffprobe" + (".exe" if ff.lower().endswith(".exe") else ""))
        if os.path.isfile(c):
            return c
    return shutil.which("ffprobe")


def probe(path):
    """Return codec, sample rate, channel count and duration."""
    with decoded_audio(path) as source:
        return _probe(source)


def _probe(path):
    fp = ffprobe_exe()
    if fp:
        r = subprocess.run([fp, "-v", "error", "-select_streams", "a:0", "-show_entries",
                            "stream=codec_name,sample_rate,channels:format=duration", "-of", "json", path],
                           capture_output=True, text=True, creationflags=NOWIN)
        if r.returncode == 0:
            try:
                j = json.loads(r.stdout)
                st = (j.get("streams") or [{}])[0]
                return {"codec": st.get("codec_name"), "rate": int(st.get("sample_rate") or 0),
                        "channels": int(st.get("channels") or 0), "duration": float(j.get("format", {}).get("duration") or 0)}
            except (ValueError, IndexError):
                pass
    if path.lower().endswith(".wav"):
        import wave
        with wave.open(path, "rb") as w:
            return {"codec": "pcm", "rate": w.getframerate(), "channels": w.getnchannels(),
                    "duration": w.getnframes() / float(w.getframerate() or 1)}
    return {"codec": None, "rate": 0, "channels": 0, "duration": 0.0}


def no_edits(edit):
    return not (edit.get("volume_db") or edit.get("trim_start") or edit.get("trim_len") or edit.get("fade_out")
                or edit.get("normalize"))


def passthrough_ok(info, want, edit):
    return (info.get("codec") == "opus" and info.get("rate") == want["rate"] and info.get("channels") == want["channels"]
            and no_edits(edit))


def filter_chain(edit, duration=None):
    f = []
    if edit.get("normalize"):
        f.append("loudnorm=I=-16:TP=-1.5:LRA=11")
    if edit.get("volume_db"):
        f.append("volume=%.2fdB" % float(edit["volume_db"]))
    fo = float(edit.get("fade_out") or 0)
    if fo > 0:
        length = float(edit.get("trim_len") or 0) or max(0.0, float(duration or 0) - float(edit.get("trim_start") or 0))
        if length > fo:
            f.append("afade=t=out:st=%.3f:d=%.3f" % (length - fo, fo))
    return ",".join(f)


def _ff_cmd(src, edit, duration):
    ff = V.ffmpeg_exe()
    if not ff:
        raise RuntimeError("ffmpeg is not on PATH (winget Gyan.FFmpeg) - only copying ready Ogg Opus files works without it")
    cmd = [ff, "-hide_banner", "-loglevel", "error", "-y"]
    if float(edit.get("trim_start") or 0) > 0:
        cmd += ["-ss", "%.3f" % float(edit["trim_start"])]
    if float(edit.get("trim_len") or 0) > 0:
        cmd += ["-t", "%.3f" % float(edit["trim_len"])]
    cmd += ["-i", src, "-vn", "-map_metadata", "-1"]
    fc = filter_chain(edit, duration)
    if fc:
        cmd += ["-af", fc]
    return cmd


def encode(src, dst, want, edit, duration=None):
    with decoded_audio(src) as source:
        cmd = _ff_cmd(source, edit, duration) + ["-c:a", "libopus", "-frame_duration", str(want["frame_ms"]),
                                                 "-ac", str(want["channels"]), "-ar", str(want["rate"]),
                                                 "-b:a", "%dk" % want["kbps"], dst]
        r = subprocess.run(cmd, capture_output=True, text=True, creationflags=NOWIN)
    if r.returncode != 0 or not os.path.isfile(dst):
        raise RuntimeError("ffmpeg could not convert %s: %s" % (src, r.stderr.strip()[:300]))
    return dst


def render_preview(paths, src, edit=None, max_s=45.0):
    """a temp 16-bit WAV of the source (with the slot's edits) that winsound can play"""
    edit = dict(edit or {})
    key = hashlib.sha1(json.dumps([os.path.abspath(src), os.path.getsize(src), os.path.getmtime(src), edit, max_s],
                                  sort_keys=True).encode()).hexdigest()[:16]
    d = os.path.join(paths.cache, "preview")
    os.makedirs(d, exist_ok=True)
    dst = os.path.join(d, key + ".wav")
    if not os.path.isfile(dst):
        with decoded_audio(src) as source:
            info = _probe(source)
            if not edit.get("trim_len") or float(edit["trim_len"]) > max_s:
                edit["trim_len"] = max_s if (info.get("duration") or 0) - float(edit.get("trim_start") or 0) > max_s else edit.get("trim_len", 0)
            cmd = _ff_cmd(source, edit, info.get("duration")) + ["-ac", "2", "-ar", "48000", "-c:a", "pcm_s16le", dst]
            r = subprocess.run(cmd, capture_output=True, text=True, creationflags=NOWIN)
        if r.returncode != 0:
            raise RuntimeError("ffmpeg could not read %s: %s" % (src, r.stderr.strip()[:200]))
    return dst


# ------------------------------------------------------------------ GSC hook script
def _cmp(var, value):
    return '(%s === "%s" || %s === #"%s")' % (var, value, var, value)


def gsc_text(slots):
    """zm_blackwing_sounds.gsc for the given hook slots. OFF unless kronos\\blackwing_sounds\\hooks.json values.on >= 1."""
    by = {}
    for s in slots:
        by.setdefault(s["hook"], []).append(s)
    L = []
    a = L.append
    a("#using scripts\\common\\utility;")
    a("#using scripts\\common\\callbacks;")
    a("")
    a("// Blackwing Station: MUSIC & SOUND MAKER hooks (made by blackwing_bo7_prototype\\tools\\sound_maker.pyw - do not edit,")
    a("// press 'Write hooks to the mod' there instead). Plays our sounds (Kronos Assets\\Audio\\bw_snd_*\\<alias>.ogg) on events.")
    a("// OFF by default: does nothing unless the Kronos store kronos\\blackwing_sounds\\hooks.json has values.on = 1.")
    a("// Any script of ours can also play a slot: level notify(#\"bw_snd_play\", \"<slot id>\").")
    a("// Debug dvars: bw_snd_gsc (loaded / on), bw_snd_last (last slot played).")
    a("// Kronos rules: no literal 0 (int(\"0\")), state on level / entity fields, no cross-file calls.")
    a("// Slots: " + (", ".join("%s(%s)" % (s["id"], s["hook"]) for s in slots) or "none"))
    a("")
    a("autoexec bw_snd_init()")
    a("{")
    a("    level thread bw_snd_main();")
    a("}")
    a("")
    a("bw_snd_main()")
    a("{")
    a("    while (!isdefined(level.gamemodebundle))")
    a("    {")
    a("        waitframe();")
    a("    }")
    a("    wait 2;")
    a("    level.bw_snd_z = int(\"0\");")
    a("    level.bw_snd_on = level.bw_snd_z;")
    a("    if (nengine_store_load(\"%s\", \"hooks\"))" % STORE)
    a("    {")
    a("        level.bw_snd_v = nengine_store_get(\"%s\", \"on\");" % STORE)
    a("        if (isdefined(level.bw_snd_v) && int(\"\" + level.bw_snd_v) >= 1)")
    a("        {")
    a("            level.bw_snd_on = 1;")
    a("        }")
    a("    }")
    a("    setdvar(\"bw_snd_gsc\", \"loaded on=\" + level.bw_snd_on + \" slots=%d\");" % len(slots))
    a("    if (level.bw_snd_on < 1 || !utility::iszm())")
    a("    {")
    a("        return;")
    a("    }")
    if by.get("round_start"):
        a("    level thread bw_snd_round_watch();")
    if by.get("round_end"):
        a("    level thread bw_snd_round_end_watch();")
    if by.get("game_over"):
        a("    level thread bw_snd_game_over_watch();")
    if slots:
        a("    level thread bw_snd_notify_watch();")
    if by.get("box"):
        a("    level callback::add(\"magicbox_used\", &bw_snd_on_box);")
    if by.get("powerup"):
        a("    level callback::add(#\"player_powerup\", &bw_snd_on_powerup);")
    if by.get("perk") or by.get("pap"):
        a("    level callback::add(#\"player_spawned\", &bw_snd_player_spawned);")
        a("    if (isdefined(level.players))")
        a("    {")
        a("        foreach (p in level.players)")
        a("        {")
        a("            if (isdefined(p) && isplayer(p))")
        a("            {")
        a("                p bw_snd_player_spawned(undefined);")
        a("            }")
        a("        }")
        a("    }")
    a("}")
    a("")
    a("bw_snd_all(alias, id)")
    a("{")
    a("    level.bw_snd_a = alias;")
    a("    setdvar(\"bw_snd_last\", id);")
    a("    if (!isdefined(level.players))")
    a("    {")
    a("        return;")
    a("    }")
    a("    foreach (p in level.players)")
    a("    {")
    a("        if (isdefined(p) && isplayer(p))")
    a("        {")
    a("            p playsoundtoplayer(level.bw_snd_a, p);")
    a("        }")
    a("    }")
    a("}")
    a("")
    a("bw_snd_one(alias, id)")
    a("{")
    a("    setdvar(\"bw_snd_last\", id);")
    a("    if (isdefined(self) && isplayer(self))")
    a("    {")
    a("        self playsoundtoplayer(alias, self);")
    a("    }")
    a("}")

    def play(s, who):
        lit = '#"%s"' % s["alias"]
        if s.get("to") == "self" and who != "level":
            return '%s bw_snd_one(%s, "%s");' % (who, lit, s["id"])
        return 'level bw_snd_all(%s, "%s");' % (lit, s["id"])

    if by.get("round_start"):
        a("")
        a("bw_snd_round_watch()")
        a("{")
        a("    level endon(#\"game_ended\");")
        a("    for (;;)")
        a("    {")
        a("        wait 0.5;")
        a("        if (isdefined(level.round_number) && (!isdefined(level.bw_snd_rn) || level.round_number != level.bw_snd_rn))")
        a("        {")
        a("            level.bw_snd_rn = level.round_number;")
        a("            if (level.bw_snd_rn >= 1)")
        a("            {")
        for s in by["round_start"]:
            a("                " + play(s, "level"))
        a("            }")
        a("        }")
        a("    }")
        a("}")
    if by.get("round_end"):
        a("")
        a("bw_snd_round_end_watch()")
        a("{")
        a("    level endon(#\"game_ended\");")
        a("    for (;;)")
        a("    {")
        a("        level waittill(#\"on_round_end\");")
        for s in by["round_end"]:
            a("        " + play(s, "level"))
        a("    }")
        a("}")
    if by.get("game_over"):
        a("")
        a("bw_snd_game_over_watch()")
        a("{")
        a("    level waittill(#\"game_ended\");")
        for s in by["game_over"]:
            a("    " + play(s, "level"))
        a("}")
    if slots:
        a("")
        a("bw_snd_notify_watch()")
        a("{")
        a("    for (;;)")
        a("    {")
        a("        level waittill(#\"bw_snd_play\", id);")
        a("        level.bw_snd_id = id;")
        first = True
        for s in slots:
            a("        %sif (%s)" % ("" if first else "else ", _cmp("level.bw_snd_id", s["id"])))
            a("        {")
            a('            level bw_snd_all(#"%s", "%s");' % (s["alias"], s["id"]))
            a("        }")
            first = False
        a("    }")
        a("}")
    if by.get("box"):
        a("")
        a("bw_snd_on_box(params)")
        a("{")
        a("    if (!isplayer(self))")
        a("    {")
        a("        return;")
        a("    }")
        for s in by["box"]:
            a("    " + play(s, "self"))
        a("}")
    if by.get("perk") or by.get("pap"):
        a("")
        a("bw_snd_player_spawned(params)")
        a("{")
        a("    if (!isplayer(self) || isdefined(self.bw_snd_w))")
        a("    {")
        a("        return;")
        a("    }")
        a("    self.bw_snd_w = 1;")
        if by.get("perk"):
            a("    self thread bw_snd_perk_watch();")
        if by.get("pap"):
            a("    self thread bw_snd_pap_watch();")
        a("}")
    if by.get("perk"):
        named = [s for s in by["perk"] if s.get("match")]
        anyp = [s for s in by["perk"] if not s.get("match")]
        a("")
        a("bw_snd_perk_watch()")
        a("{")
        a("    self endon(#\"disconnect\");")
        a("    for (;;)")
        a("    {")
        a("        self waittill(#\"perk_bought\", perk);")
        a("        self.bw_snd_pk = perk;")
        a("        self.bw_snd_hit = level.bw_snd_z;")
        for s in named:
            a("        if (!self.bw_snd_hit && %s)" % _cmp("self.bw_snd_pk", s["match"]))
            a("        {")
            a("            self.bw_snd_hit = 1;")
            a("            " + play(s, "self"))
            a("        }")
        for s in anyp:
            a("        if (!self.bw_snd_hit)")
            a("        {")
            a("            " + play(s, "self"))
            a("        }")
        a("    }")
        a("}")
    if by.get("pap"):
        a("")
        a("bw_snd_pap_watch()")
        a("{")
        a("    self endon(#\"disconnect\");")
        a("    for (;;)")
        a("    {")
        a("        self waittill(#\"weapon_level_changed\");")
        for s in by["pap"]:
            a("        " + play(s, "self"))
        a("    }")
        a("}")
    if by.get("powerup"):
        named = [s for s in by["powerup"] if s.get("match")]
        anyp = [s for s in by["powerup"] if not s.get("match")]
        a("")
        a("bw_snd_on_powerup(params)")
        a("{")
        a("    if (!isdefined(params) || !isdefined(params.powerup))")
        a("    {")
        a("        return;")
        a("    }")
        a("    level.bw_snd_pu = params.powerup.str_powerup;")
        a("    level.bw_snd_hit = level.bw_snd_z;")
        for s in named:
            a("    if (!level.bw_snd_hit && %s)" % _cmp("level.bw_snd_pu", s["match"]))
            a("    {")
            a("        level.bw_snd_hit = 1;")
            a("        " + play(s, "level"))
            a("    }")
        for s in anyp:
            a("    if (!level.bw_snd_hit)")
            a("    {")
            a("        " + play(s, "level"))
            a("    }")
        a("}")
    return "\n".join(L) + "\n"


def gsc_check(paths, text, log=print):
    """acts gscc -g bo7 compile + no literal zero (GetZero) in the disassembly. {'ok', 'steps', 'error'}"""
    steps = []
    acts = paths.acts
    if not acts or not os.path.isfile(acts):
        return {"ok": False, "steps": steps, "error": "acts.exe not found - cannot compile-check the hook script"}
    d = os.path.join(paths.cache, "gsc_check")
    if os.path.isdir(d):
        shutil.rmtree(d, ignore_errors=True)
    os.makedirs(d, exist_ok=True)
    src = os.path.join(d, GSC_NAME)
    with open(src, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)
    base = os.path.join(d, "zm_blackwing_sounds")
    r = _acts_run([acts, "-t", "gscc", "-g", "bo7", "-p", "pc", "-o", base, src], capture_output=True, text=True,
                       creationflags=NOWIN, cwd=os.path.dirname(acts))
    out = base + ".gscc"
    if r.returncode != 0 or not os.path.isfile(out):
        msg = (r.stdout + r.stderr).strip()[-800:]
        log("GSC compile FAILED: " + msg)
        return {"ok": False, "steps": steps, "error": "acts gscc failed: " + msg}
    steps.append("compiles (acts gscc -g bo7 -p pc): %d bytes" % os.path.getsize(out))
    asm = base + "_asm"
    _acts_run([acts, "-t", "gscd", "-a", "-o", asm, out], capture_output=True, text=True, creationflags=NOWIN,
                   cwd=os.path.dirname(acts))
    zero, files = 0, 0
    for root, _d, fs in os.walk(asm):
        for fn in fs:
            files += 1
            with open(os.path.join(root, fn), encoding="utf-8", errors="replace") as fh:
                zero += len(re.findall(r"\bGetZero\b", fh.read()))
    if files == 0:
        return {"ok": False, "steps": steps, "error": "acts gscd made no disassembly to check for literal zeros"}
    steps.append("no literal zero (GetZero = %d)" % zero)
    for s in steps:
        log("GSC check: " + s)
    return {"ok": zero == 0, "steps": steps, "error": None if zero == 0 else "literal zero in the GSC (GetZero = %d)" % zero}


# ------------------------------------------------------------------ command line
def main(argv):
    m = Model()
    if not argv or argv[0] in ("-h", "--help"):
        print(__doc__)
        return 0
    cmd = argv[0]
    if cmd == "status":
        print("Kronos audio: %s   hooks: %s   script: %s" % (m.p.audio, "ON" if m.hooks_on() else "off",
                                                         "in mod" if os.path.isfile(m.p.gsc) else "not written"))
        for r in m.status_rows():
            print("%-22s %-7s %-8s %-7s %-44s %s" % (r["id"], r["mode"], r["state"], r["hash"][:8], r["file"],
                                                     os.path.basename(r["source"]) or "-"))
        return 0
    if cmd == "set" and len(argv) >= 3:
        keys = ["volume_db", "trim_start", "trim_len", "fade_out"]
        m.set_source(argv[1], "" if argv[2] == "-" else os.path.abspath(argv[2]), **dict(zip(keys, [float(x) for x in argv[3:7]])))
        r = m.save()
        print(r)
        return 0 if r["ok"] else 1
    if cmd == "install" and len(argv) >= 2:
        r = m.install(argv[1])
        print(json.dumps(r, indent=1, default=str))
        return 0 if r["ok"] else 1
    if cmd == "uninstall" and len(argv) >= 2:
        r = m.uninstall(argv[1], restore_original="--keep-original" not in argv)
        print(json.dumps(r, indent=1, default=str))
        return 0 if r["ok"] else 1
    if cmd == "gsc-check":
        r = m.gsc_check()
        print(json.dumps(r, indent=1))
        return 0 if r["ok"] else 1
    if cmd == "write-gsc":
        r = m.write_gsc()
        print(json.dumps(r, indent=1))
        return 0 if r["ok"] else 1
    if cmd == "hooks" and len(argv) >= 2:
        if argv[1] in ("on", "off"):
            m.set_hooks(argv[1] == "on")
        print("hooks:", "ON" if m.hooks_on() else "off", m.p.store)
        return 0
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
