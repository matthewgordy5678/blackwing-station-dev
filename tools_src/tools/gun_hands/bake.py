"""bake.py: BO7 hands into the models themselves. on() = from now on every pack builder that asks bo3_view_pose.hold for BO3's hands gets the BO7 operator's hands in the same grip, without the loose pieces.
bracelets stay out and the skin is made simpler, so a weapon has no more points than with BO3's hands"""
import sys,os; H=os.path.dirname(os.path.abspath(__file__)); sys.path[:0]=[H,H+'/..']
import numpy as np, grip as G, arms as A, looks
V=G.V; real=V.hold; LESS={1:.34}
def points(keep): return .34 if keep>=.28 else .22
def hands7(P=None,pose=None,sides=('ri','le'),keep=.34):
    """-> [(places in inches, normals, uv, faces, material, folder)]"""
    more=[]; a,_=A.arms(P,sides,pose,keep,more); return [(p.astype(np.float32),n.astype(np.float32),np.asarray(u,np.float32),f,name,A.AM) for (p,u,f,t),(n,name) in zip(a,more) if 'bracelet' not in name]
def clean(parts,limit=1.4):
    """parts without what hangs in the air. Only small pieces: at most four tenths of the weapon"""
    o=[('gun',np.asarray(p,float),u,np.asarray(f),n,None) for p,n,u,f,m,d in parts if len(f)]
    if not o: return parts,[]
    al=np.concatenate([p[np.unique(f)] for _,p,u,f,n,t in o]); far=np.abs(al).max(1)>200; big=np.ptp(al[~far],axis=0).max(); out=[]; bad=[c for d,z,c in looks.pieces([(w,p,u,f[(np.abs(p[f]).max((1,2))<200)],n,t) for w,p,u,f,n,t in o]) if d>limit and z<.4*big]; siz={tuple(c):z for d,z,c in looks.pieces([(w,p,u,f[(np.abs(p[f]).max((1,2))<200)],n,t) for w,p,u,f,n,t in o])}
    for p,n,u,f,m,d in parts:
        f=np.asarray(f); c=np.asarray(p,float)[f].mean(1) if len(f) else np.zeros((0,3)); k=(np.abs(c)<200).all(1)
        for b in bad: k&=np.abs(c-b).max(1)>siz[tuple(b)]/2+.35
        if k.any(): out.append((p,n,u,f[k],m,d))
    return out,bad
def hold(hands,gun,move,f=0,mag=None,keep=(1,1)):
    ms,wh=real(hands,gun,move,f,mag,keep); h=os.path.normcase(hands); g=[x for x in ms if os.path.normcase(x[5])!=h]; P={}
    for n,m in wh.items(): m=m.copy(); m[:3,3]/=2.54; P[n]=m
    return hands7(P,keep=points(keep[0]))+clean(g)[0],wh
def on(): V.hold=hold
def _rot(y=0,p=0,r=0):
    import scene; return scene.rot(p,y,r)
KNIFE=(np.array([17.,-5.6,-7.8]),_rot(28,-48,0)); CLUB=(np.array([18,-6.2,-8.2]),_rot(0,28,0)@_rot(0,0,-10)); PISTOL=(np.array([19,-5.5,-7.]),np.eye(3))
REGRIP={'bowie':(KNIFE,(-.8,0,.1)),'hero_armblade':(KNIFE,(-1.2,0,0)),'food_drumstick':(KNIFE,(-.6,0,None)),'ethereal_razor_knife_wpn':(KNIFE,(-2.,0,.2)),'melee_crowbar':(CLUB,(None,None,-8.)),'kard':(PISTOL,(-1.,0,-2.6))}
def regrip(k,parts):
    """a weapon whose BO3 hold is out of the picture: its own model (in its own frame) put into a right hand -> (weapon parts in front of the eye, pose)"""
    import toon; (at,R),g=REGRIP[k]; al=np.concatenate([np.asarray(p,float)[np.unique(f)] for p,n,u,f,m,d in parts]); g=list(g)
    for ax,span in ((0,1),(2,0)):                                              # None = the middle of the handle there
        if g[ax] is None: o=2 if ax==0 else 0; s=al[np.argsort(np.abs(al[:,o]-g[o]))[:40]]; g[ax]=float((s[:,ax].min()+s[:,ax].max())/2)
    if g[1] is None: g[1]=float((al[:,1].min()+al[:,1].max())/2)
    unit=lambda n:np.clip(n/np.maximum(np.linalg.norm(n,axis=1,keepdims=True),1e-6),-1,1)   # the linker refuses a direction longer than 1
    out=[((np.asarray(p,float)-g)@R.T+at,unit(np.asarray(n,float)@R.T),u,f,m,d) for p,n,u,f,m,d in parts]; S=toon.dots([(p,u,f,None) for p,n,u,f,m,d in out]); c=S[0].mean(0); N=S[1]*(1 if (((S[0]-c)*S[1]).sum(1)>0).mean()>.5 else -1)
    if REGRIP[k][0] is PISTOL: a,t=[1,.1,.22],[0,.1,1]
    else: t=R@([1,0,0] if REGRIP[k][0] is KNIFE else [0,0,1]); a=np.array([.8,.55,.1])
    pose,_=A.grab('ri',a,t,at+np.array([0,-.5,0]),.95,(S[0],N)); return out,pose
def shift(k,new=None):
    """inches the model moves so that it stands at the wished place after the script has added its own (120 view)"""
    import scene; h=scene.table()[0].get(k); h=[int(x) for x in (h or scene.table()[0]['-']).split()]; new=new or (-30,0,0); return np.array([new[i]-h[12+i] for i in range(3)])/10
_hold0=hold
def hold(hands,gun,move,f=0,mag=None,keep=(1,1)):
    if 'knife_bowie' in gun:
        ms,wh=real(hands,gun,move,f,None,keep); h=os.path.normcase(hands); M=np.linalg.inv(wh['tag_weapon_right']); g=[((np.asarray(p)*2.54)@M[:3,:3].T/2.54+M[:3,3]/2.54,np.asarray(n)@M[:3,:3].T,u,fa,m,d) for p,n,u,fa,m,d in ms if os.path.normcase(d)!=h]
        g,pose=regrip('bowie',g); s=shift('bowie')/(1,G.WIDE,G.WIDE); return [(np.asarray(p,np.float32)+s.astype(np.float32),*r) for p,*r in hands7(None,pose,('ri',),points(keep[0]))+g],wh
    return _hold0(hands,gun,move,f,mag,keep)
def on(): V.hold=hold
LEFT={'sw_e11':(-6.,-.3,-1.2)}                                                    # inches the left hand moves (its BO3 hold is in front of the barrel)
def left(k,P):
    for n in P or ():
        if k in LEFT and '_le' in n: P[n]=np.array(P[n],float); P[n][:3,3]+=LEFT[k]
SPIKE=(-5.6,7.9,-4.3)                                                             # the left spike of the Ragnarok into the left hand, as the right one is in the right
EMPTY=('mtl_player_icon','mtl_clan_tag')
def folder(kind,k,out):
    """an own gun or a Toontown weapon -> <out>/<k>/ like the old one, its view.cast in BO7 hands (and a thing that got another size: gun.cast too)"""
    import json,shutil,scene,toon,own_weapon as O,bo3_weapon_pack as W; C=G.C; src=(toon.D if kind=='toon' else scene.OWN)+k; d=out+'/'+k; shutil.rmtree(d,ignore_errors=True); shutil.copytree(src,d); os.makedirs(d+'/textures',exist_ok=True)
    j=json.load(open(d+'/gun.json',encoding='utf-8')); rows={m['name']:m for m in json.load(open(d+'/materials.json',encoding='utf-8'))['materials']}; w=(1,G.WIDE,G.WIDE); hand=lambda n:'_hand_' in n if kind=='toon' else G.ishand(n)
    rd=lambda f:[(np.reshape(m['vp'],(-1,3)).astype(float),np.reshape(m['vn'],(-1,3)).astype(float),np.reshape(m['u0'],(-1,2)),np.reshape(m['f'],(-1,3)).astype(int),m['m'],None) for m in C.read_cast(d+'/'+f)['meshes']]
    note=''; rd0=rd; rd=lambda f:[x for x in rd0(f) if not any(b in x[4] for b in EMPTY)]                    # BO3's empty clan tag and player picture are pink patches
    if kind=='toon':
        box={}; a0,s0=A.arms,scene.store
        def st(k_,name,g,a,s,o,**m): box.update(g=g); return {}
        def ar(P,sides=('ri','le'),pose=None,**q): box.update(pose=pose,sides=sides); return [],{}
        A.arms,scene.store=ar,st
        try: toon.make(k,None)
        finally: A.arms,scene.store=a0,s0
        old=[x for x in rd('view.cast') if not hand(x[4])]; assert len(old)==len(box['g']); mv=toon.back(k); gun=[(np.asarray(b[0])+mv,o[1],o[2],o[3],o[4],None) for b,o in zip(box['g'],old)]; hs=hands7(None,box['pose'],box['sides'])
        sc,df,du=toon.NEW.get(k[3:],(1,0,0)); hs=[(p*w+np.array([df,0,du*G.WIDE])+mv,n,u,f,m,x) for p,n,u,f,m,x in hs]
    elif k in REGRIP:
        gun,pose=regrip(k,rd('gun.cast')); s=shift(k); (at_,R_),g_=REGRIP[k]; g0=rd('gun.cast')[0][0][0]; rg=lambda q:(R_@(np.asarray(q,float)-np.linalg.lstsq(R_,R_@g0-(gun[0][0][0]-at_),rcond=None)[0]))+at_; gun=[(p*w+s,*r) for p,*r in gun]; hs=[(p*w+s,*r) for p,*r in hands7(None,pose,('ri',))]; mz=np.asarray(rg(j['model']['muzzle']))*w+s; j['hold']['view_muzzle']=[round(float(x),1) for x in mz]; t=j['hold']['view'].split(); t[3:6]=[str(int(round(x))) for x in (mz[0],-mz[1],-mz[2])]; j['hold']['view']=' '.join(t)
    else:
        P,_=G.pose(d+'/view.cast'); left(k,P); gun=[((p/w),*r) for p,*r in rd('view.cast') if not hand(r[3])]; gun,bad=clean(gun); note=' loose out: %d'%len(bad) if bad else ''; gun=[(p+np.where(p[:,1:2]>0,SPIKE,0),*r) for p,*r in gun] if k=='hero_gravityspikes_melee' else gun; gun=[(p*w,*r) for p,*r in gun]; hs=[(p*w,*r) for p,*r in hands7(P)] if P else []
        import scope
        if k in scope.AXIS: gun=scope.open_(gun,*scope.AXIS[k]); json.dump(scope.AXIS[k][:2],open(d+'/scope.json','w')); note+=' scope open'
    tex=d+'/textures'; side=O.G.Side(A.AM); names={}
    for m in sorted({x[4] for x in hs}):
        import hashlib,re; own='bwog_'+hashlib.sha1(m.encode()).hexdigest()[:6]+'_bo7_'+re.sub('[^a-z0-9_]+','_',m.lower().split('/')[-1])[-30:]; q=O.material(A.AM,side,m,own,tex)
        if q is None: continue
        names[m]=own; rows[own]=q[0]
        for v in q[0].values():
            if isinstance(v,dict) and 'path' in v: v['path']='textures/'+os.path.basename(v['path'])
    surf=[]
    for p,n,u,f,m,x in hs+gun:
        if x is not None:
            if m not in names: continue
            m=names[m]
        p,n=np.asarray(p,np.float32),np.asarray(n,np.float32); f=np.asarray(f); f=f[(p[f][...,0]>W.NEAR).any(1)]
        if not len(f): continue
        q,i=np.unique(f,return_inverse=True); f,_=C.orient_faces(p[q],n[q],i.reshape(-1,3))
        for o,g in C.split_surface(len(q),f): surf.append((p[q][o],n[q][o],np.asarray(u,np.float32)[q][o],g,m))
    ref=lambda ns:{n:{s:os.path.abspath(d+'/'+rows[n][s]['path']) for s in ('albedo','normal') if s in rows[n]} for n in sorted(ns)}
    C.write_cast(d+'/view.cast',W.view_name(k),surf,ref({s[4] for s in surf})); al=np.concatenate([s[0] for s in surf]); old=j['hold']['verts']; j['hold'].update(tris=int(sum(len(s[3]) for s in surf)),surfaces=len(surf),verts=int(sum(len(s[0]) for s in surf)),radius=float(np.linalg.norm(np.abs(al).max(0))))
    body=rd('gun.cast'); sc=toon.NEW.get(k[3:],(1,))[0] if kind=='toon' else 1
    if sc!=1 or len(body)!=len(rd0('gun.cast')): C.write_cast(d+'/gun.cast',W.model_name(k),[((p*sc).astype(np.float32),n.astype(np.float32),np.asarray(u,np.float32),f,m) for p,n,u,f,m,_ in body],ref({x[4] for x in body})); j['model']['radius']*=sc; [j['model'].__setitem__(a,[round(v*sc,1) for v in j['model'][a]]) for a in ('muzzle','size')]
    used={s[4] for s in surf}|{x[4] for x in body}; json.dump({'materials':[rows[n] for n in sorted(used)]},open(d+'/materials.json','w'),indent=1); json.dump(j,open(d+'/gun.json','w'),indent=1); return '%d -> %d points%s'%(old,j['hold']['verts'],note)
