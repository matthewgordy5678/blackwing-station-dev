"""colour tints of BO3 materials straight from the game's zones (GrayWolf leaves the shared ones out). Type of a material = its techset; techset -> type is
learned from materials the Mod Tools lists know, and carried over by name from zone to zone. Reads only; writes tints.json here."""
import json,sys,collections,numpy as np,glob
sys.path.insert(0,'C:/BO7 Kronos/blackwing_bo7_prototype/tools')
import own_character as O
from slots import parse,INL
Z=('core_frontend','core_common','core_specialists')
def srgb(v): v=np.clip(v,0,1); return np.where(v<=.0031308,v*12.92,1.055*v**(1/2.4)-.055)
def main():
    B=O.Book(); stat=collections.Counter(); Q={}
    for zn in Z:
        mem,Q[zn]={},[]
        for n,t,S,h in parse(open(zn+'.zone','rb').read()):
            if not S or not any(x[1] for x in S): continue
            for k,(p,s,d) in enumerate(S):
                if d is not None:
                    q=next((x[0] for x in S[k+1:] if x[0]!=INL),None)
                    if q: mem[q]=d
            Q[zn].append((n,t,[d if d is not None else mem.get(p) for p,s,d in S]))
    kind={n:g['materialType'] for n,g in B.j['material'].items() if g.get('materialType')}
    for f in glob.glob('E:/zm_bo7_propmatch/gw/specialists_1225/bo3/models/*/*LOD0.materials.json'):
        for m in json.load(open(f))['materials']:
            if m.get('techset'): kind.setdefault(m['name'].lower(),m['techset'].split('#')[0].split('/')[-1])
    for turn in range(4):
        T={zn:collections.defaultdict(collections.Counter) for zn in Z}
        for zn in Z:
            for n,t,v in Q[zn]:
                if n in kind: T[zn][t][kind[n]]+=1
        new=0
        for zn in Z:
            for n,t,v in Q[zn]:
                if n not in kind and t in T[zn]:
                    k,c=T[zn][t].most_common(1)[0]
                    if c>=.8*sum(T[zn][t].values()): kind[n]=k; new+=1
        if not new: break
    out={}
    for zn in Z:
        for n,t,v in Q[zn]:
            k=kind.get(n)
            if not k: stat['type not known']+=1; continue
            if not k.startswith('lit') or k.startswith('lit_transition'): stat['other kind, left alone']+=1; continue
            d=v[4 if k.endswith('_cc') else 0]
            if d is None or len(d)<132: stat['no buffer']+=1; continue
            a=np.frombuffer(d[120:132],'<f4')
            if not np.isfinite(a).all() or a.min()<0 or a.max()>1.001: stat['odd value']+=1; continue
            r={'materialType':k,'colorTint':' '.join('%.6f'%x for x in srgb(a))+' 1'}
            if n in out and not np.allclose(*[np.array(q['colorTint'].split(),float) for q in (out[n],r)],atol=.01): stat['zones differ']+=1; out[n]['differ']=r['colorTint']; continue
            out.setdefault(n,r)
    ok=bad=0; W=[]
    for n,g in B.j['material'].items():
        if n in out and g.get('colorTint'):
            a,b=O.tint_of(g),O.tint_of(out[n]); a=a[0] if a else np.ones(3); b=b[0] if b else np.ones(3)
            if np.allclose(a,b,atol=4e-3): ok+=1
            else: bad+=1; W.append((n,g['materialType'],g['colorTint'],out[n]['colorTint']))
    print('tints',len(out),'known right',ok,'known wrong',bad,W[:6],dict(stat)); json.dump(out,open('tints.json','w'))
    for f in sorted(glob.glob('E:/zm_bo7_propmatch/gw/specialists_1225/bo3/models/*/*LOD0.materials.json')):
        N=[m['name'].lower() for m in json.load(open(f))['materials']]
        print(f[-60:-20],len(N),'have',sum(n in out for n in N),'differ',[n for n in N if 'differ' in out.get(n,{})],'missing',[(n[6:],kind.get(n)) for n in N if n not in out])
main()
