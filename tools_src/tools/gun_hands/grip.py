"""grip.py: the pose of BO3's hands read back out of a finished view model (view.cast). Every baked hand point is found again by its picture place (uv) on the hands
at rest; both hands share one picture, so each hanging-together piece is tried as left and as right (a mirrored piece cannot fit). Then all bones are solved together
from BO3's own skin weights. pose(path) -> {bone: 4x4 world in inches, WIDE taken out}, {bone: middle fault in inches}"""
import sys, os, functools; H=os.path.dirname(os.path.abspath(__file__)); sys.path[:0]=[H,H+'/../../tools']
import numpy as np, bo3_view_pose as V, custom_ff_core as C
from scipy.spatial import cKDTree
from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import connected_components
B3='E:/zm_bo7_propmatch/gw/bo3_models/bo3/models/c_zom_der_dempsey_viewhands'; WIDE=1.16
def side(n): return 'l' if n.endswith('_le') or '_le_' in n else 'r' if n.endswith('_ri') or '_ri_' in n else '-'
@functools.lru_cache(None)
def rest():
    b,m=V.lighter(B3,1); W=[w.copy() for w in V.posed(b,{},0)]
    for w in W: w[:3,3]/=2.54
    P,U,S=[],[],[]; n0=len(b)
    for x in m:
        p=np.reshape(x['vp'],(-1,3))/2.54; n=len(p); k=len(np.ravel(x['wb']))//n; s=np.zeros((n,n0))
        for j in range(k): np.add.at(s,(np.arange(n),np.reshape(x['wb'],(n,k))[:,j].astype(int)),np.reshape(x['wv'],(n,k))[:,j])
        P.append(p);U.append(np.reshape(x['u0'],(-1,2)));S.append(s/np.maximum(s.sum(1,keepdims=True),1e-9))
    P,U,S=map(np.concatenate,(P,U,S)); L=np.array([side(x[0])=='l' for x in b]); return b,W,P,U,S,S[:,L].sum(1)>.5
def ishand(m): return 'dempsey' in (m or '') or 'viewarm' in (m or '') or 'viewhand' in (m or '')
def kab(A,B,w=None):
    w=np.ones(len(A)) if w is None else w; w=w/w.sum(); a,b=w@A,w@B; u,_,vt=np.linalg.svd(((A-a)*w[:,None]).T@(B-b)); R=vt.T@np.diag([1,1,np.sign(np.linalg.det(vt.T@u.T))])@u.T
    return R,b-R@a
def pose(path,wide=WIDE):
    b,W,P,U,S,left=rest(); h=[m for m in C.read_cast(path)['meshes'] if ishand(m['m'])]
    if not h: return None,None
    p,u,f,n=[],[],[],0
    for m in h:
        q=np.reshape(m['vp'],(-1,3)).astype(float); p.append(q);u.append(np.reshape(m['u0'],(-1,2)));f.append(np.reshape(m['f'],(-1,3)).astype(int)+n);n+=len(q)
    p,u,f=map(np.concatenate,(p,u,f)); p=p/(1,wide,wide)
    _,w=np.unique(np.round(p,3),axis=0,return_inverse=True); w=np.ravel(w); g=w[f]; N=w.max()+1
    _,l=connected_components(coo_matrix((np.ones(len(g)*2),(np.r_[g[:,0],g[:,1]],np.r_[g[:,1],g[:,2]])),(N,N)),False); lab=l[w]
    I=np.full(n,-1); K=[]
    for q in (np.flatnonzero(left),np.flatnonzero(~left)): d,i=cKDTree(U[q]).query(u); K.append((q[i],d<2e-4))
    for c in np.unique(lab):
        s=np.flatnonzero(lab==c); best=None
        for kk,oo in K:
            k,ok=kk[s],oo[s]
            if ok.sum()<6: continue
            d0=S[k].argmax(1); e=[]
            for z in np.unique(d0[ok]):
                t=ok&(d0==z)
                if t.sum()>=6: R,o=kab(P[k[t]],p[s[t]]); e.append((np.linalg.norm(P[k[t]]@R.T+o-p[s[t]],axis=1).mean(),t.sum()))
            if e:
                e=np.average([x[0] for x in e],weights=[x[1] for x in e])
                if best is None or e<best[0]: best=(e,k,ok)
        if best: I[s]=np.where(best[2],best[1],-1)
    k=np.flatnonzero(I>=0); d0=S[I[k]].argmax(1); o=np.argsort(-S[I[k]].max(1),kind='stable'); c=np.zeros(len(b),int); keep=[]
    for j in o:                               # at most 45 points for each bone: enough for a rigid move, and quick
        if c[d0[j]]<45: c[d0[j]]+=1; keep.append(j)
    k=k[np.sort(keep)]; X,T,Y=P[I[k]],S[I[k]],p[k]; use=[j for j in range(len(b)) if T[:,j].sum()>2]; M={}
    for j in use: M[j]=kab(X,Y,np.maximum(T[:,j],1e-9)**4)
    Q=np.stack([X@M[j][0].T+M[j][1] for j in use],1); tw=T[:,use]
    for _ in range(25):                       # each bone gets what the others leave over
        for a,j in enumerate(use):
            r=Y-(Q*tw[...,None]).sum(1); s=tw[:,a]>.05
            if s.sum()<5: continue
            M[j]=kab(X[s],Q[s,a]+r[s],tw[s,a]**2); Q[:,a]=X@M[j][0].T+M[j][1]
    r=np.linalg.norm(Y-(Q*tw[...,None]).sum(1),axis=1); out,err={},{}
    for a,j in enumerate(use):
        m=np.eye(4);m[:3,:3],m[:3,3]=M[j]; out[b[j][0]]=m@W[j]; err[b[j][0]]=round(float(np.median(r[tw[:,a]>.3])) if (tw[:,a]>.3).any() else 9,3)
    return out,err
if __name__=='__main__':
    import time
    for k in sys.argv[1:]:
        t=time.time(); o,e=pose('E:/zm_bo7_custom_ff/_own_guns/guns/%s/view.cast'%k)
        print(k,round(time.time()-t,1),'s',len(o),'worst',sorted(((v,n) for n,v in e.items()),reverse=True)[:4]); print({n:o[n][:3,3].round(1).tolist() for n in o if n.startswith(('j_wrist_','j_elbow_','j_index_','j_thumb_')) and 'bulge' not in n})
