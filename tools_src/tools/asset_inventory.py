"""Read-only inventory for validated Blackwing asset packages."""
from collections import defaultdict

def summarize(manifest):
    paths = {}
    owners = defaultdict(set)
    dependents = defaultdict(set)
    for asset in manifest['assets']:
        for f in asset['files']:
            paths[f['path']] = f
            owners[f['path']].add(asset['id'])
        for dep in asset.get('dependencies', []):
            dependents[dep].add(asset['id'])
    groups = defaultdict(list)
    for path, f in sorted(paths.items()):
        groups[(f['sha256'], f['bytes'])].append(path)
    duplicates = [{'sha256': digest, 'bytes_each': size, 'paths': members,
                   'potential_savings_bytes': size * (len(members)-1)}
                  for (digest, size), members in sorted(groups.items()) if len(members)>1]
    return {'distinct_paths': len(paths), 'total_bytes': sum(f['bytes'] for f in paths.values()),
            'potential_savings_bytes': sum(g['potential_savings_bytes'] for g in duplicates),
            'duplicate_content': duplicates,
            'shared_files': {p: sorted(ids) for p,ids in sorted(owners.items()) if len(ids)>1},
            'shared_dependencies': {p: sorted(ids) for p,ids in sorted(dependents.items()) if len(ids)>1},
            'largest_files': [{'path': p, 'bytes': f['bytes']} for p,f in sorted(paths.items(), key=lambda x:(-x[1]['bytes'],x[0]))[:20]],
            'note': 'Savings are theoretical; no files or references are changed.'}
