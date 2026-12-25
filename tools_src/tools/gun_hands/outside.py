"""outside.py <out> key ...: the whole operator with the weapon, seen from outside: how it looks in the game now (left) and with the new place on the wrist (right)
The body stands in OUR pose (BO7's own moves are not on this PC): the place of the gun ON THE HAND is exact, the pose of the arms is only an example."""
import sys,os,json,functools; H=os.path.dirname(os.path.abspath(__file__)); sys.path[:0]=[H]
import numpy as np, grip as G, arms as A, scene as S, draw, third
from PIL import Image,ImageDraw,ImageFont
HEAD='E:/zm_bo7_propmatch/gw/bo3_models/bo3/models/c_hro_playermale_head3'
def head():
    """BO7 keeps the head as its own model and none is on this PC: a stand-in from BO3, only for the picture (both games have the eyes at the same height)"""
    if not os.path.isdir(HEAD): return []
    f=HEAD+'/'+HEAD.split('/')[-1]+'_LOD0'; pic={j['name']:HEAD+'/'+j['albedo']['path'] for j in json.load(open(f+'.materials.json'))['materials'] if j.get('albedo')}; o=[]; n=[x[0] for x in A.V.lighter(A.AM,1)[0]].index('j_head')
    for m in G.C.read_cast(f+'.cast')['meshes']:
        if any(x in m['m'] for x in ('lashes','fibers','eyebrow')): continue               # hair cards need see-through pictures
        p=np.reshape(m['vp'],(-1,3))/2.54; o.append((p,np.reshape(m['u0'],(-1,2)),np.reshape(m['f'],(-1,3)).astype(int),np.full((len(p),1),n),np.ones((len(p),1)),pic.get(m['m'])))
    return o
LIVE='H:/BO7 Kronos/cod25/kronos/blackwing_gun_moves/moves.json'
def live(k):
    """the place the game uses now, as (at, turn), or None"""
    v=json.load(open(LIVE,encoding='utf-8'))['values'].get('h_'+k) if os.path.isfile(LIVE) else None; v=v and [float(x) for x in v.split()]; return v and ([x/100 for x in v[:3]],[x/10 for x in v[3:6]])
@functools.lru_cache(None)
def whole():
    b,m=A.V.lighter(A.AM,1); W=A.ns(b,A.V.posed(b,{},0)); names=[x[0] for x in b]; par={x[0]:(b[x[1]][0] if x[1] is not None and 0<=x[1]<len(b) else None) for x in b}; J=json.load(open(A.AM+'/'+A.AM.split('/')[-1]+'_LOD0.materials.json')); J=J.get('materials',J); pic={j['name']:A.AM+'/'+j['albedo']['path'] for j in J if j.get('albedo')}; o=[]
    for x in m:
        p=np.reshape(x['vp'],(-1,3))/2.54; n=len(p); k=len(np.ravel(x['wb']))//n; o.append((p,np.reshape(x['u0'],(-1,2)),np.reshape(x['f'],(-1,3)).astype(int),np.reshape(x['wb'],(n,k)).astype(int),np.reshape(x['wv'],(n,k)).astype(float),pic.get(x['m'])))
    return names,W,par,o+head()
def body(P,at):
    """BO7's body with the arms of the hold. P = arm bones in front of the eye, moved by at"""
    names,R,par,ms=whole(); T=np.eye(4); T[:3,3]=at; Q={}
    for s in ('ri','le'):
        w='j_wrist_'+s
        if w not in P: continue
        q={n:T@m for n,m in P.items() if n.endswith('_'+s) or f'_{s}_' in n}; a,e='j_shoulder_'+s,'j_elbow_'+s; Sh=R[a][:3,3].copy(); L1,L2=np.linalg.norm(R[e][:3,3]-R[a][:3,3]),np.linalg.norm(R[w][:3,3]-R[e][:3,3]); d=q[w][:3,3]-Sh; D=np.linalg.norm(d)
        if D>.98*(L1+L2): Sh=Sh+d/D*(D-.98*(L1+L2)); D=.98*(L1+L2)                         # the shoulder goes along a little
        u=(q[w][:3,3]-Sh); u/=np.linalg.norm(u); pole=np.array([-.2,(-.55 if s=='ri' else .55),-1.]); pole-=u*(pole@u); pole/=np.linalg.norm(pole); x=(L1*L1+D*D-L2*L2)/(2*D); E=Sh+u*x+pole*np.sqrt(max(L1*L1-x*x,0))
        def put(n,o,to,b): m=np.eye(4); t=A.turn(R[b][:3,3]-R[n][:3,3],to-o); m[:3,:3]=t@R[n][:3,:3]; m[:3,3]=o; return m
        q[a],q[e]=put(a,Sh,E,e),put(e,E,q[w][:3,3],w); q={n:m for n,m in q.items() if n in (a,e,w) or any(f'j_{f}_' in n for f in A.FI)}; Q.update(q)
    def world(n):
        z=n
        while z and z not in Q: z=par[z]
        return Q[z]@np.linalg.inv(R[z]) if z else np.eye(4)
    M=np.stack([world(n) for n in names]); o=[]
    for p,u,f,wb,wv,t in ms:
        h=np.c_[p,np.ones(len(p))]; w=wv/np.maximum(wv.sum(1,keepdims=True),1e-9); o.append((np.einsum('nk,nkij,nj->ni',w,M[wb][...,:3,:],h),u,f,t))
    return o,Q
def normals(p,f):
    fn=np.cross(p[f[:,1]]-p[f[:,0]],p[f[:,2]]-p[f[:,0]]); n=np.zeros_like(p); [np.add.at(n,f[:,c],fn) for c in range(3)]; return n/np.maximum(np.linalg.norm(n,axis=1,keepdims=True),1e-9)
def view(parts,eye,look,w,h,fov):
    d=np.array(look,float)-eye; d/=np.linalg.norm(d); yaw,pit=np.degrees(np.arctan2(d[1],d[0])),np.degrees(-np.arcsin(d[2])); R=S.rot(pit,yaw,0).T; return draw.shoot(parts,-R@np.array(eye,float),R,fov,w,h,2)[0]
def sheet(kind,k,r,png):
    b=third.grabbed(kind,k); P=b['P']; w=P['j_wrist_ri'][:3,3]; at=np.array([12.,-6.,50.])-w; two='j_wrist_le' in P
    bod,Q=body(P,at); W=third.world(kind,k); mats={m:t for m,t in zip([x[3] for x in W],[None]*len(W))}; pics=[g[3] for g in b['g']]
    d=(third.TOON if kind=='toon' else third.OWN)+k
    if kind!='kino':
        J={m['name']:m for m in json.load(open(d+'/materials.json',encoding='utf-8'))['materials']}; tx=lambda m:(lambda x:d+'/'+x['path'] if x.get('path') else None)((J.get(m) or {}).get('albedo') or {})
    else:
        import bo3_gun_to_ff as F,kino; f_=F.Side(third.GW+'wpn_%s_world'%kino.GUNS[k][0]); tx=lambda m:(lambda a:a if a and os.path.isabs(a) else os.path.join(third.GW+'wpn_%s_world'%kino.GUNS[k][0],a) if a else None)(((f_.mats.get(m) or {}).get('albedo') or {}).get('path'))
    out=[('arm',p,u,f,normals(p,f),draw.pic(t)) for p,u,f,t in bod]; H7=Q['j_wrist_ri']; g=np.eye(4)
    aim=S.rot(0,0,0); hand=H7[:3,3]; now=(aim,hand+0*aim[0]); lv=live(k); L=np.eye(4); L[:3,:3]=S.rot(*r['turn']); L[:3,3]=r['at']; N=H7@L; new=(N[:3,:3],N[:3,3])
    if lv: Z=np.eye(4); Z[:3,:3]=S.rot(*lv[1]); Z[:3,3]=lv[0]; Z=H7@Z; now=(Z[:3,:3],Z[:3,3])
    I=Image.new('RGB',(1280,580),(18,12,34)); d_=ImageDraw.Draw(I); F_=lambda n:ImageFont.truetype('C:/Windows/Fonts/segoeuib.ttf',n); d_.text((12,6),b['name']+', seen from outside',(255,255,255),F_(20)); im={}
    c=hand+(6,3,0)
    for i,(nm,(R,t)) in enumerate((('In the game now',now),('New: held by the hand',new))):
        ps=out+[('gun',p@R.T+t,u,f,normals(p@R.T+t,f),draw.pic(tx(m))) for p,u,f,m in W]
        for j,(eye,look,fov) in enumerate(((np.array([55,-62,62.]),np.array([6,-2,46.]),52),(hand+(16,-24,8),hand+(3,0,0),60))):
            a=view(ps,eye,look,320,540,fov); I.paste(a,(i*640+j*320,40))
        d_.rectangle((i*640,40,i*640+12+d_.textlength(nm,F_(15)),62),(0,0,0)); d_.text((i*640+6,41),nm,(255,255,255),F_(15))
    I.save(png)
def job(a):
    out,k,r=a
    try: sheet(r['kind'],k,r,out+'/out/%s.png'%k); return k,'ok'
    except Exception as e: return k,'failed: %s'%e
if __name__=='__main__':
    from multiprocessing import Pool; import ctypes
    os.environ.setdefault('OMP_NUM_THREADS','1'); ctypes.windll.kernel32.SetPriorityClass(ctypes.windll.kernel32.GetCurrentProcess(),0x4000)
    out=sys.argv[1]; w=sys.argv[2:]; os.makedirs(out+'/out',exist_ok=True); D=json.load(open(out+'/third.json'))
    if 'tt_wedding_cake' in D and 'tt_cupcake' in D: D['tt_wedding_cake']=dict(D['tt_wedding_cake'],at=D['tt_cupcake']['at'],turn=D['tt_cupcake']['turn'],palm=.7)
    L=[(out,k,r) for k,r in D.items() if ('all' in w or k in w) and 'at' in r and r.get('palm',9)<=2.2 and not ('--more' in w and os.path.isfile(out+'/out/%s.png'%k))]
    with Pool(min(7,max(1,len(L)))) as p:
        for i,(k,m) in enumerate(p.imap_unordered(job,L)): print(i+1,len(L),k,m,flush=True)
