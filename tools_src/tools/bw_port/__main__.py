"""py -m bw_port weapon | operator | map | navmesh | compare | isolate | schema"""
import argparse
import json
import os
import sys

from . import PortError, __doc__ as ABOUT


def main(argv=None):
    ap = argparse.ArgumentParser(prog="bw_port", description=ABOUT, formatter_class=argparse.RawDescriptionHelpFormatter)
    sp = ap.add_subparsers(dest="cmd", required=True)
    for k in ("weapon", "operator", "map"):
        p = sp.add_parser(k)
        p.add_argument("source")
        p.add_argument("--out", required=k != "map", help="maps: the folder of all maps; without it the place of host_map_registry.json")
        p.add_argument("--name")
        p.add_argument("--adapter", choices=("auto", "cod", "generic") + (("ttcc", "halo") if k == "map" else ()), default="auto")
        p.add_argument("--game", default="auto")
        p.add_argument("--colour", choices=("BC7",), help="better and bigger colour pictures (default: BC1, BC3 where see-through)")
        if k == "map":
            p.add_argument("--entities", help="places as JSON, or an entity list of the game")
            p.add_argument("--extinction", choices=("preserve", "zombies"), default="preserve")
            p.add_argument("--zones", type=int, default=0)
            p.add_argument("--registry", help="host_map_registry.json (default: BW_HOST_REGISTRY, then data/ of the project)")
            p.add_argument("--auto-resolve", action="store_true", help="a map whose name is taken gets a number behind it, instead of a stop")
            p.add_argument("--units", choices=("auto", "m", "cm", "mm", "in", "ft", "wu", "jms"), default="auto")
            p.add_argument("--areas", help="ttcc: ttc, ttc+streets, ttc+tt_2100, world; halo: the name of the level when the folder holds several")
            p.add_argument("--up", choices=("auto", "y", "z"), default="auto")
        else:
            p.add_argument("--preset")
            p.add_argument("--set", action="append", dest="more", metavar="FIELD=VALUE", help="one field of the preset by hand, for example archetype=smg or faction=DARK")
            p.add_argument("--anims", help="folder with the clips")
            p.add_argument("--sounds", help="folder with the sounds")
            p.add_argument("--stats", help="numbers: JSON, a weapon file or a BO3 GDT")
        if k == "operator":
            p.add_argument("--id", type=int)
    p = sp.add_parser("compare")
    p.add_argument("a")
    p.add_argument("b")
    p = sp.add_parser("navmesh", help="the walkable net of a map that is ported already")
    p.add_argument("folder")
    p.add_argument("--cell", type=float, choices=(2, 4, 8, 16))
    p.add_argument("--dry-run", action="store_true", help="only answers, no file is written")
    for q, k in (("--radius", "radius"), ("--height", "height"), ("--climb", "climb"), ("--slope", "slope"), ("--jump", "jump"), ("--drop", "drop"), ("--crouch", "crouch")):
        p.add_argument(q, type=float, metavar="DEGREES" if k == "slope" else "INCHES")
    p = sp.add_parser("isolate", help="finished maps: each one stands alone, and no two share anything")
    p.add_argument("folder", nargs="+")
    p.add_argument("--report", help="write the result as JSON")
    p.add_argument("--registry", help="host_map_registry.json the maps have to agree with")
    p.add_argument("--level", action="append", default=[], help="folder with an empty_host_manifest.json: the real level file of one of the maps; what is still in it is shown as OPEN")
    p = sp.add_parser("schema")
    p.add_argument("--out", required=True)
    o = vars(ap.parse_args(argv))
    cmd = o.pop("cmd")
    from . import schema as S
    try:
        if cmd == "schema":
            os.makedirs(o["out"], exist_ok=True)
            for k in S.SPEC:
                S.write(os.path.join(o["out"], "%s_manifest.schema.json" % k), S.json_schema(k))
            return 0
        if cmd == "compare":
            a, b = S.read(o["a"]), S.read(o["b"])
            bad = S.problems(a) + S.problems(b) + S.compare(a, b)
            print("\n".join(bad) or "the same schema: %s %s" % (a["schema"], a["version"]))
            return bool(bad)
        if cmd == "navmesh":
            from . import navmesh as N
            r, _man = N.into(o["folder"], {k: o[k] for k in N.AGENT}, o["cell"], o["dry_run"])
            print("\n".join(N.text(r)))
            return r["result"] != "PASS"
        if cmd == "isolate":
            from . import isolation
            r = isolation.compare(o["folder"], o["registry"], o["level"])
            if o["report"]:
                S.write(o["report"], r)
            for k, m in r["maps"].items():
                print("%s: %s" % (k, m["result"]))
            for q in [q for m in r["maps"].values() for q in m["checks"]] + r["pairs"]:
                if q["result"] != "note" and (q["result"] == "FAIL" or "maps" in q):
                    print("  %s  %s%s: %s" % (q["result"], " + ".join(q.get("maps", ())) + "  " if "maps" in q else "", q["check"], q["found"]))
            for k, rows in r["level_files"].items():
                for q in rows:
                    print("  %s  %s  %s: %s" % (q["result"], k, q["check"], q["found"]))
            print("ALL TOGETHER: %s (offline files only). Own level in BO7: %s" % (r["result"], r["own_level_in_bo7"]))
            return r["result"] != "PASS"
        if cmd == "map":
            from .maps import port as go
        else:
            from . import port
            go = getattr(port, cmd)
        r = go(o.pop("source"), o.pop("out"), **o)
        print(json.dumps({k: r[k] for k in ("result", "manifest", "problems", "slot", "last_built") if k in r}, indent=1))
        return r["result"] != "PASS"
    except ModuleNotFoundError as e:
        print("STOPPED: %s.py is not in the tools folder. custom_ff_core.py belongs to its own maker and is not on GitHub; for numpy and PIL: pip install numpy pillow" % e.name, file=sys.stderr)
        return 2
    except (PortError, OSError) as e:
        print("STOPPED: %s" % e, file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
