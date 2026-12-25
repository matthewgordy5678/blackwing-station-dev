"""bw_convert_spine -- the one job / checkpoint / ledger / report shape for every conversion lane.

Two lanes do the work: `tools/bw_uce.py` owns MAP conversion, and the universal layer in
`staged/ucc_1213/bw_unified_convert.py` owns WEAPON and CHARACTER. This module is the shared spine the brief
asks for and it contains no conversion logic at all -- it normalises what the lanes produce.

The identity, cache and stage vocabulary now come from **`tools/bw_conversion_job.py`**, the shared job
architecture authored in `staged/shared_conversion_1213/` (Codex 4's lane) and installed here unchanged:
one job identity, one cache identity that includes tool hashes, one status vocabulary, one resumable
checkpoint. This module adds only what is specific to reporting a Blackwing conversion: the report, the
ledger, and the adapter that reads each lane's own records.

    job          one asset, one content-addressed id, one folder
    identity     source hash + asset type + config + TOOL hashes (a stage is code, not data)
    checkpoint   stages with a canonical status and a cache key, resumable, written atomically
    ledger       dependencies in one schema, whatever lane measured them
    report       stages, counts, verdict, blockers, artifacts, dilution, authorization boundary

Canonical statuses (from bw_conversion_job, never renamed here):
    executed | cached | planned | gapped | delegated | blocked | unavailable | failed | skipped
`blocked` carries the owner's authorization gate; it never becomes `executed` by retrying.
"""
from __future__ import annotations

import hashlib
import json
import os
import time

import bw_conversion_job as J

SCHEMA_JOB = J.SCHEMA_JOB
SCHEMA_CHECKPOINT = J.SCHEMA_CHECKPOINT
SCHEMA_LEDGER = 'bw_dependency_ledger/2'
SCHEMA_REPORT = 'bw_conversion_report/2'

STAGE_STATUSES = J.STAGE_STATUSES
_OK = ('executed', 'cached', 'delegated')

# the lanes' own words -> the shared vocabulary
_UCE = {'done': 'executed', 'cached': 'cached', 'failed': 'failed', 'blocked': 'blocked', 'gated': 'blocked',
        'skipped': 'planned', 'running': 'planned', 'pending': 'planned'}
_UCC = {'executed': 'executed', 'cached': 'cached', 'delegated': 'delegated', 'planned': 'planned',
        'gapped': 'gapped', 'blocked': 'blocked', 'failed': 'failed', 'unavailable': 'unavailable',
        'skipped': 'skipped'}


def now():
    return time.strftime('%Y-%m-%dT%H:%M:%S')


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for c in iter(lambda: f.read(1 << 22), b''):
            h.update(c)
    return h.hexdigest()


def sha256_json(obj):
    return J.sha256_json(obj)


def read_json(path, default=None):
    try:
        with open(path, encoding='utf-8-sig') as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def write_json(path, obj):
    """atomic: a half-written checkpoint must never be readable as a finished stage."""
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    tmp = path + '.tmp'
    with open(tmp, 'w', encoding='utf-8') as f:
        json.dump(obj, f, indent=1)
    # UCE-1213: Windows can hold a file open for a moment (indexer, antivirus, another lane reading it), and
    # os.replace then raises PermissionError. Retry briefly instead of failing a whole conversion for it.
    last = None
    for attempt in range(6):
        try:
            os.replace(tmp, path)
            return
        except PermissionError as exc:
            last = exc
            time.sleep(0.15 * (attempt + 1))
    raise last


# ------------------------------------------------------------------ identity
TOOLS_USED = ('bw_uce', 'bw_uce_deps', 'bw_uce_resolve', 'bw_uce_verify', 'bw_conversion_checks',
              'bo3_own_map', 'bo3_own_map_script', 'own_map_fields', 'bw_conversion_job',
              'bw_convert_spine', 'bw_coll_build', 'bw_collision_auto', 'bw_native_collision_contract',
              'bw_converter_modules', 'own_map_collision_tiles', 're/bw_map_recipe',
              're/bw_geometry_builder', 're/bw_kino_coll3_build', 're/bo7_collision_boxes',
              're/bo7_native_map', 're/bo7_map_inspect')


def tool_hashes(tools_dir=None, names=TOOLS_USED):
    d = tools_dir or os.path.dirname(os.path.abspath(__file__))
    return J.tool_hashes(d, names)


def identity_for(asset_type, name, source_identity, config=None):
    """The shared cache identity: the same inputs AND the same tool code, or the cache does not apply."""
    return J.cache_identity(source_identity, asset_type, J.sha256_json(config or {}), tool_hashes())


def make_job_id(asset_type, name, source_identity, config=None):
    """Deterministic, and it keeps the human label in front: map_zm_asylum_<12 hex>.

    Tool hashes are deliberately NOT part of the job id: a tool upgrade must not fork a new job (the work is
    still the same asset), it must invalidate the STAGE cache inside it -- that is what `identity` is for.
    """
    key = J.sha256_json({'type': asset_type, 'name': name, 'source': source_identity, 'config': config or {}})
    return '%s_%s_%s' % (asset_type, (name or 'unnamed')[:28].replace(' ', '_'), key[:12])


# --------------------------------------------------------------------- job
class Job:
    def __init__(self, root, asset_type, name, source=None, config=None, job_id=None, source_identity=None):
        self.root = os.path.abspath(root)
        identity = source_identity
        if identity is None:
            identity = sha256_file(source) if (source and os.path.isfile(source)) else str(source)
        self.asset_type = asset_type
        self.name = name
        self.source = os.path.abspath(source) if source else None
        self.source_identity = identity
        self.config = dict(config or {})
        self.job_id = job_id or make_job_id(asset_type, name, identity, self.config)
        self.dir = os.path.join(self.root, self.job_id)
        self.checkpoint_path = os.path.join(self.dir, 'checkpoint.json')
        self.report_path = os.path.join(self.dir, 'conversion_report.json')
        self.ledger_path = os.path.join(self.dir, 'dependency_ledger.json')
        self.identity = identity_for(asset_type, name, identity, self.config)

    def ensure(self):
        os.makedirs(self.dir, exist_ok=True)
        return self

    # -- checkpoint (shared shape) -----------------------------------------
    def load_checkpoint(self):
        cp = read_json(self.checkpoint_path)
        if isinstance(cp, dict) and cp.get('schema') == J.SCHEMA_CHECKPOINT:
            return cp
        legacy = read_json(os.path.join(self.dir, 'lane_checkpoint.json')) or {}
        cp = J.new_checkpoint(self.job_id, self.source, self.source_identity, self.asset_type, self.config)
        cp['identity'] = self.identity
        if legacy:                                   # carry an older lane checkpoint's stages across
            for stage, rec in (legacy.get('stages') or {}).items():
                cp['stages'][stage] = {'stage': stage, 'status': norm_status(rec.get('status') or rec.get('state')),
                                       'key': None, 'at': rec.get('at') or rec.get('finished'),
                                       'detail': rec.get('detail') or ''}
        return cp

    def save_checkpoint(self, cp):
        os.makedirs(self.dir, exist_ok=True)
        cp['identity'] = self.identity
        cp['updated'] = now()
        write_json(self.checkpoint_path, cp)
        return cp

    def cache_key(self, stage, input_hash):
        return J.cache_key(stage, input_hash, self.identity)

    def can_resume(self, cp, stage, key):
        return J.checkpoint_can_resume(cp, stage, key)

    def set_stage(self, cp, stage, status, detail='', seconds=None, evidence=None, lane=None, key=None):
        rec = J.stage_result(stage, norm_status(status), detail=detail, seconds=seconds,
                             evidence=evidence or {}, lane=lane)
        cp.setdefault('stages', {})[stage] = {'stage': stage, 'status': rec['status'], 'level': rec['level'],
                                              'cacheable': rec['cacheable'], 'key': key, 'detail': detail,
                                              'seconds': seconds, 'evidence': evidence or {}, 'lane': lane,
                                              'at': now()}
        return self.save_checkpoint(cp)


# ---------------------------------------------------------------- normalise
def norm_status(status, lane='uce'):
    table = _UCC if lane == 'ucc' else _UCE
    s = table.get(str(status or '').lower())
    if s:
        return s
    return status if status in STAGE_STATUSES else 'planned'


def stages_from_uce(checkpoint):
    out = []
    for stage, rec in ((checkpoint or {}).get('stages') or {}).items():
        rec = rec or {}
        ev = rec.get('evidence') or {}
        out.append({'stage': stage, 'status': norm_status(rec.get('state') or rec.get('status'), 'uce'),
                    'detail': ev.get('why') or rec.get('detail') or '', 'seconds': rec.get('seconds'),
                    'key': rec.get('key'), 'guard': bool(rec.get('guard'))})
    return out


def stages_from_ucc(doc):
    out = []
    for row in (doc or {}).get('stages') or []:
        out.append({'stage': row.get('stage'), 'status': norm_status(row.get('status'), 'ucc'),
                    'detail': row.get('detail') or '', 'seconds': None, 'item': row.get('item'), 'key': None})
    return out


def ok(stages):
    return not any(s['status'] in ('failed', 'blocked') for s in stages)


# -------------------------------------------------------------------- ledger
def ledger_row(kind, item, state, why='', extra=None):
    row = {'kind': kind, 'item': item, 'state': state, 'why': why}
    if extra:
        row.update(extra)
    return row


def _dilution(rows):
    """exact vs substitute vs nothing-in-source, counted rather than described."""
    out = {'exact': 0, 'substitute': 0, 'none_in_source': 0, 'missing': 0, 'unresolved': 0}
    for r in rows:
        st = str(r.get('state') or '')
        if 'substitute' in st:
            out['substitute'] += 1
        elif st in ('exact', 'resolved'):
            out['exact'] += 1
        elif st in ('none', 'no_picture_in_source', 'covered_by_registration'):
            out['none_in_source'] += 1
        elif st == 'missing':
            out['missing'] += 1
        elif st == 'unresolved':
            out['unresolved'] += 1
    return out


def ledger_uce(led):
    """tools/bw_uce_deps.dependency_ledger -> the shared ledger schema, with exact/substitute counted."""
    led = led or {}
    rows = []
    for u in led.get('unresolved') or []:
        rows.append(ledger_row(u.get('kind'), u.get('item'), 'unresolved', u.get('why'), {'refs': u.get('refs')}))
    for r in led.get('resolved') or []:
        rows.append(ledger_row(r.get('kind'), r.get('item'), r.get('state') or 'resolved',
                               r.get('why') or '', {'what': r.get('what'), 'refs': r.get('refs')}))
    pics = led.get('pictures') or {}
    for _ in range(int(pics.get('original') or 0)):
        rows.append(ledger_row('picture', 'colour picture', 'exact', 'the source picture is on disk'))
    for _ in range(int(pics.get('substitute') or 0)):
        rows.append(ledger_row('picture', 'colour picture', 'substitute', 'a real picture of the same map stands in'))
    for _ in range(int(pics.get('missing') or 0)):
        rows.append(ledger_row('picture', 'colour picture', 'missing', 'nothing to draw with'))
    for _ in range(int(pics.get('no_picture_in_source') or 0)):
        rows.append(ledger_row('picture', 'colour picture', 'none_in_source', 'the source itself has none here'))
    if led.get('files'):
        for f in led['files']:
            rows.append(ledger_row('file', f.get('path'), 'exact' if f.get('exists') else 'missing',
                                   f.get('role') or '', {'sha256': f.get('sha256'), 'bytes': f.get('bytes')}))
    return {'schema': SCHEMA_LEDGER, 'lane': 'map', 'map': led.get('map'), 'rows': rows,
            'unresolved_count': led.get('unresolved_count', 0), 'resolved_count': led.get('resolved_count', 0),
            'dilution': _dilution(rows), 'source': led.get('sources')}


def ledger_ucc(evidence):
    ev = evidence or {}
    rows = []
    for miss in ev.get('missing') or []:
        rows.append(ledger_row('dependency', str(miss), 'unresolved', ev.get('detail') or ''))
    for r in ev.get('resolved') or []:
        rows.append(ledger_row('dependency', str(r), 'exact', ''))
    return {'schema': SCHEMA_LEDGER, 'lane': 'asset', 'rows': rows,
            'unresolved_count': len(ev.get('missing') or []), 'dilution': _dilution(rows), 'source': ev}


# -------------------------------------------------------------------- report
def build_report(job, stages, counts=None, verdict=None, blockers=None, artifacts=None,
                 ledger=None, lane=None, notes=None, fidelity=None):
    artefacts = {}
    for p in artifacts or []:
        if p and os.path.isfile(p):
            key = os.path.relpath(p, job.dir) if os.path.abspath(p).startswith(job.dir) else p
            artefacts[key] = {'bytes': os.path.getsize(p), 'sha256': sha256_file(p)}
    bad = [s for s in stages if s.get('status') not in _OK]
    if verdict is None:
        statuses = {s.get('status') for s in bad}
        if 'failed' in statuses:
            verdict = 'FAIL'
        elif 'blocked' in statuses:
            verdict = 'GATED'
        else:
            verdict = 'PASS' if stages and not bad else 'INCOMPLETE'
    dil = (ledger or {}).get('dilution') or {}
    doc = {'schema': SCHEMA_REPORT, 'architecture': J.SCHEMA_JOB, 'job_id': job.job_id,
           'asset_type': job.asset_type, 'name': job.name, 'source': job.source,
           'identity': job.identity, 'generated': now(), 'lane': lane, 'verdict': verdict,
           'stages': stages, 'counts': counts or {},
           'blockers': blockers or [{'stage': s.get('stage'), 'status': s.get('status'), 'detail': s.get('detail')} for s in bad],
           'artifacts': artefacts, 'ledger': ledger or {},
           'dilution': dil,
           'fidelity': fidelity or {'state': 'not_measured',
                                    'why': 'no fidelity comparison ran for this conversion'},
           'authorization': {'execution_authorized': False,
                             'chokepoints': [
                                 {'file': 'tools/native_asset_bridge.py', 'line': 48,
                                  'fact': 'execution_authorized is hard-coded False and never reassigned'},
                                 {'file': 'tools/custom_ff_core.py', 'line': 384,
                                  'fact': 'refuses before executing the unverified linker'},
                                 {'file': 'tools/custom_ff_core.py', 'line': 1373,
                                  'fact': 'refuses before creating the build directory'}],
                             'note': 'the owner boundary; nothing here changes it'},
           'notes': notes or []}
    return doc


def write_report(job, report):
    write_json(job.report_path, report)
    return job.report_path


def read_report(job):
    return read_json(job.report_path)


def list_jobs(root, asset_type=None):
    out = []
    if not os.path.isdir(root):
        return out
    for name in sorted(os.listdir(root)):
        d = os.path.join(root, name)
        if not os.path.isdir(d):
            continue
        rep = read_json(os.path.join(d, 'conversion_report.json'))
        if not rep:
            continue
        if asset_type and rep.get('asset_type') != asset_type:
            continue
        out.append(rep)
    return out
