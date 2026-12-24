"""The characters of the Blackwing Character Studio, without a window: who is there, who the zombies wear, is everything ready for a
match, and what the last match really did. Only reads, except set_zombie() (data/enemies/enemies.json) and switch_on() (the zombie switch).

    py -3 bw_characters.py            the list "ready for a match" and "last match"
    py -3 bw_characters.py cast       every character that is loaded, and which zombie look it belongs to"""
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
import enemy_build as B  # noqa: E402
import sw_zombie_map as S  # noqa: E402

HEROES = os.path.join(B.WORKBENCH, "data", "characters", "characters.json")
IMAGES = os.path.join(B.KRONOS, "mods", "blackwing_menu", "images")
LOOKS = list(S.OWN_LOOKS)


def _heroes():
    d = S._json(HEROES).get("heroes") or []
    return {h.get("idx"): h for h in d if isinstance(h, dict)}


def cast(everything=False):
    """[{model, name, era, verts, big, pack, on, idx, picture, operator, looks}] of the packs that are on (everything = of all packs)"""
    heroes, sec = _heroes(), B.sw_section(B.load())
    worn = {}
    for b in sec.get("bodies") or []:
        if b.get("map") == S.OWN:
            worn.setdefault(b.get("body"), []).append(b.get("class"))
    out = []
    for m, r in S.own_models(B.KRONOS).items():
        if not (everything or r.get("on") or "bw_own_chars_13" <= str(r.get("pack")) < "bw_own_chars_a"):
            continue
        h = heroes.get(r.get("idx")) or {}
        img = (h.get("row") or {}).get("img") or ""
        p = os.path.join(IMAGES, img + ".png")
        v = int(r.get("verts") or 0)
        out.append({"model": m, "name": str(r.get("name") or m), "era": str(r.get("era") or ""), "verts": v, "big": v >= 25000,
                    "pack": r.get("pack"), "on": bool(r.get("on")), "idx": r.get("idx"), "picture": p if img and os.path.isfile(p) else None,
                    "operator": bool(h), "star_wars": m not in S.NOT_STAR_WARS, "looks": worn.get(m, [])})
    return sorted(out, key=lambda c: c["name"])


def looks():
    """[(id, name)] of the zombie looks"""
    return [(k, c.get("name", k)) for k, c in (B.sw_section(B.load()).get("classes") or {}).items()]


def look_for(model):
    """the look a character belongs to when nobody said it: the default list, else the robes (they fit everybody)"""
    n = model[len("bw_ch_"):] if model.startswith("bw_ch_") else model
    for c, names in S.OWN_LOOKS.items():
        if n in names.split():
            return c
    return S.OWN_HEAVY.get(n, "robed")


def set_zombie(model, on, look=None):
    """the zombies wear this character, or not. (ok, text)"""
    data = B.load()
    sec = data["star_wars_zombies"] = B.sw_section(data)
    rows = sec.setdefault("bodies", [])
    here = [b for b in rows if b.get("map") == S.OWN and b.get("body") == model]
    if on:
        pr = S.body_problem(model, S.OWN)
        if pr:
            return False, "%s: %s" % (model, pr)
        c = look or look_for(model)
        if c not in (sec.get("classes") or {}):
            c = next(iter(sec.get("classes") or {"": 0}))
        if not here:
            rows.append({"class": c, "map": S.OWN, "body": model, "full_body": 1, "attach": ""})
    else:
        sec["bodies"] = [b for b in rows if b not in here]
        left = {b.get("class") for b in sec["bodies"]}
        gone = {b.get("class") for b in here if (sec["classes"].get(b.get("class")) or {}).get("pct", 0) > 0} - left
        if gone:
            return False, "It is the last body of the look %s." % ", ".join(sorted(gone))
    if bool(here) != bool(on):
        B.save(data)
    k = sec["classes"].get(c) or {} if on else {}
    if on and not B._int(k.get("pct"), 0) and B.sw_values().get("pct") is None:
        return True, "It is on the look %s, and that look is at 0%%: no zombie wears it. Give the look a share in the Enemy Maker." % k.get("name", c)
    return True, "saved"


# ---------------------------------------------------------------- ready for a match?
def nameless_scripts(kronos=None):
    """[(mod, script)] of switched-on mods whose compiled script has no name inside: the game stops linking there, and no Blackwing script
    after it runs (Station v1, 12-22)"""
    k = kronos or B.KRONOS
    en, out, md = S._json(os.path.join(k, "mods.json")).get("enabled") or {}, [], os.path.join(k, "mods")
    for m in sorted(os.listdir(md)) if os.path.isdir(md) else []:
        d = os.path.join(md, m, "scripts", "compiled")
        if en.get(m, True) is False or not os.path.isdir(d):
            continue
        for f in sorted(os.listdir(d)):
            if f.lower().endswith(".gscc"):
                try:
                    with open(os.path.join(d, f), "rb") as fh:
                        h = fh.read(16)
                except OSError:
                    continue
                if len(h) == 16 and h[8:16] == bytes(8):
                    out.append((m, f))
    return out


def packed(source, bundle):
    """is the whole source in the bundle? The bundler only turns the #using lines into notes"""
    head = "// ======== source: zm_blackwing_enemies.gsc ========"
    if head not in bundle:
        return False
    code = lambda t: [ln.strip() for ln in t.split("\n") if ln.strip() and not ln.strip().startswith(("#using", "// (#using", "#namespace"))]
    return code(bundle.split(head, 1)[1].split("\n// ======== source: ")[0]) == code(source)


def written():
    """is the zombie script in the mod the one these settings make, and is it in the bundle the game loads?"""
    try:
        want = B.gen_gsc(B.load())
        with open(B.MOD_GSC, encoding="utf-8-sig") as fh:
            have = fh.read()
        with open(os.path.join(os.path.dirname(B.MOD_SRC_DIR), "scripts", "zm_bwb_makers2.gsc"), encoding="utf-8-sig") as fh:
            bundle = fh.read()
    except (OSError, ValueError):
        return False
    want, have = want.replace("\r\n", "\n"), have.replace("\r\n", "\n")
    return want == have and packed(have, bundle.replace("\r\n", "\n"))


def my_operator():
    """bw_my_operator.status() with one sentence more ("text"), None when it cannot be read"""
    try:
        import bw_my_operator as M
        s = M.status(M.K.Game(os.path.dirname(os.path.dirname(B.KRONOS))))
    except Exception:  # noqa: BLE001 - this is one line of a list
        return None
    if s["cut"]:
        s["text"] = "A change is not finished (%s). Page My operator, one button repairs it." % s["cut"]
    elif s["setup"]:
        s["text"] = "The packs with all heroes are not in yet: page My operator, one button."
    elif s["needs"]:
        s["text"] = "%s is switched off. Switch it on in the Kronos Library." % " and ".join(s["needs"])
    elif not s["hero"]:
        s["text"] = "Nobody is picked yet: page My operator, or the OPERATORS page in the game."
    elif not s["pack"]:
        s["text"] = "The hero you picked has no own body yet and wears a BO7 look."
    else:
        s["text"] = "%s: %s" % (s["name"], "in the menus and on every map." if s["in"] else "pack %s is not in. Page My operator, one button." % s["pack"][-2:])
    return s


def checks():
    """[(key, "ok" | "warn" | "bad", head, text)] before a match"""
    out = []
    bad = nameless_scripts()
    out.append(("link", "bad" if bad else "ok", "Scripts can start",
                "%s (mod %s) has no name inside. The game stops there and none of the scripts after it run: no operators, no zombies. "
                "Take that mod out first." % (bad[0][1], bad[0][0]) if bad else "Every switched-on mod has proper scripts."))
    sec = B.sw_section(B.load())
    good, text = S.own_status(B.KRONOS, sec)
    got, want = S.own_counts(B.KRONOS, sec)
    me = my_operator()
    if me and me["in"] and me["pack"] != "bw_own_chars_01" and not me["packs"].get("bw_own_chars_01", {}).get("on"):
        good, text = "place", "%s wear BO7 bodies for now: pack %s with your operator took the place of theirs (My operator)." % ("Most zombies" if got else "The zombies", me["pack"][-2:])
    out.append(("pack", "bad" if not good else "warn" if good == "place" or got * 10 < want * 9 else "ok", "Your characters are loaded", text))
    if me:
        out.append(("operator", "ok" if me["in"] else "warn", "Your operator is loaded", me["text"]))
    if (S._json(os.path.join(B.KRONOS, "mods.json")).get("enabled") or {}).get("blackwing_menu", True) is False:
        out.append(("script", "bad", "The zombie script is in the game",
                    "The mod blackwing_menu carries it, and that mod is switched OFF. Switch it on in the Kronos Library."))
    else:
        w = written()
        out.append(("script", "ok" if w else "warn", "The zombie script is in the game",
                    "It is the one these settings make." if w else "Not yet, or the settings changed since. Press the big button."))
    on, pct = B.sw_state()
    own = str(B.sw_values().get("own", "1")) != "0"
    out.append(("switch", "ok" if on and own else "warn", "Zombies wear characters",
                "Switched OFF." if not on else "Only BO7 bodies: your characters are switched off for the zombies." if not own else
                "ON for %s of the round zombies." % (str(pct) + "%" if pct else "the share of each look")))
    return out


# ---------------------------------------------------------------- the last match
def last_match(log=None):
    """what the game's log says: {"map", "time", "lines": [(kind, text)]}. kind: good, bad, info"""
    p = log or B.LOG
    try:
        with open(p, encoding="utf-8", errors="replace") as fh:
            rows = [ln.rstrip() for ln in fh]
    except OSError:
        return {"map": "", "lines": [("info", "The game has not written a log yet.")]}
    start = max([i for i, r in enumerate(rows) if "calling SaveInit" in r], default=None)
    L, mp = [], ""
    fails = sorted({m.group(1) for r in rows for m in [re.search(r"link (\S+) failed", r)] if m})
    for f in fails:
        L.append(("bad", "The script %s could not start. No script after it ran." % f))
    if start is None:
        return {"map": "", "lines": L + [("info", "No match is in this log.")]}
    cut = max([i for i, r in enumerate(rows[:start]) if "gsc: link" in r or "placed" in r], default=start)
    part = rows[cut:]
    m = re.search(r"slot=(zm_\w+)", " ".join(rows[start:start + 6]))
    mp = m.group(1) if m else ""
    # operators
    body = [r for r in part if "hero gsc: BODY" in r]
    if body:
        m = re.search(r"BODY (\S+).*?model now ([^\]|]*)", body[-1])
        want, got = (m.group(1), m.group(2).strip()) if m else ("?", "?")
        if got and want in got:
            L.append(("good", "Operator: you wore %s." % want))
        else:
            L.append(("bad", "Operator: %s was picked, but the game shows %s. This map does not load it." % (want, got or "no body at all")))
    elif any("blackwing operators: hero gsc: started" in r for r in part):
        L.append(("info", "Operator: the script ran, but no character was put on (none picked?)."))
    else:
        L.append(("bad" if fails else "info", "Operator: the script did not run in this match."))
    try:
        import bw_my_operator as M
        home = M.last_seen(p)
    except Exception:  # noqa: BLE001 - one line of a list
        home = None
    if home:
        L.append((home[0], "Home screen: " + home[1]))
    # zombies
    z = [r.split("swz:", 1)[1].strip() for r in part if "k1 swz:" in r]
    own = [r for r in z if r.startswith("APPLIED own")]
    old = [r for r in z if r.startswith("APPLIED ") and not r.startswith("APPLIED own")]
    gave_up = any("given up" in r for r in z)
    proven = not gave_up and any(r.startswith("PROVEN") for r in z)
    if own:
        n = max([int(x) for r in own for x in re.findall(r"(\d+) so far", r)], default=len(own))
        names = sorted({m.group(1) for r in own for m in [re.search(r"(bw_ch_\w+)", r)] if m})
        L.append(("good" if proven else "info", "Zombies: %d wore your characters (%s%s)." % (n, ", ".join(names[:4]), ", ..." if len(names) > 4 else "")))
    if proven:
        L.append(("good", "Zombies: bullets hurt them. Proven in this match."))
    elif gave_up:
        L.append(("bad", "Zombies: the game gave up on your characters and went back to BO7 bodies."))
    elif own:
        L.append(("info", "Zombies: not proven yet. Shoot at the first ones that wear a character."))
    for r in z:
        if re.match(r"(NO HIT|BROKEN|REFUSED|OWN CHARACTERS: (given up|worn))", r) or "none of" in r:
            L.append(("info" if proven or gave_up else "bad", "Zombies: " + r))
    if old:
        L.append(("info", "Zombies: %d kinds of BO7 body were used." % len({r.split(":")[0] for r in old})))
    if not z:
        L.append(("bad" if fails else "info", "Zombies: the script did not run in this match."))
    seen, keep = set(), []
    for x in L:
        if x not in seen:
            seen.add(x)
            keep.append(x)
    return {"map": S.MAP_NAMES.get(mp, mp), "lines": keep[:14]}


def main(argv):
    if argv[:1] == ["cast"]:
        for c in cast():
            print("%-34s %-8s %7d  %s" % (c["name"], "BIG" if c["big"] else "", c["verts"], ", ".join(c["looks"]) or "-"))
        return 0
    for _k, st, head, text in checks():
        print("%-5s %-32s %s" % (st.upper(), head, text))
    r = last_match()
    print("\nLast match%s" % (": " + r["map"] if r["map"] else ""))
    for k, t in r["lines"]:
        print("  %-5s %s" % (k, t))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
