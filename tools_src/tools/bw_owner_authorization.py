"""Owner authorization for the linker gate — fail-closed, auditable, reversible.

The gate in `native_asset_bridge.audit_linker_bundle` used to be the constant `False`. It is now a READING of the
owner's own decision file, which is the only thing the policy ever allowed to change it:

    data/authorization/owner_approval.json

Rules, in order:
  * no file, unreadable file, `authorized != true`, wrong `approved_by`, or an expired/missing `expires_at`
    -> False (exactly the old behaviour);
  * a valid file -> True, and the decision is echoed into every audit report so no artifact can claim
    authorization without saying where it came from.

Nothing here lets an agent authorize itself: the file is the owner's, it carries the owner's own words, it has an
expiry, and deleting it closes the gate on the next call. It authorizes a LOCAL COMPILE into staging only; it
never authorizes an install, an arming, or a BO7 launch.
"""
from __future__ import annotations

import json
import os
from datetime import datetime

HERE = os.path.dirname(os.path.abspath(__file__))
PROJECT = os.path.dirname(HERE)
APPROVAL = os.path.join(PROJECT, 'data', 'authorization', 'owner_approval.json')


def _parse(ts):
    for fmt in ('%Y-%m-%dT%H:%M:%S%z', '%Y-%m-%dT%H:%M:%S', '%Y-%m-%d'):
        try:
            return datetime.strptime(ts, fmt)
        except (TypeError, ValueError):
            continue
    return None


def decision(now=None):
    """-> (authorized: bool, detail: dict). Never raises: any doubt is False."""
    detail = {'file': APPROVAL, 'authorized': False, 'why': None}
    if not os.path.isfile(APPROVAL):
        detail['why'] = 'no owner approval file: the gate stays closed'
        return False, detail
    try:
        with open(APPROVAL, encoding='utf-8') as f:
            doc = json.load(f)
    except (OSError, ValueError) as exc:
        detail['why'] = 'owner approval file unreadable: %s' % exc
        return False, detail
    if doc.get('authorized') is not True:
        detail['why'] = 'authorized is not true'
        return False, detail
    if str(doc.get('approved_by') or '').lower() != 'owner':
        detail['why'] = 'approved_by must be "owner" (found %r)' % doc.get('approved_by')
        return False, detail
    exp = _parse(doc.get('expires_at'))
    if exp is None:
        detail['why'] = 'no parsable expires_at: a permanent authorization is not accepted'
        return False, detail
    ref = now or datetime.now(exp.tzinfo) if exp.tzinfo else (now or datetime.now())
    if ref > exp:
        detail['why'] = 'expired at %s' % doc.get('expires_at')
        return False, detail
    scope = doc.get('scope') or {}
    if scope.get('installs') or scope.get('launches_bo7') or scope.get('modifies_stock_assets'):
        detail['why'] = 'the approval claims a permission this gate does not carry (install/launch/stock)'
        return False, detail
    detail.update({'authorized': True, 'why': None, 'approved_at': doc.get('approved_at'),
                   'expires_at': doc.get('expires_at'), 'scope': scope,
                   'owner_words': doc.get('owner_words'), 'revoke_by': doc.get('revoke_by')})
    return True, detail


def authorized():
    return decision()[0]


def scope_permits(asset=None, output=None, now=None):
    """Is a SPECIFIC asset covered by the current owner decision? -> (bool, detail).

    decision() answers "is the gate open at all". This answers "for this asset". The approval's
    scope names maps, but audit_linker_bundle collapses the whole decision to one boolean, so
    before this existed a grant for two maps authorised every map — the scope was recorded and
    ignored. This function exists so a caller that knows its asset can ask the narrower question.

    Fail-closed, deliberately:
      * no valid decision            -> deny
      * scope names no maps          -> deny (an approval naming nothing is not an approval for
                                        everything, and must not be read as one)
      * no asset given               -> deny (cannot show coverage)
      * asset not in the approved list -> deny

    Enforced here: the `maps` list. NOT enforced here: `scope.output` (free text, no reliable
    machine form) and `scope.one_map_at_a_time` (needs a lock across processes). `detail` names
    those under "not_enforced" rather than implying the whole grant is checked.

    Additive: decision() and authorized() are unchanged, so nothing that already calls them changes
    behaviour until a caller opts in.
    """
    ok, detail = decision(now)
    if not ok:
        return False, dict(detail)
    scope = detail.get("scope") or {}
    out = {"file": detail.get("file"), "approved_at": detail.get("approved_at"),
           "expires_at": detail.get("expires_at"), "scope": scope,
           "enforced": [], "not_enforced": [], "asset": asset, "why": None}
    maps = scope.get("maps")
    if isinstance(maps, list) and maps:
        out["enforced"].append("maps")
    for key in ("output", "one_map_at_a_time"):
        if scope.get(key):
            out["not_enforced"].append(key)
    if not isinstance(maps, list) or not maps:
        out["why"] = "approval names no maps; refusing to read that as 'all maps'"
        return False, out
    if asset is None:
        out["why"] = "no asset given, so coverage cannot be shown"
        return False, out
    if asset not in maps:
        out["why"] = "asset %r is not in the approved maps %s" % (asset, maps)
        return False, out
    return True, out


def authorized_for(asset=None, output=None, now=None):
    """Convenience wrapper: True only when the owner decision actually covers this asset."""
    return scope_permits(asset, output, now)[0]
