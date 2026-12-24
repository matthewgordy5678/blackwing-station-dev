# Changes the new characters need in the other files

Folder: staged/all_operators_1222. Each old block occurs exactly once in its file. test_bw_new_characters.py puts these blocks into copies of the files and tests with those copies; a file that has them already is taken as it is.

How it goes on one click: 1. new: model, face, number, pack, all of it outside the game folder. 2. ready: the pack, the rows of the OPERATORS page and the faces go in through the Job of bw_my_operator (backup, undo). 3. hero. 4. zombies.
A fault in part 1 never stops 2 to 4; it is said in the notes, its light stays red and it is not among the finished parts (N.failed()).
A character with a warning about his looks is made and waits: the page New characters shows his picture and the buttons Looks right and Take it out (N.fine, N.forget). Everybody else comes in with the one click. Undo takes 2 to 4 out of the game; the character stays in the store with his number, and the next click puts him in again.

The zombies: a character without a wish (bw_new_wish.py) stands on the page My characters after that click, his pack is in and switched off. With the wish "the zombies" the same click puts him on them (bw_one_button.wear). "Put on zombies" there is the other way; the button then has the parts hero and zombies to do, and plan(also=N.zombie_packs(game)) switches his pack on beside pack 01
and beside the pack the player wears, on up to four maps, those with most of the player's own packs first, only where 14 packs and 8.1 million points allow it; a note names the maps where it stays off. Without a picked operator nothing is switched on (as with pack 01). A wish for the zombies counts as fulfilled only when his pack is on at least one map; until then it stays open and the button and his card say why.

The voices (bw_hero_voices.py, part B of WINDOW.md) stand beside this and need no block here; one block of the window below was changed by them.
In the window since 12-23 afternoon: the page New characters (add, who waits, who wears it). The wishes are in bw_new_wish.py; the blocks below that they changed (the plan, the job "new", the words of the window) stand here as they are now.

bw_my_operator.py and bw_one_button.py are the two that must be changed for the button to work; bw_characters.py is needed for the zombies; the window must know the new key "new" (without it all_in() stops with a KeyError as soon as somebody waits).

## bw_my_operator.py

The rows and faces of the new characters are files of "All operators ready": same Job, same backup, same undo.

old:
```
        if now != want or rel == 'gsc' and not in_bundle(game, want):
            out.append((rel, now, want))
    return out
```
new:
```
        if now != want or rel == 'gsc' and not in_bundle(game, want):
            out.append((rel, now, want))
    import bw_new_characters as N
    return out + N.rows(game)
```

## bw_my_operator.py

A face is a picture, not text.

old:
```
                job.file(rel, data=want.encode('utf-8'))
```
new:
```
                job.file(rel, data=want if isinstance(want, bytes) else want.encode('utf-8'))
```

## bw_one_button.py

old:
```
import bw_my_operator as M  # noqa: E402
```
new:
```
import bw_my_operator as M  # noqa: E402
import bw_new_characters as N  # noqa: E402
```

## bw_one_button.py

The order of the parts.

old:
```
WORDS = {'repair': 'Repair the last change', 'ready'
```
new:
```
WORDS = {'repair': 'Repair the last change', 'new': 'New characters', 'ready'
```

## bw_one_button.py

old:
```
    the finished packs or ''}. todo: repair, ready, hero, zombies"""
```
new:
```
    the finished packs or ''}. todo: repair, new, ready, hero, zombies"""
```

## bw_one_button.py

A pack with a new character the zombies wear is switched on beside pack 01, where there is room.

old:
```
                p = out['plan'] = M.plan(game, hero)
```
new:
```
                    p = out['plan'] = M.plan(game, w, also=also)
```

## bw_one_button.py

old:
```
    z = zombies_todo()
    if z:
        out['todo'].append('zombies')
    return out
```
new:
```
    if new:
        out['todo'].insert(out['todo'].count('repair'), 'new')
        if missing is not None and not out['missing']:
```

## bw_one_button.py

old:
```
    done = []
    jobs = {'repair': lambda n: _repair(game, log), 'ready'
```
new:
```
    done, said = [], []
    jobs = {'repair': lambda n: _repair(game, log), 'new': lambda n: said.extend(_new(game, log, step, stop, waiting)), 'ready'
```

## bw_one_button.py

The new characters take the turn on this PC themselves, only while a pack is built.

old:
```
            with alone_on_pc(game, log, stop, waiting) if key != 'hero' else contextlib.nullcontext():
```
new:
```
            with alone_on_pc(game, log, stop, waiting) if key not in ('hero', 'new') else contextlib.nullcontext():
```

## bw_one_button.py

old:
```
        if key == 'repair' and key not in first['todo']:
            continue
```
new:
```
        if key in ('repair', 'new') and key not in first['todo']:
            continue
```

## bw_one_button.py

old:
```
    notes = list(now['notes'])
    if 'hero' in done
```
new:
```
    notes = list(dict.fromkeys(said + now['notes']))
    if 'hero' in done
```

## bw_one_button.py

12-23 13:40, after the test of a stranger. The new characters did not get in: their light stays red and they are not among the finished parts (the notes say why).

old:
```
        done.append(key)
        c['title'] = ', '.join(
```
new:
```
        if key == 'new' and N.failed():
            return False
        done.append(key)
        c['title'] = ', '.join(
```

## bw_one_button.py

12-23 13:40. A new pack the drive has damaged goes out of the store before the packs are copied. Without this the operator and the zombies stop at it on every click.

old:
```
'ready': lambda n: M.setup(game, log),
```
new:
```
'ready': lambda n: None if N.heal(game, log, said) and not M.set_up(game) else M.setup(game, log),
```

## new/bw_characters.py

A character of a new pack can be chosen for the zombies before its pack is switched on: the choice is what switches it on (zombie_packs).

old:
```
        if not everything and not r.get("on"):
            continue
```
new:
```
        if not (everything or r.get("on") or "bw_own_chars_13" <= str(r.get("pack")) < "bw_own_chars_a"):
            continue
```

## new/bw_character_studio.pyw

old:
```
STEPS = [("ready",
```
new:
```
STEPS = [("new", "New characters: model, face, pack"), ("ready",
```

## new/bw_character_studio.pyw

old:
```
        what = (["all operators"] if "ready" in n["todo"] else [])
```
new:
```
        what = (["the new characters"] if "new" in n["todo"] else []) + (["the heroes' own voices"] if n["voices"] == "only" else ["all operators"] if "ready" in n["todo"] else [])
```

## new/bw_character_studio.pyw

Nobody has measured how long a new pack takes, so no minutes are promised.

old:
```
                                                  "3 to 25 minutes" if
```
new:
```
                                                  "Making them takes a while" if "new" in n["todo"] else "3 to 25 minutes" if
```

## new/bw_character_studio.pyw

old:
```
        rows = {"repair": "The last change was cut off: its old files come back first.",
```
new:
```
        rows = {"repair": "The last change was cut off: its old files come back first.",
                "new": "%s: made and packed first. The game folder is not touched while that runs, and nobody measured yet how long it takes." % (n["fresh"] or "The new characters"),
```

## new/bw_character_studio.pyw

old:
```
        for k, words in STEPS + ZSTEPS:
            if k not in n["todo"] and (
```
new:
```
        if "new" not in n["todo"]:
            self.track.set("new", "ok", "nobody waits")
        for k, words in STEPS[1:] + ZSTEPS:
            if k not in todo and (
```

## new/bw_character_studio.pyw

old:
```
        elif key in ("ready", "hero"):
```
new:
```
        elif key in ("new", "ready", "hero"):
```

## new/bw_character_studio.pyw

12-23 13:40. A click that could not bring the new characters in does not end with a green "Done."

old:
```
                    else " ".join(["Done."] + z))
```
new:
```
                    else " ".join(["The new characters are not in. The rest is done." if O.N.failed() else "Done."] + z))
```

## new/bw_character_studio.pyw

old:
```
        self.shell.console.say(text, "good" if ok else
```
new:
```
        self.shell.console.say(text, "warn" if ok and text.startswith("The new characters are not in.") else "good" if ok else
```

## new/bw_character_studio.pyw

12-23 13:40. A character that is made and has a warning ("24% of him has no picture") waits until somebody looked at the picture: buttons Looks right and Take it out.

old:
```
            pill = ("Not possible", "bad") if r["state"] == "out" else (
```
new:
```
            pill = None if r["state"] == "look" else ("Not possible", "bad") if r["state"] == "out" else (
```

## new/bw_character_studio.pyw

old:
```
            if r["state"] == "out" and r["place"].startswith("file:"):
```
new:
```
            if r["state"] == "look":
                b += [{"id": "fine", "text": "Looks right", "kind": "primary", "tip": "Comes in with the next click on the big button"},
                      {"id": "forget", "text": "Take it out", "kind": "neutral", "tip": "Not this one. What was made of it is kept in the folder taken_out"}]
            if r["state"] == "out" and r["place"].startswith("file:"):
```

## new/bw_character_studio.pyw

old:
```
            if b == "out":
                W.take_out(r["place"])
```
new:
```
            if b in ("fine", "forget"):
                getattr(W.N, b)(r["place"])
                self.shell.console.say("%s %s" % (r["name"], "comes in with the next click on the big button." if b == "fine" else "is out of the list."), "info")
            elif b == "out":
                W.take_out(r["place"])
```

## new/bw_paths.py

Only for a player who wants the inbox somewhere else; without it <work folder>/new_characters is used.

old:
```
    ("character_packs", "Character packs", "dir", "The finished packs and packs.json (Character Studio)."),
```
new:
```
    ("character_packs", "Character packs", "dir", "The finished packs and packs.json (Character Studio)."),
    ("new_characters", "New characters", "dir", "Inbox and made models (default <work>\\new_characters)."),
```

## install_tools.py

The new parts go into tools with the others.

old:
```
PLAN |= {T / 'hero_repairs' / p.name
```
new:
```
PLAN |= {T / n: S / 'new_characters' / n for n in ('bw_new_characters.py', 'bw_new_wish.py', 'bw_model_in.py', 'bw_model_in_blender.py')}
PLAN |= {T / 'tests/test_bw_new_characters.py': S / 'new_characters/test_bw_new_characters.py', T / 'tests/test_bw_new_wish.py': S / 'new_characters/test_bw_new_wish.py', T / 'tests/new_characters_changes.md': S / 'new_characters/changes.md'}
PLAN |= {T / 'hero_repairs' / p.name
```

## test_bw_my_operator.py

The tests must not see the real inbox, list and hero list of this PC.

old:
```
        q = mock.patch.object(M, 'store', lambda: s.store); q.start(); s.addCleanup(q.stop)
```
new:
```
        q = mock.patch.object(M, 'store', lambda: s.store); q.start(); s.addCleanup(q.stop)
        import bw_characters as C, bw_new_characters as N
        wr(s.root + '/proto/data/characters/characters.json', HEROES)
        for obj, k, v in ((N, 'room', lambda: s.root + '/room'), (C, 'HEROES', s.root + '/proto/data/characters/characters.json')):
            q = mock.patch.object(obj, k, v); q.start(); s.addCleanup(q.stop)
```

## test_bw_my_operator.py

The first 745 heroes only: what the owner adds later is not part of the tests.

old:
```
quiet = lambda *_a: None
```
new:
```
HEROES = json.load(open(os.environ.get('BW_TEST_HEROES') or 'C:/BO7 Kronos/blackwing_bo7_prototype/data/characters/characters.json', encoding='utf-8'))
HEROES['heroes'] = HEROES['heroes'][:745]; HEROES = json.dumps(HEROES)
quiet = lambda *_a: None
```
