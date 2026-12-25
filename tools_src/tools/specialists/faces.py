import os,sys,json
sys.path.insert(0,'C:/BO7 Kronos/blackwing_bo7_prototype/tools')
import bw_model_in as M
O='I:/Blackwing_Work/specialists_1225/out'
for s in sys.argv[1:]: print(M.face(json.load(open(O+'/made/'+s+'/character.json')),O))
