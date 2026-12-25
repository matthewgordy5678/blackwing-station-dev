"""tables -> colours.json: {material: {c: 3 colours (linear 0..1), on: channel bits, mask: picture name}} for the default skin; reads only"""
import re,json,sys,collections
from tables import table
T={'firebreak':['cc_c_t7_mp_firebreak_body1_skin1','cc_c_t7_mp_firebreak_head1_skin1'],'gunslinger':['cc_c_t7_mp_gunslinger_body1_skin1','cc_c_t7_mp_gunslinger_head1_skin1'],
   'hunter':['cc_c_t7_mp_hunter_body1_skin1','cc_c_t7_hunter_head1_skin1'],'nomad':['cc_c_t7_mp_nomad_body1_skin1'],'warrior':['cc_c_t7_mp_warrior_body1_skin1']}
words=lambda s:set(re.findall(r'[a-z]+',s))-set('i cc c t mp mpc m mask skin body head mtl mc hunter nomad gunslinger firebreak warrior view viewarm'.split())
z=open('core_specialists.zone','rb').read()
N=[m.group(1).decode() for m in re.finditer(rb'mc/([a-z0-9_$~.]+)\0',z)]; I=collections.defaultdict(list)
for i,n in enumerate(N): I[n].append(i)
out={}; masks={}
for who,tabs in T.items():
    for t in tabs:
        R=table(z,t); P=[((p&0xffffffffff)>>4,r) for r in R for p in (r['mat'] or [])]; score=collections.Counter()
        cand=[i for n,l in I.items() for i in l if who in n and 'skin' in n and n.endswith('_skin1')]
        ok=lambda i,r:0<=i<len(N) and who in N[i] and N[i].endswith('_skin1')
        for s in {p-i for p,_ in P for i in cand}:
            score[s]=sum((3 if r.get('mask') and words(r['mask'])&words(N[p-s]) else 1) for p,r in P if ok(p-s,r))
        top=score.most_common(3); print('\n',t,'parts',len(R),'pointers',len(P),'best',top)
        for p,r in P:
            s=next((s for s,_ in score.most_common(12) if ok(p-s,r) and r.get('mask') and words(r['mask'])&words(N[p-s])),None)
            s=top[0][0] if ok(p-top[0][0],r) and (s is None or words(N[p-top[0][0]])&words(r.get('mask') or '')) else s
            n=N[p-s] if s is not None else None; print('  ',r['on'],r['c'],n and n[9:],r.get('mask') or hex(r.get('mask_ptr') or 0), '' if s==top[0][0] else 'shift %s'%s)
            if n: out.setdefault(n,{'c':r['c'],'on':r['on'],'mask':r.get('mask'),'mask_ptr':r.get('mask_ptr')})
json.dump(out,open('colours.json','w'),indent=0); print(len(out))
