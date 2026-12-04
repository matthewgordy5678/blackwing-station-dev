r"""bo3_sound_names.py - which sound NAMES our own sounds may use in BO7.

BO7 plays only names it already has (live test with a recording, 2026-12-04): a file with a new name is loaded by Kronos, but nothing is heard. So every sound of ours borrows
the name of a BO7 sound that zombies never use (multiplayer horns, battle royale scenes ...). The names that were really heard are in data\bo7_sound_names.json.

  py -3.12 bo3_sound_names.py            how many names there are, who has them
  give('guns', ['raygun_f', ...])        -> {'raygun_f': 'ui_horn_clown', ...}   the same answer every time, a name has one owner
  files('guns', {'raygun_f': path}, to)  copies the files under their borrowed names
"""
import json, os, shutil, sys
HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(HERE, '..', 'data', 'bo7_sound_names.json')


def order(key):
    """gun sounds: all shots first, then hits, then reloads (when the names run out)"""
    return 'fir'.find(key[-1]), key


def load(path=DATA):
    with open(path, encoding='utf-8') as f:
        return json.load(f)


def save(d, path=DATA):
    with open(path + '.new', 'w', encoding='utf-8', newline='\n') as f:
        json.dump(d, f, indent=1)
    os.replace(path + '.new', path)


def give(owner, keys, path=DATA):
    """key -> borrowed name. Keys that had a name keep it, keys that are gone give it back. Too few names: the last keys get none (they stay silent, the caller can see it)"""
    d = load(path)
    used = d.setdefault('used', {})
    mine, want = used.get(owner, {}), list(dict.fromkeys(keys))
    good = set(d['good'])
    new = {k: n for k, n in mine.items() if k in set(want) and n in good}
    taken = {n for o, m in used.items() if o != owner for n in m.values()} | set(new.values())
    free = [n for n in d['good'] if n not in taken]
    for k in want:
        if k not in new and free:
            new[k] = free.pop(0)
    if new != mine:
        used[owner] = new
        save(d, path)
    return new


def files(owner, src, to, path=DATA):
    """src = {key: file}. -> {key: name} of the files that were written"""
    g = give(owner, src, path)
    if os.path.isdir(to):
        shutil.rmtree(to)
    os.makedirs(to)
    for k, n in g.items():
        shutil.copyfile(src[k], os.path.join(to, n + '.ogg'))
    return g


if __name__ == '__main__':
    d = load()
    u = d.get('used', {})
    print('%d names that were heard in BO7, %d free' % (len(d['good']), len(d['good']) - sum(len(m) for m in u.values())))
    for o, m in u.items():
        print('  %s has %d' % (o, len(m)))
