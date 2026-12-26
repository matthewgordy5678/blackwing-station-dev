import sys,json,re
sys.path.insert(0,'C:/BO7 Kronos/blackwing_bo7_prototype/tools')
import bo3_fetch
C=json.load(open('colours.json'))
if 'mtl_c_t7_nomad_body3_chest_pouch_skin1' in C: C['mtl_c_t7_nomad_body1_pouch_med_skin1']=C.pop('mtl_c_t7_nomad_body3_chest_pouch_skin1')
s=bo3_fetch.Source()
q=s.rows('graywolf_find_assets',kinds=['image'],contains=['cc_c_t7_mp_','c_t7_channel','c_t7_hunter_head1','c_t7_nomad_body1','cc_c_t7_hunter'])
Z={}
for i in q: Z.setdefault(i['name'],i['zone'])
for n,r in C.items():
    if r['mask'] in Z: continue
    who,part=re.match(r'mtl_c_t7_(\w+?)_((?:body|head)1.*)_skin1$',n).groups() if re.match(r'mtl_c_t7_(\w+?)_((?:body|head)1.*)_skin1$',n) else (None,None)
    g=[f'i_cc_c_t7_mp_{who}_{part}{e}' for e in ('_m1','_m','','_mask')]+[f'i_c_t7_{who}_{part}{e}' for e in ('_m1','_m')]
    r['mask']=next((x for x in g if x in Z),None)
    if 'warrior' not in n: print(n[9:],r['on'],r['c'],hex(r['mask_ptr'] or 0),'->',r['mask'])
json.dump(C,open('colours.json','w'),indent=0)
W=sorted({r['mask'] for n,r in C.items() if r['mask'] and 'warrior' not in n}); 
r=s.call('graywolf_export',zones=['core_specialists','core_common','core_frontend'],assets=['image:'+n for n in W],out_name='specialists_1225_masks2',wait=True); print(len(W),r['files'],r['failures'][:3],r['seconds'])
print([n for n in Z if 'channel' in n]); s.close()
