"""the game's own part colours painted into a material's colour picture; needs colours.json (colours.py + getm2.py), writes only below ./baked"""
import json,os,re,numpy as np
from PIL import Image
W='I:/Blackwing_Work/specialists_1225/'; D=['E:/zm_bo7_propmatch/gw/%s/bo3/images/'%x for x in ('specialists_1225_masks2','specialists_1225_masks')]
C=json.load(open(W+'colours.json'))
if 'mtl_c_t7_nomad_body1_pants_skin1' in C: C['mtl_c_t7_nomad_body1_pants_skin1']['mask']='i_c_t7_nomad_pants_m1'
os.makedirs(W+'baked',exist_ok=True)
def bake(name,m,side,base):
    """-> True when painted. Table colour where the mask says so, the material's own tint elsewhere (tints are linear light)"""
    n=name.lower(); r=C.get(n) or (C.get(n+'_skin1') if '_nomad_' in n else None); rel=(m.get('albedo') or {}).get('path'); p=rel and side.img(rel)
    if not r or not p or not r['on']&7: return False                    # no channel is on: nothing to paint
    a=np.asarray(Image.open(p).convert('RGBA'),np.float32).copy(); h,w=a.shape[:2]
    q=next((d+r['mask']+'.png' for d in D if r['mask'] and os.path.isfile(d+r['mask']+'.png')),None)
    if q: k=np.asarray(Image.open(q).convert('RGB').resize((w,h),Image.BILINEAR),np.float32)/255
    else:                                                                # shared "everything" picture: the first channel that is on
        k=np.zeros((h,w,3),np.float32); k[...,next(i for i in range(3) if r['on']>>i&1)]=1
    k*=np.array([r['on']>>i&1 for i in range(3)],np.float32); s=k.sum(-1,keepdims=True); k/=np.maximum(s,1e-3); s=(s>.06).astype(np.float32); k*=s     # the soft edge of the picture keeps the part's colour (white lines)
    al=a[...,3:]/255; t=np.array((1,1,1) if base is None else base,np.float32)
    c=np.array(r['c'],np.float32)/255
    for i in range(3):                                                   # 0 0 0 = nothing set there: the material's own tint, dark cloth when it has none
        if not c[i].any(): c[i]=t if t.min()<.9 else .03
    T=(1-s)*((1-al)+al*t)+k@c
    a[...,:3]=np.clip(a[...,:3]*T**(1/2.2),0,255); a[...,3]=255
    o=W+'baked/%s.png'%n; Image.fromarray(a.astype(np.uint8),'RGBA').save(o); m['albedo']=dict(m['albedo'],path=o); m['alpha']='opaque'; m.pop('color_tint',None); return True
