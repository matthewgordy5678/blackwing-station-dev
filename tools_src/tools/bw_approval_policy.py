r"""Blackwing owner approval policy - configurable auto-approval for SAFE OFFLINE operations.

v1 (Kilo, 2026-12-06): fixed PREAUTHORIZED / SENSITIVE sets, requires_approval(action) -> bool.
v2 (Claude infrastructure session, 2026-12-14): the owner can tune which routine offline actions run without
asking, per action and with conditions, in data\approval_policy.json. The owner-only gates from AGENTS.md
can NEVER be unlocked by configuration: a config entry that tries is ignored and reported as a violation.

Verdicts from evaluate(action, context):
    auto_approved   safe, offline, inside allowed folders, conditions met -> agent may proceed and log it
    deferred        safe action but not now (BO7 running / BO7 state unknown, heavy work while gaming)
    requires_owner  owner-only gate, unknown action, or a condition failed in a way only the owner can waive
    denied          target inside a protected location (game install, mods, protected binaries)

context keys (all optional):
    paths        list of files/folders the action writes          network   True if it reaches the network
    heavy        True for builds/renders/long suites               service   service name (restart_service)
    bo7_running  True only (forces "deferred"); False is ignored      agent     who asks (audit only)

Backward compatible: requires_approval(action) and policy() keep their v1 meaning (True unless auto-approved).
Stricter than v1 on purpose: `trusted_dependency` and `free_model_download` install software, which AGENTS.md
reserves for the owner, so they now require the owner.

CLI:
    py -3.12 tools\bw_approval_policy.py policy
    py -3.12 tools\bw_approval_policy.py validate [--config PATH]
    py -3.12 tools\bw_approval_policy.py check --action run_tests [--path P ...] [--heavy] [--network]
                                               [--service bridge] [--agent NAME] [--record]
Exit codes for check: 0 auto_approved, 3 deferred, 4 requires_owner, 5 denied, 2 usage error.
"""
from __future__ import annotations

import datetime
import hashlib
import json
import os
import re
import sys
import unicodedata
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional

HERE = Path(__file__).resolve().parent
PROJECT = HERE.parent
CONFIG = PROJECT / "data" / "approval_policy.json"
AUDIT = PROJECT / "data" / "approval_decisions.jsonl"
AUDIT_MAX_BYTES = 5 * 1024 * 1024
SCHEMA = "blackwing.approval_policy/2"


def _fold(name: Any) -> str:
    """NFKC + casefold with invisible/control characters (zero-width space etc., category Cf/Cc) removed."""
    t = unicodedata.normalize("NFKC", str(name))
    t = "".join(ch for ch in t if unicodedata.category(ch) not in ("Cf", "Cc"))
    return t.strip().casefold()


_NAME_OK = re.compile(r"^[a-z0-9_]+$")


def _valid_name(folded: str) -> bool:
    return bool(_NAME_OK.match(folded))


def _strip_stream(path: str) -> str:
    """C:\\x\\f.json:evil:$DATA -> C:\\x\\f.json (NTFS alternate data stream suffix)."""
    drive = path[:2] if len(path) > 1 and path[1] == ":" else ""
    return drive + path[len(drive):].split(":")[0]

# v1 names kept so old callers keep working.
PREAUTHORIZED = {"code_change", "bug_fix", "run_tests", "build_app", "create_backup", "restart_service"}

# Owner-only (AGENTS.md "Owner approval stays mandatory"). Configuration can never auto-approve these.
HARD_GATED = {
    "paid_purchase", "credential_exposure", "credential_change", "token_issue", "security_bypass",
    "destructive_delete", "external_publish", "public_network_exposure", "system_install_uac",
    "software_install", "trusted_dependency", "free_model_download", "system_setting_change",
    "bo7_launch", "bo7_mod_install", "game_file_change", "firewall_change", "autostart_change",
}
SENSITIVE = HARD_GATED  # v1 name
HARD_GATED_FOLDED = {_fold(a) for a in HARD_GATED}

# Locations nothing may auto-write. Config may ADD to this list, never remove from it.
PROTECTED_ROOTS_DEFAULT = (
    str(PROJECT.parent / "cod25"),          # the BO7 install (C:\BO7 Kronos\cod25) incl. kronos\mods
    r"C:\Program Files (x86)\Steam\steamapps\common",
    r"C:\Program Files\Steam\steamapps\common",
    r"C:\Windows",
    r"C:\Program Files",
    r"C:\Program Files (x86)",
)
def _startup_folder() -> str:
    return os.path.join(os.environ.get("APPDATA", r"C:\Users\Default\AppData\Roaming"),
                        r"Microsoft\Windows\Start Menu\Programs\Startup")


# The gate's own files: an agent must never be able to rewrite its own permissions.
def self_protected() -> List[str]:
    return [str(Path(__file__).resolve()), str(CONFIG), str(AUDIT)]


OWNER_WORDS = ("launch", "install", "delete", "purchase", "credential", "token", "firewall", "autostart",
               "publish", "bypass", "exposure")
PROTECTED_NAME_MARKERS = ("cod25", "call of duty", "kronos\\mods", "kronoslauncher")

DEFAULT_CONFIG: Dict[str, Any] = {
    "schema": SCHEMA,
    "about": "Owner-tunable auto-approval for routine OFFLINE work. Owner-only gates in bw_approval_policy."
             "HARD_GATED cannot be enabled here.",
    "allowed_roots": [
        str(PROJECT),
        r"E:\Blackwing_Temp",
        r"F:\Blackwing_Backups",
    ],
    "extra_protected_roots": [],
    "allowed_services": ["bridge", "relay"],
    "actions": {
        "code_change":     {"auto": True, "offline_only": True, "paths_required": True},
        "bug_fix":         {"auto": True, "offline_only": True, "paths_required": True},
        "create_backup":   {"auto": True, "offline_only": True, "paths_required": True},
        "run_tests":       {"auto": True, "offline_only": True, "defer_heavy_while_gaming": True},
        "build_app":       {"auto": True, "offline_only": True, "defer_heavy_while_gaming": True,
                            "always_heavy": True},
        "restart_service": {"auto": True, "offline_only": True, "services_only": True},
        "staged_change":   {"auto": True, "offline_only": True, "paths_required": True},
        "write_report":    {"auto": True, "offline_only": True, "paths_required": True},
    },
}


# ------------------------------------------------------------------ config
def _norm(p: str) -> str:
    return os.path.normcase(os.path.abspath(str(p))).rstrip("\\/")


def _inside(path: str, root: str) -> bool:
    p, r = _norm(path), _norm(root)
    return p == r or p.startswith(r + os.sep)


def load_config(path: Optional[Path] = None) -> Dict[str, Any]:
    """Config file merged over defaults. A missing or broken file falls back to the defaults (reported)."""
    path = Path(path) if path else CONFIG
    cfg = json.loads(json.dumps(DEFAULT_CONFIG))
    cfg["_source"] = "defaults"
    if path.is_file():
        try:
            user = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as e:
            cfg["_load_error"] = "%s: %s" % (type(e).__name__, e)
            return cfg
        if not isinstance(user, dict):
            cfg["_load_error"] = "config is not a JSON object"
            return cfg
        for key in ("allowed_roots", "extra_protected_roots", "allowed_services"):
            if isinstance(user.get(key), list) and all(isinstance(x, str) for x in user[key]):
                cfg[key] = list(user[key])
        if isinstance(user.get("actions"), dict):
            for name, rule in user["actions"].items():
                if isinstance(name, str) and isinstance(rule, dict):
                    merged = dict(cfg["actions"].get(name, {}))
                    merged.update(rule)
                    cfg["actions"][name] = merged
        cfg["_source"] = str(path)
    return cfg


def validate_config(cfg: Dict[str, Any]) -> List[str]:
    """Problems an owner should fix. Hard-gated actions marked auto are violations (and are ignored)."""
    problems = []
    if cfg.get("_load_error"):
        problems.append("config_unreadable: " + cfg["_load_error"])
    for name, rule in cfg.get("actions", {}).items():
        f = _fold(name)
        if rule.get("auto") is True and not _valid_name(f):
            problems.append("config_violation: action name %r must be letters, digits, underscore only" % name)
        elif rule.get("auto") is True and f != name:
            problems.append("config_violation: action name %r contains invisible or non-canonical characters" % name)
        for key in ("auto", "offline_only", "paths_required", "services_only", "defer_heavy_while_gaming",
                    "always_heavy"):
            if key in rule and not isinstance(rule[key], bool):
                problems.append("config_violation: %s.%s must be true or false, not %r" % (name, key, rule[key]))
        if rule.get("auto") is True and (f in HARD_GATED_FOLDED or any(w in f for w in OWNER_WORDS)):
            problems.append("config_violation: %s looks owner-only and cannot be auto-approved" % name)
        if rule.get("auto") is True and rule.get("offline_only") is False:
            problems.append("config_violation: %s auto-approval must stay offline_only" % name)
        if rule.get("auto") is True and rule.get("defer_heavy_while_gaming") is False and \
                (rule.get("always_heavy") is True or "build" in f):
            problems.append("config_violation: %s must defer heavy work while BO7 runs" % name)
    for root in cfg.get("allowed_roots", []):
        r = os.path.realpath(root)
        parts = [x for x in _norm(r).split(os.sep) if x]
        if len(parts) < 2:
            problems.append("config_violation: allowed root %s is a whole drive or top-level folder" % root)
        for prot in protected_roots(cfg):
            if _inside(r, prot) or _inside(prot, r):
                problems.append("config_violation: allowed root %s overlaps protected %s" % (root, prot))
        if any(m in _norm(root) for m in PROTECTED_NAME_MARKERS):
            problems.append("config_violation: allowed root %s names a game/mod location" % root)
    return problems


def protected_roots(cfg: Dict[str, Any]) -> List[str]:
    return list(PROTECTED_ROOTS_DEFAULT) + [_startup_folder()] + \
        [r for r in cfg.get("extra_protected_roots", []) if isinstance(r, str)]


def config_hash(cfg: Dict[str, Any]) -> str:
    clean = {k: v for k, v in cfg.items() if not k.startswith("_")}
    return hashlib.sha256(json.dumps(clean, sort_keys=True).encode("utf-8")).hexdigest()[:16]


# ------------------------------------------------------------------ probes
def _hard_linked(path: str) -> bool:
    try:
        return os.path.isfile(path) and os.stat(path).st_nlink > 1
    except OSError:
        return False


def detect_bo7_running() -> Optional[bool]:
    """True / False, or None when it cannot be determined (callers must treat None as 'maybe running')."""
    try:
        sys.path.insert(0, str(HERE))
        import bw_gaming_mode  # existing read-only process probe (tasklist)
        try:
            import bw_proc_snapshot  # ~0.2 s Toolhelp snapshot, no subprocess; None = unknown -> fall back
            fast = bw_proc_snapshot.any_running(bw_gaming_mode.BO7_PROCESS)
            if fast is not None:
                return fast
        except Exception:
            pass
        rows = bw_gaming_mode.procs()
        if not rows:
            return None  # tasklist failed or returned nothing: unknown, not "closed"
        return any(bw_gaming_mode.BO7_PROCESS in n.lower() for n, _ in rows)
    except Exception:
        return None


# ------------------------------------------------------------------ decision
def evaluate(action: str, context: Optional[Dict[str, Any]] = None, cfg: Optional[Dict[str, Any]] = None,
             record: bool = False, audit_path: Optional[Path] = None) -> Dict[str, Any]:
    ctx = dict(context or {})
    cfg = cfg if cfg is not None else load_config()
    reasons: List[str] = []
    verdict = "auto_approved"
    if not isinstance(action, str):
        action_raw, action = repr(action)[:64], ""
    else:
        action_raw, action = action, _fold(action)
    # lookalike/case variants of an owner-only name stay owner-only
    rule = cfg.get("actions", {}).get(action)
    if rule is None:
        for k, v in cfg.get("actions", {}).items():
            if _fold(k) == action:
                rule = v
                break
    if not action:
        verdict, reasons = "requires_owner", ["empty_or_invalid_action"]
    elif not _valid_name(action):
        verdict, reasons = "requires_owner", ["invalid_action_name_characters"]
    elif action in HARD_GATED_FOLDED or any(w in action for w in OWNER_WORDS):
        verdict, reasons = "requires_owner", ["owner_only_gate"]
        if rule and rule.get("auto"):
            reasons.append("config_violation_ignored")
    elif not rule or rule.get("auto") is not True:
        verdict, reasons = "requires_owner", ["not_auto_approvable" if rule else "unknown_action"]
    else:
        raw_paths = ctx.get("paths")
        if raw_paths is None:
            raw_paths = []
        if not isinstance(raw_paths, (list, tuple)) or not all(isinstance(x, (str, os.PathLike)) for x in raw_paths):
            raw_paths = []
            verdict = "requires_owner"; reasons.append("paths_must_be_a_list_of_strings")
        paths = [os.fspath(x) for x in raw_paths]
        if ctx.get("network") is not False and ctx.get("network") is not None:
            verdict = "requires_owner"; reasons.append("network_use_not_offline")
        if rule.get("paths_required") and not paths:
            verdict = "requires_owner"; reasons.append("no_target_paths_declared")
        prot = protected_roots(cfg)
        for p in paths:
            p = _strip_stream(p)         # name:stream is the same file
            if not os.path.isabs(p):
                # relative paths are never auto-approved (they would mean "wherever the caller's cwd is"); they are still
                # judged against the project so a "..\cod25" style escape is DENIED rather than merely refused
                if verdict != "denied":
                    verdict = "requires_owner"
                reasons.append("relative_path_needs_absolute:" + p)
                p = str(PROJECT / p)
            n = _norm(p)
            real = os.path.realpath(p)   # junctions / symlinks cannot smuggle a write into a protected root
            if any(_norm(p) == _norm(x) or _norm(real) == _norm(x) for x in self_protected()):
                verdict = "requires_owner" if verdict != "denied" else verdict
                reasons.append("policy_self_protected:" + p)
            elif any(_inside(p, r) or _inside(real, r) for r in prot):
                verdict = "denied"; reasons.append("protected_location:" + p)
            elif any(m in n or m in _norm(real) for m in PROTECTED_NAME_MARKERS):
                # names a game/mod location but is not under a protected root (e.g. a research copy): ask
                if verdict != "denied":
                    verdict = "requires_owner"
                reasons.append("game_location_marker:" + p)
            elif _hard_linked(p):
                # e.g. mod.ff hard-linked to cod25\kmod_*.ff: writing it in place changes the game file
                if verdict != "denied":
                    verdict = "requires_owner"
                reasons.append("hard_linked_file:" + p)
            elif not any(_inside(p, r) and _inside(real, r) for r in cfg.get("allowed_roots", [])):
                if verdict != "denied":
                    verdict = "requires_owner"
                reasons.append("outside_allowed_roots:" + p)
        if rule.get("services_only"):
            svc = ctx.get("service")
            if not isinstance(svc, str) or svc not in cfg.get("allowed_services", []):
                verdict = "requires_owner" if verdict != "denied" else verdict
                reasons.append("service_not_allowed:%s" % (str(svc)[:24],))
        heavy = (ctx.get("heavy") not in (None, False)) or rule.get("always_heavy") is True
        if verdict == "auto_approved" and heavy and rule.get("defer_heavy_while_gaming"):
            # A requester can only ever say "BO7 IS running" (True defers). It can never say False/None: the request
            # comes from the agent that wants the approval, so the real detection always decides otherwise.
            running = True if ctx.get("bo7_running") is True else detect_bo7_running()
            if running is None:
                verdict = "deferred"; reasons.append("bo7_state_unknown_fail_closed")
            elif running:
                verdict = "deferred"; reasons.append("bo7_running_gaming_mode")
        if verdict == "auto_approved":
            reasons.append("safe_offline_conditions_met")

    out = {
        "action": action_raw[:64], "verdict": verdict, "auto": verdict == "auto_approved", "reasons": reasons,
        "policy_hash": config_hash(cfg), "policy_source": cfg.get("_source", "?"),
        "time": datetime.datetime.now().astimezone().isoformat(timespec="seconds"),
    }
    if ctx.get("agent"):
        out["agent"] = str(ctx["agent"])[:64]
    if record:
        _audit(out, ctx, audit_path or AUDIT)
    return out


def _audit(decision: Dict[str, Any], ctx: Dict[str, Any], path: Path) -> None:
    """Append-only JSONL. Paths are recorded, nothing else from context (no tokens/secrets)."""
    row = dict(decision)
    row["paths"] = [str(p)[:260] for p in (ctx.get("paths") or [])][:50]
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.is_file() and path.stat().st_size > AUDIT_MAX_BYTES:
        stamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
        path.rename(path.with_name(path.stem + "_" + stamp + path.suffix))  # rotate, never delete
    with open(path, "a", encoding="utf-8") as f:
        f.write(json.dumps(row, sort_keys=True) + "\n")


# ------------------------------------------------------------------ v1 API
def requires_approval(action: str, context: Optional[Dict[str, Any]] = None) -> bool:
    """v1 contract, now answered by evaluate() so it can never be weaker than v2: without context nothing is
    declared (no paths/service), so path- or service-requiring actions need the owner; heavy actions are
    deferred (True) while BO7 runs or is unknown."""
    return not evaluate(action, context if context is not None else {})["auto"]


def policy(cfg: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    cfg = cfg if cfg is not None else load_config()
    auto = sorted(n for n, r in cfg["actions"].items() if r.get("auto") and n not in HARD_GATED)
    return {
        "schema": SCHEMA, "preauthorized": auto, "sensitive": sorted(HARD_GATED),
        "default": "requires_approval", "actions": {n: cfg["actions"][n] for n in sorted(cfg["actions"])},
        "allowed_roots": cfg["allowed_roots"], "protected_roots": protected_roots(cfg),
        "allowed_services": cfg["allowed_services"], "policy_hash": config_hash(cfg),
        "source": cfg.get("_source"), "problems": validate_config(cfg),
    }


EXIT = {"auto_approved": 0, "deferred": 3, "requires_owner": 4, "denied": 5}


def main(argv: Optional[Iterable[str]] = None) -> int:
    import argparse
    ap = argparse.ArgumentParser(description="Blackwing approval policy (v2)")
    ap.add_argument("--config", type=Path, default=None)
    sub = ap.add_subparsers(dest="cmd")
    c = sub.add_parser("check")
    c.add_argument("--action", required=True)
    c.add_argument("--path", action="append", default=[])
    c.add_argument("--heavy", action="store_true")
    c.add_argument("--network", action="store_true")
    c.add_argument("--service")
    c.add_argument("--agent")
    c.add_argument("--record", action="store_true", help="append the decision to data/approval_decisions.jsonl")
    sub.add_parser("policy")
    sub.add_parser("validate")
    a = ap.parse_args(list(argv) if argv is not None else None)
    cfg = load_config(a.config)
    if a.cmd == "check":
        ctx = {"paths": a.path, "heavy": a.heavy, "network": a.network}
        if a.service:
            ctx["service"] = a.service
        if a.agent:
            ctx["agent"] = a.agent
        d = evaluate(a.action, ctx, cfg, record=a.record)
        print(json.dumps(d, indent=2))
        return EXIT[d["verdict"]]
    if a.cmd == "validate":
        probs = validate_config(cfg)
        print(json.dumps({"source": cfg.get("_source"), "policy_hash": config_hash(cfg), "problems": probs},
                         indent=2))
        return 1 if probs else 0
    if a.cmd == "policy":
        print(json.dumps(policy(cfg), indent=2))
        return 0
    ap.print_help()
    return 2


if __name__ == "__main__":
    sys.exit(main())
