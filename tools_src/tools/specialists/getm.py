import sys,json
sys.path.insert(0,'C:/BO7 Kronos/blackwing_bo7_prototype/tools')
import bo3_fetch
s=bo3_fetch.Source(); 
q=s.rows('graywolf_find_assets',kinds=['image'],contains=['cc_c_t7_mp_hunter_body1','cc_c_t7_mp_hunterview','cc_c_t7_mp_gunslinger_body1','cc_c_t7_mp_reaper_body1','cc_c_t7_mp_firebreak_body1','c_t7_nomad_body1','c_t7_nomad_pants_m','t7_assassin','cc_c_t7'])
import re
want=sorted({i['name'] for i in q if re.search(r'(_m1?|_mask|_red_m)$',i['name'])}); print(len(want),[n for n in want if 'assassin' in n][:10])
z={}
for i in q:
    if i['name'] in want and i['zone'].startswith('zone\\core'): z.setdefault(i['name'],i['zone'])
print(len(z))
r=s.call('graywolf_export',zones=sorted({v.split('\\')[-1][:-3] for v in z.values()}),assets=['image:'+n for n in z],out_name='specialists_1225_masks',wait=True)
print(r['files'],r['failures'][:3],r['seconds'],r['out']); s.close()
