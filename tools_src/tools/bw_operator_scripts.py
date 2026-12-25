"""The script side of "every operator wears his own body" (12-22). Text in, text out: nothing here writes into the game.

A hero has his own body exactly when the character pack that holds him is switched on. So nobody keeps a list by hand any more:
  * every pack carries lua/<pack>_list_post.lua and says itself which heroes it holds            pack_lua()
  * blackwing_menu/lua/blackwing_own_chars_index_post.lua names the pack of every hero           index_lua()
  * the menu script asks those two instead of its own table of 82 names                          menu()
  * the hero script asks the game whether a body is there before it dresses anybody, takes the BO7 look when it is not, and asks the
    host's menu for a friend's body instead of carrying the 82 names                             heroes()
  * blackwing_menu/lua/blackwing_home_operator_post.lua shows the picked hero on the home screen and in the lobby     home()

Every change is an exact text change with its place checked: a script that was changed by hand is refused, never guessed at. Each function
can run on its own result again and then changes nothing."""
import re

BEGIN, END = '-- BWH_ORIGINAL_MODELS begin', '-- BWH_ORIGINAL_MODELS end'
INDEX, HOME = 'blackwing_own_chars_index_post.lua', 'blackwing_home_operator_post.lua'
CODE = 100                                                        # code of a hero in a co-op message = CODE + his number
MODEL = re.compile(r'bw_ch_[a-z0-9_]+$')


class Changed(ValueError):
    """the script is not the one this knows; the text says where"""


def once(text, old, new, what):
    if text.count(old) != 1:
        raise Changed('%s: the place to change was found %d times' % (what, text.count(old)))
    return text.replace(old, new)


def rows_ok(rows):
    """[(hero number, model)] of one pack, checked"""
    rows = sorted((int(i), str(m)) for i, m in rows)
    if not rows or len({i for i, _m in rows}) != len(rows) or len({m for _i, m in rows}) != len(rows):
        raise ValueError('a pack needs every hero and every model exactly once')
    for i, m in rows:
        if not 0 < i < 1000 - CODE or not MODEL.match(m):
            raise ValueError('hero %s with the model %s cannot be used' % (i, m))
    return rows


# ------------------------------------------------------------------------------------------------ the two lists
def list_name(pack):
    return pack + '_list_post.lua'


def pack_lua(pack, rows, menus=True):
    """the file inside the pack: what it holds. menus: its models are there on the home screen and in the lobby too"""
    if not re.match(r'bw_[a-z0-9_]+$', pack):
        raise ValueError('pack name ' + pack)
    out = ['-- The heroes of this pack. Made by the Blackwing Character Studio (tools/bw_operator_scripts.py): do not edit by hand.',
           '-- The menu gives a hero his own body only while this file is there, so the list and the models are always on and off together.',
           'do', '  local P = rawget(_G, "BLACKWING_OWN_CHARS")', '  if type(P) ~= "table" then P = {}; rawset(_G, "BLACKWING_OWN_CHARS", P) end',
           '  local M = rawget(_G, "BLACKWING_OWN_CHARS_MENUS")', '  if type(M) ~= "table" then M = {}; rawset(_G, "BLACKWING_OWN_CHARS_MENUS", M) end',
           '  M["%s"] = %s' % (pack, 'true' if menus else 'nil'), '  P["%s"] = {' % pack]
    out += ['    [%d] = "%s",' % r for r in rows_ok(rows)]
    return '\n'.join(out + ['  }', 'end', ''])


def index_lua(packs):
    """{pack: [(hero, model)]} -> which pack every hero is in, also of packs that are off (for the words in the menu). A hero in two: the first"""
    seen, out = {}, ['-- Which character pack holds which hero, also of packs that are switched off. Made by the Blackwing Character Studio.', 'do',
                     '  rawset(_G, "BLACKWING_OWN_CHARS_INDEX", {']
    for p in sorted(packs):
        ids = [i for i, _m in rows_ok(packs[p]) if i not in seen]
        seen.update((i, p) for i in ids)
        if ids:
            out.append('    ["%s"] = "%s",' % (p, ranges(ids)))
    return '\n'.join(out + ['  })', 'end', ''])


def ranges(ids):
    """[1, 2, 3, 7] -> "1-3 7" """
    out = []
    for i in sorted(ids):
        if out and out[-1][1] == i - 1:
            out[-1][1] = i
        else:
            out.append([i, i])
    return ' '.join('%d' % a if a == b else '%d-%d' % (a, b) for a, b in out)


def home():
    """the script that puts the picked hero on the home screen and into the lobby"""
    import bw_home_operator_lua
    return bw_home_operator_lua.TEXT


def face(now):
    """the script of the mod bw_hero_face (portrait at the bottom left): the newest one, or None when there is none or somebody changed it"""
    import bw_hero_face_lua as F
    return newest(now, F)


def grid(now):
    """BO7's own OPERATORS page with the heroes in it (blackwing_operators_grid_post.lua): the same rule"""
    import bw_operator_grid_lua as F
    return newest(now, F)


def newest(now, F):
    import hashlib
    return F.TEXT if now.replace('\r\n', '\n') == F.TEXT or hashlib.sha256(now.replace('\r\n', '\n').encode('utf-8')).hexdigest() in F.OLD else None


# ------------------------------------------------------------------------------------------------ the menu script
BLOCK = BEGIN + r'''
-- Made by tools/bw_operator_scripts.py - do not edit by hand. A hero has his own body exactly when the character pack that holds him is
-- switched on: every pack says itself what it holds (BLACKWING_OWN_CHARS["bw_own_chars_05"] = { [hero] = "bw_ch_..." }, the file
-- lua/bw_own_chars_05_list_post.lua in the pack). heroSkin() then stands down, so no BO7 skin is put over the body.
  O.ownModel = function(idx)
    local P = rawget(G, "BLACKWING_OWN_CHARS")
    if type(P) ~= "table" or type(idx) ~= "number" then return nil end
    for _, t in pairs(P) do
      if type(t) == "table" and type(t[idx]) == "string" then return t[idx] end
    end
    return nil
  end
  -- the hero number of a body whose pack is on
  O.ownIdx = function(body)
    local P = rawget(G, "BLACKWING_OWN_CHARS")
    if type(P) ~= "table" or type(body) ~= "string" or body == "" then return nil end
    for _, t in pairs(P) do
      if type(t) == "table" then
        for idx, m in pairs(t) do if m == body then return idx end end
      end
    end
    return nil
  end
  -- the pack that holds the hero's own body when that pack is switched off
  O.packOff = function(h)
    local idx = tonumber(type(h) == "table" and h.idx or 0) or 0
    local I = rawget(G, "BLACKWING_OWN_CHARS_INDEX")
    if idx <= 0 or type(I) ~= "table" or O.ownModel(idx) then return nil end
    for pack, list in pairs(I) do
      for a, b in tostring(list):gmatch("(%d+)%-?(%d*)") do
        a, b = tonumber(a), tonumber(b)
        if idx == a or (b and idx >= a and idx <= b) then return pack end
      end
    end
    return nil
  end
  local BWH_ORIGINAL_MODELS = setmetatable({}, { __index = function(_, idx) return O.ownModel(idx) end })
  -- The packs can change between two starts of BO7: a saved body whose pack is off now becomes the BO7 look again (a body that is not in
  -- the game would make the player invisible), and a saved hero whose pack came in gets his own body.
  O.refit = function()
    O.refitN = (O.refitN or 0) + 1
    if O.refitN < 3 then return end                                            -- the packs say what they hold while the menu starts
    local M = O.pickMem
    local id = tonumber(M.bw_hero) or 0
    local h = id > 0 and heroAt(id)
    if not h or h.idx ~= id then return end
    local body, fit = M.bw_hero_body or "", tonumber(M.bw_hero_outfit) or 0
    if fit ~= 0 then                                                           -- an outfit wears the look of the hero of that name
      local name = M.bw_hero_outfit_name
      if type(name) ~= "string" or name == "" then                             -- only its number is saved: the place in the list of outfits
        local X = rawget(G, "BLACKWING_HERO_EXTRAS")
        local of = type(X) == "table" and type(X.outfits) == "table" and X.outfits[id]
        name = type(of) == "table" and of[fit + 1] or nil
      end
      if not name and (not body:match("^bw_ch_") or O.ownIdx(body)) then return end
      local look = O.lookFor(h, { outfitName = name })
      if O.bodyFor(look) ~= "" or O.skinFor(look) ~= "" then h = look end
    end
    local own = O.ownModel(h.idx)
    if body:match("^bw_ch_") then
      if O.ownIdx(body) then return end
    elseif not own then
      return
    end
    M.bw_hero_body, M.bw_hero_skin = O.bodyFor(h), O.skinFor(h)
    log("hero " .. id .. ": '" .. body .. "' becomes '" .. M.bw_hero_body .. "' (" .. (own and "his pack is on" or "the pack of the old body is off") .. ")")
  end
''' + END + '\n'

SKIN_HOOK = '  local function heroSkin(h)\n    if BWH_ORIGINAL_MODELS[tonumber(h and h.idx) or 0] then return "" end'
BODY_HOOK = '    local m = BWH_ORIGINAL_MODELS[tonumber(h and h.idx) or 0]\n    if m then return m end'

CODES_OLD = '''  O.bodyCodes = {}
  for idx, model in pairs(BWH_ORIGINAL_MODELS) do
    O.bodyCodes[model] = 100 + idx
  end
'''
CODES_NEW = '''  O.bodyCodes = setmetatable({}, { __index = function(_, body)
    local idx = O.ownIdx(body)
    return idx and 100 + idx or nil
  end })
  -- The hero script of the host asks two things here, because only the menu knows which character packs are on: the BO7 look of my hero
  -- when his body turns out not to be in the game (bw_hero_alt), and what a friend's pick wears here (bw_hero_ask = 100 + hero): his own
  -- body when I have that pack too, and always the BO7 look, for when I have not.
  O.hostHelp = function()
    local alt = rawDvar("bw_hero_alt")
    if alt == nil then return end                                              -- the script made these dvars, or it does not run
    local h = heroAt(O.pickMem.bw_hero)
    local want = type(h.bo7_skin) == "string" and h.bo7_skin or ""
    if alt ~= want then setDvar("bw_hero_alt", want) end
    local ask = rawDvar("bw_hero_ask") or ""
    if ask ~= "" and ask ~= rawDvar("bw_hero_ans") then
      local id = (tonumber(ask) or 0) - 100
      local f = heroAt(id)
      setDvar("bw_hero_ans_m", O.ownModel(id) or "-")
      setDvar("bw_hero_ans_s", f and f.idx == id and type(f.bo7_skin) == "string" and f.bo7_skin or "")
      setDvar("bw_hero_ans", ask)                                              -- last: the script waits for this one
    end
  end
'''

MENU = [
    ('the saved pick', '''    for _, k in ipairs(PICK_KEYS) do
      local mv, dv = O.pickMem[k], rawDvar(k)
''', '''    O.refit()
    for _, k in ipairs(PICK_KEYS) do
      local mv, dv = O.pickMem[k], rawDvar(k)
'''),
    ('the codes for friends', CODES_OLD, CODES_NEW),
    ('the help for the hero script', '      pcall(sendHero)   -- 12-09 HEROES-COOP-400\n', '      pcall(sendHero)   -- 12-09 HEROES-COOP-400\n      pcall(O.hostHelp)\n'),
    ('the words under a hero', '''    local sk = heroSkin(h)
    if sk ~= "" then
      local op, rest = string.match(sk, "_pl_([%a%d]+)_(.-)_skin$")
''', '''    local off = O.packOff(h)
    if off then return "Own body is in " .. off:gsub("^bw_own_chars_", "pack ") .. " (off): Character Studio, My operator" end
    local sk = heroSkin(h)
    if sk ~= "" then
      local op, rest = string.match(sk, "_pl_([%a%d]+)_(.-)_skin$")
'''),
]


def menu(text):
    """blackwing_operators_post.lua -> the same with the lists of the packs instead of its own table"""
    src = text.replace('\r\n', '\n')
    if src.count(BEGIN) != 1 or src.count(END) != 1 or SKIN_HOOK not in src or BODY_HOOK not in src:
        raise Changed('the menu script: the table of own bodies is not where it was')
    a = src.index(BEGIN)
    b = src.index(END, a) + len(END) + 1
    src = src[:a] + BLOCK + src[b:]
    for what, old, new in MENU:
        if src.count(new) == 1:
            continue
        src = once(src, old, new, 'the menu script, ' + what)
    return src.replace('\n', '\r\n') if '\r\n' in text else src


# ------------------------------------------------------------------------------------------------ the hero script
TABLE = re.compile(r'''    level\.bwh_custom_models = \[\];
    level\.bwh_map_code = getdvar\(@"mapname", ""\);
    if \((?:level\.bwh_map_code == "[a-z0-9_]+"(?: \|\| )?)+\)
    \{
(?:        level\.bwh_custom_models\[\d+\] = "bw_ch_[a-z0-9_]+";
)+    \}
''')
TABLE_NEW = '''    level.bwh_custom_models = [];                       // bodies of friends' picks, asked from the host's menu when one comes in
    level.bwh_custom_skins = [];                        // and the BO7 look of the same heroes, for a pack the host does not have on
    setdvar("bw_hero_alt", "");                         // made here because a menu cannot make a dvar; the menu fills them
    setdvar("bw_hero_ask", "");
    setdvar("bw_hero_ans", "");
    setdvar("bw_hero_ans_m", "");
    setdvar("bw_hero_ans_s", "");
'''
FRIEND_OLD = '''        self.bwh_pbody = "";
        self.bwh_pcode = self.bwh_hn;
        if (self.bwh_hn > 100)
        {
            if (isdefined(level.bwh_custom_models[self.bwh_hn]) && getdvarint("bw_hero_custom", 1) >= 1)
'''
FRIEND_NEW = '''        // the host's menu knows which character packs are on: asked once per hero, one question at a time (the turn runs out by itself).
        // No answer = the player keeps what he wears; his menu sends the pick again every 10 seconds
        if (self.bwh_hn > 100 && !isdefined(level.bwh_custom_models[self.bwh_hn]))
        {
            while (isdefined(level.bwh_ask_t) && gettime() < level.bwh_ask_t)
            {
                wait 0.1;
            }
            if (!isdefined(level.bwh_custom_models[self.bwh_hn]))
            {
                level.bwh_ask_t = gettime() + 900;
                setdvar("bw_hero_ask", "" + self.bwh_hn);
                wait 0.7;
                if (getdvar(@"bw_hero_ans", "") != "" + self.bwh_hn)
                {
                    continue;
                }
                level.bwh_custom_skins[self.bwh_hn] = getdvar(@"bw_hero_ans_s", "");
                level.bwh_custom_models[self.bwh_hn] = getdvar(@"bw_hero_ans_m", "-");
            }
        }
        self.bwh_pbody = "";
        self.bwh_pcode = self.bwh_hn;
        if (self.bwh_hn > 100)
        {
            if (isdefined(level.bwh_custom_models[self.bwh_hn]) && modelexists(level.bwh_custom_models[self.bwh_hn]) && getdvarint("bw_hero_custom", 1) >= 1)
'''
LOOK_OLD = '''            else
            {
                self.bwh_pcode = level.bwh_z;
            }
        }
        if (self.bwh_hn < 1)
        {
            self.bwh_psig = level.bwh_z - 1;
        }
        self.bwh_pskin = "";
'''
LOOK_NEW = '''            else
            {
                self.bwh_pcode = level.bwh_z;
            }
        }
        if (self.bwh_hn < 1)
        {
            self.bwh_psig = level.bwh_z - 1;
        }
        self.bwh_pskin = "";
        // the host has not got the pack of this hero: the BO7 look of the hero, as before the packs
        if (self.bwh_hn > 100 && self.bwh_pbody == "" && isdefined(level.bwh_custom_skins[self.bwh_hn]) && level.bwh_custom_skins[self.bwh_hn] != "")
        {
            self.bwh_pcode = self.bwh_hn - 100;
            self.bwh_pskin = level.bwh_custom_skins[self.bwh_hn];
        }
'''
APPLY_OLD = '''    self.bwh_try_ref = "";
    if (!self.bwh_is_custom)
    {
'''
APPLY_NEW = '''    // a body that is not in the game (its pack is off) would make the player invisible: the BO7 look of the hero instead
    if (self.bwh_is_custom && !modelexists(self.bwh_want_body))
    {
        self.bwh_is_custom = level.bwh_z;
        self.bwh_want_body = "";
        if (self == level.bwh_p)
        {
            self.bwh_want_skin = getdvar(@"bw_hero_alt", "");
        }
    }
    self.bwh_try_ref = "";
    if (!self.bwh_is_custom)
    {
'''
CAM_OLD = '''    if (self.bwh_cam_mode == 1)
    {
        self.bwh_cam_want = 1;
    }
    else if (self.bwh_cam_mode < 1)
    {
        self.bwh_cam_want = level.bwh_z;
    }
'''
CAM_MID = '''    // first person unless bw_hero_cam is 1: a body that is not drawn leaves only a gun floating in front of the camera (12-24, Point of Contact).
    // Never behind the player while a BO3 gun is in the hand (bw_rg_off): that gun is placed at the eye. The F7 menu's Camera still works (bw_cam3).
    self.bwh_cam_want = level.bwh_z;
    if (self.bwh_cam_mode == 1 && !isdefined(self.bw_rg_off))
    {
        self.bwh_cam_want = 1;
    }
'''
WATCH_OLD = '''        if (self.bwh_cam_now != self.bwh_cam_seen)
        {
'''
WATCH_MID = '''        // with bw_hero_cam 1: a BO3 gun comes out = first person, it is put away = behind the player again
        if (self.bwh_cam_now != self.bwh_cam_seen || (self.bwh_cam_now == 1 && isdefined(self.bw_rg_off) && self.bwh_cam3 >= 1) || (self.bwh_cam_now == 1 && !isdefined(self.bw_rg_off) && self.bwh_cam3 < 1))
        {
'''
CAM_NEW = '''    // first person unless bw_hero_cam is 1. Only a CHANGE of that switch moves the camera, never a round, a respawn or a gun: the view belongs to
    // the player (pause menu, F7). A BO3 gun works in both views (owner 12-24: "why does it keep switching me").
    self.bwh_cam_want = level.bwh_z;
    if (self.bwh_cam_mode == 1)
    {
        self.bwh_cam_want = 1;
    }
    if (!isdefined(self.bwh_cam_act))
    {
        self.bwh_cam_act = level.bwh_z;
    }
    if (self.bwh_cam_act == self.bwh_cam_want)
    {
        return;
    }
    self.bwh_cam_act = self.bwh_cam_want;
'''
WATCH_NEW = WATCH_OLD
BACK_OLD = '''    if (self.bwh_cam3)
    {
        self setcamerathirdperson(level.bwh_z);
        self.bwh_cam3 = level.bwh_z;
    }
    if (self == level.bwh_p)
'''
BACK_NEW = '''    // only a view this script made goes back with the hero
    if (isdefined(self.bwh_cam_act) && self.bwh_cam_act >= 1)
    {
        self setcamerathirdperson(level.bwh_z);
        self.bwh_cam3 = level.bwh_z;
        self.bwh_cam_act = level.bwh_z;
    }
    if (self == level.bwh_p)
'''


def heroes(text):
    """zm_blackwing_heroes.gsc -> no table, no list of maps, a body only when the game has it, and first person unless bw_hero_cam is 1"""
    src = text.replace('\r\n', '\n')
    if TABLE_NEW not in src:
        if len(TABLE.findall(src)) != 1:
            raise Changed('the hero script: the table of own bodies is not where it was')
        src = TABLE.sub(lambda _m: TABLE_NEW, src)
    src = src.replace(CAM_MID, CAM_OLD).replace(WATCH_MID, WATCH_OLD)               # the camera rule of 12-24 02:37
    for what, old, new in (('the pick of a friend', FRIEND_OLD, FRIEND_NEW), ('the look of a friend', LOOK_OLD, LOOK_NEW), ('putting the body on', APPLY_OLD, APPLY_NEW),
                           ('the camera', CAM_OLD, CAM_NEW), ('the camera watch', WATCH_OLD, WATCH_NEW),
                           ('the camera without a hero', BACK_OLD, BACK_NEW)):
        if src.count(new) != 1:
            src = once(src, old, new, 'the hero script, ' + what)
    return src.replace('\n', '\r\n') if '\r\n' in text else src
