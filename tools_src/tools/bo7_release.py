"""bo7_release.py - "release what passed" for the BO7 Kronos mods (12-01). DRY-RUN PLAN ONLY.

Given mod folders (default: the newest import bundle + the minimap UI mod in D:\\zm_bo7_staging), it:
  1. builds  <publish>\\bo7_releases\\<stamp>\\blackwing_bo7_mods_<stamp>.zip  with
       mods\\<mod>\\...            the mod folders as they install into cod25\\kronos\\mods
       Assets\\Audio\\<folder>\\... optional audio folders (--audio)
       README.txt, CREDITS.txt, CHANGES.txt, INSTALL_AND_UNDO.txt
  2. runs the publish safety scan (publish_safety.py) on THE ZIP ITSELF (what would really go out)
  3. writes upload_plan.txt: the GitHub release + Drive copy commands, as TEXT for the owner.

It NEVER runs gh, git push, uploads or copies into Google Drive. The owner approves each release and runs
the plan himself (or tells an agent to). If the scan BLOCKS, the plan has no commands at all.

CLI:  python bo7_release.py [--mods DIR ...] [--audio DIR ...] [--notes notes.txt] [--version v11]
Exit code = the safety scan code (0 pass, 1 warnings, 2 blocked).
GUI:  release_maker.pyw > "BO7 mods release plan..." (calls open_window).
"""
import datetime
import glob
import json
import os
import re
import subprocess
import sys
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
import publish_safety as PS  # noqa: E402

try:
    import bw_paths
except Exception:  # noqa: BLE001
    bw_paths = None


def _p(fn, default):
    try:
        v = getattr(bw_paths, fn)() if bw_paths else None
        return str(v) if v else default
    except Exception:  # noqa: BLE001
        return default


STAGING = _p("staging", r"D:\zm_bo7_staging")
PUBLISH = _p("publish", r"D:\zm_bo7_publish")
GH_REPO_DIR = os.path.join(PUBLISH, "gh_repo")
OUT_ROOT = os.path.join(PUBLISH, "bo7_releases")
PLANS = os.path.join(os.path.dirname(HERE), "data", "release", "bo7_release_plans.json")
# 12-01 licence rule: the installed perk icons may be the owner's LOCAL set (BO3 game-art pictures). A release always
# ships the PUBLIC set (tools/perk_icons_bo3.py) for bw_perk_<id>.png / bw_aug_perk_<id>.png; the safety scan
# still BLOCKS any game-art picture that gets through (data/perk_icons_gameart_hashes.json).
PUBLIC_PERK_ICONS = os.path.join(STAGING, "perk_icons_bo3", "public")
_PERK_ICON = re.compile(r"^bw_(aug_)?perk_[a-z0-9_]+\.png$", re.I)


def public_icon(fn, full):
    """the file to ship for this mod file: the public-set picture for a perk icon, else the file itself"""
    if _PERK_ICON.match(fn):
        pub = os.path.join(PUBLIC_PERK_ICONS, fn)
        if os.path.isfile(pub):
            return pub
    return full


def drive_blackwing():
    """G:\\My Drive\\Blackwing (the owner's rule: everything under the Blackwing folder, never the Drive root)."""
    d = _p("drive_dir", r"G:\My Drive\Blackwing")
    cur = d
    while cur and os.path.basename(cur).lower() != "blackwing":
        nxt = os.path.dirname(cur)
        if nxt == cur:
            cur = None
            break
        cur = nxt
    return cur or r"G:\My Drive\Blackwing"


def newest_import_bundle():
    best, bv = None, -1
    for d in glob.glob(os.path.join(STAGING, "mods", "blackwing_import_maps_v*")):
        m = re.search(r"_v(\d+)$", d)
        if m and os.path.isdir(d) and int(m.group(1)) > bv:
            best, bv = d, int(m.group(1))
    return best


def default_mods():
    out = []
    b = newest_import_bundle()
    if b:
        out.append(b)
    mm = os.path.join(STAGING, "minimap", "blackwing_minimap")
    if os.path.isdir(mm):
        out.append(mm)
    return out


def gh_repo_slug():
    try:
        r = subprocess.run(["git", "-C", GH_REPO_DIR, "remote", "get-url", "origin"], capture_output=True, text=True,
                           timeout=20, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        m = re.search(r"github\.com[:/](.+?)(\.git)?$", r.stdout.strip())
        if m:
            return m.group(1)
    except Exception:  # noqa: BLE001
        pass
    return "<owner>/blackwing-station-bo7"


# ------------------------------------------------------------------------------------------- texts
def mod_info(folder):
    info = {"folder": os.path.basename(folder), "name": os.path.basename(folder), "desc": "", "packs": []}
    try:
        mj = json.load(open(os.path.join(folder, "mod.json"), encoding="utf-8"))
        info["name"] = mj.get("name") or info["name"]
        info["desc"] = mj.get("description", "")
        info["version"] = mj.get("version", "")
    except (OSError, ValueError):
        pass
    try:
        bj = json.load(open(os.path.join(folder, "bundle.json"), encoding="utf-8"))
        info["packs"] = [(p.get("key"), p.get("title"), p.get("bo7_title") or p.get("bo7map")) for p in bj.get("packs", [])]
        info["made"] = bj.get("made")
    except (OSError, ValueError):
        pass
    return info


def readme_text(infos, version, stamp):
    L = ["BLACKWING STATION - BO7 (Kronos) mods  %s  (%s)" % (version, stamp), "=" * 60, "",
         "Fan-made zombies mods for the Kronos BO7 mod loader. Only our own scripts, menus and pictures are in this",
         "zip: no game files. You need your own copy of the game and Kronos.", "", "WHAT IS INSIDE"]
    for i in infos:
        L.append("  mods\\%s  - %s" % (i["folder"], i["name"]))
        for k, t, host in i["packs"]:
            L.append("      map: %s  (on %s, switch: dvar geo_%s 1 / Blackwing menu > Our Maps)" % (t, host, k))
    L += ["", "See INSTALL_AND_UNDO.txt to install or remove, CHANGES.txt for what changed, CREDITS.txt for credits."]
    return "\n".join(L) + "\n"


def credits_text(has_music):
    L = ["CREDITS", "=======", "Blackwing Station team: scripts, menus, map layouts, minimap pictures, synth ambience.",
         "Kronos: the BO7 mod loader these mods run on."]
    if has_music:
        L.append(PS.CREDIT_LINE)
    L.append("Call of Duty is a trademark of Activision. This is an unofficial fan project; no game assets are included.")
    return "\n".join(L) + "\n"


def changes_text(infos, notes, prev):
    L = ["CHANGES", "======="]
    if notes:
        L += [notes.strip(), ""]
    if prev:
        L.append("Since the last planned release (%s):" % prev.get("stamp"))
        old = set(prev.get("mods", []))
        for i in infos:
            L.append("  %s %s" % ("updated" if i["folder"] in old or _same_family(i["folder"], old) else "NEW", i["folder"]))
        for o in sorted(old - {i["folder"] for i in infos}):
            if not any(_family(o) == _family(i["folder"]) for i in infos):
                L.append("  removed %s" % o)
    else:
        L.append("First BO7 mods release:")
        for i in infos:
            L.append("  %s - %s" % (i["folder"], i["name"]))
    return "\n".join(L) + "\n"


def _family(n):
    return re.sub(r"_v\d+$", "", n)


def _same_family(n, olds):
    return any(_family(o) == _family(n) for o in olds)


def install_text(infos, audio):
    names = [i["folder"] for i in infos]
    L = ["INSTALL (game and Kronos closed)", "--------------------------------",
         "1. Find your Kronos folder: <game>\\cod25\\kronos  (it has mods\\ and mods.json).",
         "2. BACK UP first: copy these folders somewhere safe if you already have them:"]
    L += ["     kronos\\mods\\%s" % n for n in names]
    L += ["   An older import bundle (blackwing_import_maps_v<number>) must be REMOVED or disabled: only one bundle at a time."]
    L += ["3. Copy the zip's mods\\* folders into kronos\\mods\\."]
    if audio:
        L += ["   Copy Assets\\Audio\\* into kronos\\Assets\\Audio\\."]
    L += ["4. Start the game through Kronos. If a mod is listed in kronos\\mods.json as false, set it to true.",
          "", "UNDO", "----",
          "1. Close the game.",
          "2. Delete (or move out) these folders from kronos\\mods\\: " + ", ".join(names)]
    if audio:
        L.append("   and from kronos\\Assets\\Audio\\: " + ", ".join(os.path.basename(a) for a in audio))
    L += ["3. Put back the folders you backed up in step 2 of INSTALL (e.g. your older blackwing_import_maps_v<n>).",
          "4. Or keep the files and just set them to false in kronos\\mods.json."]
    return "\n".join(L) + "\n"


# ------------------------------------------------------------------------------------------- build
def load_plans():
    try:
        return json.load(open(PLANS, encoding="utf-8"))
    except (OSError, ValueError):
        return []


def make_release(mods=None, audio=None, notes="", version=None, out_root=None, log=print):
    mods = [os.path.abspath(m) for m in (mods or default_mods())]
    audio = [os.path.abspath(a) for a in (audio or [])]
    missing = [m for m in mods + audio if not os.path.isdir(m)]
    if missing:
        raise FileNotFoundError("not a folder: " + ", ".join(missing))
    stamp = datetime.datetime.now().strftime("%Y%m%d_%H%M")
    infos = [mod_info(m) for m in mods]
    if not version:
        m = re.search(r"_v(\d+)$", " ".join(i["folder"] for i in infos if "import_maps" in i["folder"]))
        version = "v%s" % m.group(1) if m else stamp
    out = os.path.join(out_root or OUT_ROOT, "%s_%s" % (stamp, version))
    try:
        import storage_manager as _sm
        _sm.require_space(out, _sm._SPACE_MINIMUMS["conversion_gb"], "release build")
    except ImportError:
        pass
    os.makedirs(out, exist_ok=True)
    zname = "blackwing_bo7_mods_%s_%s.zip" % (version, stamp)
    zpath = os.path.join(out, zname)
    has_music = any(glob.glob(os.path.join(a, "bw_imp_mus_*")) for a in audio)
    plans = load_plans()
    prev = plans[-1] if plans else None
    texts = {"README.txt": readme_text(infos, version, stamp), "CREDITS.txt": credits_text(has_music),
             "CHANGES.txt": changes_text(infos, notes, prev), "INSTALL_AND_UNDO.txt": install_text(infos, audio)}
    n = 0
    with zipfile.ZipFile(zpath, "w", zipfile.ZIP_DEFLATED) as z:
        for name, t in texts.items():
            z.writestr(name, t.replace("\n", "\r\n"))
        for src, prefix in [(m, "mods") for m in mods] + [(a, "Assets/Audio") for a in audio]:
            base = os.path.dirname(src)
            for dp, dns, fns in os.walk(src):
                dns[:] = [d for d in dns if d not in ("__pycache__", ".git")]
                for fn in fns:
                    full = os.path.join(dp, fn)
                    z.write(public_icon(fn, full), prefix + "/" + os.path.relpath(full, base).replace("\\", "/"))
                    n += 1
    for name, t in texts.items():
        with open(os.path.join(out, name), "w", encoding="utf-8") as h:
            h.write(t)
    log("zip: %s  (%d mod files, %.1f MB)" % (zpath, n, os.path.getsize(zpath) / 1048576))
    rep = PS.scan([zpath])
    report = PS.format_report(rep)
    with open(os.path.join(out, "safety_report.txt"), "w", encoding="utf-8") as h:
        h.write(report + "\n")
    with open(os.path.join(out, "safety_report.json"), "w", encoding="utf-8") as h:
        json.dump(rep, h, indent=1)
    plan = upload_plan(rep, zpath, out, version, stamp)
    with open(os.path.join(out, "upload_plan.txt"), "w", encoding="utf-8") as h:
        h.write(plan)
    rec = {"stamp": stamp, "version": version, "zip": zpath, "mods": [i["folder"] for i in infos],
           "audio": [os.path.basename(a) for a in audio], "verdict": rep["verdict"], "uploaded": False}
    try:
        os.makedirs(os.path.dirname(PLANS), exist_ok=True)
        if rep["code"] < 2:   # a blocked build is not a release candidate
            plans.append(rec)
            json.dump(plans[-50:], open(PLANS, "w", encoding="utf-8"), indent=1)
    except OSError:
        pass
    return {"out": out, "zip": zpath, "report": report, "plan": plan, "code": rep["code"], "verdict": rep["verdict"]}


def upload_plan(rep, zpath, out, version, stamp):
    L = ["UPLOAD PLAN (DRY RUN) - nothing below has been run.", "=" * 52,
         "Safety scan: %s   (report: %s)" % (rep["verdict"], os.path.join(out, "safety_report.txt")), ""]
    if rep["code"] >= 2:
        L += ["STOPPED: the safety scan BLOCKED this zip. No upload commands are given.",
              "Fix the blocked files (see the report), then build the release again."]
        return "\n".join(L) + "\n"
    if rep["code"] == 1:
        L += ["WARNINGS: read safety_report.txt first. Only go on if the owner accepts each warning.", ""]
    repo = gh_repo_slug()
    tag = "bo7-mods-%s-%s" % (version, stamp)
    dest = os.path.join(drive_blackwing(), "bo7_mod_releases", "%s_%s" % (stamp, version))
    L += ["The OWNER approves this release, then runs (PowerShell):", "",
          "# 1. GitHub release (repo %s)" % repo,
          'gh release create %s "%s" --repo %s --title "Blackwing BO7 mods %s" --notes-file "%s"' % (
              tag, zpath, repo, version, os.path.join(out, "CHANGES.txt")),
          "",
          "# 2. Google Drive (Blackwing folder, never the Drive root)",
          'New-Item -ItemType Directory -Force "%s" | Out-Null' % dest,
          'Copy-Item "%s" "%s"' % (zpath, dest),
          'Copy-Item "%s" "%s"' % (os.path.join(out, "CHANGES.txt"), dest),
          "",
          "# 3. After both: post the change notes to the group chat.",
          "", "Agents: do NOT run these lines yourself. Never push, never gh release, never copy into Drive."]
    return "\n".join(L) + "\n"


# ------------------------------------------------------------------------------------------- GUI
def open_window(parent):
    import threading
    import tkinter as tk
    from tkinter import filedialog, ttk
    w = tk.Toplevel(parent)
    w.title("BO7 mods release plan (dry run - never uploads)")
    w.geometry("980x680")
    bg, fg, panel = "#1b1f27", "#e8edf5", "#242a35"
    w.configure(bg=bg)
    top = ttk.Frame(w)
    top.pack(fill="x", padx=12, pady=8)
    ttk.Label(top, text="Mod folders (one per line):").pack(anchor="w")
    t_mods = tk.Text(top, height=4, bg=panel, fg=fg, insertbackground=fg, font=("Consolas", 9))
    t_mods.pack(fill="x")
    t_mods.insert("1.0", "\n".join(default_mods()))
    ttk.Label(top, text="Audio folders for Assets\\Audio (optional, one per line):").pack(anchor="w", pady=(6, 0))
    t_aud = tk.Text(top, height=2, bg=panel, fg=fg, insertbackground=fg, font=("Consolas", 9))
    t_aud.pack(fill="x")
    ttk.Label(top, text="Change notes (top of CHANGES.txt):").pack(anchor="w", pady=(6, 0))
    t_notes = tk.Text(top, height=4, bg=panel, fg=fg, insertbackground=fg, font=("Segoe UI", 9), wrap="word")
    t_notes.pack(fill="x")
    bar = ttk.Frame(w)
    bar.pack(fill="x", padx=12)
    status = ttk.Label(bar, text="Builds the zip locally, scans it, writes the upload plan. Uploads nothing.")
    out_t = tk.Text(w, bg=panel, fg=fg, font=("Consolas", 9), wrap="word")
    out_t.tag_configure("bad", foreground="#f87171")
    out_t.tag_configure("good", foreground="#4ade80")

    def add_mod():
        d = filedialog.askdirectory(parent=w, initialdir=STAGING)
        if d:
            t_mods.insert("end", "\n" + os.path.normpath(d))

    def show(res, err):
        out_t.delete("1.0", "end")
        if err:
            out_t.insert("end", "ERROR: %s\n" % err, "bad")
            status.configure(text="failed")
            return
        tag = "good" if res["code"] == 0 else "bad"
        out_t.insert("end", res["report"] + "\n\n", tag)
        out_t.insert("end", res["plan"])
        status.configure(text="%s  -  folder: %s" % (res["verdict"], res["out"]))

    def go():
        mods = [l.strip() for l in t_mods.get("1.0", "end").splitlines() if l.strip()]
        aud = [l.strip() for l in t_aud.get("1.0", "end").splitlines() if l.strip()]
        notes = t_notes.get("1.0", "end")
        status.configure(text="building + scanning...")

        def run():
            try:
                r = make_release(mods, aud, notes, log=lambda s: None)
                w.after(0, show, r, None)
            except Exception as ex:  # noqa: BLE001 - shown in the window
                w.after(0, show, None, ex)
        threading.Thread(target=run, daemon=True).start()

    ttk.Button(bar, text="Build zip + scan + plan (dry run)", command=go).pack(side="left")
    ttk.Button(bar, text="Add mod folder...", command=add_mod).pack(side="left", padx=6)
    ttk.Button(bar, text="Open output folder", command=lambda: os.startfile(OUT_ROOT) if os.path.isdir(OUT_ROOT) else None
               ).pack(side="left")
    status.pack(side="left", padx=10)
    out_t.pack(fill="both", expand=True, padx=12, pady=8)
    return w


def main(argv):
    import argparse
    ap = argparse.ArgumentParser(description="Build a BO7 mods release zip + safety scan + upload PLAN (never uploads).")
    ap.add_argument("--mods", nargs="*", help="mod folders (default: newest import bundle + blackwing_minimap)")
    ap.add_argument("--audio", nargs="*", default=[], help="Assets\\Audio folders to include")
    ap.add_argument("--notes", help="text file with change notes")
    ap.add_argument("--version")
    ap.add_argument("--out", help="output root (default <publish>\\bo7_releases)")
    a = ap.parse_args(argv)
    notes = open(a.notes, encoding="utf-8").read() if a.notes else ""
    r = make_release(a.mods, a.audio, notes, a.version, a.out)
    print(r["report"])
    print()
    print(r["plan"])
    print("release folder:", r["out"])
    return r["code"]


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
