#!/usr/bin/env python3
# bw_sequential_pack_build.py - guarded sequential pack builder (does NOT run unless --run is passed)
# Usage: python tools/bw_sequential_pack_build.py --packs-dir F:/bw_p0_run/kino_v1041_split_256 --name-prefix kmod_bw_kino_v1041_ --map kino --start 1 --end 1 --run
import argparse, subprocess, sys, os, json, hashlib, datetime, shutil
ap=argparse.ArgumentParser()
ap.add_argument('--packs-dir', required=True)
ap.add_argument('--name-prefix', required=True)
ap.add_argument('--map', default='kino')
ap.add_argument('--start', type=int, default=1)
ap.add_argument('--end', type=int, default=1)
ap.add_argument('--min-c-gb', type=float, default=15)
ap.add_argument('--min-f-gb', type=float, default=30)
ap.add_argument('--run', action='store_true', help='Actually run builds. Without this, dry-run only.')
a=ap.parse_args()
ROOT=os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
GUARD=os.path.join(ROOT,'tools','bw_resource_guard.py')
PACKER=os.path.join(ROOT,'tools','re','bw_universal_packer.py')
def sha(p):
    h=hashlib.sha256()
    with open(p,'rb') as f:
        for c in iter(lambda:f.read(1024*1024),b''): h.update(c)
    return h.hexdigest()
def guard():
    r=subprocess.run([sys.executable,GUARD,'--min-c-gb',str(a.min_c_gb),'--min-f-gb',str(a.min_f_gb),'--json'],capture_output=True,text=True)
    print(r.stdout.strip())
    return r.returncode==0
packs=[]
for i in range(a.start,a.end+1):
    p=os.path.join(a.packs_dir,f'pack_{i:02d}')
    if not os.path.isdir(p): raise SystemExit(f'missing {p}')
    packs.append((i,p))
print('packs', [i for i,_ in packs])
if not a.run:
    print('DRY RUN (pass --run after owner approval + preflight pass).')
    sys.exit(0)
for i,p in packs:
    if not guard(): raise SystemExit('STOP: resource guard failed')
    lock=os.environ.get('BW_ACTS_LOCK_PATH') or r'E:\Blackwing_Temp\acts.lock'
    if os.path.exists(lock): raise SystemExit(f'STOP: lock exists {lock}')
    name=f"{a.name_prefix}p{i:02d}"
    cmd=[sys.executable,PACKER,'build','--map',a.map,'--stage',p,'--name',name,'--resume']
    env=os.environ.copy(); env['TMP']=r'F:\Blackwing_Builds\tmp'; env['TEMP']=r'F:\Blackwing_Builds\tmp'; env['BW_MIN_BUILD_FREE_GB']=str(a.min_f_gb)
    print('BUILD',name,p)
    r=subprocess.run(cmd,cwd=ROOT,env=env)
    if r.returncode!=0: raise SystemExit(f'STOP: pack_{i:02d} failed exit {r.returncode}')
    # checkpoint (main register FF only)
    reg=os.path.join(p,'build','register','fastfiles')
    ff=None
    if os.path.isdir(reg):
        for fn in os.listdir(reg):
            if fn.lower()==f'{name.lower()}.ff':
                ff=os.path.join(reg,fn); break
    if not ff:
        for root,ds,fs in os.walk(os.path.join(p,'build')):
            for f in fs:
                if f.lower()==f'{name.lower()}.ff': ff=os.path.join(root,f); break
    rr=os.path.join(p,'build','register','model-registration-report.json')
    names_count=script=0
    if os.path.exists(rr):
        try:
            d=json.load(open(rr)); names_count=len(d.get('names',[])); script=d.get('scriptStringsAdded',0)
        except Exception: pass
    # 2026-12-20 (claude_2): a pack is ok only when every cast was registered. pack_17 of the 12-19 Kino run had one
    # compile-bo7-model step exit 1, 255 of 256 names, and was still checkpointed ok=True and its step dirs cleaned.
    cdir=os.path.join(p,'casts')
    expected=len([f for f in os.listdir(cdir) if f.lower().endswith('.cast')]) if os.path.isdir(cdir) else None
    pack_ok=bool(ff) and os.path.isfile(ff) and bool(expected) and names_count==expected   # an empty pack is never ok
    ck={'schema':'blackwing.pack-checkpoint/1','generated_at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'pack':f'pack_{i:02d}','name':name,'ok':pack_ok,'expected_models':expected,'names_registered':names_count,'scriptStringsAdded':script,'ff':ff,'ff_sha256':sha(ff) if ff and os.path.exists(ff) else None,'ff_bytes':os.path.getsize(ff) if ff and os.path.exists(ff) else None}
    out=os.path.join(p,'build','checkpoint.json')
    os.makedirs(os.path.dirname(out),exist_ok=True)
    open(out,'w').write(json.dumps(ck,indent=2))
    print('CHECKPOINT',json.dumps(ck))
    if not pack_ok: raise SystemExit(f'STOP: pack_{i:02d} registered {names_count} of {expected} models; step folders kept for diagnosis (see linker.log for the non-zero exit)')
    # approved scratch cleanup after hash-verified checkpoint (keep register/ + checkpoint.json)
    if ck.get('ff_sha256') and os.path.exists(out):
        bdir=os.path.join(p,'build')
        freed=0
        for name2 in os.listdir(bdir):
            full=os.path.join(bdir,name2)
            if name2=='register' or name2=='checkpoint.json':
                continue
            if os.path.isdir(full) and (name2.startswith('x') or name2 in ('compile-bo7-material','new-project')):
                sz=0
                for r,ds,fs in os.walk(full):
                    for fn in fs:
                        try: sz+=os.path.getsize(os.path.join(r,fn))
                        except: pass
                shutil.rmtree(full, ignore_errors=False)
                freed+=sz
        print('CLEANUP_FREED_GB', round(freed/1024**3,2))
        # post-cleanup guard
        if not guard(): raise SystemExit('STOP: insufficient space after approved cleanup')
print('ALL DONE')
