"""Compatibility entry point for the original Asset QA comparison script.

Load the shared engine by location. This file may itself have been imported
as "bw_visual_fidelity" when asset_qa is first on sys.path.
"""
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
import sys

_tools = Path(__file__).resolve().parents[1]
_spec = spec_from_file_location("_blackwing_visual_engine", _tools / "bw_visual_fidelity.py")
_engine = module_from_spec(_spec)
_spec.loader.exec_module(_engine)

compare = _engine.compare
_box_mean = _engine._box_mean
_mean_ssim = _engine._mean_ssim
_global_ssim = _engine._global_ssim


def __getattr__(name):
    return getattr(_engine, name)


def main(argv=None):
    if str(_tools) not in sys.path:
        sys.path.insert(0, str(_tools))
    return _engine.main(argv)


if __name__ == "__main__":
    raise SystemExit(main())
