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
    g = dict(os=os, time=time, json=json, hashlib=hashlib, PROJECT=str(root), HERE=str(root/'tools'),
             HOST_FF=str(root/'fake'/'host.ff'), ROOT=str(root), LIVE_TIER=(), say=lambda *a:None,
             DEPS=types.SimpleNamespace(source_paths=lambda m:{}), guard=lambda m:[])
    def load(path, names, scope):
        src = path.read_text(encoding='utf-8-sig')
        compile(src,str(path),'exec')
        nodes = [n for n in ast.parse(src).body if
                 (isinstance(n, ast.FunctionDef) and n.name in names) or
                 (isinstance(n, ast.Assign) and getattr(n.targets[0],'id','') in names)]
        exec(compile(ast.Module(nodes,[]),str(path),'exec'),scope)
    load(D/'bw_uce.py',set('_sha jload jput checkpoint save_checkpoint work_of own_of _artifact_paths _stage_key _native_complete _outputs_present run_map write_report STAGE_INPUTS STAGE_OUTPUTS'.split()),g)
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


if __name__ == '__main__':
    test_resume()
