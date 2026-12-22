"""Studio-wide preflight GUI; never launches or changes the game."""
if __name__ == "__main__":  # the shared Blackwing look (tools/bw_ui.py); off with --classic or BW_UI=0
    try:
        import bw_paths
        __file__ = bw_paths.real_file(__file__)     # in an EXE: the project's folder, not the temporary one
        import bw_ui
        bw_ui.install()
    except Exception:  # noqa: BLE001 - the tool also works without it
        pass
import tkinter as tk
from tkinter import filedialog
from pathlib import Path
import json, threading, queue
from studio_health import inspect, check_game_compatibility
from maintenance_recovery import run_maintenance_check
from tool_upgrade_tracker import write_report as write_upgrade_report
from agent_board import window as agent_board_window

def main():
    root=tk.Tk(); root.title('Blackwing Studio Health'); root.geometry('1060x600'); q=queue.Queue(); report={}
    view=tk.Text(root,wrap='word'); view.pack(fill='both',expand=True)
    def poll():
        try: action, result=q.get_nowait()
        except queue.Empty: root.after(100,poll); return
        report.clear(); report.update(result); view.delete('1.0','end'); view.insert('1.0',json.dumps(result,indent=2)); scan.configure(state='normal')
        if action == 'versions': versions.configure(state='normal')
        if action == 'maintenance': maintenance.configure(state='normal')
        if action == 'upgrade': upgrade.configure(state='normal')
    def run_task(action, button, worker):
        button.configure(state='disabled')
        def work():
            try: q.put((action, worker()))
            except Exception as exc: q.put((action, {'error':str(exc)}))
        threading.Thread(target=work,daemon=True).start(); root.after(100,poll)
    def run():
        run_task('health', scan, lambda: inspect(Path(__file__).resolve().parents[1]))
    def run_versions():
        # Explicit user action: fingerprint configured BO7/Kronos versions and
        # re-run only the related local pytest suite when a version/evidence change is found.
        run_task('versions', versions, lambda: check_game_compatibility(
            Path(__file__).resolve().parents[1], run_tests_on_change=True))
    def run_maintenance():
        # Aggregates health, version, native-gate, EXE/Drive and edit-lock checks;
        # it does not install mods or launch BO7.
        run_task('maintenance', maintenance, lambda: run_maintenance_check(
            Path(__file__).resolve().parents[1], run_version_check=True))
    def run_upgrade_tracker():
        # Explicitly refreshes the SHA-256 audit for each registered packaged EXE against Drive.
        run_task('upgrade', upgrade, lambda: write_upgrade_report(
            Path(__file__).resolve().parents[1], verify_exe_sha256=True))
    def save():
        p=filedialog.asksaveasfilename(defaultextension='.json');
        if p: Path(p).write_text(json.dumps(report,indent=2),encoding='utf-8')
    scan=tk.Button(root,text='Scan all tools',command=run); scan.pack(side='left')
    versions=tk.Button(root,text='Check game versions + APIs',command=run_versions); versions.pack(side='left')
    maintenance=tk.Button(root,text='Run maintenance + recovery check',command=run_maintenance); maintenance.pack(side='left')
    upgrade=tk.Button(root,text='Upgrade tracker + Drive SHA-256',command=run_upgrade_tracker); upgrade.pack(side='left')
    tk.Button(root,text='Who does what (AI jobs)',command=lambda: agent_board_window(root)).pack(side='left')
    tk.Button(root,text='Save report',command=save).pack(side='left'); run(); root.mainloop()
if __name__=='__main__': main()
