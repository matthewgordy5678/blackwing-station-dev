"""Reusable Lua syntax & block-balance preflight linter for Blackwing Kronos UI/script mods (offline, read-only).

Born from the 2026-12-20 Blackwing Survival: Original root-cause audit where a single missing `end` at line 265
of zm_blackwing_survival_post.lua silently prevented the Survival menu rows from loading in BO7
(`unexpected symbol near ')'` in poi_reg.log) and was copied into a second staged UI mod undetected.

Checks every .lua file for:
  - Unterminated short strings, long strings (`[=[...]=]`), and long comments (`--[=[...]=]`)
  - Mismatched or unclosed `()`, `[]`, `{}`
  - Mismatched or unclosed Lua blocks (`function`, `if`, `for..do`, `while..do`, `do`, `repeat..until`, `end`)

Usage:
    py -3.12 tools/bw_lua_lint.py <file_or_dir> [...] [--json OUT]
    py -3.12 tools/bw_lua_lint.py --kronos-root "F:\\BO7 Kronos\\cod25\\kronos" [--all-mods] [--json OUT]

Exit code 0 = all checked Lua files balanced, 1 = one or more syntax/balance defects found, 2 = bad input.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

_LONG_COMMENT_RE = re.compile(r"--\[(=*)\[")
_LONG_STRING_RE = re.compile(r"\[(=*)\[")
_OPEN_TO_CLOSE = {"(": ")", "[": "]", "{": "}"}
_CLOSE_TO_OPEN = {")": "(", "]": "[", "}": "{"}
_ENDABLE = frozenset({"function", "if", "for+do", "while+do", "do"})


def lint_lua_source(src: str) -> list[dict[str, Any]]:
    """Return a list of syntax/balance defect dicts ({line, message}) for Lua source text."""
    i, n = 0, len(src)
    line = 1
    stack: list[tuple[str, int]] = []
    errors: list[dict[str, Any]] = []

    while i < n:
        c = src[i]
        if c == "\n":
            line += 1
            i += 1
            continue

        # Comments (-- or --[=[...]=])
        if c == "-" and i + 1 < n and src[i + 1] == "-":
            m = _LONG_COMMENT_RE.match(src, i)
            if m:
                end_tok = "]" + m.group(1) + "]"
                j = src.find(end_tok, m.end())
                if j < 0:
                    errors.append({"line": line, "message": "unterminated long comment"})
                    break
                line += src[i:j + len(end_tok)].count("\n")
                i = j + len(end_tok)
                continue
            j = src.find("\n", i + 2)
            if j < 0:
                break
            i = j
            continue

        # Long strings ([=[...]=])
        if c == "[":
            m = _LONG_STRING_RE.match(src, i)
            if m:
                end_tok = "]" + m.group(1) + "]"
                j = src.find(end_tok, m.end())
                if j < 0:
                    errors.append({"line": line, "message": "unterminated long string"})
                    break
                line += src[i:j + len(end_tok)].count("\n")
                i = j + len(end_tok)
                continue

        # Short strings ('...' or "...")
        if c in ('"', "'"):
            q = c
            start_line = line
            i += 1
            closed = False
            while i < n:
                ch = src[i]
                if ch == "\\":
                    if i + 1 < n and src[i + 1] == "\n":
                        line += 1
                    i += 2
                    continue
                if ch == q:
                    i += 1
                    closed = True
                    break
                if ch == "\n":
                    errors.append({"line": start_line, "message": f"unterminated {q}-string"})
                    line += 1
                    i += 1
                    closed = True
                    break
                i += 1
            if not closed:
                errors.append({"line": start_line, "message": f"unterminated {q}-string at EOF"})
            continue

        # Delimiters
        if c in _OPEN_TO_CLOSE:
            stack.append((c, line))
            i += 1
            continue
        if c in _CLOSE_TO_OPEN:
            want = _CLOSE_TO_OPEN[c]
            if not stack or stack[-1][0] != want:
                top = stack[-1] if stack else None
                errors.append({
                    "line": line,
                    "message": f"unexpected {c!r} (open top: {top[0]!r} from line {top[1]})"
                    if top else f"unexpected {c!r} with empty stack",
                })
            else:
                stack.pop()
            i += 1
            continue

        # Identifiers / keywords
        if c.isalpha() or c == "_":
            j = i + 1
            while j < n and (src[j].isalnum() or src[j] == "_"):
                j += 1
            tok = src[i:j]
            prev = src[i - 1] if i > 0 else " "
            if prev not in ".:":
                if tok in ("function", "if", "for", "while", "do", "repeat"):
                    if tok == "do" and stack and stack[-1][0] in ("for", "while"):
                        stack[-1] = (stack[-1][0] + "+do", stack[-1][1])
                    else:
                        stack.append((tok, line))
                elif tok == "end":
                    if not stack or stack[-1][0] not in _ENDABLE:
                        top = stack[-1] if stack else None
                        errors.append({
                            "line": line,
                            "message": f"unexpected 'end' (open top: {top[0]!r} from line {top[1]})"
                            if top else "unexpected 'end' with empty stack",
                        })
                    else:
                        stack.pop()
                elif tok == "until":
                    if not stack or stack[-1][0] != "repeat":
                        top = stack[-1] if stack else None
                        errors.append({
                            "line": line,
                            "message": f"unexpected 'until' (open top: {top[0]!r} from line {top[1]})"
                            if top else "unexpected 'until' with empty stack",
                        })
                    else:
                        stack.pop()
            i = j
            continue

        i += 1

    if stack:
        tail = ", ".join(f"{k!r}@L{ln}" for k, ln in stack[-5:])
        errors.append({"line": line, "message": f"unclosed blocks/delimiters at EOF: {tail}"})
    return errors


def lint_file(path: Path) -> dict[str, Any]:
    src = Path(path).read_text(encoding="utf-8", errors="replace")
    errs = lint_lua_source(src)
    return {"file": str(path), "ok": len(errs) == 0, "error_count": len(errs), "errors": errs}


def lint_paths(paths: list[Path]) -> dict[str, Any]:
    files: list[Path] = []
    for p in paths:
        if p.is_file():
            files.append(p)
        elif p.is_dir():
            files.extend(sorted(p.rglob("*.lua")))
    results = [lint_file(f) for f in files]
    failed = [r for r in results if not r["ok"]]
    return {
        "schema": "blackwing.lua_lint/1",
        "checked": len(results),
        "passed": len(results) - len(failed),
        "failed": len(failed),
        "ok": len(failed) == 0,
        "failures": failed,
    }


def lint_kronos_root(kronos_root: Path, all_mods: bool = False) -> dict[str, Any]:
    kronos_root = Path(kronos_root)
    mods_dir = kronos_root / "mods"
    targets: list[Path] = []
    if all_mods:
        if mods_dir.is_dir():
            targets.append(mods_dir)
    else:
        mj_path = kronos_root / "mods.json"
        if not mj_path.is_file():
            raise FileNotFoundError(f"mods.json not found under {kronos_root}")
        enabled = json.loads(mj_path.read_text(encoding="utf-8")).get("enabled", {})
        for mod_name, is_on in sorted(enabled.items()):
            if is_on and (mods_dir / mod_name).is_dir():
                targets.append(mods_dir / mod_name)
    rep = lint_paths(targets)
    rep["kronos_root"] = str(kronos_root)
    rep["scope"] = "all_mods" if all_mods else "enabled_mods"
    return rep


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Blackwing Lua syntax & block-balance preflight linter.")
    ap.add_argument("paths", nargs="*", type=Path, help="Lua files or directories to scan")
    ap.add_argument("--kronos-root", type=Path, help="Kronos folder containing mods.json and mods/")
    ap.add_argument("--all-mods", action="store_true", help="With --kronos-root, scan disabled mods too")
    ap.add_argument("--json", type=Path, help="Optional JSON output path")
    args = ap.parse_args(argv)

    if not args.paths and not args.kronos_root:
        ap.error("provide at least one path or --kronos-root")

    if args.kronos_root:
        rep = lint_kronos_root(args.kronos_root, all_mods=args.all_mods)
    else:
        rep = lint_paths(args.paths)

    if args.json:
        args.json.parent.mkdir(parents=True, exist_ok=True)
        args.json.write_text(json.dumps(rep, indent=1), encoding="utf-8")

    print("bw_lua_lint: checked %d lua file(s), passed %d, failed %d"
          % (rep["checked"], rep["passed"], rep["failed"]))
    for f in rep["failures"]:
        first = f["errors"][0]
        print("  FAIL %s:%d %s" % (f["file"], first["line"], first["message"]))
    return 0 if rep["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
