"""Export a fresh, validated offline Map Maker handoff; never install or launch a game."""
import argparse
import hashlib
import json
from pathlib import Path, PurePosixPath
import re
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile, ZIP_DEFLATED, ZIP_STORED

HERE = Path(__file__).resolve().parent


def blob(value):
    return (json.dumps(value, indent=2) + '\n').encode('utf-8')


def fingerprint(stream):
    digest = hashlib.sha256()
    size = 0
    for block in iter(lambda: stream.read(1024 * 1024), b''):
        size += len(block)
        digest.update(block)
    return {'size': size, 'sha256': digest.hexdigest()}


def checked_environment(source, work):
    """Import only the known Harvest trial entries, verified against its manifest."""
    wanted = ('WORLD_SOURCE.json', 'TRIAL_INPUTS.json', 'COLLISION_PLAN.json',
              'environment/skybox_default_day_ll.exr', 'environment/HARVEST_SKYBOX_TRACE.md')
    files = {}
    with ZipFile(source) as z:
        if len(set(z.namelist())) != len(z.namelist()):
            raise ValueError('Duplicate entries in Harvest environment ZIP')
        manifest = json.loads(z.read('MANIFEST.json'))
        if manifest.get('status') != 'offline_handoff_only':
            raise ValueError('Not a Harvest offline environment handoff')
        for name in wanted:
            entry = z.getinfo(name)
            declared = manifest['files'][name]
            cap = 256 * 1024 * 1024 if name.endswith('.exr') else 8 * 1024 * 1024
            if entry.file_size != declared['bytes'] or entry.file_size > cap:
                raise ValueError(f'Invalid size for {name}')
            dest = work / PurePosixPath(name).name
            with z.open(entry) as src, dest.open('xb') as dst:
                shutil.copyfileobj(src, dst)
            with dest.open('rb') as f:
                if fingerprint(f) != {'size': declared['bytes'], 'sha256': declared['sha256']}:
                    raise ValueError(f'Hash mismatch for {name}')
            files['source_environment/' + dest.name] = dest
    world = json.loads(files['source_environment/WORLD_SOURCE.json'].read_bytes())
    if not world.get('source', '').replace('\\', '/').lower().endswith('/zm_harvest_feast.map'):
        raise ValueError('Environment source is not Harvest Feast')
    return files


def checked_barrel_trial(source, work, field_map=None, stock_bindings=None, native_trace=None):
    """Validate the named Harvest barrel input, write known stream fields, and preserve the private source ZIP."""
    source = Path(source).resolve(strict=True)
    glb_path = work/'bw_barrel.source.glb'
    source_copy = work/'harvest_barrel_handoff.zip'
    stream_dir = work/'bw_barrel_streams'
    with ZipFile(source) as archive:
        names = archive.namelist()
        if len(set(names)) != len(names):
            raise ValueError('Duplicate entries in Harvest barrel ZIP')
        for name in names:
            pure = PurePosixPath(name)
            if pure.is_absolute() or '..' in pure.parts or '\\' in name:
                raise ValueError(f'Unsafe path in Harvest barrel ZIP: {name}')
        manifest = json.loads(archive.read('manifest.json'))
        if (manifest.get('model') != 'zm_outbreak_autumn_barrel'
                or manifest.get('source_map') != 'Harvest Feast'
                or manifest.get('mesh', {}).get('triangles') != 512
                or len(manifest.get('source_materials', [])) != 2
                or manifest.get('checks', {}).get('embedded_base_color_images') != 2):
            raise ValueError('Unexpected Harvest barrel source manifest')
        glb_name = manifest['mesh']['file']
        if names.count(glb_name) != 1:
            raise ValueError('Harvest barrel GLB does not match its manifest')
        entry = archive.getinfo(glb_name)
        if entry.file_size <= 0 or entry.file_size > 64 * 1024 * 1024:
            raise ValueError('Invalid size for Harvest barrel GLB')
        with archive.open(glb_name) as src, glb_path.open('xb') as dst:
            shutil.copyfileobj(src, dst)
        shutil.copy2(source, source_copy)

        # Preserve the exact original texture files in the ZIP and compare them to
        # the textures decoded out of the GLB by the stream experiment.
        source_textures = {}
        for row in manifest['source_materials']:
            texture_path = row['base_color']
            if texture_path not in names:
                raise ValueError(f"Missing barrel source texture: {texture_path}")
            payload = archive.read(texture_path)
            if not payload.startswith(b'\x89PNG\r\n\x1a\n'):
                raise ValueError(f"Barrel source texture is not PNG: {texture_path}")
            source_textures[row['slot']] = (Path(texture_path).name, hashlib.sha256(payload).hexdigest())

    run_tool('bo7_mesh_stream_lab.py', glb_path, stream_dir)
    stream_manifest = json.loads((stream_dir/'manifest.json').read_text(encoding='utf-8'))
    if stream_manifest.get('status') != 'offline_experimental_not_a_native_xsub_or_loadable_model':
        raise ValueError('Barrel stream experiment did not report its offline-only status')
    surfaces = stream_manifest.get('surfaces', [])
    if len(surfaces) != 2 or sum(row.get('triangles', 0) for row in surfaces) != 512:
        raise ValueError('Barrel stream output has unexpected surface/triangle counts')
    for surface in surfaces:
        slot = surface.get('material_name')
        texture = surface.get('base_colour') or {}
        if slot not in source_textures or Path(texture.get('source_image', '')).name != source_textures[slot][0]:
            raise ValueError(f'Barrel output material binding does not match source: {slot}')
        decoded_path = stream_dir/texture['path']
        if hashlib.sha256(decoded_path.read_bytes()).hexdigest() != source_textures[slot][1]:
            raise ValueError(f'Barrel base-colour bytes differ from source GLB/ZIP: {slot}')
    if sum(row.get('decoded_triangles', 0) for row in stream_manifest.get('roundtrip', [])) != 512:
        raise ValueError('Barrel stream decoder did not round-trip all triangles')
    files = {'barrel_source/harvest_barrel_handoff.zip': source_copy}
    files.update({'barrel_streams/'+p.relative_to(stream_dir).as_posix():p
                  for p in stream_dir.rglob('*') if p.is_file()})
    field_summary = {'status': 'not_supplied'}
    if field_map:
        field_path = Path(field_map).resolve(strict=True)
        evidence = json.loads(field_path.read_bytes())
        if (evidence.get('target') != 'BO7' or evidence.get('model') != 'bw_barrel'
                or evidence.get('runtime') != 'not_loadable_by_bo7'
                or evidence.get('source_glb_sha256') != stream_manifest.get('source_glb_sha256')
                or evidence.get('barrel_geometry_sha256') != stream_manifest.get('stream_sha256')):
            raise ValueError('Barrel field map does not match this source GLB and generated stream')
        stock = evidence.get('stock_reference_surfaces', [])
        candidate = evidence.get('barrel_candidate_surfaces', [])
        if (len(stock) != 3 or any(row.get('raw_scale_field') != -1.0 for row in stock)
                or len(candidate) != 2 or sum(row.get('triangles', 0) for row in candidate) != 512):
            raise ValueError('Barrel field map comparison rows are incomplete or inconsistent')
        field_copy = work/'BW_BARREL_BO7_FIELD_MAP.json'
        shutil.copy2(field_path, field_copy)
        files['checks/BW_BARREL_BO7_FIELD_MAP.json'] = field_copy
        field_summary = {
            'status': 'matched_saved_offline_stock_receipts_not_native_write_validation',
            'stock_receipt_count': len(stock), 'barrel_surfaces': len(candidate),
            'barrel_geometry_sha256_matches_fresh_stream': True,
            'stock_scale_observation': 'all three saved receipts contain -1.0; candidate quantizer is not a native field value',
            'native_package_or_loader_verified': False,
        }
    bindings_summary = {'status': 'not_supplied'}
    if stock_bindings:
        binding_path = Path(stock_bindings).resolve(strict=True)
        evidence = json.loads(binding_path.read_bytes())
        rows = evidence.get('bindings', [])
        unverified = evidence.get('not_verified', [])
        if (evidence.get('target') != 'BO7' or evidence.get('verification') != 'PASS_EXPORTED_BINDING_CHAIN'
                or len(rows) != 2 or len({row.get('exported_material_name') for row in rows}) != 2
                or len({p for row in rows for p in row.get('verified_pngs', {})}) != 4
                or not any('Native Material' in item for item in unverified)
                or not any('Registration' in item for item in unverified)):
            raise ValueError('Stock two-material evidence is incomplete or overstates native verification')
        binding_copy = work/'BO7_STOCK_TWO_MATERIAL_BINDINGS.json'
        shutil.copy2(binding_path, binding_copy)
        files['checks/BO7_STOCK_TWO_MATERIAL_BINDINGS.json'] = binding_copy
        bindings_summary = {
            'status': 'export_sidecar_chain_verified_native_records_unverified',
            'stock_prop': evidence.get('stock_prop'), 'meshes': len(rows),
            'materials': len({row.get('exported_material_name') for row in rows}),
            'distinct_images': 4,
            'note': 'Cast and sidecar evidence is exporter-derived. It does not establish native material handles or runtime rendering.'
        }
    trace_summary = {'status': 'not_supplied'}
    if native_trace:
        trace_path = Path(native_trace).resolve(strict=True)
        evidence = json.loads(trace_path.read_bytes())
        rows = evidence.get('export_rows_with_native_matches', [])
        scope = evidence.get('scope', '').lower()
        if (evidence.get('target') != 'BO7'
                or evidence.get('result') != 'PARTIAL_NATIVE_CORROBORATION_SURFACE_ORDER_UNVERIFIED'
                or 'local firefly stock .ff' not in scope or 'decoded into scratch' not in scope
                or 'not live memory' not in scope
                or len(rows) != 2
                or any(row.get('native_surfaces_matching_export_counts_by_known_patched_layout') for row in rows)
                or len(evidence.get('adjacent_material_ids_export_order_offsets', [])) != 10
                or len(evidence.get('adjacent_material_ids_reverse_order_offsets', [])) != 3):
            raise ValueError('Firefly native trace does not match the scoped, unresolved two-material evidence')
        trace_copy = work/'BO7_NATIVE_TWO_MATERIAL_TRACE.json'
        shutil.copy2(trace_path, trace_copy)
        files['checks/BO7_NATIVE_TWO_MATERIAL_TRACE.json'] = trace_copy
        trace_summary = {
            'status': 'partial_archive_text_corroboration_native_surface_order_unverified',
            'model_name_string_hits': len(evidence.get('model_name_string_offsets', [])),
            'export_mesh_rows': len(rows),
            'export_order_adjacencies': 10, 'reverse_order_adjacencies': 3,
            'matching_native_surfaces': 0,
            'note': 'Image/material IDs are found in decoded archive bytes; no hit identifies a native model material table.'
        }
    summary = {
        'status': 'offline_stream_fields_roundtripped_not_loadable_by_bo7',
        'source_model': manifest['model'], 'surfaces': len(surfaces), 'triangles': 512,
        'base_color_textures': len(source_textures),
        'source_texture_bytes_verified_against_glb': True,
        'degenerate_triangles_retained': sum(r.get('degenerate_triangles_in_source', 0) for r in surfaces),
        'roundtrip': stream_manifest['roundtrip'],
        'stock_field_map': field_summary,
        'stock_two_material_reference': bindings_summary,
        'native_two_material_trace': trace_summary,
        'unresolved': stream_manifest['unresolved'],
        'note': 'Diagnostic streams only: not an XSUB package, native model/material record set, or supported game loader.'
    }
    return files, summary


def station_snapshot(project):
    if project.get('map') != 'imp_harvest_lf':
        return {}, {'status': 'not_applicable'}, None
    path = Path.home()/'.abacusai-bot'/'session-home'/'harvest-station-trace'/'HARVEST_STATIONS.json'
    try:
        raw = path.read_bytes()
        receipt = json.loads(raw)
        if receipt.get('project') != project['map']:
            raise ValueError('project mismatch')
        models = receipt['models']
        materials = receipt['materials']
        index = {}
        for row in receipt['placements']:
            item = row['placement']
            group = 'perks' if 'perk' in item else 'buys'
            key = (group, item['id'])
            if key in index:
                raise ValueError('duplicate station ID')
            evidence = {}
            for model in row['model_names']:
                info = models[model]
                linked = info['materials']
                color = [m for m in linked if any(s['local_file'] for d in materials[m]
                         for s in d['maps'].get('colorMap', {}).get('sources', []))]
                evidence[model] = {'level': info['status'], 'material_slots': linked,
                                   'slots_with_local_base_color': color}
            index[key] = (item, row['status'], evidence)
        if len(index) != 50:
            raise ValueError('expected the 50-station Harvest audit')
        rotating_slots = int(receipt['rotating_slot_value'])
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
        return {}, {'status': 'not_available', 'reason': str(exc)}, None
    return index, {'status': 'offline_source_snapshot', 'rotating_perk_slots': rotating_slots,
                   'sha256': hashlib.sha256(raw).hexdigest(), 'receipt': 'checks/harvest_station_source.json',
                   'note': 'The source files were checked at audit time, not re-audited during this export.'}, raw


def placement_report(project, core, audit, stations=None):
    stations = stations or {}
    rows = []
    for group in ('props', 'perks', 'buys'):
        for i, item in enumerate(project.get(group, []), 1):
            source = next((item[k].strip() for k in ('bo3_model', 'source_model')
                           if isinstance(item.get(k), str) and item[k].strip()), None)
            stock = item.get('bo7_model') or (core.prop_stand_in(project, item) if group == 'props' else None)
            coverage = audit['source_models'].get(source, {}).get('status', 'no explicit source model')
            row = {'placement': f"{group}/{item.get('id') or '#'+str(i)}", 'source_model': source,
                   'source_status': coverage, 'stock_stand_in': stock or None,
                   'original_model_verified_in_isolation': False}
            station = stations.get((group, item.get('id')))
            if station:
                saved, status, evidence = station
                if all(item.get(k) == v for k, v in saved.items()) and (source is None or source in evidence):
                    row['source_status'] = status
                    row['audited_bo3_models'] = evidence
                else:
                    row['station_evidence'] = 'placement differs from the source audit; not applied'
            rows.append(row)
    return rows


def attach_ppsh_bindings(rows, station_raw, receipt_path=None):
    """Enrich only the audited Harvest buy19; leave its fallback evidence intact otherwise."""
    model = 'wm_ppsh_drummag'
    target = next((r for r in rows if r['placement'] == 'buys/buy19'
                   and model in r.get('audited_bo3_models', {})), None)
    if target is None or station_raw is None:
        return None
    path = receipt_path or (Path.home()/'.abacusai-bot'/'session-home'/'harvest-station-trace'/'PPSH_WALL_BUY_BINDINGS.json')
    try:
        raw = path.read_bytes()
        digest = hashlib.sha256(raw).hexdigest()
        if digest != '69244a50b9955f202f321ae13ca71ee7ff8a2287e4c5f437a0b76fc62a92cbab':
            raise ValueError('PPSh receipt does not match the verified snapshot')
        ppsh = json.loads(raw)
        station_receipt = json.loads(station_raw)
        base_model = station_receipt['models'][model]['local_models']
        if not any(s['sha256'] == ppsh['model']['sha256'] for s in base_model):
            raise ValueError('PPSh model hash differs from the station audit')
        if not any(s['path'] == ppsh['radiant']['path'] and s['sha256'] == ppsh['radiant']['sha256']
                   for s in station_receipt['sources']):
            raise ValueError('Radiant source hash differs from the station audit')
    except (OSError, ValueError, KeyError, TypeError) as exc:
        target['ppsh_binding_evidence'] = {'status': 'not_applied', 'reason': str(exc)}
        return None
    materials = ppsh['resolved_materials']
    target['audited_bo3_models'][model] = {
        'level': 'two decoded BO3 material slots; GDT bindings and local textures audited',
        'material_slots': [m['material'] for m in materials],
        'slots_with_local_base_color': [m['material'] for m in materials if 'colorMap' in m['maps']],
        'resolved_materials': materials,
        'raw_slots': ppsh['model']['raw_slots'],
        'skin_override': ppsh['model']['skin_override'],
    }
    target['ppsh_binding_evidence'] = {
        'status': 'offline_source_snapshot', 'receipt': 'checks/ppsh_wall_buy_bindings.json',
        'sha256': digest, 'limits': ppsh['limits'],
    }
    return raw


def attach_mystery_box_bindings(rows, station_raw, receipt_path=None):
    """Attach the decoded source-candidate evidence only to the matching buy22 audit."""
    target = next((r for r in rows if r['placement'] == 'buys/buy22' and 'audited_bo3_models' in r), None)
    if target is None or station_raw is None:
        return None
    path = receipt_path or (Path.home()/'.abacusai-bot'/'session-home'/'harvest-station-trace'/'MYSTERY_BOX_BINDINGS.json')
    try:
        raw = path.read_bytes()
        digest = hashlib.sha256(raw).hexdigest()
        if digest != '70fa53d39aa8e4d49f0f21d0ca1e08c031d28af7058c75d936db10a8f00d6a5f':
            raise ValueError('Mystery Box receipt does not match the verified snapshot')
        box = json.loads(raw)
        stations = json.loads(station_raw)
        if (not any(all(s.get(k) == box['radiant'][k] for k in ('path', 'sha256')) for s in stations['sources'])
                or box['placement'] not in stations['placements']):
            raise ValueError('Radiant source or placement differs from the station audit')
        if set(box['models']) != set(target['audited_bo3_models']):
            raise ValueError('Mystery Box model IDs differ from the station audit')
        for name, info in box['models'].items():
            candidate = info['candidate_model']
            if not any(all(f.get(k) == candidate[k] for k in ('path', 'sha256'))
                       for f in stations['models'][name]['local_models']):
                raise ValueError(f'Mystery Box model candidate differs from the station audit: {name}')
    except (OSError, ValueError, KeyError, TypeError) as exc:
        target['mystery_box_binding_evidence'] = {'status': 'not_applied', 'reason': str(exc)}
        return None
    for name, info in box['models'].items():
        target['audited_bo3_models'][name].update(
            level='matching BO3 source candidate with decoded texture references; compiled binding unverified',
            material_slots=[s['material'] for s in info['decoded_slots']],
            decoded_source_slots=info['decoded_slots'])
    target['mystery_box_binding_evidence'] = {
        'status': 'offline_source_snapshot', 'sha256': digest, 'receipt': 'checks/mystery_box_bindings.json',
        'missing_local_textures': sorted({s['embedded_texture_reference'] for m in box['models'].values()
                                         for s in m['decoded_slots'] if not s['local_exact_name_texture']}),
        'limitations': box['limitations'],
    }
    return raw


def checked_harvest_navigation(project, scratch):
    """Include the source navmesh and conservative Barn route evidence, if available.

    This is evidence for a future loader only. The BO7 probe grid is coarse, so
    the candidate must never be upgraded to proof that host navigation is absent.
    """
    if project.get('map') != 'imp_harvest_lf':
        return {}, {'status': 'not_applicable', 'compiled_navigation': False}
    root = HERE.parent
    source = root/'data'/'re'/'bo3_navmesh'/'zm_harvest_feast.json'
    handoff = Path.home()/'.abacusai-bot'/'session-home'/'bo7-loader-handoff'
    candidate = handoff/'BARN_NAV_CANDIDATE.json'
    if not source.is_file() or not candidate.is_file():
        return {}, {'status': 'not_included', 'compiled_navigation': False,
                    'reason': 'BO3 navmesh source or verified offline candidate is unavailable'}
    nav = json.loads(source.read_text(encoding='utf-8'))
    evidence = json.loads(candidate.read_text(encoding='utf-8'))
    if nav.get('units') != 'BO3 inches (navmesh metres x 39.3701)' or not nav.get('vertices') or not nav.get('faces'):
        raise ValueError('Harvest BO3 navmesh has an unexpected schema or is empty')
    if evidence.get('status') != 'offline_candidate_only' or evidence.get('host') != project.get('bo7map'):
        raise ValueError('Barn navigation evidence status/host does not match the Harvest project')
    if project.get('yaw', 0) != 0 or len(evidence.get('samples', [])) != 41:
        raise ValueError('Barn route evidence requires the unrotated 41-point candidate')
    barn = next((r for r in project.get('rooms', []) if r.get('id') == 'barn'), None)
    if not barn:
        raise ValueError('Harvest project has no Barn room')
    shift = [b-a for a, b in zip(project['anchor_bo3'], project['anchor_bo7'])]
    nearest = []
    for row in evidence['samples']:
        point = row.get('bo3', [])
        projected = row.get('bo7_before_snap', [])
        heights = row.get('bo3_polygon_heights', [])
        if len(point) != 3 or len(projected) != 3 or not heights:
            raise ValueError('Barn route evidence contains an invalid source or projected sample')
        if not (barn['bounds']['x0'] < point[0] < barn['bounds']['x1']
                and barn['bounds']['y0'] < point[1] < barn['bounds']['y1']):
            raise ValueError('A Barn navigation sample falls outside the Barn room')
        if abs(point[2] - barn['bounds']['floor_z']) > 1e-5 or abs(min(heights)-point[2]) > 1e-3:
            raise ValueError('A Barn navigation sample no longer matches the source floor')
        expected = [v+d for v, d in zip(point, shift)]
        if any(abs(a-b) > 1e-5 for a, b in zip(projected, expected)):
            raise ValueError('Barn route projection is stale relative to the Map Maker anchors')
        if row.get('bo7_host_cell') != 'none':
            raise ValueError('Barn route candidate now intersects a saved BO7 host probe cell')
        nearest.append(float(row['nearest_saved_bo7_nav_sample_xy_inches']))
    nav_dest = scratch/'harvest_source_navmesh.json'
    candidate_dest = scratch/'harvest_barn_nav_candidate.json'
    shutil.copyfile(source, nav_dest)
    shutil.copyfile(candidate, candidate_dest)
    included = {'navigation/harvest_source_navmesh.json': nav_dest,
                'navigation/harvest_barn_candidate.json': candidate_dest}
    summary = {'status': 'verified_offline_candidate_only', 'source_samples': len(evidence['samples']),
               'host': evidence['host'], 'host_grid_inches': evidence.get('host_grid_inches'),
               'nearest_saved_host_sample_inches': min(nearest),
               'host_cells_marked_none': sum(row['bo7_host_cell'] == 'none' for row in evidence['samples']),
               'compiled_navigation': False,
               'limitations': evidence['limitations']}
    return included, summary


def run_tool(*args):
    cmd = [sys.executable, '-B', str(HERE / args[0]), *map(str, args[1:])]
    result = subprocess.run(cmd, capture_output=True, encoding='utf-8', errors='replace')
    text = result.stdout + '\n' + result.stderr
    print(text, flush=True)
    if result.returncode:
        raise ValueError(f'{args[0]} failed ({result.returncode}); see log')
    return text


def build(project_path, output, environment=None, barrel_trial=None, barrel_field_map=None, stock_bindings=None, native_trace=None):
    import map_maker_core as core
    from full_map_preflight import audit_manifest, text
    if output.exists():
        raise FileExistsError(f'Choose a new output ZIP: {output}')
    project_bytes = project_path.read_bytes()
    project = core.load_project(str(project_path))
    if (environment or barrel_trial or barrel_field_map or stock_bindings or native_trace) and project['map'] != 'imp_harvest_lf':
        raise ValueError('Environment and barrel trial inputs are only supported for imp_harvest_lf')
    if (barrel_field_map or stock_bindings or native_trace) and not barrel_trial:
        raise ValueError('Stock comparison evidence requires --barrel-trial')
    with TemporaryDirectory(prefix='blackwing-validated-', dir=output.parent) as scratch:
        work = Path(scratch)
        art = work/'visual_bundle'
        run_tool('visual_bundle.py', 'export', project_path, '--out', art)
        if project_bytes != project_path.read_bytes():
            raise ValueError('Project changed during visual export; run again')
        report = audit_manifest(project, art/'manifest.json')
        checks = report['bundle_check']
        sources = checks['source_art']
        if (report['duplicate_rooms'] or report['invalid_positions'] or report['room_issues'] or checks['room_warnings']
                or sources['missing_room_meshes'] or sources['missing_base_colour_bindings']
                or sources['rooms'] != report['rooms'] or not sources['rooms']):
            print(text(report), flush=True)
            raise ValueError('Room art or placement checks failed; no ZIP was created')
        run_tool('model_convert.py', 'convert', art/'manifest.json', '--no-dds', '--no-cast')
        log = run_tool('model_bundle_check.py', 'check', art/'bw_models')
        summary = re.search(r'^model_bundle_check: (\d+) model\(s\) checked \((\d+) ok, (\d+) bad\), \d+ warning\(s\)$', log, re.I | re.M)
        if (not summary or tuple(map(int, summary.groups())) != (sources['rooms'], sources['rooms'], 0)
                or re.search(r'UVs damaged|uv_flattened', log, re.I)):
            raise ValueError('Model checker did not pass every room cleanly; see log')
        files = {'visual_bundle/'+p.relative_to(art).as_posix():p for p in art.rglob('*') if p.is_file()}
        if environment:
            files.update(checked_environment(environment, work))
        barrel_summary = {'status': 'not_supplied'}
        if barrel_trial:
            barrel_files, barrel_summary = checked_barrel_trial(barrel_trial, work, barrel_field_map, stock_bindings, native_trace)
            overlap = files.keys() & barrel_files.keys()
            if overlap:
                raise ValueError(f'Duplicate barrel handoff member: {sorted(overlap)[0]}')
            files.update(barrel_files)
        stations, station_summary, station_raw = station_snapshot(project)
        rows = placement_report(project, core, report, stations)
        ppsh_raw = attach_ppsh_bindings(rows, station_raw)
        box_raw = attach_mystery_box_bindings(rows, station_raw)
        matched = [r for r in rows if 'audited_bo3_models' in r]
        station_summary['matched_placements'] = len(matched)
        station_summary['changed_placements'] = sum('station_evidence' in r for r in rows)
        station_lines = ['','HARVEST STATION SOURCE EVIDENCE (OFFLINE)',
                         f"Matched {len(matched)} audited placements; {station_summary['changed_placements']} changed.",
                         'Cabinets may rotate and wall buys can display a different gun. Evidence does not prove BO7 loading.']
        if station_raw is None:
            station_lines.append(station_summary.get('reason', station_summary['status']))
        for r in rows:
            if 'audited_bo3_models' in r:
                detail = '; '.join(f"{name}: {info['level']} ({len(info['slots_with_local_base_color'])} slots with local base color)"
                                   for name, info in r['audited_bo3_models'].items())
                station_lines.append(f"{r['placement']}: {r['source_status']} — {detail}")
                ppsh = r.get('ppsh_binding_evidence', {})
                if ppsh.get('status') == 'offline_source_snapshot':
                    for material in r['audited_bo3_models']['wm_ppsh_drummag']['resolved_materials']:
                        bindings = ', '.join(f"{slot}={PurePosixPath(info['path']).name}" for slot, info in material['maps'].items())
                        station_lines.append(f"  {material['material']}: {bindings}")
                    station_lines.append('  Authored model only; clip and chalk are separate, unbound definitions.')
                elif ppsh:
                    station_lines.append(f"  PPSh binding evidence not applied: {ppsh['reason']}")
                box = r.get('mystery_box_binding_evidence', {})
                if box.get('status') == 'offline_source_snapshot':
                    for name, info in r['audited_bo3_models'].items():
                        for slot in info['decoded_source_slots']:
                            local = 'exact-name local file' if slot['local_exact_name_texture'] else 'MISSING in checked folders'
                            station_lines.append(f"  {name} / {slot['material']}: {slot['embedded_texture_reference']} ({local})")
                    station_lines.append('  Normal maps are candidates only; no texture substituted.')
                elif box:
                    station_lines.append(f"  Mystery Box binding evidence not applied: {box['reason']}")
            elif 'station_evidence' in r:
                station_lines.append(f"{r['placement']}: {r['station_evidence']}")
        navigation_files, navigation_summary = checked_harvest_navigation(project, work)
        files.update(navigation_files)
        data = {'project/'+project_path.name:project_bytes, 'checks/preflight.json':blob(report),
                'checks/preflight.txt':(text(report)+'\n'+'\n'.join(station_lines)+'\n').encode('utf-8'), 'checks/model_bundle_check.txt':log.encode('utf-8'),
                'checks/asset_coverage.json':blob({'room_art':'Fresh exported room streams and texture bindings passed offline checks',
                    'placement_scope':'Audited station source evidence is separate from stock stand-ins and runtime verification.',
                    'station_evidence':station_summary,'placements':rows}),
                'collision/overlay_plan.json':blob({'kind':'authored_overlay_plan_only','rooms':project['rooms'],
                    'walls':project.get('walls',[]),'doors':project.get('doors',[]),'pads':project.get('pads',[])}),
                'navigation/coverage.json':blob(navigation_summary),
                'checks/barrel_stream_experiment.json':blob(barrel_summary),
                'README.txt':('BLACKWING VALIDATED OFFLINE HANDOFF\n\nNot loadable by BO7. Contains local source artwork; keep private.\n'
                              'Open checks/preflight.txt for coverage and checks. Overlay plan is not compiled collision.\n'
                              'Navigation includes BO3 source data and an offline candidate only; it is not a BO7 navmesh and was not runtime-tested.\n'
                              'Optional barrel stream files are diagnostic decoded-field experiments only; not a BO7 package or loader test.\n'
                              'Stock field-map and two-material references, if included, are saved offline evidence with native fields explicitly unverified.\n'
                              'Optional Firefly archive trace is partial text corroboration only; surface ordering remains unverified.\n'
                              'Environment evidence contains the authored sky panorama and source settings; no BO7 reproduction was tested.\n'
                              'DDS and Cast sidecars were intentionally not generated.\n').encode()}
        if station_raw is not None:
            data[station_summary['receipt']] = station_raw
        if ppsh_raw is not None:
            data['checks/ppsh_wall_buy_bindings.json'] = ppsh_raw
        if box_raw is not None:
            data['checks/mystery_box_bindings.json'] = box_raw
        if project_path.read_bytes() != project_bytes:
            raise ValueError('Project changed during export; run again')
        if files.keys() & data.keys():
            raise ValueError('Duplicate ZIP member names')
        staged = work/'validated.zip'
        manifest = {'status':'offline_only_not_loadable_by_bo7','project':project['map'],'host':project['bo7map'],
                    'rooms':sources['rooms'],'placed_art_verified_per_model':False,
                    'environment':'verified Harvest archive bytes; not runtime-tested' if environment else 'not supplied',
                    'barrel_trial':barrel_summary,
                    'navigation':navigation_summary,'compiled_navigation':False,'files':{}}
        with ZipFile(staged, 'x', compression=ZIP_DEFLATED) as archive:
            for name, p in sorted(files.items()):
                with p.open('rb') as f:
                    manifest['files'][name] = fingerprint(f)
                archive.write(p,name,compress_type=ZIP_STORED if p.suffix.lower() in ('.png','.jpg','.exr','.bin') else ZIP_DEFLATED)
            for name, content in data.items():
                archive.writestr(name,content)
                manifest['files'][name] = {'size':len(content),'sha256':hashlib.sha256(content).hexdigest()}
            archive.writestr('validated_manifest.json',blob(manifest))
        with ZipFile(staged) as archive:
            for name, expected in manifest['files'].items():
                with archive.open(name) as f:
                    if fingerprint(f) != expected:
                        raise ValueError(f'Archive verification failed: {name}')
        # Windows Path.rename is same-volume and refuses an existing destination.
        staged.rename(output)
        return manifest


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('project',type=Path); p.add_argument('--out',type=Path,required=True)
    p.add_argument('--environment',type=Path)
    p.add_argument('--barrel-trial',type=Path, help='optional private Harvest barrel handoff ZIP; adds an offline stream experiment only')
    p.add_argument('--barrel-field-map',type=Path, help='optional offline stock-reader comparison; must match the barrel source and generated stream')
    p.add_argument('--stock-bindings',type=Path, help='optional BO7 stock two-material export-sidecar reference; native handles remain unverified')
    p.add_argument('--native-trace',type=Path, help='optional read-only Firefly archive trace; records material hits but not native surface ordering')
    a = p.parse_args()
    try:
        result=build(a.project.resolve(),a.out.resolve(),a.environment,a.barrel_trial,a.barrel_field_map,a.stock_bindings,a.native_trace)
    except (OSError,ValueError,KeyError) as exc:
        p.exit(1,f'Validated export failed: {exc}\n')
    print(f"Validated handoff: {result['rooms']} rooms, {len(result['files'])} verified files. OFFLINE ONLY.")


if __name__=='__main__':
    main()
