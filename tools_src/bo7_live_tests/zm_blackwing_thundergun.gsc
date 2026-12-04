// zm_blackwing_thundergun.gsc - Thunder Gun for BO7 Kronos, every Zombies map. The RULES are BO3's own (_zm_weap_thundergun.gsc): reach 1200,
// blast tube 180 wide; under 480 units they die and fly, under 900 they get 75 damage and fall, under 1200 they get 15 damage and fall; 2 shots + 12.
// The LOOK is the ORIGINAL BO3 world model "bw_thundergun" (mod folder bw_thundergun, served by Stock Mod Zones). BO7's own gun is put away
// (disableweapons) and the model is held in front of the player by script. Without that mod the BO7 shotgun stays in the hand.
// level.bw_tg_give = function pointer, self = the player. Dvars: bw_tg_look 1/0, bw_tg_mode 1 = own gun put away, 2 = own gun stays, bw_tg_st (status),
// bw_tg_fwd / bw_tg_left / bw_tg_up = place of the model.
#using scripts\common\utility;
#using scripts\common\trace;
#using scripts\common\weapon;
#using scripts\mp\zm\zm_utility;
#using scripts\common\ai\aitypes\shared\zombie\zombie_knockdown;

autoexec bw_tg_init()
{
    level thread bw_tg_main();
}

bw_tg_main()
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
    level.bw_tg_z = int("0");
    level.bw_tg_gun = "sat_sh_akita_mp";
    level.bw_tg_wc = trace::create_world_contents();
    level.bw_tg_fx = loadfxasset("vfx_jup_ob_gameplay_zm_weapons_perk_pdh_explo_med");
    level.bw_tg_m = "bw_thundergun";
    level.bw_tg_has = modelexists(level.bw_tg_m);
    level.bw_tg_give = &bw_tg_dogive;
    setdvar("bw_tg_st", "ready, real model " + level.bw_tg_has);
}

bw_tg_build()
{
    self.bw_tg_w = weapon::buildweapon(level.bw_tg_gun, getweapondefaultattachments(level.bw_tg_gun));
}

// self = player
bw_tg_dogive()
{
    self endon(#"disconnect");
    self.bw_tg_w = undefined;
    level.bw_tg_has = modelexists(level.bw_tg_m);
    self thread bw_tg_build();
    wait 0.3;
    if (!isdefined(self.bw_tg_w) || isnullweapon(self.bw_tg_w))
    {
        setdvar("bw_tg_st", "could not build the gun");
        return;
    }
    self.bw_tg_l = self getweaponslistprimaries();
    if (isdefined(self.bw_tg_l) && self.bw_tg_l.size >= 3)
    {
        self takeweapon(self getcurrentweapon());
    }
    self giveweapon(self.bw_tg_w);
    self switchtoweaponimmediate(self.bw_tg_w);
    self setweaponammoclip(self.bw_tg_w, 2);
    self setweaponammostock(self.bw_tg_w, 12);
    self.bw_tg_t = level.bw_tg_z;
    self.bw_tg_n = level.bw_tg_z;
    self.bw_tg_cl = 2;
    self.bw_tg_re = 12;
    self.bw_tg_rl = level.bw_tg_z;
    setdvar("bw_tg_st", "given");
    if (!isdefined(self.bw_tg_on))
    {
        self.bw_tg_on = 1;
        self thread bw_tg_fired();
        self thread bw_tg_hold();
    }
}

bw_tg_held()
{
    if (!isalive(self) || !isdefined(self.bw_tg_w) || (isdefined(self.inlaststand) && self.inlaststand))
    {
        return false;
    }
    if (isdefined(self.bw_tg_off))
    {
        return true;
    }
    return issubstr("" + getcompleteweaponname(self getcurrentweapon()), "sat_sh_akita");
}

// BO7's shotgun fires by itself (mode 2, or without the real model)
bw_tg_fired()
{
    self endon(#"disconnect");
    while (true)
    {
        self waittill(#"weapon_fired");
        if (!isdefined(self.bw_tg_off) && self bw_tg_held() && gettime() - self.bw_tg_t > 500)
        {
            self.bw_tg_t = gettime();
            self.bw_tg_n++;
            self.bw_tg_cl--;
            self bw_tg_blast();
            self bw_tg_ammo();
        }
    }
}

// 2 in the gun + 12: our own count, shown on BO7's ammo counter
bw_tg_ammo()
{
    if (self.bw_tg_cl < level.bw_tg_z)
    {
        self.bw_tg_cl = level.bw_tg_z;
    }
    self setweaponammoclip(self.bw_tg_w, self.bw_tg_cl);
    self setweaponammostock(self.bw_tg_w, self.bw_tg_re);
    self iprintln("Thunder Gun " + self.bw_tg_cl + " / " + self.bw_tg_re);
}

bw_tg_load()
{
    if (self.bw_tg_rl > level.bw_tg_z)
    {
        if (gettime() > self.bw_tg_rl)
        {
            while (self.bw_tg_cl < 2 && self.bw_tg_re > level.bw_tg_z)
            {
                self.bw_tg_cl++;
                self.bw_tg_re--;
            }
            self.bw_tg_rl = level.bw_tg_z;
            self bw_tg_ammo();
        }
        return;
    }
    if (self.bw_tg_cl < 2 && self.bw_tg_re > level.bw_tg_z && gettime() - self.bw_tg_t > 700 && (self.bw_tg_cl < 1 || self reloadbuttonpressed()))
    {
        self.bw_tg_rl = gettime() + 2600;
    }
}

// BO3's own sorting: tube of 180 around the line of fire
bw_tg_blast()
{
    self.bw_tg_f = anglestoforward(self getplayerangles());
    self.bw_tg_e = self geteye();
    self.bw_tg_k = level.bw_tg_z;
    self.bw_tg_d = level.bw_tg_z;
    playfx(level.bw_tg_fx, self.bw_tg_e + self.bw_tg_f * 110);
    earthquake(0.6, 0.8, self.origin, 400);
    self.bw_tg_a = getaiarray(zm_utility::get_zombie_team());
    for (self.bw_tg_i = level.bw_tg_z; self.bw_tg_i < self.bw_tg_a.size; self.bw_tg_i++)
    {
        self.bw_tg_o = self.bw_tg_a[self.bw_tg_i];
        if (!isdefined(self.bw_tg_o) || !isalive(self.bw_tg_o))
        {
            continue;
        }
        self.bw_tg_c = self.bw_tg_o.origin + (0, 0, 40);
        self.bw_tg_v = self.bw_tg_c - self.bw_tg_e;
        self.bw_tg_r = length(self.bw_tg_v);
        self.bw_tg_q = vectordot(self.bw_tg_v, self.bw_tg_f);
        if (self.bw_tg_r > 1200 || self.bw_tg_q < level.bw_tg_z)
        {
            continue;
        }
        self.bw_tg_s = self.bw_tg_v - self.bw_tg_f * self.bw_tg_q;
        if (length(self.bw_tg_s) > 180)
        {
            continue;
        }
        self.bw_tg_h = trace::ray_trace(self.bw_tg_e, self.bw_tg_c, self, level.bw_tg_wc);
        if (isdefined(self.bw_tg_h) && self.bw_tg_h["fraction"] < 0.9)
        {
            continue;
        }
        if (self.bw_tg_r < 480)
        {
            self.bw_tg_m = (480 * 480 - self.bw_tg_r * self.bw_tg_r) / (480 * 480);
            self.bw_tg_g = vectornormalize(self.bw_tg_v);
            if (self.bw_tg_r > 70 && length(self.bw_tg_s) > 1)
            {
                self.bw_tg_g = self.bw_tg_g + vectornormalize(self.bw_tg_s);
            }
            self.bw_tg_g = (self.bw_tg_g[level.bw_tg_z], self.bw_tg_g[1], abs(self.bw_tg_g[2]) + 0.4) * (500 + 500 * self.bw_tg_m);
            self.bw_tg_o dodamage(self.bw_tg_o.health + 666, self.origin, self, self, "MOD_EXPLOSIVE");
            self.bw_tg_k++;
            if (isdefined(self.bw_tg_o) && !isalive(self.bw_tg_o))
            {
                self.bw_tg_o startragdollfromimpact("torso_upper", self.bw_tg_g);
            }
            continue;
        }
        self.bw_tg_d++;
        if (self.bw_tg_r < 900)
        {
            self.bw_tg_o dodamage(75, self.origin, self, self, "MOD_EXPLOSIVE");
        }
        else
        {
            self.bw_tg_o dodamage(15, self.origin, self, self, "MOD_EXPLOSIVE");
        }
        if (isdefined(self.bw_tg_o) && isalive(self.bw_tg_o) && (!isdefined(self.bw_tg_o.aicategory) || self.bw_tg_o.aicategory == "normal") && !(self.bw_tg_o zombie_knockdown::is_knockdowned()))
        {
            self.bw_tg_o zombie_knockdown::knockdown_ai(self.origin, 200);
        }
    }
    setdvar("bw_tg_st", "shot " + self.bw_tg_n + " killed " + self.bw_tg_k + " down " + self.bw_tg_d);
}

// the look: the real model in front of the player, only while the gun is in the hand
bw_tg_putback()
{
    if (isdefined(self.bw_tg_x))
    {
        self.bw_tg_x delete();
        self.bw_tg_x = undefined;
    }
    if (isdefined(self.bw_tg_off))
    {
        self.bw_tg_off = undefined;
        self enableweapons();
    }
}

bw_tg_hold()
{
    self endon(#"disconnect");
    while (true)
    {
        if (!(self bw_tg_held()) || getdvarint("bw_tg_look", 1) < 1 || !level.bw_tg_has)
        {
            self bw_tg_putback();
            wait 0.1;
            continue;
        }
        if (!isdefined(self.bw_tg_x))
        {
            self.bw_tg_x = spawn("script_model", self geteye());
            self.bw_tg_x setmodel(level.bw_tg_m);
            self.bw_tg_x notsolid();
            self.bw_tg_x showonlytoplayer(self);
            self.bw_tg_dn = 14;
        }
        if (getdvarint("bw_tg_mode", 1) == 1)
        {
            if (!isdefined(self.bw_tg_off))
            {
                self.bw_tg_off = 1;
                self disableweapons();
            }
            if (self weaponswitchbuttonpressed())
            {
                self bw_tg_other();
                continue;
            }
            if (self attackbuttonpressed() && self.bw_tg_cl > level.bw_tg_z && self.bw_tg_rl < 1 && gettime() - self.bw_tg_t > 900)
            {
                self.bw_tg_t = gettime();
                self.bw_tg_n++;
                self.bw_tg_cl--;
                self thread bw_tg_blast();
                self bw_tg_ammo();
            }
            self bw_tg_load();
        }
        else if (isdefined(self.bw_tg_off))
        {
            self.bw_tg_off = undefined;
            self enableweapons();
        }
        self bw_tg_follow();
        waitframe();
    }
}

// the change-weapon button: the other gun
bw_tg_other()
{
    self bw_tg_putback();
    wait 0.1;
    self.bw_tg_l = self getweaponslistprimaries();
    for (self.bw_tg_j = level.bw_tg_z; self.bw_tg_j < self.bw_tg_l.size; self.bw_tg_j++)
    {
        if (!issubstr("" + getcompleteweaponname(self.bw_tg_l[self.bw_tg_j]), "sat_sh_akita"))
        {
            self switchtoweapon(self.bw_tg_l[self.bw_tg_j]);
            break;
        }
    }
    wait 1.2;
}

bw_tg_follow()
{
    self.bw_tg_aa = self getplayerangles();
    self.bw_tg_ff = anglestoforward(self.bw_tg_aa);
    self.bw_tg_ll = anglestoleft(self.bw_tg_aa);
    self.bw_tg_uu = anglestoup(self.bw_tg_aa);
    // the gun goes down while it loads and comes up when it is drawn, and kicks back after a shot
    self.bw_tg_go = level.bw_tg_z;
    if (self.bw_tg_rl > level.bw_tg_z)
    {
        self.bw_tg_go = 14;
    }
    self.bw_tg_dn = self.bw_tg_dn + (self.bw_tg_go - self.bw_tg_dn) * 0.2;
    self.bw_tg_kk = level.bw_tg_z;
    if (self.bw_tg_n > level.bw_tg_z && gettime() - self.bw_tg_t < 400)
    {
        self.bw_tg_kk = 7 * (400 - gettime() + self.bw_tg_t) / 400;
    }
    self.bw_tg_bb = level.bw_tg_z;
    if (length(self getvelocity()) > 30)
    {
        self.bw_tg_bb = sin(gettime() * 0.6) * 0.5;
    }
    self.bw_tg_x.origin = self geteye() + self.bw_tg_ff * (getdvarfloat("bw_tg_fwd", 20) - self.bw_tg_kk) + self.bw_tg_ll * getdvarfloat("bw_tg_left", -9) + self.bw_tg_uu * (getdvarfloat("bw_tg_up", -17) - self.bw_tg_dn + self.bw_tg_bb);
    self.bw_tg_x.angles = combineangles(self.bw_tg_aa, (level.bw_tg_z - self.bw_tg_kk, level.bw_tg_z, level.bw_tg_z));
}
