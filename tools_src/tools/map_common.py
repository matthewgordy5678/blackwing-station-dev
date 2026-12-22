"""map_common.py (12-22): small helpers the map tools share. Before this every tool had its own copy.
Standard library only, so every tool and every EXE can use it."""
import json
import re


def load_json(path):
    """-> (data, error-string-or-None)."""
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f), None
    except (OSError, ValueError) as e:
        return None, "could not read %s: %s" % (path, e)


def room_ids(proj):
    return [r["id"] for r in (proj.get("rooms") or []) if isinstance(r, dict) and r.get("id")]


def read_look_score(path):
    """Cached look-alike score file -> (score dict|None, error-or-None). Each tool finds the path its own way."""
    if not path:
        return None, "no look-alike score file known (no project path)"
    data, err = load_json(path)
    if err:
        return None, err
    if not isinstance(data, dict) or not isinstance(data.get("rooms"), list):
        return None, "%s is not a look-alike score file (no rooms list)" % path
    data = dict(data)
    data.setdefault("path", path)
    return data, None


def letters(n):
    """a perk or prop name as lower-case letters only"""
    return re.sub(r"[^a-z]", "", str(n or "").lower())


def measured_base(base, host, measured_file):
    """host entities at match start -> (number, where it is from): the value measured in the game (host_measured.json) when it is higher"""
    base = int(base)
    try:
        with open(measured_file, encoding="utf-8") as f:
            seen = int(json.load(f).get("hosts", {}).get(host, {}).get("base", 0) or 0)
        if seen > base:
            return seen, "host_measured.json"
    except (OSError, ValueError, TypeError, KeyError, AttributeError):
        pass
    return base, "budget.base"
