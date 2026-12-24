"""py -m bw_port weapon | operator | map | navmesh | compare | schema"""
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
        p.add_argument("--out", required=True)
        p.add_argument("--name")
        p.add_argument("--adapter", choices=("auto", "cod", "generic"), default="auto")
        p.add_argument("--game", default="auto")
        p.add_argument("--colour", choices=("BC7",), help="better and bigger colour pictures (default: BC1, BC3 where see-through)")
        if k == "map":
            p.add_argument("--entities", help="places as JSON, or an entity list of the game")
            p.add_argument("--extinction", choices=("preserve", "zombies"), default="preserve")
            p.add_argument("--zones", type=int, default=0)
            p.add_argument("--units", choices=("auto", "m", "cm", "mm", "in"), default="auto")
            p.add_argument("--up", choices=("auto", "y", "z"), default="auto")
        else:
            p.add_argument("--preset")
            p.add_argument("--set", action="append", dest="more", metavar="FIELD=VALUE", help="one field of the preset by hand, for example archetype=smg or faction=DARK")
            p.add_argument("--anims", help="folder with the clips")
            p.add_argument("--sounds", help="folder with the sounds")
            p.add_argument("--stats", help="numbers: JSON, a weapon file or a BO3 GDT")
        if k == "operator":
            p.add_argument("--id", type=int)
    p = sp.add_parser("navmesh", help="the walkable net of a map that is ported already")
    p.add_argument("folder")
    p.add_argument("--cell", type=float, choices=(2, 4, 8, 16))
    p.add_argument("--dry-run", action="store_true", help="only answers, no file is written")
    for q, k in (("--radius", "radius"), ("--height", "height"), ("--climb", "climb"), ("--slope", "slope"), ("--jump", "jump"), ("--drop", "drop"), ("--crouch", "crouch")):
        p.add_argument(q, type=float, metavar="DEGREES" if k == "slope" else "INCHES")
    p = sp.add_parser("compare")
    p.add_argument("a")
    p.add_argument("b")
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
        if cmd == "map":
            from .maps import port as go
        else:
            from . import port
            go = getattr(port, cmd)
        r = go(o.pop("source"), o.pop("out"), **o)
        print(json.dumps({k: r[k] for k in ("result", "manifest", "problems")}, indent=1))
        return r["result"] != "PASS"
    except ModuleNotFoundError as e:
        print("STOPPED: %s.py is not in the tools folder. custom_ff_core.py belongs to its own maker and is not on GitHub; for numpy and PIL: pip install numpy pillow" % e.name, file=sys.stderr)
        return 2
    except (PortError, OSError) as e:
        print("STOPPED: %s" % e, file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
