"""Blackwing Studio entry for validating the experimental Harvest barrel package."""
if __name__ == "__main__":  # the shared Blackwing look (tools/bw_ui.py); off with --classic or BW_UI=0
    try:
        import bw_paths
        __file__ = bw_paths.real_file(__file__)     # in an EXE: the project's folder, not the temporary one
        import bw_ui
        bw_ui.install()
    except Exception:  # noqa: BLE001 - the tool also works without it
        pass
from pathlib import Path
import sys
import tkinter as tk
from tkinter import filedialog, messagebox

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from validate_package import main as cli, validate


def main():
    if len(sys.argv) > 1:
        return cli()
    title = 'Harvest Barrel Package Validator'
    root = tk.Tk()
    root.withdraw()
    try:
        streams = filedialog.askopenfilename(parent=root, title='Choose the writer output manifest.json',
                                            filetypes=[('Package manifest', 'manifest.json')])
        if not streams:
            return 0
        source = filedialog.askopenfilename(parent=root, title='Choose loader-handoff.json (verified barrel source)',
                                           filetypes=[('Loader handoff receipt', 'loader-handoff.json')])
        if not source:
            return 0
        if Path(streams).name != 'manifest.json' or Path(source).name != 'loader-handoff.json':
            raise ValueError('Select manifest.json and loader-handoff.json in that order.')
        r = validate(Path(streams).parent, Path(source).parent)
        textures = '\n'.join(r['source_textures_verified'])
        messagebox.showinfo(title, f"OFFLINE VALIDATION PASSED\n\n{r['asset']} · {r['surfaces']} surfaces · "
                                  f"{r['vertices']:,} vertices · {r['triangles']} triangles\n\n"
                                  f"Original textures verified:\n{textures}\n\n"
                                  "Native BO7 readiness: not verified. This package cannot be loaded into BO7.", parent=root)
        return 0
    except Exception as exc:
        messagebox.showerror(title, f'Package validation failed:\n{exc}', parent=root)
        return 1
    finally:
        root.destroy()


if __name__ == '__main__':
    raise SystemExit(main())
