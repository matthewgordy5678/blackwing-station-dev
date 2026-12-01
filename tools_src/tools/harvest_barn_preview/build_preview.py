"""Build a standalone textured Harvest Barn preview from Blackwing local files."""
import argparse
import base64
from collections import defaultdict
import io
import json
from pathlib import Path
import struct
import sys

from PIL import Image


def obj(path):
    pos, uv, groups = [], [], defaultdict(list)
    material = None
    for line in path.read_text(encoding='utf-8').splitlines():
        row = line.split()
        if not row:
            continue
        tag, *fields = row
        if tag == 'v':
            pos.append(tuple(map(float, fields[:3])))
        elif tag == 'vt':
            uv.append(tuple(map(float, fields[:2])))
        elif tag == 'usemtl':
            material = ' '.join(fields)
        elif tag == 'f':
            if not material or len(fields) != 3:
                raise ValueError('Expected a triangulated, material-bound room OBJ')
            for field in fields:
                vi, ti, *_ = field.split('/')
                groups[material].append((pos[int(vi)-1], uv[int(ti)-1]))
    return groups


def encoded(values):
    return base64.b64encode(struct.pack(f'<{len(values)}f', *values)).decode('ascii')


def texture(path):
    if path.suffix.lower() == '.png':
        data = path.read_bytes()
    else:
        with Image.open(path) as im, io.BytesIO() as buf:
            im.convert('RGBA').save(buf, format='PNG')
            data = buf.getvalue()
    return 'data:image/png;base64,' + base64.b64encode(data).decode('ascii')


def build(workbench, project, manifest):
    sys.path.insert(0, str(workbench / 'tools'))
    import map_maker_core as core
    project = core.load_project(str(project))
    bundle = json.loads(manifest.read_text(encoding='utf-8'))
    if any(bundle[a] != project[b] for a,b in [('project','map'),('host','bo7map'),('anchor_bo3','anchor_bo3'),('anchor_bo7','anchor_bo7'),('yaw','yaw')]):
        raise ValueError('Project and bundle alignment do not match')
    room, = [r for r in bundle['rooms'] if r['room']=='barn']
    groups = obj(manifest.parent / room['mesh']['file'])
    mats = {m['name']:m['colour_map'] for m in room['materials']}
    assert set(groups) == set(mats), 'Material groups and manifest differ'
    coords = [p for g in groups.values() for p,_ in g]
    low = [min(p[i] for p in coords) for i in range(3)]
    high = [max(p[i] for p in coords) for i in range(3)]
    mid = [(x+y)/2 for x,y in zip(low,high)]
    bg = core.host_background(bundle['host'])
    if not bg or not bg['windows']:
        raise ValueError('No host probe windows available')
    tx, ty, tz = room['transform']['bo7_translate']
    bounds = room['room_bounds_project']
    if bundle['yaw'] != 0:
        raise ValueError('This prototype supports the unrotated Harvest fixture only')
    x0,y0,x1,y1 = (bounds['x0']+tx,bounds['y0']+ty,bounds['x1']+tx,bounds['y1']+ty)
    floor = bounds['floor_z']+tz
    step = bg['step']
    tol = core.fit_tol(project)
    cells = {'fit':[], 'offset':[]}
    for x,y,z in bg['cells']:
        if x0 <= x <= x1 and y0 <= y <= y1:
            cells['fit' if abs(z-floor)<=tol else 'offset'].append([x-mid[0],y-mid[1],z-mid[2]])
    cx,cy = bg['corner']
    import math
    gaps = {'none':[], 'unknown':[]}
    for i in range(math.ceil((x0-cx)/step),math.floor((x1-cx)/step)+1):
        for j in range(math.ceil((y0-cy)/step),math.floor((y1-cy)/step)+1):
            x,y = cx+i*step,cy+j*step
            state = core.nav_state(bg,x,y)
            if state in gaps:
                gaps[state].append([x-mid[0], y-mid[1], floor-mid[2]])
    sources = {}
    mesh=[]
    for name, vertices in groups.items():
        ref = mats[name]
        if ref not in sources:
            sources[ref] = texture(manifest.parent / 'textures' / ref)
        vertices_flat = [v for p,uv in vertices for v in (*(p[i]-mid[i] for i in range(3)),*uv)]
        mesh.append({'name':name,'ref':ref,'count':len(vertices),'data':encoded(vertices_flat)})
    assert sum(m['count'] for m in mesh) == room['triangles']*3
    assert sets_of_cells(cells, gaps) and cells['fit']
    return {'host':bundle['host'],'hostTitle':project.get('bo7_title'), 'mesh':mesh,'textures':sources,
            'triangles':room['triangles'],'mid':mid,'floor':floor,'size':max(b-a for a,b in zip(low,high)),
            'step':step,'tolerance':tol,'nav':cells|gaps}


def sets_of_cells(*groups):
    points = [(x,y) for group in groups for cells in group.values() for x,y,_ in cells]
    return len(set(points)) == len(points)


if __name__ == '__main__':
    p=argparse.ArgumentParser(description=__doc__)
    for arg in ('workbench','project','manifest','output'):
        p.add_argument(arg,type=Path)
    a=p.parse_args()
    data=build(a.workbench,a.project,a.manifest)
    template=Path(__file__).with_name('template.html').read_text(encoding='utf-8')
    assert template.count('__SCENE__')==1
    with a.output.open('x',encoding='utf-8') as f:
        f.write(template.replace('__SCENE__',json.dumps(data,separators=(',',':')).replace('<','\\u003c')))
    print({k:data[k] for k in ('host','triangles','step','tolerance')},len(data['mesh']),'materials',len(data['textures']),'textures',{k:len(v) for k,v in data['nav'].items()})
