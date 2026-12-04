"""Resolve BO3 material colorMap -> image baseImage for offline art export."""
from collections import defaultdict
from pathlib import Path, PureWindowsPath
import re

HEADER = re.compile(r'^"([^"]+)"\s*\(\s*"(material|image)\.gdf"\s*\)\s*\{?$', re.I)
FIELD = re.compile(r'^"(colorMap|baseImage)"\s+"((?:\\.|[^"\\])*)"', re.I)
_INDEX_CACHE = {}
_SLOT_INDEX_CACHE = {}


def _gdt_files_and_signature(root):
    root = Path(root).resolve()
    files = []
    for folder in ('texture_assets', 'art_assets', 'source_data'):
        base = root / folder
        if base.is_dir(): files.extend(base.rglob('*.gdt'))
    files = tuple(sorted(set(p.resolve() for p in files)))
    signature = tuple((str(p), p.stat().st_mtime_ns, p.stat().st_size) for p in files if p.exists())
    return root, files, signature


def index(root):
    root, files, signature = _gdt_files_and_signature(root)
    cached = _INDEX_CACHE.get(str(root))
    if cached and cached[0] == signature:
        return cached[1]
    values = defaultdict(set)
    for gdt in files:
            active = None
            try:
                with gdt.open(encoding='utf-8-sig', errors='replace') as stream:
                    for line in stream:
                        line = line.strip()
                        match = HEADER.fullmatch(line)
                        if match:
                            active = (match[2].lower(), match[1].casefold())
                        elif line.startswith('}'):
                            active = None
                        elif active and (match := FIELD.match(line)):
                            if match[1].lower() == ('colormap' if active[0] == 'material' else 'baseimage'):
                                values[active].add(match[2].replace('\\', '/').replace('//', '/'))
            except OSError as exc:
                raise OSError(f'Could not read BO3 GDT {gdt}: {exc}') from exc
    _INDEX_CACHE[str(root)] = (signature, values)
    return values


def resolve_colours(root, material_names):
    """Return verified source paths; skip absent, ambiguous and non-local references."""
    root = Path(root).resolve()
    entries = index(root)
    out = {}
    for name in material_names:
        images = entries.get(('material', name.casefold()), ())
        if len(images) != 1:
            continue
        image = next(iter(images))
        sources = entries.get(('image', image.casefold()), ())
        if len(sources) != 1:
            continue
        relative = next(iter(sources))
        if not relative or PureWindowsPath(relative).anchor:
            continue
        path = (root / relative).resolve()
        if path.is_relative_to(root) and path.is_file() and path.stat().st_size:
            out[name] = str(path)
    return out


# --- GDT slot resolution (gdt_slots, tools_audit_3d.md item 9) ---------------
# Added by the gdt_slots upgrade; resolve_colours() above is UNCHANGED.
# Only "colorMap" / "baseImage" are confirmed GDT field names (repo-wide
# grep at build time found no normal/specular/emissive field name in any
# repo code, doc or test). The other slots below resolve NOTHING until
# the caller supplies a field map confirmed from a real GDT file
# (see probe_gdt_fields); slot names are never guessed.
import json as _json

# Field names verified in editable BO3 project GDT files (Blackwing project
# GDT scan, 2026-12-02). Roughness/metalness/emissive fields were not found in
# the sampled project and remain unverified instead of being guessed.
KNOWN_SLOTS = ("colour", "normal", "specular", "gloss", "alpha", "roughness", "emissive")
CONFIRMED_FIELD_MAP = {"colour": ["colorMap"], "normal": ["normalMap"],
                       "specular": ["specularMap"], "gloss": ["glossMap"],
                       "alpha": ["alphaMap"], "roughness": [], "emissive": []}
#: MTL keys the recovered slots feed (visual_bundle / model_convert).
SLOT_TO_MTL_KEY = {"colour": "map_kd", "normal": "map_bump",
                   "emissive": "map_ke", "specular": "map_ks", "gloss": "map_ns",
                   "alpha": "map_d"}
_ANY_FIELD = re.compile(r'^"([^"]+)"\s+"((?:\\.|[^"\\])*)"', re.I)
_FIELD_NAME = re.compile(r"^[A-Za-z][A-Za-z0-9_]*$")


def normalise_field_map(field_map):
    """Validate {slot: field | [field, ...]} -> {slot: [field, ...]}.

    None -> the confirmed map (colour only). Unknown slot names are
    accepted as custom slots; malformed names raise ValueError.
    """
    if field_map is None:
        return {s: list(f) for s, f in CONFIRMED_FIELD_MAP.items()}
    if not isinstance(field_map, dict):
        raise ValueError("field map must be a JSON object {slot: field | [field, ...]}")
    out = {}
    for slot, fields in field_map.items():
        if not isinstance(slot, str) or not slot:
            raise ValueError("field map slot names must be non-empty strings, got %r" % (slot,))
        if isinstance(fields, str):
            fields = [fields]
        if not isinstance(fields, (list, tuple)):
            raise ValueError("field map for slot %r must be a field name or a list of field names" % slot)
        for f in fields:
            if not isinstance(f, str) or not _FIELD_NAME.match(f):
                raise ValueError("field name %r for slot %r is not a plain identifier" % (f, slot))
        seen, uniq = set(), []
        for f in fields:
            if f.casefold() not in seen:
                seen.add(f.casefold())
                uniq.append(f)
        out[slot] = uniq
    return out


def load_field_map(path):
    """Load a field map from a JSON file (see normalise_field_map)."""
    with open(path, encoding="utf-8") as f:
        return normalise_field_map(_json.load(f))


def slot_status(field_map):
    """{slot: 'confirmed' | 'confirmed-by-user' | 'unverified' | 'custom'}."""
    status = {}
    for slot, fields in field_map.items():
        if slot in CONFIRMED_FIELD_MAP and fields and fields == CONFIRMED_FIELD_MAP[slot]:
            status[slot] = "confirmed"
        elif slot in KNOWN_SLOTS:
            status[slot] = "unverified" if not fields else "confirmed-by-user"
        else:
            status[slot] = "custom"
    for slot in KNOWN_SLOTS:
        status.setdefault(slot, "unverified")
    return status


def index_slots(root, field_map=None):
    """Index GDT files -> {(kind, name): {slot: {image-or-path, ...}}}.

    Generalises index(): material blocks collect the image name of
    every configured slot field; image blocks collect the baseImage
    source path under every slot (the slot distinction lives on the
    material side). Unconfigured fields are ignored.
    """
    root, files, signature = _gdt_files_and_signature(root)
    fields = normalise_field_map(field_map)
    cache_key=(str(root), tuple((k,tuple(v)) for k,v in sorted(fields.items())))
    cached=_SLOT_INDEX_CACHE.get(cache_key)
    if cached and cached[0]==signature: return cached[1]
    mat_field_to_slot = {}
    for slot, names in fields.items():
        for name in names:
            mat_field_to_slot.setdefault(name.casefold(), slot)
    values = defaultdict(lambda: defaultdict(set))
    for gdt in files:
            active = None
            try:
                with gdt.open(encoding='utf-8-sig', errors='replace') as stream:
                    for line in stream:
                        line = line.strip()
                        match = HEADER.fullmatch(line)
                        if match:
                            active = (match[2].lower(), match[1].casefold())
                        elif line.startswith('}'):
                            active = None
                        elif active and (m := _ANY_FIELD.match(line)):
                            fname, fvalue = m[1], m[2].replace('\\', '/').replace('//', '/')
                            if active[0] == 'material':
                                slot = mat_field_to_slot.get(fname.casefold())
                                if slot is not None:
                                    values[active][slot].add(fvalue)
                            elif fname.casefold() == 'baseimage':
                                for slot in fields:
                                    values[active][slot].add(fvalue)
            except OSError as exc:
                raise OSError(f'Could not read BO3 GDT {gdt}: {exc}') from exc
    _SLOT_INDEX_CACHE[cache_key]=(signature,values)
    return values


def resolve_slots(root, material_names, field_map=None):
    """Resolve every configured slot -> ({mat: {slot: abspath}}, report).

    Same safety rules as resolve_colours per slot: exactly one image,
    exactly one source, relative path only, inside root, file exists
    and non-empty. Unverified slots (no configured field name) are
    reported, never resolved from a guess. See gdt_slots.py for the
    standalone version of this function.
    """
    root = Path(root).resolve()
    fields = normalise_field_map(field_map)
    status = slot_status(fields)
    entries = index_slots(root, fields)
    resolved, skipped = {}, {}
    for name in material_names:
        mat_slots, mat_skipped = {}, {}
        for slot in fields:
            if not fields[slot]:
                mat_skipped[slot] = "unverified: no confirmed GDT field name"
                continue
            images = entries.get(('material', name.casefold()), {}).get(slot, ())
            if not images:
                mat_skipped[slot] = "no field in GDT"
                continue
            if len(images) != 1:
                mat_skipped[slot] = "ambiguous: %d images" % len(images)
                continue
            image = next(iter(images))
            sources = entries.get(('image', image.casefold()), {}).get(slot, ())
            if not sources:
                mat_skipped[slot] = "no source file"
                continue
            if len(sources) != 1:
                mat_skipped[slot] = "ambiguous: %d sources" % len(sources)
                continue
            relative = next(iter(sources))
            if not relative or PureWindowsPath(relative).anchor:
                mat_skipped[slot] = "non-local reference"
                continue
            path = (root / relative).resolve()
            if not path.is_relative_to(root) or not path.is_file() or not path.stat().st_size:
                mat_skipped[slot] = "missing or empty file"
                continue
            mat_slots[slot] = str(path)
        if mat_slots:
            resolved[name] = mat_slots
        if mat_skipped:
            skipped[name] = mat_skipped
    report = {"field_map": fields, "slot_status": status,
              "resolved": {n: sorted(s) for n, s in resolved.items()}, "skipped": skipped}
    return resolved, report


def probe_gdt_file(path):
    """List every field name in one GDT file, per block type.

    -> {"material": {field: {"spelling", "count", "examples"}}, "image": {...}}.
    Run this on a real GDT file to CONFIRM the normal / specular /
    emissive field names before putting them in a field map.
    """
    found = {"material": defaultdict(list), "image": defaultdict(list)}
    spelling = {}
    active = None
    with open(path, encoding="utf-8-sig", errors="replace") as stream:
        for line in stream:
            line = line.strip()
            match = HEADER.fullmatch(line)
            if match:
                active = match[2].lower()
            elif line.startswith("}"):
                active = None
            elif active and (m := _ANY_FIELD.match(line)):
                key = m[1].casefold()
                spelling.setdefault((active, key), m[1])
                found[active][key].append(m[2])
    out = {}
    for kind in ("material", "image"):
        out[kind] = {}
        for field, vals in sorted(found[kind].items()):
            out[kind][field] = {"spelling": spelling[(kind, field)],
                                "count": len(vals), "examples": [v[:80] for v in vals[:3]]}
    return out


def probe_gdt_fields(root):
    """Probe every GDT file under root -> merged per-block field table."""
    merged = {"material": {}, "image": {}, "files_scanned": 0}
    for folder in ('texture_assets', 'art_assets', 'source_data'):
        base = Path(root) / folder
        if not base.is_dir():
            continue
        for gdt in sorted(base.rglob("*.gdt")):
            merged["files_scanned"] += 1
            for kind in ("material", "image"):
                for field, info in probe_gdt_file(gdt)[kind].items():
                    slot = merged[kind].setdefault(field, {"spelling": info["spelling"],
                                                           "count": 0, "examples": []})
                    slot["count"] += info["count"]
                    for ex in info["examples"]:
                        if ex not in slot["examples"] and len(slot["examples"]) < 3:
                            slot["examples"].append(ex)
    return merged
