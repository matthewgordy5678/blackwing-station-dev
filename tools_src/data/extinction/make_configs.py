"""make_configs.py: writes the three Extinction files and binds them to one line of data/host_map_registry.json. An existing save (teeth, upgrades, matches) stays.
Numbers are Blackwing's own starting values, not read out of Ghosts."""
import json, os, sys
from pathlib import Path
H = Path(__file__).resolve().parent; P = H.parents[1]; sys.path.insert(0, str(P / 'tools'))
import bw_host_registry as R
HEAD = {'schema_version': '1.0', 'pipeline': 'blackwing-station-bo7', 'mode': 'extinction_preservation', 'source_game': 'iw6', 'source_map': 'mp_alien_town', 'offline_only': True, 'live_verified': False, 'values': 'Blackwing starting values, not taken from Ghosts'}
def relic(i, name, text, bonus, mult, **flags): return {'relic_id': i, 'display_name': name, 'description': text, 'modifier_flags': flags, 'teeth_bonus_pct': bonus, 'score_mult': mult, 'icon_dds': {'path': 'icons/relic_%s.dds' % i, 'format': 'BC7_UNORM_SRGB', 'accepts': ['BC3', 'BC7'], 'alpha': True, 'present': False}}
RELICS = dict(HEAD, schema='blackwing_extinction_relics', stacking={'max_active': 8, 'same_relic_twice': False, 'teeth_bonus_pct': 'sum', 'score_mult': 'product', 'modifier_flags': 'numbers multiply, yes/no joins with or, max_* takes the smallest'}, relics=[
    relic('two_is_company', 'Two is Company', 'You carry two guns at most.', 10, 1.05, max_weapons=2),
    relic('take_more_damage', 'Take More Damage', 'Every hit on you does a third more.', 20, 1.10, damage_taken_mult=1.33),
    relic('smaller_wallet', 'Smaller Wallet', 'You can hold only half the money.', 15, 1.05, wallet_cap_mult=.5),
    relic('pistols_only', 'Pistols Only', 'Pistols are the only guns you can use. The Equalizer stays.', 30, 1.20, pistols_only=True),
    relic('mortal', 'Mortal', 'No last stand: when you go down, you are out.', 35, 1.25, no_last_stand=True),
    relic('no_class', 'No Class', 'You start without a class and without its buffs.', 20, 1.10, class_disabled=True),
    relic('no_strike_packages', 'No Strike Packages', 'Strike Packages can not be bought.', 15, 1.05, strike_packages_disabled=True),
    relic('earned_your_keep', 'Earned Your Keep', 'Kills pay half; objectives pay as always.', 25, 1.15, kill_cash_mult=.5)])
def up(i, name, text, tier, cost, needs, **stat): return {'upgrade_id': i, 'display_name': name, 'description': text, 'tier': tier, 'cost_teeth': cost, 'requires': needs, 'stat_override': stat}
PROFILE = dict(HEAD, schema='blackwing_extinction_profile', save={'teeth_balance': 0, 'unlocked_upgrades': [], 'matches_completed': 0}, teeth_per_match={'completed': 10, 'relic_bonus': 'teeth_bonus_pct of all active relics on top, rounded down'}, armory=[
    up('faster_revive', 'Faster Revive', 'You revive friends in 60% of the time.', 1, 15, [], revive_time_mult=.6),
    up('longer_booster', 'Longer Booster', 'Team boosters last half as long again.', 1, 15, [], booster_duration_mult=1.5),
    up('hypno_knife', 'Hypno Knife', 'Your knife turns an alien to your side for a while.', 2, 30, ['longer_booster'], hypno_knife=True, hypno_seconds=30),
    up('stronger_sentry', 'Stronger Sentry', 'Your sentry holds more and hits harder.', 2, 30, ['faster_revive'], sentry_health_mult=1.5, sentry_damage_mult=1.25),
    up('cryptid_slayer', 'Cryptid Slayer', 'A tenth more damage against every alien.', 3, 50, ['hypno_knife'], alien_damage_mult=1.1),
    up('double_class', 'Double Class', 'A second class at level 1 on top of your own.', 3, 75, ['stronger_sentry', 'cryptid_slayer'], second_class_slots=1, second_class_max_level=1)])
EXP = 'F:/Ghosts_IW6_Exports/'
def ref(i, name, model=None, note=None):
    at = next((str(p.parent.parent).replace('\\', '/') for p in [q / 'ghosts/models' / model / (model + '_LOD0.cast') for q in sorted(Path(EXP).glob('graywolf*'))] if p.is_file()), None) if model else None
    return {'id': i, 'display_name': name, 'weapon_manifest_entry': None, 'stub': True, 'source_model': model if at else None, 'source_folder': at, 'status': 'model exported, not ported' if at else 'no source model found', **({'note': note} if note else {})}
def cls(i, name, text, *levels): return {'class_id': i, 'display_name': name, 'description': text, 'levels': [{'level': n + 1, 'passive_flags': f} for n, f in enumerate(levels)]}
LOAD = dict(HEAD, schema='blackwing_extinction_loadouts', classes=[
    cls('weapon_specialist', 'Weapon Specialist', 'Damage and ammo.', {'damage_mult': 1.05}, {'damage_mult': 1.05, 'reload_time_mult': .85}, {'damage_mult': 1.1, 'reload_time_mult': .75}, {'damage_mult': 1.15, 'reload_time_mult': .7, 'extra_magazine': True}),
    cls('tank', 'Tank', 'More health, holds the line.', {'max_health_add': 25}, {'max_health_add': 50}, {'max_health_add': 75, 'melee_damage_mult': 1.5}, {'max_health_add': 100, 'melee_damage_mult': 2.0, 'explosive_resist': True}),
    cls('engineer', 'Engineer', 'Drill, traps and money.', {'drill_repair_time_mult': .8}, {'drill_repair_time_mult': .7, 'trap_duration_mult': 1.25}, {'drill_repair_time_mult': .6, 'trap_duration_mult': 1.5, 'wallet_cap_mult': 1.25}, {'drill_repair_time_mult': .5, 'trap_duration_mult': 2.0, 'wallet_cap_mult': 1.5, 'trap_cost_mult': .8}),
    cls('medic', 'Medic', 'Quick revives, heals people close by.', {'revive_time_mult': .75}, {'revive_time_mult': .6, 'move_speed_mult': 1.05}, {'revive_time_mult': .5, 'move_speed_mult': 1.05, 'team_regen_radius': 200}, {'revive_time_mult': .4, 'move_speed_mult': 1.1, 'team_regen_radius': 300, 'gas_resist': True})],
    slots={'starting_pistol': [ref('p226', 'P226', 'weapon_p226'), ref('m9a1', 'M9A1', 'weapon_m9a1_iw6'), ref('mp443', 'MP-443 Grach', 'weapon_mp443'), ref('magnum', '.44 Magnum', 'weapon_magnum_iw6')],
        'ammo_type': [{'id': i, 'display_name': n, 'flags': f, 'stub': i != 'standard'} for i, n, f in (('standard', 'Standard', {}), ('stun', 'Stun', {'slow_seconds': 1.5}), ('incendiary', 'Incendiary', {'burn_damage_pct': 10, 'burn_seconds': 3}), ('explosive', 'Explosive', {'splash_radius': 60, 'splash_damage_pct': 15}), ('armor_piercing', 'Armor Piercing', {'armor_ignore_pct': 60}))],
        'team_support': [{'id': i, 'display_name': n, 'flags': f, 'stub': True} for i, n, f in (('armor', 'Armor', {'armor_points': 100}), ('boosters', 'Boosters', {'booster_seconds': 30}), ('feral_instincts', 'Feral Instincts', {'melee_damage_mult': 1.5, 'move_speed_mult': 1.1, 'seconds': 30}))],
        'strike_package': [ref('ims', 'I.M.S.', 'ims_scorpion_body_iw6'), ref('sentry_gun', 'Sentry Gun', 'weapon_sentry_chaingun'), ref('vulture', 'Vulture', None, 'vehicle_drone_backup_buddy is exported and may be it; not verified')],
        'equalizer': [ref('death_machine', 'Death Machine', 'weapon_minigun_iw6'), ref('mk32', 'MK32', None, 'only m320 and turret grenade launchers are exported')]},
    presets=[dict(zip(('preset_id', 'class_id', 'starting_pistol', 'ammo_type', 'team_support', 'strike_package', 'equalizer'), x)) for x in (('weapon_specialist_default', 'weapon_specialist', 'magnum', 'armor_piercing', 'feral_instincts', 'sentry_gun', 'death_machine'), ('tank_default', 'tank', 'm9a1', 'incendiary', 'armor', 'sentry_gun', 'mk32'), ('engineer_default', 'engineer', 'mp443', 'stun', 'boosters', 'ims', 'death_machine'), ('medic_default', 'medic', 'p226', 'standard', 'armor', 'vulture', 'mk32'))])
FILES = {'relics': ('extinction_relics.json', RELICS), 'profile': ('extinction_profile.json', PROFILE), 'loadouts': ('extinction_loadouts.json', LOAD)}
if __name__ == '__main__':
    old = H / 'extinction_profile.json'
    if old.is_file(): PROFILE['save'] = json.loads(old.read_text(encoding='utf-8'))['save']
    [R.write(H / n, d) for n, d in FILES.values()]
    reg = P / 'data/host_map_registry.json'; d = R.read(reg); hit = [e for e in d['entries'] if R.key_of(e) == ('iw6', 'mp_alien_town', 'extinction_preservation')]; assert len(hit) == 1
    want = {k: 'data/extinction/' + n for k, (n, _) in FILES.items()}
    if hit[0].get('extinction_configs') != want: hit[0]['extinction_configs'] = want; assert not R.row_errors(d['entries']); R.write(reg, d)
    print('written and bound')
