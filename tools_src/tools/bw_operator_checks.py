"""One offline Lua and GSC handoff regression suite for the 82-model operator release."""
from pathlib import Path
import re
from bw_operator_coop import BASE,BODY_OFFSET,CLASS_NEW,CLASS_OLD,manifest

def verify_selection(menu,stage=None):
    from lupa.lua51 import LuaRuntime
    if not __debug__:raise RuntimeError('Run verification without -O')
    menu=Path(menu)
    stage=Path(stage) if stage else menu
    base=Path(__file__).resolve().parents[1]
    lua=menu/'lua'
    after=(stage/'lua/blackwing_operators_post.lua').read_text(encoding='utf-8-sig')
    lookup=manifest(menu,after)
    assert len(lookup)==82
    for p in [base/'tools/class_core.py',stage/'gsc_src/zm_blackwing_weapons.gsc',stage/'scripts/zm_bwb_makers2.gsc']:
        raw=p.read_text(encoding='utf-8-sig')
        assert raw.count(CLASS_NEW)==1 and not CLASS_OLD in raw
    for p in [stage/'gsc_src/zm_blackwing_heroes.gsc',stage/'scripts/zm_bwb_core.gsc']:
        source=p.read_text(encoding='utf-8-sig')
        decoded={int(i):v for i,v in re.findall(r'level\.bwh_custom_models\[(\d+)\] = "(bw_ch_\w+)";',source)}
        assert decoded=={h['code']:h['body'] for h in lookup.values()}
        assert 'self.bwh_want_body = self.bwh_pbody;' in source
        assert 'self.bwh_pcode = self.bwh_hn - %d;'%BODY_OFFSET in source
        for entry in lookup.values():
            assert all('level.bwh_map_code == "' + name + '"' in source for name in entry["maps"])
        assert 'self.bwh_info = "BODY co-op " + self.bwh_model;' in source
    def runtime(source):
        L=LuaRuntime(unpack_returned_tuples=True)
        L.execute('''vars={}; frontend=false; Dvar={GetDvarString=function(k)return vars[k] end,SetDvarString=function(k,v)vars[k]=v end}
        Engine={InFrontend=function()return frontend end}; KRONOS={log=function()end}; xhashdvar=function(x)return x end''')
        for name in ['blackwing_heroes_data_post.lua','blackwing_hero_bodies_data_post.lua']:
            L.execute((lua/name).read_text(encoding='utf-8-sig'))
        L.execute(source)
        L.execute('o=BLACKWING_OPERATORS')
        return L
    L=runtime(after)
    n=L.execute('''local count=0
    for _,h in ipairs(BLACKWING_ALL_HEROES) do
     if h.idx>0 then
      assert(o.pickHero(h))
      local key=vars.kronos_bo6_var
      assert(o.pickHero(o.heroAt(h.idx==1 and 2 or 1)))
      vars.bw_hero_outfit="3"; vars.bw_hero_outfit_name="old"; vars.bw_class_hero_request=tostring(h.idx)
      assert(o.takeClassHero(),h.idx)
      assert(vars.bw_class_hero_request=="0" and not o.takeClassHero())
      assert(vars.bw_hero==tostring(h.idx) and vars.bw_hero_grp==tostring(h.grp or 0))
      assert(vars.bw_hero_outfit=="0" and vars.bw_hero_outfit_name=="")
      assert(vars.kronos_bo6_var==key,h.idx)
      count=count+1
     end
    end
    local prev=vars.kronos_bo6_var
    for _,bad in ipairs({"0","-1","","junk","1.5","99999"}) do
     vars.bw_class_hero_request=bad
     assert(not o.takeClassHero() and vars.kronos_bo6_var==prev)
    end
    frontend=true; vars.bw_class_hero_request="2";assert(not o.takeClassHero())
    frontend=false;local roster=BLACKWING_ALL_HEROES; BLACKWING_ALL_HEROES=nil
    assert(not o.takeClassHero() and vars.bw_class_hero_request=="2")
    BLACKWING_ALL_HEROES=roster
    assert(o.takeClassHero() and vars.bw_hero=="2" and not o.takeClassHero())
    return count''')
    assert n==738
    print('Class resolutions matched manual selection:',n,'; no-op, invalid, frontend, late roster and consume-once passed')
    
    # A separate outfit must send the selected appearance rather than the base model.
    L=runtime(after.replace('  local function tick()', '  O.reviewSend = sendHero\n  local function tick()'))
    L.execute("""Engine.NotifyServer=function(channel,v) captured=v end
    assert(o.selectLook({hero=o.heroAt(1),outfit=3,outfitName=o.heroAt(2).name}))
    o.hSentV=nil; o.reviewSend()
    assert(vars.bw_hero=="1" and vars.bw_hero_outfit=="3")
    """)
    assert L.globals().captured==lookup[2]["wire"]
    L=runtime(after.replace('  local function tick()', '  O.reviewSend = sendHero\n  local function tick()'))
    rows=L.execute('''local out={}
    Engine.NotifyServer=function(channel,v) captured=v end
    for _,h in ipairs(BLACKWING_ALL_HEROES) do
     if h.idx>0 then
      assert(o.pickHero(h))
      captured=nil; o.hSentV=nil; o.reviewSend()
      assert(captured~=nil)
      out[h.idx]={vars.bw_hero_body or "", captured, vars.bw_hero_skin or "", vars.bw_hero_grp, vars.bw_hero_outfit}
     end
    end
    return out''')
    stock={int(i):v for i,v in re.findall(r'level\.bwh_sc\[(\d+)\] = "(\w+)";',source)}
    assert set(decoded).isdisjoint(stock)
    handoff=[]
    for i,row in rows.items():
        code=row[2]-BASE
        if i in lookup:
            h=lookup[i]
            assert decoded[code]==h['body']==row[1] and code-BODY_OFFSET==i and row[3]==h['skin']
            handoff.append(dict(h,group=int(row[4]),outfit=int(row[5]),resolved_body=decoded[code]))
        else:assert stock.get(code,'')==row[3],(i,row[3],code)
    assert len(handoff)==82
    assert not any(code in decoded for code in (-1,0,85,99,100,999))
    result=dict(offline=True,live=False,classes=n,custom=len(handoff),stock=len(rows)-len(handoff),appearance=sorted(handoff,key=lambda h:h['id']))
    return result
