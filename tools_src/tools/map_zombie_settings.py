"""Blackwing BO7 - per-map ZOMBIE settings for imported maps (12-01).

Data: data\\map_zombie_settings.json (per map key: max alive, spawn-delay %, health % (+ % per round), speed floor by
round, specials allow / deny / %), linked to the Enemy Maker (data\\enemies\\enemies.json, read only).
This tool GENERATES a small GSC block, and map_import WIRES IT IN: map_import.mood_zs_gsc() emits the block (proven
settings only - gsc_for(proven_only=True)) into every pack and calls it from the pack tick.

WIRING (done by map_import.mood_zs_gsc; what it does, for the record):
    usings = map_zombie_settings.gsc_usings(key)
    block  = map_zombie_settings.gsc_for(key)           # or gsc_for(key, settings_dict)
    call   : gp_<key>_zset(level.gp_<key>_want);           # in the pack tick, BEFORE "if (level.gp_<key>_want != 1) return;"
  1 = apply once (cap dvar, spawn-delay hook, specials dvar) and touch each NEW zombie once (health, speed floor) at most
  every 0.5 s; 0 = restore once. Kronos rules: no literal 0, level / entity fields only, no wait inside.

What the GSC reads / writes (see the 'settings' block of the JSON for proof levels):
    bw_max_zombies     dvar, read by zm_blackwing_enemies.gsc bw_mz_main (Enemy Maker cap). Set only if the player
                       left it at Default (empty / 0) and put back on restore.
    override_zombie_spawn_delay   BO7 hook (zm_round_spawning dump); stock delay x pct, the map's own hook kept.
    maxhealth / health, zombie_utils speed stack (key bw_zs_speed, priority 185 < Enemy Maker 190).
    bw_map_specials    dvar "pct|allow ids|deny ids" - PROPOSED: no script reads it yet (Enemy Maker change needed).

API: load(), settings_for(key), validate(data=None, enemies=None), apply_preview(key, rounds=30, players=1),
     preview_text(key, ...), gsc_for(key, s=None), gsc_usings(key), check(keys=None)
CLI: py -3.12 -I tools\\map_zombie_settings.py list | show KEY | preview KEY [--rounds N] [--players N] | check [KEY ...]
"""
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
WORKBENCH = os.path.dirname(HERE)
sys.path.insert(0, HERE)
import map_mood  # noqa: E402  (shared: gnum / gstr / safe_key / compile_check)

DATA_JSON = os.path.join(WORKBENCH, "data", "map_zombie_settings.json")
ENEMIES_JSON = os.path.join(WORKBENCH, "data", "enemies", "enemies.json")
SPEEDS = ("walk", "run", "sprint", "super_sprint")
USINGS = [r"scripts\mp\zm\zm_utility", r"scripts\common\ai\aitypes\shared\zombie\zombie_utils",
          r"scripts\mp\zm\systems\zm_round_spawning"]


def load(path=None):
    with open(path or DATA_JSON, encoding="utf-8") as fh:
        return json.load(fh)


def load_enemies(path=None):
    try:
        with open(path or ENEMIES_JSON, encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return {"enemies": [], "round_plan": [], "special_rounds": []}


def _entry(data, key):
    maps = data.get("maps", {})
    best = ""
    for pfx in maps:
        if str(key).lower().startswith(pfx.lower()) and len(pfx) > len(best):
            best = pfx
    if not best:
        return None, None
    e, seen = maps[best], {best}
    while isinstance(e, dict) and e.get("same_as"):
        if e["same_as"] in seen or e["same_as"] not in maps:
            return best, None
        seen.add(e["same_as"])
        e = maps[e["same_as"]]
    return best, e


def settings_for(key, data=None):
    """the full settings for a map key (defaults filled in), or None when no entry matches"""
    data = data or load()
    _p, e = _entry(data, key)
    if e is None:
        return None
    s = json.loads(json.dumps(data.get("defaults", {})))
    for k, v in e.items():
        if k == "specials":
            s.setdefault("specials", {}).update(v)
        else:
            s[k] = v
    return s


def _int(v, d=0):
    try:
        return int(v)
    except (TypeError, ValueError):
        return d


def validate(data=None, enemies=None):
    """[(level, where, text)]: ranges, same_as links, Enemy Maker ids, theme rules (no Star Wars on Harvest)"""
    data = data or load()
    enemies = enemies or load_enemies()
    ens = {e["id"]: e for e in enemies.get("enemies", [])}
    out = []
    for key, raw in data.get("maps", {}).items():
        w = "map " + key
        if raw.get("same_as"):
            if _entry(data, key)[1] is None:
                out.append(("error", w, "same_as %s is missing or loops" % raw["same_as"]))
            continue
        s = settings_for(key, data)
        ma = _int(s.get("max_alive"))
        if ma and not 8 <= ma <= 64:
            out.append(("error", w, "max_alive must be 0 (leave) or 8..64"))
        if ma > 56:
            out.append(("warn", w, "max_alive over 56 (BO3 lesson: practical cap 56)"))
        if not 25 <= _int(s.get("spawn_delay_pct"), 100) <= 400:
            out.append(("error", w, "spawn_delay_pct 25..400"))
        if not 10 <= _int(s.get("health_pct"), 100) <= 1000:
            out.append(("error", w, "health_pct 10..1000"))
        if not 0 <= _int(s.get("health_per_round_pct")) <= 20:
            out.append(("error", w, "health_per_round_pct 0..20"))
        last = 0
        for r in s.get("speed_floor") or []:
            if r.get("speed") not in SPEEDS:
                out.append(("error", w, "speed_floor speed must be one of " + ", ".join(SPEEDS)))
            if _int(r.get("from")) < 1 or _int(r.get("from")) <= last:
                out.append(("error", w, "speed_floor 'from' must be 1+ and rising"))
            last = _int(r.get("from"))
        sp = s.get("specials") or {}
        if not 0 <= _int(sp.get("pct"), 100) <= 300:
            out.append(("error", w, "specials pct 0..300"))
        theme = s.get("theme", "any")
        for lst in ("allow", "deny"):
            for i in sp.get(lst) or []:
                if i not in ens:
                    out.append(("error", w, "specials %s: unknown Enemy Maker id '%s'" % (lst, i)))
        for i in sp.get("allow") or []:
            if i in ens and ens[i].get("kind") != "special":
                out.append(("warn", w, "allow lists SPECIALS only; variant '%s' has no effect (use deny for variants)" % i))
            th = ens.get(i, {}).get("theme", "any")
            if theme == "harvest" and th == "star_wars":
                out.append(("error", w, "Star Wars enemy '%s' allowed on a Harvest map (owner rule: never)" % i))
            if theme != "harvest" and th == "harvest":
                out.append(("warn", w, "Harvest enemy '%s' allowed on a non-Harvest map" % i))
        if set(sp.get("allow") or []) & set(sp.get("deny") or []):
            out.append(("error", w, "an id is both allowed and denied"))
        if theme == "harvest":
            missing = [i for i, e in ens.items() if e.get("theme") == "star_wars" and i not in (sp.get("deny") or [])]
            if missing:
                out.append(("warn", w, "Harvest map does not deny Star Wars ids: " + ", ".join(missing)))
    out.append(("info", "specials", "bw_map_specials is PROPOSED: no GSC reads it until the Enemy Maker is changed"))
    return out


# ------------------------------------------------------------------------------------------------- preview
def stock_spawn_delay(rn, players=1):
    """BO7 stock delay between round zombies (zm_round_spawning::function_5f35aa2e209190da, no special round)"""
    d = {1: 1.5, 2: 1.125, 3: 0.6675, 4: 0.5025}.get(players, 0.4125)
    for _ in range(1, min(rn, 60)):
        d *= 0.95
        if d <= 0.1:
            return 0.1
    return d


def apply_preview(key, rounds=30, players=1, data=None, enemies=None):
    """what the GSC would do each round on this map: list of dicts
    (round, cap, delay_stock, delay, health_x, speed_floor, specials, special_round, enemies[(id, kind, pct)])"""
    data = data or load()
    enemies = enemies or load_enemies()
    s = settings_for(key, data)
    if s is None:
        raise KeyError("no zombie settings for " + str(key))
    sp = s.get("specials") or {}
    allow, deny = set(sp.get("allow") or []), set(sp.get("deny") or [])
    try:
        import enemy_build  # read only: its round_table is the Enemy Maker's own preview
        table = enemy_build.round_table(enemies, rounds, harvest=s.get("theme") == "harvest")
    except Exception:  # noqa: BLE001 - preview still works without it
        table = [(rn, "", [], 0, "") for rn in range(1, rounds + 1)]
    out = []
    for rn, srn, rows, specials, boss in table:
        floor = None
        for r in sorted(s.get("speed_floor") or [], key=lambda r: _int(r.get("from"))):
            if rn >= _int(r.get("from")):
                floor = r.get("speed")
        hx = (_int(s.get("health_pct"), 100) + _int(s.get("health_per_round_pct")) * (rn - 1)) / 100.0
        keep = [(i, k, p) for i, _n, k, _w, p in ((r[0], r[1], r[2], r[3], r[4]) for r in rows)
                if i not in deny and (k != "special" or not allow or i in allow)]
        stock = stock_spawn_delay(rn, players)
        out.append({"round": rn, "cap": _int(s.get("max_alive")) or "default", "delay_stock": round(stock, 3),
                    "delay": round(max(0.1, stock * _int(s.get("spawn_delay_pct"), 100) / 100.0), 3),
                    "health_x": round(hx, 2), "speed_floor": floor or "-",
                    "specials": int(round(specials * _int(sp.get("pct"), 100) / 100.0)), "special_round": srn,
                    "boss": boss if boss not in deny else "", "enemies": keep})
    return out


def preview_text(key, rounds=30, players=1, data=None):
    L = ["%s  (players %d)  note: specials filter = proposed (needs Enemy Maker support)" % (key, players),
         "round  cap      delay(stock->map)  health x  speed floor   specials  special round / enemies"]
    for r in apply_preview(key, rounds, players, data):
        L.append("%5d  %-7s  %5.2f -> %5.2f s    %5.2f    %-12s  %3d       %s%s" % (
            r["round"], r["cap"], r["delay_stock"], r["delay"], r["health_x"], r["speed_floor"], r["specials"],
            ("** %s ** " % r["special_round"]) if r["special_round"] else "",
            ", ".join("%s %d%%" % (i, round(p)) for i, _k, p in r["enemies"])))
    return "\n".join(L)


# ------------------------------------------------------------------------------------------------- GSC
def gsc_usings(key=None, s=None):
    return list(USINGS)


def gsc_for(key, s=None, data=None, proven_only=False):
    """the GSC block for one pack: gp_<key>_zset(on) (+ gp_<key>_zset_delay when the spawn delay changes).
    12-01 final wire: named _zset (map_import already has gp_<key>_zs = the stuck-zombie rescue thread).
    proven_only=True (what map_import emits): settings whose data['settings'][name]['status'] is not 'proven'
    (spawn_delay_pct = hook_dump, specials = proposed) are left out."""
    s = s or settings_for(key, data)
    if s is None:
        raise KeyError("no zombie settings for " + str(key))
    spec_on = True
    if proven_only:
        st = (data or load()).get("settings", {})
        s = dict(s)
        for name in ("max_alive", "spawn_delay_pct", "health_pct", "health_per_round_pct", "speed_floor"):
            if (st.get(name) or {}).get("status") != "proven":
                s[name] = {"spawn_delay_pct": 100, "health_pct": 100, "speed_floor": []}.get(name, 0)
        spec_on = (st.get("specials") or {}).get("status") == "proven"
    g, q = map_mood.gnum, map_mood.gstr
    sk = map_mood.safe_key(key)
    k, fn = "gp_%s_z" % sk, "gp_%s_zset" % sk
    z = k + "z"
    cap = _int(s.get("max_alive"))
    dpct = _int(s.get("spawn_delay_pct"), 100)
    hp, hpr = _int(s.get("health_pct"), 100), _int(s.get("health_per_round_pct"))
    floor = sorted(s.get("speed_floor") or [], key=lambda r: _int(r.get("from")))
    sp = s.get("specials") or {}
    spec = "%d|%s|%s" % (_int(sp.get("pct"), 100), ",".join(sp.get("allow") or []) or "-", ",".join(sp.get("deny") or []) or "-")
    per_ai = hp != 100 or hpr > 0 or floor
    L = ["// ZOMBIES %s (tools\\map_zombie_settings.py): call %s(level.gp_%s_want) from the pack tick. Generated." % (key, fn, sk),
         "%s(on)" % fn, "{",
         "    if (!isdefined(level.%sd))" % k, "    {",
         "        level.%s = int(\"0\");" % z, "        level.%sd = level.%s;" % (k, z),
         "        level.%st = level.%s;" % (k, z), "        level.%scs = level.%s;" % (k, z), "    }",
         "    if (on == 1 && level.%sd != 1)" % k, "    {", "        level.%sd = 1;" % k]
    if cap:
        L += ["        level.%sc0 = getdvar(\"bw_max_zombies\");" % k,
              "        if (getdvarint(\"bw_max_zombies\", level.%s) < 1)" % z, "        {",
              "            setdvar(\"bw_max_zombies\", %s);" % q(cap), "            level.%scs = 1;" % k, "        }"]
    if dpct != 100:
        L += ["        level.%sd0 = level.override_zombie_spawn_delay;" % k,
              "        level.override_zombie_spawn_delay = &%s_delay;" % fn]
    L += (["        setdvar(\"bw_map_specials\", %s);" % q(spec)] if spec_on else []) + ["    }",
          "    else if (on != 1 && level.%sd == 1)" % k, "    {", "        level.%sd = level.%s;" % (k, z)]
    if cap:
        L += ["        if (level.%scs == 1 && getdvar(\"bw_max_zombies\") == %s)" % (k, q(cap)), "        {",
              "            setdvar(\"bw_max_zombies\", level.%sc0);" % k, "        }", "        level.%scs = level.%s;" % (k, z)]
    if dpct != 100:
        L.append("        level.override_zombie_spawn_delay = level.%sd0;" % k)
    L += (["        setdvar(\"bw_map_specials\", \"\");"] if spec_on else []) + ["    }"]
    if per_ai:
        L += ["    if (level.%sd != 1 || gettime() < level.%st)" % (k, k), "    {", "        return;", "    }",
              "    level.%st = gettime() + 500;" % k,
              "    level.%sr = zm_utility::get_round_number();" % k]
        if hp != 100 or hpr > 0:
            L.append("    level.%shp = %s + %s * (level.%sr - 1);" % (k, g(hp), g(hpr), k) if hpr > 0 else
                     "    level.%shp = %s;" % (k, g(hp)))
        if floor:
            L.append("    level.%ssn = undefined;" % k)
            for i, r in enumerate(reversed(floor)):
                L += ["    %sif (level.%sr >= %s)" % ("else " if i else "", k, g(_int(r.get("from")))), "    {",
                      "        level.%ssn = %s;" % (k, q(r.get("speed"))), "    }"]
        L += ["    level.%sa = getaiarray(zm_utility::get_zombie_team());" % k,
              "    for (level.%si = level.%s; level.%si < level.%sa.size; level.%si++)" % (k, z, k, k, k), "    {",
              "        level.%se = level.%sa[level.%si];" % (k, k, k),
              "        if (!isdefined(level.%se) || !isalive(level.%se))" % (k, k),
              "        {", "            continue;", "        }",
              ]
        if floor:
            # speed floor: only once the stock round speed is known, and only when it is SLOWER than the floor
            # (never slows a sprinter); a zombie without round_spawning_move_speed (our specials) is left alone
            L += ["        if (isdefined(level.%ssn) && isdefined(level.%se.round_spawning_move_speed) && !isdefined(level.%se.%sf))" % (k, k, k, k),
                  "        {", "            level.%se.%sf = 1;" % (k, k),
                  "            if (%s)" % " || ".join("(level.%se.round_spawning_move_speed === %s && (%s))" % (
                      k, q(slow), " || ".join("level.%ssn == %s" % (k, q(f)) for f in SPEEDS[i + 1:]))
                      for i, slow in enumerate(SPEEDS[:-1])),
                  "            {",
                  "                level.%se thread zombie_utils::function_a8ce00e0448cb6f0(level.%ssn, \"bw_zs_speed\", 185);" % (k, k),
                  "            }", "        }"]
        if hp != 100 or hpr > 0:
            L += ["        if (isdefined(level.%se.%sm))" % (k, k), "        {", "            continue;", "        }",
                  "        level.%se.%sm = 1;" % (k, k),
                  "        if (isdefined(level.%se.maxhealth))" % k, "        {",
                  "            level.%se.maxhealth = int(level.%se.maxhealth * level.%shp / 100);" % (k, k, k),
                  "            if (level.%se.maxhealth < 1)" % k, "            {",
                  "                level.%se.maxhealth = 1;" % k, "            }",
                  "            level.%se.health = level.%se.maxhealth;" % (k, k), "        }"]
        L.append("    }")
    L.append("}")
    if dpct != 100:
        L += ["", "// level.override_zombie_spawn_delay hook (BO7 zm_round_spawning): the map's own hook or the stock delay x %d%%" % dpct,
              "%s_delay(n, s)" % fn, "{", "    level.%sdv = undefined;" % k,
              "    if (isdefined(level.%sd0))" % k, "    {", "        level.%sdv = [[ level.%sd0 ]](n, s);" % (k, k), "    }",
              "    if (!isdefined(level.%sdv))" % k, "    {",
              "        level.%sdv = zm_round_spawning::function_5f35aa2e209190da(n, s);" % k, "    }",
              "    level.%sdv = level.%sdv * %s / 100;" % (k, k, g(dpct)),
              "    if (level.%sdv < 0.1)" % k, "    {", "        level.%sdv = 0.1;" % k, "    }",
              "    return level.%sdv;" % k, "}"]
    return "\n".join(L) + "\n"


def check(keys=None, data=None):
    data = data or load()
    keys = keys or [k for k, v in data.get("maps", {}).items() if not v.get("same_as")]
    rows = []
    for key in keys:
        sk = map_mood.safe_key(key)
        txt = gsc_for(key, data=data) + "\n%s_testcall()\n{\n    %s_zset(1);\n    %s_zset(int(\"0\"));\n}\n" % (
            "gp_" + sk, "gp_" + sk, "gp_" + sk)
        r = map_mood.compile_check(txt, "zs_" + sk, gsc_usings(key))
        r.update({"key": key, "src_bytes": len(gsc_for(key, data=data).encode())})
        rows.append(r)
    return rows


def main(argv):
    if not argv or argv[0] in ("-h", "--help", "help"):
        print(__doc__)
        return 0
    data = load()
    cmd = argv[0]
    opt = {a.split("=")[0]: a for a in argv}
    if cmd == "list":
        for k, v in data.get("maps", {}).items():
            s = settings_for(k, data)
            print("%-16s %-28s cap %-3s delay %3d%%  hp %3d%%+%d/rd  floor %s  specials %s%%" % (
                k, (v.get("title") or "= " + v.get("same_as", "")), s.get("max_alive") or "-", _int(s.get("spawn_delay_pct"), 100),
                _int(s.get("health_pct"), 100), _int(s.get("health_per_round_pct")),
                ",".join("%s@%s" % (r["speed"], r["from"]) for r in s.get("speed_floor") or []) or "-",
                (s.get("specials") or {}).get("pct", 100)))
        return 0
    if cmd == "show" and len(argv) >= 2:
        print(json.dumps(settings_for(argv[1], data), indent=2))
        print("usings:", gsc_usings(argv[1]))
        print(gsc_for(argv[1], data=data))
        return 0
    if cmd == "preview" and len(argv) >= 2:
        rounds = players = None
        for i, a in enumerate(argv):
            if a == "--rounds" and i + 1 < len(argv):
                rounds = _int(argv[i + 1], 30)
            if a == "--players" and i + 1 < len(argv):
                players = _int(argv[i + 1], 1)
        print(preview_text(argv[1], rounds or 30, players or 1, data))
        return 0
    if cmd == "check":
        bad = 0
        for lv, w, t in validate(data):
            if lv != "info":
                print("%-5s %s: %s" % (lv.upper(), w, t))
            bad += lv == "error"
        keys = [a for a in argv[1:] if not a.startswith("-")] or None
        for r in check(keys, data):
            print("%-16s compile %s  gscc %5d B  GetZero %s  source %d B%s" % (
                r["key"], {True: "OK", False: "FAIL", None: "SKIP"}[r["ok"]], r["bytes"], r["getzero"], r["src_bytes"],
                "" if r["ok"] else "\n   " + r["log"].strip().replace("\n", "\n   ")))
            bad += r["ok"] is False
        return 1 if bad else 0
    _ = opt
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
