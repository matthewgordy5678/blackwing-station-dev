r"""wall_piece_check.py - WALL PIECE CHECKER (12-01): which BO7 brushes really block the player when cloned.

Imported maps get their invisible walls by CLONING stock BO7 script_brushmodels of a size class (e.g. '58x41x144').
Some census brushes of a class have no player collision through their middle, so every wall built from their clones
lets players walk through (11-30 Tantive 0/5 blocked; 12-01 Harvest Barn on Kowakujo: 58x41x144 source at
-396 -18831 pushed 370/370 straight through). This tool proves, once per BO7 host map, which sources block.

  1. build   -> test mod <staging>\mods\bw_wall_piece_check (one GSC). It runs by itself on every host map it has a
                class list for: census like the import loader, then for every census brush of every wall class (up to
                --max per class) clones it on open host ground next to the host's start spot and pushes the host into
                it along x and along y (solid push, then the same push with the clone notsolid = control). Plus an
                open-ground reference push per axis (no clone). Same push as the pack self-test (setvelocity 260,
                1.5 s; blocks = solid push 40+ short of the open one or under 0.4 of it; control must reach 290).
  2. read    -> after the match: reads kronos\bw_wpc\<bo7map>.json (nengine store) and/or the status lines in
                cod25\poi_reg.log ('blackwing status: bw_wpc_res = ...') and writes data\wall_sources\<bo7map>.json.
  3. apply   -> writes the proven source into the shared store kronos\geo_imp_cfg\settings.json as
                "<key>_src_<class>" = "x y z" (the import loader prefers it, see map_import.gen_import_gsc). DRY RUN
                unless --apply.
  4. check   -> before building a map: warns when a class its walls use has no proven-blocking source on its host.

Module use (Map Maker / Studio):  import wall_piece_check as WPC
  WPC.build(log=print) -> dict         WPC.read_results(log=print) -> dict
  WPC.apply(keys=None, bo7map=None, write=False, log=print) -> dict
  WPC.check(project_or_path, log=print) -> {"ok", "host", "classes", "warnings", ...}

CLI (py -3.12 -I wall_piece_check.py ...):
  build [--max 12] [--no-compile]        read [--map zm_sat_hornet] [--log PATH]
  apply (--keys k1,k2 | --map M) [--apply]                check <project.json>
Test only: the mod goes to STAGING; copy it into kronos\mods for one solo match on the host, then remove it again.
"""
import argparse
import glob
import json
import os
import re
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE) if HERE not in sys.path else None
import bw_paths  # noqa: E402
import bo3_room_to_bo7_geo as geo  # noqa: E402
import map_maker_core as M  # noqa: E402

MOD_NAME = "bw_wall_piece_check"
GSC_NAME = "zm_bw_wall_piece_check.gsc"
STORE = "bw_wpc"                       # nengine store -> kronos\bw_wpc\<bo7map>.json
STATUS_DVARS = ["bw_wpc_st", "bw_wpc_res"]   # add these to blackwing_statuslog_post.lua S.dvars
OUT_DIR = os.path.join(M.PROTO, "data", "wall_sources")
SHARED_CFG = os.path.join(M.KRONOS, "geo_imp_cfg", "settings.json")
LOG_FILE = os.path.join(bw_paths.cod25(), "poi_reg.log")
MAX_PER_CLASS = 12
CONTROL_MIN = 290        # the open (notsolid) push must travel this far (clone 140 ahead + 150 past it)


def _mi():
    import map_import as MI          # heavy import, only when needed (host list, titles)
    return MI


def mod_dir():
    return os.path.join(bw_paths.staging(), "mods", MOD_NAME)


def live_dir():
    return os.path.join(M.KRONOS, "mods", MOD_NAME)


def out_path(bo7map):
    return os.path.join(OUT_DIR, bo7map + ".json")


def host_title(bo7map):
    try:
        return _mi().HOST_TITLES.get(bo7map, bo7map)
    except Exception:
        return bo7map


# ===================================================================================================== classes per host
def plan_classes(key):
    """size classes the built plan data\\maps\\<key>_plan.json tiles with (None = no plan)"""
    p = os.path.join(M.MAPS_DIR, key + "_plan.json")
    try:
        j = M.load_json(p)
    except (OSError, ValueError):
        return None
    if "rooms" not in j:
        return None
    return sorted({t["cls"] for r in j["rooms"] for t in r.get("tiles", []) if not str(t.get("cls", "m:")).startswith("m:")})


def catalog_classes(bo7map):
    """the host's player-tested wall classes (geo probe catalog, same as the importer uses)"""
    try:
        cat, _d = geo.load_catalog(M.probe_path(bo7map), False)
    except (SystemExit, OSError, ValueError):
        return []
    return sorted(c["key"] for c in cat if not c["key"].startswith("m:"))


def projects():
    """(key, bo7map, path) of every Map Maker project in data\\maps"""
    out = []
    for p in sorted(glob.glob(os.path.join(M.MAPS_DIR, "*.json"))):
        if p.endswith("_plan.json"):
            continue
        try:
            j = M.load_json(p)
        except (OSError, ValueError):
            continue
        if isinstance(j, dict) and j.get("format") == "blackwing_map_maker" and j.get("map") and j.get("bo7map"):
            out.append((j["map"], j["bo7map"], p))
    return out


def host_classes(log=print):
    """{bo7map: [classes]}: every probed host's catalog + every class a project's plan on it uses"""
    hosts = {}
    try:
        for h in _mi().probed_hosts(log=lambda s: None):
            hosts.setdefault(h, set()).update(catalog_classes(h))
    except Exception as e:  # noqa: BLE001
        log("host list: %s" % e)
    for key, h, _p in projects():
        pc = plan_classes(key)
        if pc:
            hosts.setdefault(h, set()).update(pc)
    return {h: sorted(c) for h, c in sorted(hosts.items()) if c}


# ===================================================================================================== GSC
GSC = r'''// zm_bw_wall_piece_check.gsc (GENERATED by blackwing_bo7_prototype/tools/wall_piece_check.py - do not hand edit)
// WALL PIECE CHECKER: on a host map with a class list below, clones every census brush of each wall size class on
// open ground next to the host's start and pushes the host into it along x and y (solid push, then open control push).
// TEST ONLY: install for one solo match on the host map, then remove. Off: dvar bw_wpc_off 1. All classes: bw_wpc_all 1.
// Results: dvars bw_wpc_st / bw_wpc_res (status log) + store kronos\bw_wpc\<map>.json. Kronos rules: no literal 0,
// state on level fields only.
@USINGS@
autoexec bw_wpc_autoexec()
{
    level thread bw_wpc_main();
}

bw_wpc_rows()
{
    r = [];
@ROWS@
    return r;
}

// a status dvar line (the status log reads every 2 s: never two values within 2.2 s)
bw_wpc_say(dv, msg)
{
    level.wpc_sdv = dv;
    level.wpc_smsg = msg;
    if (!isdefined(level.wpc_slast))
    {
        level.wpc_slast = -10000;
    }
    level.wpc_swait = 2200 - (gettime() - level.wpc_slast);
    if (level.wpc_swait > 1)
    {
        wait level.wpc_swait / 1000;
    }
    if (level.wpc_sdv == "res")
    {
        setdvar(@"bw_wpc_res", level.wpc_smsg);
    }
    else
    {
        setdvar(@"bw_wpc_st", level.wpc_smsg);
        nengine_store_set("@STORE@", "status", level.wpc_smsg);
        nengine_store_save("@STORE@", level.wpc_map);
    }
    level.wpc_slast = gettime();
}

bw_wpc_main()
{
    wait 2;
    level.wpc_map = "";
    if (isdefined(level.script))
    {
        level.wpc_map = "" + level.script;
    }
    if (level.wpc_map == "")
    {
        level.wpc_map = getdvar(@"mapname", "");
    }
    if (getdvarint(@"bw_wpc_off", int("0")) == 1)
    {
        return;
    }
    level.wpc_rows = bw_wpc_rows();
    level.wpc_want = [];
    for (level.wpc_i = int("0"); level.wpc_i < level.wpc_rows.size; level.wpc_i++)
    {
        level.wpc_f = strtok(level.wpc_rows[level.wpc_i], "|");
        if (level.wpc_f.size >= 2 && level.wpc_f[int("0")] == level.wpc_map)
        {
            level.wpc_want = strtok(level.wpc_f[1], " ");
        }
    }
    level.wpc_all = getdvarint(@"bw_wpc_all", int("0"));
    if (level.wpc_want.size == int("0") && level.wpc_all != 1)
    {
        setdvar(@"bw_wpc_st", "wpc " + level.wpc_map + ": no wall class list for this map (set bw_wpc_all 1 to test every class)");
        return;
    }
    level.wpc_run = "" + (100000 + randomint(899999));
    level.wpc_max = getdvarint(@"bw_wpc_max", @MAX@);
    level.wpc_cap = getdvarint(@"bw_wpc_cap", 790);
    // a live host, then 20 s for the match to settle
    level.wpc_z = int("0");
    for (level.wpc_w = int("0"); level.wpc_w < 300; level.wpc_w++)
    {
        if (isdefined(level.players) && level.players.size > level.wpc_z && isalive(level.players[level.wpc_z]))
        {
            break;
        }
        wait 1;
    }
    level.wpc_sh = level.players[int("0")];
    if (!isdefined(level.wpc_sh) || !isalive(level.wpc_sh))
    {
        setdvar(@"bw_wpc_st", "wpc " + level.wpc_map + ": FAIL no live host");
        return;
    }
    iprintlnbold("WALL PIECE CHECK: starts in 20 s - do not touch the controls until it says DONE");
    bw_wpc_say("st", "R " + level.wpc_run + " " + level.wpc_map + " armed: starts in 20 s");
    wait 18;
    level.wpc_sh = level.players[int("0")];
    if (!isdefined(level.wpc_sh) || !isalive(level.wpc_sh))
    {
        bw_wpc_say("st", "R " + level.wpc_run + " " + level.wpc_map + " FAIL host died");
        return;
    }
    level.wpc_t0 = gettime();
    level.wpc_shome = level.wpc_sh.origin;
    level.wpc_sh.ignoreme = int("1");
    nengine_store_set("@STORE@", "run", level.wpc_run);
    nengine_store_set("@STORE@", "map", level.wpc_map);
    nengine_store_set("@STORE@", "done", "0");
    bw_wpc_census();
    if (level.wpc_all == 1)
    {
        level.wpc_want = getarraykeys(level.wpc_clsall);
    }
    bw_wpc_spots();
    if (level.wpc_nspot == int("0"))
    {
        level.wpc_sh.ignoreme = int("0");
        bw_wpc_say("st", "R " + level.wpc_run + " " + level.wpc_map + " FAIL no open navmesh line (140 + 300) next to the host along x or y: move and restart");
        return;
    }
    // open-ground reference push per axis (no clone)
    level.wpc_reft = "";
    for (level.wpc_si = int("0"); level.wpc_si < level.wpc_nspot; level.wpc_si++)
    {
        level.wpc_sg = level.wpc_spg[level.wpc_si];
        level.wpc_sfw = level.wpc_spf[level.wpc_si];
        bw_wpc_push();
        level.wpc_reft = level.wpc_reft + " ref " + level.wpc_spa[level.wpc_si] + " " + int(level.wpc_spm);
        nengine_store_set("@STORE@", "ref_" + level.wpc_spa[level.wpc_si], level.wpc_run + "|" + int(level.wpc_spm) + "|" + int(level.wpc_sg[int("0")]) + " " + int(level.wpc_sg[1]) + " " + int(level.wpc_sg[2]));
    }
    bw_wpc_say("st", "R " + level.wpc_run + " " + level.wpc_map + " census " + level.wpc_nb + " brushes;" + level.wpc_reft + "; testing " + level.wpc_want.size + " classes");
    level.wpc_n = int("0");
    level.wpc_seq = int("0");
    level.wpc_buf = "";
    level.wpc_bufn = int("0");
    level.wpc_nblk = int("0");
    for (level.wpc_ci = int("0"); level.wpc_ci < level.wpc_want.size; level.wpc_ci++)
    {
        level.wpc_cls = level.wpc_want[level.wpc_ci];
        if (!isdefined(level.wpc_clsall[level.wpc_cls]))
        {
            bw_wpc_row("-", "missing");
            continue;
        }
        level.wpc_list = level.wpc_clsall[level.wpc_cls];
        for (level.wpc_si2 = int("0"); level.wpc_si2 < level.wpc_list.size && level.wpc_si2 < level.wpc_max; level.wpc_si2++)
        {
            level.wpc_src = level.wpc_list[level.wpc_si2];
            if (!isdefined(level.wpc_src))
            {
                continue;
            }
            for (level.wpc_si = int("0"); level.wpc_si < level.wpc_nspot; level.wpc_si++)
            {
                bw_wpc_clone_test();
            }
        }
        bw_wpc_flush();
    }
    bw_wpc_flush();
    if (isdefined(level.wpc_sh) && isalive(level.wpc_sh))
    {
        level.wpc_sh setorigin(level.wpc_shome);
        level.wpc_sh.ignoreme = int("0");
    }
    nengine_store_set("@STORE@", "n", "" + level.wpc_n);
    nengine_store_set("@STORE@", "done", "1");
    bw_wpc_say("st", "R " + level.wpc_run + " " + level.wpc_map + " DONE " + level.wpc_n + " pushes, " + level.wpc_nblk + " blocked, " + int((gettime() - level.wpc_t0) / 1000) + " s");
    iprintlnbold("WALL PIECE CHECK DONE: " + level.wpc_n + " pushes, " + level.wpc_nblk + " blocked");
}

// every script_brushmodel with zero angles, keyed by its full size "XxYxZ" (same as the import loader's census, so
// index 0 of a class = the brush the loader clones when no saved source is set)
bw_wpc_census()
{
    level.wpc_clsall = [];
    level.wpc_b = getentarray("script_brushmodel", "classname");
    if (!isdefined(level.wpc_b))
    {
        level.wpc_b = [];
    }
    level.wpc_nb = level.wpc_b.size;
    for (level.wpc_i = int("0"); level.wpc_i < level.wpc_b.size; level.wpc_i++)
    {
        level.wpc_e = level.wpc_b[level.wpc_i];
        if (!isdefined(level.wpc_e) || !isdefined(level.wpc_e.angles))
        {
            continue;
        }
        level.wpc_ea = level.wpc_e.angles;
        if (abs(level.wpc_ea[int("0")]) > 0.5 || abs(level.wpc_ea[1]) > 0.5 || abs(level.wpc_ea[2]) > 0.5)
        {
            continue;
        }
        level.wpc_hs = level.wpc_e getboundshalfsize();
        if (!isdefined(level.wpc_hs))
        {
            continue;
        }
        level.wpc_ck = "" + int(level.wpc_hs[int("0")] * 2 + 0.5) + "x" + int(level.wpc_hs[1] * 2 + 0.5) + "x" + int(level.wpc_hs[2] * 2 + 0.5);
        if (!isdefined(level.wpc_clsall[level.wpc_ck]))
        {
            level.wpc_clsall[level.wpc_ck] = [];
        }
        level.wpc_clsall[level.wpc_ck][level.wpc_clsall[level.wpc_ck].size] = level.wpc_e;
    }
}

// up to 2 push lines from the host's start: one along x (+ or -), one along y. A line needs host navmesh 140 and 300
// ahead (within 24). -> level.wpc_spg (start), wpc_spf (direction), wpc_spr (clone spot), wpc_spa ("x" / "y")
bw_wpc_spots()
{
    level.wpc_spg = [];
    level.wpc_spf = [];
    level.wpc_spr = [];
    level.wpc_spa = [];
    level.wpc_nspot = int("0");
    for (level.wpc_ax = int("0"); level.wpc_ax < 2; level.wpc_ax++)
    {
        level.wpc_got = int("0");
        for (level.wpc_sd = int("0"); level.wpc_sd < 2 && level.wpc_got == int("0"); level.wpc_sd++)
        {
            level.wpc_sgn = float("1");
            if (level.wpc_sd == 1)
            {
                level.wpc_sgn = float("-1");
            }
            if (level.wpc_ax == int("0"))
            {
                level.wpc_fw = (level.wpc_sgn, float("0"), float("0"));
            }
            else
            {
                level.wpc_fw = (float("0"), level.wpc_sgn, float("0"));
            }
            level.wpc_p1 = level.wpc_shome + level.wpc_fw * 140;
            level.wpc_p2 = level.wpc_shome + level.wpc_fw * 300;
            level.wpc_n1 = getclosestpointonnavmesh(level.wpc_p1);
            level.wpc_n2 = getclosestpointonnavmesh(level.wpc_p2);
            if (isdefined(level.wpc_n1) && isdefined(level.wpc_n2) && distance2d(level.wpc_n1, level.wpc_p1) < 24 && distance2d(level.wpc_n2, level.wpc_p2) < 24)
            {
                level.wpc_got = int("1");
                level.wpc_spg[level.wpc_nspot] = level.wpc_shome + (float("0"), float("0"), float("8"));
                level.wpc_spf[level.wpc_nspot] = level.wpc_fw;
                level.wpc_spr[level.wpc_nspot] = level.wpc_n1;
                if (level.wpc_ax == int("0"))
                {
                    level.wpc_spa[level.wpc_nspot] = "x";
                }
                else
                {
                    level.wpc_spa[level.wpc_nspot] = "y";
                }
                level.wpc_nspot++;
            }
        }
    }
}

// push the host along level.wpc_sfw for 1.5 s (setvelocity 260) from level.wpc_sg -> level.wpc_spm = distance made
bw_wpc_push()
{
    if (!isdefined(level.wpc_sh) || !isalive(level.wpc_sh))
    {
        level.wpc_spm = float("0");
        return;
    }
    level.wpc_sh setorigin(level.wpc_sg);
    wait 0.3;
    level.wpc_sp0 = level.wpc_sh.origin;
    for (level.wpc_k = int("0"); level.wpc_k < 30; level.wpc_k++)
    {
        if (isdefined(level.wpc_sh) && isalive(level.wpc_sh))
        {
            level.wpc_sh setvelocity(level.wpc_sfw * 260);
        }
        wait 0.05;
    }
    if (!isdefined(level.wpc_sh))
    {
        level.wpc_spm = float("0");
        return;
    }
    level.wpc_sdv = level.wpc_sh.origin - level.wpc_sp0;
    level.wpc_spm = level.wpc_sdv[int("0")] * level.wpc_sfw[int("0")] + level.wpc_sdv[1] * level.wpc_sfw[1];
}

// clone level.wpc_src at push line level.wpc_si (bottom 8 under the ground), solid push then open push
bw_wpc_clone_test()
{
    // entity budget: wait up to 20 s for room under the cap, else skip
    for (level.wpc_bw = int("0"); level.wpc_bw < 20 && getentarray().size > level.wpc_cap; level.wpc_bw++)
    {
        wait 1;
    }
    if (getentarray().size > level.wpc_cap)
    {
        bw_wpc_row(level.wpc_spa[level.wpc_si], "nobudget");
        return;
    }
    if (!isdefined(level.wpc_src))
    {
        return;
    }
    level.wpc_sg = level.wpc_spg[level.wpc_si];
    level.wpc_sfw = level.wpc_spf[level.wpc_si];
    level.wpc_sref = level.wpc_spr[level.wpc_si];
    
    // COLLABORATOR BREAKTHROUGH: Use proven spawn sequence
    // Spawn at FINAL position using donor midpoint (origin-relative, no double-offset)
    level.wpc_src_h = level.wpc_src getboundshalfsize();
    level.wpc_donor_mid = level.wpc_src getboundsmidpoint();
    level.wpc_yaw = 0; // wall pieces are axis-aligned
    
    level.wpc_fwd = anglestoforward((0, level.wpc_yaw, 0));
    level.wpc_off = (level.wpc_donor_mid[0] * level.wpc_fwd[0] - level.wpc_donor_mid[1] * level.wpc_fwd[1],
                      level.wpc_donor_mid[0] * level.wpc_fwd[1] + level.wpc_donor_mid[1] * level.wpc_fwd[0],
                      level.wpc_donor_mid[2]);
    
    level.wpc_c = spawn("script_model", level.wpc_sref - level.wpc_off);
    if (!isdefined(level.wpc_c))
    {
        bw_wpc_row(level.wpc_spa[level.wpc_si], "nospawn");
        return;
    }
    level.wpc_c dontinterpolate();
    level.wpc_c.angles = level.wpc_src.angles + (0, level.wpc_yaw, 0);
    level.wpc_c clonebrushmodeltoscriptmodel(level.wpc_src);
    level.wpc_c solid();
    wait 0.1;
    bw_wpc_push();
    level.wpc_m1 = level.wpc_spm;
    if (isdefined(level.wpc_c))
    {
        level.wpc_c notsolid();
    }
    wait 0.1;
    bw_wpc_push();
    level.wpc_m2 = level.wpc_spm;
    if (isdefined(level.wpc_c))
    {
        level.wpc_c delete();
    }
    if (level.wpc_m2 >= @CONTROL@ && (level.wpc_m1 + 40 < level.wpc_m2 || level.wpc_m1 < level.wpc_m2 * 0.4))
    {
        level.wpc_nblk++;
    }
    bw_wpc_row(level.wpc_spa[level.wpc_si], "" + int(level.wpc_m1) + "/" + int(level.wpc_m2));
}

// one result: store row r<n> = "run|class|index|x y z|targetname|axis|result" + a short item for the bw_wpc_res line
bw_wpc_row(ax, res)
{
    level.wpc_rax = ax;
    level.wpc_rres = res;
    level.wpc_ridx = "-";
    level.wpc_rpos = "-";
    level.wpc_rtn = "-";
    if (level.wpc_rax != "-" && isdefined(level.wpc_src))
    {
        level.wpc_ridx = "" + level.wpc_si2;
        level.wpc_rpos = "" + int(level.wpc_src.origin[int("0")]) + " " + int(level.wpc_src.origin[1]) + " " + int(level.wpc_src.origin[2]);
        if (isdefined(level.wpc_src.targetname))
        {
            level.wpc_rtn = "" + level.wpc_src.targetname;
        }
    }
    nengine_store_set("@STORE@", "r" + level.wpc_n, level.wpc_run + "|" + level.wpc_cls + "|" + level.wpc_ridx + "|" + level.wpc_rpos + "|" + level.wpc_rtn + "|" + level.wpc_rax + "|" + level.wpc_rres);
    nengine_store_set("@STORE@", "n", "" + (level.wpc_n + 1));
    nengine_store_save("@STORE@", level.wpc_map);
    level.wpc_n++;
    level.wpc_buf = level.wpc_buf + "; " + level.wpc_cls + "#" + level.wpc_ridx + " " + level.wpc_rpos + " " + level.wpc_rax + " " + level.wpc_rres;
    level.wpc_bufn++;
    if (level.wpc_bufn >= 5)
    {
        bw_wpc_flush();
    }
}

bw_wpc_flush()
{
    if (level.wpc_bufn == int("0"))
    {
        return;
    }
    level.wpc_out = "R " + level.wpc_run + " " + level.wpc_map + " n" + level.wpc_seq + level.wpc_buf;
    level.wpc_seq++;
    level.wpc_buf = "";
    level.wpc_bufn = int("0");
    bw_wpc_say("res", level.wpc_out);
}
'''


def gen_gsc(hosts, max_per=MAX_PER_CLASS):
    rows = "\n".join('    r[r.size] = "%s|%s";' % (h, " ".join(c)) for h, c in sorted(hosts.items()))
    s = GSC.replace("@USINGS@", geo.USINGS).replace("@ROWS@", rows).replace("@STORE@", STORE)
    s = s.replace("@MAX@", str(int(max_per))).replace("@CONTROL@", str(int(CONTROL_MIN)))
    if re.search(r"(?<![\w.\"])0(?![\w.\"])", re.sub(r'"[^"\n]*"', '""', re.sub(r"//[^\n]*", "", s))):
        raise SystemExit("generated GSC has a literal 0 (Kronos rule)")
    return s


def build(max_per=MAX_PER_CLASS, no_compile=False, log=print):
    """write the test mod into STAGING (never into kronos\\mods) and compile-check it -> result dict"""
    hosts = host_classes(log)
    d = mod_dir()
    os.makedirs(os.path.join(d, "scripts"), exist_ok=True)
    gp = os.path.join(d, "scripts", GSC_NAME)
    with open(gp, "w", encoding="utf-8", newline="\n") as f:
        f.write(gen_gsc(hosts, max_per))
    with open(os.path.join(d, "mod.json"), "w", encoding="utf-8", newline="\n") as f:
        json.dump({"name": "Blackwing Wall Piece Check (test only)", "author": "Blackwing Station", "version": "1",
                   "type": "script", "description": "Proves which stock brushes block the player when cloned (walls "
                   "of imported maps). Built by tools/wall_piece_check.py; one solo match on the host, then remove."},
                  f, indent=4)
    for h, c in hosts.items():
        log("  %-15s %-20s %s" % (h, host_title(h), " ".join(c)))
    log("mod   %s\n  gsc %s (%d bytes)" % (d, gp, os.path.getsize(gp)))
    ok = True
    if not no_compile:
        ok = geo.compile_check(gp) is not False
    log("BUILD %s" % ("OK" if ok else "FAILED"))
    return {"ok": ok, "mod": d, "gsc": gp, "hosts": hosts, "statuslog_names": STATUS_DVARS}


# ===================================================================================================== results
def _blocks(m1, m2):
    """(control_ok, blocks) with the self-test rule"""
    ctrl = m2 >= CONTROL_MIN
    return ctrl, bool(ctrl and (m1 + 40 < m2 or m1 < m2 * 0.4))


def _rows_from_store(path):
    """-> {map: {"run", "rows": [(cls, idx, pos, tn, axis, res)], "refs": {axis: moved}, "done", "status"}}"""
    try:
        v = M.load_json(path).get("values", {})
    except (OSError, ValueError):
        return {}
    run, mp = str(v.get("run", "")), str(v.get("map") or os.path.splitext(os.path.basename(path))[0])
    out = {"run": run, "rows": [], "refs": {}, "done": str(v.get("done", "")) == "1", "status": v.get("status", ""),
           "source": path}
    for k, val in v.items():
        if re.fullmatch(r"r\d+", k) and isinstance(val, str):
            p = val.split("|")
            if len(p) >= 7 and p[0] == run:
                out["rows"].append((int(k[1:]), p[1], p[2], p[3], p[4], p[5], p[6]))
        elif k.startswith("ref_") and isinstance(val, str):
            p = val.split("|")
            if len(p) >= 2 and p[0] == run:
                out["refs"][k[4:]] = int(float(p[1]))
    out["rows"] = [r[1:] for r in sorted(out["rows"])]
    return {mp: out}


ITEM = re.compile(r"^(\S+)#(\S+) (-|-?\d+ -?\d+ -?\d+) (\S+) (\S+)$")


def _rows_from_log(path):
    """the status log lines of the LAST run per map in poi_reg.log"""
    try:
        text = open(path, encoding="utf-8", errors="replace").read()
    except OSError:
        return {}
    runs = {}
    for line in text.splitlines():
        m = re.search(r"blackwing status: bw_wpc_(res|st) = R (\d+) (\S+) (.*)$", line)
        if not m:
            continue
        kind, run, mp, rest = m.groups()
        r = runs.setdefault(mp, {})
        if r.get("run") != run:
            r.clear()
            r.update({"run": run, "rows": [], "refs": {}, "done": False, "status": "", "source": path})
        if kind == "st":
            r["status"] = rest
            r["done"] = r["done"] or rest.startswith("DONE")
            for ax, mv in re.findall(r"ref ([xy]) (-?\d+)", rest):
                r["refs"][ax] = int(mv)
            continue
        for item in rest.split("; ")[1:]:
            im = ITEM.match(item.strip())
            if im:
                cls, idx, pos, ax, res = im.groups()
                r["rows"].append((cls, idx, pos, "-", ax, res))
    return runs


def summarize(bo7map, run):
    """one run's rows -> the wall_sources JSON dict"""
    classes = {}
    for cls, idx, pos, tn, ax, res in run["rows"]:
        c = classes.setdefault(cls, {"sources": {}, "status": "untested"})
        if idx == "-":
            c["status"] = "missing"         # no census brush of this size on the host
            continue
        s = c["sources"].setdefault(idx, {"index": int(idx), "origin": [int(t) for t in pos.split()] if pos != "-" else None,
                                          "targetname": tn if tn != "-" else "", "census_first": idx == "0",
                                          "pushes": []})
        if tn != "-" and not s["targetname"]:
            s["targetname"] = tn
        m = re.fullmatch(r"(-?\d+)/(-?\d+)", res)
        if m:
            m1, m2 = int(m.group(1)), int(m.group(2))
            ctrl, blk = _blocks(m1, m2)
            s["pushes"].append({"axis": ax, "solid": m1, "open": m2, "control_ok": ctrl, "blocks": blk})
        else:
            s["pushes"].append({"axis": ax, "skipped": res})
    for cls, c in classes.items():
        srcs = sorted(c["sources"].values(), key=lambda s: s["index"])
        for s in srcs:
            valid = [p for p in s["pushes"] if p.get("control_ok")]
            s["blocks"] = None if not valid else all(p["blocks"] for p in valid)
        c["sources"] = srcs
        good = [s for s in srcs if s["blocks"]]
        first = next((s for s in good if s["census_first"]), None) or (good[0] if good else None)
        c["best"] = " ".join(str(t) for t in first["origin"]) if first else None
        if c["status"] != "missing":
            c["status"] = "proven" if good else ("none_block" if any(s["blocks"] is False for s in srcs) else "untested")
    return {"format": "blackwing_wall_sources", "version": 1, "bo7map": bo7map, "host_title": host_title(bo7map),
            "updated": M.now(), "run": run["run"], "run_done": run["done"], "run_status": run.get("status", ""),
            "read_from": run.get("source", ""), "reference": run["refs"], "control_min": CONTROL_MIN, "classes": classes}


def read_results(bo7map=None, log_path=None, write=True, log=print):
    """store files (kronos\\bw_wpc\\*.json) first, poi_reg.log for maps the store does not have -> data\\wall_sources.
    Classes of an earlier run that this run did not test are kept."""
    runs = {}
    for p in glob.glob(os.path.join(M.KRONOS, STORE, "*.json")):
        runs.update({k: v for k, v in _rows_from_store(p).items() if v["rows"]})
    for mp, r in _rows_from_log(log_path or LOG_FILE).items():
        if r["rows"] and mp not in runs:
            runs[mp] = r
    res = {}
    for mp, r in sorted(runs.items()):
        if bo7map and mp != bo7map:
            continue
        j = summarize(mp, r)
        old = {}
        try:
            old = M.load_json(out_path(mp)).get("classes", {})
        except (OSError, ValueError):
            pass
        for cls, c in old.items():
            j["classes"].setdefault(cls, c)
        res[mp] = j
        for cls, c in sorted(j["classes"].items()):
            bad = sum(1 for s in c.get("sources", []) if s.get("blocks") is False)
            gd = sum(1 for s in c.get("sources", []) if s.get("blocks"))
            log("  %s %-14s %-10s %d block, %d let through, best %s" % (mp, cls, c["status"], gd, bad, c.get("best")))
        if write:
            os.makedirs(OUT_DIR, exist_ok=True)
            with open(out_path(mp), "w", encoding="utf-8", newline="\n") as f:
                json.dump(j, f, indent=1)
            log("wrote %s (run %s%s)" % (out_path(mp), r["run"], "" if r["done"] else ", NOT finished"))
    if not res:
        log("no wall piece check results found (store %s, log %s)" % (os.path.join(M.KRONOS, STORE), log_path or LOG_FILE))
    return res


def load_results(bo7map):
    try:
        return M.load_json(out_path(bo7map))
    except (OSError, ValueError):
        return None


# ===================================================================================================== shared store
def _shared():
    try:
        return M.load_json(SHARED_CFG)
    except (OSError, ValueError):
        return {"dvars": {}, "values": {}, "version": 1}


def _src_of(c, xyz):
    """the tested source at saved 'x y z' (loader match: 2D distance under 4) or None"""
    try:
        x, y = [float(t) for t in str(xyz).split()[:2]]
    except ValueError:
        return None
    for s in c.get("sources", []):
        o = s.get("origin")
        if o and abs(o[0] - x) < 4 and abs(o[1] - y) < 4:
            return s
    return None


def apply(keys=None, bo7map=None, write=False, log=print):
    """write the proven source of each class into the shared store for pack keys (default: every project on bo7map).
    DRY RUN unless write=True. -> {"changes": [(store_key, old, new)], "written": bool}"""
    projs = projects()
    want = []
    for key, h, _p in projs:
        if (keys and key in keys) or (not keys and bo7map and h == bo7map):
            want.append((key, h))
    for k in keys or []:
        if k not in [w[0] for w in want]:
            if bo7map:
                want.append((k, bo7map))       # a pack key without a project (e.g. a draft): host from --map
            else:
                log("  %s: no project in %s and no --map: skipped" % (k, M.MAPS_DIR))
    shared = _shared()
    vals = shared.setdefault("values", {})
    changes = []
    for key, h in want:
        res = load_results(h)
        if not res:
            log("  %s: host %s never checked (no %s)" % (key, h, out_path(h)))
            continue
        classes = plan_classes(key) or sorted(res.get("classes", {}))
        for cls in classes:
            c = res.get("classes", {}).get(cls)
            sk = "%s_src_%s" % (key, cls)
            cur = vals.get(sk)
            if not c or not c.get("best"):
                log("  %s %s: no proven source (%s)" % (key, cls, c.get("status") if c else "not tested"))
                continue
            cs = _src_of(c, cur) if cur else None
            if cur and cs and cs.get("blocks"):
                log("  %s %s: saved %s already blocks" % (key, cls, cur))
                continue
            first = next((s for s in c["sources"] if s.get("census_first")), None)
            if not cur and first and first.get("blocks") and c["best"] == " ".join(str(t) for t in first["origin"]):
                log("  %s %s: the loader's default (census first) already blocks" % (key, cls))
                continue
            changes.append((sk, cur, c["best"]))
            log("  %s %s: %s -> %s%s" % (key, cls, cur or "(default)", c["best"], "" if write else "   [dry run]"))
    if write and changes:
        for sk, _o, n in changes:
            vals[sk] = n
        os.makedirs(os.path.dirname(SHARED_CFG), exist_ok=True)
        with open(SHARED_CFG, "w", encoding="utf-8", newline="\n") as f:
            json.dump(shared, f, indent=4)
        log("wrote %d source(s) into %s" % (len(changes), SHARED_CFG))
    elif changes:
        log("dry run: %d change(s); add --apply to write %s" % (len(changes), SHARED_CFG))
    return {"changes": changes, "written": bool(write and changes)}


# ===================================================================================================== pre-build check
def check(project, log=print):
    """warn before a build when a wall class of the project has no proven-blocking source on its host.
    project = Map Maker project dict or path. -> {"ok", "key", "host", "classes": {cls: status}, "warnings": [...]}"""
    proj = M.load_project(project) if isinstance(project, str) else project
    key, host = proj["map"], proj["bo7map"]
    classes = plan_classes(key)
    from_plan = classes is not None
    if not classes:
        classes = catalog_classes(host)
    res = load_results(host)
    out = {"ok": True, "key": key, "host": host, "host_title": host_title(host), "classes": {}, "warnings": [],
           "classes_from": "plan" if from_plan else "host catalog", "results": out_path(host)}
    warn = out["warnings"].append
    if not res:
        warn("host %s (%s) has never had a wall piece check: walls may let players through. Run it once on that map."
             % (host, host_title(host)))
        for cls in classes:
            out["classes"][cls] = "unchecked"
    else:
        vals = _shared().get("values", {})
        for cls in classes:
            c = res.get("classes", {}).get(cls)
            st = c.get("status", "untested") if c else "untested"
            out["classes"][cls] = st
            if st == "missing":
                warn("class %s: no census brush of this size on %s - its walls will not spawn" % (cls, host))
            elif st == "none_block":
                warn("class %s: NO source on %s blocks the player - its walls let players through" % (cls, host))
            elif st != "proven":
                warn("class %s: no valid push on %s yet (not tested, or the open control push was blocked) - run the wall piece check" % (cls, host))
            else:
                saved = vals.get("%s_src_%s" % (key, cls))
                ss = _src_of(c, saved) if saved else None
                first = next((s for s in c["sources"] if s.get("census_first")), None)
                if saved and ss and ss.get("blocks") is False:
                    warn("class %s: saved source %s is proven to let players through; run apply (best %s)" % (cls, saved, c["best"]))
                elif saved and ss and ss.get("blocks"):
                    pass
                elif not saved and first and first.get("blocks") is False:
                    warn("class %s: the loader's default source (%s) lets players through; run apply (best %s)"
                         % (cls, " ".join(str(t) for t in first["origin"]), c["best"]))
                elif saved and not ss:
                    warn("class %s: saved source %s was not tested by the wall piece check" % (cls, saved))
                elif not saved and first and first.get("blocks") is None:
                    warn("class %s: the loader's default source was not proven (no valid control push); best %s"
                         % (cls, c["best"]))
    out["ok"] = not out["warnings"]
    log("wall piece check %s on %s (%s), classes from the %s: %s" % (key, host, host_title(host), out["classes_from"],
                                                                     ", ".join("%s %s" % kv for kv in out["classes"].items())))
    for w in out["warnings"]:
        log("  WARNING " + w)
    if out["ok"]:
        log("  OK: every wall class has a proven-blocking source")
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sp = ap.add_subparsers(dest="cmd", required=True)
    b = sp.add_parser("build")
    b.add_argument("--max", type=int, default=MAX_PER_CLASS)
    b.add_argument("--no-compile", action="store_true")
    r = sp.add_parser("read")
    r.add_argument("--map")
    r.add_argument("--log")
    r.add_argument("--dry", action="store_true", help="print only, do not write data\\wall_sources")
    a = sp.add_parser("apply")
    a.add_argument("--keys", default="")
    a.add_argument("--map")
    a.add_argument("--apply", action="store_true")
    c = sp.add_parser("check")
    c.add_argument("project")
    sp.add_parser("hosts")
    o = ap.parse_args(argv)
    if o.cmd == "build":
        return 0 if build(o.max, o.no_compile)["ok"] else 1
    if o.cmd == "read":
        return 0 if read_results(o.map, o.log, write=not o.dry) else 1
    if o.cmd == "apply":
        keys = [k for k in o.keys.split(",") if k]
        if not keys and not o.map:
            ap.error("apply needs --keys or --map")
        apply(keys or None, o.map, write=o.apply)
        return 0
    if o.cmd == "check":
        return 0 if check(o.project)["ok"] else 1
    if o.cmd == "hosts":
        for h, cl in host_classes().items():
            print("%-15s %-20s %s" % (h, host_title(h), " ".join(cl)))
        return 0
    return 1


if __name__ == "__main__":
    sys.exit(main())
