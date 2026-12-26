r"""bw_one_click.py - one tool that takes a BO3 Zombies map into BO7 (Kronos). The window is bw_one_click.pyw.

  py -3.12 tools\bw_one_click.py list                  every map and how far it is
  py -3.12 tools\bw_one_click.py run <map>             everything up to the checked package; at a keyboard it then asks to install
  py -3.12 tools\bw_one_click.py run <map> --stage     the same, but stops at the package
  py -3.12 tools\bw_one_click.py run mp_combine         a multiplayer map: it becomes the Zombies map zm_combine first
  py -3.12 tools\bw_one_click.py install <package>     put a finished package into Kronos (asks first)
  py -3.12 tools\bw_one_click.py choose <map>          switch the mods so that this map is loaded (asks first)
  py -3.12 tools\bw_one_click.py undo <map>            take a map out again (asks first; deletes nothing)
  py -3.12 tools\bw_one_click.py lookalike [name]      the other way: maps rebuilt from BO7's own props (Map Maker)

It works with files only: no memory of BO7 is read or changed, and it never starts the game. Anything that changes the Kronos
folder needs a typed yes from a person at the keyboard; a script or an agent can not answer for you."""
import argparse
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
from map_port import convert, env, install, lookalike, ownhost, pipeline  # noqa: E402


def ask(text):
    if not (sys.stdin and sys.stdin.isatty()):
        raise env.Stop('This changes the Kronos folder, so a person has to say yes at the keyboard. Nothing was changed.')
    try:
        return input('\n%s  Type yes: ' % text).strip().lower() == 'yes'
    except EOFError:                          # Windows calls an empty input a keyboard too
        raise env.Stop('Nobody answered. Nothing was changed.') from None


def pick(text, options):
    """which of these; None = none, nothing is changed"""
    if not (sys.stdin and sys.stdin.isatty()):
        return None
    print('\n' + text)
    for i, (_key, title) in enumerate(options, 1):
        print('  %d  %s' % (i, title))
    try:
        n = input('Number (or Enter to stop): ').strip()
    except EOFError:
        return None
    return options[int(n) - 1][0] if n.isdigit() and 1 <= int(n) <= len(options) else None


def packs_of(E, name):
    """zone packs of a map that is in Kronos"""
    r = install.last(E, name)
    if r:
        h = env.jread(os.path.join(r['package'], 'KRONOS_HANDOFF.json'), {}) or {}
        on = [k for k, v in (h.get('switches') or {}).items() if v and k.startswith('bw_own_')]
        if on:
            return on
    return pipeline.packs_in_kronos(E, name)


def main(argv=None):
    for s in (sys.stdout, sys.stderr):
        if hasattr(s, 'reconfigure'):
            s.reconfigure(encoding='utf-8', errors='replace')
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--game', help='another BO7 folder (tests)')
    ap.add_argument('--work', help='another work folder')
    ap.add_argument('--receipts', help=argparse.SUPPRESS)
    sub = ap.add_subparsers(dest='do', required=True)
    sub.add_parser('list')
    r = sub.add_parser('run')
    r.add_argument('map')
    r.add_argument('--stage', action='store_true', help='stop at the package')
    r.add_argument('--on-bo7-map', action='store_true', help='on a BO7 map as before, not on a level of its own')
    r.add_argument('--rebuild', action='store_true', help='convert again, also when it was done')
    r.add_argument('--extinction', choices=convert.MODES, default='preserve', help='Ghosts Extinction maps: keep hives, drill and Cryptid places (preserve), or a normal Zombies setup (zombies)')
    for n in ('choose', 'undo'):
        sub.add_parser(n).add_argument('map')
    sub.add_parser('install').add_argument('package')
    k = sub.add_parser('lookalike')
    k.add_argument('name', nargs='?')
    k.add_argument('--stage', action='store_true', help='stop at the package')
    k.add_argument('--no-tour', dest='tour', action='store_false', help='without the self-test: by default the map tests its walls, doors and rooms by itself in the next match')
    a = ap.parse_args(argv)
    E = env.Env(game=a.game, work=a.work, receipts=a.receipts)
    try:
        if a.do == 'list':
            for m in pipeline.catalog(E):
                print('%-26s %-20s %-34s %s' % (m['map'], m['title'], m['state'], '%d packs in Kronos' % len(m['packs']) if m['packs'] else ''))
        elif a.do == 'run':
            here = not a.stage and sys.stdin and sys.stdin.isatty()
            R = pipeline.Run(E, a.map)
            R.own_level, R.pick = not a.on_bo7_map, pick
            d = pipeline.run(E, a.map, confirm=ask if here else None, runner=R, rebuild=a.rebuild, mode=a.extinction)
            print('\n%s: %s' % (d['title'], d['state']))
            print('Package: %s' % d['facts']['package'])
            print('Not played yet: only a match in BO7 shows that the map works.')
        elif a.do == 'install':
            install.install(E, a.package, ask)
        elif a.do == 'choose':
            if ownhost.of_map(E, a.map):
                ownhost.swap_in(E, a.map, ask, pick)
            else:
                install.choose(E, a.map, packs_of(E, a.map), ask)
        elif a.do == 'undo':
            install.undo(E, a.map, ask)
        elif a.do == 'lookalike':
            return lookalike.cli(E, a.name, ask if not a.stage and sys.stdin and sys.stdin.isatty() else None, a.tour)
    except env.Stop as e:
        print('\nSTOP: %s' % e)
        return 2
    return 0


if __name__ == '__main__':
    sys.exit(main())
