#using scripts\common\utility;
#using scripts\common\callbacks;
#using scripts\common\powerups;
#using scripts\mp\zm\zm_utility;
#using scripts\mp\currency;
#using scripts\mp\objidpoolmanager;
#using scripts\mp\common\perks\zombie\zombie_perks;
#using script_4db5d44a376c1c35;

// Blackwing Station: EASTER EGG + BOSS FIGHT RUNNER (main pc helper EE MAKER, 11-29). Our own code.
// Runs the Easter egg that tools\ee_maker.pyw writes: steps in order (markers, hints, rewards) and a boss fight with
// phases. OFF BY DEFAULT. Switch (first that applies):
//   dvar bw_ee "1" = on / "0" = off, else the store file kronos\blackwing_ee_cfg\settings.json values.run = 1
//   (tools\ee_switch.py on|off|status, or the EE Maker's "Test in BO7" button). Read once per match load.
//   values.debug = 1 (or dvar bw_ee_debug 1): extra markers for the next steps, glow on every step spot, step info lines
//   values.start = N (or dvar bw_ee_start N): start at step N (default 1)
//   values.map   = key of the EE to run (default level.script, the BO7 map)
//   dvar bw_ee_skip 1 (one-shot): finish the current step now (debug helper)
// DATA (first that has the map): the store file kronos\blackwing_ee\<map>.json (values head, ns, s1.., boss, np, p1..),
// else the generated table in zm_blackwing_ee_data.gsc (level.bw_eed["<map>|s1"] ...). Same row text both ways:
//   head  ver|id|name|map|frame|ax ay az|yaw|follow|start_text|end_text|reward_kind|reward_value
//   step  id|name|hint|trigger|x y z|radius|count|seconds|item|colour|reward_kind|reward_value|next|marker
//   boss  name|ai_type|fallbacks|base_hp|hp_per_player|x y z|radius|lock|reward_kind|reward_value|start_text|end_text|scale
//   phase pct|name|ability|value|every_s|adds_type|adds_count|text
//   ("-" = empty; frame "anchor" = positions are offsets from the layout anchor, turned by its yaw; anchor order:
//    dvar bw_ee_anchor "x y z" (+ bw_ee_yaw), follow "harvest" = the Harvest layout's anchor if it is placed,
//    follow "host" = where the host stands at the start, else the data anchor. round count -N = N more rounds)
// Triggers: shoot (fire at the spot), interact (hold USE near it), kill (N kills inside radius, 0 = anywhere),
//   collect (walk over it), survive (seconds, someone inside radius / anywhere), round (reach round N),
//   auto (finishes after seconds), boss (the boss fight).
// Tells: dvar bw_ee_gsc (loaded / off / running), bw_ee_state "step i/n id name", bw_ee_boss "name|pct", bw_ee_dbg.
// Kronos rules: no literal 0 (level.bwe_z = int("0")), no false, no array literals, state on level / entity fields
// only (locals do not survive waits), index loops, no calls into another mod file.

autoexec bwe_init()
{
    level thread bwe_main();
}

bwe_main()
{
    while (!isdefined(level.gamemodebundle))
    {
        waitframe();
    }
    wait 1;
    if (!utility::iszm())
    {
        return;
    }
    level.bwe_z = int("0");
    level.bwe_on = level.bwe_z;
    level.bwe_debug = level.bwe_z;
    level.bwe_start = 1;
    level.bwe_key = "";
    setdvar("bw_ee_gsc", "loaded");
    setdvar("bw_ee_state", "");
    setdvar("bw_ee_boss", "");
    setdvar("bw_ee_dbg", "");
    level.bwe_cfg = nengine_store_load("blackwing_ee_cfg", "settings");
    if (isdefined(level.bwe_cfg) && level.bwe_cfg)
    {
        level.bwe_v = nengine_store_get("blackwing_ee_cfg", "run");
        if (isdefined(level.bwe_v) && ("" + level.bwe_v) == "1")
        {
            level.bwe_on = 1;
        }
        level.bwe_v = nengine_store_get("blackwing_ee_cfg", "debug");
        if (isdefined(level.bwe_v) && ("" + level.bwe_v) == "1")
        {
            level.bwe_debug = 1;
        }
        level.bwe_v = nengine_store_get("blackwing_ee_cfg", "start");
        if (isdefined(level.bwe_v) && int("" + level.bwe_v) >= 1)
        {
            level.bwe_start = int("" + level.bwe_v);
        }
        level.bwe_v = nengine_store_get("blackwing_ee_cfg", "map");
        if (isdefined(level.bwe_v) && ("" + level.bwe_v) != "" && ("" + level.bwe_v) != "-")
        {
            level.bwe_key = "" + level.bwe_v;
        }
    }
    level.bwe_dv = getdvar("bw_ee");
    if (isdefined(level.bwe_dv) && level.bwe_dv == "1")
    {
        level.bwe_on = 1;
    }
    if (isdefined(level.bwe_dv) && level.bwe_dv == "0")
    {
        level.bwe_on = level.bwe_z;
    }
    if (getdvar("bw_ee_debug") == "1")
    {
        level.bwe_debug = 1;
    }
    if (getdvarint("bw_ee_start", level.bwe_z) >= 1)
    {
        level.bwe_start = getdvarint("bw_ee_start", 1);
    }
    if (level.bwe_on < 1)
    {
        setdvar("bw_ee_gsc", "off (no switch)");
        return;
    }
    // which Easter egg: the switch's map key, else the BO7 map (level.script, set a little after the bundle)
    for (level.bwe_t = level.bwe_z; level.bwe_t < 30 && level.bwe_key == ""; level.bwe_t++)
    {
        if (isdefined(level.script) && ("" + level.script) != "")
        {
            level.bwe_key = "" + level.script;
        }
        else
        {
            wait 1;
        }
    }
    if (level.bwe_key == "")
    {
        setdvar("bw_ee_gsc", "off: no map name (level.script empty)");
        return;
    }
    bwe_fx_load();
    bwe_load();
    if (!isdefined(level.bwe_steps) || level.bwe_steps.size < 1)
    {
        setdvar("bw_ee_gsc", "off: no Easter egg for " + level.bwe_key + " (store or zm_blackwing_ee_data.gsc)");
        return;
    }
    setdvar("bw_ee_gsc", "running " + level.bwe_name + " (" + level.bwe_src + ", " + level.bwe_steps.size + " steps)");
    level.bwe_kills = level.bwe_z;
    level.bwe_kill_on = level.bwe_z;
    level.bwe_shoot_on = level.bwe_z;
    level.bwe_hits = level.bwe_z;
    level.bwe_items = "";
    level.bwe_mark_ids = [];
    level.bwe_mark_at = [];
    level callback::add(#"on_ai_killed", &bwe_on_killed);
    level callback::add(#"player_spawned", &bwe_player_spawned);
    bwe_wait_host();
    bwe_resolve_anchor();
    bwe_place_all();
    bwe_say("^3" + level.bwe_name + "^7: " + level.bwe_start_text);
    if (level.bwe_debug >= 1)
    {
        level thread bwe_debug_glow();
        bwe_say("^5EE DEBUG^7 on: starts at step " + level.bwe_start + " of " + level.bwe_steps.size + " (dvar bw_ee_skip 1 = finish a step)");
    }
    level.bwe_i = level.bwe_start - 1;
    if (level.bwe_i < level.bwe_z || level.bwe_i >= level.bwe_steps.size)
    {
        level.bwe_i = level.bwe_z;
    }
    level.bwe_guard = level.bwe_z;
    while (level.bwe_i >= level.bwe_z && level.bwe_i < level.bwe_steps.size && level.bwe_guard < 500)
    {
        level.bwe_guard = level.bwe_guard + 1;
        level.bwe_s = level.bwe_steps[level.bwe_i];
        bwe_run_step();
        bwe_reward(level.bwe_s.rk, level.bwe_s.rv, level.bwe_s.w);
        level.bwe_i = bwe_next_index();
    }
    bwe_marks_clear();
    setdvar("bw_ee_state", "done");
    bwe_say("^2" + level.bwe_name + " COMPLETE!^7 " + level.bwe_end_text);
    bwe_reward(level.bwe_rk, level.bwe_rv, undefined);
    setdvar("bw_ee_gsc", "done " + level.bwe_name);
}

// ---------------------------------------------------------------- data
bwe_get(k)
{
    level.bwe_gk = k;
    if (level.bwe_src == "store")
    {
        level.bwe_gv = nengine_store_get("blackwing_ee", level.bwe_gk);
        if (!isdefined(level.bwe_gv))
        {
            return undefined;
        }
        return "" + level.bwe_gv;
    }
    if (!isdefined(level.bw_eed) || !isdefined(level.bw_eed[level.bwe_key + "|" + level.bwe_gk]))
    {
        return undefined;
    }
    return level.bw_eed[level.bwe_key + "|" + level.bwe_gk];
}

bwe_fld(f, i)
{
    if (!isdefined(f) || i >= f.size)
    {
        return "-";
    }
    return f[i];
}

bwe_txt(s)
{
    if (!isdefined(s) || s == "-")
    {
        return "";
    }
    return s;
}

bwe_vec(s)
{
    level.bwe_vf = strtok(s, " ");
    if (level.bwe_vf.size < 3)
    {
        return (0, 0, 0);
    }
    return (float(level.bwe_vf[level.bwe_z]), float(level.bwe_vf[1]), float(level.bwe_vf[2]));
}

bwe_load()
{
    level.bwe_src = "store";
    level.bwe_ok = nengine_store_load("blackwing_ee", level.bwe_key);
    if (!isdefined(level.bwe_ok) || !level.bwe_ok || !isdefined(bwe_get("head")))
    {
        level.bwe_src = "gsc";
        for (level.bwe_t = level.bwe_z; level.bwe_t < 20 && !isdefined(level.bw_eed_ready); level.bwe_t++)
        {
            wait 0.5;
        }
        if (!isdefined(bwe_get("head")))
        {
            return;
        }
    }
    level.bwe_hf = strtok(bwe_get("head"), "|");
    level.bwe_name = bwe_txt(bwe_fld(level.bwe_hf, 2));
    level.bwe_frame = bwe_fld(level.bwe_hf, 4);
    level.bwe_anchor = bwe_vec(bwe_fld(level.bwe_hf, 5));
    level.bwe_yaw = float(bwe_fld(level.bwe_hf, 6));
    level.bwe_follow = bwe_fld(level.bwe_hf, 7);
    level.bwe_start_text = bwe_txt(bwe_fld(level.bwe_hf, 8));
    level.bwe_end_text = bwe_txt(bwe_fld(level.bwe_hf, 9));
    level.bwe_rk = bwe_fld(level.bwe_hf, 10);
    level.bwe_rv = bwe_fld(level.bwe_hf, 11);
    level.bwe_steps = [];
    level.bwe_ns = int(bwe_get("ns"));
    for (level.bwe_li = 1; level.bwe_li <= level.bwe_ns; level.bwe_li++)
    {
        level.bwe_row = bwe_get("s" + level.bwe_li);
        if (!isdefined(level.bwe_row))
        {
            continue;
        }
        level.bwe_f = strtok(level.bwe_row, "|");
        level.bwe_st = spawnstruct();
        level.bwe_st.id = bwe_fld(level.bwe_f, level.bwe_z);
        level.bwe_st.name = bwe_txt(bwe_fld(level.bwe_f, 1));
        level.bwe_st.hint = bwe_txt(bwe_fld(level.bwe_f, 2));
        level.bwe_st.trig = bwe_fld(level.bwe_f, 3);
        level.bwe_st.p = bwe_vec(bwe_fld(level.bwe_f, 4));
        level.bwe_st.r = float(bwe_fld(level.bwe_f, 5));
        level.bwe_st.n = int(bwe_fld(level.bwe_f, 6));
        level.bwe_st.secs = float(bwe_fld(level.bwe_f, 7));
        level.bwe_st.item = bwe_txt(bwe_fld(level.bwe_f, 8));
        level.bwe_st.col = bwe_fld(level.bwe_f, 9);
        level.bwe_st.rk = bwe_fld(level.bwe_f, 10);
        level.bwe_st.rv = bwe_fld(level.bwe_f, 11);
        level.bwe_st.nx = bwe_fld(level.bwe_f, 12);
        level.bwe_st.mk = bwe_fld(level.bwe_f, 13) != "0";
        level.bwe_steps[level.bwe_steps.size] = level.bwe_st;
    }
    level.bwe_boss = undefined;
    level.bwe_row = bwe_get("boss");
    if (isdefined(level.bwe_row))
    {
        level.bwe_f = strtok(level.bwe_row, "|");
        level.bwe_boss = spawnstruct();
        level.bwe_boss.name = bwe_txt(bwe_fld(level.bwe_f, level.bwe_z));
        level.bwe_boss.ai = bwe_fld(level.bwe_f, 1);
        level.bwe_boss.fb = bwe_fld(level.bwe_f, 2);
        level.bwe_boss.hp = int(bwe_fld(level.bwe_f, 3));
        level.bwe_boss.hpp = int(bwe_fld(level.bwe_f, 4));
        level.bwe_boss.p = bwe_vec(bwe_fld(level.bwe_f, 5));
        level.bwe_boss.r = float(bwe_fld(level.bwe_f, 6));
        level.bwe_boss.lock = bwe_fld(level.bwe_f, 7) == "1";
        level.bwe_boss.rk = bwe_fld(level.bwe_f, 8);
        level.bwe_boss.rv = bwe_fld(level.bwe_f, 9);
        level.bwe_boss.st = bwe_txt(bwe_fld(level.bwe_f, 10));
        level.bwe_boss.et = bwe_txt(bwe_fld(level.bwe_f, 11));
        level.bwe_boss.sc = float(bwe_fld(level.bwe_f, 12));
        level.bwe_boss.ph = [];
        level.bwe_npp = int(bwe_get("np"));
        for (level.bwe_li = 1; level.bwe_li <= level.bwe_npp; level.bwe_li++)
        {
            level.bwe_row = bwe_get("p" + level.bwe_li);
            if (!isdefined(level.bwe_row))
            {
                continue;
            }
            level.bwe_f = strtok(level.bwe_row, "|");
            level.bwe_ph = spawnstruct();
            level.bwe_ph.pct = float(bwe_fld(level.bwe_f, level.bwe_z));
            level.bwe_ph.name = bwe_txt(bwe_fld(level.bwe_f, 1));
            level.bwe_ph.ab = bwe_fld(level.bwe_f, 2);
            level.bwe_ph.v = float(bwe_fld(level.bwe_f, 3));
            level.bwe_ph.every = float(bwe_fld(level.bwe_f, 4));
            level.bwe_ph.adt = bwe_fld(level.bwe_f, 5);
            level.bwe_ph.adn = int(bwe_fld(level.bwe_f, 6));
            level.bwe_ph.txt = bwe_txt(bwe_fld(level.bwe_f, 7));
            level.bwe_boss.ph[level.bwe_boss.ph.size] = level.bwe_ph;
        }
    }
}

// ---------------------------------------------------------------- anchor + world positions
bwe_wait_host()
{
    for (level.bwe_t = level.bwe_z; level.bwe_t < 600; level.bwe_t++)
    {
        level.bwe_h = bwe_host();
        if (isdefined(level.bwe_h))
        {
            break;
        }
        wait 0.5;
    }
    wait 6;
}

bwe_resolve_anchor()
{
    level.bwe_base = level.bwe_anchor;
    level.bwe_ry = level.bwe_yaw;
    level.bwe_how = "data anchor";
    if (level.bwe_frame != "anchor")
    {
        level.bwe_how = "world positions";
        return;
    }
    level.bwe_a = getdvar("bw_ee_anchor");
    if (isdefined(level.bwe_a) && level.bwe_a != "")
    {
        level.bwe_af = strtok(level.bwe_a, " ");
        if (level.bwe_af.size >= 3)
        {
            level.bwe_base = (float(level.bwe_af[level.bwe_z]), float(level.bwe_af[1]), float(level.bwe_af[2]));
            if (getdvar("bw_ee_yaw") != "")
            {
                level.bwe_ry = float(getdvar("bw_ee_yaw"));
            }
            level.bwe_how = "dvar bw_ee_anchor";
            return;
        }
    }
    if (level.bwe_follow == "host")
    {
        level.bwe_hh = bwe_host();
        if (isdefined(level.bwe_hh))
        {
            level.bwe_base = level.bwe_hh.origin;
            level.bwe_how = "host start position";
        }
        return;
    }
    if (level.bwe_follow == "harvest")
    {
        if (isdefined(level.bw_harvest_feast_anchored) && level.bw_harvest_feast_anchored == 1 && isdefined(level.bw_harvest_feast_base))
        {
            level.bwe_base = level.bw_harvest_feast_base;
            level.bwe_ry = float(getdvar("geo_harvest_test_yaw", "0"));
            level.bwe_how = "Harvest visible layer anchor";
            return;
        }
        if (isdefined(level.gp_harvest_test_anchored) && level.gp_harvest_test_anchored == 1 && isdefined(level.gp_harvest_test_base))
        {
            level.bwe_base = level.gp_harvest_test_base;
            level.bwe_ry = float(getdvar("geo_harvest_test_yaw", "0"));
            level.bwe_how = "Harvest test layout anchor";
            return;
        }
    }
}

// level.bwe_d (offset or world point) -> level.bwe_w
bwe_world()
{
    if (level.bwe_frame != "anchor")
    {
        level.bwe_w = level.bwe_d;
        return;
    }
    level.bwe_rc = cos(level.bwe_ry);
    level.bwe_rs = sin(level.bwe_ry);
    level.bwe_w = level.bwe_base + (level.bwe_d[level.bwe_z] * level.bwe_rc - level.bwe_d[1] * level.bwe_rs, level.bwe_d[level.bwe_z] * level.bwe_rs + level.bwe_d[1] * level.bwe_rc, level.bwe_d[2]);
}

bwe_place_all()
{
    for (level.bwe_pi = level.bwe_z; level.bwe_pi < level.bwe_steps.size; level.bwe_pi++)
    {
        level.bwe_d = level.bwe_steps[level.bwe_pi].p;
        bwe_world();
        level.bwe_steps[level.bwe_pi].w = level.bwe_w;
    }
    if (isdefined(level.bwe_boss))
    {
        level.bwe_d = level.bwe_boss.p;
        bwe_world();
        level.bwe_boss.w = level.bwe_w;
    }
    setdvar("bw_ee_dbg", "anchor: " + level.bwe_how + " " + int(level.bwe_base[level.bwe_z]) + " " + int(level.bwe_base[1]) + " " + int(level.bwe_base[2]) + " yaw " + level.bwe_ry);
}

bwe_next_index()
{
    if (level.bwe_s.nx == "-" || level.bwe_s.nx == "")
    {
        return level.bwe_i + 1;
    }
    if (level.bwe_s.nx == "end")
    {
        return level.bwe_steps.size;
    }
    for (level.bwe_ni = level.bwe_z; level.bwe_ni < level.bwe_steps.size; level.bwe_ni++)
    {
        if (level.bwe_steps[level.bwe_ni].id == level.bwe_s.nx)
        {
            return level.bwe_ni;
        }
    }
    return level.bwe_i + 1;
}

// ---------------------------------------------------------------- one step
bwe_run_step()
{
    level.bwe_done = level.bwe_z;
    level.bwe_cnt = level.bwe_z;
    level.bwe_t0 = gettime();
    level.bwe_hint_t = level.bwe_z;
    setdvar("bw_ee_state", "step " + (level.bwe_i + 1) + "/" + level.bwe_steps.size + " " + level.bwe_s.id + " " + level.bwe_s.name);
    bwe_say("^3" + level.bwe_s.name + "^7  " + level.bwe_s.hint);
    bwe_marks_show();
    if (level.bwe_s.trig == "boss")
    {
        bwe_boss_fight();
        bwe_marks_clear();
        return;
    }
    level.bwe_kills = level.bwe_z;
    level.bwe_hits = level.bwe_z;
    level.bwe_kill_on = level.bwe_s.trig == "kill";
    level.bwe_shoot_on = level.bwe_s.trig == "shoot";
    // round: count N = reach round N; count -N = survive N more rounds from now
    level.bwe_round_goal = level.bwe_s.n;
    if (level.bwe_s.trig == "round" && level.bwe_s.n < level.bwe_z)
    {
        level.bwe_rn = zm_utility::get_round_number();
        if (!isdefined(level.bwe_rn))
        {
            level.bwe_rn = 1;
        }
        level.bwe_round_goal = level.bwe_rn - level.bwe_s.n;
    }
    level.bwe_need = level.bwe_s.n;
    if (level.bwe_need < 1)
    {
        level.bwe_need = 1;
    }
    while (level.bwe_done < 1)
    {
        wait 0.2;
        if (getdvar("bw_ee_skip") == "1")
        {
            setdvar("bw_ee_skip", "0");
            bwe_say("^5EE DEBUG^7: step " + level.bwe_s.id + " skipped");
            level.bwe_done = 1;
            break;
        }
        bwe_step_tick();
    }
    level.bwe_kill_on = level.bwe_z;
    level.bwe_shoot_on = level.bwe_z;
    if (level.bwe_s.item != "")
    {
        level.bwe_items = level.bwe_items + level.bwe_s.item + ";";
    }
    bwe_marks_clear();
    if (isdefined(level.bwe_fx_done))
    {
        playfx(level.bwe_fx_done, level.bwe_s.w + (0, 0, 30));
    }
}

bwe_step_tick()
{
    level.bwe_tr = level.bwe_s.trig;
    level.bwe_rr = level.bwe_s.r;
    if (level.bwe_tr == "kill")
    {
        if (level.bwe_kills >= level.bwe_need)
        {
            level.bwe_done = 1;
        }
        bwe_progress(level.bwe_kills, level.bwe_need);
        return;
    }
    if (level.bwe_tr == "shoot")
    {
        bwe_glow(level.bwe_s.w);
        if (level.bwe_hits >= level.bwe_need)
        {
            level.bwe_done = 1;
        }
        return;
    }
    if (level.bwe_tr == "round")
    {
        level.bwe_rn = zm_utility::get_round_number();
        if (isdefined(level.bwe_rn) && level.bwe_rn >= level.bwe_round_goal)
        {
            level.bwe_done = 1;
        }
        return;
    }
    if (level.bwe_tr == "auto")
    {
        if (gettime() - level.bwe_t0 >= level.bwe_s.secs * 1000)
        {
            level.bwe_done = 1;
        }
        return;
    }
    if (level.bwe_tr == "collect")
    {
        bwe_glow(level.bwe_s.w);
        if (level.bwe_rr < 8)
        {
            level.bwe_rr = 56;
        }
        level.bwe_np = bwe_near(level.bwe_s.w, level.bwe_rr);
        if (isdefined(level.bwe_np))
        {
            level.bwe_done = 1;
            if (level.bwe_s.item != "")
            {
                bwe_say(level.bwe_np.name + " picked up " + level.bwe_s.item);
            }
        }
        return;
    }
    if (level.bwe_tr == "survive")
    {
        if (level.bwe_rr >= 8)
        {
            level.bwe_np = bwe_near(level.bwe_s.w, level.bwe_rr);
        }
        else
        {
            level.bwe_np = bwe_host();
        }
        if (isdefined(level.bwe_np))
        {
            level.bwe_cnt = level.bwe_cnt + 0.2;
        }
        if (level.bwe_cnt >= level.bwe_s.secs)
        {
            level.bwe_done = 1;
        }
        bwe_progress(int(level.bwe_cnt), int(level.bwe_s.secs));
        return;
    }
    // interact (default): hold USE within radius for seconds (0 = a press)
    if (level.bwe_rr < 8)
    {
        level.bwe_rr = 80;
    }
    level.bwe_np = bwe_near(level.bwe_s.w, level.bwe_rr);
    if (!isdefined(level.bwe_np))
    {
        level.bwe_cnt = level.bwe_z;
        return;
    }
    if (gettime() - level.bwe_hint_t > 4000)
    {
        level.bwe_hint_t = gettime();
        level.bwe_np iprintln("Hold ^3[USE]^7: " + level.bwe_s.name);
    }
    if (level.bwe_np usebuttonpressed())
    {
        level.bwe_cnt = level.bwe_cnt + 0.2;
        if (level.bwe_cnt >= level.bwe_s.secs)
        {
            level.bwe_done = 1;
        }
    }
    else
    {
        level.bwe_cnt = level.bwe_z;
    }
}

bwe_progress(a, b)
{
    level.bwe_pa = a;
    level.bwe_pb = b;
    level.bwe_pt = "step " + (level.bwe_i + 1) + "/" + level.bwe_steps.size + " " + level.bwe_s.id + " " + level.bwe_pa + "/" + level.bwe_pb;
    if (getdvar("bw_ee_state") != level.bwe_pt)
    {
        setdvar("bw_ee_state", level.bwe_pt);
    }
}

// nearest living (not downed) player within r of pos, or undefined
bwe_near(pos, r)
{
    level.bwe_qp = pos;
    level.bwe_qr = r;
    level.bwe_qb = undefined;
    level.bwe_qd = r + 1;
    if (!isdefined(level.players))
    {
        return undefined;
    }
    for (level.bwe_qi = level.bwe_z; level.bwe_qi < level.players.size; level.bwe_qi++)
    {
        level.bwe_q = level.players[level.bwe_qi];
        if (isdefined(level.bwe_q) && isalive(level.bwe_q) && !istrue(level.bwe_q.inlaststand))
        {
            level.bwe_qdd = distance(level.bwe_q.origin, level.bwe_qp);
            if (level.bwe_qdd <= level.bwe_qr && level.bwe_qdd < level.bwe_qd)
            {
                level.bwe_qd = level.bwe_qdd;
                level.bwe_qb = level.bwe_q;
            }
        }
    }
    return level.bwe_qb;
}

bwe_host()
{
    if (!isdefined(level.players))
    {
        return undefined;
    }
    for (level.bwe_hi = level.bwe_z; level.bwe_hi < level.players.size; level.bwe_hi++)
    {
        if (isdefined(level.players[level.bwe_hi]) && isplayer(level.players[level.bwe_hi]) && isalive(level.players[level.bwe_hi]))
        {
            return level.players[level.bwe_hi];
        }
    }
    return undefined;
}

bwe_say(txt)
{
    level.bwe_say_t = txt;
    if (!isdefined(level.players))
    {
        return;
    }
    for (level.bwe_si = level.bwe_z; level.bwe_si < level.players.size; level.bwe_si++)
    {
        if (isdefined(level.players[level.bwe_si]) && isplayer(level.players[level.bwe_si]))
        {
            level.players[level.bwe_si] iprintlnbold(level.bwe_say_t);
        }
    }
}

// ---------------------------------------------------------------- rewards (kind: none points powerup perk text)
bwe_reward(kind, val, pos)
{
    level.bwe_rwk = kind;
    level.bwe_rwv = val;
    level.bwe_rwp = pos;
    if (!isdefined(level.bwe_rwk) || level.bwe_rwk == "-" || level.bwe_rwk == "none")
    {
        return;
    }
    if (!isdefined(level.bwe_rwp))
    {
        level.bwe_rwh = bwe_host();
        if (isdefined(level.bwe_rwh))
        {
            level.bwe_rwp = level.bwe_rwh.origin;
        }
    }
    if (level.bwe_rwk == "points")
    {
        level.bwe_rwn = int(level.bwe_rwv);
        for (level.bwe_ri = level.bwe_z; level.bwe_ri < level.players.size; level.bwe_ri++)
        {
            if (isdefined(level.players[level.bwe_ri]) && isplayer(level.players[level.bwe_ri]))
            {
                level.players[level.bwe_ri] currency::add_currency_amount(#"essence", level.bwe_rwn, #"bw_pm_bonus");
            }
        }
        bwe_say("^2+" + level.bwe_rwn + "^7 for everyone");
        return;
    }
    if (level.bwe_rwk == "powerup" && isdefined(level.bwe_rwp))
    {
        level thread powerups::powerup_drop(level.bwe_rwv, level.bwe_rwp + (0, 0, 40));
        return;
    }
    if (level.bwe_rwk == "perk")
    {
        for (level.bwe_ri = level.bwe_z; level.bwe_ri < level.players.size; level.bwe_ri++)
        {
            if (isdefined(level.players[level.bwe_ri]) && isplayer(level.players[level.bwe_ri]) && isalive(level.players[level.bwe_ri]))
            {
                level.players[level.bwe_ri] zombie_perks::give_random_new_perk(undefined, undefined, undefined, 1);
            }
        }
        bwe_say("^2A free perk^7 for everyone");
        return;
    }
    if (level.bwe_rwk == "text")
    {
        bwe_say(level.bwe_rwv);
    }
}

// ---------------------------------------------------------------- kills + shots
// self = the dead AI
bwe_on_killed(params)
{
    if (!isdefined(level.bwe_kill_on) || level.bwe_kill_on < 1 || !isdefined(self) || !isdefined(params))
    {
        return;
    }
    level.bwe_ka = params.eattacker;
    if (isdefined(level.bwe_ka) && !isplayer(level.bwe_ka) && isdefined(level.bwe_ka.owner) && isplayer(level.bwe_ka.owner))
    {
        level.bwe_ka = level.bwe_ka.owner;
    }
    if (!isdefined(level.bwe_ka) || !isplayer(level.bwe_ka))
    {
        return;
    }
    if (level.bwe_s.r >= 8 && distance(self.origin, level.bwe_s.w) > level.bwe_s.r)
    {
        return;
    }
    level.bwe_kills = level.bwe_kills + 1;
}

// self = a player: one watcher each, for "shoot" steps (aim within radius of the spot when the gun fires)
bwe_player_spawned(params)
{
    if (isdefined(self.bwe_watch) || !isplayer(self))
    {
        return;
    }
    self.bwe_watch = 1;
    self thread bwe_shot_watch();
}

bwe_shot_watch()
{
    for (;;)
    {
        self waittill(#"weapon_fired");
        if (!isdefined(level.bwe_shoot_on) || level.bwe_shoot_on < 1 || !isdefined(self))
        {
            continue;
        }
        self.bwe_eye = self geteye();
        self.bwe_dir = anglestoforward(self getplayerangles());
        self.bwe_to = level.bwe_s.w - self.bwe_eye;
        self.bwe_along = vectordot(self.bwe_to, self.bwe_dir);
        if (self.bwe_along < 1 || self.bwe_along > 4000)
        {
            continue;
        }
        self.bwe_miss = distance(self.bwe_eye + self.bwe_dir * self.bwe_along, level.bwe_s.w);
        self.bwe_need_r = level.bwe_s.r;
        if (self.bwe_need_r < 8)
        {
            self.bwe_need_r = 40;
        }
        if (self.bwe_miss <= self.bwe_need_r)
        {
            level.bwe_hits = level.bwe_hits + 1;
            if (isdefined(level.bwe_fx_hit))
            {
                playfx(level.bwe_fx_hit, level.bwe_s.w);
            }
            if (level.bwe_need > 1)
            {
                self iprintln("Hit " + level.bwe_hits + "/" + level.bwe_need);
            }
        }
    }
}

// ---------------------------------------------------------------- markers (objective ids) + glow
bwe_tint(c)
{
    level.bwe_tc = c;
    level.bwe_tr_ = 255;
    level.bwe_tg_ = 200;
    level.bwe_tb_ = 60;
    if (level.bwe_tc == "red")
    {
        level.bwe_tg_ = 40;
        level.bwe_tb_ = 40;
    }
    else if (level.bwe_tc == "green")
    {
        level.bwe_tr_ = 60;
        level.bwe_tg_ = 230;
        level.bwe_tb_ = 90;
    }
    else if (level.bwe_tc == "blue")
    {
        level.bwe_tr_ = 70;
        level.bwe_tg_ = 130;
        level.bwe_tb_ = 255;
    }
    else if (level.bwe_tc == "cyan")
    {
        level.bwe_tr_ = 60;
        level.bwe_tg_ = 220;
        level.bwe_tb_ = 240;
    }
    else if (level.bwe_tc == "purple")
    {
        level.bwe_tr_ = 180;
        level.bwe_tg_ = 80;
        level.bwe_tb_ = 255;
    }
    else if (level.bwe_tc == "white")
    {
        level.bwe_tg_ = 255;
        level.bwe_tb_ = 255;
    }
    else if (level.bwe_tc == "orange")
    {
        level.bwe_tg_ = 140;
        level.bwe_tb_ = 30;
    }
}

bwe_mark(slot, pos, colour, dim)
{
    level.bwe_ms = slot;
    level.bwe_mp = pos;
    if (!isdefined(level.bwe_mark_ids[level.bwe_ms]))
    {
        level.bwe_mid = objidpoolmanager::requestobjectiveid(1);
        if (!isdefined(level.bwe_mid) || level.bwe_mid == -1)
        {
            setdvar("bw_ee_dbg", "no free objective id for marker " + level.bwe_ms);
            return;
        }
        level.bwe_mark_ids[level.bwe_ms] = level.bwe_mid;
        objective_state(level.bwe_mid, "current");
        objective_icon(level.bwe_mid, "ui_icon_zm_objective");
        objective_setbackground(level.bwe_mid, 1);
        objective_setshowdistance(level.bwe_mid, 1);
        objective_setplayintro(level.bwe_mid, level.bwe_z);
        objective_setownerteam(level.bwe_mid, undefined);
        objidpoolmanager::objective_set_is_zone(level.bwe_mid, level.bwe_z);
        objidpoolmanager::objective_playermask_showtoallplayers(level.bwe_mid);
    }
    level.bwe_mid = level.bwe_mark_ids[level.bwe_ms];
    objective_position(level.bwe_mid, level.bwe_mp + (0, 0, 70));
    bwe_tint(colour);
    if (dim)
    {
        objective_settint(level.bwe_mid, int(level.bwe_tr_ / 3), int(level.bwe_tg_ / 3), int(level.bwe_tb_ / 3));
    }
    else
    {
        objective_settint(level.bwe_mid, level.bwe_tr_, level.bwe_tg_, level.bwe_tb_);
    }
}

bwe_marks_clear()
{
    level.bwe_mk_keys = getarraykeys(level.bwe_mark_ids);
    for (level.bwe_mki = level.bwe_z; level.bwe_mki < level.bwe_mk_keys.size; level.bwe_mki++)
    {
        objidpoolmanager::returnobjectiveid(level.bwe_mark_ids[level.bwe_mk_keys[level.bwe_mki]]);
    }
    level.bwe_mark_ids = [];
}

bwe_marks_show()
{
    if (level.bwe_s.trig == "boss" && isdefined(level.bwe_boss))
    {
        bwe_mark(level.bwe_z, level.bwe_boss.w, "red", level.bwe_z);
    }
    else if (level.bwe_s.mk && level.bwe_s.trig != "round" && level.bwe_s.trig != "auto" && !(level.bwe_s.trig == "kill" && level.bwe_s.r < 8) && !(level.bwe_s.trig == "survive" && level.bwe_s.r < 8))
    {
        bwe_mark(level.bwe_z, level.bwe_s.w, level.bwe_s.col, level.bwe_z);
    }
    if (level.bwe_debug < 1)
    {
        return;
    }
    // debug: the next 3 steps dim
    for (level.bwe_dk = 1; level.bwe_dk <= 3; level.bwe_dk++)
    {
        level.bwe_dj = level.bwe_i + level.bwe_dk;
        if (level.bwe_dj < level.bwe_steps.size)
        {
            bwe_mark(level.bwe_dk, level.bwe_steps[level.bwe_dj].w, level.bwe_steps[level.bwe_dj].col, 1);
        }
    }
    iprintln("^5EE^7 step " + (level.bwe_i + 1) + " " + level.bwe_s.id + " [" + level.bwe_s.trig + "] at " + int(level.bwe_s.w[level.bwe_z]) + " " + int(level.bwe_s.w[1]) + " " + int(level.bwe_s.w[2]));
}

bwe_fx_load()
{
    if (!isdefined(level.bwe_fx_glow))
    {
        level.bwe_fx_glow = loadfxasset("vfx_sat_gameplay_zm_powerup_glow_yellow_hidewbone");
    }
    if (!isdefined(level.bwe_fx_hit))
    {
        level.bwe_fx_hit = loadfxasset("vfx_sat_zm_weapons_fireworks_burst_ch_yellow");
    }
    if (!isdefined(level.bwe_fx_done))
    {
        level.bwe_fx_done = loadfxasset("vfx_t10_gameplay_zm_powerup_glow_green");
    }
    if (!isdefined(level.bwe_fx_boom))
    {
        level.bwe_fx_boom = loadfxasset("vfx_jup_ob_gameplay_zm_weapons_perk_pdh_explo_med");
    }
}

bwe_glow(pos)
{
    level.bwe_gp = pos;
    if (!isdefined(level.bwe_glow_t) || gettime() - level.bwe_glow_t > 1500)
    {
        level.bwe_glow_t = gettime();
        if (isdefined(level.bwe_fx_glow))
        {
            playfx(level.bwe_fx_glow, level.bwe_gp + (0, 0, 20));
        }
    }
}

// debug: a glow on every step spot every 3 s
bwe_debug_glow()
{
    for (;;)
    {
        wait 3;
        if (!isdefined(level.bwe_fx_done))
        {
            continue;
        }
        for (level.bwe_dgi = level.bwe_z; level.bwe_dgi < level.bwe_steps.size; level.bwe_dgi++)
        {
            if (isdefined(level.bwe_steps[level.bwe_dgi].w))
            {
                playfx(level.bwe_fx_done, level.bwe_steps[level.bwe_dgi].w + (0, 0, 10));
            }
        }
    }
}

// ---------------------------------------------------------------- boss fight
bwe_boss_spawn_type(t, pos)
{
    level.bwe_bt = t;
    level.bwe_bp = pos;
    if (!isdefined(level.bwe_bt) || level.bwe_bt == "-" || level.bwe_bt == "")
    {
        return undefined;
    }
    level.bwe_bpa = getclosestpointonnavmesh(level.bwe_bp);
    if (isdefined(level.bwe_bpa))
    {
        level.bwe_bp = level.bwe_bpa;
    }
    return namespace_85d424ad210ad4c9::function_35dc52fde01c4d08(level.bwe_bt, level.bwe_bp, (0, 180, 0), "axis");
}

bwe_boss_fight()
{
    level.bwe_b = level.bwe_boss;
    if (!isdefined(level.bwe_b))
    {
        bwe_say("^1EE: this step is a boss fight but the Easter egg has no boss");
        return;
    }
    level.bwe_ba = undefined;
    for (level.bwe_try = level.bwe_z; level.bwe_try < 3 && !isdefined(level.bwe_ba); level.bwe_try++)
    {
        level.bwe_ba = bwe_boss_spawn_type(level.bwe_b.ai, level.bwe_b.w);
        if (!isdefined(level.bwe_ba) && level.bwe_b.fb != "-")
        {
            level.bwe_fbl = strtok(level.bwe_b.fb, ",");
            for (level.bwe_fi = level.bwe_z; level.bwe_fi < level.bwe_fbl.size && !isdefined(level.bwe_ba); level.bwe_fi++)
            {
                level.bwe_ba = bwe_boss_spawn_type(level.bwe_fbl[level.bwe_fi], level.bwe_b.w);
            }
        }
        if (!isdefined(level.bwe_ba))
        {
            setdvar("bw_ee_dbg", "boss: no type loaded on this map (" + level.bwe_b.ai + " / " + level.bwe_b.fb + "), try " + (level.bwe_try + 1));
            wait 5;
        }
    }
    if (!isdefined(level.bwe_ba))
    {
        bwe_say("^1EE: the boss could not spawn on this map (type not loaded) - step skipped");
        return;
    }
    level.bwe_pl = level.players.size;
    if (level.bwe_pl < 1)
    {
        level.bwe_pl = 1;
    }
    level.bwe_bhp = level.bwe_b.hp + level.bwe_b.hpp * (level.bwe_pl - 1);
    if (level.bwe_bhp < 100)
    {
        level.bwe_bhp = 100;
    }
    level.bwe_ba.maxhealth = level.bwe_bhp;
    level.bwe_ba.health = level.bwe_bhp;
    level.bwe_ba.bwe_boss = 1;
    if (level.bwe_b.sc > 0.1 && level.bwe_b.sc != 1)
    {
        level.bwe_ba setscale(level.bwe_b.sc);
    }
    bwe_say("^1" + level.bwe_b.name + "^7: " + level.bwe_b.st);
    level.bwe_phi = -1;
    level.bwe_ab_t = gettime();
    level.bwe_last_pct = 101;
    while (isdefined(level.bwe_ba) && isalive(level.bwe_ba))
    {
        wait 0.2;
        if (getdvar("bw_ee_skip") == "1")
        {
            setdvar("bw_ee_skip", "0");
            bwe_say("^5EE DEBUG^7: boss skipped");
            level.bwe_ba dodamage(level.bwe_ba.health + 1000, level.bwe_ba.origin);
            wait 0.5;
            break;
        }
        level.bwe_pct = int(level.bwe_ba.health * 100 / level.bwe_bhp);
        if (level.bwe_pct != level.bwe_last_pct)
        {
            level.bwe_last_pct = level.bwe_pct;
            setdvar("bw_ee_boss", level.bwe_b.name + "|" + level.bwe_pct);
        }
        // next phase: the deepest one whose health % has been reached
        for (level.bwe_pj = level.bwe_phi + 1; level.bwe_pj < level.bwe_b.ph.size; level.bwe_pj++)
        {
            if (level.bwe_pct <= level.bwe_b.ph[level.bwe_pj].pct)
            {
                level.bwe_phi = level.bwe_pj;
                level.bwe_cur = level.bwe_b.ph[level.bwe_phi];
                bwe_say("^1" + level.bwe_b.name + "^7 - " + level.bwe_cur.name + ": " + level.bwe_cur.txt);
                level.bwe_ab_t = level.bwe_z;
            }
        }
        if (level.bwe_b.lock)
        {
            bwe_lockdown();
        }
        if (level.bwe_phi >= level.bwe_z)
        {
            level.bwe_cur = level.bwe_b.ph[level.bwe_phi];
            level.bwe_ev = level.bwe_cur.every;
            if (level.bwe_ev < 1)
            {
                level.bwe_ev = 10;
            }
            if (gettime() - level.bwe_ab_t >= level.bwe_ev * 1000)
            {
                level.bwe_ab_t = gettime();
                bwe_ability();
                bwe_adds();
            }
        }
    }
    setdvar("bw_ee_boss", "");
    bwe_say("^2" + level.bwe_b.name + " DEFEATED!^7 " + level.bwe_b.et);
    bwe_reward(level.bwe_b.rk, level.bwe_b.rv, level.bwe_b.w);
}

// players who leave the arena are put back at their last spot inside (no walls: BO7 has no new collision)
bwe_lockdown()
{
    if (level.bwe_b.r < 64)
    {
        return;
    }
    for (level.bwe_li2 = level.bwe_z; level.bwe_li2 < level.players.size; level.bwe_li2++)
    {
        level.bwe_lp = level.players[level.bwe_li2];
        if (!isdefined(level.bwe_lp) || !isalive(level.bwe_lp) || istrue(level.bwe_lp.inlaststand))
        {
            continue;
        }
        if (distance2d(level.bwe_lp.origin, level.bwe_b.w) <= level.bwe_b.r)
        {
            level.bwe_lp.bwe_inside = level.bwe_lp.origin;
            continue;
        }
        if (isdefined(level.bwe_lp.bwe_inside))
        {
            level.bwe_lp setorigin(level.bwe_lp.bwe_inside);
        }
        else
        {
            level.bwe_lp setorigin(level.bwe_b.w + (0, 0, 8));
            level.bwe_lp.bwe_inside = level.bwe_b.w;
        }
        level.bwe_lp iprintln("^1The arena is sealed until " + level.bwe_b.name + " falls");
    }
}

// abilities: summon (adds only) shockwave heal teleport none
bwe_ability()
{
    level.bwe_abn = level.bwe_cur.ab;
    if (level.bwe_abn == "shockwave")
    {
        level.bwe_sw_d = int(level.bwe_cur.v);
        if (level.bwe_sw_d < 1)
        {
            level.bwe_sw_d = 40;
        }
        if (isdefined(level.bwe_fx_boom))
        {
            playfx(level.bwe_fx_boom, level.bwe_ba.origin);
        }
        earthquake(0.5, 0.8, level.bwe_ba.origin, 400);
        for (level.bwe_ai = level.bwe_z; level.bwe_ai < level.players.size; level.bwe_ai++)
        {
            level.bwe_ap = level.players[level.bwe_ai];
            if (isdefined(level.bwe_ap) && isalive(level.bwe_ap) && distance(level.bwe_ap.origin, level.bwe_ba.origin) < 350)
            {
                level.bwe_ap dodamage(level.bwe_sw_d, level.bwe_ba.origin, level.bwe_ba, level.bwe_ba, "MOD_EXPLOSIVE");
            }
        }
        return;
    }
    if (level.bwe_abn == "heal")
    {
        level.bwe_hl = int(level.bwe_bhp * level.bwe_cur.v / 100);
        level.bwe_ba.health = int(min(level.bwe_bhp, level.bwe_ba.health + level.bwe_hl));
        bwe_say("^1" + level.bwe_b.name + "^7 heals!");
        return;
    }
    if (level.bwe_abn == "teleport")
    {
        level.bwe_ta = randomfloatrange(1, 359);
        level.bwe_td = randomfloatrange(level.bwe_b.r * 0.2, level.bwe_b.r * 0.7);
        level.bwe_tp = getclosestpointonnavmesh(level.bwe_b.w + (cos(level.bwe_ta) * level.bwe_td, sin(level.bwe_ta) * level.bwe_td, level.bwe_z));
        if (isdefined(level.bwe_tp))
        {
            if (isdefined(level.bwe_fx_done))
            {
                playfx(level.bwe_fx_done, level.bwe_ba.origin);
            }
            level.bwe_ba forceteleport(level.bwe_tp, level.bwe_ba.angles);
        }
    }
}

bwe_adds()
{
    if (level.bwe_cur.adn < 1 || level.bwe_cur.adt == "-")
    {
        return;
    }
    for (level.bwe_di = level.bwe_z; level.bwe_di < level.bwe_cur.adn; level.bwe_di++)
    {
        level.bwe_da = randomfloatrange(1, 359);
        level.bwe_dd = randomfloatrange(120, 400);
        bwe_boss_spawn_type(level.bwe_cur.adt, level.bwe_ba.origin + (cos(level.bwe_da) * level.bwe_dd, sin(level.bwe_da) * level.bwe_dd, level.bwe_z));
    }
}
