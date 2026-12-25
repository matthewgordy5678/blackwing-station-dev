import sys,json
sys.path.insert(0,'C:/BO7 Kronos/blackwing_bo7_prototype/tools')
import own_weapon as O
sys.path.insert(0,'C:/BO7 Kronos/blackwing_bo7_prototype/staged/toontown_1224'); import lock_retry
import os; assert not os.path.exists('E:/zm_bo7_custom_ff/bw_own_guns_11')
O.build_zone('11',['hero_gravityspikes_melee'],O.Place())
m='E:/zm_bo7_custom_ff/bw_own_guns_11/'; import custom_ff_core as C
print(C.check_zone_file(m+'mod.ff','kmod_bw_own_guns_11')[0],os.path.getsize(m+'mod.ff'))
