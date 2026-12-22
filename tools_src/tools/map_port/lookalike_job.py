"""lookalike_job.py <project.json> <answer.json> <tools> - child of map_port.lookalike; runs INSIDE the acts lock, because the Map
Maker's build starts the script compiler. Works on a copy of the project and builds into the staging folder; installs nothing."""
import json
import os
import subprocess
import sys

project, out, tools = sys.argv[1:4]
sys.path.insert(0, tools)
import map_import as MI  # noqa: E402
import map_maker_core as M  # noqa: E402
import map_ready  # noqa: E402

r = map_ready.run(project, ask=lambda title, text: True, log=lambda s: print(s, flush=True), test_dry_run=False)
d = {'ok': bool(r['ok']), 'steps': [list(s) for s in r['steps']], 'copy': r['copy'], 'lines': []}
if r['ok']:
    P = M.load_project(r['copy'])
    mod = MI.mod_dir(P)
    d.update(key=P['map'], host=P['bo7map'], mod=mod, gsc=os.path.join(mod, 'scripts', 'zm_blackwing_import_%s.gsc' % P['map']),
             lines=[list(q) for q in M.run_checks(P)['lines']], project={'zombie_spawns': P.get('zombie_spawns') or []})
    # the import mod holds only the invisible walls; what a player sees is a second mod that map_ready.py never made
    import lookalike as L
    q = subprocess.run([sys.executable, '-B', os.path.join(tools, 'lookalike.py'), 'build', r['copy'], '--no-compile'], capture_output=True, text=True,
                       errors='replace', creationflags=0x08000000 if os.name == 'nt' else 0)
    print(q.stdout[-3000:], q.stderr[-3000:], flush=True)
    look = os.path.join(L.STAGING, L.mod_name(P))
    d['look'] = {'key': L.key_of(P), 'mod': look, 'gsc': os.path.join(look, 'scripts', 'zm_blackwing_lookalike_%s.gsc' % L.key_of(P))}
    plan = L.plan_json_path(P)
    if q.returncode or not os.path.isfile(d['look']['gsc']) or not os.path.isfile(plan):
        d['ok'] = False
        d['steps'].append(['Visible look', 'error', 'the visible part could not be built: ' + ((q.stderr or q.stdout).strip().split('\n') or ['no answer'])[-1]])
    else:
        with open(plan, encoding='utf-8') as f:
            n = json.load(f)
        marks = n.get('landmarks_covered') or []
        d['look'].update(pieces=n['pieces'], landmarks=len(marks), landmarks_made=sum(1 for c in marks if c.get('bo7')))
        d['steps'].append(['Visible look', 'ok', '%d pieces' % n['pieces']])
    try:                                      # how many things BO7 has to hold at the busiest spots; after the look build, which makes the wall radius smaller
        import budget_heatmap as H
        q = H.compute(r['copy'], lookalike='auto')
        d['spots'] = {'peak': q['peak'], 'limit': q['limits']['work_cap'], 'over': q['counts']['red'], 'all': sum(q['counts'].values()),
                      'rooms': sorted({c['room'] for c in q['cells'].values() if c['level'] == 'red'})}
    except Exception as e:  # noqa: BLE001
        d['spots'] = {'error': '%s: %s' % (type(e).__name__, e)}
    if not os.path.isfile(d['gsc']):
        d['ok'] = False
        d['steps'].append(['Build to staging', 'error', 'the script is not where it should be: ' + d['gsc']])
with open(out + '.tmp', 'w', encoding='utf-8') as f:
    json.dump(d, f, indent=1)
os.replace(out + '.tmp', out)
sys.exit(0 if d['ok'] else 1)
