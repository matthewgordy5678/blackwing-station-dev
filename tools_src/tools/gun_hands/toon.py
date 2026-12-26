"""toon.py <out> key ...: the Toontown weapons without the cartoon gloves, in BO7 hands"""
import sys,os,json; H=os.path.dirname(os.path.abspath(__file__)); sys.path[:0]=[H,H+'/../../staged/toontown_1224']
import re,numpy as np, grip as G, arms as A, scene as S
from gags_table import T
_s=open(H+'/../../staged/toontown_1224/make_gags.py',encoding='utf-8').read(); _n={'np':np}; exec(_s[_s.index('def rot('):_s.index('def glb(')]+_s[_s.index('def held('):_s.index('def loose(')],_n); held=_n['held']
D='D:/zm_bo7_work/toontown_1224/ff/_own_guns/guns/'; NEW={'broken_tv': (0.65, -5, 2), 'bugle': (0.52, 0, 0), 'chattering_teeth': (0.65, 0, 0), 'elephant': (0.52, 0, 0), 'flowerpot': (0.42, 0, 0), 'fog_horn': (0.42, 0, 0), 'grand_piano': (0.65, 0, 0), 'megaphone': (0.42, 0, 0), 'opera_singer': (0.65, 0, 0), 'party_cannon': (0.65, 0, 0), 'safe': (0.52, -5, 2), 'sandbag': (0.52, 0, 0), 'tesla_coil': (0.42, 0, 0), 'wedding_cake': (0.52, 0, 0), 'zap_radio': (0.65, 0, 0)}       # key -> size and place of our own (scale, forward, up): filled by the checks
def dots(g):
    P,N=[],[]
    for p,u,f,t in g:
        a,b,c=(p[f[:,i]] for i in range(3)); n=np.cross(b-a,c-a); ar=np.linalg.norm(n,axis=1); ok=ar>1e-6; k=np.clip((ar[ok]*8).astype(int),1,60); i=np.repeat(np.flatnonzero(ok),k); r=np.random.default_rng(1).random((len(i),2)); r=np.where(r.sum(1,keepdims=True)>1,1-r,r); P.append(a[i]+(b-a)[i]*r[:,:1]+(c-a)[i]*r[:,1:]); N.append((n/np.maximum(ar,1e-9)[:,None])[i])
    P,N=np.concatenate(P),np.concatenate(N); return P,N
def make(k,out):
    q=T[k[3:]]; d=D+k; j=json.load(open(d+'/gun.json',encoding='utf-8')); g=[]; J={m['name']:m for m in json.load(open(d+'/materials.json'))['materials']}
    for m in G.C.read_cast(d+'/view.cast')['meshes']:
        if '_hand_' in m['m']: continue
        x=(J.get(m['m']) or {}).get('albedo') or {}; g.append((np.reshape(m['vp'],(-1,3)).astype(float)/(1,G.WIDE,G.WIDE),np.reshape(m['u0'],(-1,2)),np.reshape(m['f'],(-1,3)).astype(int),d+'/'+x['path'] if x.get('path') else None))
    al=np.concatenate([p for p,*_ in g]); p0,_,_=held(q[6],q[8],np.array([[0,0,0],[1,1,1.]])); box=np.array([al.min(0),al.max(0)])-p0; p0,more,hs=held(q[6],q[8],box)
    sc,df,du=NEW.get(k[3:],(1,0,0)); g=[((p-p0)*sc+p0,u,f,t) for p,u,f,t in g]; P,N=dots(g); c=(P.min(0)+P.max(0))/2; bad=((P-c)*N).sum(1); N=N*(1 if (bad>0).mean()>.5 else -1)
    # an outward side for thin and open things: away from the nearest middle line
    if q[6]=='palm':                                                            # a pie without an underside: the palm still belongs below it
        lo,hi=P[:,2].min(),P[:,2].max(); m=np.hypot(P[:,0]-c[0],P[:,1]-c[1])<1.1
        if m.any() and np.percentile(P[m][:,2],8)>lo+.5: low=P[:,2]<lo+.45*(hi-lo); P,N=P[low],N[low]; r=np.random.default_rng(2).normal(size=(900,2)); r=r/np.linalg.norm(r,axis=1)[:,None]*np.random.default_rng(3).random((900,1))**.5*.36*np.ptp(P[:,:2],axis=0).min(); P=np.concatenate([P,np.c_[c[0]+r[:,0],c[1]+r[:,1],np.full(900,lo)]]); N=np.concatenate([N,np.tile([0,0,-1.],(900,1))]); pass
    pose,touch={},{}
    for h in hs:
        s='ri' if h[0] else 'le'; at=np.array(h[3],float); at=(at-p0)*sc+p0; o,t=A.grab(s,h[1],h[2],at,h[4],(P,N)); pose.update(o); touch[s]=t
    a,_=A.arms(None,[('ri' if h[0] else 'le') for h in hs],pose); mv=np.array([df,0,du]); g=[(p+mv,*r) for p,*r in g]; a=[(p+mv,*r) for p,*r in a]
    hop=re.search(r'bwt_add\("%s\|.*?\|(?:[^|]*\|){12}([-0-9 ]+)\|([-0-9 ]+)"'%k,SRC); 
    if hop: S.table()[0][k]=hop[1].strip(); (hop[2].strip()!='-') and S.table()[1].__setitem__(k,hop[2].strip())
    if k[3:] in NEW:
        LIVE.setdefault(k,[int(x) for x in S.table()[0][k].split()]); b=back(k); S.table()[0][k]=' '.join(str(int(LIVE[k][i]-(b[i%6]*10 if i%6<3 else 0)*0+(b[2]*10 if i%6==2 else 0))) for i in range(18))
        if k in S.table()[1] and k not in AIMED: q_=S.table()[1][k].split(); q_[2]=str(int(int(q_[2])+b[2]*10)); S.table()[1][k]=' '.join(q_); AIMED.add(k)
    W=(1,G.WIDE,G.WIDE); g=[(p*W,*r) for p,*r in g]; a=[(p*W,*r) for p,*r in a]; S.table()[2][k]=moves(q[6],q[5][3]); return S.store(k,q[0],g,a,S.states(k,j['hold']['view']),out,touch=touch)
LIVE,AIMED={},set()
def back(k):
    """a thing with a new size: the script still lowers it by its old amount; the model itself goes up by that much"""
    return np.array([0,0,-LIVE[k][14]/10]) if k in LIVE else np.zeros(3)
def moves(style,reload_):
    """our own moves for things BO3 never had, in the text the gun script already reads: 1/100 s, forward left up (1/4 inch), nose turn roll"""
    two=style in ('two_palm','two'); row=lambda *r:{'text':' '.join(' '.join(map(str,x)) for x in r)}; z=(0,0,0,0,0,0); run=(-6,0,-14,4,0,0) if two else (-8,6,-12,-6,14,-10); a=np.array(run); T=max(80,reload_*10); f=lambda x:int(T*x)
    return {'s':row((0,*z),(12,*(a*.6).astype(int)),(33,*run)),'l':row((0,*run),(16,*(a+(0,4,-3,1,2,2))),(33,*run),(50,*(a+(0,-4,-3,1,-2,-2))),(66,*run)),'o':row((0,*run),(16,*(a*.4).astype(int)),(33,*z)),
            'r':row((0,*z),(f(.22),-4,-2,-7,4,0,-5),(f(.4),-6,-3,-11,7,0,-8),(f(.6),-6,-1,-12,7,0,6),(f(.84),0,0,3,-6,0,3),(T,*z))}
SRC=open(S.MODS+'bw_toontown/scripts/zm_blackwing_toontown.gsc',encoding='utf-8',errors='ignore').read()
if __name__=='__main__':
    for k in sys.argv[2:]: m=make(k,sys.argv[1]); print(k,{s:{f:round(v,2) for f,v in t.items()} for s,t in m['touch'].items()},flush=True)
