"""level_lua.py: the two menu files of an own map (start on its own level; its name and pictures), made from the two of Nacht by d902dbdf (staged/own_map_empty_1222/pack_lua).
make(own, maps.json line, host map, row numbers of the host's Standard rows) -> {file name: text}. Every place must be found, else nothing is made."""
import os, re
S = os.path.dirname(os.path.abspath(__file__)) + '/lua/'
ROWS = {'zm_sat_ruby': (72, 50, 217), 'zm_sat_firefly': (58, 24, 223), 'zm_sat_mantis': (1000000000, 1000000001), 'zm_sat_locust': (1000000002, 1000000003), 'zm_sat_hornet': (1000000004, 1000000005), 'zm_sat_scarab': (1000000006, 1000000007)}   # SRC.sat_zm_category_classic of our menu


def text(n):
    with open(S + n, encoding='utf-8') as f: return f.read()


def make(own, m, host, images):
    level, title, k = m['level'], m['title'], m['short']; out = {}
    def put(t, a, b, n=1):
        if t.count(a) != n: raise SystemExit('%d times, expected %d: %s' % (t.count(a), n, a))
        return t.replace(a, b)
    t = text('bw_own_nacht_map_post.lua'); head = t.index('do\n'); t = t[head:]
    t = put(t, 'local MAP, FROM = "zm_bw_nacht", "zm_sat_firefly"', 'local MAP, FROM = "%s", "%s"' % (level, host))
    t = put(t, 'local ROWS = { [58] = true, [24] = true, [223] = true }        -- Ashes, Standard, solo and squad', 'local ROWS = { %s }        -- the Standard rows of the host map, solo and squad' % ', '.join('[%d] = true' % r for r in ROWS[host]))
    t = put(t, ';bwown=zm_prototype;', ';bwown=%s;' % own); t = put(t, 'the start is not changed', 'the start is not changed', t.count('the start is not changed'))
    t = t.replace('"BW_OWN_NACHT_MAP"', '"BW_OWN_LEVEL_%s"' % k.upper()).replace('bw_own_nacht_map: ', 'bw_own_level_%s: ' % k).replace('bw_nacht_own', 'bw_level_own')
    t = t.replace(': Nacht starts on its own map ', ': %s starts on its own map ' % title).replace('our Nacht row starts', 'our %s row starts' % title).replace('with an unknown list of steps Nacht starts the old way', 'with an unknown list of steps it starts the old way')
    out['bw_own_level_%s_post.lua' % k] = '-- %s starts on its OWN map (%s). Made by staged/own_levels_1224/level_lua.py from bw_own_nacht_map_post.lua; dvar bw_level_own 0 = off. NOT PLAYED IN BO7 YET.\n' % (title, level) + t
    t = text('bw_own_nacht_names_post.lua'); t = t[t.index('do\n'):]
    t = put(t, 'local MAP, OLD, TEMPLATE, TITLE = "zm_bw_nacht", "zm_sat_firefly", "zm_sat_ruby", "Nacht der Untoten"', 'local MAP, OLD, TEMPLATE, TITLE = "%s", "%s", "zm_sat_ruby", "%s"' % (level, host, title))
    t = put(t, 'if map == OLD then return waiting() end', 'if map == OLD and (OLD ~= TEMPLATE or waiting()) then return waiting() end')      # Kino: its old host map is also the pattern of the map record
    t = put(t, 'local CARD, LOADING = "bw_own_zm_prototype_card", "bw_own_zm_bw_nacht_loading"', 'local CARD, LOADING = "%s", "%s"' % images)
    t = t.replace('"BW_OWN_NACHT_NAMES"', '"BW_OWN_LEVEL_%s_NAMES"' % k.upper()).replace('bw_own_nacht_names: ', 'bw_own_level_%s_names: ' % k).replace('bw_nacht_names', 'bw_level_names')
    out['bw_own_level_%s_names_post.lua' % k] = '-- lobby card, header and loading screen say %s. Made by level_lua.py from bw_own_nacht_names_post.lua; dvar bw_level_names 0 = off.\n' % title.upper() + t
    for n, x in out.items():
        code = re.sub(r'--[^\n]*', '', x)
        if re.search(r'zm_bw_nacht|zm_prototype|Nacht', code): raise SystemExit('Nacht is left in ' + n)
    return out
