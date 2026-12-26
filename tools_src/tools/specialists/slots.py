import re,struct,sys,collections,numpy as np
sys.path.insert(0,'C:/BO7 Kronos/blackwing_bo7_prototype/tools')
import own_character as O
INL=0xffffffffffffffff
def parse(z):
    """every material of an unpacked BO3 zone in stream order -> name, techset pointer, [(pointer, size, inline data or None)]"""
    for m in re.finditer(rb'mc/([a-z0-9_$~.]+)\0',z):
        i=m.start(); e=m.end(); at=e+40; S=[]
        for k in range(8):
            if at+72>len(z): break
            p,n,d=struct.unpack_from('<QQQ',z,at)
            if n>4096 or (n and p==0): S=None; break
            at+=72; data=None
            if p==INL: data=z[at:at+n]; at+=n
            S.append((p,n,data))
        yield m.group(1).decode(),struct.unpack_from('<Q',z,i-40)[0],S,z[i-300:i]
if __name__=='__main__':
    z=open(sys.argv[1]+'.zone','rb').read(); B=O.Book(); mem={}; ok=collections.Counter(); tech=collections.defaultdict(collections.Counter); bad=[]
    for n,t,S,h in parse(z):
        g=B.j['material'].get(n)
        if S is None: ok['unreadable known' if g else 'unreadable']+=1; continue
        for k,(p,s,d) in enumerate(S):                       # the address of an inline buffer = what the next slots of the same material point to
            if d is not None:
                q=next((x[0] for x in S[k+1:] if x[0]!=INL),None)
                mem[q]=d if q else None
        val=[d if d is not None else mem.get(p) for p,s,d in S]
        if not g: ok['unknown']+=1; continue
        tech[t][g['materialType']]+=1
        T=O.tint_of(g); v=T[0] if T else np.ones(3)
        got=[None if d is None or len(d)<132 else np.frombuffer(d[120:132],'<f4') for d in val]
        hit=[k for k,x in enumerate(got) if x is not None and np.allclose(x,v,atol=3e-3)]
        ok[('hit' if hit else 'MISS',g['materialType'].endswith('_cc'),tuple(hit[:1]))]+=1
        if not hit and len(bad)<8: bad.append((n,g['materialType'],v.round(3),[x if x is None else x.round(3).tolist() for x in got],[hex(s[0]) for s in S]))
    for k,v in ok.most_common(): print(v,k)
    for b in bad: print(b)
    print(len(tech),[dict(x) for x in list(tech.values())[:12]])
