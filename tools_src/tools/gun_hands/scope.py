"""scope.py: a scope that is a closed block with a painted lens (the Star Wars snipers) gets a real hole to look through -> open_(parts, y, z) -> parts"""
import numpy as np
# gun: middle of the scope in the model (left, up), its two ends (forward), how wide the ring is, how wide the free way behind it may get
AXIS={'sw_a280s':(-3.505,-.225,3.2,13.4,.62,.85),'sw_cycler':(-3.26,.90,3.2,13.2,.62,.85),'sw_dc15x':(-3.255,.46,2.8,13.8,.70,1.3),'sw_e11s':(-3.255,.46,2.8,13.8,.64,1.3)}
def _tri(p,f): a,b,c=(p[f[:,i]] for i in range(3)); n=np.cross(b-a,c-a); return a,b,c,n/np.maximum(np.linalg.norm(n,axis=1,keepdims=True),1e-9)
def _fine(p,n,u,f,k=10):
    B=[]; F=[]; ix={}
    for i in range(k+1):
        for j in range(k+1-i): ix[i,j]=len(B); B.append((i/k,j/k,1-(i+j)/k))
    for i in range(k):
        for j in range(k-i):
            F.append((ix[i,j],ix[i+1,j],ix[i,j+1]))
            if i+j<k-1: F.append((ix[i+1,j],ix[i+1,j+1],ix[i,j+1]))
    B,F=np.array(B),np.array(F); g=lambda v:np.einsum('bk,tkx->tbx',B,v[f]).reshape(-1,v.shape[1]); return g(p),g(n),g(u),(F[None]+np.arange(len(f))[:,None,None]*len(B)).reshape(-1,3)
def open_(parts,y,z,lo,hi,r0,r1):
    out=[]
    for p,n,u,f,*r in parts:
        p,n,u,f=np.asarray(p,float),np.asarray(n,float),np.asarray(u,float),np.asarray(f); a,b,c,q=_tri(p,f); q=q*np.where((q*n[f].mean(1)).sum(1)<0,-1,1)[:,None]; v=p[f]; m=v.mean(1); looks=(q*(m-(0,y,z))).sum(1)<0; inx=(v[...,0].max(1)>lo-.6)&(v[...,0].min(1)<hi+.6); far=np.hypot(v[...,1]-y,v[...,2]-z); reach=np.stack([np.hypot((v[:,i,1:]*(1-t)+v[:,(i+1)%3,1:]*t-(y,z))[:,0],(v[:,i,1:]*(1-t)+v[:,(i+1)%3,1:]*t-(y,z))[:,1]) for i in range(3) for t in (0,.25,.5,.75)]+[np.hypot(m[:,1]-y,m[:,2]-z)]).min(0)
        see=np.minimum(r0*np.maximum(m[:,0],lo)/lo,r1)              # what looks at the eye must leave the whole ring free; what looks away is not drawn by BO7
        cut=inx&(reach<see+.12)&looks
        if cut.any():
            P,N,U,F=_fine(p,n,u,f[cut]); x=np.maximum(P[:,0],lo); h=np.minimum(r0*x/lo,r1); d=P[:,1:]-(y,z); l=np.maximum(np.linalg.norm(d,axis=1),1e-6); inn=(l<h)&(P[:,0]>lo-.6)&(P[:,0]<hi+.6)
            F=F[~inn[F].all(1)]; P[inn,1:]=(y,z)+d[inn]/l[inn][:,None]*h[inn][:,None]                         # the rim lies on a clean circle
            a_,b_,c_=(P[F[:,i]] for i in range(3)); F=F[np.linalg.norm(np.cross(b_-a_,c_-a_),axis=1)>1e-5]; len(F) and out.append((P,N,U,F,*r))
        if (~cut).any(): out.append((p,n,u,f[~cut],*r))
    return out
