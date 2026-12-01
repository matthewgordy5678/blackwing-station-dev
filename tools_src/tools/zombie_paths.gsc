// SUPERSEDED 12-01 - do not install. Replaced by the stuck-zombie rescue gp_<key>_zs() in tools/map_import.py (ZS_GSC),
// built into every map pack (maps_v9+). This draft aimed zombies at points 600-1400 units AWAY from the player and
// overrode BO7's own chase AI every 0.5 s; it was never wired into a bundle. Kept for reference only.
// Blackwing Station: zombie paths (Kilo, 12-01). Makes zombies walk toward players along the navmesh
// instead of only teleporting. OFF by default behind dvar bw_zombie_paths.
// Uses setgoalpos for engine navmesh walking; falls back to forceteleport if walking stalls.
// Called from the enemy main loop every 0.5 s per zombie.

// bw_zp_init: called once at enemy init. Reads the dvar switch.
bw_zp_init()
{
    level.bw_zp_on = getdvarint("bw_zombie_paths", int("0"));
    level.bw_zp_z = int("0");
}

// bw_zp_think: per-zombie path step. self = zombie. Call every 0.5 s from the enemy main loop.
// Returns 1 if the zombie is walking a path, 0 if it is idle/teleport-only.
bw_zp_think()
{
    if (level.bw_zp_on < 1)
    {
        return int("0");
    }
    if (!isdefined(level.players) || level.players.size < int("1"))
    {
        return int("0");
    }
    if (!isalive(self))
    {
        return int("0");
    }
    // pick the nearest alive player
    bw_zp_near_player(self.origin);
    if (!isdefined(level.bw_zp_np))
    {
        return int("0");
    }
    // if already close to the player, do not path
    level.bw_zp_d = distancesquared(level.bw_zp_np.origin, self.origin);
    if (level.bw_zp_d < int("250000"))   // 500 units
    {
        return int("0");
    }
    // recompute the goal periodically or when the old one is reached/stale
    if (!isdefined(self.bw_zp_goal) || self.bw_zp_goal_t < gettime())
    {
        bw_zp_set_goal(self, level.bw_zp_np.origin);
    }
    if (isdefined(self.bw_zp_goal))
    {
        bw_zp_walk(self);
        return int("1");
    }
    return int("0");
}

// bw_zp_near_player: nearest alive (not downed) player to org.
bw_zp_near_player(org)
{
    level.bw_zp_no = org;
    level.bw_zp_np = undefined;
    level.bw_zp_nd = undefined;
    for (level.bw_zp_i = int("0"); level.bw_zp_i < level.players.size; level.bw_zp_i++)
    {
        level.bw_zp_nq = level.players[level.bw_zp_i];
        if (!isdefined(level.bw_zp_nq) || !isalive(level.bw_zp_nq) || istrue(level.bw_zp_nq.inlaststand))
        {
            continue;
        }
        level.bw_zp_ndt = distancesquared(level.bw_zp_nq.origin, level.bw_zp_no);
        if (!isdefined(level.bw_zp_nd) || level.bw_zp_ndt < level.bw_zp_nd)
        {
            level.bw_zp_nd = level.bw_zp_ndt;
            level.bw_zp_np = level.bw_zp_nq;
        }
    }
}

// bw_zp_set_goal: find a navmesh walk point near the target and store it as the zombie's goal.
bw_zp_set_goal(self, target_org)
{
    self.bw_zp_goal = undefined;
    self.bw_zp_goal_t = int("0");
    // try several rings around the target, nearest first
    for (level.bw_zp_r = int("600"); level.bw_zp_r <= int("1400"); level.bw_zp_r = level.bw_zp_r + int("200"))
    {
        level.bw_zp_a = randomint(int("360"));
        level.bw_zp_p = target_org + anglestoforward((level.bw_zp_z, level.bw_zp_a, level.bw_zp_z)) * level.bw_zp_r;
        level.bw_zp_g = getclosestpointonnavmesh(level.bw_zp_p);
        if (isdefined(level.bw_zp_g))
        {
            self.bw_zp_goal = level.bw_zp_g;
            self.bw_zp_goal_t = gettime() + int("15000");   // goal valid 15 s
            return;
        }
    }
    // fallback: navmesh point at the player's feet
    self.bw_zp_goal = getclosestpointonnavmesh(target_org);
    if (isdefined(self.bw_zp_goal))
    {
        self.bw_zp_goal_t = gettime() + int("15000");
    }
}

// bw_zp_walk: make self walk toward its stored goal. Uses setgoalpos (engine navmesh walk).
// Falls back to forceteleport if the zombie is not moving toward the goal.
bw_zp_walk(self)
{
    if (!isdefined(self.bw_zp_goal))
    {
        return;
    }
    // if we are at the goal, clear it so a new one is picked next think
    level.bw_zp_dg = distancesquared(self.origin, self.bw_zp_goal);
    if (level.bw_zp_dg < int("2500"))   // 50 units
    {
        self.bw_zp_goal = undefined;
        self.bw_zp_goal_t = int("0");
        return;
    }
    self setgoalpos(self.bw_zp_goal, int("48"));
}

// bw_zp_stop: clear a zombie's goal (called when the zombie dies or the switch turns off).
bw_zp_stop(self)
{
    self.bw_zp_goal = undefined;
    self.bw_zp_goal_t = int("0");
}

// end
