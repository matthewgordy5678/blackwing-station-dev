"""Blackwing Studio launcher for the offline Harvest barrel writer."""
if __name__ == "__main__":  # the shared Blackwing look (tools/bw_ui.py); off with --classic or BW_UI=0
    try:
        import bw_paths
        __file__ = bw_paths.real_file(__file__)     # in an EXE: the project's folder, not the temporary one
        import bw_ui
        bw_ui.install()
    except Exception:  # noqa: BLE001 - the tool also works without it
        pass
import os
from runpy import run_path
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import tkinter as tk
from tkinter import filedialog, messagebox

from barrel_stream_writer import build
from barrel_geometry_preflight import warnings_for


def validate_written_package(source, out):
    from prepare_handoff import prepare
    from validate_package import validate

    with TemporaryDirectory(prefix='blackwing-barrel-check-') as scratch:
        handoff = Path(scratch) / 'handoff'
        prepare(source, handoff)
        return validate(out, handoff)


def show_result(root, title, source, out, manifest):
    def try_action(action):
        try:
            action()
        except Exception as exc:
            messagebox.showerror(title, str(exc), parent=root)

    def preview():
        launcher = Path(__file__).resolve().with_name('prop_preview.pyw')
        run_path(str(launcher))['open_preview'](out)

    def validate_package():
        r = validate_written_package(source, out)
        textures = '\n'.join(r['source_textures_verified'])
        messagebox.showinfo(title, f"Offline validation passed: {r['triangles']} triangles across "
                                   f"{r['surfaces']} surfaces.\n\nOriginal textures verified:\n{textures}\n\n"
                                   "This is not a native BO7 package.", parent=root)

    root.title(title)
    root.resizable(False, False)
    faces = sum(s['triangles'] for s in manifest['surfaces'])
    findings = warnings_for(manifest)
    geometry = '\n'.join(findings) if findings else 'No missing source normals or zero-area triangles detected.'
    panel = tk.Frame(root, padx=20, pady=16)
    panel.pack(fill='both', expand=True)
    tk.Label(panel, justify='left', wraplength=440,
             text=f'Wrote {faces} triangles across {len(manifest["surfaces"])} surfaces.\n'
                  f'This output is not loadable by BO7.\n\nSource geometry preflight:\n{geometry}\n\n{out}').pack(anchor='w')
    buttons = tk.Frame(panel)
    buttons.pack(anchor='w', pady=(16, 0))
    primary = tk.Button(buttons, text='Open in Preview', command=lambda: try_action(preview))
    primary.pack(side='left')
    tk.Button(buttons, text='Validate Package', command=lambda: try_action(validate_package)).pack(side='left', padx=(8, 0))
    tk.Button(buttons, text='Open Output Folder', command=lambda: try_action(
        lambda: os.startfile(str(out.resolve())))).pack(side='left', padx=8)
    tk.Button(buttons, text='Close', command=root.quit).pack(side='left')
    root.protocol('WM_DELETE_WINDOW', root.quit)
    root.bind('<Escape>', lambda _event: root.quit())
    root.deiconify()
    primary.focus_set()
    root.mainloop()


def main():
    if len(sys.argv) == 4 and sys.argv[1] == '--build':
        build(Path(sys.argv[2]), Path(sys.argv[3]))
        return
    root = tk.Tk()
    root.withdraw()
    title = 'Harvest Barrel Writer (Offline)'
    try:
        source = filedialog.askopenfilename(parent=root, title='Open the Harvest barrel handoff ZIP',
                                            filetypes=[('Barrel handoff ZIP', '*.zip')])
        if not source:
            return
        selected = filedialog.asksaveasfilename(parent=root, title='Name a new output folder',
                                                initialfile='harvest-barrel-streams')
        if not selected:
            return
        out = Path(selected)
        if out.exists():
            raise FileExistsError(f'Choose a new folder. Nothing was overwritten.\n\n{out}')
        manifest = build(Path(source), out)
        show_result(root, title, Path(source), out, manifest)
    except Exception as exc:
        messagebox.showerror(title, str(exc), parent=root)
    finally:
        root.destroy()


if __name__ == '__main__':
    main()
