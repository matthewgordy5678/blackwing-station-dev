"""Source-preserving batch packaging built on bo3_map_intermediate.build_package."""
from __future__ import annotations
import hashlib, json, os, shutil, sys, time
from pathlib import Path
from zipfile import BadZipFile, ZipFile
HERE=Path(__file__).resolve().parent
if str(HERE) not in sys.path: sys.path.insert(0,str(HERE))
import bo3_map_intermediate as intermediate
import bw_compat

def _hash(path):
 h=hashlib.sha256()
 with Path(path).open('rb') as f:
  for chunk in iter(lambda:f.read(1024*1024),b''): h.update(chunk)
 return h.hexdigest()

def _package_is_valid(package, expected_package_hash, source_map):
 """Validate a cached package before reusing or reporting it as ready.

 A filename alone is not evidence that the last build completed.  The cache
 record must contain the package digest, the archive must open, and its embedded
 source identity must still match the map being converted.  This is an offline
 package-integrity check; it does not imply that BO7 can load the package.
 """
 package=Path(package)
 if not package.is_file() or not isinstance(expected_package_hash,str) or len(expected_package_hash)!=64:
  return False
 try:
  if _hash(package)!=expected_package_hash.casefold(): return False
  with ZipFile(package) as archive:
   names=archive.namelist()
   if len(names)!=len(set(names)) or 'map_intermediate.json' not in names: return False
   manifest=json.loads(archive.read('map_intermediate.json').decode('utf-8-sig'))
  if not isinstance(manifest,dict): return False
  identity=manifest.get('map')
  if not isinstance(identity,dict): return False
  return identity.get('source_sha256')==_hash(source_map)
 except (OSError, BadZipFile, KeyError, TypeError, ValueError, UnicodeError, json.JSONDecodeError):
  return False

def _resolve_roots(dependency_roots):
 """Resolve shared asset roots, naming a missing one instead of a bare WinError 2."""
 roots=[]
 for r in (dependency_roots or []):
  try: roots.append(Path(r).resolve(strict=True))
  except (FileNotFoundError,NotADirectoryError) as e:
   raise FileNotFoundError(f'Dependency root is missing: {r}') from e
 return roots

def convert_project(source_root, output_root, cancel=None, progress=None, dependency_roots=None, selected_maps=None):
 src=Path(source_root).resolve(strict=True)
 if src == Path(src.anchor):
  raise ValueError("Refusing to scan a filesystem root. Select a specific editable map project folder.")
 out=Path(output_root).resolve()
 if out == src or src in out.parents:
  raise ValueError("Output folder must be outside the original map project; source files are read-only.")
 try:
  import storage_manager as _sm
 except ImportError:
  _sm=None
 if _sm is not None:
  _sm.require_space(out, _sm._SPACE_MINIMUMS["conversion_gb"], "batch conversion output")
 out.mkdir(parents=True,exist_ok=True)
 inventory=bw_compat.discover_project(src); discovered_maps=[Path(x).resolve() for x in inventory['maps']]
 if selected_maps is None:
  maps=discovered_maps
 else:
  requested=[]
  for candidate in selected_maps:
   selected=Path(candidate).expanduser().resolve(strict=True)
   if not selected.is_file() or selected.suffix.casefold()!='.map':
    raise ValueError(f'Selected map must be an existing editable .map file: {candidate}')
   try: selected.relative_to(src)
   except ValueError as exc: raise ValueError(f'Selected map is outside the source project: {candidate}') from exc
   requested.append(selected)
  requested_keys=[str(p).casefold() for p in requested]
  if len(requested_keys)!=len(set(requested_keys)):
   raise ValueError('Selected map list contains duplicate files.')
  discovered_by_key={str(p).casefold():p for p in discovered_maps}
  missing=[str(p) for p in requested if str(p).casefold() not in discovered_by_key]
  if missing: raise ValueError('Selected .map file was not found in the discovered project inventory: '+', '.join(missing))
  wanted=set(requested_keys)
  maps=[p for p in discovered_maps if str(p).casefold() in wanted]
  if not maps: raise ValueError('No editable Radiant .map files were selected.')
 manifest_path=out/'batch_manifest.json'; old={}; old_rows={}
 if manifest_path.is_file():
  try:
   old_manifest=json.loads(manifest_path.read_text(encoding='utf-8'))
   if not isinstance(old_manifest,dict): raise ValueError('batch manifest is not an object')
   old=old_manifest.get('source_hashes',{})
   if not isinstance(old,dict): raise ValueError('source_hashes is not an object')
   manifest_rows=old_manifest.get('maps',[])
   if not isinstance(manifest_rows,list): raise ValueError('maps is not a list')
   old_rows={row.get('map'):row for row in manifest_rows if isinstance(row,dict)}
  except Exception: old={}; old_rows={}
 reports=[]; hashes={}; started=time.time(); total=len(maps)
 if progress: progress(0,total,"Indexing source and shared asset roots")
 extra_roots=_resolve_roots(dependency_roots)
 asset_index=intermediate.build_dependency_index(maps,[src,*extra_roots]) if maps else None
 for i,mp in enumerate(maps,1):
  if cancel and cancel(): reports.append({"map":str(mp),"status":"cancelled"}); break
  asset_roots=list(extra_roots)
  key=str(mp.relative_to(src)); dep=intermediate.dependency_scan(mp,[src,*asset_roots],asset_index=asset_index)
  dep_hashes={}
  for row in dep.get('dependencies',[]):
   candidate=Path(row['source_path'])
   if candidate.is_file(): dep_hashes[str(candidate.relative_to(src)) if candidate.is_relative_to(src) else str(candidate)]=_hash(candidate)
  signature=hashlib.sha256(json.dumps({'cache_schema':'blackwing.batch_cache/2','map':_hash(mp),
    'dependencies':dep_hashes},sort_keys=True,separators=(',',':')).encode()).hexdigest()
  hashes[key]=signature; target=(out/Path(key)).with_suffix('.bwmap.zip')
  target.parent.mkdir(parents=True,exist_ok=True)
  previous=old_rows.get(key,{})
  cached_ok=(old.get(key)==signature and _package_is_valid(target,previous.get('package_sha256'),mp))
  if cached_ok:
   reports.append({"map":key,"status":"unchanged","package":str(target),"sha256":signature,
     "source_signature":signature,"package_sha256":previous['package_sha256'],
     "package_integrity":"verified_archive_hash_and_source_manifest"})
  else:
   staged=target.with_name(target.stem+'.building.zip')
   try:
    staged.unlink(missing_ok=True)
    result=intermediate.build_package(mp,staged,source_root=src,asset_roots=asset_roots,asset_index=asset_index)
    package_hash=_hash(staged)
    if not _package_is_valid(staged,package_hash,mp):
     raise ValueError('built package failed archive/hash/source-manifest verification')
    os.replace(staged,target)
    reports.append({"map":key,"status":"converted","package":str(target),"sha256":signature,
      "source_signature":signature,"package_sha256":package_hash,
      "package_integrity":"verified_archive_hash_and_source_manifest",
      "dependencies":len(result.get('dependencies',[])),"unresolved":len(result.get('unresolved_references',[])),
      "playable":False,"native_loading_verified":False})
   except Exception as e:
    staged.unlink(missing_ok=True)
    reports.append({"map":key,"status":"failed","error":str(e)})
   except BaseException:
    # Ctrl+C / exit mid-build: never leave a partial staging zip; the previous verified
    # package is untouched because os.replace never ran.
    staged.unlink(missing_ok=True)
    raise
  if progress: progress(i,total,key)
 batch={"schema":"blackwing.batch_conversion/1","source_root":str(src),"output_root":str(out),
   "dependency_roots":[str(Path(r).resolve()) for r in (dependency_roots or [])],
   "inventory_counts":inventory['counts'],"selected_map_count":len(maps),
   "selection_mode":"project_all_maps" if selected_maps is None else "explicit_map_selection",
   "selected_map_paths":[str(m) for m in maps],"source_hashes":hashes,"maps":reports,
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
