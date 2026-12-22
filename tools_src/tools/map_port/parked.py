"""One script mod in or out of Kronos, for the older switches (map_import, lookalike, visible_walls). They used to delete the installed
folder, with BO7 open or not, and put an empty settings file in the place of a damaged one. Whole maps go through install.py."""
import json
import os
import shutil

from . import env as V
from .env import Stop

SAVED = os.environ.get('BW_SAVED_MODS') or r'F:\Blackwing_Backups\switched_out'


def closed():
    b = V.Env(tools=os.path.dirname(V.HERE)).game_open()      # only looks at the running programs, so it needs no workbench
    if b:
        raise Stop('Not now: %s is running. Close it first; nothing was changed.' % ' and '.join(b))


def store(path):
    """the values file of a switch; a damaged one stops, because an empty one would switch every other map off"""
    if not os.path.isfile(path):
        return {'dvars': {}, 'values': {}, 'version': 1}
    try:
        with open(path, encoding='utf-8-sig') as f:
            d = json.load(f)
        d.setdefault("values", {}).keys()
        return d
    except (OSError, ValueError, AttributeError) as e:
        raise Stop('The settings file %s is damaged (%s). Nothing was changed.' % (path, e)) from None


def save(path, d):
    V.write(path, json.dumps(d, indent=4))


def _files(folder):
    return sorted(os.path.relpath(os.path.join(r, f), folder) for r, _d, fs in os.walk(folder) for f in fs)


def out(live, log=print):
    """the installed folder goes to the backups, checked file by file; nothing is lost. -> where it is now, None = was not installed"""
    if not os.path.isdir(live):
        return None
    closed()
    base = keep = os.path.join(SAVED, '%s_%s' % (V.stamp(), os.path.basename(live)))
    n = 1
    while os.path.exists(keep):
        n += 1
        keep = '%s_%d' % (base, n)
    shutil.copytree(live, keep)
    if _files(live) != _files(keep) or any(V.sha(os.path.join(live, f)) != V.sha(os.path.join(keep, f)) for f in _files(live)):
        raise Stop('%s could not be saved, so it stays where it is.' % os.path.basename(live))
    shutil.rmtree(live)
    log('saved to %s' % keep)
    return keep


def put(stage, live, log=print):
    """the built folder into Kronos; what was there is saved first. A copy that fails half way never becomes the mod."""
    closed()
    new = os.path.join(os.path.dirname(os.path.dirname(live)), '.bw_new_' + os.path.basename(live))    # beside mods/, on the same drive
    if os.path.isdir(new):                                                                          # left over from a copy that was cut off
        os.makedirs(SAVED, exist_ok=True)
        shutil.move(new, os.path.join(SAVED, V.stamp() + '_cut_off_' + os.path.basename(live)))
    shutil.copytree(stage, new)
    if _files(stage) != _files(new):
        raise Stop('%s could not be copied; nothing was changed.' % os.path.basename(live))
    out(live, log)
    os.replace(new, live)
