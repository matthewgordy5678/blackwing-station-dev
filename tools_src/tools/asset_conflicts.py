"""Read-only comparison of two verified portable asset packages."""
import json
from pathlib import Path
from collections import defaultdict
from loader_contract import validate_asset_package

def compare(left, right):
    def load(folder):
        folder = Path(folder)
        doc = json.loads((folder/'asset-package.json').read_text(encoding='utf-8'))
        validate_asset_package(folder, doc)
        return doc['assets']
    a,b = load(left),load(right)
    def signature(row):
        return (row['kind'], sorted((f['path'],f['sha256'],f['bytes']) for f in row['files']), sorted(set(row.get('dependencies',[]))), row.get('fidelity','unverified_export'))
    x,y = ({r['id']:r for r in rows} for rows in (a,b))
    common = sorted(x.keys() & y.keys())
    changed = [k for k in common if signature(x[k]) != signature(y[k])]
    def paths(rows):
        result = defaultdict(set)
        for r in rows:
            for f in r['files']:
                result[f['path'].casefold()].add((f['path'],f['sha256'],f['bytes']))
        return result
    p,q = paths(a),paths(b)
    collisions=[]
    for key in sorted(p.keys() | q.keys()):
        entries = p.get(key,set()) | q.get(key,set())
        if len(entries)>1:
            collisions.append({'normalized_path':key,'entries':[{'path':n,'sha256':h,'bytes':s} for n,h,s in sorted(entries)],'content_differs':len({(h,s) for _,h,s in entries})>1})
    return {'left_only':sorted(x.keys()-y.keys()),'right_only':sorted(y.keys()-x.keys()),'identical_declared_assets':[k for k in common if k not in changed],'conflicting_asset_ids':changed,'path_collisions':collisions,'portable_conflict_detected':bool(changed or collisions),'runtime_ready':False,'note':'Offline comparison only; engine namespace and script conflicts are not verified. No files changed.'}
