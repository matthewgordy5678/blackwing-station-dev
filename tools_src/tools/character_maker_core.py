"""Blackwing CHARACTER MAKER - the data side (no window). Used by tools/character_maker.pyw and the tests.

ONE SOURCE OF TRUTH: data/characters/characters.json (every hero: its menu row, signature perk, outfits, BO7 look-alike
body, era pick, Hero Assault kit pick, voice pack, BO3 link). The BO7 Lua tables are GENERATED from it, between marker
lines, and nothing else in those files is touched:

  lua/blackwing_heroes_data_post.lua        "-- CHARACTER MAKER BEGIN heroes"   (the HEROES rows)
  lua/blackwing_hero_extras_data_post.lua   "-- CHARACTER MAKER BEGIN sig"      (SIG rows)
                                            "-- CHARACTER MAKER BEGIN outfits"  (OUTFITS rows)
  lua/blackwing_hero_bodies_data_post.lua   "-- CHARACTER MAKER BEGIN bodies"   (BODIES rows)
  lua/blackwing_hero_sections_data_post.lua "-- CHARACTER MAKER BEGIN era_picks" (HERO_TAB lines for the owner's era picks)

BO3 (data only, never a Mod Tools build): the era picks also go into a marked HERO_TAB block of
companion_mod/zm_outbreak_menu/ui/outbreak/frontend/outbreak_char_sections.lua, and signature perk edits made in the
window go into sheets/signature_perks.json (characters list).

A file whose block was changed by someone else (another script regenerated it) is re-imported into the JSON on load:
the JSON keeps a fingerprint of every block it last wrote.

Run with py -3.12 (lupa for the Lua checks and the era classifier, Pillow for portraits).
CLI:  py -3.12 -I character_maker_core.py check | export | save   (save = regenerate the Lua from the JSON)
"""
import copy, csv, datetime, hashlib, io, json, os, re, shutil, subprocess, sys

try:  # upgrade #3: look-confidence + 3D body preview (optional; the core works without it)
    import character_look_confidence as _CLC
except Exception:  # noqa: BLE001
    _CLC = None

NOFLAGS = 0x08000000 if os.name == "nt" else 0


def _bw(name, default):
    """a folder from tools\\bw_paths.py (shared settings of the Blackwing tools / .exe, TOOLS EXE 11-29); old path if missing"""
    try:
        here = os.path.dirname(os.path.abspath(__file__))
        if here not in sys.path:
            sys.path.insert(0, here)
        import bw_paths
        return getattr(bw_paths, name)()
    except Exception:  # noqa: BLE001
        return default


class Paths:
    def __init__(self, **over):
        self.proto = _bw("workbench", os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        self.kronos = _bw("kronos", os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "cod25", "kronos"))
        self.lua = os.path.join(self.kronos, "mods", "blackwing_menu", "lua")
        self.images = os.path.join(self.kronos, "mods", "blackwing_menu", "images")
        self.data_dir = os.path.join(self.proto, "data", "characters")
        self.bo3 = _bw("bo3_project", os.path.join(os.path.expanduser("~"), "Desktop", "zm_battlefront_outbreak", "zm_battlefront_outbreak"))
        self.voices = _bw("voices", "")
        self.portraits = _bw("portraits", "")
        self.backups = _bw("backups", os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "Backups"))
        self.drive_zip = _bw("drive_zip_script", os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "publish", "make_drive_zip.py"))
        self.models_lua = os.path.join(self.kronos, "mods", "forge_tool", "lua", "zm_builder_models_post.lua")
        for k, v in over.items():
            setattr(self, k, v)

    @property
    def json(self): return os.path.join(self.data_dir, "characters.json")
    def L(self, name): return os.path.join(self.lua, name)
    @property
    def heroes_lua(self): return self.L("blackwing_heroes_data_post.lua")
    @property
    def extras_lua(self): return self.L("blackwing_hero_extras_data_post.lua")
    @property
    def bodies_lua(self): return self.L("blackwing_hero_bodies_data_post.lua")
    @property
    def sections_lua(self): return self.L("blackwing_hero_sections_data_post.lua")
    @property
    def perks_lua(self): return self.L("blackwing_perks_data_post.lua")
    @property
    def operators_lua(self): return self.L("blackwing_operators_post.lua")
    @property
    def heroassault_lua(self): return self.L("blackwing_heroassault_post.lua")
    @property
    def bo3_sections(self):
        return os.path.join(self.bo3, "companion_mod", "zm_outbreak_menu", "ui", "outbreak", "frontend", "outbreak_char_sections.lua")
    @property
    def bo3_chars(self): return os.path.join(self.bo3, "sheets", "player_characters.json")
    @property
    def bo3_sig(self): return os.path.join(self.bo3, "sheets", "signature_perks.json")
    @property
    def bo3_bones(self): return os.path.join(self.bo3, "tools", "hero_bone_totals.json")
    @property
    def hero_bodies_json(self): return os.path.join(self.proto, "data", "hero_bodies.json")
    @property
    def build_portraits(self): return os.path.join(self.portraits, "tools", "build_portraits.py")


ERA_NAMES = ["CALL OF DUTY", "THE OLD REPUBLIC", "THE CLONE WARS", "REIGN OF THE EMPIRE", "AGE OF REBELLION",
             "THE NEW REPUBLIC", "RISE OF THE FIRST ORDER", "HOLIDAY", "LEGO"]
ERA_CONST = ["S_COD", "S_OR", "S_CW", "S_DT", "S_REB", "S_NR", "S_FO", "S_HOL", "S_LEGO"]
KIT_NAMES = ["JEDI", "SITH", "TROOPER", "DROID", "GUNNER", "CALL OF DUTY"]
SIDES = ["LIGHT", "DARK", "NEUTRAL"]
FALLBACK_IMG = "bw_op_tile"
BONE_ENGINE_LIMIT = 384

# BO3 tools/gen_signature_perks.py KINDS: kind -> (is a factor, words). The shown words always come from kind + value.
SIG_KINDS = {
    "dmg": (True, "you hit {p} percent harder"),
    "speed": (True, "you move {p} percent faster"),
    "hit_resist": (True, "zombie hits do {p} percent less damage"),
    "blast_resist": (True, "explosions and fire do {p} percent less damage to you"),
    "headshot": (True, "headshots hit {p} percent harder"),
    "dmg_near_box": (True, "near the Mystery Box you hit {p} percent harder"),
    "melee_mult": (True, "your knife hits {v} times as hard"),
    "pts_kill": (False, "every kill pays {v} more"),
    "pts_every": (False, "every fifth kill pays {v}"),
    "heal_kill": (False, "every kill heals you {v}"),
    "ammo_kill": (False, "every kill puts {v} back in your magazine"),
    "melee_stun": (False, "your knife stuns zombies for {v} seconds"),
    "hit_shock": (False, "zombies that hit you are shocked"),
    "fall_immune": (False, "falls never hurt you"),
    "round_refill": (False, "every round's end refills your ammo and health"),
    "regen_near_box": (False, "near the Mystery Box your health comes back fast"),
}
# plain-English labels for the window
SIG_KIND_LABEL = {
    "dmg": "Hit harder (x value, 1.15 = +15%)", "speed": "Move faster (x value)", "hit_resist": "Take less damage (x value, 0.85 = -15%)",
    "blast_resist": "Take less blast/fire damage (x value)", "headshot": "Headshots harder (x value)",
    "dmg_near_box": "Hit harder near the Mystery Box (x value)", "melee_mult": "Knife hits harder (x value)",
    "pts_kill": "Extra points per kill (value = points)", "pts_every": "Points every 5th kill (value = points)",
    "heal_kill": "Heal on every kill (value = health)", "ammo_kill": "Ammo back on every kill (value = rounds)",
    "melee_stun": "Knife stuns (value = seconds)", "hit_shock": "Shock zombies that hit you (value 1)",
    "fall_immune": "No fall damage (value 1)", "round_refill": "Refill ammo + health each round (value 1)",
    "regen_near_box": "Fast health near the Mystery Box (value 1)",
}

BEGIN_RE = re.compile(r"^[ \t]*-- CHARACTER MAKER BEGIN (\w+)\b.*$", re.M)
MARK_NOTE = ": generated by blackwing_bo7_prototype\\tools\\character_maker.pyw from data\\characters\\characters.json - edit there, not here"


# ------------------------------------------------------------------ small Lua helpers
def lua_str(s):
    return '"' + str(s).replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n") + '"'


def lua_num(v):
    if isinstance(v, bool):
        return "1" if v else "0"
    if isinstance(v, int):
        return str(v)
    return repr(float(v))


def lua_val(v):
    return lua_str(v) if isinstance(v, str) else lua_num(v)


_TOK = re.compile(r'\s*(?:"((?:[^"\\]|\\.)*)"|(-?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?))\s*(,|$)')


def unescape(s):
    out, i = [], 0
    while i < len(s):
        c = s[i]
        if c == "\\" and i + 1 < len(s):
            n = s[i + 1]
            out.append({"n": "\n", "t": "\t", "\\": "\\", '"': '"', "'": "'"}.get(n, "\\" + n))
            i += 2
            continue
        out.append(c)
        i += 1
    return "".join(out)


def num_of(tok):
    return float(tok) if ("." in tok or "e" in tok or "E" in tok) else int(tok)


def parse_list(body):
    """'"a", 1.5, "b"' -> ['a', 1.5, 'b'] (strings and numbers only)."""
    out, pos, body = [], 0, body.strip()
    while pos < len(body):
        m = _TOK.match(body, pos)
        if not m:
            raise ValueError("cannot read Lua list: " + body[pos:pos + 60])
        out.append(unescape(m.group(1)) if m.group(1) is not None else num_of(m.group(2)))
        pos = m.end()
    return out


_FIELD = re.compile(r'(\w+)=(?:"((?:[^"\\]|\\.)*)"|(-?\d+(?:\.\d+)?))')
HERO_ROW = re.compile(r"^    \{ (.*) \},$")


def parse_hero_row(line):
    m = HERO_ROW.match(line)
    if not m:
        raise ValueError("hero row not in the expected format: " + line[:120])
    row = {}
    for f in _FIELD.finditer(m.group(1)):
        row[f.group(1)] = unescape(f.group(2)) if f.group(2) is not None else num_of(f.group(3))
    if fmt_hero_row(row) != line:
        raise ValueError("hero row does not read back the same: " + line[:120])
    return row


def fmt_hero_row(row):
    return "    { " + ", ".join("%s=%s" % (k, lua_val(v)) for k, v in row.items()) + " },"


SIG_ROW = re.compile(r"^    \[(\d+)\] = \{ (.*) \},$")
OUT_ROW = re.compile(r"^    \[(\d+)\] = \{ (.*) \},(?: -- (.*))?$")
BODY_ROW = re.compile(r'^    \[(\d+)\] = "((?:[^"\\]|\\.)*)",(?: -- (.*))?$')
ERA_ROW = re.compile(r'^[ \t]*HERO_TAB\["((?:[^"\\]|\\.)*)"\] = (S_\w+)')


def fmt_sig(idx, s):
    return "    [%d] = { %s }," % (idx, ", ".join(lua_val(v) for v in s))


def fmt_outfits(idx, of, name):
    return "    [%d] = { %s }, -- %s" % (idx, ", ".join(lua_str(v) for v in of), str(name).replace("\n", " "))


def fmt_body(idx, body, name, score):
    return '    [%d] = %s, -- %s (%s)' % (idx, lua_str(body), str(name).replace("\n", " "), score)


def sha(text):
    return hashlib.sha1(text.encode("utf-8")).hexdigest()


def read(path):
    with open(path, encoding="utf-8", newline="") as f:
        return f.read()


def write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="") as f:
        f.write(text)


# ------------------------------------------------------------------ generated blocks
# table -> (file attr, legacy opener line, indent of the marker lines, insertion anchors for a block with no table)
BLOCKS = {
    "heroes": ("heroes_lua", "  local HEROES = {", "    ", None),
    "sig": ("extras_lua", "  local SIG = {", "    ", None),
    "outfits": ("extras_lua", "  local OUTFITS = {", "    ", None),
    "bodies": ("bodies_lua", "  local BODIES = {", "    ", None),
    "era_picks": ("sections_lua", None, "  ", ("  -- any other Star Wars hero", "  local SW_WORDS")),
    "bo3_era_picks": ("bo3_sections", None, "", ("-- any other Star Wars hero", "local SW_WORDS")),
}


def find_block(text, table):
    """-> (start, end, marked) offsets of the block CONTENT (whole lines), or None."""
    _, opener, indent, anchors = BLOCKS[table]
    b = re.search(r"^[ \t]*-- CHARACTER MAKER BEGIN %s\b.*\n" % table, text, re.M)
    if b:
        e = re.search(r"^[ \t]*-- CHARACTER MAKER END %s\b.*(\n|$)" % table, text[b.end():], re.M)
        if not e:
            raise ValueError("block %s has a BEGIN line but no END line" % table)
        return b.end(), b.end() + e.start(), True
    if opener:
        i = text.find("\n" + opener + "\n")
        if i < 0:
            return None
        start = i + len(opener) + 2
        j = text.find("\n  }\n", start - 1)
        if j < 0:
            return None
        return start, j + 1, False
    for a in anchors:
        i = text.find("\n" + a)
        if i >= 0:
            return i + 1, i + 1, False
    return None


def block_lines(text, table):
    r = find_block(text, table)
    if r is None:
        return None
    s, e, _ = r
    return [l for l in text[s:e].split("\n")[:-1]] if e > s else []


def put_block(text, table, lines):
    r = find_block(text, table)
    if r is None:
        raise ValueError("cannot find where the %s block goes" % table)
    s, e, marked = r
    body = "".join(l + "\n" for l in lines)
    if marked:
        return text[:s] + body + text[e:]
    ind = BLOCKS[table][2]
    begin = "%s-- CHARACTER MAKER BEGIN %s%s\n" % (ind, table, MARK_NOTE)
    end = "%s-- CHARACTER MAKER END %s\n" % (ind, table)
    return text[:s] + begin + body + end + text[e:]


# ------------------------------------------------------------------ the model
class Model:
    def __init__(self, paths=None, use_lua=True):
        self.p = paths or Paths()
        self.use_lua = use_lua
        self.messages = []
        self.heroes = []
        self.meta = {}
        self.bo3_pending = {}       # idx -> set of what to push to BO3 ("sig")
        self.portrait_pending = {}  # idx -> source image path
        self._lua = None
        self._auto_cache = {}
        self.load()

    # ---------------- load
    def load(self):
        p = self.p
        self.messages = []
        doc = None
        if os.path.isfile(p.json):
            doc = load_json(p.json)
            self.heroes = doc.get("heroes", [])
            self.meta = doc.get("blocks", {})
        else:
            self.heroes, self.meta = [], {}
        texts = {}
        for table, (attr, *_r) in BLOCKS.items():
            path = getattr(p, attr)
            if not os.path.isfile(path):
                continue
            if path not in texts:
                texts[path] = read(path)
            lines = block_lines(texts[path], table)
            if lines is None:
                if table != "bo3_era_picks":
                    self.messages.append("WARNING: %s: the %s table was not found" % (os.path.basename(path), table))
                continue
            fp = sha("\n".join(lines))
            if doc is not None and self.meta.get(table) == fp:
                continue
            if doc is not None:
                self.messages.append("%s: the %s rows were changed outside the Character Maker - read them in again"
                                     % (os.path.basename(path), table))
            self._import(table, lines)
            self.meta[table] = fp
        self._load_side_data()
        if doc is None:
            self._first_links()
            self.messages.append("first start: imported %d heroes from the BO7 Lua files into %s" % (len(self.heroes), p.json))

    def hero(self, idx):
        if 0 <= idx < len(self.heroes) and self.heroes[idx]["idx"] == idx:
            return self.heroes[idx]
        for h in self.heroes:
            if h["idx"] == idx:
                return h
        return None

    def _blank(self, idx):
        return {"idx": idx, "row": {}, "sig": None, "outfits": None, "body": None, "body_score": "",
                "era_pick": None, "bo3_era_pick": None, "voice": None, "bo3_id": None}

    def _ensure(self, idx):
        h = self.hero(idx)
        if h is None:
            while len(self.heroes) <= idx:
                self.heroes.append(self._blank(len(self.heroes)))
            h = self.heroes[idx]
        return h

    def _import(self, table, lines):
        if table == "heroes":
            old = {h["idx"]: h for h in self.heroes}
            new = []
            for l in lines:
                r = parse_hero_row(l.rstrip("\r"))
                h = old.get(r["idx"]) or self._blank(r["idx"])
                h["row"] = r
                # the file mixes LF and CRLF rows: keep each row's own line end so an unchanged save is byte-identical
                if l.endswith("\r"):
                    h["crlf"] = True
                else:
                    h.pop("crlf", None)
                new.append(h)
            self.heroes = new
            lines = [l.rstrip("\r") for l in lines]
        elif table == "sig":
            for h in self.heroes:
                h["sig"] = None
            for l in lines:
                m = SIG_ROW.match(l.rstrip("\r"))
                if not m:
                    raise ValueError("SIG row not in the expected format: " + l[:100])
                self._ensure(int(m.group(1)))["sig"] = parse_list(m.group(2))
        elif table == "outfits":
            for h in self.heroes:
                h["outfits"] = None
            for l in lines:
                m = OUT_ROW.match(l.rstrip("\r"))
                if not m:
                    raise ValueError("OUTFITS row not in the expected format: " + l[:100])
                self._ensure(int(m.group(1)))["outfits"] = [str(x) for x in parse_list(m.group(2))]
        elif table == "bodies":
            for h in self.heroes:
                h["body"], h["body_score"] = None, ""
            for l in lines:
                m = BODY_ROW.match(l.rstrip("\r"))
                if not m:
                    raise ValueError("BODIES row not in the expected format: " + l[:100])
                h = self._ensure(int(m.group(1)))
                h["body"] = unescape(m.group(2))
                # comment = "<name> (<score>)"; a score can hold brackets itself ("map-safe creature (skins tool)"),
                # so cut the known name off first (12-01: the old last-bracket rule lost those scores)
                com = m.group(3) or ""
                nm = str(h["row"].get("name", "")).replace("\n", " ")
                if nm and com.startswith(nm + " (") and com.endswith(")"):
                    h["body_score"] = com[len(nm) + 2:-1]
                else:
                    sm = re.search(r"\(([^()]*)\)$", com)
                    h["body_score"] = sm.group(1) if sm else ""
        elif table in ("era_picks", "bo3_era_picks"):
            key = "era_pick" if table == "era_picks" else "bo3_era_pick"
            byname = {}
            for h in self.heroes:
                h[key] = None
                byname.setdefault(str(h["row"].get("name", "")).upper(), []).append(h)
            for l in lines:
                m = ERA_ROW.match(l.rstrip("\r"))
                if m and m.group(2) in ERA_CONST:
                    for h in byname.get(unescape(m.group(1)), []):
                        h[key] = ERA_CONST.index(m.group(2)) + 1

    # ---------------- side data (read only)
    def _load_side_data(self):
        p = self.p
        self.perks = []          # BO7 perks: {name, idx, desc}
        self.sig_perk_map = {}   # kind -> (BO7 perk name, idx, step)
        self.sig_factor = set()
        self.kit_words = {}
        self.bodies_known = []
        self.voice_packs = {}    # op -> {hero, hero_display, op_name, selectable, lines}
        self.bo3_rows = {}       # id -> row
        self.bo3_by_body, self.bo3_by_name = {}, {}
        self.bones = {"totals": {}, "limit": 364, "blank": 117}
        self.bo3_sig = None
        try:
            src = read(p.perks_lua)
            for line in src.splitlines():
                mi = re.search(r"\bidx\s*=\s*(\d+)", line)
                mn = re.search(r'\bname\s*=\s*"((?:[^"\\]|\\.)*)"', line)
                if mi and mn:
                    md = re.search(r'\bdesc\s*=\s*"((?:[^"\\]|\\.)*)"', line)
                    self.perks.append({"name": unescape(mn.group(1)), "idx": int(mi.group(1)),
                                       "desc": unescape(md.group(1)) if md else ""})
        except OSError:
            pass
        try:
            src = read(p.operators_lua)
            blk = src[src.index("local SIG_PERK = {"):]
            blk = blk[:blk.index("\n  }\n")]
            for m in re.finditer(r'(\w+) = \{ "((?:[^"\\]|\\.)*)", (\d+)(?:, ([\d.]+))? \}', blk):
                self.sig_perk_map[m.group(1)] = (unescape(m.group(2)), int(m.group(3)),
                                                 float(m.group(4)) if m.group(4) else None)
            fm = re.search(r"local FACTOR = \{([^}]*)\}", src)
            if fm:
                self.sig_factor = set(re.findall(r"(\w+) = true", fm.group(1)))
        except (OSError, ValueError):
            pass
        try:
            src = read(p.heroassault_lua)
            for name in ("DROID_SUB", "DROID_W", "SITH_W", "JEDI_W", "TROOPER_SUB", "TROOPER_W"):
                m = re.search(r"local %s = \{(.*?)\}" % name, src, re.S)
                self.kit_words[name] = [unescape(x) for x in re.findall(r'"((?:[^"\\]|\\.)*)"', m.group(1))] if m else []
        except OSError:
            pass
        bodies = set(h["body"] for h in self.heroes if h.get("body"))
        try:
            sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
            import match_heroes_to_bo7_bodies as mb
            mb.MODELS_LUA = p.models_lua
            pool, _zm = mb.load_models()
            usable = sorted({m for m in pool if mb.usable_body(m)})
            bodies |= set(usable)
            self._mb = (mb, usable, set(_zm), {b: mb.classify_body(b) for b in usable})
        except Exception as e:  # the list of the bodies in use is still there
            self.messages.append("note: full BO7 body list not read (%s); showing the bodies in use" % e.__class__.__name__)
        self.bodies_known = sorted(bodies)
        try:
            for op in sorted(os.listdir(p.voices)):
                j = os.path.join(p.voices, op, "pack.json")
                if os.path.isfile(j):
                    d = load_json(j)
                    self.voice_packs[op] = {"hero": d.get("hero"), "hero_display": d.get("hero_display"),
                                            "op_name": d.get("op_name") or "", "selectable": bool(d.get("selectable_in_install")),
                                            "lines": d.get("distinct_lines"), "folder": d.get("folder")}
        except OSError:
            pass
        try:
            for r in load_json(p.bo3_chars):
                if r.get("kind") in ("model", "slot") and r.get("shown_name"):
                    self.bo3_rows[r["id"]] = r
                    if r.get("body"):
                        self.bo3_by_body.setdefault(r["body"], r["id"])
                    self.bo3_by_name.setdefault(r["shown_name"].upper(), r["id"])
        except (OSError, ValueError):
            pass
        try:
            self.bones = load_json(p.bo3_bones)
        except (OSError, ValueError):
            pass
        try:
            self.bo3_sig = load_json(p.bo3_sig)
        except (OSError, ValueError):
            self.bo3_sig = None

    def _first_links(self):
        """first import only: link each hero to its BO3 row and its voice pack."""
        for h in self.heroes:
            h["bo3_id"] = self.guess_bo3(h)
        face_of = {}
        try:
            src = read(self.p.build_portraits)
            m = re.search(r"^FACE = (\{.*?\n\})", src, re.S | re.M)
            if m:
                import ast
                face_of = ast.literal_eval(m.group(1))
        except (OSError, ValueError, SyntaxError):
            pass
        by_img = {}
        for h in self.heroes:
            by_img.setdefault(h["row"].get("img", ""), h)
        for op, v in self.voice_packs.items():
            stem = face_of.get(v.get("hero"))
            h = by_img.get("bw_face_" + stem) if stem else None
            if h is not None and not h.get("voice"):
                h["voice"] = op

    def guess_bo3(self, h):
        r = h["row"]
        if r.get("bo3_export") and r["bo3_export"] in self.bo3_by_body:
            return self.bo3_by_body[r["bo3_export"]]
        return self.bo3_by_name.get(str(r.get("name", "")).upper())

    # ---------------- Lua runtime (era classifier + checks)
    def lua(self):
        if self._lua is None:
            from lupa import LuaRuntime
            self._lua = LuaRuntime(unpack_returned_tuples=True)
        return self._lua

    def _classifier(self, text):
        L = self.lua()
        fn = L.eval("function(s) local env = setmetatable({}, {__index = _G}); env._G = env; "
                    "local f, e = load(s, 'sections', 't', env); if not f then error(e) end; f(); "
                    "return env.BLACKWING_HERO_SECTIONS end")
        return fn(text)

    def auto_era(self, name):
        """the ported BO3 classifier (BO7 sections file) WITHOUT the owner's era picks."""
        name = str(name or "").upper()
        if name in self._auto_cache:
            return self._auto_cache[name]
        if not hasattr(self, "_auto_S"):
            text = put_block(read(self.p.sections_lua), "era_picks", [])
            self._auto_S = self._classifier(text)
        try:
            v = int(self._auto_S.of(name))
        except Exception:
            v = 1
        self._auto_cache[name] = v
        return v

    def era_of(self, h):
        return h.get("era_pick") or self.auto_era(h["row"].get("name"))

    def bo3_auto_era(self, name):
        if not hasattr(self, "_bo3_S"):
            self._bo3_S = None
            try:
                src = put_block(read(self.p.bo3_sections), "bo3_era_picks", [])
                a = src.index("function CoD.OutbreakHeroSection(name)")
                b = src.index("\nend\n", a) + 5
                L = self.lua()
                fn = L.eval("function(s) local env = setmetatable({CoD = {}}, {__index = _G}); "
                            "local f, e = load(s, 'bo3', 't', env); if not f then error(e) end; f(); "
                            "return env.CoD.OutbreakHeroSection end")
                self._bo3_S = fn(src[:b])
            except Exception as e:
                self.messages.append("note: BO3 era classifier not read (%s)" % e)
        if self._bo3_S is None:
            return None
        try:
            return int(self._bo3_S(str(name or "").upper()))
        except Exception:
            return None

    # ---------------- guesses
    def kit_guess(self, h):
        r = h["row"]
        if int(r.get("idx", 0)) <= 0 or int(r.get("era", 0) or 0) == 1:
            return 6
        up = re.sub(r"\([^()]*\)", " ", str(r.get("name", "")).upper())
        s = " " + re.sub(r"\s+", " ", re.sub(r"[^\w\-]", " ", up)) + " "
        W = self.kit_words
        any_w = lambda lst: any((" " + w + " ") in s for w in lst)
        any_s = lambda lst: any(w in s for w in lst)
        if any_s(W.get("DROID_SUB", [])) or any_w(W.get("DROID_W", [])): return 4
        if any_w(W.get("SITH_W", [])): return 2
        if any_w(W.get("JEDI_W", [])): return 1
        if any_s(W.get("TROOPER_SUB", [])) or any_w(W.get("TROOPER_W", [])): return 3
        if any_w(["SITH", "DARK"]): return 2
        return 5

    def kit_of(self, h):
        k = h["row"].get("kit")
        return int(k) if isinstance(k, (int, float)) and 1 <= int(k) <= 6 else self.kit_guess(h)

    def side_guess(self, name):
        key = base_name(name)
        sig = self.bo3_sig or {}
        for rule in sig.get("name_rules", []):
            if any(w.lower() in key.lower() for w in rule.get("contains", [])):
                return rule["side"].upper()
        return str(sig.get("default_side", "neutral")).upper()

    def sig_gives(self, s):
        """BO7 effect of a signature perk, like operators_post.lua sigLoadout: (perk name, level) or None."""
        if not s or len(s) < 4:
            return None
        m = self.sig_perk_map.get(s[2])
        if not m:
            return None
        lv = 1
        if m[2]:
            val = float(s[3])
            amount = abs(val - 1) if s[2] in self.sig_factor else val
            lv = int(amount * 1.5 / m[2] + 0.5)
        return m[0], max(1, min(6, lv))

    def sig_catalog(self):
        """every distinct signature perk already in use: name -> [side, name, kind, value, words]"""
        out = {}
        for h in self.heroes:
            s = h.get("sig")
            if s and s[1] not in out:
                out[s[1]] = list(s)
        return dict(sorted(out.items(), key=lambda kv: kv[0].lower()))

    def body_guess(self, h):
        """-> (body, score text). Same scoring as tools/match_heroes_to_bo7_bodies.py, with its reuse penalty."""
        mbt = getattr(self, "_mb", None)
        if mbt:
            try:
                mb, usable, zm, bcls = mbt
                from collections import Counter
                uses = Counter(o.get("body") for o in self.heroes if o is not h and o.get("body"))
                hc = mb.classify_hero(dict(h["row"]))
                best = None
                for b in usable:
                    s, _why = mb.score(hc, bcls[b], b in zm, b)
                    s2 = s - mb.REUSE_PENALTY * uses[b]
                    if best is None or s2 > best[0]:
                        best = (s2, s, b)
                if best:
                    conf = max(0, min(100, round(100 * best[1] / mb.MAX_RAW)))
                    return best[2], str(min(conf, 60) if not hc["explicit"] else conf)
            except Exception:
                pass
        kit, era = self.kit_of(h), self.era_of(h)
        for o in self.heroes:
            if o is not h and o.get("body") and self.kit_of(o) == kit and self.era_of(o) == era:
                return o["body"], "owner pick"
        return None, ""

    def look_confidence(self, h, body_maps=None):
        """-> character_look_confidence assessment dict for one hero, or None.

        Upgrade #3: Route B score + zombie/headless/single-map flags from
        the data already in the repo (see character_look_confidence.py).
        body_maps is character_roster.body_map_table() output; without it
        the map-safety reads "unknown". The hero_bodies.json row is read
        once and cached; a missing file just means no cross-check.
        """
        if _CLC is None:
            return None
        bodies = getattr(self, "_hero_bodies", None)
        if bodies is None:
            try:
                bodies = _CLC.load_hero_bodies_json(self.p.hero_bodies_json)
            except Exception:  # noqa: BLE001
                bodies = {}
            self._hero_bodies = bodies
        hero = dict(h)
        b = self.bo3_info(h)
        if b and b.get("body"):
            hero["bo3_body"] = b["body"]
        return _CLC.assess_hero(hero, body_maps=body_maps,
                                hero_bodies_entry=bodies.get(str(h.get("idx"))))

    # ---------------- BO3 info
    def bo3_info(self, h):
        rid = h.get("bo3_id")
        r = self.bo3_rows.get(rid) if rid else None
        if not r:
            return None
        tot = self.bones.get("totals", {})
        info = {"id": rid, "shown_name": r.get("shown_name"), "body": r.get("body"), "attach": r.get("attach"),
                "built": r.get("built"), "face": r.get("face"), "kind": r.get("kind"),
                "total": tot.get(rid), "counted": rid in tot, "limit": self.bones.get("limit", 364),
                "blank": self.bones.get("blank", 117), "outfits": []}
        for o in r.get("outfits") or []:
            oid = "%s/%s" % (rid, o.get("id"))
            info["outfits"].append({"name": o.get("name"), "model": o.get("model"), "total": tot.get(oid),
                                    "counted": oid in tot})
        return info

    # ---------------- edits
    def new_hero(self, name):
        name = str(name).strip().upper()
        idx = len(self.heroes)
        side = self.side_guess(name)
        era = self.auto_era(name)
        d = (self.bo3_sig or {}).get("default_perks", {}).get(side.lower()) or {"perk": "{name}'s Grit", "kind": "pts_kill", "value": 10}
        key = base_name(name).title()
        perk = d["perk"].format(name=key)
        sig = [side.lower(), perk, d["kind"], d["value"], sig_words(d["kind"], d["value"])]
        row = {"idx": idx, "name": name, "cap": short_cap(name), "era": era if era <= 8 else 5, "img": "",
               "side": side, "perk": perk, "desc": sig[4], "grp": 4, "bo3_export": "", "source": ""}
        h = self._blank(idx)
        h.update(row=row, sig=sig, new=True)
        self.heroes.append(h)
        h["body"], h["body_score"] = self.body_guess(h)
        return h

    def set_sig(self, h, side, perk, kind, value):
        value = clean_num(value)
        h["sig"] = [side.lower(), perk, kind, value, sig_words(kind, value)]
        h["row"]["perk"] = perk
        h["row"]["desc"] = h["sig"][4]
        if h.get("bo3_id"):
            self.bo3_pending.setdefault(h["idx"], set()).add("sig")

    def set_side(self, h, side):
        h["row"]["side"] = side.upper()
        if h.get("sig"):
            h["sig"][0] = side.lower()
        if h.get("bo3_id"):
            self.bo3_pending.setdefault(h["idx"], set()).add("sig")

    def set_era(self, h, era):
        """era 1..9, or None = automatic (by name)"""
        auto = self.auto_era(h["row"].get("name"))
        pick = None if (era is None or era == auto) else int(era)
        h["era_pick"] = pick
        eff = pick or auto
        if eff <= 8:
            h["row"]["era"] = eff
        if h.get("bo3_id"):
            h["bo3_era_pick"] = pick

    # ---------------- generate
    def render(self, table):
        hs = sorted(self.heroes, key=lambda h: h["idx"])
        if table == "heroes":
            return [fmt_hero_row(h["row"]) + ("\r" if h.get("crlf") else "") for h in hs]
        if table == "sig":
            return [fmt_sig(h["idx"], h["sig"]) for h in hs if h.get("sig")]
        if table == "outfits":
            return [fmt_outfits(h["idx"], h["outfits"], h["row"].get("name")) for h in hs if h.get("outfits")]
        if table == "bodies":
            return [fmt_body(h["idx"], h["body"], h["row"].get("name"), h.get("body_score") or "owner pick")
                    for h in hs if h.get("body")]
        if table in ("era_picks", "bo3_era_picks"):
            key = "era_pick" if table == "era_picks" else "bo3_era_pick"
            ind = BLOCKS[table][2]
            out, seen = [], set()
            for h in hs:
                e = h.get(key)
                n = str(h["row"].get("name", "")).upper()
                if e and n not in seen:
                    seen.add(n)
                    out.append('%sHERO_TAB[%s] = %s' % (ind, lua_str(n), ERA_CONST[int(e) - 1]))
            return out
        raise KeyError(table)

    def outputs(self, include_bo3=True):
        """{path: new text} for every file the save would write (changed or not)."""
        out = {}
        for table, (attr, *_r) in BLOCKS.items():
            if table == "bo3_era_picks" and not include_bo3:
                continue
            path = getattr(self.p, attr)
            if not os.path.isfile(path):
                continue
            text = out.get(path) if path in out else read(path)
            lines = self.render(table)
            r = find_block(text, table)
            if r is None or (table == "bo3_era_picks" and not lines and not r[2]):
                out[path] = text      # BO3 file: no block added until there is a pick to write
                continue
            out[path] = put_block(text, table, lines)
        out[self.p.json] = self.json_text()
        if include_bo3 and self.bo3_pending and self.bo3_sig is not None and os.path.isfile(self.p.bo3_sig):
            out[self.p.bo3_sig] = self.bo3_sig_text()
        return out

    def json_text(self):
        meta = {t: sha("\n".join(self.render(t))) for t in BLOCKS}
        doc = {"about": "Blackwing CHARACTER MAKER source of truth (one row per hero, idx = place in the BO7 hero list). "
                        "Edit with the desktop shortcut 'Blackwing Character Maker' (tools/character_maker.pyw); "
                        "Save & Build regenerates the marked blocks of the BO7 hero Lua files from this file.",
               "version": 1, "blocks": meta,
               "heroes": [{k: v for k, v in h.items() if k != "new"} for h in sorted(self.heroes, key=lambda h: h["idx"])]}
        return json.dumps(doc, indent=1, ensure_ascii=False) + "\n"

    def bo3_sig_text(self):
        sheet = copy.deepcopy(self.bo3_sig)
        chars = sheet.setdefault("characters", [])
        byname = {c["name"]: c for c in chars}
        for idx in sorted(self.bo3_pending):
            h = self.hero(idx)
            r = self.bo3_rows.get(h.get("bo3_id") or "") if h else None
            if not h or not r or not h.get("sig"):
                continue
            key = base_name(r["shown_name"])
            s = h["sig"]
            c = byname.get(key)
            if c is None:
                c = {"name": key}
                chars.append(c)
                byname[key] = c
            c["side"], c["perk"], c["kind"], c["value"] = s[0], s[1], s[2], s[3]
        return json.dumps(sheet, indent=2, ensure_ascii=False) + "\n"

    def pending_changes(self):
        """[(path, old text or None, new text)] for the files whose text would change."""
        res = []
        for path, new in self.outputs().items():
            old = read(path) if os.path.isfile(path) else None
            if old != new:
                res.append((path, old, new))
        return res

    # ---------------- checks
    def check(self, lua=None):
        """-> list of (level, idx or None, text); level ERROR / WARN / INFO"""
        out = []
        hs = self.heroes
        for i, h in enumerate(hs):
            if h["idx"] != i or h["row"].get("idx") != i:
                out.append(("ERROR", h["idx"], "hero list out of order: place %d holds idx %s (the menu needs idx = place)" % (i, h["idx"])))
        names = {}
        imgs = set(os.path.splitext(f)[0] for f in os.listdir(self.p.images)) if os.path.isdir(self.p.images) else set()
        for h in hs:
            r, idx = h["row"], h["idx"]
            n = str(r.get("name", "")).strip()
            if not n:
                out.append(("ERROR", idx, "no name"))
            names.setdefault(n.upper(), []).append(idx)
            if idx == 0:
                continue
            img = r.get("img", "")
            if (not img or img not in imgs) and idx not in self.portrait_pending:
                out.append(("WARN", idx, "no portrait picture (%s): the menu shows the fallback picture %s"
                            % (img or "none set", FALLBACK_IMG)))
            s = h.get("sig")
            if not s:
                out.append(("WARN", idx, "no signature perk"))
            else:
                if s[2] not in SIG_KINDS:
                    out.append(("ERROR", idx, "signature perk effect '%s' does not exist" % s[2]))
                m = self.sig_perk_map.get(s[2])
                if self.sig_perk_map and not m:
                    out.append(("WARN", idx, "signature perk effect '%s' has no BO7 perk (only the +10 points part works in BO7)" % s[2]))
                elif m and self.perks and m[0] not in {p["name"] for p in self.perks}:
                    out.append(("ERROR", idx, "signature perk '%s' needs BO7 perk '%s', which is not in the perk list" % (s[1], m[0])))
                if '"' in s[1] or "\\" in s[1]:
                    out.append(("ERROR", idx, "perk name has a quote or backslash (the BO3 generator refuses those)"))
                if s[0].upper() != str(r.get("side", "")).upper():
                    out.append(("INFO", idx, "menu side %s but perk side %s" % (r.get("side"), s[0])))
            k = r.get("kit")
            if k is not None and not (isinstance(k, int) and 1 <= k <= 6):
                out.append(("ERROR", idx, "Hero Assault kit must be 1..6"))
            if not h.get("body"):
                out.append(("WARN", idx, "no BO7 look-alike body: plays as the stock BO7 operator"))
            elif self.bodies_known and h["body"] not in self.bodies_known:
                out.append(("WARN", idx, "BO7 body '%s' is not in the known body list" % h["body"]))
            of = h.get("outfits") or []
            if len(set(o.upper() for o in of)) != len(of):
                out.append(("WARN", idx, "the same outfit name twice"))
            if any(not str(o).strip() for o in of):
                out.append(("ERROR", idx, "an empty outfit name"))
            if h.get("era_pick") and "LEGO" in n.upper() and h["era_pick"] != 9:
                out.append(("WARN", idx, "names with LEGO always go to the LEGO tab; the era pick has no effect"))
            b = self.bo3_info(h)
            if b:
                if b["total"] is None:
                    if b["counted"] or b["kind"] == "model":
                        out.append(("WARN", idx, "BO3 body bones not counted (no export file): refused on the Thanksgiving map"))
                elif b["total"] > BONE_ENGINE_LIMIT:
                    out.append(("WARN", idx, "BO3 body is %d bones, OVER THE %d LIMIT: it would crash BO3, so the dress code never deals it" % (b["total"], BONE_ENGINE_LIMIT)))
                elif b["total"] > b["limit"]:
                    out.append(("WARN", idx, "BO3 body is %d bones, over the proven-safe %d: refused by the dress code" % (b["total"], b["limit"])))
                for o in b["outfits"]:
                    if o["total"] and o["total"] > BONE_ENGINE_LIMIT:
                        out.append(("WARN", idx, "BO3 outfit %s is %d bones (over %d)" % (o["name"], o["total"], BONE_ENGINE_LIMIT)))
            if self.era_of(h) == 8 and star_wars_words(n):
                out.append(("WARN", idx, "HOLIDAY hero with a Star Wars name: the Thanksgiving map takes no Star Wars items "
                                         "(characters are the one exception, owner 11-22)"))
        for n, ids in names.items():
            if n and len(ids) > 1:
                out.append(("WARN", ids[-1], "the name '%s' is used %d times (idx %s)" % (n, len(ids), ", ".join(map(str, ids)))))
        picks = sum(1 for h in hs if h.get("bo3_era_pick"))
        if picks > 300:
            out.append(("WARN", None, "%d BO3 era picks: the BO3 Lua file nears its ~2400 constant limit (memory bo3-lua-constant-limit)" % picks))
        if self.use_lua if lua is None else lua:
            out += self.lua_checks()
        return out

    def lua_checks(self, outs=None):
        """syntax-check every generated BO7 Lua file and run the 4 hero data files together."""
        res = []
        outs = outs or self.outputs(include_bo3=False)
        L = self.lua()
        load = L.eval("function(s, n) local f, e = load(s, n) return e end")
        texts = {}
        for path, text in outs.items():
            if path.endswith(".lua"):
                e = load(text, os.path.basename(path))
                if e is not None:
                    res.append(("ERROR", None, "Lua syntax error in %s: %s" % (os.path.basename(path), e)))
                texts[os.path.basename(path)] = text
        if res:
            return res
        try:
            run = L.eval("""function(a, b, c, d)
                local env = setmetatable({}, {__index = _G}); env._G = env
                for _, s in ipairs({a, b, c, d}) do local f, e = load(s, 'x', 't', env); if not f then error(e) end; f() end
                local H, S, X, B = env.BLACKWING_ALL_HEROES, env.BLACKWING_HERO_SECTIONS, env.BLACKWING_HERO_EXTRAS, env.BLACKWING_HERO_BODIES
                local bad, seen, n = {}, {}, 0
                for i, h in ipairs(H) do
                  n = n + 1
                  if h.idx ~= i - 1 then bad[#bad + 1] = 'place ' .. i .. ' has idx ' .. tostring(h.idx) end
                  local s = S.of(h.name)
                  if type(s) ~= 'number' or s < 1 or s > 9 then bad[#bad + 1] = tostring(h.name) .. ' has no era' end
                end
                for k, v in pairs(X.sig) do if not H[k + 1] then bad[#bad + 1] = 'SIG row for missing hero ' .. k end end
                for k, v in pairs(B) do if not H[k + 1] then bad[#bad + 1] = 'BODIES row for missing hero ' .. k end end
                return n, table.concat(bad, '; ')
            end""")
            g = lambda n: texts.get(n) or read(self.p.L(n))
            n, bad = run(g("blackwing_heroes_data_post.lua"), g("blackwing_hero_sections_data_post.lua"),
                         g("blackwing_hero_extras_data_post.lua"), g("blackwing_hero_bodies_data_post.lua"))
            if bad:
                res.append(("ERROR", None, "BO7 data run: " + bad[:600]))
            elif n != len(self.heroes):
                res.append(("ERROR", None, "BO7 data run found %d heroes, expected %d" % (n, len(self.heroes))))
        except Exception as e:
            res.append(("ERROR", None, "BO7 data run failed: %s" % e))
        return res

    # ---------------- save
    def save(self, log=print, run_zip=True, stamp=None):
        """Back up, write, check, build. Returns dict(ok, written, backup, bo3_notes)."""
        errors = [c for c in self.check() if c[0] == "ERROR"]
        if errors:
            return {"ok": False, "errors": errors, "written": [], "backup": None, "bo3_notes": []}
        img_jobs = self._portrait_jobs()   # gives a hero with no picture name its new bw_face_ name first
        changes = self.pending_changes()
        if not changes and not img_jobs:
            log("nothing changed - nothing written")
            return {"ok": True, "written": [], "backup": None, "bo3_notes": []}
        stamp = stamp or datetime.datetime.now().strftime("%m%d_%H%M")
        bdir = os.path.join(self.p.backups, stamp + "_charmaker")
        k = 2
        while os.path.exists(bdir):
            bdir = os.path.join(self.p.backups, "%s_charmaker_%d" % (stamp, k)); k += 1
        os.makedirs(bdir)
        manifest = []
        targets = [c[0] for c in changes] + [d for _i, d, _s in img_jobs]
        for n, path in enumerate(targets):
            b = None
            if os.path.isfile(path):
                b = os.path.join(bdir, "%02d_%s" % (n, os.path.basename(path)))
                shutil.copy2(path, b)
            manifest.append({"file": path, "backup": b})
        log("backup: %s (%d files)" % (bdir, len(manifest)))
        bad = self.lua_checks()
        if bad:
            return {"ok": False, "errors": bad, "written": [], "backup": bdir, "bo3_notes": []}
        written = []
        for path, _old, new in changes:
            write(path, new)
            written.append(path)
        for idx, dst, src in img_jobs:
            make_portrait(src, dst)
            written.append(dst)
        for m in manifest:
            m["written_sha"] = file_sha(m["file"])
        write(os.path.join(bdir, "manifest.json"), json.dumps({"made": stamp, "tool": "character_maker", "files": manifest}, indent=1))
        for p in written:
            log("wrote " + p)
        # check again what is on disk now
        bad = self.lua_checks({p: read(p) for p in written if p.endswith(".lua") and not p.startswith(self.p.bo3)} or None)
        if bad:
            log("CHECK FAILED after writing - restoring the backup")
            self.restore(bdir, log)
            return {"ok": False, "errors": bad, "written": [], "backup": bdir, "bo3_notes": []}
        log("lupa: every BO7 hero Lua file loads, %d heroes, every hero in one era" % len(self.heroes))
        notes = self.bo3_notes(written)
        faces_for_ops = self._operator_faces()
        if any(dst for _i, dst, _s in img_jobs if os.path.splitext(os.path.basename(dst))[0][8:] in faces_for_ops):
            notes.append("A BO7 OPERATOR portrait hero got a new picture: press 'Rebuild operator portraits', then (game "
                         "closed) run <portraits>\\install.ps1")
        self.bo3_pending.clear()
        self.portrait_pending.clear()
        for h in self.heroes:
            h.pop("new", None)
        if run_zip and os.path.isfile(self.p.drive_zip) and any(not p.startswith(self.p.bo3) and p != self.p.json for p in written):
            log("building the Drive zip (py -3 %s) ..." % self.p.drive_zip)
            try:
                r = subprocess.run(["py", "-3", self.p.drive_zip], capture_output=True, text=True, timeout=900,
                                   creationflags=NOFLAGS, errors="replace")
                log(("Drive zip: " + (r.stdout or "").strip() + " " + (r.stderr or "").strip()[-400:]).strip())
            except Exception as e:
                log("Drive zip FAILED: %s" % e)
        return {"ok": True, "written": written, "backup": bdir, "bo3_notes": notes}

    def _operator_faces(self):
        try:
            src = read(self.p.build_portraits)
            m = re.search(r"^FACE = (\{.*?\n\})", src, re.S | re.M)
            import ast
            return set(ast.literal_eval(m.group(1)).values())
        except Exception:
            return set()

    def _portrait_jobs(self):
        jobs = []
        used = {h["row"].get("img") for h in self.heroes}
        for idx, src in sorted(self.portrait_pending.items()):
            h = self.hero(idx)
            if not h:
                continue
            if in_folder(src, self.p.images) and src.lower().endswith(".png"):
                # a picture that is already in the game's images folder (e.g. a bw_face_ render nobody used yet):
                # point the hero at it, no copy (a copy would only make a second file of the same picture)
                h["row"]["img"] = os.path.splitext(os.path.basename(src))[0]
                used.add(h["row"]["img"])
                continue
            img = h["row"].get("img") or ""
            if not img:
                base = "bw_face_" + (re.sub(r"[^a-z0-9]+", "_", str(h["row"].get("name", "")).lower()).strip("_") or "hero%d" % idx)
                img, k = base, 2
                while img in used or os.path.isfile(os.path.join(self.p.images, img + ".png")):
                    img = "%s_%d" % (base, k); k += 1
                h["row"]["img"] = img
                used.add(img)
            jobs.append((idx, os.path.join(self.p.images, img + ".png"), src))
        return jobs

    def bo3_notes(self, written):
        notes = []
        if self.p.bo3_sections in written:
            notes.append("BO3 era picks changed (companion_mod ui outbreak_char_sections.lua): rebuild the MENU MOD in Mod Tools.")
        if self.p.bo3_sig in written:
            notes.append("BO3 signature perks changed (sheets/signature_perks.json): run tools/gen_signature_perks.py, "
                         "then rebuild the MENU MOD (outbreak_any_sigperks_data.gsc). Note: BO3 keys perks by the name "
                         "without '(...)', so every version of that character shares it.")
        bo7_only = []
        for h in self.heroes:
            if h.get("bo3_id") is None and h["idx"] > 0:
                bo7_only.append(h["row"].get("name"))
        if bo7_only:
            notes.append("%d heroes have no BO3 row (BO7 only; a BO3 character needs a built model first): %s"
                         % (len(bo7_only), ", ".join(bo7_only[:8]) + (" ..." if len(bo7_only) > 8 else "")))
        return notes

    def restore(self, bdir, log=print):
        man = load_json(os.path.join(bdir, "manifest.json"))
        done = skipped = 0
        for m in man["files"]:
            f = m["file"]
            if m.get("written_sha") and os.path.isfile(f) and file_sha(f) != m["written_sha"]:
                log("NOT restored (changed since that save): " + f)
                skipped += 1
                continue
            if m["backup"]:
                shutil.copy2(m["backup"], f)
            elif os.path.isfile(f):
                os.remove(f)
            done += 1
        log("restored %d files from %s (%d skipped)" % (done, bdir, skipped))
        return done, skipped

    def last_backup(self):
        try:
            ds = [d for d in os.listdir(self.p.backups) if "_charmaker" in d and
                  os.path.isfile(os.path.join(self.p.backups, d, "manifest.json"))]
        except OSError:
            return None
        if not ds:
            return None
        ds.sort(key=lambda d: os.path.getmtime(os.path.join(self.p.backups, d, "manifest.json")))
        return os.path.join(self.p.backups, ds[-1])

    # ---------------- export
    def export_rows(self):
        rows = []
        for h in sorted(self.heroes, key=lambda h: h["idx"]):
            r, s = h["row"], h.get("sig") or ["", "", "", "", ""]
            b = self.bo3_info(h) or {}
            gives = self.sig_gives(h.get("sig"))
            rows.append({
                "idx": h["idx"], "name": r.get("name", ""), "short name": r.get("cap", ""),
                "era": ERA_NAMES[self.era_of(h) - 1] if h["idx"] else "RANDOM",
                "era picked by owner": "yes" if h.get("era_pick") else "",
                "side": r.get("side", ""), "source game": source_game(h),
                "signature perk": s[1], "perk does": s[4], "BO7 perk given": ("%s Lv.%d" % gives) if gives else "",
                "outfits": "; ".join(h.get("outfits") or []),
                "hero assault kit": KIT_NAMES[self.kit_of(h) - 1] + ("" if r.get("kit") else " (auto)"),
                "voice pack": voice_label(self, h.get("voice")),
                "BO7 body (look-alike)": h.get("body") or "", "portrait": r.get("img", "") or FALLBACK_IMG + " (fallback)",
                "BO3 row": b.get("id", ""), "BO3 body": b.get("body", ""),
                "BO3 bones": "" if not b else (b["total"] if b.get("total") is not None else
                                               ("stock slot" if b.get("kind") == "slot" and not b.get("counted") else "not counted")),
            })
        return rows

    def export(self, folder=None):
        folder = folder or self.p.data_dir
        os.makedirs(folder, exist_ok=True)
        rows = self.export_rows()
        cols = list(rows[0].keys())
        cp = os.path.join(folder, "characters_list.csv")
        with open(cp, "w", encoding="utf-8-sig", newline="") as f:
            w = csv.DictWriter(f, fieldnames=cols)
            w.writeheader()
            w.writerows(rows)
        mp = os.path.join(folder, "characters_list.md")
        keep = ["idx", "name", "era", "side", "source game", "signature perk", "hero assault kit", "voice pack", "BO3 bones"]
        md = ["# Blackwing characters (%d)" % (len(rows) - 1), "",
              "Made by the Character Maker on %s." % datetime.datetime.now().strftime("%Y-%m-%d %H:%M"), "",
              "| " + " | ".join(keep) + " |", "|" + "---|" * len(keep)]
        for r in rows:
            md.append("| " + " | ".join(str(r[k]).replace("|", "/") for k in keep) + " |")
        write(mp, "\n".join(md) + "\n")
        return cp, mp


# ------------------------------------------------------------------ helpers
def load_json(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def file_sha(path):
    with open(path, "rb") as f:
        return hashlib.sha1(f.read()).hexdigest()


def base_name(shown):
    return re.sub(r"\s*\(.*\)\s*$", "", str(shown)).strip()


def clean_num(v):
    v = float(v)
    return int(v) if v == int(v) else round(v, 4)


def bo3_num(v):
    if float(v) == int(v):
        return str(int(v))
    return ("%.3f" % v).rstrip("0")


def sig_words(kind, v):
    factor, w = SIG_KINDS[kind]
    v = float(v)
    if kind == "ammo_kill":
        w = "every kill puts {v} round back in your magazine" if v == 1 else "every kill puts {v} rounds back in your magazine"
    p = int(round(abs(v - 1) * 100)) if factor else 0
    return w.format(p=p, v=bo3_num(v))


def short_cap(name):
    name = str(name).upper()
    return name if len(name) <= 13 else name[:12].rstrip() + "."


SW_HINTS = ["SKYWALKER", "VADER", "JEDI", "SITH", "TROOPER", "DROID", "WOOKIEE", "CLONE", "REBEL", "IMPERIAL", "MANDALORIAN",
            "(2005)", "(2017)", "(2004)", "BATTLEFRONT", "SWTOR", "KOTOR", "LEGO STAR WARS", "STAR WARS"]


def star_wars_words(name):
    up = str(name).upper()
    return any(w in up for w in SW_HINTS)


def source_game(h):
    r = h["row"]
    m = re.search(r"\(([^()]*)\)\s*$", str(r.get("name", "")))
    tag = m.group(1) if m else ""
    if tag and (re.search(r"\d{4}", tag) or tag.isupper() and len(tag) > 3 and tag not in ("PRIMIS", "ULTIMIS", "SHADOWS", "FEMALE")):
        return tag
    src = r.get("source", "")
    if src and len(src) < 40:
        return src
    if "LEGO" in str(r.get("name", "")).upper():
        return "LEGO Star Wars"
    return src[:40] if src else ""


def voice_label(model, op):
    if not op:
        return ""
    v = model.voice_packs.get(op, {})
    return "%s (%s%s)" % (op, v.get("hero_display", "?"), ", BO7 " + v["op_name"] if v.get("op_name") else "")


def in_folder(path, folder):
    """True when path is a file directly inside folder"""
    try:
        return os.path.normcase(os.path.abspath(os.path.dirname(path))) == os.path.normcase(os.path.abspath(folder))
    except (TypeError, ValueError):
        return False


def make_portrait(src, dst, size=256):
    """any picture -> 256x256 RGB like our bw_face_* renders (centre square crop, dark backdrop under transparency)."""
    from PIL import Image
    im = Image.open(src)
    im.load()
    im = im.convert("RGBA")
    w, h = im.size
    s = min(w, h)
    left, top = (w - s) // 2, max(0, (h - s) // 4) if h > w else (h - s) // 2
    im = im.crop((left, top, left + s, top + s)).resize((size, size), Image.LANCZOS)
    bg = Image.new("RGBA", (size, size), (20, 22, 28, 255))
    bg.alpha_composite(im)
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    bg.convert("RGB").save(dst, "PNG")


def rebuild_operator_portraits(paths=None):
    p = paths or Paths()
    r = subprocess.run(["py", "-3.12", "-I", p.build_portraits], capture_output=True, text=True, timeout=600,
                       creationflags=NOFLAGS, errors="replace")
    return r.returncode, (r.stdout or "") + (r.stderr or "")


def main(argv):
    cmd = argv[1] if len(argv) > 1 else "check"
    m = Model()
    for s in m.messages:
        print(s)
    if cmd == "check":
        res = m.check()
        for lv, idx, t in res:
            if lv != "INFO":
                print("%-5s %4s %s" % (lv, "" if idx is None else idx, t))
        print("%d errors, %d warnings, %d notes" % tuple(sum(1 for c in res if c[0] == k) for k in ("ERROR", "WARN", "INFO")))
        return 1 if any(c[0] == "ERROR" for c in res) else 0
    if cmd == "export":
        print(*m.export(), sep="\n")
        return 0
    if cmd == "save":
        r = m.save(run_zip="--no-zip" not in argv)
        print(json.dumps({k: v for k, v in r.items() if k != "errors"}, indent=1))
        for e in r.get("errors", []):
            print(e)
        return 0 if r["ok"] else 1
    print(__doc__)
    return 2


if __name__ == "__main__":
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    sys.exit(main(sys.argv))
