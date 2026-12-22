"""A window that starts other tools needs a real Python 3.12. Started by an EXE (Blackwing Studio), or by another Python (a double click uses
the newest one on the PC), it starts itself again with the right one and goes. Used at the top of the studio windows:

    import bw_real_python
    bw_real_python.ensure(__file__)"""
import importlib.util
import os
import subprocess
import sys

MARK = "BW_REAL_PYTHON"


def right():
    """is this the Python the tools need?"""
    return not getattr(sys, "frozen", False) and sys.version_info[:2] == (3, 12) and all(importlib.util.find_spec(n) for n in ("numpy", "PIL", "lupa"))


def ensure(file, seconds=6):
    if right() or os.environ.get(MARK) and not getattr(sys, "frozen", False):
        return
    try:
        sys.exit(_again(file, seconds))
    except (OSError, ImportError, RuntimeError, _stop()) as e:
        import tkinter
        from tkinter import messagebox
        r = tkinter.Tk()
        r.withdraw()
        messagebox.showerror("Blackwing", str(e), parent=r)
        sys.exit(2)


def _stop():
    try:
        from map_port.packed import Stop
        return Stop
    except ImportError:
        return RuntimeError


def _again(file, seconds):
    import tempfile
    from map_port import packed
    path = os.path.abspath(file)
    if getattr(sys, "frozen", False):
        import bw_paths
        path = os.path.join(bw_paths.workbench(), "tools", os.path.basename(path))
    if not os.path.isfile(path):
        raise RuntimeError("%s is not there. Set the workbench folder in Settings > Paths (Blackwing Studio)." % path)
    py = packed.python()
    os.environ[MARK] = "1"
    with tempfile.TemporaryFile() as err:
        q = packed._popen(py + list(packed.FLAGS) + [path] + sys.argv[1:], cwd=os.path.dirname(path), stdin=subprocess.DEVNULL,
                          stdout=subprocess.DEVNULL, stderr=err)
        try:
            code = q.wait(seconds)
        except subprocess.TimeoutExpired:
            return 0                                                            # it runs
        if code:
            err.seek(0)
            raise RuntimeError("The window did not start: %s" % (err.read().decode("utf-8", "replace").strip()[-600:] or "code %d" % code))
    return 0
