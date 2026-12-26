"""scene.py <out folder> <gun folder or key> ...: one weapon in the BO7 operator's hands, in every state, placed by the same sums as the game script -> <key>.npz for draw.py"""
import sys,os,re,json,functools; H=os.path.dirname(os.path.abspath(__file__)); sys.path[:0]=[H]
import numpy as np, grip as G, arms as A
MODS='H:/BO7 Kronos/cod25/kronos/mods/'; OWN='E:/zm_bo7_custom_ff/_own_guns/guns/'; FOV=120
def moves(p=None):
    """the game's own moves file (BW_MOVES = another one) -> {gun: {move: {'text': rows}}}"""
    v=json.load(open(p or os.environ.get('BW_MOVES') or MODS+'../blackwing_gun_moves/moves.json',encoding='utf-8'))['values']; o={}
    for k,t in v.items():
        if k[:2]!='g_': continue
        w=t.split(); o[k[2:]]={w[i]:{'text':' '.join(v['%s_%s_%d'%(w[i],w[i+1],n)] for n in range(int(w[i+2])))} for i in range(0,len(w),3)}
    return o
@functools.lru_cache(None)
def table():
    s=open(MODS+'blackwing_bo3guns/scripts/zm_blackwing_bo3guns.gsc',encoding='utf-8',errors='ignore').read()
    hop=dict(re.findall(r'level\.bw_rg_hop\["([^"]+)"\]\s*=\s*"([^"]+)"',s)); aim=dict(re.findall(r'level\.bw_rg_aimq\["([^"]+)"\]\s*=\s*"([^"]+)"',s))
    return hop,aim,moves()
def rot(p,y,r):
    """BO7 angles: nose down, turn left, right side down"""
    p,y,r=np.radians([p,y,r]); c,s=np.cos,np.sin
    return np.array([[c(y),-s(y),0],[s(y),c(y),0],[0,0,1]])@np.array([[c(p),0,s(p)],[0,1,0],[-s(p),0,c(p)]])@np.array([[1,0,0],[0,c(r),-s(r)],[0,s(r),c(r)]])
def track(t,part,kind):
    a=np.array(t['text'].split(),float).reshape(-1,7); x=a[-1,0]*part; v=np.array([np.interp(x,a[:,0],a[:,i]) for i in range(1,7)]); return v*np.array([.25]*3+[1]*3)*(.1 if kind=='f' else 1)
def states(k,view,fov=FOV):
    hop,aimq,tr=table(); h=[int(x) for x in hop.get(k,hop['-']).split()]; b=0 if fov<=100 else 6; m=np.clip((fov-(80 if fov<=100 else 100))/20,0,1)
    q=np.array(h[b:b+6])*(1-m)+np.array(h[b+6:b+12])*m; v=(view or '- - - 0 0 0 y 0 0').split(); a=np.array([q[5],float(v[7]),float(v[8]),0,0,0]); own=k in aimq
    if own: a=np.array([int(x) for x in aimq[k].split()[:6]],float)
    if not own and v[7]=='0' and v[8]=='0': a=np.array([*q[:3],q[3],q[4],0])
    q,a=q/10,a/10; base=lambda z,d=np.zeros(6):(z[:3]+d[:3],rot(z[4],z[3],z[5] if len(z)>5 and z is a else 0)@rot(*d[3:])); t=tr.get(k,{}); S={'hold':base(q),'aim':base(a)}
    if 'l' in t or 's' in t: S['run']=base(q,track(t['l'],.5,'l') if 'l' in t else track(t['s'],1,'s'))
    r=t.get('r') or t.get('e')
    if r:
        for i,p in enumerate((.25,.5,.75)): S['reload%d'%(i+1)]=base(q,track(r,p,'r'))
    return S
def weapon(d):
    """-> [(places, uv, faces, picture, colour)] without BO3's hands"""
    J=json.load(open(d+'/materials.json',encoding='utf-8'))['materials']; J={j.get('name'):j for j in J}; o=[]
    for m in G.C.read_cast(d+'/view.cast')['meshes']:
        if G.ishand(m['m']): continue
        x=(J.get(m['m']) or {}).get('albedo') or {}; o.append((np.reshape(m['vp'],(-1,3)).astype(float),np.reshape(m['u0'],(-1,2)),np.reshape(m['f'],(-1,3)).astype(int),os.path.join(d,x['path']) if x.get('path') else None))
    return o
def store(k,name,g,a,st,out,**more):
    z={}; meta=dict(more,key=k,name=name,parts=[],states={n:[list(map(float,o)),np.asarray(r).tolist()] for n,(o,r) in st.items()},fov=FOV)
    for i,(who,(p,u,f,t)) in enumerate([('gun',x) for x in g]+[('arm',x) for x in a]): z.update({'p%d'%i:p.astype(np.float32),'u%d'%i:np.asarray(u,np.float32),'f%d'%i:np.asarray(f,np.int32)}); meta['parts'].append([who,t])
    np.savez(os.path.join(out,k+'.npz'),meta=json.dumps(meta),**z); return meta
def make(k,out,d=None,view=None):
    d=d or OWN+k; j=json.load(open(d+'/gun.json',encoding='utf-8')); view=view or (j.get('hold') or {}).get('view'); g=weapon(d); P,err=G.pose(d+'/view.cast'); a,_=A.arms(P) if P else ([],{})
    return store(k,j['facts'].get('name',k),g,[(p*(1,G.WIDE,G.WIDE),u,f,t) for p,u,f,t in a],states(k,view),out)
if __name__=='__main__':
    out=sys.argv[1]; os.makedirs(out,exist_ok=True)
    for k in sys.argv[2:]: m=make(k,out); print(k,m['name'],len(m['parts']),list(m['states']),flush=True)
