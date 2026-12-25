"""The lobby knows which picked operator pack it holds. patch.py FILE... : changes make.py or any bw_on_pick_post.lua; a second run changes nothing.
Why: the old lines asked BaseFixesSavedPicks, a file of the mod base_fixes. That mod is off (its file is of 12-20), so the answer was always "nothing picked"
and a picked hero never stood in the lobby. Now: the first saved picks this file sees, before it writes to them, are the ones the loader read for this lobby."""
import sys
def patch(t):
    if 'function S.lobbyFrom(' in t: return t
    a=t.index('  -- the packs that are in the lobby now are the ones that were saved when it was built'); e='    S.lobby = at\n  end\n'; b=t.index(e,a)+len(e)
    t=t[:a]+'''  -- the packs that are in the lobby now are the ones that were saved when it was built: only their heroes can stand on the home screen.
  -- the first saved picks seen here, before this file changes them, are those (a wrong guess is harmless: the figure waits for "loaded")
  function S.lobbyFrom(all)
    if S.lobby then return end
    S.lobby = (";" .. all):match(";bwpk=([^;]*)") or ""
    local M = rawget(G, "BLACKWING_OWN_CHARS_MENUS")
    if type(M) ~= "table" then M = {}; rawset(G, "BLACKWING_OWN_CHARS_MENUS", M) end
    for p in S.lobby:gmatch("[%w_]+") do if p:match("^bw_own_chars_") then M[p] = true end end
    log("in the lobby now: " .. (S.lobby ~= "" and S.lobby or "nothing picked"))
  end
'''+t[b:]
    k='    if type(rawget(G, "BLACKWING_OWN_CHARS")) ~= "table" then return end'; assert t.count(k)==1; t=t.replace(k,'    S.lobbyFrom(all)\n'+k)
    k='  log("loaded; in the lobby now: " .. (S.lobby ~= "" and S.lobby or "nothing picked"))'; assert t.count(k)==1; return t.replace(k,'  log("loaded")')
if __name__=='__main__':
    for f in sys.argv[1:]:
        s=open(f,encoding='utf-8',newline='').read(); c='\r\n' in s; t=patch(s.replace('\r\n','\n')); t=t.replace('\n','\r\n') if c else t
        print(f,'changed' if t!=s else 'already right')
        if t!=s: open(f,'w',encoding='utf-8',newline='').write(t)
