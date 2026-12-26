"""bake_all.py <work> all|key ...: every own and Toontown weapon -> <work>/guns/<key>/ with BO7 hands, and its picture from the finished file -> <work>/t/pic, <work>/t/looks.json"""
import sys,os,json,time,traceback; os.environ['OMP_NUM_THREADS']=os.environ['OPENBLAS_NUM_THREADS']='1'; H=os.path.dirname(os.path.abspath(__file__)); sys.path[:0]=[H,H+'/..']
def job(a):
    W,kind,k=a; import bake,run; os.environ['BW_BAKED']=W+'/guns'
    try: n=bake.folder(kind,k,W+'/guns')
    except Exception: return k,dict(name=k,faults=[('failed',traceback.format_exc()[-500:])]),''
    return (*run.job(('baked',k,W+'/t')),n)
if __name__=='__main__':
    from multiprocessing import Pool; import run,ctypes; W=sys.argv[1]; w=sys.argv[2:]; [os.makedirs(W+x,exist_ok=True) for x in ('/guns','/t/sc','/t/pic')]; J=W+'/t/looks.json'; R=json.load(open(J)) if os.path.isfile(J) else {}
    L=[(W,a,b) for a,b in run.names() if a!='kino' and ('all' in w or b in w) and not ('--more' in w and b in R)]; ctypes.windll.kernel32.SetPriorityClass(ctypes.windll.kernel32.GetCurrentProcess(),0x4000)
    with Pool(8) as p:
        for i,(k,r,n) in enumerate(p.imap_unordered(job,L)):
            R[k]=dict(r,points=n); f=[x for x in r['faults']]; print(i+1,len(L),k,n,[x[0] if x[0]!='failed' else x for x in f],flush=True); json.dump(R,open(J+'.n','w'),indent=1); os.replace(J+'.n',J)
