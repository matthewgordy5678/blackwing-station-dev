"""bw_proc_snapshot - fast, read-only, subprocess-free process-name snapshot (Windows Toolhelp32). Claude build infra, 2026-12-14.

Why: bw_gaming_mode.procs() runs `tasklist /FO CSV /NH` with a 30 s cap. Measured 11.7 s for a normal call and over 30 s under
commit pressure; a timeout returns [] and bw_approval_policy.detect_bo7_running() turns [] into None ("unknown"), which fails
CLOSED, so EVERY heavy gate defers for exactly 30 s and then says bo7_state_unknown_fail_closed. This reads the same facts in ~0.2 s
with no child process. It never guesses: any failure returns None (unknown), a successful empty read cannot happen (the
snapshot always contains this process), so None vs [] is unambiguous.
"""
from __future__ import annotations
import ctypes
import os
from typing import List, Optional


class _PE(ctypes.Structure):
    _fields_ = [("dwSize", ctypes.c_ulong), ("cntUsage", ctypes.c_ulong), ("th32ProcessID", ctypes.c_ulong),
                ("th32DefaultHeapID", ctypes.c_size_t), ("th32ModuleID", ctypes.c_ulong), ("cntThreads", ctypes.c_ulong),
                ("th32ParentProcessID", ctypes.c_ulong), ("pcPriClassBase", ctypes.c_long), ("dwFlags", ctypes.c_ulong),
                ("szExeFile", ctypes.c_wchar * 260)]


def process_names() -> Optional[List[str]]:
    """Lower-case image names of every running process, or None if the snapshot could not be taken."""
    if os.name != "nt":
        return None
    try:
        k = ctypes.WinDLL("kernel32", use_last_error=True)
        k.CreateToolhelp32Snapshot.restype = ctypes.c_void_p
        k.CreateToolhelp32Snapshot.argtypes = [ctypes.c_ulong, ctypes.c_ulong]
        k.Process32FirstW.argtypes = k.Process32NextW.argtypes = [ctypes.c_void_p, ctypes.POINTER(_PE)]
        k.CloseHandle.argtypes = [ctypes.c_void_p]
        h = k.CreateToolhelp32Snapshot(0x2, 0)                      # TH32CS_SNAPPROCESS
        if not h or h == ctypes.c_void_p(-1).value:
            return None
        try:
            pe = _PE(); pe.dwSize = ctypes.sizeof(pe)
            names: List[str] = []
            ok = k.Process32FirstW(h, ctypes.byref(pe))
            while ok:
                names.append(pe.szExeFile.lower())
                ok = k.Process32NextW(h, ctypes.byref(pe))
            # a walk that stopped for any reason other than ERROR_NO_MORE_FILES (18) may be TRUNCATED: a partial list
            # must never be read as "BO7 is not running", so it is unknown
            if ctypes.get_last_error() != 18:
                return None
            return names or None
        finally:
            k.CloseHandle(h)
    except Exception:
        return None


def any_running(substring: str, names: Optional[List[str]] = None) -> Optional[bool]:
    """True/False, or None when unknown (never False on a failed read). SUBSTRING match, like bw_gaming_mode.procs():
    use a specific token (e.g. "cod25-cod"); exact/prefix matching of image names is the caller's job."""
    names = process_names() if names is None else names
    if not names:
        return None
    return any(substring.lower() in n for n in names)
