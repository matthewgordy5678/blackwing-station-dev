"""Studio-wide preflight GUI; never launches or changes the game."""
if __name__ == "__main__":  # the shared Blackwing look (tools/bw_ui.py); off with --classic or BW_UI=0
    try:
        import bw_paths
        __file__ = bw_paths.real_file(__file__)     # in an EXE: the project's folder, not the temporary one
        import bw_ui
        bw_ui.install()
    except Exception:  # noqa: BLE001 - the tool also works without it
        pass
import json
import os
import queue
import sys
import threading
import time
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from studio_health import build_readiness, check_game_compatibility, inspect
from maintenance_recovery import run_maintenance_check
from tool_upgrade_tracker import write_report as write_upgrade_report
from agent_board import window as agent_board_window

ROOT = Path(__file__).resolve().parents[1]


def summary(action, report):
    """Keep the original JSON available for every operation."""
    if "error" in report:
        return "Check could not finish", report["error"]
    if action == "build":
        title = "EXE builds on hold" if not report["ok"] else "EXE checks clear"
        lines = list(report.get("reasons", [])) or ["Checks passed. Each build checks again before it starts."]
        if report.get("resource_summary"):
            lines.insert(0, report["resource_summary"])
        if report.get("environment_note"):
            lines.append(report["environment_note"])
        if not report["ok"]:
            lines += ["", "You can still preview builds. Choose Check builds to refresh."]
        lines += ["", "Output    " + report.get("output", "Unknown"),
                  "Scratch   " + report.get("work", "Unknown")]
        return title, "\n".join(lines)
    if action == "health":
        issues = [f"{row['id']}    {issue}" for row in report["entries"] for issue in row["issues"]]
        issues += [f"{row['file']}    {row['error']}" for row in report["syntax_errors"]]
        title = f"{report['registry_entries']} tools checked   /   {len(issues)} source and registry issues"
        lines = [f"{report['source_files']} Python files scanned.", *issues, ""]
        if not report["build_readiness"]["ok"]:
            lines.append("EXE builds on hold. Choose Check builds for details.")
        report = report["upgrade_tracking"]
    elif action == "upgrade":
        title = "Upgrade and file comparison results"
        lines = []
    else:
        return ("Compatibility" if action == "versions" else "Maintenance and recovery"), json.dumps(report, indent=2)
    checks = [item["sha256_verification"] for item in report["entries"] if item.get("exe_path")]
    lines.extend([f"{report['exe_local_present_count']} of {report['exe_expected_count']} distinct EXEs found locally.",
                  f"{len(report['tools_requiring_rebuild'])} tool entries need a rebuild.",
                  f"{sum(r['exe_match'] is True for r in checks)} matching, "
                  f"{sum(r['exe_match'] is False for r in checks)} different, "
                  f"{sum(r['exe_match'] is None for r in checks)} unchecked tool entries.",
                  "Drive comparisons use mounted files. Cloud replication is unverified."])
    if action == "upgrade" and not report.get("drive_sha256_audit_refreshed"):
        lines.append("No fresh comparison. Check both EXE folders and try again when the Drive mount is available.")
    differences = [item["tool_name"] for item in report["entries"]
                   if item["sha256_verification"]["exe_match"] is False]
    if differences:
        lines.extend(["", "Different EXEs", *differences])
    if report["tools_requiring_rebuild"]:
        lines.extend(["", "Rebuild list", *report["tools_requiring_rebuild"]])
    return title, "\n".join(lines)


class HealthWindow:
    def __init__(self, root):
        self.root = root
        root.title("Blackwing Studio Health")
        root.geometry("1060x660")
        root.minsize(780, 520)
        self.results = queue.Queue()
        self.report = {}
        self.action = ""
        self.raw = False
        self.busy = False
        page = ttk.Frame(root, padding=(18, 14))
        page.pack(fill="both", expand=True)
        bar = ttk.Frame(page)
        bar.pack(fill="x")
        self.buttons = {}
        actions = (
            ("build", "Check builds", build_readiness),
            ("health", "Scan all tools", lambda: inspect(ROOT)),
            ("versions", "Check game versions + APIs", lambda: check_game_compatibility(ROOT, run_tests_on_change=True)),
            ("maintenance", "Maintenance + recovery", lambda: run_maintenance_check(ROOT, run_version_check=True)),
            ("upgrade", "Upgrade tracker + Drive SHA-256", lambda: write_upgrade_report(ROOT, verify_exe_sha256=True)),
        )
        for i, (action, label, worker) in enumerate(actions):
            button = ttk.Button(bar, text=label, command=lambda a=action, w=worker: self.run_task(a, w))
            button.grid(row=i // 3, column=i % 3, padx=3, pady=3, sticky="ew")
            bar.columnconfigure(i % 3, weight=1, uniform="actions")
            self.buttons[action] = button
        ttk.Button(bar, text="Who does what (AI jobs)", command=lambda: agent_board_window(root)).grid(
            row=1, column=2, padx=3, pady=3, sticky="ew")
        self.heading = ttk.Label(page, font=("Segoe UI Semibold", 17), anchor="w")
        self.heading.pack(fill="x", pady=(18, 8))
        self.table = ttk.Treeview(page, show="headings", height=4,
                                  columns=("drive", "role", "available", "reserved", "required", "short"))
        for key, label, width in zip(self.table["columns"],
                                     ("Drive", "Use", "Available", "Reserved", "Required", "Short by"),
                                     (70, 170, 124, 120, 120, 120)):
            self.table.heading(key, text=label, anchor="w")
            self.table.column(key, width=width, minwidth=48, anchor="w")
        self.details = ttk.Frame(page)
        self.details.pack(fill="both", expand=True, pady=(8, 12))
        self.view = tk.Text(self.details, wrap="word", padx=12, pady=9, height=6, borderwidth=0,
                            font=("Segoe UI", 11), spacing3=4, state="disabled")
        scroll = ttk.Scrollbar(self.details, orient="vertical", command=self.view.yview)
        self.view.configure(yscrollcommand=scroll.set)
        scroll.pack(side="right", fill="y")
        self.view.pack(fill="both", expand=True)
        bottom = ttk.Frame(page)
        bottom.pack(fill="x")
        self.status = ttk.Label(bottom, text="Read-only build checks")
        self.status.pack(side="left")
        self.save_button = ttk.Button(bottom, text="Save report", command=self.save)
        self.save_button.pack(side="right")
        self.toggle = ttk.Button(bottom, text="Show JSON", command=self.switch)
        self.toggle.pack(side="right", padx=8)
        self.run_task("build", build_readiness)

    def run_task(self, action, worker):
        if self.busy:
            return
        self.busy = True
        for button in [*self.buttons.values(), self.toggle, self.save_button]:
            button.configure(state="disabled")
        self.status.configure(text=self.buttons[action].cget("text") + " …")

        def work():
            try:
                result = worker()
            except Exception as exc:
                result = {"error": str(exc)}
            self.results.put((action, result))

        threading.Thread(target=work, daemon=True).start()
        self.root.after(60, self.poll)

    def poll(self):
        try:
            self.action, self.report = self.results.get_nowait()
        except queue.Empty:
            self.root.after(60, self.poll)
            return
        self.busy = self.raw = False
        for button in [*self.buttons.values(), self.toggle, self.save_button]:
            button.configure(state="normal")
        self.status.configure(text="Check failed" if "error" in self.report else "Check finished")
        self.render()

    def switch(self):
        self.raw = not self.raw
        self.render()

    def render(self):
        self.table.pack_forget()
        self.table.delete(*self.table.get_children())
        title, body = summary(self.action, self.report)
        self.heading.configure(text=title)
        self.toggle.configure(text="Show summary" if self.raw else "Show JSON")
        if self.raw:
            body = json.dumps(self.report, indent=2, ensure_ascii=False)
        elif self.action == "build" and self.report.get("volumes"):
            rows = self.report["volumes"]
            self.table.configure(height=len(rows))
            for row in rows:
                def gb(key):
                    return f"{row[key]:.2f} GiB" if row.get(key) is not None else "Unknown"
                missing = row.get("shortfall_bytes", 0)
                shortfall = f"{(missing * 100 + 2**30 - 1) // 2**30 / 100:.2f} GiB" if missing else "—"
                self.table.insert("", "end", values=(row["drive"], " + ".join(row["roles"]).title(),
                                                      gb("available_gb"), gb("reserved_gb"), gb("required_gb"), shortfall))
            self.table.pack(fill="x", before=self.details)
        self.view.configure(state="normal", font=("Consolas", 10) if self.raw else ("Segoe UI", 11))
        self.view.delete("1.0", "end")
        self.view.insert("1.0", body)
        self.view.configure(state="disabled")
        self.view.yview_moveto(0)

    def save(self):
        path = filedialog.asksaveasfilename(parent=self.root, defaultextension=".json")
        if path:
            try:
                Path(path).write_text(json.dumps(self.report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
            except OSError as exc:
                messagebox.showerror("Unable to save report", str(exc), parent=self.root)


def self_test():
    """Exercise real controls without scanning the workbench or opening a visible window."""
    root = tk.Tk()
    root.withdraw()
    errors = []
    root.report_callback_exception = lambda kind, value, tb: errors.append(str(value))
    try:
        window = HealthWindow(root)
        deadline = time.monotonic() + 30
        while window.busy and not errors and time.monotonic() < deadline:
            root.update()
            time.sleep(.02)
        if window.busy or errors or "ok" not in window.report or not window.report.get("volumes"):
            raise RuntimeError("Build check did not populate Studio Health. " +
                               str(errors or window.report.get("reasons", window.report.get("error", ""))))
        saved = window.view.get("1.0", "end")
        rows = len(window.report["volumes"])
        if len(window.table.get_children()) != rows:
            raise RuntimeError("Drive table incomplete")
        window.toggle.invoke()
        if json.loads(window.view.get("1.0", "end")) != window.report:
            raise RuntimeError("Displayed JSON does not match build checks")
        window.toggle.invoke()
        if errors or window.view.get("1.0", "end") != saved or len(window.table.get_children()) != rows:
            raise RuntimeError("Switching views lost build details")
    finally:
        root.destroy()
    marker = os.environ.get("BLACKWING_SELF_TEST_MARKER")
    if marker:
        Path(marker).write_text("BW_CLIENT_PACKAGE_OK", encoding="ascii")
    print("BW_STUDIO_HEALTH_SELF_TEST_OK")


def main():
    if "--bw-self-test" in sys.argv:
        return self_test()
    root = tk.Tk()
    HealthWindow(root)
    root.mainloop()


if __name__ == "__main__":
    main()
