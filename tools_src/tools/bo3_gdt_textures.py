"""Resolve BO3 material colorMap -> image baseImage for offline art export."""
from collections import defaultdict
from pathlib import Path, PureWindowsPath
import re

HEADER = re.compile(r'^"([^"]+)"\s*\(\s*"(material|image)\.gdf"\s*\)\s*\{?$', re.I)
FIELD = re.compile(r'^"(colorMap|baseImage)"\s+"((?:\\.|[^"\\])*)"', re.I)


def index(root):
    values = defaultdict(set)
    for folder in ('texture_assets', 'art_assets', 'source_data'):
        for gdt in sorted((root / folder).rglob('*.gdt')):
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
