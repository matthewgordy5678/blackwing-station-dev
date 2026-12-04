"""Studio launcher for the separately maintained Blackwing Client Builder."""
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
