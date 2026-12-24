"""Build the menu and gameplay sources together using the existing Blackwing skin channel.

The custom namespace is disjoint from stock and uses stable roster IDs, never
client-supplied model strings. Only a matching enabled per-map pack is eligible.
"""
from pathlib import Path
import re,json
from bw_hero_skin_codes import BASE, MAXCODE

BODY_OFFSET=100
CLASS_OLD='setdvar("bw_hero", self.bw_cg_f[17]);'
CLASS_NEW='setdvar("bw_class_hero_request", self.bw_cg_f[17]);'

def read(path):
    return json.loads(path.read_text(encoding='utf-8-sig'))

def once(text,old,new):
    if text.count(old)!=1: raise ValueError('Anchor drift: '+old[:80])
    return text.replace(old,new)

def manifest(menu,lua):
    if "O.ownModel = function" in lua:
        raise ValueError("since 2026-12-22 every pack says itself which heroes it holds: use bw_my_operator.py and tools/tests/test_bw_my_operator.py")
    mods=menu.parent
    enabled=read(mods.parent/'mods.json')['enabled']
    picks={int(i):m for i,m in re.findall(r'(?m)^\s*\[(\d+)\]\s*=\s*"(bw_ch_\w+)"',lua)}
    entries={}
    for f in sorted(mods.glob('bw_*ch*/characters.json')):
        if not enabled.get(f.parent.name) or not (f.parent/'mod.ff').is_file():continue
        maps=sorted(set(read(f.with_name('mod.json')).get('zone_maps',())))
        if any(not re.fullmatch('[a-z0-9_]+',m) for m in maps):raise ValueError('bad map name')
        for h in read(f)['characters']:
            i=h['idx']; m=h['model']; code=BODY_OFFSET+i
            if i in entries or not 0<i<=MAXCODE-BODY_OFFSET or picks.get(i)!=m or not re.fullmatch('bw_ch_[a-z0-9_]+',m):
                raise ValueError('unmatched, invalid or duplicate model '+str(i))
            entries[i]=dict(id=i,body=m,skin='',code=code,wire=BASE+code,pack=f.parent.name,maps=maps)
    if entries.keys()!=picks.keys() or len({v['body'] for v in entries.values()})!=len(entries):
        raise ValueError('menu and enabled pack differ or contain ambiguous body names')
    return entries

def lua_source(text,entries,patch):
    # Take the exact added class handler from the reviewed diff. No second implementation.
    block=patch.split('+++ b/blackwing_menu/lua/blackwing_operators_post.lua',1)[1]
    additions=[l[1:] for l in block.splitlines() if l.startswith('+')]
    if additions.pop()!='    pcall(O.takeClassHero)' or '  O.takeClassHero = function()' not in additions:
        raise ValueError('unexpected class diff')
    tick='  local function tick()\n'
    text=once(text,tick,'\n'.join(additions)+'\n'+tick+'    pcall(O.takeClassHero)\n')
    # Avoid an additional top-level Lua local in the nearly full menu chunk.
    text=once(text,'  local function sendHero()', '''  -- Model is the actual resolved appearance, including an outfit override.
  O.bodyCodes = {}
  for idx, model in pairs(BWH_ORIGINAL_MODELS) do
    O.bodyCodes[model] = %d + idx
  end
  local function sendHero()''' % BODY_OFFSET)
    text=once(text,'    local code = (hid > 0 and HCODES[skin]) or 0','''    local body = O.pickMem["bw_hero_body"] or getDvar("bw_hero_body", "")
    local code = (hid > 0 and (O.bodyCodes[body] or HCODES[skin])) or 0''')
    text=text.replace('tell the server this player\'s hero skin', 'tell the server the selected appearance')
    return text.replace('code = HCODES[skin] (0 = no pick / no skin)','code = mapped appearance or HCODES[skin] (0 = clear)')

def gsc_source(text, entries):
    if max(map(int,re.findall(r'level\.bwh_sc\[(\d+)\] =',text)))>BODY_OFFSET:
        raise ValueError('stock skin namespace overlaps custom body namespace')
    start='    bwh_pcodes();'
    lines=['    level.bwh_custom_models = [];']
    for maps in sorted(set(tuple(v['maps']) for v in entries.values())):
        # A pack without zone_maps is loaded everywhere (the home screen needs its bodies), so its bodies count on every map.
        lines+=['    level.bwh_map_code = getdvar(@"mapname", "");',
                '    if ('+' || '.join('level.bwh_map_code == "'+m+'"' for m in maps)+')' if maps else '    if (true)','    {']
        lines+=['        level.bwh_custom_models[%d] = "%s";'%(v['code'],v['body']) for v in entries.values() if tuple(v['maps'])==maps]
        lines+=['    }']
    text=once(text,start,'\n'.join(lines)+'\n'+start)
    text=once(text,'        self.bwh_pcode = self.bwh_hn;', '''        self.bwh_pbody = "";
        self.bwh_pcode = self.bwh_hn;
        if (self.bwh_hn > %d)
        {
            if (isdefined(level.bwh_custom_models[self.bwh_hn]) && getdvarint("bw_hero_custom", 1) >= 1)
            {
                self.bwh_pbody = level.bwh_custom_models[self.bwh_hn];
                self.bwh_pcode = self.bwh_hn - %d;
            }
            else
            {
                self.bwh_pcode = level.bwh_z;
            }
        }'''%(BODY_OFFSET,BODY_OFFSET))
    text=once(text,'        self.bwh_want_body = "";\n        self.bwh_want_skin = self.bwh_pskin;', '        self.bwh_want_body = self.bwh_pbody;\n        self.bwh_want_skin = self.bwh_pskin;')
    text=once(text,'            self.bwh_want_body = "";\n            self.bwh_want_skin = self.bwh_pskin;', '            self.bwh_want_body = self.bwh_pbody;\n            self.bwh_want_skin = self.bwh_pskin;')
    anchor='    // 12-09 HEROES-COOP-400: Route B (look-alike body, third person, arms dvars) is host only'
    text=once(text,anchor,'''    // Per-player models must never write the host's camera, head or arms dvars.
    if (self != level.bwh_p && self.bwh_is_custom && isdefined(self.bwh_pbody) && self.bwh_want_body == self.bwh_pbody)
    {
        self.bwh_model = self.bwh_want_body;
        if (!isdefined(self.model) || ("" + self.model) != self.bwh_model)
        {
            self detachall();
            self setmodel(self.bwh_model);
        }
        self.bwh_mode = "model";
        self.bwh_info = "BODY co-op " + self.bwh_model;
        self.bwh_busy = level.bwh_z;
        return;
    }
    // Other look-alikes and camera/arms controls remain host-only.''')
    return text.replace('Route A skin only: Route B bodies, the','stock skin or allowlisted custom body; the')

def build(menu,output,patch):
    if output.resolve().is_relative_to(menu.parent.resolve()):raise ValueError('stage outside installed mods')
    panel='lua/blackwing_operators_post.lua'
    text=(menu/panel).read_text(encoding='utf-8-sig')
    entries=manifest(menu,text)
    files={panel:lua_source(text,entries,patch.read_text(encoding='utf-8-sig'))}
    for rel in ['gsc_src/zm_blackwing_heroes.gsc','scripts/zm_bwb_core.gsc']:
        files[rel]=gsc_source((menu/rel).read_text(encoding='utf-8-sig'),entries)
    for rel in ['gsc_src/zm_blackwing_weapons.gsc','scripts/zm_bwb_makers2.gsc']:
        files[rel]=once((menu/rel).read_text(encoding='utf-8-sig'),CLASS_OLD,CLASS_NEW)
    for rel,text in files.items():
        p=output/rel
        p.parent.mkdir(parents=True,exist_ok=True)
        raw=(menu/rel).read_bytes()
        if b'\r\n' in raw:text=text.replace('\n','\r\n')
        p.write_bytes((b'\xef\xbb\xbf' if raw.startswith(b'\xef\xbb\xbf') else b'')+text.encode('utf8'))
    return entries
