"""Append an unweighted right-hand attachment to offline Blackwing CAST exports.

A tagged hand export supplies a real transform. A rigid, wrist-centred fit adopts
the target finger frame. It is a retargeted socket, not a native game rig claim.
"""
from pathlib import Path
import hashlib,json,re,struct
import numpy as np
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

def quat(m):
    """a rotation matrix as x, y, z, w (what scipy's Rotation gives, without scipy)"""
    u,_s,v=np.linalg.svd(np.asarray(m,float))
    m=u @ v                                          # the nearest clean rotation
    if np.linalg.det(m)<0:raise ValueError('a mirrored bone has no rotation')
    d=[m[0,0],m[1,1],m[2,2],np.trace(m)]
    i=int(np.argmax(d))
    q=np.empty(4)
    if i==3:
        q[:]=m[2,1]-m[1,2],m[0,2]-m[2,0],m[1,0]-m[0,1],1+d[3]
    else:
        j,k=(i+1)%3,(i+2)%3
        q[i],q[j],q[k],q[3]=1-d[3]+2*m[i,i],m[j,i]+m[i,j],m[k,i]+m[i,k],m[k,j]-m[j,k]
    return q/np.linalg.norm(q)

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
             lr=quat(inv @ fit @ X.rot(ref[TAG]['world_rot'])).tolist())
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


# ---- Call of Duty: Ghosts models (import_sources.ghosts_folder) through the same checks ------------------------------------------
WEAPON_ROOT=('tag_weapon','j_gun','tag_weapon_right')
RESEARCH=Path(r'F:/Blackwing_Projects/OperatorResearch/build')

def read_export(path):
    """the text file of the Mod Tools (.xmodel_export), read by the Cross-Game Porter, in the shape of read_model.
    This format is in inches, CAST and SEModel exports are in centimetres"""
    import cross_porter_core as XPC
    m=XPC.read_xmodel_export(path)
    bones=[]
    for b in m.bones:
        if b.parent>=len(bones):raise ValueError('a bone stands before its parent: '+b.name)
        W=np.eye(4)
        W[:3,:3],W[:3,3]=np.array(b.axes,float).T,np.array(b.pos)/X.CM   # its X, Y and Z lines are the axes
        L=np.linalg.inv(bones[b.parent][5]) @ W if b.parent>=0 else W
        bones.append([b.name.lower(),b.parent,W[:3,3].copy(),L[:3,3].copy(),quat(L[:3,:3]),W])
    meshes=[]
    for k in sorted({f[1] for f in m.faces}):                    # one mesh per material; a corner is a place with its normal and UV
        rows,f={},[]
        for _obj,mat,c in m.faces:
            if mat==k:f.append([rows.setdefault((v,n,uv),len(rows)) for v,n,_col,uv in c])
        w=max(len(m.verts[v][1]) for v,_n,_uv in rows)
        wt=[m.verts[v][1]+[(m.verts[v][1][0][0],0.)]*(w-len(m.verts[v][1])) for v,_n,_uv in rows]
        meshes.append(dict(vp=np.array([m.verts[v][0] for v,_n,_uv in rows],np.float32)/np.float32(X.CM),vn=np.array([n for _v,n,_uv in rows],np.float32),
                           u0=np.array([uv for _v,_n,uv in rows],np.float32),f=np.array(f,np.int64),mi=np.array([w]),
                           wb=np.array([[b for b,_x in r] for r in wt]).reshape(-1),wv=np.array([[x for _b,x in r] for r in wt],float).reshape(-1),
                           m=m.materials[k][0] if k<len(m.materials) else None))
    return bones,meshes

def read_model(path):
    """CAST, SEModel or .xmodel_export in the one shape X.read gives: bones [name, parent, world place, local place, local turn, matrix], meshes"""
    path=str(path)
    if path.lower().endswith('.cast'):
        return X.read(path)
    if path.lower().endswith('.xmodel_export'):
        return read_export(path)
    r=semodel_reader.read(path)
    bones=[]
    for b in r['bones']:
        i=b['parent']
        if i>=len(bones):raise ValueError('a bone stands before its parent: '+b['name'])
        M=np.eye(4)
        if 'local_pos' in b:
            M[:3,:3],M[:3,3]=X.rot(b['local_rot']),b['local_pos']
            W=bones[i][5] @ M if i>=0 else M
        else:
            M[:3,:3],M[:3,3]=X.rot(b['world_rot']),b['world_pos']
            W=M
        L=np.linalg.inv(bones[i][5]) @ W if i>=0 else W
        bones.append([b['name'].lower(),i,W[:3,3].copy(),L[:3,3].copy(),quat(L[:3,:3]),W])
    meshes=[]
    for m in r['meshes']:
        n=m['verts']
        if not n:continue
        q=dict(vp=np.array(m['positions'],np.float32),vn=np.array(m['normals'] if m['normals'] else np.zeros((n,3)),np.float32),
               u0=np.array(m['uvs'] if m['uvs'] else np.zeros((n,2)),np.float32),f=np.array(m['indices'],np.int64).reshape(-1,3))
        if m['weights'] and m['max_influence']:
            w=np.array(m['weights'],float)
            q.update(mi=np.array([w.shape[1]]),wb=w[...,0].astype(int).reshape(-1),wv=w[...,1].reshape(-1))
        k=m['materials'][0] if m['materials'] else -1
        q['m']=r['materials'][k] if 0<=k<len(r['materials']) else None
        meshes.append(q)
    return bones,meshes

def port_model(srcs,model,dst,skel,refs,own=False,prefix=None,only=None):
    """models (a body, then its head) on the given skeleton -> CAST. own = the model keeps its own bones.
    A source is a file or an already read (bones, meshes). prefix = the name in front of the materials (default: the model's);
    only = numbers of the sources that are written, the others just place it (bw_port)"""
    surfs,body=[],None
    for no,src in enumerate(srcs):
        bones,meshes=read_model(src) if isinstance(src,(str,Path)) else src
        if body is None:body=bones
        else:X.put_on(body,bones,meshes)
        if only is not None and no not in only:continue
        # nothing may hang on the attachment: such corners go to the hand it sits on
        rt=[(i,np.eye(3),np.zeros(3)) for i in range(len(bones))] if own else X.retarget(bones,[b for b in skel if b['name']!=TAG])
        for m in meshes:
            if m['m'] is None:raise ValueError('a mesh has no material')
            name=C.material_name(prefix or model,m['m'])
            if name not in refs:continue
            p,n,wb,wv=X.bind(m,rt)
            if wb.shape[1]<4:                                    # under 4 bones in the whole model
                gap=((0,0),(0,4-wb.shape[1]))
                wb,wv=np.pad(wb,gap,'edge'),np.pad(wv,gap)
            p=p*X.CM
            f,_=C.orient_faces(p,n,m['f'])
            for old,ff in C.split_surface(len(p),f):
                surfs.append((p[old],n[old],m['u0'][old],ff,name,wb[old],wv[old]))
    if not surfs:raise ValueError('no surface with a colour picture')
    dst.parent.mkdir(parents=True,exist_ok=True)
    X.write_cast(str(dst),model,surfs,{k:v for k,v in refs.items() if any(s[4]==k for s in surfs)},skel)

def port_ghosts(folder,out,log=print,reference=None,colour=None):
    """operators, weapons, Cryptids, drill and hive of a Ghosts export folder -> CAST + DDS + the checks of rig-results.json.
    What does not belong to a kind (a Cryptid has no hand for a gun) reads "not applicable" and never counts as passed.
    Heads are joined when their name fits a body. -> the results (also <out>/rig-results.json)"""
    from collections import Counter
    import import_sources as IS, bw_operator_materials as MAT, seanim_reader
    out=Path(out)
    out.mkdir(parents=True,exist_ok=True)
    reference=Path(reference or RESEARCH/'rig'/'skeleton.json')
    skel=read(reference) if reference.is_file() else None
    binding=read(reference.with_name('bindings.json')) if skel and reference.with_name('bindings.json').is_file() else {}
    idle=binding.get('idle') if skel and binding.get('skeleton_sha256')==sha(reference) else None
    bank=reference.parent.parent/'materials'/'voices.json'
    voices=read(bank)['assignments'] if bank.is_file() else []
    voice=next((v for v in voices if v['original'] and v['role']=='clone' and v['faction']=='LIGHT'),None)       # soldiers of the same side, as in bw_operator_handoff
    names={n:IS.ghosts_kind(n) for n in folder['models']}
    clips={}
    for n,p in folder['anims'].items():
        try:clips[n]=set(x.lower() for x in seanim_reader.read(p)['names'])
        except (OSError,ValueError) as e:log('%s: %s'%(n,e))
    rows=[]
    for name in sorted(n for n,k in names.items() if k!='prop'):
        kind=names[name]
        if kind=='operator' and re.match(r'(mp_)?head_',name):continue
        row=dict(id=len(rows)+1,model=name,kind=kind,issues=[],notes=[])
        rows.append(row)
        try:
            srcs=[folder['models'][name]]
            if kind=='operator':
                rest=re.sub(r'^(mp_|sp_)?(fullbody|body|character|char)_','',name)
                head=next((h for h in ('head_'+rest,'mp_head_'+rest) if h in names),None)
                if head:srcs.append(folder['models'][head])
                elif 'fullbody' not in name:row['notes'].append('no head with a fitting name')
            data=[read_model(p) for p in srcs]
            bones=data[0][0]
            refs,flags,states={},{},Counter()
            for m in {m['m'] for _b,ms in data for m in ms if m['m']}:
                key=C.material_name(name,m)
                made,rec=MAT.iw6_material(key,IS.ghosts_pictures(m,folder),out/'textures',colour)
                if rec['flags']:flags[m]=rec['flags']
                states.update(rec['states'].values())
                if made:refs[key]=dict(albedo=made['albedo']['path'],normal=made['normal']['path'],roughness=made['roughness']['path'],ao=made['occlusion']['path'])
                else:row['issues'].append('material without its colour picture: '+m)
            row.update(materials=len(refs),texture_flags=flags,texture_states=dict(states))
            person=kind=='operator'
            if person and skel is None:raise ValueError('the 82 bone reference skeleton is not on this PC: '+str(reference))
            target=skel if person else [dict(name=b[0],parent=b[1],wp=b[2].tolist(),lp=b[3].tolist(),lr=np.asarray(b[4]).tolist()) for b in bones]
            if not target:raise ValueError('no skeleton')
            if len(target)>255:raise ValueError('more than 255 bones')
            dst=out/kind/name/(name+'.cast')
            port_model(srcs,name,dst,target,refs,own=not person)
            row.update(validate_rig(dst,target,material_names=set(refs),require_tag=person) if person or TAG not in [b['name'] for b in target] else _own_tag(dst,target,refs))
            mine={b['name'] for b in target}
            fit=[n for n,q in clips.items() if len(q & mine)>.5*len(q) and len(q)>1]
            row['animations']=len(fit)
            if person:
                row.update(idle=idle,voice=voice and voice['voice'],voice_basis='archetype' if voice else None)
                if not idle:row['issues'].append('no idle bound: bindings.json and the skeleton do not belong together')
                if not voice:row['issues'].append('no fallback voice')
            else:
                row.update(idle='not applicable',voice='not applicable')
                if kind=='weapon':
                    row['weapon_tag']=any(t in mine for t in WEAPON_ROOT)
                    if not row['weapon_tag']:row['issues'].append('no attachment bone (%s)'%', '.join(WEAPON_ROOT))
                    if 'tag_flash' not in mine:row['notes'].append('no muzzle bone tag_flash')
                else:
                    row['weapon_tag']='not applicable'
                    own=[n for n in fit if 'idle' in n]
                    row['own_idle']=own[0] if own else None
                    if kind=='cryptid' and not own:row['notes'].append('no idle animation of its own in the export')
            row.update(cast=dst.relative_to(out).as_posix(),sha256=sha(dst))
        except (OSError,ValueError,KeyError,IndexError,TypeError,C.BadInput) as e:
            row['issues'].append('%s: %s'%(type(e).__name__,str(e)[:200]))
        log('%s %s: %s'%(kind,name,'; '.join(row['issues']) or 'clean'))
    result=dict(scope='Call of Duty: Ghosts exports, offline files only',live_verified=False,checked=len(rows),clean=sum(not r['issues'] for r in rows),
                kinds=dict(Counter(r['kind'] for r in rows)),flags=dict(Counter(i.split(':')[0] for r in rows for i in r['issues'])),results=rows)
    write(out/'rig-results.json',result)
    return result

def _own_tag(path,skel,refs):
    """a gun or creature that has a bone of this name itself: the same check without the rule for people"""
    count=0
    bones,meshes=X.read(str(path))
    if [b[0] for b in bones]!=[b['name'] for b in skel]:raise ValueError('hierarchy drift')
    for m in meshes:
        w=m['wv'].reshape(len(m['vp']),4)
        if m['m'] not in refs or not np.isfinite(m['vp']).all() or not np.allclose(w.sum(1),1,atol=.001) or m['wb'].max()>=len(bones):raise ValueError('invalid surface')
        count+=len(m['vp'])
    return dict(bones=len(bones),meshes=len(meshes),vertices=count,weapon_tag=True)
