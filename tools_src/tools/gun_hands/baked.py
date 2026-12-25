"""baked.py: the finished model of the pack, drawn as it is"""
import json,os,numpy as np,scene as S,grip as G
ROOT=os.environ.get('BW_BAKED','D:/zm_bo7_work/hand_hold_1225/guns')
def make(k,out):
    d=ROOT+'/'+k; j=json.load(open(d+'/gun.json',encoding='utf-8')); J={m['name']:m for m in json.load(open(d+'/materials.json'))['materials']}; g,a=[],[]
    if k[:3]=='tt_':
        import toon,re; q=toon.T[k[3:]]; S.table()[2].setdefault(k,toon.moves(q[6],q[5][3])); h=re.search(r'bwt_add\("%s\|.*?\|(?:[^|]*\|){12}([-0-9 ]+)\|([-0-9 ]+)"'%k,toon.SRC); S.table()[0][k]=h[1].strip()
        if h[2].strip()!='-': S.table()[1][k]=h[2].strip()
    for m in G.C.read_cast(d+'/view.cast')['meshes']: (a if '_bo7_' in m['m'] else g).append((np.reshape(m['vp'],(-1,3)),np.reshape(m['u0'],(-1,2)),np.reshape(m['f'],(-1,3)),d+'/'+J[m['m']]['albedo']['path']))
    if os.path.isfile(d+'/scope.json'): S.table()[1].setdefault(k,{'sw_a280s':'0 35 2 0 0 0','sw_cycler':'12 33 -9 0 0 0'}.get(k,'0 33 -5 0 0 0'))          # in the gun script since 12-25
    st=S.states(k,j['hold']['view'])
    return S.store(k,j['facts'].get('name',k),g,a,st,out,scope=os.path.isfile(d+'/scope.json'))
