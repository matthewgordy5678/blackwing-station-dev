"""publish_safety.py - one publish safety scan for every GitHub / Drive release (12-01).

Scans the files that are about to be published (folders, single files or .zip files) and says
BLOCK / WARN / OK per file, then exits with a code:

    0 = clean (only OK / INFO)          1 = warnings only (look, then decide)          2 = BLOCKED

BLOCK (never publish):
  a) Treyarch / Activision assets: textures, models, sounds, fastfile / xpak / xasset data, Cast / xmodel
     exports, decoded game data, anything from the map-export / Greyhound / GrayWolf / abacus folders,
     names like t7_*, p7_*, mtl_*, *_c.tif, hash_<16 hex> rips, BO3 render pictures, audio we can't vouch for.
  b) secrets: tokens, API keys, private keys, passwords, credential files.
WARN (check by hand):
  c) private info in text: e-mail addresses, personal paths (C:\\Users\\<name>, Desktop, OneDrive).
OK:
  d) our own GSC / Lua / Python / json / text, the minimap pictures we draw (bw_mm_*), our synth ambience
     (bw_imp_amb_*), Kevin MacLeod CC BY music (bw_imp_mus_*) WHEN a credit line ships with it.

This replaces the scratchpad pubcheck.py: its "local module imported but not in the public repo" check is
here too (--imports, for publishing tools to GitHub).

Usage:
  python publish_safety.py <path> [<path> ...] [--json report.json] [--imports tool.py ...] [--quiet]
Library:
  import publish_safety as PS; rep = PS.scan([folder]); print(PS.format_report(rep)); rep["code"]
"""
import ast
import fnmatch
import io
import json
import os
import re
import sys
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

OK, INFO, WARN, BLOCK = "OK", "INFO", "WARN", "BLOCK"
RANK = {OK: 0, INFO: 0, WARN: 1, BLOCK: 2}

# ----------------------------------------------------------------------------------------------- rules
# folders whose contents are game exports / decoded data, whatever the file is called
BAD_DIR_PARTS = [
    "zm_bo7_map_export", ".abacusai-bot", "greyhound", "graywolf", "gray_wolf", "exported files", "exported_files",
    "xmodels", "xmaterials", "ximages", "xsounds", "xanims", "visual_bundle", "bo3_pack", "bo7_dump", "cordycep",
    "decoded", "raw_rips", "frosty_export", "community_assets", "aperion", "bo3_export",
    "_bo7_thumbs",  # 12-01 Asset Hub: renders of exported BO7 meshes (local only)
]
# extensions that are game/engine data or 3D exports: we never ship these
BAD_EXT = {
    ".xpak": "BO3/BO7 xpak (streamed game data)", ".ff": "fastfile", ".fd": "fastfile patch", ".fastfile": "fastfile",
    ".xasset": "xasset data", ".xmodel": "xmodel", ".xmodel_bin": "xmodel", ".xmodel_export": "xmodel export",
    ".xanim": "xanim", ".xanim_export": "xanim export", ".xanim_bin": "xanim", ".cast": "Cast model/anim export",
    ".semodel": "SE model export", ".seanim": "SE anim export", ".iwi": "IW texture", ".sabs": "sound bank",
    ".sabl": "sound bank", ".kpk": "game pack", ".pak": "game pack", ".bik": "Bink video (game cinematic)",
    ".mtl": "material export", ".obj": "3D mesh export", ".fbx": "3D mesh export", ".smd": "3D mesh export",
    ".ma": "Maya scene export", ".dds": "texture (DDS)", ".tga": "texture (TGA)", ".tif": "texture (TIF)",
    ".tiff": "texture (TIF)", ".exr": "texture (EXR)", ".bin": "binary blob (decoded game data?)",
    ".gscbin": "compiled game script", ".gscc": "compiled game script", ".luac": "compiled Lua",
    ".gdt": "BO3 asset definition (Aperion / APE output - references game art)",
}
BAD_NAME_PATTERNS = [
    ("t7_*", "BO3 asset name (t7_)"), ("p7_*", "BO3 prop name (p7_)"), ("c_t7_*", "BO3 character (c_t7_)"),
    ("mtl_*", "BO3 material name (mtl_)"), ("i_mtl_*", "BO3 image name"), ("*_c.tif", "BO3 colour map"),
    ("*_n.tif", "BO3 normal map"), ("*_s.tif", "BO3 spec map"), ("*_col.png", "game colour map"),
    ("*_nml.png", "game normal map"), ("*_gls.png", "game gloss map"), ("zm_*_render*.png", "BO3 render picture"),
    ("*bo3*render*", "BO3 render picture"), ("*_render.png", "render picture"), ("*_preview*.png", "render picture"),
    ("loadscreen_*", "game load screen"), ("ui_icon_*", "game UI icon"),
]
HASH_NAME = re.compile(r"^(hash_|xhash_|0x)?[0-9a-f]{16}(\.[a-z0-9]+)?$", re.I)
HASH_PREFIX = re.compile(r"^hash_[0-9a-f]{12,16}", re.I)
AUDIO_EXT = {".ogg", ".wav", ".flac", ".mp3", ".opus", ".m4a", ".aac", ".wma"}
IMAGE_EXT = {".png", ".jpg", ".jpeg", ".bmp", ".gif", ".webp"}
CODE_EXT = {".gsc", ".gsh", ".csc", ".lua", ".py", ".pyw", ".ps1", ".bat", ".cmd", ".sh"}
TEXT_EXT = CODE_EXT | {".json", ".txt", ".md", ".csv", ".tsv", ".ini", ".cfg", ".xml", ".html", ".htm", ".yml",
                       ".yaml", ".toml", ".log", ".str", ".rtf"}
USER_FACING = {".txt", ".md", ".html", ".htm", ".rtf"} | {".json"}  # json: mod.json / bundle.json are shown to players
SECRET_FILES = {".env", "credentials.json", "client_secret.json", "token.json", "token.pickle", "id_rsa", "id_ed25519",
                ".netrc", ".git-credentials", "secrets.json", "service_account.json"}
SECRET_EXT = {".pem", ".key", ".p12", ".pfx", ".kdbx", ".ppk"}

# known-OK media of ours
OUR_AUDIO = [("bw_imp_amb_*", "our synth ambience (ffmpeg)", None),
             ("bw_imp_mus_*", "Kevin MacLeod music, CC BY 4.0", "macleod")]
OUR_IMAGES = [("bw_mm_*", "minimap picture we draw (minimap_build.py)"),
              ("blackwing_*", "our own picture"), ("bw_*", "our own picture")]
CREDIT_MACLEOD = re.compile(r"kevin\s+macleod.*(creative\s+commons|cc[\s-]?by)", re.I | re.S)
CREDIT_LINE = ('Music: Kevin MacLeod (incompetech.com), licensed under Creative Commons: By Attribution 4.0 '
               '(http://creativecommons.org/licenses/by/4.0/)')

SECRET_PATTERNS = [
    (re.compile(r"ghp_[A-Za-z0-9]{20,}"), "GitHub token"), (re.compile(r"gh[ousr]_[A-Za-z0-9]{20,}"), "GitHub token"),
    (re.compile(r"github_pat_[A-Za-z0-9_]{20,}"), "GitHub fine-grained token"),
    (re.compile(r"sk-ant-[A-Za-z0-9_-]{20,}"), "Anthropic API key"), (re.compile(r"\bsk-[A-Za-z0-9_-]{20,}"), "API key (sk-)"),
    (re.compile(r"AKIA[0-9A-Z]{16}"), "AWS key"), (re.compile(r"AIza[0-9A-Za-z_-]{35}"), "Google API key"),
    (re.compile(r"ya29\.[0-9A-Za-z_-]{20,}"), "Google OAuth token"), (re.compile(r"xox[abprs]-[0-9A-Za-z-]{10,}"), "Slack token"),
    (re.compile(r"discord(app)?\.com/api/webhooks/\d+/[A-Za-z0-9_-]+"), "Discord webhook"),
    (re.compile(r"[MN][A-Za-z\d]{23}\.[\w-]{6}\.[\w-]{27}"), "Discord bot token"),
    (re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"), "private key"),
    (re.compile(r"(?i)\b(steam_?api_?key|api[_-]?key|access[_-]?token|auth[_-]?token|secret[_-]?key|client[_-]?secret)"
                r"\s*[:=]\s*['\"]?[A-Za-z0-9_\-]{16,}"), "key / token assignment"),
    (re.compile(r"(?i)\b(password|passwd|pwd)\s*[:=]\s*['\"][^'\"\s]{4,}['\"]"), "password in text"),
]
EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
EMAIL_OK = re.compile(r"(?i)(noreply|no-reply|example\.(com|org)|users\.noreply\.github\.com|anthropic\.com$)")
PERSONAL_PATH = re.compile(r"(?i)([A-Z]:[\\/]+Users[\\/]+(?!Public\b|Default\b|<|%|\{)[^\\/\s\"']+|/home/[^/\s\"']+|"
                           r"/Users/(?!Shared\b)[^/\s\"']+|[\\/]OneDrive[\\/]|[\\/]Desktop[\\/])")
MAX_TEXT = 8 << 20  # read at most 8 MB of a text file
MAX_NESTED_ZIP_DEPTH = 1  # 12-01 (Muse idea): open one level of zip-in-zip; deeper archives stay WARN
MAX_NESTED_ZIP_BYTES = 512 << 20  # a nested zip bigger than this is not loaded into memory (stays WARN)


def _dyn_bad_dirs():
    """Real export folders from Settings > Paths (portable), on top of the name list."""
    out = []
    try:
        import bw_paths
        for fn in ("map_export", "graywolf_out", "bo7_dump", "bo3_pack"):
            try:
                p = getattr(bw_paths, fn)()
                if p:
                    out.append(os.path.normcase(os.path.normpath(str(p))))
            except Exception:  # noqa: BLE001 - a missing path setting is fine
                pass
    except Exception:  # noqa: BLE001
        pass
    out.append(os.path.normcase(os.path.normpath(os.path.join(os.path.expanduser("~"), ".abacusai-bot"))))
    return [p for p in out if len(p) > 3]


GAMEART_HASHES = os.path.join(os.path.dirname(HERE), "data", "perk_icons_gameart_hashes.json")
_GA = None


def _gameart_hashes():
    """12-01: hashes of game-art perk pictures (tools/perk_icons_bo3.py): {file sha256}, {RGBA pixel sha256}"""
    global _GA
    if _GA is None:
        try:
            d = json.load(open(GAMEART_HASHES, encoding="utf-8"))
            _GA = (d.get("file_sha256", {}), d.get("pixel_sha256", {}))
        except (OSError, ValueError):
            _GA = ({}, {})
    return _GA


def _gameart_match(data):
    """the label of the game-art picture these bytes are (same file or same pixels), else None"""
    import hashlib
    files, pixels = _gameart_hashes()
    if not data:
        return None
    hit = files.get(hashlib.sha256(data).hexdigest())
    if hit or not pixels:
        return hit
    try:
        from PIL import Image
        im = Image.open(io.BytesIO(data)).convert("RGBA")
        return pixels.get(hashlib.sha256(("%dx%d:" % im.size).encode() + im.tobytes()).hexdigest())
    except Exception:  # noqa: BLE001  (no Pillow / not a picture: the file hash check stands)
        return None


# 12-01 Asset Import Hub (tools/asset_hub_core.py): manifest-driven licences + hash list
HUB_HASHES = os.path.join(os.path.dirname(HERE), "data", "asset_hub_local_only_hashes.json")
HUB_MANIFEST = "asset_manifest.json"
HUB_FORMAT = "blackwing_asset_manifest"
HUB_BLOCK_LICENCES = ("game-asset-local-only", "no-redistribute", "mod-tools-raw")
_HUB = None


def _hub_hashes():
    """{local_only: {head sha256: row}, attribution: {...}, cleared: {...}} from the Asset Hub (empty when absent)"""
    global _HUB
    if _HUB is None:
        try:
            with open(HUB_HASHES, encoding="utf-8") as fh:
                d = json.load(fh)
            _HUB = {k: d.get(k) or {} for k in ("local_only", "attribution", "cleared")}
        except (OSError, ValueError):
            _HUB = {"local_only": {}, "attribution": {}, "cleared": {}}
    return _HUB


def _credited_author(author, credit_text):
    """CC-BY is satisfied when a credit / readme / licence file of the release names the author + the licence"""
    a = (author or "").strip().lower()
    t = credit_text or ""
    return bool(a) and a in t and bool(re.search(r"creative\s+commons|cc[\s-]?by", t))


def _hub_rules(rel, data, manifests, credit_text):
    """-> (BLOCK reasons, OK reason or None) for one file from the Asset Hub hash list and any asset_manifest.json
    shipped in the same release folder."""
    bad, ok = [], None
    if os.path.basename(rel.split("!")[-1]).lower() == HUB_MANIFEST:
        lic = (manifests.get(_dir_key(rel)) or {}).get("id")
        if lic in HUB_BLOCK_LICENCES:
            bad.append("Asset Hub manifest of a %s asset (local use only)" % lic)
    key = _dir_key(rel)
    for mdir, lic in manifests.items():
        if key == mdir or key.startswith(mdir + "\\"):
            if lic.get("id") in HUB_BLOCK_LICENCES:
                bad.append("Asset Hub: %s asset (%s) - LOCAL USE ONLY, never publish" % (lic["id"], lic.get("name", "")))
            elif lic.get("id") == "CC-BY":
                if _credited_author(lic.get("author"), credit_text):
                    ok = "Asset Hub: CC-BY, credit line present (%s)" % lic.get("author")
                else:
                    bad.append("Asset Hub: CC-BY asset by %s WITHOUT attribution - ship a CREDITS.txt naming the "
                               "author + Creative Commons licence" % (lic.get("author") or "?"))
            elif lic.get("id") in ("CC0", "own"):
                ok = "Asset Hub: %s" % lic["id"]
            break
    hub = _hub_hashes()
    if data is not None and (hub["local_only"] or hub["attribution"] or hub["cleared"]):
        import hashlib
        h = hashlib.sha256(data).hexdigest()
        if h in hub["local_only"]:
            r = hub["local_only"][h]
            bad.append("Asset Hub: %s file (%s) - LOCAL USE ONLY, never publish" % (r.get("licence"), r.get("label")))
        elif h in hub["attribution"]:
            r = hub["attribution"][h]
            if _credited_author(r.get("author"), credit_text):
                ok = ok or "Asset Hub: CC-BY by %s, credit line present" % r.get("author")
            else:
                bad.append("Asset Hub: CC-BY file (%s) by %s WITHOUT attribution - ship a CREDITS.txt naming the "
                           "author + Creative Commons licence" % (r.get("label"), r.get("author") or "?"))
        elif h in hub["cleared"]:
            ok = ok or "Asset Hub: %s (%s)" % (hub["cleared"][h].get("licence"), hub["cleared"][h].get("label"))
    return list(dict.fromkeys(bad)), ok


def _dir_key(rel):
    return os.path.dirname(rel.replace("/", "\\")).lower()


def _finding(sev, path, why, line=None, text=None):
    d = {"sev": sev, "path": path, "why": why}
    if line:
        d["line"] = line
    if text:
        d["text"] = text[:140]
    return d


def _path_rules(path, real_path=None):
    """BLOCK reasons from the file's place and name (no reading)."""
    out = []
    low = path.replace("/", "\\").lower()
    # "outer.zip!inner.zip!dir\name": judge a zip member by its OWN name (12-01 nested-zip scan)
    parts = [p for seg in low.split("!") for p in seg.split("\\") if p]
    name = parts[-1] if parts else low
    ext = os.path.splitext(name)[1]
    for bad in BAD_DIR_PARTS:
        if bad in parts[:-1] or any(bad == p for p in parts[:-1]):
            out.append("inside a game-export folder (%s)" % bad)
            break
    if real_path:
        rp = os.path.normcase(os.path.normpath(real_path))
        for d in _DYN:
            if rp.startswith(d + os.sep) or rp == d:
                out.append("file comes from %s" % d)
                break
    if ext in BAD_EXT:
        out.append(BAD_EXT[ext])
    for pat, why in BAD_NAME_PATTERNS:
        if fnmatch.fnmatch(name, pat):
            out.append(why)
            break
    if HASH_NAME.match(name) or HASH_PREFIX.match(name):
        out.append("hashed asset name (ripped / decoded game file)")
    if name in SECRET_FILES or ext in SECRET_EXT:
        out.append("SECRET file type (%s)" % name)
    return out


def _media_rule(name, ext, credited):
    """For audio / pictures that passed the path rules: OK only when it's known to be ours."""
    base = name.lower()
    if ext in AUDIO_EXT:
        for pat, why, needs in OUR_AUDIO:
            if fnmatch.fnmatch(base, pat):
                if needs == "macleod" and not credited:
                    return BLOCK, why + " - but NO credit line in this release (add: %s)" % CREDIT_LINE
                return OK, why
        return BLOCK, "audio of unknown origin (game rip / voice line?) - add it to the known-OK list only if it is ours"
    if ext in IMAGE_EXT:
        for pat, why in OUR_IMAGES:
            if fnmatch.fnmatch(base, pat):
                return OK, why
        return WARN, "picture of unknown origin: make sure it is not a BO3/BO7 render or game texture"
    return None


def _scan_text(rel, data, ext, findings):
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        text = data.decode("latin-1", errors="ignore")
    user_facing = ext in USER_FACING
    for i, line in enumerate(text.splitlines(), 1):
        if len(line) > 4000:
            line = line[:4000]
        for rx, why in SECRET_PATTERNS:
            m = rx.search(line)
            if m:
                findings.append(_finding(BLOCK, rel, "secret: " + why, i, _mask(line, m)))
                break
        for m in EMAIL.finditer(line):
            e = m.group(0)
            if EMAIL_OK.search(e) or e.lower().endswith((".png", ".gsc", ".lua", ".py")):
                continue
            findings.append(_finding(WARN, rel, "e-mail address: %s" % e, i, line.strip()))
        m = PERSONAL_PATH.search(line)
        if m:
            findings.append(_finding(WARN, rel, "personal path%s: %s" % (" in user-facing text" if user_facing else "",
                                                                         m.group(0)), i, line.strip()))
    return text


def _mask(line, m):
    s = m.group(0)
    keep = s[:6] + "..." + "*" * 4 if len(s) > 10 else "***"
    return line.replace(s, keep).strip()


# ----------------------------------------------------------------------------------------------- walk
def _open_zip(src):
    """ZipFile from a path or from bytes; None when it is not a readable zip."""
    try:
        return zipfile.ZipFile(src if isinstance(src, (str, os.PathLike)) else io.BytesIO(src))
    except (OSError, zipfile.BadZipFile, ValueError, RuntimeError):
        return None


def _iter_zip_items(src, prefix, depth=0):
    """Members of one zip (src: path or bytes) as (display, None, reader). A .zip member is opened too, up to
    MAX_NESTED_ZIP_DEPTH levels, so it gets the same BLOCK/WARN rules (12-01: before, a zip-in-zip was only WARN
    and never opened). A nested zip that is too deep, too big, encrypted or broken is yielded as a plain member
    and stays WARN "archive inside the release" - never a silent pass."""
    z = _open_zip(src)
    if z is None:
        return
    with z:
        for zi in z.infolist():
            if zi.is_dir():
                continue
            disp = prefix + zi.filename
            if zi.filename.lower().endswith(".zip") and depth < MAX_NESTED_ZIP_DEPTH                     and zi.file_size <= MAX_NESTED_ZIP_BYTES:
                try:
                    nested = z.read(zi.filename)
                except (OSError, zipfile.BadZipFile, KeyError, RuntimeError, ValueError):
                    nested = None
                nz = _open_zip(nested) if nested is not None else None
                if nz is not None:
                    nz.close()
                    yield from _iter_zip_items(nested, disp + "!", depth + 1)
                    continue
            if isinstance(src, (str, os.PathLike)):
                yield disp, None, (lambda n=zi.filename, t=src: _zread(t, n))
            else:
                yield disp, None, (lambda n=zi.filename, d=src: _zread_bytes(d, n))


def _iter_items(paths):
    """yield (display path, real path or None, bytes reader)"""
    for top in paths:
        top = os.path.abspath(top)
        if os.path.isdir(top):
            base = os.path.dirname(top)
            for dp, dns, fns in os.walk(top):
                dns[:] = [d for d in dns if d not in ("__pycache__", ".git")]
                for fn in fns:
                    full = os.path.join(dp, fn)
                    rel = os.path.relpath(full, base)
                    if fn.lower().endswith(".zip") and _zip_readable(full):
                        # 12-01: a zip inside a scanned folder is opened (members get the normal rules)
                        yield from _iter_zip_items(full, rel + "!", 0)
                        continue
                    yield rel, full, (lambda f=full: _read(f))
        elif os.path.isfile(top) and top.lower().endswith(".zip"):
            if not _zip_readable(top):
                yield os.path.basename(top), top, (lambda f=top: _read(f))  # broken zip: WARN archive
                continue
            yield from _iter_zip_items(top, os.path.basename(top) + "!", 0)
        elif os.path.isfile(top):
            yield os.path.basename(top), top, (lambda f=top: _read(f))
        else:
            yield top, None, None


def _zip_readable(path):
    z = _open_zip(path)
    if z is None:
        return False
    z.close()
    return True


def _read(f):
    with open(f, "rb") as h:
        return h.read(MAX_TEXT)


def _zread(zpath, name):
    with zipfile.ZipFile(zpath) as z, z.open(name) as h:
        return h.read(MAX_TEXT)


def _zread_bytes(zdata, name):
    """one member of a zip held in memory (a nested zip)"""
    with zipfile.ZipFile(io.BytesIO(zdata)) as z, z.open(name) as h:
        return h.read(MAX_TEXT)


def scan(paths, extra_ok=None):
    """Scan everything under paths. extra_ok: list of fnmatch name patterns the owner accepted by hand."""
    global _DYN
    _DYN = _dyn_bad_dirs()
    items = list(_iter_items(paths))
    findings, files = [], []
    # pass 1: is a Kevin MacLeod credit line shipped anywhere in this release? (+ 12-01 Asset Hub: every credit
    # text and every asset_manifest.json, for the CC-BY / local-only rules)
    credited = False
    credit_text, manifests = [], {}
    for rel, real, rd in items:
        if rd and os.path.splitext(rel)[1].lower() in (".txt", ".md", ".html") and \
                re.search(r"(?i)(credit|readme|licen[cs]e)", os.path.basename(rel)):
            try:
                txt = rd().decode("utf-8", "ignore")
                credit_text.append(txt.lower())
                if CREDIT_MACLEOD.search(txt):
                    credited = True
            except OSError:
                pass
        if rd and os.path.basename(rel.split("!")[-1]).lower() == HUB_MANIFEST:
            try:
                m = json.loads(rd().decode("utf-8", "ignore"))
                if isinstance(m, dict) and m.get("format") == HUB_FORMAT:
                    lic = dict(m.get("licence") or {})
                    lic["name"] = m.get("name", "")
                    manifests[_dir_key(rel)] = lic
            except (OSError, ValueError):
                pass
    credit_text = "\n".join(credit_text)
    for rel, real, rd in items:
        if rd is None:
            findings.append(_finding(BLOCK, rel, "path not found"))
            continue
        name = os.path.basename(rel.split("!")[-1])
        ext = os.path.splitext(name)[1].lower()
        sev, why = OK, "our file"
        if extra_ok and any(fnmatch.fnmatch(name.lower(), p.lower()) for p in extra_ok):
            files.append({"path": rel, "sev": OK, "why": "accepted by owner (allow list)"})
            continue
        bad = _path_rules(rel, real)
        try:
            hub_bad, hub_ok = _hub_rules(rel, rd(), manifests, credit_text)
        except OSError:
            hub_bad, hub_ok = [], None
        bad += hub_bad
        if ext in IMAGE_EXT:
            try:
                ga = _gameart_match(rd())
            except OSError:
                ga = None
            if ga:
                bad.append("GAME-ART picture (local use only, never public): matches %s - use the public set "
                           "D:\\zm_bo7_staging\\perk_icons_bo3\\public" % ga)
        if bad:
            sev, why = BLOCK, "; ".join(bad)
            if any(b.startswith("SECRET") for b in bad):
                why = "secret: " + why
        elif hub_ok and (ext in AUDIO_EXT or ext in IMAGE_EXT):
            sev, why = OK, hub_ok
        else:
            mr = _media_rule(name, ext, credited)
            if mr:
                sev, why = mr
            elif ext in TEXT_EXT or ext == "":
                why = {".gsc": "our GSC", ".gsh": "our GSC", ".csc": "our GSC", ".lua": "our Lua", ".py": "our Python",
                       ".pyw": "our Python"}.get(ext, "our text / data")
            elif ext in (".zip", ".7z", ".rar"):
                sev, why = WARN, "archive inside the release: scan it on its own"
            elif ext in (".exe", ".dll"):
                sev, why = WARN, "program file: only our own built tools (never a game / third-party DLL)"
            else:
                sev, why = WARN, "unknown file type: check it by hand"
        files.append({"path": rel, "sev": sev, "why": why})
        if sev == BLOCK:
            findings.append(_finding(BLOCK, rel, why))
        elif sev == WARN:
            findings.append(_finding(WARN, rel, why))
        if (ext in TEXT_EXT or name.lower() in SECRET_FILES) and not (sev == BLOCK and ext in BAD_EXT):
            try:
                _scan_text(rel, rd(), ext, findings)
            except OSError as ex:
                findings.append(_finding(WARN, rel, "could not read: %s" % ex))
    worst = max([RANK[f["sev"]] for f in findings] + [0])
    counts = {s: sum(1 for f in files if f["sev"] == s) for s in (OK, WARN, BLOCK)}
    return {"paths": [os.path.abspath(p) for p in paths], "files": files, "findings": findings,
            "counts": counts, "credited": credited, "code": worst,
            "verdict": {0: "PASS", 1: "PASS WITH WARNINGS", 2: "BLOCKED"}[worst]}


def format_report(rep, max_rows=60):
    out = ["PUBLISH SAFETY SCAN: %s" % rep["verdict"], "  scanned: " + "; ".join(rep["paths"]),
           "  files: %d  (ok %d, warn %d, block %d)  Kevin MacLeod credit line present: %s" % (
               len(rep["files"]), rep["counts"][OK], rep["counts"][WARN], rep["counts"][BLOCK],
               "yes" if rep["credited"] else "no")]
    for sev in (BLOCK, WARN):
        rows = [f for f in rep["findings"] if f["sev"] == sev]
        if not rows:
            continue
        out.append("")
        out.append("%s (%d):" % (sev, len(rows)))
        # group same reason to keep the report short
        groups = {}
        for f in rows:
            groups.setdefault(f["why"], []).append(f)
        shown = 0
        for why, fs in sorted(groups.items(), key=lambda kv: -len(kv[1])):
            if shown >= max_rows:
                out.append("  ... %d more reasons (see --json)" % (len(groups) - shown))
                break
            shown += 1
            ex = fs[0]
            where = ex["path"] + (":%d" % ex["line"] if ex.get("line") else "")
            more = "  (+%d more files)" % (len(fs) - 1) if len(fs) > 1 else ""
            out.append("  - %s  [%s]%s" % (why, where, more))
    out.append("")
    out.append({0: "Exit 0: nothing found. Safe to publish (the owner still approves the release).",
                1: "Exit 1: warnings only. Read them; fix or accept before publishing.",
                2: "Exit 2: BLOCKED. Remove the blocked files; do not publish this."}[rep["code"]])
    return "\n".join(out)


# ----------------------------------------------------------------------------------------------- old pubcheck
def import_check(tool_files, src=None, repo=None):
    """pubcheck.py: local tool modules a published tool imports that are NOT in the public repo copy."""
    src = src or HERE
    repo = repo or r"D:\zm_bo7_publish\dev_repo\tools_src\tools"
    local = {os.path.splitext(f)[0] for f in os.listdir(src) if f.endswith((".py", ".pyw"))}
    inrepo = {os.path.splitext(f)[0] for f in os.listdir(repo) if f.endswith((".py", ".pyw"))} if os.path.isdir(repo) else set()
    need, seen, todo = set(), set(), list(tool_files)
    while todo:
        f = os.path.basename(todo.pop())
        if f in seen:
            continue
        seen.add(f)
        p = os.path.join(src, f)
        try:
            tree = ast.parse(open(p, encoding="utf-8").read())
        except (OSError, SyntaxError, ValueError):
            continue
        for n in ast.walk(tree):
            mods = []
            if isinstance(n, ast.Import):
                mods = [a.name.split(".")[0] for a in n.names]
            elif isinstance(n, ast.ImportFrom) and n.module and n.level == 0:
                mods = [n.module.split(".")[0]]
            for m in mods:
                if m in local and m not in inrepo:
                    need.add(m)
                    todo.append(m + ".py" if os.path.exists(os.path.join(src, m + ".py")) else m + ".pyw")
    return sorted(need), sorted(os.path.join(src, f) for f in seen if os.path.exists(os.path.join(src, f)))


_DYN = []


def main(argv):
    import argparse
    ap = argparse.ArgumentParser(description="Publish safety scan (BLOCK game assets + secrets, WARN private info).")
    ap.add_argument("paths", nargs="*")
    ap.add_argument("--json", help="write the full report here")
    ap.add_argument("--imports", nargs="*", help="tool files: list local imports missing from the public repo, then scan them")
    ap.add_argument("--allow", nargs="*", default=[], help="file-name patterns accepted by the owner")
    ap.add_argument("--quiet", action="store_true")
    a = ap.parse_args(argv)
    paths = list(a.paths)
    if a.imports:
        need, files = import_check(a.imports)
        print("local modules imported but NOT in the public repo:", need or "none")
        paths += files + [os.path.join(HERE, m + ".py") for m in need if os.path.exists(os.path.join(HERE, m + ".py"))]
    if not paths:
        ap.error("give at least one path")
    rep = scan(paths, a.allow)
    if a.json:
        with open(a.json, "w", encoding="utf-8") as h:
            json.dump(rep, h, indent=1)
    print(format_report(rep, 12 if a.quiet else 60))
    return rep["code"]


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
