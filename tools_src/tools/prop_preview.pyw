"""Open a Blackwing experimental prop stream in a standalone browser preview."""
if __name__ == "__main__":  # the shared Blackwing look (tools/bw_ui.py); off with --classic or BW_UI=0
    try:
        import bw_paths
        __file__ = bw_paths.real_file(__file__)     # in an EXE: the project's folder, not the temporary one
        import bw_ui
        bw_ui.install()
    except Exception:  # noqa: BLE001 - the tool also works without it
        pass
import base64
import hashlib
import json
import os
from pathlib import Path
import sys
import tempfile
import webbrowser

HERE = Path(__file__).resolve().parent


def build_html(package, template):
    package = package.resolve()
    m = json.loads((package / 'manifest.json').read_text(encoding='utf-8-sig'))
    if (m.get('format'), m.get('version'), m.get('runtime')) != ('blackwing_experimental_prop_streams', 1, 'not_loadable_by_bo7'):
        raise ValueError('Select a Blackwing experimental prop-stream folder, not a BO7 package.')
    files = {}
    for name, digest in m['sha256'].items():
        path = (package / name).resolve()
        if path.parent != package or path.name != name:
            raise ValueError(f'Unsupported stream filename: {name!r}')
        blob = path.read_bytes()
        if hashlib.sha256(blob).hexdigest() != digest:
            raise ValueError(f'Checksum mismatch: {name}')
        files[name] = base64.b64encode(blob).decode('ascii')
    page = template.read_text(encoding='utf-8')
    marker = '__EMBEDDED_PACKAGE__'
    if page.count(marker) != 1:
        raise ValueError('Preview template is missing its package marker.')
    return page.replace(marker, json.dumps({'manifest': m, 'files': files}, separators=(',', ':')).replace('<', '\\u003c'))


def open_preview(package):
    page = build_html(Path(package), HERE / 'prop_preview_template.html')
    cache = Path(os.environ.get('LOCALAPPDATA') or tempfile.gettempdir()) / 'BlackwingTools' / 'PropPreview'
    cache.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8', prefix='harvest-barrel-', suffix='.html',
                                     dir=cache, delete=False) as out:
        out.write(page)
    if not webbrowser.open(Path(out.name).as_uri()):
        raise OSError(f'Open this preview in a WebGL 2 browser: {out.name}')


def main():
    if len(sys.argv) == 4 and sys.argv[1] == '--build':
        page = build_html(Path(sys.argv[2]), HERE / 'prop_preview_template.html')
        with Path(sys.argv[3]).open('x', encoding='utf-8') as out:
            out.write(page)
        return
    import tkinter as tk
    from tkinter import filedialog, messagebox
    root = tk.Tk()
    root.withdraw()
    try:
        filename = filedialog.askopenfilename(parent=root, title='Open the barrel stream manifest',
                                              filetypes=[('Prop stream manifest', 'manifest.json'), ('JSON', '*.json')])
        if not filename:
            return
        if Path(filename).name != 'manifest.json':
            raise ValueError('Select the manifest.json in the barrel stream output folder.')
        open_preview(Path(filename).parent)
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
        messagebox.showerror('Harvest Barrel Preview', str(exc), parent=root)
    finally:
        root.destroy()


if __name__ == '__main__':
    main()
