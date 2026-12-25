"""bw_gun_sound_share.py - a gun without a sound of its own in BO7 sounds like the nearest gun that has one.

BO7 plays only sound names it already knows, and the names that were heard in a zombies match are all given out (data/bo7_sound_names.json).
So an added gun borrows shot and reload of a gun that has them: the same gun from another game, or the nearest one of its class.
In the gun script that is one line per sound, right behind the gun's own lines:   level.bw_rg_aka["t6_an94_f"] = level.bw_rg_aka["an94_f"];
A gun with a recording of its own (a #"name" line in the script) always keeps it."""
import re

LIKE = {  # gun: the guns it may sound like, best first
    't9_mp5': 'kuda', 't5_mp5k': 'kuda', 't8_spitfire': 'vmp', 't8_saug9mm': 'vesper', 't6_pdw57': 'weevil', 't6_msmc': 'razorback',
    't5_ak47': 'kn44', 't6_an94': 'an94', 't6_scarh': 't5_galil galil', 't9_xm4': 'm16', 'sw_a280': 'sw_dc15a', 'sw_a280s': 'sw_dc15x', 'sw_rg4d': 'sw_e5', 'sw_cycler': 'sw_e11s',
    'sw_se14': 'sw_dl44', 'food_churner': 'food_corncob', 'food_pie': 'food_drumstick', 't8_titan': 't8_hades', 't9_stoner63': 't5_hk21',
    't5_spas12': 'krm262', 't8_mog12': 'krm262', 'shotgun_dni': 'brecci', 't9_pelington703': 't8_paladin_hb50', 'sniper_chargeshot': 'drakon', 'sniper_double': 'locus',
    't9_pi_1911': 'm1911', 'kard': 'm1911', 't8_strife': 'mr6', 't9_amp63': 't9_diamatti', 't5_python': 'revolver38', 't9_magnum': 'revolver38',
    'launcher_standard_df': 'blackcell', 'micromissile_launcher': 'xm53', 'spike_launcher': 'chinalake', 'special_discgun': 'chinalake',
    'hero_bowlauncher': 'bow_base', 'hero_chemicalgelgun': 'shrinkray', 'hero_lightninggun': 'dg2', 'hero_armblade': 'katana',
    'melee_chainsaw': 'axe', 'melee_shovel': 'spartan_bat', 'melee_crowbar': 'spartan_bat', 'melee_shockbaton': 'spartan_bat',
    'melee_bowie': 'bowie', 'melee_butterfly': 'bowie', 'knife_loadout': 'bowie'}
CLASS = {'smg': 'kuda vmp', 'ar': 'kn44 icr1', 'shotgun': 'krm262 brecci', 'lmg': 'brm gorgon', 'dmr': 'sheiva', 'sniper': 'locus', 'pistol': 'mr6 rk5', 'launcher': 'xm53', 'melee': 'bowie', 'wonder': 'raygun2'}
KIND = {'a': 'kn44', 's': 'mr6', 'r': 'xm53', 'm': 'bowie', 'f': 'flamer', 't': 'thundergun', 'w': 'dg2'}
NAMED = re.compile(r'^[ \t]*level\.bw_rg_aka\["([a-z0-9_]+)"\] = #"([^"\n]+)";', re.M)
ROW = re.compile(r'^(?P<a>[ \t]*(?://BWOFF )?bw_rg_add\("(?P<k>[a-z0-9_]+)", "[^"\n]*", "(?P<kind>[a-z])", "[^"\n]*", )"-"')


def donor(key, part, kind, tab, named):
    """the gun whose shot (f) or reload (r) this gun takes, or None. A reload under a hash_ name was never heard in BO7: another gun's is taken then"""
    for q in ' '.join((LIKE.get(key, ''), CLASS.get(tab, ''), KIND.get(kind, ''))).split():
        n = named.get(q + '_' + part)
        if n and q != key and not n.startswith('hash_'):
            return q
    return None


def lines(rows, tab, text):
    """the script lines of one gun (first its bw_rg_add) with its sounds. text = the gun script, for the sounds that are there"""
    m = ROW.match(rows[0])
    if not m:
        return list(rows)                                                   # it has a sound
    named, k, kind = dict(NAMED.findall(text)), m.group('k'), m.group('kind')
    own = ''.join(p for p in 'fir' if k + '_' + p in named)
    more, has = [], own
    if 'f' not in own:
        got = [(p, donor(k, p, kind, tab, named)) for p in ('f' if kind == 'm' else 'fr')]
        if not got[0][1]:
            return list(rows)
        more = ['    level.bw_rg_aka["%s_%s"] = level.bw_rg_aka["%s_%s"];' % (k, p, q, p) for p, q in got if q]
        has = ''.join(p for p, q in got if q)
    return [m.group('a') + '"' + has + '"' + rows[0][m.end():]] + list(rows[1:]) + more
