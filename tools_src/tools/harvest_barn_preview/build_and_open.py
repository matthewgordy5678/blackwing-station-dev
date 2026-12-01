"""Open an offline Barn comparison from a freshly exported Map Maker manifest."""
import argparse
import json
from pathlib import Path
import sys
import tempfile
import webbrowser

sys.path.insert(0, str(Path(__file__).resolve().parent))
from build_preview import build


def create_preview(workbench, project, manifest, output):
    bundle = json.loads(manifest.read_text(encoding='utf-8-sig'))
    barn, = [r for r in bundle['rooms'] if r['room'] == 'barn']
    root = (manifest.parent / 'textures').resolve()
    missing = []
    for m in barn['materials']:
        ref = m.get('colour_map')
        target = (root / ref).resolve() if ref else None
        if target is None or target.parent != root or not target.is_file():
            missing.append(f"{m['name']} ({ref or 'no base-colour reference'})")
    if missing:
        raise ValueError('Barn preview blocked: ' + '; '.join(missing))
    scene = build(workbench, project, manifest)
    template = Path(__file__).with_name('template.html').read_text(encoding='utf-8')
    if template.count('__SCENE__') != 1:
        raise ValueError('Invalid preview template')
    page = template.replace('__SCENE__', json.dumps(scene, separators=(',', ':')).replace('<', '\\u003c'))
    with output.open('x', encoding='utf-8') as f:
        f.write(page)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('workbench', type=Path, nargs='?')
    p.add_argument('project', type=Path, nargs='?')
    p.add_argument('manifest', type=Path, nargs='?')
    p.add_argument('--output', type=Path, help='Write HTML here without opening a browser')
    a = p.parse_args()
    if not any((a.workbench, a.project, a.manifest, a.output)):
        launch_picker()
        return
    if not all((a.workbench, a.project, a.manifest)):
        p.error('Provide workbench, project, and manifest together.')
    try:
        output = a.output or Path(tempfile.mkdtemp(prefix='blackwing-barn-')) / 'harvest-barn.html'
        create_preview(a.workbench, a.project, a.manifest, output)
        print(f'Offline Barn preview: {output}', flush=True)
        if a.output is None and not webbrowser.open(output.resolve().as_uri()):
            raise OSError('Could not open the browser; open the HTML path shown above.')
    except (OSError, KeyError, ValueError, ImportError, AssertionError) as e:
        p.exit(1, f'{e}\n')


def launch_picker():
    import tkinter as tk
    from tkinter import filedialog, messagebox
    workbench = Path(__file__).resolve().parents[2]
    root = tk.Tk()
    root.withdraw()
    try:
        project = filedialog.askopenfilename(parent=root, title='Choose Harvest Map Maker project',
                                             initialdir=workbench / 'data' / 'maps', filetypes=[('JSON', '*.json')])
        if not project:
            return
        manifest = filedialog.askopenfilename(parent=root, title='Choose visual bundle manifest.json',
                                              filetypes=[('JSON', '*.json')])
        if not manifest:
            return
        output = Path(tempfile.mkdtemp(prefix='blackwing-barn-')) / 'harvest-barn.html'
        create_preview(workbench, Path(project), Path(manifest), output)
        if not webbrowser.open(output.resolve().as_uri()):
            raise OSError(f'Could not open browser. Open {output}')
    except (OSError, KeyError, ValueError, ImportError, AssertionError) as e:
        messagebox.showerror('Harvest Barn Comparison', str(e), parent=root)
    finally:
        root.destroy()


if __name__ == '__main__':
    main()
