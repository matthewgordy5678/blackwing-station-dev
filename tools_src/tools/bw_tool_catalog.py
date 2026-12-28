"""Local tool inventory shared by Station and the studios. Listing never imports a tool."""
import ast
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import time
import uuid

SKIP = {'augments_maker', 'box_maker', 'bw_hand_button'}
EXTRA = {
    'bw_one_click': 'remaster upscale lighting textures colors colours preview missing objects scan maps ghosts',
    'movement_tool': 'all enemies aliens animation skeleton clips ghosts extinction batch',
    'bw_take_all': 'extract export models weapons characters',
    'bw_universal_port': 'convert models port assets weapons',
    'bw_fidelity_report': 'compare graphics errors missing',
    'bw_visual_fidelity': 'before after compare screenshots lighting quality',
    'texture_tool': 'upscale images dds normals roughness albedo',
    'fx_lighting_maker': 'sun shadows fog effects',
    'weapon_maker': 'weapons guns',
    'bw_all_tools': 'everything studios',
}
HELPERS = {
    'bw_one_click': ('bw_one_click.py', 'map_port/pipeline.py', 'map_port/visuals.py', 'map_port/preview.py', 'bw_object_audit.py'),
    'movement_tool': ('bw_movement.py', 'bw_enemy_all.py'),
    'bw_map_studio': ('bw_studio_host.py', 'bw_embed.py'),
    'bw_character_studio': ('bw_studio_host.py', 'bw_embed.py'),
    'bw_all_tools': ('bw_studio_host.py', 'bw_embed.py'),
}
FILTERS = ('All tools', 'Pinned', 'Recent', 'Open', 'Needs attention')


def key_ok(key):
    return isinstance(key, str) and re.fullmatch('[A-Za-z0-9_]+', key) is not None


def read_groups(path, fields):
    """Read literal menu data only. Never run top-level code while scanning."""
    tree = ast.parse(Path(path).read_bytes(), str(path))
    values = {}
    for n in tree.body:
        if isinstance(n, ast.Assign) and len(n.targets) == 1 and isinstance(n.targets[0], ast.Name):
            key = n.targets[0].id
            if key in fields:
                value = ast.literal_eval(n.value)
                if key == 'BESIDE':
                    if not isinstance(value, (set, list, tuple)) or not all(map(key_ok, value)):
                        raise ValueError('Invalid BESIDE entries')
                else:
                    for head, note, rows in value:
                        if not isinstance(head, str) or not isinstance(note, str):
                            raise ValueError('Invalid group name')
                        for k, name, sub, icon, tags in rows:
                            if not key_ok(k) or not isinstance(icon, int) or not all(isinstance(t, str) for t in (name, sub, tags)):
                                raise ValueError('Invalid tool description')
                values[key] = value
    return values


def registry(folder):
    rows = {}
    for file in sorted((Path(folder) / 'registry').glob('*.json')):
        try:
            item = json.loads(file.read_bytes())
            if not isinstance(item, dict):
                continue
            name = Path(str(item.get('script', '')).replace('\\', '/')).name
            if name.endswith('.pyw') and key_ok(name[:-4]):
                rows[name[:-4]] = item
        except (OSError, ValueError):
            continue
    return rows


def discover(folder, first=(), others=(), studios=('bw_character_studio', 'bw_map_studio'), hide=()):
    """Result is a list of studio groups, beside-window keys, and any unreadable group definitions."""
    folder = Path(folder)
    errors, sections, beside = [], [], set()
    seen = SKIP | set(hide)
    def data(key, fields):
        try:
            return read_groups(folder / (key + '.pyw'), fields)
        except (OSError, ValueError, SyntaxError, TypeError) as e:
            errors.append('%s - %s' % (key, e))
            return {}

    if not first:
        menu = data('bw_all_tools', ('FIRST', 'OTHERS'))
        first, others = menu.get('FIRST', ()), menu.get('OTHERS', ())
    groups = list(first)
    for key in studios:
        src = data(key, ('GROUPS', 'BESIDE'))
        beside.update(src.get('BESIDE', ()))
        label = 'Characters' if key == 'bw_character_studio' else 'Maps'
        for head, note, rows in src.get('GROUPS', ()):
            groups.append((label + ' · ' + head, note, rows))
    for head, note, rows in groups + list(others):
        unique = []
        for row in rows:
            if len(row) == 5 and key_ok(row[0]) and row[0] not in seen:
                unique.append(row)
                seen.add(row[0])
        if unique:
            sections.append((head, note, unique))
    reg = registry(folder)
    more = []
    for k in sorted(({p.stem for p in folder.glob('*.pyw')} | set(reg)) - seen):
        if key_ok(k):
            info = reg.get(k, {})
            title = str(info.get('name') or k.removeprefix('bw_').replace('_', ' ').title()).removeprefix('Blackwing ')
            sub = str(info.get('description') or 'Local tool · ' + k + '.pyw').partition('\n')[0][:120]
            more.append((k, title, sub, 0xE710, str(info.get('category') or '')))
    if more:
        sections.append(('More tools', 'Discovered in this workspace', more))
    return sections, beside, errors


def station_groups(folder, shortcuts):
    """Keep existing names and order, adding every other tool exactly once."""
    primary = [(title, '', [(f[:-4], name, sub, 0, '') for f, name, sub in rows]) for title, rows in shortcuts]
    source, _, errors = discover(folder)
    lookup = {k: ' '.join((name, sub, more, title)) for title, _, rows in source for k, name, sub, _, more in rows}
    out, seen = [], set()
    for title, note, rows in primary + source:
        keep = []
        for k, name, sub, icon, tags in rows:
            if key_ok(k) and k not in seen:
                keep.append((k, name, sub, icon, lookup.get(k, tags)))
                seen.add(k)
        if keep:
            out.append((title, note, keep))
    return out, errors


def words(text):
    return ' '.join(re.findall(r'[^\W_]+', text.casefold()))


def matches(query, group, row):
    k, title, sub, _, tags = row
    text = words(' '.join((k, title, sub, tags, group, EXTRA.get(k, ''))))
    compact = text.replace(' ', '')
    return all(w in text or w in compact for w in words(query).split())


def direct_imports(contents):
    """Find unconditional workbench imports without resolving or running third-party packages."""
    for node in ast.parse(contents).body:
        if isinstance(node, ast.Import):
            names = [a.name for a in node.names]
        elif isinstance(node, ast.ImportFrom) and node.module and not node.level:
            names = [node.module]
        else:
            continue
        for name in names:
            if not key_ok(name):
                continue
            yield name


def problem(folder, key, syntax=True, cache=None, verified=None):
    if not key_ok(key):
        return 'Invalid tool name'
    folder = Path(folder).resolve()
    todo = [key + '.pyw', *HELPERS.get(key, ())]
    for rel in todo:
        if cache is not None and rel in cache:
            continue
        p = folder / rel
        try:
            if not p.resolve().is_relative_to(folder):
                return rel + ' points outside the tools folder'
            if not p.is_file():
                return 'Missing ' + rel
            if syntax:
                contents = p.read_bytes()
                if not contents.strip():
                    return 'Empty file ' + rel
                previous = verified.get(p) if verified is not None else None
                digest = hashlib.sha256(contents).digest() if verified is not None else None
                if previous and previous[0] == digest:
                    imports = previous[1]
                else:
                    compile(contents, rel, 'exec', dont_inherit=True)
                    imports = tuple(direct_imports(contents)) if rel.endswith('.pyw') else ()
                    if verified is not None:
                        verified[p] = (digest, imports)
                for name in imports:
                    path = folder / (name + '.py')
                    if path.is_file() or ((name.startswith('bw_') or name.endswith('_core')) and not (folder / name).is_dir()):
                        todo.append(path.name)
                if not rel.endswith('.pyw') and cache is not None:
                    cache.add(rel)
        except SyntaxError as exc:
            return '%s line %s · %s' % (rel, exc.lineno, exc.msg)
        except (ValueError, OSError, RuntimeError) as exc:
            return '%s · %s' % (rel, exc)
    return ''


def check(folder, keys, verified=None):
    checked_helpers = set()
    return {k: error for k in keys if (error := problem(folder, k, cache=checked_helpers, verified=verified))}


def write_manifest(folder, groups, problems):
    """Station 2 PC import. Keep paths, user preferences and exception details private."""
    records = []
    for group, _, rows in groups:
        for key, title, _, _, _ in rows:
            failed = key in problems
            message = "Review file errors in Station on this PC." if failed else "Local file check passed. Runtime unverified."
            # The hub treats a missing status or an empty findings list as a verified tool.
            records.append(dict(relPath="tools/" + key + ".pyw", name=title, category=group, ext=".pyw",
                                status="error" if failed else "needs-manual-upgrade", readinessScore=0,
                                summary=message, findings=[dict(ruleId="DESKTOP-FILES", message=message,
                                                                severity="error" if failed else "info", autoFixable=False)]))
    doc = dict(schema="blackwing-all-tools-manifest/1", generatedAt=datetime.now(timezone.utc).isoformat(),
               mode="desktop-file-check", tools=records, totalTools=len(records), upgradedTools=0)
    dest = Path(folder).parent / "exports" / "tool_checks" / "blackwing_all_tools_manifest.json"
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix("." + uuid.uuid4().hex + ".tmp")
    tmp.write_text(json.dumps(doc, indent=2), encoding="utf-8")
    os.replace(tmp, dest)
    return dest


class Library:
    """One local file per preference, so two open studios do not overwrite each other."""
    def __init__(self, folder):
        self.folder = Path(folder).parent / 'exports' / 'tool_preferences'
        self.reload()

    def reload(self):
        self.pins, self.recent = set(), {}
        try:
            entries = list(self.folder.glob('*.json'))
        except OSError:
            return
        for p in entries:
            try:
                key, kind = p.stem.rsplit('.', 1)
                if not key_ok(key):
                    continue
                v = json.loads(p.read_bytes())
                if kind == 'pin' and v is True:
                    self.pins.add(key)
                if kind == 'recent' and type(v) is int and v > 0:
                    self.recent[key] = v
            except (OSError, ValueError):
                continue

    def _write(self, key, kind, value):
        if not key_ok(key):
            raise ValueError('Invalid tool name')
        self.folder.mkdir(parents=True, exist_ok=True)
        path = self.folder / (key + '.' + kind + '.json')
        temp = path.with_suffix('.' + uuid.uuid4().hex + '.tmp')
        temp.write_text(json.dumps(value), encoding='utf-8')
        os.replace(temp, path)

    def toggle(self, key):
        self.reload()
        self._write(key, 'pin', key not in self.pins)
        self.pins.symmetric_difference_update({key})

    def opened(self, key):
        stamp = time.time_ns()
        self._write(key, 'recent', stamp)
        self.recent[key] = stamp

    def quick(self, groups, count=2):
        """Pinned first, then recent. Never launch a name from the preference store directly."""
        candidates = {k: title for _, _, rows in groups for k, title, *_ in rows
                      if k in self.pins or k in self.recent}
        order = sorted(candidates, key=lambda k: (k not in self.pins, -self.recent.get(k, 0), candidates[k]))
        return [(k, candidates[k]) for k in order[:count]]

    def select(self, groups, query='', mode='All tools', opened=(), problems=None):
        result = []
        for title, note, rows in groups:
            visible = []
            for row in rows:
                k = row[0]
                if mode == 'Pinned' and k not in self.pins or mode == 'Recent' and k not in self.recent:
                    continue
                if mode == 'Open' and k not in opened or mode == 'Needs attention' and k not in (problems or {}):
                    continue
                if matches(query, title, row):
                    visible.append(row)
            if visible:
                result.append((title, note, visible))
        if mode == 'Recent' and result:
            rows = [r for _, _, items in result for r in items]
            return [('Recently opened', '', sorted(rows, key=lambda r: -self.recent[r[0]])[:12])]
        return result
