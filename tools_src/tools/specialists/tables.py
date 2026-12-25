"""BO3 customization tables (cc_*_skin1) out of the unpacked zones: part -> 3 colours (linear), channels that are on, mask picture name"""
import re,struct,json,sys
ZN=('core_frontend','core_common','core_specialists')
def table(z,name):
    i=z.find(name.encode()+b'\0')
    if i<0: return None
    N=struct.unpack_from('<I',z,i-16)[0]; e=i+len(name)+1
    if not 0<N<60: return None
    def good(a): return all(z[a+312*k+8:a+312*k+16]==b'\xff'*8 and 0<struct.unpack_from('<I',z,a+312*k)[0]<9 and struct.unpack_from('<I',z,a+312*k+16)[0]<8 for k in range(N))
    a=next((x for x in range(e,e+40) if good(x)),None)
    if a is None: return None
    R=[]
    for k in range(N):
        q=a+312*k; nb,_,_2,on=struct.unpack_from('<QQQ',z,q)[0],0,0,struct.unpack_from('<I',z,q+16)[0]
        c=[tuple(z[q+68+72*j:q+72+72*j][:3]) for j in range(3)]
        R.append({'n':nb,'on':on,'c':c})
    at=a+312*N; img=None
    for r in R:                                              # after the list, for every part: its material(s), its mask picture (inline the first time)
        M=[]; 
        for tries in range(12000):
            p,q=struct.unpack_from('<QQ',z,at)
            if p>>60==5 and p&0xfffffffffff<1<<32 and (q>>60==5 or q in(0,2**64-1)) : break
            at+=1
        else: r['mat']=None; continue
        r['mat']=[struct.unpack_from('<Q',z,at+8*j)[0] for j in range(r['n'])]; at+=8*r['n']
        q=struct.unpack_from('<Q',z,at)[0]; r['mask_ptr']=q; at+=8
        r["at"]=at-8
        if q==2**64-1:
            m=re.compile(rb'(i_[a-z0-9_]{6,})\0').search(z,at,at+600); r['mask']=m and m.group(1).decode(); at=m.end() if m else at
    return R
if __name__=='__main__':
    Z={n:open(n+'.zone','rb').read() for n in ZN}
    for who in sys.argv[1:]:
        for zn in ZN:
            R=table(Z[zn],who); print('\n',who,zn,R and len(R))
            for r in R or []: print('  ',r['n'],r['on'],r['c'],[hex(x&0xffffffffff) for x in r['mat'] or []],r.get('mask') or hex(r.get('mask_ptr') or 0))
