"""Build and validate operator-level file bindings, without touching a running game."""
from pathlib import Path
import re
from bw_operator_rig import read, sha, write, TAG
from bw_operator_materials import verify_pack

# Prefer another version of the same hero. The remaining choices reuse a bank
# from the closest available speaking role, with faction as a secondary key.
def role(name):
    for regex, label in [
        (r'DROID|MAGNAGUARD|DARK TROOPER|HK-47','droid'),
        (r'WOOKIEE|CHEWBACCA','wookiee'),
        (r'CLONE|COMMANDO|CAPTAIN REX|ARC TROOPER|^BOSS$|^FIXER$|^SCORCH$|^SEV$','clone'),
        (r'FETT|DJARIN|MERCENARY','bounty hunter'),
        (r'TROOPER|PILOT|OFFICER|DRIVER|VANGUARD|SPY','soldier'),
        (r'LEIA|PADME|HERA|SABINE|BO-KATAN|JAN ORS|SATELE|MARA JADE|AHSOKA|AAYLA|TAVION|LANA BENIKO','female lead'),
        (r'VADER|MAUL|DOOKU|PALPATINE|MALGUS|DESANN|SITH','dark fighter'),
        (r'SOLO|LANDO|THERON|FYYAR','pilot'),
    ]:
        if re.search(regex,name):return label
    return 'fighter'

def voice_book(catalogue, plan):
    """who speaks with which bank -> what pick_voice needs"""
    heroes={h['idx']:h for h in read(catalogue)['heroes'] if h['idx']>0}
    ops=read(plan)['ops']
    valid={code for code,bank in ops.items() if any(bank['slots'].values())}
    provenance=Path(plan).with_name('operator_fallbacks.json')
    fallbacks=read(provenance) if provenance.is_file() else {}
    def authored(h):
        return bool(h.get('voice')) and fallbacks.get(str(h['idx']),{}).get('bank')!=h['voice']
    donors=[h for h in heroes.values() if authored(h) and h['voice'] in valid]
    return dict(heroes=heroes,ops=ops,valid=valid,authored=authored,donors=donors)

def pick_voice(h, book):
    """the bank of one character: their own when it is matched already, else the nearest role of the same side"""
    donors,valid,ops=book['donors'],book['valid'],book['ops']
    def key(h):
        name=h['row']['name'].split(' (')[0].upper()
        return {'PRINCESS LEIA':'LEIA ORGANA','DARTH VADER, CLOAKED':'DARTH VADER'}.get(name,name)
    original=book['authored'](h)
    side=h['row']['side']
    def rank(d):
        return (key(h)==key(d),role(key(h))==role(key(d)),side==d['row']['side'],
                h['row']['grp']==d['row']['grp'],-d['idx'])
    # No dedicated soldier banks exist. Prefer troops of the same side,
    # instead of allowing a generic group number to select an unrelated role.
    pool=donors
    if role(key(h))=='soldier':
        preferred='clone' if side=='LIGHT' else 'bounty hunter'
        pool=[d for d in donors if d['row']['side']==side and role(key(d))==preferred] or donors
    donor=h if original else max(pool,key=rank)
    if donor['voice'] not in valid:raise ValueError('voice plan lacks assigned dialogue')
    basis='original' if original else 'same character' if key(h)==key(donor) else 'archetype' if role(key(h))==role(key(donor)) else 'faction'
    if basis=='faction' and side!=donor['row']['side']:raise ValueError('no suitable fallback')
    return dict(idx=h['idx'],voice=donor['voice'],original=original,basis=basis,
                donor=donor['idx'],faction=side,role=role(key(h)),bank_hero=ops[donor['voice']]['hero'])

def voice_rows(pack, catalogue, plan):
    book=voice_book(catalogue,plan)
    output=[]
    for c in read(pack)['characters']:
        h=book['heroes'][c['idx']]
        if h['row']['name']!=c['name']:raise ValueError('roster drift')
        output.append(pick_voice(h,book))
    return output

def bind(pack, made, rig, material_dir, catalogue, plan, anim, coop, *, check_loader=True):
    """Create a combined export. Original game files and original CAST files stay unchanged."""
    from collections import Counter
    pack,made,rig,material_dir=map(Path,(pack,made,rig,material_dir))
    stages=read(rig/'manifest.json')
    if stages['source_sha256']!=sha(pack) or stages['skeleton_sha256']!=sha(rig/'skeleton.json'):
        raise ValueError('source version mismatch')
    skeleton=read(rig/'skeleton.json')
    if skeleton[-1]['name']!=TAG or skeleton[skeleton[-1]['parent']]['name']!='j_wrist_ri':
        raise ValueError('no attachment')
    ids=[x['idx'] for x in read(pack)['characters']]
    def keyed(rows,key):
        result={r[key]:r for r in rows}
        if len(result)!=len(rows) or set(result)!=set(ids):raise ValueError('inconsistent operator IDs')
        return result
    entries=keyed(stages['characters'],'idx')
    bodies=keyed(read(coop)['appearance'],'id')
    mapping=read(anim)
    idle,=[r for r in mapping['mappings'] if r['bo3_intent']=='character_idle']
    if 'character_idle' in mapping['unmapped_intents'] or not idle['bo7_xanim']:raise ValueError('idle unresolved')
    path=material_dir/'materials.json'
    checks=verify_pack(path,pack,made,check_loader=check_loader)
    mats={r['name']:r for r in read(path)['materials']}
    voices=voice_rows(pack,catalogue,plan)
    by_id=keyed(voices,'idx')
    used=Counter()
    writes=[]
    for idx in ids:
        row=entries[idx]
        cast=(rig/row['cast']).resolve()
        if not cast.is_relative_to(rig.resolve()) or sha(cast)!=row['sha256']:raise ValueError('export drift')
        item=read(cast.with_name('character.json'))
        if item['idx']!=idx or item['model']!=bodies[idx]['resolved_body'] or item['skeleton_sha256']!=stages['skeleton_sha256']:
            raise ValueError('operator mismatch')
        rows=[mats[r['name']] for r in item['rows']]
        used.update(r['name'] for r in rows)
        item.update(rows=rows,voice=by_id[idx]['voice'],voice_binding=by_id[idx],
                    animation_bindings={'character_idle':dict(clip=idle['bo7_xanim'],skeleton_sha256=stages['skeleton_sha256'],mode='stock substitution')},
                    coop=bodies[idx])
        writes.append((cast.with_name('character.json'),item))
    if set(used)!=set(mats) or any(n!=1 for n in used.values()):raise ValueError('material assignment mismatch')
    for p,item in writes:write(p,item)
    write(material_dir/'voices.json',dict(assignments=voices,plan_sha256=sha(plan)))
    info=dict(offline_only=True,native_verified=False,operators=len(ids),idle=idle['bo7_xanim'],
              idle_count=len(ids),materials=checks,voices=dict(Counter(r['basis'] for r in voices)),
              skeleton_sha256=stages['skeleton_sha256'],metadata={p.parent.name:sha(p) for p,_ in writes})
    write(rig/'bindings.json',info)
    return info

def validate_exports(root, pack, reference, made, *, enriched=True):
    """Cross-check actual CAST headers through the local Ghidra adapter and validate all links."""
    import sys, subprocess, json
    from collections import Counter
    from bw_operator_rig import validate_rig
    import custom_ff_core as core
    req=dict(jsonrpc='2.0',id=1,method='tools/call',params=dict(name='ghidra_cast_layout',arguments={}))
    cmd=[sys.executable,'-I','-B',str(root/'review_mcp.py')]
    reply=json.loads(subprocess.check_output(cmd,input=json.dumps(req)+'\n',text=True,timeout=30))
    layouts=json.loads(reply['result']['content'][0]['text'])['records']
    def fields(f,name):
        rec=layouts[name]
        buf=f.read(rec['size'])
        if len(buf)!=rec['size']:raise ValueError('truncated '+name)
        offsets=list(rec['offsets'].values())+[rec['size']]
        return [int.from_bytes(buf[a:b],'little') for a,b in zip(offsets,offsets[1:])]
    skel=read(reference)
    results=[]
    if enriched:
        binding=read(made/'bindings.json')
        handoff=read(made/'manifest.json')
        if sha(pack)!=handoff['source_sha256'] or sha(reference)!=binding['skeleton_sha256']:
            raise ValueError('pack or reference drift')
        expected={h['idx']:h for h in handoff['characters']}
    for h in read(pack)['characters']:
        p=made/h['slug']/(h['model']+'.cast')
        item=dict(id=h['idx'],model=h['model'],issues=[])
        results.append(item)
        try:
            if not p.resolve().is_relative_to(made.resolve()):raise ValueError('outside export root')
            with p.open('rb') as f:
                if tuple(fields(f,'CastHeader'))!=(0x74736163,1,1,0):raise ValueError('header')
                nid,size,_,_,_=fields(f,'CastNode')
                if nid!=core.CAST['root'] or size+16!=p.stat().st_size:raise ValueError('root')
            meta=p.with_name('character.json')
            data=read(meta)
            if data['idx']!=h['idx'] or data['model']!=h['model']:raise ValueError('metadata mismatch')
            item.update(validate_rig(p,skel,vertices=h['verts'],require_tag=enriched,
                                     material_names={r['name'] for r in data['rows']}))
            if enriched:
                if sha(meta)!=binding['metadata'][h['slug']] or sha(p)!=expected[h['idx']]['sha256']:
                    raise ValueError('unverified file change')
                idle=data['animation_bindings']['character_idle']
                if idle['clip']!=binding['idle'] or idle['skeleton_sha256']!=sha(reference):
                    raise ValueError('animation mismatch')
                if data['coop']['resolved_body']!=h['model'] or data['coop']['id']!=h['idx']:
                    raise ValueError('co-op mismatch')
                item.update(idle=idle['clip'],voice=data['voice'],voice_basis=data['voice_binding']['basis'],
                            coop_code=data['coop']['code'],materials=len(data['rows']),sha256=sha(p))
        except (KeyError,ValueError,IndexError,OSError,TypeError) as exc:
            item['issues'].append(str(exc)[:200])
    if not results or len({h['id'] for h in results})!=len(results):raise ValueError('invalid export roster')
    return dict(scope='Blackwing offline CAST exports only',export_root=str(made),live_verified=False,
                checked=len(results),clean=sum(not x['issues'] for x in results),
                flags=dict(Counter(v for x in results for v in x['issues'])),results=results)
