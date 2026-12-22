"""Started from an EXE, or with a Python that lacks what the converter needs: hand over to the real tool in the tools folder.

An EXE unpacks itself into a temporary folder that is deleted when it closes. The build scripts are not in there, and receipts
(Undo needs them) written beside it would be lost. So the EXE does no work itself: it starts tools/bw_one_click.pyw of the workbench
with a real Python 3.12 and closes."""
import importlib.util
import os
import subprocess
import sys

from .env import Stop

NEEDS = ('numpy', 'PIL', 'lupa', 'tkinter')
MARK = 'BW_ONE_CLICK_HANDED_OVER'
FLAGS = ('-W', 'ignore', '-B')


def needed():
    """must this program hand over? A program that was handed over once never does it again."""
    if getattr(sys, 'frozen', False):
        return True
    return not os.environ.get(MARK) and any(importlib.util.find_spec(n) is None for n in NEEDS)


def script():
    """bw_one_click.pyw in the permanent tools folder"""
    import bw_paths
    t = os.path.join(bw_paths.workbench(), 'tools')
    p = os.path.join(t, 'bw_one_click.pyw')
    if not os.path.isfile(p) or not os.path.isfile(os.path.join(t, 'map_port', 'pipeline.py')):
        raise Stop('This tool needs the Blackwing tools folder, and it is not at %s. Set the workbench folder in Settings > Paths '
                   '(Blackwing Studio). Nothing was changed.' % t)
    return p


def _popen(cmd, **kw):
    """a real other program: without the Python stand-in, the DLL folder and the settings of the EXE"""
    p = subprocess.Popen
    while getattr(p, '_bw_shim', False):
        p = p.__mro__[1]
    drop = ('TCL_LIBRARY', 'TK_LIBRARY', 'PYTHONHOME', 'PYTHONPATH', 'BW_TOOLS_RUN_BUNDLED')
    env = {k: v for k, v in os.environ.items() if k not in drop and not k.startswith('_PYI')}
    env.update({'PYTHONDONTWRITEBYTECODE': '1', MARK: '1'})
    mei, dll = getattr(sys, '_MEIPASS', None), None
    if mei and os.name == 'nt':
        import ctypes
        dll = ctypes.windll.kernel32.SetDllDirectoryW
        dll(None)
    try:
        return p(cmd, env=env, creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0), **kw)
    finally:
        if dll:
            dll(ctypes.c_wchar_p(mei))


def python():
    """argv of a real Python 3.12 that has everything the tool needs"""
    import bw_paths
    test = 'import sys, %s; assert sys.version_info[:2] == (3, 12)' % ', '.join(NEEDS)
    for a in bw_paths.python312_candidates():
        try:
            if _popen(a + ['-c', test], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).wait(60) == 0:
                return a
        except (OSError, subprocess.SubprocessError):
            continue
    raise Stop('This tool needs Python 3.12 with numpy, Pillow and lupa on this PC, and none was found. Nothing was changed.')


def hand_over(args, seconds=6):
    """start the real window; a start that fails says why. The window goes on when this program is gone."""
    import tempfile
    p = script()
    cmd = python() + list(FLAGS) + [p] + list(args)
    with tempfile.TemporaryFile() as err:
        q = _popen(cmd, cwd=os.path.dirname(p), stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=err)
        try:
            code = q.wait(seconds)
        except subprocess.TimeoutExpired:
            return 0                            # it runs
        if code:
            err.seek(0)
            raise Stop('The window did not start: %s' % (err.read().decode('utf-8', 'replace').strip()[-600:] or 'code %d' % code))
    return 0
