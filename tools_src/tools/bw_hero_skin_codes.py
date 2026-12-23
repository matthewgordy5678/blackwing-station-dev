"""HEROES-COOP-400 (Claude 10, 2026-12-09): one code per BO7 operator skin ref, shared by the operators Lua and the hero GSC.

A friend's hero pick lives in THEIR PC's kronos_bo6_var, which the host's script can not read. In a match the friend's
blackwing_operators_post.lua therefore tells the server Engine.NotifyServer("bw_hero_pick", 40000 + code), and
zm_blackwing_heroes.gsc (bundled into zm_bwb_core) turns the code back into the skin ref. Strings can't be sent, so the
code is the position in ONE append-only table, data/bw_hero_skin_codes.json (never renumber or reuse a code; code 0 = no pick).

    py -3.12 tools/bw_hero_skin_codes.py --check            the Lua, the GSC and the table agree and every hero skin has a code (exit 1 if not)
    py -3.12 tools/bw_hero_skin_codes.py --sync             add a code (next number) for every bo7_skin ref in the heroes data that has none (the only write)
    py -3.12 tools/bw_hero_skin_codes.py --gsc-block        print the GSC function bwh_pcodes() made from the table
    py -3.12 tools/bw_hero_skin_codes.py --lua-rows         print the Lua table rows

HEROES-FRIEND-UI-401 (Claude 10, 2026-12-09): the friends' stand-alone picker mod (mods/bw_friend_heroes) carries the hero NAMES (text only) next to the
same codes: one row per hero "NAME=code" (code = this table's code for the hero's bo7_skin), grouped by era.
    py -3.12 tools/bw_hero_skin_codes.py --friend-block      print the BWF_HEROES block
    py -3.12 tools/bw_hero_skin_codes.py --friend-sync FILE  rewrite the BWF_HEROES block of that Lua file from the heroes data + the table (the only write)
    py -3.12 tools/bw_hero_skin_codes.py --check --friend FILE   also check that block (every hero with a skin once, the right code, the right era)

HEROES-FRIEND-PERK-404 (Claude 10, 2026-12-09): a friend's hero SIGNATURE PERK. The row is now "NAME=code:sig" where sig = perkIdx * 8 + level (0 = no
signature perk, only the "own perk" Fat Wallet); the picker sends Engine.NotifyServer("bw_hero_pick", 50000 + sig) next to the 40000 + code message and
zm_blackwing_perks (bw_hero_perk_watch) gives the perk free. sig is computed here with the SAME rule as blackwing_operators_post.lua sigLoadout
(tables SIG_PERK / FACTOR / OWN_PTS read out of that Lua, the heroes' BO3 signature rows out of blackwing_hero_extras_data_post.lua, perk indexes out of
blackwing_perks_data_post.lua), so the friend gets exactly what the host's menu would put into bw_aug_perks.
"""
import argparse
import json
import math
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(os.path.dirname(HERE), "data", "bw_hero_skin_codes.json")
MENU = "C:/BO7 Kronos/cod25/kronos/mods/blackwing_menu"
LUA = MENU + "/lua/blackwing_operators_post.lua"
GSC = MENU + "/gsc_src/zm_blackwing_heroes.gsc"
HEROES = MENU + "/lua/blackwing_heroes_data_post.lua"
EXTRAS = MENU + "/lua/blackwing_hero_extras_data_post.lua"
PERKS = MENU + "/lua/blackwing_perks_data_post.lua"
BEGIN, END = "// BWH_SKIN_CODES begin", "// BWH_SKIN_CODES end"
LBEGIN, LEND = "-- BWH_SKIN_CODES begin", "-- BWH_SKIN_CODES end"
BASE, MAXCODE = 40000, 999            # value = BASE + code -> 40001..40999 (395 uses 30000..39999)
KEY = re.compile(r"^[a-z0-9_]+$")


def load(path=None):
    with open(path or DATA, encoding="utf-8") as f:
        codes = json.load(f)["codes"]
    bad = [k for k, v in codes.items() if not KEY.match(k) or not isinstance(v, int) or isinstance(v, bool) or not 1 <= v <= MAXCODE]
    if bad:
        raise ValueError("bad entries (key a-z0-9_, code 1-%d): %s" % (MAXCODE, ", ".join(bad)))
    seen = {}
    for k, v in codes.items():
        if v in seen:
            raise ValueError("code %d used twice: %s and %s" % (v, seen[v], k))
        seen[v] = k
    return codes


def hero_skins(text):
    """every distinct bo7_skin ref in the heroes data Lua"""
    return sorted(set(re.findall(r'bo7_skin="([a-z0-9_]+)"', text)))


def lua_rows(codes):
    return "\n".join("    %s = %d," % (k, v) for k, v in sorted(codes.items(), key=lambda kv: kv[1]))


def gsc_block(codes):
    rows = "\n".join('    level.bwh_sc[%d] = "%s";' % (v, k) for k, v in sorted(codes.items(), key=lambda kv: kv[1]))
    return (BEGIN + " (tools/bw_hero_skin_codes.py from data/bw_hero_skin_codes.json - do not edit by hand)\n"
            "bwh_pcodes()\n{\n    level.bwh_sc = [];\n" + rows + "\n}\n" + END)


def lua_block(codes):
    return (LBEGIN + " (tools/bw_hero_skin_codes.py from data/bw_hero_skin_codes.json - do not edit by hand)\n"
            "  local HCODES = {\n" + lua_rows(codes) + "\n  }\n  " + LEND)


def lua_codes(text):
    i, j = text.find(LBEGIN), text.find(LEND)
    if i < 0 or j < i:
        return None
    return {k: int(v) for k, v in re.findall(r"^\s*([a-z0-9_]+) = (\d+),", text[i:j], re.M)}


def gsc_codes(text):
    i, j = text.find(BEGIN), text.find(END)
    if i < 0 or j < i:
        return None
    return {k: int(v) for v, k in re.findall(r'level\.bwh_sc\[(\d+)\] = "([a-z0-9_]+)";', text[i:j])}


FBEGIN, FEND = "-- BWF_HEROES begin", "-- BWF_HEROES end"


SIG_MAX = 2047          # 50000 + sig must stay below 52048 (bwh_hear range) -> perk idx <= 255
OWN_IDX = 3             # Fat Wallet, the BO3 "own perk": the GSC (bw_hero_perk_watch) gives idx 3 itself


def _read(path):
    with open(path, encoding="utf-8") as f:
        return f.read()


def sig_rule(ops_text, extras_text, perks_text):
    """read the host menu's own signature perk rule out of its Lua -> (SIG_PERK {kind: (name, fallback idx, step or None)}, FACTOR set, own_scale,
    own perk (name, fallback), {perk name: idx}, {hero idx: (kind, value)})"""
    i = ops_text.find("local SIG_PERK = {")
    j = ops_text.find("local FACTOR = {")
    k = ops_text.find("local OWN_PTS = {")
    if min(i, j, k) < 0:
        raise ValueError("operators Lua: SIG_PERK / FACTOR / OWN_PTS not found")
    sp = {}
    for kind, name, idx, step in re.findall(r'(\w+) = \{ "([^"]+)", (\d+)(?:, ([0-9.]+))? \}', ops_text[i:j]):
        sp[kind] = (name, int(idx), float(step) if step else None)
    factor = set(re.findall(r"(\w+) = true", ops_text[j:k]))
    own = re.search(r'local OWN_PTS = \{ "([^"]+)", (\d+) \}', ops_text[k:k + 200])
    sc = re.search(r"own_scale = ([0-9.]+)", extras_text)
    if not sp or not own or not sc:
        raise ValueError("operators / extras Lua: signature rule not readable")
    pidx = {}
    for idx, name in re.findall(r'idx=(\d+), id="[^"]*", tag="[^"]*", name="([^"]*)"', perks_text):
        pidx.setdefault(name, int(idx))
    a, b = extras_text.find("CHARACTER MAKER BEGIN sig"), extras_text.find("CHARACTER MAKER END sig")
    if a < 0 or b < a:
        raise ValueError("extras Lua: sig block not found")
    sig = {}
    for hidx, kind, val in re.findall(r'\[(\d+)\] = \{ "[^"]*", "(?:[^"\\]|\\.)*", "([a-z_]+)", ([-0-9.]+),', extras_text[a:b]):
        sig[int(hidx)] = (kind, float(val))
    return sp, factor, float(sc.group(1)), (own.group(1), int(own.group(2))), pidx, sig


def hero_sig(hidx, rule):
    """the hero's signature perk as sig = perkIdx * 8 + level (0 = none), the same arithmetic as sigLoadout in blackwing_operators_post.lua"""
    sp, factor, scale, _own, pidx, sig = rule
    if hidx not in sig or sig[hidx][0] not in sp:
        return 0
    kind, val = sig[hidx]
    name, fb, step = sp[kind]
    lv = 1
    if step:
        amount = abs(val - 1) if kind in factor else val
        lv = math.floor(amount * scale / step + 0.5)
    lv = max(1, min(6, lv))
    idx = pidx.get(name, fb)
    if not 0 <= idx * 8 + lv <= SIG_MAX:
        raise ValueError("hero %d: perk %s idx %d does not fit the 50000 + sig message" % (hidx, name, idx))
    return idx * 8 + lv


def friend_rows(heroes_text, codes, rule=None):
    """-> (eras [(id, name)], rows [(era id, name, code, sig)]) of every hero that has a bo7_skin; sorted by era then name.
    rule = sig_rule(...) (default: read from the live menu Lua)"""
    if rule is None:
        rule = sig_rule(_read(LUA), _read(EXTRAS), _read(PERKS))
    if rule[3][0] != "Fat Wallet" or rule[4].get("Fat Wallet", rule[3][1]) != OWN_IDX:
        raise ValueError("the own perk is not Fat Wallet idx %d any more: change OWN_IDX here and in bw_hero_perk_watch" % OWN_IDX)
    eras = [(int(i), n) for i, n in re.findall(r'\{ id = (\d+), name = "([^"]*)" \}', heroes_text)]
    rows = []
    for m in re.finditer(r'\{ idx=(\d+), name="([^"]*)", cap="[^"]*", era=(\d+),[^\n]*?(?:bo7_skin="([a-z0-9_]+)")? \}', heroes_text):
        hidx, name, era, skin = m.groups()
        if skin and int(era) >= 1:
            if skin not in codes:
                raise ValueError("hero %s: skin %s has no code (use --sync)" % (name, skin))
            if not re.fullmatch(r"[A-Z0-9 .'()&/!:,-]+", name):
                raise ValueError("hero name with an unexpected character: %r" % name)
            rows.append((int(era), name, codes[skin], hero_sig(int(hidx), rule)))
    rows.sort(key=lambda r: (r[0], r[1]))
    return eras, rows


def friend_block(heroes_text, codes, rule=None):
    eras, rows = friend_rows(heroes_text, codes, rule)
    names = dict(eras)
    out = [FBEGIN + " (tools/bw_hero_skin_codes.py from the heroes data + data/bw_hero_skin_codes.json - do not edit by hand)",
           "  local ERAS = {"]
    for eid in sorted({r[0] for r in rows}):
        out.append('    { id = %d, name = "%s", rows = {' % (eid, names.get(eid, "ERA %d" % eid)))
        line = "     "
        for r in [r for r in rows if r[0] == eid]:
            item = ' "%s=%d:%d",' % (r[1], r[2], r[3])
            if len(line) + len(item) > 150:
                out.append(line)
                line = "     "
            line += item
        out.append(line)
        out.append("    } },")
    out.append("  }")
    out.append(FEND)
    return "\n".join(out)


def friend_parse(text):
    """-> {era id: [(name, code, sig)]} read back out of a Lua file's BWF_HEROES block (None = block missing)"""
    i, j = text.find(FBEGIN), text.find(FEND)
    if i < 0 or j < i:
        return None
    got = {}
    for eid, body in re.findall(r'\{ id = (\d+), name = "[^"]*", rows = \{(.*?)\} \},', text[i:j], re.S):
        got[int(eid)] = [(n, int(c), int(s)) for n, c, s in re.findall(r'"([^"=]+)=(\d+):(\d+)"', body)]
    return got


def friend_sync(path, heroes_text, codes, rule=None):
    with open(path, encoding="utf-8", newline="") as f:
        t = f.read()
    i, j = t.find(FBEGIN), t.find(FEND)
    if i < 0 or j < i:
        raise ValueError("%s: BWF_HEROES markers not found" % path)
    j = j + len(FEND)
    t = t[:i] + friend_block(heroes_text, codes, rule) + t[j:]   # the markers sit at column 0, the block is its own text
    with open(path, "w", encoding="utf-8", newline="") as f:
        f.write(t)


def check_friend(path, heroes_text, codes, rule=None):
    with open(path, encoding="utf-8") as f:
        got = friend_parse(f.read())
    if got is None:
        return ["friend Lua BWF_HEROES: not found"]
    _eras, rows = friend_rows(heroes_text, codes, rule)
    want = {}
    for eid, n, c, s in rows:
        want.setdefault(eid, []).append((n, c, s))
    out = []
    if sorted(got) != sorted(want):
        out.append("friend Lua eras %s, want %s" % (sorted(got), sorted(want)))
    for eid in sorted(set(got) & set(want)):
        if got[eid] != want[eid]:
            d = sorted(set(got[eid]) ^ set(want[eid]))
            out.append("friend Lua era %d differs: %s" % (eid, ", ".join("%s=%d:%d" % x for x in d[:8])))
    if any(c not in codes.values() for e in got.values() for _n, c, _s in e):
        out.append("friend Lua uses a code that is not in the table")
    return out


def check(lua=LUA, gsc=GSC, heroes=HEROES, codes_path=None, friend=None):
    """-> list of problems (empty = the Lua, the GSC and the table agree, every hero skin has a code)"""
    codes, out = load(codes_path), []
    with open(lua, encoding="utf-8") as f:
        lt = f.read()
    with open(gsc, encoding="utf-8") as f:
        gt = f.read()
    with open(heroes, encoding="utf-8") as f:
        ht = f.read()
    for name, got in (("Lua HCODES", lua_codes(lt)), ("GSC bwh_pcodes", gsc_codes(gt))):
        if got is None:
            out.append("%s: not found" % name)
        elif got != codes:
            diff = sorted(set(got.items()) ^ set(codes.items()))
            out.append("%s differs from the table: %s" % (name, ", ".join("%s=%d" % kv for kv in diff[:12])))
    miss = [s for s in hero_skins(ht) if s not in codes]
    if miss:
        out.append("hero skins without a code (use --sync): %s" % ", ".join(miss[:12]))
    if friend:
        out += check_friend(friend, ht, codes)
    return out


def sync(codes_path=None, heroes=HEROES):
    p = codes_path or DATA
    codes = load(p)
    with open(heroes, encoding="utf-8") as f:
        refs = hero_skins(f.read())
    with open(p, encoding="utf-8") as f:
        j = json.load(f)
    added = []
    for r in refs:
        if r not in j["codes"]:
            j["codes"][r] = max(j["codes"].values(), default=0) + 1
            added.append(r)
    with open(p, "w", encoding="utf-8", newline="\n") as f:
        json.dump(j, f, indent=1)
        f.write("\n")
    return added


def main(argv=None):
    a = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    a.add_argument("--check", action="store_true")
    a.add_argument("--sync", action="store_true")
    a.add_argument("--gsc-block", action="store_true")
    a.add_argument("--lua-rows", action="store_true")
    a.add_argument("--friend-block", action="store_true")
    a.add_argument("--friend-sync", metavar="FILE")
    a.add_argument("--friend", metavar="FILE", help="with --check: also check this friend mod Lua")
    a.add_argument("--lua", default=LUA)
    a.add_argument("--gsc", default=GSC)
    a.add_argument("--heroes", default=HEROES)
    a.add_argument("--codes")
    o = a.parse_args(argv)
    if o.sync:
        added = sync(o.codes, o.heroes)
        print("added %d: %s" % (len(added), ", ".join(added)))
        return 0
    if o.friend_block or o.friend_sync:
        with open(o.heroes, encoding="utf-8") as f:
            ht = f.read()
        if o.friend_sync:
            friend_sync(o.friend_sync, ht, load(o.codes))
            print("rewrote the BWF_HEROES block of %s" % o.friend_sync)
        else:
            print(friend_block(ht, load(o.codes)))
        return 0
    if o.gsc_block:
        print(gsc_block(load(o.codes)))
        return 0
    if o.lua_rows:
        print(lua_block(load(o.codes)))
        return 0
    probs = check(o.lua, o.gsc, o.heroes, o.codes, o.friend)
    for p in probs:
        print("PROBLEM:", p)
    print("OK: the Lua, the GSC and %d codes agree" % len(load(o.codes)) if not probs else "FAIL: %d problem(s)" % len(probs))
    return 1 if probs else 0


if __name__ == "__main__":
    sys.exit(main())
