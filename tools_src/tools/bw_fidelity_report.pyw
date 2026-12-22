"""Blackwing Fidelity Report - Studio button: rebuild the shared report and open it (see bw_fidelity_report.py)."""
if __name__ == "__main__":  # the shared Blackwing look (tools/bw_ui.py); off with --classic or BW_UI=0
    try:
        import bw_paths
        __file__ = bw_paths.real_file(__file__)     # in an EXE: the project's folder, not the temporary one
        import bw_ui
        bw_ui.install()
    except Exception:  # noqa: BLE001 - the tool also works without it
        pass
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bw_fidelity_report  # noqa: E402

if __name__ == "__main__":
    bw_fidelity_report.main(["--open"])
