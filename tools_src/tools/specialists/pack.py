"""the two packs with the project's own steps (gun bone, linker, every check): bw_new_characters.build on my bodies. Writes only below this folder"""
import os,sys,json,time
W='I:/Blackwing_Work/specialists_1225/'
sys.path.insert(0,'C:/BO7 Kronos/blackwing_bo7_prototype/tools')
import bw_new_characters as N
sys.path.insert(0,'C:/BO7 Kronos/blackwing_bo7_prototype/staged/toontown_1224'); import lock_retry, fast_models; fast_models.on()
IDX={'outrider':739,'seraph':740,'nomad':741,'reaper':742,'spectre':743,'firebreak':744,'blackjack':745}
P={'bw_own_chars_spec1':['seraph','reaper','spectre','firebreak'],'bw_own_chars_spec2':['outrider','nomad','blackjack']}
for f in sys.argv[1:] or P:
    I=[json.load(open(W+'out/made/%s/character.json'%s)) for s in P[f]]; t=time.time(); os.makedirs(W+'work_'+f,exist_ok=True)
    N.build({'pack':f,'work':W+'work_'+f,'room':W+'out','out':W+'zones_'+f,'result':W+f+'.json','heroes':[{'slug':i['slug'],'model':i['model'],'name':i['name'],'idx':IDX[i['slug']]} for i in I]})
    print('DONE',f,open(W+f+'.json').read()[:600],'%.0f s'%(time.time()-t),flush=True)
