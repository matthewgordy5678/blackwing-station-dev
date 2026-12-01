"""nav_survey.py - where is the HOST navmesh (and how high) on a BO7 host map, and does an imported layout sit on it?

Imported maps (Map Maker projects, data\\maps\\*.json) are invisible walls on a stock BO7 host map; zombies only walk
the HOST navmesh. The import self-test counts "nav rooms 83/140" (Mustafar on Paradox Junction): every room without
host navmesh is out of the zombies' reach. This tool maps the host navmesh and fits layouts onto it.

  build   --host zm_sat_hornet --area x0 y0 x1 y1 [--step 128] [--z z1 z2 ..] [--project p.json --margin 1024]
          -> <staging>\\mods\\bw_nav_survey (mod.json + scripts\\zm_bw_nav_survey.gsc), compile-checked with acts.
          In game the script samples getclosestpointonnavmesh on the grid (one pass per --z height; a miss is asked
          again at the last navmesh height of its row). The player is NEVER moved and nothing is spawned (Survival
          ends a match when the player leaves the arena). Rows land in kronos\\bw_nav_survey\\<host>.json
          (nengine_store_save every 4 rows); a match that ends half way resumes at the next row on the next load.
          Dvars (set before / during the match): bw_nav_area "x0 y0 x1 y1 [step]", bw_nav_z "z1 z2 ..",
          bw_nav_stop 1, bw_nav_force 1 (redo a finished survey). Status: bw_nav_st, bw_nav_dbg.
  collect [--host H | --all] [--no-probe]
          -> data\\nav_survey\\<host>.json: every surveyed point [x, y, nav] with nav = [[nx, ny, nz], ..] (one per
          height layer) or null. Merges the in-game survey files (each raw store is archived in data\\nav_survey\\raw
          so a second survey area does not lose the first) with the geo probe's navmesh grids (kronos\\geo_port_probe*).
  fit     <project.json> [--yaws 0] [--near R] [--arena NAME | --no-arena] [--xy 96] [--tol 300] [--apply [--out p]]
          rooms with / without host navmesh at the current anchor (the self-test's rule: 5 floor points per room,
          centre + half-way to the corners; a room counts when one point has navmesh within --xy sideways and --tol
          up / down), then every navmesh point as the anchor's landing spot (each --yaws) for the most rooms on navmesh.
          Dry run; --apply writes the best anchor into a COPY (<map>_navfit.json, map key <map>_nf), never the original.

Importable (Map Maker / Studio buttons): build(host, area, step=128, zs=None, log=print) / collect(host, log=print) /
fit(project_or_path, log=print, **opts) -> result dicts. Reuses map_maker_core (probe files, dead zones, arenas,
to_bo7) and bo3_room_to_bo7_geo (probe grid decode, acts compile check) - no copies of their code.
"""
import argparse
import glob
import hashlib
import json
import math
import os
import shutil
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE) if HERE not in sys.path else None
import bw_paths  # noqa: E402
import bo3_room_to_bo7_geo as geo  # noqa: E402
import map_maker_core as M  # noqa: E402

KRONOS = bw_paths.kronos()
STORE = "bw_nav_survey"                                     # nengine store name = folder kronos\bw_nav_survey
STORE_DIR = os.path.join(KRONOS, STORE)
MOD_NAME = "bw_nav_survey"
MOD_DIR = os.path.join(bw_paths.staging(), "mods", MOD_NAME)
DATA_DIR = os.path.join(M.PROTO, "data", "nav_survey")
RAW_DIR = os.path.join(DATA_DIR, "raw")
DIG = geo.DIG
HASH = 128.0          # spatial hash bucket (units)
STATUS_DVARS = ["bw_nav_st", "bw_nav_dbg"]
MAX_COLS = 400        # cells per row (4 characters each -> 1600-character store values)


def now():
    return time.strftime("%Y-%m-%d %H:%M")


# ===================================================================================================== build (GSC)
GSC = r'''// bw_nav_survey (tools\nav_survey.py build, @MADE@): host navmesh survey on @HOST@.
// Samples getclosestpointonnavmesh on a grid (area @AREA@, step @STEP@, heights @ZS@); the player is never moved
// and nothing is spawned (Survival-safe). Results: kronos\bw_nav_survey\@HOST@.json (nengine_store_save every 4
// rows; a match that ends half way resumes at the next row). Read with: tools\nav_survey.py collect --host @HOST@
// Dvars: bw_nav_area "x0 y0 x1 y1 [step]", bw_nav_z "z1 z2 ..", bw_nav_stop 1, bw_nav_force 1. Status: bw_nav_st, bw_nav_dbg.
// Cell = 4 base-64 digits: height (z - pass z) / 8 + 2048 (2 digits), nav x - x / 2 + 32, nav y - y / 2 + 32; "...." = none.
// Kronos rules: no literal 0 (int("0")), locals die across wait / calls -> level fields only, one script.

autoexec bwns_autoexec()
{
    level thread bwns_main();
}

bwns_st(s)
{
    level.bwns_sts = s;
    setdvar("bw_nav_st", level.bwns_sts);
}

bwns_dbg(s)
{
    level.bwns_dbs = s;
    setdvar("bw_nav_dbg", level.bwns_dbs);
}

bwns_set(k, v)
{
    level.bwns_k = k;
    level.bwns_v = v;
    nengine_store_set("bw_nav_survey", level.bwns_k, level.bwns_v);
}

bwns_save()
{
    nengine_store_set("bw_nav_survey", "mapname", "@HOST@");
    nengine_store_set("bw_nav_survey", "time", gettime());
    nengine_store_save("bw_nav_survey", "@HOST@");
}

bwns_main()
{
    while (!isdefined(level.gamemodebundle))
    {
        waitframe();
    }
    wait 1.5;
    level.bwns_mt = int("0");
    level.bwns_ls = "";
    while (level.bwns_ls == "" && level.bwns_mt < 30)
    {
        if (isdefined(level.script))
        {
            level.bwns_ls = "" + level.script;
        }
        if (level.bwns_ls == "")
        {
            wait 1;
            level.bwns_mt = level.bwns_mt + 1;
        }
    }
    level.bwns_mn = getdvar("mapname");
    if (!isdefined(level.bwns_mn))
    {
        level.bwns_mn = "";
    }
    if (level.bwns_ls != "@HOST@" && level.bwns_mn != "@HOST@")
    {
        bwns_st("idle: map '" + level.bwns_ls + "' / '" + level.bwns_mn + "' is not @HOST@");
        return;
    }
    bwns_st("loaded on @HOST@, waiting 10 s for the navmesh");
    wait 10;
    // area / heights: dvar first, else the build's
    level.bwns_area = "@AREA@ @STEP@";
    level.bwns_dv = getdvar("bw_nav_area");
    if (isdefined(level.bwns_dv) && level.bwns_dv != "" && strtok(level.bwns_dv, " ").size >= 4)
    {
        level.bwns_area = level.bwns_dv;
    }
    level.bwns_zs = "@ZS@";
    level.bwns_dv = getdvar("bw_nav_z");
    if (isdefined(level.bwns_dv) && level.bwns_dv != "" && level.bwns_dv != "0")
    {
        level.bwns_zs = level.bwns_dv;
    }
    if (level.bwns_zs == "auto")
    {
        // the host's own height (read only; the player stays where it is)
        level.bwns_zs = "";
        for (level.bwns_mt = int("0"); level.bwns_mt < 30 && level.bwns_zs == ""; level.bwns_mt++)
        {
            if (isdefined(level.players) && level.players.size > int("0") && isdefined(level.players[int("0")]))
            {
                level.bwns_zs = "" + int(level.players[int("0")].origin[2]);
            }
            else
            {
                wait 1;
            }
        }
        if (level.bwns_zs == "")
        {
            level.bwns_zs = "" + int("0");
        }
    }
    level.bwns_af = strtok(level.bwns_area, " ");
    level.bwns_x0 = float(level.bwns_af[int("0")]);
    level.bwns_y0 = float(level.bwns_af[1]);
    level.bwns_x1 = float(level.bwns_af[2]);
    level.bwns_y1 = float(level.bwns_af[3]);
    level.bwns_s = float("@STEP@");
    if (level.bwns_af.size >= 5)
    {
        level.bwns_s = float(level.bwns_af[4]);
    }
    if (level.bwns_s < 32)
    {
        level.bwns_s = float("128");
    }
    level.bwns_nx = int((level.bwns_x1 - level.bwns_x0) / level.bwns_s) + 1;
    level.bwns_ny = int((level.bwns_y1 - level.bwns_y0) / level.bwns_s) + 1;
    if (level.bwns_nx > @MAXCOLS@)
    {
        level.bwns_nx = @MAXCOLS@;
    }
    level.bwns_zf = strtok(level.bwns_zs, " ");
    level.bwns_sig = "" + int(level.bwns_x0) + " " + int(level.bwns_y0) + " " + int(level.bwns_x1) + " " + int(level.bwns_y1) + " " + int(level.bwns_s) + " | " + level.bwns_zs;
    level.bwns_dig = "0123456789abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ-_";
    // resume: same area + heights in the saved store -> go on at its next row
    level.bwns_p0 = int("0");
    level.bwns_j0 = int("0");
    level.bwns_ld = nengine_store_load("bw_nav_survey", "@HOST@");
    if (isdefined(level.bwns_ld) && level.bwns_ld)
    {
        level.bwns_old = nengine_store_get("bw_nav_survey", "meta_sig");
        if (isdefined(level.bwns_old) && ("" + level.bwns_old) == level.bwns_sig)
        {
            level.bwns_dn = nengine_store_get("bw_nav_survey", "done");
            level.bwns_fz = getdvar("bw_nav_force");
            if (isdefined(level.bwns_dn) && ("" + level.bwns_dn) == "1" && (!isdefined(level.bwns_fz) || level.bwns_fz != "1"))
            {
                bwns_st("done earlier: " + level.bwns_sig + " (bw_nav_force 1 redoes it)");
                return;
            }
            level.bwns_nt = nengine_store_get("bw_nav_survey", "next");
            if (isdefined(level.bwns_nt) && !(isdefined(level.bwns_dn) && ("" + level.bwns_dn) == "1"))
            {
                level.bwns_ntf = strtok("" + level.bwns_nt, " ");
                if (level.bwns_ntf.size >= 2)
                {
                    level.bwns_p0 = int(level.bwns_ntf[int("0")]);
                    level.bwns_j0 = int(level.bwns_ntf[1]);
                }
            }
        }
    }
    bwns_set("meta_sig", level.bwns_sig);
    bwns_set("meta_area", "" + int(level.bwns_x0) + " " + int(level.bwns_y0) + " " + int(level.bwns_x1) + " " + int(level.bwns_y1));
    bwns_set("meta_step", "" + int(level.bwns_s));
    bwns_set("meta_zs", level.bwns_zs);
    bwns_set("meta_cols", "" + level.bwns_nx);
    bwns_set("meta_rows", "" + level.bwns_ny);
    bwns_set("meta_enc", "4");
    bwns_set("meta_version", "1");
    bwns_set("done", "0");
    bwns_save();
    level.bwns_t0 = gettime();
    level.bwns_q = int("0");
    level.bwns_cov = int("0");
    level.bwns_stop = "";
    for (level.bwns_pi = level.bwns_p0; level.bwns_pi < level.bwns_zf.size && level.bwns_stop == ""; level.bwns_pi++)
    {
        level.bwns_pz = float(level.bwns_zf[level.bwns_pi]);
        level.bwns_jst = int("0");
        if (level.bwns_pi == level.bwns_p0)
        {
            level.bwns_jst = level.bwns_j0;
        }
        for (level.bwns_j = level.bwns_jst; level.bwns_j < level.bwns_ny; level.bwns_j++)
        {
            level.bwns_line = "";
            level.bwns_flz = undefined;
            for (level.bwns_i = int("0"); level.bwns_i < level.bwns_nx; level.bwns_i++)
            {
                level.bwns_p = (level.bwns_x0 + level.bwns_i * level.bwns_s, level.bwns_y0 + level.bwns_j * level.bwns_s, level.bwns_pz);
                level.bwns_c = getclosestpointonnavmesh(level.bwns_p);
                level.bwns_q++;
                if ((!isdefined(level.bwns_c) || distance2d(level.bwns_c, level.bwns_p) > level.bwns_s * 0.5) && isdefined(level.bwns_flz))
                {
                    level.bwns_c = getclosestpointonnavmesh((level.bwns_p[int("0")], level.bwns_p[1], level.bwns_flz));
                    level.bwns_q++;
                }
                level.bwns_ch = "....";
                if (isdefined(level.bwns_c) && distance2d(level.bwns_c, level.bwns_p) <= level.bwns_s * 0.5)
                {
                    level.bwns_flz = level.bwns_c[2];
                    level.bwns_h = int((level.bwns_c[2] - level.bwns_pz) / 8 + 2048.5);
                    if (level.bwns_h < int("0"))
                    {
                        level.bwns_h = int("0");
                    }
                    if (level.bwns_h > 4095)
                    {
                        level.bwns_h = 4095;
                    }
                    level.bwns_hh = int(level.bwns_h / 64);
                    level.bwns_hl = level.bwns_h - level.bwns_hh * 64;
                    level.bwns_dx = int((level.bwns_c[int("0")] - level.bwns_p[int("0")]) / 2 + 32.5);
                    level.bwns_dy = int((level.bwns_c[1] - level.bwns_p[1]) / 2 + 32.5);
                    if (level.bwns_dx < int("0"))
                    {
                        level.bwns_dx = int("0");
                    }
                    if (level.bwns_dx > 63)
                    {
                        level.bwns_dx = 63;
                    }
                    if (level.bwns_dy < int("0"))
                    {
                        level.bwns_dy = int("0");
                    }
                    if (level.bwns_dy > 63)
                    {
                        level.bwns_dy = 63;
                    }
                    level.bwns_ch = getsubstr(level.bwns_dig, level.bwns_hh, level.bwns_hh + 1) + getsubstr(level.bwns_dig, level.bwns_hl, level.bwns_hl + 1) + getsubstr(level.bwns_dig, level.bwns_dx, level.bwns_dx + 1) + getsubstr(level.bwns_dig, level.bwns_dy, level.bwns_dy + 1);
                    level.bwns_cov++;
                }
                level.bwns_line = level.bwns_line + level.bwns_ch;
                if (level.bwns_q % 48 == int("0"))
                {
                    wait 0.05;
                }
            }
            bwns_set("p" + level.bwns_pi + "_" + level.bwns_j, level.bwns_line);
            bwns_set("next", "" + level.bwns_pi + " " + (level.bwns_j + 1));
            if (level.bwns_j % 4 == 3 || level.bwns_j == level.bwns_ny - 1)
            {
                bwns_save();
            }
            bwns_st("running: pass " + (level.bwns_pi + 1) + "/" + level.bwns_zf.size + " (z " + int(level.bwns_pz) + ") row " + (level.bwns_j + 1) + "/" + level.bwns_ny + ", navmesh cells " + level.bwns_cov + ", " + int((gettime() - level.bwns_t0) / 1000) + " s");
            level.bwns_dv = getdvar("bw_nav_stop");
            if (isdefined(level.bwns_dv) && level.bwns_dv == "1")
            {
                level.bwns_stop = " (stopped by bw_nav_stop)";
                break;
            }
            wait 0.05;
        }
        if (level.bwns_stop == "")
        {
            bwns_set("next", "" + (level.bwns_pi + 1) + " " + int("0"));
        }
    }
    level.bwns_sum = level.bwns_cov + " navmesh cells, " + level.bwns_q + " queries, " + level.bwns_nx + " x " + level.bwns_ny + " x " + level.bwns_zf.size + " passes, " + int((gettime() - level.bwns_t0) / 1000) + " s" + level.bwns_stop;
    if (level.bwns_stop == "")
    {
        bwns_set("done", "1");
    }
    bwns_set("summary", level.bwns_sum);
    bwns_save();
    bwns_dbg("summary " + level.bwns_sum);
    if (level.bwns_stop == "")
    {
        bwns_st("done: " + level.bwns_sum);
    }
    else
    {
        bwns_st("stopped: " + level.bwns_sum);
    }
}
'''


def project_area(proj, margin=1024.0, step=128.0):
    """BO7 box (x0, y0, x1, y1) around every room at the project's anchor / yaw + margin, and the distinct floor
    heights (BO7, rounded to 64) of its rooms - a survey area that covers the whole layout as it sits now"""
    xs, ys, zs = [], [], set()
    for r in plan_rooms(proj)[0]:
        b = r["bounds"]
        for x in (b["x0"], b["x1"]):
            for y in (b["y0"], b["y1"]):
                p = M.to_bo7(proj, x, y, b.get("floor_z", proj["anchor_bo3"][2]))
                xs.append(p[0])
                ys.append(p[1])
        zs.add(int(round(M.to_bo7(proj, b["x0"], b["y0"], b.get("floor_z", 0))[2] / 64.0) * 64))
    q = lambda v: math.floor(v / step) * step  # noqa: E731
    return ((q(min(xs) - margin), q(min(ys) - margin), q(max(xs) + margin + step), q(max(ys) + margin + step)),
            sorted(zs))


def merge_heights(zs, gap=256):
    """fewer passes: heights closer than gap join (the row retry follows the ground between them)"""
    out = []
    for z in sorted(zs):
        if not out or z - out[-1] > gap:
            out.append(z)
    return out


def build(host, area, step=128.0, zs=None, out_dir=MOD_DIR, compile_it=True, log=print):
    """write the survey mod for host over area (x0, y0, x1, y1). zs = heights to ask at (one pass each); None = the
    player's height at the start. -> {"mod_dir", "gsc", "cols", "rows", "passes", "est_seconds", "compiled"}"""
    x0, y0, x1, y1 = [float(v) for v in area]
    x0, x1 = min(x0, x1), max(x0, x1)
    y0, y1 = min(y0, y1), max(y0, y1)
    step = float(step)
    cols = int((x1 - x0) / step) + 1
    rows = int((y1 - y0) / step) + 1
    if cols > MAX_COLS:
        raise ValueError("area is %d cells wide (max %d at step %d): split it or raise --step" % (cols, MAX_COLS, step))
    zstr = " ".join(str(int(round(z))) for z in zs) if zs else "auto"
    passes = len(zs) if zs else 1
    sd = os.path.join(out_dir, "scripts")
    os.makedirs(sd, exist_ok=True)
    gsc = os.path.join(sd, "zm_bw_nav_survey.gsc")
    src = (GSC.replace("@HOST@", host).replace("@AREA@", "%d %d %d %d" % (x0, y0, x1, y1))
           .replace("@STEP@", str(int(step))).replace("@ZS@", zstr).replace("@MAXCOLS@", str(MAX_COLS))
           .replace("@MADE@", now()))
    with open(gsc, "w", encoding="utf-8", newline="\n") as f:
        f.write(src)
    with open(os.path.join(out_dir, "mod.json"), "w", encoding="utf-8", newline="\n") as f:
        json.dump({"name": "Blackwing Nav Survey (test only)", "version": "1", "author": "Blackwing"}, f)
    # ~48 queries per 0.05 s wait + 0.05 s per row, up to 2 queries per cell
    est = int(passes * (cols * rows * 1.3 / 48 * 0.05 + rows * 0.1)) + 15
    log("nav survey mod for %s: area %d %d .. %d %d, step %d, %d x %d cells, heights %s -> %s (~%d s in game)" % (
        host, x0, y0, x1, y1, step, cols, rows, zstr, out_dir, est))
    ok = None
    if compile_it:
        ok = geo.compile_check(gsc)
    return {"mod_dir": out_dir, "gsc": gsc, "cols": cols, "rows": rows, "passes": passes, "heights": zstr,
            "est_seconds": est, "compiled": ok, "store": os.path.join(STORE_DIR, host + ".json"),
            "status_dvars": STATUS_DVARS}


def build_for_project(project, margin=1024.0, step=128.0, log=print, compile_it=True):
    """one-call button: the survey mod for a project's host, over its layout at its anchor (+ margin), one pass per
    floor height band. project = path or dict. -> build() result"""
    proj = M.load_project(project) if isinstance(project, str) else project
    area, zs = project_area(proj, margin, step)
    return build(proj["bo7map"], area, step, merge_heights(zs), MOD_DIR, compile_it, log)


# ===================================================================================================== collect
def _dig2(ch):
    return DIG.index(ch[0]) * 64 + DIG.index(ch[1])


def decode_store(vals):
    """one in-game survey store -> (meta, {(x, y): [(nx, ny, nz), ..] or []}) for the rows it finished"""
    area = [float(v) for v in str(vals["meta_area"]).split()]
    step = float(vals["meta_step"])
    zs = [float(v) for v in str(vals["meta_zs"]).split()]
    cols, nrows = int(vals["meta_cols"]), int(vals["meta_rows"])
    done = str(vals.get("done", "0")) == "1"
    nxt = [int(v) for v in str(vals.get("next", "0 0")).split()] if not done else [len(zs), 0]
    pts = {}
    rows_done = 0
    for pi, pz in enumerate(zs):
        for j in range(nrows):
            if (pi, j) >= tuple(nxt):
                break
            line = vals.get("p%d_%d" % (pi, j))
            if not isinstance(line, str):
                continue
            rows_done += 1
            y = area[1] + j * step
            for i in range(min(cols, len(line) // 4)):
                x = area[0] + i * step
                lst = pts.setdefault((x, y), [])
                ch = line[i * 4:i * 4 + 4]
                if "." in ch or any(c not in DIG for c in ch):
                    continue
                nz = pz + (_dig2(ch[:2]) - 2048) * 8.0
                nx = x + (DIG.index(ch[2]) - 32) * 2.0
                ny = y + (DIG.index(ch[3]) - 32) * 2.0
                if all(abs(nz - o[2]) > 32 for o in lst):
                    lst.append((nx, ny, nz))
    meta = {"kind": "ingame", "sig": vals.get("meta_sig"), "area": area, "step": step, "zs": zs, "cols": cols,
            "rows": nrows, "rows_done": rows_done, "rows_total": nrows * len(zs), "done": done,
            "summary": vals.get("summary"), "mapname": vals.get("mapname")}
    return meta, pts


def probe_points(host):
    """the geo probe's navmesh grids for host -> (meta, {(x, y): [(x, y, z)] or []}); the probe stores the height per
    cell (no navmesh x / y): the nav point is the cell point"""
    p = M.probe_path(host)
    vals = M.probe_values(host)
    try:
        sg = geo.survey_grid(vals)
    except SystemExit:
        return None, {}
    pts = {}
    st = sg["step"]
    cx0, cy0 = sg["corner"]
    for s in geo.survey_spots(vals):
        o, half = s["origin"], s["n"] * s["step"]
        i0, j0 = int(round((o[0] - half - cx0) / st)), int(round((o[1] - half - cy0) / st))
        for dj in range(2 * s["n"] + 1):
            for di in range(2 * s["n"] + 1):
                pts.setdefault((cx0 + (i0 + di) * st, cy0 + (j0 + dj) * st), [])
    for j, row in enumerate(sg["grid"]):
        for i, v in enumerate(row):
            if v is not None:
                x, y = cx0 + i * st, cy0 + j * st
                pts[(x, y)] = [(x, y, sg["zref"] + v)]
    ok, why = M.probe_valid(host)
    meta = {"kind": "geo_probe", "file": p, "step": st, "valid": ok, "why": why,
            "windows": [[o[0] - h, o[1] - h, o[0] + h, o[1] + h] for o, h in
                        ((s["origin"], s["n"] * s["step"]) for s in geo.survey_spots(vals))]}
    return meta, pts


def _archive_raw(host, log=print):
    """copy kronos\\bw_nav_survey\\<host>.json to data\\nav_survey\\raw\\<host>_<sig hash>.json (one per area)"""
    src = os.path.join(STORE_DIR, host + ".json")
    if not os.path.isfile(src):
        return None
    try:
        vals = M.load_json(src).get("values", {})
    except (OSError, ValueError) as e:
        log("survey store %s unreadable: %s" % (src, e))
        return None
    if vals.get("mapname") and vals["mapname"] != host or "meta_sig" not in vals:
        log("survey store %s is not a %s survey: skipped" % (src, host))
        return None
    os.makedirs(RAW_DIR, exist_ok=True)
    dst = os.path.join(RAW_DIR, "%s_%s.json" % (host, hashlib.md5(str(vals["meta_sig"]).encode()).hexdigest()[:8]))
    shutil.copy2(src, dst)
    return dst


def collect(host, include_probe=True, log=print):
    """merge every in-game survey of host (+ the geo probe grid) -> data\\nav_survey\\<host>.json.
    -> {"path", "points", "nav_points", "sources"}"""
    _archive_raw(host, log)
    sources, merged = [], {}

    def add(pts):
        for k, lst in pts.items():
            cur = merged.setdefault(k, [])
            for n in lst:
                if all(abs(n[2] - o[2]) > 32 for o in cur):
                    cur.append(n)
    for raw in sorted(glob.glob(os.path.join(RAW_DIR, host + "_*.json"))):
        try:
            meta, pts = decode_store(M.load_json(raw).get("values", {}))
        except (OSError, ValueError, KeyError) as e:
            log("  %s: unreadable (%s)" % (os.path.basename(raw), e))
            continue
        meta["file"] = raw
        sources.append(meta)
        add(pts)
        log("  in-game survey %s: %d/%d rows, %d points, %d with navmesh%s" % (
            meta["sig"], meta["rows_done"], meta["rows_total"], len(pts), sum(1 for v in pts.values() if v),
            "" if meta["done"] else "  (NOT finished)"))
    if include_probe:
        meta, pts = probe_points(host)
        if meta:
            sources.append(meta)
            add(pts)
            log("  geo probe %s: %d points, %d with navmesh%s" % (meta["file"], len(pts), sum(1 for v in pts.values() if v),
                                                                  "" if meta["valid"] else "  (probe not valid: %s)" % meta["why"]))
    if not sources:
        log("no navmesh data for %s: no in-game survey (%s) and no geo probe" % (host, STORE_DIR))
    steps = [s["step"] for s in sources] or [128.0]
    out = {"format": "bw_nav_survey", "version": 1, "host": host, "made": now(), "step": min(steps),
           "sources": sources,
           "points": [[k[0], k[1], [[round(c, 1) for c in n] for n in v] or None] for k, v in sorted(merged.items())]}
    os.makedirs(DATA_DIR, exist_ok=True)
    path = os.path.join(DATA_DIR, host + ".json")
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        json.dump(out, f, separators=(",", ":"))
    nnav = sum(1 for v in merged.values() if v)
    log("%s: %d surveyed points, %d on navmesh -> %s" % (host, len(merged), nnav, path))
    return {"path": path, "points": len(merged), "nav_points": nnav, "sources": sources}


# ===================================================================================================== fit
class NavMap:
    """surveyed points + navmesh points of one host, in a 128-unit spatial hash"""

    def __init__(self, host, data):
        self.host = host
        self.step = float(data.get("step", 128.0))
        self.nav = {}           # bucket -> [(nx, ny, nz)]
        self.seen = set()       # buckets with a surveyed point
        self.sources = data.get("sources", [])
        for x, y, lst in data["points"]:
            self.seen.add(self.key(x, y))
            for n in lst or []:
                self.nav.setdefault(self.key(n[0], n[1]), []).append(tuple(n))
        self.points = [n for v in self.nav.values() for n in v]

    @staticmethod
    def key(x, y):
        return (int(math.floor(x / HASH)), int(math.floor(y / HASH)))

    def state(self, x, y, z, xy, tol):
        """'nav' (navmesh within xy sideways and tol up / down), 'none' (surveyed, no such navmesh), 'unknown'"""
        kx, ky = self.key(x, y)
        r = int(math.ceil(xy / HASH))
        xy2 = xy * xy
        seen = False
        for i in range(kx - r, kx + r + 1):
            for j in range(ky - r, ky + r + 1):
                if (i, j) in self.seen:
                    seen = True
                for nx, ny, nz in self.nav.get((i, j), ()):
                    if (nx - x) ** 2 + (ny - y) ** 2 <= xy2 and abs(nz - z) < tol:
                        return "nav"
        return "none" if seen else "unknown"


def load_navmap(host, log=print):
    """data\\nav_survey\\<host>.json (collect); without it the geo probe grid + archived in-game surveys, live"""
    p = os.path.join(DATA_DIR, host + ".json")
    if os.path.isfile(p):
        d = M.load_json(p)
        log("navmesh data: %s (made %s, %d points)" % (p, d.get("made"), len(d["points"])))
        return NavMap(host, d)
    log("navmesh data: no %s yet -> geo probe grid + archived in-game surveys (run collect to save it)" % p)
    sources, merged = [], {}
    for raw in sorted(glob.glob(os.path.join(RAW_DIR, host + "_*.json"))):
        try:
            meta, pts = decode_store(M.load_json(raw).get("values", {}))
        except (OSError, ValueError, KeyError):
            continue
        sources.append(meta)
        for k, v in pts.items():
            merged.setdefault(k, []).extend(v)
    meta, pts = probe_points(host)
    if meta:
        sources.append(meta)
        for k, v in pts.items():
            merged.setdefault(k, []).extend(v)
    return NavMap(host, {"step": 128.0, "sources": sources,
                         "points": [[k[0], k[1], [list(n) for n in v] or None] for k, v in merged.items()]})


def plan_rooms(proj):
    """the rooms the in-game self-test counts: the built plan's (rooms split for the entity budget) when
    data\\maps\\<map>_plan.json exists and has the same BO3 anchor, else the project's -> ([{id, name, level, bounds}], src)"""
    p = os.path.join(M.MAPS_DIR, proj["map"] + "_plan.json")
    if os.path.isfile(p):
        try:
            pl = M.load_json(p)
            if [float(v) for v in pl.get("anchor_bo3", [])] == [float(v) for v in proj["anchor_bo3"]]:
                lv = {r["id"]: r.get("level", 0) for r in proj["rooms"]}

                def level_of(rid):      # split rooms: r64_1, r64_1_1 -> r64
                    while rid not in lv and "_" in rid:
                        rid = rid.rsplit("_", 1)[0]
                    return lv.get(rid)
                return [{"id": r["room"], "name": r.get("display_name", r["room"]), "bounds": r["bounds"],
                         "level": level_of(r["room"])} for r in pl["rooms"]], "plan " + os.path.basename(p)
        except (OSError, ValueError, KeyError):
            pass
    return [{"id": r["id"], "name": r.get("name", r["id"]), "bounds": r["bounds"], "level": r.get("level", 0)}
            for r in proj["rooms"]], "project rooms"


def room_points(proj, rooms):
    """per room: 5 floor points (centre + half-way to the corners) as (dx, dy, dz) from the BO3 anchor"""
    a = proj["anchor_bo3"]
    out = []
    for r in rooms:
        b = r["bounds"]
        cx, cy = (b["x0"] + b["x1"]) / 2.0, (b["y0"] + b["y1"]) / 2.0
        hx, hy = (b["x1"] - b["x0"]) / 2.0, (b["y1"] - b["y0"]) / 2.0
        dz = b.get("floor_z", a[2]) - a[2]
        out.append([(cx + fx * hx - a[0], cy + fy * hy - a[1], dz)
                    for fx, fy in ((0, 0), (0.5, 0.5), (0.5, -0.5), (-0.5, 0.5), (-0.5, -0.5))])
    return out


def _rot(pts, yaw):
    return [[geo.rot_z(p, yaw) for p in rp] for rp in pts]


def score(nm, rpts_rot, a7, xy, tol, want_list=False):
    """rooms on navmesh with the BO3 anchor at a7 (points already turned by the yaw)"""
    on, unk, states = 0, 0, []
    for rp in rpts_rot:
        st = "none"
        any_unknown = False
        for dx, dy, dz in rp:
            s = nm.state(a7[0] + dx, a7[1] + dy, a7[2] + dz, xy, tol)
            if s == "nav":
                st = "nav"
                break
            if s == "unknown":
                any_unknown = True
        if st != "nav" and any_unknown:
            st = "unknown"
        on += st == "nav"
        unk += st == "unknown"
        if want_list:
            states.append(st)
    return on, unk, states


def _in_boxes(x, y, boxes):
    return any(b[0] <= x <= b[2] and b[1] <= y <= b[3] for b in boxes)


def fit(project, log=print, yaws=(0,), near=None, arena=None, use_arena=True, xy=96.0, tol=300.0, top=5,
        apply=False, out=None, cand_stride=1):
    """rooms with / without host navmesh at the project's anchor, then the best anchor (most rooms on navmesh).
    project = path or project dict. Dry run unless apply (writes a COPY). -> result dict (see keys below)"""
    path = None
    if isinstance(project, str):
        path = project
        proj = M.load_project(project)
    else:
        proj = json.loads(json.dumps(project))
    host = proj["bo7map"]
    nm = load_navmap(host, log)
    rooms, rsrc = plan_rooms(proj)
    rpts = room_points(proj, rooms)
    a7 = [float(v) for v in proj["anchor_bo7"]]
    yaw0 = float(proj.get("yaw", 0))
    on, unk, states = score(nm, _rot(rpts, yaw0), a7, xy, tol, True)
    n = len(rooms)
    log("%s on %s: %d rooms (%s), rule: a room counts when one of 5 floor points has navmesh within %d sideways and "
        "%d up / down" % (proj["map"], host, n, rsrc, xy, tol))
    log("current anchor %s yaw %g: %d/%d rooms on navmesh, %d off, %d outside the surveyed area (unknown)" % (
        " ".join("%d" % v for v in a7), yaw0, on, n, n - on - unk, unk))
    off_rooms = []
    by_level = {}
    for r, st, rp in zip(rooms, states, _rot(rpts, yaw0)):
        lv = r.get("level")
        bl = by_level.setdefault(str(lv), {"on": 0, "off": 0, "unknown": 0})
        bl["on" if st == "nav" else ("unknown" if st == "unknown" else "off")] += 1
        if st != "nav":
            c = rp[0]
            off_rooms.append({"room": r["id"], "name": r["name"], "level": lv, "state": st,
                              "bo7": [round(a7[0] + c[0]), round(a7[1] + c[1]), round(a7[2] + c[2])]})
    for lv in sorted(by_level, key=lambda s: (len(s), s)):
        b = by_level[lv]
        if b["off"] or b["unknown"]:
            log("  level %s: %d on, %d off, %d unknown" % (lv, b["on"], b["off"], b["unknown"]))
    # search region: Survival arena (the start must stay in it), or near the current anchor
    region = None
    ar = (proj.get("import") or {}).get("arena")
    if arena:
        _h, a = M.arena_info(arena, host)
        if a and a.get("center"):
            region = (a["center"][0], a["center"][1], float(a.get("radius", 2500)), "arena " + arena)
        else:
            log("arena %s on %s has no centre (host_arenas.json): not used" % (arena, host))
    elif use_arena and ar and ar.get("center"):
        region = (ar["center"][0], ar["center"][1], float(ar.get("radius", 2500)), "arena " + str(ar.get("name")))
    if near:
        region = (a7[0], a7[1], float(near), "within %d of the current anchor" % near)
    dead = M.host_deadzones(host)
    cands = nm.points[::max(1, int(cand_stride))]
    if region:
        cands = [c for c in cands if math.hypot(c[0] - region[0], c[1] - region[1]) <= region[2]]
    log("anchor search: %d navmesh points%s, yaws %s, %d dead-zone boxes avoided" % (
        len(cands), " (%s)" % region[3] if region else " (whole host)", ",".join("%g" % y for y in yaws), len(dead)))
    if any(float(y) % 360 for y in yaws):
        log("  NOTE: the loader only uses yaw 0 today (turned tiles lose player collision): other yaws are for info")
    t0 = time.time()
    best = []
    ndead = 0
    for yaw in yaws:
        rr = _rot(rpts, yaw)
        flat = [p for rp in rr for p in rp]
        for cx, cy, cz in cands:
            if dead and any(_in_boxes(cx + p[0], cy + p[1], dead) for p in flat):
                ndead += 1
                continue
            s_on, s_unk, _ = score(nm, rr, (cx, cy, cz), xy, tol)
            best.append((s_on, -s_unk, -math.hypot(cx - a7[0], cy - a7[1]), (round(cx), round(cy), round(cz)), yaw))
    best.sort(key=lambda b: (-b[0], -b[1], -b[2]))
    picks = []
    for b in best:          # top picks at least 512 apart
        if any(math.hypot(b[3][0] - p[3][0], b[3][1] - p[3][1]) < 512 and b[4] == p[4] for p in picks):
            continue
        picks.append(b)
        if len(picks) >= top:
            break
    log("searched in %.1f s (%d spots skipped: a room point in a host dead zone)" % (time.time() - t0, ndead))
    res_best = []
    for b in picks:
        res_best.append({"anchor_bo7": list(b[3]), "yaw": b[4], "rooms_on": b[0], "unknown": -b[1],
                         "moved": round(-b[2])})
        log("  anchor %6d %6d %5d yaw %3g: %d/%d rooms on navmesh (%d unknown), %d from the current anchor" % (
            b[3][0], b[3][1], b[3][2], b[4], b[0], n, -b[1], -b[2]))
    result = {"project": path or proj["map"], "host": host, "rooms": n, "room_source": rsrc,
              "current": {"anchor_bo7": a7, "yaw": yaw0, "rooms_on": on, "off": n - on - unk, "unknown": unk,
                          "by_level": by_level, "rooms_off": off_rooms},
              "best": res_best, "region": region[3] if region else None, "sources": [
                  {k: s.get(k) for k in ("kind", "file", "sig", "done", "valid")} for s in nm.sources],
              "applied": None}
    if unk:
        log("  %d rooms are outside every survey: survey them with  nav_survey.py build --project %s  (then collect)"
            % (unk, path or proj["map"]))
    if apply and res_best:
        b = res_best[0]
        if b["rooms_on"] <= on:
            log("apply: the best anchor is no better than the current one (%d <= %d): nothing written" % (b["rooms_on"], on))
        else:
            cp = json.loads(json.dumps(proj))
            cp["map"] = (proj["map"] + "_nf")[:40]
            cp["title"] = proj.get("title", proj["map"]) + " (nav fit)"
            cp["anchor_bo7"], cp["yaw"] = [float(v) for v in b["anchor_bo7"]], b["yaw"]
            cp["anchor_note"] = "nav_survey fit %s: %d/%d rooms on host navmesh (was %d at %s)" % (
                now(), b["rooms_on"], n, on, " ".join("%d" % v for v in a7))
            cp.setdefault("log", []).append(cp["anchor_note"])
            dst = out or os.path.join(M.MAPS_DIR, proj["map"] + "_navfit.json")
            if path and os.path.abspath(dst) == os.path.abspath(path):
                raise ValueError("--out must not be the original project")
            M.save_project(cp, dst)
            result["applied"] = dst
            log("apply: wrote the copy %s (map key %s); the original is unchanged" % (dst, cp["map"]))
    return result


# ===================================================================================================== CLI
def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("build", help="write the in-game survey mod (staging only)")
    b.add_argument("--host", help="BO7 host map (default: the project's)")
    b.add_argument("--area", nargs=4, type=float, metavar=("X0", "Y0", "X1", "Y1"))
    b.add_argument("--project", help="survey the area of this Map Maker project at its anchor (+ --margin)")
    b.add_argument("--margin", type=float, default=1024.0)
    b.add_argument("--step", type=float, default=128.0)
    b.add_argument("--z", nargs="+", type=float, help="heights to ask at (one pass each); default: the project's "
                                                      "floor heights, else the player's height")
    b.add_argument("--out", default=MOD_DIR)
    b.add_argument("--no-compile", action="store_true")
    c = sub.add_parser("collect", help="survey store(s) + geo probe -> data\\nav_survey\\<host>.json")
    c.add_argument("--host")
    c.add_argument("--all", action="store_true")
    c.add_argument("--no-probe", action="store_true")
    f = sub.add_parser("fit", help="rooms on host navmesh now + the best anchor (dry run)")
    f.add_argument("project")
    f.add_argument("--yaws", default="0", help="comma list, e.g. 0,90,180,270 (the loader only uses 0)")
    f.add_argument("--near", type=float, help="search only within this distance of the current anchor")
    f.add_argument("--arena", help="search only in this Survival arena (host_arenas.json)")
    f.add_argument("--no-arena", action="store_true", help="ignore the project's saved arena")
    f.add_argument("--xy", type=float, default=96.0, help="navmesh within this sideways (grid 128: 96)")
    f.add_argument("--tol", type=float, default=300.0)
    f.add_argument("--top", type=int, default=5)
    f.add_argument("--stride", type=int, default=1, help="try every Nth navmesh point (faster)")
    f.add_argument("--apply", action="store_true", help="write the best anchor into a COPY of the project")
    f.add_argument("--out")
    f.add_argument("--json", help="also write the result dict here")
    a = ap.parse_args(argv)
    if a.cmd == "build":
        zs = a.z
        host = a.host
        area = a.area
        if a.project:
            proj = M.load_project(a.project)
            host = host or proj["bo7map"]
            parea, pzs = project_area(proj, a.margin, a.step)
            area = area or parea
            zs = zs or merge_heights(pzs)
        if not host or not area:
            ap.error("build needs --host and --area (or --project)")
        r = build(host, area, a.step, zs, a.out, not a.no_compile)
        print("install: copy %s into kronos\\mods (test only), start a match on %s, wait ~%d s after load; "
              "then: nav_survey.py collect --host %s; park the mod again" % (r["mod_dir"], host, r["est_seconds"], host))
        return 0 if r["compiled"] is not False else 1
    if a.cmd == "collect":
        hosts = [a.host] if a.host else []
        if a.all:
            hosts = sorted({os.path.basename(p)[:-5] for p in glob.glob(os.path.join(STORE_DIR, "zm_*.json"))} |
                           {os.path.basename(p)[:-5] for p in glob.glob(os.path.join(M.PROBE_DIR, "zm_*.json"))})
        if not hosts:
            ap.error("collect needs --host or --all")
        for h in hosts:
            collect(h, not a.no_probe)
        return 0
    if a.cmd == "fit":
        r = fit(a.project, yaws=[float(v) for v in a.yaws.split(",")], near=a.near, arena=a.arena,
                use_arena=not a.no_arena, xy=a.xy, tol=a.tol, top=a.top, apply=a.apply, out=a.out,
                cand_stride=a.stride)
        if a.json:
            with open(a.json, "w", encoding="utf-8") as fh:
                json.dump(r, fh, indent=1)
        return 0


if __name__ == "__main__":
    sys.exit(main())
