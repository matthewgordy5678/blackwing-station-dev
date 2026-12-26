#using scripts\common\utility;
#using scripts\mp\zm\zm_utility;
#using scripts\common\callbacks;

// Blackwing ZOMBIE WALK 3 (12-24, owner: "the zombies like slide across the map"). Our own code.
// WHY THEY SLIDE: our maps have no BO7 walk mesh, so the map script carries every zombie on an invisible mover (bw_a_mv). BO7's zombie thinks it
// stands still and plays its standing pose.
// 1 (12-23): a second body on top: never moved, no head. 2 (12-24 night): a loop over the standing state; live on The Giant it never began (its
// long list was in the way), and a state is called "zombie_base|idle", not "idle", so its second way could not work.
// 3: the way BO7 itself plays one move on a zombie: the state "animscripted" holds it, so the standing pose does not come back, then the walk / run /
// sprint loop of its OWN set at the speed it is carried with. Near a player it is let go, so that it hits as always. The feet are looked at: if they
// stand still with this way (3) it tries the loop alone (1); if that fails too, the next zombies are the walking BO3 ones, where their pack is on.
// dvar bw_zwalk "0" = off, "2" = the BO3 ones at once; bw_zwalk_way "3" / "1" = only this way. Read: "k1 zwalk:" in poi_reg.log, blackwing_zwalk3_out.
// Kronos rules kept: no literal 0 (level.bwz_z = int("0")), all state on level / entity fields, arrays by append.

autoexec bwz_init()
{
    // the even mover of 12-08 was only on for Kino; on the other maps a zombie ran after a point it had not reached: it rushed and stood (1aaa7ade)
    if (getdvar(@"bw_zmv", "") == "")
    {
        setdvar(@"bw_zmv", "1");
    }
    level thread bwz_main();
    level thread bwz_inside();
}

// BO7 takes a third of the health about every second where no zone of its OWN map is ("outside the playable area"). Our maps stand high above it, so
// that is everywhere: The Giant 12-24, 84 of 250 again and again. BO7 has this field for its own jump pads and puts it back afterwards, so again and again.
bwz_inside()
{
    while (!isdefined(level.players))
    {
        waitframe();
    }
    while (true)
    {
        wait 0.1;
        if (!isdefined(level.bw_own))
        {
            continue;
        }
        foreach (pp in level.players)
        {
            if (!isdefined(pp) || (isdefined(pp.b_ignore_playable_area_check) && pp.b_ignore_playable_area_check))
            {
                continue;
            }
            pp.b_ignore_playable_area_check = 1;
            if (isdefined(level.bwz_logd))
            {
                bwz_log("inside", "own map " + level.bw_own + ": BO7's outside-the-map damage is off");
            }
        }
    }
}

bwz_main()
{
    while (!isdefined(level.gamemodebundle))
    {
        waitframe();
    }
    wait 3;
    if (!utility::iszm())
    {
        return;
    }
    level.bwz_z = int("0");
    level.bwz_logd = [];
    level.bwz_as = [];        // animation set -> 1 its loops are being read, 2 ready
    level.bwz_li = [];        // animation set -> index of each loop
    level.bwz_ls = [];        // animation set -> own speed of each loop, units a second
    level.bwz_ln = [];        // animation set -> length of each loop, seconds
    level.bwz_lc = [];        // animation set -> 1 = a crawl loop
    level.bwz_made = level.bwz_z;
    level.bwz_live = level.bwz_z;
    level.bwz_play = level.bwz_z;     // loops begun
    level.bwz_g3 = level.bwz_z;       // looks at the feet, way 3: they moved
    level.bwz_b3 = level.bwz_z;       // they did not
    level.bwz_g1 = level.bwz_z;
    level.bwz_b1 = level.bwz_z;
    level.bwz_far = level.bwz_z;      // zombies that left their mover
    level.bwz_way = 3;
    if (getdvar(@"bw_zwalk", "") == "")
    {
        setdvar(@"bw_zwalk", "1");
    }
    setdvar(@"bw_zwalk_st", "waiting for carried zombies");
    bwz_log("version", "version 3.2");
    level.bwz_laid = level.bwz_z;
    level callback::add(#"on_ai_killed", &bwz_died);
    level thread bwz_hurt();
    if (getdvar(@"bw_zwalk", "") == "2")
    {
        bwz_bo3("asked for");
    }
    level.bwz_next = gettime() + 5000;
    while (true)
    {
        wait 0.2;
        if (gettime() > level.bwz_next)
        {
            level.bwz_next = gettime() + 5000;
            bwz_state();
        }
        if (getdvar(@"bw_zwalk", "") == "0")
        {
            continue;
        }
        level.bwz_all = getaiarray(zm_utility::get_zombie_team());
        if (!isdefined(level.bwz_all))
        {
            continue;
        }
        for (level.bwz_i = level.bwz_z; level.bwz_i < level.bwz_all.size; level.bwz_i++)
        {
            level.bwz_a = level.bwz_all[level.bwz_i];
            if (!isdefined(level.bwz_a) || !isalive(level.bwz_a) || !isdefined(level.bwz_a.bw_a_mv) || isdefined(level.bwz_a.bw_wk_e) || isdefined(level.bwz_a.bwz_on))
            {
                continue;
            }
            if (!isdefined(level.bwz_a.bwz_seen))
            {
                level.bwz_a.bwz_seen = gettime();      // the BO3 walker comes first
                continue;
            }
            if (gettime() - level.bwz_a.bwz_seen < 300)
            {
                continue;
            }
            level.bwz_a.bwz_on = 1;
            level.bwz_a thread bwz_one();
            level.bwz_a thread bwz_end(level.bwz_a.bw_a_mv);
        }
    }
}

// 12-25 owner: "once zombies die they stand up". An explosion kills without a death animation, BO7 only throws the loose body; on our maps that ends after
// about 1.5 s and the corpse shows its last pose, walking. So the corpse is laid on its back while the loose body is still falling.
bwz_died(params)
{
    if (!isdefined(self) || (!isdefined(level.bw_own) && !isdefined(level.bw_a_p)) || !isdefined(level.bwz_logd) || getdvar(@"bw_zdown", "") == "0")
    {
        return;
    }
    if (!istrue(self.forceragdollimmediate) && !istrue(self.do_immediate_ragdoll))
    {
        return;
    }
    self.bwz_bd = self.body;
    if (!isdefined(self.bwz_bd))
    {
        self.bwz_bd = self getcorpseentity();
    }
    if (!isdefined(self.bwz_bd))
    {
        bwz_log("down_none", "a body to lay down was not there");
        return;
    }
    self.bwz_bd.bwz_up = self.origin;
    self.bwz_bd thread bwz_down();
}

// self = the corpse
bwz_down()
{
    self endon(#"death");
    self endon(#"entitydeleted");
    wait 0.9;
    if (!isdefined(self) || !isdefined(self.bwz_up))
    {
        return;
    }
    self.bwz_dr = "" + self isragdoll();
    self.origin = self.bwz_up + (level.bwz_z, level.bwz_z, 9);
    self.angles = (270, self.angles[1], level.bwz_z);
    level.bwz_laid = level.bwz_laid + 1;
    bwz_log("down", "bodies laid down: the first one, loose body still on " + self.bwz_dr + ", angles now " + self.angles);
}

// set = an animation set: reads its walk, run, sprint and crawl loops once: index, own speed, length. Some every frame, nobody waits for the rest
bwz_read(set)
{
    level endon("game_ended");
    level.bwz_as[set] = 1;
    level.bwz_li[set] = [];
    level.bwz_ls[set] = [];
    level.bwz_ln[set] = [];
    level.bwz_lc[set] = [];
    r = spawnstruct();
    r.al = archetypegetaliases(set, "move_loop");
    if (!isdefined(r.al))
    {
        bwz_log("noloops_" + set, "set " + set + " has no move_loop");
        return;
    }
    r.n = level.bwz_z;
    r.sl = 1000.0;
    r.sh = level.bwz_z;
    foreach (al in r.al)
    {
        if (!isdefined(al))
        {
            continue;
        }
        r.a = "" + al;
        // the moon's low gravity, the calm wandering ones: not for a zombie that comes for a player
        if (issubstr(r.a, "lowg") || issubstr(r.a, "wander") || issubstr(r.a, "investigate"))
        {
            continue;
        }
        r.x = archetypegetrandomalias(set, "move_loop", al);
        if (!isdefined(r.x))
        {
            continue;
        }
        r.y = animsetgetanimfromindex(set, "move_loop", r.x);
        if (!isdefined(r.y))
        {
            continue;
        }
        r.l = getanimlength(r.y);
        r.d = getmovedelta(r.y, level.bwz_z, 1);
        if (!isdefined(r.l) || !isdefined(r.d) || r.l < 0.1)
        {
            continue;
        }
        r.v = length2d(r.d) / r.l;
        // forward only: none that goes sideways or back, none that stands
        if (r.v < 12 || r.d[level.bwz_z] < abs(r.d[1]) * 3)
        {
            continue;
        }
        r.k = level.bwz_z;
        if (issubstr(r.a, "crawl"))
        {
            r.k = 1;
        }
        r.i = level.bwz_li[set].size;
        level.bwz_li[set][r.i] = r.x;
        level.bwz_ls[set][r.i] = r.v;
        level.bwz_ln[set][r.i] = r.l;
        level.bwz_lc[set][r.i] = r.k;
        if (r.v < r.sl)
        {
            r.sl = r.v;
        }
        if (r.v > r.sh)
        {
            r.sh = r.v;
        }
        r.n++;
        if (r.n % 10 == 9)
        {
            waitframe();
        }
    }
    bwz_log("read_" + set, "set " + set + ": " + level.bwz_li[set].size + " loops forward, speed " + int(r.sl) + " to " + int(r.sh));
    level.bwz_as[set] = 2;
}

// self = a zombie, sp = its speed, cr = 1 crawls: a loop whose own speed is near (self.bwz_ix = its place in the list) and the rate (self.bwz_ra)
bwz_pick(sp, cr)
{
    self.bwz_ix = undefined;
    self.bwz_ra = 1;
    self.bwz_pb = undefined;
    self.bwz_pc = level.bwz_z;
    self.bwz_ps = level.bwz_ls[self.bwz_set];
    for (self.bwz_pi = level.bwz_z; self.bwz_pi < self.bwz_ps.size; self.bwz_pi++)
    {
        if (level.bwz_lc[self.bwz_set][self.bwz_pi] != cr)
        {
            continue;
        }
        self.bwz_pq = sp / self.bwz_ps[self.bwz_pi];
        self.bwz_pd = abs(self.bwz_pq - 1);
        if (self.bwz_pd < 0.25)
        {
            self.bwz_pc++;
            if (randomint(self.bwz_pc) < 1)             // each fitting loop has the same chance
            {
                self.bwz_ix = self.bwz_pi;
                self.bwz_ra = self.bwz_pq;
            }
        }
        if (self.bwz_pc < 1 && (!isdefined(self.bwz_pb) || self.bwz_pd < self.bwz_pb))
        {
            self.bwz_pb = self.bwz_pd;
            self.bwz_ix = self.bwz_pi;
            self.bwz_ra = self.bwz_pq;
        }
    }
    if (self.bwz_ra < 0.6)
    {
        self.bwz_ra = 0.6;
    }
    if (self.bwz_ra > 1.6)
    {
        self.bwz_ra = 1.6;
    }
}

// self = a zombie: BO7's scripted state on, like its own asm_setanimscripted
bwz_hold()
{
    self.bwz_hd = 1;
    self.bwz_ht = gettime();
    self animmode("noclip");
    self orientmode("face angle", self.bw_a_mv.angles[1]);
    self.bwz_oy = self.bw_a_mv.angles[1];
    if (isdefined(self._blackboard))
    {
        self._blackboard.animscriptedactive = 1;
    }
    self asmsetstate(self.asmname, "animscripted");
    self scriptedanimstarted();
}

// self = a zombie: BO7's zombie has itself again
bwz_free()
{
    if (self.bwz_hd < 1)
    {
        return;
    }
    self.bwz_hd = level.bwz_z;
    self.bwz_rt = gettime();
    if (isdefined(self._blackboard))
    {
        self._blackboard.animscriptedactive = level.bwz_z;
    }
    self scriptedanimfinished();
}

// self = a zombie: begins (again) the loop it was given
bwz_go()
{
    self.bwz_pt = gettime();
    self.bwz_fs = level.bwz_z;
    self.bwz_fn = level.bwz_z;
    self.bwz_f1 = undefined;
    level.bwz_play = level.bwz_play + 1;
    self.bwz_nx = gettime() + int(1000 * level.bwz_ln[self.bwz_set][self.bwz_ix] / self.bwz_ra);
    self aisetanim("move_loop", level.bwz_li[self.bwz_set][self.bwz_ix], self.bwz_ra);
}

// self = a zombie: how far its feet went, seen from its body, since the loop began. Judged after 0.7 s
bwz_feet()
{
    if (self.bwz_ft < 1)
    {
        return;
    }
    self.bwz_f3 = rotatevectorinverted(self gettagorigin("j_ankle_le") - self.origin, self.angles);
    self.bwz_f4 = rotatevectorinverted(self gettagorigin("j_ankle_ri") - self.origin, self.angles);
    if (isdefined(self.bwz_f1))
    {
        self.bwz_fs = self.bwz_fs + distance(self.bwz_f3, self.bwz_f1) + distance(self.bwz_f4, self.bwz_f2);
        self.bwz_fn++;
    }
    self.bwz_f1 = self.bwz_f3;
    self.bwz_f2 = self.bwz_f4;
    if (self.bwz_fn < 6)
    {
        return;
    }
    // six looks of 0.1 s each: a walking zombie moves both feet together at least 20 units, a standing one 1 or 2
    self.bwz_fw = 1;
    if (self.bwz_hd > level.bwz_z)
    {
        self.bwz_fw = 3;
    }
    if (self.bwz_fs > 8)
    {
        if (self.bwz_fw > 1)
        {
            level.bwz_g3 = level.bwz_g3 + 1;
        }
        else
        {
            level.bwz_g1 = level.bwz_g1 + 1;
        }
        bwz_log("feet_good_" + self.bwz_fw, "way " + self.bwz_fw + ": THE FEET MOVE, " + int(self.bwz_fs) + " in 0.6 s, carried with " + int(self.bwz_v));
    }
    else
    {
        if (self.bwz_fw > 1)
        {
            level.bwz_b3 = level.bwz_b3 + 1;
        }
        else
        {
            level.bwz_b1 = level.bwz_b1 + 1;
        }
        bwz_log("feet_bad_" + self.bwz_fw, "way " + self.bwz_fw + ": the feet stand still, " + int(self.bwz_fs) + " in 0.6 s, state " + self.bwz_cs);
        self.bwz_ag = 1;                                 // begin again
    }
    self.bwz_fs = level.bwz_z;
    self.bwz_fn = level.bwz_z;
    bwz_judge();
}

// which way works
bwz_judge()
{
    if (getdvar(@"bw_zwalk_way", "") == "3")
    {
        level.bwz_way = 3;
        return;
    }
    if (getdvar(@"bw_zwalk_way", "") == "1")
    {
        level.bwz_way = 1;
        return;
    }
    if (level.bwz_way == 3 && level.bwz_b3 > 7 && level.bwz_g3 * 3 < level.bwz_b3)
    {
        level.bwz_way = 1;
        level.bwz_b1 = level.bwz_z;
        level.bwz_g1 = level.bwz_z;
        bwz_log("way1", "way 3 does not work (" + level.bwz_g3 + " good, " + level.bwz_b3 + " bad): now way 1");
    }
    if (level.bwz_way == 1 && level.bwz_b1 > 11 && level.bwz_g1 * 3 < level.bwz_b1 && !isdefined(level.bwz_stop))
    {
        level.bwz_stop = 1;
        bwz_log("stop", "way 1 does not work either (" + level.bwz_g1 + " good, " + level.bwz_b1 + " bad)");
        bwz_bo3("BO7's zombies do not play the loop");
    }
}

// from now on new zombies are the walking BO3 ones of the map script (bw_wk_on looks at level.bw_wk_k), where the pack bw_walk_der is on
bwz_bo3(why)
{
    if (!isdefined(level.bw_wk_k) || level.bw_wk_k.size > level.bwz_z)
    {
        bwz_log("bo3", "BO3 walkers (" + why + "): the map has its own already, or no list");
        return;
    }
    foreach (kd in strtok("der1,48 155.6 36 344 20 1.8 20 2.13;der2,48 122.1 36 344 20 1.8 20 2.67", ";"))
    {
        level.bwz_kp = strtok(kd, ",");
        level.bwz_kk = "bw_w_" + level.bwz_kp[level.bwz_z] + "_";
        if (!modelexists(level.bwz_kk + "w" + level.bwz_z))
        {
            continue;
        }
        level.bwz_kt = strtok(level.bwz_kp[1], " ");
        level.bwz_kc = spawnstruct();
        level.bwz_kc.key = level.bwz_kk;
        level.bwz_kc.wn = int(level.bwz_kt[level.bwz_z]);
        level.bwz_kc.ww = float(level.bwz_kt[1]);
        level.bwz_kc.rn = int(level.bwz_kt[2]);
        level.bwz_kc.rw = float(level.bwz_kt[3]);
        level.bwz_kc.an = int(level.bwz_kt[4]);
        level.bwz_kc.as = float(level.bwz_kt[5]);
        level.bwz_kc.dn = int(level.bwz_kt[6]);
        level.bwz_kc.ds = float(level.bwz_kt[7]);
        level.bw_wk_k[level.bw_wk_k.size] = level.bwz_kc;
    }
    bwz_log("bo3", "BO3 walkers (" + why + "): " + level.bw_wk_k.size + " kinds");
}

// self = a zombie: distance to the nearest player who can play, on the floor; far away when he is on another floor
bwz_near()
{
    self.bwz_nd = 100000.0;
    foreach (pp in level.players)
    {
        if (isdefined(pp) && isalive(pp) && abs(pp.origin[2] - self.origin[2]) < 90)
        {
            self.bwz_nq = distance2d(pp.origin, self.origin);
            if (self.bwz_nq < self.bwz_nd)
            {
                self.bwz_nd = self.bwz_nq;
            }
        }
    }
}

// self = a zombie on a mover, until it dies
bwz_one()
{
    self endon(#"death");
    if (!isdefined(self.asmname) || !isdefined(self.animsetname))
    {
        bwz_log("noset", "a carried zombie without an animation set");
        return;
    }
    self.bwz_set = self.animsetname;
    if (!self asmhasstate(self.asmname, "move_loop"))
    {
        bwz_log("nomove_" + self.asmname, self.asmname + " has no move_loop: left alone");
        return;
    }
    self.bwz_s3 = self asmhasstate(self.asmname, "animscripted");
    if (!isdefined(level.bwz_as[self.bwz_set]))
    {
        level thread bwz_read(self.bwz_set);
    }
    while (level.bwz_as[self.bwz_set] < 2)
    {
        wait 0.1;
    }
    if (level.bwz_li[self.bwz_set].size < 1)
    {
        return;
    }
    level.bwz_made = level.bwz_made + 1;
    self.bwz_v = level.bwz_z;
    self.bwz_go2 = level.bwz_z;
    self.bwz_ac = level.bwz_z;                           // 1 = our loop is on
    self.bwz_hd = level.bwz_z;                           // 1 = in BO7's scripted state
    self.bwz_rt = level.bwz_z;
    self.bwz_ht = level.bwz_z;
    self.bwz_pv = level.bwz_z;
    self.bwz_pt = level.bwz_z;
    self.bwz_nx = level.bwz_z;
    self.bwz_oy = level.bwz_z;
    self.bwz_pc2 = level.bwz_z;
    self.bwz_ag = undefined;
    self.bwz_ft = level.bwz_z;
    if (self tagexists("j_ankle_le") && self tagexists("j_ankle_ri"))
    {
        self.bwz_ft = 1;
    }
    self.bwz_lp = self.bw_a_mv.origin;
    self.bwz_lt = gettime();
    bwz_log("first", "first carried zombie: " + self.model + ", set " + self.bwz_set + ", scripted state " + self.bwz_s3 + ", ankles " + self.bwz_ft + ", " + int(distance(self.origin, self.bw_a_mv.origin)) + " from its mover");
    while (true)
    {
        wait 0.1;
        if (isdefined(self.bw_wk_e) || !isdefined(self.bw_a_mv))
        {
            self bwz_free();
            break;
        }
        self.bwz_dt2 = (gettime() - self.bwz_lt) / 1000;
        if (self.bwz_dt2 < 0.04)
        {
            continue;
        }
        self.bwz_d = distance2d(self.bw_a_mv.origin, self.bwz_lp) / self.bwz_dt2;
        self.bwz_lp = self.bw_a_mv.origin;
        self.bwz_lt = gettime();
        if (self.bwz_d > 700)
        {
            self.bwz_d = level.bwz_z;                    // it was put somewhere else by the script
        }
        self.bwz_v = self.bwz_v * 0.5 + self.bwz_d * 0.5;
        if (self.bwz_v > 14)
        {
            self.bwz_go2 = 1;
            if (!isdefined(self.bwz_sh) && !isdefined(self.bw_x_hid) && !isdefined(self.bw_x_wait))
            {
                self.bwz_sh = 1;
                self show();                             // it is on its way: it has to be seen
            }
        }
        else if (self.bwz_v < 6)
        {
            self.bwz_go2 = level.bwz_z;
        }
        self.bwz_cs = self asmgetcurrentstate(self.asmname);
        if (!isdefined(self.bwz_cs))
        {
            continue;
        }
        self.bwz_cs = "" + self.bwz_cs;                  // "zombie_base|idle"
        if (distance(self.origin, self.bw_a_mv.origin) > 48)
        {
            level.bwz_far = level.bwz_far + 1;
            bwz_log("far", "a zombie is " + int(distance(self.origin, self.bw_a_mv.origin)) + " from its mover, state " + self.bwz_cs + ", held " + self.bwz_hd);
        }
        if (getdvar(@"bw_zwalk", "") == "0" || isdefined(level.bwz_stop) || self.bwz_go2 < 1)
        {
            self bwz_free();
            self bwz_rest();
            continue;
        }
        // BO7's zombie does something of its own (hits, is hurt, falls): leave it alone, begin again afterwards
        if (!issubstr(self.bwz_cs, "idle") && !issubstr(self.bwz_cs, "animscripted"))
        {
            bwz_log("busy_" + self.bwz_cs, "BO7's own state: " + self.bwz_cs + " (held " + self.bwz_hd + ")");
            self bwz_free();
            self.bwz_ac = level.bwz_z;
            continue;
        }
        // held or not: near a player it has to be free to hit. If it only runs behind him it is held again after half a second
        self bwz_near();
        self.bwz_wh = level.bwz_z;
        if (level.bwz_way > 2 && self.bwz_s3)
        {
            self.bwz_wh = 1;
            if (self.bwz_nd < 90)
            {
                if (self.bwz_hd > level.bwz_z && gettime() - self.bwz_ht > 700)
                {
                    self.bwz_wh = level.bwz_z;
                }
                if (self.bwz_nd < 64 || (self.bwz_hd < 1 && gettime() - self.bwz_rt < 500))     // 3.1: at the player it stays free to hit
                {
                    self.bwz_wh = level.bwz_z;
                }
            }
        }
        if (self.bwz_wh != self.bwz_hd)
        {
            if (self.bwz_wh > level.bwz_z)
            {
                self bwz_hold();
                self.bwz_ag = 1;
            }
            else
            {
                self bwz_free();
                self asmsetstate(self.asmname, "idle");
                self.bwz_ag = 1;
            }
        }
        else if (self.bwz_hd > level.bwz_z && !issubstr(self.bwz_cs, "animscripted"))
        {
            bwz_log("lost", "the scripted state was left by itself: now " + self.bwz_cs);
            self bwz_hold();
            self.bwz_ag = 1;
        }
        else if (self.bwz_hd > level.bwz_z && abs(angleclamp180(self.bw_a_mv.angles[1] - self.bwz_oy)) > 4)
        {
            self.bwz_oy = self.bw_a_mv.angles[1];
            self orientmode("face angle", self.bwz_oy);
        }
        // the set speed where the map script keeps to it (bw_a_zm), else the measured one
        self.bwz_sp = self.bwz_v;
        if (isdefined(self.bw_a_sp) && isdefined(self.bw_a_zm) && self.bw_a_zm)
        {
            // 3.1: in a crowd the map script takes half steps; bwz_hv = how much of the last steps were half ones
            self.bwz_hq = level.bwz_z;
            if (isdefined(self.bw_a_hf))
            {
                self.bwz_hq = 1;
            }
            if (!isdefined(self.bwz_hv))
            {
                self.bwz_hv = self.bwz_hq;
            }
            self.bwz_hv = self.bwz_hv * 0.7 + self.bwz_hq * 0.3;
            self.bwz_sp = self.bw_a_sp * (1 - self.bwz_hv * 0.5);
        }
        self.bwz_cr = level.bwz_z;
        if (isdefined(self._blackboard) && istrue(self._blackboard.var_6391b373c0f57a6d))
        {
            self.bwz_cr = 1;                             // it lost its legs
        }
        // another loop: it begins to walk, crawls now, or its speed is far from the one the loop was taken for (at most once a second)
        if (self.bwz_ac < 1 || self.bwz_cr != self.bwz_pc2 || (gettime() - self.bwz_pt > 1000 && (self.bwz_sp > self.bwz_pv * 1.25 || self.bwz_sp < self.bwz_pv * 0.75)))
        {
            self bwz_pick(self.bwz_sp, self.bwz_cr);
            if (!isdefined(self.bwz_ix))
            {
                bwz_log("noloop_" + self.bwz_cr, "no loop for crawl " + self.bwz_cr + " in " + self.bwz_set);
                self bwz_free();
                continue;
            }
            self.bwz_ac = 1;
            self.bwz_ag = undefined;
            self.bwz_pv = self.bwz_sp;
            self.bwz_pc2 = self.bwz_cr;
            self bwz_go();
            bwz_log("play_" + int(self.bwz_sp / 60), "speed " + int(self.bwz_sp) + ": loop " + level.bwz_li[self.bwz_set][self.bwz_ix] + " with own speed " + int(level.bwz_ls[self.bwz_set][self.bwz_ix]) + ", rate " + self.bwz_ra + ", held " + self.bwz_hd);
        }
        else if (isdefined(self.bwz_ag) || gettime() > self.bwz_nx)
        {
            self.bwz_ag = undefined;
            // 3.1: a new round of the same loop takes the speed of now; another loop where this one would be too slow or too fast
            self.bwz_ra = self.bwz_sp / level.bwz_ls[self.bwz_set][self.bwz_ix];
            if (self.bwz_ra < 0.7 || self.bwz_ra > 1.4)
            {
                self bwz_pick(self.bwz_sp, self.bwz_cr);
            }
            self.bwz_pv = self.bwz_sp;
            self bwz_go();                               // the loop is at its end, or something took it away
        }
        self bwz_feet();
    }
}

// self = a zombie that stands now: BO7's standing pose again
bwz_rest()
{
    if (self.bwz_ac < 1 && !issubstr(self.bwz_cs, "animscripted"))
    {
        return;
    }
    self.bwz_ac = level.bwz_z;
    if (issubstr(self.bwz_cs, "animscripted") || issubstr(self.bwz_cs, "idle"))
    {
        self asmsetstate(self.asmname, "idle");
    }
}

// self = a zombie, mv = its mover: the map script never takes the mover away, so hundreds of them would fill the match: it goes 10 s after the death
bwz_end(mv)
{
    level.bwz_live = level.bwz_live + 1;
    self waittill(#"death");
    level.bwz_live = level.bwz_live - 1;
    if (isdefined(self))
    {
        if (isdefined(self.bwz_hd) && self.bwz_hd > level.bwz_z && isdefined(self._blackboard))
        {
            self._blackboard.animscriptedactive = level.bwz_z;      // like BO7's own scenes at a death: so that it falls
        }
        self.bwz_hd = level.bwz_z;
        self.bwz_on = undefined;                         // BO7 may use the same entity for the next zombie
        self.bwz_seen = undefined;
        self.bwz_sh = undefined;
    }
    wait 10;
    if (isdefined(mv))
    {
        mv delete();
    }
}

// who hurts a player: on The Giant (12-24) health went away and no zombie was seen
bwz_hurt()
{
    level.bwz_hn = level.bwz_z;
    while (level.bwz_hn < 10)
    {
        wait 0.1;
        foreach (pp in level.players)
        {
            if (!isdefined(pp) || !isalive(pp) || !isdefined(pp.health))
            {
                continue;
            }
            if (isdefined(pp.bwz_hp) && pp.health < pp.bwz_hp - 15)
            {
                level.bwz_hn++;
                level.bwz_hd = 100000.0;
                level.bwz_he = undefined;
                level.bwz_hl = getaiarray(zm_utility::get_zombie_team());
                foreach (zz in level.bwz_hl)
                {
                    if (isdefined(zz) && distance(zz.origin, pp.origin) < level.bwz_hd)
                    {
                        level.bwz_hd = distance(zz.origin, pp.origin);
                        level.bwz_he = zz;
                    }
                }
                level.bwz_ht = "player lost " + (pp.bwz_hp - pp.health) + " at " + int(pp.origin[level.bwz_z]) + " " + int(pp.origin[1]) + " " + int(pp.origin[2]) + ", zombies " + level.bwz_hl.size;
                if (isdefined(level.bwz_he))
                {
                    level.bwz_ht = level.bwz_ht + ", nearest " + int(level.bwz_hd) + " " + level.bwz_he.model + ", carried " + isdefined(level.bwz_he.bw_a_mv) + ", hidden by script " + isdefined(level.bwz_he.bw_x_hid);
                }
                bwz_log("hurt_" + level.bwz_hn, level.bwz_ht);
            }
            pp.bwz_hp = pp.health;
        }
    }
}

bwz_state()
{
    level.bwz_sl = "made " + level.bwz_made + " alive " + level.bwz_live + " way " + level.bwz_way + " loops begun " + level.bwz_play + " way 3 moved " + level.bwz_g3 + " stood " + level.bwz_b3 + " way 1 moved " + level.bwz_g1 + " stood " + level.bwz_b1 + " off the mover " + level.bwz_far;
    setdvar(@"bw_zwalk_st", level.bwz_sl);
    nengine_store_set("blackwing_zwalk3_out", "state", level.bwz_sl);
    nengine_store_save("blackwing_zwalk3_out", "state");
}

// one line per key and match
bwz_log(key, msg)
{
    level.bwz_lk = key;
    level.bwz_lm = msg;
    if (isdefined(level.bwz_logd[level.bwz_lk]) || level.bwz_logd.size > 60)
    {
        return;
    }
    level.bwz_logd[level.bwz_lk] = 1;
    if (!isdefined(level.bw_bots_message_seq))
    {
        level.bw_bots_message_seq = int("0");
    }
    level.bw_bots_message_seq = level.bw_bots_message_seq + 1;
    setdvar("bw_bots_msg_" + (level.bw_bots_message_seq % 32), "" + level.bw_bots_message_seq + "|k1 zwalk: " + level.bwz_lm);
    setdvar("bw_bots_msg_seq", "" + level.bw_bots_message_seq);
    nengine_store_set("blackwing_zwalk3_out", level.bwz_lk, level.bwz_lm);
    nengine_store_save("blackwing_zwalk3_out", "state");
}
