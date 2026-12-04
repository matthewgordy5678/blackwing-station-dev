"""Inventory an existing BO3 usermap for a future Hina ZoneTool handoff.

This records candidate .ff/.xpak files and SHA-256 hashes. It does not copy
source archives, convert assets, run ZoneTool, or prove compatibility.
"""
import argparse
import hashlib
import json
from pathlib import Path
import sys


def fingerprint(path):
    digest = hashlib.sha256()
    size = 0
    with path.open('rb') as stream:
        for block in iter(lambda: stream.read(8 * 1024 * 1024), b''):
            size += len(block)
            digest.update(block)
    if size != path.stat().st_size:
        raise OSError(f'File changed while hashing: {path}')
    return {'path': str(path), 'bytes': size, 'sha256': digest.hexdigest()}


def build(usermap, output, project_key=None, host=None):
    usermap = usermap.resolve(strict=True)
    zone = usermap/'zone' if (usermap/'zone').is_dir() else usermap
    fastfiles = sorted(p for p in zone.glob('*.ff') if p.is_file())
    xpaks = sorted(p for p in zone.glob('*.xpak') if p.is_file())
    if not fastfiles:
        raise ValueError(f'No .ff fastfile found in {zone}')
    if not xpaks:
        raise ValueError(f'No .xpak found beside the fastfiles in {zone}; the map may be incomplete')
    if output.exists():
        raise FileExistsError(f'Choose a new manifest path: {output}')
    ff_by_stem = {p.stem.casefold(): p for p in fastfiles}
    entries = []
    for path in fastfiles + xpaks:
        kind = 'xpak' if path.suffix.casefold() == '.xpak' else 'fastfile'
        matched_xpak = ff_by_stem.get(path.stem.casefold()) if kind == 'xpak' else next(
            (x for x in xpaks if x.stem.casefold() == path.stem.casefold()), None)
        entries.append({'kind': kind, 'name': path.name,
                        'same_stem_pair_candidate': matched_xpak.name if matched_xpak else None,
                        **fingerprint(path)})
    primary_fastfiles = [p for p in fastfiles if p.stem.casefold() == usermap.name.casefold()]
    localized_fastfiles = [p for p in fastfiles if p.stem.casefold() == ('en_' + usermap.name).casefold()]
    xpak_by_stem = {p.stem.casefold(): p for p in xpaks}
    pair_candidates = [
        {'fastfile': ff.name, 'xpak': xpak_by_stem[ff.stem.casefold()].name}
        for ff in fastfiles if ff.stem.casefold() in xpak_by_stem
    ]
    result = {
        'format': 'blackwing_hina_fastfile_candidate',
        'version': 3,
        'status': 'candidate_input_inventory_only_not_converted',
        'source_game': 'Black Ops III (T7)',
        'map_name': usermap.name,
        'map_maker_project': project_key,
        'intended_bo7_host': host,
        'usermap_directory': str(usermap),
        'zone_directory': str(zone),
        'files': entries,
        'primary_fastfile_candidates': [p.name for p in primary_fastfiles],
        'localized_fastfile_candidates': [p.name for p in localized_fastfiles],
        'same_stem_pair_candidates': pair_candidates,
        'zone_tool_evidence': {
            'research_checked_on': '2026-12-03',
            'claim_status': 'author_reported_demo_not_independently_reproduced_by_blackwing',
            'claims': [
                'The author reports an early BOIII custom Zombies map conversion through MW2019 and onward to BO7 Zombies, with the map shown running in BO7.',
                'The author lists BOIII-to-MW2019 input support for selected MW2019 builds and MW2019-to-BO7 MP/ZM outputs.',
                'Later public updates report WaW/BOIII asset, animation, effect, sound, script, and gameplay conversion work in the private toolchain.',
                'The reports are evidence that a private route may work; they do not publish a Blackwing-usable loader API or package contract.',
            ],
            'sources': [
                'https://x.com/hinatyu/status/2120093109866619189',
                'https://www.teapawt.org/hinatyu',
                'https://github.com/ProjectHiNAtyu/zonetool',
                'https://github.com/ProjectHiNAtyu/zonetool/releases',
                'https://docs.auroramod.dev/zonetool-basics/',
                'https://github.com/auroramod/x64-zt/releases',
            ],
            'public_artifact_check': {
                'separate_bo7_ff_editor_source_or_release_found': False,
                'public_hina_repository_is_the_bo7_writer': False,
                'public_x64_zt_2_matrix_lists_t7_source': False,
                'public_x64_zt_2_matrix_lists_bo7_target': False,
                'legacy_public_candidate': 'Older x64-zt README marks T7/BO3 to IW7 partial; current x64-zt 2 marks IW7 to IW8 partial/experimental.',
                'legacy_to_current_handoff_documented': False,
                'scope': 'Public pages and repositories checked; this is not a claim that no private or future release exists.',
            },
            'accepted_build_and_exact_xpak_pairing': 'not publicly specified or tested here',
            'authorized_bo7_runtime_registration_contract': 'not found in the inspected public documentation',
        },
        'conversion_route': {
            'route_described_by_hina': ['BOIII custom-map fastfile/assets', 'MW2019 intermediate', 'BO7 Zombies'],
            'mw2019_versions_listed': ['1.20', '1.38', '1.57', '1.63-1.69'],
            'exact_commands_and_required_install_or_ownership': 'unknown; verify against a released launcher and its documentation',
            'boiii_to_mw2019_input_format': 'unknown; this inventory is not asserted to be accepted',
            'mw2019_intermediate_format': 'unknown',
            'bo7_package_and_loader_contract': 'not public or verified',
            'zone_tool_release': 'Author-reported BO3-to-BO7 live PoC; no public BO7 build/input contract verified by this tool',
            'public_x64_zt_2_status': 'Current public matrix has no T7/BO3 source row and no BO7 target; it does not supply the Hina final stage.',
            'separate_legacy_intermediate_candidate': 'Legacy public x64-zt marks T7-to-IW7 partial; current x64-zt 2 marks IW7-to-IW8 partial/experimental. No source documents legacy-output acceptance by the rewritten IW7 zone builder, so the handoff remains an untested intermediate-only hypothesis.',
            'blackwing_payload_gap': 'xmodel_payload_adapter parses OBJ to in-memory position/normal/UV/index arrays and a receipt; it does not serialize an IW8/BO7 XModel, fastfile, XPAK, dependency table, or runtime registration call.',
            'p1000_001_state': 'blocked_public_artifact_and_registration_contract',
            'p1000_002_state': 'blocked_no_compatible_public_writer_for_current_payload',
        },
        'readiness': {
            'candidate_ff_count': len(fastfiles),
            'candidate_xpak_count': len(xpaks),
            'same_stem_pair_candidate_count': len(pair_candidates),
            'candidate_pairing_is_verified': False,
            'source_archives_copied': False,
            'conversion_performed': False,
            'bo7_loadable_package_created': False,
        },
        'acceptance_asset_provenance': {
            'requested_target': 'one original Kino BO3 model',
            'current_repository_probe': 'kino_12tri_probe.obj is a synthetic 24x24x24 inch cube with 12 triangles; its Kino material name is a label, not source provenance.',
            'current_probe_counts_as_original_asset': False,
            'original_source_asset_identified': False,
            'acceptance_requires': 'traceable original BO3 model/texture source plus visible in-game render through an authorized supported interface',
        },
        'acceptance_gates': [
            {'goal': 'Original BO3 models and textures', 'proof': 'Use a source-traceable BO3 model with its original texture; the synthetic kino_12tri_probe cube does not pass this gate.', 'status': 'pending original asset provenance and loader'},
            {'goal': 'Terrain, collision, lighting, fog, skybox', 'proof': 'Render Barn floor/wall; stand on floor, collide with wall, and compare authored world settings in BO7.', 'status': 'pending loader'},
            {'goal': 'New zombie walkable ground', 'proof': 'Hold collision and route constant; show host-nav OFF fails the crossing and imported-nav ON succeeds without teleport.', 'status': 'pending navigation loader'},
        ],
        'runtime': {
            'bo7_loadable_package_created': False,
            'zone_tool_run': False,
            'kronos_load_test': False,
            'note': 'Keep this manifest local with the source files. It does not copy archives or prove a converter accepts them.',
        },
        'warnings': [] if primary_fastfiles else [
            'No fastfile stem exactly matches the usermap folder name; inspect the listed files before conversion.'
        ],
    }
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open('x', encoding='utf-8', newline='\n') as stream:
        json.dump(result, stream, indent=2)
        stream.write('\n')
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('usermap', type=Path, help='BO3 usermap folder or its zone folder')
    parser.add_argument('--out', type=Path, required=True, help='New JSON manifest path; existing files are never replaced')
    parser.add_argument('--project-key')
    parser.add_argument('--host')
    args = parser.parse_args()
    try:
        result = build(args.usermap, args.out, args.project_key, args.host)
    except (OSError, ValueError) as exc:
        parser.exit(1, f'Cannot prepare candidate manifest: {exc}\n')
    print(f"Indexed {len(result['files']) - sum(f['kind'] == 'xpak' for f in result['files'])} .ff file(s), "
          f"{sum(f['kind'] == 'xpak' for f in result['files'])} XPAK file(s), "
          f"{len(result['same_stem_pair_candidates'])} same-stem pair candidate(s). Inventory only; ZoneTool not run.")
    print(f"Manifest: {args.out.resolve()}")


if __name__ == '__main__':
    raise SystemExit(main())
