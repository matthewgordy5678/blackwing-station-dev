"""File-only launcher extraction. Call run on a worker, with a queue-backed log.
Only configure trusted, read-only exporters. An external executable is not sandboxed.
"""
from dataclasses import dataclass
import os
from pathlib import Path
import re
import shutil
import subprocess
import uuid


class ExtractionError(RuntimeError):
    pass


class MissingTool(ExtractionError):
    """The UI can offer an already exported folder while still mounted."""


@dataclass(frozen=True)
class Plan:
    game: str
    install: Path
    exports: Path
    output: Path
    argv: tuple[str, ...]

    @property
    def command(self):
        return subprocess.list2cmdline(self.argv)


def _check(plan, mounted):
    if not plan.install.is_dir() or mounted() not in (True, "MOUNTED"):
        raise ExtractionError(f"{plan.game}: NOT FOUND. Check the installation first.")
    if not Path(plan.argv[0]).is_file():
        raise MissingTool("Extractor not found. Choose an already exported folder instead.")
    out = plan.output
    if (out.parent != plan.exports / "tmp" / plan.game or out.resolve() != out
            or out.is_relative_to(plan.install) or plan.install.is_relative_to(out)
            or os.path.lexists(out)):
        raise ExtractionError(f"Unsafe or occupied temporary folder: {out}")


def preview(game_key, config, install_dir, exports_dir, mounted):
    """Build an exact command without creating anything. Reuse this plan for run()."""
    if (not isinstance(game_key, str) or not re.fullmatch(r"[a-z0-9_]+", game_key)
            or re.fullmatch(r"con|prn|aux|nul|com[1-9]|lpt[1-9]", game_key)):
        raise ExtractionError("Invalid game key.")
    if not install_dir or not exports_dir:
        raise ExtractionError("Choose installation and export folders first.")
    install = Path(install_dir).resolve()
    exports = Path(exports_dir).resolve()
    if not install.is_dir() or mounted() not in (True, "MOUNTED"):
        raise ExtractionError(f"{game_key}: NOT FOUND. Check the installation first.")
    config = config or {}
    if not isinstance(config, dict):
        raise ExtractionError("extractor_cli must be an object.")
    tool = config.get("tool_path")
    if not isinstance(tool, str) or not tool.strip() or not Path(tool).is_absolute() or not Path(tool).is_file():
        kind = "Required" if config.get("required") else "Optional"
        raise MissingTool(f"{kind} extractor not found. Choose an already exported folder instead.")
    exe = Path(tool).resolve(strict=True)
    if os.name == "nt" and exe.suffix.lower() != ".exe":
        raise ExtractionError("Configure a local executable, not a shell script.")
    args = config.get("args_template")
    if not isinstance(args, list) or not all(isinstance(s, str) and "\0" not in s for s in args):
        raise ExtractionError("args_template must be an array of individual arguments.")
    out = exports / "tmp" / game_key / uuid.uuid4().hex
    fields = {"install_dir": str(install), "temp_out_dir": str(out)}
    if any(not any("{"+name+"}" in arg for arg in args) for name in fields):
        raise ExtractionError("Use both {install_dir} and {temp_out_dir} in args_template.")
    def expand(arg):
        if re.search(r"[{}]", re.sub(r"\{(?:install_dir|temp_out_dir)\}", "", arg)):
            raise ExtractionError("Unknown placeholder in args_template.")
        return re.sub(r"\{(install_dir|temp_out_dir)\}", lambda m: fields[m[1]], arg)
    plan = Plan(game_key, install, exports, out, (str(exe), *map(expand, args)))
    _check(plan, mounted)
    return plan


def run(plan, mounted, log, consume):
    """Stream both channels, then consume(Path). Raise on failure to retain the work."""
    _check(plan, mounted)
    out = plan.output
    out.mkdir(parents=True, exist_ok=False)
    log("Extracting: " + plan.command)
    try:
        with subprocess.Popen(plan.argv, cwd=out, stdin=subprocess.DEVNULL,
                              stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                              text=True, errors="replace", shell=False,
                              creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)) as proc:
            for line in proc.stdout:
                log(line.rstrip("\r\n"))
            code = proc.wait()
        if code:
            raise ExtractionError(f"Extractor exited with code {code}.")
        if not plan.install.is_dir() or mounted() not in (True, "MOUNTED"):
            raise ExtractionError("Game removed during extraction. Import cancelled.")
        if out.resolve() != out or not out.is_dir():
            raise ExtractionError("Extractor changed the output folder.")
        found = False
        for path in out.rglob("*"):
            if path.is_symlink() or path.is_junction() or not path.resolve().is_relative_to(out):
                raise ExtractionError(f"External links are not supported: {path.name}")
            if path.is_file():
                if path.stat().st_nlink > 1:
                    raise ExtractionError(f"Linked file in output: {path.name}")
                found = found or path.stat().st_size > 0
        if not found:
            raise ExtractionError("Extractor produced no non-empty files.")
        result = consume(out)
        if result is False:
            raise ExtractionError("Import did not finish.")
    except Exception:
        log(f"Extraction incomplete. Check {out}")
        raise
    try:
        if out.resolve() != out:
            raise OSError("temporary folder changed")
        shutil.rmtree(out)
    except OSError as exc:
        log(f"Import succeeded. Temporary files remain at {out}: {exc}")
    return result


def batch(plans, mounted, log, consume, status, cancelled):
    """Sequential worker. Callbacks receive the game key first, except log and cancelled.

    status(key, state, finished, total) must enqueue UI updates, not call Tk.
    Pass a threading.Event's is_set method as cancelled.
    """
    plans = tuple(plans)
    total = len(plans)
    states = {}
    if len({p.game for p in plans}) != total:
        raise ExtractionError("A game may only appear once in the queue.")
    for p in plans:
        status(p.game, "QUEUED", 0, total)
    stopped = False
    for i, plan in enumerate(plans):
        key = plan.game
        stopped = stopped or cancelled()
        state = "SKIPPED"
        if not stopped:
            try:
                status(key, "RUNNING", i, total)
                run(plan, lambda: mounted(key), lambda text: log(f"{key}: {text}"),
                    lambda folder: consume(key, folder))
                state = "DONE"
            except Exception as exc:  # isolate each game's exporter and conversion errors
                state = "FAILED"
                log(f"{key}: {state} - {exc}")
        states[key] = state
        status(key, state, i + 1, total)
    return states
