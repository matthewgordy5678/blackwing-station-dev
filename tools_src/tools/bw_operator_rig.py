"""Append an unweighted right-hand attachment to offline Blackwing CAST exports.

A tagged hand export supplies a real transform. A rigid, wrist-centred fit adopts
the target finger frame. It is a retargeted socket, not a native game rig claim.
"""
from pathlib import Path
import hashlib,json,struct
import numpy as np
from scipy.spatial.transform import Rotation
import semodel_reader
import custom_ff_core as C
import bo3_character_to_ff as X

TAG='tag_weapon_right'
WRIST='j_wrist_ri'
def read(p):
    return json.loads(p.read_text(encoding='utf-8-sig'))
def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()
def write(p,data):
    p.write_text(json.dumps(data,indent=2,ensure_ascii=False),encoding='utf-8')

def socket(skel,hands):
    names={b['name']:i for i,b in enumerate(skel)}
    if TAG in names or len(names)!=len(skel) or len(skel)>=255: raise ValueError('expected an unambiguous base skeleton')
    ref={b['name']:b for b in semodel_reader.read(str(hands),meshes=False)['bones']}
    marks=['j_'+finger+'_ri_1' for finger in ('index','mid','ring','pinky','thumb')]
    src=np.array([ref[n]['world_pos'] for n in marks])-ref[WRIST]['world_pos']
    wrist=skel[names[WRIST]]
    dst=np.array([skel[names[n]]['wp'] for n in marks])-wrist['wp']
    u,s,v=np.linalg.svd(dst.T @ src)
    fit=u @ np.diag([1,1,np.sign(np.linalg.det(u @ v))]) @ v
    rms=float(np.sqrt(np.mean(np.sum((src @ fit.T-dst)**2,axis=1))))
    if not np.isfinite(rms) or rms>2 or s[-1]<1e-6:raise ValueError('hand landmarks incompatible')
    rotations=[]
    for i,b in enumerate(skel):
        if not -1<=b['parent']<i:raise ValueError('bad hierarchy')
        rotations.append((rotations[b['parent']] if b['parent']>=0 else np.eye(3)) @ X.rot(b['lr']))
    delta=fit @ (np.array(ref[TAG]['world_pos'])-ref[WRIST]['world_pos'])
    inv=rotations[names[WRIST]].T
    tag=dict(name=TAG,parent=names[WRIST],wp=(wrist['wp']+delta).tolist(),lp=(inv @ delta).tolist(),
             lr=Rotation.from_matrix(inv @ fit @ X.rot(ref[TAG]['world_rot'])).as_quat().tolist())
    return tag,dict(reference=hands.name,sha256=sha(hands),landmarks=marks,fit_rms_cm=rms,parent=WRIST,
                    method='rigid wrist-relative hand retarget',runtime_verified=False)

def _prop(k,v):
    if isinstance(v,str):return C._prop(k,'s',v)
    if v.ndim==2 and v.dtype==np.float32 and v.shape[1] in (2,3,4):
        return C._prop(k,'v%d'%v.shape[1],v)
    t=next((t for t,dt in C._NP.items() if v.dtype==dt and len(t)==1),None)
    if not t or v.ndim!=1:raise ValueError('unsupported CAST property: '+k)
    return C._prop(k,t,v)
def _serialize(n):
    return C._node(n['id'],n['hash'],[_prop(k,v) for k,v in n['props'].items()],[_serialize(k) for k in n['kids']])
def _all(n):
    yield n
    for k in n['kids']:yield from _all(k)

def append_socket(src,dst,skel):
    tree=X.read_cast_tree(src)
    header=struct.pack('<IIII',0x74736163,1,1,0)
    if header+_serialize(tree)!=src.read_bytes():raise ValueError('lossy source roundtrip: '+str(src))
    nodes=list(_all(tree))
    skeleton,=[n for n in nodes if n['id']==C.CAST['skeleton']]
    tag=skel[-1]
    bones=skeleton['kids']
    if [x['props']['n'] for x in bones]!=[x['name'] for x in skel[:-1]]:raise ValueError('source hierarchy mismatch')
    extra=dict(id=C.CAST['bone'],hash=max(n['hash'] for n in nodes)+1,kids=[],
               props=dict(n=TAG,p=np.array([tag['parent']],dtype=np.uint32),
                          lp=np.asarray([tag['lp']],dtype=np.float32)*X.CM,lr=np.asarray([tag['lr']],dtype=np.float32)))
    bones.append(extra)
    dst.write_bytes(header+_serialize(tree))
    out=X.read_cast_tree(dst)
    rig,=[n for n in _all(out) if n['id']==C.CAST['skeleton']]
    if rig['kids'].pop()['props']['n']!=TAG or header+_serialize(out)!=src.read_bytes():
        raise ValueError('export modified existing data')
    return validate_rig(dst,skel)['vertices']

def validate_rig(path, reference, *, material_names=None, vertices=None, require_tag=True):
    """One structural check for batch output, MCP evidence and handoff verification."""
    bones,meshes=X.read(str(path))
    if [(b[0], b[1]) for b in bones] != [(b['name'].lower(), b['parent']) for b in reference]:
        raise ValueError('hierarchy drift')
    tags=[i for i,x in enumerate(bones) if x[0]==TAG]
    if require_tag and (tags != [len(reference)-1] or bones[bones[-1][1]][0]!=WRIST):
        raise ValueError('missing or ambiguous weapon attachment')
    for bone,ref in zip(bones,reference):
        if not np.allclose(bone[3],np.array(ref['lp'])*X.CM,atol=1e-5) or not np.allclose(bone[4],ref['lr'],atol=1e-5):
            raise ValueError('bind transform drift')
    if tags and not np.allclose(bones[tags[0]][2],np.array(reference[tags[0]]['wp'])*X.CM,atol=.005):
        raise ValueError('socket position drift')
    if not meshes: raise ValueError('empty model')
    count=0
    for m in meshes:
        n=len(m['vp'])
        count+=n
        if not n or not all(len(m[k])==n and np.isfinite(m[k]).all() for k in ('vp','vn','u0')):
            raise ValueError('invalid positions, normals or UVs')
        if m['f'].size==0 or m['f'].min()<0 or m['f'].max()>=n: raise ValueError('invalid faces')
        if material_names is not None and m['m'] not in material_names: raise ValueError('unknown material')
        w=m['wv'].reshape(n,4)
        idx=m['wb'].reshape(n,4)
        if idx.max()>=len(bones) or (tags and np.any(idx==tags[0])):
            raise ValueError('invalid bone indices or weighted attachment')
        if not np.isfinite(w).all() or (w<0).any() or not np.allclose(w.sum(axis=1),1,atol=.001):
            raise ValueError('invalid weights')
    if vertices is not None and count!=vertices: raise ValueError('vertex count drift')
    return dict(bones=len(bones),meshes=len(meshes),vertices=count,weapon_tag=bool(tags))

def export(pack,made,reference,hands,out):
    if out.resolve().is_relative_to(made.resolve()) or out.resolve().is_relative_to(pack.parent.resolve()):
        raise ValueError('separate output required')
    rows=read(pack)['characters']
    if len({h['idx'] for h in rows})!=len(rows) or len({h['model'] for h in rows})!=len(rows):raise ValueError('ambiguous pack')
    base=read(reference)
    tag,fit=socket(base,hands)
    skel=base+[tag]
    out.mkdir(parents=True,exist_ok=True)
    write(out/'skeleton.json',skel)
    manifest=dict(pack=pack.parent.name,source_sha256=sha(pack),socket=fit,skeleton_sha256=sha(out/'skeleton.json'),characters=[])
    for h in rows:
        slug,model=h['slug'],h['model']
        if not all(x and x.isascii() and x.replace('_','').isalnum() for x in (slug,model)):raise ValueError('bad name')
        src=made/slug/(model+'.cast'); dst=out/slug/src.name
        if not src.resolve().is_relative_to(made.resolve()) or not dst.resolve().is_relative_to(out.resolve()):raise ValueError('bad path')
        metadata=read(src.with_name('character.json'))
        if metadata['model']!=model or metadata['idx']!=h['idx']:raise ValueError('metadata drift')
        dst.parent.mkdir(exist_ok=True)
        count=append_socket(src,dst,skel)
        if count!=h['verts']:raise ValueError('vertex mismatch')
        row=dict(idx=h['idx'],slug=slug,model=model,cast=dst.relative_to(out).as_posix(),sha256=sha(dst),source_sha256=sha(src),
                 bones=len(skel),verts=count,attachment=TAG,attachment_index=len(base),skeleton_sha256=manifest['skeleton_sha256'])
        manifest['characters'].append(row)
        metadata.update(attachment=TAG,attachment_index=len(base),skeleton_sha256=manifest['skeleton_sha256'])
        write(dst.with_name('character.json'),metadata)
    write(out/'manifest.json',manifest)
    return manifest
