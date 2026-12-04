"""v49: fine look at the flat places of Ashes for the real Kino lobby: heights every 64 units + pictures from above and from the ground; which hidden block is solid?"""
import re,os
s=open(r'D:/zm_bo7_work/runtime_poc/camo_test/v48_lobby/zm_blackwing_camotest.gsc',encoding='utf-8').read(); N=chr(10)
P=[(8079,2011,766),(10319,-6469,513),(22959,91,317),(14639,-5029,524),(11439,-6629,514),(9199,2171,779),(6319,-4389,256),(23599,-549,324)]
a=s.index('    bw_ct_perf("empty");'); b=s.index('bw_r_build()\n{')
z=lambda q:'level.bw_ct_z - %d'%-q if q<0 else str(q)
m='    level.bw_p_lst = getentarray("script_brushmodel", "classname");\n    level.bw_n_src = bw_p_size(32, 85);\n    level.bw_n_h = level.bw_n_src getboundshalfsize();\n    level.bw_n_m = level.bw_n_src getboundsmidpoint();\n    if (distance(level.bw_n_m, level.bw_n_src.origin) < distance(level.bw_n_m, (level.bw_ct_z, level.bw_ct_z, level.bw_ct_z)))\n    {\n        level.bw_n_m = level.bw_n_m - level.bw_n_src.origin;\n    }\n'
for k in range(1,4): m+='    bw_v_hide(%d);\n'%k
for i,p in enumerate(P): m+='    bw_v_place(%d, %s, %s, %d);\n'%(i+1,z(p[0]),z(p[1]),p[2])
m+='    bw_ct_out("st", "DONE");\n}\n\n'
m+='''bw_v_hide(k)
{
    bw_n_blk(900, 400, 1);
    level.bw_v_b = level.bw_ct_made[level.bw_ct_made.size - 1];
    level.bw_v_c = "seen";
    if (k == 2)
    {
        level.bw_v_b hide();
        level.bw_v_b solid();
        level.bw_v_c = "hide then solid";
    }
    if (k == 3)
    {
        level.bw_v_b hidefromplayer(level.bw_ct_p);
        level.bw_v_c = "hidefromplayer";
    }
    wait 0.5;
    bw_n_push("hide" + k, 780, 400, level.bw_ct_z);
    bw_ct_out("hideres" + k, "SHOW block " + level.bw_v_c + " player at " + int(level.bw_ct_p.origin[level.bw_ct_z] - level.bw_n_o[level.bw_ct_z]) + " block at 900");
    wait 3;
    level.bw_v_b delete();
}

bw_v_place(k, x, y, h)
{
    level.bw_n_o = (x, y, h);
    level.bw_ct_p setorigin(level.bw_n_o + (600, 450, 60));
    wait 4;
    for (level.bw_v_j = level.bw_ct_z; level.bw_v_j < 18; level.bw_v_j++)
    {
        level.bw_v_t = "";
        for (level.bw_v_i = level.bw_ct_z; level.bw_v_i < 24; level.bw_v_i++)
        {
            level.bw_v_q = level.bw_n_o + (level.bw_v_i * 64, level.bw_v_j * 64, level.bw_ct_z);
            level.bw_v_h = trace::ray_trace(level.bw_v_q + (level.bw_ct_z, level.bw_ct_z, 900), level.bw_v_q - (level.bw_ct_z, level.bw_ct_z, 400), level.players, level.bw_n_wc);
            level.bw_v_c = ".";
            if (isdefined(level.bw_v_h) && level.bw_v_h["fraction"] < 1)
            {
                level.bw_v_c = "" + int(level.bw_v_h["position"][2] - h);
                level.bw_v_g = getclosestpointonnavmesh(level.bw_v_h["position"]);
                if (!isdefined(level.bw_v_g) || distance(level.bw_v_g, level.bw_v_h["position"]) > 30)
                {
                    level.bw_v_c = level.bw_v_c + "x";
                }
            }
            level.bw_v_t = level.bw_v_t + level.bw_v_c + " ";
        }
        nengine_store_set("blackwing_camotest_out", "pl_" + k + "_" + level.bw_v_j, level.bw_v_t);
        waitframe();
    }
    bw_n_view("place" + k + "_up", 600, 450, level.bw_ct_z, 900);
    bw_n_view("place" + k, 600, 450, level.bw_ct_z, 4);
}

'''
s=s[:a]+'    level.bw_n_wc = trace::create_world_contents();\n'+m+s[b:]
s=s.replace('level.bw_ct_p setplayerangles((up * 0.06, yaw','level.bw_ct_p setplayerangles((up > 600 ? 80 : up * 0.06, yaw').replace('v48 REAL Kino lobby','v49 places')
if 'common/trace' not in s.replace(chr(92),'/'): s=s.replace('#using scripts'+chr(92)+'common'+chr(92)+'utility;','#using scripts'+chr(92)+'common'+chr(92)+'utility;'+N+'#using scripts'+chr(92)+'common'+chr(92)+'trace;',1)
d=r'D:/zm_bo7_work/runtime_poc/camo_test/v49_places'; os.makedirs(d,exist_ok=True); open(d+'/zm_blackwing_camotest.gsc','w',encoding='utf-8',newline=N).write(s)
