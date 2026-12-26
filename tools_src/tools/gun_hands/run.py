"""run.py <work folder> all|key ...: every weapon -> picture + faults (looks.json). Several at once, low priority, goes on where it stopped with --more"""
import sys,os,json,glob,time,traceback; os.environ.setdefault('OMP_NUM_THREADS','1'); os.environ.setdefault('OPENBLAS_NUM_THREADS','1')
H=os.path.dirname(os.path.abspath(__file__)); sys.path[:0]=[H,H+'/../../tools']
def job(a):
    kind,k,W=a; t=time.time()
    try:
        import scene,draw,looks,importlib; M=importlib.import_module(kind) if kind!='scene' else scene; M.make(k,W+'/sc'); m,seen=draw.sheet(W+'/sc/%s.npz'%k,W+'/pic/%s.png'%k); _m,o=draw.load(W+'/sc/%s.npz'%k); return k,dict(name=m['name'],kind=kind,faults=looks.check(m,o,seen),states=list(m['states']),s=round(time.time()-t,1))
    except Exception: return k,dict(name=k,kind=kind,faults=[('failed',traceback.format_exc()[-400:])],states=[],s=round(time.time()-t,1))
def names():
    sys.path.insert(0,H); import bo3_weapon_pack as P; from os.path import basename as b,dirname as d,isfile
    r=[('kino',k) for g in P.PACKS.values() for k in g]; r+=[('scene',b(d(p.replace('\\\\','/')))) for p in sorted(glob.glob('E:/zm_bo7_custom_ff/_own_guns/guns/*/view.cast'))]; r+=[('toon',b(d(p.replace('\\\\','/')))) for p in sorted(glob.glob('D:/zm_bo7_work/toontown_1224/ff/_own_guns/guns/*/view.cast'))]; return r
if __name__=='__main__':
    from multiprocessing import Pool
    W=sys.argv[1]; [os.makedirs(W+x,exist_ok=True) for x in ('/sc','/pic')]; L=names(); w=sys.argv[2:]; L=L if 'all' in w else [x for x in L if x[1] in w]; J=W+'/looks.json'; R=json.load(open(J)) if os.path.isfile(J) else {}
    if '--more' in w: L=[x for x in L if x[1] not in R]
    import ctypes; ctypes.windll.kernel32.SetPriorityClass(ctypes.windll.kernel32.GetCurrentProcess(),0x4000); t=time.time()
    with Pool(min(6,len(L) or 1)) as p:
        for i,(k,r) in enumerate(p.imap_unordered(job,[(a,b,W) for a,b in L])):
            R[k]=r; print(i+1,len(L),k,r['s'],[f[0] for f in r['faults']],flush=True); json.dump(R,open(J+'.new','w'),indent=1); os.replace(J+'.new',J)
    print('all',round(time.time()-t),'s')
