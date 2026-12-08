
// MUSTAFAR-PERK-ROTATION-074 (Claude 5, 2026-12-07): BO3 outbreak_perk_slots re-deal for the built perk crates.
// Deck = the map's 43 custom perks (perks.json, not out_of_order / not_on_map) as Blackwing catalogue ids; the 7 BO3 stock
// perks have no BO7 counterpart. Each round start (callback, no loop): every crate gets a new perk and a new spot of the
// built spots. Dvar bw_mustafar_perk_rotation: 1 = every round (default), N = every N rounds, 0 = off.
// Fail-safe: a missing crate, a short deck or a short draw leaves the current crates as they are.
bw_mustafar_rot_setup()
{
    level.bw_mustafar_rot_m = [];
    level.bw_mustafar_rot_o = [];
    level.bw_mustafar_rot_z = [];
    for (level.bw_mustafar_ri3 = int("0"); level.bw_mustafar_ri3 < level.bw_mustafar_ents.size; level.bw_mustafar_ri3++)
    {
        level.bw_mustafar_re = level.bw_mustafar_ents[level.bw_mustafar_ri3];
        if (isdefined(level.bw_mustafar_re) && isdefined(level.bw_mustafar_re.bw_mustafar_kind) && level.bw_mustafar_re.bw_mustafar_kind == "perk")
        {
            level.bw_mustafar_rot_m[level.bw_mustafar_rot_m.size] = level.bw_mustafar_re;
            level.bw_mustafar_rot_o[level.bw_mustafar_rot_o.size] = level.bw_mustafar_re.origin;
            level.bw_mustafar_rot_z[level.bw_mustafar_rot_z.size] = level.bw_mustafar_re.bw_mustafar_zone;
        }
    }
    level.bw_mustafar_rot_deck = [];
    level.bw_mustafar_rot_src = [];
    level.bw_mustafar_rot_src[level.bw_mustafar_rot_src.size] = "147:Arc Discharge|128:Stasis Web|166:Requisition Lottery|100:Blast Dampener|145:Black Box|135:Second Self|110:Carrion Sense|148:Kyber Precision|150:Bacta Surge|144:Cold Blood|134:Last Stand Protocol";
    level.bw_mustafar_rot_src[level.bw_mustafar_rot_src.size] = "149:Squad Link|167:Sensor Sweep|115:Salvage Instinct|125:Shock Strike|114:Imperial Readiness|109:Power Synergy|117:Bounty Hunter|140:Overcharge|116:Scavenger Protocol|106:Deep Pockets|108:Last Gasp";
    level.bw_mustafar_rot_src[level.bw_mustafar_rot_src.size] = "104:Vibro Edge|151:Time Dilation|101:Rear Guard|127:Cryo Shock|118:Spore Burst|111:Bulwark|138:Element Roulette|130:Slide Charge|124:Wisp Drone|102:Midi-Chlorian Tonic|103:Sith Rage";
    level.bw_mustafar_rot_src[level.bw_mustafar_rot_src.size] = "129:Force Barrier|122:Blaster Overcharge|105:Hyperdrive Cola|143:Force Leap|141:Cloaking Device|152:Grogu Companion|119:Jedi Reflex|142:Force Push|133:Sith Lightning|123:Rebel Supply Drop";
    for (level.bw_mustafar_ri3 = int("0"); level.bw_mustafar_ri3 < level.bw_mustafar_rot_src.size; level.bw_mustafar_ri3++)
    {
        level.bw_mustafar_rf = strtok(level.bw_mustafar_rot_src[level.bw_mustafar_ri3], "|");
        for (level.bw_mustafar_ri4 = int("0"); level.bw_mustafar_ri4 < level.bw_mustafar_rf.size; level.bw_mustafar_ri4++)
        {
            level.bw_mustafar_rot_deck[level.bw_mustafar_rot_deck.size] = level.bw_mustafar_rf[level.bw_mustafar_ri4];
        }
    }
    level.bw_mustafar_rot_pos = level.bw_mustafar_rot_deck.size;
    level.bw_mustafar_rot_left = int("0");
    level.bw_mustafar_rot_deals = int("0");
    if (!isdefined(level.bw_mustafar_rot_reg))
    {
        level.bw_mustafar_rot_reg = int("1");
        level namespace_42ffbe510c7bd5b1::function_3e93ae4f7823fe81("on_round_start", &bw_mustafar_rot_round);
    }
}

bw_mustafar_rot_round(params)
{
    if (!isdefined(level.bw_mustafar_play) || level.bw_mustafar_play != 1 || !isdefined(level.bw_mustafar_rot_m))
    {
        return;
    }
    if (getdvarint("bw_mustafar_perk_rotation", 1) < 1)
    {
        return;
    }
    if (level.bw_mustafar_rot_left > int("0"))
    {
        level.bw_mustafar_rot_left = level.bw_mustafar_rot_left - 1;
        return;
    }
    level.bw_mustafar_rot_left = getdvarint("bw_mustafar_perk_rotation", 1) - 1;
    bw_mustafar_rot_deal();
}

bw_mustafar_rot_deal()
{
    if (level.bw_mustafar_rot_m.size < 1 || level.bw_mustafar_rot_deck.size < level.bw_mustafar_rot_m.size)
    {
        return;
    }
    for (level.bw_mustafar_ri3 = int("0"); level.bw_mustafar_ri3 < level.bw_mustafar_rot_m.size; level.bw_mustafar_ri3++)
    {
        if (!isdefined(level.bw_mustafar_rot_m[level.bw_mustafar_ri3]))
        {
            return;
        }
    }
    // draw: a new card each time; an empty deck is shuffled again; no perk twice in one deal
    level.bw_mustafar_rot_take = [];
    level.bw_mustafar_rot_try = int("0");
    while (level.bw_mustafar_rot_take.size < level.bw_mustafar_rot_m.size && level.bw_mustafar_rot_try < 400)
    {
        level.bw_mustafar_rot_try++;
        if (level.bw_mustafar_rot_pos >= level.bw_mustafar_rot_deck.size)
        {
            for (level.bw_mustafar_ri4 = level.bw_mustafar_rot_deck.size - 1; level.bw_mustafar_ri4 > int("0"); level.bw_mustafar_ri4--)
            {
                level.bw_mustafar_rk = randomint(level.bw_mustafar_ri4 + 1);
                level.bw_mustafar_rc = level.bw_mustafar_rot_deck[level.bw_mustafar_ri4];
                level.bw_mustafar_rot_deck[level.bw_mustafar_ri4] = level.bw_mustafar_rot_deck[level.bw_mustafar_rk];
                level.bw_mustafar_rot_deck[level.bw_mustafar_rk] = level.bw_mustafar_rc;
            }
            level.bw_mustafar_rot_pos = int("0");
        }
        level.bw_mustafar_rc = level.bw_mustafar_rot_deck[level.bw_mustafar_rot_pos];
        level.bw_mustafar_rot_pos++;
        level.bw_mustafar_rdup = int("0");
        for (level.bw_mustafar_ri4 = int("0"); level.bw_mustafar_ri4 < level.bw_mustafar_rot_take.size; level.bw_mustafar_ri4++)
        {
            if (level.bw_mustafar_rot_take[level.bw_mustafar_ri4] == level.bw_mustafar_rc)
            {
                level.bw_mustafar_rdup = int("1");
            }
        }
        if (level.bw_mustafar_rdup == int("0"))
        {
            level.bw_mustafar_rot_take[level.bw_mustafar_rot_take.size] = level.bw_mustafar_rc;
        }
    }
    if (level.bw_mustafar_rot_take.size < level.bw_mustafar_rot_m.size)
    {
        return;
    }
    // spots in a random order
    level.bw_mustafar_rot_ord = [];
    for (level.bw_mustafar_ri3 = int("0"); level.bw_mustafar_ri3 < level.bw_mustafar_rot_o.size; level.bw_mustafar_ri3++)
    {
        level.bw_mustafar_rot_ord[level.bw_mustafar_ri3] = level.bw_mustafar_ri3;
    }
    for (level.bw_mustafar_ri4 = level.bw_mustafar_rot_ord.size - 1; level.bw_mustafar_ri4 > int("0"); level.bw_mustafar_ri4--)
    {
        level.bw_mustafar_rk = randomint(level.bw_mustafar_ri4 + 1);
        level.bw_mustafar_rc = level.bw_mustafar_rot_ord[level.bw_mustafar_ri4];
        level.bw_mustafar_rot_ord[level.bw_mustafar_ri4] = level.bw_mustafar_rot_ord[level.bw_mustafar_rk];
        level.bw_mustafar_rot_ord[level.bw_mustafar_rk] = level.bw_mustafar_rc;
    }
    for (level.bw_mustafar_ri3 = int("0"); level.bw_mustafar_ri3 < level.bw_mustafar_rot_m.size; level.bw_mustafar_ri3++)
    {
        level.bw_mustafar_re = level.bw_mustafar_rot_m[level.bw_mustafar_ri3];
        level.bw_mustafar_rk = level.bw_mustafar_rot_ord[level.bw_mustafar_ri3];
        level.bw_mustafar_rf = strtok(level.bw_mustafar_rot_take[level.bw_mustafar_ri3], ":");
        level.bw_mustafar_re.origin = level.bw_mustafar_rot_o[level.bw_mustafar_rk];
        level.bw_mustafar_re.bw_mustafar_zone = level.bw_mustafar_rot_z[level.bw_mustafar_rk];
        level.bw_mustafar_re.bw_mustafar_what = level.bw_mustafar_rf[int("0")];
        level.bw_mustafar_re.bw_mustafar_hint = "^3USE^7: perk " + level.bw_mustafar_rf[1] + " (Blackwing perk shop price)";
    }
    for (level.bw_mustafar_ri3 = int("0"); level.bw_mustafar_ri3 < level.players.size; level.bw_mustafar_ri3++)
    {
        if (isdefined(level.players[level.bw_mustafar_ri3]))
        {
            level.players[level.bw_mustafar_ri3].bw_mustafar_hinted = undefined;
        }
    }
    level.bw_mustafar_rot_deals++;
    if (level.bw_mustafar_rot_deals > 1)
    {
        iprintlnbold("^5PERK MACHINES HAVE SHIFTED");
    }
    bw_mustafar_log("perks", "perk deal " + level.bw_mustafar_rot_deals + ": " + level.bw_mustafar_rot_m.size + " crates");
}
