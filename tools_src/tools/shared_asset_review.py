"""Read-only batch review shared by Blackwing makers; never installs assets."""
import json
from pathlib import Path
from asset_readiness import audit
from runtime_plan import build_plan
from skeleton_compat import compare_skeletons


def review(folders):
    results = []
    for folder in dict.fromkeys(Path(p).resolve() for p in folders):
        try:
            report = audit(folder)
            plan = build_plan(folder)
            results.append({'folder': str(folder), 'status': 'reviewed_offline', 'audit': report, 'runtime_plan': plan})
        except (OSError, ValueError, KeyError, TypeError, AttributeError, RecursionError) as exc:
            results.append({'folder': str(folder), 'status': 'failed', 'error': str(exc)})
    return {'packages': results, 'reviewed': sum(r['status']=='reviewed_offline' for r in results), 'runtime_ready': False}


def attach(root, skeleton=False):
    """Add a shared review menu without replacing existing menu commands."""
    import tkinter as tk
    from tkinter import filedialog, messagebox
    import threading
    existing = root.cget('menu')
    bar = root.nametowidget(existing) if existing else tk.Menu(root)
    menu = tk.Menu(bar, tearoff=False)
    bar.add_cascade(label='Asset Review', menu=menu)
    root.configure(menu=bar)
    def display(data):
        win = tk.Toplevel(root); win.title('Blackwing offline asset review')
        text = tk.Text(win, wrap='word', width=100, height=30); text.pack(fill='both', expand=True)
        text.insert('1.0', json.dumps(data, indent=2)); text.configure(state='disabled')
        def save():
            p = filedialog.asksaveasfilename(parent=win, defaultextension='.json')
            if p:
                try: Path(p).write_text(json.dumps(data, indent=2), encoding='utf-8')
                except OSError as exc: messagebox.showerror('Save failed', str(exc), parent=win)
        tk.Button(win, text='Save report', command=save).pack()
    def run(batch=False):
        p = filedialog.askdirectory(parent=root, title='Choose package folder or parent of packages')
        if not p: return
        import queue
        q = queue.Queue()
        def worker():
            try:
                folders = sorted(x.parent for x in Path(p).rglob('asset-package.json')) if batch else [p]
                q.put(review(folders))
            except Exception as exc: q.put({'error': str(exc)})
        threading.Thread(target=worker, daemon=True).start()
        def poll():
            try: display(q.get_nowait())
            except queue.Empty: root.after(150, poll)
        root.after(150, poll)
    menu.add_command(label='Review asset package', command=run)
    menu.add_command(label='Batch review packages', command=lambda: run(True))
    if skeleton:
        def compare():
            a = filedialog.askopenfilename(parent=root, title='Source joint-parent JSON')
            if not a: return
            b = filedialog.askopenfilename(parent=root, title='Target joint-parent JSON')
            if not b: return
            try: display(compare_skeletons(json.loads(Path(a).read_text()), json.loads(Path(b).read_text())))
            except (OSError, ValueError, TypeError) as exc: messagebox.showerror('Skeleton review', str(exc), parent=root)
        menu.add_command(label='Compare skeleton hierarchies', command=compare)
