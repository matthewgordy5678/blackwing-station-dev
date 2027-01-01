r"""Build the seven supplemental targets through the main guarded packager.

The toolkit keeps its existing names, exclusion list and destination. An app that now
has a registry entry also gets its registered helpers and data. Write a separate report.

    py -3.12 tools\\build_extra_exes.py
    py -3.12 tools\\build_extra_exes.py --dry-run
"""
import os
import sys

if __package__:
    from . import build_all_exes as builder
else:
    import build_all_exes as builder

preflight = builder.preflight

HERE = os.path.dirname(os.path.abspath(__file__))
PROJECT = os.path.dirname(HERE)
TOOLKIT = os.path.join(os.path.dirname(PROJECT), 'blackwing_conversion_toolkit_2026-12-13')
DIST = os.path.join(TOOLKIT, 'exe')
EXCLUDES = ('numpy', 'scipy', 'pandas', 'matplotlib', 'PyQt5', 'PySide6', 'IPython', 'notebook')

# (exe name, script)
EXTRA = [
    ('Blackwing Custom FF Maker', 'custom_ff_maker.pyw'),
    ('Blackwing External Tool Bridges', 'external_tools.py'),
    ('Blackwing New Map Wizard', 'map_import_wizard.py'),
    ('Blackwing Prop Preview', 'prop_preview.pyw'),
    ('Blackwing Barrel Validator', 'barrel_validate_studio.pyw'),
    ('Blackwing Barrel Writer', 'barrel_writer_studio.pyw'),
    ('Blackwing Barn Comparison', os.path.join('harvest_barn_preview', 'build_and_open.py')),
]


def main(argv=None):
    registry = {e["exe_name"].casefold(): e for e in builder.load_registry()}
    entries = []
    for name, script in EXTRA:
        entry = dict(registry.get(name.casefold(), {}))
        src = os.path.normpath(os.path.join(HERE, script))
        if entry and os.path.normcase(builder.rel_to_abs(entry["script"])) != os.path.normcase(src):
            print("Conflicting registry script for " + name)
            return 1
        entry.setdefault("id", "extra_" + os.path.splitext(script)[0].replace(os.sep, "_"))
        entry.update(exe_name=name, script=src, _excludes=EXCLUDES,
                     _also=[*entry.get("_also", []), os.path.basename(script)])
        entries.append(entry)
    args = sys.argv[1:] if argv is None else argv
    return builder.main(["--out", DIST, *args], entries=entries, report_name="extra_build_report.json",
                        check=preflight)


if __name__ == "__main__":
    sys.exit(main())
