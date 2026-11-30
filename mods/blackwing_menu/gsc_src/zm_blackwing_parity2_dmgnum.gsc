#using scripts\common\utility;
#using scripts\common\ai\aitypes\shared\zombie\zombie_utils;
#using scripts\mp\mp_agent_damage;

// Blackwing Station: Outbreak - BO3 PLAY row DAMAGE NUMBERS on BO7 (PARITY 2 helper, 11-29). Our own code.
// BO7 has its own floating damage-number widget: mp_agent_damage::display_damage_number (custom_perks' Twin Spirit
// shows its magic bullets with it). This file calls it for every player hit on a zombie, so no screen projection is
// needed: the game places the number over the zombie itself. Own file: if the builtin namespace refuses, only this goes.
//   bw_p2_dmgnum 0 off (BO7 as it is) | 1 every hit | 2 headshots and kills only (BO3 "yellow" numbers)
// Note: if a BO7 option already shows numbers for normal hits, ON shows a second copy; the row says so.
// Kronos rules: no literal 0 (level.bw_dnz = int("0")), state on level / entity fields, no cross-file calls.
// Debug: bw_p2d_gsc = "loaded", bw_p2d_dbg = "<n> numbers shown".

autoexec bw_dn_init()
{
    level thread bw_dn_main();
}

bw_dn_main()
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
    level.bw_dnz = int("0");
    level.bw_dn_n = level.bw_dnz;
    level.bw_dn_mode = level.bw_dnz;
    setdvar("bw_p2d_gsc", "loaded");
    setdvar("bw_p2d_dbg", "hooked");
    level zombie_utils::register_zombie_agent_damage_callback(&bw_dn_on_damage);
    level thread bw_dn_loop();
}

bw_dn_loop()
{
    for (;;)
    {
        wait 0.5;
        level.bw_dn_mode = getdvarint("bw_p2_dmgnum", level.bw_dnz);
        if (getdvarint("bw_enabled", 1) < 1)
        {
            level.bw_dn_mode = level.bw_dnz;
        }
        if (level.bw_dn_n >= 1 && (!isdefined(level.bw_dn_logged) || level.bw_dn_logged != level.bw_dn_n))
        {
            level.bw_dn_logged = level.bw_dn_n;
            setdvar("bw_p2d_dbg", "" + level.bw_dn_n + " numbers shown");
        }
    }
}

// self = the zombie; never changes the damage (-1)
bw_dn_on_damage(dmg_struct)
{
    if (level.bw_dn_mode < 1)
    {
        return -1;
    }
    self.bw_dn_ds = dmg_struct;
    if (!isdefined(self.bw_dn_ds) || !isdefined(self.bw_dn_ds.idamage) || self.bw_dn_ds.idamage < 1)
    {
        return -1;
    }
    self.bw_dn_atk = self.bw_dn_ds.eattacker;
    if (isdefined(self.bw_dn_atk) && !isplayer(self.bw_dn_atk) && isdefined(self.bw_dn_atk.owner) && isplayer(self.bw_dn_atk.owner))
    {
        self.bw_dn_atk = self.bw_dn_atk.owner;
    }
    if (!isdefined(self.bw_dn_atk) || !isplayer(self.bw_dn_atk))
    {
        return -1;
    }
    self.bw_dn_loc = self.bw_dn_ds.shitloc;
    if (!isdefined(self.bw_dn_loc))
    {
        self.bw_dn_loc = "torso_upper";
    }
    self.bw_dn_mod = self.bw_dn_ds.smeansofdeath;
    if (!isdefined(self.bw_dn_mod))
    {
        self.bw_dn_mod = "MOD_RIFLE_BULLET";
    }
    if (level.bw_dn_mode == 2)
    {
        self.bw_dn_head = (self.bw_dn_loc == "head" || self.bw_dn_loc == "helmet" || self.bw_dn_loc == "neck");
        self.bw_dn_kill = (isdefined(self.health) && self.bw_dn_ds.idamage >= self.health);
        if (!self.bw_dn_head && !self.bw_dn_kill)
        {
            return -1;
        }
    }
    self.bw_dn_w = self.bw_dn_ds.sweapon;
    self.bw_dn_amt = int(self.bw_dn_ds.idamage);
    self.bw_dn_pos = self.origin + (0, 0, 60);
    // own thread: a refusal in the widget call never touches the damage itself
    self thread bw_dn_show();
    return -1;
}

// self = the zombie
bw_dn_show()
{
    self.bw_dn_s_atk = self.bw_dn_atk;
    self.bw_dn_s_loc = self.bw_dn_loc;
    self.bw_dn_s_mod = self.bw_dn_mod;
    self.bw_dn_s_w = self.bw_dn_w;
    self.bw_dn_s_amt = self.bw_dn_amt;
    self.bw_dn_s_pos = self.bw_dn_pos;
    level.bw_dn_n = level.bw_dn_n + 1;
    mp_agent_damage::display_damage_number(self.bw_dn_s_atk, self, self.bw_dn_s_loc, self.bw_dn_s_mod, self.bw_dn_s_w, self.bw_dn_s_amt, self.bw_dn_s_pos, level.bw_dnz, undefined, level.bw_dnz, level.bw_dnz);
}
