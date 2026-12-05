// walker.gsc (12-04): a BO3 zombie with its own BO3 moves on top of a BO7 zombie. Models and numbers come from bo3_walker.py (bw_walk_<short>, walker.json).
// bw_wk_init(); bw_wk_kind("der1", "48 156 36 344 20 1.8 20 2.1"); then for every BO7 zombie: zombie thread bw_wk_on();
// Every step is one still model. The step follows the way walked, so the feet do not slide. The BO7 zombie is hidden and still thinks, hits and can be shot.
bw_wk_init()
{
    level.bw_wk_z = int("0");
    level.bw_wk_k = [];
    level.bw_wk_n = level.bw_wk_z;
}

// w steps and way, r steps and way, a steps and seconds, d steps and seconds
bw_wk_kind(key, txt)
{
    if (!modelexists("bw_w_" + key + "_w" + level.bw_wk_z))
    {
        return;                                            // this player has no such pack: the BO7 zombie stays as it is
    }
    level.bw_wk_t = strtok(txt, " ");
    level.bw_wk_c = spawnstruct();
    level.bw_wk_c.key = "bw_w_" + key + "_";
    level.bw_wk_c.wn = int(level.bw_wk_t[level.bw_wk_z]);
    level.bw_wk_c.ww = float(level.bw_wk_t[1]);
    level.bw_wk_c.rn = int(level.bw_wk_t[2]);
    level.bw_wk_c.rw = float(level.bw_wk_t[3]);
    level.bw_wk_c.an = int(level.bw_wk_t[4]);
    level.bw_wk_c.as = float(level.bw_wk_t[5]);
    level.bw_wk_c.dn = int(level.bw_wk_t[6]);
    level.bw_wk_c.ds = float(level.bw_wk_t[7]);
    level.bw_wk_k[level.bw_wk_k.size] = level.bw_wk_c;
}

bw_wk_near(at)
{
    foreach (pp in level.players)
    {
        if (isdefined(pp) && isalive(pp) && distance(pp.origin, at) < 85)
        {
            return 1;
        }
    }
    return level.bw_wk_z;
}

bw_wk_on()
{
    if (level.bw_wk_k.size < 1 || isdefined(self.bw_wk_e))
    {
        return;
    }
    c = level.bw_wk_k[randomint(level.bw_wk_k.size)];
    e = spawn("script_model", self.origin);
    e.angles = self.angles;
    e setmodel(c.key + "w" + level.bw_wk_z);
    e notsolid();
    self.bw_wk_e = e;
    self hide();
    level.bw_wk_n++;
    last = self.origin;
    gone = randomint(100) * 1.0;                           // not all in the same step
    fast = level.bw_wk_z;
    hit = level.bw_wk_z;
    now = "";
    while (isdefined(self) && isalive(self))
    {
        d = distance2d(self.origin, last);
        if (d > 60)
        {
            d = level.bw_wk_z;                             // it was moved by the script
        }
        last = self.origin;
        gone = gone + d;
        fast = fast * 0.8 + d * 4;                         // inches in a second, smoothed
        e.origin = self.origin;
        e.angles = (level.bw_wk_z, self.angles[1], level.bw_wk_z);
        if (fast < 25 && bw_wk_near(self.origin))
        {
            hit = hit + 0.05;
            if (hit >= c.as)
            {
                hit = level.bw_wk_z;
            }
            want = c.key + "a" + int(hit / c.as * c.an);
        }
        else if (fast > 95)
        {
            hit = level.bw_wk_z;
            want = c.key + "r" + (int(gone / c.rw * c.rn) % c.rn);
        }
        else
        {
            hit = level.bw_wk_z;
            want = c.key + "w" + (int(gone / c.ww * c.wn) % c.wn);
        }
        if (want != now)
        {
            now = want;
            e setmodel(now);
        }
        wait 0.05;
    }
    level.bw_wk_n--;
    if (isdefined(self))
    {
        self hide();
    }
    for (i = level.bw_wk_z; i < c.dn; i++)
    {
        e setmodel(c.key + "d" + i);
        wait c.ds / c.dn;
    }
    wait 5;
    e delete();
}
