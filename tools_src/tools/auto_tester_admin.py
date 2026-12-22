r"""Owner-started ELEVATED Auto Tester (task AUTOTEST-ADMIN-001, Claude 4, 2026-12-06).

Why: BO7's Kronos launcher needs admin rights for its driver ("Launch cancelled: the driver needs admin rights" when it is
non-admin). An admin launcher ignores clicks from a non-admin tester (Windows UIPI). So a live launch needs the TESTER to be
elevated too, and only the OWNER may elevate it. Agents never elevate.

    "Start Auto Tester (admin).cmd" <script> [name=value ...]     owner double-clicks / runs it; Windows shows the UAC prompt
    py -3.12 tools\auto_tester_admin.py check <script>            read-only preflight, safe for anyone, never starts anything
    py -3.12 tools\auto_tester_admin.py run <script> [vars]       needs: elevated + real console (TTY) + valid owner authorization
                                                                  + the owner typing START. Refuses otherwise.

What this does NOT do: it does not elevate by itself, does not write live_test_authorization.json (the owner or Claude 1 does,
after the owner's OK), does not bypass the tester's own gates (owner session, idle, screen, remote), and never starts when the
authorization file is missing/expired. An agent subprocess has no console and cannot answer the START prompt (and UIPI blocks
its input into an elevated console), so an agent cannot start a live run through this tool.
"""
from __future__ import annotations

import ctypes
import os
import sys
from typing import Callable, Dict, List, Optional

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)


def is_admin() -> bool:
    try:
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except (AttributeError, OSError):
        return False


def launch_elevation_problem(tester_elevated: bool, launcher_elevated: Optional[bool]) -> Optional[str]:
    """Fail-fast rule for the tester's launch step. None = fine.
    launcher_elevated: True / False / None (Windows will not say; an elevated process seen from a normal one)."""
    if not tester_elevated:
        if launcher_elevated is False:
            return ("the Kronos launcher is NOT admin: Kronos cancels the launch ('the driver needs admin rights'). "
                    "The OWNER must start the Auto Tester elevated: run 'Start Auto Tester (admin).cmd' and approve the Windows prompt. "
                    "Agents never elevate.")
        return ("the Kronos launcher runs as admin and this tester is not: Windows drops clicks into it (UIPI). "
                "The OWNER must start the Auto Tester elevated: run 'Start Auto Tester (admin).cmd' and approve the Windows prompt. "
                "Agents never elevate.")
    return None


def preflight(script_name: str, *, elevated: Optional[bool] = None, interactive: Optional[bool] = None,
              core=None, now: Optional[float] = None, auth: Optional[dict] = None,
              game_running: Optional[bool] = None) -> Dict[str, object]:
    """Every reason a live elevated run would be refused. Pure and injectable; starts nothing.
    ok_to_run needs: valid script, owner authorization, elevated, interactive console, BO7 not already running."""
    if core is None:
        import auto_tester_core as core  # noqa: WPS433 (Windows only module, imported lazily so tests can inject)
    elevated = is_admin() if elevated is None else elevated
    interactive = (sys.stdin is not None and sys.stdin.isatty()) if interactive is None else interactive
    problems: List[str] = []
    needs_live = False
    try:
        script = core.load_script(script_name)
        bad = core.validate_script(script)
        problems += ["script: " + p for p in bad]
        needs_live = any(s.get("type") in core.INPUT_STEPS for s in (script.get("steps") or []))
    except Exception as e:  # noqa: BLE001 - unknown/unreadable script
        problems.append("script %r cannot be loaded: %s" % (script_name, e))
    auth_why = core.live_auth_reason(now=now, auth=auth)
    if needs_live and auth_why:
        problems.append("authorization: " + auth_why)
    if needs_live and not elevated:
        problems.append("not elevated: only the owner starts this through 'Start Auto Tester (admin).cmd' (UAC prompt)")
    if needs_live and not interactive:
        problems.append("no interactive console: the owner must type START; agents cannot start a live run")
    running = bool(core.game_pids()) if game_running is None else game_running
    if needs_live and running:
        problems.append("BO7 is already running: a live run needs it closed first (the owner is playing?)")
    return {"script": script_name, "needs_live": needs_live, "elevated": elevated, "interactive": interactive,
            "authorized": auth_why is None, "authorization_note": auth_why, "game_running": running,
            "problems": problems, "ok_to_run": not problems}


def _vars(argv: List[str]) -> List[str]:
    return [a for a in argv if "=" in a and not a.startswith("-")]


def _core_var_args(vs: List[str]) -> List[str]:
    """TESTER-VARS-329: auto_tester_core reads vars ONLY as '--var name=value' (_vars_from_argv). Bare 'name=value'
    items were silently ignored, so every var from the .cmd was lost and the script defaults ran (W327: spot=theater
    asked, spot=dining ran). The .cmd layer keeps 'name=value' intact (%* and the UAC Start-Process re-launch)."""
    out: List[str] = []
    for v in vs:
        out += ["--var", v]
    return out


def _show_vars(vs: List[str]) -> str:
    return "vars received: " + (" ".join(vs) if vs else "(none: the script's own defaults)")


def main(argv: Optional[List[str]] = None, *, input_fn: Callable[[str], str] = input, core_main=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if len(argv) < 2 or argv[0] not in ("check", "run"):
        print(__doc__)
        return 2
    mode, script = argv[0], argv[1]
    pf = preflight(script)
    for k in ("script", "needs_live", "elevated", "interactive", "authorized", "game_running"):
        print("%-12s %s" % (k, pf[k]))
    vs = _vars(argv[2:])
    print(_show_vars(vs))
    for p in pf["problems"]:
        print("REFUSED: " + p)
    if mode == "check":
        print("check only: nothing started.")
        return 0 if pf["ok_to_run"] else 1
    if not pf["ok_to_run"]:
        return 1
    if input_fn("BO7 will be launched and clicked by the tester for script %r with %s. Type START to continue: "
                % (script, _show_vars(vs))).strip() != "START":
        print("not confirmed: nothing started.")
        return 1
    if core_main is None:
        import auto_tester_core as core
        core_main = core.main
    return core_main(["--run", script, "--confirm-live-run"] + _core_var_args(vs))


if __name__ == "__main__":
    sys.exit(main())
