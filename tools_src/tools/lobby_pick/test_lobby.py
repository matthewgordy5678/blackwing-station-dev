"""pick script + BO7 lobby figure script together in an emulated menu: old and new"""
import sys,os
from lupa.lua51 import LuaRuntime
H=os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0,H); import patch
K='H:/BO7 Kronos/cod25/kronos/mods/'; src=open(sys.argv[1],encoding='utf-8').read(); new=patch.patch(src.replace('\r\n','\n')); bad=0
def run(t,start,picks):
    L=LuaRuntime(unpack_returned_tuples=True); L.execute('vars={}; Dvar={GetDvarString=function(k)return vars[k] end,SetDvarString=function(k,v)vars[k]=v end}; Engine={}; LOGS={}; KRONOS={log=function(s)LOGS[#LOGS+1]=s end}; xhashdvar=function(x)return x end; BLACKWING_OWN_CHARS={bw_own_chars_q5={[83]="bw_ch_grievous"},bw_own_chars_02={[9]="bw_ch_other"}}')
    L.globals().vars['kronos_bo6_var']=start; L.execute(t); s=L.globals().BLACKWING_ON_PICK; M=lambda:sorted((L.globals().BLACKWING_OWN_CHARS_MENUS or {}).keys()); r=[M()]
    for p in picks: L.globals().vars['kronos_bo6_var']=p; s.tick(); r.append(M())
    return r,L.globals().vars['kronos_bo6_var']
A='bwpk=bw_own_chars_q5.bw_own_guns_2;bwhero=83.4.-.bw_ch_grievous.0;bwgun=none.0;'; B=A.replace('83.4.-.bw_ch_grievous','9.1.-.bw_ch_other')
def ok(w,g,x=''):
    global bad; bad+=not g; print('PASS' if g else 'FAIL',w,x)
if new!=src.replace('\r\n','\n'): r,_=run(src,'',[A]); ok('old script: the saved hero is NOT known in the lobby (the fault)',r[-1]==[],r)
r,_=run(new,'',[A]); ok('start of the game: picks come back a little later, hero is known',r==[[],['bw_own_chars_q5']],r)
r,_=run(new,A,[]); ok('back from a match: known at once',r==[['bw_own_chars_q5']],r)
r,v=run(new,'',[A,B]); ok('another pick in the same lobby: its pack is not in the lobby yet',r[-1]==['bw_own_chars_q5'],r); ok('but it is asked for the next match',v.startswith('bwpk=bw_own_chars_02.'),v[:60])
r,_=run(new,'',['vguide=1;',A]); ok('half-filled picks do not count',r[-2:]==[[],['bw_own_chars_q5']],r)
r,_=run(new,'',['bwhero=0.0.-.-.0;bwgun=none.0;']); ok('nobody picked',r[-1]==[],r)
ok('a second patch changes nothing',patch.patch(new)==new); print('NOT OK' if bad else 'ALL PASS'); sys.exit(bool(bad))
