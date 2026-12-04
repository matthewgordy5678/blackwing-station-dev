"""Blackwing BO7 PERK FX CHECK switch (12-01 PERK SWEEP v2) - a thin wrapper of perktest_switch.py for the auto tester.

    py -3 perkfx_switch.py on [--only <ids>]   = perktest_switch.py on --fx [--only <ids>]   (store values.run = 4)
    py -3 perkfx_switch.py off | status        = perktest_switch.py off | status (same switch files)

Auto tester: py -3 auto_tester_core.py --run switch_test --var switch=perkfx   (waits for "perktest: DONE pass=").
Report:      py -3 perktest_report.py --fx       (perk -> tested -> PASS / FAIL / NOT-SCRIPTABLE table)
OFF by default; release_check warns while the store file is there ("PERK TEST / PERK FX store switch is ON").
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import perktest_switch  # noqa: E402


def main(argv):
    if argv and argv[0] == "on" and "--fx" not in argv:
        argv = ["on", "--fx"] + argv[1:]
    return perktest_switch.main(argv)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
