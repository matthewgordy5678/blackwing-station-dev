"""draw.py: a scene of scene.py -> pictures from the player's eye. Own small picture maker (numpy only): every triangle becomes dots finer than the picture's own dots, the nearest dot wins.
sheet(npz, png) = hold big, run / aim / reload small. shoot() also gives which dots are arm, gun, nothing: the checks use that"""
import sys,os,json,math,functools,time; import numpy as np; from PIL import Image,ImageDraw,ImageFont
@functools.lru_cache(64)
def pic(t):
    if not t or not os.path.isfile(t): return np.full((1,1,3),.5,np.float32)
    i=Image.open(t).convert('RGB'); i.thumbnail((512,512)); return (np.asarray(i,np.float32)/255)**2.2
def load(p):
    z=np.load(p); m=json.loads(str(z['meta'])); o=[]
    for i,(who,t) in enumerate(m['parts']):
        p_,u,f=(z['%s%d'%(c,i)] for c in 'puf'); _,q=np.unique(np.round(p_,3),axis=0,return_inverse=True); q=np.ravel(q); fn=np.cross(p_[f[:,1]]-p_[f[:,0]],p_[f[:,2]]-p_[f[:,0]]); n=np.zeros((q.max()+1,3))
        for c in range(3): np.add.at(n,q[f[:,c]],fn)
        n=n[q]; n/=np.maximum(np.linalg.norm(n,axis=1,keepdims=True),1e-9); o.append((who,p_.astype(float),u,f,n,pic(t)))
    return m,o
SUN=np.array([-.35,.45,.82]); SUN/=np.linalg.norm(SUN); RIM=np.array([.5,-.8,.3]); RIM/=np.linalg.norm(RIM)
def shoot(parts,at,R,fov=120,w=640,h=360,ss=2,near=1.,cull=False):
    W,H=w*ss,h*ss; k=W/2/math.tan(math.radians(fov/2)); zb=np.full(W*H,np.inf); col=np.zeros((W*H,3),np.float32); who=np.zeros(W*H,np.uint8); R,at=np.array(R),np.array(at)
    for name,p,u,f,n,t in parts:
        q=p@R.T+at; nn=n@R.T; f=f[(q[f][...,0]>near).all(1)]
        if cull and name=='gun': a_,b_,c_=(q[f[:,i]] for i in range(3)); f=f[(np.cross(b_-a_,c_-a_)*(a_+b_+c_)).sum(1)<0]        # like the game: a side that looks away is not drawn
        if not len(f): continue
        x=W/2-q[:,1]/np.maximum(q[:,0],.1)*k; y=H/2-q[:,2]/np.maximum(q[:,0],.1)*k; X,Y=x[f],y[f]; s=(X.max(1)>0)&(X.min(1)<W)&(Y.max(1)>0)&(Y.min(1)<H); f,X,Y=f[s],X[s],Y[s]
        if not len(f): continue
        e=np.maximum.reduce([np.hypot(X[:,a]-X[:,b],Y[:,a]-Y[:,b]) for a,b in ((0,1),(1,2),(2,0))]); lv=np.clip(np.ceil(e*1.25),1,1600).astype(int); G_=np.r_[1,2,3,4,6,8,12,16,24,32,48,64,96,128,200,300,400,800,1600]; lv=G_[np.searchsorted(G_,lv)]
        for L in np.unique(lv):
            i,j=np.meshgrid(np.arange(L+1),np.arange(L+1)); g=i+j<=L; b=np.stack([i[g],j[g],L-i[g]-j[g]],1)/L; g_=f[lv==L]; step=max(1,400000//len(b))
            for c in range(0,len(g_),step):
                F=g_[c:c+step]; iz=np.einsum('db,tb->td',b,1/q[F][...,0]); D=1/iz; px=np.einsum('db,tb->td',b,x[F]).astype(int); py=np.einsum('db,tb->td',b,y[F]).astype(int); ok=(px>=0)&(px<W)&(py>=0)&(py<H)
                T,d=np.nonzero(ok); 
                if not len(T): continue
                I=py[T,d]*W+px[T,d]; Z=D[T,d]; m=Z<zb[I]; T,d,I,Z=T[m],d[m],I[m],Z[m]
                if not len(I): continue
                o=np.lexsort((Z,I)); I=I[o]; first=np.r_[True,I[1:]!=I[:-1]]; I,Z,T,d=I[first],Z[o][first],T[o][first],d[o][first]
                bb=b[d]*(1/q[F[T]][...,0])*Z[:,None]; uv=(u[F[T]]*bb[...,None]).sum(1); N=(nn[F[T]]*bb[...,None]).sum(1); P=(q[F[T]]*bb[...,None]).sum(1); N/=np.maximum(np.linalg.norm(N,axis=1,keepdims=True),1e-9); N*=np.where((N*P).sum(1)>0,-1,1)[:,None]
                c_=t[(np.floor((uv[:,1]%1)*t.shape[0]).astype(int))%t.shape[0],(np.floor((uv[:,0]%1)*t.shape[1]).astype(int))%t.shape[1]]
                l=.38+.12*N[:,2]+1.0*np.maximum(N@SUN,0)+.35*np.maximum(N@RIM,0); vd=-P/np.linalg.norm(P,axis=1,keepdims=True); hv=vd+SUN; hv/=np.linalg.norm(hv,axis=1,keepdims=True); sp=.18*np.maximum((N*hv).sum(1),0)**24
                zb[I]=Z; col[I]=c_*l[:,None]+sp[:,None]; who[I]=2 if name=='arm' else 1
    bg=np.linspace(.36,.2,H,dtype=np.float32)[:,None,None]*np.array([.92,.97,1.08],np.float32)*np.ones((H,W,1),np.float32); im=np.where(np.isfinite(zb).reshape(H,W,1),col.reshape(H,W,3),bg)
    im=im.reshape(h,ss,w,ss,3).mean((1,3)); return Image.fromarray((np.clip(im,0,1)**(1/2.2)*255).astype(np.uint8)),who.reshape(H,W),zb.reshape(H,W)
NAMES={'hold':"In BO7's hands",'run':'Running','aim':'Aiming','reload1':'Reload, start','reload2':'Reload, middle','reload3':'Reload, end'}
def sheet(npz,png,title=''):
    m,o=load(npz); S=Image.new('RGB',(1280,540+40),(18,12,34)); d=ImageDraw.Draw(S); F=lambda n: ImageFont.truetype('C:/Windows/Fonts/segoeuib.ttf',n); d.text((12,6),m['name']+title,(255,255,255),F(20)); seen={}
    for n,(x,y,w,h) in {'hold':(0,40,960,540),'run':(960,40,320,180),'aim':(960,220,320,180),'reload2':(960,400,320,180)}.items():
        if n not in m['states']: d.text((x+90,y+80),'no '+NAMES[n].split(',')[0].lower()+' move yet',(150,140,180),F(14)); continue
        i,who,z=shoot(o,*m['states'][n],m['fov'],w,h,2 if n=='hold' else 3,cull=bool(m.get('scope'))); seen[n]=(who,z); S.paste(i,(x,y)); c=(x+w//2,y+h//2); d.line((c[0]-6,c[1],c[0]+6,c[1]),(255,255,255)); d.line((c[0],c[1]-6,c[0],c[1]+6),(255,255,255)); d.rectangle((x,y,x+d.textlength(NAMES[n],F(13))+10,y+20),(0,0,0)); d.text((x+5,y),NAMES[n],(255,255,255),F(13))
    S.save(png); return m,seen
if __name__=='__main__':
    for k in sys.argv[3:]: t=time.time(); sheet(f'{sys.argv[1]}/{k}.npz',f'{sys.argv[2]}/{k}.png'); print(k,round(time.time()-t,1),'s',flush=True)
