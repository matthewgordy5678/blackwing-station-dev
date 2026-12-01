"""Blackwing CHARACTER MAKER - roster, validation, voice coverage, sound budget, batch fixes, contact sheet (12-01).

READ ONLY toward the game: nothing here writes into cod25\\kronos\\mods or Assets\\Audio. Fixes change the heroes in a
character_maker_core.Model in memory (the window wraps them in its undo; SAVE & BUILD writes them as before).

What it adds on top of character_maker_core.Model:
  Roster(model).rows()            one row per character: look (BO7 operator skin / stand-in body / stock), the ZM maps
                                  the look loads on, picture, voice pack (unique lines vs slots, heard or not, from its own
                                  game or not), outfits, and every problem with a fix code
  Roster.summary()                counts + the most common problems (what 'validate' prints)
  Roster.apply_fix(h, code)       one click-to-fix (pic_sibling, skin_auto, body_auto, body_mapsafe, outfits_bo3, cap_short)
  Roster.batch(code)              the same fix for every character that has that problem -> [(hero, what changed)]
  Roster.voice_coverage(op)       per BO7 voice event of a pack: real line / repeat of a line used before / empty
                                  (= BO7's own operator line plays), per event group totals
  Roster.pack_budget(op)          sound_budget.scan + check: what installing (or re-installing) that pack costs and the
                                  SAFE / RISKY / WILL CRASH verdict. Call it (or budget_gate) before ANY pack write.
  Roster.export(folder)           roster.csv + roster.md + roster_problems.csv
  contact_sheet(roster, folder)   PNG pages: every character's picture, name and a status strip

CLI (py -3.12 -I character_roster.py ...):
  validate [--json] [--top N]     the roster check, summary + top problems (exit 1 when there is an ERROR)
  export [folder]                 roster.csv / roster.md / roster_problems.csv (default data\\characters)
  sheet [folder]                  contact sheet pages (default %LOCALAPPDATA%\\BlackwingCharacterMaker\\contact_sheet)
  voice <op or hero number>       voice coverage table of one pack
  budget <op>                     sound budget of one pack
"""
import collections, csv, datetime, functools, hashlib, json, os, re, sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
import character_maker_core as C  # noqa: E402

# our own maps -> the BO7 map they are built on (see match_heroes_to_bo7_skins.CREATURE_BODY note)
OUR_MAPS = {"zm_sat_ruby": "Blackwing", "zm_sat_hornet": "Mustafar", "zm_sat_firefly": "Harvest Feast"}
ALL = "ALL"
LEVELS = ["ERROR", "WARN", "TODO", "INFO"]

# source tag in a character name -> line-id pattern of voice lines from that game (bo3_hero_vo_lines.json ids)
GAME_LINES = [
    (r"BATTLEFRONT II 2017|^2017$", r"^v_bf2_|_bf2_|_bf17_"),
    (r"BATTLEFRONT II 2005|^2005$", r"_bf05_|_bf2005_"),
    (r"^2004$", r"_bf04_|_bf1_"),
    (r"EMPIRE AT WAR|FORCES OF CORRUPTION", r"_eaw_|_foc_"),
    (r"^KOTOR II$", r"_k2_"),
    (r"^KOTOR$", r"_k1_"),
    (r"SWTOR", r"_swtor_"),
    (r"REPUBLIC HEROES", r"_rh_"),
    (r"JEDI ACADEMY", r"_jka_"),
    (r"JEDI OUTCAST", r"_jko_"),
    (r"MYSTERIES OF THE SITH", r"_mots_"),
    (r"DARK FORCES", r"_df"),
    (r"FORCE UNLEASHED II", r"_tfu2_"),
    (r"FORCE UNLEASHED", r"_tfu1?_"),
    (r"BOUNTY HUNTER", r"_bh_"),
    (r"REPUBLIC COMMANDO", r"_rc_"),
]
LOCK_WORDS = re.compile(r"lock|battlepass|battle_pass|\bbp\b|calendar|unlock_|season_only|tier", re.I)

FIX_LABEL = {
    "pic_sibling": "use the picture of the same character's other version",
    "skin_auto": "pick a BO7 operator skin (same rules as match_heroes_to_bo7_skins.py)",
    "body_auto": "pick the closest stand-in body (match_heroes_to_bo7_bodies.py scoring)",
    "body_mapsafe": "swap the stand-in body for the closest one that loads on EVERY Zombies map",
    "outfits_bo3": "copy the BO3 outfit names into the BO7 outfit list",
    "cap_short": "shorten the caption to 13 letters",
}


def norm(s):
    return re.sub(r"[^A-Z0-9]+", " ", str(s or "").upper()).strip()


@functools.lru_cache(maxsize=None)
def person(name):
    """'LUKE SKYWALKER (BATTLEFRONT II 2017)' -> 'LUKE SKYWALKER'; 'JADEN KORR, FEMALE (..)' -> 'JADEN KORR'"""
    b = C.base_name(name)
    b = re.sub(r",\s*(FEMALE|MALE|NO HAT).*$", "", b, flags=re.I)
    return norm(b)


def tag_of(name):
    m = re.search(r"\(([^()]*)\)\s*$", str(name or ""))
    return m.group(1).upper().strip() if m else ""


def own_game_pattern(name):
    t = tag_of(name)
    if not t:
        return None
    for tag_re, line_re in GAME_LINES:
        if re.search(tag_re, t):
            return line_re
    return None


# ------------------------------------------------------------------ voice data (read only)
class VoiceData:
    def __init__(self, model):
        p = model.p
        self.packs_dir = p.voices
        self.data = os.path.join(p.proto, "data")
        try:
            import sound_budget as SB
            self.audio = SB.audio_dir()
        except Exception:  # noqa: BLE001
            self.audio = os.path.join(p.kronos, "Assets", "Audio")
        self.packs, self.op_slots, self.op_name, self.selectable = {}, {}, {}, {}
        self.lines = {}
        self.messages = []
        try:
            sd = C.load_json(os.path.join(self.data, "bo7_vo_slots_real.json"))
            sel = sd.get("selectable_operators", {})
            for o in sd.get("operators", []):
                seen, slots = set(), []
                for conv, ev in o.get("events", {}).items():
                    a = ev.get("alias_hash")
                    if a in seen:
                        continue
                    seen.add(a)
                    zm = any(z.startswith(("eng_ingame_zm", "eng_zm_")) for z in ev.get("zones", []))
                    slots.append({"alias": a, "conv": conv, "group": ev.get("group", "other"), "zm": zm})
                slots.sort(key=lambda s: (not s["zm"], s["group"], s["conv"]))
                self.op_slots[o["op"]] = slots
                self.op_name[o["op"]] = o.get("name") or sel.get(o["op"], "")
                self.selectable[o["op"]] = bool(o.get("selectable_in_install"))
        except (OSError, ValueError, KeyError) as e:
            self.messages.append("voice slots not read (%s)" % e)
        try:
            self.lines = C.load_json(os.path.join(self.data, "bo3_hero_vo_lines.json")).get("heroes", {})
        except (OSError, ValueError):
            pass
        try:
            for op in sorted(os.listdir(self.packs_dir)):
                j = os.path.join(self.packs_dir, op, "pack.json")
                if os.path.isfile(j):
                    self.packs[op] = C.load_json(j)
        except OSError as e:
            self.messages.append("voice packs not read (%s)" % e)
        self.by_person = {}       # person name -> voice hero key (bo3_hero_vo_lines)
        for k, h in self.lines.items():
            self.by_person.setdefault(person(h.get("display", k)), k)
        for op, pk in self.packs.items():
            if pk.get("hero"):
                self.by_person.setdefault(person(pk.get("hero_display", pk["hero"])), pk["hero"])
        self.pack_of_hero = {pk.get("hero"): op for op, pk in self.packs.items() if pk.get("hero")}
        self._cov = {}
        self._inst = {}

    def voice_key_for(self, name):
        p = person(name)
        if p in self.by_person:
            return self.by_person[p]
        for k_p, k in self.by_person.items():     # 'CHEWBACCA' vs 'CHEWBACCA WOOKIEE ROARS', 'EMPEROR PALPATINE' ...
            if k_p and (p.startswith(k_p + " ") or k_p.startswith(p + " ")):
                return k
        return None

    def pack_folder(self, op):
        pk = self.packs.get(op) or {}
        return os.path.join(self.packs_dir, op, pk.get("folder") or "")

    def installed_dir(self, op):
        pk = self.packs.get(op) or {}
        return os.path.join(self.audio, pk["folder"]) if pk.get("folder") else None

    def install_state(self, op):
        """'installed' / 'installed (differs from the built pack)' / 'not installed' (sha of every file, cached)"""
        if op in self._inst:
            return self._inst[op]
        d = self.installed_dir(op)
        st = "not installed"
        if d and os.path.isdir(d):
            st = "installed"
            built = self.pack_folder(op)
            try:
                a = {f: _sha_file(os.path.join(d, f)) for f in os.listdir(d) if f.lower().endswith(".ogg")}
                b = {f: _sha_file(os.path.join(built, f)) for f in os.listdir(built) if f.lower().endswith(".ogg")}
                if a != b:
                    st = "installed (differs from the built pack)"
            except OSError:
                pass
        self._inst[op] = st
        return st

    def coverage(self, op):
        if op in self._cov:
            return self._cov[op]
        pk = self.packs.get(op) or {}
        files = pk.get("files") or []
        by_alias = {f.get("alias_hash"): f for f in files}
        slots = self.op_slots.get(op) or [{"alias": f.get("alias_hash"), "conv": f.get("bo7_event", ""),
                                           "group": f.get("group", "other"), "zm": True} for f in files]
        uses = collections.Counter(f.get("line_id") for f in files if f.get("line_id"))
        seen, rows = set(), []
        groups = collections.OrderedDict()
        for s in slots:
            f = by_alias.get(s["alias"])
            g = groups.setdefault(s["group"], {"slots": 0, "real": 0, "repeat": 0, "empty": 0})
            g["slots"] += 1
            if not f:
                st, lid, text = "empty", "", "(BO7's own operator line plays)"
            else:
                lid = f.get("line_id") or f.get("file")
                st = "repeat" if lid in seen else "real"
                seen.add(lid)
                text = f.get("text", "")
            g[st] += 1
            rows.append({"alias": s["alias"], "event": (f or {}).get("bo7_event") or s["conv"], "group": s["group"],
                         "zm": s["zm"], "status": st, "line_id": lid, "text": text, "uses": uses.get(lid, 0) if f else 0,
                         "quality": (f or {}).get("quality", "")})
        hero = pk.get("hero")
        c = {"op": op, "op_name": pk.get("op_name") or self.op_name.get(op, ""), "selectable": bool(
            pk.get("selectable_in_install", self.selectable.get(op))), "hero": hero, "hero_display": pk.get("hero_display", hero),
             "folder": pk.get("folder"), "slots": len(slots), "files": len(files), "unique": len(uses),
             "real": sum(g["real"] for g in groups.values()), "repeat": sum(g["repeat"] for g in groups.values()),
             "empty": sum(g["empty"] for g in groups.values()), "groups": groups, "rows": rows,
             "hero_lines": len((self.lines.get(hero) or {}).get("lines", [])), "line_ids": set(uses)}
        self._cov[op] = c
        return c


def _sha_file(p):
    with open(p, "rb") as f:
        return hashlib.sha1(f.read()).hexdigest()


# ------------------------------------------------------------------ maps each stand-in body loads on
def body_map_table(models_lua):
    """body name -> {'ALL'} or set of zm_sat_* maps (from the Forge model pool sections), {} when unknown"""
    try:
        import match_heroes_to_bo7_bodies as mb
        src = open(models_lua, encoding="utf-8", errors="replace").read()
        pool_txt = src.split("pool=[==[", 1)[1].split("]==]", 1)[0]
        pool = [l.strip() for l in pool_txt.splitlines() if l.strip()]
        out = collections.defaultdict(set)
        for m in re.finditer(r'\{"([^"]*)","([^"]*)",(\d+),"([0-9a-zA-Z]*)"', src):
            label, mp, ids = m.group(1), m.group(2), m.group(4)
            if label == "Every mode" or label == "Zombies: all maps":
                tag = ALL
            elif label.startswith("Zombies: "):
                tag = mp
            else:
                continue
            for i in range(0, len(ids) - 2, 3):
                n = mb.B62.index(ids[i]) * 3844 + mb.B62.index(ids[i + 1]) * 62 + mb.B62.index(ids[i + 2])
                if n < len(pool):
                    out[pool[n]].add(tag)
        return {k: ({ALL} if ALL in v else v) for k, v in out.items()}
    except Exception:  # noqa: BLE001
        return {}


def maps_text(maps):
    if not maps:
        return "?"
    if ALL in maps:
        return "all ZM maps"
    return ", ".join(OUR_MAPS.get(m, m.replace("zm_sat_", "")) for m in sorted(maps))


# ------------------------------------------------------------------ the roster
class Roster:
    def __init__(self, model=None, log=None):
        self.m = model or C.Model(use_lua=False)
        self.log = log or (lambda s: None)
        self.voice = VoiceData(self.m)
        self.maps = body_map_table(self.m.p.models_lua)
        try:
            self.images = {os.path.splitext(f)[0]: os.path.join(self.m.p.images, f)
                           for f in os.listdir(self.m.p.images) if f.lower().endswith(".png")}
        except OSError:
            self.images = {}
        self._pic_size = {}
        self._budget_base = None

    # ---------------- small lookups
    def pic_size(self, img):
        if img in self._pic_size:
            return self._pic_size[img]
        sz = None
        p = self.images.get(img)
        if p:
            try:
                from PIL import Image
                with Image.open(p) as im:
                    sz = im.size
            except Exception:  # noqa: BLE001
                sz = (0, 0)
        self._pic_size[img] = sz
        return sz

    def siblings(self, h):
        """other versions of the same person (LUKE SKYWALKER / LUKE SKYWALKER (2005) / ...)"""
        p = person(h["row"].get("name"))
        return [o for o in self.m.heroes if o is not h and o["idx"] and person(o["row"].get("name")) == p]

    def look(self, h):
        r = h["row"]
        if r.get("bo7_skin"):
            return "skin"
        if h.get("body"):
            return "body"
        return "stock"

    def hero_maps(self, h):
        """the ZM maps this character's look loads on: a BO7 operator skin works everywhere (route A)"""
        if h["row"].get("bo7_skin"):
            return {ALL}
        if h.get("body"):
            return self.maps.get(h["body"], set())
        return {ALL}   # stock operator

    def voice_info(self, h):
        v = self.voice
        op = h.get("voice")
        key = v.voice_key_for(h["row"].get("name"))
        out = {"op": op, "key": key, "kind": "none", "sibling": None, "cov": None, "own_pct": None}
        if op and op in v.packs:
            cov = v.coverage(op)
            out.update(kind="own pack", cov=cov, installed=v.install_state(op))
            pat = own_game_pattern(h["row"].get("name"))
            if pat and cov["line_ids"]:
                own = sum(1 for lid in cov["line_ids"] if re.search(pat, str(lid)))
                out["own_pct"] = round(100.0 * own / len(cov["line_ids"]))
            return out
        if op:
            out["kind"] = "pack missing"
            return out
        if key and key in v.pack_of_hero:
            sib_op = v.pack_of_hero[key]
            sib = next((o for o in self.m.heroes if o.get("voice") == sib_op), None)
            out.update(kind="sibling pack", sibling=sib, op_sib=sib_op)
            return out
        if key and (v.lines.get(key) or {}).get("lines"):
            out["kind"] = "lines, no pack"
            return out
        return out

    # ---------------- problems
    def problems(self, h, core=None):
        """[(level, code, text, fix or None)]"""
        out = []
        r, idx = h["row"], h["idx"]
        if idx == 0:
            return out
        for lv, i, t in core if core is not None else []:
            if i == idx and lv in ("ERROR", "WARN") and not t.startswith(("no portrait picture", "no BO7 look-alike body")):
                out.append((lv, "check", t, None))
        img = r.get("img") or ""
        sib_pic = next((o for o in self.siblings(h) if (o["row"].get("img") or "") in self.images), None)
        pic_fix = "pic_sibling" if sib_pic else None
        if idx in self.m.portrait_pending:
            pass
        elif not img:
            out.append(("WARN", "no_picture", "no picture: the menu shows the fallback %s" % C.FALLBACK_IMG
                        + (" (the %s version has one)" % sib_pic["row"].get("name") if sib_pic else ""), pic_fix))
        elif img not in self.images:
            out.append(("ERROR", "picture_missing", "picture %s.png is not in mods\\blackwing_menu\\images" % img, pic_fix))
        else:
            sz = self.pic_size(img)
            if sz and (sz[0] != sz[1] or sz[0] < 128):
                out.append(("INFO", "picture_shape", "picture is %dx%d (the menu tile is square, 256 looks best)" % sz, None))
        sk, body = r.get("bo7_skin"), h.get("body")
        if not sk and not body:
            out.append(("WARN", "no_look", "no BO7 skin and no stand-in body: plays as the stock operator", "body_auto"))
        elif not sk:
            g = self.skin_guess(h)
            if g:
                out.append(("WARN", "no_skin", "no BO7 operator skin (first person, own head + arms): stand-in body only; "
                                               "suggested %s" % g, "skin_auto"))
            else:
                out.append(("INFO", "no_skin", "no BO7 operator skin fits (creature): stand-in body only", None))
        if body:
            bm = self.maps.get(body)
            if self.maps and bm is not None and ALL not in bm:
                if not sk:
                    out.append(("WARN", "body_one_map", "its look (body %s) loads only on %s: on other maps it plays as the "
                                                        "stock operator" % (body, maps_text(bm)), "body_mapsafe"))
                else:
                    out.append(("INFO", "fallback_one_map", "fallback body %s loads only on %s (used when the game refuses "
                                                            "the skin)" % (body, maps_text(bm)), "body_mapsafe"))
            elif self.maps and bm is None and body in self.m.bodies_known:
                out.append(("INFO", "body_maps_unknown", "body %s is not in any Zombies section of the model pool" % body,
                            "body_mapsafe"))
        # upgrade #3: look-confidence flags (Route B score + known bad matches).
        # body_one_map above already covers the single-map case; these are the new ones.
        # No auto-fix for zombie_body / headless_body / low_confidence: re-picking with the
        # same scoring can return another zombie body, so the owner picks (or the skin covers it).
        try:
            lc = self.m.look_confidence(h, self.maps)
        except Exception:  # noqa: BLE001
            lc = None
        if lc:
            for lv, code, text in lc["flags"]:
                if code in ("zombie_body", "headless_body", "low_confidence",
                            "body_not_in_zm", "body_no_maps"):
                    out.append((lv, code, text,
                                "body_mapsafe" if code in ("body_not_in_zm", "body_no_maps") else None))
        cap = str(r.get("cap", ""))
        if len(cap) > 13:
            out.append(("WARN", "cap_long", "short name '%s' is %d letters (13 fit under the tile)" % (cap, len(cap)), "cap_short"))
        b = self.m.bo3_info(h)
        if b and b["outfits"]:
            have = {str(o).upper() for o in (h.get("outfits") or [])}
            miss = [o["name"] for o in b["outfits"] if str(o["name"]).upper() not in have]
            if miss:
                out.append(("WARN", "outfits_missing", "BO3 has %d outfits the BO7 list lacks: %s" % (
                    len(miss), ", ".join(miss[:5])), "outfits_bo3"))
        for k in r:
            if LOCK_WORDS.search(k):
                out.append(("ERROR", "locked", "row field '%s' looks like a lock (owner: nothing behind battle pass or "
                                                "calendar)" % k, None))
        vi = self.voice_info(h)
        if vi["kind"] == "pack missing":
            out.append(("ERROR", "voice_pack_missing", "voice pack %s is set but there is no built pack %s\\%s" % (
                vi["op"], self.voice.packs_dir, vi["op"]), None))
        elif vi["kind"] == "own pack":
            cov = vi["cov"]
            if not cov["selectable"]:
                out.append(("WARN", "voice_unheard", "voice pack on BO7 operator %s%s, which this install cannot pick: "
                                                     "the lines never play" % (vi["op"], " (%s)" % cov["op_name"] if cov["op_name"] else ""), None))
            elif vi.get("installed") == "not installed":
                out.append(("INFO", "voice_not_installed", "voice pack %s is built but not installed (sound memory is full: "
                                                           "check the budget first)" % vi["op"], None))
            elif vi.get("installed", "").startswith("installed (differs"):
                out.append(("WARN", "voice_stale", "installed voice files differ from the built pack %s (rebuild or "
                                                   "reinstall, budget first)" % vi["op"], None))
            if cov["unique"] and cov["unique"] < 10:
                out.append(("INFO", "voice_few", "only %d unique lines fill %d voice slots (%d repeats)" % (
                    cov["unique"], cov["files"], cov["repeat"]), None))
            if vi["own_pct"] is not None and vi["own_pct"] < 50:
                out.append(("INFO", "voice_other_game", "only %d%% of its lines come from its own game (%s)" % (
                    vi["own_pct"], tag_of(r.get("name"))), None))
        elif vi["kind"] == "sibling pack":
            out.append(("TODO", "voice_sibling", "no own voice pack; the %s pack (%s) belongs to %s" % (
                vi["key"], vi["op_sib"], vi["sibling"]["row"].get("name") if vi["sibling"] else "?"), None))
        elif vi["kind"] == "lines, no pack":
            out.append(("WARN", "voice_no_pack", "%d voice lines of %s are in the project but no pack is built "
                                                 "(Voice Maker)" % (len(self.voice.lines[vi["key"]]["lines"]), vi["key"]), None))
        else:
            out.append(("TODO", "no_voice", "no voice lines from its own game (%s) in the project yet" % (
                tag_of(r.get("name")) or C.source_game(h) or "source unknown"), None))
        return out

    # ---------------- rows
    def rows(self):
        core = self.m.check(lua=False)
        out = []
        for h in self.m.heroes:
            if h["idx"] == 0:
                continue
            r = h["row"]
            vi = self.voice_info(h)
            cov = vi.get("cov")
            pr = self.problems(h, core)
            try:
                lc = self.m.look_confidence(h, self.maps)
            except Exception:  # noqa: BLE001
                lc = None
            b = self.m.bo3_info(h)
            out.append({
                "idx": h["idx"], "name": r.get("name", ""), "short": r.get("cap", ""),
                "era": C.ERA_NAMES[self.m.era_of(h) - 1], "side": r.get("side", ""), "source": C.source_game(h),
                "look": self.look(h), "skin": r.get("bo7_skin") or "", "body": h.get("body") or "",
                "maps": maps_text(self.hero_maps(h)),
                "fallback maps": maps_text(self.maps.get(h.get("body"), set())) if h.get("body") else "",
                "picture": r.get("img") or "", "picture ok": bool(r.get("img") and r["img"] in self.images),
                "voice": vi["kind"], "voice op": vi.get("op") or vi.get("op_sib") or "",
                "voice heard": bool(cov and cov["selectable"] and vi.get("installed", "").startswith("installed")),
                "voice unique": cov["unique"] if cov else 0, "voice slots": cov["slots"] if cov else 0,
                "voice filled": cov["files"] if cov else 0, "voice repeats": cov["repeat"] if cov else 0,
                "voice empty": cov["empty"] if cov else 0, "own game %": vi["own_pct"] if vi["own_pct"] is not None else "",
                "outfits": len(h.get("outfits") or []), "BO3 outfits": len(b["outfits"]) if b else 0,
                "locked": "no" if not any(p[1] == "locked" for p in pr) else "YES",
                "problems": pr,
                "confidence": lc["score"] if lc and lc["score"] is not None else "",
                "conf band": lc["band"] if lc else "",
                "person": lc["person"] if lc else "",
            })
        return out

    def summary(self, rows=None, top=12):
        rows = rows if rows is not None else self.rows()
        lv = collections.Counter(p[0] for r in rows for p in r["problems"])
        codes = collections.Counter((p[0], p[1]) for r in rows for p in r["problems"])
        ex = {}
        for r in rows:
            for p in r["problems"]:
                ex.setdefault((p[0], p[1]), "%d %s: %s" % (r["idx"], r["name"], p[2]))
        s = {
            "characters": len(rows),
            "look": dict(collections.Counter(r["look"] for r in rows)),
            "on every ZM map": sum(1 for r in rows if r["maps"] == "all ZM maps"),
            "pictures ok": sum(1 for r in rows if r["picture ok"]),
            "voice": dict(collections.Counter(r["voice"] for r in rows)),
            "voice heard in game": sum(1 for r in rows if r["voice heard"]),
            "voice packs": len(self.voice.packs),
            "unique lines in packs": sum(self.voice.coverage(op)["unique"] for op in self.voice.packs),
            "voice slots filled": sum(self.voice.coverage(op)["files"] for op in self.voice.packs),
            "with outfits": sum(1 for r in rows if r["outfits"]),
            "locked": sum(1 for r in rows if r["locked"] != "no"),
            "below 50 confidence": sum(1 for r in rows if r.get("confidence") != "" and r["confidence"] < 50),
            "zombie-body humans": sum(1 for r in rows if any(p[1] == "zombie_body" for p in r["problems"])),
            "headless bodies": sum(1 for r in rows if any(p[1] == "headless_body" for p in r["problems"])),
            "problems": {k: lv.get(k, 0) for k in LEVELS},
            "fixable": sum(1 for r in rows for p in r["problems"] if p[3]),
            "top": [{"level": k[0], "code": k[1], "count": n, "example": ex[k]}
                    for k, n in sorted(codes.items(), key=lambda kv: (LEVELS.index(kv[0][0]), -kv[1]))[:top]],
        }
        return s

    # ---------------- guesses
    def skin_guess(self, h):
        try:
            import match_heroes_to_bo7_skins as MS
        except Exception:  # noqa: BLE001
            return None
        r = h["row"]
        bo3 = self.m.bo3_rows.get(h.get("bo3_id"), {}) if isinstance(getattr(self.m, "bo3_rows", None), dict) else {}
        text = " ".join(str(x) for x in (r.get("desc", ""), r.get("source", ""), bo3.get("role", ""),
                                         bo3.get("credit", ""))).lower()
        want, _why = MS.classify(h, text)
        if want is None:
            return None
        uses = collections.Counter(o["row"].get("bo7_skin") for o in self.m.heroes if o is not h and o["row"].get("bo7_skin"))
        name = str(r.get("name", "")).lower()
        wcol = [c for c, pat in MS.COLOUR_HINT.items() if re.search(pat, name)]
        order = sorted(MS.SKINS)
        for tagset in MS.WANT[want]:
            need = set(x for x in tagset.split() if not x.startswith("!"))
            bad = set(x[1:] for x in tagset.split() if x.startswith("!"))
            cands = [s for s, t in MS.SKINS.items() if need <= t and not (bad & t)]
            if cands:
                return min(cands, key=lambda s: (uses[s] - (2 if any(re.search(MS.SKIN_COLOUR[c], s) for c in wcol) else 0),
                                                 order.index(s)))
        return None

    def body_guess_mapsafe(self, h):
        mbt = getattr(self.m, "_mb", None)
        if not mbt or not self.maps:
            return None, ""
        mb, usable, zm, bcls = mbt
        allowed = [b for b in usable if ALL in self.maps.get(b, set())]
        uses = collections.Counter(o.get("body") for o in self.m.heroes if o is not h and o.get("body"))
        hc = mb.classify_hero(dict(h["row"]))
        best = None
        for b in allowed:
            s, _w = mb.score(hc, bcls[b], b in zm, b)
            s2 = s - mb.REUSE_PENALTY * uses[b]
            if best is None or s2 > best[0]:
                best = (s2, s, b)
        if not best:
            return None, ""
        conf = max(0, min(100, round(100 * best[1] / mb.MAX_RAW)))
        return best[2], str(min(conf, 60) if not hc["explicit"] else conf)

    # ---------------- fixes (pure edits of one hero; the window wraps them in its undo)
    def apply_fix(self, h, code):
        r = h["row"]
        if code == "pic_sibling":
            sib = next((o for o in self.siblings(h) if (o["row"].get("img") or "") in self.images), None)
            if sib and r.get("img") != sib["row"]["img"]:
                r["img"] = sib["row"]["img"]
                return "picture = %s (from %s)" % (r["img"], sib["row"].get("name"))
        elif code == "skin_auto":
            s = self.skin_guess(h)
            if s and r.get("bo7_skin") != s:
                r["bo7_skin"] = s
                return "BO7 skin = " + s
        elif code == "body_auto":
            b, sc = self.m.body_guess(h)
            if b and b != h.get("body"):
                h["body"], h["body_score"] = b, sc
                return "stand-in body = %s (%s)" % (b, sc)
        elif code == "body_mapsafe":
            b, sc = self.body_guess_mapsafe(h)
            if b and b != h.get("body"):
                h["body"], h["body_score"] = b, sc
                return "every-map body = %s (%s)" % (b, sc)
        elif code == "outfits_bo3":
            bi = self.m.bo3_info(h)
            if bi and bi["outfits"]:
                of = list(h.get("outfits") or [])
                have = {o.upper() for o in of}
                add = [str(o["name"]).upper() for o in bi["outfits"] if str(o["name"]).upper() not in have and str(o["name"]).strip()]
                if not of and "DEFAULT" not in [a for a in add]:
                    of = ["DEFAULT"]
                of += [a for a in add if a not in of]
                if of != (h.get("outfits") or []):
                    h["outfits"] = of
                    return "outfits = " + ", ".join(of)
        elif code == "cap_short":
            c = C.short_cap(r.get("cap") or r.get("name", ""))
            if c != r.get("cap"):
                r["cap"] = c
                return "short name = " + c
        return None

    def candidates(self, code):
        core = self.m.check(lua=False)
        return [h for h in self.m.heroes if h["idx"] and any(p[3] == code for p in self.problems(h, core))]

    def batch(self, code, heroes=None, on_change=None):
        """apply one fix to every character that has it as a problem. on_change(h, desc, fn) lets the window wrap each
        edit in its undo; without it the edit is made directly. -> [(hero, desc)]"""
        done = []
        for h in heroes if heroes is not None else self.candidates(code):
            if on_change is not None:
                res = []
                on_change(h, code, lambda hh, res=res: res.append(self.apply_fix(hh, code)))
                d = res[0] if res else None
            else:
                d = self.apply_fix(h, code)
            if d:
                done.append((h, d))
        return done

    # ---------------- voice + budget
    def voice_coverage(self, op):
        return self.voice.coverage(op)

    def budget_scan(self, refresh=False):
        import sound_budget as SB
        if self._budget_base is None or refresh:
            self._budget_base = SB.scan(self.voice.audio, log=None)
        return self._budget_base

    def pack_budget(self, op, base=None):
        """what installing the built pack of op would do to the Kronos sound memory (read only)"""
        import sound_budget as SB
        base = base or self.budget_scan()
        folder = self.voice.pack_folder(op)
        files = SB._list_oggs(folder) if os.path.isdir(folder) else []
        built = built_unique = 0
        seen = set()
        for f in files:
            with open(f, "rb") as fh:
                data = fh.read()
            i = SB.opus_info(f, data)
            if i["error"]:
                continue
            built += i["samples"]
            hsh = hashlib.sha1(data).hexdigest()
            if hsh not in seen:
                seen.add(hsh)
                built_unique += i["samples"]
        pk = self.voice.packs.get(op) or {}
        inst = next((f for f in base["folders"] if f["name"] == pk.get("folder")), None)
        now = base["totals"]["samples"]
        installed = inst["samples"] if inst else 0
        new_total = now - installed + built
        ok, crash = SB._limits()
        r = {"op": op, "folder": folder, "files": len(files), "unique_files": len(seen), "built_samples": built,
             "built_unique_samples": built_unique, "installed_samples": installed, "installed": inst is not None,
             "current_total": now, "new_total": new_total, "delta": new_total - now, "headroom_after": ok - new_total,
             "verdict": SB.verdict_for(new_total), "verdict_now": SB.verdict_for(now), "meter": SB.meter_text({"new_total": new_total}),
             "note": SB.CAL_NOTE, "rate": SB.RATE}
        return r

    def budget_gate(self, op):
        """True only when writing/installing this pack keeps the sound memory SAFE. Every pack write must ask first."""
        return self.pack_budget(op)["verdict"] == "SAFE"

    # ---------------- export
    COLS = ["idx", "name", "short", "era", "side", "source", "look", "skin", "body", "confidence", "conf band", "person",
            "maps", "fallback maps", "picture",
            "picture ok", "voice", "voice op", "voice heard", "voice unique", "voice filled", "voice slots", "voice repeats",
            "voice empty", "own game %", "outfits", "BO3 outfits", "locked"]

    def export(self, folder=None, rows=None):
        folder = folder or self.m.p.data_dir
        os.makedirs(folder, exist_ok=True)
        rows = rows if rows is not None else self.rows()
        cp = os.path.join(folder, "roster.csv")
        with open(cp, "w", encoding="utf-8-sig", newline="") as f:
            w = csv.writer(f)
            w.writerow(self.COLS + ["problems"])
            for r in rows:
                w.writerow([r[c] for c in self.COLS] + ["; ".join("%s %s" % (p[0], p[2]) for p in r["problems"])])
        pp = os.path.join(folder, "roster_problems.csv")
        with open(pp, "w", encoding="utf-8-sig", newline="") as f:
            w = csv.writer(f)
            w.writerow(["idx", "name", "level", "code", "problem", "fix"])
            for r in rows:
                for p in r["problems"]:
                    w.writerow([r["idx"], r["name"], p[0], p[1], p[2], FIX_LABEL.get(p[3], "")])
        s = self.summary(rows)
        md = ["# Blackwing roster (%d characters)" % s["characters"], "",
              "Made by the Character Maker (character_roster.py) on %s." % datetime.datetime.now().strftime("%Y-%m-%d %H:%M"), "",
              "- look: %s; on every Zombies map: %d" % (", ".join("%s %d" % kv for kv in s["look"].items()), s["on every ZM map"]),
              "- look confidence: %d below 50; %d human heroes in zombie bodies; %d headless bodies" % (
                  s["below 50 confidence"], s["zombie-body humans"], s["headless bodies"]),
              "- pictures: %d ok" % s["pictures ok"],
              "- voice: %s; heard in game: %d; %d packs, %d unique lines in %d filled slots" % (
                  ", ".join("%s %d" % kv for kv in s["voice"].items()), s["voice heard in game"], s["voice packs"],
                  s["unique lines in packs"], s["voice slots filled"]),
              "- outfits: %d characters with outfits; locked: %d" % (s["with outfits"], s["locked"]),
              "- problems: %s (%d fixable with a click)" % (", ".join("%s %d" % kv for kv in s["problems"].items()), s["fixable"]),
              "", "| # | name | look | maps | picture | voice | unique/slots | outfits | problems |", "|---|---|---|---|---|---|---|---|---|"]
        for r in rows:
            v = r["voice"] + (" " + r["voice op"] if r["voice op"] else "")
            md.append("| %d | %s | %s | %s | %s | %s | %s | %d | %s |" % (
                r["idx"], r["name"].replace("|", "/"), r["look"], r["maps"], "yes" if r["picture ok"] else "NO", v,
                "%d/%d" % (r["voice unique"], r["voice slots"]) if r["voice slots"] else "", r["outfits"],
                "; ".join("%s %s" % (p[0], p[1]) for p in r["problems"] if p[0] != "INFO") or "-"))
        mp = os.path.join(folder, "roster.md")
        C.write(mp, "\n".join(md) + "\n")
        return cp, mp, pp


# ------------------------------------------------------------------ contact sheet
def default_sheet_dir():
    return os.path.join(os.environ.get("LOCALAPPDATA") or os.environ.get("TEMP") or HERE, "BlackwingCharacterMaker",
                        "contact_sheet")


def contact_sheet(roster, folder=None, rows=None, cols=12, per_page=120, tile=112, log=None):
    """PNG pages of every character: picture, number + name, status strip (red error, amber warn, green ok) and the
    letters S skin / B body only / V voice heard / v voice not heard / O outfits. -> list of page paths"""
    from PIL import Image, ImageDraw, ImageFont
    folder = folder or default_sheet_dir()
    os.makedirs(folder, exist_ok=True)
    for f in os.listdir(folder):
        if f.startswith("contact_sheet_") and f.endswith(".png"):
            try:
                os.remove(os.path.join(folder, f))
            except OSError:
                pass
    rows = rows if rows is not None else roster.rows()
    try:
        font = ImageFont.truetype("segoeui.ttf", 11)
        bold = ImageFont.truetype("segoeuib.ttf", 12)
        big = ImageFont.truetype("segoeuib.ttf", 18)
    except OSError:
        font = bold = big = ImageFont.load_default()
    fb = os.path.join(roster.m.p.images, C.FALLBACK_IMG + ".png")
    cw, ch = tile + 8, tile + 46
    pages = []
    n_pages = (len(rows) + per_page - 1) // per_page
    for pg in range(n_pages):
        chunk = rows[pg * per_page:(pg + 1) * per_page]
        nrows = (len(chunk) + cols - 1) // cols
        im = Image.new("RGB", (cols * cw + 8, nrows * ch + 44), (20, 22, 28))
        d = ImageDraw.Draw(im)
        d.text((10, 8), "Blackwing characters %d-%d of %d   (page %d/%d)   S skin  B body only  V voice heard  v voice not "
                        "heard  O outfits   strip: red error / amber warning / green ok" % (
                            chunk[0]["idx"], chunk[-1]["idx"], len(rows), pg + 1, n_pages), fill=(242, 244, 248), font=big)
        for k, r in enumerate(chunk):
            x, y = 8 + (k % cols) * cw, 40 + (k // cols) * ch
            p = roster.images.get(r["picture"]) or (fb if os.path.isfile(fb) else None)
            try:
                if p:
                    t = Image.open(p).convert("RGB")
                    w0, h0 = t.size
                    s0 = min(w0, h0)
                    t = t.crop(((w0 - s0) // 2, (h0 - s0) // 2, (w0 - s0) // 2 + s0, (h0 - s0) // 2 + s0)).resize((tile, tile))
                    if not r["picture ok"]:
                        t = Image.blend(t, Image.new("RGB", t.size, (60, 0, 0)), 0.45)
                    im.paste(t, (x, y))
            except Exception:  # noqa: BLE001
                d.rectangle((x, y, x + tile, y + tile), fill=(60, 0, 0))
            lvls = {p[0] for p in r["problems"]}
            col = (231, 76, 60) if "ERROR" in lvls else ((240, 180, 41) if "WARN" in lvls else (46, 204, 113))
            d.rectangle((x, y + tile, x + tile, y + tile + 4), fill=col)
            flags = ("S" if r["look"] == "skin" else "B" if r["look"] == "body" else "-") + \
                    ("V" if r["voice heard"] else "v" if r["voice"] == "own pack" else "") + ("O" if r["outfits"] else "")
            d.text((x + 2, y + tile + 5), "%d %s" % (r["idx"], flags), fill=(154, 163, 181), font=bold)
            name = r["name"]
            d.text((x + 2, y + tile + 19), name[:17], fill=(242, 244, 248), font=font)
            if len(name) > 17:
                d.text((x + 2, y + tile + 31), name[17:34], fill=(242, 244, 248), font=font)
        out = os.path.join(folder, "contact_sheet_%02d.png" % (pg + 1))
        im.save(out, "PNG", optimize=True)
        pages.append(out)
        if log:
            log("contact sheet page %d/%d: %s" % (pg + 1, n_pages, out))
    return pages


# ------------------------------------------------------------------ CLI
def _print_summary(s):
    print("characters %d | look %s | on every ZM map %d | pictures ok %d" % (
        s["characters"], s["look"], s["on every ZM map"], s["pictures ok"]))
    print("voice %s | heard in game %d | %d packs: %d unique lines in %d filled slots" % (
        s["voice"], s["voice heard in game"], s["voice packs"], s["unique lines in packs"], s["voice slots filled"]))
    print("outfits on %d | locked %d | problems %s | %d fixable by click" % (
        s["with outfits"], s["locked"], s["problems"], s["fixable"]))
    print("top problems:")
    for t in s["top"]:
        print("  %-5s %-20s x%-4d e.g. %s" % (t["level"], t["code"], t["count"], t["example"][:110]))


def main(argv):
    cmd = argv[1] if len(argv) > 1 else "validate"
    ro = Roster()
    if cmd == "validate":
        top = int(argv[argv.index("--top") + 1]) if "--top" in argv else 12
        rows = ro.rows()
        s = ro.summary(rows, top=top)
        if "--json" in argv:
            print(json.dumps(s, indent=1, default=str))
        else:
            _print_summary(s)
        return 1 if s["problems"]["ERROR"] else 0
    if cmd == "export":
        print(*ro.export(argv[2] if len(argv) > 2 else None), sep="\n")
        return 0
    if cmd == "sheet":
        print(*contact_sheet(ro, argv[2] if len(argv) > 2 else None), sep="\n")
        return 0
    if cmd == "voice" and len(argv) > 2:
        op = argv[2]
        if op.isdigit():
            op = (ro.m.hero(int(op)) or {}).get("voice") or ""
        if op not in ro.voice.packs:
            print("no voice pack", op)
            return 2
        c = ro.voice_coverage(op)
        print("%s (%s%s) voices %s: %d slots, %d filled, %d unique lines, %d repeats, %d empty; %s" % (
            op, c["op_name"], "" if c["selectable"] else ", NOT selectable", c["hero_display"], c["slots"], c["files"],
            c["unique"], c["repeat"], c["empty"], ro.voice.install_state(op)))
        for g, v in c["groups"].items():
            print("  %-20s slots %3d  real %3d  repeat %3d  empty %3d" % (g, v["slots"], v["real"], v["repeat"], v["empty"]))
        return 0
    if cmd == "budget" and len(argv) > 2:
        b = ro.pack_budget(argv[2])
        print(json.dumps({k: v for k, v in b.items() if k != "note"}, indent=1))
        return 0
    print(__doc__)
    return 2


if __name__ == "__main__":
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:  # noqa: BLE001
        pass
    sys.exit(main(sys.argv))
