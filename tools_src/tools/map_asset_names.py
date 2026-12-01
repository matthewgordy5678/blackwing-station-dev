"""Look up names for hashed CoD model, image and material export filenames."""
import csv
import re


_HASH = re.compile(r"(?:(?P<prefix>xmodel_|ximage_|xmaterial_|material_|image_|model_|hash_|0x|#x))?"
                   r"(?P<digits>[0-9a-f]{1,16})", re.IGNORECASE)


def asset_hash(stem):
    match = _HASH.fullmatch(stem.strip())
    if not match:
        return None
    digits = match["digits"]
    if not match["prefix"] and len(digits) < 12:
        return None
    return int(digits, 16)


def load_names(paths, stems):
    """Read only requested IDs. Ambiguous names are omitted."""
    ids = {key for stem in stems if (key := asset_hash(stem)) is not None}
    if not ids:
        return {}
    found = {}
    ambiguous = set()
    for path in paths:
        with open(path, encoding="utf-8-sig", newline="") as stream:
            for row in csv.reader(stream):
                if len(row) < 2:
                    continue
                raw, name = row[0].strip(), row[1].strip()
                if not name or not re.fullmatch(r"(?:0x)?[0-9a-f]{1,16}", raw, re.IGNORECASE):
                    continue
                key = int(raw, 16)
                if key not in ids or key in ambiguous:
                    continue
                previous = found.get(key)
                if previous is not None and previous.casefold() != name.casefold():
                    ambiguous.add(key)
                    del found[key]
                else:
                    found[key] = name
    return found


def name_stem(name):
    return name.replace("\\", "/").rsplit("/", 1)[-1].casefold()


def apply_aliases(index, names):
    """Add a decoded filename as a lookup alias, using the original file path."""
    resolved = 0
    for stem, files in list(index.items()):
        name = names.get(asset_hash(stem))
        if not name:
            continue
        alias = name_stem(name)
        if alias and alias != stem:
            index.setdefault(alias, []).extend(files)
            resolved += len(files)
    return resolved


def matched_files(index, asset, names):
    stem = asset.casefold()
    name = names.get(asset_hash(stem))
    files = index.get(stem, [])
    if not name:
        return files
    combined = files + index.get(name_stem(name), [])
    return list({item["path"]: item for item in combined}.values())
