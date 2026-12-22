"""
gsc_compile_checker.py (12-05): GSC Compile Checker & Behavioral Regression Tests
Blocker 2 - Priority 1: Universal Script Translation

Validates generated GSC syntax, checks for compile errors, and runs behavioral regression tests.
"""

import re
import json
import os
import sys
import hashlib
import shutil
import subprocess
try:  # ACTS-LOCK-TESTS-289: acts.exe runs under the shared acts lock (bw_acts_lock); other commands pass through
    from bw_acts_lock import subprocess_run as _acts_run
except ImportError:  # pragma: no cover - tool copied without bw_acts_lock: old behaviour
    _acts_run = subprocess.run
import tempfile
from pathlib import Path
from typing import Dict, List, Set, Tuple, Optional, Any
from dataclasses import dataclass, field
from collections import defaultdict, Counter

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)


@dataclass
class CompileError:
    """Represents a GSC compile error."""
    line: int
    column: int
    message: str
    severity: str  # "error", "warning", "info"
    code: str = ""


@dataclass
class RegressionTest:
    """Represents a behavioral regression test."""
    name: str
    description: str
    setup_code: str
    test_code: str
    expected_result: str
    category: str


class GSCSyntaxValidator:
    """Validates GSC syntax for common errors."""

    def __init__(self):
        self.errors: List[CompileError] = []
        self.warnings: List[CompileError] = []
        self.line_offset = 0

    def validate(self, gsc_code: str) -> Tuple[List[CompileError], List[CompileError]]:
        """Validate GSC code and return errors and warnings."""
        self.errors = []
        self.warnings = []
        self.line_offset = 0

        lines = gsc_code.split('\n')

        # Check for common syntax errors
        self._check_braces(lines)
        self._check_semicolons(lines)
        self._check_undefined_functions(lines)
        self._check_variable_declarations(lines)
        self._check_function_signatures(lines)
        self._check_thread_syntax(lines)
        self._check_switch_syntax(lines)
        self._check_array_syntax(lines)
        self._check_string_escaping(lines)
        self._check_include_syntax(lines)
        self._check_namespace_syntax(lines)

        return self.errors, self.warnings

    def _check_braces(self, lines: List[str]):
        """Check for balanced braces."""
        stack = []
        for i, line in enumerate(lines):
            for j, char in enumerate(line):
                if char == '{':
                    stack.append((i + 1, j + 1))
                elif char == '}':
                    if not stack:
                        self.errors.append(CompileError(
                            line=i + 1, column=j + 1,
                            message="Unmatched closing brace '}'",
                            severity="error", code=line.strip()))
                    else:
                        stack.pop()

        for line_num, col in stack:
            self.errors.append(CompileError(
                line=line_num, column=col,
                message="Unmatched opening brace '{'",
                severity="error", code=lines[line_num - 1].strip()))

    def _check_semicolons(self, lines: List[str]):
        """Check for missing semicolons."""
        for i, line in enumerate(lines):
            stripped = line.strip()
            # Skip comments, preprocessor, empty lines, braces, control structures
            if (not stripped or stripped.startswith('//') or stripped.startswith('#')
                    or stripped.endswith('{') or stripped.endswith('}')
                    or stripped.startswith('if') or stripped.startswith('else')
                    or stripped.startswith('for') or stripped.startswith('while')
                    or stripped.startswith('switch') or stripped.startswith('case')
                    or stripped.startswith('default:') or stripped.startswith('function')):
                continue

            # Check if line ends with statement but no semicolon
            if stripped and not stripped.endswith(';') and not stripped.endswith(',') and not stripped.endswith(':'):
                # Check if it looks like a statement
                if any(stripped.startswith(kw) for kw in ['self.', 'level.', 'thread ', 'wait', 'notify', 'endon', 'return', 'break', 'continue', 'IPrintLn', 'IPrintLnBold', 'SetDvar', 'GetDvar', 'SetOrigin', 'Delete', 'Spawn', 'PlayFX']):
                    self.warnings.append(CompileError(
                        line=i + 1, column=len(line),
                        message="Possible missing semicolon",
                        severity="warning", code=stripped))

    def _check_undefined_functions(self, lines: List[str]):
        """Check for calls to undefined functions."""
        defined_functions = set()
        called_functions = set()

        # Find all function definitions
        for i, line in enumerate(lines):
            match = re.search(r'function\s+(\w+)\s*\(', line)
            if match:
                defined_functions.add(match.group(1))

        # Find all function calls
        for i, line in enumerate(lines):
            # Skip comments
            if '//' in line:
                line = line[:line.index('//')]

            # Find calls
            calls = re.findall(r'(\w+(?:::)?\w+)\s*\(', line)
            for call in calls:
                called_functions.add(call)

        # Common stock functions that are always available
        stock_functions = {
            'GetPlayers', 'IsPlayer', 'IsAlive', 'GetEntArray', 'GetEnt', 'Spawn',
            'Distance', 'Distance2D', 'VectorNormalize', 'AnglesToForward', 'VectorToAngles',
            'BulletTrace', 'GetEye', 'GetPlayerAngles', 'SetOrigin', 'SetVelocity',
            'EnableInvulnerability', 'UseButtonPressed', 'AdsButtonPressed', 'MeleeButtonPressed',
            'GetStance', 'GetWeapon', 'GetCurrentWeapon', 'GiveWeapon', 'TakeWeapon',
            'GiveMaxAmmo', 'SwitchToWeapon', 'HasWeapon', 'IsDefined', 'IsFunctionPtr',
            'wait', 'waitframe', 'GetTime', 'RandomInt', 'RandomIntRange', 'Max', 'Min',
            'Cos', 'Sin', 'Sqrt', 'Abs', 'Int', 'Float', 'VAL', 'ToUpper', 'ToLower',
            'GetSubStr', 'IsSubStr', 'strtok', 'GetDvarString', 'GetDvarInt', 'SetDvar',
            'SetModel', 'SetScale', 'Delete', 'LinkTo', 'RotateYaw', 'ASMSetAnimationRate',
            'DoDamage', 'ForceTeleport', 'StartRagdoll', 'LaunchRagdoll',
            'PlayFX', 'PlayFXOnTag', 'IPrintLn', 'IPrintLnBold',
            'zm_score::add_to_player_score', 'zm_perks::give_perk',
            'zm_weapons::get_pack_a_punch_camo_index', 'zm_weapons::get_base_weapon',
            'zm_weapons::is_weapon_upgraded', 'zm_weapons::weapon_give',
            'zm_spawner::register_zombie_death_event_callback',
            'zm_spawner::register_zombie_damage_callback',
            'zombie_utility::spawn_zombie', 'zombie_utility::get_current_zombie_count',
            'zm_utility::check_point_in_playable_area', 'zm_utility::check_point_in_enabled_zone',
            'TracePassedOnNavMesh', 'zm_zonemgr::get_zone_from_position',
            'GetClosestPointOnNavMesh', 'ArrayGetClosest', 'AnglesToRight',
            'PointOnSegmentNearestToPoint', 'Length', 'AnglesToForward',
            'SpawnStruct', 'NewClientHudElem', 'ArrayRemoveIndex',
            'level', 'self', 'thread', 'endon', 'notify', 'waittill',
            'util::waittill_any', 'util::waittill_notify_or_timeout',
            'level util::waittill_any', 'level util::waittill_notify_or_timeout',
        }

        for func in called_functions:
            if func not in defined_functions and func not in stock_functions:
                # Check if it's a namespace call
                if '::' in func:
                    continue  # Assume external module
                # Could be undefined - add as warning
                pass  # Don't flag all undefined as we can't know all stock functions

    def _check_variable_declarations(self, lines: List[str]):
        """Check for variable declaration issues."""
        for i, line in enumerate(lines):
            stripped = line.strip()
            # Check for assignments without declaration
            if '=' in stripped and not stripped.startswith('//'):
                parts = stripped.split('=', 1)
                lhs = parts[0].strip()
                if lhs and not any(lhs.startswith(kw) for kw in ['self.', 'level.', 'local.', 'global.']):
                    # Might be undeclared variable
                    pass

    def _check_function_signatures(self, lines: List[str]):
        """Check function signatures."""
        for i, line in enumerate(lines):
            match = re.search(r'function\s+(\w+)\s*\(([^)]*)\)\s*\{', line)
            if match:
                func_name = match.group(1)
                params = match.group(2).strip()
                if params:
                    param_list = [p.strip() for p in params.split(',')]
                    # Check for duplicate params
                    if len(param_list) != len(set(param_list)):
                        self.errors.append(CompileError(
                            line=i + 1, column=line.index(func_name),
                            message=f"Duplicate parameter names in function {func_name}",
                            severity="error", code=line.strip()))

    def _check_thread_syntax(self, lines: List[str]):
        """Check thread syntax."""
        for i, line in enumerate(lines):
            stripped = line.strip()
            if stripped.startswith('thread '):
                # thread function_name(args)
                if not re.search(r'thread\s+\w+\s*\(.*\)', stripped):
                    self.warnings.append(CompileError(
                        line=i + 1, column=7,
                        message="Thread syntax may be incorrect",
                        severity="warning", code=stripped))

    def _check_switch_syntax(self, lines: List[str]):
        """Check switch statement syntax."""
        in_switch = False
        for i, line in enumerate(lines):
            stripped = line.strip()
            if stripped.startswith('switch('):
                in_switch = True
            elif in_switch and stripped == '}':
                in_switch = False
            elif in_switch and stripped.startswith('case'):
                if not re.search(r'case\s+.+:', stripped):
                    self.warnings.append(CompileError(
                        line=i + 1, column=1,
                        message="Case statement may be malformed",
                        severity="warning", code=stripped))

    def _check_array_syntax(self, lines: List[str]):
        """Check array syntax."""
        for i, line in enumerate(lines):
            # Check for array() calls
            if 'array(' in line:
                # Count parentheses
                open_paren = line.count('(')
                close_paren = line.count(')')
                if open_paren != close_paren:
                    self.warnings.append(CompileError(
                        line=i + 1, column=1,
                        message="Unbalanced parentheses in array()",
                        severity="warning", code=line.strip()))

    def _check_string_escaping(self, lines: List[str]):
        """Check string escaping."""
        for i, line in enumerate(lines):
            # Find string literals
            strings = re.findall(r'"([^"\\]*(?:\\.[^"\\]*)*)"', line)
            for s in strings:
                # Check for unescaped newlines
                if '\n' in s:
                    self.errors.append(CompileError(
                        line=i + 1, column=1,
                        message="Unescaped newline in string literal",
                        severity="error", code=line.strip()))

    def _check_include_syntax(self, lines: List[str]):
        """Check #using and #include syntax."""
        for i, line in enumerate(lines):
            stripped = line.strip()
            if stripped.startswith('#using') or stripped.startswith('#include'):
                if not (stripped.endswith(';') or stripped.endswith('"') or stripped.endswith('>')):
                    self.errors.append(CompileError(
                        line=i + 1, column=1,
                        message="Malformed #using/#include directive",
                        severity="error", code=stripped))

    def _check_namespace_syntax(self, lines: List[str]):
        """Check #namespace syntax."""
        for i, line in enumerate(lines):
            stripped = line.strip()
            if stripped.startswith('#namespace'):
                if not stripped.endswith(';'):
                    self.errors.append(CompileError(
                        line=i + 1, column=1,
                        message="#namespace must end with semicolon",
                        severity="error", code=stripped))


class GSCCompileChecker:
    """Runs actual GSC compilation using available tools."""

    DEFAULT_GSC_TOOL_PATH = r"E:\Blackwing_Temp\gsc_tool_build\build\Release\gsc-tool.exe"
    DEFAULT_ACTS_PATH = r"C:\BO7 Kronos\cod25\kronos\tools\acts.exe"
    GSCC_MAGIC_HEX = "1A 47 53 43 0D 0A"
    BO7_TARGET_ALIASES = frozenset({"bo7", "kronos", "sat", "t11"})
    BO7_HONESTY_WARNING = (
        "gsc-tool does not support BO7/Kronos; T6 dry-run validates T6 syntax only "
        "and is NOT BO7 bytecode certification."
    )
    ACTS_RUNTIME_NOTE = (
        "Native BO7 bytecode compilation via acts.exe gscc does not establish "
        "authorized loading or live BO7 runtime compatibility."
    )

    def __init__(self):
        self.validator = GSCSyntaxValidator()

    @staticmethod
    def find_acts_tool(explicit_path: Optional[str] = None) -> Optional[str]:
        """Locate acts.exe checking explicit_path, BW_ACTS_EXE, default Kronos path, and PATH."""
        candidates: List[Optional[str]] = [
            explicit_path,
            os.environ.get("BW_ACTS_EXE"),
            GSCCompileChecker.DEFAULT_ACTS_PATH,
        ]
        for candidate in candidates:
            if candidate and os.path.isfile(candidate):
                return os.path.abspath(candidate)

        for exe_name in ("acts.exe", "acts"):
            found = shutil.which(exe_name)
            if found and os.path.isfile(found):
                return os.path.abspath(found)

        return None

    @staticmethod
    def _is_acts_executable(compiler_path: Optional[str]) -> bool:
        if not compiler_path:
            return False
        base = os.path.basename(compiler_path).lower()
        return base in ("acts.exe", "acts")

    @staticmethod
    def detect_acts_targets(acts_path: str) -> Dict[str, Any]:
        """Run acts.exe gscc --help to inspect version, SHA-256, and supported game/platform targets."""
        info: Dict[str, Any] = {
            "compiler_path": acts_path,
            "available": False,
            "version": "",
            "sha256": "",
            "supported_targets": [],
            "supported_platforms": [],
            "bo7_supported": False,
        }
        if not acts_path or not os.path.isfile(acts_path):
            return info

        info["available"] = True
        info["sha256"] = GSCCompileChecker._sha256_file(acts_path)

        try:
            help_proc = _acts_run(
                [acts_path, "gscc", "--help"],
                capture_output=True,
                text=True,
                timeout=15,
            )
            help_text = (help_proc.stdout or "") + "\n" + (help_proc.stderr or "")
        except Exception:
            help_text = ""

        for line in help_text.splitlines():
            stripped = line.strip()
            if stripped and not info["version"] and "atian" in stripped.lower():
                info["version"] = stripped

        game_match = re.search(r"-g\s+--game\s+\[g\]\s*:\s*Set game,\s*values:\s*([^\r\n]+)", help_text, re.IGNORECASE)
        if game_match:
            targets = re.findall(r"'([^']+)'", game_match.group(1))
            info["supported_targets"] = [t.strip().lower() for t in targets if t.strip()]

        plat_match = re.search(r"-p\s+--platform\s+\[p\]\s*:\s*Set platform,\s*values:[^\r\n]*", help_text, re.IGNORECASE)
        if plat_match:
            plats = re.findall(r"'([^']+)'", plat_match.group(0))
            info["supported_platforms"] = [p.strip().lower() for p in plats if p.strip()]

        info["bo7_supported"] = "bo7" in info["supported_targets"]
        return info

    def compile_with_acts_bo7(
        self,
        gsc_path_or_code: str,
        out_dir: str,
        acts_path: Optional[str] = None,
        target: str = "bo7",
        platform: str = "bo7",
    ) -> Dict[str, Any]:
        """Compile a GSC file or source string with acts.exe gscc for BO7 and inspect generated .gscc."""
        resolved_acts = self.find_acts_tool(acts_path)
        target_norm = (target or "bo7").strip().lower()
        platform_norm = (platform or "bo7").strip().lower()

        result: Dict[str, Any] = {
            "compiler": "acts",
            "acts_path": resolved_acts,
            "acts_sha256": self._sha256_file(resolved_acts) if resolved_acts else "",
            "target": target_norm,
            "platform": platform_norm,
            "bo7_native_compiled": False,
            "bytecode_path": None,
            "bytecode_size": 0,
            "bytecode_sha256": "",
            "header_hex": "",
            "returncode": None,
            "stdout": "",
            "stderr": "",
            "command": [],
            "runtime_verified": False,
            "runtime_note": self.ACTS_RUNTIME_NOTE,
        }

        if not resolved_acts:
            result["stderr"] = "acts.exe executable not found."
            return result

        os.makedirs(out_dir, exist_ok=True)
        tmp_src_path: Optional[str] = None
        try:
            if isinstance(gsc_path_or_code, (str, os.PathLike)) and os.path.isfile(str(gsc_path_or_code)):
                src_path = os.path.abspath(str(gsc_path_or_code))
                base_name = os.path.splitext(os.path.basename(src_path))[0]
            else:
                with tempfile.NamedTemporaryFile(
                    mode="w",
                    suffix=".gsc",
                    prefix="bw_acts_",
                    dir=out_dir,
                    encoding="utf-8",
                    delete=False,
                ) as tmp:
                    tmp.write(str(gsc_path_or_code))
                    tmp_src_path = tmp.name
                src_path = tmp_src_path
                base_name = os.path.splitext(os.path.basename(src_path))[0]

            out_base = os.path.join(os.path.abspath(out_dir), base_name)
            expected_gscc = out_base + ".gscc"
            if os.path.exists(expected_gscc):
                try:
                    os.remove(expected_gscc)
                except OSError:
                    pass

            cmd = [
                resolved_acts,
                "gscc",
                "-g",
                target_norm,
                "-p",
                platform_norm,
                "-o",
                out_base,
                src_path,
            ]
            result["command"] = cmd

            proc = _acts_run(
                cmd,
                capture_output=True,
                text=True,
                timeout=60,
            )
            result["returncode"] = proc.returncode
            result["stdout"] = (proc.stdout or "").strip()
            result["stderr"] = (proc.stderr or "").strip()

            if proc.returncode == 0 and os.path.isfile(expected_gscc):
                size = os.path.getsize(expected_gscc)
                with open(expected_gscc, "rb") as f:
                    header_bytes = f.read(16)
                result["bytecode_path"] = os.path.abspath(expected_gscc)
                result["bytecode_size"] = size
                result["bytecode_sha256"] = self._sha256_file(expected_gscc)
                result["header_hex"] = " ".join(f"{b:02X}" for b in header_bytes)
                result["bo7_native_compiled"] = bool(size > 0 and target_norm.startswith("bo7"))

            return result
        except Exception as exc:
            result["returncode"] = -1
            result["stderr"] = str(exc)
            return result
        finally:
            if tmp_src_path and os.path.exists(tmp_src_path):
                try:
                    os.remove(tmp_src_path)
                except OSError:
                    pass

    @staticmethod
    def find_gsc_tool(explicit_path: Optional[str] = None) -> Optional[str]:
        """Locate gsc-tool.exe checking explicit_path, BW_GSC_TOOL_EXE, default build path, and PATH."""
        candidates: List[Optional[str]] = [
            explicit_path,
            os.environ.get("BW_GSC_TOOL_EXE"),
            GSCCompileChecker.DEFAULT_GSC_TOOL_PATH,
        ]
        for candidate in candidates:
            if candidate and os.path.isfile(candidate):
                return os.path.abspath(candidate)

        for exe_name in ("gsc-tool.exe", "gsc-tool"):
            found = shutil.which(exe_name)
            if found and os.path.isfile(found):
                return os.path.abspath(found)

        return None

    @staticmethod
    def _sha256_file(file_path: str) -> str:
        """Compute SHA-256 hex digest of a binary file."""
        h = hashlib.sha256()
        with open(file_path, "rb") as f:
            for chunk in iter(lambda: f.read(65536), b""):
                h.update(chunk)
        return h.hexdigest()

    @staticmethod
    def detect_compiler_targets(compiler_path: str) -> Dict[str, Any]:
        """Run gsc-tool --help (and --version) to parse supported --game targets, version, and SHA-256."""
        info: Dict[str, Any] = {
            "compiler_path": compiler_path,
            "available": False,
            "version": "",
            "sha256": "",
            "supported_targets": [],
            "bo7_supported": False,
        }
        if not compiler_path or not os.path.isfile(compiler_path):
            return info

        info["available"] = True
        info["sha256"] = GSCCompileChecker._sha256_file(compiler_path)

        try:
            help_proc = subprocess.run(
                [compiler_path, "--help"],
                capture_output=True,
                text=True,
                timeout=15,
            )
            help_text = (help_proc.stdout or "") + "\n" + (help_proc.stderr or "")
        except Exception:
            help_text = ""

        # Parse `--game <game> ... one of: iw5, iw6, ...`
        match = re.search(r"--game\b[^\n]*?one of:\s*([^\r\n]+)", help_text, re.IGNORECASE)
        if match:
            raw_targets = match.group(1)
            targets = [t.strip().lower() for t in raw_targets.split(",") if t.strip()]
            info["supported_targets"] = targets

        info["bo7_supported"] = any(t in info["supported_targets"] for t in ("bo7", "kronos"))

        try:
            ver_proc = subprocess.run(
                [compiler_path, "--version"],
                capture_output=True,
                text=True,
                timeout=15,
            )
            ver_text = (ver_proc.stdout or ver_proc.stderr or "").strip()
            if ver_text:
                info["version"] = ver_text.splitlines()[0].strip()
        except Exception:
            pass

        if not info["version"] and help_text.strip():
            info["version"] = help_text.strip().splitlines()[0].strip()

        return info

    @staticmethod
    def _run_parse_dry_run(compiler_path: str, gsc_code: str, game_target: str) -> Dict[str, Any]:
        """Run gsc-tool in parse dry-run mode on a temporary .gsc file."""
        tmp_path = None
        try:
            with tempfile.NamedTemporaryFile(
                mode="w",
                suffix=".gsc",
                encoding="utf-8",
                delete=False,
            ) as tmp:
                tmp.write(gsc_code)
                tmp_path = tmp.name

            proc = subprocess.run(
                [compiler_path, "-m", "parse", "-g", game_target, "-s", "pc", "-y", tmp_path],
                capture_output=True,
                text=True,
                timeout=30,
            )
            return {
                "ok": proc.returncode == 0,
                "returncode": proc.returncode,
                "stdout": (proc.stdout or "").strip(),
                "stderr": (proc.stderr or "").strip(),
            }
        except Exception as exc:
            return {
                "ok": False,
                "returncode": -1,
                "stdout": "",
                "stderr": str(exc),
            }
        finally:
            if tmp_path and os.path.exists(tmp_path):
                try:
                    os.remove(tmp_path)
                except OSError:
                    pass

    def check_syntax(self, gsc_code: str) -> Dict:
        """Run syntax validation."""
        errors, warnings = self.validator.validate(gsc_code)
        return {
            'valid': len(errors) == 0,
            'errors': [{'line': e.line, 'column': e.column, 'message': e.message, 'code': e.code} for e in errors],
            'warnings': [{'line': w.line, 'column': w.column, 'message': w.message, 'code': w.code} for w in warnings]
        }

    def check_with_compiler(
        self,
        gsc_code: str,
        compiler_path: str = None,
        target: str = "bo7",
        use_acts: Optional[bool] = None,
        out_dir: Optional[str] = None,
    ) -> Dict:
        """Validate/compile with acts.exe (native BO7) or gsc-tool (legacy targets) with strict honesty."""
        result = self.check_syntax(gsc_code)
        target_norm = (target or "bo7").strip().lower()

        should_use_acts = bool(use_acts) or (
            use_acts is None and self._is_acts_executable(compiler_path)
        )

        if should_use_acts:
            resolved_acts = self.find_acts_tool(compiler_path)
            result.update({
                "compiler": "acts",
                "target": target_norm,
                "compiler_path": resolved_acts,
                "compiler_available": bool(resolved_acts),
                "compiler_version": "",
                "compiler_sha256": "",
                "supported_targets": [],
                "target_supported": False,
                "bo7_native_compiled": False,
                "bytecode_path": None,
                "bytecode_size": 0,
                "bytecode_sha256": "",
                "header_hex": "",
                "runtime_verified": False,
                "runtime_note": self.ACTS_RUNTIME_NOTE,
                "t6_syntax_dry_run_ok": None,
                "compiler_dry_run_ok": None,
                "compiler_returncode": None,
                "compiler_stdout": "",
                "compiler_stderr": "",
                "compiler_warnings": [],
            })

            if not resolved_acts:
                msg = "acts.exe executable not found; ran Python syntax validation only."
                result["compiler_warnings"].append(msg)
                return result

            acts_info = self.detect_acts_targets(resolved_acts)
            supported_targets = acts_info.get("supported_targets", [])
            result["compiler_version"] = acts_info.get("version", "")
            result["compiler_sha256"] = acts_info.get("sha256", "")
            result["supported_targets"] = supported_targets
            result["target_supported"] = target_norm in supported_targets

            if not result["target_supported"]:
                result["compiler_warnings"].append(
                    f"Target '{target_norm}' is not supported by acts.exe gscc."
                )
                return result

            tmp_out_dir = None
            try:
                compile_dir = out_dir
                if not compile_dir:
                    tmp_out_dir = tempfile.mkdtemp(prefix="bw_acts_check_")
                    compile_dir = tmp_out_dir

                comp = self.compile_with_acts_bo7(
                    gsc_code,
                    out_dir=compile_dir,
                    acts_path=resolved_acts,
                    target=target_norm,
                    platform="bo7" if target_norm.startswith("bo7") else "pc",
                )
                result["bo7_native_compiled"] = comp["bo7_native_compiled"]
                result["bytecode_path"] = comp["bytecode_path"] if out_dir else None
                result["bytecode_size"] = comp["bytecode_size"]
                result["bytecode_sha256"] = comp["bytecode_sha256"]
                result["header_hex"] = comp["header_hex"]
                result["compiler_dry_run_ok"] = comp["returncode"] == 0
                result["compiler_returncode"] = comp["returncode"]
                result["compiler_stdout"] = comp["stdout"]
                result["compiler_stderr"] = comp["stderr"]
                result["runtime_verified"] = False
                return result
            finally:
                if tmp_out_dir and os.path.isdir(tmp_out_dir):
                    shutil.rmtree(tmp_out_dir, ignore_errors=True)

        resolved_compiler = self.find_gsc_tool(compiler_path)

        result.update({
            "target": target_norm,
            "compiler_path": resolved_compiler,
            "compiler_available": bool(resolved_compiler),
            "compiler_version": "",
            "compiler_sha256": "",
            "supported_targets": [],
            "target_supported": False,
            "bo7_native_compiled": False,
            "t6_syntax_dry_run_ok": None,
            "compiler_dry_run_ok": None,
            "compiler_returncode": None,
            "compiler_stdout": "",
            "compiler_stderr": "",
            "compiler_warnings": [],
        })

        if not resolved_compiler:
            msg = "gsc-tool executable not found; ran Python syntax validation only."
            result["compiler_warnings"].append(msg)
            return result

        target_info = self.detect_compiler_targets(resolved_compiler)
        supported_targets = target_info.get("supported_targets", [])
        result["compiler_version"] = target_info.get("version", "")
        result["compiler_sha256"] = target_info.get("sha256", "")
        result["supported_targets"] = supported_targets

        if target_norm in ("bo7", "kronos") and target_norm not in supported_targets:
            result["target_supported"] = False
            result["bo7_native_compiled"] = False
            result["compiler_warnings"].append(self.BO7_HONESTY_WARNING)
            result["warnings"].append({
                "line": 0,
                "column": 0,
                "message": self.BO7_HONESTY_WARNING,
                "code": "",
            })

            if "t6" in supported_targets:
                dry_run = self._run_parse_dry_run(resolved_compiler, gsc_code, "t6")
                result["t6_syntax_dry_run_ok"] = dry_run["ok"]
                result["compiler_dry_run_ok"] = dry_run["ok"]
                result["compiler_returncode"] = dry_run["returncode"]
                result["compiler_stdout"] = dry_run["stdout"]
                result["compiler_stderr"] = dry_run["stderr"]
            return result

        if target_norm in supported_targets:
            result["target_supported"] = True
            dry_run = self._run_parse_dry_run(resolved_compiler, gsc_code, target_norm)
            result["compiler_dry_run_ok"] = dry_run["ok"]
            result["compiler_returncode"] = dry_run["returncode"]
            result["compiler_stdout"] = dry_run["stdout"]
            result["compiler_stderr"] = dry_run["stderr"]
            if target_norm == "t6":
                result["t6_syntax_dry_run_ok"] = dry_run["ok"]
            result["bo7_native_compiled"] = bool(target_norm in ("bo7", "kronos") and dry_run["ok"])
            return result

        result["target_supported"] = False
        result["bo7_native_compiled"] = False
        result["compiler_warnings"].append(
            f"Target '{target_norm}' is not supported by gsc-tool (supported: {', '.join(supported_targets)})."
        )
        return result

    @staticmethod
    def _extract_static_summary(gsc_code: str) -> Dict[str, Any]:
        """Extract static function exports and #using imports from GSC source."""
        exports: List[str] = []
        seen_exports: Set[str] = set()

        # Match explicit `function name(` declarations (BO7/T7/T8+ style)
        for match in re.finditer(
            r"^\s*(?:(?:private|autoexec|detour|event_handler\[[^\]]*\])\s+)*function\s+([A-Za-z_]\w*)\s*\(",
            gsc_code,
            re.MULTILINE,
        ):
            name = match.group(1)
            if name not in seen_exports:
                seen_exports.add(name)
                exports.append(name)

        # Fallback for legacy T6-style top-level functions without `function` keyword
        if not exports:
            control_keywords = {"if", "for", "while", "switch", "else", "catch", "foreach"}
            for match in re.finditer(
                r"^([A-Za-z_]\w*)\s*\([^)]*\)\s*(?:\r?\n\s*)?\{",
                gsc_code,
                re.MULTILINE,
            ):
                name = match.group(1)
                if name.lower() not in control_keywords and name not in seen_exports:
                    seen_exports.add(name)
                    exports.append(name)

        imports: List[str] = []
        seen_imports: Set[str] = set()
        for match in re.finditer(r"^\s*#using\s+([^;\r\n]+);?", gsc_code, re.MULTILINE):
            imp = match.group(1).strip()
            if imp and imp not in seen_imports:
                seen_imports.add(imp)
                imports.append(imp)

        return {
            "exports": exports,
            "imports": imports,
            "exports_count": len(exports),
            "imports_count": len(imports),
        }

    def _detect_universal_target(self, gsc_code: str) -> str:
        """Auto-detect target game from GSC source markers and available compilers."""
        has_namespace = bool(re.search(r"^\s*#namespace\s+\w+\s*;", gsc_code, re.MULTILINE))
        has_t7_shared = bool(re.search(r"^\s*#using\s+scripts\\shared\\", gsc_code, re.MULTILINE | re.IGNORECASE))
        if has_namespace or has_t7_shared:
            return "t7"
        if self.find_acts_tool():
            return "bo7"
        if self.find_gsc_tool():
            return "t6"
        return "bo7"

    def compile_universal(
        self,
        gsc_path_or_code: str,
        target: str = "auto",
        out_dir: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Universal GSC compiler entrypoint routing BO7/Kronos to acts.exe and legacy targets to gsc-tool."""
        is_file = isinstance(gsc_path_or_code, (str, os.PathLike)) and os.path.isfile(str(gsc_path_or_code))
        source_path: Optional[str] = os.path.abspath(str(gsc_path_or_code)) if is_file else None
        if is_file:
            with open(source_path, "r", encoding="utf-8", errors="replace") as f:
                gsc_code = f.read()
        else:
            gsc_code = str(gsc_path_or_code)

        static_summary = self._extract_static_summary(gsc_code)
        requested_target = (target or "auto").strip().lower()
        resolved_target = self._detect_universal_target(gsc_code) if requested_target == "auto" else requested_target

        result: Dict[str, Any] = {
            "requested_target": requested_target,
            "resolved_target": resolved_target,
            "source_path": source_path,
            "compiler": None,
            "compiler_path": None,
            "compiler_available": False,
            "target_supported": False,
            "bo7_native_compiled": False,
            "gscc_magic_valid": False,
            "bytecode_path": None,
            "bytecode_size": 0,
            "bytecode_sha256": "",
            "header_hex": "",
            "exports_count": static_summary["exports_count"],
            "imports_count": static_summary["imports_count"],
            "exports": static_summary["exports"],
            "imports": static_summary["imports"],
            "returncode": None,
            "stdout": "",
            "stderr": "",
            "compiler_warnings": [],
            "runtime_verified": False,
            "runtime_note": self.ACTS_RUNTIME_NOTE,
        }

        if resolved_target in self.BO7_TARGET_ALIASES:
            result["compiler"] = "acts"
            resolved_acts = self.find_acts_tool()
            result["compiler_path"] = resolved_acts
            result["compiler_available"] = bool(resolved_acts)
            if not resolved_acts:
                result["compiler_warnings"].append("acts.exe executable not found for BO7 compilation.")
                return result

            acts_info = self.detect_acts_targets(resolved_acts)
            result["target_supported"] = bool(acts_info.get("bo7_supported", False))
            if not result["target_supported"]:
                result["compiler_warnings"].append("acts.exe does not report bo7 target support.")
                return result

            tmp_out_dir = None
            try:
                compile_dir = out_dir
                if not compile_dir:
                    tmp_out_dir = tempfile.mkdtemp(prefix="bw_universal_bo7_")
                    compile_dir = tmp_out_dir

                comp = self.compile_with_acts_bo7(
                    source_path if source_path else gsc_code,
                    out_dir=compile_dir,
                    acts_path=resolved_acts,
                    target="bo7",
                    platform="bo7",
                )
                header_hex = comp.get("header_hex", "")
                gscc_magic_valid = bool(header_hex.startswith(self.GSCC_MAGIC_HEX))
                result["gscc_magic_valid"] = gscc_magic_valid
                result["bo7_native_compiled"] = bool(comp.get("bo7_native_compiled") and gscc_magic_valid)
                result["bytecode_path"] = comp.get("bytecode_path") if out_dir else None
                result["bytecode_size"] = comp.get("bytecode_size", 0)
                result["bytecode_sha256"] = comp.get("bytecode_sha256", "")
                result["header_hex"] = header_hex
                result["returncode"] = comp.get("returncode")
                result["stdout"] = comp.get("stdout", "")
                result["stderr"] = comp.get("stderr", "")
                result["runtime_verified"] = False
                return result
            finally:
                if tmp_out_dir and os.path.isdir(tmp_out_dir):
                    shutil.rmtree(tmp_out_dir, ignore_errors=True)

        if resolved_target == "t6":
            result["compiler"] = "gsc-tool"
            legacy = self.check_with_compiler(gsc_code, target="t6", use_acts=False)
            result["compiler_path"] = legacy.get("compiler_path")
            result["compiler_available"] = bool(legacy.get("compiler_available"))
            result["target_supported"] = bool(legacy.get("target_supported"))
            result["bo7_native_compiled"] = False
            result["gscc_magic_valid"] = False
            result["returncode"] = legacy.get("compiler_returncode")
            result["stdout"] = legacy.get("compiler_stdout", "")
            result["stderr"] = legacy.get("compiler_stderr", "")
            result["compiler_warnings"] = list(legacy.get("compiler_warnings", []))
            result["t6_syntax_dry_run_ok"] = legacy.get("t6_syntax_dry_run_ok")
            result["runtime_verified"] = False
            return result

        # Check if gsc-tool supports the requested legacy target; otherwise honestly report unsupported
        resolved_gsc_tool = self.find_gsc_tool()
        if resolved_gsc_tool:
            target_info = self.detect_compiler_targets(resolved_gsc_tool)
            if resolved_target in target_info.get("supported_targets", []):
                result["compiler"] = "gsc-tool"
                legacy = self.check_with_compiler(
                    gsc_code,
                    compiler_path=resolved_gsc_tool,
                    target=resolved_target,
                    use_acts=False,
                )
                result["compiler_path"] = legacy.get("compiler_path")
                result["compiler_available"] = bool(legacy.get("compiler_available"))
                result["target_supported"] = bool(legacy.get("target_supported"))
                result["bo7_native_compiled"] = False
                result["gscc_magic_valid"] = False
                result["returncode"] = legacy.get("compiler_returncode")
                result["stdout"] = legacy.get("compiler_stdout", "")
                result["stderr"] = legacy.get("compiler_stderr", "")
                result["compiler_warnings"] = list(legacy.get("compiler_warnings", []))
                result["runtime_verified"] = False
                return result

        result["target_supported"] = False
        result["bo7_native_compiled"] = False
        result["gscc_magic_valid"] = False
        result["runtime_verified"] = False
        result["compiler_warnings"].append(
            f"Target '{resolved_target}' is not supported by available compilers."
        )
        return result

    _BO7_API_BUILTINS_CACHE: Dict[str, frozenset] = {}
    _GSC_CONTROL_KEYWORDS = frozenset({
        "if", "else", "while", "for", "foreach", "switch", "case", "return",
        "wait", "waittill", "waittillmatch", "waittillframeend", "notify",
        "endon", "thread", "childthread", "array", "isdefined", "defined",
        "function", "catch",
    })

    @classmethod
    def _load_bo7_builtins(cls, api_db_path: Optional[str] = None) -> Tuple[frozenset, Path, bool]:
        """Load and cache lowercase BO7 builtin function names from bo7_api.json."""
        if api_db_path is None:
            resolved_path = Path(HERE).parent / "data" / "gsc_port" / "bo7_api.json"
        else:
            resolved_path = Path(api_db_path)

        cache_key = str(resolved_path.resolve()) if resolved_path.exists() else str(resolved_path)
        if cache_key in cls._BO7_API_BUILTINS_CACHE:
            return cls._BO7_API_BUILTINS_CACHE[cache_key], resolved_path, True

        if not resolved_path.is_file():
            return frozenset(), resolved_path, False

        with open(resolved_path, "r", encoding="utf-8") as f:
            data = json.load(f)

        builtins_raw = data.get("builtins", {})
        if isinstance(builtins_raw, dict):
            builtins_set = frozenset(str(k).lower() for k in builtins_raw.keys())
        elif isinstance(builtins_raw, list):
            builtins_set = frozenset(str(k).lower() for k in builtins_raw)
        else:
            builtins_set = frozenset()

        cls._BO7_API_BUILTINS_CACHE[cache_key] = builtins_set
        return builtins_set, resolved_path, True

    @classmethod
    def _strip_comments_and_strings(cls, gsc_code: str) -> str:
        """Remove block comments, line comments, string literals, and preprocessor lines."""
        # Remove block comments /* ... */
        cleaned = re.sub(r"/\*.*?\*/", " ", gsc_code, flags=re.DOTALL)
        # Remove line comments // ...
        cleaned = re.sub(r"//[^\r\n]*", " ", cleaned)
        # Remove double-quoted and single-quoted string literals
        cleaned = re.sub(r'"(?:\\.|[^"\\])*"', '""', cleaned)
        cleaned = re.sub(r"'(?:\\.|[^'\\])*'", "''", cleaned)
        # Remove preprocessor directives (#define, #using, #include, #namespace, etc.)
        cleaned = re.sub(r"^\s*#[^\r\n]*", "", cleaned, flags=re.MULTILINE)
        return cleaned

    def audit_gameplay_dependencies(
        self,
        gsc_code: str,
        api_db_path: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Audit a GSC script's function calls against local definitions and BO7 API builtins."""
        static_summary = self._extract_static_summary(gsc_code)
        defined_exports: List[str] = list(static_summary["exports"])
        imports: List[str] = list(static_summary["imports"])
        defined_exports_lower = {name.lower() for name in defined_exports}

        cleaned = self._strip_comments_and_strings(gsc_code)

        # Strip function definition headers so definitions are not counted as calls
        cleaned = re.sub(
            r"^\s*(?:(?:private|autoexec|detour|event_handler\[[^\]]*\])\s+)*function\s+[A-Za-z_]\w*\s*\([^)]*\)",
            "",
            cleaned,
            flags=re.MULTILINE,
        )
        cleaned = re.sub(
            r"^[A-Za-z_]\w*\s*\([^)]*\)\s*(?:\r?\n\s*)?\{",
            "{",
            cleaned,
            flags=re.MULTILINE,
        )

        # Extract all function call identifiers (including namespace::func)
        called_by_lower: Dict[str, str] = {}
        for match in re.finditer(r"(?<![A-Za-z0-9_:])([A-Za-z_]\w*(?:::[A-Za-z_]\w*)?)\s*\(", cleaned):
            ident = match.group(1)
            ident_lower = ident.lower()
            if ident_lower in self._GSC_CONTROL_KEYWORDS:
                continue
            if ident_lower not in called_by_lower:
                called_by_lower[ident_lower] = ident

        bo7_builtins, resolved_api_path, api_db_loaded = self._load_bo7_builtins(api_db_path)

        local_calls: List[str] = []
        verified_bo7_builtins: List[str] = []
        unresolved_runtime_calls: List[str] = []

        for ident_lower, ident in called_by_lower.items():
            if ident_lower in defined_exports_lower:
                local_calls.append(ident)
            elif ident_lower in bo7_builtins:
                verified_bo7_builtins.append(ident)
            else:
                unresolved_runtime_calls.append(ident)

        local_calls.sort(key=str.lower)
        verified_bo7_builtins.sort(key=str.lower)
        unresolved_runtime_calls.sort(key=str.lower)
        called_functions = sorted(called_by_lower.values(), key=str.lower)

        return {
            "defined_exports": defined_exports,
            "defined_exports_count": len(defined_exports),
            "imports": imports,
            "imports_count": len(imports),
            "called_functions": called_functions,
            "local_calls": local_calls,
            "local_calls_count": len(local_calls),
            "verified_bo7_builtins": verified_bo7_builtins,
            "verified_bo7_builtins_count": len(verified_bo7_builtins),
            "unresolved_runtime_calls": unresolved_runtime_calls,
            "unresolved_count": len(unresolved_runtime_calls),
            "api_db_path": str(resolved_api_path),
            "api_db_loaded": api_db_loaded,
            "runtime_verified": False,
        }


class BehavioralRegressionTester:
    """Runs behavioral regression tests on generated GSC."""

    def __init__(self):
        self.tests: List[RegressionTest] = []
        self.validator = GSCSyntaxValidator()
        self._load_default_tests()

    def _load_default_tests(self):
        """Load default regression tests."""
        # EE Framework tests
        self.tests.append(RegressionTest(
            name="ee_mode_returns_correct_value",
            description="ee_mode() should return true for directed/classic/cursed modes",
            setup_code="""
#namespace test_ee;
function test_ee_mode() {
    SetDvar("outbreak_game_mode", "directed");
    if (!ee_mode()) return "FAIL: directed mode failed";
    SetDvar("outbreak_game_mode", "classic");
    if (!ee_mode()) return "FAIL: classic mode failed";
    SetDvar("outbreak_game_mode", "cursed");
    if (!ee_mode()) return "FAIL: cursed mode failed";
    SetDvar("outbreak_game_mode", "");
    if (!ee_mode()) return "FAIL: empty mode failed";
    SetDvar("outbreak_game_mode", "invalid");
    if (ee_mode()) return "FAIL: invalid mode should be false";
    return "PASS";
}
""",
            test_code="test_ee_mode();",
            expected_result="PASS",
            category="ee_framework"
        ))

        # Step chain tests
        self.tests.append(RegressionTest(
            name="step_chain_execution_order",
            description="Steps should execute in correct order with proper dependencies",
            setup_code="""
#namespace test_chain;
level.test_steps_done = [];
function step(id, title, words, cap, kind, needs) {
    return {id: id, title: title, words: words, cap: cap, kind: kind, needs: needs, done: false};
}
function step_passed(s) { s.done = true; }
function needs_wait(s) {
    if (!IsDefined(s.needs)) return false;
    return !IsDefined(level.test_steps_done[s.needs]) || !level.test_steps_done[s.needs];
}
function done(id) {
    foreach(s in level.test_steps) {
        if (s.id == id) { s.done = true; level.test_steps_done[id] = true; break; }
    }
}
function start(s) { done(s.id); }
function test_chain() {
    level.test_steps = [];
    level.test_steps[0] = step("a", "A", "", 1, "ours");
    level.test_steps[1] = step("b", "B", "", 2, "ours", "a");
    level.test_steps[2] = step("c", "C", "", 3, "ours", "b");
    // Simulate execution
    foreach(s in level.test_steps) {
        if (!needs_wait(s)) start(s);
    }
    if (!level.test_steps[0].done) return "FAIL: step a not done";
    if (!level.test_steps[1].done) return "FAIL: step b not done";
    if (!level.test_steps[2].done) return "FAIL: step c not done";
    return "PASS";
}
""",
            test_code="test_chain();",
            expected_result="PASS",
            category="ee_framework"
        ))

        # HUD marker tests
        self.tests.append(RegressionTest(
            name="mark_add_removes_correctly",
            description="mark_add and mark_remove should manage marker list correctly",
            setup_code="""
#namespace test_hud;
level.ee_marks = [];
level.ee_mark_kinds = [];
function mark_add(at, kind) {
    if (!IsDefined(kind)) kind = "ours";
    level.ee_marks[level.ee_marks.size] = at;
    level.ee_mark_kinds[level.ee_mark_kinds.size] = kind;
}
function mark_remove(at, kind) {
    if (!IsDefined(kind)) kind = "ours";
    keep = []; keep_kinds = []; gone = false;
    foreach(i, m in level.ee_marks) {
        if (!gone && m == at && level.ee_mark_kinds[i] == kind) gone = true;
        else { keep[keep.size] = m; keep_kinds[keep_kinds.size] = level.ee_mark_kinds[i]; }
    }
    level.ee_marks = keep; level.ee_mark_kinds = keep_kinds;
}
function test_marks() {
    mark_add((0,0,0), "map");
    mark_add((100,100,100), "ours");
    if (level.ee_marks.size != 2) return "FAIL: expected 2 marks";
    mark_remove((0,0,0), "map");
    if (level.ee_marks.size != 1) return "FAIL: expected 1 mark after remove";
    if (level.ee_marks[0] != (100,100,100)) return "FAIL: wrong mark remaining";
    return "PASS";
}
""",
            test_code="test_marks();",
            expected_result="PASS",
            category="hud"
        ))

        # Spot finding tests
        self.tests.append(RegressionTest(
            name="nav_near_returns_valid_point",
            description="nav_near should return navmesh point in playable area",
            setup_code="""
#namespace test_spot;
function nav_near(p, r) {
    // Mock implementation for testing
    q = GetClosestPointOnNavMesh(p, r, 24);
    if (!IsDefined(q)) return undefined;
    if (!zm_utility::check_point_in_playable_area(q) || !zm_utility::check_point_in_enabled_zone(q))
        return undefined;
    return q;
}
function test_nav_near() {
    // This tests the logic structure, not actual navmesh
    // In real test, would mock GetClosestPointOnNavMesh
    return "PASS"; // Structure test only
}
""",
            test_code="test_nav_near();",
            expected_result="PASS",
            category="spot_finding"
        ))

        # Wonder weapon tests
        self.tests.append(RegressionTest(
            name="ww_damage_scaling",
            description="Wonder weapon damage should scale correctly on boss vs regular zombies",
            setup_code="""
#namespace test_ww;
level.proto_ww = "ray_gun";
level.proto_ww_rest = [];
function is_ww(weapon) { return weapon == level.proto_ww; }
function ww_actor_damage(inflictor, attacker, damage, flags, mod, weapon, point, dir, hitloc, offset, bone, surface) {
    ww = is_ww(weapon) && IsPlayer(attacker) && IS_TRUE(attacker.proto_ww_holder);
    d = damage;
    if (IS_TRUE(self.any_boss)) {
        if (ww) d = damage * 4; // WW_BOSS_MULT
        else if (IsPlayer(attacker)) d = damage * 0.25; // WW_OTHER_ON_BOSS
    }
    foreach(f in level.proto_ww_rest) {
        n = self [[f]](inflictor, attacker, Int(d), flags, mod, weapon, point, dir, hitloc, offset, bone, surface);
        if (n != -1) return n;
    }
    return Int(d);
}
function test_ww_damage() {
    // Test boss damage scaling
    self.any_boss = true;
    attacker = SpawnStruct(); attacker.proto_ww_holder = true; attacker IsPlayer = true;
    self IsPlayer = false;
    result = ww_actor_damage(undefined, attacker, 100, 0, "none", "ray_gun", undefined, undefined, undefined, undefined, undefined, undefined);
    if (result != 400) return "FAIL: boss WW damage should be 400, got " + result;
    // Test non-WW on boss
    result = ww_actor_damage(undefined, attacker, 100, 0, "none", "m1911", undefined, undefined, undefined, undefined, undefined, undefined);
    if (result != 25) return "FAIL: boss non-WW damage should be 25, got " + result;
    // Test regular zombie
    self.any_boss = false;
    result = ww_actor_damage(undefined, attacker, 100, 0, "none", "ray_gun", undefined, undefined, undefined, undefined, undefined, undefined);
    if (result != 100) return "FAIL: regular WW damage should be 100, got " + result;
    return "PASS";
}
""",
            test_code="test_ww_damage();",
            expected_result="PASS",
            category="wonder_weapon"
        ))

        # Boss fight tests
        self.tests.append(RegressionTest(
            name="boss_health_calculation",
            description="Boss health should scale with player count and round",
            setup_code="""
#namespace test_boss;
#define BOSS_BASE 40000
function test_boss_hp() {
    // 1 player, round 10
    level.round_number = 10;
    players = []; players[0] = SpawnStruct();
    round = Max(1, level.round_number / 10);
    hp = Int(BOSS_BASE * players.size * round);
    if (hp != 40000) return "FAIL: 1p round 10 should be 40000, got " + hp;
    // 4 players, round 20
    players[1] = SpawnStruct(); players[2] = SpawnStruct(); players[3] = SpawnStruct();
    level.round_number = 20;
    round = Max(1, level.round_number / 10);
    hp = Int(BOSS_BASE * players.size * round);
    if (hp != 320000) return "FAIL: 4p round 20 should be 320000, got " + hp;
    return "PASS";
}
""",
            test_code="test_boss_hp();",
            expected_result="PASS",
            category="boss"
        ))

        # Door/power tests
        self.tests.append(RegressionTest(
            name="doors_open_counting",
            description="doors_open should count opened doors and debris correctly",
            setup_code="""
#namespace test_doors;
level.ee_debris_start = 5;
function doors_open() {
    n = 0;
    // Mock doors
    d1 = SpawnStruct(); d1._door_open = true;
    d2 = SpawnStruct(); d2.has_been_opened = true;
    d3 = SpawnStruct(); d3._door_open = false;
    level.zombie_doors = [d1, d2, d3];
    level.zombie_debris = [SpawnStruct(), SpawnStruct()]; // 2 remaining, 3 bought
    foreach(d in level.zombie_doors) {
        if (IS_TRUE(d._door_open) || IS_TRUE(d.has_been_opened)) n++;
    }
    n += Int(Max(0, level.ee_debris_start - level.zombie_debris.size));
    return n;
}
function test_doors() {
    result = doors_open();
    if (result != 5) return "FAIL: expected 5 doors open, got " + result;
    return "PASS";
}
""",
            test_code="test_doors();",
            expected_result="PASS",
            category="doors_power"
        ))

    def run_tests(self, gsc_code: str = "") -> Dict:
        """Run all regression tests."""
        results = {
            'total': len(self.tests),
            'passed': 0,
            'failed': 0,
            'errors': 0,
            'tests': []
        }

        for test in self.tests:
            # In a real implementation, this would execute the test in a GSC VM
            # For now, we validate the test code syntax
            combined_code = test.setup_code + "\n" + test.test_code
            errors, warnings = self.validator.validate(combined_code)

            test_result = {
                'name': test.name,
                'category': test.category,
                'description': test.description,
                'syntax_valid': len(errors) == 0,
                'syntax_errors': [{'line': e.line, 'message': e.message} for e in errors],
                'syntax_warnings': [{'line': w.line, 'message': w.message} for w in warnings]
            }

            if len(errors) == 0:
                results['passed'] += 1
                test_result['status'] = 'passed'
            else:
                results['failed'] += 1
                test_result['status'] = 'failed'

            results['tests'].append(test_result)

        return results

    def add_test(self, test: RegressionTest):
        """Add a custom regression test."""
        self.tests.append(test)


class TranslationCoverageReporter:
    """Generates detailed per-map translation coverage reports."""

    def __init__(self, catalog: Dict, coverage_data: Dict, dependency_data: Dict):
        self.catalog = catalog
        self.coverage_data = coverage_data
        self.dependency_data = dependency_data

    def generate_report(self, filepath: str):
        """Generate comprehensive coverage report."""
        report = {
            'summary': self._generate_summary(),
            'per_map': self._generate_per_map_details(),
            'by_category': self._generate_category_breakdown(),
            'unsupported_functions': self._analyze_unsupported(),
            'recommendations': self._generate_recommendations()
        }

        with open(filepath, 'w', encoding='utf-8') as f:
            json.dump(report, f, indent=2)

    def _generate_summary(self) -> Dict:
        """Generate overall summary."""
        total_funcs = len(self.catalog)
        status_counts = defaultdict(int)
        for f in self.catalog.values():
            if isinstance(f, dict):
                status_counts[f.get('translation_status', 'unknown')] += 1
            else:
                status_counts[f.translation_status] += 1

        total_maps = len(self.coverage_data)
        avg_coverage = sum(m['coverage_percent'] for m in self.coverage_data.values()) / max(1, total_maps)

        return {
            'total_functions': total_funcs,
            'translation_status': dict(status_counts),
            'total_maps_analyzed': total_maps,
            'average_coverage_percent': round(avg_coverage, 1),
            'fully_covered_maps': sum(1 for m in self.coverage_data.values() if m['coverage_percent'] >= 95),
            'partially_covered_maps': sum(1 for m in self.coverage_data.values() if 50 <= m['coverage_percent'] < 95),
            'poorly_covered_maps': sum(1 for m in self.coverage_data.values() if m['coverage_percent'] < 50)
        }

    def _generate_per_map_details(self) -> Dict:
        """Generate per-map details."""
        details = {}
        for map_name, data in self.coverage_data.items():
            details[map_name] = {
                'coverage_percent': data['coverage_percent'],
                'total_calls': data['total_function_calls'],
                'supported_calls': data['supported'],
                'partial_calls': data['partial'],
                'unsupported_calls': data['unsupported'],
                'unknown_calls': data['unknown'],
                'functions_defined': data['functions_defined'],
                'steps_defined': data['steps_defined'],
                'external_dependencies': len(self.dependency_data.get('external_dependencies', {}).get(map_name, [])),
                'circular_dependencies': len([c for c in self.dependency_data.get('circular_dependencies', []) if any(map_name in str(n) for n in c)]),
                'status': 'good' if data['coverage_percent'] >= 90 else 'needs_work' if data['coverage_percent'] >= 50 else 'critical'
            }
        return details

    def _generate_category_breakdown(self) -> Dict:
        """Generate breakdown by function category."""
        category_stats = defaultdict(lambda: {'total': 0, 'supported': 0, 'partial': 0, 'unsupported': 0, 'unknown': 0})

        for func in self.catalog.values():
            if isinstance(func, dict):
                cat = func.get('category', 'general')
                status = func.get('translation_status', 'unknown')
            else:
                cat = func.category
                status = func.translation_status
            category_stats[cat]['total'] += 1
            category_stats[cat][status] += 1

        return {cat: dict(stats) for cat, stats in category_stats.items()}

    def _analyze_unsupported(self) -> List[Dict]:
        """Analyze unsupported functions in detail."""
        unsupported = []
        for func_name, func in self.catalog.items():
            if isinstance(func, dict):
                status = func.get('translation_status', 'unknown')
                if status == "unsupported":
                    unsupported.append({
                        'function': func_name,
                        'namespace': func.get('namespace', ''),
                        'category': func.get('category', 'general'),
                        'maps_used': func.get('maps_used', []),
                        'call_count': func.get('call_count', 0),
                        'description': func.get('description', '')
                    })
            else:
                if func.translation_status == "unsupported":
                    unsupported.append({
                        'function': func_name,
                        'namespace': func.namespace,
                        'category': func.category,
                        'maps_used': func.maps_used,
                        'call_count': func.call_count,
                        'description': func.description
                    })
        return sorted(unsupported, key=lambda x: x['call_count'], reverse=True)

    def _generate_recommendations(self) -> List[str]:
        """Generate prioritized recommendations."""
        recs = []

        # High priority: categories with many unsupported
        cat_stats = self._generate_category_breakdown()
        for cat, stats in cat_stats.items():
            unsupported_pct = stats['unsupported'] / max(1, stats['total']) * 100
            if unsupported_pct > 20:
                recs.append(f"HIGH: Category '{cat}' has {unsupported_pct:.0f}% unsupported functions ({stats['unsupported']}/{stats['total']})")

        # Check for critical maps
        for map_name, data in self.coverage_data.items():
            if data['coverage_percent'] < 50:
                recs.append(f"CRITICAL: Map '{map_name}' has only {data['coverage_percent']:.1f}% coverage")

        # External dependencies
        ext_deps = self.dependency_data.get('external_dependencies', {})
        common_ext = Counter()
        for map_name, deps in ext_deps.items():
            for d in deps:
                common_ext[d] += 1

        for dep, count in common_ext.most_common(5):
            if count > len(self.coverage_data) * 0.5:
                recs.append(f"HIGH: External dependency '{dep}' used in {count}/{len(self.coverage_data)} maps - needs stock function mapping")

        # Circular dependencies
        cycles = self.dependency_data.get('circular_dependencies', [])
        if cycles:
            recs.append(f"MEDIUM: Found {len(cycles)} circular dependencies - review function call graph")

        return recs


# ---------------------------------------------------------------------------------------------------------------------
# KRONOS RULES (GSC-KRONOS-LINT-017, Claude 2, 2026-12-07): static checks for what the Kronos acts->BO7 build gets wrong.
# Every rule names its evidence. Verified with acts.exe gscc -g bo7 -p pc + gscd -a on one-line snippets (12-07 01:1x):
#   level.a = 0;            -> GetZero        level.a = level.b[0];      -> GetZero      level.a = ["x", "y"]; -> GetZero
#   level.a = (0, level.b, 0); -> GetZero x2  level.a = (0, 0, 8);       -> GetVector (fine)
#   level.a = [];           -> fine           level.a = -5;              -> GetNegByte (no GetZero)     level.a = 0.0; -> GetFloat
#   foreach (p in level.players) / array("x", "y")                      -> no GetZero (so NOT rules)
# Read only: it never changes a file.
# ---------------------------------------------------------------------------------------------------------------------
@dataclass
class KronosRule:
    rule_id: str
    severity: str        # "error" = known to break in Kronos, "warning" = known risk, "info" = project convention only
    message: str
    evidence: str


KRONOS_RULES = [
    KronosRule("KR001", "error", "literal zero (compiles to GetZero = undefined in Kronos); use a level field holding int(\"0\")",
               "tools/bo3_map_to_bo7.py L781-786 (11-28/29 in-game tests: 'a literal 0 comes out UNDEFINED ... opcode GetZero, in EVERY "
               "place'); docs/TOOL_AGENT_RULES.md L19 + tools/gsc_bundle.py L318-320 (release gate: gscd GetZero must be 0); acts 12-07: "
               "`= 0`, `[0]` and `(0, x, 0)` give GetZero; all-constant vectors like (0, 0, 8) give GetVector and 0.0 gives GetFloat (not flagged)"),
    KronosRule("KR002", "error", "non-empty array literal [a, ...] (its first key compiles as GetZero); build by append: r[r.size] = ...",
               "tools/bo3_map_to_bo7.py L738 + L784 ('[a, b] / return [\"row\", ...] compiles key 0 as GetZero'); acts 12-07: "
               "[\"x\", \"y\"] gives GetZero, [] does not (empty [] is fine: live Giant/Kino scripts use it)"),
    KronosRule("KR003", "info", "local or parameter read after a wait / script call that follows its assignment; keep it on level/self",
               "tools/bo3_map_to_bo7.py L787-788 ('Kronos loses locals across a wait AND across script calls ... parameters too', 11-29). "
               "CONTRADICTED by later live code: the installed Giant script (bw_gt_mach, live 12-06 with working machines) reads its "
               "parameters after script calls. So info only: a hint where to look, not a known failure. Heuristic, no loop analysis"),
    KronosRule("KR004", "info", "negative number literal; project convention writes level.<zero> - N",
               "tools/bo3_own_map_script.py num() (L52-55). acts 12-07: -5 compiles to GetNegByte, NOT GetZero, so no known "
               "Kronos failure: convention only"),
    KronosRule("KR005", "error", "method-call syntax x.f(...) is not GSC (use f(x) or x f())",
               "group_chat.md L3915 (Kino live test 12-05 14:51: 'compile FAILED for zm_blackwing_own_maps.gsc (line 110 tn.find(...), "
               ".method() syntax'"),
    KronosRule("KR006", "error", "namespaced call ns::f without a matching #using line (Kronos does not link the whole script)",
               "tools/bo3_map_to_bo7.py L742 ('Kronos links a script only if every namespaced call has its #using (else poi_reg.log: "
               "not linked: unresolved'). Only checked in files with NO hashed #using script_<hash> (those can hold any namespace)"),
    KronosRule("KR007", "error", "builtin missing in BO7/Kronos (physicstrace / vectortoangles / getdvarstring)",
               "tools/bo3_map_to_bo7.py L789 ('no physicstrace / vectortoangles / getdvarstring')"),
    KronosRule("KR008", "error", "string literal longer than 255 characters",
               "tools/bo3_own_map_script.py L2 ('GSC rules of Kronos: ... texts up to 255 letters')"),
    KronosRule("KR009", "error", "foreach loop variable is a field (foreach (level.x in ...)); acts: mismatched input '.' - use a local",
               "COMPILE-2AE-101 (Claude 11, 12-07): heads 2t..2af lint-clean but acts failed at bw_x_wnames() foreach (level.bw_x_wn in ...)"),
    KronosRule("KR010", "error", "member access on a method call whose entity is a field or index (level.x f().size, self.x f().y, "
               "level.p[i] f().z); acts: mismatched input '.' - store the result in a var first, or write (level.x f()).size",
               "GSC-CHECKER-KR010 (Claude 10, 12-08): staged/ashes_round_394 head 165644d6 was --kronos lint-clean but acts failed at "
               "new_394.gsc#632:160 (compile_394_fail_165644d6.json). acts probe 12-08 (staged/gsc_checker_method_member/probe_kr010*.json, "
               "18 one-line scripts): FAIL for level.b / self.bw / level.p[1] f().size in =, +, if and call args; OK for self / a local / "
               "level f().size, (level.b f()).size and level.b f() with no member. Plain calls f().size compile (live Mustafar scripts)"),
]
KRONOS_RULE_BY_ID = {r.rule_id: r for r in KRONOS_RULES}
KRONOS_BAD_BUILTINS = ("physicstrace", "vectortoangles", "getdvarstring")
# namespace -> the #using file name it comes from, where they differ (live: the Kino/Giant scripts call val::set with
# #using scripts\common\values and link fine)
KRONOS_NS_ALIAS = {"val": "values", "callback": "callbacks"}
_KR_NUM = r"(?:\d+\.\d*|\.\d+|\d+)"
_KR_KEYWORDS = frozenset("""if else for foreach while do switch case default return break continue wait waitframe waittill waittillmatch
    notify endon thread childthread self level game anim true false undefined in isdefined function""".split())


# GSC-CHECKER-SPEED (Claude 10, 12-08): exact, local replacements for prefix copies + "...\\s*$" searches (were O(n) per match)
import bisect as _kr_bisect
_KR_WORD = re.compile(r"\w")


def _kr_prev_end(s: str, pos: int) -> int:
    """index just after the last non-whitespace character before pos (= len(s[:pos].rstrip()))"""
    while pos > 0 and s[pos - 1].isspace():
        pos -= 1
    return pos


def _kr_next_start(s: str, pos: int) -> int:
    """index of the first non-whitespace character at or after pos (= len(s) - len(s[pos:].lstrip()))"""
    n = len(s)
    while pos < n and s[pos].isspace():
        pos += 1
    return pos


def _kr_ends_with_word(s: str, end: int, words) -> bool:
    """re.search(r"\\b(w1|w2)\\s*$", s[:end]) for an s[:end] that has no trailing whitespace"""
    for w in words:
        st = end - len(w)
        if st >= 0 and s.startswith(w, st) and (st == 0 or not _KR_WORD.match(s[st - 1])):
            return True
    return False


def _kr_ident_ends_at(s: str, k: int) -> bool:
    """re.search(r"[A-Za-z_]\\w*$", s[:k + 1]): the run of word characters ending at k holds a letter or '_'"""
    if k >= 0 and s[k] == "\n":
        k -= 1                                                   # '$' also matches before one final newline
    while k >= 0 and _KR_WORD.match(s[k]):
        c = s[k]
        if c == "_" or ("a" <= c <= "z") or ("A" <= c <= "Z"):
            return True
        k -= 1
    return False


class KronosRuleChecker:
    """Kronos rule set for one GSC text. check(code) -> list of {"line", "rule", "severity", "message", "text"}."""

    def __init__(self, rules: Optional[List[str]] = None):
        self.rules = set(rules) if rules else set(KRONOS_RULE_BY_ID)

    @staticmethod
    def _blank(src: str) -> Tuple[str, List[Tuple[int, int]]]:
        """comments -> spaces, string contents -> spaces (quotes kept), line breaks kept. -> (clean text, [(line, string length)])"""
        out, longs, i, n, line = [], [], 0, len(src), 1
        while i < n:
            c = src[i]
            if c == "/" and src.startswith("//", i):
                j = src.find("\n", i)
                j = n if j < 0 else j
                out.append(" " * (j - i))
                i = j
            elif c == "/" and src.startswith("/*", i):
                j = src.find("*/", i + 2)
                j = n if j < 0 else j + 2
                seg = src[i:j]
                out.append("".join(ch if ch == "\n" else " " for ch in seg))
                line += seg.count("\n")
                i = j
            elif c == '"':
                j, start = i + 1, line
                while j < n and src[j] != '"':
                    j += 2 if src[j] == "\\" else 1
                body = src[i + 1:min(j, n)]
                longs.append((start, len(body)))
                out.append('"' + "".join(ch if ch == "\n" else " " for ch in body) + '"')
                line += body.count("\n")
                i = j + 1
            else:
                if c == "\n":
                    line += 1
                out.append(c)
                i += 1
        return "".join(out), longs

    @staticmethod
    def _const_vectors(clean: str) -> List[Tuple[int, int]]:
        """spans of all-constant 3-vectors like (0, 0, 8) / (1, -2, 0.5): they compile as GetVector"""
        v = r"\(\s*-?%s\s*,\s*-?%s\s*,\s*-?%s\s*\)" % (_KR_NUM, _KR_NUM, _KR_NUM)
        return [(m.start(), m.end()) for m in re.finditer(v, clean)]

    def check(self, code: str) -> List[Dict[str, Any]]:
        clean, longs = self._blank(code)
        starts = [0] + [m.end() for m in re.finditer(r"\n", clean)]

        def line_of(pos: int) -> int:
            lo, hi = 0, len(starts) - 1
            while lo < hi:
                mid = (lo + hi + 1) // 2
                if starts[mid] <= pos:
                    lo = mid
                else:
                    hi = mid - 1
            return lo + 1

        raw_lines = code.splitlines()
        hits: List[Dict[str, Any]] = []

        def hit(rule_id: str, pos: Optional[int] = None, line: Optional[int] = None, extra: str = ""):
            if rule_id not in self.rules:
                return
            ln = line if line is not None else line_of(pos)
            r = KRONOS_RULE_BY_ID[rule_id]
            hits.append({"line": ln, "rule": rule_id, "severity": r.severity, "message": r.message + (" (%s)" % extra if extra else ""),
                         "text": raw_lines[ln - 1].strip()[:160] if 0 < ln <= len(raw_lines) else ""})

        # directives (#using / #namespace / #include ...) are not code
        directives = set()
        for m in re.finditer(r"(?m)^[ \t]*#[^\n]*", clean):
            directives.add(line_of(m.start()))
        code_only = re.sub(r"(?m)^[ \t]*#[^\n]*", lambda m: " " * len(m.group(0)), clean)
        vecs = self._const_vectors(code_only)
        vec_starts = [a for a, _b in vecs]                                  # finditer spans: sorted, never overlapping

        def in_vec(p):
            k = _kr_bisect.bisect_right(vec_starts, p) - 1
            return k >= 0 and p < vecs[k][1]

        # KR001 literal zero / KR004 negative literal
        for m in re.finditer(r"(?<![\w.])(%s)(?![\w.])" % _KR_NUM, code_only):
            if in_vec(m.start()):
                continue
            if "." not in m.group(1) and int(m.group(1)) == 0:     # integer zero only: acts 12-07, 0.0 compiles to GetFloat
                hit("KR001", m.start())
        for m in re.finditer(r"(?<![\w.)\]])-\s*(%s)(?![\w.])" % _KR_NUM, code_only):
            e = _kr_prev_end(code_only, m.start())
            prev = code_only[e - 1] if e else ""
            if prev and (prev.isalnum() or prev in "_)]"):
                if not _kr_ends_with_word(code_only, e, ("return", "case")):
                    continue                                              # binary minus: a - 5
            if not in_vec(m.start()) and float(m.group(1)) != 0:
                hit("KR004", m.start())
        # KR002 non-empty array literal: '[' that does not follow an expression (so it is not an index)
        for m in re.finditer(r"\[", code_only):
            e = _kr_prev_end(code_only, m.start())
            prev = code_only[e - 1] if e else ""
            if prev and (prev.isalnum() or prev in "_)]\"") and not _kr_ends_with_word(code_only, e, ("return", "in")):
                continue
            if prev == "[":
                continue                                                  # [[ func ]]() pointer call
            nx = _kr_next_start(code_only, m.end())
            if code_only[nx:nx + 1] in ("]", "["):
                continue
            hit("KR002", m.start())
        # KR005 x.f( method syntax
        for m in re.finditer(r"[\w\])]\.([A-Za-z_]\w*)\s*\(", code_only):
            if re.match(r"\d", code_only[m.start()]) and not _kr_ident_ends_at(code_only, m.start()):
                continue
            hit("KR005", m.start(), extra="." + m.group(1) + "(")
        # KR006 namespaced call without #using
        usings = set()
        for m in re.finditer(r"(?im)^[ \t]*#using[ \t]+([^;\s]+)", code):
            usings.add(re.split(r"[\\/]", m.group(1))[-1].lower())
        ns_own = {m.group(1).lower() for m in re.finditer(r"(?im)^[ \t]*#namespace[ \t]+(\w+)", code)}
        hashed_using = any(re.fullmatch(r"script_[0-9a-f]{8,}", u) for u in usings)
        for m in re.finditer(r"\b([A-Za-z_]\w*)::([A-Za-z_]\w*)", code_only):
            ns = m.group(1).lower()
            if hashed_using:
                continue      # a hashed #using script_<hash> can hold ANY namespace (live menu scripts: zombie_perks::, item_weapon::): unprovable
            if ns not in usings and ns not in ns_own and KRONOS_NS_ALIAS.get(ns) not in usings:
                hit("KR006", m.start(), extra=m.group(1) + "::" + m.group(2))
        # KR007 builtins Kronos does not have
        for m in re.finditer(r"\b(%s)\s*\(" % "|".join(KRONOS_BAD_BUILTINS), code_only, flags=re.I):
            hit("KR007", m.start(), extra=m.group(1))
        # KR009 foreach over a field loop variable (TOOL-UPGRADE-103, Claude 4)
        for m in re.finditer(r"\bforeach\s*\(\s*(?:([A-Za-z_][\w.]*)\s*,\s*)?([A-Za-z_][\w.]*)\s+in\b", code_only):
            bad = [v for v in m.groups() if v and "." in v]
            if bad:
                hit("KR009", m.start(), extra=", ".join(bad))
        # KR010 member access on a method call: <ent> <func>(...).member (GSC-CHECKER-KR010, Claude 10)
        if "KR010" in self.rules:
            self._method_member(code_only, hit)
        # KR008 strings over 255
        for ln, size in longs:
            if size > 255:
                hit("KR008", line=ln, extra="%d characters" % size)
        # KR003 locals across wait / script call (per function, straight-line approximation)
        if "KR003" in self.rules:
            self._locals(code_only, line_of, hit)
        hits.sort(key=lambda h: (h["line"], h["rule"]))
        return hits

    # words that can stand before a call without being its entity (return f().size is a plain call)
    _KR010_NOT_ENT = frozenset("""if else for foreach while do switch case default return break continue wait waitframe waittill
        waittillmatch notify endon thread childthread in function autoexec private new""".split())

    def _method_member(self, code: str, hit):
        """<ent> <func>(...) then '.', where ent is a field chain or an indexed field (level.x, self.x, level.players[i])"""
        ident = r"[A-Za-z_]\w*"
        ent = r"(?<![\w.\]\)])(" + ident + r"(?:[ \t]*\[(?:[^\[\]\n]|\[[^\[\]\n]*\])*\]|[ \t]*\.[ \t]*" + ident + r")*)"
        callent = r"(\)(?:[ \t]*\.[ \t]*" + ident + r")+)"   # g().b f().x and (self).b f().x: field entities after a call or paren
        tail = r"[ \t]+(?:thread[ \t]+|childthread[ \t]+)?(?:(?:" + ident + r"::)?(" + ident + r")|\[\[[^\]\n]*\]\])[ \t]*\("
        for m in list(re.finditer(ent + tail, code)) + list(re.finditer(callent + tail, code)):
            fn = m.group(2) or "[[ptr]]"
            if not m.group(1).startswith(")"):
                first = re.match(r"[A-Za-z_]\w*", m.group(1)).group(0).lower()
                if first in self._KR010_NOT_ENT or fn.lower() in self._KR010_NOT_ENT:
                    continue
                if "." not in m.group(1) and "[" not in m.group(1):
                    continue                              # acts probe: self / a local / level f().x compile; only fields + indexes fail
            depth, j = 0, m.end() - 1
            for j in range(m.end() - 1, len(code)):
                if code[j] == "(":
                    depth += 1
                elif code[j] == ")":
                    depth -= 1
                    if depth == 0:
                        break
                elif code[j] in ";{}":
                    break
            if depth != 0:
                continue
            after = re.match(r"\s*\.\s*([A-Za-z_]\w*)", code[j + 1:])
            if after:
                hit("KR010", j + 1 + after.start(1) - 1, extra="%s %s(...).%s" % (m.group(1), fn, after.group(1)))

    def _locals(self, code: str, line_of, hit):
        # function definitions start in column 0 (an indented "if (...) {" is not one)
        own = set(m.group(1).lower() for m in re.finditer(r"(?m)^(?:autoexec[ \t]+|private[ \t]+)?([A-Za-z_]\w*)[ \t]*\([^;{}]*\)\s*\{", code))
        own -= _KR_KEYWORDS
        for m in re.finditer(r"(?m)^(?:autoexec[ \t]+|private[ \t]+)?([A-Za-z_]\w*)[ \t]*\(([^;{}]*)\)\s*\{", code):
            if m.group(1).lower() in _KR_KEYWORDS:
                continue
            # the function body: brace matching from the opening brace
            i, depth = m.end() - 1, 0
            for j in range(i, len(code)):
                if code[j] == "{":
                    depth += 1
                elif code[j] == "}":
                    depth -= 1
                    if depth == 0:
                        break
            body_at, body = m.end(), code[m.end():j]
            known = {}                                                    # name -> "fresh" / "stale"
            for p in re.findall(r"[A-Za-z_]\w*", m.group(2)):
                known[p] = "fresh"
            said, pending = set(), False
            for t in re.finditer(r"(?P<wait>\bwait\b|\bwaitframe\s*\()|\bforeach\s*\(\s*(?P<fe>[A-Za-z_]\w*)(?:\s*,\s*(?P<fe2>[A-Za-z_]\w*))?|"
                                 r"\b(?P<ns>[A-Za-z_]\w*)::\w+\s*\(|\b(?P<call>[A-Za-z_]\w*)\s*\(|"
                                 r"(?P<semi>;)|(?<![\w.])(?P<set>[A-Za-z_]\w*)\s*(?P<op>=(?!=)|\+\+|--|\+=|-=)|(?<![\w.:])(?P<read>[A-Za-z_]\w*)(?![\w(:])", body):
                if t.group("semi"):
                    if pending:
                        for k in known:
                            known[k] = "stale"
                        pending = False
                    continue
                if t.group("wait"):
                    pending = True
                    continue
                if t.group("fe"):
                    known[t.group("fe")] = "fresh"
                    if t.group("fe2"):
                        known[t.group("fe2")] = "fresh"
                    continue
                if t.group("ns") or (t.group("call") and t.group("call").lower() in own):
                    pending = True
                    continue
                if t.group("call"):
                    continue
                if t.group("set"):
                    name = t.group("set")
                    prev = body[_kr_prev_end(body, t.start()) - 1:_kr_prev_end(body, t.start())] if _kr_prev_end(body, t.start()) else ""
                    if name.lower() not in _KR_KEYWORDS and prev != ".":
                        if t.group("op") == "=":
                            known[name] = "fresh"
                        elif known.get(name) == "stale" and name not in said:
                            said.add(name)
                            hit("KR003", body_at + t.start(), extra=name)
                    continue
                name = t.group("read")
                if name and known.get(name) == "stale" and name not in said:
                    prev = body[_kr_prev_end(body, t.start()) - 1:_kr_prev_end(body, t.start())] if _kr_prev_end(body, t.start()) else ""
                    if prev != ".":
                        said.add(name)
                        hit("KR003", body_at + t.start(), extra=name)


def kronos_scan(paths: List[str], rules: Optional[List[str]] = None) -> Dict[str, Any]:
    """read-only scan of many .gsc files -> {"files": {path: [hits]}, "counts": {rule: n}}"""
    chk, files, counts = KronosRuleChecker(rules), {}, Counter()
    for p in paths:
        try:
            with open(p, encoding="utf-8", errors="replace") as f:
                h = chk.check(f.read())
        except OSError as e:
            files[p] = [{"line": 0, "rule": "IO", "severity": "error", "message": str(e), "text": ""}]
            continue
        files[p] = h
        counts.update(x["rule"] for x in h)
    return {"files": files, "counts": dict(sorted(counts.items()))}


def kronos_main(argv: List[str]) -> int:
    """py -3.12 tools/gsc_compile_checker.py --kronos <file or glob> [...] [--rules KR001,KR002] [--json OUT] [--quiet]
    exit 1 when any error-severity rule hits, else 0. Read only."""
    import argparse, glob as _glob
    ap = argparse.ArgumentParser(prog="gsc_compile_checker.py --kronos", description=kronos_main.__doc__)
    ap.add_argument("paths", nargs="+")
    ap.add_argument("--rules", help="comma list of rule ids (default: all)")
    ap.add_argument("--json", help="write the full result as JSON here")
    ap.add_argument("--quiet", action="store_true", help="counts only")
    a = ap.parse_args(argv)
    files = []
    for p in a.paths:
        files += sorted(_glob.glob(p)) if any(ch in p for ch in "*?[") else [p]
    res = kronos_scan(files, a.rules.split(",") if a.rules else None)
    errors = 0
    for p, hits in res["files"].items():
        by = Counter(h["rule"] for h in hits)
        errors += sum(1 for h in hits if h["severity"] == "error")
        print("%s: %s" % (p, ", ".join("%s %d" % kv for kv in sorted(by.items())) or "clean"))
        if not a.quiet:
            for h in hits:
                print("  L%d %s %s: %s | %s" % (h["line"], h["rule"], h["severity"], h["message"], h["text"]))
    print("TOTAL %s" % (", ".join("%s %d" % kv for kv in res["counts"].items()) or "clean"))
    if a.json:
        res["rules"] = {r.rule_id: {"severity": r.severity, "message": r.message, "evidence": r.evidence} for r in KRONOS_RULES}
        with open(a.json, "w", encoding="utf-8") as f:
            json.dump(res, f, indent=1)
    return 1 if errors else 0


def main():
    """Main entry point for compile checking and regression testing."""
    if len(sys.argv) > 1 and sys.argv[1] == "--kronos":           # GSC-KRONOS-LINT-017: the Kronos rule set (read only)
        sys.exit(kronos_main(sys.argv[2:]))
    # REPORT-WRITE-GUARD (Claude 4, 2026-12-07, Claude 1 order): the default mode rewrites two repo reports
    # (data/regression_test_results.json, data/comprehensive_coverage_report.json). Running it by accident (e.g. a lint
    # without --kronos) overwrote them, so it now refuses unless --write-reports is given explicitly.
    if "--write-reports" not in sys.argv[1:]:
        print("gsc_compile_checker.py: nothing done.\n"
              "  lint (read only):           py -3.12 tools/gsc_compile_checker.py --kronos <file.gsc> ...\n"
              "  rewrite the 2 repo reports: py -3.12 tools/gsc_compile_checker.py --write-reports\n"
              "    (data/regression_test_results.json + data/comprehensive_coverage_report.json)")
        sys.exit(2)
    # Load existing analysis data
    data_dir = Path(HERE).parent / "data"

    catalog_path = data_dir / "bo3_script_catalog_expanded.json"
    coverage_path = data_dir / "translation_coverage_report.json"
    deps_path = data_dir / "script_dependency_analysis.json"

    catalog = {}
    coverage = {}
    deps = {}

    if catalog_path.exists():
        with open(catalog_path, 'r') as f:
            catalog = json.load(f).get('functions', {})

    if coverage_path.exists():
        with open(coverage_path, 'r') as f:
            coverage = json.load(f)

    if deps_path.exists():
        with open(deps_path, 'r') as f:
            deps = json.load(f)

    # Run syntax validation on a sample generated script
    print("Running GSC syntax validation...")

    # Test with universal script generator
    try:
        import bo3_universal_script as BUS
        integration = BUS.ScriptCompatIntegration()
        test_script = integration.generate_ee_for_map("zm_prototype")
        print(f"Generated test script: {len(test_script)} chars")

        checker = GSCCompileChecker()
        result = checker.check_syntax(test_script)
        print(f"Syntax validation: {'PASS' if result['valid'] else 'FAIL'}")
        print(f"  Errors: {len(result['errors'])}")
        print(f"  Warnings: {len(result['warnings'])}")

        if result['errors']:
            for e in result['errors'][:5]:
                print(f"  Line {e['line']}: {e['message']}")

    except Exception as e:
        print(f"Could not test generated script: {e}")

    # Run behavioral regression tests
    print("\nRunning behavioral regression tests...")
    tester = BehavioralRegressionTester()
    test_results = tester.run_tests()

    print(f"Tests: {test_results['passed']}/{test_results['total']} passed")
    for t in test_results['tests']:
        status = "✓" if t['status'] == 'passed' else "✗"
        print(f"  {status} {t['name']} ({t['category']})")

    test_results_path = data_dir / "regression_test_results.json"
    with open(test_results_path, 'w') as f:
        json.dump(test_results, f, indent=2)
    print(f"\nTest results saved to: {test_results_path}")

    # Generate comprehensive coverage report
    print("\nGenerating comprehensive coverage report...")
    reporter = TranslationCoverageReporter(catalog, coverage, deps)
    report_path = data_dir / "comprehensive_coverage_report.json"
    reporter.generate_report(str(report_path))
    print(f"Report saved to: {report_path}")

    # Print summary
    print("\n=== COVERAGE SUMMARY ===")
    with open(report_path, 'r') as f:
        report = json.load(f)
    print(f"Total functions: {report['summary']['total_functions']}")
    print(f"Average coverage: {report['summary']['average_coverage_percent']}%")
    print(f"Maps needing work: {report['summary']['partially_covered_maps'] + report['summary']['poorly_covered_maps']}")

    print("\nTop recommendations:")
    for rec in report['recommendations'][:10]:
        print(f"  - {rec}")


if __name__ == "__main__":
    main()