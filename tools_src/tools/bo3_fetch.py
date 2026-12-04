r"""bo3_fetch.py (12-04): a name -> the original files out of the owner's own BO3 install (GrayWolf export), ready for the bo3_*_to_ff tools.

  py -3.12 tools\bo3_fetch.py find   character der_zombie          names that fit
  py -3.12 tools\bo3_fetch.py get    character c_zom_der_zombie_body1+c_zom_der_zombie_head1
  py -3.12 tools\bo3_fetch.py get    map zm_zod

Only reads the game. Exports are kept and used again."""
import json, os, re, sys
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import bw_paths
WANT = {'character': re.compile(r'^c_.*(_fb|_body\w*|_head\w*)$'), 'weapon': re.compile(r'^wpn_.*_(world|view)$'), 'model': re.compile('.')}


class NotFound(ValueError):
    pass


class Source:
    def __init__(self, game=None, gw=None):
        import prop_match as P
        self.game = game or bw_paths.bo3_root()
        if not self.game or not os.path.isdir(self.game):
            raise NotFound('Black Ops III is not set in Paths (bo3_root)')
        self.out, self.gw = P.GW_OUT, gw or P.GrayWolf()

    def call(self, tool, **a):
        r = self.gw.rpc('tools/call', {'name': tool, 'arguments': dict(a, install=self.game, game='bo3')})
        if 'result' not in r:
            raise RuntimeError('%s: %s' % (tool, r.get('error')))
        t = '\n'.join(c.get('text', '') for c in r['result'].get('content', []))
        try:
            return json.loads(t)
        except ValueError:
            raise RuntimeError('%s: %s' % (tool, t[:300]))

    def rows(self, tool, **a):
        """every row: GrayWolf gives at most 500 at a time"""
        out, at = [], 0
        while at is not None:
            r = self.call(tool, limit=500, offset=at, **a)
            out += r['items']
            n = r.get('next_offset')
            at = n if n and n > at else None
        return out

    def close(self):
        self.gw.close()

    def zones(self, names=None, contains=None):
        """{model name: its zone}; the game's own zones before workshop and parked ones (GrayWolf lists the smallest first)"""
        q = {'names': list(names)} if names else {'contains': [contains]}
        out = {}
        for i in self.rows('graywolf_find_assets', kinds=['model'], **q):
            own = i['zone'].lower().startswith('zone' + chr(92))
            if i['name'] not in out or own and not out[i['name']][1]:
                out[i['name']] = (i['zone'], own)
        return {n: z for n, (z, _o) in out.items()}

    def find(self, kind, text, most=40):
        t = re.sub(r'[^a-z0-9]+', '_', text.lower()).strip('_')
        if kind == 'map':
            return sorted({os.path.splitext(os.path.basename(i['zone'].replace(chr(92), '/')))[0] for i in self.call('graywolf_list_zones', contains=t, limit=200)['items']
                           if not re.search(r'(^|[\\/])en_|_patch|_mod|_common', i['zone'])})[:most]
        return sorted(n for n in self.zones(contains=t) if WANT[kind].search(n) and '_g_' not in n)[:most]

    def model(self, name):
        d = os.path.join(self.out, 'bo3_models', 'bo3', 'models', name)
        if not (os.path.isdir(d) and any(f.endswith('.cast') for f in os.listdir(d))):
            z = self.zones([name]).get(name)
            if not z:
                raise NotFound('BO3 has no model "%s". Near names: %s' % (name, ', '.join(self.find('model', name.split('_')[-1] if '_' in name else name, 12)) or 'none'))
            self.call('graywolf_export', zones=[z], assets=['model:' + name], out_name='bo3_models', image_format='png', model_format=['cast'])
        if not os.path.isdir(d):
            raise RuntimeError('GrayWolf wrote nothing for ' + name)
        return d

    def move(self, name):
        """a first-person move (vm_*_idle ...) -> its .cast"""
        p = os.path.join(self.out, 'bo3_view_anims', 'bo3', 'anims', name + '.cast')
        if not os.path.isfile(p):
            z = [i['zone'] for i in self.rows('graywolf_find_assets', kinds=['anim'], names=[name])]
            if not z:
                raise NotFound('BO3 has no move "%s"' % name)
            z = ([x for x in z if x.lower().startswith('zone' + chr(92))] or z)[0]
            self.call('graywolf_export', zones=[z], assets=['anim:' + name], out_name='bo3_view_anims', anim_format=['cast'])
        if not os.path.isfile(p):
            raise RuntimeError('GrayWolf wrote nothing for ' + name)
        return p

    def map(self, name):
        p = os.path.join(self.out, 'bo3_map_' + name, 'bo3', 'maps', name + '.glb')
        if not os.path.isfile(p):
            z = [i['zone'] for i in self.call('graywolf_list_zones', contains=name, limit=200)['items'] if os.path.basename(i['zone'].replace(chr(92), '/')).lower() == name + '.ff']
            if not z:
                raise NotFound('BO3 has no map "%s"' % name)
            z.sort(key=lambda x: (x.lower().startswith('zone' + chr(92)), x))        # own maps: the newest parked build
            self.call('graywolf_export', zones=[z[-1]], kinds=['map'], out_name='bo3_map_' + name, image_format='png', model_format=['cast'])
        if not os.path.isfile(p):
            raise RuntimeError('GrayWolf wrote no map ' + name)
        return p

    def get(self, kind, name):
        """map: the .glb. model / weapon: [folder]. character: [body folder, head folder]; a body without its head gets the head with the same number"""
        name = name.strip().lower()
        if kind == 'map':
            return self.map(name)
        parts = [x for x in re.split(r'[+,\s]+', name) if x]
        if kind == 'character' and len(parts) == 1 and re.search(r'_body\d*$', name):
            h = re.sub(r'_body(\d*)$', r'_head\1', name)
            if h in self.zones([h]):
                parts.append(h)
        return [self.model(x) for x in parts]


def main(a):
    if len(a) != 3 or a[0] not in ('find', 'get') or a[1] not in ('map', *WANT):
        print(__doc__)
        return 2
    s = Source()
    try:
        r = getattr(s, a[0])(a[1], a[2])
    except NotFound as e:
        print(e)
        return 1
    finally:
        s.close()
    print('\n'.join(r) if isinstance(r, list) else r)
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
