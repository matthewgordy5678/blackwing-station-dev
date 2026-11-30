#using scripts\common\utility;
#using scripts\common\weapon;
#using script_1ade2fa7cae9593d;
#using script_2dc447b1dd033a26;

// Blackwing Station: Outbreak - HERO PACKAGE body keeper (BO7 Kronos), 11-29.
// Picking a hero (lua\blackwing_operators_post.lua) sets bw_hero / bw_hero_grp / bw_hero_skin / bw_hero_body. This file
// makes the host WEAR that hero in the match and keeps it on: first spawn, mid-match pick, revive, respawn, every round.
//   Route A "skin"  : bw_hero_skin (verified BO7 operator skin ref from the hero data) or, for an operator body
//                     body_c_<x>_pl_<y>, the matching loot skin "<x>_pl_<y>_skin" when the game accepts it for the
//                     player. Uses the game's own operator call (the one Phantom Menu "look" and modes.gsc use), so
//                     body + head + first-person arms all come from the real BO7 skin. First person stays.
//   Route B "model" : every other body (BO7 zombie / NPC / civilian models): Forge-style detachall + setmodel(body),
//                     third person (bw_hero_cam). setmodel does not touch the first-person arms; for body_c_* models
//                     the matching vm_c_* arms name goes to dvar bw_hero_arms_want for zm_blackwing_heroes_arms.gsc.
// Re-apply triggers (polled every 0.5 s, no Lua timer needed): pick changed, host (re)spawned (+1.5 s), revived
//   (+1 s), round number changed, and a 5 s check that the skin id / model is still ours.
// Forge play-as hand-over: while this file runs it sets bw_hero_playas 0 (+ bw_hero_gsc_owned 1) so the Lua 8 s
//   timer and the in-match pick no longer send scr_gb_playas (Forge would detachall + setmodel over our skin). If
//   this file fails to link, nothing is changed and the old Forge path still works.
// Dvars read : bw_hero, bw_hero_body, bw_hero_skin, bw_hero_gsc (1 = on, 0 = off + hand back to Forge),
//              bw_hero_cam (0 first person, 1 third person, 2 auto = third only for route B; default 2),
//              bw_hero_head (1 = ask the arms file to attach head_c_<x> on a route-B body_c_* model; default 0),
//              bw_hero_arms (manual arms model override, read by the arms file).
// Dvars set  : bw_hero_status (debug line), bw_hero_playas, bw_hero_gsc_owned, bw_hero_arms_want, bw_hero_arms_seq,
//              bw_hero_head_want, bw_hero_detach_seq (bumped only when detachall + setmodel really ran).
// Kronos rules: no literal 0 (level.bwh_z = int("0")), values on level / self fields (locals are lost after calls
//   and waits), no calls into our other files or Forge, getdvar (never getdvarstring), apply runs in its own thread
//   so a failing game call cannot stop the keeper loop.

autoexec bwh_init()
{
    level thread bwh_main();
}

bwh_main()
{
    while (!isdefined(level.gamemodebundle))
    {
        waitframe();
    }
    wait 1;
    level.bwh_z = int("0");
    level.bwh_neg = int("-1");
    setdvar("bw_hero_status", "started");
    bwh_import();
    for (;;)
    {
        wait 0.5;
        level bwh_tick();
    }
}

// ---------------------------------------------------------------- saved picks (11-29 CHARACTERS LOAD)
// Lua cannot CREATE a dvar, so a lobby pick never reached the match. blackwing_operators_post.lua also keeps the picks as
// one entry "bwhero=<v1>.<v2>..." in Kronos's own dvar kronos_bo6_var, which exists in the lobby and which Kronos's
// mp_bo6_store.gsc saves to its store file (so it survives a restart). Here, once per match: every pick dvar is
// created (so the Lua can write it later) and, when empty, filled from that entry. "-" = empty slot.
// Dvar set: bw_hero_import (debug line, copied into poi_reg.log by the Lua).
bwh_import()
{
    level.bwh_im_names = [];
    level.bwh_im_names[level.bwh_im_names.size] = "bw_hero";
    level.bwh_im_names[level.bwh_im_names.size] = "bw_hero_grp";
    level.bwh_im_names[level.bwh_im_names.size] = "bw_hero_skin";
    level.bwh_im_names[level.bwh_im_names.size] = "bw_hero_body";
    level.bwh_im_names[level.bwh_im_names.size] = "bw_hero_outfit";
    level.bwh_im_names[level.bwh_im_names.size] = "bw_op_skin";
    level.bwh_im_names[level.bwh_im_names.size] = "bw_comp_pick_1";
    level.bwh_im_names[level.bwh_im_names.size] = "bw_comp_pick_2";
    level.bwh_im_names[level.bwh_im_names.size] = "bw_comp_pick_3";
    level.bwh_im_names[level.bwh_im_names.size] = "bw_comp_pick_4";
    level.bwh_im_names[level.bwh_im_names.size] = "bw_comp_pick_5";
    level.bwh_im_vals = [];
    level.bwh_im_found = "no";
    level.bwh_im_parts = strtok(getdvar(@"kronos_bo6_var", ""), ";");
    for (level.bwh_im_i = level.bwh_z; level.bwh_im_i < level.bwh_im_parts.size; level.bwh_im_i++)
    {
        level.bwh_im_kv = strtok(level.bwh_im_parts[level.bwh_im_i], "=");
        if (level.bwh_im_kv.size == 2 && level.bwh_im_kv[level.bwh_z] == "bwhero")
        {
            level.bwh_im_vals = strtok(level.bwh_im_kv[1], ".");
            level.bwh_im_found = "yes";
        }
    }
    level.bwh_im_filled = level.bwh_z;
    for (level.bwh_im_i = level.bwh_z; level.bwh_im_i < level.bwh_im_names.size; level.bwh_im_i++)
    {
        level.bwh_im_n = level.bwh_im_names[level.bwh_im_i];
        level.bwh_im_v = getdvar(level.bwh_im_n);
        if (!isdefined(level.bwh_im_v))
        {
            level.bwh_im_v = "";
        }
        if (level.bwh_im_v == "" && level.bwh_im_i < level.bwh_im_vals.size && level.bwh_im_vals[level.bwh_im_i] != "-")
        {
            level.bwh_im_v = level.bwh_im_vals[level.bwh_im_i];
            level.bwh_im_filled = level.bwh_im_filled + 1;
        }
        setdvar(level.bwh_im_n, level.bwh_im_v);
    }
    // created empty so the Lua (names, Hero Assault kits) can write them in the match
    for (level.bwh_im_i = 1; level.bwh_im_i <= 5; level.bwh_im_i++)
    {
        level.bwh_im_k = "bw_comp_pick_name_" + level.bwh_im_i;
        level.bwh_im_v = getdvar(level.bwh_im_k);
        if (!isdefined(level.bwh_im_v))
        {
            level.bwh_im_v = "";
        }
        setdvar(level.bwh_im_k, level.bwh_im_v);
    }
    setdvar("bw_hero_import", "entry=" + level.bwh_im_found + " filled=" + level.bwh_im_filled + " hero=" + getdvar("bw_hero")
        + " skin=" + getdvar("bw_hero_skin"));
}

// ---------------------------------------------------------------- host + switches
bwh_host()
{
    if (!isdefined(level.players) || level.players.size < 1)
    {
        return undefined;
    }
    for (level.bwh_i = level.bwh_z; level.bwh_i < level.players.size; level.bwh_i++)
    {
        level.bwh_c = level.players[level.bwh_i];
        if (isdefined(level.bwh_c) && !isbot(level.bwh_c) && level.bwh_c function_b36623eefe0028c8())
        {
            return level.bwh_c;
        }
    }
    return level.players[level.bwh_z];
}

bwh_tick()
{
    level.bwh_p = bwh_host();
    if (!isdefined(level.bwh_p))
    {
        setdvar("bw_hero_status", "waiting for the host");
        return;
    }

    // kill switch: bw_hero_gsc 0 = this file stops, restores the stock operator and gives play-as back to Forge/Lua
    if (getdvarint("bw_hero_gsc", 1) < 1)
    {
        if (getdvar(@"bw_hero_gsc_owned", "0") == "1")
        {
            setdvar("bw_hero_gsc_owned", "0");
            setdvar("bw_hero_playas", "1");
        }
        if (isdefined(level.bwh_p.bwh_mode) && level.bwh_p.bwh_mode != "" && !istrue(level.bwh_p.bwh_busy))
        {
            level.bwh_p.bwh_busy = 1;
            level.bwh_p.bwh_busy_t = gettime();
            level.bwh_p thread bwh_restore();
        }
        setdvar("bw_hero_status", "off (bw_hero_gsc 0) - Forge play-as path is back");
        return;
    }

    // Forge play-as hand-over. bw_hero_playas 0 that we did not set = the player turned hero bodies off.
    level.bwh_pa = getdvar(@"bw_hero_playas", "1");
    if (level.bwh_pa == "0" && getdvar(@"bw_hero_gsc_owned", "0") != "1")
    {
        setdvar("bw_hero_status", "off (bw_hero_playas 0 set by the player; bw_hero_gsc_owned 1 lets this file run)");
        return;
    }
    if (level.bwh_pa != "0")
    {
        setdvar("bw_hero_playas", "0");
        setdvar("bw_hero_gsc_owned", "1");
    }

    level.bwh_p bwh_player_tick();
}

// ---------------------------------------------------------------- per tick, self = host
bwh_player_tick()
{
    if (!isdefined(self.bwh_init))
    {
        self.bwh_init = 1;
        self.bwh_hid = level.bwh_z;
        self.bwh_alive_was = level.bwh_z;
        self.bwh_ls_was = level.bwh_z;
        self.bwh_life = level.bwh_z;
        self.bwh_round = level.bwh_neg;
        self.bwh_applies = level.bwh_z;
        self.bwh_need = 1;
        self.bwh_why = "match start";
        self.bwh_due = gettime() + 1500;
        self.bwh_key_done = "";
        self.bwh_mode = "";
        self.bwh_info = "";
        self.bwh_busy = level.bwh_z;
        self.bwh_vfail = level.bwh_z;
        self.bwh_next_check = gettime() + 5000;
        self.bwh_bad_ref = "";
        self.bwh_cam3 = level.bwh_z;
    }

    // a game call that errored inside the apply thread leaves bwh_busy set: give up on that skin ref after 4 s
    if (istrue(self.bwh_busy))
    {
        if (gettime() - self.bwh_busy_t > 4000)
        {
            self.bwh_busy = level.bwh_z;
            if (isdefined(self.bwh_try_ref) && self.bwh_try_ref != "")
            {
                self.bwh_bad_ref = self.bwh_try_ref;
            }
            self.bwh_need = 1;
            self.bwh_why = "retry after a stuck apply";
            self.bwh_due = gettime() + 500;
        }
        return;
    }

    if (!isalive(self))
    {
        self.bwh_alive_was = level.bwh_z;
        bwh_status("host dead - re-applies on respawn");
        return;
    }
    if (!self.bwh_alive_was)
    {
        self.bwh_alive_was = 1;
        self.bwh_life = self.bwh_life + 1;
        self.bwh_vfail = level.bwh_z;
        if (self.bwh_life >= 2)
        {
            self.bwh_need = 1;
            self.bwh_why = "respawn";
            self.bwh_due = gettime() + 1500;
        }
    }

    if (isdefined(self.inlaststand) && self.inlaststand)
    {
        self.bwh_ls_was = 1;
        return;
    }
    if (self.bwh_ls_was)
    {
        self.bwh_ls_was = level.bwh_z;
        self.bwh_need = 1;
        self.bwh_why = "revive";
        self.bwh_due = gettime() + 1000;
    }

    if (isdefined(level.round_number) && level.round_number != self.bwh_round)
    {
        if (self.bwh_round >= 1)
        {
            self.bwh_need = 1;
            self.bwh_why = "round " + level.round_number;
        }
        self.bwh_round = level.round_number;
    }

    // what the host picked
    self.bwh_hid = getdvarint("bw_hero", level.bwh_z);
    self.bwh_want_body = getdvar(@"bw_hero_body", "");
    self.bwh_want_skin = getdvar(@"bw_hero_skin", "");
    if (!isdefined(self.bwh_want_body))
    {
        self.bwh_want_body = "";
    }
    if (!isdefined(self.bwh_want_skin))
    {
        self.bwh_want_skin = "";
    }
    if (self.bwh_hid < 1)
    {
        self.bwh_want_body = "";
        self.bwh_want_skin = "";
    }
    self.bwh_key = "" + self.bwh_hid + "|" + self.bwh_want_body + "|" + self.bwh_want_skin;
    // 11-29 fix: only a NEW key (re)schedules. Before, the due time was pushed 250 ms ahead on EVERY tick while
    // key != key_done, so the apply never started ("applies 0" for ever).
    if (!isdefined(self.bwh_key_seen))
    {
        self.bwh_key_seen = "";
    }
    if (self.bwh_key != self.bwh_key_done && self.bwh_key != self.bwh_key_seen)
    {
        self.bwh_key_seen = self.bwh_key;
        self.bwh_need = 1;
        self.bwh_why = "pick";
        self.bwh_vfail = level.bwh_z;
        self.bwh_bad_ref = "";
        if (self.bwh_due < gettime() + 250)
        {
            self.bwh_due = gettime() + 250;
        }
    }

    // 5 s check: is the body still ours?
    if (!self.bwh_need && gettime() >= self.bwh_next_check)
    {
        self.bwh_next_check = gettime() + 5000;
        if (self bwh_still_ours() < 1 && self.bwh_vfail < 3)
        {
            self.bwh_vfail = self.bwh_vfail + 1;
            self.bwh_need = 1;
            self.bwh_why = "body was reset (" + self.bwh_vfail + "/3)";
            self.bwh_due = gettime();
        }
    }

    if (self.bwh_need && gettime() >= self.bwh_due)
    {
        self.bwh_need = level.bwh_z;
        self.bwh_key_done = self.bwh_key;
        self.bwh_applies = self.bwh_applies + 1;
        self.bwh_busy = 1;
        self.bwh_busy_t = gettime();
        self.bwh_info = "apply " + self.bwh_applies + " started (" + self.bwh_why + ")";
        if (self.bwh_want_body == "" && self.bwh_want_skin == "")
        {
            setdvar("bw_hero_path", "none");
            self thread bwh_restore();
        }
        else
        {
            self thread bwh_apply();
        }
    }
    bwh_status(self.bwh_info);
}

bwh_status(text)
{
    level.bwh_st = text;
    if (!isdefined(level.bwh_p))
    {
        setdvar("bw_hero_status", level.bwh_st);
        return;
    }
    setdvar("bw_hero_status", level.bwh_st + " | path " + getdvar(@"bw_hero_path", "-") + " | hero " + level.bwh_p.bwh_hid
        + " why " + level.bwh_p.bwh_why + " life " + level.bwh_p.bwh_life + " round " + level.bwh_p.bwh_round + " applies "
        + level.bwh_p.bwh_applies + " cam3 " + level.bwh_p.bwh_cam3);
}

// 1 = the host still wears what we put on, 0 = the game reset it (or nothing to check)
bwh_still_ours()
{
    if (self.bwh_mode == "skin")
    {
        if (!isdefined(self.operatorcustomization) || !isdefined(self.operatorcustomization.skinref) || !isdefined(self.bwh_skin_id))
        {
            return 1;
        }
        self.bwh_now_id = namespace_952965bfef60cff8::function_fae2e7aa6e279966(self.operatorcustomization.skinref);
        if (isdefined(self.bwh_now_id) && self.bwh_now_id != self.bwh_skin_id)
        {
            return level.bwh_z;
        }
        return 1;
    }
    if (self.bwh_mode == "model")
    {
        if (isdefined(self.model) && ("" + self.model) != self.bwh_model)
        {
            return level.bwh_z;
        }
        return 1;
    }
    return 1;
}

// ---------------------------------------------------------------- names
// operator ref of a skin ref: up to the part after "pl" (sat_usa_pl_red_proto_skin -> sat_usa_pl_red)
bwh_op_of(r)
{
    level.bwh_oo_r = r;
    level.bwh_oo_t = strtok(level.bwh_oo_r, "_");
    level.bwh_oo_s = "";
    for (level.bwh_oo_i = level.bwh_z; level.bwh_oo_i < level.bwh_oo_t.size; level.bwh_oo_i++)
    {
        if (level.bwh_oo_s != "")
        {
            level.bwh_oo_s = level.bwh_oo_s + "_";
        }
        level.bwh_oo_s = level.bwh_oo_s + level.bwh_oo_t[level.bwh_oo_i];
        if (level.bwh_oo_i >= 1 && level.bwh_oo_t[level.bwh_oo_i - 1] == "pl")
        {
            return level.bwh_oo_s;
        }
    }
    return level.bwh_oo_s;
}

// body_c_sat_usa_pl_amber_proto -> level.bwh_rest = "sat_usa_pl_amber_proto" (1), else "" (0)
bwh_body_rest(b)
{
    level.bwh_br_b = b;
    level.bwh_rest = "";
    level.bwh_br_t = strtok(level.bwh_br_b, "_");
    if (level.bwh_br_t.size < 6 || level.bwh_br_t[level.bwh_z] != "body" || level.bwh_br_t[1] != "c")
    {
        return level.bwh_z;
    }
    level.bwh_br_pl = level.bwh_z;
    for (level.bwh_br_i = 2; level.bwh_br_i < level.bwh_br_t.size; level.bwh_br_i++)
    {
        if (level.bwh_rest != "")
        {
            level.bwh_rest = level.bwh_rest + "_";
        }
        level.bwh_rest = level.bwh_rest + level.bwh_br_t[level.bwh_br_i];
        if (level.bwh_br_t[level.bwh_br_i] == "pl" && level.bwh_br_i >= 3 && level.bwh_br_i < level.bwh_br_t.size - 1)
        {
            level.bwh_br_pl = 1;
        }
    }
    if (!level.bwh_br_pl)
    {
        return level.bwh_z;
    }
    return 1;
}

bwh_cam(third)
{
    self.bwh_cam_want = third;
    self.bwh_cam_mode = getdvarint("bw_hero_cam", 2);
    if (self.bwh_cam_mode == 1)
    {
        self.bwh_cam_want = 1;
    }
    else if (self.bwh_cam_mode < 1)
    {
        self.bwh_cam_want = level.bwh_z;
    }
    if (self.bwh_cam_want)
    {
        self setcamerathirdperson(1);
        self.bwh_cam3 = 1;
        return;
    }
    if (self.bwh_cam3)
    {
        self setcamerathirdperson(level.bwh_z);
        self.bwh_cam3 = level.bwh_z;
    }
}

bwh_arms(name)
{
    level.bwh_arms_n = name;
    setdvar("bw_hero_arms_want", level.bwh_arms_n);
    level.bwh_arms_seq = getdvarint("bw_hero_arms_seq", level.bwh_z) + 1;
    setdvar("bw_hero_arms_seq", "" + level.bwh_arms_seq);
}

// ---------------------------------------------------------------- apply (own thread, self = host)
bwh_remember_orig()
{
    if (isdefined(self.bwh_orig_id) || !isdefined(self.operatorcustomization) || !isdefined(self.operatorcustomization.skinref))
    {
        return;
    }
    self.bwh_orig_id = namespace_952965bfef60cff8::function_fae2e7aa6e279966(self.operatorcustomization.skinref);
    if (isdefined(self.bwh_orig_id) && self.bwh_orig_id >= 1)
    {
        self.bwh_orig_ref = namespace_952965bfef60cff8::function_f54ecb89dfab8e8c(self.bwh_orig_id);
    }
}

bwh_apply()
{
    self endon(#"disconnect");
    self bwh_remember_orig();

    // Route A: a real BO7 operator skin (body + head + arms)
    self.bwh_try_ref = "";
    if (self.bwh_want_skin != "")
    {
        self.bwh_try_ref = self.bwh_want_skin;
    }
    else if (bwh_body_rest(self.bwh_want_body))
    {
        self.bwh_try_ref = level.bwh_rest + "_skin";
    }
    self.bwh_steps = "A ref '" + self.bwh_try_ref + "'";
    if (!isdefined(self.operatorcustomization))
    {
        self.bwh_steps = self.bwh_steps + " no operatorcustomization";
    }
    else if (self.bwh_try_ref != "" && self.bwh_try_ref == self.bwh_bad_ref)
    {
        self.bwh_steps = self.bwh_steps + " refused before (skipped)";
    }
    if (self.bwh_try_ref != "" && self.bwh_try_ref != self.bwh_bad_ref && isdefined(self.operatorcustomization))
    {
        self.bwh_info = "A: checking " + self.bwh_try_ref;
        self.bwh_ok = self function_41d9b8754a37a071(self.bwh_try_ref);
        self.bwh_steps = self.bwh_steps + " valid=" + (istrue(self.bwh_ok) ? "1" : "0");
        if (istrue(self.bwh_ok))
        {
            self.bwh_try_op = bwh_op_of(self.bwh_try_ref);
            self.bwh_info = "A: operator call " + self.bwh_try_op + " / " + self.bwh_try_ref;
            self operator::function_8a20b5520866f917(self.bwh_try_op, self.bwh_try_ref);
            self.bwh_steps = self.bwh_steps + " call(" + self.bwh_try_op + ") returned";
            wait 0.25;
            self.bwh_skin_id = undefined;
            if (isdefined(self.operatorcustomization) && isdefined(self.operatorcustomization.skinref))
            {
                self.bwh_skin_id = namespace_952965bfef60cff8::function_fae2e7aa6e279966(self.operatorcustomization.skinref);
            }
            if (isdefined(self.bwh_skin_id) && (!isdefined(self.bwh_orig_id) || self.bwh_skin_id != self.bwh_orig_id || self.bwh_try_ref == self.bwh_orig_ref))
            {
                self.bwh_mode = "skin";
                self.bwh_model = "";
                self bwh_cam(level.bwh_z);
                self bwh_arms("");
                setdvar("bw_hero_path", "skin");
                self.bwh_info = "SKIN " + self.bwh_try_ref + " (id " + self.bwh_skin_id + ", was " + (isdefined(self.bwh_orig_id) ? self.bwh_orig_id : "?")
                    + ", arms from the skin) [" + self.bwh_steps + "]";
                self.bwh_try_ref = "";
                self.bwh_busy = level.bwh_z;
                return;
            }
        }
        if (istrue(self.bwh_ok))
        {
            self.bwh_steps = self.bwh_steps + " but skin id " + (isdefined(self.bwh_skin_id) ? self.bwh_skin_id : "none") + " = refused";
        }
        self.bwh_bad_ref = self.bwh_try_ref;
    }
    self.bwh_try_ref = "";

    // Route B: BO7 look-alike model (Forge play-as calls)
    if (self.bwh_want_body == "")
    {
        setdvar("bw_hero_path", "none");
        self.bwh_info = "NONE hero " + self.bwh_hid + " has no usable skin and no body - stock operator [" + self.bwh_steps + "]";
        self.bwh_busy = level.bwh_z;
        return;
    }
    if (self.bwh_mode == "skin" && isdefined(self.bwh_orig_ref) && isstring(self.bwh_orig_ref) && self.bwh_orig_ref != "")
    {
        // leaving a hero skin: put the player's own operator back first (its arms), then the model goes on top
        self.bwh_r_op = bwh_op_of(self.bwh_orig_ref);
        self operator::function_8a20b5520866f917(self.bwh_r_op, self.bwh_orig_ref);
        wait 0.25;
    }
    self.bwh_model = self.bwh_want_body;
    self.bwh_steps = self.bwh_steps + " | B body " + self.bwh_model;
    if (!isdefined(self.model) || ("" + self.model) != self.bwh_model)
    {
        self.bwh_info = "B: setmodel " + self.bwh_model;
        self detachall();
        self setmodel(self.bwh_model);
        self.bwh_steps = self.bwh_steps + " setmodel returned, model now " + (isdefined(self.model) ? ("" + self.model) : "undefined");
        // optional head for a body_c_* model: attach is not used by any linked BO7 script yet, so the arms file does it
        setdvar("bw_hero_head_want", "");
        if (getdvarint("bw_hero_head", level.bwh_z) >= 1 && bwh_body_rest(self.bwh_model))
        {
            setdvar("bw_hero_head_want", "head_c_" + level.bwh_rest);
        }
        level.bwh_dseq = getdvarint("bw_hero_detach_seq", level.bwh_z) + 1;
        setdvar("bw_hero_detach_seq", "" + level.bwh_dseq);
    }
    self.bwh_mode = "model";
    self bwh_cam(1);
    if (bwh_body_rest(self.bwh_model))
    {
        self bwh_arms("vm_c_" + level.bwh_rest);
    }
    else
    {
        self bwh_arms("");
    }
    setdvar("bw_hero_path", "body");
    self.bwh_info = "BODY " + self.bwh_model + " (third person; arms want '" + getdvar(@"bw_hero_arms_want", "") + "') [" + self.bwh_steps + "]";
    self.bwh_busy = level.bwh_z;
}

// back to the player's own BO7 operator (hero cleared, or bw_hero_gsc 0)
bwh_restore()
{
    self endon(#"disconnect");
    if (self.bwh_mode != "" && isdefined(self.bwh_orig_ref) && isstring(self.bwh_orig_ref) && self.bwh_orig_ref != "")
    {
        if (self function_41d9b8754a37a071(self.bwh_orig_ref))
        {
            self.bwh_r_op = bwh_op_of(self.bwh_orig_ref);
            self operator::function_8a20b5520866f917(self.bwh_r_op, self.bwh_orig_ref);
        }
    }
    if (self.bwh_cam3)
    {
        self setcamerathirdperson(level.bwh_z);
        self.bwh_cam3 = level.bwh_z;
    }
    self bwh_arms("");
    self.bwh_mode = "";
    self.bwh_model = "";
    self.bwh_info = "NONE no hero picked - stock BO7 operator";
    self.bwh_busy = level.bwh_z;
}
