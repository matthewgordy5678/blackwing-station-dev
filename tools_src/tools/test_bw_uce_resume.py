"""Offline checkpoint regression harness. Does not import the conversion driver or execute game tools."""
import ast, hashlib, json, os, sys, time, types, tempfile
from pathlib import Path
from unittest.mock import patch
def test_resume():
    D = Path(__file__).resolve().parent
    project = D.parent
    root = Path(tempfile.mkdtemp(prefix='uce_test_'))
    name = 'zm_demo'
    work = root / name
    g = dict(os=os, time=time, json=json, hashlib=hashlib, PROJECT=str(root), LIVE_OWN=str(root/'live'), HERE=str(root/'tools'),
             HOST_FF=str(root/'fake'/'host.ff'), OODLE=str(root/'fake'/'codec.fixture'), ROOT=str(root), LIVE_TIER=(), say=lambda *a:None,
             DEPS=types.SimpleNamespace(source_paths=lambda m:{}), guard=lambda m:[])
    def load(path, names, scope):
        src = path.read_text(encoding='utf-8-sig')
        compile(src,str(path),'exec')
        nodes = [n for n in ast.parse(src).body if
                 (isinstance(n, ast.FunctionDef) and n.name in names) or
                 (isinstance(n, ast.Assign) and getattr(n.targets[0],'id','') in names)]
        exec(compile(ast.Module(nodes,[]),str(path),'exec'),scope)
    load(D/'bw_uce.py',set('main _refresh_identity _sha jload jput checkpoint save_checkpoint work_of own_of _artifact_paths _stage_key _native_complete _outputs_present run_map write_report _RESOLUTION_INPUTS STAGE_INPUTS STAGE_OUTPUTS'.split()),g)
    job=types.ModuleType('bw_conversion_job')
    load(project/'tools/bw_conversion_job.py',{'checkpoint_can_resume','CACHEABLE'},vars(job))
    put=lambda p,v:g['jput'](str(p),v)
    read=lambda p:g['jload'](str(p))
    cp=work/'checkpoint.json'
    report=work/'conversion_report.json'
    rec=work/'recipes'/(name+'.json')
    out=work/'collision'/'mod.ff'
    own=Path(g['own_of'](str(work),name))
    put(own/'solid.json',{'boxes':[]})
    put(own/'recipe.json',{})
    put(rec,{'cell':497})
    calls=[]
    fail=False
    def pre(*a):
        calls.append('pre')
        return {'why':'test' if fail else ''},not fail
    def build(*a):
        calls.append('build')
        put(out,read(rec))
        return {'cell':read(rec)['cell']},True
    def verify(*a):
        calls.append('verify')
        val={'verdict':'PASS' if read(out)==read(rec) else 'FAIL','checks':[]}
        put(work/'validation.json',val)
        return val,val['verdict']=='PASS'
    g['STAGE_FN']=dict(preflight=pre,collision=build,verify=verify)
    g['STAGES']=tuple(g['STAGE_FN'])
    sp=types.SimpleNamespace(identity_for=lambda *a:{'fixture':True})
    def run(expected,rc=0,**kw):
        calls.clear()
        with patch.dict(sys.modules, bw_conversion_job=job,bw_convert_spine=sp):
            assert g['run_map'](name,**kw)==rc
        assert calls==expected,(calls,expected)
    full=['pre','build','verify']
    run(full)
    assert read(report)['verdict']=='PASS'
    for _ in range(2):
        run(['pre','verify'])
        row=read(cp)['stages']['collision']
        assert row['state']=='done' and row['evidence']=={'cell':497} and row['cached_at']
    put(rec,{'cell':529})
    assert g['write_report'](name)['verdict'] is None
    run(full)
    assert read(out)=={'cell':529}
    put(out,{'cell':123})
    run(full)
    fail=True
    run(['pre'],1)
    assert read(report)['verdict'] is None and read(report)['stages']['collision']['state']=='blocked'
    fail=False
    run(full)
    run(['pre'],through='preflight')
    assert read(report)['verdict'] is None
    run(full,force=True)
    put(out,{'cell':1})
    run(['verify'],1,only='verify',force=True)
    assert read(report)['verdict']=='FAIL'
    run(full)
    put(work/'validation.json',{'verdict':'tampered'})
    assert g['write_report'](name)['verdict'] is None
    print('Passed fresh, repeated resume, recipe change, tampered output, failed prerequisite, recovery, partial, forced, verify-only failure, stale verdict')
    native=work/'native'
    names=[name,'srv_'+name]
    mod={'own_map':{'name':name,'zones':names}}
    put(native/'mod.json',mod)
    rows=[]
    for n in names:
        path=native/'map'/(n+'.ff')
        put(path,{'fixture':n})
        rows.append(dict(zone=n,checks_ok=True,bytes=path.stat().st_size,sha256=g['_sha'](path)))
    put(native/'build_report.json',dict(mod_json=mod,zones=rows))
    assert g['_native_complete'](native)
    path.write_bytes(b'x'*path.stat().st_size)
    assert not g['_native_complete'](native)
    key=lambda s:g['_stage_key'](name,str(work),s,read(cp))
    for field in ('HOST_FF','OODLE'):
        original=g[field]
        def keys():
            return key('place'),key('collision'),key('materials')
        absent=keys()
        put(Path(original),{'fixture':1})
        first=keys()
        assert first==keys()
        put(Path(original),{'fixture':2})
        changed=keys()
        g[field]=str(root/'second'/Path(original).name)
        put(Path(g[field]),{'fixture':2})
        moved=keys()
        assert all(len(set(values))==4 for values in zip(absent[:2],first[:2],changed[:2],moved[:2]))
        assert absent[2]==first[2]==changed[2]==moved[2]
        g[field]=original
        assert keys()==changed
    print('Passed host and codec presence, same-size edits, path changes and unrelated stage stability')
    k=key('native')
    put(root/'data'/'native_names.json',{name:{'template':'zm_test'}})
    assert key('native')!=k
    k=key('place')
    put(root/'data'/'recipes'/(name+'.json'),{'at':[0,0,1]})
    assert key('place')!=k
    print('Passed native manifest, same-size corruption, template change, project recipe change')
    
    sp.identity_for=lambda *a:{'fixture':'v2'}
    run(full)
    run(['pre','verify'])
    g['guard']=lambda m:['simulated hold']
    run([],1,only='native')
    assert read(cp)['stages']['native']['guard'] and read(report)['verdict'] is None
    print('Passed tool upgrade, unchanged second run, simulated native safety hold')


    import argparse, shutil, struct
    g.update(argparse=argparse, __doc__='test', stage_verify=verify)
    sp.identity_for=lambda *a:{'fixture':'standalone'}
    with patch.dict(sys.modules, bw_convert_spine=sp):
        assert g['main'](['verify',name])==0
    saved=read(cp)
    assert saved['identity']=={'fixture':'standalone'}
    assert saved['stages']['verify']['key']==g['_stage_key'](name,str(work),'verify',saved)
    table=root/'data2'/'pictures.json'
    backup=root/'backup'
    g.update(SUBS=str(table), BACKUP=str(backup), shutil=shutil)
    load(D/'bw_uce_resolve.py',{'apply_picture_subs'},g)
    row=dict(state='substitute_found',missing_picture='one',candidate='source',material='wall')
    apply=g['apply_picture_subs']
    apply([row],dry=True)
    assert not table.exists()
    apply([row])
    assert read(table)['one']['use']=='source' and not backup.exists()
    before=table.read_bytes()
    apply([dict(row,missing_picture='two')])
    assert next(backup.iterdir()).read_bytes()==before and len(read(table))==2

    core=types.SimpleNamespace(EXIT_OUT=None,DOOR_GAP=None)
    g.update(CORE=core)
    load(D/'re'/'bw_geometry_builder.py',{'_survey','check_flags','apply_recipe'},g)
    recipe=dict(host_zone='other.ff',solid='test',at=[0,0,0],slots={'529':16})
    flags=g['check_flags']
    assert flags(recipe,False,True)[0] and not flags(recipe,False,False)[0]
    assert flags(dict(recipe,nav_survey='../bad'),False,True)[0]
    assert not flags(dict(recipe,host_zone='zm_sat_firefly.ff'),False,True)[0]
    g['apply_recipe'](dict(recipe,nav_survey='other'))
    assert core.NAV_SURVEY=='other'
    g['apply_recipe'](recipe)
    assert core.NAV_SURVEY is None
    load(D/'re'/'bw_map_recipe.py',{'_cell_list_at','find_cell_list','build'},g)
    scan=g['find_cell_list']
    cells=list(range(501,526))
    data=struct.pack('<25I',*cells)
    assert scan(data,0,len(data),[525])==[(0,cells)]
    assert scan(bytes([255])*4+data,0,104,[])==[(4,cells)]
    assert not scan(data,0,99,[])
    assert not scan(struct.pack('<25I',*(cells[:-1]+[524])),0,100,[])
    g.update(solid_bounds=lambda _:([0]*3,[1]*3,[0]*3),cells_covered=lambda *_:[516],
             host_cell_list=lambda *a,**kw:(list(enumerate(cells,1)),cells))
    built=g['build'](str(own/'solid.json'),'other.ff',[0]*3,name,None)
    assert built['slots']=={'516':16} and built['_derived']['host_cells_available']==25
    print('Passed standalone identity, first write, backup, survey isolation, unique cells and slot numbering')


    import math
    g['math']=math
    stair=dict(x=[1,21],y0=0,landing=30,rise=10,tread=20,bottom=200,top_z=300,end_z=250)
    door=dict(recipe,stair=stair,door_gap=[0,-10,20,0],exit_out=[11,-150,251])
    assert not flags(door,True)[0]
    for bad in (dict(stair,top_z=None),dict(stair,end_z=320),dict(stair,rise=0),dict(stair,top_z='inf')):
        assert flags(dict(door,stair=bad),True)[0]
    g['apply_recipe'](door)
    scope=vars(core).copy()
    load(D/'re'/'bw_kino_coll3_build.py',{'stairs'},scope)
    steps=scope['stairs'](core.STAIR_TOP_Z,core.STAIR_END_Z)
    assert [r['middle'][2]+r['size'][2]/2 for r in steps]==[300,290,280,270,260,250]

    load(D/'bw_uce.py',{'stage_source','stage_solid'},g)
    g.update(LIVE_OWN=str(root/'live'),guard=lambda m:[])
    g['STAGE_FN']=dict(source=g['stage_source'],solid=g['stage_solid'])
    g['STAGES']=('source','solid')
    def simulate(m,action,folder):
        calls.append(action)
        put(own/('recipe.json' if action=='read' else 'solid.json'),{'version':version})
        return {'exit':0}
    g['_run_own_map']=simulate
    version=1
    sp.identity_for=lambda *a:{'version':version}
    run(['read','solid'])
    run([])
    version=2
    run(['read','solid'])
    assert all(read(own/f)['version']==2 for f in ('recipe.json','solid.json'))
    run([])
    scope={'J':job,'os':os,'__file__':str(D/'bw_convert_spine.py')}
    vars(job).update(os=os,hashlib=hashlib)
    load(D/'bw_conversion_job.py',{'tool_hashes','sha256_file'},vars(job))
    load(D/'bw_convert_spine.py',{'TOOLS_USED','tool_hashes'},scope)
    for tool in ('bw_coll_build','re/bw_map_recipe','bw_native_collision_contract','bw_converter_modules','bw_collision_auto','re/bw_geometry_builder','re/bw_kino_coll3_build'):
        path=root/(tool+'.py')
        path.parent.mkdir(exist_ok=True)
        path.write_text('first')
        first=scope['tool_hashes'](root)
        path.write_text('second')
        assert first[tool]!=scope['tool_hashes'](root)[tool]
    print('Passed custom stair elevations, stale plan regeneration, cache hits and builder changes')


    for file in ('own_map_texture_subs','own_map_model_subs','own_map_substitution_decisions','asset_hub_bo7_index'):
        for version in (1,2):
            prior={stage:key(stage) for stage in ('deps','resolve','materials','verify')}
            put(root/'data'/(file+'.json'),{'version':version})
            for stage,old in prior.items():
                assert (key(stage)!=old)==(stage!='materials' or file=='own_map_texture_subs')
    scope.update(now=lambda:'fixture')
    job.SCHEMA_JOB='fixture'
    load(D/'bw_convert_spine.py',{'SCHEMA_REPORT','_OK','build_report'},scope)
    fixture=types.SimpleNamespace(job_id='demo',asset_type='map',name=name,source={},identity={})
    def verdict(*statuses):
        return scope['build_report'](fixture,[dict(status=status) for status in statuses])['verdict']
    assert verdict()=='INCOMPLETE'
    for status in ('unavailable','planned','skipped','gapped','unknown'):
        assert verdict(status)==verdict('executed',status)=='INCOMPLETE'
    assert verdict('executed','delegated','cached')=='PASS'
    assert verdict('blocked','planned')=='GATED' and verdict('blocked','failed')=='FAIL'
    scope.update(_tokens=lambda n:['door'],OBJECT_NOUNS={'door'},_score=lambda a,b:3 if b.startswith('door') else 0)
    load(D/'bw_uce_resolve.py',{'best_model'},scope)
    best=scope['best_model']
    assert best('door',['door1','door2'])==best('door',['door2','door1'])==(None,3)
    assert best('door',['door1','door1','other'])==('door1',3)
    print('Passed substitution and index invalidation, helper hashes, verdicts and model ties')


    scope.update(json=json, time=time, shutil=shutil, BACKUP=str(backup), MODEL_SUBS=str(root/'models.json'))
    load(D/'bw_uce_resolve.py',{'revalidate_models','apply_model_subs'},scope)
    table=Path(scope['MODEL_SUBS'])
    auto=dict(bo7_model='door1',score=3,evidence='asset_hub_bo7_index.json')
    manual=dict(auto,manual=True)
    put(table,{'maps':{name:{'old':auto,'manual':manual},'other':{'old':auto}}})
    original=table.read_bytes()
    apply=scope['apply_model_subs']
    assert not apply(name,[],names=[])['quarantined']
    assert not apply(name,[],names=['door1'])['quarantined']
    assert apply(name,[],dry=True,names=['door1','door2'])['quarantined']=={'old':'tied'}
    assert table.read_bytes()==original
    apply(name,[],names=['door1','door2'])
    result=read(table)
    assert result['maps'][name]=={'manual':manual} and result['maps']['other']['old']==auto
    assert result['review'][name]['old']==[dict(previous=auto,reason='tied')]
    assert not apply(name,[],names=['door1','door2'])['quarantined']
    assert next(backup.glob('own_map_model_subs.*')).read_bytes()==original
    print('Passed persisted tie, manual preservation, missing index, dry run, backup and repeat checks')


if __name__ == '__main__':
    test_resume()
