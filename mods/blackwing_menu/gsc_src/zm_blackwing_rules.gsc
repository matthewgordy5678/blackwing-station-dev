#using scripts\common\utility;
#using scripts\common\powerups;
#using script_4c770a9a4ad7659c;
#using script_77dca3b46e01eb1e;
#using script_3f8889c16399185c;
#using script_2301d27669c5a079;
#using scripts\common\callbacks;
#using scripts\common\ai\aitypes\shared\zombie\zombie_utils;
#using scripts\mp\zm\zm_utility;
#using scripts\mp\zm\systems\zm_round_logic;

// Blackwing Station: Outbreak - match RULES (BO3 menu rules brought to BO7 Kronos).
// UI: mods/blackwing_menu/lua/blackwing_rules_post.lua (F5). Every rule reads dvar bw_rule_<name>; 0 = stock.
//   bw_rule_zspeed      0 stock | 1 walkers | 2 runners | 3 sprinters | 4 super sprinters
//   bw_rule_headshots   0 | 1   bullets only hurt zombies in the head (melee / explosives / wonder weapons still count)
//   bw_rule_hardcore    0 | 1   100 health at most, health never comes back by itself
//   bw_rule_vampire     0 | 1   health drains 2 a second down to 15, every zombie kill heals 25
//   bw_rule_difficulty  0 normal | 1 easy (zombies take x1.5) | 2 hard (x0.8) | 3 extreme (x0.6) | 4 expert (x0.4)
//                       | 5 random (one of 1..4 per match, published as bw_rule_difficulty_pick)
//   bw_rule_start_round 0 | N   jump to round N once at the first round, + N x 1,000 points (100,000 at most)
//   bw_rule_drops       0 stock | 1 more (5% a kill) | 2 lots (15% a kill) extra power-up drops
// Hooks copied from scripts that link: zombie_utils speed stack / agent damage callback (zm_cursed_reimagined),
// callback::add(#"on_ai_killed") + powerups::powerup_drop (custom_perks), zm_round_logic round jump (modtools_zm).
// Kronos (11-29 fix): NO literal 0 anywhere (it comes out undefined: acts disassembly had 16 GetZero here, which made
// ZOMBIE SPEED NORMAL turn every zombie into a super sprinter and VAMPIRE never drain). Zero = level.bw_rz (int("0")),
// "== 0" tests are written as "!x" / "< 1", and every value lives on level / entity fields (locals are not kept).
// Player loops start from a 1 s poll as well as player_spawned (the host can spawn before we register).
// Debug dvar bw_rules_dbg = "<step>" so poi_reg.log / the console shows how far the script got.

autoexec bw_rules_init()
{
    level thread bw_rules_main();
}

bw_rules_main()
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
    // level vars set before level.gamemodebundle are wiped at match start: everything is set here
    level.bw_rz = int("0");
    level.bw_rule_sr_done = level.bw_rz;
    level.bw_rule_pu = [];
    level.bw_rule_pu[level.bw_rule_pu.size] = "full_ammo";
    level.bw_rule_pu[level.bw_rule_pu.size] = "insta_kill";
    level.bw_rule_pu[level.bw_rule_pu.size] = "bonus_points_team";
    level.bw_rule_pu[level.bw_rule_pu.size] = "full_armor";
    level.bw_rule_pu[level.bw_rule_pu.size] = "fire_sale";
    level.bw_rule_pu[level.bw_rule_pu.size] = "nuke";
    level.bw_rule_pu[level.bw_rule_pu.size] = "double_points";
    level.bw_rule_pu[level.bw_rule_pu.size] = "carpenter";
    level.bw_rule_pu_ok = undefined;
    setdvar("bw_rules_gsc", "loaded");
    setdvar("bw_rules_dbg", "main");

    level zombie_utils::register_zombie_agent_damage_callback(&bw_rules_on_damage);
    level callback::add(#"on_ai_killed", &bw_rules_on_killed);
    level callback::add(#"player_spawned", &bw_rules_player_spawned);
    level callback::add("on_round_start", &bw_rules_round_start);
    level thread bw_rules_speed_loop();
    level thread bw_rules_poll_loop();
    setdvar("bw_rules_dbg", "hooked");
}

// ---------------------------------------------------------------- 1 s poll: player loops + start round fallback
bw_rules_poll_loop()
{
    for (;;)
    {
        wait 1;
        if (isdefined(level.players))
        {
            for (level.bw_rule_pi = level.bw_rz; level.bw_rule_pi < level.players.size; level.bw_rule_pi++)
            {
                level.bw_rule_pp = level.players[level.bw_rule_pi];
                if (isdefined(level.bw_rule_pp) && isplayer(level.bw_rule_pp) && !isdefined(level.bw_rule_pp.bw_rules_running))
                {
                    level.bw_rule_pp.bw_rules_running = 1;
                    level.bw_rule_pp thread bw_rules_player_loop();
                }
            }
        }
        // START ROUND fallback when "on_round_start" is not sent in this mode: once round 1+ is really running
        // (zombies are up), so the jump is not undone by the round logic starting round 1 after it
        if (!level.bw_rule_sr_done)
        {
            level.bw_rule_rn = zm_utility::get_round_number();
            if (isdefined(level.bw_rule_rn) && level.bw_rule_rn >= 1)
            {
                level.bw_rule_zc = getaiarray(zm_utility::get_zombie_team());
                if (isdefined(level.bw_rule_zc) && level.bw_rule_zc.size >= 1)
                {
                    level bw_rules_round_start(undefined);
                }
            }
        }
    }
}

// ---------------------------------------------------------------- zombie speed (stock speed stack)
bw_rules_speed_name(v)
{
    if (v == 1)
    {
        return "walk";
    }
    if (v == 2)
    {
        return "run";
    }
    if (v == 3)
    {
        return "sprint";
    }
    return "super_sprint";
}

bw_rules_speed_loop()
{
    for (;;)
    {
        wait 0.5;
        level.bw_rule_spv = getdvarint("bw_rule_zspeed", level.bw_rz);
        if (!isdefined(level.bw_rule_spv) || level.bw_rule_spv < 1 || level.bw_rule_spv > 4)
        {
            level.bw_rule_spv = level.bw_rz;
        }
        level.bw_rule_zl = getaiarray(zm_utility::get_zombie_team());
        if (!isdefined(level.bw_rule_zl))
        {
            continue;
        }
        for (level.bw_rule_zi = level.bw_rz; level.bw_rule_zi < level.bw_rule_zl.size; level.bw_rule_zi++)
        {
            level.bw_rule_z = level.bw_rule_zl[level.bw_rule_zi];
            if (!isdefined(level.bw_rule_z) || !isalive(level.bw_rule_z) || !(level.bw_rule_z.aicategory === "normal"))
            {
                continue;
            }
            if (level.bw_rule_spv >= 1)
            {
                // a rule speed: (re)apply when the zombie has none yet or another one
                if (isdefined(level.bw_rule_z.bw_rule_spd) && level.bw_rule_z.bw_rule_spd == level.bw_rule_spv)
                {
                    continue;
                }
                level.bw_rule_z.bw_rule_spd = level.bw_rule_spv;
                level.bw_rule_z zombie_utils::function_a8ce00e0448cb6f0(bw_rules_speed_name(level.bw_rule_spv), "bw_rule_speed", 200);
            }
            else if (isdefined(level.bw_rule_z.bw_rule_spd))
            {
                // back to NORMAL: take our entry off the stack; untouched zombies are never changed
                level.bw_rule_z.bw_rule_spd = undefined;
                level.bw_rule_z zombie_utils::function_a8ce00e0448cb6f0(undefined, "bw_rule_speed");
            }
        }
    }
}

// ---------------------------------------------------------------- damage to zombies (self = zombie)
// Returns -1 = leave the damage alone (stock), >= 0 = the damage to deal (cursed_reimagined convention).
bw_rules_on_damage(dmg_struct)
{
    self.bw_rule_ds = dmg_struct;
    if (!isdefined(self.bw_rule_ds) || !isdefined(self.bw_rule_ds.idamage))
    {
        return -1;
    }
    if (!isdefined(self.bw_rule_ds.eattacker) || !isplayer(self.bw_rule_ds.eattacker))
    {
        return -1;
    }
    self.bw_rule_mult = 1.0;
    self.bw_rule_dv = getdvarint("bw_rule_difficulty", level.bw_rz);
    // 11-29 RANDOM (5): one of EASY..EXPERT, picked once per match (level field, so a new match picks again)
    if (isdefined(self.bw_rule_dv) && self.bw_rule_dv == 5)
    {
        if (!isdefined(level.bw_rule_rnd_dv))
        {
            level.bw_rule_rnd_dv = randomintrange(1, 5);
            setdvar("bw_rule_difficulty_pick", level.bw_rule_rnd_dv);
        }
        self.bw_rule_dv = level.bw_rule_rnd_dv;
    }
    if (isdefined(self.bw_rule_dv))
    {
        if (self.bw_rule_dv == 1)
        {
            self.bw_rule_mult = 1.5;
        }
        else if (self.bw_rule_dv == 2)
        {
            self.bw_rule_mult = 0.8;
        }
        else if (self.bw_rule_dv == 3)
        {
            self.bw_rule_mult = 0.6;
        }
        else if (self.bw_rule_dv == 4)
        {
            self.bw_rule_mult = 0.4;
        }
    }
    if (getdvarint("bw_rule_headshots", level.bw_rz) >= 1)
    {
        self.bw_rule_mod = self.bw_rule_ds.smeansofdeath;
        if (isdefined(self.bw_rule_mod) && utility::isbulletdamage(self.bw_rule_mod))
        {
            self.bw_rule_loc = self.bw_rule_ds.shitloc;
            if (!isdefined(self.bw_rule_loc) || !(self.bw_rule_loc == "head" || self.bw_rule_loc == "helmet" || self.bw_rule_loc == "neck"))
            {
                return level.bw_rz;
            }
        }
    }
    if (self.bw_rule_mult == 1.0)
    {
        return -1;
    }
    self.bw_rule_out = int(self.bw_rule_ds.idamage * self.bw_rule_mult);
    if (self.bw_rule_out < 1)
    {
        self.bw_rule_out = 1;
    }
    return self.bw_rule_out;
}

// ---------------------------------------------------------------- kills (self = the AI)
bw_rules_on_killed(params)
{
    level.bw_rule_kp = params;
    if (!isdefined(self) || !isdefined(level.bw_rule_kp))
    {
        return;
    }
    level.bw_rule_kpos = self.origin;
    level.bw_rule_katk = level.bw_rule_kp.eattacker;
    if (isdefined(level.bw_rule_katk) && !isplayer(level.bw_rule_katk) && isdefined(level.bw_rule_katk.owner) && isplayer(level.bw_rule_katk.owner))
    {
        level.bw_rule_katk = level.bw_rule_katk.owner;
    }
    if (getdvarint("bw_rule_vampire", level.bw_rz) >= 1 && isdefined(level.bw_rule_katk) && isplayer(level.bw_rule_katk) && isalive(level.bw_rule_katk))
    {
        level.bw_rule_katk bw_rules_heal(25);
    }
    level.bw_rule_dr = getdvarint("bw_rule_drops", level.bw_rz);
    if (isdefined(level.bw_rule_dr) && level.bw_rule_dr >= 1 && isdefined(level.bw_rule_kpos))
    {
        level.bw_rule_ch = 5;
        if (level.bw_rule_dr >= 2)
        {
            level.bw_rule_ch = 15;
        }
        if (randomint(100) < level.bw_rule_ch)
        {
            level bw_rules_pu_check();
            if (level.bw_rule_pu_ok.size >= 1)
            {
                level.bw_rule_pn = level.bw_rule_pu_ok[randomint(level.bw_rule_pu_ok.size)];
                level thread powerups::powerup_drop(level.bw_rule_pn, level.bw_rule_kpos + (0, 0, 40));
            }
        }
    }
}

// Once: keep only the power-up names this map registered (modtools_zm "powerup list" check);
// without the registry, keep the four names custom_perks drops on every map.
bw_rules_pu_check()
{
    if (isdefined(level.bw_rule_pu_ok))
    {
        return;
    }
    level.bw_rule_pu_ok = [];
    level.bw_rule_pu_root = undefined;
    if (utility::issharedfuncdefined(#"powerups", #"hash_a25fdc7ee24539fb"))
    {
        level.bw_rule_pu_root = utility::callsharedfunc(#"powerups", #"hash_a25fdc7ee24539fb");
    }
    if (isdefined(level.bw_rule_pu_root) && isdefined(level.bw_rule_pu_root.powerups))
    {
        for (level.bw_rule_pj = level.bw_rz; level.bw_rule_pj < level.bw_rule_pu.size; level.bw_rule_pj++)
        {
            if (isdefined(level.bw_rule_pu_root.powerups[level.bw_rule_pu[level.bw_rule_pj]]))
            {
                level.bw_rule_pu_ok[level.bw_rule_pu_ok.size] = level.bw_rule_pu[level.bw_rule_pj];
            }
        }
    }
    if (level.bw_rule_pu_ok.size < 1)
    {
        level.bw_rule_pu_ok[level.bw_rule_pu_ok.size] = "full_ammo";
        level.bw_rule_pu_ok[level.bw_rule_pu_ok.size] = "insta_kill";
        level.bw_rule_pu_ok[level.bw_rule_pu_ok.size] = "bonus_points_team";
        level.bw_rule_pu_ok[level.bw_rule_pu_ok.size] = "full_armor";
    }
    setdvar("bw_rules_pu", "" + level.bw_rule_pu_ok.size);
}

// self = player
bw_rules_heal(amount)
{
    self.bw_rule_heal_amt = amount;
    if (!isdefined(self.bw_rule_hp) || !isdefined(self.health))
    {
        return;
    }
    self.bw_rule_hp = self.bw_rule_hp + self.bw_rule_heal_amt;
    self.bw_rule_cap = 100;
    if (isdefined(self.maxhealth) && self.maxhealth >= 1)
    {
        self.bw_rule_cap = self.maxhealth;
    }
    if (getdvarint("bw_rule_hardcore", level.bw_rz) >= 1 && self.bw_rule_cap > 100)
    {
        self.bw_rule_cap = 100;
    }
    if (self.bw_rule_hp > self.bw_rule_cap)
    {
        self.bw_rule_hp = self.bw_rule_cap;
    }
    if (self.health < self.bw_rule_hp)
    {
        self.health = self.bw_rule_hp;
    }
}

// ---------------------------------------------------------------- players: hardcore + vampire health
bw_rules_player_spawned(params)
{
    if (!isplayer(self) || isdefined(self.bw_rules_running))
    {
        return;
    }
    self.bw_rules_running = 1;
    self thread bw_rules_player_loop();
}

bw_rules_player_loop()
{
    self endon(#"disconnect");
    self.bw_rule_tick = level.bw_rz;
    self.bw_rule_hp = undefined;
    for (;;)
    {
        wait 0.1;
        self.bw_rule_tick = self.bw_rule_tick + 1;
        if (self.bw_rule_tick >= 10)
        {
            self.bw_rule_tick = level.bw_rz;
        }
        self.bw_rule_hc = getdvarint("bw_rule_hardcore", level.bw_rz) >= 1;
        self.bw_rule_vp = getdvarint("bw_rule_vampire", level.bw_rz) >= 1;
        if ((!self.bw_rule_hc && !self.bw_rule_vp) || getdvarint("bw_godmode", level.bw_rz) >= 1)
        {
            self.bw_rule_hp = undefined;
            continue;
        }
        if (!isalive(self) || !isdefined(self.health) || istrue(self.inlaststand))
        {
            self.bw_rule_hp = undefined;
            continue;
        }
        if (!isdefined(self.bw_rule_hp))
        {
            self.bw_rule_hp = self.health;
        }
        if (self.bw_rule_hc && self.bw_rule_hp > 100)
        {
            self.bw_rule_hp = 100;
        }
        // vampire: -2 health a second (every 10th 0.1 s tick), never below 15
        if (self.bw_rule_vp && self.bw_rule_tick < 1 && self.bw_rule_hp > 15)
        {
            self.bw_rule_hp = self.bw_rule_hp - 2;
            if (self.bw_rule_hp < 15)
            {
                self.bw_rule_hp = 15;
            }
        }
        // no health back by itself: health above the allowed value is taken away, damage lowers the allowed value
        if (self.health > self.bw_rule_hp)
        {
            self.health = self.bw_rule_hp;
        }
        else
        {
            self.bw_rule_hp = self.health;
        }
    }
}

// ---------------------------------------------------------------- start round (once, at the first round)
bw_rules_round_start(params)
{
    if (level.bw_rule_sr_done)
    {
        return;
    }
    level.bw_rule_sr_done = 1;
    level.bw_rule_srn = getdvarint("bw_rule_start_round", level.bw_rz);
    setdvar("bw_rules_dbg", "first round, start_round=" + level.bw_rule_srn);
    if (isdefined(level.bw_rule_srn) && level.bw_rule_srn > 1)
    {
        level thread bw_rules_jump_round();
    }
}

bw_rules_jump_round()
{
    wait 3;
    if (level.bw_rule_srn > 255)
    {
        level.bw_rule_srn = 255;
    }
    zm_utility::util_kill_all_zombies();
    level notify(#"restart_round");
    zm_round_logic::function_68bdb49c82c0f892(level.bw_rule_srn);
    level.bw_rule_pts = level.bw_rule_srn * 1000;
    if (level.bw_rule_pts > 100000)
    {
        level.bw_rule_pts = 100000;
    }
    for (level.bw_rule_ji = level.bw_rz; level.bw_rule_ji < level.players.size; level.bw_rule_ji++)
    {
        level.bw_rule_jp = level.players[level.bw_rule_ji];
        if (isdefined(level.bw_rule_jp) && isplayer(level.bw_rule_jp))
        {
            level.bw_rule_jp namespace_c40c7bec6c50de09::function_95df551cd7179ba3(level.bw_rule_pts);
        }
    }
    setdvar("bw_rules_dbg", "jumped to round " + level.bw_rule_srn);
}
