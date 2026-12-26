"""script_walk.py: lets the zombies of our own maps walk with BO7's own brain, when the map has a walk net (walknet.py, netpack.py). Files only, never played (12-24).

  py -3.12 -B script_walk.py <zm_blackwing_own_maps.gsc, only read> <new file>

The script asks BO7 itself whether the net is there: no net, the store key bw_en = 0, or the first zombies stand still, and everything is as before ("walk 3").
A zombie without a way (a lift, a ledge, an island of the net) is carried by walk 3 for some seconds and then let go again. Rising out of the ground and the
windows stay as they are. Closed doors and machines are obstacles in the net. After the released map "Nuketown Zombies" (credit: map porter), own code."""
import re
import sys

MARK = "// ZOMBIE-NET 12-24 (claude_2)"
CODE = MARK + ''': BO7's own zombie brain on our own maps
bw_nw_init()
{
    level.bw_nw_on = undefined;
    level.bw_nw_ok = level.bw_kia_z;
    level.bw_nw_bad = level.bw_kia_z;
    level.bw_nw_ca = level.bw_kia_z;
    if (isdefined(level.bw_m_native) || getdvar(@"bw_en", "") == "0" || getdvar(@"bw_nz_ai", "") == "0" || !isdefined(level.bw_a_p) || level.bw_a_p.size < 8)
    {
        return;
    }
    level.bw_nw_n = level.bw_kia_z;
    level.bw_nw_h = level.bw_kia_z;
    level.bw_nw_st = int(level.bw_a_p.size / 32) + 1;
    for (level.bw_nw_i = level.bw_kia_z; level.bw_nw_i < level.bw_a_p.size; level.bw_nw_i = level.bw_nw_i + level.bw_nw_st)
    {
        level.bw_nw_n++;
        if (bw_nw_near(level.bw_a_p[level.bw_nw_i], 64))
        {
            level.bw_nw_h++;
        }
    }
    if (level.bw_nw_h * 10 >= level.bw_nw_n * 8)
    {
        level.bw_nw_on = 1;
    }
    bw_x_say("k_en", "walk net of this map: " + level.bw_nw_h + " of " + level.bw_nw_n + " places");
}

// is place p on the walk net -> 1; the place on the net is level.bw_nw_q
bw_nw_near(p, far)
{
    level.bw_nw_q = getclosestpointonnavmesh(p);
    if (isdefined(level.bw_nw_q) && distance(level.bw_nw_q, p) < far)
    {
        return 1;
    }
    return level.bw_kia_z;
}

// self = a zombie that came in; from here on BO7 moves it
bw_nw_run()
{
    self endon("death");
    self.bw_a_kd = 3;
    self.bw_nw_c = undefined;
    self.bw_x_ri = undefined;
    self.bw_x_ht = undefined;
    self.bw_x_w = undefined;
    self unlink();
    if (isdefined(self.bw_wk_e) && isdefined(self.bw_wk_lk))
    {
        self.bw_wk_e unlink();
        self.bw_wk_lk = undefined;
    }
    if (isdefined(self.bw_a_mv))
    {
        self.bw_a_mv delete();
        self.bw_a_mv = undefined;
    }
    if (bw_nw_near(self.origin, 64))
    {
        self setorigin(level.bw_nw_q);
    }
    if (!isdefined(self.bw_nw_k))
    {
        self.bw_nw_k = level.bw_kia_z;
    }
    self val::set("bw_en", "allow_unreachable_attack", level.bw_kia_z);   // BO7's zombies throw when they find no way; BO3's never do
    self.bw_nw_s = "";
    self.bw_nw_p = self.origin;
    self.bw_nw_g = self.origin;
    self.bw_nw_t = gettime();
    while (true)
    {
        bw_nw_speed(self);
        wait 0.5;
        if (!isdefined(level.bw_nw_on))
        {
            bw_nw_carry(self, 99999999);
            return;
        }
        bw_kib_nearest(self.origin);
        if (!isdefined(level.bw_kib_np))
        {
            self.bw_nw_t = gettime();
            continue;
        }
        self.favoriteenemy = level.bw_kib_np;
        bw_nw_step(self);
        if (level.bw_kib_nd < 110 || distance(self.origin, self.bw_nw_p) > 40)
        {
            if (!isdefined(self.bw_nw_m) && distance(self.origin, self.bw_nw_p) > 40)
            {
                self.bw_nw_m = 1;
                level.bw_nw_ok++;
                if (level.bw_nw_ok == 1)
                {
                    self val::set("bw_en", "allow_unreachable_attack", level.bw_kia_z);
                    bw_x_say("k_en2", "zombies walk with BO7's own brain on the walk net");
                }
            }
            if (distance(self.origin, self.bw_nw_g) > 300)
            {
                self.bw_nw_k = level.bw_kia_z;
            }
            self.bw_nw_p = self.origin;
            self.bw_nw_t = gettime();
        }
        else if (gettime() - self.bw_nw_t > 4000)
        {
            if (!isdefined(self.bw_nw_m))
            {
                level.bw_nw_bad++;
                if (level.bw_nw_bad > 3 && level.bw_nw_ok < 1)
                {
                    level.bw_nw_on = undefined;
                    bw_x_say("k_en2", "BO7's own brain does not walk here: our script moves the zombies");
                }
            }
            if (self.bw_nw_k < 5)
            {
                self.bw_nw_k++;
            }
            if (bw_nw_carry(self, 5000 * self.bw_nw_k))
            {
                return;
            }
            self.bw_nw_t = gettime();
        }
    }
}

// e = a zombie without a way: walk 3 takes it for ms -> 1; without a walk point near it: 0
bw_nw_carry(e, ms)
{
    level.bw_nw_b = undefined;
    level.bw_nw_d = 500;
    for (level.bw_nw_j = level.bw_kia_z; level.bw_nw_j < level.bw_a_p.size; level.bw_nw_j++)
    {
        level.bw_nw_e = distance(level.bw_a_p[level.bw_nw_j], e.origin);
        if (level.bw_nw_e < level.bw_nw_d && isdefined(level.bw_a_dx) && isdefined(level.bw_a_dx[level.bw_nw_j]))
        {
            level.bw_nw_d = level.bw_nw_e;
            level.bw_nw_b = level.bw_nw_j;
        }
    }
    if (!isdefined(level.bw_nw_b))
    {
        return level.bw_kia_z;
    }
    level.bw_nw_ca++;
    if (level.bw_nw_ca == 1 || level.bw_nw_ca == 20)
    {
        bw_x_say("k_en3", "zombies carried over a place without a way: " + level.bw_nw_ca + ", the last one at " + e.origin);
    }
    e.bw_a_i = level.bw_nw_b;
    e.bw_nw_c = gettime() + ms;
    e.bw_a_kd = 1;
    e thread bw_a_zom();
    return 1;
}

// is the carried zombie self free to go again -> 1
bw_nw_free()
{
    if (gettime() > self.bw_nw_c && isdefined(level.bw_nw_on) && bw_nw_near(self.origin, 24))
    {
        return 1;
    }
    return level.bw_kia_z;
}

// e's walk point goes along (the rule for zombies left far behind asks for it)
bw_nw_step(e)
{
    if (!isdefined(e.bw_a_i) || !isdefined(level.bw_a_p[e.bw_a_i]))
    {
        return;
    }
    level.bw_nw_d = distance(level.bw_a_p[e.bw_a_i], e.origin);
    level.bw_nw_b = e.bw_a_i;
    foreach (w in level.bw_a_l[e.bw_a_i])
    {
        level.bw_nw_e = distance(level.bw_a_p[w], e.origin);
        if (level.bw_nw_e < level.bw_nw_d)
        {
            level.bw_nw_d = level.bw_nw_e;
            level.bw_nw_b = w;
        }
    }
    e.bw_a_i = level.bw_nw_b;
}

// BO3's walk, run or sprint of this zombie, with BO7's own moves for it
bw_nw_speed(e)
{
    level.bw_nw_x = "walk";
    if (isdefined(e.bw_z3_c) && e.bw_z3_c == 2)
    {
        level.bw_nw_x = "run";
    }
    if (isdefined(e.bw_z3_ls) || (isdefined(e.bw_z3_c) && e.bw_z3_c == 3))
    {
        level.bw_nw_x = "sprint";
    }
    if (e.bw_nw_s != level.bw_nw_x && utility::issharedfuncdefined(#"zombie_utils", #"setmovespeed"))
    {
        e.bw_nw_s = level.bw_nw_x;
        e utility::callsharedfunc(#"zombie_utils", #"setmovespeed", level.bw_nw_x, "bw_en", 100);
    }
}

// the shut door level.bw_kib_e: nobody walks through it; bw_kib_open1 takes it away
bw_nw_door()
{
    level.bw_nw_v = (level.bw_kib_ax * level.bw_kib_w / 2 + level.bw_kib_ay * 24, level.bw_kib_ay * level.bw_kib_w / 2 + level.bw_kib_ax * 24, 36);
    level.bw_kib_e.bw_kib_no = createnavobstaclebybounds(level.bw_kib_e.origin + (level.bw_kia_z, level.bw_kia_z, 34), level.bw_nw_v, (level.bw_kia_z, level.bw_kia_z, level.bw_kia_z));
}

'''
IF = "    if (isdefined(level.bw_nw_on))\n    {\n        %s;\n    }\n"
# (text that has to be there exactly once, what it becomes)
HOOKS = [
    ("    bw_m_walk();\n    bw_kib_build();\n", "    bw_m_walk();\n    bw_nw_init();   // ZOMBIE-NET\n    bw_kib_build();\n"),
    ("        level.bw_kib_bn = level.bw_kia_z;\n    }\n    for (level.bw_kib_i = level.bw_kia_z; level.bw_kib_i < level.bw_kib_bn; level.bw_kib_i++)\n",
     "        level.bw_kib_bn = level.bw_kia_z;\n    }\n" + IF % "bw_nw_door()" + "    for (level.bw_kib_i = level.bw_kia_z; level.bw_kib_i < level.bw_kib_bn; level.bw_kib_i++)\n"),
    ("    if (isdefined(level.bw_m_native))\n    {\n        bw_nz_mach();\n", "    if (isdefined(level.bw_m_native) || isdefined(level.bw_nw_on))\n    {\n        bw_nz_mach();\n"),
    ("    while (isalive(self))\n    {\n        self.bw_a_pp = self bw_a_pn();\n",
     "    if (isdefined(level.bw_nw_on) && self.bw_a_kd == 1 && !isdefined(self.bw_nw_c))\n    {\n        self thread bw_nw_run();   // ZOMBIE-NET: it is in, BO7 moves it from here\n        return;\n    }\n"
     "    while (isalive(self))\n    {\n        if (isdefined(self.bw_nw_c) && self bw_nw_free())\n        {\n            self thread bw_nw_run();\n            return;\n        }\n        self.bw_a_pp = self bw_a_pn();\n"),
    ("    if ((isdefined(self.bw_y_ash) || isdefined(level.bw_m_native)) && isdefined(self.origin))\n",
     "    if ((isdefined(self.bw_y_ash) || isdefined(level.bw_m_native) || isdefined(level.bw_nw_on)) && isdefined(self.origin))\n"),
]
PLACE = "// can way point i be used for a new zombie: nobody sees it and nobody is near -> 1\nbw_nz_hid(i)\n"


def has(text):
    return MARK in text


def change(text):
    """-> (script with the new walk, None) or (the same script, the reason why not). A script that has it already stays as it is"""
    if has(text):
        return text, None
    crlf = "\r\n" in text
    t = text.replace("\r\n", "\n")
    if re.search(r"\bbw_(?:en|nw)_", t):
        return text, "the script uses names that start with bw_nw_ already"
    for old, _new in HOOKS + [(PLACE, "")]:
        n = t.count(old)
        if n != 1:
            return text, "a place of the script looks different (%d times): %s" % (n, old.strip().split("\n")[0][:90])
    for old, new in HOOKS:
        t = t.replace(old, new)
    t = t.replace(PLACE, CODE + PLACE)
    return t.replace("\n", "\r\n") if crlf else t, None


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    with open(sys.argv[1], encoding="utf-8", newline="") as _f:
        _new, _why = change(_f.read())
    if _why:
        sys.exit("not changed: " + _why)
    with open(sys.argv[2], "x", encoding="utf-8", newline="") as _f:
        _f.write(_new)
    print("written", sys.argv[2])
