import os,sys,json
os.environ['BW_OWN_CHARACTERS']='I:/Blackwing_Work/specialists_1225/out'
sys.path.insert(0,'C:/BO7 Kronos/blackwing_bo7_prototype/tools')
sys.path.insert(1,"I:/Blackwing_Work/specialists_1225"); import own_character as O
b=O.Book(); who={h['idx']:h for h in O.heroes()}; src=O.source
for n,t in json.load(open('I:/Blackwing_Work/specialists_1225/tints.json')).items():          # colours out of the game itself, only where the lists say nothing
    if not (b.j['material'].get(n) or {}).get('colorTint'): b.j['material'].setdefault(n,{}).update(materialType=t['materialType'],colorTint=t['colorTint'])
BJ=['c_t7_mp_blackmarket_mpc_body1','c_t7_mp_blackmarket_head1']                              # BO3's own name of Blackjack
def source(h,book):
    if h['name']=='BLACKJACK': return {'kind':'game','names':BJ,'parts':BJ,'why':'','drop':(),'note':O.GAME_NOTE}
    return src(h,book)
O.source=source
know=O.know; import bo3_gun_to_ff as G, bake
_init=G.Side.__init__
SIDE=[]
def init(self,src): _init(self,src); SIDE[:]=[self]
G.Side.__init__=init
def know2(mats,book):                                                                      # a face is never see-through (Nomad's was left out)
    know(mats,book)
    for n,m in mats.items():
        if n.lower() in ('mtl_c_t7_nomad_head1',): m['alpha']='opaque'
    for n,m in mats.items():
        if m.get('alpha')=='cutout' and not m.get('strands'): continue
        t=O.tint_of(b.j['material'].get(n.lower())); bake.bake(n,m,SIDE[0],t[0] if t else None)
    return mats
O.know=know2
for i in map(int,sys.argv[1:]):
    if i==750: h=dict(who[744],idx=i,name='BLACKJACK',**({'slug':'blackjack'} if 'slug' in who[744] else {}))      # not in the list of heroes yet
    elif i in who: h=who[i]
    else: print('BAD',i,'there is no hero with this number'); continue
    try:
        r=O.convert(h,b,log=lambda *a:None); print('OK',i,h['name'],r['source'],'verts',r['verts'],'notes',r['notes'],O.picture(h),flush=True)
    except Exception as e: print('BAD',i,h['name'],type(e).__name__,str(e)[:400],flush=True)
