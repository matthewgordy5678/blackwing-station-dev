"""kino.py: the 87 BO3 guns of the packs, straight from BO3's own hold (only files already on this PC)"""
import os,re,json,functools,numpy as np
import grip as G, arms as A, scene as S, bo3_weapon_pack as W, bo3_gun_to_ff as F
V=G.V; R='E:/zm_bo7_propmatch/gw/'; M=R+'bo3_models/bo3/models/'
GUNS={k:v for g in W.PACKS.values() for k,v in g.items()}
def views():
    s=open(S.MODS+'blackwing_bo3guns/scripts/zm_blackwing_bo3guns.gsc',encoding='utf-8',errors='ignore').read(); return dict(re.findall(r'"([a-z0-9_]+)",\s*"([-a-z0-9]+ [-a-z0-9]+ [-a-z0-9]+ -?\d+ -?\d+ -?\d+ \w -?\d+ -?\d+)"',s))
VW=views()
def make(k,out):
    b,nm=GUNS[k][:2]; gun=next(M+'wpn_%s_%s'%(b,x) for x in ('view','world') if os.path.isdir(M+'wpn_%s_%s'%(b,x))); mag=next((M+'wpn_%s_mag_%s'%(b,x) for x in ('view','world') if os.path.isdir(M+'wpn_%s_mag_%s'%(b,x))),None)
    ms,wh=V.hold(M+V.HANDS,gun,V.curves(R+'bo3_view_anims/bo3/anims/vm_%s_idle.cast'%W.MOVE[k]),0,mag); H=os.path.normcase(M+V.HANDS); g=[]; sides={}
    for p,n,u,f,m,d in ms:
        if os.path.normcase(d)==H: continue
        q=sides.setdefault(d,F.Side(d)); a=((q.mats.get(m) or {}).get('albedo') or {}).get('path'); f=np.asarray(f); f=f[(p[f][...,0]>W.NEAR).any(1)]
        if len(f): g.append((np.asarray(p)*(1,G.WIDE,G.WIDE),np.asarray(u),f,a if a and os.path.isabs(a) else os.path.join(d,a) if a else None))
    P={}
    for n,m in wh.items(): m=m.copy(); m[:3,3]/=2.54; P[n]=m
    a,_=A.arms(P); a=[(p*(1,G.WIDE,G.WIDE),u,f,t) for p,u,f,t in a]; return S.store(k,nm,g,a,S.states(k,VW.get(k)),out)
