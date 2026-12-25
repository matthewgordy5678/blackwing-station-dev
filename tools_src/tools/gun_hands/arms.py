"""arms.py: the real BO7 operator's arms (playable body) put into a grip. arms(pose of BO3's hands) -> [(places inches, uv, faces, picture file)]"""
import json,functools,numpy as np
from grip import V,rest
AM='E:/zm_bo7_propmatch/gw/bodyskin_ody_c_sat_usa_pl_amber_proto/bo7/models/body_c_sat_usa_pl_amber_proto'
FI=('thumb','index','mid','ring','pinky')
def ns(b,W):
    o={}
    for x,w in zip(b,W): w=w.copy(); w[:3,3]/=2.54; o[x[0]]=w
    return o
NRM={}                                     # the normals of every piece, for the packs
@functools.lru_cache(None)
def body(keep=1):
    b,m=V.lighter(AM,keep); W=ns(b,V.posed(b,{},0)); par={x[0]:(b[x[1]][0] if x[1] is not None and 0<=x[1]<len(b) else None) for x in b}; out=[]
    J=json.load(open(AM+'/'+AM.split('/')[-1]+'_LOD0.materials.json')); J=J.get('materials',J); pic={j['name']:AM+'/'+j['albedo']['path'] for j in J if j.get('albedo')}
    want=lambda n: any(k in n for k in ('shoulder','elbow_','wrist','index_','_mid_','metamid','ring_','pinky_','thumb_'))
    ok=np.array([want(x[0]) for x in b])
    for x in m:
        p=np.reshape(x['vp'],(-1,3))/2.54; n=len(p); k=len(np.ravel(x['wb']))//n; wb=np.reshape(x['wb'],(n,k)).astype(int); wv=np.reshape(x['wv'],(n,k)).astype(float); f=np.reshape(x['f'],(-1,3)).astype(int)
        s=(wv*ok[wb]).sum(1); f=f[(s[f]>.6).all(1)]
        if len(f): out.append((p,np.reshape(x['u0'],(-1,2)),f,wb,wv,pic.get(x['m']),x['m'])); NRM[keep,len(out)-1]=np.reshape(x['vn'],(-1,3))
    return [x[0] for x in b],W,par,out
def palm(D,s):
    g=lambda n:D[n%s][:3,3]; x=g('j_mid_%s_1')-g('j_wrist_%s'); x=x/np.linalg.norm(x); y=g('j_index_%s_1')-g('j_pinky_%s_1'); y=y-x*(x@y); y/=np.linalg.norm(y); return np.stack([x,y,np.cross(x,y)],1)
def turn(a,b):
    a,b=a/np.linalg.norm(a),b/np.linalg.norm(b); v=np.cross(a,b); c=a@b
    if c<-.9999: return np.diag([-1.,-1,1])
    K=np.array([[0,-v[2],v[1]],[v[2],0,-v[0]],[-v[1],v[0],0]]); return np.eye(3)+K+K@K/(1+c)
def solve(G,s):
    """G = BO3 pose -> new world of the BO7 bones of side s ('ri'/'le')"""
    n7,R,par,_=body(); r3=dict(zip([x[0] for x in rest()[0]],rest()[1])); D=np.diag([-1.,-1,1]) if s=='ri' else np.eye(3); P={}
    w='j_wrist_'+s; Rw=G[w][:3,:3]@r3[w][:3,:3].T@palm(r3,s)@palm(R,s).T@R[w][:3,:3]; loc=lambda n,p:np.linalg.inv(R[p])@R[n]
    kn=[f'j_{f}_{s}_1' for f in FI[1:]]; at=np.mean([G[k][:3,3] for k in kn if k in G],0)-np.mean([Rw@loc(k,w)[:3,3] for k in kn if k in G],0)
    M=np.eye(4);M[:3,:3],M[:3,3]=Rw,at; P[w]=M
    for f in FI:
        up=w
        for i in (1,2,3):
            n=f'j_{f}_{s}_{i}'; m=P[up]@loc(n,up)
            if n in G: m[:3,:3]=G[n][:3,:3]@D
            P[n]=m; up=n
    limb(P,s); return P
def limb(P,s):
    """forearm and upper arm from the wrist to a natural shoulder beside and below the eye: no cut-off arm in the picture"""
    _,R,_,_=body(); w,e,a='j_wrist_'+s,'j_elbow_'+s,'j_shoulder_'+s; Rw,at=P[w][:3,:3],P[w][:3,3]; sg=-1 if s=='ri' else 1
    L1=np.linalg.norm(R[e][:3,3]-R[a][:3,3]); L2=np.linalg.norm(R[w][:3,3]-R[e][:3,3]); S=np.array([-5.,sg*7.5,-10.]); d=at-S; D=np.linalg.norm(d); u=d/D
    if D>.985*(L1+L2): S=at-u*.985*(L1+L2); D=.985*(L1+L2)                                   # a long reach: the shoulder comes along
    q=Rw@R[w][:3,:3].T; back=q@(R[e][:3,3]-R[w][:3,3]); pole=back/np.linalg.norm(back)*.5+np.array([0,sg*.45,-1.]); pole=pole-u*(pole@u); pole/=np.linalg.norm(pole)
    D=max(D,abs(L1-L2)+.5); x=(L1*L1+D*D-L2*L2)/(2*D); E=S+u*x+pole*np.sqrt(max(L1*L1-x*x,0))
    def put(n,at_,to,b,base):
        T=turn(base@(R[b][:3,3]-R[n][:3,3]),to-at_)@base; m=np.eye(4);m[:3,:3]=T@R[n][:3,:3];m[:3,3]=at_; return m
    P[e]=put(e,E,at,w,q); P[a]=put(a,S,E,e,P[e][:3,:3]@R[e][:3,:3].T)
    # half of the wrist's turn goes into the forearm, so the skin does not wring
    t='j_wristfronttwist1_'+s
    if t in R:
        m=P[e]@np.linalg.inv(R[e])@R[t]; ax=(at-E)/np.linalg.norm(at-E); A,B=P[e][:3,:3]@R[e][:3,:3].T,q; v=A.T@B; y=A.T@ax; o=np.cross(y,[0,0,1.]); o/=np.linalg.norm(o); r=v@o; r=r-y*(r@y); th=np.arctan2(np.cross(o,r)@y,o@r)*.5
        K=np.array([[0,-ax[2],ax[1]],[ax[2],0,-ax[0]],[-ax[1],ax[0],0]]); m[:3,:3]=(np.eye(3)+np.sin(th)*K+(1-np.cos(th))*K@K)@m[:3,:3]; P[t]=m
def arms(G,sides=('ri','le'),P=None,keep=1,more=None):
    n7,R,par,_=body(); ms=body(keep)[3]; P=dict(P or {})
    for s in sides:
        if G and 'j_wrist_'+s in G: P.update(solve(G,s))
    for s in sides:
        if 'j_shoulder_'+s in P:
            for n in n7:
                if n.endswith('_'+s) and ('clavicle' in n or 'collar' in n): P[n]=P['j_shoulder_'+s]@np.linalg.inv(R['j_shoulder_'+s])@R[n]
    def delta(n):
        while n and n not in P: n=par[n]
        return P[n]@np.linalg.inv(R[n]) if n else np.eye(4)
    A=np.stack([delta(n) for n in n7]); mine=np.array([any(n.endswith('_'+s) or f'_{s}_' in n for s in sides if 'j_wrist_'+s in P) for n in n7]); out=[]
    for no,(p,u,f,wb,wv,pic,name) in enumerate(ms):
        f=f[((wv*mine[wb]).sum(1)>.6)[f].all(1)]
        if not len(f): continue
        w=wv*mine[wb]; w=w/np.maximum(w.sum(1,keepdims=True),1e-9); h=np.c_[p,np.ones(len(p))]
        q=np.einsum('nk,nkij,nj->ni',w,A[wb][...,:3,:],h); k,i=np.unique(f,return_inverse=True); out.append((q[k],u[k],i.reshape(-1,3),pic))
        if more is not None: v=np.einsum('nk,nkij,nj->ni',w,A[wb][...,:3,:3],NRM[keep,no]); more.append((v[k]/np.maximum(np.linalg.norm(v[k],axis=1,keepdims=True),1e-9),name))
    return out,P

def axis(a,t):
    a=a/np.linalg.norm(a); K=np.array([[0,-a[2],a[1]],[a[2],0,-a[0]],[-a[1],a[0],0]]); return np.eye(3)+np.sin(t)*K+(1-np.cos(t))*K@K
def grab(s,point,thumb,at,curl,surf,snap=True):
    """a BO7 hand from: where the fingers point, where the thumb points, middle of the palm; the palm is laid on the thing and every finger closes until it touches. surf = (dots, their outward side)"""
    from scipy.spatial import cKDTree
    _,R,_,_=body(); w='j_wrist_'+s; F=palm(R,s); inner=-1 if s=='ri' else 1; x=np.array(point,float);x/=np.linalg.norm(x);y=np.array(thumb,float);y=y-x*(x@y);y/=np.linalg.norm(y); T=np.stack([x,y,np.cross(x,y)],1); q=T@F.T; nrm=T[:,2]*inner
    tr=cKDTree(surf[0]); mid=(R['j_mid_%s_1'%s][:3,3]*.7+R[w][:3,3]*.3); half=.55; at=np.array(at,float)
    if snap:                                                              # slide along the palm's own direction until the palm lies on the thing
        d=surf[0]-at; k=d@nrm; off=np.linalg.norm(d-k[:,None]*nrm,axis=1); m=off<1.1
        if m.sum()>3: at=at+nrm*(np.percentile(k[m],8)-.05)
        else: at=at+(surf[0][tr.query(at)[1]]-at)*.9
    M=np.eye(4);M[:3,:3]=q@R[w][:3,:3];M[:3,3]=at-nrm*half-q@(mid-R[w][:3,3]); P={w:M}; touch={}
    def inside(p): d,i=tr.query(p); return ((p-surf[0][i])*surf[1][i]).sum(-1)
    for f in FI:
        n=[f'j_{f}_{s}_{i}' for i in (1,2,3)]; loc=[np.linalg.inv(R[w])@R[n[0]],np.linalg.inv(R[n[0]])@R[n[1]],np.linalg.inv(R[n[1]])@R[n[2]]]; ln=.95 if f!='thumb' else 1.1; best=None
        hz=np.array([0,0,1.]); t0=M@loc[0]; sg=1 if (t0[:3,:3]@np.cross(hz,[1,0,0]))@nrm>0 else -1
        if f=='thumb': sg=1 if (t0[:3,:3]@np.cross(hz,[1,0,0]))@(nrm+T[:,0]*.3)>0 else -1
        go=[0.,0.,0.]; top=(80,95,70) if f!='thumb' else (30,45,55)
        def fk(g):
            o=[];up=M
            for i in range(3): m=up@loc[i]; m[:3,:3]=m[:3,:3]@axis(hz,sg*np.radians(g[i])); o.append(m); up=m
            tip=np.eye(4);tip[:3,3]=[ln,0,0]; o.append(up@tip); return o
        def pts(o,i): a,b=o[i][:3,3],o[i+1][:3,3]; return a+(b-a)*np.linspace(.35,1,5)[:,None]
        for i in range(3):                                                # knuckle, middle, tip: each closes until its own piece touches
            lo=-25 if i==0 and f!='thumb' else 0
            for g in np.arange(lo,top[i]*(.35+.65*curl)+1 if snap is None else top[i]+1,3.):
                go[i]=g; o=fk(go); far=inside(np.concatenate([pts(o,j) for j in range(i,3)] if i==0 else [pts(o,j) for j in range(i,3)]))
                if (far<.30).any(): go[i]=max(lo,g-3); break
            else: go[i]=min(top[i],8+curl*top[i])                         # nothing there: a relaxed finger
        o=fk(go); P.update(zip(n,o[:3])); touch[f]=float(np.abs(inside(np.concatenate([pts(o,j) for j in range(3)]))).min())
    limb(P,s); return P,touch
