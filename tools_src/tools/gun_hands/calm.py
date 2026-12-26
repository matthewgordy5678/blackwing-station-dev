"""calm.py <work> <moves.json> <out moves.json> [scene folders]: a move that swings a bare shoulder or the cut end of an arm across the picture is made smaller, only as much as needed, only for that gun -> <work>/calm.json"""
import sys,os,json; os.environ['OMP_NUM_THREADS']=os.environ['OPENBLAS_NUM_THREADS']='1'; H=os.path.dirname(os.path.abspath(__file__)); sys.path[:0]=[H,H+'/..']
import numpy as np
STEPS=(1,.8,.62,.46,.32,.2); LOOP='reuosl'
def rows(v,k):
    g=v.get('g_'+k,'').split(); return {g[i]:'%s_%s'%(g[i],g[i+1]) for i in range(0,len(g),3)}
def track(v,mv):
    t=[]; n=0
    while '%s_%d'%(mv,n) in v: t+=v['%s_%d'%(mv,n)].split(); n+=1
    return np.array(t,float).reshape(-1,7)
def ends(o):
    """the open rim of the arms: where the body was cut off"""
    P=[]
    for w,p,u,f,n,t in o:
        if w!='arm': continue
        _,q=np.unique(np.round(p,3),axis=0,return_inverse=True); q=np.ravel(q)[f]; e=np.sort(np.concatenate([q[:,[0,1]],q[:,[1,2]],q[:,[2,0]]]),axis=1); r=np.concatenate([f[:,[0,1]],f[:,[1,2]],f[:,[2,0]]]); _,i,c=np.unique(e,axis=0,return_index=True,return_counts=True); P.append(p[r[i[c==1]]].mean(1))
    P=np.concatenate(P) if P else np.zeros((0,3)); return P[P[:,0]<4]                 # only the end beside the eye: a sleeve's cuff and the seams are open too
def bad(draw,o,rim,at,R,fov,w=128,h=72):
    _,who,z=draw.shoot(o,at,R,fov,w,h,1); arm=float((who==2).mean()); mid=float((who[h//2-9:h//2+9,w//2-16:w//2+16]==2).mean()); q=rim@np.asarray(R).T+at; q=q[q[:,0]>1.]; cut=0
    if len(q): k=w/2/np.tan(np.radians(fov/2)); x=(w/2-q[:,1]/q[:,0]*k).astype(int); y=(h/2-q[:,2]/q[:,0]*k).astype(int); s=(x>=0)&(x<w)&(y>=0)&(y<h); x,y,d=x[s],y[s],q[s,0]; cut=len(np.unique(np.c_[x,y][z[y,x]>d-.6],axis=0)) if len(d) else 0
    return arm,mid,cut
def job(a):
    npz,k,T=a; import draw,scene
    try:
        m,o=draw.load(npz); o=[(w,p,u,f,n,np.full((1,1,3),.5,np.float32)) for w,p,u,f,n,t in o]; rim=ends(o); at,R=(np.array(x) for x in m['states']['hold']); h0=bad(draw,o,rim,at,R,m['fov']); lim=(max(.2,h0[0]*1.9),max(.25,h0[1]+.2),h0[2]+4); r={}
        for q,t in T.items():
            t=np.array(t); X=np.linspace(0,t[-1,0],9 if q in 're' else 4)[1:-1 if q in 're' else None]; got=None
            for s in STEPS:
                worst=np.zeros(3)
                for x in X: v=np.array([np.interp(x,t[:,0],t[:,i]) for i in range(1,7)])*s; worst=np.maximum(worst,bad(draw,o,rim,at+v[:3]*.25,R@scene.rot(*v[3:]),m['fov']))
                ok=all(worst<=lim)
                if got is None: first=worst.round(2).tolist()
                got=s
                if ok: break
            if got<1: r[q]=(got,first,worst.round(2).tolist(),bool(ok))
        return k,r
    except Exception as e: return k,{'error':repr(e)}
if __name__=='__main__':
    from multiprocessing import Pool; import ctypes,time; W,A,B,*D=sys.argv[1:]; ctypes.windll.kernel32.SetPriorityClass(ctypes.windll.kernel32.GetCurrentProcess(),0x4000); t0=time.time()
    j=json.load(open(A)); v=j['values']; L={}
    for d in D: L.update({f[:-4]:d+'/'+f for f in os.listdir(d) if f.endswith('.npz')})
    L=[(p,k,{q:track(v,mv).tolist() for q,mv in rows(v,k).items() if q in LOOP}) for k,p in L.items()]; R={}
    with Pool(14) as p:
        for k,r in p.imap_unordered(job,L):
            if r: R[k]=r
    json.dump(R,open(W+'/calm.json','w'),indent=1); new={}; n0=len(v); no={}
    for k,r in sorted(R.items()):
        if 'error' in r: print(k,r); continue
        g=v['g_'+k].split()
        for q,(s,*_) in r.items():
            i=g[::3].index(q)*3; key=(q,g[i+1],s)
            if key not in new:
                t=track(v,'%s_%s'%(q,g[i+1])); t[:,1:]*=s; t=t.round().astype(int); no[q]=no.get(q) or 1+max(int(x.split('_')[1]) for x in v if x[:2]==q+'_'); n=no[q]; no[q]+=1; c=0; line=''
                for row in t:                                              # pieces of at most 850 letters, whole rows only
                    x=' '.join(map(str,row))
                    if line and len(line)+len(x)>850: v['%s_%d_%d'%(q,n,c)]=line; c+=1; line=x
                    else: line=(line+' '+x).strip()
                v['%s_%d_%d'%(q,n,c)]=line; new[key]=(n,c+1)
            g[i+1],g[i+2]=map(str,new[key])
        v['g_'+k]=' '.join(g)
    json.dump(j,open(B,'w'),indent=1); print(len(L),'weapons,',len(R),'made calmer,',n0,'->',len(v),'rows,',round(time.time()-t0),'s'); print({k:{q:(x[0],x[1],x[3]) for q,x in r.items()} for k,r in R.items() if 'error' not in r})
