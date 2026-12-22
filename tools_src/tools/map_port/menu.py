"""The places in Kronos that have to know a map: menu row, loading picture list, minimap row, the mod's text, mods.json.

Like the script these files hold hand-made parts, so rows are added and taken out; nothing is generated again. Line ends stay."""
import json
import re

from .env import HOST, Stop

ROOM = 40                                     # slots of the menu's own-maps rows (own_map_rows.MAX_MAPS)


def _rows_tool(tools):
    import sys
    if tools not in sys.path:
        sys.path.insert(0, tools)
    import own_map_rows as R
    return R


def lua_check(text, tools, what):
    err = _rows_tool(tools).lua_error(text)
    if err:
        raise Stop('The changed file %s is not good Lua%s. Nothing was written.' % (
            what, ': the check needs the Python package lupa (use py -3.12)' if err == 'not checked' else ' (%s)' % err))
    return text


def _eol(text):
    return '\r\n' if '\r\n' in text else '\n'


def _code(line):
    """a Lua line without its comment"""
    return re.split(r'--', line, maxsplit=1)[0]


def _table(text, start, what):
    """span of the inside of a Lua table that starts with the line `start` and ends with a brace at the same depth"""
    m = re.search(r'(?m)^([ \t]*)%s[ \t]*\{[^\n]*\n' % re.escape(start), text)
    if not m:
        raise Stop('The file %s has no table "%s"; it is not the version this tool knows.' % (what, start))
    e = re.compile(r'(?m)^%s\}' % re.escape(m.group(1))).search(text, m.end())
    if not e:
        raise Stop('The table "%s" in %s has no end.' % (start, what))
    return m.end(), e.start()


# ---- the menu row ----------------------------------------------------------------------------------------------------
def rows(text, tools):
    """{map: slot} of the menu"""
    return _rows_tool(tools).old_slots(text)


def cursed_clash(text, tools, extra=0):
    """The Cursed list numbers our rows one after another from a fixed start and runs into three fixed rows when there are too
    many. -> (rows now + extra, the most that fit, list of numbers used twice)"""
    code = '\n'.join(_code(q) for q in text.split('\n'))
    m = re.search(r'local ext_base = [^\n]*and (\d+) or (\d+)', code)
    if not m:
        return len(rows(text, tools)) + extra, ROOM, []
    a, b = _table(text, 'local SR_CUSTOM =', 'the menu')
    n = len(rows(text, tools)) + len(re.findall(r'\bkey\s*=', '\n'.join(_code(q) for q in text[a:b].split('\n')))) + extra
    fixed = [int(v) for v in re.findall(r'\bcursed_(?:surv_)?base = (\d+)', code)]
    taken = {v + k for v in fixed for k in (0, 1)}
    # the second list is a list of its own; the first one shares the screen's numbers with both kinds of fixed rows
    twice = [int(m.group(1)) + k for k in range(2 * n) if int(m.group(1)) + k in taken]
    lo = [v for v in sorted(taken) if v >= int(m.group(1))]
    return n, (lo[0] - int(m.group(1))) // 2 if lo else ROOM, twice


def add_row(text, name, title, game, tools, image=None, desc=None):
    R = _rows_tool(tools)
    b, e = R.block_span(text)
    if name in rows(text, tools):
        return text
    n, most, twice = cursed_clash(text, tools, 1)
    if twice:
        raise Stop('The menu has room for %d of our maps in the Cursed list and this would be number %d. Take one out first '
                   '(or let the menu file be changed to use other numbers).' % (most, n))
    used = set(rows(text, tools).values())
    slot = next(s for s in range(ROOM) if s not in used)
    game = R.FIRST_GAME.get(name) or game
    if game not in R.GAMES:
        raise Stop('The game %r of %s is none of: %s' % (game, name, ', '.join(R.GAMES)))
    m = {'title': title, 'game': game, 'host': HOST, 'image': image,
         'desc': desc or '%s on its own stage, high above a BO7 map. What is not built yet is BO7\'s own. Offline / private only.' % title}
    row = '\n'.join(R.make_block({name: m}, {name: slot}).split('\n')[2:-3]) + '\n'
    k = text.rindex('\n  }', b, e) + 1
    return text[:k] + row.replace('\n', _eol(text)) + text[k:]


def drop_row(text, name, tools):
    b, e = _rows_tool(tools).block_span(text)
    m = re.compile(r'    \{ slot = \d+, key = "own_%s".*?\},\r?\n' % re.escape(name), re.S).search(text, b, e)
    return text[:m.start()] + text[m.end():] if m else text


# ---- loading picture list, minimap, the mod's text -------------------------------------------------------------------
def add_loading(text, name):
    a, b = _table(text, 'local mine =', 'blackwing_own_maps_post.lua')
    if '["%s"]' % name in text[a:b]:
        return text
    k = text.rindex('true', a, b) + 4
    return text[:k] + ', ["%s"] = true' % name + text[k:]


def drop_loading(text, name):
    return text.replace(', ["%s"] = true' % name, '')


def add_minimap(text, name, title, mini):
    a, b = _table(text, 'local PACKS =', 'blackwing_own_minimap_post.lua')
    if '["%s"]' % name in text[a:b]:
        return text
    row = '    ["%s"] = { title = "%s", sheets = { { img = "%s", px = %d, x0 = %s, y1 = %s, s = %s, b = { %s }, lv = "0" } } },' % (
        name, re.sub(r'[^A-Za-z0-9 .\'-]', '', title).upper(), mini['img'], mini['px'], mini['x0'], mini['y1'], mini['s'],
        ', '.join(str(float(v)) for v in mini['b']))
    return text[:b] + row + _eol(text) + text[b:]


def drop_minimap(text, name):
    return re.sub(r'(?m)^    \["%s"\] = \{ title = [^\n]*\n' % re.escape(name), '', text)


DESC = re.compile(r'(each on a stage of its own: )(.*?)(\. Offline)')


def add_desc(text, title):
    m = DESC.search(text)
    if not m or title in m.group(2).split(', '):
        return text
    return text[:m.end(2)] + ', ' + title + text[m.end(2):]


def drop_desc(text, title):
    m = DESC.search(text)
    if not m:
        return text
    return text[:m.start(2)] + ', '.join(t for t in m.group(2).split(', ') if t != title) + text[m.end(2):]


# ---- mods.json -------------------------------------------------------------------------------------------------------
def switches(text):
    d = json.loads(text.lstrip('﻿'))
    if not isinstance(d.get('enabled'), dict):
        raise Stop('mods.json has no list "enabled".')
    return d


def switch(text, want):
    """mods.json with these mods on (True) or off (False). A mod folder WITHOUT an entry counts as on in Kronos, so every
    folder this tool places gets an entry."""
    d = switches(text)
    for k, v in want.items():
        d['enabled'][k] = bool(v)
    bom, end = '﻿' if text.startswith('﻿') else '', re.search(r'\s*\Z', text).group()
    return bom + json.dumps(d, indent=4).replace('\n', _eol(text)) + end
