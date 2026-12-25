"""touch.py: does the palm really lie on every third-person gun? distance palm - surface of the model the game shows"""
import json,os,numpy as np,third; from scipy.spatial import cKDTree; from multiprocessing import Pool
def f(a):
    k,r=a; g=np.array(r['grip']); P=[]
    for p,u,fa,m in third.world(r['kind'],k): t=p[fa]; e=np.max([np.linalg.norm(t[:,i]-t[:,i-1],axis=1) for i in range(3)],0); P+=[p,t.mean(1)]; t=t[e>1]; w=np.random.default_rng(0).dirichlet((1,1,1),40); P.append(np.einsum('kc,tcx->tkx',w,t).reshape(-1,3))
    P=np.concatenate(P); return k,round(float(cKDTree(P).query(g)[0]),2)
if __name__=='__main__':
    J='D:/zm_bo7_work/hand_hold_1225/third.json'; D=json.load(open(J)); L=[(k,r) for k,r in D.items() if 'at' in r]
    with Pool(6) as p:
        for k,d in p.map(f,L): D[k]['palm']=d
    json.dump(D,open(J,'w'),indent=1); v=sorted((r['palm'],k) for k,r in D.items() if 'palm' in r); print('middle',v[len(v)//2]); print('far',[x for x in v if x[0]>1.8]); print('share<.8',[(k,r['share'],r['palm']) for k,r in D.items() if r.get('share',1)<.8])
