#using scripts\common\utility;
#using scripts\common\callbacks;
#using scripts\common\values;
#using scripts\common\powerups;
#using script_4c770a9a4ad7659c;
#using script_77dca3b46e01eb1e;
#using script_3f8889c16399185c;
#using script_2301d27669c5a079;
#using scripts\common\ai\aitypes\shared\zombie\zombie_utils;
#using scripts\common\status_effects\effect_slow;
#using scripts\common\status_effects\effect_stun;
#using scripts\common\status_effects\effect_burn;
#using scripts\mp\zm\zm_utility;

// Blackwing Station: Outbreak - HERO ASSAULT for BO7 Kronos (BO3 MODES row 63), main pc helper 11-29. Our own code,
// rebuilt from the BO3 scripts\zm\outbreak_hero_assault.gsc (Star Wars Battlefront II 2005 Hero Assault credited for
// the idea). Dvar bw_hero_assault 1 = on (0 / unset = off; read every 0.25 s, so it can be turned on in a match).
// Refused on the Harvest Feast layout (bw_harvest_feast_play / bw_harvest_feast 1): no Star Wars there.
// Every player is their hero, with a KIT of three powers by the hero's kind:
//   Aim + Use (a short press) = power 1 | knife = power 2 | ULTIMATE: charged by kills (bw_ha_ult_kill a kill, 100 =
//   full), fired by holding Aim + Use 0.8 s once full.
//   1 JEDI     FORCE PUSH (stun cone)       | SABER STRIKE (arc)        | FORCE REPULSE (360 blast + stun + heal)
//   2 SITH     FORCE LIGHTNING (chain)      | SABER STRIKE (arc + burn) | FORCE STORM (chain all near + life drain)
//   3 TROOPER  BARRAGE (3 blasts)           | AMMO PACK (squad near)    | ORBITAL STRIKE (6 blasts)
//   4 DROID    ION PULSE (stun area)        | SELF REPAIR (heal)        | OVERCHARGE (freeze all near + speed)
//   5 GUNNER   THERMAL DETONATOR (blast+burn)| RALLY (heal squad near)  | SUPPLY DROP (squad healed + Max Ammo)
//   6 CALL OF DUTY  FRAG OUT (blast)        | COMBAT STIM (heal+speed)  | AIRSTRIKE (5 blasts down the aim line)
// Kit: dvar bw_ha_kit 1..6 (lua\blackwing_heroassault_post.lua works it out from the picked hero, bw_hero); without it
// bw_hero_grp gives one (1 JEDI, 2 GUNNER, 3 TROOPER, 4 JEDI, none = CALL OF DUTY). Computer teammates (Forge friendlies
// with a .bwc_slot from zm_blackwing_computers.gsc) cast by themselves with the crowd near them: their kit is
// .bwc_kit (an Operators grid pick) or dvar bw_ha_ckit_<slot> (the Lua, from the HUD cards), else TROOPER.
// VILLAINS: from round bw_ha_villain_from (2) one villain a round (every 5th round two, HEROES VS VILLAINS): a round
// zombie made tough (health bw_ha_villain_hp 4000 x players x rounds), sprinting, after the nearest player, with a glow
// over it and its name on screen + in the bw_bots_msg ring. Its fall pays everyone bw_ha_villain_pts (1000), drops a
// Max Ammo there, fills the killer's ultimate and half-fills everyone else's.
// Effects used are the ones our other BO7 files use: dodamage, effect_stun, effect_slow (freeze = 0.0001), effect_burn,
// chains of hits, blasts, health, speed (the perks file's bw_p_wind_boost_until field, else setmovespeedscale). No
// knock-back or pull (none is proven in BO7).
// Written: bw_ha_gsc "loaded", bw_ha_hud (host: "KIT|ult|p1 s|p2 s|P1|P2|ULT|villains"), bw_ha_dbg (counters).
// Kronos rules: no literal 0 (level.bw_ha_z = int("0")), no true / false, arrays by append, every value on level /
// entity fields (locals and parameters do not survive a call or a wait), no calls into our other files, no
// physicstrace / vectortoangles / getdvarstring.

#namespace bw_hero_assault;

autoexec bw_ha_init()
{
    bw_ha_fx_load();
    level thread bw_ha_main();
}

bw_ha_fx_load()
{
    if (!isdefined(level.bw_ha_fx_boom))
    {
        level.bw_ha_fx_boom = loadfxasset("vfx_jup_ob_gameplay_zm_weapons_perk_pdh_explo_med");
    }
    if (!isdefined(level.bw_ha_fx_shock))
    {
        level.bw_ha_fx_shock = loadfxasset("vfx_jup_ob_gameplay_zm_tesla_shock_zmb");
    }
    if (!isdefined(level.bw_ha_fx_frost))
    {
        level.bw_ha_fx_frost = loadfxasset("vfx_t10_gameplay_zm_weapons_frost_blast_explo");
    }
    if (!isdefined(level.bw_ha_fx_fire))
    {
        level.bw_ha_fx_fire = loadfxasset("vfx_t10_core_strk_napalm_fire_ground_med_1");
    }
    if (!isdefined(level.bw_ha_fx_glow))
    {
        level.bw_ha_fx_glow = loadfxasset("vfx_t10_gameplay_zm_powerup_glow_green");
    }
    if (!isdefined(level.bw_ha_fx_mark))
    {
        level.bw_ha_fx_mark = loadfxasset("vfx_sat_gameplay_zm_powerup_glow_yellow_hidewbone");
    }
    if (!isdefined(level.bw_ha_fx_void))
    {
        level.bw_ha_fx_void = loadfxasset("vfx_jup_ob_gameplay_zm_rampage_inducer_despawn");
    }
}

bw_ha_main()
{
    while (!isdefined(level.gamemodebundle))
    {
        waitframe();
    }
    wait 1.5;
    if (!utility::iszm())
    {
        return;
    }
    // level vars set before level.gamemodebundle can be wiped at match start: everything is set here
    level.bw_ha_z = int("0");
    bw_ha_tables();
    bw_ha_fx_load();
    level.bw_ha_on = level.bw_ha_z;
    level.bw_ha_refused = level.bw_ha_z;
    level.bw_ha_round = level.bw_ha_z;
    level.bw_ha_powers = level.bw_ha_z;
    level.bw_ha_ults = level.bw_ha_z;
    level.bw_ha_villains = level.bw_ha_z;
    level.bw_ha_vkilled = level.bw_ha_z;
    level.bw_ha_vnext = level.bw_ha_z;
    level.bw_ha_vq = level.bw_ha_z;
    level.bw_ha_vat = level.bw_ha_z;
    level.bw_ha_vgive = level.bw_ha_z;
    level.bw_ha_vl = [];
    level.bw_ha_vn = [];
    level.bw_ha_vp = [];
    level.bw_ha_vk = [];
    level.bw_ha_vkf = [];
    level.bw_ha_vm = [];
    level.bw_ha_vmf = [];
    level.bw_ha_tick = level.bw_ha_z;
    level.bw_ha_hud_last = "-";
    level.bw_ha_dbg_last = "-";
    level callback::add(#"on_ai_killed", &bw_ha_on_killed);
    level callback::add(#"player_spawned", &bw_ha_player_spawned);
    setdvar("bw_ha_gsc", "loaded");
    setdvar("bw_ha_hud", "");
    level thread bw_ha_loop();
}

// kit table: index 0 is a placeholder (appended, no literal index), kits 1..6
bw_ha_tables()
{
    level.bw_ha_kn = [];
    level.bw_ha_p1 = [];
    level.bw_ha_p2 = [];
    level.bw_ha_un = [];
    level.bw_ha_c1 = [];
    level.bw_ha_c2 = [];
    bw_ha_kit_add("NONE", "-", "-", "-", 1000, 1000);
    bw_ha_kit_add("JEDI", "FORCE PUSH", "SABER STRIKE", "FORCE REPULSE", 12000, 1000);
    bw_ha_kit_add("SITH", "FORCE LIGHTNING", "SABER STRIKE", "FORCE STORM", 12000, 1000);
    bw_ha_kit_add("TROOPER", "BARRAGE", "AMMO PACK", "ORBITAL STRIKE", 18000, 30000);
    bw_ha_kit_add("DROID", "ION PULSE", "SELF REPAIR", "OVERCHARGE", 14000, 20000);
    bw_ha_kit_add("GUNNER", "THERMAL DETONATOR", "RALLY", "SUPPLY DROP", 16000, 25000);
    bw_ha_kit_add("CALL OF DUTY", "FRAG OUT", "COMBAT STIM", "AIRSTRIKE", 14000, 20000);
    // villains in turn (the BO3 boss waves order + more Battlefront villains)
    level.bw_ha_names = [];
    level.bw_ha_names[level.bw_ha_names.size] = "Boba Fett";
    level.bw_ha_names[level.bw_ha_names.size] = "General Grievous";
    level.bw_ha_names[level.bw_ha_names.size] = "Darth Maul";
    level.bw_ha_names[level.bw_ha_names.size] = "Kylo Ren";
    level.bw_ha_names[level.bw_ha_names.size] = "Darth Vader";
    level.bw_ha_names[level.bw_ha_names.size] = "Emperor Palpatine";
    level.bw_ha_names[level.bw_ha_names.size] = "Count Dooku";
    level.bw_ha_names[level.bw_ha_names.size] = "Asajj Ventress";
    level.bw_ha_names[level.bw_ha_names.size] = "Bossk";
    level.bw_ha_names[level.bw_ha_names.size] = "Captain Phasma";
}

bw_ha_kit_add(name, p1, p2, ult, cd1, cd2)
{
    level.bw_ha_kn[level.bw_ha_kn.size] = name;
    level.bw_ha_p1[level.bw_ha_p1.size] = p1;
    level.bw_ha_p2[level.bw_ha_p2.size] = p2;
    level.bw_ha_un[level.bw_ha_un.size] = ult;
    level.bw_ha_c1[level.bw_ha_c1.size] = cd1;
    level.bw_ha_c2[level.bw_ha_c2.size] = cd2;
}

bw_ha_loop()
{
    for (;;)
    {
        wait 0.25;
        level.bw_ha_tick = level.bw_ha_tick + 1;
        level.bw_ha_want = level.bw_ha_z;
        if (getdvarint("bw_hero_assault", level.bw_ha_z) >= 1 && getdvarint("bw_enabled", 1) >= 1)
        {
            level.bw_ha_want = 1;
        }
        if (level.bw_ha_want >= 1 && (getdvarint(@"bw_harvest_feast_play", level.bw_ha_z) == 1 || getdvarint(@"bw_harvest_feast", level.bw_ha_z) == 1))
        {
            level.bw_ha_want = level.bw_ha_z;
            if (level.bw_ha_refused < 1)
            {
                level.bw_ha_refused = 1;
                bw_ha_say("Hero Assault is off on the Harvest Feast map (no Star Wars there).");
            }
        }
        if (level.bw_ha_want != level.bw_ha_on)
        {
            level.bw_ha_on = level.bw_ha_want;
            if (level.bw_ha_on >= 1)
            {
                level.bw_ha_round = level.bw_ha_z;
                bw_ha_all_bold("^3HERO ASSAULT^7: you are your hero. Aim + Use and the knife are your powers; hold Aim + Use when the bar is full.");
                bw_ha_say("Hero Assault on: villains from round " + getdvarint("bw_ha_villain_from", 2) + ".");
            }
            else
            {
                bw_ha_say("Hero Assault off.");
                setdvar("bw_ha_hud", "");
                level.bw_ha_hud_last = "";
            }
        }
        if (level.bw_ha_on < 1)
        {
            continue;
        }
        if ((level.bw_ha_tick % 4) < 1)
        {
            bw_ha_start_players();
            bw_ha_round_check();
            bw_ha_bots();
            bw_ha_debug();
        }
        bw_ha_villain_tick();
        bw_ha_hud();
    }
}

// ---------------------------------------------------------------- messages
// the menu Lua drains this ring into poi_reg.log + the menu status (same dvars and form as zm_blackwing_computers.gsc)
bw_ha_say(message)
{
    level.bw_ha_msg = "Hero Assault: " + message;
    if (!isdefined(level.bw_bots_message_seq))
    {
        level.bw_bots_message_seq = int("0");
    }
    level.bw_bots_message_seq = level.bw_bots_message_seq + 1;
    setdvar("bw_bots_msg_" + (level.bw_bots_message_seq % 32), "" + level.bw_bots_message_seq + "|" + level.bw_ha_msg);
    setdvar("bw_bots_msg_seq", "" + level.bw_bots_message_seq);
    setdvar("bw_bots_msg", "" + level.bw_bots_message_seq + "|" + level.bw_ha_msg);
}

bw_ha_all_bold(txt)
{
    level.bw_ha_bt = txt;
    if (!isdefined(level.players))
    {
        return;
    }
    for (level.bw_ha_bi2 = level.bw_ha_z; level.bw_ha_bi2 < level.players.size; level.bw_ha_bi2++)
    {
        if (isdefined(level.players[level.bw_ha_bi2]) && isplayer(level.players[level.bw_ha_bi2]))
        {
            level.players[level.bw_ha_bi2] iprintlnbold(level.bw_ha_bt);
        }
    }
}

bw_ha_all_line(txt)
{
    level.bw_ha_lt = txt;
    if (!isdefined(level.players))
    {
        return;
    }
    for (level.bw_ha_li = level.bw_ha_z; level.bw_ha_li < level.players.size; level.bw_ha_li++)
    {
        if (isdefined(level.players[level.bw_ha_li]) && isplayer(level.players[level.bw_ha_li]))
        {
            level.players[level.bw_ha_li] iprintln(level.bw_ha_lt);
        }
    }
}

// self = caster: the name shown
bw_ha_who()
{
    if (isplayer(self))
    {
        if (isdefined(self.name) && isstring(self.name) && self.name != "")
        {
            return self.name;
        }
        return "A hero";
    }
    if (isdefined(self.bwc_slot))
    {
        if (isdefined(self.bwc_name) && self.bwc_name != "")
        {
            return "Computer " + self.bwc_slot + " (" + self.bwc_name + ")";
        }
        return "Computer " + self.bwc_slot;
    }
    return "A hero";
}

// ---------------------------------------------------------------- players
bw_ha_player_spawned(params)
{
    if (!isdefined(level.bw_ha_z) || !isplayer(self) || isbot(self) || isdefined(self.bw_is_bot) || isdefined(self.bw_ha_started))
    {
        return;
    }
    self.bw_ha_started = 1;
    self thread bw_ha_player_start();
}

bw_ha_start_players()
{
    if (!isdefined(level.players))
    {
        return;
    }
    for (level.bw_ha_si = level.bw_ha_z; level.bw_ha_si < level.players.size; level.bw_ha_si++)
    {
        level.bw_ha_sp = level.players[level.bw_ha_si];
        if (isdefined(level.bw_ha_sp) && isplayer(level.bw_ha_sp) && !isbot(level.bw_ha_sp) && !isdefined(level.bw_ha_sp.bw_is_bot)
            && !isdefined(level.bw_ha_sp.bw_ha_started))
        {
            level.bw_ha_sp.bw_ha_started = 1;
            level.bw_ha_sp thread bw_ha_player_start();
        }
    }
}

// self = player: button EVENTS (button polling returns 0 in BO7, phantom_menu), one waiting thread per event
bw_ha_player_start()
{
    self endon(#"disconnect");
    self.bw_ha_ads = level.bw_ha_z;
    self.bw_ha_ult = level.bw_ha_z;
    self.bw_ha_r1 = level.bw_ha_z;
    self.bw_ha_r2 = level.bw_ha_z;
    self.bw_ha_nr = level.bw_ha_z;
    self notifyonplayercommand("bw_ha_ads_dn", "+speed_throw");
    self notifyonplayercommand("bw_ha_ads_dn", "+toggleads_throw");
    self notifyonplayercommand("bw_ha_ads_up", "-speed_throw");
    self notifyonplayercommand("bw_ha_ads_up", "-toggleads_throw");
    self notifyonplayercommand("bw_ha_use_dn", "+activate");
    self notifyonplayercommand("bw_ha_use_dn", "+usereload");
    self notifyonplayercommand("bw_ha_use_up", "-activate");
    self notifyonplayercommand("bw_ha_use_up", "-usereload");
    self notifyonplayercommand("bw_ha_mel", "+melee");
    self notifyonplayercommand("bw_ha_mel", "+melee_zoom");
    self notifyonplayercommand("bw_ha_mel", "+melee_breath");
    self thread bw_ha_wait_ads_dn();
    self thread bw_ha_wait_ads_up();
    self thread bw_ha_wait_use_dn();
    self thread bw_ha_wait_use_up();
    self thread bw_ha_wait_mel();
}

bw_ha_wait_ads_dn()
{
    self endon(#"disconnect");
    for (;;)
    {
        self waittill("bw_ha_ads_dn");
        self.bw_ha_ads = 1;
    }
}

bw_ha_wait_ads_up()
{
    self endon(#"disconnect");
    for (;;)
    {
        self waittill("bw_ha_ads_up");
        self.bw_ha_ads = level.bw_ha_z;
    }
}

// Aim + Use: a short press (let go inside 0.8 s) = power 1; held 0.8 s = the ultimate when full, else power 1
bw_ha_wait_use_dn()
{
    self endon(#"disconnect");
    for (;;)
    {
        self waittill("bw_ha_use_dn");
        if (level.bw_ha_on >= 1 && self.bw_ha_ads >= 1)
        {
            self.bw_ha_hold = gettime();
            self.bw_ha_hold_done = undefined;
            self thread bw_ha_hold_run();
        }
    }
}

bw_ha_wait_use_up()
{
    self endon(#"disconnect");
    for (;;)
    {
        self waittill("bw_ha_use_up");
        if (isdefined(self.bw_ha_hold) && !isdefined(self.bw_ha_hold_done) && gettime() - self.bw_ha_hold < 800)
        {
            self.bw_ha_hold_done = 1;
            self bw_ha_power(1);
        }
    }
}

bw_ha_hold_run()
{
    self endon(#"disconnect");
    self notify("bw_ha_hold");
    self endon("bw_ha_hold");
    wait 0.8;
    if (isdefined(self.bw_ha_hold_done))
    {
        return;
    }
    self.bw_ha_hold_done = 1;
    if (self.bw_ha_ult >= 100)
    {
        self bw_ha_ultimate();
        return;
    }
    self bw_ha_power(1);
}

bw_ha_wait_mel()
{
    self endon(#"disconnect");
    for (;;)
    {
        self waittill("bw_ha_mel");
        if (level.bw_ha_on >= 1)
        {
            self bw_ha_power(2);
        }
    }
}

// self = caster (player or computer): kit 1..6
bw_ha_kit_of()
{
    if (isplayer(self))
    {
        self.bw_ha_kk = getdvarint("bw_ha_kit", level.bw_ha_z);
        if (self.bw_ha_kk >= 1 && self.bw_ha_kk <= 6)
        {
            return self.bw_ha_kk;
        }
        self.bw_ha_kg = getdvarint("bw_hero_grp", level.bw_ha_z);
        if (self.bw_ha_kg == 1 || self.bw_ha_kg == 4)
        {
            return 1;
        }
        if (self.bw_ha_kg == 2)
        {
            return 5;
        }
        if (self.bw_ha_kg == 3)
        {
            return 3;
        }
        return 6;
    }
    if (isdefined(self.bwc_kit) && self.bwc_kit >= 1 && self.bwc_kit <= 6)
    {
        return self.bwc_kit;
    }
    if (isdefined(self.bwc_slot))
    {
        self.bw_ha_kk = getdvarint("bw_ha_ckit_" + self.bwc_slot, level.bw_ha_z);
        if (self.bw_ha_kk >= 1 && self.bw_ha_kk <= 6)
        {
            return self.bw_ha_kk;
        }
    }
    return 3;
}

bw_ha_up(p)
{
    if (!isdefined(p) || !isalive(p) || istrue(p.inlaststand))
    {
        return level.bw_ha_z;
    }
    return 1;
}

// ---------------------------------------------------------------- powers
// self = caster; n = 1 (Aim + Use) or 2 (knife)
bw_ha_power(n)
{
    self.bw_ha_pn = n;
    if (level.bw_ha_on < 1 || !(bw_ha_up(self)))
    {
        return;
    }
    if (!isdefined(self.bw_ha_r1))
    {
        self.bw_ha_r1 = level.bw_ha_z;
        self.bw_ha_r2 = level.bw_ha_z;
        self.bw_ha_nr = level.bw_ha_z;
    }
    if (!isdefined(self.bw_ha_ult))
    {
        self.bw_ha_ult = level.bw_ha_z;
    }
    self.bw_ha_kit = self bw_ha_kit_of();
    self.bw_ha_now = gettime();
    if (self.bw_ha_pn == 1)
    {
        if (self.bw_ha_now < self.bw_ha_r1)
        {
            self bw_ha_not_ready(level.bw_ha_p1[self.bw_ha_kit], self.bw_ha_r1);
            return;
        }
        self.bw_ha_r1 = self.bw_ha_now + level.bw_ha_c1[self.bw_ha_kit];
        self.bw_ha_pname = level.bw_ha_p1[self.bw_ha_kit];
    }
    else
    {
        if (self.bw_ha_now < self.bw_ha_r2)
        {
            if (level.bw_ha_c2[self.bw_ha_kit] >= 3000)
            {
                self bw_ha_not_ready(level.bw_ha_p2[self.bw_ha_kit], self.bw_ha_r2);
            }
            return;
        }
        self.bw_ha_r2 = self.bw_ha_now + level.bw_ha_c2[self.bw_ha_kit];
        self.bw_ha_pname = level.bw_ha_p2[self.bw_ha_kit];
    }
    self.bw_ha_hits = level.bw_ha_z;
    self.bw_ha_scale = bw_ha_round_scale();
    if (self.bw_ha_kit == 1)
    {
        if (self.bw_ha_pn == 1)
        {
            self bw_ha_push();
        }
        else
        {
            self bw_ha_saber(level.bw_ha_z);
        }
    }
    else if (self.bw_ha_kit == 2)
    {
        if (self.bw_ha_pn == 1)
        {
            self bw_ha_lightning();
        }
        else
        {
            self bw_ha_saber(1);
        }
    }
    else if (self.bw_ha_kit == 3)
    {
        if (self.bw_ha_pn == 1)
        {
            self thread bw_ha_barrage();
        }
        else
        {
            self bw_ha_ammo_pack();
        }
    }
    else if (self.bw_ha_kit == 4)
    {
        if (self.bw_ha_pn == 1)
        {
            self bw_ha_ion();
        }
        else
        {
            self bw_ha_heal(self, 50);
            bw_ha_fx(level.bw_ha_fx_glow, self.origin + (0, 0, 30));
            self.bw_ha_hits = 1;
        }
    }
    else if (self.bw_ha_kit == 5)
    {
        if (self.bw_ha_pn == 1)
        {
            self bw_ha_thermal();
        }
        else
        {
            self bw_ha_heal_near(450);
        }
    }
    else
    {
        if (self.bw_ha_pn == 1)
        {
            self bw_ha_frag();
        }
        else
        {
            self bw_ha_heal(self, 100);
            self bw_ha_speed(5000);
            bw_ha_fx(level.bw_ha_fx_glow, self.origin + (0, 0, 30));
            self.bw_ha_hits = 1;
        }
    }
    level.bw_ha_powers = level.bw_ha_powers + 1;
    if (isplayer(self))
    {
        self iprintln("^3" + self.bw_ha_pname + "^7 (" + self.bw_ha_hits + ")");
    }
}

// self = caster: the ultimate (the meter is already full)
bw_ha_ultimate()
{
    if (level.bw_ha_on < 1 || !(bw_ha_up(self)))
    {
        return;
    }
    self.bw_ha_ult = level.bw_ha_z;
    level.bw_ha_ults = level.bw_ha_ults + 1;
    self.bw_ha_kit = self bw_ha_kit_of();
    self.bw_ha_hits = level.bw_ha_z;
    self.bw_ha_scale = bw_ha_round_scale();
    self.bw_ha_uname = level.bw_ha_un[self.bw_ha_kit];
    if (self.bw_ha_kit == 1)
    {
        self bw_ha_repulse();
    }
    else if (self.bw_ha_kit == 2)
    {
        self bw_ha_storm();
    }
    else if (self.bw_ha_kit == 3)
    {
        self thread bw_ha_orbital();
    }
    else if (self.bw_ha_kit == 4)
    {
        self bw_ha_overcharge();
    }
    else if (self.bw_ha_kit == 5)
    {
        self bw_ha_supply();
    }
    else
    {
        self thread bw_ha_airstrike();
    }
    self.bw_ha_wname = self bw_ha_who();
    bw_ha_all_line("^3" + self.bw_ha_wname + "^7: " + self.bw_ha_uname + "!");
    bw_ha_say(self.bw_ha_wname + " used " + self.bw_ha_uname + ".");
}

// self = player: "recharging" at most every 2 s
bw_ha_not_ready(name, ready_at)
{
    self.bw_ha_nrn = name;
    self.bw_ha_nra = ready_at;
    if (!isplayer(self) || gettime() < self.bw_ha_nr)
    {
        return;
    }
    self.bw_ha_nr = gettime() + 2000;
    self iprintln("^3" + self.bw_ha_nrn + "^7 recharging: " + int((self.bw_ha_nra - gettime() + 999) / 1000) + " s");
}

// zombies get tougher each round: our flat damage grows with them (x1.1 a round, x6 at most)
bw_ha_round_scale()
{
    level.bw_ha_rn2 = zm_utility::get_round_number();
    if (!isdefined(level.bw_ha_rn2) || level.bw_ha_rn2 < 1)
    {
        level.bw_ha_rn2 = 1;
    }
    level.bw_ha_rs = 1.0 + 0.1 * (level.bw_ha_rn2 - 1);
    if (level.bw_ha_rs > 6.0)
    {
        level.bw_ha_rs = 6.0;
    }
    return level.bw_ha_rs;
}

// ---------------------------------------------------------------- shared helpers (no waits inside)
bw_ha_fx(fx, pos)
{
    if (isdefined(fx) && isdefined(pos))
    {
        playfx(fx, pos);
    }
}

// self = caster: e is a live enemy AI (not a player, not a computer, not on the caster's team)
bw_ha_is_enemy(e)
{
    if (!isdefined(e) || !isalive(e) || isplayer(e) || !isdefined(e.health) || !isdefined(e.origin))
    {
        return level.bw_ha_z;
    }
    if (isdefined(e.bwc_slot))
    {
        return level.bw_ha_z;
    }
    if (isdefined(e.team) && isdefined(self.team) && e.team == self.team)
    {
        return level.bw_ha_z;
    }
    return 1;
}

// bosses / elites / HVTs / our villains take the small share
bw_ha_big(e)
{
    if (!isdefined(e))
    {
        return level.bw_ha_z;
    }
    if (isdefined(e.bw_ha_villain) || e.aicategory === "boss" || e.aicategory === "elite" || e.aicategory === "hvt")
    {
        return 1;
    }
    return level.bw_ha_z;
}

// self = caster: self.bw_ha_el = live enemies within radius of origin
bw_ha_enemies(origin, radius)
{
    self.bw_ha_eo = origin;
    self.bw_ha_er = radius;
    self.bw_ha_el = [];
    self.bw_ha_ea = getaiarrayinradius(self.bw_ha_eo, self.bw_ha_er);
    if (!isdefined(self.bw_ha_ea))
    {
        return;
    }
    for (self.bw_ha_ei = level.bw_ha_z; self.bw_ha_ei < self.bw_ha_ea.size; self.bw_ha_ei++)
    {
        self.bw_ha_ee = self.bw_ha_ea[self.bw_ha_ei];
        if (self bw_ha_is_enemy(self.bw_ha_ee))
        {
            self.bw_ha_el[self.bw_ha_el.size] = self.bw_ha_ee;
        }
    }
}

// self = caster: dmg to e (x self.bw_ha_scale; bosses / villains x bigmult); counts a hit, 1 when it killed
bw_ha_hit(e, dmg, mod, bigmult)
{
    self.bw_ha_he = e;
    self.bw_ha_hd = dmg * self.bw_ha_scale;
    self.bw_ha_hm = mod;
    self.bw_ha_hb = bigmult;
    if (!isdefined(self.bw_ha_he) || !isalive(self.bw_ha_he))
    {
        return level.bw_ha_z;
    }
    if (bw_ha_big(self.bw_ha_he))
    {
        self.bw_ha_hd = self.bw_ha_hd * self.bw_ha_hb;
    }
    self.bw_ha_hn = int(self.bw_ha_hd);
    if (self.bw_ha_hn < 1)
    {
        self.bw_ha_hn = 1;
    }
    self.bw_ha_hits = self.bw_ha_hits + 1;
    self.bw_ha_he dodamage(self.bw_ha_hn, self.bw_ha_he.origin, self, self, self.bw_ha_hm, "<explicitweaponnone>", "none", undefined, 65536);
    if (!isdefined(self.bw_ha_he) || !isalive(self.bw_ha_he))
    {
        return 1;
    }
    return level.bw_ha_z;
}

// self = caster: stun e for secs (bosses half), electrical look
bw_ha_stun(e, secs)
{
    self.bw_ha_se = e;
    self.bw_ha_ss = secs;
    if (!isdefined(self.bw_ha_se) || !isalive(self.bw_ha_se))
    {
        return;
    }
    if (bw_ha_big(self.bw_ha_se))
    {
        self.bw_ha_ss = self.bw_ha_ss * 0.5;
    }
    self.bw_ha_se thread effect_stun::stun("bw_ha_stun", self.bw_ha_ss, self, "shocked_on", undefined, "electrical");
}

// self = caster: freeze e (slow 0.0001; bosses only half speed)
bw_ha_freeze(e, secs)
{
    self.bw_ha_fe = e;
    self.bw_ha_fs = secs;
    if (!isdefined(self.bw_ha_fe) || !isalive(self.bw_ha_fe))
    {
        return;
    }
    if (bw_ha_big(self.bw_ha_fe))
    {
        self.bw_ha_fe thread effect_slow::slow("bw_ha_freeze", 0.5, 2, self, undefined, undefined, "cold");
        return;
    }
    self.bw_ha_fe thread effect_slow::slow("bw_ha_freeze", 0.0001, self.bw_ha_fs, self, undefined, undefined, "cold");
}

// self = caster: burn e for secs, a share of its health in all (bosses a small one)
bw_ha_burn(e, secs)
{
    self.bw_ha_ue = e;
    self.bw_ha_us = secs;
    if (!isdefined(self.bw_ha_ue) || !isalive(self.bw_ha_ue))
    {
        return;
    }
    self.bw_ha_utop = self.bw_ha_ue.maxhealth;
    if (!isdefined(self.bw_ha_utop) || self.bw_ha_utop < 1)
    {
        self.bw_ha_utop = self.bw_ha_ue.health;
    }
    self.bw_ha_ush = 30;
    if (bw_ha_big(self.bw_ha_ue))
    {
        self.bw_ha_ush = 3;
    }
    self.bw_ha_utk = int(self.bw_ha_utop * self.bw_ha_ush / 100.0 / self.bw_ha_us);
    if (self.bw_ha_utk < 1)
    {
        self.bw_ha_utk = 1;
    }
    bw_ha_fx(level.bw_ha_fx_fire, self.bw_ha_ue.origin);
    self.bw_ha_ue thread effect_burn::burn(self.bw_ha_us, self.bw_ha_utk, 1, self, "bw_ha_burn", undefined, undefined, "fire");
}

// self = caster: a blast at spot (radius, dmg; survivors burn when burn >= 1)
bw_ha_blast(spot, radius, dmg, burn)
{
    self.bw_ha_bo = spot;
    self.bw_ha_brad = radius;
    self.bw_ha_bdm = dmg;
    self.bw_ha_bbn = burn;
    bw_ha_fx(level.bw_ha_fx_boom, self.bw_ha_bo);
    self bw_ha_enemies(self.bw_ha_bo, self.bw_ha_brad);
    self.bw_ha_bl = self.bw_ha_el;
    for (self.bw_ha_bi = level.bw_ha_z; self.bw_ha_bi < self.bw_ha_bl.size; self.bw_ha_bi++)
    {
        self.bw_ha_bz = self.bw_ha_bl[self.bw_ha_bi];
        if (!(self bw_ha_hit(self.bw_ha_bz, self.bw_ha_bdm, "MOD_EXPLOSIVE", 0.3)) && self.bw_ha_bbn >= 1)
        {
            self bw_ha_burn(self.bw_ha_bz, 4);
        }
    }
}

// self = caster: where it aims, up to range. A player: the enemy nearest the crosshair (in sight), else a navmesh
// spot ahead. A computer: the nearest enemy, else a spot ahead. self.bw_ha_tgt = that enemy (or undefined).
bw_ha_aim(range)
{
    self.bw_ha_ar = range;
    self.bw_ha_tgt = undefined;
    if (isplayer(self))
    {
        self.bw_ha_eye = self geteye();
        self.bw_ha_fwd = anglestoforward(self getplayerangles());
    }
    else
    {
        self.bw_ha_eye = self.origin + (0, 0, 48);
        self.bw_ha_fwd = anglestoforward(self.angles);
    }
    self bw_ha_enemies(self.origin, self.bw_ha_ar);
    self.bw_ha_al = self.bw_ha_el;
    self.bw_ha_best = 0.94;
    self.bw_ha_bdd = self.bw_ha_ar * self.bw_ha_ar + 1;
    self.bw_ha_tries = level.bw_ha_z;
    for (self.bw_ha_ai = level.bw_ha_z; self.bw_ha_ai < self.bw_ha_al.size; self.bw_ha_ai++)
    {
        self.bw_ha_ae = self.bw_ha_al[self.bw_ha_ai];
        if (!isdefined(self.bw_ha_ae) || !isalive(self.bw_ha_ae))
        {
            continue;
        }
        if (isplayer(self))
        {
            self.bw_ha_dot = vectordot(self.bw_ha_fwd, vectornormalize(self.bw_ha_ae.origin + (0, 0, 40) - self.bw_ha_eye));
            if (self.bw_ha_dot <= self.bw_ha_best || self.bw_ha_tries >= 6)
            {
                continue;
            }
            self.bw_ha_tries = self.bw_ha_tries + 1;
            if (!sighttracepassed(self.bw_ha_eye, self.bw_ha_ae.origin + (0, 0, 48), level.bw_ha_z, self))
            {
                continue;
            }
            self.bw_ha_best = self.bw_ha_dot;
            self.bw_ha_tgt = self.bw_ha_ae;
        }
        else
        {
            self.bw_ha_dd = distancesquared(self.bw_ha_ae.origin, self.origin);
            if (self.bw_ha_dd < self.bw_ha_bdd)
            {
                self.bw_ha_bdd = self.bw_ha_dd;
                self.bw_ha_tgt = self.bw_ha_ae;
            }
        }
    }
    if (isdefined(self.bw_ha_tgt))
    {
        return self.bw_ha_tgt.origin;
    }
    self.bw_ha_flat = vectornormalize((self.bw_ha_fwd[level.bw_ha_z], self.bw_ha_fwd[1], level.bw_ha_z));
    self.bw_ha_ahead = self.origin + self.bw_ha_flat * 300;
    self.bw_ha_nav = getclosestpointonnavmesh(self.bw_ha_ahead);
    if (isdefined(self.bw_ha_nav) && abs(self.bw_ha_nav[2] - self.origin[2]) < 200)
    {
        return self.bw_ha_nav;
    }
    return self.bw_ha_ahead;
}

// self = caster: the flat forward
bw_ha_forward()
{
    if (isplayer(self))
    {
        self.bw_ha_yaw = self getplayerangles();
    }
    else
    {
        self.bw_ha_yaw = self.angles;
    }
    return anglestoforward((level.bw_ha_z, self.bw_ha_yaw[1], level.bw_ha_z));
}

// self = player or computer: + pct of max health (100 = full), not while down
bw_ha_heal(p, pct)
{
    self.bw_ha_hp = p;
    self.bw_ha_hpc = pct;
    if (!(bw_ha_up(self.bw_ha_hp)) || !isdefined(self.bw_ha_hp.health) || !isdefined(self.bw_ha_hp.maxhealth))
    {
        return;
    }
    if (self.bw_ha_hp.health >= self.bw_ha_hp.maxhealth)
    {
        return;
    }
    self.bw_ha_hpn = int(self.bw_ha_hp.health + self.bw_ha_hp.maxhealth * self.bw_ha_hpc / 100.0);
    if (self.bw_ha_hpn > self.bw_ha_hp.maxhealth)
    {
        self.bw_ha_hpn = self.bw_ha_hp.maxhealth;
    }
    self.bw_ha_hp.health = self.bw_ha_hpn;
}

// self = caster: every standing player within range to full health; self.bw_ha_hits = how many
bw_ha_heal_near(range)
{
    self.bw_ha_hnr = range;
    if (!isdefined(level.players))
    {
        return;
    }
    for (self.bw_ha_hni = level.bw_ha_z; self.bw_ha_hni < level.players.size; self.bw_ha_hni++)
    {
        self.bw_ha_hnp = level.players[self.bw_ha_hni];
        if (bw_ha_up(self.bw_ha_hnp) && distancesquared(self.bw_ha_hnp.origin, self.origin) <= self.bw_ha_hnr * self.bw_ha_hnr)
        {
            self bw_ha_heal(self.bw_ha_hnp, 100);
            bw_ha_fx(level.bw_ha_fx_glow, self.bw_ha_hnp.origin + (0, 0, 30));
            self.bw_ha_hits = self.bw_ha_hits + 1;
            if (self.bw_ha_hnp != self)
            {
                self.bw_ha_hnw = self bw_ha_who();
                self.bw_ha_hnp iprintln(self.bw_ha_hnw + ": RALLY - healed");
            }
        }
    }
}

// self = player: faster for ms. The perks file reads player.bw_p_wind_boost_until (+35 % speed while it lasts) and
// sets the speed back itself; without that file a setmovespeedscale of our own, put back after.
bw_ha_speed(ms)
{
    self.bw_ha_sms = ms;
    if (!isplayer(self))
    {
        return;
    }
    if (isdefined(self.bw_p_wind_boost_until))
    {
        self.bw_p_wind_boost_until = gettime() + self.bw_ha_sms;
        return;
    }
    self thread bw_ha_speed_run();
}

bw_ha_speed_run()
{
    self endon(#"disconnect");
    self.bw_ha_sbase = getdvarfloat("bw_speed", 1.0);
    if (self.bw_ha_sbase < 0.5 || self.bw_ha_sbase > 3.0)
    {
        self.bw_ha_sbase = 1.0;
    }
    self setmovespeedscale(self.bw_ha_sbase * 1.35);
    wait self.bw_ha_sms / 1000.0;
    self setmovespeedscale(self.bw_ha_sbase);
}

// ---------------------------------------------------------------- JEDI / SITH
// FORCE PUSH: the cone in front (450): damage + a 2.5 s stun
bw_ha_push()
{
    self.bw_ha_pf = self bw_ha_forward();
    self bw_ha_enemies(self.origin, 450);
    self.bw_ha_pl = self.bw_ha_el;
    for (self.bw_ha_pi = level.bw_ha_z; self.bw_ha_pi < self.bw_ha_pl.size; self.bw_ha_pi++)
    {
        self.bw_ha_pz = self.bw_ha_pl[self.bw_ha_pi];
        if (!isdefined(self.bw_ha_pz) || !isalive(self.bw_ha_pz))
        {
            continue;
        }
        self.bw_ha_pto = vectornormalize((self.bw_ha_pz.origin[level.bw_ha_z] - self.origin[level.bw_ha_z], self.bw_ha_pz.origin[1] - self.origin[1], level.bw_ha_z));
        if (vectordot(self.bw_ha_pf, self.bw_ha_pto) < 0.5)
        {
            continue;
        }
        bw_ha_fx(level.bw_ha_fx_shock, self.bw_ha_pz.origin + (0, 0, 40));
        if (!(self bw_ha_hit(self.bw_ha_pz, 1500, "MOD_UNKNOWN", 0.3)))
        {
            self bw_ha_stun(self.bw_ha_pz, 2.5);
        }
    }
    earthquake(0.2, 0.4, self.origin, 450);
}

// SABER STRIKE: the arc in front (140): ordinary zombies fall, bosses / villains take a fixed hit; Sith (burn 1): the
// survivors burn
bw_ha_saber(burn)
{
    self.bw_ha_sb = burn;
    self.bw_ha_sf = self bw_ha_forward();
    self bw_ha_enemies(self.origin, 140);
    self.bw_ha_sl = self.bw_ha_el;
    for (self.bw_ha_si = level.bw_ha_z; self.bw_ha_si < self.bw_ha_sl.size; self.bw_ha_si++)
    {
        self.bw_ha_sz = self.bw_ha_sl[self.bw_ha_si];
        if (!isdefined(self.bw_ha_sz) || !isalive(self.bw_ha_sz))
        {
            continue;
        }
        self.bw_ha_sto = vectornormalize((self.bw_ha_sz.origin[level.bw_ha_z] - self.origin[level.bw_ha_z], self.bw_ha_sz.origin[1] - self.origin[1], level.bw_ha_z));
        if (vectordot(self.bw_ha_sf, self.bw_ha_sto) < 0.26)
        {
            continue;
        }
        if (bw_ha_big(self.bw_ha_sz))
        {
            self.bw_ha_sd = 2500;
        }
        else
        {
            self.bw_ha_sd = (self.bw_ha_sz.health + 666) / self.bw_ha_scale;
        }
        if (!(self bw_ha_hit(self.bw_ha_sz, self.bw_ha_sd, "MOD_MELEE", 1.0)) && self.bw_ha_sb >= 1)
        {
            self bw_ha_burn(self.bw_ha_sz, 3);
        }
    }
    if (self.bw_ha_hits >= 1)
    {
        bw_ha_fx(level.bw_ha_fx_shock, self.origin + self.bw_ha_sf * 50 + (0, 0, 40));
    }
}

// FORCE REPULSE: everything within 450: a big hit + a 3 s stun, the caster back to full health
bw_ha_repulse()
{
    bw_ha_fx(level.bw_ha_fx_frost, self.origin + (0, 0, 40));
    self bw_ha_enemies(self.origin, 450);
    self.bw_ha_rl = self.bw_ha_el;
    for (self.bw_ha_ri = level.bw_ha_z; self.bw_ha_ri < self.bw_ha_rl.size; self.bw_ha_ri++)
    {
        self.bw_ha_rz = self.bw_ha_rl[self.bw_ha_ri];
        if (!(self bw_ha_hit(self.bw_ha_rz, 3000, "MOD_UNKNOWN", 0.3)))
        {
            self bw_ha_stun(self.bw_ha_rz, 3);
        }
    }
    self bw_ha_heal(self, 100);
    earthquake(0.3, 0.6, self.origin, 450);
}

// FORCE LIGHTNING: the aimed zombie, then up to 5 more within 260 of it: damage + a 1.5 s stun
bw_ha_lightning()
{
    self.bw_ha_lo = self bw_ha_aim(700);
    if (isdefined(self.bw_ha_tgt))
    {
        bw_ha_fx(level.bw_ha_fx_shock, self.bw_ha_tgt.origin + (0, 0, 40));
        self.bw_ha_lt0 = self.bw_ha_tgt;
        if (!(self bw_ha_hit(self.bw_ha_lt0, 1200, "MOD_ELEMENTAL_ELEC", 0.3)))
        {
            self bw_ha_stun(self.bw_ha_lt0, 1.5);
        }
    }
    else
    {
        self.bw_ha_lt0 = undefined;
    }
    self bw_ha_enemies(self.bw_ha_lo, 260);
    self.bw_ha_ll = self.bw_ha_el;
    self.bw_ha_ln = level.bw_ha_z;
    for (self.bw_ha_li = level.bw_ha_z; self.bw_ha_li < self.bw_ha_ll.size && self.bw_ha_ln < 5; self.bw_ha_li++)
    {
        self.bw_ha_lz = self.bw_ha_ll[self.bw_ha_li];
        if (!isdefined(self.bw_ha_lz) || !isalive(self.bw_ha_lz) || (isdefined(self.bw_ha_lt0) && self.bw_ha_lz == self.bw_ha_lt0))
        {
            continue;
        }
        self.bw_ha_ln = self.bw_ha_ln + 1;
        bw_ha_fx(level.bw_ha_fx_shock, self.bw_ha_lz.origin + (0, 0, 40));
        if (!(self bw_ha_hit(self.bw_ha_lz, 1200, "MOD_ELEMENTAL_ELEC", 0.3)))
        {
            self bw_ha_stun(self.bw_ha_lz, 1.5);
        }
    }
}

// FORCE STORM: lightning on everything within 600 (damage + a 2 s stun), 10 health back for each one hit
bw_ha_storm()
{
    self bw_ha_enemies(self.origin, 600);
    self.bw_ha_ol = self.bw_ha_el;
    for (self.bw_ha_oi = level.bw_ha_z; self.bw_ha_oi < self.bw_ha_ol.size; self.bw_ha_oi++)
    {
        self.bw_ha_oz = self.bw_ha_ol[self.bw_ha_oi];
        if (!isdefined(self.bw_ha_oz) || !isalive(self.bw_ha_oz))
        {
            continue;
        }
        bw_ha_fx(level.bw_ha_fx_shock, self.bw_ha_oz.origin + (0, 0, 40));
        if (!(self bw_ha_hit(self.bw_ha_oz, 2500, "MOD_ELEMENTAL_ELEC", 0.3)))
        {
            self bw_ha_stun(self.bw_ha_oz, 2);
        }
    }
    if (isdefined(self.health) && isdefined(self.maxhealth) && self.health >= 1)
    {
        self.health = int(self.health + 10 * self.bw_ha_hits);
        if (self.health > self.maxhealth)
        {
            self.health = self.maxhealth;
        }
    }
    earthquake(0.3, 0.6, self.origin, 600);
}

// ---------------------------------------------------------------- TROOPER
// BARRAGE: 3 blasts at the aimed spot, 0.3 s apart
bw_ha_barrage()
{
    self endon(#"disconnect");
    self endon(#"death");
    self.bw_ha_go = self bw_ha_aim(900);
    for (self.bw_ha_gi = level.bw_ha_z; self.bw_ha_gi < 3; self.bw_ha_gi++)
    {
        self.bw_ha_goff = (randomint(181) - 90, randomint(181) - 90, 8);
        self bw_ha_blast(self.bw_ha_go + self.bw_ha_goff, 180, 1500, level.bw_ha_z);
        wait 0.3;
    }
}

// AMMO PACK: every standing player within 400: the gun in hand to max ammo
bw_ha_ammo_pack()
{
    if (!isdefined(level.players))
    {
        return;
    }
    for (self.bw_ha_mi = level.bw_ha_z; self.bw_ha_mi < level.players.size; self.bw_ha_mi++)
    {
        self.bw_ha_mp = level.players[self.bw_ha_mi];
        if (!(bw_ha_up(self.bw_ha_mp)) || distancesquared(self.bw_ha_mp.origin, self.origin) > 160000)
        {
            continue;
        }
        self.bw_ha_mw = self.bw_ha_mp getcurrentweapon();
        if (isdefined(self.bw_ha_mw) && !isnullweapon(self.bw_ha_mw))
        {
            self.bw_ha_mp givemaxammo(self.bw_ha_mw);
        }
        bw_ha_fx(level.bw_ha_fx_glow, self.bw_ha_mp.origin + (0, 0, 30));
        self.bw_ha_hits = self.bw_ha_hits + 1;
        if (self.bw_ha_mp != self)
        {
            self.bw_ha_mwho = self bw_ha_who();
            self.bw_ha_mp iprintln(self.bw_ha_mwho + ": AMMO PACK");
        }
    }
}

// ORBITAL STRIKE: a marker at the aimed spot, then 6 big blasts around it, 0.5 s apart
bw_ha_orbital()
{
    self endon(#"disconnect");
    self endon(#"death");
    self.bw_ha_xo = self bw_ha_aim(1500);
    bw_ha_fx(level.bw_ha_fx_glow, self.bw_ha_xo + (0, 0, 24));
    wait 1.5;
    for (self.bw_ha_xi = level.bw_ha_z; self.bw_ha_xi < 6; self.bw_ha_xi++)
    {
        self.bw_ha_xoff = (randomint(321) - 160, randomint(321) - 160, 8);
        self.bw_ha_scale = bw_ha_round_scale();
        self bw_ha_blast(self.bw_ha_xo + self.bw_ha_xoff, 260, 4000, level.bw_ha_z);
        earthquake(0.35, 0.5, self.bw_ha_xo, 800);
        wait 0.5;
    }
}

// ---------------------------------------------------------------- DROID
// ION PULSE: everything within 260 of the aimed spot: a small hit + a 3 s stun
bw_ha_ion()
{
    self.bw_ha_io = self bw_ha_aim(800);
    bw_ha_fx(level.bw_ha_fx_shock, self.bw_ha_io + (0, 0, 30));
    self bw_ha_enemies(self.bw_ha_io, 260);
    self.bw_ha_il = self.bw_ha_el;
    for (self.bw_ha_ii = level.bw_ha_z; self.bw_ha_ii < self.bw_ha_il.size; self.bw_ha_ii++)
    {
        self.bw_ha_iz = self.bw_ha_il[self.bw_ha_ii];
        if (!isdefined(self.bw_ha_iz) || !isalive(self.bw_ha_iz))
        {
            continue;
        }
        bw_ha_fx(level.bw_ha_fx_shock, self.bw_ha_iz.origin + (0, 0, 40));
        if (!(self bw_ha_hit(self.bw_ha_iz, 800, "MOD_ELEMENTAL_ELEC", 0.3)))
        {
            self bw_ha_stun(self.bw_ha_iz, 3);
        }
    }
}

// OVERCHARGE: everything within 500 frozen for 5 s, the caster 8 s faster
bw_ha_overcharge()
{
    bw_ha_fx(level.bw_ha_fx_frost, self.origin + (0, 0, 40));
    self bw_ha_enemies(self.origin, 500);
    self.bw_ha_vl2 = self.bw_ha_el;
    for (self.bw_ha_vi = level.bw_ha_z; self.bw_ha_vi < self.bw_ha_vl2.size; self.bw_ha_vi++)
    {
        self bw_ha_freeze(self.bw_ha_vl2[self.bw_ha_vi], 5);
        self.bw_ha_hits = self.bw_ha_hits + 1;
    }
    self bw_ha_speed(8000);
    earthquake(0.25, 0.5, self.origin, 500);
}

// ---------------------------------------------------------------- GUNNER
// THERMAL DETONATOR: a blast at the aimed spot, the survivors burn
bw_ha_thermal()
{
    self.bw_ha_to = self bw_ha_aim(900);
    self bw_ha_blast(self.bw_ha_to, 220, 2500, 1);
}

// SUPPLY DROP: every standing player to full health, a Max Ammo at the caster's feet
bw_ha_supply()
{
    self bw_ha_heal_near(100000);
    level thread powerups::powerup_drop("full_ammo", self.origin + (0, 0, 40));
}

// ---------------------------------------------------------------- CALL OF DUTY
// FRAG OUT: a blast at the aimed spot
bw_ha_frag()
{
    self.bw_ha_qo = self bw_ha_aim(800);
    self bw_ha_blast(self.bw_ha_qo, 200, 2200, level.bw_ha_z);
}

// AIRSTRIKE: 5 blasts down the aim line (200 .. 800 ahead), 0.25 s apart, the survivors burn
bw_ha_airstrike()
{
    self endon(#"disconnect");
    self endon(#"death");
    self.bw_ha_af = self bw_ha_forward();
    self.bw_ha_ao = self.origin;
    for (self.bw_ha_aj = level.bw_ha_z; self.bw_ha_aj < 5; self.bw_ha_aj++)
    {
        self.bw_ha_aw = self.bw_ha_ao + self.bw_ha_af * (200 + 150 * self.bw_ha_aj);
        self.bw_ha_an = getclosestpointonnavmesh(self.bw_ha_aw);
        if (isdefined(self.bw_ha_an) && abs(self.bw_ha_an[2] - self.bw_ha_ao[2]) < 200)
        {
            self.bw_ha_aw = self.bw_ha_an;
        }
        self.bw_ha_scale = bw_ha_round_scale();
        self bw_ha_blast(self.bw_ha_aw, 220, 3500, 1);
        earthquake(0.3, 0.4, self.bw_ha_aw, 600);
        wait 0.25;
    }
}

// ---------------------------------------------------------------- computers cast by themselves (every 1 s)
bw_ha_bots()
{
    level.bw_ha_bl2 = [];
    if (!isdefined(level.gb_spawned))
    {
        return;
    }
    foreach (ai in level.gb_spawned)
    {
        if (isdefined(ai) && isalive(ai) && isdefined(ai.bwc_slot) && ai.bwc_slot < 251)
        {
            level.bw_ha_bl2[level.bw_ha_bl2.size] = ai;
        }
    }
    for (level.bw_ha_bi = level.bw_ha_z; level.bw_ha_bi < level.bw_ha_bl2.size; level.bw_ha_bi++)
    {
        level.bw_ha_b = level.bw_ha_bl2[level.bw_ha_bi];
        if (!isdefined(level.bw_ha_b) || !isalive(level.bw_ha_b))
        {
            continue;
        }
        if (!isdefined(level.bw_ha_b.bw_ha_ult))
        {
            level.bw_ha_b.bw_ha_ult = level.bw_ha_z;
        }
        level.bw_ha_b bw_ha_enemies(level.bw_ha_b.origin, 300);
        level.bw_ha_bc = level.bw_ha_b.bw_ha_el.size;
        if (level.bw_ha_bc >= 8 && level.bw_ha_b.bw_ha_ult >= 100)
        {
            level.bw_ha_b bw_ha_ultimate();
        }
        else if (level.bw_ha_bc >= 4)
        {
            level.bw_ha_b bw_ha_power(1);
        }
        else if (level.bw_ha_bc >= 1)
        {
            level.bw_ha_b bw_ha_power(2);
        }
    }
}

// ---------------------------------------------------------------- the ultimate meter
// on_ai_killed: self = the AI that died, params.eattacker = who killed it
bw_ha_on_killed(params)
{
    level.bw_ha_ka = undefined;
    if (isdefined(params) && isdefined(params.eattacker))
    {
        level.bw_ha_ka = params.eattacker;
    }
    if (!isdefined(level.bw_ha_on) || level.bw_ha_on < 1)
    {
        return;
    }
    // a villain: note the killer and the spot for the villain tick (it pays)
    if (isdefined(self) && isdefined(self.bw_ha_villain) && isdefined(level.bw_ha_vl))
    {
        for (level.bw_ha_ki = level.bw_ha_z; level.bw_ha_ki < level.bw_ha_vl.size; level.bw_ha_ki++)
        {
            if (isdefined(level.bw_ha_vl[level.bw_ha_ki]) && level.bw_ha_vl[level.bw_ha_ki] == self)
            {
                if (isdefined(level.bw_ha_ka))
                {
                    level.bw_ha_vk[level.bw_ha_ki] = level.bw_ha_ka;
                    level.bw_ha_vkf[level.bw_ha_ki] = 1;
                }
                level.bw_ha_vp[level.bw_ha_ki] = self.origin;
            }
        }
    }
    if (isdefined(level.bw_ha_ka) && isdefined(level.bw_ha_ka.bw_ha_ult))
    {
        level.bw_ha_ka.bw_ha_ult = level.bw_ha_ka.bw_ha_ult + getdvarint("bw_ha_ult_kill", 3);
        if (level.bw_ha_ka.bw_ha_ult > 100)
        {
            level.bw_ha_ka.bw_ha_ult = 100;
        }
    }
}

// ---------------------------------------------------------------- HUD + debug
bw_ha_host()
{
    if (!isdefined(level.players))
    {
        return undefined;
    }
    for (level.bw_ha_gi = level.bw_ha_z; level.bw_ha_gi < level.players.size; level.bw_ha_gi++)
    {
        level.bw_ha_gp = level.players[level.bw_ha_gi];
        if (isdefined(level.bw_ha_gp) && isplayer(level.bw_ha_gp) && !isbot(level.bw_ha_gp) && !isdefined(level.bw_ha_gp.bw_is_bot))
        {
            return level.bw_ha_gp;
        }
    }
    return undefined;
}

// bw_ha_hud = "KIT|ult|p1 s|p2 s|P1|P2|ULT|villain names" for the host; "ULTIMATE READY" once each time it fills
bw_ha_hud()
{
    level.bw_ha_h = bw_ha_host();
    if (!isdefined(level.bw_ha_h) || !isdefined(level.bw_ha_h.bw_ha_ult))
    {
        return;
    }
    level.bw_ha_hk = level.bw_ha_h bw_ha_kit_of();
    level.bw_ha_hnow = gettime();
    level.bw_ha_h1 = level.bw_ha_z;
    level.bw_ha_h2 = level.bw_ha_z;
    if (level.bw_ha_h.bw_ha_r1 > level.bw_ha_hnow)
    {
        level.bw_ha_h1 = int((level.bw_ha_h.bw_ha_r1 - level.bw_ha_hnow + 999) / 1000);
    }
    if (level.bw_ha_h.bw_ha_r2 > level.bw_ha_hnow)
    {
        level.bw_ha_h2 = int((level.bw_ha_h.bw_ha_r2 - level.bw_ha_hnow + 999) / 1000);
    }
    level.bw_ha_hv = "";
    for (level.bw_ha_hi = level.bw_ha_z; level.bw_ha_hi < level.bw_ha_vl.size; level.bw_ha_hi++)
    {
        if (isdefined(level.bw_ha_vl[level.bw_ha_hi]) && isalive(level.bw_ha_vl[level.bw_ha_hi]))
        {
            if (level.bw_ha_hv != "")
            {
                level.bw_ha_hv = level.bw_ha_hv + " + ";
            }
            level.bw_ha_hv = level.bw_ha_hv + level.bw_ha_vn[level.bw_ha_hi];
        }
    }
    level.bw_ha_ht = level.bw_ha_kn[level.bw_ha_hk] + "|" + level.bw_ha_h.bw_ha_ult + "|" + level.bw_ha_h1 + "|" + level.bw_ha_h2 + "|"
        + level.bw_ha_p1[level.bw_ha_hk] + "|" + level.bw_ha_p2[level.bw_ha_hk] + "|" + level.bw_ha_un[level.bw_ha_hk] + "|" + level.bw_ha_hv;
    if (level.bw_ha_ht != level.bw_ha_hud_last)
    {
        level.bw_ha_hud_last = level.bw_ha_ht;
        setdvar("bw_ha_hud", level.bw_ha_ht);
    }
    // every real player: the kit when it changes, "ULTIMATE READY" when the meter fills
    for (level.bw_ha_hj = level.bw_ha_z; level.bw_ha_hj < level.players.size; level.bw_ha_hj++)
    {
        level.bw_ha_hq = level.players[level.bw_ha_hj];
        if (!isdefined(level.bw_ha_hq) || !isplayer(level.bw_ha_hq) || !isdefined(level.bw_ha_hq.bw_ha_ult))
        {
            continue;
        }
        level.bw_ha_hqk = level.bw_ha_hq bw_ha_kit_of();
        if (!isdefined(level.bw_ha_hq.bw_ha_told_kit) || level.bw_ha_hq.bw_ha_told_kit != level.bw_ha_hqk)
        {
            level.bw_ha_hq.bw_ha_told_kit = level.bw_ha_hqk;
            level.bw_ha_hq iprintlnbold("^3" + level.bw_ha_kn[level.bw_ha_hqk] + "^7 - Aim + Use: ^3" + level.bw_ha_p1[level.bw_ha_hqk] + "^7, knife: ^3"
                + level.bw_ha_p2[level.bw_ha_hqk] + "^7, ultimate: ^3" + level.bw_ha_un[level.bw_ha_hqk]);
        }
        if (level.bw_ha_hq.bw_ha_ult >= 100)
        {
            if (!isdefined(level.bw_ha_hq.bw_ha_told_ult))
            {
                level.bw_ha_hq.bw_ha_told_ult = 1;
                level.bw_ha_hq iprintlnbold("^3ULTIMATE READY^7: hold Aim + Use");
            }
        }
        else
        {
            level.bw_ha_hq.bw_ha_told_ult = undefined;
        }
    }
}

bw_ha_debug()
{
    level.bw_ha_dt = "on=" + level.bw_ha_on + " round=" + level.bw_ha_round + " powers=" + level.bw_ha_powers + " ults=" + level.bw_ha_ults
        + " villains=" + level.bw_ha_villains + " killed=" + level.bw_ha_vkilled + " alive=" + level.bw_ha_vl.size + " queued=" + level.bw_ha_vq;
    if (level.bw_ha_dt != level.bw_ha_dbg_last)
    {
        level.bw_ha_dbg_last = level.bw_ha_dt;
        setdvar("bw_ha_dbg", level.bw_ha_dt);
    }
}

// ---------------------------------------------------------------- the villains
bw_ha_round_check()
{
    level.bw_ha_rn = zm_utility::get_round_number();
    if (!isdefined(level.bw_ha_rn) || level.bw_ha_rn < 1 || level.bw_ha_rn == level.bw_ha_round)
    {
        return;
    }
    level.bw_ha_round = level.bw_ha_rn;
    if (level.bw_ha_round < getdvarint("bw_ha_villain_from", 2))
    {
        return;
    }
    level.bw_ha_vq = 1;
    if (level.bw_ha_round % 5 == level.bw_ha_z)
    {
        level.bw_ha_vq = 2;
        bw_ha_all_bold("^1HEROES VS VILLAINS^7: two villains this round!");
    }
    level.bw_ha_vat = gettime() + 8000;
    level.bw_ha_vgive = gettime() + 90000;
}

bw_ha_villain_tick()
{
    level.bw_ha_vnow = gettime();
    // rise
    if (level.bw_ha_vq >= 1 && level.bw_ha_vnow >= level.bw_ha_vat)
    {
        if (level.bw_ha_vnow >= level.bw_ha_vgive)
        {
            level.bw_ha_vq = level.bw_ha_z;
            bw_ha_say("no zombie to raise as a villain this round.");
        }
        else
        {
            level.bw_ha_vz = bw_ha_villain_pick();
            if (isdefined(level.bw_ha_vz))
            {
                level.bw_ha_vz bw_ha_villain_make();
                level.bw_ha_vq = level.bw_ha_vq - 1;
                level.bw_ha_vat = level.bw_ha_vnow + 1000;
            }
        }
    }
    // alive ones: marker, target; fallen ones: pay
    level.bw_ha_nl = [];
    level.bw_ha_nn = [];
    level.bw_ha_np = [];
    level.bw_ha_nk = [];
    level.bw_ha_nkf = [];
    level.bw_ha_nm = [];
    level.bw_ha_nmf = [];
    for (level.bw_ha_vi = level.bw_ha_z; level.bw_ha_vi < level.bw_ha_vl.size; level.bw_ha_vi++)
    {
        level.bw_ha_ve = level.bw_ha_vl[level.bw_ha_vi];
        if (isdefined(level.bw_ha_ve) && isalive(level.bw_ha_ve))
        {
            level.bw_ha_vp[level.bw_ha_vi] = level.bw_ha_ve.origin;
            if (level.bw_ha_vmf[level.bw_ha_vi] >= 1 && isdefined(level.bw_ha_vm[level.bw_ha_vi]))
            {
                level.bw_ha_vm[level.bw_ha_vi].origin = level.bw_ha_ve.origin + (0, 0, 90);
            }
            if ((level.bw_ha_tick % 8) < 1)
            {
                level.bw_ha_vt = bw_ha_nearest_player(level.bw_ha_ve.origin);
                if (isdefined(level.bw_ha_vt))
                {
                    level.bw_ha_ve.favoriteenemy = level.bw_ha_vt;
                }
            }
            level.bw_ha_nl[level.bw_ha_nl.size] = level.bw_ha_ve;
            level.bw_ha_nn[level.bw_ha_nn.size] = level.bw_ha_vn[level.bw_ha_vi];
            level.bw_ha_np[level.bw_ha_np.size] = level.bw_ha_vp[level.bw_ha_vi];
            level.bw_ha_nk[level.bw_ha_nk.size] = level.bw_ha_vk[level.bw_ha_vi];
            level.bw_ha_nkf[level.bw_ha_nkf.size] = level.bw_ha_vkf[level.bw_ha_vi];
            level.bw_ha_nm[level.bw_ha_nm.size] = level.bw_ha_vm[level.bw_ha_vi];
            level.bw_ha_nmf[level.bw_ha_nmf.size] = level.bw_ha_vmf[level.bw_ha_vi];
            continue;
        }
        bw_ha_villain_down(level.bw_ha_vi);
    }
    level.bw_ha_vl = level.bw_ha_nl;
    level.bw_ha_vn = level.bw_ha_nn;
    level.bw_ha_vp = level.bw_ha_np;
    level.bw_ha_vk = level.bw_ha_nk;
    level.bw_ha_vkf = level.bw_ha_nkf;
    level.bw_ha_vm = level.bw_ha_nm;
    level.bw_ha_vmf = level.bw_ha_nmf;
}

// a normal round zombie that is not a villain yet
bw_ha_villain_pick()
{
    level.bw_ha_zl = getaiarray(zm_utility::get_zombie_team());
    if (!isdefined(level.bw_ha_zl))
    {
        return undefined;
    }
    for (level.bw_ha_zi = level.bw_ha_z; level.bw_ha_zi < level.bw_ha_zl.size; level.bw_ha_zi++)
    {
        level.bw_ha_zz = level.bw_ha_zl[level.bw_ha_zi];
        if (isdefined(level.bw_ha_zz) && isalive(level.bw_ha_zz) && level.bw_ha_zz.aicategory === "normal" && !isdefined(level.bw_ha_zz.bw_ha_villain)
            && !isdefined(level.bw_ha_zz.bwc_slot))
        {
            return level.bw_ha_zz;
        }
    }
    return undefined;
}

bw_ha_nearest_player(org)
{
    level.bw_ha_no = org;
    level.bw_ha_nb = undefined;
    level.bw_ha_nbd = undefined;
    for (level.bw_ha_ni = level.bw_ha_z; level.bw_ha_ni < level.players.size; level.bw_ha_ni++)
    {
        level.bw_ha_npp = level.players[level.bw_ha_ni];
        if (!(bw_ha_up(level.bw_ha_npp)))
        {
            continue;
        }
        level.bw_ha_nd = distancesquared(level.bw_ha_npp.origin, level.bw_ha_no);
        if (!isdefined(level.bw_ha_nbd) || level.bw_ha_nd < level.bw_ha_nbd)
        {
            level.bw_ha_nbd = level.bw_ha_nd;
            level.bw_ha_nb = level.bw_ha_npp;
        }
    }
    return level.bw_ha_nb;
}

// self = the zombie: made a villain where it stands
bw_ha_villain_make()
{
    level.bw_ha_vk_i = level.bw_ha_vnext % level.bw_ha_names.size;
    level.bw_ha_vnext = level.bw_ha_vnext + 1;
    level.bw_ha_vname = level.bw_ha_names[level.bw_ha_vk_i];
    level.bw_ha_vhp = getdvarint("bw_ha_villain_hp", 4000) * (1.0 + 0.35 * (level.players.size - 1)) * (1.0 + 0.08 * (level.bw_ha_round - 1));
    level.bw_ha_vhp = int(level.bw_ha_vhp);
    if (level.bw_ha_vhp < 2000)
    {
        level.bw_ha_vhp = 2000;
    }
    if (level.bw_ha_vhp > 250000)
    {
        level.bw_ha_vhp = 250000;
    }
    self.bw_ha_villain = 1;
    self.maxhealth = level.bw_ha_vhp;
    self.health = level.bw_ha_vhp;
    level.bw_ha_vt = bw_ha_nearest_player(self.origin);
    if (isdefined(level.bw_ha_vt))
    {
        self.favoriteenemy = level.bw_ha_vt;
    }
    // sprint (the zombie speed call zm_blackwing_parity_modes.gsc uses), own thread so a refusal stops only that
    self thread zombie_utils::function_a8ce00e0448cb6f0("sprint", "bw_ha_villain", 185);
    level.bw_ha_vmk = spawn("script_model", self.origin + (0, 0, 90));
    if (isdefined(level.bw_ha_vmk))
    {
        level.bw_ha_vmk setmodel("tag_origin");
        if (isdefined(level.bw_ha_fx_mark))
        {
            playfxontag(level.bw_ha_fx_mark, level.bw_ha_vmk, "tag_origin");
        }
    }
    // parallel arrays (an undefined append does not grow an array, so the killer / marker slots hold a 0 and a flag
    // array says whether the slot is real)
    level.bw_ha_vl[level.bw_ha_vl.size] = self;
    level.bw_ha_vn[level.bw_ha_vn.size] = level.bw_ha_vname;
    level.bw_ha_vp[level.bw_ha_vp.size] = self.origin;
    level.bw_ha_vk[level.bw_ha_vk.size] = level.bw_ha_z;
    level.bw_ha_vkf[level.bw_ha_vkf.size] = level.bw_ha_z;
    if (isdefined(level.bw_ha_vmk))
    {
        level.bw_ha_vm[level.bw_ha_vm.size] = level.bw_ha_vmk;
        level.bw_ha_vmf[level.bw_ha_vmf.size] = 1;
    }
    else
    {
        level.bw_ha_vm[level.bw_ha_vm.size] = level.bw_ha_z;
        level.bw_ha_vmf[level.bw_ha_vmf.size] = level.bw_ha_z;
    }
    level.bw_ha_villains = level.bw_ha_villains + 1;
    bw_ha_fx(level.bw_ha_fx_void, self.origin + (0, 0, 40));
    bw_ha_all_bold("^1VILLAIN^7: " + level.bw_ha_vname + " is loose on the station!");
    bw_ha_say("villain " + level.bw_ha_villains + " " + level.bw_ha_vname + " rose in round " + level.bw_ha_round + " with " + level.bw_ha_vhp + " health.");
}

// villain i fell (or is gone): pay, a Max Ammo, the ultimates
bw_ha_villain_down(i)
{
    level.bw_ha_di = i;
    if (level.bw_ha_vmf[level.bw_ha_di] >= 1 && isdefined(level.bw_ha_vm[level.bw_ha_di]))
    {
        level.bw_ha_vm[level.bw_ha_di] delete();
    }
    level.bw_ha_dk = undefined;
    if (level.bw_ha_vkf[level.bw_ha_di] >= 1)
    {
        level.bw_ha_dk = level.bw_ha_vk[level.bw_ha_di];
    }
    level.bw_ha_dn = level.bw_ha_vn[level.bw_ha_di];
    level.bw_ha_dp = level.bw_ha_vp[level.bw_ha_di];
    level.bw_ha_vkilled = level.bw_ha_vkilled + 1;
    level.bw_ha_dpts = getdvarint("bw_ha_villain_pts", 1000);
    for (level.bw_ha_dj = level.bw_ha_z; level.bw_ha_dj < level.players.size; level.bw_ha_dj++)
    {
        level.bw_ha_dpl = level.players[level.bw_ha_dj];
        if (!isdefined(level.bw_ha_dpl) || !isplayer(level.bw_ha_dpl) || !isalive(level.bw_ha_dpl))
        {
            continue;
        }
        if (level.bw_ha_dpts >= 1)
        {
            level.bw_ha_dpl namespace_c40c7bec6c50de09::function_95df551cd7179ba3(level.bw_ha_dpts);
        }
        if (isdefined(level.bw_ha_dpl.bw_ha_ult))
        {
            level.bw_ha_dpl.bw_ha_ult = level.bw_ha_dpl.bw_ha_ult + 50;
            if (level.bw_ha_dpl.bw_ha_ult > 100)
            {
                level.bw_ha_dpl.bw_ha_ult = 100;
            }
        }
    }
    level.bw_ha_dwho = "";
    if (isdefined(level.bw_ha_dk) && (isplayer(level.bw_ha_dk) || isdefined(level.bw_ha_dk.bwc_slot)))
    {
        if (isdefined(level.bw_ha_dk.bw_ha_ult))
        {
            level.bw_ha_dk.bw_ha_ult = 100;
        }
        level.bw_ha_dwho = level.bw_ha_dk bw_ha_who();
        level.bw_ha_dwho = " by " + level.bw_ha_dwho;
    }
    if (isdefined(level.bw_ha_dp))
    {
        level thread powerups::powerup_drop("full_ammo", level.bw_ha_dp + (0, 0, 40));
    }
    bw_ha_all_bold("^2" + level.bw_ha_dn + " DEFEATED^7" + level.bw_ha_dwho + ": +" + level.bw_ha_dpts + " each and a Max Ammo");
    bw_ha_say(level.bw_ha_dn + " defeated" + level.bw_ha_dwho + " (" + level.bw_ha_vkilled + " of " + level.bw_ha_villains + ").");
}
