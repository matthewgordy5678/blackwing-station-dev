"""Source-preserving batch packaging built on bo3_map_intermediate.build_package."""
from __future__ import annotations
import hashlib, json, os, shutil, sys, time
from pathlib import Path
HERE=Path(__file__).resolve().parent
if str(HERE) not in sys.path: sys.path.insert(0,str(HERE))
import bo3_map_intermediate as intermediate
import bw_compat

def _hash(path):
 h=hashlib.sha256()
 with Path(path).open('rb') as f:
  for chunk in iter(lambda:f.read(1024*1024),b''): h.update(chunk)
 return h.hexdigest()

def convert_project(source_root, output_root, cancel=None, progress=None, dependency_roots=None):
 src=Path(source_root).resolve(strict=True)
 if src == Path(src.anchor):
  raise ValueError("Refusing to scan a filesystem root. Select a specific editable map project folder.")
 out=Path(output_root).resolve()
 if out == src or src in out.parents:
  raise ValueError("Output folder must be outside the original map project; source files are read-only.")
 out.mkdir(parents=True,exist_ok=True)
 inventory=bw_compat.discover_project(src); maps=[Path(x) for x in inventory['maps']]
 manifest_path=out/'batch_manifest.json'; old={}
 if manifest_path.is_file():
  try: old=json.loads(manifest_path.read_text(encoding='utf-8')).get('source_hashes',{})
  except Exception: old={}
 reports=[]; hashes={}; started=time.time(); total=len(maps)
 if progress: progress(0,total,"Indexing source and shared asset roots")
 asset_index=intermediate.build_dependency_index(maps,[src,*[Path(r).resolve(strict=True) for r in (dependency_roots or [])]]) if maps else None
 for i,mp in enumerate(maps,1):
  if cancel and cancel(): reports.append({"map":str(mp),"status":"cancelled"}); break
  asset_roots=[Path(r).resolve(strict=True) for r in (dependency_roots or [])]
  key=str(mp.relative_to(src)); dep=intermediate.dependency_scan(mp,[src,*asset_roots],asset_index=asset_index)
  dep_hashes={}
  for row in dep.get('dependencies',[]):
   candidate=Path(row['source_path'])
   if candidate.is_file(): dep_hashes[str(candidate.relative_to(src)) if candidate.is_relative_to(src) else str(candidate)]=_hash(candidate)
  signature=hashlib.sha256(json.dumps({'map':_hash(mp),'dependencies':dep_hashes},sort_keys=True).encode()).hexdigest()
  hashes[key]=signature; target=(out/Path(key)).with_suffix('.bwmap.zip')
  target.parent.mkdir(parents=True,exist_ok=True)
  if old.get(key)==signature and target.is_file():
   reports.append({"map":key,"status":"unchanged","package":str(target),"sha256":signature})
  else:
   try:
    staged=target.with_name(target.stem+'.building.zip'); staged.unlink(missing_ok=True)
    result=intermediate.build_package(mp,staged,source_root=src,asset_roots=asset_roots,asset_index=asset_index)
    os.replace(staged,target)
    reports.append({"map":key,"status":"converted","package":str(target),"sha256":signature,
      "dependencies":len(result.get('dependencies',[])),"unresolved":len(result.get('unresolved_references',[])),
      "playable":False,"native_loading_verified":False})
   except Exception as e:
    reports.append({"map":key,"status":"failed","error":str(e)})
  if progress: progress(i,total,key)
 batch={"schema":"blackwing.batch_conversion/1","source_root":str(src),"output_root":str(out),
   "dependency_roots":[str(Path(r).resolve()) for r in (dependency_roots or [])],
   "inventory_counts":inventory['counts'],"source_hashes":hashes,"maps":reports,
   "gsc_function_reports":[bw_compat.scan_gsc_functions(a['path']) for a in inventory['assets'] if a['kind']=='script' and Path(a['path']).suffix.lower() in {'.gsc','.csc'}],
   "native_bo7_export":"blocked_unverified_backend","started_unix":started,"duration_seconds":round(time.time()-started,2),
   "script_translation":"source preserved; no verified GSC/CSC semantic translator","assets_substituted":[]}
 # A batch is one menu registration, not one entry per editable room file.
 # The record is additive metadata only; native loading and in-game menu hooks
 # remain disabled until a supported backend has been verified.
 batch["selector_registration"]=bw_compat.selector_registration(src, [str(m) for m in maps])
 tmp=manifest_path.with_suffix('.tmp'); tmp.write_text(json.dumps(batch,indent=2),encoding='utf-8'); os.replace(tmp,manifest_path)
 return batch

if __name__=='__main__':
 import argparse
 ap=argparse.ArgumentParser(); ap.add_argument('source'); ap.add_argument('--out',required=True); ap.add_argument('--asset-root',action='append',default=[]); a=ap.parse_args()
 report=convert_project(a.source,a.out,progress=lambda i,n,m:print(f'[{i}/{n}] {m}',flush=True),dependency_roots=a.asset_root)
 print(json.dumps({"maps":len(report['maps']),"converted":sum(x['status']=='converted' for x in report['maps']),"failed":sum(x['status']=='failed' for x in report['maps']),"manifest":str(Path(a.out)/'batch_manifest.json')},indent=2))
