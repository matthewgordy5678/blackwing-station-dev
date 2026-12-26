"""looks.py: does the weapon look bad once it is in the game? Measured on the same pictures the player would see -> [(what, plain words)]"""
import numpy as np
from scipy.spatial import cKDTree
from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import connected_components
def pieces(o,link=.9):
    """the loose pieces of the weapon: (inches from everything else, size, its middle). Dots all over every triangle, so a long flat side is no gap"""
    P=[]
    for w,p,u,f,n,t in o:
        if w!='gun': continue
        a,b,c=(p[f[:,i]] for i in range(3)); e=np.maximum.reduce([np.linalg.norm(a-b,axis=1),np.linalg.norm(b-c,axis=1),np.linalg.norm(c-a,axis=1)]); k=np.clip(np.ceil(e/.45),1,60).astype(int)
        for q in np.unique(k):
            i,j=np.meshgrid(np.arange(q+1),np.arange(q+1)); g=i+j<=q; B=np.stack([i[g],j[g],q-i[g]-j[g]],1)/q; m=k==q; P.append(np.unique((np.einsum('db,tbx->tdx',B,np.stack([a[m],b[m],c[m]],1)).reshape(-1,3)/.3).round().astype(int),axis=0))
    if not P: return []
    E=np.unique(np.concatenate(P),axis=0)*.3; t=cKDTree(E); q=t.query_pairs(link,output_type='ndarray'); n,l=connected_components(coo_matrix((np.ones(len(q)),(q[:,0],q[:,1])),(len(E),)*2),False); r=[]; big=np.bincount(l).argmax()
    for i in range(n):
        if i!=big and n<400: m=l==i; d=cKDTree(E[~m]).query(E[m])[0].min(); r.append((float(d),float(np.ptp(E[m],axis=0).max()),E[m].mean(0).round(1).tolist()))
    return sorted(r,key=lambda x:-x[0])
def check(m,o,seen,hands_wanted=True):
    r=[]; share=lambda w,v:float((w==v).mean() if v else (w>0).mean())
    def box(w,x,y): H,W=w.shape; return w[int(H*(.5-y)):int(H*(.5+y)),int(W*(.5-x)):int(W*(.5+x))]
    for s,n in (('hold','holding it'),('run','running')):
        if s in seen:
            w=seen[s][0]
            if (box(w,.05,.07)>0).mean()>.12: r.append(('blocks_'+s,'stands over the crosshair while '+n))
            if share(w,0)>.42: r.append(('big_'+s,'fills %d%% of the screen while %s'%(share(w,0)*100,n)))
            if share(w,0)<(.02 if s=='hold' else .006): r.append(('gone_'+s,'can hardly be seen while '+n))
    if 'aim' in seen:
        w=seen['aim'][0]; H,W=w.shape; c=w[int(H*.38):int(H*.485),int(W*.47):int(W*.53)]
        if m.get('scope'): c=w[int(H*.485):int(H*.515),int(W*.49):int(W*.51)]                       # looked through, not over
        if (c>0).mean()>.35: r.append(('aim_blocked','the target is covered while aiming'))
        if share(w,0)>.5: r.append(('big_aim','fills %d%% of the screen while aiming'%(share(w,0)*100)))
    if hands_wanted:
        a=[p for w,p,u,f,n,t in o if w=='arm']
        if not a: r.append(('no_hands','has no hands on it'))
        else:
            if share(seen['hold'][0],2)<.004: r.append(('hands_hidden','the hands cannot be seen'))
            g=np.concatenate([p[f].mean(1) for w,p,u,f,n,t in o if w=='gun']+[p for w,p,u,f,n,t in o if w=='gun']); d=cKDTree(g).query(np.concatenate(a))[0].min()
            if d>.6: r.append(('not_touching','the hand is %.1f inches away from it'%d))
    for d,z,_ in pieces(o)[:1]:
        if d>1.6 and z>.4: r.append(('loose','a loose piece floats %.1f inches from it'%d))
    if 'run' not in m['states']: r.append(('no_run','has no running move'))
    if 'reload2' not in m['states']: r.append(('no_reload','has no reload move'))
    return r
