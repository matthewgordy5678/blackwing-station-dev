"""One thing from every tool, and the exact live thing that proves it.

This is the curated table the automated ones could not replace: for each tool, the single artifact that tool produces,
and a check that is read from the install every time the script runs. A check passes only when the thing is really
there: a GSC source of that tool is bundled into a live script, a package (zone/mod) is on disk, a data file exists, or
a dvar the tool owns is read by a live file. Nothing is claimed from a tool's description.

    py -3.12 tools\\bw_tool_landing.py                    # table
    py -3.12 tools\\bw_tool_landing.py --md <file> --json <file>
"""
import argparse
import glob
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
PROJECT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
import bw_paths                    # noqa: E402
import bw_gsc_live_map as GM       # noqa: E402

K = bw_paths.kronos()
MOD = os.path.join(K, 'mods')
try:
    ENABLED = {k: bool(v) for k, v in (json.load(open(os.path.join(K, 'mods.json'),
                                                     encoding='utf-8')).get('enabled') or {}).items()}
except (OSError, ValueError):
    ENABLED = {}

# tool id -> (what is in BO7, kind, check). kind:
#   gsc      check = a gsc_src file of this tool, live only if bundled into a live script
#   mod      check = a package folder under kronos\mods
#   file     check = a file under kronos (glob ok)
#   text     check = a string that must appear in a live .gsc/.lua/.json under kronos
#   none     the tool is tooling: it protects, checks, builds or reports; nothing of it is a thing in game
TABLE = {
    'relic_maker': ('the relic page (our photos, the curse tiers) and 237 relic rows in Settings', 'text', 'bw_rm_add("factory_charm"'),
    'perk_maker': ('the perks and augments (data + rows)', 'file', 'mods/blackwing_menu/lua/blackwing_augments_post.lua'),
    'character_maker': ('the character zones (84 bodies)', 'mod', 'bw_own_chars_01'),
    'weapon_maker': ('the weapon pack and its class page', 'gsc', 'zm_blackwing_weapons.gsc'),
    'class_page_maker': ('the BO3 gun classes page', 'gsc', 'zm_blackwing_bo3guns.gsc'),
    'class_maker': ('the class slots and loadout', 'text', 'bw_am_pick'),
    'gum_maker': ('the gobblegums', 'gsc', 'zm_blackwing_gums.gsc'),
    'powerup_maker': ('the power-ups', 'gsc', 'zm_blackwing_powerups.gsc'),
    'round_maker': ('the round tuning it writes into the enemies script', 'gsc', 'zm_blackwing_enemies.gsc'),
    'mode_maker': ('the match modes', 'gsc', 'zm_blackwing_modemaker.gsc'),
    'battlepass_maker': ('the battle pass', 'gsc', 'zm_blackwing_battlepass.gsc'),
    'hud_maker': ('the HUD and hit markers', 'gsc', 'zm_blackwing_qol.gsc'),
    'menu_maker': ('the F7 menu pages', 'gsc', 'zm_blackwing_menu.gsc'),
    'text_maker': ('the perk/weapon/perk-machine text it writes into the menu data', 'file',
                   'mods/blackwing_menu/lua/blackwing_perks_data_post.lua'),
    'sound_maker': ('the sounds', 'gsc', 'zm_blackwing_sounds.gsc'),
    'voice_maker': ('the voice packs', 'gsc', 'zm_blackwing_sounds.gsc'),
    'music_maker': ('the music', 'gsc', 'zm_blackwing_sounds.gsc'),
    'enemy_maker': ('the enemies', 'gsc', 'zm_blackwing_enemies.gsc'),
    'bot_brain_maker': ('the bot brains', 'gsc', 'zm_blackwing_botbrain.gsc'),
    'trap_maker': ('the traps', 'gsc', 'zm_blackwing_traps_fx.gsc'),
    'door_debris_maker': ('the doors and debris of a converted map', 'mod', 'blackwing_own_maps'),
    # map authoring: it writes zm_bw_perk_machines.gsc for a BO3 map, so its machines show up in BO7 through the
    # converted own maps (the same package the map tools land in), not as a mod script.
    'perk_machine_maker': ('the perk machines of a converted map', 'mod', 'blackwing_own_maps'),
    'workbench_maker': ('the workbenches in the weapon script', 'gsc', 'zm_blackwing_weapons.gsc'),
    'ee_maker': ('the Easter eggs', 'gsc', 'zm_blackwing_ee_runner.gsc'),
    'economy_maker': ('the point economy in the weapon script', 'gsc', 'zm_blackwing_weapons.gsc'),
    'fx_lighting_maker': ('the FX and lighting hooks', 'gsc', 'zm_blackwing_traps_fx.gsc'),
    'bo7_gameplay_compiler': ('the gameplay it compiles into a live script', 'gsc', 'zm_blackwing_rules.gsc'),
    'studio_2d3d': ('the models/images it made (character zone)', 'mod', 'bw_own_chars_01'),
    'texture_tool': ('the textures it put in a mod', 'file', 'mods/blackwing_menu/images/bw_holo_ash.png'),
    'bo3_asset_port': ('the ported BO3 art', 'file', 'mods/blackwing_menu/images/*.png'),
    'bo3_to_bo7_offline_converter': ('the converted own maps', 'mod', 'blackwing_own_maps'),
    'universal_converter': ('the converted own maps', 'mod', 'blackwing_own_maps'),
    'bo7_world_compiler': ('the compiled zone packs', 'mod', 'bw_own_theater_out'),
    'custom_ff_maker': ('the custom FF zone packs', 'mod', 'bw_own_theater_out'),
    'native_asset_bridge': ('the FF zones it links', 'mod', 'bw_own_theater_out'),
    'bo7_asset_compiler': ('the character zone models', 'mod', 'bw_own_chars_01'),
    'bo7_model_loader_bridge': ('the models it loads into a zone', 'mod', 'bw_own_chars_loose01'),
    'bo7_runtime_loader': ('the custom zones it loads', 'mod', 'bw_own_theater_out'),
    'gsc_bundler': ('the live script bundles', 'file', 'mods/blackwing_menu/scripts/zm_bwb_core.gsc'),
    'asset_hub': ('the extracted models/images it imports', 'mod', 'bw_own_chars_01'),
    'loader_handoff': ('the zone pack it hands to the loader', 'mod', 'bw_own_theater_out'),
    'one_click_port': ('the ported zone packs', 'mod', 'bw_own_theater_out'),
    'harvest_prop_writer': ('the barrels of Harvest Feast', 'mod', 'harvest_feast_survival'),
    'harvest_prop_preview': ('the barrels of Harvest Feast', 'mod', 'harvest_feast_survival'),
    'harvest_prop_validator': ('the barrels of Harvest Feast', 'mod', 'harvest_feast_survival'),
    'harvest_barn_comparison': ('the barn of Harvest Feast', 'mod', 'harvest_feast_survival'),
    'cod_clipboard': ('what it pastes into a live file', 'file', 'mods/blackwing_menu/lua/*.lua'),
    'external_tools': ('the extractor it drives (GrayWolf, installed)', 'file', 'C:/Tools/GrayWolf/app/GrayWolf.exe'),
    'asset_browser': ('the asset names the other tools use', 'none', ''),
    'backup_manager': ('tooling: keeps a copy of every mod it writes', 'none', ''),
    'change_guard': ('tooling: notices a live file changed under it', 'none', ''),
    'edit_lock': ('tooling: stops two tools writing one file', 'none', ''),
    'project_history': ('tooling: the record of every change', 'none', ''),
    'studio_health': ('tooling: reports what is installed', 'none', ''),
    'control_panel': ('tooling: launches the other tools', 'none', ''),
    'playtest_helper': ('tooling: starts a playtest', 'none', ''),
    'playtest_center': ('tooling: starts a playtest and reads the log', 'none', ''),
    'playtest_datacenter': ('tooling: collects the playtest data', 'none', ''),
    'visual_fidelity': ('tooling: compares a map to its source', 'none', ''),
    'fidelity_report': ('tooling: writes the fidelity report', 'none', ''),
    'fitools': ('tooling', 'none', ''),
    'blackwing_client_builder': ('tooling: builds the Blackwing client, not BO7 content', 'none', ''),
    'bo3_map_checker': ('tooling: checks a BO3 map before porting', 'none', ''),
    'bo3_project_fixes': ('tooling: repairs BO3 project files', 'none', ''),
    'unit_readiness': ('tooling: five-stage readiness of a unit', 'none', ''),
    'map_port_readiness': ('tooling: what a port still needs', 'none', ''),
    'map_budget': ('tooling: zone size and script budget', 'none', ''),
    'log_doctor': ('tooling: reads poi_reg.log for you', 'none', ''),
    'auto_tester': ('tooling: drives a test run', 'none', ''),
    'overnight_tester': ('tooling: drives the overnight map run', 'none', ''),
    'test_everything': ('tooling: runs every check', 'none', ''),
    'map_test_tools': ('tooling: the map test switches', 'none', ''),
    'release_maker': ('tooling: the release bundle', 'none', ''),
    'model_viewer': ('tooling: looks at a model', 'none', ''),
    'bo3_model_emit': ('tooling: emits a model for BO3', 'none', ''),
    'export_to_bo3': ('tooling: exports to BO3 Radiant', 'none', ''),
    'room_kits': ('tooling: room kits for the map tools', 'none', ''),
    'map_pick': ('tooling: picks the imported map', 'none', ''),
    'kronos_merge': ('tooling: adds mods people send you, and shows what is in the game', 'none', ''),
    'map_maker': ('the own maps it makes (zone packs)', 'mod', 'blackwing_own_maps'),
    'map_import_wizard': ('the imported map', 'mod', 'blackwing_own_maps'),
    'cross_porter': ('the ported content', 'mod', 'blackwing_own_maps'),
}


def live_sources():
    """source file -> live script(s), from bw_gsc_live_map (the same proof the bundler check uses)."""
    import io
    import contextlib
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        GM.main([])
    out = {}
    for ln in buf.getvalue().splitlines():
        if ln.startswith('LIVE'):
            parts = ln.split(None, 1)
            if len(parts) == 2:
                src, where = parts[1].split(None, 1) if ' ' in parts[1] else (parts[1], '')
                out[src.strip()] = where.strip()
    return out


def corpus():
    txt = []
    for dirpath, _d, fs in os.walk(K):
        if 'backup' in dirpath.lower():
            continue
        for f in fs:
            if f.endswith(('.gsc', '.lua', '.json')):
                p = os.path.join(dirpath, f)
                if os.path.getsize(p) < 8 << 20:
                    try:
                        txt.append(open(p, encoding='utf-8', errors='replace').read())
                    except OSError:
                        pass
    return txt


def check(kind, arg, live):
    if kind == 'none':
        return True, 'tooling'
    if kind == 'gsc':
        for src, where in live.items():
            if src == arg:
                return True, 'bundled live: %s' % (where or 'a live script')
        # a script of a mod's own (not bundled into blackwing_menu) - live when its mod is switched on
        for m in glob.glob(os.path.join(MOD, '*', 'scripts', arg)):
            name = os.path.basename(os.path.dirname(os.path.dirname(m)))
            if ENABLED.get(name, True):
                return True, 'its own mod is on: mods/%s/scripts/%s' % (name, arg)
        return False, '%s is not bundled into a live script and no enabled mod has it' % arg
    if kind == 'mod':
        import re
        from bw_in_game import SETS      # a map or character part is many packs: one of them on is enough
        pat = SETS.get(arg)
        have = [d for d in (sorted(os.listdir(MOD)) if os.path.isdir(MOD) else []) if os.path.isdir(os.path.join(MOD, d)) and (re.match(pat, d) if pat else d == arg)]
        on = [d for d in have if ENABLED.get(d, True)]
        return bool(on), ('mods\\' + on[0]) if on else ('mods\\%s is switched off' % arg) if have else ('no package mods\\' + arg)
    if kind == 'file':
        pat = arg.replace('/', os.sep)
        hits = glob.glob(pat if os.path.isabs(pat) else os.path.join(K, pat))
        return bool(hits), (os.path.relpath(hits[0], K) if hits else 'missing: ' + arg)
    if kind == 'text':
        for t in corpus():
            if arg in t:
                return True, 'read by a live file'
        return False, 'no live file contains %r' % arg
    return False, 'unknown check kind'


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('--md', default=None)
    ap.add_argument('--json', default=None)
    a = ap.parse_args(argv)
    live = live_sources()
    rows = []
    for f in sorted(glob.glob(os.path.join(HERE, 'registry', '*.json'))):
        try:
            d = json.load(open(f, encoding='utf-8'))
        except ValueError:
            continue
        tid = d.get('id')
        what, kind, arg = TABLE.get(tid, (None, 'none', ''))
        if what is None:
            rows.append({'id': tid, 'name': d.get('name'), 'category': d.get('category'), 'what': 'NOT IN THE TABLE',
                         'ok': False, 'proof': 'add it to tools/bw_tool_landing.py'})
            continue
        ok, proof = check(kind, arg, live)
        rows.append({'id': tid, 'name': d.get('name'), 'category': d.get('category'), 'what': what, 'ok': ok,
                     'kind': kind, 'proof': proof})
    good = [r for r in rows if r['ok'] and r['kind'] != 'none']
    tooling = [r for r in rows if r['ok'] and r['kind'] == 'none']
    bad = [r for r in rows if not r['ok']]
    if a.json:
        json.dump(rows, open(a.json, 'w', encoding='utf-8'), indent=1)
    if a.md:
        with open(a.md, 'w', encoding='utf-8') as fh:
            fh.write('# One thing from every tool, in BO7 (2026-12-14)\n\n')
            fh.write('Every row is checked against the install each run (`py -3.12 tools/bw_tool_landing.py`): a GSC\n'
                     'source bundled into a live script, a package under `cod25\\kronos\\mods`, a data file, or a dvar a\n'
                     'live file reads. A row that says **not yet** is a real gap, not a guess.\n\n')
            fh.write('**%d tools add something you can see in game, %d are tooling, %d are not proven yet.**\n\n'
                     % (len(good), len(tooling), len(bad)))
            fh.write('| tool | category | the one thing in BO7 | proof |\n|---|---|---|---|\n')
            for r in good:
                fh.write('| %s | %s | %s | %s |\n' % (r['name'].replace('|', '/'), r['category'],
                                                     r['what'].replace('|', '/'), r['proof'].replace('|', '/')))
            fh.write('\n## Tooling (no content by design)\n\n')
            for r in tooling:
                fh.write('- **%s** - %s\n' % (r['name'], r['what']))
            if bad:
                fh.write('\n## Not proven yet\n\n')
                for r in bad:
                    fh.write('- **%s** - %s (%s)\n' % (r['name'], r['what'], r['proof']))
        print('written:', a.md)
    print('%-42s %-6s %s' % ('tool', 'ok', 'proof'))
    for r in sorted(rows, key=lambda r: (not r['ok'], r['category'] or '', r['name'] or '')):
        print('%-42s %-6s %s' % ((r['name'] or r['id'])[:42], 'YES' if r['ok'] else 'NO', r['proof'][:60]))
    print('\n%d tools | %d with a thing in game | %d tooling | %d not proven'
          % (len(rows), len(good), len(tooling), len(bad)))
    return 0 if not bad else 1


if __name__ == '__main__':
    sys.exit(main())
