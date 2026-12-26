"""f7_menu_install.py - install the F7 "Our Maps" menu that lists only the installed map.

Background (grounded in the public dev repo, main @ c2f86e7 / 700d62e):
- The F7 menu lives in mods/blackwing_menu/lua/blackwing_menu_post.lua. Its OUR_MAPS
  table (repo main L641-644) is only 3 entries: Blackwing Station (1000000300),
  Mustafar (1000000304), Harvest Feast (1000000308). Picking one calls
  Playlist.DoPlaylistId with that id (L660-666).
- The menu actually running on the PC is NEWER than repo main: tools/map_pick.py
  L29 says the F7 menu's OUR_MAPS has the same 9 maps + order as its KNOWN list,
  and map_import.py's pack gate (L~1990) describes an F7 pick that sets
  geo_<key> 1 for its pick, 0 for the rest, and bw_import_live = its key - code
  that does NOT exist in repo-main blackwing_menu_post.lua at all. That newer
  menu is STAGED on the PC at D:\\zm_bo7_staging\\lua_v2\\blackwing_menu_post.lua
  (install_maps_v2.ps1 copies that folder over the live menu Lua) and was never
  installed over the live menu, so F7 today still shows every map (11 per
  today's finding) and picking one that is not installed does nothing.
- The staged file lives ONLY on the PC (D:\\zm_bo7_staging\\lua_v2); it is not
  in the public repo, so this tool cannot read it from here. It runs ON the PC,
  where both files exist, and it FILTERS the staged table down to the packs in
  the installed bundle instead of inventing playlist ids: a playlist id for a
  pack that is not in the repo (Naboo, Tantive, the Giant variants, Harvest
  Castle) cannot be guessed, and the staged file already has one per entry.

What it does (never edits the staged file in place, never touches the repo):
  list      installed bundle packs, current pick, live + staged menu entries
  check     live menu vs staged menu vs installed bundle: dead picks (a menu
            entry with no pack in the installed bundle), bundle packs with no
            menu entry, and whether the live file carries the installed-only
            marker. Exit 0 = live lists exactly the installed maps, 1 = problems,
            2 = cannot tell (no bundle / unparsable menu).
  generate  write a new menu file (default: <staging>\\lua_v2\\
            blackwing_menu_post.installed-only.lua) whose OUR_MAPS is the
            staged table filtered to the installed bundle's packs, in KNOWN
            order first. The staged file's pick logic is preserved byte-for-byte
            except the table itself. --picked-only keeps only the pack whose
            stores say run 1 (map_pick current pick).
  install   back up the live menu Lua, copy the generated file over it, and
            verify by re-parsing the live file. Refuses while BO7 runs
            (unless --force), like install_maps_v2.ps1.

The installed-vs-staged check: every generated file carries a marker comment
  -- BW F7 OUR_MAPS installed-only v1 (generated <date> from bundle <name>: N map(s): ...)
and a log line (only if the staged file defines local function log before
OUR_MAPS) that writes "F7 Our Maps installed-only v1: N map(s)" to poi_reg.log
at menu load. `check` reads that marker back from the live file, so staged vs
installed is never a guess again.

Edge cases:
- No imported-maps bundle installed at all: generate writes a menu with one
  sentinel entry { 0, "No imported map installed" } and inserts a guard at the
  top of the Our Maps act() so picking it shows a status line instead of
  calling DoPlaylistId(0). If the act() anchor cannot be found, generate
  refuses (exit 2) and writes nothing - a menu that launches playlist 0 must
  never be installed blind.
- One map installed (the one-map-at-a-time tester flow): the menu lists exactly
  that one entry; cycling over one entry is a no-op and the selection clamp
  (inserted after the table) keeps M.mapIdx inside the new list.
- A bundle pack with no entry in the staged menu: reported, never invented -
  the pack cannot be launched from F7 until its row exists in the staged menu.

Nothing here loads models, textures or materials into BO7, and nothing here is
an injector, loader, patcher or anti-tamper bypass. This only edits a menu list.
"""
import argparse
import datetime
import json
import os
import re
import shutil
import subprocess
import sys

VERSION = "v1"
MARKER = "BW F7 OUR_MAPS installed-only"
SENTINEL_ID = 0
SENTINEL_TITLE = "No imported map installed"

# key -> (title, Select Match path). Same 9 maps + order as the F7 menu's OUR_MAPS
# (tools/map_pick.py KNOWN, 12-01). Titles are the matching authority: the staged
# menu's playlist ids for these packs are not in the public repo (only the three
# first-rows below are), so entries are matched to packs by title, not by id.
KNOWN = [
    ("imp_blackwing_ashes_v2", "Blackwing Station", "Standard > Solo > Ashes of the Damned"),
    ("imp_mustafar_m_lf_v2", "Mustafar", "Standard > Solo > Paradox Junction"),
    ("imp_harvest_lf_v2", "Harvest Feast", "Standard > Solo > Kowakujo"),
    ("imp_naboo_temple_v2", "Naboo Jedi Temple", "Standard > Solo > Paradox Junction"),
    ("imp_tantive_lf_v2", "Tantive IV", "Standard > Solo > Paradox Junction"),
    ("imp_giant_fb_lf", "The Giant (Ashes)", "Standard > Solo > Ashes of the Damned"),
    ("imp_giant_kowa_v2", "The Giant (Kowakujo)", "Standard > Solo > Kowakujo"),
    ("imp_giant_farm", "The Giant (Ashes Farm, Survival)", "Survival > Solo > Ashes - Farm"),
    ("imp_harvest_castle", "Harvest Feast Castle (Survival)", "Survival > Solo > Kowakujo (Tenshu / Castle)"),
]
KNOWN_TITLE = dict((k, t) for k, t, _m in KNOWN)
# Playlist ids known from repo main (blackwing_menu_post.lua L641-644) and
# native_modes OLD_ROWS: the first (Standard solo) row of each custom map.
KNOWN_ID = {1000000300: "imp_blackwing_ashes_v2",
            1000000304: "imp_mustafar_m_lf_v2",
            1000000308: "imp_harvest_lf_v2"}
# The same three maps under their repo-main titles, in case the staged file
# uses those titles with different playlist ids. Exact strings only - a
# prefix rule would mis-match "The Giant (Ashes)" against
# "The Giant (Ashes Farm, Survival)", so no prefix matching is done anywhere.
TITLE_ALIASES = {"blackwingstationoutbreak": "imp_blackwing_ashes_v2",
                 "battlefrontmustafar": "imp_mustafar_m_lf_v2",
                 "harvestfeast1621": "imp_harvest_lf_v2"}

MENU_FILE = "blackwing_menu_post.lua"
STAGED_DIRNAME = "lua_v2"
GENERATED_SUFFIX = ".installed-only.lua"


class F7MenuError(Exception):
    pass


def norm_title(s):
    return re.sub(r"[^a-z0-9]", "", str(s).lower())


def default_kronos():
    try:
        import bw_paths
        return bw_paths.kronos()
    except Exception:
        return os.environ.get("BW_KRONOS", r"C:\BO7 Kronos\cod25\kronos")


def default_staging():
    try:
        import bw_paths
        return bw_paths.staging()
    except Exception:
        return os.environ.get("BW_STAGING", r"D:\zm_bo7_staging")


def read_text(path):
    with open(path, "rb") as f:
        raw = f.read()
    text = raw.decode("utf-8")
    ending = "\r\n" if b"\r\n" in raw else "\n"
    return text, ending


def write_text(path, text, ending):
    if ending == "\r\n":
        text = text.replace("\r\n", "\n").replace("\n", "\r\n")
    with open(path, "w", encoding="utf-8", newline="") as f:
        f.write(text)


# ------------------------------------------------------------------ Lua parsing

def _table_span(text, start):
    """(start, end) of the brace block starting at text[start] == '{' (string-aware)."""
    depth, i, n = 0, start, len(text)
    in_str, esc = False, False
    while i < n:
        c = text[i]
        if in_str:
            if esc:
                esc = False
            elif c == "\\":
                esc = True
            elif c == '"':
                in_str = False
        else:
            if c == '"':
                in_str = True
            elif c == "{":
                depth += 1
            elif c == "}":
                depth -= 1
                if depth == 0:
                    return start, i + 1
        i += 1
    raise F7MenuError("OUR_MAPS table never closes")


def parse_our_maps(text):
    """[{id, title}] + (span_start, span_end) of the OUR_MAPS table literal."""
    m = re.search(r"local\s+OUR_MAPS\s*=\s*\{", text)
    if not m:
        raise F7MenuError("no 'local OUR_MAPS = {' table in this menu file")
    start = m.end() - 1
    s, e = _table_span(text, start)
    body = text[s:e]
    entries = []
    for em in re.finditer(r"\{\s*(\d+)\s*,\s*\"((?:[^\"\\]|\\.)*)\"\s*\}", body):
        entries.append({"id": int(em.group(1)), "title": em.group(2)})
    if not entries:
        raise F7MenuError("OUR_MAPS table found but no { id, \"title\" } entries parsed")
    return entries, (s, e)


def find_marker(text):
    """The installed-only marker comment, or None."""
    m = re.search(re.escape(MARKER) + r" v(\S+) \(generated ([^)]*)\)", text)
    return m.group(0) if m else None


# ------------------------------------------------------------------ bundle + stores

def find_bundle(kronos, staging):
    """(bundle.json path, installed?) - mirror of tools/map_pick.py find_bundle:
    the bundle in kronos\\mods wins over staging; newest by mtime otherwise."""
    found = []
    for base, live in ((os.path.join(kronos, "mods"), True), (staging, False)):
        try:
            names = os.listdir(base)
        except OSError:
            continue
        for n in names:
            p = os.path.join(base, n, "bundle.json")
            if n.startswith("blackwing_import_maps") and os.path.isfile(p):
                found.append((live, os.path.getmtime(p), p))
        if found:
            break
    if not found:
        return None, False
    found.sort(key=lambda t: (t[0], t[1]), reverse=True)
    return found[0][2], found[0][0]


def load_packs(bundle_path):
    try:
        info = json.load(open(bundle_path, encoding="utf-8"))
    except (OSError, ValueError) as e:
        raise F7MenuError("cannot read bundle %s: %s" % (bundle_path, e))
    packs = info.get("packs")
    if not isinstance(packs, list) or not packs:
        raise F7MenuError("bundle %s has no packs" % bundle_path)
    return packs


def _store_run(path, name):
    try:
        return json.load(open(path, encoding="utf-8")).get("values", {}).get(name)
    except (OSError, ValueError):
        return None


def current_pick(kronos, keys):
    """Keys whose stores say run 1 (map_pick.current equivalent)."""
    shared = os.path.join(kronos, "geo_imp_cfg", "settings.json")
    on = []
    for k in keys:
        if (str(_store_run(shared, k + "_run")) == "1"
                or str(_store_run(os.path.join(kronos, "geo_%s_cfg" % k, "settings.json"), "run")) == "1"):
            on.append(k)
    return on


def pack_titles(pack):
    """Normalized titles a staged menu entry may use for this pack."""
    titles = {norm_title(pack.get("title", pack["key"]))}
    if pack["key"] in KNOWN_TITLE:
        titles.add(norm_title(KNOWN_TITLE[pack["key"]]))
    return titles


def match_entry(entry, packs):
    """Pack key this staged menu entry belongs to, or None. Title first (the
    staged file's ids are not in the repo); known playlist id second."""
    by_title = {}
    for p in packs:
        for t in pack_titles(p):
            by_title.setdefault(t, p["key"])
    key = by_title.get(norm_title(entry["title"]))
    if key:
        return key
    key = TITLE_ALIASES.get(norm_title(entry["title"]))
    if key:
        return key
    return KNOWN_ID.get(entry["id"])


# ------------------------------------------------------------------ generate

def generate_menu(staged_text, packs, bundle_name, picked_only, kronos, log=print):
    """The staged menu text with OUR_MAPS filtered to the installed packs.
    Returns (new_text, kept_entries, missing_packs, sentinel)."""
    entries, (s, e) = parse_our_maps(staged_text)
    keys = [p["key"] for p in packs]
    if picked_only:
        on = current_pick(kronos, keys)
        if not on:
            raise F7MenuError("picked-only: no pack is switched on (run map_pick.py pick <key> first, "
                              "or generate without --picked-only)")
        keys = on
        log("picked-only: keeping %s" % ", ".join(on))
    keep = [en for en in entries if match_entry(en, packs) in keys]
    # KNOWN order first, then staged order for anything else.
    order = dict((k, i) for i, (k, _t, _m) in enumerate(KNOWN))
    keep.sort(key=lambda en: (order.get(match_entry(en, packs), len(KNOWN)), entries.index(en)))
    missing = [p for p in packs if p["key"] in keys
               and not any(match_entry(en, packs) == p["key"] for en in entries)]
    for p in missing:
        log("WARNING: installed pack %s (%s) has no entry in the staged menu - "
            "it cannot be launched from F7 until its row exists there" % (p["key"], p.get("title", "")))
    sentinel = False
    if not keep:
        keep = [{"id": SENTINEL_ID, "title": SENTINEL_TITLE}]
        sentinel = True
        log("no installed map matches the staged menu - generating the sentinel entry")

    ending = "\r\n" if "\r\n" in staged_text else "\n"
    lines = ["    { %d, \"%s\" }," % (en["id"], en["title"]) for en in keep]
    today = datetime.date.today().isoformat()
    titles = ", ".join(en["title"] for en in keep)
    marker = ("-- %s %s (generated %s from bundle %s: %d map(s): %s)"
              % (MARKER, VERSION, today, bundle_name, len(keep), titles))
    table = "  local OUR_MAPS = {" + ending + ending.join(lines) + ending + "  }"
    # Only insert the load-time log line if the staged file defines log() before OUR_MAPS.
    head = staged_text[:s]
    log_line = ""
    if re.search(r"local\s+function\s+log\s*\(", head):
        log_line = (ending + "  log(\"F7 Our Maps installed-only %s: \" .. #OUR_MAPS .. \" map(s)\")"
                    % VERSION)
    new_text = (staged_text[:s] + marker + ending + table + log_line + staged_text[e:])
    # Selection clamp: keep M.mapIdx inside the new (shorter) list. Anchor on the
    # repo-main line right after the table; fall back to right after the table.
    clamp = ("  if (M.mapIdx or 1) > #OUR_MAPS then M.mapIdx = 1 end"
             "  -- installed-only: selection stays inside the new list")
    m = re.search(r"(M\.mapIdx\s*=\s*M\.mapIdx\s+or\s+1[^\n]*\n)", new_text)
    if m:
        new_text = new_text[:m.end()] + clamp + ending + new_text[m.end():]
    else:
        at = new_text.find(log_line) + len(log_line) if log_line else s + len(marker) + len(ending) + len(table)
        new_text = new_text[:at] + ending + clamp + new_text[at:]
    if sentinel:
        new_text = insert_sentinel_guard(new_text)
    # Self-check: the generated file must re-parse to exactly the intended entries.
    back, _span = parse_our_maps(new_text)
    if [(b["id"], b["title"]) for b in back] != [(k["id"], k["title"]) for k in keep]:
        raise F7MenuError("generated menu does not re-parse to the intended OUR_MAPS")
    if find_marker(new_text) is None:
        raise F7MenuError("generated menu lost its marker comment")
    return new_text, keep, missing, sentinel


def insert_sentinel_guard(text):
    """Guard at the top of the Our Maps act() so the sentinel entry (id 0) shows
    a status line instead of calling DoPlaylistId(0). Anchor: the label line,
    then the next 'act = function(d)'. Refuses if the anchor is not found."""
    lm = re.search(r"label\s*=\s*\"Our Maps[^\n]*\n", text)
    if not lm:
        raise F7MenuError("cannot insert the sentinel guard: no 'Our Maps' label found")
    am = re.search(r"act\s*=\s*function\s*\(d\)[^\n]*\n", text[lm.end():])
    if not am:
        raise F7MenuError("cannot insert the sentinel guard: no act() after the Our Maps label")
    at = lm.end() + am.end()
    indent = "            "
    guard = (indent + "if OUR_MAPS[M.mapIdx][1] == 0 then "
             "setStatus(\"No imported map installed -- install a bundle first\") return end\n")
    return text[:at] + guard + text[at:]


# ------------------------------------------------------------------ install

def bo7_running():
    if os.name != "nt":
        return False
    try:
        out = subprocess.run(["tasklist", "/FI", "IMAGENAME eq cod25-cod.exe"],
                             capture_output=True, text=True, timeout=30).stdout
        return "cod25-cod.exe" in out
    except Exception:
        return False


def install_menu(generated_path, live_path, backup_root, force, log=print):
    if not force and bo7_running():
        raise F7MenuError("BO7 is running: close it first (or --force). Nothing changed.")
    text, _ending = read_text(generated_path)
    entries, _span = parse_our_maps(text)
    marker = find_marker(text)
    if marker is None:
        raise F7MenuError("refusing to install %s: no installed-only marker" % generated_path)
    stamp = datetime.datetime.now().strftime("%m%d_%H%M")
    backup_dir = os.path.join(backup_root, "%s_f7_menu" % stamp)
    os.makedirs(backup_dir, exist_ok=True)
    if os.path.isfile(live_path):
        shutil.copy2(live_path, os.path.join(backup_dir, MENU_FILE))
        log("backup: %s" % os.path.join(backup_dir, MENU_FILE))
    shutil.copy2(generated_path, live_path)
    live_text, _e = read_text(live_path)
    live_entries, _s = parse_our_maps(live_text)
    if [(x["id"], x["title"]) for x in live_entries] != [(x["id"], x["title"]) for x in entries]:
        raise F7MenuError("verify failed: live menu does not list the installed maps after copy")
    log("installed: F7 Our Maps now lists %d map(s): %s"
        % (len(live_entries), ", ".join(x["title"] for x in live_entries)))
    log("marker: %s" % find_marker(live_text))
    return live_entries


# ------------------------------------------------------------------ commands

def _paths(args):
    kronos = args.kronos or default_kronos()
    staging = args.staging or default_staging()
    live = args.live or os.path.join(kronos, "mods", "blackwing_menu", "lua", MENU_FILE)
    staged = args.staged or os.path.join(staging, STAGED_DIRNAME, MENU_FILE)
    return kronos, staging, live, staged


def cmd_list(args):
    kronos, staging, live, staged = _paths(args)
    bp, is_live = find_bundle(kronos, staging)
    if not bp:
        print("no imported-maps bundle found (kronos\\mods or staging)")
        return 2
    packs = load_packs(bp)
    print("bundle: %s (%s)" % (bp, "installed" if is_live else "staging only"))
    on = current_pick(kronos, [p["key"] for p in packs])
    for p in packs:
        print("%-24s %-34s %-18s %s" % (p["key"], p.get("title", p["key"]), p["bo7map"],
                                        "ON" if p["key"] in on else ""))
    for label, path in (("live menu", live), ("staged menu", staged)):
        try:
            entries, _s = parse_our_maps(read_text(path)[0])
            print("%s: %s (%d map(s): %s)" % (label, path, len(entries),
                                              ", ".join(e["title"] for e in entries)))
        except (OSError, F7MenuError) as e:
            print("%s: %s (%s)" % (label, path, e))
    return 0


def cmd_check(args):
    kronos, staging, live, staged = _paths(args)
    problems = 0
    bp, is_live = find_bundle(kronos, staging)
    if not bp:
        print("CHECK FAIL: no imported-maps bundle found (kronos\\mods or staging)")
        return 2
    packs = load_packs(bp)
    print("bundle: %s (%s, %d pack(s))" % (bp, "installed" if is_live else "staging only", len(packs)))
    if not is_live:
        print("WARNING: the bundle is staging only - the 'installed' set is the staged bundle")
        problems += 1
    try:
        live_text, _e = read_text(live)
        live_entries, _s = parse_our_maps(live_text)
    except (OSError, F7MenuError) as e:
        print("CHECK FAIL: live menu unreadable: %s" % e)
        return 2
    marker = find_marker(live_text)
    print("live menu: %d map(s): %s" % (len(live_entries), ", ".join(e["title"] for e in live_entries)))
    print("live marker: %s" % (marker or "NONE"))
    if marker is None:
        # A warning, not a problem: content is judged by dead/missing picks below.
        # (When every staged map is installed, the full list IS the installed
        # list - it is just unstamped. Run generate + install to stamp it.)
        print("note: no installed-only marker - run generate + install to stamp it")
    dead = [e for e in live_entries if match_entry(e, packs) is None]
    for e in dead:
        print("DEAD PICK: '%s' (playlist %d) has no pack in the installed bundle - picking it does nothing"
              % (e["title"], e["id"]))
    problems += len(dead)
    missing = [p for p in packs if not any(match_entry(e, packs) == p["key"] for e in live_entries)]
    for p in missing:
        print("MISSING: installed pack %s (%s) has no F7 menu entry" % (p["key"], p.get("title", "")))
    problems += len(missing)
    try:
        staged_entries, _s = parse_our_maps(read_text(staged)[0])
        print("staged menu: %d map(s): %s" % (len(staged_entries), ", ".join(e["title"] for e in staged_entries)))
        if [(e["id"], e["title"]) for e in staged_entries] != [(e["id"], e["title"]) for e in live_entries]:
            # Informational only: after install, live is SUPPOSED to differ from
            # staged (it is the staged table filtered to the installed maps).
            print("live menu differs from the staged menu (expected after install: "
                  "live is the staged table filtered to the installed maps)")
    except (OSError, F7MenuError) as e:
        print("staged menu unreadable: %s (live-vs-staged check skipped)" % e)
    if problems:
        print("CHECK: %d problem(s) - F7 does not list exactly the installed maps" % problems)
        return 1
    print("CHECK OK: F7 lists exactly the %d installed map(s)" % len(live_entries))
    return 0


def cmd_generate(args):
    kronos, staging, live, staged = _paths(args)
    bp, is_live = find_bundle(kronos, staging)
    if not bp:
        print("GENERATE FAIL: no imported-maps bundle found (kronos\\mods or staging)")
        return 2
    packs = load_packs(bp)
    try:
        staged_text, _e = read_text(staged)
    except OSError as e:
        print("GENERATE FAIL: staged menu unreadable: %s" % e)
        return 2
    out = args.out or os.path.join(staging, STAGED_DIRNAME,
                                   MENU_FILE.replace(".lua", GENERATED_SUFFIX))
    try:
        new_text, keep, _missing, sentinel = generate_menu(
            staged_text, packs, os.path.basename(os.path.dirname(bp)),
            args.picked_only, kronos, log=print)
    except F7MenuError as e:
        print("GENERATE FAIL: %s" % e)
        return 2
    ending = "\r\n" if "\r\n" in staged_text else "\n"
    write_text(out, new_text, ending)
    print("generated: %s" % out)
    print("OUR_MAPS now lists %d map(s): %s" % (len(keep), ", ".join(e["title"] for e in keep)))
    if sentinel:
        print("sentinel entry: no map installed - picking it shows a status line, it launches nothing")
    if not is_live:
        print("WARNING: bundle is staging only - install the bundle first, then re-generate")
    return 0


def cmd_install(args):
    kronos, staging, live, staged = _paths(args)
    generated = args.generated or os.path.join(staging, STAGED_DIRNAME,
                                               MENU_FILE.replace(".lua", GENERATED_SUFFIX))
    if not os.path.isfile(generated):
        print("INSTALL FAIL: no generated menu at %s (run generate first)" % generated)
        return 2
    backup_root = args.backup_dir or os.path.join(staging, "..", "zm_bo7_backups")
    try:
        install_menu(generated, live, backup_root, args.force, log=print)
    except F7MenuError as e:
        print("INSTALL FAIL: %s" % e)
        return 1
    print("DONE: restart BO7, press F7, and confirm only the installed map shows.")
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(description="F7 Our Maps: list only the installed map (see module docstring)")
    ap.add_argument("--kronos", default=None, help="kronos root (default: bw_paths / BW_KRONOS)")
    ap.add_argument("--staging", default=None, help="staging root (default: bw_paths / BW_STAGING)")
    ap.add_argument("--live", default=None, help="live menu lua path")
    ap.add_argument("--staged", default=None, help="staged menu lua path")
    sp = ap.add_subparsers(dest="cmd")
    sp.add_parser("list")
    sp.add_parser("check")
    g = sp.add_parser("generate")
    g.add_argument("--out", default=None)
    g.add_argument("--picked-only", action="store_true",
                   help="list only the pack whose stores say run 1")
    i = sp.add_parser("install")
    i.add_argument("--generated", default=None)
    i.add_argument("--backup-dir", default=None)
    i.add_argument("--force", action="store_true", help="install even if BO7 is running")
    a = ap.parse_args(argv)
    if a.cmd == "list":
        return cmd_list(a)
    if a.cmd == "check":
        return cmd_check(a)
    if a.cmd == "generate":
        return cmd_generate(a)
    if a.cmd == "install":
        return cmd_install(a)
    ap.print_help()
    return 2


if __name__ == "__main__":
    sys.exit(main())
