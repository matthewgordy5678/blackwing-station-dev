"""third.py <out> all|key ...: where the gun sits on the operator's right wrist in third person -> <out>/third.json {key: at, turn, fault}
The game shows another model in third person (no hands on it). Both models carry the same picture places (uv), so the turn between them is found from those;
the hand of the first-person hold then gives the gun's place seen from the bone j_wrist_ri. Nothing is guessed: no hand or no match = said so."""
import sys,os,json,glob,time,traceback; os.environ.setdefault('OMP_NUM_THREADS','1'); os.environ.setdefault('OPENBLAS_NUM_THREADS','1')
H=os.path.dirname(os.path.abspath(__file__)); sys.path[:0]=[H,H+'/../../tools']
import numpy as np, grip as G, arms as A, scene as S
from scipy.spatial import cKDTree
OWN=S.OWN; TOON='D:/zm_bo7_work/toontown_1224/ff/_own_guns/guns/'; GW='E:/zm_bo7_propmatch/gw/bo3_models/bo3/models/'
def grabbed(kind,k):
    """run the weapon's own maker, but keep the bones and the gun in inches in front of the eye"""
    import importlib; M=importlib.import_module(kind); box={}; a0,s0=A.arms,S.store
    def arms(*a,**b): r=a0(*a,**b); box['P']=r[1]; return r
    def store(k_,name,g,a,st,out,**m): box.update(g=[(np.asarray(p)/(1,G.WIDE,G.WIDE),np.asarray(u),f,t) for p,u,f,t in g],a=[(np.asarray(p)/(1,G.WIDE,G.WIDE),u,f,t) for p,u,f,t in a],name=name); return {}
    A.arms,S.store=arms,store
    try: M.make(k,None)
    finally: A.arms,S.store=a0,s0
    return box
def world(kind,k):
    """the model third person shows -> (places, uv)"""
    if kind=='kino':
        import kino; import bo3_weapon_pack as W; n='wpn_%s_world'%kino.GUNS[k][0]; ms,f=G.C.read_cast(W.cast_of(GW+n))['meshes'],2.54
    else: ms,f=G.C.read_cast((TOON if kind=='toon' else OWN)+k+'/gun.cast')['meshes'],1.
    return [(np.reshape(m['vp'],(-1,3)).astype(float)/f,np.reshape(m['u0'],(-1,2)).astype(float),np.reshape(m['f'],(-1,3)).astype(int),m['m']) for m in ms]
def turn(g,w):
    """first-person gun -> third-person gun: (R, t, middle fault, share). uv partners, then the turn most of them agree on"""
    p,u=np.concatenate([x[0] for x in g]),np.concatenate([x[1] for x in g]); q,v=np.concatenate([x[0] for x in w]),np.concatenate([x[1] for x in w]); best=None; r=np.random.default_rng(3)
    for vv in (v,v*(1,-1)+(0,1)):
        t=cKDTree(vv); d,i=t.query(u,k=6,distance_upper_bound=4e-4); a,b=np.nonzero(np.isfinite(d)); i=i[a,b]
        if len(a)<20: continue
        if len(a)>9000: s=r.choice(len(a),9000,False); a,i=a[s],i[s]
        X,Y=p[a],q[i]
        for _ in range(2500):
            s=r.choice(len(a),3,False); x,y=X[s],Y[s]; e=[np.linalg.norm(z[1]-z[0]) for z in (x,y)]; h=[np.linalg.norm(z[2]-z[0]) for z in (x,y)]
            if min(e[0],h[0])<1: continue
            z=1.
            if abs(e[0]-e[1])>.12 or abs(h[0]-h[1])>.12:                                   # the same gun in another size?
                z=e[1]/e[0]
                if min(e[0],h[0])<3 or not .4<z<2.5 or abs(h[1]/h[0]-z)>.03*z: continue
            R,o=G.kab(x*z,y); n=(np.linalg.norm(X@R.T*z+o-Y,axis=1)<.2).sum()
            if best is None or n>best[0]: best=(n,R,o,X,Y,p,z)
    if best is None or best[0]<12: return None
    n,R,o,X,Y,p,z=best
    for _ in range(6):
        m=np.linalg.norm(X@R.T*z+o-Y,axis=1)<.25
        if z!=1.: a,b=X[m]-X[m].mean(0),Y[m]-Y[m].mean(0); z=float(np.sqrt((b**2).sum()/(a**2).sum()))
        R,o=G.kab(X[m]*z,Y[m])
    d=cKDTree(q).query(p@R.T*z+o)[0]; return R,o,z,float(np.median(d)),float((d<.4).mean())
def palm_gap(w,g):
    """inches from the middle of the palm to the surface of the gun"""
    P=[]
    for p,u,f,m in w: t=p[f]; e=np.max([np.linalg.norm(t[:,i]-t[:,i-1],axis=1) for i in range(3)],0); t2=t[e>1]; P+=[p,t.mean(1),np.einsum('kc,tcx->tkx',np.random.default_rng(0).dirichlet((1,1,1),40),t2).reshape(-1,3)]
    return round(float(cKDTree(np.concatenate(P)).query(g)[0]),2)
def angles(R):
    """the turns of S.rot back: nose down, left, right side down"""
    p=-np.arcsin(np.clip(R[2,0],-1,1)); return [round(float(np.degrees(x)),2) for x in (p,np.arctan2(R[1,0],R[0,0]),np.arctan2(R[2,1],R[2,2]))]
def job(a):
    kind,k=a; t0=time.time()
    try:
        b=grabbed(kind,k); w=world(kind,k)
        if 'P' not in b or 'j_wrist_ri' not in b['P']: return k,dict(kind=kind,why='no right hand on it')
        f=turn(b['g'],w)
        if f is None: return k,dict(kind=kind,why='the two models do not match')
        R,o,z,err,share=f; W=b['P']['j_wrist_ri']; pt=lambda n:b['P'][n][:3,3]; palm=.7*pt('j_mid_ri_1')+.3*W[:3,3]; grip=R@palm*z+o
        g2e=np.eye(4); g2e[:3,:3]=R.T; g2e[:3,3]=palm-R.T@grip; L=np.linalg.inv(W)@g2e; an=angles(L[:3,:3]); assert np.abs(S.rot(*an)-L[:3,:3]).max()<.01   # the grip lies in the palm, whatever the size
        r=dict(kind=kind,name=b['name'],at=L[:3,3].round(2).tolist(),turn=an,grip=grip.round(2).tolist(),old_gap=round(float(np.linalg.norm(grip)),1),size=round(z,3),err=round(err,3),share=round(share,2),s=round(time.time()-t0,1))
        r['palm']=palm_gap(w,grip)
        if err>.35: r['why']='the two models differ by %.2f inches'%err
        return k,r
    except Exception: return k,dict(kind=kind,why=traceback.format_exc()[-300:])
if __name__=='__main__':
    from multiprocessing import Pool; import run,ctypes
    out=sys.argv[1]; w=sys.argv[2:]; L=[x for x in run.names() if 'all' in w or x[1] in w]; J=out+'/third.json'; D=json.load(open(J)) if os.path.isfile(J) else {}
    ctypes.windll.kernel32.SetPriorityClass(ctypes.windll.kernel32.GetCurrentProcess(),0x4000)
    with Pool(min(5,len(L))) as p:
        for k,r in p.imap_unordered(job,L): D[k]=r; print(k,json.dumps(r),flush=True); json.dump(D,open(J+'.new','w'),indent=1); os.replace(J+'.new',J)
