"""Studio launcher for the separately maintained Blackwing Client Builder."""
if __name__ == "__main__":  # the shared Blackwing look (tools/bw_ui.py); off with --classic or BW_UI=0
    try:
        import bw_paths
        __file__ = bw_paths.real_file(__file__)     # in an EXE: the project's folder, not the temporary one
        import bw_ui
        bw_ui.install()
    except Exception:  # noqa: BLE001 - the tool also works without it
        pass
from pathlib import Path
import os, sys

CLIENT_ROOT = Path(os.environ.get("BLACKWING_CLIENT_ROOT", r"C:\BO7 Kronos\blackwing_client"))
if getattr(sys, "frozen", False):
    CLIENT_ROOT = Path(getattr(sys, "_MEIPASS", Path(sys.executable).parent))
if str(CLIENT_ROOT) not in sys.path:
    sys.path.insert(0, str(CLIENT_ROOT))
from blackwing_client.app import main

if __name__ == "__main__":
    if "--bw-self-test" in sys.argv:
        from blackwing_client.app import run_packaged_smoke_test
        run_packaged_smoke_test()
    else:
        main()
